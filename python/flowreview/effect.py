"""What a change amounted to: a recorded run from before it against one from after.

A request says what a step should do instead. The graph shows which steps were
edited since (``changereq.since_asked``). The next thing a reviewer wants to
know is what that did to the values. This module takes the last run of the
graph the request was made on and the latest run of the current graph, called
the same way where such a pair is on record, and lists every step that
recorded something else. Each is related to the change by the graph:

    target     the step the request is about
    changed    another step whose code differs
    follows    the graph leads there from a changed step: it is inside one,
               takes values from one, or holds one
    elsewhere  the graph shows no way from the change to it

``elsewhere`` is where to look, not a verdict. Data flow in the graph is by
variable name inside one function: a value handed on through an object, a
file or a global is not seen, and neither is a run that differs by chance
(the time, random numbers).

Several requests may have been carried out between the same two runs (they
were handed on together, or one after the other before anything was run).
The runs cannot tell them apart; the graph can, in part. A changed step
belongs to the request that is about it, or else to the one whose step holds
it. A step that moved and that the graph leads to only from the steps of
another request is given to that request:

    other      the graph leads there from another request's step, and not
               from this one's

Nothing is stored. It is computed from the runs and the graphs on record, and
it holds for the recorded call only.
"""

from __future__ import annotations

from . import changereq, checks, diffing, runs
from . import plan as plans
from .model import FlowReviewError, ordered_json

MAX_STEPS = 30
MAX_VALUES = 4
WIDTH = 60  # characters of a value shown
LEAD, TRAIL = 16, 10  # and of what two values share before and after the part that differs

SCOPE = ("Two recorded runs, one call: what moved for this input. It does not say what "
         "moves for other inputs.")


def reach(snapshot, seeds):
    """What the graph says a change in ``seeds`` can show in: (steps whose values it can
    reach, steps it can only make run or not run).

    A step is reached in one of four ways, and what follows from it depends on which:

    - as a source (a changed step, or one that takes values from a source): what takes
      values from it is a source too; what is inside it and the function it calls are
      reached from above; what holds it holds a source.
    - from above (inside something reached, or called by it): the same goes for what is
      inside it, what it calls and what takes values from it. Nothing is said about what
      holds it: a function that was merely handed changed values does not change what its
      other callers get.
    - as something that holds a source (a loop, a function): what holds it does too, and
      the places that call the function are reached as calls. Not what else is inside it,
      and not what uses its own names (a loop variable, a parameter): those are as they
      were before the changed step ran.
    - as a call of a function that holds a source: what takes its result is a source.

    Whether a step runs at all is decided by the loops and branches before it. So what
    comes after a loop or branch that was reached, in the same function, is returned
    separately: its values are not said to change, only how often it is reached.
    """
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    fwd, callees, callers, after, entered = {}, {}, {}, {}, {}
    for edge in snapshot["edges"]:
        if edge["kind"] == "data":
            fwd.setdefault(edge["from"], []).append(edge["to"])
        elif edge["kind"] == "call":
            callees.setdefault(edge["from"], []).append(edge["to"])
            callers.setdefault(edge["to"], []).append(edge["from"])
        elif edge["kind"] == "control":
            (after if edge.get("semantics") == "next" else entered).setdefault(edge["from"], []).append(edge["to"])
    SOURCE, CALL, ABOVE, HOLDS = 8, 4, 2, 1
    state = {}
    todo = [(s, SOURCE) for s in seeds]
    while todo:
        nid, mode = todo.pop()
        have = state.get(nid, 0)
        if nid not in nodes or have & SOURCE or have & mode:
            continue
        state[nid] = have | mode
        node = nodes[nid]
        if mode != HOLDS:
            for other in fwd.get(nid, ()):
                todo.append((other, ABOVE if mode == ABOVE else SOURCE))
        if mode in (SOURCE, ABOVE):
            for child in node.get("children") or ():
                todo.append((child, ABOVE))
            for other in callees.get(nid, ()):
                todo.append((other, ABOVE))
        if mode != ABOVE:
            if node.get("parent"):
                todo.append((node["parent"], HOLDS))
            for other in callers.get(nid, ()):
                todo.append((other, CALL))
    # what comes after a loop or a branch that was reached: it may run more often, less often or not at all
    later = set()
    todo = [nid for nid, have in state.items() if have & (SOURCE | ABOVE) and nodes[nid].get("children")]
    while todo:
        nid = todo.pop()
        found = list(after.get(nid, ())) + list(entered.get(nid, ()))
        parent = nodes[nid].get("parent")
        while parent in nodes:
            found += after.get(parent, ())
            parent = nodes[parent].get("parent")
        for other in found:
            if other in nodes and other not in later:
                later.add(other)
                todo.append(other)
    return set(state), later - set(state)


def _reach_both(snapshot, old, edited, ids):
    """``reach`` from some of the edited steps, in the graph after and in the one before."""
    a = reach(snapshot, [n for n in ids if edited[n] != "removed"])
    b = reach(old, [n for n in ids if edited[n] != "added"])
    return a[0] | b[0], a[1] | b[1]


def _when(rec):
    return rec.get("startedAt") or rec.get("importedAt") or ""


def _call_key(rec):
    # Normalize the envelope as the plan does. Preserve argument order and
    # the fallback for older records with only a note of the parameters.
    return ordered_json(plans.replayable(rec) or checks.call_of(rec))


def pick(run_records, asked_version, current_version, target_id=None, pinned=None, content=None,
         target_file=None, snapshot=None, root=None):
    """The two runs to compare: (before, after, started with the same call). Either may be None.

    Not a check or a rule run again (``runs.for_requests``): those are made to say whether
    the check or the rule holds, with the call kept for it, and nobody chose them to see
    what this change did.

    ``pinned`` is the run the person said the change is to be set against (the plan of the
    request, ``plan.py``). Then that is the run from before, and the run from after is one
    that was started the same way, or none: a run called differently is not set against it.
    It is the run the plan takes (``plan.after_run``, with ``content`` and ``target_file``
    as there), so that what is shown and what is ticked are one run.
    """
    run_records = runs.for_requests(run_records)
    if pinned:
        before = next((r for r in run_records if r.get("runId") == pinned), None)
        if before is None:
            return None, None, False
        after, _flaw = plans.after_run(run_records, before, current_version, target_id, content, target_file, snapshot, root)
        return before, after, after is not None

    def of(version):
        found = [r for r in run_records if (r.get("link") or {}).get("graphVersion") == version]
        return sorted(found, key=_when, reverse=True)

    before, after = of(asked_version), of(current_version)
    # a run that reached the step says more about it than a later one that did not
    after.sort(key=lambda r: bool(target_id) and target_id not in runs.reached_nodes(r, snapshot))
    if not before or not after:
        return (before[0] if before else None), (after[0] if after else None), False
    keys = {}
    for rec in before:
        keys.setdefault(_call_key(rec), rec)
    for rec in after:
        match = keys.get(_call_key(rec))
        if match is not None:
            return match, rec, True
    return before[0], after[0], False


# how two runs were started differently: decided where the plan of a request needs it too
_call_differs = plans.started_differently


def _text(summary):
    """A recorded value as text. An array is its type and shape; its range is added, since two
    arrays of one shape read the same otherwise."""
    if not isinstance(summary, dict):
        return None
    text = summary.get("repr")
    text = str(text) if text is not None else summary.get("type")
    stats = summary.get("stats")
    if text is not None and isinstance(stats, dict):
        parts = ["%s %.6g" % (k, stats[k]) for k in ("min", "max", "mean")
                 if isinstance(stats.get(k), (int, float))]
        if parts:
            text += " (" + ", ".join(parts) + ")"
    return text


def window(a, b, width=WIDTH):
    """Two recorded values as text, cut to the part in which they differ.

    What both begin with and what both end with is left out but for a few characters on
    either side, so that the reader sees where in the value they are. Returns (before,
    after, beyond). ``beyond`` says the two read the same as far as the recorder kept
    them: they differ (their digests do) in a part that was not kept.
    """
    def cut(s):
        if s is None:
            return None
        return s if len(s) <= width else s[:width - 1] + "…"

    if a is None or b is None:
        return cut(a), cut(b), False
    if a == b:
        return cut(a), cut(b), True
    if max(len(a), len(b)) <= width:
        return a, b, False
    head = 0
    for x, y in zip(a, b):
        if x != y:
            break
        head += 1
    tail = 0
    while tail < min(len(a), len(b)) - head and a[len(a) - 1 - tail] == b[len(b) - 1 - tail]:
        tail += 1
    lead, trail = min(head, LEAD), min(tail, TRAIL)

    def part(s):
        end = len(s) - tail
        middle = s[head:end]
        if len(middle) > width:
            middle = middle[:width - 1] + "…"
            after = ""
        else:
            after = s[end:end + trail] + ("…" if tail > trail else "")
        return ("…" if head > lead else "") + s[head - lead:head] + middle + after

    return part(a), part(b), False


def for_request(store, rec, snapshot, run_records, cache=None, records=None):
    """What the change asked for in ``rec`` did, as two recorded runs show it.

    None when the question does not arise: the graph is the one the request was made on, or
    it is another entry's graph. Otherwise a dict; with ``missing`` when a run from before or
    after is not on record, and what was compared when both are. With ``records`` (the review
    records of the store), what other requests changed between the same two graphs is told
    apart from this one, as far as the graph can.
    """
    asked = rec.get("graphVersion")
    current = snapshot.get("graphVersion") if snapshot else None
    if not asked or not current or asked == current:
        return None
    if (snapshot.get("entry") or {}).get("key") != rec.get("entry"):
        return None
    target = rec.get("target") or {}
    target_id = target.get("id") if target.get("type") == "node" else None
    saved = plans.of(rec) or {}
    pinned = saved.get("beforeRun")
    if pinned:
        try:
            original = store.load_run(pinned)
        except FlowReviewError as exc:
            if exc.code != "run-missing":
                raise
        else:
            problem = plans.before_problem(rec, saved, original)
            if problem:
                return dict(graphBefore=asked, graphAfter=current, before=None, after=None,
                            planned=pinned, missing="both", unfit=problem)
    before, after, same_call = pick(run_records, asked, current, target_id, pinned,
                                    (snapshot.get("codeVersion") or {}).get("contentDigest"),
                                    plans.file_of(snapshot, target_id), snapshot, store.root)
    out = {"graphBefore": asked, "graphAfter": current,
           "before": runs.header(before) if before else None,
           "after": runs.header(after) if after else None}
    if pinned:
        out["planned"] = pinned    # the run from before is the one the person named
    if before is None or after is None:
        out["missing"] = "before" if before is None else "after"
        if before is None and after is None:
            out["missing"] = "both"
        return out
    content = (snapshot.get("codeVersion") or {}).get("contentDigest")
    if (after.get("sourceMoved") or checks.code_moved(runs.code_of(after), store.root)
            or (content and runs.content_of(after) and runs.content_of(after) != content)):
        out["stale"] = True
    cache = cache if cache is not None else {}
    if asked not in cache:
        old = store.load_snapshot(asked)
        if old is None:
            cache[asked] = None
        else:
            diff = diffing.diff_snapshots(old, snapshot)
            edited = {nid: item["status"] for nid, item in diff["nodes"].items()
                      if item["status"] in ("changed", "added", "removed")}
            touched, later = reach(snapshot, [n for n, s in edited.items() if s != "removed"])
            was = reach(old, [n for n, s in edited.items() if s != "added"])
            cache[asked] = (edited, touched | was[0], later | was[1], old)
    if cache[asked] is None:
        out["missing"] = "graph"
        return out
    edited, touched, later, old = cache[asked]
    # other requests carried out between the same two graphs: whose change leads where
    mine, theirs, others = changereq.shares(rec, records, snapshot, old, edited)
    # for each: (the steps its change can reach with values, those it can only let run or not)
    led = {oid: _reach_both(snapshot, old, edited, ids) for oid, ids in theirs.items()}
    owned = set().union(*theirs.values()) if theirs else set()
    # what this request's own steps lead to, and those that no request is about
    own = (_reach_both(snapshot, old, edited, [n for n in edited if n in mine or n not in owned])
           if theirs else (touched, later))
    comp = runs.compare(store, before, after)

    def traced(run):
        """The files a run traced line by line: only of a step in one of those can it be
        said that it did not run. None when the run recorded a part of the program."""
        coverage = run.get("coverage") or {}
        return set(coverage.get("files") or ()) if coverage.get("mode") == "line-trace" else None

    # for a step one run has no observation of: could that run have seen it?
    lacking = {"only-a": traced(after), "only-b": traced(before)}
    now = {n["id"]: n for n in snapshot["nodes"]}
    then = {n["id"]: n for n in old["nodes"]}
    flows = {f["id"]: f for f in old.get("flows", [])}
    flows.update({f["id"]: f for f in snapshot.get("flows", [])})
    moved = []
    counts = {"same": 0, "different": 0, "onlyBefore": 0, "onlyAfter": 0, "notComparable": 0,
              "noValues": 0, "elsewhere": 0, "other": 0}
    name = {"same": "same", "different": "different", "only-a": "onlyBefore", "only-b": "onlyAfter",
            "not-comparable": "notComparable"}
    target_state = "not-observed"
    for row in comp["nodes"]:
        nid = row["node"]
        here = now.get(nid)  # as the step reads now, where it is still there
        node = here or then.get(nid)
        if nid == target_id:
            target_state = {"only-a": "only-before", "only-b": "only-after"}.get(row["state"], row["state"])
        if node is not None and node["kind"] == "entry" and nid != target_id and nid not in edited:
            # a function as a whole: what it returned is on its return step and on the step that called it
            continue
        # a step that records no values is not one of which too little was recorded
        counts["noValues" if row.get("empty") else name[row["state"]]] += 1
        if row["state"] in ("same", "not-comparable"):
            continue
        by = sorted(oid for oid, ids in theirs.items() if nid in ids)  # a step changed for them
        # reached more often, less often or not at all, and nothing else: a branch or a loop
        # before it decides that, so whoever changed what that branch reads accounts for it
        gated = row["state"] != "different" or all(
            d["name"] == "<times executed>" for d in row["diffs"] if d["state"] == "different")
        from_here = nid in own[0] or (gated and nid in own[1])
        via = sorted(oid for oid, (values, runs_or_not) in led.items()
                     if nid in values or (gated and nid in runs_or_not))
        if nid == target_id:
            relation = "target"
        elif nid in edited and (nid in mine or not by):
            relation = "changed"
        elif by:
            # changed for another request; this one's change may lead here as well
            relation = "follows" if from_here else "other"
        elif from_here:
            relation = "follows"
        elif via:
            relation = "other"
        elif nid in touched or (gated and nid in later):
            relation = "follows"
        else:
            relation = "elsewhere"
        if relation in ("elsewhere", "other"):
            counts[relation] += 1
        values = []
        for d in row["diffs"]:
            if d.get("kind") == "later":
                # the first time both runs recorded the same; a later time they did not
                last = d.get("last") or [None, None]
                a, b, beyond = window(_text(last[0]), _text(last[1]))
                values.append({"name": d["name"], "before": a, "after": b, "later": True})
                continue
            a, b, beyond = window(_text(d.get("a")), _text(d.get("b")))
            item = {"name": d["name"], "before": a, "after": b}
            if beyond:
                # two arrays of one shape and range: the recorder kept no more of them than that
                both = isinstance(d.get("a"), dict) and isinstance(d.get("b"), dict)
                item["beyond"] = "elements" if both and d["a"].get("shape") and d["b"].get("shape") else True
            values.append(item)
        src = node["source"][0] if node else {"file": row["file"], "line": row["line"]}
        flow = flows.get(node.get("flow")) if node else None
        moved.append({"id": nid, "label": node["label"] if node else row["label"],
                      "kind": node["kind"] if node else row.get("kind"),
                      "in": (flow.get("qualname") or flow.get("name")) if flow else None,
                      "file": src["file"], "line": src["line"], "gone": here is None,
                      "state": {"only-a": "only-before", "only-b": "only-after"}.get(row["state"], row["state"]),
                      "relation": relation, "values": values[:MAX_VALUES],
                      "moreValues": max(0, len(values) - MAX_VALUES)})
        if row.get("unproven"):
            moved[-1]["unproven"] = True
        if row["state"] in lacking and (lacking[row["state"]] is None or src["file"] not in lacking[row["state"]]):
            moved[-1]["untraced"] = True   # not recorded there: that is not the same as not run
        if by or via:
            # for `other`: whose it is. Otherwise: who else it is, or who else leads here, so
            # that it is not taken for this change alone
            moved[-1]["by" if relation == "other" else "also"] = by or via
            if by:
                moved[-1]["theirStep"] = True   # the step itself was changed for them (too)
    # one group for each function, in the order they first come up; inside, the order of the run
    first = {}
    for m in moved:
        first.setdefault((m["in"], m["file"]), len(first))
    moved.sort(key=lambda m: first[(m["in"], m["file"])])
    out["more"] = 0
    if len(moved) > MAX_STEPS:
        # what the graph does not explain, and the step asked about, stay when the list has to be cut;
        # what another request did goes first
        keep = set()
        for wanted in (("target",), ("changed", "elsewhere"), ("follows",), ("other",)):
            for m in moved:
                if len(keep) >= MAX_STEPS:
                    break
                if m["relation"] in wanted:
                    keep.add(m["id"])
        left_out = [m["relation"] for m in moved if m["id"] not in keep]
        out["more"] = len(left_out)
        out["moreBy"] = {r: left_out.count(r) for r in sorted(set(left_out))}   # said as what they are
        moved = [m for m in moved if m["id"] in keep]
    differs = _call_differs(before, after)
    out.update({
        "sameCall": same_call and not differs,
        "callDiffers": differs[:8],
        "moved": moved, "counts": counts,
        "target": dict({"id": target_id, "state": target_state},
                       **{k: True for m in moved if m["id"] == target_id for k in ("untraced", "unproven", "gone") if m.get(k)})
        if target_id else None,
        "status": {"before": before.get("status", "ok"), "after": after.get("status", "ok")},
        "scope": SCOPE,
        # the other requests that changed steps between the two graphs
        "together": [{"id": o["id"], "label": (o.get("target") or {}).get("label") or o["target"]["id"],
                      "content": " ".join(o["content"].split())[:160], "steps": len(theirs[o["id"]])}
                     for o in others],
    })
    if after.get("status", "ok") != "ok" and after.get("error"):
        out["error"] = str(after["error"]).strip().split("\n")[-1][:300]
    if comp.get("result"):
        a, b, _ = window(_text(comp["result"]["a"]), _text(comp["result"]["b"]))
        out["result"] = {"state": comp["result"]["state"], "before": a, "after": b}
        if all((comp["result"][side] or {}).get("type") == "exit" for side in ("a", "b")):
            out["result"]["kind"] = "exit"
        if comp["result"].get("reason"):
            out["result"]["reason"] = comp["result"]["reason"]
    return out


RELATION_WORDS = {
    "target": "the step the request is about",
    "changed": "its code changed too",
    "follows": "follows from the change",
    "elsewhere": "the graph shows no way from the change to it",
    "other": "follows from another request's change, not from this one's",
}


def text(effect):
    """The same thing in words, for an assistant or a terminal."""
    if not effect:
        return ""
    if effect.get("missing"):
        if effect.get("unfit"):
            return "The earlier run `%s` cannot be used: %s.\n" % (effect["planned"], effect["unfit"])
        if effect.get("planned") and effect["missing"] in ("after", "before", "both"):
            # the run from before is one the person named: what is missing is that run, or one
            # of the current graph called as it was. There may well be other runs.
            if effect["missing"] == "after":
                return ("No run of the current graph that was called as `%s` was is on record yet: the run "
                        "from before is the one the person named, and only a run started the same way is "
                        "set against it.\n" % effect["planned"])
            return ("The run the person named as the one from before, `%s`, is not in the store, so there "
                    "is nothing to set a run of the current graph against.\n" % effect["planned"])
        return {"before": "No run of the graph this was asked on is on record, so there is nothing to "
                          "compare a run of the current graph with.",
                "after": "No run of the current graph is on record yet.",
                "both": "No run is on record, neither of the graph this was asked on nor of the current one.",
                "graph": "The graph this was asked on is no longer in the store."}[effect["missing"]] + "\n"
    a, b = effect["before"], effect["after"]
    lines = ["Run [[fr:run:%s]] (%s, before) against [[fr:run:%s]] (%s, after)." % (
        a["runId"], a["label"] or a["graphVersion"], b["runId"], b["label"] or b["graphVersion"])]
    if effect.get("stale"):
        lines.append("The later run used earlier source or the source changed during recording. Record it again.")
    if not effect["sameCall"]:
        how = "; ".join("%s `%s`: %s -> %s" % (d["kind"], d["name"], d["before"], d["after"])
                        for d in effect["callDiffers"])
        lines.append("They were not started the same way%s, so some of this may come from the input."
                     % (" (%s)" % how if how else ""))
    if effect["status"]["after"] != "ok":
        lines.append("The run after the change failed%s." % (": " + effect["error"] if effect.get("error") else ""))
    if effect.get("together"):
        lines.append("%d other request(s) changed steps between these two runs: %s. The runs cannot tell "
                     "the changes apart. The graph can where it leads to a step from one and not from the other."
                     % (len(effect["together"]),
                        "; ".join("`%s` on `%s`" % (o["id"], o["label"]) for o in effect["together"])))
    c = effect["counts"]
    n = len(effect["moved"]) + effect.get("more", 0)
    if not n and not c["same"]:
        # nothing was set against anything: that is not the same as nothing having changed
        lines.append("No step was observed by both runs with values that can be compared%s: these two "
                     "runs say nothing about what the change did to the steps."
                     % (" (%d could not be compared)" % c["notComparable"] if c["notComparable"] else ""))
    elif not n and c["notComparable"]:
        # agreement where it could be said, and steps of which it could not: not "nothing changed"
        lines.append("%d step(s) recorded the same values, and %d more could not be compared: where "
                     "these two runs can say, the change does not show in this call. They do not say "
                     "that nothing changed." % (c["same"], c["notComparable"]))
    elif not n:
        lines.append("Every step both runs observed recorded the same values (%d): the change does not "
                     "show in this call." % c["same"])
    else:
        lines.append("%d step(s) recorded something else; %d recorded the same%s." % (
            n, c["same"], "; %d could not be compared" % c["notComparable"] if c["notComparable"] else ""))
        if c.get("other"):
            lines.append("%d of them follow from another request's change and not from this one's: "
                         "they are listed last." % c["other"])
    target = effect.get("target")
    if target and target["state"] in ("same", "not-observed", "only-before", "not-comparable"):
        lines.append({"same": "The step the request is about recorded the same values in both runs.",
                      "not-comparable": "What the step the request is about recorded cannot be compared "
                                        "between the two runs: they do not say what the change did to it.",
                      "not-observed": "The step the request is about was observed in neither run.",
                      "only-before": "The step the request is about is no longer in the graph." if target.get("gone")
                      else "The step the request is about was observed before the change. The run after it has no "
                           "record of the step and did not trace its file, so whether it ran is not known."
                      if target.get("untraced")
                      else "The run after the change does not show whether the step was entered."
                      if target.get("unproven")
                      else "The step the request is about was not reached after the change."}[target["state"]])
    where = None
    theirs = [m for m in effect["moved"] if m["relation"] == "other"]
    for m in [m for m in effect["moved"] if m["relation"] != "other"] + theirs:
        if theirs and m is theirs[0]:
            where = None
            lines.append("What other requests moved, and this one did not (%d):" % c["other"])
        if (m["in"], m["file"]) != where:
            where = (m["in"], m["file"])
            lines.append("In `%s` (%s):" % (m["in"] or "?", m["file"]))
        how = {"only-before": "reached before, not after", "only-after": "reached after, not before"}.get(m["state"])
        if how and m.get("unproven"):
            how = "observed %s, the run %s does not show whether the step was entered" % (
                ("before", "after") if m["state"] == "only-before" else ("after", "before"))
        if how and m.get("untraced"):
            how = {"only-before": "observed before; the run after did not record it, and cannot say whether it ran",
                   "only-after": "observed after; the run before did not record it, and cannot say whether it ran"}[m["state"]]
        vals = "; ".join(
            ("%s: the same the first time; a later time it differs (no value of that time was kept)" % v["name"])
            if v.get("later") and v["before"] is None else
            "%s: %s -> %s%s" % (
                v["name"], v["before"], v["after"],
                " (a later time; the first time both recorded the same)" if v.get("later") else
                " (the same shape and range: the elements differ)" if v.get("beyond") == "elements" else
                " (they differ in a part the recorder did not keep)" if v.get("beyond") else "") for v in m["values"])
        words = RELATION_WORDS[m["relation"]]
        if m["relation"] == "other":
            who = ", ".join("`%s`" % i for i in m.get("by") or ())
            words = ("changed for request %s" if m.get("theirStep") else
                     "follows from the change of request %s, not from this one's") % who
        elif m.get("also"):
            words += ("; changed for request %s as well" if m.get("theirStep") else
                      "; the change of request %s leads here too") % ", ".join("`%s`" % i for i in m["also"])
        lines.append("- `%s` (line %s), %s%s%s" % (
            m["label"], m["line"], words, ": " + how if how else "", ": " + vals if vals else ""))
    if effect.get("more"):
        kinds = {"changed": "whose code changed too", "follows": "that follow from the change",
                 "elsewhere": "the graph does not explain", "other": "that another request's change accounts for"}
        parts = ["%d %s" % (count, kinds.get(relation, relation))
                 for relation, count in sorted((effect.get("moreBy") or {}).items())]
        lines.append("- and %d more%s" % (effect["more"], ": " + ", ".join(parts) if parts else ""))
    if c["elsewhere"]:
        lines.append("%d of them the graph does not explain. Data flow is by variable name inside one "
                     "function: look at each before taking it for a side effect." % c["elsewhere"])
    res = effect.get("result")
    if res and res.get("kind") == "exit":
        lines.append("Script exit codes: %s -> %s." % (res["before"], res["after"]))
    elif res:
        lines.append("The result is the same." if res["state"] == "same"
                     else "The two results cannot be compared: %s." % (
                         res.get("reason") or "too little of them was recorded")
                     if res["state"] == "not-comparable"
                     else "The result differs: %s -> %s" % (res["before"], res["after"]))
    lines.append(effect["scope"])
    return "\n".join(lines) + "\n"
