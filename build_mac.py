"""Package the dashboard and its architecture-matched CPython as a Finder app."""
import argparse
import hashlib
import stat
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
PYTHON = '3.13.18'
RELEASE = '20261211'
DIGESTS = {
    'aarch64': '20f92cc152f5aa46ea47acace237833feb7c1b2a538e7845cca186aa69f99041',
    'x86_64': '55b6910ea46be6277d7076bae8a837f941907af146cba5327076a6d3e22d63ae',
}


def package(arch, cache, output):
    filename = f'cpython-{PYTHON}+{RELEASE}-{arch}-apple-darwin-install_only_stripped.tar.gz'
    runtime = cache / filename
    cache.mkdir(parents=True, exist_ok=True)
    if not runtime.exists():
        url = f'https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/{filename}'
        with urlopen(url, timeout=90) as response, tempfile.NamedTemporaryFile(dir=cache, delete=False) as target:
            shutil.copyfileobj(response, target)
        os.replace(target.name, runtime)
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != DIGESTS[arch]:
        raise ValueError(f'Runtime checksum mismatch for {runtime}')
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        contents = stage / 'Tesla Footage.app' / 'Contents'
        resources = contents / 'Resources'
        resources.mkdir(parents=True)
        with tarfile.open(runtime) as archive:
            archive.extractall(resources, filter='data')
        for name in ('index.html', 'server.py', 'storage.py', 'LICENSE'):
            shutil.copyfile(ROOT / name, resources / name)
        shutil.copytree(ROOT / 'ui', resources / 'ui')
        binary = contents / 'MacOS' / 'TeslaFootage'
        binary.parent.mkdir()
        if sys.platform == 'darwin':
            target = 'arm64' if arch == 'aarch64' else arch
            compiler = ['xcrun', 'clang', '-arch', target, '-mmacosx-version-min=12.0']
        else:
            compiler = [sys.executable, '-m', 'ziglang', 'cc', '-target', f'{arch}-macos.12.0']
        subprocess.run([*compiler, '-Os', str(ROOT / 'macos/launcher.c'), '-o', str(binary)], check=True)
        shutil.copyfile(ROOT / 'macos' / 'TeslaFootage.icns', resources / 'TeslaFootage.icns')
        info = dict(CFBundleIconFile='TeslaFootage.icns', CFBundleName='Tesla Footage', CFBundleDisplayName='Tesla Footage',
                    CFBundleIdentifier='com.mechakoush.tesla-footage-dashboard',
                    CFBundleExecutable=binary.name, CFBundlePackageType='APPL',
                    CFBundleVersion='3', CFBundleShortVersionString='1.0.2',
                    LSMinimumSystemVersion='12.0', LSUIElement=True,
                    NSRemovableVolumesUsageDescription='Read dashcam events from your connected Tesla drive.')
        (contents / 'Info.plist').write_bytes(plistlib.dumps(info))
        # Files in the checkout can be owner-only. The installed app must be readable by Mac users.
        app = contents.parent
        for item in [app, *app.rglob('*')]:
            if item.is_symlink(): continue
            executable = item.is_dir() or item.stat().st_mode & stat.S_IXUSR
            item.chmod(0o755 if executable else 0o644)
        # Preserve interpreter symlinks and executable modes for Archive Utility.
        zipfile = stage / f'Tesla-Footage-{arch}.zip'
        subprocess.run(['zip', '-qry', str(zipfile), 'Tesla Footage.app'], cwd=stage, check=True)
        artifact = output / zipfile.name
        os.replace(zipfile, artifact)
        print(artifact)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', choices=[*DIGESTS, 'both'], default='both')
    parser.add_argument('--cache', type=Path, default=ROOT / '.build' / 'runtimes')
    parser.add_argument('--output', type=Path, default=ROOT / '.build' / 'mac')
    args = parser.parse_args()
    for arch in DIGESTS if args.arch == 'both' else [args.arch]:
        package(arch, args.cache.resolve(), args.output.resolve())
