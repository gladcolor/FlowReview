"""A scratch folder of a test or a tool is gone when the test or the tool is done."""

import os
import stat
import subprocess
import sys
import tempfile
import unittest

from helpers import ProjectCase, remove_tree


class Tidy(unittest.TestCase):

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="flowreview-tidy-")
        self.addCleanup(remove_tree, self.base)

    def test_a_folder_with_a_read_only_file_is_removed(self):
        # what Git leaves: .git/objects/xx/<hash>, read-only
        sub = os.path.join(self.base, "proj", ".git", "objects", "0f")
        os.makedirs(sub)
        path = os.path.join(sub, "ca6d30")
        with open(path, "w") as f:
            f.write("x")
        os.chmod(path, stat.S_IREAD)
        self.assertTrue(remove_tree(self.base))
        self.assertFalse(os.path.exists(self.base))

    def test_a_folder_with_a_file_a_process_still_has_open_is_removed_once_it_ends(self):
        # a recorder that has just ended, a scanner looking at a new file
        sub = os.path.join(self.base, "proj", "data")
        os.makedirs(sub)
        path = os.path.join(sub, "out.csv")
        child = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import sys, time; f = open(sys.argv[1], 'w'); print('open', flush=True); time.sleep(0.6)",
             path], stdout=subprocess.PIPE)
        try:
            self.assertEqual(child.stdout.readline().strip(), b"open")
            self.assertTrue(remove_tree(self.base))
            self.assertFalse(os.path.exists(self.base))
        finally:
            child.stdout.close()
            child.wait()

    def test_a_folder_that_is_not_there_counts_as_removed(self):
        self.assertTrue(remove_tree(os.path.join(self.base, "never made")))

    def test_what_stays_out_of_reach_is_said(self):
        sub = os.path.join(self.base, "held")
        os.makedirs(sub)
        with open(os.path.join(sub, "open.txt"), "w"):
            gone = remove_tree(sub, tries=3, pause=0.01)
            # Windows does not remove a file that is open; elsewhere it goes
            self.assertEqual(gone, not os.path.exists(sub))
            if os.name == "nt":
                self.assertFalse(gone)
        self.assertTrue(remove_tree(sub))


class TheFolderOfATest(unittest.TestCase):

    def test_a_project_case_leaves_nothing_behind(self):
        seen = []

        class One(ProjectCase):
            def runTest(self):
                seen.append(self._base)
                self.write({".git/objects/0f/ca6d30": "x", "analysis/a.py": "x = 1\n"})
                os.chmod(os.path.join(self.root, ".git", "objects", "0f", "ca6d30"), stat.S_IREAD)

        result = One().run()
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)
        self.assertFalse(os.path.exists(seen[0]))


if __name__ == "__main__":
    unittest.main()
