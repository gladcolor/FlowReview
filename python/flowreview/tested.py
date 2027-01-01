"""What the tests of the project showed of a change: which of them passed on this code, and
which of the changed steps they executed.

``run`` EXECUTES the project's tests (and what is kept on the changed functions) and is only
ever started by a person or on their word: ``flowreview_record.py --changed``. ``read`` is what
the quick check asks: the last result, if it is about the code as it is.

A line that ran is not a line that was judged: a test can call a function and look at nothing.
So a result says "ran", and what the tests themselves check is looked at apart
(``changecheck.py``: a test that checks less, or checks nothing).
"""

from __future__ import annotations

import dis
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone

from . import versions
from .model import FlowReviewError
from .project import in_the_cloud
from .veil import veil

FILE = "tested.json"
NAMES = 5000         # names of tests that passed which are kept
WORDS = 3            # tests that failed before in another way of which the words are kept


def code_of(project):
    """One digest over every Python file of the project: any edit makes a result an old one. A file whose
    contents are only in the cloud counts by its size and time."""
    whole = hashlib.sha256()
    for rel in sorted(project.files()):
        try:
            st = os.stat(os.path.join(project.root, rel))
            data = b"%d %d" % (st.st_size, st.st_mtime_ns) if in_the_cloud(st) else project.read(rel, 1 << 26)
        except OSError:
            data = b"?"
        whole.update(rel.encode("utf-8", "surrogatepass") + b"\0" + hashlib.sha256(data).digest())
    return whole.hexdigest()


def data_of(root, paths):
    """``{path: digest}`` of files that are not Python; None for one that is not there."""
    out = {}
    for path in paths:
        at = os.path.join(root, path.replace("/", os.sep))
        try:
            st = os.stat(at)
            if in_the_cloud(st) or st.st_size > 1 << 24:     # not fetched, and not read to its end
                out[path] = "%d %d" % (st.st_size, st.st_mtime_ns)
            else:
                with open(at, "rb") as f:
                    out[path] = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            out[path] = None
    return out


def _stood(project):
    """The size and the time of every Python file."""
    out = {}
    for rel in project.files():
        try:
            st = os.stat(os.path.join(project.root, rel))
            out[rel] = st.st_size, st.st_mtime_ns
        except OSError:
            out[rel] = None
    return out


def read(store, project):
    """The last result with ``state``: ``current`` or ``stale``. None when there is none."""
    try:
        found = store.read_json(store.path("cache", FILE))
    except FlowReviewError:
        return None
    if not isinstance(found, dict) or not isinstance(found.get("tests"), dict) or not isinstance(found.get("lines"), dict):
        return None
    current = not found.get("moved") and found.get("code") == code_of(project)
    return dict(found, state="current" if current else "stale")


def names(name, key):
    """Whether ``key`` (`folder/test_a.py::Case.test_b`) is the test its runner calls ``name``."""
    rel, _, qual = key.partition("::")
    file, found, rest = name.partition("::")
    if found:                                    # pytest, seen from its own root
        return rest.replace("::", ".") == qual and (("/" + file).endswith("/" + rel) or ("/" + rel).endswith("/" + file))
    return name.endswith("." + qual) and name[:-len(qual) - 1].rpartition(".")[2] == rel.rpartition("/")[2][:-3]


def executable(source, filename="<source>"):
    """The lines of a file that can run at all: a ``global`` or a bare type note never does."""
    out = set()
    try:
        queue = [compile(source, filename, "exec", dont_inherit=True)]
    except (SyntaxError, ValueError):
        return out
    while queue:
        code = queue.pop()
        out.update(line for _, line in dis.findlinestarts(code) if line)
        queue.extend(c for c in code.co_consts if hasattr(c, "co_code"))
    return out


def files_of(result, project, scope):
    """The test files to run: those that reach the change and those that changed, or all."""
    from .changecheck import is_test
    if scope == "none":
        return []
    named = lambda rel: rel.rpartition("/")[2].startswith("test") or rel.endswith("_test.py")
    if scope == "all":
        return sorted(rel for rel in project.files() if is_test(rel) and named(rel))
    found = {t["file"] for t in result["impact"]["tests"]}
    found.update(f["file"] for f in result["functions"] if f["test"] and f["change"] != "removed" and named(f["file"]))
    return sorted(rel for rel in found if project.has_file(rel))


def _tests(root, files, watch, python, apart=None, given=None):
    """Run the test files once, in a program of their own. ``given``: the functions whose calls are noted (``given.py``)."""
    folder = tempfile.mkdtemp(prefix="flowreview-tests-")
    spec, answer = os.path.join(folder, "spec.json"), os.path.join(folder, "answer.json")
    try:
        with open(spec, "w", encoding="utf-8") as f:
            json.dump({"root": root, "out": answer, "files": files, "watch": watch, "apart": apart, "given": given}, f)
        code = subprocess.call([python or sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "testrun.py"), spec],
                               cwd=root, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **dict({"PYTHONHASHSEED": "0"} if given else {}, **versions.apart(root) if apart else {})))
        try:
            with open(answer, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            raise FlowReviewError("tests-broken", "the tests ended the program that ran them (exit %s): nothing is known of them" % code)
    finally:
        for name in (spec, answer):
            if os.path.isfile(name):
                os.remove(name)
        os.rmdir(folder)


def _with(files, names, runner):
    """The test files these tests are in; all of them where the runner does not say it."""
    if runner != "pytest":                       # it says `folder/test_a.py::test_b`, seen from its own root
        return files
    return [rel for rel in files if any(("/" + name.partition("::")[0]).endswith("/" + rel) or
                                        ("/" + rel).endswith("/" + name.partition("::")[0]) for name in names)]


def _once_more(root, files, found, known, python, say):
    """What looks like a fault of the change is run again on the same code, as it was run on the version before:
    without the other test files and without a note of its calls. ``unsteady``: it passes there. Another test left
    something behind, or it fails now and then, or being watched disturbs it: that is no evidence."""
    doubt = [name for name, then in known.items() if then in ("passed", "unknown")]
    if not doubt:
        return
    say("\nThe files with a failure once more, on this code: do they fail each time?")
    try:
        again = _tests(root, _with(files, list(known), found["runner"]), [], python)["tests"]
    except FlowReviewError:
        return
    for name in doubt:                           # a file that did not load goes by its own name, and its tests are there now
        if name not in again["why"] and (again["of"].get(name) == "passed" or any(other.startswith(name + "::") for other in again["of"])):
            known[name] = "unsteady"


def _before(root, since, files, found, python, say, was=None):
    """Whether what fails now failed before the change: ``passed``, ``same`` (with the same words),
    ``other`` (it failed there too, in another way: files that are not in Git may be what it
    misses) or ``unknown``, for each failing test; and the words of the first ``other`` ones, then
    and now. The old version is laid out in the temporary folder."""
    failing = found["tests"]["failing"]
    known, words = dict.fromkeys(failing, "unknown"), {}
    files = _with(files, failing, found["runner"])
    folder = os.path.realpath(tempfile.mkdtemp(prefix="flowreview-before-"))
    try:
        versions.lay_out(root, versions.commit_of(root, since), folder, was)
        files = [rel for rel in files if os.path.isfile(os.path.join(folder, rel.replace("/", os.sep)))]
        if not files:
            return known, words
        say("\nThe same tests on the version before the change, in a copy in the temporary folder: did they fail there too?")
        old = _tests(folder, files, [], python, apart=root)
        if old["foreign"]:           # installed in place: the copy was tested on the code of the project itself
            return known, words
        for name in failing:
            if old["tests"]["of"].get(name) == "passed":
                known[name] = "passed"
            elif name in old["tests"]["why"]:
                then, now = old["tests"]["why"][name], found["tests"]["why"].get(name, "")
                known[name] = "same" if then == now else "other"
                if then != now and len(words) < WORDS:
                    words[name] = _apart(veil(then), veil(now))
    except (OSError, tarfile.TarError, FlowReviewError):
        pass
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return known, words


def _apart(then, now, lead=40):
    """Two texts to be read beside each other: long ones from a little before the place where they part."""
    at = len(os.path.commonprefix([then, now])) - lead
    return [then, now] if at < lead or max(len(then), len(now)) < 3 * lead else ["…" + then[at:], "…" + now[at:]]


def run(root, store, since="HEAD", scope="reach", python=None, say=print, was=None, both=True):
    """Run what speaks for the change and keep the result. Returns it, or None without tests.
    ``both``: also what the changed functions answer to the same inputs on the version before (``answers.py``)."""
    from . import answers
    from .changecheck import _Check, check, is_test
    from .project import Project
    result = check(root, since, store=store, was=was)
    recorder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flowreview_record.py")
    for item in result["impact"]["kept"]:
        if item["state"] in ("stale", "not-run"):
            say("\nThe kept %s “%s”:" % (item["kind"], item["title"]))
            subprocess.call([python or sys.executable, recorder, "--root", root, "--store", store.dir]
                            + item["run"].split(" ", 1), cwd=root)
    project = Project(root)
    files = files_of(result, project, scope)
    if not files:
        return None
    before, stood = code_of(project), _stood(project)
    # where a trace function is needed it is kept to what changed: it costs time
    cheap = sys.version_info >= (3, 12)
    watch = sorted(project.files()) if cheap else sorted(
        f["path"] for f in result["files"] if f["path"].endswith(".py") and f["status"] != "removed")
    compared = watched = None
    if both:
        compared = _Check(root, since, None, None, was=was)
        compared.compare()
        watched = answers.twins(compared)
    given = {"wanted": [twin["after"] for twin in watched], "tests": [rel for rel in project.files() if is_test(rel)]} if watched else None
    say("\nRunning %d test file%s in %s" % (len(files), "" if len(files) == 1 else "s", project.root))
    began = time.time()
    found = _tests(project.root, files, watch, python, given=given)
    if found["tests"]["failing"]:
        found["tests"]["before"], found["tests"]["words"] = _before(project.root, since, files, found, python, say, was)
        _once_more(project.root, files, found, found["tests"]["before"], python, say)
    found["data"], found["ended"] = data_of(project.root, [f["path"] for f in result["impact"]["files"]]), time.time()
    passing = {}                                 # name without its parameters -> how often it passed
    for name, came in found["tests"]["of"].items():
        name = name.partition("[")[0]
        if came == "passed" and (name in passing or len(passing) < NAMES):
            passing[name] = passing.get(name, 0) + 1
    found["tests"]["passing"] = passing
    for name in ("of", "why"):
        found["tests"].pop(name)
    found.pop("foreign")
    noted = found.pop("given")

    def keep():
        after = Project(root)
        code = code_of(after)
        moved = code != before and _stood(after) != stood    # a file that was only in the cloud is fetched when a test loads it
        found.update(schema="flowreview.tested/1", at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     scope=scope, files=files, watched=watch, code=before if moved else code, moved=moved)
        store.ensure()
        store.write_json(store.path("cache", FILE), found, compact=True)
    keep()                                       # what follows takes longer and may be stopped: this much is known
    if given:
        noted["began"] = began
        found["answers"] = answers.run(compared, watched, noted, python, say, _tests, was)
        keep()
    return found
