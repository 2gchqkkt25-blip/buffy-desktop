"""Click-through Windows border that displays recent Buffy activity."""

import ctypes as ct
from dashboard import Dashboard
from session_controls import session, TRAY
import math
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

_dashboard = None
_pill = _ring = None
_pulse = None
ACCENTS = {'observing': (88, 169, 255), 'waiting': (255, 189, 79),
           'blocked': (255, 93, 105), 'attention': (195, 150, 255),
           'paused': (152, 161, 180), 'working': (72, 239, 207)}


def pulse(x, y, clicked=False):
    global _pulse
    _pulse = x, y, monotonic(), clicked


def visual_state():
    if session.stopped:
        return 'blocked', 'Stopped'
    if paused():
        return 'paused', 'Paused'
    if session.corner is not None:
        return 'attention', 'Mark opposite corner'
    return session.state, session.label


def paint_badge(handle, dc, width, height):
    state, label = visual_state()
    accent = win32api.RGB(*ACCENTS.get(state, ACCENTS['working']))
    brush = gui.CreateSolidBrush(accent if handle == _ring else win32api.RGB(14, 25, 43))
    try:
        gui.FillRect(dc, (0, 0, width, height), brush)
        if handle == _pill:
            gui.SetBkMode(dc, w.TRANSPARENT)
            gui.SetTextColor(dc, accent)
            gui.DrawText(dc, 'Buffy  /  ' + label, -1, (0, 0, width, height),
                         w.DT_CENTER | w.DT_VCENTER | w.DT_SINGLELINE | w.DT_END_ELLIPSIS)
    finally:
        gui.DeleteObject(brush)


_requests = SimpleQueue()
_lock = Lock()
_worker = None
_paused = Event()
_ready = Event()
_hotkey_registered = False
HOTKEY_ID = 1
PAUSE_SHORTCUT = 'Ctrl+Alt+F11'

# Optional callbacks invoked when the pause state changes. The connector
# registers a hook here to reset its consecutive-input budget.
_pause_change_callbacks: list = []


def on_pause_change(callback) -> None:
    """Register a zero-arg callback invoked after every pause/resume toggle."""
    _pause_change_callbacks.append(callback)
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
    if message == TRAY and lparam in (w.WM_LBUTTONUP, w.WM_RBUTTONUP):
        try:
            if session.popup(handle, _paused):
                _dashboard.show()
                session.dashboard = _dashboard.hwnd
        except (gui.error, OSError, RuntimeError):
            # Never let a transient tray/menu failure kill the indicator loop.
            pass
        return 0
    if message == w.WM_HOTKEY:
        try:
            if wparam != HOTKEY_ID:
                session.hotkey(wparam)
                if _dashboard:
                    _dashboard.refresh()
                highlight(gui.GetForegroundWindow())
                return 0
            session.revision += 1
            if paused():
                _paused.clear()
            else:
                _paused.set()
            for cb in _pause_change_callbacks:
                try:
                    cb()
                except Exception:
                    pass
            if _dashboard:
                _dashboard.refresh()
        except (gui.error, OSError, RuntimeError):
            pass
        return 0
    if message == w.WM_NCHITTEST:
        return w.HTTRANSPARENT
    if message == w.WM_MOUSEACTIVATE:
        return w.MA_NOACTIVATE
    if message == w.WM_PAINT:
        dc, paint = gui.BeginPaint(handle)
        try:
            _, _, width, height = gui.GetClientRect(handle)
            if handle in (_pill, _ring):
                paint_badge(handle, dc, width, height)
                return 0
            accent = ACCENTS.get(visual_state()[0], ACCENTS['working'])
            for inset, color in enumerate(COLORS):
                color = tuple(round(c * color[1] / 248) for c in accent)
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
    global _hotkey_registered, _pill, _ring, _dashboard
    window_class = gui.WNDCLASS()
    window_class.hInstance = win32api.GetModuleHandle(None)
    window_class.lpszClassName = WINDOW_CLASS
    window_class.lpfnWndProc = _window_proc
    gui.RegisterClass(window_class)
    style = w.WS_EX_LAYERED | w.WS_EX_TRANSPARENT | w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE
    overlay = gui.CreateWindowEx(style, WINDOW_CLASS, 'Buffy activity', w.WS_POPUP,
                                 0, 0, 0, 0, 0, 0, window_class.hInstance, None)
    def effect_window():
        return gui.CreateWindowEx(style, WINDOW_CLASS, '', w.WS_POPUP, 0, 0, 0, 0,
                                  0, 0, window_class.hInstance, None)
    _pill, _ring = effect_window(), effect_window()
    gui.SetWindowRgn(_pill, gui.CreateRoundRectRgn(0, 0, 260, 34, 32, 32), False)
    last_state = None
    _dashboard = Dashboard(_paused)
    session.install(overlay)
    target = None
    deadline = 0.0
    last_bounds = None
    last_alpha = None
    pill_bounds = None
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
                target, deadline = _requests.get(timeout=0.025 if last_bounds else 0.05)
                while not _requests.empty():
                    target, deadline = _requests.get_nowait()
            except Empty:
                pass
            try:
                gui.PumpWaitingMessages()
            except (gui.error, OSError):
                pass
            state = visual_state()
            if state != last_state:
                try:
                    gui.InvalidateRect(_pill, None, True)
                    gui.InvalidateRect(overlay, None, True)
                except (gui.error, OSError):
                    pass
                last_state = state
            point = _pulse
            if session.effects and point and monotonic() - point[2] < .28 and not paused() and not session.stopped:
                try:
                    x, y, when, clicked = point
                    t = (monotonic() - when) / .28
                    r = int(9 + 18*t) if clicked else 15
                    outer = gui.CreateRoundRectRgn(0, 0, 2*r, 2*r, 2*r, 2*r)
                    inner = gui.CreateRoundRectRgn(2, 2, 2*r-2, 2*r-2, 2*r-4, 2*r-4)
                    try:
                        gui.CombineRgn(outer, outer, inner, w.RGN_DIFF)
                        gui.SetWindowRgn(_ring, outer, True)
                        outer = None  # Ownership transferred to the window.
                    finally:
                        gui.DeleteObject(inner)
                        if outer is not None:
                            gui.DeleteObject(outer)
                    gui.SetLayeredWindowAttributes(_ring, 0, max(1, int(245*(1-t))), w.LWA_ALPHA)
                    gui.SetWindowPos(_ring, w.HWND_TOPMOST, x-r, y-r, 2*r, 2*r, w.SWP_NOACTIVATE | w.SWP_SHOWWINDOW)
                except (gui.error, OSError):
                    pass
            else:
                try:
                    gui.ShowWindow(_ring, w.SW_HIDE)
                except (gui.error, OSError):
                    pass
            remaining = deadline - monotonic()
            try:
                if (remaining <= 0 or not target or not gui.IsWindow(target)
                        or gui.IsIconic(target) or not gui.IsWindowVisible(target)):
                    if last_bounds is not None:
                        gui.ShowWindow(overlay, w.SW_HIDE)
                        gui.ShowWindow(_pill, w.SW_HIDE)
                        last_bounds = pill_bounds = None
                    continue
                left, top, right, bottom = gui.GetWindowRect(target)
                maximized = gui.GetWindowPlacement(target)[1] == w.SW_SHOWMAXIMIZED
            except (gui.error, OSError):
                continue
            left, top, right, bottom = left - MARGIN, top - MARGIN, right + MARGIN, bottom + MARGIN
            if maximized:
                monitor = win32api.MonitorFromWindow(target, w.MONITOR_DEFAULTTONEAREST)
                monitor_left, monitor_top, monitor_right, monitor_bottom = win32api.GetMonitorInfo(monitor)['Monitor']
                left, top = max(left, monitor_left), max(top, monitor_top)
                right, bottom = min(right, monitor_right), min(bottom, monitor_bottom)
            width, height = right - left, bottom - top
            bounds = (left, top, width, height)
            alpha = round((225 + 15*math.sin(monotonic()*5)) * min(1, remaining / FADE_SECONDS))
            try:
                if session.effects:
                    gui.SetLayeredWindowAttributes(_pill, 0, alpha, w.LWA_ALPHA)
                    if pill_bounds != bounds:
                        gui.SetWindowPos(_pill, w.HWND_TOPMOST, left + (width-260)//2, top + 12, 260, 34,
                                         w.SWP_NOACTIVATE | w.SWP_SHOWWINDOW)
                        pill_bounds = bounds
                elif pill_bounds is not None:
                    gui.ShowWindow(_pill, w.SW_HIDE)
                    pill_bounds = None
                if alpha != last_alpha:
                    gui.SetLayeredWindowAttributes(overlay, 0, alpha, w.LWA_ALPHA)
                    last_alpha = alpha
                if bounds != last_bounds:
                    _set_border_region(overlay, width, height)
                    gui.SetWindowPos(overlay, w.HWND_TOPMOST, *bounds, w.SWP_NOACTIVATE | w.SWP_SHOWWINDOW)
                    gui.InvalidateRect(overlay, None, True)
                    last_bounds = bounds
            except (gui.error, OSError):
                pass
    finally:
        if _hotkey_registered:
            try:
                gui.UnregisterHotKey(overlay, HOTKEY_ID)
            except gui.error:
                pass
            _hotkey_registered = False
        session.uninstall(overlay)
        for window in (_ring, _pill, overlay):
            if window:
                try:
                    gui.DestroyWindow(window)
                except gui.error:
                    pass
        try:
            gui.UnregisterClass(WINDOW_CLASS, window_class.hInstance)
        except gui.error:
            pass


def _set_border_region(overlay: int, width: int, height: int) -> None:
    inset = len(COLORS)
    if width <= 2 * inset or height <= 2 * inset:
        gui.SetWindowRgn(overlay, _create_region(0, 0, 0, 0), True)
        return
    border = _create_region(0, 0, width, height)
    inner = _create_region(inset, inset, width - inset, height - inset)
    try:
        gui.CombineRgn(border, border, inner, w.RGN_DIFF)
        gui.SetWindowRgn(overlay, border, True)
        border = None  # SetWindowRgn now owns the region.
    finally:
        gui.DeleteObject(inner)
        if border is not None:
            gui.DeleteObject(border)
