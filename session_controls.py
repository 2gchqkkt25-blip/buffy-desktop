"""Session-local controls. No MCP setters or persistent screen data."""
from collections import deque
from dataclasses import dataclass, field
from time import strftime

import win32api
import win32con as w
import win32gui as gui
import win32process

MODES = {'Balanced': 1.0, 'Turbo': .62, 'Human': 1.65, 'Precision': 1.35, 'Observe': 1.0}
TRAY = w.WM_APP + 7
HOTKEYS = {2: w.VK_F10, 3: w.VK_F9, 4: w.VK_F12}
MAX_ZONES = 32


def live_window(handle) -> bool:
    """IsWindow/IsWindowVisible raise on recycled or invalid handles."""
    try:
        return bool(handle and gui.IsWindow(handle))
    except (gui.error, OSError, TypeError):
        return False


@dataclass
class Session:
    mode: str = 'Balanced'
    locked: tuple | None = None
    zones: tuple = ()
    corner: tuple | None = None
    stopped: bool = False
    menu: bool = False
    dashboard: int | None = None
    label: str = 'Ready'
    state: str = 'ready'
    history: deque = field(default_factory=lambda: deque(maxlen=20))
    shortcuts: set = field(default_factory=set)
    tray: bool = False
    revision: int = 0
    effects: bool = True

    def record(self, action, outcome):
        self.history.append(f'{strftime("%H:%M:%S")}  {action.replace("_", " ")}  /  {outcome}')

    def check(self, handle, *, write=False):
        if self.stopped:
            raise RuntimeError('Emergency stop. Restart the connector locally to resume.')
        if (self.dashboard and live_window(self.dashboard)
                and gui.IsWindowVisible(self.dashboard) and not gui.IsIconic(self.dashboard)):
            raise RuntimeError("Close or minimize the local Buffy dashboard first.")
        if self.menu or self.corner is not None:
            raise RuntimeError('The user is adjusting desktop controls.')
        if write and self.mode == 'Observe':
            raise RuntimeError('Observe mode blocks all desktop input.')
        if self.locked:
            locked_handle, locked_thread = self.locked
            if (handle != locked_handle or not live_window(handle)
                    or win32process.GetWindowThreadProcessId(handle) != locked_thread):
                raise RuntimeError('Window lock is on. Ask the user to refocus the locked window.')

    def mask(self, image, origin):
        x, y = origin
        for left, top, right, bottom in self.zones:
            box = max(0, left-x), max(0, top-y), min(image.width, right-x), min(image.height, bottom-y)
            if box[0] < box[2] and box[1] < box[3]:
                image.paste('black', box)

    def hotkey(self, number):
        self.revision += 1
        if number == 4:
            self.stopped = True
            return
        if self.stopped:
            return
        if number == 2:
            handle = gui.GetForegroundWindow()
            if self.locked:
                self.locked = None
            elif handle and live_window(handle):
                self.locked = handle, win32process.GetWindowThreadProcessId(handle)
        elif number == 3:
            x, y = gui.GetCursorPos()
            if self.corner is None:
                self.corner = x, y
            else:
                a, b = self.corner
                left, top, right, bottom = (
                    min(a, x), min(b, y), max(a, x) + 1, max(b, y) + 1)
                # Keep masks inside the virtual desktop and bound their number.
                vx, vy = win32api.GetSystemMetrics(76), win32api.GetSystemMetrics(77)
                vw, vh = win32api.GetSystemMetrics(78), win32api.GetSystemMetrics(79)
                left, top = max(left, vx), max(top, vy)
                right, bottom = min(right, vx + vw), min(bottom, vy + vh)
                self.corner = None
                if right - left <= 1 or bottom - top <= 1:
                    return
                zone = (left, top, right, bottom)
                if zone not in self.zones and len(self.zones) < MAX_ZONES:
                    self.zones += (zone,)

    def install(self, hwnd):
        for number, key in HOTKEYS.items():
            try:
                gui.RegisterHotKey(hwnd, number, w.MOD_CONTROL | w.MOD_ALT | 0x4000, key)
                self.shortcuts.add(number)
            except gui.error:
                pass
        try:
            icon = gui.LoadIcon(0, w.IDI_APPLICATION)
            gui.Shell_NotifyIcon(gui.NIM_ADD, (hwnd, 1, gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP,
                                              TRAY, icon, 'Buffy Desktop • Click for controls'))
            self.tray = True
        except gui.error:
            pass

    def uninstall(self, hwnd):
        """Release hotkeys/tray using the exact hwnd that registered them."""
        if self.tray:
            try:
                gui.Shell_NotifyIcon(gui.NIM_DELETE, (hwnd, 1))
            except gui.error:
                pass
            self.tray = False
        for number in tuple(self.shortcuts):
            try:
                gui.UnregisterHotKey(hwnd, number)
            except gui.error:
                pass
        self.shortcuts.clear()

    def popup(self, hwnd, pause):
        self.menu = True
        self.revision += 1
        menu = gui.CreatePopupMenu()
        try:
            def item(number, text, flags=0):
                gui.AppendMenu(menu, w.MF_STRING | flags, number, text)
            item(0, 'Buffy Desktop   /   ' + ('Stopped' if self.stopped else self.label), w.MF_GRAYED)
            item(7, 'Open dashboard')
            item(1, 'Resume' if pause.is_set() else 'Pause', w.MF_GRAYED if self.stopped else 0)
            item(2, 'Stop until restart')
            item(3, 'Disable visual effects' if self.effects else 'Enable visual effects')
            gui.AppendMenu(menu, w.MF_SEPARATOR, 0, '')
            for i, mode in enumerate(MODES, 10):
                item(i, mode, (w.MF_CHECKED if self.mode == mode else 0) | (w.MF_GRAYED if self.stopped else 0))
            gui.AppendMenu(menu, w.MF_SEPARATOR, 0, '')
            item(5, 'Unlock window   Ctrl+Alt+F10' if self.locked else 'Lock active window   Ctrl+Alt+F10', 0)
            item(0, 'Mark two corners   Ctrl+Alt+F9', w.MF_GRAYED)
            item(6, f'Clear masks ({len(self.zones)}) / cancel selection')
            gui.AppendMenu(menu, w.MF_SEPARATOR, 0, '')
            for line in list(self.history)[-6:][::-1]:
                item(0, line, w.MF_GRAYED)
            try:
                gui.SetForegroundWindow(hwnd)
            except gui.error:
                pass
            choice = gui.TrackPopupMenu(menu, w.TPM_RETURNCMD | w.TPM_RIGHTBUTTON, *gui.GetCursorPos(), 0, hwnd, None)
            if choice == 7:
                return True
            self.choose(choice, pause)
            return False
        finally:
            gui.DestroyMenu(menu)
            self.menu = False

    def choose(self, choice, pause):
        self.revision += 1
        if self.stopped:
            return
        if choice == 1:
            pause.clear() if pause.is_set() else pause.set()
        elif choice == 2:
            self.stopped = True
        elif choice == 3:
            self.effects = not self.effects
        elif choice == 5:
            self.locked = None
        elif choice == 6:
            self.zones, self.corner = (), None
        elif 10 <= choice < 10 + len(MODES):
            self.mode = list(MODES)[choice-10]


session = Session()
