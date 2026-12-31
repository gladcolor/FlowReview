"""Shared fixtures for the Python tests (stdlib unittest only)."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PYDIR = os.path.join(REPO, "python")
CLI = os.path.join(PYDIR, "flowreview_cli.py")
if PYDIR not in sys.path:
    sys.path.insert(0, PYDIR)
TOOLS = os.path.join(REPO, "tools")
if TOOLS not in sys.path:
    sys.path.append(TOOLS)

from tidy import remove_tree          # noqa: E402  (a scratch folder that is really gone)


def write_files(root, files):
    for rel, text in files.items():
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if isinstance(text, bytes):
            with open(path, "wb") as f:
                f.write(text)
        else:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(textwrap.dedent(text).lstrip("\n"))


class ProjectCase(unittest.TestCase):
    """A test with a throwaway project directory (path has a space and non-ASCII)."""

    def setUp(self):
        self._base = tempfile.mkdtemp(prefix="flowreview-test-")
        self.root = os.path.join(self._base, "proj é中")
        os.makedirs(self.root)
        # keep git from discovering an unrelated repository above the temp folder
        self._ceiling = os.environ.get("GIT_CEILING_DIRECTORIES")
        os.environ["GIT_CEILING_DIRECTORIES"] = self._base

    def tearDown(self):
        if self._ceiling is None:
            os.environ.pop("GIT_CEILING_DIRECTORIES", None)
        else:
            os.environ["GIT_CEILING_DIRECTORIES"] = self._ceiling
        remove_tree(self._base)

    def write(self, files):
        write_files(self.root, files)

    def analyze(self, entry, config=None):
        from flowreview.analyzer import analyze
        return analyze(self.root, entry, config)

    def store(self):
        from flowreview.store import Store
        return Store(self.root)

    def save(self, entry, config=None):
        """Analyze, store and re-associate reviews, like `analyze` on the CLI."""
        from flowreview import reviews
        snap = self.analyze(entry, config)
        store = self.store()
        store.save_snapshot(snap)
        reviews.reassociate(store, snap["entry"]["key"], snap)
        return snap

    def cli(self, *args, stdin=None, expect_ok=True):
        cmd = [sys.executable, "-I", CLI, "--root", self.root] + list(args)
        data = json.dumps(stdin).encode("utf-8") if stdin is not None else None
        proc = subprocess.run(cmd, input=data, capture_output=True, cwd=self._base)
        text = proc.stdout.decode("utf-8")
        try:
            out = json.loads(text)
        except ValueError:
            self.fail("CLI did not print JSON.\nstdout: %s\nstderr: %s"
                      % (text[:2000], proc.stderr.decode("utf-8", "replace")[:2000]))
        if expect_ok:
            self.assertTrue(out.get("ok"), out)
            self.assertEqual(proc.returncode, 0)
        else:
            self.assertFalse(out.get("ok"), out)
            self.assertEqual(proc.returncode, 1)
        return out


def by_label(snapshot, label, flow=None):
    hits = [n for n in snapshot["nodes"]
            if n["label"] == label and (flow is None or n["flow"] == flow)]
    if len(hits) != 1:
        raise AssertionError("expected one node labelled %r, found %d: %s"
                             % (label, len(hits), [n["label"] for n in snapshot["nodes"]]))
    return hits[0]


def starts(snapshot, prefix, flow=None):
    hits = [n for n in snapshot["nodes"]
            if n["label"].startswith(prefix) and (flow is None or n["flow"] == flow)]
    if len(hits) != 1:
        raise AssertionError("expected one node starting with %r, found %d: %s"
                             % (prefix, len(hits), [n["label"] for n in snapshot["nodes"]]))
    return hits[0]


def data_edges(snapshot, to_id):
    """{(label of defining node, variable)} for the data edges into a node."""
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    return {(nodes[e["from"]]["label"], v) for e in snapshot["edges"]
            if e["kind"] == "data" and e["to"] == to_id for v in e["vars"]}
