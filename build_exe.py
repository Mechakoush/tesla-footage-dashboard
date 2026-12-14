r"""Build "Tesla Footage.exe" (one file, no console window) into the library folder.

    python -m venv .build\venv
    .build\venv\Scripts\python -m pip install pyinstaller pillow
    .build\venv\Scripts\python build_exe.py

The exe has the page built in. It still uses _dashboard\bin for ffmpeg, so keep the
_dashboard folder next to it.
"""
import os, shutil, subprocess, sys
from importlib.metadata import distribution
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY = os.path.dirname(HERE)
BUILD = os.path.join(HERE, '.build')
os.makedirs(BUILD, exist_ok=True)

ico = os.path.join(HERE, 'windows', 'TeslaFootage.ico')

# ---- build id (lets a newly built exe replace an older copy that is still running)
import time
bid = os.path.join(BUILD, 'build_id.txt')
with open(bid, 'w', encoding='utf-8') as f: f.write(time.strftime('%Y%m%d-%H%M%S'))

# Include the application license and notices for the bundled Windows runtime.
notices = [Path(HERE) / 'LICENSE', Path(sys.base_prefix) / 'LICENSE.txt']
for package in ('Pillow', 'PyInstaller'):
    dist = distribution(package)
    notices.extend(dist.locate_file(f) for f in dist.files if f.name.lower() in ('license', 'license.txt', 'copying.txt'))
license_data = [arg for i, path in enumerate(notices) for arg in
                ('--add-data', f'{path}{os.pathsep}licenses/{i}')]
# ---- build
subprocess.check_call([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
                       '--name', 'Tesla Footage', '--icon', ico, *license_data,
                       '--add-data', f'{os.path.join(HERE, "index.html")}{os.pathsep}.',
                       '--add-data', f'{os.path.join(HERE, "ui")}{os.pathsep}ui',
                       '--add-data', f'{bid}{os.pathsep}.',
                       '--distpath', os.path.join(BUILD, 'dist'), '--workpath', os.path.join(BUILD, 'work'),
                       '--specpath', BUILD, os.path.join(HERE, 'server.py')])
src = os.path.join(BUILD, 'dist', 'Tesla Footage.exe')
dst = os.path.join(LIBRARY, 'Tesla Footage.exe')
old = dst + '.old'
try: os.remove(old)                     # left over from a previous build while the app was open
except OSError: pass
try: shutil.copy2(src, dst)
except PermissionError:                 # the app is running: Windows allows renaming a running exe
    os.replace(dst, old); shutil.copy2(src, dst)
    print('The app was open: the new version is used the next time you start it.')
print('Built:', dst, f'({os.path.getsize(dst) / 1e6:.1f} MB)')
