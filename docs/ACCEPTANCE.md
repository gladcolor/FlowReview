# Acceptance

How each bullet of spec section 8 is exercised, and what has actually been run.

## What was run, and where it stands

| Layer | How | Result on 2026-11-26 |
|---|---|---|
| Model and CLI | `python tools/acceptance.py` (38 checks on a throwaway copy of the demo; both versions really run under the recorder) | 38 of 38 pass |
| Python units | `python tools/run_tests.py python` | 539 tests pass (2026-12-12, 19:48) |
| Canvas logic and extension host | `python tools/run_tests.py js` (view tree and levels, network, rows and outline layout, value panels, bundled data flow, reading as behaviour, the states of a change request, references, the manifest and its walkthrough, what a change did to the values, what will settle a request, scenarios, the command lines typed into every shell found on the machine, and the host scenario against a stub of the VS Code API) | 187 tests pass (2026-12-12, 19:48) |
| Real VS Code | `python tools/run_integration.py --attach` (the scenario inside an Extension Development Host window of VS Code 1.147.0, including a real window reload) | 44 of 44 pass in VS Code 1.149.0 (2026-12-12 19:42), among them a scenario (a recorded run kept in the canvas with the step it must reach; named in the task for an assistant; named in the plan of a change request, whose scenario item is open with "not known" after the edit and settled by the same run after the person's answer; made again in a terminal of VS Code after an edit of that very step: not known, the two buttons offered, an assistant refused, reached once the person said "it is this step", with no new run, and reached by the next run; not offered as before once the data file changed), a rule and what settles a request (the rule stated on two recorded runs and failing on the mistaken code; the request asked with the run to set the change against and that rule; both in the task for an assistant; the plan shown open in the panel, changed and saved there by pressing its buttons; the run after the change typed into a terminal of VS Code with `--like`; the rule run there and holding; the plan settled and the request still open) and the whole loop on one step: asked, changed in the source, the changed step marked on the graph, observed in a recorded run, accepted as a check, the check run again and passing, the mistake put back and the check failing; and two requests made between the same two runs, told apart, with a branch no run took said not to have been seen. The recorder and the check are typed into a terminal of VS Code (PowerShell here) and the canvas shows the result without being asked. On 2026-12-11 one early check, confirming the baseline, failed once and not again; see HANDOFF |
| The quick check of a change, of what was said about it and of what was asked for | `tests/python/test_changecheck.py` (63), `test_asked.py` (27: the hook and the message it keeps), `test_reportcheck.py` (26), `test_review11.py` (50), `test_taskcheck.py` (21), `test_review12.py` (29) and `test_chinese.py` (7); `tests/js/check_page.test.js` (16), `review11.test.js` (9) and `review12.test.js` (3) (the page on a stand-in for the browser, the host with the real command on a real repository, the copied hook typed into cmd, PowerShell and Git Bash); a check in real VS Code with the page itself; `tools/check.html?data=demo` | a change that must fail, one that is only worth a look and one that leaves the program the same are told apart; nothing is written into the project. Tried on 190 commits of 20 private repositories: 4 called "does not hold", all true. Faults planted one at a time in this project's code: see HANDOFF, "How good it is, as measured" |
| After every change: the flow, the parameters, what it really gave | `tests/python/test_dataflow.py` (48) and `test_review14.py` (20: among them 138 small functions that are executed, with every tick and finding held against what they did; what a password looks like on the page; two runs only side by side when called alike); `tests/js/checkflow.test.js` (13), `watch.test.js` (7, real Git on a stand-in of the editor) and `review14.test.js` (15: changes during a check or a run, a yes that was taken back, a run or an interpreter that is another one); the scenario in real VS Code (a file changed from outside, the page opens beside and does not take the keyboard, the call the person chose runs again) | a change made by something other than the person is checked and shown by itself; nothing runs that was not agreed to. In VS Code the yes itself is set by the test, because a dialog there is for a person |
| One call on both versions, so that the first change has results | `tests/python/test_beside.py` (27: a call, a kept run, a test; the test the change broke before one that passes; packages in `src` that nobody installed; a result with named parts; what differs each time, names of temporary files among it; tests that came with the change); the button and its question in `check_page.test.js`; the run in a terminal of real VS Code, on a project outside the window | the page has before and now after one question; nothing but the store is written into the project. Tried in clones on commits and planted faults of two real libraries: a factor removed (mean 752.6 → 683.9), a rule for equal scores removed (0 → 0.167, a test that passed before fails) |
| A real assistant changing the code while the extension looks on | `python tools/run_integration.py --live <codex> --keep out.json` (`tests/integration/live.js`: a copy of the demo in a VS Code of its own); `tests/python/test_live.py` (12) holds what it showed; the picture is `tools/check.html?data=live` | On 2026-12-30 Codex changed two files on a task given in words. The page opened by itself about 4 seconds after its first write, the call had run on the new code about 5 seconds later, and the check told that `effect` was 4.375 and is None. Two runs before that one failed, each for a fault of the extension that was then repaired. A fourth run, on the code as it is now, passed too, with the lost value as the first sentence of the page. The yes to repeating the call is set by the test. With `--first refactor` and `--first feature` the project has no kept run and one ordinary test, and "Run it before and after…" is pressed when Codex is done: after the refactoring the page says that the same call gives the same as before; after the feature its first sentence is that `effect` went from 4.375 to None, by the test that was there before |
| The project's tests as evidence for a change, when a person asks | `tests/python/test_tested.py` (28: unittest and pytest, failing now and before, an old result, what kept tests from running, files that are gone); the button and the terminal in `check_page.test.js` and in real VS Code | the changed step no test executed is named with its line; a failure that was there before is told apart; "tests pass" in a report is held against the run; nothing but the store is written |
| The same inputs, before and now | `tests/python/test_answers.py` (41: what is paired, what counts as another answer, the page's sentences, a report held against it), `test_review15.py` (8) and `test_review16.py` (15): 126 small projects in the last two, each run on both versions, most of them found by a second model; the list on the page in `check_page.test.js` and in real VS Code; real commits and planted faults by hand (`docs/HANDOFF.md`, "How good it is") | a changed default, a changed module value and a changed argument are told; a clock, an id and a temporary path are not; what was not seen is never "the same"; only a difference seen plainly speaks against a report |
| What a change did to the values | `tests/python/test_effect.py` (9 tests: a change whose effect goes through a call, a module-level dict, a branch that ends the function early; runs started differently; no run from before; a change that does not show; two requests carried out between the same two runs; a request closed before this one was asked; a changed step no run reached), the demo data in `tests/js/behavior.test.js`, and the loop in real VS Code | the step asked about and what follows from it are told apart from a value the graph does not lead to; in VS Code the request lists the 20 steps of the demo that moved, none unexplained; with a second request made between the same two runs, 10 of the 20 are said to be the other request's (17 and 9 before 2026-12-12, when only a step's first execution was compared) |
| Evidence over every execution of a step | `tests/python/test_runs_repeated.py` (11 tests), built by a second model (GPT-6.3 Astra) on a copy and taken over as a patch | a step in a loop is compared over all its executions; where the record does not say, the answer is *not comparable*, and a check does not pass on it |
| Rules: what must hold between two calls | `tests/python/test_rules.py` (7 tests), the demo's rule in `tests/js/behavior.test.js` (`tools/preview-data/demo-rule.json`), and the rule in real VS Code | a rule stated on two recorded runs fails on the code that fits on all rows and holds on the code that fits on the training rows; a result is stale once a file of the flow reads differently |
| Scenarios: a run kept to be made again | `tests/python/test_scenarios.py` (24, written by GPT-6.3 Astra with its half: the model, the recorder, the command line), `tests/python/test_scenarios_fixes.py` (5, on what reading that half found and on the calls as the host makes them), `tests/js/scenario.test.js` (11: the canvas and the host, built at the same time against the same written contract), the scenario in real VS Code | a person keeps a run with its call, folder, input files, the files it read and the steps it must reach; `--scenario` makes it again and says for each step whether it was reached; a missing file refuses, a changed one refuses unless said; whether it can be run as it was is read off the disk without running anything; what its last run reached counts only while that run is of the program as it is. HANDOFF, "Scenarios: a run kept to be made again" |
| A scenario says only what its record shows | `tests/python/test_run_files.py` (51: what a run record says of files, folders and code), `test_scenarios_review.py` (40: the findings of the review by nine agents, in the model), `test_review6.py` (26, added by GPT-6.3 Astra when it verified those fixes), `test_scenario_steps.py` (19: what a person says a kept step is; arms whose entry cannot be told; an entry the store does not know); `tests/js/scenario_page.test.js` (the real page's buttons on a stand-in for the browser), `review6.test.js` (21, Astra's), `scenario_steps.test.js` (12); the scenario in real VS Code | a kept step is a statement: after an edit of it a run answers NOT KNOWN (exit 5) and says what it reached there; only a person says "it is this step" or "forget this step", and the last run is then read again with nothing run; an arm of which tracing cannot tell entry from test is not known; a file that appeared, a folder whose names changed and code outside the graph that changed are seen; what could not be watched is counted and said; a damaged record is reported and the others work; a run handed in from a file starts as not run; a run whose source moved is stale at once. HANDOFF, "Scenarios reviewed: a scenario says only what its record shows" |
| A plan that names a scenario, and the review of the whole afternoon | `tests/python/test_plan_scenario.py` (11) and `tests/js/plan_scenario.test.js` (4): the plan item, the run from before taken from the scenario, the run after the change made with `--scenario`, the canvas; `test_review8.py` (6) and `review8.test.js` (3): the five decisions the review left; `test_review7.py` (34) and `review7.test.js` (7): what the second model's review of the whole afternoon found, each test failing first; the scenario check in real VS Code; `tools/preview.html?data=demo-plan-scenario-question` and `-settled` | pass (2026-12-12, 19:48; real VS Code 19:42) |
| Read by a session that had not written it; several scenarios in one plan | `tests/python/test_review9.py` (33) and `tests/js/review9.test.js` (4): the 28 defects an independent session of the second model found in the evening's work; `test_build6.py` (10) and `build6.test.js` (5): the five decisions that review left, and a plan that names several scenarios; `test_second_model.py` (11): the tool that makes the copy a second model works in and brings its work back; the scenario check in real VS Code, with two scenarios and the real controls pressed; `tools/preview.html?data=demo-plan-scenarios` | pass (2026-12-12, 19:48; real VS Code 19:42) |
| What will settle a request | `tests/python/test_plan.py` (8), `tests/js/plan.test.js` (11), the plan in real VS Code; then reviewed by GPT-6.3 Astra: `tests/python/test_review5_plan.py` (36) and `tests/js/review5.test.js` (7), written by it as failing tests, and `tests/python/test_review5_fixes.py` (14) on what the fixes added | a person names the run a change is set against, the rules that must hold and the checks that must still pass; where that stands is computed; nothing but a person accepts. Of the 43 tests of the review, 41 pass as written after the fixes and 2 were changed, each saying why in its place (one fixture settled the plan it meant to leave open; one asked for a refusal that was not taken). What it found and what each led to: HANDOFF, "The plan of a request, and its review" |
| What a second model's review found | `tests/python/test_review4_evidence.py` (18) and `tests/js/review4.test.js` (7), written by GPT-6.3 Astra as failing tests, one or more for each of its 25 findings; `tests/python/test_review4_fixes.py` (14) and `tests/js/review4_fixes.test.js` (3) on the fixes | all 25 findings reproduced; all 42 tests pass after the fixes (2026-12-12). What it found and what each led to: HANDOFF, "Working with a second model" |
| The dialogs and the terminal | the host scenario against the VS Code stub, with a person's answers scripted | a dismissed confirmation starts nothing; a yes types the command into a terminal and the handoff is noted; arguments that are not JSON are refused |
| What is typed into a terminal | `tests/js/shell_command.test.js`: the lines the extension builds, given to every shell found (here Windows PowerShell 5.1, cmd and Git Bash) on its standard input, for a project whose paths need no quotes and one whose paths have spaces, brackets and `&` | 32 awkward words reach a program unchanged in each shell; 24 lines (a function recorded, a script recorded with words that shells read in their own way, a check run again, a run made again like an earlier one) all do what they say |
| An assistant started from VS Code | `python tools/run_integration.py --assistant codex`: the scenario's change request handed to Codex in a terminal of VS Code, typed as the extension types it; what the terminal shows is kept | Codex starts and asks the person for "Folder access"; nobody answers it there, so the scenario makes the change itself and says so. Before the command was corrected, the same run showed Codex stopping with "this CLI has no complete local package" |
| The loop on real code | a scratch copy of a private project (17 files, 1,607 steps), Codex | one token changed; the request read "changed nearby" and listed the one step that differed; 160 captions written for the same project into its review store, the project untouched |
| A change request carried out by a real assistant | `examples/imputation-demo/change-loop/`: the task as it was given to Codex, and what happened | one line changed, nothing else; the request read `changed` and stayed open |
| Three requests carried out at once by a real assistant | `examples/imputation-demo/change-loop/THREE.md` (Codex, twice), re-enacted without an assistant as `tools/preview-data/demo-three.json` and asserted in `tests/js/behavior.test.js` | one pass and the same source both times; each request says which changed steps and moved values are its own; the first try left a folder of four files behind, which the tool now lists; in the second, told to, the assistant removed what it had made |
| What else changed on disk | `tests/python/test_requests.py` (the on-disk test), `tests/python/test_recorder_acceptance.py` (a run says which files it read and wrote), and the loop in real VS Code with a file left behind | files added, changed and removed since the handoff are listed beside the source the graph reads; what a recorded run wrote is set apart; a file rewritten with the same content is not listed |
| Captions written by a real assistant | `examples/imputation-demo/change-loop/CAPTIONS.md` | 20 captions by Codex on a copy of the demo, the project untouched |
| Six private projects (2 to 119 files) | read-only scan and whole-project graph, stores in a scratch folder | none failed; the largest (1,318 functions) gave 8,333 nodes in 14 s |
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

Working on behaviour (2026-12-11), on the demo after a change request went
round. The request on the step, handed to an assistant, changed in the source
and seen in a run; the same flow read as behaviour, with an assistant's
captions; and the project page with what is being changed:

![A change request that came back changed and observed](screenshots/preview-change-loop.png)

![Three requests carried out at once: what one of them changed, what else differs on disk, and what it did to the values](screenshots/preview-change-three.png)

![Read as behaviour: what a step does first, its code under it](screenshots/preview-read-behavior.png)

![The project page lists what is being changed](screenshots/preview-overview-work.png)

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
a throwaway profile) starts since 2026-12-30, and `--live` uses it. The scenario above
has been run with `--attach`: while VS Code has an update staged it refuses a second
process, and the runner falls back to that.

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

- The quick check's hook inside a running Claude Code or Codex. What it prints
  follows what both document; that they show it was not seen here.
- A hand on a mouse. Pointer and key handlers are driven with synthetic events
  in the real webview; trackpad pinch and scroll inertia are untested.
- The native file dialogs (import a run, export JSON) and the context menus.
- The questions asked before something is run (record, a check, a rule, a
  scenario): answered by a script against the stub, never in the real window.
- Themes other than the default dark one in VS Code itself.
- Projects much larger than PLUMB (71 functions, about 1,600 steps).
