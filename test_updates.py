"""Checks for the new Buffy Desktop features (browsers, windows, monitors, office, macros, plugins)."""

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import clipboard_state
import office
import plugins
import windows_desktop as desktop


async def fake_grab(bbox=None):
    return Image.new('RGB', (800, 600))


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(desktop, 'start_indicator'))
        self.enterContext(patch.object(desktop, 'highlight'))
        self.enterContext(patch.object(desktop, '_desktop_lock', asyncio.Lock()))
        self.enterContext(patch.object(desktop, 'paused', return_value=False))
        self.enterContext(patch.object(desktop, 'desktop_is_locked', return_value=False))


class BrowserTests(Base):
    async def test_chrome_and_edge_navigate(self):
        for exe, klass, tool, label in (
            ('chrome.exe', 'Chrome_WidgetWin_1', desktop.chrome_navigate, 'Chrome'),
            ('msedge.exe', 'Chrome_WidgetWin_1', desktop.edge_navigate, 'Edge'),
        ):
            with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
                  patch.object(desktop, 'window_executable', return_value=exe),
                  patch.object(desktop.win32gui, 'GetClassName', return_value=klass),
                  patch.object(desktop, 'chrome_address_is_focused', return_value=True),
                  patch.object(desktop, 'press_key', new_callable=AsyncMock) as press,
                  patch.object(desktop, 'type_unicode', new_callable=AsyncMock) as typed):
                result = await tool('example.com')
                self.assertIn('example.com', result)
                self.assertIn(label, result)
                self.assertEqual([call.args for call in press.call_args_list],
                                 [('l', ['ctrl']), ('enter',)])
                typed.assert_awaited_once_with('https://example.com')

    async def test_chrome_rejects_wrong_browser(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop, 'window_executable', return_value='firefox.exe'),
              patch.object(desktop.win32gui, 'GetClassName', return_value='MozillaWindowClass')):
            with self.assertRaisesRegex(RuntimeError, 'Bring the Chrome'):
                await desktop.chrome_navigate('example.com')


class WindowTests(Base):
    async def test_window_management_actions(self):
        with (patch.object(desktop, 'visible_windows', return_value=[(5, 'My App')]),
              patch.object(desktop.win32gui, 'ShowWindow') as show,
              patch.object(desktop.win32gui, 'PostMessage') as post,
              patch.object(desktop.win32gui, 'IsIconic', return_value=False),
              patch.object(desktop.win32gui, 'SetWindowPos') as setpos,
              patch.object(desktop.win32gui, 'GetWindowRect', return_value=(10, 20, 810, 620))):
            self.assertIn('Minimized', await desktop.minimize_window('My App'))
            self.assertIn('Maximized', await desktop.maximize_window('My App'))
            self.assertIn('Restored', await desktop.restore_window('My App'))
            self.assertIn('close request', await desktop.close_window('My App'))
            self.assertIn('800 x 600', await desktop.resize_window('My App', 800, 600))
            self.assertEqual(show.call_count, 3)
            post.assert_called_once()
            setpos.assert_called_once()

    async def test_missing_or_duplicate_window_is_rejected(self):
        with patch.object(desktop, 'visible_windows', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'Found 0 windows'):
                await desktop.minimize_window('Missing')
        with patch.object(desktop, 'visible_windows', return_value=[(5, 'Same'), (6, 'Same')]):
            with self.assertRaisesRegex(ValueError, 'Found 2 windows'):
                await desktop.close_window('Same')


class FindTextTests(Base):
    async def test_find_text_reports_window_and_control(self):
        with (patch.object(desktop, 'visible_windows', return_value=[(5, 'Settings')]),
              patch.object(desktop, '_window_text_controls',
                           return_value=[('Save changes', 'Button', (1, 2, 3, 4))])):
            result = await desktop.find_text('save')
        self.assertIn('Settings', result)
        self.assertIn('Button: Save changes', result)

    async def test_find_text_reports_no_match(self):
        with (patch.object(desktop, 'visible_windows', return_value=[(5, 'Settings')]),
              patch.object(desktop, '_window_text_controls', return_value=[])):
            result = await desktop.find_text('not here')
        self.assertIn('No visible window', result)


class WaitForTextTests(Base):
    async def test_wait_for_text_finds_accessibility_text(self):
        control = types.SimpleNamespace(element_info=types.SimpleNamespace(name='Saved successfully'))
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='Doc'),
              patch.object(desktop, 'active_controls', return_value=(41, 'Doc', [control]))):
            result = await desktop.wait_for_text('saved', timeout_ms=200)
        self.assertIn('Found', result)

    async def test_wait_for_text_times_out(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='Doc'),
              patch.object(desktop, 'active_controls', return_value=(41, 'Doc', [])),
              patch.object(desktop, 'async_grab', new=AsyncMock(side_effect=RuntimeError('skip ocr')))):
            result = await desktop.wait_for_text('missing', timeout_ms=0)
        self.assertIn('Did not find', result)


class MonitorTests(Base):
    async def test_list_monitors(self):
        with (patch.object(desktop.win32api, 'EnumDisplayMonitors',
                           return_value=[(1, 0, (0, 0, 1920, 1080)), (2, 0, (1920, 0, 3840, 1080))]),
              patch.object(desktop.win32api, 'GetMonitorInfo', side_effect=[
                  {'Monitor': (0, 0, 1920, 1080), 'Work': (0, 0, 1920, 1040), 'Flags': 1, 'Device': 'D1'},
                  {'Monitor': (1920, 0, 3840, 1080), 'Work': (1920, 0, 3840, 1080), 'Flags': 0, 'Device': 'D2'}])):
            result = await desktop.list_monitors()
        self.assertIn('Monitor 1 (primary): 1920 x 1080', result)
        self.assertIn('Monitor 2 (secondary): 1920 x 1080', result)

    async def test_screenshot_one_monitor_maps_preview_coordinates(self):
        monitors = [{'bounds': (0, 0, 800, 600), 'work': (0, 0, 800, 600),
                     'primary': True, 'device': 'D1'}]
        layout = {76: 0, 77: 0, 78: 800, 79: 600}
        with (              patch.object(desktop, '_list_monitors', return_value=monitors),
              patch.object(desktop, 'async_grab', new=fake_grab),
              patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='App'),
              patch.object(desktop.user32, 'GetSystemMetrics', side_effect=layout.__getitem__),
              patch.object(desktop.user32, 'MonitorFromPoint', return_value=1)):
            result = await desktop.screenshot(monitor=1)
            self.assertIn('Monitor 1 preview', result[0].text)
            pw, ph, region, expected = desktop._desktop_preview
            self.assertEqual(region, (0, 0, 800, 600))
            point = desktop.screen_point(pw // 2, ph // 2)
            self.assertAlmostEqual(point.x, 400, delta=2)
            self.assertAlmostEqual(point.y, 300, delta=2)

    async def test_screenshot_region_captures_crop(self):
        layout = {76: 0, 77: 0, 78: 1600, 79: 900}
        async def region_grab(bbox=None):
            return Image.new('RGB', (bbox[2] - bbox[0], bbox[3] - bbox[1]))
        with (patch.object(desktop, 'async_grab', new=region_grab),
              patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='App'),
              patch.object(desktop.user32, 'GetSystemMetrics', side_effect=layout.__getitem__),
              patch.object(desktop.user32, 'MonitorFromPoint', return_value=1)):
            result = await desktop.screenshot_region(100, 50, 400, 300)
            self.assertIn('Region preview', result[0].text)
            pw, ph, region, expected = desktop._desktop_preview
            self.assertEqual(region, (100, 50, 400, 300))
            point = desktop.screen_point(pw // 2, ph // 2)
            self.assertAlmostEqual(point.x, 300, delta=2)
            self.assertAlmostEqual(point.y, 200, delta=2)
            with self.assertRaisesRegex(ValueError, 'inside the desktop'):
                await desktop.screenshot_region(1500, 50, 400, 300)


class OfficeTests(unittest.TestCase):
    def test_excel_read_and_write(self):
        store = {'A1': 42.0, 'B2': 'hello'}

        class FakeRange:
            def __init__(self, ref):
                self.ref = ref

            @property
            def Value(self):
                return store.get(self.ref)

            @Value.setter
            def Value(self, value):
                store[self.ref] = value

        class FakeSheet:
            def Range(self, ref):
                return FakeRange(ref)

        workbook = types.SimpleNamespace(ActiveSheet=FakeSheet(), Worksheets={'Data': FakeSheet()})
        app = types.SimpleNamespace(ActiveWorkbook=workbook)
        with patch('win32com.client.GetActiveObject', return_value=app):
            self.assertEqual(office.excel_read_cell('A1'), '42')
            self.assertEqual(office.excel_read_cell('B2'), 'hello')
            office.excel_write_cell('B2', 'changed')
            self.assertEqual(store['B2'], 'changed')
            with self.assertRaisesRegex(ValueError, 'not valid'):
                office.excel_read_cell('1A')

    def test_word_insert_text(self):
        inserted = []
        selection = types.SimpleNamespace(TypeText=inserted.append)
        document = types.SimpleNamespace(Name='Doc1.docx')
        app = types.SimpleNamespace(ActiveDocument=document, Selection=selection)
        with patch('win32com.client.GetActiveObject', return_value=app):
            self.assertEqual(office.word_insert_text('Hello'), 'Doc1.docx')
        self.assertEqual(inserted, ['Hello'])

    def test_missing_app_raises_clear_error(self):
        with patch('win32com.client.GetActiveObject', side_effect=OSError('not running')):
            with self.assertRaisesRegex(RuntimeError, 'Open Excel'):
                office.excel_read_cell('A1')


class ClipboardHistoryTests(unittest.TestCase):
    def test_history_is_bounded_and_newest_first(self):
        state = clipboard_state.ClipboardState(history_limit=3)
        for index in range(4):
            state.store(f'value {index}', 'test')
        history = state.history(10)
        self.assertEqual([text for text, _when, _source in history],
                         ['value 3', 'value 2', 'value 1'])
        self.assertEqual(len(state.history(2)), 2)


class PluginTests(unittest.TestCase):
    def test_plugins_load_tools_and_report_errors(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            plugin_dir = root / 'plugins'
            plugin_dir.mkdir()
            (plugin_dir / 'good.py').write_text(
                'def register(server):\n    @server.tool()\n    async def hello() -> str:\n        return "hi"\n',
                encoding='utf-8')
            (plugin_dir / 'no_register.py').write_text('VALUE = 1\n', encoding='utf-8')
            (plugin_dir / 'bad.py').write_text('raise RuntimeError("boom")\n', encoding='utf-8')

            class FakeServer:
                def __init__(self):
                    self.tools = []

                def tool(self):
                    def decorator(fn):
                        self.tools.append(fn.__name__)
                        return fn
                    return decorator

            server = FakeServer()
            messages = plugins.load_plugins(server, root)
            self.assertEqual(server.tools, ['hello'])
            self.assertTrue(any('good.py: registered' in line for line in messages))
            self.assertTrue(any('bad.py: failed' in line for line in messages))
            self.assertTrue(any('no_register.py: no register(server)' in line for line in messages))

    def test_missing_plugins_folder_is_not_created(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(plugins.load_plugins(object(), root), [])
            self.assertFalse((root / 'plugins').exists())


class WindowMessageTests(unittest.TestCase):
    def test_validate_frame_names_new_window(self):
        frame = desktop.WindowFrame('test', 5, (0, 0, 500, 300), (500, 300), time.monotonic() + 10)
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=9),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='Other App'),
              patch.object(desktop, 'visible_bounds', return_value=(0, 0, 500, 300))):
            with self.assertRaisesRegex(RuntimeError, 'Current window: Other App'):
                desktop.validate_frame(frame)


class LockTests(unittest.TestCase):
    def test_locked_desktop_pauses_and_resumes(self):
        desktop._locked_paused = False
        try:
            with patch.object(desktop, 'paused', return_value=False), \
                    patch.object(desktop, 'desktop_is_locked', return_value=True):
                with self.assertRaisesRegex(RuntimeError, 'locked'):
                    desktop.check_control()
                self.assertTrue(desktop._locked_paused)
            with patch.object(desktop, 'paused', return_value=False), \
                    patch.object(desktop, 'desktop_is_locked', return_value=False):
                desktop.check_control()
                self.assertFalse(desktop._locked_paused)
        finally:
            desktop._locked_paused = False


class MacroReplayTests(Base):
    async def test_relative_coords_retarget_after_window_moves(self):
        from macros import Macro, MacroStep, save_macro
        with TemporaryDirectory() as folder:
            root = Path(folder)
            macro = Macro(name='demo', steps=[
                MacroStep(tool='move', args=[10, 20], relative_coords=(0.5, 0.5),
                          frame_bounds=(0, 0, 100, 100))])
            save_macro(root, macro)
            frame = desktop.WindowFrame('f', 41, (300, 300, 500, 500), (200, 200), time.monotonic() + 10)
            calls = []

            async def fake_move(x, y):
                calls.append((x, y))

            fake_tool = types.SimpleNamespace(fn=fake_move)
            with (patch.object(desktop, 'data_root', return_value=root),
                  patch.object(desktop, '_latest_frame', frame),
                  patch.object(desktop.server._tool_manager, '_tools', {'move': fake_tool}),
                  patch.object(desktop.win32gui, 'MessageBox') as box):
                dry = await desktop.replay_macro('demo', dry_run=True)
                self.assertIn('relative -> (100, 100)', dry)
                self.assertNotIn('drifted', dry)
                box.assert_not_called()
                done = await desktop.replay_macro('demo')
                self.assertIn('Replayed all 1', done)
                box.assert_not_called()
                self.assertEqual(calls, [(100, 100)])

    async def test_recorded_kwargs_click_retargets(self):
        from macros import Macro, MacroStep, save_macro
        with TemporaryDirectory() as folder:
            root = Path(folder)
            macro = Macro(name='kw', steps=[
                MacroStep(tool='click', args=[], kwargs={'x': 10, 'y': 20, 'button': 'left'},
                          relative_coords=(0.25, 0.5), frame_bounds=(100, 100, 300, 300))])
            save_macro(root, macro)
            frame = desktop.WindowFrame('f', 41, (500, 400, 700, 600), (200, 200), time.monotonic() + 10)
            calls = []

            async def fake_click(*args, **kwargs):
                calls.append((args, kwargs))

            fake_tool = types.SimpleNamespace(fn=fake_click)
            with (patch.object(desktop, 'data_root', return_value=root),
                  patch.object(desktop, '_latest_frame', frame),
                  patch.object(desktop.server._tool_manager, '_tools', {'click': fake_tool})):
                done = await desktop.replay_macro('kw')
            self.assertIn('Replayed all 1', done)
            self.assertEqual(calls, [((), {'x': 50, 'y': 100, 'button': 'left'})])

    async def test_absolute_fallback_drift_confirmation(self):
        from macros import Macro, MacroStep, save_macro
        with TemporaryDirectory() as folder:
            root = Path(folder)
            macro = Macro(name='abs', steps=[
                MacroStep(tool='move', args=[10, 20], frame_bounds=(0, 0, 100, 100))])
            save_macro(root, macro)
            frame = desktop.WindowFrame('f', 41, (300, 300, 500, 500), (200, 200), time.monotonic() + 10)
            calls = []

            async def fake_move(x, y):
                calls.append((x, y))

            fake_tool = types.SimpleNamespace(fn=fake_move)
            with (patch.object(desktop, 'data_root', return_value=root),
                  patch.object(desktop, '_latest_frame', frame),
                  patch.object(desktop.server._tool_manager, '_tools', {'move': fake_tool}),
                  patch.object(desktop.win32gui, 'MessageBox', return_value=desktop.win32con.IDNO) as box):
                dry = await desktop.replay_macro('abs', dry_run=True)
                self.assertIn('window moved', dry)
                box.assert_not_called()
                refused = await desktop.replay_macro('abs')
                self.assertIn('cancelled', refused)
                self.assertEqual(calls, [])
                box.assert_called_once()
                with patch.object(desktop.win32gui, 'MessageBox', return_value=desktop.win32con.IDYES):
                    done = await desktop.replay_macro('abs')
                self.assertIn('Replayed all 1', done)
                self.assertEqual(calls, [(10, 20)])
                calls.clear()
                with patch.object(desktop.win32gui, 'MessageBox') as box2:
                    done = await desktop.replay_macro('abs', confirm=False)
                box2.assert_not_called()
                self.assertIn('Replayed all 1', done)
                self.assertEqual(calls, [(10, 20)])


class MacroRecordCoordsTests(unittest.TestCase):
    def test_record_click_with_keyword_args_saves_relative_coords(self):
        from macros import Recorder
        rec = Recorder(name='rec')
        frame = desktop.WindowFrame('f', 41, (100, 100, 300, 300), (200, 200), time.monotonic() + 10)
        desktop._record_macro_step(rec, 'click', (), {'x': 50, 'y': 100, 'button': 'left'},
                                   'Clicked.', frame)
        step = rec.stop().steps[0]
        self.assertAlmostEqual(step.relative_coords[0], 0.25)
        self.assertAlmostEqual(step.relative_coords[1], 0.5)
        self.assertEqual(tuple(step.frame_bounds), (100, 100, 300, 300))


class FollowPointerTests(Base):
    async def test_reports_top_level_window_and_control_under_cursor(self):
        def cursor(pointer):
            point = pointer._obj
            point.x, point.y = 150, 250
            return True

        with (patch.object(desktop.user32, 'GetCursorPos', side_effect=cursor),
              patch.object(desktop.user32, 'WindowFromPoint', return_value=42),
              patch.object(desktop.user32, 'GetAncestor', return_value=41) as ancestor,
              patch.object(desktop, 'visible_title', return_value='Buffy test app'),
              patch.object(desktop.win32gui, 'GetWindowRect', return_value=(100, 200, 500, 400)),
              patch.object(desktop, 'control_at_point',
                           return_value='Button: Run Test  bounds=(120,220)..(200,260)') as at_point):
            result = await desktop.follow_pointer(timeout_ms=1000, stable_for_ms=100)
        self.assertIn('Window: Buffy test app', result)
        self.assertIn('Window bounds: (100, 200)..(500, 400)', result)
        self.assertIn('Local coords: (50, 50)', result)
        self.assertIn('Control under cursor: Button: Run Test', result)
        ancestor.assert_called_with(42, 2)
        at_point.assert_called_once_with(150, 250)

    def test_control_at_point_climbs_to_named_control(self):
        child = types.SimpleNamespace(CurrentName='', CurrentControlType=50000,
                                      CurrentIsPassword=False)
        parent = types.SimpleNamespace(
            CurrentName='Run Test', CurrentControlType=50000, CurrentIsPassword=False,
            CurrentBoundingRectangle=types.SimpleNamespace(left=120, top=220, right=200, bottom=260))
        automation = MagicMock()
        automation.known_control_type_ids = {50000: 'Button', 50032: 'Window'}
        automation.iuia.ElementFromPoint.return_value = child
        automation.iuia.ControlViewWalker.GetParentElement.return_value = parent
        with patch.object(desktop, 'IUIA', return_value=automation):
            label = desktop.control_at_point(150, 250)
        self.assertIn('Button: Run Test', label)
        self.assertIn('bounds=(120,220)..(200,260)', label)


class RecentFilesTests(Base):
    async def test_lists_newest_first(self):
        with TemporaryDirectory() as folder:
            recent = Path(folder) / 'Microsoft' / 'Windows' / 'Recent'
            recent.mkdir(parents=True)
            old = recent / 'old.lnk'
            new = recent / 'new.lnk'
            old.write_bytes(b'')
            new.write_bytes(b'')
            os.utime(old, (1000, 1000))
            os.utime(new, (2000, 2000))
            shell = MagicMock()
            shell.CreateShortcut.return_value.TargetPath = 'C:\\docs\\report.docx'
            with patch.dict(os.environ, {'APPDATA': folder}), patch.object(desktop, 'Dispatch', return_value=shell):
                result = await desktop.recent_files(5)
            lines = result.splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn('report.docx', lines[0])


class ConfigPrivacyTests(Base):
    async def test_config_update_sets_privacy_mode(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            with patch('desktop_state.config_path', return_value=path):
                await desktop.buffy_config_update(privacy_mode=True)
            self.assertIn('"privacy_mode": true', path.read_text(encoding='utf-8'))


class PrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_logs_mode_writes_no_session_or_audit_files(self):
        import sys
        with TemporaryDirectory() as folder:
            env = dict(os.environ)
            env['BUFFY_DATA_DIR'] = folder
            params = StdioServerParameters(command=sys.executable,
                                           args=[str(Path(desktop.__file__)), '--no-logs'], env=env)
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    status = await session.call_tool('desktop_status', {})
                    self.assertIn('Privacy mode: logs off', status.content[0].text)
            self.assertFalse((Path(folder) / 'sessions').exists())
            self.assertFalse((Path(folder) / 'audit').exists())
            self.assertFalse((Path(folder) / 'shutdown.json').exists())


class HoldKeyTests(Base):
    async def test_key_down_and_up_send_single_events(self):
        with patch.object(desktop, 'send') as send:
            self.assertIn('Holding', await desktop.key_down('w'))
            down = send.call_args.args[0][0]
            self.assertEqual((down.payload.key.key, down.payload.key.flags), (ord('W'), 0))
            self.assertIn('Released', await desktop.key_up('w'))
            up = send.call_args.args[0][0]
            self.assertEqual((up.payload.key.key, up.payload.key.flags), (ord('W'), 0x0002))
            self.assertTrue(send.call_args.kwargs.get('releasing'))
            await desktop.key_down('ctrl')
            self.assertEqual(send.call_args.args[0][0].payload.key.key, 0x11)

    async def test_unknown_key_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unsupported key'):
            await desktop.key_down('banana')


class MediaKeyTests(Base):
    async def test_media_keys(self):
        with patch.object(desktop, 'send') as send:
            for name, code in desktop.MEDIA_KEYS.items():
                self.assertIn(name, await desktop.media_key(name))
                events = send.call_args.args[0]
                self.assertEqual([e.payload.key.key for e in events], [code, code])
                self.assertEqual([e.payload.key.flags for e in events], [0x0001, 0x0003])


class BrowserTabTests(Base):
    async def test_tab_shortcuts(self):
        for browser, exe, klass, label in (('firefox', 'firefox.exe', 'MozillaWindowClass', 'Firefox'),
                                           ('chrome', 'chrome.exe', 'Chrome_WidgetWin_1', 'Chrome'),
                                           ('edge', 'msedge.exe', 'Chrome_WidgetWin_1', 'Edge')):
            with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
                  patch.object(desktop, 'window_executable', return_value=exe),
                  patch.object(desktop.win32gui, 'GetClassName', return_value=klass),
                  patch.object(desktop, 'press_key', new_callable=AsyncMock) as press):
                self.assertIn(label, await desktop.switch_tab(browser, 3))
                await desktop.close_tab(browser)
                await desktop.browser_back(browser)
                await desktop.browser_forward(browser)
                await desktop.browser_reload(browser)
                self.assertEqual([call.args[0] for call in press.call_args_list],
                                 ['Ctrl+3', 'Ctrl+W', 'Alt+Left', 'Alt+Right', 'F5'])

    async def test_new_tab_rejects_other_browser(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop, 'window_executable', return_value='firefox.exe'),
              patch.object(desktop.win32gui, 'GetClassName', return_value='MozillaWindowClass')):
            with self.assertRaisesRegex(RuntimeError, 'Bring the Chrome'):
                await desktop.new_tab('chrome', 'example.com')


class FileToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_copy_move_rename_folder(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'a.txt').write_text('hello', encoding='utf-8')
            (root / 'sub').mkdir()
            listing = await desktop.list_files(folder)
            self.assertEqual(listing.splitlines(), ['sub' + os.sep, 'a.txt'])
            await desktop.make_folder(str(root / 'new' / 'deep'))
            self.assertIn('Copied', await desktop.copy_file(str(root / 'a.txt'), str(root / 'new')))
            self.assertTrue((root / 'new' / 'a.txt').exists())
            self.assertIn('Moved', await desktop.move_file(str(root / 'new' / 'a.txt'), str(root / 'moved.txt')))
            self.assertIn('Renamed', await desktop.rename_file(str(root / 'moved.txt'), 'b.txt'))
            self.assertTrue((root / 'b.txt').exists())
            with self.assertRaisesRegex(ValueError, 'already exists'):
                await desktop.copy_file(str(root / 'b.txt'), str(root / 'b.txt'))

    async def test_delete_uses_recycle_bin(self):
        import file_ops
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'old.txt'
            target.write_text('x', encoding='utf-8')
            calls = []

            class FakeShell:
                def SHFileOperationW(self, pointer):
                    calls.append(pointer)
                    return 0

            with patch.object(file_ops.ct, 'windll', create=True) as windll:
                windll.shell32 = FakeShell()
                result = await desktop.delete_file(str(target))
            self.assertIn('Recycle Bin', result)
            self.assertEqual(len(calls), 1)
            struct = calls[0]._obj
            self.assertEqual((struct.wFunc, struct.fFlags & 0x40), (3, 0x40))


class WaitToolTests(Base):
    async def test_sleep_returns(self):
        self.assertEqual(await desktop.sleep(0), 'Waited 0 seconds.')

    async def test_wait_for_window_finds_and_times_out(self):
        with patch.object(desktop, 'visible_windows', return_value=[(5, 'Notepad')]):
            self.assertIn('Window opened', await desktop.wait_for_window('notepad', 100))
        with patch.object(desktop, 'visible_windows', return_value=[(5, 'Other')]):
            self.assertIn('No window titled', await desktop.wait_for_window('Notepad', 0))

    async def test_wait_for_idle_detects_still_screen(self):
        grabs = AsyncMock(return_value=Image.new('RGB', (64, 64), 'black'))
        ticks = iter([0, 0.6, 0.7, 1.2])
        fake_time = types.SimpleNamespace(monotonic=lambda: next(ticks), perf_counter=time.perf_counter)
        with patch.object(desktop, 'async_grab', grabs), patch.object(desktop, 'time', fake_time):
            result = await desktop.wait_for_idle(2000)
        self.assertIn('Screen is still', result)


class OpenExplorerTests(Base):
    async def test_open_in_explorer(self):
        with TemporaryDirectory() as folder, patch.object(desktop.os, 'startfile', create=True) as start:
            result = await desktop.open_in_explorer(folder)
            start.assert_called_once_with(str(Path(folder).resolve()))
        self.assertIn('File Explorer', result)

    async def test_missing_folder_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Folder does not exist'):
            await desktop.open_in_explorer('C:/definitely/missing/buffy-folder')


class InputFixTests(Base):
    async def test_type_text_uses_clipboard_paste_and_restores(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='Doc'),
              patch.object(desktop, 'type_unicode', new_callable=AsyncMock) as typed):
            result = await desktop.type_text('Buffy test 123', expected_window='Doc')
        self.assertIn('Typed 14 characters', result)
        typed.assert_awaited_once_with('Buffy test 123')

    async def test_type_text_accepts_changed_notepad_title_and_reports_mismatch(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='*Untitled - Notepad'),
              patch.object(desktop, 'type_unicode', new_callable=AsyncMock)):
            result = await desktop.type_text('abc', expected_window='Untitled - Notepad')
            self.assertIn('Typed 3', result)
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='Other App')):
            with self.assertRaisesRegex(RuntimeError, "Active window: 'Other App'"):
                await desktop.type_text('abc', expected_window='Untitled - Notepad')

    async def test_type_unicode_falls_back_to_single_characters(self):
        with (patch.object(desktop, '_HAS_WINCLIPBOARD', False),
              patch.object(desktop, 'send') as send):
            await desktop.type_unicode('ab')
        self.assertEqual(send.call_count, 2)
        self.assertEqual(''.join(chr(call.args[0][0].payload.key.scan) for call in send.call_args_list), 'ab')

    async def test_desktop_step_action_schema_is_flat(self):
        tools = {tool.name: tool for tool in await desktop.server.list_tools()}
        action = tools['desktop_step'].inputSchema['properties']['action']
        self.assertNotIn('oneOf', action)
        self.assertEqual(action['type'], 'object')
        step = desktop._as_action(desktop.StepAction.model_validate({'kind': 'move', 'x': 5, 'y': 6}))
        self.assertEqual((step.kind, step.x, step.y), ('move', 5, 6))
        sequence = desktop._as_action(desktop.StepAction.model_validate(
            {'kind': 'key_sequence', 'actions': [{'kind': 'key', 'key': 'Enter'}]}))
        self.assertEqual(sequence.actions[0].key, 'Enter')

    async def test_desktop_step_flat_move_runs(self):
        frame = desktop.WindowFrame('f', 41, (0, 0, 400, 300), (400, 300), time.monotonic() + 10)
        with (patch.object(desktop, '_latest_frame', frame),
              patch.object(desktop, 'validate_frame'),
              patch.object(desktop, 'desktop_point', return_value=(10, 20)),
              patch.object(desktop, 'move', new_callable=AsyncMock, return_value='Moved') as move,
              patch.object(desktop, 'capture_window', return_value=[])):
            result = await desktop.desktop_step('f', desktop.StepAction(kind='move', x=1, y=2))
        self.assertEqual(result[0].text, 'Moved')
        move.assert_awaited_once_with(10, 20)


class MacroFixTests(Base):
    async def test_delete_macro_tool_deletes_file(self):
        from macros import Macro, save_macro
        with TemporaryDirectory() as folder:
            root = Path(folder)
            save_macro(root, Macro(name='demo'))
            with patch.object(desktop, 'data_root', return_value=root):
                result = await desktop.delete_macro('demo')
            self.assertIn('Deleted macro', result)
            self.assertFalse((root / 'macros' / 'demo.json').exists())

    async def test_start_recording_is_not_recorded(self):
        from macros import list_macros
        with TemporaryDirectory() as folder:
            root = Path(folder)
            desktop._recorder = None
            try:
                with (patch.object(desktop, 'data_root', return_value=root),
                      patch.object(desktop, 'send'),
                      patch.object(desktop, 'desktop_point', return_value=(1, 1))):
                    await desktop.start_recording('demo')
                    await desktop.press_key('End')
                    await desktop.stop_recording()
                self.assertEqual(list_macros(root)[0]['steps'], 1)
                saved = (root / 'macros' / 'demo.json').read_text(encoding='utf-8')
                self.assertIn('press_key', saved)
                self.assertNotIn('start_recording', saved)
            finally:
                desktop._recorder = None

    async def test_input_tools_write_audit_log(self):
        from desktop_state import AuditLog
        import desktop_state
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(desktop_state, 'data_root', return_value=root):
                log = AuditLog(path=root / 'audit' / 'audit.jsonl')
                with (patch.object(desktop, '_audit_log', log),
                      patch.object(desktop, 'send'),
                      patch.object(desktop, '_privacy_mode', False)):
                    await desktop.press_key('Enter')
                    shown = await desktop.audit_show()
                    verified = await desktop.audit_verify()
                log.close()
            self.assertIn('input_action', shown)
            self.assertIn('press_key', shown)
            self.assertIn('OK: all 1 entries verified', verified)


class BrowserZenTests(Base):
    async def test_firefox_tools_accept_zen_by_exe_or_title(self):
        for exe, title in (('zen.exe', 'Zen Browser'), ('firefox.exe', 'Zen Browser')):
            with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
                  patch.object(desktop, 'window_executable', return_value=exe),
                  patch.object(desktop.win32gui, 'GetWindowText', return_value=title),
                  patch.object(desktop.win32gui, 'GetClassName', return_value='MozillaWindowClass'),
                  patch.object(desktop, 'press_key', new_callable=AsyncMock) as press):
                result = await desktop.switch_tab('firefox', 2)
                self.assertIn('Zen', result)
                press.assert_awaited_once_with('Ctrl+2')


class PointerReuseTests(Base):
    async def test_click_keeps_desktop_preview_for_next_click(self):
        layout = {76: 0, 77: 0, 78: 800, 79: 600}
        with (patch.object(desktop, '_latest_frame', None),
              patch.object(desktop, '_desktop_preview', (400, 300, (0, 0, 800, 600), (0, 0, 800, 600))),
              patch.object(desktop, '_preview_deadline', time.monotonic() + 60),
              patch.object(desktop.user32, 'GetSystemMetrics', side_effect=layout.__getitem__),
              patch.object(desktop.user32, 'MonitorFromPoint', return_value=1),
              patch.object(desktop.user32, 'WindowFromPoint', return_value=42),
              patch.object(desktop.user32, 'GetAncestor', return_value=41),
              patch.object(desktop, 'glide_cursor'),
              patch.object(desktop, 'send') as send):
            await desktop.click(100, 100)
            await desktop.click(110, 110, button='right')
        self.assertEqual(send.call_count, 2)

    async def test_observe_changes_uses_full_frame_after_zoom(self):
        image = Image.new('RGB', (200, 150), 'white')
        bounds = (10, 20, 210, 170)
        full = desktop.WindowFrame('full', 41, bounds, image.size, time.monotonic() + 10,
                                   tiles=desktop._fingerprint(image))
        zoom = desktop.WindowFrame('zoom', 41, bounds, (50, 50), time.monotonic() + 10,
                                   crop=(10, 20, 110, 120))
        with (patch.object(desktop, '_latest_frame', zoom),
              patch.object(desktop, '_latest_full_frame', full),
              patch.object(desktop, 'validate_frame'),
              patch.object(desktop, 'grab_screen', side_effect=lambda b: image.copy())):
            result = await desktop.observe_changes('full', 0)
        self.assertIn('No visible change', result[0].text)

    async def test_observe_changes_accepts_zoomed_crop(self):
        image = Image.new('RGB', (200, 150), 'white')
        bounds = (10, 20, 210, 170)
        crop = (10, 20, 110, 120)
        with image.crop((0, 0, 100, 100)) as region_image:
            crop_tiles = desktop._fingerprint(region_image)
        zoom = desktop.WindowFrame('zoom', 41, bounds, (50, 50), time.monotonic() + 10,
                                   crop=crop, crop_tiles=crop_tiles)
        grab = lambda b: image.crop((b[0] - bounds[0], b[1] - bounds[1],
                                     b[2] - bounds[0], b[3] - bounds[1]))
        with (patch.object(desktop, '_latest_frame', zoom),
              patch.object(desktop, '_latest_full_frame', None),
              patch.object(desktop, 'validate_frame'),
              patch.object(desktop, 'grab_screen', side_effect=grab)):
            same = await desktop.observe_changes('zoom', 0)
            self.assertIn('No visible change', same[0].text)
            for y in range(40, 80):
                for x in range(40, 80):
                    image.putpixel((x, y), (0, 0, 0))
            result = await desktop.observe_changes('zoom', 0)
            fresh = desktop._latest_frame
        self.assertIn('Changed region only', result[0].text)
        self.assertEqual(fresh.crop, (10, 20, 110, 120))
        point = desktop.frame_pixel(fresh, desktop.PointAction(x=0, y=0))
        self.assertEqual((point.x, point.y), (10, 20))
        self.assertIsNotNone(fresh.crop_tiles)
        image.close()


class IdleFixTests(Base):
    async def test_tiny_caret_change_counts_as_still(self):
        still = Image.new('RGB', (64, 64), 'black')
        caret = still.copy()
        caret.putpixel((30, 30), (255, 255, 255))
        caret.putpixel((30, 31), (255, 255, 255))
        grabs = AsyncMock(side_effect=[still, caret, caret, caret])
        ticks = iter([0, 0.6, 0.7, 1.2])
        fake_time = types.SimpleNamespace(monotonic=lambda: next(ticks, 10), perf_counter=time.perf_counter)
        with patch.object(desktop, 'async_grab', grabs), patch.object(desktop, 'time', fake_time):
            result = await desktop.wait_for_idle(2000)
        self.assertIn('Screen is still', result)


class TextControlTests(Base):
    async def test_carry_and_paste_accept_document_controls(self):
        control = types.SimpleNamespace(
            focused=True, element_info=types.SimpleNamespace(control_type='Document', name='Text editor'))
        frame = desktop.WindowFrame('f', 41, (0, 0, 400, 300), (400, 300), time.monotonic() + 10)
        with (patch.object(desktop, '_latest_frame', frame),
              patch.object(desktop, 'validate_frame'),
              patch.object(desktop, 'active_controls', return_value=(41, 'Untitled - Notepad', [control])),
              patch.object(desktop, 'read_control_text', return_value='Buffy test')):
            carried = await desktop.carry_text('f')
        self.assertIn('Stored 10 characters', carried)
        with (patch.object(desktop, 'active_controls', return_value=(41, 'Untitled - Notepad', [control])),
              patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop, 'send'),
              patch.object(desktop, 'type_unicode', new_callable=AsyncMock) as typed):
            pasted = await desktop.paste_text()
        self.assertIn('Pasted 10 characters', pasted)
        typed.assert_awaited_once_with('Buffy test')

    async def test_visible_change_ignores_tiny_change(self):
        before = Image.new('RGB', (100, 100), 'white')
        after = before.copy()
        after.putpixel((10, 10), (0, 0, 0))
        self.assertFalse(desktop._visible_change(before, after))
        after.paste('black', (10, 10, 60, 60))
        self.assertTrue(desktop._visible_change(before, after))


if __name__ == '__main__':
    unittest.main()
