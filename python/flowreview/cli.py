"""Command line front-end: the local query interface shared by the extension
and by AI assistants.

Every command prints exactly one JSON object on stdout::

    {"ok": true, ...}                      exit status 0
    {"ok": false, "error": {"code", ...}}  exit status 1

No command here imports or executes the analyzed project's code.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback

from . import analyzer, context, diffing, projectgraph, query, reviews, runs, scan, stages
from .model import VERSION, FlowReviewError
from .store import Store


def _store(args):
    return Store(args.root, args.store)


def _snapshot(store, args):
    key = store.resolve_entry(getattr(args, "entry", None))
    version = getattr(args, "version", None) or store.entry(key).get("current")
    snap = store.load_snapshot(version)
    if snap is None:
        raise FlowReviewError("snapshot-missing", "graph %s is not in the store" % version,
                              graphVersion=version)
    return key, snap


def _split(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [v for v in value if v]
    return [v.strip() for v in str(value).split(",") if v.strip()]


# -- commands ---------------------------------------------------------------

def cmd_symbols(args):
    if args.line:
        return {"file": args.file,
                "enclosing": analyzer.enclosing_symbol(args.root, args.file, args.line)}
    return analyzer.list_symbols(args.root, args.file)


def cmd_analyze(args):
    store = _store(args)
    config = {}
    if args.max_depth is not None:
        config["maxDepth"] = args.max_depth
    if args.no_groups:
        config["groupByComments"] = False
    whole = projectgraph.is_project(args.entry)
    if whole:
        key = projectgraph.PROJECT_KEY
    else:
        relpath, qualname = analyzer.parse_entry(args.root, args.entry)
        key = "%s::%s" % (relpath, qualname) if qualname else relpath
    try:
        # ":project" is the whole project as one graph: its entries, found by a scan, under one root
        snap = projectgraph.build(args.root, config) if whole else analyzer.analyze(args.root, args.entry, config)
    except FlowReviewError as exc:
        if not args.no_save and store.exists():
            last = store.record_failure(key, exc.to_dict())
            if last:
                exc.extra["lastGoodGraph"] = last
                exc.extra["entry"] = key
        raise
    out = {"graphVersion": snap["graphVersion"], "entry": snap["entry"]["key"],
           "stats": snap["stats"], "codeVersion": snap["codeVersion"],
           "diagnostics": snap["diagnostics"][:200]}
    if args.no_save:
        out["saved"] = False
        if args.full:
            out["snapshot"] = snap
        return out
    result = store.save_snapshot(snap)
    out.update(saved=True, previous=result["previous"], changed=result["changed"])
    # records may sit on a stage somebody made: look for them in the graph as it is read
    out["reassociation"] = reviews.reassociate(
        store, snap["entry"]["key"], store.load_snapshot(snap["graphVersion"]))
    store.write_readme(args.cli_path or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flowreview_cli.py"))
    out["store"] = store.dir.replace("\\", "/")
    return out


def cmd_entries(args):
    store = _store(args)
    return {"store": store.dir.replace("\\", "/"), "exists": store.exists(),
            "entries": list(store.entries().values()) if store.exists() else []}


def cmd_graph(args):
    store = _store(args)
    _, snap = _snapshot(store, args)
    if args.outline:
        return query.outline(snap, args.flow, args.depth)
    return {"snapshot": snap}


def cmd_node(args):
    store = _store(args)
    _, snap = _snapshot(store, args)
    return query.node_detail(snap, args.id)


def cmd_neighbors(args):
    store = _store(args)
    _, snap = _snapshot(store, args)
    return query.neighbors(snap, args.id, args.direction, args.kind, args.depth)


def cmd_evidence(args):
    store = _store(args)
    return query.evidence(store, args.entry, args.id, args.version)


def cmd_baseline(args):
    store = _store(args)
    key = store.resolve_entry(args.entry)
    if args.action == "show":
        return {"entry": key, "baseline": store.baseline(key),
                "history": store.entry(key).get("baselineHistory", [])}
    if not args.human:
        raise FlowReviewError("human-required",
                              "a baseline is confirmed by a person from the extension UI")
    base = store.confirm_baseline(key, args.version, "human:" + (args.by or "user"), args.note or "")
    return {"entry": key, "baseline": base}


def cmd_diff(args):
    store = _store(args)
    key = store.resolve_entry(args.entry)
    if not args.from_version and not args.to_version:
        diff = query.baseline_diff(store, key)
        if diff is None:
            return {"entry": key, "diff": None, "status": "missing",
                    "message": "no baseline has been confirmed for this entry"}
        return {"entry": key, "diff": diff}
    entry = store.entry(key)
    old_v = args.from_version or (entry.get("baseline") or {}).get("graphVersion")
    new_v = args.to_version or entry.get("current")
    old, new = store.load_snapshot(old_v), store.load_snapshot(new_v)
    for version, snap in ((old_v, old), (new_v, new)):
        if snap is None:
            raise FlowReviewError("snapshot-missing", "graph %s is not in the store" % version)
    return {"entry": key, "diff": diffing.diff_snapshots(old, new)}


def cmd_run(args):
    store = _store(args)
    if args.action == "import":
        out = []
        for path in args.items:
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    record = json.load(f)
            except OSError as exc:
                raise FlowReviewError("run-invalid", "cannot read %s: %s" % (path, exc))
            except ValueError as exc:
                raise FlowReviewError("run-invalid", "%s is not valid JSON: %s" % (path, exc))
            rec = runs.import_run(store, record, source_path=path)
            head = runs.header(rec)
            head["importSummary"] = rec["importSummary"]
            out.append(head)
        return {"imported": out}
    if args.action == "list":
        return {"runs": [runs.header(r) for r in store.list_runs()]}
    if not args.items:
        raise FlowReviewError("query-invalid", "run %s needs a run id" % args.action)
    if args.action == "show":
        # image previews are large: `run preview <run> <key>` returns one
        return {"run": runs.without_previews(store.load_run(args.items[0]))}
    if args.action == "preview":
        if len(args.items) != 2:
            raise FlowReviewError("query-invalid", "run preview needs a run id and a preview key")
        return {"preview": runs.preview(store.load_run(args.items[0]), args.items[1])}
    if args.action == "overlay":
        _, snap = _snapshot(store, args)
        return {"overlay": runs.overlay(store.load_run(args.items[0]), snap)}
    if args.action == "compare":
        if len(args.items) != 2:
            raise FlowReviewError("query-invalid", "run compare needs two run ids")
        return {"comparison": runs.compare(store, args.items[0], args.items[1])}
    raise FlowReviewError("query-invalid", "unknown run action")


def cmd_review(args):
    store = _store(args)
    if args.action == "list":
        key = store.resolve_entry(args.entry) if (args.entry or len(store.entries()) == 1) else None
        return {"reviews": reviews.list_reviews(store, key, node=args.node, status=args.status,
                                                kind=args.kind, attention=args.attention)}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("author-invalid", "pass --author ai:<name>")
    if args.action == "add":
        if not args.target or ":" not in args.target:
            raise FlowReviewError("review-invalid", "pass --target node:<id> (or edge:<id>, graph:<g>)")
        ttype, tid = args.target.split(":", 1)
        evidence = args.evidence
        if isinstance(evidence, str):
            try:
                evidence = json.loads(evidence)
            except ValueError:
                evidence = [{"type": "note", "text": evidence}]
        rec = reviews.add(store, args.entry, ttype, tid, args.kind or "note", args.content or "",
                          author, evidence=evidence, graph_version=args.version,
                          status=args.status, human=args.human)
        return {"review": rec}
    if not args.id:
        raise FlowReviewError("review-invalid", "pass the review id")
    if args.action == "update":
        return {"review": reviews.update(store, args.id, author, content=args.content,
                                         status=args.status, human=args.human)}
    if args.action == "confirm":
        return {"review": reviews.confirm(store, args.id, author, human=args.human)}
    if args.action == "relink":
        if not args.node:
            raise FlowReviewError("review-invalid", "pass --node <id>")
        return {"review": reviews.relink(store, args.id, args.node, author, human=args.human)}
    raise FlowReviewError("query-invalid", "unknown review action")


def cmd_experiment(args):
    store = _store(args)
    if args.action == "list":
        key = store.resolve_entry(args.entry) if (args.entry or len(store.entries()) == 1) else None
        return {"experiments": [e for e in store.load_experiments()
                                if key is None or e["entry"] == key]}
    if args.action == "export":
        return {"regressionCheck": reviews.export_regression(store, args.id)}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("author-invalid", "pass --author ai:<name>")
    if args.action == "save":
        exp = reviews.save_experiment(
            store, args.entry, args.node, author, title=args.title or "",
            replace=args.replace or "", keep_fixed=args.keep_fixed or "",
            criteria=args.criteria or "", run_a=args.run_a, run_b=args.run_b,
            experiment_id=args.id, human=args.human)
        return {"experiment": exp}
    if args.action == "confirm":
        return {"experiment": reviews.confirm_expectation(
            store, args.id, args.expectation or "", author, expected_run=args.expected_run,
            human=args.human)}
    raise FlowReviewError("query-invalid", "unknown experiment action")


def cmd_context(args):
    store = _store(args)
    options = {"includeCode": not args.no_code, "neighbors": args.neighbors}
    result = context.build(store, args.entry, _split(args.select), args.question or "",
                           run_ids=_split(args.run), options=options, graph_version=args.version)
    if args.save:
        disc = reviews.save_discussion(store, result["entry"], result["graphVersion"],
                                       result["selection"], args.question or "", result["markdown"])
        result["discussion"] = disc["id"]
    if not args.with_json:
        result.pop("json", None)
    return result


def cmd_resolve(args):
    store = _store(args)
    tokens = list(args.tokens or [])
    if args.text:
        tokens += [r["token"] for r in context.parse_refs(args.text)]
    if not tokens:
        raise FlowReviewError("ref-invalid", "no reference token given")
    return {"references": [context.resolve(store, t) for t in tokens]}


def cmd_discussion(args):
    store = _store(args)
    if args.action == "list":
        key = store.resolve_entry(args.entry) if (args.entry or len(store.entries()) == 1) else None
        return {"discussions": [d for d in store.load_discussions()
                                if key is None or d["entry"] == key]}
    key = store.resolve_entry(args.entry)
    refs = []
    if args.answer:
        for ref in context.parse_refs(args.answer):
            res = context.resolve(store, ref["token"])
            refs.append({"token": ref["token"], "status": res["status"],
                         "message": res.get("message")})
    disc = reviews.save_discussion(
        store, key, args.version or store.entry(key).get("current"), _split(args.select),
        args.question or "", args.context or "", answer=args.answer,
        answer_author=args.author, discussion_id=args.id, refs=refs)
    return {"discussion": disc}


def cmd_overview(args):
    """The project at a glance, found by scanning it; and the notes kept with it."""
    store = _store(args)
    if args.action == "show":
        config = {}
        if args.max_depth is not None:
            config["maxDepth"] = args.max_depth
        data = scan.scan(args.root, limit=args.limit, analyze=args.analyze, config=config)
        data["notes"] = scan.load_notes(store) if store.exists() else []
        known = store.entries() if store.exists() else {}
        for item in data["entries"]:
            item["analyzed"] = item["entry"] in known
        return {"overview": data}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("author-invalid", "pass --author ai:<name>")
    if args.action == "note":
        note = scan.add_note(store, args.section or "", args.content or "", author, args.subject or "")
        return {"note": note}
    if args.action == "unnote":
        if not args.id:
            raise FlowReviewError("note-invalid", "pass the note id")
        return {"removed": scan.remove_note(store, args.id, author)}
    raise FlowReviewError("query-invalid", "unknown overview action")


def cmd_stage(args):
    """Stages: steps of one block grouped into a higher level of the graph."""
    store = _store(args)
    key, snap = _snapshot(store, args)
    if args.action == "list":
        return {"entry": key, "stages": stages.listing(snap, args.flow)}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("author-invalid", "pass --author ai:<name>")
    if args.action == "add":
        rec = stages.add(store, snap, _split(args.nodes), author, args.title or "", args.note or "")
        return {"entry": key, "stage": rec}
    if args.action == "set":
        specs = args.stages
        if isinstance(specs, str):
            try:
                specs = json.loads(specs)
            except ValueError as exc:
                raise FlowReviewError("stage-invalid", "--stages is not valid JSON: %s" % exc)
        if not args.block:
            raise FlowReviewError("stage-invalid", "pass --block <id> (see `stage list`)")
        return {"entry": key, "stages": stages.set_block(store, snap, args.block, specs, author)}
    if args.action == "reset":
        if not (args.block or args.id):
            raise FlowReviewError("stage-invalid", "pass --block <id>")
        return {"entry": key, "reset": stages.reset(store, snap, args.block or args.id, author)}
    if not args.id:
        raise FlowReviewError("stage-invalid", "pass the stage id")
    if args.action == "rename":
        return {"entry": key, "stage": stages.rename(store, snap, args.id, author,
                                                     title=args.title, note=args.note)}
    if args.action == "remove":
        return {"entry": key, "removed": stages.remove(store, snap, args.id, author)}
    raise FlowReviewError("query-invalid", "unknown stage action")


def cmd_status(args):
    return query.status(_store(args), args.entry)


def cmd_bundle(args):
    store = _store(args)
    return {"bundle": query.bundle(store, args.entry, args.version)}


def cmd_export(args):
    store = _store(args)
    data = query.bundle(store, args.entry, args.version)
    data["exportedBy"] = "flowreview %s" % VERSION
    out = args.out or store.path("exports", "flow-%s.json" % data["graphVersion"])
    store.ensure()
    store.write_json(os.path.abspath(out), data)
    return {"exportedTo": os.path.abspath(out).replace("\\", "/"),
            "graphVersion": data["graphVersion"]}


# -- parser -----------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="flowreview", description="Algorithm flow extraction, review store and queries.")
    p.add_argument("--root", default=".", help="project root (default: current directory)")
    p.add_argument("--store", default=None, help="store directory (default: <root>/.flowreview)")
    p.add_argument("--pretty", action="store_true", help="indent the JSON output")
    p.add_argument("--stdin", action="store_true",
                   help="read a JSON object from stdin and use its keys as option values")
    p.add_argument("--version-info", action="version", version="flowreview " + VERSION)
    sub = p.add_subparsers(dest="command", required=True)

    def entry_opts(sp, version=True):
        sp.add_argument("--entry", default=None)
        if version:
            sp.add_argument("--version", default=None, help="graph version (default: current)")

    def human_opts(sp):
        sp.add_argument("--human", action="store_true",
                        help="set only by the extension UI on an explicit user action")
        sp.add_argument("--by", default=None, help="name of the person")
        sp.add_argument("--author", default=None, help="ai:<name> for assistants")

    s = sub.add_parser("symbols", help="functions of a file, to choose an entry")
    s.add_argument("--file", required=True)
    s.add_argument("--line", type=int, default=None)
    s.set_defaults(func=cmd_symbols)

    s = sub.add_parser("analyze", help="extract the flow graph for an entry (static, read-only)")
    s.add_argument("--entry", required=True,
                   help="rel/file.py or rel/file.py::qualname; `:project` for the whole project as one graph")
    s.add_argument("--max-depth", type=int, default=None)
    s.add_argument("--no-groups", action="store_true")
    s.add_argument("--no-save", action="store_true")
    s.add_argument("--full", action="store_true", help="with --no-save: include the snapshot")
    s.add_argument("--cli-path", default=None)
    s.set_defaults(func=cmd_analyze)

    s = sub.add_parser("entries", help="analyzed entries")
    s.set_defaults(func=cmd_entries)

    s = sub.add_parser("graph", help="a graph snapshot, or its outline")
    entry_opts(s)
    s.add_argument("--outline", action="store_true")
    s.add_argument("--flow", default=None)
    s.add_argument("--depth", type=int, default=None)
    s.set_defaults(func=cmd_graph)

    for name, func, helptext in (("node", cmd_node, "one node with its edges"),
                                 ("evidence", cmd_evidence, "all evidence for one node")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("id")
        entry_opts(s)
        s.set_defaults(func=func)

    s = sub.add_parser("neighbors", help="upstream / downstream of a node")
    s.add_argument("id")
    entry_opts(s)
    s.add_argument("--direction", default="both", choices=["up", "down", "both"])
    s.add_argument("--kind", default="all", choices=["control", "data", "call", "all"])
    s.add_argument("--depth", type=int, default=1)
    s.set_defaults(func=cmd_neighbors)

    s = sub.add_parser("baseline", help="show or confirm the baseline graph")
    s.add_argument("action", choices=["show", "confirm"])
    entry_opts(s)
    s.add_argument("--note", default=None)
    human_opts(s)
    s.set_defaults(func=cmd_baseline)

    s = sub.add_parser("diff", help="baseline -> current, or any two versions")
    entry_opts(s, version=False)
    s.add_argument("--from", dest="from_version", default=None)
    s.add_argument("--to", dest="to_version", default=None)
    s.set_defaults(func=cmd_diff)

    s = sub.add_parser("run", help="import / list / show / overlay / compare run records; preview <run> <key>")
    s.add_argument("action", choices=["import", "list", "show", "overlay", "compare", "preview"])
    s.add_argument("items", nargs="*")
    entry_opts(s)
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("review", help="review records")
    s.add_argument("action", choices=["add", "list", "update", "confirm", "relink"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s)
    s.add_argument("--target", default=None, help="node:<id> | edge:<id> | graph:<g>")
    s.add_argument("--node", default=None)
    s.add_argument("--kind", default=None)
    s.add_argument("--status", default=None)
    s.add_argument("--content", default=None)
    s.add_argument("--evidence", default=None, help="JSON list of evidence references")
    s.add_argument("--attention", action="store_true", help="list: only items needing attention")
    human_opts(s)
    s.set_defaults(func=cmd_review)

    s = sub.add_parser("experiment", help="comparison plans on a node")
    s.add_argument("action", choices=["save", "list", "confirm", "export"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s, version=False)
    s.add_argument("--node", default=None)
    s.add_argument("--title", default=None)
    s.add_argument("--replace", default=None, help="the step being replaced and by what")
    s.add_argument("--keep-fixed", default=None, help="inputs that must stay identical")
    s.add_argument("--criteria", default=None, help="how the outcome is judged")
    s.add_argument("--run-a", default=None)
    s.add_argument("--run-b", default=None)
    s.add_argument("--expectation", default=None)
    s.add_argument("--expected-run", default=None)
    human_opts(s)
    s.set_defaults(func=cmd_experiment)

    s = sub.add_parser("context", help="build the context for asking an AI about a selection")
    entry_opts(s)
    s.add_argument("--select", default=None, help="comma-separated node / edge ids")
    s.add_argument("--question", default=None)
    s.add_argument("--run", default=None, help="comma-separated run ids to include")
    s.add_argument("--no-code", action="store_true")
    s.add_argument("--neighbors", type=int, default=1)
    s.add_argument("--save", action="store_true", help="keep the context as a discussion record")
    s.add_argument("--with-json", action="store_true")
    s.set_defaults(func=cmd_context)

    s = sub.add_parser("resolve", help="resolve [[fr:...]] reference tokens")
    s.add_argument("tokens", nargs="*")
    s.add_argument("--text", default=None, help="text to scan for tokens")
    s.set_defaults(func=cmd_resolve)

    s = sub.add_parser("discussion", help="saved AI contexts and answers")
    s.add_argument("action", choices=["save", "list"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s)
    s.add_argument("--select", default=None)
    s.add_argument("--question", default=None)
    s.add_argument("--context", default=None)
    s.add_argument("--answer", default=None)
    s.add_argument("--author", default=None)
    s.set_defaults(func=cmd_discussion)

    s = sub.add_parser("overview", help="scan the project: entries, inputs, outputs, behaviour, parts; notes on them")
    s.add_argument("action", nargs="?", default="show", choices=["show", "note", "unnote"])
    s.add_argument("id", nargs="?", default=None)
    s.add_argument("--limit", type=int, default=12, help="entry candidates listed")
    s.add_argument("--analyze", type=int, default=5, help="entries analyzed in full for what they read and write")
    s.add_argument("--max-depth", type=int, default=None)
    s.add_argument("--section", default=None, help="note: " + ", ".join(scan.SECTIONS))
    s.add_argument("--subject", default=None, help="note: what in the section it is about (an entry key, a file)")
    s.add_argument("--content", default=None)
    human_opts(s)
    s.set_defaults(func=cmd_overview)

    s = sub.add_parser("stage", help="group consecutive steps into a named stage (a level of the graph)")
    s.add_argument("action", choices=["list", "add", "rename", "remove", "set", "reset"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s)
    s.add_argument("--flow", default=None, help="list: a function of the graph (default: the entry)")
    s.add_argument("--nodes", default=None, help="add: comma-separated steps or stages of one block")
    s.add_argument("--block", default=None, help="set / reset: the container whose steps are grouped")
    s.add_argument("--stages", default=None, help="set: JSON list of {first, last, title, note}")
    s.add_argument("--title", default=None)
    s.add_argument("--note", default=None)
    human_opts(s)
    s.set_defaults(func=cmd_stage)

    s = sub.add_parser("status", help="what is confirmed, changed, unverified and open")
    s.add_argument("--entry", default=None)
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("bundle", help="everything the canvas needs for one entry")
    entry_opts(s)
    s.set_defaults(func=cmd_bundle)

    s = sub.add_parser("export", help="write the bundle of one entry to a JSON file")
    entry_opts(s)
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_export)
    return p


def _emit(obj, pretty):
    text = json.dumps(obj, ensure_ascii=False, indent=1 if pretty else None,
                      separators=None if pretty else (",", ":"), default=str)
    data = (text + "\n").encode("utf-8")
    try:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    except AttributeError:
        sys.stdout.write(text + "\n")


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    pretty = args.pretty
    try:
        if args.stdin:
            raw = sys.stdin.buffer.read().decode("utf-8-sig")
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                raise FlowReviewError("payload-invalid", "stdin payload must be a JSON object")
            for key, value in payload.items():
                setattr(args, key, value)
        args.root = os.path.abspath(args.root)
        if not os.path.isdir(args.root):
            raise FlowReviewError("root-missing", "project root not found: %s" % args.root)
        result = args.func(args)
        out = {"ok": True}
        out.update(result)
        _emit(out, pretty)
        return 0
    except FlowReviewError as exc:
        _emit({"ok": False, "error": exc.to_dict()}, pretty)
        return 1
    except ValueError as exc:
        _emit({"ok": False, "error": {"code": "invalid-input", "message": str(exc)}}, pretty)
        return 1
    except Exception as exc:  # report, never crash without an envelope
        _emit({"ok": False, "error": {"code": "internal", "message": "%s: %s" % (type(exc).__name__, exc),
                                      "trace": traceback.format_exc()[-2000:]}}, pretty)
        return 1


if __name__ == "__main__":
    sys.exit(main())
