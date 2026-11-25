"""Poll local Windows disk devices and report anonymous attachment snapshots."""

import ctypes
from ctypes import wintypes
from functools import lru_cache
import sys
from uuid import UUID, uuid4


DISK_INTERFACE = UUID("53f56307-b6bf-11d0-94f2-00a0c91efb8b")
DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
ERROR_NO_MORE_ITEMS = 259
INVALID_HANDLE = ctypes.c_void_p(-1).value


class DeviceInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("class_guid", ctypes.c_ubyte * 16),
        ("node", wintypes.DWORD),
        ("reserved", ctypes.c_size_t),
    ]


@lru_cache(maxsize=1)
def windows_api():
    if sys.platform != "win32":
        raise OSError("Windows disk enumeration is unavailable.")
    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    config = ctypes.WinDLL("cfgmgr32")
    setup.SetupDiGetClassDevsW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD,
    ]
    setup.SetupDiGetClassDevsW.restype = wintypes.HANDLE
    setup.SetupDiEnumDeviceInfo.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(DeviceInfo),
    ]
    setup.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
    setup.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
    setup.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL
    config.CM_Get_Device_IDW.argtypes = [
        wintypes.DWORD, wintypes.LPWSTR, wintypes.ULONG, wintypes.ULONG,
    ]
    config.CM_Get_Device_IDW.restype = wintypes.ULONG
    config.CM_Get_Parent.argtypes = [
        ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.ULONG,
    ]
    config.CM_Get_Parent.restype = wintypes.ULONG
    return setup, config


def usb_disk_id(config, node):
    device_id = ctypes.create_unicode_buffer(512)
    parent = wintypes.DWORD()
    disk_id = None
    while config.CM_Get_Device_IDW(node, device_id, len(device_id), 0) == 0:
        current = device_id.value.upper()
        if disk_id is None:
            disk_id = current
        # USB mass storage identifies itself directly. UASP disks can appear
        # as SCSI disks underneath a USB device in the Plug and Play tree.
        if current.startswith(("USBSTOR\\", "USB\\VID_")):
            return disk_id
        if config.CM_Get_Parent(ctypes.byref(parent), node, 0) != 0:
            break
        node = parent.value
    return None


def connected_usb_disks():
    setup, config = windows_api()
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(DISK_INTERFACE.bytes_le)
    devices = setup.SetupDiGetClassDevsW(
        guid, None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
    )
    if devices == INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    disks = set()
    try:
        index = 0
        info = DeviceInfo()
        info.size = ctypes.sizeof(info)
        while setup.SetupDiEnumDeviceInfo(devices, index, ctypes.byref(info)):
            instance = usb_disk_id(config, info.node)
            if instance is not None:
                disks.add(instance)
            index += 1
        error = ctypes.get_last_error()
        if error != ERROR_NO_MORE_ITEMS:
            raise ctypes.WinError(error)
        return disks
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)


class UsbStorage:
    def __init__(self):
        self.session = uuid4().hex
        self._present = {}

    def snapshot(self):
        present = connected_usb_disks()
        self._present = {
            disk: self._present.get(disk) or uuid4().hex for disk in present
        }
        return {"session": self.session, "devices": sorted(self._present.values())}
