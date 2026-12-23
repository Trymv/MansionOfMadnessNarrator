"""Key presses are fed straight to the listener's handlers; the listener thread is never started."""
import pytest
from pynput import keyboard

from mom_narrator import hotkeys
from mom_narrator.hotkeys import HotkeyListener, describe_hotkey, hotkey_from_key_press


def make_listener(pressed):
    actions = {"r": lambda: pressed.append("r"), "Shift + R": lambda: pressed.append("shift+r"),
               "f": lambda: pressed.append("f")}
    return HotkeyListener(actions, lambda: True)


def tap(listener, key):
    listener._on_press(key)
    listener._on_release(key)


def test_shift_r_and_r_trigger_different_actions():
    pressed = []
    listener = make_listener(pressed)
    tap(listener, keyboard.KeyCode.from_char("r"))
    listener._on_press(keyboard.Key.shift)
    tap(listener, keyboard.KeyCode.from_char("R"))
    listener._on_release(keyboard.Key.shift)
    tap(listener, keyboard.KeyCode.from_char("r"))
    assert pressed == ["r", "shift+r", "r"]


def test_a_letter_with_shift_and_no_shift_key_does_nothing():
    pressed = []
    listener = make_listener(pressed)
    listener._on_press(keyboard.Key.shift_r)
    tap(listener, keyboard.KeyCode.from_char("F"))
    assert pressed == []


def test_holding_shift_r_down_triggers_once_and_ctrl_blocks_it():
    pressed = []
    listener = make_listener(pressed)
    listener._on_press(keyboard.Key.shift)
    listener._on_press(keyboard.KeyCode.from_char("R"))
    listener._on_press(keyboard.KeyCode.from_char("R"))
    listener._on_release(keyboard.KeyCode.from_char("R"))
    listener._on_press(keyboard.Key.ctrl_l)
    tap(listener, keyboard.KeyCode.from_char("R"))
    assert pressed == ["shift+r"]


def test_keys_are_shown_readably():
    assert (describe_hotkey("shift+r"), describe_hotkey("Shift + R"), describe_hotkey("g")) == ("Shift+R", "Shift+R", "G")


def test_keys_pressed_in_the_change_key_window():
    assert hotkey_from_key_press("r", is_shift_held=False) == "r"
    assert hotkey_from_key_press("R", is_shift_held=False) == "r"  # Caps Lock on
    assert hotkey_from_key_press("R", is_shift_held=True) == "shift+r"
    assert hotkey_from_key_press("7", is_shift_held=False) == "7"
    assert hotkey_from_key_press("7", is_shift_held=True) is None
    for key_name in ("Shift_L", "space", "Return", "F5", "exclam", "\u00e6"):
        assert hotkey_from_key_press(key_name, is_shift_held=False) is None


def test_keys_can_change_while_listening():
    pressed = []
    listener = make_listener(pressed)
    listener.set_actions({"x": lambda: pressed.append("x")})
    tap(listener, keyboard.KeyCode.from_char("r"))
    tap(listener, keyboard.KeyCode.from_char("x"))
    assert pressed == ["x"]


@pytest.mark.parametrize("can_tell_apart, expected", [(True, ["num2", "2"]), (False, ["2", "2"])])
def test_the_number_pad_has_its_own_keys_where_the_system_tells_them_apart(monkeypatch, can_tell_apart, expected):
    monkeypatch.setattr(hotkeys, "CAN_TELL_NUMBER_PAD_APART", can_tell_apart)
    pressed = []
    listener = HotkeyListener({"num2": lambda: pressed.append("num2"), "2": lambda: pressed.append("2")}, lambda: True)
    tap(listener, keyboard.KeyCode(vk=0x62, char="2"))
    tap(listener, keyboard.KeyCode(vk=0x32, char="2"))
    assert pressed == expected


def test_number_pad_keys_can_be_chosen(monkeypatch):
    monkeypatch.setattr(hotkeys, "CAN_TELL_NUMBER_PAD_APART", True)
    assert hotkey_from_key_press("2", is_shift_held=False, key_code=0x62) == "num2"
    assert hotkey_from_key_press("2", is_shift_held=False, key_code=0x32) == "2"
    assert hotkey_from_key_press("KP_2", is_shift_held=False, key_code=88) == "2"
    assert (describe_hotkey("num2"), describe_hotkey("n")) == ("Num 2", "N")
