#!/usr/bin/env python3
"""shortcut_ledger.py — list declared shortcuts (``shortcut: <limit>, <when to upgrade>``).

The software-engineer's Declared Shortcuts reflex marks every deliberately
limited implementation with a comment of that form. This script collects
them so the debt is a list someone can act on, not scattered comments.

Usage:
  python3 shortcut_ledger.py [--root DIR] [--json]
  python3 shortcut_ledger.py --since <git-ref> [--root DIR] [--json]

Without ``--since`` it scans every git-tracked file under ``--root`` (every
file when ``--root`` is not a git work tree). With ``--since`` it reports
only shortcuts on lines added by ``<ref>...HEAD``. Prose files (``.md``,
``.rst``, ``.txt``) are skipped: they describe the convention, they do not
carry shortcuts. Always exits 0 (advisory), except 2 on a git error.
Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

# A comment marker, optional whitespace, then the keyword. The marker keeps
# ordinary prose ("a shortcut: ...") inside string literals from matching.
SHORTCUT_RE = re.compile(
    r"(?:#|//|--|/\*|<!--|;|^\s*\*)\s*shortcut:\s*(?P<body>.+?)\s*(?:\*/|-->)?\s*$",
    re.IGNORECASE,
)
PROSE_SUFFIXES = {".md", ".rst", ".txt"}
MAX_FILE_BYTES = 1_000_000
HUNK_RE = re.compile(
    r"^@@ -\d+(?:,(?P<old>\d+))? \+(?P<start>\d+)(?:,(?P<new>\d+))? @@"
)
MISSING_UPGRADE = "(no upgrade trigger given)"


@dataclass
class Shortcut:
    path: str
    line: int
    limit: str
    upgrade: str


def parse_line(text: str) -> tuple[str, str] | None:
    """Return ``(limit, upgrade)`` for a shortcut comment line, else ``None``."""
    match = SHORTCUT_RE.search(text)
    if not match:
        return None
    limit, sep, upgrade = match.group("body").partition(",")
    limit, upgrade = limit.strip(), upgrade.strip()
    if not limit:
        return None
    return limit, (upgrade if sep and upgrade else MISSING_UPGRADE)


def _is_prose(path: str) -> bool:
    return Path(path).suffix.lower() in PROSE_SUFFIXES


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _candidate_files(root: Path) -> list[str]:
    try:
        return [p for p in _git(root, "ls-files", "-z").split("\0") if p]
    except (subprocess.CalledProcessError, FileNotFoundError):
        found = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                found.append(os.path.relpath(os.path.join(dirpath, name), root))
        return found


def scan_tree(root: Path) -> list[Shortcut]:
    """Every shortcut comment in the files under ``root``."""
    shortcuts: list[Shortcut] = []
    for rel in sorted(_candidate_files(root)):
        if _is_prose(rel):
            continue
        path = root / rel
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            parsed = parse_line(line)
            if parsed:
                shortcuts.append(Shortcut(rel, number, *parsed))
    return shortcuts


def _diff_target(header: str) -> str | None:
    """Path from a ``+++ `` header; ``None`` for ``/dev/null`` (a deleted file)."""
    target = header[4:].rstrip("\t")
    if target.startswith('"') and target.endswith('"'):
        target = target[1:-1]
    return target[2:] if target.startswith("b/") else None


def scan_diff(diff: str) -> list[Shortcut]:
    """Shortcut comments on lines a unified diff adds.

    Hunk bodies are consumed by the line counts in their ``@@`` header, so an
    added line whose text starts with ``++ `` (diff line ``+++ i;``) is never taken for a
    file header.
    """
    shortcuts: list[Shortcut] = []
    path: str | None = None
    line_no = old_left = new_left = 0
    for raw in diff.splitlines():
        if old_left > 0 or new_left > 0:
            if raw.startswith("+"):
                parsed = parse_line(raw[1:])
                if parsed and path and not _is_prose(path):
                    shortcuts.append(Shortcut(path, line_no, *parsed))
                line_no += 1
                new_left -= 1
            elif raw.startswith("-"):
                old_left -= 1
            elif raw.startswith(" "):
                line_no += 1
                old_left -= 1
                new_left -= 1
            continue
        if raw.startswith("+++ "):
            path = _diff_target(raw)
            continue
        hunk = HUNK_RE.match(raw)
        if hunk:
            line_no = int(hunk.group("start"))
            old_left = int(hunk.group("old") or 1)
            new_left = int(hunk.group("new") or 1)
    return shortcuts


def render(shortcuts: list[Shortcut]) -> str:
    if not shortcuts:
        return "No declared shortcuts."
    return "\n".join(
        f"- {s.path}:{s.line} — {s.limit} — {s.upgrade}" for s in shortcuts
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="directory to scan")
    parser.add_argument("--since", help="only lines added by <ref>...HEAD")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    if args.since:
        try:
            diff = _git(root, "diff", "--unified=0", f"{args.since}...HEAD")
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            detail = getattr(exc, "stderr", "") or str(exc)
            print(
                f"shortcut_ledger: git diff failed: {detail.strip()}", file=sys.stderr
            )
            return 2
        shortcuts = scan_diff(diff)
    else:
        shortcuts = scan_tree(root)

    if args.json:
        print(json.dumps([asdict(s) for s in shortcuts], indent=2))
    else:
        print(render(shortcuts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
