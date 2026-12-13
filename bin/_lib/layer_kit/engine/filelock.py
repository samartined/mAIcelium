"""An exclusive lock on an open file that never waits, on POSIX and on Windows.

The link sync and the background maintenance each keep a lock file in the state
folder so that a second copy steps aside instead of running at the same time.
POSIX has fcntl.flock; Windows has no fcntl, so there msvcrt.locking takes the
first byte of the file. The callers open the file in append mode, which moves the
position to the end, so both functions seek to byte 0 first: locking and unlocking
must name the same byte.
"""

import os

if os.name == "nt":
    import msvcrt

    def try_lock(handle):
        """Take the lock; False when another handle holds it."""
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def unlock(handle):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def try_lock(handle):
        """Take the lock; False when another handle holds it."""
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def unlock(handle):
        fcntl.flock(handle, fcntl.LOCK_UN)
