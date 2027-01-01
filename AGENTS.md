# Algorithm Flow Review — agent onboarding

You are continuing work on a VS Code extension that hedges generated code and
generated reports with analysis by rules: a quick check of what a change did
and of what was said about it, and under it an interactive, reviewable flow
graph of the Python source, shared by humans (canvas) and AI (query CLI +
JSON). Read this file, then `docs/HANDOFF.md` (live state:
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
| `docs/VISION.md` | What this is meant to become (an IDE for behaviour, for work with AI agents), how far it has got, what is missing. |
| `python/flowreview/` | All model logic: analyzer, project scan, project graph, store, stages, captions, diff, runs, reviews, change requests and what settles each, what a change did to the values, what else changed on disk, the quick check of a change and of a report, checks, rules, scenarios, query, AI context, recorder. Only the standard library is required. The recorder can use pandas for tables. |
| `src/`, `media/`, `package.json` | The extension host code and the webview canvas. Plain JS, no build. |
| `examples/imputation-demo/` | The spec's demo: two source versions, fixed input, real run records, walk-through. `change-loop/` holds a change request carried out by a real assistant, and three carried out at once (`THREE.md`). `project/data/measurements_heldout.csv` is the second call of the demo's rule. |
| `examples/dynamic-calls/` | Unknown-call sample and proof that analysis never executes code. |
| `examples/image-demo/` | A toy image pipeline (NumPy) with two recorded runs whose values are pictures. |
| `examples/plumb/` | Store and review notes from analyzing PLUMB_fork, with the stages an assistant proposed for its entry function. Not in Git. |
| `tools/` | Test runner, acceptance walk, VSIX builder, preview, picture taker, history exporter, and the clean copy a second model works in (`second_model.py`). |
| `docs/local/` | Notes that name private projects on this machine (which were tried, what they showed). Not in Git. |

## Hard rules

1. **The analyzed project is read-only.** Never import or execute target code
   during analysis, and never write outside the store directory
   (`<project>/.flowreview/` or `--store`). This is the product's central promise;
   `tools/acceptance.py` section 6 checks it. Outside analysis, an explicit
   export and the recorder's `--out` write to their chosen destinations,
   and recording executes the project, which can do its own writes.
2. **PLUMB_fork is a read-only test target**
   (`../larvae/jello_restore/PLUMB_fork`, beside this folder on the owner's
   machine; a private repository).
   The user finds it hard to understand and wants to review its behavior and
   algorithm with this tool, then improve it. Never write into it; analyze it
   with `--store examples/plumb/store`. Background: `examples/plumb/PLUMB_NOTES.md`.
3. **No Node/npm on this machine.** Do not add a build step, TypeScript or npm
   dependencies. JS runs as written; JS tests run on VS Code's bundled runtime.
4. **The Python package requires only the standard library** and must work under `python -I`. The recorder can use pandas when available.
5. **Human-confirmed state is set only by the user** in the UI. Agents never
   pass `--human`.
6. Commit and push only when the user asks. The folder is a Git repository
   since 2026-12-03, public at https://github.com/gladcolor/FlowReview.
7. **Nothing taken from PLUMB goes into Git**, and of the conversation history
   only the session logs do. PLUMB is a private repository; the owner decided
   this when the repository was made public. `.gitignore` holds the list:
   `examples/plumb/`, `tools/preview-data/plumb*.json` and
   `overview-plumb.json`, `docs/screenshots/plumb/`, everything in
   `docs/history/` but `*-log.md`. The same holds for every other project
   under the owner's research folder: they may be analysed (read-only, with
   the store in a scratch folder), and their names, code and pictures stay
   out of tracked files (`docs/local/`, `tools/preview-data/local-*.json`). Do not force-add any of it, do not paste
   PLUMB code or local paths into a tracked file, and before a push check
   `git ls-files | grep -i plumb` (it should list nothing).

## Everyday commands (run from the repo root)

```bash
python tools/run_tests.py            # all Python + JS tests (1094 + 275; about 25 minutes, the JS ones two of them: they type commands into every shell found)
python tools/run_tests.py python     # Python only; add a pattern: python "test_runs*.py"
python tools/run_tests.py js         # JS only (uses VS Code's bundled Node)
python tools/acceptance.py           # spec §8 end to end at the model level (38 checks)
python tools/run_integration.py      # the extension in real VS Code (48 checks, takes pictures); --attach uses the running one;
                                     # --assistant codex also hands the scenario's change request to Codex in a terminal there
python tools/run_integration.py --live <codex.exe> --keep out.json   # Codex really changes the demo while the extension watches, in a
                                     # VS Code of its own; prints what happened. Set TMP to a neutral folder first: the path is sent
                                     # --first refactor|feature: the first use, without a kept run; the page then makes one call on both versions
python tools/build_vsix.py --check   # -> dist/flow-review-<version>.vsix
python tools/make_preview_data.py    # refresh tools/preview-data/ (canvas preview + JS test fixtures)
python tools/preview_shot.py         # pictures of the preview with a headless Chrome -> docs/screenshots/ (those of PLUMB into plumb/)
python tools/export_history.py       # refresh docs/history/ from the Claude Code transcript; --verify proves it complete
python tools/second_model.py make <folder>   # a clean, checked copy for a second model (Codex) to work in; `take <folder> <prefix>…` brings its changes back

# the quick check of what is not committed yet here (or --since REF); the page of it: tools/check.html?data=demo
python python/flowreview_cli.py check-change --text
# the same after running the project's tests that reach the change, on both versions (EXECUTES the project, up to four times; --tests all|none)
python python/flowreview_record.py --root . --changed

# one call on the code as it is and on the version before the change (EXECUTES the project; --test, --entry or --like name the call)
python python/flowreview_record.py --root . --beside

# analyze PLUMB_fork without touching it
python python/flowreview_cli.py --root "../larvae/jello_restore/PLUMB_fork" \
  --store examples/plumb/store analyze --entry "plumb/pipeline.py::restore_capture"
```

To look at the canvas without VS Code: `python -m http.server 8765`, then
`http://localhost:8765/tools/preview.html?data=demo` (or `data=plumb`,
`&theme=light`, `&lang=zh`; and `&flow=all`, `&level=2`, `&view=rows`,
`&select=<step label>` to ask for a picture by its address). The project overview page is
`tools/overview.html?data=plumb` (or `data=demo`); the whole project as one
graph is `tools/preview.html?data=plumb-project`. `data=demo-loop` is the demo
after a change request went round (asked, handed to an assistant, changed,
observed), with an assistant's captions, and with what the person said would
settle the request all there (`data=demo-plan` is the moment before: the
change made, the run that was asked for not yet; `data=demo-scenario&tab=runs`
is the moment after, with two ways to run the flow kept as scenarios:
`&run=<run id>` puts a run on the graph, `&keep=<run id>` opens the form
that keeps it; `data=demo-step&tab=runs` is a scenario whose kept step
was edited, with the question that puts to the person;
`data=demo-plan-scenario-question` is a request whose plan names a
scenario, at that question, and `data=demo-plan-scenario-settled` after
the answer; `data=demo-plan-scenarios` is a plan that names two); `data=demo-three` is the demo after
one assistant carried out three requests at once (`&select=<step label>&effect=1`
opens the request on that step with what it did to the values); `data=demo-rule`
is the demo with a rule that does not hold (`&compare=1` sets its two runs
side by side, `&tab=step` turns the side panel to the step); `&read=code`
shows code first.

## How the pieces fit

The quick check starts from a change in Git, not from a graph:
`python/flowreview/changecheck.py` on top of `versions.py` (two versions of a
project, one held in memory), `steps.py` (a function as steps, two of them side
by side), `problems.py` (what must fail, told from text), `reportcheck.py`
(what a report says, and its numbers), `notebooks.py` (notebooks are no files of the
project, but what a change breaks in them is told) and `taskcheck.py` (what the task says of
names and values). `asked.py` keeps the message a person sent their assistant and how
the folder stood then, for the hook. `chinese.py` has every sentence of these in Chinese: a new
one goes in there too, and a test fails when it does not. `tested.py` and `testrun.py` run the
project's tests when a person asks and note which changed steps they executed;
the check reads that result as long as the code is the same. `answers.py` then gives the changed functions the inputs of
those tests on both versions and tells which answer otherwise (`given.py` notes the calls in the process of the tests;
`tools/check.html?data=answers`): a "different" that is not one costs more than a miss. `beside.py` makes one call on the code as it
is and on the version before the change, laid out in the temporary folder, so that the page has two sides from the first change on. The page is
`src/check.js` and `media/check.js`. `src/watch.js` makes the check by itself after a change that
was not saved by the person in the editor, says the verdict in the status bar and opens the page beside; it
runs code only after the person turned that on. `src/sweep.js` finds the changes the editor's file watcher did not tell of. The flow of a changed function is
`python/flowreview/dataflow.py` (values followed in both versions, and what does not hold of them),
its parameters and the sentences for its steps `account.py`, what kept runs show of both sides
`outcome.py`; `media/checkflow.js` draws them (`tools/check.html?data=flow`, `&pick=impute_missing:3`).
A tick there is a claim: `tests/python/test_review14.py` executes 138 small functions and holds every tick and finding
against what they did. `veil.py` takes the values of passwords and keys out of what is shown.
A changed file that is not Python is not read, but what has its name in a string counts as touched (`changecheck._named_files`).
What the folder is compared with can be a moment (`asked.py`: seen, start, the last message). Only a person says
`--mark seen`. A rule that says "wrong" where it cannot be sure does more
harm than one that is missing: try a new one on real history before it stays.

`src/extension.js` registers commands and link providers and owns nothing else.
`src/overview.js` is the project overview page (`media/overview.js` draws it
from the `overview` command, a read-only scan in `python/flowreview/scan.py`);
`src/assistant.js` writes a task for a command-line assistant and starts it in
a terminal, after asking.
`src/panel.js` asks the CLI for a `bundle` and posts it to the webview.
A webview action can require several CLI calls.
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
`media/details.js` is the side panel, `media/main.js` holds state.

Working on behaviour instead of code (see `docs/VISION.md`): a change is
asked for on a step as a review record of kind `request`
(`python/flowreview/changereq.py`: where it stands is computed from the graph
and the runs, never stored); `src/assistant.js` hands it to an assistant with
a task built by `request show`, the one task in which the source is edited;
`src/record.js` runs the entry under the recorder in a terminal (what is
typed there is written for the shell that terminal runs: `src/shell.js`); what
the change did to the values is read off a run from before it and one from
after (`python/flowreview/effect.py`: the steps that recorded something else,
each related to the change by the graph, and told apart from what another
request's change moved when several were carried out between the same two
runs: `changereq.shares`); what else differs on disk since the request was
handed on is listed with it (`python/flowreview/files.py`: a note of the
project's files taken at the handoff, with what recorded runs wrote set
apart, which is known because the recorder notes the files a run opens); an accepted
behaviour is kept as a check (`python/flowreview/checks.py`) that the recorder
runs again (`--check`); what a person says must hold between two calls is a
rule (`python/flowreview/rules.py`: stated under a comparison of two runs,
run again with `--rule`, listed in the task an assistant is given); what a
person will look at to decide that a request is done is its plan
(`python/flowreview/plan.py`). It can name a run from before, scenarios,
rules and checks. A named run can have a different call or folder.
If no run is named, the first scenario whose last run fits at save time
supplies the run from before. Without one there is no pair. Each scenario uses
`--scenario`. A matching call and folder can also supply the pair.
The task and canvas use `--like` for a separate comparison.
A scenario (`python/flowreview/scenarios.py`) keeps the call, folder, input evidence and steps to reach. Readiness for another
run and the last result are separate. The plan reads that result from
the listing. A run handed in from a file, made with an input waiver or
during which source moved cannot settle the scenario item. A kept
statement that changed needs the person's judgement (`scenario step`).
Where its record does not show a thing, a scenario says "not known".
`--human` is the caller's assertion. Agents never pass it. One action on
the canvas can take several calls, including a preflight and a new bundle.
Checks, rules and scenarios replay in their saved folders. A change of
source during replay leaves the comparison as history and turns exit 0
into 5. `runs` distinguishes a demonstrated miss from `unproven`. Whether
two observations of a step agree is decided in one place
(`runs.compare_observations`: over every execution, and "not comparable"
where the record does not say). What a step
does, where the source is silent, is a caption
(`python/flowreview/captions.py`, an overlay like stages), and the canvas
shows it before the code unless "Read: code" is chosen. Change model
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
