from mom_narrator.screen_text import ScreenText
from mom_narrator.text_corrections import fix_misread_punctuation
from mom_narrator.settings import (
    HotkeySettings, Settings, assign_hotkey, describe_voice,
    reset_hotkeys_to_defaults, reset_to_defaults, settings_from_dictionary,
)
from mom_narrator.speech_planner import (
    CheckPart, ReadingMode, Speaker, SpeechOptions, Voice, plan_buttons, plan_speech, resolve_voice, split_into_sentences,
)


def plan(main_text, buttons=(), **option_values):
    options = SpeechOptions(**option_values)
    return plan_speech(ScreenText(main_text, list(buttons)), options)


def test_placement_sentences_are_skipped_by_default():
    segments = plan("You step into the house. Place your Investigator figures as indicated. Place an Explore token.")
    assert [segment.text for segment in segments] == ["You step into the house."]


def test_placement_sentences_are_read_when_enabled():
    segments = plan("You step into the house. Place an Explore token.", should_read_placement=True)
    assert len(segments) == 2


def test_placing_an_item_is_always_read():
    segments = plan("You spot something useful. Place the Convincing Dummy Common Item as indicated. "
                    "Place an Explore token.")
    assert [segment.text for segment in segments] == [
        "You spot something useful.", "Place the Convincing Dummy Common Item as indicated.",
    ]
    assert all(segment.shorten_gap_to_seconds is None for segment in segments)


def test_buttons_are_never_read_with_the_text():
    conversation = plan("Hello.", ['"Are you okay?"', '"Where is Mr. Vanderbilt?"', "Ignore him."])
    search = plan("A pile of papers sits on a table.", ["Cancel", "Search", "Continue"])
    assert [segment.text for segment in conversation + search] == ["Hello.", "A pile of papers sits on a table."]


def test_comma_before_a_short_ending_gets_a_pause():
    segments = plan("The creature lurches to the ground, dead. Hearing the monster's final fate, the old man in "
                    "the kitchen cautiously steps out. It costs 1,000 dollars.", comma_pause_seconds=0.3)
    assert [(segment.text, segment.shorten_gap_to_seconds) for segment in segments] == [
        ("The creature lurches to the ground,", None), ("dead.", 0.3),
        ("Hearing the monster's final fate, the old man in the kitchen cautiously steps out.", None),
        ("It costs 1,000 dollars.", None),
    ]


def test_commas_are_left_to_the_voice_by_default():
    segments = plan("The creature lurches to the ground, dead.")
    assert [segment.text for segment in segments] == ["The creature lurches to the ground, dead."]


def test_semicolon_ends_a_sentence_but_not_inside_a_skill_test():
    segments = plan("You charge it head-on (Agility; 2). If you fail, the beast reacts quickly, hurling you "
                    "backward; move 1 space away from the Dining Room.")
    assert [segment.text for segment in segments] == [
        "You charge it head-on", "(Agility; 2).", "If you fail, the beast reacts quickly, hurling you backward;",
        "move 1 space away from the Dining Room.",
    ]


def test_item_pick_up_reminder_is_skipped_unless_placement_is_read():
    text = "Place the Knife Common Item as indicated. An investigator can pick up an Item in his space as part of " \
           "the Trade action."
    assert [segment.text for segment in plan(text)] == ["Place the Knife Common Item as indicated."]
    assert len(plan(text, should_read_placement=True)) == 2


def test_a_skill_test_in_parentheses_gets_a_sentence_pause():
    segments = plan("You dig through the desk, looking for anything of interest (Observation).")
    assert [segment.text for segment in segments] == [
        "You dig through the desk, looking for anything of interest", "(Observation).",
    ]


def test_a_comma_inside_a_pass_sentence_does_not_start_a_new_part():
    segments = plan("Test Will (Will; 2). If you pass, good. If you fail, bad.", should_stop_on_checks=True,
                    comma_pause_seconds=0.3)
    parts = [segment.check_part for segment in segments]
    assert parts[0] == CheckPart.NONE
    assert CheckPart.PASS in parts and parts[-1] == CheckPart.FAIL


def test_the_buttons_key_reads_every_button_with_a_pause_between_them():
    buttons = plan_buttons(['"Are you okay?"', "0", "Try to lift it (Strength +1).", "Cancel"], pause_seconds=0.5)
    assert [segment.text for segment in buttons] == ["Are you okay?", "Try to lift it (Strength plus 1).", "Cancel"]
    assert [segment.pause_before_seconds for segment in buttons] == [0.0, 0.5, 0.5]
    assert all(segment.speaker == Speaker.CHOICE for segment in buttons)


def test_the_new_buttons_key_does_not_take_a_key_the_user_chose():
    assert settings_from_dictionary({"hotkeys": {"stop": "x"}}).hotkeys.read_buttons == "t"
    hotkeys = settings_from_dictionary({"hotkeys": {"stop": "t", "pause": "shift+t"}}).hotkeys
    assert (hotkeys.stop, hotkeys.pause, hotkeys.read_buttons) == ("t", "shift+t", "y")


def test_sentence_pause_goes_between_sentences_only():
    screen_text = ScreenText("One. Two. Three.", [])
    segments = plan(screen_text.main_text, sentence_pause_seconds=0.8)
    assert [segment.pause_before_seconds for segment in segments] == [0.0, 0.8, 0.8]


def test_old_settings_get_voices_that_still_exist():
    settings = settings_from_dictionary({"edge_female_voice": "en-GB-SoniaNeural", "edge_male_voice": "en-GB-RyanNeural"})
    assert settings.edge_female_voice == "en-US-MichelleNeural"
    assert settings.edge_male_voice == "en-US-BrianNeural"
    old_defaults = settings_from_dictionary({"settings_version": 2, "edge_female_voice": "en-US-AvaNeural",
                                             "edge_male_voice": "en-US-ChristopherNeural"})
    assert (old_defaults.edge_female_voice, old_defaults.edge_male_voice) == ("en-US-MichelleNeural",
                                                                               "en-US-BrianNeural")
    kept = settings_from_dictionary({"settings_version": 3, "edge_female_voice": "en-US-AvaNeural",
                                     "comma_pause_seconds": 0.15})
    assert kept.edge_female_voice == "en-US-AvaNeural"
    # The removed comma pause setting in an old settings file is ignored.
    assert not hasattr(kept, "comma_pause_seconds")


CHECK_TEXT = (
    "The creature roars, and as you pull the trigger, your weapon roars back (Will; 2). "
    "If you pass, your shots impact the creature. The monster suffers damage. "
    "If you fail, the noise overwhelms you."
)


def test_pass_and_fail_parts_are_marked_when_stopping_on_checks():
    segments = plan(CHECK_TEXT, ["Continue"], should_stop_on_checks=True)

    assert [segment.check_part for segment in segments] == [
        CheckPart.NONE, CheckPart.NONE, CheckPart.PASS, CheckPart.PASS, CheckPart.FAIL,
    ]


def test_check_still_stops_when_ocr_lost_the_end_of_the_sentence_before_it():
    text = "You hammer it with your fists (Strength If you pass, it suffers 3 damage. If you fail, nothing happens."
    segments = plan(text, should_stop_on_checks=True)
    assert [(segment.text, segment.check_part) for segment in segments] == [
        ("You hammer it with your fists", CheckPart.NONE),
        ("(Strength", CheckPart.NONE),
        ("If you pass, it suffers 3 damage.", CheckPart.PASS),
        ("If you fail, nothing happens.", CheckPart.FAIL),
    ]


def test_checks_are_not_marked_when_the_setting_is_off():
    segments = plan(CHECK_TEXT)
    assert all(segment.check_part == CheckPart.NONE for segment in segments)


def test_a_fail_sentence_without_a_pass_part_is_read_normally():
    segments = plan("Test Will. If you fail, suffer 1 Horror.", should_stop_on_checks=True)

    assert all(segment.check_part == CheckPart.NONE for segment in segments)


def test_quote_mark_misread_as_apostrophe_is_dropped():
    segments = plan("\"'Those ruffians took Mr. Vanderbilt to the yard.\"")
    assert segments[0].text == "Those ruffians took Mr. Vanderbilt to the yard."


def test_abbreviations_do_not_end_sentences():
    assert split_into_sentences("Where is Mr. Vanderbilt? He left.") == ["Where is Mr. Vanderbilt?", "He left."]


def test_quote_after_a_man_is_spoken_by_a_man():
    segments = plan('The old man brushes himself off. "You came just in time! Thank you.')
    assert [segment.speaker for segment in segments] == [Speaker.NARRATOR, Speaker.QUOTE_MALE, Speaker.QUOTE_MALE]


def test_quote_after_a_woman_is_spoken_by_a_woman_in_auto_mode():
    segments = plan('The maid looks up at him. "Run," she whispers.')
    quote = next(segment for segment in segments if segment.speaker != Speaker.NARRATOR)
    assert quote.speaker == Speaker.QUOTE_FEMALE
    assert resolve_voice(quote, ReadingMode.AUTO) == Voice.FEMALE
    assert resolve_voice(quote, ReadingMode.MALE) == Voice.MALE


def test_quote_uses_narration_after_it_when_nothing_comes_before():
    segments = plan('"Get out of my house!" the old woman screams.')
    assert segments[0].speaker == Speaker.QUOTE_FEMALE


def test_auto_mode_narration_is_male_and_fixed_modes_override_everything():
    segments = plan('The girl smiles. "Hello there."')
    assert resolve_voice(segments[0], ReadingMode.AUTO) == Voice.MALE
    assert resolve_voice(segments[1], ReadingMode.AUTO) == Voice.FEMALE
    assert resolve_voice(segments[0], ReadingMode.FEMALE) == Voice.FEMALE


def test_woman_narrator_setting_keeps_quotes_by_the_speakers_gender():
    segments = plan('The old man brushes himself off. "You came just in time!"')
    assert resolve_voice(segments[0], ReadingMode.AUTO, narrator_voice=Voice.FEMALE) == Voice.FEMALE
    assert resolve_voice(segments[1], ReadingMode.AUTO, narrator_voice=Voice.FEMALE) == Voice.MALE


def test_quote_without_a_known_speaker_uses_the_narrator_voice():
    segments = plan('"Who goes there?"')
    assert segments[0].speaker == Speaker.QUOTE_UNKNOWN
    assert resolve_voice(segments[0], ReadingMode.AUTO) == Voice.MALE
    assert resolve_voice(segments[0], ReadingMode.AUTO, narrator_voice=Voice.FEMALE) == Voice.FEMALE


def test_paragraph_after_the_fail_part_is_read_after_either_outcome():
    text = ("You focus on the creature (Lore; 1). If you pass, it suffers damage. If you fail, the words leave "
            "your mind.\n\nThen flip the Spell you attacked with.")
    segments = plan(text, should_stop_on_checks=True)
    assert [(segment.text, segment.check_part) for segment in segments][-2:] == [
        ("If you fail, the words leave your mind.", CheckPart.FAIL),
        ("Then flip the Spell you attacked with.", CheckPart.AFTER_CHECK),
    ]

def test_reset_to_defaults_changes_the_same_settings_object_but_keeps_the_keys():
    settings = settings_from_dictionary({"settings_version": 4, "read_placement": True,
                                         "edge_male_voice": "en-US-GuyNeural", "hotkeys": {"read_male": "n"}})
    reset_to_defaults(settings)
    assert settings.hotkeys.read_male == "n"
    settings.hotkeys = HotkeySettings()
    assert settings == Settings()


def test_reset_to_defaults_keeps_folded_sections_folded():
    settings = Settings(is_keys_list_shown=False, is_voices_list_shown=False, volume_percent=40)
    reset_to_defaults(settings)
    assert (settings.is_keys_list_shown, settings.is_settings_list_shown, settings.is_voices_list_shown) == (
        False, True, False)
    assert settings.volume_percent == 100


def test_restoring_default_keys_leaves_other_settings():
    settings = settings_from_dictionary({"volume_percent": 40, "hotkeys": {"read_male": "n", "stop": "x"}})
    reset_hotkeys_to_defaults(settings)
    assert (settings.hotkeys, settings.volume_percent) == (HotkeySettings(), 40)


def test_a_new_key_already_in_use_swaps_with_the_old_key():
    hotkeys = HotkeySettings()
    assert assign_hotkey(hotkeys, "stop", "p") == "pause"
    assert (hotkeys.stop, hotkeys.pause) == ("p", "c")
    assert assign_hotkey(hotkeys, "stop", "x") is None
    assert hotkeys.stop == "x"
    assert assign_hotkey(hotkeys, "stop", "x") is None


def test_skill_test_after_a_doubled_parenthesis_still_gets_its_pause():
    segments = plan(fix_misread_punctuation("Bracing your hands on your knees, you gasp for breath ((Strength; 2). "
                                            "If you pass, cool air fills your chest."))
    assert [segment.text for segment in segments][:2] == [
        "Bracing your hands on your knees, you gasp for breath", "(Strength; 2).",
    ]


def test_skill_bonus_is_its_own_part_and_plus_is_spoken():
    segments = plan("You race through the incantation, putting your own spin on the magic words (Lore +1). "
                    "The monster suffers damage equal to your test result.")
    assert [segment.text for segment in segments] == [
        "You race through the incantation, putting your own spin on the magic words", "(Lore plus 1).",
        "The monster suffers damage equal to your test result.",
    ]


def test_voices_get_readable_names():
    assert describe_voice("en-GB-OliverNeural") == "Oliver (British)"
    assert describe_voice("en-US-MichelleNeural") == "Michelle (American, storyteller)"
    assert describe_voice("custom") == "custom"



def test_strength_bonus_gets_its_pause():
    segments = plan(fix_misread_punctuation(
        "You swing wildly with your fists, knees, and forehead Strength (<+1). The monster suffers damage."))
    assert [segment.text for segment in segments] == [
        "You swing wildly with your fists, knees, and forehead", "(Strength plus 1).", "The monster suffers damage.",
    ]


def test_old_stop_key_s_moves_to_c_but_a_chosen_key_stays():
    assert settings_from_dictionary({"settings_version": 4, "hotkeys": {"stop": "s"}}).hotkeys.stop == "c"
    assert settings_from_dictionary({"settings_version": 4, "hotkeys": {"stop": "x"}}).hotkeys.stop == "x"
    assert Settings().hotkeys.stop == "c"


def test_a_quoted_name_or_label_is_read_as_part_of_the_sentence():
    for text in ('A wood plaque marked "Library" is fastened to the center of the door.',
                 'A wooden plaque marked "W.C." adorns the door to the hall bathroom.',
                 'The note is signed "Lilith".',
                 'A wood plaque marked \u201cLibrary\u201d is fastened to the center of the door.'):
        segments = plan(text)
        assert [segment.speaker for segment in segments] == [Speaker.NARRATOR], text
        assert segments[0].text == text.replace("\u201c", '"').replace("\u201d", '"')


def test_short_speech_is_still_spoken_by_the_speaker():
    for text, speaker in (('The maid looks up. "No!" she gasps.', Speaker.QUOTE_FEMALE),
                          ('The butler bows. "Wait," he says.', Speaker.QUOTE_MALE),
                          ('The old man sighs. "Not again." He sits down.', Speaker.QUOTE_MALE),
                          ('The girl smiles. \u201cHello there.\u201d', Speaker.QUOTE_FEMALE)):
        segments = plan(text)
        assert speaker in [segment.speaker for segment in segments], text


def test_three_dots_get_an_extra_half_second_before_what_follows():
    segments = plan('"The key is in his... Wait, I am not sure. Go."')
    assert [(segment.text, segment.pause_before_seconds) for segment in segments] == [
        ("The key is in his...", 0.0), ("Wait, I am not sure.", 0.5), ("Go.", 0.0)]


def test_titles_before_a_name_are_spoken_without_a_full_stop():
    from mom_narrator.tts_engines import write_titles_without_full_stop

    assert write_titles_without_full_stop("Mr. Vanderbilt, Mrs. Ellis, Ms. Hale and Dr. Armitage left. Go.") == (
        "Mr Vanderbilt, Mrs Ellis, Ms Hale and Doctor Armitage left. Go.")
    assert write_titles_without_full_stop("He waits for the Dr. in the hall.") == "He waits for the Dr. in the hall."
