# Algorithm Flow Review — agent onboarding

You are continuing work on a VS Code extension that turns existing Python source
into an interactive, reviewable algorithm flow graph shared by humans (canvas)
and AI (query CLI + JSON). Read this file, then `docs/HANDOFF.md` (live state:
what is done, what is verified, what is next). That is the whole handoff.

## Where things are

| Path | What |
|---|---|
| `algorithm-flow-review-spec.md` | The product spec (Chinese). The source of truth for behavior. |
| `docs/HANDOFF.md` | Live status, what is and is not verified, next steps, decisions, pitfalls. **Update it before you stop.** |
| `docs/MODEL_AND_QUERY_SPEC.md` | Schema and CLI reference: the contract humans and AI share. |
| `docs/ACCEPTANCE.md` | How spec §8 is exercised and what has actually been run. |
| `docs/superpowers/plans/2026-11-25-flow-review-extension.md` | The implementation plan: architecture, file map, tasks. |
| `docs/history/` | Conversation history of every session: start with the `*-log.md` session log, then `INDEX.md`. In Git: the session logs only. |
| `docs/screenshots/` | The canvas as VS Code rendered it, taken by the integration run, and pictures of the preview. `plumb/` under it is not in Git. |
| `python/flowreview/` | All model logic: analyzer, project scan, project graph, store, stages, diff, runs, reviews, query, AI context, recorder. Stdlib only. |
| `src/`, `media/`, `package.json` | The extension host code and the webview canvas. Plain JS, no build. |
| `examples/imputation-demo/` | The spec's demo: two source versions, fixed input, real run records, walk-through. |
| `examples/dynamic-calls/` | Unknown-call sample and proof that analysis never executes code. |
| `examples/image-demo/` | A toy image pipeline (NumPy) with two recorded runs whose values are pictures. |
| `examples/plumb/` | Store and review notes from analyzing PLUMB_fork, with the stages an assistant proposed for its entry function. Not in Git. |
| `tools/` | Test runner, acceptance walk, VSIX builder, preview, picture taker, history exporter. |

## Hard rules

1. **The analyzed project is read-only.** Never import or execute target code
   during analysis, and never write outside the store directory
   (`<project>/.flowreview/` or `--store`). This is the product's central promise;
   `tools/acceptance.py` section 6 checks it.
2. **PLUMB_fork is a read-only test target**
   (`../larvae/jello_restore/PLUMB_fork`, beside this folder on the owner's
   machine; a private repository).
   The user finds it hard to understand and wants to review its behavior and
   algorithm with this tool, then improve it. Never write into it; analyze it
   with `--store examples/plumb/store`. Background: `examples/plumb/PLUMB_NOTES.md`.
3. **No Node/npm on this machine.** Do not add a build step, TypeScript or npm
   dependencies. JS runs as written; JS tests run on VS Code's bundled runtime.
4. **The Python package is stdlib-only** and must work under `python -I`.
5. **Human-confirmed state is set only by the user** in the UI. Agents never
   pass `--human`.
6. Commit and push only when the user asks. The folder is a Git repository
   since 2026-12-03, public at https://github.com/gladcolor/FlowReview.
7. **Nothing taken from PLUMB goes into Git**, and of the conversation history
   only the session logs do. PLUMB is a private repository; the owner decided
   this when the repository was made public. `.gitignore` holds the list:
   `examples/plumb/`, `tools/preview-data/plumb*.json` and
   `overview-plumb.json`, `docs/screenshots/plumb/`, everything in
   `docs/history/` but `*-log.md`. Do not force-add any of it, do not paste
   PLUMB code or local paths into a tracked file, and before a push check
   `git ls-files | grep -i plumb` (it should list nothing).

## Everyday commands (run from the repo root)

```bash
python tools/run_tests.py            # all Python + JS tests (100 + 59)
python tools/run_tests.py python     # Python only; add a pattern: python "test_runs*.py"
python tools/run_tests.py js         # JS only (uses VS Code's bundled Node)
python tools/acceptance.py           # spec §8 end to end at the model level (38 checks)
python tools/run_integration.py      # the extension in real VS Code (35 checks, takes pictures); --attach uses the running one
python tools/build_vsix.py --check   # -> dist/flow-review-<version>.vsix
python tools/make_preview_data.py    # refresh tools/preview-data/ (canvas preview + JS test fixtures)
python tools/preview_shot.py         # pictures of the preview with a headless Chrome -> docs/screenshots/ (those of PLUMB into plumb/)
python tools/export_history.py       # refresh docs/history/ from the Claude Code transcript; --verify proves it complete

# analyze PLUMB_fork without touching it
python python/flowreview_cli.py --root "../larvae/jello_restore/PLUMB_fork" \
  --store examples/plumb/store analyze --entry "plumb/pipeline.py::restore_capture"
```

To look at the canvas without VS Code: `python -m http.server 8765`, then
`http://localhost:8765/tools/preview.html?data=demo` (or `data=plumb`,
`&theme=light`, `&lang=zh`; and `&flow=all`, `&level=2`, `&view=rows`,
`&select=<step label>` to ask for a picture by its address). The project overview page is
`tools/overview.html?data=plumb` (or `data=demo`); the whole project as one
graph is `tools/preview.html?data=plumb-project`.

## How the pieces fit

`src/extension.js` registers commands and link providers and owns nothing else.
`src/overview.js` is the project overview page (`media/overview.js` draws it
from the `overview` command, a read-only scan in `python/flowreview/scan.py`);
`src/assistant.js` writes a task for a command-line assistant and starts it in
a terminal, after asking.
`src/panel.js` asks the CLI for a `bundle` and posts it to the webview; every
user action in the webview comes back as a message that becomes one CLI call.
In the webview, `media/view.js` turns the model plus expansion state into a tree
of node instances: what is open by itself, by level or by hand, and which part
is shown on its own (see "Levels" in `docs/HANDOFF.md`). Stages, the groups of
steps that make the levels, are model data: `python/flowreview/stages.py` and
`stages.json` in the store. `media/graph.js` places the tree as a graph: cards, regions and
edges, in rows with lanes for the "Rows" view; `media/net.js` places the same
rows as the default "Network" view (cards near what they connect to, columns,
cards moved by hand); `media/layout.js` is the nested "Outline" view. In both graph views the data
flow is bundled unless the reader asks for every edge: what has to pass a row
goes along one line beside the rows of its container ("the line" in
`graph.js`, `tests/js/bus_layout.test.js`).
`media/canvas.js` draws whichever it is and handles dragging,
`media/values.js` and `media/dock.js` are the Values panel under the graph
(what a run recorded for the pinned steps, pictures included),
`media/details.js` is the side panel, `media/main.js` holds state. Change model
behavior in Python, with a test in `tests/python/`; change what is drawn in
`media/`, checking it in the preview.

## Before you stop

1. Run the tests you touched; record results honestly in `docs/HANDOFF.md`,
   including what you could not verify.
2. Update `docs/HANDOFF.md` (status, next steps, any new decision or pitfall).
3. Write or extend a session log in `docs/history/<date>-session-<n>-log.md`: what
   was asked (verbatim), what you decided and why, what you found. The harness
   transcript does not record everything you show the user.
4. Run `python tools/export_history.py` (Claude Code does this itself through the
   hook in `.claude/settings.json`).
