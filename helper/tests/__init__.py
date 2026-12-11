"""Every temporary file of a test run goes into one folder, removed when the run ends, so late writers leave nothing behind."""
import atexit
import glob
import os
import shutil
import tempfile
import time

_PREFIX = "dipdive-tests-run-"
for _old in glob.glob(os.path.join(tempfile.gettempdir(), _PREFIX + "*")):  # left by a run that was killed
    try:
        if time.time() - os.path.getmtime(_old) > 6 * 3600:
            shutil.rmtree(_old, ignore_errors=True)
    except OSError:
        pass
_ROOT = tempfile.mkdtemp(prefix=_PREFIX)
tempfile.tempdir = _ROOT
atexit.register(shutil.rmtree, _ROOT, ignore_errors=True)
