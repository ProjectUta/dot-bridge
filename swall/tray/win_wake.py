"""Wake the UI after publishing a request. The token-addressed file carries the action."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager


kernel = c.WinDLL("kernel32", use_last_error=True)
kernel.CreateEventW.argtypes = [w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR]
kernel.CreateEventW.restype = w.HANDLE
kernel.OpenEventW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
kernel.OpenEventW.restype = w.HANDLE
kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = [w.HANDLE]


def signal(token):
    handle = kernel.OpenEventW(2, False, "Local\\DotBridge.UI." + token)
    if not handle:  # A review window may still be open during an in-place upgrade.
        handle = kernel.OpenEventW(2, False, "Local\\Sage.UI." + token)
    if handle:
        try:
            kernel.SetEvent(handle)
        finally:
            kernel.CloseHandle(handle)


@contextmanager
def listener(token):
    handle = kernel.CreateEventW(None, False, False, "Local\\DotBridge.UI." + token)
    try:
        yield (lambda seconds: kernel.WaitForSingleObject(handle, round(seconds * 1000))) if handle else None
    finally:
        if handle:
            kernel.CloseHandle(handle)
