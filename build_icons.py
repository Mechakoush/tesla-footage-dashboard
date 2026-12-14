"""Package Inkscape exports of the dashboard logo for Windows and macOS."""
from functools import cache
from pathlib import Path
from struct import pack
import subprocess

ROOT = Path(__file__).resolve().parent


@cache
def render(size, margin):
    # The macOS icon grid reserves more transparent space around the artwork.
    bounds = f'{-margin}:{-margin}:{384 + margin}:{384 + margin}'
    return subprocess.check_output(['inkscape', str(ROOT / 'ui/road.svg'), '--export-type=png',
                                    '--export-filename=-', f'--export-area={bounds}', f'--export-width={size}'])


def windows():
    sizes = (16, 24, 32, 48, 64, 128, 256)
    header = pack('<HHH', 0, 1, len(sizes))
    offset = len(header) + 16 * len(sizes)
    payload = b''
    for size in sizes:
        png = render(size, 12)
        # The ICO directory uses 0 for a 256-pixel side.
        header += pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
        payload += png
        offset += len(png)
    return header + payload


def mac():
    sizes = {b'icp4': 16, b'icp5': 32, b'icp6': 64, b'ic07': 128, b'ic08': 256,
             b'ic09': 512, b'ic10': 1024, b'ic11': 32, b'ic12': 64, b'ic13': 256, b'ic14': 512}
    payload = b''
    for kind, size in sizes.items():
        png = render(size, 48)
        payload += pack('>4sI', kind, 8 + len(png)) + png
    return pack('>4sI', b'icns', 8 + len(payload)) + payload


if __name__ == '__main__':
    (ROOT / 'windows/TeslaFootage.ico').write_bytes(windows())
    (ROOT / 'macos/TeslaFootage.icns').write_bytes(mac())
