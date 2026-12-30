"""Install Buffy Desktop and print its local Freebuff connector command."""

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent


def connector_config(folder: Path, python_executable: Path) -> dict:
    version = (folder / 'VERSION').read_text(encoding='ascii').strip()
    return {'mcpServers': {'buffy-desktop': {
        'command': python_executable.resolve().as_posix(),
        'args': [(folder / 'windows_desktop.py').resolve().as_posix(), '--release', version],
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
        if args[1] != '--release' or args[2] not in ('1.0', '1.1', '1.2', '2.0', '2.0.1', '2.0.2'):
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


def main() -> None:
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 13):
        sys.exit('Run this setup on Windows with Python 3.13: py -3.13 setup_local.py')

    venv_folder = ROOT / '.venv'
    python = venv_folder / 'Scripts' / 'python.exe'
    if not venv_folder.exists():
        subprocess.run([sys.executable, '-m', 'venv', str(venv_folder)], check=True)
    if not python.is_file():
        sys.exit('The existing .venv is incomplete. Rename it and run setup again to create a clean one.')
    installed_version = subprocess.check_output(
        [str(python), '-c', 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'],
        text=True,
    ).strip()
    if installed_version != '3.13':
        sys.exit(f'The existing .venv uses Python {installed_version}. Rename it and run setup with Python 3.13.')
    subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')], check=True)

    config = connector_config(ROOT, python)
    config_path = ROOT / 'freebuff-mcp.json'
    current = json.dumps(config, indent=2) + '\n'
    if managed_config(config_path, config):
        config_path.write_text(current, encoding='utf-8')
    else:
        print(f'Kept the existing {config_path.name}. Use the command below for this installation.')
    connector = config['mcpServers']['buffy-desktop']

    # Append optional feature flags. Users can remove the ones they do not want.
    extra_flags = ['--gallery']
    connector['args'] = list(connector['args']) + extra_flags

    print('\nFreebuff Desktop -> Integrations -> Custom MCP -> This computer')
    print('Name: buffy-desktop')
    print('Command:')
    print(subprocess.list2cmdline([connector['command'], *connector['args']]))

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
