"""Tesla Footage Dashboard - a small local server.

Run:  python server.py        then open http://127.0.0.1:8765
Only listens on this PC (127.0.0.1). Uses a dedicated footage library by default.
"""
import hashlib, json, os, re, secrets, shutil, string, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
# The bundled Mac interpreter uses -I and excludes the script directory.
if sys.platform == 'darwin' and sys.flags.isolated:
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import storage
from datetime import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
# Load everything up front. The exe reads modules from its own file the first time they are used, so a module
# first used after the exe was rebuilt (replaced on disk) would be read from the new file and fail.
import ctypes, urllib.request, urllib.error, tempfile, webbrowser, socket, stat
if os.name == 'nt': import ctypes.wintypes                             # Windows-only (Recycle Bin, eject)
try:
    from PIL import Image, ImageOps, JpegImagePlugin, PngImagePlugin   # photo thumbnails (optional)
except ImportError:
    pass

PORT = int(sys.argv[sys.argv.index('--port') + 1]) if '--port' in sys.argv else 8765
MAC = sys.platform == 'darwin'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
FROZEN = getattr(sys, 'frozen', False)                # True when running as "Tesla Footage.exe"
RES = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
if MAC:
    HERE = os.path.expanduser('~/Library/Application Support/Tesla Footage')
    LIBRARY = os.path.expanduser('~/Movies/Tesla Footage')
else:
    HERE = os.path.join(os.path.dirname(sys.executable), '_dashboard') if FROZEN else RES
    LIBRARY = os.path.expanduser('~/Videos/Tesla Footage')
    if '--use-existing-library' in sys.argv:
        LIBRARY = os.path.dirname(HERE)
LIBRARY = os.path.abspath(os.path.expanduser(os.environ.get('TESLA_FOOTAGE_LIBRARY') or LIBRARY))
if __name__ == '__main__':
    os.makedirs(LIBRARY, exist_ok=True)
    os.makedirs(HERE, exist_ok=True)
    if (FROZEN and sys.stdout is None) or os.environ.get('TESLA_FOOTAGE_APP') == '1':
        sys.stdout = sys.stderr = open(os.path.join(HERE, 'dashboard.log'), 'a', encoding='utf-8', buffering=1)
TOKEN = secrets.token_hex(16)                         # blocks other websites from calling the API
LAST_PING = time.time()                               # the open page pings; the exe exits when nobody is using it

def _version():
    """Build id: written into the exe by build_exe.py; from source, a hash of the code."""
    try:
        with open(os.path.join(RES, 'build_id.txt'), encoding='utf-8') as f: return f.read().strip()
    except OSError: pass
    import hashlib
    h = hashlib.sha1()
    for n in ('server.py', 'storage.py', 'index.html', 'ui/dashboard.js', 'ui/dashboard.css'):
        try:
            with open(os.path.join(RES, n), 'rb') as f: h.update(f.read())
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
def norm(p): return os.path.normcase(os.path.realpath(p))

def _drive_letters():
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        return [d for i, d in enumerate(string.ascii_uppercase) if mask >> i & 1]
    except Exception: return list(string.ascii_uppercase)

def usb_roots():
    """Every drive that has a TeslaCam folder (the Tesla USB)."""
    if MAC:
        try:
            with os.scandir('/Volumes') as entries:
                return [os.path.join(e.path, 'TeslaCam') for e in entries
                        if not e.is_symlink() and os.path.isdir(os.path.join(e.path, 'TeslaCam'))]
        except OSError:
            return []
    if os.name != 'nt': return []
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
        drive = os.path.dirname(root) if MAC else root[:2]
        info = {'root': root, 'drive': drive, 'label': os.path.basename(drive) if MAC else _volume_label(drive), 'saved': 0, 'sentry': 0, 'newest': None}
        try:
            du = shutil.disk_usage(root); info['total'], info['free'] = du.total, du.free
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
    if MAC:
        if drive not in [os.path.dirname(root) for root in usb_roots()]:
            raise ValueError('Select a connected Tesla drive')
        result = subprocess.run(['/usr/sbin/diskutil', 'eject', drive], capture_output=True, text=True, timeout=30)
        if result.returncode: raise RuntimeError(result.stderr.strip() or 'Close files on the drive and try again.')
        return True
    if not re.fullmatch(r'[A-Z]:', drive or '') or f'{drive}\\TeslaCam' not in usb_roots():
        raise ValueError('Not a connected Tesla drive')
    if drive.casefold() == os.environ.get('SystemDrive', 'C:').casefold():
        raise ValueError('Cannot eject the system drive.')
    try:
        number, bus = storage.windows_disk(drive + os.sep)
    except (ValueError, OSError) as ex:
        raise RuntimeError('Cannot identify this disk. Use Safely Remove Hardware in Windows.') from ex
    if bus != 7:  # BusTypeUsb
        raise ValueError('Only a confirmed USB disk can be ejected here.')
    veto = _win_safely_remove(drive, number)
    if veto:
        raise RuntimeError(f'Windows refused to eject {drive} ({veto}). Close files on the drive and try again.')
    for _ in range(20):
        if _win_letter_removed(drive): return True
        time.sleep(0.5)
    raise RuntimeError(f'Cannot confirm removal of {drive}. Check Safely Remove Hardware in Windows.')


def _win_letter_removed(drive):
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return bool(mask) and not (mask & (1 << (ord(drive[0]) - ord('A'))))


def _win_safely_remove(drive, number):
    """Request removal only from the confirmed USB storage device for this disk."""
    from ctypes import wintypes as W
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    sa = ctypes.WinDLL('setupapi', use_last_error=True)
    cm = ctypes.WinDLL('cfgmgr32')

    class GUID(ctypes.Structure):
        _fields_ = [('Data1', W.DWORD), ('Data2', W.WORD), ('Data3', W.WORD), ('Data4', ctypes.c_ubyte * 8)]
    class SDN(ctypes.Structure):
        _fields_ = [('DeviceType', W.DWORD), ('DeviceNumber', W.DWORD), ('PartitionNumber', W.DWORD)]
    class IFDATA(ctypes.Structure):
        _fields_ = [('cbSize', W.DWORD), ('Guid', GUID), ('Flags', W.DWORD), ('Reserved', ctypes.c_size_t)]
    class DEVINFO(ctypes.Structure):
        _fields_ = [('cbSize', W.DWORD), ('Guid', GUID), ('DevInst', W.DWORD), ('Reserved', ctypes.c_size_t)]

    k32.CreateFileW.restype = W.HANDLE
    k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    k32.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
    k32.CloseHandle.argtypes = [W.HANDLE]
    sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    sa.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), W.LPCWSTR, W.HWND, W.DWORD]
    sa.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), W.DWORD, ctypes.POINTER(IFDATA)]
    sa.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(IFDATA), ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.POINTER(DEVINFO)]
    sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    def device_number(path):
        h = k32.CreateFileW(path, 0, 3, None, 3, 0, None)            # no access needed, share read/write
        if h in (None, W.HANDLE(-1).value): return None
        try:
            sdn, got = SDN(), W.DWORD()
            ok = k32.DeviceIoControl(h, 0x2D1080, None, 0, ctypes.byref(sdn), ctypes.sizeof(sdn), ctypes.byref(got), None)
            return (sdn.DeviceType, sdn.DeviceNumber) if ok else None  # IOCTL_STORAGE_GET_DEVICE_NUMBER
        finally: k32.CloseHandle(h)

    target = device_number(rf'\\.\{drive}')
    if target != (7, number): raise RuntimeError(f'Cannot confirm the disk for {drive}.')
    disk = GUID(0x53F56307, 0xB6BF, 0x11D0, (ctypes.c_ubyte * 8)(0x94, 0xF2, 0x00, 0xA0, 0xC9, 0x1E, 0xFB, 0x8B))
    devs = sa.SetupDiGetClassDevsW(ctypes.byref(disk), None, None, 0x12)  # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    if devs in (None, W.HANDLE(-1).value): raise ctypes.WinError()
    devinst = None
    try:
        i = 0
        while devinst is None:
            ifd = IFDATA(); ifd.cbSize = ctypes.sizeof(IFDATA)
            if not sa.SetupDiEnumDeviceInterfaces(devs, None, ctypes.byref(disk), i, ctypes.byref(ifd)): break
            i += 1
            need = W.DWORD()
            sa.SetupDiGetDeviceInterfaceDetailW(devs, ctypes.byref(ifd), None, 0, ctypes.byref(need), None)
            if need.value < 8: continue
            buf = ctypes.create_string_buffer(need.value)
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            info = DEVINFO(); info.cbSize = ctypes.sizeof(DEVINFO)
            if not sa.SetupDiGetDeviceInterfaceDetailW(devs, ctypes.byref(ifd), buf, need, None, ctypes.byref(info)): continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if device_number(path) == target: devinst = info.DevInst
    finally: sa.SetupDiDestroyDeviceInfoList(devs)
    if devinst is None: raise RuntimeError(f'Could not find the USB device for {drive}.')

    # Walk only as far as a USB storage device. Never request removal of a hub or controller.
    node = W.DWORD(devinst)
    name = ctypes.create_unicode_buffer(260)
    for _ in range(6):
        if cm.CM_Get_Device_IDW(node, name, len(name), 0): break
        instance = name.value.upper()
        if instance.startswith('USB\\'):
            if not instance.startswith('USB\\VID_'): break
            service = ctypes.create_unicode_buffer(128)
            length = W.DWORD(ctypes.sizeof(service))
            if cm.CM_Get_DevNode_Registry_PropertyW(node, 5, None, service, ctypes.byref(length), 0): break
            if service.value.upper() not in ('USBSTOR', 'UASPSTOR'): break
            if storage.windows_disk(drive + os.sep) != (number, 7):
                raise RuntimeError('The selected disk changed. Refresh the drive list.')
            veto = ctypes.c_int()
            name.value = ''
            cr = cm.CM_Request_Device_EjectW(node, ctypes.byref(veto), name, len(name), 0)
            if cr == 0 and veto.value == 0: return None
            return name.value or f'Windows code {cr}, veto {veto.value}'
        parent = W.DWORD()
        if cm.CM_Get_Parent(ctypes.byref(parent), node, 0): break
        node = parent
    raise RuntimeError('Cannot confirm the USB storage device. Use Safely Remove Hardware in Windows.')


def allowed_read(p):
    p = norm(p)
    def contains(root):
        root = norm(root)
        return p == root or p.startswith(root + os.sep)
    return contains(LIBRARY) or any(contains(r) for r in IMPORT_SOURCES.copy()) or any(contains(r) for r in usb_roots())

def allowed_delete(p):
    """Only things inside the library or on the Tesla USB, never the roots themselves."""
    p = norm(p)
    for r in [LIBRARY] + usb_roots():
        r = norm(r)
        if p.startswith(r + os.sep) and not any(p == norm(d) or p.startswith(norm(d) + os.sep) for d in (HERE, RES)):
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
    if MAC:
        # Use the volume's native Trash, including Finder's Put Back metadata.
        script = '''ObjC.import('Foundation');
function run(paths) {
    for (const path of paths) {
        const error = Ref();
        const url = $.NSURL.fileURLWithPath(path);
        if (!$.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError(url, null, error))
            throw Error(ObjC.unwrap(error[0].localizedDescription));
    }
}'''
        subprocess.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', script, '--', *pc],
                       check=True, capture_output=True, text=True)
        return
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

def scan_event_folder(path, name=None, summary=False):
    """Describe one event folder: Tesla clip segments (grouped by start time), photos, other files."""
    segs, photos, videos, others, meta = {}, [], [], [], []
    size, comment, imported_from = 0, '', None
    photo_count = video_count = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for f in files:
            if f == MARKER or f.lower() in SKIP or f.startswith('._'): continue
            full = os.path.join(root, f)
            try: sz = os.path.getsize(full)
            except OSError: continue
            size += sz
            m = CLIP_RE.match(f)
            ext = os.path.splitext(f)[1].lower()
            if m:
                key = (root, m.group(1))
                if summary:
                    segs[key] = None
                    continue
                s = segs.setdefault(key, {'start': m.group(1), 'dir': root, 'cams': {}, 'size': 0})
                s['cams'][m.group(2).lower()] = full
                s['size'] += sz
            elif f.lower() == 'event.json':
                j = read_event_json(full)
                if isinstance(j, dict): j['_dir'] = root; meta.append(j)
            elif f.lower() == 'thumb.png':
                continue
            elif f.lower() == NOTES.lower() and root == path:
                try:
                    with open(full, encoding='utf-8-sig') as fh: txt = fh.read()
                    m2 = re.search(r'^Comment:[ \t]*(.*)$', txt, re.M); comment = m2.group(1).strip() if m2 else txt.strip()[:300]
                    origin = re.search(r'^From: (.+)$', txt, re.M)
                    if origin: imported_from = origin[1].strip()
                except OSError: comment = ''
                others.append({'path': full, 'name': f, 'size': sz})
            elif summary:
                photo_count += ext in PHOTO_EXT
                video_count += ext in VIDEO_EXT
            elif ext in PHOTO_EXT: photos.append({'path': full, 'name': os.path.relpath(full, path), 'size': sz})
            elif ext in VIDEO_EXT: videos.append({'path': full, 'name': os.path.relpath(full, path), 'size': sz})
            else: others.append({'path': full, 'name': os.path.relpath(full, path), 'size': sz})
    starts = [start for _, start in segs]
    first, last = min(starts, default=None), max(starts, default=None)
    if not first:          # no clips (e.g. only merged videos): date it from event.json or the folder name
        ts = next((m.get('timestamp') for m in meta if m.get('timestamp')), '')
        d = re.match(r'(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})', ts) or \
            re.match(r'(\d{4})-(\d{2})-(\d{2})(?:[ _](\d{2})-?(\d{2}))?', os.path.basename(path))
        if d:
            g = [x or '00' for x in d.groups()] + ['00'] * (6 - len(d.groups()))
            first = last = f'{g[0]}-{g[1]}-{g[2]}_{g[3]}-{g[4]}-{g[5]}'
    result = {
        'name': name or os.path.basename(path), 'path': path, 'size': size,
        'first': first, 'last': last, 'comment': comment, 'importedFrom': imported_from,
    }
    if summary:
        result.update(segments=len(segs), photos=photo_count, videos=video_count,
                      events=[{k: m.get(k) for k in ('reason', 'city', 'street')} for m in meta])
    else:
        seglist = sorted(segs.values(), key=lambda s: (s['start'], s['dir']))
        for segment in seglist:
            segment['sub'] = os.path.relpath(segment['dir'], path) if segment['dir'] != path else ''
        result.update(segments=seglist, photos=sorted(photos, key=lambda x: x['name']),
                      videos=sorted(videos, key=lambda x: x['name']), others=others, events=meta,
                      mtime=os.path.getmtime(path))
    return result

YEAR_RE, MONTH_RE = re.compile(r'^\d{4}$'), re.compile(r'^\d{4}-\d{2}( .*)?$')

MARKER = '.tesla-footage-event'
MERGE_RE = re.compile(r'.+ - (?:4 cameras|front|back|left_repeater|right_repeater|left_pillar|right_pillar)\.mp4$', re.I)


def event_root(path):
    """Keep year and month containers out of event actions."""
    base, path = norm(LIBRARY), norm(path)
    if not path.startswith(base + os.sep): return None
    parts = os.path.relpath(path, base).split(os.sep)
    index = 1 if YEAR_RE.fullmatch(parts[0]) else 0
    if index and len(parts) > 1 and MONTH_RE.fullmatch(parts[1]): index += 1
    if index >= len(parts) or parts[index].startswith(('_', '.')): return None
    return os.path.join(base, *parts[:index + 1])


def recognized_event(path):
    """Only inspect a potential event's immediate files and its two standard folders."""
    try:
        for folder in (path, os.path.join(path, ORIGINALS), os.path.join(path, MERGED)):
            if not os.path.isdir(folder) or norm(folder) != os.path.normcase(os.path.abspath(folder)): continue
            with os.scandir(folder) as entries:
                for item in entries:
                    if (CLIP_RE.fullmatch(item.name) or MERGE_RE.fullmatch(item.name)
                            or (folder == path and item.name == MARKER)):
                        if item.is_file(follow_symlinks=False): return True
    except OSError:
        return False
    return False


def can_delete_event(path):
    """Legacy folders may contain personal files alongside clips. Leave mixed folders intact."""
    if event_root(path) != norm(path) or not recognized_event(path): return False
    try:
        for subfolder in (ORIGINALS, MERGED):
            folder = os.path.join(path, subfolder)
            if not os.path.isdir(folder): continue
            if norm(folder) != os.path.normcase(os.path.abspath(folder)): return False
            with os.scandir(folder) as files:
                for item in files:
                    if item.name == EXPORT_WORK and subfolder == MERGED and not item.is_symlink():
                        if os.path.isdir(item.path) and not os.listdir(item.path): continue
                    if not item.is_file(follow_symlinks=False): return False
                    if not (CLIP_RE.fullmatch(item.name) or MERGE_RE.fullmatch(item.name)
                            or item.name.lower() in SKIP | {'event.json', 'thumb.png'}): return False
        with os.scandir(path) as entries:
            for item in entries:
                if item.is_symlink(): return False
                if item.is_dir():
                    if item.name not in (ORIGINALS, MERGED): return False
                    if norm(item.path) != os.path.normcase(os.path.abspath(item.path)): return False
                elif not (CLIP_RE.fullmatch(item.name) or MERGE_RE.fullmatch(item.name)
                          or item.name.lower() in SKIP | {'event.json', 'thumb.png', 'notes.txt', MARKER}):
                    return False
    except OSError:
        return False
    return True


def check_library_selection(paths):
    checked = set()
    for path in paths:
        root = event_root(path)
        if not root or norm(path) != os.path.normcase(os.path.abspath(path)):
            raise ValueError('Select footage inside a library event.')
        if root not in checked:
            if not recognized_event(root): raise ValueError('Unrecognized library event. Nothing was deleted.')
            checked.add(root)
        if os.path.isdir(path):
            if not can_delete_event(path):
                raise ValueError('This folder may contain unrelated files. Select individual clips instead.')
        elif not os.path.isfile(path) or os.path.basename(path) == MARKER:
            raise ValueError('Select a file inside a library event.')


def scan_library(summary=False):
    """Events at the top of the library, or organized as Library\\YYYY\\YYYY-MM Month\\<event>."""
    out = []
    def walk(folder, depth):
        for n in sorted(os.listdir(folder)):
            p = os.path.join(folder, n)
            if n.startswith(('_', '.')) or os.path.islink(p) or not os.path.isdir(p) or norm(p) in (norm(HERE), norm(RES)): continue
            if depth == 0 and YEAR_RE.match(n): walk(p, 1)
            elif depth == 1 and MONTH_RE.match(n): walk(p, 2)
            else:
                if not recognized_event(p): continue
                ev = scan_event_folder(p, summary=summary)
                if not summary: ev['canDeleteEvent'] = can_delete_event(p)
                ev['organized'] = depth > 0
                out.append(ev)
    walk(LIBRARY, 0)
    return out

USB_CACHE = {}
USB_SCAN_LOCK = threading.Lock()


def cached_usb_event(path, cache):
    # Saved and Sentry events are normally flat. Rescan nested events and the rolling buffer.
    with os.scandir(path) as entries:
        stamp = {}
        for entry in entries:
            if not entry.is_file(follow_symlinks=False): return scan_event_folder(path)
            info = entry.stat()
            stamp[entry.name] = (info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)
    previous = USB_CACHE.get(path)
    if previous and previous[0] == stamp:
        cache[path] = previous
    else:
        cache[path] = (stamp, scan_event_folder(path))
    return cache[path][1].copy()


def scan_usb(roots=None):
    with USB_SCAN_LOCK:
        cache = {}
        events = scan_usb_roots(cache, usb_roots() if roots is None else roots)
        USB_CACHE.clear()
        USB_CACHE.update(cache)
        return events


def scan_usb_roots(cache, roots):
    out = []
    for root in roots:
        for kind in ('SavedClips', 'SentryClips'):
            kp = os.path.join(root, kind)
            if not os.path.isdir(kp): continue
            for n in sorted(os.listdir(kp)):
                p = os.path.join(kp, n)
                if not os.path.isdir(p): continue
                ev = cached_usb_event(p, cache)
                if not any(ev[k] for k in ('segments', 'events', 'videos', 'photos', 'others')): continue
                ev['root'] = root
                ev['kind'] = kind
                ev['meta'] = ev['events'][0] if ev['events'] else {}
                del ev['events']
                out.append(ev)
        rc = os.path.join(root, 'RecentClips')
        if os.path.isdir(rc):
            ev = scan_event_folder(rc, name='RecentClips (rolling last hour)')
            if ev['segments']:
                ev['root'] = root
                ev['kind'] = 'RecentClips'; ev['meta'] = {}; del ev['events']; out.append(ev)
    return out

# ---------------------------------------------------------------- imports (background copies)
JOBS = {}
IMPORT_SOURCES = set()      # folders the user chose to import from (so the page may preview them)
LOCK = threading.Lock()
EXPORTS = ThreadPoolExecutor(max_workers=1, thread_name_prefix='video-export')
ACTIVE = {'counting', 'copying', 'queued', 'preparing', 'exporting'}
VERIFICATIONS = {}


def overlaps(first, second):
    try: return os.path.commonpath([first, second]) in (first, second)
    except ValueError: return False


def require_idle(paths, *, writers_only=False):
    requested = [norm(p) for p in paths]
    for job in list(JOBS.values()):
        if job['state'] not in ACTIVE: continue
        protected = (job['dest'],) if writers_only else job.get('_paths') or (job['src'], job['dest'])
        for path in protected:
            candidate = norm(path)
            if any(overlaps(candidate, p) for p in requested):
                raise ValueError('An import or export is using this footage. Wait for it to finish.')


def delete_paths(paths, drive_root=None):
    with LOCK:
        if not paths or any(not allowed_delete(p) for p in paths):
            raise ValueError('Select files in the library or on a connected Tesla drive.')
        roots = {norm(root) for root in usb_roots()}
        sources = {root for root in roots if any(norm(p).startswith(root + os.sep) for p in paths)}
        if sources or drive_root:
            if len(sources) != 1 or (drive_root and norm(drive_root) not in sources):
                raise ValueError('Select footage on one connected Tesla drive.')
            root = next(iter(sources))
            if any(not norm(p).startswith(root + os.sep) for p in paths):
                raise ValueError('The selection spans multiple locations.')
        require_idle(paths)
        if not sources: check_library_selection(paths)
        recycle(paths)
        return {'ok': True, 'deleted': len(paths), 'permanent': bool(sources)}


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

def checked_file(path):
    info = os.stat(path, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode): raise ValueError(f'Expected an original file: {path}')
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def usb_inventory(src):
    def fail(error): raise error
    files = {}
    for root, dirs, names in os.walk(src, onerror=fail):
        dirs[:] = [d for d in dirs if not d.startswith('.') and not os.path.islink(os.path.join(root, d))]
        for name in names:
            if name.lower() in SKIP or name.startswith('._'): continue
            path = os.path.join(root, name)
            files[os.path.relpath(path, src)] = checked_file(path)
    return files


def verify_usb_import(src, dest, delete=False, progress=None):
    """Compare the USB event to saved originals. Only remove individually rechecked files."""
    src, dest = norm(src), norm(dest)
    kind = None
    for root in usb_roots():
        try: parts = os.path.relpath(src, norm(root)).split(os.sep)
        except ValueError: continue  # Windows volumes differ
        parts = [part.lower() for part in parts]
        if parts == ['recentclips'] or (len(parts) == 2 and parts[0] in ('savedclips', 'sentryclips') and parts[1] != '..'):
            kind = parts[0]
            break
    if not kind or not os.path.isdir(src): raise ValueError('Reconnect the Tesla drive and select an event.')
    if not dest.startswith(norm(LIBRARY) + os.sep) or not os.path.isdir(dest):
        raise ValueError('Choose a saved event in your library.')
    originals = os.path.join(dest, ORIGINALS)
    saved = os.path.normcase(originals) if os.path.isdir(originals) else dest
    if norm(saved) != saved or saved == src or saved.startswith(src + os.sep) or src.startswith(saved + os.sep):
        raise ValueError('Choose an independent library copy.')
    require_idle([src])
    # A post-import grid can safely read the saved originals while we compare them.
    require_idle([saved], writers_only=True)

    files = usb_inventory(src)
    if not files: raise ValueError('There are no original files to verify.')
    if progress is not None:
        progress.update(total=sum(sig[2] for sig in files.values()), started=time.monotonic(), done=0)
    copies = {}
    for name, info in files.items():
        source, target = os.path.join(src, name), os.path.join(saved, name)
        if norm(target) != os.path.normcase(target) or not os.path.isfile(target):
            raise ValueError(f'Missing saved original: {name}')
        copies[name] = checked_file(target)
        if info[2] != copies[name][2] or os.path.samefile(source, target):
            raise ValueError(f'The saved copy does not match: {name}')
        with open(source, 'rb') as original, open(target, 'rb') as copy:
            while True:
                chunk = original.read(1024 * 1024)
                if chunk != copy.read(1024 * 1024): raise ValueError(f'The saved copy does not match: {name}')
                if not chunk: break
                if progress is not None: progress['done'] += len(chunk)

    if files != usb_inventory(src) or any(checked_file(os.path.join(saved, n)) != sig for n, sig in copies.items()):
        raise ValueError('Files changed during verification. Check the event again.')
    warning = storage.backup_warning(src, saved)
    source_dev, saved_dev = os.stat(src).st_dev, os.stat(saved).st_dev
    if any(files[n][0] != source_dev or copies[n][0] != saved_dev for n in files):
        warning = 'The saved files span multiple volumes. USB deletion is disabled.'
    if delete:
        if warning: raise ValueError(warning)
        if not is_usb(src): raise ValueError('The Tesla drive was disconnected.')
        for name, info in files.items():
            source = os.path.join(src, name)
            if checked_file(source) != info or checked_file(os.path.join(saved, name)) != copies[name]:
                raise ValueError('Files changed. Deletion stopped. Refresh the event and verify again.')
            os.remove(source)
        # Leave new files and skipped metadata untouched. RecentClips is a persistent drive folder.
        parents = {src}
        for name in files:
            folder = os.path.dirname(os.path.join(src, name))
            while folder != src:
                parents.add(folder)
                folder = os.path.dirname(folder)
        for folder in sorted(parents, key=len, reverse=True):
            if folder == src and kind == 'recentclips': continue
            try: os.rmdir(folder)
            except OSError: pass
    return {'files': len(files), 'bytes': sum(sig[2] for sig in files.values()), 'dest': dest, 'deleted': delete, 'warning': warning}


def start_import(src, name, date=None, comment='', separate=False, grid=False, organized=False):
    if not os.path.isdir(src): raise ValueError(f'Folder not found: {src}')
    comment = re.sub(r'\s+', ' ', comment or '').strip()
    base = organized_dir(date) if organized else LIBRARY
    label = safe_name(name + (f' - {comment}' if comment else ''))
    if label.startswith(('_', '.')) or YEAR_RE.fullmatch(label): label = 'Event ' + label
    dest = os.path.join(base, label)
    if norm(dest) == norm(src) or norm(dest).startswith(norm(src) + os.sep):
        raise ValueError('Choose a source folder outside the import destination.')
    with LOCK:
        # Claim the destination before starting the worker, including the originals in an export-only event.
        reuse = organized and os.path.isdir(dest) and not os.path.lexists(os.path.join(dest, ORIGINALS)) and all(
            n in (MERGED, NOTES, MARKER) and not os.path.islink(os.path.join(dest, n)) for n in os.listdir(dest))
        if not reuse:
            suffix, first = 2, dest
            while os.path.lexists(dest):
                dest = f'{first} ({suffix})'
                suffix += 1
        if not norm(dest).startswith(norm(LIBRARY) + os.sep) or not allowed_delete(dest):
            raise ValueError('Choose a destination inside the footage library.')
        into = os.path.join(dest, ORIGINALS) if organized else dest
        os.makedirs(into, exist_ok=False)
        jid = uuid.uuid4().hex[:8]
        job = {'id': jid, 'src': src, 'dest': dest, 'name': os.path.basename(dest), 'state': 'counting',
               'total': 0, 'done': 0, 'files': 0, 'error': None, 'started': time.time()}
        JOBS[jid] = job

    def after_copy():
        if organized and not (reuse and os.path.exists(os.path.join(dest, NOTES)) and not comment):
            with open(os.path.join(dest, NOTES), 'w', encoding='utf-8') as f:
                f.write(f'Comment: {comment}\n' if comment else 'Comment:\n')
                f.write(f'Event: {name}\nImported: {time.strftime("%Y-%m-%d %H:%M")}\nFrom: {src}\n')
        # Recognize manually imported footage even when the files have non-Tesla names.
        marker = os.path.join(dest, MARKER)
        if not os.path.lexists(marker):
            with open(marker, 'x', encoding='utf-8') as f: f.write('Tesla Footage v1\n')
        if separate or grid:                              # make the merged videos from the copied clips
            segs = [{'start': s['start'], 'cams': s['cams']} for s in scan_event_folder(dest)['segments']]
            if segs:
                ex = start_export(segs, os.path.join(dest, MERGED), name, separate, grid, stem=os.path.basename(dest))
                JOBS[ex['id']]['for_src'] = src; job['export'] = ex['id']

    def run():
        try:
            items = []
            def fail_scan(error): raise error
            for root, dirs, files in os.walk(src, onerror=fail_scan):
                dirs[:] = [d for d in dirs if not d.startswith('.')]
                for f in files:
                    if f.lower() in SKIP or f.startswith('._'): continue
                    full = os.path.join(root, f)
                    if not os.path.islink(full): items.append((full, os.path.getsize(full)))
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
            if MAC:
                cmd = ['/usr/bin/sips', '-s', 'format', 'jpeg', '-Z', str(width), p, '--out', tmp]
            else:
                ff = find_tool('ffmpeg')
                if not ff: return None
                cmd = [ff, '-v', 'error', '-y', '-i', p, '-vf', f'scale={width}:-2', '-frames:v', '1', '-f', 'mjpeg', tmp]
            if subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW, timeout=60).returncode:
                if os.path.exists(tmp): os.remove(tmp)
                return None
        except Exception as e:
            print(f'thumb failed {p}: {e}'); return None
        if not os.path.exists(tmp): return None
        os.replace(tmp, out)
    return out

def find_tool(name):
    if MAC:
        for directory in ('/opt/homebrew/bin', '/usr/local/bin'):
            tool = shutil.which(name, path=directory)
            if tool: return tool
    for root, _, files in os.walk(os.path.join(HERE, 'bin')):
        if f'{name}.exe' in files: return os.path.join(root, f'{name}.exe')
    return shutil.which(name)

def probe_duration(path, *, required=False):
    fp = find_tool('ffprobe')
    try:
        r = subprocess.run([fp, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        seconds = float(r.stdout.strip())
        if seconds > 0: return seconds
    except (OSError, TypeError, ValueError, subprocess.TimeoutExpired): pass
    if required:
        if not fp:
            # Some existing installations include only ffmpeg.
            result = subprocess.run([find_tool('ffmpeg'), '-hide_banner', '-i', path], capture_output=True,
                                    text=True, errors='replace', timeout=30, creationflags=NO_WINDOW)
            match = re.search(r'Duration: (\d+):(\d+):([0-9.]+)', result.stderr)
            if match: return 3600 * int(match[1]) + 60 * int(match[2]) + float(match[3])
        raise RuntimeError(f'Could not read clip duration: {os.path.basename(path)}')
    return 60.0

def concat_list(paths):
    import tempfile
    fd, lp = tempfile.mkstemp(suffix='.txt', prefix='teslaconcat_')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        for p in paths: f.write("file '" + p.replace("'", "'\\''") + "'\n")
    return lp

def run_ffmpeg(args, job, total_sec, base_done, weight):
    """Run ffmpeg, updating job['done'] (0..100) from its -progress output."""
    ff = find_tool('ffmpeg')
    out = args[-1]
    work = os.path.dirname(out)
    if os.path.basename(work) != EXPORT_WORK: work = os.path.join(work, EXPORT_WORK)
    os.makedirs(work, exist_ok=True)
    if os.path.islink(work): raise ValueError('The export work folder must be a local directory.')
    part = os.path.join(work, f'{EXPORT_HOST}-{os.getpid()}-{uuid.uuid4().hex}.mp4.part')
    args = args[:-1] + ['-f', 'mp4', part]
    p = subprocess.Popen([ff, '-hide_banner', '-v', 'error', '-y', '-progress', 'pipe:1', '-nostats'] + args,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', creationflags=NO_WINDOW)
    job['_proc'] = p
    error = ''
    for line in p.stdout:
        if line.startswith('out_time_us=') and total_sec > 0:
            try: job['done'] = min(99.0, base_done + weight * int(line.split('=')[1]) / 1e6 / total_sec)
            except ValueError: pass
        elif '=' not in line and line.strip(): error = line.strip()
    p.stdout.close()
    try:
        if p.wait() != 0: raise RuntimeError(error or f'ffmpeg failed ({p.returncode})')
        os.replace(part, out)
    finally:
        try: os.remove(part)
        except FileNotFoundError: pass


EXPORT_WORK = '.tesla-export-work'
EXPORT_HOST = hashlib.sha256(socket.gethostname().encode()).hexdigest()[:16]


def process_finished(pid):
    if os.name == 'nt':
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.wintypes.HANDLE
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle: return kernel.GetLastError() == 87     # no such process
        try: return kernel.WaitForSingleObject(ctypes.wintypes.HANDLE(handle), 0) == 0
        finally: kernel.CloseHandle(ctypes.wintypes.HANDLE(handle))
    try: os.kill(pid, 0)
    except ProcessLookupError: return True
    except (PermissionError, OverflowError): pass
    return False


def clean_partials():
    pattern = re.compile(rf'{EXPORT_HOST}-([1-9][0-9]{{0,9}})-[0-9a-f]{{32}}\.mp4\.part')
    for root, dirs, _ in os.walk(LIBRARY):
        if EXPORT_WORK in dirs:
            work = os.path.join(root, EXPORT_WORK)
            if not os.path.islink(work):
                try:
                    for name in os.listdir(work):
                        match = pattern.fullmatch(name)
                        if match and process_finished(int(match[1])):
                            os.remove(os.path.join(work, name))
                except OSError: pass
        dirs[:] = [d for d in dirs if not d.startswith(('_', '.')) and d.casefold() != ORIGINALS.casefold()]

def grid_duration(segment, following):
    # All angles share the timestamp in the filename. Skip unrecorded gaps between clips.
    lengths = [probe_duration(path, required=True) for cam, path in segment['cams'].items() if cam in CAMS[:4]]
    if not lengths: raise ValueError('This clip only has pillar cameras. Choose per-camera export.')
    seconds = max(lengths)
    if following:
        start = datetime.strptime(segment['start'], '%Y-%m-%d_%H-%M-%S')
        end = datetime.strptime(following['start'], '%Y-%m-%d_%H-%M-%S')
        if end > start: seconds = min(seconds, (end - start).total_seconds())
    return max(1, round(seconds * 30)) / 30


def grid_inputs(segment, seconds):
    inputs, filters = [], []
    for index, cam in enumerate(CAMS[:4]):
        path = segment['cams'].get(cam)
        if path:
            inputs.extend(['-threads', '2', '-i', path])
        else:
            inputs.extend(['-f', 'lavfi', '-i', f'color=black:s=960x720:r=30:d={seconds}'])
        # Restart each angle on the common boundary. Black padding makes a short recording visible.
        filters.append(f'[{index}:v]setpts=PTS-STARTPTS,fps=30,scale=960:720:force_original_aspect_ratio=decrease,'
                       f'pad=960:720:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,'
                       f'tpad=stop_mode=add:stop=-1,trim=end_frame={round(seconds * 30)}[v{index}]')
    filters.append('[v0][v1][v2][v3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0:shortest=1[v]')
    return inputs + ['-filter_complex', ';'.join(filters), '-map', '[v]']


def export_grid(segs, durations, out, job, base, weight):
    # Bound open decoders even for hour-long events. Only publish the final joined MP4.
    total = sum(durations)
    hardware = (['-c:v', 'h264_videotoolbox', '-b:v', '8M'] if MAC else
                ['-c:v', 'h264_nvenc', '-preset', 'p5', '-cq', '23', '-b:v', '0'])
    cpu = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23']
    work = os.path.join(os.path.dirname(out), EXPORT_WORK)
    os.makedirs(work, exist_ok=True)
    if os.path.islink(work): raise ValueError('Choose a local export directory.')
    missing = sum(cam not in seg['cams'] for seg in segs for cam in CAMS[:4])
    if missing:
        label = 'recording' if missing == 1 else 'recordings'
        job['warning'] = f'{missing} missing camera {label} shown in black.'
    parts = []
    try:
        for encoder in (hardware, cpu):
            elapsed = 0
            try:
                for i, (seg, seconds) in enumerate(zip(segs, durations)):
                    job['step'] = f'4-camera grid · clip {i+1}/{len(segs)}'
                    if encoder is cpu: job['step'] += ' (CPU)'
                    if i == len(parts):
                        parts.append(os.path.join(work, f'{EXPORT_HOST}-{os.getpid()}-{uuid.uuid4().hex}.mp4.part'))
                    args = grid_inputs(seg, seconds) + encoder + ['-movflags', '+faststart', parts[i]]
                    run_ffmpeg(args, job, seconds, base + weight * elapsed / total, weight * seconds / total)
                    elapsed += seconds
                break
            except RuntimeError:
                if encoder is cpu: raise
                # Restart the grid so every part uses the same encoder configuration.
        job['step'] = 'Joining grid clips'
        listing = concat_list(parts)
        try:
            run_ffmpeg(['-f', 'concat', '-safe', '0', '-i', listing, '-c', 'copy', '-movflags', '+faststart', out],
                       job, total, 99, 0)
        finally:
            os.remove(listing)
    finally:
        for part in parts:
            try: os.remove(part)
            except FileNotFoundError: pass


def start_export(segs, out_dir, title, separate, grid, stem=None):
    if not find_tool('ffmpeg'): raise RuntimeError('Install FFmpeg to merge or export video. On macOS, run brew install ffmpeg.')
    if not segs or not (separate or grid): raise ValueError('Choose clips and an export format.')
    for s in segs:
        for p in s['cams'].values():
            if not allowed_read(p) or not os.path.isfile(p): raise ValueError(f'Not allowed / missing: {p}')
    if not allowed_delete(out_dir) or not norm(out_dir).startswith(norm(LIBRARY) + os.sep): raise ValueError('Exports must go inside the library')
    first, last = segs[0]['start'], segs[-1]['start']
    stem = safe_name(stem or (f'{title} - {first}' + (f' to {last[11:]}' if last != first else '')))
    jid = uuid.uuid4().hex[:8]
    job = {'id': jid, 'kind': 'export', 'name': stem, 'src': f'{len(segs)} clips', 'dest': out_dir, 'state': 'queued',
           'total': 100, 'done': 0, 'files': 0, 'outputs': [], 'error': None, 'started': time.time()}
    job['_paths'] = {out_dir, *(os.path.dirname(p) for seg in segs for p in seg['cams'].values())}
    with LOCK:
        os.makedirs(out_dir, exist_ok=True)
        JOBS[jid] = job

    def run():
        try:
            job['state'] = 'preparing'
            cams_present = [c for c in CAMS if any(c in s['cams'] for s in segs)]
            if grid:
                durations = [grid_duration(seg, following) for seg, following in zip(segs, segs[1:] + [None])]
            else:
                durations = [probe_duration(next(iter(s['cams'].values()))) for s in segs]
            steps = (len(cams_present) if separate else 0) + (3 if grid else 0)   # grid counts as heavier
            step_w = 100.0 / max(steps, 1); done_w = 0.0
            job['state'] = 'exporting'
            if separate:
                for cam in cams_present:
                    files = [s['cams'][cam] for s in segs if cam in s['cams']]
                    tot = sum(length for seg, length in zip(segs, durations) if cam in seg['cams'])
                    lp = concat_list(files)
                    out = os.path.join(out_dir, f'{stem} - {cam}.mp4')
                    job['step'] = f'{cam} camera'
                    try: run_ffmpeg(['-f', 'concat', '-safe', '0', '-i', lp, '-c', 'copy', '-movflags', '+faststart', out], job, tot, done_w, step_w)
                    finally: os.remove(lp)
                    done_w += step_w; job['outputs'].append(out); job['files'] += 1
            if grid:
                out = os.path.join(out_dir, f'{stem} - 4 cameras.mp4')
                export_grid(segs, durations, out, job, done_w, step_w * 3)
                job['outputs'].append(out); job['files'] += 1
            job['done'] = 100; job['state'] = 'done'
        except Exception as e:
            job['state'] = 'error'; job['error'] = str(e)
        finally:
            job.pop('_proc', None)
            job.pop('_paths', None)
    EXPORTS.submit(run)
    return {k: v for k, v in job.copy().items() if not k.startswith('_')}

# ---------------------------------------------------------------- HTTP
UI_FILES = {'/' + os.path.relpath(os.path.join(root, name), RES).replace(os.sep, '/'): os.path.join(root, name)
            for root, _, names in os.walk(os.path.join(RES, 'ui')) for name in names}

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
                    html = f.read().replace('__HAS_FFMPEG__', json.dumps(bool(find_tool('ffmpeg')))).replace('__TOKEN__', TOKEN).replace('__LIBRARY__', json.dumps(LIBRARY).replace('<', r'\u003c')).replace('__PATH_SEP__', json.dumps(os.sep)).replace('__TRASH__', 'Trash' if MAC else 'Recycle Bin')
                b = html.encode()
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
            elif u.path in UI_FILES:
                import mimetypes
                with open(UI_FILES[u.path], 'rb') as asset: data = asset.read()
                self.send_response(200)
                self.send_header('Content-Type', mimetypes.guess_type(u.path)[0] or 'application/octet-stream')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif u.path == '/api/library':
                self.send_json({'library': LIBRARY, 'events': scan_library(summary=q.get('summary') == ['1'])})
            elif u.path == '/api/event':
                path = q.get('p', [''])[0]
                if event_root(path) != norm(path) or not recognized_event(path):
                    return self.send_json({'error': 'Event unavailable. Refresh the library.'}, 404)
                self.send_json(dict(scan_event_folder(path), canDeleteEvent=can_delete_event(path)))
            elif u.path == '/api/verification':
                state = VERIFICATIONS.get(q.get('id', [''])[0], {}).copy()
                if state:
                    state['elapsed'] = time.monotonic() - state.pop('started')
                self.send_json(state)
            elif u.path == '/api/drives': self.send_json(drive_status())
            elif u.path == '/api/usb':
                roots = usb_roots()
                self.send_json({'roots': roots, 'events': scan_usb(roots)})
            elif u.path == '/api/version': self.send_json({'version': VERSION, 'pid': os.getpid()})
            elif u.path == '/api/ping':
                global LAST_PING; LAST_PING = time.time(); self.send_json({'ok': True})
            elif u.path == '/api/jobs': self.send_json([{k: v for k, v in j.copy().items() if not k.startswith('_')} for j in list(JOBS.values())])
            elif u.path == '/media': self.serve_file(q.get('p', [''])[0])
            elif u.path == '/thumb':
                p = q.get('p', [''])[0]
                if not p or not allowed_read(p) or not os.path.isfile(p): return self.send_error(404)
                t = make_thumb(p)
                if not t: return self.serve_file(p)                 # no thumbnailer: send the photo itself
                with open(t, 'rb') as f: data = f.read()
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
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', rng)
            if match and any(match.groups()):
                a, b = match.groups()
                start = int(a) if a else max(0, size - int(b))
                end = min(int(b), end) if a and b else end
            else:
                start = size
            if start > end:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.end_headers()
                return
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
            if u in ('/api/verify-import', '/api/delete-verified'):
                check_id = body.get('id') or uuid.uuid4().hex
                progress = {}
                VERIFICATIONS[check_id] = progress
                try:
                    with LOCK:
                        result = verify_usb_import(body['src'], body['dest'], u == '/api/delete-verified', progress)
                    self.send_json(result)
                finally:
                    VERIFICATIONS.pop(check_id, None)
            elif u == '/api/delete':
                self.send_json(delete_paths(body.get('paths') or [], body.get('root')))
            elif u == '/api/import':
                src = (body.get('src') or '').strip().strip('"')
                job = start_import(src, body.get('name') or os.path.basename(src.rstrip('\\/')), date=body.get('date'),
                                   comment=body.get('comment', ''), separate=bool(body.get('separate')),
                                   grid=bool(body.get('grid')), organized=bool(body.get('organized')))
                IMPORT_SOURCES.add(src)
                self.send_json(job)
            elif u == '/api/quit':                # a newer version is starting
                if bool(VERIFICATIONS) or any(j['state'] in ACTIVE for j in list(JOBS.values())):
                    return self.send_json({'error': 'busy'}, 409)
                self.send_json({'ok': True})
                threading.Timer(0.3, lambda: os._exit(0)).start()
            elif u == '/api/eject':
                drive = body['drive']
                with LOCK:
                    # Eject can also unmount sibling volumes of the same physical drive.
                    if any(job['state'] in ACTIVE for job in list(JOBS.values())):
                        raise ValueError('Wait for imports and exports to finish before ejecting.')
                    self.send_json({'ok': eject_drive(drive)})
            elif u == '/api/export':
                out_dir = body.get('outDir') or os.path.join(LIBRARY, 'Exports')
                self.send_json(start_export(body['segs'], out_dir, body.get('title') or 'Export',
                                            bool(body.get('separate', True)), bool(body.get('grid'))))
            elif u == '/api/reveal':
                p = body.get('path', '')
                if not allowed_read(p) or not os.path.exists(p): return self.send_error(404)
                if MAC:
                    subprocess.Popen(['/usr/bin/open', '-R', p] if os.path.isfile(p) else ['/usr/bin/open', p])
                else:
                    subprocess.Popen(['explorer', '/select,', p] if os.path.isfile(p) else ['explorer', p])
                self.send_json({'ok': True})
            else: self.send_error(404)
        except ValueError as e: self.send_json({'error': str(e)}, 409)
        except Exception as e: self.send_json({'error': str(e)}, 500)

def open_window(url):
    """Open the dashboard in its own app window (Chrome or Edge, no tabs/address bar); fall back to the browser."""
    if MAC:
        subprocess.Popen(['/usr/bin/open', url])
        return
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
        out = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout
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
    if not asked and os.name == 'nt':
        pid = _port_owner()
        if pid:
            out = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'], capture_output=True, text=True,
                                 creationflags=NO_WINDOW).stdout.lower()
            if 'tesla footage' in out or 'python' in out:          # only ever stop our own app
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, creationflags=NO_WINDOW)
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
        busy = bool(VERIFICATIONS) or any(j['state'] in ACTIVE for j in list(JOBS.values()))
        if not busy and time.time() - LAST_PING > limit:
            print(f'{time.strftime("%Y-%m-%d %H:%M:%S")} No dashboard window open - exiting.'); os._exit(0)

if __name__ == '__main__':
    url = f'http://127.0.0.1:{PORT}'
    rv = running_version()
    if rv is not None:
        if rv == VERSION or not replace_old_instance():   # same version (or old one is busy): just show a window
            if '--no-browser' not in sys.argv: open_window(url)
            sys.exit(0)
        print(f'{time.strftime("%Y-%m-%d %H:%M:%S")} Replaced an older running version ({rv or "unknown"}) with {VERSION}')
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
    write_instance()
    print(f'{time.strftime("%Y-%m-%d %H:%M:%S")} Tesla Footage Dashboard {VERSION} running at {url}  (library: {LIBRARY})')
    threading.Thread(target=clean_partials, daemon=True).start()
    if not FROZEN: print('Leave this window open while you use it. Close it to stop.')
    if FROZEN or '--auto-exit' in sys.argv:
        threading.Thread(target=idle_watchdog, daemon=True).start()
    if '--no-browser' not in sys.argv: open_window(url)
    srv.serve_forever()
