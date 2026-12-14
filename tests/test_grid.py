"""Check the rendered frames across actual FFmpeg clip boundaries."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import server


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requires FFmpeg and ffprobe')
class GridTests(unittest.TestCase):
    def test_missing_and_short_recordings_keep_the_next_clip_in_sync(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server, 'LIBRARY', folder):
            event = Path(folder) / 'Test'
            event.mkdir()
            for second, color in enumerate(['red', 'blue']):
                for angle in server.CAMS[:4]:
                    if second == 0 and angle == 'right_repeater': continue
                    length = '0.5' if second == 0 and angle == 'back' else '1'
                    path = event / f'2026-06-17_12-00-0{second}-{angle}.mp4'
                    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color={color}:s=128x96:r=30',
                                    '-t', length, '-c:v', 'libx264', str(path)], check=True)
            segments = server.scan_event_folder(str(event))['segments']
            job = server.start_export(segments, str(event / server.MERGED), 'Test', False, True)
            result = server.JOBS[job['id']]
            deadline = time.monotonic() + 60
            while result['state'] in server.ACTIVE and time.monotonic() < deadline: time.sleep(.05)
            self.assertEqual(result['state'], 'done', result['error'])
            output, = result['outputs']
            self.assertAlmostEqual(server.probe_duration(output), 2, delta=.06)
            red, black, blue = (255, 0, 0), (0, 0, 0), (0, 0, 255)
            for stamp, expected in [('0.25', [red, red, red, black]), ('0.75', [red, black, red, black]),
                                    ('1.25', [blue] * 4)]:
                frame = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', stamp, '-i', output,
                                                 '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
                offsets = [3 * (y * 1920 + x) for y in (360, 1080) for x in (480, 1440)]
                for offset, color in zip(offsets, expected):
                    actual = frame[offset:offset+3]
                    self.assertEqual(len(actual), 3)
                    for channel, wanted in zip(actual, color): self.assertAlmostEqual(channel, wanted, delta=12)
