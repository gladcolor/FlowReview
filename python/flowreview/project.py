"""Project indexing: file discovery, parsing, symbol tables, import resolution.

Everything here works on file *text*. Nothing is imported or executed.
"""

from __future__ import annotations

import ast
import builtins
import io
import os
import sys
import tokenize

from . import consts
from .model import posix, sha_bytes

SKIP_DIRS = {
    "__pycache__", "node_modules", "venv", "env", "site-packages", "build",
    "dist", "htmlcov", "eggs", "wheels",
}
MAX_FILES = 20000
MAX_FILE_BYTES = 4 * 1024 * 1024
CLOUD = 0x1000 | 0x400000                      # Windows: reading the file would fetch it (OneDrive)

BUILTIN_NAMES = frozenset(dir(builtins))
STDLIB = frozenset(getattr(sys, "stdlib_module_names", ())) or frozenset({
    "os", "sys", "re", "json", "math", "time", "csv", "random", "pathlib",
    "collections", "itertools", "functools", "subprocess", "shutil", "glob",
    "pickle", "statistics", "datetime", "typing", "argparse", "logging",
    "importlib", "io", "struct", "hashlib", "multiprocessing", "threading",
    "concurrent", "urllib", "sqlite3", "tempfile", "copy", "warnings",
})


class Resolution:
    """What a name refers to, as far as static reading can tell."""

    __slots__ = ("kind", "module", "name", "info", "dotted", "note")

    def __init__(self, kind, module=None, name=None, info=None, dotted=None, note=None):
        self.kind = kind          # function|class|module|constant|external|unknown
        self.module = module      # ModuleInfo for project things
        self.name = name          # qualname inside the module
        self.info = info          # FuncInfo / ClassInfo
        self.dotted = dotted      # external dotted name, e.g. "numpy.median"
        self.note = note

    def __repr__(self):
        where = self.module.relpath if self.module else self.dotted
        return "<Resolution %s %s %s>" % (self.kind, where, self.name or "")


UNKNOWN = Resolution("unknown")


class FuncInfo:
    __slots__ = ("module", "qualname", "node", "cls", "doc", "decorators",
                 "line", "end_line", "is_method", "parent_func")

    def __init__(self, module, qualname, node, cls=None, parent_func=None):
        self.module = module
        self.qualname = qualname
        self.node = node
        self.cls = cls
        self.parent_func = parent_func
        self.doc = ast.get_docstring(node, clean=True) or ""
        self.decorators = [_expr_text(d) for d in node.decorator_list]
        self.line = min([node.lineno] + [d.lineno for d in node.decorator_list])
        self.end_line = getattr(node, "end_lineno", node.lineno)
        self.is_method = cls is not None

    @property
    def key(self):
        return "%s::%s" % (self.module.relpath, self.qualname)

    @property
    def binds_first_arg(self):
        """True when the first parameter is the implicit self/cls."""
        if not self.is_method:
            return False
        return "staticmethod" not in self.decorators


class ClassInfo:
    __slots__ = ("module", "name", "node", "methods", "bases", "doc", "line", "end_line")

    def __init__(self, module, name, node):
        self.module = module
        self.name = name
        self.node = node
        self.methods = {}
        self.bases = [consts.dotted(b) for b in node.bases]
        self.doc = ast.get_docstring(node, clean=True) or ""
        self.line = node.lineno
        self.end_line = getattr(node, "end_lineno", node.lineno)


class ImportBinding:
    __slots__ = ("module", "name", "line", "raw")

    def __init__(self, module, name, line, raw):
        self.module = module      # absolute dotted module, or None when relative resolution failed
        self.name = name          # imported symbol for "from m import name", else None
        self.line = line
        self.raw = raw            # text for diagnostics


class ConstInfo:
    __slots__ = ("name", "node", "line", "end_line", "folded", "value", "code")

    def __init__(self, name, node, line, end_line, code):
        self.name = name
        self.node = node
        self.line = line
        self.end_line = end_line
        self.folded = None        # tri-state: None = not attempted
        self.value = None
        self.code = code


def _expr_text(node, limit=200):
    try:
        text = ast.unparse(node)
    except Exception:
        text = "<expr>"
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def every(node):
    """``list(ast.walk(node))``, in the same order and in half the time. The nodes that only say
    "load" or "store" are left out: they are one object each, and hang below every name."""
    out = [node]
    for one in out:                                  # grows while it is gone through
        for name in one._fields:
            if name == "ctx":
                continue
            part = getattr(one, name, None)
            if isinstance(part, ast.AST):
                out.append(part)
            elif isinstance(part, list):
                out.extend([p for p in part if isinstance(p, ast.AST)])
    return out


class ModuleInfo:
    def __init__(self, project, relpath):
        self.project = project
        self.relpath = relpath
        self.abspath = os.path.join(project.root, relpath.replace("/", os.sep))
        self.error = None
        self.error_line = None
        self.tree = None
        self.source = ""
        self.lines = []
        self.sha256 = ""
        self.functions = {}
        self.classes = {}
        self.imports = {}
        self.constants = {}
        self._comments = None
        self.known = {}                              # what was worked out from the tree (problems.py), kept with it
        self.star_imports = []
        self._load()

    # -- loading -----------------------------------------------------------
    def _load(self):
        try:
            given = self.project.given.get(self.relpath)
            data = given if given is not None else self.project.read(self.relpath, MAX_FILE_BYTES + 1)
        except OSError as exc:
            self.error = "cannot read file: %s" % exc
            return
        self.sha256 = sha_bytes(data)
        if len(data) > MAX_FILE_BYTES:
            self.error = "file larger than %d bytes; skipped" % MAX_FILE_BYTES
            return
        try:
            encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
            text = data.decode(encoding)
        except (SyntaxError, UnicodeDecodeError, LookupError) as exc:
            self.error = "cannot decode file: %s" % exc
            return
        if text.startswith("﻿"):
            text = text[1:]
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.source = text
        self.lines = text.split("\n")
        twin = self.project.twin and self.project.twin._modules.get(self.relpath)
        if twin is not None and twin.tree is not None and twin.source == text:
            self.tree, self.known = twin.tree, twin.known
            self._index()
            return
        try:
            self.tree = ast.parse(text, filename=self.relpath)
        except SyntaxError as exc:
            self.error = "syntax error: %s" % (exc.msg,)
            self.error_line = exc.lineno
            return
        except (ValueError, RecursionError, MemoryError) as exc:
            self.error = "cannot parse file: %s" % exc
            return
        self._index()

    @property
    def nodes(self):
        """Every node of the file, put in a row once: some twenty questions go through all of them."""
        if "nodes" not in self.known:
            self.known["nodes"] = every(self.tree) if self.tree is not None else []
        return self.known["nodes"]

    @property
    def comments(self):
        """``{line: (text, standalone)}``, read when first asked for: most files of a big
        project are only looked at for their names."""
        if self._comments is None:
            self._comments = {}
            if self.tree is not None:
                self._scan_comments()
        return self._comments

    def _scan_comments(self):
        try:
            for tok in tokenize.generate_tokens(io.StringIO(self.source).readline):
                if tok.type == tokenize.COMMENT:
                    line = tok.start[0]
                    standalone = self.lines[line - 1].lstrip().startswith("#")
                    self._comments[line] = (tok.string, standalone)
        except (tokenize.TokenError, IndentationError, SyntaxError):
            for i, raw in enumerate(self.lines, 1):
                if raw.lstrip().startswith("#"):
                    self._comments[i] = (raw.strip(), True)

    def _index(self):
        pkg = self.package_parts()
        for stmt in self.tree.body:
            self._index_stmt(stmt, pkg)

    def _index_stmt(self, stmt, pkg):
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.functions[stmt.name] = FuncInfo(self, stmt.name, stmt)
        elif isinstance(stmt, ast.ClassDef):
            cls = ClassInfo(self, stmt.name, stmt)
            self.classes[stmt.name] = cls
            for sub in stmt.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    info = FuncInfo(self, "%s.%s" % (stmt.name, sub.name), sub, cls=cls)
                    cls.methods[sub.name] = info
                    self.functions[info.qualname] = info
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for local, binding in import_bindings(stmt, pkg):
                if local == "*":
                    self.star_imports.append(binding)
                else:
                    self.imports[local] = binding
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            value = stmt.value
            if value is None:
                return
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            end = getattr(stmt, "end_lineno", stmt.lineno)
            for target in targets:
                if isinstance(target, ast.Name):
                    self.constants[target.id] = ConstInfo(
                        target.id, value, stmt.lineno, end, _expr_text(value, 400))
                elif isinstance(target, (ast.Tuple, ast.List)) and \
                        isinstance(value, (ast.Tuple, ast.List)) and \
                        len(target.elts) == len(value.elts):
                    for t, v in zip(target.elts, value.elts):
                        if isinstance(t, ast.Name):
                            self.constants[t.id] = ConstInfo(
                                t.id, v, stmt.lineno, end, _expr_text(v, 400))
        elif isinstance(stmt, (ast.If, ast.Try)):
            # conditional imports / definitions at module level still bind names
            for sub in ast.iter_child_nodes(stmt):
                if isinstance(sub, ast.stmt):
                    self._index_stmt(sub, pkg)
                elif isinstance(sub, ast.ExceptHandler):
                    for s in sub.body:
                        self._index_stmt(s, pkg)

    # -- naming ------------------------------------------------------------
    def package_parts(self):
        """Dotted package this module lives in, judged from the directory."""
        parts = self.relpath.split("/")[:-1]
        return parts

    @property
    def is_package_init(self):
        return self.relpath.endswith("/__init__.py") or self.relpath == "__init__.py"

    # -- constants ---------------------------------------------------------
    def const_value(self, name, _stack=None):
        """``(ok, value)`` for a module-level constant, folding lazily."""
        info = self.constants.get(name)
        if info is None:
            return False, None
        if info.folded is None:
            stack = _stack or set()
            key = (self.relpath, name)
            if key in stack:
                return False, None
            stack = stack | {key}

            def lookup(dotted_name):
                return self.project.const_lookup(self, dotted_name, stack)

            info.folded, info.value = consts.fold(info.node, lookup)
        return info.folded, info.value

    def leading_comments(self, line):
        """Standalone comment lines directly above ``line`` (no blank gap)."""
        out = []
        i = line - 1
        while i >= 1:
            entry = self.comments.get(i)
            if entry is None or not entry[1]:
                break
            out.append(entry[0])
            i -= 1
        out.reverse()
        return out

    def text(self, line, end_line):
        seg = self.lines[line - 1:end_line]
        indent = None
        for raw in seg:
            if raw.strip():
                n = len(raw) - len(raw.lstrip())
                indent = n if indent is None else min(indent, n)
        indent = indent or 0
        return "\n".join(raw[indent:] if len(raw) >= indent else raw.lstrip()
                         for raw in seg).rstrip()


def import_bindings(stmt, package_parts):
    """Yield ``(local_name, ImportBinding)`` for an import statement."""
    out = []
    if isinstance(stmt, ast.Import):
        for alias in stmt.names:
            if alias.asname:
                out.append((alias.asname, ImportBinding(alias.name, None, stmt.lineno,
                                                        "import %s" % alias.name)))
            else:
                root = alias.name.split(".")[0]
                out.append((root, ImportBinding(root, None, stmt.lineno,
                                                "import %s" % alias.name)))
    elif isinstance(stmt, ast.ImportFrom):
        base = stmt.module or ""
        if stmt.level:
            anchor = list(package_parts)
            up = stmt.level - 1
            if up > len(anchor):
                absolute = None
            else:
                anchor = anchor[:len(anchor) - up] if up else anchor
                absolute = ".".join(anchor + ([base] if base else []))
        else:
            absolute = base
        raw_mod = "." * stmt.level + base
        for alias in stmt.names:
            local = alias.asname or alias.name
            out.append((local, ImportBinding(absolute, alias.name, stmt.lineno,
                                             "from %s import %s" % (raw_mod, alias.name))))
    return out


def in_the_cloud(st):
    """Whether the contents of a file (its ``os.stat``) are not on this machine."""
    return bool(getattr(st, "st_file_attributes", 0) & CLOUD)


class Project:
    """Lazy index of the Python files under ``root``.

    ``fetch``: whether a file whose contents are only in the cloud is opened, which fetches it. What
    reads a whole project does not (hundreds of downloads that nobody asked for); ``away`` has the
    files that were left out for it."""

    fetch = True

    def __init__(self, root, extra_roots=None):
        self.root = os.path.abspath(root)
        self._modules = {}
        self._files = None
        self.away = set()
        self.notebooks = []                          # paths, known once the files are listed
        self.given = {}                              # the Python of what is no Python file (notebooks.py), by path
        self._beside = {}
        self._resolved, self._asking = {}, None
        self.twin = None                             # another version of it: what is the same in both is parsed once
        self._search_roots = [""]
        for extra in (extra_roots or []):
            self.add_search_root(extra)
        if os.path.isdir(os.path.join(self.root, "src")):
            self.add_search_root("src")

    # -- files -------------------------------------------------------------
    def files(self):
        if self._files is None:
            found = []
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = sorted(d for d in dirnames
                                     if not d.startswith(".") and d not in SKIP_DIRS
                                     and not d.endswith(".egg-info"))
                for name in sorted(filenames):
                    if name.endswith(".py"):
                        rel = posix(os.path.relpath(os.path.join(dirpath, name), self.root))
                        found.append(rel)
                        if len(found) >= MAX_FILES:
                            break
                    elif name.endswith(".ipynb"):
                        self.notebooks.append(posix(os.path.relpath(os.path.join(dirpath, name), self.root)))
                if len(found) >= MAX_FILES:
                    break
            self._files = set(found)
        return self._files

    def read(self, relpath, limit):
        """The bytes of a project file (at most ``limit``). The one place where source is read,
        so that another version of the project, from Git, can stand in for the folder."""
        path = os.path.join(self.root, relpath.replace("/", os.sep))
        if not self.fetch and in_the_cloud(os.stat(path)):
            self.away.add(relpath)
            raise OSError("its contents are only in the cloud")
        with open(path, "rb") as f:
            # room for `limit` bytes is made before anything is read: for a small file that is most of the time
            return f.read(min(limit, os.fstat(f.fileno()).st_size + 1))

    def has_file(self, relpath):
        if relpath in self._modules:
            return True
        return os.path.isfile(os.path.join(self.root, relpath.replace("/", os.sep)))

    def module(self, relpath):
        relpath = posix(relpath)
        mod = self._modules.get(relpath)
        if mod is None:
            mod = ModuleInfo(self, relpath)
            self._modules[relpath] = mod
        return mod

    def loaded_modules(self):
        return list(self._modules.values())

    def add_search_root(self, rel):
        rel = posix(rel).strip("/")
        if rel == ".":
            rel = ""
        if rel not in self._search_roots:
            self._search_roots.append(rel)
            self._resolved.clear()

    # -- module lookup -----------------------------------------------------
    def find_module(self, dotted_name, importer=None):
        """Project file implementing an absolute dotted module name, or None."""
        return next(self.find_modules(dotted_name, importer), None)

    def find_modules(self, dotted_name, importer=None):
        """Every project file that may be that module, in the order they are looked for."""
        if not dotted_name:
            return
        parts = dotted_name.split(".")
        roots = list(self._search_roots)
        if importer is not None:
            # ancestors of the importing file: covers scripts run from their own folder
            # (and the `src` beside the folder of its tests, in a repository that holds more than one project)
            anc = importer.relpath.split("/")[:-1]
            while anc:
                cand = "/".join(anc)
                for one in (cand, self._sources(cand)):
                    if one is not None and one not in roots:
                        roots.append(one)
                anc = anc[:-1]
        for root in roots:
            base = "/".join(([root] if root else []) + parts)
            for cand in (base + ".py", base + "/__init__.py"):
                if self.has_file(cand):
                    yield self.module(cand)
                    break

    def _sources(self, folder):
        """``src`` in this folder, where there is one that is not a package itself."""
        if folder not in self._beside:
            at = folder + "/src"
            self._beside[folder] = at if self.has_folder(at) and not self.has_file(at + "/__init__.py") else None
        return self._beside[folder]

    def has_folder(self, relpath):
        return os.path.isdir(os.path.join(self.root, relpath.replace("/", os.sep)))

    def at_root(self, relpath):
        """Whether a file lies directly in a folder that modules are looked for in."""
        return relpath.rpartition("/")[0] in self._search_roots

    def has_beside(self, folder, name):
        """Whether ``folder`` holds a file or a folder that could be the module ``name``:
        source, a compiled extension, a package without ``__init__``."""
        try:
            return any(entry.split(".")[0] == name for entry in os.listdir(os.path.join(self.root, folder)))
        except OSError:
            return False

    def is_namespace_dir(self, dotted_name):
        parts = dotted_name.split(".")
        for root in self._search_roots:
            path = os.path.join(self.root, *([root] if root else []), *parts)
            if os.path.isdir(path):
                return True
        return False

    # -- name resolution ---------------------------------------------------
    def resolve_binding(self, importer, binding, depth=0):
        """Resolve an ImportBinding to a Resolution."""
        if binding.module is None:
            return Resolution("unknown", note="relative import beyond project root")
        target = self.find_module(binding.module, importer)
        if binding.name is None:
            if target is not None:
                return Resolution("module", module=target)
            return Resolution("external", dotted=binding.module)
        if target is None:
            # "from pkg import submodule" where pkg is a namespace dir
            # (or "from . import x" in a folder that is itself the project)
            sub = self.find_module((binding.module + "." if binding.module else "") + binding.name, importer)
            if sub is not None:
                return Resolution("module", module=sub)
            return Resolution("external", dotted="%s.%s" % (binding.module, binding.name))
        if target.error:
            return Resolution("unknown", module=target,
                              note="%s failed to parse" % target.relpath)
        res = self.resolve_in_module(target, binding.name, depth + 1)
        if res.kind == "unknown":
            sub = self.find_module(binding.module + "." + binding.name, importer)
            if sub is not None:
                return Resolution("module", module=sub)
        return res

    def resolve_in_module(self, module, name, depth=0):
        """Resolve a top-level name defined or imported in ``module``."""
        key = (module, name)
        if key in self._resolved:
            return self._resolved[key]
        first = self._asking is None
        if first:
            self._asking = {}
        elif key in self._asking:              # files that import everything from each other: once is enough
            return self._asking[key]
        self._asking[key] = UNKNOWN
        try:
            found = self._asking[key] = self._resolve_in_module(module, name, depth)
        finally:
            if first:
                self._asking = None
        if first:
            self._resolved[key] = found
        return found

    def _resolve_in_module(self, module, name, depth):
        if depth > 50:
            return Resolution("unknown", note="import chain too deep")
        if module.error:
            return Resolution("unknown", module=module,
                              note="%s failed to parse" % module.relpath)
        if name in module.functions and "." not in name:
            return Resolution("function", module=module, name=name,
                              info=module.functions[name])
        if name in module.classes:
            return Resolution("class", module=module, name=name, info=module.classes[name])
        if name in module.imports:
            return self.resolve_binding(module, module.imports[name], depth)
        if name in module.constants:
            return Resolution("constant", module=module, name=name)
        if module.is_package_init:
            pkg = ".".join(module.package_parts())
            sub = self.find_module((pkg + "." if pkg else "") + name, module)
            if sub is not None:
                return Resolution("module", module=sub)
        for star in module.star_imports:
            if star.module is None:
                continue
            target = self.find_module(star.module, module)
            if target is not None and not target.error:
                res = self.resolve_in_module(target, name, depth + 1)
                if res.kind != "unknown":
                    return res
        return UNKNOWN

    def resolve_attr(self, res, attr, depth=0):
        """Resolve ``<res>.<attr>``."""
        if res.kind == "module":
            return self.resolve_in_module(res.module, attr, depth)
        if res.kind == "external":
            return Resolution("external", dotted="%s.%s" % (res.dotted, attr))
        if res.kind == "class":
            method = self.find_method(res.info, attr)
            if method is not None:
                return Resolution("function", module=method.module,
                                  name=method.qualname, info=method)
            return Resolution("unknown", note="no method %s on %s" % (attr, res.name))
        return UNKNOWN

    def find_method(self, cls, name, _seen=None):
        seen = _seen or set()
        key = (cls.module.relpath, cls.name)
        if key in seen:
            return None
        seen.add(key)
        if name in cls.methods:
            return cls.methods[name]
        for base in cls.bases:
            if not base:
                continue
            res = self.resolve_dotted(cls.module, base)
            if res.kind == "class":
                found = self.find_method(res.info, name, seen)
                if found is not None:
                    return found
        return None

    def resolve_dotted(self, module, dotted_name, local=None):
        """Resolve ``a.b.c`` as seen from ``module`` (``local`` = extra bindings)."""
        parts = dotted_name.split(".")
        head = parts[0]
        if local and head in local:
            res = local[head]
            if isinstance(res, ImportBinding):
                res = self.resolve_binding(module, res)
        else:
            res = self.resolve_in_module(module, head)
        for attr in parts[1:]:
            if res.kind == "unknown":
                return res
            res = self.resolve_attr(res, attr)
        return res

    def const_lookup(self, module, dotted_name, stack=None):
        """``(ok, value)`` for a dotted reference to a project constant."""
        parts = dotted_name.split(".")
        if len(parts) == 1 and parts[0] in module.constants:
            return module.const_value(parts[0], stack)
        res = self.resolve_dotted(module, dotted_name)
        if res.kind == "constant":
            return res.module.const_value(res.name, stack)
        return False, None

    def classes_defining(self, method_name):
        """Loaded project classes that define ``method_name`` (for candidates)."""
        out = []
        for mod in self._modules.values():
            for cls in mod.classes.values():
                if method_name in cls.methods:
                    out.append(cls.methods[method_name])
        return out
