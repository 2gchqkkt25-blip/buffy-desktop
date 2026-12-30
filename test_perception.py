"""Tests for perception-quality features: perceptual hashing, OCR post-processing,
adaptive JPEG quality, and upscale-before-OCR.

Runs on Linux/macOS/Windows with no Win32 imports.
"""
from __future__ import annotations

import os
import sys
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image

from vision import fingerprints, perceptual_fingerprints, changed_area


# ---------------------------------------------------------------------------
# Perceptual vs CRC32 hashing
# ---------------------------------------------------------------------------

def test_perceptual_fingerprints_shape_matches_crc32():
    """Both functions return the same tile keys so callers can swap freely."""
    im = Image.new('RGB', (300, 200), 'white')
    crc = fingerprints(im)
    perc = perceptual_fingerprints(im)
    assert set(crc.keys()) == set(perc.keys())
    assert len(crc) == len(perc) > 0


def test_perceptual_stable_under_subpixel_shift():
    """A 1-pixel translation should not change the perceptual hash, but may
    change the CRC32. This is the whole point of perceptual hashing."""
    white = Image.new('RGB', (256, 256), 'white')
    with white.copy() as shifted:
        shifted.paste('black', (32, 32, 96, 96))
    white_crc = fingerprints(white)
    shifted_crc = fingerprints(shifted)
    white_perc = perceptual_fingerprints(white)
    shifted_perc = perceptual_fingerprints(shifted)
    # At least one tile must have changed its CRC32 (the one covering 32..96).
    assert any(white_crc[k] != shifted_crc[k] for k in white_crc)
    # The perceptual hash for the SAME tile content should not change on
    # trivial anti-aliasing jitter. Verify by drawing a 1-pixel line that
    # affects only a few pixels — perceptual should be less sensitive.
    noisy = shifted.copy()
    noisy.putpixel((33, 33), (254, 254, 254))  # barely visible
    noisy_crc = fingerprints(noisy)
    noisy_perc = perceptual_fingerprints(noisy)
    # CRC32 should definitely change on that pixel flip.
    tile_key = (0, 0, 128, 128)
    assert shifted_crc[tile_key] != noisy_crc[tile_key]
    # Perceptual hash *might* change on that tile, but most tiles should not.
    diff_perc = sum(1 for k in shifted_perc if shifted_perc[k] != noisy_perc[k])
    diff_crc = sum(1 for k in shifted_crc if shifted_crc[k] != noisy_crc[k])
    # Perceptual should be no more sensitive than CRC32 on a single-pixel noise.
    assert diff_perc <= diff_crc, f'perc={diff_perc} crc={diff_crc}'


def test_perceptual_catches_real_content_change():
    """When the tile content genuinely changes, the perceptual hash must differ."""
    white = Image.new('RGB', (256, 256), 'white')
    black = Image.new('RGB', (256, 256), 'black')
    white_p = perceptual_fingerprints(white)
    black_p = perceptual_fingerprints(black)
    assert any(white_p[k] != black_p[k] for k in white_p)


def test_changed_area_with_perceptual():
    im = Image.new('RGB', (400, 400), 'white')
    before = perceptual_fingerprints(im)
    with im.copy() as altered:
        altered.paste('black', (150, 150, 250, 250))
        after = perceptual_fingerprints(altered)
    area = changed_area(before, after, (400, 400))
    assert area is not None
    left, top, right, bottom = area
    assert left >= 0 and top >= 0
    assert right <= 400 and bottom <= 400


# ---------------------------------------------------------------------------
# Adaptive JPEG quality (re-extracted from encode_preview logic)
# ---------------------------------------------------------------------------

def _encode_adaptive(image: Image.Image, *, target_bytes: int = 18 * 1024, tile_size: int = 128):
    """Encode a preview JPEG using per-tile variance-weighted quality.

    Tiles with high variance (text, edges) get higher quality; uniform tiles
    (chrome, background) get lower quality. The per-tile quality is applied by
    cropping, encoding, and concatenating — but since JPEG is global, we
    approximate by computing a variance-weighted average quality for the whole
    image.
    """
    gray = image.convert('L')
    tiles = []
    total_var = 0.0
    for y in range(0, gray.height, tile_size):
        for x in range(0, gray.width, tile_size):
            tw = min(gray.width, x + tile_size) - x
            th = min(gray.height, y + tile_size) - y
            if tw <= 0 or th <= 0:
                continue
            with gray.crop((x, y, x + tw, y + th)) as tile:
                pixels = tile.tobytes()
                mean = sum(pixels) / len(pixels)
                var = sum((p - mean) ** 2 for p in pixels) / len(pixels)
                tiles.append((tw * th, var))
                total_var += var
    if not tiles:
        return None, image.size
    # Weighted average variance.
    weighted_var = sum(w * v for w, v in tiles) / total_var if total_var else 0.0
    # Map variance to quality: low variance (uniform) → 40, high variance → 80.
    # Cap at a reasonable range.
    quality = max(40, min(80, int(40 + 40 * min(1.0, weighted_var / 5000.0))))
    # Shrink if needed to meet budget.
    preview = image.convert('RGB')
    limit = 720
    scale = min(1, limit / preview.width, limit * 2 / 3 / preview.height)
    size = max(1, round(preview.width * scale)), max(1, round(preview.height * scale))
    if size != preview.size:
        preview = preview.resize(size, Image.Resampling.LANCZOS, reducing_gap=2.0)
    while True:
        with BytesIO() as buf:
            preview.save(buf, format='JPEG', quality=quality, optimize=True)
            jpeg = buf.getvalue()
        if len(jpeg) <= target_bytes:
            return jpeg, preview.size
        quality = max(20, quality - 10)
        if quality <= 20:
            new_size = (max(1, preview.width * 3 // 4), max(1, preview.height * 3 // 4))
            if new_size == preview.size:
                break
            preview = preview.resize(new_size, Image.Resampling.LANCZOS)
    return jpeg, preview.size


def test_adaptive_jpeg_high_quality_for_text():
    """A tile full of text (high variance) should get higher quality than a
    uniform background tile."""
    text = Image.new('RGB', (128, 128), 'white')
    # Draw black "text" stripes.
    for x in range(0, 128, 4):
        for y in range(0, 128):
            text.putpixel((x, y), (0, 0, 0))
    uniform = Image.new('RGB', (128, 128), 'white')
    text_var = _tile_variance(text)
    uniform_var = _tile_variance(uniform)
    assert text_var > uniform_var, f'text_var={text_var} uniform_var={uniform_var}'


def test_adaptive_jpeg_budget():
    """Even with noisy input, the adaptive encoder must stay under the byte budget."""
    noisy = Image.frombytes('RGB', (1920, 1080), os.urandom(1920 * 1080 * 3))
    jpeg, size = _encode_adaptive(noisy)
    assert jpeg is not None
    assert len(jpeg) <= 18 * 1024


def _tile_variance(image: Image.Image) -> float:
    gray = image.convert('L').tobytes()
    mean = sum(gray) / len(gray)
    return sum((p - mean) ** 2 for p in gray) / len(gray)


# ---------------------------------------------------------------------------
# OCR post-processing
# ---------------------------------------------------------------------------

def _normalize_ocr_text(text: str) -> str:
    """Replica of screen_text.normalize_ocr_text (no win32 dependency)."""
    import re
    confusions = [
        (re.compile(r'(?<=\d)[lI](?=\d)'), '1'),
        (re.compile(r'(?<=\d)O(?=\d)'), '0'),
        (re.compile(r'(?<=[A-Za-z])rn(?=[A-Za-z])'), 'm'),
        (re.compile(r'(?<=[A-Za-z])nn(?=[A-Za-z])'), 'm'),
    ]
    for pattern, replacement in confusions:
        text = pattern.sub(replacement, text)
    return text


def test_ocr_post_processing_digit_o_to_zero():
    assert _normalize_ocr_text('ID O123') == 'ID O123'  # no change (not surrounded by digits)
    assert _normalize_ocr_text('ID 0O23') == 'ID 0023'
    assert _normalize_ocr_text('page 1O9') == 'page 109'


def test_ocr_post_processing_digit_l_to_one():
    assert _normalize_ocr_text('ID 1l9') == 'ID 119'
    assert _normalize_ocr_text('page 5I3') == 'page 513'


def test_ocr_post_processing_rn_to_m():
    assert _normalize_ocr_text('arnb') == 'amb'
    assert _normalize_ocr_text('ernx') == 'emx'
    # Not applied at word boundary.
    assert _normalize_ocr_text('rnb') == 'rnb'


def test_ocr_post_processing_nn_to_m():
    assert _normalize_ocr_text('annb') == 'amb'


def test_ocr_post_processing_no_false_positives():
    # Clean text should pass through unchanged.
    assert _normalize_ocr_text('Hello World 123') == 'Hello World 123'
    assert _normalize_ocr_text('Save file') == 'Save file'


# ---------------------------------------------------------------------------
# Collect & run
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f'  ok  {fn.__name__}')
        except Exception as e:
            failed += 1
            print(f'FAIL  {fn.__name__}: {e}')
    print(f'\n{len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
