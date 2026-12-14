import io
import json
import urllib.error

from docdrift.github import post_review

COMMENT = {"path": "m.py", "line": 5, "side": "RIGHT", "body": "**docdrift** · x\n\n```suggestion\ny\n```\n<!-- docdrift:m.py:f:abc -->",
           "kind": "suggestion", "marker": "<!-- docdrift:m.py:f:abc -->", "doc_start": 5, "doc_end": 5}


class Resp:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.data).encode()


def event(tmp_path, fork=False):
    ev = {"pull_request": {"number": 7, "head": {"sha": "abc123", "repo": {"full_name": "fork/r" if fork else "o/r"}},
                           "base": {"repo": {"full_name": "o/r"}}}}
    p = tmp_path / "event.json"
    p.write_text(json.dumps(ev))
    return {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "o/r", "GITHUB_EVENT_PATH": str(p)}


def test_posts_one_review(tmp_path):
    calls = []

    def opener(req):
        calls.append(req)
        return Resp([] if req.get_method() == "GET" else {"id": 1})

    out = io.StringIO()
    assert post_review([COMMENT], event(tmp_path), opener, out) == "review"
    post = calls[-1]
    assert post.full_url == "https://api.github.com/repos/o/r/pulls/7/reviews"
    payload = json.loads(post.data)
    assert payload["commit_id"] == "abc123" and payload["event"] == "COMMENT"
    assert payload["comments"] == [{"path": "m.py", "line": 5, "side": "RIGHT", "body": COMMENT["body"]}]
    assert post.headers["Authorization"] == "Bearer t"


def test_skips_already_posted(tmp_path):
    def opener(req):
        assert req.get_method() == "GET"
        return Resp([{"body": COMMENT["body"]}])

    assert post_review([COMMENT], event(tmp_path), opener, io.StringIO()) == "skipped"


def test_fork_pr_writes_annotations(tmp_path):
    out = io.StringIO()

    def opener(req):
        raise AssertionError("no API call for forks")

    assert post_review([COMMENT], event(tmp_path, fork=True), opener, out) == "annotations"
    assert "::warning file=m.py,line=5,endLine=5,title=docdrift::" in out.getvalue()


def test_forbidden_falls_back_to_annotations(tmp_path):
    def opener(req):
        if req.get_method() == "GET":
            return Resp([])
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    out = io.StringIO()
    assert post_review([COMMENT], event(tmp_path), opener, out) == "annotations"
    assert "HTTP 403" in out.getvalue() and "::warning" in out.getvalue()


def test_nothing_to_post(tmp_path):
    assert post_review([], event(tmp_path), lambda r: None, io.StringIO()) == "none"
