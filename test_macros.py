"""Tests for the macro recording and replay system.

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

from desktop_state import data_root
from macros import (
    Recorder, Macro, MacroStep, save_macro, load_macro, list_macros,
    delete_macro, resolve_step, relative_to_absolute, drift_ok,
)


def test_save_and_load_roundtrip():
    root = data_root()
    m = Macro(name='test-macro', description='a test', steps=[
        MacroStep(tool='click', args=[100, 200], kwargs={}, target_label='Submit',
                  relative_coords=(0.5, 0.5), frame_bounds=(0, 0, 800, 600)),
        MacroStep(tool='type_text', args=(), kwargs={'text': '[redacted]'}),
    ], parameter_keys=['text'])
    path = save_macro(root, m)
    assert path.exists()
    loaded = load_macro(root, 'test-macro')
    assert loaded.name == 'test-macro'
    assert loaded.version == 1
    assert len(loaded.steps) == 2
    assert loaded.steps[0].tool == 'click'
    assert tuple(loaded.steps[0].relative_coords) == (0.5, 0.5)
    assert loaded.parameter_keys == ['text']


def test_list_macros():
    root = data_root()
    save_macro(root, Macro(name='alpha', steps=[MacroStep(tool='click', args=[1, 2])]))
    save_macro(root, Macro(name='beta', steps=[MacroStep(tool='click', args=[1, 2]),
                                               MacroStep(tool='click', args=[3, 4])]))
    entries = list_macros(root)
    names = [e['name'] for e in entries]
    assert 'alpha' in names
    assert 'beta' in names
    beta = next(e for e in entries if e['name'] == 'beta')
    assert beta['steps'] == 2


def test_delete_macro():
    root = data_root()
    save_macro(root, Macro(name='to-delete', steps=[MacroStep(tool='click', args=[1, 2])]))
    assert delete_macro(root, 'to-delete')
    assert not delete_macro(root, 'nonexistent')
    # Should not appear in list anymore.
    names = [e['name'] for e in list_macros(root)]
    assert 'to-delete' not in names


def test_load_missing_raises():
    root = data_root()
    try:
        load_macro(root, 'does-not-exist')
    except FileNotFoundError:
        return
    raise AssertionError('Expected FileNotFoundError')


def test_recorder_records_steps():
    rec = Recorder(name='live-test', description='testing')
    rec.record_step('click', args=[10, 20], kwargs={}, target_label='OK',
                    relative_coords=(0.1, 0.2), frame_bounds=(0, 0, 100, 100))
    rec.record_step('type_text', args=(), kwargs={'text': 'hello'})
    rec.record_step('press_key', args=(), kwargs={'key': 'enter'})
    macro = rec.stop()
    assert len(macro.steps) == 3
    assert macro.steps[0].tool == 'click'
    assert macro.steps[0].target_label == 'OK'
    assert macro.steps[1].kwargs['text'] == '[redacted]'
    assert 'text' in macro.parameter_keys


def test_recorder_stops_recording():
    rec = Recorder(name='stop-test')
    rec.record_step('click', args=[1, 2], kwargs={})
    rec.stop()
    rec.record_step('click', args=[3, 4], kwargs={})  # should be ignored
    assert len(rec.macro.steps) == 1


def test_resolve_step_with_values():
    step = MacroStep(tool='type_text', args=(), kwargs={'text': '[redacted]'})
    tool, args, kwargs = resolve_step(step, {'text': 'actual-value'})
    assert tool == 'type_text'
    assert kwargs['text'] == 'actual-value'


def test_resolve_step_missing_value_raises():
    step = MacroStep(tool='type_text', args=(), kwargs={'text': '[redacted]'})
    try:
        resolve_step(step, {})
    except ValueError as e:
        assert 'text' in str(e)
        return
    raise AssertionError('Expected ValueError for missing parameter')


def test_resolve_step_no_redaction():
    step = MacroStep(tool='click', args=[10, 20], kwargs={'button': 'left'})
    tool, args, kwargs = resolve_step(step, {})
    assert args == [10, 20]
    assert kwargs == {'button': 'left'}


def test_relative_to_absolute():
    # 50% across a 800x600 window anchored at (100, 200).
    x, y = relative_to_absolute((0.5, 0.5), (100, 200, 900, 800))
    assert x == 100 + 400
    assert y == 200 + 300


def test_relative_to_absolute_zero_size():
    x, y = relative_to_absolute((0.5, 0.5), (100, 200, 100, 200))
    assert x == 100
    assert y == 200


def test_drift_ok_within_tolerance():
    assert drift_ok((0, 0, 800, 600), (10, 10, 810, 610))
    assert drift_ok((0, 0, 800, 600), (0, 0, 800, 600))


def test_drift_ok_beyond_tolerance():
    assert not drift_ok((0, 0, 800, 600), (50, 0, 850, 600))
    assert not drift_ok((0, 0, 800, 600), (0, 50, 800, 650))


def test_drift_ok_with_none():
    assert drift_ok(None, (0, 0, 800, 600))
    assert drift_ok((0, 0, 800, 600), None)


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
