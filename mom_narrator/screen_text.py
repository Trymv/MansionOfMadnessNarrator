"""Turns a screenshot into the dialog text and button labels to read."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

import cv2
import numpy as np

from .icon_detector import IconTemplate, find_icons_in_row
from .ocr_engine import OcrEngine
from .row_text import build_block_text
from .text_corrections import fix_misread_numbers, fix_misread_punctuation
from .text_layout import TextBlock, find_dialog_layout


@dataclass
class ScreenText:
    main_text: str = ""
    button_labels: List[str] = field(default_factory=list)


class ScreenTextReader:
    def __init__(self, ocr_engine: OcrEngine, icon_templates: List[IconTemplate]) -> None:
        self._ocr_engine = ocr_engine
        self._icon_templates = icon_templates

    def read_screen_text(self, image_bgr: np.ndarray) -> ScreenText:
        lines = self._ocr_engine.read_lines(image_bgr)
        layout = find_dialog_layout(lines, image_bgr.shape[0])
        if layout.main_block is None:
            return ScreenText()
        grayscale_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        return ScreenText(
            main_text=self._read_block_with_icons(grayscale_image, layout.main_block),
            button_labels=[self._read_block_with_icons(grayscale_image, block) for block in layout.button_blocks],
        )

    def _read_block_with_icons(self, grayscale_image: np.ndarray, block: TextBlock) -> str:
        icons_by_row = [find_icons_in_row(grayscale_image, row, self._icon_templates) for row in block.rows]
        return fix_misread_punctuation(fix_misread_numbers(build_block_text(block, icons_by_row)))
