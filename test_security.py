"""Tests for security features: encrypted audit log and bearer token state.

Runs on Linux/macOS/Windows with no Win32 imports.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ['BUFFY_DATA_DIR'] = tempfile.mkdtemp(prefix='buffy-test-')

from desktop_state import (
    data_root, AuditLog, set_instance, set_portable,
)
from pathlib import Path

# Import bearer state from serve_http without starting uvicorn.
sys.path.insert(0, str(Path(__file__).resolve().parent))


# Stub out the windows_desktop import that serve_http needs.
import types
mock_wd = types.ModuleType('windows_desktop')
mock_wd.RELEASE = '2.0.2'
mock_wd.server = types.SimpleNamespace(
    settings=types.SimpleNamespace(transport_security=None),
    streamable_http_app=lambda: None,
)
class _FakeCounters:
    def snapshot(self):
        return {'uptime_seconds': 0, 'total_calls': 0, 'last_call_ms': 0,
                'longest_call_ms': 0, 'errors_by_tool': {}}
mock_wd._counters = _FakeCounters()
sys.modules['windows_desktop'] = mock_wd

from serve_http import BearerState


# ---------------------------------------------------------------------------
# AuditLog
# ---------------------------------------------------------------------------

def _unique_audit_path(name: str) -> Path:
    return data_root() / 'audit' / f'test-{name}.jsonl'


def test_audit_log_create_and_record():
    log = AuditLog(path=_unique_audit_path('create'))
    log.record({'event': 'test', 'user': 'alice'})
    log.close()
    assert log.path.exists()
    content = log.path.read_text()
    assert 'test' in content


def test_audit_log_verify_clean():
    log = AuditLog(path=_unique_audit_path('clean'))
    log.record({'event': 'ok', 'n': 1})
    log.record({'event': 'ok', 'n': 2})
    entries = log.verify()
    assert len(entries) == 2
    assert all(not e.get('tampered') for e in entries)
    log.close()


def test_audit_log_verify_tampered():
    log = AuditLog(path=_unique_audit_path('tampered'))
    log.record({'event': 'ok', 'n': 1})
    log.record({'event': 'ok', 'n': 2})
    log.close()
    # Tamper with the second line.
    text = log.path.read_text()
    lines = text.strip().split('\n')
    obj = json.loads(lines[1])
    obj['payload']['n'] = 999
    lines[1] = json.dumps(obj)
    log.path.write_text('\n'.join(lines) + '\n')
    # Re-open and verify.
    log2 = AuditLog(path=log.path)
    entries = log2.verify()
    assert len(entries) == 2
    assert not entries[0].get('tampered')
    assert entries[1].get('tampered')
    log2.close()


def test_audit_log_key_persistence():
    log1 = AuditLog(path=_unique_audit_path('persist'))
    log1.record({'event': 'x'})
    key1 = log1._key
    log1.close()
    # New AuditLog should pick up the same key.
    log2 = AuditLog(path=log1.path)
    assert log2._key == key1
    entries = log2.verify()
    assert len(entries) == 1
    assert not entries[0].get('tampered')
    log2.close()


def test_audit_log_key_file_permissions():
    log = AuditLog(path=_unique_audit_path('perms'))
    log.record({'event': 'x'})
    log.close()
    key_path = log._key_path()
    if key_path.exists():
        import stat
        mode = key_path.stat().st_mode & 0o777
        assert mode == 0o600, f'Expected 0o600, got {oct(mode)}'


# ---------------------------------------------------------------------------
# BearerState
# ---------------------------------------------------------------------------

def test_bearer_state_valid_token():
    state = BearerState('a' * 64)
    assert state.is_valid(f'Bearer {"a" * 64}'.encode('ascii'))


def test_bearer_state_invalid_token():
    state = BearerState('a' * 64)
    assert not state.is_valid(f'Bearer {"b" * 64}'.encode('ascii'))


def test_bearer_state_wrong_scheme():
    state = BearerState('a' * 64)
    assert not state.is_valid(b'Token ' + b'a' * 64)


def test_bearer_state_rotate():
    state = BearerState('a' * 64)
    assert state.is_valid(f'Bearer {"a" * 64}'.encode('ascii'))
    new = state.rotate()
    assert new != 'a' * 64
    assert not state.is_valid(f'Bearer {"a" * 64}'.encode('ascii'))
    assert state.is_valid(f'Bearer {new}'.encode('ascii'))


def test_bearer_state_ttl_no_expiry():
    state = BearerState('a' * 64, ttl_seconds=0)
    assert state.remaining_seconds == 0.0
    assert state.is_valid(f'Bearer {"a" * 64}'.encode('ascii'))


def test_bearer_state_ttl_expired():
    state = BearerState('a' * 64, ttl_seconds=0)
    # Force expiry by manipulating internal state.
    state._ttl = 1
    state._born_at = __import__('time').time() - 2
    assert not state.is_valid(f'Bearer {"a" * 64}'.encode('ascii'))
    assert state.remaining_seconds == 0.0


def test_bearer_state_ttl_fresh():
    state = BearerState('a' * 64, ttl_seconds=60)
    assert state.remaining_seconds > 50
    assert state.is_valid(f'Bearer {"a" * 64}'.encode('ascii'))


def test_bearer_state_client_allowlist_none():
    state = BearerState('a' * 64)
    assert state.client_allowed(None)
    assert state.client_allowed('anything')


def test_bearer_state_client_allowlist_restricted():
    state = BearerState('a' * 64, allowed_clients={'app-a', 'app-b'})
    assert state.client_allowed('app-a')
    assert state.client_allowed('app-b')
    assert not state.client_allowed('app-c')
    assert not state.client_allowed(None)
    assert not state.client_allowed('')


# ---------------------------------------------------------------------------
# Instance / portable mode
# ---------------------------------------------------------------------------

def test_instance_mode():
    set_instance('test-inst')
    root = data_root()
    assert 'instances' in str(root)
    assert 'test-inst' in str(root)
    set_instance(None)  # reset


def test_portable_mode():
    set_portable(True)
    root = data_root()
    assert '.buffy-data' in str(root)
    set_portable(False)  # reset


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
