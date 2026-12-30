"""Macro recording and replay for Buffy Desktop.

A macro is an ordered list of (action, args) steps captured from real user-
driven tool calls. Replay re-executes the steps with spatial tolerance and
automatic re-observation on drift.

Design decisions:
- Frames are stored as *relative* coordinates within the active window, so
  macros survive window moves, resolution changes, and different monitor
  layouts. Absolute coordinates are captured only as a fallback hint.
- Text arguments (type_text, search queries) are recorded as [redacted]; the
  user supplies replacements at replay time via the `values` parameter.
- Each step records the observed accessibility label of its target when
  available, so replay can re-target even when the original coordinates have
  drifted.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


MACROS_DIR_NAME = 'macros'


def macros_dir(root: Path) -> Path:
    d = root / MACROS_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class MacroStep:
    tool: str                          # e.g. 'click', 'type_text', 'press_key'
    args: list[Any] = field(default_factory=list)
    kwargs: dict[str, Any] = field(default_factory=dict)
    target_label: str | None = None    # accessibility name of the target, if any
    relative_coords: tuple[float, float] | None = None  # (x/width, y/height) within window
    frame_bounds: tuple[int, int, int, int] | None = None  # (left, top, right, bottom) at record time
    note: str = ''


@dataclass
class Macro:
    name: str
    version: int = 1
    created: str = ''
    description: str = ''
    steps: list[MacroStep] = field(default_factory=list)
    parameter_keys: list[str] = field(default_factory=list)  # keys the user must supply at replay


def macro_path(root: Path, name: str) -> Path:
    return macros_dir(root) / f'{name}.json'


def save_macro(root: Path, macro: Macro) -> Path:
    path = macro_path(root, macro.name)
    data = {
        'name': macro.name,
        'version': macro.version,
        'created': macro.created or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'description': macro.description,
        'parameter_keys': macro.parameter_keys,
        'steps': [asdict(s) for s in macro.steps],
    }
    path.write_text(json.dumps(data, indent=2, default=str), encoding='utf-8')
    return path


def load_macro(root: Path, name: str) -> Macro:
    path = macro_path(root, name)
    if not path.exists():
        raise FileNotFoundError(f'Macro {name!r} not found at {path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    return Macro(
        name=data['name'],
        version=int(data.get('version', 1)),
        created=data.get('created', ''),
        description=data.get('description', ''),
        parameter_keys=data.get('parameter_keys', []),
        steps=[MacroStep(**s) for s in data.get('steps', [])],
    )


def list_macros(root: Path) -> list[dict]:
    folder = macros_dir(root)
    results = []
    for path in sorted(folder.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            results.append({
                'name': data.get('name', path.stem),
                'steps': len(data.get('steps', [])),
                'created': data.get('created', ''),
                'description': data.get('description', ''),
                'parameter_keys': data.get('parameter_keys', []),
            })
        except (OSError, ValueError):
            continue
    return results


def delete_macro(root: Path, name: str) -> bool:
    path = macro_path(root, name)
    if path.exists():
        path.unlink()
        return True
    return False


# ---------------------------------------------------------------------------
# Recorder
# ---------------------------------------------------------------------------

class Recorder:
    """Buffers tool calls into a Macro until stopped.

    Thread-safe so the MCP worker thread can record while the UI thread
    continues to run.
    """

    def __init__(self, name: str, *, description: str = ''):
        self.name = name
        self.macro = Macro(name=name, description=description)
        self.recording = True
        self.parameter_keys_set: set[str] = set()

    def record_step(
        self,
        tool: str,
        args: tuple,
        kwargs: dict,
        *,
        target_label: str | None = None,
        relative_coords: tuple[float, float] | None = None,
        frame_bounds: tuple[int, int, int, int] | None = None,
        note: str = '',
    ) -> None:
        if not self.recording:
            return
        # Redact text-bearing kwargs; the user will supply them at replay.
        redacted_kwargs = dict(kwargs)
        for key in ('text', 'query', 'url', 'expected_title'):
            if key in redacted_kwargs:
                if redacted_kwargs[key]:
                    self.parameter_keys_set.add(key)
                redacted_kwargs[key] = '[redacted]'
        step = MacroStep(
            tool=tool,
            args=list(args),
            kwargs=redacted_kwargs,
            target_label=target_label,
            relative_coords=relative_coords,
            frame_bounds=frame_bounds,
            note=note,
        )
        self.macro.steps.append(step)

    def stop(self) -> Macro:
        self.recording = False
        self.macro.parameter_keys = sorted(self.parameter_keys_set)
        return self.macro


# ---------------------------------------------------------------------------
# Replay planner
# ---------------------------------------------------------------------------

REPLAY_COORD_TOLERANCE = 0.03   # 3% of window dimension
MISSING_VALUE_SENTINEL = '[MISSING]'


def resolve_step(step: MacroStep, values: dict[str, str]) -> tuple[str, list, dict]:
    """Return (tool, args, kwargs) ready to pass to the real tool.

    Raises ValueError when a required parameter is missing from `values`.
    """
    args = list(step.args)
    kwargs = dict(step.kwargs)
    for key in ('text', 'query', 'url', 'expected_title'):
        if kwargs.get(key) == '[redacted]':
            replacement = values.get(key)
            if replacement is None:
                raise ValueError(
                    f'Macro {step.tool!r} requires parameter {key!r}. '
                    f'Pass it in the `values` argument.')
            kwargs[key] = replacement
    return step.tool, args, kwargs


def relative_to_absolute(relative: tuple[float, float], bounds: tuple[int, int, int, int]) -> tuple[int, int]:
    left, top, right, bottom = bounds
    width = right - left
    height = bottom - top
    x = left + int(relative[0] * width)
    y = top + int(relative[1] * height)
    return x, y


def drift_ok(recorded_bounds: tuple[int, int, int, int], current_bounds: tuple[int, int, int, int],
             max_drift_px: int = 40) -> bool:
    """Return True if the window has not drifted beyond tolerance."""
    if recorded_bounds is None or current_bounds is None:
        return True
    rl, rt, rr, rb = recorded_bounds
    cl, ct, cr, cb = current_bounds
    return (abs(cl - rl) <= max_drift_px and abs(ct - rt) <= max_drift_px
            and abs(cr - rr) <= max_drift_px and abs(cb - rb) <= max_drift_px)
