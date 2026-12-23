import pytest

from mom_narrator.text_corrections import fix_misread_numbers, fix_misread_punctuation


@pytest.mark.parametrize("misread, expected", [
    ("Then suffer I Horror (Will negates).", "Then suffer 1 Horror (Will negates)."),
    ("Suffer l Damage.", "Suffer 1 Damage."),
    ("your weapon roars back (Will; I).", "your weapon roars back (Will; 1)."),
    ("test your luck (Lore; O).", "test your luck (Lore; 0)."),
    ("Each investigator gains | Clue.", "Each investigator gains 1 Clue."),
    ("Move I space toward the door.", "Move 1 space toward the door."),
    ("Place I additional Search token.", "Place 1 additional Search token."),
])
def test_misread_numbers_are_fixed(misread, expected):
    assert fix_misread_numbers(misread) == expected


@pytest.mark.parametrize("correct_text", [
    "I have heard noises from the yard, but the door is locked!",
    "I think something bad is going to happen.",
    "Wait, I am not sure if he would want me trusting you with this (Influence).",
    "If I fail, I will suffer the consequences.",
    "Hall Corner 1 may reveal the adjacent area.",
])
def test_the_word_i_and_real_text_are_left_alone(correct_text):
    assert fix_misread_numbers(correct_text) == correct_text


def test_lost_parenthesis_before_a_skill_test_is_restored():
    assert fix_misread_punctuation("their meaning Lore; 1). If") == "their meaning (Lore; 1). If"
    assert fix_misread_punctuation("anything of interest Observation).") == "anything of interest (Observation)."
    assert fix_misread_punctuation("(Will; 2) and (Agility)") == "(Will; 2) and (Agility)"
    assert fix_misread_punctuation("Then suffer 2 Horror (Will negates).") == "Then suffer 2 Horror (Will negates)."


def test_full_stop_before_a_small_letter_is_dropped():
    assert fix_misread_punctuation("find yourself mumbling. unfamiliar words.") == \
        "find yourself mumbling unfamiliar words."
    assert fix_misread_punctuation("keeps the key in his... wait") == "keeps the key in his... wait"

def test_doubled_parenthesis_before_a_skill_test_is_made_single():
    assert fix_misread_punctuation("you gasp for breath ((Strength; 2). If") == "you gasp for breath (Strength; 2). If"
    assert fix_misread_punctuation("for breath ( (Strength; 2).") == "for breath (Strength; 2)."


def test_skill_name_in_front_of_a_bonus_moves_inside_the_brackets():
    assert fix_misread_punctuation("with your fists, knees, and forehead Strength (<+1). The monster") == (
        "with your fists, knees, and forehead (Strength +1). The monster")
    assert fix_misread_punctuation("magic words Lore (+1).") == "magic words (Lore +1)."


def test_capital_i_read_for_a_small_l_inside_a_sentence_is_fixed():
    assert fix_misread_punctuation("with sheer volume of Iead. You fire") == "with sheer volume of lead. You fire"
    assert fix_misread_punctuation("You may, Iater, Iook again.") == "You may, later, look again."


def test_real_words_starting_with_capital_i_stay():
    text = "If you pass, I am sure. It is in the Item, Influence and Investigator rules. Ia! Ia! Cthulhu."
    assert fix_misread_punctuation(text) == text


@pytest.mark.parametrize("misread, expected", [
    ("Suffer 3 Damage (Observation O+l negates).", "Suffer 3 Damage (Observation +1 negates)."),
    ("(Lore +I).", "(Lore +1)."),
    ("(Strength -|).", "(Strength -1)."),
    ("(Agility +2 negates).", "(Agility +2 negates)."),
    ("(Will negates).", "(Will negates)."),
    ("(Will; 2).", "(Will; 2)."),
])
def test_bonus_after_a_skill_icon_is_read_as_a_number(misread, expected):
    assert fix_misread_punctuation(misread) == expected


def test_two_dots_are_read_as_three():
    assert fix_misread_punctuation("keeps the key in his.. Wait, I am") == "keeps the key in his... Wait, I am"
    assert fix_misread_punctuation("in his\u2026 Wait") == "in his... Wait"
    assert fix_misread_punctuation("in his.. wait") == "in his... wait"


@pytest.mark.parametrize("misread, expected", [
    ("off its feet Strength 2). If you pass", "off its feet (Strength; 2). If you pass"),
    ("goes blank (Lore 2).", "goes blank (Lore; 2)."),
    ("discarded objects (Observation?; 2).", "discarded objects (Observation; 2)."),
    ("(Strength -1).", "(Strength -1)."),
    ("of your own Will. 2 things (or 3)", "of your own Will. 2 things (or 3)"),
])
def test_lost_or_extra_signs_in_a_skill_test_are_fixed(misread, expected):
    assert fix_misread_punctuation(misread) == expected


def test_a_skill_name_that_landed_after_its_bonus_goes_in_front_of_it():
    assert fix_misread_punctuation("Damage (+1 Agility negates).") == "Damage (Agility +1 negates)."
    assert fix_misread_punctuation("breath (+l Will).") == "breath (Will +1)."
    assert fix_misread_punctuation("Damage (Agility +1 negates).") == "Damage (Agility +1 negates)."
