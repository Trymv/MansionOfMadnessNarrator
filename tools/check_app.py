"""Checks the real app on this computer without the game: starts it, shows a dialog like the game's, presses R
and looks in the app's log for the text being recognised and spoken.

Used by the automatic tests on GitHub. It uses a temporary home folder, so your own settings are not touched:
    python tools/check_app.py [folder for screenshots]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List

from temporary_folder import temporary_folder

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DIALOG_LINES = (
    "The lantern flickers as you step into the cellar.",
    "Something heavy drags itself across the stone floor,",
    "and the smell of the sea fills the room.",
)
EXPECTED_WORDS = ("lantern", "drags", "smell of the sea")
READY_TIMEOUT_SECONDS = 180
READING_TIMEOUT_SECONDS = 60
SECONDS_TO_STAY_ALIVE_AFTERWARDS = 5


def show_dialog() -> None:
    """Runs in its own process: a black window over the whole screen with white text in the middle."""
    import tkinter as tk

    root = tk.Tk()
    width, height = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{width}x{height}+0+0")
    root.attributes("-topmost", True)
    canvas = tk.Canvas(root, background="black", highlightthickness=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    canvas.create_text(width // 2, height * 2 // 5, text="\n".join(DIALOG_LINES), fill="white", justify=tk.CENTER,
                       font=("Times", -height // 28))
    root.mainloop()


def wait_for(description: str, is_done: Callable[[], bool], timeout_seconds: float) -> bool:
    deadline = time.monotonic() + timeout_seconds
    is_finished = is_done()
    while not is_finished and time.monotonic() < deadline:
        time.sleep(0.5)
        is_finished = is_done()
    print(("PASS  " if is_finished else "FAIL  ") + description, flush=True)
    return is_finished


def make_environment(home_folder: Path) -> dict:
    environment = dict(os.environ, HOME=str(home_folder), PYTHONUTF8="1")
    for name in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        environment[name] = str(home_folder / name.lower())
    return environment


def find_settings_folder(environment: dict) -> Path:
    command = [sys.executable, "-c", "from mom_narrator.settings import get_settings_directory as f; print(f())"]
    completed = subprocess.run(command, cwd=PROJECT_ROOT, env=environment, capture_output=True, text=True, check=True)
    return Path(completed.stdout.strip())


def press_read_key() -> None:
    from pynput.keyboard import Controller

    Controller().tap("r")


def save_screenshot(folder: Path, name: str) -> None:
    import mss
    import mss.tools

    folder.mkdir(parents=True, exist_ok=True)
    with mss.mss() as screenshot_tool:
        screenshot = screenshot_tool.grab(screenshot_tool.monitors[1])
        mss.tools.to_png(screenshot.rgb, screenshot.size, output=str(folder / name))


def check_reading(app: subprocess.Popen, environment: dict, read_log: Callable[[], str], screenshot_folder: Path) -> bool:
    is_ready = wait_for("the app starts and loads the text recognition",
                        lambda: "Text recognition is ready" in read_log() or app.poll() is not None,
                        READY_TIMEOUT_SECONDS)
    time.sleep(2)
    save_screenshot(screenshot_folder, "window.png")
    dialog = subprocess.Popen([sys.executable, __file__, "--show-dialog"], env=environment)
    try:
        time.sleep(4)
        save_screenshot(screenshot_folder, "dialog.png")
        press_read_key()
        is_recognised = wait_for("the R key reads the dialog's text",
                                 lambda: all(word in read_log() for word in EXPECTED_WORDS), READING_TIMEOUT_SECONDS)
        is_spoken = wait_for("the text is spoken", lambda: "Speaking [" in read_log(), READING_TIMEOUT_SECONDS)
    finally:
        dialog.kill()
    time.sleep(SECONDS_TO_STAY_ALIVE_AFTERWARDS)
    is_alive = wait_for("the app is still running afterwards", lambda: app.poll() is None, 0)
    return is_ready and is_recognised and is_spoken and is_alive


def main(arguments: List[str]) -> int:
    if arguments[:1] == ["--show-dialog"]:
        show_dialog()
        return 0
    screenshot_folder = Path(arguments[0] if arguments else "app-screenshots").resolve()
    with temporary_folder() as home_folder:
        environment = make_environment(Path(home_folder))
        settings_folder = find_settings_folder(environment)
        settings_folder.mkdir(parents=True, exist_ok=True)
        # The test dialog is not the game, so the keys must work in front of any program.
        (settings_folder / "settings.json").write_text(json.dumps({"only_when_game_focused": False}), encoding="utf-8")
        log_path = settings_folder / "mom-narrator.log"

        def read_log() -> str:
            return log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""

        app = subprocess.Popen([sys.executable, "-m", "mom_narrator"], cwd=PROJECT_ROOT, env=environment)
        try:
            is_everything_ok = check_reading(app, environment, read_log, screenshot_folder)
        finally:
            app.kill()
            app.wait()
        print("----- the app's log -----")
        print(read_log())
    return 0 if is_everything_ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
