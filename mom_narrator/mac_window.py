"""Finds the program in front on a Mac, and where its window is. Uses pyobjc, which pynput installs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Optional


@dataclass
class FrontProgram:
    name: str
    process_id: int
    # The .app folder, or None for a program without one.
    path: Optional[str]
    # X, Y, Width and Height in screen points, or None when it has no window on screen.
    window_bounds: Optional[Mapping[str, float]]


def find_largest_window_bounds(windows: Iterable[Mapping], process_id: int) -> Optional[Mapping[str, float]]:
    """A program can have small helper windows as well; the game is its largest one."""
    bounds_of_program = [window["kCGWindowBounds"] for window in windows
                         if window.get("kCGWindowOwnerPID") == process_id and "kCGWindowBounds" in window]
    return max(bounds_of_program, key=lambda bounds: bounds["Width"] * bounds["Height"], default=None)


def find_front_program() -> Optional[FrontProgram]:
    import AppKit
    import objc
    import Quartz

    # Called from background threads, where macOS would otherwise never free the objects made here.
    with objc.autorelease_pool():
        program = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if program is None:
            return None
        process_id = int(program.processIdentifier())
        bundle_url = program.bundleURL()
        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
        bounds = find_largest_window_bounds(windows, process_id)
        return FrontProgram(
            name=str(program.localizedName() or ""), process_id=process_id,
            path=str(bundle_url.path()) if bundle_url is not None else None,
            window_bounds={key: float(value) for key, value in bounds.items()} if bounds is not None else None,
        )
