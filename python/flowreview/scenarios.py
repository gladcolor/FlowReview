"""A way a person kept to run an entry again and see which steps it reaches.

A scenario says only what its record shows, and where the record does not show, it says
"not known":

- A kept step is a statement and not only a place. A node id names a place in the source
  (the second assignment to ``x`` in this block), so with each step the code of the
  statement is kept, and a run answers one of three for it: reached, not reached, or not
  known (gone, changed, or a line trace that cannot distinguish a test from entry).
- What it watches is what the run it was kept from was heard to do: the files it read, the
  files it looked for and did not find, the folders it listed. What was read and cannot be
  watched is counted, and a run that was not listened to says so.
- Its last run speaks for it only while that run is of the program as it is
  (``checks.freshness``) and was made on the files as kept.

Kept in ``<store>/scenarios.json``. A record of that file that is not whole (a merge gone
wrong, an edit by hand) is left where it is, left out of every answer and reported.
"""

from __future__ import annotations

import os
import re
import stat
from uuid import uuid4

from . import checks, files, plan, runs
from .model import FlowReviewError, now_iso, ordered_json, sha

SCENARIOS_SCHEMA = "flowreview.scenarios/1"
FILE = "scenarios.json"
# an id goes on a command line (`--scenario <id>`): it is held to what `add` makes
ID = re.compile(r"^sc_[0-9a-f]{10}$")
# what `--changed-inputs` lets a run go ahead with. Nothing that is missing.
WAIVED = ("input-changed", "file-changed", "file-appeared", "folder-changed")
UNKNOWN_ENTRY = "the scenario names an entry this store does not know"


def load(store):
    data = store.read_json(store.path(FILE), {"schema": SCENARIOS_SCHEMA, "scenarios": []})
    if (not isinstance(data, dict) or data.get("schema") != SCENARIOS_SCHEMA
            or not isinstance(data.get("scenarios"), list)):
        raise FlowReviewError("store-corrupt", "invalid or unsupported scenarios.json")
    return data


def _a_folder(kept):
    """Whether ``kept`` is what is kept of a folder: how many names, their digest, and the
    names left out of both because the run made them itself."""
    return (isinstance(kept, dict) and type(kept.get("names")) is int and isinstance(kept.get("digest"), str)
            and isinstance(kept.get("wrote"), list) and all(isinstance(n, str) for n in kept["wrote"]))


def _a_result(last, steps):
    """Why a ``lastRun`` cannot be read, or None."""
    if not isinstance(last, dict):
        return "Its `lastRun` is not an object."
    rid = last.get("runId")
    if (not isinstance(rid, str) or not rid.replace("_", "").replace("-", "").isalnum()
            or last.get("status") not in ("ok", "failed")
            or any(type(last.get(k, False)) is not bool for k in ("waived", "sourceMoved"))):
        return "Its `lastRun` does not name a run and how it ended."
    for key in ("reached", "notReached"):
        if not isinstance(last.get(key), list) or not all(isinstance(i, str) for i in last[key]):
            return "Its `lastRun` has no list `%s`." % key
    unknown = last.get("notKnown", [])
    if not isinstance(unknown, list) or not all(isinstance(u, dict) and isinstance(u.get("id"), str) for u in unknown):
        return "The `notKnown` of its `lastRun` is not a list of steps."
    for u in unknown:
        why = u.get("why")
        if (why not in ("gone", "changed", "unproven")
                or (why == "changed" and type(u.get("reached")) is not bool)
                or (why != "changed" and "reached" in u)
                or (why != "gone" and not (isinstance(u.get("label"), str)
                                            and isinstance(u.get("file"), str)
                                            and type(u.get("line")) is int))):
            return "Its last run gives an invalid reason or details for an unknown step."
    answers = last["reached"] + last["notReached"] + [u["id"] for u in unknown]
    if sorted(answers) != sorted(s["id"] for s in steps):
        return "Its last run must give one answer for each kept step."
    if not isinstance(last.get("changedInputs", []), list):
        return "The `changedInputs` of its `lastRun` is not a list."
    for change in last.get("changedInputs", []):
        if (not isinstance(change, dict) or change.get("kind") not in WAIVED
                or not all(isinstance(change.get(k), str) for k in ("name", "was", "now"))):
            return "Its last run has an invalid change of input."
    code = last.get("code", {})
    if not isinstance(code, dict) or any(not checks.inside(k) or not checks.a_state(v) for k, v in code.items()):
        return "Its last run has an invalid record of loaded code."
    if not isinstance(last.get("error", ""), str):
        return "The `error` of its `lastRun` is not text."
    return None


def problem_of(record):
    """Why a record of scenarios.json is not whole, in one sentence; None when it is.

    The file is the store's, and a store comes with a clone, goes through merges and can be
    edited by hand. What is read from it is joined to the project root, looked for on disk
    and put on a command line, so a record is used only when each of those parts is what
    ``add`` writes: an id of the form ``add`` gives, names under ``reads`` and ``folders``
    that stay inside the project, values of the shape that is compared.
    """
    if not isinstance(record, dict):
        return "The record is not an object."
    if not isinstance(record.get("id"), str) or not ID.fullmatch(record["id"]):
        return "Its id is not `sc_` followed by ten of the digits 0-9 and a-f."
    for key in ("title", "entry"):
        if not isinstance(record.get(key), str):
            return "Its `%s` is not text." % key
    for key in ("call", "inputs", "reads"):
        if not isinstance(record.get(key), dict):
            return "Its `%s` is not an object." % key
    if plan.replayable({"call": record["call"]}, record["entry"]) is None:
        # the recorder makes the call as it stands: `add` keeps none that cannot be made again
        return "Its `call` is not one that can be made again for `%s`." % record["entry"]
    if record.get("cwd") is not None and not isinstance(record["cwd"], str):
        return "Its `cwd` is not text."
    for name, item in record["inputs"].items():
        if isinstance(item, dict) and "value" in item and "path" not in item:
            continue
        if (not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]
                or "\x00" in item["path"] or type(item.get("folder", False)) is not bool
                or type(item.get("missing", False)) is not bool):
            return "Its input `%s` is not a word or a path." % name
    for name, state in record["reads"].items():
        if not checks.inside(name):
            return "`reads` names a path that does not stay inside the project: `%s`." % name
        if state is not None and not checks.a_state(state):
            return "What `reads` keeps of `%s` is not a size, a time and a digest." % name
    steps = record.get("mustReach")
    if not isinstance(steps, list):
        return "Its `mustReach` is not a list."
    for step in steps:
        if not (isinstance(step, dict) and all(isinstance(step.get(k), str) for k in ("id", "label", "file"))
                and type(step.get("line")) is int and isinstance(step.get("code", ""), str)
                and isinstance(step.get("members", ""), str)):
            return "A step of its `mustReach` does not have an id, a label, a file and a line."
    if len({step["id"] for step in steps}) != len(steps):
        return "A step is kept more than once."
    folders = record.get("folders")
    if "folders" in record:
        if not isinstance(folders, dict):
            return "Its `folders` is not an object."
        for name, kept in folders.items():
            if not checks.inside(name):
                return "`folders` names a path that does not stay inside the project: `%s`." % name
            if not _a_folder(kept):
                return "What `folders` keeps of `%s` is not a count of names, a digest and a list of names." % name
    if record.get("lastRun") is not None:
        return _a_result(record["lastRun"], steps)
    return None


def _unknown_entry(record, entries):
    return (isinstance(record, dict) and isinstance(record.get("entry"), str)
            and record["entry"] not in entries)


def _sorted_out(data, entries):
    """(the records of a loaded file that are whole, what is wrong with each of the others)."""
    whole, damaged = [], []
    ids = set()
    duplicates = set()
    for index, record in enumerate(data["scenarios"]):
        problem = problem_of(record)
        if _unknown_entry(record, entries):
            problem = UNKNOWN_ENTRY.capitalize() + "."
        if problem is None:
            if record["id"] in ids:
                duplicates.add(record["id"])
            ids.add(record["id"])
            whole.append((index, record))
        else:
            sid = record.get("id") if isinstance(record, dict) else None
            damaged.append({"index": index, "id": sid if isinstance(sid, str) else None, "problem": problem})
    for index, record in whole:
        if record["id"] in duplicates:
            damaged.append({"index": index, "id": record["id"], "problem": "Two scenarios have the same id."})
    return [r for _, r in whole if r["id"] not in duplicates], sorted(damaged, key=lambda d: d["index"])


def damaged(store):
    """The records of scenarios.json that are not whole: where each stands in the file, its
    id if it has one that is text, and what is wrong with it. They are in no listing and
    cannot be shown, run or removed here; nothing that is written takes them out of the file."""
    return _sorted_out(load(store), store.entries())[1]


def _find(store, data, scenario_id):
    entries = store.entries()
    whole, damaged = _sorted_out(data, entries)
    for scenario in whole:
        if scenario["id"] == scenario_id:
            return scenario
    if any(d["id"] == scenario_id and _unknown_entry(data["scenarios"][d["index"]], entries) for d in damaged):
        raise FlowReviewError("scenario-invalid", UNKNOWN_ENTRY)
    raise FlowReviewError("scenario-missing", "no scenario `%s` in this store" % (scenario_id,))


def get(store, scenario_id):
    return _find(store, load(store), scenario_id)


def _person(by, human):
    if human is not True or not isinstance(by, str) or not by.startswith("human:") or not by[6:].strip():
        raise FlowReviewError("human-required", "only a person makes, changes or removes a scenario")


def _members(node, nodes):
    """The statements in order, including those under a branch. Regrouping the same
    statements inside a stage does not change what it contains."""
    pending = list(reversed(node.get("children") or []))
    parts = []
    while pending:
        member = nodes[pending.pop()]
        if member["kind"] != "group":
            parts.append((member["id"], member["digest"]["code"]))
        pending.extend(reversed(member.get("children") or []))
    return sha(ordered_json(parts))


def _changed(step, node, nodes):
    return (step.get("code") and step["code"] != (node.get("digest") or {}).get("code")
            or step.get("members") and step["members"] != _members(node, nodes))


def _step(node, nodes):
    src = node["source"][0]
    step = {"id": node["id"], "label": node["label"], "file": src["file"], "line": src["line"]}
    code = (node.get("digest") or {}).get("code")
    if isinstance(code, str) and code:
        step["code"] = code
    if node["kind"] == "group":
        step["members"] = _members(node, nodes)
    return step


def _steps(reach, snapshot, run):
    if isinstance(reach, str):
        reach = [part.strip() for part in reach.split(",") if part.strip()]
    if reach is None:
        return []
    if not isinstance(reach, list) or not all(isinstance(i, str) for i in reach):
        raise FlowReviewError("scenario-invalid", "give the ids of the steps the run must reach")
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    seen = runs.reached_nodes(run, snapshot)
    steps = []
    for nid in dict.fromkeys(reach):
        if nid not in nodes:
            raise FlowReviewError("scenario-invalid", "`%s` is not a step of this run's graph" % nid)
        if nid not in seen:
            raise FlowReviewError("scenario-invalid", "the run did not reach step `%s`" % nid)
        steps.append(_step(nodes[nid], nodes))
    return steps


def _names(value):
    return [name for name in value if isinstance(name, str)] if isinstance(value, list) else []


def _watched(run):
    """What a scenario keeps of the files of the run it is kept from.

    ``reads``: every file the run read and did not write that has a state on record, and
    with None every file it looked for and did not find (it would be read if it were there).
    ``folders``: every folder it listed whose names have a digest. What the record names
    and cannot be watched is counted (``unwatched``, ``unwatchedFolders``), and a run that
    has no record of its files at all says so (``listened``: False): it was not listened to,
    which is not the same as having opened nothing.
    """
    opened = run.get("files")
    if not isinstance(opened, dict):
        return {"reads": {}, "folders": {}, "listened": False}
    state = opened.get("state") if isinstance(opened.get("state"), dict) else {}
    written = set(_names(opened.get("written")))
    reads, left = {}, 0
    for name in _names(opened.get("read")):
        if name in written or name not in state:
            continue        # one without a state is counted by the recorder (`unwatched`)
        if checks.inside(name) and checks.a_state(state[name]):
            reads[name] = state[name]
        else:
            left += 1       # a record somebody wrote: a path that leads out, a state of another shape
    for name in _names(opened.get("absent")):
        if name in written:
            continue
        if checks.inside(name):
            reads.setdefault(name, None)
        else:
            left += 1
    unwatched = opened["unwatched"] if type(opened.get("unwatched")) is int else 0
    if "absent" not in opened and "unwatched" not in opened and type(opened.get("more")) is int:
        # a record made before the reads without a state were counted: it holds 200 names
        # and says how many it left out, not how many of those were reads
        unwatched += opened["more"]
    folders, bare = {}, 0
    for name, kept in (opened.get("listed") if isinstance(opened.get("listed"), dict) else {}).items():
        kept = dict(kept, wrote=kept.get("wrote") or []) if isinstance(kept, dict) else kept
        if checks.inside(name) and _a_folder(kept):
            folders[name] = {"names": kept["names"], "digest": kept["digest"], "wrote": list(kept["wrote"])}
        else:
            bare += 1       # too many names to keep, gone when the run ended, or not a path in the project
    if type(opened.get("moreListed")) is int:
        bare += opened["moreListed"]
    out = {"reads": reads, "folders": folders}
    if unwatched + left > 0:
        out["unwatched"] = unwatched + left
    if bare > 0:
        out["unwatchedFolders"] = bare
    return out


def add(store, run_id, title, by, human=False, reach=None):
    _person(by, human)
    if not isinstance(title, str) or not title.strip():
        raise FlowReviewError("scenario-invalid", "give the scenario a title")
    run = store.load_run(run_id)
    if run.get("runId") != run_id:
        raise FlowReviewError("run-missing", "the record under `%s` is of another run" % run_id)
    version = (run.get("link") or {}).get("graphVersion")
    snapshot = store.load_snapshot(version)
    key = (run.get("entry") or {}).get("key")
    if not snapshot or snapshot["entry"]["key"] != key:
        raise FlowReviewError("run-unlinked", "run `%s` is not tied to a graph of its entry in this store" % run_id)
    if run.get("status", "ok") != "ok":
        raise FlowReviewError("scenario-invalid", "run `%s` failed" % run_id)
    if run.get("madeFor"):
        raise FlowReviewError("scenario-invalid", "run `%s` is a check or a rule run again" % run_id)
    if plan.replayable(run, key) is None:
        raise FlowReviewError("scenario-invalid", "run `%s` has no call that can be made again" % run_id)

    now = now_iso()
    scenario = {
        "id": "sc_" + uuid4().hex[:10], "title": title.strip(), "entry": key,
        "call": run["call"], "cwd": run.get("cwd"), "inputs": run.get("inputs") or {},
        "mustReach": _steps(reach, snapshot, run),
        "basis": {"run": run_id, "graphVersion": version, "by": by, "at": now}, "createdAt": now,
    }
    scenario.update(_watched(run))
    # A record handed in from a file does not show that the code ran here (`plan.after_run`
    # holds the same): it can be kept, as a way to bring a call from elsewhere, and has no
    # last run until the recorder has made it.
    scenario["lastRun"] = None if run.get("origin") == "import" else evaluate(scenario, run, snapshot)
    problem = problem_of(scenario)
    if problem:
        # what such a record says of itself is not checked when it is handed in
        raise FlowReviewError("scenario-invalid", "run `%s` cannot be kept as a scenario. %s" % (run_id, problem))
    wanted = {step["id"] for step in scenario["mustReach"]}
    with store.reviews_locked():
        data = load(store)
        entries = store.entries()
        if key not in entries:
            raise FlowReviewError("scenario-invalid", "The scenario names an entry this store does not know.")
        for other in _sorted_out(data, entries)[0]:
            basis = other.get("basis")
            if isinstance(basis, dict) and basis.get("run") == run_id \
                    and {step["id"] for step in other["mustReach"]} == wanted:
                # "Keep" pressed twice: the second would be the same thing under another id
                raise FlowReviewError("scenario-invalid", "run `%s` is kept already, with these steps to reach, "
                                                          "as scenario `%s` (%s)" % (run_id, other["id"], other["title"]),
                                      scenario=other["id"])
        data["scenarios"].append(scenario)
        store.write_json(store.path(FILE), data)
    return scenario


def evaluate(scenario, run, snapshot):
    """What ``run`` shows for the steps ``scenario`` is kept to reach. ``snapshot`` is the
    graph of the run (``run["link"]["graphVersion"]``, as the store reads it).

    For each step one of three. Reached: the id is in the graph of the run, the statement
    there has the code that was kept (a step kept before its code was kept is known by its
    id alone), and the run observed it. Not reached: the same, and the run did not observe
    it. Not known: the id is not in that graph (``why``: "gone"), or the statement under it
    has other code (``why``: "changed") - whether that is the kept statement edited or
    another one that took its place, the record cannot tell; what stands there now is
    named, with whether the run reached it. An unchanged step can also be
    "unproven" when the trace cannot separate a test from entering the arm.
    """
    nodes = {n["id"]: n for n in (snapshot or {}).get("nodes") or ()}
    evidence = runs.EntryEvidence(run, snapshot)
    seen = evidence.seen
    reached, missed, unknown = [], [], []
    for step in scenario["mustReach"]:
        nid = step["id"]
        node = nodes.get(nid)
        if node is None:
            unknown.append({"id": nid, "why": "gone"})
        elif evidence.missing(nid) == "unproven":
            src = node["source"][0]
            unknown.append({"id": nid, "why": "unproven", "label": node["label"],
                            "file": src["file"], "line": src["line"]})
        elif _changed(step, node, nodes):
            src = node["source"][0]
            unknown.append({"id": nid, "why": "changed", "label": node["label"], "file": src["file"],
                            "line": src["line"], "reached": nid in seen})
        elif nid in seen:
            reached.append(nid)
        else:
            missed.append(nid)
    result = {"runId": run["runId"], "status": run.get("status", "ok"),
              "graphVersion": (run.get("link") or {}).get("graphVersion") or run.get("graphVersion"),
              "contentDigest": runs.content_of(run),
              # when the run was made, not when its result was noted: it is shown as the date of the run
              "at": run.get("startedAt") or now_iso(),
              "reached": reached, "notReached": missed, "notKnown": unknown}
    if run.get("waived"):
        result["waived"] = True
    if run.get("changedInputs"):
        # it was let through on files that were not as kept: it does not speak for the scenario as kept
        result["changedInputs"] = run["changedInputs"]
    checks.keep_code(result, run)
    if run.get("error"):
        result["error"] = str(run["error"]).splitlines()[0]
    return result


def said(scenario, result, snapshot):
    """What the recorder prints after a scenario run: one line a step, with the label, file
    and line the step has in the graph of the run where the id is in it."""
    nodes = {n["id"]: n for n in (snapshot or {}).get("nodes") or ()}
    unknown = {item["id"]: item for item in result["notKnown"]}
    lines = []
    for step in scenario["mustReach"]:
        kept = "%s (%s:%s)" % (step["label"], step["file"], step["line"])
        found = unknown.get(step["id"])
        if found is None:
            node = nodes.get(step["id"])
            where = "%s (%s:%s)" % (node["label"], node["source"][0]["file"], node["source"][0]["line"]) if node else kept
            lines.append("%-13s%s" % ("REACHED" if step["id"] in result["reached"] else "NOT REACHED", where))
        elif found["why"] == "unproven":
            lines.append("%-13s%s (%s:%s): %s" % (
                "NOT KNOWN", found["label"], found["file"], found["line"], runs.UNPROVEN))
        elif found["why"] == "changed":
            lines.append("%-13s%s: the statement there is now `%s` (%s:%s), which the run %s" % (
                "NOT KNOWN", kept, found["label"], found["file"], found["line"],
                "reached" if found["reached"] else "did not reach"))
        else:
            lines.append("%-13s%s: this step is not in the graph of this run" % ("NOT KNOWN", kept))
    return lines


def note_result(store, scenario_id, result, added=None, *, run=None, snapshot=None):
    with store.reviews_locked():
        data = load(store)
        if run is not None and not any(isinstance(s, dict) and s.get("id") == scenario_id
                                       for s in data["scenarios"]):
            raise FlowReviewError("scenario-removed", "the entry ran and its run %s is in the store; "
                                  "the scenario was removed meanwhile and nothing was noted" % run["runId"])
        scenario = _find(store, data, scenario_id)
        # A person can change the kept steps while the entry is running.
        scenario["lastRun"] = evaluate(scenario, run, snapshot) if run is not None else result
        # A numbered output is still our own on the next run. Keep the original
        # digest, even when other names changed and the person waived that change.
        for name, kept in scenario.get("folders", {}).items():
            if added and name in added:
                kept["wrote"] = sorted(set(kept["wrote"]).union(added[name]))
        store.write_json(store.path(FILE), data)
    return scenario


def requests(store, scenario_id, entry):
    return [r["id"] for r in store.load_reviews()
            if r.get("kind") == "request" and r["status"] == "open" and r["entry"] == entry
            and scenario_id in (plan.of(r) or {}).get("scenarios", [])]


def remove(store, scenario_id, by, human=False):
    _person(by, human)
    with store.reviews_locked():
        data = load(store)
        found = _find(store, data, scenario_id)
        # that record and no other: one that is damaged stays where it is
        data["scenarios"] = [record for record in data["scenarios"] if record is not found]
        store.write_json(store.path(FILE), data)
        return {"removed": scenario_id, "requests": requests(store, scenario_id, found["entry"])}


def matches_result(scenario, run, last):
    # A scenario can be kept from another scenario's run. Later replays
    # belong to this scenario, even when several recipes use the same call.
    basis = scenario.get("basis")
    original = isinstance(basis, dict) and basis.get("run") == last["runId"]
    version = (run.get("link") or {}).get("graphVersion")
    return (isinstance(version, str) and version and version == last.get("graphVersion")
            and (original or run.get("scenario") in (None, scenario["id"]))
            and run.get("runId") == last["runId"] and run.get("origin") != "import"
            and (run.get("entry") or {}).get("key") == scenario["entry"]
            and not run.get("madeFor") and run.get("status") == last["status"]
            and ordered_json(plan.replayable(run)) == ordered_json(plan.replayable(scenario, scenario["entry"]))
            and (run.get("cwd") or ".") == (scenario.get("cwd") or ".")
            and runs.content_of(run) == last.get("contentDigest"))


def _read_again(store, scenario, dropped, graph=None):
    """Replace only the answers. The date and circumstances of the run stay as recorded."""
    last = scenario.get("lastRun")
    if not last:
        return
    try:
        run = store.load_run(last["runId"])
    except FlowReviewError as exc:
        if exc.code != "run-missing":
            raise
        run = None
    if not isinstance(run, dict):
        run = {}
    if "notKnown" not in last and run.get("origin") == "import":
        # Earlier stores initialized even an imported recipe with a local result.
        scenario["lastRun"] = None
        return
    version = (run.get("link") or {}).get("graphVersion")
    # A file imported after the original was removed cannot stand in for that run.
    if matches_result(scenario, run, last):
        graph = graph or store.load_snapshot(version)
        if graph and graph["entry"]["key"] == scenario["entry"]:
            result = evaluate(scenario, run, graph)
            for key in ("reached", "notReached", "notKnown"):
                last[key] = result[key]
            return
    if dropped is not None:
        for key in ("reached", "notReached"):
            last[key] = [nid for nid in last[key] if nid != dropped]
        if "notKnown" in last:
            last["notKnown"] = [u for u in last["notKnown"] if u["id"] != dropped]


def _edit_step(store, scenario_id, node_id, by, human, *, drop, expected=None):
    _person(by, human)
    with store.reviews_locked():
        data = load(store)
        scenario = _find(store, data, scenario_id)
        steps = scenario["mustReach"]
        index = next((i for i, step in enumerate(steps) if step["id"] == node_id), None)
        if index is None:
            raise FlowReviewError("scenario-invalid", "`%s` is not a step of this scenario" % node_id)
        if drop:
            steps.pop(index)
        else:
            entry = store.entry(scenario["entry"])
            graph = store.load_snapshot(entry.get("current"))
            nodes = {n["id"]: n for n in (graph or {}).get("nodes", [])}
            if node_id not in nodes:
                raise FlowReviewError("scenario-invalid", "`%s` is not in the current graph" % node_id)
            current = _step(nodes[node_id], nodes)
            if expected is not None and expected != sha(ordered_json(current)):
                raise FlowReviewError("scenario-invalid", "the statement changed again. Review it before accepting.")
            steps[index] = current
        _read_again(store, scenario, node_id if drop else None)
        store.write_json(store.path(FILE), data)
    return scenario


def accept_step(store, scenario_id, node_id, by, human=False, expected=None):
    return _edit_step(store, scenario_id, node_id, by, human, drop=False, expected=expected)


def drop_step(store, scenario_id, node_id, by, human=False):
    return _edit_step(store, scenario_id, node_id, by, human, drop=True)


def _describe(size, digest, time=None):
    if size is None:
        return "unknown"
    if digest:
        digest = str(digest)
        return "%s bytes, %s" % (size, digest[:16] + ("…" if len(digest) > 16 else ""))
    return "%s bytes, modified at %s ns" % (size, time) if time is not None else "%s bytes" % size


def _count(n, what):
    return "%d %s%s" % (n, what, "" if n == 1 else "s")


def _same_path(path):
    return os.path.normcase(os.path.abspath(path))


def readiness(store, scenario, thorough=True):
    """Look at the files only. Named paths start in the working folder, observed reads at the root.

    ``thorough`` is how the recorder asks, before it runs anything: every named input is
    read and its digest compared. The canvas asks each time it shows the flow, and does not
    read a large input again for that: one of another size has changed, and one of the same
    size is left to the recorder. So the canvas can say "ready" of a large file that the
    recorder then refuses:
    the inputs taken by their size are named under ``bySize`` (there only when there are
    any), so that whoever shows the answer can say what its "ready" rests on.

    Beside the inputs the call names: a file the run read is missing or is not what it was;
    a file it looked for and did not find is there now (``file-appeared``); a folder it
    listed is gone or has other names (``folder-missing``, ``folder-changed``), leaving out
    the names the run made itself, ``__pycache__`` and the review store.
    """
    from .recorder import file_summary, folder_state, store_dirs

    problems = []
    by_size = []

    def problem(kind, name, was, now="missing"):
        problems.append({"kind": kind, "name": name, "was": was, "now": now})

    entry = scenario["entry"].split("::")[0]
    if not os.path.isfile(os.path.join(store.root, entry)):
        problem("entry-missing", entry, "file")
    cwd = os.path.join(store.root, scenario.get("cwd") or ".")
    if not os.path.isdir(cwd):
        problem("cwd-missing", scenario.get("cwd") or ".", "folder")
    as_kept = set()     # checked by digest, or explicitly deferred until the thorough look
    for name, item in scenario["inputs"].items():
        path = item.get("path") if isinstance(item, dict) else None
        if not path:
            # a word given as an input (`--input mode=fast`), not a file: there is nothing to look for
            continue
        full = os.path.join(cwd, path)
        if item.get("folder"):
            # a folder: it is there or it is not. What is in it is watched where the run listed it.
            if not os.path.isdir(full):
                problem("input-missing", name, "folder")
            continue
        if item.get("missing") and item.get("bytes") is None and not item.get("digest"):
            # it could not be read as a file when the run was made (a folder, in a record from
            # before a folder was noted as one): there is nothing to compare it with
            if not os.path.exists(full):
                problem("input-missing", name, "unknown")
            continue
        was = _describe(item.get("bytes"), item.get("digest"))
        try:
            size = os.path.getsize(full) if os.path.isfile(full) else None
        except OSError:
            size = None
        if size is None:
            problem("input-missing", name, was)
        elif item.get("bytes") is not None and size != item["bytes"]:
            problem("input-changed", name, was, "%s bytes" % size)   # said by its size, without reading it
        elif thorough or size <= files.HASH_BYTES:
            current = file_summary(full)
            if not current.get("digest"):
                problem("input-missing", name, was)
            elif current["digest"] != item.get("digest"):
                problem("input-changed", name, was, _describe(current["bytes"], current["digest"]))
            else:
                as_kept.add(_same_path(full))
        else:
            by_size.append(name)
            as_kept.add(_same_path(full))

    for name, kept in scenario["reads"].items():
        full = os.path.join(store.root, name)
        try:
            info = os.stat(full)
        except OSError:
            info = None
        there = info is not None and stat.S_ISREG(info.st_mode)
        if kept is None:
            # the run looked for it and it was not there: now it would be read
            if there:
                problem("file-appeared", name, "not there", "%s bytes" % info.st_size)
            continue
        size, time, digest = kept
        if not there:
            problem("file-missing", name, _describe(size, digest, time))
            continue
        if _same_path(full) in as_kept:
            # A large named input has no digest under `reads`. Its time alone
            # cannot overturn the digest check or the decision to defer it.
            continue
        # A read with no digest can only be compared by size and time. A touch alone
        # says nothing when we have both digests.
        current = files._digest(full) if digest and info.st_size <= files.HASH_BYTES else None
        if digest and current:
            if digest != current:
                problem("file-changed", name, _describe(size, digest), _describe(info.st_size, current))
        elif (size, time) != (info.st_size, info.st_mtime_ns):
            problem("file-changed", name, _describe(size, None, time),
                    _describe(info.st_size, None, info.st_mtime_ns))

    stores = store_dirs(store.root, store.dir)
    for name, kept in (scenario.get("folders") or {}).items():
        was = _count(kept["names"], "name")
        # its names as they are, counted as they were counted when the run listed it
        now = folder_state(os.path.join(store.root, name), wrote=kept.get("wrote") or (), stores=stores)
        if now is None:
            problem("folder-missing", name, was)
        elif now["digest"] != kept["digest"]:
            problem("folder-changed", name, was, _count(now["names"], "name")
                    + (", not the same ones" if now["names"] == kept["names"] else ""))
    out = {"ready": not problems, "problems": problems}
    if by_size:
        out["bySize"] = by_size
    return out


def _items(store, saved, thorough=False):
    entries = store.entries()
    graphs, snapshots = {}, {}
    ambiguous = {}
    read = {}       # the code files looked at for this listing, each read once
    out = []
    for scenario in saved:
        scenario = dict(scenario)
        scenario.pop("historical", None)
        entry = entries.get(scenario["entry"]) or {}
        version = entry.get("current")
        if version not in graphs:
            snapshot = store.load_snapshot(version) or {}
            snapshots[version] = snapshot
            graphs[version] = {n["id"]: n for n in snapshot.get("nodes", [])}
            ambiguous[version] = {nid for _, ids in runs.ambiguous_lines(graphs[version]) for nid in ids}
        steps = []
        last = scenario.get("lastRun")
        # A replacement may be visible only in the last run after a revert.
        offered = {u["id"] for u in (last or {}).get("notKnown", []) if u["why"] == "changed"}
        for step in scenario["mustReach"]:
            # against the graph as it is, which may be another than the graph of the last run
            node = graphs[version].get(step["id"])
            if node is None:
                step = dict(step, lost=True)
            elif _changed(step, node, graphs[version]):
                src = node["source"][0]
                step = dict(step, changed=True, now={"label": node["label"], "file": src["file"], "line": src["line"]})
            if node and (step.get("changed") or step["id"] in offered):
                step = dict(step, replacement=sha(ordered_json(_step(node, graphs[version]))))
            steps.append(step)
        if last:
            # A merge can pair a saved answer with a different run. A
            # missing run leaves the historical summary alone. Contrary
            # evidence on disk must not give a scenario a local success.
            try:
                recorded = store.load_run(last["runId"])
            except FlowReviewError as exc:
                if exc.code != "run-missing":
                    raise
                if os.path.lexists(store.run_path(last["runId"])):
                    last = None
                    scenario["lastRun"] = None
                else:
                    scenario["historical"] = True
            else:
                if last["status"] == "ok":
                    if not isinstance(recorded, dict) or not matches_result(scenario, recorded, last):
                        scenario = dict(scenario, lastRun=None)
                        last = None
                    else:
                        flags = {k: recorded[k] for k in ("sourceMoved", "waived", "changedInputs")
                                 if recorded.get(k) and not last.get(k)}
                        if checks.code_moved(runs.code_of(recorded), store.root, read):
                            flags["code"] = runs.code_of(recorded)
                        if flags:
                            last = dict(last, **flags)
                            scenario = dict(scenario, lastRun=last)
                        if (version == last.get("graphVersion") and (last["reached"] or last["notReached"])
                                and not any(s.get("lost") or s.get("changed") for s in steps)):
                            # An intact summary can accompany a partial run after a merge.
                            # Do not upgrade old unknowns or reinterpret a changed stage.
                            fresh = evaluate(scenario, recorded, snapshots[version])
                            known = set(last["reached"] + last["notReached"])
                            if any(not set(last[k]).issubset(fresh[k]) for k in ("reached", "notReached")):
                                last = dict(last, reached=[n for n in fresh["reached"] if n in known],
                                            notReached=[n for n in fresh["notReached"] if n in known],
                                            notKnown=list(last.get("notKnown", [])) +
                                            [u for u in fresh["notKnown"] if u["id"] in known])
                                scenario = dict(scenario, lastRun=last)
        if last and "notKnown" not in last:
            scenario = dict(scenario, lastRun=dict(last))
            _read_again(store, scenario, None, snapshots[version] if last.get("graphVersion") == version else None)
            last = scenario.get("lastRun")
        # Old recorders counted header hits as reached. Downgrade only those
        # positive answers on this graph, without rewriting the saved record.
        if last and last.get("graphVersion") == version:
            unsure = ambiguous[version].intersection(last["reached"])
            if unsure:
                unknown = list(last.get("notKnown", []))
                for nid in last["reached"]:
                    if nid in unsure:
                        node = graphs[version][nid]
                        src = node["source"][0]
                        unknown.append(dict(id=nid, why="unproven", label=node["label"],
                                            file=src["file"], line=src["line"]))
                last = dict(last, reached=[n for n in last["reached"] if n not in unsure], notKnown=unknown)
                scenario = dict(scenario, lastRun=last)
        # the first that applies: no run, a run of another program, a run that failed, a run on
        # other files (whatever it reached), a step missed, a step that cannot be judged
        state = checks.freshness(entry, last, store.root, read)
        if state == "ok":
            # Stages can change without a new graph version. A previous positive
            # answer for a group no longer on the graph is historical.
            if any((s.get("lost") or s.get("changed"))
                   and s["id"] in last["reached"] for s in steps):
                state = "stale"
            elif last.get("changedInputs"):
                state = "other-files"
            elif last.get("waived"):
                state = "waived"
            elif last["notReached"]:
                state = "not-reached"
            elif last.get("notKnown"):
                state = "not-known"
        out.append(dict(scenario, state=state, mustReach=steps, readiness=readiness(store, scenario, thorough)))
    return out


def listing(store, entry_key=None):
    saved = _sorted_out(load(store), store.entries())[0]
    return _items(store, [s for s in saved if not entry_key or s["entry"] == entry_key])


def show(store, scenario_id, thorough=False):
    # Looking at one scenario need not read the input files of all the others.
    item, = _items(store, [get(store, scenario_id)], thorough)
    return {"scenario": item, "text": text(item), "requests": requests(store, scenario_id, item["entry"])}


def text(item, *, task=False):
    """A scenario in sentences: what `scenario show` prints and what stands in the task an
    assistant is given. It says what the row on the canvas says, what its "ready" rests on
    included."""
    last = item.get("lastRun")
    lines = ["`%s` %s" % (item["id"], item["title"]),
             "Call `%s` with `%s`." % (item["entry"], ordered_json(item["call"])),
             "Start in `%s`." % (item.get("cwd") or ".")]
    for name, value in item["inputs"].items():
        value = value if isinstance(value, dict) else {}
        if value.get("path") and value.get("folder"):
            lines.append("Input `%s` is the folder `%s`." % (name, value["path"]))
        elif value.get("path"):
            lines.append("Input `%s` is `%s`." % (name, value["path"]))
        elif "value" in value:
            lines.append("Input `%s` is the word `%s`." % (name, value["value"]))
        else:
            lines.append("Input `%s` is `unknown`." % name)
    unknown = {}
    if last:
        outcome = "failed" if last["status"] == "failed" else "ended well"
        lines.append("Last run `%s` %s." % (last["runId"], outcome))
        if item.get("historical"):
            lines.append("This result is historical because the run can no longer be opened.")
        if last.get("changedInputs"):
            waiver = "" if task else " (`--changed-inputs`)"
            lines.append("That run was made on files that were not as kept%s: "
                         "it does not speak for the scenario as kept." % waiver)
        if last.get("waived"):
            lines.append("This run allowed changed inputs, though no difference was found. Run it again as kept.")
        if item["state"] == "stale":
            lines.append("This result is stale. The source changed or could no longer be analyzed.")
        more = last.get("moreCode")
        if type(more) is int and more > 0:
            lines.append("The last run loaded %s beyond the limit for watching code." % _count(more, "code file"))
        if last.get("error"):
            lines.append(last["error"])
        unknown = {found["id"]: found for found in last.get("notKnown") or ()}
    else:
        lines.append("No run is on record.")
    if not item["mustReach"]:
        lines.append("No particular step is required.")
    for step in item["mustReach"]:
        found = unknown.get(step["id"])
        if not last:
            outcome = "No run yet."
        elif found is not None and found.get("why") == "changed":
            outcome = "Not known: the statement there is now `%s` (%s:%s), which the run %s." % (
                found.get("label"), found.get("file"), found.get("line"),
                "reached" if found.get("reached") else "did not reach")
        elif found is not None and found["why"] == "unproven":
            outcome = ("Not known: %s. Put a statement on its own line in the arm, or keep the scenario "
                       "for a step inside or after it." % runs.UNPROVEN)
        elif found is not None:
            outcome = "Not known: this step is not in the graph of that run."
        else:
            outcome = "The last run reached it." if step["id"] in last["reached"] else "It was not reached."
        # and against the graph as it is
        if step.get("lost"):
            outcome += " This step is no longer in the graph."
        elif step.get("changed"):
            outcome += " The statement there is no longer the one that was kept."
        lines.append("Must reach `%s` (%s:%s). %s" % (step["label"], step["file"], step["line"], outcome))
    ready = item["readiness"]
    lines.append("Ready to run." if ready["ready"] else "Not ready to run.")
    for p in ready["problems"]:
        lines.append("- {kind} `{name}` was {was}, now {now}.".format(**p))
    # what that answer rests on, where it did not look
    for name in ready.get("bySize") or ():
        lines.append("- input `%s` is of the size it was and was not read again: the recorder reads it before "
                     "it runs, and refuses if it is not what it was." % name)
    for key, one, many in (("unwatched", "file path is", "file paths are"),
                           ("unwatchedFolders", "folder the run listed is", "folders the run listed are")):
        n = item.get(key)
        if type(n) is int and n > 0:
            lines.append("- %d %s not watched." % (n, one if n == 1 else many))
    if item.get("listened") is False:
        lines.append("- the run it was kept from was not listened to: no file is watched.")
    return "\n".join(lines)
