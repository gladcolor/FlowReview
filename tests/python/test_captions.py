"""Captions: one line on what a step does, where the source does not say."""

import unittest

from helpers import ProjectCase

FILES = {
    "job.py": '''
        def load(path):
            """Read the rows of a file."""
            return [1.0, None, 3.0]


        def run(path, scale=2):
            rows = load(path)
            # drop the gaps
            kept = [v for v in rows if v is not None]
            total = sum(kept) * scale
            if total > 10:
                total = 10
            return total
    ''',
}

ENTRY = "job.py::run"


class Captions(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write(FILES)
        self.version = self.cli("analyze", "--entry", ENTRY)["graphVersion"]

    def nodes(self):
        return {n["label"]: n for n in self.cli("graph", "--entry", ENTRY)["snapshot"]["nodes"]}

    def missing(self):
        return self.cli("caption", "list", "--entry", ENTRY)["captions"]

    def test_what_says_nothing_is_listed_and_can_be_said(self):
        got = self.missing()
        labels = [s["label"] for s in got["steps"]]
        # the call has its function's docstring and one statement has a comment: they are not asked about
        self.assertNotIn("load", labels)
        self.assertNotIn("kept = [v for v in rows if v is not None]", labels)
        self.assertIn("total = sum(kept) * scale", labels)
        self.assertEqual(got["flow"], "run")
        self.assertEqual(got["without"], len(got["steps"]))
        self.assertLess(got["without"], got["total"])
        step = next(s for s in got["steps"] if s["label"].startswith("total = sum"))
        self.assertEqual((step["title"], step["reads"]), ("", ["kept", "scale"]))

        out = self.cli("--stdin", "caption", "set", "--entry", ENTRY, stdin={
            "author": "ai:codex",
            "captions": [{"id": step["id"], "text": "Add up  the kept rows\nand scale the sum."},
                         {"id": "n_nope", "text": "x"}, {"id": step["id"].replace(step["id"], self.nodes()["load"]["id"]), "text": ""}]})
        self.assertEqual(out["written"], [step["id"]])
        self.assertEqual(sorted(r["why"] for r in out["refused"]), ["not a node of this graph", "the caption is empty"])
        node = self.nodes()["total = sum(kept) * scale"]
        self.assertEqual((node["title"], node["titleBasis"], node["titleBy"]),
                         ("Add up the kept rows and scale the sum.", "ai", "ai:codex"))
        self.assertNotIn("titleStale", node)
        # it is an overlay: same graph, and no longer among what says nothing
        self.assertEqual(self.cli("entries")["entries"][0]["current"], self.version)
        self.assertNotIn(step["id"], [s["id"] for s in self.missing()["steps"]])
        self.assertIn(step["id"], [s["id"] for s in self.cli("caption", "list", "--entry", ENTRY, "--all")["captions"]["steps"]])
        # the canvas gets it with the graph
        bundle = self.cli("bundle", "--entry", ENTRY)["bundle"]
        self.assertEqual(next(n for n in bundle["snapshot"]["nodes"] if n["id"] == step["id"])["titleBasis"], "ai")

    def test_the_source_is_not_talked_over_and_a_person_has_the_last_word(self):
        nodes = self.nodes()
        commented = nodes["kept = [v for v in rows if v is not None]"]
        call = nodes["load"]
        plain = nodes["return total"]
        self.assertEqual((commented["title"], commented["titleBasis"]), ("drop the gaps", "comment"))
        self.cli("--stdin", "caption", "set", "--entry", ENTRY, stdin={"author": "ai:codex", "captions": [
            {"id": commented["id"], "text": "Keep the rows that have a value."},
            {"id": call["id"], "text": "Load everything."},
            {"id": plain["id"], "text": "Hand back the capped total."}]})
        nodes = self.nodes()
        # where the source speaks, the assistant's line is kept aside
        self.assertEqual(nodes[commented["label"]]["title"], "drop the gaps")
        self.assertEqual(nodes[commented["label"]]["captionAside"]["text"], "Keep the rows that have a value.")
        self.assertEqual(nodes["load"]["title"], "Read the rows of a file.")
        self.assertEqual(nodes["return total"]["titleBasis"], "ai")
        # a person's caption is shown instead, and what the source said is kept beside it
        self.cli("caption", "set", commented["id"], "--entry", ENTRY, "--text", "Rows without a value are left out.",
                 "--human", "--by", "ann")
        node = self.nodes()[commented["label"]]
        self.assertEqual((node["title"], node["titleBasis"], node["titleBy"]),
                         ("Rows without a value are left out.", "manual", "human:ann"))
        self.assertEqual(node["titleSource"], {"text": "drop the gaps", "basis": "comment"})
        # an assistant cannot write over it, remove it, or write as a person
        out = self.cli("--stdin", "caption", "set", "--entry", ENTRY, stdin={"author": "ai:codex", "captions": [
            {"id": commented["id"], "text": "Mine now."}]})
        self.assertEqual((out["written"], out["refused"][0]["why"]), ([], "a person wrote the caption of this step"))
        for args in (["caption", "remove", commented["id"], "--entry", ENTRY, "--author", "ai:codex"],
                     ["caption", "set", plain["id"], "--entry", ENTRY, "--text", "x", "--author", "human:ann"]):
            self.assertEqual(self.cli(*args, expect_ok=False)["error"]["code"], "human-required", args)
        # the person takes it back: the source speaks again
        self.cli("caption", "remove", commented["id"], "--entry", ENTRY, "--human", "--by", "ann")
        self.assertEqual(self.nodes()[commented["label"]]["title"], "drop the gaps")
        self.assertEqual(self.cli("caption", "remove", commented["id"], "--entry", ENTRY, "--human", "--by", "ann",
                                  expect_ok=False)["error"]["code"], "caption-missing")

    def test_a_caption_says_when_the_code_under_it_changed(self):
        step = self.nodes()["total = sum(kept) * scale"]
        self.cli("caption", "set", step["id"], "--entry", ENTRY, "--text", "Add up the kept rows and scale the sum.",
                 "--author", "ai:codex")
        self.write({"job.py": FILES["job.py"].replace("sum(kept) * scale", "max(kept) * scale")})
        self.cli("analyze", "--entry", ENTRY)
        moved = [n for n in self.cli("graph", "--entry", ENTRY)["snapshot"]["nodes"] if n.get("titleBasis") == "ai"]
        # the step kept its place, so the caption is still on it, and is said to be about the earlier code
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0]["label"], "total = max(kept) * scale")
        self.assertTrue(moved[0]["titleStale"])

    def test_stages_are_named_as_stages(self):
        ids = [s["id"] for s in self.cli("stage", "list", "--entry", ENTRY)["stages"]["blocks"][0]["steps"]][:2]
        stage = self.cli("stage", "add", "--entry", ENTRY, "--nodes", ",".join(ids), "--title", "Load and clean",
                         "--author", "ai:codex")["stage"]
        out = self.cli("caption", "set", stage["id"], "--entry", ENTRY, "--text", "x", "--author", "ai:codex")
        self.assertEqual(out["written"], [])
        self.assertIn("named as a stage", out["refused"][0]["why"])
        # another function of the graph, by name; and one that is not there
        got = self.cli("caption", "list", "--entry", ENTRY, "--flow", "load", "--all")["captions"]
        self.assertEqual(got["flow"], "load")
        self.assertEqual(self.cli("caption", "list", "--entry", ENTRY, "--flow", "nope", expect_ok=False)["error"]["code"],
                         "flow-missing")


if __name__ == "__main__":
    unittest.main()
