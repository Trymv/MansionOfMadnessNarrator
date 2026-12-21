import numpy as np

from mom_narrator.auto_reader import AutoReader, NewTextDetector, is_game_menu
from mom_narrator.screen_text import ScreenText

DIALOG = "You race through the incantation and the arcane gestures."
DIALOG_WITH_OCR_JITTER = "You race throuqh the incantation and the arcane qestures."
OTHER_DIALOG = "Bracing your hands on your knees, you gasp for breath."


def observe_all(detector, texts):
    return [detector.is_new_settled_text(text) for text in texts]


def test_new_text_is_read_once_it_has_settled_and_only_once():
    detector = NewTextDetector()
    assert observe_all(detector, [DIALOG, DIALOG_WITH_OCR_JITTER, DIALOG, DIALOG]) == [False, True, False, False]


def test_text_still_appearing_is_not_read_until_it_stops_changing():
    detector = NewTextDetector()
    assert observe_all(detector, ["You race through the", DIALOG, DIALOG]) == [False, False, True]


def test_a_short_label_is_not_a_dialog():
    detector = NewTextDetector()
    assert observe_all(detector, ["Cultist", "Cultist", "Hunting Horror", "Hunting Horror"]) == [False] * 4


def test_text_read_with_a_key_is_not_read_again():
    detector = NewTextDetector()
    detector.mark_as_read(DIALOG)
    assert observe_all(detector, [DIALOG, DIALOG, OTHER_DIALOG, OTHER_DIALOG]) == [False, False, False, True]


def test_same_text_is_read_again_only_after_the_dialog_closed():
    detector = NewTextDetector()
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

    def recognize(self, image):
        self.recognize_count += 1
        return ScreenText(main_text=self.text)

    def make_auto_reader(self):
        return AutoReader(
            is_enabled=lambda: self.enabled, is_reader_busy=lambda: self.busy,
            capture_game_image=lambda: self.image, recognize_screen_text=self.recognize,
            plan_segments=lambda screen_text: [screen_text.main_text],
            read_new_text=self.read_texts.append, detector=NewTextDetector(),
        )


def test_watcher_reads_settled_text_and_skips_ocr_while_the_screen_is_unchanged():
    screen = FakeScreen()
    auto_reader = screen.make_auto_reader()
    for _ in range(3):
        auto_reader.check_screen()
    assert screen.read_texts == [[DIALOG]]
    assert screen.recognize_count == 1


def test_watcher_recognises_again_every_few_checks_in_case_a_small_dialog_appeared():
    screen = FakeScreen()
    screen.text = ""
    auto_reader = screen.make_auto_reader()
    for _ in range(4):
        auto_reader.check_screen()
    screen.text = DIALOG
    for _ in range(4):
        auto_reader.check_screen()
    assert screen.recognize_count == 2
    assert screen.read_texts == [[DIALOG]]


def test_watcher_rechecks_when_the_screen_changes_and_waits_while_reading_or_disabled():
    screen = FakeScreen()
    auto_reader = screen.make_auto_reader()
    auto_reader.check_screen()
    auto_reader.check_screen()
    screen.image = np.full((90, 160, 3), 200, dtype=np.uint8)
    screen.text = OTHER_DIALOG
    screen.busy = True
    auto_reader.check_screen()
    screen.busy = False
    screen.enabled = False
    auto_reader.check_screen()
    assert screen.recognize_count == 1
    screen.enabled = True
    auto_reader.check_screen()
    auto_reader.check_screen()
    assert screen.read_texts == [[DIALOG], [OTHER_DIALOG]]
    assert screen.recognize_count == 2


def test_nothing_is_read_while_the_game_is_not_in_front():
    screen = FakeScreen()
    screen.image = None
    auto_reader = screen.make_auto_reader()
    auto_reader.check_screen()
    auto_reader.check_screen()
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
    auto_reader.check_screen()
    auto_reader.check_screen()
    menu = ScreenText("Closing one eye, you sight along the barrel and fire.", [], ["Message Log"])
    screen.recognize = lambda image: menu
    for brightness in (50, 100, 150):
        screen.image = np.full((90, 160, 3), brightness, dtype=np.uint8)
        auto_reader.check_screen()
    screen.recognize = lambda image: ScreenText(main_text=DIALOG)
    screen.image = np.zeros((90, 160, 3), dtype=np.uint8)
    auto_reader.check_screen()
    auto_reader.check_screen()
    assert screen.read_texts == [[DIALOG]]


def test_scenario_setup_screens_and_story_pages_are_skipped():
    assert is_game_menu(ScreenText("After a rash of disappearances, your investigation brings you.", ["1 of 24"],
                                   ["Select Scenario", "Cycle of Eternity", "DIFFICULTY"]))
    assert is_game_menu(ScreenText("Return to Scenario Selection", [], ["Select Investigators", "Agatha Crane"]))
    assert is_game_menu(ScreenText("End the Investigator Phase?", ["Cancel", "Confirm"]))
    assert is_game_menu(ScreenText("You slump into your office chair after another long day.", is_story_page=True))
