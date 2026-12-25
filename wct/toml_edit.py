"""
toml_edit.py — Change part of a TOML file and leave the rest of its text alone.

engine.toml_io.dump() rebuilds a whole file from data, which drops comments and
puts every script on one line. The WCT uses this module instead: it finds the
text of the value that changed and replaces only that.

    doc = Document(text)
    doc.update(old_data, new_data)      # what the text means now, what it should mean
    text = doc.render()

`text` is parsed with the same rules as engine/toml_io.py. Callers must check the
result by loading it again (see _render() in wct_server.py) and must not write a
file whose data does not match what was asked for.
"""

from __future__ import annotations
import re
from typing import Any

WRAP = 96          # longest line written before an array is split over several lines


class TomlEditError(Exception):
    """The text could not be understood well enough to edit it safely."""


# ── Comparing ─────────────────────────────────────────────────────────────────

def same(a: Any, b: Any) -> bool:
    """Equal as TOML data. 12 and 12.0 match (a browser cannot tell them apart); 1 and true do not."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _blank(v: Any) -> bool:
    """An empty optional value: leaving it out means the same thing."""
    return v is False or v == "" and isinstance(v, str) or v in ([], {}) and isinstance(v, (list, dict))


def merged(old: dict, new: dict) -> dict:
    """`new`, plus blank keys of `old` that `new` leaves out, so saving does not strip `tags = []`."""
    out = {k: v for k, v in new.items() if v is not None}
    for k, v in old.items():
        if k not in new and _blank(v):
            out[k] = v
    return out


# ── Encoding ──────────────────────────────────────────────────────────────────

def _key(k: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", k):
        raise TomlEditError(f"'{k}' cannot be used as a key: use letters, digits, _ and -")
    return k


def encode(v: Any, indent: str = "", used: int = 0) -> str:
    """TOML text for a value, split over lines when it would be longer than WRAP."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(v, (list, tuple)):
        items = [i for i in v if i is not None]
        flat = "[" + ", ".join(_flat(i) for i in items) + "]"
        if not items or (len(indent) + used + len(flat) <= WRAP and not _nested(items)):
            return flat
        inner = indent + "  "
        rows = [f"{inner}{encode(i, inner)}," for i in items]
        return "[\n" + "\n".join(rows) + f"\n{indent}]"
    if isinstance(v, dict):
        pairs = [(k, x) for k, x in v.items() if x is not None]
        if not pairs:
            return "{}"
        flat = _flat(v)
        if len(indent) + used + len(flat) <= WRAP and not any(_nested(x) for _, x in pairs):
            return flat
        # Keep a table on one line as far as possible; only lists inside it are split.
        return "{ " + ", ".join(f"{_key(k)} = {encode(x, indent)}" for k, x in pairs) + " }"
    raise TomlEditError(f"cannot write a value of type {type(v).__name__}")


def _flat(v: Any) -> str:
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_flat(i) for i in v if i is not None) + "]"
    if isinstance(v, dict):
        pairs = [f"{_key(k)} = {_flat(x)}" for k, x in v.items() if x is not None]
        return "{ " + ", ".join(pairs) + " }" if pairs else "{}"
    return encode(v)


def _nested(v: Any) -> bool:
    """A list of tables, e.g. script ops: always one per line."""
    return isinstance(v, (list, tuple)) and any(isinstance(i, dict) for i in v)


def encode_entry(k: str, v: Any) -> str:
    k = _key(k)
    return f"{k} = {encode(v, '', len(k) + 3)}\n"


def encode_block(header: str, record: dict) -> str:
    return header + "\n" + "".join(encode_entry(k, v) for k, v in record.items() if v is not None)


# ── Scanning ──────────────────────────────────────────────────────────────────

_TRIPLE = ('"""', "'''")     # quotes for texts that may span lines


def _skip_string(s: str, i: int) -> int:
    """Index just past the string that starts at s[i]."""
    if s[i:i + 3] in _TRIPLE:
        end = s.find(s[i:i + 3], i + 3)
        if end == -1:
            raise TomlEditError("text block is never closed")
        return end + 3
    q = s[i]
    i += 1
    while i < len(s):
        if s[i] == "\\":
            i += 2
        elif s[i] == q:
            return i + 1
        elif s[i] == "\n":
            break
        else:
            i += 1
    raise TomlEditError("text is missing its closing quotation mark")


def _skip_comment(s: str, i: int) -> int:
    end = s.find("\n", i)
    return len(s) if end == -1 else end


def _skip_value(s: str, i: int) -> int:
    """Index just past the value at s[i], not counting spaces or a comment after it."""
    depth, last = 0, i
    while i < len(s):
        c = s[i]
        if c in "\"'":
            try:
                i = last = _skip_string(s, i)
            except TomlEditError:
                # e.g. 'What's this?' -- the reader takes the rest of the line as it stands.
                if depth or s[i:i + 3] in _TRIPLE:
                    raise
                return i + len(s[i:_skip_comment(s, i)].rstrip())
            continue
        if c == "#":
            if depth == 0:
                return last
            i = _skip_comment(s, i)
            continue
        if c == "\n" and depth == 0:
            return last
        if c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
        if not c.isspace():
            last = i
    if depth > 0:
        raise TomlEditError("a [ or { is never closed")
    return last


def _split_items(s: str) -> list[tuple[int, int, int]]:
    """Split the inside of an array or inline table.

    Returns (start, end, after) per item: s[start:end] is the item itself, and
    `after` is where the next item's leading text begins (past the comma).
    """
    out, i, n = [], 0, len(s)
    while True:
        while i < n and (s[i].isspace() or s[i] == "#" or s[i] == ","):
            i = _skip_comment(s, i) if s[i] == "#" else i + 1
        if i >= n:
            return out
        start = last = i
        depth = 0
        while i < n:
            c = s[i]
            if c in "\"'":
                i = last = _skip_string(s, i)
                continue
            if c == "#":
                i = _skip_comment(s, i)
                continue
            if c == "," and depth == 0:
                break
            if c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            i += 1
            if not c.isspace():
                last = i
        after = i + 1 if i < n else last
        # A comment on the same line as the comma belongs to the item before it.
        rest = re.match(r"[ \t]*#[^\n]*", s[after:]) if i < n else None
        out.append((start, last, after + rest.end() if rest else after))
        i = after


# ── Changing one value ────────────────────────────────────────────────────────

def _align(old: list, new: list) -> list[tuple[int | None, int | None]]:
    """Pair up two lists: equal elements first, then leftovers between them in order."""
    n, m = len(old), len(new)
    lcs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            lcs[i][j] = lcs[i + 1][j + 1] + 1 if same(old[i], new[j]) else max(lcs[i + 1][j], lcs[i][j + 1])
    pairs: list[tuple[int | None, int | None]] = []
    a: list[int] = []
    b: list[int] = []

    def flush() -> None:
        if len(a) == len(b):
            pairs.extend(zip(a, b))
        else:
            left = list(a)
            for j in b:
                hit = next((i for i in left if _alike(old[i], new[j])), None)
                if hit is None:
                    pairs.append((None, j))
                else:
                    while left[0] != hit:
                        pairs.append((left.pop(0), None))
                    left.pop(0)
                    pairs.append((hit, j))
            pairs.extend((i, None) for i in left)
        a.clear()
        b.clear()

    i = j = 0
    while i < n or j < m:
        if i < n and j < m and same(old[i], new[j]):
            flush()
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif j >= m or (i < n and lcs[i + 1][j] >= lcs[i][j + 1]):
            a.append(i)
            i += 1
        else:
            b.append(j)
            j += 1
    flush()
    return pairs


def _alike(x: Any, y: Any) -> bool:
    """Probably the same thing, edited."""
    if isinstance(x, dict) and isinstance(y, dict):
        for k in ("id", "op", "text"):
            if k in x or k in y:
                return same(x.get(k), y.get(k))
        return x.keys() == y.keys()
    return False


def _line_indent(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    return re.match(r"[ \t]*", text[start:pos]).group()


def patch_value(text: str, old: Any, new: Any, indent: str = "", used: int = 0) -> str:
    """Rewrite the text of `old` so it means `new`, reusing every part that did not change."""
    if same(old, new):
        return text
    if isinstance(old, list) and isinstance(new, list) and old and new and text.startswith("["):
        return _patch_list(text, old, new, indent, used)
    if isinstance(old, dict) and isinstance(new, dict) and old and new and text.startswith("{"):
        return _patch_table(text, old, new, indent)
    return encode(new, indent, used)


def _patch_list(text: str, old: list, new: list, indent: str, used: int) -> str:
    body = text[1:-1]
    items = _split_items(body)
    if len(items) != len(old):
        raise TomlEditError("array does not match its data")
    if "\n" not in text and "#" not in text:
        # A one-line array: write it again unless the change fits on the line.
        if _nested(new) and len(new) == len(old):
            out, pos = "", 0
            for (s, e, _), o, v in zip(items, old, new):
                out += body[pos:s] + patch_value(body[s:e], o, v, indent)
                pos = e
            out = "[" + out + body[pos:] + "]"
            if "\n" not in out and len(indent) + used + len(out) <= max(WRAP, len(text) + 20):
                return out
        return encode(new, indent, used)

    lead = [body[(items[i - 1][2] if i else 0):items[i][0]] for i in range(len(items))]
    tail = [body[e:after] for _, e, after in items]        # comma and same-line comment
    close = body[items[-1][2]:]
    first = _line_indent(text, 1 + items[0][0])
    inner = first if "\n" in lead[0] else indent + "  "

    out = ""
    for i, j in _align(old, new):
        last = j == len(new) - 1
        if i is None:
            out += f"\n{inner}{encode(new[j], inner)},"
            if last and "\n" not in close:
                close = "\n" + indent + close.lstrip()
            continue
        if j is None:
            kept = "\n".join(l for l in lead[i].split("\n") if l.strip().startswith("#"))
            if kept and _is_banner(kept):
                out += "\n" + kept
            continue
        s, e, _ = items[i]
        out += lead[i] + patch_value(body[s:e], old[i], new[j], _line_indent(text, 1 + s))
        t = tail[i]
        out += t if last or t.lstrip().startswith(",") else "," + t
    if not out.startswith(("\n", " ", "\t")) and "\n" in out:
        out = "\n" + inner + out
    return "[" + out + close + "]"


def _patch_table(text: str, old: dict, new: dict, indent: str) -> str:
    body = text[1:-1]
    parts = []                                             # [key, text before value, value, text after]
    pos = 0
    for s, e, _ in _split_items(body):
        k = body[s:e].partition("=")[0]
        v = s + len(k) + 1
        v += len(body[v:e]) - len(body[v:e].lstrip())
        parts.append([k.strip(), body[pos:s], body[s:v], body[v:e]])
        pos = e
        while pos < len(body) and body[pos] in " \t":
            pos += 1
        if pos < len(body) and body[pos] == ",":
            pos += 1
        else:
            pos = e
    close = body[pos:]
    if [p[0] for p in parts] != list(dict.fromkeys(p[0] for p in parts)):
        raise TomlEditError("a table repeats a key")

    out = []
    for k, lead, name, val in parts:
        if k in new and new[k] is not None:
            out.append([k, lead, name, patch_value(val, old.get(k), new[k], indent)])
    order = [k for k, v in new.items() if v is not None]
    have = {p[0] for p in out}
    for n, k in enumerate(order):
        if k in have:
            continue
        before = next((x for x in reversed(order[:n]) if x in have), None)
        at = next((i for i, p in enumerate(out) if p[0] == before), -1) + 1
        gap = re.match(r"\s*", parts[0][1]).group() if parts else " "
        out.insert(at, [k, gap if "\n" in gap else " ", f"{_key(k)} = ", encode(new[k], indent)])
        have.add(k)
    if out and not out[0][1].strip() and "\n" not in out[0][1]:
        out[0][1] = parts[0][1] if parts else " "
    if "#" in "".join(p[1] for p in out):
        raise TomlEditError("a comment sits inside a { } table")
    return "{" + ",".join("".join(p[1:]) for p in out) + (close or " ") + "}"


# ── The file ──────────────────────────────────────────────────────────────────

def _is_banner(comment: str) -> bool:
    """A section divider such as `# --- Weapons ---`, which should outlive the record under it."""
    return bool(re.search(r"#\s*[^\w\s]{3,}", comment))


class _Entry:
    def __init__(self, lead: str, name: str, key: str, value: str, tail: str):
        self.lead, self.name, self.key, self.value, self.tail = lead, name, key, value, tail

    def text(self) -> str:
        return self.lead + self.name + self.value + self.tail


class _Block:
    """A header line, the keys under it, and any [[parent.child]] blocks that belong to it."""

    def __init__(self, lead: str, header: str, path: list[str], is_list: bool):
        self.lead, self.header, self.path, self.is_list = lead, header, path, is_list
        self.entries: list[_Entry] = []
        self.after = ""                     # comments below the last key that belong to this block
        self.children: list[_Block] = []    # in file order
        self.raw: str | None = None         # a block added by an edit

    def text(self) -> str:
        if self.raw is not None:
            return self.lead + self.raw + "".join(c.text() for c in self.children)
        return (self.lead + self.header + "".join(e.text() for e in self.entries)
                + self.after + "".join(c.text() for c in self.children))


_HEADER = re.compile(r"[ \t]*(\[\[?)([^\]\n]+)(\]\]?)[ \t]*(?:#[^\n]*)?(?:\n|\Z)")


class Document:
    def __init__(self, text: str):
        self.root = _Block("", "", [], False)
        self.end = ""
        if text and not text.endswith("\n"):
            text += "\n"
        self._parse(text)
        if self.render() != text:
            raise TomlEditError("the file could not be read back exactly")

    def _parse(self, s: str) -> None:
        block = self.root
        i = 0
        while True:
            start = i
            while i < len(s):
                line_end = s.find("\n", i) + 1 or len(s)
                line = s[i:line_end].strip()
                if line and not line.startswith("#"):
                    break
                i = line_end
            trivia = s[start:i]
            if i >= len(s):
                self.end = trivia
                return
            m = _HEADER.match(s, i)
            if m and len(m[1]) == len(m[3]):
                # Comments right under the last key stay with it; the rest introduce this block.
                own = re.match(r"(?:[ \t]*#[^\n]*\n)*", trivia).group() if (block.entries or block.header) else ""
                if own == trivia:
                    own = ""
                block.after += own
                path = [p.strip() for p in m[2].split(".")]
                block = _Block(trivia[len(own):], m.group(), path, m[1] == "[[")
                self._parent(path).children.append(block)
                i = m.end()
                continue
            eq = s.find("=", i, s.find("\n", i) + 1 or len(s))
            if eq == -1:
                raise TomlEditError(f"line {s.count(chr(10), 0, i) + 1} is not a key = value line")
            v = eq + 1
            while v < len(s) and s[v] in " \t":
                v += 1
            end = _skip_value(s, v)
            stop = s.find("\n", end) + 1 or len(s)
            block.entries.append(_Entry(trivia, s[i:v], s[i:eq].strip(), s[v:end], s[end:stop]))
            i = stop

    def _parent(self, path: list[str]) -> _Block:
        """The block a dotted header belongs to: the latest one with the longest matching path."""
        node = self.root
        for depth in range(1, len(path)):
            hit = next((c for c in reversed(node.children) if c.path == path[:depth]), None)
            if hit is None:
                break
            node = hit
        return node

    def render(self) -> str:
        return self.root.text() + self.end

    # ── Edits ─────────────────────────────────────────────────────────────────

    def update(self, old: dict, new: dict) -> None:
        """Make the whole file mean `new`, given that it now means `old`."""
        self._update_block(self.root, old, new)

    def add_text(self, block_text: str) -> None:
        """Append a record copied from another file by record_text()."""
        b = _Block(self._new_lead(), "", ["_"], True)
        b.raw = block_text
        self.root.children.append(b)

    def record_text(self, key: str, index: int) -> str:
        """The text of one [[key]] record, with the comments directly above it."""
        block = [c for c in self.root.children if c.path == [key]][index]
        own = re.search(r"(?:[ \t]*#[^\n]*\n)*\Z", block.lead).group()
        if _is_banner(own):
            own = ""
        return own + block.text()[len(block.lead):].rstrip("\n") + "\n"

    def _new_lead(self) -> str:
        """What goes above a block added at the end of the file."""
        if self.root.children or self.root.entries:
            return "\n"
        lead, self.end = self.end, ""           # only an opening comment so far: keep it on top
        return lead.rstrip("\n") + "\n\n" if lead.strip() else ""

    def _remove(self, parent: _Block, block: _Block) -> None:
        i = parent.children.index(block)
        own = re.search(r"(?:[ \t]*#[^\n]*\n)*\Z", block.lead).group()
        keep = block.lead if _is_banner(own) else block.lead[:len(block.lead) - len(own)]
        parent.children.pop(i)
        if not keep.strip():
            return
        if i < len(parent.children):
            nxt = parent.children[i]
            nxt.lead = keep.rstrip("\n") + "\n" + (nxt.lead if nxt.lead.startswith("\n") else "\n" + nxt.lead)
        elif parent is self.root:
            self.end = keep + self.end
        else:
            parent.after += keep

    def _add_block(self, key: str, header: str, record: dict) -> None:
        b = _Block(self._new_lead(), "", [key], True)
        b.raw = encode_block(header, record)
        self.root.children.append(b)

    def _update_block(self, block: _Block, old: dict, new: dict) -> None:
        if block.raw is not None:
            raise TomlEditError("cannot edit a block twice")
        listed = {e.key for e in block.entries}
        for e in list(block.entries):
            if e.key not in new or new[e.key] is None:
                i = block.entries.index(e)
                block.entries.pop(i)
                if "#" in e.lead:
                    if i < len(block.entries):
                        block.entries[i].lead = e.lead + block.entries[i].lead
                    else:
                        block.after = e.lead + block.after
            elif not same(old.get(e.key), new[e.key]):
                e.value = patch_value(e.value, old.get(e.key), new[e.key], "", len(e.name))

        depth = len(block.path)
        for key in dict.fromkeys(c.path[depth] for c in block.children):
            kids = [c for c in block.children if c.path[depth] == key]
            if same(old.get(key), new.get(key)):
                continue
            if any(len(c.path) != depth + 1 for c in kids):
                raise TomlEditError(f"[{'.'.join(kids[0].path)}] has no parent block")
            if not kids[0].is_list:
                if len(kids) > 1:
                    raise TomlEditError(f"[{key}] appears more than once")
                if new.get(key) is None:
                    self._remove(block, kids[0])
                elif not isinstance(new[key], dict):
                    raise TomlEditError(f"[{key}] must hold a table")
                else:
                    self._update_block(kids[0], old[key], new[key])
                continue
            was, now = old.get(key) or [], new.get(key) or []
            if not isinstance(now, list):
                raise TomlEditError(f"[[{key}]] must hold a list")
            if len(was) != len(kids):
                raise TomlEditError(f"[[{key}]] does not match its data")
            pairs = _align(was, now)
            if not all(isinstance(r, dict) for r in now):
                raise TomlEditError(f"[[{key}]] must hold tables")
            # Blocks that stay keep their place; a new one goes after the one before it.
            at = block.children.index(kids[0])
            for i, j in pairs:
                if i is None:
                    b = _Block("\n", "", kids[0].path, True)
                    b.raw = encode_block(f"[[{'.'.join(kids[0].path)}]]", now[j])
                    block.children.insert(at, b)
                    at += 1
                elif j is None:
                    at = block.children.index(kids[i])
                    self._remove(block, kids[i])
                else:
                    if not same(was[i], now[j]):
                        self._update_block(kids[i], was[i], now[j])
                    at = block.children.index(kids[i]) + 1
        # `[[key]]` blocks that are all gone need `key = []` written if the key is to stay.
        listed |= {k for k in old if new.get(k) != [] or old[k] == []}

        order = [k for k, v in new.items() if v is not None]
        for n, k in enumerate(order):
            if k in listed:
                continue
            v = new[k]
            if block is self.root and isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                for r in v:
                    self._add_block(k, f"[[{_key(k)}]]", r)
                continue
            if block is self.root and isinstance(v, dict) and v:
                self._add_block(k, f"[{_key(k)}]", v)
                continue
            name = _key(k).ljust(_column(block)) + " = "
            e = _Entry("", name, k, encode(v, "", len(name)), "\n")
            keys = [x.key for x in block.entries]
            before = next((x for x in reversed(order[:n]) if x in keys), None)
            at = keys.index(before) + 1 if before else len(keys)
            block.entries.insert(at, e)
            if block is self.root and len(block.entries) == 1:
                # First top-level key: above the first header, below the file's opening comment.
                if block.children:
                    e.lead, block.children[0].lead = block.children[0].lead, "\n"
                else:
                    e.lead, self.end = self.end, ""


def _column(block: _Block) -> int:
    """Where this block lines up its = signs, or 0 if it does not."""
    cols = {len(e.name.partition("=")[0]) for e in block.entries}
    return cols.pop() - 1 if len(cols) == 1 and len(block.entries) > 1 else 0


def whole_file(data: dict, header: str = "") -> str:
    """Write a file from data alone. Used for new files, and when an old one cannot be edited in place."""
    doc = Document(header)
    doc.update({}, data)
    return doc.render()
