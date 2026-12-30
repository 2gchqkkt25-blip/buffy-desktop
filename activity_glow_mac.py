"""Click-through macOS border that displays recent Buffy activity.

The border window uses AppKit, which must run on the main thread of its own
process. start_indicator() starts a small helper process that draws the border
and listens for the pause shortcut. The MCP server talks to it over a pipe.
"""

import atexit
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Event, Lock, Thread
from time import monotonic

GLOW_SECONDS = 3.5
FADE_SECONDS = 0.6
MARGIN = 7
COLORS = [(15, 70, 80), (18, 109, 113), (37, 175, 165), (106, 248, 218),
          (106, 248, 218), (37, 175, 165), (18, 109, 113), (15, 70, 80), (15, 70, 80)]

PAUSE_SHORTCUT = 'Ctrl+Alt+F11'
F11_KEYCODE = 103

_lock = Lock()
_write_lock = Lock()
_worker = None
_helper = None
_paused = Event()
_ready = Event()
_hotkey_registered = False


def start_indicator() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _ready.clear()
            _worker = Thread(target=_run_helper, name='Buffy activity border', daemon=True)
            _worker.start()
    _ready.wait(timeout=1)


def paused() -> bool:
    return _paused.is_set()


def hotkey_registered() -> bool:
    return _hotkey_registered


def toggle_pause() -> None:
    if paused():
        _paused.clear()
    else:
        _paused.set()


def highlight(target: int | None) -> None:
    global _hotkey_registered
    if target and not paused():
        start_indicator()
        proc = _helper
        if proc is None or proc.stdin is None or proc.poll() is not None:
            return
        try:
            with _write_lock:
                proc.stdin.write(f'H {int(target)} {monotonic() + GLOW_SECONDS}\n')
                proc.stdin.flush()
        except OSError:
            _hotkey_registered = False


def _run_helper() -> None:
    global _helper, _hotkey_registered
    try:
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve())],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, bufsize=1)
    except OSError:
        _ready.set()
        return
    _helper = proc
    try:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith('ready'):
                _hotkey_registered = line.endswith('hotkey=1')
                _ready.set()
            elif line == 'paused=1':
                _paused.set()
            elif line == 'paused=0':
                _paused.clear()
    except (OSError, ValueError):
        pass
    finally:
        _hotkey_registered = False
        _ready.set()


def _stop_helper() -> None:
    proc = _helper
    if proc is None or proc.poll() is not None:
        return
    try:
        if proc.stdin is not None:
            proc.stdin.write('Q\n')
            proc.stdin.flush()
        proc.wait(timeout=1)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass


atexit.register(_stop_helper)


# ---------------------------------------------------------------- helper process

def _helper_main() -> None:
    import objc
    import Quartz
    from AppKit import (
        NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered,
        NSColor, NSScreenSaverWindowLevel, NSView, NSWindow,
        NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorFullScreenAuxiliary,
        NSWindowCollectionBehaviorIgnoresCycle, NSWindowCollectionBehaviorStationary,
        NSWindowStyleMaskBorderless, NSMakeRect, NSRectFill,
    )

    class BorderView(NSView):
        def isOpaque(self):
            return False

        def isFlipped(self):
            return True

        def drawRect_(self, _rect):
            width = self.bounds().size.width
            height = self.bounds().size.height
            for inset, (red, green, blue) in enumerate(COLORS):
                if width <= 2 * inset + 2 or height <= 2 * inset + 2:
                    break
                NSColor.colorWithCalibratedRed_green_blue_alpha_(
                    red / 255.0, green / 255.0, blue / 255.0, 1.0).set()
                NSRectFill(NSMakeRect(inset, inset, width - 2 * inset, 1))
                NSRectFill(NSMakeRect(inset, height - inset - 1, width - 2 * inset, 1))
                NSRectFill(NSMakeRect(inset, inset + 1, 1, height - 2 * inset - 2))
                NSRectFill(NSMakeRect(width - inset - 1, inset + 1, 1, height - 2 * inset - 2))

    def display_union():
        _, displays, count = Quartz.CGGetActiveDisplayList(32, None, None)
        rects = []
        for display in (displays or [])[:count]:
            rect = Quartz.CGDisplayBounds(display)
            rects.append((rect.origin.x, rect.origin.y,
                          rect.origin.x + rect.size.width, rect.origin.y + rect.size.height))
        if not rects:
            rect = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
            rects.append((rect.origin.x, rect.origin.y,
                          rect.origin.x + rect.size.width, rect.origin.y + rect.size.height))
        return (min(r[0] for r in rects), min(r[1] for r in rects),
                max(r[2] for r in rects), max(r[3] for r in rects))

    def target_bounds(target):
        infos = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, target) or []
        for info in infos:
            if int(info.get('kCGWindowNumber', 0)) != target:
                continue
            if info.get('kCGWindowLayer', 0) != 0:
                return None
            if float(info.get('kCGWindowAlpha', 1.0)) == 0:
                return None
            rect = info.get('kCGWindowBounds')
            if not rect:
                return None
            width, height = float(rect.get('Width', 0)), float(rect.get('Height', 0))
            if width < 2 or height < 2:
                return None
            left = int(rect.get('X', 0)) - MARGIN
            top = int(rect.get('Y', 0)) - MARGIN
            right = int(rect.get('X', 0)) + int(width) + MARGIN
            bottom = int(rect.get('Y', 0)) + int(height) + MARGIN
            screen_left, screen_top, screen_right, screen_bottom = display_union()
            left, top = max(left, int(screen_left)), max(top, int(screen_top))
            right, bottom = min(right, int(screen_right)), min(bottom, int(screen_bottom))
            if right - left < 2 or bottom - top < 2:
                return None
            return left, top, right, bottom
        return None

    def cocoa_frame(left, top, right, bottom):
        primary_height = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size.height
        return NSMakeRect(left, primary_height - (top + (bottom - top)), right - left, bottom - top)

    pause_state = {'paused': False}
    tap = {'ref': None}

    def toggle():
        pause_state['paused'] = not pause_state['paused']
        print(f'paused={int(pause_state["paused"])}', flush=True)

    def handle_tap(proxy, event_type, event, refcon):
        if event_type == Quartz.kCGEventTapDisabledByTimeout:
            if tap['ref'] is not None:
                Quartz.CGEventTapEnable(tap['ref'], True)
            return event
        if event_type == Quartz.kCGEventKeyDown:
            keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
            flags = Quartz.CGEventGetFlags(event)
            repeat = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat)
            required = Quartz.kCGEventFlagMaskControl | Quartz.kCGEventFlagMaskAlternate
            if keycode == F11_KEYCODE and not repeat and (flags & required) == required:
                toggle()
                return None
        return event

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    app.finishLaunching()

    panel = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(0, 0, 10, 10), NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
    panel.setOpaque_(False)
    panel.setBackgroundColor_(NSColor.clearColor())
    panel.setHasShadow_(False)
    panel.setIgnoresMouseEvents_(True)
    panel.setReleasedWhenClosed_(False)
    panel.setLevel_(NSScreenSaverWindowLevel)
    panel.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary |
        NSWindowCollectionBehaviorFullScreenAuxiliary | NSWindowCollectionBehaviorIgnoresCycle)
    panel.setAlphaValue_(0.0)
    view = BorderView.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 10))
    panel.setContentView_(view)

    commands = SimpleQueue()

    def read_stdin():
        try:
            for line in sys.stdin:
                line = line.strip()
                if line:
                    commands.put(line)
        except (OSError, ValueError):
            pass
        commands.put('Q')

    Thread(target=read_stdin, name='Buffy activity input', daemon=True).start()

    try:
        try:
            mask = 1 << Quartz.kCGEventKeyDown
            tap['ref'] = Quartz.CGEventTapCreate(
                Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                Quartz.kCGEventTapOptionListenOnly, mask, handle_tap, None)
            if tap['ref'] is not None:
                source = Quartz.CFMachPortCreateRunLoopSource(None, tap['ref'], 0)
                Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), source,
                                          Quartz.kCFRunLoopDefaultMode)
                Quartz.CGEventTapEnable(tap['ref'], True)
        except Exception:
            tap['ref'] = None
        print(f'ready hotkey={1 if tap["ref"] is not None else 0}', flush=True)

        target = None
        deadline = 0.0
        last_bounds = None
        last_alpha = None
        while True:
            while True:
                try:
                    line = commands.get_nowait()
                except Empty:
                    break
                parts = line.split()
                if parts and parts[0] == 'Q':
                    return
                if parts and parts[0] == 'H' and len(parts) == 3:
                    try:
                        target = int(parts[1])
                        deadline = float(parts[2])
                    except ValueError:
                        pass
            try:
                Quartz.CFRunLoopRunInMode(Quartz.kCFRunLoopDefaultMode, 0.02, False)
            except Exception:
                pass
            if pause_state['paused']:
                deadline = 0.0
            bounds = target_bounds(target) if target and deadline - monotonic() > 0 else None
            if bounds is None:
                if last_bounds is not None:
                    panel.orderOut_(None)
                    last_bounds = None
                    last_alpha = None
                continue
            left, top, right, bottom = bounds
            alpha = round(240 * min(1, (deadline - monotonic()) / FADE_SECONDS))
            if alpha != last_alpha:
                panel.setAlphaValue_(alpha / 240.0)
                last_alpha = alpha
            if bounds != last_bounds:
                panel.setFrame_display_(cocoa_frame(left, top, right, bottom), True)
                panel.orderFrontRegardless()
                view.setNeedsDisplay_(True)
                view.display()
                last_bounds = bounds
    finally:
        if tap['ref'] is not None:
            try:
                Quartz.CGEventTapEnable(tap['ref'], False)
            except Exception:
                pass
        try:
            panel.orderOut_(None)
        except Exception:
            pass


if __name__ == '__main__':
    _helper_main()
