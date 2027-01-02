"""Tests for the guided macOS permission installer (no macOS frameworks needed)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import permissions_macos as permissions


class ParsingTests(unittest.TestCase):
    def test_result_output(self):
        self.assertIs(permissions.parse_tccutil_output('granted\n'), True)
        self.assertIs(permissions.parse_tccutil_output('Allowed'), True)
        self.assertIs(permissions.parse_tccutil_output('denied\n'), False)
        self.assertIs(permissions.parse_tccutil_output('not granted'), False)
        self.assertIs(permissions.parse_tccutil_output('unknown'), None)
        self.assertIs(permissions.parse_tccutil_output(''), None)

    def test_version_tuple(self):
        self.assertEqual(permissions.version_tuple('27.3.1'), (27, 3))
        self.assertEqual(permissions.version_tuple('27'), (27, 0))
        self.assertEqual(permissions.version_tuple(''), ())
        self.assertEqual(permissions.version_tuple(None), ())

    def test_permission_state_asks_about_the_app(self):
        result = type('R', (), {'returncode': 0, 'stdout': 'granted', 'stderr': ''})()
        with patch.object(permissions.subprocess, 'run', return_value=result) as run:
            self.assertIs(permissions.permission_state('Accessibility', 'com.example.freebuff'), True)
        self.assertEqual(run.call_args[0][0],
                         ['/usr/bin/tccutil', 'list', '-s', 'Accessibility', '-b', 'com.example.freebuff'])

    def test_permission_state_tries_app_path_on_macos_27_3(self):
        denied = type('R', (), {'returncode': 0, 'stdout': 'denied', 'stderr': ''})()
        granted = type('R', (), {'returncode': 0, 'stdout': 'granted', 'stderr': ''})()
        with patch.object(permissions.subprocess, 'run', side_effect=[denied, granted]) as run:
            state = permissions.permission_state(
                'Accessibility', 'com.example.freebuff', '/Applications/Freebuff Desktop.app')
        self.assertIs(state, True)
        commands = [call[0][0] for call in run.call_args_list]
        self.assertEqual(commands, [
            ['/usr/bin/tccutil', 'list', '-s', 'Accessibility', '-b', 'com.example.freebuff'],
            ['/usr/bin/tccutil', 'list', '-s', 'Accessibility', '-b', '/Applications/Freebuff Desktop.app'],
        ])

    def test_permission_state_is_unknown_without_app_or_tool(self):
        self.assertIsNone(permissions.permission_state('Accessibility', None))
        with patch.object(permissions.subprocess, 'run', side_effect=OSError):
            self.assertIsNone(permissions.permission_state('ScreenCapture', 'com.example.freebuff'))

    def test_open_page_uses_system_open(self):
        result = type('R', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()
        with patch.object(permissions.subprocess, 'run', return_value=result) as run:
            self.assertTrue(permissions.open_page(permissions.ACCESSIBILITY['url']))
        self.assertEqual(run.call_args[0][0], ['/usr/bin/open', permissions.ACCESSIBILITY['url']])

    def test_settings_pages_and_urls(self):
        self.assertEqual(permissions.ACCESSIBILITY['page'],
                         'System Settings > Privacy & Security > Accessibility')
        self.assertEqual(permissions.ACCESSIBILITY['url'],
                         'x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility')
        self.assertEqual(permissions.SCREEN_RECORDING['page'],
                         'System Settings > Privacy & Security > Screen Recording')
        self.assertEqual(permissions.SCREEN_RECORDING['url'],
                         'x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture')

    def test_page_names_for_macos_27(self):
        early = permissions.accessibility_step((27, 2))
        self.assertEqual(early['pane'], 'Device Control and Data Access')
        self.assertEqual(early['page'],
                         'System Settings > Privacy & Security > Device Control and Data Access')
        self.assertEqual(early['url'], permissions.ACCESSIBILITY['url'])
        self.assertIn('Device Control and Data Access', early['note'])

        late = permissions.accessibility_step((27, 3))
        self.assertEqual(late['pane'], 'System & App Protection Override')
        self.assertEqual(late['page'],
                         'System Settings > Privacy & Security > System & App Protection Override')
        self.assertEqual(late['url'], permissions.ACCESSIBILITY['url'])
        steps = '\n'.join(late['how_to'])
        self.assertIn('Override System Protections', steps)
        self.assertIn('Allow System & App Protection Override', steps)
        self.assertIn('Click the "+" button', steps)
        self.assertIn('Accessibility', late['note'])

        newer = permissions.accessibility_step((28, 0))
        self.assertEqual(newer['pane'], 'System & App Protection Override')

        screen = permissions.screen_recording_step((27, 3))
        self.assertEqual(screen['pane'], 'Screen & System Audio Recording')
        self.assertEqual(screen['page'],
                         'System Settings > Privacy & Security > Screen & System Audio Recording')
        self.assertEqual(screen['url'], permissions.SCREEN_RECORDING['url'])

        legacy = permissions.accessibility_step((26, 6))
        self.assertEqual(legacy['pane'], 'Accessibility')

    def test_remote_machine_note(self):
        text = permissions.REMOTE_NOTE
        self.assertIn('Mac mini', text)
        self.assertIn('does not let one app turn these switches on', text)
        self.assertIn('only open the', text)

    def test_find_app_reads_bundle_id(self):
        with TemporaryDirectory() as folder:
            app = Path(folder) / 'Freebuff Desktop.app'
            (app / 'Contents').mkdir(parents=True)
            (app / 'Contents' / 'Info.plist').write_bytes(
                b'<?xml version="1.0" encoding="UTF-8"?>\n'
                b'<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                b'"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                b'<plist version="1.0"><dict><key>CFBundleIdentifier</key>'
                b'<string>com.example.freebuff</string>'
                b'<key>CFBundleDisplayName</key><string>Freebuff Desktop</string>'
                b'</dict></plist>\n')
            found = permissions.find_app([Path(folder)], use_spotlight=False)
        self.assertEqual(found['bundle_id'], 'com.example.freebuff')
        self.assertEqual(found['name'], 'Freebuff Desktop')

    def test_find_app_prefers_freebuff_name(self):
        with TemporaryDirectory() as folder:
            for name, bundle in (('Freebuff.app', 'com.example.real'),
                                 ('Freebuff Desktop.app', 'com.example.other')):
                app = Path(folder) / name
                (app / 'Contents').mkdir(parents=True)
                (app / 'Contents' / 'Info.plist').write_bytes(
                    b'<?xml version="1.0" encoding="UTF-8"?>\n'
                    b'<plist version="1.0"><dict><key>CFBundleIdentifier</key>'
                    b'<string>' + bundle.encode() + b'</string>'
                    b'<key>CFBundleDisplayName</key><string>Freebuff</string>'
                    b'</dict></plist>\n')
            found = permissions.find_app([Path(folder)], use_spotlight=False)
        self.assertEqual(found['bundle_id'], 'com.example.real')
        self.assertEqual(found['path'], str(Path(folder) / 'Freebuff.app'))

    def test_app_names_use_freebuff(self):
        self.assertEqual(permissions.APP_NAME, 'Freebuff')
        self.assertEqual(permissions.APP_FULL_NAME, 'Freebuff Desktop')
        self.assertEqual(permissions.APP_FILENAMES[0], 'Freebuff.app')
        for version in ((26, 6), (27, 2), (27, 3)):
            step = permissions.accessibility_step(version)
            steps = '\n'.join(step['how_to'])
            self.assertIn('Freebuff', steps)
            self.assertIn('already in the list', steps)
            self.assertIn('Freebuff', step['after_check'])


class FlowTests(unittest.TestCase):
    def test_already_allowed_skips_page(self):
        opened, asked, lines = [], [], []
        allowed = permissions.wait_for_allowed(
            permissions.ACCESSIBILITY,
            {'bundle_id': 'com.example.freebuff'},
            state_fn=lambda service, bundle: True,
            open_fn=opened.append,
            ask=lambda prompt: asked.append(prompt) or '',
            out=lines.append,
        )
        self.assertTrue(allowed)
        self.assertEqual(opened, [])
        self.assertEqual(asked, [])
        self.assertIn('Accessibility: allowed', lines)

    def test_missing_opens_page_guides_and_rechecks(self):
        opened, lines = [], []
        states = iter([False, True])
        allowed = permissions.wait_for_allowed(
            permissions.ACCESSIBILITY,
            {'bundle_id': 'com.example.freebuff'},
            state_fn=lambda service, bundle: next(states),
            open_fn=opened.append,
            ask=lambda prompt: '',
            out=lines.append,
        )
        text = '\n'.join(lines)
        self.assertTrue(allowed)
        self.assertEqual(opened, [permissions.ACCESSIBILITY['url']])
        self.assertIn('Accessibility: still missing', text)
        self.assertIn('Accessibility: allowed', text)
        self.assertIn('Freebuff Desktop', text)
        self.assertIn('In Applications, the app is called Freebuff, not Freebuff Desktop.', text)
        self.assertIn('Click the "+" button', text)
        self.assertIn('In Applications, choose Freebuff, then click Open.', text)
        self.assertIn('Open', text)

    def test_macos_27_3_missing_uses_override_page_steps(self):
        opened, lines = [], []
        states = iter([False, False, True])
        step = permissions.accessibility_step((27, 3))
        allowed = permissions.wait_for_allowed(
            step,
            {'bundle_id': 'com.example.freebuff', 'path': '/Applications/Freebuff Desktop.app'},
            state_fn=lambda service, bundle: next(states),
            open_fn=opened.append,
            ask=lambda prompt: '',
            out=lines.append,
        )
        text = '\n'.join(lines)
        self.assertTrue(allowed)
        self.assertEqual(opened, [permissions.ACCESSIBILITY['url']])
        self.assertIn('System & App Protection Override', text)
        self.assertIn('Override System Protections', text)
        self.assertIn('Allow System & App Protection Override', text)
        self.assertIn('Accessibility: allowed', text)
        self.assertNotIn('Turn on the switch next to', text)

    def test_still_missing_after_recheck_and_skip(self):
        lines = []
        allowed = permissions.wait_for_allowed(
            permissions.SCREEN_RECORDING,
            {'bundle_id': 'com.example.freebuff'},
            state_fn=lambda service, bundle: False,
            open_fn=lambda url: None,
            ask=lambda prompt: 's',
            out=lines.append,
        )
        text = '\n'.join(lines)
        self.assertFalse(allowed)
        self.assertIn('Screen Recording: still missing', text)
        self.assertIn('skipped', text.lower())

    def test_unknown_state_is_still_missing_with_note(self):
        lines = []
        allowed = permissions.wait_for_allowed(
            permissions.SCREEN_RECORDING,
            None,
            state_fn=lambda service, bundle: None,
            open_fn=lambda url: None,
            ask=lambda prompt: 's',
            out=lines.append,
        )
        text = '\n'.join(lines)
        self.assertFalse(allowed)
        self.assertIn('Screen Recording: still missing', text)
        self.assertIn('could not find Freebuff in Applications', text)
        self.assertIn('Click the "+" button', text)

    def test_user_facing_words_are_plain(self):
        lines = []
        step = permissions.accessibility_step((27, 3))
        permissions.wait_for_allowed(
            step,
            None,
            state_fn=lambda service, bundle: False,
            open_fn=lambda url: None,
            ask=lambda prompt: 's',
            out=lines.append,
        )
        text = '\n'.join([permissions.REMOTE_NOTE, *lines]).lower()
        self.assertNotIn('tcc', text)
        self.assertNotIn('accessibility api', text)

    def test_main_checks_both_steps_in_order(self):
        calls, lines = [], []
        def fake_state(service, bundle, *args):
            calls.append(service)
            return len(calls) != 1
        with patch.object(permissions, 'find_app', return_value=None), \
             patch.object(permissions, 'macos_version', return_value=()), \
             patch.object(permissions, 'permission_state', side_effect=fake_state), \
             patch.object(permissions, 'open_page') as open_page:
            result = permissions.main(out=lines.append, ask=lambda prompt: '')
        self.assertEqual(result, 0)
        self.assertEqual(calls, ['Accessibility', 'Accessibility', 'ScreenCapture'])
        open_page.assert_called_once_with(permissions.ACCESSIBILITY['url'])
        text = '\n'.join(lines)
        self.assertIn('Step 1 of 2: Accessibility', text)
        self.assertIn('Step 2 of 2: Screen Recording', text)
        self.assertIn('Accessibility: allowed', text)
        self.assertIn('Screen Recording: allowed', text)
        self.assertIn('Both permissions are allowed', text)

    def test_main_uses_macos_27_3_names(self):
        lines, opened = [], []
        with patch.object(permissions, 'find_app', return_value=None), \
             patch.object(permissions, 'macos_version', return_value=(27, 3)), \
             patch.object(permissions, 'permission_state', return_value=True), \
             patch.object(permissions, 'open_page') as open_page:
            permissions.main(out=lines.append, ask=lambda prompt: '')
            open_page.assert_not_called()
        with patch.object(permissions, 'find_app', return_value=None), \
             patch.object(permissions, 'macos_version', return_value=(27, 3)), \
             patch.object(permissions, 'permission_state', return_value=False), \
             patch.object(permissions, 'open_page', side_effect=opened.append):
            permissions.main(out=lines.append, ask=lambda prompt: 's')
        text = '\n'.join(lines)
        self.assertIn('System & App Protection Override', text)
        self.assertIn('Screen & System Audio Recording', text)
        self.assertIn(permissions.ACCESSIBILITY['url'], opened)
        self.assertIn(permissions.SCREEN_RECORDING['url'], opened)


if __name__ == '__main__':
    unittest.main()
