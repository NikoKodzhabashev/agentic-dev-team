"""Tests for skills/shortcut-ledger/scripts/shortcut_ledger.py.

Covers: parsing a shortcut comment across comment styles, the missing
upgrade-trigger fallback, prose lines that must not match, tree scans that
skip prose files, diff scans that report only added lines with correct line
numbers, and the end-to-end ``--since`` path against a real git repository.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "shortcut-ledger" / "scripts"),
)

# Built at runtime so this file does not list itself in the ledger.
SC = "short" + "cut"
SC_UP = SC.upper()

from shortcut_ledger import (
    MISSING_UPGRADE,
    Shortcut,
    main,
    parse_line,
    scan_diff,
    scan_tree,
)


@pytest.mark.parametrize(
    "line",
    [
        f"x = load(f)  # {SC}: whole file in memory, stream it past 100 MB",
        f"const x = load(f); // {SC}: whole file in memory, stream it past 100 MB",
        f"/* {SC}: whole file in memory, stream it past 100 MB */",
        f"  * {SC}: whole file in memory, stream it past 100 MB",
        f"-- {SC_UP}: whole file in memory, stream it past 100 MB",
        f"<!-- {SC}: whole file in memory, stream it past 100 MB -->",
    ],
)
def test_parse_line_reads_limit_and_upgrade_across_comment_styles(line):
    assert parse_line(line) == ("whole file in memory", "stream it past 100 MB")


def test_parse_line_flags_a_missing_upgrade_trigger():
    assert parse_line(f"# {SC}: no retries") == ("no retries", MISSING_UPGRADE)


@pytest.mark.parametrize(
    "line",
    [
        f'msg = "a {SC}: not a comment"',
        f"# {SC}:",
        "# shortcuts are fine here",
    ],
)
def test_parse_line_ignores_non_shortcut_lines(line):
    assert parse_line(line) is None


def test_scan_tree_finds_code_shortcuts_and_skips_prose(tmp_path):
    (tmp_path / "app.py").write_text(
        f"a = 1\nb = 2  # {SC}: no cache, add one at 10 rps\n"
    )
    (tmp_path / "README.md").write_text(f"# {SC}: example in docs, ignore\n")
    (tmp_path / "blob.bin").write_bytes(b"\xff\xfe\x00# " + SC.encode() + b": x, y")

    assert scan_tree(tmp_path) == [
        Shortcut("app.py", 2, "no cache", "add one at 10 rps"),
    ]


def test_scan_diff_reports_only_added_lines_with_new_line_numbers():
    diff = "\n".join(
        [
            "diff --git a/app.py b/app.py",
            "--- a/app.py",
            "+++ b/app.py",
            "@@ -3,0 +4,2 @@",
            "+y = 2",
            f"+z = 3  # {SC}: linear scan, index it past 1k rows",
            "@@ -10 +11 @@",
            f"-old = 1  # {SC}: removed, gone",
            "+new = 1",
            "diff --git a/docs.md b/docs.md",
            "+++ b/docs.md",
            "@@ -0,0 +1 @@",
            f"+# {SC}: prose, ignored",
            "diff --git a/gone.py b/gone.py",
            "+++ /dev/null",
            "@@ -1 +0,0 @@",
            f"-# {SC}: deleted file, ignored",
        ]
    )

    assert scan_diff(diff) == [
        Shortcut("app.py", 5, "linear scan", "index it past 1k rows"),
    ]


def test_scan_diff_does_not_mistake_an_added_plus_plus_line_for_a_header():
    diff = "\n".join(
        [
            "+++ b/loop.c",
            "@@ -1,0 +2,2 @@",
            "+++ i;",
            f"+n = 0; // {SC}: fixed buffer, grow it past 4 KB",
        ]
    )

    assert scan_diff(diff) == [
        Shortcut("loop.c", 3, "fixed buffer", "grow it past 4 KB"),
    ]


def _git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def test_main_since_lists_shortcuts_added_after_the_base(tmp_path, capsys):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.py").write_text(f"x = 1  # {SC}: old debt, later\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "feature")
    (tmp_path / "a.py").write_text(
        f"x = 1  # {SC}: old debt, later\ny = 2  # {SC}: new debt, soon\n"
    )
    _git(tmp_path, "commit", "-q", "-am", "feature")

    assert main(["--root", str(tmp_path), "--since", "main", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"path": "a.py", "line": 2, "limit": "new debt", "upgrade": "soon"}
    ]


def test_main_since_with_unknown_ref_exits_2(tmp_path, capsys):
    _git(tmp_path, "init", "-q")

    assert main(["--root", str(tmp_path), "--since", "nope"]) == 2
    assert "git diff failed" in capsys.readouterr().err
