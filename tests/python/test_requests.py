"""Change requests: a behaviour is asked to change on the graph, an assistant
edits the source, and where the request stands is read off the graph."""

import json
import os
import subprocess
import sys
import unittest

from helpers import REPO, ProjectCase

FILES = {
    "pipeline.py": '''
        def load(path):
            """Read the rows."""
            return [1.0, None, 3.0]


        def center(rows, test):
            """Fill the gaps with the median."""
            both = rows + test
            median = sorted(v for v in both if v is not None)[0]
            return [median if v is None else v for v in rows]


        def main(path):
            """Load, fill, report."""
            rows = load(path)
            test = load(path)
            filled = center(rows, test)
            total = sum(filled)
            return total
    ''',
}

ENTRY = "pipeline.py::main"


class Requests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write(FILES)
        self.cli("analyze", "--entry", ENTRY)

    def node(self, label, entry=ENTRY):
        snap = self.cli("graph", "--entry", entry)["snapshot"]
        return next(n for n in snap["nodes"] if n["label"].startswith(label))

    def ask(self, label, text, **more):
        args = ["request", "add", "--entry", ENTRY, "--target", "node:" + self.node(label)["id"], "--content", text]
        args += more.get("who", ["--human", "--by", "ann"])
        return self.cli(*args)["request"]

    def where(self, rid):
        return next(r for r in self.cli("request", "list", "--entry", ENTRY)["requests"] if r["id"] == rid)

    def test_from_asked_to_accepted(self):
        rec = self.ask("median =", "Use the training rows only: the test rows must not take part.")
        self.assertEqual((rec["kind"], rec["status"], rec["proposed"]), ("request", "open", False))
        self.assertEqual(rec["request"]["scope"]["name"], "center")
        self.assertEqual(self.where(rec["id"])["state"], "asked")

        # a person hands it to an assistant: only the extension can say so
        bad = self.cli("request", "handoff", rec["id"], "--to", "codex", "--author", "ai:codex", expect_ok=False)
        self.assertEqual(bad["error"]["code"], "human-required")
        self.cli("request", "handoff", rec["id"], "--to", "codex", "--human", "--by", "ann", "--task", "cache/task.md")
        got = self.where(rec["id"])
        self.assertEqual((got["state"], got["handoff"]["to"]), ("handed", "codex"))

        # the assistant says it is done, and nothing has changed: that is all the state says
        self.cli("request", "report", rec["id"], "--author", "ai:codex", "--content", "Changed `both` to use rows only.")
        got = self.where(rec["id"])
        self.assertEqual((got["state"], got["changed"]), ("reported", False))
        self.assertEqual(got["report"]["by"], "ai:codex")

        # the source changes somewhere else in the function: seen, and not taken for the step
        self.write({"pipeline.py": FILES["pipeline.py"].replace("both = rows + test", "both = rows + test  # all rows\n            both = list(both)")})
        self.cli("analyze", "--entry", ENTRY)
        self.assertEqual(self.where(rec["id"])["state"], "nearby")
        near = self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][rec["id"]]["since"]
        self.assertNotIn(rec["target"]["id"], [s["id"] for s in near["steps"]], "the step itself is as it was")
        self.assertTrue(any(s["status"] == "added" for s in near["steps"]), near["steps"])

        # the step itself changes
        self.write({"pipeline.py": FILES["pipeline.py"].replace("for v in both if", "for v in rows if")})
        out = self.cli("analyze", "--entry", ENTRY)
        got = self.where(rec["id"])
        self.assertEqual((got["state"], got["changed"], got["observedIn"]), ("changed", True, []))
        self.assertEqual(got["currentGraph"], out["graphVersion"])
        self.assertNotEqual(got["graphVersion"], got["currentGraph"], "it remembers the graph it was asked on")

        # the canvas gets the same answer with the graph, and what "nothing else" is judged by:
        # every step that differs from the graph the change was asked on
        bundle = self.cli("bundle", "--entry", ENTRY)["bundle"]
        st = bundle["requests"][rec["id"]]
        self.assertEqual(st["state"], "changed")
        self.assertEqual((st["since"]["from"], st["since"]["to"]), (rec["graphVersion"], out["graphVersion"]))
        self.assertEqual([(s["status"], s["id"]) for s in st["since"]["steps"]], [("changed", rec["target"]["id"])])
        self.assertEqual(st["since"]["more"], 0)
        # the assistant is told the same
        shown = self.cli("request", "show", rec["id"])
        self.assertEqual(shown["state"]["since"]["steps"][0]["id"], rec["target"]["id"])
        self.assertIn("What differs now from the graph this was asked on", shown["text"])
        self.assertIn("the step this is about", shown["text"])
        # and a new session finds it among what is open
        status = self.cli("status", "--entry", ENTRY)["entries"][0]
        self.assertEqual([(r["id"], r["state"]) for r in status["requests"]], [(rec["id"], "changed")])

        # a run of the new graph that observed the step: now there is evidence
        step = self.node("median =")
        run = {"schema": "flowreview.run/1", "runId": "r_after", "label": "after the change", "status": "ok",
               "graphVersion": out["graphVersion"], "entry": {"key": ENTRY},
               "observations": [{"node": step["id"], "status": "ok", "count": 1, "outputs": {}}]}
        self.write({"run_after.json": json.dumps(run)})
        self.cli("run", "import", os.path.join(self.root, "run_after.json"), "--entry", ENTRY)
        got = self.where(rec["id"])
        self.assertEqual((got["state"], got["observedIn"]), ("observed", ["r_after"]))

        # only a person accepts
        bad = self.cli("review", "update", rec["id"], "--status", "resolved", "--author", "ai:codex", expect_ok=False)
        self.assertEqual(bad["error"]["code"], "human-required")
        self.cli("review", "update", rec["id"], "--status", "resolved", "--human", "--by", "ann")
        self.assertEqual(self.where(rec["id"])["state"], "accepted")
        self.assertEqual(self.cli("request", "list", "--entry", ENTRY, "--open")["requests"], [])
        self.assertEqual(self.cli("status", "--entry", ENTRY)["entries"][0]["requests"], [])
        # withdrawn is a state of its own
        self.cli("review", "update", rec["id"], "--status", "superseded", "--human", "--by", "ann")
        self.assertEqual(self.where(rec["id"])["state"], "withdrawn")

    def test_what_an_assistant_is_given(self):
        step = self.node("median =")
        self.cli("review", "add", "--entry", ENTRY, "--target", "node:" + step["id"], "--kind", "decision",
                 "--content", "Only the training rows may take part in the fit.", "--human", "--by", "ann",
                 "--status", "confirmed")
        self.cli("review", "add", "--entry", ENTRY, "--target", "node:" + self.node("both =")["id"],
                 "--kind", "question", "--content", "Why are the test rows added here?", "--author", "ai:claude")
        rec = self.ask("median =", "Take the median of the training rows.\nKeep the result a float.")
        brief = self.cli("request", "show", rec["id"])
        text = brief["text"]
        self.assertIn("> Take the median of the training rows.", text)
        self.assertIn("> Keep the result a float.", text)
        self.assertIn("[[fr:review:%s]]" % rec["id"], text)
        self.assertIn("[[fr:node:%s@%s]]" % (step["id"], brief["graphVersion"]), text)
        self.assertIn("pipeline.py:", text)
        self.assertIn("in `center`", text)
        self.assertIn("median = sorted(v for v in both if v is not None)[0]", text)
        self.assertIn("Reads: both", text)
        # where its values come from, with what they carry
        self.assertIn("Its values come from:", text)
        self.assertIn("carrying both", text)
        self.assertIn("Its results go to:", text)
        # what a person settled on the step is a constraint; an open question is only context
        self.assertIn("Settled by a person", text)
        self.assertIn("Only the training rows may take part in the fit.", text)
        self.assertLess(text.index("Settled by a person"), text.index("Open questions"))
        self.assertNotIn("Why are the test rows added here?", text.split("Open questions")[0])
        self.assertIn("No baseline has been confirmed", text)
        self.assertEqual(brief["state"]["state"], "asked")
        self.assertEqual(len(brief["settled"]), 1)
        # with a baseline it says what else will be looked at
        self.cli("baseline", "confirm", "--entry", ENTRY, "--human", "--by", "ann")
        self.assertIn("every difference from the baseline", self.cli("request", "show", rec["id"])["text"])

    def test_two_requests_in_one_function_and_several_handed_on_together(self):
        a = self.ask("both =", "Do not add the test rows.")
        b = self.ask("median =", "Take the middle value, not the smallest.")
        c = self.ask("total =", "Report the mean, not the sum.")
        listed = {r["id"]: r for r in self.cli("request", "list", "--entry", ENTRY)["requests"]}
        self.assertEqual((listed[a["id"]]["scope"]["name"], listed[c["id"]]["scope"]["name"]), ("center", "main"))
        # one of two in a function, handed on alone: the assistant is told about the other and to leave it
        one = self.cli("request", "show", a["id"])
        self.assertEqual(one["beside"], [b["id"]])
        self.assertIn("## Also asked for in this function", one["text"])
        self.assertIn("`%s` on `median = " % b["id"], one["text"])
        self.assertIn("not part of this task", one["text"])
        self.assertIn("Leave the steps of the requests that are not part of this task as they are", one["text"])
        # the request in another function has nothing beside it
        self.assertEqual(self.cli("request", "show", c["id"])["beside"], [])
        self.assertNotIn("Also asked for", self.cli("request", "show", c["id"])["text"])
        # once it was handed to someone, the other task says to whom
        self.cli("request", "handoff", b["id"], "--to", "claude", "--human", "--by", "ann")
        self.assertIn("handed to claude, not part of this task", self.cli("request", "show", a["id"])["text"])

        # all three as one task: those of one function next to each other, each under its own heading
        many = self.cli("request", "show", ",".join([c["id"], a["id"], b["id"]]))
        self.assertEqual(many["ids"], [a["id"], b["id"], c["id"]], "the two in `center` first, then `main`")
        self.assertEqual(many["entries"], [ENTRY])
        text = many["text"]
        self.assertIn("## 3 changes are asked for", text)
        for n, rec in enumerate((a, b, c), 1):
            self.assertIn("## Change %d of 3: request `%s`" % (n, rec["id"]), text)
        self.assertEqual(text.count("### The change that is asked for"), 3)
        self.assertNotIn("\n## The change that is asked for", text)
        self.assertEqual(text.count("part of this task)"), 2, "each of the two in `center` names the other as part of it")
        self.assertNotIn("not part of this task", text)
        self.assertNotIn("Leave the steps of the requests", text)
        # one id with a comma is still one request, as before
        self.assertEqual(self.cli("request", "show", a["id"] + ",")["request"]["id"], a["id"])
        # a closed request is not handed on
        self.cli("review", "update", c["id"], "--status", "superseded", "--human", "--by", "ann")
        bad = self.cli("request", "show", a["id"] + "," + c["id"], expect_ok=False)
        self.assertEqual(bad["error"]["code"], "request-invalid")
        # and it is no longer something asked for beside another
        self.cli("review", "update", b["id"], "--status", "resolved", "--human", "--by", "ann")
        self.assertEqual(self.cli("request", "show", a["id"])["beside"], [])

    def test_an_assistant_can_only_propose(self):
        rec = self.ask("total =", "Report the mean as well.", who=["--author", "ai:codex"])
        self.assertEqual((rec["author"], rec["proposed"], rec["status"]), ("ai:codex", True, "open"))
        self.assertEqual(self.where(rec["id"])["state"], "asked")
        text = self.cli("request", "show", rec["id"])["text"]
        self.assertIn("proposed by an assistant", text)
        # it cannot close it, or pass it on, or write as a person
        for args in (["review", "update", rec["id"], "--status", "resolved", "--author", "ai:codex"],
                     ["request", "handoff", rec["id"], "--to", "claude", "--author", "ai:codex"],
                     ["request", "report", rec["id"], "--author", "human:ann", "--content", "done"]):
            self.assertEqual(self.cli(*args, expect_ok=False)["error"]["code"], "human-required", args)
        # a report needs words, and a request to report on
        self.assertEqual(self.cli("request", "report", rec["id"], "--author", "ai:codex", "--content", " ",
                                  expect_ok=False)["error"]["code"], "request-invalid")
        other = self.cli("review", "add", "--entry", ENTRY, "--target", "node:" + self.node("total =")["id"],
                         "--kind", "note", "--content", "a note", "--author", "ai:codex")["review"]
        self.assertEqual(self.cli("request", "report", other["id"], "--author", "ai:codex", "--content", "x",
                                  expect_ok=False)["error"]["code"], "request-invalid")

    def test_a_step_that_is_gone(self):
        rec = self.ask("total =", "Drop the total.")
        self.write({"pipeline.py": FILES["pipeline.py"].replace("total = sum(filled)\n            return total", "return filled")})
        self.cli("analyze", "--entry", ENTRY)
        got = self.where(rec["id"])
        self.assertIn(got["state"], ("lost", "changed"))
        # the brief still says what was asked, without a step to show
        text = self.cli("request", "show", rec["id"])["text"]
        self.assertIn("> Drop the total.", text)

    def test_a_request_about_the_whole_graph(self):
        version = self.cli("entries")["entries"][0]["current"]
        rec = self.cli("request", "add", "--entry", ENTRY, "--target", "graph:" + version,
                       "--content", "Add a dry-run switch.", "--human", "--by", "ann")["request"]
        self.assertEqual(self.where(rec["id"])["state"], "asked")
        self.write({"pipeline.py": FILES["pipeline.py"].replace("return total", "return float(total)")})
        self.cli("analyze", "--entry", ENTRY)
        self.assertEqual(self.where(rec["id"])["state"], "changed")
        self.assertIn("> Add a dry-run switch.", self.cli("request", "show", rec["id"])["text"])

    def test_what_else_changed_on_disk_since_a_request_was_handed_on(self):
        """A data file edited, a file left behind: none of that is a step, and it is said all the same."""
        self.write({"data/rows.csv": "a,b\n1,2\n", "notes.txt": "keep\n", "settings.json": "{}\n",
                    ".venv/lib/x.py": "x = 1\n"})
        one = self.ask("median =", "Use the training rows only.")
        two = self.ask("both =", "Do not copy the rows.")
        # handed on together: one note of the project's files for both
        done = self.cli("request", "handoff", one["id"] + "," + two["id"], "--to", "codex", "--human", "--by", "ann")
        self.assertEqual([r["id"] for r in done["requests"]], [one["id"], two["id"]])
        notes = [r["request"]["handoffs"][-1]["files"] for r in done["requests"]]
        self.assertEqual(notes[0], notes[1])
        with open(os.path.join(self.root, ".flowreview", "manifests", notes[0] + ".json"), encoding="utf-8") as f:
            note = json.load(f)
        # the store, hidden folders and caches are not the project's files
        self.assertEqual(sorted(note["files"]), ["data/rows.csv", "notes.txt", "pipeline.py", "settings.json"])
        state = lambda rid=one["id"]: self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][rid]
        # handed on, and nothing done yet: the question does not arise
        self.assertNotIn("files", state())

        # what an assistant may do on the way: change the step, edit the data, leave output behind, drop a file
        self.write({"pipeline.py": FILES["pipeline.py"].replace("both = rows + test", "both = rows"),
                    "data/rows.csv": "a,b\n1,3\n", "out/check/report.json": "{}\n", "scratch_test.py": "assert True\n"})
        os.remove(os.path.join(self.root, "notes.txt"))
        # a file written again with what it held is not a change
        path = os.path.join(self.root, "settings.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("{}\n")
        os.utime(path, (1, 1))
        self.cli("analyze", "--entry", ENTRY)
        got = state()
        self.assertEqual(got["state"], "nearby")
        disk = got["files"]
        self.assertEqual((disk["added"], disk["changed"], disk["removed"]),
                         (["out/check/report.json", "scratch_test.py"], ["data/rows.csv"], ["notes.txt"]))
        # the source the graph reads shows as steps: it is named apart, and not counted
        self.assertEqual((disk["source"], disk["count"], disk["truncated"]), (["pipeline.py"], 4, False))
        self.assertEqual(state(two["id"])["files"]["added"], disk["added"])
        # whoever made the change reads it where it reads the rest, and is told to clean up
        task = self.cli("request", "show", one["id"])["text"]
        self.assertIn("## Files that differ on disk since this was handed on, beside the steps", task)
        self.assertIn("- added: `scratch_test.py`", task)
        self.assertIn("- changed: `data/rows.csv`", task)
        self.assertIn("- removed: `notes.txt`", task)
        self.assertIn("Source the graph reads, shown as steps above: `pipeline.py`.", task)
        self.assertIn("Remove what was made on the way and is not needed", task)

        # handed on again: what is on disk is still compared with the first time
        self.cli("request", "handoff", one["id"], "--to", "codex", "--human", "--by", "ann")
        self.assertEqual(state()["files"]["added"], disk["added"])
        # put right again: nothing beside the steps
        os.remove(os.path.join(self.root, "scratch_test.py"))
        os.remove(os.path.join(self.root, "out", "check", "report.json"))
        self.write({"data/rows.csv": "a,b\n1,2\n", "notes.txt": "keep\n"})
        disk = state()["files"]
        self.assertEqual((disk["added"], disk["changed"], disk["removed"], disk["count"]), ([], [], [], 0))
        self.assertIn("Nothing beside the source the graph reads.", self.cli("request", "show", one["id"])["text"])
        # a run recorded since the handoff writes its outputs: those files say where they came from
        self.write({"pipeline.py": FILES["pipeline.py"].replace("both = rows + test", "both = rows").replace(
            "total = sum(filled)", 'total = sum(filled)\n            open("report.txt", "w").write(str(total))')})
        self.cli("analyze", "--entry", ENTRY)
        recorder = os.path.join(REPO, "python", "flowreview_record.py")
        call = os.path.join(self._base, "call.json")
        with open(call, "w", encoding="utf-8") as f:
            json.dump({"args": ["x"]}, f)
        ran = subprocess.run([sys.executable, recorder, "--root", self.root, "--entry", ENTRY, "--import",
                              "--run-id", "r_out", "--call-json", "@" + call, "--cwd", self.root],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.write({"stray.txt": "who wrote this?\n"})
        disk = state()["files"]
        self.assertEqual((disk["added"], disk["byRun"], disk["count"], disk["open"]),
                         (["report.txt", "stray.txt"], {"report.txt": "r_out"}, 2, 1))
        task = self.cli("request", "show", one["id"])["text"]
        self.assertIn("- added: `report.txt`, written by the recorded run `r_out`", task)
        self.assertIn("- added: `stray.txt`\n", task)
        os.remove(os.path.join(self.root, "stray.txt"))
        self.assertEqual(state()["files"]["open"], 0)
        self.assertNotIn("Remove what was made on the way", self.cli("request", "show", one["id"])["text"])
        # a request that was never handed on through the extension has no note to compare with
        three = self.ask("total =", "Report the mean.")
        self.write({"pipeline.py": FILES["pipeline.py"].replace("total = sum(filled)", "total = sum(filled) / len(filled)")})
        self.cli("analyze", "--entry", ENTRY)
        self.assertEqual(state(three["id"])["state"], "changed")
        self.assertNotIn("files", state(three["id"]))


if __name__ == "__main__":
    unittest.main()
