"""The code in notebooks, for one question: does a change elsewhere break it?

A notebook is no file of the project here. No graph is made of it, and what changed inside one is not
told. But notebooks call the functions of a project, and nobody runs them on the day one of these takes
another argument. So their code is held against the project as it was and as it is: what fitted before and
does not now was broken by the change.

Only what is certain counts. A cell that is not plain Python is left out, and a command that brings in
names nobody can read off (``%run``) makes every name of that notebook unsure.
"""

from __future__ import annotations

import ast
import json
import os
import re
import stat
import symtable

from .project import in_the_cloud
from .versions import blobs, skipped

LARGEST, TOGETHER = 32 * 1024 * 1024, 256 * 1024 * 1024        # pictures and tables are kept in them
TELLS = frozenset({"call", "import", "attribute", "unpack", "name", "shift", "import-gone"})
_WHOLE = re.compile(r"%%(time|timeit|capture|prun)\b")          # the rest of such a cell is Python
_TIMED = re.compile(r"^(\s*)%(?:time|timeit|prun|memit)\s+(?:-\w+(?:\s+\d+)?\s+)*(?=[^\s-])")
_BRINGS = re.compile(r"^(\s*)%(run|pylab|load|store|macro)\b")
_KEPT = re.compile(r"^(\s*[\w.,\s\[\]'\"]+=)\s*[!%].*$")


def _plain(line):
    """A line of a cell as Python alone: a command of the notebook becomes one that does nothing."""
    if _BRINGS.match(line):
        return _BRINGS.match(line).group(1) + "from __notebook__ import *"
    line = _TIMED.sub(r"\1", line)
    if _KEPT.match(line):
        return _KEPT.match(line).group(1) + " None"
    bare = line.strip()
    if bare[:1] in ("%", "!", "?") or bare.endswith("?") and "#" not in bare:
        return line[:len(line) - len(line.lstrip())] + "pass"
    return line


def _cell(text):
    """The lines of a cell and its tree, or None where it is not Python that can be read by itself."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is not None and lines[first].lstrip().startswith("%%"):
        if not _WHOLE.match(lines[first].lstrip()):
            return None
        lines[first] = ""
    for ready in (lines, [_plain(line) for line in lines]):
        try:
            source = "\n".join(ready)
            tree = ast.parse(source)
            symtable.symtable(source, "cell", "exec")
            return ready, tree
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
    return None


def code(data):
    """``(source, places)``: the Python of a notebook, one cell after the other, and for each line
    the cell it stands in (all cells counted, from 1) and its line there. None without any Python."""
    try:
        book = json.loads(data.decode("utf-8-sig"))
        about = book.get("metadata") or {}
        language = (about.get("kernelspec") or {}).get("language") or (about.get("language_info") or {}).get("name") or "python"
        cells = book.get("cells")
        if cells is None:                                          # as notebooks were written until 2015
            cells = [c for sheet in book.get("worksheets") or [] for c in sheet.get("cells") or []]
        if not language.lower().startswith(("python", "ipython")):
            return None
        out, places, brought = [], [], set()
        for number, cell in enumerate(cells, 1):
            if cell.get("cell_type") != "code":
                continue
            other = ((cell.get("metadata") or {}).get("vscode") or {}).get("languageId") or cell.get("language")
            text = cell.get("source", cell.get("input")) or ""
            read = _cell(text if isinstance(text, str) else "".join(text)) if not other or other == "python" else None
            if read is None:
                continue
            lines, tree = read
            for stmt in tree.body:                                 # the same import again in a later cell is no other meaning of the name
                if not isinstance(stmt, (ast.Import, ast.ImportFrom)):
                    continue
                same = ast.dump(stmt)
                future = isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__"
                alone = not any(s is not stmt and s.lineno <= stmt.end_lineno and s.end_lineno >= stmt.lineno for s in tree.body)
                if (same in brought or future) and alone:
                    lines[stmt.lineno - 1:stmt.end_lineno] = [""] * (stmt.end_lineno - stmt.lineno + 1)
                brought.add(same)
            out += lines
            places += [(number, i) for i in range(1, len(lines) + 1)]
    except (ValueError, AttributeError, TypeError, RecursionError):
        return None
    return ("\n".join(out), places) if places else None


def listed(project, commit=None):
    """The paths of the notebooks of a project: of its folder, or of a commit."""
    if commit:
        return sorted(p for p in project.names if p.endswith(".ipynb") and not skipped(p))
    project.files()
    return sorted(project.notebooks)


class Notebooks:
    """The notebooks beside a change. ``before``, ``after``: the two versions of the project."""

    def __init__(self, before, after, commit=None):
        self.before, self.after = before, after
        self.places, self.left = {}, []                            # of what was read; what was not
        paths, room = listed(after, commit), TOGETHER
        given = blobs(after.root, commit, paths, LARGEST) if commit and paths else {}
        for path in paths:
            data = given.pop(path, None) if commit else self._read(path, room)
            if data is None:
                self.left.append(path)
                continue
            room -= len(data)
            read = code(data)
            if read is not None:
                for side in (before, after):
                    side.given[path] = read[0].encode("utf-8", "replace")
                self.places[path] = read[1]
        self.modules = [mod for mod in map(after.module, self.places) if mod.tree is not None]

    def _read(self, path, room):
        """The bytes of a notebook of the folder; None when they are only in the cloud, or too many."""
        full = os.path.join(self.after.root, path)
        try:
            st = os.lstat(full)
            if not stat.S_ISREG(st.st_mode) or in_the_cloud(st) or st.st_size > min(LARGEST, room):
                return None
            with open(full, "rb") as f:
                return f.read()
        except OSError:
            return None

    def broken(self, words, now, then):
        """What the change broke in them: ``(path, cell, line in it, problem)``. ``words``: the names that
        are gone or take something else; ``now``, ``then``: what must fail in either version
        (``problems.Problems``), which has to know what the notebooks set as well."""
        books = [mod.relpath for mod in self.modules if any(word in mod.source for word in words)]
        for one in (now, then) if books else ():
            one.read_too(books)
        out = []
        for path in books:
            told = [p for p in now.of(path) if p["kind"] in TELLS]
            had = {(p["kind"], p["line"], p["name"]) for p in then.of(path)} if told else ()
            out += [(path,) + self.places[path][p["line"] - 1] + (p,) for p in told if (p["kind"], p["line"], p["name"]) not in had]
        return out
