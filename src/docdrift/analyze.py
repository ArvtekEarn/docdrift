"""Compare each function's signature with its docstring and plan the fix.

Codes:
    DD101  parameter missing from the docstring
    DD102  docstring documents a parameter the signature no longer has
    DD103  parameters documented in a different order than the signature
    DD201  function returns a value but the docstring has no Returns
    DD202  docstring has Returns but the function is annotated ``-> None``
    DD301  exception raised in the body is not in Raises
"""

from __future__ import annotations

import ast
import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple

from docdrift.docstring import Docstring, Field, Section, is_blank

ALL_CODES = ("DD101", "DD102", "DD103", "DD201", "DD202", "DD301")
TODO = "TODO"
SKIP_RAISES = {"NotImplementedError"}
NONE_RETURNS = {"None", "NoReturn", "Never", "typing.NoReturn", "typing.Never"}


@dataclass
class Param:
    name: str  # as written in the signature, without stars
    stars: str  # "", "*" or "**"
    annotation: Optional[str]


@dataclass
class Finding:
    code: str
    message: str


@dataclass
class FunctionReport:
    path: str
    qualname: str
    line: int  # 1-based line of the def
    doc_start: int  # 1-based first line of the docstring
    doc_end: int  # 1-based last line of the docstring
    findings: List[Finding]
    old_lines: List[str]
    new_lines: List[str]
    style: str
    own_lines: Set[int] = field(default_factory=set)

    @property
    def fixable(self) -> bool:
        return self.old_lines != self.new_lines


# ---------------------------------------------------------------------------------------------
# Signature facts


def _ann(node: Optional[ast.expr]) -> Optional[str]:
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ast.unparse(node)


def _decorator_names(fn) -> List[str]:
    out = []
    for d in fn.decorator_list:
        target = d.func if isinstance(d, ast.Call) else d
        try:
            out.append(ast.unparse(target))
        except Exception:  # pragma: no cover - unparse handles every expression
            pass
    return out


def params_of(fn, in_class: bool) -> List[Param]:
    a = fn.args
    pos = list(a.posonlyargs) + list(a.args)
    decos = _decorator_names(fn)
    if in_class and pos and "staticmethod" not in decos:
        pos = pos[1:]  # self / cls / mcs
    out = [Param(p.arg, "", _ann(p.annotation)) for p in pos]
    if a.vararg:
        out.append(Param(a.vararg.arg, "*", _ann(a.vararg.annotation)))
    out += [Param(p.arg, "", _ann(p.annotation)) for p in a.kwonlyargs]
    if a.kwarg:
        out.append(Param(a.kwarg.arg, "**", _ann(a.kwarg.annotation)))
    return out


def own_nodes(fn) -> Iterator[ast.AST]:
    """Walk the body of ``fn`` without entering nested functions, lambdas or classes."""
    nested = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
    stack = [n for n in fn.body if not isinstance(n, nested)]
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            stack.append(child)


def raised_names(fn) -> List[str]:
    names: List[str] = []
    for node in own_nodes(fn):
        if isinstance(node, ast.Raise) and node.exc is not None:
            exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            if not isinstance(exc, (ast.Name, ast.Attribute)):
                continue
            name = ast.unparse(exc)
            last = name.rsplit(".", 1)[-1]
            if not last[:1].isupper() or last in SKIP_RAISES:
                continue  # `raise err` (a variable) or an abstract stub
            if name not in names:
                names.append(name)
    # own_nodes walks a stack, so restore source order
    order = {}
    for node in own_nodes(fn):
        if isinstance(node, ast.Raise) and node.exc is not None:
            exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            try:
                order.setdefault(ast.unparse(exc), (node.lineno, node.col_offset))
            except Exception:  # pragma: no cover
                pass
    return sorted(names, key=lambda n: order.get(n, (0, 0)))


def is_generator(fn) -> bool:
    return any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in own_nodes(fn))


def returns_value(fn) -> bool:
    if fn.returns is not None:
        return _ann(fn.returns) not in NONE_RETURNS
    for node in own_nodes(fn):
        if isinstance(node, ast.Return) and node.value is not None:
            if isinstance(node.value, ast.Constant) and node.value.value is None:
                continue
            return True
    return False


def returns_none_annotated(fn) -> bool:
    return fn.returns is not None and _ann(fn.returns) == "None"


def is_stub(fn) -> bool:
    """Body is only a docstring, ``pass``, ``...`` or ``raise NotImplementedError``."""
    for node in fn.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if isinstance(node, ast.Pass):
            continue
        if isinstance(node, ast.Raise) and node.exc is not None:
            exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            if isinstance(exc, ast.Name) and exc.id == "NotImplementedError":
                continue
        return False
    return True


def skip_returns(fn) -> bool:
    decos = _decorator_names(fn)
    if fn.name in ("__init__", "__post_init__", "__new__") or is_generator(fn):
        return True
    if is_stub(fn) and not returns_none_annotated(fn):
        return True  # abstract / protocol stubs: don't demand a Returns section
    return any(d.endswith("property") or d.endswith(".setter") or d.endswith(".deleter")
               or d.endswith("cached_property") for d in decos)


# ---------------------------------------------------------------------------------------------
# Planning edits


@dataclass
class Edit:
    start: int
    end: int
    prio: int
    new: List[str]


def apply_edits(lines: List[str], edits: List[Edit]) -> List[str]:
    edits = sorted(edits, key=lambda e: (e.start, 0 if e.end == e.start else 1, e.prio))
    out: List[str] = []
    ei = 0
    skip_to = 0
    for i in range(len(lines) + 1):
        while ei < len(edits) and edits[ei].start == i:
            out.extend(edits[ei].new)
            skip_to = max(skip_to, edits[ei].end)
            ei += 1
        if i == len(lines):
            break
        if i < skip_to:
            continue
        out.append(lines[i])
    return out


def _removal(ds: Docstring, start: int, end: int, prio: int) -> Edit:
    """Remove lines [start, end) and one of the blank lines around them."""
    lines = ds.lines
    before_blank = start - 1 >= 1 and is_blank(lines[start - 1])
    if end < ds.closing and is_blank(lines[end]) and before_blank:
        end += 1
    elif end >= ds.closing and before_blank:
        start -= 1
    return Edit(start, end, prio, [])


RANK = {"params": 0, "returns": 1, "yields": 1, "raises": 2}


def _section_insert_point(ds: Docstring, kind: str) -> Tuple[int, bool]:
    """Where a new section of ``kind`` goes: (line index, blank line goes before it?)."""
    rank = RANK[kind]
    ranked = [s for s in ds.sections if s.kind in RANK]
    for s in ranked:
        if RANK[s.kind] > rank:
            return s.header, False
    before = [s for s in ranked if RANK[s.kind] < rank]
    if before:
        return before[-1].end, True
    # No ranked section: put it after the last section, or at the end of the docstring.
    if ds.sections:
        return ds.sections[-1].end, True
    return ds.closing, True


def _entry_lines(ds: Docstring, start: int, end: int) -> List[str]:
    out = ds.lines[start:end]
    while out and is_blank(out[-1]):
        out.pop()
    return out


def _retype(rest: str, annotation: str, style: str) -> str:
    """After a rename, put the new annotation in place of the entry's old type (keep ", optional")."""
    if style == "numpy":
        m = re.match(r"^(\s*:\s*)([^,]+?)(\s*(?:,.*)?)$", rest)
        return m.group(1) + annotation + m.group(3) if m else rest
    m = re.match(r"^(\s*\()(.*?)((?:,\s*optional)?\)\s*:.*)$", rest)
    return m.group(1) + annotation + m.group(3) if m else rest


class Planner:
    def __init__(self, ds: Docstring, params: List[Param], fn, codes: Set[str]):
        self.ds = ds
        self.params = params
        self.fn = fn
        self.codes = codes
        self.findings: List[Finding] = []
        self.edits: List[Edit] = []
        self.ind = " " * ds.indent

    def add(self, code: str, msg: str) -> bool:
        if code in self.codes:
            self.findings.append(Finding(code, msg))
            return True
        return False

    def run(self) -> List[str]:
        if self.ds.style == "sphinx":
            self._sphinx()
        else:
            self._sections()
        if not self.edits:
            return list(self.ds.lines)
        return apply_edits(self.ds.lines, self.edits)

    # -- shared facts ------------------------------------------------------------------------
    def _param_diff(self, documented: List[List[str]]):
        expected = [p.name for p in self.params]
        doc_flat = [n for names in documented for n in names]
        missing = [p for p in self.params if p.name not in doc_flat]
        extra = [n for n in doc_flat if n not in expected]
        if any(p.stars == "**" for p in self.params):
            extra = []  # with **kwargs, extra names are usually documented keyword arguments
        # order by entry: a grouped entry ("x, y : int") sits where its first param is
        firsts = [min(expected.index(n) for n in names if n in expected)
                  for names in documented if any(n in expected for n in names)]
        return missing, extra, firsts != sorted(firsts)

    def _rename_pairs(self, documented: List[List[str]]) -> List[Tuple[int, Param]]:
        """(entry index, new param) when the change looks like renames: as many undocumented
        params as stale single-name entries, paired in order. Their descriptions are kept."""
        if "DD101" not in self.codes or "DD102" not in self.codes:
            return []
        if any(p.stars == "**" for p in self.params):
            return []
        expected = [p.name for p in self.params]
        flat = {n for names in documented for n in names}
        missing = [p for p in self.params if p.name not in flat]
        stale = [i for i, names in enumerate(documented) if len(names) == 1 and names[0] not in expected]
        if not missing or not stale or any(not names for names in documented):
            return []
        if len(missing) == len(stale):
            return list(zip(stale, missing))
        # otherwise only clear look-alikes: width -> widths, cfg -> config
        pairs, used = [], set()
        for i in stale:
            old = documented[i][0]
            scored = sorted(((difflib.SequenceMatcher(None, old, p.name).ratio(), n)
                             for n, p in enumerate(missing) if n not in used), reverse=True)
            if scored and scored[0][0] >= 0.75 and (len(scored) == 1 or scored[1][0] < scored[0][0]):
                used.add(scored[0][1])
                pairs.append((i, missing[scored[0][1]]))
        return pairs

    def _report_params(self, missing, extra, misordered, renames=()) -> None:
        for old, p in renames:
            self.add("DD101", f"parameter '{p.stars}{p.name}' is not documented")
            self.add("DD102", f"docstring documents '{old}', which is not in the signature "
                              f"(renamed to '{p.name}'? its description is kept)")
        for p in missing:
            self.add("DD101", f"parameter '{p.stars}{p.name}' is not documented")
        for n in extra:
            self.add("DD102", f"docstring documents '{n}', which is not in the signature")
        if misordered:
            self.add("DD103", "parameters are documented in a different order than the signature")

    def _returns_state(self, has_returns: bool) -> Tuple[bool, bool]:
        """(need to add Returns, need to remove Returns)."""
        if skip_returns(self.fn):
            return False, False
        add = returns_value(self.fn) and not has_returns
        remove = has_returns and returns_none_annotated(self.fn)
        if add:
            add = self.add("DD201", "function returns a value but the docstring has no Returns")
        if remove:
            remove = self.add("DD202", "docstring has Returns but the function returns None")
        return add, remove

    def _missing_raises(self, documented: Iterable[str]) -> List[str]:
        doc_last = {d.strip().rsplit(".", 1)[-1] for d in documented}
        out = []
        for name in raised_names(self.fn):
            if name.rsplit(".", 1)[-1] not in doc_last:
                if self.add("DD301", f"raises {name}, which is not in Raises"):
                    out.append(name)
        return out

    # -- Google / NumPy ----------------------------------------------------------------------
    def _new_param_entry(self, p: Param, eind: int) -> List[str]:
        sp = " " * eind
        name = p.stars + p.name
        if self.ds.style == "numpy":
            head = f"{sp}{name} : {p.annotation}" if p.annotation else f"{sp}{name}"
            return [head, f"{sp}    {TODO}"]
        typ = f" ({p.annotation})" if p.annotation else ""
        return [f"{sp}{name}{typ}: {TODO}"]

    def _new_section(self, kind: str, body: List[str]) -> List[str]:
        title = {"params": ("Args", "Parameters"), "returns": ("Returns", "Returns"),
                 "raises": ("Raises", "Raises")}[kind]
        if self.ds.style == "numpy":
            return [self.ind + title[1], self.ind + "-" * len(title[1])] + body
        return [self.ind + title[0] + ":"] + body

    def _insert_section(self, kind: str, body: List[str], prio: int) -> None:
        at, blank_before = _section_insert_point(self.ds, kind)
        lines = self._new_section(kind, body)
        if blank_before:
            prev = self.ds.lines[at - 1] if at - 1 >= 0 else ""
            lines = ([""] if not is_blank(prev) and at - 1 >= 1 else []) + lines
            if at < self.ds.closing and not is_blank(self.ds.lines[at]):
                lines = lines + [""]
        else:
            lines = lines + [""]
        self.edits.append(Edit(at, at, prio, lines))

    def _entry_indent(self, sec: Optional[Section]) -> int:
        if sec is not None and sec.entry_indent is not None:
            return sec.entry_indent
        if self.ds.style == "numpy":
            return sec.header_indent if sec is not None else self.ds.indent
        return (sec.header_indent if sec is not None else self.ds.indent) + 4

    def _sections(self) -> None:
        ds = self.ds
        sec = ds.section("params")
        if sec is not None:
            # "cell_position Offset in cells." (colon forgotten): count it as documenting the param
            names = {p.name for p in self.params}
            for e in sec.entries:
                if not e.names:
                    first = ds.lines[e.start].split(None, 1)[0].replace("\\", "").lstrip("*")
                    if first in names:
                        e.names = [first]
        documented = [e.names for e in sec.entries] if sec else []
        renames = []
        for idx, p in self._rename_pairs(documented):
            e = sec.entries[idx]
            old_name = e.names[0]
            line = ds.lines[e.start]
            m = re.match(r"^(\s*)\\?\*{0,2}\\?\*?" + re.escape(old_name) + r"\b", line)
            if not m:
                continue
            rest = line[m.end():]
            if p.annotation:
                rest = _retype(rest, p.annotation, ds.style or "")
            ds.lines[e.start] = m.group(1) + p.stars + p.name + rest
            e.names = [p.name]
            renames.append((old_name, p))
        documented = [e.names for e in sec.entries] if sec else []
        missing, extra, misordered = self._param_diff(documented)
        self._report_params(missing, extra, misordered, renames)
        missing = [p for p in missing if "DD101" in self.codes]
        do_extra = bool(extra) and "DD102" in self.codes
        do_order = misordered and "DD103" in self.codes

        if sec is None:
            if missing:
                eind = self._entry_indent(None)
                body = [l for p in missing for l in self._new_param_entry(p, eind)]
                self._insert_section("params", body, 0)
        elif missing or do_extra or do_order:
            self._rebuild_params(sec, missing, do_extra, do_order)

        rsec = ds.section("returns")
        add_ret, rm_ret = self._returns_state(rsec is not None or ds.section("yields") is not None)
        if add_ret:
            eind = self._entry_indent(None)
            ann = self.fn.returns
            typ = _ann(ann) if ann is not None else None
            if ds.style == "numpy":
                body = ([" " * eind + typ, " " * (eind + 4) + TODO] if typ else [" " * eind + TODO])
            else:
                body = [" " * eind + (f"{typ}: {TODO}" if typ else TODO)]
            self._insert_section("returns", body, 1)
        if rm_ret and rsec is not None:
            self.edits.append(_removal(ds, rsec.header, rsec.end, 1))

        xsec = ds.section("raises")
        documented_exc = [n for e in xsec.entries for n in e.names] if xsec else []
        new_exc = self._missing_raises(documented_exc)
        if new_exc:
            eind = self._entry_indent(xsec)
            sp = " " * eind
            if ds.style == "numpy":
                body = [l for n in new_exc for l in (sp + n, sp + "    " + TODO)]
            else:
                body = [f"{sp}{n}: {TODO}" for n in new_exc]
            if xsec is None:
                self._insert_section("raises", body, 2)
            else:
                self.edits.append(Edit(xsec.end, xsec.end, 2, body))

    def _rebuild_params(self, sec: Section, missing: List[Param], do_extra: bool, do_order: bool) -> None:
        ds = self.ds
        expected = [p.name for p in self.params]
        unknown = any(not e.names for e in sec.entries)
        eind = self._entry_indent(sec)
        if unknown:
            # Free text in the section: only append what is missing, touch nothing else.
            if missing:
                body = [l for p in missing for l in self._new_param_entry(p, eind)]
                self.edits.append(Edit(sec.end, sec.end, 0, body))
            return
        blocks = []  # (sort key, lines)
        spaced = any(ds.lines[e.end - 1].strip() == "" for e in sec.entries[:-1])
        for n, e in enumerate(sec.entries):
            keep_names = [x for x in e.names if x in expected]
            if not keep_names:
                if do_extra:
                    continue
                key = (len(expected), n)
            else:
                key = (expected.index(keep_names[0]), n) if do_order else (n, 0)
            blocks.append((key, _entry_lines(ds, e.start, e.end)))
        for p in missing:
            pos = expected.index(p.name)
            # reordering: by signature position; otherwise right after the previous documented param
            key = (pos, -1) if do_order else self._insertion_key(sec, pos, expected)
            blocks.append((key, self._new_param_entry(p, eind)))
        blocks.sort(key=lambda b: b[0])
        new: List[str] = []
        for i, (_, lines) in enumerate(blocks):
            if i and spaced:
                new.append("")
            new.extend(lines)
        if not new:
            self.edits.append(_removal(ds, sec.header, sec.end, 0))
        else:
            self.edits.append(Edit(sec.start, sec.end, 0, new))

    def _insertion_key(self, sec: Section, pos: int, expected: List[str]):
        """Sort key that drops a new entry right after the last documented param before it."""
        best = (-1, 0)
        for n, e in enumerate(sec.entries):
            kept = [x for x in e.names if x in expected]
            if kept and expected.index(kept[0]) < pos:
                best = max(best, (n, 0))
        return (best[0], 1 + pos)

    # -- Sphinx ------------------------------------------------------------------------------
    def _sphinx_param(self, p: Param, indent: int) -> List[str]:
        sp = " " * indent
        name = p.stars + p.name
        out = [f"{sp}:param {name}: {TODO}"]
        if p.annotation:
            out.append(f"{sp}:type {name}: {p.annotation}")
        return out

    def _sphinx(self) -> None:
        ds = self.ds
        fields = ds.fields
        ind = fields[0].indent if fields else ds.indent
        sp = " " * ind
        pfields = [f for f in fields if f.tag == "param"]
        tfields = [f for f in fields if f.tag == "type"]
        documented = [[f.arg] for f in pfields]
        renames = []
        for idx, p in self._rename_pairs(documented):
            old_name = pfields[idx].arg
            for f in [pfields[idx]] + [t for t in tfields if t.arg == old_name]:
                line = ds.lines[f.start]
                m = re.match(r"^(\s*:\w+\s+(?:[^:]*\s)?)\\?\*{0,2}\\?\*?" + re.escape(old_name) + r"(\s*:)", line)
                if m:
                    head, rest = m.group(1), line[m.end():]
                    if p.annotation and f.tag == "type":
                        rest = " " + p.annotation
                    elif p.annotation:
                        tm = re.match(r"^(\s*:\w+\s+)(\S.*?)(\s+)$", head)
                        if tm:  # ":param int old:" -> ":param <annotation> new:"
                            head = tm.group(1) + p.annotation + tm.group(3)
                    ds.lines[f.start] = head + p.stars + p.name + m.group(2) + rest
                    f.arg = p.name
            renames.append((old_name, p))
        documented = [[f.arg] for f in pfields]
        missing, extra, misordered = self._param_diff(documented)
        self._report_params(missing, extra, misordered, renames)
        missing = [p for p in missing if "DD101" in self.codes]
        do_extra = bool(extra) and "DD102" in self.codes
        do_order = misordered and "DD103" in self.codes
        expected = [p.name for p in self.params]

        ptfields = [f for f in fields if f.tag in ("param", "type")]
        contiguous = False
        if ptfields:
            a, b = fields.index(ptfields[0]), fields.index(ptfields[-1])
            contiguous = all(f.tag in ("param", "type") for f in fields[a:b + 1])

        def after_params() -> int:
            if ptfields:
                return max(f.end for f in ptfields)
            later = [f for f in fields if f.tag in ("returns", "rtype", "raises", "yields")]
            if later:
                return min(f.start for f in later)
            return self._sphinx_end()

        if (missing or do_extra or do_order) and contiguous:
            groups = []  # (key, lines)
            used_types = set()
            for n, pf in enumerate(pfields):
                if pf.arg not in expected:
                    if do_extra:
                        continue
                    key = (len(expected), n)
                else:
                    key = (expected.index(pf.arg), n) if do_order else (n, 0)
                lines = _entry_lines(ds, pf.start, pf.end)
                for tf in tfields:
                    if tf.arg == pf.arg:
                        lines = lines + _entry_lines(ds, tf.start, tf.end)
                        used_types.add(id(tf))
                groups.append((key, lines))
            for tf in tfields:  # orphan :type: fields
                if id(tf) not in used_types:
                    if tf.arg not in expected and do_extra:
                        continue
                    key = (expected.index(tf.arg), 99) if tf.arg in expected and do_order else (len(pfields) + 1, 0)
                    groups.append((key, _entry_lines(ds, tf.start, tf.end)))
            for p in missing:
                pos = expected.index(p.name)
                if do_order:
                    key = (pos, -1)
                else:
                    best = -1
                    for n, pf in enumerate(pfields):
                        if pf.arg in expected and expected.index(pf.arg) < pos:
                            best = max(best, n)
                    key = (best, 1 + pos)
                groups.append((key, self._sphinx_param(p, ind)))
            groups.sort(key=lambda g: g[0])
            new = [l for _, lines in groups for l in lines]
            start = min(f.start for f in ptfields)
            end = max(f.end for f in ptfields)
            if new:
                self.edits.append(Edit(start, end, 0, new))
            else:
                self.edits.append(_removal(ds, start, end, 0))
        else:
            if do_extra:
                for f in ptfields:
                    if f.arg not in expected:
                        self.edits.append(Edit(f.start, f.end, 0, []))
            if missing:
                at = after_params()
                body = [l for p in missing for l in self._sphinx_param(p, ind)]
                self.edits.append(Edit(at, at, 0, self._sphinx_pad(at, body)))

        has_ret = any(f.tag in ("returns", "rtype", "yields") for f in fields)
        add_ret, rm_ret = self._returns_state(has_ret)
        if add_ret:
            body = [f"{sp}:returns: {TODO}"]
            if self.fn.returns is not None:
                body.append(f"{sp}:rtype: {_ann(self.fn.returns)}")
            raises = [f for f in fields if f.tag == "raises"]
            at = min(f.start for f in raises) if raises else after_params() if ptfields else self._sphinx_end()
            self.edits.append(Edit(at, at, 1, self._sphinx_pad(at, body)))
        if rm_ret:
            for f in fields:
                if f.tag in ("returns", "rtype"):
                    self.edits.append(Edit(f.start, f.end, 1, []))

        rfields = [f for f in fields if f.tag == "raises"]
        new_exc = self._missing_raises([n for f in rfields for n in f.arg.split(",")])
        if new_exc:
            body = [f"{sp}:raises {n}: {TODO}" for n in new_exc]
            if rfields:
                at = max(f.end for f in rfields)
            else:
                later = [f for f in fields if f.tag in ("param", "type", "returns", "rtype")]
                at = max(f.end for f in later) if later else self._sphinx_end()
            self.edits.append(Edit(at, at, 2, self._sphinx_pad(at, body)))

    def _sphinx_end(self) -> int:
        return self.ds.closing

    def _sphinx_pad(self, at: int, body: List[str]) -> List[str]:
        """A blank line before new fields when they follow prose rather than another field."""
        prev = self.ds.lines[at - 1] if at >= 1 else ""
        if at - 1 >= 1 and not is_blank(prev):
            starts = {f.start for f in self.ds.fields}
            # previous line belongs to a field when some field covers it
            in_field = any(f.start <= at - 1 < f.end for f in self.ds.fields)
            if not in_field and at - 1 not in starts:
                return [""] + body
        return body


# ---------------------------------------------------------------------------------------------
# Walking a module


def iter_functions(tree: ast.AST) -> Iterator[Tuple[ast.AST, str, bool]]:
    """Yield (function node, qualname, defined directly in a class)."""

    def walk(node, prefix: str, in_class: bool):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = f"{prefix}{child.name}"
                yield child, q, in_class
                yield from walk(child, q + ".", False)
            elif isinstance(child, ast.ClassDef):
                yield from walk(child, f"{prefix}{child.name}.", True)
            else:
                yield from walk(child, prefix, in_class)

    yield from walk(tree, "", False)


def own_line_set(fn) -> Set[int]:
    start = min([fn.lineno] + [d.lineno for d in fn.decorator_list])
    lines = set(range(start, (fn.end_lineno or fn.lineno) + 1))
    for node in ast.walk(fn):
        if node is fn:
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            s = min([node.lineno] + [d.lineno for d in node.decorator_list])
            lines -= set(range(s, (node.end_lineno or node.lineno) + 1))
    return lines


def analyze_source(source: str, path: str = "<string>", codes: Optional[Set[str]] = None,
                   changed: Optional[Set[int]] = None) -> List[FunctionReport]:
    """Reports for every function whose docstring drifted (only ``changed`` lines, if given)."""
    codes = set(ALL_CODES) if codes is None else codes
    tree = ast.parse(source)
    file_lines = source.splitlines()
    reports = []
    for fn, qualname, in_class in iter_functions(tree):
        if "overload" in [d.rsplit(".", 1)[-1] for d in _decorator_names(fn)]:
            continue
        own = own_line_set(fn)
        if changed is not None and not (own & changed):
            continue
        if not fn.body:
            continue
        first = fn.body[0]
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)):
            continue
        raw = file_lines[first.lineno - 1:first.end_lineno]
        if not raw or raw[0][:first.col_offset].strip():
            continue  # docstring on the def line
        ds = Docstring(raw, first.col_offset)
        if ds.is_short:
            continue
        planner = Planner(ds, params_of(fn, in_class), fn, codes)
        new = ds.render(planner.run())
        if not planner.findings:
            continue
        reports.append(FunctionReport(path, qualname, fn.lineno, first.lineno, first.end_lineno,
                                      planner.findings, raw, new, ds.style or "", own))
    return reports


def fix_source(source: str, reports: List[FunctionReport]) -> str:
    eol = "\r\n" if "\r\n" in source else "\n"
    trailing = source.endswith(("\n", "\r"))
    lines = source.splitlines()
    for r in sorted(reports, key=lambda r: r.doc_start, reverse=True):
        if r.fixable:
            lines[r.doc_start - 1:r.doc_end] = r.new_lines
    out = eol.join(lines)
    return out + eol if trailing else out
