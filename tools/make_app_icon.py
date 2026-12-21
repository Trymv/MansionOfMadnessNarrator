"""Draws the app icon, a crow singing on a boombox in front of a full moon, and saves it as PNG and ICO.

    python tools/make_app_icon.py

Drawn at 1024 pixels and scaled down, which smooths the edges.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFilter

CANVAS_SIZE = 1024
ASSETS_DIRECTORY = Path(__file__).resolve().parent.parent / "assets"
PNG_SIZE = 256
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

NIGHT_TOP = (38, 30, 66)
NIGHT_BOTTOM = (12, 18, 30)
MOON = (236, 224, 172)
MOON_GLOW = (236, 224, 172, 90)
CROW = (14, 13, 20)
CROW_SHEEN = (70, 62, 104)
CROW_EYE = (245, 196, 60)
BEAK = (40, 38, 44)
BOOMBOX_BODY = (168, 44, 40)
BOOMBOX_TRIM = (110, 26, 26)
BRASS = (226, 186, 92)
SPEAKER_CONE = (24, 22, 26)
SPEAKER_CAP = (70, 66, 74)
HANDLE = (34, 32, 38)
CASSETTE_WINDOW = (30, 26, 30)
NOTE = (245, 214, 110)

Point = Tuple[float, float]


def rotated_ellipse(center: Point, radius_x: float, radius_y: float, angle_degrees: float,
                    point_count: int = 90) -> List[Point]:
    angle = math.radians(angle_degrees)
    points = []
    for index in range(point_count):
        t = 2 * math.pi * index / point_count
        x, y = radius_x * math.cos(t), radius_y * math.sin(t)
        points.append((center[0] + x * math.cos(angle) - y * math.sin(angle),
                       center[1] + x * math.sin(angle) + y * math.cos(angle)))
    return points


def circle_box(center: Point, radius: float) -> Tuple[float, float, float, float]:
    return center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius


def draw_background(image: Image.Image) -> None:
    gradient = Image.new("RGB", (1, CANVAS_SIZE))
    for y in range(CANVAS_SIZE):
        share = y / (CANVAS_SIZE - 1)
        gradient.putpixel((0, y), tuple(round(top + (bottom - top) * share)
                                        for top, bottom in zip(NIGHT_TOP, NIGHT_BOTTOM)))
    gradient = gradient.resize((CANVAS_SIZE, CANVAS_SIZE))
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, CANVAS_SIZE - 1, CANVAS_SIZE - 1), radius=210, fill=255)
    image.paste(gradient, (0, 0), mask)


def draw_moon(image: Image.Image) -> None:
    moon_center, moon_radius = (560, 380), 270
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(circle_box(moon_center, moon_radius + 40), fill=MOON_GLOW)
    image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)))
    draw = ImageDraw.Draw(image)
    draw.ellipse(circle_box(moon_center, moon_radius), fill=MOON)
    for crater_center, crater_radius in (((430, 250), 34), ((700, 500), 46), ((470, 520), 22)):
        draw.ellipse(circle_box(crater_center, crater_radius), fill=(222, 208, 154))


def draw_boombox(draw: ImageDraw.ImageDraw) -> None:
    # The handle is drawn first, so the body covers its lower half.
    draw.rounded_rectangle((250, 560, 774, 720), radius=70, outline=HANDLE, width=30)
    draw.rounded_rectangle((130, 640, 894, 920), radius=56, fill=BOOMBOX_BODY)
    draw.rounded_rectangle((130, 640, 894, 690), radius=40, fill=BOOMBOX_TRIM)
    for button_left in (420, 470, 520, 570):
        draw.rounded_rectangle((button_left, 620, button_left + 36, 648), radius=6, fill=BRASS)
    for speaker_center in ((290, 790), (734, 790)):
        draw.ellipse(circle_box(speaker_center, 108), fill=BRASS)
        draw.ellipse(circle_box(speaker_center, 92), fill=SPEAKER_CONE)
        draw.ellipse(circle_box(speaker_center, 60), outline=SPEAKER_CAP, width=8)
        draw.ellipse(circle_box(speaker_center, 26), fill=SPEAKER_CAP)
    draw.rounded_rectangle((428, 720, 596, 830), radius=14, fill=BRASS)
    draw.rounded_rectangle((440, 732, 584, 818), radius=10, fill=CASSETTE_WINDOW)
    for reel_center in ((478, 775), (546, 775)):
        draw.ellipse(circle_box(reel_center, 20), outline=BRASS, width=7)
    draw.rounded_rectangle((428, 850, 596, 880), radius=10, fill=BOOMBOX_TRIM)


def draw_crow(draw: ImageDraw.ImageDraw) -> None:
    # Tail, legs and body first; head, beak and eye on top.
    draw.polygon([(380, 470), (215, 610), (250, 640), (300, 625), (430, 500)], fill=CROW)
    for leg_top, foot in (((470, 500), (462, 562)), ((540, 500), (548, 562))):
        draw.line([leg_top, foot], fill=CROW, width=18)
        draw.line([(foot[0] - 26, foot[1] + 4), (foot[0] + 30, foot[1] + 4)], fill=CROW, width=14)
    draw.polygon(rotated_ellipse((500, 420), 165, 100, -28), fill=CROW)
    draw.polygon([(560, 330), (660, 250), (700, 330), (610, 420)], fill=CROW)
    wing = [(400, 400), (520, 335), (600, 360), (560, 450), (420, 500)]
    draw.polygon(wing, fill=CROW)
    draw.line(wing[:4], fill=CROW_SHEEN, width=10, joint="curve")
    draw.ellipse(circle_box((655, 268), 88), fill=CROW)
    # Shaggy throat feathers, which set a crow apart from a songbird.
    draw.polygon([(640, 330), (735, 300), (748, 338), (722, 340), (738, 372), (704, 366), (712, 402),
                  (672, 388), (668, 420), (610, 400)], fill=CROW)
    # A crow's beak is long and heavy: a curved top edge and a thick base.
    draw.polygon([(706, 208), (780, 206), (838, 222), (872, 244), (790, 258), (722, 282)], fill=BEAK)
    draw.polygon([(726, 292), (790, 284), (852, 300), (792, 318), (720, 318)], fill=BEAK)
    draw.ellipse(circle_box((676, 244), 17), fill=CROW_EYE)
    draw.ellipse(circle_box((680, 244), 8), fill=CROW)


def draw_note(draw: ImageDraw.ImageDraw, head_center: Point, size: float) -> None:
    head_box = (head_center[0] - size, head_center[1] - size * 0.72,
                head_center[0] + size, head_center[1] + size * 0.72)
    draw.ellipse(head_box, fill=NOTE)
    stem_x = head_center[0] + size * 0.85
    stem_top = head_center[1] - size * 3.2
    draw.line([(stem_x, head_center[1]), (stem_x, stem_top)], fill=NOTE, width=round(size * 0.32))
    draw.polygon([(stem_x, stem_top), (stem_x + size * 1.3, stem_top + size * 1.1),
                  (stem_x + size * 1.1, stem_top + size * 1.6), (stem_x, stem_top + size * 0.8)], fill=NOTE)


def draw_icon() -> Image.Image:
    image = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    draw_background(image)
    draw_moon(image)
    draw = ImageDraw.Draw(image)
    draw_boombox(draw)
    draw_crow(draw)
    draw_note(draw, (900, 170), 30)
    draw_note(draw, (915, 380), 24)
    return image


def main() -> None:
    icon = draw_icon()
    ASSETS_DIRECTORY.mkdir(exist_ok=True)
    icon.resize((PNG_SIZE, PNG_SIZE), Image.LANCZOS).save(ASSETS_DIRECTORY / "app_icon.png")
    icon.save(ASSETS_DIRECTORY / "app_icon.ico", sizes=ICO_SIZES)
    print(f"Saved app_icon.png and app_icon.ico in {ASSETS_DIRECTORY}")


if __name__ == "__main__":
    main()
