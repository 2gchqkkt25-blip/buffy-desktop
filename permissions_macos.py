#!/usr/bin/env python3
"""Guide the user through the two macOS permissions Buffy Desktop needs.

The installer cannot turn these switches on. It opens the right page, shows
the exact app name, and checks again after the user acts.

macOS 27 renamed the Accessibility list:
  * macOS 26 and earlier: Accessibility
  * macOS 27.0 to 27.2: Device Control and Data Access
  * macOS 27.3 and later: System & App Protection Override
The Accessibility page on macOS 27.3 lists only screen readers and voice
control apps, so Freebuff is not shown there.

In Applications and in System Settings, the app is called Freebuff. Its full
product name is Freebuff Desktop, but the file in Applications is Freebuff.app.
"""

import platform
import plistlib
import re
import subprocess
import sys
from pathlib import Path

APP_NAME = 'Freebuff'
APP_FULL_NAME = 'Freebuff Desktop'
APP_FILENAMES = ('Freebuff.app', 'Freebuff Desktop.app')

ACCESSIBILITY_PAGE = 'System Settings > Privacy & Security > Accessibility'
ACCESSIBILITY_URL = 'x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility'

ACCESSIBILITY = {
    'label': 'Accessibility',
    'service': 'Accessibility',
    'pane': 'Accessibility',
    'page': ACCESSIBILITY_PAGE,
    'url': ACCESSIBILITY_URL,
    'note': '',
    'how_to': (
        'If Freebuff is already in the list and its switch is on, this step is done. Do not add it again.',
        'Click the "+" button below the list. Enter your password if asked.',
        'In Applications, choose Freebuff, then click Open.',
        'Turn on the switch next to Freebuff.',
    ),
    'after_check': 'Turn on the switch next to: Freebuff',
}

SCREEN_RECORDING = {
    'label': 'Screen Recording',
    'service': 'ScreenCapture',
    'pane': 'Screen Recording',
    'page': 'System Settings > Privacy & Security > Screen Recording',
    'url': 'x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture',
    'note': 'On macOS 27 this page is called Screen & System Audio Recording.',
    'how_to': (
        'If Freebuff is already in the list and its switch is on, this step is done. Do not add it again.',
        'Click the "+" button below the list. Enter your password if asked.',
        'In Applications, choose Freebuff, then click Open.',
        'Turn on the switch next to Freebuff.',
    ),
    'after_check': 'Turn on the switch next to: Freebuff',
}

REMOTE_NOTE = (
    'macOS does not let one app turn these switches on for another app.\n'
    'If this Mac is controlled from another machine (for example, the Mac mini),\n'
    'do the switch change on that Mac mini. This installer can only open the\n'
    'right page and guide you.'
)

ALLOWED = 'allowed'
STILL_MISSING = 'still missing'


def version_tuple(text):
    """Turn a macOS version string like '27.3.1' into (27, 3)."""
    numbers = re.findall(r'\d+', str(text or ''))
    if not numbers:
        return ()
    parts = [int(part) for part in numbers[:2]]
    if len(parts) == 1:
        parts.append(0)
    return tuple(parts)


def macos_version():
    """Return the macOS version as (major, minor). Empty when unknown."""
    try:
        return version_tuple(platform.mac_ver()[0])
    except (OSError, ValueError):
        return ()


def accessibility_step(version=None):
    """Return the Accessibility step with the name used on this macOS version."""
    if version is None:
        version = macos_version()
    if version >= (27, 3):
        return {
            'label': 'Accessibility',
            'service': 'Accessibility',
            'pane': 'System & App Protection Override',
            'page': 'System Settings > Privacy & Security > System & App Protection Override',
            'url': ACCESSIBILITY_URL,
            'note': (
                'On macOS 27.3, this list has a new name: System & App Protection Override.\n'
                'The page called Accessibility now lists only screen readers and voice\n'
                'control apps. Freebuff is not on that page.\n'
                'In Applications, the app is called Freebuff, not Freebuff Desktop.'
            ),
            'how_to': (
                'If Freebuff is already in the list with access turned on, this step is done. '
                'Do not add it again.',
                'Click the "+" button below the list. If Freebuff is already in the list, select it '
                'instead.',
                'In Applications, choose Freebuff, then click Open.',
                'Click "Override System Protections". This lets Freebuff control all '
                'your apps. Select it only if you trust this app.',
                'Click OK on each warning, then click "Allow System & App Protection Override".',
                'Enter your Mac password, then click "Modify Settings".',
            ),
            'after_check': (
                'Check that Freebuff is in the System & App Protection Override list,\n'
                'with access turned on. If it is not listed, click "+" and add Freebuff from '
                'Applications.'
            ),
        }
    if version >= (27, 0):
        return {
            'label': 'Accessibility',
            'service': 'Accessibility',
            'pane': 'Device Control and Data Access',
            'page': 'System Settings > Privacy & Security > Device Control and Data Access',
            'url': ACCESSIBILITY_URL,
            'note': (
                'On macOS 27, this list has a new name: Device Control and Data Access.\n'
                'The Accessibility page in the sidebar is for people with disabilities and\n'
                'does not list apps.\n'
                'In Applications, the app is called Freebuff, not Freebuff Desktop.'
            ),
            'how_to': ACCESSIBILITY['how_to'],
            'after_check': 'Turn on the switch next to: Freebuff',
        }
    return dict(ACCESSIBILITY)


def screen_recording_step(version=None):
    """Return the Screen Recording step with the name used on this macOS version."""
    if version is None:
        version = macos_version()
    if version >= (27, 0):
        return {
            'label': 'Screen Recording',
            'service': 'ScreenCapture',
            'pane': 'Screen & System Audio Recording',
            'page': 'System Settings > Privacy & Security > Screen & System Audio Recording',
            'url': SCREEN_RECORDING['url'],
            'note': 'On macOS 27, this page is called Screen & System Audio Recording.',
            'how_to': SCREEN_RECORDING['how_to'],
            'after_check': 'Turn on the switch next to: Freebuff',
        }
    return dict(SCREEN_RECORDING)


def app_paths(search_dirs=None):
    dirs = list(search_dirs) if search_dirs is not None else [Path('/Applications'), Path.home() / 'Applications']
    found = []
    for base in dirs:
        base = Path(base)
        for name in APP_FILENAMES:
            found.append(base / name)
        try:
            found.extend(sorted(base.glob('*reebuff*.app')))
        except OSError:
            pass
    seen = set()
    for path in found:
        if path not in seen:
            seen.add(path)
            yield path


def find_app(search_dirs=None, use_spotlight=True):
    paths = list(app_paths(search_dirs))
    if use_spotlight:
        try:
            result = subprocess.run(
                ['/usr/bin/mdfind',
                 'kMDItemContentType == "com.apple.application-bundle" && kMDItemDisplayName == "*Freebuff*"'],
                capture_output=True, text=True, timeout=5, check=False,
            )
            if result.returncode == 0:
                paths.extend(Path(line.strip()) for line in result.stdout.splitlines() if line.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    for app in paths:
        info = app / 'Contents' / 'Info.plist'
        try:
            data = plistlib.loads(info.read_bytes())
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
        bundle_id = data.get('CFBundleIdentifier')
        if isinstance(bundle_id, str) and bundle_id:
            name = data.get('CFBundleDisplayName') or data.get('CFBundleName') or app.stem
            return {'bundle_id': bundle_id, 'name': name, 'path': str(app)}
    return None


def parse_tccutil_output(output):
    text = (output or '').strip().lower()
    if not text:
        return None
    if 'denied' in text or 'not granted' in text or 'missing' in text:
        return False
    tokens = text.replace(':', ' ').replace(',', ' ').split()
    if 'granted' in tokens or 'allowed' in tokens:
        return True
    return None


def permission_state(service, bundle_id, app_path=None):
    """Return True when allowed, False when not allowed, None when unknown.

    macOS 27.3 can store a grant by app path instead of by bundle ID, so try
    both names.
    """
    candidates = []
    for value in (bundle_id, app_path):
        if isinstance(value, str) and value and value not in candidates:
            candidates.append(value)
    if not candidates:
        return None
    saw_denied = False
    for candidate in candidates:
        try:
            result = subprocess.run(
                ['/usr/bin/tccutil', 'list', '-s', service, '-b', candidate],
                capture_output=True, text=True, timeout=5, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode != 0:
            continue
        state = parse_tccutil_output(result.stdout)
        if state is True:
            return True
        if state is False:
            saw_denied = True
    return False if saw_denied else None


def state_word(value):
    return ALLOWED if value is True else STILL_MISSING


def open_page(url):
    try:
        result = subprocess.run(['/usr/bin/open', url], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def show_app_name(out=print):
    out('')
    out('    Allow this app:')
    out('    +--------------------------------------+')
    out('    |               Freebuff               |')
    out('    +--------------------------------------+')
    out('    In Applications, the app is called Freebuff, not Freebuff Desktop.')
    out('')


def guide_for_missing(step, app, out=print):
    out(f"Open this page: {step['page']}")
    if step['note']:
        out(f"Note: {step['note']}")
    out(f"If System Settings opens a different page, click Privacy & Security in the sidebar, then click {step['pane']}.")
    show_app_name(out)
    if app is None:
        out('I could not find Freebuff in Applications on this Mac.')
        out('Freebuff Desktop is the full product name. Look for Freebuff in Applications.')
        out('If Freebuff is on another Mac (for example, the Mac mini),')
        out('do the change on that Mac.')
        out('')
    out(f'Steps for {APP_NAME}:')
    for number, line in enumerate(step['how_to'], 1):
        out(f'  {number}. {line}')
    out('')


def wait_for_allowed(step, app, *, state_fn=None, open_fn=None, ask=input, out=print):
    bundle_id = app['bundle_id'] if app else None
    app_path = app.get('path') if app else None
    if open_fn is None:
        open_fn = open_page
    if state_fn is None:
        def check():
            return permission_state(step['service'], bundle_id, app_path)
    else:
        def check():
            return state_fn(step['service'], bundle_id)
    label = step['label']
    value = check()
    if value is True:
        out(f'{label}: {ALLOWED}')
        return True
    out(f'Check {label}: {state_word(value)}')
    open_fn(step['url'])
    guide_for_missing(step, app, out)
    while True:
        answer = ask(f'Press Enter after you allow {APP_NAME}, to check again. Type s and Enter to skip: ')
        if str(answer).strip().lower() == 's':
            out(f'{label}: {STILL_MISSING}')
            out('Skipped this step.')
            return False
        value = check()
        out(f'{label}: {state_word(value)}')
        if value is True:
            return True
        if value is None:
            out('macOS did not report the state of this permission. Check the list yourself.')
        out(step['after_check'])
        out(f'If System Settings is not on {step["pane"]}:')
        out(f'  Click Privacy & Security in the sidebar, then click {step["pane"]}.')
        out(f'If {APP_NAME} is not in the list, click "+" and add {APP_NAME} from Applications.')
        out(f'If {APP_NAME} is already in the list with its switch on, do not add it again.')
        out('The permission is already allowed. Type s and Enter to move on, then quit and reopen '
            f'{APP_FULL_NAME}.')
        out('')


def main(out=print, ask=input):
    out('Buffy Desktop needs two permissions: Accessibility and Screen Recording.')
    out('')
    out(REMOTE_NOTE)
    out('')
    app = find_app()
    if app is not None:
        out(f"Found {APP_NAME} at {app['path']}.")
    out('')
    version = macos_version()
    steps = (accessibility_step(version), screen_recording_step(version))
    results = []
    for index, step in enumerate(steps, 1):
        out(f"--- Step {index} of 2: {step['label']} ---")
        allowed = wait_for_allowed(step, app, ask=ask, out=out)
        results.append((step['label'], allowed))
        out('')
    if app is None:
        out('Tip: in Applications the app is called Freebuff. Freebuff Desktop is the full product name.')
        out('')
    out('Permission check finished:')
    for label, allowed in results:
        if allowed:
            out(f'  {label}: {ALLOWED}')
        else:
            out(f'  {label}: {STILL_MISSING}')
    if all(allowed for _, allowed in results):
        out('Both permissions are allowed. Quit and reopen Freebuff Desktop if it is open.')
    else:
        out('You can turn on the missing permissions later in System Settings.')
        out('After you change them, quit and reopen Freebuff Desktop.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
