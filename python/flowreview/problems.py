"""What is demonstrably wrong with a program, told from its text alone.

Four things, each of which fails when the line is run: a file that does not parse, an
import of something the project does not have, a name that nothing defines, and a call
that does not fit the function of the project it calls.

The rule for everything here: say nothing where reading cannot settle it. A name bound
twice, a decorator that may change a signature, a star import from a library, a module
with ``__getattr__`` make the answer "cannot tell", and that is silence, not a finding.
Nothing is imported or executed.
"""

from __future__ import annotations

import ast
import os
import re
import symtable
import sys
from collections import Counter

from . import consts, dataflow
from .project import BUILTIN_NAMES, ImportBinding, Resolution, STDLIB, UNKNOWN, every, import_bindings

MODULE_NAMES = frozenset({
    "__file__", "__name__", "__doc__", "__package__", "__spec__", "__loader__", "__path__",
    "__builtins__", "__annotations__", "__dict__", "__class__", "__module__", "__qualname__",
    "__cached__", "__debug__", "__conditional_annotations__", "WindowsError",
    "get_ipython", "display", "reveal_type", "exit", "quit",
})
SAME_SIGNATURE = frozenset({
    "staticmethod", "classmethod", "functools.lru_cache", "lru_cache", "functools.cache", "cache",
    "abstractmethod", "abc.abstractmethod", "override", "typing.override",
    "contextmanager", "contextlib.contextmanager",
})
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = _FUNCTIONS + (ast.ClassDef, ast.Lambda)


def newer(error, line, version=sys.version_info):
    """Whether what this Python refuses is something a later one accepts."""
    return bool(
        (version < (3, 12) and ("f-string" in error or re.match(r"\s*(type\s+\w+\s*(=|\[)|(async\s+)?(def|class)\s+\w+\[)", line)))
        or (version < (3, 10) and re.match(r"\s*(match|case)\b.*:\s*(#.*)?$", line))
        or (version < (3, 11) and re.match(r"\s*except\s*\*", line))
        or (version < (3, 14) and ("multiple exception types must be parenthesized" in error or re.search(r"\bt[rR]?[\"']", line))))


def bindings(body):
    """(name -> how often it is bound, name -> its only import, names declared global) in the
    statements of one scope, without the scopes inside it. The targets of a comprehension
    count as bound here: that is too many, and errs to the side of silence."""
    count, imports, declared = Counter(), {}, set()
    queue = list(body)
    while queue:
        node = queue.pop()
        if isinstance(node, _FUNCTIONS + (ast.ClassDef,)):
            count[node.name] += 1
            queue.extend(node.decorator_list)
            continue
        if isinstance(node, ast.Lambda):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name != "*":
                    name = alias.asname or (alias.name.split(".")[0] if isinstance(node, ast.Import) else alias.name)
                    # "import a.b" and "import a.c" bind the same package
                    if not (isinstance(node, ast.Import) and not alias.asname and imports.get(name) == "package"):
                        count[name] += 1
                    imports[name] = "package" if isinstance(node, ast.Import) and not alias.asname else node
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            count[node.id] += 1
        elif isinstance(node, ast.ExceptHandler) and node.name:
            count[node.name] += 1
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            declared.update(node.names)
        else:
            for field in ("name", "rest"):                       # match patterns: `as x`, `*x`, `**x`
                value = getattr(node, field, None)
                if isinstance(value, str) and type(node).__name__.startswith("Match"):
                    count[value] += 1
        queue.extend(ast.iter_child_nodes(node))
    return count, imports, declared


def _now(stmt):
    """The parts of a statement that run where it stands: of a function its decorators and defaults."""
    if isinstance(stmt, _FUNCTIONS):
        return stmt.decorator_list + stmt.args.defaults + [d for d in stmt.args.kw_defaults if d]
    if isinstance(stmt, ast.ClassDef):
        return stmt.decorator_list + stmt.bases + [k.value for k in stmt.keywords] + [part for s in stmt.body for part in _now(s)]
    return [stmt]


def taken(body, lines=()):
    """``{name: its definitions}`` where one scope defines a function or class more than once and
    the last simply takes the place of the others. Two that are meant (a setter, an overload, a
    name bound again or used in between, a line marked `noqa`) are left out."""
    places = {}
    for i, stmt in enumerate(body):
        if isinstance(stmt, _FUNCTIONS + (ast.ClassDef,)):
            places.setdefault(stmt.name, []).append(i)
    twice = {name: at for name, at in places.items() if len(at) > 1}
    if not twice:
        return {}
    count, out = bindings(body)[0], {}
    for name, at in twice.items():
        found = [body[i] for i in at]
        between = [part for stmt in body[at[0] + 1:at[-1] + 1] for part in _now(stmt)]
        if count[name] == len(at) \
                and all((consts.dotted(d.func if isinstance(d, ast.Call) else d) or "?") in SAME_SIGNATURE for f in found for d in f.decorator_list) \
                and not any("noqa" in lines[f.lineno - 1] for f in found[1:] if f.lineno <= len(lines)) \
                and not any(isinstance(n, ast.Name) and n.id == name for part in between for n in every(part)):
            out[name] = found
    return out


def _catches(kind, *names):
    """Whether an ``except`` of this kind catches one of ``names`` (a bare one catches all)."""
    if kind is None:
        return True
    kinds = kind.elts if isinstance(kind, ast.Tuple) else [kind]
    return any((consts.dotted(k) or "").split(".")[-1] in names + ("Exception", "BaseException") for k in kinds)


class _Module:
    """What one module binds, for the questions asked here."""

    def __init__(self, mod):
        self.mod = mod
        self.count, self.imports, _ = bindings(mod.tree.body)
        self.dynamic = "__getattr__" in self.count
        self.sets_modules = False                    # it gives another module names nobody can read off
        self.last = self._last()
        self.globals = set()
        for node in mod.nodes:
            if isinstance(node, ast.Global):
                self.globals.update(node.names)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and (
                    node.func.id in ("exec", "globals") or (node.func.id == "vars" and not node.args)
                    or (node.func.id == "setattr" and node.args and self._a_module(node.args[0]))):
                self.dynamic = True
                self.sets_modules = self.sets_modules or node.func.id == "setattr"

    def _last(self):
        """The functions defined more than once of which whoever calls them gets the last: nothing
        that runs between the first and the last could have called one of this file."""
        body, out = self.mod.tree.body, set()
        for name, found in taken(body).items():
            if not all(isinstance(f, _FUNCTIONS) for f in found):
                continue
            between = body[body.index(found[0]) + 1:body.index(found[-1])]
            if all(self._elsewhere(call.func) and not any(isinstance(n, ast.Name) and self._own(n.id) for a in call.args + call.keywords for n in every(a))
                   for stmt in between for part in _now(stmt) for call in every(part) if isinstance(call, ast.Call)) \
                    and not any(not self._elsewhere(d) for stmt in between if isinstance(stmt, _FUNCTIONS + (ast.ClassDef,)) for d in stmt.decorator_list):
                out.add(name)
        return out

    def _own(self, name):
        return name in self.count and name not in self.imports

    def _elsewhere(self, func):
        """Whether what is called there is surely not of this file."""
        head = (consts.dotted(func.func if isinstance(func, ast.Call) else func) or "").split(".")[0]
        return bool(head) and (head in self.imports or head in BUILTIN_NAMES and head not in self.count)

    def _a_module(self, node):
        """Whether an expression may stand for a module: ``setattr`` on anything else gives no
        module a name."""
        if isinstance(node, ast.Name):
            return node.id in self.imports
        return any(isinstance(n, ast.Attribute) and n.attr == "modules" for n in every(node))


def _stored(mod):
    """The names of the attributes that some code assigns, itself or by ``setattr``."""
    out = set()
    for n in mod.nodes:
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store):
            out.add(n.attr)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "setattr":
            out.update(arg.value.split(".")[-1] for arg in n.args[:2] if isinstance(arg, ast.Constant) and isinstance(arg.value, str))
    return out


class Problems:
    """Reads a project (``Project`` or a version of one) for things that must fail."""

    def __init__(self, project, files, reordered=None):
        self.project = project
        self.reordered = reordered or {}             # key of a function -> its arguments by place, before
        self.files = files
        self._found = {}
        self._set_outside = None
        self.went = None                             # which file a module was before the change, when that is gone (changecheck.py)

    def read_too(self, files):
        """More files that may give modules other names (the notebooks), from here on."""
        self.files, self._set_outside = list(self.files) + list(files), None

    # -- what modules define ------------------------------------------------
    def module(self, mod):
        info = mod.known.get("binds")
        if info is None:
            info = mod.known["binds"] = _Module(mod)
        return info

    def set_outside(self, attr):
        """Whether an attribute of that name is assigned anywhere: ``module.x = 1`` gives a module an x."""
        if self._set_outside is None:
            self._set_outside = set()
            for mod in map(self.project.module, self.files):
                if mod.tree is None:
                    continue
                if "setattr" in mod.source and self.module(mod).sets_modules:
                    self._set_outside.add(None)
                if "stored" not in mod.known:
                    mod.known["stored"] = _stored(mod)
                self._set_outside |= mod.known["stored"]
        return None in self._set_outside or attr in self._set_outside

    def defines(self, mod, name, told=None):
        """True, False, or None when reading cannot tell. ``told``: what was found for the modules on the way."""
        told = {} if told is None else told
        told[mod.relpath] = None                             # until it is known: they import from each other
        told[mod.relpath] = self._defines(mod, name, told)
        return told[mod.relpath]

    def _defines(self, mod, name, told):
        if mod.error or mod.tree is None:
            return None
        info = self.module(mod)
        if name in info.count or name in info.globals or name in MODULE_NAMES:
            return True
        if info.dynamic:
            return None
        if self.beside(mod, name):
            return True
        unsure = False
        for star in mod.star_imports:
            target = star.module and self.project.find_module(star.module, mod)
            if not target:
                unsure = True
                continue
            found = told[target.relpath] if target.relpath in told else self.defines(target, name, told)
            if found:
                return None if name.startswith("_") else True
            unsure = unsure or found is None
        return None if unsure else False

    def find(self, dotted, importer):
        """Every file of the project that may be the module ``dotted`` as ``importer`` sees it."""
        key = (dotted, importer.relpath.rpartition("/")[0])
        if key not in self._found:
            self._found[key] = list(self.project.find_modules(dotted, importer))
        return self._found[key]

    def beside(self, mod, name):
        """A submodule of a package: a file or folder of that name beside its ``__init__``."""
        if not mod.is_package_init:
            return False
        folder = "/".join(mod.package_parts())
        return self.project.has_beside(folder, name)

    def own_package(self, dotted, importer):
        """The project's module for the longest start of ``dotted`` that is one, and the rest."""
        parts = dotted.split(".")
        for n in range(len(parts), 0, -1):
            found = self.find(".".join(parts[:n]), importer)
            if found:
                return found[0], parts[n:]
        return None, parts

    def depend_on(self, changed):
        """The files among ``self.files`` that a change of the files ``changed`` can break: they
        and whatever imports them, directly or through others. By name, which is too many."""
        def stem(rel):
            parts = rel[:-3].split("/")
            return parts[-2] if parts[-1] == "__init__" and len(parts) > 1 else parts[-1]
        def imports(rel, mod):
            found = set()
            for node in mod.nodes:
                if isinstance(node, ast.Import):
                    words = [w for a in node.names for w in a.name.split(".")]
                elif isinstance(node, ast.ImportFrom):
                    words = (node.module or "").split(".") + [a.name for a in node.names]
                    if node.level and not node.module:
                        words += rel.split("/")[-2:-1]
                else:
                    continue
                found.update(words)
            return found
        names = {}
        out, queue = set(changed) & set(self.files), [stem(rel) for rel in changed]
        seen = set(queue)
        while queue:
            word = queue.pop()
            for rel in self.files:
                if rel in out:
                    continue
                mod = self.project.module(rel)
                if word not in mod.source:                       # the cheap question first
                    continue
                if rel not in names:
                    names[rel] = imports(rel, mod)
                if word in names[rel]:
                    out.add(rel)
                    if stem(rel) not in seen:
                        seen.add(stem(rel))
                        queue.append(stem(rel))
        return sorted(out)

    # -- the pass ------------------------------------------------------------
    def of(self, rel):
        """The problems of one file: dicts with kind, line, name, text and the scope they are in."""
        mod = self.project.module(rel)
        if mod.error:
            line = mod.error_line or 1
            told = {"kind": "syntax", "file": rel, "line": line, "scope": None, "name": "",
                    "text": "Python %d.%d cannot read the file: %s" % (sys.version_info[0], sys.version_info[1], mod.error)}
            if not mod.error.startswith("syntax error:"):
                told["kind"] = "unread"
            elif newer(mod.error, mod.lines[line - 1] if line <= len(mod.lines) else ""):
                told.update(kind="unread", text=told["text"] + ". A newer Python may: run this check with the one the project uses")
            return [told]
        try:
            table = symtable.symtable(mod.source, rel, "exec")
        except SyntaxError as exc:
            return [{"kind": "syntax", "file": rel, "line": exc.lineno or 1, "scope": None, "name": "",
                     "text": "Python refuses the file: %s" % exc.msg}]
        except (ValueError, RecursionError, MemoryError):
            return []
        out = []
        self._names(mod, table, out)
        _Walk(self, mod, out).run()
        return out

    def _names(self, mod, table, out):
        info = self.module(mod)
        if info.dynamic or self.defines(mod, "a name that no module has") is None:
            return                                               # exec, or a star import of a library
        known = set(info.count) | info.globals | MODULE_NAMES | BUILTIN_NAMES
        tables, missing = [table], {}
        while tables:
            part = tables.pop()
            tables.extend(part.get_children())
            for sym in part.get_symbols():
                name = sym.get_name()
                if not sym.is_referenced() or name in known or (name.startswith("_") and "__" in name[1:]):
                    continue
                if part.get_type() == "module":
                    loose = not (sym.is_assigned() or sym.is_imported() or sym.is_namespace())
                else:
                    # the names of a function that is called `top` are said to be global and local (Python 3.9 to 3.12)
                    loose = sym.is_global() and not sym.is_local()
                if loose and self.defines(mod, name) is False:
                    missing.setdefault(name, set()).add((part.get_type(), part.get_name(), part.get_lineno()))
        if not missing:
            return
        notes, guarded = _annotations(mod), _guarded(mod) | _typing_only(mod)
        by_name, scopes = {}, {}
        for n in mod.nodes:
            if isinstance(n, ast.Name) and n.id in missing and isinstance(n.ctx, ast.Load) \
                    and id(n) not in notes and id(n) not in guarded:
                by_name.setdefault(n.id, []).append(n)
            if isinstance(n, _SCOPES):
                scopes[(getattr(n, "name", "lambda"), n.lineno)] = n.end_lineno
        for name, where in missing.items():
            uses = by_name.get(name, [])
            spans = [] if any(kind == "module" for kind, _, _ in where) else [
                (line, scopes[key, line]) for _, key, line in where if (key, line) in scopes]
            if spans:
                uses = [u for u in uses if any(a <= u.lineno <= b for a, b in spans)]
            seen = set()
            for use in sorted(uses, key=lambda n: (n.lineno, n.col_offset)):
                scope = enclosing(mod, use.lineno)
                if scope not in seen:
                    seen.add(scope)
                    out.append({"kind": "name", "file": mod.relpath, "line": use.lineno, "scope": scope, "name": name,
                                "text": "nothing defines `%s`: no import, no assignment, not part of Python" % name})


def enclosing(mod, line):
    """Qualified name of the function or method a line is in, or None at module level."""
    best = None
    for info in mod.functions.values():
        if info.line <= line <= info.end_line and (best is None or info.line >= best.line):
            best = info
    return best.qualname if best else None


def _annotations(mod):
    """Ids of the nodes inside type notes: whether they are evaluated depends on the version."""
    out = set()
    for node in mod.nodes:
        for note in (getattr(node, "annotation", None), getattr(node, "returns", None)):
            if isinstance(note, ast.AST):
                out.update(id(n) for n in every(note))
    return out


#: what a test says to wait for an error, and what lets one pass
_WAITS = frozenset({"raises", "assertRaises", "assertRaisesRegex", "assertRaisesRegexp", "assertRaisesMessage", "suppress", "RaisesExc", "RaisesGroup"})


def _guarded(mod, names=("NameError",)):
    """The nodes at which an error of one of these names stops nothing: it is caught, or waited for."""
    def waits(call):
        if not isinstance(call, ast.Call) or (consts.dotted(call.func) or "").split(".")[-1] not in _WAITS:
            return False
        given = [k.value for k in call.keywords if k.arg == "expected_exception"] + call.args
        return not given or any(_catches(kind, *names) for kind in given)

    out = set()
    for node in mod.nodes:
        inside = ()
        if isinstance(node, ast.Try) and any(_catches(h.type, *names) for h in node.handlers):
            inside = node.body
        elif isinstance(node, (ast.With, ast.AsyncWith)) and any(waits(item.context_expr) for item in node.items):
            inside = node.body
        elif waits(node):                       # `pytest.raises(TypeError, lambda: f(1, 2))`
            inside = node.args[1:]
        for part in inside:
            out.update(id(n) for n in every(part))
    return out


def _typing_only(mod):
    names = {"TYPE_CHECKING"} | {name for name, imp in mod.imports.items()
                                 if imp.module == "typing" and imp.name == "TYPE_CHECKING"}
    out = set()
    for node in mod.nodes:
        if not isinstance(node, ast.If):
            continue
        if any((consts.dotted(x) or "").split(".")[-1] in names for x in every(node.test)):
            negated = isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not)
            for stmt in node.orelse if negated else node.body:
                out.update(id(n) for n in every(stmt))
    return out


class _Walk:
    """Imports, attributes of modules and calls, with the names each scope hides."""

    def __init__(self, problems, mod, out):
        self.p, self.mod, self.out = problems, mod, out
        self.project = problems.project
        self.guarded = _guarded(mod, ("ImportError", "ModuleNotFoundError"))
        # A conditional import may depend on the platform or an optional package.
        self.guarded.update(id(n) for branch in mod.nodes if isinstance(branch, ast.If)
                            for n in every(branch) if isinstance(n, (ast.Import, ast.ImportFrom)))
        self.notes = _annotations(mod) | _typing_only(mod)
        self.caught_calls = _guarded(mod, ("TypeError",))
        self.caught_attrs = _guarded(mod, ("AttributeError",))
        self.reported = set()

    def run(self):
        for stmt in self.mod.tree.body:
            self.visit(stmt, {}, None)

    def say(self, kind, node, name, text):
        if (kind, node.lineno, name) not in self.reported:
            self.reported.add((kind, node.lineno, name))
            self.out.append({"kind": kind, "file": self.mod.relpath, "line": node.lineno,
                             "scope": enclosing(self.mod, node.lineno), "name": name, "text": text})

    def visit(self, node, local, cls, outer=None):
        if id(node) in self.notes:
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            local = dict(local)
            for gen in node.generators:
                local.update((n.id, UNKNOWN) for n in every(gen.target) if isinstance(n, ast.Name))
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if id(node) not in self.guarded:
                self.imported(node)
            return
        if isinstance(node, _FUNCTIONS + (ast.Lambda,)):
            for part in getattr(node, "decorator_list", []) + node.args.defaults + [d for d in node.args.kw_defaults if d]:
                self.visit(part, local, cls)
            body = node.body if isinstance(node.body, list) else [node.body]
            inner = dict(local if outer is None else outer)
            inner.update(self.scope(node, body))
            for sub in body:
                self.visit(sub, inner, cls)
            return
        if isinstance(node, ast.ClassDef):
            for part in node.decorator_list + node.bases + [k.value for k in node.keywords]:
                self.visit(part, local, cls)
            count, _, _ = bindings(node.body)
            inside = dict(local)
            inside.update((name, UNKNOWN) for name in count)     # seen by the class body, not by its methods
            for sub in node.body:
                self.visit(sub, inside, node, local)
            return
        if isinstance(node, ast.Call) and id(node) not in self.caught_calls:
            self.call(node, local)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and len(node.targets) == 1 \
                and isinstance(node.targets[0], (ast.Tuple, ast.List)) and id(node.value) not in self.caught_calls:
            self.unpacked(node, local)
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) and id(node) not in self.caught_attrs:
            self.attribute(node, local)
        for sub in ast.iter_child_nodes(node):
            self.visit(sub, local, cls)

    def scope(self, node, body):
        """The names this function has of its own: an import it makes once, or "unknown"."""
        count, imports, declared = bindings(body)
        out = {name: UNKNOWN for name in count}
        args = node.args
        parameters = {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg] if a}
        out.update((name, UNKNOWN) for name in parameters)
        pkg = self.mod.package_parts()
        for name, stmt in imports.items():
            if count[name] == 1 and name not in parameters and isinstance(stmt, ast.stmt):
                out[name] = dict(import_bindings(stmt, pkg)).get(name, UNKNOWN)
        for name in declared:
            out[name] = UNKNOWN
        return out

    # -- imports ---------------------------------------------------------------
    def lost(self, node, dotted):
        """True, and said so, when the module was a file of the project before the change and is none now."""
        was = self.p.went(dotted, self.mod) if self.p.went else None
        if not was or self.p.find(dotted, self.mod):
            return False
        file, now = was
        sure = isinstance(node, ast.ImportFrom) and node.level   # by a dot, from the folder it is in: that is no library
        self.say("import" if sure else "import-gone", node, dotted, "`%s` is imported from %s, and that file is %s: this fails%s" % (
            dotted, file, "called %s now" % now if now else "gone", "" if sure else ", unless an installed library has the same name"))
        return True

    def imported(self, node):
        if isinstance(node, ast.Import):
            for alias in node.names:
                self.module_there(node, alias.name)
            return
        for name, binding in import_bindings(node, self.mod.package_parts()):
            if binding.module is None or not binding.module:
                continue
            found = self.p.find(binding.module, self.mod)
            if not found:
                inside = binding.module + "." + (binding.name or "")     # of a folder without `__init__`
                if self.p.find(inside, self.mod) or self.lost(node, inside):
                    continue
                if not self.module_there(node, binding.module):
                    return
                continue
            target = found[0]
            if name == "*" or self.other_module(binding.module, target):
                continue
            if all(self.p.defines(one, binding.name) is False for one in found) and not self.p.set_outside(binding.name):
                self.say("import", node, binding.name, "`%s` is imported from %s, which does not define it"
                         % (binding.name, target.relpath))

    def other_module(self, dotted, target):
        """Whether the name may also mean something that is not this file: a module of Python,
        or a file found only beside the importer, where a library may be meant."""
        head = dotted.split(".")[0]
        return head in STDLIB or ("." not in dotted and "/" in target.relpath
                                  and not self.project.at_root(target.relpath)
                                  and target.relpath.rsplit("/", 1)[0] != self.mod.relpath.rpartition("/")[0])

    def module_there(self, node, dotted):
        """False, and said so, when a package of the project has no such module."""
        mod, rest = self.p.own_package(dotted, self.mod)
        if dotted.split(".")[0] in STDLIB:
            return True
        if mod is None:
            return not self.lost(node, dotted)
        if not rest:
            return True
        if mod.error or not mod.is_package_init or self.p.module(mod).dynamic or self.p.beside(mod, rest[0]):
            return True
        if isinstance(node, ast.ImportFrom) or len(rest) >= 1:
            self.say("import", node, dotted, "the project has no module `%s` (%s has no `%s`)"
                     % (dotted, "/".join(mod.package_parts()) or ".", rest[0]))
            return False
        return True

    # -- names of modules ---------------------------------------------------------
    def resolve(self, dotted, local):
        """The resolution of a dotted name, UNKNOWN wherever a name on the way is bound twice."""
        head, *rest = dotted.split(".")
        if head in local:
            res = local[head]
            if isinstance(res, ImportBinding):
                res = self.bound(self.mod, res)
        else:
            res = self.unique(self.mod, head)
        for i, attr in enumerate(rest):
            if res.kind == "module":
                nxt = self.unique(res.module, attr)
                if nxt.kind == "unknown":
                    return nxt, res, attr
                res = nxt
            elif res.kind == "class":
                # A class attribute can hide an inherited method, or replace one defined here.
                count = bindings(res.info.node.body)[0]
                if res.info.node.decorator_list or count[attr] != 1 or attr not in res.info.methods:
                    return UNKNOWN, None, None
                return self.project.resolve_attr(res, attr) if i == len(rest) - 1 else UNKNOWN, None, None
            else:
                return UNKNOWN, None, None
        return res, None, None

    def unique(self, mod, name, depth=0):
        if mod.error or mod.tree is None or depth > 8:
            return UNKNOWN
        info = self.p.module(mod)
        if mod.star_imports and (len(mod.star_imports) > 1 or name in info.count):
            return UNKNOWN
        if info.count.get(name, 0) > 1 and name not in info.last or name in info.globals:
            return UNKNOWN
        res = self.bound(mod, mod.imports[name]) if name in mod.imports else self.project.resolve_in_module(mod, name)
        if res.kind in ("function", "class") and res.module is not mod:
            there = self.p.module(res.module)
            head = res.name.split(".")[0]
            if there.count.get(head, 0) > 1 and head not in there.last or head in there.globals:
                return UNKNOWN
        return res

    def bound(self, mod, binding):
        """What an import stands for, unless two files of the project could be meant."""
        if binding.module and len(self.p.find(binding.module, mod)) > 1:
            return UNKNOWN
        return self.project.resolve_binding(mod, binding)

    def attribute(self, node, local):
        dotted = consts.dotted(node)
        if not dotted:
            return
        res, holder, attr = self.resolve(dotted, local) if "." in dotted else (UNKNOWN, None, None)
        if holder is None or attr is None or (attr.startswith("__") and attr.endswith("__")):
            return
        if holder.module.relpath.split("/")[-1][:-3] in STDLIB and "/" not in holder.module.relpath:
            return
        if self.p.defines(holder.module, attr) is False and not self.p.set_outside(attr):
            self.say("attribute", node, attr, "%s does not define `%s`" % (holder.module.relpath, attr))

    # -- calls -----------------------------------------------------------------------
    def call(self, node, local):
        dotted = consts.dotted(node.func)
        if not dotted:
            return
        res, _, _ = self.resolve(dotted, local)
        if not isinstance(res, Resolution) or res.kind not in ("function", "class"):
            return
        name = dotted
        if self.p.set_outside(res.name.split(".")[-1]):
            return
        if res.kind == "class":
            func, bound = self.constructor(res.info)
            if func is None:
                if bound and (node.args or node.keywords):
                    self.say("call", node, dotted, "`%s` takes no arguments: %s has no `__init__`"
                             % (_short(node), res.name))
                return
        else:
            func, bound = res.info, False
            if func.is_method:
                bound = "classmethod" in func.decorators
        if any(d.split("(")[0] not in SAME_SIGNATURE or d.split("(")[0].split(".")[0] in func.module.functions
               for d in func.decorators):
            return
        self.shift(func, node, dotted, bound)
        why = misfit(func.node.args, node, bound)
        if why:
            self.say("call", node, name, "`%s` does not fit %s:%d: %s. It takes (%s)"
                     % (_short(node), func.module.relpath, func.node.lineno, why, _takes(func.node.args, bound)))

    def unpacked(self, node, local):
        """``a, b = f()``: as many names as every `return` of `f` gives values."""
        names, dotted = node.targets[0].elts, consts.dotted(node.value.func)
        res = self.resolve(dotted, local)[0] if dotted and not any(isinstance(n, ast.Starred) for n in names) else None
        if not isinstance(res, Resolution) or res.kind != "function" or res.info.decorators or res.info.is_method \
                or self.p.set_outside(res.name.split(".")[-1]):
            return
        count, func = dataflow.gives(res.info.node), res.info
        if count is not None and count != len(names):
            self.say("unpack", node, dotted, "`%s` takes %d value%s, and %s:%d gives %s back" % (
                _short(node), len(names), "" if len(names) == 1 else "s", func.module.relpath, func.node.lineno, count or "nothing"))

    def shift(self, func, node, dotted, bound):
        """A value given by place that lands in another argument than it was written for."""
        old = self.p.reordered.get(func.key)
        if old is None or any(isinstance(a, ast.Starred) for a in node.args):
            return
        new = [a.arg for a in func.node.args.posonlyargs + func.node.args.args]
        old, new = (old[1:], new[1:]) if bound else (old, new)
        moved = [(a, new[i]) for i, a in enumerate(old[:len(node.args)]) if i < len(new) and new[i] != a and a in new]
        if moved:
            self.say("shift", node, dotted, "`%s` gives by place, and the order is another one now: what was `%s` is taken as `%s`"
                     % (_short(node), moved[0][0], moved[0][1]))

    def constructor(self, cls, depth=0):
        """(its ``__init__`` or None, whether that is all there is to know)."""
        node = cls.node
        count = bindings(node.body)[0]
        if node.decorator_list or node.keywords or "__new__" in count or depth > 8 or \
                count["__init__"] != int("__init__" in cls.methods):
            return None, False
        if len(node.bases) > 1 or self.p.set_outside("__init__") or self.p.set_outside("__new__"):
            return None, False
        if self.p.module(cls.module).count.get(cls.name, 0) > 1:
            return None, False
        if "__init__" in cls.methods:
            inits = [s for s in every(node) if isinstance(s, _FUNCTIONS) and s.name == "__init__"]
            return (cls.methods["__init__"], True) if len(inits) == 1 else (None, False)
        for base in cls.bases:
            if base == "object":
                continue
            res = self.project.resolve_dotted(cls.module, base) if base else UNKNOWN
            if res.kind != "class":
                return None, False
            func, sure = self.constructor(res.info, depth + 1)
            if func is not None or not sure:
                return func, sure
        return None, True


def _short(node, limit=90):
    text = " ".join(ast.unparse(node).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _takes(args, bound):
    copy = ast.arguments(posonlyargs=list(args.posonlyargs), args=list(args.args), vararg=args.vararg,
                         kwonlyargs=args.kwonlyargs, kw_defaults=args.kw_defaults, kwarg=args.kwarg,
                         defaults=args.defaults)
    if bound:
        (copy.posonlyargs or copy.args or [None]).pop(0)
        keep = len(copy.posonlyargs) + len(copy.args)
        copy.defaults = copy.defaults[-keep:] if keep else []
    text = re.sub(r"\s+", " ", ast.unparse(copy))
    return text if len(text) <= 160 else text[:159] + "…"


def misfit(args, call, bound=False):
    """Why a call cannot be bound to a signature, or None."""
    positional = [a.arg for a in args.posonlyargs + args.args]
    only_place = {a.arg for a in args.posonlyargs}
    required = positional[:len(positional) - len(args.defaults)] if args.defaults else list(positional)
    if bound and positional:
        required = [r for r in required if r != positional[0]]
        positional = positional[1:]
    needed_names = [a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None]
    names = {a.arg for a in args.kwonlyargs}
    spread = any(isinstance(a, ast.Starred) for a in call.args)
    open_names = any(k.arg is None for k in call.keywords)
    given = [k.arg for k in call.keywords if k.arg]
    if not args.kwarg:
        for name in given:
            if name not in names and (name not in positional or name in only_place):
                return "it has no parameter `%s`" % name
    if spread:
        return None
    count = len(call.args)
    if count > len(positional) and not args.vararg:
        return "%d values are given by position and it takes %s" % (count, len(positional) or "none")
    taken = positional[:count]
    for name in given:
        if name in taken and name not in only_place:
            return "`%s` is given twice" % name
    if open_names:
        return None
    lacking = [n for n in required if n not in taken and (n not in given or n in only_place)] + \
              [n for n in needed_names if n not in given]
    if lacking:
        return "nothing is given for `%s`" % "`, `".join(lacking)
    return None
