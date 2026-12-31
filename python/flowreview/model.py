"""Schema identifiers and the id / digest helpers every module shares."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json

VERSION = "0.1.0"

GRAPH_SCHEMA = "flowreview.graph/1"
RUN_SCHEMA = "flowreview.run/1"
REVIEW_SCHEMA = "flowreview.review/1"
INDEX_SCHEMA = "flowreview.index/1"
EXPERIMENT_SCHEMA = "flowreview.experiment/1"
DISCUSSION_SCHEMA = "flowreview.discussion/1"
REGRESSION_SCHEMA = "flowreview.regression-check/1"

#: Provenance classes the UI must keep visually distinct (spec section 4).
PROVENANCE = ("static", "observed", "ai_inference", "human_confirmed")

#: ``request`` asks for a behaviour to change (see changereq.py); the others say something about it.
REVIEW_KINDS = ("decision", "question", "issue", "assumption", "experiment",
                "conclusion", "expectation", "ai_inference", "note", "request")
REVIEW_STATUSES = ("open", "confirmed", "resolved", "superseded")


class FlowReviewError(Exception):
    """An error with a stable machine-readable code."""

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra

    def to_dict(self) -> dict:
        d = {"code": self.code, "message": self.message}
        d.update(self.extra)
        return d


def sha(text: str, n: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:n]


def sha_bytes(data: bytes, n: int = 64) -> str:
    return hashlib.sha256(data).hexdigest()[:n]


def moved(anchor, digest, name):
    """Does what the names in the step are bound to (``imports``; ``importsAll`` with what it
    holds and calls) differ from when the record was written? A record or a graph from
    before that was noted says nothing about it."""
    key = name + "Digest"
    return key in anchor and name in digest and anchor[key] != digest[name]


def short_id(prefix: str, text: str, n: int = 10) -> str:
    return prefix + hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()[:n]


def canonical_json(obj) -> str:
    """Deterministic JSON used for hashing (never for display)."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str)


def ordered_json(obj) -> str:
    """JSON with the keys of every dict in the order they have. For what an entry is called
    with: a dict that is handed to a function is read in its order, so two calls that differ
    in it are two calls."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def posix(path: str) -> str:
    return path.replace("\\", "/")
