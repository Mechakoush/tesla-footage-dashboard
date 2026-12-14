"""Exercise save, reopen, recheck, and delete using disposable USB and library folders."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def dashboard(usb, library):
    env = {**os.environ, 'TESLA_FOOTAGE_LIBRARY': str(library)}
    proc = subprocess.Popen([sys.executable, __file__, '--serve-fixture', str(usb)], env=env,
                            stdout=subprocess.PIPE, text=True)
    try:
        yield 'http://127.0.0.1:' + proc.stdout.readline().strip()
    finally:
        proc.terminate()
        proc.wait()


def smoke(root):
    from playwright.sync_api import expect, sync_playwright
    usb = root / 'First mount' / 'TeslaCam'
    source = usb / 'SavedClips' / '2026-06-17_12-34-00'
    source.mkdir(parents=True)
    name = '2026-06-17_12-34-00-front.mp4'
    (source / name).write_bytes(b'original footage')
    (source / 'event.json').write_text(json.dumps({'reason': 'user_interaction_honk'}))
    library = root / 'Library'
    library.mkdir()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'))
        with dashboard(usb, library) as url:
            pg = browser.new_page()
            pg.goto(url)
            pg.locator('.tab[data-v=vUsb]').click()
            pg.locator('.uitem [data-uimp]').click()
            if pg.locator('#impGrid').is_enabled(): pg.locator('#impGrid').uncheck()
            pg.locator('#impSaveDelete').click()
            expect(pg.locator('#verifyStatus')).to_contain_text('Verified · 2 files', timeout=15000)
            assert (source / name).exists()
            pg.locator('#verifyOpen').click()
            expect(pg.locator('#libDetail h2')).to_contain_text('Honk')
            pg.close()

        moved = root / 'Second mount'
        usb.parent.rename(moved)
        usb = moved / 'TeslaCam'
        source = usb / 'SavedClips' / source.name
        saved, = library.rglob(name)
        with dashboard(usb, library) as url:
            pg = browser.new_page()
            pg.goto(url)
            pg.locator('.tab[data-v=vUsb]').click()
            pg.get_by_role('button', name='Check saved copy').click()
            expect(pg.locator('#verifyStatus')).to_contain_text('Verified · 2 files')
            pg.route('**/api/verify-import', lambda route: route.fulfill(json={
                'warning': 'Both copies are on the same drive.', 'files': 2, 'bytes': 30}))
            pg.locator('#verifyCheck').click()
            expect(pg.locator('#verifyStatus')).to_contain_text('same drive')
            expect(pg.locator('#verifyDelete')).to_be_disabled()
            pg.unroute('**/api/verify-import')
            pg.locator('#verifyCheck').click()
            expect(pg.locator('#verifyDelete')).to_be_enabled()
            saved.write_bytes(b'X' * len(saved.read_bytes()))
            pg.on('dialog', lambda dialog: dialog.accept())
            pg.locator('#verifyDelete').click()
            expect(pg.locator('#verifyStatus')).to_contain_text('does not match')
            assert (source / name).exists()
            expect(pg.locator('#verifyDelete')).to_be_disabled()
            saved.write_bytes((source / name).read_bytes())
            pg.locator('#verifyCheck').click()
            expect(pg.locator('#verifyDelete')).to_be_enabled()
            pg.locator('#verifyDelete').click()
            expect(pg.locator('#verifyDialog')).not_to_be_visible()
            assert not source.exists() and saved.read_bytes() == b'original footage'
        browser.close()


if __name__ == '__main__' and '--serve-fixture' in sys.argv:
    sys.path.insert(0, str(ROOT))
    import server
    from http.server import ThreadingHTTPServer
    server.usb_roots = lambda: [sys.argv[-1]]
    # Only this disposable fixture simulates separate physical drives.
    server.storage.physical_disks = lambda path: {1} if Path(path).is_relative_to(sys.argv[-1]) else {2}
    http = ThreadingHTTPServer(('127.0.0.1', 0), server.H)
    print(http.server_port, flush=True)
    http.serve_forever()
elif __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d: smoke(Path(d))
    print('Passed USB save, verification, restart/remount, mismatch refusal and verified deletion.')
