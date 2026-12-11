"""Read text from window pixels using local Windows OCR."""

import asyncio
from dataclasses import dataclass

from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter


@dataclass(frozen=True)
class Word:
    text: str
    bounds: tuple[float, float, float, float]


async def _recognize(image) -> list[list[Word]]:
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError('Windows has no OCR language for the current profile.')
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


async def recognize(image) -> tuple[list[list[Word]], tuple[int, int]]:
    with image.convert('L') as grayscale:
        limit = min(OcrEngine.max_image_dimension, 3072)
        grayscale.thumbnail((limit, limit))
        return await asyncio.wait_for(_recognize(grayscale), timeout=6), grayscale.size


async def read(image) -> str:
    lines, _ = await recognize(image)
    return '\n'.join(' '.join(word.text for word in line) for line in lines)


def find_phrase(lines: list[list[Word]], phrase: str) -> list[tuple[float, float, float, float]]:
    query = phrase.casefold().split()
    if not query:
        raise ValueError('Provide the visible label or phrase to find.')
    matches = []
    for line in lines:
        words = [word.text.casefold() for word in line]
        for index in range(len(words) - len(query) + 1):
            end = index + len(query)
            if words[index:end] != query:
                continue
            rectangles = [word.bounds for word in line[index:end]]
            matches.append((min(rect[0] for rect in rectangles), min(rect[1] for rect in rectangles),
                            max(rect[2] for rect in rectangles), max(rect[3] for rect in rectangles)))
    return matches
