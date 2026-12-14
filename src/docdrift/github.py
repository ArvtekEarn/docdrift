"""Post docdrift comments as one pull request review, or as annotations when that is not allowed."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, TextIO

Opener = Callable[[urllib.request.Request], object]


def _request(opener: Opener, method: str, url: str, token: str, payload: Optional[dict] = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "docdrift",
        **({"Content-Type": "application/json"} if data else {}),
    })
    with opener(req) as resp:  # type: ignore[attr-defined]
        body = resp.read()
        return json.loads(body) if body else None


def _escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotate(comments: List[dict], out: TextIO = sys.stdout) -> None:
    for c in comments:
        first = c["body"].split("\n\n", 1)[0].replace("**docdrift** · ", "")
        msg = _escape(first + "\nRun `docdrift fix` to apply the fix.")
        end = c.get("doc_end", c["line"])
        start = c.get("doc_start", c["line"])
        print(f"::warning file={c['path']},line={start},endLine={end},title=docdrift::{msg}", file=out)


def _existing_markers(opener: Opener, api: str, repo: str, pr: int, token: str) -> set:
    found = set()
    for page in range(1, 11):
        items = _request(opener, "GET", f"{api}/repos/{repo}/pulls/{pr}/comments?per_page=100&page={page}",
                         token) or []
        for item in items:
            body = item.get("body") or ""
            i = body.find("<!-- docdrift:")
            if i >= 0:
                found.add(body[i:body.find("-->", i) + 3])
        if len(items) < 100:
            break
    return found


def post_review(comments: List[dict], env: Optional[Dict[str, str]] = None,
                opener: Opener = urllib.request.urlopen, out: TextIO = sys.stdout) -> str:
    """Returns what happened: "none", "review", "skipped" (all already posted) or "annotations"."""
    env = dict(os.environ) if env is None else env
    if not comments:
        print("docdrift: no docstring drift in the changed functions.", file=out)
        return "none"
    token = env.get("GITHUB_TOKEN") or env.get("INPUT_GITHUB_TOKEN") or ""
    repo = env.get("GITHUB_REPOSITORY", "")
    api = env.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    event = {}
    if env.get("GITHUB_EVENT_PATH") and os.path.exists(env["GITHUB_EVENT_PATH"]):
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            event = json.load(fh)
    pr = event.get("pull_request") or {}
    head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
    base_repo = ((pr.get("base") or {}).get("repo") or {}).get("full_name")
    if not (token and repo and pr.get("number")) or (head_repo and base_repo and head_repo != base_repo):
        why = "fork pull request (read-only token)" if pr.get("number") else "not a pull_request event"
        print(f"docdrift: {why}; writing annotations instead of a review.", file=out)
        annotate(comments, out)
        return "annotations"
    number = pr["number"]
    commit = (pr.get("head") or {}).get("sha") or env.get("DOCDRIFT_HEAD_SHA")
    try:
        seen = _existing_markers(opener, api, repo, number, token)
        fresh = [c for c in comments if c["marker"] not in seen]
        if not fresh:
            print("docdrift: every suggestion is already on the pull request.", file=out)
            return "skipped"
        n_sugg = sum(1 for c in fresh if c["kind"] == "suggestion")
        body = (f"**docdrift** found docstring drift in {len(fresh)} changed function(s). "
                f"{n_sugg} can be fixed with one click (*Commit suggestion*); "
                f"the rest need `docdrift fix` locally.")
        payload = {
            "commit_id": commit,
            "event": "COMMENT",
            "body": body,
            "comments": [{k: c[k] for k in ("path", "line", "side", "start_line", "start_side", "body")
                          if k in c} for c in fresh],
        }
        _request(opener, "POST", f"{api}/repos/{repo}/pulls/{number}/reviews", token, payload)
        print(f"docdrift: posted a review with {len(fresh)} comment(s).", file=out)
        return "review"
    except urllib.error.HTTPError as err:
        print(f"docdrift: GitHub refused the review (HTTP {err.code}); writing annotations instead. "
              f"Give the workflow `permissions: pull-requests: write` to get suggestions.", file=out)
        annotate(comments, out)
        return "annotations"
