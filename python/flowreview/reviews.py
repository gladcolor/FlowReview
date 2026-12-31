"""Review records, comparison plans (experiments) and AI discussions.

Records are bound to a node or edge *and* the graph version they were written
for. When the graph changes, a record follows its target only when the match
is certain; otherwise it is listed for manual re-association and its history
is kept (spec section 3 F6).

Human confirmation is never implied: an AI-authored record stays a proposal
until a person confirms it (spec section 4).
"""

from __future__ import annotations

import difflib

from .store import writes_reviews

from .model import moved
from .model import (EXPERIMENT_SCHEMA, DISCUSSION_SCHEMA, REGRESSION_SCHEMA,
                    REVIEW_KINDS, REVIEW_SCHEMA, REVIEW_STATUSES, FlowReviewError,
                    canonical_json, now_iso, sha)

RELINK_THRESHOLD = 0.55


def _author_kind(author):
    if not isinstance(author, str) or ":" not in author:
        raise FlowReviewError("author-invalid",
                              "author must look like `human:<name>` or `ai:<name>`")
    kind = author.split(":", 1)[0]
    if kind not in ("human", "ai"):
        raise FlowReviewError("author-invalid",
                              "author must look like `human:<name>` or `ai:<name>`")
    return kind


def _anchor(node):
    src = node["source"][0]
    return {"codeDigest": node["digest"].get("code"), "implDigest": node["digest"].get("impl"),
            "paramsDigest": node["digest"].get("params"),
            "importsDigest": node["digest"].get("imports", ""),
            "importsAllDigest": node["digest"].get("importsAll", ""), "path": node["path"],
            "label": node["label"], "kind": node["kind"], "file": src["file"],
            "line": src["line"], "code": (node.get("code") or "")[:600]}


def _find_target(snapshot, target_type, target_id):
    if target_type == "node":
        for node in snapshot["nodes"]:
            if node["id"] == target_id:
                return node
    elif target_type == "edge":
        for edge in snapshot["edges"]:
            if edge["id"] == target_id:
                return edge
    return None


@writes_reviews
def add(store, entry_key, target_type, target_id, kind, content, author,
        evidence=None, graph_version=None, status=None, human=False, plan=None):
    """Create a review record. Returns the stored record."""
    entry_key = store.resolve_entry(entry_key)
    if kind not in REVIEW_KINDS:
        raise FlowReviewError("review-invalid", "kind must be one of %s" % ", ".join(REVIEW_KINDS))
    if not (content or "").strip():
        raise FlowReviewError("review-invalid", "content is empty")
    who = _author_kind(author)
    if who == "human" and not human:
        raise FlowReviewError(
            "human-required",
            "records authored as `human:` can only be written from the extension UI")
    status = status or "open"
    if status not in REVIEW_STATUSES:
        raise FlowReviewError("review-invalid",
                              "status must be one of %s" % ", ".join(REVIEW_STATUSES))
    if kind == "request" and status != "open" and who != "human":
        raise FlowReviewError("human-required", "only a person changes the status of a request")
    if status == "confirmed" and not (human and who == "human"):
        raise FlowReviewError("human-required",
                              "only a person can set the confirmed status, from the extension UI")
    if who == "ai" and kind in ("decision", "conclusion", "expectation", "request"):
        proposed = True
    else:
        proposed = False
    graph_version = graph_version or store.entry(entry_key).get("current")
    snapshot = store.load_snapshot(graph_version)
    if snapshot is None:
        raise FlowReviewError("snapshot-missing", "graph %s is not in the store" % graph_version)
    if snapshot["entry"]["key"] != entry_key:
        raise FlowReviewError("review-invalid", "the graph is of another entry")
    if target_type not in ("node", "edge", "graph", "run"):
        raise FlowReviewError("review-invalid", "target type must be node, edge, graph or run")
    target = {"type": target_type, "id": target_id}
    anchor = None
    if target_type in ("node", "edge"):
        obj = _find_target(snapshot, target_type, target_id)
        if obj is None:
            raise FlowReviewError("target-missing", "%s %s is not in graph %s"
                                  % (target_type, target_id, graph_version))
        if target_type == "node":
            target["label"] = obj["label"]
            target["path"] = obj["path"]
            anchor = _anchor(obj)
        else:
            target["label"] = "%s -> %s (%s)" % (obj["from"], obj["to"], obj["kind"])
            anchor = {"kind": obj["kind"], "from": obj["from"], "to": obj["to"],
                      "label": obj.get("label")}
    elif target_type == "graph":
        target["id"] = graph_version
    now = now_iso()
    record = {
        "schema": REVIEW_SCHEMA,
        "id": "rv_" + sha(canonical_json([entry_key, target, kind, content, author, now]), 10),
        "entry": entry_key, "target": target, "graphVersion": graph_version,
        "author": author, "createdAt": now, "updatedAt": now, "kind": kind,
        "status": status, "proposed": proposed,
        "provenance": "human_confirmed" if status == "confirmed" else
                      ("ai_inference" if who == "ai" else "human"),
        "content": content.strip(), "evidence": evidence or [],
        "anchor": anchor,
        "link": {"state": "attached", "graphVersion": graph_version, "targetChanged": False},
        "history": [{"at": now, "by": author, "action": "created"}],
    }
    if status == "confirmed":
        record["confirmedBy"] = author
        record["confirmedAt"] = now
    if kind == "request":
        # a change that is asked for: who it was handed to, what they say they did, and what the
        # function around the step looked like, to tell later whether anything came of it
        from . import changereq
        record["request"] = {"handoffs": [], "reports": [],
                             "scope": changereq.scope_of(snapshot, obj) if target_type == "node" else None,
                             # the text of the files it was asked on: one graph can stand for two
                             # texts that behave differently (see `plan._fit`)
                             "contentDigest": (snapshot.get("codeVersion") or {}).get("contentDigest")}
        if plan:
            from .plan import apply_plan
            apply_plan(store, record, author, human, **plan)
    records = store.load_reviews()
    # Identical requests created in one clock tick can have different plans.
    taken = {r["id"] for r in records}
    while record["id"] in taken:
        record["id"] = "rv_" + sha(record["id"] + now, 10)
    records.append(record)
    store.save_reviews(records)
    return record


def _get(records, review_id):
    for rec in records:
        if rec["id"] == review_id:
            return rec
    raise FlowReviewError("review-missing", "no review record `%s`" % review_id)


@writes_reviews
def update(store, review_id, by, content=None, status=None, human=False):
    """Edit content or status. ``confirmed`` needs an explicit human action."""
    records = store.load_reviews()
    rec = _get(records, review_id)
    who = _author_kind(by)
    if who == "human" and not human:
        raise FlowReviewError("human-required",
                              "changes made as `human:` come only from the extension UI")
    now = now_iso()
    if content is not None and content.strip() != rec["content"]:
        if who == "ai" and not rec["author"].startswith("ai:"):
            raise FlowReviewError("human-required",
                                  "an AI may not rewrite a record written by a person")
        if rec["status"] == "confirmed" and who == "ai":
            raise FlowReviewError("human-required", "a confirmed record can only be edited by a person")
        rec["history"].append({"at": now, "by": by, "action": "edited",
                               "previousContent": rec["content"]})
        rec["content"] = content.strip()
    if status is not None and status != rec["status"]:
        if status not in REVIEW_STATUSES:
            raise FlowReviewError("review-invalid",
                                  "status must be one of %s" % ", ".join(REVIEW_STATUSES))
        if status == "confirmed" or rec["status"] == "confirmed":
            if not (human and who == "human"):
                raise FlowReviewError(
                    "human-required",
                    "only a person can confirm a record or withdraw a confirmation")
        if rec["kind"] == "request" and not (human and who == "human"):
            raise FlowReviewError(
                "human-required",
                "only a person accepts, withdraws or reopens a change request; "
                "say what was done with `request report`")
        rec["history"].append({"at": now, "by": by, "action": "status",
                               "from": rec["status"], "to": status})
        if status == "resolved" and rec["kind"] == "request" and rec.get("request", {}).get("verification"):
            from . import changereq, plan, query, runs
            snapshot = store.current_snapshot(rec["entry"])
            mine = runs.for_requests(query._runs_for_entry(store, rec["entry"]))
            seen, traced = query.request_evidence(mine, snapshot)
            state = changereq.state(rec, snapshot, seen, ran=traced)
            current = plan.stand(store, rec, state, snapshot, mine)
            if current:
                rec["history"][-1]["openAtAcceptance"] = [i for i in current["items"] if not i["ok"]]
        rec["status"] = status
        if status == "confirmed":
            rec["confirmedBy"] = by
            rec["confirmedAt"] = now
            rec["provenance"] = "human_confirmed"
            rec["proposed"] = False
        elif rec.get("provenance") == "human_confirmed":
            rec["provenance"] = "ai_inference" if rec["author"].startswith("ai:") else "human"
            rec.pop("confirmedBy", None)
            rec.pop("confirmedAt", None)
    rec["updatedAt"] = now
    store.save_reviews(records)
    return rec


def confirm(store, review_id, by, human=False):
    return update(store, review_id, by, status="confirmed", human=human)


def list_reviews(store, entry_key=None, node=None, status=None, kind=None, attention=False):
    out = []
    for rec in store.load_reviews():
        if entry_key and rec["entry"] != entry_key:
            continue
        if node and not (rec["target"]["type"] == "node" and
                         (rec["target"]["id"] == node or node in rec["target"].get("previousIds", []))):
            continue
        if status and rec["status"] != status:
            continue
        if kind and rec["kind"] != kind:
            continue
        if attention and not (rec["link"]["state"] != "attached" or rec["link"].get("targetChanged")
                              or rec["status"] == "open"):
            continue
        out.append(rec)
    return out


def _similarity(anchor, node):
    label = difflib.SequenceMatcher(None, anchor.get("label") or "", node["label"]).ratio()
    code = difflib.SequenceMatcher(None, (anchor.get("code") or "")[:400],
                                   (node.get("code") or "")[:400]).ratio()
    path_a = (anchor.get("path") or "").rsplit("/", 1)[0]
    path_b = node["path"].rsplit("/", 1)[0]
    same_block = 0.15 if path_a == path_b else (0.07 if path_a.split("/")[0] == path_b.split("/")[0] else 0)
    return min(1.0, 0.45 * code + 0.4 * label + same_block)


@writes_reviews
def reassociate(store, entry_key, snapshot):
    """Re-bind this entry's records to ``snapshot`` after a re-analysis."""
    records = store.load_reviews()
    version = snapshot["graphVersion"]
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    edges = {e["id"]: e for e in snapshot["edges"]}
    by_code = {}
    for node in snapshot["nodes"]:
        by_code.setdefault((node["kind"], node["digest"].get("code")), []).append(node)
    report = {"attached": 0, "relinked": [], "needsRelink": [], "targetChanged": [], "orphaned": []}
    now = now_iso()
    dirty = False
    for rec in records:
        if rec["entry"] != entry_key:
            continue
        target = rec["target"]
        link = rec["link"]
        if target["type"] not in ("node", "edge"):
            if link.get("graphVersion") != version:
                link["graphVersion"] = version
                dirty = True
            continue
        before = canonical_json(link)
        if target["type"] == "edge":
            if target["id"] in edges:
                link.update(state="attached", graphVersion=version, targetChanged=False)
                link.pop("candidates", None)
                report["attached"] += 1
            else:
                link.update(state="needs_relink", graphVersion=version, candidates=[],
                            reason="the edge no longer exists in the current graph")
                report["needsRelink"].append(rec["id"])
            dirty = dirty or canonical_json(link) != before
            continue
        anchor = rec.get("anchor") or {}
        node = nodes.get(target["id"])
        if node is not None:
            changed = (anchor.get("codeDigest") != node["digest"].get("code") or
                       anchor.get("paramsDigest", node["digest"].get("params")) != node["digest"].get("params")
                       or moved(anchor, node["digest"], "imports"))
            inner = not changed and (anchor.get("implDigest") != node["digest"].get("impl")
                                     or moved(anchor, node["digest"], "importsAll"))
            link.update(state="attached", graphVersion=version, targetChanged=bool(changed),
                        innerChanged=bool(inner))
            link.pop("candidates", None)
            link.pop("reason", None)
            target["label"] = node["label"]
            report["attached"] += 1
            if changed:
                report["targetChanged"].append(rec["id"])
        else:
            same = [n for n in by_code.get((anchor.get("kind"), anchor.get("codeDigest")), [])]
            if len(same) == 1:
                new = same[0]
                target.setdefault("previousIds", []).append(target["id"])
                rec["history"].append({"at": now, "by": "tool:flowreview", "action": "auto-relink",
                                       "from": target["id"], "to": new["id"],
                                       "reason": "identical code found at one new location",
                                       "graphVersion": version})
                target.update(id=new["id"], label=new["label"], path=new["path"])
                link.update(state="attached", graphVersion=version, targetChanged=False,
                            innerChanged=anchor.get("implDigest") != new["digest"].get("impl"))
                link.pop("candidates", None)
                link.pop("reason", None)
                report["relinked"].append(rec["id"])
            else:
                scored = []
                pool = same or [n for n in snapshot["nodes"] if n["kind"] == anchor.get("kind")]
                for cand in pool:
                    score = 1.0 if same else _similarity(anchor, cand)
                    if score >= RELINK_THRESHOLD:
                        scored.append((score, cand))
                scored.sort(key=lambda sc: (-sc[0], sc[1]["id"]))
                cands = [{"id": c["id"], "label": c["label"], "path": c["path"],
                          "file": c["source"][0]["file"], "line": c["source"][0]["line"],
                          "score": round(s, 3)} for s, c in scored[:5]]
                if cands:
                    reason = ("several nodes carry identical code; choose which one this record is about"
                              if same else "the target was renamed, split or merged; "
                                           "these nodes look similar")
                    link.update(state="needs_relink", graphVersion=version,
                                candidates=cands, reason=reason)
                    report["needsRelink"].append(rec["id"])
                else:
                    link.update(state="orphaned", graphVersion=version, candidates=[],
                                reason="the target no longer exists and nothing similar was found")
                    report["orphaned"].append(rec["id"])
        if canonical_json(link) != before:
            dirty = True
    if dirty:
        store.save_reviews(records)
    return report


@writes_reviews
def relink(store, review_id, node_id, by, human=False):
    """Manually bind a record to a node of the entry's current graph."""
    records = store.load_reviews()
    rec = _get(records, review_id)
    who = _author_kind(by)
    if rec["status"] == "confirmed" and who != "human":
        raise FlowReviewError("human-required", "only a person can rebind a confirmed record")
    if who == "human" and not human:
        raise FlowReviewError("human-required",
                              "changes made as `human:` come only from the extension UI")
    if (rec.get("request") or {}).get("verification") and not (who == "human" and human is True):
        # Even the same id can hold a new statement. Resetting the anchor
        # would erase the very change the plan asks the reader to judge.
        if rec["target"].get("id") == node_id:
            current = _find_target(store.current_snapshot(rec["entry"]), "node", node_id)
            if current and rec.get("anchor") == _anchor(current):
                return rec
        # what will settle it was said of that step: on another step it would be said of
        # something the person did not look at
        raise FlowReviewError("human-required", "this request says what will settle it, of the step it is "
                                                "on: only the person who asked moves it to another step")
    snapshot = store.current_snapshot(rec["entry"])
    node = _find_target(snapshot, "node", node_id)
    if node is None:
        raise FlowReviewError("target-missing", "node %s is not in the current graph" % node_id)
    now = now_iso()
    target = rec["target"]
    if target["id"] != node_id:
        target.setdefault("previousIds", []).append(target["id"])
    rec["history"].append({"at": now, "by": by, "action": "relink", "from": target["id"],
                           "to": node_id, "graphVersion": snapshot["graphVersion"]})
    target.update(type="node", id=node_id, label=node["label"], path=node["path"])
    rec["anchor"] = _anchor(node)
    rec["link"] = {"state": "attached", "graphVersion": snapshot["graphVersion"],
                   "targetChanged": False}
    rec["updatedAt"] = now
    store.save_reviews(records)
    return rec


# ---------------------------------------------------------------------------
# experiments (comparison plans)
# ---------------------------------------------------------------------------

def save_experiment(store, entry_key, node_id, author, title="", replace="", keep_fixed="",
                    criteria="", run_a=None, run_b=None, experiment_id=None, human=False):
    """Create or update a comparison plan attached to a node."""
    entry_key = store.resolve_entry(entry_key)
    who = _author_kind(author)
    if who == "human" and not human:
        raise FlowReviewError("human-required",
                              "records authored as `human:` can only be written from the extension UI")
    experiments = store.load_experiments()
    now = now_iso()
    exp = None
    if experiment_id:
        for item in experiments:
            if item["id"] == experiment_id:
                exp = item
        if exp is None:
            raise FlowReviewError("experiment-missing", "no experiment `%s`" % experiment_id)
    if exp is None:
        snapshot = store.current_snapshot(entry_key)
        node = _find_target(snapshot, "node", node_id)
        if node is None:
            raise FlowReviewError("target-missing", "node %s is not in the current graph" % node_id)
        exp = {"schema": EXPERIMENT_SCHEMA,
               "id": "x_" + sha(canonical_json([entry_key, node_id, title, now]), 10),
               "entry": entry_key, "node": node_id, "nodeLabel": node["label"],
               "graphVersion": snapshot["graphVersion"], "anchor": _anchor(node),
               "author": author, "createdAt": now, "expectation": None, "history": [],
               "title": "", "replace": "", "keepFixed": "", "criteria": "",
               "runA": None, "runB": None}
        experiments.append(exp)
    for key, value in (("title", title), ("replace", replace), ("keepFixed", keep_fixed),
                       ("criteria", criteria)):
        if value:
            exp[key] = value
    for key, value in (("runA", run_a), ("runB", run_b)):
        if value:
            store.load_run(value)
            exp[key] = value
    exp["updatedAt"] = now
    exp["history"].append({"at": now, "by": author, "action": "saved"})
    exp["status"] = ("confirmed" if exp.get("expectation") else
                     "runs-attached" if exp.get("runA") and exp.get("runB") else "planned")
    store.save_experiments(experiments)
    return exp


def confirm_expectation(store, experiment_id, text, by, expected_run=None, human=False):
    """Record the human-confirmed expected result of an experiment."""
    if not (human and _author_kind(by) == "human"):
        raise FlowReviewError("human-required",
                              "an expected result can only be confirmed by a person")
    if not (text or "").strip():
        raise FlowReviewError("review-invalid", "the expected result is empty")
    experiments = store.load_experiments()
    for exp in experiments:
        if exp["id"] == experiment_id:
            if expected_run:
                store.load_run(expected_run)
            now = now_iso()
            exp["expectation"] = {"text": text.strip(), "confirmedBy": by, "confirmedAt": now,
                                  "run": expected_run or exp.get("runA")}
            exp["status"] = "confirmed"
            exp["history"].append({"at": now, "by": by, "action": "expectation-confirmed"})
            store.save_experiments(experiments)
            return exp
    raise FlowReviewError("experiment-missing", "no experiment `%s`" % experiment_id)


def export_regression(store, experiment_id):
    """Turn a human-confirmed expectation into a regression-check description."""
    exp = None
    for item in store.load_experiments():
        if item["id"] == experiment_id:
            exp = item
    if exp is None:
        raise FlowReviewError("experiment-missing", "no experiment `%s`" % experiment_id)
    expectation = exp.get("expectation")
    if not expectation:
        raise FlowReviewError("human-required",
                              "this experiment has no human-confirmed expected result yet")
    run_id = expectation.get("run")
    if not run_id:
        raise FlowReviewError("run-missing",
                              "attach the run whose result is the expected one before exporting")
    run = store.load_run(run_id)
    observed = None
    for obs in run.get("observations") or []:
        if obs.get("node") == exp["node"]:
            observed = obs
    check = {
        "schema": REGRESSION_SCHEMA,
        "id": "rc_" + sha(canonical_json([experiment_id, run_id, expectation["text"]]), 10),
        "title": exp.get("title") or "Regression check for %s" % exp.get("nodeLabel"),
        "entry": exp["entry"],
        "node": {"id": exp["node"], "label": exp.get("nodeLabel"),
                 "path": (exp.get("anchor") or {}).get("path"),
                 "file": (exp.get("anchor") or {}).get("file"),
                 "line": (exp.get("anchor") or {}).get("line")},
        "graphVersion": (run.get("link") or {}).get("graphVersion"),
        "given": {"inputs": run.get("inputs") or {}, "params": run.get("params") or {},
                  "environment": run.get("environment") or {},
                  "keepFixed": exp.get("keepFixed", "")},
        "expect": {
            "statement": expectation["text"],
            "nodeOutputs": {name: {"digest": s.get("digest"), "repr": s.get("repr"),
                                   "type": s.get("type")}
                            for name, s in ((observed or {}).get("outputs") or {}).items()},
            "result": run.get("result"),
            "criteria": exp.get("criteria", ""),
        },
        "basis": {"experiment": exp["id"], "run": run_id,
                  "confirmedBy": expectation["confirmedBy"],
                  "confirmedAt": expectation["confirmedAt"]},
        "scope": "Holds for the recorded inputs and parameters only. It describes what to "
                 "check; it does not run anything.",
        "createdAt": now_iso(),
    }
    if observed is None:
        check["expect"]["note"] = ("the expected run has no observation for this node; "
                                   "only the final result can be checked")
    path = store.path("exports", "regression-%s.json" % check["id"])
    store.ensure()
    store.write_json(path, check)
    check["exportedTo"] = path.replace("\\", "/")
    return check


# ---------------------------------------------------------------------------
# discussions (context sent to an AI, and the answer that came back)
# ---------------------------------------------------------------------------

def save_discussion(store, entry_key, graph_version, selection, question, context_markdown,
                    answer=None, answer_author=None, discussion_id=None, refs=None):
    now = now_iso()
    record = None
    if discussion_id:
        for item in store.load_discussions():
            if item["id"] == discussion_id:
                record = item
        if record is None:
            raise FlowReviewError("discussion-missing", "no discussion `%s`" % discussion_id)
    if record is None:
        record = {"schema": DISCUSSION_SCHEMA,
                  "id": "d_" + sha(canonical_json([entry_key, selection, question, now]), 10),
                  "entry": entry_key, "graphVersion": graph_version,
                  "selection": list(selection or []), "question": question or "",
                  "context": context_markdown or "", "createdAt": now,
                  "answer": None, "answerAuthor": None, "refs": []}
    if answer is not None:
        if answer_author and _author_kind(answer_author) != "ai":
            raise FlowReviewError("author-invalid", "a pasted answer is attributed to `ai:<name>`")
        record["answer"] = answer
        record["answerAuthor"] = answer_author or "ai:unknown"
        record["answeredAt"] = now
        record["refs"] = refs or []
        record["provenance"] = "ai_inference"
    store.save_discussion(record)
    return record
