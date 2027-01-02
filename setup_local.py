"""Install Buffy Desktop and print its local Freebuff connector command."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
CONNECTOR_SCRIPT = 'macos_desktop.py' if sys.platform == 'darwin' else 'windows_desktop.py'
LAUNCHER_SCRIPT = 'launch_macos.sh'
KNOWN_RELEASES = ('1.0', '1.1', '1.2', '1.3', '2.0', '2.0.1', '2.0.2', '2.1.0', '2.1.1', '2.1.2', '2.1.3', '2.1.4', '2.1.5', '2.1.6')


def _stable_path(path: Path) -> str:
    # A macOS venv or bundled python is a symlink. Resolving it would leave the environment.
    if sys.platform == 'darwin':
        return Path(os.path.abspath(path)).as_posix()
    return path.resolve().as_posix()


def clear_quarantine(folder: Path) -> None:
    """Remove the macOS download quarantine so bundled files run without prompts."""
    if sys.platform != 'darwin':
        return
    subprocess.run(
        ['/usr/bin/xattr', '-dr', 'com.apple.quarantine', str(folder)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )


def bundled_python(folder: Path) -> Path | None:
    """Return the Python runtime that ships inside a ready-to-run macOS download, if present."""
    if sys.platform != 'darwin':
        return None
    python = folder / 'runtime' / 'python' / 'bin' / 'python3'
    return python if python.is_file() else None


def connector_config(folder: Path, python_executable: Path) -> dict:
    version = (folder / 'VERSION').read_text(encoding='ascii').strip()
    launcher = folder / LAUNCHER_SCRIPT
    if sys.platform == 'darwin' and bundled_python(folder) is not None and launcher.is_file():
        # Start through the system shell so the launcher can clear the download
        # quarantine before the bundled Python starts. The Python binary itself
        # would trigger the Gatekeeper "python3.13" prompt.
        return {'mcpServers': {'buffy-desktop': {
            'command': '/bin/bash',
            'args': [_stable_path(launcher), '--release', version],
        }}}
    return {'mcpServers': {'buffy-desktop': {
        'command': _stable_path(python_executable),
        'args': [(folder / CONNECTOR_SCRIPT).resolve().as_posix(), '--release', version],
    }}}


def managed_config(path: Path, config: dict) -> bool:
    """Only upgrade an unchanged generated launch command for this checkout.

    Ignores extra CLI flags (like --gallery) added after the base 3 args so
    user preferences are preserved across upgrades.
    """
    if not path.exists():
        return True
    try:
        previous = json.loads(path.read_text(encoding='utf-8-sig'))
        entry = previous['mcpServers']['buffy-desktop']
        if str(entry.get('command', '')).startswith('REPLACE_WITH'):
            return True
        args = entry['args']
        if not isinstance(args, list) or len(args) < 3:
            return False
        # The first 3 args must be [script, --release, version].
        if args[1] != '--release' or args[2] not in KNOWN_RELEASES:
            return False
        # Build a normalized previous config that matches what we'd write now
        # except for any extra user-added flags.
        normalized = dict(previous)
        normalized['mcpServers'] = dict(previous['mcpServers'])
        normalized['mcpServers']['buffy-desktop'] = dict(previous['mcpServers']['buffy-desktop'])
        new_args = list(config['mcpServers']['buffy-desktop']['args'])
        # Preserve any extra flags the user added beyond the base 3, but only
        # if they are not already present in the new config.
        existing = set(new_args)
        if len(args) > 3:
            for extra in args[3:]:
                if extra not in existing:
                    new_args.append(extra)
        normalized['mcpServers']['buffy-desktop']['args'] = new_args
        return normalized == config
    except (KeyError, ValueError, TypeError):
        return False


def platform_help() -> str:
    if sys.platform == 'darwin':
        return 'Run this setup on macOS with Python 3.13: python3.13 setup_local.py (or double-click Install.command in the ready-to-run download)'
    if sys.platform == 'win32':
        return 'Run this setup on Windows with Python 3.13: py -3.13 setup_local.py'
    return 'Buffy Desktop setup supports Windows and macOS.'


def format_command(command: list[str]) -> str:
    if sys.platform == 'win32':
        return subprocess.list2cmdline(command)
    return shlex.join(command)


def python_version(python: Path) -> str:
    return subprocess.check_output(
        [str(python), '-c', 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'],
        text=True,
    ).strip()


def bundled_ready(python: Path) -> bool:
    check = subprocess.run(
        [str(python), '-c', 'import mcp, PIL, Quartz, Vision, ApplicationServices, AppKit'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return check.returncode == 0


def main() -> None:
    if sys.platform not in {'win32', 'darwin'} or sys.version_info[:2] != (3, 13):
        sys.exit(platform_help())

    clear_quarantine(ROOT)
    command_only = '--command' in sys.argv[1:]
    python = bundled_python(ROOT)
    if python is not None:
        if python_version(python) != '3.13' or not bundled_ready(python):
            sys.exit('The bundled Python runtime is incomplete. Download the release again and keep the whole folder together.')
    else:
        venv_folder = ROOT / '.venv'
        if sys.platform == 'win32':
            python = venv_folder / 'Scripts' / 'python.exe'
        else:
            python = venv_folder / 'bin' / 'python3'
        if not venv_folder.exists():
            subprocess.run([sys.executable, '-m', 'venv', str(venv_folder)], check=True)
        if not python.is_file():
            sys.exit('The existing .venv is incomplete. Rename it and run setup again to create a clean one.')
        installed_version = python_version(python)
        if installed_version != '3.13':
            sys.exit(f'The existing .venv uses Python {installed_version}. Rename it and run setup with Python 3.13.')
        subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')], check=True)

    config = connector_config(ROOT, python)
    config_path = ROOT / 'freebuff-mcp.json'
    current = json.dumps(config, indent=2) + '\n'
    kept = False
    if managed_config(config_path, config):
        config_path.write_text(current, encoding='utf-8')
    else:
        kept = True
    connector = dict(config['mcpServers']['buffy-desktop'])
    if sys.platform == 'win32':
        # Append optional feature flags. Users can remove the ones they do not want.
        extra_flags = ['--gallery']
        connector['args'] = list(connector['args']) + extra_flags
    command = format_command([connector['command'], *connector['args']])
    if command_only:
        print(command)
        return
    if kept:
        print(f'Kept the existing {config_path.name}. Use the command below for this installation.')

    print('\nFreebuff Desktop -> Integrations -> Custom MCP -> This computer')
    print('Name: buffy-desktop')
    print('Command:')
    print(command)

    if sys.platform == 'darwin':
        print('\nOn macOS, give Freebuff Desktop Accessibility and Screen Recording permission:')
        print('System Settings -> Privacy & Security -> Accessibility.')
        print('On macOS 27 this list is called Device Control and Data Access (27.0 to 27.2)')
        print('or System & App Protection Override (27.3 and later). In Applications the app')
        print('is called Freebuff, not Freebuff Desktop. On 27.3, click +, choose Freebuff,')
        print('then choose Override System Protections. If Freebuff is already in the list')
        print('with its switch on, do not add it again.')
        print('For Screen Recording, use the page called Screen & System Audio Recording on macOS 27.')
        print('Then restart Freebuff Desktop so the connector can see windows and send input.')
        if bundled_python(ROOT) is not None:
            print('\nThis copy includes its own Python runtime. Keep this folder where it is.')
    else:
        template = ROOT / 'config.template.json'
        user_config = Path.home() / '.buffy-desktop' / 'config.json'
        if template.exists() and not user_config.exists():
            try:
                user_config.parent.mkdir(parents=True, exist_ok=True)
                user_config.write_text(template.read_text(encoding='utf-8'), encoding='utf-8')
                print(f'\nDefault config copied to {user_config}. Edit blocked_apps or confirmation_budget as needed.')
            except OSError:
                pass


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f'Setup command failed with exit code {error.returncode}. See the output above.')
