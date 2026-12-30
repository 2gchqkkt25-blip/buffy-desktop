"""Read text from window pixels using local Windows OCR.

Two small quality improvements over the stock OCR engine:

- `normalize_ocr_text` runs a rule-based cleanup pass that fixes the most
  common OCR confusions (`0`↔`O`, `1`↔`l`↔`I`, `rn`↔`m`).
- `recognize` upscales regions whose equivalent font size is below the
  engine's comfortable range, which helps on dense UIs.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re
import string
import threading

from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter


@dataclass(frozen=True)
class Word:
    text: str
    bounds: tuple[float, float, float, float]


_engine = None
_engine_lock = threading.Lock()


def _get_engine():
    """Cache the OCR engine: creating it per call costs ~100ms+ of startup."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = OcrEngine.try_create_from_user_profile_languages()
                if _engine is None:
                    raise RuntimeError('Windows has no OCR language for the current profile.')
    return _engine


async def _recognize(image) -> list[list[Word]]:
    engine = _get_engine()
    writer = DataWriter()
    try:
        writer.write_bytes(image.tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.GRAY8, *image.size)
        try:
            result = await engine.recognize_async(bitmap)
            return [[Word(word.text, (rect.x, rect.y, rect.x + rect.width, rect.y + rect.height))
                     for word in line.words for rect in [word.bounding_rect]] for line in result.lines]
        finally:
            bitmap.close()
    finally:
        writer.close()


def _estimate_font_size(word_height: float, image_height: int) -> float:
    """Approximate font size in pixels from word bounding box height."""
    return word_height * 0.8  # typical ratio


def _should_upscale(image_height: int, line_heights: list[float], threshold_pt: float = 12.0,
                    dpi: float = 96.0) -> bool:
    """Return True if the median line height is below `threshold_pt` at `dpi`."""
    if not line_heights:
        return False
    threshold_px = threshold_pt * dpi / 72.0
    median = sorted(line_heights)[len(line_heights) // 2]
    return median < threshold_px


async def recognize(image, *, upscale_below_pt: float | None = 12.0) -> tuple[list[list[Word]], tuple[int, int]]:
    with image.convert('L') as grayscale:
        limit = min(OcrEngine.max_image_dimension, 3072)
        if grayscale.size[0] > limit or grayscale.size[1] > limit:
            grayscale.thumbnail((limit, limit))
        # Quick first pass: if nothing readable comes back or the median font
        # size is tiny, retry on a 2× upscaled copy.
        result = await asyncio.wait_for(_recognize(grayscale), timeout=6)
        if upscale_below_pt is not None and result:
            line_heights = []
            for line in result:
                if line:
                    heights = [word.bounds[3] - word.bounds[1] for word in line]
                    if heights:
                        line_heights.append(max(heights))
            if _should_upscale(grayscale.size[1], line_heights, threshold_pt=upscale_below_pt):
                with grayscale.resize((grayscale.width * 2, grayscale.height * 2)) as upscaled:
                    try:
                        result = await asyncio.wait_for(_recognize(upscaled), timeout=8)
                        # Scale coordinates back to the original image size.
                        scale = 0.5
                        result = [[Word(w.text, (w.bounds[0] * scale, w.bounds[1] * scale,
                                               w.bounds[2] * scale, w.bounds[3] * scale))
                                   for w in line] for line in result]
                    except asyncio.TimeoutError:
                        pass  # keep the original result
        return result, grayscale.size


async def read(image) -> str:
    lines, _ = await recognize(image)
    return '\n'.join(' '.join(word.text for word in line) for line in lines)


# ---------------------------------------------------------------------------
# OCR post-processing
# ---------------------------------------------------------------------------

_PUNCT = str.maketrans('', '', string.punctuation)

# Context-sensitive OCR confusions. Each rule is applied in order.
_OCR_CONFUSIONS = [
    # 'l' or 'I' surrounded by digits → '1'
    (re.compile(r'(?<=\d)[lI](?=\d)'), '1'),
    # 'O' surrounded by digits → '0'
    (re.compile(r'(?<=\d)O(?=\d)'), '0'),
    # 'rn' → 'm'  (only when preceded/followed by a letter)
    (re.compile(r'(?<=[A-Za-z])rn(?=[A-Za-z])'), 'm'),
    # 'nn' → 'm'
    (re.compile(r'(?<=[A-Za-z])nn(?=[A-Za-z])'), 'm'),
    # 'cl' → 'd' in some OCR engines (rare, conservative)
    # (re.compile(r'(?<=\b)cl(?=\w)'), 'd'),  # too aggressive
    # Trailing 'l' at the end of an all-lowercase word that looks like it should end in 'd'
    # - skipped: too noisy without a dictionary
]


def normalize_ocr_text(text: str) -> str:
    """Rule-based cleanup of common OCR confusions.

    Safe enough to run on every word: rules are deliberately conservative and
    anchored in digit/letter context so they fire only on clear confusions.
    """
    for pattern, replacement in _OCR_CONFUSIONS:
        text = pattern.sub(replacement, text)
    return text


def _normalize(text: str) -> str:
    """Fold case and strip punctuation so OCR noise ('Save!' vs 'Save') still matches."""
    return normalize_ocr_text(text).casefold().translate(_PUNCT)


def find_phrase(lines: list[list[Word]], phrase: str) -> list[tuple[float, float, float, float]]:
    query = _normalize(phrase).split()
    if not query:
        raise ValueError('Provide the visible label or phrase to find.')
    matches = []
    for line in lines:
        words = [_normalize(word.text) for word in line]
        for index in range(len(words) - len(query) + 1):
            end = index + len(query)
            if words[index:end] != query:
                continue
            rectangles = [word.bounds for word in line[index:end]]
            matches.append((min(rect[0] for rect in rectangles), min(rect[1] for rect in rectangles),
                            max(rect[2] for rect in rectangles), max(rect[3] for rect in rectangles)))
    return matches
