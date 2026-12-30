"""Session, vision, interaction and guarded Windows integration checks."""
import asyncio
import os
import time
import unittest
from unittest.mock import patch, MagicMock

from PIL import Image
import windows_desktop as d
from session_controls import Session
from vision import fingerprints, changed_area


class Upgrade(unittest.TestCase):
    def test_upgrade_preserves_custom_settings(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from setup_local import managed_config, connector_config
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'config.json'
            config = connector_config(Path(__file__).parent, root / 'python.exe')
            old = json.loads(json.dumps(config))
            entry = old['mcpServers']['buffy-desktop']
            entry['args'][2] = '1.1'
            path.write_text(json.dumps(old))
            self.assertTrue(managed_config(path, config))
            entry['env'] = {'CUSTOM': 'value'}
            path.write_text(json.dumps(old))
            self.assertFalse(managed_config(path, config))


class Controls(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.settings = Session()
        self.enterContext(patch.object(d, 'session', self.settings))
        self.enterContext(patch.object(d, 'start_indicator'))
        self.enterContext(patch.object(d, 'highlight'))
        self.enterContext(patch.object(d, '_desktop_lock', asyncio.Lock()))
        self.enterContext(patch.object(d, '_latest_frame', None))
        self.enterContext(patch.object(d, '_recent_attempts', d.deque(maxlen=2)))

    async def test_observe_mode_and_emergency_stop(self):
        self.settings.mode = 'Observe'
        with patch.object(d, 'send') as send:
            for tool, args in [(d.press_key, ('Enter',)), (d.open_app, ('Calculator',)),
                               (d.desktop_step, ('test', d.KeyAction(kind='key', key='Enter'))),
                               (d.smart_action, ('test', 'Search')), (d.move, (10, 20))]:
                with self.assertRaisesRegex(RuntimeError, 'Observe mode'):
                    await tool(*args)
            send.assert_not_called()
        self.settings.hotkey(4)
        with self.assertRaisesRegex(RuntimeError, 'Emergency stop'):
            await d.observe_window()
        self.assertNotIn('Calculator', str(self.settings.history))

    async def test_lock_refuses_global_calls_and_focus_change(self):
        self.settings.locked = 123, (10, 11)
        with (patch.object(d.user32, 'GetForegroundWindow', return_value=123) as active,
              patch.object(d.win32gui, 'IsWindow', return_value=True),
              patch.object(d.win32process, 'GetWindowThreadProcessId', return_value=(10, 11))):
            with self.assertRaisesRegex(RuntimeError, 'global tools'):
                await d.screenshot()
            active.return_value = 124
            with self.assertRaisesRegex(RuntimeError, 'Window lock'):
                await d.press_key('Enter')

    async def test_mask_clips_at_negative_origin_and_blocks_text(self):
        self.settings.zones = ((-110, 20, -80, 50),)
        with (patch.object(d.ImageGrab, 'grab', return_value=Image.new('RGB', (80, 40), 'white')),
              d.grab_screen((-100, 30, -20, 70)) as image):
            self.assertEqual(image.getpixel((19,19)), (0,0,0))
            self.assertEqual(image.getpixel((20,20)), (255,255,255))
        with self.assertRaisesRegex(RuntimeError, 'masks'):
            await d.list_controls()
        self.assertEqual(d.visible_title(1), '[masked]')

    async def test_delta_mapping_and_no_duplicate_image(self):
        bounds = (10, 20, 522, 532)
        image = Image.new('RGB', (512,512), 'white')
        tiles = fingerprints(image)
        d._latest_frame = d.WindowFrame('a', 41, bounds, image.size, time.monotonic()+10, tiles=tiles)
        with (patch.object(d, '_use_perceptual', False), patch.object(d, 'validate_frame'),
              patch.object(d, 'grab_screen', side_effect=lambda b: image.copy())):
            same = await d.observe_changes('a', 0)
            self.assertEqual(len(same), 1)
            image.putpixel((190, 290), (0,0,0))
            self.assertEqual(changed_area(tiles, fingerprints(image), image.size), (96,224,288,416))
            result = await d.observe_changes('a', 0)
            self.assertEqual(d._latest_frame.crop, (106,244,298,436))
            self.assertEqual(result[1].type, 'image')
            with self.assertRaises(RuntimeError):
                await d.observe_changes('a', 0)
        image.close()

    async def test_loop_stops_third_attempt(self):
        d.prevent_loop(12, 77)
        d.prevent_loop(12, 77)
        with self.assertRaisesRegex(RuntimeError, 'Repeated'):
            d.prevent_loop(12, 77)
        d.prevent_loop(13, 77)

    async def test_rejects_password_and_reserved_hotkey(self):
        with patch.object(d, 'IUIA') as automation:
            automation.return_value.iuia.GetFocusedElement.return_value.CurrentIsPassword = True
            with self.assertRaises(PermissionError):
                d.guard_keyboard(d.unicode_events('a'))
        with self.assertRaisesRegex(RuntimeError, 'reserved'):
            d.guard_keyboard(d.shortcut_events('Ctrl+Alt+F10', None, None))

    async def test_click_declined(self):
        with patch.object(d.win32gui, 'MessageBox', return_value=d.win32con.IDNO):
            with self.assertRaisesRegex(RuntimeError, 'declined'):
                d.confirm_named_click('Delete file', None)

    async def test_ambiguity_and_ocr_fallback(self):
        d._latest_frame = d.WindowFrame('a', 41, (1,1,20,20), (19,19), time.monotonic()+10)
        control = MagicMock()
        control.element_info.name = 'Find'
        with (patch.object(d, 'validate_frame'), patch.object(d, 'active_controls') as controls,
              patch.object(d, 'click_visible_text') as click, patch.object(d, 'capture_window', return_value=[])):
            controls.return_value = (41, 'Test', [control, control])
            with self.assertRaisesRegex(ValueError, 'Ambiguous'):
                await d.smart_action('a', 'Find')
            click.assert_not_awaited()
            controls.return_value = (41, 'Test', [])
            await d.smart_action('a', 'Find')
            click.assert_awaited_once_with('Find')

    async def test_focus_lost_before_search_submission(self):
        with patch.object(d, 'IUIA') as automation:
            focus = automation.return_value.iuia.GetFocusedElement.return_value
            focus.GetRuntimeId.return_value = (3, 2)
            token = d._expected_edit.set((3, 1))
            try:
                with self.assertRaisesRegex(RuntimeError, 'lost focus'):
                    d.guard_keyboard(d.shortcut_events('Enter', None, None))
            finally:
                d._expected_edit.reset(token)

    async def test_user_displaced_cursor_blocks_click(self):
        token = d._pointer_anchor.set((100, 200))
        try:
            with (patch.object(d.user32, 'GetCursorPos', return_value=1),
                  patch.object(d.user32, 'SendInput') as inject):
                with self.assertRaisesRegex(RuntimeError, 'user takeover'):
                    d.send([d.mouse_event(2), d.mouse_event(4)])
                inject.assert_not_called()
        finally:
            d._pointer_anchor.reset(token)

    async def test_cache_revalidates_without_rescanning(self):
        control = MagicMock()
        control.element_info.name = 'Find'
        control.element_info.control_type = 'Button'
        control.element_info.element.GetRuntimeId.return_value = (1, 2)
        with (patch.object(d, '_control_references', {}),
              patch.object(d.user32, 'GetForegroundWindow', return_value=41),
              patch.object(d, 'visible_title', return_value='Test'),
              patch.object(d, 'activate_target', return_value='clicked') as activate,
              patch.object(d, 'active_controls') as scan):
            d.control_lines(41, 'Test', [control])
            await d.aim_at_control(control_id=next(iter(d._control_references)))
            scan.assert_not_called()
            d.control_lines(41, 'Test', [control])
            control.element_info.name = 'Moved'
            with self.assertRaisesRegex(ValueError, 'changed'):
                await d.aim_at_control(control_id=next(iter(d._control_references)))
            activate.assert_called_once()

    async def test_discovery_recovers_without_duplicate_click(self):
        d._latest_frame = d.WindowFrame('view', 41, (1,1,20,20), (19,19), time.monotonic()+10)
        control = MagicMock()
        control.element_info.name = 'Find'
        control.element_info.element.CurrentIsPassword = False
        with (patch.object(d, 'validate_frame'),
              patch.object(d, 'active_controls', side_effect=[(41, 'Test', []), (41, 'Test', [control])]),
              patch.object(d, 'activate_target') as activate,
              patch.object(d, 'capture_window', return_value=[])):
            await d.smart_action('view', 'Find')
            activate.assert_called_once()

    async def test_direct_mouse_prefers_latest_window_pixels_and_rejects_replay(self):
        bounds = (-1200, 50, 0, 950)
        crop = (-400, 650, 0, 950)
        d._latest_frame = d.WindowFrame('crop', 41, bounds, (200, 150), time.monotonic()+10, crop)
        with (patch.object(d, 'validate_frame'), patch.object(d, '_desktop_preview', None),
              patch.object(d.user32, 'GetSystemMetrics', side_effect={76:-1200, 77:0, 78:2400, 79:1000}.__getitem__),
              patch.object(d.user32, 'WindowFromPoint', return_value=42),
              patch.object(d.user32, 'GetAncestor', return_value=41),
              patch.object(d.user32, 'MonitorFromPoint', return_value=1),
              patch.object(d, 'glide_cursor') as glide, patch.object(d, 'send') as send):
            await d.move(100, 75)
            await d.click(100, 75)
            self.assertEqual([(c.args[0].x, c.args[0].y) for c in glide.call_args_list], [(-199,801)] * 2)
            with self.assertRaisesRegex(RuntimeError, 'Observe'):
                await d.click(100, 75)
            send.assert_called_once()

    async def test_overlay_must_clear_before_input(self):
        point = d.wt.POINT(200, 150)
        with (patch.object(d.user32, 'WindowFromPoint', return_value=42),
              patch.object(d.user32, 'GetForegroundWindow', return_value=41),
              patch.object(d.user32, 'GetAncestor', side_effect=[99, 99, 41, 99]),
              patch.object(d, 'validate_frame') as validate, patch.object(d.time, 'sleep') as sleep):
            d.wait_until_exposed(41, point, 'view')
            self.assertEqual(sleep.call_count, 2)
            validate.assert_called_once_with('view')
            with self.assertRaisesRegex(RuntimeError, 'covers'):
                d.wait_until_exposed(41, point, timeout=0)

    async def test_long_glides_and_drag_geometry(self):
        start, end = d.wt.POINT(-2000, 350), d.wt.POINT(1800, 350)
        for dragging in (False, True):
            _, path = d.pointer_path(start, end, dragging=dragging)
            self.assertEqual(path[-1], (1800, 350))
            self.assertLessEqual(max(b[0]-a[0] for a,b in zip(path, path[1:])), 46)
            if dragging:
                self.assertTrue(all(y == 350 for x, y in path))

    async def test_mode_speed_and_trajectory(self):
        durations = []
        for mode in ('Turbo', 'Balanced', 'Precision', 'Human'):
            self.settings.mode = mode
            duration, path = d.pointer_path(d.wt.POINT(0, 0), d.wt.POINT(1200, 0))
            self.assertEqual(path[-1], (1200, 0))
            durations.append(duration)
        self.assertEqual(durations, sorted(set(durations)))

@unittest.skipUnless(os.environ.get('BUFFY_INPUT_TEST') == '1', 'opt in to mouse and keyboard test in disposable app')
class LiveSearch(unittest.IsolatedAsyncioTestCase):
    async def test_search_in_disposable_app(self):
        import threading
        import win32api
        import win32gui as gui
        import win32con as w
        ready, done = threading.Event(), threading.Event()
        handles = []
        hits = []

        def fixture():
            instance = win32api.GetModuleHandle(None)
            hwnd = gui.CreateWindow('STATIC', 'Buffy test app', w.WS_OVERLAPPEDWINDOW,
                                    180, 180, 480, 260, 0, 0, instance, None)
            child = w.WS_CHILD | w.WS_VISIBLE
            gui.CreateWindow('STATIC', 'Search', child, 20, 34, 100, 24, hwnd, 100, instance, None)
            edit = gui.CreateWindowEx(w.WS_EX_CLIENTEDGE, 'EDIT', '', child | w.WS_TABSTOP | w.ES_AUTOHSCROLL,
                                      20, 65, 380, 34, hwnd, 101, instance, None)
            try:
                handles.extend((hwnd, edit))
                gui.ShowWindow(hwnd, w.SW_SHOW)
                gui.SetForegroundWindow(hwnd)
                ready.set()
                while not done.is_set() and gui.IsWindow(hwnd):
                    msg = gui.PeekMessage(0, 0, 0, w.PM_REMOVE)
                    if msg[0]:
                        event = msg[1]
                        if event[0] == edit and event[1] in (w.WM_LBUTTONDOWN, w.WM_LBUTTONDBLCLK):
                            hits.append(gui.ClientToScreen(edit, (event[3] & 65535, event[3] >> 16)))
                        if event[0:3] == (edit, w.WM_KEYDOWN, w.VK_RETURN):
                            if gui.GetWindowText(edit) == 'buffy test':
                                gui.SetWindowText(hwnd, 'Verified result')
                        else:
                            gui.TranslateMessage(event)
                            gui.DispatchMessage(event)
                    else:
                        time.sleep(.003)
            finally:
                if gui.IsWindow(hwnd):
                    gui.DestroyWindow(hwnd)

        thread = threading.Thread(target=fixture, daemon=True)
        thread.start()
        try:
            self.assertTrue(ready.wait(3))
            await asyncio.sleep(.25)
            self.assertEqual(gui.GetForegroundWindow(), handles[0])
            for offset, zoom in [(12, False), (365, True), (25, True), (310, False)]:
                await d.observe_window(False)
                frame = d._latest_frame
                self.assertEqual(frame.handle, handles[0])
                expected = gui.ClientToScreen(handles[1], (offset, 14))
                def pixel(view):
                    l, t, r, b = view.crop or view.bounds
                    width, height = view.image_size
                    return (int((expected[0]-l)*width/(r-l)), int((expected[1]-t)*height/(b-t)))
                if zoom:
                    await d.zoom_window(frame.id, *pixel(frame))
                count = len(hits)
                await d.move(*pixel(d._latest_frame))
                await d.click(*pixel(d._latest_frame))
                await asyncio.sleep(.06)
                self.assertEqual(hits[count:], [expected])
            await d.observe_window(True)
            frame = d._latest_frame
            self.assertEqual(frame.handle, handles[0])
            result = await d.smart_action(frame.id, 'Search', 'search', 'buffy test', expected_title='Verified result')
            self.assertIn('title matched', result[0].text)
            self.assertEqual(gui.GetWindowText(handles[0]), 'Verified result')
        finally:
            done.set()
            thread.join(2)
