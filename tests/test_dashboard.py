"""Regression checks for the local library and native platform adapters."""
import concurrent.futures
from http.server import ThreadingHTTPServer
from pathlib import Path
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import server


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = self.root / 'Library'
        self.library.mkdir()
        self.enterContext(patch.object(server, 'LIBRARY', str(self.library)))
        self.enterContext(patch.object(server, 'usb_roots', return_value=[]))

    def test_concurrent_imports_get_distinct_complete_destinations(self):
        source = self.root / 'Drive'
        source.mkdir()
        clip = '2026-06-17_21-32-00-front.mp4'
        (source / clip).write_bytes(b'test original')
        def start(_):
            return server.start_import(str(source), 'Honk', date='2026-06-17', organized=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            jobs = list(pool.map(start, range(2)))
        deadline = time.monotonic() + 5
        while any(j['state'] not in ('done', 'error') for j in jobs) and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual({j['name'] for j in jobs}, {'Honk', 'Honk (2)'})
        self.assertEqual([j['state'] for j in jobs], ['done', 'done'])
        for event in server.scan_library():
            target = Path(event['segments'][0]['cams']['front'])
            self.assertEqual(target.read_bytes(), (source / clip).read_bytes())
            self.assertEqual(target.stat().st_mtime_ns, (source / clip).stat().st_mtime_ns)

    def test_empty_folder_import(self):
        src = self.root / 'Empty'
        src.mkdir()
        job = server.start_import(str(src), 'Empty')
        deadline = time.monotonic() + 3
        while job['state'] in server.ACTIVE and time.monotonic() < deadline: time.sleep(.01)
        self.assertEqual(job['state'], 'done')
        self.assertTrue(Path(job['dest']).is_dir())

    def test_range_requests_used_by_video_players(self):
        fixture = self.library / 'clip.mp4'
        fixture.write_bytes(b'0123456789')
        http = ThreadingHTTPServer(('127.0.0.1', 0), server.H)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        url = f'http://127.0.0.1:{http.server_port}/media?' + urlencode({'p': str(fixture)})
        for spec, content in [('1-3', b'123'), ('8-', b'89'), ('-100', b'0123456789')]:
            with urlopen(Request(url, headers={'Range': 'bytes=' + spec})) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.read(), content)
        for spec in ('10-', '5-3', '-0'):
            with self.assertRaises(HTTPError) as result:
                urlopen(Request(url, headers={'Range': 'bytes=' + spec}))
            self.assertEqual(result.exception.code, 416)
            self.assertEqual(result.exception.headers['Content-Range'], 'bytes */10')
            result.exception.close()

    def test_library_media_reads_skip_drive_discovery(self):
        with patch.object(server, 'usb_roots') as drives:
            self.assertTrue(server.allowed_read(str(self.library / 'clip.mp4')))
            drives.assert_not_called()

    def test_export_cleanup_preserves_originals_and_active_exports(self):
        dest = self.library / 'Event' / server.MERGED
        work = dest / server.EXPORT_WORK
        work.mkdir(parents=True)
        orphan = work / f'{server.EXPORT_HOST}-1234-{"a" * 32}.mp4.part'
        active = work / f'{server.EXPORT_HOST}-{os.getpid()}-{"b" * 32}.mp4.part'
        original = self.library / 'Event' / server.ORIGINALS / 'user-copy.mp4.part'
        original.parent.mkdir()
        kept = [original, dest / 'existing.mp4.part', active, work / 'unrelated.mp4.part']
        for p in [orphan, *kept]: p.write_bytes(b'keep unless owned and abandoned')
        with patch.object(server, 'process_finished', side_effect=lambda pid: pid != os.getpid()):
            server.clean_partials()
        self.assertFalse(orphan.exists())
        self.assertTrue(all(p.exists() for p in kept))

    def test_verified_delete_rechecks_all_files_before_removing_any(self):
        usb = self.root / 'TeslaCam'
        src = usb / 'SavedClips' / 'Event'
        src.mkdir(parents=True)
        saved = self.library / 'Event' / server.ORIGINALS
        saved.mkdir(parents=True)
        for folder in (src, saved):
            (folder / 'front.mp4').write_bytes(b'front')
            (folder / 'rear.mp4').write_bytes(b'rear')
        with patch.object(server, 'usb_roots', return_value=[str(usb)]):
            check = lambda delete=False: server.verify_usb_import(str(src), str(saved.parent), delete)
            self.assertEqual(check()['files'], 2)
            (saved / 'rear.mp4').write_bytes(b'xxxx')
            with self.assertRaises(ValueError): check(True)
            self.assertEqual((src / 'front.mp4').read_bytes(), b'front')
            self.assertTrue((src / 'rear.mp4').exists())
            (saved / 'rear.mp4').write_bytes(b'rear')
            (src / 'new.mp4').touch()
            with self.assertRaises(ValueError): check(True)
            (saved / 'new.mp4').touch()
            (src / '.DS_Store').touch()
            with patch.object(server.storage, 'physical_disks', side_effect=[{1}, {2}]):
                self.assertTrue(check(True)['deleted'])
            self.assertEqual([p.name for p in src.iterdir()], ['.DS_Store'])
            self.assertEqual((saved / 'rear.mp4').read_bytes(), b'rear')
            with self.assertRaises(ValueError): server.verify_usb_import(str(usb), str(saved.parent), True)

    def test_active_copy_protects_source_children_and_destination(self):
        source = self.root / 'TeslaCam' / 'SavedClips' / 'Event'
        source.mkdir(parents=True)
        clip = source / 'front.mp4'
        clip.write_bytes(b'original')
        entered = threading.Event()
        resume = threading.Event()

        def pause_copy(*args):
            entered.set()
            resume.wait(5)

        with patch.object(server, 'usb_roots', return_value=[str(source.parents[1])]), \
             patch.object(server.shutil, 'copystat', side_effect=pause_copy), \
             patch.object(server, 'recycle') as recycle:
            job = server.start_import(str(source), 'Test')
            try:
                self.assertTrue(entered.wait(3))
                for target in (clip, source, source.parent, job['dest']):
                    with self.assertRaisesRegex(ValueError, 'using this footage'):
                        server.delete_paths([str(target)])
                recycle.assert_not_called()
            finally:
                resume.set()
                deadline = time.monotonic() + 3
                while job['state'] == 'copying' and time.monotonic() < deadline: time.sleep(.01)
            self.assertEqual(job['state'], 'done')

    def test_queued_exports_protect_inputs_but_allow_verifying_saved_originals(self):
        usb = self.root / 'TeslaCam'
        src = usb / 'SavedClips' / 'Event'
        saved = self.library / 'Event' / server.ORIGINALS
        for folder in (src, saved):
            folder.mkdir(parents=True)
            (folder / 'front.mp4').write_bytes(b'original')
        entered, resume = threading.Event(), threading.Event()

        def pause_probe(path):
            entered.set()
            resume.wait(5)
            return 1

        def export(folder, title):
            segments = [{'start': '2026-06-17_12-00-00', 'cams': {'front': str(folder / 'front.mp4')}}]
            return server.start_export(segments, str(saved.parent / server.MERGED), title, True, False)

        with patch.object(server, 'usb_roots', return_value=[str(usb)]), \
             patch.object(server, 'find_tool', return_value='ffmpeg'), \
             patch.object(server, 'probe_duration', side_effect=pause_probe), \
             patch.object(server, 'run_ffmpeg'):
            first = export(saved, 'Saved')
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(server.verify_usb_import(str(src), str(saved.parent))['files'], 1)
                second = export(src, 'USB')
                self.assertEqual(second['state'], 'queued')
                with self.assertRaisesRegex(ValueError, 'using this footage'):
                    server.verify_usb_import(str(src), str(saved.parent), delete=True)
                self.assertTrue((src / 'front.mp4').exists())
            finally:
                resume.set()
                server.EXPORTS.submit(lambda: None).result(timeout=5)
            for job in (first, second):
                self.assertEqual(server.JOBS[job['id']]['state'], 'done')

    def test_bulk_delete_stays_on_selected_drive(self):
        roots = [str(self.root / drive / 'TeslaCam') for drive in ('A', 'B')]
        a, b = [os.path.join(root, 'SavedClips', 'Event') for root in roots]
        with patch.object(server, 'usb_roots', return_value=roots), patch.object(server, 'recycle') as recycle:
            for paths in ([a, b], [b], [a, str(self.library / 'Other')]):
                with self.assertRaises(ValueError): server.delete_paths(paths, roots[0])
            recycle.assert_not_called()
            server.delete_paths([a], roots[0])
            recycle.assert_called_once_with([a])

    def test_usb_cache_reuses_unchanged_events_and_detects_new_files(self):
        drive = self.root / 'TeslaCam'
        event = drive / 'SavedClips' / 'Event'
        event.mkdir(parents=True)
        (event / 'photo.jpg').write_bytes(b'one')
        with patch.object(server, 'usb_roots', return_value=[str(drive)]), \
             patch.object(server, 'scan_event_folder', wraps=server.scan_event_folder) as scan:
            first = server.scan_usb()
            self.assertEqual(first, server.scan_usb())
            self.assertEqual(scan.call_count, 1)
            (event / 'second.jpg').write_bytes(b'two')
            self.assertEqual(len(server.scan_usb()[0]['photos']), 2)
            self.assertEqual(scan.call_count, 2)

    def test_summary_omits_camera_paths(self):
        event = self.library / 'Drive'
        event.mkdir()
        for camera in ('front', 'back'):
            (event / f'2026-06-17_21-32-00-{camera}.mp4').touch()
        (event / 'photo.jpg').touch()
        summary, = server.scan_library(summary=True)
        self.assertEqual((summary['segments'], summary['photos']), (1, 1))
        self.assertNotIn('front.mp4', str(summary))
        self.assertEqual(len(server.scan_library()[0]['segments'][0]['cams']), 2)

    def test_mac_drive_status_and_eject(self):
        volume = self.root / 'Tesla USB'
        root = volume / 'TeslaCam'
        (root / 'SavedClips' / '2026-06-17_21-32-00').mkdir(parents=True)
        with patch.object(server, 'MAC', True), patch.object(server, 'usb_roots', return_value=[str(root)]):
            drive, = server.drive_status()
            self.assertEqual((drive['drive'], drive['label'], drive['saved']), (str(volume), 'Tesla USB', 1))
            with patch('server.subprocess.run') as run:
                run.return_value.returncode = 0
                self.assertTrue(server.eject_drive(str(volume)))
                self.assertEqual(run.call_args.args[0], ['/usr/sbin/diskutil', 'eject', str(volume)])
                with self.assertRaises(ValueError): server.eject_drive(str(self.root))

    def test_windows_drive_status(self):
        with patch.object(server, 'MAC', False), patch.object(server, 'usb_roots', return_value=[r'E:\TeslaCam']):
            drive, = server.drive_status()
            self.assertEqual(drive['drive'], 'E:')


if __name__ == '__main__':
    unittest.main()
