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

    def test_permission_state_asks_about_the_app(self):
        result = type('R', (), {'returncode': 0, 'stdout': 'granted', 'stderr': ''})()
        with patch.object(permissions.subprocess, 'run', return_value=result) as run:
            self.assertIs(permissions.permission_state('Accessibility', 'com.example.freebuff'), True)
        self.assertEqual(run.call_args[0][0],
                         ['/usr/bin/tccutil', 'list', '-s', 'Accessibility', '-b', 'com.example.freebuff'])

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
        self.assertIn('Click the "+" button', text)
        self.assertIn('from Applications', text)
        self.assertIn('Open', text)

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
        self.assertIn('could not find Freebuff Desktop', text)
        self.assertIn('Click the "+" button', text)

    def test_user_facing_words_are_plain(self):
        lines = []
        permissions.wait_for_allowed(
            permissions.SCREEN_RECORDING,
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
        def fake_state(service, bundle):
            calls.append(service)
            return len(calls) != 1
        with patch.object(permissions, 'find_app', return_value=None), \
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


if __name__ == '__main__':
    unittest.main()
