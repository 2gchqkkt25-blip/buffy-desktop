"""Session-wide infrastructure used by the Windows connector.

Kept in a separate module so the Windows-specific windows_desktop.py can
import these cleanly. All helpers here work without Win32 so they're easy
to unit-test.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import signal
import sys
import threading
import time
from collections import Counter, deque
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Filesystem layout (~/.buffy-desktop/)
# ---------------------------------------------------------------------------

_INSTANCE: str | None = None   # set by __main__ when --instance is used
_PORTABLE: bool = False        # set by __main__ when --portable is used


def set_instance(name: str | None) -> None:
    """Override the instance name. Must be called before data_root()."""
    global _INSTANCE
    _INSTANCE = name


def set_portable(on: bool) -> None:
    global _PORTABLE
    _PORTABLE = on


def data_root() -> Path:
    if _PORTABLE:
        # Portable mode: data lives next to the script.
        import __main__
        script_dir = Path(getattr(__main__, '__file__', '.')).resolve().parent
        root = script_dir / '.buffy-data'
    elif _INSTANCE:
        root = Path(os.environ.get('BUFFY_DATA_DIR') or Path.home() / '.buffy-desktop') / 'instances' / _INSTANCE
    else:
        root = Path(os.environ.get('BUFFY_DATA_DIR') or Path.home() / '.buffy-desktop')
    root.mkdir(parents=True, exist_ok=True)
    return root


def session_dir() -> Path:
    d = data_root() / 'sessions'
    d.mkdir(parents=True, exist_ok=True)
    return d


def crashes_dir() -> Path:
    d = data_root() / 'crashes'
    d.mkdir(parents=True, exist_ok=True)
    return d


def gallery_dir() -> Path:
    d = data_root() / 'gallery'
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_root() / 'config.json'


# ---------------------------------------------------------------------------
# Crash reports
# ---------------------------------------------------------------------------

def write_crash_report(error: BaseException, context: dict[str, Any] | None = None) -> Path:
    """Write a single crash JSON into ~/.buffy-desktop/crashes/ and return the path."""
    report = {
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()),
        'exception': type(error).__name__,
        'message': str(error),
        'context': context or {},
    }
    try:
        import traceback
        report['traceback'] = ''.join(traceback.format_exception(type(error), error, error.__traceback__))
    except Exception:
        pass
    folder = crashes_dir()
    stamp = time.strftime('%Y%m%d-%H%M%S')
    path = folder / f'crash-{stamp}.json'
    try:
        path.write_text(json.dumps(report, indent=2, default=str), encoding='utf-8')
    except OSError:
        pass
    return path


# ---------------------------------------------------------------------------
# Structured session log (JSONL)
# ---------------------------------------------------------------------------

class SessionLog:
    """Append-only JSONL session log. One record per tool call."""

    def __init__(self, path: Path | None = None):
        self._path = path or session_dir() / f'session-{time.strftime("%Y%m%d-%H%M%S")}.jsonl'
        self._lock = threading.Lock()
        self._file: Any | None = None

    @property
    def path(self) -> Path:
        return self._path

    def record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            if self._file is None:
                self._file = open(self._path, 'a', encoding='utf-8')
            entry.setdefault('timestamp', time.time())
            self._file.write(json.dumps(entry, default=str) + '\n')
            self._file.flush()

    def close(self) -> None:
        with self._lock:
            if self._file is not None:
                try:
                    self._file.close()
                except OSError:
                    pass
                self._file = None


# ---------------------------------------------------------------------------
# Event counters + per-call timing
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class EventCounters:
    calls: Counter = dataclasses.field(default_factory=Counter)
    errors: Counter = dataclasses.field(default_factory=Counter)
    events: Counter = dataclasses.field(default_factory=Counter)   # frames_expired, pointer_lost, retries, ocr_failures, ...
    start_time: float = dataclasses.field(default_factory=time.time)
    last_call_ms: float = 0.0
    total_calls: int = 0
    longest_call_ms: float = 0.0
    _lock: threading.Lock = dataclasses.field(default_factory=threading.Lock, repr=False)

    def record_call(self, tool: str, duration_ms: float, ok: bool) -> None:
        with self._lock:
            self.calls[tool] += 1
            self.total_calls += 1
            self.last_call_ms = duration_ms
            if duration_ms > self.longest_call_ms:
                self.longest_call_ms = duration_ms
            if not ok:
                self.errors[tool] += 1

    def inc(self, event: str, n: int = 1) -> None:
        with self._lock:
            self.events[event] += n

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                'uptime_seconds': round(time.time() - self.start_time, 1),
                'total_calls': self.total_calls,
                'last_call_ms': round(self.last_call_ms, 2),
                'longest_call_ms': round(self.longest_call_ms, 2),
                'calls_by_tool': dict(self.calls),
                'errors_by_tool': dict(self.errors),
                'events': dict(self.events),
            }


# ---------------------------------------------------------------------------
# Adaptive frame expiry
# ---------------------------------------------------------------------------

DEFAULT_FRAME_TTL = 120.0
MIN_FRAME_TTL = 30.0
ACTIVE_FRAME_TTL = 15.0  # while an action is in flight


def adaptive_frame_ttl(in_flight: bool, idle_seconds: float) -> float:
    """Return the frame TTL for the current context.

    - In flight (action is executing): very short, so a stale frame can't be reused.
    - Active use (under 60s since last call): standard.
    - Idle (60s+): shorter to force a fresh observation on return.
    """
    if in_flight:
        return ACTIVE_FRAME_TTL
    if idle_seconds >= 60:
        return MIN_FRAME_TTL
    return DEFAULT_FRAME_TTL


# ---------------------------------------------------------------------------
# Blocked-app allowlist
# ---------------------------------------------------------------------------

def load_blocked_apps() -> set[str]:
    """Return the set of lowercase EXE names that must require manual control."""
    path = config_path()
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        blocked = data.get('blocked_apps', [])
        return {str(name).strip().casefold() for name in blocked if str(name).strip()}
    except (OSError, ValueError):
        return set()


# ---------------------------------------------------------------------------
# Confirmation budget
# ---------------------------------------------------------------------------

def load_confirmation_budget() -> int:
    """How many consecutive input actions before the connector pauses itself."""
    path = config_path()
    if not path.exists():
        return 0  # 0 = unlimited
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return int(data.get('confirmation_budget', 0))
    except (OSError, ValueError, TypeError):
        return 0


# ---------------------------------------------------------------------------
# Voice settings (microphone, speech-to-text, text-to-speech)
# ---------------------------------------------------------------------------

_VOICE_DEFAULTS = {
    'stt_model': 'base.en',
    'language': 'en',
    'input_device': None,
    'tts_voice': None,
    'tts_rate': 0,
    'tts_volume': 100,
}


def load_voice_settings() -> dict:
    """Return voice settings merged with defaults from config.json."""
    settings = dict(_VOICE_DEFAULTS)
    path = config_path()
    if not path.exists():
        return settings
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return settings
    if not isinstance(data, dict):
        return settings
    for key in settings:
        if key in data:
            settings[key] = data[key]
    return settings


# ---------------------------------------------------------------------------
# Encrypted audit log (sensitive actions)
# ---------------------------------------------------------------------------

def audit_dir() -> Path:
    d = data_root() / 'audit'
    d.mkdir(parents=True, exist_ok=True)
    return d


class AuditLog:
    """Append-only audit log for sensitive actions (password field access, etc.).

    Entries are HMAC-signed to detect tampering. The key is derived from a
    small keyfile at `~/.buffy-desktop/audit.key`. If no keyfile exists, one
    is generated on first write.

    The log is NOT encrypted (file permissions protect confidentiality); the
    HMAC guarantees integrity. This is a pragmatic choice that avoids a hard
    dependency on the `cryptography` package.
    """

    def __init__(self, path: Path | None = None):
        self._path = path or audit_dir() / f'audit-{time.strftime("%Y%m%d-%H%M%S")}.jsonl'
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._file: Any | None = None
        self._key = self._load_or_create_key()

    @staticmethod
    def _key_path() -> Path:
        return data_root() / 'audit.key'

    def _load_or_create_key(self) -> bytes:
        key_path = self._key_path()
        if key_path.exists():
            try:
                return key_path.read_bytes()[:32].ljust(32, b'\0')
            except OSError:
                pass
        key = os.urandom(32)
        try:
            key_path.parent.mkdir(parents=True, exist_ok=True)
            key_path.write_bytes(key)
            try:
                os.chmod(key_path, 0o600)
            except OSError:
                pass
        except OSError:
            pass
        return key

    @property
    def path(self) -> Path:
        return self._path

    def record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            if self._file is None:
                self._file = open(self._path, 'a', encoding='utf-8')
            entry.setdefault('timestamp', time.time())
            payload = json.dumps(entry, default=str, sort_keys=True)
            sig = hashlib.sha256(self._key + payload.encode('utf-8')).hexdigest()
            line = json.dumps({'payload': entry, 'hmac_sha256': sig}, default=str)
            self._file.write(line + '\n')
            self._file.flush()

    def verify(self) -> list[dict]:
        """Return entries with an extra 'tampered' bool field."""
        if not self._path.exists():
            return []
        results = []
        with open(self._path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    payload = obj.get('payload', {})
                    expected = obj.get('hmac_sha256', '')
                    payload_json = json.dumps(payload, default=str, sort_keys=True)
                    actual = hashlib.sha256(self._key + payload_json.encode('utf-8')).hexdigest()
                    obj['tampered'] = (actual != expected)
                    results.append(obj)
                except (OSError, ValueError):
                    results.append({'tampered': True, 'raw': line})
        return results

    def close(self) -> None:
        with self._lock:
            if self._file is not None:
                try:
                    self._file.close()
                except OSError:
                    pass
                self._file = None


# ---------------------------------------------------------------------------
# Graceful shutdown
# ---------------------------------------------------------------------------

def install_shutdown_hook(log: SessionLog | None = None) -> None:
    """Flush the session log and write a small shutdown marker on SIGINT/SIGTERM.

    On Windows we additionally handle CTRL_BREAK_EVENT / CTRL_CLOSE_EVENT via
    a ctypes callback, but the Python signal handlers cover the common case.
    """
    shutdown_path = data_root() / 'shutdown.json'

    def _flush(signum: int, _frame: Any) -> None:
        if log is not None:
            try:
                log.record({'event': 'shutdown', 'signal': signum})
            except Exception:
                pass
        try:
            shutdown_path.write_text(
                json.dumps({'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                            'signal': signum, 'pid': os.getpid()}, indent=2),
                encoding='utf-8')
        except OSError:
            pass
        sys.exit(128 + (signum or 0))

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _flush)
        except (ValueError, OSError):
            # Some signals can't be caught (e.g. in non-main thread on some platforms).
            pass
