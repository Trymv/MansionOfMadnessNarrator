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


# Skill names that the icon detector puts in the text, as in "(Observation)" or "(Will; 2)".
SKILL_NAMES = "Strength|Agility|Observation|Lore|Influence|Will"
# Two overlapping OCR pieces can both hold the "(" before an icon: "breath ((Strength; 2)".
DOUBLED_OPENING_PARENTHESIS_PATTERN = re.compile(r"\(\s*\(")
# The "(" right before an icon is often lost: "meaning Lore; 1)" -> "meaning (Lore; 1)".
SKILL_TEST_WITHOUT_PARENTHESIS_PATTERN = re.compile(rf"(?<![(\w])\b({SKILL_NAMES})(?=(?:;\s*\w{{1,2}})?\s*\))")
# OCR sometimes adds a full stop at the end of a line ("mumbling. unfamiliar words"). A sentence never
# starts with a small letter, so such a full stop is dropped; "..." is left alone.
STRAY_FULL_STOP_PATTERN = re.compile(r"(?<=\w)\.(?=\s+[a-z])")


def fix_misread_numbers(text: str) -> str:
    text = ICON_ONE_PATTERN.sub(r"\g<1>1", text)
    text = ICON_ZERO_PATTERN.sub(r"\g<1>0", text)
    text = COUNT_BEFORE_WORD_PATTERN.sub("1", text)
    return COUNT_AFTER_VERB_PATTERN.sub(r"\g<1>1", text)


def fix_misread_punctuation(text: str) -> str:
    text = DOUBLED_OPENING_PARENTHESIS_PATTERN.sub("(", text)
    text = SKILL_TEST_WITHOUT_PARENTHESIS_PATTERN.sub(r"(\g<1>", text)
    return STRAY_FULL_STOP_PATTERN.sub("", text)
