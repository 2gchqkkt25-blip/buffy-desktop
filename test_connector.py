"""Repeatable connector checks. Input is simulated; the live smoke test only observes."""

import asyncio
import base64
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image, ImageDraw, ImageFont

import activity_glow as glow
import screen_text
from serve_http import RequireBearer
from setup_local import connector_config
import windows_desktop as desktop


def key_codes(events):
    return [(event.payload.key.key, event.payload.key.flags) for event in events]


class SetupTests(unittest.TestCase):
    def test_connector_config_uses_checkout_paths_including_spaces(self):
        with TemporaryDirectory(prefix='Buffy Desktop ') as folder:
            checkout = Path(folder)
            (checkout / 'VERSION').write_text('1.1\n', encoding='ascii')
            python = checkout / '.venv' / 'Scripts' / 'python.exe'
            config = connector_config(checkout, python)['mcpServers']['buffy-desktop']
            self.assertEqual(config['command'], python.resolve().as_posix())
            self.assertEqual(config['args'], [(checkout / 'windows_desktop.py').resolve().as_posix(), '--release', '1.1'])


class KeyboardTests(unittest.TestCase):
    def test_enter_and_return(self):
        for key in ('Enter', 'Return'):
            self.assertEqual(key_codes(desktop.shortcut_events(key, None, None)), [(13, 0), (13, 2)])

    def test_common_chord_formats(self):
        expected = [(17, 0), (76, 0), (76, 2), (17, 2)]
        for args in [('Ctrl+L', None, None), ('l', ['Control'], None), (None, None, ['Control_L', 'l'])]:
            self.assertEqual(key_codes(desktop.shortcut_events(*args)), expected)

    def test_windows_and_numpad_keys_use_extended_flag(self):
        self.assertEqual(key_codes(desktop.shortcut_events('Windows', None, None)), [(91, 1), (91, 3)])
        self.assertEqual(key_codes(desktop.shortcut_events('KP_Enter', None, None)), [(13, 1), (13, 3)])

    def test_invalid_shortcuts_fail_before_input(self):
        for args in [(None, None, None), ('a', ['invalid'], None), ('X+Y', None, None)]:
            with self.assertRaises(ValueError):
                desktop.shortcut_events(*args)

    def test_unicode_surrogate_pairs_are_preserved(self):
        events = desktop.unicode_events('A🙂')
        self.assertEqual([event.payload.key.scan for event in events[::2]], [65, 0xd83d, 0xde42])


class ImageTests(unittest.TestCase):
    def test_noisy_desktop_stays_under_payload_limit(self):
        width, height = 2048, 1080
        with Image.frombytes('RGB', (width, height), os.urandom(width * height * 3)) as image:
            preview, size = desktop.compact_preview(image)
        payload = base64.b64decode(preview.data, validate=True)
        self.assertLessEqual(len(payload), desktop.MAX_IMAGE_BYTES)
        self.assertLessEqual(len(preview.data), 24576)
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.size, size)
            self.assertEqual(image.format, 'JPEG')

    def test_scaled_points_with_negative_monitor_origins(self):
        layout = (-1920, 0, 3840, 1080)
        metrics = dict(zip((76, 77, 78, 79), layout))
        with (patch.object(desktop, '_desktop_preview', (640, 180, layout)),
              patch.object(desktop.user32, 'GetSystemMetrics', side_effect=metrics.__getitem__),
              patch.object(desktop.user32, 'MonitorFromPoint', return_value=1),
              patch.object(desktop.user32, 'WindowFromPoint', return_value=5),
              patch.object(desktop.user32, 'GetAncestor', return_value=5)):
            cursor = desktop.screen_point(320, 90)
            self.assertEqual((cursor.x, cursor.y), (3, 543))
            frame = desktop.WindowFrame('test', 5, (-1400, 100, -400, 700), (500, 300), time.monotonic() + 10)
            point = desktop.desktop_point(frame, desktop.PointAction(x=250, y=150))
            token = desktop._active_step.set(frame)
            try:
                target = desktop.screen_point(*point)
                self.assertEqual((target.x, target.y), (-899, 401))
            finally:
                desktop._active_step.reset(token)

    def test_rejects_moved_or_obscured_window(self):
        frame = desktop.WindowFrame('test', 5, (100, 100, 700, 400), (600, 300), time.monotonic() + 10)
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=5),
              patch.object(desktop, 'visible_bounds', return_value=(105, 100, 705, 400))):
            with self.assertRaisesRegex(RuntimeError, 'window changed'):
                desktop.validate_frame(frame)
        with (patch.object(desktop.user32, 'WindowFromPoint', return_value=6),
              patch.object(desktop.user32, 'GetAncestor', return_value=6)):
            with self.assertRaisesRegex(RuntimeError, 'covers'):
                desktop.desktop_point(frame, desktop.PointAction(x=250, y=150))


class PointerTests(unittest.TestCase):
    def test_arc_eases_in_and_out_and_lands_exactly(self):
        start, end = desktop.wt.POINT(0, 0), desktop.wt.POINT(1200, 0)
        duration, path = desktop.pointer_path(start, end)
        self.assertLess(duration, 0.20)
        self.assertEqual(path[-1], (1200, 0))
        self.assertGreater(max(y for _, y in path), 0)
        distances = [x2 - x1 for (x1, _), (x2, _) in zip([(0, 0), *path], path)]
        self.assertGreater(max(distances), distances[0] * 3)
        self.assertGreater(max(distances), distances[-1] * 3)
        self.assertGreater(desktop.pointer_path(start, end, target_width=12)[0], duration)

    def test_cursor_override_stops_scheduled_movement(self):
        def get_position(point):
            point._obj.x = positions.pop(0)
            point._obj.y = 100
            return 1

        positions = [100, 260, 270]
        with (patch.object(desktop, 'highlight'),
              patch.object(desktop.user32, 'GetCursorPos', side_effect=get_position),
              patch.object(desktop.user32, 'MonitorFromPoint', return_value=1),
              patch.object(desktop.user32, 'SetCursorPos', return_value=1) as move):
            with self.assertRaisesRegex(RuntimeError, 'pointer moved away'):
                desktop.glide_cursor(desktop.wt.POINT(150, 200))
            move.assert_not_called()

    def test_cursor_position_delayed_by_windows_does_not_cancel(self):
        commands = [(20, 20)]
        target = (1200, 20)

        def get_position(point):
            point._obj.x, point._obj.y = commands[-2] if len(commands) > 1 and commands[-1] != target else commands[-1]
            return 1

        def set_position(x, y):
            commands.append((x, y))
            return 1

        with (patch.object(desktop, 'highlight'),
              patch.object(desktop.user32, 'GetCursorPos', side_effect=get_position),
              patch.object(desktop.user32, 'MonitorFromPoint', return_value=1),
              patch.object(desktop.user32, 'SetCursorPos', side_effect=set_position)):
            desktop.glide_cursor(desktop.wt.POINT(*target))
        self.assertEqual(commands[-1], target)


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(desktop, 'start_indicator'))
        self.enterContext(patch.object(desktop, 'highlight'))
        self.enterContext(patch.object(desktop, '_desktop_lock', asyncio.Lock()))

    async def test_zoom_maps_edge_pixels_and_rejects_replay(self):
        bounds = (-1200, 50, 0, 950)
        frame = desktop.WindowFrame('first', 41, bounds, (600, 450), time.monotonic() + 10)
        with (patch.object(desktop, '_latest_frame', frame),
              patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', return_value='Test'),
              patch.object(desktop, 'visible_bounds', return_value=bounds),
              patch.object(desktop.ImageGrab, 'grab', return_value=Image.new('RGB', (400, 300))) as grab,
              patch.object(desktop.user32, 'WindowFromPoint', return_value=42),
              patch.object(desktop.user32, 'GetAncestor', return_value=41),
              patch.object(desktop.user32, 'GetSystemMetrics', side_effect=lambda i: -1200 if i == 76 else 0)):
            with self.assertRaises(ValueError):
                await desktop.zoom_window('first', 600, 449)
            await desktop.zoom_window('first', 599, 449)
            grab.assert_called_once_with(bbox=(-400, 650, 0, 950), all_screens=True)
            zoom = desktop._latest_frame
            self.assertEqual(desktop.desktop_point(zoom, desktop.PointAction(x=399, y=299)), (1199, 949))
            with self.assertRaisesRegex(RuntimeError, 'Stale'):
                await desktop.zoom_window('first', 0, 0)
            with patch.object(desktop, 'visible_bounds', return_value=(0, 0, 500, 300)):
                with self.assertRaisesRegex(RuntimeError, 'window changed'):
                    await desktop.zoom_window(zoom.id, 0, 0)

    async def test_title_wait_stops_on_match_timeout_and_pause(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.win32gui, 'GetWindowText', side_effect=['Loading', 'Inbox - Mail', 'Loading']),
              patch.object(asyncio, 'sleep', new_callable=AsyncMock) as sleep):
            self.assertIn('matched', await desktop.wait_for_title('INBOX', 1000))
            self.assertIn('timed out', await desktop.wait_for_title('Inbox', 0))
            sleep.assert_awaited_once()
            with patch.object(desktop, 'paused', return_value=True):
                with self.assertRaisesRegex(RuntimeError, 'paused'):
                    await desktop.wait_for_title('Inbox', 1000)

    async def test_title_timeout_never_repeats_input(self):
        frame = desktop.WindowFrame('first', 41, (0, 0, 500, 300), (500, 300), time.monotonic() + 10)
        with (patch.object(desktop, '_latest_frame', frame),
              patch.object(desktop, 'validate_frame'),
              patch.object(desktop.user32, 'GetForegroundWindow', return_value=0),
              patch.object(desktop, 'press_key', return_value='Pressed Enter') as press,
              patch.object(desktop, 'capture_window', return_value=[]) as capture):
            result = await desktop.desktop_step('first', desktop.KeyAction(kind='key', key='Enter'),
                                                wait_ms=0, wait_for_title_contains='Inbox', include_controls=True)
            self.assertIn('timed out', result[0].text)
            press.assert_awaited_once()
            capture.assert_called_once_with(include_controls=True)

    async def test_firefox_submits_in_existing_tab_and_new_tab(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop, 'window_executable', return_value='firefox.exe'),
              patch.object(desktop.win32gui, 'GetClassName', return_value='MozillaWindowClass'),
              patch.object(desktop, 'firefox_address_is_focused', return_value=True),
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press,
              patch.object(desktop, 'type_unicode', new_callable=AsyncMock) as typed):
            for new_tab in (False, True):
                press.reset_mock()
                typed.reset_mock()
                result = await desktop.firefox_navigate('gmail.com', new_tab=new_tab)
                self.assertIn('gmail.com', result)
                expected = [('t', ['ctrl'])] if new_tab else []
                self.assertEqual([call.args for call in press.call_args_list], expected + [('l', ['ctrl']), ('enter',)])
                typed.assert_awaited_once_with('https://gmail.com')

    async def test_firefox_never_presses_enter_after_focus_is_lost(self):
        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop, 'window_executable', return_value='firefox.exe'),
              patch.object(desktop.win32gui, 'GetClassName', return_value='MozillaWindowClass'),
              patch.object(desktop, 'firefox_address_is_focused', side_effect=[True, False]),
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press,
              patch.object(desktop, 'type_unicode', new_callable=AsyncMock)):
            with self.assertRaisesRegex(RuntimeError, 'address bar lost focus'):
                await desktop.firefox_navigate('gmail.com')
            press.assert_awaited_once_with('l', ['ctrl'])

    async def test_start_search_does_not_type_if_focus_changes(self):
        with (patch.object(desktop, 'foreground_launcher', side_effect=[None, 'start', 'start', 'search', None]),
              patch.object(desktop, 'send') as send):
            with self.assertRaisesRegex(RuntimeError, 'lost focus'):
                await desktop.open_app('Firefox Developer Edition')
            self.assertEqual(send.call_count, 2)
            self.assertEqual(key_codes(send.call_args_list[0].args[0]), [(91, 1), (91, 3)])

    async def test_pause_blocks_input_and_image_capture(self):
        try:
            glow._window_proc(0, glow.w.WM_HOTKEY, glow.HOTKEY_ID, 0)
            self.assertTrue(glow.paused())
            with self.assertRaisesRegex(RuntimeError, 'paused'):
                await desktop.press_key('Enter')
            with self.assertRaisesRegex(RuntimeError, 'paused'):
                await desktop.screenshot()
        finally:
            if glow.paused():
                glow._window_proc(0, glow.w.WM_HOTKEY, glow.HOTKEY_ID, 0)

    async def test_desktop_step_rotates_frame_and_rejects_replay(self):
        bounds = (100, 100, 500, 300)
        frame = desktop.WindowFrame('initial', 41, bounds, (400, 200), time.monotonic() + 10)
        with (patch.object(desktop, '_latest_frame', frame),
              patch.object(desktop, 'validate_frame'),
              patch.object(desktop, 'desktop_point', return_value=(140, 150)),
              patch.object(desktop, 'click', new_callable=AsyncMock, return_value='Clicked') as click,
              patch.object(desktop, 'capture_window', return_value=[desktop.TextContent(type='text', text='fresh')])):
            action = desktop.ClickAction(kind='click', x=40, y=50)
            results = await desktop.desktop_step('initial', action)
            self.assertEqual([block.text for block in results], ['Clicked', 'fresh'])
            with self.assertRaisesRegex(RuntimeError, 'already been used'):
                await desktop.desktop_step('initial', action)
            click.assert_awaited_once_with(140, 150, button='left', double=False)

    async def test_key_sequence_stops_when_window_changes(self):
        frame = desktop.WindowFrame('test', 41, (0, 0, 500, 300), (500, 300), time.monotonic() + 10)
        action = desktop.KeySequenceAction.model_validate({'kind': 'key_sequence', 'actions': [
            {'kind': 'key', 'key': 'Ctrl+L'}, {'kind': 'type', 'text': 'example.com'}, {'kind': 'key', 'key': 'Return'},
        ]})
        with (patch.object(desktop, 'validate_frame', side_effect=[None, RuntimeError('window changed')]),
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press,
              patch.object(desktop, 'type_text', new_callable=AsyncMock) as type_text):
            result = await desktop.run_key_sequence(action, frame)
            self.assertIn('stopped after 1 of 3', result)
            press.assert_awaited_once_with('Ctrl+L', None)
            type_text.assert_not_awaited()

    async def test_key_sequence_validates_all_actions_before_input(self):
        frame = desktop.WindowFrame('test', 41, (0, 0, 500, 300), (500, 300), time.monotonic() + 10)
        action = desktop.KeySequenceAction.model_validate({'kind': 'key_sequence', 'actions': [
            {'kind': 'key', 'key': 'Return'}, {'kind': 'key', 'key': 'BadKey'},
        ]})
        with patch.object(desktop, 'press_key', new_callable=AsyncMock) as press:
            with self.assertRaisesRegex(ValueError, 'Unsupported key'):
                await desktop.run_key_sequence(action, frame)
            press.assert_not_awaited()

    async def test_ocr_recognizes_drawn_windows_text(self):
        if screen_text.OcrEngine.try_create_from_user_profile_languages() is None:
            self.skipTest('Windows OCR has no installed language for the current profile')
        with Image.new('RGB', (650, 130), 'white') as image:
            font = ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts' / 'segoeui.ttf'), 46)
            ImageDraw.Draw(image).text((25, 15), 'Buffy Desktop Test', fill='black', font=font)
            self.assertIn('Buffy Desktop Test', await screen_text.read(image))
            lines, _ = await screen_text.recognize(image)
            self.assertEqual(len(screen_text.find_phrase(lines, 'desktop test')), 1)
            self.assertEqual(screen_text.find_phrase(lines, 'different label'), [])

    async def test_click_visible_text_uses_local_coordinates_and_rejects_duplicates(self):
        label = [screen_text.Word('Open', (40, 50, 70, 65)), screen_text.Word('File', (75, 50, 100, 65))]
        bounds = (100, 200, 500, 400)

        def capture(**kwargs):
            left, top, right, bottom = kwargs['bbox']
            return Image.new('RGB', (right - left, bottom - top), 'white')

        with (patch.object(desktop.user32, 'GetForegroundWindow', return_value=41),
              patch.object(desktop.user32, 'WindowFromPoint', return_value=42),
              patch.object(desktop.user32, 'GetAncestor', return_value=41),
              patch.object(desktop, 'visible_bounds', return_value=bounds),
              patch.object(desktop.ImageGrab, 'grab', side_effect=capture),
              patch.object(desktop, 'glide_cursor') as glide,
              patch.object(desktop, 'send') as send,
              patch.object(screen_text, 'recognize', new_callable=AsyncMock) as ocr):
            ocr.return_value = ([label], (400, 200))
            self.assertIn('Clicked', await desktop.click_visible_text('Open File'))
            self.assertEqual((glide.call_args.args[0].x, glide.call_args.args[0].y), (170, 257))
            send.assert_called_once()
            ocr.return_value = ([label, label], (400, 200))
            with self.assertRaisesRegex(ValueError, '2 instances'):
                await desktop.click_visible_text('Open File')
            send.assert_called_once()


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_versioned_stdio_discovers_current_tools(self):
        config = connector_config(Path(__file__).resolve().parent, Path(sys.executable))['mcpServers']['buffy-desktop']
        async with stdio_client(StdioServerParameters(**config)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertTrue({'desktop_status', 'smart_action', 'observe_changes', 'zoom_window', 'observe_window', 'desktop_step', 'press_key',
                                 'window_status', 'ui_tree', 'read_screen', 'click_visible_text', 'firefox_navigate',
                                 'chrome_navigate', 'edge_navigate', 'minimize_window', 'maximize_window',
                                 'restore_window', 'close_window', 'resize_window', 'find_text', 'wait_for_text',
                                 'list_monitors', 'screenshot_region', 'recent_files', 'clipboard_history',
                                 'excel_read_cell', 'excel_write_cell', 'word_insert_text',
                                 'key_down', 'key_up', 'media_key', 'new_tab', 'switch_tab',
                                 'close_tab', 'browser_back', 'browser_forward', 'browser_reload',
                                 'list_files', 'copy_file', 'move_file', 'rename_file', 'delete_file',
                                 'make_folder', 'open_in_explorer', 'sleep', 'wait_for_window',
                                 'wait_for_idle',
                                 'listen', 'speak', 'draw'} <= tools.keys())
                self.assertIn('key_sequence', json.dumps(tools['desktop_step'].inputSchema))
                self.assertIn('wait_ms', tools['desktop_step'].inputSchema['properties'])
                status = await session.call_tool('desktop_status', {})
                self.assertIn(f'Buffy Desktop {desktop.RELEASE}', status.content[0].text)

    @unittest.skipUnless(os.environ.get('BUFFY_LIVE_TEST') == '1', 'requires an unlocked interactive Windows desktop')
    async def test_live_desktop_title_and_compact_capture(self):
        config = connector_config(Path(__file__).resolve().parent, Path(sys.executable))['mcpServers']['buffy-desktop']
        async with stdio_client(StdioServerParameters(**config)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                title = await session.call_tool('window_status', {'include_text': False})
                self.assertFalse(title.isError)
                self.assertTrue(title.content[0].text.startswith('Active window:'))
                screenshot = await session.call_tool('screenshot', {})
                self.assertFalse(screenshot.isError)
                image = next(item for item in screenshot.content if item.type == 'image')
                self.assertLessEqual(len(base64.b64decode(image.data)), desktop.MAX_IMAGE_BYTES)
                view = await session.call_tool('observe_window', {'include_controls': False})
                self.assertFalse(view.isError)
                frame_id = view.content[0].text.split()[2]
                zoom = await session.call_tool('zoom_window', {'frame_id': frame_id, 'x': 0, 'y': 0})
                self.assertFalse(zoom.isError)
                self.assertIn('Zoomed view', zoom.content[0].text)
                self.assertLessEqual(len(zoom.content[1].data), 24576)

    async def test_http_bearer_gate_blocks_missing_and_wrong_credentials(self):
        from starlette.responses import PlainTextResponse

        async def fixture(scope, receive, send):
            await PlainTextResponse('reached')(scope, receive, send)

        app = RequireBearer(fixture, 'a' * 32)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            self.assertEqual((await client.post('/mcp')).status_code, 401)
            self.assertEqual((await client.post('/mcp', headers={'Authorization': 'Bearer wrong'})).status_code, 401)
            self.assertEqual((await client.post('/mcp', headers={'Authorization': 'Bearer ' + 'a' * 32})).text, 'reached')

