"""The same inputs, given to both versions: for which of them does a changed function answer otherwise?

A project's tests are inputs somebody thought of. They can all pass over a change they do not look
at. Here the functions that changed are watched while the tests run, on the code as it is and on
the version before (``given.py``), and the calls that were given the same are set side by side.

``run`` EXECUTES the project's tests up to three times more; ``tested.run`` calls it, after a
person asked for that. What it finds is kept with the result of the tests and read by the quick check.

"Another answer" is no fault: most changes are meant to change something. And it is only said
where both answers were seen to the end. What could not be seen is told as not compared.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import re
import shutil
import tarfile
import tempfile
from collections import Counter

from . import versions
from .given import _level, blind
from .model import FlowReviewError, canonical_json
from .project import every
from .veil import HIDDEN, keeps, secret, veil

MOST = 60                     # functions that are watched
SHOWN = 3                     # calls told of one function
PARTS = 6                     # differences told of one call
NONE = {"k": "none"}          # there is no such part on this side
LARGEST = 1024 * 1024 * 1024  # bytes of files that are not in Git, copied for the version before
CLOCK = re.compile(r"\b(?:perf_counter|monotonic|process_time|default_timer|time\.time)\b")
DURATION = re.compile(r"(?i)elapsed|duration|runtime|took|timing|latency|(?:^|_)(?:secs?|seconds|ms|millis|s|time)$")
#: what the version before can lack because Git does not have it
LACKS = frozenset({"FileNotFoundError", "ModuleNotFoundError", "ImportError", "NotADirectoryError", "CalledProcessError"})


def read(tested, commit, was=None):
    """What is kept of this, for a check that compares with ``commit``: None when the tests were not run on this
    code, ``{"other": True}`` when they were and another version was set beside it then."""
    kept = tested.get("answers") if tested is not None and tested["state"] == "current" else None
    if not isinstance(kept, dict) or not isinstance(kept.get("functions"), list):
        return None
    return kept if kept.get("base") == base_of(commit, was) else {"other": True}


def state(row):
    """What came of one function, in a word: ``differs`` or ``same``; else why nothing can be said of it."""
    if row.get("kind") == "generator":
        return "generator"
    if row.get("differs") or row.get("same"):
        return "differs" if row.get("differs") else "same"
    return next((word for word in ("unknown", "unsteady", "alone") if row.get(word)), "missed" if row.get("many") else "none")


def left(row):
    """How many calls of a function nothing is said of."""
    return max(0, row.get("many", 0) - row.get("same", 0) - row.get("differs", 0))


def names(text, key):
    """Whether a sentence names this function: ``A.grade`` is not the ``grade`` of ``B``, nor that of the module."""
    rel, _, qual = key.partition("::")
    above, _, last = qual.rpartition(".")
    stem = os.path.splitext(os.path.basename(rel))[0]
    mine = ("", "self", "cls", above.rpartition(".")[2]) if above else ("", os.path.basename(os.path.dirname(rel)) if stem == "__init__" else stem)
    return any(m[1].rstrip(".").rpartition(".")[2] in mine for m in re.finditer(r"(?<![\w.])((?:\w+\.)*)%s(?!\w)" % re.escape(last), text))


def unclear(text, row, rows):
    """Whether what a sentence calls by this name can be another function, which answers as before."""
    last = lambda r: re.split(r"\W+", r["key"])[-1]
    return any(r is not row and last(r) == last(row) and state(r) != "differs" and names(text, r["key"]) for r in rows)


WHY = {"generator": "it gives its results one by one", "unknown": "what it is given or gives back cannot be seen to its end",
       "unsteady": "it gives something else each time it is run", "alone": "the version before was never given the same",
       "missed": "it is called where calls are not noted: outside of any test, or after the last one that is"}


def brief(row):
    """The first example of a function in a line: ```x` = 4: `label` "good" → "poor"``. Inputs too long for
    a line are named by the test that gives them."""
    example = row["examples"][0]
    d, short = example["differences"][0], lambda text, limit: text if len(text) <= limit else text[:limit - 1] + "…"
    given = ", ".join("`%s` = %s" % (name, text) for name, text in example["given"])
    return "%s%s%s → %s" % ((given if len(given) <= 70 else "`%s`" % example["test"].partition("::")[2].replace("::", ".")) + ": " if given else "",
                            "`%s` " % d["at"] if d["at"] else "", short(d["before"], 60), short(d["now"], 60))


def base_of(commit, was=None):
    """What a result was compared with, as one word: a commit, and how the folder differed from it then."""
    return hashlib.sha256((commit + "\n" + (canonical_json(was) if was else "")).encode("utf-8", "surrogatepass")).hexdigest()[:20]


# -- which functions ---------------------------------------------------------------------

def _begins(node):
    return min([node.lineno] + [d.lineno for d in node.decorator_list])


def _values(body):
    """``{name: its value as code}`` of what a module or a class sets once, plainly."""
    out = {}
    for stmt in body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            out[stmt.targets[0].id] = ast.dump(stmt.value)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            out[stmt.target.id] = ast.dump(stmt.value)
    return out


def twins(check):
    """``[{"key", "why"?, "before": {…}, "after": {…}}]``: the functions to watch and where each
    begins on both sides: those that changed, and those that read a value that changed elsewhere."""
    out, known = [], set()

    def add(key, before, after, why=None):
        if key not in known and len(out) < MOST:
            known.add(key)
            out.append(dict({"key": key, "before": dict(before, key=key), "after": dict(after, key=key)}, **({"why": why} if why else {})))
    for a, b, item in check.changed:
        if a and b and a.kind == b.kind == "function" and item["behaviour"] and not a.is_test and not b.is_test:
            add(b.key, {"file": a.rel, "line": a.line, "name": a.name}, {"file": b.rel, "line": b.line, "name": b.name})
    for a, b, item in check.changed:
        if not (a and b and a.kind == b.kind and a.kind != "function" and item["behaviour"]) or b.is_test:
            continue
        old, new = _values(a.body), _values(b.body)
        for name in (n for n in new if n in old and old[n] != new[n]):
            for key, rel, qual, node in _reads(check, b, name):
                was = check.before.module(a.rel if rel == b.rel else rel) if (a.rel if rel == b.rel else rel) in check.before.files() else None
                info = was.functions.get(qual) if was is not None and not was.error else None
                if info is not None:
                    add(key, {"file": was.relpath, "line": _begins(info.node), "name": qual}, {"file": rel, "line": _begins(node), "name": qual}, name)
    return out


def _classes(check):
    """``{old name: new name}`` of classes the change calls something else: told by the methods that went along,
    or, where it has none, by the same lines."""
    gone, fresh = ({u.simple: u for u in side if u is not None and u.kind == "class"}
                   for side in ((a for a, b in check.pairs if b is None), (b for a, b in check.pairs if a is None)))
    out = {}
    for a, b in check.pairs if gone and fresh else ():
        if a is not None and b is not None and a.kind == b.kind == "function":
            old, new = (u.name.rpartition(".")[0].rpartition(".")[2] for u in (a, b))
            if old in gone and new in fresh:
                out.setdefault(old, new)
    for old, unit in gone.items():
        same = [new for new, other in fresh.items() if unit.steps and [s.code for s in unit.steps] == [s.code for s in other.steps]]
        if old not in out and len(same) == 1:
            out[old] = same[0]
    return out


def _reads(check, unit, name):
    """The functions that read a value a module or a class sets: ``(key, file, name, node)``."""
    if unit.kind == "module":
        found = {r["key"] for r in check._readers(unit, name)}
        for mod in check.scan.modules:
            for qual, info in mod.functions.items() if mod.tree is not None else ():
                if info.key in found and mod.relpath.endswith(".py"):
                    yield info.key, mod.relpath, qual, info.node
        return
    from .changecheck import is_test
    for mod in check.scan.modules:
        if mod.tree is None or name not in mod.source or is_test(mod.relpath):
            continue
        for qual, info in mod.functions.items():
            own = mod.relpath == unit.rel and qual.startswith(unit.name + ".")
            if any(isinstance(n, ast.Attribute) and n.attr == name and isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name)
                   and (own and n.value.id in ("self", "cls") or n.value.id == unit.name.rpartition(".")[2]) for n in every(info.node)):
                yield info.key, mod.relpath, qual, info.node


# -- two values --------------------------------------------------------------------------

def _close(a, b):
    """Whether two numbers are the same but for the last digits, which the order of a sum decides."""
    if a == b or a != a and b != b:
        return True
    if type(a) is type(b) is int:                # of whole numbers every digit is meant
        return False
    try:
        room = max(abs(a), abs(b)) if type(a) is type(b) else min(1e6, max(abs(a), abs(b)))
        return math.isfinite(a) and math.isfinite(b) and abs(a - b) <= 1e-9 * room
    except OverflowError:
        return False


def _number(v):
    return type(v) in (int, float)


def _under_new_names(value, names):
    """A class the change calls something else is the same class: what was noted before, with the name it has now."""
    if isinstance(value, list):
        for item in value:
            _under_new_names(item, names)
    elif isinstance(value, dict):
        for key in ("type", "v") if value.get("k") == "name" else ("type",):
            if isinstance(value.get(key), str):
                head, dot, last = value[key].rpartition(".")
                value[key] = head + dot + names.get(last, last)
        for item in value.values():
            _under_new_names(item, names)


def _type(v):
    """What a described value is, without the module it lies in: a class that moved is the same class."""
    if not isinstance(v, dict):
        return type(v).__name__
    return (v.get("type") or {"text": "str", "name": "name"}.get(v["k"], v["k"])).rpartition(".")[2]


def differences(a, b, strict=True, path=""):
    """``[(where, "differs" or "unknown", before, now)]`` between two described values. Not ``strict``:
    an object may have gained or lost an attribute, which is how one input looks in two versions; and that
    the words of a table come in another order is told (``order``), because what is given it can go by that."""
    if not isinstance(a, dict) and not isinstance(b, dict):
        if type(a) is type(b) and a == b or _number(a) and _number(b) and _close(a, b):
            signed = not strict and a == 0 and type(a) is type(b) is float and math.copysign(1, a) != math.copysign(1, b)
            return [(path, "unknown", a, b)] if signed else []       # -0.0 is 0, and a function can tell the two apart
        return [(path, "differs", a, b)]
    ka, kb = (v["k"] if isinstance(v, dict) else None for v in (a, b))
    if "?" in (ka, kb):
        if "which" in (a if ka == "?" else b):       # an error, and which one is not known
            return [(path, "unknown", a, b)]
        if ka == kb and _type(a) == _type(b):        # not told part by part: perhaps seen to its end
            beyond = _beyond(a, b)
            return [(path, beyond, a, b)] if beyond else [] if strict or a.get("q") == b.get("q") else [(path, "order", a, b)]
        return [(path, "unknown" if _type(a) == _type(b) else "differs", a, b)]
    if ka != kb or _type(a) != _type(b):
        return [(path, "differs", a, b)]
    if ka in ("text", "bytes", "value", "name", "error"):
        if ka == "name":
            return [] if a["v"] == b["v"] or a["v"].rpartition(".")[2] == b["v"].rpartition(".")[2] else [(path, "differs", a, b)]
        if any(a.get(k) != b.get(k) for k in ("v", "h", "n")):
            return [(path, "differs", a, b)]
        one, two = (dict(side.get("parts") or ()) for side in (a, b))
        return [d for name in dict.fromkeys([*one, *two]) for d in differences(one.get(name, NONE), two.get(name, NONE), strict, "%s%s%s" % (path, "." if path else "", name))]
    if ka in ("none", "again"):
        return [] if a.get("up") == b.get("up") else [(path, "unknown", a, b)]
    if ka in ("array", "table"):
        return _arrays(a, b, path) if ka == "array" else _tables(a, b, path, strict)
    out, cut, one, two = [], False, (), ()
    if ka == "set":
        if a.get("n", len(a["v"])) != b.get("n", len(b["v"])):
            return [(path, "differs", a, b)]
        one, two = (Counter(_word(v) for v in side["v"]) for side in (a, b))
        if "n" in a:                             # which of very many are told can hang on one that is new
            beyond = "unknown" if any(map(blind, one + two)) else _beyond(a, b) or (None if one == two else "differs")
            return [(path + "[…]", beyond, a, b)] if beyond else []
        if one != two:
            return [(path, "unknown" if any(map(blind, (one - two) + (two - one))) else "differs", a, b)]
        return [(path, "unknown", a, b)] if any(map(blind, one)) else []
    if ka in ("list", "tuple"):
        if a.get("n", len(a["v"])) != b.get("n", len(b["v"])):
            return [(path, "differs", a, b)]
        for i, (x, y) in enumerate(zip(a["v"], b["v"])):
            out += differences(x, y, strict, "%s[%d]" % (path, i))
    else:                                        # a table with words, or an object
        one, two = ({_word(k): (k, v) for k, v in side["v"]} for side in (a, b))
        cut = ka == "dict" and ("o" in a or "o" in b)        # more than are told: which ones are can hang on one that is new
        if ka == "dict" and not strict and (list(one) != list(two) if a.get("o") is None else a["o"] != b.get("o")):
            out.append((path, "order", a, b))
        for at in list(dict.fromkeys(list(one) + list(two))):
            name = (one.get(at) or two[at])[0]
            where = "%s%s%s" % (path, "." if path else "", name) if isinstance(name, str) else "%s[%s]" % (path, told(name))
            if at in one and at in two:
                out += differences(one[at][1], two[at][1], strict, where)
            elif ka == "dict" and not cut or ka != "dict" and strict and not str(name).startswith("_"):
                side = (one.get(at) or two.get(at))[1]
                out.append((where, "unknown" if blind(at) else "differs") + ((side, NONE) if at in one else (NONE, side)))
        if "alike" in a or "alike" in b:         # keys that cannot be told apart: what belongs to which is not known
            out = [(d[0], "unknown") + d[2:] if d[1] == "differs" else d for d in out]
    if "n" in a or "n" in b:
        beyond = "differs" if a.get("n", len(a["v"])) != b.get("n", len(b["v"])) else _beyond(a, b) or ("differs" if cut and set(one) != set(two) else None)
        if beyond == "differs" and any(map(blind, [*one, *two])):
            beyond = "unknown"
        if beyond:
            out.append((path + "[…]", beyond, a, b))
        elif not strict and a.get("q") != b.get("q"):
            out.append((path, "order", a, b))
    return out


def _word(v):
    """A described value as one word: 1 and 1.0 are the same key of a table and the same member of a set."""
    return json.dumps(_level(v), sort_keys=True)


def _beyond(a, b):
    """What two digests say of what they stand for: None, it is the same; ``differs``; or ``unknown``."""
    if a.get("h") is None or b.get("h") is None:
        return "unknown"
    if a["h"] != b["h"]:
        return "unknown" if a.get("soft") or b.get("soft") else "differs"
    if a.get("f") == b.get("f"):
        return None
    (one, much, broken), (two, more, parted) = a["w"], b["w"]
    if not broken and not parted:                # whole numbers all of them: every digit is meant
        return "differs"
    return "differs" if abs(one - two) > 1e-8 * max(much, more) else "unknown"       # the last digits alone never move the sum this far


def _near(a, b):
    return _close(a, b) or abs(a - b) < 1e-9     # a mean of what is above and below nought is the rest of a sum


def _arrays(a, b, path):
    if (a["dtype"], a["shape"]) != (b["dtype"], b["shape"]):
        return [(path, "differs", a, b)]
    if "v" in a and "v" in b:
        found = [d for i, (x, y) in enumerate(zip(a["v"], b["v"])) for d in differences(x, y, True, "%s[%d]" % (path, i))]
        beyond = _beyond(a, b) if "h" in a or "h" in b else None
        return found + [(path + "[…]", beyond, a, b)] if beyond else found
    if a.get("h") and a.get("h") == b.get("h"):
        return []
    # the sums agree and the bytes do not: the last digits, or the same numbers in another order. Which, is not known
    sums = [side.get("sums") or side.get("about") for side in (a, b)]
    alike = a["dtype"].lstrip("<>=|")[:1] in "fc" and all(sums) and all(map(_near, *sums))
    return [(path, "unknown" if alike or None in (a.get("h"), b.get("h")) else "differs", a, b)]


def _tables(a, b, path, strict=True):
    if a["rows"] != b["rows"]:
        return [(path, "differs", a, b)]

    def columns(side):
        found, many = {}, Counter()
        for c in side["v"]:                      # two columns can have one name
            name = json.dumps(c[0], sort_keys=True)
            many[name] += 1
            found[name, many[name]] = c
        return found

    def held(x, y):
        beyond = _beyond(x, y)
        last = beyond == "differs" and x["dtype"][:5].lower() == "float" and x["about"] and y["about"] and all(map(_number, x["about"] + y["about"])) \
            and all(map(_near, x["about"], y["about"]))
        return "unknown" if last else beyond     # the last digits
    out, one, two = [], columns(a), columns(b)
    for at in dict.fromkeys(list(one) + list(two)):
        where = "%s[%s]" % (path, told((one.get(at) or two.get(at))[0]))
        x, y = (dict(c[2], k="column", dtype=c[1], about=c[3], rows=a["rows"]) if c else NONE for c in (one.get(at), two.get(at)))
        if x is NONE or y is NONE or x["dtype"] != y["dtype"] or x.get("c") != y.get("c"):
            out.append((where, "differs", x, y))
            continue
        beyond = held(x, y)
        if beyond:
            out.append((where, beyond, x, y))
    if "n" in a or "n" in b:
        out.append((path + "[…]", "unknown" if a.get("n") == b.get("n") else "differs", a, b))
    elif not out:
        x, y = a["index"], b["index"]
        index = "differs" if any(x[k] != y[k] for k in ("dtype", "names")) or x.get("c") != y.get("c") else held(x, y)
        if index:
            out.append((path + ".index", index, dict(x, k="column", rows=a["rows"]), dict(y, k="column", rows=b["rows"])))
        elif list(one) != list(two):             # the same columns, and which is the first is another one
            names = [{"k": "list", "v": [c[0] for c in side["v"]]} for side in (a, b)]
            out.append((path + ".columns", "differs" if strict else "order", *names))
    return out


# -- two calls ---------------------------------------------------------------------------

def _given(old, new):
    """Whether two calls were given the same: ``same``; the same in another ``order``; ``unknown``; or ``other``."""
    levels = {d[1] for d in _apart_in(old, new)}
    return "other" if "differs" in levels else "unknown" if "unknown" in levels or ("one" in old or "one" in new) and not _stand_alike(old, new) else "order" if levels else "same"


def _stand_alike(old, new):
    """Whether the same places of two inputs hold one and the same thing, as far as both versions have these places."""
    def places(call, names):
        groups, every = {}, set()

        def walk(v, path):
            if not isinstance(v, dict):
                return
            every.add(path)
            if "@" in v:
                groups.setdefault(v["@"], set()).add(path)
            if v["k"] in ("list", "tuple", "set", "array"):
                for i, item in enumerate(v.get("v") or ()):
                    walk(item, path + (i,))
            elif v["k"] in ("dict", "object"):
                for name, item in v["v"]:
                    walk(name, path + (_word(name), "key"))
                    walk(item, path + (_word(name),))
            for name, item in v.get("parts") or ():
                walk(item, path + (name,))
        for name, v in call["in"]:
            walk(v, (names.get(name, name),))
        return groups.values(), every
    (one, here), (two, there) = places(old, {was: n for n, was in _names(old, new) or ()}), places(new, {})
    both = here & there
    shared = lambda groups: {frozenset(g & both) for g in groups if len(g & both) > 1}
    return shared(one) == shared(two)


def _apart_in(old, new):
    """The differences between what two calls were given.

    What was left at its default on both sides is the same input even when the default changed: that
    is the change, not another call. A parameter only one version has must have been left at it."""
    pairs = _names(old, new)
    if pairs is None:
        return [("", "differs", NONE, NONE)]
    a, b = dict(old["in"]), dict(new["in"])
    return [(("" if not d[0] or d[0][0] == "[" else ".").join((n, d[0])),) + tuple(d[1:]) for n, was in pairs
            if not (was in old["default"] and n in new["default"]) for d in differences(a[was], b[n], strict=False)]


def _names(old, new):
    """``[(the name of a parameter now, its name before)]``; None where the two cannot be called alike."""
    a, b = dict(old["in"]), dict(new["in"])
    free = lambda call, name: name in call["default"]
    pairs = [(n, n) for n in a if n in b]
    only = [[i, n] for i, (n, _) in enumerate(old["in"]) if n not in b and not free(old, n)], \
        [[i, n] for i, (n, _) in enumerate(new["in"]) if n not in a and not free(new, n)]
    if [i for i, _ in only[0]] != [i for i, _ in only[1]]:       # the same place under another name is a parameter renamed
        return None
    return pairs + [(y, x) for (_, x), (_, y) in zip(*only)]


def _made_up(d):
    """Whether this difference in an input can be one that each run makes: a name or an id, or how long something took.
    Any other number can decide what the answer is, and two runs can agree by chance."""
    a, b = (v.get("v") if isinstance(v, dict) and v.get("k") == "value" else v for v in d[2:4])
    return d[1] == "differs" and (isinstance(a, str) and isinstance(b, str) and min(len(a), len(b)) > 5 or _number(a) and _number(b) and DURATION.search(_last(d[0])) is not None)


def _last(path):
    return re.split(r"[.\[]", path.rstrip("]"))[-1]


def _anew(old, new, a2, b2):
    """The same two calls once what each run makes up in their input (an id, a duration) has a name in place of its
    value, wherever it stands; None where that is not the only difference, or is not seen to move on both sides.

    ``a2`` and ``b2``: the two calls once more, each on its own version."""
    apart = {d[0]: d for d in _apart_in(old, new) if d[1] == "differs"}
    if a2 is None or b2 is None or not all(map(_made_up, apart.values())):
        return None
    value = lambda v: v.get("v") if isinstance(v, dict) else v
    values = {path: [value(d[2]), value(d[3])] for path, d in apart.items()}           # before, now; and each of them once more
    for one, again in ((old, a2), (new, b2)):
        moved = {d[0]: d for d in _apart_in(one, again) if d[1] == "differs"}
        if not all(map(_made_up, moved.values())) or not apart.keys() <= moved.keys():
            return None
        for path in apart:
            values[path].append(value(moved[path][3]))
    for path, found in values.items():
        if isinstance(found[0], str):            # only what moves is made up: `invoice-` before a number is not
            begins, ends = _around(found[0], found[2]), _around(found[1], found[3])
            if begins is None or ends is None or not all(a.startswith(b) or b.startswith(a) for a, b in zip(begins, ends)):
                return None
            head, tail = (min(map(len, pair)) for pair in zip(begins, ends))
            values[path] = [v[head:len(v) - tail] for v in found]
            if min(map(len, values[path])) < 4:  # so short that it stands by chance in other texts too
                return None
    return tuple(_named(call, {path: found[i] for path, found in values.items()}) for i, call in enumerate((old, new, a2, b2)))


def _around(a, b):
    """What two texts begin with and, from the end backwards, what they end with; None where one has nothing besides."""
    begin = os.path.commonprefix([a, b])
    end = os.path.commonprefix([a[len(begin):][::-1], b[len(begin):][::-1]])
    return None if min(len(a), len(b)) <= len(begin) + len(end) else (begin, end)


def _named(call, values):
    """A call with each of these values, ``{path: value}``, replaced by the name of its path."""
    texts, numbers = {}, {}
    for path, v in values.items():
        (texts if isinstance(v, str) else numbers).setdefault(v, "<made up: %s>" % path)
    longest = sorted(texts, key=len, reverse=True)

    def put(v):
        if isinstance(v, str):
            for text in longest:
                v = v.replace(text, texts[text])
            return v
        if isinstance(v, list):
            return [put(x) for x in v]
        if isinstance(v, dict):
            return {k: put(x) if k != "k" else x for k, x in v.items()}
        return numbers.get(v, v) if type(v) is float or type(v) is int and abs(v) > 9 else v
    return dict(call, **{k: put(call[k]) for k in ("in", "gives", "raises", "leaves") if k in call})


def _answer(old, new, clock=False):
    """The differences between what two calls gave back, raised, and left behind in what they were given."""
    if ("raises" in old) != ("raises" in new):
        level = "unknown" if "raises" in old and _type(old["raises"]) in LACKS else "differs"
        return [("", level, old.get("raises", old.get("gives")), new.get("raises", new.get("gives")))]
    what = "raises" if "raises" in new else "gives"
    out = differences(old.get(what), new.get(what))
    a, b = dict(old["in"]), dict(new["in"])
    left, now = dict(old.get("leaves") or ()), dict(new.get("leaves") or ())
    for name, was in _names(old, new) or ():
        if was in left or name in now:           # an attribute only one version has is no other answer where it was there from the start
            there = {d[0] for d in differences(a[was], b[name]) if NONE in d[2:4]}
            out += [("%s%s%s" % (name, "" if not d[0] or d[0][0] in "[." else ".", d[0]), d[1], d[2], d[3], True)
                    for d in differences(left.get(was, a[was]), now.get(name, b[name])) if d[0] not in there]
    if clock:                                    # how long something took, perhaps: where it is another time each time, that is no answer
        out = [(d[0], "time") + tuple(d[2:]) if d[1] == "differs" and _number(d[2]) and _number(d[3]) and DURATION.search(_last(d[0])) else d for d in out]
    return out


def _touches(path, others):
    return any(path == o or path.startswith((o + ".", o + "[")) or o.startswith((path + ".", path + "[")) or not o or not path for o in others)


def _by_test(calls):
    out = {}
    for call in calls or ():
        out.setdefault((call["file"], call["test"]), []).append(call)
    return out


def _twin(call, calls):
    """The same call in another run of the same code."""
    return next((c for c in calls.get((call["file"], call["test"]), ()) if c["nth"] == call["nth"]), None)


def _again(call, other):
    """Where the same call gave something else the second time on the same code, or where that was not seen;
    None when it cannot be found again."""
    if other is None or _given(call, other) == "other":
        return None
    return {d[0] for d in _answer(call, other)}


def _solid(d):
    """A difference between two values that were both seen, and no more than that: not by a digest, and not only more of it."""
    return d[2] != NONE and not d[0].endswith("[…]") and not any(blind(json.dumps(v, sort_keys=True)) for v in d[2:4])


def compare(old, new, old2=None, new2=None, clock=False):
    """One function: ``{"calls", "same", "differs", "unknown", "unsteady", "alone", "told": [(call before, call now, differences, plain)],
    "again": files}``. ``old2`` and ``new2``: the same once more, which shows what gives the same twice and what each
    run makes up; ``again`` names the files for which that is worth a run.

    ``plain``: nothing had to be worked out to say that it answers otherwise. Given the very same, it gave one answer each
    time before and one each time now, in two runs of both, and both were seen. Only this can speak against a report."""
    a, a2, b2 = _by_test(old), _by_test(old2), _by_test(new2)
    out = dict(calls=0, same=0, differs=0, unknown=0, unsteady=0, alone=0, told=[], again=set())
    for test, calls in _by_test(new).items():
        then = a.get(test, [])
        text = [_word(c["in"]) for c in calls]
        for i, call in enumerate(calls):
            out["calls"] += 1
            fits = [(o, _given(o, call)) for o in then]
            sure = [o for o, how in fits if how == "same"]
            order = [o for o, how in fits if how == "order"]
            may = sure or order or [o for o, how in fits if how == "unknown"]
            twins, raw, loose = None, None, False
            # called with the same several times, and answered each time otherwise: which was which is told by the order, where the count is the same
            word = lambda c: json.dumps([c.get("gives"), c.get("raises"), c.get("leaves")], sort_keys=True)
            if not may:
                near = [o for o in then if all(_made_up(d) for d in _apart_in(o, call) if d[1] == "differs")]
                if near and new2 is None:
                    out["again"].add(test[0])
                elif near:                       # the one at the same place among its like, where there are several
                    like = [c for c in calls if all(_made_up(d) for d in _apart_in(c, call) if d[1] == "differs")]
                    one = near[min(next(n for n, c in enumerate(like) if c is call), len(near) - 1)]
                    before, now = Counter(map(word, near)), Counter(map(word, like))
                    loose = before == now or len(near) != len(like) and not len(before) == len(now) == 1
                    found = _anew(one, call, _twin(one, a2), _twin(call, b2))
                    if found:
                        raw = {d[0] for d in _answer(one, call, clock)}
                        one, call, *twins = found
                        may, how = [one], _given(one, call)
                        sure, order = [one] if how == "same" else [], [one] if how == "order" else []
            if not may:
                out["alone"] += 1
                continue
            before, now = [word(o) for o in may], [word(call)] if twins else [word(c) for c, t in zip(calls, text) if t == text[i]]
            once = len(set(before)) == len(set(now)) == 1
            nth = 0 if once or twins else text[:i].count(text[i])
            if not once and (len(before) != len(now) or before[nth] != now[nth] and (Counter(before) == Counter(now) or any("thread" in c for c in may + [call]))):
                out["unknown"] += 1              # the same answers, which came in another order; or one call more, after which it answers otherwise
                continue
            one = may[nth]
            found = _answer(one, call, clock)
            differs = [d for d in found if d[1] in ("differs", "time")]
            if raw is not None and not all(_touches(d[0], raw) for d in differs):
                out["unknown"] += 1              # only the names that were put in make it another answer
            elif differs and (loose or not sure):
                out["unknown"] += 1
            elif not differs:                    # what was not seen, of the input or of the answer, is not said to be the same
                well = (sure or order) and not found and not (twins and _answer(*twins, clock))
                out["same" if well else "unknown"] += 1
            else:
                moving = set()
                if new2 is not None:
                    moving = [_again(one, twins[0]), _again(call, twins[1])] if twins else [_again(call, _twin(call, b2)), _again(one, _twin(one, a2))]
                    moving = None if None in moving else moving[0] | moving[1]
                left = [d for d in differs if moving is not None and not _touches(d[0], moving)]
                told = [d for d in left if d[1] == "differs"]
                if told:
                    out["differs"] += 1
                    out["again"].add(test[0])
                    out["told"].append((one, call, told, new2 is not None and once and not twins and not any("thread" in c for c in (one, call)) and any(map(_solid, told))))
                elif left:                       # a time it took, perhaps, and it was not seen to be another one each time
                    out["unknown"] += 1
                    out["again"].add(test[0])
                elif moving is not None and all(d[1] == "time" for d in found):
                    out["same"] += 1
                else:
                    out["unknown" if any(d[1] == "unknown" for d in found) else "unsteady"] += 1
    return out


# -- in words ----------------------------------------------------------------------------

def told(v, limit=120, name=""):
    """A described value as a person reads it."""
    def cut(text, limit=limit):
        return text if len(text) <= limit else text[:limit - 1] + "…"

    def say(v, room, name=""):
        if not isinstance(v, dict):
            # two numbers that agree in their first nine digits are never told apart: what follows is noise
            text = json.dumps(v, ensure_ascii=False) if isinstance(v, str) else repr(float("%.10g" % v) if type(v) is float else v)
            return repr(HIDDEN) if keeps(name, text) else text
        kind = v["k"]
        if secret(name) and kind not in ("none", "?"):
            return repr(HIDDEN)
        if kind == "none":
            return "–"
        if kind == "text":
            return json.dumps(v["v"], ensure_ascii=False)[:-1] + "…\""
        if kind == "?":
            return "<%s>" % _type(v)
        if kind == "again":
            return "…"
        if kind == "bytes":
            return "<%d bytes%s>" % (v["n"], " in a bytearray" if "type" in v else "")
        if kind in ("value", "name"):
            return v["v"]
        if kind == "error":
            return "%s: %s" % (_type(v), v["v"]) if v["v"] else _type(v)
        if kind == "array":
            shape = "x".join(map(str, v["shape"]))
            if "v" in v:
                return "%s array %s [%s]" % (v["dtype"], shape, ", ".join(say(x, room) for x in v["v"]))
            return "%s array %s%s" % (v["dtype"], shape, " (%s to %s, mean %s)" % tuple("%.6g" % n for n in v["about"]) if v.get("about") else "")
        if kind == "column":
            about = v.get("about")
            return ("[%s]" % ", ".join(say(x, room) for x in about) if about and len(about) == v["rows"] and v["rows"] < 3 or about and not all(map(_number, about)) else
                    "%s, %s to %s, mean %s" % ((v["dtype"],) + tuple("%.6g" % n for n in about)) if about and len(about) == 3 else "%s, other values" % v["dtype"])
        if kind == "table":
            return "table %dx%d [%s]" % (v["rows"], v.get("n", len(v["v"])), ", ".join(str(told(c[0])).strip('"') for c in v["v"][:8]))
        parts, used = [], 0
        for item in v["v"]:
            if kind in ("dict", "object"):
                key = item[0] if isinstance(item[0], str) else told(item[0], 40)
                text = ("%s=%s" if kind == "object" else "%s: %s") % (key, say(item[1], room, key))
            else:
                text = say(item, room)
            parts.append(text)
            used += len(text) + 2
            if used > room:
                break
        more = "…" if len(parts) < v.get("n", len(v["v"])) else ""
        body = ", ".join(parts + ([more] if more else []))
        return {"list": "[%s]", "tuple": "(%s)", "set": "{%s}", "dict": "{%s}"}.get(kind, _type(v).replace("%", "%%") + "(%s)") % body
    return veil(cut(say(v, limit, name)))


def _example(one, call, differs):
    given = []
    for name, value in call["in"]:
        if name in call["default"]:
            continue
        if name in ("self", "cls"):
            given.append([name, "<%s>" % _type(value)])
        else:
            given.append([name, told(value, name=name)])
    said = []
    for d in differs[:PARTS]:
        last = re.split(r"[.\[]", d[0].rstrip("]"))[-1]
        before, now = (told(x, name=last) for x in d[2:4])
        if before == now:                        # the difference lies beyond what fits: say where it begins
            before, now = _apart(told(d[2], 100000, last), told(d[3], 100000, last))
        said.append({"at": d[0], "before": before, "now": now, **({"changed": True} if len(d) > 4 else {})})
    return dict({"test": "%s::%s" % (call["file"], call["test"]), "given": given, "differences": said},
                **({"more": len(differs) - PARTS} if len(differs) > PARTS else {}), **({"direct": True} if call.get("direct") else {}),
                **({"error": "before" if "raises" in one else "now"} if ("raises" in one) != ("raises" in call) else {}))


def _apart(a, b, room=100):
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    if i == len(a) == len(b):
        return "other contents", "other contents"
    begin = max(0, i - 30)
    return tuple(("…" if begin else "") + s[begin:begin + room] + ("…" if len(s) > begin + room else "") for s in (a, b))


def _row(twin, sides, clock):
    """What is kept of one function."""
    key = twin["key"]
    (new, old), again = sides[:2], sides[2:]
    row = {"key": key, "file": twin["after"]["file"], "line": twin["after"]["line"]}
    if twin.get("why"):
        row["reads"] = twin["why"]
    if twin["before"]["name"] != twin["after"]["name"] or twin["before"]["file"] != twin["after"]["file"]:
        row["was"] = "%s::%s" % (twin["before"]["file"], twin["before"]["name"])
    if key in new["kinds"] or key in old["kinds"]:
        return dict(row, kind="generator")
    found = compare(old["calls"].get(key), new["calls"].get(key), *([side["calls"].get(key) or [] for side in reversed(again)] if again else ()), clock=clock)
    pairs, again = found.pop("told"), found.pop("again")
    if again and not sides[2:]:
        row["again"] = sorted(again)
    row.update(found, many=new["many"].get(key, 0))
    if pairs:
        inner = {k for _, call, _, _ in pairs for k in call["inner"]}
        row["inner"] = sorted(inner)
        row["direct"] = sorted({call["file"] for _, call, _, plain in pairs if plain and call.get("direct")})
        pairs.sort(key=lambda p: (not p[1].get("direct"), len(json.dumps([p[1]["in"], p[2]]))))
        examples, seen = [], set()
        for one, call, differs, _ in pairs:
            at = tuple(sorted({re.sub(r"\[\d+\]", "[]", d[0]) for d in differs}))
            if at not in seen and len(examples) < SHOWN:
                seen.add(at)
                examples.append(_example(one, call, differs))
        for one, call, differs, _ in pairs:
            if len(examples) >= SHOWN:
                break
            example = _example(one, call, differs)
            if example not in examples:
                examples.append(example)
        row["examples"] = examples
    return row


# -- running -----------------------------------------------------------------------------

def _carry(root, folder, names, spent=0, until=None):
    """Copy files of the project the version before does not have: those that were as they are ``until`` then."""
    for rel in names:
        source, target = os.path.join(root, rel), os.path.join(folder, rel)
        if os.path.isabs(rel) or rel.startswith("..") or not os.path.isfile(source) or until is not None and os.path.getmtime(source) >= until:
            continue
        spent += os.path.getsize(source)
        if spent > LARGEST:
            return
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(source, target)


def _join(a, b):
    for key, calls in b["calls"].items():
        a["calls"].setdefault(key, []).extend(calls)
    return a


def run(check, watched, now, python, say, tests, was=None):
    """``{"base", "functions": […], "why"?}``. ``now``: what the run on the code as it is noted;
    ``tests(root, files, watch, python, apart, given)`` runs them (``tested._tests``)."""
    from .changecheck import is_test
    root, commit = check.root, check.sides["since"]["commit"]
    out = dict({"base": base_of(commit, was), "functions": []}, **({"cut": True} if now.get("cut") else {}), **({"first": MOST} if len(watched) == MOST else {}))
    files = sorted({c["file"] for calls in now["calls"].values() for c in calls})
    clock = {}
    for twin in watched:
        rel = twin["after"]["file"]
        if rel not in clock:
            clock[rel] = bool(CLOCK.search(check.after.module(rel).source))
    empty = {"calls": {}, "many": {}, "kinds": {}}
    names = dict(check.names, **_classes(check))
    row = lambda twin, sides: _row(twin, sides, clock[twin["after"]["file"]])
    if not files:
        return dict(out, functions=[row(twin, [now, empty]) for twin in watched])
    above = os.path.realpath(tempfile.mkdtemp(prefix="flowreview-before-"))
    folder = os.path.join(above, os.path.basename(os.path.abspath(root)) or "project")       # some code goes by the name of its folder
    noted = {key: [[*test, max(c["nth"] for c in calls)] for test, calls in _by_test(calls).items()] for key, calls in now["calls"].items()}
    given = lambda side: {"wanted": [twin[side] for twin in watched], "tests": [f for f in check.after.files() if is_test(f)], "only": noted}
    try:
        versions.lay_out(root, commit, folder, was)
        edited = [f["path"] for f in check.files if f["status"] != "removed" and is_test(f["path"])]
        kept = {}
        for rel in edited:
            path = os.path.join(folder, rel)
            kept[rel] = None
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    kept[rel] = f.read()
        # what the tests read and Git does not have, unless they wrote it themselves; and what lay beside the version before,
        # because a test can ask whether it is there
        lacks = lambda names: [rel for rel in names if not os.path.lexists(os.path.join(folder, rel))]
        _carry(root, folder, lacks(now["read"]), until=now.get("began"))
        date = versions.git(root, "show", "-s", "--format=%ct", commit)
        beside = versions.git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".")
        if date and beside:
            _carry(root, folder, lacks([rel for rel in beside.decode("utf-8", "surrogateescape").split("\0") if rel and not rel.endswith((".py", ".ipynb"))][:5000]), until=int(date.split()[0]))
        if os.path.isdir(os.path.join(root, ".git")):        # some code finds its own folder by this
            os.makedirs(os.path.join(folder, ".git"), exist_ok=True)

        def today():
            _carry(root, folder, edited)

        def as_it_was():
            for rel, data in kept.items():
                path = os.path.join(folder, rel)
                if data is None:
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    with open(path, "wb") as f:
                        f.write(data)

        def before(files, old_files):
            first = {"given": dict(empty, lost=[])}
            if files:
                today()
                first = tests(folder, files, [], python, root, given("before"))
                if first["foreign"]:
                    return None, []
            lost = [f for f in files if f in first["given"]["lost"] and kept.get(f, b"") is not None] if old_files is None else old_files
            if lost:                             # written with the change, for a code that is not there yet: then the tests as they were
                as_it_was()
                _join(first["given"], tests(folder, lost, [], python, root, given("before"))["given"])
            if names:
                _under_new_names(list(first["given"]["calls"].values()), names)
            return first["given"], lost
        say("\nThe same tests on the version before the change, in a copy in the temporary folder: what do the changed functions answer there?")
        then, lost = before(files, None)
        if then is None:
            return dict(out, why="the project is installed in place, so the version before would be run with the code as it is")
        rows = [row(twin, [now, then]) for twin in watched]
        again = {r["key"]: r.pop("again") for r in rows if "again" in r}
        if again:                                # only the files in which something differs, or is given under a name made up for the run
            need = sorted({file for files in again.values() for file in files})
            say("\nOnce more on both: what gives the same each time?")
            now2 = tests(root, need, [], python, None, given("after"))["given"]
            then2, _ = before([f for f in need if f not in lost], [f for f in need if f in lost])
            rows = [row(twin, [now, then, now2, then2]) if twin["key"] in again else r for twin, r in zip(watched, rows)]
        named = {r["key"]: r for r in rows}
        for r in rows:
            through = [k for k in r.pop("inner", ()) if named.get(k, {}).get("differs")]
            if through:
                r["through"] = through
        return dict(out, functions=rows)
    except (OSError, tarfile.TarError, FlowReviewError) as exc:
        return dict(out, why="the version before could not be run: %s" % (exc.message if isinstance(exc, FlowReviewError) else exc))
    finally:
        shutil.rmtree(above, ignore_errors=True)
