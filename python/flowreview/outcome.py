"""What the changed functions really worked out, where kept runs show it.

Nothing is run here. A run in the store was recorded on some version of the code; it speaks for a
side of the change (before, after) when every file it was recorded on is, on that side, as it was
then. With a run on each side, made with the same call, the values of a step stand next to each
other; with one, the page shows that one and says of which side it is.
"""

from __future__ import annotations

import ast
import hashlib
import math
import re
from fractions import Fraction

from . import plan, runs
from .checks import a_state
from .model import canonical_json, ordered_json, sha_bytes
from .veil import HIDDEN, keeps, secret, veil

MOST_PICTURES = 3 * 1024 * 1024                # base64 characters of one answer
SHOWN = 8                                      # values of one step
TESTS = re.compile(r"(^|/)(tests?|testing)(/|$)|(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$", re.I)


class _Side:
    """The files of one version of the project, known by their contents."""

    def __init__(self, project):
        self.project, self.known = project, {}

    def marks(self, path):
        """The digests a file can have on disk: Git may keep another line end than the folder has."""
        if path not in self.known:
            try:
                data = self.project.read(path, 64 * 1024 * 1024)
            except OSError:
                self.known[path] = frozenset()
            else:
                plain = data.replace(b"\r\n", b"\n")
                ways = {data, plain, plain.replace(b"\n", b"\r\n")}
                self.known[path] = frozenset([sha_bytes(d) for d in ways] + [hashlib.sha1(d).hexdigest()[:16] for d in ways])
        return self.known[path]

    def fits(self, rec, snap, now=None):
        """``now``: the side of the code as it is. Where a test is the call, the test is taken from
        there for both sides: it is what was called, and not what is looked at."""
        if not snap.get("files") or (runs.content_of(rec) and runs.content_of(rec) != runs.content_of(snap)):
            return False

        def known(path, mark):
            return mark in self.marks(path) or now is not None and a_test(rec) and bool(TESTS.search(path)) and mark in now.marks(path)
        if not all(f.get("sha256") and known(f["path"], f["sha256"]) for f in snap["files"]):
            return False
        if (rec.get("files") or {}).get("moreCode"):
            return False
        for path, state in runs.code_of(rec).items():
            if not a_state(state) or not state[2] or not known(path, state[2]):
                return False
        return True


def a_test(rec):
    """Whether the call was a test of the project."""
    return isinstance(rec.get("call"), dict) and "test" in rec["call"]


def repeatable(rec):
    return plan.replayable(rec) is not None


def _call(rec):
    entry = (rec.get("entry") or {}).get("key")
    if entry and plan.replayable(rec) is not None:
        return entry, plan.call_stamp(rec)
    return None


def _when(rec):
    return rec.get("startedAt") or rec.get("importedAt") or ""


def choose(store, before, after, wanted):
    """``(run before, run after)`` with their graphs, each None or ``(record, snapshot)``: the
    latest two that were called alike, else the latest of either side. ``wanted``: keys of the
    changed functions; a run that saw none of them says nothing here."""
    sides = {"before": _Side(before), "after": _Side(after)}
    fit, snaps = {"before": [], "after": []}, {}
    for rec in store.list_runs():
        version = (rec.get("link") or {}).get("graphVersion")
        if not version or rec.get("origin") != "recorder" or rec.get("sourceMoved"):
            continue
        if version not in snaps:
            snaps[version] = store.load_snapshot(version)
        snap = snaps[version]
        if snap is None or (rec.get("entry") or {}).get("key") != snap["entry"]["key"]:
            continue
        seen = runs._positive(rec)
        if not any(f["key"] in wanted and f["root"] in seen for f in snap["flows"]):
            continue
        matched = [side for side in fit if sides[side].fits(rec, snap, sides["after"])]
        if len(matched) == 1:  # nothing in the record distinguishes two matching sides
            fit[matched[0]].append((rec, snap))
    for side in fit:
        fit[side].sort(key=lambda r: _when(r[0]), reverse=True)
    by_call = {}
    for a in fit["before"]:
        call = _call(a[0])
        if call is not None:
            by_call.setdefault(call, a)
    for b in fit["after"]:
        a = by_call.get(_call(b[0]))
        if a and a[0]["runId"] != b[0]["runId"]:
            return a, b
    # Two columns on the page explicitly assert the same call.
    if fit["after"]:
        return None, fit["after"][0]
    return (fit["before"] or [None])[0], None


def _summary(value):
    if not isinstance(value, dict):
        return {"text": str(value)}
    out = {"text": veil(str(value["repr"]))[:400] if value.get("repr") is not None else "<%s>" % value.get("type", "value")}
    if value.get("shape") is not None:
        out["shape"] = value["shape"]
    kind = value.get("dtype") or str(value.get("type") or "").split(".")[-1]
    if kind:
        out["type"] = kind
    if value.get("len") is not None:
        out["len"] = value["len"]
    stats = value.get("stats")
    if isinstance(stats, dict):
        out["stats"] = {k: stats[k] for k in ("min", "max", "mean") if type(stats.get(k)) in (int, float) and -1e308 <= stats[k] <= 1e308}
    if isinstance(value.get("preview"), dict) and value["preview"].get("key"):
        out["picture"] = value["preview"]["key"]
    return out


def _values(obs):
    first, last = obs.get("outputs") or {}, obs.get("lastOutputs") or {}
    return {name: last.get(name, first.get(name)) for name in list(first) + [n for n in last if n not in first]}


def _digest(value):
    return value.get("digest") if isinstance(value, dict) else None


def _step(one, two):
    """What a step gave on the two sides: observations or None."""
    out = {}
    for side, obs in (("before", one), ("after", two)):
        if obs is not None:
            out[side] = {"times": obs.get("count", 1)}
            if obs.get("status") == "failed":
                out[side]["error"] = str(obs.get("error") or "").strip().split("\n")[-1][:300]
    left, right = _values(one) if one else {}, _values(two) if two else {}
    names = list(right) + [n for n in left if n not in right]
    out["values"] = []
    differs = set()
    if one is not None and two is not None:
        told = runs.compare_observations(one, two)
        out["state"] = "same" if told.get("empty") else told["state"]
        differs = {d["name"] for d in told["diffs"] if d["state"] == "different"}
    names.sort(key=lambda n: n not in differs)
    for name in names[:SHOWN]:
        item = {"name": "" if name == "<return>" else name}
        for side, values in (("before", left), ("after", right)):
            if name in values:
                value = values[name]
                item[side] = {"text": HIDDEN} if keeps(name, value.get("repr") if isinstance(value, dict) else value) else _summary(value)
        if name in differs:
            item["differs"] = True
        elif name in left and name in right and _digest(left[name]) is not None and _digest(left[name]) == _digest(right[name]):
            item["same"] = True
        out["values"].append(item)
    if len(names) > SHOWN:
        out["more"] = len(names) - SHOWN
    return out


def _by_line(rec, snap, unit):
    """``{line: observation}`` of a function in one run. A line that holds two steps is left out:
    which one was seen cannot be told by it."""
    if rec is None or unit is None:
        return {}
    flow = next((f for f in snap["flows"] if f["key"] == unit.key), None)
    if flow is None:
        return {}
    seen, out, twice = runs._positive(rec), {}, set()
    for node in snap["nodes"]:
        if node["flow"] != flow["id"] or node["kind"] == "group" or not node.get("source") or node["id"] == flow["root"]:
            continue
        line = node["source"][0]["line"]
        if node["id"] in seen:
            if line in out:
                twice.add(line)
            out[line] = seen[node["id"]]
        elif rec.get("status") == "ok" and (rec.get("coverage") or {}).get("mode") == "line-trace":
            out.setdefault(line, None)
    lines = [s.line for s in unit.steps]
    return {line: obs for line, obs in out.items() if line not in twice and lines.count(line) == 1}


def _rounds(unit, step, by_line):
    """How often a loop went round. Its own line is run once more, to find that there is nothing left:
    the first step inside it is run once a round. None where that one cannot tell."""
    first = next((s for s in unit.steps if s.parent is step), None)
    if first is None or first.tag in ("for", "while") or first.branch not in ("", "body", None):
        return None
    obs = by_line.get(first.line)
    return obs.get("count", 1) if obs else None


def steps(change, before, after):
    """``{row: what the step gave}`` for one ``dataflow.Change``."""
    one = _by_line(before[0], before[1], change.a) if before else {}
    two = _by_line(after[0], after[1], change.b) if after else {}
    out = {}
    for n, row in enumerate(change.rows):
        left = one.get(row["old"].line, 0) if row["old"] is not None else 0
        right = two.get(row["new"].line, 0) if row["new"] is not None else 0
        if left == 0 and right == 0:
            continue                           # no run on that side, or it cannot be told
        item = _step(left or None, right or None)
        for side, obs in (("before", left), ("after", right)):
            if obs is None:
                item[side] = {"times": 0}
        sides = [(side, unit, row[key], seen) for side, unit, key, seen in (("before", change.a, "old", one), ("after", change.b, "new", two))
                 if item.get(side, {}).get("times") and row[key] is not None and row[key].tag in ("for", "while")]
        rounds = {side: _rounds(unit, step, seen) for side, unit, step, seen in sides}
        for side in rounds:
            if None in rounds.values():
                del item[side]["times"]
            else:
                item[side]["times"] = rounds[side]
        if item["values"] or "before" in item or "after" in item:
            out[n] = item
    return out


def called(change, before, after):
    """What the function itself gave back, and how often it ran."""
    found = []
    for run, unit in ((before, change.a), (after, change.b)):
        obs = None
        if run and unit is not None:
            flow = next((f for f in run[1]["flows"] if f["key"] == unit.key), None)
            obs = runs._positive(run[0]).get(flow["root"]) if flow else None
        found.append(obs)
    return _step(*found) if any(found) else None


def moved(before, after, edited):
    """The functions that gave something else than before, in the order they ended: what a change
    did reaches functions nobody edited. ``edited``: the keys of the changed ones."""
    if not before or not after:
        return []
    roots = [{f["key"]: f["root"] for f in run[1]["flows"]} for run in (before, after)]
    seen = [runs._positive(run[0]) for run in (before, after)]
    out = []
    for key, root in roots[1].items():
        one, two = seen[0].get(roots[0].get(key)), seen[1].get(root)
        if one is None or two is None or runs.compare_observations(one, two)["state"] != "different":
            continue
        out.append((two.get("doneSeq") or 0, {"key": key, "edited": key in edited, "gave": _step(one, two)}))
    return [item for _, item in sorted(out, key=lambda o: o[0])][:20]


def _plain(value):
    """The value itself when its text is all of it: numbers, words, small lists and tables."""
    if not isinstance(value, dict) or not isinstance(value.get("repr"), str) or "…" in value["repr"] or "..." in value["repr"]:
        return None
    try:
        plain = ast.literal_eval(_Written().visit(ast.parse(value["repr"], mode="eval")))
        if value.get("type") and value["type"] != type(plain).__name__ and value.get("shape") != []:    # one number of NumPy is a number
            return None
        return plain
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None


class _Written(ast.NodeTransformer):
    """Python prints these two and does not read them."""

    def visit_Name(self, node):
        return ast.copy_location(ast.Constant(float(node.id)), node) if node.id in ("nan", "inf") else node


def _named(value):
    """``{name: part}`` of a record: a dataclass, a named tuple, a table too long for its text."""
    fields = value.get("fields") if isinstance(value, dict) else None
    return {f["name"]: f for f in fields if isinstance(f, dict) and isinstance(f.get("name"), str)} if isinstance(fields, list) else {}


def _all(value, name):
    """``{name: value}`` of everything in a value whose text is all of it."""
    plain = _plain(value)
    if plain is not None or isinstance(value, dict) and value.get("repr") == "None":
        return _flat(plain, name)
    out = {}
    for part, held in _named(value).items():
        out.update(_all(held, "%s.%s" % (name, part) if name else part))
    return out


def _flat(value, prefix=""):
    if keeps(prefix, repr(value)):
        return {prefix: HIDDEN}
    if isinstance(value, dict) and value:
        out = {}
        for k, v in value.items():
            out.update(_flat(v, "%s%s" % (prefix + "." if prefix else "", k)))
        return out
    if isinstance(value, (list, tuple)) and 0 < len(value) <= 12 and all(isinstance(v, (int, float)) for v in value):
        return {"%s[%d]" % (prefix, i): v for i, v in enumerate(value)}
    return {prefix: value}


def _gives(run):
    """``{name: value}``: what a run gave back, under no name; of a test, which gives nothing back,
    what it got from the project and put a name to, else what the first function it called gave."""
    if not run:
        return {}
    rec, snap = run
    if not a_test(rec):
        return {} if rec.get("result") is None else {"": rec["result"]}
    seen = runs._positive(rec)
    flow = next((f for f in snap["flows"] if f["key"] == (rec.get("entry") or {}).get("key")), None)
    if flow is None:
        return {}
    steps = [(seen[n["id"]], n) for n in snap["nodes"] if n["flow"] == flow["id"] and n["id"] in seen and n["id"] != flow["root"] and n["kind"] != "group"]
    out = {}
    for obs, node in sorted(steps, key=lambda s: s[0].get("firstSeq") or 0):
        if any(c.get("resolution") == "project" and not TESTS.search((c.get("target") or "").partition("::")[0]) for c in node.get("calls") or ()):
            out.update((name, value) for name, value in _values(obs).items() if name != "<return>" and not name.startswith("@"))
    if out:
        return out
    called = [(seen[f["root"]].get("firstSeq") or 0, f) for f in snap["flows"] if f["root"] in seen and not TESTS.search(f["file"])]
    for _, first in sorted(called, key=lambda c: c[0])[:1]:
        value = _values(seen[first["root"]]).get("<return>")
        return {} if value is None else {first["key"].partition("::")[2] + "()": value}
    return {}


def result(before, after):
    """What the whole run gave back: number by number where it is made of numbers, else as it is."""
    left, right = _gives(before), _gives(after)
    out = []
    for name in list(right) + [n for n in left if n not in right]:
        out += _told(name, [left.get(name), right.get(name)], before and after)
    return out


def _told(top, sides, both):
    """The rows for one value on its two sides."""
    before = after = both
    if all(s is None for s in sides):
        return []
    plain = [_plain(s) for s in sides]
    if all(s is None or p is not None for s, p in zip(sides, plain)):
        flat = [_flat(p, top) if s is not None else {} for s, p in zip(sides, plain)]
        names = list(flat[1]) + [n for n in flat[0] if n not in flat[1]]
        if 0 < len(names) <= 40:
            out = []
            for name in names:
                item = {"name": name}
                for side, values in zip(("before", "after"), flat):
                    if name in values:
                        item[side] = {"text": values[name] if values[name] == HIDDEN else veil(repr(values[name]))[:200]}
                if before and after:
                    left, right = flat[0].get(name), flat[1].get(name)
                    if name not in flat[0] or name not in flat[1] or repr(left) != repr(right):
                        item["differs"] = True
                        if name in flat[0] and name in flat[1] and _nothing(right) and not _nothing(left):
                            item["empty"] = True
                        if left and all(type(v) is int or type(v) is float and math.isfinite(v)
                                                                    for v in (left, right)):
                            # Avoid overflow before division and a signed zero on the page.
                            share = (Fraction(right) - Fraction(left)) / abs(Fraction(left))
                            if 0.0005 <= abs(share) <= 1e305:
                                item["by"] = round(float(share), 4)
                    else:
                        item["same"] = True
                out.append(item)
            return out
    parts = [_named(s) for s in sides]
    if any(parts) and all(p or s is None for p, s in zip(parts, sides)) and not (top and keeps(top, "")):
        out = []
        for name in list(parts[1]) + [n for n in parts[0] if n not in parts[1]]:
            out += _told("%s.%s" % (top, name) if top else name, [p.get(name) for p in parts], both)
        # a difference in none of the parts that are told is told of the whole
        if not both or None in sides or any(row.get("differs") for row in out) or runs.result_state(*sides)["state"] != "different":
            return out
    item = {"name": top}
    for side, value in zip(("before", "after"), sides):
        if value is not None:
            item[side] = {"text": HIDDEN} if top and keeps(top, value.get("repr") if isinstance(value, dict) else value) else _summary(value)
    if both and None not in sides:
        state = runs.result_state(*sides)["state"]
        if state != "not-comparable":
            item["differs" if state == "different" else "same"] = True
        means = [(item[side].get("stats") or {}).get("mean") for side in ("before", "after")]
        if state == "different" and all(_is_number(m) for m in means) and means[0] and item["before"].get("shape") == item["after"].get("shape"):
            share = (means[1] - means[0]) / abs(means[0])
            if 0.0005 <= abs(share) <= 1e305:
                item.update(by=round(share, 4), of="mean")
    elif both:
        item["differs"] = True
    return [item]


def short(value):
    """A value of a row in a line of text."""
    if not value:
        return "nothing"
    stats = value.get("stats")
    return "%s, mean %.6g" % (value["text"], stats["mean"]) if stats and "mean" in stats else value["text"]


def steady(before, after, same=lambda path, state: False):
    """Whether another result of the same call can only come from the change: the code gave the same when it
    was run twice (``beside.py`` tries that), and the files both runs read were the same. ``same``: whether a file
    that the later run read is, for all its other bytes, the one of the version before (Git can lay it out with other line ends)."""
    if not before or not after or "unsteady" not in before[0] or before[0].get("status") != "ok" or after[0].get("status") != "ok":
        return False
    one, two = _inputs(before[0]), _inputs(after[0])
    state = (after[0].get("files") or {}).get("state") or {}
    moving = before[0]["unsteady"] or []
    return not (moving if a_test(after[0]) else (after[0].get("entry") or {}).get("key") in moving) and all(
        one[p] == two[p] or same(p, state[p]) for p in set(one) & set(two))


def otherwise(ran):
    """What the same call gives now and gave before, in a line: ``5.42 → 4.05``; "" where that is the same, not
    known, something else each time, or a difference no deeper than rounding."""
    if not ran or ran.get("alike") or ran.get("entry") in (ran.get("unsteady") or ()):
        return ""
    out = []
    for row in ran.get("result") or ():
        if not row.get("differs") or not row.get("before") or not row.get("after"):
            continue
        sides = [short(row[side]) for side in ("before", "after")]
        try:
            one, two = map(float, sides)
            if math.isclose(one, two, rel_tol=1e-6):
                continue
            brief = ["%.6g" % one, "%.6g" % two]
            sides = brief if brief[0] != brief[1] else sides
        except ValueError:
            pass
        name = "`%s` " % row["name"] if row["name"] else ""
        out.append("%s%s → %s" % ((name,) + tuple(" ".join(s.split()) if len(s) <= 60 else " ".join(s.split())[:59] + "…" for s in sides)))
    return ", ".join(out[:3]) + (" and %d more" % (len(out) - 3) if len(out) > 3 else "")


def _nothing(value):
    return value is None or value in ("", [], {}, ()) or type(value) is float and not math.isfinite(value)


def _numbers_and_all(before, after):
    """What the two runs gave back, name by name, as values; ``{}`` where their text is not all of it."""
    out = []
    for run in (before, after):
        flat = {}
        for name, value in _gives(run).items():
            flat.update(_all(value, name))
        out.append(flat if len(flat) <= 80 else {})
    return out


def _is_number(value):
    return type(value) in (int, float) and -1e300 < value < 1e300


def emptied(before, after):
    """``[(name, what it was, what it is)]`` of what the same call gave before and does not any more: None, not a
    number, nothing in it. That the name is gone altogether is another thing, and shown."""
    if not before or not after:
        return []
    left, right = _numbers_and_all(before, after)
    return [(name, repr(left[name])[:80], repr(right[name])) for name in right if name in left and _nothing(right[name]) and not _nothing(left[name])]


# The program met something that is not in it: a file, the network, a library, the person's Ctrl+C.
_OUTSIDE = re.compile(r"(?:\w+\.)*(?:(?:File|Module|Process|Connection|Permission|Timeout|Interrupted|Blocking|IsADirectory|NotADirectory|OS|IO|URL|HTTP|SSL|Memory|Import|Remote)"
                      r"\w*(?:Error|Exception|Exists|Timeout)?|KeyboardInterrupt|SystemExit|Timeout|exited with status.*)$")


def _inputs(rec):
    state = (rec.get("files") or {}).get("state") or {}
    return {path: s[2] for path, s in state.items() if isinstance(s, (list, tuple)) and len(s) > 2 and s[2]} if isinstance(state, dict) else {}


def stopped(before, after):
    """The same call went through before the change and stops now: with what, how sure that speaks
    against the change, and where; else None."""
    if not before or not after or before[0].get("status", "ok") != "ok" or after[0].get("status", "ok") == "ok" or not after[0].get("error"):
        return None
    rec, snap = after
    error = str(rec["error"]).strip().split("\n")[0]
    one, two = _inputs(before[0]), _inputs(rec)
    outside = _OUTSIDE.match(error.partition(":")[0].strip()) or any(one[p] != two[p] for p in set(one) & set(two))
    out = {"error": error[:200], "level": "look" if outside else "wrong", "file": None, "line": None}
    nodes = {n["id"]: n for n in snap.get("nodes", ()) if n["kind"] != "group" and n.get("source")}
    failed = [o for o in rec.get("observations") or () if o.get("status") == "failed" and o.get("node") in nodes
              and str(o.get("error") or "").strip().split("\n")[0] == error]          # not one that was caught on the way
    if failed:                                  # the one inside the others was reached last
        place = nodes[max(failed, key=lambda o: o.get("firstSeq") or 0)["node"]]["source"][0]
        out.update(file=place["file"], line=place["line"])
    return out


def figures(before, after):
    """``{name: (before, after)}`` of the numbers the runs gave back, for a report to be held against."""
    if any(run and a_test(run[0]) for run in (before, after)):
        return {}                                # the numbers of a test are not those a report speaks of
    left, right = _numbers_and_all(before, after)
    return {name: tuple(side.get(name) if _is_number(side.get(name)) else None for side in (left, right))
            for name in list(right) + [n for n in left if n not in right] if _is_number(left.get(name)) or _is_number(right.get(name))}


def _written(run):
    return {a.get("name") or a["path"]: a for a in (run[0].get("artifacts") or []) if a.get("path")} if run else {}


def written(before, after):
    """The files the runs wrote: the same thing written twice can lie in two folders, so they are
    set side by side by name."""
    left, right = _written(before), _written(after)
    out = []
    for name in list(right) + [n for n in left if n not in right]:
        a, b = left.get(name), right.get(name)
        item = {"name": name, "path": (b or a)["path"], "bytes": (b or a).get("bytes")}
        if before and after:
            if a is None or b is None:
                item["change"] = "added" if a is None else "removed"
            elif a.get("digest") and b.get("digest"):
                item["change"] = "changed" if a["digest"] != b["digest"] else None
        out.append(item)
    return out[:40]


def about(run, names=()):
    """Which run it is, for a page. ``names``: what the entry calls its arguments, in order."""
    if not run:
        return None
    rec = run[0]
    call = rec.get("call") or {}
    out = {"runId": rec["runId"], "label": rec.get("label") or "", "at": rec.get("startedAt"), "status": rec.get("status", "ok"),
           "entry": (rec.get("entry") or {}).get("key"), "ms": rec.get("durationMs"), "again": not rec.get("madeFor") and runs._replayable(rec)}
    if out["again"]:
        out["stamp"] = sha_bytes(ordered_json(rec).encode("utf-8", "surrogatepass"))
    if a_test(rec):
        out["test"] = True
    if isinstance(call, dict):
        def told(name, value):
            return HIDDEN if keeps(name, repr(value)) else veil(value if isinstance(value, str) else canonical_json(value))
        argv = [str(a) for a in call.get("argv") or ()]
        said = [HIDDEN if i and argv[i - 1].startswith("-") and "=" not in argv[i - 1] and secret(argv[i - 1]) else re.sub(
            r"^(--?[\w-]+=)(.+)$", lambda m: m[1] + (HIDDEN if secret(m[1]) else m[2]), veil(a)) for i, a in enumerate(argv)]
        if not argv:
            said = [told(names[i] if i < len(names) else "", a) for i, a in enumerate(call.get("args") or ())]
        said += ["%s=%s" % (k, told(k, v)) for k, v in (call.get("kwargs") or {}).items()]
        out["call"] = ", ".join(said)[:300]
    if rec.get("status") not in (None, "ok") and rec.get("error"):
        out["error"] = veil(str(rec["error"].get("message") if isinstance(rec["error"], dict) else rec["error"]))[:300]
    return out


def pictures(before, after, used):
    """``{key: base64 PNG}`` of the pictures that are shown, within a limit."""
    out, spent = {}, 0
    for run in (after, before):
        for key, data in ((run[0].get("previews") or {}) if run else {}).items():
            if key in used and key not in out and isinstance(data, str) and spent + len(data) <= MOST_PICTURES:
                out[key] = data
                spent += len(data)
    return out
