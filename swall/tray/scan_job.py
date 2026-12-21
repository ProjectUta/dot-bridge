"""Windows only. Start suspended so even the venv redirector cannot spawn outside the job."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import subprocess
import sys
import _winapi as win

from .. import locations


class BasicLimits(C.Structure):
    _fields_ = [("times", C.c_int64 * 2), ("flags", W.DWORD), ("min", C.c_size_t),
                ("max", C.c_size_t), ("count", W.DWORD), ("mask", C.c_size_t),
                ("priority", W.DWORD), ("scheduling", W.DWORD)]


class Limits(C.Structure):
    _fields_ = [("basic", BasicLimits), ("io", C.c_uint64 * 6), ("memory", C.c_size_t * 4)]


kernel = C.WinDLL("kernel32", use_last_error=True)
kernel.CreateJobObjectW.restype = W.HANDLE
kernel.SetInformationJobObject.argtypes = [W.HANDLE, C.c_int, C.c_void_p, W.DWORD]
kernel.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
kernel.ResumeThread.argtypes = [W.HANDLE]


class ScanJob:
    def __init__(self, root, session, run_id):
        self.job = kernel.CreateJobObjectW(None, None)
        if not self.job:
            raise C.WinError(C.get_last_error())
        self.process = None
        try:
            limits = Limits()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel.SetInformationJobObject(self.job, 9, C.byref(limits), C.sizeof(limits)):
                raise C.WinError(C.get_last_error())
            exe = str(locations.twin(sys.executable, windowed=True))
            cmd = subprocess.list2cmdline([exe, "-I", str(root / "main.py"), "scan"])
            env = dict(os.environ, DOTBRIDGE_RUN=session, DOTBRIDGE_SCAN_ID=run_id)
            self.process, thread, _, _ = win.CreateProcess(
                exe, cmd, None, None, False, 4 | subprocess.CREATE_NO_WINDOW, env, str(root), subprocess.STARTUPINFO())
            try:
                if not kernel.AssignProcessToJobObject(self.job, self.process) or kernel.ResumeThread(thread) == -1:
                    error = C.WinError(C.get_last_error())
                    win.TerminateProcess(self.process, 1)
                    raise error
            finally:
                win.CloseHandle(thread)
        except BaseException:
            self.close()
            raise

    def done(self, seconds=0):
        return win.WaitForSingleObject(self.process, int(seconds * 1000)) == 0

    def close(self):
        win.CloseHandle(self.job)
        if self.process:
            self.done(1)
            win.CloseHandle(self.process)
