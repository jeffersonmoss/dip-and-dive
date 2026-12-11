"""The few things that differ between macOS, Linux and Windows: folders, file locks, positioned reads, child processes."""
import os
import sys
import time

WINDOWS = os.name == "nt"
O_BINARY = getattr(os, "O_BINARY", 0)  # without it Windows rewrites every "\n" on the way to disk
APP = "Dip and Dive"


def support_dir() -> str:
    """Where the helper keeps its own data (key, cached transcripts, logs)."""
    if os.environ.get("DIPDIVE_SUPPORT"):
        return os.environ["DIPDIVE_SUPPORT"]
    if WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, APP, "data")


def user_dir() -> str:
    """The folder the person sees: the history log, transcripts and the extension. Directly in the home folder, because
    macOS does not let a background program write to Documents or Desktop without asking."""
    return os.environ.get("DIPDIVE_USER_DIR") or os.path.join(os.path.expanduser("~"), APP)


def private_dir(path):
    """Make a folder only this account can open. On Windows the folders this app uses are already private, and Python's
    0o700 there would shut out the person's normal account when the installer was run as administrator."""
    if WINDOWS:
        os.makedirs(path, exist_ok=True)
    else:
        os.makedirs(path, mode=0o700, exist_ok=True)


# ---------- files ----------
# Windows locks are mandatory for the bytes they cover, so the lock sits far past the end of any real file.
_LOCK_AT = 1 << 40

if WINDOWS:
    import msvcrt

    def lock(fd):
        """Exclusive lock, waiting as long as it takes. Released when fd is closed."""
        while True:
            os.lseek(fd, _LOCK_AT, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except PermissionError:
                time.sleep(0.05)

    def pread(fd, n, offset):
        os.lseek(fd, offset, os.SEEK_SET)
        return os.read(fd, n)

    def pwrite(fd, data, offset):
        os.lseek(fd, offset, os.SEEK_SET)
        return os.write(fd, data)

    def fsync_dir(path):
        pass  # not possible on Windows, where a rename is already journaled

    def replace(src, dst):
        """os.replace, retried briefly: an antivirus scan or an open reader can hold the old file for a moment."""
        for attempt in range(40):
            try:
                return os.replace(src, dst)
            except PermissionError:
                if attempt == 39:
                    raise
                time.sleep(0.05)
else:
    import fcntl

    def lock(fd):
        fcntl.flock(fd, fcntl.LOCK_EX)

    pread, pwrite, replace = os.pread, os.pwrite, os.replace

    def fsync_dir(path):
        dfd = os.open(path or ".", os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)


# ---------- child processes ----------
if WINDOWS:
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class _EXTENDED(ctypes.Structure):
        _fields_ = [("Basic", _BASIC), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def popen_options() -> dict:
        import subprocess
        return {"creationflags": subprocess.CREATE_NO_WINDOW}  # the helper has no console; children must not open one

    class Tree:
        """A started process and everything it starts, so all of it can be ended at once."""
        def __init__(self, p):
            self.p = p
            self.job = _k32.CreateJobObjectW(None, None)
            info = _EXTENDED()
            info.Basic.LimitFlags = 0x2000  # kill everything in the job when its last handle closes
            if self.job:
                _k32.SetInformationJobObject(self.job, 9, ctypes.byref(info), ctypes.sizeof(info))
                if not _k32.AssignProcessToJobObject(self.job, int(p._handle)):
                    _k32.CloseHandle(self.job)
                    self.job = None

        def kill(self):
            if self.job:
                _k32.TerminateJobObject(self.job, 1)
                _k32.CloseHandle(self.job)
                self.job = None
            elif self.p.poll() is None:
                self.p.kill()
else:
    import signal

    def popen_options() -> dict:
        return {"start_new_session": True}

    class Tree:
        def __init__(self, p):
            self.p = p

        def kill(self):
            try:
                os.killpg(self.p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def python() -> str:
    """The console Python next to the running one. The background helper runs as pythonw.exe on Windows, whose children
    would have no usable output."""
    exe = sys.executable
    if WINDOWS and os.path.basename(exe).lower() == "pythonw.exe":
        c = os.path.join(os.path.dirname(exe), "python.exe")
        return c if os.path.exists(c) else exe
    return exe
