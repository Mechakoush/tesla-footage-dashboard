"""Run with Playwright, Chromium and FFmpeg installed. Uses only temporary footage."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def exercise(directory):
    library = directory / 'Library'
    personal = library / 'Unrelated documents'
    personal.mkdir(parents=True)
    (personal / 'receipt.txt').write_text('keep')
    source = directory / 'Lakeshore drive'
    source.mkdir()
    source_files = {}
    for camera, color in [('front', 'red'), ('back', 'blue'), ('left_repeater', 'green'), ('right_repeater', 'yellow')]:
        first = source / f'2026-06-17_21-32-00-{camera}.mp4'
        second = source / f'2026-06-17_21-33-00-{camera}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color=c={color}:s=160x120:r=12',
                        '-t', '1.5', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(first)], check=True)
        shutil.copy2(first, second)
        for path in (first, second): source_files[path.name] = hashlib.sha256(path.read_bytes()).digest()
    (source / 'event.json').write_text(json.dumps(dict(reason='user_interaction_honk', timestamp='2026-06-17T21:32:10')))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    app = subprocess.Popen([sys.executable, str(ROOT / 'server.py'), '--no-browser', '--port', str(port)],
                           env={**os.environ, 'TESLA_FOOTAGE_LIBRARY': str(library)})
    url = f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            try:
                with urlopen(url + '/api/version', timeout=1): break
            except OSError: time.sleep(.05)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM') or shutil.which('chromium'))
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('https://**', lambda route: route.abort())
            page.goto(url)
            assert page.locator('header img.logo').evaluate('img => img.naturalWidth > 0')
            expect(page.locator('link[rel="icon"]')).to_have_attribute('href', '/ui/road.svg')
            expect(page.get_by_role('heading', name='Your library is empty')).to_be_visible()
            for width in (390, 760, 1024, 1280):
                page.set_viewport_size({'width': width, 'height': 800})
                assert page.evaluate('document.documentElement.scrollWidth === innerWidth'), width
            page.get_by_role('button', name='Browse Tesla USB').click()
            expect(page.get_by_text('No Tesla drive connected.')).to_be_visible()
            # A USB event without GPS must be importable even when map tiles are offline.
            volume = '/Volumes/Tesla USB/TeslaCam'
            event = dict(kind='SavedClips', name='Event', path=volume + '/SavedClips/Event',
                         meta={'reason': 'user_interaction_honk'}, segments=[], first=None,
                         mtime=1781731920, size=0)
            other = '/Volumes/Other/TeslaCam'
            event.update(first='2026-06-17_12-00-00', root=volume)
            hidden = dict(event, path=volume + '/SentryClips/Hidden', meta={'reason':'sentry_aware_object_detection'})
            second = dict(event, root=other, path=other + '/SavedClips/Second')
            page.route('**/api/usb', lambda route: route.fulfill(json={
                'roots': [volume, other], 'events': [event, hidden, second]}))
            page.locator('#refresh').click()
            expect(page.locator('.uitem')).to_contain_text('Honk')
            requests = []
            def intercept_delete(route):
                requests.append(route.request.post_data_json)
                route.fulfill(json={'ok': True})
            page.route('**/api/delete', intercept_delete)
            page.once('dialog', lambda dialog: dialog.accept())
            with page.expect_response('**/api/delete'):
                page.locator('[data-delday]').click()
            assert requests == [{'paths': [event['path']], 'root': volume}]
            page.locator('#selectedDrive').select_option(other)
            expect(page.locator('.uitem')).to_have_attribute('data-upath', second['path'])
            page.locator('.uitem [data-uimp]').click()
            expect(page.locator('#impPath')).to_contain_text(str(library) + os.sep)
            page.locator('#impDlgCancel').click()
            page.locator('.tab[data-v=vImport]').focus()
            page.keyboard.press('Enter')
            expect(page.get_by_role('button', name='Import folder')).to_be_disabled()
            page.get_by_label('Folder to import').fill(str(source))
            page.get_by_label('Name in library').fill('Lakeshore drive')
            page.get_by_role('button', name='Import folder').click()
            page.locator('.tab[data-v=vActivity]').click()
            expect(page.locator('#jobs')).to_contain_text('Done', timeout=15000)
            page.locator('.tab[data-v=vLib]').click()
            expect(page.locator('#libDetail h2')).to_have_text('Lakeshore drive')
            page.locator('#librarySearch').fill('unmatched')
            expect(page.locator('.card')).to_have_count(0)
            page.locator('#librarySearch').fill('honk')
            expect(page.locator('.card')).to_have_count(1)
            page.get_by_label('Select clip 1').check()
            expect(page.locator('#segSel')).to_contain_text('1 clip')
            page.locator('#segSelClear').click()
            page.locator('#dPlay').click()
            page.wait_for_function('A().ready')
            page.locator('#bplay').click()
            page.wait_for_function('A().seg === 1 && A().ready && Object.values(A().vids).every(v => v.currentTime > 0)')
            page.locator('#bexp').click()
            page.locator('#expGrid').check()
            page.locator('#expGo').click()
            expect(page.locator('#expStatus')).to_contain_text('Saved 5 files', timeout=60000)
            page.locator('#expClose').click()
            page.locator('#pclose').click()
            expect(page.locator('.vtile')).to_have_count(5)
            page.locator('.vtile').first.click()
            page.wait_for_function('document.querySelector("#vwVideo").readyState >= 2')
            page.keyboard.press('2')
            expect(page.locator('#vwInfo')).to_contain_text('Front')
            page.keyboard.press('Escape')
            for width in (390, 760, 1280):
                page.set_viewport_size({'width': width, 'height': 800})
                assert page.evaluate('document.documentElement.scrollWidth === innerWidth'), width
            assert not errors, errors
            browser.close()
        outputs = list((library / 'Lakeshore drive' / 'Merged videos').glob('*.mp4'))
        assert len(outputs) == 5
        for file in outputs:
            duration = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                                      '-of', 'csv=p=0', str(file)]))
            assert abs(duration - 3) < .2, (file, duration)
        for name, checksum in source_files.items():
            for folder in (source, library / 'Lakeshore drive'):
                assert hashlib.sha256((folder / name).read_bytes()).digest() == checksum
    finally:
        app.terminate()
        app.wait()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp))
    print('Passed library, import, four-camera playback, export, merged viewer, and responsive layout checks.')
