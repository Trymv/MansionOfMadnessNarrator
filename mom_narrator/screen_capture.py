"""Takes screenshots of the game window, or of a whole monitor."""
from __future__ import annotations

import sys
from typing import Dict, Optional

import mss
import numpy as np

from .active_window import ActiveWindow


def open_screenshot_tool():
    """mss renamed mss.mss to mss.MSS and will remove the old name; older versions only have the old one."""
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def keep_visible_part(region: Dict[str, int], screen: Dict[str, int]) -> Dict[str, int]:
    """The part of the region that is on the screen, or the whole screen when none of it is."""
    left, top = max(region["left"], screen["left"]), max(region["top"], screen["top"])
    right = min(region["left"] + region["width"], screen["left"] + screen["width"])
    bottom = min(region["top"] + region["height"], screen["top"] + screen["height"])
    if right <= left or bottom <= top:
        return screen
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


def capture_screen(game_window: Optional[ActiveWindow], monitor_index: int) -> np.ndarray:
    """Returns a BGR image of the game window when its position is known, else of the monitor."""
    with open_screenshot_tool() as screenshot_tool:
        if game_window is not None and game_window.has_geometry:
            region = {
                "left": game_window.left, "top": game_window.top,
                "width": game_window.width, "height": game_window.height,
            }
            if sys.platform.startswith("linux"):
                # Unlike Windows and macOS, X11 refuses a screenshot that goes past the edge of the screen.
                region = keep_visible_part(region, screenshot_tool.monitors[0])
        else:
            valid_index = monitor_index if 0 <= monitor_index < len(screenshot_tool.monitors) else 1
            region = screenshot_tool.monitors[valid_index]
        screenshot = screenshot_tool.grab(region)
    return np.ascontiguousarray(np.array(screenshot)[:, :, :3])
