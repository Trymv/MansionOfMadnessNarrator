from mom_narrator.read_text_panel import find_matches

READ_TEXT = "Speaking [male]: The door creaks open.\nSpeaking [female]: \"Close the DOOR (now)!\"\n"


def test_every_match_is_found_from_top_to_bottom_ignoring_case():
    assert find_matches(READ_TEXT, "door") == [("1.21", "1.25"), ("2.30", "2.34")]


def test_signs_are_searched_for_as_they_are():
    assert find_matches(READ_TEXT, "(now)!") == [("2.35", "2.41")]
    assert find_matches(READ_TEXT, ".") == [("1.37", "1.38")]


def test_nothing_is_found_without_a_search_text_or_a_match():
    assert find_matches(READ_TEXT, "") == []
    assert find_matches(READ_TEXT, "window") == []
