"""Show what the narrator would read for one or more screenshots, without speaking.

    python tools/read_image.py screenshot1.png screenshot2.webp [--read-placement]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mom_narrator.icon_detector import load_icon_templates  # noqa: E402
from mom_narrator.ocr_engine import OcrEngine  # noqa: E402
from mom_narrator.paths import ICON_DIRECTORY  # noqa: E402
from mom_narrator.screen_text import ScreenTextReader  # noqa: E402
from mom_narrator.settings import DEFAULT_IGNORED_BUTTON_LABELS  # noqa: E402
from mom_narrator.speech_planner import ReadingMode, SpeechOptions, plan_speech, resolve_voice  # noqa: E402


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("screenshots", nargs="+", type=Path)
    parser.add_argument("--read-placement", action="store_true")
    return parser.parse_args()


def print_reading_plan(reader: ScreenTextReader, screenshot_path: Path, should_read_placement: bool) -> None:
    image = cv2.imdecode(np.fromfile(str(screenshot_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    screen_text = reader.read_screen_text(image)
    print(f"===== {screenshot_path.name}")
    print(f"  main text: {screen_text.main_text}")
    print(f"  buttons:   {screen_text.button_labels}")
    options = SpeechOptions(should_read_placement, list(DEFAULT_IGNORED_BUTTON_LABELS), comma_pause_seconds=0.3)
    segments = plan_speech(screen_text, options)
    for segment in segments:
        voice = resolve_voice(segment, ReadingMode.AUTO).value
        pause = f" (pause {segment.pause_before_seconds}s)" if segment.pause_before_seconds else ""
        if segment.shorten_gap_to_seconds is not None:
            pause = f" (comma pause {segment.shorten_gap_to_seconds}s)"
        print(f"    [{voice:6}] {segment.text}{pause}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    arguments = parse_arguments()
    reader = ScreenTextReader(OcrEngine(), load_icon_templates(ICON_DIRECTORY))
    for screenshot_path in arguments.screenshots:
        print_reading_plan(reader, screenshot_path, arguments.read_placement)


if __name__ == "__main__":
    main()
