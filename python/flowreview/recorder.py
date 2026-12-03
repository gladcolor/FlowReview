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
import hashlib
import importlib.util
import json
import os
import platform
import re
import runpy
import struct
import sys
import time
import traceback
import zlib

from .analyzer import analyze, parse_entry
from .model import RUN_SCHEMA, FlowReviewError, now_iso, sha

MAX_REPR = 240
MAX_ITEMS = 200000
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


def _feed(h, value, budget, depth=0):
    """Hash a value structurally; raises _TooLarge or TypeError when it cannot."""
    budget[0] -= 1
    if budget[0] < 0 or depth > 40:
        raise _TooLarge
    if value is None or isinstance(value, (bool, int, float, complex)):
        h.update(("%s:%r;" % (type(value).__name__, value)).encode())
    elif isinstance(value, str):
        h.update(b"s:" + value.encode("utf-8", "surrogatepass") + b";")
    elif isinstance(value, (bytes, bytearray)):
        h.update(b"b:" + bytes(value) + b";")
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
        h.update(b"set(")
        for text in sorted(repr(v) for v in value):
            h.update(text.encode("utf-8", "surrogatepass") + b",")
        h.update(b")")
    elif hasattr(value, "tobytes") and hasattr(value, "shape") and hasattr(value, "dtype"):
        nbytes = getattr(value, "nbytes", None)
        if nbytes is None or nbytes > MAX_BYTES:
            raise _TooLarge
        h.update(("nd:%s:%s:" % (value.dtype, tuple(value.shape))).encode())
        h.update(value.tobytes())
    else:
        raise TypeError


def _short_repr(value):
    try:
        text = repr(value)
    except Exception:
        return "<unrepresentable %s>" % type(value).__name__
    text = _ADDRESS.sub("", text)
    text = " ".join(text.split())
    return text if len(text) <= MAX_REPR else text[:MAX_REPR - 1] + "…"


def summarize(value):
    """A small, comparable description of a run-time value. Never raises."""
    try:
        tname = type(value).__name__
        mod = type(value).__module__
        out = {"type": tname if mod in ("builtins", "__main__") else "%s.%s" % (mod, tname)}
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
            out["repr"] = "%s array %s" % (out["dtype"], "x".join(str(s) for s in out["shape"]) or "scalar")
        elif hasattr(value, "columns") and hasattr(value, "shape") and hasattr(value, "to_csv"):
            out["shape"] = [int(x) for x in value.shape]
            out["columns"] = [str(c) for c in list(value.columns)[:30]]
            out["repr"] = "table %dx%d [%s]" % (out["shape"][0], out["shape"][1],
                                                ", ".join(out["columns"][:8]))
            try:
                import pandas  # the user's own environment already has it
                h = hashlib.sha256()
                h.update(pandas.util.hash_pandas_object(value, index=True).values.tobytes())
                out["digest"] = "sha256:" + h.hexdigest()[:32]
            except Exception:
                out["digest"] = None
            return out
        else:
            out["repr"] = _short_repr(value)
            try:
                out["len"] = len(value)
            except Exception:
                pass
        h = hashlib.sha256()
        try:
            _feed(h, value, [MAX_ITEMS])
            out["digest"] = "sha256:" + h.hexdigest()[:32]
        except _TooLarge:
            out["digest"] = None
            out["note"] = "too large to digest"
        except TypeError:
            out["digest"] = None
            out["note"] = "no stable digest for this type"
        return out
    except Exception as exc:
        return {"type": type(value).__name__, "repr": "<summary failed: %s>" % exc, "digest": None}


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
    def _observation(self, nid):
        obs = self.obs.get(nid)
        if obs is None:
            self.seq += 1
            obs = {"node": nid, "status": "ok", "count": 0, "firstSeq": self.seq,
                   "doneSeq": None, "durationMs": 0.0, "outputs": {}}
            self.obs[nid] = obs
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
        pic = preview_png(value, self.preview_size)
        if pic is None:
            return out
        key = "p_" + hashlib.sha256(pic["png"]).hexdigest()[:16]
        if key not in self.previews:
            self.previews[key] = base64.b64encode(pic["png"]).decode("ascii")
            self.preview_bytes += len(pic["png"])
        out["preview"] = {"key": key, "w": pic["w"], "h": pic["h"], "channels": pic["channels"],
                          "every": pic["every"], "note": pic["note"]}
        return out

    def _capture(self, obs, node, frame, return_value=None, returning=False):
        summarize = self._summary
        if obs["count"] > self.max_captures:
            obs["outputsTruncated"] = True
            return
        target = obs["outputs"] if obs["count"] <= 1 else obs.setdefault("lastOutputs", {})
        names = list(node.get("writes") or [])
        for name in node.get("mutates") or []:
            if name not in names:
                names.append(name)
        scope = frame.f_locals
        for name in names:
            if name.startswith("self."):
                holder = scope.get("self")
                if holder is None or not hasattr(holder, name[5:]):
                    continue
                target[name] = summarize(getattr(holder, name[5:]))
            elif name in scope:
                target[name] = summarize(scope[name])
            elif name in frame.f_globals and frame.f_code.co_name == "<module>":
                target[name] = summarize(frame.f_globals[name])
        if returning and node["kind"] in ("return", "entry"):
            target["<return>"] = summarize(return_value)

    def _finish(self, state, frame, return_value=None, returning=False):
        nid = state["node"]
        if nid is None:
            return
        obs = self.obs[nid]
        obs["durationMs"] += (time.perf_counter() - state["started"]) * 1000.0
        self._capture(obs, self.nodes[nid], frame, return_value, returning)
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
            self._observation(root)["count"] += 1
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
            self._finish(state, frame, arg, returning=not failed)
            root = state["root"]
            if root is not None:
                obs = self.obs[root]
                obs["durationMs"] += (time.perf_counter() - state["entered"]) * 1000.0
                if failed:
                    obs["status"] = "failed"
                    exc = state["pending"]
                    obs.setdefault("error", "%s: %s" % (getattr(exc[0], "__name__", exc[0]), exc[1]))
                elif obs["count"] <= self.max_captures and frame.f_code.co_name != "<module>":
                    slot = obs["outputs"] if obs["count"] <= 1 else obs.setdefault("lastOutputs", {})
                    slot["<return>"] = self._summary(arg)
                self._done(obs)
            self._frames.pop(frame, None)
        return self.local_trace

    def observations(self):
        # arms and groups own no line; they are observed exactly when a member is
        for node in self.snapshot["nodes"]:
            if node["kind"] not in ("arm", "group") or node["id"] in self.obs:
                continue
            kids = [self.obs[k] for k in node.get("children") or [] if k in self.obs]
            if kids:
                self.obs[node["id"]] = {
                    "node": node["id"], "status": "ok", "derived": True,
                    "count": max(k["count"] for k in kids),
                    "firstSeq": min(k["firstSeq"] for k in kids),
                    "doneSeq": max((k["doneSeq"] or k["firstSeq"]) for k in kids),
                    "durationMs": sum(k["durationMs"] for k in kids), "outputs": {}}
        out = sorted(self.obs.values(), key=lambda o: (o["firstSeq"], bool(o.get("derived")) is False))
        for obs in out:
            obs["durationMs"] = round(obs["durationMs"], 3)
        return out


# ---------------------------------------------------------------------------
# running
# ---------------------------------------------------------------------------

def _load_function(root, relpath, qualname):
    path = os.path.join(root, relpath.replace("/", os.sep))
    name = "_flowreview_target_" + sha(relpath, 8)
    parts = relpath[:-3].split("/")
    dotted = ".".join(parts)
    module = None
    if all(p.isidentifier() for p in parts):
        try:
            module = importlib.import_module(dotted)     # keeps relative imports working
        except Exception:
            module = None
    if module is None or _norm(getattr(module, "__file__", "") or "") != _norm(path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    obj = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return obj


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


def record(root, entry, script_args=None, call_args=None, call_kwargs=None, label="",
           run_id=None, inputs=None, params=None, artifacts=None, max_captures=3, cwd=None,
           config=None, relative_to=None, preview_size=PREVIEW_SIZE):
    """Run ``entry`` once under the tracer. Returns ``(run_record, snapshot)``."""
    root = os.path.abspath(root)
    relpath, qualname = parse_entry(root, entry)
    snapshot = analyze(root, entry, config)          # static; decides which code is watched
    tracer = Tracer(root, snapshot, max_captures=max_captures, preview_size=preview_size)
    path = os.path.join(root, relpath.replace("/", os.sep))
    old_argv, old_cwd, old_path = list(sys.argv), os.getcwd(), list(sys.path)
    old_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True       # leave no __pycache__ behind in the project
    os.chdir(cwd or root)
    for extra in (os.path.dirname(path), root):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    started_iso = now_iso()
    started = time.perf_counter()
    status, error, result = "ok", None, None
    try:
        if qualname:
            func = _load_function(root, relpath, qualname)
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
        duration = (time.perf_counter() - started) * 1000.0
        sys.argv = old_argv
    input_summary = {}
    for name, value in (inputs or {}).items():
        full = value if os.path.isabs(value) else os.path.join(os.getcwd(), value)
        input_summary[name] = file_summary(full) if os.path.exists(full) else {"value": value}
        if "path" in input_summary[name]:
            input_summary[name]["path"] = value.replace("\\", "/")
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
    sys.path[:] = old_path
    sys.dont_write_bytecode = old_bytecode
    all_params = dict(params or {})
    if qualname and call_kwargs:
        for key, value in call_kwargs.items():
            all_params.setdefault(key, value if isinstance(value, (str, int, float, bool, type(None)))
                                  else _short_repr(value))
    if script_args:
        all_params.setdefault("argv", list(script_args))
    observations = tracer.observations()
    rid = run_id or "r_%s_%s" % (time.strftime("%Y%m%d-%H%M%S"),
                                 sha(json.dumps([entry, label, started_iso, len(observations)]), 6))
    rec = {
        "schema": RUN_SCHEMA, "runId": rid, "label": label or "",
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
    if tracer.previews:
        # image previews, kept apart from the observations so that queries stay small
        rec["previews"] = tracer.previews
        rec["recorder"]["previewSize"] = tracer.preview_size
        if tracer.previews_skipped:
            rec["recorder"]["previewsSkipped"] = tracer.previews_skipped
    if error:
        rec["error"] = error
    return rec, snapshot


def _pairs(values, what):
    out = {}
    for item in values or []:
        if "=" not in item:
            raise FlowReviewError("usage", "--%s expects name=value, got %r" % (what, item))
        key, value = item.split("=", 1)
        out[key] = value
    return out


def main(argv=None):
    import argparse

    from . import reviews, runs
    from .store import Store

    p = argparse.ArgumentParser(
        prog="flowreview-record",
        description="Run a program once and record what each flow node did. "
                    "This EXECUTES the target program in the current environment.")
    p.add_argument("--root", default=".")
    p.add_argument("--entry", required=True, help="rel/file.py (script) or rel/file.py::function")
    p.add_argument("--out", default=None, help="write the run record to this JSON file")
    p.add_argument("--store", default=None, help="store directory (default: <root>/.flowreview)")
    p.add_argument("--import", dest="do_import", action="store_true",
                   help="also save the graph and import the run into the store")
    p.add_argument("--label", default="")
    p.add_argument("--run-id", default=None)
    p.add_argument("--call-json", default=None,
                   help='function entry: {"args": [...], "kwargs": {...}}')
    p.add_argument("--input", action="append", help="name=path of an input file (digest is recorded)")
    p.add_argument("--param", action="append", help="name=value to note in the record")
    p.add_argument("--artifact", action="append", help="name=path of an output kept after the run")
    p.add_argument("--max-captures", type=int, default=3)
    p.add_argument("--preview-size", type=int, default=PREVIEW_SIZE,
                   help="longest side, in pixels, of the previews kept for image-like arrays "
                        "(default %d; 0 keeps none)" % PREVIEW_SIZE)
    p.add_argument("--cwd", default=None)
    p.add_argument("script_args", nargs=argparse.REMAINDER,
                   help="after `--`: arguments for a script entry")
    args = p.parse_args(argv)
    script_args = [a for a in args.script_args if a != "--"] if args.script_args else []
    call = json.loads(args.call_json) if args.call_json else {}
    try:
        rec, snapshot = record(
            args.root, args.entry, script_args=script_args, call_args=call.get("args"),
            call_kwargs=call.get("kwargs"), label=args.label, run_id=args.run_id,
            inputs=_pairs(args.input, "input"), params=_pairs(args.param, "param"),
            artifacts=_pairs(args.artifact, "artifact"), max_captures=args.max_captures,
            cwd=args.cwd, preview_size=args.preview_size,
            relative_to=os.path.dirname(os.path.abspath(args.out)) if args.out else None)
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8", newline="\n") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
                f.write("\n")
        imported = None
        if args.do_import:
            store = Store(args.root, args.store)
            store.save_snapshot(snapshot)
            reviews.reassociate(store, snapshot["entry"]["key"], snapshot)
            imported = runs.import_run(store, rec, source_path=args.out)["link"]
        summary = {"ok": True, "runId": rec["runId"], "status": rec["status"],
                   "graphVersion": rec["graphVersion"], "observations": len(rec["observations"]),
                   "out": os.path.abspath(args.out).replace("\\", "/") if args.out else None,
                   "imported": imported}
        if rec.get("error"):
            summary["error"] = rec["error"].split("\n")[0]
        sys.stderr.write(json.dumps(summary) + "\n")
        return 0 if rec["status"] == "ok" else 3
    except FlowReviewError as exc:
        sys.stderr.write(json.dumps({"ok": False, "error": exc.to_dict()}) + "\n")
        return 1
