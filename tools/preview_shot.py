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
    url = "http://127.0.0.1:%d/tools/preview.html?%s&fresh=1" % (port, query)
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
        shutil.rmtree(profile, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
