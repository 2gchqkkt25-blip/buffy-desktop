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
    if not config_path.exists() or config_path.read_text(encoding='utf-8-sig') == current:
        config_path.write_text(current, encoding='utf-8')
    else:
        print(f'Kept the existing {config_path.name}. Use the command below for this installation.')
    connector = config['mcpServers']['buffy-desktop']
    print('\nFreebuff Desktop -> Integrations -> Custom MCP -> This computer')
    print('Name: buffy-desktop')
    print('Command:')
    print(subprocess.list2cmdline([connector['command'], *connector['args']]))


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f'Setup command failed with exit code {error.returncode}. See the output above.')
