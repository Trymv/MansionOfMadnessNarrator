"""Fixes digits that OCR read as look-alike letters, such as "suffer I Horror" for "suffer 1 Horror".

A letter is only changed where a number is clearly meant, so the word "I" in normal sentences stays.
"""
from __future__ import annotations

import re

# Letters OCR confuses with the digit 1.
ONE_LOOKALIKE = r"[Il|]"
# Words that follow a count in the game's texts: "1 Damage", "1 additional Clue", "1 space".
COUNTED_WORDS = (
    "damage|horror|fear|clue|clues|space|spaces|token|tokens|item|items|success|successes|time|times|"
    "additional|more|fewer|less|investigator|investigators|monster|monsters|action|actions|die|dice|"
    "health|sanity|round|rounds|card|cards"
)
# Verbs that come before a count: "suffer 1", "gains 1", "move 1".
COUNTING_VERBS = (
    "suffer|suffers|gain|gains|lose|loses|heal|heals|discard|discards|spend|spends|move|moves|"
    "take|takes|draw|draws|add|adds|remove|removes|roll|rolls|place|places|reduce|reduces|deal|deals"
)

# The number after an icon's semicolon: "(Will; I)" -> "(Will; 1)", "(Will; O)" -> "(Will; 0)".
ICON_ONE_PATTERN = re.compile(rf"(;\s*){ONE_LOOKALIKE}(?=\s*\))")
ICON_ZERO_PATTERN = re.compile(r"(;\s*)O(?=\s*\))")
# "I Horror" -> "1 Horror". (?i:...) makes only the following word case-insensitive, not the look-alike.
COUNT_BEFORE_WORD_PATTERN = re.compile(rf"(?<![\w']){ONE_LOOKALIKE}(?=\s+(?i:{COUNTED_WORDS})\b)")
# "suffer I" -> "suffer 1"
COUNT_AFTER_VERB_PATTERN = re.compile(rf"\b((?i:{COUNTING_VERBS})\s+){ONE_LOOKALIKE}(?![\w'])")
# A number with a 1 read as a letter: "1856-i925" -> "1856-1925". Only in a group of three or more characters
# that holds at least two real digits, so words stay as they are.
NUMBER_WITH_ONE_LOOKALIKE_PATTERN = re.compile(r"(?<![\w])(?=[\dIil|]*\d[\dIil|]*\d)[\dIil|]{3,}(?![\w])")
ONE_LOOKALIKE_LETTERS = str.maketrans("Iil|", "1111")


# Skill names that the icon detector puts in the text, as in "(Observation)" or "(Will; 2)".
SKILL_NAMES = "Strength|Agility|Observation|Lore|Influence|Will"
# Two overlapping OCR pieces can both hold the "(" before an icon: "breath ((Strength; 2)".
DOUBLED_OPENING_PARENTHESIS_PATTERN = re.compile(r"\(\s*\(")
# The "(" right before an icon is often lost: "meaning Lore; 1)" -> "meaning (Lore; 1)".
SKILL_TEST_WITHOUT_PARENTHESIS_PATTERN = re.compile(rf"(?<![(\w])\b({SKILL_NAMES})(?=(?:;\s*\w{{1,2}}|\s+\d{{1,2}})?\s*\))")
# The semicolon after an icon can be lost, or get an extra sign: "(Lore 2)" and "(Observation?; 2)" -> "(Lore; 2)".
SKILL_TEST_SEPARATOR_PATTERN = re.compile(rf"\(({SKILL_NAMES})[^\w\s()+-]?;?\s*(?=\d{{1,2}}\s*\))")
# OCR can read an icon followed by a bonus as junk inside the brackets, so the skill name lands in front:
# "forehead Strength (<+1)" -> "forehead (Strength +1)".
SKILL_BEFORE_BONUS_PATTERN = re.compile(rf"\b({SKILL_NAMES})\s*\(\s*[^\w\s]*?\s*(?=[+-]\d)")
# OCR can skip an icon without leaving a gap, "(+1 negates)", so the skill name lands after its bonus:
# "(+1 Agility negates)" -> "(Agility +1 negates)". The game always puts the icon first.
SKILL_AFTER_BONUS_PATTERN = re.compile(rf"\(\s*([+-]\s*(?:\d|[Il|]))\s+({SKILL_NAMES})\b")
# OCR can also read the edge of an icon as an extra letter or sign before its bonus, and the 1 as a letter:
# "(Observation O+l negates)" -> "(Observation +1 negates)".
SKILL_BONUS_IN_BRACKETS_PATTERN = re.compile(rf"\(({SKILL_NAMES})\s+[^\s()+-]{{0,2}}\s*([+-])\s*(\d|[Il|])(?!\w)")
# OCR can lose one of the three dots: "keeps the key in his.. Wait". The game never writes two.
ELLIPSIS_PATTERN = re.compile("\\.{2,}|\u2026")
# OCR sometimes reads a small "l" at the start of a word as a capital "I": "volume of Iead". Only inside a
# sentence (after a small letter or a comma), and only before a vowel, which a word starting with "I" rarely
# has there; "Ia!" and words like "In" or "It" stay.
CAPITAL_I_FOR_SMALL_L_PATTERN = re.compile(r"(?<=[a-z,;] )I(?=[aeiouy][a-z]+\b)")
# OCR sometimes adds a full stop at the end of a line ("mumbling. unfamiliar words"). A sentence never
# starts with a small letter, so such a full stop is dropped; "..." is left alone.
STRAY_FULL_STOP_PATTERN = re.compile(r"(?<=\w)\.(?=\s+[a-z])")


def fix_misread_numbers(text: str) -> str:
    text = ICON_ONE_PATTERN.sub(r"\g<1>1", text)
    text = ICON_ZERO_PATTERN.sub(r"\g<1>0", text)
    text = COUNT_BEFORE_WORD_PATTERN.sub("1", text)
    text = NUMBER_WITH_ONE_LOOKALIKE_PATTERN.sub(lambda match: match.group(0).translate(ONE_LOOKALIKE_LETTERS), text)
    return COUNT_AFTER_VERB_PATTERN.sub(r"\g<1>1", text)


def fix_misread_punctuation(text: str) -> str:
    text = DOUBLED_OPENING_PARENTHESIS_PATTERN.sub("(", text)
    text = SKILL_AFTER_BONUS_PATTERN.sub(r"(\g<2> \g<1>", text)
    text = SKILL_TEST_WITHOUT_PARENTHESIS_PATTERN.sub(r"(\g<1>", text)
    text = SKILL_TEST_SEPARATOR_PATTERN.sub(r"(\g<1>; ", text)
    text = SKILL_BEFORE_BONUS_PATTERN.sub(r"(\g<1> ", text)
    text = SKILL_BONUS_IN_BRACKETS_PATTERN.sub(
        lambda match: f"({match.group(1)} {match.group(2)}{match.group(3).translate(ONE_LOOKALIKE_LETTERS)}", text)
    text = CAPITAL_I_FOR_SMALL_L_PATTERN.sub("l", text)
    text = ELLIPSIS_PATTERN.sub("...", text)
    return STRAY_FULL_STOP_PATTERN.sub("", text)
