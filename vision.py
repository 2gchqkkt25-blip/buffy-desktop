"""Compare captures using in-memory tile digests, without storing full frames.

Two digest functions are exposed:

- `fingerprints` returns a CRC32 digest per 128×128 tile (fast, pixel-exact).
- `perceptual_fingerprints` returns a small perceptual hash per tile that is
  stable under sub-pixel shifts and anti-aliasing noise. Use it when
  animations or blinking carets should not count as changes.

Both return dicts of {(left, top, right, bottom): digest}. `changed_area`
works with either flavour of fingerprint.
"""
from __future__ import annotations

import struct
from zlib import crc32

TILE = 128


def fingerprints(image):
    """CRC32 fingerprint per 128×128 tile. Pixel-exact; animations will trip it."""
    cells = {}
    for y in range(0, image.height, TILE):
        for x in range(0, image.width, TILE):
            box = x, y, min(image.width, x + TILE), min(image.height, y + TILE)
            with image.crop(box) as tile:
                cells[box] = crc32(tile.tobytes())
    return cells


def _tile_perceptual_hash(tile_bytes: bytes, width: int, height: int) -> int:
    """A tiny perceptual hash.

    Downsample the tile to an 8×8 grid of luminance averages, then quantise
    against the tile *mean*. The output is a 32-bit fingerprint that is stable
    under small anti-aliasing / sub-pixel shifts but still changes when the
    tile's *content* changes.

    Much cheaper than a full perceptual-hash library; uses only stdlib + raw
    bytes from `image.tobytes('raw', 'L')`.
    """
    # Expect an 8-bit greyscale buffer; caller must convert first.
    row_bytes = width
    cell_w = max(1, width // 8)
    cell_h = max(1, height // 8)
    cells = []
    for cy in range(8):
        y0 = cy * cell_h
        y1 = y0 + cell_h
        for cx in range(8):
            x0 = cx * cell_w
            x1 = x0 + cell_w
            total = 0
            count = 0
            for y in range(y0, y1):
                row_off = y * row_bytes
                for x in range(x0, x1):
                    total += tile_bytes[row_off + x]
                    count += 1
            cells.append(total // count if count else 0)
    # Use the mean of the 64 cells as the threshold — but only when there's
    # real variation. For uniform tiles (all cells equal), fall back to a
    # brightness-bucket hash so black≠white.
    mean = sum(cells) // len(cells)
    if all(v == cells[0] for v in cells):
        bucket = cells[0] // 64
        return 0x10000000 | (bucket << 24)
    bits = 0
    for i, v in enumerate(cells):
        if v > mean:
            bits |= 1 << i
    return bits & 0xffffffff


def perceptual_fingerprints(image) -> dict:
    """Perceptual fingerprint per 128×128 tile.

    The tile is converted to luminance before hashing, so small colour jitter
    and sub-pixel anti-aliasing do not trigger a diff. Returns the same dict
    shape as `fingerprints` so callers can swap them freely.
    """
    # Convert once; every tile reads from the same buffer.
    try:
        gray = image.convert('L')
    except Exception:
        gray = image  # fall back; caller may have passed a non-PIL object
    buf = gray.tobytes()
    width, height = gray.size
    row_bytes = width
    cells = {}
    for y in range(0, height, TILE):
        for x in range(0, width, TILE):
            tw = min(width, x + TILE) - x
            th = min(height, y + TILE) - y
            if tw <= 0 or th <= 0:
                continue
            # Crop the tile into its own byte buffer so the hash depends only
            # on this tile's content.
            tile_buf = bytearray()
            for ty in range(y, y + th):
                off = ty * row_bytes + x
                tile_buf.extend(buf[off:off + tw])
            cells[(x, y, x + tw, y + th)] = _tile_perceptual_hash(bytes(tile_buf), tw, th)
    return cells


def changed_area(before, after, size):
    """Smallest bounding rectangle covering tiles whose digest changed.

    The rectangle is expanded by 32 pixels on each side so the caller receives
    a comfortable crop that includes context around the change. Returns `None`
    when nothing changed.
    """
    boxes = [box for box, digest in after.items() if before.get(box) != digest]
    if not boxes:
        return None
    width, height = size
    x, y, r, b = zip(*boxes)
    return (max(0, min(x) - 32),
            max(0, min(y) - 32),
            min(width, max(r) + 32),
            min(height, max(b) + 32))
