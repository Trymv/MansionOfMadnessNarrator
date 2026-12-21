"""Years and number ranges are written as they are said."""
from mom_narrator.number_words import spell_out_years_and_ranges, year_to_words
from mom_narrator.text_corrections import fix_misread_numbers


def test_years_are_said_like_years():
    assert year_to_words(1856) == "eighteen fifty-six"
    assert year_to_words(1925) == "nineteen twenty-five"
    assert year_to_words(1900) == "nineteen hundred"
    assert year_to_words(1905) == "nineteen oh five"
    assert year_to_words(1910) == "nineteen ten"
    assert year_to_words(2000) == "two thousand"
    assert year_to_words(2005) == "two thousand five"
    assert year_to_words(2024) == "twenty twenty-four"


def test_a_range_is_read_with_to_and_its_years_as_years():
    assert spell_out_years_and_ranges('urn marked "Lilith Vanderbilt 1856-1925."') == (
        'urn marked "Lilith Vanderbilt eighteen fifty-six to nineteen twenty-five."')
    assert spell_out_years_and_ranges("Move 2-3 spaces.") == "Move 2 to 3 spaces."
    assert spell_out_years_and_ranges("In 1920, the house burned.") == "In nineteen twenty, the house burned."


def test_other_numbers_are_left_alone():
    for text in ("Lose 1,500 dollars.", "Roll 10000 times.", "(Will; 2)", "Suffer 1 Horror and -1 Health."):
        assert spell_out_years_and_ranges(text) == text


def test_a_one_read_as_a_letter_inside_a_number_is_fixed():
    assert fix_misread_numbers("Vanderbilt 1856-i925.") == "Vanderbilt 1856-1925."
    assert fix_misread_numbers("born in l9l2") == "born in 1912"
    assert fix_misread_numbers("Ill will, lil, Ia!") == "Ill will, lil, Ia!"
