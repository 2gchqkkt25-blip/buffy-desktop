"""Plugin loader for Buffy Desktop.

A plugin is a Python file in ``<data_root>/plugins/*.py`` that defines
``register(server)``. Inside it, add tools with ``@server.tool(...)``.

Plugins load at startup. A broken plugin is reported and skipped so it cannot
stop the connector from starting.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path


PLUGINS_DIR_NAME = 'plugins'


def load_plugins(server, root: Path) -> list[str]:
    """Load plugin files from ``root/plugins`` and register their tools.

    Returns a list of status lines, one per plugin file.
    """
    folder = root / PLUGINS_DIR_NAME
    if not folder.is_dir():
        return []
    messages: list[str] = []
    for path in sorted(folder.glob('*.py')):
        if path.name.startswith('_'):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f'buffy_plugin_{path.stem}', path)
            if spec is None or spec.loader is None:
                messages.append(f'{path.name}: could not load')
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            register = getattr(module, 'register', None)
            if callable(register):
                register(server)
                messages.append(f'{path.name}: registered')
            else:
                messages.append(f'{path.name}: no register(server) function')
        except Exception as error:  # one bad plugin must not stop startup
            messages.append(f'{path.name}: failed ({type(error).__name__}: {error})')
    return messages
