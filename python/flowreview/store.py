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
    cache/             disposable (ignored by the store's own .gitignore)

This is the only place the tool writes. The analyzed source is never touched.
"""

from __future__ import annotations

import json
import os
import tempfile

from .model import (EXPERIMENT_SCHEMA, INDEX_SCHEMA, VERSION, FlowReviewError,
                    now_iso)

HISTORY_LIMIT = 200


class Store:
    def __init__(self, root, store_dir=None):
        self.root = os.path.abspath(root)
        self.dir = os.path.abspath(store_dir) if store_dir else os.path.join(self.root, ".flowreview")

    # -- low level ---------------------------------------------------------
    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def exists(self):
        return os.path.isfile(self.path("index.json"))

    def ensure(self):
        for sub in ("snapshots", "runs", "discussions", "exports", "cache"):
            os.makedirs(self.path(sub), exist_ok=True)
        ignore = self.path(".gitignore")
        if not os.path.exists(ignore):
            with open(ignore, "w", encoding="utf-8", newline="\n") as f:
                f.write("# generated caches; everything else here is review state worth keeping\n"
                        "cache/\n")
        return self

    def read_json(self, path, default=None):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return default
        except (OSError, ValueError) as exc:
            raise FlowReviewError("store-corrupt", "cannot read %s: %s" % (path, exc), path=path)

    def write_json(self, path, obj, compact=False):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                if compact:
                    json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
                else:
                    json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
                f.write("\n")
            os.replace(tmp, path)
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
        """A stored graph, with the stages people and assistants gave it laid over it.

        ``raw`` returns the snapshot as the analyzer wrote it.
        """
        if not graph_version:
            return None
        snap = self.read_json(self.snapshot_path(graph_version))
        if snap is not None and not raw:
            from . import stages
            stages.apply(snap, self.read_json(self.path(stages.FILE)))
        return snap

    def save_snapshot(self, snap):
        """Store a snapshot and make it the entry's current graph."""
        self.ensure()
        version = snap["graphVersion"]
        key = snap["entry"]["key"]
        self.write_json(self.snapshot_path(version), snap, compact=True)
        idx = self.index()
        entry = idx["entries"].get(key)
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

    def confirm_baseline(self, key, graph_version, by, note=""):
        key = self.resolve_entry(key)
        idx = self.index()
        entry = idx["entries"][key]
        graph_version = graph_version or entry.get("current")
        if not self.has_snapshot(graph_version):
            raise FlowReviewError("snapshot-missing",
                                  "graph %s is not in the store" % graph_version)
        if entry.get("baseline"):
            entry.setdefault("baselineHistory", []).append(entry["baseline"])
        entry["baseline"] = {"graphVersion": graph_version, "confirmedAt": now_iso(),
                             "confirmedBy": by, "note": note or ""}
        self.save_index(idx)
        return entry["baseline"]

    # -- runs --------------------------------------------------------------
    def run_path(self, run_id):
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
                if isinstance(rec, dict) and rec.get("runId"):
                    out.append(rec)
        out.sort(key=lambda r: (r.get("startedAt") or "", r["runId"]))
        return out

    # -- reviews -----------------------------------------------------------
    def load_reviews(self):
        path = self.path("reviews.jsonl")
        out = []
        try:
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
        except FileNotFoundError:
            pass
        return out

    def save_reviews(self, records):
        self.ensure()
        path = self.path("reviews.jsonl")
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".jsonl", dir=self.dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            os.replace(tmp, path)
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
        self.ensure()
        self.write_json(self.path("discussions", record["id"] + ".json"), record)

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
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)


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
| `resolve "[[fr:node:<id>@<g>]]"` | check that a reference is valid and current |
| `analyze --entry :project`, then `graph --outline --entry :project` | the whole project as one graph: its entries under one root, each a call to its function |
| `overview` | the whole project found by a scan: entry points, what is read and written, environment variables, command-line options, files; and the notes people and assistants left |
| `overview note --section about\|entries\|inputs\|outputs\|behavior\|parts [--subject <entry key>] --content "..." --author ai:<name>` | say in words what the software is for, what an entry does, what to watch out for |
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
`cache/` disposable.
"""
