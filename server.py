"""Tesla Footage Dashboard - a small local server.

Run:  python server.py        then open http://127.0.0.1:8765
Only listens on this PC (127.0.0.1). Library folder = the folder above this one.
"""
import json, os, re, secrets, shutil, string, subprocess, sys, threading, time, uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY = os.path.dirname(HERE)                       # D:\Videos\Tesla Footage
TOKEN = secrets.token_hex(16)                         # blocks other websites from calling the API

CAMS = ('front', 'back', 'left_repeater', 'right_repeater', 'left_pillar', 'right_pillar')
CLIP_RE = re.compile(r'^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})-(' + '|'.join(CAMS) + r')\.mp4$', re.I)
PHOTO_EXT = {'.jpg', '.jpeg', '.png', '.heic', '.webp'}
VIDEO_EXT = {'.mp4', '.mov', '.m4v'}
SKIP = {'.ds_store', 'thumbs.db', 'desktop.ini'}

# ---------------------------------------------------------------- helpers
def norm(p): return os.path.normcase(os.path.abspath(p))

def usb_roots():
    """Every drive that has a TeslaCam folder (the Tesla USB)."""
    out = []
    for d in string.ascii_uppercase:
        p = f'{d}:\\TeslaCam'
        try:
            if os.path.isdir(p): out.append(p)
        except OSError: pass
    return out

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
    ps = ["Add-Type -AssemblyName Microsoft.VisualBasic"]
    for p in paths:
        q = p.replace("'", "''")
        if os.path.isdir(p):
            ps.append(f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory('{q}','OnlyErrorDialogs','SendToRecycleBin')")
        elif os.path.isfile(p):
            ps.append(f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{q}','OnlyErrorDialogs','SendToRecycleBin')")
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', '; '.join(ps)],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0: raise RuntimeError(r.stderr.strip() or 'delete failed')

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
    size = 0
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
        'mtime': os.path.getmtime(path),
    }

def scan_library():
    out = []
    for n in sorted(os.listdir(LIBRARY)):
        p = os.path.join(LIBRARY, n)
        if os.path.isdir(p) and not n.startswith(('_', '.')):
            out.append(scan_event_folder(p))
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

def start_import(src, name):
    if not os.path.isdir(src): raise ValueError(f'Folder not found: {src}')
    dest = os.path.join(LIBRARY, safe_name(name))
    if os.path.exists(dest):
        i = 2
        while os.path.exists(f'{dest} ({i})'): i += 1
        dest = f'{dest} ({i})'
    jid = uuid.uuid4().hex[:8]
    job = {'id': jid, 'src': src, 'dest': dest, 'name': os.path.basename(dest), 'state': 'counting',
           'total': 0, 'done': 0, 'files': 0, 'error': None, 'started': time.time()}
    JOBS[jid] = job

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
                target = os.path.join(dest, os.path.relpath(full, src))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(full, 'rb') as fi, open(target, 'wb') as fo:
                    while True:
                        b = fi.read(4 * 1024 * 1024)
                        if not b: break
                        fo.write(b); job['done'] += len(b)
                shutil.copystat(full, target)
                if os.path.getsize(target) != sz: raise IOError(f'Size mismatch on {target}')
                job['files'] += 1
            job['state'] = 'done'
        except Exception as e:
            job['state'] = 'error'; job['error'] = str(e)
    threading.Thread(target=run, daemon=True).start()
    return job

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
                with open(os.path.join(HERE, 'index.html'), encoding='utf-8') as f:
                    html = f.read().replace('__TOKEN__', TOKEN).replace('__LIBRARY__', json.dumps(LIBRARY))
                b = html.encode()
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
            elif u.path == '/api/library': self.send_json({'library': LIBRARY, 'events': scan_library()})
            elif u.path == '/api/usb': self.send_json({'roots': usb_roots(), 'events': scan_usb()})
            elif u.path == '/api/jobs': self.send_json(list(JOBS.values()))
            elif u.path == '/media': self.serve_file(q.get('p', [''])[0])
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
                job = start_import(src, body.get('name') or os.path.basename(src.rstrip('\\/')))
                self.send_json(job)
            elif u == '/api/reveal':
                p = body.get('path', '')
                if allowed_read(p): subprocess.Popen(['explorer', '/select,', p] if os.path.isfile(p) else ['explorer', p])
                self.send_json({'ok': True})
            else: self.send_error(404)
        except Exception as e: self.send_json({'error': str(e)}, 500)

if __name__ == '__main__':
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
    print(f'Tesla Footage Dashboard running at http://127.0.0.1:{PORT}  (library: {LIBRARY})')
    print('Leave this window open while you use it. Close it to stop.')
    if '--no-browser' not in sys.argv:
        import webbrowser; webbrowser.open(f'http://127.0.0.1:{PORT}')
    srv.serve_forever()
