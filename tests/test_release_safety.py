"""Safety checks with disposable folders and simulated device APIs only."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

import server
import storage


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.library = Path(self.temp) / 'Library'
        self.library.mkdir()
        self.usb = Path(self.temp) / 'TeslaCam'
        self.enterContext(patch.object(server, 'LIBRARY', str(self.library)))
        self.enterContext(patch.object(server, 'usb_roots', return_value=[str(self.usb)]))
        self.enterContext(patch.object(server, 'MAC', False))

    def test_unrelated_folders_and_years_never_become_delete_targets(self):
        folder = self.library / 'Personal'
        folder.mkdir()
        note = folder / 'taxes.txt'
        note.write_text('test')
        year = self.library / '2026'
        month = year / '2026-12 December'
        month.mkdir(parents=True)
        self.assertEqual(server.scan_library(summary=True), [])
        with patch.object(server, 'recycle') as recycle:
            for item in (folder, year, month, note):
                with self.assertRaises(ValueError): server.delete_paths([str(item)])
            recycle.assert_not_called()
        self.assertTrue(note.exists())

    def test_mixed_folder_and_new_files_protect_whole_event(self):
        event = self.library / 'Drive'
        event.mkdir()
        clip = event / '2026-06-17_21-32-00-front.mp4'
        clip.touch()
        self.assertTrue(server.can_delete_event(str(event)))
        (event / 'report.pdf').touch()
        self.assertFalse(server.can_delete_event(str(event)))
        with patch.object(server, 'recycle') as recycle:
            with self.assertRaises(ValueError): server.delete_paths([str(event)])
            recycle.assert_not_called()
            server.delete_paths([str(clip)])
            recycle.assert_called_once_with([str(clip)])

    def test_delete_rechecks_disk_identity_even_when_bytes_still_match(self):
        src = self.usb / 'SavedClips' / 'Event'
        dest = self.library / 'Event'
        for folder in (src, dest / server.ORIGINALS):
            folder.mkdir(parents=True)
            (folder / 'front.mp4').write_bytes(b'test')
        def check(delete=False):
            return server.verify_usb_import(str(src), str(dest), delete)
        with patch.object(storage, 'physical_disks', side_effect=[{1}, {2}]):
            self.assertFalse(check()['warning'])
        for disks in (({1}, {1}), ({1}, {1, 2}), (set(), {1}), ({1}, set())):
            with patch.object(storage, 'physical_disks', side_effect=list(disks)*2):
                self.assertTrue(check()['warning'])
                with self.assertRaises(ValueError): check(True)
                self.assertTrue((src / 'front.mp4').exists())

    def test_mac_apfs_resolves_backing_physical_disk(self):
        data = [{'APFSContainerReference':'disk3'},
                {'Containers':[{'ContainerReference':'disk3','PhysicalStores':[{'DeviceIdentifier':'disk0s2'}]}]},
                {'ParentWholeDisk':'disk0'}, {'VirtualOrPhysical':'Physical'}]
        with patch.object(storage, 'diskutil', side_effect=data):
            self.assertEqual(storage.mac_disks(str(self.library)), {'disk0'})

    def test_windows_refusal_beats_disappearing_directory(self):
        with patch.object(server, 'usb_roots', return_value=[r'Q:\TeslaCam']), \
             patch.object(storage, 'windows_disk', return_value=(3, 7)), \
             patch.object(server, '_win_safely_remove', return_value='Backup.exe'), \
             patch.object(server, '_win_letter_removed', return_value=True) as probe:
            with self.assertRaisesRegex(RuntimeError, 'Backup.exe'): server.eject_drive('Q:')
            probe.assert_not_called()

    def test_windows_only_ejects_confirmed_usb_disk(self):
        with patch.object(server, 'usb_roots', return_value=[r'Q:\TeslaCam',r'C:\TeslaCam']), \
             patch.dict(os.environ, {'SystemDrive':'C:'}), \
             patch.object(storage, 'windows_disk', side_effect=[(2,17), OSError(), (3,7), (3,7)]), \
             patch.object(server, '_win_safely_remove', return_value=None) as remove, \
             patch.object(server, '_win_letter_removed', return_value=False) as probe, \
             patch.object(server.time, 'sleep'):
            for drive in ('C:', 'Q:', 'Q:', 'Z:'):
                with self.assertRaises((ValueError, RuntimeError)): server.eject_drive(drive)
            remove.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, 'confirm'): server.eject_drive('Q:')
            probe.return_value = True
            self.assertTrue(server.eject_drive('Q:'))
            remove.assert_called_with('Q:', 3)
