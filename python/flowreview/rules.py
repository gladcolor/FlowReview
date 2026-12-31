"""A rule states how one step should compare between two different calls.

The basis can already disprove the rule. Keep the calls and the original
evidence links when a later replay updates lastRun. Only the recorder runs code.
"""

from __future__ import annotations

from uuid import uuid4

from . import checks, runs
from .model import FlowReviewError, canonical_json, now_iso, ordered_json, sha

RULES_SCHEMA = "flowreview.rules/1"
FILE = "rules.json"


def load(store):
    data = store.read_json(store.path(FILE), {"schema": RULES_SCHEMA, "rules": []})
    if not isinstance(data, dict) or data.get("schema") != RULES_SCHEMA or not isinstance(data.get("rules"), list):
        raise FlowReviewError("store-corrupt", "invalid or unsupported rules.json")
    return data


def _find(data, rule_id):
    for rule in data["rules"]:
        if rule["id"] == rule_id:
            return rule
    raise FlowReviewError("rule-missing", "no rule `%s`" % rule_id)


def get(store, rule_id):
    return _find(load(store), rule_id)


def _person(by, human):
    if human is not True or not isinstance(by, str) or not by.startswith("human:") or not by[6:].strip():
        raise FlowReviewError("human-required", "only a person makes or removes a rule")


def _call(run, entry):
    # What stands under `params` is a note on a run. Only a call that was written down as
    # one can be made again; the graph says which kind the entry takes.
    call = run.get("call")
    if not isinstance(call, dict):
        raise FlowReviewError("rule-invalid", "run `%s` does not say what the entry was called with: "
                                              "record it with flowreview_record.py" % run["runId"])
    if entry.get("qualname"):
        args, kwargs = call.get("args", []), call.get("kwargs", {})
        if set(call) <= {"args", "kwargs"} and isinstance(args, list) and isinstance(kwargs, dict):
            return {"args": args, "kwargs": kwargs}
    else:
        argv = call.get("argv", [])
        if set(call) <= {"argv"} and isinstance(argv, list) and all(isinstance(a, str) for a in argv):
            return {"argv": argv}
    raise FlowReviewError("rule-invalid", "run `%s` has no replayable call" % run["runId"])


def _differences(a, b):
    """Only what replay can vary. A changed file at the same path is still the same call.

    The order of a dict's keys is part of a call: the function reads them in it."""
    out = []
    for part in ("args", "argv"):
        if ordered_json(a.get(part)) != ordered_json(b.get(part)):
            out.append({"kind": "param", "name": part, "a": a[part], "b": b[part]})
    ka, kb = a.get("kwargs", {}), b.get("kwargs", {})
    if ka.keys() == kb.keys() and list(ka) != list(kb):
        out.append({"kind": "param", "name": "kwargs order", "a": list(ka), "b": list(kb)})
    for name in sorted(set(ka) | set(kb)):
        if name not in ka or name not in kb or ordered_json(ka[name]) != ordered_json(kb[name]):
            out.append({"kind": "param", "name": name,
                        "a": ka.get(name, "<default>"), "b": kb.get(name, "<default>")})
    return out


def _basis_run(store, rid):
    # The same ID alphabet as runs.normalize. A path is not a stored run ID.
    if not isinstance(rid, str) or not rid.replace("_", "").replace("-", "").isalnum():
        raise FlowReviewError("rule-invalid", "pass two stored run IDs")
    rec = store.load_run(rid)
    if rec.get("runId") != rid:
        raise FlowReviewError("rule-invalid", "stored run ID does not match `%s`" % rid)
    if not (rec.get("link") or {}).get("graphVersion"):
        raise FlowReviewError("run-unlinked", "run `%s` is not tied to a graph in this store" % rid)
    return rec


def add(store, entry_key, node_id, run_a, run_b, expect, statement, by, human=False, request=None, outputs=None):
    """Declare a relation from two stored run IDs, even if it does not hold yet."""
    _person(by, human)
    if expect not in ("same", "differs"):
        raise FlowReviewError("rule-invalid", "expect same or differs")
    if outputs is not None:
        if not isinstance(outputs, (list, tuple)) or not outputs or not all(
                isinstance(name, str) and name.strip() for name in outputs):
            raise FlowReviewError("rule-invalid", "name the outputs to compare or omit --outputs")
        outputs = list(dict.fromkeys(outputs))
    entry_key = store.resolve_entry(entry_key)
    a, b = _basis_run(store, run_a), _basis_run(store, run_b)
    version = a["link"]["graphVersion"]
    if version != b["link"]["graphVersion"]:
        raise FlowReviewError("rule-invalid", "a rule needs two runs of the same graph version")
    snap = store.load_snapshot(version)
    if snap is None:
        raise FlowReviewError("run-unlinked", "graph %s is missing from this store" % version)
    if snap["entry"]["key"] != entry_key or any((r.get("entry") or {}).get("key") != entry_key for r in (a, b)):
        raise FlowReviewError("rule-invalid", "both runs must belong to the selected entry")
    if runs.content_of(a) != runs.content_of(b):
        # one graph, two texts: the graph does not see everything a file does
        raise FlowReviewError("rule-invalid", "the two runs were recorded on different source text: "
                                              "a rule sets two calls of one program side by side")
    node = next((n for n in snap["nodes"] if n["id"] == node_id), None)
    if node is None:
        raise FlowReviewError("target-missing", "node %s is not in graph %s" % (node_id, version))
    observations = []
    for rec in (a, b):
        obs = runs.reached_nodes(rec, snap).get(node_id)
        observations.append(obs)
        if rec.get("status", "ok") != "ok" or (obs and obs.get("status") == "failed"):
            raise FlowReviewError("run-failed", "run `%s` failed" % rec["runId"])
        if obs is None:
            raise FlowReviewError("not-observed", "run `%s` did not observe this step" % rec["runId"])
    calls = {"a": _call(a, snap["entry"]), "b": _call(b, snap["entry"])}
    differs = _differences(calls["a"], calls["b"])
    if not differs:
        raise FlowReviewError("rule-invalid", "a rule needs two calls that differ")

    src = node["source"][0]
    text = " ".join((statement or "").split())
    now = now_iso()
    rule = {
        "id": "rl_" + uuid4().hex[:12], "statement": text, "title": text[:80] or node["label"],
        "entry": entry_key,
        "node": {"id": node_id, "label": node["label"], "file": src["file"], "line": src["line"]},
        "expect": expect, "calls": calls, "differs": differs,
        "basis": {"runs": [run_a, run_b], "graphVersion": version, "confirmedBy": by, "confirmedAt": now,
                  # what the step wrote then: a later run in which one of these is gone says less, not "the same"
                  "outputs": _names(*observations)},
        "createdAt": now,
    }
    if request:
        rule["basis"]["request"] = request
    if outputs is not None:
        rule["outputs"] = outputs
    if a.get("cwd") or b.get("cwd"):
        # the folder each call was started in, when that was not the project's (see checks.add)
        rule["cwds"] = {"a": a.get("cwd"), "b": b.get("cwd")}
    rule["lastRun"] = evaluate(rule, a, b, snap)
    with store.reviews_locked():
        data = load(store)
        data["rules"].append(rule)
        store.write_json(store.path(FILE), data)
    return rule


def _names(*observations):
    """The outputs these observations have something for, values or evidence."""
    found = set()
    for obs in observations:
        found.update(obs.get("outputs") or {})
        if isinstance(obs.get("outputEvidence"), dict):
            found.update(obs["outputEvidence"])
    return sorted(found)


def _expected(rule):
    """The outputs a rule is about: those it names, or else every one the step has been seen
    to write, at the time the rule was stated and whenever it was run since. None when
    nothing is on record (then the two observations are compared as they are)."""
    if rule.get("outputs") is not None:
        return list(rule["outputs"])
    last = rule.get("lastRun") or {}
    known = set((rule.get("basis") or {}).get("outputs") or ()) | set(last.get("outputs") or ())
    # a rule from before the names were kept: its last comparison still names what differed
    known.update(d["name"] for d in last.get("diffs") or () if not str(d.get("name", "<")).startswith("<"))
    return sorted(known) or None


def _selected(obs, names):
    if names is None:
        return obs
    # Keep every requested name, even if it vanished on both sides. Otherwise
    # another output that still agrees could silently pass the whole rule.
    selected = dict(obs, outputs={name: (obs.get("outputs") or {}).get(name) for name in names})
    evidence = obs.get("outputEvidence")
    if isinstance(evidence, dict):
        selected["outputEvidence"] = {name: evidence[name] for name in names if name in evidence}
    return selected


def _display(summary):
    if isinstance(summary, dict):
        return summary.get("repr") or summary.get("digest")
    return None


def evaluate(rule, run_a, run_b, snapshot=None):
    """Compare observations from the new pair, independently of the original values."""
    pair = (run_a, run_b)
    ga, gb = ((r.get("link") or {}).get("graphVersion") or r.get("graphVersion") for r in pair)
    ca, cb = (runs.content_of(r) for r in pair)
    out = {"runs": [r.get("runId") for r in pair], "graphVersion": ga if ga == gb else None,
           "contentDigest": ca if ca == cb else None, "at": now_iso(), "diffs": []}
    checks.keep_code(out, *pair)
    # A failed or incomplete pair must not erase names seen on earlier runs.
    names = _expected(rule)
    if names is not None:
        out["outputs"] = names
    observations = []
    errors, missing, unknown = [], [], []
    for side, rec in zip("AB", pair):
        evidence = runs.EntryEvidence(rec, snapshot)
        obs = evidence.seen.get(rule["node"]["id"])
        if rec.get("status", "ok") != "ok" or (obs and obs.get("status") == "failed"):
            error = rec.get("error") or (obs or {}).get("error") or "run failed"
            errors.append("%s: %s" % (side, str(error).split("\n")[0]))
        elif obs is None:
            if evidence.missing(rule["node"]["id"], rule["node"].get("file")) == "unproven":
                unknown.append(side)
            else:
                missing.append(side)
        else:
            observations.append(obs)
    if errors:
        return dict(out, status="error", reason=". ".join(errors))
    if ga != gb:
        return dict(out, status="not-comparable", reason="the two calls ran on different graph versions")
    if ca != cb:
        # the same graph, and a file of the flow that reads differently: what the two calls
        # show apart may be the program's doing and not the input's
        return dict(out, status="not-comparable", reason="the two calls ran on different source text")
    moved = checks.code_differs(*pair)
    if moved:
        # the same for code the graph does not hold, where both calls say what they loaded
        return dict(out, status="not-comparable",
                    reason="the two calls ran on different source text (%s, which the graph does not hold)"
                           % ", ".join("`%s`" % name for name in moved[:5]))
    if missing or unknown:
        if snapshot and missing:
            out["reachVerified"] = True
        reasons = ["%s did not reach this step" % side for side in missing]
        reasons.extend("%s does not show whether the step was entered" % side for side in unknown)
        return dict(out, status="not-reached" if missing else "unproven", reason=". ".join(reasons))

    if names is not None and rule.get("outputs") is None:
        names = sorted(set(names) | set(_names(*observations)))   # and what it writes now
    out["outputs"] = names if names is not None else _names(*observations)
    # A surviving observation can still contradict a historical result
    # after the other file disappears.
    out["observations"] = [sha(canonical_json(obs)) for obs in observations]
    observations = [_selected(obs, names) for obs in observations]
    comparison = runs.compare_observations(*observations)
    state = comparison["state"]
    wanted = "same" if rule["expect"] == "same" else "different"
    if state == "not-comparable":
        status = state
    else:
        status = "pass" if state == wanted else "fail"
    if status in ("pass", "fail") and snapshot:
        out["reachVerified"] = True
    for diff in comparison["diffs"]:
        item = {"name": diff["name"], "kind": diff.get("kind", "missing"), "state": diff["state"],
                "a": _display(diff["a"]), "b": _display(diff["b"])}
        if diff.get("kind") == "later":
            # the same the first time: what can be shown is the last value kept of each, if any
            last = diff.get("last") or [None, None]
            item.update(a=_display(last[0]), b=_display(last[1]))
        out["diffs"].append(item)
    return dict(out, status=status, reason=comparison["reason"])


def note_result(store, rule_id, result):
    with store.reviews_locked():
        data = load(store)
        rule = _find(data, rule_id)
        rule["lastRun"] = result
        store.write_json(store.path(FILE), data)
    return rule


def remove(store, rule_id, by, human=False):
    _person(by, human)
    with store.reviews_locked():
        data = load(store)
        data["rules"].remove(_find(data, rule_id))
        store.write_json(store.path(FILE), data)
    return {"removed": rule_id}


def listing(store, entry_key=None):
    """Compute freshness against the current graph, including when viewing an older one."""
    entries = store.entries() if store.exists() else {}
    out = []
    legacy = {}
    read = {}       # the code files looked at for this listing, each read once
    for rule in load(store)["rules"]:
        if entry_key and rule["entry"] != entry_key:
            continue
        entry = entries.get(rule["entry"]) or {}
        out.append(checks.listed_result(store, entry, rule, read, legacy, pair=True))
    return out
