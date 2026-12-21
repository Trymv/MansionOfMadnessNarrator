"""Auto read only looks at the screen while the game is the window in front."""
from mom_narrator.active_window import ActiveWindow, is_game_window
from mom_narrator.app import build_auto_read_focus_check
from mom_narrator.settings import Settings


def make_check(**setting_values):
    settings = Settings(**setting_values)
    statuses = []
    front_window = {"window": ActiveWindow("Mansions of Madness")}
    check = build_auto_read_focus_check(settings, statuses.append, lambda: front_window["window"])
    return check, front_window, statuses


def test_auto_read_pauses_while_another_window_is_in_front_and_says_so_once():
    is_game_in_front, front_window, statuses = make_check()
    assert is_game_in_front()
    front_window["window"] = ActiveWindow("r/MansionsOfMadness2E - Reddit")
    assert not is_game_in_front()
    assert not is_game_in_front()
    front_window["window"] = ActiveWindow("Mansions of Madness")
    assert is_game_in_front()
    assert statuses == ["Auto read paused: the game is not the window in front", "Auto read is back on"]


def test_the_narrator_window_does_not_count_as_the_game():
    is_game_in_front, front_window, _ = make_check()
    front_window["window"] = ActiveWindow("MoM Narrator")
    assert not is_game_in_front()


def test_auto_read_works_everywhere_with_the_setting_off_or_without_a_known_active_window():
    is_game_in_front, front_window, _ = make_check(only_when_game_focused=False)
    front_window["window"] = ActiveWindow("Reddit")
    assert is_game_in_front()
    is_game_in_front, front_window, _ = make_check()
    front_window["window"] = None
    assert is_game_in_front()


def test_the_game_is_recognised_by_its_program_and_not_by_a_browser_tab_title():
    game = ActiveWindow("Mansions of Madness",
                        program_path=r"D:\games\steam\steam\steamapps\common\Mansions of Madness\Mansions of Madness.exe")
    reddit_tab = ActiveWindow("Mansions Of Madness 2E : r/MansionsOfMadness2E - Google Chrome",
                              program_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    proton_game = ActiveWindow("Mansions of Madness",
                               program_path=r"Z:\home\player\.steam\steamapps\common\Mansions of Madness\Mansions of Madness.exe")
    assert is_game_window(game, "Mansions of Madness")
    assert not is_game_window(reddit_tab, "Mansions of Madness")
    assert is_game_window(proton_game, "Mansions of Madness")
    assert is_game_window(ActiveWindow("Mansions of Madness"), "Mansions of Madness")


def test_auto_read_pauses_on_the_reddit_tab():
    is_game_in_front, front_window, _ = make_check()
    front_window["window"] = ActiveWindow("Mansions Of Madness 2E : r/MansionsOfMadness2E - Google Chrome",
                                          program_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    assert not is_game_in_front()
