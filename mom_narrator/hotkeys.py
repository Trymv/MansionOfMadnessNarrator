"""Global hotkeys through pynput, so keys work while the game has focus.

Keys are plain letters. Presses while Ctrl, Alt or the Windows/Command key is held are ignored,
and so are key-repeat presses from holding a key down.
"""
from __future__ import annotations

import logging
from typing import Callable, Dict, Optional, Set

from pynput import keyboard

LOGGER = logging.getLogger(__name__)

MODIFIER_KEYS = {
    keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r,
    keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r, keyboard.Key.alt_gr,
    keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r,
}


def get_key_identifier(key) -> Optional[str]:
    if key in MODIFIER_KEYS:
        return f"modifier:{key}"
    character = getattr(key, "char", None)
    if character:
        return character.lower()
    virtual_key_code = getattr(key, "vk", None)
    # With Ctrl held, Windows reports control characters instead of letters; use the key code.
    if virtual_key_code is not None and 65 <= virtual_key_code <= 90:
        return chr(virtual_key_code).lower()
    return None


class HotkeyListener:
    def __init__(self, actions_by_key: Dict[str, Callable[[], None]],
                 should_handle_keys: Callable[[], bool]) -> None:
        self._actions_by_key = {key.lower(): action for key, action in actions_by_key.items()}
        self._should_handle_keys = should_handle_keys
        self._pressed_keys: Set[str] = set()
        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        self._listener.stop()

    def _is_modifier_held(self) -> bool:
        return any(key.startswith("modifier:") for key in self._pressed_keys)

    def _on_press(self, key) -> None:
        key_identifier = get_key_identifier(key)
        if key_identifier is None:
            return
        is_repeat = key_identifier in self._pressed_keys
        is_modifier_held = self._is_modifier_held()
        self._pressed_keys.add(key_identifier)
        action = self._actions_by_key.get(key_identifier)
        if action is None or is_repeat or is_modifier_held:
            return
        try:
            if self._should_handle_keys():
                action()
        except Exception:  # an exception would silently kill the pynput listener thread
            LOGGER.exception("Hotkey action for %r failed", key_identifier)

    def _on_release(self, key) -> None:
        self._pressed_keys.discard(get_key_identifier(key))
