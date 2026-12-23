"""Optical character recognition: turns a screenshot into positioned lines of text.

For speed, text is found on a smaller copy of the screenshot, small UI text (such as the FPS
counter) is dropped, and only the remaining lines are read, from the full-size screenshot and
in parallel.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import List, Tuple

import cv2
import numpy as np

# Dialog text is still about 20 pixels high at this size, which is plenty to find it.
DETECTION_IMAGE_HEIGHT = 720
# Text lines smaller than this share of the screenshot height are UI noise, not dialog text.
MINIMUM_LINE_HEIGHT_RATIO = 0.018
# How sure the text finder must be that something is text (0-1). The game's tightly spaced lines score about 0.6, and
# a line with an icon above it can drop to 0.45, so the default of 0.5 lost whole lines at some screen sizes.
MINIMUM_DETECTION_SCORE = 0.3
RECOGNITION_WORKER_COUNT = 3
# The recognition model's input height. Widths are multiples of it so the model's own resize keeps them exact.
RECOGNITION_HEIGHT = 48
# Each step is about 25% wider, so a line gets at most about a quarter of padding.
RECOGNITION_WIDTH_BUCKETS = tuple(RECOGNITION_HEIGHT * steps for steps in (7, 9, 12, 15, 19, 24, 30, 38, 48))
PADDING_COLOR = (128, 128, 128)
WARM_UP_TEXT = "Warm up the text recognition"
WARM_UP_IMAGE_WIDTH = 1920
WARM_UP_IMAGE_HEIGHT = 1080


@dataclass
class TextLine:
    """One piece of text found by OCR, with its bounding box in screenshot pixels."""

    text: str
    left: float
    top: float
    right: float
    bottom: float
    confidence: float = 1.0

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2


def _box_height(box: np.ndarray) -> float:
    return float(box[:, 1].max() - box[:, 1].min())


def _pad_to_width(line_image: np.ndarray, width: int) -> np.ndarray:
    padding = width - line_image.shape[1]
    if padding <= 0:
        return line_image
    # Mid grey becomes 0 after the model's normalisation: the same padding the model adds itself and was trained on.
    return cv2.copyMakeBorder(line_image, 0, 0, 0, padding, cv2.BORDER_CONSTANT, value=PADDING_COLOR)


def _prepare_crop_for_recognition(crop: np.ndarray) -> np.ndarray:
    """Scales a line to the recogniser's height and pads it to the next fixed width.

    The recognition model runs 3-4 times slower the first time it sees an input size, and every
    screen has new line widths, so widths are rounded up to a few sizes that are warmed up at startup.
    """
    scaled_width = max(1, math.ceil(RECOGNITION_HEIGHT * crop.shape[1] / crop.shape[0]))
    scaled = cv2.resize(crop, (scaled_width, RECOGNITION_HEIGHT), interpolation=cv2.INTER_LINEAR)
    bucket_width = next((width for width in RECOGNITION_WIDTH_BUCKETS if width >= scaled_width), scaled_width)
    return _pad_to_width(scaled, bucket_width)


def _create_text_line(box: np.ndarray, text: str, confidence: float) -> TextLine:
    return TextLine(
        text=text.strip(),
        left=float(box[:, 0].min()),
        top=float(box[:, 1].min()),
        right=float(box[:, 0].max()),
        bottom=float(box[:, 1].max()),
        confidence=float(confidence),
    )


class OcrEngine:
    """Wraps RapidOCR, which runs offline on ONNX models installed with pip."""

    def __init__(self) -> None:
        from rapidocr import RapidOCR

        self._rapid_ocr = RapidOCR(params={"Det.box_thresh": MINIMUM_DETECTION_SCORE, "Global.log_level": "warning"})
        self._recognition_pool = ThreadPoolExecutor(RECOGNITION_WORKER_COUNT, thread_name_prefix="ocr")

    def warm_up(self) -> None:
        """Runs every input size the models will see once, so no key press pays for the first run of a size."""
        screen_image = np.zeros((WARM_UP_IMAGE_HEIGHT, WARM_UP_IMAGE_WIDTH, 3), dtype=np.uint8)
        cv2.putText(screen_image, WARM_UP_TEXT, (80, 540), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
        self._detect_text_boxes(screen_image)
        line_image = np.zeros((RECOGNITION_HEIGHT, RECOGNITION_WIDTH_BUCKETS[0], 3), dtype=np.uint8)
        cv2.putText(line_image, WARM_UP_TEXT[:12], (4, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        for bucket_width in RECOGNITION_WIDTH_BUCKETS:
            self._recognize_line_image(_pad_to_width(line_image, bucket_width))

    def _detect_text_boxes(self, image_bgr: np.ndarray) -> List[np.ndarray]:
        scale = min(1.0, DETECTION_IMAGE_HEIGHT / image_bgr.shape[0])
        detection_image = image_bgr
        if scale < 1.0:
            detection_image = cv2.resize(image_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        boxes = self._rapid_ocr.text_det(detection_image).boxes
        if boxes is None:
            return []
        return [(box / scale).astype(np.float32) for box in boxes]

    def _recognize_line_image(self, line_image: np.ndarray) -> Tuple[str, float]:
        from rapidocr.ch_ppocr_rec import TextRecInput

        # One line per call keeps the batch size fixed, so every call has one of the warmed-up input sizes.
        recognized = self._rapid_ocr.text_rec(TextRecInput(img=line_image))
        return recognized.txts[0], recognized.scores[0]

    def _recognize_crop(self, crop: np.ndarray) -> Tuple[str, float]:
        return self._recognize_line_image(_prepare_crop_for_recognition(crop))

    def _recognize_crops(self, crops: List[np.ndarray]) -> List[Tuple[str, float]]:
        return list(self._recognition_pool.map(self._recognize_crop, crops))

    def read_region(self, image_bgr: np.ndarray, left: int, top: int, right: int, bottom: int) -> TextLine:
        """Reads one line of text in a region the detector skipped."""
        text, confidence = self._recognize_crop(image_bgr[top:bottom, left:right])
        return TextLine(text=text.strip(), left=left, top=top, right=right, bottom=bottom, confidence=float(confidence))

    def read_lines(self, image_bgr: np.ndarray) -> List[TextLine]:
        from rapidocr.utils.process_img import get_rotate_crop_image

        minimum_height = image_bgr.shape[0] * MINIMUM_LINE_HEIGHT_RATIO
        boxes = [box for box in self._detect_text_boxes(image_bgr) if _box_height(box) >= minimum_height]
        if not boxes:
            return []
        crops = [get_rotate_crop_image(image_bgr, box) for box in boxes]
        recognized = self._recognize_crops(crops)
        return [_create_text_line(box, result[0], result[1]) for box, result in zip(boxes, recognized)]
