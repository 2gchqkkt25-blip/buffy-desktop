"""Browser, tab, window, and wait tools for the macOS desktop connector.

The connector calls register(server, globals()) so these tools run on the same
MCP server and reuse the Quartz, Accessibility, and OCR helpers in
macos_desktop.py while they stay in one tested module.
"""

import asyncio
import time
from typing import Literal
from urllib.parse import urlsplit

from mcp.types import ToolAnnotations


BROWSER_INFO = {
    'firefox': ('Firefox', ('org.mozilla.firefox', 'app.zen-browser.zen'), ('firefox', 'zen')),
    'safari': ('Safari', ('com.apple.safari',), ('safari', 'safari technology preview')),
    'chrome': ('Chrome', ('com.google.chrome',), ('google chrome', 'chrome')),
    'edge': ('Edge', ('com.microsoft.edgemac',), ('microsoft edge', 'edge')),
}
ADDRESS_WORDS = ('url', 'address', 'search', 'location', 'enter', 'website', 'domain', 'omnibox')

# Filled by register() with the live globals of macos_desktop.py.
DESKTOP: dict = {}


def frontmost_browser() -> str | None:
    app = DESKTOP['frontmost_application']()
    if app is None:
        return None
    bundle = str(app.bundleIdentifier() or '').casefold()
    name = str(app.localizedName() or '').casefold()
    for key, (_, bundles, names) in BROWSER_INFO.items():
        if bundle in bundles or any(name == item or name.startswith(item) for item in names):
            return key
    return None


def browser_is_frontmost(browser: str) -> bool:
    return frontmost_browser() == browser


def browser_address_is_focused(handle: int) -> bool:
    if DESKTOP['foreground_window']() != handle:
        return False
    app = DESKTOP['AXUIElementCreateApplication'](DESKTOP['frontmost_pid']())
    element = DESKTOP['_ax'](app, 'AXFocusedUIElement')
    if element is None:
        return False
    role = str(DESKTOP['_ax'](element, 'AXRole') or '')
    if role not in {'AXTextField', 'AXComboBox', 'AXSearchField'}:
        return False
    describe = ' '.join(str(DESKTOP['_ax'](element, attribute) or '') for attribute in
                        ('AXIdentifier', 'AXDescription', 'AXTitle', 'AXPlaceholderValue', 'AXHelp')).casefold()
    return any(word in describe for word in ADDRESS_WORDS)


def browser_name(browser: str) -> str:
    return BROWSER_INFO[browser][0]


def validate_address(url: str) -> tuple[str, str]:
    address = url.strip()
    if not address or any(char.isspace() or ord(char) < 32 for char in address):
        raise ValueError('Provide one web address, such as gmail.com or https://mail.google.com/.')
    if '://' not in address:
        address = 'https://' + address
    parsed = urlsplit(address)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None:
        raise ValueError('Provide an HTTP or HTTPS web address without credentials.')
    return address, parsed.hostname


def require_browser(browser: str | None, action: str) -> str:
    if browser is None:
        browser = frontmost_browser()
        if browser is None:
            raise RuntimeError('Bring a Safari, Chrome, Edge, or Firefox window to the foreground first.')
    elif browser not in BROWSER_INFO:
        raise ValueError('Use safari, chrome, edge, or firefox as the browser.')
    elif not browser_is_frontmost(browser):
        raise RuntimeError(f'Bring the {browser_name(browser)} browser window to the foreground before using {action}.')
    if not DESKTOP['foreground_window']():
        raise RuntimeError(f'{browser_name(browser)} has no active window. Open a window and observe again.')
    return browser


async def browser_navigate_to(browser: str | None, url: str, new_tab: bool = False,
                              action: str = 'browser_navigate') -> str:
    address, hostname = validate_address(url)
    browser = require_browser(browser, action)
    label = browser_name(browser)
    window = DESKTOP['foreground_window']()
    if new_tab:
        await DESKTOP['press_key']('t', ['cmd'])
        deadline = time.monotonic() + 1
        while DESKTOP['foreground_window']() != window and time.monotonic() < deadline:
            DESKTOP['check_control']()
            time.sleep(0.02)
        window = DESKTOP['foreground_window']() or window
    if DESKTOP['foreground_window']() != window:
        raise RuntimeError(f'{label} lost focus before navigation. Bring it forward and try again.')
    await DESKTOP['press_key']('l', ['cmd'])
    deadline = time.monotonic() + 1.5
    while not browser_address_is_focused(window):
        DESKTOP['check_control']()
        if DESKTOP['foreground_window']() != window or time.monotonic() >= deadline:
            raise RuntimeError(f'{label}’s address bar could not be verified as focused. Click it or press Cmd+L and try again.')
        time.sleep(0.02)
    DESKTOP['_require_input']()
    DESKTOP['type_unicode'](address)
    if not browser_address_is_focused(window):
        raise RuntimeError(f'{label}’s address bar lost focus before the address could be submitted.')
    await DESKTOP['press_key']('enter')
    return f'Submitted {hostname} in {label}. Use window_status or wait_for_title_contains to check the page.'


async def browser_navigate(url: str, browser: Literal['safari', 'chrome', 'edge', 'firefox'] | None = None,
                           new_tab: bool = False) -> str:
    """Open a web address in the frontmost browser (or the named browser) with Cmd+L, typing, and Return. No image needed."""
    return await browser_navigate_to(browser, url, new_tab)


async def safari_navigate(url: str, new_tab: bool = False) -> str:
    """Open a web address in the focused Safari window with Cmd+L, typing, and Return. No image needed."""
    return await browser_navigate_to('safari', url, new_tab, 'safari_navigate')


async def chrome_navigate(url: str, new_tab: bool = False) -> str:
    """Open a web address in the focused Chrome window with Cmd+L, typing, and Return. No image needed."""
    return await browser_navigate_to('chrome', url, new_tab, 'chrome_navigate')


async def edge_navigate(url: str, new_tab: bool = False) -> str:
    """Open a web address in the focused Edge window with Cmd+L, typing, and Return. No image needed."""
    return await browser_navigate_to('edge', url, new_tab, 'edge_navigate')


async def firefox_navigate(url: str, new_tab: bool = False) -> str:
    """Open a web address in the focused Firefox window with Cmd+L, typing, and Return. No image needed."""
    return await browser_navigate_to('firefox', url, new_tab, 'firefox_navigate')


async def new_tab() -> str:
    """Open a new tab in the frontmost browser with Cmd+T."""
    browser = require_browser(None, 'new_tab')
    await DESKTOP['press_key']('t', ['cmd'])
    return f'Opened a new tab in {browser_name(browser)}.'


async def switch_tab(direction: Literal['next', 'previous'] = 'next', index: int | None = None) -> str:
    """Switch tabs in the frontmost browser. Pass index 1–9 or direction next/previous."""
    browser = require_browser(None, 'switch_tab')
    if index is not None:
        if not 1 <= index <= 9:
            raise ValueError('Tab index must be 1 to 9.')
        await DESKTOP['press_key'](str(index), ['cmd'])
        return f'Switched to tab {index} in {browser_name(browser)}.'
    if direction == 'previous':
        await DESKTOP['press_key']('tab', ['ctrl', 'shift'])
    else:
        await DESKTOP['press_key']('tab', ['ctrl'])
    return f'Switched to the {direction} tab in {browser_name(browser)}.'


async def close_tab() -> str:
    """Close the current tab in the frontmost browser with Cmd+W. Use this to clean up pages you opened."""
    browser = require_browser(None, 'close_tab')
    await DESKTOP['press_key']('w', ['cmd'])
    return f'Closed the current tab in {browser_name(browser)}.'


async def browser_back() -> str:
    """Go back in the frontmost browser with Cmd+[."""
    browser = require_browser(None, 'browser_back')
    await DESKTOP['press_key']('[', ['cmd'])
    return f'Went back in {browser_name(browser)}.'


async def browser_forward() -> str:
    """Go forward in the frontmost browser with Cmd+]."""
    browser = require_browser(None, 'browser_forward')
    await DESKTOP['press_key'](']', ['cmd'])
    return f'Went forward in {browser_name(browser)}.'


async def browser_reload() -> str:
    """Reload the current page in the frontmost browser with Cmd+R."""
    browser = require_browser(None, 'browser_reload')
    await DESKTOP['press_key']('r', ['cmd'])
    return f'Reloaded the page in {browser_name(browser)}.'


async def close_window(title: str | None = None) -> str:
    """Close one window by exact title from list_windows, or the active window when title is omitted."""
    if title is None:
        handle = DESKTOP['foreground_window']()
        if not handle:
            raise RuntimeError('macOS has no active window.')
        name = DESKTOP['window_title'](handle) or '(untitled)'
    else:
        matches = [handle for handle, name in DESKTOP['visible_windows']()
                   if name.casefold() == title.strip().casefold()]
        if len(matches) != 1:
            raise ValueError(f'Found {len(matches)} windows titled {title!r}. Check list_windows for the exact title.')
        handle = matches[0]
        name = title
        DESKTOP['_raise_window'](handle, name)
    pid = DESKTOP['window_pid'](handle)
    if not pid:
        raise RuntimeError('That window no longer exists. Call list_windows again.')
    app = DESKTOP['AXUIElementCreateApplication'](pid)
    window = DESKTOP['_ax'](app, 'AXFocusedWindow') or DESKTOP['_ax'](app, 'AXMainWindow')
    if window is None:
        raise RuntimeError('Could not reach that window to close it. Observe again.')
    close = DESKTOP['_ax'](window, 'AXCloseButton')
    if close is None:
        raise RuntimeError('This window has no close button. Press Cmd+W or close it from its app.')
    DESKTOP['AXUIElementPerformAction'](close, 'AXPress')
    time.sleep(0.08)
    return f'Sent a close request to {name!r}. Check list_windows to verify that it closed.'


async def sleep(seconds: float) -> str:
    """Wait up to 30 seconds for a page or app to finish loading."""
    if not 0 <= seconds <= 30:
        raise ValueError('Use a wait between 0 and 30 seconds.')
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        DESKTOP['check_control']()
        time.sleep(min(0.05, max(0, deadline - time.monotonic())))
    return f'Waited {seconds:g} seconds.'


async def wait_for_title_contains(text: str, timeout_ms: int = 4000) -> str:
    """Poll up to 10 seconds until the active window title contains text. Use after navigation or opening a page."""
    query = text.strip().casefold()
    if not query:
        raise ValueError('Provide part of the expected window title.')
    if not 0 <= timeout_ms <= 10000:
        raise ValueError('Use timeout_ms between 0 and 10000.')
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        DESKTOP['check_control']()
        handle = DESKTOP['foreground_window']()
        title = DESKTOP['window_title'](handle) if handle else ''
        if query in title.casefold():
            DESKTOP['highlight'](handle)
            return f'Title matched: {title}. Observe the page before the next action.'
        if time.monotonic() >= deadline:
            return f'Did not find {text!r} in the active window title (current: {title or "(none)"}). Observe the screen before continuing.'
        time.sleep(0.1)


async def wait_for_text(text: str, timeout_ms: int = 5000) -> str:
    """Poll the active window for visible text using accessibility and OCR until found or timeout."""
    query = text.strip()
    if not 1 <= len(query) <= 100 or not query.isprintable():
        raise ValueError('Provide 1–100 printable characters of visible text.')
    if not 0 <= timeout_ms <= 15000:
        raise ValueError('Use timeout_ms between 0 and 15000.')
    needle = query.casefold()
    deadline = time.monotonic() + timeout_ms / 1000
    handle = DESKTOP['foreground_window']()
    if not handle:
        raise RuntimeError('macOS has no active window.')
    title = DESKTOP['window_title'](handle) or '(untitled)'
    while True:
        DESKTOP['check_control']()
        if DESKTOP['foreground_window']() != handle:
            raise RuntimeError('The active window changed while waiting. Observe again.')
        try:
            _, _, controls = DESKTOP['active_controls']()
            if any(needle in control.name.casefold() for control in controls):
                DESKTOP['highlight'](handle)
                return f'Found {query!r} in {title}. Check the controls or screenshot before the next action.'
        except (OSError, RuntimeError):
            pass
        if time.monotonic() >= deadline:
            try:
                bounds = DESKTOP['visible_bounds'](handle)
                with DESKTOP['grab_region'](bounds) as image:
                    screen = await DESKTOP['screen_text'].read(image)
                if needle in screen.casefold():
                    DESKTOP['highlight'](handle)
                    return f'Found {query!r} in {title}. Check the screenshot before the next action.'
            except (OSError, RuntimeError, TimeoutError):
                pass
            return f'Did not find {query!r} in {title} within {timeout_ms} ms. Observe the screen before continuing.'
        await asyncio.sleep(0.25)


TOOLS = (
    (browser_navigate, False),
    (safari_navigate, False),
    (chrome_navigate, False),
    (edge_navigate, False),
    (firefox_navigate, False),
    (new_tab, False),
    (switch_tab, False),
    (close_tab, False),
    (browser_back, False),
    (browser_forward, False),
    (browser_reload, False),
    (close_window, False),
    (sleep, False),
    (wait_for_title_contains, True),
    (wait_for_text, True),
)


def register(server, desktop_api) -> None:
    """Register these tools on the shared MCP server using the connector helpers."""
    global DESKTOP
    DESKTOP = desktop_api
    requires_control = desktop_api['requires_control']
    changes_desktop = desktop_api['changes_desktop']
    for function, read_only in TOOLS:
        if read_only:
            wrapped = requires_control(function)
            server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))(wrapped)
        else:
            wrapped = requires_control(changes_desktop(function))
            server.tool()(wrapped)
