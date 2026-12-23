"""The two permissions a Mac asks for: seeing the game's text, and noticing keys while the game is in front."""
from __future__ import annotations

import logging
from typing import List

LOGGER = logging.getLogger(__name__)

SCREEN_RECORDING = "Screen Recording"
INPUT_MONITORING = "Input Monitoring"


def request_missing_permissions() -> List[str]:
    """Makes macOS ask for what is missing, and returns the names of those as System Settings shows them."""
    import Quartz

    missing = []
    if not Quartz.CGPreflightScreenCaptureAccess():
        Quartz.CGRequestScreenCaptureAccess()
        missing.append(SCREEN_RECORDING)
    if not Quartz.CGPreflightListenEventAccess():
        Quartz.CGRequestListenEventAccess()
        missing.append(INPUT_MONITORING)
    LOGGER.info("Missing Mac permissions: %s", ", ".join(missing) or "none")
    return missing


def describe_missing_permissions(missing: List[str]) -> str:
    names = " and ".join(missing)
    return (f"MoM Narrator needs your permission for: {names}.\n\n"
            "Open System Settings > Privacy & Security, choose each one, and turn on the program that started "
            "MoM Narrator (normally Terminal). Then close MoM Narrator and start it again.\n\n"
            "Screen Recording lets it see the game's text. Input Monitoring lets its keys work while you play.")
