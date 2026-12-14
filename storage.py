"""Resolve mounted volumes to physical disks. Fail closed on ambiguous storage."""
import ctypes
import os
import plistlib
import re
import subprocess
import sys


def windows_disk(path):
    """Return the disk number and STORAGE_BUS_TYPE, including for fixed USB SSDs."""
    from ctypes import wintypes as W
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    root = ctypes.create_unicode_buffer(32768)
    volume = ctypes.create_unicode_buffer(128)
    if not k.GetVolumePathNameW(os.path.realpath(path), root, len(root)):
        raise ctypes.WinError()
    if not k.GetVolumeNameForVolumeMountPointW(root, volume, len(volume)):
        raise ctypes.WinError()
    k.CreateFileW.restype = W.HANDLE
    k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    k.CloseHandle.argtypes = [W.HANDLE]
    k.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.c_void_p,
                                  W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
    handle = k.CreateFileW(volume.value.rstrip('\\'), 0, 3, None, 3, 0, None)
    if handle in (None, W.HANDLE(-1).value):
        raise ctypes.WinError()
    try:
        # IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS. A single extent starts at byte 8.
        extent = (W.DWORD * 8)()
        got = W.DWORD()
        if not k.DeviceIoControl(handle, 0x560000, None, 0, extent, ctypes.sizeof(extent), ctypes.byref(got), None):
            raise ctypes.WinError()
        if got.value < 32 or extent[0] != 1:
            raise ValueError('Cannot identify a single physical disk.')
        # IOCTL_STORAGE_QUERY_PROPERTY, StorageDeviceProperty, PropertyStandardQuery.
        query = (W.DWORD * 3)()
        desc = (W.DWORD * 1024)()
        if not k.DeviceIoControl(handle, 0x2D1400, query, ctypes.sizeof(query), desc, ctypes.sizeof(desc), ctypes.byref(got), None):
            raise ctypes.WinError()
        # Exclude unknown, virtual, file-backed and aggregated devices.
        if got.value < 32 or desc[7] not in (1, 3, 7, 10, 11, 12, 13, 17):
            raise ValueError('Cannot confirm the underlying physical disk.')
        return extent[2], desc[7]
    finally:
        k.CloseHandle(handle)


def diskutil(*args):
    data = subprocess.check_output(['/usr/sbin/diskutil', *args], timeout=10, stderr=subprocess.DEVNULL)
    return plistlib.loads(data)


def mac_disks(path):
    mount = os.path.realpath(path)
    while not os.path.ismount(mount):
        parent = os.path.dirname(mount)
        if parent == mount:
            raise ValueError('Unknown mount')
        mount = parent
    info = diskutil('info', '-plist', mount)
    container = info.get('APFSContainerReference')
    stores = info.get('APFSPhysicalStores')
    if container and not stores:
        containers = diskutil('apfs', 'list', '-plist')['Containers']
        stores = next(c['PhysicalStores'] for c in containers if c['ContainerReference'] == container)
    if container and not stores:
        raise ValueError('Unknown APFS storage')
    partitions = [diskutil('info', '-plist', s['DeviceIdentifier']) for s in stores] if stores else [info]
    disks = set()
    for partition in partitions:
        name = partition.get('ParentWholeDisk') or partition['DeviceIdentifier']
        if not re.fullmatch(r'disk\d+', name):
            raise ValueError('Unknown disk')
        whole = diskutil('info', '-plist', name)
        if whole.get('VirtualOrPhysical') != 'Physical':
            raise ValueError('Unknown physical store')
        disks.add(name)
    return disks


def physical_disks(path):
    try:
        if sys.platform == 'darwin':
            return mac_disks(path)
        if os.name == 'nt':
            return {windows_disk(path)[0]}
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError,
            plistlib.InvalidFileException):
        pass
    return set()


def backup_warning(src, saved):
    first, second = physical_disks(src), physical_disks(saved)
    if not first or not second:
        return 'Cannot confirm two separate drives. USB deletion is disabled.'
    if not first.isdisjoint(second):
        return 'Both copies are on the same drive. Save to a different drive before deleting.'
    return ''
