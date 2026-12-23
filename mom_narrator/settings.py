"""User settings, stored as JSON in the user's config folder."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, List, Optional

from .user_folders import get_settings_folder

LOGGER = logging.getLogger(__name__)

SETTINGS_FILE_NAME = "settings.json"

# How often auto read looks at the screen. Below about 0.3 s it gains little, because reading the text
# takes 0.3-0.8 s by itself, and it uses more processor time while the screen is changing.
DEFAULT_AUTO_READ_CHECK_SECONDS = 0.4
MINIMUM_AUTO_READ_CHECK_SECONDS = 0.1
MAXIMUM_AUTO_READ_CHECK_SECONDS = 1.0

DEFAULT_AUTOSAVE_MINUTES = 5
MAXIMUM_AUTOSAVE_MINUTES = 120
DEFAULT_AUTOSAVES_TO_KEEP = 30
MAXIMUM_AUTOSAVES_TO_KEEP = 500


def clamp_auto_read_check_seconds(seconds: float) -> float:
    return min(max(seconds, MINIMUM_AUTO_READ_CHECK_SECONDS), MAXIMUM_AUTO_READ_CHECK_SECONDS)


def get_settings_directory() -> Path:
    return get_settings_folder()


@dataclass
class HotkeySettings:
    read_female: str = "g"
    read_male: str = "b"
    pause: str = "p"
    # C for cancel: S moves around in the game.
    stop: str = "c"
    # Also chooses the pass part of a pass/fail check.
    read_auto: str = "r"
    read_buttons: str = "t"
    read_fail: str = "f"
    # At a pass/fail check: the pass part, then the fail part (one player passed, another failed).
    read_both_check_parts: str = "shift+r"


CURRENT_SETTINGS_VERSION = 5
# Settings saved before these versions get the change listed in _upgrade_old_settings.
VOICE_DEFAULTS_CHANGED_IN_VERSION = 3
STOP_KEY_CHANGED_IN_VERSION = 5
OLD_STOP_KEY = "s"
# For a user who already gave the new buttons key's default to something else.
SPARE_BUTTONS_KEYS = ("shift+t", "y", "shift+y", "u", "shift+u", "i", "o", "h")
DEFAULT_FEMALE_VOICE = "en-US-MichelleNeural"
DEFAULT_MALE_VOICE = "en-US-BrianNeural"
# The voice types (tts_engine values).
TTS_ENGINE_ONLINE = "edge"
TTS_ENGINE_PIPER = "piper"
TTS_ENGINE_SYSTEM = "system"
DEFAULT_PIPER_FEMALE_VOICE = "en_US-kristin-medium"
DEFAULT_PIPER_MALE_VOICE = "en_US-joe-medium"
# Defaults of older versions. Settings saved with them move to the current defaults; Sonia and Ryan
# have also been removed from Microsoft's list of online voices.
REPLACED_DEFAULT_VOICES = {
    "en-GB-SoniaNeural": DEFAULT_FEMALE_VOICE, "en-US-AvaNeural": DEFAULT_FEMALE_VOICE,
    "en-GB-RyanNeural": DEFAULT_MALE_VOICE, "en-US-ChristopherNeural": DEFAULT_MALE_VOICE,
}

# Online voices offered in the window. Multilingual voices are left out: they take 2-8 seconds to start.
FEMALE_VOICE_CHOICES = [
    "en-US-MichelleNeural", "en-US-AvaNeural", "en-US-AriaNeural", "en-US-EmmaNeural", "en-US-JennyNeural",
    "en-GB-HollieNeural", "en-AU-NatashaNeural", "en-IE-EmilyNeural", "en-CA-ClaraNeural", "en-NZ-MollyNeural",
]
MALE_VOICE_CHOICES = [
    "en-US-BrianNeural", "en-US-ChristopherNeural", "en-US-AndrewNeural", "en-US-GuyNeural", "en-US-EricNeural",
    "en-US-SteffanNeural", "en-US-RogerNeural", "en-GB-OliverNeural", "en-IE-ConnorNeural", "en-CA-LiamNeural",
]

VOICE_ACCENTS = {
    "en-US": "American", "en-GB": "British", "en-AU": "Australian", "en-IE": "Irish", "en-CA": "Canadian",
    "en-NZ": "New Zealand",
}
# Voices Microsoft tags for reading novels. No British voice has that tag.
STORYTELLER_VOICES = {
    "en-US-MichelleNeural", "en-US-AriaNeural", "en-US-ChristopherNeural", "en-US-EricNeural", "en-US-GuyNeural",
    "en-US-RogerNeural", "en-US-SteffanNeural",
}


def describe_voice(voice_name: str) -> str:
    """"en-GB-OliverNeural" becomes "Oliver (British)"; storyteller voices are marked."""
    name_parts = voice_name.split("-")
    if len(name_parts) < 3:
        return voice_name
    locale = "-".join(name_parts[:2])
    person_name = "-".join(name_parts[2:]).replace("Neural", "")
    details = [VOICE_ACCENTS.get(locale, locale)]
    if voice_name in STORYTELLER_VOICES:
        details.append("storyteller")
    return f"{person_name} ({', '.join(details)})"


@dataclass
class Settings:
    settings_version: int = CURRENT_SETTINGS_VERSION
    read_placement: bool = False
    stop_on_pass_fail_checks: bool = True
    # Reads new dialog text by itself, in the R key's voice, without a key press.
    auto_read_new_text: bool = False
    auto_read_check_seconds: float = DEFAULT_AUTO_READ_CHECK_SECONDS
    # The R key's voice ("male" or "female") for narration; quotes still follow the speaker's gender.
    auto_narrator_voice: str = "male"
    only_when_game_focused: bool = True
    game_window_title: str = "Mansions of Madness"
    tts_engine: str = TTS_ENGINE_ONLINE
    edge_female_voice: str = DEFAULT_FEMALE_VOICE
    edge_male_voice: str = DEFAULT_MALE_VOICE
    # Lower pitch (negative Hz) makes the online voices sound darker.
    edge_female_pitch_hz: int = -3
    edge_male_pitch_hz: int = -6
    piper_female_voice: str = DEFAULT_PIPER_FEMALE_VOICE
    piper_male_voice: str = DEFAULT_PIPER_MALE_VOICE
    system_female_voice: str = ""
    system_male_voice: str = ""
    speech_rate_percent: int = 0
    volume_percent: int = 100
    sentence_pause_seconds: float = 0.0
    button_pause_seconds: float = 0.5
    monitor_index: int = 1
    # The autosave mod's settings; they are copied to the mod in the game's folder.
    autosave_enabled: bool = True
    autosave_minutes: int = DEFAULT_AUTOSAVE_MINUTES
    autosaves_to_keep: int = DEFAULT_AUTOSAVES_TO_KEEP
    # Only set when the user pointed out the game's folder; empty finds it through Steam.
    game_folder: str = ""
    # False when that section of the window is folded up to one line.
    is_keys_list_shown: bool = True
    is_settings_list_shown: bool = True
    is_voices_list_shown: bool = True
    hotkeys: HotkeySettings = field(default_factory=HotkeySettings)


def _keep_known_keys(values: Dict[str, Any], dataclass_type: type) -> Dict[str, Any]:
    known_names = {dataclass_field.name for dataclass_field in fields(dataclass_type)}
    return {name: value for name, value in values.items() if name in known_names}


def _upgrade_old_settings(settings: Settings) -> None:
    if settings.settings_version < VOICE_DEFAULTS_CHANGED_IN_VERSION:
        settings.edge_female_voice = REPLACED_DEFAULT_VOICES.get(settings.edge_female_voice, settings.edge_female_voice)
        settings.edge_male_voice = REPLACED_DEFAULT_VOICES.get(settings.edge_male_voice, settings.edge_male_voice)
    if settings.settings_version < STOP_KEY_CHANGED_IN_VERSION and settings.hotkeys.stop == OLD_STOP_KEY:
        settings.hotkeys.stop = HotkeySettings.stop
    settings.settings_version = CURRENT_SETTINGS_VERSION


def _load_hotkeys(saved_hotkeys: Dict[str, Any]) -> HotkeySettings:
    hotkeys = HotkeySettings(**_keep_known_keys(saved_hotkeys, HotkeySettings))
    if "read_buttons" not in saved_hotkeys:
        # Settings from before the buttons key: the keys the user chose themselves go first.
        used_keys = {key for action_name, key in vars(hotkeys).items() if action_name != "read_buttons"}
        hotkeys.read_buttons = next(key for key in (HotkeySettings.read_buttons, *SPARE_BUTTONS_KEYS) if key not in used_keys)
    return hotkeys


def settings_from_dictionary(values: Dict[str, Any]) -> Settings:
    settings_values = _keep_known_keys(values, Settings)
    hotkey_values = settings_values.pop("hotkeys", {}) or {}
    settings_values.setdefault("settings_version", 1)
    settings = Settings(**settings_values)
    settings.hotkeys = _load_hotkeys(hotkey_values)
    if settings.settings_version < CURRENT_SETTINGS_VERSION:
        _upgrade_old_settings(settings)
    return settings


# The keys have their own reset; the others are not settings that the user would call wrong.
SETTINGS_KEPT_BY_RESET = {
    "hotkeys", "game_folder", "is_keys_list_shown", "is_settings_list_shown", "is_voices_list_shown",
}


def reset_to_defaults(settings: Settings) -> None:
    """Resets every setting except the keys, where the game is installed, and which sections are folded up.

    Changes the settings object in place, because the rest of the app holds and reads this same object.
    """
    default_settings = Settings()
    for settings_field in fields(Settings):
        if settings_field.name not in SETTINGS_KEPT_BY_RESET:
            setattr(settings, settings_field.name, getattr(default_settings, settings_field.name))


def voice_settings_signature(settings: Settings) -> tuple:
    """Every setting that changes how a sentence sounds when it is made (the volume is applied while playing)."""
    return (settings.tts_engine, settings.edge_female_voice, settings.edge_male_voice, settings.edge_female_pitch_hz,
            settings.edge_male_pitch_hz, settings.piper_female_voice, settings.piper_male_voice,
            settings.system_female_voice, settings.system_male_voice, settings.speech_rate_percent)


def reset_hotkeys_to_defaults(settings: Settings) -> None:
    settings.hotkeys = HotkeySettings()


def find_action_using_key(hotkeys: HotkeySettings, hotkey: str) -> Optional[str]:
    return next((name for name, value in vars(hotkeys).items() if value == hotkey), None)


def assign_hotkey(hotkeys: HotkeySettings, action_name: str, new_hotkey: str) -> Optional[str]:
    """Gives the action its new key. An action that already had that key gets the old key instead, so no
    key is ever used twice; returns that action's name, or None."""
    old_hotkey = getattr(hotkeys, action_name)
    swapped_action_name = find_action_using_key(hotkeys, new_hotkey)
    if swapped_action_name == action_name:
        return None
    if swapped_action_name is not None:
        setattr(hotkeys, swapped_action_name, old_hotkey)
    setattr(hotkeys, action_name, new_hotkey)
    return swapped_action_name


def load_settings(settings_directory: Path = None) -> Settings:
    settings_path = (settings_directory or get_settings_directory()) / SETTINGS_FILE_NAME
    if not settings_path.exists():
        return Settings()
    try:
        return settings_from_dictionary(json.loads(settings_path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError) as error:
        LOGGER.warning("Could not read %s, using defaults: %s", settings_path, error)
        return Settings()


def save_settings(settings: Settings, settings_directory: Path = None) -> None:
    directory = settings_directory or get_settings_directory()
    directory.mkdir(parents=True, exist_ok=True)
    settings_path = directory / SETTINGS_FILE_NAME
    settings_path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
