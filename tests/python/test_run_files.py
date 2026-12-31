"""What a run record says of the files, the folders and the code a run used, and of the
arms it entered. Found by a review of the scenarios (2026-12-12): a scenario said more
than the record of its run supported. Only the scratch projects here are executed.
"""

import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO, ProjectCase, by_label, starts

from flowreview import checks, plan, recorder, runs, scenarios, stages

LAUNCHER = str(Path(REPO, "python", "flowreview_record.py"))
JOB = "job.py"
PERSON = "human:fixture"


def sha16(data):
    return hashlib.sha1(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()[:16]


class Job(ProjectCase):
    """A scratch project whose entry is the script ``job.py``, run under the recorder here."""

    def run_job(self, source, run_id="r1", **options):
        self.write({JOB: source})
        rec, _graph = recorder.record(self.root, JOB, run_id=run_id, **options)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        return rec

    def path(self, name):
        return os.path.join(self.root, name.replace("/", os.sep))

    def state_of(self, name):
        info = os.stat(self.path(name))
        with open(self.path(name), "rb") as f:
            return [info.st_size, info.st_mtime_ns, sha16(f.read())]

ARMS = """
    def classify(n, key="zz"):
        if n < 0:
            kind = "negative"
        elif n > 10:
            kind = "large"
        else:
            kind = "small"
        try:
            value = {"a": 1}[key]
        except ValueError:
            value = -1
        except KeyError:
            value = 0
        return kind, value


    def each(numbers):
        large = 0
        for n in numbers:
            if n < 0:
                continue
            elif n > 10:
                large += 1
        return large


    def nested(n):
        if n < 0:
            kind = "negative"
        else:
            # work out the kind
            kind = "small"
            size = n * 2

            # and then the rest
            more = size + 1
            other = more + 1
        return kind


    def empty(n):
        if n < 0:
            n = 0
        elif n > 10:
            pass
        return n
"""


class Arms(ProjectCase):
    """R7: an arm with a header line of its own is reached when its body is."""

    def setUp(self):
        super().setUp()
        self.write({"arms.py": ARMS})
        self.addCleanup(sys.modules.pop, "arms", None)

    def record(self, function, *args):
        rec, snap = recorder.record(self.root, "arms.py::" + function, call_args=list(args))
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        return rec, snap, {o["node"]: o for o in rec["observations"]}

    def test_an_elif_whose_test_ran_and_whose_body_did_not_is_not_reached(self):
        rec, snap, obs = self.record("classify", 5)
        self.assertEqual(rec["result"]["repr"], "('small', 0)")
        arm = by_label(snap, "elif n > 10")
        self.assertNotIn(starts(snap, 'kind = "large"')["id"], obs)
        # the line of the test ran once, to find the condition false: that is kept, as `tested`
        self.assertEqual((obs[arm["id"]]["count"], obs[arm["id"]]["tested"]), (0, 1))
        self.assertNotIn("derived", obs[arm["id"]])
        self.assertNotIn(arm["id"], runs.observed_nodes(rec))
        self.assertIn(by_label(snap, "else")["id"], runs.observed_nodes(rec))

    def test_an_except_that_did_not_match_is_not_reached_and_the_one_that_did_is(self):
        rec, snap, obs = self.record("classify", 50)
        self.assertEqual(rec["result"]["repr"], "('large', 0)")
        seen = runs.observed_nodes(rec)
        other, hit = by_label(snap, "except ValueError"), by_label(snap, "except KeyError")
        self.assertNotIn(other["id"], seen)
        self.assertEqual((obs[other["id"]]["count"], obs[other["id"]]["tested"]), (0, 1))
        self.assertEqual((seen[hit["id"]]["count"], seen[hit["id"]]["tested"]), (1, 1))
        entered = by_label(snap, "elif n > 10")
        self.assertEqual((seen[entered["id"]]["count"], seen[entered["id"]]["tested"]), (1, 1))

    def test_an_arm_counts_how_often_its_body_ran_and_keeps_how_often_it_was_tested(self):
        rec, snap, obs = self.record("each", [1, 20, 3, -1, 30])
        arm = by_label(snap, "elif n > 10")
        self.assertEqual((obs[arm["id"]]["count"], obs[arm["id"]]["tested"]), (2, 4))
        self.assertEqual(obs[starts(snap, "large += 1")["id"]]["count"], 2)

    def test_an_arm_whose_members_are_groups_is_reached_when_a_statement_in_them_ran(self):
        rec, snap, obs = self.record("nested", 5)
        arm = by_label(snap, "else")
        groups = [snap_node for snap_node in snap["nodes"] if snap_node["kind"] == "group"]
        self.assertEqual([g["id"] for g in groups], arm["children"])
        self.assertEqual((obs[arm["id"]]["count"], obs[arm["id"]]["derived"]), (1, True))
        self.assertNotIn(by_label(snap, "then")["id"], obs)

    def test_an_arm_with_no_step_in_the_graph_keeps_the_count_of_its_header(self):
        # nothing in the graph says whether `pass` ran: what is known is that the test did
        rec, snap, obs = self.record("empty", 5)
        arm = by_label(snap, "elif n > 10")
        self.assertEqual(arm["children"], [])
        self.assertEqual((obs[arm["id"]]["count"], obs[arm["id"]]["tested"]), (1, 1))

    def test_the_overlay_says_of_an_arm_that_was_only_tested_that_it_was_not_executed(self):
        rec, snap, _obs = self.record("classify", 5)
        store = self.store()
        store.save_snapshot(snap)
        shown = runs.overlay(runs.import_run(store, rec, origin="recorder"), snap)["nodes"]
        arm = shown[by_label(snap, "elif n > 10")["id"]]
        self.assertEqual((arm["state"], arm["tested"]), ("not-executed", 1))
        self.assertNotIn("count", arm)
        self.assertIn("its body never did", arm["note"])
        self.assertEqual(shown[by_label(snap, "except ValueError")["id"]]["state"], "not-executed")
        self.assertEqual(shown[by_label(snap, "except KeyError")["id"]]["state"], "observed")
        # an arm that has no line of its own and no member that ran is as it was: not known
        self.assertEqual(shown[by_label(snap, "then")["id"]]["state"], "unobserved")

    def test_an_arm_whose_test_failed_is_shown_as_the_place_of_the_failure(self):
        self.write({"bad.py": """
            def run(n):
                if n < 0:
                    kind = "negative"
                elif 1 / n > 10:
                    kind = "large"
                return kind
        """})
        self.addCleanup(sys.modules.pop, "bad", None)
        rec, snap = recorder.record(self.root, "bad.py::run", call_args=[0])
        self.assertEqual(rec["status"], "failed")
        arm = starts(snap, "elif 1 / n")
        self.assertNotIn(arm["id"], runs.observed_nodes(rec))
        store = self.store()
        store.save_snapshot(snap)
        shown = runs.overlay(runs.import_run(store, rec, origin="recorder"), snap)["nodes"][arm["id"]]
        self.assertEqual((shown["state"], shown["status"], shown["count"], shown["tested"]),
                         ("observed", "failed", 0, 1))
        self.assertIn("ZeroDivisionError", shown["error"])

    def test_two_runs_that_tested_an_arm_and_entered_it_as_often_compare_as_the_same(self):
        # what the header wrote is recorded each time the header ran, not each time the body did
        self.write({"walrus.py": """
            def run(numbers):
                large = 0
                for n in numbers:
                    if n < 0:
                        continue
                    elif (twice := n * 2) > 20:
                        large += twice
                return large
        """})
        self.addCleanup(sys.modules.pop, "walrus", None)
        a, snap = recorder.record(self.root, "walrus.py::run", call_args=[[1, 20, 3]])
        b, _ = recorder.record(self.root, "walrus.py::run", call_args=[[1, 20, 3]])
        arm = starts(snap, "elif (twice")
        xa, xb = (runs.observed_nodes(r)[arm["id"]] for r in (a, b))
        self.assertEqual((xa["count"], xa["tested"], xa["outputEvidence"]["twice"]["count"]), (1, 3, 3))
        self.assertEqual(runs.compare_observations(xa, xb)["state"], "same")
        # entered as often, and the header ran once more: what it wrote then is set against nothing
        c, _ = recorder.record(self.root, "walrus.py::run", call_args=[[1, 20, 3, 4]])
        xc = runs.observed_nodes(c)[arm["id"]]
        self.assertEqual((xc["count"], xc["tested"]), (1, 4))
        found = runs.compare_observations(xa, xc)
        self.assertEqual(found["state"], "not-comparable")
        self.assertIn("the test of the arm ran 3 times in A and 4 in B", found["reason"])


class Reads(Job):
    """R1 to R4: which files a run read, which it wrote, which it looked for in vain."""

    def test_a_file_that_was_looked_for_and_was_not_there_is_named_as_absent(self):
        self.write({"data.txt": "abc"})
        rec = self.run_job("""
            limit = 2
            for name in ("override.txt", "other/override.txt", "helper.py", ".flowreview/override.txt",
                         "../override.txt"):
                try:
                    with open(name) as f:
                        limit = int(f.read())
                except FileNotFoundError:
                    pass
            with open("data.txt") as f:
                data = f.read()
        """)
        heard = rec["files"]
        # in the project, by name, sorted; not a code file, nothing of the store, nothing outside
        self.assertEqual(heard["absent"], ["other/override.txt", "override.txt"])
        # what was not there was not read
        self.assertEqual(heard["read"], ["data.txt"])
        self.assertEqual(list(heard["state"]), ["data.txt"])
        self.assertEqual(heard["outside"], {"read": 0, "written": []})
        self.assertNotIn("unwatched", heard)

    def test_a_run_that_looked_for_nothing_in_vain_says_so_with_an_empty_list(self):
        self.assertEqual(self.run_job("x = 1\n")["files"]["absent"], [])

    def test_absent_names_are_cut_and_what_is_past_the_cut_counts_as_not_watched(self):
        with mock.patch.object(recorder.FileWatch, "LIMIT", 3):
            rec = self.run_job("""
                for i in range(5):
                    try:
                        open("opt%d.txt" % i)
                    except FileNotFoundError:
                        pass
            """)
        heard = rec["files"]
        self.assertEqual(heard["absent"], ["opt0.txt", "opt1.txt", "opt2.txt"])
        self.assertEqual(heard["unwatched"], 2)

    def test_the_name_of_every_read_that_has_a_state_is_on_record(self):
        self.write({"many/f%03d.txt" % i: "1" for i in range(250)})
        rec = self.run_job("""
            total = 0
            for i in range(250):
                with open("many/f%03d.txt" % i) as f:
                    total += int(f.read())
        """)
        heard = rec["files"]
        self.assertEqual(len(heard["read"]), 250)
        self.assertEqual(set(heard["read"]), set(heard["state"]))
        self.assertEqual(heard["state"]["many/f230.txt"], self.state_of("many/f230.txt"))
        for key in ("more", "moreRead", "unwatched"):
            self.assertNotIn(key, heard)

    def test_reads_past_the_cut_are_counted_and_so_are_reads_that_have_no_state(self):
        self.write({"many/f%d.txt" % i: "1" for i in range(10)})
        source = """
            for i in range(%d):
                with open("out%%d.txt" %% i, "w") as f:
                    f.write("x")
            for i in range(10):
                with open("many/f%%d.txt" %% i) as f:
                    f.read()
        """
        with mock.patch.object(recorder.FileWatch, "LIMIT", 3):   # names and states are cut at 6
            heard = self.run_job(source % 0)["files"]
            self.assertEqual(heard["read"], ["many/f%d.txt" % i for i in range(6)])
            self.assertEqual(sorted(heard["state"]), heard["read"])
            self.assertEqual((heard["more"], heard["moreRead"], heard["unwatched"]), (4, 4, 4))
            # what the run wrote has its states first: reads that are named may still have none
            heard = self.run_job(source % 4, "r2")["files"]
            self.assertEqual(len(heard["written"]), 4)
            self.assertEqual(len(heard["read"]), 6)
            self.assertEqual(len(heard["state"]), 6)
            self.assertEqual([n for n in heard["read"] if n in heard["state"]], ["many/f0.txt", "many/f1.txt"])
            self.assertEqual((heard["more"], heard["moreRead"], heard["unwatched"]), (4, 4, 8))

    def test_a_read_whose_name_is_past_the_cut_keeps_no_state_and_counts_as_not_watched(self):
        # files the run read, wrote and removed are named among its reads and have no state:
        # they can push the name of a read that would have one past the cut
        self.write(dict({"gone/t%d.txt" % i: "1" for i in range(7)}, **{"data.txt": "abc"}))
        with mock.patch.object(recorder.FileWatch, "LIMIT", 3):   # names and states are cut at 6
            heard = self.run_job("""
                import os

                for i in range(7):
                    name = "gone/t%d.txt" % i
                    with open(name) as f:
                        f.read()
                    with open(name, "w") as f:
                        f.write("2")
                    os.remove(name)
                with open("data.txt") as f:
                    data = f.read()
            """)["files"]
        self.assertEqual(heard["read"], ["gone/t%d.txt" % i for i in range(6)])
        self.assertEqual(len(heard["written"]), 6)
        # a state without a name on record would be a file nobody can be told of
        self.assertEqual(heard["state"], {})
        self.assertEqual((heard["more"], heard["moreRead"], heard["unwatched"]), (3, 2, 1))

    def test_a_file_saved_by_writing_another_and_renaming_it_over_is_one_the_run_wrote(self):
        self.write({"state.json": '{"n": 1}', "data.txt": "abc"})
        rec = self.run_job("""
            import json
            import os

            with open("data.txt") as f:
                data = f.read()
            with open("state.json") as f:
                state = json.load(f)
            state["n"] += 10
            with open("state.json.tmp", "w") as f:
                json.dump(state, f)
            os.replace("state.json.tmp", "state.json")
        """)
        heard = rec["files"]
        self.assertEqual(heard["read"], ["data.txt"])
        self.assertEqual(heard["written"], ["state.json"])
        # as the run left it, not as it was read
        self.assertEqual(heard["state"]["state.json"], self.state_of("state.json"))
        self.assertEqual(heard["state"]["state.json"][0], len('{"n": 11}'))

    def test_a_file_that_was_not_there_and_is_when_the_run_ends_is_one_the_run_wrote(self):
        rec = self.run_job("""
            import os

            try:
                open("made.txt")
            except FileNotFoundError:
                pass
            with open("made.txt.part", "w") as f:
                f.write("made")
            os.rename("made.txt.part", "made.txt")
        """)
        heard = rec["files"]
        self.assertEqual((heard["read"], heard["absent"], heard["written"]), ([], [], ["made.txt"]))
        self.assertEqual(heard["state"]["made.txt"], self.state_of("made.txt"))

    def test_a_file_the_run_read_and_then_removed_is_not_kept_as_read(self):
        self.write({"queue.txt": "one"})
        rec = self.run_job("""
            import os

            with open("queue.txt") as f:
                job = f.read()
            os.remove("queue.txt")
        """)
        heard = rec["files"]
        self.assertEqual((heard["read"], heard["absent"], heard["written"]), ([], [], ["queue.txt"]))
        self.assertNotIn("queue.txt", heard["state"])

    def test_a_folder_that_was_opened_is_not_a_file_the_run_read(self):
        self.write({"captures/a.txt": "1"})
        rec = self.run_job("""
            try:
                open("captures")
            except OSError:
                pass
            with open("captures/b.txt", "w") as f:   # the folder is not what it was, either
                f.write("2")
        """)
        heard = rec["files"]
        self.assertEqual((heard["read"], heard["absent"], heard["written"]), ([], [], ["captures/b.txt"]))
        self.assertEqual(list(heard["state"]), ["captures/b.txt"])

    def test_nothing_under_the_store_is_listed(self):
        store = self.store()
        store.ensure()
        store.write_json(store.path("index.json"), {"entries": {}})
        self.write({"conf/a.json": "{}", ".flowreview/plugin.py": "X = 1\n"})
        rec = self.run_job("""
            import os
            from pathlib import Path

            found = sorted(str(p) for p in Path(".").rglob("*.json"))
            for name in found:
                Path(name).read_text()
            Path(".flowreview/cache/left.txt").write_text("x")
            Path(".flowreview/plugin.py").read_text()
            try:
                open(".flowreview/nothing.txt")
            except FileNotFoundError:
                pass
            os.listdir(".flowreview")
        """)
        heard = rec["files"]
        self.assertEqual((heard["read"], heard["written"], heard["absent"]), (["conf/a.json"], [], []))
        self.assertEqual(list(heard["state"]), ["conf/a.json"])
        self.assertNotIn("code", heard)
        self.assertEqual(sorted(heard["listed"]), [".", "conf"])
        self.assertTrue(os.path.isfile(self.path(".flowreview/cache/left.txt")))

    def test_a_store_kept_somewhere_else_is_not_listed_either(self):
        for store in (os.path.join(self._base, "kept"), self.path("review")):
            with self.subTest(store=store):
                os.makedirs(store, exist_ok=True)
                with open(os.path.join(store, "index.json"), "w") as f:
                    f.write("{}")
                rec = self.run_job("""
                    import os
                    import sys

                    store = sys.argv[1]
                    with open(os.path.join(store, "index.json")) as f:
                        f.read()
                    with open(os.path.join(store, "left.txt"), "w") as f:
                        f.write("x")
                    os.listdir(store)
                    os.listdir(".")
                """, script_args=[store], store=store)
                heard = rec["files"]
                self.assertEqual((heard["read"], heard["written"], heard["absent"]), ([], [], []))
                self.assertEqual(heard["outside"], {"read": 0, "written": []})
                self.assertEqual(heard["state"], {})
                self.assertEqual(list(heard["listed"]), ["."])


class Code(Job):
    """R5: the project's own code that a run loaded and that its graph does not hold."""

    ENTRY = "rf_flow.py::run"
    FILES = {
        "rf_flow.py": """
            import importlib
            import os
            import sys
            from pathlib import Path

            import rf_model

            THING = rf_model.Thing()


            def run(edit=False):
                plug = importlib.import_module("rf_plug")
                text = Path("rf_template.py").read_text()
                if edit:
                    with open("rf_plug.py", "a") as f:
                        f.write("# edited while the run used it\\n")
                return THING.limit() + plug.EXTRA + len(text)


            def outside():
                sys.path[:0] = [os.path.abspath("vendor/site-packages"), os.path.abspath("env/Lib")]
                import rf_lib
                import rf_std
                return rf_lib.V + rf_std.S
        """,
        "rf_model.py": "import rf_base\n\n\nclass Thing(rf_base.Base):\n    pass\n",
        "rf_base.py": "class Base:\n    def limit(self):\n        return 2\n",
        "rf_plug.py": "import rf_more\n\nEXTRA = rf_more.ONE\n",
        "rf_more.py": "ONE = 1\n",
        "rf_template.py": "T = 1\n",
        "vendor/site-packages/rf_lib.py": "V = 1\n",
        "env/Lib/rf_std.py": "S = 1\n",
    }
    OWN = ("rf_base.py", "rf_more.py", "rf_plug.py", "rf_template.py")   # loaded, and not in the graph

    def setUp(self):
        super().setUp()
        self.write(self.FILES)
        for name in self.FILES:
            self.addCleanup(sys.modules.pop, os.path.basename(name)[:-3], None)

    def test_project_code_a_run_loaded_that_its_graph_does_not_hold_is_on_record(self):
        rec, snap = recorder.record(self.root, self.ENTRY)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        graph = {f["path"] for f in snap["files"]}
        code = rec["files"]["code"]
        # imported by a module the graph holds, by name, by a module that was itself loaded by
        # name, and read as text: none of them a file the graph's content digest covers
        self.assertEqual([name for name in self.OWN if name in graph], [])
        self.assertEqual(sorted(code), sorted({"rf_model.py", *self.OWN} - graph))
        self.assertIn("rf_flow.py", graph)
        for name in code:
            self.assertEqual(code[name], self.state_of(name))
        # code is not data: it is not among what the run read
        self.assertEqual((rec["files"]["read"], rec["files"]["absent"]), ([], []))
        self.assertNotIn("moreCode", rec["files"])

    def test_code_that_was_loaded_before_the_run_began_is_on_record_too(self):
        first, _ = recorder.record(self.root, self.ENTRY)
        # the modules are loaded now: this run opens none of them, and runs their code all the same
        second, _ = recorder.record(self.root, self.ENTRY)
        self.assertEqual(second["status"], "ok", second.get("error"))
        self.assertEqual(second["files"]["code"], first["files"]["code"])
        self.assertTrue(set(self.OWN) <= set(second["files"]["code"]))

    def test_code_under_site_packages_or_in_the_folders_of_an_interpreter_is_not_the_projects_own(self):
        with mock.patch.object(sys, "prefix", os.path.join(self.root, "env")):
            rec, snap = recorder.record(self.root, "rf_flow.py::outside")
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        self.assertEqual(rec["result"]["repr"], "2")
        graph = {f["path"] for f in snap["files"]}
        # what the entry's module loaded when it was imported, and neither of the two libraries
        self.assertEqual(sorted(rec["files"]["code"]), sorted({"rf_model.py", "rf_base.py"} - graph))

    def test_code_past_the_cut_is_counted(self):
        with mock.patch.object(recorder.FileWatch, "LIMIT", 1):   # two entries are kept
            rec, snap = recorder.record(self.root, self.ENTRY)
        graph = {f["path"] for f in snap["files"]}
        expected = sorted({"rf_model.py", *self.OWN} - graph)
        self.assertEqual(sorted(rec["files"]["code"]), expected[:2])
        self.assertEqual(rec["files"]["moreCode"], len(expected) - 2)

    def test_code_that_changed_while_the_run_used_it_is_kept_as_it_was_loaded_and_has_no_digest(self):
        before = self.state_of("rf_plug.py")
        rec, _ = recorder.record(self.root, self.ENTRY, call_kwargs={"edit": True})
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        self.assertNotEqual(self.state_of("rf_plug.py"), before)
        self.assertEqual(rec["files"]["code"]["rf_plug.py"], before[:2] + [None])
        # and it is a file the run wrote, as it left it
        self.assertEqual(rec["files"]["written"], ["rf_plug.py"])
        self.assertEqual(rec["files"]["state"]["rf_plug.py"], self.state_of("rf_plug.py"))

    def test_a_run_that_loaded_no_code_outside_its_graph_has_no_such_list(self):
        self.write({"alone.py": "def run():\n    return 1\n"})
        self.addCleanup(sys.modules.pop, "alone", None)
        rec, _ = recorder.record(self.root, "alone.py::run")
        self.assertNotIn("code", rec["files"])
        self.assertEqual(runs.code_of(rec), {})
        self.assertEqual(runs.code_of({"runId": "old"}), {})


class Folders(Job):
    """R6: the folders a run listed, each by the names it held when it was first listed."""

    def now(self, folder, kept):
        """The folder as it is now, looked at the way a kept listing is compared later."""
        return recorder.folder_state(self.path(folder), kept.get("wrote") or (),
                                     recorder.store_dirs(self.root))

    def test_a_folder_the_run_listed_is_kept_by_its_names_however_it_was_listed(self):
        self.write({"a/1.txt": "1", "a/2.txt": "2", "b/1.txt": "1", "c/1.txt": "1", "d/1.txt": "1",
                    "e/1.txt": "1", "e/deep/2.txt": "2", "f/1.txt": "1", "g/1.txt": "1", "unlisted/1.txt": "1"})
        rec = self.run_job("""
            import glob
            import os
            from pathlib import Path

            total = sum(int(Path(name).read_text()) for name in sorted(glob.glob("a/*.txt")))
            os.listdir("b")
            os.listdir(b"c")
            with os.scandir("d") as found:
                names = [item.name for item in found]
            for folder, folders, names in os.walk("e"):
                pass
            list(Path("f").iterdir())
            os.chdir("g")
            os.listdir()
            os.chdir("..")
            open("unlisted/1.txt").close()
        """)
        listed = rec["files"]["listed"]
        self.assertEqual(sorted(listed), ["a", "b", "c", "d", "e", "e/deep", "f", "g"])
        self.assertEqual(listed["a"], {"names": 2, "digest": sha16("1.txt\n2.txt"), "wrote": []})
        self.assertEqual(listed["e"], {"names": 2, "digest": sha16("1.txt\ndeep"), "wrote": []})
        self.assertNotIn("moreListed", rec["files"])
        # compared later, each is what it was; and a file that was added is seen
        for folder, kept in listed.items():
            self.assertEqual(self.now(folder, kept), {"names": kept["names"], "digest": kept["digest"]})
        self.write({"a/3.txt": "1000"})
        self.assertEqual(self.now("a", listed["a"]), {"names": 3, "digest": sha16("1.txt\n2.txt\n3.txt")})

    def test_the_project_folder_is_a_dot_and_caches_and_the_store_are_not_among_its_names(self):
        self.store().ensure()
        self.write({"data.txt": "abc", "__pycache__/job.cpython-311.pyc": b"x", "sub/__pycache__/x.pyc": b"x"})
        rec = self.run_job("import os\nnames = os.listdir('.')\nos.listdir('sub')\n")
        listed = rec["files"]["listed"]
        self.assertEqual(listed["."], {"names": 3, "digest": sha16("data.txt\njob.py\nsub"), "wrote": []})
        self.assertEqual(listed["sub"], {"names": 0, "digest": sha16(""), "wrote": []})
        self.assertEqual(self.now(".", listed["."]), {"names": 3, "digest": listed["."]["digest"]})

    def test_names_the_run_itself_made_or_took_away_are_left_out_and_named(self):
        self.write({"out/old.txt": "old", "out/kept.txt": "kept", "out/gone.txt": "gone", "out/moved.txt": "moved"})
        rec = self.run_job("""
            import os

            before = os.listdir("out")
            with open("out/old.txt", "w") as f:        # written over
                f.write("new")
            with open("out/result.txt", "w") as f:     # made
                f.write("result")
            with open("out/part.tmp", "w") as f:       # made and renamed: the new name was never opened
                f.write("part")
            os.rename("out/part.tmp", "out/final.txt")
            os.remove("out/gone.txt")                  # taken away
            os.rename("out/moved.txt", "moved.txt")
            os.makedirs("out/sub")
            with open("out/scratch.tmp", "w") as f:    # made and removed again
                f.write("x")
            os.remove("out/scratch.tmp")
        """)
        kept = rec["files"]["listed"]["out"]
        self.assertEqual(kept["wrote"], ["final.txt", "gone.txt", "moved.txt", "old.txt", "result.txt", "sub"])
        self.assertEqual((kept["names"], kept["digest"]), (1, sha16("kept.txt")))
        # so the folder is what it was the moment the run ends, and for as long as nobody else touches it
        self.assertEqual(self.now("out", kept), {"names": 1, "digest": kept["digest"]})
        self.write({"out/added.txt": "by somebody"})
        self.assertEqual(self.now("out", kept)["names"], 2)

    def test_a_listing_made_to_find_a_module_is_not_the_programs(self):
        self.write({"rf_found.py": "ONE = 1\n", "pkg_rf/__init__.py": "TWO = 2\n"})
        for name in ("rf_found", "pkg_rf"):
            self.addCleanup(sys.modules.pop, name, None)
        rec = self.run_job("""
            import importlib.metadata

            import pkg_rf
            import rf_found

            try:
                importlib.metadata.version("no-such-distribution-rf")
            except importlib.metadata.PackageNotFoundError:
                pass
            total = rf_found.ONE + pkg_rf.TWO
        """)
        self.assertNotIn("listed", rec["files"])

    def test_a_folder_with_very_many_names_is_counted_and_not_kept(self):
        self.write({"big/%d.txt" % i: "x" for i in range(5)})
        self.write({"small/1.txt": "x"})
        with mock.patch.object(recorder.FileWatch, "FOLDER_NAMES", 4):
            rec = self.run_job("import os\nos.listdir('big')\nos.listdir('small')\n")
        listed = rec["files"]["listed"]
        self.assertEqual(listed["big"], {"names": 5})
        self.assertEqual(listed["small"]["names"], 1)

    def test_folders_past_the_cut_are_counted(self):
        self.write({"f%d/x.txt" % i: "x" for i in range(5)})
        with mock.patch.object(recorder.FileWatch, "FOLDERS", 2):
            rec = self.run_job("""
                import os

                for again in range(2):
                    for i in range(5):
                        os.listdir("f%d" % i)
            """)
        self.assertEqual(sorted(rec["files"]["listed"]), ["f0", "f1"])
        self.assertEqual(rec["files"]["moreListed"], 3)

    def test_what_is_not_the_projects_or_could_not_be_listed_is_left_out_and_the_run_goes_on(self):
        self.write({"vendor/site-packages/lib/x.py": "", "here/x.txt": "x", "tmp/x.txt": "x"})
        rec = self.run_job("""
            import os
            import shutil

            os.listdir("vendor/site-packages")
            os.listdir("vendor/site-packages/lib")
            os.listdir("..")
            for name in ("nowhere", "here/x.txt"):
                try:
                    os.listdir(name)
                except OSError:
                    pass
            os.listdir("tmp")
            shutil.rmtree("tmp")
            done = os.listdir("here")
        """)
        listed = rec["files"]["listed"]
        # a folder that is gone when the run ends was listed, and nothing of it can be compared
        self.assertEqual(listed, {"here": {"names": 1, "digest": sha16("x.txt"), "wrote": []},
                                  "tmp": {"names": 1}})

    def test_a_folder_is_looked_at_once_and_as_it_was_before_the_run_changed_it(self):
        self.write({"captures/a.txt": "1"})
        with mock.patch.object(recorder.os, "listdir", wraps=os.listdir) as listdir:
            rec = self.run_job("""
                import os

                first = os.listdir("captures")
                open("captures/b.txt", "w").close()
                second = os.listdir("captures")
            """)
            asked = [call.args[0] for call in listdir.call_args_list
                     if call.args and str(call.args[0]).endswith("captures")]
        self.assertEqual(rec["files"]["listed"]["captures"],
                         {"names": 1, "digest": sha16("a.txt"), "wrote": ["b.txt"]})
        # the program's two listings, the recorder's own when it first heard of the folder,
        # and its look when the run ended
        self.assertEqual(len(asked), 4)


class Inputs(Job):
    """R11: a folder named as an input."""

    def test_a_folder_named_as_an_input_is_recorded_as_a_folder(self):
        self.write({"work/captures/a.txt": "1", "work/data.txt": "abc"})
        rec = self.run_job("x = 1\n", cwd=self.path("work"),
                           inputs={"captures": "captures", "sample": "data.txt", "mode": "fast"})
        self.assertEqual(rec["inputs"]["captures"], {"path": "captures", "folder": True})
        self.assertEqual((rec["inputs"]["sample"]["path"], rec["inputs"]["sample"]["bytes"]), ("data.txt", 3))
        self.assertEqual(rec["inputs"]["mode"], {"value": "fast"})


FLOW = "flow.py::run"
SOURCE = """
    import io
    import os
    import sys
    from pathlib import Path


    def run():
        data = Path("data.txt").read_text()
        mode = os.environ.get("RF_MODE", "")
        if mode == "log":            # sends what it prints to a log, and closes the log
            sys.stdout = open("run.log", "w")
            print("working")
            sys.stdout.close()
        elif mode == "buffer":       # collects what it prints, and leaves the buffer there
            sys.stdout = sys.stderr = io.StringIO()
            print("working")
        elif mode == "closed":       # closes the output it was given
            sys.stdout.close()
            sys.stderr.close()
        elif mode == "comment":      # its source is saved while it runs: the same steps
            source = Path(__file__)
            source.write_text(source.read_text() + "# saved while it ran\\n")
        elif mode == "edit":         # its source is saved while it runs: another statement
            source = Path(__file__)
            source.write_text(source.read_text().replace("len(data) + 1", "len(data) + 2"))
        if len(data) > 2:
            answer = len(data) + 1
            return answer
        return None
"""


class Kept(ProjectCase):
    """A scratch project with a run in its store, and the recorder as a person starts it."""

    def setUp(self):
        super().setUp()
        self.write({"flow.py": SOURCE, "work/data.txt": "abc"})
        self.db = self.store()
        self.record("--entry", FLOW, "--import", "--run-id", "basis", "--cwd", os.path.join(self.root, "work"))
        self.graph = self.db.current_snapshot(FLOW)
        self.step = starts(self.graph, "answer = len(data) + 1")["id"]

    def invoke(self, *args, mode="", isolated=True, encoding=None):
        env = dict(os.environ, RF_MODE=mode)
        if encoding:
            env["PYTHONIOENCODING"] = encoding
        return subprocess.run([sys.executable] + (["-I"] if isolated else []) + ["-B", LAUNCHER, "--root", self.root, *args],
                              cwd=self._base, env=env, capture_output=True)

    def record(self, *args, status=0, **options):
        """Run the recorder: (what it printed, the summary on its last line of stderr)."""
        proc = self.invoke(*args, **options)
        err = proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, status, err)
        return proc.stdout.decode("utf-8"), json.loads(err.splitlines()[-1])

    def keep(self):
        return scenarios.add(self.db, "basis", "Kept", PERSON, human=True, reach=[self.step])

    def current(self):
        return self.db.entries()[FLOW]["current"]

    def content(self):
        return self.db.entries()[FLOW]["history"][-1]["codeVersion"]["contentDigest"]


class LikeAnother(Kept):
    def test_a_run_made_like_another_names_a_folder_input_as_a_folder_again(self):
        self.write({"work/captures/a.txt": "1"})
        self.record("--entry", FLOW, "--import", "--run-id", "first", "--cwd", os.path.join(self.root, "work"),
                    "--input", "captures=captures", "--input", "sample=data.txt")
        first = self.db.load_run("first")
        self.assertEqual(first["inputs"]["captures"], {"path": "captures", "folder": True})
        self.record("--like", "first", "--run-id", "second")
        second = self.db.load_run("second")
        self.assertEqual(second["inputs"], first["inputs"])
        self.assertEqual(plan.started_differently(first, second), [])


class ChangedInputs(Kept):
    """R8: a scenario run that was let through on files that were not as kept."""

    def test_a_scenario_run_on_files_as_kept_says_nothing_of_changed_inputs(self):
        item = self.keep()
        self.record("--scenario", item["id"], "--run-id", "same")
        run = self.db.load_run("same")
        self.assertNotIn("changedInputs", run)
        self.assertIsNone(runs.header(run)["changedInputs"])
        self.assertIsNone(runs.header(self.db.load_run("basis"))["changedInputs"])

    def test_a_scenario_run_on_files_that_were_not_as_kept_says_which_in_its_record(self):
        item = self.keep()
        self.write({"work/data.txt": "abcdef"})
        _, summary = self.record("--scenario", item["id"], "--changed-inputs", "--run-id", "other")
        run = self.db.load_run("other")
        self.assertEqual(run["changedInputs"], summary["scenario"]["changedInputs"])
        self.assertIn(("file-changed", "work/data.txt"), {(p["kind"], p["name"]) for p in run["changedInputs"]})
        for problem in run["changedInputs"]:
            self.assertEqual(sorted(problem), ["kind", "name", "now", "was"])
        self.assertEqual(runs.header(run)["changedInputs"], run["changedInputs"])
        self.assertEqual(run["scenario"], item["id"])


STAGED = """
    def run(n):
        # read the input
        data = [n, n + 1]
        size = len(data)

        # work out the answer
        answer = size + 1
        more = answer * 2
        return more
"""


class Regrouped(ProjectCase):
    """R12: what the recorder worked out for a group that the stored graph no longer has."""

    def test_a_derived_observation_of_a_group_the_stored_graph_no_longer_has_is_left_out(self):
        self.write({"staged.py": STAGED})
        self.addCleanup(sys.modules.pop, "staged", None)
        store = self.store()
        rec, snap = recorder.record(self.root, "staged.py::run", call_args=[1], run_id="before")
        store.save_snapshot(snap)
        groups = [n["id"] for n in snap["nodes"] if n["kind"] == "group"]
        self.assertEqual(len(groups), 2)
        kept = runs.import_run(store, rec, origin="recorder")
        # while the graph has the groups, what was worked out for them is kept
        self.assertEqual(sorted(o["node"] for o in kept["observations"] if o.get("derived")), sorted(groups))
        # an assistant regroups the block: no line of source changes, and the graph version stays
        first, last = starts(snap, "data = ["), starts(snap, "more = answer")
        stages.set_block(store, store.load_snapshot(snap["graphVersion"]), first["block"],
                         [{"first": first["id"], "last": last["id"], "title": "All of it"}], "ai:fixture")
        now = {n["id"] for n in store.load_snapshot(snap["graphVersion"])["nodes"]}
        self.assertEqual([g for g in groups if g in now], [])
        again, same = recorder.record(self.root, "staged.py::run", call_args=[1], run_id="after")
        self.assertEqual(same["graphVersion"], snap["graphVersion"])
        self.assertEqual(sorted(o["node"] for o in again["observations"] if o.get("derived")), sorted(groups))
        kept = runs.import_run(store, again, origin="recorder")
        self.assertEqual([o["node"] for o in kept["observations"] if o.get("derived") or o.get("unknownNode")], [])
        self.assertEqual(kept["importSummary"], {"observations": len(again["observations"]) - 2,
                                                 "unresolvedObservations": 0})
        self.assertEqual(store.load_run("after")["observations"], kept["observations"])
        # every statement is there as it was observed
        self.assertEqual(runs.observed_nodes(kept)[last["id"]]["count"], 1)
        # the same record handed in again is the same record
        runs.import_run(store, again, origin="recorder")

    def test_an_observation_of_a_step_the_graph_does_not_have_is_still_said_to_be_unknown(self):
        self.write({"staged.py": STAGED})
        store = self.store()
        snap = self.save("staged.py::run")
        record = {"schema": "flowreview.run/1", "runId": "hand", "graphVersion": snap["graphVersion"],
                  "observations": [{"node": "n_nowhere", "count": 1},
                                   {"node": "n_nogroup", "count": 1, "derived": True}]}
        kept = runs.import_run(store, record, origin="import")
        self.assertEqual(kept["observations"], [{"node": "n_nowhere", "count": 1, "status": "ok", "outputs": {},
                                                 "unknownNode": True}])
        self.assertEqual(kept["importSummary"], {"observations": 1, "unresolvedObservations": 1})


class OwnOutput(Kept):
    """R10: the report of a run is printed where the recorder was told to print."""

    def reached(self):
        node = next(n for n in self.graph["nodes"] if n["id"] == self.step)
        return "REACHED      %s (flow.py:%d)" % (node["label"], node["source"][0]["line"])

    def test_an_entry_that_sends_its_output_to_a_log_and_closes_it_does_not_take_the_report_with_it(self):
        item = self.keep()
        out, summary = self.record("--scenario", item["id"], "--run-id", "logged", mode="log")
        self.assertEqual(out.splitlines(), [self.reached()])
        self.assertEqual((summary["ok"], summary["runId"], summary["status"]), (True, "logged", "ok"))
        self.assertEqual(summary["scenario"]["reached"], [self.step])
        self.assertEqual(Path(self.root, "work", "run.log").read_text(), "working\n")

    def test_an_entry_that_leaves_a_buffer_in_place_of_the_output_does_not_swallow_the_report(self):
        item = self.keep()
        out, summary = self.record("--scenario", item["id"], "--run-id", "buffered", mode="buffer")
        self.assertEqual(out.splitlines(), [self.reached()])
        self.assertEqual(summary["runId"], "buffered")

    def test_an_entry_that_closes_the_output_it_was_given_still_gets_its_report_and_its_status(self):
        item = self.keep()
        out, summary = self.record("--scenario", item["id"], "--run-id", "closed", mode="closed")
        self.assertEqual(out.splitlines(), [self.reached()])
        self.assertEqual((summary["runId"], summary["status"]), ("closed", "ok"))
        # and a plain run: its summary is the last line of what the recorder wrote
        _, summary = self.record("--entry", FLOW, "--import", "--run-id", "plain",
                                 "--cwd", os.path.join(self.root, "work"), mode="closed")
        self.assertEqual((summary["runId"], summary["status"]), ("plain", "ok"))

    def test_the_line_of_a_check_is_printed_whatever_the_output_can_encode(self):
        title = "température 测量"
        made = checks.add(self.db, FLOW, self.step, "basis", "as accepted", PERSON, human=True, title=title)
        # the output is a pipe that takes ASCII: the recorder writes the report as UTF-8
        proc = self.invoke("--check", made["id"], isolated=False, encoding="ascii")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertEqual(proc.stdout.decode("utf-8").splitlines(), ["PASS        " + title])
        self.assertEqual(checks.get(self.db, made["id"])["lastRun"]["status"], "pass")

    def test_report_never_raises_and_falls_back_to_the_output_as_it_is(self):
        class Broken(io.StringIO):
            def write(self, text):
                raise OSError("gone")

        fine = io.StringIO()
        with mock.patch.object(recorder, "_OWN", {"stdout": Broken(), "stderr": Broken()}), \
                mock.patch.object(sys, "__stdout__", fine), mock.patch.object(sys, "__stderr__", fine):
            recorder.report("a line")
            recorder.report_summary({"ok": True})
        self.assertEqual(fine.getvalue(), 'a line\n{"ok": true}\n')


class SourceMoved(Kept):
    """R9: the source is saved while a run of it is under way."""

    def work(self):
        return os.path.join(self.root, "work")

    def test_a_run_whose_source_did_not_move_makes_its_graph_the_current_one(self):
        self.write({"flow.py": SOURCE.replace("len(data) + 1", "len(data) + 3")})
        _, summary = self.record("--entry", FLOW, "--import", "--run-id", "next", "--cwd", self.work())
        self.assertNotIn("sourceMoved", summary)
        self.assertNotEqual(summary["graphVersion"], self.graph["graphVersion"])
        self.assertEqual(self.current(), summary["graphVersion"])

    def test_a_source_saved_while_it_ran_leaves_the_current_graph_and_its_text_as_they_were(self):
        before, content = self.current(), self.content()
        history = len(self.db.entries()[FLOW]["history"])
        self.write({"flow.py": SOURCE.replace("return None", "return 0")})   # not analysed yet
        _, summary = self.record("--entry", FLOW, "--import", "--run-id", "moved", "--cwd", self.work(),
                                 mode="comment")
        self.assertIs(summary["sourceMoved"], True)
        self.assertNotEqual(summary["graphVersion"], before)
        # the run is kept, tied to the graph of the text it started on, and that graph is in the store
        run = self.db.load_run("moved")
        self.assertEqual(run["link"], {"state": "exact", "graphVersion": summary["graphVersion"],
                                       "reason": "the record names this graph version"})
        self.assertTrue(self.db.has_snapshot(summary["graphVersion"]))
        # and it is not the entry's current graph: nobody has read the source as it is now
        self.assertEqual((self.current(), self.content()), (before, content))
        self.assertEqual(len(self.db.entries()[FLOW]["history"]), history)

    def test_a_scenario_run_on_a_source_that_was_saved_meanwhile_reads_stale(self):
        item = self.keep()
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")
        out, summary = self.record("--scenario", item["id"], "--run-id", "during", mode="comment", status=5)
        self.assertIs(summary["sourceMoved"], True)
        self.assertIn("REACHED", out)
        # the canvas reads the source again when it is saved; the steps are the same, the text is not
        after = self.save(FLOW)
        self.assertEqual(after["graphVersion"], self.graph["graphVersion"])
        listed, = scenarios.listing(self.db)
        self.assertEqual((listed["lastRun"]["runId"], listed["state"]), ("during", "stale"))

    def test_a_graph_that_was_read_again_while_the_run_was_under_way_stays_the_current_one(self):
        # what the canvas does on a save, here in the middle of the run: the edit is analysed,
        # and then the file is put back, so that only the store says the source moved
        real = recorder.record
        moved = {}

        def meanwhile(*args, **kwargs):
            out = real(*args, **kwargs)
            self.write({"flow.py": SOURCE.replace("len(data) + 1", "len(data) + 2")})
            moved["to"] = self.save(FLOW)["graphVersion"]
            self.write({"flow.py": SOURCE})
            return out

        with mock.patch.object(recorder, "record", meanwhile), mock.patch.object(sys, "stderr", io.StringIO()) as err:
            status = recorder.main(["--root", self.root, "--entry", FLOW, "--import", "--run-id", "meanwhile",
                                    "--cwd", self.work()])
        self.addCleanup(sys.modules.pop, "flow", None)
        summary = json.loads(err.getvalue().splitlines()[-1])
        self.assertEqual((status, summary["sourceMoved"]), (0, True))
        self.assertNotEqual(moved["to"], self.graph["graphVersion"])
        self.assertEqual(self.current(), moved["to"])
        self.assertEqual(self.db.load_run("meanwhile")["link"]["graphVersion"], self.graph["graphVersion"])

    def test_a_check_run_again_on_a_source_that_was_saved_meanwhile_says_so_and_reads_stale(self):
        made = checks.add(self.db, FLOW, self.step, "basis", "as accepted", PERSON, human=True)
        proc = self.invoke("--check", made["id"], mode="edit")
        summary = json.loads(proc.stderr.decode("utf-8").splitlines()[-1])
        self.assertEqual(proc.returncode, 5, proc.stderr)
        self.assertIs(summary["checks"][0]["sourceMoved"], True)
        self.assertEqual(self.current(), self.graph["graphVersion"])
        after = self.save(FLOW)
        self.assertNotEqual(after["graphVersion"], self.graph["graphVersion"])
        listed, = checks.for_entry(self.db, FLOW)
        self.assertEqual((listed["lastRun"]["status"], listed["state"]), ("pass", "stale"))

    def test_a_first_run_whose_source_moved_is_stored_without_making_its_graph_current(self):
        self.write({"other.py": """
            from pathlib import Path


            def run():
                source = Path(__file__)
                source.write_text(source.read_text() + "# saved while it ran\\n")
                return 1
        """})
        _, summary = self.record("--entry", "other.py::run", "--import", "--run-id", "first")
        self.assertIs(summary["sourceMoved"], True)
        self.assertIsNone(self.db.entries().get("other.py::run", {}).get("current"))
        self.assertTrue(self.db.has_snapshot(summary["graphVersion"]))
        self.assertEqual(self.db.load_run("first")["link"]["graphVersion"], summary["graphVersion"])


if __name__ == "__main__":
    unittest.main()
