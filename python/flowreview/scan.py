"""A project at a glance, found by scanning it: where it starts, what it takes
in, what it produces, what changes its behaviour, and what it is made of.

Nothing here imports or runs the project. Two passes:

1. Every Python file is parsed and a call graph *by name* is built (``f(...)``
   and ``m.f(...)`` both count as a use of every project function called
   ``f``). It over-connects, which is the safe side for its one job: finding
   the functions nothing else in the project uses. Those, the functions a
   script calls when it is run, and declared console commands are the
   candidate entry points, ranked by how much of the project they reach.
2. The best candidates are analyzed properly (the same analysis that draws a
   flow, not saved anywhere), and what their flows read, write, return and
   depend on is collected.

What a person or an assistant adds in words (what the software is for, what an
entry does) is kept as notes in ``overview.json`` in the store, each with its
author, and shown next to the facts, never mixed into them.
"""

from __future__ import annotations

import ast
import os
import re

from . import analyzer
from .model import FlowReviewError, now_iso, sha
from .project import STDLIB, Project, every

OVERVIEW_SCHEMA = "flowreview.overview/1"
NOTES_FILE = "overview.json"
SECTIONS = ("about", "entries", "inputs", "outputs", "behavior", "parts")
MAX_SCAN_FILES = 1500
_ASIDE = re.compile(r"(^|/)(tests?|testing|docs?|examples?|benchmarks?|third_party|vendor)(/|$)"
                    r"|(^|/)(test_[^/]*|[^/]*_test|conftest|setup|noxfile|fabfile)\.py$")
_ACTION = (ast.Expr, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.If,
           ast.Assert, ast.Raise, ast.Delete)


def _first_sentence(text, limit=220):
    text = " ".join((text or "").strip().split("\n\n")[0].split())
    cut = re.search(r"(?<=[.!?。！？])\s", text)
    if cut and cut.start() > 20:
        text = text[:cut.start()]
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _is_main_guard(test):
    return (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
            and test.left.id == "__name__" and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__")


def _uses(nodes):
    """(names called, names merely mentioned, how many statements) in some code."""
    called, mentioned, size = set(), set(), 0
    for top in nodes:
        for sub in every(top):
            size += isinstance(sub, ast.stmt)
            if isinstance(sub, ast.Call):
                f = sub.func
                if isinstance(f, ast.Name):
                    called.add(f.id)
                elif isinstance(f, ast.Attribute):
                    called.add(f.attr)
            elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                mentioned.add(sub.id)
            elif isinstance(sub, ast.Attribute) and isinstance(sub.ctx, ast.Load):
                mentioned.add(sub.attr)
    return called, mentioned - called, size


def _signature(node):
    args = node.args
    positional = list(args.posonlyargs) + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    out = []
    for a, d in list(zip(positional, defaults)) + list(zip(args.kwonlyargs, args.kw_defaults)):
        if a.arg in ("self", "cls"):
            continue
        item = {"name": a.arg}
        if d is not None:
            try:
                text = ast.unparse(d)
            except Exception:          # pragma: no cover - unparse is total on parsed code
                text = "…"
            item["default"] = text if len(text) <= 60 else text[:59] + "…"
        out.append(item)
    if args.vararg:
        out.append({"name": "*" + args.vararg.arg})
    if args.kwarg:
        out.append({"name": "**" + args.kwarg.arg})
    return out


def _console_scripts(root):
    """``name -> module:function`` declared in pyproject.toml or setup.cfg."""
    found = {}
    for name, header in (("pyproject.toml", r"\[project\.scripts\]|\[tool\.poetry\.scripts\]"),
                         ("setup.cfg", r"console_scripts\s*=")):
        try:
            with open(os.path.join(root, name), "r", encoding="utf-8", errors="replace") as f:
                text = f.read(400000)
        except OSError:
            continue
        for block in re.finditer("(?:%s)(.*?)(?=\n\\[|\\Z)" % header, text, re.S):
            for m in re.finditer(r"^\s*([\w.-]+)\s*=\s*[\"']?([\w.]+):([\w.]+)", block.group(1), re.M):
                found[m.group(1)] = (m.group(2), m.group(3))
    return found


def _about(root, modules, first=None):
    """What the project says it is: its README, else the docstring of its package, else of
    the file its first entry is in (``first``)."""
    for name in ("README.md", "README.rst", "README.txt", "README"):
        try:
            with open(os.path.join(root, name), "r", encoding="utf-8", errors="replace") as f:
                text = f.read(20000)
        except OSError:
            continue
        for para in re.split(r"\n\s*\n", text):
            para = para.strip()
            if not para or para.startswith(("#", "=", "-", "!", "[", "<", "|", "```", "..")):
                continue
            if len(para) < 30:
                continue
            # plain words: the page does not render markup
            para = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", " ".join(para.split()))
            para = re.sub(r"\*\*|__|`", "", para)
            return {"source": name, "text": para if len(para) <= 420 else para[:419] + "…"}
    docs = {}
    for mod in modules:
        doc = ast.get_docstring(mod.tree, clean=True) if mod.tree is not None else ""
        if doc:
            docs[mod.relpath] = doc
    packages = sorted((rel for rel in docs if rel.endswith("__init__.py")), key=lambda rel: rel.count("/"))
    for rel in packages[:1] + ([first] if first else []):
        if rel in docs:
            return {"source": rel, "text": _first_sentence(docs[rel], 420)}
    return None


class _Scan:
    def __init__(self, root, project=None):
        self.root = os.path.abspath(root)
        self.project = project or Project(self.root)
        self.project.fetch = False
        files = sorted(self.project.files(), key=lambda p: (p.count("/"), p))
        self.truncated = len(files) > MAX_SCAN_FILES
        self.files = files[:MAX_SCAN_FILES]
        self.modules = []
        self.errors = []
        for rel in self.files:
            mod = self.project.module(rel)
            if rel in self.project.away:
                continue
            if mod.error or mod.tree is None:
                self.errors.append({"file": rel, "error": mod.error, "line": mod.error_line})
                continue
            self.modules.append(mod)
        self.funcs = {}             # key -> FuncInfo (module level functions and methods)
        self.by_name = {}           # simple name -> [key]
        self.uses = {}              # key -> names it calls or mentions
        self.top = {}               # relpath -> {"called", "mentioned", "guard", "acts"}
        self.size = {}
        self._links = {}
        self._closed = None
        self._index()

    def aside(self, rel):
        return bool(_ASIDE.search(rel))

    def _index(self):
        for mod in self.modules:
            for info in mod.functions.values():
                if info.parent_func is not None:
                    continue                      # a nested function is part of its parent
                self.funcs[info.key] = info
                name = info.qualname.split(".")[-1]
                self.by_name.setdefault(name, []).append(info.key)
                if info.is_method and name == "__init__":
                    self.by_name.setdefault(info.qualname.split(".")[0], []).append(info.key)
                called, mentioned, self.size[info.key] = _uses(info.node.body)
                self.uses[info.key] = called | mentioned
            body = [s for s in mod.tree.body
                    if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            called, mentioned, _ = _uses(body)
            guard = [s for s in mod.tree.body if isinstance(s, ast.If) and _is_main_guard(s.test)]
            acts = [s for s in body if isinstance(s, _ACTION)
                    and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
                    and not (isinstance(s, ast.If) and not _is_main_guard(s.test)
                             and not any(isinstance(x, ast.Call) for x in ast.walk(s)))]
            self.top[mod.relpath] = {"called": called, "mentioned": mentioned,
                                     "guard": bool(guard), "acts": len(acts)}

    def targets(self, names, own=None):
        out = []
        for name in names:
            for key in self.by_name.get(name, ()):
                if key != own:
                    out.append(key)
        return out

    def links(self, key):
        """The functions one function uses, by name; worked out once."""
        found = self._links.get(key)
        if found is None:
            found = self._links[key] = frozenset(self.targets(self.uses.get(key, ())))
        return found

    def reach(self, names, own=None):
        """(how many functions, how many statements) are come to from these names and from the
        function ``own``, by name, directly or through others."""
        if self._closed is None:
            self._closed = self._close()
        closed, planes, known = self._closed
        found = closed.get((own,), 0)
        for name in names:
            found |= closed.get(name, 0)
        if found not in known:
            known[found] = (bin(found).count("1"), sum(bin(found & plane).count("1") << i for i, plane in enumerate(planes)))
        return known[found]

    def _close(self):
        """What each name and each function comes to, a number with a bit for every function: worked
        out once for all of them (Tarjan's strongly connected components), since from one function
        after the other a project of some thousand functions takes seconds."""
        bits = {key: 1 << i for i, key in enumerate(self.funcs)}
        # a name leads to every function that has it, a function to the names it uses
        steps = {(key,): [n for n in self.uses[key] if n in self.by_name] for key in self.funcs}
        steps.update((name, [(key,) for key in keys]) for name, keys in self.by_name.items())
        closed, order, low, stack, on = {}, {}, {}, [], set()
        for first in steps:
            if first in order:
                continue
            order[first] = low[first] = len(order)
            stack.append(first)
            on.add(first)
            path = [(first, iter(steps[first]))]
            while path:
                node, rest = path[-1]
                for to in rest:
                    if to not in order:
                        order[to] = low[to] = len(order)
                        stack.append(to)
                        on.add(to)
                        path.append((to, iter(steps[to])))
                        break
                    if to in on:
                        low[node] = min(low[node], order[to])
                else:
                    path.pop()
                    if path:
                        low[path[-1][0]] = min(low[path[-1][0]], low[node])
                    if low[node] == order[node]:              # the whole component is on top of the stack
                        part = []
                        while not part or part[-1] != node:
                            part.append(stack.pop())
                            on.discard(part[-1])
                        found = 0
                        for one in part:
                            if isinstance(one, tuple):
                                found |= bits[one[0]]
                            for to in steps[one]:
                                found |= closed.get(to, 0)
                        closed.update((one, found) for one in part)
        planes = [sum(bits[key] for key, size in self.size.items() if size >> i & 1)
                  for i in range(max(self.size.values(), default=0).bit_length())]
        return closed, planes, {}

    def candidates(self, only=None):
        """The possible entries, best first. ``only``: no others than these functions."""
        users = {}                  # name -> functions (outside tests) that use it
        run_by = {}                 # key -> files that call it when run
        held_by = {}                # key -> files that mention it at module level (a table of handlers)
        for key, names in self.uses.items():
            if self.aside(self.funcs[key].module.relpath):
                continue
            for name in names:
                if name in self.by_name:
                    users.setdefault(name, set()).add(key)
        by = {}                     # key -> the names it is called by
        for name, keys in self.by_name.items():
            for key in keys:
                by.setdefault(key, []).append(name)
        for rel, top in self.top.items():
            if self.aside(rel):
                continue
            for target in self.targets(top["called"]):
                run_by.setdefault(target, set()).add(rel)
            for target in self.targets(top["mentioned"]):
                held_by.setdefault(target, set()).add(rel)
        commands = {}
        for name, (module, func) in _console_scripts(self.root).items():
            tail = module.replace(".", "/")
            for key, info in self.funcs.items():
                rel = info.module.relpath[:-3]
                if info.qualname == func and (rel == tail or rel.endswith("/" + tail)
                                              or rel == tail + "/__init__"):
                    commands.setdefault(key, []).append(name)
        out = []
        for key, info in self.funcs.items():
            rel = info.module.relpath
            name = info.qualname.split(".")[-1]
            if info.is_method or name.startswith("__") or (only is not None and key not in only):
                continue
            callers = any(users.get(n, set()) - {key} for n in by[key])
            runs = sorted(run_by.get(key, ()))
            why = []
            if key in commands:
                why.append({"kind": "command", "arg": ", ".join(commands[key]),
                            "text": "installed as the command `%s`" % "`, `".join(commands[key])})
            for script in runs:
                why.append({"kind": "run", "arg": script, "text": "called when %s is run" % script})
            if not callers and key not in held_by:
                why.append({"kind": "root", "text": "no other function of the project calls it"})
            if info.decorators and not callers:
                why.append({"kind": "decorated", "arg": info.decorators[0][:60],
                            "text": "registered by @%s" % info.decorators[0][:60]})
            if not why:
                continue
            reached, statements = self.reach((), key)
            score = (3.0 * (reached - 1) + statements / 20.0
                     + (30 if key in commands else 0) + (15 if runs else 0)
                     + (3 if info.doc else 0)
                     - (25 if name.startswith("_") else 0) - (40 if self.aside(rel) else 0))
            out.append({
                "entry": key, "kind": "function", "file": rel, "line": info.line,
                "qualname": info.qualname, "doc": _first_sentence(info.doc),
                "signature": _signature(info.node), "why": why,
                "reach": {"functions": reached, "statements": statements},
                "aside": self.aside(rel), "private": name.startswith("_"), "score": round(score, 1),
            })
        covered = set()
        for item in out:
            for w in item["why"]:
                if w["kind"] == "run":
                    covered.add(w["arg"])
        for rel, top in self.top.items():
            # a script whose top-level code does the work itself, rather than calling one function
            if only is not None or rel in covered or not top["acts"] or (not top["guard"] and top["acts"] < 2):
                continue
            mod = self.project.module(rel)
            reached, statements = self.reach(top["called"])
            score = 3.0 * reached + statements / 20.0 + 10 \
                - (40 if self.aside(rel) else 0)
            out.append({
                "entry": rel, "kind": "script", "file": rel, "line": 1, "qualname": None,
                "doc": _first_sentence(ast.get_docstring(mod.tree, clean=True) or ""), "signature": [],
                "why": [{"kind": "script", "text": "top-level code that runs when the file is run"}],
                "reach": {"functions": reached, "statements": statements},
                "aside": self.aside(rel), "private": False, "score": round(score, 1),
            })
        out.sort(key=lambda c: (-c["score"], c["file"], c["line"]))
        return out

    def arguments(self):
        """Command-line options declared with argparse or click, by their literal names."""
        out = []
        for mod in self.modules:
            if self.aside(mod.relpath):
                continue
            for sub in mod.nodes:
                if not (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr in ("add_argument", "option")):
                    continue
                names = [a.value for a in sub.args
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if not names:
                    continue
                item = {"name": ", ".join(names), "file": mod.relpath, "line": sub.lineno}
                for kw in sub.keywords:
                    if kw.arg in ("help", "default") and isinstance(kw.value, ast.Constant):
                        item[kw.arg] = kw.value.value
                out.append(item)
        return out

    def libraries(self):
        own = {m.relpath.split("/")[0].replace(".py", "") for m in self.modules}
        counts = {}
        for mod in self.modules:
            if self.aside(mod.relpath):
                continue
            seen = set()
            for sub in mod.nodes:
                names = []
                if isinstance(sub, ast.Import):
                    names = [a.name for a in sub.names]
                elif isinstance(sub, ast.ImportFrom) and not sub.level and sub.module:
                    names = [sub.module]
                for name in names:
                    head = name.split(".")[0]
                    if head and head not in STDLIB and head not in own and head != "__future__":
                        seen.add(head)
            for head in seen:
                counts[head] = counts.get(head, 0) + 1
        return [{"name": k, "files": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def parts(self):
        out = []
        for mod in self.modules:
            if self.aside(mod.relpath):
                continue
            functions = [f for f in mod.functions.values() if f.parent_func is None]
            out.append({"file": mod.relpath, "lines": len(mod.lines), "functions": len(functions),
                        "doc": _first_sentence(ast.get_docstring(mod.tree, clean=True) or "", 160)})
        return out


def _facts(root, entries, config):
    """Analyze the chosen entries and collect what their flows read, write, return and depend on."""
    reads, writes, env, unknown = {}, {}, {}, {}
    for item in entries:
        try:
            snap = analyzer.analyze(root, item["entry"], config)
        except FlowReviewError as exc:
            item["analysis"] = {"ok": False, "error": exc.to_dict().get("message", str(exc))}
            continue
        flows = {f["id"]: f for f in snap["flows"]}
        entry_flow = snap["entry"]["flow"]
        returns = []
        for node in snap["nodes"]:
            where = {"file": node["source"][0]["file"], "line": node["source"][0]["line"],
                     "function": flows[node["flow"]]["name"], "entry": item["entry"]}
            if node["flow"] == entry_flow and node["kind"] == "return" and node["label"] not in returns:
                returns.append(node["label"])
            for io in node.get("io") or []:
                table = writes if io.get("mode") == "write" else reads
                key = (io.get("api"), io.get("target") or "")
                rec = table.setdefault(key, {"api": io.get("api"), "target": io.get("target") or "",
                                             "mode": io.get("mode"), "kind": io.get("targetKind"),
                                             "certainty": io.get("certainty"), "where": []})
                if len(rec["where"]) < 4 and where not in rec["where"]:
                    rec["where"].append(where)
            for p in node.get("params") or []:
                if p.get("origin") != "env":
                    continue
                name = p["name"][4:] if p["name"].startswith("env:") else p["name"]
                rec = env.setdefault(name, {"name": name, "default": p.get("default"),
                                            "note": p.get("note"), "where": []})
                if len(rec["where"]) < 4 and where not in rec["where"]:
                    rec["where"].append(where)
            for call in node.get("calls") or []:
                if call.get("resolution") == "dynamic":
                    key = (where["file"], where["line"], call.get("expr"))
                    unknown.setdefault(key, {"expr": call.get("expr"), "note": call.get("note") or "",
                                             "file": where["file"], "line": where["line"],
                                             "function": where["function"]})
        item["analysis"] = {"ok": True, "graphVersion": snap["graphVersion"],
                            "functions": snap["stats"]["flows"], "steps": snap["stats"]["nodes"],
                            "returns": returns[:4],
                            "unknownCalls": snap["stats"]["dynamicCalls"]}
    order = lambda table: sorted(table.values(), key=lambda r: (r["where"][0]["file"], r["where"][0]["line"]))
    return {"reads": order(reads), "writes": order(writes),
            "env": sorted(env.values(), key=lambda r: r["name"]),
            "unknown": sorted(unknown.values(), key=lambda r: (r["file"], r["line"]))}


def scan(root, limit=12, analyze=5, config=None):
    """The overview of a project as plain data. ``analyze`` entries are analyzed in full."""
    s = _Scan(root)
    candidates = s.candidates()
    main = [c for c in candidates if not c["aside"] and not c["private"]]
    entries = (main or candidates)[:max(1, limit)]
    facts = _facts(s.root, entries[:max(0, analyze)], config)
    parts = s.parts()
    return {
        "schema": OVERVIEW_SCHEMA, "scannedAt": now_iso(),
        "project": {"name": os.path.basename(s.root), "files": len(s.modules),
                    "functions": len(s.funcs), "lines": sum(p["lines"] for p in parts),
                    "truncated": s.truncated, "away": len(s.project.away), "parseErrors": s.errors[:20]},
        "about": _about(s.root, s.modules, entries[0]["file"] if entries else None),
        "entries": entries,
        "moreEntries": max(0, len(main or candidates) - len(entries)),
        "inputs": {"files": facts["reads"][:60], "env": facts["env"][:60],
                   "arguments": s.arguments()[:60]},
        "outputs": {"files": facts["writes"][:60]},
        "behavior": {"env": facts["env"][:60], "unknown": facts["unknown"][:40],
                     "libraries": s.libraries()[:24]},
        "parts": parts[:120],
        "basis": "Entries are found by name: a function is taken as an entry when no other "
                 "function of the project uses its name. What is read, written and returned "
                 "comes from analyzing the first %d entries; nothing was executed." % min(len(entries), analyze),
    }


# -- notes: what a person or an assistant adds in words --------------------------

def load_notes(store):
    data = store.read_json(store.path(NOTES_FILE)) or {}
    return list(data.get("notes") or [])


def _save_notes(store, notes):
    store.ensure()
    store.write_json(store.path(NOTES_FILE), {"schema": OVERVIEW_SCHEMA, "notes": notes})


def add_note(store, section, content, author, subject=""):
    if section not in SECTIONS:
        raise FlowReviewError("note-invalid", "section must be one of: %s" % ", ".join(SECTIONS))
    content = (content or "").strip()
    if not content:
        raise FlowReviewError("note-invalid", "a note needs some text")
    notes = load_notes(store)
    now = now_iso()
    # one note per author, section and subject: saying it again replaces what was said
    notes = [n for n in notes if not (n["section"] == section and n.get("subject", "") == (subject or "")
                                      and n["author"] == author)]
    note = {"id": "o_" + sha("%s|%s|%s|%s" % (section, subject, author, now), 10),
            "section": section, "subject": subject or "", "content": content[:4000],
            "author": author, "createdAt": now}
    notes.append(note)
    _save_notes(store, notes)
    return note


def remove_note(store, note_id, author):
    notes = load_notes(store)
    hit = [n for n in notes if n["id"] == note_id]
    if not hit:
        raise FlowReviewError("note-missing", "no note %s in this store" % note_id)
    if str(author).startswith("ai:") and str(hit[0]["author"]).startswith("human:"):
        raise FlowReviewError("human-required", "this note was written by a person; "
                                                "it is removed from the overview page")
    _save_notes(store, [n for n in notes if n["id"] != note_id])
    return hit[0]
