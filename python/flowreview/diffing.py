"""Compare two graph snapshots and say what still needs behavioral evidence.

A static difference is only ever an *implementation* difference. Whether
behavior changed is unknown until a run of the new version has been observed,
and even then only for the recorded scenario (spec sections 3 F4 and 5).
"""

from __future__ import annotations

from .model import canonical_json

PENDING_TEXT = {
    "en": "Implementation changed, behavior not yet verified",
    "zh": "实现已变，行为待验证",
}


def _brief(node):
    src = (node.get("source") or [{}])[0]
    return {"id": node["id"], "label": node["label"], "kind": node["kind"],
            "path": node["path"], "flow": node["flow"], "parent": node.get("parent"),
            "file": src.get("file"), "line": src.get("line"), "endLine": src.get("endLine")}


def _knobs(node):
    out = {}
    for p in node.get("params") or []:
        if p["origin"] == "literal":
            continue
        value = p.get("value", p.get("code", p.get("default")))
        out.setdefault(p["name"], []).append(value)
    return out


def _param_changes(old, new):
    a, b = _knobs(old), _knobs(new)
    changes = []
    for name in sorted(set(a) | set(b)):
        if canonical_json(a.get(name)) != canonical_json(b.get(name)):
            changes.append({"name": name,
                            "before": a.get(name, [None])[0] if name in a else None,
                            "after": b.get(name, [None])[0] if name in b else None,
                            "inBefore": name in a, "inAfter": name in b})
    return changes


def _import_changes(old, new):
    a, b = old.get("imports") or {}, new.get("imports") or {}
    return [{"name": name, "before": a.get(name), "after": b.get(name)}
            for name in sorted(set(a) | set(b)) if a.get(name) != b.get(name)]


def _noted(a, b, key):
    """Do both sides say ``key`` and differ in it? A graph made before the analyzer noted
    what names are bound to says nothing about it, which is not a difference."""
    return key in a and key in b and a[key] != b[key]


def diff_snapshots(old, new):
    """Diff ``old`` -> ``new``. Only nodes/edges that differ are listed."""
    # comment-derived groups are an interpretation layer, not implementation
    old_nodes = {n["id"]: n for n in old["nodes"] if n["kind"] != "group"}
    new_nodes = {n["id"]: n for n in new["nodes"] if n["kind"] != "group"}
    nodes = {}
    for nid, node in new_nodes.items():
        before = old_nodes.get(nid)
        if before is None:
            nodes[nid] = {"status": "added", "reasons": ["added"], "after": _brief(node)}
            continue
        reasons = []
        if before["digest"].get("code") != node["digest"].get("code"):
            reasons.append("code")
        if before["digest"].get("params") != node["digest"].get("params"):
            reasons.append("params")
        if _noted(before["digest"], node["digest"], "imports"):
            reasons.append("imports")
        if reasons:
            item = {"status": "changed", "reasons": reasons, "before": _brief(before),
                    "after": _brief(node)}
            if "code" in reasons:
                item["codeBefore"] = before.get("code", "")
                item["codeAfter"] = node.get("code", "")
            changes = _param_changes(before, node)
            if changes:
                item["paramChanges"] = changes
            if "imports" in reasons:
                item["importChanges"] = _import_changes(before, node)
            nodes[nid] = item
        elif before["digest"].get("impl") != node["digest"].get("impl") \
                or _noted(before["digest"], node["digest"], "importsAll"):
            nodes[nid] = {"status": "contains-change", "reasons": ["inner"],
                          "after": _brief(node)}
    for nid, node in old_nodes.items():
        if nid not in new_nodes:
            nodes[nid] = {"status": "removed", "reasons": ["removed"], "before": _brief(node)}

    old_edges = {e["id"]: e for e in old["edges"]}
    new_edges = {e["id"]: e for e in new["edges"]}
    edges = {}
    for eid, edge in new_edges.items():
        if eid not in old_edges:
            edges[eid] = {"status": "added", "edge": edge}
        elif edge["kind"] == "data" and sorted(edge.get("vars") or []) != \
                sorted(old_edges[eid].get("vars") or []):
            edges[eid] = {"status": "changed", "edge": edge,
                          "before": old_edges[eid].get("vars"), "after": edge.get("vars")}
    for eid, edge in old_edges.items():
        if eid not in new_edges:
            edges[eid] = {"status": "removed", "edge": edge}

    old_flows = {f["id"]: f for f in old["flows"]}
    new_flows = {f["id"]: f for f in new["flows"]}
    flows = {}
    for fid, flow in new_flows.items():
        if fid not in old_flows:
            flows[fid] = {"status": "added", "key": flow["key"]}
        elif old_flows[fid]["digest"] != flow["digest"] or _noted(old_flows[fid], flow, "imports"):
            flows[fid] = {"status": "changed", "key": flow["key"]}
    for fid, flow in old_flows.items():
        if fid not in new_flows:
            flows[fid] = {"status": "removed", "key": flow["key"]}

    def count(mapping, status):
        return sum(1 for v in mapping.values() if v["status"] == status)

    summary = {
        "identical": old["graphVersion"] == new["graphVersion"],
        "topologyChanged": bool(count(nodes, "added") or count(nodes, "removed")
                                or any(v["status"] != "changed" for v in edges.values())),
        "nodesAdded": count(nodes, "added"), "nodesRemoved": count(nodes, "removed"),
        "nodesChanged": count(nodes, "changed"),
        "nodesContainingChange": count(nodes, "contains-change"),
        "edgesAdded": count(edges, "added"), "edgesRemoved": count(edges, "removed"),
        "edgesChanged": count(edges, "changed"),
        "flowsAdded": count(flows, "added"), "flowsRemoved": count(flows, "removed"),
        "flowsChanged": count(flows, "changed"),
    }
    return {"from": old["graphVersion"], "to": new["graphVersion"],
            "entry": new["entry"]["key"], "nodes": nodes, "edges": edges,
            "flows": flows, "summary": summary,
            "note": "Static comparison: these are implementation differences. "
                    "Behavior is unknown until a run of the new version is observed."}


def verification(diff, observed_by_node):
    """Verification state for every changed or added node of ``diff``.

    ``observed_by_node`` maps node id -> list of run ids (runs linked to the
    *new* graph version) that observed the node.
    """
    out = {}
    for nid, item in diff["nodes"].items():
        if item["status"] not in ("changed", "added"):
            continue
        runs = sorted(observed_by_node.get(nid, []))
        if runs:
            out[nid] = {"state": "observed", "runs": runs,
                        "text": "Implementation changed; observed in %d run(s) of this "
                                "version (recorded scenario only)" % len(runs)}
        else:
            out[nid] = {"state": "pending", "runs": [],
                        "text": PENDING_TEXT["en"], "textZh": PENDING_TEXT["zh"]}
    return out
