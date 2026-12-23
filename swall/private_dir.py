"""Create an installer directory with a private ACL from its first instant."""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile
import uuid

from .remove_portable import rmtree


def create(path):
    if os.name != "nt":
        path.mkdir(mode=0o700)
        return

    import ctypes as c
    from ctypes import wintypes as w

    class SecurityAttributes(c.Structure):
        _fields_ = [("length", w.DWORD), ("descriptor", w.LPVOID), ("inherit", w.BOOL)]

    api = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)

    def check(ok):
        if not ok:
            raise c.WinError(c.get_last_error())

    # GetCurrentProcessToken pseudo-handle, TokenUser. TOKEN_USER begins with a PSID.
    token = w.HANDLE(-4)
    size = w.DWORD()
    api.GetTokenInformation(token, 1, None, 0, c.byref(size))
    user = c.create_string_buffer(size.value)
    check(api.GetTokenInformation(token, 1, user, size, c.byref(size)))
    sid = w.LPWSTR()
    check(api.ConvertSidToStringSidW(w.LPVOID.from_buffer(user), c.byref(sid)))
    try:
        sddl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{sid.value})"
    finally:
        kernel.LocalFree(sid)
    descriptor = w.LPVOID()
    check(api.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, c.byref(descriptor), None))
    try:
        attributes = SecurityAttributes(c.sizeof(SecurityAttributes), descriptor, False)
        check(kernel.CreateDirectoryW(str(path), c.byref(attributes)))
    finally:
        kernel.LocalFree(descriptor)


@contextmanager
def staging(root, prefix):
    if os.name != "nt":
        with tempfile.TemporaryDirectory(dir=root, prefix=prefix) as path:
            yield Path(path)
        return
    path = root / (prefix + uuid.uuid4().hex)
    create(path)
    try:
        yield path
    finally:
        rmtree(path)
