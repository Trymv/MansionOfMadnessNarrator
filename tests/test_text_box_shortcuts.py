from mom_narrator.text_box_shortcuts import find_word_end, find_word_start


def test_a_word_is_removed_with_the_spaces_after_it():
    assert find_word_start("the old door", 12) == 8
    assert find_word_start("the old  ", 9) == 4
    assert find_word_start("the creature's", 14) == 4
    assert find_word_start("the old door", 6) == 4
    assert find_word_start("", 0) == 0


def test_the_word_after_the_cursor_ends_at_the_next_space():
    assert find_word_end("the old door", 3) == 7
    assert find_word_end("the old door", 12) == 12
