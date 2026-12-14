#!/usr/bin/env python3
"""Remove a project symlink from the mAIcelium workspace.

Usage: remove_project.py <name>

- Removes mirror symlinks <name>--* under .cursor/{rules,skills,skills-cursor},
  .claude/skills and .agents/{rules,skills}, except mesh reflections: a layer
  named like the project (or a skill domain of that name) is reflected under
  the same prefix, and those links stay.
- Removes the projects/<name> symlink.
- Removes the .agents/projects/<name>/ tree (symlinks-only, no real data).
- Strips the matching `- name: <name>` block from WORKSPACE.md.
- Regenerates .claude/projects-context.md and mAIcelium.code-workspace.

Python port of bin/remove_project.sh.
"""
import _bootstrap  # noqa: F401

import os
import re
import shutil
import sys

from _lib.context import (
    regenerate_claude_context,
    regenerate_claude_local_settings,
    regenerate_workspace_file,
)
from _lib.platform import resolve_root
from _lib.symlinks import is_mesh_reflection
from _lib.workspace_writer import remove_project_entry


NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+$")

_HELP = """Usage: remove_project.py <name>

Remove the projects/<name> symlink and its mirrored rules and skills from the
workspace. The original repository is never touched.

Options:
  -h, --help   show this help and exit
"""

MIRROR_DIRS = (
    (".cursor", "rules"),
    (".cursor", "skills"),
    (".cursor", "skills-cursor"),
    (".claude", "skills"),
    (".agents", "rules"),
    (".agents", "skills"),
)


def _list_linked(root):
    """Return list of currently linked project names under projects/."""
    projects_dir = os.path.join(root, "projects")
    if not os.path.isdir(projects_dir):
        return []
    return sorted(
        e for e in os.listdir(projects_dir)
        if os.path.islink(os.path.join(projects_dir, e))
    )


def _remove_mirrors(root, name):
    """Remove every <name>--* symlink under the mirror directories.

    Mesh reflections (links into <root>/mesh/rules or <root>/mesh/skills) are
    kept: they belong to a layer or skill domain that shares the prefix.
    """
    prefix = f"{name}--"

    for dir_parts in MIRROR_DIRS:
        mirror_dir = os.path.join(root, *dir_parts)
        if not os.path.isdir(mirror_dir):
            continue

        removed = 0
        for entry in sorted(os.listdir(mirror_dir)):
            if not entry.startswith(prefix):
                continue
            full = os.path.join(mirror_dir, entry)
            if not os.path.islink(full) or is_mesh_reflection(full, root):
                continue
            try:
                os.unlink(full)
            except OSError as e:
                print(f"  Could not remove {full}: {e}")
                continue
            print(f"  - {entry}")
            removed += 1

        if removed > 0:
            kind = "/".join(dir_parts)
            print(f"  {removed} symlink(s) removed from {kind}/")


def _remove_workspace_entry(root, name):
    """Strip the `- name: <name>` block from WORKSPACE.md, preserving everything else."""
    wf = os.path.join(root, "WORKSPACE.md")
    if not os.path.isfile(wf):
        print("  WORKSPACE.md does not exist, skipping")
        return

    remove_project_entry(root, name)
    print("  WORKSPACE.md updated")


def _remove_agents_project_tree(root, name):
    """Remove .agents/projects/<name>/ entirely (it only contains symlinks)."""
    target = os.path.join(root, ".agents", "projects", name)
    if os.path.exists(target) or os.path.islink(target):
        shutil.rmtree(target, ignore_errors=True)


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) > 1 and argv[1].strip() in ("--help", "-h"):
        print(_HELP)
        return 0

    if len(argv) < 2 or not argv[1].strip():
        print("Usage: remove_project.py <name>")
        root = resolve_root()
        linked = _list_linked(root)
        print("")
        print("Active projects:")
        if linked:
            for p in linked:
                print(f"  {p}")
        else:
            print("  (none)")
        return 1

    name = argv[1].strip()
    if not NAME_RE.match(name):
        print(
            f"Invalid project name '{name}'. "
            "Only letters, numbers, hyphens and underscores allowed."
        )
        return 1

    root = resolve_root()
    link = os.path.join(root, "projects", name)

    if not os.path.islink(link):
        print(f"Project '{name}' does not exist in the workspace.")
        return 1

    _remove_mirrors(root, name)

    try:
        os.unlink(link)
    except OSError as e:
        print(f"Could not remove projects/{name}: {e}")
        return 1
    print(f"Project '{name}' removed from workspace (original repo untouched)")

    _remove_agents_project_tree(root, name)

    _remove_workspace_entry(root, name)

    regenerate_claude_context(root)
    print("  Claude project context updated")

    regenerate_workspace_file(root)
    regenerate_claude_local_settings(root)
    print("  Workspace file updated (mAIcelium.code-workspace)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
