"""Take pictures of the canvas preview without a person at the mouse.

    python tools/preview_shot.py                       # the set of pictures the docs use
    python tools/preview_shot.py "data=plumb&level=2" out.png [width height]

Serves the repository on a free local port, opens tools/preview.html in a
headless Chrome (or Edge) with a throwaway profile, and saves what it draws.
Nothing is installed or downloaded; the browser already on the machine is
used, apart from the profile of whoever sits at it.

The address takes what tools/preview.html documents: data, theme, lang, flow
(bundle | all | selection | off), level, view, select.
"""

import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from tidy import remove_tree          # noqa: E402  (a scratch folder that is really gone)
SHOTS = os.path.join(ROOT, "docs", "screenshots")

BROWSERS = [
    os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Google", "Chrome", "Application", "chrome.exe"),
    os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), "Google", "Chrome", "Application", "chrome.exe"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), "Microsoft", "Edge", "Application", "msedge.exe"),
    os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Microsoft", "Edge", "Application", "msedge.exe"),
]

# (query, file, width, height): the pictures the documents refer to. Those of the demo are published;
# those under plumb/ show a private project and stay in the working folder (and need its preview data).
DEFAULT = [
    ("data=demo&flow=all&level=2", "preview-dataflow-all-demo.png", 1500, 1300),
    ("data=demo&level=2", "preview-dataflow-bundled-demo-level2.png", 1500, 1500),
    ("data=demo", "preview-dataflow-bundled-demo.png", 1400, 1000),
    ("data=demo&select=impute_missing", "preview-dataflow-bundled-demo-selected.png", 1400, 1000),
    # the change loop on the demo: a request that was handed on, came back changed and was seen in a run
    ("data=demo-loop&select=column_median&level=2", "preview-change-loop.png", 1500, 1300),
    # the same request with "Show on the graph": the step it changed, framed where it is
    ("data=demo-loop&level=2&select=column_median&changes=1", "preview-change-marks.png", 1500, 900),
    # and what the change did to the values: the steps that recorded something else in a run after it
    ("data=demo-loop&level=2&select=column_median&effect=1", "preview-change-effect.png", 1500, 1250),
    ("data=demo-three&level=2&select=for column in columns&effect=1", "preview-change-three.png", 1500, 1400),
    # a rule: what a person said must hold between two calls, failing on the version that lets the test rows in
    # (set beside the comparison of its two runs), and seen from the top, where the closed card says something inside does not hold
    ("data=demo-rule&level=2&select=column_median&compare=1&tab=step", "preview-rule.png", 1500, 1300),
    ("data=demo-rule&tab=overview", "preview-rule-overview.png", 1400, 1000),
    # ways to run the flow that were kept: one run again on this code, one not since the change;
    # and the form that keeps a run, with the step selected on the graph offered as what it must reach
    ("data=demo-scenario&level=2&tab=runs&run=r_demo_scenario", "preview-scenario.png", 1500, 1300),
    ("data=demo-scenario&level=2&tab=runs&run=r_demo_v1&select=column_median&keep=r_demo_v1", "preview-scenario-keep.png", 1500, 1300),
    ("data=demo-step&level=2&tab=runs&run=r_demo_step", "preview-scenario-step.png", 1500, 1300),
    ("data=demo-plan-scenarios&level=2&select=column_median&tab=step", "preview-plan-scenarios.png", 1500, 1400),
    ("data=demo-plan-scenario-question&level=2&select=column_median&tab=step", "preview-plan-scenario-question.png", 1500, 1300),
    ("data=demo-plan-scenario-question&level=2&tab=runs&run=r_plan_after", "preview-plan-scenario-row.png", 1500, 1300),
    ("data=demo-plan-scenario-settled&level=2&select=column_median&tab=step", "preview-plan-scenario-settled.png", 1500, 1300),
    # what will settle a request, said when it was asked: open after the change, while the run that was
    # asked for is not there (preview-change-loop.png is the same request with all of it there); and in Chinese
    ("data=demo-plan&level=2&select=column_median", "preview-plan-open.png", 1500, 1300),
    ("data=demo-loop&level=2&select=column_median&lang=zh&theme=light", "preview-plan-settled-zh.png", 1500, 1300),
    # read as behaviour, with an assistant's captions; and the same steps read as code
    ("data=demo-loop&level=2", "preview-read-behavior.png", 1400, 1300),
    ("data=demo-loop&level=2&read=code", "preview-read-code.png", 1400, 1300),
    # the project page with the work that is asked for
    ("page=overview&data=demo-loop", "preview-overview-work.png", 1300, 1000),
    ("page=check&data=demo&asked=1", "preview-check.png", 1100, 1640),
    # what a changed function does now, with one step followed, between what a run gave before the change and after it
    ("page=check&data=flow&pick=impute_missing:3", "preview-check-flow.png", 1100, 1800),
    # what a real assistant did to the demo, and what that did to its result
    ("page=check&data=live", "preview-check-live.png", 1100, 1840),
    # every test passes, and three functions answer otherwise to the inputs of the tests
    ("page=check&data=answers", "preview-check-answers.png", 1100, 1240),
    ("page=check&data=image&at=flows", "../../media/walkthrough/check.png", 1100, 1330),
    ("data=plumb&flow=all", "plumb/preview-dataflow-all.png", 1500, 1000),
    ("data=plumb", "plumb/preview-dataflow-bundled.png", 1500, 1000),
    ("data=plumb&select=Load the capture and prepare", "plumb/preview-dataflow-bundled-selected.png", 1500, 1000),
    ("data=plumb&flow=all&level=2", "plumb/preview-dataflow-all-level2.png", 2900, 1700),
    ("data=plumb&level=2", "plumb/preview-dataflow-bundled-level2.png", 1700, 2700),
    ("data=plumb&lang=zh&theme=light", "plumb/preview-dataflow-bundled-zh-light.png", 1500, 1000),
]


def browser():
    for path in BROWSERS:
        if path and os.path.isfile(path):
            return path
    for name in ("chrome", "chromium", "msedge", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    handler = functools.partial(Quiet, directory=ROOT)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def shoot(exe, port, query, out, width, height, profile):
    query = "&".join(k + "=" + quote(v, safe="") for k, v in (part.split("=", 1) for part in query.split("&") if "=" in part))
    # page=overview asks for the project page instead of the canvas, page=check for the quick check
    page = "overview.html" if "page=overview" in query else "check.html" if "page=check" in query else "preview.html"
    url = "http://127.0.0.1:%d/tools/%s?%s&fresh=1" % (port, page, query)
    if os.path.exists(out):
        os.remove(out)
    cmd = [
        exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
        "--user-data-dir=" + profile, "--window-size=%d,%d" % (width, height), "--virtual-time-budget=6000",
        "--screenshot=" + out, url,
    ]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return os.path.isfile(out) and os.path.getsize(out) > 2000, (done.stderr or "").strip()[-400:]


def main(argv):
    exe = browser()
    if not exe:
        print("no Chrome or Edge found; nothing taken")
        return 2
    shots = [s for s in DEFAULT if "data=plumb" not in s[0] or os.path.isfile(os.path.join(ROOT, "tools", "preview-data", "plumb.json"))]
    if len(argv) >= 2:
        shots = [(argv[0], os.path.abspath(argv[1]), int(argv[2]) if len(argv) > 2 else 1500, int(argv[3]) if len(argv) > 3 else 1000)]
    server = serve()
    profile = tempfile.mkdtemp(prefix="flowreview-shot-")
    failed = 0
    try:
        for query, name, width, height in shots:
            out = name if os.path.isabs(name) else os.path.join(SHOTS, *name.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            ok, err = shoot(exe, server.server_address[1], query, out, width, height, profile)
            # a picture asked for elsewhere may be on another drive, which has no path relative to this one
            shown = os.path.relpath(out, ROOT) if os.path.abspath(out).lower().startswith(ROOT.lower() + os.sep) else out
            print(("wrote " if ok else "FAILED ") + shown + "  (" + query + ")" + ("" if ok else "\n  " + err))
            failed += 0 if ok else 1
    finally:
        server.shutdown()
        remove_tree(profile)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
