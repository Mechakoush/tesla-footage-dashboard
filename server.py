"""Tesla Footage Dashboard - a small local server.

Run:  python server.py        then open http://127.0.0.1:8765
Only listens on this PC (127.0.0.1). Library folder = the folder above this one.
"""
import hashlib, json, os, re, secrets, shutil, string, subprocess, sys, threading, time, uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

PORT = int(sys.argv[sys.argv.index('--port') + 1]) if '--port' in sys.argv else 8765
FROZEN = getattr(sys, 'frozen', False)                # True when running as "Tesla Footage.exe"
if FROZEN:
    LIBRARY = os.path.dirname(sys.executable)         # the exe sits in the library folder
    RES = getattr(sys, '_MEIPASS', LIBRARY)           # bundled index.html lives here
    HERE = os.path.join(LIBRARY, '_dashboard')        # ffmpeg (bin) and logs
    if sys.stdout is None:                            # windowed exe has no console: log to a file
        os.makedirs(HERE, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(HERE, 'dashboard.log'), 'a', encoding='utf-8', buffering=1)
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    RES = HERE
    LIBRARY = os.path.dirname(HERE)                   # D:\Videos\Tesla Footage
TOKEN = secrets.token_hex(16)                         # blocks other websites from calling the API
LAST_PING = time.time()                               # the open page pings; the exe exits when nobody is using it

def _version():
    """Build id: written into the exe by build_exe.py; from source, a hash of the code."""
    try:
        with open(os.path.join(RES, 'build_id.txt'), encoding='utf-8') as f: return f.read().strip()
    except OSError: pass
    import hashlib
    h = hashlib.sha1()
    for n in ('server.py', 'index.html'):
        try:
            with open(os.path.join(HERE, n), 'rb') as f: h.update(f.read())
        except OSError: pass
    return 'src-' + h.hexdigest()[:10]
VERSION = _version()
INSTANCE_FILE = os.path.join(HERE, '.instance.json')  # lets a newer copy ask this one to step aside

CAMS = ('front', 'back', 'left_repeater', 'right_repeater', 'left_pillar', 'right_pillar')
CLIP_RE = re.compile(r'^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})-(' + '|'.join(CAMS) + r')\.mp4$', re.I)
PHOTO_EXT = {'.jpg', '.jpeg', '.png', '.heic', '.webp'}
VIDEO_EXT = {'.mp4', '.mov', '.m4v'}
SKIP = {'.ds_store', 'thumbs.db', 'desktop.ini'}

# ---------------------------------------------------------------- helpers
def norm(p): return os.path.normcase(os.path.abspath(p))

def _drive_letters():
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        return [d for i, d in enumerate(string.ascii_uppercase) if mask >> i & 1]
    except Exception: return list(string.ascii_uppercase)

def usb_roots():
    """Every drive that has a TeslaCam folder (the Tesla USB)."""
    out = []
    for d in _drive_letters():
        p = f'{d}:\\TeslaCam'
        try:
            if os.path.isdir(p): out.append(p)
        except OSError: pass
    return out

def _volume_label(drive):
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(f'{drive}\\', buf, 261, None, None, None, None, 0): return buf.value
    except Exception: pass
    return ''

def drive_status():
    """Quick look at each connected Tesla drive (no deep scan): label, space, event counts, newest event."""
    out = []
    for root in usb_roots():
        drive = root[:2]
        info = {'root': root, 'drive': drive, 'label': _volume_label(drive), 'saved': 0, 'sentry': 0, 'newest': None}
        try:
            du = shutil.disk_usage(drive + '\\'); info['total'], info['free'] = du.total, du.free
        except OSError: pass
        for kind, key in (('SavedClips', 'saved'), ('SentryClips', 'sentry')):
            try:
                names = [n for n in os.listdir(os.path.join(root, kind)) if re.match(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$', n)]
                info[key] = len(names)
                if names: info['newest'] = max(info['newest'] or '', max(names))
            except OSError: pass
        out.append(info)
    return out

def eject_drive(drive):
    """Safely remove a Tesla drive (same as 'Eject' in File Explorer)."""
    if not re.fullmatch(r'[A-Z]:', drive or '') or f'{drive}\\TeslaCam' not in usb_roots():
        raise ValueError('Not a connected Tesla drive')
    ps = f"(New-Object -ComObject Shell.Application).Namespace(17).ParseName('{drive}').InvokeVerb('Eject')"
    si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW; si.wShowWindow = 0
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', ps],
                   timeout=30, creationflags=0x08000000, startupinfo=si)
    for _ in range(20):
        if not os.path.isdir(f'{drive}\\TeslaCam'): return True
        time.sleep(0.5)
    raise RuntimeError(f'Windows did not eject {drive}. Close anything using the drive (videos playing, Explorer windows) and try again.')

def allowed_read(p):
    p = norm(p)
    roots = [LIBRARY] + usb_roots() + [r for r in IMPORT_SOURCES]
    return any(p == norm(r) or p.startswith(norm(r) + os.sep) for r in roots)

def allowed_delete(p):
    """Only things inside the library or on the Tesla USB, never the roots themselves."""
    p = norm(p)
    for r in [LIBRARY] + usb_roots():
        r = norm(r)
        if p.startswith(r + os.sep) and not p.startswith(norm(HERE)):
            return True
    return False

def is_usb(p): return any(norm(p).startswith(norm(r) + os.sep) for r in usb_roots())

def recycle(paths):
    """Send files/folders to the Windows Recycle Bin (not available on USB sticks: those are deleted)."""
    usb = [p for p in paths if is_usb(p)]
    pc = [p for p in paths if not is_usb(p) and os.path.exists(p)]
    for p in usb:                                   # no Recycle Bin on USB drives: delete directly (no windows)
        if os.path.isdir(p): shutil.rmtree(p)
        elif os.path.isfile(p): os.remove(p)
    if not pc: return
    # Windows shell call (SHFileOperation) - same as Explorer's Delete, silent, no console window
    import ctypes
    from ctypes import wintypes
    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR), ('pTo', wintypes.LPCWSTR),
                    ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', wintypes.BOOL), ('hNameMappings', ctypes.c_void_p),
                    ('lpszProgressTitle', wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    op = SHFILEOPSTRUCTW(None, FO_DELETE, '\0'.join(os.path.abspath(p) for p in pc) + '\0\0', None,
                         FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI, False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0 or op.fAnyOperationsAborted:
        raise RuntimeError(f'Windows could not move it to the Recycle Bin (code {rc}). Close any window or video using it and try again.')

def read_event_json(path):
    try:
        with open(path, encoding='utf-8-sig') as f: return json.load(f)
    except Exception: return None

def dir_size(p):
    t = 0
    for root, _, files in os.walk(p):
        for f in files:
            try: t += os.path.getsize(os.path.join(root, f))
            except OSError: pass
    return t

def scan_event_folder(path, name=None):
    """Describe one event folder: Tesla clip segments (grouped by start time), photos, other files."""
    segs, photos, videos, others, meta = {}, [], [], [], []
    size, comment = 0, ''
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for f in files:
            if f.lower() in SKIP or f.startswith('._'): continue
            full = os.path.join(root, f)
            try: sz = os.path.getsize(full)
            except OSError: continue
            size += sz
            m = CLIP_RE.match(f)
            ext = os.path.splitext(f)[1].lower()
            if m:
                key = (root, m.group(1))
                s = segs.setdefault(key, {'start': m.group(1), 'dir': root, 'cams': {}, 'size': 0})
                s['cams'][m.group(2).lower()] = full
                s['size'] += sz
            elif f.lower() == 'event.json':
                j = read_event_json(full)
                if j: j['_dir'] = root; meta.append(j)
            elif f.lower() == 'thumb.png':
                continue
            elif f.lower() == NOTES.lower() and root == path:
                try:
                    with open(full, encoding='utf-8-sig') as fh: txt = fh.read()
                    m2 = re.search(r'^Comment:[ \t]*(.*)$', txt, re.M); comment = m2.group(1).strip() if m2 else txt.strip()[:300]
                except OSError: comment = ''
                others.append({'path': full, 'name': f, 'size': sz})
            elif ext in PHOTO_EXT: photos.append({'path': full, 'name': os.path.relpath(full, path), 'size': sz})
            elif ext in VIDEO_EXT: videos.append({'path': full, 'name': os.path.relpath(full, path), 'size': sz})
            else: others.append({'path': full, 'name': os.path.relpath(full, path), 'size': sz})
    seglist = sorted(segs.values(), key=lambda s: (s['start'], s['dir']))
    for s in seglist: s['sub'] = os.path.relpath(s['dir'], path) if s['dir'] != path else ''
    return {
        'name': name or os.path.basename(path), 'path': path, 'size': size,
        'segments': seglist, 'photos': sorted(photos, key=lambda x: x['name']),
        'videos': sorted(videos, key=lambda x: x['name']), 'others': others, 'events': meta,
        'first': seglist[0]['start'] if seglist else None, 'last': seglist[-1]['start'] if seglist else None,
        'mtime': os.path.getmtime(path), 'comment': comment,
    }

YEAR_RE, MONTH_RE = re.compile(r'^\d{4}$'), re.compile(r'^\d{4}-\d{2}( .*)?$')

def scan_library():
    """Events at the top of the library, or organized as Library\\YYYY\\YYYY-MM Month\\<event>."""
    out = []
    def walk(folder, depth):
        for n in sorted(os.listdir(folder)):
            p = os.path.join(folder, n)
            if not os.path.isdir(p) or n.startswith(('_', '.')): continue
            if depth == 0 and YEAR_RE.match(n): walk(p, 1)
            elif depth == 1 and MONTH_RE.match(n): walk(p, 2)
            else:
                ev = scan_event_folder(p)
                ev['organized'] = depth > 0
                out.append(ev)
    walk(LIBRARY, 0)
    return out

def scan_usb():
    out = []
    for root in usb_roots():
        for kind in ('SavedClips', 'SentryClips'):
            kp = os.path.join(root, kind)
            if not os.path.isdir(kp): continue
            for n in sorted(os.listdir(kp)):
                p = os.path.join(kp, n)
                if not os.path.isdir(p): continue
                ev = scan_event_folder(p, name=n)
                ev['kind'] = kind
                ev['meta'] = ev['events'][0] if ev['events'] else {}
                del ev['events']
                out.append(ev)
        rc = os.path.join(root, 'RecentClips')
        if os.path.isdir(rc):
            ev = scan_event_folder(rc, name='RecentClips (rolling last hour)')
            if ev['segments']:
                ev['kind'] = 'RecentClips'; ev['meta'] = {}; del ev['events']; out.append(ev)
    return out

# ---------------------------------------------------------------- imports (background copies)
JOBS = {}
IMPORT_SOURCES = set()      # folders the user chose to import from (so the page may preview them)
LOCK = threading.Lock()

def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*]+', ' ', s).strip().rstrip('.')
    return re.sub(r'\s+', ' ', s)[:120] or 'Imported'

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
ORIGINALS, MERGED, NOTES = 'Original clips', 'Merged videos', 'Notes.txt'

def organized_dir(date):
    """Library\\2026\\2026-06 June for a YYYY-MM-DD date (or the library itself if there is none)."""
    m = re.match(r'(\d{4})-(\d{2})', date or '')
    if not m: return LIBRARY
    return os.path.join(LIBRARY, m.group(1), f'{m.group(1)}-{m.group(2)} {MONTHS[int(m.group(2)) - 1]}')

def start_import(src, name, date=None, comment='', separate=False, grid=False, organized=False):
    if not os.path.isdir(src): raise ValueError(f'Folder not found: {src}')
    comment = re.sub(r'\s+', ' ', comment or '').strip()
    base = organized_dir(date) if organized else LIBRARY
    dest = os.path.join(base, safe_name(name + (f' - {comment}' if comment else '')))
    # an event folder that so far only holds exported videos: put the originals into it instead of making "(2)"
    reuse = organized and os.path.isdir(dest) and not os.path.exists(os.path.join(dest, ORIGINALS)) and \
            all(n in (MERGED, NOTES) for n in os.listdir(dest))
    if os.path.exists(dest) and not reuse:
        i = 2
        while os.path.exists(f'{dest} ({i})'): i += 1
        dest = f'{dest} ({i})'
    into = os.path.join(dest, ORIGINALS) if organized else dest
    jid = uuid.uuid4().hex[:8]
    job = {'id': jid, 'src': src, 'dest': dest, 'name': os.path.basename(dest), 'state': 'counting',
           'total': 0, 'done': 0, 'files': 0, 'error': None, 'started': time.time()}
    JOBS[jid] = job

    def after_copy():
        if organized and not (reuse and os.path.exists(os.path.join(dest, NOTES)) and not comment):
            with open(os.path.join(dest, NOTES), 'w', encoding='utf-8') as f:
                f.write(f'Comment: {comment}\n' if comment else 'Comment:\n')
                f.write(f'Event: {name}\nImported: {time.strftime("%Y-%m-%d %H:%M")}\nFrom: {src}\n')
        if separate or grid:                              # make the merged videos from the copied clips
            segs = [{'start': s['start'], 'cams': s['cams']} for s in scan_event_folder(dest)['segments']]
            if segs:
                ex = start_export(segs, os.path.join(dest, MERGED), name, separate, grid, stem=os.path.basename(dest))
                JOBS[ex['id']]['for_src'] = src; job['export'] = ex['id']

    def run():
        try:
            items = []
            for root, dirs, files in os.walk(src):
                dirs[:] = [d for d in dirs if not d.startswith('.')]
                for f in files:
                    if f.lower() in SKIP or f.startswith('._'): continue
                    full = os.path.join(root, f)
                    items.append((full, os.path.getsize(full)))
            job['total'] = sum(s for _, s in items); job['state'] = 'copying'
            for full, sz in items:
                target = os.path.join(into, os.path.relpath(full, src))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(full, 'rb') as fi, open(target, 'wb') as fo:
                    while True:
                        b = fi.read(4 * 1024 * 1024)
                        if not b: break
                        fo.write(b); job['done'] += len(b)
                shutil.copystat(full, target)
                if os.path.getsize(target) != sz: raise IOError(f'Size mismatch on {target}')
                job['files'] += 1
            after_copy()
            job['state'] = 'done'
        except Exception as e:
            job['state'] = 'error'; job['error'] = str(e)
    threading.Thread(target=run, daemon=True).start()
    return job

# ---------------------------------------------------------------- exports (ffmpeg)
# ---- small cached photo thumbnails, so a grid of 12-megapixel photos scrolls smoothly
THUMB_DIR = os.path.join(HERE, '.thumbs')
THUMB_LOCK = threading.Semaphore(3)
def make_thumb(p, width=480):
    st = os.stat(p)
    key = hashlib.sha1(f'{os.path.normcase(p)}|{st.st_size}|{st.st_mtime_ns}|{width}'.encode()).hexdigest()
    out = os.path.join(THUMB_DIR, key + '.jpg')
    if os.path.exists(out): return out
    os.makedirs(THUMB_DIR, exist_ok=True)
    tmp = out + f'.{threading.get_ident()}.tmp'
    with THUMB_LOCK:
        if os.path.exists(out): return out
        try:
            from PIL import Image, ImageOps
            with Image.open(p) as im:
                im.draft('RGB', (width * 2, width * 2))           # fast JPEG decode at reduced size
                im = ImageOps.exif_transpose(im).convert('RGB')    # keep phone photos the right way up
                im.thumbnail((width, width * 2))
                im.save(tmp, 'JPEG', quality=82)
        except ImportError:
            ff = find_tool('ffmpeg')
            if not ff: return None
            subprocess.run([ff, '-v', 'error', '-y', '-i', p, '-vf', f'scale={width}:-2', '-frames:v', '1', '-f', 'mjpeg', tmp],
                           creationflags=0x08000000, timeout=60)
        except Exception as e:
            print(f'thumb failed {p}: {e}'); return None
        if not os.path.exists(tmp): return None
        os.replace(tmp, out)
    return out

def find_tool(name):
    for root, _, files in os.walk(os.path.join(HERE, 'bin')):
        if f'{name}.exe' in files: return os.path.join(root, f'{name}.exe')
    return shutil.which(name)

def probe_duration(path):
    fp = find_tool('ffprobe')
    try:
        r = subprocess.run([fp, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                           capture_output=True, text=True, timeout=30, creationflags=0x08000000)
        return float(r.stdout.strip())
    except Exception: return 60.0

def concat_list(paths):
    import tempfile
    fd, lp = tempfile.mkstemp(suffix='.txt', prefix='teslaconcat_')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        for p in paths: f.write("file '" + p.replace("'", "'\\''") + "'\n")
    return lp

def run_ffmpeg(args, job, total_sec, base_done, weight):
    """Run ffmpeg, updating job['done'] (0..100) from its -progress output."""
    ff = find_tool('ffmpeg')
    p = subprocess.Popen([ff, '-hide_banner', '-v', 'error', '-y', '-progress', 'pipe:1', '-nostats'] + args,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=0x08000000)
    job['_proc'] = p
    for line in p.stdout:
        if line.startswith('out_time_us=') and total_sec > 0:
            try: job['done'] = min(99.0, base_done + weight * int(line.split('=')[1]) / 1e6 / total_sec)
            except ValueError: pass
    err = p.stderr.read(); p.wait()
    if p.returncode != 0: raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f'ffmpeg failed ({p.returncode})')

def start_export(segs, out_dir, title, separate, grid, stem=None):
    if not find_tool('ffmpeg'): raise RuntimeError('ffmpeg not found in _dashboard\\bin')
    for s in segs:
        for p in s['cams'].values():
            if not allowed_read(p) or not os.path.isfile(p): raise ValueError(f'Not allowed / missing: {p}')
    if not norm(out_dir).startswith(norm(LIBRARY) + os.sep): raise ValueError('Exports must go inside the library')
    os.makedirs(out_dir, exist_ok=True)
    first, last = segs[0]['start'], segs[-1]['start']
    stem = stem or safe_name(f'{title} - {first}' + (f' to {last[11:]}' if last != first else ''))
    jid = uuid.uuid4().hex[:8]
    job = {'id': jid, 'kind': 'export', 'name': stem, 'src': f'{len(segs)} clips', 'dest': out_dir, 'state': 'preparing',
           'total': 100, 'done': 0, 'files': 0, 'outputs': [], 'error': None, 'started': time.time()}
    JOBS[jid] = job

    def run():
        try:
            cams_present = [c for c in ('front', 'back', 'left_repeater', 'right_repeater', 'left_pillar', 'right_pillar')
                            if any(c in s['cams'] for s in segs)]
            # durations (front if present) for progress
            dur = {}
            for s in segs:
                k = 'front' if 'front' in s['cams'] else next(iter(s['cams']))
                dur[s['start']] = probe_duration(s['cams'][k])
            steps = (len(cams_present) if separate else 0) + (3 if grid else 0)   # grid counts as heavier
            step_w = 100.0 / max(steps, 1); done_w = 0.0
            job['state'] = 'exporting'
            if separate:
                for cam in cams_present:
                    files = [s['cams'][cam] for s in segs if cam in s['cams']]
                    tot = sum(dur[s['start']] for s in segs if cam in s['cams'])
                    lp = concat_list(files)
                    out = os.path.join(out_dir, f'{stem} - {cam}.mp4')
                    job['step'] = f'{cam} camera'
                    try: run_ffmpeg(['-f', 'concat', '-safe', '0', '-i', lp, '-c', 'copy', '-movflags', '+faststart', out], job, tot, done_w, step_w)
                    finally: os.remove(lp)
                    done_w += step_w; job['outputs'].append(out); job['files'] += 1
            if grid:
                four = ('front', 'back', 'left_repeater', 'right_repeater')
                gsegs = [s for s in segs if all(c in s['cams'] for c in four)]
                if not gsegs: raise RuntimeError('No clips have all 4 cameras, so a grid video is not possible')
                tot = sum(dur[s['start']] for s in gsegs)
                lists = [concat_list([s['cams'][c] for s in gsegs]) for c in four]
                out = os.path.join(out_dir, f'{stem} - 4 cameras.mp4')
                inputs = []
                for lp in lists: inputs += ['-f', 'concat', '-safe', '0', '-i', lp]
                flt = ';'.join(f'[{i}:v]fps=30,scale=960:720,setsar=1[v{i}]' for i in range(4)) + \
                      ';[v0][v1][v2][v3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0:shortest=1[v]'
                job['step'] = '4-camera grid'
                base = inputs + ['-filter_complex', flt, '-map', '[v]', '-movflags', '+faststart']
                try:
                    try: run_ffmpeg(base + ['-c:v', 'h264_nvenc', '-preset', 'p5', '-cq', '23', '-b:v', '0', out], job, tot, done_w, step_w * 3)
                    except RuntimeError:
                        job['step'] = '4-camera grid (CPU)'
                        run_ffmpeg(base + ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', out], job, tot, done_w, step_w * 3)
                finally:
                    for lp in lists: os.remove(lp)
                job['outputs'].append(out); job['files'] += 1
            job['done'] = 100; job['state'] = 'done'
        except Exception as e:
            job['state'] = 'error'; job['error'] = str(e)
        finally:
            job.pop('_proc', None)
    threading.Thread(target=run, daemon=True).start()
    return {k: v for k, v in job.items() if not k.startswith('_')}

# ---------------------------------------------------------------- HTTP
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        try:
            if u.path in ('/', '/index.html'):
                with open(os.path.join(RES, 'index.html'), encoding='utf-8') as f:
                    html = f.read().replace('__TOKEN__', TOKEN).replace('__LIBRARY__', json.dumps(LIBRARY))
                b = html.encode()
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
            elif u.path == '/api/library': self.send_json({'library': LIBRARY, 'events': scan_library()})
            elif u.path == '/api/drives': self.send_json(drive_status())
            elif u.path == '/api/usb':self.send_json({'roots': usb_roots(), 'events': scan_usb()})
            elif u.path == '/api/version': self.send_json({'version': VERSION, 'pid': os.getpid()})
            elif u.path == '/api/ping':
                global LAST_PING; LAST_PING = time.time(); self.send_json({'ok': True})
            elif u.path == '/api/jobs': self.send_json([{k: v for k, v in j.items() if not k.startswith('_')} for j in JOBS.values()])
            elif u.path == '/media': self.serve_file(q.get('p', [''])[0])
            elif u.path == '/thumb':
                p = q.get('p', [''])[0]
                if not p or not allowed_read(p) or not os.path.isfile(p): return self.send_error(404)
                t = make_thumb(p)
                if not t: return self.serve_file(p)                 # no thumbnailer: send the photo itself
                data = open(t, 'rb').read()
                self.send_response(200); self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Cache-Control', 'max-age=86400'); self.send_header('Content-Length', str(len(data)))
                self.end_headers(); self.wfile.write(data)
            else: self.send_error(404)
        except (ConnectionError, BrokenPipeError): pass
        except Exception as e: self.send_json({'error': str(e)}, 500)

    def serve_file(self, p):
        if not p or not allowed_read(p) or not os.path.isfile(p): return self.send_error(404)
        size = os.path.getsize(p)
        ext = os.path.splitext(p)[1].lower()
        ctype = {'.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/quicktime', '.jpg': 'image/jpeg',
                 '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}.get(ext, 'application/octet-stream')
        start, end = 0, size - 1
        rng = self.headers.get('Range')
        if rng and rng.startswith('bytes='):
            a, _, b = rng[6:].partition('-')
            if a: start = int(a); end = int(b) if b else size - 1
            else: start = size - int(b)
            end = min(end, size - 1)
            self.send_response(206); self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', ctype); self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1)); self.end_headers()
        with open(p, 'rb') as f:
            f.seek(start); left = end - start + 1
            while left > 0:
                b = f.read(min(1024 * 1024, left))
                if not b: break
                self.wfile.write(b); left -= len(b)

    def do_POST(self):
        if self.headers.get('X-Token') != TOKEN: return self.send_json({'error': 'bad token'}, 403)
        n = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(n) or b'{}')
        u = urlparse(self.path).path
        try:
            if u == '/api/delete':
                paths = body.get('paths') or []
                bad = [p for p in paths if not allowed_delete(p)]
                if bad: return self.send_json({'error': 'Not allowed to delete: ' + ', '.join(bad)}, 400)
                with LOCK: recycle(paths)
                self.send_json({'ok': True, 'deleted': len(paths), 'permanent': any(is_usb(p) for p in paths)})
            elif u == '/api/import':
                src = (body.get('src') or '').strip().strip('"')
                IMPORT_SOURCES.add(src)
                job = start_import(src, body.get('name') or os.path.basename(src.rstrip('\\/')), date=body.get('date'),
                                   comment=body.get('comment', ''), separate=bool(body.get('separate')),
                                   grid=bool(body.get('grid')), organized=bool(body.get('organized')))
                self.send_json(job)
            elif u == '/api/quit':                # a newer version is starting
                if any(j['state'] in ('counting', 'copying', 'preparing', 'exporting') for j in JOBS.values()):
                    return self.send_json({'error': 'busy'}, 409)
                self.send_json({'ok': True})
                threading.Timer(0.3, lambda: os._exit(0)).start()
            elif u == '/api/eject':
                self.send_json({'ok': eject_drive(body.get('drive'))})
            elif u == '/api/export':
                out_dir = body.get('outDir') or os.path.join(LIBRARY, 'Exports')
                self.send_json(start_export(body['segs'], out_dir, body.get('title') or 'Export',
                                            bool(body.get('separate', True)), bool(body.get('grid'))))
            elif u == '/api/reveal':
                p = body.get('path', '')
                if allowed_read(p): subprocess.Popen(['explorer', '/select,', p] if os.path.isfile(p) else ['explorer', p])
                self.send_json({'ok': True})
            else: self.send_error(404)
        except Exception as e: self.send_json({'error': str(e)}, 500)

def open_window(url):
    """Open the dashboard in its own app window (Chrome or Edge, no tabs/address bar); fall back to the browser."""
    for exe in (r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
                os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'),
                r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                r'C:\Program Files\Microsoft\Edge\Application\msedge.exe'):
        if os.path.isfile(exe):
            subprocess.Popen([exe, f'--app={url}', '--window-size=1500,950']); return
    import webbrowser; webbrowser.open(url)

def _get(path):
    import urllib.request
    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}{path}', timeout=2) as r: return r.status, r.read()

def running_version():
    """None if nothing is running; '' for an older build that has no /api/version; else its version."""
    import urllib.error
    try: _get('/api/ping')
    except Exception: return None
    try: return json.loads(_get('/api/version')[1]).get('version', '')
    except urllib.error.HTTPError: return ''
    except Exception: return ''

def _port_owner():
    try:
        out = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, text=True, timeout=10, creationflags=0x08000000).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[1].endswith(f':{PORT}') and parts[3] == 'LISTENING': return int(parts[4])
    except Exception: pass
    return None

def replace_old_instance():
    """Ask the running (older) copy to quit; for builds without /api/quit, stop it if it is this app."""
    import urllib.request
    asked = False
    try:
        with open(INSTANCE_FILE, encoding='utf-8') as f: inst = json.load(f)
        req = urllib.request.Request(f'http://127.0.0.1:{PORT}/api/quit', data=b'{}', method='POST',
                                     headers={'X-Token': inst['token'], 'Content-Type': 'application/json'})
        urllib.request.urlopen(req, timeout=3); asked = True
    except Exception as e:
        if getattr(e, 'code', None) == 409: return False          # it is busy importing/exporting: keep it
    if not asked:
        pid = _port_owner()
        if pid:
            out = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'], capture_output=True, text=True,
                                 creationflags=0x08000000).stdout.lower()
            if 'tesla footage' in out or 'python' in out:          # only ever stop our own app
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, creationflags=0x08000000)
    for _ in range(30):
        if running_version() is None: return True
        time.sleep(0.2)
    return False

def write_instance():
    try:
        with open(INSTANCE_FILE, 'w', encoding='utf-8') as f: json.dump({'pid': os.getpid(), 'token': TOKEN, 'version': VERSION}, f)
    except OSError: pass

def idle_watchdog(limit=120):
    """Exe mode: quit when no dashboard page has pinged for `limit` seconds and nothing is copying/exporting."""
    while True:
        time.sleep(15)
        busy = any(j['state'] in ('counting', 'copying', 'preparing', 'exporting') for j in JOBS.values())
        if not busy and time.time() - LAST_PING > limit:
            print('No dashboard window open - exiting.'); os._exit(0)

if __name__ == '__main__':
    url = f'http://127.0.0.1:{PORT}'
    rv = running_version()
    if rv is not None:
        if rv == VERSION or not replace_old_instance():   # same version (or old one is busy): just show a window
            if '--no-browser' not in sys.argv: open_window(url)
            sys.exit(0)
        print(f'Replaced an older running version ({rv or "unknown"}) with {VERSION}')
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
    write_instance()
    print(f'Tesla Footage Dashboard running at {url}  (library: {LIBRARY})')
    if not FROZEN: print('Leave this window open while you use it. Close it to stop.')
    if FROZEN or '--auto-exit' in sys.argv:
        threading.Thread(target=idle_watchdog, daemon=True).start()
    if '--no-browser' not in sys.argv: open_window(url)
    srv.serve_forever()
