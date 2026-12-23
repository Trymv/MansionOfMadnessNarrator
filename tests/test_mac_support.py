"""The parts of the Mac version that can be tested on any computer."""
import sys
from pathlib import Path

from mom_narrator import user_folders
from mom_narrator.active_window import ActiveWindow, is_game_window
from mom_narrator.mac_permissions import INPUT_MONITORING, SCREEN_RECORDING, describe_missing_permissions
from mom_narrator.mac_window import find_largest_window_bounds


def make_window(process_id, width, height):
    return {"kCGWindowOwnerPID": process_id, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": width, "Height": height}}


def test_the_largest_window_of_the_program_is_the_game():
    windows = [make_window(7, 3000, 2000), make_window(5, 100, 20), make_window(5, 1512, 982), {"kCGWindowOwnerPID": 5}]
    assert find_largest_window_bounds(windows, 5)["Width"] == 1512
    assert find_largest_window_bounds(windows, 6) is None


def test_the_mac_game_is_recognised_by_steams_folder_whatever_its_program_is_called():
    steam = "/Users/player/Library/Application Support/Steam/steamapps/common/"
    assert is_game_window(ActiveWindow("MoM", program_path=steam + "Mansions of Madness/MoM.app"), "Mansions of Madness")
    assert is_game_window(ActiveWindow("", program_path="/Applications/Mansions of Madness.app"), "Mansions of Madness")
    assert not is_game_window(ActiveWindow("", program_path=steam + "Other Game/Other.app"), "Mansions of Madness")
    assert not is_game_window(ActiveWindow("Safari", program_path="/Applications/Safari.app"), "Mansions of Madness")


def test_a_mac_keeps_settings_and_data_in_application_support(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    expected_folder = Path.home() / "Library" / "Application Support" / "mom-narrator"
    assert user_folders.get_settings_folder() == expected_folder
    assert user_folders.get_data_folder() == expected_folder


def test_the_permission_message_names_what_is_missing():
    assert "Screen Recording and Input Monitoring." in describe_missing_permissions([SCREEN_RECORDING, INPUT_MONITORING])
    assert "permission for: Input Monitoring." in describe_missing_permissions([INPUT_MONITORING])
