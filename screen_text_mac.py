"""Read text from window pixels using the macOS Vision framework."""

import asyncio
from dataclasses import dataclass
import re

from Foundation import NSRange
import Quartz
import Vision

MAX_DIMENSION = 3072


@dataclass(frozen=True)
class Word:
    text: str
    bounds: tuple[float, float, float, float]


def available() -> bool:
    return True


def _utf16_length(text: str) -> int:
    return len(text.encode('utf-16-le')) // 2


def _recognize_sync(image) -> list[list[Word]]:
    width, height = image.size
    data = image.tobytes()
    provider = Quartz.CGDataProviderCreateWithData(None, data, len(data), None)
    if provider is None:
        raise RuntimeError('macOS could not prepare the window image for OCR.')
    cgimage = Quartz.CGImageCreate(width, height, 8, 8, width, Quartz.CGColorSpaceCreateDeviceGray(),
                                   Quartz.kCGImageAlphaNone, provider, None, False,
                                   Quartz.kCGRenderingIntentDefault)
    if cgimage is None:
        raise RuntimeError('macOS could not prepare the window image for OCR.')
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cgimage, None)
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(False)
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f'Vision OCR could not read the image ({error}).')
    lines: list[list[Word]] = []
    for observation in request.results() or []:
        candidates = observation.topCandidates_(1)
        if not candidates:
            continue
        candidate = candidates[0]
        text = str(candidate.string())
        words: list[Word] = []
        for match in re.finditer(r'\S+', text):
            start = _utf16_length(text[:match.start()])
            length = _utf16_length(match.group(0))
            observation, range_error = candidate.boundingBoxForRange_error_(NSRange(start, length), None)
            if observation is None:
                continue
            box = observation.boundingBox()
            x = box.origin.x * width
            y = box.origin.y * height
            w = box.size.width * width
            h = box.size.height * height
            top = height - (y + h)
            words.append(Word(match.group(0), (x, top, x + w, top + h)))
        if words:
            lines.append(words)
    return lines


async def recognize(image) -> tuple[list[list[Word]], tuple[int, int]]:
    with image.convert('L') as grayscale:
        grayscale.thumbnail((MAX_DIMENSION, MAX_DIMENSION))
        lines = await asyncio.wait_for(asyncio.to_thread(_recognize_sync, grayscale), timeout=6)
        return lines, grayscale.size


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
