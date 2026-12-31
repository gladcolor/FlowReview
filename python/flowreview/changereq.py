"""Change requests: asking for a behaviour to change, on the graph.

The person who reviews a flow does not edit code. They say, on the step it is
about, what that step should do instead. That is a review record of kind
``request``. An assistant can be handed it: it edits the source in the normal
way and reports what it did. What happened is then read off the graph, not
taken on trust:

    asked      nobody has acted on it
    handed     given to an assistant
    reported   the assistant says it is done, and the step is as it was
    nearby     the function around the step changed; the step itself did not
    changed    the step changed after it was asked: implementation changed,
               behaviour not yet verified
    observed   changed, and a run of the current graph has observed the step
    accepted   a person closed it as done           (status ``resolved``)
    withdrawn  a person withdrew it                 (status ``superseded``)
    lost       the step cannot be found any more    (waiting to be re-associated)

Only a person accepts or withdraws a request. An assistant may propose one;
it stays a proposal until a person hands it on or closes it.
"""

from __future__ import annotations

from . import runs, scenarios
from .model import FlowReviewError, canonical_json, moved, now_iso, sha

OPEN_STATES = ("asked", "handed", "reported", "nearby", "changed", "observed", "lost")


def is_request(rec):
    return rec.get("kind") == "request"


def own_digest(snapshot, flow_id):
    """A digest of a function's own steps: it changes when the function's code does, and not
    when something it calls is edited."""
    steps = sorted((n["id"], n["digest"].get("code"), n["digest"].get("params"))
                   for n in snapshot["nodes"] if n.get("flow") == flow_id)
    return sha(canonical_json(steps), 16) if steps else None


def own_imports(snapshot, flow_id):
    """The same for what the names in the function's own steps are bound to."""
    steps = sorted((n["id"], n["digest"]["imports"]) for n in snapshot["nodes"]
                   if n.get("flow") == flow_id and n["digest"].get("imports"))
    return sha(canonical_json(steps), 16) if steps else ""


def scope_of(snapshot, node):
    """The function a step is in, and what that function looked like when the request was made."""
    flows = {f["id"]: f for f in snapshot.get("flows", [])}
    flow = flows.get(node.get("flow"))
    if not flow:
        return None
    return {"flow": flow["id"], "name": flow.get("qualname") or flow.get("name") or flow.get("key"),
            "flowDigest": own_digest(snapshot, flow["id"]),
            "flowImports": own_imports(snapshot, flow["id"])}


def _get(records, review_id):
    for rec in records:
        if rec["id"] == review_id:
            if not is_request(rec):
                raise FlowReviewError("request-invalid", "`%s` is a %s, not a change request"
                                      % (review_id, rec["kind"]))
            return rec
    raise FlowReviewError("review-missing", "no change request `%s`" % review_id)


def handoff(store, review_id, to, by, human=False, task=None):
    """Note that a person gave the request to an assistant. Only the extension does this.

    Several ids (a list, or separated by commas) were handed on together, as one task. The
    files of the project are noted with it (``files.py``): what the graph does not show of a
    change, a data file edited or output left behind, is read off that note afterwards.
    Returns the record, or the records when there are several.
    """
    if not (human and str(by).startswith("human:")):
        raise FlowReviewError("human-required",
                              "a request is handed to an assistant by a person, from the extension")
    if not (to or "").strip():
        raise FlowReviewError("request-invalid", "say which assistant it was handed to")
    ids = review_id if isinstance(review_id, (list, tuple)) else str(review_id or "").split(",")
    ids = list(dict.fromkeys(i.strip() for i in ids if i and i.strip()))
    if not ids:
        raise FlowReviewError("request-invalid", "pass the id of the request")
    _get_all(store.load_reviews(), ids)   # refuse before walking the project
    from . import files
    # the walk can take a while, and a report may come in meanwhile: the records are read
    # after it, and nobody else writes them until this is written
    try:
        note = files.take(store.root, store.dir)
        manifest = files.save(store, note)
    except OSError:
        note = manifest = None  # the handoff happened all the same
    with store.reviews_locked():
        records = store.load_reviews()
        found = _get_all(records, ids)
        now = now_iso()
        for rec in found:
            item = {"at": now, "to": to.strip(), "by": by}
            if task:
                item["task"] = str(task).replace("\\", "/")
            if manifest:
                item["files"] = manifest
                item["filesAt"] = note["takenAt"]   # this handoff's moment: the stored note may be older
            rec.setdefault("request", {}).setdefault("handoffs", []).append(item)
            rec["history"].append({"at": now, "by": by, "action": "handed", "to": to.strip()})
            rec["updatedAt"] = now
        store.save_reviews(records)
    return found[0] if len(found) == 1 else found


def _get_all(records, ids):
    return [_get(records, rid) for rid in ids]


def report(store, review_id, author, content, human=False):
    """What whoever worked on the request says was done. It proves nothing: the graph does."""
    if not isinstance(author, str) or author.split(":", 1)[0] not in ("human", "ai") or ":" not in author:
        raise FlowReviewError("author-invalid", "author must look like `human:<name>` or `ai:<name>`")
    if author.startswith("human:") and not human:
        raise FlowReviewError("human-required",
                              "records authored as `human:` can only be written from the extension UI")
    if not (content or "").strip():
        raise FlowReviewError("request-invalid", "the report is empty")
    with store.reviews_locked():
        records = store.load_reviews()
        rec = _get(records, review_id)
        now = now_iso()
        current = (store.entries().get(rec["entry"]) or {}).get("current")
        rec.setdefault("request", {}).setdefault("reports", []).append(
            {"at": now, "by": author, "content": content.strip(), "graphVersion": current})
        rec["history"].append({"at": now, "by": author, "action": "reported"})
        rec["updatedAt"] = now
        store.save_reviews(records)
    return rec


def _held(snapshot, old, nid):
    """What a step holds: what is inside it and, where it calls a function of the project,
    what is inside that. In either graph, since a step that is gone was held too."""
    out = set()
    for snap in (snapshot, old):
        nodes = {n["id"]: n for n in snap["nodes"]}
        callees = {}
        for edge in snap["edges"]:
            if edge["kind"] == "call":
                callees.setdefault(edge["from"], []).append(edge["to"])
        todo, seen = [nid], set()
        while todo:
            cur = todo.pop()
            if cur in seen or cur not in nodes:
                continue
            seen.add(cur)
            todo += list(nodes[cur].get("children") or ()) + callees.get(cur, [])
        out |= seen
    out.discard(nid)
    return out


def _not_as_asked(other, now):
    """Is the step another request is about, or something it holds, no longer what it was
    when that request was made?"""
    node = now.get(other["target"]["id"])
    if node is None:
        return True
    anchor, digest = other.get("anchor") or {}, node["digest"]
    return any(anchor.get(key, digest.get(name)) != digest.get(name)
               for key, name in (("codeDigest", "code"), ("paramsDigest", "params"), ("implDigest", "impl"))) \
        or moved(anchor, digest, "imports") or moved(anchor, digest, "importsAll")


def _closed_at(rec):
    """When a person last closed a request (accepted it), from its history."""
    at = ""
    for item in rec.get("history") or ():
        if item.get("action") == "status" and item.get("to") in ("resolved", "superseded"):
            at = item.get("at") or at
    return at or rec.get("updatedAt") or ""


def shares(rec, records, snapshot, old, edited):
    """Whose change each edited step is, when other requests changed steps between the same
    two graphs: (this request's steps, {other request id: its steps}, the other requests).

    A step belongs to the requests that are about it; if there is none, to those whose
    step holds it. What belongs to nobody stays with the change as a whole.
    """
    now = {n["id"]: n for n in snapshot["nodes"]}
    current = snapshot.get("graphVersion")
    about, holds, known = {}, {}, {}
    for other in records or ():
        target = other.get("target") or {}
        if other.get("kind") != "request" or other.get("entry") != rec.get("entry"):
            continue
        if target.get("type") != "node" or other.get("status") == "superseded":
            continue
        if other["id"] != rec["id"] and (other.get("graphVersion") == current or not _not_as_asked(other, now)):
            continue  # asked on what is there now, or nothing under it has changed: not made yet
        if other["id"] != rec["id"] and other.get("status") != "open" and _closed_at(other) <= rec.get("createdAt", ""):
            continue  # closed before this one was asked: whatever was made for it is not between these two graphs
        known[other["id"]] = other
        about.setdefault(target["id"], []).append(other["id"])
        for nid in _held(snapshot, old, target["id"]):
            holds.setdefault(nid, []).append(other["id"])
    mine, theirs = set(), {}
    for nid in edited:
        owners = about.get(nid) or holds.get(nid) or ()
        if rec["id"] in owners:
            mine.add(nid)
        for oid in owners:
            if oid != rec["id"]:
                theirs.setdefault(oid, set()).add(nid)   # theirs too, when both are about it
    return mine, theirs, [known[oid] for oid in known if oid in theirs]


def since_asked(rec, snapshot, load, cache=None, records=None):
    """Every step that differs between the graph a request was made on and ``snapshot``.

    This is what "and nothing else" is judged by. ``load`` returns a stored snapshot by its
    version. None when there is nothing to compare (same graph, another entry's graph, or
    the old one is no longer in the store). With ``records`` (the review records), a step
    that another request asked to change says so (``by``), and the request's own are marked.
    """
    then = rec.get("graphVersion")
    if not load or not then or snapshot is None or then == snapshot.get("graphVersion"):
        return None
    if (snapshot.get("entry") or {}).get("key") != rec.get("entry"):
        return None
    cache = cache if cache is not None else {}
    if then not in cache:
        from . import diffing
        old = load(then)
        cache[then] = (diffing.diff_snapshots(old, snapshot), old) if old is not None else None
    if cache[then] is None:
        return None
    diff, old = cache[then]
    steps = []
    for nid, item in diff["nodes"].items():
        if item["status"] not in ("changed", "added", "removed"):
            continue
        b = item.get("after") or item.get("before")
        steps.append({"id": nid, "status": item["status"], "label": b["label"], "file": b["file"],
                      "line": b["line"], "reasons": item.get("reasons") or []})
    steps.sort(key=lambda s: (s["file"] or "", s["line"] or 0, s["id"]))
    out = {"from": then, "to": snapshot["graphVersion"], "steps": steps[:40],
           "more": max(0, len(steps) - 40)}
    if out["more"]:
        out["_rest"] = steps[40:]   # counted by mark_reached, which takes it out again: never shown
    if records and steps:
        # several requests made on one graph: whose change each step is
        mine, theirs, others = shares(rec, records, snapshot, old, {s["id"]: s["status"] for s in steps})
        for step in steps:
            by = sorted(oid for oid, ids in theirs.items() if step["id"] in ids)
            if by:
                step["by"] = by
            if step["id"] in mine:
                step["own"] = True   # with ``by``: the step is both requests'
        if others:
            out["others"] = [{"id": o["id"], "label": (o.get("target") or {}).get("label") or o["target"]["id"],
                              "content": " ".join(o["content"].split())[:160]} for o in others]
    return out


def state(rec, snapshot=None, observed=None, since=None, ran=None, failed=None):
    """Where a request stands, from the record, the graph and the runs of that graph.

    ``observed`` maps node id -> ids of the runs of this graph version that observed it.
    ``since`` is what :func:`since_asked` found, if it was asked for. ``ran`` says which
    runs could have seen the step and did not: the ids of runs of this graph that ended
    well, or their entry evidence from query.request_evidence.
    ``failed`` are the ids of the runs that did not end well.
    """
    req = rec.get("request") or {}
    out = {"state": "asked", "changed": False, "nearby": False, "observedIn": []}
    if since:
        out["since"] = since
    if req.get("handoffs"):
        out["handoff"] = req["handoffs"][-1]
        # what is on disk is compared with how it was when the request was first handed on
        first = next((h for h in req["handoffs"] if h.get("files")), None)
        if first:
            out["manifest"] = first["files"]
            if first.get("filesAt"):
                out["manifestAt"] = first["filesAt"]
    if req.get("reports"):
        out["report"] = req["reports"][-1]
    if rec["status"] == "resolved":
        out["state"] = "accepted"
        return out
    if rec["status"] == "superseded":
        out["state"] = "withdrawn"
        return out
    target = rec["target"]
    link = rec.get("link") or {}
    anchor = rec.get("anchor") or {}
    changed = bool(link.get("targetChanged") or link.get("innerChanged"))
    lost = link.get("state", "attached") != "attached"
    nearby = False
    node = None
    if target["type"] == "node" and snapshot is not None:
        nodes = {n["id"]: n for n in snapshot["nodes"]}
        node = nodes.get(target["id"])
        if node is not None:
            lost = False
            digest = node["digest"]
            changed = (anchor.get("codeDigest") != digest.get("code")
                       or anchor.get("paramsDigest", digest.get("params")) != digest.get("params")
                       or anchor.get("implDigest", digest.get("impl")) != digest.get("impl")
                       or moved(anchor, digest, "imports")
                       or moved(anchor, digest, "importsAll"))
            scope = req.get("scope") or {}
            if scope.get("flowDigest") and not changed:
                now = own_digest(snapshot, scope.get("flow"))
                nearby = now is not None and now != scope["flowDigest"]
                if not nearby and "flowImports" in scope:
                    nearby = own_imports(snapshot, scope.get("flow")) != scope["flowImports"]
        elif rec.get("graphVersion") != snapshot.get("graphVersion") and link.get("state", "attached") == "attached":
            lost = True  # this graph does not hold the step, and nothing has said where it went
    elif target["type"] == "graph" and snapshot is not None:
        changed = snapshot.get("graphVersion") != rec.get("graphVersion")
    out["changed"] = bool(changed)
    out["nearby"] = bool(nearby)
    if lost:
        out["state"] = "lost"
    elif changed:
        seen = list((observed or {}).get(target.get("id"), [])) if target["type"] == "node" else []
        out["observedIn"] = seen
        out["state"] = "observed" if seen else "changed"
        bad = [rid for rid in seen if rid in (failed or ())]
        if bad:
            # the step ran, and the run did not end well: seen, but not seen to work
            out["observedFailed"] = bad
            if len(bad) == len(seen):
                out["onlyInFailedRuns"] = True
        if not seen and target["type"] == "node" and ran:
            if isinstance(ran, dict):
                for rid, evidence in ran.items():
                    key = "notReachedIn" if evidence.missing(target["id"]) == "not-reached" else "unprovenIn"
                    out.setdefault(key, []).append(rid)
            else:
                out["unprovenIn"] = list(ran)
    elif nearby:
        out["state"] = "nearby"
    elif req.get("reports"):
        out["state"] = "reported"
    elif req.get("handoffs"):
        out["state"] = "handed"
    return out


# the states in which whoever was handed a request has done something
ACTED = ("reported", "nearby", "changed", "observed", "lost")


def mark_reached(since, observed, traced=None):
    """Say of each step that differs whether a run of this graph reached it.

    A request is ``observed`` when a run saw the step it is about. A branch added for it
    that no run took has not been seen to do anything: its steps say so (``reached`` false),
    and ``unreached`` counts those that are this request's own or nobody's, over every step
    that differs and not only those listed. A miss across runs requires each to show it.
    """
    if not since:
        return since
    rest = since.pop("_rest", [])
    if not observed and not traced:
        return since
    count = 0
    for step in since["steps"] + rest:
        if step["status"] == "removed":
            continue
        if (observed or {}).get(step["id"]):
            step["reached"] = True
        elif traced and all(e.missing(step["id"]) == "not-reached" for e in traced.values()):
            step["reached"] = False
            if step.get("own") or not step.get("by"):
                count += 1
    since["unreached"] = count
    return since


def states(records, snapshot, observed, load=None, ran=None, effect=None, disk=None, traced=None,
           failed=None, plan=None):
    """State of every request among ``records``, by record id.

    With ``load`` (a stored snapshot by version), each open request also says which steps
    differ from the graph it was made on; with ``effect`` (a request -> what two runs show,
    see ``effect.py``), also what that did to the values; with ``disk`` (the id of a note of
    the project's files -> what differs from it now, see ``files.py``), also which files
    changed beside the steps since the request was handed on; with ``plan`` (a request and
    its state -> where what the person said would settle it stands, see ``plan.py``), that.
    """
    cache = {}
    out = {}
    for rec in records:
        if not is_request(rec):
            continue
        since = since_asked(rec, snapshot, load, cache, records) if rec["status"] == "open" else None
        mark_reached(since, observed, traced)
        st = state(rec, snapshot, observed, since, traced if traced is not None else ran, failed)
        if effect and since and since["steps"] and (st["changed"] or st["nearby"] or st["state"] == "lost"):
            # the step asked about, or the function around it, is not as it was: what did that do?
            found = effect(rec)
            if found:
                st["effect"] = found
        if disk and st.get("manifest") and st["state"] in ACTED:
            found = disk(st["manifest"], st.get("manifestAt"))
            if found:
                st["files"] = found
        if plan and rec["status"] == "open":
            found = plan(rec, st)
            if found:
                st["plan"] = found
        out[rec["id"]] = st
    return out


def own_plan(store, rec, shown=None):
    """Where the plan of a request stands on the current graph of its own entry.

    For a view that is not that graph (``shown``: an earlier version, or the graph of
    another entry that holds the step too): the plan is about the program as it is, and the
    runs, rules and checks it names are those of the entry it was asked in. ``of`` in the
    result says which graph it was read off.
    """
    from . import plan as plans, query  # late: query imports this module
    key = rec["entry"]
    if not plans.of(rec) or key not in store.entries():
        return None
    snapshot = store.current_snapshot(key)
    if not snapshot:
        return None
    mine = runs.for_requests(query._runs_for_entry(store, key))
    seen = query.observed_by_node(mine, snapshot["graphVersion"], snapshot)
    st = state(rec, snapshot, seen, failed={r["runId"] for r in mine if r.get("status", "ok") != "ok"})
    found = plans.stand(store, rec, st, snapshot, mine)
    if found and shown != snapshot["graphVersion"]:
        found["of"] = {"entry": key, "graphVersion": snapshot["graphVersion"]}
    return found


def listing(store, entry_key=None, open_only=False):
    """Requests with where each stands: the work that is asked for, for a person or an assistant."""
    from . import plan as plans, query  # late: query imports this module
    out = []
    cache = {}
    for rec in store.load_reviews():
        if not is_request(rec) or (entry_key and rec["entry"] != entry_key):
            continue
        key = rec["entry"]
        if key not in cache:
            snapshot = store.current_snapshot(key) if key in store.entries() else None
            # what a request is seen in: not a check or a rule run again (runs.for_requests)
            mine = runs.for_requests(query._runs_for_entry(store, key))
            seen, traced = query.request_evidence(mine, snapshot) if snapshot else ({}, {})
            cache[key] = (snapshot, seen, traced, {r["runId"] for r in mine if r.get("status", "ok") != "ok"}, mine)
        snapshot, seen, traced, failed, mine = cache[key]
        st = state(rec, snapshot, seen, ran=traced, failed=failed)
        if open_only and st["state"] not in OPEN_STATES:
            continue
        planned = plans.stand(store, rec, st, snapshot, mine) if rec["status"] == "open" and snapshot else None
        out.append({"id": rec["id"], "entry": key, "target": rec["target"], "content": rec["content"],
                    "author": rec["author"], "createdAt": rec["createdAt"], "status": rec["status"],
                    "proposed": bool(rec.get("proposed")), "graphVersion": rec["graphVersion"],
                    "currentGraph": snapshot["graphVersion"] if snapshot else None,
                    "state": st["state"], "changed": st["changed"], "observedIn": st["observedIn"],
                    **{k: st[k] for k in ("notReachedIn", "unprovenIn") if k in st},
                    # the runs among those that did not end well: the step was seen, not seen to work
                    "observedFailed": st.get("observedFailed", []),
                    "onlyInFailedRuns": st.get("onlyInFailedRuns", False),
                    "handoff": st.get("handoff"), "report": st.get("report"),
                    # what the person said would settle it, and how much of that is there
                    "plan": planned,
                    # the function the step is in: two requests in one function are made in one pass or collide
                    "scope": (rec.get("request") or {}).get("scope")})
    return out


def beside(records, rec):
    """Other open requests on steps of the function ``rec`` is about: what else is asked for there."""
    scope = (rec.get("request") or {}).get("scope") or {}
    if not scope.get("flow"):
        return []
    out = []
    for other in records:
        if other["id"] == rec["id"] or not is_request(other) or other["status"] != "open":
            continue
        if other.get("entry") != rec.get("entry"):
            continue
        if ((other.get("request") or {}).get("scope") or {}).get("flow") == scope["flow"]:
            out.append(other)
    return out


def _line(node):
    src = node["source"][0]
    return "%s:%s" % (src["file"], src["line"]) + ("-%s" % src["endLine"] if src.get("endLine", src["line"]) > src["line"] else "")


def _ways_to_run(items):
    if not items:
        return []
    return ["", "## Ways to run this flow that a person kept", "",
            "\n\n".join(scenarios.text(item, task=True) for item in items)]


def brief(store, review_id, together=()):
    """Everything an assistant needs to act on a request, as data and as text.

    The text names the step, where it is, what goes into it and out of it, and
    what a person has settled around it: the things the change must not break.
    ``together`` are the ids of the requests handed on in the same task.
    """
    from . import effect as effects, files, plan as plans, query, reviews
    records = store.load_reviews()
    rec = _get(records, review_id)
    key = rec["entry"]
    snapshot = store.current_snapshot(key)
    mine = runs.for_requests(query._runs_for_entry(store, key))
    seen, traced = query.request_evidence(mine, snapshot)
    st = state(rec, snapshot, seen,
               mark_reached(since_asked(rec, snapshot, store.load_snapshot, records=records), seen, traced),
               traced, {r["runId"] for r in mine if r.get("status", "ok") != "ok"})
    if st.get("since") and st["since"]["steps"]:
        found = effects.for_request(store, rec, snapshot, mine, records=records)
        if found:
            st["effect"] = found
    if st.get("manifest") and st["state"] in ACTED:
        found = files.differ(store.root, store.dir, files.load(store, st["manifest"]),
                             [f["path"] for f in snapshot.get("files") or ()], store.list_runs(),
                             since=st.get("manifestAt"))
        if found:
            st["files"] = found
    recipes = scenarios.listing(store, key)
    planned = plans.stand(store, rec, st, snapshot, mine, scenario_list=recipes) if rec["status"] == "open" else None
    if planned:
        st["plan"] = planned
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    target = rec["target"]
    node = nodes.get(target["id"]) if target["type"] == "node" else None
    version = snapshot["graphVersion"]
    lines = ["## The change that is asked for", ""]
    lines += ["> " + ln for ln in rec["content"].splitlines()]
    lines += ["", "Asked by %s on %s. Request `%s`, cite it as [[fr:review:%s]]." % (
        rec["author"], rec["createdAt"][:10], rec["id"], rec["id"])]
    if rec.get("proposed"):
        lines.append("It was proposed by an assistant; a person passed it on to you.")
    data = {"request": rec, "state": st, "entry": key, "graphVersion": version}
    around = set()
    if node is not None:
        scope = scope_of(snapshot, node) or {}
        lines += ["", "## Where", "",
                  "Step [[fr:node:%s@%s]] `%s`%s" % (node["id"], version, node["label"],
                                                      ": " + node["title"] if node.get("title") else ""),
                  "`%s`%s, entry `%s`." % (_line(node), " in `%s`" % scope["name"] if scope.get("name") else "", key),
                  "", "```python", node.get("code") or "", "```", ""]
        if node.get("reads"):
            lines.append("Reads: " + ", ".join(node["reads"]))
        writes = list(dict.fromkeys((node.get("writes") or []) + (node.get("mutates") or [])))
        if writes:
            lines.append("Writes or changes: " + ", ".join(writes))
        near = query.neighbors(snapshot, node["id"], kind="data", depth=1)
        for title, side in (("Its values come from", "upstream"), ("Its results go to", "downstream")):
            items = near.get(side) or []
            if items:
                lines += ["", title + ":"]
                for item in items[:12]:
                    around.add(item["id"])
                    lines.append("- [[fr:node:%s@%s]] `%s` (%s:%s)%s" % (
                        item["id"], version, item["label"], item["file"], item["line"],
                        ", carrying " + ", ".join(item["vars"]) if item.get("vars") else ""))
        data["node"] = query.brief(node)
        data["neighbors"] = near
        if st["changed"]:
            lines += ["", "The step has already changed since this was asked. When it was asked it read:", "",
                      "```python", (rec.get("anchor") or {}).get("code") or "", "```"]
        # the step, what holds it, and what it exchanges values with
        around.add(node["id"])
        parent = node.get("parent")
        while parent and parent in nodes:
            around.add(parent)
            parent = nodes[parent].get("parent")
    settled, open_items = [], []
    for other in reviews.list_reviews(store):
        if other["id"] == rec["id"] or other["target"]["type"] != "node" or other["target"]["id"] not in around:
            continue
        if other["status"] == "confirmed":
            settled.append(other)
        elif other["status"] == "open" and not is_request(other):
            open_items.append(other)
    if settled:
        lines += ["", "## Settled by a person around this step: the change must keep to it", ""]
        for other in settled:
            lines.append("- %s on `%s`, confirmed by %s: %s [[fr:review:%s]]" % (
                other["kind"], other["target"].get("label", other["target"]["id"]),
                other.get("confirmedBy", other["author"]), " ".join(other["content"].split()), other["id"]))
    if open_items:
        lines += ["", "## Open questions and findings around it, for what they are worth", ""]
        for other in open_items[:10]:
            lines.append("- %s by %s on `%s`: %s" % (
                other["kind"], other["author"], other["target"].get("label", other["target"]["id"]),
                " ".join(other["content"].split())[:400]))
    others = beside(records, rec)
    if others:
        # two changes in one function: the one who makes this one has to know about the other
        lines += ["", "## Also asked for in this function", ""]
        for other in others:
            mine = other["id"] in together
            lines.append("- `%s` on `%s`: %s (%s)" % (
                other["id"], other["target"].get("label", other["target"]["id"]),
                " ".join(other["content"].split())[:300],
                "part of this task" if mine else
                "handed to %s, not part of this task" % other["request"]["handoffs"][-1]["to"]
                if (other.get("request") or {}).get("handoffs") else "not part of this task"))
        if any(o["id"] not in together for o in others):
            lines.append("")
            lines.append("Leave the steps of the requests that are not part of this task as they are, unless "
                         "this change cannot be made without touching them; then say so in your report.")
    data["beside"] = [o["id"] for o in others]
    if st.get("unprovenIn"):
        lines += ["", "The record does not show whether the step was entered in " + ", ".join(st["unprovenIn"])]
    if st.get("since"):
        lines += ["", "## What differs now from the graph this was asked on", ""]
        for item in st["since"]["steps"]:
            lines.append("- %s: `%s` (%s:%s)%s%s" % (
                item["status"], item["label"], item["file"], item["line"],
                ", the step this is about" if item["id"] == target.get("id") else
                ", for request %s" % ", ".join("`%s`" % i for i in item["by"]) if item.get("by") else "",
                ", not reached by any run of this graph" if item.get("reached") is False else ""))
        if st["since"]["more"]:
            lines.append("- and %d more" % st["since"]["more"])
    if st.get("effect") and not st["effect"].get("missing"):
        lines += ["", "## What that did to the values, in two recorded runs", ""]
        lines += effects.text(st["effect"]).splitlines()
    if st.get("files"):
        lines += ["", "## Files that differ on disk since this was handed on, beside the steps", ""]
        lines += files.text(st["files"]).splitlines()
        if st["files"].get("open"):
            lines.append("The person is shown this list. Remove what was made on the way and is not needed "
                         "(a scratch script, an output folder), and say in the report what stays and why.")
    if planned:
        # what the person will look at to decide whether this is done: said so that the one who
        # makes the change and the one who judges it mean the same
        lines += ["", "## What the person said will settle this request", "",
                  "Said by %s on %s. It is what they will look at before they accept; where each stands now:"
                  % (planned.get("by") or "the person", (planned.get("at") or "")[:10]), ""]
        lines += plans.text(planned).splitlines()
        named = next((i for i in planned["items"] if i["kind"] == "before"), None)
        for scenario in (i for i in planned["items"] if i["kind"] == "scenario"):
            if scenario["state"] in ("removed", "damaged"):
                lines += ["", "The named scenario is unavailable. Leave the choice to the person."]
            else:
                supplies = " and the comparison pair" if any(
                    i["kind"] == "after" and i.get("replayScenario") == scenario["scenario"] for i in planned["items"]) else ""
                lines += ["", "Scenario item %s%s: `flowreview_record.py --scenario %s`."
                          % (scenario["scenario"], supplies, scenario["scenario"]),
                          "Report any refusal. Only the person can identify an edited step."]
        if named and named["ok"] and (not planned["scenarios"] or planned.get("separate")):
            rid = planned["beforeRun"]
            lines += ["", "The run after the change is made by recording the entry again with the call of `%s` "
                          "(`flowreview_record.py --like%s%s`, see the rules of this task). The person sets the "
                          "two runs side by side." % (rid, "=" if rid.startswith("-") else " ", rid)]
        elif named and not named["ok"]:
            # nothing to make a run like: say so, and leave it to the person to name another
            lines += ["", "The run the person named as the one from before cannot be used as it is, so no run "
                          "can be made like it. Make the change, say so in the report, and leave the run to "
                          "the person: they name another one."]
    data["plan"] = planned
    data["scenarios"] = recipes
    if len(together) < 2:
        lines += _ways_to_run(data["scenarios"])
    # what the person said must hold between two calls of this flow: the change is not done
    # while one of them fails, and each can be run
    from . import rules as rules_
    held = rules_.listing(store, key)
    if held:
        words = {"pass": "holds", "fail": "DOES NOT HOLD", "not-reached": "the step was not reached",
                 "unproven": "the run does not show whether the step was entered",
                 "not-comparable": "not enough was recorded to say", "error": "a run failed",
                 "stale": "not run since the code changed", "not-run": "not run yet"}
        lines += ["", "## Rules a person stated about this flow: each must hold when you are done", ""]
        for rule in held:
            last = rule.get("lastRun") or {}
            calls = "; ".join("%s: %s in A, %s in B" % (d["name"], canonical_json(d["a"]), canonical_json(d["b"]))
                              for d in rule.get("differs") or ())
            lines.append("- `%s`%s%s: %s" % (rule["id"], " (made for this request)"
                                             if (rule.get("basis") or {}).get("request") == rec["id"] else "",
                                             " (part of what settles this request)"
                                             if planned and rule["id"] in planned["rules"] else "",
                                             rule["statement"] or rule["title"]))
            lines.append("  Step `%s` (%s:%s) must record %s%s between two calls of the entry that differ in %s."
                         % (rule["node"]["label"], rule["node"]["file"], rule["node"]["line"],
                            "the same" if rule["expect"] == "same" else "something else",
                            " in " + ", ".join("`%s`" % n for n in rule["outputs"]) if rule.get("outputs") else "",
                            calls or "how they are started"))
            lines.append("  Now: %s%s." % (words.get(rule["state"], rule["state"]),
                                           " (" + last["reason"] + ")" if last.get("reason")
                                           and rule["state"] not in ("pass", "stale", "not-run") else ""))
            if rule.get("historical"):
                lines.append("  This result is historical because a run can no longer be opened.")
        lines += ["", "`<query> rule list --entry \"%s\"` gives them again, with what the last run of each showed." % key]
    data["rules"] = [{"id": r["id"], "state": r["state"],
                      **({"historical": True} if r.get("historical") else {})} for r in held]
    base = (store.entries().get(key) or {}).get("baseline")
    lines += ["", "## How it will be checked", "",
              "After the source changes the flow is read again. The person sees the step as "
              "\"implementation changed, behaviour not yet verified\" until a run of the new version "
              "has observed it" + (", and every difference from the baseline %s they confirmed." % base["graphVersion"]
                                   if base else ". No baseline has been confirmed for this entry."),
              "So change what the request needs and nothing else: every other difference is a question you will be asked."]
    data["settled"] = [r["id"] for r in settled]
    data["text"] = "\n".join(lines) + "\n"
    return data


def briefs(store, review_ids):
    """Several requests as one task: each with everything ``brief`` gives, under a heading of its own.

    A person who has gone through a flow and left three requests hands them on together.
    Requests in one function are put next to each other, so that it is edited in one pass.
    """
    ids = list(dict.fromkeys(i for i in review_ids if i))
    if not ids:
        raise FlowReviewError("request-invalid", "pass the id of a request")
    items = [brief(store, rid, together=ids) for rid in ids]
    for item in items:
        if item["request"]["status"] != "open":
            raise FlowReviewError("request-invalid", "request `%s` is closed: reopen it before handing it on"
                                  % item["request"]["id"])

    def place(item):
        scope = (item["request"].get("request") or {}).get("scope") or {}
        return (item["entry"], scope.get("name") or "", ids.index(item["request"]["id"]))

    items.sort(key=place)
    supplied = set()
    if len(items) == 1:
        return dict(items[0], requests=[items[0]["request"]], entries=[items[0]["entry"]], ids=ids)
    lines = ["## %d changes are asked for" % len(items), "",
             "They were handed to you together. Make each of them, and report on each under its own id.",
             "Where two are about the same function they follow each other below: make them in one pass over it.", ""]
    for n, item in enumerate(items, 1):
        rec = item["request"]
        lines.append("## Change %d of %d: request `%s`" % (n, len(items), rec["id"]))
        lines.append("")
        fenced = False
        for line in item["text"].rstrip("\n").splitlines():
            if line.startswith("```"):
                fenced = not fenced
            if not fenced and line.startswith("Scenario item ") and ": `flowreview_record.py --scenario " in line:
                label, _, command = line.partition(": `flowreview_record.py --scenario ")
                if command in supplied:
                    line = label + " uses the same scenario run as above."
                supplied.add(command)
            # its sections go one level down, under the heading of the change (not inside quoted code)
            lines.append("#" + line if line.startswith("## ") and not fenced else line)
        lines.append("")
    saved = list({s["id"]: s for item in items for s in item["scenarios"]}.values())
    lines += _ways_to_run(saved)
    return {"requests": [i["request"] for i in items], "states": {i["request"]["id"]: i["state"] for i in items},
            "scenarios": saved,
            "rules": list({r["id"]: r for i in items for r in i.get("rules") or ()}.values()),
            # what settles each: the runs to make again, the rules and the checks the plans name
            "plans": {i["request"]["id"]: i["plan"] for i in items if i.get("plan")},
            "entries": list(dict.fromkeys(i["entry"] for i in items)), "entry": items[0]["entry"],
            "ids": [i["request"]["id"] for i in items], "text": "\n".join(lines) + "\n",
            # for one that reads `request`, as with a single request: the first
            "request": items[0]["request"], "state": items[0]["state"]}
