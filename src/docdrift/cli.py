"""Command line: ``docdrift check | fix | suggest | github-review``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Set, Tuple

from docdrift import __version__
from docdrift.analyze import ALL_CODES, FunctionReport, analyze_source, fix_source
from docdrift.gitdiff import GitError, changed_lines, repo_root, show
from docdrift.suggest import build_comments

EXCLUDE_DIRS = {".git", ".hg", ".tox", ".nox", ".venv", "venv", "env", "node_modules", "build", "dist",
                "__pycache__", ".mypy_cache", ".pytest_cache", "site-packages"}


def _codes(ignore: Optional[str]) -> Set[str]:
    skip = {c.strip().upper() for c in (ignore or "").split(",") if c.strip()}
    return {c for c in ALL_CODES if not any(c.startswith(s) for s in skip)}


def _walk(paths: List[str]) -> List[str]:
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_DIRS and not d.endswith(".egg-info"))
            out += [os.path.join(root, f) for f in sorted(files) if f.endswith((".py", ".pyi"))]
    return out


def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


def collect(args) -> Tuple[List[Tuple[str, str, List[FunctionReport]]], Dict, Dict]:
    """[(path on disk, source, reports)], changed lines, hunks."""
    codes = _codes(args.ignore)
    results = []
    changed: Dict = {}
    hunks: Dict = {}
    head = getattr(args, "head", None)
    if args.base:
        root = repo_root()
        changed, hunks = changed_lines(args.base, head, cwd=root)
        filters = [os.path.relpath(os.path.abspath(p), root) for p in args.paths] if args.paths else []
        for rel, lines in sorted(changed.items()):
            if filters and not any(rel == f or rel.startswith(f.rstrip("/") + "/") or f == "." for f in filters):
                continue
            disk = os.path.join(root, rel)
            src = show(head, rel, cwd=root) if head else _read(disk)
            if src is None:
                continue
            try:
                reps = analyze_source(src, rel, codes, changed=lines)
            except SyntaxError:
                continue
            results.append((disk, src, reps))
    else:
        for path in _walk(args.paths or ["."]):
            src = _read(path)
            if src is None:
                continue
            try:
                reps = analyze_source(src, os.path.relpath(path).replace(os.sep, "/"), codes)
            except SyntaxError:
                continue
            results.append((path, src, reps))
    return results, changed, hunks


def cmd_check(args) -> int:
    results, _, _ = collect(args)
    n = 0
    for _, _, reps in results:
        for r in reps:
            for f in r.findings:
                print(f"{r.path}:{r.line}: {f.code} {r.qualname}: {f.message}")
                n += 1
    funcs = sum(len(reps) for _, _, reps in results)
    scope = "changed functions" if args.base else "functions"
    if n:
        print(f"\n{n} problem(s) in {funcs} {scope}. Run `docdrift fix{' --base ' + args.base if args.base else ''}` to fix them.")
        return 1
    print(f"No docstring drift in {scope} ({len(results)} file(s) checked).")
    return 0


def cmd_fix(args) -> int:
    results, _, _ = collect(args)
    fixed = 0
    for disk, src, reps in results:
        if not any(r.fixable for r in reps):
            continue
        new = fix_source(src, reps)
        with open(disk, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        fixed += sum(1 for r in reps if r.fixable)
        print(f"fixed {disk}: {', '.join(r.qualname for r in reps if r.fixable)}")
    print(f"{fixed} docstring(s) fixed. New entries say TODO: write their descriptions.")
    return 0


def cmd_suggest(args) -> int:
    results, changed, hunks = collect(args)
    reports = [r for _, _, reps in results for r in reps]
    comments = build_comments(reports, hunks if args.base else None, changed)
    if args.json:
        json.dump(comments, sys.stdout, indent=2)
        print()
    else:
        for c in comments:
            print(f"--- {c['path']}:{c.get('start_line', c['line'])}-{c['line']} ({c['kind']})")
            print(c["body"])
            print()
    return 1 if comments and args.exit_code else 0


def cmd_github_review(args) -> int:
    from docdrift.github import post_review

    results, changed, hunks = collect(args)
    reports = [r for _, _, reps in results for r in reps]
    comments = build_comments(reports, hunks, changed)
    post_review(comments)
    return 1 if comments and args.fail_on_drift else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="docdrift", description=(
        "Keep docstrings in step with signatures. With --base, only the functions changed since "
        "the merge base with that ref are looked at, so legacy code adds no noise."))
    p.add_argument("--version", action="version", version=f"docdrift {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, head=False):
        sp.add_argument("paths", nargs="*", help="files or folders (default: the whole tree)")
        sp.add_argument("--base", help="git ref to diff against (e.g. origin/main); only changed functions")
        if head:
            sp.add_argument("--head", help="git ref of the change (default: the working tree)")
        sp.add_argument("--ignore", help="comma-separated codes to skip, e.g. DD301 or DD3")

    common(sub.add_parser("check", help="report drift; exit 1 if any"), head=True)
    common(sub.add_parser("fix", help="rewrite docstrings in place"))
    s = sub.add_parser("suggest", help="review comments with suggestion blocks")
    common(s, head=True)
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument("--exit-code", action="store_true", help="exit 1 when there are suggestions")
    g = sub.add_parser("github-review", help="post suggestions as one PR review (GitHub Actions)")
    common(g, head=True)
    g.add_argument("--fail-on-drift", action="store_true", help="exit 1 when drift was found")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "github-review" and not args.base:
        print("docdrift github-review needs --base", file=sys.stderr)
        return 2
    try:
        return {"check": cmd_check, "fix": cmd_fix, "suggest": cmd_suggest,
                "github-review": cmd_github_review}[args.cmd](args)
    except GitError as err:
        print(f"docdrift: {err}", file=sys.stderr)
        return 2
