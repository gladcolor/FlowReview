"""The project overview: entries, inputs, outputs, behaviour and parts found by
scanning a project, without running it; and the notes kept beside them."""

import os
import unittest

from helpers import ProjectCase

FILES = {
    "README.md": """
        # Toy

        A toy pipeline that loads rows, cleans them and writes them out again, for testing the scan.
        """,
    "pyproject.toml": """
        [project]
        name = "toy"

        [project.scripts]
        toy = "pkg.cli:main"
        """,
    "pkg/__init__.py": '"""Toy pipeline."""\n',
    "pkg/core.py": '''
        """Loading, cleaning and writing rows."""
        import json
        import os

        import numpy as np


        def load(path):
            with open(path) as f:
                return json.load(f)


        def clean(rows):
            return [r for r in rows if r]


        def run(path, out="out.json", strict=False):
            """Run the whole thing. Then some detail nobody reads."""
            rows = clean(load(path))
            mode = os.environ.get("TOY_MODE", "fast")
            if strict and mode == "fast":
                rows = np.asarray(rows).tolist()
            with open(out, "w") as f:
                json.dump(rows, f)
            return len(rows)


        def _unused_helper():
            return 1


        def orphan(x):
            return x
        ''',
    "pkg/cli.py": '''
        import argparse

        from .core import run


        def main(argv=None):
            """Command line of the toy."""
            p = argparse.ArgumentParser()
            p.add_argument("--path", help="input file")
            p.add_argument("--strict", action="store_true")
            args = p.parse_args(argv)
            return run(args.path, strict=args.strict)


        if __name__ == "__main__":
            main()
        ''',
    "pkg/consts.py": '''
        LIMIT = 3
        NAMES = ("a", "b")
        ''',
    "tests/test_core.py": '''
        from pkg.core import run


        def test_run():
            assert run("x") == 0
        ''',
    "boom.py": '''
        print("this file must never be run by a scan")
        raise SystemExit(1)
        ''',
}


class Scan(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write(FILES)

    def scan(self, **kw):
        from flowreview import scan
        return scan.scan(self.root, **kw)

    def test_entries_are_found_and_ranked(self):
        d = self.scan()
        keys = [e["entry"] for e in d["entries"]]
        self.assertEqual(keys[0], "pkg/cli.py::main")
        first = d["entries"][0]
        self.assertEqual([w["kind"] for w in first["why"]], ["command", "run", "root"])
        self.assertEqual(first["why"][0]["arg"], "toy")
        self.assertEqual(first["why"][1]["arg"], "pkg/cli.py")
        self.assertEqual(first["doc"], "Command line of the toy.")
        self.assertEqual(first["signature"], [{"name": "argv", "default": "None"}])
        self.assertGreaterEqual(first["reach"]["functions"], 4)       # main, run, load, clean
        # a function something else calls is not an entry; a private or test function is not listed
        self.assertNotIn("pkg/core.py::run", keys)
        self.assertNotIn("pkg/core.py::_unused_helper", keys)
        self.assertFalse(any(k.startswith("tests/") for k in keys))
        # a function nothing calls is listed, after the real entry
        self.assertIn("pkg/core.py::orphan", keys)
        # a file of constants is not a script; a file whose top level does things is
        self.assertNotIn("pkg/consts.py", keys)
        self.assertIn("boom.py", keys)
        self.assertEqual([e["kind"] for e in d["entries"] if e["entry"] == "boom.py"], ["script"])

    def test_what_it_takes_in_and_produces(self):
        d = self.scan()
        first = d["entries"][0]
        self.assertTrue(first["analysis"]["ok"])
        self.assertEqual(first["analysis"]["functions"], 4)
        self.assertEqual(first["analysis"]["returns"], ["return run(…)"])
        self.assertEqual([a["name"] for a in d["inputs"]["arguments"]], ["--path", "--strict"])
        self.assertEqual(d["inputs"]["arguments"][0]["help"], "input file")
        reads = {(r["api"], r["target"]) for r in d["inputs"]["files"]}
        writes = {(r["api"], r["target"]) for r in d["outputs"]["files"]}
        self.assertIn(("open", "path"), reads)
        self.assertIn(("open", "out"), writes)
        where = [r for r in d["outputs"]["files"] if r["api"] == "open"][0]["where"][0]
        self.assertEqual((where["file"], where["function"]), ("pkg/core.py", "run"))
        self.assertEqual([(e["name"], e["default"]) for e in d["behavior"]["env"]], [("TOY_MODE", "fast")])
        self.assertEqual([lib["name"] for lib in d["behavior"]["libraries"]], ["numpy"])

    def test_what_it_is_and_what_it_is_made_of(self):
        d = self.scan()
        self.assertEqual(d["about"]["source"], "README.md")
        self.assertTrue(d["about"]["text"].startswith("A toy pipeline that loads rows"))
        self.assertEqual(d["project"]["files"], 6)
        parts = {p["file"]: p for p in d["parts"]}
        self.assertEqual(sorted(parts), ["boom.py", "pkg/__init__.py", "pkg/cli.py", "pkg/consts.py", "pkg/core.py"])
        self.assertEqual(parts["pkg/core.py"]["doc"], "Loading, cleaning and writing rows.")
        self.assertEqual(parts["pkg/core.py"]["functions"], 5)

    def test_nothing_is_run_or_written(self):
        before = sorted(os.listdir(self.root))
        out = self.cli("overview")["overview"]
        self.assertEqual(out["entries"][0]["entry"], "pkg/cli.py::main")
        self.assertEqual(out["entries"][0]["analyzed"], False)
        self.assertEqual(out["notes"], [])
        self.assertEqual(sorted(os.listdir(self.root)), before, "a scan leaves the project as it was: no store, no cache")

    def test_a_broken_file_is_reported_not_fatal(self):
        self.write({"pkg/broken.py": "def oops(:\n    pass\n"})
        d = self.scan()
        self.assertEqual([e["file"] for e in d["project"]["parseErrors"]], ["pkg/broken.py"])
        self.assertEqual(d["entries"][0]["entry"], "pkg/cli.py::main")

    def test_notes_are_kept_with_their_author(self):
        self.cli("analyze", "--entry", "pkg/cli.py::main")
        ai = self.cli("--stdin", "overview", "note", stdin={
            "section": "about", "content": "Loads rows, drops the empty ones, writes the rest.", "author": "ai:bot"})["note"]
        mine = self.cli("--stdin", "overview", "note", stdin={
            "section": "entries", "subject": "pkg/cli.py::main", "content": "The only way in.",
            "human": True, "by": "ann"})["note"]
        out = self.cli("overview")["overview"]
        self.assertEqual(out["entries"][0]["analyzed"], True)
        self.assertEqual([(n["section"], n["author"]) for n in out["notes"]],
                         [("about", "ai:bot"), ("entries", "human:ann")])
        # saying it again replaces what the same author said there
        self.cli("--stdin", "overview", "note", stdin={"section": "about", "content": "Better.", "author": "ai:bot"})
        notes = self.cli("overview")["overview"]["notes"]
        self.assertEqual(sorted(n["content"] for n in notes), ["Better.", "The only way in."])
        # an assistant does not remove a person's note; a person removes either
        err = self.cli("overview", "unnote", mine["id"], "--author", "ai:bot", expect_ok=False)
        self.assertEqual(err["error"]["code"], "human-required")
        self.cli("overview", "unnote", mine["id"], "--human", "--by", "ann")
        self.assertEqual(len(self.cli("overview")["overview"]["notes"]), 1)
        err = self.cli("--stdin", "overview", "note", stdin={"section": "nonsense", "content": "x", "author": "ai:bot"},
                       expect_ok=False)
        self.assertEqual(err["error"]["code"], "note-invalid")
        self.assertNotEqual(ai["id"], mine["id"])


if __name__ == "__main__":
    unittest.main()
