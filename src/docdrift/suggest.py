"""Turn reports into GitHub review comments with ```suggestion blocks."""

from __future__ import annotations

import hashlib
from typing import Dict, List, Optional, Tuple

from docdrift.analyze import FunctionReport


def minimal_span(old: List[str], new: List[str]) -> Tuple[int, int, List[str]]:
    """Smallest old-line range [i, j) to replace with the returned lines (never empty)."""
    p = 0
    while p < len(old) and p < len(new) and old[p] == new[p]:
        p += 1
    s = 0
    while s < len(old) - p and s < len(new) - p and old[-1 - s] == new[-1 - s]:
        s += 1
    i, j = p, len(old) - s
    repl = new[p:len(new) - s]
    if i == j:  # pure insertion: GitHub needs at least one line, so take the line above along
        i -= 1
        repl = [old[i]] + repl
    return i, j, repl


def _fence(lines: List[str]) -> str:
    longest = 2
    for line in lines:
        run = 0
        for ch in line:
            run = run + 1 if ch == "`" else 0
            longest = max(longest, run)
    return "`" * (longest + 1)


def marker(r: FunctionReport, repl: List[str]) -> str:
    h = hashlib.sha1("\n".join([r.path, r.qualname] + repl).encode()).hexdigest()[:12]
    return f"<!-- docdrift:{r.path}:{r.qualname}:{h} -->"


def summary(r: FunctionReport) -> str:
    items = "".join(f"\n- `{f.code}` {f.message}" for f in r.findings)
    return f"**docdrift** · docstring of `{r.qualname}` is out of step with its signature:{items}"


def in_one_hunk(start: int, end: int, hunks: List[Tuple[int, int]]) -> bool:
    return any(a <= start and end <= b for a, b in hunks)


def build_comments(reports: List[FunctionReport],
                   hunks: Optional[Dict[str, List[Tuple[int, int]]]] = None,
                   changed: Optional[Dict[str, set]] = None) -> List[dict]:
    """One review comment per function.

    When the docstring lines sit inside a diff hunk, the comment is a one-click suggestion.
    Otherwise GitHub refuses a comment there, so it is anchored on the last changed line of the
    function and shows the fix as a diff to apply with ``docdrift fix``.
    """
    out = []
    for r in reports:
        if not r.fixable:
            continue
        i, j, repl = minimal_span(r.old_lines, r.new_lines)
        start, end = r.doc_start + i, r.doc_start + j - 1
        mark = marker(r, repl)
        file_hunks = (hunks or {}).get(r.path)
        if file_hunks is None or in_one_hunk(start, end, file_hunks):
            fence = _fence(repl)
            body = f"{summary(r)}\n\n{fence}suggestion\n" + "\n".join(repl) + f"\n{fence}\n{mark}"
            c = {"path": r.path, "line": end, "side": "RIGHT", "body": body, "kind": "suggestion"}
            if start < end:
                c["start_line"] = start
                c["start_side"] = "RIGHT"
        else:
            touched = sorted(l for l in (changed or {}).get(r.path, set()) if l in r.own_lines)
            anchor = touched[0] if touched else r.line  # usually the changed signature line
            if j - i == 1 and repl[:1] == r.old_lines[i:j] and len(repl) > 1:
                diff = [f" {repl[0]}"] + [f"+{l}" for l in repl[1:]]  # pure insertion
            else:
                diff = [f"-{l}" for l in r.old_lines[i:j]] + [f"+{l}" for l in repl]
            fence = _fence(diff)
            body = (f"{summary(r)}\n\nThe docstring (lines {start}-{end}) is outside this diff, so "
                    f"GitHub can't take a one-click suggestion there. Run `docdrift fix` or apply:\n\n"
                    f"{fence}diff\n" + "\n".join(diff) + f"\n{fence}\n{mark}")
            c = {"path": r.path, "line": anchor, "side": "RIGHT", "body": body, "kind": "comment"}
        c.update({"qualname": r.qualname, "codes": [f.code for f in r.findings], "marker": mark,
                  "doc_start": start, "doc_end": end})
        out.append(c)
    return out
