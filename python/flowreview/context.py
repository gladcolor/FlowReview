"""The bridge between the canvas and an AI assistant.

``build`` turns a selection on the graph into a self-contained context a user
can preview and paste into any assistant. ``parse_refs`` / ``resolve`` turn the
reference tokens in the assistant's answer back into graph objects.

Contexts are local by default (the selection and its direct neighbours) and
carry summaries only - never raw data or whole files.
"""

from __future__ import annotations

import re

from . import query, reviews, runs
from .codeversion import describe
from .model import FlowReviewError

REF_TYPES = ("node", "edge", "graph", "run", "obs", "review", "exp")
REF_RE = re.compile(
    r"\[\[fr:(node|edge|graph|run|obs|review|exp):([A-Za-z0-9_\-./]+?)"
    r"(?:@(g_[0-9a-f]{6,64}))?(?:\|([^\]\n]{0,200}))?\]\]")

DEFAULT_OPTIONS = {"includeCode": True, "neighbors": 1, "maxCodeLines": 60,
                   "includeReviews": True, "includeChange": True}


def format_ref(ref_type, object_id, graph_version=None, label=None):
    if ref_type not in REF_TYPES:
        raise FlowReviewError("ref-invalid", "unknown reference type %s" % ref_type)
    text = "[[fr:%s:%s" % (ref_type, object_id)
    if graph_version:
        text += "@" + graph_version
    if label:
        text += "|" + label.replace("]", ")").replace("\n", " ")[:120]
    return text + "]]"


def parse_refs(text):
    """All reference tokens in ``text``, in order."""
    out = []
    for m in REF_RE.finditer(text or ""):
        out.append({"type": m.group(1), "id": m.group(2), "graphVersion": m.group(3),
                    "label": m.group(4), "start": m.start(), "end": m.end(), "token": m.group(0)})
    return out


def _find_versions(store, node_or_edge_id, kind):
    """Entries whose *current* graph contains the object (used when no version is given)."""
    hits = []
    for key, entry in store.entries().items():
        snap = store.load_snapshot(entry.get("current"))
        if snap is None:
            continue
        pool = snap["nodes"] if kind == "node" else snap["edges"]
        if any(o["id"] == node_or_edge_id for o in pool):
            hits.append((key, snap))
    return hits


def _entry_of_version(store, version):
    for key, entry in store.entries().items():
        if entry.get("current") == version or (entry.get("baseline") or {}).get("graphVersion") == version:
            return key
        if any(h["graphVersion"] == version for h in entry.get("history", [])):
            return key
    return None


def resolve(store, token):
    """Resolve one reference. Never raises for a bad reference: reports it."""
    refs = parse_refs(token) if isinstance(token, str) else [token]
    if not refs:
        return {"status": "invalid", "token": token,
                "message": "not a reference token; expected [[fr:<type>:<id>@<graphVersion>]]"}
    ref = refs[0]
    out = {"status": "ok", "ref": {k: ref.get(k) for k in ("type", "id", "graphVersion", "label")}}
    rtype, rid, version = ref["type"], ref["id"], ref.get("graphVersion")

    def missing(message):
        out.update(status="missing", message=message)
        return out

    if rtype in ("node", "edge"):
        if version:
            snap = store.load_snapshot(version)
            if snap is None:
                return missing("graph version %s is not in this store" % version)
            entry_key = snap["entry"]["key"]
        else:
            hits = _find_versions(store, rid, rtype)
            if not hits:
                return missing("no current graph contains %s %s (and the reference names no version)"
                               % (rtype, rid))
            entry_key, snap = hits[0]
            version = snap["graphVersion"]
        pool = snap["nodes"] if rtype == "node" else snap["edges"]
        obj = next((o for o in pool if o["id"] == rid), None)
        if obj is None:
            return missing("%s %s does not exist in graph %s" % (rtype, rid, version))
        entry = store.entries().get(entry_key, {})
        current = entry.get("current")
        out.update(entry=entry_key, graphVersion=version, isCurrent=version == current,
                   currentGraph=current)
        if rtype == "node":
            out["node"] = query.brief(obj)
        else:
            out["edge"] = {k: obj[k] for k in ("id", "kind", "from", "to", "label")}
        if version != current:
            out["status"] = "stale"
            cur = store.load_snapshot(current)
            counterpart = None
            if cur is not None:
                cpool = cur["nodes"] if rtype == "node" else cur["edges"]
                counterpart = next((o for o in cpool if o["id"] == rid), None)
            if counterpart is None:
                out["current"] = {"exists": False}
                out["message"] = ("refers to historical graph %s; this %s no longer exists in the "
                                  "current graph %s" % (version, rtype, current))
            else:
                changed = rtype == "node" and (
                    counterpart["digest"].get("code") != obj["digest"].get("code") or
                    counterpart["digest"].get("params") != obj["digest"].get("params") or
                    ("imports" in counterpart["digest"] and "imports" in obj["digest"]
                     and counterpart["digest"]["imports"] != obj["digest"]["imports"]))
                out["current"] = {"exists": True, "changed": bool(changed)}
                out["message"] = ("refers to historical graph %s; the %s still exists in the current "
                                  "graph %s%s" % (version, rtype, current,
                                                  " but its implementation has changed" if changed else ""))
        return out
    if rtype == "graph":
        snap = store.load_snapshot(rid)
        if snap is None:
            return missing("graph version %s is not in this store" % rid)
        entry_key = snap["entry"]["key"]
        current = store.entries().get(entry_key, {}).get("current")
        out.update(entry=entry_key, graphVersion=rid, isCurrent=rid == current, currentGraph=current)
        if rid != current:
            out["status"] = "stale"
            out["message"] = "historical graph version; the current one is %s" % current
        return out
    if rtype in ("run", "obs"):
        run_id, _, node_id = rid.partition("/")
        try:
            rec = store.load_run(run_id)
        except FlowReviewError:
            return missing("run %s is not in this store" % run_id)
        link = rec.get("link") or {}
        out.update(run=runs.header(rec), graphVersion=link.get("graphVersion"),
                   entry=(rec.get("entry") or {}).get("key") or _entry_of_version(store, link.get("graphVersion")))
        if link.get("state") == "unlinked":
            out["message"] = "this run is not tied to a graph version: %s" % link.get("reason")
        if rtype == "obs":
            obs = runs.reached_nodes(rec, store.load_snapshot(link.get("graphVersion"))).get(node_id)
            out["nodeId"] = node_id
            if obs is None:
                out["status"] = "missing"
                out["message"] = ("run %s has no observation for node %s (unobserved is not the "
                                  "same as not executed)" % (run_id, node_id))
            else:
                out["observation"] = obs
        return out
    if rtype == "review":
        rec = next((r for r in store.load_reviews() if r["id"] == rid), None)
        if rec is None:
            return missing("review record %s is not in this store" % rid)
        out.update(review=rec, entry=rec["entry"], graphVersion=rec["link"].get("graphVersion"),
                   nodeId=rec["target"]["id"] if rec["target"]["type"] == "node" else None)
        if rec["link"]["state"] != "attached":
            out["message"] = "this record is waiting to be re-associated: %s" % rec["link"].get("reason", "")
        return out
    if rtype == "exp":
        exp = next((e for e in store.load_experiments() if e["id"] == rid), None)
        if exp is None:
            return missing("experiment %s is not in this store" % rid)
        out.update(experiment=exp, entry=exp["entry"], nodeId=exp["node"],
                   graphVersion=store.entries().get(exp["entry"], {}).get("current"))
        return out
    return missing("unsupported reference type")


def _fmt_value(summary, limit=160):
    if not isinstance(summary, dict):
        return str(summary)[:limit]
    text = summary.get("repr")
    if text is None:
        text = "<%s>" % summary.get("type", "value")
    text = str(text)
    if len(text) > limit:
        text = text[:limit - 1] + "…"
    extra = []
    if summary.get("shape") is not None:
        extra.append("shape=%s" % (summary["shape"],))
    elif summary.get("len") is not None:
        extra.append("len=%s" % summary["len"])
    if summary.get("digest"):
        extra.append("digest=%s" % str(summary["digest"]).split(":", 1)[-1][:12])
    return text + (" (%s)" % ", ".join(extra) if extra else "")


def _param_text(p):
    value = p.get("value", p.get("code", p.get("default")))
    text = "`%s` = %r" % (p["name"], value)
    if p["origin"] == "env":
        text = "environment variable `%s` (default %r)" % (p["name"][4:], p.get("default"))
        if p.get("note"):
            text += " - " + p["note"]
    elif p["origin"] == "constant" and p.get("source"):
        text += " (%s:%s)" % (p["source"]["file"], p["source"]["line"])
    return text


def build(store, entry_key, selection, question="", run_ids=None, options=None, graph_version=None):
    """Assemble the context for a question about ``selection`` (node/edge ids)."""
    opts = dict(DEFAULT_OPTIONS)
    opts.update(options or {})
    entry_key = store.resolve_entry(entry_key)
    entry = store.entry(entry_key)
    version = graph_version or entry.get("current")
    snapshot = store.load_snapshot(version)
    if snapshot is None:
        raise FlowReviewError("snapshot-missing", "graph %s is not in the store" % version)
    nodes = query.node_map(snapshot)
    edges = {e["id"]: e for e in snapshot["edges"]}
    flows = {f["id"]: f for f in snapshot["flows"]}
    selection = [s for s in (selection or []) if s]
    unknown = [s for s in selection if s not in nodes and s not in edges]
    if unknown:
        raise FlowReviewError("node-missing", "not in graph %s: %s" % (version, ", ".join(unknown)))
    if not selection:
        raise FlowReviewError("query-invalid", "select at least one node or edge")
    run_records = [store.load_run(r) for r in (run_ids or [])]
    diff = query.baseline_diff(store, entry_key, snapshot) if version == entry.get("current") else None
    base = entry.get("baseline")

    def ref(nid):
        return format_ref("node", nid, version)

    lines = ["# Flow Review context", ""]
    if question:
        lines += ["**Question:** " + question.strip(), ""]
    lines.append("- Entry: `%s`" % entry_key)
    lines.append("- Graph version: %s%s" % (format_ref("graph", version),
                                           "" if version == entry.get("current") else
                                           " (historical; current is %s)" % entry.get("current")))
    lines.append("- Code version: %s" % describe(snapshot.get("codeVersion")))
    if base:
        lines.append("- Baseline: %s, confirmed by %s on %s%s" % (
            format_ref("graph", base["graphVersion"]), base["confirmedBy"], base["confirmedAt"][:10],
            (" - " + base["note"]) if base.get("note") else ""))
        if diff and not diff.get("missing"):
            s = diff["summary"]
            lines.append("- Since baseline: %d node(s) changed, %d added, %d removed%s" % (
                s["nodesChanged"], s["nodesAdded"], s["nodesRemoved"],
                "" if s["topologyChanged"] else " (topology unchanged)"))
    else:
        lines.append("- Baseline: none confirmed yet")
    lines += ["", "## Selected objects", ""]
    gaps = []
    json_objs = []
    for sid in selection:
        if sid in edges:
            edge = edges[sid]
            lines.append("### %s edge %s" % (edge["kind"], format_ref("edge", sid, version)))
            lines.append("- From %s `%s` to %s `%s`" % (ref(edge["from"]), nodes[edge["from"]]["label"],
                                                       ref(edge["to"]), nodes[edge["to"]]["label"]))
            if edge.get("vars"):
                lines.append("- Carries: %s" % ", ".join("`%s`" % v for v in edge["vars"]))
            lines.append("- Basis: static analysis (certainty: %s)" % edge.get("certainty", "static"))
            lines.append("")
            json_objs.append({"type": "edge", "edge": edge})
            continue
        node = nodes[sid]
        src = node["source"][0]
        flow = flows[node["flow"]]
        lines.append("### %s `%s`" % (ref(sid), node["label"]))
        lines.append("- Kind: %s in `%s` - %s:%d-%d" % (node["kind"], flow["key"], src["file"],
                                                       src["line"], src["endLine"]))
        if node.get("title"):
            lines.append("- Described as: %s _(from %s)_" % (node["title"], node.get("titleBasis") or "source"))
        cert = node["certainty"]
        if cert != "static":
            why = [c.get("note", "") for c in node["calls"]
                   if c["resolution"] in ("dynamic", "unresolved") or c.get("certainty") == "inferred"]
            lines.append("- Static certainty: **%s**%s" % (cert, (" - " + "; ".join(w for w in why if w))
                                                           if any(why) else ""))
        if node.get("condition"):
            lines.append("- Condition: `%s`" % node["condition"])
        if node["reads"]:
            lines.append("- Reads: %s" % ", ".join("`%s`" % r for r in node["reads"]))
        if node["writes"]:
            lines.append("- Writes: %s" % ", ".join("`%s`" % w for w in node["writes"]))
        if node["mutates"]:
            via = node.get("mutatesVia") or {}
            lines.append("- Mutates in place: %s" % ", ".join(
                "`%s`%s" % (m, " (inside `%s`)" % via[m] if m in via else "") for m in node["mutates"]))
        calls = [c for c in node["calls"] if c["resolution"] in ("project", "dynamic", "unresolved")
                 or c.get("candidates")]
        for c in calls[:12]:
            target = c.get("target") or "?"
            extra = " - " + c["note"] if c.get("note") else ""
            lines.append("- Calls `%s` -> %s (%s)%s" % (c["expr"], target, c["resolution"], extra))
        external = sorted({c.get("target") or c["expr"] for c in node["calls"]
                           if c["resolution"] == "external"})
        if external:
            lines.append("- External (black-box) calls: %s" % ", ".join("`%s`" % e for e in external[:15]))
        knobs = [p for p in node["params"] if p["origin"] != "literal"]
        if knobs:
            lines.append("- Parameters in effect: " + "; ".join(_param_text(p) for p in knobs[:15]))
        loose = [p["value"] for p in node["params"] if p["origin"] == "literal"]
        if loose:
            lines.append("- Literal numbers in the code: %s" % ", ".join(repr(v) for v in loose))
        for io in node["io"]:
            lines.append("- Data %s: `%s` via `%s` (%s)" % (io["mode"], io.get("target"), io["api"],
                                                          io["certainty"]))
        if opts["includeChange"] and diff and not diff.get("missing"):
            item = diff["nodes"].get(sid)
            if item is None:
                lines.append("- Change vs baseline: unchanged")
            else:
                ver = diff["verification"].get(sid)
                lines.append("- Change vs baseline: **%s** (%s)%s" % (
                    item["status"], ", ".join(item["reasons"]),
                    " - " + ver["text"] if ver else ""))
                if item.get("paramChanges"):
                    for ch in item["paramChanges"]:
                        lines.append("  - parameter `%s`: %r -> %r" % (ch["name"], ch["before"], ch["after"]))
                for ch in item.get("importChanges") or []:
                    lines.append("  - the name `%s` is now bound to `%s` (it was `%s`); the step's text "
                                 "is as it was" % (ch["name"], ch["after"], ch["before"]))
                if item.get("codeBefore") is not None and opts["includeCode"]:
                    lines += ["  - code at baseline:", "", "```python"]
                    lines += item["codeBefore"].split("\n")[:opts["maxCodeLines"]]
                    lines += ["```", ""]
                if ver and ver["state"] == "pending":
                    gaps.append("%s changed since the baseline and no run of graph %s has observed it."
                                % (ref(sid), version))
        if opts["includeCode"] and node.get("code"):
            code = node["code"].split("\n")
            lines += ["- Code (static evidence, %s:%d):" % (src["file"], src["line"]), "", "```python"]
            lines += code[:opts["maxCodeLines"]]
            if len(code) > opts["maxCodeLines"]:
                lines.append("# ... %d more lines" % (len(code) - opts["maxCodeLines"]))
            lines += ["```", ""]
        depth = int(opts.get("neighbors") or 0)
        if depth > 0 and node["kind"] != "entry":
            nb = query.neighbors(snapshot, sid, "both", "data", depth)
            if nb["upstream"]:
                lines.append("- Data comes from: " + "; ".join(
                    "%s `%s` (%s)" % (ref(u["id"]), u["label"], ", ".join(u.get("vars", [])))
                    for u in nb["upstream"][:10]))
            if nb["downstream"]:
                lines.append("- Data goes to: " + "; ".join(
                    "%s `%s` (%s)" % (ref(d["id"]), d["label"], ", ".join(d.get("vars", [])))
                    for d in nb["downstream"][:10]))
        observed_any = False
        for rec in run_records:
            ov = runs.overlay(rec, snapshot)
            tag = format_ref("run", rec["runId"])
            if not ov["applies"]:
                obs = runs.observed_nodes(rec).get(sid)
                if obs is None:
                    lines.append("- Run %s (%s): recorded for graph %s - no observation for this node id"
                                 % (tag, rec.get("label", ""), ov["runGraphVersion"]))
                else:
                    lines.append("- Run %s (%s), recorded for graph %s (not this version):"
                                 % (tag, rec.get("label", ""), ov["runGraphVersion"]))
                    for name, summary in sorted((obs.get("outputs") or {}).items()):
                        lines.append("  - `%s` = %s" % (name, _fmt_value(summary)))
                    for name, summary in sorted((obs.get("lastOutputs") or {}).items()):
                        lines.append("  - `%s`, last recorded value = %s" % (name, _fmt_value(summary)))
                continue
            state = ov["nodes"].get(sid, {"state": "unobserved"})
            if state.get("unproven"):
                lines.append("- Run %s (%s): %s." % (tag, rec.get("label", ""), runs.UNPROVEN))
                continue
            if state["state"] == "observed":
                observed_any = True
                lines.append("- Run %s (%s): observed, status %s, executed %s time(s) %s" % (
                    tag, rec.get("label", ""), state["status"], state["count"],
                    format_ref("obs", "%s/%s" % (rec["runId"], sid))))
                for name, summary in sorted(state["outputs"].items()):
                    lines.append("  - `%s` = %s" % (name, _fmt_value(summary)))
                for name, summary in sorted((state.get("lastOutputs") or {}).items()):
                    lines.append("  - `%s`, last recorded value = %s" % (name, _fmt_value(summary)))
                if state.get("error"):
                    lines.append("  - error: %s" % str(state["error"])[:300])
            else:
                lines.append("- Run %s (%s): **%s** - %s" % (tag, rec.get("label", ""),
                                                           state["state"], state.get("note", "")))
        if run_records and not observed_any:
            gaps.append("%s has no observation in the selected run(s) for this graph version." % ref(sid))
        if not run_records:
            known = query.observed_by_node(query._runs_for_entry(store, entry_key), version, snapshot).get(sid)
            if known:
                lines.append("- Run evidence available (not included): %s"
                             % ", ".join(format_ref("run", r) for r in known))
            else:
                gaps.append("%s has no run evidence for graph %s." % (ref(sid), version))
        if opts["includeReviews"]:
            for rec in reviews.list_reviews(store, entry_key, node=sid):
                prov = {"human_confirmed": "human-confirmed", "ai_inference": "AI inference",
                        "human": "human note"}.get(rec.get("provenance"), rec.get("provenance"))
                flag = "" if rec["link"]["state"] == "attached" and not rec["link"].get("targetChanged") \
                    else " [target changed since this was written]"
                lines.append("- Review %s (%s, %s, %s, by %s on %s)%s: %s" % (
                    format_ref("review", rec["id"]), rec["kind"], rec["status"], prov,
                    rec["author"], rec["createdAt"][:10], flag, rec["content"]))
        lines.append("")
        json_objs.append({"type": "node", "node": node})
    if len(run_records) == 2:
        cmp = runs.compare(store, run_records[0], run_records[1])
        lines += ["## Comparison of the two selected runs", ""]
        lines.append("- A = %s (%s), B = %s (%s)" % (format_ref("run", cmp["a"]["runId"]),
                                                    cmp["a"]["label"], format_ref("run", cmp["b"]["runId"]),
                                                    cmp["b"]["label"]))
        early = cmp["earliestDifference"]
        if early:
            lines.append("- Earliest observed difference: `%s` %s (outputs: %s)" % (
                early["label"], format_ref("node", early["node"], early["graphVersionB"] or version),
                ", ".join(early["outputs"])))
        else:
            lines.append("- No difference among the nodes observed in both runs.")
        for inc in cmp["inconsistencies"][:12]:
            lines.append("- Not held equal - %s `%s`: %r vs %r" % (inc["kind"], inc["name"],
                                                                 inc["a"], inc["b"]))
        lines.append("- Scope: %s" % cmp["scope"])
        lines.append("")
    lines += ["## Evidence gaps", ""]
    if gaps:
        lines += ["- " + g for g in gaps]
    else:
        lines.append("- None detected for the selected objects.")
    cli = 'python "<flowreview_cli.py>" --root "%s"' % store.root.replace("\\", "/")
    lines += ["", "## How to answer", "",
              "- Cite graph objects with the tokens shown above, e.g. `%s`. "
              "They are clickable in VS Code and resolve to this exact graph version."
              % format_ref("node", next((s for s in selection if s in nodes), selection[0]), version),
              "- Say what each claim rests on: static analysis of source, an observed run, your own "
              "inference, or a human-confirmed expectation.",
              "- If the evidence above cannot settle the question, say so and name the run or record "
              "that would. A static difference is not proof of a behavioral difference.",
              "- More detail is available without running any project code: `%s node <id>`, "
              "`neighbors <id>`, `evidence <id>`, `status` (see `.flowreview/README.md`)." % cli, ""]
    markdown = "\n".join(lines)
    return {"markdown": markdown, "graphVersion": version, "entry": entry_key,
            "selection": selection, "runs": [r["runId"] for r in run_records], "gaps": gaps,
            "json": {"question": question, "entry": entry_key, "graphVersion": version,
                     "objects": json_objs},
            "stats": {"characters": len(markdown), "objects": len(selection),
                      "containsRawData": False}}
