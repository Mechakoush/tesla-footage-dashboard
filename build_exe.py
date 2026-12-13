r"""Build "Tesla Footage.exe" (one file, no console window) into the library folder.

    python -m venv .build\venv
    .build\venv\Scripts\python -m pip install pyinstaller pillow
    .build\venv\Scripts\python build_exe.py

The exe has the page built in. It still uses _dashboard\bin for ffmpeg, so keep the
_dashboard folder next to it.
"""
import os, shutil, subprocess, sys
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY = os.path.dirname(HERE)
BUILD = os.path.join(HERE, '.build')
os.makedirs(BUILD, exist_ok=True)

# ---- icon: rounded red square, white camera lens + car silhouette
S = 256
img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([8, 8, S - 8, S - 8], 52, fill=(214, 40, 40, 255))
d.rounded_rectangle([40, 120, 216, 186], 22, fill='white')                  # car body
d.polygon([(78, 122), (104, 76), (160, 76), (184, 122)], fill='white')      # cabin
d.polygon([(96, 118), (112, 88), (150, 88), (166, 118)], fill=(214, 40, 40, 255))  # windows
for cx in (82, 174):
    d.ellipse([cx - 22, 166, cx + 22, 210], fill=(214, 40, 40, 255))
    d.ellipse([cx - 13, 175, cx + 13, 201], fill='white')
d.ellipse([186, 28, 230, 72], fill='white'); d.ellipse([198, 40, 218, 60], fill=(214, 40, 40, 255))  # record dot
ico = os.path.join(BUILD, 'icon.ico')
img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

# ---- build id (lets a newly built exe replace an older copy that is still running)
import time
bid = os.path.join(BUILD, 'build_id.txt')
with open(bid, 'w', encoding='utf-8') as f: f.write(time.strftime('%Y%m%d-%H%M%S'))

# ---- build
subprocess.check_call([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
                       '--name', 'Tesla Footage', '--icon', ico,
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
