"""Run records: import, link to a graph version, overlay, and compare.

A run record is external evidence. It is overlaid on a graph only when it
provably belongs to that graph version; otherwise it is kept and shown on its
own. A node without an observation is ``unobserved`` - which is not the same as
"did not run" (spec section 3 F3).
"""

from __future__ import annotations

import io
import os
import tokenize

from .model import RUN_SCHEMA, FlowReviewError, canonical_json, now_iso, ordered_json, sha
from .store import writes_reviews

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
            named = (record.get("entry") or {}).get("key")
            owner = ((store.load_snapshot(version, raw=True) or {}).get("entry") or {}).get("key")
            if named and owner and named != owner:
                # it cannot be both: tied to that graph, it would count as a run of an entry
                # it says it is not a run of
                return {"state": "unlinked", "graphVersion": None,
                        "reason": "the record names graph %s, which is a graph of `%s`, and says it is a "
                                  "run of `%s`" % (version, owner, named)}
            return {"state": "exact", "graphVersion": version,
                    "reason": "the record names this graph version"}
        return {"state": "unlinked", "graphVersion": None,
                "reason": "the record names graph %s, which is not in this store" % version}
    digest = (record.get("codeVersion") or {}).get("contentDigest")
    matches = store.versions_with_digest(digest)
    entry = (record.get("entry") or {}).get("key")
    if entry:
        matches = [m for m in matches if m[0] == entry]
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


# what the store adds to a record when it takes it in: not part of what the run says
_BOOKKEEPING = ("link", "importedAt", "importedFrom", "importSummary", "origin", "recordDigest")


def _evidence(rec):
    """What a record says, without what the store added to it, as one digest: to tell
    whether two records under one id are the same record."""
    out = {k: v for k, v in rec.items() if k not in _BOOKKEEPING and k != "entry"}
    out["observations"] = [
        {k: v for k, v in o.items()
         if k not in ("unknownNode", "resolvedBy") and not (k == "node" and o.get("resolvedBy") == "locator")}
        for o in out.get("observations") or []]
    out["artifacts"] = [{k: v for k, v in a.items() if k not in ("available", "resolvedPath")}
                        for a in out.get("artifacts") or []]
    return "sha256:" + sha(canonical_json(out), 32)


def _ordered_call(record):
    call = record.get("call")
    # Order matters inside arguments, not between fields of the envelope.
    return ordered_json(dict(sorted(call.items())) if isinstance(call, dict) else call)


def import_run(store, record, source_path=None, origin=None):
    """Validate, link and store a run record. Returns the stored record.

    ``origin`` says how it came: ``"recorder"`` when the recorder made it here and now,
    ``"import"`` when it was read from a file somebody handed in (``run import``). The second
    is what a run made elsewhere looks like, and what a record written by hand looks like:
    it is shown as any run, and it does not settle what a person said they wanted to see
    recorded (``plan.after_run``).

    A run id is taken once. A record is what somebody looked at, named in a request or kept
    as a check: another record under its id would put other values under what they said.
    The same record may be handed in again.
    """
    rec = normalize(record)
    if origin == "recorder":
        # The recorder reserves an explicitly named run before executing it.
        return _store_run(store, rec, source_path, origin)
    with store.reserve_run(rec["runId"]):
        return _store_run(store, rec, source_path, origin)


@writes_reviews
def _store_run(store, rec, source_path, origin):
    digest = _evidence(rec)
    if os.path.isfile(store.run_path(rec["runId"])):
        held = store.load_run(rec["runId"])
        named = (rec.get("entry") or {}).get("key")
        previous = (held.get("entry") or {}).get("key")
        # Older record digests sorted every key, including ordered arguments.
        if ((held.get("recordDigest") or _evidence(normalize(held))) != digest
                or held.get("runId") != rec["runId"] or (named and previous and named != previous)
                or _ordered_call(held) != _ordered_call(rec)):
            raise FlowReviewError("run-exists", "a run `%s` is in the store already, and it is another "
                                                "record: a run id is not used twice (give this one another)"
                                  % rec["runId"], runId=rec["runId"])
        if (held.get("link") or {}).get("graphVersion"):
            return held  # importing a copy cannot undo where the original was recorded
    rec["recordDigest"] = digest
    rec["link"] = link(store, rec)
    rec["importedAt"] = now_iso()
    if origin:
        rec["origin"] = origin
    if source_path:
        rec["importedFrom"] = os.path.abspath(source_path).replace("\\", "/")
    unresolved = 0
    snapshot = store.load_snapshot(rec["link"]["graphVersion"])
    known = {n["id"] for n in snapshot["nodes"]} if snapshot else set()
    kept = []
    for obs in rec["observations"]:
        if snapshot is None:
            kept.append(obs)
            continue
        if not obs.get("node") and obs.get("locator"):
            found = _locate(snapshot, obs["locator"])
            if found:
                obs["node"] = found
                obs["resolvedBy"] = "locator"
        if not obs.get("node") or obs["node"] not in known:
            if obs.get("derived"):
                # worked out by the recorder from the members of a group, and the stored
                # graph groups those steps otherwise (stages laid over it): nothing was
                # observed there that the members do not say
                continue
            obs["unknownNode"] = True
            unresolved += 1
        kept.append(obs)
    rec["observations"] = kept
    # One observation for a step. Two would each be read by somebody (the overlay takes one, a
    # check another), and what the step did would depend on who asks. A step that ran several
    # times is one observation with `count` and the evidence of all of them.
    seen = {}
    for i, obs in enumerate(rec["observations"]):
        nid = obs.get("node")
        if not nid or obs.get("unknownNode"):
            continue
        _require(nid not in seen,
                 "observations %d and %d are of the same step (%s): give one, with `count` and what "
                 "all its executions recorded" % (seen.get(nid, 0), i, nid))
        seen[nid] = i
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


def _replayable(rec):
    from . import plan   # late: plan imports this module
    return plan.replayable(rec) is not None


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
            "artifacts": rec.get("artifacts") or [], "importedAt": rec.get("importedAt"),
            # the files the run opened, where the recorder heard them
            "files": rec.get("files"),
            # a check or a rule run again, not a run a person set up
            "madeFor": rec.get("madeFor"),
            # recorded with the call of this earlier run (`--like`), to be set against it
            "like": rec.get("like"),
            "scenario": rec.get("scenario"),
            "sourceMoved": rec.get("sourceMoved", False),
            # what was not as kept when a scenario was run all the same (`--changed-inputs`)
            "changedInputs": rec.get("changedInputs"),
            "waived": rec.get("waived", False),
            # whether it says what the entry was called with in a way that can be made again:
            # only such a run can be the run from before of a plan
            "replayable": _replayable(rec),
            # "import": read from a file somebody handed in, not recorded here
            "origin": rec.get("origin")}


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


def content_of(rec):
    """The digest of the source text a run was recorded on (the files of its graph), if it says."""
    return (rec.get("codeVersion") or {}).get("contentDigest")


def code_of(rec):
    """The project's own source files a run loaded that are not files of its graph, each as it
    was then: ``{path in the project: [size, time in ns, digest or None]}``. Empty when the
    record names none (it loaded none, or it was made before they were noted)."""
    code = (rec.get("files") or {}).get("code")
    return code if isinstance(code, dict) else {}


def for_requests(records):
    """The runs that count as evidence of what a change did: those somebody set up to look
    at. A check or a rule run again is made with the call that was kept for it (a rule's
    second call with other input on purpose), and it says whether that check or rule holds.
    It stays in the list of runs and in the history of its check or rule."""
    return [r for r in records if not r.get("madeFor")]


def _positive(rec):
    # a step with a count of zero was watched and did not run: that is not having been seen.
    # So is an arm whose header line ran (`tested`) and whose body did not: `elif …:` and
    # `except …:` are run to find out whether the arm is entered.
    return {o["node"]: o for o in rec.get("observations") or []
            if o.get("node") and not o.get("unknownNode")
            and type(o.get("count", 1)) is int and o.get("count", 1) > 0}


def observed_nodes(rec):
    return {nid: obs for nid, obs in _positive(rec).items() if not obs.get("unproven")}


UNPROVEN = "the record cannot tell whether this was entered or only tested"


def _ends_on_body_line(header, first):
    """Older graphs cut continued headers off before the first body line.

    Only infer a join when that line itself closes an open bracket before
    the colon, or follows an explicit continuation. A complete header with
    a trailing comment does not make an ordinary body ambiguous.
    """
    if not header or header.rstrip().endswith(":") or ":" not in first:
        return False
    depth = 0
    try:
        for tok in tokenize.generate_tokens(io.StringIO(first).readline):
            if tok.type != tokenize.OP:
                continue
            if tok.string in ("(", "[", "{"):
                depth += 1
            elif tok.string in (")", "]", "}"):
                depth -= 1
            elif tok.string == ":" and (depth < 0 or header.rstrip().endswith("\\")):
                return True
    except (IndentationError, tokenize.TokenError):
        pass
    return False


def ambiguous_lines(nodes):
    """Yield the header and the ids for which its line cannot prove entry.

    The synthetic 'then' starts at the body, so use its parent's if line. Other
    synthetic arms (e.g. else) likewise start at the body, not at a test. An
    elif, except or case carries the actual header. Groups can wrap the body.
    """
    # One event for a line of simple statements cannot prove that the
    # later ones ran. An earlier one can raise, return or break.
    siblings = {}
    for nid, node in nodes.items():
        if node.get("kind") in ("group", "arm", "entry") or not node.get("source"):
            continue
        block = node.get("block") or node.get("parent")
        if not block:
            continue
        key = (block, node["source"][0]["file"], node["source"][0]["line"])
        siblings.setdefault(key, []).append(nid)
    for ids in siblings.values():
        if len(ids) > 1:
            yield ids[0], set(ids)
    for nid, arm in nodes.items():
        direct = arm.get("kind") in ("loop", "with")
        if not direct and arm.get("kind") != "arm":
            continue
        header = arm if arm.get("code") else None
        if arm.get("label") == "then":
            header = nodes.get(arm.get("parent"))
        if not header:
            continue
        children = arm.get("children") or []
        line = arm.get("bodySharesLine", header["source"][0]["line"])
        first = nodes.get(children[0]) if children else None
        if first and first["source"][0]["line"] > line and "bodySharesLine" not in arm:
            if _ends_on_body_line(header.get("code"), (first.get("code") or "").partition("\n")[0]):
                line = first["source"][0]["line"]
        shared = set()
        pending = list(children)
        while pending:
            child = nodes.get(pending.pop())
            if not child or child["id"] in shared or child["source"][0]["line"] != line:
                continue
            shared.add(child["id"])
            if child["kind"] == "group":
                pending.extend(child.get("children") or [])
        if direct and shared:
            yield nid, shared
        elif not direct and (not children or shared):
            yield header["id"], shared | {nid}


def unproven_nodes(seen, nodes):
    """Node id to header count, including traces made before the flag existed."""
    uncertain = {nid: _times(obs) for nid, obs in seen.items() if obs.get("unproven")}
    for header, shared in ambiguous_lines(nodes):
        # A single line event can be filed on the parent (if ...: pass)
        # or on just the last statement of a one-line suite.
        count = max((_times(seen[k]) for k in shared | {header} if k in seen), default=0)
        if count:
            uncertain.update(dict.fromkeys(shared, count))
    # An arm or group derived solely from such observations cannot restore a tick.
    pending = list(uncertain)
    while pending:
        nid = pending.pop()
        child = nodes.get(nid)
        parent = child and child.get("parent")
        if parent not in seen or parent in uncertain or parent not in nodes:
            continue
        node = nodes[parent]
        if node.get("kind") in ("arm", "group") and not any(
                m in seen and m not in uncertain for m in node.get("children") or ()):
            uncertain[parent] = uncertain[nid]
            pending.append(parent)
    return uncertain


def _only_tested(rec):
    """The arms of a run whose header line ran and whose body did not: node id -> observation."""
    return {o["node"]: o for o in rec.get("observations") or []
            if o.get("node") and not o.get("unknownNode") and o.get("count", 1) == 0
            and type(o.get("tested")) is int and o["tested"] > 0}


def reached_nodes(rec, snapshot):
    """Only positive evidence of entry counts for scenarios, plans, checks and rules."""
    return reach_evidence(rec, snapshot)[0]


def reach_evidence(rec, snapshot):
    """Separate positive evidence from observations that may only be tests."""
    nodes = {n["id"]: n for n in (snapshot or {}).get("nodes") or ()}
    seen = _with_groups(rec, nodes)
    uncertain = unproven_nodes(seen, nodes)
    for nid in uncertain:
        seen.pop(nid, None)
    return seen, uncertain


class EntryEvidence:
    """Read once per run. A gap is a miss only where the run could tell."""

    def __init__(self, rec, snapshot):
        self.seen, self.uncertain = reach_evidence(rec, snapshot)
        self.nodes = {n["id"]: n for n in snapshot.get("nodes", [])} if snapshot else None
        coverage = rec.get("coverage") or {}
        self.traced = set(coverage.get("files") or ()) if coverage.get("mode") == "line-trace" else set()
        self.zero = set()
        for obs in rec.get("observations") or ():
            count = obs.get("count", 1)
            if obs.get("unknownNode") or obs.get("unproven") or type(count) is not int or count < 0:
                self.uncertain[obs.get("node")] = 1
            elif count == 0:
                self.zero.add(obs.get("node"))

    def missing(self, nid, path=None):
        """Why a step has no positive observation, or None when it has one."""
        if nid in self.seen:
            return None
        if nid in self.uncertain:
            return "unproven"
        if self.nodes is not None:
            node = self.nodes.get(nid)
            if not node:
                return "unproven"
            if node.get("source"):
                path = node["source"][0]["file"]
        return "not-reached" if path in self.traced or nid in self.zero else "unproven"


def _with_groups(rec, nodes, tested=None):
    """Line observations, including those that could be tests: node id -> observation.

    What the run observed (``observed_nodes``), and with it every group that has no
    observation of its own and a member, at any depth, that was observed. A group owns no
    line: the recorder works its observation out from its members (``derived``), for the
    groups of the graph it ran on. The graph in the store may group the same steps
    otherwise (a stage somebody made, which no record can have an observation for; the
    analyzer's group that a stage took the place of, whose derived observation is left out
    when the run is imported), and a record another tool wrote has none at all. So a group
    is reached exactly when a statement in it is, whoever made the group, and is given the
    observation the recorder would have given it: ``derived``, the largest count among its
    members.

    With no graph to read the groups off (``snapshot`` is None) it is what the run observed.
    """
    seen = _positive(rec)
    if not nodes:
        return seen
    # a step that was watched and did not run (a count of 0) has an observation of its own:
    # its members did not run either, or the recorder would have counted them
    own = {o["node"] for o in rec.get("observations") or [] if o.get("node") and not o.get("unknownNode")}
    out = dict(seen)
    settled = {}

    def settle(nid):
        # members first, as the recorder does: a group of groups is reached through them
        if nid in settled:
            return settled[nid]
        settled[nid] = None      # a graph is a tree; this is for one that is not
        obs = seen.get(nid)
        node = nodes[nid]
        if (obs and node.get("kind") == "arm" and node.get("code") and node.get("children")
                and "tested" not in obs and not obs.get("derived")
                and (rec.get("coverage") or {}).get("mode") == "line-trace"):
            # Earlier recorders counted the test itself. Read that trace by
            # the same rule as a new recording, without changing the record.
            hits = [settle(m) for m in node["children"] if m in nodes]
            count = max((_times(k) for k in hits if k), default=0)
            adjusted = dict(obs, tested=_times(obs), count=count)
            if count:
                obs = out[nid] = adjusted
            else:
                if tested is not None:
                    tested[nid] = adjusted
                out.pop(nid, None)
                obs = None
        if obs is None and nid not in own:
            ran = [k for k in (settle(m) for m in nodes[nid].get("children") or () if m in nodes) if k is not None]
            if ran:
                first = [k["firstSeq"] for k in ran if k.get("firstSeq") is not None]
                done = [k["doneSeq"] if k.get("doneSeq") is not None else k.get("firstSeq") for k in ran]
                done = [d for d in done if d is not None]
                obs = {"node": nid, "status": "ok", "derived": True,
                       "count": max(_times(k) for k in ran),
                       "firstSeq": min(first) if first else None, "doneSeq": max(done) if done else None,
                       "durationMs": round(sum(k.get("durationMs") or 0 for k in ran), 3), "outputs": {}}
                if nodes[nid].get("kind") == "group":
                    out[nid] = obs
                # what is not a group and has no observation (a record that names only some
                # steps) hands on what is under it and is not itself said to have been observed
        settled[nid] = obs
        return obs

    for nid in nodes:
        settle(nid)
    return out


def _times(obs):
    count = obs.get("count", 1)
    return count if type(count) is int else 1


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
    # a group with no observation of its own is observed when a step in it is (a stage somebody
    # made, or a group the record has nothing for): it is shown as the recorder shows a group
    graph = {n["id"]: n for n in snapshot["nodes"]}
    tested = _only_tested(rec)
    observed = _with_groups(rec, graph, tested)
    uncertain = unproven_nodes(observed, graph)
    coverage = rec.get("coverage") or {}
    traced = set(coverage.get("files") or []) if coverage.get("mode") == "line-trace" else set()
    nodes = {}
    counts = {"observed": 0, "not-executed": 0, "unobserved": 0, "failed": 0}
    for node in snapshot["nodes"]:
        obs = observed.get(node["id"])
        if obs is None and node["id"] in tested and tested[node["id"]].get("status") == "failed":
            # the test of the arm is where the run failed: that is shown, with a count that
            # says the arm was not entered
            obs = tested[node["id"]]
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
            if "outputEvidence" in obs:
                item["outputEvidence"] = obs["outputEvidence"]
            if "tested" in obs:
                item["tested"] = obs["tested"]   # an arm: how often its header line ran
            counts["observed"] += 1
            if item["status"] == "failed":
                counts["failed"] += 1
        elif node["id"] in tested:
            n = tested[node["id"]]["tested"]
            item = {"state": "not-executed", "tested": n,
                    "note": "the test of this arm ran %s and its body never did"
                            % ("once" if n == 1 else "%d times" % n)}
            counts["not-executed"] += 1
        elif node["source"][0]["file"] in traced and node["kind"] not in ("group", "arm", "entry"):
            item = {"state": "not-executed",
                    "note": "the recorder traced this file and never reached this code"}
            counts["not-executed"] += 1
        else:
            item = {"state": "unobserved",
                    "note": "no observation was recorded for this node; "
                            "that does not mean it did not run"}
            counts["unobserved"] += 1
        if node["id"] in uncertain:
            item.update(unproven=True, note=UNPROVEN)
            if node["kind"] == "arm":
                item.setdefault("tested", uncertain[node["id"]])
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
    # Use the same argument ordering and default envelope as a plan.
    from . import plan
    if a.get("call") is None and b.get("call") is None:
        wa, wb = a.get("cwd") or ".", b.get("cwd") or "."
        if wa != wb:
            out.append(dict(kind="folder", name="cwd", a=wa, b=wb))
    else:
        for diff in plan.call_differences(a, b):
            kind, name = diff["kind"], diff["name"]
            if not any(d["kind"] == kind and d["name"] == name for d in out):
                out.append({"kind": kind, "name": name, "a": diff["before"], "b": diff["after"]})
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


def _digest(summary):
    value = summary.get("digest") if isinstance(summary, dict) else None
    return value if isinstance(value, str) and value else None


def _format(digest):
    """The format a value digest was made in: what stands before its colon. A digest
    without one (a record another tool wrote) names no format."""
    return digest.split(":", 1)[0] if ":" in digest else ""


def _executions(obs):
    """How often what wrote a step's outputs ran. For an arm with a header line that is the
    header (`tested`), which is not how often the arm was entered (`count`)."""
    return obs["tested"] if type(obs.get("tested")) is int else obs.get("count", 1)


def _output(obs, name):
    """First summary, complete sequence digest, and any limit on this evidence."""
    first = (obs.get("outputs") or {}).get(name)
    count = _executions(obs)
    evidence = obs.get("outputEvidence")
    if evidence is None:
        if first is None:
            return None, None, "output missing"
        if not _digest(first):
            return first, None, "first value has no digest"
        # A single execution needs only its one digest, even in a legacy record.
        return first, None, None if count == 1 else "first execution only"
    item = evidence.get(name) if isinstance(evidence, dict) else None
    if not isinstance(item, dict):
        return first, None, "output evidence missing"
    if first is None and item.get("firstDigest"):
        # max_captures=0 suppresses even the first display summary.
        first = {"digest": item["firstDigest"], "repr": item["firstDigest"]}
    if not _digest(first):
        return first, None, "first value has no digest"
    if first["digest"] != item.get("firstDigest"):
        return first, None, "first digest disagrees with sequence evidence"
    if type(item.get("count")) is not int or type(item.get("missing")) is not int:
        return first, None, "incomplete execution digests"
    if item["count"] + item["missing"] != count or item["missing"] != 0 or not _digest(item):
        # some executions have no digest: the chain can still show a difference, not agreement
        return first, _digest(item), item.get("note") or "incomplete execution digests"
    return first, item["digest"], None


def _missing(obs, name):
    """How many executions of a step have no digest for an output."""
    item = (obs.get("outputEvidence") or {}).get(name)
    return item.get("missing") if isinstance(item, dict) else None


def compare_observations(a, b):
    """Compare two observations of one step (a check's expect can stand for a).

    A known difference wins over gaps elsewhere. Equality needs evidence for
    every output on every execution. Last display samples cannot establish it.
    """
    diffs, gaps, changes = [], [], []

    def different(name, kind, left, right, reason):
        diffs.append({"name": name, "kind": kind, "a": left, "b": right, "state": "different"})
        changes.append(reason)

    sa, sb = a.get("status", "ok"), b.get("status", "ok")
    if sa != sb:
        different("<status>", "status", {"repr": sa}, {"repr": sb}, "step status differs")
    ca, cb = a.get("count", 1), b.get("count", 1)
    if any(type(c) is not int or c < 1 for c in (ca, cb)):
        gaps.append("missing or invalid execution count")
    elif ca != cb:
        different("<times executed>", "count", {"repr": str(ca)}, {"repr": str(cb)},
                  "execution count differs (%d vs %d)" % (ca, cb))

    names = set()
    for side, obs in (("A", a), ("B", b)):
        names.update(obs.get("outputs") or {})
        if isinstance(obs.get("outputEvidence"), dict):
            names.update(obs["outputEvidence"])
        elif "outputEvidence" in obs:
            gaps.append("%s has invalid output evidence" % side)
    if not names:
        gaps.append("no outputs to compare")
    ea, eb = _executions(a), _executions(b)
    if names and ca == cb and ea != eb:
        # an arm entered as often in both whose header ran more often in one: what the header
        # wrote those other times has nothing to be set against
        gaps.append("the test of the arm ran %s times in A and %s in B" % (ea, eb))
    for name in sorted(names):
        left, da, why_a = _output(a, name)
        right, db, why_b = _output(b, name)
        for side, why in (("A", why_a), ("B", why_b)):
            if why:
                gaps.append("%s on %s: %s" % (name, side, why))
        if left is None or right is None:
            if left is not right:
                diffs.append({"name": name, "a": left, "b": right,
                              "state": "only-a" if right is None else "only-b"})
        elif _digest(left) and _digest(right) and _format(left["digest"]) != _format(right["digest"]):
            # two recorders that do not hash a value the same way: unequal digests say nothing
            gaps.append("%s was recorded with another digest format" % name)
        elif _digest(left) and _digest(right) and left["digest"] != right["digest"]:
            different(name, "first", left, right, "%s differs on the first execution" % name)
        elif da and db and _format(da) != _format(db):
            # the same for the hash over all executions: two formats, nothing to set side by side
            gaps.append("%s was recorded with another digest format" % name)
        elif ca == cb and ea == eb and da and db and da != db:
            if ea == 1:
                gaps.append("%s has conflicting evidence for a single execution" % name)
            elif _missing(a, name) or _missing(b, name):
                # An execution without a digest is a hole in the chain, and where the hole is
                # changes the hash. Two chains with holes differ whether or not any value did:
                # no execution is known in which the two recorded something else.
                pass
            else:
                different(name, "later", {"repr": "sequence " + da}, {"repr": "sequence " + db},
                          "%s differs on a later execution" % name)
                # The first time both recorded the same. Of the later ones a value is kept only
                # for the last within the capture limit: shown where the two differ in it, and
                # only when both are of the same execution (two runs with different limits keep
                # different ones, and those two may well agree at their own executions).
                la, lb = ((o.get("lastOutputs") or {}).get(name) for o in (a, b))
                if _digest(la) and _digest(lb) and _format(la["digest"]) == _format(lb["digest"]) \
                        and la["digest"] != lb["digest"] \
                        and la.get("execution") is not None and la.get("execution") == lb.get("execution"):
                    diffs[-1]["last"] = [la, lb]

    out = {"state": "different" if changes else "not-comparable" if gaps else "same",
           "reason": ". ".join(changes + gaps) or "status, count and all output digests match",
           "diffs": diffs}
    if not changes and gaps == ["no outputs to compare"]:
        # a step that writes nothing (a test, a `continue`): it ran as often and ended the same
        # way in both, and there is nothing else to it. Not agreement of values, and not a gap
        # in what was recorded either.
        out["empty"] = True
    return out


def result_state(ra, rb):
    """Do two recorded results agree? ``{state, reason?}``.

    A summary is a shortened text and a digest. The text is for reading: two values that are
    cut at the same place read the same and need not be. So agreement is said on digests of
    one format, and where a summary has none the answer is that nothing says.
    """
    if ra is None or rb is None:
        return {"state": "different", "reason": "only one of the two runs has a result"}
    da, db = _digest(ra), _digest(rb)
    if da and db:
        if _format(da) != _format(db):
            return {"state": "not-comparable", "reason": "the two results were recorded with different digest formats"}
        return {"state": "same" if da == db else "different"}
    if any(isinstance(r, dict) and ("repr" in r or "digest" in r) for r in (ra, rb)):
        return {"state": "not-comparable", "reason": "a result was recorded without a digest: what is shown of it is shortened text"}
    # not summaries: values written out in full by whoever made the record
    return {"state": "same" if canonical_json(ra) == canonical_json(rb) else "different"}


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
    ea, eb = EntryEvidence(a, snap_a), EntryEvidence(b, snap_b)
    oa, ob = ea.seen, eb.seen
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
            if (eb if xb is None else ea).missing(nid) == "unproven":
                row["unproven"] = True
        else:
            row.update(compare_observations(xa, xb))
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
        result = dict({"a": ra, "b": rb}, **result_state(ra, rb))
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
