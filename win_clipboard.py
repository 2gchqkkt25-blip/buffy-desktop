"""Windows clipboard integration via ctypes.

Provides synchronous read/write of Unicode text on the clipboard, plus a
context manager that preserves and restores the previous clipboard contents.

On non-Windows platforms, read/write raise NotImplementedError and
ClipboardTransaction is a no-op stub so the rest of the connector can still
import this module.
"""
from __future__ import annotations

import ctypes as ct
import time

try:
    from ctypes import wintypes as wt
    CF_TEXT = 1
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    # user32
    user32 = ct.WinDLL('user32', use_last_error=True)
    user32.OpenClipboard.argtypes = [wt.HWND]
    user32.OpenClipboard.restype = wt.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wt.BOOL
    user32.GetClipboardData.argtypes = [wt.UINT]
    user32.GetClipboardData.restype = wt.HANDLE
    user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    user32.SetClipboardData.restype = wt.HANDLE
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wt.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wt.UINT]
    user32.IsClipboardFormatAvailable.restype = wt.BOOL

    # kernel32
    kernel32 = ct.WinDLL('kernel32', use_last_error=True)
    kernel32.GlobalAlloc.argtypes = [wt.UINT, ct.c_size_t]
    kernel32.GlobalAlloc.restype = wt.HANDLE
    kernel32.GlobalLock.argtypes = [wt.HANDLE]
    kernel32.GlobalLock.restype = ct.c_void_p
    kernel32.GlobalUnlock.argtypes = [wt.HANDLE]
    kernel32.GlobalUnlock.restype = wt.BOOL
    kernel32.GlobalFree.argtypes = [wt.HANDLE]
    kernel32.GlobalFree.restype = wt.HANDLE
    kernel32.GlobalSize.argtypes = [wt.HANDLE]
    kernel32.GlobalSize.restype = ct.c_size_t

    _HAS_WINCLIPBOARD = True
except (AttributeError, OSError):
    # Non-Windows platform: stubs only.
    _HAS_WINCLIPBOARD = False


def read(timeout_ms: int = 2000) -> str:
    """Read the clipboard as Unicode text. Returns '' when unavailable."""
    if not _HAS_WINCLIPBOARD:
        raise NotImplementedError('Clipboard tools require Windows.')
    deadline = time.monotonic() + timeout_ms / 1000.0
    while True:
        if not user32.OpenClipboard(0):
            if time.monotonic() >= deadline:
                raise OSError('Another app is holding the clipboard.')
            time.sleep(0.02)
            continue
        break
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            if user32.IsClipboardFormatAvailable(CF_TEXT):
                handle = user32.GetClipboardData(CF_TEXT)
                if not handle:
                    return ''
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return ''
                try:
                    size = kernel32.GlobalSize(handle)
                    raw = ct.string_at(ptr, size)
                    # CF_TEXT is null-terminated ANSI; decode loosely.
                    return raw.rstrip(b'\x00').decode('ascii', errors='replace')
                finally:
                    kernel32.GlobalUnlock(handle)
            return ''
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ''
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ''
        try:
            size = kernel32.GlobalSize(handle)
            raw = ct.string_at(ptr, size)
            # Null-terminated UTF-16LE
            if raw.endswith(b'\x00\x00'):
                raw = raw[:-2]
            return raw.decode('utf-16-le', errors='replace')
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def write(text: str, timeout_ms: int = 2000) -> int:
    """Place `text` on the clipboard as CF_UNICODETEXT. Returns len(text)."""
    if not _HAS_WINCLIPBOARD:
        raise NotImplementedError('Clipboard tools require Windows.')
    encoded = text.encode('utf-16-le') + b'\x00\x00'
    deadline = time.monotonic() + timeout_ms / 1000.0
    while True:
        if not user32.OpenClipboard(0):
            if time.monotonic() >= deadline:
                raise OSError('Another app is holding the clipboard.')
            time.sleep(0.02)
            continue
        break
    try:
        if not user32.EmptyClipboard():
            raise OSError('Failed to empty clipboard.')
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not handle:
            raise OSError('Failed to allocate clipboard memory.')
        try:
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                raise OSError('Failed to lock clipboard memory.')
            try:
                ct.memmove(ptr, encoded, len(encoded))
            finally:
                kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                raise OSError('Failed to set clipboard data.')
            # SetClipboardData transfers ownership of the handle to the OS.
            # Do NOT free it.
        except Exception:
            kernel32.GlobalFree(handle)
            raise
    finally:
        user32.CloseClipboard()
    return len(text)


class ClipboardTransaction:
    """Context manager that preserves the previous clipboard and restores it on exit.

    Usage:
        with ClipboardTransaction() as clip:
            previous = clip.read()
            clip.write('replacement')
            # ... do work ...
        # previous clipboard is restored automatically
    """

    def __init__(self):
        self._previous: str | None = None
        self._restored = False

    def __enter__(self) -> 'ClipboardTransaction':
        try:
            self._previous = read(timeout_ms=1500)
        except (OSError, NotImplementedError):
            self._previous = None
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._restored:
            return
        if self._previous is not None:
            try:
                write(self._previous, timeout_ms=2000)
                self._restored = True
            except (OSError, NotImplementedError):
                # Best effort: we tried.
                pass

    def read(self) -> str:
        return read()

    def write(self, text: str) -> int:
        return write(text)

    @property
    def previous(self) -> str | None:
        return self._previous
