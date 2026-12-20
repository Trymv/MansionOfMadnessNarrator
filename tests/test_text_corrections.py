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
