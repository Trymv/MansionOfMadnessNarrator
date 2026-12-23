"""Checks the real app on this computer without the game: starts it, shows a dialog like the game's, presses R
and looks in the app's log for the text being recognised and spoken.

The dialog's window plays the part of the game: the app must see that it is in front and read only that window.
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
sys.path.insert(0, str(PROJECT_ROOT))

DIALOG_LINES = (
    "The lantern flickers as you step into the cellar.",
    "Something heavy drags itself across the stone floor,",
    "and the smell of the sea fills the room.",
)
EXPECTED_WORDS = ("lantern", "drags", "smell of the sea")
# The dialog runs in Python, so to the app "the game" is the program with this name.
GAME_STAND_IN_PROGRAM = "python"
READY_TIMEOUT_SECONDS = 180
READING_TIMEOUT_SECONDS = 60
SECONDS_TO_STAY_ALIVE_AFTERWARDS = 5


def show_dialog(report_path: Path) -> None:
    """Runs in its own process: a black window over the whole screen with white text in the middle.
    Once it has been clicked, it writes down which window the app sees in front."""
    import tkinter as tk

    root = tk.Tk()
    # On Linux, Tk does not say which program its window belongs to, and the app then goes by the title.
    root.title(f"{GAME_STAND_IN_PROGRAM} dialog")
    width, height = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{width}x{height}+0+0")
    root.attributes("-topmost", True)
    canvas = tk.Canvas(root, background="black", highlightthickness=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    canvas.create_text(width // 2, height * 2 // 5, text="\n".join(DIALOG_LINES), fill="white", justify=tk.CENTER,
                       font=("Times", -height // 28))
    root.bind("<Button-1>", lambda _event: root.after(1000, report_front_window, report_path))
    root.mainloop()


def report_front_window(report_path: Path) -> None:
    from mom_narrator.active_window import get_active_window, is_game_window

    window = get_active_window()
    is_recognised = is_game_window(window, GAME_STAND_IN_PROGRAM) and window.has_geometry
    report_path.write_text(json.dumps({"is_recognised": is_recognised, "window": str(window)}), encoding="utf-8")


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


def click_middle_of_screen() -> None:
    """Brings the dialog to the front, as a player's click on the game does."""
    from mom_narrator.screen_capture import open_screenshot_tool
    from pynput.mouse import Button, Controller

    with open_screenshot_tool() as screenshot_tool:
        monitor = screenshot_tool.monitors[1]
    mouse = Controller()
    mouse.position = (monitor["left"] + monitor["width"] // 2, monitor["top"] + monitor["height"] * 3 // 4)
    time.sleep(0.5)
    mouse.click(Button.left)


def is_front_window_recognised(report_path: Path) -> bool:
    if not wait_for("the dialog can be clicked", report_path.exists, 15):
        return False
    report = json.loads(report_path.read_text(encoding="utf-8"))
    print("Window in front:", report["window"])
    return wait_for("the app recognises the program in front and its window", lambda: report["is_recognised"], 0)


def press_read_key() -> None:
    if sys.platform.startswith("linux"):
        # On Linux, pynput sends a key to one window only, where the app's global keys cannot see it.
        subprocess.run(["xdotool", "key", "r"], check=True)
        return
    from pynput.keyboard import Controller

    Controller().tap("r")


def save_screenshot(folder: Path, name: str) -> None:
    import mss.tools
    from mom_narrator.screen_capture import open_screenshot_tool

    folder.mkdir(parents=True, exist_ok=True)
    with open_screenshot_tool() as screenshot_tool:
        screenshot = screenshot_tool.grab(screenshot_tool.monitors[1])
        mss.tools.to_png(screenshot.rgb, screenshot.size, output=str(folder / name))


def check_reading(app: subprocess.Popen, environment: dict, read_log: Callable[[], str], screenshot_folder: Path) -> bool:
    is_ready = wait_for("the app starts and loads the text recognition",
                        lambda: "Text recognition is ready" in read_log() or app.poll() is not None,
                        READY_TIMEOUT_SECONDS)
    time.sleep(2)
    save_screenshot(screenshot_folder, "window.png")
    report_path = Path(environment["HOME"]) / "front-window.json"
    dialog = subprocess.Popen([sys.executable, __file__, "--show-dialog", str(report_path)],
                              env=dict(environment, PYTHONPATH=str(PROJECT_ROOT)))
    try:
        time.sleep(4)
        click_middle_of_screen()
        is_recognised_in_front = is_front_window_recognised(report_path)
        save_screenshot(screenshot_folder, "dialog.png")
        press_read_key()
        is_recognised = wait_for("the R key reads the dialog's text",
                                 lambda: all(word in read_log() for word in EXPECTED_WORDS), READING_TIMEOUT_SECONDS)
        is_spoken = wait_for("the text is spoken", lambda: "Speaking [" in read_log(), READING_TIMEOUT_SECONDS)
    finally:
        dialog.kill()
    time.sleep(SECONDS_TO_STAY_ALIVE_AFTERWARDS)
    is_alive = wait_for("the app is still running afterwards", lambda: app.poll() is None, 0)
    return is_ready and is_recognised_in_front and is_recognised and is_spoken and is_alive


def main(arguments: List[str]) -> int:
    if arguments[:1] == ["--show-dialog"]:
        show_dialog(Path(arguments[1]))
        return 0
    screenshot_folder = Path(arguments[0] if arguments else "app-screenshots").resolve()
    with temporary_folder() as home_folder:
        environment = make_environment(Path(home_folder))
        settings_folder = find_settings_folder(environment)
        settings_folder.mkdir(parents=True, exist_ok=True)
        (settings_folder / "settings.json").write_text(json.dumps({"game_window_title": GAME_STAND_IN_PROGRAM}),
                                                       encoding="utf-8")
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
