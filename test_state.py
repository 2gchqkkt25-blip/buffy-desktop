"""Tests for the infrastructure added in desktop_state.py.

Runs on Linux/macOS/Windows with no Win32 imports.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

# Make the package root importable.
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ['BUFFY_DATA_DIR'] = tempfile.mkdtemp(prefix='buffy-test-')

from desktop_state import (
    data_root,
    session_dir,
    crashes_dir,
    gallery_dir,
    config_path,
    write_crash_report,
    SessionLog,
    EventCounters,
    adaptive_frame_ttl,
    load_blocked_apps,
    load_confirmation_budget,
    DEFAULT_FRAME_TTL,
    MIN_FRAME_TTL,
    ACTIVE_FRAME_TTL,
)


def test_data_root_creates_directory():
    root = data_root()
    assert root.exists() and root.is_dir()


def test_subdirs_exist():
    assert session_dir().exists()
    assert crashes_dir().exists()
    assert gallery_dir().exists()


def test_crash_report_writes_file():
    try:
        raise ValueError('demo failure')
    except ValueError as e:
        path = write_crash_report(e, context={'tool': 'click', 'step': 3})
    assert path.exists()
    report = json.loads(path.read_text())
    assert report['exception'] == 'ValueError'
    assert report['message'] == 'demo failure'
    assert report['context'] == {'tool': 'click', 'step': 3}
    assert 'traceback' in report


def test_crash_report_no_traceback_on_bad_exception():
    # An exception with no useful traceback shouldn't break reporting.
    path = write_crash_report(RuntimeError('plain'))
    assert path.exists()


def test_session_log_append():
    log = SessionLog(path=session_dir() / 'test-log.jsonl')
    try:
        log.record({'event': 'start'})
        log.record({'event': 'tool', 'tool': 'click', 'ok': True})
        log.record({'event': 'tool', 'tool': 'click', 'ok': False})
        lines = log.path.read_text().strip().split('\n')
        assert len(lines) == 3
        assert json.loads(lines[0])['event'] == 'start'
        assert json.loads(lines[2])['ok'] is False
    finally:
        log.close()


def test_session_log_close_is_idempotent():
    log = SessionLog(path=session_dir() / 'test-close.jsonl')
    log.record({'x': 1})
    log.close()
    log.close()  # second call must not raise


def test_event_counters_basic():
    c = EventCounters()
    c.record_call('click', 42.0, True)
    c.record_call('click', 120.0, False)
    c.record_call('drag', 30.0, True)
    c.inc('frames_expired', 2)
    c.inc('ocr_failures')
    snap = c.snapshot()
    assert snap['total_calls'] == 3
    assert snap['calls_by_tool'] == {'click': 2, 'drag': 1}
    assert snap['errors_by_tool'] == {'click': 1}
    assert snap['events'] == {'frames_expired': 2, 'ocr_failures': 1}
    assert snap['last_call_ms'] == 30.0
    assert snap['longest_call_ms'] == 120.0


def test_event_counters_lock_is_reentrant_safe():
    """Two threads can call record_call without raising."""
    import threading
    c = EventCounters()
    errors = []

    def worker():
        try:
            for i in range(100):
                c.record_call('click', i * 0.1, ok=(i % 5 != 0))
                c.inc('frames_expired')
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    snap = c.snapshot()
    assert snap['total_calls'] == 400


def test_adaptive_ttl_in_flight():
    assert adaptive_frame_ttl(True, 0) == ACTIVE_FRAME_TTL
    assert adaptive_frame_ttl(True, 120) == ACTIVE_FRAME_TTL


def test_adaptive_ttl_idle():
    assert adaptive_frame_ttl(False, 120) == MIN_FRAME_TTL


def test_adaptive_ttl_active():
    assert adaptive_frame_ttl(False, 30) == DEFAULT_FRAME_TTL


def test_load_blocked_apps_empty_when_no_config():
    # config_path exists but is empty / absent
    if config_path().exists():
        config_path().unlink()
    assert load_blocked_apps() == set()


def test_load_blocked_apps_reads_config():
    config_path().write_text(json.dumps({
        'blocked_apps': ['banking-app.exe', '  KeePass.exe  ', ''],
        'confirmation_budget': 5,
    }))
    try:
        blocked = load_blocked_apps()
        assert blocked == {'banking-app.exe', 'keepass.exe'}
    finally:
        config_path().unlink(missing_ok=True)


def test_load_blocked_apps_ignores_bad_json():
    config_path().write_text('{not json')
    try:
        assert load_blocked_apps() == set()
    finally:
        config_path().unlink(missing_ok=True)


def test_load_confirmation_budget_default():
    if config_path().exists():
        config_path().unlink()
    assert load_confirmation_budget() == 0


def test_load_confirmation_budget_reads_config():
    config_path().write_text(json.dumps({'confirmation_budget': 3}))
    try:
        assert load_confirmation_budget() == 3
    finally:
        config_path().unlink(missing_ok=True)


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
