"""Takes screenshots of the game window, or of a whole monitor."""
from __future__ import annotations

from typing import Optional

import mss
import numpy as np

from .active_window import ActiveWindow


def open_screenshot_tool():
    """mss renamed mss.mss to mss.MSS and will remove the old name; older versions only have the old one."""
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def capture_screen(game_window: Optional[ActiveWindow], monitor_index: int) -> np.ndarray:
    """Returns a BGR image of the game window when its position is known, else of the monitor."""
    with open_screenshot_tool() as screenshot_tool:
        if game_window is not None and game_window.has_geometry:
            region = {
                "left": game_window.left, "top": game_window.top,
                "width": game_window.width, "height": game_window.height,
            }
        else:
            valid_index = monitor_index if 0 <= monitor_index < len(screenshot_tool.monitors) else 1
            region = screenshot_tool.monitors[valid_index]
        screenshot = screenshot_tool.grab(region)
    return np.ascontiguousarray(np.array(screenshot)[:, :, :3])
