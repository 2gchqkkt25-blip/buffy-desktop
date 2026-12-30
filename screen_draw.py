"""Click-through guidance overlay for Buffy Desktop.

`draw` puts labels, boxes, points and arrows on screen without taking focus or
blocking clicks. Annotations hide by themselves after a timeout, or earlier
when Buffy calls another desktop tool or the user pauses control.
"""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import math
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont
import win32api
import win32con as w
import win32gui as gui

WINDOW_CLASS = 'BuffyDesktopGuidanceOverlay'
ACCENT = (37, 175, 165, 255)
AMBER = (255, 189, 79, 255)
DARK = (14, 25, 43, 235)
WHITE = (255, 255, 255, 255)

user32 = ct.WinDLL('user32', use_last_error=True)
gdi32 = ct.WinDLL('gdi32', use_last_error=True)
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.ReleaseDC.restype = ct.c_int
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.DeleteDC.restype = wt.BOOL
gdi32.CreateDIBSection.argtypes = [wt.HDC, ct.c_void_p, wt.UINT,
                                   ct.POINTER(ct.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteObject.restype = wt.BOOL


class _BITMAPINFOHEADER(ct.Structure):
    _fields_ = [('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG),
                ('biPlanes', wt.WORD), ('biBitCount', wt.WORD), ('biCompression', wt.DWORD),
                ('biSizeImage', wt.DWORD), ('biXPelsPerMeter', wt.LONG),
                ('biYPelsPerMeter', wt.LONG), ('biClrUsed', wt.DWORD),
                ('biClrImportant', wt.DWORD)]


class _BITMAPINFO(ct.Structure):
    _fields_ = [('bmiHeader', _BITMAPINFOHEADER), ('bmiColors', wt.DWORD * 1)]


class _BLENDFUNCTION(ct.Structure):
    _fields_ = [('BlendOp', ct.c_ubyte), ('BlendFlags', ct.c_ubyte),
                ('SourceConstantAlpha', ct.c_ubyte), ('AlphaFormat', ct.c_ubyte)]


class _SIZE(ct.Structure):
    _fields_ = [('cx', wt.LONG), ('cy', wt.LONG)]


user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ct.POINTER(wt.POINT),
                                       ct.POINTER(_SIZE), wt.HDC, ct.POINTER(wt.POINT),
                                       wt.COLORREF, ct.POINTER(_BLENDFUNCTION), wt.DWORD]
user32.UpdateLayeredWindow.restype = wt.BOOL

_requests = SimpleQueue()
_lock = Lock()
_worker = None
_ready = Event()
_NOTHING = object()
GUIDANCE_TOOLS = {'listen', 'speak', 'draw'}


# ---------------------------------------------------------------------------
# Rendering (pure, testable)
# ---------------------------------------------------------------------------

_font_cache = {}


def _font(size: int, bold: bool = False):
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    windir = Path(os.environ.get('WINDIR', 'C:/Windows'))
    names = ('segoeuib.ttf', 'arialbd.ttf') if bold else ('segoeui.ttf', 'arial.ttf')
    font = None
    for name in names:
        try:
            font = ImageFont.truetype(str(windir / 'Fonts' / name), size)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    _font_cache[key] = font
    return font


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines = []
    for paragraph in text.splitlines() or ['']:
        words = paragraph.split()
        if not words:
            lines.append('')
            continue
        line = words[0]
        for word in words[1:]:
            candidate = line + ' ' + word
            box = draw.textbbox((0, 0), candidate, font=font)
            if box[2] - box[0] <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines[:6]


def _bubble(draw, image_size, anchor_x, anchor_y, text, *, fill=DARK, outline=ACCENT):
    """Draw a rounded text bubble near (anchor_x, anchor_y), kept on screen."""
    if not text:
        return
    width, height = image_size
    font = _font(20, bold=True)
    lines = _wrap(draw, text, font, max(120, min(420, width - 40)))
    line_height = 26
    text_width = max((draw.textbbox((0, 0), line, font=font)[2] for line in lines), default=60)
    box_width = min(width - 8, text_width + 24)
    box_height = min(height - 8, len(lines) * line_height + 16)
    x = _clamp(int(anchor_x), 4, max(4, width - box_width - 4))
    y = _clamp(int(anchor_y), 4, max(4, height - box_height - 4))
    draw.rounded_rectangle((x, y, x + box_width, y + box_height), radius=9,
                           fill=fill, outline=outline, width=2)
    for index, line in enumerate(lines):
        draw.text((x + 12, y + 8 + index * line_height), line, font=font, fill=WHITE)
    return x, y, box_width, box_height


def render_annotations(items: list[dict], width: int, height: int) -> Image.Image:
    """Return an RGBA image of the annotations in local coordinates."""
    canvas = Image.new('RGBA', (max(1, width), max(1, height)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    for item in items:
        kind = str(item.get('kind') or 'text')
        x = int(item.get('x', 0))
        y = int(item.get('y', 0))
        text = str(item.get('text') or '')
        if kind == 'box':
            box_width = max(8, int(item.get('width') or 0))
            box_height = max(8, int(item.get('height') or 0))
            left = _clamp(x, 0, max(0, width - 1))
            top = _clamp(y, 0, max(0, height - 1))
            right = _clamp(x + box_width, 0, width - 1)
            bottom = _clamp(y + box_height, 0, height - 1)
            if right > left and bottom > top:
                draw.rectangle((left, top, right, bottom), outline=AMBER, width=4)
                if text:
                    _bubble(draw, (width, height), left, top - 44, text)
        elif kind == 'point':
            radius = 18
            cx = _clamp(x, radius, max(radius, width - radius))
            cy = _clamp(y, radius, max(radius, height - radius))
            draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                         outline=AMBER, width=4, fill=(14, 25, 43, 60))
            draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=ACCENT)
            if text:
                _bubble(draw, (width, height), cx + 24, cy - 44, text)
        elif kind == 'arrow':
            x2 = int(item.get('x2') if item.get('x2') is not None else x)
            y2 = int(item.get('y2') if item.get('y2') is not None else y)
            sx = _clamp(x, 0, width - 1)
            sy = _clamp(y, 0, height - 1)
            ex = _clamp(x2, 0, width - 1)
            ey = _clamp(y2, 0, height - 1)
            draw.line((sx, sy, ex, ey), fill=AMBER, width=5)
            angle = math.atan2(ey - sy, ex - sx)
            head = 16
            left = (ex - head * math.cos(angle - 0.45), ey - head * math.sin(angle - 0.45))
            right = (ex - head * math.cos(angle + 0.45), ey - head * math.sin(angle + 0.45))
            draw.polygon([(ex, ey), left, right], fill=AMBER)
            if text:
                _bubble(draw, (width, height), ex + 16, ey - 44, text)
        else:  # text
            _bubble(draw, (width, height), x, y, text)
    return canvas


# ---------------------------------------------------------------------------
# Layered window overlay thread
# ---------------------------------------------------------------------------

def start_overlay() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _ready.clear()
            _worker = Thread(target=_draw_loop, name='Buffy guidance overlay', daemon=True)
            _worker.start()
    _ready.wait(timeout=1)


def show(items: list[dict], duration_ms: int = 5000) -> None:
    start_overlay()
    _requests.put((items, max(500, min(60000, int(duration_ms)))))


def clear() -> None:
    if _worker is not None and _worker.is_alive():
        _requests.put(None)


def _window_proc(handle, message, wparam, lparam):
    return gui.DefWindowProc(handle, message, wparam, lparam)


def _hide(handle: int) -> None:
    try:
        gui.ShowWindow(handle, w.SW_HIDE)
    except (gui.error, OSError):
        pass


def _paint_layered(handle: int, image: Image.Image, left: int, top: int) -> None:
    width, height = image.size
    blue, green, red, alpha = image.split()
    red = ImageChops.multiply(red, alpha)
    green = ImageChops.multiply(green, alpha)
    blue = ImageChops.multiply(blue, alpha)
    data = Image.merge('RGBA', (blue, green, red, alpha)).tobytes('raw', 'BGRA')

    screen_dc = user32.GetDC(0)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    hbitmap = old = None
    try:
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ct.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        bits = ct.c_void_p()
        hbitmap = gdi32.CreateDIBSection(mem_dc, ct.byref(bmi), 0, ct.byref(bits), None, 0)
        if not hbitmap or not bits.value:
            return
        ct.memmove(bits.value, data, min(len(data), width * height * 4))
        old = gdi32.SelectObject(mem_dc, hbitmap)
        size = _SIZE(width, height)
        source = wt.POINT(0, 0)
        destination = wt.POINT(left, top)
        blend = _BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
        user32.UpdateLayeredWindow(handle, screen_dc, ct.byref(destination), ct.byref(size),
                                   mem_dc, ct.byref(source), 0, ct.byref(blend), 2)
    finally:
        if old:
            gdi32.SelectObject(mem_dc, old)
        if hbitmap:
            gdi32.DeleteObject(hbitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(0, screen_dc)


def _draw_loop() -> None:
    window_class = gui.WNDCLASS()
    window_class.hInstance = win32api.GetModuleHandle(None)
    window_class.lpszClassName = WINDOW_CLASS
    window_class.lpfnWndProc = _window_proc
    try:
        gui.RegisterClass(window_class)
    except gui.error:
        pass
    style = (w.WS_EX_LAYERED | w.WS_EX_TRANSPARENT | w.WS_EX_TOOLWINDOW
             | w.WS_EX_NOACTIVATE | w.WS_EX_TOPMOST)
    handle = gui.CreateWindowEx(style, WINDOW_CLASS, 'Buffy guidance', w.WS_POPUP,
                                0, 0, 1, 1, 0, 0, window_class.hInstance, None)
    left = user32.GetSystemMetrics(76)
    top = user32.GetSystemMetrics(77)
    width = max(1, user32.GetSystemMetrics(78))
    height = max(1, user32.GetSystemMetrics(79))
    _ready.set()
    deadline = 0.0
    try:
        while True:
            try:
                request = _requests.get(timeout=0.04)
            except Empty:
                request = _NOTHING
            while request is not _NOTHING:
                if request is None:
                    _hide(handle)
                    deadline = 0.0
                else:
                    items, duration_ms = request
                    try:
                        image = render_annotations(items, width, height)
                        _paint_layered(handle, image, left, top)
                        deadline = time.monotonic() + duration_ms / 1000
                    except (gui.error, OSError, ValueError):
                        deadline = 0.0
                try:
                    request = _requests.get_nowait()
                except Empty:
                    request = _NOTHING
            if deadline and time.monotonic() >= deadline:
                _hide(handle)
                deadline = 0.0
    finally:
        _hide(handle)
        try:
            gui.DestroyWindow(handle)
        except gui.error:
            pass
        try:
            gui.UnregisterClass(WINDOW_CLASS, window_class.hInstance)
        except gui.error:
            pass
