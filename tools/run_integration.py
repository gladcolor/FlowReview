"""Run the extension-host scenario (tests/integration/index.js) in real VS Code.

    python tools/run_integration.py             # isolated instance; falls back to --attach if it cannot start
    python tools/run_integration.py --attach    # use the VS Code that is already running
    python tools/run_integration.py --assistant codex   # as --attach, and the change request of the
                                                        # scenario is handed to a real assistant in a
                                                        # terminal of VS Code (spends its account)
    python tools/run_integration.py --live <codex> [--keep FILE]   # isolated, tests/integration/live.js: a real
                                                        # assistant changes the demo while the extension
                                                        # watches (spends its account)
        ... --live <codex> --first feature|refactor     # the same without a kept run: the page makes one call
                                                        # on both versions. `refactor` must change no result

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

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from tidy import remove_tree          # noqa: E402  (a scratch folder that is really gone)
DEMO = os.path.join(REPO, "examples", "imputation-demo")
# The pictures this run takes are kept in the repository. The person the scenario acts as is
# named so, and not after whoever sits at this machine (the extension would take Git's user.name).
REVIEWER = "reviewer"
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
            print("        " + r.get("detail", "").replace("\n", "\n        ")[:4000])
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


def isolated(code, live="", keep="", first=""):
    base = tempfile.mkdtemp(prefix="flowreview-vscode-")
    try:
        project, runs = prepare(base)
        out = os.path.join(base, "results.json")
        env = clean_env()
        env.update(FLOWREVIEW_TEST_OUT=out, FLOWREVIEW_TEST_RUNS=runs, FLOWREVIEW_TEST_REVIEWER=REVIEWER, FLOWREVIEW_LIVE_PROGRAM=live, FLOWREVIEW_LIVE_FIRST=first)
        cmd = [code, "--extensionDevelopmentPath=" + REPO,
               "--extensionTestsPath=" + os.path.join(REPO, "tests", "integration", "live.js" if live else "index.js"),
               "--user-data-dir=" + os.path.join(base, "user-data"),
               "--extensions-dir=" + os.path.join(base, "extensions"),
               "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes",
               "--disable-telemetry", "--new-window", project]
        print("starting an isolated VS Code instance ...", flush=True)
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900 if live else 300,
                                  encoding="utf-8", errors="replace")
            exit_code, tail = proc.returncode, (proc.stdout or "")[-1500:] + (proc.stderr or "")[-1500:]
        except subprocess.TimeoutExpired:
            exit_code, tail = -1, "timed out"
        if "currently being updated" in tail:
            print("VS Code has an update staged and will not start a second instance.")
            return None
        results, failed = report(out, "isolated VS Code", "(exit code %s)" % exit_code)
        if not results:
            print("no results were written; output tail:\n" + tail)
            return 1
        if keep and os.path.isfile(out + ".live.json"):
            shutil.copyfile(out + ".live.json", keep)
        return 1 if failed or exit_code != 0 else 0
    finally:
        remove_tree(base)


def attach(code, assistant=""):
    root = os.path.join(REPO, ".selftest")          # inside this folder so it shares its workspace trust
    remove_tree(root, tries=10)
    # An earlier run can leave empty folders that the sync client still holds.
    # They must not stop this run, so each run works in a folder of its own.
    base = os.path.join(root, time.strftime("run-%H%M%S"))
    os.makedirs(base, exist_ok=True)
    try:
        project, runs = prepare(base)
        out = os.path.join(base, "results.json")
        with open(os.path.join(project, ".flowreview-selftest.json"), "w", encoding="utf-8") as f:
            json.dump({"out": out, "runs": runs, "closeWindow": True, "assistant": assistant,
                       "reviewer": REVIEWER}, f)
        if assistant:
            # The copy lies inside this repository. An assistant looks upward for the project it is
            # in and would take this repository's AGENTS.md for its instructions; an (empty) `.git`
            # folder makes the copy the top. Git itself does not take an empty folder for a repository.
            os.makedirs(os.path.join(project, ".git"), exist_ok=True)
        print("opening an Extension Development Host window in the running VS Code ...", flush=True)
        subprocess.run([code, "--extensionDevelopmentPath=" + REPO, "--new-window", project],
                       env=clean_env(), capture_output=True, timeout=120)
        # the scenario reloads the window once on the way (to prove the canvas is restored)
        deadline = time.time() + (360 if not assistant else 960)   # an assistant takes its time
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
            if remove_tree(root, tries=1):
                break
        else:
            print("note: empty folders remain under .selftest/ (still held by the closing window or "
                  "the sync client); they are ignored by Git and can be deleted")


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")      # a console that has no sign for a mark on the page
    code = find_code()
    if code is None:
        print("VS Code not found; integration test skipped")
        return 2
    assistant = ""
    if "--assistant" in argv:
        # Opt-in, and it spends the owner's account: the change request of the scenario is handed to a
        # real assistant in a terminal of VS Code, typed as the extension types it, on the copy of
        # the demo this run works in. Only `codex` is known to work without a person at the keyboard.
        assistant = argv[argv.index("--assistant") + 1]
        return attach(code, assistant)
    if "--live" in argv:
        keep = argv[argv.index("--keep") + 1] if "--keep" in argv else ""
        first = argv[argv.index("--first") + 1] if "--first" in argv else ""
        if first not in ("", "feature", "refactor"):
            print("--first takes feature or refactor")
            return 2
        status = isolated(code, argv[argv.index("--live") + 1], keep, first)
        return 2 if status is None else status
    if "--attach" in argv:
        return attach(code)
    status = isolated(code)
    if status is None:
        print("falling back to --attach\n")
        return attach(code)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
