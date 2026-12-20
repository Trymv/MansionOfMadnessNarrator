"""Key presses are fed straight to the listener's handlers; the listener thread is never started."""
from pynput import keyboard

from mom_narrator.hotkeys import HotkeyListener, describe_hotkey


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
