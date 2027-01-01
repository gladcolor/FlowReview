"""Files that are not Python and changed: which code names them, and which tests come to that code."""

import unittest

from flowreview import changecheck
from test_tested import TestedCase

CONF = {
    "app/conf.py": '''
        """Reads settings.json, and says so here."""
        import json
        import os

        HERE = os.path.dirname(os.path.abspath(__file__))
        WORDS = os.path.join(HERE, "words.txt")


        def limit():
            with open(os.path.join(HERE, "config.json")) as f:
                return json.load(f)["limit"]


        def words():
            with open(WORDS) as f:
                return f.read().split()


        def table(name):
            """Not from config.json."""
            return f"{HERE}/tables/{name}", "myconfig.json", "config.json5"      # nor from config.json
        ''',
    "app/config.json": '{"limit": 10}\n',
    "app/settings.json": "{}\n",
    "app/words.txt": "a b\n",
    "app/page.html": '<button id="save">Save</button>\n',
    "guide.md": "# Guide\n",
    "tests/test_conf.py": '''
        import os
        import unittest

        from app.conf import limit, table, words

        ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        GUIDE = os.path.join(ROOT, "guide.md")


        class Conf(unittest.TestCase):
            def test_limit(self):
                self.assertEqual(limit(), 10)

            def test_table(self):
                self.assertTrue(table("x"))

        class Words(unittest.TestCase):
            def test_words(self):
                self.assertEqual(words(), ["a", "b"])
        ''',
    "tests/test_page.py": '''
        import os
        import unittest

        ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


        class Page(unittest.TestCase):
            def test_save(self):
                with open(ROOT + "/app/page.html") as f:
                    self.assertIn('id="save"', f.read())
        ''',
    "tests/test_guide.py": '''
        import os
        import unittest

        GUIDE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guide.md")


        class Guide(unittest.TestCase):
            def test_it_has_a_title(self):
                with open(GUIDE) as f:
                    self.assertTrue(f.read().startswith("# "))
        '''}


class NamedFiles(TestedCase):
    def setUp(self):
        super().setUp()
        self.write(CONF)
        self.commit("files that code reads")

    def test_the_tests_that_come_to_what_names_a_changed_file(self):
        for path, text, tests, by in [
                ("app/config.json", '{"limit": 99}\n', ["test_limit"], ["app/conf.py::limit"]),
                ("app/words.txt", "a b c\n", ["test_words"], ["app/conf.py::words"]),
                ("app/page.html", "<p>\n", ["test_save"], ["tests/test_page.py::Page.test_save"]),
                ("guide.md", "Guide\n", ["test_it_has_a_title"], ["tests/test_guide.py::Guide.test_it_has_a_title"]),
                ("app/settings.json", "[]\n", [], []),             # named in words about the code only
                ("app/other.json", "[]\n", [], [])]:
            with self.subTest(path):
                self.write({path: text})
                result = self.result()
                self.assertEqual(sorted(t["key"].rpartition(".")[2] for t in result["impact"]["tests"]), tests)
                self.assertEqual(result["impact"]["files"], [{"path": path, "by": by}] if by else [])
                self.git("checkout", "-q", ".")
                self.git("clean", "-q", "-f", "app")

    def test_tests_that_a_changed_file_breaks_are_run_and_told(self):
        self.write({"app/config.json": '{"limit": 99}\n', "app/page.html": '<button id="store">Save</button>\n'})
        result = self.result()
        self.assertEqual(result["verdict"], "unknown")
        self.changed(expect=4)
        result = self.result()
        text = self.of(result, "tests-fail")[0]["text"]
        self.assertIn("2 tests of 4 fail on this code and passed before the change", text)
        self.assertIn("test_limit", text)
        self.assertIn("test_save", text)
        self.assertEqual(result["summary"], "1 thing failed the check.")
        said = changecheck.text(result)
        self.assertIn("names a changed file: app/conf.py::limit (app/config.json)", said)

    def test_an_edit_of_such_a_file_makes_the_result_an_old_one(self):
        self.write({"app/config.json": '{"limit": 10, "n": 1}\n'})
        self.changed(expect=5)
        result = self.result()
        self.assertEqual((result["tested"]["state"], result["tested"]["passed"]), ("current", 3))
        self.assertTrue(result["summary"].startswith("3 tests pass on this code"), result["summary"])
        for text in ['{"limit": 99}\n', CONF["app/config.json"]]:        # another one, and as it was before the change
            self.write({"app/config.json": text})
            self.assertEqual(self.result()["tested"]["state"], "stale", text)
        self.write({"app/config.json": '{"limit": 10, "n": 1}\n'})
        self.assertEqual(self.result()["tested"]["state"], "current")
        self.write({"app/settings.json": "[]\n"})                         # no code reads it
        self.assertEqual(self.result()["tested"]["state"], "current")
        self.write({"app/words.txt": "a b c\n"})                          # one that had not changed when they were run
        self.assertEqual(self.result()["tested"]["state"], "stale")

    def test_what_the_tests_write_themselves_makes_it_no_old_one(self):
        self.write({"app/last.json": "{}\n", "tests/test_last.py": '''
            import os
            import time
            import unittest

            from app.conf import limit

            LAST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "last.json")


            class Last(unittest.TestCase):
                def test_it(self):
                    limit()
                    with open(LAST, "w") as f:
                        f.write("[%r]" % time.time())
            '''})
        self.commit("a test that writes")
        self.write({"app/config.json": '{"limit": 10, "n": 1}\n'})
        self.changed(expect=5)
        self.assertEqual(self.result()["tested"]["state"], "current")

    def test_a_document_that_only_tests_read(self):
        self.write({"guide.md": "# The guide\n"})
        self.assertEqual(self.result()["verdict"], "unknown")
        self.assertEqual(len(self.of(self.result(), "other-files")), 1)
        self.changed(expect=0)
        result = self.result()
        self.assertEqual(self.of(result, "other-files"), [])
        self.assertEqual(result["verdict"], "holds")
        self.write({"app/words.txt": "a b \n"})       # this one the program reads, and nobody reads what it does with it
        self.changed(expect=5)
        self.assertEqual(self.of(self.result(), "other-files")[0]["files"], ["app/words.txt"])

    def test_a_list_of_libraries_is_no_document(self):
        names = ["requirements.txt", "requirements-dev.txt", "dev_requirements.txt", "requirements/base.txt", "constraints.txt", "app/requirements.in", "CMakeLists.txt"]
        self.write({name: "numpy==1.26\n" for name in names + ["docs/notes.txt"]})
        self.commit("what it needs")
        for name in names:
            self.write({name: "numpy==2.1\n"})
            result = self.result()
            self.assertEqual([f["files"] for f in self.of(result, "other-files")], [[name]])
            self.assertEqual(result["verdict"], "unknown")
            self.git("checkout", "-q", ".")
        self.write({"docs/notes.txt": "numpy==2.1\n"})
        self.assertEqual(self.result()["verdict"], "holds")

    def test_a_document_named_in_a_remark_only(self):
        self.write({"app/conf.py": self.source("app/conf.py") + "\n# see notes.md\n"})
        self.commit("a remark")
        self.write({"notes.md": "x\n"})
        self.assertEqual(self.result()["verdict"], "holds")

    def source(self, rel):
        with open(self.path(rel), encoding="utf-8") as f:
            return f.read()


class HowFar(TestedCase):
    """The verdict is the same for one step nobody executed and for a hundred: the first lines say which."""

    def test_how_many_of_the_changed_steps_ran(self):
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.swap("app/stats.py", 'raise ValueError("no values")', "return 0.0")
        self.changed(expect=5)
        result = self.result()
        self.assertEqual(result["seen"], {"ran": 2, "of": 3})
        self.assertTrue(result["summary"].startswith("2 tests pass on this code. 2 of 3 changed steps were seen to run (see “Not seen”)."), result["summary"])

    def test_every_step_ran_and_something_else_is_open(self):
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.write({"data.yaml": "a: 1\n"})
        self.changed(expect=5)
        result = self.result()
        self.assertEqual(result["seen"], {"ran": 2, "of": 2})
        self.assertTrue(result["summary"].startswith("2 tests pass on this code, and every changed step was seen to run. What is still open stands under “Not seen”."), result["summary"])


if __name__ == "__main__":
    unittest.main()
