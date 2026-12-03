"""Stages: steps grouped into a higher level of the graph.

A long function is read in stages: a handful of named groups of consecutive
steps, each of which opens into its steps. The analyzer proposes the stages the
author already marked (a commented paragraph, or the paragraphs of a long
block). A person on the canvas, or an AI assistant through the command line,
can regroup a block: name a run of consecutive steps, nest stages, rename and
dissolve them.

Grouping is interpretation, not extraction. It never changes a node id, an
edge, a digest or the graph version. What people and assistants decide is kept
in ``stages.json`` in the store and laid over a snapshot when it is read
(``Store.load_snapshot``), so the canvas and every query see the same levels.

A stored stage names its first and last step by node id. Ids survive moved
and reformatted code; when a step is renamed its id changes, and the stage
falls back on the members it still finds. A stage none of whose steps is left
is reported as detached and kept in the file.
"""

from __future__ import annotations

from .model import FlowReviewError, now_iso, sha, short_id

STAGES_SCHEMA = "flowreview.stages/1"
FILE = "stages.json"
ANALYZER = "analyzer"


def label_for(members):
    """A name for steps that carry none: the project functions they call, else how they begin."""
    names = []
    for node in members:
        if node["kind"] != "step":
            continue
        for call in node.get("calls") or []:
            if call.get("resolution") == "project" and call.get("name") and call["name"] not in names:
                names.append(call["name"])
                break
    if names:
        shown = []
        for name in names:
            if shown and len(", ".join(shown + [name])) > 34:
                break
            shown.append(name)
        rest = len(names) - len(shown)
        return ", ".join(shown) + (" +%d" % rest if rest else "")
    text = " ".join(str(members[0].get("label") or "").split())
    return (text if len(text) <= 38 else text[:37] + "…") + " …"


# -- the store file -----------------------------------------------------------

def load(store):
    data = store.read_json(store.path(FILE))
    if not data:
        data = {"schema": STAGES_SCHEMA, "blocks": {}}
    data.setdefault("blocks", {})
    return data


def save(store, data):
    store.ensure()
    store.write_json(store.path(FILE), data)


# -- laying stages over a snapshot ---------------------------------------------

def _statements(snapshot, block_id):
    """The statements of a block in order, whatever groups they are shown in."""
    return sorted((n for n in snapshot["nodes"]
                   if n["kind"] != "group" and n.get("block") == block_id),
                  key=lambda n: n.get("blockOrder", 0))


def _place(records, stmts):
    """Find each stored stage among the statements. Returns (placed, lost)."""
    order = {n["id"]: i for i, n in enumerate(stmts)}
    spans, lost = [], []
    for rec in records:
        lo, hi = order.get(rec.get("first")), order.get(rec.get("last"))
        if lo is None or hi is None:
            alive = sorted(order[m] for m in rec.get("members") or [] if m in order)
            if not alive:
                lost.append((rec, "none of its steps is in the code any more"))
                continue
            lo = alive[0] if lo is None else lo
            hi = alive[-1] if hi is None else hi
        if lo > hi:
            lost.append((rec, "its first step now comes after its last"))
            continue
        spans.append((lo, hi, rec))
    spans.sort(key=lambda s: (s[0], -s[1]))
    placed, stack = [], []
    for lo, hi, rec in spans:
        while stack and stack[-1][1] < lo:
            stack.pop()
        if stack and (hi > stack[-1][1] or (lo, hi) == stack[-1][:2]):
            lost.append((rec, "it overlaps the stage `%s`" % (stack[-1][2].get("title") or "")))
            continue
        placed.append({"lo": lo, "hi": hi, "rec": rec,
                       "parent": stack[-1][2]["id"] if stack else None})
        stack.append((lo, hi, rec))
    return placed, lost


def _group_node(owner, rec, members):
    src = members[0]["source"][0]
    return {
        "id": rec["id"], "flow": owner["flow"],
        "path": "%s/stage(%s..%s)" % (owner["path"], members[0]["id"], members[-1]["id"]),
        "kind": "group", "parent": owner["id"], "order": 0, "children": [],
        "label": rec.get("title") or label_for(members),
        "title": rec.get("note") or "",
        "titleBasis": rec.get("titleBasis") or rec.get("author") or "",
        "code": "",
        "source": [{"file": src["file"],
                    "line": min(m["source"][0]["line"] for m in members),
                    "endLine": max(m["source"][0]["endLine"] for m in members)}],
        "comments": [], "reads": [], "writes": [], "mutates": [], "calls": [], "params": [],
        "io": [], "condition": None, "certainty": "static", "flags": ["interpretation"],
        "digest": {"code": sha("group"), "params": "",
                   "impl": sha("\n".join((m.get("digest") or {}).get("impl", "") for m in members))},
        "basis": rec.get("basis") or "manual",
        "author": rec.get("author") or "",
    }


def _overlay_block(snapshot, nodes, owner, records):
    """Replace the groups of one block by the stored stages. Returns (dropped ids, new nodes, lost)."""
    block_id = owner["id"]
    stmts = _statements(snapshot, block_id)
    dropped = set()
    for s in stmts:
        p = s.get("parent")
        while p and p != block_id and p in nodes and nodes[p]["kind"] == "group":
            dropped.add(p)
            p = nodes[p].get("parent")
    placed, lost = _place(records, stmts)
    usable = []
    for p in placed:
        clash = nodes.get(p["rec"]["id"])
        if clash is not None and clash["id"] not in dropped:
            lost.append((p["rec"], "its id is taken by a step"))
            continue
        usable.append(p)
    kept = {p["rec"]["id"] for p in usable}
    groups = {}
    inner = [None] * len(stmts)
    starts = {}
    for p in usable:                       # outermost first, so an inner stage overwrites
        parent = p["parent"]
        while parent is not None and parent not in kept:
            parent = next((q["parent"] for q in placed if q["rec"]["id"] == parent), None)
        p["parent"] = parent
        group = _group_node(owner, p["rec"], stmts[p["lo"]:p["hi"] + 1])
        group["parent"] = parent or block_id
        groups[group["id"]] = group
        for i in range(p["lo"], p["hi"] + 1):
            inner[i] = group["id"]
        starts.setdefault(p["lo"], []).append(p)
    children = {block_id: []}
    for gid in groups:
        children[gid] = []
    for i, s in enumerate(stmts):
        for p in starts.get(i, []):
            children[p["parent"] or block_id].append(p["rec"]["id"])
        s["parent"] = inner[i] or block_id
        children[s["parent"]].append(s["id"])
    owner["children"] = children[block_id]
    for gid, group in groups.items():
        group["children"] = children[gid]
    for holder in [owner] + list(groups.values()):
        for i, kid in enumerate(holder["children"]):
            (groups.get(kid) or nodes[kid])["order"] = i
    return dropped, list(groups.values()), lost


def _describe(snapshot, nodes, edited):
    """Give every group what its steps take in and hand on, and where it sits."""
    groups = [n for n in snapshot["nodes"] if n["kind"] == "group"]
    if not groups:
        return
    position = {n["id"]: i for i, n in enumerate(snapshot["nodes"])}
    around = {}

    def mark(gid, nid):
        around.setdefault(nid, set()).add(gid)
        for kid in nodes[nid].get("children") or []:
            if kid in nodes:
                mark(gid, kid)

    def edge(group, which):
        """First or last statement under a group."""
        cur = group
        while cur["kind"] == "group" and cur.get("children"):
            cur = nodes[cur["children"][which]]
        return cur

    reads, writes = {}, {}
    for g in groups:
        for kid in g.get("children") or []:
            if kid in nodes:
                mark(g["id"], kid)
        reads[g["id"]], writes[g["id"]] = [], []
    none = frozenset()
    for e in snapshot["edges"]:
        if e["kind"] != "data":
            continue
        a, b = around.get(e["from"], none), around.get(e["to"], none)
        if a == b:
            continue
        for gid in a - b:
            writes[gid].append((position.get(e["from"], 0), e.get("vars") or []))
        for gid in b - a:
            reads[gid].append((position.get(e["to"], 0), e.get("vars") or []))
    for g in groups:
        for field, found in (("reads", reads), ("writes", writes)):
            names = []
            for _, vars_ in sorted(found[g["id"]], key=lambda item: item[0]):
                for name in vars_:
                    if name not in names:
                        names.append(name)
            g[field] = names
        first, last = edge(g, 0), edge(g, -1)
        block_id = first.get("block")
        g["stage"] = {
            "block": block_id, "first": first["id"], "last": last["id"],
            "steps": len(g.get("children") or []),
            "author": g.get("author") or ANALYZER, "basis": g.get("basis") or "",
            "edited": block_id in edited,
        }


def apply(snapshot, data=None):
    """Lay the stored stages over ``snapshot`` (changed in place); describe every group.

    ``snapshot["stages"]`` then says which blocks were regrouped and which
    stored stages could not be placed.
    """
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    blocks = (data or {}).get("blocks") or {}
    edited, detached = {}, []
    dropped, added = set(), []
    for block_id in sorted(blocks):
        owner = nodes.get(block_id)
        if owner is None or owner["kind"] == "group":
            continue            # a block of another function, or of code that is gone
        block = blocks[block_id]
        gone, new, lost = _overlay_block(snapshot, nodes, owner, block.get("stages") or [])
        dropped |= gone
        added.extend(new)
        edited[block_id] = {"updatedBy": block.get("updatedBy"), "updatedAt": block.get("updatedAt")}
        for rec, reason in lost:
            detached.append({"id": rec.get("id"), "title": rec.get("title") or "", "block": block_id,
                             "author": rec.get("author"), "reason": reason})
    if dropped or added:
        snapshot["nodes"] = [n for n in snapshot["nodes"] if n["id"] not in dropped] + added
        nodes = {n["id"]: n for n in snapshot["nodes"]}
    _describe(snapshot, nodes, edited)
    snapshot["stages"] = {"edited": edited, "detached": detached}
    return snapshot


# -- changing the stages of a block ---------------------------------------------

def _node(snapshot, node_id):
    for n in snapshot["nodes"]:
        if n["id"] == node_id:
            return n
    raise FlowReviewError("node-missing", "node %s is not in graph %s"
                          % (node_id, snapshot["graphVersion"]))


def _span(snapshot, ids):
    """Block and statement range covered by some steps and stages of one block."""
    if not ids:
        raise FlowReviewError("stage-invalid", "name the steps to group")
    block_id, wanted = None, []
    for node_id in ids:
        node = _node(snapshot, node_id)
        if node["kind"] == "group":
            ends = [node["stage"]["first"], node["stage"]["last"]]
            block = node["stage"]["block"]
        else:
            ends, block = [node["id"]], node.get("block")
        if not block:
            raise FlowReviewError("stage-invalid", "`%s` is not a step of a block" % node["label"])
        if block_id not in (None, block):
            raise FlowReviewError(
                "stage-invalid", "these steps are not in one block: a stage groups consecutive "
                "steps of the same function body, loop body or branch arm")
        block_id = block
        wanted.extend(ends)
    stmts = _statements(snapshot, block_id)
    order = {n["id"]: i for i, n in enumerate(stmts)}
    at = [order[i] for i in wanted]
    return block_id, min(at), max(at), stmts


def _current(snapshot, block_id, data):
    """The stage records of a block as it is shown now: the stored ones, else the analyzer's."""
    stored = data["blocks"].get(block_id)
    if stored is not None:
        return [dict(rec) for rec in stored.get("stages") or []]
    stmts = _statements(snapshot, block_id)
    order = {n["id"]: i for i, n in enumerate(stmts)}
    out = []
    for g in snapshot["nodes"]:
        if g["kind"] != "group" or (g.get("stage") or {}).get("block") != block_id:
            continue
        lo, hi = order[g["stage"]["first"]], order[g["stage"]["last"]]
        out.append({"id": g["id"], "first": stmts[lo]["id"], "last": stmts[hi]["id"],
                    "members": [s["id"] for s in stmts[lo:hi + 1]],
                    "title": g["label"], "note": g.get("title") or "",
                    "titleBasis": g.get("titleBasis") or "", "author": ANALYZER,
                    "basis": g.get("basis") or "", "createdAt": snapshot.get("createdAt")})
    return out


def _is_ai(author):
    return str(author or "").startswith("ai:")


def _guard(author, records, what):
    """A stage a person made is changed by a person."""
    if _is_ai(author) and any(str(r.get("author") or "").startswith("human:") for r in records):
        raise FlowReviewError("human-required",
                              "%s was grouped by a person; it is changed from the canvas" % what)


def _put(data, snapshot, block_id, records, author):
    owner = _node(snapshot, block_id)
    flow = next((f for f in snapshot["flows"] if f["id"] == owner["flow"]), None)
    data["blocks"][block_id] = {
        "flow": flow["key"] if flow else owner["flow"], "label": owner["label"],
        "updatedBy": author, "updatedAt": now_iso(), "stages": records,
    }


def _record(owner, members, author, title, note):
    now = now_iso()
    return {
        "id": short_id("n_", "%s/stage(%s..%s)" % (owner["path"], members[0]["id"], members[-1]["id"])),
        "first": members[0]["id"], "last": members[-1]["id"],
        "members": [m["id"] for m in members],
        "title": " ".join(str(title or "").split()) or label_for(members),
        "note": " ".join(str(note or "").split()),
        "author": author, "basis": "ai" if _is_ai(author) else "manual",
        "createdAt": now, "updatedAt": now,
    }


def _check_new(span, records, order):
    lo, hi = span
    for rec in records:
        a, b = order.get(rec.get("first")), order.get(rec.get("last"))
        if a is None or b is None:
            continue
        if (a, b) == (lo, hi):
            raise FlowReviewError("stage-exists", "these steps already are the stage `%s`"
                                  % (rec.get("title") or ""), stage=rec.get("id"))
        apart = b < lo or hi < a
        nested = (a <= lo and hi <= b) or (lo <= a and b <= hi)
        if not apart and not nested:
            raise FlowReviewError(
                "stage-overlap", "these steps overlap the stage `%s` only in part; a stage "
                "holds whole stages or lies inside one" % (rec.get("title") or ""),
                stage=rec.get("id"))


def _members(stmts, lo, hi):
    members = stmts[lo:hi + 1]
    if len(members) < 2:
        raise FlowReviewError("stage-invalid", "a stage groups at least two consecutive steps")
    if any(m["kind"] == "arm" for m in members):
        raise FlowReviewError("stage-invalid", "the arms of a branch or loop are not grouped")
    return members


def add(store, snapshot, ids, author, title="", note=""):
    """Group the range of steps spanned by ``ids`` (steps or stages of one block)."""
    data = load(store)
    block_id, lo, hi, stmts = _span(snapshot, ids)
    members = _members(stmts, lo, hi)
    records = _current(snapshot, block_id, data)
    _check_new((lo, hi), records, {n["id"]: i for i, n in enumerate(stmts)})
    rec = _record(_node(snapshot, block_id), members, author, title, note)
    records.append(rec)
    _put(data, snapshot, block_id, records, author)
    save(store, data)
    return rec


def _find(snapshot, stage_id, data):
    node = _node(snapshot, stage_id)
    if node["kind"] != "group":
        raise FlowReviewError("stage-invalid", "`%s` is a step, not a stage" % node["label"])
    block_id = node["stage"]["block"]
    records = _current(snapshot, block_id, data)
    for rec in records:
        if rec["id"] == stage_id:
            return block_id, records, rec
    raise FlowReviewError("stage-missing", "stage %s is not among the stages of its block" % stage_id)


def rename(store, snapshot, stage_id, author, title=None, note=None):
    data = load(store)
    block_id, records, rec = _find(snapshot, stage_id, data)
    _guard(author, [rec], "the stage `%s`" % (rec.get("title") or ""))
    if title is not None and " ".join(str(title).split()):
        rec["title"] = " ".join(str(title).split())
    if note is not None:
        rec["note"] = " ".join(str(note).split())
    rec["author"] = author
    rec["basis"] = "ai" if _is_ai(author) else "manual"
    rec.pop("titleBasis", None)
    rec["updatedAt"] = now_iso()
    _put(data, snapshot, block_id, records, author)
    save(store, data)
    return rec


def remove(store, snapshot, stage_id, author):
    """Dissolve one stage: its steps go back to the level above."""
    data = load(store)
    block_id, records, rec = _find(snapshot, stage_id, data)
    _guard(author, [rec], "the stage `%s`" % (rec.get("title") or ""))
    _put(data, snapshot, block_id, [r for r in records if r["id"] != stage_id], author)
    save(store, data)
    return rec


def set_block(store, snapshot, block_id, specs, author):
    """Replace all stages of one block: ``specs`` is ``[{first, last, title?, note?}]``."""
    data = load(store)
    owner = _node(snapshot, block_id)
    if owner["kind"] == "group":
        block_id = owner["stage"]["block"]
        owner = _node(snapshot, block_id)
    _guard(author, _current(snapshot, block_id, data), "`%s`" % owner["label"])
    stmts = _statements(snapshot, block_id)
    order = {n["id"]: i for i, n in enumerate(stmts)}
    if not isinstance(specs, list):
        raise FlowReviewError("stage-invalid", "stages must be a list of {first, last, title}")
    records = []
    for spec in specs:
        if not isinstance(spec, dict):
            raise FlowReviewError("stage-invalid", "each stage is an object {first, last, title}")
        ends = [spec.get("first"), spec.get("last")]
        if any(e not in order for e in ends):
            raise FlowReviewError(
                "stage-invalid", "`first` and `last` must be steps of the block `%s` "
                "(see `stage list`)" % owner["label"], first=ends[0], last=ends[1])
        lo, hi = sorted(order[e] for e in ends)
        members = _members(stmts, lo, hi)
        _check_new((lo, hi), records, order)
        records.append(_record(owner, members, author, spec.get("title"), spec.get("note")))
    _put(data, snapshot, block_id, records, author)
    save(store, data)
    return records


def reset(store, snapshot, block_id, author):
    """Forget what was stored for a block: it is grouped by its paragraphs again."""
    data = load(store)
    node = _node(snapshot, block_id)
    if node["kind"] == "group":
        block_id = node["stage"]["block"]
    stored = data["blocks"].get(block_id)
    if stored is None:
        return False
    _guard(author, stored.get("stages") or [], "`%s`" % stored.get("label", block_id))
    del data["blocks"][block_id]
    save(store, data)
    return True


def listing(snapshot, flow=None):
    """Blocks with their steps and stages: what an assistant needs to propose a grouping."""
    flows = {f["id"]: f for f in snapshot["flows"]}
    flow_id = flow or snapshot["entry"]["flow"]
    if flow_id not in flows:
        matches = [f for f in snapshot["flows"]
                   if flow_id in (f["key"], f["qualname"], f["name"])]
        if len(matches) != 1:
            raise FlowReviewError("flow-missing", "no flow `%s` in graph %s"
                                  % (flow_id, snapshot["graphVersion"]))
        flow_id = matches[0]["id"]
    edited = (snapshot.get("stages") or {}).get("edited") or {}
    by_block = {}
    for n in snapshot["nodes"]:
        if n["flow"] == flow_id and n["kind"] not in ("group", "arm") and n.get("block"):
            by_block.setdefault(n["block"], []).append(n)
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    blocks = []
    for block_id, stmts in by_block.items():
        if len(stmts) < 2:
            continue
        stmts.sort(key=lambda n: n.get("blockOrder", 0))
        owner = nodes[block_id]
        stages = [{"id": g["id"], "first": g["stage"]["first"], "last": g["stage"]["last"],
                   "title": g["label"], "note": g.get("title") or "",
                   "author": g["stage"]["author"], "basis": g["stage"]["basis"]}
                  for g in snapshot["nodes"]
                  if g["kind"] == "group" and (g.get("stage") or {}).get("block") == block_id]
        blocks.append({
            "block": block_id, "owner": {"kind": owner["kind"], "label": owner["label"],
                                         "line": owner["source"][0]["line"]},
            "edited": block_id in edited,
            "steps": [{"id": s["id"], "kind": s["kind"], "label": s["label"],
                       "line": s["source"][0]["line"], "endLine": s["source"][0]["endLine"],
                       "title": s.get("title") or "", "reads": s.get("reads") or [],
                       "writes": s.get("writes") or []} for s in stmts],
            "stages": stages,
        })
    blocks.sort(key=lambda b: b["owner"]["line"])
    f = flows[flow_id]
    return {"graphVersion": snapshot["graphVersion"],
            "flow": {"id": f["id"], "key": f["key"], "file": f["file"], "line": f["line"]},
            "blocks": blocks, "detached": (snapshot.get("stages") or {}).get("detached") or []}
