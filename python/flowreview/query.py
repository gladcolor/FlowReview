"""Read-side queries shared by the canvas and by AI assistants.

Everything here answers from the store. Where evidence is absent the answer
says so explicitly instead of leaving a gap that could be read as "fine".
"""

from __future__ import annotations

import os
from copy import copy
from functools import lru_cache

from . import changereq, checks, diffing, effect, files, reviews, rules, runs, scenarios
from . import plan as plans
from .codeversion import describe
from .model import FlowReviewError


def node_map(snapshot):
    return {n["id"]: n for n in snapshot["nodes"]}


def get_node(snapshot, node_id):
    for node in snapshot["nodes"]:
        if node["id"] == node_id:
            return node
    raise FlowReviewError("node-missing", "node %s is not in graph %s"
                          % (node_id, snapshot["graphVersion"]),
                          graphVersion=snapshot["graphVersion"])


def brief(node):
    src = node["source"][0]
    out = {"id": node["id"], "kind": node["kind"], "label": node["label"],
           "file": src["file"], "line": src["line"], "endLine": src["endLine"]}
    if node.get("title"):
        out["title"] = node["title"]
    if node["certainty"] != "static":
        out["certainty"] = node["certainty"]
    return out


def outline(snapshot, flow_id=None, max_depth=None):
    """Nested step tree of one flow (default: the entry flow)."""
    nodes = node_map(snapshot)
    flows = {f["id"]: f for f in snapshot["flows"]}
    flow_id = flow_id or snapshot["entry"]["flow"]
    if flow_id not in flows:
        matches = [f for f in snapshot["flows"]
                   if f["key"] == flow_id or f["qualname"] == flow_id or f["name"] == flow_id]
        if len(matches) != 1:
            raise FlowReviewError("flow-missing", "no flow `%s` in graph %s"
                                  % (flow_id, snapshot["graphVersion"]))
        flow_id = matches[0]["id"]

    def walk(nid, depth):
        node = nodes[nid]
        item = brief(node)
        if node["writes"]:
            item["writes"] = node["writes"]
        if node["flags"]:
            item["flags"] = node["flags"]
        calls = [c["flow"] for c in node["calls"] if c.get("flow")]
        if calls:
            item["callsFlows"] = sorted(set(calls))
        kids = node.get("children") or []
        if kids and (max_depth is None or depth < max_depth):
            item["children"] = [walk(k, depth + 1) for k in kids]
        elif kids:
            item["childCount"] = len(kids)
        return item

    flow = flows[flow_id]
    return {"graphVersion": snapshot["graphVersion"],
            "flow": {k: flow[k] for k in ("id", "key", "file", "line", "depth", "mutatesParams")},
            "tree": walk(flow["root"], 0),
            "otherFlows": [{"id": f["id"], "key": f["key"], "depth": f["depth"],
                            "nodes": f["stats"]["nodes"]}
                           for f in snapshot["flows"] if f["id"] != flow_id]}


def neighbors(snapshot, node_id, direction="both", kind="all", depth=1):
    """Upstream / downstream nodes over the chosen edge kinds."""
    get_node(snapshot, node_id)
    nodes = node_map(snapshot)
    kinds = {"all": ("control", "data", "call")}.get(kind, (kind,))
    if any(k not in ("control", "data", "call") for k in kinds):
        raise FlowReviewError("query-invalid", "kind must be control, data, call or all")
    if direction not in ("up", "down", "both"):
        raise FlowReviewError("query-invalid", "direction must be up, down or both")
    fwd, back = {}, {}
    for edge in snapshot["edges"]:
        if edge["kind"] in kinds:
            fwd.setdefault(edge["from"], []).append(edge)
            back.setdefault(edge["to"], []).append(edge)

    def sweep(table, end):
        seen = {node_id: 0}
        frontier = [node_id]
        found = []
        for dist in range(1, max(1, depth) + 1):
            nxt = []
            for nid in frontier:
                for edge in table.get(nid, []):
                    other = edge[end]
                    if other in seen:
                        continue
                    seen[other] = dist
                    nxt.append(other)
                    item = brief(nodes[other])
                    item.update(distance=dist, via=edge["kind"], edge=edge["id"])
                    if edge.get("vars"):
                        item["vars"] = edge["vars"]
                    elif edge.get("label"):
                        item["edgeLabel"] = edge["label"]
                    if edge.get("certainty", "static") != "static":
                        item["edgeCertainty"] = edge["certainty"]
                    found.append(item)
            frontier = nxt
        return found

    out = {"node": brief(nodes[node_id]), "graphVersion": snapshot["graphVersion"],
           "kinds": list(kinds), "depth": depth}
    if direction in ("up", "both"):
        out["upstream"] = sweep(back, "from")
    if direction in ("down", "both"):
        out["downstream"] = sweep(fwd, "to")
    node = nodes[node_id]
    chain = []
    parent = node.get("parent")
    while parent:
        chain.append(brief(nodes[parent]))
        parent = nodes[parent].get("parent")
    out["containers"] = chain
    return out


def node_detail(snapshot, node_id):
    node = get_node(snapshot, node_id)
    nodes = node_map(snapshot)
    flows = {f["id"]: f for f in snapshot["flows"]}
    flow = flows[node["flow"]]
    incoming, outgoing = [], []
    for edge in snapshot["edges"]:
        if edge["to"] == node_id:
            incoming.append(dict(edge, fromLabel=nodes[edge["from"]]["label"]))
        elif edge["from"] == node_id:
            outgoing.append(dict(edge, toLabel=nodes[edge["to"]]["label"]))
    return {"graphVersion": snapshot["graphVersion"], "node": node,
            "flow": {k: flow[k] for k in ("id", "key", "file", "line", "endLine", "doc",
                                          "mutatesParams", "callers", "banner")},
            "incoming": incoming, "outgoing": outgoing,
            "provenance": "static",
            "note": "Derived from source by static analysis. See `evidence` for run "
                    "observations and review records on this node."}


def _runs_for_entry(store, entry_key):
    versions = {h["graphVersion"] for h in store.entries().get(entry_key, {}).get("history", [])}
    return [r for r in store.list_runs()
            if (r.get("entry") or {}).get("key") in (None, entry_key)
            or (r.get("link") or {}).get("graphVersion") in versions]


def observed_by_node(run_records, graph_version, snapshot=None):
    out = {}
    # oldest first, so that the last run named for a step is the latest that saw it
    for rec in sorted(run_records, key=lambda r: r.get("startedAt") or r.get("importedAt") or ""):
        if (rec.get("link") or {}).get("graphVersion") != graph_version:
            continue
        for nid in runs.reached_nodes(rec, snapshot):
            out.setdefault(nid, []).append(rec["runId"])
    return out


def request_evidence(records, snapshot):
    """The observations and the evidence for missing steps, read once per run."""
    observed, evidence = {}, {}
    for rec in sorted(records, key=lambda r: r.get("startedAt") or r.get("importedAt") or ""):
        if (rec.get("link") or {}).get("graphVersion") != snapshot["graphVersion"]:
            continue
        read = runs.EntryEvidence(rec, snapshot)
        for nid in read.seen:
            observed.setdefault(nid, []).append(rec["runId"])
        if rec.get("status", "ok") == "ok":
            evidence[rec["runId"]] = read
    return observed, evidence


def baseline_diff(store, entry_key, snapshot=None):
    """Diff baseline -> given (default current) snapshot, with verification states."""
    entry = store.entry(entry_key)
    base = entry.get("baseline")
    if not base:
        return None
    snapshot = snapshot or store.current_snapshot(entry_key)
    old = store.load_snapshot(base["graphVersion"])
    if old is None:
        return {"baseline": base, "missing": True,
                "note": "the baseline snapshot file is missing from the store"}
    diff = diffing.diff_snapshots(old, snapshot)
    diff["baseline"] = base
    diff["verification"] = diffing.verification(
        diff, observed_by_node(_runs_for_entry(store, entry_key), snapshot["graphVersion"], snapshot))
    return diff


def evidence(store, entry_key, node_id, graph_version=None):
    """Everything known about one node, separated by where it comes from."""
    entry_key = store.resolve_entry(entry_key)
    entry = store.entry(entry_key)
    version = graph_version or entry.get("current")
    snapshot = store.load_snapshot(version)
    if snapshot is None:
        raise FlowReviewError("snapshot-missing", "graph %s is not in the store" % version)
    node = get_node(snapshot, node_id)
    out = {"graphVersion": version, "isCurrent": version == entry.get("current"),
           "node": brief(node)}
    out["static"] = {
        "provenance": "static", "certainty": node["certainty"], "source": node["source"],
        "code": node["code"], "digest": node["digest"], "flags": node["flags"],
        "unknowns": [{"expr": c["expr"], "why": c.get("note", c["resolution"])}
                     for c in node["calls"] if c["resolution"] in ("dynamic", "unresolved")],
    }
    observed, elsewhere = [], []
    for rec in _runs_for_entry(store, entry_key):
        link = rec.get("link") or {}
        head = {"runId": rec["runId"], "label": rec.get("label", ""),
                "graphVersion": link.get("graphVersion"), "status": rec.get("status")}
        if link.get("graphVersion") == version:
            state = runs.overlay(rec, snapshot)["nodes"].get(node_id, {"state": "unobserved"})
            observed.append(dict(head, **state))
        else:
            obs = runs.observed_nodes(rec).get(node_id)
            elsewhere.append(dict(head, linkState=link.get("state"),
                                  hasObservationForSameNodeId=obs is not None,
                                  note="recorded for a different graph version; "
                                       "not evidence for this version"))
    out["runs"] = {
        "provenance": "observed", "forThisVersion": observed, "otherVersions": elsewhere,
        "state": ("observed" if any(o["state"] == "observed" and o.get("count") and not o.get("unproven")
                                    for o in observed)
                  else "not-executed" if observed and all(o["state"] == "not-executed" and not o.get("unproven")
                                                          for o in observed)
                  else "unobserved"),
    }
    if out["runs"]["state"] == "unobserved":
        out["runs"]["note"] = ("No run of this graph version recorded this node. "
                               "Unobserved is not the same as not executed.")
    recs = reviews.list_reviews(store, entry_key, node=node_id)
    out["reviews"] = {
        "humanConfirmed": [r for r in recs if r["status"] == "confirmed"],
        "human": [r for r in recs if r["status"] != "confirmed" and r["author"].startswith("human:")],
        "aiInference": [r for r in recs if r["status"] != "confirmed" and r["author"].startswith("ai:")],
    }
    out["experiments"] = [e for e in store.load_experiments()
                          if e["entry"] == entry_key and e["node"] == node_id]
    change = None
    if version == entry.get("current"):
        diff = baseline_diff(store, entry_key, snapshot)
        if diff and not diff.get("missing"):
            item = diff["nodes"].get(node_id)
            change = {"baseline": diff["baseline"]["graphVersion"],
                      "status": item["status"] if item else "unchanged",
                      "reasons": item["reasons"] if item else [],
                      "verification": diff["verification"].get(node_id)}
        elif diff is None:
            change = {"baseline": None, "status": "unknown",
                      "note": "no baseline has been confirmed for this entry"}
    out["change"] = change
    return out


def status(store, entry_key=None):
    """Session-resume summary: what is confirmed, what changed, what is open."""
    if not store.exists():
        return {"entries": [], "note": "No flow has been generated for this project yet."}
    keys = [store.resolve_entry(entry_key)] if entry_key else sorted(store.entries())
    all_runs = store.list_runs()
    out = []
    for key in keys:
        entry = store.entries()[key]
        item = {"entry": key, "currentGraph": entry.get("current"),
                "analyzedAt": entry.get("analyzedAt"), "lastError": entry.get("lastError")}
        snapshot = store.load_snapshot(entry.get("current"))
        if snapshot is not None:
            item["codeVersion"] = describe(snapshot.get("codeVersion"))
            item["stats"] = snapshot.get("stats")
            item["unknowns"] = [
                {"node": d.get("node"), "file": d.get("file"), "line": d.get("line"),
                 "message": d["message"]}
                for d in snapshot["diagnostics"] if d["code"] in ("dynamic-call", "parse-error")][:40]
        base = entry.get("baseline")
        item["baseline"] = base
        if not base:
            item["changesSinceBaseline"] = None
            item["baselineNote"] = "No baseline confirmed yet; nothing to compare against."
        elif snapshot is not None:
            diff = baseline_diff(store, key, snapshot)
            if diff.get("missing"):
                item["changesSinceBaseline"] = {"missing": True}
            else:
                changed = []
                for nid, d in diff["nodes"].items():
                    if d["status"] in ("changed", "added", "removed"):
                        b = d.get("after") or d.get("before")
                        changed.append({"node": nid, "status": d["status"], "reasons": d["reasons"],
                                        "label": b["label"], "file": b["file"], "line": b["line"],
                                        "verification": (diff["verification"].get(nid) or {}).get("state")})
                changed.sort(key=lambda c: (c["file"] or "", c["line"] or 0))
                item["changesSinceBaseline"] = {
                    "summary": diff["summary"], "nodes": changed,
                    "pendingVerification": [c["node"] for c in changed
                                            if c["verification"] == "pending"]}
        recs = reviews.list_reviews(store, key)
        item["reviews"] = {
            "confirmed": [_review_brief(r) for r in recs if r["status"] == "confirmed"],
            "open": [_review_brief(r) for r in recs if r["status"] == "open"],
            "resolved": sum(1 for r in recs if r["status"] in ("resolved", "superseded")),
            "needsRelink": [_review_brief(r) for r in recs
                            if r["link"]["state"] in ("needs_relink", "orphaned")],
            "targetChangedSinceWritten": [_review_brief(r) for r in recs
                                          if r["link"].get("targetChanged")],
        }
        item["checks"] = [{"id": c["id"], "title": c["title"], "node": c["node"]["id"], "state": c["state"]}
                          for c in checks.for_entry(store, key)]
        # the work that is asked for: what a new session, of a person or an assistant, picks up
        item["requests"] = [r for r in changereq.listing(store, key)
                            if r["state"] in changereq.OPEN_STATES]
        versions = {h["graphVersion"] for h in entry.get("history", [])}
        mine = [r for r in all_runs if (r.get("entry") or {}).get("key") == key
                or (r.get("link") or {}).get("graphVersion") in versions]
        item["runs"] = [runs.header(r) for r in mine]
        item["experiments"] = [
            {"id": e["id"], "node": e["node"], "title": e.get("title"), "status": e.get("status"),
             "runA": e.get("runA"), "runB": e.get("runB"),
             "expectation": (e.get("expectation") or {}).get("text")}
            for e in store.load_experiments() if e["entry"] == key]
        out.append(item)
    unlinked = [runs.header(r) for r in all_runs
                if (r.get("link") or {}).get("state") == "unlinked"]
    return {"entries": out, "unlinkedRuns": unlinked,
            "cite": "Use [[fr:node:<id>@<graphVersion>]] style tokens; see README.md in the store."}


def _review_brief(rec):
    return {"id": rec["id"], "kind": rec["kind"], "status": rec["status"],
            "author": rec["author"], "target": rec["target"], "content": rec["content"],
            "graphVersion": rec["graphVersion"], "link": rec["link"]["state"],
            "createdAt": rec["createdAt"], "confirmedBy": rec.get("confirmedBy")}


def _reviews_on(store, entry_key, snapshot):
    """Records of this entry, and records made under another entry on a node this graph has too.

    A node is the same node wherever its function is shown: what was said about a
    step of a shared function, or on the project graph, is seen on every graph
    that holds the step.
    """
    ids = {n["id"] for n in snapshot["nodes"]}
    out = []
    for rec in reviews.list_reviews(store):
        if rec["entry"] == entry_key or (rec["target"]["type"] == "node" and rec["target"]["id"] in ids):
            out.append(rec)
    return out


def _bundle_reader(store):
    """Share expensive JSON reads among the read-only queries of this bundle.

    The next action must see new runs, stages and edits, even with the same
    graph version. Keep no cache on the caller's store or across bundles.
    """
    reader = copy(store)
    reader.index = lru_cache(maxsize=1)(store.index)
    reader.load_snapshot = lru_cache(maxsize=8)(store.load_snapshot)
    reader.list_runs = lru_cache(maxsize=1)(store.list_runs)

    @lru_cache(maxsize=1)
    def by_id():
        return {r["runId"]: r for r in reader.list_runs()}

    def load_run(rid):
        if isinstance(rid, str) and rid in by_id():
            return by_id()[rid]
        return store.load_run(rid)

    reader.load_run = load_run
    return reader


def _revision(store):
    # Writers replace files atomically. Watch the directories where
    # filenames vary, including a new run or a refreshed snapshot.
    for name in ("index.json", "reviews.jsonl", "scenarios.json", "checks.json", "rules.json",
                 "stages.json", "captions.json", "experiments.json", "runs", "snapshots", "discussions"):
        try:
            st = os.stat(store.path(name))
        except OSError:
            yield None
        else:
            yield st.st_ino, st.st_size, st.st_mtime_ns


def bundle(store, entry_key, graph_version=None):
    """Retry an overlapping save without holding a writer lock during analysis."""
    for _ in range(3):
        start = tuple(_revision(store))
        result = _bundle(store, entry_key, graph_version)
        if start == tuple(_revision(store)):
            return result
    raise FlowReviewError("store-busy", "the store kept changing while the flow was read")


def _bundle(store, entry_key, graph_version):
    store = _bundle_reader(store)
    entry_key = store.resolve_entry(entry_key)
    entry = store.entry(entry_key)
    version = graph_version or entry.get("current")
    snapshot = store.load_snapshot(version)
    if snapshot is None:
        raise FlowReviewError("snapshot-missing", "graph %s is not in the store" % version,
                              graphVersion=version)
    is_current = version == entry.get("current")
    all_runs = _runs_for_entry(store, entry_key)
    mine = {r["runId"] for r in all_runs}
    run_list = []
    for rec in store.list_runs():
        head = runs.header(rec)
        head["applies"] = head["graphVersion"] == version or \
            (bool(head["graphVersion"]) and head["graphVersion"] in (snapshot.get("contains") or {}).values())
        head["mine"] = rec["runId"] in mine or (rec.get("link") or {}).get("state") == "unlinked"
        run_list.append(head)
    diff = baseline_diff(store, entry_key, snapshot) if is_current else None
    base = entry.get("baseline")
    if not is_current and base and base["graphVersion"] != version:
        old = store.load_snapshot(base["graphVersion"])
        if old is not None:
            diff = diffing.diff_snapshots(old, snapshot)
            diff["baseline"] = base
            diff["verification"] = diffing.verification(
                diff, observed_by_node(all_runs, version, snapshot))
    recs = _reviews_on(store, entry_key, snapshot)
    effects = {}
    noted = {}
    kept, held = checks.for_entry(store, entry_key), rules.listing(store, entry_key)
    # what a request is seen in: not a check or a rule run again
    asked_runs = runs.for_requests(store.list_runs())

    def on_disk(manifest_id, since=None):
        """What differs on disk from the files noted when a request was handed on."""
        if (manifest_id, since) not in noted:
            noted[(manifest_id, since)] = files.differ(
                store.root, store.dir, files.load(store, manifest_id),
                [f["path"] for f in snapshot.get("files") or ()], store.list_runs(), since=since)
        return noted[(manifest_id, since)]

    seen, evidence = request_evidence(asked_runs, snapshot)
    recipes = scenarios.listing(store, entry_key)
    spoiled = scenarios.damaged(store)
    out = {
        "entry": entry, "graphVersion": version, "isCurrent": is_current,
        "isBaseline": bool(base) and base["graphVersion"] == version,
        "snapshot": snapshot, "diff": diff, "runs": run_list,
        "reviews": recs,
        # where each change request stands, read off this graph and its runs
        "requests": changereq.states(
            recs, snapshot, seen, load=store.load_snapshot, traced=evidence,
            failed={r["runId"] for r in asked_runs if r.get("status", "ok") != "ok"},
            # and what the change did to the values, where a run from before and one from after are on record
            effect=lambda rec: effect.for_request(store, rec, snapshot, all_runs, effects, recs),
            # and what changed on disk beside the steps: of the project as it is, so of the current graph only
            disk=on_disk if is_current else None,
            # and where what the person said would settle each one stands. That is said of the
            # program as it is and of the request's own entry: on an earlier graph, and on the
            # graph of another entry that holds the step too, it is the same answer, not one
            # put together from this graph's runs and the checks of another
            plan=lambda rec, st: (plans.stand(store, rec, st, snapshot, all_runs, held, kept, recipes, spoiled)
                                  if is_current and rec["entry"] == entry_key
                                  else changereq.own_plan(store, rec, shown=version))),
        "experiments": [e for e in store.load_experiments() if e["entry"] == entry_key],
        # behaviour a person accepted, kept to be run again
        "checks": kept,
        "rules": held,
        "scenarios": recipes,
        "discussions": [d for d in store.load_discussions() if d["entry"] == entry_key],
        "versions": entry.get("history", [])[-30:],
        "codeVersionLabel": describe(snapshot.get("codeVersion")),
    }
    if spoiled:
        # records of scenarios.json that are not whole: not among the scenarios above, and
        # said so that whoever shows the flow can say that something is not shown
        out["scenariosDamaged"] = spoiled
    return out
