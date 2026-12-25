"""
toml_io.py — Zero-dependency TOML reader and writer for Delve.

Supports the subset of TOML used by this project:
  - Key/value pairs (strings, ints, floats, bools)
  - Array of tables  [[section]]
  - Inline tables    { key = val, ... }
  - Inline arrays    [ val, val, ... ]
  - Single, double and triple quoted strings
  - # comments

A mistake in a file is reported with its line number; see load().
"""

from __future__ import annotations
import re
from functools import partial
from pathlib import Path
from typing import Any, Callable


# ── Writer ────────────────────────────────────────────────────────────────────

def _encode_key(k: Any) -> str:
    """Quote a key that isn't a plain word, so any text can be used as a key."""
    k = str(k)
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _encode(k)


def _encode(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, str):
        esc = v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{esc}"'
    if isinstance(v, list):
        if not v:
            return "[]"
        if all(isinstance(i, dict) for i in v):
            rows = ", ".join(
                "{" + ", ".join(f"{_encode_key(k)} = {_encode(vv)}" for k, vv in i.items()) + "}"
                for i in v
            )
            return f"[{rows}]"
        return "[" + ", ".join(_encode(i) for i in v) + "]"
    if isinstance(v, dict):
        if not v:
            return "{}"
        pairs = ", ".join(f"{_encode_key(k)} = {_encode(vv)}" for k, vv in v.items())
        return "{" + pairs + "}"
    return f'"{v}"'


def dump(path: Path, data: dict) -> None:
    """Write a structured dict to a TOML file.

    Top-level lists of dicts are written as [[section]] array-of-tables so the
    output is human-readable (one field per line).  All other values — scalars,
    inline tables, mixed lists — are written as regular key = value pairs.

    Any leading comment block from the existing file is preserved so that
    human-authored file headers are not lost on save.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    # ── Preserve leading file comments ────────────────────────────────────────
    header_lines: list[str] = []
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            stripped = raw.strip()
            if stripped.startswith("#") or stripped == "":
                header_lines.append(raw)
            else:
                break
        # Drop trailing blank lines from the header; we'll add our own separator
        while header_lines and header_lines[-1].strip() == "":
            header_lines.pop()

    # ── Build output ──────────────────────────────────────────────────────────
    out: list[str] = []
    if header_lines:
        out.extend(header_lines)
        out.append("")   # blank separator between header and data

    # Categorise top-level keys by value type:
    #   scalar_keys  → written as  key = value  (strings, ints, lists of scalars, …)
    #   table_keys   → written as  [key] / key = val / …  (plain dict = sub-table)
    #   aot_keys     → written as  [[key]] / …            (list of dicts)
    scalar_keys: list[str] = []
    table_keys:  list[str] = []
    aot_keys:    list[str] = []
    for k, v in data.items():
        if isinstance(v, dict):
            table_keys.append(k)
        elif isinstance(v, list) and v and all(isinstance(i, dict) for i in v):
            aot_keys.append(k)
        else:
            scalar_keys.append(k)

    # Write scalars first
    for k in scalar_keys:
        out.append(f"{_encode_key(k)} = {_encode(data[k])}")

    if scalar_keys and (table_keys or aot_keys):
        out.append("")   # blank line before first section

    # Write [table] sections
    for k in table_keys:
        out.append(f"[{k}]")
        for fk, fv in data[k].items():
            out.append(f"{_encode_key(fk)} = {_encode(fv)}")
        out.append("")   # blank line after section

    # Write [[array-of-tables]] sections
    for k in aot_keys:
        for obj in data[k]:
            # Strip internal WCT metadata keys (prefixed with _)
            entries = {ek: ev for ek, ev in obj.items() if not ek.startswith("_")}
            out.append(f"[[{k}]]")
            for fk, fv in entries.items():
                out.append(f"{_encode_key(fk)} = {_encode(fv)}")
            out.append("")   # blank line between records

    # Remove any trailing blank lines then add a final newline
    while out and out[-1] == "":
        out.pop()
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


# ── Reader helpers ────────────────────────────────────────────────────────────

def _strip_comment(line: str) -> str:
    """Remove trailing # comment, respecting quoted strings."""
    in_str = False
    str_char = ""
    i = 0
    while i < len(line):
        c = line[i]
        if in_str:
            if c == "\\" and i + 1 < len(line):
                i += 2
                continue
            if c == str_char:
                in_str = False
        elif c in ('"', "'"):
            in_str = True
            str_char = c
        elif c == "#":
            return line[:i].rstrip()
        i += 1
    return line


def _split_top_level(s: str) -> list[str]:
    """Split by commas not inside brackets, braces, or quotes."""
    parts: list[str] = []
    depth = 0
    in_str = False
    str_char = ""
    current: list[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if in_str:
            current.append(c)
            if c == "\\" and i + 1 < len(s):
                current.append(s[i + 1])
                i += 2
                continue
            if c == str_char:
                in_str = False
        elif c in ('"', "'"):
            in_str = True
            str_char = c
            current.append(c)
        elif c in ("[", "{"):
            depth += 1
            current.append(c)
        elif c in ("]", "}"):
            depth -= 1
            current.append(c)
        elif c == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            i += 1
            continue
        else:
            current.append(c)
        i += 1
    if current:
        parts.append("".join(current).strip())
    return [p for p in parts if p]


_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def _unescape(s: str) -> str:
    """Decode \\n, \\t, \\" and \\\\ in one pass, so an escaped backslash followed by n stays
    a backslash and an n. Any other backslash is kept as written."""
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(0)), s)


def _split_pair(s: str) -> tuple[str, str]:
    """Split `key = value` into (key, raw value). The key may be quoted."""
    m = re.match(r'\s*"((?:[^"\\]|\\.)*)"\s*=', s)
    if m:
        return _unescape(m.group(1)), s[m.end():].strip()
    m = re.match(r"\s*'([^']*)'\s*=", s)
    if m:
        return m.group(1), s[m.end():].strip()
    m = re.match(r"\s*([A-Za-z0-9_-]+)\s*=", s)
    if m:
        return m.group(1), s[m.end():].strip()
    raise ValueError(f"can't make sense of: {_short(s)}")


def _parse_value(s: str, problem: Callable[[str], None]) -> Any:
    """The value written as s. Raises ValueError if it isn't one. Calls problem() for a
    mistake that still leaves a usable value."""
    s = s.strip()
    if s == "true":  return True
    if s == "false": return False
    if len(s) >= 2 and s[0] in "\"'" and s[-1] == s[0]:
        text = s[1:-1]
        if s[0] == "'":
            if "'" in text:
                problem(f"a ' inside the text {_short(s)}")
            return text
        if not re.fullmatch(r'(?:[^"\\]|\\.)*', text):
            problem(f'a " inside the text {_short(s)} (write \\" instead)')
        return _unescape(text)
    if s.startswith("[") and s.endswith("]"):
        return [_parse_value(item, problem) for item in _split_top_level(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        result: dict = {}
        for pair in _split_top_level(s[1:-1]):
            k, v = _split_pair(pair)
            _add_key(result, k, _parse_value(v, problem), problem)
        return result
    if re.fullmatch(r"[+-]?[0-9_]+", s):
        return int(s)
    if re.fullmatch(r"[+-]?[0-9_]*\.?[0-9_]+(?:[eE][+-]?[0-9]+)?", s):
        return float(s)
    if not s:
        raise ValueError("there is nothing after the '='")
    if s[0] in "\"'":
        problem(f"the text {_short(s)} doesn't end with a quote")
        return s
    raise ValueError(f"{_short(s)} is not a value (text needs quotes)")


def _add_key(table: dict, key: str, value: Any, problem: Callable[[str], None]) -> None:
    if key in table:
        problem(f"'{key}' is given twice in the same block; the first is ignored")
    table[key] = value


def _short(s: str) -> str:
    return s if len(s) <= 50 else s[:47] + "..."


def _open_brackets(s: str) -> int:
    """Count unclosed [ and { brackets in a string (respects strings)."""
    depth = 0
    in_str = False
    sc = ""
    i = 0
    while i < len(s):
        c = s[i]
        if in_str:
            if c == "\\":
                i += 2          # skip the escaped character too: \" does not end a string
                continue
            if c == sc:
                in_str = False
        elif c in ('"', "'"):
            in_str, sc = True, c
        elif c in ("[", "{"):
            depth += 1
        elif c in ("]", "}"):
            depth -= 1
        i += 1
    return depth


# ── Reader ────────────────────────────────────────────────────────────────────

_HEADER = re.compile(r"\[\[?\s*[A-Za-z_][^\[\]=,]*\]\]?")


def load(path: Path, problems: list[str] | None = None) -> dict:
    """Read a TOML file. Beyond standard TOML, an inline table may span several lines, and
    a triple-quoted text becomes a single line.

    A mistake raises ValueError with the line it is on. Given a `problems` list, it is
    added there instead, and everything else in the file is still returned."""
    def problem(line_no: int, text: str) -> None:
        if problems is None:
            raise ValueError(f"line {line_no}: {text}")
        problems.append(f"line {line_no}: {text}")

    result: dict[str, Any] = {}
    current = result
    for line_no, line in _logical_lines(Path(path).read_text(encoding="utf-8-sig"), problem):
        try:
            if m := re.fullmatch(r"\[\[([^\[\]]+)\]\]", line):
                current = _open_table(result, m.group(1), in_list=True)
            elif m := re.fullmatch(r"\[([^\[\]]+)\]", line):
                current = _open_table(result, m.group(1), in_list=False)
            else:
                key, value = _split_pair(line)
                note = partial(problem, line_no)
                _add_key(current, key, _parse_value(value, note), note)
        except ValueError as e:
            problem(line_no, str(e))
    return result


def _open_table(result: dict, name: str, in_list: bool) -> dict:
    """The table that the lines after [name] or [[name]] go into."""
    *parents, last = [part.strip() for part in name.split(".")]
    target = result
    for part in parents:
        # [[parent.child]] belongs to the most recent [[parent]]. This is what makes
        # [[item.commands]] and [[style.passives]] attach to the block above them.
        inside = target.get(part)
        if isinstance(inside, list) and inside and isinstance(inside[-1], dict):
            target = inside[-1]
        elif isinstance(inside, dict):
            target = inside
        else:
            target[part] = {}
            target = target[part]
    if in_list:
        if not isinstance(target.get(last), list):
            target[last] = []
        target[last].append({})
        return target[last][-1]
    if not isinstance(target.get(last), dict):
        target[last] = {}
    return target[last]


def _logical_lines(text: str, problem) -> list[tuple[int, str]]:
    """(line number, text) of each header or key, with comments removed and a value that
    spans several lines put on one."""
    lines: list[tuple[int, str]] = []
    pending, started = "", 0
    for line_no, raw in _joined_texts(text, problem):
        stripped = _strip_comment(raw.strip())
        if pending and _HEADER.fullmatch(stripped):
            # A new block can't start inside a value: a bracket above was left open.
            problem(started, "a bracket opened here is never closed")
            pending = ""
        if not pending:
            started = line_no
        pending = f"{pending} {stripped}".strip()
        if pending and _open_brackets(pending) <= 0:
            lines.append((started, pending))
            pending = ""
    if pending:
        problem(started, "a bracket opened here is never closed")
    return lines


# What can hold a quote or a # without it meaning anything there: texts and comments.
_TEXT = re.compile(r'''
    """(?P<text>.*?)"""  |  \'\'\'(?P<literal>.*?)\'\'\'  |  (?P<open>"""|\'\'\')
  | "(?:[^"\\\n]|\\[^\n])*"  |  '[^'\n]*'  |  \#[^\n]*''', re.DOTALL | re.VERBOSE)


def _joined_texts(text: str, problem) -> list[tuple[int, str]]:
    """The file's numbered lines, with each triple-quoted text collapsed into "..." on the
    line it starts on. Line breaks and indents inside it become single spaces."""
    lines: list[tuple[int, str]] = []
    line_no, start, current = 1, 1, ""

    def plain(part: str) -> None:
        nonlocal line_no, start, current
        first, *others = part.split("\n")
        current += first
        for piece in others:
            lines.append((start, current))
            line_no += 1
            start, current = line_no, piece

    end = 0
    for m in _TEXT.finditer(text):
        plain(text[end:m.start()])
        end = m.end()
        if m["open"]:
            problem(start, f"the {m['open']} opened here is never closed")
            return lines
        if m["text"] is None and m["literal"] is None:
            plain(m.group())
            continue
        if m["text"] is not None:
            # A bare quote inside is escaped, one that already is stays as it is.
            inner = re.sub(r'\\.|"', lambda q: '\\"' if q.group() == '"' else q.group(),
                           " ".join(m["text"].split()))
        else:
            inner = " ".join(m["literal"].split()).replace("\\", "\\\\").replace('"', '\\"')
        current += f'"{inner}"'
        line_no += m.group().count("\n")
    plain(text[end:])
    return lines + [(start, current)]
