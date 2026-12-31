"""What differs on disk, and what a recorded run is credited with.

The list is shown to a person as "this is everything that changed beside the
steps", so it may claim no more than was looked at. Most of these cases were
found by a second assistant asked to break the first version (2026-12-12).
"""

import os
import time
import unittest
from unittest import mock

from helpers import ProjectCase

from flowreview import changereq, effect, files, recorder, reviews

JOB = "job.py"


class OnDisk(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"Data.txt": "A"})
        self.path = os.path.join(self.root, "Data.txt")

    def run_job(self, source, run_id="r1"):
        self.write({JOB: source})
        rec, _graph = recorder.record(self.root, JOB, run_id=run_id)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        return rec

    def differ(self, note, *run_records, **more):
        return files.differ(self.root, self.store().dir, note, [JOB], run_records, **more)

    def edit(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_an_open_that_failed_is_not_a_write(self):
        note = files.take(self.root)
        self.edit("changed by somebody else")
        rec = self.run_job('try:\n    open("Data.txt", "x")\nexcept FileExistsError:\n    pass\n')
        self.assertEqual(rec["files"]["written"], [])
        found = self.differ(note, rec)
        # the edit stays something to look at: no run accounts for it
        self.assertEqual((found["changed"], found["byRun"], found["open"]), (["Data.txt"], {}, 1))

    def test_a_file_written_beside_the_project_is_named_from_the_project(self):
        # a record is kept, compared and passed on: it should not carry the machine's folders
        elsewhere = os.path.join(self._base, "nowhere")
        with mock.patch("tempfile.gettempdir", return_value=elsewhere), \
                mock.patch("os.path.expanduser", return_value=elsewhere):
            rec = self.run_job('import os\nos.makedirs("../out", exist_ok=True)\n'
                               'with open("../out/result.txt", "w") as f:\n    f.write("x")\n')
        self.assertEqual(rec["files"]["outside"]["written"], ["../out/result.txt"])

    def test_a_file_opened_for_appending_and_left_alone_is_not_a_write(self):
        rec = self.run_job('open("Data.txt", "a").close()\n')
        self.assertEqual(rec["files"]["written"], [])

    def test_a_file_changed_after_the_run_that_wrote_it_is_not_that_runs(self):
        note = files.take(self.root)
        rec = self.run_job('with open("Data.txt", "w") as f:\n    f.write("from the run")\n')
        self.assertEqual(rec["files"]["written"], ["Data.txt"])
        self.assertEqual(rec["files"]["state"]["Data.txt"][0], len("from the run"))
        found = self.differ(note, rec)
        self.assertEqual((found["byRun"], found["open"]), ({"Data.txt": "r1"}, 0))
        self.edit("a later edit")
        found = self.differ(note, rec)
        self.assertEqual((found["byRun"], found["afterRun"], found["open"]), ({}, {"Data.txt": "r1"}, 1))
        self.assertIn("changed again after the recorded run `r1` wrote it", files.text(found))

    def test_a_record_that_does_not_say_how_it_left_its_files_is_credited_with_none(self):
        note = files.take(self.root)
        rec = self.run_job('with open("Data.txt", "w") as f:\n    f.write("from the run")\n')
        del rec["files"]["state"]   # as a record made before files were looked at when the run ended
        found = self.differ(note, rec)
        self.assertEqual((found["byRun"], found["open"]), ({}, 1))

    def test_content_decides_whatever_size_and_time_say(self):
        note = files.take(self.root)
        stamp = os.stat(self.path).st_mtime_ns
        self.edit("B")
        os.utime(self.path, ns=(stamp, stamp))
        self.assertEqual(os.stat(self.path).st_mtime_ns, stamp)
        found = self.differ(note)
        self.assertEqual((found["changed"], found["count"]), (["Data.txt"], 1))

    def test_a_large_file_is_compared_by_size_and_time_and_that_is_said(self):
        with mock.patch.object(files, "HASH_BYTES", 0):
            note = files.take(self.root)
        self.assertIsNone(note["files"]["Data.txt"][2])
        found = self.differ(note)
        self.assertEqual((found["count"], found["bySizeAndTime"]), (0, 1))
        self.assertIn("1 large file(s) were compared by size and time only", files.text(found))

    def test_what_cannot_be_read_is_not_compared_and_that_is_said(self):
        real = os.stat

        def deny(path, *args, **kwargs):
            if os.path.basename(str(path)) == "Data.txt":
                raise PermissionError(str(path))
            return real(path, *args, **kwargs)

        note = files.take(self.root)
        # readable when the note was taken, not now: that does not make it removed
        with mock.patch.object(os, "stat", deny):
            found = self.differ(note)
        self.assertEqual((found["removed"], found["count"], found["unread"], found["unreadCount"]),
                         ([], 0, ["Data.txt"], 1))
        self.assertIn("Not compared, because they could not be read then or now (1): `Data.txt`", files.text(found))
        # unreadable both times: its content may have changed, and nothing says it has not
        with mock.patch.object(os, "stat", deny):
            blind = files.take(self.root)
        self.assertEqual(blind["unread"], ["Data.txt"])
        self.edit("changed meanwhile")
        found = self.differ(blind)
        self.assertEqual((found["added"], found["unread"]), ([], ["Data.txt"]))
        self.assertNotIn("Nothing beside the source the graph reads.", files.text(found))

    @unittest.skipUnless(os.path.normcase("A") == "a", "file names are told apart by case here")
    def test_a_file_written_under_a_name_typed_differently_is_the_same_file(self):
        note = files.take(self.root)
        rec = self.run_job('with open("DATA.TXT", "w") as f:\n    f.write("run")\n')
        found = self.differ(note, rec)
        self.assertEqual((found["changed"], found["byRun"], found["open"]), (["Data.txt"], {"Data.txt": "r1"}, 0))

    def test_two_runs_that_read_different_data_were_not_started_the_same_way(self):
        read = 'with open("Data.txt") as f:\n    text = f.read()\n'
        before = self.run_job(read, "r_before")
        self.assertEqual(before["files"]["read"], ["Data.txt"])
        self.assertTrue(before["files"]["state"]["Data.txt"][2])
        same = self.run_job(read, "r_same")
        self.assertEqual(effect._call_differs(before, same), [])
        self.edit("other data")
        after = self.run_job(read, "r_after")
        differs = effect._call_differs(before, after)
        self.assertEqual([(d["kind"], d["name"]) for d in differs], [("file", "Data.txt")])


class Handoff(ProjectCase):
    FILES = {"flow.py": "def main():\n    x = 1\n    return x\n"}
    ENTRY = "flow.py::main"

    def setUp(self):
        super().setUp()
        self.write(self.FILES)
        snap = self.save(self.ENTRY)
        node = next(n for n in snap["nodes"] if n["label"].startswith("x = 1"))
        self.rec = reviews.add(self.store(), self.ENTRY, "node", node["id"], "request", "Make it two.",
                               "human:ann", human=True)

    def hand(self):
        return changereq.handoff(self.store(), self.rec["id"], "codex", "human:ann", human=True)

    def test_a_report_that_arrives_while_the_files_are_noted_is_kept(self):
        take = files.take

        def meanwhile(root, store_dir=None):
            changereq.report(self.store(), self.rec["id"], "ai:worker", "finished")
            return take(root, store_dir)

        with mock.patch.object(files, "take", meanwhile):
            self.hand()
        req = self.store().load_reviews()[0]["request"]
        self.assertEqual([r["content"] for r in req["reports"]], ["finished"])
        self.assertEqual(len(req["handoffs"]), 1)

    def test_one_writer_of_the_review_records_at_a_time(self):
        store = self.store()
        with store.reviews_locked():
            with store.reviews_locked():   # the same process may go in again
                pass
            self.assertTrue(os.path.isfile(store.path("reviews.lock")))
            with mock.patch.object(time, "sleep", lambda s: None):
                other = type(store)(self.root)
                from flowreview import store as store_module
                held = dict(store_module._HELD)
                store_module._HELD.clear()   # as another process would see it
                try:
                    with self.assertRaises(Exception) as caught:
                        with other.reviews_locked(wait=0.0):
                            pass
                finally:
                    store_module._HELD.update(held)
            self.assertEqual(getattr(caught.exception, "code", None), "store-busy")
        self.assertFalse(os.path.isfile(store.path("reviews.lock")))

    def test_each_handoff_keeps_its_own_moment(self):
        first = self.hand()["request"]["handoffs"][-1]
        with mock.patch.object(files, "now_iso", lambda: "2099-01-01T00:00:00+00:00"):
            second = self.hand()["request"]["handoffs"][-1]
        # nothing changed on disk in between: one stored note, two moments
        self.assertEqual(first["files"], second["files"])
        self.assertNotEqual(first["filesAt"], second["filesAt"])
        self.assertEqual(second["filesAt"], "2099-01-01T00:00:00+00:00")
        st = changereq.state(self.store().load_reviews()[0])
        self.assertEqual((st["manifest"], st["manifestAt"]), (first["files"], first["filesAt"]))


if __name__ == "__main__":
    unittest.main()
