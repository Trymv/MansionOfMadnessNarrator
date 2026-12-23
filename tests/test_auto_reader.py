import numpy as np

from mom_narrator.auto_reader import AutoReader, NewTextDetector, TextStatus, is_game_menu
from mom_narrator.screen_text import ScreenText
from mom_narrator.settings import clamp_auto_read_check_seconds

DIALOG = "You race through the incantation and the arcane gestures."
DIALOG_WITH_OCR_JITTER = "You race throuqh the incantation and the arcane qestures."
OTHER_DIALOG = "Bracing your hands on your knees, you gasp for breath."
SECONDS_BETWEEN_CHECKS = 0.75


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_detector():
    clock = FakeClock()
    return NewTextDetector(clock), clock


def observe_all(detector_and_clock, texts):
    detector, clock = detector_and_clock
    statuses = []
    for text in texts:
        clock.now += SECONDS_BETWEEN_CHECKS
        statuses.append(detector.observe_text(text) == TextStatus.SETTLED)
    return statuses


def test_new_text_is_read_once_it_has_settled_and_only_once():
    detector = make_detector()
    assert observe_all(detector, [DIALOG, DIALOG_WITH_OCR_JITTER, DIALOG, DIALOG]) == [False, True, False, False]


def test_text_still_appearing_is_not_read_until_it_stops_changing():
    detector = make_detector()
    assert observe_all(detector, ["You race through the", DIALOG, DIALOG]) == [False, False, True]


def test_a_short_label_is_not_a_dialog():
    detector = make_detector()
    assert observe_all(detector, ["Cultist", "Cultist", "Hunting Horror", "Hunting Horror"]) == [False] * 4


def test_text_read_with_a_key_is_not_read_again():
    detector = make_detector()
    detector[0].mark_as_read(DIALOG)
    assert observe_all(detector, [DIALOG, DIALOG, OTHER_DIALOG, OTHER_DIALOG]) == [False, False, False, True]


def test_same_text_is_read_again_only_after_the_dialog_closed():
    detector = make_detector()
    observe_all(detector, [DIALOG, DIALOG])
    assert observe_all(detector, ["", DIALOG, DIALOG]) == [False, False, False]
    assert observe_all(detector, ["", "", DIALOG, DIALOG]) == [False, False, False, True]


class FakeScreen:
    def __init__(self):
        self.enabled = True
        self.busy = False
        self.image = np.zeros((90, 160, 3), dtype=np.uint8)
        self.text = DIALOG
        self.recognize_count = 0
        self.read_texts = []
        self.prepared_texts = []
        self.clock = FakeClock()

    def check(self, auto_reader):
        self.clock.now += SECONDS_BETWEEN_CHECKS
        auto_reader.check_screen()

    def recognize(self, image):
        self.recognize_count += 1
        return ScreenText(main_text=self.text)

    def make_auto_reader(self):
        return AutoReader(
            is_enabled=lambda: self.enabled, is_reader_busy=lambda: self.busy,
            capture_game_image=lambda: self.image, recognize_screen_text=self.recognize,
            plan_segments=lambda screen_text: [screen_text.main_text],
            read_new_text=self.read_texts.append, detector=NewTextDetector(self.clock),
            prepare_new_text=self.prepared_texts.append, clock=self.clock,
        )


def test_watcher_reads_settled_text_and_skips_ocr_while_the_screen_is_unchanged():
    screen = FakeScreen()
    auto_reader = screen.make_auto_reader()
    for _ in range(3):
        screen.check(auto_reader)
    assert screen.read_texts == [[DIALOG]]
    assert screen.recognize_count == 1


def test_watcher_recognises_again_every_few_checks_in_case_a_small_dialog_appeared():
    screen = FakeScreen()
    screen.text = ""
    auto_reader = screen.make_auto_reader()
    for _ in range(4):
        screen.check(auto_reader)
    screen.text = DIALOG
    for _ in range(4):
        screen.check(auto_reader)
    assert screen.recognize_count == 2
    assert screen.read_texts == [[DIALOG]]


def test_watcher_rechecks_when_the_screen_changes_and_waits_while_reading_or_disabled():
    screen = FakeScreen()
    auto_reader = screen.make_auto_reader()
    screen.check(auto_reader)
    screen.check(auto_reader)
    screen.image = np.full((90, 160, 3), 200, dtype=np.uint8)
    screen.text = OTHER_DIALOG
    screen.busy = True
    screen.check(auto_reader)
    screen.busy = False
    screen.enabled = False
    screen.check(auto_reader)
    assert screen.recognize_count == 1
    screen.enabled = True
    screen.check(auto_reader)
    screen.check(auto_reader)
    assert screen.read_texts == [[DIALOG], [OTHER_DIALOG]]
    assert screen.recognize_count == 2


def test_nothing_is_read_while_the_game_is_not_in_front():
    screen = FakeScreen()
    screen.image = None
    auto_reader = screen.make_auto_reader()
    screen.check(auto_reader)
    screen.check(auto_reader)
    assert (screen.read_texts, screen.recognize_count) == ([], 0)


def test_menus_confirmations_and_the_message_log_are_recognised():
    assert is_game_menu(ScreenText("You must interrupt the ritual.", ["Resume Scenario"], ["CURRENT OBJECTIVE"]))
    assert is_game_menu(ScreenText("Closing one eye, you sight along the barrel.", [], ["Message Log", "3"]))
    assert is_game_menu(ScreenText("Are you sure you want to end the game?", ["Cancel", "End Game"]))
    assert is_game_menu(ScreenText("What type of weapon will you attack with?", ["Attack with a Firearm"]))
    assert is_game_menu(ScreenText("MANSIONS OF MADNESS SECONDEDITION", ["New Game", "Continue", "Quit"]))


def test_story_with_a_confirm_button_or_continue_is_not_a_menu():
    assert not is_game_menu(ScreenText("You dig through the dense paperwork.", [], ["0", "+", "Confirm"]))
    assert not is_game_menu(ScreenText(DIALOG, ["Continue"], [DIALOG, "Continue"]))


def test_a_menu_over_a_read_dialog_does_not_make_it_read_again():
    screen = FakeScreen()
    auto_reader = screen.make_auto_reader()
    screen.check(auto_reader)
    screen.check(auto_reader)
    menu = ScreenText("Closing one eye, you sight along the barrel and fire.", [], ["Message Log"])
    screen.recognize = lambda image: menu
    for brightness in (50, 100, 150):
        screen.image = np.full((90, 160, 3), brightness, dtype=np.uint8)
        screen.check(auto_reader)
    screen.recognize = lambda image: ScreenText(main_text=DIALOG)
    screen.image = np.zeros((90, 160, 3), dtype=np.uint8)
    screen.check(auto_reader)
    screen.check(auto_reader)
    assert screen.read_texts == [[DIALOG]]


def test_scenario_setup_screens_and_story_pages_are_skipped():
    assert is_game_menu(ScreenText("After a rash of disappearances, your investigation brings you.", ["1 of 24"],
                                   ["Select Scenario", "Cycle of Eternity", "DIFFICULTY"]))
    assert is_game_menu(ScreenText("The oldest and strongest emotion of mankind is fear.", ["Begin Scenario"]))
    assert is_game_menu(ScreenText("Return to Scenario Selection", [], ["Select Investigators", "Agatha Crane"]))
    assert is_game_menu(ScreenText("End the Investigator Phase?", ["Cancel", "Confirm"]))
    assert is_game_menu(ScreenText("End the Mythos Phase?"))
    assert is_game_menu(ScreenText("You slump into your office chair after another long day.", is_story_page=True))


def test_first_sight_of_new_text_prepares_its_voice_and_the_next_check_reads_it():
    screen = FakeScreen()
    auto_reader = screen.make_auto_reader()
    screen.check(auto_reader)
    assert (screen.prepared_texts, screen.read_texts) == ([[DIALOG]], [])
    screen.check(auto_reader)
    assert (screen.prepared_texts, screen.read_texts) == ([[DIALOG]], [[DIALOG]])


def test_a_dialog_counts_as_closed_after_a_time_not_after_a_number_of_checks():
    detector, clock = make_detector()
    for text in (DIALOG, DIALOG, "", "", ""):
        clock.now += 0.1
        detector.observe_text(text)
    assert detector.observe_text(DIALOG) == TextStatus.NOT_NEW
    detector.observe_text("")
    clock.now += 1.0
    detector.observe_text("")
    assert detector.observe_text(DIALOG) == TextStatus.FIRST_SEEN


def test_check_time_setting_is_kept_between_a_tenth_of_a_second_and_one_second():
    assert [clamp_auto_read_check_seconds(seconds) for seconds in (0.0, 0.1, 0.4, 1.0, 5.0)] == [0.1, 0.1, 0.4, 1.0, 1.0]


def test_the_loading_screen_quote_is_skipped_before_and_after_it_has_loaded():
    quote = "From even the greatest of horrors irony is seldom absent."
    assert is_game_menu(ScreenText(quote, ["Loading..."], [quote, "- H.P. Lovecraft, The Shunned House"]))
    assert is_game_menu(ScreenText(quote, [], [quote, "\u2013 H.P. Lovecraft"]))
    assert not is_game_menu(ScreenText("You lose your grip. -1 Health.", [], ["You lose your grip.", "-1 Health."]))


def test_puzzle_screens_are_skipped_but_a_monster_that_moves_is_read():
    counters = "Moves:12 Total Moves: 12"
    assert is_game_menu(ScreenText(counters, [], ["Skill:", "Moves:12", "Total Moves:", "12"]))
    assert is_game_menu(ScreenText("PUZZLE COMPLETED", ["Close"], ["PUZZLE COMPLETED", "Close"]))
    monster_text = "The Hunting Horror moves 3 spaces toward the investigator. Then it attacks that investigator."
    lines = ["The Hunting Horror", "moves 3 spaces toward the investigator.", "Then it attacks that investigator."]
    assert not is_game_menu(ScreenText(monster_text, ["The monster attacks."], lines))


def test_the_evade_check_question_is_skipped():
    lines = ["Resolve an Evade check?", "Confirm", "Warlock", "Cancel", "Attack", "Evade"]
    assert is_game_menu(ScreenText("Resolve an Evade check?", ["Confirm", "Cancel"], lines))


def test_the_steam_message_at_the_start_of_the_game_is_skipped():
    assert is_game_menu(ScreenText("Aces Steam featuresfrom the"))
    assert is_game_menu(ScreenText("Access Steam features from the in-game overlay"))
    assert not is_game_menu(ScreenText("Steam rises from the pipes and features of a face appear."))


def test_the_reminder_to_move_into_the_explored_area_is_skipped_but_a_longer_text_is_read():
    reminder = "You may move 1 space into the explored area."
    assert is_game_menu(ScreenText(reminder, ["Continue"], [reminder, "Continue"]))
    assert not is_game_menu(ScreenText(reminder + " A cold wind blows out the candles.", ["Continue"]))
