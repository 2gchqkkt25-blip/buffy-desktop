#!/usr/bin/env python3
"""Build ready-to-run macOS downloads with their own Python runtime.

No Python is needed on the Mac that runs a download. Each ZIP includes a
relocatable python-build-standalone 3.13 runtime and all macOS packages.

Build two ways:
  * With a local standalone runtime on a Mac (fast path, runs on that Mac):
        python3 build_release.py --python ~/.local/share/uv/python/cpython-3.13.1-macos-aarch64-none --arch arm64
  * Cross-build from any OS with Python 3.13 and pip (downloads the runtime):
        python3 build_release.py --arch arm64
        python3 build_release.py --arch x86_64
"""

import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent
PBS_API = 'https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest'
TRIPLES = {'arm64': 'aarch64', 'x86_64': 'x86_64'}
PLATFORMS = {
    'arm64': ['macosx_11_0_arm64', 'macosx_12_0_arm64', 'macosx_13_0_arm64', 'macosx_14_0_arm64', 'macosx_15_0_arm64'],
    'x86_64': ['macosx_10_9_x86_64', 'macosx_10_15_x86_64', 'macosx_11_0_x86_64', 'macosx_12_0_x86_64', 'macosx_13_0_x86_64'],
}
APP_FILES = (
    'Install.command', 'VERSION', 'README.md', 'requirements.txt',
    'setup_local.py', 'serve_http.py',
    'macos_desktop.py', 'macos_control.py', 'activity_glow_mac.py', 'screen_text_mac.py',
    'launch_macos.sh', 'permissions_macos.py',
)
PRUNE_STDLIB = ('test', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'pydoc_data', 'lib2to3')
PRUNE_LIB = ('tcl8', 'tcl8.6', 'tk8.6', 'itcl4.2.2', 'thread2.8.7', 'pkgconfig')
KEEP_BIN = {'python', 'python3', 'python3.13'}
REQUIRED_MODULES = ('mcp', 'PIL', 'Quartz', 'Vision', 'ApplicationServices', 'AppKit', 'objc')


def runtime_machine(python: Path) -> str:
    return subprocess.check_output(
        [str(python), '-c', 'import platform; print(platform.machine())'], text=True).strip()


def fetch_runtime(arch: str, work: Path) -> Path:
    triple = TRIPLES[arch]
    request = urllib.request.Request(PBS_API, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'buffy-build'})
    with urllib.request.urlopen(request, timeout=60) as response:
        release = json.load(response)
    for asset in release.get('assets', []):
        name = asset['name']
        if (name.startswith('cpython-3.13.') and name.endswith(f'-{triple}-apple-darwin-install_only.tar.gz')
                and 'freethreaded' not in name):
            break
    else:
        sys.exit('Could not find a Python 3.13 runtime for macOS in the latest python-build-standalone release.')
    print(f'Using runtime {name}')
    archive = work / name
    urllib.request.urlretrieve(asset['browser_download_url'], archive)
    extract = work / 'extract'
    extract.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(extract)
    runtime = extract / 'python'
    if not (runtime / 'bin' / 'python3').is_file():
        sys.exit('The downloaded Python runtime has an unexpected layout.')
    return runtime


def macos_requirements(destination: Path) -> Path:
    """Keep base packages and the darwin-only markers; drop the Windows-only ones."""
    kept = []
    for raw in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if ';' in line:
            package, marker = line.split(';', 1)
            if 'darwin' not in marker:
                continue
            kept.append(package.strip())
        else:
            kept.append(line)
    destination.write_text('\n'.join(kept) + '\n', encoding='utf-8')
    return destination


def cross_install(arch: str, site_packages: Path, work: Path) -> None:
    requirements = macos_requirements(work / 'requirements-macos.txt')
    command = [
        sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '--no-compile',
        '--target', str(site_packages), '--python-version', '3.13', '--implementation', 'cp',
        '--abi', 'cp313', '--only-binary=:all:',
    ]
    for tag in PLATFORMS[arch]:
        command += ['--platform', tag]
    command += ['-r', str(requirements)]
    subprocess.run(command, check=True)


def prune(runtime: Path, version: str) -> None:
    stdlib = runtime / 'lib' / f'python{version}'
    site = stdlib / 'site-packages'
    for name in PRUNE_STDLIB:
        shutil.rmtree(stdlib / name, ignore_errors=True)
    for pattern in ('pip', 'pip-*.dist-info'):
        for item in site.glob(pattern):
            shutil.rmtree(item, ignore_errors=True)
    for marker in stdlib.glob('EXTERNALLY-MANAGED'):
        marker.unlink()
    for name in PRUNE_LIB:
        shutil.rmtree(runtime / 'lib' / name, ignore_errors=True)
    for name in ('include', 'share'):
        shutil.rmtree(runtime / name, ignore_errors=True)
    for item in (runtime / 'bin').iterdir():
        if item.name not in KEEP_BIN:
            item.unlink()
    for cache in (runtime / 'lib').rglob('__pycache__'):
        shutil.rmtree(cache, ignore_errors=True)
    for pyc in (runtime / 'lib').rglob('*.pyc'):
        pyc.unlink()


def check_packages(site_packages: Path) -> None:
    entries = [item.name for item in site_packages.iterdir()]
    missing = [name for name in REQUIRED_MODULES if not any(entry == name or entry.startswith(name + '.') for entry in entries)]
    if missing:
        sys.exit(f'The built runtime is missing packages: {", ".join(missing)}')


def build(arch: str, python_dir: Path | None) -> Path:
    version = '3.13'
    name = f'buffy-desktop-macos-{arch}'
    work = Path(tempfile.mkdtemp(prefix='buffy-build-'))
    folder = work / name
    folder.mkdir(parents=True)
    runtime = folder / 'runtime' / 'python'

    if python_dir is not None:
        python = python_dir / 'bin' / 'python3'
        actual = runtime_machine(python)
        if actual != arch:
            sys.exit(f'The supplied Python runtime is {actual}, not {arch}.')
        shutil.copytree(python_dir, runtime, symlinks=True)
        for marker in (runtime / 'lib').glob('python*/EXTERNALLY-MANAGED'):
            marker.unlink()
        subprocess.run([
            str(runtime / 'bin' / 'python3'), '-m', 'pip', 'install', '--disable-pip-version-check',
            '--no-warn-script-location', '-r', str(ROOT / 'requirements.txt'),
        ], check=True)
        host_check = True
    else:
        runtime = fetch_runtime(arch, work)
        shutil.move(str(runtime), str(folder / 'runtime' / 'python'))
        runtime = folder / 'runtime' / 'python'
        for marker in (runtime / 'lib').glob('python*/EXTERNALLY-MANAGED'):
            marker.unlink()
        site = runtime / 'lib' / f'python{version}' / 'site-packages'
        site.mkdir(parents=True, exist_ok=True)
        cross_install(arch, site, work)
        host_check = sys.platform == 'darwin' and platform.machine() == arch

    prune(runtime, version)
    for item in APP_FILES:
        shutil.copy2(ROOT / item, folder / item)
    (folder / 'Install.command').chmod(0o755)
    (folder / 'launch_macos.sh').chmod(0o755)

    site = runtime / 'lib' / f'python{version}' / 'site-packages'
    check_packages(site)
    if host_check:
        check = subprocess.run(
            [str(runtime / 'bin' / 'python3'), '-c', 'import mcp, PIL, Quartz, Vision, ApplicationServices, AppKit'],
            cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if check.returncode != 0:
            sys.exit(f'The built runtime failed to import its packages:\n{check.stderr}')

    archive = work / f'{name}.zip'
    subprocess.run(['zip', '-q', '-r', '-y', str(archive), name], cwd=work, check=True)
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    target = dist / archive.name
    shutil.copyfile(archive, target)
    shutil.rmtree(work, ignore_errors=True)
    return target


def resolve_runtime(path: Path) -> Path:
    path = path.expanduser()
    if path.is_dir():
        path = path / 'bin' / 'python3'
    path = path.resolve()
    if not path.is_file():
        sys.exit(f'No Python found at {path}')
    return path.parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description='Build a self-contained Buffy Desktop macOS download.')
    parser.add_argument('--python', type=Path,
                        help='local python-build-standalone 3.13 runtime folder or its python3 executable')
    parser.add_argument('--arch', required=True, choices=['arm64', 'x86_64'], help='chip type of the download')
    args = parser.parse_args()
    if args.python is None and sys.version_info[:2] != (3, 13):
        sys.exit('Cross-builds need Python 3.13 with pip. Use --python to point at a local runtime instead.')
    if args.python is not None and sys.platform != 'darwin':
        sys.exit('Local runtimes can only be built with --python on macOS.')
    archive = build(args.arch, resolve_runtime(args.python) if args.python else None)
    size = archive.stat().st_size / (1024 * 1024)
    print(f'Built {archive.relative_to(ROOT)} ({size:.0f} MB)')


if __name__ == '__main__':
    main()
