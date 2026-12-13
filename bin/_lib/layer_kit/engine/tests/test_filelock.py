#!/usr/bin/env python3
"""File lock tests. Run: python3 claude/tests/test_filelock.py

Why this file exists: the link sync and the maintenance run step aside when another
copy holds their lock file. That has to hold on Windows too, which has no fcntl, and
for files opened in append mode, which is how the callers open them.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE_DIR = os.path.dirname(HERE)
sys.path.insert(0, CLAUDE_DIR)

import filelock  # noqa: E402

HOLD = """import sys, time
sys.path.insert(0, %r)
import filelock
with open(%r, "a") as handle:
    assert filelock.try_lock(handle)
    print("held", flush=True)
    sys.stdin.readline()
    filelock.unlock(handle)
"""


class FileLock(unittest.TestCase):
    def setUp(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        self.path = os.path.join(directory, "test.lock")

    def test_a_free_lock_is_taken_and_released(self):
        with open(self.path, "a") as handle:
            self.assertTrue(filelock.try_lock(handle))
            filelock.unlock(handle)
            self.assertTrue(filelock.try_lock(handle))
            filelock.unlock(handle)

    def test_another_process_holding_it_makes_the_attempt_fail_without_waiting(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLD % (CLAUDE_DIR, self.path)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self.addCleanup(holder.wait, 30)
        self.addCleanup(holder.stdin.close)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        with open(self.path, "a") as handle:
            self.assertFalse(filelock.try_lock(handle))
        holder.stdin.write("\n")
        holder.stdin.flush()
        self.assertEqual(holder.wait(30), 0)
        with open(self.path, "a") as handle:
            self.assertTrue(filelock.try_lock(handle))
            filelock.unlock(handle)


if __name__ == "__main__":
    unittest.main(verbosity=2)
