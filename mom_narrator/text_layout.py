"""Groups OCR lines into rows and blocks, then picks the dialog text and its buttons."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

from .ocr_engine import TextLine

MINIMUM_CONFIDENCE = 0.6
# Text smaller than this share of the screenshot height is UI noise, such as the FPS counter.
MINIMUM_LINE_HEIGHT_RATIO = 0.018
# Segments further apart than this many line heights are not on the same row of a dialog.
MAXIMUM_ROW_GAP_IN_LINE_HEIGHTS = 4.0
# A word-less piece (such as "; 2)." after an icon) must almost touch the text it continues;
# the gap can hold an icon, which is about one line height wide.
MAXIMUM_FRAGMENT_GAP_IN_LINE_HEIGHTS = 2.0
# Lines in one paragraph overlap slightly (gaps of -0.3 to -0.04 line heights in the game's dialogs); a blank
# line between paragraphs leaves a gap of 0.66-0.72. The limit sits halfway, so small differences between
# screenshots cannot move a paragraph break to the wrong side.
MAXIMUM_PARAGRAPH_LINE_GAP_IN_LINE_HEIGHTS = 0.3
# A paragraph after a blank line ("Then flip the Spell you attacked with.") starts about 0.7 line heights
# below the text; the closest buttons in the game's dialogs are 1.1 or more line heights away.
MAXIMUM_PARAGRAPH_BREAK_IN_LINE_HEIGHTS = 0.95
# Buttons belong to a dialog only when they are close below it.
MAXIMUM_BUTTON_DISTANCE_IN_LINE_HEIGHTS = 8.0

WORD_PATTERN = re.compile(r"[A-Za-z]{2,}")
# Paragraphs in a block's text are separated by a blank line, as on screen.
PARAGRAPH_BREAK = "\n\n"


@dataclass
class TextRow:
    """Segments on one visual line, ordered left to right."""

    segments: List[TextLine] = field(default_factory=list)

    @property
    def left(self) -> float:
        return min(segment.left for segment in self.segments)

    @property
    def right(self) -> float:
        return max(segment.right for segment in self.segments)

    @property
    def top(self) -> float:
        return min(segment.top for segment in self.segments)

    @property
    def bottom(self) -> float:
        return max(segment.bottom for segment in self.segments)

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def plain_text(self) -> str:
        return " ".join(segment.text for segment in self.segments)


@dataclass
class TextBlock:
    """Rows that belong to the same paragraph or button."""

    rows: List[TextRow] = field(default_factory=list)

    @property
    def left(self) -> float:
        return min(row.left for row in self.rows)

    @property
    def right(self) -> float:
        return max(row.right for row in self.rows)

    @property
    def top(self) -> float:
        return min(row.top for row in self.rows)

    @property
    def bottom(self) -> float:
        return max(row.bottom for row in self.rows)

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2

    @property
    def average_row_height(self) -> float:
        return sum(row.height for row in self.rows) / len(self.rows)

    @property
    def letter_count(self) -> int:
        return sum(len(re.findall(r"[A-Za-z]", row.plain_text)) for row in self.rows)


@dataclass
class DialogLayout:
    """The main dialog text and the buttons below it, before icons are resolved."""

    main_block: Optional[TextBlock]
    button_blocks: List[TextBlock]


def _is_clear_text(line: TextLine, image_height: int) -> bool:
    is_confident = line.confidence >= MINIMUM_CONFIDENCE
    is_large_enough = line.height >= image_height * MINIMUM_LINE_HEIGHT_RATIO
    return is_confident and is_large_enough


def is_readable_line(line: TextLine, image_height: int) -> bool:
    return _is_clear_text(line, image_height) and WORD_PATTERN.search(line.text) is not None


def is_text_fragment(line: TextLine, image_height: int) -> bool:
    """A piece without words, such as "; 2)." after an icon. Kept only when it sits next to dialog text."""
    return _is_clear_text(line, image_height) and WORD_PATTERN.search(line.text) is None


def attach_fragments_to_rows(rows: List[TextRow], fragments: List[TextLine]) -> None:
    """Adds word-less pieces to the row they continue. Pieces elsewhere, like numbers on the board, are dropped."""
    for fragment in fragments:
        matching_row = next((row for row in rows if _is_fragment_of_row(row, fragment)), None)
        if matching_row is not None:
            matching_row.segments.append(fragment)
            matching_row.segments.sort(key=lambda segment: segment.left)


def _is_fragment_of_row(row: TextRow, fragment: TextLine) -> bool:
    vertical_overlap = min(row.bottom, fragment.bottom) - max(row.top, fragment.top)
    horizontal_gap = max(fragment.left - row.right, row.left - fragment.right, 0)
    is_vertically_aligned = vertical_overlap > min(row.height, fragment.height) * 0.5
    return is_vertically_aligned and horizontal_gap < row.height * MAXIMUM_FRAGMENT_GAP_IN_LINE_HEIGHTS


def _is_on_same_row(row: TextRow, line: TextLine) -> bool:
    vertical_overlap = min(row.bottom, line.bottom) - max(row.top, line.top)
    smallest_height = min(row.height, line.height)
    horizontal_gap = max(line.left - row.right, row.left - line.right, 0)
    is_vertically_aligned = vertical_overlap > smallest_height * 0.5
    is_close_horizontally = horizontal_gap < smallest_height * MAXIMUM_ROW_GAP_IN_LINE_HEIGHTS
    return is_vertically_aligned and is_close_horizontally


def group_lines_into_rows(lines: List[TextLine]) -> List[TextRow]:
    rows: List[TextRow] = []
    for line in sorted(lines, key=lambda candidate: candidate.top):
        matching_row = next((row for row in rows if _is_on_same_row(row, line)), None)
        if matching_row is None:
            rows.append(TextRow(segments=[line]))
        else:
            matching_row.segments.append(line)
            matching_row.segments.sort(key=lambda segment: segment.left)
    return sorted(rows, key=lambda row: row.top)


def is_row_in_same_paragraph(row_above_bottom: float, row: TextRow) -> bool:
    return row.top - row_above_bottom < row.height * MAXIMUM_PARAGRAPH_LINE_GAP_IN_LINE_HEIGHTS


def _does_row_continue_block(block: TextBlock, row: TextRow) -> bool:
    overlaps_horizontally = row.left < block.right and row.right > block.left
    return overlaps_horizontally and is_row_in_same_paragraph(block.bottom, row)


def group_rows_into_blocks(rows: List[TextRow]) -> List[TextBlock]:
    blocks: List[TextBlock] = []
    for row in rows:
        matching_block = next((block for block in blocks if _does_row_continue_block(block, row)), None)
        if matching_block is None:
            blocks.append(TextBlock(rows=[row]))
        else:
            matching_block.rows.append(row)
    return blocks


def _is_button_of_main_block(candidate: TextBlock, main_block: TextBlock) -> bool:
    distance_below_main = candidate.top - main_block.bottom
    maximum_distance = main_block.average_row_height * MAXIMUM_BUTTON_DISTANCE_IN_LINE_HEIGHTS
    is_single_row = len(candidate.rows) == 1
    is_below_and_close = 0 <= distance_below_main <= maximum_distance
    is_horizontally_under_main = main_block.left <= candidate.center_x <= main_block.right
    return is_single_row and is_below_and_close and is_horizontally_under_main


def _is_next_paragraph(candidate: TextBlock, main_block: TextBlock) -> bool:
    """A block just above or below the main text, separated by no more than a blank line."""
    gap = max(candidate.top - main_block.bottom, main_block.top - candidate.bottom)
    overlaps_horizontally = candidate.left < main_block.right and candidate.right > main_block.left
    is_close = gap < main_block.average_row_height * MAXIMUM_PARAGRAPH_BREAK_IN_LINE_HEIGHTS
    return overlaps_horizontally and is_close


def merge_paragraphs_into_main_block(blocks: List[TextBlock], main_block: TextBlock) -> List[TextBlock]:
    """Adds the main text's other paragraphs to it; returns the blocks that are left."""
    remaining_blocks = [block for block in blocks if block is not main_block]
    paragraph = next((block for block in remaining_blocks if _is_next_paragraph(block, main_block)), None)
    while paragraph is not None:
        main_block.rows = sorted(main_block.rows + paragraph.rows, key=lambda row: row.top)
        remaining_blocks.remove(paragraph)
        paragraph = next((block for block in remaining_blocks if _is_next_paragraph(block, main_block)), None)
    return remaining_blocks


def find_dialog_layout(lines: List[TextLine], image_height: int) -> DialogLayout:
    readable_lines = [line for line in lines if is_readable_line(line, image_height)]
    rows = group_lines_into_rows(readable_lines)
    attach_fragments_to_rows(rows, [line for line in lines if is_text_fragment(line, image_height)])
    blocks = group_rows_into_blocks(rows)
    if not blocks:
        return DialogLayout(main_block=None, button_blocks=[])
    main_block = max(blocks, key=lambda block: block.letter_count)
    blocks = merge_paragraphs_into_main_block(blocks, main_block)
    button_blocks = [block for block in blocks if _is_button_of_main_block(block, main_block)]
    # Buttons side by side have slightly different tops, so sort by row band first, then left to right.
    button_blocks.sort(key=lambda block: (int(block.top // main_block.average_row_height), block.left))
    return DialogLayout(main_block=main_block, button_blocks=button_blocks)
