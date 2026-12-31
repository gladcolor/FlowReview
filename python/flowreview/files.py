"""What is on disk beside the steps: the files of the project, noted when a request is handed on.

After a change the graph shows every step that differs. It does not show a data
file that was edited, a setting that changed, a test that was added or output
left behind: none of those is a step. So when a request is handed to an
assistant the files of the project are noted (path, size, time and, for small
files, a digest), and afterwards the same walk says which were added, removed
or changed. That is the other half of "and nothing else".

It says no more than it looked at. A file that has a digest in the note is read
again and compared by content, whatever its size and time say; a large one is
compared by size and time, and the count of those is given; a path that could
not be read, then or now, is listed as not compared instead of as removed or
unchanged. A file is put down to a recorded run only while it still is as that
run left it.

Reading only. Nothing in the project is opened for writing and nothing is run.
The note is kept in the review store (``manifests/<id>.json``).
"""

from __future__ import annotations

import hashlib
import os

from .model import canonical_json, now_iso, sha
from .project import SKIP_DIRS, in_the_cloud

SCHEMA = "flowreview.files/1"
MAX_FILES = 20000  # a project with more is not compared: half a list would read as "nothing else"
HASH_BYTES = 1024 * 1024  # a file up to this size gets a digest, so that touching it is not a change
HASH_BUDGET = 64 * 1024 * 1024  # in all; past it, size and time have to do
LIST = 40  # paths listed of each kind


def _walk(root, store_dir, unread=None):
    """(path relative to the root, size, time in ns, full path) of every file that counts.

    Left out: the review store, folders whose name begins with a dot (``.git``, ``.venv``),
    and the folders a project scan leaves out (caches, environments, build output).
    What could not be listed or looked at goes into ``unread`` (a folder with a slash at
    its end): it was not compared, which is not the same as not being there.
    """
    root = os.path.abspath(root)
    store_dir = os.path.normcase(os.path.abspath(store_dir)) if store_dir else None

    def rel_of(full):
        return os.path.relpath(full, root).replace(os.sep, "/")

    def failed(err):
        if unread is not None and getattr(err, "filename", None):
            unread.append(rel_of(err.filename).rstrip("/") + "/")

    for dirpath, dirnames, filenames in os.walk(root, onerror=failed):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS
                             and os.path.normcase(os.path.join(dirpath, d)) != store_dir)
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            try:
                info = os.stat(full)
            except OSError:
                if unread is not None:
                    unread.append(rel_of(full))
                continue
            yield rel_of(full), info.st_size, info.st_mtime_ns, full


def _digest(path):
    """None for what cannot be read, and for a file whose contents are only in the cloud: opening it would fetch it."""
    h = hashlib.sha1()
    try:
        if in_the_cloud(os.stat(path)):
            return None
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()[:16]


def take(root, store_dir=None):
    """The files of the project as they are now."""
    found, budget, truncated, unread = {}, HASH_BUDGET, False, []
    for rel, size, mtime, full in _walk(root, store_dir, unread):
        if len(found) >= MAX_FILES:
            truncated = True
            break
        digest = None
        if size <= HASH_BYTES and size <= budget:
            digest = _digest(full)
            budget -= size
        found[rel] = [size, mtime, digest]
    out = {"schema": SCHEMA, "files": found, "truncated": truncated}
    if unread:
        out["unread"] = sorted(set(unread))
    out["id"] = "fm_" + sha(canonical_json(out), 12)
    out["takenAt"] = now_iso()
    return out


def save(store, manifest):
    """Keep a note in the store; the same state of the project is kept once.

    The time in the file is that of the first note of this state. Whoever takes a note
    keeps the time of their own (``takenAt`` of what :func:`take` returned): two handoffs
    of an unchanged project share the file and not the moment.
    """
    path = store.path("manifests", manifest["id"] + ".json")
    store._inside(path)
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        store.write_json(path, manifest, compact=True)
    return manifest["id"]


def load(store, manifest_id):
    if not manifest_id or "/" in manifest_id or "\\" in manifest_id:
        return None
    return store.read_json(store.path("manifests", manifest_id + ".json"))


def _key(rel):
    """A path as the file system tells files apart: on Windows ``DATA.TXT`` is ``Data.txt``."""
    return os.path.normcase(rel.replace("/", os.sep))


def written_by(run_records, since):
    """path in the project (as :func:`_key` gives it) -> (id of the latest recorded run that
    wrote it, how that run left it), of the runs started after ``since``.

    How the run left it is ``[size, time, digest or None]``, or None when the file was gone
    at the end of the run. A record that does not say how it left its files (``files.state``
    is missing) names no file here: that it opened one for writing does not make what is
    there now its work.
    """
    out = {}
    found = [r for r in run_records or () if (r.get("startedAt") or "") >= (since or "")]
    for rec in sorted(found, key=lambda r: r.get("startedAt") or ""):
        noted = rec.get("files") or {}
        if "state" not in noted:
            continue
        for rel in noted.get("written") or ():
            out[_key(rel)] = (rec["runId"], (noted.get("state") or {}).get(rel))
    return out


def _as_left(left, size, mtime, full):
    """Is the file still what a run left? By content where the run kept a digest."""
    if left is None or left[0] != size:
        return False
    if left[2] is not None:
        return _digest(full) == left[2]
    return left[1] == mtime


def differ(root, store_dir, manifest, graph_files=(), run_records=None, since=None):
    """What differs on disk from a note taken earlier.

    ``graph_files`` are the source files the graph reads: a change in one of those shows as
    steps, so they are listed apart (``source``) and not among what the graph does not show.
    With ``run_records``, a file that a run recorded since then wrote, and that still is as
    that run left it, says so (``byRun``): nobody has to ask where it came from. One that
    was changed again afterwards says that instead (``afterRun``) and stays open.
    ``since`` is when the note was taken for this comparison, if not when the file was made.
    """
    if not manifest:
        return None
    since = since or manifest.get("takenAt")
    out = {"since": since, "manifest": manifest.get("id"),
           "added": [], "removed": [], "changed": [], "source": [], "more": 0, "truncated": False,
           "unread": [], "unreadCount": 0, "bySizeAndTime": 0}
    if manifest.get("truncated"):
        out["truncated"] = True
        return out
    then = manifest["files"]
    on_graph = set(graph_files)
    seen, now = set(), {}
    unread = list(manifest.get("unread") or ())
    was_unread = set(unread)
    found = {"added": [], "removed": [], "changed": []}
    for rel, size, mtime, full in _walk(root, store_dir, unread):
        if len(seen) >= MAX_FILES:
            out["truncated"] = True
            break
        seen.add(rel)
        before = then.get(rel)
        if before is None:
            if rel in was_unread:
                continue  # could not be looked at then: there is nothing to compare it with
            kind = "added"
        elif before[2] is not None:
            # a digest was kept, so the content decides: a file can be changed and given its
            # old size and time back
            if before[0] == size:
                digest = _digest(full)
                if digest is None:
                    unread.append(rel)
                    continue
                if digest == before[2]:
                    continue
            kind = "changed"
        else:
            out["bySizeAndTime"] += 1
            if before[0] == size and before[1] == mtime:
                continue
            kind = "changed"
        now[rel] = (size, mtime, full)
        if rel in on_graph:
            out["source"].append(rel)
        else:
            found[kind].append(rel)
    hidden = set(unread)
    folders = tuple(p for p in hidden if p.endswith("/"))
    if not out["truncated"]:
        for rel in then:
            if rel in seen or rel in hidden or rel.startswith(folders):
                continue  # there, or not looked at: not known to be gone
            (out["source"] if rel in on_graph else found["removed"]).append(rel)
    wrote = written_by(run_records, since)
    by, after = {}, {}
    for kind in ("added", "changed", "removed"):
        for rel in found[kind]:
            if _key(rel) not in wrote:
                continue
            run_id, left = wrote[_key(rel)]
            if (left is None) if kind == "removed" else _as_left(left, *now[rel]):
                by[rel] = run_id
            else:
                after[rel] = run_id
    for kind, paths in found.items():
        paths.sort()
        out[kind] = paths[:LIST]
        out["more"] += max(0, len(paths) - LIST)
    out["source"].sort()
    out["count"] = sum(len(paths) for paths in found.values())
    out["byRun"], out["afterRun"] = by, after
    out["unread"] = sorted(hidden)[:LIST]
    out["unreadCount"] = len(hidden)
    # what nothing on record accounts for: the files to look at
    out["open"] = out["count"] - len(by)
    return out


def text(diff):
    """The same in words, for an assistant or a terminal."""
    if not diff:
        return ""
    if diff.get("truncated"):
        return ("The project holds more than %d files: what changed on disk beside the steps was "
                "not compared.\n" % MAX_FILES)
    lines = []
    by, after = diff.get("byRun") or {}, diff.get("afterRun") or {}
    for kind in ("added", "changed", "removed"):
        for rel in diff[kind]:
            note = ""
            if rel in by:
                note = ", %s by the recorded run `%s`" % ("removed" if kind == "removed" else "written", by[rel])
            elif rel in after:
                note = ", changed again after the recorded run `%s` wrote it" % after[rel]
            lines.append("- %s: `%s`%s" % (kind, rel, note))
    if diff["more"]:
        lines.append("- and %d more" % diff["more"])
    if not lines:
        lines.append("Nothing beside the source the graph reads%s."
                     % (" in what could be compared" if diff.get("unreadCount") else ""))
    if diff.get("unreadCount"):
        lines.append("Not compared, because they could not be read then or now (%d): %s."
                     % (diff["unreadCount"], ", ".join("`%s`" % rel for rel in diff["unread"])))
    if diff.get("bySizeAndTime"):
        lines.append("%d large file(s) were compared by size and time only." % diff["bySizeAndTime"])
    if diff["source"]:
        lines.append("Source the graph reads, shown as steps above: %s."
                     % ", ".join("`%s`" % rel for rel in diff["source"][:LIST]))
    return "\n".join(lines) + "\n"
