"""Two versions of a project, read side by side: one from Git, one from the folder or from Git.

Git is only read, without locks, hooks, filters of the diff or an external diff program.
Nothing is checked out and nothing is written: the other version stays in memory. Only when a
person has code of the version before run is it laid out, in a folder outside the project (``lay_out``).
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import stat
import subprocess
import tarfile
import time
from pathlib import Path

from .model import FlowReviewError
from .project import MAX_FILE_BYTES, MAX_FILES, SKIP_DIRS, Project, in_the_cloud

QUIET = ["--no-pager", "--no-optional-locks", "--no-replace-objects",
         "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", "-c", "core.hooksPath=" + os.devnull,
         "-c", "log.showSignature=false", "-c", "submodule.recurse=false", "-c", "protocol.allow=never"]


def _program():
    """Git by its full path: Windows would look in the current folder first, which may be the project's."""
    exe = "git.exe" if os.name == "nt" else "git"
    return next((os.path.join(d, exe) for d in os.get_exec_path() if os.path.isabs(d)
                 and os.path.isfile(os.path.join(d, exe)) and os.access(os.path.join(d, exe), os.X_OK)), None)


def _filters_off(ask):
    """The environment that leaves every filter of the configuration without a program to run.

    A filter (Git LFS, or anything a repository names) is run when a file of the folder is
    compared or laid out. The names come from Git itself, included files and all; they are
    given back by the environment, because ``-c`` cannot name one with an ``=`` in it."""
    names = {key[len("filter."):].rpartition(".")[0] for key in
             _words(ask("config", "--includes", "-z", "--name-only", "--get-regexp", r"^filter\."))}
    pairs = [("filter.%s.%s" % (name, what), value) for name in sorted(names)
             for what, value in (("clean", ""), ("smudge", ""), ("process", ""), ("required", "false"))]
    out = {"GIT_CONFIG_COUNT": str(len(pairs))}
    for i, (key, value) in enumerate(pairs):
        out["GIT_CONFIG_KEY_%d" % i], out["GIT_CONFIG_VALUE_%d" % i] = key, value
    return out


PAUSE = 0.5                                    # seconds before Git is asked once more


def git(root, *args, feed=None, timeout=60, why=None):
    """The bytes a Git command prints, or None when it fails. No program that a configuration
    names is started and nothing is fetched. The person's own settings stay: without them files
    with other line ends count as changed, and a folder Git was told to trust is refused.
    ``why``: a list that takes what Git says when it fails."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_") or k == "GIT_CEILING_DIRECTORIES"}
    env.update(LANGUAGE="en", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    program = _program()
    if not program:
        return None
    kwargs = {"creationflags": 0x08000000} if os.name == "nt" else {}      # no console window

    def ask(*args):
        try:
            done = subprocess.run([program] + QUIET + ["-C", root] + list(args), input=feed or b"",
                                  capture_output=True, timeout=timeout, env=env, **kwargs)
        except (OSError, subprocess.SubprocessError) as error:
            if why is not None:
                why.append(type(error).__name__)
            return None
        if done.returncode and why is not None:
            said = done.stderr.decode("utf-8", "replace").strip().splitlines()
            why.extend([line for line in said if line.startswith("fatal:")][:1] or said[-1:])     # advice can follow
        return done.stdout if done.returncode == 0 else None

    if args[0] in ("diff", "archive"):
        env.update(_filters_off(ask))
    return ask(*args)


def _required(root, *args, said=None, **kwargs):
    """What Git must be able to read. A read can fail for a moment (a file that is being synchronised, a busy
    machine): it changes nothing, so it is made once more before anything is said."""
    why = []
    data = git(root, *args, why=why, **kwargs)
    if data is None and why[-1:] != ["TimeoutExpired"]:
        time.sleep(PAUSE)
        data = git(root, *args, why=why, **kwargs)
    if data is None:
        raise FlowReviewError("git-failed", (said or "Git could not read the repository (%s)" % args[0]) + (": " + why[-1] if why else ""))
    return data


def _words(data):
    return [w.decode("utf-8", "surrogateescape") for w in (data or b"").split(b"\0") if w]


def commit_of(root, ref):
    why = []
    top = git(root, "rev-parse", "--show-toplevel", why=why)
    if top is None and not _program():
        raise FlowReviewError("git-failed", "Git was not found on this machine, so there is no earlier version to compare with")
    if top is None and why and "not a git repository" not in why[-1].lower():
        raise FlowReviewError("git-failed", "Git does not read %s: %s" % (root, why[-1]))
    if top is None:
        raise FlowReviewError("git-missing", "%s is not in a Git repository, so there is no earlier version to "
                                             "compare with" % root)
    top = os.path.realpath(os.fsdecode(top.rstrip(b"\r\n")))
    if not any(os.path.normcase(str(p)) == os.path.normcase(top) for p in (Path(os.path.realpath(root)), *Path(os.path.realpath(root)).parents)):
        raise FlowReviewError("git-failed", "the repository of %s says that its files are in another folder: %s" % (root, top))
    found = None if ref.startswith("-") else git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    if not found and ref == "HEAD":
        raise FlowReviewError("git-missing", "nothing is committed in %s yet, so there is no earlier version to compare with" % root)
    if not found:
        raise FlowReviewError("commit-missing", "Git knows no commit `%s` here" % ref, ref=ref)
    return found.decode("ascii").strip()


def changed_files(root, since, until=None):
    """What differs below ``root``: dicts with path, status (added, removed, changed, renamed)
    and, for a renamed file, the path it had."""
    args = ["diff", "--name-status", "-z", "-M", "--ignore-submodules=dirty", "--no-ext-diff", "--no-textconv", "--relative", since]
    data = _required(root, *(args + ([until] if until else []) + ["--", "."]), said="Git could not compare the two versions")
    words, out, i = _words(data), [], 0
    while i < len(words):
        code = words[i][:1]
        if code in "RC" and i + 2 < len(words):
            out.append({"path": words[i + 2], "status": "renamed" if code == "R" else "added", "from": words[i + 1]})
            i += 3
        else:
            out.append({"path": words[i + 1], "status": {"A": "added", "D": "removed"}.get(code, "changed")})
            i += 2
    if not until:
        fresh = _words(_required(root, "ls-files", "--others", "--exclude-standard", "-z", "--", "."))
        removed = {f["path"]: f for f in out if f["status"] == "removed"}
        moved = {f["from"]: f for f in out if f["status"] == "renamed"}
        # A staged deletion can leave the very same file on disk (git rm --cached).
        back = (set(removed) | set(moved)).intersection(fresh)
        if back:
            folder, same = Folder(root), set()
            batch = sorted(back)
            for i in range(0, len(batch), 8):     # bound the bytes of binary files in memory
                for name, text in blobs(root, since, batch[i:i + 8]).items():
                    try:
                        if folder.read(name, len(text) + 1) == text:
                            same.add(name)
                    except OSError:
                        pass
        for name in fresh:
            if name in moved:                     # the old name was used again, in either sort order
                moved[name].pop("from")
                moved[name]["status"] = "added"
                out.append({"path": name, "status": "changed"})
            elif name in removed:
                removed[name]["status"] = "changed"
            else:
                out.append({"path": name, "status": "added", "untracked": True})
        if back and same:
            out = [f for f in out if f["path"] not in same]
    return sorted(out, key=lambda f: f["path"])


def blobs(root, commit, paths, largest=MAX_FILE_BYTES):
    """``{path: bytes}`` of files below ``root`` as a commit has them, without those larger than ``largest``."""
    if not paths:
        return {}
    # Batch object IDs, never newline-delimited filenames. A link's blob is its
    # destination, not the Python source at that path.
    tree = _required(root, "ls-tree", "-r", "-l", "-z", commit, "--", ".", said="Git could not list the files of %s" % commit[:12])
    ids = {}
    wanted = set(paths)
    for line in _words(tree):
        meta, path = line.split("\t", 1)
        if path in wanted and meta.startswith("100"):
            _, _, oid, size = meta.split()
            if int(size) <= largest:
                ids[path] = oid
    if not ids:
        return {}
    paths = list(ids)
    feed = "".join(ids[p] + "\n" for p in paths).encode("ascii")
    data = _required(root, "cat-file", "--batch", feed=feed, timeout=180, said="Git could not read the files of %s" % commit[:12])
    out, at = {}, 0
    for path in paths:
        end = data.index(b"\n", at)
        head = data[at:end].split(b" ")
        at = end + 1
        if len(head) != 3 or head[1] != b"blob" or head[0].decode("ascii") != ids[path]:
            raise FlowReviewError("git-failed", "Git could not read %s" % path)
        size = int(head[-1])
        out[path] = data[at:at + size]
        at += size + 1
    return out


def apart(folder):
    """For a program that runs in a version that was laid out: a Git command in it must not find a repository that
    the temporary folder happens to lie in."""
    above = os.path.dirname(os.path.realpath(folder))
    return {"GIT_CEILING_DIRECTORIES": os.pathsep.join([above] + [p for p in os.environ.get("GIT_CEILING_DIRECTORIES", "").split(os.pathsep) if p])}


def lay_out(root, commit, folder, was=None):
    """Write the files of a version into ``folder``: those of a commit, or as they stood at a
    moment that was kept (``was``, see ``standing``). Large files and links come as Git has them."""
    packed = git(root, "archive", "--format=tar", commit, ".", timeout=300)
    if packed is None:
        raise FlowReviewError("git-failed", "Git could not write out %s" % commit[:12])
    with tarfile.open(fileobj=io.BytesIO(packed)) as packed:
        safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        packed.extractall(folder, **safe)
    # what a project leaves out of its archives (`export-ignore`: often the tests) belongs to the version
    names = _words(_required(root, "ls-tree", "-r", "-z", "--name-only", commit, "."))
    put = blobs(root, commit, [n for n in names if not os.path.lexists(os.path.join(folder, n))])
    for path, then in (was or {}).items():
        if then and "text" in then:
            put[path] = then["text"]
        elif then is None and os.path.isfile(os.path.join(folder, path)):
            os.unlink(os.path.join(folder, path))
        elif then and os.path.isfile(os.path.join(root, path)) and _same(then, path, Folder(root)):
            os.makedirs(os.path.dirname(os.path.join(folder, path)), exist_ok=True)
            shutil.copyfile(os.path.join(root, path), os.path.join(folder, path))
    for path, data in put.items():
        full = os.path.join(folder, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data)


def recent(root, limit=30):
    """What the folder can be compared with: ``{"commits": [{commit, date, subject}], "branch":
    {commit, name}}``, the newest commit first; ``branch`` is where this branch left the main
    one, when it did."""
    root = os.path.abspath(root)
    head = commit_of(root, "HEAD")
    data = _required(root, "log", "--first-parent", "-%d" % limit, "-z", "--no-show-signature", "--format=%H%x1f%cI%x1f%s", head)
    commits = []
    for line in data.decode("utf-8", "replace").split("\0"):
        parts = line.strip("\n").split("\x1f", 2)
        if len(parts) == 3:
            commits.append({"commit": parts[0], "date": parts[1], "subject": parts[2]})
    out = {"commits": commits, "branch": None}
    names = [(git(root, "rev-parse", "--abbrev-ref", "origin/HEAD") or b"").decode("utf-8", "replace").strip()]
    for name in names + ["origin/main", "origin/master", "main", "master"]:
        if name and not name.startswith("-") and name != "origin/HEAD" and git(root, "rev-parse", "--verify", "--quiet", name + "^{commit}"):
            left = (git(root, "merge-base", head, name) or b"").decode("ascii", "replace").strip()
            if left and left != head:
                out["branch"] = {"commit": left, "name": name}
            break
    return out


def skipped(path):
    """Whether a path lies in a folder that is not read as part of a project."""
    return any(d.startswith(".") or d in SKIP_DIRS or d.endswith(".egg-info") for d in path.split("/")[:-1])


def _in_scope(path):
    return path.endswith(".py") and not skipped(path)


class Folder(Project):
    """The folder as it is now. ``texts``: files that are as a commit has them, whose text Git can give
    when the folder has it only in the cloud."""

    fetch = False

    def __init__(self, root):
        super().__init__(root)
        self.texts = {}

    def read(self, relpath, limit):
        path = os.path.join(self.root, relpath)
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("not a regular file")
        if in_the_cloud(st) and relpath in self.texts:
            return self.texts[relpath][:limit]
        return super().read(relpath, limit)


class VersionProject(Project):
    """A commit. Never substitute a file from the working folder for an absent blob."""

    def __init__(self, root, names, texts):
        self.names, self.texts = set(names), texts
        self.folders = {}
        for name in self.names:
            parts = name.split("/")
            for i in range(len(parts)):
                self.folders.setdefault("/".join(parts[:i]), set()).add(parts[i].split(".")[0])
        super().__init__(root)
        if "src" in self.folders:
            self.add_search_root("src")
        elif "src" in self._search_roots:
            self._search_roots.remove("src")

    def files(self):
        if self._files is None:
            self._files = set(sorted(n for n in self.names if _in_scope(n))[:MAX_FILES])
        return self._files

    def has_file(self, relpath):
        return relpath in self.names

    def has_folder(self, relpath):
        return relpath in self.folders

    def read(self, relpath, limit):
        if relpath in self.texts:
            return self.texts[relpath][:limit]
        raise FileNotFoundError(relpath)

    def is_namespace_dir(self, dotted_name):
        tail = dotted_name.replace(".", "/")
        return any(((base + "/") if base else "") + tail in self.folders for base in self._search_roots)

    def has_beside(self, folder, name):
        return name in self.folders.get(folder, ())


SMALL, FEW = 256 * 1024, 400                   # files that are not Python and are known by their contents


def standing(root, commit, budget=None):
    """How the folder differs from a commit now, so that it can be compared with later:
    ``{path: None}`` for a file that is gone, ``{"text": bytes}`` for Python that is read as part
    of the project, ``{"mark": …}`` for every other file. None if the hook's budget ran out."""
    folder, out, few = Folder(os.path.abspath(root)), {}, [FEW]
    changed = changed_files(root, commit)
    if budget is not None and len(changed) > MAX_FILES:
        return None
    for f in changed:
        if f["status"] == "renamed":
            out[f["from"]] = None
        then = None if f["status"] == "removed" else _then(folder, f["path"], few)
        if budget is not None and then:
            budget -= len(then.get("text", b""))
            if budget < 0:
                return None
        out[f["path"]] = then
    return out


def _then(folder, path, few):
    full = os.path.join(folder.root, path)
    if _in_scope(path):
        try:
            st = os.lstat(full)
            if st.st_size <= MAX_FILE_BYTES and not in_the_cloud(st):
                return {"text": folder.read(path, MAX_FILE_BYTES)}
        except OSError:
            pass
    return {"mark": _mark(full, few)}


def _inner(path, most=20000):
    """What tells whether a repository inside this one is the same later: its commit, and the size and
    time of its Python files, for what is not committed there. Nothing in it is opened."""
    head = git(path, "rev-parse", "--verify", "HEAD") or b""
    known, count = hashlib.sha256(head), 0
    for folder, inside, names in os.walk(path):
        inside[:] = sorted(d for d in inside if not d.startswith(".") and d not in SKIP_DIRS)
        count += len(names) + len(inside)
        if count > most:
            return hashlib.sha256(head).hexdigest()
        for name in sorted(n for n in names if n.endswith(".py")):
            try:
                st = os.lstat(os.path.join(folder, name))
            except OSError:
                continue
            known.update(("\0%s\0%d\0%d" % (os.path.relpath(os.path.join(folder, name), path), st.st_size, st.st_mtime_ns)).encode("utf-8", "surrogatepass"))
    return known.hexdigest()


def _mark(path, few):
    """What tells whether a file is the same later: its contents, or size and time for a large one
    and for one whose contents are not on this machine."""
    try:
        st = os.lstat(path)
        if stat.S_ISDIR(st.st_mode) and os.path.exists(os.path.join(path, ".git")):
            return _inner(path)
        if stat.S_ISREG(st.st_mode) and st.st_size <= SMALL and few[0] > 0 and not in_the_cloud(st):
            few[0] -= 1
            with open(path, "rb") as f:
                return hashlib.sha256(f.read(SMALL + 1)).hexdigest()
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


def _same(then, path, folder):
    if "text" in then:
        try:
            return folder.read(path, MAX_FILE_BYTES + 1) == then["text"]
        except OSError:                            # sent away since then: its size is all that can be told
            return path in folder.away and os.lstat(os.path.join(folder.root, path)).st_size == len(then["text"])
    mark = then["mark"]
    now = _mark(os.path.join(folder.root, path), [isinstance(mark, str)])
    if mark is None or now is None or isinstance(mark, str) and isinstance(now, list) and now[0] <= SMALL:
        return True                                # it cannot be read, then or now: nothing is known
    return mark == now


def comes_after(root, commit):
    """Whether what is checked out now has this commit in its history."""
    return git(root, "merge-base", "--is-ancestor", commit, "HEAD") is not None


def branch_of(root):
    """The branch that is checked out, or None when there is none. Half way through a rebase it is the
    one that is written again: Git has none checked out then."""
    name = (git(root, "symbolic-ref", "--quiet", "HEAD") or b"").decode("utf-8", "replace").strip()
    for note in () if name else ("rebase-merge/head-name", "rebase-apply/head-name"):
        path = git(root, "rev-parse", "--git-path", note)
        try:
            with open(os.path.join(root, os.fsdecode((path or b"").rstrip(b"\r\n"))), encoding="utf-8", errors="replace") as f:
                name = name or f.read(1000).strip()
        except OSError:
            continue
    return name if name.startswith("refs/heads/") else None


def _since_then(changed, names, was, folder):
    """What differs from the folder as ``was`` says it stood. ``names``: the files of the commit."""
    held = (names | {p for p, then in was.items() if then}) - {p for p, then in was.items() if not then}
    # A case-insensitive filesystem also answers yes for the old spelling of a rename.
    gone = {f["path"] for f in changed if f["status"] == "removed"} | {f["from"] for f in changed if f["status"] == "renamed"}
    out = {}
    for path, then in was.items():                 # Git is not asked: what it compares with is the commit
        here = path not in gone and os.path.lexists(os.path.join(folder.root, path))
        if bool(then) != here:
            out[path] = {"path": path, "status": "added" if here else "removed"}
        elif here and not _same(then, path, folder):
            out[path] = {"path": path, "status": "changed"}
    for f in changed:
        first = f.get("from") if f["status"] == "renamed" else None
        if f["path"] in was:
            if first and first not in was:         # the new file was there then, and the old one too
                out[first] = {"path": first, "status": "removed"}
        elif first and first not in held:
            out[f["path"]] = {"path": f["path"], "status": "added"}
        else:
            out[f["path"]] = f
            out.pop(first, None)
    return held, sorted(out.values(), key=lambda f: f["path"])


def pair(root, since="HEAD", until=None, was=None):
    """``(before, after, changed files, {"since", "until"})``: the two versions as projects.

    ``was``: how the folder differed from ``since`` at an earlier moment (``standing``); what it
    was then is compared with what it is now."""
    root = os.path.abspath(root)
    first = commit_of(root, since or "HEAD")
    last = commit_of(root, until) if until else None
    if not _required(root, "ls-tree", "--name-only", first, "."):
        # the repository is one around this folder (a home folder kept in Git, say) or older than it
        raise FlowReviewError("git-missing", "Git has no earlier version of %s: %s holds nothing below it" % (
            root, "the last commit" if (since or "HEAD") == "HEAD" else "`%s`" % since))
    changed = changed_files(root, first, last)
    if last:
        names = _words(_required(root, "ls-tree", "-r", "-z", "--name-only", last, "."))
        after = VersionProject(root, names, blobs(root, last, [n for n in names if _in_scope(n)]))
    else:
        after = Folder(root)
    names = _words(_required(root, "ls-tree", "-r", "-z", "--name-only", first, "--", "."))
    old = blobs(root, first, [n for n in names if _in_scope(n)])
    if was is not None:
        names, changed = _since_then(changed, set(names), was, after)
        old = {p: text for p, text in old.items() if p not in was}
        old.update((p, then["text"]) for p, then in was.items() if then and "text" in then)
    before = VersionProject(root, names, old)
    before.twin, after.twin = after, before
    if not last:
        moved = {f["path"] for f in changed}
        after.texts = {path: text for path, text in old.items() if path not in moved}
        after.away -= set(after.texts)
    if not last:                                    # compiled modules and folders without Python count too
        before.has_beside = lambda folder, name: (name in before.folders.get(folder, ())
                                                  or after.has_beside(folder, name))
    return before, after, changed, {"since": dict({"ref": since or "HEAD", "commit": first}, **({"asked": True} if was is not None else {})),
                                    "until": {"ref": until, "commit": last}}
