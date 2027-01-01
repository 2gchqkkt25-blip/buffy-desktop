#!/usr/bin/env python3
"""Guide the user through the two macOS permissions Buffy Desktop needs.

The installer cannot turn these switches on. It opens the right page, shows
the exact app name, and checks again after the user acts.
"""

import plistlib
import subprocess
import sys
from pathlib import Path

APP_NAME = 'Freebuff Desktop'
APP_FILENAMES = ('Freebuff Desktop.app', 'Freebuff.app')

ACCESSIBILITY = {
    'label': 'Accessibility',
    'service': 'Accessibility',
    'page': 'System Settings > Privacy & Security > Accessibility',
    'url': 'x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility',
    'note': '',
}

SCREEN_RECORDING = {
    'label': 'Screen Recording',
    'service': 'ScreenCapture',
    'page': 'System Settings > Privacy & Security > Screen Recording',
    'url': 'x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture',
    'note': 'On some macOS versions this page is called Screen & System Audio Recording.',
}

REMOTE_NOTE = (
    'macOS does not let one app turn these switches on for another app.\n'
    'If this Mac is controlled from another machine (for example, the Mac mini),\n'
    'do the switch change on that Mac mini. This installer can only open the\n'
    'right page and guide you.'
)

ALLOWED = 'allowed'
STILL_MISSING = 'still missing'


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


def permission_state(service, bundle_id):
    """Return True when allowed, False when not allowed, None when unknown."""
    if not bundle_id:
        return None
    try:
        result = subprocess.run(
            ['/usr/bin/tccutil', 'list', '-s', service, '-b', bundle_id],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return parse_tccutil_output(result.stdout)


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
    out('    Turn on the switch for this app:')
    out('    +--------------------------------------+')
    out('    |           Freebuff Desktop           |')
    out('    +--------------------------------------+')
    out('')


def guide_for_missing(step, app, out=print):
    out(f"Open this page: {step['page']}")
    if step['note']:
        out(f"Note: {step['note']}")
    show_app_name(out)
    if app is None:
        out('I could not find Freebuff Desktop in Applications on this Mac.')
        out('If Freebuff Desktop is on another Mac (for example, the Mac mini),')
        out('do the switch change on that Mac.')
        out('')
    out(f'If {APP_NAME} is not in the list:')
    out('  1. Click the "+" button below the list. Enter your password if asked.')
    out(f'  2. Choose {APP_NAME} from Applications, then click Open.')
    out('  3. Turn on its switch.')
    out('')


def wait_for_allowed(step, app, *, state_fn=None, open_fn=None, ask=input, out=print):
    bundle_id = app['bundle_id'] if app else None
    if state_fn is None:
        state_fn = permission_state
    if open_fn is None:
        open_fn = open_page
    label = step['label']
    value = state_fn(step['service'], bundle_id)
    if value is True:
        out(f'{label}: {ALLOWED}')
        return True
    out(f'Check {label}: {state_word(value)}')
    open_fn(step['url'])
    guide_for_missing(step, app, out)
    while True:
        answer = ask(f'Press Enter after you turn on {APP_NAME}, to check again. Type s and Enter to skip: ')
        if str(answer).strip().lower() == 's':
            out(f'{label}: {STILL_MISSING}')
            out('Skipped this step.')
            return False
        value = state_fn(step['service'], bundle_id)
        out(f'{label}: {state_word(value)}')
        if value is True:
            return True
        if value is None:
            out('macOS did not report the switch state. Check that the switch is on.')
        out(f'Turn on the switch next to: {APP_NAME}')
        out(f'If {APP_NAME} is not in the list, click "+" and choose {APP_NAME} from Applications.')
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
    results = []
    for index, step in enumerate((ACCESSIBILITY, SCREEN_RECORDING), 1):
        out(f"--- Step {index} of 2: {step['label']} ---")
        allowed = wait_for_allowed(step, app, ask=ask, out=out)
        results.append((step['label'], allowed))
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
        out('You can turn on the missing switches later in System Settings.')
        out('After you change them, quit and reopen Freebuff Desktop.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
