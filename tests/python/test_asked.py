"""The message a person sent, kept by the hook, and what the assistant did after it."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from helpers import CLI, PYDIR
from test_changecheck import ChangeCase

sys.path.insert(0, PYDIR)
from flowreview import asked, changecheck, versions  # noqa: E402


class Turn(ChangeCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.forget)

    def forget(self):
        for what in ("asked", "hook", "seen", "start"):
            if os.path.exists(asked.place(self.root, what)):
                os.unlink(asked.place(self.root, what))

    def hook(self, **event):
        event = dict({"session_id": "s1", "cwd": self.root}, **event)
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change", "--hook"],
                              input=json.dumps(event).encode(), capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        return done.stdout

    def send(self, said, **event):
        self.assertEqual(self.hook(hook_event_name="UserPromptSubmit", prompt=said, **event), b"")

    def stop(self, said="", **event):
        out = self.hook(hook_event_name="Stop", last_assistant_message=said, **event)
        return json.loads(out)["systemMessage"] if out else ""


class Hook(Turn):
    def test_what_the_message_said_to_leave_alone(self):
        self.send("Raise the limit. Do not change `mean`.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertNotIn("the task says", self.stop())
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        told = self.stop()
        self.assertIn("the task says to leave `mean` as it is, and it changed", told)
        self.assertIn("your last message -> the folder as it is, 1 file", told)

    def test_changed_before_the_message(self):
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.send("Now raise the limit, and do not touch `mean` again.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        told = self.stop()
        self.assertIn("LIMIT", told)
        self.assertNotIn("mean", told)

    def test_an_assistant_that_commits(self):
        self.send("Do not change `mean`.")
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.commit("all done")
        self.assertIn("leave `mean` as it is", self.stop())

    def test_nothing_is_said_to_be_missing(self):
        self.send("Add a function `spread_of` to `app/stats.py`. First raise the limit.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertNotIn("spread_of", self.stop("Shall I go on?"))

    def test_a_question_changes_nothing_and_says_nothing(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.send("What does `mean` do?")
        self.assertEqual(self.stop("It gives the mean of the values."), "")

    def test_what_was_done_two_messages_ago_can_be_reported(self):
        self.append("app/stats.py", "def spread_of(values):\n    return max(values) - min(values)")
        self.send("Raise the limit too.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        told = self.stop("Added `spread_of` and raised `LIMIT`. Changed `mean`. Added `not_there`.")
        self.assertIn("the report says it changed `mean`, and nothing in the change touches it", told)
        self.assertIn("not_there", told)
        self.assertNotIn("spread_of", told)

    def test_the_message_of_another_session(self):
        self.send("Do not change `LIMIT`.", session_id="s2")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        told = self.stop()
        self.assertIn("HEAD -> ", told)
        self.assertNotIn("the task", told)

    def test_the_next_message_replaces_the_last(self):
        self.send("Do not change `LIMIT`.")
        self.send("You may change it after all.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertNotIn("the task", self.stop())

    def test_a_turn_that_was_interrupted_is_told_with_the_next(self):
        self.send("Raise the limit.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))      # interrupted: no Stop
        self.send("Stop. Do not change `LIMIT` again.")
        told = self.stop("It is 20 now.")
        self.assertIn("an earlier message of yours -> the folder as it is, 1 file", told)
        self.assertIn("LIMIT = 20", told)
        self.assertNotIn("the task", told)
        self.edit("app/stats.py", ("LIMIT = 20", "LIMIT = 30"))
        self.assertIn("the task says to leave `LIMIT` as it is", self.stop())

    def test_what_was_told_is_not_told_with_the_next(self):
        self.send("Raise the limit.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertIn("LIMIT = 20", self.stop())
        self.send("Thanks.")
        self.assertEqual(self.stop("You are welcome."), "")

    def test_a_message_that_cannot_be_kept_leaves_none(self):
        self.send("Do not change `LIMIT`.")
        self.send(["not", "text"])
        self.assertFalse(os.path.exists(asked.place(self.root, "asked")))

    def test_an_assistant_that_went_into_a_folder(self):
        self.send("Do not change `LIMIT`.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        inside = os.path.join(self.root, "app")
        done = subprocess.run([sys.executable, "-I", CLI, "check-change", "--hook"], cwd=inside, capture_output=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=self.root),
                              input=json.dumps({"hook_event_name": "Stop", "session_id": "s1", "cwd": inside}).encode())
        self.assertIn("leave `LIMIT` as it is", json.loads(done.stdout)["systemMessage"])

    def test_a_commit_that_was_written_again_during_the_turn(self):
        self.send("Raise the limit. Do not change `mean`.")
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.git("commit", "-qa", "--amend", "-m", "again")
        told = self.stop()
        self.assertIn("your last message -> the folder as it is, 1 file", told)
        self.assertIn("the task says to leave `mean` as it is, and it changed", told)

    def test_a_turn_that_was_interrupted_and_then_written_again(self):
        self.send("Raise the limit.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))      # interrupted: no Stop
        self.send("Go on.")
        self.git("commit", "-qa", "--amend", "-m", "again")
        self.assertIn("an earlier message of yours -> the folder as it is, 1 file", self.stop())

    def test_another_branch(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 11"))
        self.commit("second")
        self.send("Do not change `LIMIT`.")
        self.git("checkout", "-q", "HEAD~1")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertIn("HEAD -> ", self.stop())

    def test_nothing_is_written_to_the_project(self):
        def listing():
            return sorted(os.path.join(d, f) for d, _, names in os.walk(self.root) for f in names)
        before = listing()
        self.send("Raise the limit.")
        self.assertEqual(listing(), before)

    @unittest.skipIf(os.name == "nt", "rights are told otherwise there")
    def test_the_message_is_for_its_owner_only(self):
        self.send("Raise the limit.")
        self.assertEqual(os.stat(asked.place(self.root, "asked")).st_mode & 0o077, 0)

    def test_no_repository(self):
        with tempfile.TemporaryDirectory(dir=self._base) as folder:
            done = subprocess.run([sys.executable, "-I", CLI, "--root", folder, "check-change", "--hook"], capture_output=True,
                                  input=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "x"}).encode())
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))


class SinceThen(Turn):
    """Every way a file can differ from the commit at one moment and at another."""

    def since(self, change):
        was = versions.standing(self.root, "HEAD")
        change()
        before, _, changed, _ = versions.pair(self.root, "HEAD", was=was)
        return {f["path"]: f["status"] for f in changed}, before

    def path(self, rel):
        return os.path.join(self.root, rel)

    def test_new_then_changed_then_gone(self):
        self.write({"app/new.py": "a = 1\n", "notes.txt": "one", "same.txt": "same", "app/same.py": "s = 1\n"})
        got, before = self.since(lambda: self.write({"app/new.py": "a = 2\n", "notes.txt": "two"}))
        self.assertEqual(got, {"app/new.py": "changed", "notes.txt": "changed"})
        self.assertEqual(before.read("app/new.py", 99), b"a = 1\n")
        got, before = self.since(lambda: (os.remove(self.path("app/new.py")), os.remove(self.path("notes.txt"))))
        self.assertEqual(got, {"app/new.py": "removed", "notes.txt": "removed"})
        self.assertIn("app/new.py", before.files())

    def test_gone_and_back(self):
        with open(self.path("app/stats.py"), encoding="utf-8") as f:
            text = f.read()
        os.remove(self.path("app/stats.py"))
        got, before = self.since(lambda: None)
        self.assertEqual(got, {})
        self.assertNotIn("app/stats.py", before.files())
        got, before = self.since(lambda: self.write({"app/stats.py": text}))
        self.assertEqual(got, {"app/stats.py": "added"})

    def test_put_back_as_the_commit_has_it(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        got, before = self.since(lambda: self.edit("app/stats.py", ("LIMIT = 20", "LIMIT = 10")))
        self.assertEqual(got, {"app/stats.py": "changed"})
        self.assertIn(b"LIMIT = 20", before.read("app/stats.py", 9999))

    def test_renamed_before_and_after(self):
        def move(a, b):
            os.rename(self.path(a), self.path(b))
            self.git("add", "-A")
        move("app/stats.py", "app/numbers.py")
        self.assertEqual(self.since(lambda: None)[0], {})
        got, _ = self.since(lambda: move("app/numbers.py", "app/again.py"))
        self.assertEqual(got, {"app/numbers.py": "removed", "app/again.py": "added"})

    def test_renamed_after(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))

        def move():
            os.rename(self.path("app/stats.py"), self.path("app/numbers.py"))
            self.git("add", "-A")
        self.assertEqual(self.since(move)[0], {"app/numbers.py": "renamed"})

    def test_committed_in_between(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        first = self.git("rev-parse", "HEAD")
        was = versions.standing(self.root, first)
        self.commit("the limit")
        self.assertEqual(versions.pair(self.root, first, was=was)[2], [])

    def test_a_file_that_is_only_in_the_cloud_is_not_fetched(self):
        self.write({"data.csv": "1,2"})
        real, opened = os.lstat, []

        def lstat(path, *args, **kwargs):
            st = real(path, *args, **kwargs)
            return SimpleNamespace(st_mode=st.st_mode, st_size=st.st_size, st_mtime_ns=st.st_mtime_ns, st_file_attributes=0x400000)
        with patch.object(versions.os, "lstat", lstat), patch("builtins.open", side_effect=lambda *a, **k: opened.append(a)):
            mark = versions._mark(self.path("data.csv"), [9])
        self.assertEqual((mark[0], opened), (3, []))
        folder = versions.Folder(self.root)
        self.assertTrue(versions._same({"mark": mark}, "data.csv", folder))                       # fetched since then
        known = versions._mark(self.path("data.csv"), [9])
        with patch.object(versions.os, "lstat", lstat):
            self.assertTrue(versions._same({"mark": known}, "data.csv", folder))                  # sent away since then
        self.write({"data.csv": "1,3"})
        self.assertFalse(versions._same({"mark": known}, "data.csv", folder))

    def test_a_large_file_is_told_by_size_and_time(self):
        self.write({"big.bin": "x" * (versions.SMALL + 1)})
        self.assertEqual(self.since(lambda: None)[0], {})
        self.assertEqual(self.since(lambda: self.write({"big.bin": "y" * (versions.SMALL + 2)}))[0], {"big.bin": "changed"})


class Moments(Turn):
    """What a change is held against: the last commit, or how the folder stood when it was seen."""

    def ask(self, *args):
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change"] + list(args), capture_output=True, timeout=60)
        return json.loads(done.stdout)

    def changed(self, *args):
        return [f["key"].partition("::")[2] for f in self.ask(*args)["functions"]]

    def test_what_was_seen_is_not_told_again(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        out = self.ask("--from", "auto", "--flows")               # nothing is kept yet: the last commit
        self.assertEqual((out["since"]["ref"], "moment" in out["since"]), ("HEAD", False))
        kept = self.ask("--mark", "seen", "--expect", out["stands"])
        self.assertEqual((kept["ok"], kept["moment"]), (True, "seen"))
        self.assertEqual(self.ask("--from", "auto")["files"], [])
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.assertEqual(self.changed("--from", "auto"), ["mean"])
        self.assertEqual(len(self.changed()), 2)                  # against the commit, both
        self.commit("all of it")                                  # a commit is not a look
        out = self.ask("--from", "seen")
        self.assertEqual([f["key"] for f in out["functions"]], ["app/stats.py::mean"])
        self.assertEqual((out["since"]["moment"], out["since"]["at"]), ("seen", kept["at"]))
        self.assertNotIn("asked", out["since"])

    def test_not_what_was_looked_at(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        looked = self.ask("--flows")["stands"]
        self.edit("app/stats.py", ("LIMIT = 20", "LIMIT = 30"))
        self.assertEqual(self.ask("--mark", "seen", "--expect", looked)["error"]["code"], "moved-on")
        self.assertEqual(self.ask("--from", "seen")["error"]["code"], "moment-missing")

    def test_seen_comes_before_the_start_of_watching(self):
        self.ask("--mark", "start")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertEqual(self.ask("--from", "auto")["since"]["moment"], "start")
        self.ask("--mark", "seen")
        self.assertEqual(self.ask("--from", "auto")["since"]["moment"], "seen")
        self.send("Raise   the limit again.")
        found = self.ask("--commits")["moments"]
        self.assertEqual([m["moment"] for m in found], ["asked", "seen", "start"])
        self.assertEqual(found[0]["said"], "Raise the limit again.")
        self.assertTrue(all(m["at"] and "files" not in m for m in found))

    def test_another_branch(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.git("checkout", "-q", "-b", "other")
        self.commit("on the other branch")
        self.ask("--mark", "seen")
        self.git("checkout", "-q", "-")
        out = self.ask("--from", "auto")
        self.assertEqual((out["since"]["ref"], out["files"], self.ask("--commits")["moments"]), ("HEAD", [], []))
        # that nothing is told of the commits here must not pass for "nothing has changed"
        self.assertEqual(out["since"]["left"]["moment"], "seen")
        for lang, words in (("en", "What you saw last is not in the history"), ("zh", "你上次看过的版本不在当前分支的历史里")):
            done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change", "--from", "auto", "--text", "--lang", lang], capture_output=True)
            self.assertIn(words, done.stdout.decode("utf-8"))
        self.assertNotIn("left", self.ask()["since"])             # asked for the commit: nothing was left
        self.git("checkout", "-q", "other")
        self.assertEqual(self.ask("--from", "auto")["since"]["moment"], "seen")

    def test_a_commit_that_was_written_again_hides_nothing(self):
        self.ask("--mark", "seen")
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.git("commit", "-qa", "--amend", "-m", "put into the commit that was seen")
        out = self.ask("--from", "auto")
        self.assertEqual((out["since"].get("moment"), [f["key"] for f in out["functions"]]), ("seen", ["app/stats.py::mean"]))
        self.assertEqual([m["moment"] for m in self.ask("--commits")["moments"]], ["seen"])

    def test_a_rebase_hides_nothing(self):
        self.git("checkout", "-q", "-b", "work")
        self.write({"app/extra.py": "def extra():\n    return 1\n"})
        self.commit("on the branch")
        self.git("checkout", "-q", "-")
        self.write({"app/other.py": "def other():\n    return 1\n"})
        self.commit("meanwhile")
        self.git("checkout", "-q", "work")
        self.ask("--mark", "seen")
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.commit("changed by the assistant")
        self.git("rebase", "-q", "@{-1}")
        out = self.ask("--from", "auto")
        # what the rebase brought in is new to the person too, as after a merge; what they had seen is not told again
        self.assertEqual((out["since"].get("moment"), sorted(f["path"] for f in out["files"])), ("seen", ["app/other.py", "app/stats.py"]))

    def test_a_rebase_that_stopped_half_way(self):
        self.git("checkout", "-q", "-b", "work")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 11"))
        self.commit("on the branch")
        self.git("checkout", "-q", "-")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 12"))
        self.commit("meanwhile")
        self.git("checkout", "-q", "work")
        self.ask("--mark", "seen")
        stopped = subprocess.run(["git", "-C", self.root, "rebase", "-q", "@{-1}"], capture_output=True)
        self.assertNotEqual(stopped.returncode, 0, "the two changes are in each other's way")
        self.assertEqual(self.ask("--from", "auto")["since"].get("moment"), "seen")
        self.git("checkout", "-q", "--theirs", "app/stats.py")
        self.edit("app/stats.py", ("LIMIT = 11", "LIMIT = 13"))
        out = self.ask("--from", "auto")
        self.assertEqual((out["since"].get("moment"), [f["path"] for f in out["files"]]), ("seen", ["app/stats.py"]))
        self.git("add", ".")
        self.git("-c", "core.editor=true", "rebase", "--continue")
        self.assertEqual([f["path"] for f in self.ask("--from", "auto")["files"]], ["app/stats.py"])

    def test_a_moment_without_a_branch(self):
        self.git("checkout", "-q", "--detach")
        self.ask("--mark", "seen")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.git("commit", "-qa", "--amend", "-m", "again")
        self.assertEqual(self.ask("--from", "auto")["since"]["left"]["moment"], "seen")          # no branch then, none now: they need not be one line of work

    def test_told_in_words(self):
        self.ask("--mark", "seen")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        for lang, words in (("en", "what you saw last -> the folder as it is, 1 file"), ("zh", "你上次看过时 → 当前文件夹")):
            done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change", "--from", "seen", "--text", "--lang", lang], capture_output=True)
            self.assertIn(words, done.stdout.decode("utf-8"))


class ChangeNothing(ChangeCase):
    def said(self, text):
        return [f["text"] for f in self.check(asked=text)["findings"] if f["kind"] == "asked-not-to" and f["level"] == "wrong"]

    def test_defined_a_second_time(self):
        self.append("app/stats.py", "def mean(values):\n    return 0")
        found = [f["level"] for f in self.check(asked="Do not change `mean`.")["findings"] if f["kind"] == "asked-not-to"]
        self.assertEqual(found, ["wrong"])                   # the second one is what runs

    def test_no_code(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        for text in ("Explain the limit. Don't change any code.", "How would you fix it? Do not write code yet.", "Do not make any changes.",
                     "Tell me why it fails, but do not edit any files.", "先不要改代码，告诉我为什么。", "分析一下原因。不要修改任何文件。", "别动代码",
                     "Find out how to fix the limit. Don't touch the code for now."):
            self.assertEqual(len(self.said(text)), 1, text)

    def test_only_part_of_it(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        for text in ("Raise the limit. Don't change any code in the tests.", "Do not change any other code.", "Fix the limit. Do not change any files.",
                     "Don't make any changes to the format.", "The user should not change any code.", "Don't change the code style.",
                     "If the limit is right, do not change any code.", "不要改代码风格", "不用改代码", "Do not make changes unless they are needed.",
                     "It must work without changing any code.", "Don't write code that is hard to read.", "把上限改成 20，不要改文件"):
            self.assertEqual(self.said(text), [], text)

    def test_what_is_not_code(self):
        self.write({"notes.md": "a note"})
        self.assertEqual(self.said("Do not change any code."), [])
        self.assertEqual(self.said("Do not touch any files."), ["the task says to change no file, and one changed: notes.md"])


if __name__ == "__main__":
    unittest.main()
