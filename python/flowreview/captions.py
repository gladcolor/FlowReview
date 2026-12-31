"""Captions: what a step does, in a sentence, for the steps whose source does not say.

A graph of code is read as behaviour only as far as its steps say what they
do. Docstrings and comments say it for some (on real projects, for a few in a
hundred). A caption says it for the rest: one line, written by an assistant
or by the person reviewing, laid over the graph like a stage is. It changes no
node id, no edge and no graph version.

- What the source says stays: an assistant's caption fills only the places
  where there is no docstring or comment. A person's caption is theirs and is
  shown instead of whatever was there.
- An assistant's caption is its inference, marked as such, until a person
  takes it over. An assistant cannot write over a person's.
- A caption remembers the code of the step it was written for. When the code
  changes, the caption is still shown, and said to be about the earlier code.

Kept in ``<store>/captions.json``, keyed by node id.
"""

from __future__ import annotations

from .model import FlowReviewError, now_iso

CAPTIONS_SCHEMA = "flowreview.captions/1"
FILE = "captions.json"
MAX_TEXT = 240

#: Node kinds that are never captioned: they are structure, or have their own words.
NOT_CAPTIONED = ("group", "arm")
#: Where a title comes from when the source itself says nothing about what the step does.
WEAK_BASIS = ("", "location", "steps")


def load(store):
    data = store.read_json(store.path(FILE)) or {}
    if not isinstance(data.get("captions"), dict):
        data = {"schema": CAPTIONS_SCHEMA, "captions": {}}
    return data


def _author_kind(author):
    if not isinstance(author, str) or ":" not in author or author.split(":", 1)[0] not in ("human", "ai"):
        raise FlowReviewError("author-invalid", "author must look like `human:<name>` or `ai:<name>`")
    return author.split(":", 1)[0]


def apply(snapshot, data):
    """Lay the captions over a snapshot (in place). Returns how many were laid."""
    caps = (data or {}).get("captions") or {}
    if not caps:
        return 0
    laid = 0
    for node in snapshot["nodes"]:
        cap = caps.get(node["id"])
        if not cap or node["kind"] in NOT_CAPTIONED:
            continue
        mine = str(cap.get("author", "")).startswith("human:")
        said = node.get("title") and (node.get("titleBasis") or "") not in WEAK_BASIS
        if said and not mine:
            # the source says what this step does: an inference does not replace it
            node["captionAside"] = {"text": cap["text"], "author": cap.get("author")}
            continue
        if said:
            node["titleSource"] = {"text": node["title"], "basis": node.get("titleBasis")}
        node["title"] = cap["text"]
        node["titleBasis"] = "manual" if mine else "ai"
        node["titleBy"] = cap.get("author")
        if cap.get("code") and cap["code"] != node["digest"].get("code"):
            node["titleStale"] = True  # written for this step as it was before its code changed
        laid += 1
    return laid


def set_many(store, snapshot, items, author, human=False):
    """Write captions for nodes of ``snapshot``. Returns {"written": [...], "refused": [...]}."""
    who = _author_kind(author)
    if who == "human" and not human:
        raise FlowReviewError("human-required",
                              "captions written as `human:` come only from the extension UI")
    if not isinstance(items, list) or not items:
        raise FlowReviewError("caption-invalid", "pass captions as a list of {id, text}")
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    data = load(store)
    caps = data["captions"]
    now = now_iso()
    written, refused = [], []
    for item in items:
        nid = str((item or {}).get("id") or "")
        text = " ".join(str((item or {}).get("text") or "").split())
        node = nodes.get(nid)
        if node is None:
            refused.append({"id": nid, "why": "not a node of this graph"})
            continue
        if node["kind"] in NOT_CAPTIONED:
            refused.append({"id": nid, "why": "a %s is named as a stage, not captioned" % node["kind"]})
            continue
        if not text:
            refused.append({"id": nid, "why": "the caption is empty"})
            continue
        old = caps.get(nid)
        if who == "ai" and old and str(old.get("author", "")).startswith("human:"):
            refused.append({"id": nid, "why": "a person wrote the caption of this step"})
            continue
        caps[nid] = {"text": text[:MAX_TEXT], "author": author, "code": node["digest"].get("code"),
                     "createdAt": (old or {}).get("createdAt", now), "updatedAt": now}
        written.append(nid)
    if written:
        data["schema"] = CAPTIONS_SCHEMA
        store.ensure()
        store.write_json(store.path(FILE), data)
    return {"written": written, "refused": refused}


def remove(store, node_id, by, human=False):
    who = _author_kind(by)
    if who == "human" and not human:
        raise FlowReviewError("human-required",
                              "changes made as `human:` come only from the extension UI")
    data = load(store)
    old = data["captions"].get(node_id)
    if old is None:
        raise FlowReviewError("caption-missing", "no caption on `%s`" % node_id)
    if who == "ai" and str(old.get("author", "")).startswith("human:"):
        raise FlowReviewError("human-required", "an assistant cannot remove a person's caption")
    del data["captions"][node_id]
    store.write_json(store.path(FILE), data)
    return old


def listing(snapshot, flow=None, missing=True, limit=400):
    """The steps of a function with what each is said to do; by default only those that say nothing."""
    flows = {f["id"]: f for f in snapshot["flows"]}
    by_name = {f.get("name"): f for f in snapshot["flows"]}
    by_name.update({f.get("qualname"): f for f in snapshot["flows"]})
    by_name.update({f.get("key"): f for f in snapshot["flows"]})
    if flow:
        chosen = flows.get(flow) or by_name.get(flow)
        if chosen is None:
            raise FlowReviewError("flow-missing", "no function `%s` in this graph" % flow)
    else:
        chosen = flows[snapshot["entry"]["flow"]]
    steps = []
    total = 0
    for node in snapshot["nodes"]:
        if node.get("flow") != chosen["id"] or node["kind"] in NOT_CAPTIONED:
            continue
        total += 1
        basis = node.get("titleBasis") or ""
        said = bool(node.get("title")) and basis not in WEAK_BASIS
        if missing and said:
            continue
        src = node["source"][0]
        steps.append({"id": node["id"], "kind": node["kind"], "line": src["line"], "label": node["label"],
                      "code": (node.get("code") or "")[:300], "title": node.get("title") or "",
                      "basis": basis, "reads": node.get("reads") or [], "writes": node.get("writes") or []})
    steps.sort(key=lambda s: s["line"])
    return {"flow": chosen.get("qualname") or chosen.get("name"), "file": chosen.get("file"),
            "steps": steps[:limit], "shown": min(len(steps), limit), "without": len(steps) if missing else None,
            "total": total}
