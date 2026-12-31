"""What a change amounted to: a run from before it against a run from after, read off the graph."""

import json
import os
import subprocess
import sys
import unittest

from helpers import ProjectCase, REPO

RECORDER = os.path.join(REPO, "python", "flowreview_record.py")

FILES = {
    "job.py": '''
        STATE = {}


        def scale(values, factor):
            return [v * factor for v in values]


        def centre(rows):
            values = sorted(rows)
            middle = values[len(values) // 2]
            STATE["last"] = middle
            return middle


        def tag(label):
            return label.upper()


        def run(factor=2):
            rows = [3.0, 1.0, 2.0, 10.0]
            name = tag("first")
            mid = centre(rows)
            scaled = scale(rows, factor)
            spread = max(scaled) - mid
            note = tag("x%s" % mid)
            seen = STATE.get("last")
            other = tag("second")
            return {"mid": mid, "spread": spread, "note": note, "seen": seen, "other": other, "name": name}
    ''',
}

ENTRY = "job.py::run"
CHANGED = FILES["job.py"].replace("values[len(values) // 2]", "values[(len(values) - 1) // 2]")


class Effect(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write(FILES)
        self.cli("analyze", "--entry", ENTRY)

    def record(self, label, call=None):
        args = [sys.executable, RECORDER, "--root", self.root, "--entry", ENTRY, "--import",
                "--label", label, "--run-id", "r_" + label]
        if call is not None:
            path = os.path.join(self._base, "call.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(call, f)
            args += ["--call-json", "@" + path]
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return "r_" + label

    def snapshot(self):
        return self.cli("graph", "--entry", ENTRY)["snapshot"]

    def node(self, code, snap=None):
        """The step whose source begins with ``code`` (a step that calls a function is labelled by its name)."""
        return next(n for n in (snap or self.snapshot())["nodes"]
                    if n["kind"] != "entry" and (n.get("code") or "").startswith(code))

    def ask(self, label="middle = "):
        return self.cli("request", "add", "--entry", ENTRY, "--target", "node:" + self.node(label)["id"],
                        "--content", "Take the lower of the two middle values.", "--human", "--by", "ann")["request"]

    def change(self, text=CHANGED):
        self.write({"job.py": text})
        self.cli("analyze", "--entry", ENTRY)

    def test_what_moved_and_how_the_graph_relates_it_to_the_change(self):
        self.record("before")
        req = self.ask()
        # nothing has changed yet: the question does not arise
        got = self.cli("request", "effect", req["id"])
        self.assertIsNone(got["effect"])
        self.assertNotIn("effect", self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][req["id"]])

        self.change()
        # changed, and no run of the new graph yet
        got = self.cli("request", "effect", req["id"])["effect"]
        self.assertEqual((got["missing"], got["before"]["runId"], got["after"]), ("after", "r_before", None))

        self.record("after")
        out = self.cli("request", "effect", req["id"])
        eff = out["effect"]
        self.assertEqual((eff["before"]["runId"], eff["after"]["runId"], eff["sameCall"]), ("r_before", "r_after", True))
        self.assertEqual(eff["callDiffers"], [])
        by = {m["id"]: m for m in eff["moved"]}
        nid = lambda code: self.node(code)["id"]
        target = by[nid("middle = ")]
        self.assertEqual(target["label"], "middle = values[(len(values) - 1) // 2]", "as the step reads now")
        self.assertEqual((target["relation"], target["state"]), ("target", "different"))
        self.assertEqual(target["values"], [{"name": "middle", "before": "3.0", "after": "2.0"}])
        self.assertEqual(eff["target"]["state"], "different")
        # what takes its value, what holds it, the place that calls its function and what follows there
        for code in ("return middle", "mid = centre", "spread = ", "return {"):
            self.assertEqual(by[nid(code)]["relation"], "follows", code)
        self.assertEqual((target["in"], by[nid("spread = ")]["in"]), ("centre", "run"))
        # a function as a whole is not listed beside its return step and the step that called it
        self.assertFalse([m for m in eff["moved"] if m["kind"] == "entry"])
        # a value that went through a module-level dict: the graph shows no way to it, and that is said
        seen = by[nid("seen = ")]
        self.assertEqual((seen["relation"], seen["values"][0]["before"], seen["values"][0]["after"]),
                         ("elsewhere", "3.0", "2.0"))
        self.assertEqual(eff["counts"]["elsewhere"], 1)
        # steps the change has nothing to do with recorded the same, and are not listed
        for code in ("rows = ", "name = ", "scaled = ", "other = "):
            self.assertNotIn(nid(code), by, code)
        self.assertGreaterEqual(eff["counts"]["same"], 4)
        self.assertEqual(eff["result"]["state"], "different")
        self.assertIn("'mid': 2.0", eff["result"]["after"])
        # in words, for an assistant or a terminal
        self.assertIn("In `centre` (job.py):", out["text"])
        self.assertIn("the step the request is about: middle: 3.0 -> 2.0", out["text"])
        self.assertIn("1 of them the graph does not explain", out["text"])
        self.assertIn("The result differs", out["text"])

        # the canvas gets it with the request, and an assistant handed the request again reads it in the task
        st = self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][req["id"]]
        self.assertEqual(st["state"], "observed")
        self.assertEqual([m["id"] for m in st["effect"]["moved"]], [m["id"] for m in eff["moved"]])
        task = self.cli("request", "show", req["id"])["text"]
        self.assertIn("## What that did to the values, in two recorded runs", task)
        self.assertIn("the graph shows no way from the change to it", task)

        # once a person has closed the request the question is closed with it
        self.cli("review", "update", req["id"], "--status", "resolved", "--human", "--by", "ann")
        self.assertNotIn("effect", self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][req["id"]])

    def test_runs_started_differently_are_compared_and_said_to_be(self):
        self.record("before", {"kwargs": {"factor": 2}})
        req = self.ask()
        self.change()
        self.record("after", {"kwargs": {"factor": 5}})
        eff = self.cli("request", "effect", req["id"])["effect"]
        self.assertFalse(eff["sameCall"])
        self.assertEqual([(d["kind"], d["name"]) for d in eff["callDiffers"]], [("param", "factor")])
        by = {m["id"]: m for m in eff["moved"]}
        # `scaled` moved because of the input, not the change: the graph does not lead there
        self.assertEqual(by[self.node("scaled = ")["id"]]["relation"], "elsewhere")
        self.assertIn("not started the same way", self.cli("request", "effect", req["id"])["text"])
        # a later run with the call of the run before is the one to compare with
        self.record("again", {"kwargs": {"factor": 2}})
        self.record("unrelated", {"kwargs": {"factor": 7}})
        eff = self.cli("request", "effect", req["id"])["effect"]
        self.assertEqual((eff["before"]["runId"], eff["after"]["runId"], eff["sameCall"]), ("r_before", "r_again", True))

    def test_no_run_from_before_and_a_change_that_does_not_show(self):
        req = self.ask()
        self.change()
        self.record("after")
        got = self.cli("request", "effect", req["id"])
        self.assertEqual(got["effect"]["missing"], "before")
        self.assertIn("nothing to compare", got["text"])
        self.assertEqual(self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][req["id"]]["effect"]["missing"], "before")

        # a change that leaves every recorded value as it was: said, not passed over
        self.write(FILES)
        self.cli("analyze", "--entry", ENTRY)
        self.record("base")
        req2 = self.ask("scaled = ")
        self.change(FILES["job.py"].replace("scaled = scale(rows, factor)", "scaled = scale(list(rows), factor)"))
        self.record("same")
        out = self.cli("request", "effect", req2["id"])
        self.assertEqual((out["effect"]["moved"], out["effect"]["target"]["state"]), ([], "same"))
        self.assertIn("the change does not show in this call", out["text"])
        self.assertIn("recorded the same values in both runs", out["text"])

    def test_a_function_that_was_only_handed_changed_values_does_not_touch_its_other_callers(self):
        from flowreview import effect
        snap = self.snapshot()
        ids = lambda *codes: {self.node(code, snap)["id"] for code in codes}
        touched, later = effect.reach(snap, [self.node("middle = ", snap)["id"]])
        self.assertEqual(later, set(), "no loop or branch takes the changed value")
        # `tag` is called with the changed value once: what is inside it is reached ...
        self.assertTrue(ids("return label.upper()", "note = ") <= touched)
        # ... and its two other callers are not; neither is what came before the change
        self.assertFalse(ids("name = ", "other = ", "rows = ", "values = sorted", "scaled = ") & touched)
        # the function that holds the change hands it to the place that calls it, and on from there
        self.assertTrue(ids("mid = centre", "spread = ", "return {") <= touched)

    def test_a_step_that_a_reached_branch_lets_run_or_not(self):
        """Whether a step runs is decided by the branches before it: reached in one run only is not a surprise."""
        early = {"flow.py": '''
            def limit(xs):
                top = max(xs)
                return top


            def run():
                xs = [1, 5, 9]
                top = limit(xs)
                if top > 8:
                    return "high"
                note = "low"
                return note
        '''}
        entry = "flow.py::run"
        self.write(early)
        self.cli("analyze", "--entry", entry)
        snap = lambda: self.cli("graph", "--entry", entry)["snapshot"]
        step = lambda code: next(n for n in snap()["nodes"] if (n.get("code") or "").startswith(code))
        rec = lambda label: subprocess.run(
            [sys.executable, RECORDER, "--root", self.root, "--entry", entry, "--import", "--label", label,
             "--run-id", "r_" + label], capture_output=True, text=True, encoding="utf-8").returncode
        self.assertEqual(rec("high"), 0)
        req = self.cli("request", "add", "--entry", entry, "--target", "node:" + step("top = max")["id"],
                       "--content", "Take the smallest.", "--human", "--by", "ann")["request"]
        self.write({"flow.py": early["flow.py"].replace("max(xs)", "min(xs)")})
        self.cli("analyze", "--entry", entry)
        self.assertEqual(rec("low"), 0)
        from flowreview import effect
        touched, later = effect.reach(snap(), [step("top = m")["id"]])
        self.assertIn(step("if top > 8")["id"], touched)
        self.assertIn(step("note = ")["id"], later)
        eff = self.cli("request", "effect", req["id"])["effect"]
        by = {m["id"]: m for m in eff["moved"]}
        note = by[step("note = ")["id"]]
        self.assertEqual((note["state"], note["relation"]), ("only-after", "follows"))
        gone = by[step('return "high"')["id"]]
        self.assertEqual((gone["state"], gone["relation"]), ("only-before", "follows"))
        self.assertEqual(eff["counts"]["elsewhere"], 0)
        self.assertEqual((eff["result"]["before"], eff["result"]["after"]), ("'high'", "'low'"))

    def test_two_requests_carried_out_between_the_same_two_runs_are_told_apart_by_the_graph(self):
        self.record("before")
        add = lambda code, text: self.cli(
            "request", "add", "--entry", ENTRY, "--target", "node:" + self.node(code)["id"],
            "--content", text, "--human", "--by", "ann")["request"]
        one = self.ask()
        two = add("return [v * factor", "Add one to every scaled value.")
        idle = add("name = ", "Call it `primary`.")  # asked, and nobody made it
        gone = add("other = ", "Drop this.")
        self.cli("review", "update", gone["id"], "--status", "superseded", "--human", "--by", "ann")
        # both changes are made before anything is run again: an assistant was handed them together
        self.change(CHANGED.replace("[v * factor for v in values]", "[v * factor + 1 for v in values]"))
        late = add("note = ", "Leave the prefix out.")  # asked on the graph as it is now
        self.record("after")
        nid = lambda code: self.node(code)["id"]

        out = self.cli("request", "effect", one["id"])
        eff = out["effect"]
        by = {m["id"]: m for m in eff["moved"]}
        # the other request that changed a step in between is named; one not made, one withdrawn and a later one are not
        self.assertEqual([(o["id"], o["steps"]) for o in eff["together"]], [(two["id"], 1)])
        self.assertEqual((by[nid("middle = ")]["relation"], by[nid("return middle")]["relation"]), ("target", "follows"))
        # its step, and what only its step leads to, are the other request's
        theirs = by[nid("return [v * factor")]
        self.assertEqual((theirs["relation"], theirs["by"], theirs.get("theirStep")), ("other", [two["id"]], True))
        scaled = by[nid("scaled = ")]
        self.assertEqual((scaled["relation"], scaled["by"]), ("other", [two["id"]]))
        self.assertNotIn("theirStep", scaled)
        # where both lead, it follows from this change, and it is said that it is not this change alone
        spread = by[nid("spread = ")]
        self.assertEqual((spread["relation"], spread["also"]), ("follows", [two["id"]]))
        self.assertNotIn("also", by[nid("return middle")])
        self.assertNotIn("also", by[nid("note = ")])
        self.assertEqual((eff["counts"]["other"], eff["counts"]["elsewhere"]), (2, 1))
        self.assertIn("1 other request(s) changed steps between these two runs: `%s` on" % two["id"], out["text"])
        self.assertIn("changed for request `%s`" % two["id"], out["text"])
        self.assertIn("follows from the change of request `%s`, not from this one's" % two["id"], out["text"])
        self.assertIn("follows from the change; the change of request `%s` leads here too" % two["id"], out["text"])
        self.assertIn("2 of them follow from another request's change and not from this one's: they are listed last.", out["text"])
        self.assertLess(out["text"].index("`spread = "), out["text"].index("What other requests moved, and this one did not (2):"))
        self.assertLess(out["text"].index("What other requests moved"), out["text"].index("changed for request"))
        # the list of what differs from the graph it was asked on says whose each step is
        since = self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][one["id"]]["since"]
        marks = {s["id"]: (s.get("own"), s.get("by")) for s in since["steps"]}
        self.assertEqual(marks, {nid("middle = "): (True, None), nid("return [v * factor"): (None, [two["id"]])})
        self.assertEqual([o["id"] for o in since["others"]], [two["id"]])
        self.assertIn(", for request `%s`" % two["id"], self.cli("request", "show", one["id"])["text"])

        # the same two runs, read for the other request
        eff = self.cli("request", "effect", two["id"])["effect"]
        by = {m["id"]: m for m in eff["moved"]}
        self.assertEqual([o["id"] for o in eff["together"]], [one["id"]])
        self.assertEqual((by[nid("return [v * factor")]["relation"], by[nid("scaled = ")]["relation"]), ("target", "follows"))
        for code in ("middle = ", "return middle", "mid = centre", "note = "):
            self.assertEqual((by[nid(code)]["relation"], by[nid(code)]["by"]), ("other", [one["id"]]), code)
        self.assertEqual(by[nid("spread = ")]["also"], [one["id"]])
        # what neither leads to stays unexplained
        self.assertEqual(by[nid("seen = ")]["relation"], "elsewhere")

        # the canvas gets the same, and the request made on the present graph has no effect to show
        b = self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"]
        self.assertEqual([o["id"] for o in b[one["id"]]["effect"]["together"]], [two["id"]])
        self.assertNotIn("effect", b[late["id"]])
        self.assertNotIn("effect", b[idle["id"]])

    def test_a_request_closed_before_this_one_was_asked_has_no_share_in_it(self):
        self.record("before")
        old = self.ask()
        self.change()
        self.cli("review", "update", old["id"], "--status", "resolved", "--human", "--by", "ann")
        # the mistake comes back, and is asked to be put right a second time, on the same step
        self.change(FILES["job.py"])
        new = self.ask()
        also = self.cli("request", "add", "--entry", ENTRY, "--target", "node:" + self.node("return [v * factor")["id"],
                        "--content", "Add one to every scaled value.", "--human", "--by", "ann")["request"]
        self.change(CHANGED.replace("[v * factor for v in values]", "[v * factor + 1 for v in values]"))
        self.record("after")
        # seen from the second request, the step of the first belongs to the first: not to the one closed long ago
        eff = self.cli("request", "effect", also["id"])["effect"]
        self.assertEqual([o["id"] for o in eff["together"]], [new["id"]])
        middle = next(m for m in eff["moved"] if m["label"].startswith("middle = "))
        self.assertEqual((middle["relation"], middle["by"]), ("other", [new["id"]]))
        since = self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][also["id"]]["since"]
        self.assertEqual({s["label"][:9]: (s.get("own"), s.get("by")) for s in since["steps"]},
                         {"middle = ": (None, [new["id"]]), "return [v": (True, None)})
        self.assertEqual([o["id"] for o in since["others"]], [new["id"]])

    def test_a_changed_step_that_no_run_reached_is_said_not_to_have_been_seen(self):
        self.record("before")
        req = self.ask()
        state = lambda: self.cli("bundle", "--entry", ENTRY)["bundle"]["requests"][req["id"]]
        # the change adds a branch for a case the recorded input does not hold
        self.change(CHANGED.replace(
            "            middle = values[(len(values) - 1) // 2]\n",
            "            middle = values[(len(values) - 1) // 2]\n"
            "            if len(values) > 100:\n"
            "                middle = values[50]\n"))
        # no run of this graph yet: nothing is said about what was reached
        self.assertEqual(state()["state"], "changed")
        self.assertFalse([s for s in state()["since"]["steps"] if "reached" in s])
        self.record("after")
        got = state()
        self.assertEqual(got["state"], "observed")
        reached = {s["label"]: s["reached"] for s in got["since"]["steps"]}
        self.assertEqual(reached["middle = values[(len(values) - 1) // 2]"], True)
        self.assertEqual(reached["if len(values) > 100"], True)
        self.assertEqual(reached["middle = values[50]"], False)
        self.assertGreaterEqual(got["since"]["unreached"], 1)
        task = self.cli("request", "show", req["id"])["text"]
        self.assertIn("- added: `middle = values[50]` (job.py:12), not reached by any run of this graph", task)
        self.assertIn("- added: `if len(values) > 100` (job.py:11)\n", task)

    def test_long_values_are_cut_to_where_they_differ(self):
        from flowreview import effect
        self.assertEqual(effect.window("3.0", "2.0"), ("3.0", "2.0", False))
        rows = "[" + ", ".join("{'id': %d, 'response': %s}" % (i, 21.0) for i in range(40)) + "]"
        other = rows.replace("{'id': 30, 'response': 21.0}", "{'id': 30, 'response': 20.1}")
        a, b, beyond = effect.window(rows, other)
        self.assertFalse(beyond)
        # what both share is left out but for a little on either side of the part that differs
        self.assertEqual((a, b), ("…0, 'response': 21.0}, {'id': …", "…0, 'response': 20.1}, {'id': …"))
        # a list that lost its end: what went is shown from where it began, not the list from its beginning
        nums = "[" + ", ".join(str(i / 4) for i in range(40)) + "]"
        a, b, _ = effect.window(nums, nums[:120] + "]")
        self.assertEqual(b, "… 4.75, 5.0, 5.25]")
        self.assertTrue(a.startswith("… 4.75, 5.0, 5.25, 5.5, 5.75") and a.endswith("…"), a)
        # two long values with nothing in common are each cut
        a, b, _ = effect.window("x" * 300, "y" * 300)
        self.assertEqual((len(a), len(b)), (effect.WIDTH, effect.WIDTH))
        # the recorder keeps the start of a long value: two that differ later read the same, and that is said
        self.assertEqual(effect.window(rows[:200], rows[:200])[2], True)
        self.assertEqual(effect.window(None, "x"), (None, "x", False))
        # an array is its type and shape, which two arrays share: its range is what tells them apart
        arr = {"repr": "int64 array 96", "shape": [96], "stats": {"min": -8.0, "max": 8.0, "mean": 0.0625}}
        self.assertEqual(effect._text(arr), "int64 array 96 (min -8, max 8, mean 0.0625)")
        self.assertEqual(effect._text({"repr": "3.0"}), "3.0")
        self.assertEqual(effect._text({"type": "module"}), "module")


if __name__ == "__main__":
    unittest.main()
