"""Which lines a change touched, from ``git diff``."""

from __future__ import annotations

import re
import subprocess
from typing import Dict, List, Optional, Set, Tuple

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class GitError(RuntimeError):
    pass


def git(args: List[str], cwd: Optional[str] = None) -> str:
    proc = subprocess.run(["git", "-c", "core.quotepath=off"] + args, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


def repo_root(cwd: Optional[str] = None) -> str:
    return git(["rev-parse", "--show-toplevel"], cwd).strip()


def merge_base(base: str, head: Optional[str] = None, cwd: Optional[str] = None) -> str:
    return git(["merge-base", base, head or "HEAD"], cwd).strip()


def _diff(base: str, head: Optional[str], context: int, cwd: Optional[str]) -> str:
    args = ["diff", "--no-color", "--no-ext-diff", "--no-renames", f"-U{context}", base]
    if head:
        args.append(head)
    args += ["--", "*.py", "*.pyi"]
    return git(args, cwd)


def parse_diff(text: str) -> Tuple[Dict[str, Set[int]], Dict[str, List[Tuple[int, int]]]]:
    """(changed new-side lines per file, new-side hunk ranges per file)."""
    changed: Dict[str, Set[int]] = {}
    hunks: Dict[str, List[Tuple[int, int]]] = {}
    path = None
    new_line = 0
    for line in text.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
            if path is not None:
                changed.setdefault(path, set())
                hunks.setdefault(path, [])
            continue
        if line.startswith("--- ") or line.startswith("diff --git"):
            continue
        m = HUNK.match(line)
        if m:
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            new_line = start
            if path is not None:
                if count == 0:
                    # pure deletion after line `start`: the lines around it were touched
                    changed[path].update({start, start + 1})
                else:
                    hunks[path].append((start, start + count - 1))
            continue
        if path is None:
            continue
        if line.startswith("+"):
            changed[path].add(new_line)
            new_line += 1
        elif line.startswith("-"):
            changed[path].update({max(new_line - 1, 1), new_line})
        elif line.startswith(" "):
            new_line += 1
    return changed, hunks


def changed_lines(base: str, head: Optional[str] = None, cwd: Optional[str] = None,
                  context: int = 3) -> Tuple[Dict[str, Set[int]], Dict[str, List[Tuple[int, int]]]]:
    """Diff of ``head`` (or the working tree) against the merge base with ``base``."""
    mb = merge_base(base, head, cwd)
    return parse_diff(_diff(mb, head, context, cwd))


def show(rev: str, path: str, cwd: Optional[str] = None) -> str:
    return git(["show", f"{rev}:{path}"], cwd)
