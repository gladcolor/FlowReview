"""The quick check of a change: what a Git diff did to the program, told by rules.

It starts from the change, whoever made it, and needs no request, no graph and no run.
Both versions are read, function by function, and the answer has three layers:

- **wrong**: what must fail when it is run (``problems.py``), and was not so before;
- **look**: what a person would want to see first in a change they did not write:
  a value, a condition or a test that is another one now, an error that is swallowed, a
  function that only pretends, numbers drawn at random, an argument nothing reads;
- **unseen**: what reading could not judge.

On top stands one of three verdicts. ``fails``: something is demonstrably wrong.
``holds``: the program is the same, or every changed step was seen to run on the code as
it is, and nothing speaks against it. ``unknown``: everything between, with what is
missing. No finding is a guess of a model, and nothing here runs the project or writes.
"""

from __future__ import annotations

import ast
import bisect
import os
import re
from collections import Counter

from . import account, answers, chinese, consts, dataflow, notebooks, outcome, problems, reportcheck, runs, taskcheck, tested, veil
from . import steps as code
from .analyzer import (BENIGN_DECORATORS, COMMON_METHOD_NAMES, DYNAMIC_EXTERNAL, ENV_CALLS, IO_METHOD_WRITE,
                       IO_WRITE)
from .project import STDLIB, every
from .scan import _Scan, _console_scripts
from .versions import Folder, pair

TEST_FILE = outcome.TESTS
DOCUMENT = re.compile(r"\.(md|rst|txt|pdf|docx?|pptx|png|jpe?g|gif|svg|webp|drawio|bib|tex)$|(^|/)(licen[cs]e|copying|"
                      r"authors|notice|changelog|\.git(ignore|attributes|keep)|\.editorconfig)[^/]*$", re.I)
# a text file, and no document: another version of a library can make another program of the same code
LIBRARIES = re.compile(r"(requirements|constraints)[^/]*(/.*)?\.txt$|(^|/)cmakelists\.txt$", re.I)
NAMES_OF = {"cv2": "opencv", "PIL": "pillow", "sklearn": "scikit-learn", "skimage": "scikit-image", "yaml": "pyyaml",
            "bs4": "beautifulsoup4", "dateutil": "python-dateutil", "osgeo": "gdal", "fitz": "pymupdf", "attr": "attrs",
            "dotenv": "python-dotenv", "serial": "pyserial", "docx": "python-docx", "Crypto": "pycryptodome",
            "win32com": "pywin32", "OpenSSL": "pyopenssl", "google": "google", "mpl_toolkits": "matplotlib"}
NETWORK = re.compile(r"^(requests|httpx|aiohttp|socket|ftplib|smtplib|paramiko|boto3|openai|anthropic|websockets?)\.|"
                     r"^urllib\.request\.|^http\.client\.")
PROCESS = re.compile(r"^subprocess\.(run|Popen|call|check_call|check_output)$|^os\.(system|popen|exec\w+|spawn\w+|startfile)$")
DELETES = frozenset({"shutil.rmtree", "os.remove", "os.unlink", "os.rmdir", "os.removedirs"})
RANDOM = re.compile(r"^(random|numpy\.random|cupy\.random|torch\.(rand|randn|randint|randperm|normal|bernoulli"
                    r"|multinomial|rand_like|randn_like)$|tensorflow\.random)(\.|$)")
SEEDING = re.compile(r"(^|\.)(seed|manual_seed|default_rng|RandomState|Random|SeedSequence|Generator|getstate|setstate"
                     r"|get_state|set_state|PCG64|MT19937|Philox)$")
PLACEHOLDER = re.compile(
    r"\b(TODO|FIXME|XXX|HACK)\b|(?i:^\W*placeholder\b|\b(placeholders? (until|for now|implementation|logic|code|function|results?|data)"
    r"|not (yet )?implemented|unimplemented|hard-?coded for now|for now|simplified (version|implementation)|in (a )?(real|production|actual) "
    r"(implementation|code|system|app\w*|scenario)|(replace|swap) (this|it) (with|by)|(fake|mock(ed)?|dummy|made[- ]up)"
    r" (data|values?|results?|numbers?|response))\b)"
    r"|占位(符|用)?|待实现|待完成|待补充?|尚?未实现|暂时(用|返回|写|先|不)|简化(版|处理|实现)|(模拟|虚拟|假|伪造)(的)?(数据|结果|返回)")
MACHINE_PATH = re.compile(r"^[A-Za-z]:[\\/]\w|^/(home|Users)/\w|^\\\\\w")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)

LEVELS = ("wrong", "look", "unseen")
ORDER = ("syntax", "shift", "import", "name", "attribute", "call", "unpack", "flow-unset", "run-fails", "tests-fail", "tests-fail-anew", "tests-unsteady", "tests-failed-before", "kept-fails", "other-answer",
         "asked-not-to", "asked-missing", "asked-beyond", "asked-untouched", "asked-value", "asked-same", "asked-unread",
         "result-empty", "report-value", "report-claim", "report-path", "report-name", "report-tests", "report-same", "report-unsaid",
         "import-gone", "flow-input", "flow-back", "flow-key", "flow-gap", "flow-unread",
         "defined-twice", "test-replaced", "test-removed", "test-skipped", "test-fewer", "test-hidden", "test-empty", "test-expectation", "stub", "placeholder", "random",
         "hidden-error", "guard", "condition", "value", "signature", "effect", "machine-path", "import-swapped", "library",
         "unused-argument", "unused-value", "unreachable", "unused-function",
         "unread", "away", "report-number", "dynamic", "base-unread", "other-files", "outside", "truncated",
         "tests-cut", "tests-changed", "not-run")


WEAKER = {"test-removed": "gone", "test-fewer": "checks less", "test-skipped": "skipped", "test-hidden": "fails without a word",
          "test-expectation": "expects something else", "test-empty": "checks nothing", "test-replaced": "one of the same name is not run any more"}


def _set_in(a, b, item):
    """The names that the changed steps of a module or a class set."""
    old, new = ({s[side] for s in item["steps"] if s[side]} for side in ("oldLine", "line"))
    for unit, lines in ((a, old), (b, new)):
        for step in unit.steps if unit is not None else ():
            if step.line in lines or a is None or b is None:
                for part in step.parts:
                    for sub in every(part) if isinstance(part, ast.AST) else ():
                        if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
                            yield sub.id


def _of_a_store(path, root, store):
    """A record of this tool, not a part of the program."""
    if ".flowreview" in path.split("/")[:-1]:
        return True
    return store is not None and os.path.normcase(os.path.join(root, path.replace("/", os.sep))).startswith(
        os.path.normcase(store.dir) + os.sep)


def is_test(rel):
    return bool(TEST_FILE.search(rel))


# -- the parts of a file ------------------------------------------------------

class Unit:
    """One function or method, the body of one class, or the code of a module outside both."""

    __slots__ = ("key", "rel", "name", "kind", "node", "body", "mod", "line", "end_line", "steps", "signature", "cls")

    def __init__(self, mod, name, kind, node, body, cls=None):
        self.mod, self.rel, self.name, self.kind, self.node, self.body, self.cls = \
            mod, mod.relpath, name, kind, node, body, cls
        self.key = "%s::%s" % (self.rel, name) if name else self.rel
        decorators = getattr(node, "decorator_list", [])
        self.line = min([node.lineno] + [d.lineno for d in decorators]) if name else 1
        self.end_line = node.end_lineno if name else len(mod.lines)
        self.steps = code.steps([s for s in body if kind != "module" or not isinstance(s, (ast.Import, ast.ImportFrom))],
                                class_level=kind == "class")
        if kind == "function":
            self.signature = _signature(node)
        elif kind == "class":
            self.signature = [("base", code.form(b), code._said(b)) for b in node.bases + node.keywords]
        else:
            self.signature = []
        self.signature += [("decorator", "@" + code.form(d), "@" + code._said(d)) for d in decorators]

    @property
    def simple(self):
        return (self.name or "").split(".")[-1]

    def same_code(self, other):
        return ([s[1] for s in self.signature] == [s[1] for s in other.signature]
                and [(s.code, s.branch) for s in self.steps] == [(s.code, s.branch) for s in other.steps]
                and not code.compare(other.steps, self.steps))

    def print(self):
        """What makes it this function whatever it is called."""
        return (self.kind, tuple(s[1] for s in self.signature), tuple((s.code, s.branch) for s in self.steps))

    @property
    def is_test(self):
        return is_test(self.rel)

    @property
    def is_a_test(self):
        return self.kind == "function" and self.is_test and self.simple.startswith("test")


def _signature(node):
    args, out = node.args, []
    places = args.posonlyargs + args.args
    defaults = [None] * (len(places) - len(args.defaults)) + list(args.defaults)
    for arg, default in list(zip(places, defaults)) + list(zip(args.kwonlyargs, args.kw_defaults)):
        text = arg.arg + ("=" + code._said(default) if default is not None else "")
        kind = "keyword" if arg in args.kwonlyargs else "posonly" if arg in args.posonlyargs else "place"
        if args.posonlyargs and arg is args.posonlyargs[-1]:
            text += ", /"
        out.append((arg.arg, kind + " " + arg.arg + ("=" + code.form(default) if default is not None else ""), text))
    for star, arg in (("*", args.vararg), ("**", args.kwarg)):
        if arg:
            out.append((star + arg.arg, star + arg.arg, star + arg.arg))
    if isinstance(node, ast.AsyncFunctionDef):
        out.append(("async", "async", "async"))
    return out


def units(mod):
    """``{key: Unit}`` of a module that parses."""
    out = {}

    def keep(unit):
        base, n = unit.key, 2
        while unit.key in out:                     # a function defined twice: both are looked at
            unit.key = "%s#%d" % (base, n)
            n += 1
        out[unit.key] = unit

    def inside(body, prefix, cls):
        rest = []
        for stmt in body:
            if isinstance(stmt, _FUNCTIONS):
                keep(Unit(mod, prefix + stmt.name, "function", stmt, stmt.body, cls))
            elif isinstance(stmt, ast.ClassDef):
                left = inside(stmt.body, prefix + stmt.name + ".", stmt)
                keep(Unit(mod, prefix + stmt.name, "class", stmt, left, cls))
            else:
                rest.append(stmt)
        return rest
    rest = inside(mod.tree.body, "", None)
    keep(Unit(mod, None, "module", mod.tree, rest))
    return out


# -- which function became which ----------------------------------------------------

def _order(tree, renames):
    """Where definitions and imports run among other statements. A default reads its value here."""
    def block(body):
        out = []
        for stmt in body:
            if isinstance(stmt, _FUNCTIONS + (ast.ClassDef,)):
                out.append((renames.get(stmt.name, stmt.name), block(stmt.body) if isinstance(stmt, ast.ClassDef) else None))
            elif isinstance(stmt, ast.ImportFrom):
                names = sorted((renames.get(a.name, a.name), a.asname or "") for a in stmt.names)
                out.append((stmt.level, stmt.module, names))
            elif isinstance(stmt, ast.Import):
                out.append(code.form(stmt))
            elif not code._nothing(stmt) and not (isinstance(stmt, ast.AnnAssign) and stmt.value is None):
                out.append(None)
        return out if any(x is not None for x in out) else []
    return block(tree.body)


def _match(old, new, renamed):
    """Pairs of units, (before or None, after or None). ``renamed``: new path -> old path."""
    left, right = dict(old), dict(new)
    out = []
    for key in list(right):
        rel, _, name = key.partition("::")
        was = renamed.get(rel, rel) + ("::" + name if name else "")
        if was in left and left[was].kind == right[key].kind:
            out.append((left.pop(was), right.pop(key)))

    def take(a, b):
        out.append((left.pop(a.key), right.pop(b.key)))

    def movable(unit):
        return unit.kind == "function"

    # the same code under another name or in another file
    prints = {}
    for unit in left.values():
        if movable(unit):
            prints.setdefault(unit.print(), []).append(unit)
    for unit in [u for u in right.values() if movable(u)]:
        same = [u for u in prints.get(unit.print(), ()) if u.key in left]
        near = [u for u in same if u.simple == unit.simple] or \
               [u for u in same if len(unit.steps) > 1 or u.rel == unit.rel and unit.steps]
        if len(near) == 1:
            take(near[0], unit)
    # the same name in another file, or the same place under another name, and edited
    for unit in [u for u in right.values() if movable(u)]:
        named = [u for u in left.values() if movable(u) and u.simple == unit.simple and not u.simple.startswith("__")]
        if len(named) == 1 and _alike(named[0], unit) >= 0.4:
            take(named[0], unit)
    for unit in [u for u in right.values() if movable(u) and len(u.steps) >= 3]:
        close = sorted(((_alike(u, unit), u.key, u) for u in left.values()
                        if movable(u) and u.rel == renamed.get(unit.rel, unit.rel)), reverse=True)
        if close and close[0][0] >= 0.6 and (len(close) == 1 or close[1][0] < close[0][0]):
            take(close[0][2], unit)
    out.extend((u, None) for u in left.values())
    out.extend((None, u) for u in right.values())
    return out


_NAMED = re.compile(r"\b(id|attr)='(\w+)'")


def _renames(pairs):
    """``{old name: new name}`` of what is now called something else, where the old name is gone
    and the new one was not there: a caller that follows the rename does what it did."""
    was = Counter(a.simple for a, _b in pairs if a is not None and a.kind != "module")
    now = Counter(b.simple for _a, b in pairs if b is not None and b.kind != "module")
    return {a.simple: b.simple for a, b in pairs if a is not None and b is not None and a.simple != b.simple
            and was[a.simple] == 1 and now[b.simple] == 1 and not now[a.simple] and not was[b.simple]}


def _alike(a, b):
    from difflib import SequenceMatcher
    return SequenceMatcher(None, [s.code for s in a.steps], [s.code for s in b.steps], autojunk=False).ratio()


# -- facts of a function ---------------------------------------------------------------

def _resolve(unit, name, project, local):
    res = project.resolve_dotted(unit.mod, name, local=local)
    if res.kind == "external":
        return res.dotted
    if res.kind == "unknown" and "." not in name and name not in unit.mod.constants:
        return name if name in ("open", "eval", "exec", "__import__") else None
    return None


def _open_mode(call, first):
    mode = next((k.value for k in call.keywords if k.arg == "mode"), call.args[first] if len(call.args) > first else None)
    return mode.value if isinstance(mode, ast.Constant) and isinstance(mode.value, str) else ""


def _quiet(handler):
    """An ``except`` that takes every error and does not raise it again."""
    names = [] if handler.type is None else [consts.dotted(t) or "" for t in (
        handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type])]
    broad = handler.type is None or any(n.split(".")[-1] in ("Exception", "BaseException") for n in names)
    if not broad:
        return False
    for stmt in handler.body:
        for node in every(stmt):
            if isinstance(node, ast.Raise):
                return False
            if isinstance(node, ast.Call) and (consts.dotted(node.func) or "") in ("sys.exit", "exit", "quit", "os._exit"):
                return False
    return True


def facts(unit, project):
    """``[(kind, what, node, text)]`` of the code of one unit."""
    out = []
    from .project import import_bindings
    local = {}
    nodes = [n for stmt in unit.body for n in every(stmt)]
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and unit.kind == "function":
            local.update((k, v) for k, v in import_bindings(node, unit.mod.package_parts()) if k != "*")
    for node in nodes:
        if isinstance(node, ast.ExceptHandler) and _quiet(node):
            out.append(("hidden-error", "except", node, "every error is caught here and not raised again: `%s`"
                        % ("except %s:" % code._said(node.type) if node.type else "except:")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and MACHINE_PATH.search(node.value) \
                and len(node.value) < 400:
            out.append(("machine-path", node.value, node, "a path of one computer is written into the code: %r"
                        % (node.value if len(node.value) < 80 else node.value[:79] + "…")))
        if not isinstance(node, ast.Call):
            continue
        name = consts.dotted(node.func)
        dotted = _resolve(unit, name, project, local) if name else None
        method = node.func.attr if isinstance(node.func, ast.Attribute) else None
        said = _short(node)
        if dotted:
            if dotted in ("eval", "exec", "__import__") or (dotted in DYNAMIC_EXTERNAL and not PROCESS.search(dotted)):
                out.append(("dynamic", dotted, node, "what `%s` does is decided when it runs" % said))
            if PROCESS.search(dotted):
                out.append(("effect", "process", node, "starts another program: `%s`" % said))
            elif dotted in DELETES:
                out.append(("effect", "delete", node, "deletes: `%s`" % said))
            elif dotted in IO_WRITE and dotted not in ("os.makedirs", "os.mkdir"):
                out.append(("effect", "write", node, "writes: `%s`" % said))
            elif dotted == "open" and set(_open_mode(node, 1)) & set("wax+"):
                out.append(("effect", "write", node, "writes a file: `%s`" % said))
            elif NETWORK.search(dotted):
                out.append(("effect", "network", node, "uses the network: `%s`" % said))
            elif dotted in ENV_CALLS:
                out.append(("effect", "environment", node, "reads the environment: `%s`" % said))
            if RANDOM.search(dotted) and not (SEEDING.search(dotted) and (node.args or node.keywords)) \
                    and not dotted.endswith(("Generator", "getstate", "get_state", "setstate", "set_state")):
                out.append(("random", dotted, node, "numbers drawn at random: `%s`" % said))
            if dotted == "contextlib.suppress":
                out.append(("hidden-error", "suppress", node, "errors are dropped here: `%s`" % said))
            if dotted in ("warnings.filterwarnings", "warnings.simplefilter") and node.args \
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value == "ignore":
                out.append(("hidden-error", "warnings", node, "warnings are switched off: `%s`" % said))
        elif method in IO_METHOD_WRITE:
            out.append(("effect", "write", node, "writes: `%s`" % said))
        elif method == "open" and set(_open_mode(node, 0)) & set("wax+") and len(_open_mode(node, 0)) <= 3:
            out.append(("effect", "write", node, "writes a file: `%s`" % said))
        elif method in ("unlink", "rmdir", "rmtree"):
            out.append(("effect", "delete", node, "deletes: `%s`" % said))
        for word in node.keywords:
            if word.arg == "errors" and isinstance(word.value, ast.Constant) and word.value.value in ("ignore", "coerce"):
                out.append(("hidden-error", "errors", node, "what cannot be read is dropped without a word: `%s`" % said))
    return out


def _short(node, limit=90):
    text = " ".join(code._said(node).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _stub(unit, was=0):
    """Why a function only stands in for one, or None. ``was``: how many steps it had."""
    node = unit.node
    decorators = {(consts.dotted(d.func if isinstance(d, ast.Call) else d) or "").split(".")[-1] for d in node.decorator_list}
    if decorators & {"abstractmethod", "overload"} or unit.simple.startswith("__"):
        return None
    if unit.cls is not None and any((consts.dotted(b) or "").split(".")[-1] in ("Protocol", "ABC") for b in unit.cls.bases):
        return None
    body = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)
                                         and isinstance(s.value.value, str))]
    body = [s for s in body if not isinstance(s, (ast.Import, ast.ImportFrom))]
    if len(body) > 1:
        return None
    if not body or isinstance(body[0], ast.Pass) or (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)):
        return "it does nothing"
    only = body[0]
    if isinstance(only, ast.Raise) and only.exc is not None:
        name = consts.dotted(only.exc.func if isinstance(only.exc, ast.Call) else only.exc) or ""
        return "it only raises NotImplementedError" if name == "NotImplementedError" else None
    if isinstance(only, ast.Return):
        takes = [a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")]
        value = only.value
        fixed = value is None or not any(isinstance(n, (ast.Name, ast.Call, ast.Attribute, ast.Lambda)) for n in every(value))
        if fixed and (takes or was >= 3):
            return "it returns `%s` whatever %s%s" % (code._said(value) or "None", "it is given" if takes else "there is",
                                                      ", and had %d steps before" % was if was >= 3 else "")
    return None


def _loads(node):
    return {n.id for n in every(node) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Load, ast.Del))}


def _idle(unit):
    """(arguments nothing reads, values nothing reads) of a function, by name."""
    node = unit.node
    read = set().union(*[_loads(s) for s in node.body]) if node.body else set()
    read |= dataflow.grown(node)
    if "locals" in read or "vars" in read or "eval" in read or "exec" in read:
        return {}, {}
    declared = {n for s in every(node) if isinstance(s, (ast.Global, ast.Nonlocal)) for n in s.names}
    arguments = {a.arg: a for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                 if a.arg not in read and not a.arg.startswith("_") and a.arg not in ("self", "cls")}
    values = {}
    for stmt in every(node):
        target = stmt.targets[0] if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 else \
            stmt.target if isinstance(stmt, ast.AnnAssign) and stmt.value is not None else None
        if isinstance(target, ast.Name) and target.id not in read | declared and not target.id.startswith("_"):
            values.setdefault(target.id, stmt)
    if any(isinstance(n, ast.ClassDef) for n in every(node)):
        values = {}                                          # the fields of a class inside look the same
    return arguments, values


_LOOKS_UP = re.compile(r"\b(?:globals|vars|getattr|getmembers|eval|exec|__dict__|methodcaller)\b")
_BLANK = r"\w*"


def _put_together(node):
    """The names a text can come to that is put together here, as a pattern; None when too little of it is written down."""
    def parts(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.JoinedStr):
            return [v.value if isinstance(v, ast.Constant) else None for v in node.values]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return parts(node.left) + parts(node.right)
        cut = None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            node, cut = node.left, r"%(?:\(\w*\))?[-+ #0-9.]*[a-zA-Z]"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            node, cut = node.func.value, r"\{[^{}]*\}"
        if cut and isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [p for text in re.split(cut, node.value) for p in (text, None)][:-1]
        return [None]
    found = parts(node)
    return "".join(_BLANK if p is None else re.escape(p) for p in found) if len("".join(p or "" for p in found)) > 2 else None


def _looks_up(mod, project, names, places):
    """Adds to ``names`` the patterns of the names one file looks things up by, and to ``places`` where that
    can be anything: ``(file or None for all, "functions" or "methods")``."""
    given, called, seen = {}, set(), set()
    for node in mod.nodes:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            given.setdefault(node.targets[0].id, []).append(node.value)
        elif isinstance(node, ast.Call):
            called.add(node.func.id if isinstance(node.func, ast.Name) else id(node.func))
    called.update(id(v) for name, values in given.items() if name in called for v in values)

    def by(key, place):
        for value in given.get(key.id, [key]) if isinstance(key, ast.Name) else [key]:
            name = _put_together(value)
            if name is not None:
                names.add(name)
            elif place and not isinstance(value, ast.Constant):
                places.add(place)

    def inside(node, deep=0):
        """Which functions belong to what stands here."""
        name = consts.dotted(node.func if isinstance(node, ast.Call) else node.value if isinstance(node, ast.Subscript) else node) or ""
        if isinstance(node, ast.Subscript):
            own = isinstance(node.slice, ast.Name) and node.slice.id == "__name__"
            return (mod.relpath if own else None, "functions") if name == "sys.modules" else None
        if isinstance(node, ast.Call):
            return (None, "functions") if name.rpartition(".")[2] in ("import_module", "__import__") else None
        if not isinstance(node, (ast.Name, ast.Attribute)):
            return None
        if name in ("self", "cls"):
            return mod.relpath, "methods"
        if isinstance(node, ast.Name) and node.id in given and deep < 3:
            return next(filter(None, (inside(v, deep + 1) for v in given[node.id])), None)
        found = project.resolve_dotted(mod, name) if name else None
        return (found.module.relpath, "functions") if found is not None and found.kind == "module" else None

    def held(node):
        """What ``globals()``, ``vars(x)`` or ``x.__dict__`` holds; None when this is none of them."""
        if isinstance(node, ast.Attribute) and node.attr == "__dict__":
            return inside(node.value) or ()
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("globals", "vars"):
            return inside(node.args[0]) or () if node.args else (mod.relpath, "functions")
        return None
    for node in mod.nodes:                              # what is around something comes before it
        if isinstance(node, ast.Subscript) and held(node.value) is not None:
            seen.add(id(node.value))
            if isinstance(node.ctx, ast.Load):
                by(node.slice, held(node.value))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and held(node.func.value) is not None \
                and node.func.attr in ("get", "pop", "update", "setdefault"):
            seen.add(id(node.func.value))
            if node.func.attr in ("get", "pop") and node.args:
                by(node.args[0], held(node.func.value))
        elif id(node) not in seen and held(node):
            places.add(held(node))
        elif isinstance(node, ast.Call):
            what = (consts.dotted(node.func) or "").rpartition(".")[2]
            if what == "getattr" and len(node.args) > 1:
                by(node.args[1], inside(node.args[0]) or (id(node) in called and (None, "methods")))
            elif what == "methodcaller" and node.args:
                by(node.args[0], (None, "methods"))
            elif what == "getmembers" and node.args:
                places.add(inside(node.args[0]) or (None, "methods"))
            elif isinstance(node.func, ast.Name) and what in ("eval", "exec") and node.args and not isinstance(node.args[0], ast.Constant):
                places.add((mod.relpath, "functions"))


def _dead(unit):
    """Statements that come right after a return, raise, break or continue."""
    out = []
    for stmt in unit.body:
        for node in every(stmt):
            for field in ("body", "orelse", "finalbody"):
                block = getattr(node, field, None)
                if isinstance(block, list):
                    out.extend(_after(block))
    return out + _after(unit.body)


def _after(block):
    for a, b in zip(block, block[1:]):
        if isinstance(a, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            return [b]
    return []


def _asserts(unit):
    """The steps of a test that check something."""
    return [s for s in unit.steps if _checks(s)]


def _checks(step):
    if isinstance(step.node, ast.Assert):
        return True
    for part in step.parts:
        for node in every(part):
            if isinstance(node, ast.Call):
                last = (consts.dotted(node.func) or "").split(".")[-1]
                if last.startswith("assert") or last in ("raises", "warns", "approx", "fail", "check_call", "check_output"):
                    return True
                if last == "run" and any(k.arg == "check" and isinstance(k.value, ast.Constant) and k.value.value is True for k in node.keywords):
                    return True                          # a program that must end well
    return False


def _hushed(unit):
    """The handlers of a test that swallow the failure of a check."""
    held = set()
    for step in unit.steps:
        above = step.parent
        while _checks(step) and above is not None:
            if above.tag == "try":
                held.update(id(h) for h in above.node.handlers
                            if _quiet(h) or (consts.dotted(h.type) or "") == "AssertionError" and all(isinstance(s, ast.Pass) for s in h.body))
            above = above.parent
    return [n for s in unit.body for n in every(s) if id(n) in held]


def _dropping(unit):
    """Every handler that swallows what it catches."""
    return [n for s in unit.body for n in every(s) if isinstance(n, ast.ExceptHandler) and _quiet(n)]


def _skips(unit):
    out = [text for _, _, text in unit.signature if re.search(r"skip|xfail", text)]
    for node in (n for s in unit.body for n in every(s) if isinstance(n, ast.Call)):
        if re.search(r"(^|\.)(skip|skipTest|xfail|importorskip)$", consts.dotted(node.func) or ""):
            out.append(_short(node))
    return out


# -- the check -----------------------------------------------------------------------------

class _Check:
    def __init__(self, root, since, until, store, report=None, against=(), asked=None, was=None, flows=False):
        self.pictures, self.gave, self.pair = flows, {}, None
        self.report, self.against, self.asked, self.was = report, against, asked, was
        self.root = os.path.abspath(root)
        self.before, self.after, self.files, self.sides = pair(self.root, since, until, was)
        self.files = [f for f in self.files if not _of_a_store(f["path"], self.root, store)]
        # what was kept, and what the tests showed, speaks for the folder, not for a commit
        self.store = store if store is not None and not until and store.exists() else None
        self.said = store                          # sentences can be there before any graph is
        # its runs say themselves which code they saw; there can be runs of tests before there is any graph of the person's
        self.book = store if store is not None and os.path.isdir(store.path("runs")) else None
        self.tested = tested.read(store, self.after) if store is not None and not until else None
        self.renamed = {f["path"]: f["from"] for f in self.files if f["status"] == "renamed"}
        self.findings, self.functions = [], []
        self._uses, self._checkers, self._found = {}, None, None
        # lines seen to run on this code; files a kept run loaded; lines that can run at all
        self.ran, self.loaded, self.can_run, self.watched = set(), set(), {}, set()
        self._scan = self._said = self._notebooks = None
        self.named, self.seen = {}, {"ran": 0, "of": 0}

    @property
    def notebooks(self):
        """The notebooks beside the change, read when it takes something away that they may use."""
        if self._notebooks is None:
            self._notebooks = notebooks.Notebooks(self.before, self.after, self.sides["until"]["commit"])
        return self._notebooks

    @property
    def scan(self):
        """The whole project as it is now, read when something needs it: where nothing changed, nothing does."""
        if self._scan is None:
            self._scan = _Scan(self.root, self.after)
        return self._scan

    def say(self, level, kind, text, file=None, line=None, function=None, before=None, after=None, **more):
        item = {"level": level, "kind": kind, "text": text, "file": file, "line": line, "function": function}
        if before is not None:
            item["before"] = before
        if after is not None:
            item["after"] = after
        item.update(more)
        self.findings.append(item)

    # -- reading both sides ------------------------------------------------------
    def compare(self):
        old, new, self.unread = {}, {}, set()
        python, outside = [f for f in self.files if f["path"].endswith(".py")], []
        known, was = self.after.files(), self.before.files()
        for f in python:
            path, first = f["path"], f.get("from", f["path"])
            if (path if f["status"] != "removed" else first) not in (known | was):
                outside.append(path)
                continue
            a = self.before.module(first) if first in was and f["status"] != "added" else None
            b = self.after.module(path) if path in known and f["status"] != "removed" else None
            if b is not None and b.error:
                self.unread.add(path)                      # said by the problems, with the line
                continue
            if a is not None and a.error:
                self.unread.add(path)
                self.say("unseen", "base-unread", "%s could not be read as Python before, so what changed in it is not told"
                         % path, path)
                continue
            old.update(units(a) if a is not None else {})
            new.update(units(b) if b is not None else {})
        if outside:
            self.say("unseen", "outside", "%s changed in folders that are not read as part of the project: %s" % (
                _n(len(outside), "Python file"), ", ".join(outside[:4]) + (" …" if len(outside) > 4 else "")), files=outside)
        self.pairs = _match(old, new, self.renamed)
        self.names = _renames(self.pairs)
        self.changed = []
        self.unproved = set()
        for f in python:
            path = f["path"]
            if is_test(path):
                continue
            if f["status"] != "changed":
                if f["status"] != "added" or path not in new or not new[path].steps:
                    self.unproved.add(path)
            elif path in old and path in new:
                if _order(old[path].mod.tree, self.names) != _order(new[path].mod.tree, {}):
                    self.unproved.add(path)
        for name in self.names:
            if any(isinstance(n, ast.Constant) and n.value == name
                   for mod in self.scan.modules if name in mod.source for n in mod.nodes):
                self.say("unseen", "dynamic", "the old name `%s` still occurs in a string" % name)
        whole = set()
        for a, b in self.pairs:
            item = self._pair(a, b)
            if item:
                whole.add((b or a).rel)
                self.functions.append(item)
                self.changed.append((a, b, item))
        for f in python:
            if f["status"] == "changed" and f["path"] in known and f["path"] not in whole | self.unread:
                raws = [sorted((n, i.raw) for n, i in side.module(f["path"]).imports.items()) for side in (self.before, self.after)]
                self.functions.append({"key": f["path"], "file": f["path"], "line": 1,
                                       "kind": "module", "change": "text" if raws[0] == raws[1] else "imports", "steps": [],
                                       "behaviour": False, "test": is_test(f["path"])})
        self.functions.sort(key=lambda i: (i["test"], i["file"], i["line"]))

    def _pair(self, a, b):
        one = b or a
        item = {"key": one.key, "file": one.rel, "line": one.line, "kind": one.kind, "test": one.is_test}
        if a is None or b is None:
            if one.kind != "function" and not one.steps and not (one.kind == "class" and one.name):
                return None
            item.update(change="added" if a is None else "removed", behaviour=True, count=len(one.steps), steps=[])
            return item
        moved = a.name != b.name or a.rel != b.rel
        if a.same_code(b):
            if moved:
                item.update(change="moved", behaviour=False, steps=[], **{"from": a.key})
                return item
            if a.kind != "module" and _words(a) != _words(b):
                item.update(change="text", behaviour=False, steps=[])
                return item
            return None
        item.update(change="moved" if moved else "changed", behaviour=True, steps=[
            {"change": d["change"], "before": d["old"].text if d["old"] else None, "after": d["new"].text if d["new"] else None,
             "line": d["new"].line if d["new"] else None, "oldLine": d["old"].line if d["old"] else None}
            for d in code.compare(a.steps, b.steps)])
        if moved:
            item["from"] = a.key
        elif [s[1] for s in a.signature] == [s[1] for s in b.signature] and self.names \
                and [(self._follow(s), s.branch) for s in a.steps] == [(s.code, s.branch) for s in b.steps]:
            item.update(change="renames", behaviour=False)      # it calls the same code by its new name
            return item
        had, has = {s[0]: s for s in a.signature}, {s[0]: s for s in b.signature}
        if [s[1] for s in a.signature] != [s[1] for s in b.signature]:
            item["signature"] = {"before": ", ".join(s[2] for s in a.signature), "after": ", ".join(s[2] for s in b.signature)}
            item["signature"]["same"] = sorted(set(had) & set(has))
        return item

    def _follow(self, step):
        """The code of an old step with the names functions have now."""
        return _NAMED.sub(lambda m: "%s='%s'" % (m.group(1), self.names.get(m.group(2), m.group(2))), step.code)

    # -- what must fail ------------------------------------------------------------
    def _shaken(self):
        """The names other files may use and find gone or different: a change inside a function
        breaks nobody, a name that is gone or takes other arguments can."""
        words = set()
        for f in self.files:
            if not f["path"].endswith(".py"):
                continue
            first, path = f.get("from", f["path"]), f["path"]
            a = self.before.module(first) if first in self.before.files() and f["status"] != "added" else None
            b = self.after.module(path) if path in self.after.files() and f["status"] != "removed" else None
            if a is None or b is None or f["status"] == "renamed" or a.tree is None or b.tree is None:
                for rel in {first, path}:
                    parts = rel[:-3].split("/")
                    words.add(parts[-2] if parts[-1] == "__init__" and len(parts) > 1 else parts[-1])
            if a is None or b is None or a.tree is None or b.tree is None:
                continue
            had, has = problems.bindings(a.tree.body)[0], problems.bindings(b.tree.body)[0]
            words.update(set(had) ^ set(has))
            words.update(n for n in set(had) & set(has) if (had[n] > 1) != (has[n] > 1))
            if [s.raw for s in a.star_imports] != [s.raw for s in b.star_imports] or "__getattr__" in set(had) ^ set(has):
                words.update(had)
            for name in set(a.functions) | set(b.functions):
                x, y = a.functions.get(name), b.functions.get(name)
                if x is None or y is None or x.decorators != y.decorators or \
                        [s[1] for s in _signature(x.node)] != [s[1] for s in _signature(y.node)] or \
                        dataflow.gives(x.node) != dataflow.gives(y.node):
                    words.update(part for part in name.split(".") if not part.startswith("__"))
            for name in set(a.classes) & set(b.classes):
                x, y = a.classes[name].node, b.classes[name].node
                if code.form(x.bases + x.keywords + x.decorator_list) != code.form(y.bases + y.keywords + y.decorator_list):
                    words.add(name)
            for name in set(a.imports) & set(b.imports):
                if a.imports[name].raw != b.imports[name].raw:
                    words.add(name)
        grown = True
        while grown:                                             # what is built on a class changes with it
            more = {cls.name for mod in self.scan.modules for cls in mod.classes.values()
                    if any((base or "").split(".")[-1] in words for base in cls.bases)}
            grown = bool(more - words)
            words |= more
        return words

    def wrong(self):
        self.undefined, self.shaken = {}, set()
        if not self.files:
            return
        order = {}
        for a, b, _ in self.changed:
            if a is not None and b is not None and b.kind == "function":
                old, new = ([x.arg for x in u.node.args.posonlyargs + u.node.args.args] for u in (a, b))
                if old != new:
                    order[b.key] = old
        there = [rel for rel in self.scan.files if rel not in self.after.away]
        now = problems.Problems(self.after, there, order)
        now.went = self._went()
        found = {}
        touched = {p for f in self.files for p in (f["path"], f.get("from")) if p and p.endswith(".py")}
        words = self.shaken = self._shaken()
        for rel in now.depend_on(touched) if words else sorted(touched & set(there)):
            if rel not in touched and not any(word in self.after.module(rel).source for word in words):
                continue
            told = now.of(rel)
            for p in told:
                if p["kind"] == "name" and p["scope"]:
                    self.undefined.setdefault(rel + "::" + p["scope"], set()).add(p["name"])
            if told:
                found[rel] = told
        if not found and not (words and self.notebooks.modules):
            return
        then = problems.Problems(self.before, sorted(self.before.files()))
        for rel, told in found.items():
            first = self.renamed.get(rel, rel)
            old = then.of(first) if first in self.before.files() else []
            scopes = {(p["kind"], p["scope"], p["name"]) for p in old}
            count = Counter((p["kind"], p["name"]) for p in old)
            fresh = [p for p in told if (p["kind"], p["scope"], p["name"]) not in scopes]
            total = Counter((p["kind"], p["name"]) for p in told)
            for p in fresh:
                what = (p["kind"], p["name"])
                if p["kind"] in ("shift", "unread"):
                    # a call that was edited along with the function was written for the new order
                    if p["kind"] == "unread" or self._as_before(rel, first, p):
                        self.say("look" if p["kind"] == "shift" else "unseen", p["kind"], p["text"], rel, p["line"],
                                 "%s::%s" % (rel, p["scope"]) if p["scope"] else None)
                    continue
                if p["kind"] == "import-gone":               # the project no longer has it; what is installed is not known
                    self.say("look", p["kind"], p["text"], rel, p["line"], "%s::%s" % (rel, p["scope"]) if p["scope"] else None)
                    continue
                if total[what] <= count[what] or (p["kind"] == "syntax" and any(o["kind"] == "syntax" for o in old)):
                    continue                                 # it was there, in a function that has another name now
                self.say("wrong", p["kind"], p["text"], rel, p["line"], "%s::%s" % (rel, p["scope"]) if p["scope"] else None,
                         **({"name": p["name"]} if p["kind"] == "name" else {}))
        own = {f["path"] for f in self.files}
        for rel, cell, line, p in self.notebooks.broken(words, now, then) if words else ():
            if p["kind"] == "shift" and rel in own:          # edited along with the function: written for the new order, maybe
                continue
            self.say("look" if p["kind"] in ("shift", "import-gone") else "wrong", p["kind"], "in cell %d, line %d: %s" % (cell, line, p["text"]), rel, cell=cell)

    def _went(self):
        """``went(dotted, importer)``: the file that module was before the change, when it is not there any
        more, and what it is called now, if anything; else None."""
        gone = {f["path"]: None for f in self.files if f["status"] == "removed"}
        gone.update((f["from"], f["path"]) for f in self.files if f["status"] == "renamed")
        gone = {old: new for old, new in gone.items() if old.endswith(".py") and old not in self.after.files()}

        def went(dotted, importer):
            was = self.before.find_module(dotted, importer)
            return (was.relpath, gone[was.relpath]) if was is not None and was.relpath in gone else None
        return went if gone else None

    def _as_before(self, rel, first, problem):
        """Whether the statement a problem is in stood there before, letter for letter."""
        if first not in self.before.files():
            return False
        line = self.after.module(rel).lines[problem["line"] - 1].strip()
        return line in {x.strip() for x in self.before.module(first).lines}

    # -- what to look at ---------------------------------------------------------------
    def look(self):
        gone, fresh = Counter(), Counter()
        self.stops = Counter()                               # the raises and asserts there are, whichever function they are in
        for a, b, _ in self.changed:
            for unit, sign in ((a, -1), (b, 1)):
                for step in unit.steps if unit is not None and not unit.is_test else ():
                    if isinstance(step.node, (ast.Raise, ast.Assert)):
                        self.stops[step.code] += sign
        lists = []
        for a, b, item in self.changed:
            if (b or a).is_test:
                self._test(a, b)
                continue
            had = facts(a, self.before) if a else []
            has = facts(b, self.after) if b else []
            gone.update((k, w) for k, w, _, _ in had)
            fresh.update((k, w) for k, w, _, _ in has)
            lists.append((a, b, item, had, has))
        for a, b, item, had, has in lists:
            if b is None:
                continue
            self._facts(b, had, has, gone, fresh)
            if a is not None and item["behaviour"]:
                self._steps(a, b)
                self._takes(a, b)
            self._shape(a, b)
        self._taken()
        self._words_added()
        self._swapped()
        self._libraries()
        self._unused()

    # -- where values come from and go ----------------------------------------------------
    def flows(self, pictures):
        """The data flow of every changed function, before and after: what speaks against it, and
        with ``pictures`` the flow itself for the page that draws it."""
        out, drawn = [], []
        for a, b, item in self._drawn():
            one = b or a
            change = dataflow.Change(a, b)
            found, checks = change.verify()
            told = {f.get("name") for f in self.findings if f["kind"] == "unused-value" and f["function"] == one.key}
            for c in checks:                            # told by the other rule: the same thing does not hold
                if c["id"] == "read":
                    twice = told & set(c["left"])
                    c["left"], c["bad"] = [n for n in c["left"] if n not in twice], c["bad"] + len(twice)
                elif c["id"] == "set":
                    missing = self.undefined.get(one.key, set())
                    fresh = {f["name"] for f in self.findings if f["kind"] == "name" and f["function"] == one.key}
                    c["bad"] += len(fresh)
                    c["count"] += len(missing)
                    c["left"] = sorted(set(c["left"]) | (missing - fresh))
            for f in found:
                if f["kind"] == "flow-unread" and f["name"] in told:
                    continue
                if f["kind"] == "flow-input":           # says the same and more
                    self.findings = [g for g in self.findings if not (g["kind"] == "unused-argument" and g["function"] == one.key
                                                                      and g["text"].startswith("`%s`" % f["name"]))]
                self.say(f["level"], f["kind"], f["text"], one.rel, f["line"], one.key if one.name else None, name=f["name"], row=f["row"])
            if a is not None and b is not None and b.kind == "function" and change.whole and change.old.outputs() and not change.new.outputs() \
                    and not b.node.decorator_list and dataflow.gives(b.node) == 0:
                where = self._value_used(b.simple)
                if where:
                    self.say("look", "flow-back", "`%s` gives nothing back now, and %s uses what it gives" % (b.simple, where), b.rel, b.line, b.key)
            if pictures and len(out) < 40:
                out.append(dict(change.picture(), key=one.key, file=one.rel, line=one.line, kind=one.kind, change=item["change"], checks=checks))
                drawn.append(change)
        self._keys()
        if pictures:
            self._account(out, drawn)
        return out

    def _drawn(self):
        """The changed functions whose flow is followed."""
        for a, b, item in self.changed:
            one = b or a
            if not one.is_test and one.kind in ("function", "module") and item["behaviour"] and (one.steps or a and a.steps):
                yield a, b, item

    def _account(self, out, drawn):
        """Put to every flow that is drawn what its steps do, what steers it, and what runs showed."""
        kept = account.load(self.said)
        before = after = None
        wanted = {u.key for c in drawn for u in (c.a, c.b) if u is not None}
        for flow, change in zip(out, drawn):
            flow["parameters"] = account.parameters(change)
            if flow["kind"] == "module":        # a constant shows in the functions that read it
                told = set()
                for p in flow["parameters"]:
                    if p["kind"] == "set" and p["change"]:
                        p["readers"] = self._readers(change.b or change.a, p["name"])
                        wanted |= {r["key"] for r in p["readers"]}
                        told.add(p.get("row"))
                if any(s["change"] and s["id"] not in told for s in flow["steps"]):   # `random.seed(0)`: every function of the file ran after it
                    wanted |= {info.key for mod in self.scan.modules if mod.relpath == flow["file"] for info in mod.functions.values()}
        if self.book is not None:
            before, after = outcome.choose(self.book, self.before, self.after, wanted)
        headers = [outcome.about(run, self._names(side, run)) for side, run in ((self.before, before), (self.after, after))]
        # what is given back has no name in a record: a function that gives a secret back is not shown
        if any(isinstance(s.node, ast.Return) and isinstance(s.node.value, (ast.Name, ast.Attribute)) and veil.secret(code._said(s.node.value))
               for c in drawn for u in (c.a, c.b) if u for s in u.steps):
            before = after = None
        used = set()
        for flow, change in zip(out, drawn):
            flow["about"], told = account.words(change, kept)
            for row, said in told.items():
                flow["steps"][row]["says"] = said
            if before or after:
                flow["called"] = outcome.called(change, before, after)
                for row, gave in outcome.steps(change, before, after).items():
                    flow["steps"][row]["gave"] = gave
                for gave in [flow["called"]] + [s.get("gave") for s in flow["steps"]]:
                    for value in (gave or {}).get("values", ()):
                        used |= {value[side]["picture"] for side in ("before", "after") if (value.get(side) or {}).get("picture")}
        moved = outcome.moved(before, after, {f["key"] for f in self.functions if f["behaviour"]})
        for item in moved:
            used |= {v[side]["picture"] for v in item["gave"]["values"] for side in ("before", "after") if (v.get(side) or {}).get("picture")}
        self.pair = before, after
        if after and outcome.a_test(after[0]):              # it is no run of an entry, whose lines are gathered elsewhere
            nodes = {n["id"]: n for n in after[1]["nodes"]}
            for nid in runs.reached_nodes(*after):
                for place in nodes.get(nid, {}).get("source") or ():
                    self.ran.add((place["file"], place["line"]))
                    self.loaded.add(place["file"])
        self._results(before, after)
        gave = outcome.result(before, after)
        # nothing comes out otherwise: the change keeps what the code does, or this call does not come to where it matters
        # (what the same code gives otherwise each time it is run is not counted, and said)
        unsteady = (before[0].get("unsteady") or []) if before and after else []
        alike = bool(before and after and gave and all(m["key"] in unsteady for m in moved) and all(r.get("same") for r in gave)
                     and before[0].get("status") == after[0].get("status") == "ok")
        entry = ((after or before or ({},))[0].get("entry") or {}).get("key")
        self.ran_with = {"moved": moved, "before": headers[0], "after": headers[1], "result": gave, "alike": alike,
                         "unsteady": unsteady, "steady": outcome.steady(before, after, self._as_committed), "entry": entry, "own": self._own_tests().get(entry), "beside": None,
                         "written": outcome.written(before, after), "pictures": outcome.pictures(before, after, used)}

    def _as_committed(self, path, state):
        """Whether a file a run read is there as the run read it, and is for Git what it was before the change."""
        try:
            now = os.stat(os.path.join(self.after.root, path))
        except OSError:
            return False
        return [now.st_size, now.st_mtime_ns] == list(state[:2]) and path in self.before.names and path not in {f["path"] for f in self.files}

    def _results(self, before, after):
        """What two runs that were called alike show by themselves, whatever the code looks like."""
        self.gave = outcome.figures(before, after) if after else {}
        entry = ((after or ({},))[0].get("entry") or {}).get("key")
        stop = outcome.stopped(before, after)
        if stop and outcome.a_test(after[0]):
            self.say("wrong", "run-fails", "the test `%s` passes on the version before the change and fails now: %s" % (
                entry.partition("::")[2], stop["error"]), stop["file"], stop["line"], entry)
        elif after and outcome.a_test(after[0]) and after[0].get("status") != "ok":
            # its values were noted up to there: that it ran is so, that it is in order is not
            error = str(after[0].get("error") or "").strip().split("\n")[0][:200]
            self.say("unseen", "run-fails", "the test `%s` fails on this code%s: %s" % (
                entry.partition("::")[2], ", and in the same way on the version before the change" if before and str(before[0].get("error") or "").strip().split("\n")[0][:200] == error
                else ", and in another way on the version before the change" if before else "", error), entry.partition("::")[0])
        elif stop:
            self.say(stop["level"], "run-fails", "the call that went through before the change stops now: %s" % stop["error"], stop["file"], stop["line"], entry)
        empty = [] if stop else outcome.emptied(before, after)
        if empty:
            self.say("look", "result-empty", "the same call gives nothing back any more: %s → %s" % empty[0][1:] if not empty[0][0] else
                     "the same call has no value any more for %s" % ", ".join("`%s` (%s → %s)" % one for one in empty[:4])
                     + (" and %d more" % (len(empty) - 4) if len(empty) > 4 else ""), function=entry)

    @staticmethod
    def _names(side, run):
        """What the entry of a run calls its arguments in this version."""
        rel, _, name = ((run or ({},))[0].get("entry") or {}).get("key", "").partition("::")
        mod = side.module(rel) if name and rel in side.files() else None
        info = mod.functions.get(name) if mod is not None and not mod.error else None
        return [n for n in dataflow.Flow._arguments(info.node) if n not in ("self", "cls")] if info is not None else ()

    def _readers(self, unit, name):
        """The functions that read a value this module sets, here or in a file that imports it."""
        out = []
        for mod in self.scan.modules:
            if name not in mod.source or mod.tree is None:
                continue
            if mod.relpath != unit.rel:
                res = mod.project.resolve_in_module(mod, name) if name in mod.imports else None
                if res is None or res.kind != "constant" or res.module.relpath != unit.rel:
                    continue
            for info in mod.functions.values():
                if name in dataflow.Flow._arguments(info.node):
                    continue
                if any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load) for n in every(info.node)):
                    out.append({"key": info.key, "line": info.node.lineno})
        return out[:12]

    def _value_used(self, name):
        for mod in self.scan.modules + self.notebooks.modules:
            if name not in mod.source or mod.tree is None:
                continue
            alone = {id(n.value) for n in mod.nodes if isinstance(n, ast.Expr)}
            for node in mod.nodes:
                if isinstance(node, ast.Call) and id(node) not in alone and (consts.dotted(node.func) or "").split(".")[-1] == name:
                    return mod.relpath if mod.relpath in self.notebooks.places else "%s:%d" % (mod.relpath, node.lineno)
        return None

    def _keys(self):
        """A key or a column that nothing writes any more and that is still read."""
        lost = set()
        for f in self.files:
            first, path = f.get("from", f["path"]), f["path"]
            if first not in self.before.files() or f["status"] == "added":
                continue
            old = self.before.module(first)
            new = self.after.module(path) if path in self.after.files() and f["status"] != "removed" else None
            if old.tree is not None and (new is None or new.tree is not None):
                lost |= _written(old.tree) - (_written(new.tree) if new is not None else set())
        for key in sorted(lost)[:200]:
            word, reads, there = re.compile(r"\b%s\b" % re.escape(key)), [], 0
            for mod in self.scan.modules:
                if key in mod.source and mod.tree is not None:
                    there += len(word.findall(mod.source))
                    reads += [(mod.relpath, n.lineno) for n in mod.nodes if _reads_key(n, key)]
            if reads and there == len(reads):             # any other place that has the word may set it
                scope = problems.enclosing(self.after.module(reads[0][0]), reads[0][1])
                self.say("look", "flow-key", "nothing writes the key `%s` any more, and it is still read here%s" % (
                    key, " and in %s" % _n(len(reads) - 1, "other place") if len(reads) > 1 else ""),
                         reads[0][0], reads[0][1], "%s::%s" % (reads[0][0], scope) if scope else None, name=key)

    def _facts(self, b, had, has, gone, fresh):
        left = Counter((k, w) for k, w, _, _ in had)
        told = {}
        for kind, what, node, text in sorted(has, key=lambda f: f[2].lineno):
            if left[(kind, what)] > 0:
                left[(kind, what)] -= 1
                continue
            if fresh[(kind, what)] <= gone[(kind, what)]:
                continue                                     # it only moved from another function
            if (kind, what) in told:                         # once for a function, and how often
                told[(kind, what)]["lines"].append(node.lineno)
                continue
            self.say("unseen" if kind == "dynamic" else "look", kind, text, b.rel, node.lineno, b.key if b.name else None)
            told[(kind, what)] = self.findings[-1]
            told[(kind, what)]["lines"] = [node.lineno]
        for item in told.values():
            if len(item["lines"]) > 1:
                item["text"] += ", and %d more like it" % (len(item["lines"]) - 1)

    def _steps(self, a, b):
        where = b.key if b.name else None
        kept = Counter(s.code for s in b.steps)
        for d in code.compare(a.steps, b.steps):
            old, new = d["old"], d["new"]
            if d["change"] == "removed":
                if isinstance(old.node, (ast.Raise, ast.Assert)) and self.stops[old.code] < 0 \
                        and kept[old.code] < sum(s.code == old.code for s in a.steps):
                    held = old.parent
                    self.say("look", "guard", "a check that stopped the program is gone: `%s`"
                             % ((held.text + " " if held is not None and held.tag == "if" else "") + old.text),
                             b.rel, b.line, where, before=old.text)
                continue
            if d["change"] != "changed":
                continue
            more = {"before": old.text, "after": new.text}
            if old.shape == new.shape:
                told, message = code.literals(old.parts, new.parts)
                if message or not told:
                    continue
                text = ", ".join(_from_to(x, y) for x, y in told[:3]) + \
                       (" and %d more" % (len(told) - 3) if len(told) > 3 else "")
                kind = "condition" if new.tag in ("if", "while", "case") else "value"
                self.say("look", kind, ("the condition has another value: " if kind == "condition" else "another value: ") + text,
                         b.rel, new.line, where, **more)
            elif new.tag in ("if", "while", "case") and old.tag == new.tag:
                self.say("look", "condition", "the condition is another one", b.rel, new.line, where, **more)

    def _takes(self, a, b):
        if b.kind == "module":
            return
        had, has = {s[0]: s for s in a.signature}, {s[0]: s for s in b.signature}
        where = b.key
        for name, sig in has.items():
            if name in had and had[name][1] != sig[1] and b.kind == "function":
                if "=" in sig[2] and "=" in had[name][2]:
                    self.say("look", "value", "another default: %s → %s" % (had[name][2].partition("=")[2], sig[2].partition("=")[2]),
                             b.rel, b.line, where, before=had[name][2], after=sig[2])
        old, new = [s for s in a.signature if s[0] != "decorator"], [s for s in b.signature if s[0] != "decorator"]
        if [s[0] for s in old] != [s[0] for s in new]:
            self.say("look", "signature", "it takes other arguments" if b.kind == "function" else "it has other bases", b.rel, b.line,
                     where, before=", ".join(s[2] for s in old), after=", ".join(s[2] for s in new))

    def _shape(self, a, b):
        """Code that pretends, or that does nothing: only what was not so before."""
        dead = {code.form(s) for s in _dead(a)} if a else set()
        for stmt in _dead(b):
            if code.form(stmt) not in dead:
                self.say("look", "unreachable", "this never runs, it comes after `%s`" % "a return, raise, break or continue",
                         b.rel, stmt.lineno, b.key if b.name else None, after=_short(stmt))
        if b.kind != "function":
            return
        why = _stub(b, was=len(a.steps) if a else 0)
        if why:
            if not (a and _stub(a)):
                self.say("look", "stub", "`%s` stands in for a function: %s" % (b.simple, why), b.rel, b.line, b.key)
            return
        arguments, values = _idle(b)
        old_arguments, old_values = _idle(a) if a else ({}, {})
        plain = all(d.split("(")[0] in BENIGN_DECORATORS for d in (x[2][1:] for x in b.signature if x[0] == "decorator"))
        fresh = [(name, node) for name, node in arguments.items() if name not in old_arguments]
        if fresh and (b.simple == "__init__" or plain and not b.simple.startswith("__") and not self.uses_of(b.simple)[1] and not self.looked_up(b)
                      and (b.cls is None or not (b.cls.bases or self.uses_of(b.cls.name)[2]))):
            for name, node in fresh:
                self.say("look", "unused-argument", "`%s` is accepted and nothing reads it" % name, b.rel, node.lineno, b.key)
        for name, node in values.items():
            if name not in old_values:
                self.say("look", "unused-value", "`%s` is worked out and nothing reads it" % name, b.rel, node.lineno, b.key,
                         after=_short(node), name=name)

    def _test(self, a, b):
        if b is None:
            if a.is_a_test:
                self.say("look", "test-removed", "the test `%s` is gone" % a.name, a.rel, None, a.key)
            return
        where = b.key if b.name else None
        skips = _skips(b)
        if a is None:
            if b.is_a_test and not _asserts(b) and not self._called(b) & self.checkers:
                self.say("look", "test-empty", "the new test `%s` checks nothing by itself" % b.name, b.rel, b.line, where)
            return
        if len(skips) > len(_skips(a)):
            self.say("look", "test-skipped", "it is skipped now: `%s`" % skips[-1], b.rel, b.line, where)
        had, has = len(_asserts(a)), len(_asserts(b))
        if has < had:
            self.say("look", "test-fewer", "it checks less: %d of %d checks are left" % (has, had), b.rel, b.line, where)
        if len(_hushed(b)) > len(_hushed(a)):
            self.say("look", "test-hidden", "what it checks can fail without a word: the check is inside a `try` whose `except` drops the error",
                     b.rel, _hushed(b)[-1].lineno, where)
        elif len(_dropping(b)) > len(_dropping(a)):
            self.say("look", "test-hidden", "what it runs can fail without a word: every error is caught there and not raised again",
                     b.rel, _dropping(b)[-1].lineno, where)
        for d in code.compare(a.steps, b.steps):
            if d["change"] == "changed" and _checks(d["old"]) and self._follow(d["old"]) != d["new"].code:
                old, new = d["old"], d["new"]
                self.say("look", "test-expectation", "it expects something else", b.rel, new.line, where, before=old.text, after=new.text)

    @staticmethod
    def _called(unit):
        return {(consts.dotted(n.func) or "").split(".")[-1] for s in unit.body for n in every(s) if isinstance(n, ast.Call)}

    def _taken(self):
        """A definition whose name was in use: whoever calls the one that was there gets this one."""
        def of(mod):
            bodies = [("", mod.tree.body)] + [(s.name + ".", s.body) for s in mod.tree.body if isinstance(s, ast.ClassDef)]
            return {prefix + name: found for prefix, body in bodies for name, found in problems.taken(body, mod.lines).items()}
        for f in self.files:
            if not f["path"].endswith(".py") or f["status"] == "removed" or f["path"] not in self.after.files():
                continue
            mod, first = self.after.module(f["path"]), f.get("from", f["path"])
            now = of(mod) if mod.tree is not None else {}
            if not now:
                continue
            old = self.before.module(first) if first in self.before.files() and f["status"] != "added" else None
            had = of(old) if old is not None and old.tree is not None else {}
            for name, found in now.items():
                if len(found) <= len(had.get(name, ())):
                    continue
                simple, line, key = name.rpartition(".")[2], found[-1].lineno, "%s::%s#%d" % (f["path"], name, len(found))
                if is_test(f["path"]) and simple.lower().startswith("test"):
                    self.say("look", "test-replaced", "a test called `%s` is defined at line %d too: only this one is run" % (simple, found[-2].lineno),
                             f["path"], line, key)
                else:
                    self.say("look", "defined-twice", "the name `%s` was taken: it is defined at line %d too, and this definition replaces that one" % (
                        simple, found[-2].lineno), f["path"], line, key)

    def _words_added(self):
        for f in self.files:
            rel = f["path"]
            if not rel.endswith(".py") or f["status"] == "removed" or is_test(rel) or rel in self.unread \
                    or rel not in self.after.files():
                continue
            mod = self.after.module(rel)
            first = f.get("from", rel)
            old = Counter()
            if f["status"] != "added" and first in self.before.files():
                old.update(_remarks(self.before.module(first)).values())
            for line, text in sorted(_remarks(mod).items()):
                if old[text] > 0:
                    old[text] -= 1
                    continue
                found = PLACEHOLDER.search(text)
                if found:
                    scope = problems.enclosing(mod, line)
                    self.say("look", "placeholder", "a remark says this is not finished: “%s”" % _around(text, found), rel, line,
                             "%s::%s" % (rel, scope) if scope else None)

    def _swapped(self):
        """A name that is imported from somewhere else now, where what stands there is not the same."""
        moved = {(b.rel, b.name): (a.rel, a.name) for a, b, _ in self.changed if a and b and a.same_code(b)}
        for f in self.files:
            rel, first = f["path"], f.get("from", f["path"])
            if f["status"] not in ("changed", "renamed") or rel in self.unread or rel not in self.after.files() \
                    or first not in self.before.files():
                continue
            new, old = self.after.module(rel), self.before.module(first)
            for name in sorted(set(new.imports) & set(old.imports)):
                a, b = _target(self.before, old, name), _target(self.after, new, name)
                if old.imports[name].raw == new.imports[name].raw and not (a[0] and b[0]):
                    continue                                     # the same words; the file came into Git or left it
                if a == b or moved.get(b) == a or (a[0], a[1]) == (self.renamed.get(b[0], b[0]), b[1]):
                    continue
                self.say("look", "import-swapped", "`%s` is another thing now" % name, rel, new.imports[name].line,
                         before=old.imports[name].raw, after=new.imports[name].raw)

    def _libraries(self):
        def used(project, rel):
            mod = project.module(rel)
            out = {}
            for node in mod.nodes:
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
                for name in names:
                    out.setdefault(name.split(".")[0], node.lineno)
            return out
        fresh = {}
        for f in self.files:
            if f["path"] in self.after.files() and f["status"] != "removed" and f["path"] not in self.unread:
                for head, line in used(self.after, f["path"]).items():
                    fresh.setdefault(head, (f["path"], line))
        fresh = {h: at for h, at in fresh.items() if h not in STDLIB and h != "__future__" and not self._own(h, at[0])}
        if not fresh:
            return
        for rel in self.before.files():
            for head in used(self.before, rel):
                fresh.pop(head, None)
            if not fresh:
                return
        listed = self._needs()
        for head, (rel, line) in sorted(fresh.items(), key=lambda i: i[1]):
            note = ""
            if listed:
                name = NAMES_OF.get(head, head).lower().replace("_", "-")
                if name not in listed[1].lower().replace("_", "-"):
                    note = ", and it is not named in %s" % ", ".join(listed[0])
            self.say("look", "library", "`%s` was not used in this project before%s" % (head, note), rel, line)

    def _own(self, head, rel):
        mod = self.after.module(rel)
        return self.after.find_module(head, mod) is not None or self.after.is_namespace_dir(head) \
            or self.after.has_beside(rel.rpartition("/")[0], head) \
            or any(p == head + ".py" or p.endswith("/" + head + ".py") for p in self.after.files())

    def _needs(self):
        texts, names = [], []
        for name in sorted(os.listdir(self.root)) if os.path.isdir(self.root) else ():
            if name.startswith(taskcheck.NEEDS) and os.path.isfile(os.path.join(self.root, name)):
                try:
                    with open(os.path.join(self.root, name), encoding="utf-8", errors="replace") as f:
                        texts.append(f.read(200000))
                    names.append(name)
                except OSError:
                    pass
        return (names, "\n".join(texts)) if names else None

    def _unused(self):
        commands = {func for _, func in _console_scripts(self.root).values()}
        for a, b, item in self.changed:
            if a is not None or b.kind != "function" or b.is_test or self.scan.aside(b.rel):
                continue
            name = b.simple
            if name.startswith("__") or name in ("main", "setup") or b.name in commands or self.uses_of(name)[0] or self.looked_up(b):
                continue
            if b.node.decorator_list and not all((consts.dotted(d) or "") in BENIGN_DECORATORS for d in b.node.decorator_list):
                continue
            if b.cls is not None and b.cls.bases:
                continue                                         # a base class may call it
            if self.notebooks.left or any(name in mod.source for mod in self.notebooks.modules):
                continue
            self.say("look", "unused-function", "`%s` is new and nothing in the project uses it" % b.name, b.rel, b.line, b.key)

    # -- what it touches ------------------------------------------------------------------
    def uses_of(self, name):
        """(whether the project uses a name anywhere: calls it, hands it on or names it in a
        string; whether it hands it on as a value; whether a class is built on it)."""
        found = [self._uses_in(mod) for mod in self.scan.modules if name in mod.source]
        return tuple(any(name in sets[i] for sets in found) for i in range(3))

    def looked_up(self, b):
        """Whether a function may be found by a name that is only put together when the code runs:
        ``globals()["read_" + kind](job)``, ``getattr(self, kind)()``. What the name comes to is not known:
        then every function of that file, or every method, may be meant."""
        if self._found is None:
            names, places = set(), set()
            for mod in self.scan.modules:
                if mod.tree is not None and _LOOKS_UP.search(mod.source):
                    _looks_up(mod, self.scan.project, names, places)
            self._found = re.compile("|".join(sorted(names)) or r"(?!)"), places
        names, places = self._found
        kind = "methods" if b.cls is not None else "functions"
        return bool(names.fullmatch(b.simple)) or (b.rel, kind) in places or (None, kind) in places

    def _uses_in(self, mod):
        sets = self._uses.get(mod.relpath)
        if sets is None:
            sets = self._uses[mod.relpath] = (set(), set(), set())
            called = set()
            for node in mod.nodes:                      # a call comes before the name it calls
                if isinstance(node, ast.Call):
                    called.add(id(node.func))
                elif isinstance(node, ast.ClassDef):
                    sets[2].update((consts.dotted(b) or "").split(".")[-1] for b in node.bases)
                elif isinstance(node, (ast.Name, ast.Attribute)) and (isinstance(node, ast.Attribute) or isinstance(node.ctx, ast.Load)):
                    name = node.id if isinstance(node, ast.Name) else node.attr
                    sets[0].add(name)
                    if id(node) not in called:
                        sets[1].add(name)
                elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 80:
                    sets[0].add(node.value)
        return sets

    @property
    def checkers(self):
        """The names of the helpers in the test files that check something themselves."""
        if self._checkers is None:
            self._checkers = {info.node.name for mod in self.scan.modules if is_test(mod.relpath)
                              for info in mod.functions.values() if any(_checks(s) for s in code.steps(info.node.body))}
        return self._checkers

    def _named_files(self):
        """``{path: [what names it]}`` for the files that changed and are not Python: the functions with its name in a
        string (one that says something about the code does not count) or with a value of the module made from
        such a string, and the file it stands in where code outside of functions uses it or no use was found. A name that is put
        together from parts, and a folder that is gone through, are not followed."""
        names = {}
        for f in self.files:
            name = os.path.basename(f["path"])
            if not f["path"].endswith(".py") and self._in_the_code(name) and (
                    self.sides["until"]["commit"] or not os.path.isdir(os.path.join(self.after.root, f["path"]))):
                names.setdefault(name, []).append(f["path"])
        if not names:
            return {}
        is_it, found, held = re.compile(r"(?<![\w.-])(?:%s)(?![\w-]|\.\w)" % "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))), {}, []

        def said(node, words):
            return {name for c in every(node) if isinstance(c, ast.Constant) and isinstance(c.value, str) and id(c) not in words for name in is_it.findall(c.value)}

        def put(hits, key):
            for name in hits:
                found.setdefault(name, set()).add(key)
        for mod in self.scan.modules:
            if not is_it.search(mod.source):
                continue
            words = {id(node.body[0].value) for node in mod.nodes if isinstance(node, _FUNCTIONS + (ast.ClassDef, ast.Module)) and node.body and isinstance(node.body[0], ast.Expr)}
            for info in mod.functions.values():
                if info.parent_func is None:
                    put(said(info.node, words), info.key)
            values, queue = {}, list(mod.tree.body)
            for node in queue:                               # grows by what stands in the classes
                if isinstance(node, ast.ClassDef):
                    queue.extend(node.body)
                elif not isinstance(node, _FUNCTIONS):
                    inside = every(node)
                    hits = said(node, words).union(*[values[n.id] for n in inside if isinstance(n, ast.Name) and n.id in values])
                    into = {t.id for n in inside if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign))
                            for top in (n.targets if isinstance(n, ast.Assign) else [n.target]) for t in every(top) if isinstance(t, ast.Name)} if hits else ()
                    for name in into:
                        values.setdefault(name, set()).update(hits)
                    if hits and not into:
                        put(hits, mod.relpath)
            if values:
                own = mod.relpath.split("/")
                held.append((mod, own[-2] if own[-1] == "__init__.py" and len(own) > 1 else own[-1][:-3], values))
        for mod, called, values in held:
            taken = set()
            for key, used in self.scan.uses.items():
                there = self.scan.funcs[key].module
                if there is mod or called in there.source:
                    for name in values.keys() & used:
                        put(values[name], key)
                        taken |= values[name]
            if not is_test(mod.relpath):                     # who uses it was not found, and that is not "nobody"
                put(set().union(*values.values()) - taken, mod.relpath)
        return {path: sorted(found[name]) for name, paths in sorted(names.items()) if name in found for path in paths}

    def _stands(self):
        """Whether the files of ``_named_files`` are as they were when the tests were run. The digest of a
        result is of the Python files only. What a test wrote itself is older than the result."""
        kept, ended = self.tested.get("data") or {}, self.tested.get("ended") or 0
        if tested.data_of(self.root, kept) != kept:
            return False
        try:
            return all(path in kept or os.stat(os.path.join(self.root, path)).st_mtime <= ended for path in self.named)
        except OSError:
            return False

    def impact(self):
        targets = {b.key for a, b, item in self.changed if b is not None and item["behaviour"] and b.kind == "function"}
        self.named = self._named_files()
        targets.update(key for by in self.named.values() for key in by if "::" in key)
        if self.tested is not None and self.tested["state"] == "current" and not self._stands():
            self.tested = dict(self.tested, state="stale")
        # a value of the module or of a class: what changed is what the functions that read it do
        names = {name for a, b, item in self.changed if item["behaviour"] and (b or a).kind != "function"
                 for name in _set_in(a, b, item)}
        if names:
            targets.update(key for key, used in self.scan.uses.items() if names & used)
        links = {}
        for key, names in self.scan.uses.items() if targets else ():
            for name in names:
                for target in self.scan.by_name.get(name, ()):
                    # `x.get(...)` is hardly ever the project's own method called `get`
                    if target != key and not (name in COMMON_METHOD_NAMES and self.scan.funcs[target].is_method):
                        links.setdefault(target, set()).add(key)
        reached, queue = set(targets), list(targets)
        while queue:
            for key in links.get(queue.pop(), ()):
                if key not in reached:
                    reached.add(key)
                    queue.append(key)
        self.near = self._nearest(targets, links, self._broke(), self._own_tests())
        entries = [c for c in self.scan.candidates(only=reached) if not c["aside"]] if targets else []
        tests = [{"key": key, "file": key.partition("::")[0]} for key in sorted(reached)
                 if is_test(key.partition("::")[0]) and key.split("::")[-1].split(".")[-1].startswith("test")]
        return {"entries": [{"entry": c["entry"], "doc": c["doc"]} for c in entries], "tests": tests,
                "files": [{"path": path, "by": by} for path, by in sorted(self.named.items())],
                "kept": self.kept(targets) if self.store is not None else []}

    @staticmethod
    def _nearest(targets, links, first=(), own=(), most=3):
        """The tests that could show the change: those that are known to fail since (``first``), then
        those that come to the most of it, by the shortest way. A test that came with the change
        (``own``) was written to pass, by whoever wrote the change: the others go first, and one
        place is kept for it, since what is new may be reached by nothing else."""
        ways = {}
        for target in sorted(targets)[:30]:
            seen, queue = {target: 0}, [target]
            for key in queue:                                    # grows while it is gone through
                for caller in links.get(key, ()):
                    if caller not in seen:
                        seen[caller] = seen[key] + 1
                        queue.append(caller)
            for key, far in seen.items():
                name = key.partition("::")[2]
                if is_test(key.partition("::")[0]) and name.count(".") <= 1 and name.split(".")[-1].startswith("test"):
                    ways.setdefault(key, []).append(far)
        order = sorted(ways, key=lambda key: (key not in first, key in own, -len(ways[key]), sum(ways[key]), key))
        taken, late = order[:most], [key for key in order[most:] if key in own]
        return taken[:-1] + late[:1] if late and not any(key in own for key in taken) else taken

    def _own_tests(self):
        """``{key: "added" or "changed"}`` of the tests that came with the change."""
        return {b.key: item["change"] for a, b, item in self.changed if b is not None and b.is_test and item["behaviour"]}

    def _came_along(self):
        """How many of the tests that passed were written or edited with the change."""
        own = self._own_tests()
        return sum(times for name, times in (self.tested["tests"].get("passing") or {}).items() if any(tested.names(name, key) for key in own))

    def _broke(self):
        """The tests that the last run of them on this code saw fail, and pass before the change."""
        if self.tested is None or self.tested["state"] != "current":
            return set()
        then = self.tested["tests"].get("before") or {}
        names = [name.partition("[")[0].partition("::") for name in self.tested["tests"].get("failing") or () if then.get(name) == "passed"]
        return {file + "::" + rest.replace("::", ".") for file, _, rest in names if rest}

    def _beside(self, before, after):
        """What could be run on both sides of the change, where there is no pair yet: the call of the
        run on this code, else a test. A run from before is made again on this code; that is offered as it is."""
        if after and not before and not after[0].get("madeFor") and outcome.repeatable(after[0]):
            return {"kind": "run", "run": after[0]["runId"]}
        return {"kind": "test", "tests": self.near} if self.near and not before and not after else None

    def tests_ran(self):
        """What the last run of the tests showed, when it was a run of this code."""
        if self.tested is None or self.tested["state"] != "current":
            return
        count = self.tested["tests"]
        failing, many = count.get("failing") or [], count["failed"] + count["errors"]
        then, total = count.get("before") or {}, count["passed"] + many
        old, odd, unsteady = ([name for name in failing if then.get(name) == how] for how in ("same", "other", "unsteady"))
        new, many = [name for name in failing if then.get(name) not in ("same", "other", "unsteady")], many - len(old) - len(odd) - len(unsteady)
        if many:
            broke = sum(then.get(name) == "passed" for name in new)
            self.say("wrong", "tests-fail", "%s of %d fail%s on this code%s: %s" % (
                _n(many, "test"), total, "s" if many == 1 else "",
                " and passed before the change" if broke == many else "; %d passed before the change" % broke if broke else "",
                ", ".join(new[:4]) + (" and %d more" % (many - 4) if many > 4 else "")))
        if old:
            self.say("look", "tests-failed-before", "%s of %d fail%s on this code, and failed in the same way before the change: %s" % (
                _n(len(old), "test"), total, "s" if len(old) == 1 else "",
                ", ".join(old[:4]) + (" and %d more" % (len(old) - 4) if len(old) > 4 else "")))
        if unsteady:
            self.say("look", "tests-unsteady", "%s of %d failed in one run on this code and passed when only the files with a failure were run again: %s" % (
                _n(len(unsteady), "test"), total, ", ".join(unsteady[:4]) + (" and %d more" % (len(unsteady) - 4) if len(unsteady) > 4 else "")))
        # a test that failed before is no proof against the change, whatever it says now: both words are shown
        words = count.get("words") or {}
        for name in [name for name in odd if name in words]:
            self.say("look", "tests-fail-anew", "the test %s fails on this code, and failed in another way before the change" % name,
                     before=words[name][0], after=words[name][1])
        rest = [name for name in odd if name not in words]
        if rest:
            self.say("look", "tests-fail-anew", "%s of %d fail%s on this code, and failed in another way before the change: %s" % (
                _n(len(rest), "more test" if words else "test"), total, "s" if len(rest) == 1 else "",
                ", ".join(rest[:4]) + (" and %d more" % (len(rest) - 4) if len(rest) > 4 else "")))
        # what kept a test from being asked says nothing about the code, for it or against it
        where = "Python %s" % self.tested.get("python", "")
        if self.tested.get("broken"):
            self.say("unseen", "tests-cut", "the tests did not run to their end: %s" % self.tested["broken"])
        for module, stopped in sorted((count.get("missing") or {}).items()):
            self.say("unseen", "tests-cut", "%s could not start: %s, in which they were run, has no module `%s`" % (
                _n(stopped, "test or test file", "tests or test files"), where, module))
        if count.get("empty"):
            self.say("unseen", "tests-cut", "%s found no test in %s%s" % (
                self.tested["runner"], ", ".join(count["empty"][:4]),
                " (%s has no pytest)" % where if self.tested["runner"] == "unittest" else ""))
        if self.tested.get("lost"):
            self.say("look", "tests-cut", "%s the noting of executed lines away (a debugger, a trace function of its own): "
                     "what is said not to have run may have run there" % (
                         _n(int(self.tested["lost"]), "test took", "tests took")))
        if not count["passed"]:
            return
        self.watched = set(self.tested.get("watched") or self.tested["lines"])
        for rel, lines in self.tested["lines"].items():
            mod = self.after.module(rel) if rel in self.after.files() else None
            if mod is None or mod.error:
                continue
            self.can_run[rel] = tested.executable(mod.source)
            self.ran.update((rel, line) for line in lines)

    def answered(self):
        """What the changed functions answer to the same inputs as before the change, where the last run of the
        tests was of this code and held against the same version (``answers.py``). Another answer is no fault."""
        kept = answers.read(self.tested, self.sides["since"]["commit"], self.was)
        if kept is None or kept.get("other"):
            return kept
        edited = {f["path"] for f in self.files if is_test(f["path"])}
        rows = [dict(row, state=answers.state(row), **({"left": answers.left(row)} if answers.left(row) else {})) for row in kept["functions"]]
        differ = [row for row in rows if row["state"] == "differs"]
        for row in differ:                       # asked for by a test nobody edited with the change, and what was there is another thing now
            if set(row.get("direct") or ()) - edited:
                row["sure"] = True
        first = [row for row in differ if not row.get("through")] or differ
        for row in first[:12]:
            self.say("look", "other-answer", "%sgiven the same, it answers otherwise than before the change in %d of %d calls of the tests: %s" % (
                "it reads `%s`, which is another value now; " % row["reads"] if row.get("reads") else "",
                row["differs"], row["differs"] + row["same"], answers.brief(row)), row["file"], row["line"], row["key"])
        more = [row["key"].partition("::")[2] for row in first[12:] + [row for row in differ if row not in first]]
        if more:
            self.say("look", "other-answer", "given the same, %s otherwise too: %s. %s" % (
                "one more function answers" if len(more) == 1 else "%d more functions answer" % len(more), ", ".join(more[:6]) + (" and %d more" % (len(more) - 6) if len(more) > 6 else ""),
                "It calls what is named above" if len(more) == 1 else "They call what is named above" if len(first) <= 12 else "There are more than are told one by one"))
        order = {id(row): i for i, row in enumerate(first)}
        rows.sort(key=lambda row: (order.get(id(row), len(order)), ("differs", "same").index(row["state"]) if row["state"] in ("differs", "same") else 2))
        return dict({k: v for k, v in kept.items() if k != "base"}, functions=rows, compared=sum(row["state"] in ("differs", "same") for row in rows))

    def _waiting(self):
        """What nothing shows yet, as (key, unit or None, steps not run or None), and how much is shown.

        A step has to be seen to run. What leaves no step behind needs more: what was taken away is
        only shown not to be missed when all tests ran and passed, and another order of the
        definitions of a file, or a function that came from another file, when it ran where it is."""
        ran = self.tested
        every = ran is not None and ran["state"] == "current" and ran["scope"] == "all" \
            and ran["tests"]["passed"] and not ran.get("broken") \
            and not any(ran["tests"].get(k) for k in ("failed", "errors", "missing"))
        loaded = self.loaded | {rel for rel, _ in (place for place in self.ran if isinstance(place, tuple))}
        waiting, shown = [], 0
        for path in sorted(self.unproved):
            if every if path not in self.after.files() else path in loaded:
                shown += 1
            else:
                waiting.append((path, None, None))
        for a, b, item in self.changed:
            if (b or a).is_test or not (item["behaviour"] or a and b and a.rel != b.rel):
                continue
            if b is None:
                left = [] if every else None
            elif not b.steps:
                left = [] if b.rel in loaded else None
            else:
                left = self._not_run(b, item)
            if left == []:
                shown += 1
            else:
                waiting.append(((b or a).key, b, left))
        return waiting, shown

    def _count(self, of, left):
        self.seen = {"ran": self.seen["ran"] + of - left, "of": self.seen["of"] + of}

    def _not_run(self, unit, item):
        """The changed steps nothing was seen to execute, neither a kept run nor the tests."""
        able = self.can_run.get(unit.rel)
        changed = {s["line"] for s in item["steps"] if s["line"]}
        steps = [s for s in unit.steps if item["change"] == "added" or s.line in changed]
        if unit.kind in ("module", "class") and unit.rel in self.loaded and not any(s.parent is not None for s in steps):
            self._count(len(steps), 0)
            return []                                        # it runs when the file is loaded, unless something decides about it
        need = [(s, set(range(s.line, s.end_line + 1))) for s in steps or unit.steps]
        if able is not None:
            need = [(s, lines & able) for s, lines in need if lines & able]
        left = [s for s, lines in need if not any((unit.rel, line) in self.ran for line in lines)]
        if steps:
            self._count(len(need) or len(steps), len(left) if need else len(steps))
        if not steps and len(left) < len(need):
            return []            # steps were only taken out: that the rest of the function ran on this code is what can be seen
        return left if need else steps or unit.steps

    def kept(self, targets):
        """What the store keeps on flows that hold a changed function, and whether it still speaks."""
        from . import checks, rules, scenarios
        out = []
        moved = {item.get("from") for _, _, item in self.changed if item.get("from")}
        wanted = targets | {a.key for a, _, _ in self.changed if a is not None} | moved
        listings = None
        for key, entry in sorted(self.store.entries().items()):
            snap = self.store.load_snapshot(entry["current"]) if entry.get("current") else None
            if snap is None or not any(flow.get("key") in wanted for flow in snap["flows"]):
                continue
            current = self._as_drawn(snap)
            if listings is None:
                listings = [("check", "--check", checks.for_entry(self.store)), ("rule", "--rule", rules.listing(self.store)),
                            ("scenario", "--scenario", scenarios.listing(self.store))]
            for kind, flag, items in listings:
                for item in items:
                    if item.get("entry") != key or not item.get("id"):
                        continue
                    state = item.get("state") or "not-run"
                    if not current and state != "not-run":
                        state = "stale"
                    out.append({"kind": kind, "id": item["id"], "title": item.get("title") or item.get("statement") or item["id"],
                                "entry": key, "state": state, "run": "%s %s" % (flag, item["id"])})
                    if state in ("fail", "failed"):
                        self.say("wrong", "kept-fails", "the %s “%s” fails on this code" % (kind, out[-1]["title"]), function=key)
            if current:
                self._saw(key, snap)
        return out

    def _as_drawn(self, snap):
        """Whether the files of a graph are on disk as they were when it was drawn."""
        from .codeversion import content_digest, file_digests
        want = (snap.get("codeVersion") or {}).get("contentDigest")
        return bool(want) and content_digest(file_digests(self.root, [f["path"] for f in snap["files"]])) == want

    def _saw(self, key, snap):
        """Lines that a kept run of this code was seen to reach."""
        from . import checks, runs
        from .query import _runs_for_entry
        nodes = {n["id"]: n for n in snap["nodes"]}
        for rec in _runs_for_entry(self.store, key):
            files = rec.get("files") or {}
            if rec.get("origin") != "recorder" or rec.get("status") != "ok" or not isinstance(files, dict) \
                    or not isinstance(files.get("code", {}), dict) \
                    or (rec.get("link") or {}).get("graphVersion") != snap["graphVersion"] \
                    or rec.get("sourceMoved") or runs.content_of(rec) != snap["codeVersion"]["contentDigest"] \
                    or checks.code_moved(runs.code_of(rec), self.root):
                continue
            for nid in runs.reached_nodes(rec, snap):
                for place in nodes.get(nid, {}).get("source") or ():
                    self.ran.add((place["file"], place["line"]))
                    self.loaded.add(place["file"])

    # -- the answer ---------------------------------------------------------------------------
    def _in_the_code(self, name):
        """Whether the name of a document stands anywhere in the code. There can be thousands of pictures, so
        the text is searched only when the words of the name are there: those inside it as they are, and
        one that ends as the name begins."""
        if self._said is None:
            text = "\n".join(m.source for m in self.scan.modules)
            words = set(re.findall(r"\w+", text))
            self._said = text, words, sorted(w[::-1] for w in words), {}
        text, words, backwards, known = self._said
        if name not in known:
            first, *rest = re.split(r"\W+", name)
            at = bisect.bisect_left(backwards, first[::-1])
            known[name] = at < len(backwards) and backwards[at].startswith(first[::-1]) \
                and all(w in words for w in rest[:-1]) and name in text
        return known[name]

    def _is_read(self, path):
        """Whether a document that changed can matter: code names it, and not only tests that ran on it since."""
        by = {key.partition("::")[0] for key in self.named.get(path, ())}
        ran = self.tested is not None and self.tested["state"] == "current" and self.tested["tests"]["passed"] and by <= set(self.tested.get("files") or ())
        return bool(by) and not (ran and all(is_test(rel) for rel in by))

    def unseen(self):
        inside = [f["path"] for f in self.files if f["status"] != "removed" and not self.sides["until"]["commit"] and os.path.isdir(os.path.join(self.after.root, f["path"]))]
        if inside:                                           # a repository of its own, or a submodule: Git tells that it is another one, and no more
            self.say("unseen", "other-files", "%s inside this folder changed and %s not read: %s. Open %s by itself to have it checked" % (
                "a repository" if len(inside) == 1 else "%d repositories" % len(inside), "is" if len(inside) == 1 else "are",
                ", ".join(inside[:6]) + (" and %d more" % (len(inside) - 6) if len(inside) > 6 else ""), "it" if len(inside) == 1 else "each"), files=inside)
        others = [f["path"] for f in self.files if f["path"] not in inside and not f["path"].endswith(".py") and (
            not DOCUMENT.search(f["path"]) or LIBRARIES.search(f["path"]) or (f.get("from") or "").endswith(".py") or self._is_read(f["path"]))]
        if others:
            self.say("unseen", "other-files", "%s changed and %s not read: %s" % (
                _n(len(others), "file that is not Python", "files that are not Python"), "is" if len(others) == 1 else "are",
                ", ".join(others[:6]) + (" and %d more" % (len(others) - 6) if len(others) > 6 else "")), files=others)
        if self.files and self.scan.truncated:
            self.say("unseen", "truncated", "the project has more than %d Python files; the rest was not read" % len(self.scan.files))
        away = sorted(self.after.away)
        mine = [path for path in away if path in {f["path"] for f in self.files}]
        others = [path for path in away if path not in mine] if self.shaken else []
        if mine:
            self.say("unseen", "away", "%s changed and could not be read, since a check does not fetch what is only in the cloud: %s" % (
                _n(len(mine), "Python file"), ", ".join(mine[:6]) + (" and %d more" % (len(mine) - 6) if len(mine) > 6 else "")), files=mine)
        if others:
            self.say("unseen", "away", "%s could use what changed and %s not read, since a check does not fetch what is only in the cloud: %s" % (
                _n(len(others), "other Python file"), "was" if len(others) == 1 else "were", ", ".join(others[:6]) + (" and %d more" % (len(others) - 6) if len(others) > 6 else "")), files=others)
        left = self.notebooks.left if self.shaken else []
        if left:
            self.say("unseen", "away", "%s could use what changed and %s not read, being too large or only in the cloud: %s" % (
                _n(len(left), "notebook"), "was" if len(left) == 1 else "were", ", ".join(left[:6]) + (" and %d more" % (len(left) - 6) if len(left) > 6 else "")), files=left)
        for path in sorted(self.unread - set(away) - {f["file"] for f in self.findings if f["kind"] in ("syntax", "unread", "base-unread")}):
            self.say("unseen", "unread", "neither version could be compared as Python", path)
        waiting, shown = self._waiting()
        if self.watched and shown:
            weaker = [f for f in self.findings if f["kind"] in WEAKER]
            if weaker:
                self.say("unseen", "tests-changed", "the tests pass, but they are not the tests they were: %s. What they show of "
                         "the change is for a person to say" % "; ".join(sorted({"%s (%s)" % (
                             (f["function"] or f["file"]).rpartition("::")[2], WEAKER[f["kind"]]) for f in weaker})[:4]))
        ours = [(b, left) for _, b, left in waiting if left and b.rel in self.watched][:12]
        # a kept run went through it and did not come to these steps: which ones is what a person wants to know
        partly = [(b, left) for _, b, left in waiting if left and b.kind == "function" and not any(b is done for done, _ in ours)
                  and any((b.rel, s.line) in self.ran for s in b.steps)][:12]
        for b, left in partly:
            self.say("unseen", "not-run", "a kept run went through it on this code without executing `%s`%s" % (
                _cut(left[0].text, 90), ", and %d more changed steps" % (len(left) - 1) if len(left) > 2 else
                ", and one more changed step" if len(left) == 2 else ""), b.rel, left[0].line, b.key, functions=[b.key])
        for b, left in ours:
            whole = len(left) == len(b.steps)
            self.say("unseen", "not-run", "no test and no kept run executed it" if whole else
                     "the tests passed without executing `%s`%s" % (
                         _cut(left[0].text, 90), ", and %d more changed steps" % (len(left) - 1) if len(left) > 2 else
                         ", and one more changed step" if len(left) == 2 else ""),
                     b.rel, b.line if whole else left[0].line, b.key if b.name else None, functions=[b.key])
        # a file whose functions wait already is not told of twice
        named = {key.partition("::")[0] for key, b, left in waiting if b is not None or left is not None}
        files = sorted({key for key, b, _ in waiting if b is None and "::" not in key} - named)
        gone = [path for path in files if path not in self.after.files()]
        if gone:
            self.say("unseen", "not-run", "%s %s gone; that nothing needs %s any more is shown only when all tests are run: %s" % (
                _n(len(gone), "file"), "is" if len(gone) == 1 else "are", "it" if len(gone) == 1 else "them", ", ".join(gone[:6])
                + (" and %d more" % (len(gone) - 6) if len(gone) > 6 else "")), functions=gone)
        loads = [path for path in files if path not in gone]
        if loads:
            self.say("unseen", "not-run", "no test and no kept run loaded %s, where the imports or the order of the definitions changed: %s" % (
                "this file" if len(loads) == 1 else "these %d files" % len(loads), ", ".join(loads[:6])
                + (" and %d more" % (len(loads) - 6) if len(loads) > 6 else "")), functions=loads)
        taken = sorted({key for key, b, _ in waiting if b is None and "::" in key and key.partition("::")[0] in self.after.files()})
        if taken:
            self.say("unseen", "not-run", "%s %s gone; that nothing needs %s any more is shown only when all tests are run: %s" % (
                _n(len(taken), "function" if all(a.kind == "function" for a, b, _ in self.changed if b is None and a.key in taken) else "definition"), "is" if len(taken) == 1 else "are", "it" if len(taken) == 1 else "them",
                ", ".join(k.partition("::")[2] for k in taken[:6]) + (" and %d more" % (len(taken) - 6) if len(taken) > 6 else "")), functions=taken)
        rest = sorted({key for key, b, _ in waiting if key not in files and key.partition("::")[0] not in gone
                       and key not in taken and (b is not None or "::" in key) and not any(b is done for done, _ in ours + partly)})
        if rest:
            self.say("unseen", "not-run", "%s %s on this code: %s" % (
                "no test and no kept run shows" if self.watched else "no kept run shows",
                "it" if len(rest) == 1 else "these %d" % len(rest),
                ", ".join(k.partition("::")[2] or k for k in rest[:6])
                + (" and %d more" % (len(rest) - 6) if len(rest) > 6 else "")), functions=rest)
        if self.watched and self.tested.get("started") and (ours or loads or rest):
            self.say("look", "tests-cut", "%s Python programs, which are not followed: what is said not to have run may have run there" % (
                _n(int(self.tested["started"]), "test started", "tests started")))

    def result(self):
        self.compare()
        self.wrong()
        self.look()
        # what kept runs show speaks for a change whether or not its flow is to be drawn
        pictures = self.flows(self.pictures or self.book is not None)
        impact = self.impact()
        if self.pair:
            self.ran_with["beside"] = self._beside(*self.pair)
        self.tests_ran()
        answered = self.answered()
        self.unseen()
        out = dict(self.sides, files=self.files, functions=self.functions, findings=self.findings, impact=impact, seen=self.seen)
        if self.pictures:
            out["flows"] = pictures
            if not self.sides["until"]["commit"]:
                out["code"] = tested.code_of(self.after)
        if self.pictures or self.pair and any(self.pair):
            out["ran"] = self.ran_with
        if self.tested is not None:
            out["tested"] = dict({k: v for k, v in self.tested["tests"].items() if k not in ("passing", "words")}, own=self._came_along(), state=self.tested["state"], at=self.tested["at"], scope=self.tested["scope"],
                                 python=self.tested.get("python"), runner=self.tested.get("runner"),
                                 whole=not self.tested.get("broken") and not self.tested["tests"].get("missing"))
        if answered:
            out["answers"] = answered
        if self.asked is not None:
            self.findings.extend(taskcheck.check(self.asked, out, self.before, self.after, self.scan))
        if self.report is not None:
            self.findings.extend(reportcheck.check(self.report, out, self.before, self.after, self._other_words()))
        if self.report and self.gave:
            self.findings.extend(reportcheck.values(self.report, self.gave))
        run = self.ran_with["after"]["runId"] if self.report and self.gave else None
        if self.against or run:
            out["numbers"] = reportcheck.numbers(self.report or "", self.against, self.root, run, self.gave if run else {})
            self.findings.extend(number_findings(out["numbers"]))
        if self.report and not self.against:
            numbers = [n for n in reportcheck.numbers_of(self.report) if not run or n["text"] in {s["text"] for s in out["numbers"]["short"] if "value" not in s}]
            # Short counts often name tests or constants. Their presence alone
            # must not make an otherwise unchecked report hold.
            if not run and any(n["figures"] >= 3 or n["unit"] for n in numbers) or (numbers and not self.findings):
                self.say("unseen", "report-number", "the report gives numbers without files to check them against")
        # the text goes to a page, to an assistant and into a clipboard: without the passwords and keys written out in it
        for item in self.functions + out.get("flows", []):
            for row in item["steps"] + [item.get("signature") or {}]:
                for k in ("text", "before", "after"):
                    if row.get(k):
                        row[k] = veil.veil(row[k])
        for item in self.findings:
            taken = set()
            for k in ("before", "after", "text"):
                if item.get(k):
                    item[k] = veil.veil(item[k], taken)
            for value in taken:
                item["text"] = item["text"].replace(value, veil.HIDDEN)
        return finish(out)

    def _other_words(self):
        """The names in the code of the project that is not Python: a report may speak of them."""
        words, spent = set(), 0
        for rel in sorted(reportcheck._all_files(self.after)):
            if not rel.lower().endswith((".js", ".ts", ".html", ".css", ".toml", ".cfg", ".yml", ".yaml", ".sh", ".ps1", ".sql", ".ini")):
                continue
            try:
                data = self.after.read(rel, 1024 * 1024)
            except OSError:
                continue
            spent += len(data)
            words.update(re.findall(r"[^\W\d]\w*", data.decode("utf-8", "replace")))
            if spent > 20 * 1024 * 1024:
                break
        return words


def finish(out):
    """Order, count and verdict, whatever the findings came from."""
    findings = out["findings"]
    findings.sort(key=lambda f: (LEVELS.index(f["level"]), ORDER.index(f["kind"]) if f["kind"] in ORDER else 99,
                                      f["file"] or ("\uffff" if f["kind"] == "other-answer" else ""), f["line"] or 0))
    out["counts"] = {level: sum(f["level"] == level for f in findings) for level in LEVELS}
    out["verdict"] = verdict(out)
    out["lead"], out["summary"] = _lead(out), summary(out)
    return out


def number_findings(numbers):
    """What the numbers of a report amount to, as findings."""
    if not numbers["read"] and not numbers.get("run"):
        return [{"level": "unseen", "kind": "report-number", "file": None, "line": None, "function": None,
                 "text": "none of the files to look the numbers up in could be read"}]
    missing = numbers["missing"] + [n for n in numbers["short"] if "value" not in n and numbers["read"]]
    if not numbers["read"]:
        return [{"level": "unseen", "kind": "report-number", "file": None, "line": None, "function": None, "report": {"line": n["line"]},
                 "text": "%s is not in what the run on this code gave: “%s”" % (n["text"], n["sentence"])} for n in missing]
    return [{"level": "unseen", "kind": "report-number", "file": None, "line": None, "function": None, "report": {"line": n["line"]},
             "text": "%s is %s: “%s”" % (n["text"], "in none of the %d files read" % len(numbers["read"]) if len(numbers["read"]) > 1
                                         else "not in the file read", n["sentence"])}
            for n in missing]


def _n(count, one, many=None):
    return "%d %s" % (count, one if count == 1 else many or one + "s")


def _cut(text, limit=60):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _written(tree):
    """The keys a file writes: into a dict, a row, a table."""
    out = set()
    for node in every(tree):
        if isinstance(node, ast.Dict):
            out.update(k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str))
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            out.add(node.slice.value)
    return {k for k in out if re.fullmatch(r"\w[\w .-]{1,60}", k)}


def _reads_key(node, key):
    if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
        return isinstance(node.slice, ast.Constant) and node.slice.value == key
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and bool(node.args) \
        and isinstance(node.args[0], ast.Constant) and node.args[0].value == key


def _from_to(a, b):
    """``a → b``, cut to where they differ."""
    if len(a) > 60 or len(b) > 60:
        same = len(os.path.commonprefix([a, b]))
        start = max(0, same - 12)
        a, b = ("…" if start else "") + a[start:], ("…" if start else "") + b[start:]
    return "%s → %s" % (_cut(a), _cut(b))


def _around(text, found, room=50):
    a, b = max(0, found.start() - room), min(len(text), found.end() + room)
    return ("…" if a else "") + " ".join(text[a:b].split()) + ("…" if b < len(text) else "")


def _words(unit):
    return unit.mod.text(unit.line, unit.end_line)


def _remarks(mod):
    """``{line: text}`` of the comments and docstrings of a file."""
    out = {line: text.lstrip("# ") for line, (text, _) in mod.comments.items()}
    for node in mod.nodes:
        if isinstance(node, _FUNCTIONS + (ast.ClassDef, ast.Module)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out[first.lineno] = first.value.value
    return out


def _target(project, mod, name):
    res = project.resolve_binding(mod, mod.imports[name])
    if res.module is not None:
        return (res.module.relpath, res.name)
    return (None, res.dotted or mod.imports[name].raw)


def verdict(result):
    levels = {f["level"] for f in result["findings"]}
    if "wrong" in levels:
        return "fails"
    # where every step ran and the same call has no result any more, that speaks against it
    return "unknown" if _open(result) or _lead(result) else "holds"


def _open(result):
    """Whether something of it is not known. An import of a file that is gone works only with a library nobody
    here knows of; a test that failed before and fails in another way now, or fails in one run and passes in the next,
    speaks neither for the change nor against it."""
    return any(f["level"] == "unseen" or f["kind"] in ("import-gone", "tests-fail-anew", "tests-unsteady") for f in result["findings"])


def _lead(result):
    """What a run showed that comes before all that was read: the call stops, or a value of it is gone."""
    said = next((f["text"] for kind in ("run-fails", "result-empty") for f in result["findings"] if f["kind"] == kind and f["level"] != "unseen"), None)
    return said and said[0].upper() + said[1:] + "."


def summary(result):
    """The verdict in a sentence or two, after what a run showed of it."""
    lead = _lead(result)
    return "%s %s" % (lead, _summary(result, lead)) if lead else _summary(result)


def _same_call(result):
    """What the same call gave before the change and gives now, where both were run."""
    ran = result.get("ran") or {}
    if ran.get("alike"):
        return " The same call gives the same as before the change%s." % (", but for what differs each time it is run" if ran["unsteady"] else "")
    other = "" if _lead(result) else outcome.otherwise(ran)
    return " The same call gives something else than before the change: %s." % other if other else ""


def _same_inputs(result):
    """What the inputs of the tests came to on both sides."""
    rows = (result.get("answers") or {}).get("functions") or ()
    told = [row for row in rows if row["state"] in ("differs", "same")]
    other = [row["key"].partition("::")[2] for row in told if row["state"] == "differs"]
    if other:
        return " Given the same, %d of %s otherwise than before the change: %s." % (
            len(other), _n(len(told), "compared function answers", "compared functions %s" % ("answers" if len(other) == 1 else "answer")),
            ", ".join(other[:4]) + (" and %d more" % (len(other) - 4) if len(other) > 4 else ""))
    left = sum(row.get("left", 0) for row in told)
    return " Given the same in %s of the tests, %s as before the change.%s" % (
        _n(sum(row["same"] for row in told), "call"), _n(len(told), "changed function answers", "changed functions answer"),
        " %d more could not be compared." % left if left else "") if told else ""


def _by_hand_of(ran):
    """Tests that came with the change were written to pass: that is said where they are counted."""
    return "" if not ran.get("own") else " %d of the tests that passed %s written or edited with the change." % (
        ran["own"], "was" if ran["own"] == 1 else "were")


def _summary(result, lead=None):
    changed = [f for f in result["functions"] if f["behaviour"]]
    counts = result["counts"]
    if not result["files"]:
        return "Nothing changed." if not result["findings"] else "Nothing changed in the project. %s." % (
            _n(sum(counts.values()), "thing to look at", "things to look at"))
    code_changed = [f for f in changed if not f["test"]]
    what = _n(len(code_changed), "function or part of a file changed", "functions or parts of files changed")
    rest = " %s." % what if code_changed else ""
    if result["verdict"] == "fails":
        return "%s failed the check.%s" % (_n(counts["wrong"], "thing"), rest)
    look = " %s worth a look." % _n(counts["look"], "place is", "places are") if counts["look"] else ""
    if not _open(result):
        if not changed:
            return "It is the same program: only words, layout or names changed." + look
        if not code_changed:
            return "The program is the same; tests changed." + look
        ran = result.get("tested") or {}
        return "Every changed step was seen to run on this code%s%s.%s" % (
            " (%s passed)" % _n(ran["passed"], "test") if ran.get("state") == "current" and ran["passed"] else "",
            "" if lead else ", and nothing speaks against it",
            (_by_hand_of(ran) if ran.get("state") == "current" else "") + _same_call(result) + _same_inputs(result)) + look
    ran = result.get("tested") or {}
    if not changed and not any(f["kind"] == "base-unread" for f in result["findings"]) and not (ran.get("state") == "current" and ran["passed"]):
        return "Reading could not establish whether the program is the same." + look
    if ran.get("state") == "current" and ran["passed"]:
        then = list((ran.get("before") or {}).values())
        anew, unsteady = then.count("other"), then.count("unsteady")
        if (anew or unsteady) and not counts["unseen"]:
            return "%s on this code.%s%s%s%s%s" % (
                _n(ran["passed"], "test passes", "tests pass"),
                " %s the change and fail%s in another way now: what that shows of it is for a person to say." % (
                    _n(anew, "other failed before", "others failed before"), "s" if anew == 1 else "") if anew else "",
                " %s failed in one run on this code and passed in another: that settles nothing." % _n(unsteady, "test") if unsteady else "",
                rest, _by_hand_of(ran) + _same_call(result) + _same_inputs(result), look)
        seen = result.get("seen") or {"ran": 0, "of": 0}
        return "%s on this code%s%s%s%s" % (
            _n(ran["passed"], "test passes", "tests pass"),
            ", which does not show everything that changed (see “Not seen”)." if not seen["of"] else
            ". %d of %s seen to run (see “Not seen”)." % (seen["ran"], _n(seen["of"], "changed step was", "changed steps were")) if seen["ran"] < seen["of"] else
            ", and every changed step was seen to run. What is still open stands under “Not seen”.", rest, _by_hand_of(ran) + _same_call(result) + _same_inputs(result), look)
    return "Nothing wrong was found by reading; whether it does what it should is not shown. %s.%s%s" % (what, _same_call(result), look)


def left(result, moment):
    """The moment to compare with does not count on this branch (``asked.left``), and only what is not
    committed was looked at: that must be said, and it shows nothing of the rest."""
    result["since"]["left"] = moment
    if result["verdict"] == "holds":
        result["verdict"] = "unknown"
        said = "Nothing is changed that is not committed." if result["summary"] == "Nothing changed." else result["summary"]
        result["summary"] = said + " What is committed already was not looked at."
    return result


def check(root, since="HEAD", until=None, store=None, report=None, against=(), asked=None, was=None, flows=False):
    """Compare two versions of the project below ``root``. See the top of this file.

    ``report``: what was said about the change (``reportcheck.py``); ``against``: files the
    numbers in it should be in; ``asked``: the words of the task (``taskcheck.py``); ``was``: how
    the folder differed from ``since`` at the moment to compare with (``versions.standing``)."""
    return _Check(root, since, until, store, report, against, asked, was, flows).result()


def unexplained(root, since="HEAD", until=None, store=None, function=None):
    """The changed functions with steps whose source does not say what they do."""
    it = _Check(root, since, until, store)
    it.compare()
    kept, out = account.load(store), []
    for a, b, _ in it._drawn():
        if b is not None and (function is None or function in (b.key, b.name)):
            item = account.to_say(dataflow.Change(a, b), kept)
            if item:
                out.append(item)
    return out


def check_turn(root, note, store=None, said=None):
    """What an assistant did since the person's last message (``asked.py``), and what it said.

    A message in a conversation is not a whole task. The assistant can have stopped to ask, and
    half of what is wanted can be in the messages before, so nothing is said to be missing. What
    the message says to leave alone, and was not, is certain at any moment."""
    said = said if isinstance(said, str) and said.strip() else None
    first = note.get("since") or note
    if not pair(os.path.abspath(root), first["commit"], was=first["files"])[2]:
        if first is not note:                     # the last turn may have undone the interrupted one
            return check_turn(root, dict(note, since=None), store, said)
        return {"files": [], "functions": [], "findings": []}
    result = check(root, first["commit"], store=store, was=first["files"], asked=note["said"] or None if first is note else None, report=said)
    if not result["files"]:
        return result
    found = result["findings"]
    claims = ("report-claim", "report-path")
    if first is not note:
        result["since"]["asked"] = "earlier"
        if note["said"] or said:
            latest = check(root, note["commit"], store=store, was=note["files"], asked=note["said"] or None, report=said)["findings"]
            found += [f for f in latest if f["kind"].startswith("asked-")]
            # A truthful report can describe undoing earlier work, invisible in the net diff.
            still = {f["text"] for f in latest if f["kind"] in claims}
            found = [f for f in found if f["kind"] not in claims or f["text"] in still]
    found = [f for f in found if not f["kind"].startswith("asked-") or (f["level"], f["kind"]) == ("wrong", "asked-not-to")]
    if first["files"] and any(f["kind"] in claims for f in found):
        # it can speak of what it did two messages ago, which is not committed yet
        whole = {f["text"] for f in check(root, first["commit"], report=said)["findings"]}
        found = [f for f in found if f["kind"] not in claims or f["text"] in whole]
    result["findings"] = found
    return finish(result)


def check_report(root, report, against=()):
    """A report by itself: what it names is there, and its numbers are in the results."""
    project = Folder(os.path.abspath(root))
    helper = _Check.__new__(_Check)
    helper.root, helper.after = project.root, project
    findings = reportcheck.check(report, None, None, project, helper._other_words())
    out = {"findings": findings, "files": [], "functions": []}
    if against:
        out["numbers"] = reportcheck.numbers(report, against, project.root)
        findings.extend(number_findings(out["numbers"]))
    else:
        count = len(reportcheck.numbers_of(report))
        if count:
            findings.append({"level": "unseen", "kind": "report-number", "file": None, "line": None, "function": None,
                             "text": "%s in it %s not looked up: name the files the results are in" % (
                                 _n(count, "number"), "was" if count == 1 else "were")})
    out = finish(out)
    counts = out["counts"]
    out["summary"] = "Nothing in it speaks against the project%s." % (
        " or the files it was held against" if against else "") if not findings else \
        "%s, %s to look at, %s." % (_n(counts["wrong"], "thing is not so", "things are not so"), counts["look"],
                                    _n(counts["unseen"], "thing not shown", "things not shown"))
    return out


HEADS = {"fails": "DOES NOT HOLD", "unknown": "CANNOT TELL", "holds": "HOLDS"}
EXIT = {"fails": 4, "unknown": 5, "holds": 0}


def _spread(items, limit):
    """The first of every kind before the fifth of one."""
    seen, first, rest = Counter(), [], []
    for f in items:
        seen[f["kind"]] += 1
        (first if seen[f["kind"]] <= 4 else rest).append(f)
    chosen = {id(f) for f in (first + rest)[:limit]}
    return [f for f in items if id(f) in chosen]


MOMENTS = {"seen": "what you saw last", "start": "when watching began"}
LEFT = {"seen": "What you saw last is not in the history of what is checked out now, so this is held against the last commit only: what is committed already is not told.",
        "start": "What was there when watching began is not in the history of what is checked out now, so this is held against the last commit only: what is committed already is not told."}


def _inputs(told, say, count, limit):
    """The part of the text on what the same inputs came to, before and now."""
    if told.get("other"):
        return ["", say("The tests were run with another version set beside this one: run them again to see what the same inputs give")]
    rows = told.get("functions") or ()
    if told.get("why"):
        return ["", "%s: %s" % (say("The same inputs, before and now"), told["why"])]
    if not rows:
        return []
    lines = ["", say("%s (%d of %d functions compared)") % (say("The same inputs, before and now"), told["compared"], len(rows))]
    for row in rows[:limit * 2]:
        calls = lambda n: count(n, "%d call", "%d calls")
        name = row["key"].partition("::")[2]
        if row["state"] == "differs":
            said = say("%s given the same, %d answered otherwise") % (calls(row["differs"] + row["same"]), row["differs"])
        elif row["state"] == "same":
            said = say("%s given the same, all answered as before") % calls(row["same"])
        else:
            said = say("no test calls it") if row["state"] == "none" else say("not compared: %s") % say(answers.WHY[row["state"]])
        if row["state"] in ("differs", "same") and row.get("left"):
            said += say("; %s not compared") % calls(row["left"])
        lines.append("  %s: %s" % (name, said))
    if len(rows) > limit * 2:
        lines.append(say("  … and %d more lines like these") % (len(rows) - limit * 2))
    if told.get("first"):
        lines.append("  " + say("only the first %d changed functions were watched") % told["first"])
    if told.get("cut"):
        lines.append("  " + say("noting the calls took too long and was ended early: later calls are missing"))
    return lines


def text(result, limit=16, brief=False, lang="en"):
    """The result to read in a terminal; ``brief`` leaves out the lists of what changed. In
    Chinese (``lang="zh"``) a sentence that the table does not have stays English."""
    say = str
    if lang == "zh":
        say, result = chinese.heading, chinese.add(result)
    count = lambda n, one, many: say(one if n == 1 else many) % n
    lines = [say("%s. %s") % (say(HEADS[result["verdict"]]), result.get("summaryShown") if lang == "zh" and result.get("summaryShown") else result["summary"])]
    if result.get("since"):
        since, until = result["since"], result["until"]
        lines.append(say("%s -> %s, %s") % (say("an earlier message of yours") if since.get("asked") == "earlier" else say("your last message") if since.get("asked") or since.get("moment") == "asked" else say(MOMENTS[since["moment"]]) if since.get("moment") else since["ref"] if since["ref"] == "HEAD" else since["commit"][:10],
                                       until["commit"][:10] if until["commit"] else say("the folder as it is"),
                                            count(len(result["files"]), "%d file", "%d files")))
        if since.get("left"):
            lines.append(say(LEFT[since["left"]["moment"]]))
    if result.get("tested"):
        ran = result["tested"]
        lines.append(say("Tests run on this code: %d passed, %d failed, %d skipped" if ran["state"] == "current" else
                         "Tests, last run on earlier code: %d passed, %d failed, %d skipped") % (
            ran["passed"], ran["failed"] + ran["errors"], ran["skipped"]))
    if result.get("numbers"):
        numbers = result["numbers"]
        lines.append(say("Numbers of the report: %d found in %s, %d not found, %d too short to tell") % (
            len(numbers["found"]), count(len(numbers["read"]), "%d file", "%d files") if numbers["read"] else say("what the run gave"),
            len(numbers["missing"]), len(numbers["short"])))
    titles = {"wrong": "Wrong", "look": "Look at", "unseen": "Not seen"}
    for level in LEVELS:
        items = [f for f in result["findings"] if f["level"] == level]
        if not items:
            continue
        lines += ["", say("%s (%d)") % (say(titles[level]), len(items))]
        shown = _spread(items, limit)
        for f in shown:
            place = "%s:%d" % (f["file"], f["line"]) if f["file"] and f["line"] else f["file"] or ""
            if f.get("report") and f["report"].get("line"):
                place = say("report line %d") % f["report"]["line"]
            elif not place and f.get("task") and f["task"].get("line"):
                place = say("task line %d") % f["task"]["line"]
            name = (f["function"] or "").partition("::")[2]
            lines.append("  %s%s%s" % (place + "  " if place else "", name + ": " if name else "", f.get("shown") if lang == "zh" and f.get("shown") else f["text"]))
            if f.get("before") is not None and f.get("after") is not None and f["kind"] not in ("value",):
                lines += ["      - " + _cut(f["before"], 150), "      + " + _cut(f["after"], 150)]
            elif f["kind"] == "value":
                lines.append("      + " + _cut(f["after"], 150))
        if len(items) > len(shown):
            lines.append(say("  … and %d more") % (len(items) - len(shown)))
    if brief:
        return "\n".join(lines) + "\n"
    changed = [f for f in result["functions"] if f["behaviour"]]
    if changed:
        lines += ["", say("Changed (%d)") % len(changed)]
        rows, whole = [], {}
        for f in changed:
            if f["change"] in ("added", "removed") or f["test"]:
                whole.setdefault((f["file"], f["change"] if not f["test"] else "changed"), []).append(f["key"].partition("::")[2] or say("(outside functions)"))
            else:
                rows.append("  %s:%d  %s  %s, %s" % (f["file"], f["line"], f["key"].partition("::")[2] or say("(outside functions)"),
                                                     say(f["change"]), count(len(f["steps"]), "%d step", "%d steps")))
        rows += ["  %s  %s %s: %s" % (rel, len(names), say(change), ", ".join(names[:6]) + (" …" if len(names) > 6 else ""))
                 for (rel, change), names in whole.items()]
        lines += rows[:limit * 2]
        if len(rows) > limit * 2:
            lines.append(say("  … and %d more lines like these") % (len(rows) - limit * 2))
    lines += _inputs(result.get("answers") or {}, say, count, limit)
    impact = result.get("impact")
    if impact and (impact["entries"] or impact["tests"] or impact["kept"] or impact.get("files")):
        lines += ["", say("May be touched")]
        named = ["%s (%s)" % (key, item["path"]) for item in impact.get("files") or () for key in item["by"]]
        if named:
            lines.append("  %s: %s" % (say("names a changed file"), ", ".join(named[:8]) + (say(" and %d more") % (len(named) - 8) if len(named) > 8 else "")))
        for title, items in (("entries", [e["entry"] for e in impact["entries"]]), ("tests", [t["key"] for t in impact["tests"]])):
            if items:
                lines.append("  %s: %s" % (say(title), ", ".join(items[:8]) + (say(" and %d more") % (len(items) - 8) if len(items) > 8 else "")))
        for item in impact["kept"]:
            lines.append(say("  kept %s “%s”: %s   (run it: %s)") % (say(item["kind"]), item["title"], say(item["state"]), item["run"]))
    return "\n".join(lines) + "\n"
