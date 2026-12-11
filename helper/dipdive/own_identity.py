"""macOS: run a program under its own name for privacy prompts.

    python own_identity.py <program> [arguments...]

macOS counts what a background program's children do as done by the program that started them. Claude Code looks into the
Claude desktop app's folder when it starts, which it may do as Anthropic's own signed program, but not in the name of this
helper's Python: macOS would then stop it with "python3.13 would like to access data from other apps". This replaces the
current process with the program and gives it its own responsibility, the way app launchers do. If the system call is not
there, the program is simply run."""
import ctypes
import os
import sys

SETEXEC = 0x0040  # POSIX_SPAWN_SETEXEC: replace this process instead of starting another


def main(argv):
    try:
        lib = ctypes.CDLL(None, use_errno=True)
        attr = ctypes.c_void_p()
        lib.posix_spawnattr_init(ctypes.byref(attr))
        lib.posix_spawnattr_setflags(ctypes.byref(attr), ctypes.c_short(SETEXEC))
        lib.responsibility_spawnattrs_setdisclaim(ctypes.byref(attr), 1)
        enc = lambda xs: (ctypes.c_char_p * (len(xs) + 1))(*[os.fsencode(x) for x in xs], None)  # noqa: E731
        lib.posix_spawn(None, os.fsencode(argv[0]), None, ctypes.byref(attr), enc(argv), enc([f"{k}={v}" for k, v in os.environ.items()]))
    except (AttributeError, OSError):
        pass
    os.execv(argv[0], argv)  # reached only when the call above did not take over


if __name__ == "__main__":
    main(sys.argv[1:])
