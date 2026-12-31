"""Checks: a behaviour a person accepted, kept as something that can be run again.

When a person has looked at what a run recorded for a step and accepted it,
that judgement is worth keeping in a form that outlasts the next change. A
check holds what the entry was called with and what the step produced then.
Running it calls the entry the same way under the recorder and compares what
the step produces now.

- Only a person makes a check: it stands for something they accepted.
- A check is made from a run that is on record, so what is expected is what
  was observed, not what somebody typed.
- It holds for the recorded call only. Incomplete evidence can establish a
  difference, but cannot establish a match.
- Running a check executes the project's code. The query command never does
  that: checks are run by the recorder (``flowreview_record.py --check``),
  which says so.

Kept in ``<store>/checks.json``.
"""

from __future__ import annotations

import os

from . import files
from .model import FlowReviewError, canonical_json, now_iso, sha
from .runs import EntryEvidence, code_of, compare_observations, content_of, reached_nodes

CHECKS_SCHEMA = "flowreview.checks/1"
FILE = "checks.json"


def load(store):
    data = store.read_json(store.path(FILE)) or {}
    if not isinstance(data.get("checks"), list):
        data = {"schema": CHECKS_SCHEMA, "checks": []}
    return data


def _save(store, data):
    data["schema"] = CHECKS_SCHEMA
    store.ensure()
    store.write_json(store.path(FILE), data)


def inside(name):
    """Whether ``name`` is a path that is relative and stays in the project: no drive, no
    leading ``/`` or ``\\``, no ``..`` part. Names in a record are joined to the project
    root; one that a hand wrote must not lead out of it."""
    if not isinstance(name, str) or not name or "\x00" in name:
        return False
    if name[0] in "/\\" or (len(name) > 1 and name[1] == ":" and name[0].isalpha()):
        return False
    return ".." not in name.replace("\\", "/").split("/")


def a_state(value):
    """Whether ``value`` is what is kept of a file: ``[size, time in ns, digest or None]``."""
    return (isinstance(value, list) and len(value) == 3
            and all(type(v) is int for v in value[:2])
            and (value[2] is None or isinstance(value[2], str)))


def code_seen(*run_records):
    """The project's own code outside the graph that these runs loaded, each file as it was
    loaded (``runs.code_of``): what a last result keeps so that it can be told when one of
    them changed. Only names inside the project with a state that can be compared. Of a
    file that two runs loaded the first one's state is kept (``code_differs`` says whether
    they agree)."""
    out = {}
    for rec in run_records:
        for name, state in code_of(rec).items():
            if inside(name) and a_state(state):
                out.setdefault(name, state)
    return out


def keep_code(result, *records):
    """Keep the evidence of freshness and the limits on it, for both calls of a rule."""
    code = code_seen(*records)
    if code:
        result["code"] = code
    more = [(r.get("files") or {}).get("moreCode") for r in records]
    omitted = sum(n for n in more if type(n) is int and n > 0)
    if omitted:
        result["moreCode"] = omitted
    if any(r.get("sourceMoved") for r in records):
        result["sourceMoved"] = True


def _same_file(a, b):
    """Two states of one file: by digest where both have one, else by size and time."""
    if a[2] and b[2]:
        return a[2] == b[2]
    return a[:2] == b[:2]


def code_differs(run_a, run_b):
    """The code outside the graph that both runs loaded and that was not the same file in
    the two: sorted names."""
    a, b = code_seen(run_a), code_seen(run_b)
    return sorted(name for name in set(a) & set(b) if not _same_file(a[name], b[name]))


def code_moved(code, root, memo=None):
    """Whether a file of ``code`` ({path in the project: [size, time, digest]}) is not, on
    disk, what it was when the run loaded it. A file that has a digest is read again, so
    that touching it is not a change; one without is held to its size and time."""
    if not isinstance(code, dict):
        return True       # it names code and does not say which: nothing shows it is as it was
    memo = {} if memo is None else memo
    for name, kept in code.items():
        if not inside(name) or not a_state(kept):
            return True
        full = os.path.join(root, name.replace("/", os.sep))
        try:
            info = os.stat(full)
        except OSError:
            return True
        if kept[2]:
            if info.st_size != kept[0]:
                return True
            key = (os.path.normcase(full), info.st_size, info.st_mtime_ns)
            if key not in memo:
                memo[key] = files._digest(full)
            if memo[key] != kept[2]:
                return True
        elif (kept[0], kept[1]) != (info.st_size, info.st_mtime_ns):
            return True
    return False


def freshness(entry, last, root=None, memo=None):
    """Does the last run of a check, a rule or a scenario still speak for the program as it is?

    Not when the source no longer analyzes: nobody knows what it is now. Not when the graph
    is another one. And not when a file of the flow reads differently than when it ran,
    though the graph is the same: the graph does not see everything a file does (a name
    bound at module level, a default), so a pass on other text is a pass of something else.
    That makes a pass stale after an edit that changed nothing, too. It costs one more run.

    Nor when code the run loaded that the graph does not hold has changed: a method
    inherited from a class in another file, a module loaded by name. The graph and its
    content digest do not cover such a file, so the last result keeps what the run loaded
    (``code``), and with ``root``, the project folder, each of those files is looked at:
    one that is gone or is not what it was makes the result stale. ``memo`` is a dict the
    caller keeps while it lists several results, so that a file is read once for all of them.
    """
    if not last:
        return "not-run"
    entry = entry or {}
    history = entry.get("history") or []
    content = (history[-1].get("codeVersion") or {}).get("contentDigest") if history else None
    if last.get("sourceMoved") or entry.get("lastError") or last.get("graphVersion") != entry.get("current"):
        return "stale"
    # a result that does not say on which text it was got does not speak for this text
    if content and last.get("contentDigest") != content:
        return "stale"
    if root and last.get("code") and code_moved(last["code"], root, memo):
        return "stale"
    return last["status"]


def get(store, check_id):
    for item in load(store)["checks"]:
        if item["id"] == check_id:
            return item
    raise FlowReviewError("check-missing", "no check `%s`" % check_id)


def call_of(run):
    """What a recorded run was started with: {"args", "kwargs"} for a function, {"argv"} for a script."""
    call = run.get("call")
    if isinstance(call, dict):
        return call
    # records made before the call was kept: the parameters are the keyword arguments, or the argv
    params = dict(run.get("params") or {})
    if (run.get("entry") or {}).get("qualname"):
        params.pop("argv", None)
        return {"args": [], "kwargs": params}
    return {"argv": list(params.get("argv") or [])}


def _observation(run, node_id, snapshot):
    # what the run reached: an arm whose test ran and whose body did not was not reached,
    # and what its header wrote then is not behaviour of the arm to accept
    return reached_nodes(run, snapshot).get(node_id)


def _brief(outputs):
    out = {}
    for name, s in (outputs or {}).items():
        out[name] = {"digest": s.get("digest"), "repr": s.get("repr"), "type": s.get("type")}
        if s.get("execution") is not None:
            out[name]["execution"] = s["execution"]   # which execution a later value is of
    return out


def add(store, entry_key, node_id, run_id, statement, by, human=False, request=None, title=None):
    """Keep what ``run_id`` observed for ``node_id`` as the accepted behaviour of that step."""
    if not (human is True and isinstance(by, str) and by.startswith("human:") and by[6:].strip()):
        raise FlowReviewError("human-required",
                              "a check stands for something a person accepted: only a person makes one")
    entry_key = store.resolve_entry(entry_key)
    run = store.load_run(run_id)
    version = (run.get("link") or {}).get("graphVersion")
    snapshot = store.load_snapshot(version) if version else None
    if snapshot is None:
        raise FlowReviewError("run-unlinked", "run `%s` is not tied to a graph in this store" % run_id)
    node = next((n for n in snapshot["nodes"] if n["id"] == node_id), None)
    if node is None:
        raise FlowReviewError("target-missing", "node %s is not in the graph of run `%s`" % (node_id, run_id))
    obs = _observation(run, node_id, snapshot)
    if obs is None:
        raise FlowReviewError("not-observed", "run `%s` did not observe this step, so there is nothing "
                                              "to keep as its accepted behaviour" % run_id)
    if run.get("status", "ok") != "ok" or obs.get("status") == "failed":
        raise FlowReviewError("run-failed", "run `%s` failed: a failure is not kept as accepted behaviour" % run_id)
    from .plan import replayable
    if (snapshot["entry"]["key"] != entry_key or (run.get("entry") or {}).get("key") != entry_key
            or run.get("runId") != run_id):
        raise FlowReviewError("check-invalid", "the run must belong to the selected entry")
    if replayable(run, entry_key) is None:
        # what stands under `params` is a note on a run, not what the entry was called with
        raise FlowReviewError("check-invalid", "run `%s` does not say what the entry was called with, so "
                                               "the call cannot be made again: record it with "
                                               "flowreview_record.py" % run_id)
    src = node["source"][0]
    now = now_iso()
    text = " ".join((statement or "").split())
    check = {
        "id": "ck_" + sha(canonical_json([entry_key, node_id, run_id, text, now]), 10),
        "title": title or text[:80] or node["label"],
        "statement": text, "entry": entry_key,
        "node": {"id": node_id, "label": node["label"], "file": src["file"], "line": src["line"]},
        "call": call_of(run),
        "expect": {"outputs": _brief(obs.get("outputs")), "count": obs.get("count"),
                   "result": ({"digest": run["result"].get("digest"), "repr": run["result"].get("repr")}
                              if isinstance(run.get("result"), dict) else None)},
        "basis": {"run": run_id, "graphVersion": version, "confirmedBy": by, "confirmedAt": now},
        "createdAt": now, "lastRun": None,
    }
    if run.get("cwd"):
        # the folder it was started in, when that was not the project's: a file the call names
        # is another file from another folder, so the call is made again from there
        check["cwd"] = run["cwd"]
    if "outputEvidence" in obs:
        check["expect"]["outputEvidence"] = obs["outputEvidence"]
    if type(obs.get("tested")) is int:
        # an arm: how often its header ran, which is what its output evidence counts
        check["expect"]["tested"] = obs["tested"]
    if obs.get("lastOutputs"):
        check["expect"]["lastOutputs"] = _brief(obs["lastOutputs"])
    if request:
        check["basis"]["request"] = request
    with store.reviews_locked():
        data = load(store)
        data["checks"].append(check)
        _save(store, data)
    return check


def remove(store, check_id, by, human=False):
    if not (human is True and isinstance(by, str) and by.startswith("human:") and by[6:].strip()):
        raise FlowReviewError("human-required", "only a person removes a check")
    with store.reviews_locked():
        data = load(store)
        kept = [c for c in data["checks"] if c["id"] != check_id]
        if len(kept) == len(data["checks"]):
            raise FlowReviewError("check-missing", "no check `%s`" % check_id)
        data["checks"] = kept
        _save(store, data)
    return {"removed": check_id}


def evaluate(check, run, snapshot=None):
    """Compare what ``run`` shows for the step of ``check`` with what was accepted."""
    out = {"runId": run.get("runId"), "graphVersion": (run.get("link") or {}).get("graphVersion")
           or run.get("graphVersion"), "contentDigest": content_of(run), "at": now_iso(), "diffs": []}
    keep_code(out, run)
    if run.get("status", "ok") != "ok":
        out["status"] = "error"
        out["error"] = (run.get("error") or "the run failed").split("\n")[0]
        return out
    # A matching label alone cannot establish that the accepted step ran.
    evidence = EntryEvidence(run, snapshot)
    obs = evidence.seen.get(check["node"]["id"])
    if obs is None:
        out["status"] = evidence.missing(check["node"]["id"], check["node"].get("file"))
        if snapshot and out["status"] == "not-reached":
            out["reachVerified"] = True
        if out["status"] == "unproven":
            out["reason"] = "the run does not show whether the step was entered"
        return out
    expected = check["expect"]
    # An imported run defaults to one execution. A check must have kept its count.
    comparison = compare_observations(dict(expected, count=expected.get("count")), obs)
    out["status"] = {"same": "pass", "different": "fail",
                     "not-comparable": "not-comparable"}[comparison["state"]]
    if out["status"] in ("pass", "fail") and snapshot:
        out["reachVerified"] = True
    out["reason"] = comparison["reason"]
    for diff in comparison["diffs"]:
        if diff["state"] != "different":
            continue
        if diff.get("kind") == "later":
            # as accepted the first time; what is shown, if anything, is the last value kept
            last = diff.get("last") or [{}, {}]
            out["diffs"].append({"name": diff["name"], "later": True,
                                 "expected": last[0].get("repr"), "got": last[1].get("repr")})
        else:
            out["diffs"].append({"name": diff["name"], "expected": diff["a"].get("repr"),
                                 "got": diff["b"].get("repr")})
    return out


def note_result(store, check_id, result):
    with store.reviews_locked():
        data = load(store)
        for item in data["checks"]:
            if item["id"] == check_id:
                item["lastRun"] = result
                _save(store, data)
                return item
    raise FlowReviewError("check-missing", "no check `%s`" % check_id)


def listed_result(store, entry, item, read, legacy, *, pair=False):
    """Recheck available evidence. A missing side cannot excuse a contradiction
    on the other side. Never write a computed flag back into the saved result."""
    from . import plan, rules
    item = dict(item)
    item.pop("historical", None)
    last = item.get("lastRun")
    state = freshness(entry, last, store.root, read)
    ids = (last.get("runs") if pair else [last.get("runId")]) if last else []
    if last and (not isinstance(ids, list) or len(ids) != (2 if pair else 1)
                 or not all(isinstance(r, str) and r.replace("_", "").replace("-", "").isalnum() for r in ids)
                 or len(set(ids)) != len(ids)):
        ids = [None]
    missing = {rid for rid in ids if rid and not os.path.lexists(store.run_path(rid))}
    if missing:
        item["historical"] = True
    if state in ("pass", "fail", "not-reached"):
        version = entry.get("current")
        answers, records = [], []
        changed = False
        for index, rid in enumerate(ids):
            side = "ab"[index]
            if rid in missing:
                continue
            if version not in legacy:
                legacy[version] = store.load_snapshot(version), {}
            graph, reached = legacy[version]
            if rid not in reached:
                try:
                    run = store.load_run(rid)
                except FlowReviewError as exc:
                    if exc.code != "run-missing":
                        raise
                    run = None
                reached[rid] = run
            run = reached[rid]
            call = (item.get("calls") or {}).get(side) if pair else item.get("call")
            cwd = (item.get("cwds") or {}).get(side) if pair else item.get("cwd")
            if (not graph or not isinstance(run, dict) or run.get("runId") != rid
                    or run.get("status", "ok") != "ok" or (run.get("entry") or {}).get("key") != item["entry"]
                    or (run.get("link") or {}).get("graphVersion") != version
                    or content_of(run) != last.get("contentDigest")
                    or (cwd or ".") != (run.get("cwd") or ".")
                    or plan.call_differences(run, dict(run, call=call))):
                answers.append("unproven")
                continue
            if run.get("sourceMoved") or code_moved(code_of(run), store.root, read):
                state = "stale"
                break
            records.append(run)
            evidence = EntryEvidence(run, graph)
            nid = item["node"]["id"]
            answers.append(evidence.missing(nid))
            if pair and "observations" in last:
                saved = last["observations"]
                if (not isinstance(saved, list) or len(saved) != 2
                        or saved[index] != sha(canonical_json(evidence.seen.get(nid)))):
                    changed = True
        if state in ("pass", "fail") and any(answers):
            state = "not-comparable"
            last = dict(last, reason="the earlier record does not establish entry into this step for this call")
        elif state in ("pass", "fail") and changed:
            state = "not-comparable"
            last = dict(last, reason="the run evidence does not support the saved comparison")
        elif state in ("pass", "fail") and not missing:
            current = rules.evaluate(item, *records, graph) if pair else evaluate(item, records[0], graph)
            if current["status"] != state:
                state = "not-comparable"
                last = dict(last, reason="the run evidence does not support the saved comparison")
        elif state == "not-reached" and not missing and "not-reached" not in answers:
            state = "unproven"
            last = dict(last, reason="the earlier record does not show whether the step was entered")
    return dict(item, lastRun=last, state=state, currentGraph=entry.get("current"))


def for_entry(store, entry_key=None):
    """Checks of an entry (or all), each with whether its last run is of the entry's current graph."""
    entries = store.entries() if store.exists() else {}
    out = []
    read = {}       # the code files looked at for this listing, each read once
    legacy = {}
    for item in load(store)["checks"]:
        if entry_key and item["entry"] != entry_key:
            continue
        entry = entries.get(item["entry"]) or {}
        out.append(listed_result(store, entry, item, read, legacy))
    return out
