"""Native session settings, hosted by the existing indicator message loop."""
import win32api
import win32con as w
import win32gui as gui

from session_controls import MODES, session


class Dashboard:
    def __init__(self, pause):
        self.pause = pause
        self.hwnd = None
        self.controls = {}
        self.instance = win32api.GetModuleHandle(None)
        cls = gui.WNDCLASS()
        cls.hInstance = self.instance
        cls.lpszClassName = 'BuffyDesktopSettings'
        cls.lpfnWndProc = self.dispatch
        cls.hbrBackground = w.COLOR_BTNFACE + 1
        cls.hCursor = gui.LoadCursor(0, w.IDC_ARROW)
        gui.RegisterClass(cls)
        self.name = cls.lpszClassName

    def add(self, number, text, x, y, width, height, button=False):
        style = w.WS_VISIBLE | w.WS_CHILD
        if button:
            style |= w.WS_TABSTOP | w.BS_PUSHBUTTON
        item = gui.CreateWindow('BUTTON' if button else 'STATIC', text, style,
                                x, y, width, height, self.hwnd, number, self.instance, None)
        gui.SendMessage(item, w.WM_SETFONT, gui.GetStockObject(17), 1)
        self.controls[number] = item

    def show(self):
        if not self.hwnd:
            self.hwnd = gui.CreateWindow(self.name, 'Buffy Desktop  /  Session controls',
                                         w.WS_CAPTION | w.WS_SYSMENU | w.WS_MINIMIZEBOX,
                                         w.CW_USEDEFAULT, 0, 560, 490, 0, 0, self.instance, None)
            self.add(100, '', 20, 18, 505, 24)
            self.add(1, 'Pause', 20, 48, 150, 34, True)
            self.add(2, 'Stop until restart', 180, 48, 160, 34, True)
            self.add(3, 'Effects', 350, 48, 165, 34, True)
            for i, mode in enumerate(MODES):
                self.add(i+10, mode, 20+i*100, 98, 95, 32, True)
            self.add(101, 'Ctrl+Alt+F10 locks the foreground window. Use Ctrl+Alt+F9 at each mask corner.',
                     20, 148, 505, 23)
            self.add(5, 'Unlock window', 20, 176, 165, 30, True)
            self.add(6, 'Clear masks / cancel selection', 195, 176, 220, 30, True)
            self.add(102, 'Recent calls  /  This session only', 20, 228, 500, 20)
            self.add(103, '', 20, 256, 500, 164)
        self.refresh()
        gui.ShowWindow(self.hwnd, w.SW_RESTORE)
        try:
            gui.SetForegroundWindow(self.hwnd)
        except gui.error:
            # Windows can refuse activation from a background thread; the
            # dashboard is still visible and usable. Never kill the indicator loop.
            pass

    def refresh(self):
        if not self.hwnd:
            return
        status = 'Stopped' if session.stopped else 'Paused' if self.pause.is_set() else 'Ready'
        lock = 'Window locked' if session.locked else 'Unlocked'
        try:
            gui.SetWindowText(self.controls[100], f'{status}     /     {session.mode}     /     {lock}     /     {len(session.zones)} masks')
            gui.SetWindowText(self.controls[1], 'Resume' if self.pause.is_set() else 'Pause')
            gui.SetWindowText(self.controls[3], 'Disable effects' if session.effects else 'Enable effects')
            gui.SetWindowText(self.controls[103], '\r\n'.join(list(session.history)[-9:][::-1]))
            gui.EnableWindow(self.controls[1], not session.stopped)
            gui.EnableWindow(self.controls[5], bool(session.locked))
            for i, mode in enumerate(MODES):
                gui.EnableWindow(self.controls[i+10], mode != session.mode and not session.stopped)
        except gui.error:
            pass

    def dispatch(self, hwnd, message, wp, lp):
        if message == w.WM_CLOSE:
            gui.ShowWindow(hwnd, w.SW_HIDE)
            return 0
        if message == w.WM_COMMAND:
            try:
                session.choose(wp & 0xffff, self.pause)
                self.refresh()
            except Exception:
                # A local UI failure must not take down hotkeys and the tray icon.
                pass
            return 0
        return gui.DefWindowProc(hwnd, message, wp, lp)
