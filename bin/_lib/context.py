"""Generators for workspace files: mAIcelium.code-workspace and .claude/projects-context.md.

Ports two bash helpers from bin/_lib.sh:
- _regenerate_workspace_file (lines 139-174)
- _regenerate_claude_context  (lines 235-383)
"""
import glob
import json
import os
import re
import shutil
import sys
import tempfile

from _lib.conventions import load_conventions
from _lib.workspace import load_workspace_section


_FRONTMATTER_RE = re.compile(r"^---\n.*?\n---\n", re.DOTALL)

# Matches an explicit `alwaysApply: false` line inside a frontmatter block.
# MULTILINE so ^ anchors to each line.  We scan ONLY the isolated frontmatter
# block, never the rule body, to avoid false matches in prose.
_ALWAYS_APPLY_FALSE_RE = re.compile(
    r"^\s*alwaysApply\s*:\s*false\s*$", re.MULTILINE
)

# Frontmatter keys Claude Code requires to register a skill found under
# .claude/skills/<name>/SKILL.md. Matched inside the frontmatter block only.
_SKILL_NAME_RE = re.compile(r"^\s*name\s*:", re.MULTILINE)
_SKILL_DESCRIPTION_RE = re.compile(r"^\s*description\s*:", re.MULTILINE)


def _is_opt_out(content):
    """Return True only when frontmatter explicitly sets ``alwaysApply: false``.

    No frontmatter, missing key, malformed, or ``alwaysApply: true`` → False
    (include by default — opt-out semantics).  Scans the frontmatter block
    only so body prose containing "alwaysApply: false" never triggers exclusion.
    """
    m = _FRONTMATTER_RE.match(content)
    if not m:
        return False  # no frontmatter → include
    frontmatter_block = m.group(0)
    return bool(_ALWAYS_APPLY_FALSE_RE.search(frontmatter_block))


def _strip_frontmatter(content):
    """Remove a leading YAML frontmatter block (``---\\n...\\n---\\n``) if present."""
    return _FRONTMATTER_RE.sub("", content, count=1)


def _is_natively_registrable(content):
    """True if a SKILL.md carries frontmatter with both ``name:`` and ``description:``.

    Claude Code registers a skill from ``.claude/skills/<name>/SKILL.md`` only
    when both keys are present; anything else is ignored silently. Scans the
    isolated frontmatter block, never the body, so prose cannot produce a false
    positive. Callers use this to decide whether the body still needs inlining:
    a registrable skill is reachable on demand, an unregistrable one is not.
    """
    m = _FRONTMATTER_RE.match(content)
    if not m:
        return False
    block = m.group(0)
    return bool(
        _SKILL_NAME_RE.search(block) and _SKILL_DESCRIPTION_RE.search(block)
    )


def _read_text(path):
    """Read a file as text; return empty string on failure."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def regenerate_workspace_file(root):
    """Regenerate mAIcelium.code-workspace from the projects/ symlinks.

    Builds a folders list from sorted symlink-to-dir entries under projects/,
    preserves any existing settings, and writes JSON with indent=2.
    """
    projects_dir = os.path.join(root, "projects")

    folders = [{"path": ".", "name": "mAIcelium"}]

    if os.path.isdir(projects_dir):
        for entry in sorted(os.listdir(projects_dir)):
            link = os.path.join(projects_dir, entry)
            if os.path.islink(link) and os.path.isdir(link):
                real = os.path.realpath(link)
                folders.append({"path": real, "name": entry})

    wsfile = os.path.join(root, "mAIcelium.code-workspace")
    existing = {}
    if os.path.isfile(wsfile):
        try:
            with open(wsfile, encoding="utf-8") as f:
                existing = json.load(f)
        except (json.JSONDecodeError, OSError):
            existing = {}

    existing["folders"] = folders
    existing.setdefault("settings", {})

    with open(wsfile, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2, ensure_ascii=False)
        f.write("\n")


# Real paths sync last wrote into permissions.additionalDirectories. Kept
# apart so a later sync removes only its own entries, never the user's.
_MANAGED_DIRS_FILE = "maicelium-additional-dirs.json"


def _external_mount_roots(root):
    """Real paths of the mounted repos (projects/<name>, mesh/layers/<name>,
    mesh/mcp) that lie outside the workspace.

    Reuses the write guard's ``mount_roots`` so the guard and Claude Code
    agree on what a mount is: the same ``acceptable_mount`` filter keeps a
    disk root, $HOME or anything holding it, the workspace, and hidden
    folders of $HOME out of the list.
    """
    hooks_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks")
    if hooks_dir not in sys.path:
        sys.path.append(hooks_dir)  # appended: never shadows another module
    import _policy

    ws_real = os.path.realpath(root)
    return [r for r in _policy.mount_roots(root) if not _policy.is_under(r, ws_real)]


def _write_json_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def regenerate_claude_local_settings(root):
    """List the mounted repos' real paths in ``permissions.additionalDirectories``
    of ``.claude/settings.local.json``.

    Every mounted repo is a symlink inside the workspace. Claude Code judges a
    Write/Edit by where it resolves: a file under ``projects/<name>`` lands
    outside the working directory, so auto mode prompts for every write and
    acceptEdits does not approve it. Listing the real paths as additional
    working directories removes that prompt, as the IDE extensions already do
    with the folders of ``mAIcelium.code-workspace``. Claude Code applies an
    untracked ``settings.local.json`` without the workspace trust step, and
    directories listed there grant file access only (no skills or commands).

    Other keys and the user's own entries are kept. Entries this function
    added before and that are no longer mounted are removed; it remembers
    them in ``.claude/maicelium-additional-dirs.json``. A settings file that
    is not valid JSON is left untouched, with a warning.
    """
    claude_dir = os.path.join(root, ".claude")
    settings_path = os.path.join(claude_dir, "settings.local.json")
    managed_path = os.path.join(claude_dir, _MANAGED_DIRS_FILE)

    wanted = _external_mount_roots(root)

    previous = []
    if os.path.isfile(managed_path):
        try:
            with open(managed_path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, list):
                previous = [p for p in loaded if isinstance(p, str)]
        except (json.JSONDecodeError, OSError):
            previous = []

    settings = {}
    original = None
    if os.path.isfile(settings_path):
        try:
            with open(settings_path, encoding="utf-8") as f:
                settings = json.load(f)
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
            print(
                f"Warning: .claude/settings.local.json is not readable JSON ({e}); "
                f"left untouched, so Claude Code may prompt for writes in mounted repos.",
                file=sys.stderr,
            )
            return
        if not isinstance(settings, dict):
            print(
                "Warning: .claude/settings.local.json is not a JSON object; left untouched.",
                file=sys.stderr,
            )
            return
        original = json.dumps(settings, sort_keys=True)
    elif not wanted:
        return

    permissions = settings.get("permissions")
    if not isinstance(permissions, dict):
        permissions = {}
    current = permissions.get("additionalDirectories")
    if not isinstance(current, list):
        current = []

    stale = set(previous) - set(wanted)
    merged = [d for d in current if d not in stale]
    merged += [d for d in wanted if d not in merged]

    if merged:
        permissions["additionalDirectories"] = merged
    else:
        permissions.pop("additionalDirectories", None)
    if permissions:
        settings["permissions"] = permissions
    else:
        settings.pop("permissions", None)

    if json.dumps(settings, sort_keys=True) != original:
        _write_json_atomic(settings_path, settings)
    if wanted != previous and (wanted or os.path.exists(managed_path)):
        _write_json_atomic(managed_path, wanted)


def _layer_dirs_for(mesh_layers, pname):
    """Return (rules_dir, skills_dir) of the mesh layer whose client == pname.

    Either may be empty string if no layer matches or layer has no path.
    """
    for layer in mesh_layers:
        if layer.get("client") == pname:
            p = layer.get("path", "")
            if not p:
                return "", ""
            return os.path.join(p, "rules"), os.path.join(p, "skills")
    return "", ""


def _emit_project(out, pname, repo_path, conventions, mesh_layers, no_inline,
                  code_only=()):
    """Append the section for one project to the out list.

    A project in `code_only` (mounted with `--code-only`) gets a one-line note
    and none of its own rules or skills; a same-named layer's still appear.
    """
    out.append(f"### {pname}\n")
    out.append("\n")

    own = pname not in code_only
    if not own:
        out.append(
            "_Code-only project: its own rules and skills are not imported "
            "(`code_only: true` in WORKSPACE.md)._\n"
        )
        out.append("\n")

    if pname in no_inline:
        out.append(
            "_Framework repo — rules and skills not inlined to avoid duplication. "
            "Content available via mesh layers._\n"
        )
        out.append("\n")
        return

    layer_rules_dir, layer_skills_dir = _layer_dirs_for(mesh_layers, pname)

    data_dir = conventions["project_data_dir"]
    rules_subdir = conventions["project_rules_subdir"]
    skills_subdirs = conventions["project_skills_subdirs"]
    data_subdirs = conventions["project_data_subdirs"]

    # ── Rules: project-native + mesh layer ───────────────────────────────────
    has_rules = False
    rules_dirs = [os.path.join(repo_path, data_dir, rules_subdir)] if own else []
    if layer_rules_dir:
        rules_dirs.append(layer_rules_dir)

    for rdir in rules_dirs:
        if not rdir or not os.path.isdir(rdir):
            continue
        for rule in sorted(os.listdir(rdir)):
            rule_path = os.path.join(rdir, rule)
            if not os.path.isfile(rule_path):
                continue
            if not has_rules:
                out.append("#### Rules\n")
                out.append("\n")
                has_rules = True
            out.append(f"##### {rule}\n")
            out.append("\n")
            out.append(_strip_frontmatter(_read_text(rule_path)))
            out.append("\n")

    # ── Skills: project-native + mesh layer ──────────────────────────────────
    # sync_symlinks.py reflects these same skills into .claude/skills/, where
    # Claude Code registers them and loads each SKILL.md on demand. Inlining
    # their full bodies here as well would duplicate every skill in the context
    # file — the KI-001 failure mode that pushed it to 204KB. So a registrable
    # skill gets an index entry only.
    #
    # A skill WITHOUT usable frontmatter never registers natively, and dropping
    # its body would make it invisible in Claude Code instead of merely
    # duplicated. Those keep being inlined in full.
    registered = []
    unregistered = []
    seen = set()

    skills_dirs = [os.path.join(repo_path, data_dir, s) for s in skills_subdirs] if own else []
    if layer_skills_dir:
        skills_dirs.append(layer_skills_dir)

    for sdir in skills_dirs:
        if not sdir or not os.path.isdir(sdir):
            continue
        for skill_name in sorted(os.listdir(sdir)):
            skill_dir = os.path.join(sdir, skill_name)
            if not os.path.isdir(skill_dir):
                continue
            skill_file = os.path.join(skill_dir, "SKILL.md")
            if not os.path.isfile(skill_file):
                continue
            # First source wins, matching the reflection planner's
            # skip-if-link-exists behaviour for duplicate skill names.
            if skill_name in seen:
                continue
            seen.add(skill_name)
            content = _read_text(skill_file)
            if _is_natively_registrable(content):
                registered.append(skill_name)
            else:
                unregistered.append((skill_name, content))

    has_skills = bool(registered or unregistered)
    if has_skills:
        out.append("#### Skills\n")
        out.append("\n")

    if registered:
        out.append(
            f"Registered natively under `.claude/skills/` as `{pname}--<skill>`. "
            "Claude Code loads each one on demand, so the bodies are not "
            "inlined here:\n"
        )
        out.append("\n")
        for skill_name in registered:
            out.append(f"- `{pname}--{skill_name}`\n")
        out.append("\n")

    if unregistered:
        out.append(
            "_Inlined below because they lack the frontmatter (`name` + "
            "`description`) Claude Code needs to register them natively:_\n"
        )
        out.append("\n")
        for skill_name, content in unregistered:
            out.append(f"##### {skill_name}\n")
            out.append("\n")
            out.append(_strip_frontmatter(content))
            out.append("\n")

    # ── Project data directories ─────────────────────────────────────────────
    has_data = False
    for d in data_subdirs:
        full = os.path.join(repo_path, data_dir, d)
        if not os.path.isdir(full):
            continue
        if not has_data:
            out.append("#### Project Data (accessible via symlink)\n")
            out.append("\n")
            has_data = True
        out.append(f"- `projects/{pname}/{data_dir}/{d}/`\n")
    if has_data:
        out.append("\n")

    if own and not has_rules and not has_skills:
        out.append("_No rules or skills found for this project._\n")
    out.append("\n")


_INDEX_START = "<!-- READING-INDEX:START -->"
_INDEX_END = "<!-- READING-INDEX:END -->"

_PREAMBLE = [
    "<!-- AUTO-GENERATED by mAIcelium scripts. Do not edit manually. -->\n",
    "# mAIcelium Agent Context\n",
    "\n",
]


def _count_lines(parts):
    return sum(part.count("\n") for part in parts)


def _render_reading_index(sections, body_lines, offset):
    """Render the navigation table that prefaces projects-context.md.

    ``sections`` is a list of ``(title, tier)`` paired with a body-relative
    start line; ``offset`` is how many lines the preamble plus this index
    occupy, so the printed ranges address the final file rather than the body.

    Row count depends only on ``len(sections)``, so the rendered height is
    identical for any offset. That lets the caller measure with ``offset=0``
    and re-render once with the real value — see ``regenerate_claude_context``.
    """
    total = body_lines + offset
    lines = [
        _INDEX_START + "\n",
        f"> **Do not read this file whole — it is {total} lines.**\n",
        "> Read only the section of the project you are working on, addressing\n",
        "> it by the line range below (`Read` with `offset` and `limit`). Ranges\n",
        "> are regenerated with the content, so they cannot go stale.\n",
        "\n",
        "| Lines | Tier | Section |\n",
        "|---|---|---|\n",
    ]
    for i, (title, tier, start) in enumerate(sections):
        end = sections[i + 1][2] - 1 if i + 1 < len(sections) else body_lines
        label = "**always**" if tier == "always" else "on-demand"
        lines.append(f"| {start + offset}-{end + offset} | {label} | {title} |\n")
    lines.append(_INDEX_END + "\n")
    lines.append("\n")
    return lines


def regenerate_claude_context(root):
    """Regenerate .claude/projects-context.md from mesh/ and projects/.

    Writes a markdown file with per-project sections containing inlined rules,
    a skills index, and a project-data index. Mirrors _regenerate_claude_context from bin/_lib.sh,
    except that skill bodies are no longer inlined when the skill registers
    natively under .claude/skills/ (see _emit_project).

    The file opens with a generated reading index giving every section's line
    range, so a reader can load the one active project instead of the whole
    file. The always tier (workspace and domain rules) is not written here:
    ``regenerate_claude_rules`` delivers it as native Claude Code rules.
    """
    claude_dir = os.path.join(root, ".claude")
    os.makedirs(claude_dir, exist_ok=True)
    outfile = os.path.join(claude_dir, "projects-context.md")

    conventions = load_conventions(root)
    mesh_layers = load_workspace_section(root, "mesh_layers")
    no_inline = load_workspace_section(root, "no_inline_projects")
    code_only = load_workspace_section(root, "code_only_projects", warn_on_empty=False)

    out = []
    sections = []

    def open_section(title, tier):
        sections.append((title, tier, _count_lines(out) + 1))

    # The always tier (workspace and domain rules) is not inlined here: it
    # reaches Claude Code natively as .claude/rules/maicelium/, written by
    # regenerate_claude_rules. This file keeps the on-demand tier only.
    out.append(
        "Workspace and domain rules load natively from `.claude/rules/maicelium/`;\n"
        "this file holds the per-project sections only.\n"
    )
    out.append("\n")

    # ── Active projects ──────────────────────────────────────────────────────
    open_section("Active Projects", "on-demand")
    out.append("## Active Projects\n")
    out.append("\n")

    projects_dir = os.path.join(root, "projects")
    found_projects = False

    if os.path.isdir(projects_dir):
        for entry in sorted(os.listdir(projects_dir)):
            link = os.path.join(projects_dir, entry)
            if not os.path.isdir(link):
                continue
            open_section(f"Project: {entry}", "on-demand")
            found_projects = True
            repo_path = os.path.realpath(link)
            _emit_project(out, entry, repo_path, conventions, mesh_layers, no_inline,
                          code_only)

    if not found_projects:
        out.append("_No active projects._\n")

    body_lines = _count_lines(out)
    probe = _render_reading_index(sections, body_lines, 0)
    offset = len(_PREAMBLE) + len(probe)
    index = _render_reading_index(sections, body_lines, offset)

    with open(outfile, "w", encoding="utf-8") as f:
        f.write("".join(_PREAMBLE + index + out))


# ── Always tier as native Claude Code rules (#79) ───────────────────────────

CLAUDE_RULES_SUBDIR = os.path.join(".claude", "rules", "maicelium")
_TMP_PREFIX = ".tmp-"


def _always_tier_rules(root):
    """Return ``{file name: content}`` for the always tier, frontmatter dropped.

    Selection is the one Claude Code always had through projects-context.md:
    every ``mesh/rules/*.mdc`` whatever its ``alwaysApply``, plus each
    ``mesh/rules/_domains/<d>/*.mdc`` unless its frontmatter says
    ``alwaysApply: false``, deduplicated by real path. Client rules
    (``mesh/rules/_clients/``) are never included: they stay in the
    on-demand section of their project.
    """
    rules = {}
    for rule_path in sorted(glob.glob(os.path.join(root, "mesh", "rules", "*.mdc"))):
        if not os.path.isfile(rule_path):
            continue
        name = os.path.basename(rule_path)[: -len(".mdc")]
        rules[f"{name}.md"] = _strip_frontmatter(_read_text(rule_path))

    domains_dir = os.path.join(root, "mesh", "rules", "_domains")
    if os.path.isdir(domains_dir):
        seen = set()
        for domain in sorted(os.listdir(domains_dir)):
            domain_path = os.path.join(domains_dir, domain)
            if not os.path.isdir(domain_path):
                continue
            for fname in sorted(os.listdir(domain_path)):
                rule_path = os.path.join(domain_path, fname)
                if not fname.endswith(".mdc") or not os.path.isfile(rule_path):
                    continue
                real = os.path.realpath(rule_path)
                if real in seen:
                    continue
                seen.add(real)
                content = _read_text(rule_path)
                if _is_opt_out(content):
                    continue
                rules[f"domain--{domain}--{fname[: -len('.mdc')]}.md"] = _strip_frontmatter(content)
    return rules


def _write_text_atomic(path, text):
    """Write ``text`` as UTF-8 with LF newlines, replacing ``path`` atomically."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=_TMP_PREFIX, suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def regenerate_claude_rules(root):
    """Write the always tier into ``.claude/rules/maicelium/`` as real copies.

    Claude Code loads unscoped ``.claude/rules/*.md`` at launch and reloads them
    after compaction, so the rules no longer depend on the agent reading a file.
    Copies, not symlinks: a link resolving outside the workspace (a layer) is an
    external import that needs approval.

    The folder is owned by this generator: a file is written only when its
    content changed, and anything else in the folder is removed. Nothing outside
    it is touched. A symlink or a file in place of the folder is refused, since
    pruning it could delete files elsewhere.

    Returns the changes as ``(action, name)`` pairs, ``action`` being ``write``
    or ``remove``; an empty list means nothing changed.
    """
    target = os.path.join(root, CLAUDE_RULES_SUBDIR)
    if os.path.islink(target) or (os.path.lexists(target) and not os.path.isdir(target)):
        sys.stderr.write(
            f"  Warning: {CLAUDE_RULES_SUBDIR.replace(os.sep, '/')} is not a plain folder; "
            "rules not generated. Remove it and run mai sync.\n"
        )
        return []
    os.makedirs(target, exist_ok=True)

    wanted = _always_tier_rules(root)
    changes = []
    for name in sorted(os.listdir(target)):
        # Another sync starting at the same time may own a temp file here.
        if name in wanted or name.startswith(_TMP_PREFIX):
            continue
        path = os.path.join(target, name)
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.unlink(path)
        except FileNotFoundError:
            continue  # a concurrent sync removed it first
        changes.append(("remove", name))

    for name, text in wanted.items():
        path = os.path.join(target, name)
        if os.path.islink(path):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
        elif os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            try:
                with open(path, "rb") as f:
                    if f.read() == text.encode("utf-8"):
                        continue
            except OSError:
                pass
        _write_text_atomic(path, text)
        changes.append(("write", name))
    return changes
