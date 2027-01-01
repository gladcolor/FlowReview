"""What the tests give to chosen functions, and what these give back.

Loaded by ``testrun.py``, by its path, into the program that runs the tests: only the standard
library is used, and nothing is asked of a value that could run code of the project (no ``repr``,
no property, no comparison, no hash, not even ``isinstance``, which asks for ``__class__``). What a
class has is looked up once, without asking it (``Kind``). ``answers.py`` chooses the functions and
reads what is noted here.

A value is described, never kept: numbers, short texts and ``None`` as they are, everything else
as ``{"k": kind, …}``. Where a description does not reach to the end of a value it says so
(``{"k": "?"}``, or ``"h": None``), because "not looked at" is not "the same"; what is only too long to
be told part by part has a digest (``h``) and can be held against another to its end.

The time it is now and the name of a temporary folder are made up anew in each run and written as
what they are: two runs are given the same, though it was ten past one and twenty past. Any other
name that moves from run to run is found by ``answers.py``, which sees two runs of the same code.
"""

import calendar
import collections
import contextlib
import datetime
import decimal
import enum
import functools
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import types
import weakref

CHANGES = frozenset({"list", "dict", "set", "object", "array", "table"})
NODES = 1500                # parts of one value that are described
DEPTH = 7
ITEMS = 100                 # of a list or a table with words, one by one; the rest by digest
TEXT = 300
FEED = 600000               # parts of one value that go into its digests: an object that holds its data in three ways (a list, by id, by word) has many
FARTHEST = 40               # levels a digest goes down
LONGEST = 20000             # members that are no plain words and have to be put in an order
COLUMNS = 200
BYTES = 64 * 1024 * 1024    # of one array that go into a digest
PER_TEST = ((300, 20), (1200, 4), (3000, 1))      # (calls noted so far, how many more one test may have noted)
SECONDS = 90                # spent on describing, in all
SHARE = 30                  # of these for one function: one that is given very much does not take the others theirs
SIMPLE = {id(kind) for kind in (type(None), bool, int, float)}       # by what they are: the hash of a class can be code of the project
AS_TEXT = frozenset({"datetime", "decimal", "fractions", "uuid", "pathlib", "ipaddress", "zoneinfo"})
ZONES = frozenset({"datetime", "zoneinfo", "pytz", "dateutil"})      # a zone of the project is not asked how far away it is
MOMENT = re.compile(r"(?<!\d)(\d{4})([-_/.]?)(\d\d)\2(\d\d)([T _-]?)(\d\d)([:_.-]?)(\d\d)(?:\7(\d\d)([.,]\d{1,9})?)?(Z|[+-]\d\d:?\d\d)?(?!\d)")
NO_DATA = frozenset({"_thread", "threading", "logging", "_contextvars", "weakref"})     # locks and loggers: nothing a result comes from
ARRAYS = frozenset({"numpy", "cupy", "jax", "jaxlib"})
VIEWS = tuple(type(v) for v in ({}.keys(), {}.values(), {}.items()))
FIXED = {id(kind) for kind in (str, bytes, tuple, frozenset, type, types.FunctionType, types.BuiltinFunctionType, types.ModuleType)}      # nothing is done to these
NAMED = (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType, types.MethodType, type(object().__str__), type(object.__str__), types.MethodDescriptorType)


# as they are now: a test may put something of its own in their place
_dumps, _ref, _abspath, _normcase, _relpath = json.dumps, weakref.ref, os.path.abspath, os.path.normcase, os.path.relpath
_MRO, _OWN = type.__dict__["__mro__"].__get__, type.__dict__["__dict__"].__get__


def _of_class(kind, name, default=None):
    """What a class has, without a word of its metaclass."""
    own = type.__dict__.get(name)
    if own is not None:
        try:
            return own.__get__(kind)
        except AttributeError:
            return default
    return next((_OWN(c)[name] for c in _MRO(kind) if name in _OWN(c)), default)


def _name(what):
    kind = type(what)
    if issubclass(kind, type):
        get = lambda name: _of_class(what, name)
    elif issubclass(kind, types.ModuleType):
        get = (types.ModuleType.__dict__["__dict__"].__get__(what) or {}).get
        return get("__name__") if type(get("__name__")) is str else "?"
    else:
        get = lambda name: getattr(what, name, None)
    module, name = get("__module__"), get("__qualname__") or get("__name__")
    name = name if type(name) is str else "?"
    return name if type(module) is not str or module in ("builtins", "__main__") else "%s.%s" % (module, name)


def _inside(module, name):
    """What stands under ``name`` (`Class.method`) in the names of a module, without asking anything of it."""
    at = None
    for i, part in enumerate(name.split(".")):
        at = module.get(part) if i == 0 else next((_OWN(c)[part] for c in (_MRO(at) if issubclass(type(at), type) else ()) if part in _OWN(c)), None)
    return at


def _found(function):
    """Whether a function can be found by its name; one made in a loop or inside another function cannot."""
    module = sys.modules.get(function.__module__) if type(function.__module__) is str else None
    if module is None or not issubclass(type(module), types.ModuleType):
        return False
    at = _inside(types.ModuleType.__dict__["__dict__"].__get__(module), function.__qualname__)
    return (at.__func__ if type(at) is staticmethod or type(at) is classmethod else at) is function


def _simple(value):
    return id(type(value)) in SIMPLE


class Kind:
    """What a class says of its objects, looked up once and without asking the class or an object of it."""

    def __init__(self, kind):
        self.kind, self.name = kind, _name(kind)             # kept, because it is found by its id
        mro = _MRO(kind)
        module = lambda c: (lambda said: said if type(said) is str else "")(_of_class(c, "__module__"))
        self.modules = {module(c) for c in mro}
        self.top = module(kind).partition(".")[0]
        self.tops = {m.partition(".")[0] for m in self.modules}
        self.slots, self.held, self.has = [], None, set()
        for c in mro:
            own = _OWN(c)
            self.has.update(own)
            if self.held is None and type(own.get("__dict__")) is types.GetSetDescriptorType:
                self.held = own["__dict__"]
            for s, member in own.items() if "__slots__" in own else ():      # what `__slots__` says can be another thing by now
                if type(member) is types.MemberDescriptorType:
                    self.slots.append((s if all(s != t for t, _ in self.slots) else "%s (%s)" % (s, _of_class(c, "__name__")), member))
        # what a type written in C keeps for itself stands in no attribute
        self.more = _of_class(kind, "__basicsize__") > object.__basicsize__ + 8 * (2 + len(self.slots)) or bool(_of_class(kind, "__itemsize__"))

    def parts(self, value):
        """``[(name, value)]`` of an object's attributes."""
        out = []
        if self.held is not None:
            held = self.held.__get__(value)
            if issubclass(type(held), dict):
                out = [*dict.items(held)]
                if any(type(k) is not str for k, _ in out):
                    raise ValueError             # a name that is no plain text: not looked at
                out.sort(key=lambda kv: kv[0])
        there = {k for k, _ in out}
        for name, member in self.slots:
            try:
                out.append((name + " (slot)" if name in there else name, member.__get__(value)))
            except AttributeError:               # not set
                continue
        return out


class Describe:
    def __init__(self, root):
        places = {}
        for path, said in ((root, "<project>"), (tempfile.gettempdir(), "<temp>")):
            for p in (path, os.path.realpath(path)):
                for way in (p.replace("\\", "\\\\"), p, p.replace("\\", "/")):
                    if len(way) > 3:
                        places.setdefault(way, said)
        ways = sorted(places, key=len, reverse=True)
        self.places = {w.lower() if os.name == "nt" else w: places[w] for w in ways}
        # what follows a temporary folder is a name made up for this run: `tmpab12`, `pytest-of-me/pytest-7`
        self.path = re.compile("(%s)((?:[\\\\/]+pytest-of-[^\\\\/\"']+[\\\\/]+pytest-\\d+)?(?:[\\\\/]+(?:tmp[\\w]{4,}|[\\w.-]*[_-][a-z0-9_]{8})(?=[\\\\/\"'\\s]|$))?)"
                               % "|".join(re.escape(w) for w in ways), re.I if os.name == "nt" else 0)
        self.left = self.fed = self.far = 0
        self.soft, self.classes, self.passing = False, {}, {}
        self.met, self.twice = None, 0           # what was given already, while it is noted that a thing stands in two places
        self.clock, self.local = time.time, time.mktime      # kept here: a test may put another clock in its place
        self.begun = self.clock()
        self.years = {time.strftime("%Y", how(self.begun)) for how in (time.localtime, time.gmtime)}

    def _is_now(self, seconds, room=2):
        return self.begun - room <= seconds <= self.clock() + room

    def _moment(self, m):
        """A time of day within this run is the moment of the run; how it is written stays."""
        year, sep, month, day, mid, hour, colon, minute, second, part, zone = m.groups()
        try:
            at = tuple(int(n or 0) for n in (year, month, day, hour, minute, second)) + (0, 0, -1)
            utc, room, said = calendar.timegm(at), 2 if second else 62, "now"
            if zone:
                away = 0 if zone == "Z" else (int(zone[1:3]) * 60 + int(zone[-2:])) * (-60 if zone[0] == "-" else 60)
                if not self._is_now(utc - away, room):
                    return m[0]
            elif not self._is_now(self.local(at), room):
                if not self._is_now(utc, room):
                    return m[0]
                said = "now, UTC"
        except (ValueError, OverflowError):
            return m[0]
        return "<%s: YYYY%sMM%sDD%shh%smm%s%s>" % (said, sep, sep, mid, colon, colon + "ss" + (part[0] + "f" if part else "") if second else "", zone or "")

    def clean(self, text):
        def put(m):
            said = self.places.get(m[1].lower() if os.name == "nt" else m[1], "<temp>")
            return said + ("" if said == "<temp>" else m[2])
        if "/" in text or "\\" in text or " at 0x" in text:
            text = re.sub(r"(<[^<>\n]{1,300}) at 0x[0-9A-Fa-f]{8,16}(?=[^<>\n]{0,300}>)", r"\1", self.path.sub(put, text))
        if len(text) > 11 and any(year in text for year in self.years):
            text = MOMENT.sub(self._moment, text)
        return text

    def of(self, value):
        self.left, self.fed, self.far = NODES, FEED, 0
        self.passing.clear()
        try:
            return self._of(value, 0, ())
        except RecursionError:
            return {"k": "?", "type": _name(type(value))}

    def class_of(self, kind):
        found = self.classes.get(id(kind)) or self.passing.get(id(kind))
        if found is None:                        # a class made inside a function is not kept: a test may look whether it is gone
            found = Kind(kind)
            (self.passing if "<locals>" in found.name else self.classes)[id(kind)] = found
        return found

    def _long(self, out, text):
        """A text cut off to be read, with a digest of all of it."""
        return dict(out, v=text) if len(text) <= TEXT else dict(out, v=text[:TEXT], h=_sha(text))

    def _text(self, text):
        text = self.clean(text)
        return text if len(text) <= TEXT else {"k": "text", "v": text[:TEXT], "n": len(text), "h": _sha(text)}

    def _of(self, value, depth, seen):
        kind = type(value)
        if id(kind) in SIMPLE:
            if (kind is float or kind is int) and value > 1e9 and (self._is_now(value) or value < 1e14 and self._is_now(value / 1000)):
                return {"k": "value", "type": kind.__name__, "v": "<now>"}
            return value if kind is not int or -(1 << 62) < value < 1 << 62 else self._long({"k": "value", "type": "int"}, hex(value))
        self.left -= 1
        if kind is str:
            return self._text(value)
        if id(value) in seen:
            return {"k": "again", "type": self.class_of(kind).name, "up": len(seen) - seen.index(id(value))}
        if self.left < 0 or depth > DEPTH:
            return dict({"k": "?", "type": self.class_of(kind).name, "cut": 1}, **self._rest(value, seen))
        try:
            said = self._kind(value, kind, self.class_of(kind), depth + 1, seen + (id(value),))
            if self.met is not None and type(said) is dict and said["k"] in CHANGES and id(kind) not in FIXED:
                first = self.met.setdefault(id(value), said)
                if first is not said:            # what is done to the one is done to the other
                    self.twice += "@" not in first
                    said["@"] = first.setdefault("@", "s%d" % self.twice)
            return said
        except RecursionError:
            raise
        except Exception:                        # a value that cannot be looked at is one that was not
            return {"k": "?", "type": self.class_of(kind).name}

    def _kind(self, value, kind, known, depth, seen):
        name, top, has, of = known.name, known.top, known.has, lambda v: self._of(v, depth, seen)
        if "unittest.mock" in known.modules:     # a stand-in of a test has whatever is asked for and counts the calls
            return {"k": "?", "type": name}
        if issubclass(kind, enum.Enum):
            return {"k": "name", "v": "%s.%s" % (name, object.__getattribute__(value, "_name_"))}
        if issubclass(kind, str):
            return self._with(value, known, self._text(str.__str__(value)), of)
        if issubclass(kind, (bytes, bytearray)):
            data = bytes(memoryview(value))
            return self._with(value, known, dict({"k": "bytes", "n": len(data), "h": hashlib.sha256(data).hexdigest()[:20]}, **({} if issubclass(kind, bytes) else {"type": "bytearray"})), of)
        if known.tops & ARRAYS and "dtype" in has and "tobytes" in has:
            if "numpy.ma" in known.modules or any(m.startswith("numpy.ma.") for m in known.modules):
                return self._masked(value, known, of)
            if top in ARRAYS:
                return self._array(value, name, depth, seen)
            plain = sys.modules["numpy"].ndarray                     # without what a class of the project adds to it
            return self._with(value, known, self._array(plain.view(value, plain), name, depth, seen), of)
        if top in ("pandas", "geopandas"):
            if "to_frame" in has and "index" in has:
                return self._table(value.to_frame(), name)
            if "columns" in has and "iloc" in has:
                return self._table(value, name)
            if top == "pandas" and "to_series" in has:
                return self._table(value.to_series().to_frame(), name)
        if top == "torch" and "detach" in has:
            return self._array(value.detach().cpu().numpy(), name, depth, seen)
        if top == "shapely" and "wkb" in has:
            return {"k": "value", "type": name, "v": value.wkt[:TEXT], "h": hashlib.sha256(value.wkb).hexdigest()[:20]}
        if top == "PIL" and "tobytes" in has:
            return {"k": "value", "type": name, "v": "%s %dx%d" % (value.mode, value.size[0], value.size[1]), "h": hashlib.sha256(value.tobytes()).hexdigest()[:20]}
        if issubclass(kind, dict):
            return self._with(value, known, self._items("dict", [*dict.items(value)], depth, seen, known, pairs=True), of)
        fields = _of_class(kind, "_fields") if issubclass(kind, tuple) else None
        if type(fields) is tuple and len(fields) == tuple.__len__(value) and all(type(f) is str for f in fields):
            return self._with(value, known, {"k": "object", "type": name, "v": [[f, of(v)] for f, v in zip(fields, tuple.__iter__(value))]}, of)
        for base, said in ((list, "list"), (tuple, "tuple"), (collections.deque, "list")):
            if issubclass(kind, base):           # the way through of the plain type: a class can have another
                return self._with(value, known, self._items(said, [*base.__iter__(value)], depth, seen, known), of)
        for base in (set, frozenset):
            if issubclass(kind, base):
                return self._with(value, known, self._items("set", self._ordered([*base.__iter__(value)], seen), depth, seen, known), of)
        if any(kind is view for view in VIEWS):
            return self._items("list", list(value), depth, seen, known)
        if kind is range:
            return {"k": "value", "type": "range", "v": "range(%d, %d, %d)" % (value.start, value.stop, value.step)}
        if issubclass(kind, complex):
            return {"k": "value", "type": "complex", "v": complex.__repr__(value)}
        if issubclass(kind, int):
            return self._with(value, known, of(int.__add__(value, 0)), of)
        if issubclass(kind, float):
            return self._with(value, known, of(float.__add__(value, 0.0)), of)
        if issubclass(kind, BaseException):
            return self._error(value, known, of)
        if kind is _ref:
            return {"k": "object", "type": "ref", "v": [["to", of(value())]]}
        if top in NO_DATA:
            return {"k": "name", "v": name}
        if kind is re.Pattern:
            return {"k": "object", "type": name, "v": [["pattern", of(value.pattern)], ["flags", value.flags]]}
        if kind is re.Match:
            return {"k": "object", "type": name, "v": [["string", of(value.string)], ["at", of(value.regs)], ["re", of(value.re)]]}
        if (kind is datetime.datetime or kind is datetime.time) and value.tzinfo is not None and self.class_of(type(value.tzinfo)).top not in ZONES:
            return {"k": "object", "type": name, "v": [["there", self.clean(str(value.replace(tzinfo=None)))], ["tzinfo", of(value.tzinfo)]]}
        if top in AS_TEXT and (issubclass(kind, (os.PathLike, decimal.Decimal)) or _of_class(kind, "__module__") in AS_TEXT):
            return self._long({"k": "value", "type": name}, self.clean(os.fspath(value) if issubclass(kind, os.PathLike) else str(value)))
        if issubclass(kind, NAMED):
            return self._function(value, kind, of)
        if kind is functools.partial:
            return {"k": "object", "type": name, "v": [["func", of(value.func)], ["args", of(value.args)], ["keywords", of(value.keywords)]]}
        return self._object(value, kind, known, depth, seen)

    def _with(self, value, known, plain, of):
        """A text, a number, a list of a class of its own, with what the class lets it keep beside that."""
        more = known.parts(value) if known.top != "builtins" and (known.held is not None or known.slots) else ()
        if not more:
            return plain
        return {"k": "object", "type": known.name, "v": [["(value)", plain]] + [[k, of(v)] for k, v in more[:ITEMS]]
                + ([["(not seen)", {"k": "?", "type": known.name}]] if len(more) > ITEMS else [])}

    def _masked(self, value, known, of):
        numpy = sys.modules["numpy"]
        if known.top != "numpy":
            return {"k": "?", "type": known.name}
        met, self.met = self.met, None           # these are made here and gone at once: another thing can come to lie in their place
        try:
            return {"k": "object", "type": known.name, "v": [["data", of(numpy.ma.filled(value, numpy.zeros((), value.dtype)))], ["mask", of(numpy.ma.getmaskarray(value))], ["fill", of(value.fill_value)]]}
        finally:
            self.met = met

    def _function(self, value, kind, of):
        """A function is its name, and what it holds on to: the same lambda over another value is another one.
        One that has no name of its own is its code, too: that another text does another thing is not known."""
        if kind is types.MethodType and type(value.__func__) is not types.FunctionType:
            return {"k": "object", "type": "function", "v": [["function", of(value.__func__)], ["self", of(value.__self__)]]}
        said = {"k": "name", "v": _name(value)}
        held = []
        if kind is types.FunctionType:
            code = value.__code__
            for name, cell in zip(code.co_freevars, value.__closure__ or ()):
                try:
                    held.append([name, of(cell.cell_contents)])
                except ValueError:               # not set yet
                    held.append([name, {"k": "none"}])
            if not _found(value):
                plain = [repr(c) for c in code.co_consts if _simple(c) or type(c) is str]
                held += [["(code)", {"k": "?", "type": "code", "h": _sha(repr((code.co_code, code.co_names, plain))), "soft": 1}]]
                held += [["(default)", of(v)] for v in value.__defaults__ or ()]
                held += [["(default) " + k, of(v)] for k, v in dict.items(value.__kwdefaults__ if value.__kwdefaults__ is not None else {}) if type(k) is str]
        elif (kind is types.MethodType or kind is types.BuiltinFunctionType) and value.__self__ is not None and type(value.__self__) is not types.ModuleType:
            held.append(["self", of(value.__self__)])
        return {"k": "object", "type": "function", "v": [["name", said]] + held} if held else said

    def _error(self, error, known, of):
        """What an error says, where that is a text it was given: its own ``__str__`` is code of the project."""
        args = BaseException.args.__get__(error)
        plain = lambda a: a if type(a) is str else repr(a) if _simple(a) else self.class_of(type(a)).name
        said = ", ".join(map(plain, args[:ITEMS]))
        parts = [["args", of(args)]] if len(args) != 1 or type(args[0]) is not str else []
        if issubclass(known.kind, OSError):
            what, where = OSError.strerror.__get__(error), OSError.filename.__get__(error)
            said = "%s: %s" % (plain(what), plain(where)) if what is not None else said
            parts += [["filename", of(where)]] if where is not None else []
        more = known.parts(error)
        parts += [[k, of(v)] for k, v in more[:ITEMS] if k != "__notes__"] + ([["(not seen)", {"k": "?", "type": known.name}]] if len(more) > ITEMS else [])
        return dict(self._long({"k": "error", "type": known.name}, self.clean(said)), **({"parts": parts} if parts else {}))

    def _key(self, value, seen):
        """Something to sort by that no class of the project is asked for."""
        if type(value) is str:
            return "s", 0, value
        if _simple(value):
            return ("n", value, "") if value is not None and value == value else ("o", 0, repr(value))
        left, met, self.left, self.met = self.left, self.met, NODES, None        # looking for the order takes nothing from what is told
        try:
            return "v", 0, _dumps(_level(self._of(value, DEPTH - 1, seen)), sort_keys=True)
        finally:
            self.left, self.met = left, met

    def _ordered(self, members, seen):
        if len(members) > LONGEST and not all(_simple(v) or type(v) is str for v in members):
            raise ValueError
        return sorted(members, key=lambda v: self._key(v, seen))

    def _items(self, said, items, depth, seen, known, pairs=False):
        out = {"k": said}
        words = [i for i, (k, _) in enumerate(items) if not _simple(k) and type(k) is not str] if pairs else ()
        keys = [self._key(k, seen) for k, _ in items] if words and len(items) <= LONGEST or pairs and len(items) > ITEMS and not words else ()
        looks = [_dumps(keys[i]) for i in words] if keys else ()
        if pairs and len(items) > ITEMS:         # which of them are told must not hang on their order; that it was another one is noted
            if not keys:
                raise ValueError                 # too many to put in an order
            order = sorted(range(len(items)), key=keys.__getitem__)
            items, out["o"] = [items[i] for i in order], _sha(",".join(map(str, order)))
        out["v"] = [[self._of(k, depth, seen), self._of(v, depth, seen)] for k, v in items[:ITEMS]] if pairs else [self._of(v, depth, seen) for v in items[:ITEMS]]
        if known.top != "builtins":
            out["type"] = known.name
        if len(items) > ITEMS:
            out["n"] = len(items)
            out.update(dict({"h": None}, **self._rest(items[ITEMS:], seen)))
        if words:                                # two that look alike, or one that was not seen to its end: which is which is not known
            if len(set(looks)) < len(looks) or any(blind(look.replace('\\"', '"')) for look in looks):
                out.update(n=len(items), h=None, alike=1)
        return out

    def _rest(self, value, seen=()):
        """``{"h": one number for what is not told part by part}``; nothing where that does not take in everything.
        ``soft``: another number does not show that it is another value (an attribute an object gained); the same
        number is the same value. Numbers have one of their own (``f``), to ten digits, so that 1 is 1.0, and a sum
        (``w``), because two with a point can be the same but for the last digits. ``q``: in which order the words of tables came."""
        h, points, order, sums, before, self.soft = hashlib.sha256(), hashlib.sha256(), hashlib.sha256(), [0.0, 0.0, 0, 0, 0], self.soft, False
        met, self.met = self.met, None

        def feed(v, seen):
            self.fed -= 1
            if self.fed < 0:
                raise ValueError
            kind = type(v)
            if kind is float or kind is int and abs(v) < 1 << 1000:
                if v > 1e9 and (self._is_now(v) or v < 1e14 and self._is_now(v / 1000)):
                    h.update(b"now;")
                    return
                h.update(b"n;")
                whole = kind is int or v.is_integer() and abs(v) < 1e9
                points.update(b"%d;" % v if whole else b"%.10g;" % v)
                sums[2] += 1
                sums[3] += not whole
                if math.isfinite(v):
                    sums[0] += float(v) * (1 + sums[2] % 89)
                    sums[1] += abs(float(v)) * (1 + sums[2] % 89)
            elif id(kind) in SIMPLE:
                h.update(("%s:%s;" % (kind.__name__, hex(v) if kind is int else v)).encode())
            elif kind is str:
                data = self.clean(v).encode("utf-8", "surrogatepass")
                h.update(b"s%d:" % len(data) + data)
            elif id(v) in seen:
                h.update(b"again;")
            elif kind is list or kind is tuple:
                h.update(kind.__name__.encode() + b"%d[" % len(v))
                seen += (id(v),)
                for item in v:
                    feed(item, seen)
            elif kind is dict:
                h.update(b"d%d{" % len(v))
                seen += (id(v),)
                items = [*v.items()]
                keys = [self._key(k, seen) for k, _ in items]
                if len(set(keys)) < len(keys):
                    raise ValueError
                by = sorted(range(len(items)), key=keys.__getitem__)
                order.update(("%s;" % by).encode())
                sums[4] = 1
                for i in by:
                    feed(items[i][0], seen)
                    feed(items[i][1], seen)
            else:                                # its parts lie deeper than is told, so each of them is a digest again
                self.fed -= 7                    # which takes longer
                part = self._kind(v, kind, self.class_of(kind), DEPTH + 1, seen + (id(v),))
                said = _dumps(part, sort_keys=True)
                if blind(said):
                    raise ValueError
                h.update(said.encode("utf-8", "surrogatepass"))
                self.soft = self.soft or (type(part) is dict and part["k"] not in ("value", "bytes"))
        self.far += 1
        try:
            if self.far > FARTHEST:
                return {}
            feed(value, seen)
            return dict({"h": h.hexdigest()[:20]}, **({"f": points.hexdigest()[:20], "w": sums[:2] + [sums[3]]} if sums[2] else {}),
                        **({"q": order.hexdigest()[:20]} if sums[4] else {}), **({"soft": 1} if self.soft else {}))
        except Exception:                        # too much, too deep, or something that cannot be looked at
            return {}
        finally:
            self.far -= 1
            self.soft, self.met = before or self.soft, met

    def _array(self, value, name, depth, seen):
        shape = [int(n) for n in value.shape]
        kind = getattr(value.dtype, "kind", "")
        if not shape:                            # one number is that number, whatever holds it
            one = value.item()
            return self._of(one, depth, seen) if not hasattr(type(one), "dtype") else {"k": "?", "type": name}
        out = {"k": "array", "dtype": str(value.dtype), "shape": shape}
        size = int(value.size)
        # of objects the array holds only where they lie, and between the parts of a record lies what nobody wrote
        if getattr(value.dtype, "hasobject", kind == "O") or kind == "V" or size <= 24:
            out["v"] = [self._of(v, depth, seen) for v in value.reshape(-1)[:ITEMS].tolist()]
            if size > ITEMS:
                out.update(dict({"h": None}, **self._rest(value.reshape(-1)[ITEMS:].tolist(), seen)))
            return out
        quiet = getattr(sys.modules.get("numpy"), "errstate", None)
        with quiet(all="ignore") if quiet else contextlib.nullcontext():
            out["h"] = hashlib.sha256((value + 0.0 if kind in "fc" else value).tobytes()).hexdigest()[:20] if value.nbytes <= BYTES else None       # + 0.0: there is one zero
            if kind in "iufb":
                out["about"] = [float(value.min()), float(value.max()), float(value.mean())]
            elif kind == "c":
                out["sums"] = [float(f(part)) for part in (value.real, value.imag) for f in (type(part).min, type(part).max, type(part).mean)]
        return out

    def _column(self, held):
        """The digest of a column or an index: of plain numbers by pandas, of anything else one by one."""
        kind, words = getattr(held.dtype, "kind", "O"), getattr(held.dtype, "categories", None)
        said = {} if words is None or not hasattr(words, "tolist") else {"c": [bool(held.dtype.ordered), self._rest(words.tolist())]}
        if kind in "biufcmM":
            import pandas
            return dict(said, h=hashlib.sha256(pandas.util.hash_pandas_object(held + 0.0 if kind in "fc" else held, index=False).values.tobytes()).hexdigest()[:20])
        return dict(said, **dict({"h": None}, **(self._rest(held.tolist()) if len(held) <= FEED else {})))

    def _table(self, value, name):
        columns = []
        for i, column in enumerate(value.columns[:COLUMNS]):
            held, about = value.iloc[:, i], None
            if getattr(held.dtype, "kind", "") in "iuf" and len(held):
                about = [float(held.min()), float(held.max()), float(held.mean())]
            elif len(held) <= 3:
                about = [self._of(v, DEPTH - 2, ()) for v in held.tolist()]
            columns.append([self._of(column, DEPTH - 2, ()), str(held.dtype), self._column(held), about])
        index = value.index
        about = [float(index.min()), float(index.max()), float(index.to_series().mean())] if getattr(index.dtype, "kind", "") == "f" and len(index) else None
        out = {"k": "table", "type": name, "rows": int(value.shape[0]), "v": columns,
               "index": dict(self._column(index), dtype=str(index.dtype), names=[self._of(n, DEPTH - 2, ()) for n in index.names], about=about)}
        if len(value.columns) > COLUMNS:
            out.update(n=int(value.shape[1]), h=None)
        return out

    def _object(self, value, kind, known, depth, seen):
        if kind is object:
            return {"k": "name", "v": "object"}
        if known.held is None and not known.slots:
            return {"k": "?", "type": known.name}            # a file, a connection, an iterator: what is in it is not seen
        items = known.parts(value)
        out = {"k": "object", "type": known.name, "v": [[k, self._of(v, depth, seen)] for k, v in items[:ITEMS]]}
        if known.more or len(items) > ITEMS:
            out["v"].append(["(not seen)", {"k": "?", "type": known.name}])
        return out


def _sha(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:20]


def _level(said):
    """A description in which 1.0 is 1, as it is for a set and for the words of a table."""
    if type(said) is float and said.is_integer():
        return int(said)
    return [_level(v) for v in said] if type(said) is list else {k: _level(v) for k, v in said.items()} if type(said) is dict else said


def blind(said):
    """Whether a description, as JSON with its keys in order, has a part that was not looked at to its end."""
    return re.search(r'(?:\{|"cut": 1, )"k": "\?"|"h": null', said) is not None


UNKNOWN = object()          # an error left the function, and which one is not known


def _hold(value):
    """How to come back to what was given, without keeping it longer than the function does."""
    try:
        return _ref(value)
    except TypeError:
        return lambda: value


class Given:
    """Notes the calls of the chosen functions: ``wanted`` is ``[{"key", "file", "line", "name"}]``,
    the line being where the function begins, decorators included. ``only``: what another run noted,
    ``{key: [[test file, test, how many calls]]}``. Two runs that each stop where their time is over have noted other calls."""
    UNKNOWN = UNKNOWN

    def __init__(self, root, wanted, tests=(), only=None):
        self.root, self.describe = root, Describe(root)
        path = lambda rel: _normcase(_abspath(os.path.join(root, rel.replace("/", os.sep))))
        self.wanted = {(path(w["file"]), w["line"], w["name"].rpartition(".")[2]): w for w in wanted}
        self.files = {f for f, _, _ in self.wanted}
        self.tests = {path(rel) for rel in tests}
        self.known, self.calls, self.many, self.kinds, self.read, self.lost = {}, {}, {}, {}, set(), set()
        self.at, self.nth, self.running = (None, None), {}, threading.local()
        self.spent, self.took, self.tool, self.inside = 0.0, {}, None, _normcase(_abspath(root)) + os.sep
        self.only = None if only is None else {key: {(file, test): n for file, test, n in noted} for key, noted in only.items()}
        self.count, self.thread, self.home = time.perf_counter, threading.get_ident, None        # a test may put another clock in its place
        sys.addaudithook(self._opens)

    def _opens(self, event, args):
        """Files of the project the tests read: the version before may not have them."""
        if event != "open" or len(self.read) > 5000:
            return
        try:
            path, mode, flags = args
            if isinstance(path, int) or isinstance(mode, str) and set(mode) & set("wax+") or mode is None and flags & (os.O_WRONLY | os.O_RDWR):
                return
            path = _abspath(os.fsdecode(path))
            if _normcase(path).startswith(self.inside) and not path.endswith((".py", ".pyc")):
                self.read.add(_relpath(path, self.root).replace("\\", "/"))
        except Exception:                        # an error here would be an error of the test
            pass

    def test(self, file, name):
        """The test that begins now: its file, from the root, and its name in it."""
        self.at, self.nth, self.home = (file, name), {}, self.thread()

    def start(self):
        """From Python 3.12 on the interpreter tells of calls; before, ``testrun.Lines`` does."""
        watcher = getattr(sys, "monitoring", None)
        for tool in (3, 4, 2) if watcher else ():
            if watcher.get_tool(tool) is None:
                E = watcher.events
                watcher.use_tool_id(tool, "flowreview-given")
                watcher.register_callback(tool, E.PY_START, self._started)
                watcher.register_callback(tool, E.PY_RETURN, self._returned)
                watcher.register_callback(tool, E.PY_UNWIND, self._left)
                watcher.set_events(tool, E.PY_START | E.PY_RETURN | E.PY_UNWIND)
                self.tool = tool
                return True
        return False

    def stop(self):
        if self.tool is not None:
            sys.monitoring.set_events(self.tool, 0)
            sys.monitoring.free_tool_id(self.tool)

    def of(self, code):
        """What is wanted of this code, or None."""
        found = self.known.get(id(code))         # by what it is: the same lines in two files are equal to Python
        if found is None or found[0]() is not code:
            file = _normcase(_abspath(code.co_filename)) if code.co_filename[:1] != "<" else ""
            found = self.known[id(code)] = (_ref(code), self.wanted.get((file, code.co_firstlineno, code.co_name)) if file in self.files else None)
        return found[1]

    # -- told by the interpreter (3.12 and later) ----------------------------------------
    def _started(self, code, offset):
        if self.of(code) is None:
            return sys.monitoring.DISABLE
        frame = sys._getframe(1)
        self.begin(frame)
        if sys.version_info[:2] == (3, 12):      # the frame keeps what was read of it, and with it what the function lets go
            frame.f_locals.clear()

    def _returned(self, code, offset, value):
        if self.of(code) is None:
            return sys.monitoring.DISABLE
        self.end(sys._getframe(1), value)

    def _left(self, code, offset, error):
        if self.of(code) is not None:
            self.end(sys._getframe(1), None, error)

    # -- one call ------------------------------------------------------------------------
    def begin(self, frame):
        try:
            self._begin(frame)
        except Exception:                        # no error of this may become one of the test
            pass
        finally:
            self.describe.passing.clear()

    def end(self, frame, value, error=None):
        try:
            self._end(frame, value, error)
        except Exception:
            pass
        finally:
            self.describe.passing.clear()

    def _begin(self, frame):
        code = frame.f_code
        want = self.of(code)
        key = want["key"]
        self.many[key] = self.many.get(key, 0) + 1
        if code.co_flags & 0x2A0:                # a generator or coroutine gives its answers later, one by one
            self.kinds[key] = "generator"
            return
        stack = self.running.__dict__.setdefault("stack", [])
        for _, call, _ in stack[-1:]:
            if call is not None and key not in call["inner"] and key != call["key"]:
                call["inner"].append(key)
        nth = self.nth[key] = self.nth.get(key, 0) + 1
        noted = self.calls.setdefault(key, [])
        call, held = None, ()
        if self.at[0] is not None and nth <= self._most(key, len(noted)):
            begun = self.count()
            names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount + bool(code.co_flags & 4) + bool(code.co_flags & 8)]
            here = frame.f_locals
            held = [(n, here[n]) for n in names if n in here]
            back = frame.f_back
            given, twice = self._described(held)
            call = {"key": key, "file": self.at[0], "test": self.at[1], "nth": nth, "in": given,
                    "default": self._at_default(frame, code, held), "inner": [], "open": True}
            if twice:
                call["one"] = True
            if back is not None and _normcase(_abspath(back.f_code.co_filename)) in self.tests:
                call["direct"] = True
            if self.thread() != self.home:       # which of two comes first is another thing each time
                call["thread"] = True
            held = [(n, _hold(v)) for n, v in held if not _simple(v) and type(v) is not str]
            noted.append(call)                   # in the order in which they begin
            self._spend(key, begun)
        stack.append((id(frame), call, held))

    def _end(self, frame, value, error):
        stack = self.running.__dict__.get("stack") or []
        while stack and stack[-1][0] != id(frame):
            if not any(at == id(frame) for at, _, _ in stack):
                return                           # it began before the noting did
            stack.pop()
        if not stack:
            return
        _, call, held = stack.pop()
        if call is None:
            return
        begun = self.count()
        if error is UNKNOWN:
            call["raises"] = {"k": "?", "type": "error", "which": "?"}
        elif error is not None:
            call["raises"] = self.describe.of(error)
        else:
            call["gives"] = self.describe.of(value)
        # many functions change what they are given and give nothing back
        left, _ = self._described([(n, v) for n, v in ((n, get()) for n, get in held) if v is not None])
        was = dict(call["in"])
        same = lambda a, b: _dumps(a, sort_keys=True) == _dumps(b, sort_keys=True)
        call["leaves"] = [[n, now] for n, now in left if not same(was[n], now)]
        _dumps(call)                             # what cannot be written down is not noted
        self._spend(call["key"], begun)
        del call["key"], call["open"]

    def _most(self, key, noted):
        """How many calls of a function one test may have noted: fewer the more there are, and the longer they take, so that many tests come in."""
        took, more = self.took.get(key, 0), 1 if self.only is None else 2
        if self.spent >= SECONDS * more or took >= SHARE * more:
            return 0
        each = min(next((each for so_far, each in PER_TEST if noted < so_far), 0), 20 if took < SHARE / 3 else 4 if took < SHARE * 2 / 3 else 1)
        if self.only is None:
            return each
        there = self.only.get(key, {}).get(self.at)
        return 0 if there is None else max(each, there + 2)      # the version before may have called it more often in between

    def _spend(self, key, begun):
        took = self.count() - begun
        self.spent, self.took[key] = self.spent + took, self.took.get(key, 0) + took

    def _described(self, held):
        """The arguments, and whether a list or an object stands in more than one place of them (each place has its ``@``)."""
        self.describe.met, self.describe.twice = {}, 0
        try:
            return [[n, self.describe.of(v)] for n, v in held], self.describe.twice
        finally:
            self.describe.met = None

    def _at_default(self, frame, code, held):
        """The parameters nobody gave a value, as far as that can be told: they hold the very
        object the function keeps as their default."""
        func = self._function(frame, code)
        if func is None:
            return []
        names = code.co_varnames[:code.co_argcount]
        defaults = dict(zip(names[len(names) - len(func.__defaults__ or ()):], func.__defaults__ or ()))
        if func.__kwdefaults__ is not None:
            defaults.update((k, v) for k, v in dict.items(func.__kwdefaults__) if type(k) is str)
        rest = code.co_varnames[code.co_argcount + code.co_kwonlyargcount:][:bool(code.co_flags & 4) + bool(code.co_flags & 8)]
        return [n for n, v in held if n in defaults and v is defaults[n] or n in rest and not v]

    def _function(self, frame, code):
        want = self.of(code)
        found = want.get("function")
        found = found() if found else None
        if found is not None and found.__code__ is code:
            return found
        if want.get("nowhere") == id(code):
            return None
        at = _inside(frame.f_globals, want["name"])
        for _ in range(20):                      # what decorators put around it; a class of the project is not asked
            at = at.__func__ if type(at) is staticmethod or type(at) is classmethod else at.fget if type(at) is property else at
            if type(at) is types.FunctionType and at.__code__ is code:
                want["function"] = _ref(at)
                return at
            at = dict(self.describe.class_of(type(at)).parts(at)).get("__wrapped__") if at is not None else None
        want["nowhere"] = id(code)

    def told(self):
        calls = {key: [c for c in noted if "open" not in c] for key, noted in self.calls.items()}
        return {"calls": {key: noted for key, noted in calls.items() if noted}, "many": self.many, "kinds": self.kinds, "read": sorted(self.read), "lost": sorted(self.lost),
                "cut": self.spent >= SECONDS}
