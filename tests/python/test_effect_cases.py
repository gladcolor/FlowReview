"""What a request may claim about a change: whose it is, and what a run can say.

Each case here is one where the first version said more than it knew. They
were found by a second assistant asked to break it (2026-12-12).
"""

import sys
import unittest

from helpers import ProjectCase

from flowreview import effect, query, recorder, reviews, runs

ENTRY = "case.py::run"
BASE = "def run():\n    x = 1\n    y = x * 2\n    return y\n"


class Cases(ProjectCase):
    def record(self, tag, source, partial=None, omit=()):
        """Record a run of ``source``. ``partial``: as a recorder that saw only part of the
        program would have written it, without the observations of ``omit`` (or with none)."""
        self.write({"case.py": source})
        sys.modules.pop("case", None)
        rec, graph = recorder.record(self.root, ENTRY, run_id=tag)
        store = self.store()
        store.save_snapshot(graph)
        reviews.reassociate(store, ENTRY, graph)
        if partial is not None:
            rec["coverage"] = {"mode": "partial"}
            rec["observations"] = ([o for o in rec["observations"] if o["node"] not in omit]
                                   if partial == "omit" else [])
        runs.import_run(store, rec)
        return rec, graph

    def ask(self, graph, code, text=""):
        node = next(n for n in graph["nodes"] if n["kind"] != "entry" and n["code"].startswith(code))
        return reviews.add(self.store(), ENTRY, "node", node["id"], "request", text or "Change `%s`." % code,
                           "human:ann", human=True)

    def where(self, rec):
        return query.bundle(self.store(), ENTRY)["requests"][rec["id"]]

    def rows(self, rec):
        return {m["label"]: m for m in self.where(rec)["effect"]["moved"]}

    def test_a_step_changed_for_another_request_that_this_change_leads_to_as_well(self):
        _, old = self.record("before", BASE)
        one, two = self.ask(old, "x ="), self.ask(old, "y =")
        self.record("after", BASE.replace("x = 1", "x = 2").replace("x * 2", "x * 3"))
        y = self.rows(one)["y = x * 3"]
        # y went from 2 to 6: both changes are in that, and neither request may disown it
        self.assertEqual((y["relation"], y["also"], y.get("theirStep")), ("follows", [two["id"]], True))
        self.assertEqual(self.where(one)["effect"]["counts"]["other"], 0)
        self.assertIn("follows from the change; changed for request `%s` as well" % two["id"],
                      effect.text(self.where(one)["effect"]))
        # read for the other request: the step before it is the first one's, and nothing of its own leads there
        x = self.rows(two)["x = 2"]
        self.assertEqual((x["relation"], x["by"], x.get("theirStep")), ("other", [one["id"]], True))

    def test_two_requests_about_one_step_both_own_it(self):
        _, old = self.record("before", BASE)
        one, two = self.ask(old, "x ="), self.ask(old, "x =", "And name it better.")
        self.record("after", BASE.replace("x = 1", "x = 2"))
        for mine, other in ((one, two), (two, one)):
            st = self.where(mine)
            step = st["since"]["steps"][0]
            self.assertEqual((step.get("own"), step.get("by")), (True, [other["id"]]))
            self.assertEqual([o["id"] for o in st["effect"]["together"]], [other["id"]])
            x = self.rows(mine)["x = 2"]
            self.assertEqual((x["relation"], x["also"], x.get("theirStep")), ("target", [other["id"]], True))

    def test_what_a_changed_branch_lets_run_belongs_to_the_request_that_changed_the_branch(self):
        source = "def run():\n    x = 1\n    gate = 1\n    if gate:\n        return 9\n    k = 3\n    return k\n"
        _, old = self.record("before", source)
        one, two = self.ask(old, "x ="), self.ask(old, "gate =")
        self.record("after", source.replace("x = 1", "x = 2").replace("gate = 1", "gate = 0"))
        rows = self.rows(one)
        for label in ("k = 3", "return k", "return 9"):
            self.assertEqual((rows[label]["relation"], rows[label]["by"]), ("other", [two["id"]]), label)
        rows = self.rows(two)
        for label in ("k = 3", "return k", "return 9"):
            self.assertEqual(rows[label]["relation"], "follows", label)
            self.assertNotIn("also", rows[label])

    def test_a_long_list_keeps_the_step_asked_about_and_counts_over_all_of_it(self):
        source = ("def run():\n" + "".join("    v%d = 1\n" % i for i in range(41))
                  + "    if v0 < 0:\n        dead = 1\n    return v40\n")
        _, old = self.record("before", source)
        rec = self.ask(old, "v40 =")
        self.record("after", source.replace(" = 1", " = 2"))
        st = self.where(rec)
        eff = st["effect"]
        self.assertEqual([m["label"] for m in eff["moved"] if m["relation"] == "target"], ["v40 = 2"])
        self.assertEqual(len(eff["moved"]), effect.MAX_STEPS)
        self.assertEqual(sum(eff["moreBy"].values()), eff["more"])
        self.assertIn("changed", eff["moreBy"])   # what was left out is said as what it is
        self.assertIn("- and %d more: %d whose code changed too" % (eff["more"], eff["moreBy"]["changed"]),
                      effect.text(eff))
        # `dead = 2` is past the 40 steps that are listed, and no run took its branch
        self.assertEqual((len(st["since"]["steps"]), st["since"]["more"], st["since"]["unreached"]), (40, 2, 1))
        self.assertNotIn("_rest", st["since"])

    def test_a_run_that_recorded_part_of_the_program_cannot_say_a_step_did_not_run(self):
        _, old = self.record("before", BASE)
        rec = self.ask(old, "x =")
        _, graph = self.record("after", BASE.replace("x = 1", "x = 2"), "omit", {rec["target"]["id"]})
        st = self.where(rec)
        self.assertEqual(st["state"], "changed")
        self.assertNotIn("notReachedIn", st)
        self.assertNotIn("reached", st["since"]["steps"][0])
        self.assertEqual(st["since"]["unreached"], 0)
        self.assertEqual(st["effect"]["target"], {"id": rec["target"]["id"], "state": "only-before", "untraced": True, "unproven": True})
        text = effect.text(st["effect"])
        self.assertIn("whether it ran is not known", text)
        self.assertNotIn("was not reached after the change", text)
        self.assertNotIn("reached before, not after", text)

    def test_nothing_compared_is_not_nothing_changed(self):
        _, old = self.record("before", BASE, "none")
        rec = self.ask(old, "x =")
        self.record("after", BASE.replace("x = 1", "x = 2"), "none")
        text = effect.text(self.where(rec)["effect"])
        self.assertIn("No step was observed by both runs with values that can be compared", text)
        self.assertIn("The result differs: 2 -> 4", text)
        self.assertNotIn("the change does not show", text)

    def test_a_step_seen_only_in_a_run_that_failed_is_said_to_be(self):
        _, old = self.record("before", BASE)
        rec = self.ask(old, "x =")
        failing = BASE.replace("x = 1", "x = 2").replace("    return y\n", "    raise ValueError(y)\n")
        run, _ = self.record("after", failing)
        self.assertEqual(run["status"], "failed")
        st = self.where(rec)
        self.assertEqual((st["state"], st["observedIn"], st["observedFailed"], st.get("onlyInFailedRuns")),
                         ("observed", ["after"], ["after"], True))


class Pairs(unittest.TestCase):
    def test_a_check_or_a_rule_run_again_is_not_what_a_change_is_seen_in(self):
        def run(rid, version, when, data, made=None):
            rec = {"runId": rid, "link": {"graphVersion": version}, "startedAt": when,
                   "call": {"args": [], "kwargs": {"data": data}}, "observations": []}
            if made:
                rec["madeFor"] = made
            return rec

        records = [run("before", "g1", "t1", "a"), run("before-other", "g1", "t2", "b"),
                   run("after", "g2", "t3", "a"),
                   run("rule-a", "g2", "t4", "a", {"kind": "rule", "id": "rl_1", "side": "A"}),
                   run("rule-b", "g2", "t5", "b", {"kind": "rule", "id": "rl_1", "side": "B"})]
        before, after, same = effect.pick(records, "g1", "g2")
        # the two latest runs are a rule's calls, made to say whether the rule holds: the pair
        # is the run somebody set up, though it is older
        self.assertEqual((before["runId"], after["runId"], same), ("before", "after", True))
        # with nothing else on record there is no run from after the change
        before, after, same = effect.pick([records[1], records[4]], "g1", "g2")
        self.assertEqual((before["runId"], after, same), ("before-other", None, False))
        # and a replay of the old graph is not the run from before either
        old = run("check-old", "g1", "t0", "a", {"kind": "check", "id": "ck_1"})
        before, after, same = effect.pick([old, records[2]], "g1", "g2")
        self.assertEqual((before, after["runId"], same), (None, "after", False))


if __name__ == "__main__":
    unittest.main()
