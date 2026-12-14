"""Parse the structure of a docstring (Google, NumPy or Sphinx) without touching its text.

A docstring is held as the list of source lines it spans in the file: line 0 holds the opening
quotes, the last line the closing quotes. When the closing quotes share a line with text, that line
is split in two so sections can be appended; :meth:`Docstring.render` joins it back when nothing
was added at the end.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

GOOGLE_KINDS = {
    "args": "params",
    "arguments": "params",
    "parameters": "params",
    "params": "params",
    "returns": "returns",
    "return": "returns",
    "yields": "yields",
    "yield": "yields",
    "raises": "raises",
    "raise": "raises",
    "exceptions": "raises",
}
GOOGLE_OTHER = {
    "keyword args", "keyword arguments", "other parameters", "attributes", "example", "examples",
    "note", "notes", "todo", "warning", "warnings", "see also", "references", "methods", "warns",
}
GOOGLE_HEADER = re.compile(
    r"^(\s*)(" + "|".join(sorted((re.escape(k) for k in list(GOOGLE_KINDS) + list(GOOGLE_OTHER)),
                                 key=len, reverse=True)) + r")\s*:\s*$",
    re.IGNORECASE,
)

NUMPY_KINDS = {"parameters": "params", "returns": "returns", "return": "returns", "yields": "yields",
               "yield": "yields", "raises": "raises", "raise": "raises"}
NUMPY_ANY_HEADER = re.compile(r"^(\s*)([A-Za-z][\w ]*?)\s*$")
NUMPY_HEADER = re.compile(
    r"^(\s*)(Parameters|Returns|Yields|Raises|Receives|Other Parameters|Attributes|Methods|Examples|"
    r"Notes|See Also|References|Warns|Warnings)\s*$"
)
DASHES = re.compile(r"^\s*-{3,}\s*$")

SPHINX_FIELD = re.compile(r"^(\s*):([A-Za-z]+)(?:\s+([^:]*?))?\s*:(?:\s|$)")
SPHINX_TAGS = {
    "param": "param", "parameter": "param", "arg": "param", "argument": "param",
    "type": "type",
    "returns": "returns", "return": "returns",
    "rtype": "rtype",
    "raises": "raises", "raise": "raises", "except": "raises", "exception": "raises",
    "yield": "yields", "yields": "yields", "ytype": "yields",
}

GOOGLE_PARAM = re.compile(r"^\s*(\\?\*{0,2}\\?\*{0,1}[A-Za-z_]\w*)\s*(\(.*\))?\s*:")
EXC_LIST = re.compile(r"^\s*([A-Za-z_][\w.]*(?:\s*,\s*[A-Za-z_][\w.]*)*)\s*:?")
IDENT = re.compile(r"^\\?\*{0,2}[A-Za-z_]\w*$")
OPENING = re.compile(r"^(\s*)([rRuUbBfF]{0,2})(\"\"\"|''')")


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def is_blank(line: str) -> bool:
    return not line.strip()


def norm_name(name: str) -> str:
    """``\\*\\*kwargs`` / ``**kwargs`` / ``kwargs`` all become ``kwargs``."""
    return name.replace("\\", "").lstrip("*").strip()


@dataclass
class Entry:
    names: List[str]  # normalized names; empty when the entry could not be read
    start: int
    end: int  # exclusive


@dataclass
class Section:
    kind: str  # params, returns, yields, raises, other
    title: str
    header: int
    start: int
    end: int  # exclusive; trailing blank lines are left outside
    entries: List[Entry] = field(default_factory=list)
    entry_indent: Optional[int] = None
    header_indent: int = 0


@dataclass
class Field:
    tag: str  # param, type, returns, rtype, raises, yields, other
    arg: str
    start: int
    end: int
    indent: int


class Docstring:
    def __init__(self, raw_lines: List[str], indent: int):
        self.raw = list(raw_lines)
        self.indent = indent
        m = OPENING.match(raw_lines[0])
        self.quote = m.group(3) if m else '"""'
        self.split = False
        lines = list(raw_lines)
        if len(lines) > 1:
            last = lines[-1]
            idx = last.rfind(self.quote)
            if idx > 0 and last[:idx].strip():
                lines = lines[:-1] + [last[:idx].rstrip(), " " * indent + last[idx:]]
                self.split = True
        self.lines = lines
        self._split_pair = lines[-2:]
        self.closing = len(lines) - 1
        self.sections: List[Section] = []
        self.fields: List[Field] = []
        self.style = self._detect()
        if self.style == "google":
            self._parse_google()
        elif self.style == "numpy":
            self._parse_numpy()
        elif self.style == "sphinx":
            self._parse_sphinx()

    # -- detection ---------------------------------------------------------------------------
    def _body(self):
        return range(1, self.closing)

    def _detect(self) -> Optional[str]:
        if len(self.lines) < 3:
            return None
        body = [self.lines[i] for i in self._body()]
        for i, line in enumerate(body[:-1]):
            if NUMPY_HEADER.match(line) and DASHES.match(body[i + 1]):
                return "numpy"
        for line in body:
            m = SPHINX_FIELD.match(line)
            if m and m.group(2).lower() in SPHINX_TAGS:
                return "sphinx"
        for line in body:
            if GOOGLE_HEADER.match(line):
                return "google"
        return None

    @property
    def is_short(self) -> bool:
        """True when nothing pydoclint would check is there (only a summary or prose)."""
        if self.style is None:
            return True
        if self.style == "sphinx":
            return not any(f.tag in ("param", "type", "returns", "rtype", "raises", "yields")
                           for f in self.fields)
        return not any(s.kind != "other" for s in self.sections)

    # -- Google ------------------------------------------------------------------------------
    def _parse_google(self) -> None:
        i, end = 1, self.closing
        while i < end:
            m = GOOGLE_HEADER.match(self.lines[i])
            if not m:
                i += 1
                continue
            hind = len(m.group(1))
            title = m.group(2)
            j = i + 1
            while j < end and (is_blank(self.lines[j]) or indent_of(self.lines[j]) > hind):
                j += 1
            k = j
            while k > i + 1 and is_blank(self.lines[k - 1]):
                k -= 1
            kind = GOOGLE_KINDS.get(title.lower(), "other")
            sec = Section(kind, title, i, i + 1, k, header_indent=hind)
            self._entries(sec, deeper_than=None)
            if kind == "params":
                for e in sec.entries:
                    m2 = GOOGLE_PARAM.match(self.lines[e.start])
                    e.names = [norm_name(m2.group(1))] if m2 else []
            elif kind == "raises":
                for e in sec.entries:
                    m2 = EXC_LIST.match(self.lines[e.start])
                    e.names = [n.strip() for n in m2.group(1).split(",")] if m2 else []
            self.sections.append(sec)
            i = j

    def _entries(self, sec: Section, deeper_than: Optional[int]) -> None:
        """Split a section body into entries: a line at the entry indent starts an entry."""
        eind = None
        for i in range(sec.start, sec.end):
            if not is_blank(self.lines[i]):
                eind = indent_of(self.lines[i])
                break
        if eind is None:
            return
        sec.entry_indent = eind
        cur = None
        for i in range(sec.start, sec.end):
            line = self.lines[i]
            if not is_blank(line) and indent_of(line) <= eind:
                if cur is not None:
                    cur.end = i
                cur = Entry([], i, sec.end)
                sec.entries.append(cur)
        if cur is not None:
            cur.end = sec.end

    # -- NumPy -------------------------------------------------------------------------------
    def _parse_numpy(self) -> None:
        heads = []
        for i in range(1, self.closing - 1):
            # any title underlined with dashes ends the previous section (Warning, Return, ...)
            m = NUMPY_ANY_HEADER.match(self.lines[i])
            if m and DASHES.match(self.lines[i + 1]) \
                    and indent_of(self.lines[i + 1]) == len(m.group(1)):
                heads.append((i, m))
        for n, (i, m) in enumerate(heads):
            nxt = heads[n + 1][0] if n + 1 < len(heads) else self.closing
            k = nxt
            while k > i + 2 and is_blank(self.lines[k - 1]):
                k -= 1
            title = m.group(2)
            sec = Section(NUMPY_KINDS.get(title.lower(), "other"), title, i, i + 2, k,
                          header_indent=len(m.group(1)))
            self._entries(sec, deeper_than=None)
            # "a, b, c,\n d : float" -- a name list wrapped over two lines is one entry
            merged: List[Entry] = []
            for e in sec.entries:
                if merged and self.lines[merged[-1].start].rstrip().endswith(",") \
                        and merged[-1].end == merged[-1].start + 1:
                    merged[-1].end = e.end
                    merged[-1].names = ["wrapped"]
                else:
                    merged.append(e)
            sec.entries = merged
            if sec.kind in ("params", "raises"):
                for e in sec.entries:
                    first = self.lines[e.start]
                    if e.names == ["wrapped"]:
                        first = first.rstrip() + " " + self.lines[e.start + 1].strip()
                    head = first.split(":", 1)[0] if sec.kind == "params" else first
                    names = [p.strip() for p in head.split(",")]
                    if sec.kind == "params":
                        e.names = [norm_name(p) for p in names] if all(IDENT.match(p) for p in names) else []
                    else:
                        e.names = names if all(re.match(r"^[A-Za-z_][\w.]*$", p) for p in names) else []
            self.sections.append(sec)

    # -- Sphinx ------------------------------------------------------------------------------
    def _parse_sphinx(self) -> None:
        end = self.closing
        starts = []
        for i in self._body():
            m = SPHINX_FIELD.match(self.lines[i])
            if m:
                starts.append((i, m))
        for i, m in starts:
            find = len(m.group(1))
            j = i + 1
            while j < end and (is_blank(self.lines[j]) or indent_of(self.lines[j]) > find):
                if not is_blank(self.lines[j]) and SPHINX_FIELD.match(self.lines[j]):
                    break
                j += 1
            k = j
            while k > i + 1 and is_blank(self.lines[k - 1]):
                k -= 1
            tag = SPHINX_TAGS.get(m.group(2).lower(), "other")
            arg = (m.group(3) or "").strip()
            if tag in ("param", "type"):
                arg = norm_name(arg.split()[-1]) if arg else ""
            self.fields.append(Field(tag, arg, i, k, find))

    # -- helpers -----------------------------------------------------------------------------
    def section(self, kind: str) -> Optional[Section]:
        for s in self.sections:
            if s.kind == kind:
                return s
        return None

    def render(self, new_lines: List[str]) -> List[str]:
        """Turn edited ``lines`` back into raw file lines (re-join a split closing line)."""
        if self.split and len(new_lines) >= 2 and new_lines[-2:] == self._split_pair:
            return new_lines[:-2] + [self.raw[-1]]
        return new_lines
