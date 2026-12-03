# Acceptance

How each bullet of spec section 8 is exercised, and what has actually been run.

## What was run, and where it stands

| Layer | How | Result on 2026-11-26 |
|---|---|---|
| Model and CLI | `python tools/acceptance.py` (38 checks on a throwaway copy of the demo; both versions really run under the recorder) | 38 of 38 pass |
| Python units | `python tools/run_tests.py python` | 100 tests pass |
| Canvas logic and extension host | `python tools/run_tests.py js` (view tree and levels, network, rows and outline layout, value panels, bundled data flow, references, and the host scenario against a stub of the VS Code API) | 59 tests pass |
| Real VS Code | `python tools/run_integration.py --attach` (the scenario inside an Extension Development Host window of VS Code 1.147.0, including a real window reload) | 35 of 35 pass |
| Canvas rendering | pictures taken by the webview itself during that run (`docs/screenshots/`), plus `tools/preview.html` in Chrome with demo, image and PLUMB data | looked at: network, rows and outline views, columns, dragging cards with a real mouse (browser only), expansion, edges and their labels, revision bars, the Values panel with text and with pictures, run comparison, inspector, dark and light, English and Chinese |
| AI round trip | context built by the tool, answered by an AI assistant, references resolved (`examples/imputation-demo/ai-roundtrip/`) | 9 references: 8 current, 1 correctly reported as pointing at the baseline |
| Package | `python tools/build_vsix.py --check`, then `code --install-extension` into a throwaway `--extensions-dir` | builds, verifies, installs; the installed copy's analyzer runs |

The pictures, in this order: PLUMB's entry function as a network in the browser
preview (49 cards in three columns, whole on one screen); the image example
(`examples/image-demo`) there, two runs compared, the intermediate images of A
and B side by side; then the canvas in VS Code with the changed step still
unverified (hatched bar beside its card; its inputs in blue, what it feeds in
pink), and during the comparison of the two runs, with the two steps of
interest pinned so that the values both runs recorded show in the Values panel
under the graph.

![PLUMB as a network](screenshots/plumb/preview-network-plumb.jpg)

Levels (2026-11-26, later the same day; the picture above is now what "Level
2" shows). PLUMB's entry function as it opens: five stages an assistant named
and a loop. Then one stage opened in place with a step selected, its own
edges in colour over the stage's; and a stage as a graph of its own, with the
way back above it.

![PLUMB as stages](screenshots/plumb/preview-levels-overview.png)

The project overview (2026-11-26, evening): PLUMB_fork scanned, with the notes
an assistant wrote beside the facts.

![The project overview of PLUMB](screenshots/plumb/preview-overview-plumb.jpg)

The same graph after Codex was run on it for real (stages, review records):
closed cards say what is still open inside them, and the selected loop lists
it under "Inside this" (内部待处理).

![What is open inside, rolled up](screenshots/plumb/preview-levels-rollup.jpg)

The whole project as one graph (2026-11-27): PLUMB_fork, its entries side by
side under the project, then `restore_capture` opened in place.

![The project as one graph](screenshots/plumb/preview-project-graph.jpg)

Pictures under `screenshots/plumb/` were taken on PLUMB, a private project.
They are in the owner's working folder and not in the Git repository, so they
do not show there. The same thing on the public demo, with the calls of `main`
opened: every edge on its own, then bundled, then one step selected.

![The demo, every edge on its own](screenshots/preview-dataflow-all-demo.png)

![The demo, bundled](screenshots/preview-dataflow-bundled-demo-level2.png)

![The demo, bundled, impute_missing selected](screenshots/preview-dataflow-bundled-demo-selected.png)

Bundled data flow (2026-11-27). The same six cards of PLUMB's entry function,
first with every edge on its own ("Data flow: all", the picture until then),
then bundled, then with the first stage selected:

![Every edge on its own](screenshots/plumb/preview-dataflow-all.png)

![Bundled: an arrow to the next row, one line for what is kept](screenshots/plumb/preview-dataflow-bundled.png)

![Bundled, one stage selected: its own paths along the line](screenshots/plumb/preview-dataflow-bundled-selected.png)

The same function one level further open, bundled (one column, read downwards):

![Bundled, level 2](screenshots/plumb/preview-dataflow-bundled-level2.png)

![An entry opened inside the project graph](screenshots/plumb/preview-project-graph-open.jpg)

![A stage opened in place, one step selected](screenshots/plumb/preview-levels-stage-open.jpg)

![A stage as a graph of its own](screenshots/plumb/preview-levels-enter-stage.png)

![Pictures as values, two runs compared](screenshots/preview-values-panel.jpg)

![The changed step, behavior not yet verified](screenshots/vscode-canvas-change-pending.png)

![Run comparison with the first difference marked](screenshots/vscode-canvas-run-comparison.png)

The isolated mode of `tools/run_integration.py` (a separate VS Code process with
a throwaway profile) could not start: VS Code had an update staged and refuses a
second process until it is restarted. The runner falls back to `--attach`.

## Walking it by hand in VS Code

Use the demo: `examples/imputation-demo/README.md` has the click-by-click
version. The spec's bullets map to it like this.

1. **Choose an entry, see the flow.** Open `examples/imputation-demo/project`,
   put the cursor in `main` of `run_analysis.py`, run *Flow Review: Generate
   Flow for Function at Cursor*. Expect five steps and a return; drag one
   somewhere else and it stays, *Tidy up* puts it back. Double-click a step
   that calls a function: the callee alone, the way back above it; Backspace
   returns. Ctrl-click two steps, *Group…*, type a name, Enter: one stage card
   in their place; its Step tab renames and dissolves it. Open
   `impute_missing`, select `column_median`: *Comes from* lists `train` but not
   `test`; the two `fill` steps read `test` and `medians`.
   Automated: acceptance section 1.
2. **Confirm the baseline, open the new version.** Overview → *Confirm this
   graph as the baseline*. Then `python ../use_version.py v2`. The canvas
   re-analyzes; `column_median` gets a hatched revision bar and the text
   "Implementation changed, behavior not yet verified"; the Overview says the
   data into it "now carries train, test".
   Automated: acceptance section 2.
3. **Import both runs.** Runs → *Import run record…* → `../runs/v1.json` and
   `../runs/v2.json`. The bar turns solid. `v1` is listed under "Runs of other
   graph versions" with *Open its graph*, which shows the old graph with that
   run on it. *Compare* flags the earliest observed difference inside
   `column_median`, shows `out_dir` and the code version as not held equal,
   and the result 4.375 vs 4.6.
   Automated: acceptance section 3.
4. **Ask an AI.** Select `column_median`, Ask AI tab, type "测试集是否参与估计？",
   tick both runs, *Preview what will be sent*, *Copy*. Paste the assistant's
   answer back; its `[[fr:…]]` references become buttons that jump to the step,
   or open the old graph for a baseline reference. A reference that does not
   resolve is shown as such.
   Automated: acceptance section 4 (with a scripted answer; no AI service is
   called by the tests).
5. **Leave a judgement.** Step tab → *Add a record* → decision, "仅允许训练集
   参与拟合", *Confirmed by me*. Close VS Code, reopen: the record, the baseline
   and the change are all there. In a new assistant session, the `status`
   command returns the same three things.
   Automated: acceptance section 5.
6. **Unknowns and read-only.** Open `examples/dynamic-calls`, generate the flow
   for `apply` in `plugin_runner.py`: five steps carry a `?` and the Overview
   lists why. No `EXECUTED_PROOF.txt` appears. `git status` in the demo project
   shows only your own edit and the untracked `.flowreview/`.
   Automated: acceptance section 6 (file hashes, `git status`, `HEAD`, index,
   stash, and the absence of `__pycache__`).

## What the automated checks do not cover

- A hand on a mouse. Pointer and key handlers are driven with synthetic events
  in the real webview; trackpad pinch and scroll inertia are untested.
- The native file dialogs (import a run, export JSON) and the context menus.
- Themes other than the default dark one in VS Code itself.
- Projects much larger than PLUMB (71 functions, about 1,600 steps).
