"""Run records: import, link to a graph version, overlay, and compare.

A run record is external evidence. It is overlaid on a graph only when it
provably belongs to that graph version; otherwise it is kept and shown on its
own. A node without an observation is ``unobserved`` - which is not the same as
"did not run" (spec section 3 F3).
"""

from __future__ import annotations

import os

from .model import RUN_SCHEMA, FlowReviewError, canonical_json, now_iso, sha

OBS_STATES = ("observed", "not-executed", "unobserved")


def _require(cond, message):
    if not cond:
        raise FlowReviewError("run-invalid", message)


def normalize(record):
    """Validate an external run record and fill optional fields."""
    _require(isinstance(record, dict), "a run record must be a JSON object")
    schema = record.get("schema", RUN_SCHEMA)
    _require(isinstance(schema, str) and schema.startswith("flowreview.run/"),
             "not a run record (schema is %r)" % (schema,))
    _require(schema == RUN_SCHEMA, "unsupported run schema %s (this tool reads %s)"
             % (schema, RUN_SCHEMA))
    rec = dict(record)
    rec["schema"] = RUN_SCHEMA
    observations = rec.get("observations") or []
    _require(isinstance(observations, list), "`observations` must be a list")
    clean = []
    for i, obs in enumerate(observations):
        _require(isinstance(obs, dict), "observation %d is not an object" % i)
        _require(obs.get("node") or obs.get("locator"),
                 "observation %d names neither a node id nor a source locator" % i)
        item = dict(obs)
        item.setdefault("status", "ok")
        item.setdefault("count", 1)
        outputs = item.get("outputs") or {}
        _require(isinstance(outputs, dict), "observation %d: `outputs` must be an object" % i)
        item["outputs"] = outputs
        clean.append(item)
    rec["observations"] = clean
    rec.setdefault("status", "ok")
    rec.setdefault("label", "")
    for key in ("inputs", "params", "environment"):
        value = rec.get(key)
        _require(value is None or isinstance(value, dict), "`%s` must be an object" % key)
        rec[key] = value or {}
    rec.setdefault("artifacts", [])
    rec.setdefault("result", None)
    rec.setdefault("coverage", {"mode": "partial"})
    if not rec.get("runId"):
        basis = canonical_json({k: v for k, v in rec.items() if k not in ("link", "importedAt")})
        rec["runId"] = "r_" + sha(basis, 12)
    _require(isinstance(rec["runId"], str) and rec["runId"].replace("_", "").replace("-", "").isalnum(),
             "runId may only contain letters, digits, `_` and `-`")
    return rec


def _locate(snapshot, locator):
    """Node id for a ``{file, line}`` or ``{file, function}`` locator."""
    file = (locator.get("file") or "").replace("\\", "/")
    line = locator.get("line")
    best = None
    if line:
        for node in snapshot["nodes"]:
            src = node["source"][0]
            if src["file"] != file or not (src["line"] <= line <= src["endLine"]):
                continue
            if node["kind"] in ("entry", "group", "arm"):
                continue
            span = src["endLine"] - src["line"]
            if best is None or span < best[0]:
                best = (span, node["id"])
        if best:
            return best[1]
    func = locator.get("function")
    if func:
        for flow in snapshot["flows"]:
            if flow["file"] == file and flow["qualname"] == func:
                return flow["root"]
    return None


def link(store, record):
    """Decide which graph version (if any) a record provably belongs to."""
    version = record.get("graphVersion")
    if version:
        if store.has_snapshot(version):
            return {"state": "exact", "graphVersion": version,
                    "reason": "the record names this graph version"}
        return {"state": "unlinked", "graphVersion": None,
                "reason": "the record names graph %s, which is not in this store" % version}
    digest = (record.get("codeVersion") or {}).get("contentDigest")
    matches = store.versions_with_digest(digest)
    entry = (record.get("entry") or {}).get("key")
    if entry:
        scoped = [m for m in matches if m[0] == entry]
        matches = scoped or matches
    versions = sorted({m[1] for m in matches})
    if len(versions) == 1:
        return {"state": "by-code", "graphVersion": versions[0],
                "reason": "the record's code digest matches the files this graph was built from"}
    if len(versions) > 1:
        return {"state": "unlinked", "graphVersion": None,
                "reason": "the record's code digest matches several graph versions (%s)"
                          % ", ".join(versions)}
    return {"state": "unlinked", "graphVersion": None,
            "reason": "the record carries no graph version and its code digest matches "
                      "no analyzed version, so it cannot be tied to a graph"}


def import_run(store, record, source_path=None):
    """Validate, link and store a run record. Returns the stored record."""
    rec = normalize(record)
    rec["link"] = link(store, rec)
    rec["importedAt"] = now_iso()
    if source_path:
        rec["importedFrom"] = os.path.abspath(source_path).replace("\\", "/")
    unresolved = 0
    snapshot = store.load_snapshot(rec["link"]["graphVersion"])
    known = {n["id"] for n in snapshot["nodes"]} if snapshot else set()
    for obs in rec["observations"]:
        if snapshot is None:
            continue
        if not obs.get("node") and obs.get("locator"):
            found = _locate(snapshot, obs["locator"])
            if found:
                obs["node"] = found
                obs["resolvedBy"] = "locator"
        if not obs.get("node") or obs["node"] not in known:
            obs["unknownNode"] = True
            unresolved += 1
    for art in rec["artifacts"]:
        path = art.get("path")
        if path:
            base = os.path.dirname(source_path) if source_path else store.root
            full = path if os.path.isabs(path) else os.path.join(base, path)
            art["available"] = os.path.exists(full)
            art["resolvedPath"] = os.path.abspath(full).replace("\\", "/")
    rec["importSummary"] = {"observations": len(rec["observations"]),
                            "unresolvedObservations": unresolved}
    if snapshot is not None and not (rec.get("entry") or {}).get("key"):
        rec["entry"] = dict(rec.get("entry") or {}, key=snapshot["entry"]["key"])
    store.save_run(rec)
    return rec


def header(rec):
    obs = rec.get("observations") or []
    return {"runId": rec["runId"], "label": rec.get("label", ""),
            "status": rec.get("status", "ok"), "startedAt": rec.get("startedAt"),
            "durationMs": rec.get("durationMs"), "entry": (rec.get("entry") or {}).get("key"),
            "graphVersion": (rec.get("link") or {}).get("graphVersion"),
            "link": rec.get("link"), "codeVersion": rec.get("codeVersion"),
            "observations": len(obs),
            "failedObservations": sum(1 for o in obs if o.get("status") == "failed"),
            "coverage": (rec.get("coverage") or {}).get("mode", "partial"),
            "artifacts": rec.get("artifacts") or [], "importedAt": rec.get("importedAt")}


def preview(rec, key):
    """One image preview of a run (a PNG, base64), as named by an output's ``preview.key``."""
    data = (rec.get("previews") or {}).get(key)
    if not isinstance(data, str):
        raise FlowReviewError("not-found", "run %s has no preview %s" % (rec.get("runId"), key),
                              runId=rec.get("runId"), key=key)
    return {"runId": rec.get("runId"), "key": key, "mime": "image/png", "base64": data}


def without_previews(rec):
    """The record as queries return it: the pictures are left out and counted instead."""
    if not rec.get("previews"):
        return rec
    out = dict(rec)
    out["previewCount"] = len(out.pop("previews"))
    return out


def observed_nodes(rec):
    return {o["node"]: o for o in rec.get("observations") or []
            if o.get("node") and not o.get("unknownNode")}


def overlay(rec, snapshot):
    """Observation state per node of ``snapshot`` for one run."""
    link_info = rec.get("link") or {}
    version = link_info.get("graphVersion")
    base = {"runId": rec["runId"], "label": rec.get("label", ""),
            "runGraphVersion": version, "graphVersion": snapshot["graphVersion"]}
    # a project graph holds the graphs of its entries: a run of one of them is a run of those nodes
    if version != snapshot["graphVersion"] and version not in (snapshot.get("contains") or {}).values():
        base.update(applies=False, nodes={},
                    reason=("this run belongs to graph %s; open that version to see it on its graph"
                            % version) if version else
                    ("this run is not tied to any graph version: %s" % link_info.get("reason", "")))
        return base
    observed = observed_nodes(rec)
    coverage = rec.get("coverage") or {}
    traced = set(coverage.get("files") or []) if coverage.get("mode") == "line-trace" else set()
    nodes = {}
    counts = {"observed": 0, "not-executed": 0, "unobserved": 0, "failed": 0}
    for node in snapshot["nodes"]:
        obs = observed.get(node["id"])
        if obs is not None:
            item = {"state": "observed", "status": obs.get("status", "ok"),
                    "count": obs.get("count", 1), "durationMs": obs.get("durationMs"),
                    "firstSeq": obs.get("firstSeq"), "doneSeq": obs.get("doneSeq"),
                    "outputs": obs.get("outputs") or {},
                    "lastOutputs": obs.get("lastOutputs") or {},
                    "derived": bool(obs.get("derived")),
                    "error": obs.get("error"), "artifacts": obs.get("artifacts") or []}
            if obs.get("outputsTruncated"):
                item["outputsTruncated"] = True
            counts["observed"] += 1
            if item["status"] == "failed":
                counts["failed"] += 1
        elif node["source"][0]["file"] in traced and node["kind"] not in ("group", "arm", "entry"):
            item = {"state": "not-executed",
                    "note": "the recorder traced this file and never reached this code"}
            counts["not-executed"] += 1
        else:
            item = {"state": "unobserved",
                    "note": "no observation was recorded for this node; "
                            "that does not mean it did not run"}
            counts["unobserved"] += 1
        nodes[node["id"]] = item
    base.update(applies=True, nodes=nodes, summary=counts,
                status=rec.get("status", "ok"), coverage=coverage.get("mode", "partial"))
    return base


def _flat(value, prefix=""):
    out = {}
    if isinstance(value, dict):
        for key in sorted(value):
            out.update(_flat(value[key], "%s%s%s" % (prefix, "." if prefix else "", key)))
    else:
        out[prefix] = value
    return out


def _inconsistencies(a, b):
    out = []
    for kind, key in (("input", "inputs"), ("param", "params"), ("environment", "environment")):
        fa, fb = _flat(a.get(key) or {}), _flat(b.get(key) or {})
        for name in sorted(set(fa) | set(fb)):
            va, vb = fa.get(name, "<absent>"), fb.get(name, "<absent>")
            if canonical_json(va) != canonical_json(vb):
                out.append({"kind": kind, "name": name, "a": va, "b": vb})
    ca, cb = a.get("codeVersion") or {}, b.get("codeVersion") or {}
    if ca.get("contentDigest") != cb.get("contentDigest") or ca.get("commit") != cb.get("commit"):
        def label(v):
            # same commit on both sides: what differs is the content of the analyzed files
            if ca.get("commit") and ca.get("commit") == cb.get("commit"):
                return "%s + local content %s" % (v["commit"][:8], (v.get("contentDigest") or "")[:8])
            return (v.get("commit") or "")[:12] or "content " + (v.get("contentDigest") or "")[:8]

        out.append({"kind": "code", "name": "codeVersion", "a": label(ca), "b": label(cb),
                    "note": "expected when the two runs are of different code versions"})
    ea, eb = (a.get("entry") or {}).get("key"), (b.get("entry") or {}).get("key")
    if ea != eb:
        out.append({"kind": "entry", "name": "entry", "a": ea, "b": eb})
    if a.get("status") != b.get("status"):
        out.append({"kind": "status", "name": "status", "a": a.get("status"), "b": b.get("status")})
    return out


def _compare_outputs(oa, ob):
    diffs = []
    comparable = False
    for name in sorted(set(oa) | set(ob)):
        sa, sb = oa.get(name), ob.get(name)
        if sa is None or sb is None:
            diffs.append({"name": name, "a": sa, "b": sb, "state": "only-a" if sb is None else "only-b"})
            continue
        da, db = sa.get("digest"), sb.get("digest")
        if da is None or db is None:
            continue
        comparable = True
        if da != db:
            diffs.append({"name": name, "a": sa, "b": sb, "state": "different"})
    return comparable, diffs


def compare(store, run_a, run_b):
    """Side-by-side comparison of two stored runs."""
    a = store.load_run(run_a) if isinstance(run_a, str) else run_a
    b = store.load_run(run_b) if isinstance(run_b, str) else run_b
    ga = (a.get("link") or {}).get("graphVersion")
    gb = (b.get("link") or {}).get("graphVersion")
    snap_a = store.load_snapshot(ga)
    snap_b = store.load_snapshot(gb)
    labels = {}
    static_order = {}
    for snap in (snap_b, snap_a):
        if snap is None:
            continue
        for i, node in enumerate(snap["nodes"]):
            labels[node["id"]] = node
            static_order[node["id"]] = i
    oa, ob = observed_nodes(a), observed_nodes(b)
    rows = []
    for nid in set(oa) | set(ob):
        xa, xb = oa.get(nid), ob.get(nid)
        node = labels.get(nid)
        row = {"node": nid, "label": node["label"] if node else nid,
               "kind": node["kind"] if node else None,
               "file": node["source"][0]["file"] if node else None,
               "line": node["source"][0]["line"] if node else None,
               "inA": xa is not None, "inB": xb is not None, "diffs": []}
        # order by when a node's outputs became available (a call site finishes after
        # the steps inside the function it calls), falling back to static order
        seq = None
        for x in (xa, xb):
            if x is not None and seq is None:
                seq = x.get("doneSeq") if x.get("doneSeq") is not None else x.get("firstSeq")
        row["_rank"] = (0, seq) if seq is not None else (1, static_order.get(nid, 1 << 30))
        if xa is None or xb is None:
            row["state"] = "only-a" if xb is None else "only-b"
        else:
            comparable, diffs = _compare_outputs(xa.get("outputs") or {}, xb.get("outputs") or {})
            row["diffs"] = diffs
            real = [d for d in diffs if d["state"] == "different"]
            if xa.get("status", "ok") != xb.get("status", "ok"):
                real.append({"name": "<status>", "a": {"repr": xa.get("status")},
                             "b": {"repr": xb.get("status")}, "state": "different"})
                row["diffs"] = diffs + real[-1:]
            if xa.get("count", 1) != xb.get("count", 1):
                item = {"name": "<times executed>", "a": {"repr": str(xa.get("count", 1))},
                        "b": {"repr": str(xb.get("count", 1))}, "state": "different"}
                real.append(item)
                row["diffs"] = row["diffs"] + [item]
            if real:
                row["state"] = "different"
            elif comparable:
                row["state"] = "same"
            else:
                row["state"] = "not-comparable"
        row["a"] = {"status": xa.get("status", "ok"), "count": xa.get("count", 1),
                    "durationMs": xa.get("durationMs"), "outputs": xa.get("outputs") or {}} if xa else None
        row["b"] = {"status": xb.get("status", "ok"), "count": xb.get("count", 1),
                    "durationMs": xb.get("durationMs"), "outputs": xb.get("outputs") or {}} if xb else None
        rows.append(row)
    rows.sort(key=lambda r: (r["_rank"], r["node"]))
    for i, row in enumerate(rows):
        row["order"] = i
        del row["_rank"]
    earliest = None
    for row in rows:
        if row["state"] == "different":
            earliest = {"node": row["node"], "label": row["label"], "order": row["order"],
                        "file": row["file"], "line": row["line"],
                        "outputs": [d["name"] for d in row["diffs"] if d["state"] == "different"],
                        "graphVersionA": ga, "graphVersionB": gb,
                        "note": "earliest difference among nodes observed in both runs; "
                                "nodes that were not observed are not ruled out"}
            break
    result = None
    ra, rb = a.get("result"), b.get("result")
    if ra is not None or rb is not None:
        result = {"a": ra, "b": rb,
                  "state": "same" if canonical_json(ra) == canonical_json(rb) else "different"}
    counts = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    return {
        "a": header(a), "b": header(b), "graphA": ga, "graphB": gb,
        "sameGraph": ga is not None and ga == gb,
        "inconsistencies": _inconsistencies(a, b),
        "nodes": rows, "earliestDifference": earliest, "result": result,
        "summary": counts,
        "scope": "This compares what these two runs recorded. It is evidence for this "
                 "scenario only, not a proof for all inputs.",
    }
