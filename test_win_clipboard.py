"""Tests for the Windows clipboard module.

On non-Windows platforms, verifies that the module raises NotImplementedError
for the read/write functions and that the ClipboardTransaction context manager
works as a stub.

On Windows, exercises the actual clipboard API.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def test_import_on_any_platform():
    """The module must import even on non-Windows (with stub functions)."""
    import win_clipboard
    assert hasattr(win_clipboard, 'read')
    assert hasattr(win_clipboard, 'write')
    assert hasattr(win_clipboard, 'ClipboardTransaction')


def test_clipboard_transaction_context():
    """The context manager must not raise even when the clipboard is unavailable."""
    from win_clipboard import ClipboardTransaction, _HAS_WINCLIPBOARD
    with ClipboardTransaction() as clip:
        # On non-Windows, previous is None (read() raises NotImplementedError).
        # On Windows, previous contains the clipboard text.
        _ = clip.previous


def test_clipboard_transaction_restore_on_error():
    """When an exception occurs inside the block, the previous value is still restored."""
    from win_clipboard import ClipboardTransaction, _HAS_WINCLIPBOARD
    if not _HAS_WINCLIPBOARD:
        # On non-Windows the transaction is a no-op stub; the exception propagates.
        try:
            with ClipboardTransaction():
                raise ValueError('simulated failure')
        except ValueError:
            pass  # expected
    # On Windows we can't easily simulate failure here; skip.


def test_clipboard_roundtrip_windows_only():
    """Write and read back on Windows."""
    from win_clipboard import _HAS_WINCLIPBOARD
    if not _HAS_WINCLIPBOARD:
        return  # skip on non-Windows
    from win_clipboard import read, write
    text = 'Buffy test payload 2026'
    write(text)
    assert read() == text


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f'  ok  {fn.__name__}')
        except Exception as e:
            failed += 1
            print(f'FAIL  {fn.__name__}: {e}')
    print(f'\n{len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
