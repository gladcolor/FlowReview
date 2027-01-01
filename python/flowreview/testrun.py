"""The tests of a project, run once with a note of which lines they executed.

Started by ``tested.py`` as a program of its own, in the interpreter the person chose:

    python testrun.py spec.json

This EXECUTES the project. It is one file without imports from this package, because the
folder it lies in must not be on the path of the tests: a project has its own ``steps.py``.
``spec.json`` holds ``root``, ``out``, ``files`` (tests, relative to the root), ``watch``
(the files whose lines are noted) and, where asked for, ``given`` (the functions whose calls are
noted: ``given.py``, which is loaded by its path, also for what it takes out of a text). The
answer is written to ``out``.
"""

import importlib.util
import json
import opcode
import os
import re
import sys
import threading

LIMIT = 200          # names of failing tests that are kept
RETURN, RAISE, AGAIN = (opcode.opmap.get(name) for name in ("RETURN_VALUE", "RAISE_VARARGS", "RERAISE"))


class Lines:
    """Which lines of the watched files ran. From Python 3.12 on the interpreter reports each
    line once and then leaves it alone; before, a trace function is called for the watched files."""

    def __init__(self, root, watch, given=None):
        self.given = self.noting = given         # the first is None where the interpreter tells it of calls itself
        self.wanted = {os.path.normcase(os.path.join(root, rel.replace("/", os.sep))): rel for rel in watch}
        self.known, self.ran, self.tool, self.lost = {}, {}, None, 0
        self.tests, self.starting = 0, set()     # tests begun; those that started a Python program
        self.tracer = self._call                 # one object: what a test puts in its place is not compared, which could be its code
        sys.addaudithook(self._starts)

    def of(self, filename):
        if filename not in self.known:
            rel = self.wanted.get(os.path.normcase(os.path.abspath(filename)))
            self.known[filename] = self.ran.setdefault(rel, set()) if rel else None
        return self.known[filename]

    def start(self):
        watcher = getattr(sys, "monitoring", None)
        if self.given is not None and self.given.start():
            self.given = None                    # it listens by itself
        for tool in (4, 3) if watcher else ():
            if watcher.get_tool(tool) is None:
                watcher.use_tool_id(tool, "flowreview")
                watcher.register_callback(tool, watcher.events.LINE, self._line)
                watcher.set_events(tool, watcher.events.LINE)
                self.tool = tool
                return
        threading.settrace(self.tracer)
        sys.settrace(self.tracer)

    PROGRAM = re.compile(r"(?:^|[\s/\\'&|;(\x22])(?:python[\d.]*w?|pytest|pyw?)(?:\.exe)?(?=[\s'\x22]|$)|^\S+\.py(?=\s|$)", re.I)

    def _starts(self, event, args):
        """What a program of its own executes is not noted here. That there was one is."""
        if event in ("subprocess.Popen", "os.system", "os.posix_spawn", "_winapi.CreateProcess"):
            try:
                said = [a for a in args[:2] if a]
                if event != "os.system" and re.match(r'^(?:"[^"]*[/\\]|\S*[/\\])?(?:git|echo)(?:\.exe)?"?(?:\s|$)', os.fsdecode(said[0]), re.I):
                    return                       # e.g. git add python
                said = " ".join(" ".join(map(str, a)) if isinstance(a, (list, tuple)) else os.fsdecode(a) for a in said)
                if sys.executable in said or self.PROGRAM.search(said):
                    self.starting.add(self.tests)
            except Exception:                    # an error here would be an error of the test
                pass
        elif event == "os.fork":
            self.starting.add(self.tests)

    def again(self):
        """Before each test: a test that sets a trace function of its own, or takes ours away,
        ends the noting for itself only. How many did is counted."""
        self.tests += 1
        if self.tool is None and sys.gettrace() is not self.tracer:
            self.lost += 1
            threading.settrace(self.tracer)
            sys.settrace(self.tracer)

    def stop(self):
        if self.tool is not None:
            sys.monitoring.set_events(self.tool, 0)
            sys.monitoring.free_tool_id(self.tool)
            return
        self.lost += sys.gettrace() is not self.tracer
        sys.settrace(None)
        threading.settrace(None)

    def _line(self, code, line):
        lines = self.of(code.co_filename)
        if lines is not None:
            lines.add(line)
        return sys.monitoring.DISABLE

    def _call(self, frame, event, arg):
        lines = self.of(frame.f_code.co_filename)
        given = self.given if self.given is not None and self.given.of(frame.f_code) else None
        if lines is None and given is None:
            return None
        if lines is not None:
            lines.add(frame.f_lineno)
        error, several = None, False
        if given is not None:
            given.begin(frame)

        def inside(frame, event, arg):
            nonlocal error, several
            if event == "line":
                if lines is not None:
                    lines.add(frame.f_lineno)
            elif given is not None:
                if event == "exception":
                    new = arg[1] if arg[1] is not None else arg[0]
                    several = several or error is not None and new is not error
                    error = new
                elif event == "return":          # also told when an error leaves the function: then the last thing done was no return
                    last, with_ = frame.f_code.co_code[frame.f_lasti:][:2]
                    gone = error is not None and last != RETURN
                    # one that goes on after `finally`, where another was caught on the way: which one it is, nobody says
                    given.end(frame, arg, (given.UNKNOWN if several and (last == AGAIN or last == RAISE and not with_) else error) if gone else None)
                    error = None
            return inside
        return inside


class Outcomes:
    ORDER = ("passed", "skipped", "failed")

    def __init__(self, root, clean):
        self.root, self.of, self.errors, self.missing, self.empty, self.held = root, {}, [], {}, [], {}
        self.clean = clean            # takes out of a text what was made for this run: temporary folders, the moment
        self.why = {}                 # name of a failing test -> the last word of its failure

    def absent(self, told):
        """A module this Python does not have and the project does not hold either. A test that
        cannot start without it says nothing about the code: it was run in the wrong place."""
        names = re.findall(r"^E?\s*ModuleNotFoundError: No module named '([^']+)'", str(told), re.M)
        top = names[-1].partition(".")[0] if names else None
        if top and top not in self.held:
            self.held[top] = False
            for folder, inside, files in os.walk(self.root):
                inside[:] = [d for d in inside if not d.startswith(".") and d not in ("node_modules", "site-packages", "__pycache__")]
                if top in inside or top + ".py" in files:
                    self.held[top] = True
                    break
        return top if top and not self.held[top] else None

    def failed(self, name, told, collecting=False):
        module = self.absent(told)
        lines = [line for line in str(told).splitlines() if line.strip()]
        said = [line[1:] for line in lines if line.startswith("E ")] or lines[-1:]
        # cut off last: a path that is longer on one side would move the end of what is compared
        said = re.sub(r"\b0x[0-9a-fA-F]+", "0x", self.clean(" ".join(" ".join(said).split())))
        # pytest leaves the middle out of a long path, and with it what shows that it is a temporary one
        said = re.sub(r"(?<=[\\/]pytest-)\d+(?=[\\/])", "N", said)
        self.why[name] = said if len(said) <= 300 else said[:300].rpartition(" ")[0] or said[:300]      # not half of a key, which is not known for one
        if module:
            self.of.pop(name, None)
            self.missing.setdefault(module, []).append(name)
        elif collecting:
            self.errors.append(name)
        else:
            self.note(name, "failed")

    def note(self, name, outcome):
        if outcome in self.ORDER and self.ORDER.index(outcome) >= self.ORDER.index(self.of.get(name, "passed")):
            self.of[name] = outcome

    def told(self):
        count = {word: sum(o == word for o in self.of.values()) for word in self.ORDER}
        failed = [n for n, o in self.of.items() if o == "failed"]
        return dict(count, failing=(failed + self.errors)[:LIMIT], errors=len(self.errors),
                    missing={module: len(names) for module, names in self.missing.items()}, empty=self.empty,
                    why={name: self.why.get(name, "") for name in (failed + self.errors)[:LIMIT]}, of=self.of)


def sources(root, files, apart=False):
    """The ``src`` folders beside these files, or above them, that hold packages this Python cannot
    find: a project that was never installed. Its tests are usually started with that folder on
    the path, by a line in a script or by hand, and nothing in them says so. A project that is
    installed is left alone: its tests get what is installed. ``apart``: this is a copy of the
    project, another version, and what is installed is not it."""
    out = []
    for rel in files:
        folder = rel.replace(os.sep, "/").rpartition("/")[0]
        while True:
            at = os.path.join(root, *(folder.split("/") if folder else []), "src")
            if at not in out and os.path.isdir(at) and not os.path.isfile(os.path.join(at, "__init__.py")):
                names = [name for name in sorted(os.listdir(at)) if name.isidentifier() and os.path.isfile(os.path.join(at, name, "__init__.py"))]
                names += [name[:-3] for name in sorted(os.listdir(at)) if name.endswith(".py") and name[:-3].isidentifier()]
                if names and (apart or any(_missing(name) for name in names)):
                    out.append(at)
            if not folder:
                break
            folder = folder.rpartition("/")[0]
    return out


def _missing(name):
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return True
    return spec is None or spec.origin is None          # a folder of that name is no package


def reach(folders, apart=False):
    """Have them found, here and in the programs that are started from here."""
    if not folders:
        return
    kept = [p for p in sys.path if p not in folders]
    sys.path[:] = folders + kept if apart else kept + folders
    os.environ["PYTHONPATH"] = os.pathsep.join(folders + [p for p in (os.environ.get("PYTHONPATH") or "").split(os.pathsep) if p and p not in folders])


def from_folder(root):
    """Whether a module was loaded from below ``root``: an installed project answers for every copy of it."""
    root = os.path.normcase(os.path.realpath(root)) + os.sep
    return any(os.path.normcase(os.path.realpath(m.__file__)).startswith(root)
               for m in list(sys.modules.values()) if isinstance(getattr(m, "__file__", None), str))


def with_pytest(files, out, lines):
    import pytest

    given, top = lines.noting, [os.getcwd()]

    def place(nodeid):
        """(the file of a test from the root, its name in it): pytest may name it from another folder."""
        file, _, name = nodeid.partition("::")
        return os.path.relpath(os.path.join(top[0], file), given.root).replace("\\", "/"), name

    class Plugin:
        @staticmethod
        def pytest_configure(config):
            top[0] = str(getattr(config, "rootpath", None) or getattr(config, "rootdir", top[0]))

        @staticmethod
        def pytest_runtest_logstart(nodeid, location):
            lines.again()
            if given is not None:
                given.test(*place(nodeid))

        @staticmethod
        def pytest_runtest_logfinish(nodeid, location):
            if given is not None:
                given.test(None, None)

        @staticmethod
        def pytest_runtest_logreport(report):
            if report.outcome == "failed":
                out.failed(report.nodeid, report.longreprtext)
            elif report.when == "call" or report.outcome != "passed":
                out.note(report.nodeid, report.outcome)

        @staticmethod
        def pytest_collectreport(report):
            if report.outcome == "failed":
                out.failed(report.nodeid, report.longreprtext, collecting=True)
                if given is not None:
                    given.lost.add(place(report.nodeid)[0])

    # no folder of its own in the project; no worker processes, whose lines nobody would note;
    # no second tool that listens to which lines run
    loads = not os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD")     # else they are there and pytest does not know their options
    # one file that does not load is no reason to ask none of the others
    args = ["-p", "no:cacheprovider", "--continue-on-collection-errors"] + (["-n0"] if loads and importlib.util.find_spec("xdist") else []) \
        + (["--no-cov"] if loads and importlib.util.find_spec("pytest_cov") else [])
    code = int(pytest.main(args + files, plugins=[Plugin()]))
    if code == 5 and not out.of:
        out.empty.extend(files)
    if code == 2 and (out.errors or out.missing) or code in (0, 1, 5):
        return None
    # its settings, a plugin it does not have, a conftest.py that does not load: not one test was asked
    return "pytest ended with %d; what it printed says why" % code


def _not_loaded(suite):
    """Whether a file could not be imported: then unittest puts a test in its place that fails. No test is asked what it is."""
    import unittest
    return any(_not_loaded(t) if type(t) is unittest.TestSuite else type(t).__name__ == "_FailedTest" for t in suite)


def _said(noting):
    """What was noted. That it cannot be written down must not cost what the tests came to."""
    told = noting.told()
    try:
        json.dumps(told)
        return told
    except (TypeError, ValueError, RecursionError):
        return dict(told, calls={})


def with_unittest(root, files, out, lines):
    import unittest
    given = lines.noting

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            super().startTest(test)
            lines.again()
            module = type(test).__module__
            file = getattr(sys.modules.get(module), "__file__", None)
            if given is not None and file:
                given.test(os.path.relpath(os.path.abspath(file), root).replace("\\", "/"), test.id()[len(module) + 1:])

        def stopTest(self, test):
            super().stopTest(test)
            if given is not None:
                given.test(None, None)

        def addSuccess(self, test):
            super().addSuccess(test)
            out.note(test.id(), "passed")

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            out.note(test.id(), "skipped")

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err)
            out.note(test.id(), "passed")

        def addFailure(self, test, err):
            super().addFailure(test, err)
            out.failed(test.id(), self._exc_info_to_string(err, test))

        def addError(self, test, err):
            super().addError(test, err)
            out.failed(test.id(), self._exc_info_to_string(err, test))

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            out.note(test.id(), "failed")

        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err is not None:
                out.failed(test.id(), self._exc_info_to_string(err, test))

    suite = unittest.TestSuite()
    for rel in files:
        folder, name = os.path.split(os.path.join(root, rel.replace("/", os.sep)))
        # a test in a package is imported as part of it, as `python -m unittest` from the root does
        top = root if os.path.isfile(os.path.join(folder, "__init__.py")) else folder
        found = unittest.TestLoader().discover(folder, pattern=name, top_level_dir=top)
        if not found.countTestCases():
            out.empty.append(rel)
        if given is not None and _not_loaded(found):
            given.lost.add(rel)
        suite.addTests(found)
    unittest.TextTestRunner(resultclass=Result, buffer=False).run(suite)


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        spec = json.load(f)
    root, here = spec["root"], os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [root] + [p for p in sys.path if os.path.abspath(p or ".") != here]
    reach(sources(root, spec["files"], bool(spec.get("apart"))), bool(spec.get("apart")))
    sys.argv = ["pytest"] + spec["files"]
    found = importlib.util.spec_from_file_location("_flowreview_given", os.path.join(here, "given.py"))
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    given = spec.get("given")
    noting = module.Given(root, given["wanted"], given["tests"], given.get("only")) if given else None
    outcomes, lines, broken = Outcomes(root, module.Describe(root).clean), Lines(root, spec["watch"], noting), None
    runner = "pytest" if importlib.util.find_spec("pytest") else "unittest"
    lines.start()
    try:
        if runner == "pytest":
            broken = with_pytest(spec["files"], outcomes, lines)
        else:
            with_unittest(root, spec["files"], outcomes, lines)
    except KeyboardInterrupt:
        broken = "interrupted"
    except BaseException as exc:                 # a test that ends the program ends the others too
        broken = "%s: %s" % (type(exc).__name__, exc)
    finally:
        lines.stop()
        if noting is not None:
            noting.stop()
    with open(spec["out"], "w", encoding="utf-8") as f:
        json.dump({"runner": runner, "tests": outcomes.told(), "broken": broken, "lost": lines.lost, "started": len(lines.starting),
                   "foreign": bool(spec.get("apart")) and from_folder(spec["apart"]),
                   "python": sys.version.split()[0], "given": _said(noting) if noting is not None else None,
                   "lines": {rel: sorted(found) for rel, found in lines.ran.items() if found}}, f)


if __name__ == "__main__":
    main()
