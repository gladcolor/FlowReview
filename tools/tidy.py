"""Removing a scratch folder so that it is really gone.

The tests and the tools work in folders under the temp directory. Removing
one with `shutil.rmtree(path, ignore_errors=True)` fails without a word on
Windows when a file in it is read-only (the objects Git writes are) or when
a process that has just ended still holds one of its folders. Both
happened: until 2026-12-12 every run of the tests left a few folders
behind, some 280 in two weeks.

Stdlib only; used by `tests/python/helpers.py` and by the tools here.
"""

import os
import shutil
import stat
import sys
import time


def _make_writable(func, path, _why):
    """Called by rmtree for what it could not remove: a read-only file, mostly."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass                      # still held; `remove_tree` comes round again


def remove_tree(path, tries=60, pause=0.05):
    """Remove the folder `path`. True when it is gone, False when it could not be removed.

    Tries for about three seconds: a process that has just ended lets go of
    its working directory a moment later. A link is removed, not followed.
    """
    handler = {"onexc": _make_writable} if sys.version_info >= (3, 12) else {"onerror": _make_writable}
    for attempt in range(tries):
        if not os.path.lexists(path):
            return True
        try:
            if os.path.islink(path):
                os.unlink(path)
            else:
                shutil.rmtree(path, **handler)
        except OSError:
            pass
        if not os.path.lexists(path):
            return True
        if attempt + 1 < tries:
            time.sleep(pause)
    return False
