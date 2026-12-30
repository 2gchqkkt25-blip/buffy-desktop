"""File helpers for the Buffy Desktop file tools."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import shutil

LIST_LIMIT = 200


def _path(value: str) -> Path:
    text = value.strip()
    if not text:
        raise ValueError('Provide a file or folder path.')
    return Path(os.path.expandvars(text)).expanduser().resolve()


def list_files(value: str) -> str:
    path = _path(value)
    if not path.exists():
        raise ValueError(f'Path does not exist: {path}')
    if not path.is_dir():
        raise ValueError(f'Not a folder: {path}')
    entries = sorted(path.iterdir(), key=lambda item: (not item.is_dir(), item.name.casefold()))
    lines = [f'{item.name}{os.sep if item.is_dir() else ""}' for item in entries[:LIST_LIMIT]]
    if len(entries) > LIST_LIMIT:
        lines.append(f'... and {len(entries) - LIST_LIMIT} more')
    return '\n'.join(lines) or f'{path} is empty.'


def _target(source: Path, destination: str) -> Path:
    target = _path(destination)
    if target.is_dir():
        target = target / source.name
    if target.exists():
        raise ValueError(f'Destination already exists: {target}')
    return target


def copy_file(source: str, destination: str) -> str:
    src = _path(source)
    if not src.is_file():
        raise ValueError(f'File does not exist: {src}')
    target = _target(src, destination)
    shutil.copy2(src, target)
    return f'Copied to {target}.'


def move_file(source: str, destination: str) -> str:
    src = _path(source)
    if not src.exists():
        raise ValueError(f'Path does not exist: {src}')
    target = _target(src, destination)
    shutil.move(str(src), str(target))
    return f'Moved to {target}.'


def rename_file(path: str, new_name: str) -> str:
    src = _path(path)
    if not src.exists():
        raise ValueError(f'Path does not exist: {src}')
    name = new_name.strip()
    if not name or any(char in name for char in '\\/:*?"<>|'):
        raise ValueError('Provide one file name without path characters.')
    target = src.with_name(name)
    if target.exists():
        raise ValueError(f'Destination already exists: {target}')
    src.rename(target)
    return f'Renamed to {target.name}.'


class _SHFILEOPSTRUCTW(ct.Structure):
    _fields_ = [('hwnd', wt.HWND), ('wFunc', wt.UINT), ('pFrom', wt.LPCWSTR),
                ('pTo', wt.LPCWSTR), ('fFlags', ct.c_ushort), ('fAnyOperationsAborted', wt.BOOL),
                ('hNameMappings', wt.LPVOID), ('lpszProgressTitle', wt.LPCWSTR)]


def delete_file(path: str) -> str:
    """Send one file or folder to the Recycle Bin so the user can restore it."""
    target = _path(path)
    if not target.exists():
        raise ValueError(f'Path does not exist: {target}')
    if target == Path(target.anchor) or target == Path.home():
        raise ValueError('Refusing to delete a drive or the user profile folder.')
    # FO_DELETE=3, FOF_ALLOWUNDO=0x40, FOF_NOCONFIRMATION=0x10, FOF_SILENT=0x04
    result = ct.windll.shell32.SHFileOperationW(ct.byref(_SHFILEOPSTRUCTW(
        None, 3, str(target) + '\0', None, 0x0040 | 0x0010 | 0x0004, False, None, None)))
    if result != 0:
        raise RuntimeError(f'Windows could not recycle {target} (code {result}).')
    return f'Sent {target} to the Recycle Bin.'


def make_folder(path: str) -> str:
    target = _path(path)
    if target.exists():
        raise ValueError(f'Path already exists: {target}')
    target.mkdir(parents=True)
    return f'Created folder {target}.'
