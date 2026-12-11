"""Click-through Windows border that displays recent Buffy activity."""

import ctypes as ct
from ctypes import wintypes as wt
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from time import monotonic

import win32api
import win32con as w
import win32gui as gui


GLOW_SECONDS = 3.5
FADE_SECONDS = 0.6
MARGIN = 7
WINDOW_CLASS = 'BuffyDesktopActivityGlow'
COLORS = [(15, 70, 80), (18, 109, 113), (37, 175, 165), (106, 248, 218),
          (106, 248, 218), (37, 175, 165), (18, 109, 113), (15, 70, 80), (15, 70, 80)]

_requests = SimpleQueue()
_lock = Lock()
_worker = None
_paused = Event()
_ready = Event()
_hotkey_registered = False
HOTKEY_ID = 1
PAUSE_SHORTCUT = 'Ctrl+Alt+F11'
_create_region = ct.WinDLL('gdi32', use_last_error=True).CreateRectRgn
_create_region.argtypes = [ct.c_int] * 4
_create_region.restype = wt.HRGN


def start_indicator() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _ready.clear()
            _worker = Thread(target=_draw_activity, name='Buffy activity border', daemon=True)
            _worker.start()
    _ready.wait(timeout=1)


def paused() -> bool:
    return _paused.is_set()


def hotkey_registered() -> bool:
    return _hotkey_registered


def highlight(target: int | None) -> None:
    if target and not paused():
        start_indicator()
        _requests.put((target, monotonic() + GLOW_SECONDS))


def _window_proc(handle, message, wparam, lparam):
    if message == w.WM_HOTKEY and wparam == HOTKEY_ID:
        if paused():
            _paused.clear()
        else:
            _paused.set()
        return 0
    if message == w.WM_NCHITTEST:
        return w.HTTRANSPARENT
    if message == w.WM_MOUSEACTIVATE:
        return w.MA_NOACTIVATE
    if message == w.WM_PAINT:
        dc, paint = gui.BeginPaint(handle)
        try:
            _, _, width, height = gui.GetClientRect(handle)
            for inset, color in enumerate(COLORS):
                if width <= 2 * inset or height <= 2 * inset:
                    break
                brush = gui.CreateSolidBrush(win32api.RGB(*color))
                try:
                    gui.FrameRect(dc, (inset, inset, width - inset, height - inset), brush)
                finally:
                    gui.DeleteObject(brush)
        finally:
            gui.EndPaint(handle, paint)
        return 0
    return gui.DefWindowProc(handle, message, wparam, lparam)


def _draw_activity() -> None:
    global _hotkey_registered
    window_class = gui.WNDCLASS()
    window_class.hInstance = win32api.GetModuleHandle(None)
    window_class.lpszClassName = WINDOW_CLASS
    window_class.lpfnWndProc = _window_proc
    gui.RegisterClass(window_class)
    style = w.WS_EX_LAYERED | w.WS_EX_TRANSPARENT | w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE
    overlay = gui.CreateWindowEx(style, WINDOW_CLASS, 'Buffy activity', w.WS_POPUP,
                                 0, 0, 0, 0, 0, 0, window_class.hInstance, None)
    target = None
    deadline = 0.0
    last_bounds = None
    last_alpha = None
    try:
        try:
            gui.RegisterHotKey(overlay, HOTKEY_ID, w.MOD_CONTROL | w.MOD_ALT | 0x4000, w.VK_F11)
            _hotkey_registered = True
        except gui.error:
            _hotkey_registered = False
        finally:
            _ready.set()
        while True:
            try:
                target, deadline = _requests.get(timeout=0.03 if last_bounds else 0.2)
                while not _requests.empty():
                    target, deadline = _requests.get_nowait()
            except Empty:
                pass
            gui.PumpWaitingMessages()
            if paused():
                deadline = 0.0
            remaining = deadline - monotonic()
            if (remaining <= 0 or not target or not gui.IsWindow(target)
                    or gui.IsIconic(target) or not gui.IsWindowVisible(target)):
                if last_bounds is not None:
                    gui.ShowWindow(overlay, w.SW_HIDE)
                    last_bounds = None
                continue
            try:
                left, top, right, bottom = gui.GetWindowRect(target)
                maximized = gui.GetWindowPlacement(target)[1] == w.SW_SHOWMAXIMIZED
            except gui.error:
                continue
            left, top, right, bottom = left - MARGIN, top - MARGIN, right + MARGIN, bottom + MARGIN
            if maximized:
                monitor = win32api.MonitorFromWindow(target, w.MONITOR_DEFAULTTONEAREST)
                monitor_left, monitor_top, monitor_right, monitor_bottom = win32api.GetMonitorInfo(monitor)['Monitor']
                left, top = max(left, monitor_left), max(top, monitor_top)
                right, bottom = min(right, monitor_right), min(bottom, monitor_bottom)
            width, height = right - left, bottom - top
            bounds = (left, top, width, height)
            alpha = round(240 * min(1, remaining / FADE_SECONDS))
            if alpha != last_alpha:
                gui.SetLayeredWindowAttributes(overlay, 0, alpha, w.LWA_ALPHA)
                last_alpha = alpha
            if bounds != last_bounds:
                _set_border_region(overlay, width, height)
                gui.SetWindowPos(overlay, w.HWND_TOPMOST, *bounds, w.SWP_NOACTIVATE | w.SWP_SHOWWINDOW)
                gui.InvalidateRect(overlay, None, True)
                last_bounds = bounds
    finally:
        if _hotkey_registered:
            gui.UnregisterHotKey(overlay, HOTKEY_ID)
            _hotkey_registered = False
        gui.DestroyWindow(overlay)
        gui.UnregisterClass(WINDOW_CLASS, window_class.hInstance)


def _set_border_region(overlay: int, width: int, height: int) -> None:
    inset = len(COLORS)
    border = _create_region(0, 0, width, height)
    inner = _create_region(inset, inset, max(inset, width - inset), max(inset, height - inset))
    try:
        gui.CombineRgn(border, border, inner, w.RGN_DIFF)
        gui.SetWindowRgn(overlay, border, True)
    except Exception:
        gui.DeleteObject(border)
        raise
    finally:
        gui.DeleteObject(inner)
