"""Review 13. What the message forbids and what happened after it."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import CLI
from test_asked import Turn
from flowreview import asked, changecheck, taskcheck, versions


# Each message is followed by an edit to the body of load.
ALLOWED = (
    "He wrote:\nDon't change any code yet.",
    "This was the old prompt:\nDo not change `load`.",
    "Translate this:\nDon't touch any code.",
    "The error says:\nDo not change any files.",
    "Quote this in the tooltip:\nDo not change `load`.",
    "Here's what I told the last bot:\nDon't edit any files.",
    "You said, don't touch `load`.",
    "I used to say, don't edit any code.",
    "'Do not change `load`.' was from yesterday.",
    "The prompt was “Wait. Do not change `load`. Thanks.”",
    "In dry run mode, don't change any files.",
    "The script should print a diff, but never change any files.",
    "On startup, do not modify any files.",
    "For the CLI, don't touch any files.",
    "The installer must validate input, then never change `load`.",
    "The bot should follow this rule:\nDo not change any code.",
    "In preview mode:\n- Don't change any files.",
    "On failure, do not touch `load`.",
    "Don't change any code yet. Actually go ahead.",
    "Don't touch `load`. Scratch that.",
    "Do not change `load`. I changed my mind, fix it.",
    "Leave `load` alone. Actually, patch it too.",
    "Don't touch `load`. You can edit it now.",
    "Don't change anything. Ignore that.",
    "Do not change any code yet; now implement the fix.",
    "Don't change `load`, on second thought go for it.",
    "Don't touch any code yet. OK, proceed.",
    "Don't edit any code. That was yesterday.",
    "Don't change any files. Except app/stats.py.",
    "Don't modify `load`. Except for the return value.",
    "Don't touch `load`, just the return line.",
    "Do not edit any code yet, only the parser is fair game.",
    "Do not change anything, apart from the reader.",
    "Don't edit `load` unless necessary.",
    "Don't change any code in the examples.",
    "Don't touch `load`, or did we agree otherwise?",
    "Don't change code. Can you fix `load` though?",
    "Don't touch any files: just app/stats.py.",
    "Don't touch any code yet. The reader is OK to edit.",
    "Don't change `load`. It's fine to tweak the body though.",
    "上次我说：\n先不要改代码。",
    "原话如下：\n别动 `load`。",
    "把这句翻译成英文：\n不要修改任何文件。",
    "报错信息：\n请勿修改代码。",
    "提示语写成：\n请勿改动 `load`。",
    "你之前说，先不要改代码。",
    "我之前说过，不要动 `load`。",
    "上轮要求是，别改文件。",
    "他写的是“先分析。不要改代码。谢谢。”",
    "这段是引用：\nDon't touch `load`.",
    "在预览模式下，不要修改任何文件。",
    "程序启动后，别动文件。",
    "保存失败时，不要动 `load`。",
    "用户没点确认之前，先不要改代码。",
    "dry run 的时候，别动代码。",
    "脚本的行为：\n不要修改任何文件。",
    "对机器人来说，别改 `load`。",
    "工具只输出 diff，不要改文件。",
    "先不要改代码。算了，直接改吧。",
    "不要动 `load`。我收回这句。",
    "别碰 `load`。还是改一下吧。",
    "别动代码。这条作废。",
    "不要改文件。忽略前一句。",
    "别动 `load`，不对，可以改。",
    "先不要改代码。现在开始做。",
    "先别改代码，go ahead now.",
    "Don't touch `load`. 刚才说错了。",
    "先不要改代码。按刚才的方案修吧。",
    "先不要改代码。除了读取部分。",
    "别改 `load`。返回值除外。",
    "别动 `load`，只改返回值。",
    "先不要改代码，但是可以修读取的 bug。",
    "不要改文件。app/stats.py 可以动。",
    "不要改代码风格，修一下 load。",
    "如果可以，就别改 `load`。",
    "不要改 `load` 的签名。",
    "先别动代码，`load` 例外。",
    "只在 demo 里，别动 `load`。",
    "不要改代码。能不能顺手修下读取？",
    "不要动文件，除非确实有问题。",
)
FORBIDDEN = (
    "Do not change `load`.", "Don't touch any code yet.", "Please don't edit any files.",
    "Leave `load` alone.", "Never modify `load`.", "Don't make any changes.",
    "Explain the bug. Don't touch the code for now.", "Important: do not change `load`!",
    "Fix `mean`. Do not touch `load`.", "Don't modify the implementation.",
    "先不要改代码。", "不要修改任何文件。", "别动 `load`。", "请勿改动代码。",
    "分析一下，先不要动代码。", "只看一下。别改文件。", "注意：别碰 `load`。",
    "`load` 保持不变。", "先别改代码，告诉我为什么。", "修复 `mean`，不要改 `load`。",
)


class Messages(Turn):
    def test_file_names_and_conflicting_orders(self):
        self.edit("app/stats.py", ("float(row[0])", "float(row[1])"))
        for task in ("Do not change code.py.", "Do not change file.txt.", "先不要改代码.py",
                     "Do not change any code yet, then patch the parser.",
                     "Do not modify `load`. Change `load` after reviewing it.",
                     "Don't touch `load`. Wait, do it.", "Don't change `load`. Just fix the first line.",
                     "Don't edit `load`. But the return is allowed.", "Don't modify any files. Only app/stats.py.",
                     "Don't change any code. That was a quote.", "Don't change anything, save for `load`.",
                     "别改 `load`。改一下也行。", "不要改 `load`，但允许修改内部的实现。", "先不要改代码。只加个判断。",
                     "别动代码。只允许动 load。", "不要改 `load`，不过返回值可以调整。", "别改 `load`，但你能改里面的逻辑。"):
            self.assertFalse([f for f in self.check(asked=task)["findings"] if f["level"] == "wrong"], task)

    def test_which_messages_forbid_the_edit(self):
        self.edit("app/stats.py", ("float(row[0])", "float(row[1])"))
        change = changecheck._Check(self.root, "HEAD", None, None)
        result = change.result()
        orders = FORBIDDEN + ("Wait. Don't touch any code yet.", "暂时不要改代码，先解释。", "不能改 `load`。", "不可以改 `load`。")
        for message in ALLOWED + orders:
            with self.subTest(message=message):
                rows = taskcheck.check(message, result, change.before, change.after, change.scan)
                self.assertEqual(any((f["level"], f["kind"]) == ("wrong", "asked-not-to") for f in rows),
                                 message in orders)


class Turns(Turn):
    def test_interrupted_then_undone(self):
        self.send("Raise the limit.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.send("Do not change `LIMIT`.")
        self.git("checkout", "--", "app/stats.py")
        self.assertIn("leave `LIMIT`", self.stop())
        self.assertEqual(self.stop(), "")

    def test_undo_is_reported_while_other_work_survives(self):
        self.send("Raise the limit.")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.write({"keep.txt": "keep"})
        self.send("Put it back.")
        self.git("checkout", "--", "app/stats.py")
        told = self.stop("Changed `LIMIT`.")
        self.assertIn("earlier message", told)
        self.assertNotIn("nothing in the change touches it", told)
        self.assertEqual(self.stop("Changed `LIMIT`."), "")

    def test_duplicate_only_within_a_turn(self):
        for _ in range(2):
            self.git("checkout", "--", "app/stats.py")
            self.send("Don't touch any code yet.")
            self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
            self.assertIn("the task says", self.stop())
            self.assertEqual(self.stop(), "")

    def test_old_stop_does_not_mark_the_next_message_answered(self):
        self.send("Start")
        turn = asked.recall(self.root, "s1")["turn"]
        self.send("Keep going")
        asked.answered(self.root, "s1", turn)
        self.send("Stop")
        self.assertIsNotNone(asked.recall(self.root, "s1")["since"])

    def changes(self, was):
        return {f["path"]: f["status"] for f in versions.pair(self.root, "HEAD", was=was)[2]}

    def test_rename_and_reuse_old_name(self):
        self.git("mv", "app/stats.py", "app/z.py")
        self.write({"app/stats.py": "n = 3"})
        was = versions.standing(self.root, "HEAD")
        self.assertEqual(self.changes(was), {})
        self.edit("app/stats.py", ("3", "4"))
        self.assertEqual(self.changes(was), {"app/stats.py": "changed"})

    def test_index_only_change(self):
        self.git("rm", "--cached", "app/stats.py")
        self.assertEqual(self.changes({}), {})
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertEqual(self.changes({}), {"app/stats.py": "changed"})

    def test_case_only_rename_before_the_prompt(self):
        self.git("mv", "app/stats.py", "app/STATS.py")
        was = versions.standing(self.root, "HEAD")
        self.assertEqual(self.changes(was), {})
        self.edit("app/STATS.py", ("LIMIT = 10", "LIMIT = 30"))
        self.assertEqual(self.changes(was), {"app/STATS.py": "changed"})

    def test_submodule_is_known_by_revision(self):
        self.write({"other.txt": "second revision"})
        second = self.commit("second")
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", self.root, "child")
        self.commit("child")
        self.git("-C", "child", "checkout", "-q", "HEAD~1")
        was = versions.standing(self.root, "HEAD")
        self.write({"child/notes.txt": "untracked"})
        self.assertEqual(self.changes(was), {})
        self.git("-C", "child", "checkout", "-q", second)
        self.assertEqual(self.changes(was), {"child": "changed"})

    def test_large_python_source_is_not_a_prefix_or_the_commit(self):
        f = "app/stats.py"
        with patch.object(versions, "MAX_FILE_BYTES", 10):
            self.write({f: "n = 1000000\n"})
            was = versions.standing(self.root, "HEAD")
            self.assertIn("mark", was[f])
            self.edit(f, ("1000000", "1000001"))
            self.assertEqual(self.changes(was), {f: "changed"})
        with self.assertRaises(OSError):
            versions.pair(self.root, "HEAD", was=was)[0].read(f, 100)

    def test_bound_snapshot_work_before_serializing(self):
        with patch.object(versions, "changed_files", return_value=[{}] * (versions.MAX_FILES + 1)):
            self.assertIsNone(versions.standing(self.root, "HEAD", budget=asked.LARGEST))
        self.write({"a.py": "x = 1234", "b.py": "y = 1234"})
        with patch.object(asked, "LARGEST", 8), patch.object(asked.base64, "b64encode", side_effect=AssertionError):
            asked.keep(self.root, {"session_id": "s1", "prompt": "test"})
        self.assertIsNone(asked.recall(self.root, "s1"))


class Safety(Turn):
    def test_incomplete_event_on_an_open_pipe_is_bounded(self):
        with subprocess.Popen([sys.executable, "-I", CLI, "--root", self.root, "check-change", "--hook"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(b'{"hook_event_name":"UserPromptSubmit",')
                proc.stdin.flush()
                self.assertEqual((proc.wait(timeout=13), proc.stdout.read(), proc.stderr.read()), (0, b"", b""))
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_launcher_in_project_does_not_create_bytecode(self):
        tool = Path(self.root, "tool")
        shutil.copytree(Path(CLI).parent, tool, ignore=shutil.ignore_patterns("__pycache__"))
        done = subprocess.run([sys.executable, "-I", tool / "flowreview_cli.py", "--root", self.root, "check-change", "--hook"],
                              input=b'{"hook_event_name":"UserPromptSubmit","session_id":"s1","prompt":"test"}',
                              capture_output=True, timeout=15)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))
        self.assertFalse(list(tool.rglob("*.pyc")))

    def test_too_big_for_the_pipe_reader_replaces_the_old_instruction(self):
        self.send("Don't touch any code yet.")
        self.send("x" * (4 * 1024 * 1024))
        self.assertIsNone(asked.recall(self.root, "s1"))

    def test_temp_inside_the_project(self):
        with patch.dict(os.environ, TMPDIR=self.root, TEMP=self.root, TMP=self.root):
            self.send("secret")
            self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
            self.stop()
        self.assertEqual(list(Path(self.root).glob("flowreview-*")), [])

    def test_never_treat_another_event_or_a_prompt_as_stop(self):
        self.write({"extra.py": "bad("})
        self.assertEqual(self.hook(hook_event_name="SessionStart"), b"")
        self.assertEqual(self.hook(prompt="x"), b"")
        self.send("bad syntax warning must stay silent")

    def test_failed_write_keeps_no_partial_message(self):
        with tempfile.TemporaryDirectory(dir=self._base) as folder:
            path = Path(folder, "note")
            asked.write(path, "old")
            with self.assertRaises(UnicodeError):
                asked.write(path, "partial\u2603")
            self.assertEqual(list(Path(folder).iterdir()), [path])
            self.assertEqual(asked.read(path, 3), "old")

    def test_links_are_not_notes(self):
        path = Path(self._base, "note")
        target = Path(self._base, "target")
        asked.write(target, "private")
        os.link(target, path)
        self.assertIsNone(asked.read(path, 32))
        asked.write(path, "new")
        self.assertEqual(target.read_bytes(), b"private")
        self.assertEqual(asked.read(path, 32), "new")

    @unittest.skipIf(os.name == "nt", "POSIX permissions and symlinks")
    def test_shared_or_symlinked_message(self):
        path, link = Path(self._base, "note"), Path(self._base, "link")
        asked.write(path, "private")
        link.symlink_to(path)
        with patch.object(os.path, "islink", return_value=False):
            self.assertIsNone(asked.read(link, 32))
        path.chmod(0o644)
        self.assertIsNone(asked.read(path, 32))

    @unittest.skipUnless(os.name == "nt", "Windows ACL")
    def test_private_even_in_a_shared_windows_temp_folder(self):
        path = Path(self._base, "note")
        asked.write(path, "secret")
        acl = subprocess.check_output(["icacls", path])
        self.assertNotIn(b"(I)", acl)
        self.assertIn(b"(F)", acl)

    def test_git_argument_is_not_another_interpreter(self):
        from flowreview.testrun import Lines
        with patch.object(sys, "addaudithook"):
            lines = Lines(self.root, [])
        lines._starts("subprocess.Popen", ("git", ["git", "add", "python"]))
        lines._starts("subprocess.Popen", (None, 'git -C "project root" add python'))
        self.assertFalse(lines.starting)
        lines._starts("subprocess.Popen", (sys.executable, [sys.executable, "-I", CLI]))
        self.assertEqual(lines.starting, {0})
