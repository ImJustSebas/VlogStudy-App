import ctypes
import sys


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds():
    if sys.platform != "win32":
        return None
    info = _LastInput(ctypes.sizeof(_LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0


def display_required():
    if sys.platform != "win32":
        return False
    state = ctypes.c_ulong(0)
    system_execution_state, es_display_required = 16, 0x2
    status = ctypes.windll.powrprof.CallNtPowerInformation(
        system_execution_state, None, 0, ctypes.byref(state), ctypes.sizeof(state))
    return status == 0 and bool(state.value & es_display_required)
