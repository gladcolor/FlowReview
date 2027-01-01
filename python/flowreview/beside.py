"""One call, made on the code as it is and on the version before the change.

This EXECUTES the project, twice, after a person asked for it (``flowreview_record.py --beside``).
Without it the first change anybody looks at has nothing to be compared with: the page could only
say that a run recorded now will tell something after the *next* change.

The version before is laid out in the temporary folder and removed afterwards. The call is one
the person gave, one a kept run was made with, or a test of the project: a library has no
entry that could be started by itself, and its tests are calls somebody has thought about.
Both runs are ordinary records in the store; ``outcome.py`` sets them side by side.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4

from . import asked, changecheck, outcome, runs, versions
from .model import FlowReviewError
from .store import Store

LARGEST = 1024 * 1024 * 1024        # bytes of files that are not in Git, copied for the version before
AGAIN = 60 * 1000                   # ms: a run no longer than this is made once more, to see whether it is steady
FAILED = (0, 3)                     # exit statuses of the recorder that leave a record


def how(entry):
    """What runs a test: pytest where the interpreter has it, else what the test is."""
    if importlib.util.find_spec("pytest"):
        return "pytest"
    return "unittest" if "." in entry.partition("::")[2] else "call"


def _record(store, root, book, entry, call, extra, cwd=None):
    """One run in an interpreter of its own. Returns its record (with the summary's word on moved source)."""
    rid = "r_" + uuid4().hex[:16]
    launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flowreview_record.py")
    path = store.path("cache", rid + ".json")
    cmd = [sys.executable] + (["-I"] if sys.flags.isolated else []) + [
        "-B", launcher, "--root", root, "--store", book.dir, "--import", "--entry", entry, "--run-id", rid,
        "--call-json", "@" + path, "--steady"] + extra
    if cwd:
        cmd += ["--cwd", os.path.join(root, cwd)]
    store.write_json(path, call, as_given=True)
    try:
        done = subprocess.run(cmd, cwd=root, env=dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", **(versions.apart(root) if "--stands-for" in extra else {})),
                              stderr=subprocess.PIPE)
    finally:
        os.unlink(path)
    logs, _, last = done.stderr.decode("utf-8", "replace").rstrip().rpartition("\n")
    if logs:
        sys.stderr.write(logs + "\n")
    if done.returncode not in FAILED:
        try:
            last = json.loads(last)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        raise FlowReviewError("record-error", last or "the recorder ended with %s" % done.returncode)
    return book.load_run(rid)


def _bring(root, folder, made, test, changed):
    """What the call needs and the old version does not hold: files Git does not have, and the
    tests as they are now, because here a test is the call. Returns what was too large."""
    wanted, left, spent = [], [], 0
    if test:
        wanted += [f["path"] for f in changed if f["status"] != "removed" and changecheck.is_test(f["path"])]
        entry = (made.get("entry") or {}).get("file")
        wanted += [f for f in list(runs.code_of(made)) + [entry] if f and changecheck.is_test(f)]
    files = made.get("files") or {}
    # an input the run changed itself is not what it was: the version before gets what is there now
    wanted += [p for p in files.get("read") or () if not os.path.lexists(os.path.join(folder, p))]
    for rel in dict.fromkeys(wanted):
        source, target = os.path.join(root, rel), os.path.join(folder, rel)
        if os.path.isabs(rel) or rel.startswith("..") or not os.path.isfile(source):
            continue
        size = os.path.getsize(source)
        if spent + size > LARGEST:
            left.append(rel)
            continue
        spent += size
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(source, target)
    return left


def _touched(run, snap, keys):
    seen = runs._positive(run)
    return any(f["key"] in keys and f["root"] in seen for f in snap["flows"])


def _roots(snap, run):
    seen = runs._positive(run)
    return {f["key"]: seen[f["root"]] for f in snap["flows"] if f["root"] in seen}


def _others(one, two):
    """The functions that gave something else in two runs: ``(record, graph)`` each."""
    a, b = _roots(one[1], one[0]), _roots(two[1], two[0])
    return [key for key in b if key in a and runs.compare_observations(a[key], b[key])["state"] == "different"]


def _graph(book, rec):
    return book.load_snapshot((rec.get("link") or {}).get("graphVersion"))


def _worth(one):
    """How much a pair says of the change; the smallest says the most. A test that passed before
    and fails now is what everybody wants to know, and a test that gives the same says little."""
    made, old = one["made"], one["old"]
    if old is None:
        return 5
    ok, was = made["status"] == "ok", old["status"] == "ok"
    if was and not ok:
        return 0
    differs = bool(_others((old, one["was"]), (made, one["snap"])))
    return (1 if ok != was or differs else 3) if ok else 2 if differs else 4


def _keep(store, rec, snap):
    """Take a record from the store it was made in into the store of the project."""
    for name in ("link", "importedAt", "origin", "recordDigest"):
        rec.pop(name, None)
    store.save_snapshot(snap, current=False)
    return runs.import_run(store, rec, origin="recorder")


class _Before:
    """The version before the change in a folder of its own, laid out when it is first needed."""

    def __init__(self, store, commit, was, result, folder, cwd, say):
        self.store, self.commit, self.was, self.result, self.cwd, self.say = store, commit, was, result, cwd, say
        self.folder, self.laid = os.path.join(folder, "before", os.path.basename(store.root) or "project"), False

    def run(self, made, entry, call):
        """``(record, graph, None)``, or ``(None, None, why there is none)``."""
        root = self.store.root
        if not self.laid:
            os.makedirs(self.folder)
            versions.lay_out(root, self.commit, self.folder, self.was)
            self.laid = True
        left = _bring(root, self.folder, made, "test" in call, self.result["files"])
        if left:
            self.say("Too large to copy for the version before: %s" % ", ".join(left[:4]))
        file = entry.partition("::")[0]
        if not os.path.isfile(os.path.join(self.folder, file)):
            return None, None, "the version before has no %s" % file
        if self.cwd:
            os.makedirs(os.path.join(self.folder, self.cwd), exist_ok=True)
        self.say("\nOn the version before the change, in a copy in the temporary folder: %s" % entry)
        book = Store(self.folder, os.path.join(self.folder, ".flowreview"))
        try:
            old = _record(self.store, self.folder, book, entry, call, ["--stands-for", root, "--label", "the version before the change"], self.cwd)
        except FlowReviewError as exc:
            return None, None, exc.message
        if old.get("foreign"):
            return None, None, "the copy was run with the code of the project itself (%s): it is installed in place" % old["foreign"][0]
        return old, _graph(book, old), None


def run(store, since="HEAD", moment=None, like=None, entry=None, call=None, tests=(), label="", say=print):
    """Make the call on both versions and keep both records. Returns ``{"after", "before", "why"?}``.

    Of several tests one pair is kept: the one that says the most of the change (``_worth``)."""
    root = store.root
    then = asked.moment(root, moment) if moment else None
    if moment and then is None and moment != "auto":
        raise FlowReviewError("moment-missing", "how the folder stood then is not kept, or it has gone to another branch since")
    commit, was = (then["commit"], then["files"]) if then else (versions.commit_of(root, since), None)
    if not (like or entry or tests):
        offered = (changecheck.check(root, commit, was=was, store=store, flows=True).get("ran") or {}).get("beside")
        if not offered:
            raise FlowReviewError("nothing-to-run", "there is a pair of runs already, or no test comes to what changed: name a call with --entry, --test or --like")
        like, tests = offered.get("run"), offered.get("tests") or ()
    result = changecheck.check(root, commit, was=was)
    keys = {f["key"] for f in result["functions"] if f["behaviour"]}
    keys |= {f["from"] for f in result["functions"] if f.get("from")}
    cwd = None
    if like:
        earlier = store.load_run(like)
        call, entry, cwd = runs_call(earlier), (earlier.get("entry") or {}).get("key"), earlier.get("cwd")
        if call is None:
            raise FlowReviewError("run-invalid", "run `%s` does not say what the entry was called with, so the call cannot be made again" % like)
        tests = [entry] if "test" in call else ()
    store.ensure()
    label = label or "beside the version before the change"
    folder = os.path.realpath(tempfile.mkdtemp(prefix="flowreview-before-"))
    try:
        before = _Before(store, commit, was, result, folder, cwd, say)
        # one of several tests is kept: they are made in a store that goes with the folder
        book = Store(root, os.path.join(folder, "aside")) if tests else store
        book.ensure()
        best, spent, last = None, 0, None
        for key in list(tests) or [entry]:
            if best and (best["worth"] == 0 or spent > AGAIN):
                break
            given = {"test": how(key)} if tests else call or {}
            say("\nOn the code as it is: %s" % key)
            made = last = _record(store, root, book, key, given, ["--label", label], cwd)
            one = {"key": key, "call": given, "made": made, "snap": _graph(book, made)}
            came = not tests or _touched(made, one["snap"], keys)
            if made["status"] != "ok" or not came:
                say("%s%s." % ("It does not pass: " + str(made.get("error") or "").split("\n")[0].rstrip(".") if made["status"] != "ok" else "It passes",
                               "" if came else ", and did not come to what changed"))
            if not came:
                continue
            one["old"], one["was"], one["why"] = before.run(made, key, given)
            one["worth"] = _worth(one)
            spent += (made.get("durationMs") or 0) + ((one["old"] or {}).get("durationMs") or 0)
            if best is None or one["worth"] < best["worth"]:
                best = one
        if best is None:
            return {"after": None, "before": None, "status": last["status"], "entry": last["entry"]["key"], "why": "no test that was tried comes to what changed"}
        made, old, entry, call = best["made"], best["old"], best["key"], best["call"]
        if tests:
            made = _keep(store, made, best["snap"])
        out = {"after": made["runId"], "before": None, "status": made["status"], "entry": entry}
        if old is None:
            return dict(out, why=best["why"])
        old["madeFor"] = {"kind": "beside", "id": made["runId"]}
        if (made["status"] == "ok") == (old["status"] == "ok") and (made.get("durationMs") or 0) <= AGAIN:
            # is it the change, or does it give something else each time?
            say("\nOnce more on the code as it is: does it give the same twice?")
            twin = Store(root, os.path.join(folder, "twin"))
            twin.ensure()
            again = _record(store, root, twin, entry, call, ["--label", "once more"], cwd)
            moving = _others((made, best["snap"]), (again, _graph(twin, again)))[:20]
            old["unsteady"] = moving                      # nothing in it: it was tried, and gave the same twice
        out["before"] = _keep(store, old, best["was"])["runId"]
        if old.get("unsteady"):
            out["unsteady"] = old["unsteady"]
        return out
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def runs_call(run):
    from .plan import replayable
    return replayable(run)


def told(store, result, since, moment, say=print):
    """What came of it, as the page says it."""
    then = asked.moment(store.root, moment) if moment else None
    check = changecheck.check(store.root, then["commit"] if then else since, was=then and then["files"], store=store, flows=True)
    if result.get("why"):
        say("\nThere is no run from before the change to set beside it: %s" % result["why"])
    say("\n" + changecheck.text(check))
    for row in (check.get("ran") or {}).get("result") or ():
        if row.get("differs"):
            say("  %s: %s -> %s" % tuple([row["name"] or "the result"] + [outcome.short(row.get(side)) for side in ("before", "after")]))
    return check
