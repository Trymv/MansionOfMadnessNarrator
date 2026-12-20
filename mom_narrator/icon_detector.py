"""Finds the small skill icons (Will, Agility, ...) that the game draws inside its text.

Each icon is a white shape on the dark dialog. Templates live in assets/icons as white-on-black
PNG files. The file name says what is spoken: "will.png" -> "Will", "will__2.png" is a second
template for the same icon, and a name starting with "_" (like "_expansion_set.png") marks an
icon that is recognised only so its OCR garbage can be removed, without saying anything.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import cv2
import numpy as np

from .text_layout import TextRow

LOGGER = logging.getLogger(__name__)

TEXT_BRIGHTNESS_THRESHOLD = 150
# Real icons scored 0.93-0.99 on test screenshots and letters at most about 0.6.
MATCH_SCORE_THRESHOLD = 0.8
# Icons are drawn at roughly the height of the text line; try a range around that.
ICON_HEIGHT_TO_ROW_HEIGHT_RATIOS = tuple(ratio / 100 for ratio in range(50, 120, 5))
# Blurring both images makes matching tolerant of small scaling and anti-aliasing differences.
BLUR_KERNEL_SIZE = (3, 3)
# Icons can sit at a row's edges where OCR found no text, so search a little beyond them.
# Wider margins pick up artwork next to the dialog, such as the portraits of tokens.
SEARCH_MARGIN_IN_ROW_HEIGHTS = 1.5
# Each row is scaled to this height before searching: small enough to be fast, big enough to keep icon detail.
NORMALIZED_ROW_HEIGHT = 28
MAXIMUM_OVERLAP_FOR_SEPARATE_MATCHES = 0.3
TEMPLATE_VARIANT_SEPARATOR = "__"
SILENT_ICON_PREFIX = "_"


@dataclass
class IconTemplate:
    spoken_name: str
    mask: np.ndarray
    scaled_masks: List[np.ndarray] = field(default_factory=list)


@dataclass
class IconMatch:
    spoken_name: str
    left: float
    top: float
    right: float
    bottom: float
    score: float

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def is_silent(self) -> bool:
        return self.spoken_name == ""


def spoken_name_from_file_stem(file_stem: str) -> str:
    if file_stem.startswith(SILENT_ICON_PREFIX):
        return ""
    base_name = file_stem.split(TEMPLATE_VARIANT_SEPARATOR)[0]
    return base_name.replace("_", " ").title()


def load_icon_templates(icon_directory: Path) -> List[IconTemplate]:
    templates = []
    for template_path in sorted(icon_directory.glob("*.png")):
        grayscale = cv2.imdecode(np.fromfile(str(template_path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        if grayscale is None:
            LOGGER.warning("Could not read icon template %s", template_path)
        else:
            mask = (grayscale > 127).astype(np.uint8) * 255
            templates.append(IconTemplate(spoken_name_from_file_stem(template_path.stem), mask))
    LOGGER.info("Loaded %d icon templates from %s", len(templates), icon_directory)
    return templates


def _overlap_ratio(first: IconMatch, second: IconMatch) -> float:
    overlap_width = max(0.0, min(first.right, second.right) - max(first.left, second.left))
    overlap_height = max(0.0, min(first.bottom, second.bottom) - max(first.top, second.top))
    overlap_area = overlap_width * overlap_height
    smallest_area = min(
        (first.right - first.left) * (first.bottom - first.top),
        (second.right - second.left) * (second.bottom - second.top),
    )
    return overlap_area / smallest_area if smallest_area > 0 else 0.0


def keep_best_non_overlapping_matches(matches: List[IconMatch]) -> List[IconMatch]:
    kept_matches: List[IconMatch] = []
    for match in sorted(matches, key=lambda candidate: candidate.score, reverse=True):
        overlaps_kept_match = any(
            _overlap_ratio(match, kept) > MAXIMUM_OVERLAP_FOR_SEPARATE_MATCHES for kept in kept_matches
        )
        if not overlaps_kept_match:
            kept_matches.append(match)
    return kept_matches


def _resize_template_to_height(mask: np.ndarray, target_height: int) -> np.ndarray:
    scale = target_height / mask.shape[0]
    target_width = max(1, int(round(mask.shape[1] * scale)))
    resized = cv2.resize(mask, (target_width, target_height), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(((resized > 127) * 255).astype(np.float32), BLUR_KERNEL_SIZE, 0)


def _get_scaled_templates(template: IconTemplate) -> List[np.ndarray]:
    """The template at every size it is searched at. Made once, because every row is searched at the same sizes."""
    if not template.scaled_masks:
        template.scaled_masks = [
            _resize_template_to_height(template.mask, max(int(round(NORMALIZED_ROW_HEIGHT * ratio)), 4))
            for ratio in ICON_HEIGHT_TO_ROW_HEIGHT_RATIOS
        ]
    return template.scaled_masks


@dataclass
class RowBand:
    """The area around one text row, scaled so the row is NORMALIZED_ROW_HEIGHT pixels tall."""
    mask: np.ndarray
    left: int
    top: int
    scale: float

    def to_screen_match(self, spoken_name: str, x: int, y: int, template_shape, score: float) -> IconMatch:
        template_height, template_width = template_shape
        return IconMatch(
            spoken_name=spoken_name,
            left=self.left + x / self.scale,
            top=self.top + y / self.scale,
            right=self.left + (x + template_width) / self.scale,
            bottom=self.top + (y + template_height) / self.scale,
            score=score,
        )


def _find_template_in_band(band: RowBand, template: IconTemplate) -> List[IconMatch]:
    matches = []
    for scaled_template in _get_scaled_templates(template):
        if scaled_template.shape[0] <= band.mask.shape[0] and scaled_template.shape[1] <= band.mask.shape[1]:
            scores = cv2.matchTemplate(band.mask, scaled_template, cv2.TM_CCOEFF_NORMED)
            # Flat (all black) windows give NaN or infinite scores; they are never a match.
            scores = np.nan_to_num(scores, nan=0.0, posinf=0.0, neginf=0.0)
            for y, x in zip(*np.where(scores >= MATCH_SCORE_THRESHOLD)):
                matches.append(band.to_screen_match(template.spoken_name, x, y, scaled_template.shape,
                                                    float(scores[y, x])))
    return matches


def _extract_row_band(grayscale_image: np.ndarray, row: TextRow) -> RowBand:
    margin = row.height * SEARCH_MARGIN_IN_ROW_HEIGHTS
    vertical_padding = row.height * 0.15
    band_left = int(max(0, row.left - margin))
    band_right = int(min(grayscale_image.shape[1], row.right + margin))
    band_top = int(max(0, row.top - vertical_padding))
    band_bottom = int(min(grayscale_image.shape[0], row.bottom + vertical_padding))
    band = grayscale_image[band_top:band_bottom, band_left:band_right]
    scale = NORMALIZED_ROW_HEIGHT / max(row.height, 1.0)
    if band.size:
        band = cv2.resize(band, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    band_mask = ((band > TEXT_BRIGHTNESS_THRESHOLD) * 255).astype(np.float32)
    return RowBand(cv2.GaussianBlur(band_mask, BLUR_KERNEL_SIZE, 0), band_left, band_top, scale)


def find_icons_in_row(grayscale_image: np.ndarray, row: TextRow,
                      templates: List[IconTemplate]) -> List[IconMatch]:
    band = _extract_row_band(grayscale_image, row)
    if band.mask.size == 0:
        return []
    candidate_matches = []
    for template in templates:
        candidate_matches.extend(_find_template_in_band(band, template))
    return sorted(keep_best_non_overlapping_matches(candidate_matches), key=lambda match: match.left)
