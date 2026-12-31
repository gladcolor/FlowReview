"""A function as a list of steps, and two versions of it side by side.

A step is a statement, or the head of one that holds others (``if x:``, ``for a in b:``).
Two steps are the same when their code is: layout, comments, docstrings, type notes and
``pass`` do not count.
"""

from __future__ import annotations

import ast
import re
from difflib import SequenceMatcher

from . import consts

_SKIP_FIELDS = frozenset({"ctx", "type_comment", "kind", "type_ignores", "type_params", "annotation", "returns", "simple"})
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_WORD = re.compile(r"\w+|[<>=!]+|[^\w\s]")
_MANY = 4000        # steps of one function that are still compared one by one


def form(node, values=True):
    """The code of a node without places and type notes; without ``values``, every literal is
    the same (``x > 3`` and ``x > 5`` have one shape)."""
    if isinstance(node, ast.AST):
        if not values:
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
                return "?"
            if isinstance(node, ast.Constant):
                return "?"
        return "(%s%s)" % (type(node).__name__, "".join(
            " %s=%s" % (name, form(value, values)) for name, value in ast.iter_fields(node)
            if name not in _SKIP_FIELDS and value is not None and value != []))
    if isinstance(node, list):
        return "[%s]" % ",".join(form(x, values) for x in node)
    return repr(node)


def _said(node):
    try:
        return " ".join(ast.unparse(node).split("\n")) if node is not None else ""
    except Exception:                                    # pragma: no cover
        return "…"


def _nothing(stmt):
    return isinstance(stmt, ast.Pass) or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))


class Step:
    __slots__ = ("tag", "node", "parts", "code", "shape", "line", "end_line", "parent", "branch", "text", "scope")

    def __init__(self, tag, node, parts, text, parent, branch, extra=""):
        self.tag, self.node, self.parts, self.text = tag, node, parts, text
        self.parent, self.branch = parent, branch
        self.code = tag + extra + form(parts)
        self.shape = tag + extra + form(parts, values=False)
        if tag == "step" and isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            self.shape += form(node.targets if isinstance(node, ast.Assign) else node.target)     # row["a"] is not row["b"]
        self.line = node.lineno
        self.end_line = max([node.lineno] + [getattr(p, "end_lineno", 0) or 0 for p in parts]) \
            if tag not in ("step",) else (node.end_lineno or node.lineno)

    def about(self):
        """What the step is about, to recognise it after an edit: what it sets or calls."""
        node = self.node
        if self.tag != "step":
            return self.tag + (getattr(node, "name", None) or "" if self.tag in ("def", "class") else "")
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            return "set " + form(targets)
        value = getattr(node, "value", None)
        if isinstance(node, ast.Expr) and isinstance(value, ast.Call):
            return "call " + form(value.func)
        return type(node).__name__


def steps(body, class_level=False):
    """The steps of a block, outer before inner, each knowing the step it is in."""
    out = []

    def add(tag, node, parts, text, parent, branch, extra=""):
        step = Step(tag, node, [p for p in parts if p is not None], text, parent, branch, extra)
        out.append(step)
        return step

    def block(stmts, parent, branch=""):
        for stmt in stmts:
            one(stmt, parent, branch)

    def one(stmt, parent, branch):
        if _nothing(stmt):
            return
        wait = "async " if type(stmt).__name__.startswith("Async") else ""
        if isinstance(stmt, ast.If):
            here = add("if", stmt, [stmt.test], "if %s:" % _said(stmt.test), parent, branch)
            block(stmt.body, here)
            block(stmt.orelse, here, "else")
        elif isinstance(stmt, ast.While):
            here = add("while", stmt, [stmt.test], "while %s:" % _said(stmt.test), parent, branch)
            block(stmt.body, here)
            block(stmt.orelse, here, "else")
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            here = add("for", stmt, [stmt.target, stmt.iter],
                       "%sfor %s in %s:" % (wait, _said(stmt.target), _said(stmt.iter)), parent, branch, wait)
            block(stmt.body, here)
            block(stmt.orelse, here, "else")
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            here = add("with", stmt, stmt.items, "%swith %s:" % (wait, ", ".join(_said(i) for i in stmt.items)),
                       parent, branch, wait)
            block(stmt.body, here)
        elif type(stmt).__name__ in ("Try", "TryStar"):
            star = "*" if type(stmt).__name__ == "TryStar" else ""
            here = add("try", stmt, [], "try:", parent, branch, star)
            block(stmt.body, here)
            for handler in stmt.handlers:
                text = "except%s%s%s:" % (star, " " + _said(handler.type) if handler.type else "",
                                        " as " + handler.name if handler.name else "")
                inner = add("except", handler, [handler.type], text, here, "except", star + (handler.name or ""))
                block(handler.body, inner)
            block(stmt.orelse, here, "else")
            block(stmt.finalbody, here, "finally")
        elif type(stmt).__name__ == "Match":
            here = add("match", stmt, [stmt.subject], "match %s:" % _said(stmt.subject), parent, branch)
            for case in stmt.cases:
                text = "case %s%s:" % (_said(case.pattern), " if " + _said(case.guard) if case.guard else "")
                case.lineno = case.pattern.lineno
                inner = add("case", case, [case.pattern, case.guard], text, here, "")
                block(case.body, inner)
        elif isinstance(stmt, _FUNCTIONS):
            here = add("def", stmt, [stmt.args] + stmt.decorator_list, "%sdef %s(%s):" % (wait, stmt.name, _said(stmt.args)),
                       parent, branch, wait + stmt.name)
            block(stmt.body, here)
        elif isinstance(stmt, ast.ClassDef):
            here = add("class", stmt, stmt.bases + stmt.keywords + stmt.decorator_list,
                       "class %s(%s):" % (stmt.name, ", ".join(_said(b) for b in stmt.bases)), parent, branch, stmt.name)
            block(stmt.body, here)
        else:
            # the type of a field is behaviour in a class (a dataclass reads it), a note elsewhere
            note = form(stmt.annotation) if class_level and isinstance(stmt, ast.AnnAssign) else ""
            if isinstance(stmt, ast.AnnAssign) and stmt.value is None and not note:
                return
            add("step", stmt, [stmt], _said(stmt), parent, branch, note)
    block(body, None)
    return out


def _pairs(a, b):
    """Index pairs (i, j) of steps that are the same or the same one edited, in order."""
    if len(a) > _MANY or len(b) > _MANY:
        return [(i, i) for i in range(min(len(a), len(b))) if a[i].code == b[i].code]

    def match(left, right, key):
        blocks = SequenceMatcher(None, [key(a[i]) for i in left], [key(b[j]) for j in right],
                                 autojunk=False).get_matching_blocks()
        return [(left[m.a + n], right[m.b + n]) for m in blocks for n in range(m.size)]

    found = []

    def fill(left, right, keys):
        if not left or not right or not keys:
            return
        got = match(left, right, keys[0])
        if len(keys) == 1:                       # the same kind of head is not yet the same step
            got = [(i, j) for i, j in got if a[i].tag == "step" or _near(a[i], b[j])]
        found.extend(got)
        edges = [(left[0] - 1, right[0] - 1)] + got + [(left[-1] + 1, right[-1] + 1)]
        for (i0, j0), (i1, j1) in zip(edges, edges[1:]):
            fill([i for i in left if i0 < i < i1], [j for j in right if j0 < j < j1], keys[1:])
    fill(list(range(len(a))), list(range(len(b))), [lambda s: s.code, lambda s: s.shape, lambda s: s.about()])
    return sorted(found)


def _near(a, b):
    """Whether one head could be the other one edited: most of the words are the same."""
    if a.tag in ("try", "def", "class"):
        return True
    if getattr(a.node, "body", None) and form(a.node.body) == form(b.node.body):
        return True                              # another question about the same thing
    return SequenceMatcher(None, _WORD.findall(a.text), _WORD.findall(b.text), autojunk=False).ratio() >= 0.6


def compare(a, b):
    """The differences between two lists of steps, in reading order: dicts with ``change``
    (added, removed, changed, moved), ``old`` and ``new`` steps."""
    pairs = _pairs(a, b)
    partner = {id(b[j]): a[i] for i, j in pairs}
    matched_a, by_b = {i for i, _ in pairs}, {j: i for i, j in pairs}
    out, at = [], 0

    def gone(upto):
        nonlocal at
        while at < upto:
            if at not in matched_a:
                out.append({"change": "removed", "old": a[at], "new": None})
            at += 1
    moved = set()
    for j, new in enumerate(b):
        i = by_b.get(j)
        if i is None:
            out.append({"change": "added", "old": None, "new": new})
            continue
        gone(i)
        at = i + 1
        old = a[i]
        there = partner.get(id(new.parent)) if new.parent is not None else None
        elsewhere = (old.parent is not there or (new.parent is not None and there is None)
                     or (new.branch != old.branch))
        if old.code != new.code:
            out.append({"change": "changed", "old": old, "new": new})
        elif elsewhere:
            moved.add(id(new))
            out.append({"change": "moved", "old": old, "new": new})
    gone(len(a))
    return out


def literals(old, new):
    """The values that differ between two steps of one shape: ``[(before, after)]``, and
    whether every one of them is only a message (what is printed, logged or raised)."""
    out, quiet = [], True

    def walk(x, y, message):
        nonlocal quiet
        if form(x, values=False) == "?" and form(y, values=False) == "?":
            if form(x) != form(y):
                out.append((_said(x), _said(y)))
                quiet = quiet and message and isinstance(getattr(x, "value", None), str)
            return
        if isinstance(x, ast.AST):
            message = message or isinstance(x, ast.Raise) or (isinstance(x, ast.Call) and _speaks(x))
            for name, value in ast.iter_fields(x):
                if name not in _SKIP_FIELDS:
                    walk(value, getattr(y, name, None), message or (isinstance(x, ast.keyword) and x.arg in ("help", "description")))
        elif isinstance(x, list) and isinstance(y, list):
            for p, q in zip(x, y):
                walk(p, q, message)
    walk(old, new, False)
    return out, quiet and bool(out)


def _speaks(call):
    name = (consts.dotted(call.func) or "").split(".")
    return name[-1] in ("print", "debug", "info", "warning", "warn", "error", "critical", "exception", "log", "echo")
