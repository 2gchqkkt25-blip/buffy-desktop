"""First-run wizard for Buffy Desktop.

Interactive setup that detects the environment and writes a starter
config.json. Run via `python windows_desktop.py --wizard`.

The wizard asks a small number of questions and writes:
  - ~/.buffy-desktop/config.json  (or instance/portable data root)
  - Optionally generates freebuff-mcp.json

All prompts are answered via stdin, so the wizard works in a plain terminal.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def ask(question: str, default: str | None = None, choices: list[str] | None = None) -> str:
    suffix = ''
    if choices:
        suffix = f' [{"/".join(choices)}]'
    if default is not None:
        suffix += f' (default: {default})'
    prompt = f'{question}{suffix}: '
    while True:
        try:
            raw = input(prompt).strip()
        except EOFError:
            raw = ''
        if not raw and default is not None:
            return default
        if choices and raw not in choices:
            print(f'  Please choose one of: {", ".join(choices)}')
            continue
        if raw:
            return raw
        print('  (value required)')


def ask_yn(question: str, default: bool = True) -> bool:
    y = 'Y/n' if default else 'y/N'
    raw = input(f'{question} [{y}]: ').strip().lower()
    if not raw:
        return default
    return raw in ('y', 'yes')


def detect_default_mode() -> str:
    """Guess a good default mode from screen size.

    Larger screens can show more detail; small laptops benefit from Turbo.
    """
    try:
        import ctypes as ct
        user32 = ct.WinDLL('user32')
        width = user32.GetSystemMetrics(0)
        if width >= 2560:
            return 'Precision'
        if width <= 1440:
            return 'Turbo'
        return 'Balanced'
    except (AttributeError, OSError):
        return 'Balanced'


def run_wizard(data_root: Path) -> dict:
    """Run the interactive wizard and return the config dict that was written."""
    print('\n=== Buffy Desktop first-run wizard ===\n')
    print(f'Data root: {data_root}\n')

    mode = detect_default_mode()
    print(f'Detected default mode: {mode}\n')

    # Confirmation budget
    budget_str = ask('How many consecutive inputs before auto-pause? (0 = unlimited)',
                     default='0')
    try:
        budget = max(0, int(budget_str))
    except ValueError:
        budget = 0

    # Blocked apps
    blocked_raw = ask('Blocked apps (comma-separated EXE names, or empty)', default='')
    blocked = [a.strip().casefold() for a in blocked_raw.split(',') if a.strip()]

    # Allowed tools
    if ask_yn('Restrict to a specific set of tools?', default=False):
        tools_raw = ask('Allowed tools (comma-separated, e.g. observe_window,click,move)')
        allowed_tools = [t.strip() for t in tools_raw.split(',') if t.strip()]
    else:
        allowed_tools = None

    # Perceptual hashing
    perceptual = ask_yn('Use perceptual tile hashing? (reduces false diffs from animations)', default=True)

    # Gallery
    gallery = ask_yn('Enable screenshot gallery (saves every desktop_step screenshot)?', default=False)

    config = {
        'confirmation_budget': budget,
        'blocked_apps': blocked,
        'allowed_tools': allowed_tools,
        'perceptual_hashing': perceptual,
        'gallery': gallery,
        'wizard_completed': True,
    }

    config_path = data_root / 'config.json'
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
    print(f'\nWrote {config_path}')

    # Optional: print a summary.
    print('\n--- Summary ---')
    print(f'  confirmation_budget: {budget}')
    print(f'  blocked_apps: {blocked or "(none)"}')
    print(f'  allowed_tools: {allowed_tools or "(all)"}')
    print(f'  perceptual_hashing: {perceptual}')
    print(f'  gallery: {gallery}')
    print('\nDone. Start the connector with: py -3.13 windows_desktop.py\n')
    return config


def main() -> None:
    # Support instance/portable overrides via env.
    instance = os.environ.get('BUFFY_INSTANCE')
    portable = os.environ.get('BUFFY_PORTABLE', '').lower() in ('1', 'true', 'yes')
    if portable:
        import __main__
        script_dir = Path(getattr(__main__, '__file__', '.')).resolve().parent
        root = script_dir / '.buffy-data'
    elif instance:
        root = Path.home() / '.buffy-desktop' / 'instances' / instance
    else:
        root = Path.home() / '.buffy-desktop'
    run_wizard(root)


if __name__ == '__main__':
    main()
