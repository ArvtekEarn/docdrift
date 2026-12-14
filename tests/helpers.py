import ast
import textwrap

from docdrift.analyze import analyze_source, fix_source


def fix(src, **kw):
    src = textwrap.dedent(src)
    reps = analyze_source(src, "m.py", **kw)
    out = fix_source(src, reps)
    ast.parse(out)  # still valid Python
    return out, reps


def codes(src, **kw):
    return sorted(f.code for r in analyze_source(textwrap.dedent(src), "m.py", **kw) for f in r.findings)


def d(s):
    return textwrap.dedent(s)
