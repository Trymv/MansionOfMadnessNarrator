"""Global hotkeys through pynput, so keys work while the game has focus.

Keys are plain letters or digits ("r", "1"), number pad digits ("num1") or a letter with Shift ("shift+r"). A letter pressed with Shift only triggers
its "shift+" key, never the plain one. Presses while Ctrl, Alt or the Windows/Command key is held are ignored,
and so are key-repeat presses from holding a key down.
"""
from __future__ import annotations

import logging
import sys
from typing import Callable, Dict, Optional, Set

from pynput import keyboard

LOGGER = logging.getLogger(__name__)

SHIFT_PREFIX = "shift+"
NUMBER_PAD_PREFIX = "num"
# Only Windows reports which key was pressed. Elsewhere pynput gives the same "2" for both 2 keys.
CAN_TELL_NUMBER_PAD_APART = sys.platform == "win32"
FIRST_NUMBER_PAD_KEY_CODE = 0x60  # VK_NUMPAD0; the other nine digits follow it
# Tkinter's name for a number pad digit on Linux is "KP_2".
LINUX_NUMBER_PAD_NAME_PREFIX = "KP_"
BLOCKING_MODIFIER_KEYS = {
    keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r,
    keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r, keyboard.Key.alt_gr,
    keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r,
}
SHIFT_KEYS = {keyboard.Key.shift, keyboard.Key.shift_r, getattr(keyboard.Key, "shift_l", keyboard.Key.shift)}
BLOCKING_MODIFIER_PREFIX = "modifier:"
SHIFT_IDENTIFIER_PREFIX = "shift-key:"


def get_number_pad_hotkey(virtual_key_code: Optional[int]) -> Optional[str]:
    """"num2" for the 2 on the number pad, or None for any other key."""
    if not CAN_TELL_NUMBER_PAD_APART or virtual_key_code is None:
        return None
    digit = virtual_key_code - FIRST_NUMBER_PAD_KEY_CODE
    return f"{NUMBER_PAD_PREFIX}{digit}" if 0 <= digit <= 9 else None


def get_key_identifier(key) -> Optional[str]:
    """The hotkey name of a letter or digit key, or a marker for a modifier key; None for other keys."""
    if key in BLOCKING_MODIFIER_KEYS:
        return f"{BLOCKING_MODIFIER_PREFIX}{key}"
    if key in SHIFT_KEYS:
        return f"{SHIFT_IDENTIFIER_PREFIX}{key}"
    virtual_key_code = getattr(key, "vk", None)
    number_pad_hotkey = get_number_pad_hotkey(virtual_key_code)
    if number_pad_hotkey is not None:
        return number_pad_hotkey
    character = getattr(key, "char", None)
    if character:
        return character.lower()
    # With Ctrl held, Windows reports control characters instead of letters; use the key code.
    if virtual_key_code is not None and 65 <= virtual_key_code <= 90:
        return chr(virtual_key_code).lower()
    return None


def normalize_hotkey(hotkey: str) -> str:
    """"Shift + R", "shift+R" and "SHIFT+r" all become "shift+r"."""
    return hotkey.replace(" ", "").lower()


def hotkey_from_key_press(key_name: str, is_shift_held: bool, key_code: Optional[int] = None) -> Optional[str]:
    """The hotkey for a key pressed in the window ("r", "shift+r", "1" or "num1"), or None for keys that cannot be one.

    key_name and key_code are Tkinter's keysym ("r", "R" or "1") and keycode.
    """
    number_pad_hotkey = get_number_pad_hotkey(key_code)
    if number_pad_hotkey is not None:
        return number_pad_hotkey
    if key_name.startswith(LINUX_NUMBER_PAD_NAME_PREFIX):
        key_name = key_name[len(LINUX_NUMBER_PAD_NAME_PREFIX):]
    if len(key_name) != 1 or not key_name.isascii() or not key_name.isalnum():
        return None
    if key_name.isdigit():
        # Shift turns a digit into a symbol, which differs between keyboard layouts.
        return None if is_shift_held else key_name
    return SHIFT_PREFIX + key_name.lower() if is_shift_held else key_name.lower()


def describe_hotkey(hotkey: str) -> str:
    """How a key is shown in the window: "R", "Shift+R" or "Num 2"."""
    normalized_hotkey = normalize_hotkey(hotkey)
    if normalized_hotkey.startswith(SHIFT_PREFIX):
        return "Shift+" + normalized_hotkey[len(SHIFT_PREFIX):].upper()
    if normalized_hotkey.startswith(NUMBER_PAD_PREFIX):
        return "Num " + normalized_hotkey[len(NUMBER_PAD_PREFIX):]
    return normalized_hotkey.upper()


class HotkeyListener:
    def __init__(self, actions_by_key: Dict[str, Callable[[], None]],
                 should_handle_keys: Callable[[], bool]) -> None:
        self._actions_by_key = {normalize_hotkey(key): action for key, action in actions_by_key.items()}
        self._should_handle_keys = should_handle_keys
        self._pressed_keys: Set[str] = set()
        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)

    def set_actions(self, actions_by_key: Dict[str, Callable[[], None]]) -> None:
        """Changes the keys while listening; replacing the whole dictionary is safe across threads."""
        self._actions_by_key = {normalize_hotkey(key): action for key, action in actions_by_key.items()}

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        self._listener.stop()

    def _is_key_held(self, identifier_prefix: str) -> bool:
        return any(key.startswith(identifier_prefix) for key in self._pressed_keys)

    def find_action(self, key_identifier: str, is_shift_held: bool) -> Optional[Callable[[], None]]:
        hotkey = SHIFT_PREFIX + key_identifier if is_shift_held else key_identifier
        return self._actions_by_key.get(hotkey)

    def _on_press(self, key) -> None:
        key_identifier = get_key_identifier(key)
        if key_identifier is None:
            return
        is_repeat = key_identifier in self._pressed_keys
        is_blocking_modifier_held = self._is_key_held(BLOCKING_MODIFIER_PREFIX)
        is_shift_held = self._is_key_held(SHIFT_IDENTIFIER_PREFIX)
        self._pressed_keys.add(key_identifier)
        action = self.find_action(key_identifier, is_shift_held)
        if action is None or is_repeat or is_blocking_modifier_held:
            return
        try:
            if self._should_handle_keys():
                action()
        except Exception:  # an exception would silently kill the pynput listener thread
            LOGGER.exception("Hotkey action for %r failed", key_identifier)

    def _on_release(self, key) -> None:
        self._pressed_keys.discard(get_key_identifier(key))
