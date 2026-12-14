import json
import os
import subprocess
import textwrap

import pytest

from docdrift.cli import main
from docdrift.gitdiff import parse_diff

LEGACY = textwrap.dedent('''
    def legacy(a, b):
        """Old drift nobody touches.

        Args:
            a: ay.
            zzz: wrong since 2015.
        """


    def target(a, b):
        """Target.

        Args:
            a: ay.
            b: bee.
        """
        return None
''').lstrip()


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


@pytest.fixture
def repo(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "mod.py").write_text(LEGACY)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "feature")
    (tmp_path / "mod.py").write_text(LEGACY.replace("def target(a, b):", "def target(a, c):"))
    git(tmp_path, "commit", "-qam", "rename b to c")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_full_mode_sees_legacy_drift(repo, capsys):
    assert main(["check"]) == 1
    out = capsys.readouterr().out
    assert "legacy" in out and "target" in out


def test_diff_mode_ignores_unchanged_functions(repo, capsys):
    assert main(["check", "--base", "main"]) == 1
    out = capsys.readouterr().out
    assert "target" in out and "legacy" not in out
    assert "DD101" in out and "DD102" in out


def test_diff_mode_clean_when_nothing_relevant_changed(repo, capsys):
    git(repo, "checkout", "-q", "main")
    git(repo, "checkout", "-qb", "other")
    (repo / "mod.py").write_text(LEGACY + "\nX = 1\n")
    git(repo, "commit", "-qam", "unrelated")
    assert main(["check", "--base", "main"]) == 0


def test_fix_in_diff_mode_only_touches_changed_function(repo, capsys):
    assert main(["fix", "--base", "main"]) == 0
    text = (repo / "mod.py").read_text()
    assert "zzz: wrong since 2015." in text  # legacy untouched
    assert "c: bee." in text and "b: bee." not in text  # rename: description kept
    assert main(["check", "--base", "main"]) == 0


def test_suggest_json_is_a_one_click_suggestion_inside_the_hunk(repo, capsys):
    # the author also touched the docstring, so its Args block is inside the diff hunk
    (repo / "mod.py").write_text(LEGACY.replace("def target(a, b):", "def target(a, c):")
                                 .replace("        a: ay.\n        b: bee.", "        a: ay, edited.\n        b: bee."))
    git(repo, "commit", "-qam", "edit doc")
    assert main(["suggest", "--json", "--base", "main", "--head", "HEAD"]) == 0
    comments = json.loads(capsys.readouterr().out)
    assert len(comments) == 1
    c = comments[0]
    assert c["path"] == "mod.py" and c["kind"] == "suggestion" and c["side"] == "RIGHT"
    lines = (repo / "mod.py").read_text().splitlines()
    assert lines[c["line"] - 1].strip() == "b: bee."  # the replaced line
    assert "```suggestion\n        c: bee.\n```" in c["body"]
    assert "<!-- docdrift:mod.py:target:" in c["body"]


def test_suggest_outside_hunk_falls_back_to_diff_comment(repo, capsys):
    # the fixture only changed the def line: the Args block is more than 3 lines below it
    assert main(["suggest", "--json", "--base", "main", "--head", "HEAD"]) == 0
    (c,) = json.loads(capsys.readouterr().out)
    assert c["kind"] == "comment"
    lines = (repo / "mod.py").read_text().splitlines()
    assert lines[c["line"] - 1].startswith("def target(a, c)")
    assert "```diff\n-        b: bee.\n+        c: bee.\n```" in c["body"]


def test_uncommitted_changes_count_without_head(repo, capsys):
    (repo / "mod.py").write_text(LEGACY.replace("def legacy(a, b):", "def legacy(a, b, d):"))
    git(repo, "commit", "-qam", "undo")  # target back to b, legacy changed
    assert main(["check", "--base", "main"]) == 1
    out = capsys.readouterr().out
    assert "legacy" in out and "target" not in out


def test_parse_diff_deletion_and_hunks():
    text = textwrap.dedent('''\
        diff --git a/x.py b/x.py
        --- a/x.py
        +++ b/x.py
        @@ -3,2 +3,0 @@
        -a
        -b
        @@ -10 +8,2 @@
        -old
        +new
        +new2
        ''')
    changed, hunks = parse_diff(text)
    assert {3, 4, 8, 9} <= changed["x.py"]
    assert hunks["x.py"] == [(8, 9)]


def test_bad_base_gives_exit_2(repo, capsys):
    assert main(["check", "--base", "does-not-exist"]) == 2
