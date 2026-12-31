"""Static extraction of an algorithm flow graph from Python source.

``analyze(root, entry)`` reads source text, parses it with ``ast`` and returns a
snapshot dict (schema ``flowreview.graph/1``). Target code is never imported or
executed, so analysis has no side effects on the project being reviewed.

Model in one paragraph: every reachable project function becomes a *flow*; a
flow is a tree of nodes (steps, branches with arms, loops, try/with blocks,
optional comment-labelled groups) plus edges. ``control`` edges give order
inside a block (``next``) and entry into a container (``enter``); ``call``
edges go from a call site to the callee flow's entry node; ``data`` edges are
def-use relations between nodes of the same flow. Node ids are derived from the
structural path, never from line numbers.
"""

from __future__ import annotations

import ast
import os
import sys
from collections import deque

from . import consts, stages
from .codeversion import code_version
from .model import (GRAPH_SCHEMA, VERSION, FlowReviewError, canonical_json,
                    now_iso, posix, sha, short_id)
from .project import BUILTIN_NAMES, STDLIB, FuncInfo, ImportBinding, Project, import_bindings

DEFAULT_CONFIG = {
    "maxDepth": 8,          # call depth below the entry that is expanded into flows
    "maxFlows": 400,
    "maxNodes": 20000,
    "groupByComments": True,
}

MUTATORS = frozenset({
    "append", "extend", "insert", "pop", "remove", "clear", "sort", "reverse",
    "update", "add", "discard", "setdefault", "popitem", "fill", "put",
    "appendleft", "extendleft", "popleft", "itemset", "setflags",
})
DYNAMIC_BUILTINS = {
    "eval": "evaluates code built at run time",
    "exec": "executes code built at run time",
    "__import__": "imports a module chosen at run time",
    "compile": "compiles code built at run time",
}
DYNAMIC_EXTERNAL = {
    "importlib.import_module": "imports a module chosen at run time",
    "runpy.run_path": "runs another script",
    "runpy.run_module": "runs another module",
    "subprocess.run": "starts another process",
    "subprocess.Popen": "starts another process",
    "subprocess.call": "starts another process",
    "subprocess.check_call": "starts another process",
    "subprocess.check_output": "starts another process",
    "os.system": "starts another process",
}
BENIGN_DECORATORS = frozenset({
    "staticmethod", "classmethod", "property", "functools.wraps", "wraps",
    "functools.lru_cache", "lru_cache", "functools.cache", "cache",
    "abstractmethod", "abc.abstractmethod", "override", "typing.override",
    "dataclass", "dataclasses.dataclass", "contextmanager",
    "contextlib.contextmanager", "overload", "typing.overload",
})
COMMON_METHOD_NAMES = frozenset({
    "get", "items", "keys", "values", "append", "extend", "update", "pop",
    "copy", "join", "split", "strip", "format", "read", "write", "close",
    "sum", "mean", "min", "max", "std", "any", "all", "astype", "reshape",
    "run", "start", "stop", "open", "save", "load", "fit", "predict",
    "transform", "apply", "map", "filter", "sort", "index", "count", "add",
})

IO_READ = frozenset({
    "open?r", "cv2.imread", "numpy.load", "numpy.loadtxt", "numpy.genfromtxt",
    "numpy.fromfile", "json.load", "pickle.load", "yaml.safe_load", "yaml.load",
    "csv.reader", "csv.DictReader", "PIL.Image.open", "tifffile.imread",
    "imageio.imread", "skimage.io.imread", "rasterio.open", "geopandas.read_file",
    "torch.load", "joblib.load", "os.listdir", "os.scandir", "os.walk",
    "glob.glob", "glob.iglob", "scipy.io.loadmat", "xarray.open_dataset",
    "netCDF4.Dataset", "sqlite3.connect", "urllib.request.urlopen",
    "requests.get", "requests.post", "input", "tomllib.load", "h5py.File",
})
IO_WRITE = frozenset({
    "cv2.imwrite", "numpy.save", "numpy.savez", "numpy.savez_compressed",
    "numpy.savetxt", "json.dump", "pickle.dump", "yaml.dump", "yaml.safe_dump",
    "csv.writer", "csv.DictWriter", "torch.save", "joblib.dump", "shutil.copy",
    "shutil.copy2", "shutil.copyfile", "shutil.copytree", "shutil.move",
    "shutil.rmtree", "os.remove", "os.unlink", "os.rename", "os.replace",
    "os.makedirs", "os.mkdir", "os.rmdir", "imageio.imwrite", "tifffile.imwrite",
    "scipy.io.savemat", "matplotlib.pyplot.savefig",
})
IO_TARGET_ARG = {"json.dump": 1, "pickle.dump": 1, "yaml.dump": 1,
                 "yaml.safe_dump": 1, "torch.save": 1, "joblib.dump": 1}
IO_METHOD_READ = frozenset({"read_text", "read_bytes"})
IO_METHOD_WRITE = frozenset({
    "to_csv", "to_parquet", "to_excel", "to_json", "to_pickle", "to_file",
    "to_netcdf", "to_feather", "to_hdf", "tofile", "savefig", "write_text",
    "write_bytes", "imsave",
})
ENV_CALLS = frozenset({"os.environ.get", "os.getenv", "os.environ.setdefault"})
TERMINAL_KINDS = frozenset({"return", "raise", "break", "continue"})

# A block with at least this many statements is also read by its paragraphs
# where they carry no comment: each paragraph of two or more becomes a stage.
# Not part of the analysis config, because stages never enter a graph version.
PARAGRAPH_MIN_BLOCK = 10


# ---------------------------------------------------------------------------
# small AST helpers
# ---------------------------------------------------------------------------

def _text(node, limit=160):
    try:
        text = ast.unparse(node)
    except Exception:
        text = "<expr>"
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _short(text, limit=72):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _first_sentence(doc):
    doc = (doc or "").strip()
    if not doc:
        return ""
    para = doc.split("\n\n")[0]
    para = " ".join(para.split())
    for i, ch in enumerate(para):
        if ch in ".!?" and (i + 1 == len(para) or para[i + 1] == " ") and i > 12:
            return para[:i + 1]
    return para


def _clean_comment(text):
    text = text.lstrip("#").strip()
    return text.strip("-=*#~_ \t").strip() or text


def canon(node):
    """Version-independent canonical form of an AST (no positions, no ctx)."""
    if isinstance(node, ast.AST):
        parts = [type(node).__name__]
        for name in node._fields:
            if name in ("ctx", "type_comment", "kind", "type_ignores", "type_params"):
                continue
            value = getattr(node, name, None)
            if value is None or value == []:
                continue
            parts.append("%s=%s" % (name, canon(value)))
        return "(" + " ".join(parts) + ")"
    if isinstance(node, list):
        return "[" + ",".join(canon(x) for x in node) + "]"
    return repr(node)


def _names_in(node, limit=3):
    seen = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id not in seen:
            seen.append(sub.id)
    return seen[:limit]


def _target_names(target):
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        out = []
        for e in target.elts:
            out.extend(_target_names(e))
        return out
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    if isinstance(target, ast.Attribute):
        return [consts.dotted(target) or ("." + target.attr)]
    if isinstance(target, ast.Subscript):
        root = target.value
        while isinstance(root, (ast.Subscript, ast.Attribute)):
            root = root.value
        return [(root.id if isinstance(root, ast.Name) else "?") + "[]"]
    return ["?"]


def _walk_local(nodes):
    """Walk statements/expressions without entering nested scopes."""
    stack = list(reversed(list(nodes)))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def _is_docstring(stmt):
    return isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) \
        and isinstance(stmt.value.value, str)


def _is_main_guard(test):
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    sides = [test.left, test.comparators[0]]
    has_name = any(isinstance(s, ast.Name) and s.id == "__name__" for s in sides)
    has_main = any(isinstance(s, ast.Constant) and s.value == "__main__" for s in sides)
    return has_name and has_main and isinstance(test.ops[0], ast.Eq)


class _Usage(ast.NodeVisitor):
    """Names read / written / mutated by a piece of code, and the calls in it."""

    def __init__(self):
        self.reads = []
        self.writes = []
        self.mutates = []
        self.calls = []          # (ast.Call, enclosing scope kinds, names bound there)
        self.env_subscripts = []
        self._bound = []
        self._kinds = []

    def _is_bound(self, name):
        return any(name in s for s in self._bound)

    def _read(self, name):
        if not self._is_bound(name) and name not in self.reads:
            self.reads.append(name)

    def _write(self, name):
        if name not in self.writes:
            self.writes.append(name)

    def _mutate(self, name):
        if self._is_bound(name):
            return
        if name not in self.mutates:
            self.mutates.append(name)
        self._read(name)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load):
            self._read(node.id)
        elif not self._is_bound(node.id):
            self._write(node.id)

    def visit_Attribute(self, node):
        chain = consts.dotted(node)
        self_attr = chain is not None and chain.startswith("self.") and chain.count(".") == 1
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            if self_attr:
                self._write(chain)
                return
            root = node.value
            while isinstance(root, (ast.Attribute, ast.Subscript)):
                root = root.value
            if isinstance(root, ast.Name):
                self._mutate(root.id)
            self.visit(node.value)
        else:
            if self_attr:
                self._read(chain)
            else:
                self.visit(node.value)

    def visit_Subscript(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            root = node.value
            while isinstance(root, (ast.Attribute, ast.Subscript)):
                root = root.value
            if isinstance(root, ast.Name):
                self._mutate(root.id)
        elif consts.dotted(node.value) == "os.environ":
            self.env_subscripts.append(node)
        self.visit(node.value)
        self.visit(node.slice)

    def visit_AugAssign(self, node):
        if isinstance(node.target, ast.Name):
            self._read(node.target.id)
            self._write(node.target.id)
        else:
            self.visit(node.target)
        self.visit(node.value)

    def visit_Call(self, node):
        bound = frozenset().union(*self._bound) if self._bound else frozenset()
        self.calls.append((node, tuple(self._kinds), bound))
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in MUTATORS \
                and isinstance(func.value, ast.Name):
            self._mutate(func.value.id)
        self.generic_visit(node)

    def _comprehension(self, node, elements):
        bound = set()
        self._bound.append(bound)
        self._kinds.append("comprehension")
        for gen in node.generators:
            self.visit(gen.iter)
            for sub in ast.walk(gen.target):
                if isinstance(sub, ast.Name):
                    bound.add(sub.id)
            for cond in gen.ifs:
                self.visit(cond)
        for element in elements:
            self.visit(element)
        self._bound.pop()
        self._kinds.pop()

    def visit_ListComp(self, node):
        self._comprehension(node, [node.elt])

    visit_SetComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp

    def visit_DictComp(self, node):
        self._comprehension(node, [node.key, node.value])

    def visit_Lambda(self, node):
        args = node.args
        for default in list(args.defaults) + [d for d in args.kw_defaults if d is not None]:
            self.visit(default)
        bound = {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs}
        if args.vararg:
            bound.add(args.vararg.arg)
        if args.kwarg:
            bound.add(args.kwarg.arg)
        self._bound.append(bound)
        self._kinds.append("lambda")
        self.visit(node.body)
        self._bound.pop()
        self._kinds.pop()

    def visit_FunctionDef(self, node):
        # a nested def binds its name; decorators and defaults are evaluated here
        self._write(node.name)
        for dec in node.decorator_list:
            self.visit(dec)
        for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]:
            self.visit(default)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self._write(node.name)
        for dec in node.decorator_list:
            self.visit(dec)
        for base in node.bases:
            self.visit(base)

    def visit_Import(self, node):
        for alias in node.names:
            self._write(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node):
        for alias in node.names:
            if alias.name != "*":
                self._write(alias.asname or alias.name)

    def visit_ExceptHandler(self, node):
        if node.type is not None:
            self.visit(node.type)
        if node.name:
            self._write(node.name)

    def visit_arg(self, node):
        self._write(node.arg)

    def visit_MatchAs(self, node):
        if node.name:
            self._write(node.name)
        self.generic_visit(node)

    def visit_MatchStar(self, node):
        if node.name:
            self._write(node.name)

    def visit_MatchMapping(self, node):
        if node.rest:
            self._write(node.rest)
        self.generic_visit(node)


# ---------------------------------------------------------------------------
# per-function scope facts used for call resolution
# ---------------------------------------------------------------------------

class _Scope:
    def __init__(self, analyzer, module, func, body, script=False):
        self.analyzer = analyzer
        self.module = module
        self.func = func
        self.cls = func.cls if func is not None else None
        self.script = script
        self.params = []
        self.assigned = {}
        self.local_imports = {}
        self.local_defs = {}
        self.local_classes = {}
        self.types = {}
        self.aliases = {}
        self.external_values = {}
        parent = getattr(func, "parent_func", None) if func is not None else None
        self.outer = analyzer.scope_for(parent) if parent is not None else None
        self._scan(body)

    def _scan(self, body):
        project = self.analyzer.project
        func = self.func
        if func is not None:
            args = func.node.args
            for a in args.posonlyargs + args.args + args.kwonlyargs:
                self.params.append(a.arg)
            if args.vararg:
                self.params.append(args.vararg.arg)
            if args.kwarg:
                self.params.append(args.kwarg.arg)
        pkg = self.module.package_parts()
        candidates = []
        for node in _walk_local(body):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not self.script:
                    prefix = (func.qualname + ".<locals>.") if func is not None else ""
                    self.local_defs[node.name] = FuncInfo(
                        self.module, prefix + node.name, node,
                        cls=None, parent_func=func)
            elif isinstance(node, ast.ClassDef):
                if not self.script:
                    self.local_classes[node.name] = node
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                if not self.script:
                    for local, binding in import_bindings(node, pkg):
                        if local != "*":
                            self.local_imports[local] = binding
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                self.assigned[node.id] = self.assigned.get(node.id, 0) + 1
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name):
                candidates.append((node.targets[0].id, node.value))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                    and node.value is not None:
                candidates.append((node.target.id, node.value))
        # single-assignment locals whose type or callable target is evident
        for name, value in candidates:
            if self.assigned.get(name, 0) != 1 or name in self.params:
                continue
            if isinstance(value, ast.Call):
                inner = value
                while isinstance(inner.func, ast.Attribute) and isinstance(inner.func.value, ast.Call):
                    inner = inner.func.value          # A(...).to(...).eval() -> A(...)
                dotted_name = consts.dotted(inner.func)
                head = dotted_name.split(".")[0] if dotted_name else None
                if dotted_name and not (head in self.assigned or head in self.params):
                    res = self.lookup(dotted_name)
                    if res.kind == "class" and inner is value:
                        self.types[name] = res.info
                    elif res.kind == "external":
                        self.external_values[name] = res.dotted
            else:
                dotted_name = consts.dotted(value)
                if dotted_name:
                    res = self.lookup(dotted_name)
                    if res is not None and res.kind == "function":
                        self.aliases[name] = res.info
        # annotated parameters
        if func is not None:
            args = func.node.args
            for a in args.posonlyargs + args.args + args.kwonlyargs:
                cls = self._annotation_class(a.annotation)
                if cls is not None:
                    self.types[a.arg] = cls
        del project

    def _annotation_class(self, ann):
        if ann is None:
            return None
        if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
            try:
                ann = ast.parse(ann.value, mode="eval").body
            except SyntaxError:
                return None
        if isinstance(ann, ast.Subscript):  # Optional[X], list[X] -> only Optional-like
            base = consts.dotted(ann.value) or ""
            if base.split(".")[-1] in ("Optional", "Annotated", "Final", "ClassVar"):
                inner = ann.slice
                if isinstance(inner, ast.Tuple) and inner.elts:
                    inner = inner.elts[0]
                return self._annotation_class(inner)
            return None
        if isinstance(ann, ast.BinOp) and isinstance(ann.op, ast.BitOr):
            return self._annotation_class(ann.left) or self._annotation_class(ann.right)
        dotted_name = consts.dotted(ann)
        if dotted_name:
            res = self.lookup(dotted_name)
            if res is not None and res.kind == "class":
                return res.info
        return None

    def is_local(self, name):
        return name in self.params or name in self.assigned

    def is_variable(self, name):
        """True for names that hold run-time values in this or an enclosing function."""
        scope = self
        while scope is not None:
            if scope.is_local(name):
                return True
            scope = scope.outer
        return False

    def lookup(self, dotted_name):
        """Resolve a dotted name through local imports then module scope."""
        project = self.analyzer.project
        head = dotted_name.split(".")[0]
        scope = self
        while scope is not None:
            if head in scope.local_imports:
                return project.resolve_dotted(self.module, dotted_name,
                                              local=scope.local_imports)
            scope = scope.outer
        return project.resolve_dotted(self.module, dotted_name)

    def find_local_def(self, name):
        scope = self
        while scope is not None:
            if name in scope.local_defs:
                return scope.local_defs[name]
            scope = scope.outer
        return None


# ---------------------------------------------------------------------------
# flow construction
# ---------------------------------------------------------------------------

class _FlowBuilder:
    def __init__(self, analyzer, module, func, depth):
        self.an = analyzer
        self.project = analyzer.project
        self.module = module
        self.func = func
        self.depth = depth
        self.script = func is None
        self.key = func.key if func is not None else module.relpath
        self.fid = short_id("f_", self.key if func is not None else module.relpath + "::<module>")
        self.root_path = (func.key if func is not None else module.relpath + "::<module>")
        self.nodes = {}
        self.order = []
        self._ordinals = {}
        self.body = list(func.node.body) if func is not None else list(module.tree.body)
        self.scope = analyzer.scope_for(func) if func is not None else \
            _Scope(analyzer, module, None, self.body, script=True)
        self.skipped = {"imports": 0, "defs": 0}

    # -- node creation -------------------------------------------------------
    def _new(self, kind, key, block_path, parent, own, line, end_line, label, code=None,
             path=None):
        if path is None:
            count = self._ordinals.get((block_path, key), 0)
            self._ordinals[(block_path, key)] = count + 1
            seg = key if count == 0 else "%s#%d" % (key, count)
            path = block_path + "/" + seg
        nid = short_id("n_", path)
        salt = 0
        while nid in self.an.node_ids:
            # hash collision: keep ids unique and deterministic
            salt += 1
            nid = short_id("n_", "%s|dup%d" % (path, salt))
        self.an.node_ids.add(nid)
        if code is None:
            code = self.module.text(line, end_line)
        if len(code) > 4000:
            code = code[:4000] + "\n…"
        node = {
            "id": nid, "flow": self.fid, "path": path, "kind": kind,
            "parent": parent, "order": 0, "label": label, "title": "",
            "titleBasis": "", "code": code,
            "source": [{"file": self.module.relpath, "line": line, "endLine": end_line}],
            "comments": [], "reads": [], "writes": [], "mutates": [],
            "calls": [], "params": [], "io": [], "condition": None,
            "certainty": "static", "flags": [], "digest": {},
            "_own": own or [], "_children": [],
        }
        self.nodes[nid] = node
        self.order.append(nid)
        if parent is not None:
            siblings = self.nodes[parent]["_children"]
            node["order"] = len(siblings)
            siblings.append(nid)
        return node

    def _attach_comments(self, node, line, skip_leading=False):
        comments = []
        if not skip_leading:
            comments.extend(_clean_comment(c) for c in self.module.leading_comments(line))
        inline = self.module.comments.get(line)
        if inline is not None and not inline[1]:
            comments.append(_clean_comment(inline[0]))
        node["comments"] = [c for c in comments if c]
        if node["comments"] and not node["title"]:
            node["title"] = _short(" ".join(node["comments"]), 200)
            node["titleBasis"] = "comment"

    # -- flow ----------------------------------------------------------------
    def build(self):
        func = self.func
        if func is not None:
            fnode = func.node
            sig = "(%s)" % _text(fnode.args, 300)
            label = "%s%s" % (func.qualname.split(".<locals>.")[-1], _short(sig, 80))
            root = self._new("entry", "", "", None, [fnode.args] + list(fnode.decorator_list),
                             func.line, fnode.lineno, label,
                             code="def %s%s" % (fnode.name, sig), path=self.root_path)
            root["source"] = [{"file": self.module.relpath, "line": func.line,
                               "endLine": func.end_line}]
            root["writes"] = list(self.scope.params)
            root["title"] = _first_sentence(func.doc)
            root["titleBasis"] = "docstring" if root["title"] else ""
            root["params"] = self._signature_params(fnode.args)
        else:
            label = "script %s" % self.module.relpath
            end = len(self.module.lines) or 1
            root = self._new("entry", "", "", None, [], 1, end, label, code="",
                             path=self.root_path)
            doc = ast.get_docstring(self.module.tree, clean=True) or ""
            root["title"] = _first_sentence(doc)
            root["titleBasis"] = "docstring" if root["title"] else ""
        self.root = root
        self._block(self.body, self.root_path, root["id"])
        return self

    def _signature_params(self, args):
        out = []
        positional = args.posonlyargs + args.args
        defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
        pairs = list(zip(positional, defaults)) + list(zip(args.kwonlyargs, args.kw_defaults))
        for a, default in pairs:
            if default is None:
                continue
            ok, value = consts.fold(default, self._const_lookup)
            entry = {"name": a.arg, "origin": "default", "code": _text(default, 120)}
            if ok:
                entry["value"] = consts.jsonable(value)
            out.append(entry)
        return out

    def _const_lookup(self, dotted_name):
        head = dotted_name.split(".")[0]
        if self.scope.is_variable(head) and not self.script:
            return False, None
        scope = self.scope
        while scope is not None:
            if head in scope.local_imports:
                res = self.project.resolve_dotted(self.module, dotted_name,
                                                  local=scope.local_imports)
                if res.kind == "constant":
                    return res.module.const_value(res.name)
                return False, None
            scope = scope.outer
        return self.project.const_lookup(self.module, dotted_name)

    # -- blocks --------------------------------------------------------------
    def _first_line(self, stmt):
        line = stmt.lineno
        for dec in getattr(stmt, "decorator_list", []) or []:
            line = min(line, dec.lineno)
        return line

    def _block_start(self, stmt):
        line = self._first_line(stmt)
        return line - len(self.module.leading_comments(line))

    def _skippable(self, stmt, top):
        if _is_docstring(stmt) or isinstance(stmt, (ast.Pass, ast.Global, ast.Nonlocal)):
            return True
        if isinstance(stmt, ast.AnnAssign) and stmt.value is None:
            return True
        if self.script and top:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                self.skipped["imports"] += 1
                return True
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.skipped["defs"] += 1
                return True
        return False

    def _block(self, stmts, block_path, parent):
        top = self.script and parent == self.root["id"]
        # A continued test can end on its first statement's line. The AST's
        # column is a UTF-8 byte offset. Keep that fact even for a saved graph.
        if stmts and self.nodes[parent]["kind"] in ("arm", "loop", "with"):
            first = stmts[0]
            prefix = self.module.lines[first.lineno - 1].encode("utf-8")[:first.col_offset]
            if prefix.rstrip().endswith(b":"):
                self.nodes[parent]["bodySharesLine"] = first.lineno
        live = [s for s in stmts if not self._skippable(s, top)]
        if not live:
            return
        paragraphs = [[live[0]]]
        for prev, stmt in zip(live, live[1:]):
            gap = self._block_start(stmt) - getattr(prev, "end_lineno", prev.lineno)
            if gap > 1:
                paragraphs.append([stmt])
            else:
                paragraphs[-1].append(stmt)
        grouping = self.an.config.get("groupByComments", True) and len(paragraphs) > 1
        # a long block is read in stages: its paragraphs, commented or not
        plain = grouping and len(live) >= PARAGRAPH_MIN_BLOCK
        for para in paragraphs:
            first_line = self._first_line(para[0])
            lead = self.module.leading_comments(first_line)
            if grouping and len(para) >= 2 and (lead or plain):
                key = "group(%s)" % self._stmt_key(para[0])
                start = first_line - len(lead)
                end = getattr(para[-1], "end_lineno", para[-1].lineno)
                label = _short(_clean_comment(lead[0]), 80) if lead else ""
                group = self._new("group", key, block_path, parent, [], start, end, label,
                                  code="\n".join(lead))
                group["flags"].append("interpretation")
                if lead:
                    group["comments"] = [_clean_comment(c) for c in lead]
                    group["title"] = _short(" ".join(group["comments"][1:]), 200)
                    group["titleBasis"] = "comment"
                    group["basis"] = "comment-paragraph"
                else:
                    group["basis"] = "paragraph"
                for i, stmt in enumerate(para):
                    self._stmt(stmt, block_path, group["id"], skip_leading=(i == 0))
                if not lead:
                    # no comment to name it by: named after what its steps call
                    group["label"] = stages.label_for(
                        [self.nodes[kid] for kid in group["_children"]])
                    group["titleBasis"] = "steps"
            else:
                for stmt in para:
                    self._stmt(stmt, block_path, parent)

    def _stmt_key(self, stmt):
        if isinstance(stmt, ast.Assign):
            names = []
            for t in stmt.targets:
                names.extend(_target_names(t))
            return "set(%s)" % ",".join(names)
        if isinstance(stmt, ast.AnnAssign):
            return "set(%s)" % ",".join(_target_names(stmt.target))
        if isinstance(stmt, ast.AugAssign):
            return "aug(%s)" % ",".join(_target_names(stmt.target))
        if isinstance(stmt, ast.Expr):
            value = stmt.value
            if isinstance(value, ast.Await):
                value = value.value
            if isinstance(value, ast.Call):
                name = consts.dotted(value.func)
                if name is None and isinstance(value.func, ast.Attribute):
                    name = "." + value.func.attr
                return "call(%s)" % (name or "?")
            if isinstance(value, (ast.Yield, ast.YieldFrom)):
                return "yield"
            if isinstance(value, ast.NamedExpr):
                return "set(%s)" % ",".join(_target_names(value.target))
            return "expr"
        if isinstance(stmt, ast.Return):
            return "return"
        if isinstance(stmt, ast.Raise):
            return "raise"
        if isinstance(stmt, ast.Break):
            return "break"
        if isinstance(stmt, ast.Continue):
            return "continue"
        if isinstance(stmt, ast.Assert):
            return "assert"
        if isinstance(stmt, ast.Delete):
            names = []
            for t in stmt.targets:
                names.extend(_target_names(t))
            return "del(%s)" % ",".join(names)
        if isinstance(stmt, ast.Import):
            return "import(%s)" % ",".join(a.asname or a.name for a in stmt.names)
        if isinstance(stmt, ast.ImportFrom):
            return "import(%s)" % ",".join(a.asname or a.name for a in stmt.names)
        if isinstance(stmt, ast.If):
            return "if(%s)" % ",".join(_names_in(stmt.test))
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            return "for(%s)" % ",".join(_target_names(stmt.target))
        if isinstance(stmt, ast.While):
            return "while(%s)" % ",".join(_names_in(stmt.test))
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            names = []
            for item in stmt.items:
                if item.optional_vars is not None:
                    names.extend(_target_names(item.optional_vars))
                else:
                    names.extend(_names_in(item.context_expr, 1))
            return "with(%s)" % ",".join(names)
        if isinstance(stmt, ast.Try) or type(stmt).__name__ == "TryStar":
            return "try"
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return "def(%s)" % stmt.name
        if isinstance(stmt, ast.ClassDef):
            return "class(%s)" % stmt.name
        if type(stmt).__name__ == "Match":
            return "match(%s)" % ",".join(_names_in(stmt.subject))
        return "stmt(%s)" % type(stmt).__name__

    # -- statements ----------------------------------------------------------
    def _stmt(self, stmt, block_path, parent, skip_leading=False):
        key = self._stmt_key(stmt)
        line = self._first_line(stmt)
        end = getattr(stmt, "end_lineno", stmt.lineno)
        tname = type(stmt).__name__

        if isinstance(stmt, ast.If):
            cond = _text(stmt.test)
            main = _is_main_guard(stmt.test)
            label = "if run as a script" if main else "if " + _short(cond, 64)
            node = self._new("branch", key, block_path, parent, [stmt.test], line, end, label,
                             code=self._header_text(stmt, stmt.body))
            node["condition"] = cond
            if main:
                node["flags"].append("main-guard")
            self._attach_comments(node, line, skip_leading)
            self._analyze_own(node)
            self._arm(node, "then", "then", stmt.body, None)
            orelse = stmt.orelse
            while len(orelse) == 1 and isinstance(orelse[0], ast.If):
                inner = orelse[0]
                self._arm(node, "elif", "elif " + _short(_text(inner.test), 60),
                          inner.body, inner.test, line=inner.lineno)
                orelse = inner.orelse
            if orelse:
                self._arm(node, "else", "else", orelse, None)
            self._mark_guard(node)
            return node

        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            label = "for %s in %s" % (_short(_text(stmt.target), 28), _short(_text(stmt.iter), 44))
            node = self._new("loop", key, block_path, parent, [stmt.target, stmt.iter],
                             line, end, label, code=self._header_text(stmt, stmt.body))
            node["condition"] = "each %s in %s" % (_text(stmt.target, 60), _text(stmt.iter, 120))
            self._attach_comments(node, line, skip_leading)
            self._analyze_own(node)
            self._block(stmt.body, node["path"], node["id"])
            if stmt.orelse:
                self._arm(node, "else", "after loop (no break)", stmt.orelse, None)
            return node

        if isinstance(stmt, ast.While):
            cond = _text(stmt.test)
            node = self._new("loop", key, block_path, parent, [stmt.test], line, end,
                             "while " + _short(cond, 60),
                             code=self._header_text(stmt, stmt.body))
            node["condition"] = cond
            self._attach_comments(node, line, skip_leading)
            self._analyze_own(node)
            self._block(stmt.body, node["path"], node["id"])
            if stmt.orelse:
                self._arm(node, "else", "after loop (no break)", stmt.orelse, None)
            return node

        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            own = []
            for item in stmt.items:
                own.append(item.context_expr)
                if item.optional_vars is not None:
                    own.append(item.optional_vars)
            items = ", ".join(
                _text(i.context_expr, 60) + (" as " + _text(i.optional_vars, 30)
                                             if i.optional_vars is not None else "")
                for i in stmt.items)
            node = self._new("with", key, block_path, parent, own, line, end,
                             "with " + _short(items, 64),
                             code=self._header_text(stmt, stmt.body))
            self._attach_comments(node, line, skip_leading)
            self._analyze_own(node)
            self._block(stmt.body, node["path"], node["id"])
            return node

        if isinstance(stmt, ast.Try) or tname == "TryStar":
            node = self._new("try", key, block_path, parent, [], line, end, "try",
                             code="try:")
            self._attach_comments(node, line, skip_leading)
            self._arm(node, "body", "try", stmt.body, None)
            for handler in stmt.handlers:
                what = _text(handler.type, 60) if handler.type is not None else ""
                label = "except " + what if what else "except (anything)"
                if handler.name:
                    label += " as " + handler.name
                arm = self._arm(node, "except(%s)" % (what or "*"), label, handler.body,
                                handler, line=handler.lineno)
                if not handler.body or all(isinstance(s, ast.Pass) for s in handler.body):
                    arm["flags"].append("swallows-error")
                    node["flags"].append("guard")
            if stmt.orelse:
                self._arm(node, "else", "else (no error)", stmt.orelse, None)
            if stmt.finalbody:
                self._arm(node, "finally", "finally", stmt.finalbody, None)
            return node

        if tname == "Match":
            node = self._new("branch", key, block_path, parent, [stmt.subject], line, end,
                             "match " + _short(_text(stmt.subject), 60),
                             code=self._header_text(stmt, None))
            node["condition"] = _text(stmt.subject)
            self._attach_comments(node, line, skip_leading)
            self._analyze_own(node)
            for case in stmt.cases:
                label = "case " + _short(_text(case.pattern), 50)
                own = [case.pattern] + ([case.guard] if case.guard is not None else [])
                arm = self._arm(node, "case", label, case.body, None,
                                line=case.pattern.lineno, own=own)
                if case.guard is not None:
                    arm["condition"] = _text(case.guard)
            return node

        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            word = "class" if isinstance(stmt, ast.ClassDef) else "def"
            node = self._new("def", key, block_path, parent, [stmt], line, end,
                             "%s %s" % (word, stmt.name),
                             code=self.module.text(stmt.lineno, stmt.lineno))
            node["title"] = _first_sentence(ast.get_docstring(stmt, clean=True) or "")
            node["titleBasis"] = "docstring" if node["title"] else ""
            self._attach_comments(node, line, skip_leading)
            self._analyze_own(node)
            return node

        kind = "step"
        if isinstance(stmt, ast.Return):
            kind = "return"
        elif isinstance(stmt, ast.Raise):
            kind = "raise"
        elif isinstance(stmt, ast.Break):
            kind = "break"
        elif isinstance(stmt, ast.Continue):
            kind = "continue"
        code = self.module.text(line, end)
        label = code if "\n" not in code else _text(stmt, 400)
        inline = self.module.comments.get(line)
        if inline is not None and not inline[1] and label.endswith(inline[0]):
            label = label[:-len(inline[0])].rstrip()      # the comment is shown as the title
        node = self._new(kind, key, block_path, parent, [stmt], line, end,
                         _short(label, 72), code=code)
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            node["flags"].append("import")
        if isinstance(stmt, ast.Assert):
            node["flags"].append("guard")
            node["condition"] = _text(stmt.test)
        self._attach_comments(node, line, skip_leading)
        self._analyze_own(node, primary=self._primary_call(stmt))
        return node

    def _header_text(self, stmt, body):
        line = stmt.lineno
        end = line
        if body:
            end = max(line, body[0].lineno - 1)
            # do not swallow comment lines that belong to the first body statement
            while end > line and self.module.lines[end - 1].lstrip().startswith("#"):
                end -= 1
            while end > line and not self.module.lines[end - 1].strip():
                end -= 1
        return self.module.text(line, end)

    def _arm(self, branch, key, label, body, own_node, line=None, own=None):
        if own is None:
            own = [own_node] if isinstance(own_node, ast.expr) else []
        if body:
            start = line or self._block_start(body[0])
            end = getattr(body[-1], "end_lineno", body[-1].lineno)
        else:
            start = end = line or branch["source"][0]["line"]
        if isinstance(own_node, ast.ExceptHandler):
            own = [own_node.type] if own_node.type is not None else []
        arm = self._new("arm", key, branch["path"], branch["id"], own, start, end, label,
                        code=self.module.text(line, line) if line else "")
        if isinstance(own_node, ast.expr):
            arm["condition"] = _text(own_node)
        if own:
            self._analyze_own(arm)
        if isinstance(own_node, ast.ExceptHandler) and own_node.name:
            arm["writes"].append(own_node.name)
        self._block(body, arm["path"], arm["id"])
        return arm

    def _mark_guard(self, branch):
        """Flag branches whose arm is only an early exit (assumption / silent skip)."""
        for arm_id in branch["_children"]:
            arm = self.nodes[arm_id]
            kids = [self.nodes[c] for c in arm["_children"]]
            if kids and kids[-1]["kind"] in TERMINAL_KINDS and len(kids) <= 3 \
                    and all(k["kind"] in TERMINAL_KINDS or k["kind"] == "step" for k in kids):
                if "guard" not in branch["flags"]:
                    branch["flags"].append("guard")
                branch["guardExit"] = kids[-1]["kind"]
                return

    def _primary_call(self, stmt):
        value = getattr(stmt, "value", None)
        if isinstance(value, ast.Await):
            value = value.value
        return value if isinstance(value, ast.Call) else None

    # -- usage / calls / params ---------------------------------------------
    def _analyze_own(self, node, primary=None):
        usage = _Usage()
        for part in node["_own"]:
            usage.visit(part)
        node["_names"] = list(usage.reads)
        node["reads"] = [r for r in usage.reads
                         if r.startswith("self.") or self.scope.is_variable(r)]
        node["writes"] = list(dict.fromkeys(node["writes"] + usage.writes))
        # only run-time values can be changed in place (`cv2.resize(...)` is not a mutation of cv2)
        node["mutates"] = [m for m in usage.mutates
                           if m.startswith("self.") or self.scope.is_variable(m)]
        seen_literals = set()
        for call, kinds, bound in usage.calls:
            entry = self._resolve_call(call, bound)
            entry["line"] = call.lineno
            if "lambda" in kinds:
                entry["deferred"] = True
            elif kinds:
                entry["repeated"] = True
            if call is primary:
                entry["primary"] = True
            node["calls"].append(entry)
            self._call_side_effects(node, call, entry, seen_literals)
            self._callbacks(node, call, entry)
        for sub in usage.env_subscripts:
            ok, name = consts.fold(sub.slice, self._const_lookup)
            self._add_env(node, name if ok and isinstance(name, str) else None,
                          _text(sub.slice, 60), None, None)
        self._constants_read(node)
        self._loose_literals(node, seen_literals)
        self._finish_node(node, primary)

    def _finish_node(self, node, primary):
        calls = node["calls"]
        for entry in calls:
            res = entry["resolution"]
            if res == "dynamic":
                if "dynamic" not in node["flags"]:
                    node["flags"].append("dynamic")
                node["certainty"] = "unknown"
                self.an.diagnostic("warning", "dynamic-call",
                                   "dynamic call `%s`: %s" % (entry["expr"], entry.get("note", "")),
                                   node=node["id"], file=self.module.relpath, line=entry["line"])
            elif res == "unresolved":
                if "unresolved" not in node["flags"]:
                    node["flags"].append("unresolved")
                if node["certainty"] == "static":
                    node["certainty"] = "unknown"
                self.an.diagnostic("info", "unresolved-call",
                                   "cannot resolve `%s`: %s" % (entry["expr"], entry.get("note", "")),
                                   node=node["id"], file=self.module.relpath, line=entry["line"])
            elif res == "external" and "external" not in node["flags"]:
                node["flags"].append("external")
            if entry.get("certainty") == "inferred" and node["certainty"] == "static":
                node["certainty"] = "inferred"
        if node["io"] and "io" not in node["flags"]:
            node["flags"].append("io")
        if any(p["origin"] == "env" for p in node["params"]) and "env" not in node["flags"]:
            node["flags"].append("env")
        main = None
        for entry in calls:
            if entry.get("primary"):
                main = entry
        if main is not None and main["resolution"] == "project":
            node["label"] = ("return %s(…)" % main["name"]) if node["kind"] == "return" \
                else main["name"]
            info = main.get("_info")
            doc = _first_sentence(info.doc) if info is not None else ""
            if doc:
                node["title"] = doc
                node["titleBasis"] = "docstring of " + main["name"]
            node["flags"].append("call")
        elif any(e["resolution"] == "project" and e.get("flow") for e in calls):
            node["flags"].append("call")

    def _resolve_call(self, call, bound=frozenset()):
        func = call.func
        expr = _text(func, 100)
        entry = {"expr": expr, "name": expr.split(".")[-1], "resolution": "unresolved",
                 "target": None, "flow": None, "certainty": "static"}
        scope = self.scope
        project = self.project

        def as_project(info, certainty="static", note=None, bound=False, ctor=False):
            entry["resolution"] = "project"
            entry["target"] = info.key
            entry["name"] = info.qualname.split(".<locals>.")[-1]
            entry["certainty"] = certainty
            entry["_info"] = info
            if note:
                entry["note"] = note
            risky = [d for d in info.decorators if d.split("(")[0] not in BENIGN_DECORATORS]
            if risky:
                entry["certainty"] = "inferred"
                entry["note"] = ((note + "; ") if note else "") + \
                    "decorated with @%s (wrapper not analyzed)" % ", @".join(risky)
            entry["args"], entry["_arg_names"] = self._map_args(call, info, bound or ctor)
            entry["flow"] = self.an.request_flow(info, self.depth + 1, entry)
            return entry

        def as_class(cls, certainty="static", note=None):
            init = project.find_method(cls, "__init__")
            if init is not None:
                as_project(init, certainty, note, ctor=True)
                entry["name"] = cls.name
                entry["constructs"] = "%s::%s" % (cls.module.relpath, cls.name)
                return entry
            entry["resolution"] = "project"
            entry["target"] = "%s::%s" % (cls.module.relpath, cls.name)
            entry["name"] = cls.name
            entry["certainty"] = certainty
            entry["note"] = "constructs %s (no __init__ defined in the project)" % cls.name
            return entry

        def as_external(dotted_name):
            entry["resolution"] = "external"
            entry["target"] = dotted_name
            lib = dotted_name.split(".")[0]
            entry["library"] = lib
            if lib in STDLIB:
                entry["stdlib"] = True
            if dotted_name in DYNAMIC_EXTERNAL:
                entry["resolution"] = "dynamic"
                entry["certainty"] = "unknown"
                entry["note"] = DYNAMIC_EXTERNAL[dotted_name]
            return entry

        def from_resolution(res, certainty="static", bound=False):
            if res.kind == "function":
                return as_project(res.info, certainty, bound=bound)
            if res.kind == "class":
                return as_class(res.info, certainty)
            if res.kind == "external":
                return as_external(res.dotted)
            return None

        def as_method(receiver, attr, note=None):
            entry["resolution"] = "method"
            entry["receiver"] = receiver
            entry["certainty"] = "unknown"
            entry["note"] = note or "method of a value whose type is not known statically"
            if attr not in COMMON_METHOD_NAMES and not attr.startswith("__"):
                cands = project.classes_defining(attr)
                if cands:
                    entry["candidates"] = sorted(c.key for c in cands)
                    if len(cands) == 1:
                        info = cands[0]
                        entry["_info"] = info
                        entry["args"], entry["_arg_names"] = self._map_args(call, info, True)
                        entry["flow"] = self.an.request_flow(info, self.depth + 1, entry)
                        entry["note"] = "candidate by method name only: %s" % info.key
            return entry

        # ---- plain name --------------------------------------------------
        def as_external_value(root, rest):
            made_by = scope.external_values[root]
            as_external(made_by + "()" + ("." + rest if rest else ""))
            if entry["resolution"] == "external":
                entry["certainty"] = "inferred"
                entry["note"] = "`%s` is an object created by %s" % (root, made_by)
            return entry

        if isinstance(func, ast.Name):
            name = func.id
            if name in bound:
                entry["resolution"] = "dynamic"
                entry["certainty"] = "unknown"
                entry["note"] = "calls the value bound to `%s` by a comprehension or lambda" % name
                return entry
            local = scope.find_local_def(name)
            if local is not None:
                return as_project(local)
            if name in scope.aliases:
                return as_project(scope.aliases[name], "inferred",
                                  "`%s` is a local alias of %s" % (name, scope.aliases[name].qualname))
            if name in scope.types and scope.is_local(name):
                method = project.find_method(scope.types[name], "__call__")
                if method is not None:
                    return as_project(method, "inferred", "instance call", bound=True)
                return as_method(name, "__call__")
            if name in scope.external_values and scope.is_local(name):
                return as_external_value(name, "")
            if scope.is_local(name) and name not in scope.local_imports:
                entry["resolution"] = "dynamic"
                entry["certainty"] = "unknown"
                what = "parameter" if name in scope.params else "local variable"
                entry["note"] = "calls a value held in %s `%s`; the target is decided at run time" \
                    % (what, name)
                return entry
            res = scope.lookup(name)
            hit = from_resolution(res)
            if hit is not None:
                return hit
            if res.kind == "constant":
                self._dispatch_candidates(entry, res, None)
                entry["resolution"] = "dynamic"
                entry["certainty"] = "unknown"
                entry.setdefault("note", "calls the module-level value `%s`" % name)
                return entry
            if name in DYNAMIC_BUILTINS:
                entry["resolution"] = "dynamic"
                entry["certainty"] = "unknown"
                entry["note"] = DYNAMIC_BUILTINS[name]
                return entry
            if name in BUILTIN_NAMES:
                entry["resolution"] = "builtin"
                return entry
            entry["note"] = res.note or "name not found in the project (star import or injected global?)"
            return entry

        # ---- attribute chain ---------------------------------------------
        if isinstance(func, ast.Attribute):
            attr = func.attr
            chain = consts.dotted(func)
            if chain is not None:
                parts = chain.split(".")
                root = parts[0]
                if root in bound:
                    return as_method(".".join(parts[:-1]), attr)
                if root in scope.external_values and scope.is_local(root):
                    return as_external_value(root, ".".join(parts[1:]))
                if root in ("self", "cls") and scope.cls is not None and root in scope.params[:1]:
                    if len(parts) == 2:
                        method = project.find_method(scope.cls, attr)
                        if method is not None:
                            return as_project(method, "inferred",
                                              "dispatches on %s; a subclass may override it" % root,
                                              bound=True)
                    return as_method(".".join(parts[:-1]), attr)
                if root in scope.types and scope.is_local(root):
                    if len(parts) == 2:
                        method = project.find_method(scope.types[root], attr)
                        if method is not None:
                            return as_project(method, "inferred",
                                              "`%s` is a %s (from its constructor or annotation)"
                                              % (root, scope.types[root].name), bound=True)
                    return as_method(".".join(parts[:-1]), attr)
                if scope.is_local(root) and root not in scope.local_imports \
                        and scope.find_local_def(root) is None:
                    return as_method(".".join(parts[:-1]), attr)
                res = scope.lookup(chain)
                hit = from_resolution(res)
                if hit is not None:
                    return hit
                head = scope.lookup(root)
                if head.kind in ("constant",):
                    return as_method(".".join(parts[:-1]), attr,
                                     "method of the module-level value `%s`" % root)
                if head.kind == "unknown" and root in BUILTIN_NAMES:
                    entry["resolution"] = "builtin"
                    return entry
                if head.kind in ("module", "class", "function"):
                    entry["note"] = res.note or "`%s` not found in %s" % (
                        ".".join(parts[1:]), head.module.relpath if head.module else root)
                    return entry
                if head.kind == "unknown":
                    entry["note"] = head.note or "`%s` is not defined or imported here" % root
                    return entry
                return as_method(".".join(parts[:-1]), attr)
            receiver = func.value
            if isinstance(receiver, ast.Call) and isinstance(receiver.func, ast.Name) \
                    and receiver.func.id == "super" and scope.cls is not None:
                for base in scope.cls.bases:
                    if not base:
                        continue
                    bres = scope.lookup(base)
                    if bres.kind == "class":
                        method = project.find_method(bres.info, attr)
                        if method is not None:
                            return as_project(method, "inferred", "via super()", bound=True)
                return as_method("super()", attr, "base-class method outside the project")
            if isinstance(receiver, (ast.Constant, ast.JoinedStr, ast.List, ast.Dict,
                                     ast.Tuple, ast.Set, ast.ListComp, ast.DictComp)):
                entry["resolution"] = "builtin"
                return entry
            return as_method(_text(receiver, 60), attr)

        # ---- anything else is decided at run time --------------------------
        entry["resolution"] = "dynamic"
        entry["certainty"] = "unknown"
        if isinstance(func, ast.Subscript):
            entry["note"] = "dispatch through a lookup table"
            base = consts.dotted(func.value)
            if base:
                res = scope.lookup(base)
                if res.kind == "constant":
                    self._dispatch_candidates(entry, res, func)
        elif isinstance(func, ast.Call):
            inner = consts.dotted(func.func) or ""
            if inner == "getattr":
                entry["note"] = "getattr() dispatch: the attribute name is computed at run time"
            else:
                entry["note"] = "calls the result of `%s(...)`" % (inner or "an expression")
        else:
            entry["note"] = "calls the result of an expression"
        return entry

    def _dispatch_candidates(self, entry, res, func):
        """A module-level dict/list of project functions: list possible targets."""
        info = res.module.constants.get(res.name)
        if info is None:
            return
        values = []
        if isinstance(info.node, ast.Dict):
            values = info.node.values
        elif isinstance(info.node, (ast.List, ast.Tuple)):
            values = info.node.elts
        cands = []
        for value in values:
            name = consts.dotted(value)
            if not name:
                continue
            target = self.project.resolve_dotted(res.module, name)
            if target.kind == "function":
                cands.append(target.info)
        if cands:
            entry["candidates"] = sorted({c.key for c in cands})
            entry["note"] = "dispatch table `%s`: one of %d project functions" % (
                res.name, len(entry["candidates"]))
            entry["candidateFlows"] = []
            for info2 in sorted(cands, key=lambda c: c.key):
                fid = self.an.request_flow(info2, self.depth + 1, None)
                if fid and fid not in entry["candidateFlows"]:
                    entry["candidateFlows"].append(fid)

    def _map_args(self, call, info, bound):
        fargs = info.node.args
        names = [a.arg for a in fargs.posonlyargs + fargs.args]
        if bound and info.binds_first_arg and names:
            names = names[1:]
        mapping = {}
        simple = {}
        for i, arg in enumerate(call.args):
            if isinstance(arg, ast.Starred):
                mapping["*"] = _text(arg.value, 60)
                break
            if i < len(names):
                param = names[i]
            elif fargs.vararg is not None:
                param = "*" + fargs.vararg.arg
            else:
                param = "#%d" % i
            mapping[param] = _text(arg, 80)
            if isinstance(arg, ast.Name) and not param.startswith(("*", "#")):
                simple[param] = arg.id
        for kw in call.keywords:
            if kw.arg is None:
                mapping["**"] = _text(kw.value, 60)
                continue
            mapping[kw.arg] = _text(kw.value, 80)
            if isinstance(kw.value, ast.Name):
                simple[kw.arg] = kw.value.id
        return mapping, simple

    def _callbacks(self, node, call, entry):
        """Project functions passed as arguments (callbacks, pool.map targets)."""
        values = list(call.args) + [kw.value for kw in call.keywords]
        for value in values:
            name = consts.dotted(value)
            if not name:
                continue
            head = name.split(".")[0]
            local = self.scope.find_local_def(name) if "." not in name else None
            info = None
            if local is not None:
                info = local
            elif not self.scope.is_local(head) or head in self.scope.local_imports:
                res = self.scope.lookup(name)
                if res.kind == "function":
                    info = res.info
            if info is None:
                continue
            cb = {"expr": name, "name": info.qualname.split(".<locals>.")[-1],
                  "resolution": "project", "target": info.key, "certainty": "inferred",
                  "via": "callback", "passedTo": entry["expr"], "line": value.lineno,
                  "note": "passed as an argument to `%s`; whether and how often it is called "
                          "is decided there" % entry["expr"],
                  "_info": info, "args": {}, "_arg_names": {}}
            cb["flow"] = self.an.request_flow(info, self.depth + 1, cb)
            node["calls"].append(cb)

    def _call_side_effects(self, node, call, entry, seen_literals):
        """Record literal arguments, data reads/writes and env knobs of one call."""
        res = entry["resolution"]
        api = None
        if res in ("external", "dynamic") and entry.get("target"):
            api = entry["target"]
        elif res == "builtin":
            api = entry["expr"]
        callee = entry["name"] if res == "project" else entry["expr"]
        # literal arguments = effective parameters fixed at this call site
        for i, arg in enumerate(call.args):
            if isinstance(arg, ast.Starred):
                continue
            ok, value = consts.fold(arg, None)
            if ok and not isinstance(arg, ast.Constant):
                ok = isinstance(arg, (ast.UnaryOp, ast.BinOp, ast.Tuple, ast.List))
            if ok and value is not None and value is not Ellipsis:
                mapped = None
                if res == "project" and entry.get("args"):
                    keys = [k for k in entry["args"] if not k.startswith(("*", "#"))]
                    mapped = keys[i] if i < len(keys) else None
                node["params"].append({
                    "name": "%s(%s)" % (callee, mapped or "#%d" % i),
                    "value": consts.jsonable(value), "origin": "literal-arg"})
                for sub in ast.walk(arg):
                    seen_literals.add(id(sub))
        for kw in call.keywords:
            if kw.arg is None:
                continue
            ok, value = consts.fold(kw.value, None)
            if ok:
                node["params"].append({
                    "name": "%s(%s=)" % (callee, kw.arg),
                    "value": consts.jsonable(value), "origin": "literal-arg"})
                for sub in ast.walk(kw.value):
                    seen_literals.add(id(sub))
        # environment knobs
        if api in ENV_CALLS and call.args:
            ok, name = consts.fold(call.args[0], self._const_lookup)
            default_node = call.args[1] if len(call.args) > 1 else None
            for kw in call.keywords:
                if kw.arg == "default":
                    default_node = kw.value
            self._add_env(node, name if ok and isinstance(name, str) else None,
                          _text(call.args[0], 80), default_node, call.args[0])
            return
        # data reads / writes
        mode = None
        target_index = 0
        if api == "open" or (api or "").endswith(".open") and api in ("io.open", "codecs.open", "gzip.open"):
            mode_node = call.args[1] if len(call.args) > 1 else None
            for kw in call.keywords:
                if kw.arg == "mode":
                    mode_node = kw.value
            if mode_node is None:
                mode = "read"
            else:
                ok, mval = consts.fold(mode_node, self._const_lookup)
                if ok and isinstance(mval, str):
                    mode = "write" if any(c in mval for c in "wax+") else "read"
                else:
                    mode = "open"
        elif api is not None:
            if api in IO_READ or api.startswith("pandas.read_"):
                mode = "read"
            elif api in IO_WRITE:
                mode = "write"
                target_index = IO_TARGET_ARG.get(api, 0)
        elif res == "method":
            if entry["name"] in IO_METHOD_READ:
                mode = "read"
            elif entry["name"] in IO_METHOD_WRITE:
                mode = "write"
        if mode is None:
            return
        target_node = None
        if len(call.args) > target_index:
            target_node = call.args[target_index]
        else:
            for kw in call.keywords:
                if kw.arg in ("file", "path", "fname", "filename", "fp", "f", "path_or_buf"):
                    target_node = kw.value
        item = {"mode": mode, "api": api or ("." + entry["name"]),
                "certainty": "static" if api is not None else "inferred"}
        if res == "method":
            item["on"] = entry.get("receiver")
        if target_node is not None:
            ok, value = consts.fold(target_node, self._const_lookup)
            if ok and isinstance(value, str):
                item["target"] = value
                item["targetKind"] = "literal"
            else:
                item["target"] = _text(target_node, 100)
                item["targetKind"] = "expression"
        elif res == "method":
            item["target"] = entry.get("receiver")
            item["targetKind"] = "receiver"
        node["io"].append(item)

    def _add_env(self, node, name, name_code, default_node, name_node):
        param = {"name": "env:%s" % (name if name is not None else name_code),
                 "origin": "env"}
        if name is None:
            param["note"] = "variable name is computed at run time"
        elif name_node is not None and not isinstance(name_node, ast.Constant):
            param["note"] = "name is assembled in code: %s" % _short(name_code, 60)
            if "obscured-name" not in node["flags"]:
                node["flags"].append("obscured-name")
        if default_node is not None:
            ok, value = consts.fold(default_node, self._const_lookup)
            param["default"] = consts.jsonable(value) if ok else _text(default_node, 80)
        else:
            param["default"] = None
        if not any(p["name"] == param["name"] for p in node["params"]):
            node["params"].append(param)

    def _constants_read(self, node):
        """Module-level constants this node reads, with their effective value."""
        if node["kind"] == "def":
            return
        for name in node["_names"]:
            if "." in name or (self.scope.is_variable(name) and not self.script):
                continue
            scope = self.scope
            shadowed = False
            while scope is not None:
                if name in scope.local_imports or name in scope.local_defs:
                    shadowed = True
                scope = scope.outer
            if shadowed:
                res = self.scope.lookup(name)
            else:
                res = self.project.resolve_in_module(self.module, name)
            if res.kind != "constant":
                continue
            if self.script and res.module is self.module:
                continue  # in a script flow these are ordinary variables
            info = res.module.constants[res.name]
            ok, value = res.module.const_value(res.name)
            param = {"name": res.name, "origin": "constant",
                     "source": {"file": res.module.relpath, "line": info.line,
                                "endLine": info.end_line},
                     "code": info.code}
            if ok:
                param["value"] = consts.jsonable(value)
            node["params"].append(param)
            self.an.used_files.add(res.module.relpath)
        for part in node["_own"]:
            for sub in ast.walk(part):
                if isinstance(sub, ast.Attribute) and isinstance(sub.ctx, ast.Load):
                    chain = consts.dotted(sub)
                    if not chain or chain.count(".") != 1:
                        continue
                    head = chain.split(".")[0]
                    if self.scope.is_local(head) and head not in self.scope.local_imports:
                        continue
                    res = self.scope.lookup(chain)
                    if res.kind != "constant":
                        continue
                    if any(p["name"] == chain for p in node["params"]):
                        continue
                    info = res.module.constants[res.name]
                    ok, value = res.module.const_value(res.name)
                    param = {"name": chain, "origin": "constant",
                             "source": {"file": res.module.relpath, "line": info.line,
                                        "endLine": info.end_line},
                             "code": info.code}
                    if ok:
                        param["value"] = consts.jsonable(value)
                    node["params"].append(param)
                    self.an.used_files.add(res.module.relpath)

    def _loose_literals(self, node, seen):
        """Numeric literals outside call arguments (thresholds, factors)."""
        if node["kind"] in ("def", "entry"):
            return
        skip = set(seen)
        for part in node["_own"]:
            for sub in ast.walk(part):
                if isinstance(sub, ast.Subscript):
                    for inner in ast.walk(sub.slice):
                        skip.add(id(inner))
                elif isinstance(sub, ast.JoinedStr):
                    for inner in ast.walk(sub):
                        skip.add(id(inner))
        values = []
        for part in node["_own"]:
            for sub in ast.walk(part):
                if id(sub) in skip or not isinstance(sub, ast.Constant):
                    continue
                v = sub.value
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    continue
                if v in (0, 1, -1, 2):
                    continue
                if v not in values:
                    values.append(v)
        for v in values[:12]:
            node["params"].append({"name": "literal", "value": consts.jsonable(v),
                                   "origin": "literal"})


# ---------------------------------------------------------------------------
# the analyzer
# ---------------------------------------------------------------------------

class Analyzer:
    def __init__(self, root, config=None):
        self.project = Project(root)
        self.config = dict(DEFAULT_CONFIG)
        self.config.update(config or {})
        self.flows = {}
        self.builders = {}
        self.pending = deque()
        self.requested = {}
        self.diagnostics = []
        self.node_ids = set()
        self.used_files = set()
        self._scopes = {}
        self._diag_seen = set()
        self._limit_hit = False

    def scope_for(self, func):
        key = func.key
        scope = self._scopes.get(key)
        if scope is None:
            scope = _Scope(self, func.module, func, list(func.node.body))
            self._scopes[key] = scope
        return scope

    def diagnostic(self, level, code, message, **where):
        key = (code, message, where.get("node"), where.get("file"), where.get("line"))
        if key in self._diag_seen:
            return
        self._diag_seen.add(key)
        entry = {"level": level, "code": code, "message": message}
        entry.update({k: v for k, v in where.items() if v is not None})
        self.diagnostics.append(entry)

    def request_flow(self, info, depth, entry):
        """Flow id for a project function, queuing its extraction when allowed."""
        fid = short_id("f_", info.key)
        if fid in self.requested:
            self.requested[fid] = (info, min(depth, self.requested[fid][1]))
            return fid
        if depth > self.config["maxDepth"] or len(self.requested) >= self.config["maxFlows"]:
            if entry is not None:
                entry["note"] = (entry.get("note", "") + "; " if entry.get("note") else "") + \
                    "not expanded (analysis depth/size limit)"
                entry["expand"] = "limit"
            self.diagnostic("info", "limit",
                            "%s not expanded: depth or flow limit reached" % info.key,
                            file=info.module.relpath, line=info.line)
            return None
        self.requested[fid] = (info, depth)
        self.pending.append(fid)
        return fid

    # -- main ----------------------------------------------------------------
    def run(self, entry):
        relpath, qualname = parse_entry(self.project.root, entry)
        if not self.project.has_file(relpath):
            raise FlowReviewError("entry-not-found", "file not found: %s" % relpath, file=relpath)
        module = self.project.module(relpath)
        if module.error:
            raise FlowReviewError("parse-error",
                                  "%s: %s" % (relpath, module.error),
                                  file=relpath, line=module.error_line)
        self.used_files.add(relpath)
        if qualname:
            info = self._find_function(module, qualname)
            if info is None:
                raise FlowReviewError(
                    "entry-not-found",
                    "no function `%s` in %s" % (qualname, relpath), file=relpath)
            entry_fid = self.request_flow(info, 0, None)
            entry_key = info.key
            entry_kind = "function"
        else:
            builder = _FlowBuilder(self, module, None, 0)
            entry_fid = builder.fid
            self.requested[entry_fid] = (None, 0)
            builder.build()
            self.builders[entry_fid] = builder
            entry_key = relpath
            entry_kind = "script"

        while self.pending:
            fid = self.pending.popleft()
            if fid in self.builders:
                continue
            info, depth = self.requested[fid]
            if len(self.node_ids) > self.config["maxNodes"]:
                if not self._limit_hit:
                    self._limit_hit = True
                    self.diagnostic("warning", "limit",
                                    "node limit reached; some callee flows were not extracted")
                continue
            self.used_files.add(info.module.relpath)
            self.builders[fid] = _FlowBuilder(self, info.module, info, depth).build()

        self._drop_unbuilt_links()
        self._mutation_summaries()
        edges = self._edges()
        self._digests()
        return self._assemble(entry_key, entry_kind, relpath, qualname, entry_fid, edges)

    def _find_function(self, module, qualname):
        if qualname in module.functions:
            return module.functions[qualname]
        # nested function: Outer.<locals>.inner or outer.inner
        parts = qualname.replace(".<locals>.", ".").split(".")
        info = module.functions.get(parts[0])
        i = 1
        if info is None and len(parts) >= 2:
            info = module.functions.get(".".join(parts[:2]))
            i = 2
        while info is not None and i < len(parts):
            info = self.scope_for(info).local_defs.get(parts[i])
            i += 1
        return info

    def _drop_unbuilt_links(self):
        for builder in self.builders.values():
            for node in builder.nodes.values():
                for call in node["calls"]:
                    fid = call.get("flow")
                    if fid and fid not in self.builders:
                        call["flow"] = None
                        call["expand"] = "limit"
                    if call.get("candidateFlows"):
                        call["candidateFlows"] = [f for f in call["candidateFlows"]
                                                  if f in self.builders]

    def _mutation_summaries(self):
        """Which parameters each flow mutates in place, propagated through calls."""
        summary = {}
        for fid, b in self.builders.items():
            params = set(b.scope.params) if b.func is not None else set()
            hit = set()
            for node in b.nodes.values():
                for name in node["mutates"]:
                    if name in params:
                        hit.add(name)
            summary[fid] = hit
        changed = True
        rounds = 0
        while changed and rounds < 20:
            changed = False
            rounds += 1
            for fid, b in self.builders.items():
                params = set(b.scope.params) if b.func is not None else set()
                for node in b.nodes.values():
                    for call in node["calls"]:
                        callee = call.get("flow")
                        if not callee or call.get("via") == "callback":
                            continue
                        for param, var in (call.get("_arg_names") or {}).items():
                            if param in summary.get(callee, ()):
                                if var not in node["mutates"]:
                                    node["mutates"].append(var)
                                    if var not in node["reads"]:
                                        node["reads"].append(var)
                                    node.setdefault("mutatesVia", {})[var] = call["name"]
                                if var in params and var not in summary[fid]:
                                    summary[fid].add(var)
                                    changed = True
        self.mutates_params = summary

    # -- edges ---------------------------------------------------------------
    def _edges(self):
        edges = {}

        def add(kind, src, dst, label, semantics, certainty="static", **extra):
            eid = short_id("e_", "%s|%s|%s|%s" % (kind, src, dst, label if kind != "data" else ""))
            edge = edges.get(eid)
            if edge is None:
                edge = {"id": eid, "kind": kind, "from": src, "to": dst, "label": label,
                        "semantics": semantics, "certainty": certainty}
                edge.update(extra)
                edges[eid] = edge
            return edge

        for fid, b in self.builders.items():
            nodes = b.nodes
            for node in nodes.values():
                if node["kind"] == "group":
                    continue      # interpretation layer: carries no control flow of its own
                kids = []
                for kid in node["_children"]:
                    if nodes[kid]["kind"] == "group":
                        kids.extend(nodes[kid]["_children"])
                    else:
                        kids.append(kid)
                for i, kid in enumerate(kids):
                    nodes[kid]["block"] = node["id"]
                    nodes[kid]["blockOrder"] = i
                if node["kind"] in ("branch", "try"):
                    for kid in kids:
                        add("control", node["id"], kid, nodes[kid]["label"], "enter")
                elif kids:
                    label = "each iteration" if node["kind"] == "loop" else ""
                    first = kids[0]
                    add("control", node["id"], first, label, "enter")
                if node["kind"] not in ("branch", "try"):
                    for a, bnode in zip(kids, kids[1:]):
                        if nodes[a]["kind"] in TERMINAL_KINDS:
                            continue
                        if nodes[bnode]["kind"] == "arm":
                            add("control", node["id"], bnode, nodes[bnode]["label"], "enter")
                            continue
                        add("control", a, bnode, "", "next")
                for call in node["calls"]:
                    targets = [call["flow"]] if call.get("flow") else []
                    targets += call.get("candidateFlows") or []
                    for target in targets:
                        root = self.builders[target].root["id"]
                        certainty = call.get("certainty", "static")
                        if call.get("candidateFlows") or call["resolution"] == "method":
                            certainty = "unknown"
                        add("call", node["id"], root, call["name"], "call", certainty,
                            via=call.get("via", "direct"))
            self._data_edges(b, add)
        return list(edges.values())

    def _data_edges(self, b, add):
        nodes = b.nodes
        pairs = {}
        loops = []

        def link(defs, node):
            for var in node["reads"]:
                for src in defs.get(var, ()):
                    if src != node["id"]:
                        pairs.setdefault((src, node["id"]), [])
                        if var not in pairs[(src, node["id"])]:
                            pairs[(src, node["id"])].append(var)
                    elif var not in node.setdefault("loopCarried", []):
                        # reads the value it produced in an earlier iteration
                        node["loopCarried"].append(var)

        def define(defs, node):
            for var in node["writes"]:
                defs[var] = frozenset([node["id"]])
            for var in node["mutates"]:
                defs[var] = defs.get(var, frozenset()) | frozenset([node["id"]])

        def merge(*maps):
            out = {}
            for m in maps:
                if m is None:
                    continue
                for var, srcs in m.items():
                    out[var] = out.get(var, frozenset()) | srcs
            return out

        def block(ids, defs):
            """Run children in order; returns defs or None when control never falls through."""
            for nid in ids:
                if defs is None:
                    defs = {}
                defs = visit(nodes[nid], defs)
            return defs

        def visit(node, defs):
            kind = node["kind"]
            kids = node["_children"]
            if kind in ("step", "def"):
                link(defs, node)
                define(defs, node)
                return defs
            if kind in ("return", "raise"):
                link(defs, node)
                return None
            if kind in ("break", "continue"):
                if loops:
                    slot = loops[-1]
                    slot[kind] = merge(slot[kind], defs)
                return None
            if kind in ("group", "entry"):
                if kind == "entry":
                    define(defs, node)
                return block(kids, defs)
            if kind == "with":
                link(defs, node)
                define(defs, node)
                return block(kids, defs)
            if kind == "loop":
                link(defs, node)
                before = dict(defs)
                define(defs, node)
                body = [k for k in kids if nodes[k]["kind"] != "arm"]
                tail = [k for k in kids if nodes[k]["kind"] == "arm"]
                slot = {"break": None, "continue": None}
                loops.append(slot)
                out1 = block(body, dict(defs))
                carried = merge(defs, out1, slot["continue"])
                link(carried, node)
                out2 = block(body, dict(carried))
                loops.pop()
                result = merge(before, defs, out2, slot["break"], slot["continue"])
                for arm_id in tail:
                    after = block(nodes[arm_id]["_children"], dict(result))
                    result = merge(result, after)
                return result
            if kind == "branch":
                link(defs, node)
                define(defs, node)
                outs = []
                has_else = False
                for arm_id in kids:
                    arm = nodes[arm_id]
                    link(defs, arm)
                    arm_defs = dict(defs)
                    define(arm_defs, arm)
                    if arm["path"].endswith("/else") or arm["label"] == "case _":
                        has_else = True
                    outs.append(block(arm["_children"], arm_defs))
                live = [o for o in outs if o is not None]
                if not has_else:
                    live.append(defs)
                return merge(*live) if live else None
            if kind == "try":
                arms = {"body": None, "handlers": [], "else": None, "finally": None}
                for arm_id in kids:
                    arm = nodes[arm_id]
                    seg = arm["path"].rsplit("/", 1)[-1]
                    if seg.startswith("body"):
                        arms["body"] = arm
                    elif seg.startswith("except"):
                        arms["handlers"].append(arm)
                    elif seg.startswith("else"):
                        arms["else"] = arm
                    elif seg.startswith("finally"):
                        arms["finally"] = arm
                body_out = block(arms["body"]["_children"], dict(defs)) if arms["body"] else defs
                mid = merge(defs, body_out)
                outs = []
                for arm in arms["handlers"]:
                    hdefs = dict(mid)
                    link(hdefs, arm)
                    define(hdefs, arm)
                    outs.append(block(arm["_children"], hdefs))
                if arms["else"] is not None and body_out is not None:
                    outs.append(block(arms["else"]["_children"], dict(body_out)))
                else:
                    outs.append(body_out)
                live = [o for o in outs if o is not None]
                result = merge(*live) if live else None
                if arms["finally"] is not None:
                    result_in = merge(mid, result) if result is not None else dict(mid)
                    fin = block(arms["finally"]["_children"], result_in)
                    result = fin if result is not None else None
                return result
            if kind == "arm":
                return block(kids, defs)
            return defs

        visit(b.root, {})
        for (src, dst), names in pairs.items():
            add("data", src, dst, ", ".join(names), "def-use", vars=list(names))

    # -- digests -------------------------------------------------------------
    def _bound(self, b, node):
        """The imported names a step uses and what each is bound to. The step's text does not
        say this, and `from statistics import mean as median` changes what it does."""
        out = {}
        names, first = node.get("_names") or (), b.scope
        if node is b.root and b.func is not None:
            # a default and a decorator are worked out where the function is defined, once, with
            # the names of that place: `def run(x, f=median)` does what `median` is bound to there
            usage, fnode = _Usage(), b.func.node
            for part in list(fnode.decorator_list) + list(fnode.args.defaults) \
                    + [d for d in fnode.args.kw_defaults if d is not None]:
                usage.visit(part)
            names, first = usage.reads, b.scope.outer
        for name in names:
            if "." in name:
                continue
            binding, scope = None, first
            while scope is not None:
                if name in scope.local_imports:
                    binding = scope.local_imports[name]
                    break
                if scope.is_local(name):
                    break                      # a variable of that name hides the import
                scope = scope.outer
            else:
                binding = b.module.imports.get(name)
            if binding is not None:
                where = binding.module if binding.module is not None else binding.raw
                out[name] = "%s.%s" % (where, binding.name) if binding.name and binding.module is not None \
                    else where
        return out

    def _digests(self):
        for b in self.builders.values():
            for node in b.nodes.values():
                bound = self._bound(b, node)
                if bound:
                    node["imports"] = dict(sorted(bound.items()))
                node["digest"]["imports"] = sha(canonical_json(sorted(bound.items()))) if bound else ""
                own = node["_own"]
                if node["kind"] == "entry" and b.func is None:
                    code = "script"
                elif node["kind"] in ("group", "try") and not own:
                    code = node["kind"]
                elif node["kind"] == "arm" and not own:
                    code = "arm:" + node["path"].rsplit("/", 1)[-1]
                else:
                    code = "|".join(canon(part) for part in own)
                node["digest"]["code"] = sha(code)
                knobs = sorted(
                    (p["name"], canonical_json(p.get("value", p.get("code", p.get("default")))))
                    for p in node["params"] if p["origin"] in ("constant", "env"))
                node["digest"]["params"] = sha(canonical_json(knobs)) if knobs else ""
        memo = {}
        bound = {}                # the same walk over what the names mean: `importsAll`
        active = set()

        def flow_digest(fid):
            if fid in memo:
                return memo[fid]
            if fid in active:
                return "cycle:" + fid
            active.add(fid)
            b = self.builders[fid]
            value = impl(b, b.root)
            active.discard(fid)
            memo[fid] = value
            bound[fid] = b.root["digest"]["importsAll"]
            return value

        def impl(b, node):
            parts = [node["digest"]["code"], node["digest"]["params"]]
            names = [node["digest"]["imports"]] if node["digest"]["imports"] else []
            if node["kind"] == "group":
                parts = []        # a group's digest is just its members, in order
                names = []
            for kid in node["_children"]:
                child = impl(b, b.nodes[kid])
                if b.nodes[kid]["kind"] == "group":
                    parts.extend(b.nodes[kid]["_member_digests"])
                    names.extend(b.nodes[kid]["_member_imports"])
                else:
                    parts.append(child)
                    if b.nodes[kid]["digest"]["importsAll"]:
                        names.append(kid + ":" + b.nodes[kid]["digest"]["importsAll"])
            if node["kind"] == "group":
                node["_member_digests"] = list(parts)
                node["_member_imports"] = list(names)
            callee = set()
            for call in node["calls"]:
                if call.get("flow"):
                    callee.add(call["flow"])
                for f in call.get("candidateFlows") or []:
                    callee.add(f)
            for fid in sorted(callee):
                parts.append("call:" + flow_digest(fid))
                inner = bound.get(fid, "cycle:" + fid if fid in active else "")
                if inner:
                    names.append("call:" + inner)
            value = sha("\n".join(parts))
            node["digest"]["impl"] = value
            # empty where nothing in the step, in what it holds or in what it calls uses an import
            node["digest"]["importsAll"] = sha("\n".join(names)) if names else ""
            return value

        for fid in self.builders:
            flow_digest(fid)
        # cycles: nodes visited while a flow was "active" already carry a digest
        self.flow_digests = memo
        self.flow_imports = bound

    # -- output --------------------------------------------------------------
    def _assemble(self, entry_key, entry_kind, relpath, qualname, entry_fid, edges):
        for mod in self.project.loaded_modules():
            if mod.error:
                self.used_files.add(mod.relpath)
                self.diagnostic(
                    "error", "parse-error",
                    "%s could not be analyzed (%s). Calls into this file are shown as "
                    "unresolved; everything else is unaffected." % (mod.relpath, mod.error),
                    file=mod.relpath, line=mod.error_line)
        callers = {}
        for edge in edges:
            if edge["kind"] == "call":
                callers.setdefault(edge["to"], []).append(edge["from"])
        flows = []
        nodes = []
        for fid in sorted(self.builders, key=lambda f: (self.requested[f][1], self.builders[f].key)):
            b = self.builders[fid]
            func = b.func
            guards = [n["id"] for n in b.nodes.values() if "guard" in n["flags"]]
            flow = {
                "id": fid, "key": b.key if func is not None else b.module.relpath,
                "qualname": func.qualname if func is not None else "<module>",
                "name": (func.qualname.split(".<locals>.")[-1] if func is not None
                         else os.path.basename(b.module.relpath)),
                "file": b.module.relpath,
                "line": func.line if func is not None else 1,
                "endLine": func.end_line if func is not None else len(b.module.lines),
                "kind": "function" if func is not None else "script",
                "doc": (func.doc if func is not None
                        else (ast.get_docstring(b.module.tree, clean=True) or ""))[:4000],
                "banner": [_clean_comment(c) for c in
                           b.module.leading_comments(func.line)] if func is not None else [],
                "decorators": list(func.decorators) if func is not None else [],
                "root": b.root["id"], "depth": self.requested[fid][1],
                "mutatesParams": sorted(self.mutates_params.get(fid, ())),
                "guards": guards,
                "callers": sorted(set(callers.get(b.root["id"], []))),
                "digest": self.flow_digests.get(fid, ""),
                "imports": self.flow_imports.get(fid, ""),
                "stats": {"nodes": len(b.nodes)},
            }
            if func is None:
                flow["skipped"] = dict(b.skipped)
            flows.append(flow)
            for nid in b.order:
                node = b.nodes[nid]
                out = {k: v for k, v in node.items() if not k.startswith("_")}
                out["children"] = list(node["_children"])
                out["calls"] = [{k: v for k, v in c.items() if not k.startswith("_")}
                                for c in node["calls"]]
                nodes.append(out)
        files = []
        for rel in sorted(self.used_files):
            mod = self.project.module(rel)
            item = {"path": rel, "sha256": mod.sha256,
                    "status": "parse_error" if mod.error else "ok"}
            if mod.error:
                item["error"] = mod.error
                if mod.error_line:
                    item["line"] = mod.error_line
            files.append(item)
        edges = sorted(edges, key=lambda e: e["id"])
        config = {k: self.config[k] for k in sorted(DEFAULT_CONFIG)}
        basis = {
            "schema": GRAPH_SCHEMA, "entry": entry_key, "config": config,
            "flows": sorted((f["id"], f["digest"]) for f in flows),
            # groups are an interpretation layer and do not make a new graph version
            "nodes": sorted((n["id"], n["digest"]["code"], n["digest"]["params"],
                             n.get("block") or "", n.get("blockOrder", 0))
                            for n in nodes if n["kind"] != "group"),
            "edges": [e["id"] for e in edges],
        }
        # what the names in a step are bound to is part of what the step is; a graph in which
        # no step uses an import keeps the version it had before this was noted
        names = sorted((n["id"], n["digest"]["imports"]) for n in nodes
                       if n["kind"] != "group" and n["digest"].get("imports"))
        if names:
            basis["imports"] = names
        graph_version = "g_" + sha(canonical_json(basis), 12)
        level_rank = {"error": 0, "warning": 1, "info": 2}
        diagnostics = sorted(self.diagnostics,
                             key=lambda d: (level_rank.get(d["level"], 3), d.get("file", ""),
                                            d.get("line", 0), d["message"]))
        stats = {
            "flows": len(flows), "nodes": len(nodes), "edges": len(edges),
            "dynamicCalls": sum(1 for d in diagnostics if d["code"] == "dynamic-call"),
            "unresolvedCalls": sum(1 for d in diagnostics if d["code"] == "unresolved-call"),
            "parseErrors": sum(1 for d in diagnostics if d["code"] == "parse-error"),
        }
        return {
            "schema": GRAPH_SCHEMA,
            "graphVersion": graph_version,
            "entry": {"key": entry_key, "file": relpath, "qualname": qualname or None,
                      "kind": entry_kind, "flow": entry_fid,
                      "root": self.builders[entry_fid].root["id"]},
            "createdAt": now_iso(),
            "analyzer": {"name": "flowreview", "version": VERSION,
                         "python": "%d.%d.%d" % sys.version_info[:3], "config": config},
            "codeVersion": code_version(self.project.root, [f["path"] for f in files]),
            "files": files, "flows": flows, "nodes": nodes, "edges": edges,
            "diagnostics": diagnostics, "stats": stats,
        }


def parse_entry(root, entry):
    """Split ``path[::qualname]`` and return ``(relpath, qualname)``."""
    entry = entry.strip()
    if "::" in entry:
        path, qualname = entry.split("::", 1)
    else:
        path, qualname = entry, ""
    path = path.strip().strip('"')
    if os.path.isabs(path):
        try:
            path = os.path.relpath(path, os.path.abspath(root))
        except ValueError:
            raise FlowReviewError("entry-not-found",
                                  "entry file is on a different drive than the project root")
    path = posix(os.path.normpath(path))
    if path.startswith("../"):
        raise FlowReviewError("entry-not-found", "entry file is outside the project root: %s" % path)
    return path, qualname.strip()


def analyze(root, entry, config=None):
    """Analyze ``entry`` (``rel/file.py`` or ``rel/file.py::qualname``) under ``root``."""
    return Analyzer(root, config).run(entry)


def list_symbols(root, relpath):
    """Functions and methods of one file, for picking an entry."""
    project = Project(root)
    relpath = parse_entry(root, relpath)[0]
    if not project.has_file(relpath):
        raise FlowReviewError("entry-not-found", "file not found: %s" % relpath, file=relpath)
    module = project.module(relpath)
    if module.error:
        raise FlowReviewError("parse-error", "%s: %s" % (relpath, module.error),
                              file=relpath, line=module.error_line)
    out = []
    for info in module.functions.values():
        out.append({"qualname": info.qualname, "line": info.line, "endLine": info.end_line,
                    "kind": "method" if info.is_method else "function",
                    "doc": _first_sentence(info.doc),
                    "entry": "%s::%s" % (relpath, info.qualname)})
    out.sort(key=lambda s: s["line"])
    has_main = any(isinstance(s, ast.If) and _is_main_guard(s.test) for s in module.tree.body)
    runnable = any(not isinstance(s, (ast.Import, ast.ImportFrom, ast.FunctionDef,
                                      ast.AsyncFunctionDef, ast.ClassDef)) and not _is_docstring(s)
                   for s in module.tree.body)
    return {"file": relpath, "symbols": out,
            "script": {"entry": relpath, "hasMainGuard": has_main, "hasTopLevelCode": runnable}}


def enclosing_symbol(root, relpath, line):
    """The innermost function containing ``line`` (1-based), or None."""
    best = None
    for sym in list_symbols(root, relpath)["symbols"]:
        if sym["line"] <= line <= sym["endLine"]:
            if best is None or sym["line"] >= best["line"]:
                best = sym
    return best
