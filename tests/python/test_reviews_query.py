import os
import unittest

from helpers import ProjectCase, by_label, starts
from flowreview import context, query, reviews, runs
from flowreview.model import FlowReviewError

SRC = """
    def split(rows):
        return rows[:3], rows[3:]

    def impute(train, test):
        med = sorted(train)[len(train) // 2]
        return [med if t is None else t for t in test]

    def run(rows):
        train, test = split(rows)
        filled = impute(train, test)
        return sum(filled)
"""


class ReviewCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"m.py": SRC})
        self.snap = self.save("m.py::run")
        self.g = self.snap["graphVersion"]
        self.med = starts(self.snap, "med = sorted")["id"]
        self.site = by_label(self.snap, "impute")["id"]

    def add(self, node=None, kind="decision", content="Only the training set may be used to fit.",
            author="human:ana", **kw):
        kw.setdefault("human", author.startswith("human:"))
        return reviews.add(self.store(), "m.py::run", "node", node or self.med, kind, content,
                           author, **kw)


class ReviewRecordTests(ReviewCase):
    def test_record_is_bound_to_node_and_version(self):
        rec = self.add(status="confirmed")
        self.assertEqual(rec["graphVersion"], self.g)
        self.assertEqual(rec["target"]["id"], self.med)
        self.assertEqual(rec["provenance"], "human_confirmed")
        self.assertEqual(rec["confirmedBy"], "human:ana")
        self.assertEqual(rec["anchor"]["file"], "m.py")
        self.assertEqual(reviews.list_reviews(self.store(), "m.py::run", node=self.med), [rec])

    def test_only_a_person_can_confirm(self):
        store = self.store()
        with self.assertRaises(FlowReviewError) as ctx:
            self.add(author="ai:claude", status="confirmed")
        self.assertEqual(ctx.exception.code, "human-required")
        with self.assertRaises(FlowReviewError):
            self.add(author="human:ana", human=False)      # impersonation from the CLI
        ai = self.add(kind="conclusion", content="Test rows leak into the median.",
                      author="ai:claude")
        self.assertEqual((ai["status"], ai["provenance"], ai["proposed"]),
                         ("open", "ai_inference", True))
        with self.assertRaises(FlowReviewError):
            reviews.confirm(store, ai["id"], "ai:claude")
        with self.assertRaises(FlowReviewError):
            reviews.confirm(store, ai["id"], "human:ana", human=False)
        done = reviews.confirm(store, ai["id"], "human:ana", human=True)
        self.assertEqual((done["status"], done["provenance"], done["author"]),
                         ("confirmed", "human_confirmed", "ai:claude"))
        with self.assertRaises(FlowReviewError):   # an AI cannot withdraw or rewrite it
            reviews.update(store, ai["id"], "ai:claude", status="open")
        with self.assertRaises(FlowReviewError):
            reviews.update(store, ai["id"], "ai:claude", content="changed my mind")
        self.assertEqual(len(done["history"]), 2)

    def test_cli_enforces_the_same_rule(self):
        out = self.cli("review", "add", "--target", "node:" + self.med, "--kind", "question",
                       "--author", "ai:codex", "--content", "Does the test set take part?")
        rid = out["review"]["id"]
        self.assertEqual(self.cli("review", "confirm", rid, "--author", "ai:codex",
                                  expect_ok=False)["error"]["code"], "human-required")
        self.assertEqual(self.cli("review", "add", "--target", "node:" + self.med,
                                  "--author", "human:me", "--content", "x",
                                  expect_ok=False)["error"]["code"], "human-required")
        ok = self.cli("review", "confirm", rid, "--human", "--by", "ana")
        self.assertEqual(ok["review"]["confirmedBy"], "human:ana")
        payload = {"target": "node:" + self.med, "kind": "decision", "status": "confirmed",
                   "content": "仅允许训练集参与拟合", "human": True, "by": "ana"}
        saved = self.cli("--stdin", "review", "add", stdin=payload)["review"]
        self.assertEqual(saved["content"], "仅允许训练集参与拟合")
        listed = self.cli("review", "list", "--node", self.med)["reviews"]
        self.assertEqual(len(listed), 2)

    def test_validation(self):
        for kw, code in ((dict(kind="rumour"), "review-invalid"), (dict(content="  "), "review-invalid"),
                         (dict(node="n_missing"), "target-missing"),
                         (dict(author="somebody"), "author-invalid")):
            with self.assertRaises(FlowReviewError) as ctx:
                self.add(**kw)
            self.assertEqual(ctx.exception.code, code)


class ReassociationTests(ReviewCase):
    def test_record_survives_line_shifts_and_flags_changed_target(self):
        rec = self.add(status="confirmed")
        self.write({"m.py": "# moved down\n\n" + __import__("textwrap").dedent(SRC)})
        self.save("m.py::run")
        now = reviews.list_reviews(self.store(), "m.py::run")[0]
        self.assertEqual(now["target"]["id"], rec["target"]["id"])
        self.assertEqual((now["link"]["state"], now["link"]["targetChanged"]), ("attached", False))
        self.write({"m.py": SRC.replace("sorted(train)", "sorted(train + test)")})
        snap = self.save("m.py::run")
        now = reviews.list_reviews(self.store(), "m.py::run")[0]
        self.assertEqual((now["link"]["state"], now["link"]["targetChanged"]), ("attached", True))
        self.assertEqual(now["graphVersion"], self.g)               # written for the old version
        self.assertEqual(now["link"]["graphVersion"], snap["graphVersion"])
        self.assertEqual(now["status"], "confirmed")                # history is kept, not reset

    def test_unambiguous_move_is_relinked_automatically(self):
        self.add()
        # same statement, now inside a renamed function: the path (and id) changes
        self.write({"m.py": SRC.replace("def impute(", "def fill_missing(")
                    .replace("impute(train, test)", "fill_missing(train, test)")})
        snap = self.save("m.py::run")
        new_id = starts(snap, "med = sorted")["id"]
        self.assertNotEqual(new_id, self.med)
        now = reviews.list_reviews(self.store(), "m.py::run")[0]
        self.assertEqual(now["link"]["state"], "attached")
        self.assertEqual(now["target"]["id"], new_id)
        self.assertEqual(now["target"]["previousIds"], [self.med])
        self.assertEqual(now["history"][-1]["action"], "auto-relink")
        self.assertEqual(reviews.list_reviews(self.store(), "m.py::run", node=self.med), [now])

    def test_ambiguous_split_waits_for_a_person(self):
        self.add()
        split_src = SRC.replace(
            "    def impute(train, test):\n        med = sorted(train)[len(train) // 2]\n",
            "    def impute_a(train, test):\n        med = sorted(train)[len(train) // 2]\n"
            "        return [med if t is None else t for t in test]\n\n"
            "    def impute(train, test):\n        med = sorted(train)[len(train) // 2 - 1]\n")
        self.write({"m.py": split_src.replace("filled = impute(train, test)",
                                              "filled = impute(train, impute_a(train, test))")})
        snap = self.save("m.py::run")
        now = reviews.list_reviews(self.store(), "m.py::run")[0]
        # the old id still exists (same path) but its code changed: attached + flagged
        self.assertEqual(now["link"]["state"], "attached")
        self.assertTrue(now["link"]["targetChanged"])
        # now remove the original function entirely: two similar candidates remain -> manual
        twin = SRC.replace(
            "    def impute(train, test):\n        med = sorted(train)[len(train) // 2]\n",
            "    def first(train, test):\n        med = sorted(train)[len(train) // 2]\n"
            "        return [med if t is None else t for t in test]\n\n"
            "    def second(train, test):\n        med = sorted(train)[len(train) // 2]\n")
        self.write({"m.py": twin.replace("filled = impute(train, test)",
                                         "filled = first(train, second(train, test))")})
        snap = self.save("m.py::run")
        now = reviews.list_reviews(self.store(), "m.py::run")[0]
        self.assertEqual(now["link"]["state"], "needs_relink")
        self.assertEqual(len(now["link"]["candidates"]), 2)
        self.assertIn("identical code", now["link"]["reason"])
        self.assertEqual(now["target"]["id"], self.med)            # untouched until someone decides
        pick = now["link"]["candidates"][0]["id"]
        done = reviews.relink(self.store(), now["id"], pick, "human:ana", human=True)
        self.assertEqual((done["link"]["state"], done["target"]["id"]), ("attached", pick))
        self.assertEqual(done["history"][-1]["action"], "relink")
        status = query.status(self.store(), "m.py::run")["entries"][0]
        self.assertEqual(status["reviews"]["needsRelink"], [])
        self.assertTrue(snap)

    def test_deleted_target_is_orphaned_not_dropped(self):
        self.add()
        self.write({"m.py": "def run(rows):\n    return len(rows)\n"})
        self.save("m.py::run")
        now = reviews.list_reviews(self.store(), "m.py::run")[0]
        self.assertEqual(now["link"]["state"], "orphaned")
        self.assertEqual(now["content"], "Only the training set may be used to fit.")
        status = query.status(self.store(), "m.py::run")["entries"][0]
        self.assertEqual(len(status["reviews"]["needsRelink"]), 1)


class QueryTests(ReviewCase):
    def test_neighbors_and_outline(self):
        nb = query.neighbors(self.snap, self.site, "both", "data", 1)
        self.assertEqual([(u["label"], u["vars"]) for u in nb["upstream"]],
                         [("split", ["train", "test"])])
        self.assertEqual([d["label"] for d in nb["downstream"]], ["return sum(filled)"])
        calls = query.neighbors(self.snap, self.site, "down", "call", 2)["downstream"]
        self.assertEqual(calls[0]["label"], "impute(train, test)")
        out = query.outline(self.snap)
        self.assertEqual([c["label"] for c in out["tree"]["children"]],
                         ["split", "impute", "return sum(filled)"])
        self.assertEqual(query.outline(self.snap, "impute")["tree"]["kind"], "entry")
        with self.assertRaises(FlowReviewError):
            query.neighbors(self.snap, "n_missing")

    def test_evidence_states_what_is_missing(self):
        ev = query.evidence(self.store(), "m.py::run", self.med)
        self.assertEqual(ev["runs"]["state"], "unobserved")
        self.assertIn("not the same as not executed", ev["runs"]["note"])
        self.assertEqual(ev["change"]["status"], "unknown")
        self.assertEqual(ev["static"]["provenance"], "static")
        self.add(status="confirmed")
        self.add(kind="ai_inference", content="looks leaky", author="ai:claude")
        runs.import_run(self.store(), {"schema": "flowreview.run/1", "runId": "r_1",
                                       "graphVersion": self.g,
                                       "observations": [{"node": self.med,
                                                         "outputs": {"med": {"repr": "2", "digest": "x"}}}]})
        ev = query.evidence(self.store(), "m.py::run", self.med)
        self.assertEqual(ev["runs"]["state"], "observed")
        self.assertEqual(len(ev["reviews"]["humanConfirmed"]), 1)
        self.assertEqual(len(ev["reviews"]["aiInference"]), 1)
        self.assertEqual(ev["reviews"]["human"], [])

    def test_status_lets_a_fresh_session_resume(self):
        self.store().confirm_baseline("m.py::run", None, "human:ana", "train-median baseline")
        note = self.add(status="confirmed")
        self.write({"m.py": SRC.replace("sorted(train)", "sorted(train + test)")})
        new = self.save("m.py::run")
        # a brand-new process reads only the store
        st = self.cli("status")["entries"][0]
        self.assertEqual(st["baseline"]["graphVersion"], self.g)
        self.assertEqual(st["baseline"]["note"], "train-median baseline")
        self.assertEqual(st["currentGraph"], new["graphVersion"])
        changed = st["changesSinceBaseline"]["nodes"]
        self.assertEqual([(c["label"], c["status"], c["verification"]) for c in changed],
                         [("med = sorted(train + test)[len(train) // 2]", "changed", "pending")])
        self.assertEqual(st["changesSinceBaseline"]["pendingVerification"], [self.med])
        self.assertEqual([r["id"] for r in st["reviews"]["confirmed"]], [note["id"]])
        self.assertEqual([r["id"] for r in st["reviews"]["targetChangedSinceWritten"]], [note["id"]])
        readme = os.path.join(self.root, ".flowreview", "README.md")
        self.assertFalse(os.path.exists(readme))      # written by the CLI's analyze only
        self.cli("analyze", "--entry", "m.py::run")
        with open(readme, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("status", text)
        self.assertIn("[[fr:node:", text)

    def test_bundle_has_everything_the_canvas_needs(self):
        self.store().confirm_baseline("m.py::run", None, "human:ana")
        self.add()
        b = self.cli("bundle")["bundle"]
        self.assertEqual(sorted(b), ["checks", "codeVersionLabel", "diff", "discussions", "entry",
                                     "experiments", "graphVersion", "isBaseline", "isCurrent",
                                     "requests", "reviews", "rules", "runs", "scenarios", "snapshot", "versions"])
        self.assertEqual(b["rules"], [])
        self.assertTrue(b["isCurrent"] and b["isBaseline"])
        self.assertTrue(b["diff"]["summary"]["identical"])
        old = self.cli("bundle", "--version", self.g)["bundle"]
        self.assertEqual(old["snapshot"]["graphVersion"], self.g)
        self.assertEqual(self.cli("bundle", "--version", "g_nope", expect_ok=False)["error"]["code"],
                         "snapshot-missing")


class ContextTests(ReviewCase):
    def test_tokens_round_trip(self):
        token = context.format_ref("node", self.med, self.g, "impute [median]")
        self.assertEqual(token, "[[fr:node:%s@%s|impute [median)]]" % (self.med, self.g))
        text = "See %s and [[fr:run:r_1]] and [[fr:obs:r_1/%s]]; not [[fr:bogus:x]]." % (token, self.med)
        refs = context.parse_refs(text)
        self.assertEqual([(r["type"], r["id"], r["graphVersion"]) for r in refs],
                         [("node", self.med, self.g), ("run", "r_1", None),
                          ("obs", "r_1/" + self.med, None)])
        self.assertEqual(text[refs[0]["start"]:refs[0]["end"]], token)

    def test_resolve_ok_stale_and_missing(self):
        store = self.store()
        ok = context.resolve(store, "[[fr:node:%s@%s]]" % (self.med, self.g))
        self.assertEqual((ok["status"], ok["isCurrent"], ok["node"]["line"]), ("ok", True, 5))
        self.assertEqual(context.resolve(store, "[[fr:node:%s]]" % self.med)["graphVersion"], self.g)
        self.write({"m.py": SRC.replace("sorted(train)", "sorted(train + test)")})
        new = self.save("m.py::run")
        stale = context.resolve(store, "[[fr:node:%s@%s]]" % (self.med, self.g))
        self.assertEqual(stale["status"], "stale")
        self.assertEqual(stale["current"], {"exists": True, "changed": True})
        self.assertEqual(stale["graphVersion"], self.g)        # still opens the historical graph
        self.assertEqual(stale["currentGraph"], new["graphVersion"])
        for token, text in (("[[fr:node:n_nope@%s]]" % self.g, "does not exist"),
                            ("[[fr:node:%s@g_000000]]" % self.med, "not in this store"),
                            ("[[fr:run:r_nope]]", "not in this store"),
                            ("[[fr:review:rv_nope]]", "not in this store")):
            res = context.resolve(store, token)
            self.assertEqual(res["status"], "missing", token)
            self.assertIn(text, res["message"])
        self.assertEqual(context.resolve(store, "plain text")["status"], "invalid")
        out = self.cli("resolve", "--text", "a [[fr:graph:%s]] b [[fr:node:n_x]]" % self.g)
        self.assertEqual([r["status"] for r in out["references"]], ["stale", "missing"])

    def test_context_is_local_previewable_and_names_gaps(self):
        store = self.store()
        store.confirm_baseline("m.py::run", None, "human:ana")
        self.add(status="confirmed")
        self.write({"m.py": SRC.replace("sorted(train)", "sorted(train + test)")})
        new = self.save("m.py::run")
        res = context.build(store, "m.py::run", [self.med], "Does the test set take part in the estimate?")
        md = res["markdown"]
        self.assertIn("**Question:** Does the test set take part in the estimate?", md)
        self.assertIn("[[fr:node:%s@%s]]" % (self.med, new["graphVersion"]), md)
        self.assertIn("med = sorted(train + test)[len(train) // 2]", md)
        self.assertIn("Change vs baseline: **changed** (code)", md)
        self.assertIn("Implementation changed, behavior not yet verified", md)
        self.assertIn("code at baseline", md)
        self.assertIn("human-confirmed", md)
        self.assertIn("## Evidence gaps", md)
        self.assertEqual(len(res["gaps"]), 2)
        self.assertFalse(res["stats"]["containsRawData"])
        self.assertNotIn("def split", md)                       # local: not the whole file
        lean = context.build(store, "m.py::run", [self.med], "q", options={"includeCode": False})
        self.assertNotIn("```python", lean["markdown"])
        with self.assertRaises(FlowReviewError):
            context.build(store, "m.py::run", [], "q")
        with self.assertRaises(FlowReviewError):
            context.build(store, "m.py::run", ["n_missing"], "q")

    def test_context_with_runs_and_saved_discussion(self):
        store = self.store()
        for rid, med in (("r_a", 2), ("r_b", 5)):
            runs.import_run(store, {"schema": "flowreview.run/1", "runId": rid, "label": rid,
                                    "graphVersion": self.g, "inputs": {"file": "fixed.csv"},
                                    "observations": [{"node": self.med, "firstSeq": 1,
                                                      "outputs": {"med": {"repr": str(med), "digest": str(med)}}}]})
        out = self.cli("context", "--select", self.med, "--question", "why?", "--run", "r_a,r_b",
                       "--save")
        md = out["markdown"]
        self.assertIn("`med` = 2 (digest=2)", md)
        self.assertIn("Earliest observed difference: `med = sorted(train)[len(train) // 2]`", md)
        self.assertIn("[[fr:obs:r_a/%s]]" % self.med, md)
        self.assertEqual(out["gaps"], [])
        disc = self.cli("--stdin", "discussion", "save", out["discussion"], stdin={
            "answer": "The median differs at [[fr:node:%s@%s]]; see [[fr:run:r_zzz]]." % (self.med, self.g),
            "author": "ai:claude"})["discussion"]
        self.assertEqual(disc["provenance"], "ai_inference")
        self.assertEqual([r["status"] for r in disc["refs"]], ["ok", "missing"])
        self.assertEqual(len(self.cli("discussion", "list")["discussions"]), 1)


class ExperimentTests(ReviewCase):
    def test_plan_runs_expectation_and_regression_export(self):
        store = self.store()
        for rid, med in (("r_a", 2), ("r_b", 5)):
            runs.import_run(store, {"schema": "flowreview.run/1", "runId": rid,
                                    "graphVersion": self.g, "inputs": {"file": "fixed.csv"},
                                    "params": {"seed": 0}, "result": {"repr": str(med * 10)},
                                    "observations": [{"node": self.med,
                                                      "outputs": {"med": {"repr": str(med), "digest": str(med),
                                                                          "type": "int"}}}]})
        exp = self.cli("experiment", "save", "--node", self.med, "--author", "ai:claude",
                       "--title", "Median from train only vs all rows",
                       "--replace", "median source: train -> train+test",
                       "--keep-fixed", "same CSV, same split seed",
                       "--criteria", "imputed values and final mean")["experiment"]
        self.assertEqual(exp["status"], "planned")
        exp = self.cli("experiment", "save", exp["id"], "--author", "ai:claude",
                       "--run-a", "r_a", "--run-b", "r_b")["experiment"]
        self.assertEqual(exp["status"], "runs-attached")
        self.assertEqual(self.cli("experiment", "export", exp["id"], expect_ok=False)["error"]["code"],
                         "human-required")
        self.assertEqual(self.cli("experiment", "confirm", exp["id"], "--author", "ai:claude",
                                  "--expectation", "median is 2", expect_ok=False)["error"]["code"],
                         "human-required")
        done = self.cli("experiment", "confirm", exp["id"], "--human", "--by", "ana",
                        "--expectation", "The median must come from the training rows: 2.",
                        "--expected-run", "r_a")["experiment"]
        self.assertEqual(done["status"], "confirmed")
        check = self.cli("experiment", "export", exp["id"])["regressionCheck"]
        self.assertEqual(check["schema"], "flowreview.regression-check/1")
        self.assertEqual(check["expect"]["nodeOutputs"], {"med": {"digest": "2", "repr": "2", "type": "int"}})
        self.assertEqual(check["given"]["inputs"], {"file": "fixed.csv"})
        self.assertEqual(check["basis"]["confirmedBy"], "human:ana")
        self.assertIn("recorded inputs and parameters only", check["scope"])
        self.assertTrue(os.path.isfile(check["exportedTo"]))
        self.assertEqual(self.cli("experiment", "save", "--node", "n_missing", "--author", "ai:x",
                                  expect_ok=False)["error"]["code"], "target-missing")


if __name__ == "__main__":
    unittest.main()
