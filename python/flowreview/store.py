"""The on-disk review store (``<project>/.flowreview`` unless redirected).

Layout::

    README.md          how humans and AI agents read and cite this store
    index.json         entries: current graph, confirmed baseline, version history
    snapshots/<g>.json one file per graph version (content-addressed)
    runs/<r>.json      imported run records (summaries; raw artifacts stay where they are)
    reviews.jsonl      review records, one JSON object per line
    experiments.json   comparison plans
    discussions/       AI contexts and pasted answers
    exports/           JSON exports and regression-check descriptions
    manifests/         the project's files as they were when a request was handed on
    cache/             disposable (ignored by the store's own .gitignore)

This is the only place the tool writes. The analyzed source is never touched.
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import tempfile
import threading
import time

from .model import (EXPERIMENT_SCHEMA, INDEX_SCHEMA, VERSION, FlowReviewError,
                    now_iso)

HISTORY_LIMIT = 200


_HELD = {}   # (process, thread, lock file) -> nesting depth


def _lock_handle(handle):
    """Nonblocking. The OS releases the lock when the handle closes."""
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def writes_reviews(fn):
    """For a function ``fn(store, ...)`` that reads the review records, changes them and
    writes them back: nobody else writes in between."""
    @functools.wraps(fn)
    def inner(store, *args, **kwargs):
        with store.reviews_locked():
            return fn(store, *args, **kwargs)
    return inner


def _steady(fn, tries=60, pause=0.025):
    """Call ``fn``, again for a moment when the file is not to be had (PermissionError).

    A store is read by one process while another writes it: the canvas loads while a
    recorder in a terminal imports its run. On Windows a file cannot be opened in the
    instant it is being replaced, nor replaced while somebody reads it. That is two
    processes meeting, not a damaged store, and it is over in milliseconds.
    """
    for left in range(tries - 1, -1, -1):
        try:
            return fn()
        except PermissionError:
            if not left:
                raise
            time.sleep(pause)


def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


AS_GIVEN = ("call", "calls")   # what an entry is called with: kept in the order it was given


def _in_order(obj):
    if isinstance(obj, dict):
        # a node's `calls` is a list (what the step calls): in order like everything else
        return {key: value if key in AS_GIVEN and isinstance(value, dict) else _in_order(value)
                for key, value in sorted(obj.items())}
    if isinstance(obj, (list, tuple)):
        return [_in_order(item) for item in obj]
    return obj


class Store:
    def __init__(self, root, store_dir=None):
        self.root = os.path.abspath(root)
        self.dir = os.path.abspath(store_dir) if store_dir else os.path.join(self.root, ".flowreview")

    # -- low level ---------------------------------------------------------
    def path(self, *parts):
        path = os.path.join(self.dir, *parts)
        if any(os.path.basename(part) != part or part in (".", "..") for part in parts):
            self._inside(path)
        return path

    def _inside(self, path):
        base = os.path.normcase(os.path.realpath(self.dir))
        actual = os.path.normcase(os.path.realpath(path))
        if not actual.startswith(base.rstrip(os.sep) + os.sep):
            raise FlowReviewError("store-corrupt", "a path leads outside the review store", path=path)

    def exists(self):
        return os.path.isfile(self.path("index.json"))

    def ensure(self):
        for sub in ("snapshots", "runs", "discussions", "exports", "cache"):
            self._inside(self.path(sub))
            os.makedirs(self.path(sub), exist_ok=True)
        ignore = self.path(".gitignore")
        try:
            with open(ignore, "x", encoding="utf-8", newline="\n") as f:
                f.write("# generated caches; everything else here is review state worth keeping\n"
                        "cache/\n")
        except FileExistsError:
            pass
        return self

    def read_json(self, path, default=None):
        try:
            return _steady(lambda: _read_json(path))
        except FileNotFoundError:
            return default
        except (OSError, ValueError) as exc:
            raise FlowReviewError("store-corrupt", "cannot read %s: %s" % (path, exc), path=path)

    def write_json(self, path, obj, compact=False, as_given=False, *, explicit_export=False):
        """Keys are written in order, so that a file reads the same whoever wrote it. Not
        what stands under ``call`` or ``calls`` (and nothing at all with ``as_given``): that
        is what an entry is called with, and the order of a dict's keys is part of a call."""
        if not explicit_export:
            self._inside(path)
        obj = obj if as_given else _in_order(obj)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace", newline="\n") as f:
                if compact:
                    json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
                else:
                    json.dump(obj, f, ensure_ascii=False, indent=1)
                f.write("\n")
            _steady(lambda: os.replace(tmp, path))
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- index -------------------------------------------------------------
    def index(self):
        idx = self.read_json(self.path("index.json"))
        if idx is None:
            idx = {"schema": INDEX_SCHEMA, "tool": VERSION, "entries": {}}
        idx.setdefault("entries", {})
        return idx

    def save_index(self, idx):
        self.ensure()
        self.write_json(self.path("index.json"), idx)

    def entries(self):
        return self.index()["entries"]

    def resolve_entry(self, key=None):
        """Return a valid entry key; with ``None`` there must be exactly one entry."""
        entries = self.entries()
        if key:
            key = key.replace("\\", "/")
            if key in entries:
                return key
            matches = [k for k in entries if k.endswith("::" + key) or k.split("::")[0] == key]
            if len(matches) == 1:
                return matches[0]
            raise FlowReviewError(
                "entry-unknown", "no analyzed entry `%s` in this store" % key,
                known=sorted(entries))
        if len(entries) == 1:
            return next(iter(entries))
        if not entries:
            raise FlowReviewError("store-empty",
                                  "no flow has been generated for this project yet")
        raise FlowReviewError("entry-required",
                              "several entries exist; pass --entry", known=sorted(entries))

    def entry(self, key):
        return self.entries()[self.resolve_entry(key)]

    # -- snapshots ---------------------------------------------------------
    def snapshot_path(self, graph_version):
        return self.path("snapshots", graph_version + ".json")

    def has_snapshot(self, graph_version):
        return bool(graph_version) and os.path.isfile(self.snapshot_path(graph_version))

    def load_snapshot(self, graph_version, raw=False):
        """A stored graph, with what people and assistants gave it laid over it: the stages
        that group its steps and the captions that say what a step does.

        ``raw`` returns the snapshot as the analyzer wrote it.
        """
        if not graph_version:
            return None
        snap = self.read_json(self.snapshot_path(graph_version))
        if snap is not None and not raw:
            from . import captions, stages
            stages.apply(snap, self.read_json(self.path(stages.FILE)))
            captions.apply(snap, self.read_json(self.path(captions.FILE)))
        return snap

    @writes_reviews
    def save_snapshot(self, snap, current=True):
        """Store a snapshot and make it the entry's current graph.

        With ``current=False`` it is stored and the entry is left as it is: its current
        graph, its history, when it was last analysed. That is for the graph of a text that
        is no longer the source (a run whose source was saved while it ran): a run can be
        tied to it, and nothing takes it for the program as it is. A first run can
        be linked to its snapshot without publishing it as the current graph.
        """
        self.ensure()
        version = snap["graphVersion"]
        key = snap["entry"]["key"]
        # Two texts can have the same graph id. A late run must not replace the newer text.
        if current or not self.has_snapshot(version):
            self.write_json(self.snapshot_path(version), snap, compact=True)
        idx = self.index()
        entry = idx["entries"].get(key)
        if not current:
            return {"graphVersion": version, "previous": (entry or {}).get("current"), "changed": False}
        if entry is None:
            entry = {"key": key, "file": snap["entry"]["file"],
                     "qualname": snap["entry"]["qualname"], "kind": snap["entry"]["kind"],
                     "current": None, "baseline": None, "baselineHistory": [], "history": []}
            idx["entries"][key] = entry
        previous = entry.get("current")
        entry["current"] = version
        entry["analyzedAt"] = snap["createdAt"]
        entry["config"] = snap["analyzer"]["config"]
        entry["lastError"] = None
        hist = entry.setdefault("history", [])
        code = snap.get("codeVersion")
        if not hist or hist[-1]["graphVersion"] != version \
                or hist[-1].get("codeVersion", {}).get("contentDigest") != (code or {}).get("contentDigest"):
            hist.append({"graphVersion": version, "codeVersion": code,
                         "analyzedAt": snap["createdAt"]})
            del hist[:-HISTORY_LIMIT]
        self.save_index(idx)
        return {"graphVersion": version, "previous": previous, "changed": previous != version}

    @writes_reviews
    def record_failure(self, key, error):
        """Remember that analysis failed while keeping the last good graph current."""
        idx = self.index()
        entry = idx["entries"].get(key)
        if entry is None:
            return None
        entry["lastError"] = dict(error, at=now_iso())
        self.save_index(idx)
        return entry.get("current")

    def current_snapshot(self, key):
        entry = self.entry(key)
        snap = self.load_snapshot(entry.get("current"))
        if snap is None:
            raise FlowReviewError("snapshot-missing",
                                  "the current graph %s is not in the store" % entry.get("current"))
        return snap

    def versions_with_digest(self, content_digest):
        """Graph versions whose analyzed files had this content digest."""
        out = []
        if not content_digest:
            return out
        for key, entry in self.entries().items():
            for item in entry.get("history", []):
                if (item.get("codeVersion") or {}).get("contentDigest") == content_digest:
                    out.append((key, item["graphVersion"]))
        return out

    # -- baseline ----------------------------------------------------------
    def baseline(self, key):
        return self.entry(key).get("baseline")

    @writes_reviews
    def confirm_baseline(self, key, graph_version, by, note=""):
        key = self.resolve_entry(key)
        idx = self.index()
        entry = idx["entries"][key]
        graph_version = graph_version or entry.get("current")
        snapshot = self.load_snapshot(graph_version, raw=True)
        if not snapshot or snapshot["entry"]["key"] != key:
            raise FlowReviewError("snapshot-missing",
                                  "no graph %s for entry %s in the store" % (graph_version, key))
        if entry.get("baseline"):
            entry.setdefault("baselineHistory", []).append(entry["baseline"])
        entry["baseline"] = {"graphVersion": graph_version, "confirmedAt": now_iso(),
                             "confirmedBy": by, "note": note or ""}
        self.save_index(idx)
        return entry["baseline"]

    # -- runs --------------------------------------------------------------
    @contextlib.contextmanager
    def reserve_run(self, run_id):
        """Exclude another writer for this id without holding the review lock
        while project code runs. Closing the handle (also on process death)
        releases the lock. Leave the empty file in cache so all contenders
        always lock the same file.
        """
        self.run_path(run_id)  # validate before using the name
        self.ensure()
        lock_path = self.path("cache", "run-" + run_id + ".lock")
        self._inside(lock_path)
        with open(lock_path, "a+b") as handle:
            try:
                _lock_handle(handle)
            except OSError as exc:
                raise FlowReviewError("run-exists", "run `%s` is already being recorded" % run_id,
                                      runId=run_id) from exc
            yield

    def run_path(self, run_id):
        # an id is a name in the store and never a way out of it: `runs.normalize` holds the ids
        # of imported records to the same letters
        if not (isinstance(run_id, str) and run_id.replace("_", "").replace("-", "").isalnum()):
            raise FlowReviewError("run-missing", "no run `%s` in this store: a run id is made of letters, "
                                                 "digits, `_` and `-`" % (run_id,))
        return self.path("runs", run_id + ".json")

    def save_run(self, record):
        self.ensure()
        self.write_json(self.run_path(record["runId"]), record)

    def load_run(self, run_id):
        rec = self.read_json(self.run_path(run_id))
        if rec is None:
            raise FlowReviewError("run-missing", "no run `%s` in this store" % run_id)
        return rec

    def list_runs(self):
        folder = self.path("runs")
        out = []
        if not os.path.isdir(folder):
            return out
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json") and not name.startswith(".tmp-"):
                rec = self.read_json(os.path.join(folder, name))
                # A backup or merge copy cannot stand in for the named run
                # in a listing, plan or the bundle's run cache.
                if (isinstance(rec, dict) and isinstance(rec.get("runId"), str)
                        and rec["runId"] and name == rec["runId"] + ".json"):
                    out.append(rec)
        out.sort(key=lambda r: (r.get("startedAt") or "", r["runId"]))
        return out

    # -- reviews -----------------------------------------------------------
    def load_reviews(self):
        path = self.path("reviews.jsonl")

        def read():
            out = []
            with open(path, "r", encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        out.append(json.loads(line))
                    except ValueError as exc:
                        raise FlowReviewError("store-corrupt",
                                              "reviews.jsonl line %d: %s" % (n, exc), path=path)
            return out

        try:
            return _steady(read)
        except FileNotFoundError:
            return []

    @contextlib.contextmanager
    def reviews_locked(self, wait=15.0):
        """One writer of the review records at a time, across processes.

        The file is rewritten as a whole, and an assistant's report can arrive while the
        extension notes something else: whoever changes a record reads the records inside
        this and writes them before leaving. A kernel lock protects long
        writes and serializes recovery of the older reviews.lock marker.
        """
        self.ensure()
        path = self.path("reviews.lock")
        key = (os.getpid(), threading.get_ident(), os.path.normcase(os.path.abspath(path)))
        if _HELD.get(key):
            _HELD[key] += 1
            try:
                yield
            finally:
                _HELD[key] -= 1
            return
        deadline = time.monotonic() + wait

        def retry():
            if time.monotonic() >= deadline:
                raise FlowReviewError("store-busy", "another process is writing the review records", path=path)
            time.sleep(0.05)

        guard_path = self.path("cache", "reviews.guard")
        self._inside(guard_path)
        with open(guard_path, "a+b") as guard:
            while True:
                try:
                    _lock_handle(guard)
                    break
                except OSError:
                    retry()
            # Older versions use an empty marker. A marked file left by
            # this version is abandoned if we hold the kernel lock.
            marker = b"guarded\n"
            while True:
                try:
                    with open(path, "xb") as f:
                        f.write(marker)
                    break
                except (FileExistsError, PermissionError):
                    try:
                        with open(path, "rb") as f:
                            abandoned = f.read(len(marker)) == marker
                        if abandoned or time.time() - os.path.getmtime(path) > 60:
                            os.unlink(path)
                            continue
                    except OSError:
                        pass
                    retry()
            _HELD[key] = 1
            try:
                yield
            finally:
                _HELD.pop(key, None)
                try:
                    os.unlink(path)
                except OSError:
                    pass

    def save_reviews(self, records):
        self.ensure()
        path = self.path("reviews.jsonl")
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".jsonl", dir=self.dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            _steady(lambda: os.replace(tmp, path))
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- experiments / discussions ----------------------------------------
    def load_experiments(self):
        data = self.read_json(self.path("experiments.json"))
        if not data:
            return []
        return data.get("experiments", [])

    def save_experiments(self, experiments):
        self.ensure()
        self.write_json(self.path("experiments.json"),
                        {"schema": EXPERIMENT_SCHEMA, "experiments": experiments})

    def save_discussion(self, record):
        name = record.get("id")
        if not isinstance(name, str) or not name.replace("_", "").replace("-", "").isalnum():
            raise FlowReviewError("store-corrupt", "invalid discussion id")
        self.ensure()
        self.write_json(self.path("discussions", name + ".json"), record)

    def load_discussions(self):
        folder = self.path("discussions")
        out = []
        if not os.path.isdir(folder):
            return out
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json") and not name.startswith(".tmp-"):
                rec = self.read_json(os.path.join(folder, name))
                if isinstance(rec, dict) and rec.get("id"):
                    out.append(rec)
        out.sort(key=lambda r: r.get("createdAt") or "")
        return out

    # -- README for people and agents -------------------------------------
    def write_readme(self, cli_path=None):
        self.ensure()
        cli = cli_path or "<path to>/flowreview_cli.py"
        text = README_TEMPLATE.format(cli=cli.replace("\\", "/"),
                                      root=self.root.replace("\\", "/"),
                                      store=self.dir.replace("\\", "/"),
                                      version=VERSION)
        path = self.path("README.md")
        try:
            with open(path, "r", encoding="utf-8") as f:
                if f.read() == text:
                    return
        except OSError:
            pass
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=self.dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            _steady(lambda: os.replace(tmp, path))
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)


README_TEMPLATE = """# Flow Review store

Generated by the Algorithm Flow Review extension (flowreview {version}). This folder
holds the algorithm flow graph of this project and the review history attached
to it. The same data drives the VS Code canvas and any AI assistant: read it,
do not guess.

**For AI assistants starting a new session:** run `status` first (below). It tells
you the confirmed baseline, what changed since, what is still unverified, and
the open questions. Then pull nodes, evidence and reviews as needed.

## Query interface

```
python "{cli}" --root "{root}" --store "{store}" <command>
```

| Command | Answers |
|---|---|
| `status` | confirmed baseline, changes since, pending verification, open review items |
| `entries` | analyzed entry points and their current / baseline graph versions |
| `graph --outline [--flow F]` | the step tree of the entry flow (or one callee flow) |
| `node <id>` | one node: code evidence, reads/writes, calls, parameters, certainty, edges |
| `neighbors <id> --direction up\\|down --kind data\\|control\\|call` | upstream / downstream |
| `evidence <id>` | static evidence, run observations, reviews, change status for a node |
| `diff` | baseline -> current (or `--from g_a --to g_b`) |
| `run list`, `run show <r>`, `run compare <a> <b>` | imported run records and comparisons |
| `review list [--node <id>]` | decisions, questions, assumptions, conclusions |
| `review add --target node:<id> --kind question --author ai:<name> --content "..."` | leave a finding |
| `caption list [--flow <function>]` | the steps of a function whose source does not say what they do (no docstring, no comment) |
| `--stdin caption set` with `{{"captions": [{{"id": "<node id>", "text": "..."}}], "author": "ai:<name>"}}` | say in one line what each of those steps does; shown as your inference until a person takes it over |
| `check list` | behaviour a person accepted and kept as a check, with how each did when last run (`pass`, `fail`, `not-reached`, `stale` when the code has changed since) |
| `request list --open` | what a person has asked to be changed, and where each request stands (asked, handed, changed, observed) |
| `request show <id>` | one request with everything needed to act on it: the step, its code, what flows in and out, what is settled around it |
| `request report <id> --author ai:<name> --content "..."` | say what you changed for a request; whether it is done is read off the graph and decided by the person |
| `request add --target node:<id> --author ai:<name> --content "..."` | propose a change; it stays a proposal until a person takes it up |
| `resolve "[[fr:node:<id>@<g>]]"` | check that a reference is valid and current |
| `analyze --entry :project`, then `graph --outline --entry :project` | the whole project as one graph: its entries under one root, each a call to its function |
| `overview` | the whole project found by a scan: entry points, what is read and written, environment variables, command-line options, files; and the notes people and assistants left |
| `overview note --section about\\|entries\\|inputs\\|outputs\\|behavior\\|parts [--subject <entry key>] --content "..." --author ai:<name>` | say in words what the software is for, what an entry does, what to watch out for |
| `stage list [--flow F]` | the blocks of a function: their steps (ids, lines, reads/writes) and how they are grouped into stages |
| `stage add --nodes <id>,<id> --title "..." --note "..." --author ai:<name>` | group the run of steps between two steps (or stages) of one block into a named stage |
| `stage set --block <id> --stages '[{{"first": id, "last": id, "title": "...", "note": "..."}}]' --author ai:<name>` | regroup a whole block at once |

Every command prints one JSON object. Missing evidence is stated explicitly
(`unobserved`, `unknown`, `missing`); it never means "did not happen".

## Citing

Refer to graph objects with tokens so the reader can click back to the canvas:

- `[[fr:node:<nodeId>@<graphVersion>]]`, `[[fr:edge:<edgeId>@<graphVersion>]]`
- `[[fr:run:<runId>]]`, `[[fr:obs:<runId>/<nodeId>]]`
- `[[fr:review:<reviewId>]]`, `[[fr:exp:<experimentId>]]`, `[[fr:graph:<graphVersion>]]`

State what each claim rests on: static analysis of source, an observed run, your
own inference, or a human-confirmed expectation. If the evidence is missing,
say which run or record would settle it.

## Rules

- The analyzed source is read-only for this tool. Nothing here executes it.
- Only a person may confirm a baseline, a review record or an expected result.
  Never pass `--human`.
- A run comparison speaks for the recorded scenario only, not for all inputs.
- Stages (`stages.json`) are a reading aid laid over the graph: they change no
  node, edge or graph version. A stage you add is shown as your inference
  until a person takes it over; you cannot rename or dissolve a stage a person
  made. Name a stage by what its steps do, and say in `--note` what it is for.

## Files

`index.json` entries and version history · `snapshots/` graph versions ·
`runs/` run records · `reviews.jsonl` review records · `experiments.json`
comparison plans · `discussions/` AI contexts and answers · `exports/` ·
`manifests/` the project's files as noted when a request was handed on ·
`cache/` disposable.
"""
