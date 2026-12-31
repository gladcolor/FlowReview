"""Scenarios: what reading the Python half found, and the way the extension uses it.

The model, the recorder and the command line of scenarios were built by GPT-6.3 Astra to a
contract (tests/python/test_scenarios.py are its tests, unchanged). These are the cases
that reading its work added: an input that is a value and not a file, a large input file
that is not read again each time the canvas asks, and the calls exactly as the extension
host makes them. Only the scratch projects here are executed.
"""

import json
import os
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (puts the package on the path)
from flowreview import files, query, recorder, runs, scenarios
from test_scenarios import ENTRY, PERSON, Trial


class Inputs(Trial):
    def test_an_input_that_is_a_value_and_not_a_file_is_not_a_file_that_is_missing(self):
        # `--input mode=fast` names no file: the record keeps the word, and there is nothing to look for
        raw, graph = recorder.record(
            self.root, ENTRY, run_id="worded", cwd=str(self.folder),
            inputs={"sample": "data.txt", "mode": "fast"}, call_kwargs={"z": 1}, config={"maxDepth": 1})
        self.assertEqual(raw["inputs"]["mode"], {"value": "fast"})
        runs.import_run(self.db, raw, origin="recorder")
        item = scenarios.add(self.db, "worded", "With a word", PERSON, human=True)
        self.assertEqual(scenarios.readiness(self.db, item), {"ready": True, "problems": []})
        done = self.invoke("--scenario", item["id"], "--run-id", "worded-again")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.db.load_run("worded-again")["scenario"], item["id"])

    def test_the_canvas_does_not_read_a_large_input_file_again_each_time_it_asks(self):
        item = self.keep()
        again = mock.Mock(side_effect=AssertionError("the input file was read again"))
        with mock.patch.object(files, "HASH_BYTES", 1), mock.patch.object(recorder, "file_summary", again):
            # same size: left to what is known of the file as the run read it (size and time)
            listed, = scenarios.listing(self.db, ENTRY)
            self.assertTrue(listed["readiness"]["ready"], listed["readiness"])
            # and the answer says which input it took by its size, so that "ready" is not read as "read"
            self.assertEqual(listed["readiness"]["bySize"], ["sample"])
            listed, = query.bundle(self.db, ENTRY)["scenarios"]
            self.assertTrue(listed["readiness"]["ready"])
            self.assertEqual(listed["readiness"]["bySize"], ["sample"])
            # another size says that it changed, without reading it
            self.write({"work/data.txt": "abcd"})
            listed, = scenarios.listing(self.db, ENTRY)
            said = {(p["kind"], p["name"]): p for p in listed["readiness"]["problems"]}
            self.assertIn(("input-changed", "sample"), said)
            self.assertEqual(said[("input-changed", "sample")]["now"], "4 bytes")
            self.assertNotIn("bySize", listed["readiness"], "one that changed is a problem, not a file left unread")
        self.assertEqual(again.call_count, 0)
        # an input small enough is read, and asked as the recorder asks every input is: none is taken by its size
        self.write({"work/data.txt": "abc"})
        listed, = scenarios.listing(self.db, ENTRY)
        self.assertNotIn("bySize", listed["readiness"])
        with mock.patch.object(files, "HASH_BYTES", 1):
            self.assertNotIn("bySize", scenarios.readiness(self.db, item))

    def test_before_it_runs_a_large_input_file_is_read_whatever_its_size(self):
        item = self.keep()
        data = self.folder / "data.txt"
        info = data.stat()
        data.write_text("xyz")     # the same size, and the same time: only its content says so
        os.utime(data, ns=(info.st_atime_ns, info.st_mtime_ns))
        with mock.patch.object(files, "HASH_BYTES", 1):
            listed, = scenarios.listing(self.db, ENTRY)
            self.assertTrue(listed["readiness"]["ready"], "by size and time it looks the same")
            kinds = {(p["kind"], p["name"]) for p in scenarios.readiness(self.db, item)["problems"]}
        self.assertEqual(kinds, {("input-changed", "sample")})
        # and the recorder, which asks before it runs anything, refuses
        done = self.invoke("--scenario", item["id"])
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(json.loads(done.stderr.splitlines()[-1])["error"]["code"], "scenario-not-ready")
        self.assertFalse(self.marker.exists())


class Host(Trial):
    """The calls as src/panel.js makes them: everything on standard input, as the person."""

    def test_kept_and_removed_with_what_the_host_sends(self):
        who = {"human": True, "by": "fixture"}
        kept = self.cli("--stdin", "scenario", "add", stdin=dict(who, run="basis", title="As it is",
                                                                 reach="%s,%s" % (self.first, self.step)))["scenario"]
        self.assertEqual([s["id"] for s in kept["mustReach"]], [self.first, self.step])
        self.assertEqual(kept["basis"]["by"], "human:fixture")
        # no step named: kept as a way to run
        bare = self.cli("--stdin", "scenario", "add", stdin=dict(who, run="basis", title="Only a way to run", reach=""))["scenario"]
        self.assertEqual(bare["mustReach"], [])
        listed = self.cli("scenario", "list", "--entry", ENTRY)["scenarios"]
        self.assertEqual([(s["title"], s["state"], s["readiness"]["ready"]) for s in listed],
                         [("As it is", "ok", True), ("Only a way to run", "ok", True)])
        # an assistant signs with its own name and cannot say that it is a person
        refused = self.cli("--stdin", "scenario", "remove", kept["id"], stdin={"author": "ai:codex"}, expect_ok=False)
        self.assertEqual(refused["error"]["code"], "human-required")
        refused = self.cli("--stdin", "scenario", "add", stdin={"run": "basis", "title": "Mine", "author": "ai:codex", "human": True},
                           expect_ok=False)
        self.assertEqual(refused["error"]["code"], "human-required")
        self.assertEqual(self.cli("--stdin", "scenario", "remove", kept["id"], stdin=who), {"ok": True, "removed": kept["id"], "requests": []})
        self.assertEqual(len(self.cli("scenario", "list")["scenarios"]), 1)

    def test_a_scenario_of_an_entry_no_longer_in_the_store_is_reported_as_damaged(self):
        item = self.keep()
        index = self.db.index()
        del index["entries"][ENTRY]
        self.db.save_index(index)
        self.assertEqual(scenarios.listing(self.db), [])
        damaged, = scenarios.damaged(self.db)
        self.assertEqual(damaged["id"], item["id"])
        self.assertIn("entry this store does not know", damaged["problem"])
        self.assertEqual(scenarios.load(self.db)["scenarios"], [item])
        self.assertFalse(Path(self.marker).exists())
