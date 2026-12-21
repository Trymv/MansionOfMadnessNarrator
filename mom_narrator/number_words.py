"""Writes years and number ranges as they are said, so every voice reads them the same way.

"1856-1925" is read "eighteen fifty-six to nineteen twenty-five"; without this, some voices read a year
as "one thousand eight hundred fifty-six" and a range as "1856 minus 1925".
"""
from __future__ import annotations

import re

ONES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
)
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
# "2-3 spaces", "1856-1925" (also with an en or em dash). Not "-1" alone or a "(Will; 2)" test.
NUMBER_RANGE_PATTERN = re.compile("(?<!\\d)(?<!\\d[.,])(\\d+)\\s*[-\u2013\u2014]\\s*(\\d+)(?!\\d|[.,]\\d)")
# A four-digit number from 1100 to 2099 is a year in the game's 1920s stories. Not part of a longer number
# such as "1,500" or "10000"; a comma or full stop after the year is fine.
YEAR_PATTERN = re.compile(r"(?<!\d)(?<!\d[.,])(1[1-9]\d\d|20\d\d)(?!\d|[.,]\d)")
FIRST_YEAR_READ_AS_TWO_PAIRS_AFTER_2000 = 2010


def number_below_hundred_to_words(number: int) -> str:
    if number < len(ONES):
        return ONES[number]
    tens, ones = divmod(number, 10)
    return TENS[tens] if ones == 0 else f"{TENS[tens]}-{ONES[ones]}"


def year_to_words(year: int) -> str:
    """1856 -> "eighteen fifty-six", 1900 -> "nineteen hundred", 1905 -> "nineteen oh five",
    2005 -> "two thousand five", 2024 -> "twenty twenty-four"."""
    century, rest = divmod(year, 100)
    if 2000 <= year < FIRST_YEAR_READ_AS_TWO_PAIRS_AFTER_2000:
        return "two thousand" if rest == 0 else f"two thousand {ONES[rest]}"
    if rest == 0:
        return f"{number_below_hundred_to_words(century)} hundred"
    if rest < 10:
        return f"{number_below_hundred_to_words(century)} oh {ONES[rest]}"
    return f"{number_below_hundred_to_words(century)} {number_below_hundred_to_words(rest)}"


def spell_out_years_and_ranges(text: str) -> str:
    text = NUMBER_RANGE_PATTERN.sub(r"\1 to \2", text)
    return YEAR_PATTERN.sub(lambda match: year_to_words(int(match.group(1))), text)
