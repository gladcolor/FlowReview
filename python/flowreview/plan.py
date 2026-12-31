"""What will settle a change request, said before the work is handed on.

A request says what a step should do instead. Whether what came back is that, a person
decides by looking: at a run from before the change against one from after, at the rules
that must hold, at the checks that must still pass. Which run, which rules and which
checks is the plan of the request (``request.verification`` in the record):

    {"beforeRun": "r_...", "scenarios": ["sc_..."], "rules": ["rl_..."], "checks": ["ck_..."], "by": ..., "at": ...}

A person sets it, best before an assistant is given the task, so that the two mean the
same by "done": the task lists it, and the assistant can make the run and run the rules
and checks it names. Where it stands is computed from the graph, the runs, the rules and
the checks, never stored:

    the step changed                    the graph says so
    the run from before                 is still in the store
    a run after, called the same way    a run of the graph as it is, started with the call
                                        of the run from before, that ended well and reached
                                        the step. Not a check or a rule run again.
    each named scenario                 its last result reads ok on this source
    each rule                           holds, on the program as it is
    each check                          passes, on the program as it is

It is settled when all of that is there. Nothing accepts a request but a person: a
settled plan says that what they asked to see is there to look at.
"""

from __future__ import annotations

import os

from . import checks as checks_
from . import rules as rules_
from . import runs
from .model import FlowReviewError, now_iso, ordered_json, sha


def of(rec):
    """The plan of a request record, or None."""
    found = (rec.get("request") or {}).get("verification")
    if not isinstance(found, dict):
        return None
    if not any(found.get(k) for k in ("beforeRun", "scenario", "scenarios", "rules", "checks")):
        return None
    # A merge can leave two different versions of the person's choice.
    # Keep the named ids visible for repair, but never guess which to run.
    from .scenarios import ID
    result = dict(found)
    single = result.pop("scenario", None)
    ids = found.get("scenarios", [single] if single is not None else [])
    choices = ids if isinstance(ids, list) else [ids]
    valid = list(dict.fromkeys(s for s in choices if isinstance(s, str) and ID.fullmatch(s)))
    if (not isinstance(ids, list) or len(valid) != len(ids)
            or single is not None and ids != [single]):
        if isinstance(single, str) and ID.fullmatch(single) and single not in valid:
            valid.append(single)
        result["damagedChoices"] = True
        valid = valid or ["?"]
    elif len(valid) == 1:
        result["scenario"] = valid[0]
    result["scenarios"] = valid
    return result


def _ids(value):
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    return list(dict.fromkeys(str(v).strip() for v in value if str(v).strip()))


def replayable(run, entry_key=None):
    """The call a run was started with, if it is one that can be made again: {"args", "kwargs"}
    for a function, {"argv"} for a script, {"test": what runs it} for a test. None when the
    record does not hold one.

    What stands under ``params`` is a note on a run and not a call. Whether the entry is a
    function or a script is read off its key (``file.py::function``).
    """
    call = run.get("call")
    if not isinstance(call, dict) or call.get("unrepeatable"):
        return None
    key = entry_key or (run.get("entry") or {}).get("key") or ""
    if "::" in key and set(call) == {"test"}:       # a test of the project, run by what runs its tests
        return {"test": call["test"]} if call["test"] in ("pytest", "unittest", "call") else None
    if "::" in key:
        args, kwargs = call.get("args", []), call.get("kwargs", {})
        if set(call) <= {"args", "kwargs"} and isinstance(args, list) and isinstance(kwargs, dict):
            return {"args": args, "kwargs": kwargs}
        return None
    argv = call.get("argv", [])
    if set(call) <= {"argv"} and isinstance(argv, list) and all(isinstance(a, str) for a in argv):
        return {"argv": argv}
    return None


def _call_key(run):
    # The two parts of the recorder's envelope in one order, whatever order the record has
    # them in. The order of the keys of an argument stays: the function reads them in it.
    call = replayable(run)
    return ordered_json(call) if call is not None else None


def call_stamp(run):
    return sha(ordered_json([replayable(run), run.get("cwd") or "."]))


def _fit(rec, run, scenario=None):
    """Refuse a run a change cannot be set against. ``run`` is a record of the store."""
    run_id = run.get("runId")
    if (run.get("entry") or {}).get("key") != rec["entry"]:
        raise FlowReviewError("plan-invalid", "run `%s` is a run of another entry" % run_id)
    # Older plans may deliberately compare against an imported record.
    if scenario and (run.get("origin") == "import" or run.get("changedInputs")
                     or run.get("waived") or run.get("sourceMoved")):
        raise FlowReviewError("plan-invalid", "choose a local recording made without an input waiver "
                                              "and without a change of source during the run")
    if run.get("madeFor"):
        raise FlowReviewError("plan-invalid", "run `%s` is a check or a rule run again, made with a call "
                                              "kept for that: choose a run somebody set up" % run_id)
    if run.get("status", "ok") != "ok":
        raise FlowReviewError("plan-invalid", "run `%s` failed: it does not show what the step did "
                                              "before the change" % run_id)
    if replayable(run, rec["entry"]) is None:
        raise FlowReviewError("plan-invalid", "run `%s` does not say what the entry was called with in a way "
                                              "that can be made again, so no run after the change can be "
                                              "made the same way" % run_id)
    version = (run.get("link") or {}).get("graphVersion")
    if version != rec.get("graphVersion"):
        raise FlowReviewError("plan-invalid", "run `%s` is a run of graph %s, and this was asked on graph "
                                              "%s: the run from before the change is one of the graph it "
                                              "was asked on" % (run_id, version or "(none)", rec.get("graphVersion")))
    # and of the text it was asked on: the graph does not see everything a file does (a name
    # bound at module level, a default), so two texts with one graph can behave differently
    asked = (rec.get("request") or {}).get("contentDigest")
    if asked and runs.content_of(run) != asked:
        raise FlowReviewError("plan-invalid", "run `%s` was recorded on other source text than this was "
                                              "asked on, though the graph is the same" % run_id)
    return run


def _before(store, rec, run_id, scenario=None):
    """The run a change is to be set against: one somebody set up, of the graph it was asked on."""
    run = store.load_run(run_id)
    if not isinstance(run, dict) or run.get("runId") != run_id:
        raise FlowReviewError("plan-invalid", "the run id does not match the record")
    return _fit(rec, run, scenario)


def before_problem(rec, saved, run):
    """Apply the same test to the pinned record in the plan and the effect."""
    if not isinstance(run, dict) or run.get("runId") != saved["beforeRun"]:
        return "the run id does not match the record"
    try:
        _fit(rec, run, saved["scenarios"])
    except FlowReviewError as exc:
        return exc.message
    if saved.get("beforeCall") and call_stamp(run) != saved["beforeCall"]:
        return "the saved call or starting folder has changed"
    return None


def set_plan(store, review_id, by, human=False, before=None, rules=None, checks=None, scenario=None):
    """Replace the plan, or with nothing named take it away."""
    from . import changereq

    with store.reviews_locked():
        records = store.load_reviews()
        rec = changereq._get(records, review_id)
        apply_plan(store, rec, by, human, before, rules, checks, scenario)
        store.save_reviews(records)
    return rec


def apply_plan(store, rec, by, human, before=None, rules=None, checks=None, scenario=None):
    """For both creation and revision, under the caller's review lock."""
    from . import scenarios

    if not (human is True and isinstance(by, str) and by.startswith("human:") and by[6:].strip()):
        raise FlowReviewError("human-required", "only a person says what settles a request")
    before = (str(before).strip() or None) if before else None
    rule_ids, check_ids = _ids(rules), _ids(checks)
    if rec["status"] != "open":
        raise FlowReviewError("request-invalid", "request `%s` is closed: reopen it first" % rec["id"])
    ids = scenario if isinstance(scenario, list) else ([] if scenario is None else [scenario])
    if any(not isinstance(s, str) or not scenarios.ID.fullmatch(s) for s in ids) or len(set(ids)) != len(ids):
        raise FlowReviewError("plan-invalid", "name distinct scenarios of this entry")
    if before:
        candidate = _before(store, rec, before, ids)
    supplier = None
    for sid in ids:
        try:
            saved = scenarios.get(store, sid)
        except FlowReviewError as exc:
            raise FlowReviewError("plan-invalid", "the scenario is missing or damaged") from exc
        if saved["entry"] != rec["entry"]:
            raise FlowReviewError("plan-invalid", "the scenario is of another entry")
        last = saved.get("lastRun")
        if not before and last and last["status"] == "ok" and not any(
                last.get(k) for k in ("sourceMoved", "changedInputs", "waived")):
            # The last run alone, never the basis as a fallback. Keep that choice
            # fixed even after replay replaces lastRun.
            try:
                candidate = _before(store, rec, last["runId"], ids)
            except FlowReviewError as exc:
                if exc.code not in ("run-missing", "plan-invalid", "run-invalid"):
                    raise
            else:
                if scenarios.matches_result(saved, candidate, last):
                    before = last["runId"]
                    supplier = sid
    for rid in rule_ids:
        if rules_.get(store, rid)["entry"] != rec["entry"]:
            raise FlowReviewError("plan-invalid", "rule `%s` is about another entry" % rid)
    for cid in check_ids:
        if checks_.get(store, cid)["entry"] != rec["entry"]:
            raise FlowReviewError("plan-invalid", "check `%s` is about another entry" % cid)
    now = now_iso()
    req = rec.setdefault("request", {})
    if before or ids or rule_ids or check_ids:
        req["verification"] = {"beforeRun": before, "rules": rule_ids, "checks": check_ids,
                               "by": by, "at": now}
        if before:
            req["verification"]["beforeCall"] = call_stamp(candidate)
        if ids:
            req["verification"]["scenarios"] = list(ids)
            if supplier:
                req["verification"]["beforeScenario"] = supplier
            if len(ids) == 1:
                req["verification"]["scenario"] = ids[0]  # single-choice clients
        rec["history"].append({"at": now, "by": by, "action": "planned"})
    elif "verification" in req:
        del req["verification"]
        rec["history"].append({"at": now, "by": by, "action": "unplanned"})
    rec["updatedAt"] = now


def _there(state):
    return "%d bytes%s" % (state[0], ", " + state[2] if state[2] else "")


def _named_input(item):
    if not isinstance(item, dict):
        return item
    if item.get("folder"):
        return "folder:" + str(item.get("path"))
    if "value" in item:
        return "value:" + ordered_json(item["value"])
    return item.get("digest")


def started_differently(a, b):
    """How two runs were started differently: the arguments, the folder they were started in,
    the input files both named, and the files both read (and neither wrote) as the recorder
    found them, a file that one read and the other looked for in vain among them. Empty
    when nothing on record tells them apart; a run that did not say what it read says
    nothing about it."""
    out = call_differences(a, b)
    wa, wb = a.get("cwd") or ".", b.get("cwd") or "."
    return out + _input_differences(a, b, wa, wb)


def call_differences(a, b):
    """Compare arguments in call order and the folder each call starts in."""
    out = []
    ca, cb = replayable(a) or checks_.call_of(a), replayable(b) or checks_.call_of(b)
    for part in ("args", "argv"):
        if ordered_json(ca.get(part)) != ordered_json(cb.get(part)):
            out.append({"kind": "param", "name": part, "before": ca.get(part), "after": cb.get(part)})
    ka, kb = ca.get("kwargs") or {}, cb.get("kwargs") or {}
    if not isinstance(ka, dict) or not isinstance(kb, dict):
        out.append({"kind": "param", "name": "kwargs", "before": ka, "after": kb})
        ka, kb = {}, {}
    if ka.keys() == kb.keys() and list(ka) != list(kb):
        out.append({"kind": "param", "name": "kwargs order", "before": list(ka), "after": list(kb)})
    for name in sorted(set(ka) | set(kb)):
        if name not in ka or name not in kb or ordered_json(ka[name]) != ordered_json(kb[name]):
            out.append({"kind": "param", "name": name, "before": ka.get(name, "<default>"),
                        "after": kb.get(name, "<default>")})
    # the folder each was started in: the same call names other files from another folder. A
    # run made like another (`--like`) or by a scenario is started where that one was.
    wa, wb = a.get("cwd") or ".", b.get("cwd") or "."
    if wa != wb:
        out.append({"kind": "folder", "name": "cwd", "before": wa, "after": wb})
    return out


def _input_differences(a, b, wa, wb):
    out = []
    same_inputs = set()
    ia, ib = a.get("inputs") or {}, b.get("inputs") or {}
    for name in sorted(set(ia) & set(ib)):  # a run that did not say what it read says nothing about it
        da, db = _named_input(ia[name]), _named_input(ib[name])
        if da != db:
            out.append({"kind": "input", "name": name, "before": str(da)[:23], "after": str(db)[:23]})
        elif (da and wa == wb and isinstance(ia[name], dict) and isinstance(ib[name], dict)
              and ia[name].get("digest") and ib[name].get("digest")
              and isinstance(ia[name].get("path"), str) and ia[name]["path"] == ib[name].get("path")):
            same_inputs.add(os.path.normcase(os.path.normpath(os.path.join(wa, ia[name]["path"]))))
    # the files each run read and did not write itself, as the recorder found them
    fa, fb = a.get("files") or {}, b.get("files") or {}
    # A directory listing can itself be the input. Compare only lists that left
    # out the same names, so a run that made another output is not held against it.
    la, lb = fa.get("listed"), fb.get("listed")
    if isinstance(la, dict) and isinstance(lb, dict):
        for name in sorted(set(la) & set(lb)):
            x, y = la[name], lb[name]
            if (isinstance(x, dict) and isinstance(y, dict) and x.get("digest") and y.get("digest")
                    and x.get("wrote") == y.get("wrote") and x["digest"] != y["digest"]):
                out.append({"kind": "folder", "name": name, "before": x["digest"], "after": y["digest"]})
    if isinstance(fa.get("state"), dict) and isinstance(fb.get("state"), dict):
        own = set(fa.get("written") or ()) | set(fb.get("written") or ())
        for name in sorted((set(fa["state"]) & set(fb["state"])) - own):
            xa, xb = fa["state"][name], fb["state"][name]
            if not (checks_.a_state(xa) and checks_.a_state(xb)):
                continue    # a record somebody wrote by hand: nothing there to set side by side
            if xa[2] and xb[2]:
                same = xa[2] == xb[2]
            elif xa[0] == xb[0] and os.path.normcase(os.path.normpath(name)) in same_inputs:
                same = True  # the matching input digest says more than the file time
            else:
                same = xa[0] == xb[0] and xa[1] == xb[1]
            if not same:
                out.append({"kind": "file", "name": name, "before": _there(xa), "after": _there(xb)})
        # and a file that one of them read and the other looked for and did not find: an
        # optional file that was there for one run only. Said where the record names what
        # was looked for in vain; one made before that was noted says nothing about it.
        for one, other, first in ((fa, fb, True), (fb, fa, False)):
            for name in sorted((set(one["state"]) & set(other.get("absent") or ())) - own):
                if checks_.a_state(one["state"][name]):
                    there, gone = _there(one["state"][name]), "not there"
                    out.append({"kind": "file", "name": name, "before": there if first else gone,
                                "after": gone if first else there})
    # A waiver is evidence against this particular basis, even when the two runs
    # excluded different outputs or the later call no longer reads the file.
    for basis, replay, reverse in ((a, b, False), (b, a, True)):
        if not basis.get("runId") or replay.get("scenarioBasis") != basis["runId"]:
            continue
        for change in replay.get("changedInputs") or ():
            if not isinstance(change, dict):
                continue
            kind = str(change.get("kind")).partition("-")[0]
            name = change.get("name")
            if not any(p["kind"] == kind and p["name"] == name for p in out):
                was, now = change.get("was"), change.get("now")
                out.append({"kind": kind, "name": name, "before": now if reverse else was,
                            "after": was if reverse else now})
    return out


def file_of(snapshot, node_id):
    """The file a step of a graph is in, or None."""
    for node in (snapshot or {}).get("nodes") or ():
        if node["id"] == node_id:
            spans = node.get("source") or []
            if spans and isinstance(spans[0], dict) and spans[0].get("file"):
                return spans[0]["file"]
            flow = next((f for f in snapshot.get("flows") or () if f.get("id") == node.get("flow")), None)
            return flow.get("file") if flow else None
    return None


def after_run(run_records, before, version, target_id=None, content=None, target_file=None, snapshot=None, root=None,
              *, item=None):
    """The run after the change that answers ``before``: (run or None, why not).

    A run of graph ``version`` and of the entry of ``before`` that somebody set up, started
    with the call of ``before``: a call that was written down as one, the same in both. One
    that ended well and reached the step is taken before one that did not, a later one
    before an earlier. The second value says what is wrong with the best there is:
    ``None`` (nothing), ``"failed"``, ``"imported"`` (it came into the store from a file and
    was not recorded here: it does not show that the code as it is ran), ``"other-input"``
    (the same call, and a file both runs read was not the same: it is not the run from
    before made again), "unproven" (the run cannot establish entry or a miss),
    ``"not-reached"``, ``"stale"`` (with ``content``, the digest of the source as it is: the
    run was recorded on other text, though the graph is the same, or does not say on which;
    see ``checks.freshness``), or ``"none"`` when no run of this graph was called that way.
    """
    key = _call_key(before)
    entry = (before.get("entry") or {}).get("key")
    found = [r for r in runs.for_requests(run_records)
             if key is not None and (r.get("link") or {}).get("graphVersion") == version
             and (r.get("entry") or {}).get("key") == entry
             and r.get("runId") != before.get("runId") and _call_key(r) == key]
    if not found:
        return None, "none"
    if item is not None and len(found) > 1:
        item["matches"] = len(found)
    found.sort(key=lambda r: r.get("startedAt") or r.get("importedAt") or "", reverse=True)

    read = {}    # a code file shared by several runs is read once

    def flaw(run):
        if run.get("status", "ok") != "ok":
            return "failed"
        if run.get("origin") == "import":
            return "imported"
        if started_differently(before, run):
            return "other-input"
        if target_id:
            missing = runs.EntryEvidence(run, snapshot).missing(target_id, target_file)
            if missing:
                return missing
        if root and checks_.code_moved(runs.code_of(run), root, read):
            return "stale"
        if run.get("sourceMoved") or (content and runs.content_of(run) != content):
            return "stale"
        return None

    for run in found:
        if flaw(run) is None:
            return run, None
    return found[0], flaw(found[0])


def _scenario_item(store, entry, sid, listed, damaged):
    from . import scenarios

    if listed is None:
        listed = scenarios.listing(store, entry)
    row = next((s for s in listed if s["id"] == sid and s["entry"] == entry), None)
    item = dict(kind="scenario", scenario=sid, title=sid, ok=False)
    if not row:
        if damaged is None:
            damaged = scenarios.damaged(store)
        broken = any(d["id"] == sid for d in damaged) or any(
            isinstance(s, dict) and s.get("id") == sid for s in scenarios.load(store)["scenarios"])
        item["state"] = "damaged" if broken else "removed"
        return item
    if row.get("historical"):
        item["historical"] = True
    item.update(state=row["state"], title=row["title"], ok=row["state"] == "ok",
                steps=len(row["mustReach"]), problems=row["readiness"]["problems"])
    last = row.get("lastRun")
    if last:
        item["run"] = last["runId"]
        for key in ("notKnown", "notReached", "sourceMoved", "changedInputs", "waived"):
            if last.get(key):
                item[key] = last[key]
    elif isinstance(row.get("basis"), dict) and isinstance(row["basis"].get("run"), str):
        try:
            basis = store.load_run(row["basis"]["run"])
        except FlowReviewError:
            pass
        else:
            if isinstance(basis, dict) and basis.get("origin") == "import":
                item["imported"] = True
    return item


def stand(store, rec, st, snapshot, run_records, rule_list=None, check_list=None,
          scenario_list=None, damaged=None):
    """Where the plan of a request stands. None when it has none.

    ``st`` is what ``changereq.state`` gave for it; ``rule_list`` and ``check_list`` are
    what ``rules.listing`` and ``checks.for_entry`` give for the entry, if the caller has
    them already.
    """
    plan = of(rec)
    if not plan:
        return None
    target = rec.get("target") or {}
    target_id = target.get("id") if target.get("type") == "node" else None
    version = snapshot.get("graphVersion") if snapshot else None
    # the source as it is does not analyse: the graph is the last one that did, and nobody
    # knows what a run of the program as it is would be a run of
    broken = bool((store.entries().get(rec["entry"]) or {}).get("lastError"))
    items = []
    lost = st.get("state") == "lost"
    items.append({"kind": "change", "ok": bool(st.get("changed")) and not lost,
                  "state": "lost" if lost else "changed" if st.get("changed") else st.get("state", "asked")})
    before = None
    if plan.get("beforeRun"):
        before = next((r for r in run_records if r.get("runId") == plan["beforeRun"]), None)
        if before is None:
            # Request evidence excludes check/rule replays and other entries.
            # A replacement of either kind exists, but is unfit.
            try:
                before = store.load_run(plan["beforeRun"])
            except FlowReviewError as exc:
                if exc.code != "run-missing":
                    raise
        item = {"kind": "before", "run": plan["beforeRun"], "ok": before is not None,
                "state": "kept" if before is not None else "missing"}
        if before is not None:
            problem = before_problem(rec, plan, before)
            if problem:
                item.update(ok=False, state="unfit", reason=problem)
            else:
                item["label"] = before.get("label", "")
                item["call"] = checks_.call_of(before)
        items.append(item)
        fit = item["ok"]
        item = {"kind": "after", "like": plan["beforeRun"], "ok": False}
        if not fit:
            item["state"] = "no-before"
        elif broken:
            item["state"] = "analysis-failed"
        elif not version or version == rec.get("graphVersion") or not items[0]["ok"]:
            # the graph is the one it was asked on, or the step asked about is as it was (or is
            # not found): there is no change to the step to record a run after yet
            item["state"] = "waiting"
        else:
            run, flaw = after_run(run_records, before, version, target_id,
                                  (snapshot.get("codeVersion") or {}).get("contentDigest"),
                                  file_of(snapshot, target_id), snapshot, store.root, item=item)
            item["state"] = flaw or "recorded"
            if run is not None:
                item["run"] = run["runId"]
                item["label"] = run.get("label", "")
            if flaw == "other-input":
                item["differs"] = started_differently(before, run)[:8]
            item["ok"] = run is not None and flaw is None
        items.append(item)
    separate = False
    ids = plan["scenarios"]
    if ids:
        from . import scenarios
        if scenario_list is None:
            scenario_list = scenarios.listing(store, rec["entry"])
        rows = {s["id"]: s for s in scenario_list if s["entry"] == rec["entry"]}
        for sid in ids:
            if plan.get("damagedChoices"):
                items.append(dict(kind="scenario", scenario=sid, title=sid, state="damaged", ok=False))
            else:
                items.append(_scenario_item(store, rec["entry"], sid, scenario_list, damaged))
        if before and fit and not plan.get("damagedChoices"):
            after = items[2]
            for sid in ids:
                row = rows.get(sid)
                if not row:
                    continue
                if (_call_key(before) == ordered_json(replayable(row, rec["entry"]))
                        and (before.get("cwd") or ".") == (row.get("cwd") or ".")):
                    after["replayScenario"] = sid
                    if not after.get("run"):
                        after["scenario"] = sid
                    elif run.get("scenario") in rows and run["scenario"] in ids:
                        after["scenario"] = run["scenario"]
                    separate = False
                    break
                separate = True
    if plan.get("rules"):
        known = {r["id"]: r for r in (rule_list if rule_list is not None
                                      else rules_.listing(store, rec["entry"]))}
        for rid in plan["rules"]:
            rule = known.get(rid)
            item = {"kind": "rule", "id": rid, "ok": bool(rule) and rule["state"] == "pass",
                    "state": rule["state"] if rule else "removed"}
            if rule:
                item["title"] = rule.get("statement") or rule.get("title") or rid
                item["node"] = rule.get("node")
                if rule.get("historical"):
                    item["historical"] = True
                last = rule.get("lastRun") or {}
                if last.get("reason") and rule["state"] not in ("pass", "stale", "not-run"):
                    item["reason"] = last["reason"]
            items.append(item)
    if plan.get("checks"):
        known = {c["id"]: c for c in (check_list if check_list is not None
                                      else checks_.for_entry(store, rec["entry"]))}
        for cid in plan["checks"]:
            check = known.get(cid)
            item = {"kind": "check", "id": cid, "ok": bool(check) and check["state"] == "pass",
                    "state": check["state"] if check else "removed"}
            if check:
                item["title"] = check.get("statement") or check.get("title") or cid
                item["node"] = check.get("node")
                if check.get("historical"):
                    item["historical"] = True
                last = check.get("lastRun") or {}
                if last.get("reason") and check["state"] not in ("pass", "stale", "not-run"):
                    item["reason"] = last["reason"]
            items.append(item)
    left = sum(1 for i in items if not i["ok"])
    return {"scenarios": ids, **({"scenario": plan["scenario"]} if plan.get("scenario") else {}),
            **{k: plan[k] for k in ("beforeScenario", "damagedChoices") if plan.get(k)},
            **({"separate": True} if separate else {}),
            "beforeRun": plan.get("beforeRun"), "rules": list(plan.get("rules") or ()),
            "checks": list(plan.get("checks") or ()), "by": plan.get("by"), "at": plan.get("at"),
            "items": items, "open": left, "settled": left == 0}


_RULE = {"pass": "holds", "fail": "DOES NOT HOLD", "not-reached": "the step was not reached",
         "unproven": "the run does not show whether the step was entered",
         "not-comparable": "not enough was recorded to say", "error": "a run failed",
         "stale": "not run since the code changed", "not-run": "not run yet",
         "removed": "it is no longer in the store"}
_CHECK = {"pass": "passes", "fail": "DOES NOT PASS", "not-reached": "the step was not reached",
          "unproven": "the run does not show whether the step was entered",
          "not-comparable": "not enough was recorded to say", "error": "the run failed",
          "stale": "not run since the code changed", "not-run": "not run yet",
          "removed": "it is no longer in the store"}
_AFTER = {"recorded": "recorded", "none": "not recorded yet", "failed": "the only such run failed",
          "imported": "the only such run came in from a file and was not recorded here, so it does not "
                      "show that the code as it is ran: record it",
          "other-input": "the only such run read other input than `%(like)s` did (%(differs)s)",
          "unproven": "the run does not show whether the step was entered",
          "not-reached": "such a run ended without reaching the step",
          "stale": "recorded on other source text than the files have now: record it again",
          "analysis-failed": "the source as it is does not analyse, so it is not known what a run of it would show",
          "waiting": "to be recorded once the step has changed",
          "no-before": "cannot be matched because the earlier run is missing or unusable"}
_CHANGE = {"changed": "it differs from when this was asked", "lost": "the step cannot be found in this graph",
           "nearby": "the function around it changed, the step itself did not"}


def text(found):
    """The plan and where it stands, for a person or an assistant to read. One line each."""
    if not found:
        return ""
    lines = []
    if found.get("damagedChoices"):
        lines.append("The saved scenario choices conflict or are invalid. Ask the person to revise the plan.")
    if found.get("beforeScenario"):
        lines.append("The comparison run came from scenario " + found["beforeScenario"] + ".")
    if found.get("separate"):
        lines.append("Two runs are needed. The call or starting folder differs." if len(found["scenarios"]) == 1 else
                     "The comparison needs a separate run. Its call or starting folder differs.")
    for item in found["items"]:
        mark = "[x]" if item["ok"] else "[ ]"
        kind = item["kind"]
        if kind == "change":
            lines.append("%s The step asked about changed: %s." % (
                mark, _CHANGE.get(item["state"], "not yet")))
        elif kind == "before":
            if item["ok"]:
                lines.append("%s A run from before the change: `%s`%s, called with %s." % (
                    mark, item["run"], " (%s)" % item["label"] if item.get("label") else "",
                    ordered_json(item["call"])))
            elif item["state"] == "unfit":
                lines.append("%s A run from before the change: `%s` can no longer be set against (%s)." % (
                    mark, item["run"], item.get("reason") or "it is not as it was when it was named"))
            else:
                lines.append("%s A run from before the change: `%s` is no longer in the store." % (mark, item["run"]))
        elif kind == "after":
            said = _AFTER.get(item["state"], item["state"])
            if item.get("matches", 1) > 1:
                said = said.replace("the only such run", "the latest matching run")
            if item["state"] == "other-input":
                said = said % {"like": item["like"], "differs": ", ".join(
                    "%s `%s`" % (d["kind"], d["name"]) for d in item.get("differs") or ())}
            lines.append("%s A run after the change, called as `%s` was: %s%s." % (
                mark, item["like"], said, " (`%s`)" % item["run"] if item.get("run") else ""))
        elif kind == "scenario":
            words = {"ok": "ended well and reached all required steps", "removed": "removed",
                     "damaged": "damaged", "not-run": "no local run yet", "stale": "not current",
                     "failed": "the run failed", "other-files": "the files were not as kept",
                     "waived": "changed inputs were allowed, though no difference was found",
                     "not-reached": "a required step was missed", "not-known": "entry not known"}
            title = " ".join(item["title"].splitlines()).replace(chr(96), "")
            lines.append("%s Scenario %s (%s): %s." % (mark, item["scenario"], title, words[item["state"]]))
            if not found.get("beforeRun"):
                lines.append("    No run from before fitted when this scenario was named.")
            if item.get("sourceMoved"):
                lines.append("    The source changed while this ran.")
            if item.get("imported"):
                lines.append("    The run was handed in from a file.")
            for problem in item.get("problems", []):
                lines.append("    Cannot run as kept: %s (%s)." % (problem["name"], problem["kind"]))
            if item["state"] == "not-known":
                for u in item["notKnown"]:
                    if u["why"] == "changed":
                        lines.append('    The statement changed (%s). Only the person can say "It is this step".'
                                     % u["label"])
                    elif u["why"] == "gone":
                        lines.append("    Step %s is absent from the graph of that run." % u["id"])
                    else:
                        lines.append("    The run does not show whether %s was entered." % u["label"])
        elif kind == "rule":
            lines.append("%s Rule `%s`%s: %s%s." % (
                mark, item["id"], " (%s)" % item["title"] if item.get("title") else "",
                _RULE.get(item["state"], item["state"]),
                " (" + item["reason"] + ")" if item.get("reason") else ""))
        elif kind == "check":
            lines.append("%s Check `%s`%s: %s%s." % (
                mark, item["id"], " (%s)" % item["title"] if item.get("title") else "",
                _CHECK.get(item["state"], item["state"]),
                " (" + item["reason"] + ")" if item.get("reason") else ""))
        if item.get("historical"):
            lines.append("    This result is historical because the run can no longer be opened.")
    lines.append("")
    lines.append("All of it is there." if found["settled"] else
                 "%d of %d still open." % (found["open"], len(found["items"])))
    return "\n".join(lines) + "\n"
