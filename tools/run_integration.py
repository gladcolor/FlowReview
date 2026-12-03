"""Run the extension-host scenario (tests/integration/index.js) in real VS Code.

    python tools/run_integration.py             # isolated instance; falls back to --attach if it cannot start
    python tools/run_integration.py --attach    # use the VS Code that is already running

Two ways to get a real extension host:

isolated  A separate VS Code process with a throwaway profile (its own
          --user-data-dir and --extensions-dir), started with
          --extensionTestsPath. Your settings and extensions are untouched.
          VS Code refuses to start a new process while it has an update staged
          ("Code is currently being updated").

attach    Opens an Extension Development Host window in the VS Code you are
          already running, on a scratch copy of the demo project under
          .selftest/ in this repository. The extension, loaded from source,
          finds the marker file there, runs the scenario and closes the window
          again. This uses your normal profile: your other extensions load in
          that window too, and the scratch folder shows up in "recent folders".

Either way a window appears for some seconds and closes by itself. Both modes
record what the canvas actually rendered in the webview.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(REPO, "examples", "imputation-demo")
SKIP = shutil.ignore_patterns(".flowreview", "__pycache__", "outputs")


def find_code():
    candidates = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, "Programs", "Microsoft VS Code", "Code.exe"))
    code = shutil.which("code") or shutil.which("code.cmd")
    if code:
        base = os.path.dirname(os.path.dirname(os.path.realpath(code)))
        candidates += [os.path.join(base, "Code.exe"), os.path.join(base, "code"), code]
    candidates += ["/Applications/Visual Studio Code.app/Contents/MacOS/Electron", "/usr/share/code/code"]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def prepare(base):
    """A scratch copy of the demo project plus real run records of both versions."""
    project = os.path.join(base, "project")
    shutil.copytree(os.path.join(DEMO, "project"), project, ignore=SKIP)
    work = os.path.join(base, "demo")
    os.makedirs(work)
    shutil.copytree(os.path.join(DEMO, "versions"), os.path.join(work, "versions"))
    scratch = os.path.join(work, "project")
    shutil.copytree(os.path.join(DEMO, "project"), scratch, ignore=SKIP)
    for name in ("use_version.py", "make_demo.py"):
        shutil.copyfile(os.path.join(DEMO, name), os.path.join(work, name))
    os.environ["GIT_CEILING_DIRECTORIES"] = base
    sys.path.insert(0, work)
    for name in ("make_demo", "use_version"):
        sys.modules.pop(name, None)
    import make_demo
    make_demo.RECORDER = os.path.join(REPO, "python", "flowreview_record.py")
    runs = os.path.join(base, "runs")
    for version in ("v1", "v2"):
        make_demo.record(version, scratch, runs, os.path.join(base, "outputs"))
    sys.path.remove(work)
    return project, runs


def report(out, how, note=""):
    results = []
    if os.path.isfile(out):
        with open(out, encoding="utf-8") as f:
            results = json.load(f)
    for r in results:
        tag = "SKIP" if r.get("skipped") else "PASS" if r["ok"] else "FAIL"
        print("  [%s] %s%s" % (tag, r["name"], ("  (%s)" % r["note"]) if r.get("note") else ""))
        if not r["ok"]:
            print("        " + r.get("detail", "").replace("\n", "\n        ")[:1200])
    failed = [r for r in results if not r["ok"]]
    skipped = [r for r in results if r.get("skipped")]
    print("\n%s: %d checks, %d passed, %d failed, %d skipped%s"
          % (how, len(results), len(results) - len(failed) - len(skipped), len(failed), len(skipped),
             ("  " + note) if note else ""))
    return results, failed


def clean_env():
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    for key in list(env):
        if key.startswith("VSCODE_") or key == "ELECTRON_NO_ATTACH_CONSOLE":
            env.pop(key)          # do not inherit the identity of the VS Code this terminal belongs to
    return env


def isolated(code):
    base = tempfile.mkdtemp(prefix="flowreview-vscode-")
    try:
        project, runs = prepare(base)
        out = os.path.join(base, "results.json")
        env = clean_env()
        env.update(FLOWREVIEW_TEST_OUT=out, FLOWREVIEW_TEST_RUNS=runs)
        cmd = [code, "--extensionDevelopmentPath=" + REPO,
               "--extensionTestsPath=" + os.path.join(REPO, "tests", "integration", "index.js"),
               "--user-data-dir=" + os.path.join(base, "user-data"),
               "--extensions-dir=" + os.path.join(base, "extensions"),
               "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes",
               "--disable-telemetry", "--new-window", project]
        print("starting an isolated VS Code instance ...", flush=True)
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300,
                                  encoding="utf-8", errors="replace")
            exit_code, tail = proc.returncode, (proc.stdout or "")[-1500:] + (proc.stderr or "")[-1500:]
        except subprocess.TimeoutExpired:
            exit_code, tail = -1, "timed out after 300 s"
        if "currently being updated" in tail:
            print("VS Code has an update staged and will not start a second instance.")
            return None
        results, failed = report(out, "isolated VS Code", "(exit code %s)" % exit_code)
        if not results:
            print("no results were written; output tail:\n" + tail)
            return 1
        return 1 if failed or exit_code != 0 else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


def attach(code):
    root = os.path.join(REPO, ".selftest")          # inside this folder so it shares its workspace trust
    shutil.rmtree(root, ignore_errors=True)
    # An earlier run can leave empty folders that the sync client still holds.
    # They must not stop this run, so each run works in a folder of its own.
    base = os.path.join(root, time.strftime("run-%H%M%S"))
    os.makedirs(base, exist_ok=True)
    try:
        project, runs = prepare(base)
        out = os.path.join(base, "results.json")
        with open(os.path.join(project, ".flowreview-selftest.json"), "w", encoding="utf-8") as f:
            json.dump({"out": out, "runs": runs, "closeWindow": True}, f)
        print("opening an Extension Development Host window in the running VS Code ...", flush=True)
        subprocess.run([code, "--extensionDevelopmentPath=" + REPO, "--new-window", project],
                       env=clean_env(), capture_output=True, timeout=120)
        # the scenario reloads the window once on the way (to prove the canvas is restored)
        deadline = time.time() + 360
        while time.time() < deadline and not os.path.isfile(out + ".done"):
            time.sleep(1)
        done = None
        if os.path.isfile(out + ".done"):
            with open(out + ".done", encoding="utf-8") as f:
                done = json.load(f)
        results, failed = report(out, "running VS Code" + (" %s" % done["vscode"] if done else ""))
        shots = sorted(n for n in os.listdir(base) if n.endswith(".png"))
        if shots:
            keep = os.path.join(REPO, "docs", "screenshots")
            os.makedirs(keep, exist_ok=True)
            for name in shots:
                shutil.copyfile(os.path.join(base, name), os.path.join(keep, name))
            print("pictures of the canvas as VS Code rendered it: docs/screenshots/ (%s)" % ", ".join(shots))
        if done is None:
            print("the window did not finish within 360 s. If it is waiting on a dialog "
                  "(workspace trust?), answer it and run this again.")
            return 1
        return 1 if failed or not results else 0
    finally:
        # the closing window (and a syncing cloud folder) can hold the directory for a moment
        for _ in range(30):
            time.sleep(1)
            shutil.rmtree(root, ignore_errors=True)
            if not os.path.exists(root):
                break
        else:
            print("note: empty folders remain under .selftest/ (still held by the closing window or "
                  "the sync client); they are ignored by Git and can be deleted")


def main(argv):
    code = find_code()
    if code is None:
        print("VS Code not found; integration test skipped")
        return 2
    if "--attach" in argv:
        return attach(code)
    status = isolated(code)
    if status is None:
        print("falling back to --attach\n")
        return attach(code)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
