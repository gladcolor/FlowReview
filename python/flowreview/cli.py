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

from . import account, analyzer, asked, captions, changecheck, changereq, checks, chinese, context, diffing, effect, projectgraph, query, reviews, rules, runs, scan, stages, versions
from . import plan as plans
from . import scenarios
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
            rec = runs.import_run(store, record, source_path=path, origin="import")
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


def cmd_request(args):
    """Change requests: what is asked to be changed about a step, and where each stands."""
    store = _store(args)
    if args.action == "list":
        key = store.resolve_entry(args.entry) if (args.entry or len(store.entries()) == 1) else None
        return {"requests": changereq.listing(store, key, open_only=args.open)}
    if args.action != "add" and not args.id:
        raise FlowReviewError("request-invalid", "pass the id of the request")
    if args.action == "show":
        # several ids, separated by commas: one task made of all of them
        if "," in args.id:
            return changereq.briefs(store, [i.strip() for i in args.id.split(",")])
        return changereq.brief(store, args.id)
    if args.action == "effect":
        # what the change did to the values: a run from before it against one from after
        records = store.load_reviews()
        rec = changereq._get(records, args.id)
        snapshot = store.current_snapshot(rec["entry"])
        found = effect.for_request(store, rec, snapshot, query._runs_for_entry(store, rec["entry"]),
                                   records=records)
        return {"effect": found,
                "text": effect.text(found) if found else
                "The graph is the one this was asked on: nothing has changed since.\n"}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("author-invalid", "pass --author ai:<name>")
    if args.action in ("add", "plan"):
        single = getattr(args, "scenario", None)
        if ((single is not None and (not isinstance(single, str) or args.scenarios is not None))
                or (args.scenarios is not None and not isinstance(args.scenarios, list))):
            raise FlowReviewError("plan-invalid", "give scenarios as a list of ids, or scenario as one id")
        args.scenario = args.scenarios if args.scenarios is not None else single
    if args.action == "add":
        if not args.target or ":" not in args.target:
            raise FlowReviewError("request-invalid", "pass --target node:<id> (or graph:<g>)")
        ttype, tid = args.target.split(":", 1)
        choices = dict(before=args.before, scenario=args.scenario, rules=args.rules, checks=args.checks)
        rec = reviews.add(store, args.entry, ttype, tid, "request", args.content or "", author,
                          graph_version=args.version, human=args.human,
                          plan=choices if args.scenario is not None or any(choices.values()) else None)
        return {"request": rec, "plan": plans.of(rec)}
    if args.action == "plan":
        # what will settle it: a run from before the change, rules that must hold, checks that must pass
        rec = plans.set_plan(store, args.id, author, human=args.human, before=args.before,
                             rules=args.rules, checks=args.checks, scenario=args.scenario)
        return {"request": rec, "plan": plans.of(rec)}
    if args.action == "handoff":
        # several ids, separated by commas: handed on together, as one task
        done = changereq.handoff(store, args.id, args.to or "", author, human=args.human, task=args.task)
        return {"request": done[0], "requests": done} if isinstance(done, list) else {"request": done}
    if args.action == "report":
        return {"request": changereq.report(store, args.id, author, args.content or "", human=args.human)}
    raise FlowReviewError("query-invalid", "unknown request action")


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


def _overlay_author(args):
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if reviews._author_kind(author) == "human" and not args.human:
        raise FlowReviewError("human-required", "a human author requires a person's action")
    return author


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
    author = _overlay_author(args)
    if args.action == "note":
        note = scan.add_note(store, args.section or "", args.content or "", author, args.subject or "")
        return {"note": note}
    if args.action == "unnote":
        if not args.id:
            raise FlowReviewError("note-invalid", "pass the note id")
        return {"removed": scan.remove_note(store, args.id, author)}
    raise FlowReviewError("query-invalid", "unknown overview action")


def cmd_check(args):
    """Checks: accepted behaviour of a step, kept so that it can be run again (by the recorder)."""
    store = _store(args)
    if args.action == "list":
        key = store.resolve_entry(args.entry) if (args.entry or len(store.entries()) == 1) else None
        return {"checks": checks.for_entry(store, key)}
    if args.action == "show":
        if not args.id:
            raise FlowReviewError("check-invalid", "pass the id of the check")
        return {"check": checks.get(store, args.id)}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("human-required", "a check is made or removed by a person, from the extension")
    if args.action == "add":
        if not (args.node and args.run):
            raise FlowReviewError("check-invalid", "pass --node <id> and --run <run id>")
        check = checks.add(store, args.entry, args.node, args.run, args.statement or "", author,
                           human=args.human, request=args.request, title=args.title)
        return {"check": check}
    if args.action == "remove":
        if not args.id:
            raise FlowReviewError("check-invalid", "pass the id of the check")
        return checks.remove(store, args.id, author, human=args.human)
    raise FlowReviewError("query-invalid", "unknown check action")


def cmd_rule(args):
    store = _store(args)
    if args.action == "list":
        key = store.resolve_entry(args.entry) if args.entry else None
        return {"rules": rules.listing(store, key)}
    if args.action in ("show", "remove") and not args.id:
        raise FlowReviewError("rule-invalid", "pass the id of the rule")
    if args.action == "show":
        return {"rule": rules.get(store, args.id)}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not args.human:
        raise FlowReviewError("human-required", "a rule is made or removed by a person, from the extension")
    if args.action == "remove":
        return rules.remove(store, args.id, author, human=args.human)
    target, _, node = (args.target or "").partition(":")
    pair = _split(args.runs)
    if target != "node" or not node or len(pair) != 2:
        raise FlowReviewError("rule-invalid", "pass --target node:<id> and --runs A,B")
    rule = rules.add(store, args.entry, node, pair[0], pair[1], args.expect, args.statement, author,
                     human=args.human, request=args.request,
                     outputs=_split(args.outputs) if args.outputs is not None else None)
    return {"rule": rule}


def cmd_scenario(args):
    store = _store(args)
    if args.action != "step" and (args.accept is not None or args.drop is not None):
        raise FlowReviewError("usage", "--accept and --drop are only for scenario step")
    if args.action == "list":
        key = store.resolve_entry(args.entry) if args.entry else None
        # and the records of scenarios.json that are not whole: left out above, and said here,
        # whatever entry was asked for (such a record may not say which it is of)
        return {"scenarios": scenarios.listing(store, key), "scenariosDamaged": scenarios.damaged(store)}
    if args.action == "show":
        return scenarios.show(store, args.id, thorough=args.thorough)
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if args.action == "remove":
        return scenarios.remove(store, args.id, author, human=args.human)
    if args.action == "step":
        options = [value for value in (args.accept, args.drop) if value is not None]
        if not args.id or len(options) != 1 or (isinstance(options[0], list) and len(options[0]) != 1):
            raise FlowReviewError("usage", "scenario step needs an id and exactly one of --accept NODE or --drop NODE")
        node = options[0][0] if isinstance(options[0], list) else options[0]
        if args.accept is not None:
            scenarios.accept_step(store, args.id, node, author, human=args.human,
                                  expected=getattr(args, "replacement", None))
        else:
            with store.reviews_locked():
                scenarios.drop_step(store, args.id, node, author, human=args.human)
                return scenarios.show(store, args.id)
        return scenarios.show(store, args.id)
    return {"scenario": scenarios.add(store, args.run, args.title, author, human=args.human, reach=args.reach)}


def cmd_check_change(args):
    """The quick check of a change: starts from Git, runs nothing, writes nothing."""
    if args.commits:
        return dict(versions.recent(args.root), moments=asked.moments(args.root))
    if args.mark:
        return asked.mark(args.root, args.mark, args.expect)
    then = None
    if args.moment and args.until:
        raise FlowReviewError("usage", "--from compares with the working folder and cannot be combined with --until")
    if args.moment:
        then = asked.moment(args.root, args.moment)
        if then is None and args.moment != "auto":
            raise FlowReviewError("moment-missing", "how the folder stood then is not kept, or it has gone to another branch since")
    if args.task is not None and not isinstance(args.task, str):
        raise FlowReviewError("payload-invalid", "the task must be text")
    if args.said is not None and not isinstance(args.said, str):
        raise FlowReviewError("payload-invalid", "what was said must be text")
    if (args.asked == "-") + (args.report == "-") + bool(args.stdin) > 1:
        raise FlowReviewError("payload-invalid", "only one of --stdin, --asked - and --report - can read stdin")
    store = _store(args)
    stands = asked.digest(args.root) if args.flows and not args.until else None
    result = changecheck.check(args.root, then["commit"] if then else args.since, None if then else args.until, store=store,
                               was=then and then["files"],
                               report=_report(args, args.report) if args.report else args.said,
                               asked=_report(args, args.asked, "task") if args.asked else args.task,
                               against=[_named(args, p) for p in args.against or ()], flows=args.flows)
    if then:
        del result["since"]["asked"]
        result["since"].update(moment=then["moment"], at=then["at"])
    elif args.moment and args.since == "HEAD" and asked.left(args.root):
        changecheck.left(result, asked.left(args.root))
    if args.flows and not args.until:
        result["stands"] = stands if stands and asked.digest(args.root) == stands else None
    if args.text:
        result = {"text": changecheck.text(result, lang=args.lang), "verdict": result["verdict"]}
    else:
        result["told"] = changecheck.text(result, limit=40, brief=True)
        if args.lang == "zh":
            chinese.add(result)
    result["exit"] = changecheck.EXIT[result["verdict"]] if args.exit_code else 0
    return result


def cmd_explain(args):
    """What the steps of a change do, in a sentence, where the source does not say."""
    store = _store(args)
    waiting = changecheck.unexplained(args.root, args.since, args.until, store, args.function)
    if args.action == "list":
        return {"functions": waiting}
    return account.say(store, waiting, args.sentences, args.author)


def _named(args, name):
    """A path as it was typed: from where the command is run, else from the project."""
    inside = os.path.join(args.root, name)
    return inside if not os.path.exists(name) and os.path.exists(inside) else name


def _report(args, name, what="report"):
    """The text of a report or a task: a file, or ``-`` for what is piped in."""
    if name == "-":
        return sys.stdin.buffer.read().decode("utf-8-sig", "replace")
    name = _named(args, name)
    try:
        with open(name, encoding="utf-8-sig", errors="replace") as f:
            return f.read()
    except OSError as exc:
        raise FlowReviewError(what + "-missing", "cannot read the %s %s: %s" % (what, name, exc.strerror or exc))


def cmd_check_report(args):
    """A report held against the project and against the files its results are in."""
    result = changecheck.check_report(args.root, _report(args, args.report), [_named(args, p) for p in args.against or ()])
    if args.text:
        result = {"text": changecheck.text(result, limit=40), "verdict": result["verdict"]}
    result["exit"] = changecheck.EXIT[result["verdict"]] if args.exit_code else 0
    return result


def _hook(args, heard):
    """What an assistant's Stop hook prints: a message for the person when the change is one
    that was not told yet, and nothing in every other case. When a message is sent
    (UserPromptSubmit) it is kept with the state of the folder, and nothing is printed: what is
    printed there would be read by the assistant. It never blocks and never fails.

    ``heard`` gets the name of the event, for the one who waits."""
    import hashlib
    try:
        # A client may keep its pipe open after sending the event.
        data = bytearray()
        while True:
            chunk = os.read(sys.stdin.fileno(), 65536)
            if not chunk:
                event = json.loads(data or b"{}")
                break
            data.extend(chunk)
            if len(data) > 4 * 1024 * 1024:
                # It may be a newer instruction. Forget the old one without keeping this.
                event = {"hook_event_name": "UserPromptSubmit"}
                break
            if chunk.rstrip().endswith(b"}"):
                try:
                    event = json.loads(data)
                    break
                except ValueError:
                    pass
        if not isinstance(event, dict) or event.get("stop_hook_active"):
            return ""
        heard.append(event.get("hook_event_name"))
        root = args.root if os.path.abspath(args.root) != os.getcwd() or not event.get("cwd") else event["cwd"]
        if not os.path.isdir(root):
            return ""
        project = os.environ.get("CLAUDE_PROJECT_DIR")        # an assistant can have gone into a folder of it
        if project and os.path.isdir(project) and os.path.realpath(root).startswith(os.path.join(os.path.realpath(project), "")):
            root = project
        if heard[0] == "UserPromptSubmit":
            asked.keep(root, event)
            return ""
        if heard[0] not in (None, "Stop") or (heard[0] is None and "prompt" in event):
            return ""
        store = Store(root, args.store)
        said = event.get("last_assistant_message")
        note = None
        try:
            note = asked.recall(root, event.get("session_id")) if args.since == "HEAD" else None
            if note:
                result = changecheck.check_turn(root, note, store, said)
                asked.answered(root, event.get("session_id"), note["turn"])
            else:
                result = changecheck.check(root, args.since, store=store,
                                           report=said if isinstance(said, str) and said.strip() else None)
            if not result["files"]:
                return ""
            told = changecheck.text(result, limit=8, brief=True, lang=args.lang)
            what = [result["files"], result["functions"], told]
        except FlowReviewError as exc:
            if exc.code != "git-missing":       # an assistant whose change nobody checked is not one whose change holds
                told = what = ("没有检查：%s" if args.lang == "zh" else "NOT CHECKED. %s") % exc.message
            else:
                told = what = "没有检查：Git 里没有可以对照的版本。先提交一个你信得过的版本，下一次改动就会与它对照。" if args.lang == "zh" else \
                    "NOT CHECKED. %s. Commit a version you trust, and the next change is checked against it." % exc.message
        mark = hashlib.sha256(json.dumps([note and note["turn"], what], sort_keys=True).encode()).hexdigest()
        last = asked.place(root, "hook")
        if asked.read(last, 64) == mark:
            return ""
        asked.write(last, mark)
        return json.dumps({"systemMessage": "Flow Review: " + told}) + "\n"
    except Exception:                       # an assistant's turn must not end in a trace of ours
        return ""


def cmd_caption(args):
    """Captions: what a step does, in a sentence, where the source does not say."""
    store = _store(args)
    key, snap = _snapshot(store, args)
    if args.action == "list":
        return {"entry": key, "graphVersion": snap["graphVersion"],
                "captions": captions.listing(snap, args.flow, missing=not args.all)}
    author = args.author or ("human:" + (args.by or "user") if args.human else None)
    if not author:
        raise FlowReviewError("author-invalid", "pass --author ai:<name>")
    if args.action == "set":
        items = args.captions
        if isinstance(items, str):
            try:
                items = json.loads(items)
            except ValueError as exc:
                raise FlowReviewError("caption-invalid", "--captions is not valid JSON: %s" % exc)
        if items is None and args.id:
            items = [{"id": args.id, "text": args.text or ""}]
        return dict(captions.set_many(store, snap, items, author, human=args.human), entry=key)
    if args.action == "remove":
        if not args.id:
            raise FlowReviewError("caption-invalid", "pass the id of the step")
        return {"entry": key, "removed": captions.remove(store, args.id, author, human=args.human)}
    raise FlowReviewError("query-invalid", "unknown caption action")


def cmd_stage(args):
    """Stages: steps of one block grouped into a higher level of the graph."""
    store = _store(args)
    key, snap = _snapshot(store, args)
    if args.action == "list":
        return {"entry": key, "stages": stages.listing(snap, args.flow)}
    author = _overlay_author(args)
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
    store.write_json(os.path.abspath(out), data, explicit_export=bool(args.out))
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

    s = sub.add_parser("request", help="change requests: what is asked to change about a step, and where it stands")
    s.add_argument("action", choices=["list", "show", "effect", "add", "report", "handoff", "plan"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s)
    s.add_argument("--scenario", dest="scenarios", action="append", help="add, plan: repeat for each scenario")
    s.add_argument("--before", default=None, help="plan: the run the change is to be set against")
    s.add_argument("--rules", default=None, help="plan: ids of the rules that must hold, separated by commas")
    s.add_argument("--checks", default=None, help="plan: ids of the checks that must still pass")
    s.add_argument("--target", default=None, help="add: node:<id> | graph:<g>")
    s.add_argument("--content", default=None, help="add: what should change; report: what was done")
    s.add_argument("--open", action="store_true", help="list: only those not accepted or withdrawn")
    s.add_argument("--to", default=None, help="handoff: the assistant it was given to")
    s.add_argument("--task", default=None, help="handoff: the file the task was written to")
    human_opts(s)
    s.set_defaults(func=cmd_request)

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

    s = sub.add_parser("check", help="accepted behaviour of a step, kept to be run again (run with flowreview_record.py --check)")
    s.add_argument("action", choices=["list", "show", "add", "remove"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s, version=False)
    s.add_argument("--node", default=None, help="add: the step")
    s.add_argument("--run", default=None, help="add: the run whose observation of the step was accepted")
    s.add_argument("--statement", default=None, help="add: what was accepted, in words")
    s.add_argument("--title", default=None)
    s.add_argument("--request", default=None, help="add: the change request this closes")
    human_opts(s)
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("rule", help="a relation between two calls of one entry (run with flowreview_record.py --rule)")
    s.add_argument("action", choices=["list", "show", "add", "remove"])
    s.add_argument("id", nargs="?")
    entry_opts(s, version=False)
    s.add_argument("--target", help="add: node:<id>")
    s.add_argument("--runs", help="add: two run ids, A,B")
    s.add_argument("--expect", choices=["same", "differs"])
    s.add_argument("--statement", help="add: what should hold between calls")
    s.add_argument("--request", help="add: related change request")
    s.add_argument("--outputs", help="add: comma-separated output names (default: all)")
    human_opts(s)
    s.set_defaults(func=cmd_rule)

    s = sub.add_parser("scenario", help="keep a way to run an entry again")
    s.add_argument("action", choices=["list", "show", "add", "remove", "step"])
    s.add_argument("--accept", action="append", metavar="NODE", help="step: keep the current statement at this id")
    s.add_argument("--drop", action="append", metavar="NODE", help="step: forget this required step")
    s.add_argument("id", nargs="?")
    entry_opts(s, version=False)
    s.add_argument("--run", help="add: the run to repeat")
    s.add_argument("--title")
    s.add_argument("--reach", help="add: comma-separated ids of the steps to reach")
    human_opts(s)
    s.add_argument("--thorough", action="store_true", help="show: check every named input as before a run")
    s.set_defaults(func=cmd_scenario)

    s = sub.add_parser("check-change", help="the quick check of a change: what a Git diff did to the program")
    s.add_argument("--since", default="HEAD", help="the version to compare with: a commit, branch or tag (default: HEAD)")
    s.add_argument("--until", default=None, help="a later commit to stop at (default: the folder as it is)")
    s.add_argument("--report", metavar="FILE", help="what was said about the change, to hold against it (- reads it from stdin)")
    s.add_argument("--asked", metavar="FILE", help="the task the change was made for, to hold the change against (- reads it from stdin)")
    s.add_argument("--against", nargs="+", metavar="PATH", help="files or folders of results to look the report's numbers up in")
    s.add_argument("--hook", action="store_true", help="as a hook of Claude Code or Codex (Stop, and UserPromptSubmit to know the message): reads their event from stdin")
    s.add_argument("--text", action="store_true", help="print it to be read, not as JSON")
    s.add_argument("--lang", choices=["en", "zh"], default="en", help="zh: the text in Chinese; in the JSON every sentence in Chinese beside the English one")
    s.add_argument("--exit-code", action="store_true", help="exit with 4 when it does not hold, 5 when that cannot be told")
    s.add_argument("--from", dest="moment", choices=["seen", "start", "asked", "auto"], help="compare with how the folder stood at a moment that was kept instead of with a commit: "
                   "when the person said they had seen it, when watching began, or when they sent their last message (auto: the first two, in that order, else --since)")
    s.add_argument("--mark", choices=["seen", "start"], help="only keep how the folder stands now (outside the project, for this user)")
    s.add_argument("--expect", help="with --mark: the `stands` of the check that was looked at; refused when the folder has changed since")
    s.add_argument("--commits", action="store_true", help="only list the commits and moments it can start from")
    s.add_argument("--flows", action="store_true", help="with the data flow of every changed function, its parameters, and what kept runs showed")
    s.set_defaults(func=cmd_check_change, said=None, task=None)

    s = sub.add_parser("explain", help="a sentence for each step of a change whose source does not say what it does")
    s.add_argument("action", choices=["list", "set"], help="list: the steps without one; set: `sentences` ([{id, text}]) and `author` from --stdin")
    s.add_argument("--since", default="HEAD")
    s.add_argument("--until", default=None)
    s.add_argument("--function", help="only this one: its key or its name")
    s.add_argument("--author", help="set: ai:<name>")
    s.set_defaults(func=cmd_explain, sentences=None)

    s = sub.add_parser("check-report", help="hold a report against the project, and its numbers against the results")
    s.add_argument("report", help="the report, a text or Markdown file (- reads it from stdin)")
    s.add_argument("--against", nargs="+", metavar="PATH", help="files or folders of results to look its numbers up in")
    s.add_argument("--text", action="store_true", help="print it to be read, not as JSON")
    s.add_argument("--exit-code", action="store_true", help="exit with 4 when it does not hold, 5 when that cannot be told")
    s.set_defaults(func=cmd_check_report)

    s = sub.add_parser("caption", help="say in one line what a step does, where the source does not")
    s.add_argument("action", choices=["list", "set", "remove"])
    s.add_argument("id", nargs="?", default=None)
    entry_opts(s)
    s.add_argument("--flow", default=None, help="list: a function of the graph (default: the entry)")
    s.add_argument("--all", action="store_true", help="list: also the steps that already say what they do")
    s.add_argument("--captions", default=None, help="set: JSON list of {id, text}")
    s.add_argument("--text", default=None, help="set: the caption of the one step named")
    human_opts(s)
    s.set_defaults(func=cmd_caption)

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
    _write(text + "\n")


def _write(text):
    try:
        sys.stdout.buffer.write(text.encode("utf-8", "backslashreplace"))
        sys.stdout.buffer.flush()
    except AttributeError:
        sys.stdout.write(text)


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.func == cmd_check_change and args.hook:
        # Bound the whole Stop command, including a stalled pipe or Git. Only
        # the main thread may write, and an error must never use the CLI envelope.
        import threading
        import warnings
        answer, heard = [], []
        worker = threading.Thread(target=lambda: answer.append(_hook(args, heard)), daemon=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            worker.start()
            worker.join(8)
            if worker.is_alive() and heard and heard != ["UserPromptSubmit"]:
                worker.join(37)
            if answer and answer[0]:
                _write(answer[0])
        return 0
    pretty = args.pretty
    try:
        if args.stdin:
            raw = sys.stdin.buffer.read().decode("utf-8-sig")
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                raise FlowReviewError("payload-invalid", "stdin payload must be a JSON object")
            for key, value in payload.items():
                if key == "human" and type(value) is not bool:
                    # "false" is a string, and a string is true: only the two words of JSON count
                    raise FlowReviewError("payload-invalid", "`human` must be true or false")
                setattr(args, key, value)
        args.root = os.path.abspath(args.root)
        if not os.path.isdir(args.root):
            raise FlowReviewError("root-missing", "project root not found: %s" % args.root)
        result = args.func(args)
        out = {"ok": True}
        out.update(result)
        quick = args.func in (cmd_check_change, cmd_check_report)
        status = out.pop("exit", 0) if quick else 0
        if quick and "text" in result:
            _write(out["text"])
        else:
            _emit(out, pretty)
        return status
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
