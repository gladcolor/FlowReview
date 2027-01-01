"""Optional run recorder: observe one real run and write a run record.

THIS MODULE EXECUTES THE TARGET PROGRAM. It is the only part of the package
that does. It is never invoked by the extension or by the analysis/query CLI;
a person runs it deliberately, in the project's own environment::

    python flowreview_record.py --root . --entry run.py::main --out runs/a.json

It does not modify the program: no decorators, no injected logging. It watches
execution with ``sys.settrace`` and, when a statement finishes, summarizes the
variables that statement wrote. The result is a ``flowreview.run/1`` record
tied to the graph version of the code that actually ran.

Limits: only the main thread is traced; values are summarized (type, size,
short repr, digest), never copied; tracing slows tight Python loops. The one
exception to "never copied": an array that looks like an image also gets a
small preview (a PNG no larger than ``--preview-size`` on its long side), so a
reviewer can look at it. Previews live in the run record under ``previews``.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import platform
import re
import runpy
import shutil
import stat
import struct
import sys
import tempfile
import threading
import time
import traceback
import types
import zlib

from .analyzer import analyze, parse_entry
from .model import RUN_SCHEMA, FlowReviewError, now_iso, ordered_json, sha, sha_bytes
from .testrun import reach, sources

MAX_REPR = 240
MAX_ITEMS = 200000
# Past the capture limit every execution still gets a digest, so that a change in a later
# iteration shows. That work is bounded, by what is hashed and not by the clock, so that the
# same program gives the same evidence on any machine. Each output of each step has an
# allowance of its own: what one step spends does not decide how far another is covered.
# When it is spent, later executions have no digest and the evidence says it is incomplete.
# The allowance for a whole run is a guard against a program with very many such steps.
SERIES_ITEMS = 250000
SERIES_BYTES = 32 * 1024 * 1024
EVIDENCE_ITEMS = 5000000
EVIDENCE_BYTES = 512 * 1024 * 1024
MAX_BYTES = 512 * 1024 * 1024
PREVIEW_SIZE = 256                    # longest side of an image preview, in pixels
MAX_PREVIEW_BYTES = 24 * 1024 * 1024  # all previews of one run together (PNG bytes)
_ADDRESS = re.compile(r" at 0x[0-9A-Fa-f]+")
#: frames Python creates for comprehensions / lambdas (inlined from 3.12 on)
_INNER_SCOPES = frozenset({"<listcomp>", "<dictcomp>", "<setcomp>", "<genexpr>", "<lambda>"})


# ---------------------------------------------------------------------------
# value summaries
# ---------------------------------------------------------------------------

class _TooLarge(Exception):
    pass


# What a value digest starts with. The number is the format: text, bytes and the members of a
# set are fed with their length since 2, so that ['a;s:b'] and ['a', 'b'] are two values.
# Digests of different formats are never set against each other (runs.compare_observations).
DIGEST = "sha256/2:"


# A copy of the project in the temporary folder stands for the project (``--stands-for``): a path
# in it is told as the path it is a copy of, or every file name would be a difference.
_ALIAS = None


def _stand_for(folder, root):
    ways = [(way(folder), way(root)) for way in (lambda p: p.replace("\\", "\\\\"), str, lambda p: p.replace("\\", "/"))]
    pattern = re.compile("|".join("(%s)" % re.escape(a) for a, _ in ways), re.I if os.name == "nt" else 0)
    return lambda text: pattern.sub(lambda m: ways[m.lastindex - 1][1], text)


_PLAIN = frozenset({int, float, str, bool, type(None), complex, bytes, list, tuple, dict, set})


def _stand_in(value):
    """A mock of a test. It has whatever is asked for and counts the calls: looking at it as at a
    value would change what the test then asserts."""
    return any(c.__module__ == "unittest.mock" for c in type(value).__mro__)


def _dense(value):
    """A tensor of torch as the array it holds, by its own methods; anything else as it is."""
    if any(c.__name__ == "Tensor" and c.__module__.partition(".")[0] == "torch" for c in type(value).__mro__):
        try:
            if int(value.numel()) <= MAX_BYTES // 8:
                return value.detach().cpu().numpy()
        except Exception:                        # a type NumPy does not have, one that is not dense
            pass
    return value


def _members(value):
    """``[(name, value)]`` of what is made of named parts: a dataclass, a named tuple, a table
    with words as keys. Else None. Only what is kept in it is read: nothing is computed."""
    kind = type(value)
    if dataclasses.is_dataclass(kind):
        held = [(f.name, getattr(value, f.name, None)) for f in dataclasses.fields(kind)]
    elif isinstance(value, tuple) and isinstance(getattr(kind, "_fields", None), tuple):
        held = list(zip(kind._fields, value))
    elif kind is dict and value and all(type(k) is str for k in value):
        held = list(value.items())
    else:
        return None
    return held


def _feed(h, value, budget, depth=0):
    """Hash a value structurally; raises _TooLarge or TypeError when it cannot."""
    budget[0] -= 1
    if budget[0] < 0 or depth > 40:
        raise _TooLarge
    if type(value) not in _PLAIN:                # most items of a long list are: they cost nothing more
        if _stand_in(value):
            raise TypeError
        value = _dense(value)
    if value is None or isinstance(value, (bool, int, float, complex)):
        h.update(("%s:%r;" % (type(value).__name__, value)).encode())
    elif isinstance(value, str):
        _spend(budget, len(value))
        if _ALIAS is not None:
            value = _ALIAS(value)
        data = value.encode("utf-8", "surrogatepass")
        h.update(b"s%d:" % len(data) + data + b";")
    elif isinstance(value, (bytes, bytearray)):
        _spend(budget, len(value))
        tag = b"b" if isinstance(value, bytes) else b"ba"
        h.update(tag + b"%d:" % len(value) + bytes(value) + b";")
    elif isinstance(value, (list, tuple)):
        h.update(("%s[" % type(value).__name__).encode())
        for item in value:
            _feed(h, item, budget, depth + 1)
        h.update(b"]")
    elif isinstance(value, dict):
        h.update(b"{")
        try:
            items = sorted(value.items(), key=lambda kv: repr(kv[0]))
        except Exception:
            raise TypeError
        for key, item in items:
            _feed(h, key, budget, depth + 1)
            h.update(b"=")
            _feed(h, item, budget, depth + 1)
        h.update(b"}")
    elif isinstance(value, (set, frozenset)):
        # Each member by its own structural hash, in the order of those hashes: two members
        # that print alike are still two values, and a member that has no stable digest
        # (TypeError) leaves the whole set without one instead of standing in as its repr.
        members = []
        for item in value:
            one = hashlib.sha256()
            _feed(one, item, budget, depth + 1)
            members.append(one.digest())
        h.update(("%s(%d:" % (type(value).__name__, len(members))).encode())
        for digest in sorted(members):
            h.update(digest)
        h.update(b")")
    elif hasattr(value, "tobytes") and hasattr(value, "shape") and hasattr(value, "dtype"):
        nbytes = getattr(value, "nbytes", None)
        if nbytes is None or nbytes > MAX_BYTES:
            raise _TooLarge
        _spend(budget, nbytes)
        h.update(("nd:%s:%s:" % (value.dtype, tuple(value.shape))).encode())
        if getattr(value.dtype, "hasobject", False):     # the array holds only where they lie: another place in every run
            _feed(h, value.tolist(), budget, depth + 1)
        else:
            h.update(value.tobytes())
    elif dataclasses.is_dataclass(type(value)):
        held = _members(value)
        if set(getattr(value, "__dict__", ())) - {name for name, _ in held}:
            raise TypeError                      # it carries something its fields do not name
        h.update(("rec:%s(" % type(value).__qualname__).encode())
        for name, item in held:
            _feed(h, name, budget, depth + 1)
            _feed(h, item, budget, depth + 1)
        h.update(b")")
    else:
        raise TypeError


def _spend(budget, nbytes):
    """Count bytes against a budget that has a second number for them (``[items, bytes]``)."""
    if len(budget) > 1:
        budget[1] -= nbytes
        if budget[1] < 0:
            raise _TooLarge


def _short_repr(value):
    try:
        text = repr(value)
    except Exception:
        return "<unrepresentable %s>" % type(value).__name__
    text = _ADDRESS.sub("", text)
    if _ALIAS is not None:
        text = _ALIAS(text)
    text = " ".join(text.split())
    return text if len(text) <= MAX_REPR else text[:MAX_REPR - 1] + "…"


def _value_digest(value, budget=None):
    """Also used past the display limit, without repr, statistics or previews.

    ``budget`` is ``[items, bytes]`` still to spend; what this value costs is taken off it.
    """
    h = hashlib.sha256()
    if (hasattr(value, "columns") and hasattr(value, "shape") and hasattr(value, "to_csv")
            and not (hasattr(value, "dtype") and hasattr(value, "tobytes"))):
        import pandas  # the user's own environment already has it
        if budget is not None:
            budget[0] -= int(value.shape[0]) * max(1, int(value.shape[1]))
            if budget[0] < 0:
                raise _TooLarge
        # the rows say nothing of what the columns are called or what type they hold
        _feed(h, [repr(c) for c in value.columns] + [str(t) for t in value.dtypes],
              [2 * int(value.shape[1]) + 2])
        h.update(pandas.util.hash_pandas_object(value, index=True).values.tobytes())
    elif budget is None:
        _feed(h, value, [MAX_ITEMS])
    else:
        one = [min(MAX_ITEMS, budget[0]), budget[1]]   # no single value takes more than a shown one may
        try:
            _feed(h, value, one)
        finally:
            budget[0] -= min(MAX_ITEMS, budget[0]) - one[0]
            budget[1] = one[1]
    return DIGEST + h.hexdigest()[:32]


def summarize(value, parts=True):
    """A small, comparable description of a run-time value. Never raises."""
    try:
        tname = type(value).__name__
        mod = type(value).__module__
        out = {"type": tname if mod in ("builtins", "__main__") else "%s.%s" % (mod, tname)}
        if _stand_in(value):
            return dict(out, repr=_short_repr(value), digest=None, note="a stand-in of a test")
        value = _dense(value)
        if hasattr(value, "shape") and hasattr(value, "dtype") and hasattr(value, "tobytes"):
            out["shape"] = [int(x) for x in value.shape]
            out["dtype"] = str(value.dtype)
            size = int(getattr(value, "size", 0) or 0)
            if 0 < size <= 5_000_000 and getattr(value.dtype, "kind", "") in "iuf":
                try:
                    out["stats"] = {"min": float(value.min()), "max": float(value.max()),
                                    "mean": float(value.mean())}
                except Exception:
                    pass
            # one number is told as the number, whatever holds it
            out["repr"] = "%s array %s" % (out["dtype"], "x".join(str(s) for s in out["shape"])) if out["shape"] else _short_repr(value.item())
        elif hasattr(value, "columns") and hasattr(value, "shape") and hasattr(value, "to_csv"):
            out["shape"] = [int(x) for x in value.shape]
            out["columns"] = [str(c) for c in list(value.columns)[:30]]
            out["repr"] = "table %dx%d [%s]" % (out["shape"][0], out["shape"][1],
                                                ", ".join(out["columns"][:8]))
        else:
            out["repr"] = _short_repr(value)
            try:
                out["len"] = len(value)
            except Exception:
                pass
        try:
            out["digest"] = _value_digest(value)
        except _TooLarge:
            out["digest"] = None
            out["note"] = "too large to digest"
        except TypeError:
            out["digest"] = None
            out["note"] = "no stable digest for this type"
        except Exception:
            out["digest"] = None
            out["note"] = "digest failed"
        if parts:
            fields = _fields(value, out["repr"])
            if fields:
                out["fields"] = fields
        return out
    except Exception as exc:
        return {"type": type(value).__name__, "repr": "<summary failed: %s>" % exc, "digest": None}


#: how many parts of one value are told by name
PARTS = 40


def _fields(value, text):
    """``[{"name": …, …}]``: the parts of a record, each described as a value is, where its text
    does not say them all. A result with a name for every number is what a person asks about."""
    held = _members(value)
    if held is None:
        return None
    if type(value) is dict and "…" not in text and all(type(v) in (int, float, bool, str, type(None)) for _, v in held):
        return None
    out = []

    def walk(held, top, depth):
        for name, item in held:
            if len(out) >= PARTS:
                return
            inner = _members(item) if depth < 3 else None
            if inner:
                walk(inner, top + name + ".", depth + 1)
                continue
            told = summarize(item, parts=False)
            if type(item) in (int, float, bool, str, type(None)) and "…" not in told["repr"]:
                told = {"type": told["type"], "repr": told["repr"]}       # its text is all of it
            out.append(dict(told, name=top + name))
    walk(held, "", 0)
    return out


def _png(width, height, color_type, scanlines):
    """Encode 8-bit scanlines (each led by a zero filter byte) as a PNG file."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    head = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
            + chunk(b"IDAT", zlib.compress(scanlines, 6)) + chunk(b"IEND", b""))


def preview_png(value, max_side=PREVIEW_SIZE):
    """A small picture of an array that looks like an image, or None.

    Works on anything shaped like a NumPy array (``shape``, ``dtype``, slicing,
    ``tobytes``) through the array's own methods, so this package still imports
    nothing but the standard library. Rows and columns are skipped, not
    averaged; values that are not already 8-bit are stretched from their
    smallest to their largest value, and the returned ``note`` says so.
    Channel order is kept as it is (OpenCV images are blue-green-red).
    Never raises.
    """
    try:
        shape = tuple(int(x) for x in value.shape)
        if len(shape) == 3 and shape[2] == 1:
            value = value[:, :, 0]
            shape = shape[:2]
        if len(shape) == 2:
            channels = 1
        elif len(shape) == 3 and shape[2] in (3, 4):
            channels = shape[2]
        else:
            return None
        height, width = shape[0], shape[1]
        kind = getattr(value.dtype, "kind", "")
        if height < 8 or width < 8 or kind not in "biuf":
            return None
        step = max(1, -(-max(height, width) // int(max_side)))
        small = value[::step, ::step]
        note = ""
        if kind == "b":
            small = small.astype("uint8") * 255
            note = "mask: white is True"
        elif str(value.dtype) != "uint8":
            if kind == "f":
                bad = small != small                      # NaN
                if bool(bad.any()):
                    good = small[~bad]
                    small = small.copy()
                    small[bad] = good.min() if good.size else 0
                    note = "NaN shown as the smallest value; "
            lo, hi = float(small.min()), float(small.max())
            if hi > lo:
                small = ((small - lo) * (255.0 / (hi - lo))).astype("uint8")
            else:
                small = (small * 0).astype("uint8")
            note += "brightness stretched from %.6g (black) to %.6g (white)" % (lo, hi)
        rows, cols = int(small.shape[0]), int(small.shape[1])
        raw = small.tobytes()
        stride = cols * channels
        if len(raw) != rows * stride:
            return None
        lines = b"".join(b"\x00" + raw[i * stride:(i + 1) * stride] for i in range(rows))
        return {"png": _png(cols, rows, {1: 0, 3: 2, 4: 6}[channels], lines),
                "w": cols, "h": rows, "channels": channels, "every": step, "note": note}
    except Exception:
        return None


def file_summary(path):
    try:
        h = hashlib.sha256()
        size = 0
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
                size += len(chunk)
        return {"path": path.replace("\\", "/"), "bytes": size,
                "digest": "sha256:" + h.hexdigest()[:32]}
    except OSError as exc:
        return {"path": path.replace("\\", "/"), "missing": True, "error": str(exc)}


# ---------------------------------------------------------------------------
# tracing
# ---------------------------------------------------------------------------

def _norm(path):
    return os.path.normcase(os.path.realpath(path))


_MISSING = object()


class _OutputSeries:
    """One streaming hash per output, in completion order (including recursive calls)."""
    def __init__(self):
        self.hash = hashlib.sha256()
        self.seen = self.count = 0
        self.first = None
        self.left = [SERIES_ITEMS, SERIES_BYTES]   # for digests past the capture limit
        self.spent = False

    GAP = "?" * (len(DIGEST) + 32)   # stands for an execution without a digest, as wide as a digest

    def add(self, digest):
        if not self.seen:
            self.first = digest
        self.seen += 1
        # fixed-width: the prefix + 32 hex digits, or the gap. With the gaps in it the chain
        # still tells two runs apart where both have digests, though it cannot say they agree.
        self.hash.update((digest or self.GAP).encode("ascii"))
        if digest:
            self.count += 1

    def evidence(self, executions, spent=False):
        missing = executions - self.count
        out = {"firstDigest": self.first, "count": self.count, "missing": missing,
               "digest": DIGEST + self.hash.hexdigest() if self.count else None}
        if missing:
            out["note"] = "%d of %d executions had no value digest" % (missing, executions)
            if spent or self.spent:
                out["note"] += ": the allowance for digests past the capture limit was spent"
        return out


class Tracer:
    def __init__(self, root, snapshot, max_captures=3, preview_size=PREVIEW_SIZE):
        self.root = os.path.abspath(root)
        self.snapshot = snapshot
        self.max_captures = max_captures
        self.preview_size = int(preview_size or 0)   # 0: no image previews
        self.previews = {}      # key -> base64 PNG; identical pictures are kept once
        self.preview_bytes = 0
        self.previews_skipped = 0
        self.nodes = {n["id"]: n for n in snapshot["nodes"]}
        self.line_map = {}      # normalized abs file -> {line: node id}
        self.roots = {}         # (normalized abs file, first line) -> flow root id
        self.files = []
        self.obs = {}
        self._series = {}
        self._evidence = [EVIDENCE_ITEMS, EVIDENCE_BYTES]   # what is left for digests past the capture limit
        self.seq = 0
        self._frames = {}
        self._build_maps()

    def _build_maps(self):
        by_file = {}
        for node in self.snapshot["nodes"]:
            if node["kind"] in ("group",):
                continue
            src = node["source"][0]
            by_file.setdefault(src["file"], []).append(node)
        for rel, nodes in by_file.items():
            full = _norm(os.path.join(self.root, rel.replace("/", os.sep)))
            table = {}

            def span(n):
                return n["source"][0]["endLine"] - n["source"][0]["line"]

            # flow roots first, then widest spans first, so inner (narrower) nodes win each line
            ordered = sorted((n for n in nodes if n["kind"] == "entry"), key=lambda n: -span(n)) + \
                sorted((n for n in nodes if n["kind"] != "entry"), key=lambda n: -span(n))
            for node in ordered:
                src = node["source"][0]
                if node["kind"] == "arm" and not node.get("condition") and "except" not in node["label"]:
                    continue        # an arm without its own header line owns no code
                for line in range(src["line"], src["endLine"] + 1):
                    table[line] = node["id"]
            self.line_map[full] = table
            self.files.append(rel)
        for flow in self.snapshot["flows"]:
            full = _norm(os.path.join(self.root, flow["file"].replace("/", os.sep)))
            if flow["kind"] == "script":
                self.roots[(full, "<module>")] = flow["root"]
                continue
            # co_firstlineno is the first decorator line or the def line, depending on version
            for line in range(flow["line"], flow["line"] + 3 * len(flow["decorators"]) + 1):
                self.roots.setdefault((full, line), flow["root"])

    # -- observations --------------------------------------------------------
    def _observation(self, nid, function=False):
        obs = self.obs.get(nid)
        if obs is None:
            self.seq += 1
            obs = {"node": nid, "status": "ok", "count": 0, "firstSeq": self.seq,
                   "doneSeq": None, "durationMs": 0.0, "outputs": {}}
            self.obs[nid] = obs
            node = self.nodes[nid]
            if node["kind"] == "entry":
                # An entry's static writes are its parameters. Only functions return a value.
                names = ["<return>"] if function else []
            else:
                names = list(node.get("writes") or []) + list(node.get("mutates") or [])
                if node["kind"] == "return":
                    names.append("<return>")
            self._series[nid] = {name: _OutputSeries() for name in dict.fromkeys(names)}
        return obs

    def _done(self, obs):
        """Stamp when this node's first outputs became available."""
        if obs["doneSeq"] is None:
            self.seq += 1
            obs["doneSeq"] = self.seq

    def _summary(self, value):
        """Summarize a value; an array that looks like an image also gets a preview."""
        out = summarize(value)
        if not self.preview_size or "shape" not in out or "dtype" not in out:
            return out
        if self.preview_bytes >= MAX_PREVIEW_BYTES:
            self.previews_skipped += 1
            return out
        pic = preview_png(_dense(value), self.preview_size)
        if pic is None:
            return out
        key = "p_" + hashlib.sha256(pic["png"]).hexdigest()[:16]
        if key not in self.previews:
            self.previews[key] = base64.b64encode(pic["png"]).decode("ascii")
            self.preview_bytes += len(pic["png"])
        out["preview"] = {"key": key, "w": pic["w"], "h": pic["h"], "channels": pic["channels"],
                          "every": pic["every"], "note": pic["note"]}
        return out

    def _capture(self, obs, frame, return_value=_MISSING):
        series = self._series[obs["node"]]
        if obs["count"] > self.max_captures:
            obs["outputsTruncated"] = True
        if not series:
            return
        scope = None if len(series) == 1 and "<return>" in series else frame.f_locals
        for name, history in series.items():
            if name == "<return>":
                value = return_value
            elif name.startswith("self."):
                try:
                    value = getattr(scope.get("self"), name[5:], _MISSING)
                except Exception:
                    value = _MISSING
            else:
                value = scope.get(name, _MISSING)
                if value is _MISSING and frame.f_code.co_name == "<module>":
                    value = frame.f_globals.get(name, _MISSING)
            if value is _MISSING:
                digest = None
            elif history.seen < self.max_captures:
                target = obs["outputs"] if not history.seen else obs.setdefault("lastOutputs", {})
                target[name] = self._summary(value)
                digest = target[name]["digest"]
                if history.seen:
                    # which execution this one is of: two runs with different limits keep
                    # different ones, and those cannot be set side by side
                    target[name]["execution"] = history.seen + 1
            elif history.spent or self._evidence[0] <= 0 or self._evidence[1] <= 0:
                digest = None   # spent: from here on the evidence is incomplete, and says so
            else:
                had = list(history.left)
                try:
                    digest = _value_digest(value, history.left)
                except Exception:
                    digest = None
                self._evidence[0] -= had[0] - history.left[0]
                self._evidence[1] -= had[1] - history.left[1]
                history.spent = history.left[0] <= 0 or history.left[1] <= 0
            history.add(digest)

    def _finish(self, state, frame, return_value=_MISSING):
        nid = state["node"]
        if nid is None:
            return
        obs = self.obs[nid]
        obs["durationMs"] += (time.perf_counter() - state["started"]) * 1000.0
        self._capture(obs, frame, return_value)
        self._done(obs)
        state["node"] = None

    def _start(self, state, nid):
        obs = self._observation(nid)
        obs["count"] += 1
        state["node"] = nid
        state["started"] = time.perf_counter()

    # -- trace functions -----------------------------------------------------
    def global_trace(self, frame, event, arg):
        if event != "call":
            return None
        code = frame.f_code
        if code.co_name in _INNER_SCOPES:
            return None     # part of the statement that contains it, not a step of its own
        full = _norm(code.co_filename)
        table = self.line_map.get(full)
        if table is None:
            return None
        key = (full, "<module>") if code.co_name == "<module>" else (full, code.co_firstlineno)
        root = self.roots.get(key)
        state = {"table": table, "node": None, "started": 0.0, "root": root,
                 "entered": time.perf_counter(), "pending": None}
        if root is not None:
            self._observation(root, function=code.co_name != "<module>")["count"] += 1
        self._frames[frame] = state
        return self.local_trace

    def local_trace(self, frame, event, arg):
        state = self._frames.get(frame)
        if state is None:
            return None
        if event == "line":
            state["pending"] = None
            nid = state["table"].get(frame.f_lineno)
            if nid is not None and self.nodes[nid]["kind"] == "entry":
                nid = None                     # a def line / docstring: no step of its own
            if nid != state["node"]:
                self._finish(state, frame)
                if nid is not None:
                    self._start(state, nid)
        elif event == "exception":
            state["pending"] = arg
        elif event == "return":
            failed = state["pending"] is not None and arg is None
            if failed and state["node"] is not None:
                exc = state["pending"]
                obs = self.obs[state["node"]]
                obs["status"] = "failed"
                obs["error"] = "%s: %s" % (getattr(exc[0], "__name__", exc[0]), exc[1])
            value = _MISSING if failed else arg
            self._finish(state, frame, value)
            root = state["root"]
            if root is not None:
                obs = self.obs[root]
                obs["durationMs"] += (time.perf_counter() - state["entered"]) * 1000.0
                if failed:
                    obs["status"] = "failed"
                    exc = state["pending"]
                    obs.setdefault("error", "%s: %s" % (getattr(exc[0], "__name__", exc[0]), exc[1]))
                self._capture(obs, frame, value)
                self._done(obs)
            self._frames.pop(frame, None)
        return self.local_trace

    def observations(self):
        """What was seen of each node, in the order it was first seen.

        An arm or a group is reached exactly when a member is. One that owns no line has no
        observation of its own and gets one worked out from its members (``derived``). An arm
        that has a header line (``elif …:``, ``except …:``, a guarded ``case``) does have one,
        and it says only that the line ran: Python runs it to test the condition or to match
        the exception, whether or not the arm is then entered. So how often the header ran is
        kept as ``tested``, and ``count`` is how often its body ran: the largest count among
        its members, 0 when none of them ran (``runs.observed_nodes`` leaves a 0 out). An arm
        with no member in the graph (``elif x: pass``) keeps the count of its header: nothing
        else is known of it.
        """
        settled = {}

        def settle(nid):
            # members first: an arm whose members are groups is reached through them
            if nid in settled:
                return settled[nid]
            settled[nid] = None      # a graph is a tree; this is for one that is not
            node = self.nodes[nid]
            members = [m for m in node.get("children") or () if m in self.nodes]
            ran = [k for k in (settle(m) for m in members) if k is not None and k["count"]]
            obs = self.obs.get(nid)
            if node["kind"] == "arm" and obs is not None:
                obs["tested"] = obs["count"]
                if members:
                    obs["count"] = max(k["count"] for k in ran) if ran else 0
            elif node["kind"] in ("arm", "group") and obs is None and ran:
                obs = self.obs[nid] = {
                    "node": nid, "status": "ok", "derived": True,
                    "count": max(k["count"] for k in ran),
                    "firstSeq": min(k["firstSeq"] for k in ran),
                    "doneSeq": max((k["doneSeq"] or k["firstSeq"]) for k in ran),
                    "durationMs": sum(k["durationMs"] for k in ran), "outputs": {}}
            settled[nid] = obs
            return obs

        for node in self.snapshot["nodes"]:
            settle(node["id"])
        # Keep the observations for display, but never promote a line event
        # shared with a test into evidence of entry, even without a snapshot.
        from .runs import unproven_nodes
        uncertain = unproven_nodes({k: v for k, v in self.obs.items() if v["count"]}, self.nodes)
        for nid, count in uncertain.items():
            if nid not in self.obs:
                continue
            self.obs[nid]["unproven"] = True
            if self.nodes[nid]["kind"] == "arm":
                self.obs[nid].setdefault("tested", count)
        out = sorted(self.obs.values(), key=lambda o: (o["firstSeq"], bool(o.get("derived")) is False))
        for obs in out:
            obs["durationMs"] = round(obs["durationMs"], 3)
            spent = self._evidence[0] <= 0 or self._evidence[1] <= 0
            # what a header wrote was looked at each time the header ran
            obs["outputEvidence"] = {name: history.evidence(obs.get("tested", obs["count"]), spent)
                                     for name, history in self._series.get(obs["node"], {}).items()}
        return out


# ---------------------------------------------------------------------------
# running
# ---------------------------------------------------------------------------

class _FreshLoader(importlib.machinery.SourceFileLoader):
    """Compiles the source it is given, every time, and looks at no ``__pycache__``."""

    def get_code(self, fullname):
        path = self.get_filename(fullname)
        return self.source_to_code(self.get_data(path), path)


class _FreshFinder(object):
    """While a run is recorded, the project's own modules are compiled from their source.

    Bytecode left in ``__pycache__`` is taken for the source when the file has the size and
    the time it had: after an edit that keeps both (a file put back from an archive, a tool
    that keeps times) the record would name the new text and hold what the old code did.
    Libraries are left to the usual machinery: compiling those every time costs seconds.
    """

    def __init__(self, root):
        self.root = _norm(root) + os.sep

    def find_spec(self, name, path=None, target=None):
        try:
            spec = importlib.machinery.PathFinder.find_spec(name, path, target)
        except Exception:
            return None
        loader = getattr(spec, "loader", None)
        if type(loader) is not importlib.machinery.SourceFileLoader or not spec.origin:
            return None
        origin = _norm(spec.origin)
        if not origin.startswith(self.root) or (os.sep + "site-packages" + os.sep) in origin:
            return None
        spec.loader = _FreshLoader(loader.name, loader.path)
        return spec


def _same_json(back, value):
    """Whether ``back``, read from JSON, is the value that was written: same types all the way down."""
    if isinstance(value, dict):
        return (type(value) is dict and isinstance(back, dict) and len(back) == len(value)
                and all(isinstance(k, str) and k in back and _same_json(back[k], v) for k, v in value.items()))
    if type(value) is list:
        return isinstance(back, list) and len(back) == len(value) and all(
            _same_json(b, v) for b, v in zip(back, value))
    if value is None or type(value) is bool:
        return back is value
    if type(value) in (int, float, str):
        return type(back) is type(value) and (back == value or (back != back and value != value))
    return False        # a tuple, a subclass, anything JSON has no word for


def _load_function(root, relpath, qualname):
    path = os.path.join(root, relpath.replace("/", os.sep))
    name = "_flowreview_target_" + sha(relpath, 8)
    parts = relpath[:-3].split("/")
    dotted = ".".join(parts)
    module = None
    if all(p.isidentifier() for p in parts):
        try:
            spec = importlib.util.find_spec(dotted)
        except ModuleNotFoundError as exc:
            # A name shadowed by a non-package can still be loaded by
            # filename. A missing dependency of a parent package cannot.
            if exc.name != dotted:
                raise
            spec = None
        except ValueError:
            if dotted not in sys.modules or getattr(sys.modules[dotted], "__spec__", None) is not None:
                raise
            spec = None
        # A failure while executing the module is the run's result.
        # Retrying under the file's synthetic name could repeat writes.
        if spec is not None and _norm(spec.origin or "") == _norm(path):
            module = importlib.import_module(dotted)
    if module is None or _norm(getattr(module, "__file__", "") or "") != _norm(path):
        spec = importlib.util.spec_from_file_location(name, path, loader=_FreshLoader(name, path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    obj = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return obj


def _test_files(project):
    """Where a test puts its temporary files: the same place each time, or their names would differ, and another one
    for each project, since two can be recorded at once and each begins by emptying its own."""
    return os.path.join(tempfile.gettempdir(), "flowreview-tests-" + sha(os.path.normcase(os.path.realpath(project)), 8))


class _Names:
    """Names for temporary files, the same in every run: a path is part of what is recorded.
    Where a name is taken, `tempfile` asks for the next one."""

    def __init__(self):
        self.last = 0

    def __iter__(self):
        return self

    def __next__(self):
        self.last += 1
        return "run%05d" % self.last


def _steady(names=("numpy", "torch")):
    """The same random numbers each time, as far as they come from the usual generators."""
    import random
    random.seed(0)
    tempfile._name_sequence = _Names()
    if "numpy" in names and "numpy" in sys.modules:
        sys.modules["numpy"].random.seed(0)
    if "torch" in names and "torch" in sys.modules:
        sys.modules["torch"].manual_seed(0)


def _run_test(root, relpath, qualname, how, tracer, files):
    """Run one test of the project the way its tests are run, and watch it and what is set up for
    it, with its temporary files in ``files``. Returns what kept it from passing, or None."""
    def on():
        _steady()
        sys.settrace(tracer.global_trace)

    if how == "call":
        test = _load_function(root, relpath, qualname)
        on()
        try:
            test()
        finally:
            sys.settrace(None)
        return None
    if how == "unittest":
        import unittest
        group, _, name = qualname.rpartition(".")
        case = _load_function(root, relpath, group)(name)
        told = unittest.TestResult()
        on()
        try:
            unittest.TestSuite([case]).run(told)
        finally:
            sys.settrace(None)
        for _, text in told.errors + told.failures:
            return text.strip().splitlines()[-1]
        return "the test was skipped: %s" % told.skipped[0][1] if told.skipped else None
    import pytest
    told = {"ran": False, "why": None}

    class Watch:
        @pytest.hookimpl(hookwrapper=True, tryfirst=True)
        def pytest_runtest_setup(self, item):
            on()
            yield
            sys.settrace(None)

        @pytest.hookimpl(hookwrapper=True, tryfirst=True)
        def pytest_runtest_call(self, item):
            told["ran"] = True
            sys.settrace(tracer.global_trace)
            yield
            sys.settrace(None)

        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_makereport(self, item, call):
            report = (yield).get_result()
            if report.outcome != "passed" and told["why"] is None and call.excinfo is not None:
                said = "%s: %s" % (call.excinfo.typename, call.excinfo.value)
                told["why"] = said if report.outcome == "failed" else "the test was skipped: %s" % call.excinfo.value

    args = [relpath + "::" + qualname.replace(".", "::"), "-q", "--tb=line", "-p", "no:cacheprovider", "--basetemp", os.path.join(files, "pytest")] \
        + (["-n0"] if importlib.util.find_spec("xdist") else []) + (["--no-cov"] if importlib.util.find_spec("pytest_cov") else [])
    code = int(pytest.main(args, plugins=[Watch()]))
    return told["why"] or (None if told["ran"] else "pytest did not run it (it ended with %d; what it printed says why)" % code)


def _environment(snapshot):
    env = {"python": platform.python_version(), "implementation": platform.python_implementation(),
           "platform": platform.platform()}
    libs = set()
    for node in snapshot["nodes"]:
        for call in node["calls"]:
            if call.get("resolution") == "external" and call.get("library") and not call.get("stdlib"):
                libs.add(call["library"])
    packages = {}
    try:
        from importlib import metadata
    except ImportError:
        metadata = None
    for lib in sorted(libs):
        mod = sys.modules.get(lib)
        version = getattr(mod, "__version__", None) if mod is not None else None
        if version is None and metadata is not None:
            try:
                version = metadata.version(lib)
            except Exception:
                version = None
        if version is not None:
            packages[lib] = str(version)
    if packages:
        env["packages"] = packages
    return env


class FileWatch:
    """Which files a run opened and which folders it listed, heard through the interpreter's
    audit events.

    It hears what Python opens in this process: ``open``, ``os.open`` and what the standard
    library does through them (``csv``, ``json``, ``pathlib``). Not what a library does in
    native code, and not what another process does. So the lists are a lower bound: a file
    named here was opened; one that is not named may have been.

    An open for writing is only an attempt. A file counts as written when it is not, at the
    end of the run, what it was when it was first opened for writing (size and time): an
    open that failed, or one that wrote nothing, leaves it out. How each file was left is
    kept (``state``), so that later a file can be told from one somebody changed since;
    and how a file that was only read looked when it was read, so that two runs that read
    different data are not taken to have been started the same way.

    "Written" also holds a file the run read that is, when the run ends, not what it was
    when it was first read (another size or time, gone, or there where it was not), though
    it was never opened for writing: the file saved by writing another one and renaming it
    over the old. Nothing heard says who changed it; a file that changes while a run reads
    it is put down to that run, and is not kept as something the run read and left alone.

    A file that was looked for and was not there, and still is not when the run ends, is
    named under ``absent``: the run would read it if it appeared. Only regular files are
    named anywhere, and nothing under the review store: that is the tool's own.

    The project's own Python source that the run loaded is kept apart (``code``), where it
    is not a file of the run's graph: the graph's content digest does not cover it, and an
    edit to it changes what the run does all the same. It is heard as an open of a ``.py``
    file under the project, and read off ``sys.modules`` when the entry has returned (a
    module that was loaded before is run without being opened).

    A folder the run listed (``os.listdir``, ``os.scandir``, and so ``glob``, ``os.walk``,
    ``pathlib``) is kept by the names it held when it was first listed (``listed``): a run
    over ``captures/*.txt`` reads another file once one is added, and no open of an earlier
    run says so. The names the run itself made or took away are named beside it and left out
    of what is kept, so that the folder is what it was the moment the run ends. A listing
    the import machinery makes to find a module is not the program's and is not kept.
    """

    CODE = (".py", ".pyc", ".pyd", ".pyi", ".so")  # read to be run, not as data
    LIMIT = 200
    HASH_BYTES = 1024 * 1024       # a file up to this size gets a digest
    HASH_BUDGET = 16 * 1024 * 1024  # in all, for one run
    FOLDERS = 100                  # folders whose names are kept
    FOLDER_NAMES = 5000            # a folder with more names is counted, not kept
    LISTINGS = ("os.listdir", "os.scandir")
    FINDERS = ("importlib", "_frozen_importlib", "_frozen_importlib_external", "zipimport")
    NOTE = "what Python opened in this process; native code and other processes are not heard"

    def __init__(self):
        self.on = False
        self.installed = False
        self.read, self.written = {}, {}
        self.listed, self.unlisted = {}, set()
        self.renamed, self.added = {}, {}
        self.modules = []
        self.root = None
        self.stores = ()
        self._listing = None    # the thread that is listing a folder for the watch itself

    def start(self, root=None, store=None):
        """Listen from here on. ``store`` is the review store, when it is not ``<root>/.flowreview``."""
        if not self.installed and hasattr(sys, "addaudithook"):
            sys.addaudithook(self._hook)   # cannot be taken out again: it listens only while ``on``
            self.installed = True
        self.read, self.written = {}, {}
        self.listed, self.unlisted = {}, set()
        self.renamed, self.added = {}, {}
        self.modules = []
        self.root = os.path.abspath(root) if root else None   # no folder is kept without it
        self.stores = store_dirs(root, store) if root else ()
        self.on = self.installed

    def stop(self):
        """Stop listening, and note which source files the modules loaded by now come from."""
        self.on = False
        try:
            for module in list(sys.modules.values()):
                try:
                    # not `module.__file__`: a module that is loaded on first use would be
                    # loaded by the asking
                    namespace = types.ModuleType.__dict__["__dict__"].__get__(module)
                    path = namespace.get("__file__")
                except Exception:
                    continue
                if type(path) is str and "\x00" not in path and path.lower().endswith((".py", ".pyc")):
                    self.modules.append(os.path.abspath(path))
        except Exception:   # nor is this what makes a run fail
            pass

    def _hook(self, event, args):
        if not self.on:
            return
        if event in self.LISTINGS:
            try:
                self._heard_listing(args, sys._getframe(1))
            except Exception:   # listening must never be what makes the run fail
                pass
            return
        if event in ("os.rename", "os.remove", "os.mkdir", "os.rmdir"):
            # Only a change we heard belongs to the run. Somebody else can add a file
            # between the first listing and the end of the call.
            try:
                for name in args[:2 if event == "os.rename" else 1]:
                    path = os.path.abspath(os.fsdecode(name))
                    key = os.path.normcase(path)
                    if key not in self.renamed:
                        self.renamed[key] = os.path.exists(path)
            except Exception:
                pass
            return
        if event != "open":
            return
        try:
            path, mode, flags = (tuple(args) + (None, None, None))[:3]
            if path is None or isinstance(path, int):
                return
            path = os.path.abspath(os.fsdecode(path))
            if isinstance(mode, str):
                write = any(c in mode for c in "wax+")
            else:
                write = isinstance(flags, int) and bool(
                    flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC))
            heard = self.written if write else self.read
            key = os.path.normcase(path)   # one file, however its name was typed
            if key not in heard:
                heard[key] = (path, self._look(path))   # as it is before this open
            # An update handle can read without ever changing the file.
            if write and ((isinstance(mode, str) and mode.startswith("r") and "+" in mode)
                          or (mode is None and flags & os.O_RDWR and not flags & os.O_TRUNC)):
                self.read.setdefault(key, heard[key])
        except Exception:   # listening must never be what makes the run fail
            pass

    def _heard_listing(self, args, caller):
        """Keep the names of a folder in the project, as they are before its first listing."""
        if self.root is None or self._listing == threading.get_ident():
            return   # the watch's own look at the folder, below
        if (caller.f_globals.get("__name__") or "").split(".")[0] in self.FINDERS:
            return   # looking for a module, or for an installed distribution
        path = args[0] if args else None
        if isinstance(path, int):
            return   # a folder that is open already, by its number: which one is not said
        path = os.path.abspath(os.fsdecode(path)) if path is not None else os.getcwd()
        key = os.path.normcase(path)
        if key in self.listed or key in self.unlisted:
            return
        root = os.path.normcase(self.root)
        if not (key == root or key.startswith(root + os.sep)) or in_store(path, self.stores) \
                or not own_code(os.path.join(path, "x"), self.root):
            return
        if len(self.listed) >= self.FOLDERS:
            self.unlisted.add(key)
            return
        self._listing = threading.get_ident()   # listing it here is heard here
        try:
            names = os.listdir(path)
        except OSError:
            return   # not there, or not a folder: the program lists nothing either
        finally:
            self._listing = None
        self.listed[key] = (path, names if len(names) <= self.FOLDER_NAMES else len(names))

    @staticmethod
    def _look(path):
        """(size, time) of a file, None when it is not there, False when what is there is
        not a regular file (a folder, a device): that is not something a run reads or writes
        as a file, and its size and time say nothing of its content."""
        try:
            info = os.stat(path)
        except OSError:
            return None
        if not stat.S_ISREG(info.st_mode):
            return False
        return (info.st_size, info.st_mtime_ns)

    def summary(self, root, graph_files=()):
        """What was heard: files inside the project by their path in it; of those outside, the
        ones written and how many were read. A record is kept and passed on, so a file outside
        is named from the temp folder, the home folder or the project (``../out/x``) and by
        its full path only where none of these leads to it (another drive).

        The lists of names are cut where the states are (``2 * LIMIT``), so that a read that
        has a state has its name on record. ``more`` counts the names past the cut and
        ``moreRead`` the reads among them; ``unwatched`` counts the files in the project that
        the run read, or looked for in vain, and did not change, of which the record keeps
        neither a state nor that they were absent: nothing can be said of them later.

        ``graph_files`` are the files of the run's graph (paths in the project): code among
        them is covered by the graph's content digest and is not listed under ``code``.
        """
        root = os.path.abspath(root)
        stores = self.stores or store_dirs(root)
        bases = ((os.path.abspath(tempfile.gettempdir()), "<temp>"), (os.path.expanduser("~"), "~"))
        cut = 2 * self.LIMIT

        def under(path, base):
            try:
                rel = os.path.relpath(path, base)
            except ValueError:   # another drive
                return None
            return None if rel == os.pardir or rel.startswith(os.pardir + os.sep) else rel.replace(os.sep, "/")

        def place(path):
            rel = under(path, root)
            if rel is not None:
                return rel, True
            for base, name in bases:
                rel = under(path, base)
                if rel is not None:
                    return name + "/" + rel, False
            try:
                return os.path.relpath(path, root).replace(os.sep, "/"), False
            except ValueError:   # another drive
                return path.replace(os.sep, "/"), False

        budget = [self.HASH_BUDGET]

        def digest(path, size):
            if size > self.HASH_BYTES or size > budget[0]:
                return None
            budget[0] -= size
            h = hashlib.sha1()
            try:
                with open(path, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 16), b""):
                        h.update(chunk)
            except OSError:
                return None
            return h.hexdigest()[:16]

        read, written, outside, read_outside, state = [], [], [], 0, {}
        absent, unwatched = [], 0
        changed = set()
        watched = set()   # the reads that were given a state of their own
        # code first: it is small, and whether a result still speaks for the program rests on it
        loaded = {os.path.normcase(path): (path, None) for path in self.modules}
        for key, (path, before) in self.read.items():
            if before and (path.lower().endswith(".py") or key in loaded):
                loaded[key] = (path, before)   # as it was when it was opened
        on_graph = {os.path.normcase(os.path.join(root, rel.replace("/", os.sep))) for rel in graph_files}
        code, more_code = {}, 0
        for key in sorted(loaded):
            path, before = loaded[key]
            if key in on_graph or in_store(path, stores) or not own_code(path, root):
                continue
            name, inside = place(path)
            now = self._look(path)
            before = before or now   # one that was not heard is looked at now
            if not inside or not before:
                continue
            if len(code) >= cut:
                more_code += 1
                continue
            # its content only if nothing has touched it since it was loaded
            code[name] = [before[0], before[1], digest(path, before[0]) if now == before else None]
        for key, (path, before) in self.written.items():
            if in_store(path, stores):
                continue
            after = self._look(path)
            if after == before or before is False or after is False:
                continue   # opened for writing and left as it was, or the open failed
            changed.add(key)
            name, inside = place(path)
            (written if inside else outside).append(name)
            if inside and after is not None and len(state) < cut:
                state[name] = [after[0], after[1], digest(path, after[0])]   # as this run left it
        for key, (path, before) in self.read.items():
            if before is False or path.lower().endswith(self.CODE) or in_store(path, stores):
                continue
            name, inside = place(path)
            after = self._look(path)
            if after is False:
                continue
            if not inside:
                # of what is outside only a count is kept; what was not there was not read
                if before is not None or after is not None:
                    read_outside += 1
                continue
            if key in changed:
                if before is not None:
                    read.append(name)   # read, and written through an open of its own
                continue
            if before is None and after is None:
                absent.append(name)
                continue
            if after != before:
                # not what it was when it was first read, and no open for writing was heard
                changed.add(key)
                written.append(name)
                if after is not None and len(state) < cut:
                    state[name] = [after[0], after[1], digest(path, after[0])]
                continue
            read.append(name)
            if len(state) >= cut:
                unwatched += 1
                continue
            state[name] = [before[0], before[1], digest(path, before[0])]   # as it was when it was read
            watched.add(name)
        absent.sort()
        unwatched += max(0, len(absent) - self.LIMIT)
        # A state is kept for a name that is on record. Names that have no state (a file the
        # run read, wrote and removed) can push one that has past the cut: of that file
        # nothing could be said later, and it is counted with those that are not watched.
        named = set(read[:cut]) | set(written[:cut])
        for name in [n for n in state if n not in named]:
            del state[name]
            if name in watched:
                unwatched += 1
        out = {"read": read[:cut], "written": written[:cut], "absent": absent[:self.LIMIT],
               "outside": {"read": read_outside, "written": outside[:self.LIMIT]},
               "state": state, "note": self.NOTE}
        more = max(0, len(read) - cut) + max(0, len(written) - cut) + max(0, len(outside) - self.LIMIT)
        if more:
            out["more"] = more
        if len(read) > cut:
            out["moreRead"] = len(read) - cut
        if unwatched:
            out["unwatched"] = unwatched
        if code:
            out["code"] = code
        if more_code:
            out["moreCode"] = more_code
        listed = {}
        for key, (path, names) in self.listed.items():
            name = place(path)[0]
            if isinstance(names, int):
                listed[name] = {"names": names}
                continue
            try:
                now = set(os.listdir(path))
            except OSError:
                listed[name] = {"names": len(names)}   # gone since: nothing to compare it with
                continue
            before = set(names)
            wrote, added = [], []
            for n in before | now:
                full = os.path.normcase(os.path.join(path, n))
                if full in changed or (full in self.renamed and (n in now) != (n in before)):
                    wrote.append(n)
                    # Only new names can extend a scenario's exclusions. An old file
                    # overwritten on a later run still belongs to the original listing.
                    if n in now and (n not in before or self.renamed.get(full) is False
                                     or full in self.written and self.written[full][1] is None):
                        added.append(n)
            wrote.sort()
            if len(wrote) > self.FOLDER_NAMES:
                listed[name] = {"names": len(names)}
                continue
            listed[name] = dict(folder_state(path, wrote, stores, names), wrote=wrote)
            if added:
                self.added[name] = added
        if listed:
            out["listed"] = listed
        if self.unlisted:
            out["moreListed"] = len(self.unlisted)
        return out


def store_dirs(root, store=None):
    """The folders that are the review store of a project: ``<root>/.flowreview`` always, and
    the one given with ``--store`` when that is another. As the file system tells folders apart."""
    found = [os.path.join(os.path.abspath(root), ".flowreview")]
    if store:
        found.append(os.path.abspath(store))
    return tuple(dict.fromkeys(os.path.normcase(os.path.normpath(p)) for p in found))


def folder_state(path, wrote=(), stores=(), names=None):
    """How a folder is told from itself later: ``{"names": n, "digest": hex16}``, or None
    when it cannot be listed.

    Counted and digested (sha1 of the sorted names, joined by a line break) are its names
    without ``__pycache__``, without a review store (``stores`` as :func:`store_dirs` gives
    them) and without the names in ``wrote``: those that the run which listed it made or took
    away itself. ``names`` are its names where they were listed already. The recorder keeps a
    folder with this, and whoever compares it later asks with the ``wrote`` that was kept.
    """
    if names is None:
        try:
            names = os.listdir(path)
        except OSError:
            return None
    left_out = set(wrote)
    left_out.add("__pycache__")
    kept = sorted(n for n in names if n not in left_out and not in_store(os.path.join(path, n), stores))
    try:
        text = "\n".join(kept).encode("utf-8", "surrogateescape")
    except UnicodeEncodeError:  # Windows also allows unpaired UTF-16 surrogates
        text = "\n".join(kept).encode("utf-8", "surrogatepass")
    return {"names": len(kept), "digest": hashlib.sha1(text).hexdigest()[:16]}


def own_code(path, root):
    """Whether a source file under ``root`` is the project's own: not a library installed in
    it (a folder named ``site-packages``) and not part of an interpreter that lives in it
    (an environment made inside the project keeps the standard library there)."""
    key = os.path.normcase(os.path.abspath(path))
    if (os.sep + "site-packages" + os.sep) in key:
        return False
    root = os.path.normcase(os.path.abspath(root))
    for name in ("prefix", "base_prefix", "exec_prefix", "base_exec_prefix"):
        home = os.path.normcase(os.path.abspath(getattr(sys, name, "") or root))
        # an interpreter inside the project, not a project inside the interpreter's folder
        if home != root and home.startswith(root + os.sep) and key.startswith(home + os.sep):
            return False
    return True


def in_store(path, stores):
    """Whether ``path`` is a review store or lies in one (``stores`` as :func:`store_dirs` gives them)."""
    key = os.path.normcase(os.path.abspath(path))
    return any(key == s or key.startswith(s + os.sep) for s in stores)


_WATCH = FileWatch()


def record(root, entry, script_args=None, call_args=None, call_kwargs=None, label="",
           run_id=None, inputs=None, params=None, artifacts=None, max_captures=3, cwd=None,
           config=None, relative_to=None, preview_size=PREVIEW_SIZE, made_for=None, like=None,
           store=None, test=None, steady=False, stands_for=None):
    """Run ``entry`` once under the tracer. Returns ``(run_record, snapshot)``.

    ``made_for`` says that this run is a check or a rule being run again
    (``{"kind": "rule", "id": ..., "side": "A"}``): not a run a person set up to look at.
    ``like`` is the id of an earlier run whose call this one was given, to be set against it.
    ``store`` is the folder of the review store when it is not ``<root>/.flowreview``: what
    the run opens there is the tool's own and is not listed among its files.
    ``test``: the entry is a test, and this runs it (``pytest``, ``unittest``, or ``call``: as a
    function). ``steady``: start the usual random generators at the same place each time.
    ``stands_for``: ``root`` is a copy of that folder, an earlier version of it.
    """
    global _ALIAS
    root = os.path.abspath(root)
    relpath, qualname = parse_entry(root, entry)
    _ALIAS = _stand_for(root, os.path.abspath(stands_for)) if stands_for else None
    snapshot = analyze(root, entry, config)          # static; decides which code is watched
    tracer = Tracer(root, snapshot, max_captures=max_captures, preview_size=preview_size)
    path = os.path.join(root, relpath.replace("/", os.sep))
    old_argv, old_cwd, old_path = list(sys.argv), os.getcwd(), list(sys.path)
    fresh = _FreshFinder(root)
    try:
        os.chdir(cwd or root)
    except OSError as exc:
        raise FlowReviewError("record-error", "cannot start in the working folder: %s" % exc) from exc
    old_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True       # leave no __pycache__ behind in the project
    sys.meta_path.insert(0, fresh)
    # the input files as they are before the entry runs: it may write to one of them
    input_summary = {}
    for name, value in (inputs or {}).items():
        full = value if os.path.isabs(value) else os.path.join(os.getcwd(), value)
        if os.path.isdir(full):
            # a folder: it is there, and it is not a file that could not be read
            input_summary[name] = {"path": value, "folder": True}
        else:
            input_summary[name] = file_summary(full) if os.path.exists(full) else {"value": value}
        if "path" in input_summary[name]:
            input_summary[name]["path"] = value.replace("\\", "/")
    for extra in (os.path.dirname(path), root):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    old_pythonpath = os.environ.get("PYTHONPATH")
    inside = sources(root, [relpath], bool(stands_for))
    reach(inside, bool(stands_for))
    # what it is started with, kept so that the same call can be made again (a check and a rule
    # do). Written down before the call: a function may change the arguments it is given.
    call = {"argv": list(script_args or [])}
    if test:
        call = {"test": test}
    elif qualname:
        call = {}
        for name, value in (("args", list(call_args or [])), ("kwargs", dict(call_kwargs or {}))):
            try:
                call[name] = json.loads(json.dumps(value))
            except (TypeError, ValueError):
                call["unrepeatable"] = "the %s cannot be written down as JSON" % name
                continue
            if not _same_json(call[name], value):
                # a tuple comes back a list, a number as a key comes back a string: what is
                # written down is another call than the one that was made
                call["unrepeatable"] = "the %s do not come back from JSON as they were given" % name
    all_params = dict(params or {})
    if qualname and call_kwargs:
        for key, value in call_kwargs.items():
            all_params.setdefault(key, value if isinstance(value, (str, int, float, bool, type(None)))
                                  else _short_repr(value))
    if script_args:
        all_params.setdefault("argv", list(script_args))
    started_iso = now_iso()
    started = time.perf_counter()
    status, error, result = "ok", None, None
    old_temp = tempfile.tempdir, tempfile._name_sequence
    if test:                    # a folder of its own: what an earlier run left behind would take the names
        files = _test_files(stands_for or root)
        shutil.rmtree(files, ignore_errors=True)
        try:
            os.makedirs(os.path.join(files, "tmp"), exist_ok=True)
            tempfile.tempdir = os.path.join(files, "tmp")
        except OSError:
            pass
    _WATCH.start(root, store)   # which files it opens, from here to the end of the call
    try:
        if steady:
            _steady(())
        if test:
            sys.argv = [path]
            error = _run_test(root, relpath, qualname, test, tracer, files)
            status = "failed" if error else "ok"
        elif qualname:
            sys.argv = [path]       # a function is not started with the recorder's own options
            func = _load_function(root, relpath, qualname)
            if steady:
                _steady()
            sys.settrace(tracer.global_trace)
            try:
                value = func(*(call_args or []), **(call_kwargs or {}))
            finally:
                sys.settrace(None)
            result = summarize(value)
        else:
            sys.argv = [path] + list(script_args or [])
            sys.settrace(tracer.global_trace)
            try:
                runpy.run_path(path, run_name="__main__")
            finally:
                sys.settrace(None)
            result = {"type": "exit", "repr": "0", "digest": "exit:0"}
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        result = {"type": "exit", "repr": str(code), "digest": "exit:%s" % code}
        if code != 0:
            status, error = "failed", "exited with status %s" % code
    except BaseException as exc:      # the target failed; that is a result, not a crash
        sys.settrace(None)
        status = "failed"
        error = "%s: %s" % (type(exc).__name__, exc)
        tb = traceback.format_exc()
        error += "\n" + tb[-1500:]
    finally:
        sys.settrace(None)
        _WATCH.stop()
        tempfile.tempdir, tempfile._name_sequence = old_temp
        duration = (time.perf_counter() - started) * 1000.0
        sys.argv = old_argv
        if fresh in sys.meta_path:
            sys.meta_path.remove(fresh)
    art = []
    for name, value in (artifacts or {}).items():
        full = value if os.path.isabs(value) else os.path.join(os.getcwd(), value)
        item = file_summary(full)
        item["name"] = name
        full = os.path.abspath(full)
        if relative_to:
            try:
                full = os.path.relpath(full, relative_to)
            except ValueError:
                pass                      # different drive: keep the absolute path
        item["path"] = full.replace(os.sep, "/")
        art.append(item)
    os.chdir(old_cwd)
    if test:
        shutil.rmtree(files, ignore_errors=True)
    sys.path[:] = old_path
    if inside and old_pythonpath is None:
        os.environ.pop("PYTHONPATH", None)
    elif inside:
        os.environ["PYTHONPATH"] = old_pythonpath
    sys.dont_write_bytecode = old_bytecode
    observations = tracer.observations()
    # the time for the reader, the rest so that two runs in one second are two records
    rid = run_id or "r_%s_%s" % (time.strftime("%Y%m%d-%H%M%S"), os.urandom(4).hex())
    rec = {
        "schema": RUN_SCHEMA, "runId": rid, "label": label or "", "call": call,
        "graphVersion": snapshot["graphVersion"],
        "entry": {"key": snapshot["entry"]["key"], "file": relpath, "qualname": qualname or None},
        "codeVersion": snapshot["codeVersion"],
        "startedAt": started_iso, "durationMs": round(duration, 3), "status": status,
        "inputs": input_summary, "params": all_params,
        "environment": _environment(snapshot),
        "coverage": {"mode": "line-trace", "files": sorted(tracer.files),
                     "note": "main thread only; values are summaries, not copies"},
        "observations": observations, "result": result, "artifacts": art,
        "recorder": {"name": "flowreview.recorder", "maxCaptures": max_captures},
    }
    if cwd and os.path.normcase(os.path.abspath(cwd)) != os.path.normcase(root):
        # where it was started, when that was not the project's folder: a file named in the call
        # is another file from another folder
        try:
            rec["cwd"] = os.path.relpath(os.path.abspath(cwd), root).replace(os.sep, "/")
        except ValueError:   # another drive
            rec["cwd"] = os.path.abspath(cwd).replace(os.sep, "/")
    if inside:              # not installed: without this the program does not find its own packages
        rec["sources"] = [os.path.relpath(folder, root).replace(os.sep, "/") for folder in inside]
    if made_for:
        rec["madeFor"] = made_for
    if like:
        rec["like"] = like
    if steady:
        rec["steady"] = True                    # made again, it has to be started in the same way
    if stands_for:
        home = os.path.normcase(os.path.realpath(stands_for)) + os.sep
        used = [getattr(m, "__file__", None) for m in list(sys.modules.values())]
        used = [f for f in used if isinstance(f, str) and os.path.normcase(os.path.realpath(f)).startswith(home) and own_code(f, stands_for)]
        if used:                    # the copy was run with the code of the project as it is now
            rec["foreign"] = sorted(os.path.relpath(os.path.realpath(f), os.path.realpath(stands_for)).replace(os.sep, "/") for f in used)[:5]
    if _WATCH.installed:
        # the files it read and wrote, as far as they could be heard
        rec["files"] = _WATCH.summary(root, [f["path"] for f in snapshot["files"]])
    if tracer.previews:
        # image previews, kept apart from the observations so that queries stay small
        rec["previews"] = tracer.previews
        rec["recorder"]["previewSize"] = tracer.preview_size
        if tracer.previews_skipped:
            rec["recorder"]["previewsSkipped"] = tracer.previews_skipped
    if error:
        rec["error"] = error
    return rec, snapshot


# Where the recorder itself prints: the streams it had before any code of the project ran.
# The entry runs in this process. It may put a log or a buffer in place of ``sys.stdout``
# and leave it there, or close it: the report of the run is not the program's output.
_OWN = {"stdout": None, "stderr": None}


def _write(name, text):
    """Write on the recorder's own ``stdout`` or ``stderr``. Never raises: a run that was
    recorded does not end otherwise because its report could not be printed."""
    tried = []
    for stream in (_OWN.get(name) or getattr(sys, name, None), getattr(sys, "__%s__" % name, None)):
        if stream is None or any(stream is t for t in tried):
            continue
        tried.append(stream)
        try:
            if name == "stdout" and hasattr(stream, "reconfigure"):
                try:
                    # a redirected terminal on Windows can lose letters in a label or a path
                    stream.reconfigure(encoding="utf-8", errors="backslashreplace")
                except Exception:
                    pass
            stream.write(text)
            stream.flush()
            return True
        except Exception:
            continue
    try:
        # the streams were closed: what is under them usually was not
        os.write(1 if name == "stdout" else 2, text.encode("utf-8", "backslashreplace"))
        return True
    except Exception:
        return False


def report(line=""):
    """Print one line of the report of a run (``REACHED …``, ``PASS …``) on the recorder's
    own standard output, as UTF-8. Use this, not ``sys.stdout``: see ``_OWN``."""
    _write("stdout", line + "\n")


def report_summary(summary):
    """Print what the recorder did, one JSON object on one line, on its own standard error."""
    _write("stderr", json.dumps(summary) + "\n")


def _source_moved(root, snapshot):
    """Whether the files of a graph no longer read as they did when the graph was made."""
    from .codeversion import content_digest, file_digests

    paths = [f["path"] for f in snapshot.get("files") or ()]
    now = content_digest(file_digests(os.path.abspath(root), paths))
    return now != (snapshot.get("codeVersion") or {}).get("contentDigest")


def _pairs(values, what):
    out = {}
    for item in values or []:
        if "=" not in item:
            raise FlowReviewError("usage", "--%s expects name=value, got %r" % (what, item))
        key, value = item.split("=", 1)
        out[key] = value
    return out


def _finish(summary, status, moved):
    if moved:
        summary["sourceMoved"] = True
        report("The source changed while this ran. This result says nothing about the program as it is.")
        status = status or 5
    report_summary(summary)
    return status


def _run_checks(args):
    """Run checks again: call the entry as it was called when the behaviour was accepted, and compare."""
    from . import checks
    from .store import Store

    store = Store(args.root, args.store)
    results = []
    try:
        todo = checks.for_entry(store) if args.check == "all" else [checks.get(store, args.check)]
        for check in todo:
            call = check.get("call") or {}
            stored = {}
            if call.get("unrepeatable"):
                result = {"status": "error", "error": call["unrepeatable"], "at": now_iso(), "diffs": []}
            else:
                # each in an interpreter of its own, as when the call was first made: what one
                # check left in a module is not there for the next
                stored = _replay(args, store, check["entry"], call,
                                 "check: " + (check.get("title") or check["id"])[:60],
                                 "check:%s" % check["id"], check.get("cwd"))
                result = checks.evaluate(check, stored, store.load_snapshot(stored["link"]["graphVersion"]))
            checks.note_result(store, check["id"], result)
            results.append({"id": check["id"], "title": check.get("title"), "status": result["status"],
                            "diffs": result.get("diffs"), "error": result.get("error"),
                            "reason": result.get("reason"),
                            "runId": result.get("runId")})
            if stored.get("sourceMoved"):
                results[-1]["sourceMoved"] = True
    except FlowReviewError as exc:
        report_summary({"ok": False, "error": exc.to_dict()})
        return 1
    failed = [r for r in results if r["status"] != "pass"]
    for r in results:
        line = "%-11s %s" % (r["status"].upper(), r["title"] or r["id"])
        if r.get("reason") and r["status"] != "pass":
            line += "\n            " + r["reason"]
        for d in r.get("diffs") or []:
            if d.get("later") and d.get("expected") is None:
                line += "\n            %s: as accepted the first time; a later execution differs" % d["name"]
            else:
                line += "\n            %s: accepted %s, now %s%s" % (
                    d["name"], d["expected"], d["got"],
                    " (a later execution; the first is as accepted)" if d.get("later") else "")
        if r.get("error"):
            line += "\n            " + r["error"]
        report(line)
    return _finish({"ok": True, "checks": results, "passed": len(results) - len(failed),
                    "failed": len(failed)}, 4 if failed else 0, any(r.get("sourceMoved") for r in results))


def _rule_side(args, store, rule, side):
    """Use the normal recorder in a fresh interpreter so A cannot prime B's modules."""
    return _replay(args, store, rule["entry"], rule["calls"][side.lower()],
                   "rule: %s (%s)" % ((rule.get("title") or rule["id"])[:60], side),
                   "rule:%s:%s" % (rule["id"], side), (rule.get("cwds") or {}).get(side.lower()))


def _replay(args, store, entry, call, label, made_for, cwd=None):
    """Make a kept call again with the normal recorder, in a fresh interpreter. Returns the run.

    ``cwd`` is the folder the call was first made in, as its run recorded it (relative to
    the project). The run that is returned says
    ``sourceMoved`` when the recorder that made it did.
    """
    import subprocess
    from uuid import uuid4

    rid = "r_" + uuid4().hex[:16]
    launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flowreview_record.py")
    # Keep arbitrary JSON off the command line, including long and sensitive arguments.
    path = store.path("cache", rid + ".json")
    cmd = [sys.executable] + (["-I"] if sys.flags.isolated else [])
    cmd += ["-B", launcher, "--root", store.root, "--store", store.dir, "--import",
            "--entry", entry, "--run-id", rid, "--label", label, "--call-json", "@" + path,
            "--made-for", made_for,
            "--max-captures", str(args.max_captures), "--preview-size", str(args.preview_size)]
    if cwd:
        cmd += ["--cwd", os.path.join(store.root, cwd)]
    store.write_json(path, call, as_given=True)   # the call as it was made, key order and all
    try:
        # Reserve stdout for one result per rule. Keep target output visible.
        proc = subprocess.run(cmd, stdout=sys.stderr, stderr=subprocess.PIPE)
    finally:
        os.unlink(path)
    # A failed target (exit 3) still produced a run. Keep it (and record a rule's other side).
    # The child recorder ends stderr with its own JSON summary.
    logs, _, summary = proc.stderr.decode("utf-8", "replace").rstrip().rpartition("\n")
    if logs:
        sys.stderr.write(logs + "\n")
    if proc.returncode not in (0, 3):
        raise FlowReviewError("record-error", "%s: %s" % (label, summary or "recorder failed"))
    run = store.load_run(rid)
    try:
        moved = json.loads(summary).get("sourceMoved")
    except (ValueError, AttributeError):
        moved = False
    if moved:
        run["sourceMoved"] = True
    return run


def _like(args):
    """Set ``args`` up to call the entry as an earlier run of the store did. Returns that run.

    The call is the earlier one's, and so are the input files it named, so that the two
    records say of the same things whether they were the same. What differs is the code:
    this is the run after a change, made to be set against the one from before.
    """
    from .plan import replayable
    from .store import Store

    if args.call_json is not None or args.script_args and args.script_args != ["--"]:
        raise FlowReviewError("usage", "--like takes the call of the earlier run: do not pass one with it")
    if args.input or args.cwd is not None:
        raise FlowReviewError("usage", "--like takes the input files and the folder of the earlier run: "
                                       "do not pass --input or --cwd with it")
    store = Store(args.root, args.store)
    earlier = store.load_run(args.like)
    # An automatic task may have waited in the editor while the store changed.
    expected = os.environ.pop("FLOWREVIEW_EXPECT_RUN", None)
    if expected and expected != sha_bytes(ordered_json(earlier).encode("utf-8", "surrogatepass")):
        raise FlowReviewError("run-invalid", "the stored run has changed since it was selected")
    if earlier.get("runId") != args.like:
        raise FlowReviewError("run-invalid", "the stored run id does not match the requested run")
    if args.run_id and os.path.isfile(store.run_path(args.run_id)):
        # least of all the earlier run itself: the record it is to be set against would be gone
        raise FlowReviewError("run-exists", "a run `%s` is in the store already: a run made like another "
                                            "is a new record" % args.run_id, runId=args.run_id)
    if earlier.get("madeFor"):
        raise FlowReviewError("run-invalid", "run `%s` is a check or a rule run again: record like a run "
                                             "somebody set up" % args.like)
    call = earlier.get("call")
    if not isinstance(call, dict) or call.get("unrepeatable"):
        raise FlowReviewError("run-invalid", "run `%s` does not say what the entry was called with, so the "
                                             "call cannot be made again" % args.like)
    key = (earlier.get("entry") or {}).get("key")
    # the entry is the one of the graph the earlier run is tied to, not whatever its record names
    old = store.load_snapshot((earlier.get("link") or {}).get("graphVersion"))
    if old is None or (old.get("entry") or {}).get("key") != key:
        raise FlowReviewError("run-invalid", "run `%s` is not tied to a graph of `%s` in this store, so it is "
                                             "not known what to run" % (args.like, key))
    if replayable(earlier, key) is None:
        raise FlowReviewError("run-invalid", "run `%s` was not called the way `%s` is called" % (args.like, key))
    if args.entry and args.entry.replace("\\", "/") != key:
        raise FlowReviewError("usage", "run `%s` is a run of `%s`, not of `%s`" % (args.like, key, args.entry))
    _use_call(args, key, earlier, ("called as %s" % (earlier.get("label") or earlier["runId"]))[:120])
    return earlier


def _use_call(args, key, saved, label):
    """Start in the saved folder so that the same relative paths name the same inputs."""
    args.entry = key
    args.do_import = True
    args.steady = args.steady or bool(saved.get("steady"))
    args.label = args.label or label
    if saved.get("cwd"):
        args.cwd = os.path.join(os.path.abspath(args.root), saved["cwd"])


def _scenario(args):
    from . import scenarios
    from .store import Store

    if (args.call_json is not None or args.input or args.cwd is not None or args.made_for
            or args.script_args and args.script_args != ["--"]):
        raise FlowReviewError("usage", "--scenario supplies the call, input files and working folder "
                                       "and cannot be run as a check or rule")
    store = Store(args.root, args.store)
    saved = scenarios.get(store, args.scenario)
    if args.entry is not None and args.entry.replace("\\", "/") != saved["entry"]:
        raise FlowReviewError("usage", "this scenario runs `%s`, not `%s`" % (saved["entry"], args.entry))
    problems = scenarios.readiness(store, saved)["problems"]
    # `--changed-inputs` lets a run go ahead on files that are there and are not as kept (a
    # file that changed or appeared, a folder with other names). Nothing that is missing.
    if problems and (not args.changed_inputs or any(p["kind"] not in scenarios.WAIVED for p in problems)):
        raise FlowReviewError("scenario-not-ready", "the files or folder of this scenario have changed "
                                                   "or are missing", problems=problems)
    _use_call(args, saved["entry"], saved, saved["title"])
    return saved, problems


def _note_scenario(store, saved, run, changes):
    from . import scenarios

    # the graph of the run, as the store reads it (it is there also when the source moved):
    # a step is judged against the statement that graph has under its id
    snapshot = store.load_snapshot((run.get("link") or {}).get("graphVersion"))
    saved = scenarios.note_result(store, saved["id"], None, _WATCH.added, run=run, snapshot=snapshot)
    result = saved["lastRun"]
    # On the recorder's own output, as UTF-8 (`report`): the entry may have put a log in the
    # place of `sys.stdout` or closed it, and a redirected terminal on Windows can lose
    # letters in a label or a path.
    for line in scenarios.said(saved, result, snapshot):
        report(line)
    return {"id": saved["id"], "reached": result["reached"], "notReached": result["notReached"],
            "notKnown": result["notKnown"], "changedInputs": changes}


def _run_rules(args):
    from . import rules
    from .store import Store

    store = Store(args.root, args.store)
    results = []
    try:
        todo = rules.listing(store) if args.rule == "all" else [rules.get(store, args.rule)]
        for rule in todo:
            a = _rule_side(args, store, rule, "A")
            b = _rule_side(args, store, rule, "B")
            result = rules.evaluate(rule, a, b, store.load_snapshot(a["link"]["graphVersion"]))
            rules.note_result(store, rule["id"], result)
            results.append(dict(result, id=rule["id"], title=rule["title"]))
            if a.get("sourceMoved") or b.get("sourceMoved"):
                results[-1]["sourceMoved"] = True
            line = "%-11s %s" % (result["status"].upper(), rule["title"] or rule["id"])
            if result["status"] != "pass":
                line += "  " + result["reason"]
            report(line)
    except FlowReviewError as exc:
        report_summary({"ok": False, "error": exc.to_dict()})
        return 1
    failed = sum(r["status"] != "pass" for r in results)
    return _finish({"ok": True, "rules": results, "passed": len(results) - failed, "failed": failed},
                   4 if failed else 0, any(r.get("sourceMoved") for r in results))


def _run_beside(args, parser):
    """One call on both sides of a change; then the quick check, which sets the two side by side."""
    from . import beside
    from .store import Store
    if args.changed or args.check or args.rule or args.scenario is not None or args.changed_inputs or args.run_id or args.out or args.stands_for:
        parser.error("--beside goes with --like, --entry or --test")
    if bool(args.like) + bool(args.entry) + bool(args.test) > 1:
        parser.error("--beside takes one of --like, --entry and --test, or none: then what the quick check would take")
    if (args.script_args or args.call_json is not None) and not args.entry:
        parser.error("a call goes with --entry")
    if args.script_args and args.call_json is not None:
        parser.error("give the arguments after `--` or with --call-json")
    try:
        call = args.call_json
        if args.script_args:
            call = {"argv": args.script_args[1:] if args.script_args[:1] == ["--"] else args.script_args}
        store = Store(args.root, args.store)
        entry = args.entry and args.entry.replace("\\", "/")
        out = beside.run(store, since=args.since, moment=args.moment, like=args.like, entry=entry,
                         call=call or ({"args": [], "kwargs": {}} if "::" in (entry or "") else {"argv": []}),
                         tests=[t.replace("\\", "/") for t in args.test or ()], label=args.label, say=report)
        beside.told(store, out, args.since, args.moment, say=report)
    except FlowReviewError as exc:
        report_summary({"ok": False, "error": exc.to_dict()})
        return 1
    report_summary(dict(out, ok=True))
    return 0 if out["before"] and out["status"] == "ok" else 3


def _run_changed(args):
    """What speaks for a change, run; then the quick check, which reads what it showed."""
    from . import asked, changecheck, tested
    from .store import Store
    try:
        store = Store(args.root, args.store)
        then = asked.moment(store.root, args.moment) if args.moment else None
        if args.moment and then is None and args.moment != "auto":
            raise FlowReviewError("moment-missing", "how the folder stood then is not kept, or it has gone to another branch since")
        since, was = (then["commit"], then["files"]) if then else (args.since, None)
        if tested.run(store.root, store, since, args.tests, say=report, was=was) is None and args.tests != "none":
            report("\nNo test of the project reaches what changed, as far as reading can follow." if args.tests == "reach"
                   else "\nThe project has no tests.")
        result = changecheck.check(store.root, since, store=store, was=was)
        if then:
            result["since"].pop("asked", None)
            result["since"].update(moment=then["moment"], at=then["at"])
    except FlowReviewError as exc:
        report_summary({"ok": False, "error": exc.to_dict()})
        return 1
    report("\n" + changecheck.text(result))
    return changecheck.EXIT[result["verdict"]]


def main(argv=None):
    # where the report goes is settled now, before any code of the project runs
    kept = dict(_OWN)
    _OWN.update(stdout=sys.stdout, stderr=sys.stderr)
    try:
        return _main(argv)
    finally:
        _OWN.update(kept)


def _call_json(raw, entry):
    from .plan import replayable

    def invalid(value):
        raise ValueError("invalid JSON number: " + value)

    from_file = raw.startswith("@")
    if from_file:
        with open(raw[1:], encoding="utf-8-sig") as f:
            raw = f.read()
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate field in call JSON")
        return obj

    call = json.loads(raw, parse_constant=invalid, object_pairs_hook=unique)
    # The canvas keeps the original input for its next prompt.
    if from_file and isinstance(call, dict) and isinstance(call.get("text"), str) and len(call) > 1:
        del call["text"]
    if isinstance(call, list):
        call = {"args": call}
    value = replayable({"call": call}, entry)
    if value is None:
        raise ValueError("expected args (list) and kwargs (object) for a function or argv (list of strings) for a script")
    json.dumps(value, allow_nan=False, ensure_ascii=False).encode("utf-8")
    return value


def _main(argv=None):
    import argparse

    from .store import Store

    p = argparse.ArgumentParser(
        prog="flowreview-record",
        description="Run a program once and record what each flow node did. "
                    "This EXECUTES the target program in the current environment.")
    p.add_argument("--root", default=".")
    p.add_argument("--entry", default=None, help="rel/file.py (script) or rel/file.py::function")
    replay = p.add_mutually_exclusive_group()
    replay.add_argument("--check", help="run a check of the store again (its id, or `all`) and say whether "
                                        "the step still does what was accepted; implies --import")
    replay.add_argument("--rule", help="record both calls of a rule (its id, or `all`) and compare the step; "
                                       "implies --import")
    replay.add_argument("--like", help="record the entry again, called as the run with this id was (its call "
                                       "and its input files): the run after a change, to be set against "
                                       "that one from before; implies --import")
    replay.add_argument("--scenario", help="record a saved call and report which steps it reached; implies --import. "
                                           "Exit status: 0 every step reached on stable source, 4 a known miss, "
                                           "5 uncertain entry or source movement, 3 target failure, 1 refusal or error")
    replay.add_argument("--changed", action="store_true",
                        help="run what speaks for a change: the kept checks, rules and scenarios on what changed in Git, "
                             "and the project's tests that reach it, noting which changed steps they executed; the tests "
                             "again on the version before the change, in a copy, to see what the changed functions answer "
                             "to the same inputs there (up to four runs of the tests in all, and one more of the files in which one fails); then the "
                             "quick check. Exit status: 0 it holds, 4 it does not, 5 that cannot be told")
    p.add_argument("--beside", action="store_true",
                   help="make the call twice: on the code as it is, and on the version before the change, laid out "
                        "in the temporary folder. The call is that of --like, of --entry, or a --test")
    p.add_argument("--test", action="append", default=None, metavar="FILE::NAME",
                   help="record a test of the project, run the way its tests are run. Given more than once with "
                        "--beside: the first that passes and comes to what changed")
    p.add_argument("--from", dest="moment", default=None, choices=["auto", "seen", "start", "asked"],
                   help="--changed, --beside: a moment that was kept, in place of --since")
    p.add_argument("--steady", action="store_true",
                   help="start the usual random generators at the same place each time")
    p.add_argument("--stands-for", default=None, help=argparse.SUPPRESS)     # set by --beside: the root is a copy of this folder
    p.add_argument("--since", default="HEAD", help="--changed, --beside: the version to compare with (default: HEAD)")
    p.add_argument("--tests", choices=["reach", "all", "none"], default="reach",
                   help="--changed: the tests that reach the change (default), all, or none")
    p.add_argument("--changed-inputs", action="store_true",
                   help="allow a scenario to run with changed files and report the differences")
    p.add_argument("--out", default=None, help="write the run record to this JSON file")
    p.add_argument("--store", default=None, help="store directory (default: <root>/.flowreview)")
    p.add_argument("--import", dest="do_import", action="store_true",
                   help="also save the graph and import the run into the store")
    p.add_argument("--label", default="")
    p.add_argument("--run-id", default=None)
    p.add_argument("--call-json", default=None,
                   help='what to call the entry with: {"args": [...], "kwargs": {...}} for a function, '
                        '{"argv": [...]} for a script; or @file with that in it')
    p.add_argument("--input", action="append", help="name=path of an input file (digest is recorded)")
    p.add_argument("--param", action="append", help="name=value to note in the record")
    p.add_argument("--artifact", action="append", help="name=path of an output kept after the run")
    p.add_argument("--max-captures", type=int, default=3)
    p.add_argument("--preview-size", type=int, default=PREVIEW_SIZE,
                   help="longest side, in pixels, of the previews kept for image-like arrays "
                        "(default %d; 0 keeps none)" % PREVIEW_SIZE)
    p.add_argument("--cwd", default=None)
    p.add_argument("--made-for", default=None, help=argparse.SUPPRESS)   # kind:id[:side], set by --rule
    p.add_argument("script_args", nargs=argparse.REMAINDER,
                   help="after `--`: arguments for a script entry")
    args = p.parse_args(argv)
    if args.changed_inputs and args.scenario is None:
        p.error("--changed-inputs requires --scenario")
    if args.call_json is not None:
        try:
            if args.check or args.rule or args.like or args.scenario is not None:
                raise ValueError("replays use the saved call")
            args.call_json = _call_json(args.call_json, args.entry or "")
        except (OSError, ValueError, RecursionError) as exc:
            error = FlowReviewError("usage", "invalid --call-json: %s" % exc)
            report_summary({"ok": False, "error": error.to_dict()})
            return 1
    if (args.check or args.rule) and args.cwd is not None:
        error = FlowReviewError("usage", "--check and --rule use the saved working folder. Omit --cwd.")
        report_summary({"ok": False, "error": error.to_dict()})
        return 1
    if args.beside:
        return _run_beside(args, p)
    if args.test:
        if len(args.test) > 1 or args.entry or args.like or args.scenario or args.changed or args.check or args.rule or args.call_json:
            p.error("--test takes one test and no other call, or goes with --beside")
        from .beside import how
        args.entry, args.call_json = args.test[0].replace("\\", "/"), {"test": how(args.test[0])}
    if args.changed:
        return _run_changed(args)
    if args.check:
        return _run_checks(args)
    if args.rule:
        return _run_rules(args)
    earlier, changes = None, None
    if args.like or args.scenario is not None:
        try:
            if args.scenario is not None:
                earlier, changes = _scenario(args)
            else:
                earlier = _like(args)
        except FlowReviewError as exc:
            report_summary({"ok": False, "error": exc.to_dict()})
            return 1
    if not args.entry:
        p.error("--entry is required (or --check, --rule, --like or --scenario)")
    if args.do_import and args.run_id:
        try:
            with Store(args.root, args.store).reserve_run(args.run_id):
                return _execute(args, earlier, changes)
        except FlowReviewError as exc:
            report_summary({"ok": False, "error": exc.to_dict()})
            return 1
    return _execute(args, earlier, changes)


def _execute(args, earlier, changes):
    from . import checks, reviews, runs
    from .store import Store

    config = None
    before = {}     # the entries of the store as they are before the entry runs
    if args.do_import:
        try:
            store = Store(args.root, args.store)
            before = store.entries()
            if args.run_id and os.path.isfile(store.run_path(args.run_id)):
                # before anything is run: a run id is taken once (`runs.import_run`)
                raise FlowReviewError("run-exists", "a run `%s` is in the store already: a run id is not "
                                                    "used twice" % args.run_id, runId=args.run_id)
            # the graph of the run is made the way the graph in the store was: with other
            # settings it would be another graph of the same source, and the run a run of that
            known = before.get(args.entry.replace("\\", "/")) or {}
            config = known.get("config")
        except FlowReviewError as exc:
            report_summary({"ok": False, "error": exc.to_dict()})
            return 1
    call = earlier["call"] if earlier else args.call_json or {}
    words = args.script_args
    script_args = (words[1:] if words[:1] == ["--"] else words) or call.get("argv", [])
    try:
        if earlier:
            inputs = {name: item["path"] for name, item in (earlier.get("inputs") or {}).items()
                      if isinstance(item, dict) and item.get("path")}
        else:
            inputs = _pairs(args.input, "input")
        try:
            rec, snapshot = record(
                args.root, args.entry, script_args=script_args, call_args=call.get("args"),
                call_kwargs=call.get("kwargs"), label=args.label, run_id=args.run_id,
                inputs=inputs, params=_pairs(args.param, "param"),
                artifacts=_pairs(args.artifact, "artifact"), max_captures=args.max_captures,
                cwd=args.cwd, preview_size=args.preview_size, like=args.like, config=config,
                made_for=dict(zip(("kind", "id", "side"), args.made_for.split(":", 2))) if args.made_for else None,
                relative_to=os.path.dirname(os.path.abspath(args.out)) if args.out else None,
                store=args.store, test=call.get("test"), steady=args.steady, stands_for=args.stands_for)
        finally:
            # what the entry put in their place is the program's, and the program has ended
            sys.stdout, sys.stderr = _OWN["stdout"] or sys.stdout, _OWN["stderr"] or sys.stderr
        if earlier:
            # A word stays a word, even if a file of that name has appeared.
            for name, item in (earlier.get("inputs") or {}).items():
                if isinstance(item, dict) and "value" in item and "path" not in item:
                    rec["inputs"][name] = item
        if args.scenario is not None:
            rec["scenario"] = args.scenario
            if args.changed_inputs and not changes:
                rec["waived"] = True
            if changes:
                # it was let through on files that were not as kept (`--changed-inputs`): the
                # record says so itself, for whoever reads it without the scenario
                rec["changedInputs"] = changes
                basis = earlier.get("basis")
                if isinstance(basis, dict) and basis.get("run"):
                    rec["scenarioBasis"] = basis["run"]
        imported = None
        # The graph was made before the entry ran. A source that was saved since is another
        # text: this graph is not the graph of the program as it is, and neither is one that
        # somebody read from the new text meanwhile (the canvas does, on every save).
        moved = _source_moved(args.root, snapshot) or checks.code_moved(runs.code_of(rec), args.root)
        if args.do_import:
            store = Store(args.root, args.store)
            key = snapshot["entry"]["key"]
            # The current version must not change between this check and
            # publishing the snapshot. The entry has already returned.
            with store.reviews_locked():
                now = (store.entries().get(key) or {}).get("current")
                if now != (before.get(key) or {}).get("current") and now != snapshot["graphVersion"]:
                    moved = True
                # a test is a call that was borrowed to look at a change: its graph is not one
                # somebody opened, and is not listed among those
                shown = not moved and (not call.get("test") or key in before)
                store.save_snapshot(snapshot, current=shown)
                if shown:
                    reviews.reassociate(store, key, store.load_snapshot(snapshot["graphVersion"]))
        if moved:
            rec["sourceMoved"] = True
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8", errors="backslashreplace", newline="\n") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
                f.write("\n")
        if args.do_import:
            stored = runs.import_run(store, rec, source_path=args.out, origin="recorder")
            imported = stored["link"]
        summary = {"ok": True, "runId": rec["runId"], "status": rec["status"],
                   "graphVersion": rec["graphVersion"], "observations": len(rec["observations"]),
                   "out": os.path.abspath(args.out).replace("\\", "/") if args.out else None,
                   "imported": imported}
        if rec.get("error"):
            summary["error"] = rec["error"].split("\n")[0]
        if moved:
            summary["sourceMoved"] = True
        if args.scenario is not None:
            summary["scenario"] = _note_scenario(store, earlier, stored, changes)
        status = 3 if rec["status"] != "ok" else 0
        if args.scenario is not None and not status:
            if summary["scenario"]["notReached"]:
                status = 4
            elif summary["scenario"]["notKnown"]:
                status = 5
        return _finish(summary, status, moved and args.scenario is not None)
    except FlowReviewError as exc:
        if args.do_import and exc.code in ("entry-not-found", "parse-error"):
            # As for an analysis from the canvas, the last good graph no longer
            # speaks for the program. Keep the last run and mark its evidence stale.
            store.record_failure(args.entry.replace("\\", "/"), exc.to_dict())
        report_summary({"ok": False, "error": exc.to_dict()})
        return 1
