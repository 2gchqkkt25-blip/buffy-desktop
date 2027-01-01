"""Repeatable macOS connector checks. Input is simulated; the live smoke test only observes."""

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
from unittest.mock import AsyncMock, Mock, patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image, ImageDraw, ImageFont
import Quartz

import activity_glow_mac as glow
from serve_http import RequireBearer
import setup_local
from setup_local import connector_config
import screen_text_mac as screen_text
import macos_control as control
import macos_desktop as desktop

CMD = Quartz.kCGEventFlagMaskCommand
CTRL = Quartz.kCGEventFlagMaskControl


def key_codes(events):
    return [(event.code, event.flags, event.down) for event in events]


class SetupTests(unittest.TestCase):
    def test_connector_config_uses_checkout_paths_including_spaces(self):
        with TemporaryDirectory(prefix='Buffy Desktop ') as folder:
            checkout = Path(folder)
            (checkout / 'VERSION').write_text('1.1\n', encoding='ascii')
            python = checkout / '.venv' / 'bin' / 'python3'
            config = connector_config(checkout, python)['mcpServers']['buffy-desktop']
            self.assertEqual(config['command'], python.as_posix())
            self.assertEqual(config['args'], [(checkout / 'macos_desktop.py').resolve().as_posix(), '--release', '1.1'])

    def test_bundled_runtime_is_detected_and_used(self):
        with TemporaryDirectory(prefix='Buffy Desktop ') as folder:
            checkout = Path(folder)
            self.assertIsNone(setup_local.bundled_python(checkout))
            python = checkout / 'runtime' / 'python' / 'bin' / 'python3'
            python.parent.mkdir(parents=True)
            python.write_text('', encoding='ascii')
            self.assertEqual(setup_local.bundled_python(checkout), python)
            (checkout / 'VERSION').write_text('1.3\n', encoding='ascii')
            config = connector_config(checkout, python)['mcpServers']['buffy-desktop']
            self.assertEqual(config['command'], python.as_posix())
            self.assertNotIn('.venv', config['command'])
            self.assertEqual(config['args'], [(checkout / 'macos_desktop.py').resolve().as_posix(), '--release', '1.3'])
            launcher = checkout / setup_local.LAUNCHER_SCRIPT
            launcher.write_text('#!/bin/bash\n', encoding='ascii')
            config = connector_config(checkout, python)['mcpServers']['buffy-desktop']
            self.assertEqual(config['command'], '/bin/bash')
            self.assertEqual(config['args'], [launcher.as_posix(), '--release', '1.3'])

    def test_launcher_clears_quarantine_before_bundled_python(self):
        script = (Path(__file__).resolve().parent / setup_local.LAUNCHER_SCRIPT).read_text(encoding='utf-8')
        clear = script.index('/usr/bin/xattr -dr com.apple.quarantine')
        run = script.index('exec ')
        self.assertLess(clear, run, 'Clear the quarantine before the bundled Python starts.')
        self.assertIn('runtime/python/bin/python3', script)
        self.assertIn('macos_desktop.py', script)

    def test_install_command_clears_quarantine_before_bundled_python(self):
        script = (Path(__file__).resolve().parent / 'Install.command').read_text(encoding='utf-8')
        clear = script.index('/usr/bin/xattr -dr com.apple.quarantine')
        run = script.index('"$PY" -c')
        self.assertLess(clear, run, 'Clear the macOS quarantine before starting the bundled Python.')
        self.assertIn('"$PWD"', script)

    def test_clear_quarantine_runs_xattr_on_macos(self):
        with patch.object(setup_local.sys, 'platform', 'darwin'), \
             patch.object(setup_local.subprocess, 'run') as run:
            setup_local.clear_quarantine(Path('/tmp/buffy'))
        args = run.call_args[0][0]
        self.assertEqual(args, ['/usr/bin/xattr', '-dr', 'com.apple.quarantine', '/tmp/buffy'])

    def test_clear_quarantine_does_nothing_elsewhere(self):
        with patch.object(setup_local.sys, 'platform', 'win32'), \
             patch.object(setup_local.subprocess, 'run') as run:
            setup_local.clear_quarantine(Path('C:/buffy'))
        run.assert_not_called()


class KeyboardTests(unittest.TestCase):
    def test_enter_and_return(self):
        for key in ('Enter', 'Return'):
            self.assertEqual(key_codes(desktop.shortcut_events(key, None, None)),
                             [(36, 0, True), (36, 0, False)])

    def test_common_chord_formats(self):
        expected = [(55, CMD, True), (37, CMD, True), (37, CMD, False), (55, 0, False)]
        for args in [('Cmd+L', None, None), ('l', ['Command'], None), (None, None, ['Command_L', 'l'])]:
            self.assertEqual(key_codes(desktop.shortcut_events(*args)), expected)

    def test_control_and_option_chords(self):
        events = desktop.shortcut_events('Ctrl+Alt+F11', None, None)
        self.assertEqual([(e.code, e.down) for e in events], [(59, True), (58, True), (103, True), (103, False), (58, False), (59, False)])
        self.assertEqual(events[-1].flags, 0)

    def test_invalid_shortcuts_fail_before_input(self):
        for args in [(None, None, None), ('a', ['invalid'], None), ('X+Y', None, None)]:
            with self.assertRaises(ValueError):
                desktop.shortcut_events(*args)

    def test_unicode_surrogate_pairs_are_preserved(self):
        self.assertEqual(desktop.unicode_units('A🙂'), [65, 0xd83d, 0xde42])

    def test_unicode_chunks_give_utf16_lengths(self):
        self.assertEqual(desktop.unicode_chunks('A🙂B'), [('A🙂B', 4)])
        chunks = desktop.unicode_chunks('x' * 19 + '🙂' + 'y', limit=20)
        self.assertEqual(chunks, [('x' * 19, 19), ('🙂y', 3)])

    def test_type_unicode_posts_string_chunks(self):
        events = []

        class FakeEvent:
            def __init__(self, down):
                self.down = down
                self.value = None

        def make_event(_source, _code, down):
            event = FakeEvent(down)
            events.append(event)
            return event

        with patch.object(desktop.Quartz, 'CGEventCreateKeyboardEvent', side_effect=make_event), \
             patch.object(desktop.Quartz, 'CGEventSetFlags'), \
             patch.object(desktop.Quartz, 'CGEventPost'), \
             patch.object(desktop.Quartz, 'CGEventKeyboardSetUnicodeString',
                          side_effect=lambda event, units, chunk: setattr(event, 'value', (units, chunk)), create=True):
            desktop.type_unicode('A🙂')
        self.assertEqual([(e.down, e.value) for e in events], [(True, (3, 'A🙂')), (False, (3, 'A🙂'))])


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
        with (patch.object(desktop, '_desktop_preview', (640, 180, layout)),
              patch.object(desktop, 'screen_layout', return_value=layout),
              patch.object(desktop, 'point_on_screen', return_value=True)):
            cursor = desktop.screen_point(320, 90)
            self.assertEqual((cursor.x, cursor.y), (3, 543))
            frame = desktop.WindowFrame('test', 5, (-1400, 100, -400, 700), (500, 300), time.monotonic() + 10)
            with patch.object(desktop, 'window_at_point', return_value=5):
                point = desktop.desktop_point(frame, desktop.PointAction(x=250, y=150))
            token = desktop._active_step.set(frame)
            try:
                target = desktop.screen_point(*point)
                self.assertEqual((target.x, target.y), (-899, 401))
            finally:
                desktop._active_step.reset(token)

    def test_rejects_moved_or_obscured_window(self):
        frame = desktop.WindowFrame('test', 5, (100, 100, 700, 400), (600, 300), time.monotonic() + 10)
        with (patch.object(desktop, 'foreground_window', return_value=5),
              patch.object(desktop, 'window_bounds', return_value=(105, 100, 705, 400))):
            with self.assertRaisesRegex(RuntimeError, 'window changed'):
                desktop.validate_frame(frame)
        with patch.object(desktop, 'window_at_point', return_value=6):
            with self.assertRaisesRegex(RuntimeError, 'covers'):
                desktop.desktop_point(frame, desktop.PointAction(x=250, y=150))


class PointerTests(unittest.TestCase):
    def test_arc_eases_in_and_out_and_lands_exactly(self):
        start, end = desktop.Point(0, 0), desktop.Point(1200, 0)
        duration, path = desktop.pointer_path(start, end)
        self.assertLess(duration, 0.34)
        self.assertEqual(path[-1], (1200, 0))
        self.assertGreater(max(y for _, y in path), 0)
        distances = [x2 - x1 for (x1, _), (x2, _) in zip([(0, 0), *path], path)]
        self.assertGreater(max(distances), distances[0] * 3)
        self.assertGreater(max(distances), distances[-1] * 3)
        self.assertGreater(desktop.pointer_path(start, end, target_width=12)[0], duration)

    def test_cursor_override_stops_scheduled_movement(self):
        positions = [desktop.Point(100, 100), desktop.Point(260, 100), desktop.Point(270, 100)]
        with (patch.object(desktop, '_require_input'),
              patch.object(desktop, 'highlight'),
              patch.object(desktop, 'cursor_point', side_effect=positions),
              patch.object(desktop, 'point_on_screen', return_value=True),
              patch.object(desktop.Quartz, 'CGWarpMouseCursorPosition', return_value=Quartz.kCGErrorSuccess) as move):
            with self.assertRaisesRegex(RuntimeError, 'pointer moved away'):
                desktop.glide_cursor(desktop.Point(150, 200))
            move.assert_called_once()


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(desktop, 'start_indicator'))
        self.enterContext(patch.object(desktop, 'highlight'))
        self.enterContext(patch.object(desktop, 'accessibility_enabled', return_value=True))
        self.enterContext(patch.object(desktop, '_desktop_lock', asyncio.Lock()))

    async def test_browser_navigates_in_existing_tab_and_new_tab(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        for tool_name in ('safari_navigate', 'chrome_navigate', 'edge_navigate', 'firefox_navigate'):
            with (patch.object(desktop, 'foreground_window', return_value=41),
                  patch.object(control, 'browser_is_frontmost', return_value=True),
                  patch.object(control, 'browser_address_is_focused', return_value=True),
                  patch.object(desktop, '_require_input'),
                  patch.object(desktop, 'type_unicode') as typed,
                  patch.object(desktop, 'press_key', new_callable=AsyncMock) as press):
                for new_tab in (False, True):
                    press.reset_mock()
                    typed.reset_mock()
                    result = await getattr(control, tool_name)('gmail.com', new_tab=new_tab)
                    self.assertIn('gmail.com', result)
                    expected = [('t', ['cmd'])] if new_tab else []
                    self.assertEqual([call.args for call in press.call_args_list], expected + [('l', ['cmd']), ('enter',)])
                    typed.assert_called_once_with('https://gmail.com')

    async def test_browser_navigate_uses_frontmost_browser(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(control, 'frontmost_browser', return_value='safari'),
              patch.object(control, 'browser_address_is_focused', return_value=True),
              patch.object(desktop, '_require_input'),
              patch.object(desktop, 'type_unicode') as typed,
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press):
            result = await control.browser_navigate('https://school.example/lesson')
            self.assertIn('Safari', result)
            typed.assert_called_once_with('https://school.example/lesson')
            self.assertEqual([call.args for call in press.call_args_list], [('l', ['cmd']), ('enter',)])

    async def test_browser_tools_require_their_browser_in_front(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(control, 'browser_is_frontmost', return_value=False)):
            with self.assertRaisesRegex(RuntimeError, 'Bring the Chrome'):
                await control.chrome_navigate('gmail.com')
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(control, 'frontmost_browser', return_value=None)):
            with self.assertRaisesRegex(RuntimeError, 'Bring a Safari'):
                await control.browser_navigate('gmail.com')

    async def test_browser_never_presses_enter_after_focus_is_lost(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(control, 'browser_is_frontmost', return_value=True),
              patch.object(control, 'browser_address_is_focused', side_effect=[True, False]),
              patch.object(desktop, '_require_input'),
              patch.object(desktop, 'type_unicode'),
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press):
            with self.assertRaisesRegex(RuntimeError, 'address bar lost focus'):
                await control.safari_navigate('gmail.com')
            press.assert_awaited_once_with('l', ['cmd'])

    async def test_tab_and_history_tools_use_browser_shortcuts(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(control, 'frontmost_browser', return_value='safari'),
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press):
            await control.new_tab()
            await control.switch_tab('next')
            await control.switch_tab('previous')
            await control.switch_tab(index=3)
            await control.close_tab()
            await control.browser_back()
            await control.browser_forward()
            await control.browser_reload()
            self.assertEqual([call.args for call in press.call_args_list], [
                ('t', ['cmd']), ('tab', ['ctrl']), ('tab', ['ctrl', 'shift']), ('3', ['cmd']),
                ('w', ['cmd']), ('[', ['cmd']), (']', ['cmd']), ('r', ['cmd'])])

    async def test_type_text_replace_clears_field_first(self):
        events = []
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(desktop, 'window_title', return_value='Lesson'),
              patch.object(desktop, '_require_input'),
              patch.object(desktop, 'send_keys', side_effect=events.extend),
              patch.object(desktop, 'type_unicode') as typed):
            await desktop.type_text('Answer', expected_window='Lesson', replace=True)
            typed.assert_called_once_with('Answer')
        self.assertEqual(len(events), 4)
        self.assertEqual((events[1].code, events[1].flags), (desktop.KEYS['a'], desktop.CMD_FLAG))

    async def test_wait_tools_report_when_text_or_title_appears(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        control_item = desktop.Control('AXStaticText', 'Lesson Question 1', (10, 10, 100, 30))
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(desktop, 'window_title', side_effect=['Loading', 'Lesson 4 - School'])):
            result = await control.wait_for_title_contains('lesson 4', timeout_ms=500)
            self.assertIn('Title matched', result)
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(desktop, 'window_title', return_value='Lesson'),
              patch.object(desktop, 'active_controls', return_value=(41, 'Lesson', [control_item]))):
            result = await control.wait_for_text('Question 1', timeout_ms=500)
            self.assertIn('Found', result)

    async def test_close_window_presses_the_close_button(self):
        self.enterContext(patch.object(control, 'DESKTOP', vars(desktop)))
        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(desktop, 'window_title', return_value='Lesson'),
              patch.object(desktop, 'window_pid', return_value=99),
              patch.object(desktop, 'AXUIElementCreateApplication', return_value='app'),
              patch.object(desktop, '_ax', side_effect=['window', 'close']),
              patch.object(desktop, 'AXUIElementPerformAction') as action):
            result = await control.close_window()
            self.assertIn('close request', result)
            action.assert_called_once_with('close', 'AXPress')

    async def test_spotlight_does_not_type_if_focus_changes(self):
        with (patch.object(desktop, 'foreground_launcher', side_effect=[None, 'search', None]),
              patch.object(desktop, '_require_input'),
              patch.object(desktop, 'type_unicode') as typed):
            with self.assertRaisesRegex(RuntimeError, 'lost focus'):
                await desktop.open_app('Firefox')
            typed.assert_not_called()
        with (patch.object(desktop, 'foreground_launcher', side_effect=[None, 'search', 'search']),
              patch.object(desktop, '_require_input'),
              patch.object(desktop, 'type_unicode') as typed):
            result = await desktop.open_app('Firefox')
            self.assertIn('Spotlight search', result)
            typed.assert_called_once_with('Firefox')

    async def test_pause_blocks_input_and_image_capture(self):
        try:
            glow.toggle_pause()
            self.assertTrue(glow.paused())
            with self.assertRaisesRegex(RuntimeError, 'paused'):
                await desktop.press_key('Enter')
            with self.assertRaisesRegex(RuntimeError, 'paused'):
                await desktop.screenshot()
        finally:
            if glow.paused():
                glow.toggle_pause()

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
            {'kind': 'key', 'key': 'Cmd+L'}, {'kind': 'type', 'text': 'example.com'}, {'kind': 'key', 'key': 'Return'},
        ]})
        with (patch.object(desktop, 'validate_frame', side_effect=[None, RuntimeError('window changed')]),
              patch.object(desktop, 'press_key', new_callable=AsyncMock) as press,
              patch.object(desktop, 'type_text', new_callable=AsyncMock) as type_text):
            result = await desktop.run_key_sequence(action, frame)
            self.assertIn('stopped after 1 of 3', result)
            press.assert_awaited_once_with('Cmd+L', None)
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

    async def test_ocr_recognizes_drawn_macos_text(self):
        with Image.new('RGB', (650, 130), 'white') as image:
            font = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 46)
            ImageDraw.Draw(image).text((25, 15), 'Buffy Desktop Test', fill='black', font=font)
            self.assertIn('Buffy Desktop Test', await screen_text.read(image))
            lines, _ = await screen_text.recognize(image)
            self.assertEqual(len(screen_text.find_phrase(lines, 'desktop test')), 1)
            self.assertEqual(screen_text.find_phrase(lines, 'different label'), [])

    async def test_click_visible_text_uses_local_coordinates_and_rejects_duplicates(self):
        label = [screen_text.Word('Open', (40, 50, 70, 65)), screen_text.Word('File', (75, 50, 100, 65))]
        bounds = (100, 200, 500, 400)

        def capture(bbox):
            left, top, right, bottom = bbox
            return Image.new('RGB', (right - left, bottom - top), 'white')

        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(desktop, 'window_at_point', return_value=41),
              patch.object(desktop, 'window_bounds', return_value=bounds),
              patch.object(desktop, 'visible_bounds', return_value=bounds),
              patch.object(desktop, 'grab_region', side_effect=capture),
              patch.object(desktop, 'glide_cursor') as glide,
              patch.object(desktop, 'send') as send,
              patch.object(desktop, 'validate_frame'),
              patch.object(screen_text, 'recognize', new_callable=AsyncMock) as ocr):
            ocr.return_value = ([label], (400, 200))
            self.assertIn('Clicked', await desktop.click_visible_text('Open File'))
            self.assertEqual((glide.call_args.args[0].x, glide.call_args.args[0].y), (170, 257))
            send.assert_called_once()
            ocr.return_value = ([label, label], (400, 200))
            with self.assertRaisesRegex(ValueError, '2 instances'):
                await desktop.click_visible_text('Open File')
            send.assert_called_once()


    async def test_click_visible_text_scales_retina_pixels_to_points(self):
        label = [screen_text.Word('Open', (80, 100, 140, 130))]
        bounds = (100, 200, 500, 400)

        def capture(bbox):
            left, top, right, bottom = bbox
            return Image.new('RGB', ((right - left) * 2, (bottom - top) * 2), 'white')

        with (patch.object(desktop, 'foreground_window', return_value=41),
              patch.object(desktop, 'window_at_point', return_value=41),
              patch.object(desktop, 'visible_bounds', return_value=bounds),
              patch.object(desktop, 'grab_region', side_effect=capture),
              patch.object(desktop, 'glide_cursor') as glide,
              patch.object(desktop, 'send') as send,
              patch.object(desktop, 'validate_frame'),
              patch.object(screen_text, 'recognize', new_callable=AsyncMock) as ocr):
            ocr.return_value = ([label], (800, 400))
            self.assertIn('Clicked', await desktop.click_visible_text('Open'))
            self.assertEqual((glide.call_args.args[0].x, glide.call_args.args[0].y), (155, 257))
            send.assert_called_once()


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_versioned_stdio_discovers_current_tools(self):
        config = connector_config(Path(__file__).resolve().parent, Path(sys.executable))['mcpServers']['buffy-desktop']
        async with stdio_client(StdioServerParameters(**config)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertTrue({'desktop_status', 'observe_window', 'desktop_step', 'press_key',
                                 'window_status', 'read_screen', 'click_visible_text', 'browser_navigate',
                                 'safari_navigate', 'chrome_navigate', 'edge_navigate', 'firefox_navigate',
                                 'new_tab', 'switch_tab', 'close_tab', 'close_window', 'wait_for_text',
                                 'wait_for_title_contains'} <= tools.keys())
                self.assertIn('key_sequence', json.dumps(tools['desktop_step'].inputSchema))
                self.assertIn('wait_ms', tools['desktop_step'].inputSchema['properties'])
                status = await session.call_tool('desktop_status', {})
                self.assertIn(f'Buffy Desktop {desktop.RELEASE}', status.content[0].text)

    @unittest.skipUnless(os.environ.get('BUFFY_LIVE_TEST') == '1', 'requires an unlocked macOS desktop with Screen Recording')
    async def test_live_macos_title_and_compact_capture(self):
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

    async def test_http_bearer_gate_blocks_missing_and_wrong_credentials(self):
        from starlette.responses import PlainTextResponse

        async def fixture(scope, receive, send):
            await PlainTextResponse('reached')(scope, receive, send)

        app = RequireBearer(fixture, 'a' * 32)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            self.assertEqual((await client.post('/mcp')).status_code, 401)
            self.assertEqual((await client.post('/mcp', headers={'Authorization': 'Bearer wrong'})).status_code, 401)
            self.assertEqual((await client.post('/mcp', headers={'Authorization': 'Bearer ' + 'a' * 32})).text, 'reached')
