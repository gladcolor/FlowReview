"""What a changed function does and what steers it, for the page that tells of a change.

- the parameters: defaults, values of the module it reads, numbers and settings written in its
  steps, each before and after the change, and whether it has a part in what is given back;
- the words: what each step does, where the source says it (a comment, the docstring of the
  function it calls), or where an assistant said it.

An assistant's sentence is an inference. It is kept with the code of the step it was written for,
is not shown for other code, and is held against that code by rule: a name or a number it speaks
of has to be there.
"""

from __future__ import annotations

import ast
from collections import Counter
import io
import os
import re
import tokenize
from decimal import Decimal, DecimalException, InvalidOperation

from . import consts
from . import steps as code
from .analyzer import _clean_comment
from .model import FlowReviewError, now_iso, sha
from .scan import _first_sentence
from .veil import HIDDEN, keeps, secret, veil

FILE, SCHEMA = "explained.json", "flowreview.explained/1"
MAX_TEXT = 240
MOST = 60                                      # parameters told of one function
_LONG = 70
# settings of how something is shown or written down, not of what is worked out
_ASIDE = frozenset("""encoding newline errors end sep flush file ensure_ascii indent sort_keys exist_ok parents verbose label labels color
    colour title fontsize dpi figsize linewidth lw ls linestyle marker markersize cmap fmt desc total leave name description help type dest
    metavar action required choices nargs capture_output text shell cwd env stdout stderr stdin loc ha va zorder frameon transform bbox_inches""".split())
_TOLD = frozenset({"print", "getLogger", "info", "debug", "warning", "error", "exception", "critical", "log", "add_argument", "join", "format",
                   "startswith", "endswith", "replace", "split", "strip", "isinstance", "getattr", "hasattr", "open", "input", "range", "round", "exit"})


def _literal(node):
    """Whether a value is written out: a number, a word, or a short list of them."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return _literal(node.operand)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return bool(node.elts) and len(node.elts) <= 12 and all(_literal(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return bool(node.keys) and len(node.keys) <= 12 and all(k is not None and _literal(k) and _literal(v) for k, v in zip(node.keys, node.values))
    return isinstance(node, ast.Constant) and node.value is not None and node.value is not Ellipsis


def _number(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node = node.operand
    return isinstance(node, ast.Constant) and isinstance(node.value, (int, float, complex)) and not isinstance(node.value, bool)


def _value(node):
    return node.operand.value if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant) else getattr(node, "value", None)


def _text(node, against=None):
    text = code._said(node)
    if len(text) <= _LONG:
        return text
    if against is not None:                    # long, and shown beside another one: from where they differ
        start = max(0, len(os.path.commonprefix([text, code._said(against)])) - 12)
        text = ("…" if start else "") + text[start:]
    return text if len(text) <= _LONG else text[:_LONG - 1] + "…"


def _written_out(node):
    """Whether the value itself stands there, not where it is fetched from (``os.environ["API_KEY"]``)."""
    kinds = list(ast.walk(node))
    return any(isinstance(n, ast.Constant) for n in kinds) and not any(isinstance(n, (ast.Name, ast.Call, ast.Attribute)) for n in kinds)


def _settings(step):
    """``[(kind, name, node, of, told)]`` in reading order; ``told`` is False where the value is a
    first one, a count, or about the wording of a message: worth telling only when it changed."""
    out, taken = [], set()
    if step.tag in ("def", "class"):
        return out

    def put(kind, name, node, of=None, told=True):
        if id(node) in taken:
            return
        taken.update(id(n) for n in ast.walk(node)) if _literal(node) else taken.add(id(node))
        out.append((kind, name, node, of, told))
    node = step.node
    if step.tag == "step" and isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if len(targets) == 1 and isinstance(targets[0], (ast.Name, ast.Attribute, ast.Subscript)):
            first = isinstance(node.value, ast.Constant) and (node.value.value in (0, "", 1) or isinstance(node.value.value, bool))
            put("set", _text(targets[0]), node.value, told=not first)
    for part in step.parts:
        for n in ast.walk(part):
            if isinstance(n, ast.JoinedStr):       # the words of a message
                taken.update(id(x) for x in ast.walk(n))
        for n in ast.walk(part):
            if isinstance(n, ast.Call):
                name = (consts.dotted(n.func) or getattr(n.func, "attr", "") or "").split(".")[-1]
                for k in n.keywords:
                    if k.arg:
                        put("setting", k.arg, k.value, name, k.arg not in _ASIDE and name not in _TOLD)
                for i, arg in enumerate(n.args):
                    if _number(arg):
                        put("argument", str(i + 1), arg, name, name not in _TOLD and _value(arg) not in (0, 1))
            elif isinstance(n, ast.Compare) and len(n.ops) == 1:
                left, right = n.left, n.comparators[0]
                sign = code._said(ast.Compare(left=ast.Name("a", ast.Load()), ops=n.ops, comparators=[ast.Name("b", ast.Load())]))[1:-1].strip()
                if _number(right) or not _number(left):
                    put("limit", "%s %s" % (_text(left), sign), right, told=_number(right) and _value(right) not in (0, 1))
                else:
                    put("limit", "%s %s" % (sign, _text(right)), left, told=_value(left) not in (0, 1))
            elif isinstance(n, ast.BinOp) and not isinstance(n.op, ast.Mod):
                sign = code._said(ast.BinOp(left=ast.Name("a", ast.Load()), op=n.op, right=ast.Name("b", ast.Load())))[1:-1].strip()
                for one, other, right in ((n.right, n.left, True), (n.left, n.right, False)):
                    if _number(one) and not _number(other):
                        put("factor", ("%s %s" % (_text(other), sign)) if right else ("%s %s" % (sign, _text(other))), one,
                            told=_value(one) not in (0, 1, 2, 10, 100, 1000))
    if isinstance(node, ast.Return) and node.value is not None:
        put("gives", "", node.value, told=_number(node.value))
    return out


def _constant(unit, name):
    """The node a module gives a name, looked up where the name comes from, and the place."""
    mod = unit.mod
    if name not in mod.constants:
        res = mod.project.resolve_in_module(mod, name)
        if res.kind != "constant" or res.module is None:
            return None, None
        mod, name = res.module, res.name
    info = mod.constants.get(name)
    return (info.node, mod) if info is not None else (None, None)


def _defaults(unit):
    out = {}
    if unit is not None and unit.kind == "function":
        a = unit.node.args
        plain = a.posonlyargs + a.args
        out.update({x.arg: d for x, d in zip(plain[len(plain) - len(a.defaults):], a.defaults)})
        out.update({x.arg: d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
    return out


def _worth(node, unit, mod=None, shadow=()):
    """The value of an expression that is not written out and still is known: ``LIMIT * 2``."""
    if node is None or _literal(node) or unit is None:
        return None
    mod = mod or unit.mod
    if any(isinstance(n, ast.Call) or isinstance(n, ast.Name) and (n.id in shadow or secret(n.id))
           for n in ast.walk(node)):
        return None
    ok, value = consts.fold(node, lambda name: mod.project.const_lookup(mod, name))
    text = repr(value) if ok else ""
    return text if ok and len(text) <= _LONG else None


def parameters(change):
    """``[{kind, name, of?, before, after, change, row?, input?, reaches}]`` of one function, the
    changed ones first. ``change`` is a ``dataflow.Change``."""
    a, b, out = change.a, change.b, []
    flow = change.new if change.new is not None else change.old
    if flow is None or not change.whole:
        return out
    steps, sources = flow.part()

    def put(kind, name, old, new, side, reaches, **more):
        """``old`` and ``new`` are nodes or None."""
        before, after = (_text(n, m) if n is not None else None for n, m in ((old, new), (new, old)))
        hidden = [n is not None and _written_out(n) and any(keeps(called, code._said(n)) for called in (
            name, more.get("of") if kind == "argument" else None, getattr(u.mod.imports.get(name), "name", None) if kind == "constant" else None))
            for n, u in ((old, a), (new, b))]
        before, after = HIDDEN if hidden[0] else veil(before), HIDDEN if hidden[1] else veil(after)
        if old is not None and new is not None:
            changed = "changed" if code.form(old) != code.form(new) else None
        else:
            changed = "added" if old is None else "removed"
        if a is None or b is None:
            changed = None                     # the function itself is new, or gone
        item = {"kind": kind, "name": name, "before": before, "after": after, "change": changed, "reaches": bool(reaches)}
        for key, node, unit in (("beforeIs", old, a), ("afterIs", new, b)):
            side_flow = change.old if key == "beforeIs" else change.new
            shadow = side_flow.locals | set(side_flow.inputs) if side_flow and kind not in ("default", "constant") else ()
            origin = _constant(unit, name)[1] if unit and kind == "constant" else None
            # A default is evaluated at definition time. A later binding is
            # not evidence for what the name meant at that point.
            if node and kind == "default" and any(isinstance(n, ast.Name) and
                    (n.id not in unit.mod.constants or unit.mod.constants[n.id].node.lineno >= unit.line)
                    for n in ast.walk(node)):
                continue
            worth = _worth(node, unit, origin, shadow) if not any(hidden) else None
            if worth is not None:
                item[key] = worth
        item.update({k: v for k, v in more.items() if v is not None})
        out.append(item)
        return item
    had, has = _defaults(a), _defaults(b)
    for name in list(has) + [n for n in had if n not in has]:
        old, new = had.get(name), has.get(name)
        if all(n is None or isinstance(n, ast.Constant) and n.value is None for n in (old, new)):
            continue
        put("default", name, old, new, None, ("in", name) in sources, input="in:" + name, line=(b or a).line)
    def constants(one):
        return {s[1] for uses in one.uses.values() for values in uses.values() for s in values
                if isinstance(s, tuple) and s[0] == "mod"} if one else set()

    had, has = constants(change.old), constants(change.new)
    for name in sorted(had | has):
        old, new = (_constant(u, name) if u and name in used else (None, None) for u, used in ((a, had), (b, has)))
        if not any(n is not None and (_literal(n) or _worth(n, u, mod) is not None) for (n, mod), u in ((old, a), (new, b))):
            continue                           # an object, a function: not a value that is set
        place = new if new[0] is not None else old
        put("constant", name, old[0], new[0], None, ("mod", name) in sources, input="mod:" + name,
            file=place[1].relpath, line=place[0].lineno)
    for n, row in enumerate(change.rows):
        sides = [_settings(row[k]) if row[k] is not None else [] for k in ("old", "new")]
        i = flow.at.get(id((row["new"] or row["old"]).node)) if (row["new"] is not None) == (flow is change.new) else None
        # The same option can be given to several calls of a step: first those that are as they were, then the
        # others in order, and only where as many are left on both sides. Else a new one would look like a changed one.
        rest, partner = list(sides[0]), {}
        for n_, (kind, name, node, of, told) in enumerate(sides[1]):
            same = next((o for o in rest if o[:2] == (kind, name) and o[3] == of and code.form(o[2]) == code.form(node)), None)
            if same is not None:
                partner[n_] = same
                rest.remove(same)
        left = Counter((o[0], o[1], o[3]) for o in rest)
        left.subtract((k, name, of) for n_, (k, name, _, of, _) in enumerate(sides[1]) if n_ not in partner)
        for n_, (kind, name, node, of, told) in enumerate(sides[1]):
            same = partner.get(n_)
            if same is None and not left[kind, name, of]:
                same = next((o for o in rest if o[:2] == (kind, name) and o[3] == of), None)
                if same is not None:
                    rest.remove(same)
            old = same[2] if same is not None else None
            differs = same is not None and code.form(old) != code.form(node)
            if differs and (_literal(old) or _literal(node)) or _literal(node) and told and not (kind == "set" and isinstance(node, ast.Constant) and _changes(flow, name)):
                item = put(kind, name, old, node, None, i in steps, of=of, row=n, line=row["new"].line)
                if same is None and row["old"] is not None and a is not None:
                    item["change"] = "added"
        for kind, name, node, of, told in rest:
            if told and _literal(node) and a is not None:
                item = put(kind, name, node, None, None, False, of=of, row=n, line=None)
                item["change"] = "removed" if b is not None else None
    order = {"default": 0, "constant": 1, "set": 2, "limit": 3, "setting": 4, "argument": 5, "factor": 6, "gives": 7}
    out.sort(key=lambda p: (p["change"] is None, not p["reaches"], order[p["kind"]]))
    return out[:MOST]


def _changes(flow, name):
    """A variable that is set or changed again is not a setting: ``count = 0``."""
    return sum(name in names for names in flow.sets.values()) + sum(name in names for names in flow.changes.values()) > 1


# -- words -----------------------------------------------------------------------------------

def _beside(mod, step, inner):
    """What the source says of a step: the comment over it or behind it."""
    above = [_clean_comment(text) for text in mod.leading_comments(step.line)]
    if above and not _is_code(above):
        return " ".join(t for t in above if t)
    for line in range(step.line, step.end_line + 1):
        comment = mod.comments.get(line)
        if comment and not comment[1] and line not in inner:
            text = _clean_comment(comment[0])
            return "" if _is_code([text]) else text
    return ""


def _is_code(lines):
    """A step that was taken out by writing `#` before it says nothing about the next one."""
    def one(text):
        try:
            tree = ast.parse(text.rstrip(":") + (": pass" if text.endswith(":") else ""))
        except (SyntaxError, ValueError):
            return bool(re.match(r"[\w.]+(\[.*\])? = |[\w.]+\(.*[,(]$|.*\\$", text))
        return any(not (isinstance(s, ast.Expr) and isinstance(s.value, (ast.Name, ast.Constant, ast.Tuple))) for s in tree.body)
    return any(one(t) for t in lines if t)


def _called(unit, step):
    """The docstring of the project's own function that is the point of a step."""
    node = step.node
    value = getattr(node, "value", None) if step.tag == "step" else None
    if isinstance(value, ast.Await):
        value = value.value
    if not isinstance(value, ast.Call):
        return "", ""
    name = consts.dotted(value.func)
    if not name:
        return "", ""
    if name.startswith("self.") and unit.cls and name.count(".") == 1:
        info = unit.mod.functions.get("%s.%s" % (unit.cls, name[5:]))
    else:
        res = unit.mod.project.resolve_dotted(unit.mod, name)
        info = res.info if res.kind in ("function", "class") else None
    said = ast.get_docstring(info.node) if info is not None else None
    return (_first_sentence(said, 160), name) if said else ("", name)


def fingerprint(unit, step):
    """A step for a sentence to hold on to: the function's name and the step's code."""
    return sha("%s|%s" % (unit.simple, step.code), 16)


def load(store):
    data = store.read_json(store.path(FILE)) if store is not None else None
    return data if isinstance(data, dict) and isinstance(data.get("said"), dict) else {"schema": SCHEMA, "said": {}}


def words(change, kept):
    """``(about, {row: {"text", "by"}})``: what the function does, and what its steps do."""
    said, out = kept.get("said") or {}, {}
    unit = change.b or change.a
    doc = ast.get_docstring(unit.node) if unit.kind == "function" else ast.get_docstring(unit.mod.tree)
    about = {"text": _first_sentence(doc), "by": "docstring"} if doc else None
    mine = said.get(sha("%s|%s" % (unit.simple, [s.code for s in unit.steps]), 16))
    if mine and about is None:
        about = {"text": mine["text"], "by": "ai", "author": mine["author"]}
    lines = {s.line for s in unit.steps}
    for n, row in enumerate(change.rows):
        step = row["new"] or row["old"]
        side = change.b if row["new"] is not None else change.a
        text = _beside(side.mod, step, lines - {step.line})
        if text:
            out[n] = {"text": _first_sentence(text, 160), "by": "comment"}
            continue
        text, name = _called(side, step)
        if text:
            out[n] = {"text": text, "by": "docstring", "of": name}
            continue
        mine = said.get(fingerprint(side, step))
        if mine:
            out[n] = {"text": mine["text"], "by": "ai", "author": mine["author"]}
    return about, out


def to_say(change, kept):
    """What an assistant is asked to put in a sentence: the steps of the new code that say nothing."""
    unit = change.b
    if unit is None:
        return None
    about, told = words(change, kept)
    items = [{"id": fingerprint(unit, row["new"]), "code": veil(row["new"].text)[:600], "line": row["new"].line, "changed": row["change"] is not None}
             for n, row in enumerate(change.rows) if row["new"] is not None and n not in told and row["new"].tag not in ("try", "except", "def", "class")]
    out = {"function": unit.key, "steps": list({i["id"]: i for i in items}.values()), "source": veil(unit.mod.text(unit.line, unit.end_line))[:20000]}
    if about is None and unit.kind == "function":
        out["about"] = sha("%s|%s" % (unit.simple, [s.code for s in unit.steps]), 16)
    return out if out["steps"] or "about" in out else None


_NUMBER = re.compile(r"(?<![A-Za-z_0-9.])[+-]?(?:\d[\d_]*(?:\.\d[\d_]*)?|\.\d[\d_]*)(?:[eE][-+]?\d+)?(?!D\b)")
_PLAIN = frozenset({"e.g", "i.e", "etc", "vs"})
_NAME = re.compile(r"\x60([^\x60]+)\x60|(?<![A-Za-z_0-9])([A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*)(?![A-Za-z_0-9])")


def doubts(text, source):
    """Check marked names, code-like identifiers, and literal numbers (including shares)."""
    names, figures, out = set(), set(), []
    prev = ""
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            word = token.string
            if token.type == tokenize.NAME:
                names.add(word)
            if token.type == tokenize.NUMBER:
                try:
                    figures.add(Decimal(("-" if prev == "-" else "") + word))
                except InvalidOperation:
                    pass
            if word.strip():
                # Binary subtraction does not make its right operand negative.
                prev = "" if word == "-" and (prev in names - {"return", "yield"} or prev[-1:].isdigit() or prev in (")", "]")) else word
    except (tokenize.TokenError, IndentationError):
        pass  # a step may end at an unfinished header
    for m in _NAME.finditer(text):
        name = m[1] or m[2]
        if not m[1] and (name in _PLAIN or re.fullmatch("[A-Z]{2,4}s?", name) and not text[m.end():].startswith("(")):
            continue                           # CSV, RGB, IDs: a word of the reader's, unless it is marked
        if m[1] or re.search(r"[_.0-9]|[a-z][A-Z]|[A-Z]{2}|^[b-z]$", name) or text[m.end():].startswith("("):
            if any(w not in names for w in re.findall(r"[^\W\d]\w*", name)) or "." in name and name not in source:
                out.append(name)
    for m in _NUMBER.finditer(text):
        try:
            value = Decimal(m.group())
            if re.match(r"\s*(?:[%％]|percent\b)", text[m.end():], re.I):
                value = value.scaleb(-2)
            if value in figures:
                continue
        except (DecimalException, OverflowError):
            pass
        out.append(m.group())
    return list(dict.fromkeys(out))


def say(store, asked, items, author):
    """Keep an assistant's sentences for steps that ``to_say`` listed (``asked``: those answers).
    Returns ``{"written": [...], "refused": [{"id", "why"}]}``."""
    if not isinstance(author, str) or not author.startswith("ai:") or len(author) < 4:
        raise FlowReviewError("author-invalid", "author must look like `ai:<name>`")
    if not isinstance(items, list) or not items:
        raise FlowReviewError("args-invalid", "expected a list of {id, text}")
    known = {}
    for one in asked:
        known.update({s["id"]: s["code"] for s in one["steps"]})
        if "about" in one:
            known[one["about"]] = one["source"]
    data, written, refused = load(store), [], []
    for item in items:
        key, text = (item.get("id"), item.get("text")) if isinstance(item, dict) else (None, None)
        text = " ".join(text.split()) if isinstance(text, str) else ""
        why = "no such step is waiting for a sentence" if key not in known else "the sentence is empty" if not text else \
            "longer than %d characters" % MAX_TEXT if len(text) > MAX_TEXT else None
        if why is None:
            missing = doubts(text, known[key])
            if missing:
                why = "the code does not have: %s" % ", ".join(missing[:6])
        if why:
            refused.append({"id": key, "why": why})
            continue
        data["said"][key] = {"text": text, "author": author, "at": now_iso()}
        written.append(key)
    if written:
        store.ensure()
        store.write_json(store.path(FILE), data)
    return {"written": written, "refused": refused}
