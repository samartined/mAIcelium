"""A rooted path counts as absolute on every Python version.

Since Python 3.13, os.path.isabs on Windows is False for a path that starts with
exactly one slash or backslash ("/etc/passwd"). The guard and the WORKSPACE.md
parser keep the answer older versions gave: such a path is explicit, resolved
against the current drive, never against the workspace root. The guard has its
own copy so it imports nothing from bin/_lib.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "hooks"))

import _policy  # noqa: E402
from _lib import workspace  # noqa: E402

WINDOWS = os.name == "nt"

CASES = [
    ("/x", True),
    ("\\x", WINDOWS),
    ("C:/x", WINDOWS),
    ("C:x", False),
    ("x", False),
    ("//srv/share", True),
    ("", False),
]


@pytest.mark.parametrize("rooted", [_policy._is_rooted, workspace._is_rooted], ids=["guard", "workspace"])
@pytest.mark.parametrize("path,expected", CASES)
def test_is_rooted(rooted, path, expected):
    assert rooted(path) is expected
