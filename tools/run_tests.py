"""Run the test suites.

    python tools/run_tests.py            # python + js
    python tools/run_tests.py python [pattern]
    python tools/run_tests.py js

Python tests use the stdlib ``unittest``. JS tests use ``node:test``; when no
``node`` is on PATH they run on the runtime bundled with VS Code
(``ELECTRON_RUN_AS_NODE=1 Code.exe``), so no Node installation is needed.
"""

import glob
import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_node():
    """Return (argv prefix, env) for a JavaScript runtime, or (None, None)."""
    node = shutil.which("node")
    if node:
        return [node], dict(os.environ)
    candidates = []
    code = shutil.which("code") or shutil.which("code.cmd")
    if code:
        base = os.path.dirname(os.path.dirname(os.path.realpath(code)))
        candidates += [os.path.join(base, "Code.exe"), os.path.join(base, "code")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, "Programs", "Microsoft VS Code", "Code.exe"))
    candidates += ["/Applications/Visual Studio Code.app/Contents/MacOS/Electron",
                   "/usr/share/code/code", "/usr/bin/code"]
    for path in candidates:
        if os.path.isfile(path):
            env = dict(os.environ)
            env["ELECTRON_RUN_AS_NODE"] = "1"
            return [path], env
    return None, None


def run_python(pattern="test_*.py"):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    tests = os.path.join(REPO, "tests", "python")
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", tests, "-p", pattern, "-t", tests]
    print("$ python -m unittest discover tests/python -p %s" % pattern, flush=True)
    if not glob.glob(os.path.join(tests, pattern)):
        print("no Python tests found")
        return 5
    return subprocess.call(cmd, cwd=REPO, env=env)


def run_js(pattern="*.test.js"):
    node, env = find_node()
    if node is None:
        print("JS tests skipped: neither `node` nor a VS Code install was found.")
        return 2
    files = sorted(glob.glob(os.path.join(REPO, "tests", "js", pattern)))
    if not files:
        print("no JS tests found")
        return 5                                # as unittest does since Python 3.12: nothing was run, so nothing passed
    print("$ %s --test tests/js/%s" % (os.path.basename(node[0]), pattern), flush=True)
    # VS Code's binary is a GUI program: capture its output explicitly or it is lost on Windows
    proc = subprocess.run(node + ["--test", "--test-reporter=tap"] + files, cwd=REPO, env=env,
                          capture_output=True)
    text = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    failing = False                     # inside what a failing test says of itself
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("not ok", "# tests", "# pass", "# fail", "# skipped")):
            print(stripped)
            failing = stripped.startswith("not ok")
        elif failing:
            print(line.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"))
            failing = stripped != "..."
    return proc.returncode


def main(argv):
    which = argv[1] if len(argv) > 1 else "all"
    status = 0
    if which in ("all", "python"):
        status |= run_python(argv[2] if len(argv) > 2 and which == "python" else "test_*.py")
    if which in ("all", "js"):
        status |= run_js(argv[2] if len(argv) > 2 and which == "js" else "*.test.js")
    print("\nRESULT: %s" % ("PASS" if status == 0 else "FAIL (exit %d)" % status))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
