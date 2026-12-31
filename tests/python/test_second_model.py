"""Exercise the exchange tool only on disposable Git repositories."""
from pathlib import Path
import contextlib
import io
import os
import subprocess
from unittest import mock

from helpers import ProjectCase
import second_model as exchange


class Transfer(ProjectCase):
    def setUp(self):
        super().setUp()
        self.copy = str(Path(self._base, "other"))
        self.names = Path(self._base, "names")
        patch = mock.patch.multiple(exchange, ROOT=self.root, NAMES=str(self.names))
        patch.start()
        self.addCleanup(patch.stop)
        self.git(self.root, "init", "-q")
        self.write({"src/a": "one\r\n", "src/b": "two\n", "src/a.bin": b"\0\xff\r\na\n"})
        self.names.write_text("forbidden", encoding="utf8")

    def git(self, where, *args):
        return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                               *args], cwd=where, capture_output=True, check=True)

    def change(self, name="src/a", data=b"three\n"):
        Path(self.copy, name).write_bytes(data)

    def take(self, *paths, dry=False):
        return exchange.take(self.copy, paths or ("src",), dry)

    def test_optional_names_and_binary_bytes(self):
        self.names.unlink()
        exchange.make(self.copy)
        self.change("src/a.bin", b"\0\xff\nB\r\n")
        self.change()
        self.assertEqual(self.take(dry=True), 0)
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"one\r\n")
        self.assertEqual(self.take(), 0)
        self.assertEqual(Path(self.root, "src/a.bin").read_bytes(), b"\0\xff\nB\r\n")
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"three\r\n")

    def test_prefix_and_conflict_block_the_entire_batch(self):
        exchange.make(self.copy)
        self.change()
        self.change("src/ab")
        self.assertEqual(self.take("src/a"), 1)
        self.assertFalse(Path(self.root, "src/ab").exists())
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"one\r\n")
        self.write({"src/ab": "ours"})
        self.assertEqual(self.take(), 1)
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"one\r\n")

    def test_private_content_and_paths_never_arrive(self):
        exchange.make(self.copy)
        self.change()
        for name, data in [("src/b", b"FORBIDDEN"), ("src/forbidden", b"public")]:
            self.change(name, data)
            self.assertEqual(self.take(), 1)
            self.assertEqual(Path(self.root, "src/a").read_bytes(), b"one\r\n")
            self.change("src/b", b"two\n")

    def test_renames_consume_source_and_never_delete_here(self):
        self.assertEqual(list(exchange.status_records(b"R  new\0old\0 C copy\0src\0?? end\0")),
                         [("R ", "new", "old"), (" C", "copy", "src"), ("??", "end", None)])
        exchange.make(self.copy)
        self.git(self.copy, "mv", "src/a", "src/c")
        self.assertEqual(self.take(), 0)
        self.assertTrue(Path(self.root, "src/a").exists())
        self.assertEqual(Path(self.root, "src/c").read_text(), "one\n")

    def test_commit_in_copy_does_not_change_baseline(self):
        exchange.make(self.copy)
        self.change()
        self.git(self.copy, "commit", "-qam", "local edit")
        self.assertEqual(self.take(), 0)
        self.assertEqual(Path(self.root, "src/a").read_text(), "three\n")

    def test_aliases_and_collisions_are_refused(self):
        self.write({"left/brief": "a", "right/brief": "b"})
        with self.assertRaises(SystemExit):
            exchange.make(self.copy, [str(Path(self.root, side, "brief")) for side in ("left", "right")])
        self.assertFalse(Path(self.copy, "handed/brief").exists())

    def test_failed_git_is_never_an_empty_result(self):
        with self.assertRaises(SystemExit):
            exchange.git(self.root, "show", "HEAD:missing")

    def test_linked_destination_is_left_alone(self):
        exchange.make(self.copy)
        self.change()
        original = Path(self.root, "src/a")
        other = Path(self._base, "outside")
        os.link(original, other)
        self.assertEqual(self.take(), 1)
        self.assertEqual(other.read_bytes(), b"one\r\n")


    def test_plain_bytes_in_binary_asset_and_receiving_edit(self):
        self.write({"src/a.bin": b"ABC\r\n"})
        exchange.make(self.copy)
        self.change("src/a.bin", b"NEW\n")
        self.assertEqual(self.take(), 0)
        self.assertEqual(Path(self.root, "src/a.bin").read_bytes(), b"NEW\n")

    def test_preflight_finds_changed_tracked_file_before_writing(self):
        exchange.make(self.copy)
        self.change()
        self.change("src/b")
        self.write({"src/b": "ours"})
        self.assertEqual(self.take(), 1)
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"one\r\n")

    def test_make_scans_extra_before_publishing(self):
        self.write({"brief": "forbidden"})
        with self.assertRaises(SystemExit):
            exchange.make(self.copy, [Path(self.root, "brief")])
        self.assertFalse(Path(self.copy).exists())

    def test_wide_text_and_unicode_case_are_scanned_both_ways(self):
        self.names.write_text("forbidden\nécole", encoding="utf8")
        for data in ("forbidden".encode("utf-16"), "ÉCOLE".encode()):
            self.write({"src/notes": data})
            with self.subTest(data=data), self.assertRaises(SystemExit):
                exchange.make(self.copy)
            if Path(self.copy).exists():
                return
        self.write({"src/notes": "plain"})
        exchange.make(self.copy)
        self.change("src/notes", "forbidden".encode("utf-16-be"))
        self.assertEqual(self.take(), 1)

    def test_rejection_does_not_print_a_private_name(self):
        exchange.make(self.copy)
        self.change("src/forbidden")
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            self.assertEqual(self.take(), 1)
        self.assertNotIn("forbidden", log.getvalue().lower())

    def test_cannot_overwrite_an_edit_by_changing_git_replacements(self):
        exchange.make(self.copy)
        self.write({"src/a": "ours\n"})
        self.change(data=b"ours\n")
        self.git(self.copy, "commit", "-qam", "ours")
        self.git(self.copy, "replace", exchange.BASE, "HEAD")
        self.change()
        self.assertEqual(self.take(), 1)
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"ours\n")

    def test_git_binary_attribute_overrides_a_text_suffix(self):
        self.write({".gitattributes": "src/a.txt binary\n", "src/a.txt": b"ABC\r\n"})
        exchange.make(self.copy)
        self.change("src/a.txt", b"ABC\r\nNEW\n")
        self.assertEqual(self.take(), 0)
        self.assertEqual(Path(self.root, "src/a.txt").read_bytes(), b"ABC\r\nNEW\n")

    def test_failed_git_during_take_stops_the_batch(self):
        exchange.make(self.copy)
        self.change()
        self.git(self.copy, "update-ref", "-d", exchange.BASE)
        with self.assertRaises(SystemExit):
            self.take()
        self.assertEqual(Path(self.root, "src/a").read_bytes(), b"one\r\n")

    def test_destination_changed_after_first_replace_is_not_clobbered(self):
        exchange.make(self.copy)
        self.change()
        self.change("src/b")
        real = os.replace
        def racing(src, dest):
            real(src, dest)
            if Path(dest).name == "a":
                self.write({"src/b": "ours"})
        with mock.patch.object(os, "replace", racing), self.assertRaises(SystemExit):
            self.take()
        self.assertEqual(Path(self.root, "src/b").read_bytes(), b"ours")
