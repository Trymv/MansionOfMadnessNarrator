"""Turns a screenshot into the dialog text and button labels to read."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import statistics

import cv2
import numpy as np

from .icon_detector import IconMatch, IconTemplate, find_icons_in_row
from .ocr_engine import OcrEngine, TextLine
from .row_text import build_block_text
from .text_corrections import fix_misread_numbers, fix_misread_punctuation
from .text_layout import PARAGRAPH_BREAK, DialogLayout, TextBlock, TextRow, find_dialog_layout

# The text detector can miss a short piece right after an icon at the end of a line, such as the
# "+1)." in "(Lore +1).". Such a piece is at most a few characters, about 3 line heights wide.
TEXT_AFTER_ICON_WIDTH_IN_LINE_HEIGHTS = 3
MINIMUM_TEXT_AFTER_ICON_CONFIDENCE = 0.8
# A story page's text starts right of a picture; in-game dialogs, also left-aligned ones, start further left
# (35% of the width on the screenshots, against 46% for a story page).
STORY_PAGE_MINIMUM_LEFT_SHARE = 0.42
STORY_PAGE_MINIMUM_ROW_COUNT = 3
# Text in the picture, such as a newspaper's headlines, can join the page's text. The page itself still has most letters.
STORY_PAGE_MINIMUM_LETTER_SHARE = 0.75
# Left edges of left-aligned rows differ by less than this (italic quotes start a little further left).
LEFT_ALIGNED_MAXIMUM_LEFT_SPREAD_IN_LINE_HEIGHTS = 0.5


def is_story_page(block: TextBlock, image_width: int) -> bool:
    if len(block.rows) < STORY_PAGE_MINIMUM_ROW_COUNT or block.left < image_width * STORY_PAGE_MINIMUM_LEFT_SHARE:
        return False
    line_height = statistics.median(row.height for row in block.rows)
    row_lefts = [row.left for row in block.rows]
    return max(row_lefts) - min(row_lefts) < line_height * LEFT_ALIGNED_MAXIMUM_LEFT_SPREAD_IN_LINE_HEIGHTS


def find_story_page_layout(lines: List[TextLine], full_layout: DialogLayout, image_width: int,
                           image_height: int) -> Optional[DialogLayout]:
    """The layout of a story page without the text in its picture, or None when this is not a story page."""
    page_lines = [line for line in lines if line.left >= image_width * STORY_PAGE_MINIMUM_LEFT_SHARE]
    page_layout = find_dialog_layout(page_lines, image_height)
    page_block = page_layout.main_block
    if page_block is None or not is_story_page(page_block, image_width):
        return None
    has_most_letters = page_block.letter_count >= full_layout.main_block.letter_count * STORY_PAGE_MINIMUM_LETTER_SHARE
    return page_layout if has_most_letters else None


# On this screen the scenario's name sits above an ornament, too far above its description to join it.
SCENARIO_SCREEN_TITLE = "select scenario"


def find_scenario_name(lines: List[TextLine], main_block: TextBlock) -> Optional[TextLine]:
    """On the Select Scenario screen: the line just above the description and centred over it."""
    if not any(line.text.strip().lower() == SCENARIO_SCREEN_TITLE for line in lines):
        return None
    lines_above = [
        line for line in lines
        if line.bottom <= main_block.top and main_block.left <= line.center_x <= main_block.right
        and line.text.strip().lower() != SCENARIO_SCREEN_TITLE
    ]
    return max(lines_above, key=lambda line: line.bottom, default=None)


@dataclass
class ScreenText:
    main_text: str = ""
    button_labels: List[str] = field(default_factory=list)
    # Every line of text found anywhere on screen, such as a menu's title. Auto read uses it to spot menus.
    all_lines: List[str] = field(default_factory=list)
    # A scenario's introduction or ending: a full page of left-aligned text beside a picture, which the game
    # narrates itself. Auto read skips it.
    is_story_page: bool = False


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
        image_height, image_width = image_bgr.shape[:2]
        story_page_layout = find_story_page_layout(lines, layout, image_width, image_height)
        layout = story_page_layout or layout
        grayscale_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        main_text = self._read_block_with_icons(image_bgr, grayscale_image, layout.main_block)
        scenario_name = find_scenario_name(lines, layout.main_block)
        if scenario_name is not None:
            main_text = scenario_name.text + PARAGRAPH_BREAK + main_text
        return ScreenText(
            all_lines=all_lines,
            is_story_page=story_page_layout is not None,
            main_text=main_text,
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
