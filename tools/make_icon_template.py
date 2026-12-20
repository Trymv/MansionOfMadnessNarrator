"""Cut an icon out of a screenshot and save it as a template in assets/icons.

Example (the Will icon from an in-game screenshot, white icon on the black dialog):
    python tools/make_icon_template.py screenshot.png 1086 606 1118 652 will

Use --dark-icon for icons drawn dark on a light background (such as the character sheet).
Name the template "_something" to recognise an icon without reading it out loud.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

ICON_DIRECTORY = Path(__file__).resolve().parent.parent / "assets" / "icons"
LIGHT_ICON_THRESHOLD = 150
DARK_ICON_THRESHOLD = 100


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("screenshot", type=Path)
    parser.add_argument("left", type=int)
    parser.add_argument("top", type=int)
    parser.add_argument("right", type=int)
    parser.add_argument("bottom", type=int)
    parser.add_argument("name", help="File name without .png, for example 'will' or 'will__2'")
    parser.add_argument("--dark-icon", action="store_true", help="The icon is dark on a light background")
    return parser.parse_args()


def build_icon_mask(grayscale_crop: np.ndarray, is_dark_icon: bool) -> np.ndarray:
    if is_dark_icon:
        mask = grayscale_crop < DARK_ICON_THRESHOLD
    else:
        mask = grayscale_crop > LIGHT_ICON_THRESHOLD
    return mask.astype(np.uint8) * 255


def crop_to_content(mask: np.ndarray) -> np.ndarray:
    rows_with_content = np.where(mask.any(axis=1))[0]
    columns_with_content = np.where(mask.any(axis=0))[0]
    if rows_with_content.size == 0:
        raise SystemExit("No icon pixels found in that region; check the coordinates or --dark-icon.")
    return mask[rows_with_content[0]:rows_with_content[-1] + 1, columns_with_content[0]:columns_with_content[-1] + 1]


def main() -> None:
    arguments = parse_arguments()
    image = cv2.imdecode(np.fromfile(str(arguments.screenshot), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise SystemExit(f"Could not read {arguments.screenshot}")
    crop = image[arguments.top:arguments.bottom, arguments.left:arguments.right]
    template = crop_to_content(build_icon_mask(crop, arguments.dark_icon))
    ICON_DIRECTORY.mkdir(parents=True, exist_ok=True)
    target_path = ICON_DIRECTORY / f"{arguments.name}.png"
    cv2.imencode(".png", template)[1].tofile(str(target_path))
    print(f"Saved {target_path} ({template.shape[1]}x{template.shape[0]} pixels)")


if __name__ == "__main__":
    main()
