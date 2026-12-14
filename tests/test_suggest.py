from docdrift.analyze import FunctionReport, Finding
from docdrift.suggest import build_comments, minimal_span


def test_minimal_span_replacement():
    old = ['"""S.', "", "Args:", "    b: x.", '"""']
    new = ['"""S.', "", "Args:", "    c: TODO", '"""']
    assert minimal_span(old, new) == (3, 4, ["    c: TODO"])


def test_minimal_span_pure_insertion_takes_line_above():
    old = ['"""S.', "", "Args:", "    a: x.", '"""']
    new = ['"""S.', "", "Args:", "    a: x.", "    b: TODO", '"""']
    assert minimal_span(old, new) == (3, 4, ["    a: x.", "    b: TODO"])


def test_minimal_span_pure_deletion():
    old = ['"""S.', "Args:", "    a: x.", "    b: y.", '"""']
    new = ['"""S.', "Args:", "    a: x.", '"""']
    assert minimal_span(old, new) == (3, 4, [])


def _report(old, new):
    return FunctionReport("m.py", "f", 1, 2, 1 + len(old), [Finding("DD101", "x")], old, new, "google", {1, 2})


def test_suggestion_fence_longer_than_backticks_inside():
    old = ['    """S.', "    Args:", "        a: ```x```.", '    """']
    new = ['    """S.', "    Args:", "        a: ```x```.", "        b: TODO", '    """']
    (c,) = build_comments([_report(old, new)])
    assert "````suggestion\n" in c["body"]
    assert c["line"] == 4 and "start_line" not in c  # one line above the insertion


def test_multi_line_range_has_start_line():
    old = ['    """S.', "    Args:", "        c: see.", "        a: ay.", '    """']
    new = ['    """S.', "    Args:", "        a: ay.", "        c: see.", '    """']
    (c,) = build_comments([_report(old, new)])
    assert (c["start_line"], c["line"]) == (4, 5)
