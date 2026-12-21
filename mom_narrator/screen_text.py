"""Turns a screenshot into the dialog text and button labels to read."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import cv2
import numpy as np

from .icon_detector import IconMatch, IconTemplate, find_icons_in_row
from .ocr_engine import OcrEngine, TextLine
from .row_text import build_block_text
from .text_corrections import fix_misread_numbers, fix_misread_punctuation
from .text_layout import TextBlock, TextRow, find_dialog_layout

# The text detector can miss a short piece right after an icon at the end of a line, such as the
# "+1)." in "(Lore +1).". Such a piece is at most a few characters, about 3 line heights wide.
TEXT_AFTER_ICON_WIDTH_IN_LINE_HEIGHTS = 3
MINIMUM_TEXT_AFTER_ICON_CONFIDENCE = 0.8


@dataclass
class ScreenText:
    main_text: str = ""
    button_labels: List[str] = field(default_factory=list)
    # Every line of text found anywhere on screen, such as a menu's title. Auto read uses it to spot menus.
    all_lines: List[str] = field(default_factory=list)


class ScreenTextReader:
    def __init__(self, ocr_engine: OcrEngine, icon_templates: List[IconTemplate]) -> None:
        self._ocr_engine = ocr_engine
        self._icon_templates = icon_templates

    def read_screen_text(self, image_bgr: np.ndarray) -> ScreenText:
        lines = self._ocr_engine.read_lines(image_bgr)
        layout = find_dialog_layout(lines, image_bgr.shape[0])
        all_lines = [line.text for line in lines]
        if layout.main_block is None:
            return ScreenText(all_lines=all_lines)
        grayscale_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        return ScreenText(
            all_lines=all_lines,
            main_text=self._read_block_with_icons(image_bgr, grayscale_image, layout.main_block),
            button_labels=[self._read_block_with_icons(image_bgr, grayscale_image, block)
                           for block in layout.button_blocks],
        )

    def _read_block_with_icons(self, image_bgr: np.ndarray, grayscale_image: np.ndarray, block: TextBlock) -> str:
        icons_by_row = [find_icons_in_row(grayscale_image, row, self._icon_templates) for row in block.rows]
        for row, row_icons in zip(block.rows, icons_by_row):
            self._add_text_missed_after_last_icon(image_bgr, row, row_icons)
        return fix_misread_punctuation(fix_misread_numbers(build_block_text(block, icons_by_row)))

    def _add_text_missed_after_last_icon(self, image_bgr: np.ndarray, row: TextRow, row_icons: List[IconMatch]) -> None:
        text_after_icon = self._read_text_after_last_icon(image_bgr, row, row_icons)
        if text_after_icon is not None:
            row.segments.append(text_after_icon)

    def _read_text_after_last_icon(self, image_bgr: np.ndarray, row: TextRow,
                                   row_icons: List[IconMatch]) -> Optional[TextLine]:
        """The text right of an icon that ends a row, when the detector found nothing there."""
        last_icon = max(row_icons, key=lambda icon: icon.right, default=None)
        if last_icon is None or last_icon.right <= row.right:
            return None
        left = int(round(last_icon.right))
        right = min(image_bgr.shape[1], int(round(last_icon.right + row.height * TEXT_AFTER_ICON_WIDTH_IN_LINE_HEIGHTS)))
        if right <= left:
            return None
        text_line = self._ocr_engine.read_region(image_bgr, left, int(round(row.top)), right, int(round(row.bottom)))
        if not text_line.text or text_line.confidence < MINIMUM_TEXT_AFTER_ICON_CONFIDENCE:
            return None
        return text_line
