"""The whole project as one graph.

The top of the same structure every other level has: the project opens into
its entry points, an entry into its stages and steps, a call into another
function. The project graph is put together from the graphs of the entries a
scan finds (``scan.py``): their functions, nodes and edges are merged (a
function reached from two entries is one function), and a root flow is added
whose steps are the entries, each a call to its function.

At the top level the steps are alternatives, not a sequence: nothing says an
entry runs before another. The root therefore carries the flag ``project``,
and no order is implied between its steps.

``contains`` maps every entry to the graph version it has on its own, so that
a run recorded for one entry can be shown on the project graph too: the nodes
are the same nodes.
"""

from __future__ import annotations

import os
import sys

from . import analyzer, scan
from .codeversion import code_version
from .model import (GRAPH_SCHEMA, VERSION, FlowReviewError, canonical_json, now_iso, sha,
                    short_id)

PROJECT_KEY = ":project"
MAX_ENTRIES = 16


#: Names that say nothing about what an entry does.
GENERIC_NAMES = ("main", "run", "cli", "start", "app")


def is_project(entry):
    return (entry or "").strip() == PROJECT_KEY


def _minor(item, index):
    """A small function that merely nothing calls: listed, but not one of the ways in."""
    return (index > 0 and all(w["kind"] == "root" for w in item["why"])
            and item["reach"]["functions"] <= 3)


def _signature(item):
    parts = []
    for arg in item.get("signature") or []:
        parts.append(arg["name"] + ("=" + arg["default"] if "default" in arg else ""))
    return "(%s)" % ", ".join(parts)


def build(root, config=None, limit=MAX_ENTRIES):
    """Analyze the entries of the project and return them as one snapshot."""
    root = os.path.abspath(root)
    found = scan.scan(root, limit=limit, analyze=0, config=config)
    chosen = found["entries"]
    if not chosen:
        raise FlowReviewError("entry-not-found", "no function or script was found in this project")
    name = found["project"]["name"]
    fid = short_id("f_", PROJECT_KEY)
    rid = short_id("n_", PROJECT_KEY)

    flows, nodes, edges, files, diags = {}, {}, {}, {}, {}
    contains, parts, used_config = {}, [], None
    for index, item in enumerate(chosen):
        try:
            snap = analyzer.analyze(root, item["entry"], config)
        except FlowReviewError as exc:
            diags[("skipped", item["entry"])] = {
                "level": "warning", "code": "entry-skipped", "file": item["file"],
                "line": item["line"],
                "message": "%s could not be analyzed: %s" % (item["entry"], exc.to_dict().get("message"))}
            continue
        used_config = snap["analyzer"]["config"]
        contains[item["entry"]] = snap["graphVersion"]
        for flow in snap["flows"]:
            kept = flows.get(flow["id"])
            if kept is None:
                kept = flows[flow["id"]] = dict(flow, depth=flow["depth"] + 1)
            else:
                kept["depth"] = min(kept["depth"], flow["depth"] + 1)
                kept["callers"] = sorted(set(kept.get("callers") or []) | set(flow.get("callers") or []))
        for node in snap["nodes"]:
            nodes.setdefault(node["id"], node)
        for edge in snap["edges"]:
            edges.setdefault(edge["id"], edge)
        for f in snap["files"]:
            files.setdefault(f["path"], f)
        for d in snap["diagnostics"]:
            diags.setdefault((d.get("code"), d.get("file"), d.get("line"), d.get("message")), d)
        parts.append((index, item, snap))
    if not parts:
        raise FlowReviewError("entry-not-found", "none of the entries found could be analyzed",
                              tried=[c["entry"] for c in chosen])

    about = found.get("about") or {}
    first_file = parts[0][1]["file"]
    root_node = {
        "id": rid, "flow": fid, "path": PROJECT_KEY, "kind": "entry", "parent": None, "order": 0,
        "children": [], "label": name, "title": about.get("text") or "",
        "titleBasis": about.get("source") or "", "code": "",
        "source": [{"file": about.get("source") if about.get("source") in files else first_file,
                    "line": 1, "endLine": 1}],
        "comments": [], "reads": [], "writes": [], "mutates": [], "calls": [], "params": [],
        "io": [], "condition": None, "certainty": "static", "flags": ["project"],
        "digest": {"code": sha("project"), "params": "", "impl": ""},
    }
    minor_items = [(i, item, snap) for i, item, snap in parts if _minor(item, i)]
    group = None
    if len(minor_items) >= 2:
        group = {
            "id": short_id("n_", PROJECT_KEY + "/minor"), "flow": fid,
            "path": PROJECT_KEY + "/minor", "kind": "group", "parent": rid, "order": 0,
            "children": [], "label": "Functions nothing else calls",
            "title": "Small helpers, parts of an interface for other code, or code that is no longer used.",
            "titleBasis": "scan", "code": "",
            "source": [{"file": minor_items[0][1]["file"], "line": minor_items[0][1]["line"],
                        "endLine": minor_items[0][1]["line"]}],
            "comments": [], "reads": [], "writes": [], "mutates": [], "calls": [], "params": [],
            "io": [], "condition": None, "certainty": "static",
            "flags": ["interpretation", "minor"], "basis": "scan",
            "digest": {"code": sha("group"), "params": "", "impl": ""},
        }
    steps = []
    # what each file says it is for: a script whose `main` has no docstring usually says it at its top
    file_doc = {p["file"]: p.get("doc") for p in found.get("parts") or []}
    names = [item["qualname"] for _, item, _ in parts if item["qualname"]]
    for order, (index, item, snap) in enumerate(parts):
        entry_flow = next(f for f in snap["flows"] if f["id"] == snap["entry"]["flow"])
        label = item["qualname"] or item["file"]
        shown = label
        if item["qualname"] and (names.count(item["qualname"]) > 1 or item["qualname"] in GENERIC_NAMES):
            # a dozen scripts, each with a `main`: the file is what tells them apart
            shown = "%s · %s" % (os.path.splitext(os.path.basename(item["file"]))[0], item["qualname"])
        doc = item.get("doc") or ""
        if not doc and (item["kind"] != "function" or item["qualname"] in GENERIC_NAMES):
            doc = file_doc.get(item["file"]) or ""  # the file speaks for its `main`, not for any function in it
        step = {
            "id": short_id("n_", "%s/entry(%s)" % (PROJECT_KEY, item["entry"])), "flow": fid,
            "path": "%s/entry(%s)" % (PROJECT_KEY, item["entry"]), "kind": "step",
            "parent": rid, "order": 0, "children": [], "block": rid, "blockOrder": order,
            # said where it is when it does not say what it does: `main` alone tells nothing
            "label": shown, "title": doc or ("in " + item["file"]),
            "titleBasis": "docstring" if item.get("doc") else "module docstring" if doc else "location",
            "code": ("def %s%s" % (label, _signature(item))) if item["kind"] == "function" else item["file"],
            "source": [{"file": item["file"], "line": entry_flow["line"], "endLine": entry_flow["endLine"]}],
            "comments": [w["text"] for w in item["why"]],
            "reads": [], "writes": [], "mutates": [],
            "calls": [{"expr": label, "name": label, "resolution": "project", "target": item["entry"],
                       "flow": entry_flow["id"], "certainty": "static", "args": {}, "primary": True,
                       "line": item["line"]}],
            "params": [{"name": a["name"], "origin": "default", "code": a["default"]}
                       for a in item.get("signature") or [] if "default" in a],
            "io": [], "condition": None, "certainty": "static",
            "flags": ["call", "entry-point"],
            "digest": {"code": sha(item["entry"]), "params": "", "impl": entry_flow.get("digest", "")},
            "entry": {"key": item["entry"], "kind": item["kind"], "why": item["why"],
                      "reach": item["reach"], "graphVersion": snap["graphVersion"]},
        }
        if group is not None and _minor(item, index):
            step["parent"] = group["id"]
            group["children"].append(step["id"])
        else:
            root_node["children"].append(step["id"])
        steps.append(step)
        eid = short_id("e_", "call|%s|%s|call" % (step["id"], entry_flow["root"]))
        edges[eid] = {"id": eid, "kind": "call", "from": step["id"], "to": entry_flow["root"],
                      "label": "call", "semantics": "call", "certainty": "static"}
    if group is not None:
        root_node["children"].append(group["id"])
    for holder in [root_node] + ([group] if group else []):
        for i, kid in enumerate(holder["children"]):
            next(s for s in steps + ([group] if group else []) if s["id"] == kid)["order"] = i

    project_flow = {
        "id": fid, "key": PROJECT_KEY, "qualname": name, "name": name,
        "file": root_node["source"][0]["file"], "line": 1, "endLine": 1, "kind": "project",
        "doc": about.get("text") or "", "banner": [], "decorators": [], "root": rid, "depth": 0,
        "mutatesParams": [], "guards": [], "callers": [],
        "digest": sha(canonical_json(sorted(contains.items()))),
        "stats": {"nodes": 1 + len(steps) + (1 if group else 0)},
    }
    all_nodes = [root_node] + steps + ([group] if group else []) + list(nodes.values())
    all_flows = [project_flow] + sorted(flows.values(), key=lambda f: (f["depth"], f["key"]))
    all_edges = sorted(edges.values(), key=lambda e: e["id"])
    file_list = [files[p] for p in sorted(files)]
    config_used = used_config or dict(analyzer.DEFAULT_CONFIG)
    version = "g_" + sha(canonical_json({"schema": GRAPH_SCHEMA, "entry": PROJECT_KEY,
                                         "config": config_used,
                                         "contains": sorted(contains.items())}), 12)
    diagnostics = sorted(diags.values(), key=lambda d: ({"error": 0, "warning": 1}.get(d["level"], 2),
                                                        d.get("file") or "", d.get("line") or 0,
                                                        d["message"]))
    return {
        "schema": GRAPH_SCHEMA, "graphVersion": version,
        "entry": {"key": PROJECT_KEY, "file": root_node["source"][0]["file"], "qualname": name,
                  "kind": "project", "flow": fid, "root": rid},
        "createdAt": now_iso(),
        "analyzer": {"name": "flowreview", "version": VERSION,
                     "python": "%d.%d.%d" % sys.version_info[:3], "config": config_used},
        "codeVersion": code_version(root, [f["path"] for f in file_list]),
        "files": file_list, "flows": all_flows, "nodes": all_nodes, "edges": all_edges,
        "diagnostics": diagnostics,
        "contains": contains,
        "project": dict(found["project"], about=about or None, moreEntries=found.get("moreEntries", 0)),
        "stats": {
            "flows": len(all_flows), "nodes": len(all_nodes), "edges": len(all_edges),
            "dynamicCalls": sum(1 for d in diagnostics if d["code"] == "dynamic-call"),
            "unresolvedCalls": sum(1 for d in diagnostics if d["code"] == "unresolved-call"),
            "parseErrors": sum(1 for d in diagnostics if d["code"] == "parse-error"),
            "entries": len(steps),
        },
    }
