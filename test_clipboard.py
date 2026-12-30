"""Tests for clipboard_state module (multi-window handoff).

Runs on Linux/macOS/Windows with no Win32 imports.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from clipboard_state import ClipboardState


def test_store_and_consume():
    cb = ClipboardState()
    cb.store('hello', 'test_tool')
    text = cb.consume()
    assert text == 'hello'
    # Second consume returns None (consumed).
    assert cb.consume() is None


def test_peek_does_not_consume():
    cb = ClipboardState()
    cb.store('world', 'test_tool')
    text, written_at, source = cb.peek()
    assert text == 'world'
    assert source == 'test_tool'
    assert written_at is not None
    # Peek again — still there.
    text2, _, _ = cb.peek()
    assert text2 == 'world'


def test_clear():
    cb = ClipboardState()
    cb.store('temp', 'test_tool')
    cb.clear()
    text, _, _ = cb.peek()
    assert text is None


def test_age_seconds():
    cb = ClipboardState()
    assert cb.age_seconds is None
    cb.store('x', 'test_tool')
    time.sleep(0.05)
    age = cb.age_seconds
    assert 0.04 <= age <= 0.15, f'age={age}'


def test_concurrency():
    """Two threads can store/consume without data loss."""
    cb = ClipboardState()
    errors = []

    def writer(n: int):
        try:
            for i in range(50):
                cb.store(f'thread{n}-{i}', 'writer')
                time.sleep(0.001)
        except Exception as e:
            errors.append(e)

    def reader():
        try:
            for _ in range(50):
                cb.consume()
                time.sleep(0.001)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(2)]
    threads.append(threading.Thread(target=reader))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors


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
