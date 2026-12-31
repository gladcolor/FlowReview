"""Where each value of a function comes from and where it goes, before a change and after it.

A function is a list of steps (``steps.py``). Reading it in the order it can run gives, for every
name a step reads, the steps that can have set it. Two versions of that, laid over each other, are
the flow of a change: which step feeds which one now, and which connection is gone.

What is checked on it, and told only when it was not so before the change:

- a name is read where nothing has set it, always or on one way there;
- what a step works out was read, and nobody reads it any more, or it is overwritten first;
- an argument had a part in what is given back, and has none now;
- there is a way through the function that gives nothing back, and there was none.

Reading, not running: a call can do anything to what it is given, so where a call could have made
the difference nothing is said.
"""

from __future__ import annotations

import ast
import builtins
import operator
import re

from . import consts
from . import steps as code
from .analyzer import MUTATORS, _Usage, _walk_local
from .project import every

UNSET = "unset"
MOST = 1500                                    # steps of one function that are followed
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = _FUNCTIONS + (ast.Lambda, ast.ClassDef)
_ENDS = {"sys.exit", "exit", "quit", "os._exit", "os.abort", "pytest.fail", "pytest.skip", "parser.error", "ap.error"}
_ANYTHING = {"locals", "globals", "vars", "exec", "eval"}
#: calls that read a generator to its end where they are handed it, so that it is as good as a list
_EATS = {"sum", "any", "all", "max", "min", "sorted", "list", "tuple", "set", "dict", "frozenset", "join", "fromiter", "Counter", "OrderedDict", "deque", "update", "extend", "fsum"}
#: a `with` over one of these goes on after an error in it, as if there had been none
_SWALLOWS = re.compile(r"(?i)suppress|swallow|ignor|raises|catch(?!_warnings)|tolerat")
_CONDITIONS = ("if", "while", "case", "except", "match")


def _join(*states):
    out = {}
    for state in states:
        for name, from_ in (state or {}).items():
            out[name] = out.get(name, frozenset()) | from_
    return out


def _names(node):
    return {n.id for n in every(node) if isinstance(n, ast.Name)}


class Flow:
    """``uses[i][name]``: what can have set ``name`` when step ``i`` reads it: the index of a step,
    ``("in", name)`` for an argument, ``("mod", name)`` for a value of the module, or ``UNSET``.
    ``sets[i]``: the names a step sets or changes in place."""

    def __init__(self, unit):
        self.unit, self.steps = unit, unit.steps
        self.uses, self.sets, self.changes = {}, {}, {}
        self.at = {id(s.node): i for i, s in enumerate(self.steps)}
        self.ends = False                      # the end can be reached without a return
        self._yields = {}
        self._places = None
        self.whole = len(self.steps) <= MOST and unit.kind in ("function", "module")
        if not self.whole:
            return
        body = unit.body
        self.inputs = self._arguments(unit.node) if unit.kind == "function" else []
        self.locals = self._own(body) - set(self.inputs)
        self.loose = self._loose(body)
        for node in every(unit.node) if unit.kind == "function" else (n for s in body for n in every(s)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ANYTHING:
                self.loose |= self.locals | set(self.inputs)
        # The drawing joins whole steps. Some claims need finer ordering, or information about an alias, an
        # exception or another scope. ``skip``: what is not said to hold; ``doubt``: what is not told as a finding either.
        self.skip, self.doubt = set(), set()
        self.shadow = self.locals | set(self.inputs) | self.loose | set(unit.mod.functions) | set(unit.mod.imports) | set(unit.mod.constants) | set(unit.mod.classes)
        if unit.mod.star_imports:
            self.shadow.update(("range", "enumerate", "exit", "quit"))
        eaten = {id(a) for n in _walk_local(body) if isinstance(n, ast.Call)
                 and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)) in _EATS - self.shadow for a in n.args}
        for node in _walk_local(body):
            kind = type(node).__name__
            if isinstance(node, _SCOPES + (ast.Try, ast.Global, ast.Nonlocal)) or kind == "TryStar":
                self._unsure("parts")                       # an error, or another scope, carries a value past the steps
            if getattr(node, "finalbody", None) or kind == "match_case" and node.guard:
                # a finally also runs on returns and loop exits, which are absent from the join
                self._unsure("set", "read", "parts", "back")
            if isinstance(node, (ast.With, ast.AsyncWith)) and any(self._may_swallow(w.context_expr) for w in node.items):
                self.skip.update(("set", "read", "parts", "back"))
            if isinstance(node, (ast.With, ast.AsyncWith)) and any(_names(w.optional_vars) & _names(v.context_expr)
                                                                   for i, w in enumerate(node.items) if w.optional_vars for v in node.items[i + 1:]):
                self._unsure("set", "read", "parts")        # one item is made with the one before it
            if isinstance(node, ast.NamedExpr) or isinstance(node, ast.GeneratorExp) and id(node) not in eaten:
                self._unsure("set", "read", "parts")        # inside one step, or later than it
            if isinstance(node, ast.Assign) and len(node.targets) > 1 and any(not isinstance(t, ast.Name) for t in node.targets):
                self._unsure("set", "read", "parts")
            if isinstance(node, ast.Assign) and any(isinstance(t, (ast.Tuple, ast.List)) for t in node.targets):
                if isinstance(node.value, (ast.Tuple, ast.List)):
                    self.skip.add("parts")                  # which of them goes where is not followed
                if any(isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.ctx, ast.Store) for t in node.targets for n in every(t)):
                    self._unsure("set", "read")
            if isinstance(node, ast.IfExp) and isinstance(node.test, ast.Constant):
                self.skip.add("parts")
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and self._worked_on(node) \
                    and getattr(node.value.func, "attr", None) not in MUTATORS:
                self.skip.add("parts")                      # what such a call does to its object is a guess
            if isinstance(node, (ast.Yield, ast.YieldFrom)):
                self._unsure("back")
        state = {name: frozenset([UNSET]) for name in self.locals}
        state.update({name: frozenset([("in", name)]) for name in self.inputs})
        self.loops, self.risky, self.quiet = [], [], False
        self.ends = self._block(body, state) is not None
        # what is done to a value by another name of it is not followed: `row = rows[0]`, `for row in rows`
        names = {n for body_of in self.changes.values() for n in body_of}
        for node in _walk_local(body):
            value = node.value if isinstance(node, ast.Assign) else node.iter if isinstance(node, (ast.For, ast.AsyncFor)) else None
            for target in node.targets if isinstance(node, ast.Assign) else [node.target] if value is not None else []:
                if _names(target) & names and not (isinstance(node, ast.Assign) and _fresh(value)):
                    self._unsure("parts")

    def _unsure(self, *claims):
        self.skip.update(claims)
        self.doubt.update(claims)

    def _may_swallow(self, node):
        """Whether a `with` over this may go on after an error in it. Opening a file does not, nor what comes
        from outside the project, unless its name says so."""
        func = node.func if isinstance(node, ast.Call) else node
        name = consts.dotted(func) or ""
        first, mod = name.partition(".")[0], self.unit.mod
        if _SWALLOWS.search(name):
            return True
        if name == "open" and name not in self.shadow or getattr(func, "attr", None) == "open":
            return False
        return first in self.locals | set(self.inputs) or first not in mod.imports or mod.project.resolve_in_module(mod, first).kind != "external"

    @staticmethod
    def _arguments(node):
        a = node.args
        return [x.arg for x in a.posonlyargs + a.args + ([a.vararg] if a.vararg else []) + a.kwonlyargs + ([a.kwarg] if a.kwarg else [])]

    def _own(self, body):
        """The names that belong to this scope, by Python's rule: those that are set in it."""
        out, given = set(), set()
        for node in _walk_local(body):
            if isinstance(node, (ast.Global, ast.Nonlocal)):
                given.update(node.names)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                out.add(node.id)
            elif isinstance(node, _FUNCTIONS + (ast.ClassDef,)):
                out.add(node.name)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                out.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                out.update((a.asname or a.name.split(".")[0]) for a in node.names)
            elif type(node).__name__ in ("MatchAs", "MatchStar") and node.name:
                out.add(node.name)
            elif type(node).__name__ == "MatchMapping" and node.rest:
                out.add(node.rest)
        for node in _walk_local(body):         # the variable of a comprehension is the comprehension's own
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                inner = {n.id for g in node.generators for n in every(g.target) if isinstance(n, ast.Name)}
                given |= {n for n in inner if n in out and not self._set_outside_comprehension(body, n)}
        if self.unit.kind == "module":
            mod = self.unit.mod
            given |= set(mod.functions) | set(mod.classes) | set(mod.imports)
        return out - given

    @staticmethod
    def _set_outside_comprehension(body, name):
        stack = list(body)
        while stack:
            node = stack.pop()
            if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, (ast.Store, ast.Del)):
                return True
            if isinstance(node, _SCOPES):
                continue
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                stack.extend(n for n in every(node) if isinstance(n, ast.NamedExpr))
                continue
            stack.extend(ast.iter_child_nodes(node))
        return False

    def _loose(self, body):
        """Names another scope reads or sets: when it does cannot be told by order."""
        out = set()
        for stmt in body:
            for node in every(stmt):
                if isinstance(node, (ast.Global, ast.Nonlocal)):
                    out.update(node.names)
                elif isinstance(node, _SCOPES):
                    for part in node.body if isinstance(node.body, list) else [node.body]:
                        out |= _names(part)
        if self.unit.kind == "module":
            for node in self.unit.mod.nodes:
                if isinstance(node, _FUNCTIONS + (ast.Lambda, ast.ClassDef)):
                    for part in node.body if isinstance(node.body, list) else [node.body]:
                        out |= _names(part)
        return out

    # -- one step ------------------------------------------------------------------------
    def _usage(self, *parts):
        usage = _Usage()
        for part in parts:
            if part is not None:
                usage.visit(part)
        return usage

    def _read(self, i, usage, state):
        if self.quiet:
            return
        mine = self.uses.setdefault(i, {})
        for name in usage.reads:
            from_ = state.get(name)
            if from_ is None:
                if name.startswith("self."):
                    if any(name == consts.dotted(c.func) for c, _, _ in usage.calls):
                        continue               # a method, not a value
                    from_ = frozenset([("in", name)])
                elif self.unit.kind == "function" and self._of_a_module(name):
                    from_ = frozenset([("mod", name)])
                else:
                    continue
            mine[name] = mine.get(name, frozenset()) | from_

    def _of_a_module(self, name):
        """A value of this module, or one it imports from another file of the project."""
        mod = self.unit.mod
        if name in mod.constants:
            return True
        return name in mod.imports and mod.project.resolve_in_module(mod, name).kind == "constant"

    def _write(self, i, usage, state, soft=()):
        state = dict(state)
        for name in usage.writes:
            state[name] = frozenset([i])
        for name in list(usage.mutates) + [n for n in soft if n in state]:
            if name in state or name.startswith("self."):
                state[name] = (state.get(name, frozenset()) - {UNSET}) | {i}
        self.sets[i] = [n for n in usage.writes if n in self.locals or n in self.inputs or n.startswith("self.")]
        self.changes[i] = [n for n in list(usage.mutates) + list(soft) if n not in self.sets[i]]
        return state

    def _worked_on(self, stmt):
        """What a call whose result nobody takes is there for: its object, or what it is given."""
        if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
            return ()
        func = stmt.value.func
        if isinstance(func, ast.Attribute):
            root = func.value
            while isinstance(root, (ast.Attribute, ast.Subscript, ast.Call)):
                root = root.func if isinstance(root, ast.Call) else root.value
            if isinstance(root, ast.Name) and root.id not in self.unit.mod.imports:
                return (root.id,)
            if func.attr != "shuffle":
                return ()
        elif not isinstance(func, ast.Name) or func.id in dir(builtins) or func.id not in self.unit.mod.functions \
                and func.id not in self.unit.mod.imports and func.id != "shuffle":
            return ()
        return tuple(a.id for a in stmt.value.args if isinstance(a, ast.Name))

    def _stops(self, stmt):
        """A call after which nothing runs."""
        call = stmt.value if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) else None
        name = consts.dotted(call.func) if call is not None else None
        if not name:
            return False
        if name in _ENDS and (name.endswith(".error") or name.partition(".")[0] not in self.shadow - set(self.unit.mod.imports)):
            return True
        if name.partition(".")[0] in self.locals | set(self.inputs):
            return False
        info = self.unit.mod.functions.get(name)
        if info is None:
            return False
        last = info.node.body[-1]
        if info.node.decorator_list or isinstance(info.node, ast.AsyncFunctionDef):
            return False
        return "NoReturn" in (code._said(info.node.returns) if info.node.returns else "") or isinstance(last, ast.Raise) \
            and not any(isinstance(n, (ast.Return, ast.Yield, ast.YieldFrom)) for n in _walk_local(info.node.body))

    # -- the order things run in ------------------------------------------------------------
    def _block(self, body, state):
        for stmt in body:
            if state is None:
                return None
            if self.risky:
                self.risky[-1] = _join(self.risky[-1], state)
            state = self._one(stmt, state)
        return state

    def _one(self, stmt, state):
        i = self.at.get(id(stmt))
        kind = type(stmt).__name__
        if i is None:
            return state                       # pass, a docstring, a declaration without a value
        if kind == "If":
            usage = self._usage(stmt.test)
            self._read(i, usage, state)
            state = self._write(i, usage, state)
            if isinstance(stmt.test, ast.Constant):
                return self._block(stmt.body if stmt.test.value else stmt.orelse, state)
            ways = [w for w in (self._block(stmt.body, self._came(state, stmt.test, True)),
                                self._block(stmt.orelse, self._came(state, stmt.test, False))) if w is not None]
            return _join(*ways) if ways else None
        if kind in ("For", "AsyncFor", "While"):
            return self._loop(stmt, i, state)
        if kind in ("With", "AsyncWith"):
            usage = self._usage(*[p for item in stmt.items for p in (item.context_expr, item.optional_vars)])
            self._read(i, usage, state)
            state = self._write(i, usage, state)
            hides = any((consts.dotted(item.context_expr.func) or "").split(".")[-1] in ("suppress", "raises", "assertRaises")
                        for item in stmt.items if isinstance(item.context_expr, ast.Call))
            out = self._block(stmt.body, state)
            return _join(state, out) if hides else out
        if kind in ("Try", "TryStar"):
            return self._try(stmt, state)
        if kind == "Match":
            self._read(i, self._usage(stmt.subject), state)
            self.sets[i], self.changes[i] = [], []
            ways, rest = [], True
            for case in stmt.cases:
                j = self.at.get(id(case))
                usage = self._usage(case.pattern, case.guard)
                usage.reads = [n for n in usage.reads if n not in usage.writes]
                self._read(j, usage, state)
                ways.append(self._block(case.body, self._write(j, usage, state)))
                if type(case.pattern).__name__ == "MatchAs" and case.pattern.pattern is None and case.guard is None:
                    rest = False
            ways = [w for w in ways + ([state] if rest else []) if w is not None]
            return _join(*ways) if ways else None
        if isinstance(stmt, _FUNCTIONS + (ast.ClassDef,)):
            usage = self._usage(stmt)
            self._read(i, usage, state)
            state = self._write(i, usage, state)
            self._inside(stmt, state)
            return state
        usage = self._usage(stmt.target, stmt.value) if kind == "AnnAssign" else self._usage(stmt)
        if kind == "Delete":
            # Deleting a binding requires it to exist, including in del (a, b).
            for name in usage.writes:
                usage._read(name)
            self._read(i, usage, state)
            state = dict(state)
            for name in usage.writes:
                if name in state:
                    state[name] = frozenset([UNSET])
            self.sets[i], self.changes[i] = [], list(usage.mutates)
            return state
        self._read(i, usage, state)
        state = self._write(i, usage, state, self._worked_on(stmt))
        if kind in ("Return", "Raise") or kind == "Assert" and isinstance(stmt.test, ast.Constant) and not stmt.test.value or self._stops(stmt):
            return None
        if kind in ("Break", "Continue"):
            if self.loops:
                self.loops[-1][kind] = _join(self.loops[-1][kind], state) if self.loops[-1][kind] is not None else state
            return None
        return self._came(state, stmt.test, True) if kind == "Assert" else state

    def _came(self, state, test, truth):
        """The state behind a question that came out as ``truth``. A name can be set for sure there because
        of another one: ``best = None; for n, s in x: if …: best = s; if best is None: return; print(n)``.
        Whatever gave ``best`` a value that passes the question has set ``n`` as well."""
        open_ = [name for name, from_ in state.items() if UNSET in from_ and len(from_) > 1]
        passes = [(other, can_be) for other, can_be in _passes(test, truth) if other in self.locals and other not in self.loose] if open_ else ()
        if passes and self.unit.kind == "function":
            self._places = self._places or _Places(self.unit.node)
            sure = {name for name in open_ for other, can_be in passes if other != name and self._places.together(other, can_be, name)}
            if sure:
                state = dict(state, **{name: state[name] - {UNSET} for name in sure})
        return state

    def _inside(self, stmt, state):
        """A function inside this one, read as if it ran where it stands: for the picture only."""
        inner = dict(state)
        if isinstance(stmt, _FUNCTIONS):
            own = set(self._arguments(stmt)) | {n.id for n in _walk_local(stmt.body) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            for name in own:
                inner[name] = frozenset()
        kept = self.loops, self.risky
        self.loops, self.risky = [], []
        self._block(stmt.body, inner)
        self.loops, self.risky = kept

    def _loop(self, stmt, i, state):
        for_ = not isinstance(stmt, ast.While)
        head = self._usage(stmt.iter) if for_ else self._usage(stmt.test)
        target = self._usage(stmt.target) if for_ else None
        endless = not for_ and isinstance(stmt.test, ast.Constant) and bool(stmt.test.value)
        once = _runs_once(stmt.iter, self.shadow) if for_ else None
        self._read(i, head, state)
        if once is False or not for_ and isinstance(stmt.test, ast.Constant) and not stmt.test.value:
            return self._block(stmt.orelse, state)
        start, after = state, None
        slot = {"Break": None, "Continue": None}
        for _ in range(12):
            slot["Break"] = slot["Continue"] = None
            if not for_:
                self._read(i, head, state)
            inside = self._write(i, target if for_ else head, state)
            self.loops.append(slot)
            out = self._block(stmt.body, inside)
            self.loops.pop()
            after = _join(*[s for s in (out, slot["Continue"]) if s is not None]) if out is not None or slot["Continue"] is not None else None
            grown = _join(state, after) if after is not None else state
            if grown == state:
                break
            state = grown
        done = None if endless else after if once else _join(start, after) if after is not None else start
        if done is not None and not for_:
            done = self._came(done, stmt.test, False)
        if done is not None and stmt.orelse:
            done = self._block(stmt.orelse, done)
        if done is not None and _last_try(stmt, _names(stmt.target) if for_ else _names(stmt.test)):
            # The retry idiom is a reason for silence, never proof of assignment.
            self._unsure("set")
        ways = [s for s in (done, slot["Break"]) if s is not None]
        return _join(*ways) if ways else None

    def _try(self, stmt, state):
        i = self.at[id(stmt)]
        self.uses.setdefault(i, {})
        self.sets[i], self.changes[i] = [], []
        self.risky.append(dict(state))
        out = self._block(stmt.body, state)
        failed = self.risky.pop()
        if out is not None and stmt.body:
            # the last step can fail as well, before it has set anything
            pass
        ways = [self._block(stmt.orelse, out) if stmt.orelse and out is not None else out]
        for handler in stmt.handlers:
            j = self.at.get(id(handler))
            usage = self._usage(handler.type)
            self._read(j, usage, failed)
            if handler.name:
                usage._write(handler.name)
            then = self._block(handler.body, self._write(j, usage, failed))
            if then is not None and handler.name:
                then = dict(then)
                then[handler.name] = frozenset([UNSET])
            ways.append(then)
        if self.risky:
            self.risky[-1] = _join(self.risky[-1], failed, *[w for w in ways if w is not None])
        ways = [w for w in ways if w is not None]
        if not stmt.finalbody:
            return _join(*ways) if ways else None
        last = self._block(stmt.finalbody, _join(failed, *ways))
        if last is None or not ways:
            return None
        # after it, only the ways that go on count; what it set itself is on all of them
        own = {n for s in stmt.finalbody for n in self._usage(s).writes}
        merged = _join(*ways)
        merged.update({n: last[n] for n in own if n in last})
        return merged

    # -- what can be said of it ----------------------------------------------------------------
    def readers(self):
        """``{(step, name): [steps that read what it set]}``"""
        out = {}
        for i, uses in self.uses.items():
            for name, from_ in uses.items():
                for source in from_:
                    if isinstance(source, int):
                        out.setdefault((source, name), []).append(i)
        return out

    def guards(self, i):
        """The conditions a step stands under, as (index, branch)."""
        out, step = set(), self.steps[i]
        while step.parent is not None:
            if step.parent.tag in _CONDITIONS + ("for", "try"):
                out.add((self.at[id(step.parent.node)], step.branch))
            step = step.parent
        return out

    def unset(self, all_of_them=False):
        """``[(step, name, always)]``: a name is read where nothing has set it. ``all_of_them``: also
        where the reader may know what it does."""
        out = []
        if not self.whole or self.unit.kind != "function":
            return out
        caught = {id(n) for node in every(self.unit.node) if isinstance(node, ast.Try) and any(
            h.type is None or _names(h.type) & {"NameError", "UnboundLocalError", "Exception", "BaseException"} for h in node.handlers)
            for s in node.body for n in every(s)}
        for i, uses in sorted(self.uses.items()):
            step = self.steps[i]
            if self._in_a_def(step) or not all_of_them and id(step.node) in caught:
                continue
            for name, from_ in uses.items():
                if name not in self.locals and name not in self.inputs or name in self.loose or UNSET not in from_:
                    continue
                if not all_of_them and _asked_first(step, name):
                    continue
                if from_ == {UNSET}:
                    out.append((i, name, True))
                    continue
                # under a question of its own the reader may know what it does; that it was added to
                # under the same question (`if log: seen.append(v)`) does not say where it was made
                mine = self.guards(i)
                asked = any(self.steps[j].tag not in ("for", "while", "try") for j, _ in mine)
                if all_of_them or any(mine <= self.guards(s) for s in from_ if isinstance(s, int)
                                      and not (asked and UNSET in self.uses.get(s, {}).get(name, ()))):
                    out.append((i, name, False))
        return out

    def _in_a_def(self, step):
        while step.parent is not None:
            step = step.parent
            if step.tag in ("def", "class"):
                return True
        return False

    def unread(self):
        """``{(step, name)}`` of what a step sets and no step reads after it. `n += 1` reads n only to
        count on: what nothing but such a line reads is not read either."""
        readers = self.readers() if self.whole else {}
        shared = grown(self.unit.node) if self.unit.kind == "function" else set()

        def counts(i, name):
            node = self.steps[i].node
            return isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == name
        out = {(i, name) for i, name in self.results() if not (counts(i, name) and name in shared)}
        while True:
            less = {(i, name) for i, name in out if all(counts(j, name) and (j, name) in out for j in readers.get((i, name), ()))}
            if less == out:
                return out
            out = less

    def results(self):
        """``{(step, name)}`` of what the steps set for a later step, as far as order can tell who reads it."""
        out = set()
        if not self.whole:
            return out
        for i, names in self.sets.items():
            step = self.steps[i]
            if step.tag != "step" or self._in_a_def(step):
                continue
            for name in names:
                if name in self.locals | set(self.inputs) and name not in self.loose and not name.startswith("_"):
                    out.add((i, name))
        return out

    def outputs(self):
        """The steps that give something back."""
        return [i for i, s in enumerate(self.steps) if self.whole and i in self.uses and not self._in_a_def(s) and (
            isinstance(s.node, ast.Return) and s.node.value is not None
            or s.tag == "step" and self._gives_on(i))]

    def _gives_on(self, i):
        if i not in self._yields:
            self._yields[i] = any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in every(self.steps[i].node))
        return self._yields[i]

    def reach(self, ends):
        """The arguments and values of the module that have a part in these steps: through what they
        read, and through the conditions that decide whether they and what they read run."""
        return self._behind(ends)[1]

    def part(self):
        """``(steps, sources)`` with a part in what is given back, or in whether it is."""
        return self._behind(self.outputs() + sorted(self.decided()))

    def _behind(self, ends):
        seen, queue, out = set(), list(ends), set()
        while queue:
            i = queue.pop()
            if i in seen:
                continue
            seen.add(i)
            for from_ in self.uses.get(i, {}).values():
                for source in from_:
                    if isinstance(source, int):
                        queue.append(source)
                    elif source != UNSET:
                        out.add(source)
            queue.extend(j for j, _ in self.guards(i))
        return seen, out

    def decided(self):
        """Conditions that end the function or a loop early: they decide whether the rest runs."""
        out = set()
        for i, step in enumerate(self.steps):
            if i in self.uses and isinstance(step.node, (ast.Return, ast.Raise, ast.Break, ast.Continue)) and not self._in_a_def(step):
                out |= {j for j, _ in self.guards(i)}
        return out


def _last_try(loop, counted):
    """A loop that tries again and gives up the last time (``if attempt: raise``): when it comes to
    its end without a result, that question has stopped it, which reading cannot count out."""
    for node in _walk_local(loop.body):
        if isinstance(node, ast.If) and _names(node.test) & counted and any(
                isinstance(s, (ast.Raise, ast.Return)) for s in node.body + node.orelse):
            return True
    return False


def _runs_once(node, shadow):
    """True for a known nonempty iterable, False for empty, else unknown."""
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        if not node.elts or any(not isinstance(e, ast.Starred) for e in node.elts):
            return bool(node.elts)
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return bool(node.value)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id not in shadow:
        if node.func.id == "enumerate" and node.args:
            return _runs_once(node.args[0], shadow)
        if node.func.id == "range" and 1 <= len(node.args) <= 3:
            given = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, int)]
            if len(given) == len(node.args) and (len(given) < 3 or given[-1]):
                return bool(range(*given))  # len can overflow
    return None


def grown(node):
    """The names of a function that an `x += …` stands for and that may be somebody else's object: a list
    grows in place, and whoever else holds it sees that. A counter that starts at 0 is nobody's."""
    targets = [n.target for n in every(node) if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name)]
    own = {id(t) for t in targets}
    own.update(id(s.targets[0]) for s in every(node) if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.value, (
        ast.Constant, ast.UnaryOp, ast.BinOp, ast.Compare, ast.JoinedStr, ast.List, ast.Dict, ast.Set, ast.Tuple,
        ast.ListComp, ast.DictComp, ast.SetComp)))
    others = {n.id for n in every(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and id(n) not in own}
    others.update(a.arg for a in every(node) if isinstance(a, ast.arg))
    return {t.id for t in targets if t.id in others}


def _fresh(node):
    """Whether this makes an object of its own, so that no other name stands for it."""
    if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Starred)):
        return False
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_fresh(e) for e in node.elts)
    return not isinstance(node, (ast.IfExp, ast.BoolOp)) or all(_fresh(e) for e in (getattr(node, "values", None) or [node.body, node.orelse]))


_ASKS = {ast.Is: operator.is_, ast.IsNot: operator.is_not, ast.Eq: operator.eq, ast.NotEq: operator.ne,
         ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
_NOTHING = object()


def _constant(node):
    if isinstance(node, (ast.Constant, ast.UnaryOp)):
        try:
            return ast.literal_eval(node)
        except (ValueError, TypeError):
            pass
    return _NOTHING


def _passes(test, truth):
    """What is known of single names when a condition came out as ``truth``: ``(name, question)``, where
    the question says of a constant whether the name can have been that."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return _passes(test.operand, not truth)
    if isinstance(test, ast.BoolOp):
        return [p for v in test.values for p in _passes(v, truth)] if isinstance(test.op, ast.And) == truth else []
    if isinstance(test, ast.Name):
        return [(test.id, lambda value: bool(value) == truth)]
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.left, ast.Name):
        ask, other = _ASKS.get(type(test.ops[0])), _constant(test.comparators[0])
        if ask is None or other is _NOTHING or isinstance(test.ops[0], (ast.Is, ast.IsNot)) and other is not None and not isinstance(other, bool):
            return []

        def can_be(value):
            try:
                return bool(ask(value, other)) == truth
            except TypeError:                  # None < 3 stops: nothing comes after it
                return False
        return [(test.left.id, can_be)]
    return []


class _Places:
    """Where the statements of a function stand and what binds its names."""

    def __init__(self, function):
        self.above, self.binds, self.never = {}, {}, set()
        queue = [(function, None)]
        while queue:
            node, own = queue.pop()
            for field, value in ast.iter_fields(node):
                for n, child in enumerate(value if isinstance(value, list) else [value]):
                    if not isinstance(child, ast.AST):
                        continue
                    if isinstance(child, (ast.stmt, ast.ExceptHandler)) or type(child).__name__ == "match_case":
                        self.above[id(child)] = (node, field, value if isinstance(value, list) else [value], n)
                    queue.append((child, child if isinstance(child, ast.stmt) else own))
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                self.binds.setdefault(node.id, []).append(own)
                if isinstance(node.ctx, ast.Del):
                    self.never.add(node.id)
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                self.never.update(node.names)
            elif isinstance(node, ast.alias):
                self.never.add((node.asname or node.name).split(".")[0])
            elif node is not function and isinstance(node, _FUNCTIONS + (ast.ClassDef,)):
                self.never.add(node.name)
            else:                              # `except … as e` takes e away again; `case [a, *b]` sets it or not
                self.never.update(n for n in (getattr(node, "name", None), getattr(node, "rest", None)) if isinstance(n, str))

    def _up(self, node):
        while id(node) in self.above:
            place = self.above[id(node)]
            yield place
            node = place[0]

    def together(self, other, can_be, name):
        """Whether each statement that can have given ``other`` such a value is one with which ``name`` is set."""
        if other in self.never or name in self.never or not self.binds.get(other):
            return False
        return all(value is not _NOTHING and not can_be(value) or self._with(s, name)
                   for s in self.binds[other] for value in [self._given(s, other)])

    @staticmethod
    def _given(s, name):
        """The constant a statement gives to a name, if that is all it does to it."""
        if isinstance(s, ast.AnnAssign) and s.value is not None and isinstance(s.target, ast.Name):
            return _constant(s.value)
        if not isinstance(s, ast.Assign) or sum(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store) for n in every(s)) != 1:
            return _NOTHING
        for target in s.targets:
            if isinstance(target, ast.Name) and target.id == name:
                return _constant(s.value)
            if isinstance(target, ast.Tuple) and isinstance(s.value, ast.Tuple) and len(target.elts) == len(s.value.elts) \
                    and not any(isinstance(e, ast.Starred) for e in target.elts + s.value.elts):
                for e, v in zip(target.elts, s.value.elts):
                    if isinstance(e, ast.Name) and e.id == name:
                        return _constant(v)
        return _NOTHING

    @staticmethod
    def _sets(s, name):
        """Whether a plain statement has set the name when it is through."""
        targets = s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AugAssign) or isinstance(s, ast.AnnAssign) and s.value is not None else []
        return any(name in _stored(t) for t in targets)

    def _with(self, s, name):
        if self._sets(s, name) or isinstance(s, (ast.For, ast.AsyncFor)) and name in _stored(s.target):
            return True
        inside = False                         # an error may be caught between the two
        for parent, field, block, n in self._up(s):
            if any(self._sets(b, name) for b in block[:n]):
                return True
            if isinstance(parent, (ast.For, ast.AsyncFor)) and field == "body" and name in _stored(parent.target):
                return True
            inside = inside or isinstance(parent, (ast.With, ast.AsyncWith)) or type(parent).__name__ in ("Try", "TryStar")
        if inside or not isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            return False
        _, _, block, n = self.above[id(s)]
        for later in block[n + 1:]:
            if not isinstance(later, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr)):
                return False
            if self._sets(later, name):
                return True
        return False


def _stored(target):
    return {n.id for n in every(target) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def _asked_first(step, name):
    """The name is only read when something else in the same step says so."""
    for part in step.parts:
        for node in every(part):
            if isinstance(node, (ast.IfExp, ast.BoolOp)) and name in _names(node):
                return True
    return False


# -- two versions laid over each other -----------------------------------------------------

def merged(old, new):
    """The steps of both versions in one list, in reading order: ``{"old": Step or None, "new":
    Step or None, "change"}``; ``change`` is None for a step that is as it was."""
    out, told = [], {}
    differences = code.compare(old, new)
    pairs = {id(d["new"]): d for d in differences if d["new"] is not None}
    gone = [d for d in differences if d["change"] == "removed"]
    order = {id(s): i for i, s in enumerate(old)}
    same = iter([s for s in old if id(s) not in {id(d["old"]) for d in differences if d["old"] is not None}])
    rows = []
    for step in new:
        d = pairs.get(id(step))
        rows.append({"old": d["old"], "new": step, "change": d["change"]} if d else {"old": next(same, None), "new": step, "change": None})
    for row in rows:
        if row["old"] is not None:
            while gone and order[id(gone[0]["old"])] < order[id(row["old"])]:
                out.append({"old": gone.pop(0)["old"], "new": None, "change": "removed"})
        out.append(row)
    out.extend({"old": d["old"], "new": None, "change": "removed"} for d in gone)
    return out


def _place(source, index):
    if source == UNSET:
        return None
    return index.get(source) if isinstance(source, int) else "%s:%s" % source


class Change:
    """The flow of one function before and after. Either side can be missing."""

    def __init__(self, a, b):
        self.a, self.b = a, b
        self.old = Flow(a) if a is not None else None
        self.new = Flow(b) if b is not None else None
        self.rows = merged(a.steps if a else [], b.steps if b else [])
        self.whole = all(f is None or f.whole for f in (self.old, self.new))
        self.row_of_old = {id(r["old"]): n for n, r in enumerate(self.rows) if r["old"] is not None}
        self.row_of_new = {id(r["new"]): n for n, r in enumerate(self.rows) if r["new"] is not None}

    def _links(self, flow, rows):
        index = {i: rows[id(s)] for i, s in enumerate(flow.steps)}
        return {(_place(source, index), index[i], name) for i, uses in flow.uses.items() for name, from_ in uses.items()
                for source in from_ if source != UNSET and _place(source, index) is not None}

    def picture(self):
        """What a page draws: inputs, steps, and links between them, each with what became of it."""
        old = self._links(self.old, self.row_of_old) if self.old and self.whole else set()
        new = self._links(self.new, self.row_of_new) if self.new and self.whole else set()
        links = [{"from": s, "to": t, "name": name, "change": None if (s, t, name) in old & new else "added" if (s, t, name) in new else "removed"}
                 for s, t, name in old | new]
        links.sort(key=lambda k: (k["to"], str(k["from"]), k["name"]))
        used = {k["from"] for k in links if isinstance(k["from"], str)}
        inputs = []
        for flow, side in ((self.new, "new"), (self.old, "old")):
            if flow is None or not flow.whole:
                continue
            for name in ["in:" + n for n in flow.inputs] + sorted(used):
                if name not in [x["id"] for x in inputs]:
                    inputs.append({"id": name, "name": name.partition(":")[2], "kind": name.partition(":")[0]})
        had = {"in:" + n for n in self.old.inputs} if self.old and self.old.whole else set()
        has = {"in:" + n for n in self.new.inputs} if self.new and self.new.whole else set()
        for item in inputs:
            name = item["id"]
            here = name in has or any(k["from"] == name and k["change"] != "removed" for k in links)
            was = name in had or any(k["from"] == name and k["change"] != "added" for k in links)
            item["change"] = None if here and was else "added" if here else "removed"
            if self.new and self.new.whole and here:
                source = (item["kind"], item["name"])
                item["reaches"] = source in self.reached(self.new)
        rows = []
        for n, r in enumerate(self.rows):
            step, flow = (r["new"], self.new) if r["new"] is not None else (r["old"], self.old)
            i = flow.at[id(step.node)]
            depth, above = 0, step.parent
            while above is not None:
                depth, above = depth + 1, above.parent
            rows.append({"id": n, "text": step.text, "tag": step.tag, "line": r["new"].line if r["new"] is not None else None,
                         "oldLine": r["old"].line if r["old"] is not None else None, "endLine": r["new"].end_line if r["new"] is not None else None,
                         "change": r["change"], "depth": depth, "branch": step.branch or None,
                         "sets": list(dict.fromkeys(flow.sets.get(i, []) + flow.changes.get(i, []))) if flow.whole else [],
                         "gives": flow.whole and i in flow.outputs()})
            if r["change"] == "changed":
                rows[-1]["before"] = r["old"].text
        return {"inputs": inputs, "steps": rows, "links": links, "whole": self.whole}

    @staticmethod
    def reached(flow):
        return flow.reach(flow.outputs() + sorted(flow.decided()))

    def verify(self):
        """``(findings, checks)``. A finding: ``kind``, ``level``, ``text``, ``line``, ``row`` and the
        ``name`` it is about. ``checks``: what was looked at, with how much of it (``count``), for how
        much of it a finding speaks (``bad``), and what else is not so (``left``, the names): it was so
        before, or may be meant. Only where both are empty can it be said of all of it."""
        found = []
        if not self.whole or self.new is None:
            return found, []
        flow, old = self.new, self.old
        def say(level, kind, i, name, text):
            step = flow.steps[i] if i is not None else None
            found.append({"level": level, "kind": kind, "text": text, "name": name, "line": step.line if step else self.b.line,
                          "row": self.row_of_new[id(step)] if step else None})
        uncertain = flow.doubt | (old.doubt if old and old.whole else set())
        before = {(name, always) for _, name, always in old.unset()} if old else set()
        for i, name, always in flow.unset() if "set" not in flow.doubt else ():
            if (name, always) in before or (name, True) in before:
                continue
            say("wrong" if always else "look", "flow-unset", i, name, "`%s` is read here and nothing has set it yet" % name if always else
                "`%s` is read here, and on one way to this step nothing has set it%s" % (name, self._how(flow, i, name)))
        if "read" not in uncertain:
            self._unread(say)
        if "parts" not in uncertain:
            self._parts(say)
        if self.b.kind != "function":
            return found, []                    # the names of a module are held against the whole project instead
        gives = [s for s in flow.steps if isinstance(s.node, ast.Return) and s.node.value is not None and not flow._in_a_def(s)]
        gap, meant = flow.ends, _none_on_purpose(flow)
        if "back" not in uncertain and gives and gap and not meant and old is not None and old.whole and old.outputs() and not old.ends:
            say("look", "flow-gap", None, None, "there is a way through `%s` that gives nothing back now, and there was none before" % self.b.simple)
        checks = []

        def check(name, kind, count, not_so):
            told = [f["name"] for f in found if f["kind"] == kind]
            checks.append({"id": name, "count": count, "bad": len(told), "left": sorted({n for n in not_so if n not in told})})
        strict, loose = ({n for _, n, _ in flow.unset(all_of_them=k)} for k in (False, True))
        reads = [n for i, uses in flow.uses.items() if not flow._in_a_def(flow.steps[i]) for n in uses if n not in flow.loose]
        check("set", "flow-unset", len(reads), strict)
        if loose - strict and not checks[-1]["bad"]:        # the reader may know: neither said to hold nor not to
            checks.pop()
        results = flow.results()
        check("read", "flow-unread", len(results), [n for _, n in results & flow.unread()])
        if flow.outputs():
            inputs = [n for n in flow.inputs if n not in ("self", "cls") and n not in flow.loose]
            has = self.reached(flow)
            check("parts", "flow-input", len(inputs), [n for n in inputs if ("in", n) not in has])
        if gives and not meant:
            check("back", "flow-gap", len(gives), ["return"] if gap and not any(f["kind"] == "flow-gap" for f in found) else [])
        return found, [c for c in checks if c["id"] not in flow.skip]

    @staticmethod
    def _how(flow, i, name):
        """Why it can be unset, in a word: the step that sets it stands under a condition or in a loop."""
        for source in sorted(s for s in flow.uses[i][name] if isinstance(s, int)):
            for j, branch in sorted(flow.guards(source) - flow.guards(i), reverse=True):
                step = flow.steps[j]
                if step.tag in ("for", "while"):
                    return ": the loop in line %d may not run once" % step.line
                if step.tag == "try" or branch == "except":
                    return ": the `try` in line %d can fail first" % step.line
                if step.tag in ("if", "case", "match"):
                    return ": it is set only under the condition in line %d" % step.line
        return ""

    def _unread(self, say):
        if self.b.kind != "function":          # another file may read what a module sets
            return
        flow, old = self.new, self.old
        read_at_all = {name for uses in flow.uses.values() for name in uses}
        readers = old.readers() if old and old.whole else {}
        was_so = old.unread() if old and old.whole else set()
        now_read = flow.readers()
        for i, name in sorted(flow.unread()):
            if set(now_read.get((i, name), ())) - {i}:
                continue                                    # told at the line that counts on
            row = self.rows[self.row_of_new[id(flow.steps[i])]]
            node = flow.steps[i].node
            targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
            if not any(isinstance(t, ast.Name) for t in targets) or _placeholder(getattr(node, "value", None)):
                continue
            if row["old"] is None or old is None:
                if name in read_at_all and row["change"] == "added" and old is not None:
                    say("look", "flow-unread", i, name, "what this new step sets as `%s` is not read by any step after it" % name)
                continue
            before = (old.at[id(row["old"].node)], name)
            was = readers.get(before)
            if was and before not in was_so:
                there = [self.rows[self.row_of_old[id(old.steps[j])]] for j in sorted(set(was))]
                now = [r["new"] for r in there if r["new"] is not None]
                say("look", "flow-unread", i, name, "nothing reads this `%s` any more%s" % (name, (
                    ": `%s` takes it from elsewhere now" if name in flow.uses.get(flow.at[id(now[0].node)], {}) else
                    ": `%s` read it before and does not now") % _cut(now[0].text) if now else ": the step that read it is gone"))

    def _parts(self, say):
        """Arguments that had a part in what is given back, and have none now."""
        flow, old = self.new, self.old
        if old is None or not old.whole or self.b.kind != "function" or not old.outputs() or not flow.outputs():
            return
        both = [n for n in flow.inputs if n in old.inputs and n not in ("self", "cls")]
        had, has = self.reached(old), self.reached(flow)
        for name in both:
            if ("in", name) in had and ("in", name) not in has and name not in flow.loose:
                read = any(name in uses for uses in flow.uses.values())
                say("look", "flow-input", None, name, "`%s` had a part in what `%s` gives back and has none now%s" % (
                    name, self.b.simple, "" if read else ": nothing reads it"))


def _none_on_purpose(flow):
    return any(isinstance(s.node, ast.Return) and (s.node.value is None or isinstance(s.node.value, ast.Constant) and s.node.value.value is None)
               for s in flow.steps)


def _placeholder(node):
    """A first value that is there to be replaced: ``x = None``, ``x = []``."""
    return node is None or isinstance(node, ast.Constant) or isinstance(node, (ast.List, ast.Dict, ast.Set, ast.Tuple)) and not (
        getattr(node, "elts", None) or getattr(node, "keys", None)) or isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant)


def _cut(text, limit=60):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def gives(node):
    """What a function gives back, as far as its text says: the number of values when every ``return``
    is a tuple written out of one length, 0 when it never gives anything back, else None."""
    if isinstance(node, ast.AsyncFunctionDef) or any(
            isinstance(n, (ast.Yield, ast.YieldFrom)) for n in _walk_local(node.body)):
        return None
    back = [n for n in _walk_local(node.body) if isinstance(n, ast.Return)]
    values = [n.value for n in back if n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None)]
    if not values:
        last = node.body[-1]
        empty = isinstance(last, ast.Raise) or all(isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) for s in node.body)
        return None if empty else 0            # abstract, or a stub
    counts = {len(v.elts) if isinstance(v, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in v.elts) else None for v in values}
    return counts.pop() if len(counts) == 1 else None
