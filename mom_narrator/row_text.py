"""Builds readable text for a row of OCR segments, putting detected icon names where the icons are.

OCR reads an inline icon as junk ("(=", "N", "M") or skips it. When an icon sits inside an OCR
segment, its position in the text is estimated from its x position, and nearby junk is replaced.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from .icon_detector import IconMatch
from .ocr_engine import TextLine
from .text_layout import PARAGRAPH_BREAK, TextBlock, TextRow, is_row_in_same_paragraph

TOKEN_PATTERN = re.compile(r"\S+")
JUNK_PREFIX_PATTERN = re.compile(r"^\(*")
JUNK_SUFFIX_PATTERN = re.compile(r"[);:,.!?\"'Ã¢â‚¬Â]*$")
REAL_SINGLE_LETTER_WORDS = {"a", "A", "I"}
CLOSING_PUNCTUATION = set(";:,.!?)")
MAXIMUM_JUNK_CAPITALS = 3
# How many characters away from the estimated icon position a junk token may be.
MAXIMUM_JUNK_DISTANCE_IN_CHARACTERS = 4


@dataclass
class _PositionedText:
    left: float
    text: str
    is_icon: bool = False


@dataclass
class _TokenParts:
    prefix: str
    core: str
    suffix: str


def split_token_into_parts(token: str) -> _TokenParts:
    prefix = JUNK_PREFIX_PATTERN.match(token).group(0)
    remainder = token[len(prefix):]
    suffix = JUNK_SUFFIX_PATTERN.search(remainder).group(0)
    core = remainder[:len(remainder) - len(suffix)]
    return _TokenParts(prefix, core, suffix)


def is_icon_junk(core: str) -> bool:
    """OCR reads icons as symbols or as short runs of capitals, such as "N", "M" or "QD"."""
    has_no_letters_or_digits = not any(character.isalnum() for character in core)
    is_short_capital_run = (
        0 < len(core) <= MAXIMUM_JUNK_CAPITALS and core.isalpha() and core.isupper()
        and core not in REAL_SINGLE_LETTER_WORDS
    )
    return core == "" or has_no_letters_or_digits or is_short_capital_run


def _distance_to_token(token_match: re.Match, character_index: int) -> int:
    if token_match.start() <= character_index <= token_match.end():
        return 0
    return min(abs(token_match.start() - character_index), abs(token_match.end() - character_index))


@dataclass
class _JunkSpan:
    start: int
    end: int
    prefix: str
    suffix: str


def _is_junk_token(token_match: re.Match) -> bool:
    return is_icon_junk(split_token_into_parts(token_match.group(0)).core)


def _find_nearest_junk_span(text: str, character_index: int) -> Optional[_JunkSpan]:
    """The junk token nearest the icon, merged with junk right next to it: "( )." becomes one span."""
    tokens = list(TOKEN_PATTERN.finditer(text))
    nearby_junk_indices = [
        index for index, token_match in enumerate(tokens)
        if _is_junk_token(token_match)
        and _distance_to_token(token_match, character_index) <= MAXIMUM_JUNK_DISTANCE_IN_CHARACTERS
    ]
    if not nearby_junk_indices:
        return None
    nearest_index = min(nearby_junk_indices, key=lambda index: _distance_to_token(tokens[index], character_index))
    first_index = nearest_index
    while first_index > 0 and _is_junk_token(tokens[first_index - 1]):
        first_index -= 1
    last_index = nearest_index
    while last_index + 1 < len(tokens) and _is_junk_token(tokens[last_index + 1]):
        last_index += 1
    return _JunkSpan(
        start=tokens[first_index].start(),
        end=tokens[last_index].end(),
        prefix=split_token_into_parts(tokens[first_index].group(0)).prefix,
        suffix=split_token_into_parts(tokens[last_index].group(0)).suffix,
    )


def _nearest_word_boundary(text: str, character_index: int) -> int:
    boundaries = [0, len(text)] + [match.start() for match in re.finditer(r" ", text)]
    return min(boundaries, key=lambda boundary: abs(boundary - character_index))


def _join_words(*words: str) -> str:
    return " ".join(word for word in words if word)


def insert_icon_name_into_text(text: str, character_index: int, spoken_name: str) -> str:
    junk_span = _find_nearest_junk_span(text, character_index)
    if junk_span is not None:
        replacement = junk_span.prefix + spoken_name + junk_span.suffix
        return _join_words(text[:junk_span.start].rstrip(), replacement, text[junk_span.end:].lstrip())
    if spoken_name == "":
        return text
    boundary = _nearest_word_boundary(text, character_index)
    return _join_words(text[:boundary].rstrip(), spoken_name, text[boundary:].lstrip())


def _estimate_character_index(segment: TextLine, icon: IconMatch) -> int:
    relative_position = (icon.center_x - segment.left) / max(segment.width, 1.0)
    return int(round(relative_position * len(segment.text)))


def _is_icon_inside_segment(segment: TextLine, icon: IconMatch) -> bool:
    return segment.left <= icon.center_x <= segment.right


def _apply_icons_inside_segment(segment: TextLine, icons: List[IconMatch]) -> str:
    text = segment.text
    # Right to left, so earlier insertions do not shift the positions of later ones.
    for icon in sorted(icons, key=lambda match: match.center_x, reverse=True):
        text = insert_icon_name_into_text(text, _estimate_character_index(segment, icon), icon.spoken_name)
    return text


def _add_missing_opening_parenthesis(text_before: str, icon_name: str, text_after: str) -> str:
    """OCR often drops the "(" in front of an icon, as in "Horror | negates).": put it back."""
    closes_without_opening = text_after.find(")") != -1 and (
        text_after.find("(") == -1 or text_after.find(")") < text_after.find("(")
    )
    if closes_without_opening and not text_before.endswith("("):
        return "(" + icon_name
    return icon_name


def build_row_text(row: TextRow, icons: List[IconMatch]) -> str:
    positioned_texts: List[_PositionedText] = []
    gap_icons = [icon for icon in icons if not any(_is_icon_inside_segment(segment, icon) for segment in row.segments)]
    for segment in row.segments:
        segment_icons = [icon for icon in icons if _is_icon_inside_segment(segment, icon)]
        positioned_texts.append(_PositionedText(segment.left, _apply_icons_inside_segment(segment, segment_icons)))
    for icon in gap_icons:
        if not icon.is_silent:
            positioned_texts.append(_PositionedText(icon.left, icon.spoken_name, is_icon=True))
    positioned_texts.sort(key=lambda positioned: positioned.left)
    return _join_positioned_texts(positioned_texts)


def _join_positioned_texts(positioned_texts: List[_PositionedText]) -> str:
    words = []
    for index, positioned in enumerate(positioned_texts):
        text = positioned.text
        if positioned.is_icon:
            text_before = words[-1] if words else ""
            text_after = positioned_texts[index + 1].text if index + 1 < len(positioned_texts) else ""
            text = _add_missing_opening_parenthesis(text_before, text, text_after)
        words.append(text)
    return _join_words_keeping_parentheses_tight([word for word in words if word])


def _join_words_keeping_parentheses_tight(words: List[str]) -> str:
    """Joins 'this (' and 'Influence).' as 'this (Influence).' rather than 'this ( Influence).',
    and '(Strength' and '; 2).' as '(Strength; 2).'"""
    joined_text = ""
    for word in words:
        is_tight = not joined_text or joined_text.endswith("(") or word[:1] in CLOSING_PUNCTUATION
        separator = "" if is_tight else " "
        joined_text += separator + word
    return joined_text


def join_rows_into_paragraph(row_texts: List[str]) -> str:
    paragraph = ""
    for row_text in row_texts:
        ends_with_hyphenated_word = paragraph.endswith("-") and row_text[:1].islower()
        if ends_with_hyphenated_word:
            paragraph = paragraph[:-1] + row_text
        else:
            paragraph = _join_words(paragraph, row_text)
    return re.sub(r"\s+", " ", paragraph).strip()


def build_block_text(block: TextBlock, icons_by_row: List[List[IconMatch]]) -> str:
    """The block's text, with a blank line between paragraphs."""
    paragraphs: List[List[str]] = [[]]
    for row_index, (row, row_icons) in enumerate(zip(block.rows, icons_by_row)):
        if row_index > 0 and not is_row_in_same_paragraph(block.rows[row_index - 1].bottom, row):
            paragraphs.append([])
        paragraphs[-1].append(build_row_text(row, row_icons))
    return PARAGRAPH_BREAK.join(join_rows_into_paragraph(row_texts) for row_texts in paragraphs)
