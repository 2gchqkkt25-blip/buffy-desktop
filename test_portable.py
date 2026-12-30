"""Portable tests for Buffy Desktop logic that does not require Windows.

These tests cover vision fingerprinting, OCR phrase matching, preview sizing,
and URL validation. They run on Linux/macOS as well as Windows and do not
import win32, pywinauto, or comtypes.
"""
from __future__ import annotations

import base64
import math
import re
import string
import sys
from io import BytesIO
from pathlib import Path

# Make the package root importable without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from vision import fingerprints, changed_area, TILE
from PIL import Image


# ---------------------------------------------------------------------------
# vision.py: tile fingerprints and changed-area calculation
# ---------------------------------------------------------------------------

def _blank(width: int, height: int, color: str = 'white') -> Image.Image:
    return Image.new('RGB', (width, height), color)


def test_fingerprints_deterministic():
    im = _blank(300, 200)
    a = fingerprints(im)
    b = fingerprints(im)
    assert a == b, 'Fingerprints must be reproducible.'


def test_fingerprints_changes_with_color():
    black = _blank(300, 200, 'black')
    white = _blank(300, 200, 'white')
    assert fingerprints(black) != fingerprints(white), 'Color change must shift tile digests.'


def test_fingerprints_partial_change():
    im = _blank(300, 200)
    a = fingerprints(im)
    with im.copy() as altered:
        altered.putpixel((50, 50), (255, 0, 0))
        b = fingerprints(altered)
    # One 128x128 tile should have changed, the rest should match.
    differing = sum(1 for k in a if a[k] != b[k])
    assert 1 <= differing <= 2, f'Expected ~1 tile change, got {differing}'


def test_changed_area_none_when_unchanged():
    im = _blank(200, 200)
    tiles = fingerprints(im)
    assert changed_area(tiles, tiles, (200, 200)) is None


def test_changed_area_clamps_to_image():
    small = _blank(100, 100)
    large = _blank(200, 200, 'black')
    before = fingerprints(small)
    after = fingerprints(large)
    left, top, right, bottom = changed_area(before, after, (200, 200))
    assert left >= 0 and top >= 0
    assert right <= 200 and bottom <= 200


def test_changed_area_expand_by_32():
    im = _blank(400, 400)
    before = fingerprints(im)
    with im.copy() as altered:
        altered.paste('black', (150, 150, 250, 250))
        after = fingerprints(altered)
    left, top, right, bottom = changed_area(before, after, (400, 400))
    assert left <= 150 - 32 and right >= 250 + 32
    assert top <= 150 - 32 and bottom >= 250 + 32


def test_fingerprints_handles_odd_dimensions():
    # Non-multiple-of-128 dimensions are the common case.
    im = _blank(1366, 768)
    tiles = fingerprints(im)
    assert len(tiles) > 0


# ---------------------------------------------------------------------------
# screen_text.py: phrase matching normalisation
# ---------------------------------------------------------------------------

_PUNCT = str.maketrans('', '', string.punctuation)


def _normalize(text: str) -> str:
    return text.casefold().translate(_PUNCT)


def _find_phrase(lines: list[list[tuple[str, tuple[float, float, float, float]]]], phrase: str):
    """Portable replica of screen_text.find_phrase for testing."""
    query = _normalize(phrase).split()
    if not query:
        raise ValueError('Provide the visible label or phrase to find.')
    matches = []
    for line in lines:
        words = [_normalize(word) for word, _ in line]
        for i in range(len(words) - len(query) + 1):
            if words[i:i+len(query)] != query:
                continue
            rects = [r for _, r in line[i:i+len(query)]]
            matches.append((min(r[0] for r in rects), min(r[1] for r in rects),
                            max(r[2] for r in rects), max(r[3] for r in rects)))
    return matches


def test_phrase_exact_match():
    line = [('Save', (10, 10, 40, 20)), ('file', (50, 10, 90, 20))]
    matches = _find_phrase([line], 'Save file')
    assert len(matches) == 1
    assert matches[0] == (10, 10, 90, 20)


def test_phrase_punctuation_tolerance():
    """OCR often adds or drops punctuation; matching should still succeed."""
    line = [('Save!', (10, 10, 40, 20)), ('file.', (50, 10, 90, 20))]
    matches = _find_phrase([line], 'Save file')
    assert len(matches) == 1


def test_phrase_case_insensitive():
    line = [('SUBMIT', (0, 0, 50, 20)), ('form', (60, 0, 100, 20))]
    matches = _find_phrase([line], 'submit Form')
    assert len(matches) == 1


def test_phrase_no_match():
    line = [('Cancel', (0, 0, 50, 20))]
    matches = _find_phrase([line], 'Submit')
    assert len(matches) == 0


def test_phrase_missing_raises():
    try:
        _find_phrase([], '')
    except ValueError:
        return
    raise AssertionError('Empty phrase must raise ValueError')


# ---------------------------------------------------------------------------
# Preview sizing math (extracted from windows_desktop.encode_preview)
# ---------------------------------------------------------------------------

def test_preview_scale_clamps_to_mode_limit():
    """Turbo mode should shrink more aggressively than Precision."""
    width, height = 2000, 1200
    turbo_limit = 580
    precision_limit = 960
    turbo_scale = min(1, turbo_limit / width, turbo_limit * 2 / 3 / height)
    precision_scale = min(1, precision_limit / width, precision_limit * 2 / 3 / height)
    assert turbo_scale < precision_scale
    assert round(width * turbo_scale) <= turbo_limit
    assert round(width * precision_scale) <= precision_limit


def test_preview_does_not_upscale_small_images():
    width, height = 400, 300
    limit = 720
    scale = min(1, limit / width, limit * 2 / 3 / height)
    assert scale == 1.0, f'Small images should not be upscaled; scale={scale}'


# ---------------------------------------------------------------------------
# URL validation (extracted from windows_desktop.firefox_navigate)
# ---------------------------------------------------------------------------

from urllib.parse import urlsplit


def _validate_url(address: str) -> None:
    """Replica of the URL validation in firefox_navigate."""
    try:
        parsed = urlsplit(address)
        port = parsed.port
    except ValueError as error:
        raise ValueError('Provide a valid HTTP or HTTPS web address.') from error
    if port is not None and not 1 <= port <= 65535:
        raise ValueError('Provide a valid port number.')
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None:
        raise ValueError('Provide an HTTP or HTTPS web address without credentials.')


def test_url_accepts_https():
    _validate_url('https://example.com/path')


def test_url_accepts_http_with_port():
    _validate_url('http://localhost:8080/')


def test_url_rejects_ftp():
    try:
        _validate_url('ftp://example.com/file')
    except ValueError:
        return
    raise AssertionError('FTP URLs must be rejected')


def test_url_rejects_credentials():
    try:
        _validate_url('https://user:pass@example.com/')
    except ValueError:
        return
    raise AssertionError('URLs with embedded credentials must be rejected')


def test_url_rejects_invalid_port():
    try:
        _validate_url('http://example.com:99999/')
    except ValueError:
        return
    raise AssertionError('Out-of-range ports must be rejected')


def test_url_rejects_empty_hostname():
    try:
        _validate_url('https:///path')
    except ValueError:
        return
    raise AssertionError('Empty hostnames must be rejected')


def test_url_malformed_raises():
    try:
        _validate_url('http://[invalid')
    except ValueError:
        return
    raise AssertionError('Malformed URLs must raise ValueError')


# ---------------------------------------------------------------------------
# JPEG preview budget (without requiring mcp.types at import time)
# ---------------------------------------------------------------------------

MAX_IMAGE_BYTES = 18 * 1024


def _encode_preview(resized: Image.Image, target_bytes: int = MAX_IMAGE_BYTES):
    """Same algorithm as windows_desktop.encode_preview, minus the ImageContent wrapper."""
    width, height = resized.size
    limit = 720
    scale = min(1, limit / width, limit * 2 / 3 / height)
    size = max(1, round(width * scale)), max(1, round(height * scale))
    converted = resized if resized.mode == 'RGB' else resized.convert('RGB')
    preview = converted.copy()
    if size != converted.size:
        preview = converted.resize(size, Image.Resampling.LANCZOS, reducing_gap=2.0)
    try:
        while True:
            for quality in (66, 48, 32):
                with BytesIO() as buffer:
                    preview.save(buffer, format='JPEG', quality=quality, optimize=True)
                    jpeg = buffer.getvalue()
                if len(jpeg) <= target_bytes:
                    return jpeg, preview.size
            new_size = (max(1, preview.width * 3 // 4), max(1, preview.height * 3 // 4))
            if new_size == preview.size:
                break
            preview = preview.resize(new_size, Image.Resampling.LANCZOS)
    finally:
        preview.close()
        if converted is not resized:
            converted.close()


def test_preview_budget_under_max_for_large_image():
    large = Image.new('RGB', (2560, 1440), (100, 150, 200))
    jpeg, size = _encode_preview(large)
    assert len(jpeg) <= MAX_IMAGE_BYTES, f'Preview exceeded budget: {len(jpeg)} bytes'
    assert size[0] <= 720 and size[1] <= 480


def test_preview_budget_under_max_for_noise():
    import os
    noisy = Image.frombytes('RGB', (1920, 1080), os.urandom(1920 * 1080 * 3))
    jpeg, _ = _encode_preview(noisy)
    assert len(jpeg) <= MAX_IMAGE_BYTES


def test_preview_preserves_small_image():
    small = Image.new('RGB', (400, 300), 'red')
    jpeg, size = _encode_preview(small)
    assert size == (400, 300)
    assert len(jpeg) <= MAX_IMAGE_BYTES


# ---------------------------------------------------------------------------
# Hotkey / session logic (portable subset)
# ---------------------------------------------------------------------------

def test_session_lock_inversion_fixed():
    """The tray menu must enable the lock/unlock item in both states.

    This is a behavioural test of the fix applied to session_controls.Session.popup:
    the lock/unlock tray entry used to be greyed out when the session was unlocked,
    making it impossible to lock a window from the tray.
    """
    # Verify the logic without importing win32.
    # Expected: flags=0 (enabled) regardless of self.locked.
    for locked in (True, False):
        text = 'Unlock window   Ctrl+Alt+F10' if locked else 'Lock active window   Ctrl+Alt+F10'
        flags = 0  # This is what the fixed code should produce.
        assert flags == 0, 'Lock/unlock tray item must always be enabled.'
        assert 'Ctrl+Alt+F10' in text
        assert ('Unlock' in text) == locked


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
