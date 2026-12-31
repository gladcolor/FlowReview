"""What the first change by a real assistant under the eyes of the extension showed (2026-12-30):
a result that became None, a report that said "every fourth row" and not `TEST_EVERY`, and numbers
in it that a run could have confirmed."""

import os
import subprocess
import sys
import unittest

from helpers import CLI
from test_changecheck import ChangeCase
from flowreview import outcome, reportcheck

RECORDER = os.path.join(os.path.dirname(CLI), "flowreview_record.py")
SPLIT = """
EVERY = 3
HOW = "mean"


def split(n):
    test = [i for i in range(n) if i % EVERY == 1]
    odd = [i for i in test if i % 2]
    even = [i for i in test if i % 2 == 0]
    gap = GAP
    return {"n_train": n - len(test), "n_test": len(test), "gap": gap}
"""
SAFE = "round(sum(odd) / len(odd) - sum(even) / len(even), 3) if odd and even else None"
BARE = "round(sum(odd) / len(odd) - sum(even) / len(even), 3)"
ENTRY = "app/split.py::split"


class Runs(ChangeCase):
    def record(self, *args, ok=True):
        self.cli("analyze", "--entry", ENTRY)
        done = subprocess.run([sys.executable, RECORDER, "--root", self.root] + list(args), capture_output=True, cwd=self.root)
        if ok:
            self.assertEqual(done.returncode, 0, done.stderr)

    def start(self, gap=SAFE):
        self.write({"app/split.py": SPLIT.replace("GAP", gap)})
        self.commit("split")
        self.record("--entry", ENTRY, "--import", "--run-id", "r_1", "--call-json", '{"args": [24]}')

    def checked(self, **more):
        return self.check(store=self.store(), flows=True, **more)

    def test_a_result_that_is_none_now(self):
        self.start()
        self.edit("app/split.py", ("EVERY = 3", "EVERY = 4"))
        self.assertNotIn("result-empty", self.kinds(self.checked()), "no run on this code yet")
        self.record("--like", "r_1", "--run-id", "r_2")
        found = self.one(self.checked(), "result-empty")
        self.assertEqual((found["level"], found["text"], found["function"]),
                         ("look", "the same call has no value any more for `gap` (-3.0 → None)", ENTRY))

    def test_what_a_run_showed_stands_first_and_is_no_yes(self):
        self.start()
        self.edit("app/split.py", ("EVERY = 3", "EVERY = 4"))
        self.record("--like", "r_1", "--run-id", "r_2")
        result = self.checked()
        self.assertEqual([f["level"] for f in result["findings"]], ["look", "look"], "every changed step ran")
        self.assertEqual((result["verdict"], result["summary"]), ("unknown",
                         "The same call has no value any more for `gap` (-3.0 → None). Every changed step was seen to run on this code. "
                         "1 place is worth a look.".replace("1 place is", "2 places are")))
        self.assertEqual(result["summaryShown"], "同样的调用，现在得不到值了：`gap` (-3.0 → None)。每个改动的步骤都在这份代码上执行过。2 处值得看一眼。")
        # the same change, with a value: nothing stands before the verdict
        self.edit("app/split.py", ("EVERY = 4", "EVERY = 5"), )
        self.record("--like", "r_1", "--run-id", "r_3")
        result = self.checked()
        self.assertEqual((result["lead"], result["verdict"]), (None, "holds"))
        self.assertTrue(result["summary"].startswith("Every changed step was seen to run on this code, and nothing speaks against it."), result["summary"])

    def test_the_step_a_run_did_not_come_to_is_named(self):
        self.start()
        self.edit("app/split.py", ("    gap = ", "    if n > 100:\n        even = even[1:]\n        odd = odd[1:]\n    gap = "))
        self.record("--like", "r_1", "--run-id", "r_2")
        found = self.one(self.checked(), "not-run")
        self.assertEqual((found["level"], found["text"], found["file"], found["line"]),
                         ("unseen", "a kept run went through it on this code without executing `even = even[1:]`, and one more changed step", "app/split.py", 10))

    def test_a_call_that_stops_now(self):
        self.start(BARE)
        self.edit("app/split.py", ("EVERY = 3", "EVERY = 4"))
        self.record("--like", "r_1", "--run-id", "r_2", ok=False)
        result = self.checked()
        found = self.one(result, "run-fails")
        self.assertEqual((found["level"], found["text"], found["file"], found["line"]),
                         ("wrong", "the call that went through before the change stops now: ZeroDivisionError: division by zero", "app/split.py", 9))
        self.assertEqual(result["verdict"], "fails")
        self.assertTrue(result["summary"].startswith("The call that went through before the change stops now: ZeroDivisionError: division by zero. "
                                                     "1 thing failed the check."), result["summary"])
        self.assertTrue(result["summaryShown"].startswith("改动之前能跑完的调用，现在中途停下了：ZeroDivisionError: division by zero。1 处没有通过检查。"),
                        result["summaryShown"])

    def test_what_stops_a_run_from_outside_is_no_fault_of_the_change(self):
        for error, level in (("ZeroDivisionError: division by zero", "wrong"), ("KeyError: 'a'", "wrong"),
                             ("FileNotFoundError: a.csv", "look"), ("ModuleNotFoundError: No module named 'x'", "look"),
                             ("KeyboardInterrupt: ", "look"), ("requests.exceptions.ConnectionError: x", "look")):
            before = ({"status": "ok"}, {"nodes": []})
            self.assertEqual(outcome.stopped(before, ({"status": "failed", "error": error}, {"nodes": []}))["level"], level, error)
        # the data are not the ones they were
        seen = lambda digest: {"read": ["a.csv"], "state": {"a.csv": [1, 2, digest]}}      # noqa: E731
        got = outcome.stopped(({"status": "ok", "files": seen("one")}, {"nodes": []}),
                              ({"status": "failed", "error": "KeyError: 'a'", "files": seen("two")}, {"nodes": []}))
        self.assertEqual(got["level"], "look")
        self.assertIsNone(outcome.stopped(({"status": "failed"}, {}), ({"status": "failed", "error": "KeyError: 'a'"}, {})), "it stopped before too")

    def test_the_numbers_of_a_report_are_held_against_what_the_run_gave(self):
        self.start()
        self.edit("app/split.py", ("i % 2]", "i % 2 or i == 4]"))
        self.record("--like", "r_1", "--run-id", "r_2")
        gave = {r["name"]: r["after"]["text"] for r in self.checked()["ran"]["result"]}
        self.assertEqual(gave, {"n_train": "16", "n_test": "8", "gap": "-4.2"})
        same = self.checked(report="Changed `split`. The gap went from -3.0 to -4.20 with 16 training rows.")
        self.assertEqual([f["text"] for f in same["findings"] if f["kind"].startswith("report")], [])
        self.assertEqual((same["numbers"]["run"], same["numbers"]["read"]), ("r_2", []))
        other = self.checked(report="Changed `split`. The spread is 0.734 now.")
        self.assertEqual(self.one(other, "report-number")["text"],
                         "0.734 is not in what the run on this code gave: “The spread is 0.734 now.”")
        # what it says of a value by name
        stale = self.checked(report="Changed `split`. `gap` is -3.0 on this data.")
        self.assertEqual(self.one(stale, "report-value")["text"],
                         "the report gives `gap` as -3.0, which it was before the change; the run on this code gave -4.2")
        wrong = self.checked(report="Changed `split`: `gap` = 1.35 and `n_test` = 8.")
        self.assertEqual(self.one(wrong, "report-value")["text"], "the report gives `gap` as 1.35, and the run on this code gave -4.2")
        for fine in ("`gap` is -4.2.", "`gap` is -3.0 before and -4.2 after.", "`gap` is 2 times larger.", "`gap` was -3.0.", "`gap` is not 3.5."):
            self.assertNotIn("report-value", self.kinds(self.checked(report="Changed `split`. " + fine)), fine)

    def test_a_run_of_the_old_code_confirms_nothing(self):
        self.start()
        self.edit("app/split.py", ("EVERY = 3", "EVERY = 4"))
        got = self.checked(report="Changed `EVERY`. The gap is 1.052.")
        self.assertEqual(self.one(got, "report-number")["text"], "the report gives numbers without files to check them against")


    def test_a_loop_is_counted_by_its_rounds(self):
        self.write({"app/split.py": "def split(n):\n    total = 0\n    for i in range(n):\n        total += i\n    return total\n"})
        self.commit("split")
        self.edit("app/split.py", ("total = 0", "total = 1"))
        self.record("--entry", ENTRY, "--import", "--run-id", "r_1", "--call-json", '{"args": [4]}')
        steps = self.checked()["flows"][0]["steps"]
        self.assertEqual([(s["text"], s["gave"]["after"].get("times")) for s in steps[1:3]], [("for i in range(n):", 4), ("total += i", 4)])
        # where the first step inside is a loop itself, its line tells nothing of the rounds
        self.edit("app/split.py", ("        total += i", "        for k in range(2):\n            total += i"))
        self.cli("analyze", "--entry", ENTRY)
        self.record("--like", "r_1", "--run-id", "r_2")
        steps = self.checked()["flows"][0]["steps"]
        self.assertEqual([(s["text"], s["gave"]["after"].get("times")) for s in steps[1:4]],
                         [("for i in range(n):", None), ("for k in range(2):", 8), ("total += i", 8)])

    def test_words_that_are_no_text(self):
        out = self.cli("--stdin", "check-change", stdin={"said": ["a"]}, expect_ok=False)
        self.assertEqual(out["error"]["code"], "payload-invalid")


class InWords(ChangeCase):
    def unsaid(self, report):
        return [f["text"] for f in self.check(report=report)["findings"] if f["kind"] == "report-unsaid"]

    def test_a_number_said_in_words(self):
        self.write({"app/split.py": SPLIT.replace("GAP", SAFE)})
        self.commit("split")
        self.edit("app/split.py", ("EVERY = 3", "EVERY = 4"))
        for said in ("The test set now holds out every fourth row.", "One row in four is held out.", "每四行留出一行做测试。", "It holds out 1 of 4 rows."):
            self.assertEqual(self.unsaid(said), [], said)
        for silent in ("The split is tidier.", "It is version 1.4 now.", "It holds out 14 rows."):
            self.assertEqual(self.unsaid(silent), ["app/split.py changed and nothing in the report names it: the code outside functions (`EVERY = 3` → `EVERY = 4`)"], silent)
        self.edit("app/split.py", ('"mean"', '"median"'))
        self.assertEqual(len(self.unsaid("The test set now holds out every fourth row.")), 1)
        self.assertEqual(self.unsaid("It holds out every fourth row and takes the median."), [])

    def test_what_is_new_in_a_function_names_its_change(self):
        self.edit("app/stats.py", ("return sum(values) / len(values)", 'return {"mean": sum(values) / len(values), "std_err": 0.5}'))
        self.assertEqual(self.unsaid("Added `std_err` to the result."), [])
        self.assertEqual(self.unsaid("The result has std_err now."), [])
        self.assertEqual(self.unsaid("Took care of `values`."), ["app/stats.py changed and nothing in the report names it: mean"])

    def test_words_for_a_value(self):
        for text, value, told in (("half of the rows", 0.5, True), ("half of the rows", 2, False), ("every other row", 2, True), ("the third try", 3, True),
                                  ("两行一组", 2, True), ("第十个", 10, True), ("二十个", 10, False), ("at 0.05", 0.05, True), ("5%", 0.05, True), ("5%", 5, True), ("a tenth", 10, True)):
            self.assertEqual(reportcheck.says_value(text, value), told, (text, value))


if __name__ == "__main__":
    unittest.main()
