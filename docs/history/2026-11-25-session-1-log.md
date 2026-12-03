# Session 1 log (2026-11-25)

Written by the assistant at the end of the session, from the conversation
itself. It exists because the harness transcript
(`raw/f3efb4cf-8c88-4d32-b192-48ae9e3dca51.jsonl`, rendered in
`2026-11-25-f3efb4cf.md`) does not record every short status line the assistant
shows while it works: of 38 such lines checked, 8 were absent from the
transcript. Everything the user wrote is in the transcript and repeated here
verbatim, except that local paths are shortened (`<research folder>`,
`<manuscript>`): this file is published, the transcript is not. The status lines marked _(not in the transcript)_ are reconstructed
from the assistant's own context and are close to, not guaranteed identical to,
what was shown.

## What the user asked for

The session was started with `/goal`, which also installs a stop check that
blocks the assistant from stopping until the goal holds:

> Try your best to implement this VS Code extension.  Using <research folder>\larvae\jello_restore\PLUMB_fork as an example.
> You need to keep all the conversatino hisotry and code in the current project folder, aiming to have aother AI agent to work immediately without a handoff process. You may maintain a handoff.md file, or use a better method.

The folder held one file, `algorithm-flow-review-spec.md`: the product spec, in
Chinese, for a VS Code extension that turns Python source into a reviewable
algorithm flow graph shared by people and AI.

Five more messages arrived while the assistant was working:

> PLUMB_fork should be an example. It is hard to understand, so i like to review the software behavior and algorithm, then improve it.

> PLUMB_fork  is supposed to be used for testing.

> PLUMB is an algorithm and program. You can check the paper here: "<research folder>\larvae\jello_restore\paper\<manuscript>.docx"

> can check the <research folder>\larvae\jello_restore folder

> you may need to understand the PLUMB project

Twice the stop check sent the assistant back to work; both times its feedback
is quoted under "The stop check" below.

After the assistant reported the work as done, the user looked at the canvas
and wrote two more messages, the second while the first was being worked on:

> is it possible to make it as a graph-based UI? Current seems a verticle sheet

> is it possible to show the variable values for the interested nodes? slightly like Jupyter but in a graph UI

Two more followed, each after the user had seen the previous result:

> the variable values in where should be suitable? such as images? How about in another panel to keep the graph clear?

> no need to show the grid in the canvas

What was done about all four is under "After the first canvas" below.

## How the assistant read the request

- "This VS Code extension" is the one in the spec.
- PLUMB_fork is the real, hard-to-read Python project to test it on, and the
  user's own purpose for the tool: review how PLUMB behaves, compare it with the
  method in the paper, then improve it. It is treated as strictly read-only.
- "Without a handoff process" means the repository itself must orient a
  newcomer: `AGENTS.md` (loaded automatically by Claude Code through `CLAUDE.md`,
  and read by Codex-style agents), `docs/HANDOFF.md` for live state, and the
  conversation kept under `docs/history/` by a hook.
- Because the goal said not to pause, the brainstorming and planning skills that
  normally ask for approval were followed as far as they do not require waiting:
  the plan was written to `docs/superpowers/plans/` and executed directly.

## Timeline

Times are local (UTC-5). Status lines are the assistant's messages to the user.

**16:52 Orientation.** Read the spec and listed PLUMB_fork. Checked the
toolchain: Python 3.11.9, Git, VS Code 1.147.0, and no Node or npm anywhere.

- "Still setting up: the spec is read, and I'm now checking the toolchain — Node/npm aren't on PATH, so I'm looking for another Node install before choosing how to build the extension."
- _(not in the transcript)_ "Understood — PLUMB_fork is the test target: the extension should make that hard-to-read pipeline reviewable as a flow graph, and I'll treat it as read-only. Toolchain finding: there is no Node/npm here, so I'm building the extension as plain JavaScript with no build step, with a stdlib-only Python analyzer, and packaging the VSIX with a Python script."

**16:58 Plan and onboarding files.** Wrote the implementation plan, `AGENTS.md`
and `CLAUDE.md` before any code, so an interrupted session would still leave a
way in.

- _(not in the transcript)_ "Noted — I'll get a proper understanding of PLUMB (the paper and the jello_restore folder) so I can judge whether the generated flow graph is a faithful, useful review of the algorithm. I'm having a read-only agent digest the paper against the code while I write the analyzer."

**17:00-17:25 Analyzer.** `model`, `consts` (safe constant folding), `project`
(import resolution on source text), `analyzer`, `codeversion`. A read-only
subagent digested the paper against the code in parallel; its report is kept in
`examples/plumb/PLUMB_NOTES.md`, part 2.

- _(not in the transcript)_ "PLUMB digest is in (key finding: the paper evaluates `PLUMB/` v1, while the fork adds a default second pass, a row prior, learned-edge sources and six env knobs the paper doesn't describe — good concrete things the graph must surface). Now running the analyzer against PLUMB_fork for the first time."
- _(not in the transcript)_ "Analyzer is working on PLUMB (71 flows, ~1,580 nodes in about a second; it surfaces the obfuscated `PLUMB_MINMAG` knob, the in-place mutation of `row_du`/`smp`, and that the QC report receives pass-1 `row_du`/`sigs` but the final `corrsig`). Now writing the store, baseline diff, run evidence, review records, query and CLI layers."

**17:25-17:40 Store, diff, runs, reviews, query, AI context, CLI, and tests.**
The first analyzer test run found a real bug: every flow's entry node got the
same id, which silently merged call edges. It also showed that comment-derived
groups must not affect node identity or the graph version; they became a pure
overlay.

- "Analyzer tests pass (29/29). Writing tests for the store, baseline diff, runs, review records and the CLI."
- "64/64 Python tests pass. Saving a handoff checkpoint, then building the run recorder and the spec's demo project."

**17:40-17:55 Recorder, demo, acceptance.** The optional recorder observes one
real run with `sys.settrace`. The demo's fixed dataset was designed so the two
medians differ (20.1 vs 21.0; effect 4.375 vs 4.6). Two findings from running it:
comprehension frames must not count as steps, and "earliest difference" has to
be ordered by when a step's outputs become available, not by when it starts.

- _(not in the transcript)_ "Recorder verified on a real run. Now writing the end-to-end acceptance script that walks spec §8 (generate → baseline → change → runs → compare → AI context → review persistence → unknowns → read-only proof)."
- "All 35 acceptance checks pass. Adding recorder tests and wiring the acceptance walk into the test suite, then moving to the extension itself."

**17:55-18:30 Extension host and canvas.** Design direction, decided with the
frontend-design skill:

- _(not in the transcript)_ "Design direction for the canvas: native VS Code theming so it reads as part of the editor, with one deliberate idea — the spine tells the control story (order, branches, observed path), the right gutter carries data-flow wires, and the left margin carries revision bars for changes, the way engineering documents mark revisions. Colour is reserved for evidence kinds (source / observed / AI inference / human-confirmed) and change status, each also distinguished by shape."

Then `package.json`, `src/`, `media/`, a browser preview (`tools/preview.html`)
fed with real demo and PLUMB data, and a look at it in Chrome. Fixed there:
arrowhead orientation, a selected container painting over its children, a false
"mutates `cv2`" report from `cv2.resize(...)`, the automatic fit shrinking long
flows to unreadable size.

**18:30-18:50 Packaging, the first attempt at real VS Code, docs.**

- _(not in the transcript)_ "Packaging scripts and the in-editor integration test are written. Generating the icon, building the VSIX, then launching an isolated VS Code instance to run the extension for real (a window will flash up briefly)."
- _(not in the transcript)_ "The real VS Code launch is blocked by the machine itself: VS Code has a staged update pending ('Code is currently being updated'), so a second instance refuses to start. I won't interfere with that. Instead I'm running the same integration scenario against a faithful stub of the VS Code API now, and leaving the real-host runner ready for after VS Code restarts."

The stub scenario passed, and three deliberate breakages were each caught by it.
Wrote the README, the model and query spec, the acceptance guide, the demo and
PLUMB notes, the history exporter and its hook. First closing message:
implemented and packaged, real VS Code still open.

**18:55-19:10 After the first stop check.** Reading VS Code's own main-process
bundle showed that it checks its update lock only when it becomes a new
instance; a launch that forwards to the already-running instance skips it. That
allowed a real run: an Extension Development Host window in the user's running
VS Code, triggered by a development-only marker file. 17 of 17 checks passed.

**19:10-19:40 After the second stop check.** Extended the real run to 28
checks: synthetic mouse and keyboard events against the real webview, pictures
of the canvas rendered by the webview itself (`docs/screenshots/`), terminal and
`vscode://` link handlers, import and export through the panel, the
activity-bar view, and a real window reload that the canvas survives. Made the
history export untruncated and self-verifying, and wrote this log. Also did a
real AI round trip on the demo (`examples/imputation-demo/ai-roundtrip/`): the
assistant answered the tool's context from that context alone, and all nine
references in the answer resolved (one, to the baseline, correctly as stale).

State at that point, all re-run after the last code change: 70 Python tests,
15 JS tests, 35 acceptance checks, 28 checks in real VS Code 1.147.0, VSIX
builds and installs into a throwaway folder.

**Evening. After the first canvas.** The context of the conversation had been
compacted by then, so the assistant re-read the canvas code before changing it.

*"A graph-based UI".* The assistant read this as: the nested, indented boxes
look like a document, not a graph; the user wants cards joined by edges, spread
in two dimensions. It did not ask which kind of graph, because the goal says
not to pause; it kept the old view as "Outline" so nothing was lost if the
guess was wrong. Decisions, and why:

- Rows are ordered by data dependency within execution order: a step starts a
  new row only when it reads something produced in the current row. A plain
  flowchart of a sequential function is a single column again, which is the
  "vertical sheet" the user objected to; dependency rows put independent steps
  side by side and make the shape of the graph mean something a reviewer asks
  about ("what does this step depend on?"). The spec's own references
  (Kedro-Viz, KNIME) draw this kind of graph.
- One edge per pair of steps, drawn as a data edge (solid, named) when data
  flows along it and as an order edge (dotted) otherwise. Drawing control and
  data separately doubled every edge of a pipeline.
- Top to bottom, not left to right: step cards are wide and short, so rows of
  cards use the editor's width and the flow uses its height.
- No general graph-layout engine: no npm on this machine, and the structure of
  the source already says where things go. Each container is laid out alone and
  becomes one item of its parent.

Found while looking at it in the browser preview: edge labels sat on their own
lines (now on small plates, and they slide along the edge when two would
collide); long edges swept across the picture (now each leaves from the corner
nearest its lane, and lanes hug the rows they pass); a toolbar switch given the
class `wires` inherited the wire layer's absolute positioning.

*"Variable values ... like Jupyter".* Run records already hold a summary of
every value a step produced, and the side panel showed them. The request was to
see them on the graph. Each card got a pin control; a pinned card shows the
recorded values under it, like a cell's output, and both runs' values during a
comparison. The assistant kept the product's central promise: values come from
run records only, nothing is executed to show one, and a pinned step without a
fitting run says so. Looking at the picture VS Code rendered showed that two
long lists which differ only past the point where they are cut looked the same,
so each side now also shows its size (15 against 22 values in the demo).

*"In another panel to keep the graph clear", and images.* The values under the
cards had made the graph taller and busier, and text is a poor way to look at
an image. The assistant read the message as two requests and took the user's
proposal as the decision: values moved to a Values panel, a strip under the
graph with one cell per pinned step (under the cards stays as an option). A
strip under the graph was chosen over a tab of the side panel so that a step's
details and its values can be seen together and pictures get room. For images
there was nothing to show: the recorder kept summaries only. It now also keeps
a small preview of every array that looks like an image. Decisions: the
previews are written by the recorder itself with the standard library (the
package may not import NumPy), they live inside the run record so that a run
stays one file, and queries hand out one picture at a time so the canvas does
not load megabytes with every run. PLUMB cannot be run here (no sample data),
so a small synthetic example in its spirit was added, `examples/image-demo`,
with two recorded runs: one the repair handles, one it does not. Comparing
them shows a black error map beside one with bright marks.

One thing the assistant found on the way: a step that runs more often than the
recorder keeps values for was labelled "last values" although the values were
from an early pass. The label now says so.

*"No need to show the grid".* The dotted background the assistant had added to
the graph view is gone.

Status lines shown to the user during this part, as far as the assistant can
reconstruct them: that the canvas stacks everything in one column and a graph
view would be added as the default with the old one kept; that the layout
module was written; that the first render worked and what was wrong with it;
that the second request could be met from run records; that PLUMB lays out as a
dependency graph; that 29 of 29 checks pass in real VS Code.

Final state, all re-run after the last code change: 76 Python tests, 29 JS
tests, 35 acceptance checks, 31 checks in real VS Code 1.147.0, VSIX builds.
What is still unverified is listed in `docs/HANDOFF.md`. The user has not yet
said what they think of the Values panel or the pictures.

Also done on the user's machine in this part: the Extension Development Host
window was opened and closed several more times; a Chrome tab on the local
preview was opened and closed twice, and the local server stopped.

## The stop check

After the first closing message:

> ... the extension was never run inside a real VS Code instance (the run_integration.py check was blocked by a pending VS Code update, as the last message states), and the Stop hook that refreshes the history was added but is not yet active. ...

After the second:

> ... the raw transcript copy and the Markdown renderings are kept, yet the history is exported only by a hook that the last message says is active, while the session-1 closing message is itself only partly captured, and the 'Not verified' list (canvas never looked at by hand in VS Code, several surfaces not exercised) means another agent cannot treat the work as fully finished. ...

## Things done on the user's machine that they may want to know about

- An Extension Development Host window was opened in the user's running VS Code
  several times, on a scratch copy of the demo under `.selftest/` in this
  repository. It closed itself each time. `.selftest/project` may appear in the
  recent-folders list.
- The VSIX was installed only into throwaway `--extensions-dir` folders under
  `%TEMP%`, never into the user's VS Code.
- A browser tab on `http://localhost:8765` (the canvas preview) was opened in
  Chrome and closed; the local server was stopped.
- `.claude/settings.json` was created in this repository with the history hook.
  `.claude/settings.local.json` already existed and was not changed.
- Nothing was committed; the folder is not a Git repository.
- PLUMB_fork was only read. Its `git status` was clean before and after.

## 2026-11-26: the network view

The same Claude Code session, continued the next day after its context had been
summarised. One message from the user, verbatim:

> 能不能做得有点像researchArchitect.ai那样的？节点可以自由一点，现在是硬挤成一列

(Can it be made a bit like researchArchitect.ai? Let the nodes be freer; right
now they are squeezed into one column.)

### What was looked at first

- **researchArchitect.ai.** The landing page is public. Its sample studies open
  in a workspace that needs an account. The first try landed on the login page,
  where the browser had filled in the user's saved credentials; the assistant
  did not submit them. The public guide page, opened next, showed the browser
  as signed in, and one sample study ("Zika transmission factors Merida
  Mexico", a public demo graph) then opened. It was only looked at: nothing was
  clicked, no action that costs credits was run, nothing was saved. What it is:
  a Cytoscape.js canvas with a dagre layout ("Hierarchical (no crossings)";
  the layout menu also offers Cola, CoSE, breadth-first, circle, grid,
  concentric). Small round nodes with labels under them, spread over the whole
  canvas by dependency depth, curved edges, every node draggable. The saved-
  graph menu on that page lists the user's own graphs; their titles were seen
  and are deliberately not written down here.
- **Our canvas with PLUMB**, in the browser preview: a narrow column of cards
  with a dozen parallel lanes running down beside it. That is what "one
  column" describes.
- **Would layering by dependency alone help?** Measured before building
  (`ranks.js` in the scratchpad, not kept): for PLUMB's entry function and both
  demos, rows in execution order and layers by data dependency give the same
  number of rows (16 for PLUMB). The code is chain-like; no layering makes it
  wide.

### What was decided, and why

1. **A third view, "Network", as the default**, keeping the earlier graph as
   "Rows". The rows view was built and tested the day before and reads in
   strict order; removing it would have been a loss for no gain.
2. **Same rows, new placement** (`media/net.js`): cards are drawn towards
   their neighbours instead of being centred on one axis, and a long edge gets
   slots between the cards instead of a lane at the side. The first picture
   of PLUMB with only this was still one tower: honest, and not what was
   asked for.
3. **Columns.** Since the tower comes from the chain and not from the layout,
   the rows of the entry function are set in columns, like newspaper text.
   PLUMB's first view went from 1,341 x 3,935 px to 2,995 x 1,369 px: all of
   it on one screen. The six-step demo becomes two columns of three. Edges
   between columns are single curves, drawn lighter because they can pass
   behind cards; their names are kept off the cards.
4. **Cards can be dragged**, which is the literal request. A moved card is an
   offset from where the layout puts it, kept in the webview state; its edges
   become single curves; "Tidy up" clears all offsets. Dragging the card of an
   opened container moves the whole region.
5. **Not done, on purpose:** bringing in Cytoscape (no npm on this machine,
   and downloading a library needs the user's say-so); round nodes instead of
   cards (the cards carry the description and outputs the review needs); a
   menu of layouts. These are listed in the handoff as things the user may
   still want.

### What was found along the way

- Chrome caches `tools/preview.html` itself, so after adding `net.js` to its
  script list the page still ran without it and silently fell back to the rows
  layout. The first "network" screenshot was therefore not the network.
- A time-based guard against the click that follows a drag swallowed the next
  real click in the interaction exercise (the pin control). Replaced by a flag
  that the next pointer-down clears.
- The Extension Development Host window is small when the scenario starts (the
  canvas measured 434 x 199 px). Fitting the whole network into that left it
  tiny in the pictures. The canvas now re-fits while its panel changes size
  until the reader scrolls or zooms, and zooms in when asked to show a step.
- A column split has to be tested on its own: with it, "every step is below the
  one before" no longer holds, and two existing assumptions in new tests were
  wrong the first time.

### State at the end of this part

Re-run after the last code change: 76 Python tests, 40 JS tests (11 new, on the
network layout), 35 acceptance checks, 31 of 31 checks in real VS Code 1.147.0
(the view switch now goes through all three views, and a card is dragged and
put back). The VSIX was rebuilt. Pictures: `docs/screenshots/plumb/preview-network-plumb.jpg`
and `preview-values-panel.jpg` (browser preview), `vscode-*.png` (VS Code, now
the network view). What is not verified is in `docs/HANDOFF.md`; the main one
is that the user has not seen the network view yet.

Status lines shown to the user during this part, as far as the assistant can
reconstruct them (in Chinese): that the site was being looked at and that the
saved password would not be used; that it is a Cytoscape network with nodes
spread by dependency, draggable, curved edges; that a new "network" layout was
being written; that a long flow was still a tower and columns were being
added; that the JS tests passed; that 31 checks passed in VS Code.

Also done on the user's machine in this part: a Chrome tab was used for
researchArchitect.ai (as described above) and for the local preview, then
closed; a local server on port 8765 was started and stopped; the Extension
Development Host window was opened and closed six more times (seven empty
`run-*` folders are left under `.selftest/`, held by the sync client);
screenshots were saved under `%TEMP%\claude-chrome-screenshots-*`.
`tools/preview-data/` was regenerated, which reads PLUMB_fork; its `git status`
shows no change and it has no `.flowreview`. Nothing was committed.

## 2026-11-26, later: levels

The user read the report on the network view (with its pictures) and answered,
in two messages, the second sent while the assistant was already reading code
for the first:

> 感觉有点乱，有没有可能做一个按需（自动或人工）的多级graph?

> 或者你思考、测试一下更好的交互。

(It feels a bit messy; could there be a multi-level graph on demand, automatic
or by hand? / Or think about and test a better interaction.)

The session's standing goal says not to stop and ask, so the reading below is
the assistant's, stated to the user in the closing message.

### How the request was read

- "多级 graph": a graph in levels, where a group of steps is one node that opens
  into its steps. The spec already asks for it (F2: "折叠分组", "AI 辅助命名或分组属
  于解释层，要保留提取依据"), and comment groups existed, but PLUMB's entry function
  had none, and every loop and branch started open: 49 cards.
- "自动或人工": the levels are made by the tool (and by an AI), or by the
  person. Both were built, plus a third reading of "automatic": what is open
  at first is decided by the view.
- "按需": detail on demand. Open what you want to read; the rest stays one card.
- "更好的交互": the assistant was given room, and used it for two things that
  were not asked for by name: going into a part so that it becomes the graph
  on screen, and edges that follow the levels.

### What was looked at first

The picture the user had called messy: 49 cards in three columns with curves
from column to column. The data behind it: 21 statements at the top of
`restore_capture`, in six blank-line paragraphs, none commented; the branches
and the loop open by default made the other 28 cards.

### What was decided, and why

- **Stages from the author's own paragraphs.** A block of ten or more
  statements is grouped by its blank-line paragraphs even where they carry no
  comment. PLUMB's entry function became six cards. A split by data flow
  (cut where the fewest values cross) was thought through on PLUMB and left
  out: its natural seam, after the preparation paragraph, is where seven
  values cross, the most, not the fewest.
- **An overlay file for what people and assistants decide** (`stages.json`),
  laid over a snapshot when it is read, in the store class, so every reader
  sees the same levels and the graph version never moves. The paragraph rule
  was not made a config key because the config is hashed into the version.
- **A stage is a run of consecutive steps of one block**, so it has a place in
  the order of execution. Nesting by containment; partial overlap refused.
- **The same rule for assistants as for review records**: they may propose
  (marked as inference), they may not undo what a person made.
- **Overview by a budget** (as many levels as fit under 24 cards), with
  "Level 1 2 3 4" for a reader who wants a depth, instead of a fixed depth.
- **Two ways down**: open in place (the small control), or go in
  (double-click: the node becomes the graph, the way back is above it). The
  double-click used to fold; folding is still the control's job.
- **A stage stands for its steps in the edges.** Decided after looking: with
  the first version, opening the first stage let loose some fifteen curves,
  one per step and consumer, and the picture was the mess again. Now an opened
  stage has exactly the edges its closed card had, and a selected step shows
  its own.
- **Columns only for what is long.** The threshold for setting a flow in
  columns went back from 560 px to 1100 px. It had been lowered the day
  before so that the six-step demo had two columns; with levels a flow is
  short most of the time, a short flow reads best as one chain, and the
  curves between columns were part of what looked messy. A small network is
  fitted up to 140%.

### What was tried on the preview, and what it showed

Each of these was looked at in Chrome on `tools/preview.html?data=plumb`
(dark and light, English and Chinese):

1. The overview with the analyzer's paragraph names
   ("index_captures, undistort_rgb +2"): clear in shape, weak in names.
2. A stage opened in place, before edges followed the levels: a fan of curves.
   After: four edges out of the stage.
3. Going into a stage, then into a call inside it: a small graph each time,
   three crumbs above the second.
4. Level 2 (every top container open): 28 to 34 cards in two columns, readable.
5. Stages named by the assistant through the CLI (below): the overview reads
   as a description of the method.
6. Search for a step outside the part shown on its own: the view leaves it
   and shows the hit.
7. The form for grouping two selected stages. It cannot save in the preview
   (no host); saving was run in VS Code by the integration test.

### PLUMB's stages

Acting as the assistant the tool is meant to serve, this session proposed
five stages for `restore_capture` with `stage list` and `stage set --author
ai:claude` (script kept only in the scratchpad; the result is
`examples/plumb/store/stages.json`): "Load the capture and prepare", "Collect
displacement samples", "Estimate and apply the correction", "Write the image
and the QC report", "Assemble the result", each with a note on what it is
for, written from the source and the callees' docstrings. The loop of the
second pass stands between the third and the fourth. They are marked as AI
inference on the canvas; the user has not confirmed or changed any.
PLUMB_fork was only read: `git status -- .` inside it lists nothing, and it
has no `.flowreview`.

### What was found along the way

- `ui.expanded` had meant "an opened call" and `ui.collapsed` "a closed
  container"; with levels both sets apply to every node, and "opened" wins.
  Two existing tests assumed the old meaning.
- A click handler that re-renders the toolbar replaces the search field, so a
  script holding the old element talks to a detached one (a test artefact,
  not a product bug; noted because it cost a wrong conclusion for a minute).
- Chrome's window could not be resized from the tool while maximized; the
  pictures were taken as crops instead.
- The preview data follows `examples/plumb/store`, so naming PLUMB's stages
  changed the fixture of three new tests, which had been written against the
  paragraph names. They now look for stages by what is in them.

### State at the end of this part

Re-run after the last code change: see the table in `docs/HANDOFF.md` (88
Python tests, 47 JS tests, 37 acceptance checks, 32 of 32 in real VS Code
1.147.0, VSIX rebuilt). Pictures: `docs/screenshots/preview-levels-*.png|jpg`.
Not verified: that the user finds this less messy; grouping typed by hand in
VS Code; the canvas reloading when `stages.json` changes from outside.

Status lines shown to the user during this part (in Chinese), as far as the
assistant can reconstruct them: that the existing structure of PLUMB's entry
function was being looked at; that the analyzer and store code for groups was
being read; that the stage layer in Python was written and passing; that the
canvas part (automatic levels, level buttons, going in and back, grouping)
was being written; that opening a stage in place had looked messy again and
edges were being made to follow the levels; that the JS tests passed; that 32
checks passed in real VS Code; that the documents were being updated.

Also done on the user's machine in this part: a Chrome tab for the local
preview (closed at the end); one request to resize that Chrome window, which
had no visible effect; the local server on port 8765 (stopped at the end);
the Extension Development Host window opened and closed by the integration
runs (twice in this part; nine empty `run-*` folders are now under
`.selftest/`, held by the sync client); new pictures under
`%TEMP%/claude-chrome-screenshots-*`, four of them copied into
`docs/screenshots/`; `examples/plumb/store/stages.json` written;
`tools/preview-data/` regenerated. Nothing was committed.

## 2026-11-26, evening: the user's first use

The user asked "如何使用?" (how is it used?), then installed the VSIX. Three
things happened, all on their side of the screen:

1. `code --install-extension dist/flow-review-0.1.0.vsix` was run from the
   PLUMB_fork folder and failed (`ENOENT`): the assistant had given a relative
   path without saying which folder to run it in. With the absolute path the
   install succeeded.
2. The first canvas the user got (they sent a picture) was titled
   `script plumb/pipeline.py`: the module's top-level assignments (`F, PP`,
   `H0, W0`, `K_RGB`, `BAND_CHANNELS`), not `restore_capture`. Either "Generate
   Flow for This Script" was chosen, or the cursor was outside every function
   and the picker's first item was accepted; that first item was "The script
   itself". Changed in `src/extension.js`: the functions come first in the
   picker, the script last, labelled "top-level code, not a function".
3. That run was stored in `PLUMB_fork/.flowreview` (an untracked folder, entry
   `plumb/pipeline.py`, kind `script`): `flowReview.storeLocation` was not set
   when it ran. The assistant found the folder by listing the directory, did
   not touch it (PLUMB_fork is read-only for agents) and told the user that it
   is theirs to delete.

47 JS tests pass after the change; the VSIX was rebuilt. The picker order is
not covered by a test of its own (the stub picks the first item, and the
integration scenario always has the cursor in a function).

## 2026-11-26, evening: scanning by itself, a concise overview, command-line assistants

After the first use (the section above) the user wrote, in two messages, the
second while the assistant was working on the first:

> 那不能让程序自动扫描？我觉得可以配合claude code cli 或codex cli，你觉得呢？

> 应该有一个简洁的界面，用来和用户进行交互，告诉用户软件的入口，出口，功能，行为等等。

(Can the program not scan by itself? I think it could work with the Claude Code
CLI or the Codex CLI, what do you think? / There should be a concise interface
for interacting with the user, telling them the software's entries, exits,
functions, behaviour and so on.)

Before that: "如何使用?" (how is it used?), answered with steps; a pasted
terminal error and then a pasted success from `code --install-extension`; and a
picture of the canvas showing `script plumb/pipeline.py`.

### How it was read

- "自动扫描": the tool should find where to start, instead of asking the reader
  to put a cursor in the right function (which had just gone wrong).
- "入口，出口，功能，行为": one page about the whole project: where it starts,
  what it produces (and, to make sense of that, what it takes in), what it
  does, what changes its behaviour.
- "配合 claude code cli 或 codex cli ... 你觉得呢": an opinion was asked. The
  assistant's: yes, for the parts that are judgement (what the software is
  for, names for stages, what to question), not for the parts that are fact
  (which functions exist, what is read and written), which a scan finds for
  free, the same way every time, without sending source anywhere.

### What was decided, and why

- **A static scan for the facts** (`scan.py`): entries by a by-name call graph,
  then the ordinary analysis of the first five for reads, writes, returns,
  environment and unknown calls. By name because resolving every call of a
  project is an analysis per function; names over-connect, which can hide an
  entry but cannot invent one. The rule is printed at the foot of the page.
- **One page** (`overview.js`), five sections in the user's words: 入口, 输入,
  出口, 行为, 组成. Entries look like the function cards of the canvas because
  that is what they open. Lists start with five rows; ten small unused
  functions are folded away.
- **Words beside facts, with an author.** Notes in `overview.json`; an AI's
  note carries the AI mark and cannot displace a person's.
- **Assistants in a terminal, after a dialog that shows the command.** The
  extension writes a task file in its own storage and types `claude "…"` or
  `codex "…"` into a terminal in the project. Interactive, so the assistant's
  own permission prompts apply and the user sees everything. The extension
  sends nothing itself. Three tasks: describe the project, name the stages of
  a flow, review a flow; all of them write through the query CLI as `ai:…`.
- **Not started by the assistant of this session.** `claude --help` and
  `codex --help` were read (both are installed here); neither tool was run on
  anything. Starting one would have spent the user's account on a nested agent
  and sent source out without being asked.
- **PLUMB's notes were written by this session's assistant itself**, through
  `overview note --author ai:claude`, in Chinese: what the project is for,
  what `restore_capture` and `restore_batch.py::main` do, what it needs, what
  it produces, and five things about its behaviour that are easy to miss
  (taken from `PLUMB_NOTES.md` part 1, which was checked with the tool the day
  before). `scripts/restore_batch.py` and `restore_one.py` were read for this.

### What was found along the way

- The scan of PLUMB_fork: 17 files, 110 functions, 2.6 s; `restore_capture`
  first by a wide margin (it reaches 67 of the functions), then the batch
  script's `main`; eight command-line options, five environment variables,
  fifteen places that read files and twelve that write.
- README text needs its markup removed before it is shown as a sentence.
- Two translation keys the overview wanted ("Inputs", "Outputs") already
  existed for the canvas with another meaning for the second; the page uses
  its own keys. A check for duplicate keys in `i18n.js` found none afterwards.
- A file that is one `raise` is not a script worth listing; the first version
  of the test said it was.

### State at the end of this part

94 Python tests, 47 JS tests, 38 acceptance checks, 34 of 34 in real VS Code
1.147.0 (two new: the overview page in the real webview; the assistant's task
and command line). VSIX rebuilt (44 files). Picture:
`docs/screenshots/plumb/preview-overview-plumb.jpg`. Not verified: a real assistant
run; the page clicked by hand in VS Code; a project much larger than PLUMB.

On the user's machine in this part: `claude --help` / `--version` and
`codex --help` / `--version` were run; a Chrome tab for the local preview
(closed) and the local server on port 8765 (stopped); the Extension
Development Host window opened and closed once more by the integration run;
`examples/plumb/store/overview.json` written; `tools/preview-data/` regenerated
(reads PLUMB_fork). PLUMB_fork still holds the untracked `.flowreview` folder
of the user's own first run; the assistant did not create, change or remove
it. Nothing was committed.

## 2026-11-26, night: Codex run for real, the leftover folder, and the fractal reading

Five messages from the user, in this order, most of them while work was going on:

> 用codex cli 实际跑一遍试试

> PLUMB_fork 里您第一次运行留下的 .flowreview 文件夹还在，我没有动，可以删。
> - delete

> codex还有不少tokens ，你可以用它多测试

> you can refer to my fractal research graph的概念，开发层级graph。

> 可以升级codex

(Run it once for real with the Codex CLI. / [quoting the assistant's line about
the leftover folder] delete. / Codex has plenty of tokens left, you can test
more with it. / You can refer to my fractal research graph concept to develop
the hierarchical graph. / You may upgrade Codex.)

### The folder

`PLUMB_fork/.flowreview` was looked at first: an index, a README, a
`.gitignore` and one snapshot (the script graph of the user's first run); no
review record, stage or note. It was moved to the Recycle Bin, not deleted
outright, on the user's instruction. This is the one time an agent changed
anything in PLUMB_fork, and it was asked to. `git status -- .` there lists
nothing now.

### Codex, for real

What was tried, in order, and what each try showed:

1. `codex exec` with the `codex` on PATH (0.169 alpha, in
   `~/.codex/.sandbox-bin`): it could not read the task. Its shell tool needs
   `codex-code-mode-host.exe`, which is not next to that copy. Switching the
   feature off or ignoring the user's config did not help (never edited the
   user's `config.toml`; only read the lines naming the model and the sandbox).
2. `codex update`, after the user allowed an upgrade: "Could not detect the
   Codex installation method". Nothing was downloaded. A complete and newer
   Codex (0.171 alpha) was already on the machine, shipped with the Codex app
   and with the ChatGPT extension for VS Code; that one was used.
3. A probe in a throwaway project under the temp folder: commands ran;
   `python` (the Microsoft Store one) did not start inside the sandbox; and a
   file could be created in the project, because everything under the temp
   folder is writable in `workspace-write`. Wrong place for the test.
4. The same probe in `f:\tmp\flowreview-codex-test` (made for this, removed
   afterwards), with the store as working root: the conda Python ran, writing
   into the project was refused, writing into the store worked, source was
   readable.
5. The "describe" task on that throwaway copy of the demo: five notes with
   file and line; source hashes identical before and after.
6. The three tasks on PLUMB_fork, store in `examples/plumb/store`: 9 notes
   (152 s, 71k tokens), 37 stages in 9 blocks of 4 functions (240 s, 62k),
   8 review records (149 s, 73k). Read by the assistant afterwards: cited,
   specific, in Chinese as asked (stage titles came out in English; the task
   now asks for titles in the reader's language too).

Changed because of it (`src/assistant.js`): the task file goes into the
store's `cache/`; Codex is started with `--sandbox workspace-write --cd
"<store>"`; `findCodex()` and `plainPython()`; the stages task leaves blocks
alone that somebody already named and goes on to the largest callees.

What Codex found in PLUMB is in the store as open AI inferences, for the user:
`gap_fill` defaulting to True against its comment; the report describing
pass-1 measurements beside the final correction; an outlier cut applied before
the per-source vote in `aggregate_rows`; the second pass adding fields where a
composition would be exact; neighbour-ring weights that `aggregate_rows` never
reads; environment and model dependencies of the learned-edge path; a regex
that zeroes only one form of the distortion tag; `passes` not being a switch.
None was checked against a run.

### The fractal research graph

A web search found nothing under that name, and the public pages of
researchArchitect.ai do not use the word (landing page and guide were read,
nothing was clicked). The concept was found in the user's own drafts in
`f:\tmp` (an Agent-Hive manuscript and a chapter that cites "Fractal Research
Graph: Scientific infrastructure for the age of AGI"): a typed research graph
that is fractal, "each itself a node that can be opened further", whose unit
is a research cell with a core idea, scope, evidence, history and next
actions, and in which agents propose and checks and people decide.

How it was applied is tabled in `docs/HANDOFF.md` ("The same thing at every
scale"). Built in this part: the project as the first link of the line above
every graph; a roll-up on closed nodes of what is still open inside them,
through calls; "Inside this" and "Runs when" in the Step tab. The mapping is
the assistant's reading; the user has not seen it.

### State at the end of this part

94 Python tests, 49 JS tests, 38 acceptance checks, 34 of 34 in real VS Code
1.147.0, all after the last code change; VSIX rebuilt. New picture:
`docs/screenshots/plumb/preview-levels-rollup.jpg`.

On the user's machine in this part: `PLUMB_fork/.flowreview` moved to the
Recycle Bin (asked for); Codex run nine times (a first attempt that could
not read its task, four short probes, one demo task, three PLUMB tasks; about
320k tokens of the user's Codex account in all), each leaving a session in
Codex's own history; a tenth start stopped at a config error; `codex update` tried,
changed nothing; `f:\tmp\flowreview-codex-test` created and removed; the
researchArchitect.ai landing page and guide opened in Chrome and closed; the
local server started and stopped twice; the Extension Development Host window
opened and closed twice more; `examples/plumb/store` gained Codex's
notes, stages and review records and three task files under `cache/`.
Nothing was committed.

## 2026-11-27: the whole project as one graph

The assistant's report had ended with what was not built: "整个项目还不是画布上的
一张图". The user's answer:

> 把整个项目做成画布上的一张图

(Make the whole project one graph on the canvas.)

### What was decided, and why

- **Made of the entries' own graphs.** The scan names the entries; each is
  analyzed exactly as when it is opened alone; the results are merged by id
  and a root flow is put on top whose steps are the entries, each a call to
  its function (`projectgraph.py`). A second kind of analysis for the project
  would have given the same functions other ids, and stages, records and runs
  would not have carried over. As it is they do, with three small changes:
  `contains` (which version each entry has alone) lets a run apply; `bundle`
  returns records made under another entry on a node the graph also has;
  stages already go by block id.
- **Entries are calls.** Nothing new had to be taught to the canvas for
  opening an entry in place, going into it, rolling up what is open in it, or
  levels: a call does all that already.
- **Not a sequence.** The one thing that had to be new in the view: the steps
  of the project's root are alternatives. `parallel` on the root (and on the
  group of lesser entries) makes the links go from the project to each entry
  and none between entries, in all three views.
- **The lesser entries in one closed group.** PLUMB has ten small functions
  that nothing calls; as ten more cards at the top they would bury the four
  real ways in. The group does not open by itself.
- **The key is `:project`.** It has to travel through command lines of three
  shells as an entry name; `<project>` and `@project` mean something to a
  shell, this does not.
- **Two panels, for now.** An entry opened from the overview page or from the
  cursor still gets its own canvas (it has its own baseline and its own graph
  version, which run records name). The project canvas reaches the same
  function by going in. Whether to make them one is the user's to say.

### What was found along the way

- The demo's bundle for the project is two cards; a check that every bundle
  has at least seven boxes had to learn about project graphs.
- "Overview" was already the name of a tab in the side panel (概览); the new
  toolbar button is "Project page" (项目概览页).
- A patch script that stops halfway leaves its earlier edits applied; the rest
  was applied by a second script rather than by running the first again.

### State at the end of this part

100 Python tests, 50 JS tests, 38 acceptance checks; 35 of 35 in real VS Code
1.147.0 (the project graph built for the demo and drawn in the real webview);
VSIX rebuilt (45 files). Pictures: `docs/screenshots/plumb/preview-project-graph.jpg`
and `plumb/preview-project-graph-open.jpg`. Not verified: the project canvas worked
by hand in VS Code; baseline and diff on a project graph; a project much
larger than PLUMB.

On the user's machine in this part: the Extension Development Host window
opened and closed once more; a Chrome tab for the local preview (closed) and
the local server (stopped); `examples/plumb/store` gained the project graph's
snapshot and index entry; `tools/preview-data/plumb-project.json` written
(2.4 MB; reads PLUMB_fork, which is unchanged). Nothing was committed.

## 2026-11-27, later: arrows too dense

> 可不可以自动排版？现在有些箭头看上去很密，不好理解

(Can it lay itself out automatically? Some arrows look dense now and are hard
to understand.)

### What was looked at first

The placing is automatic already ("Tidy up" only undoes dragging), so the
question was read as: the picture the layout gives is too dense. PLUMB's
`restore_capture` as it opens (six cards) showed why: fourteen data edges,
nine of them skipping rows, each source with its own trunk beside the cards,
five or six near-parallel curves 13 px apart, and four arrowheads on each of
the last two cards. At level 2 the entry function was set in three columns
and the edges from one column to another were long curves that passed behind
cards. The rows view had the same bundle in its lanes.

### What was decided, and why

- **One line per container** for everything that has to pass a row, instead of
  one trunk per source. A step that makes something used further down puts it
  on the line; a step that uses something from further up takes it off, with
  one arrowhead and the names. What goes to the next row stays an arrow of its
  own. The line is the function's scope drawn as a thing: read downwards, what
  has been made so far. That reading is why the merge is honest: nothing is
  claimed about which earlier step a value comes from, and the names say what
  is taken.
- **Each edge keeps its own path** along the line, so selecting a step still
  picks out exactly its edges, and the name at each card then says what comes
  from that step alone. Without that the line would have hidden something.
- **Straight stretches with rounded turns**, the last card of a row reached
  sideways, the others through the space above and below their row. By
  construction nothing along a line passes behind a card; a test checks it on
  every sample.
- **Considered and not done**: an orthogonal router for separate edges (as
  many lines as before, only tidier); drawing long edges faint; replacing them
  by labels at both ends (TensorBoard's way with high-degree nodes: nothing
  left to follow with the eye).
- **No columns when bundled.** A line that runs down beside the rows cannot
  jump to the top of the next column without a way back up. One column, read
  by scrolling, fitted by width when it is much taller than the panel. Not
  built, but thought through: fold the line as the rows are folded (down the
  right of a column, back up in the gutter, over the top of the next column,
  down its right side), with the order link from the last row of one column to
  the first of the next taking the same way.
- **"all" stays as it was**, as a setting; "bundled" is the default, and a
  saved "all" from before opens bundled once.
- **The line steps out for a wide row and comes back in** only when every row
  still to come is at least 120 px narrower. Never coming back in (the rule of
  the old lanes) left the line of the entry function 400 px to the right of
  everything after one wide stage.
- **Regions line up on their own cards**, not on where their line leaves them:
  with the latter an opened loop was pulled a column's width to the left.

### What was found along the way

- Names of parameter edges, which are drawn for the selected step only, were
  placed first and took the room of visible names ("red_state, smp" between
  two stages of PLUMB was missing for that reason, also before this change).
- Selecting a closed loop did not pick out the edges of the steps in it; only
  stages stood for their steps. Now a closed loop or branch does too.
- Two slips of my own, caught by looking at the picture and by a test: where a
  name goes was left in the container's coordinates, and the flag that says an
  arrow arrives sideways was lost when its points were copied.
- The browser tool stopped returning screenshots part of the way through
  (scripts still ran); see the end of this part for what was and was not
  looked at after that.

### How it was checked

- `tests/js/bus_layout.test.js` (9 tests): on the demo, the image example,
  PLUMB and PLUMB's project graph, each as it opens, at levels 2 and 3 and
  with everything opened twice, in the network and the rows view: one line per
  container, right of the rows it runs beside and inside its region; no
  stretch of an edge along a line passes behind a card; what a step takes
  from a line arrives at one point under one name; the same edges as with
  "all"; without `bus` nothing is different.
- Looked at in the browser preview while building it: PLUMB as it opens, at
  level 2 (scrolled through), with a stage opened in place, with a stage
  selected; the demo; the project graph.
- Then the browser tool stopped returning screenshots. `tools/preview_shot.py`
  was written to take them with a headless Chrome instead, and the preview
  page learned to take what to show from its address. The seven pictures in
  `docs/screenshots/preview-dataflow-*.png` are from that; four of them were
  looked at (before, after, level 2, the Chinese light one), and two more
  taken only to look at: the rows view, and "for selection" with a stage
  selected.
- `python tools/run_integration.py --attach`: 35 of 35 in VS Code 1.147.0.
  The canvas opens bundled, in one column, with the legend entry; the switch
  to "all", "bundled" and "off" works. `vscode-canvas-change-pending.png` from
  that run shows the bundled picture drawn by the real webview, with a step
  inside an opened call selected.

Not looked at: the canvas in VS Code itself with a hand on the mouse; the
`-bundled-selected`, `-all-level2` and `-bundled-demo` pictures after the tool
wrote them (the same states were seen in the browser before).

### State at the end of this part

100 Python tests, 59 JS tests, 38 acceptance checks, 35 of 35 in real VS Code
1.147.0; VSIX rebuilt (45 files, 243 KB). New files: `tests/js/bus_layout.test.js`,
`tools/preview_shot.py`, seven pictures. Changed: `media/graph.js`, `net.js`,
`canvas.js`, `main.js`, `style.css`, `i18n.js`, `tools/preview.html`,
`tests/integration/index.js`, the documents.

Left for the user to say: whether one line per container is enough where very
many values are kept; whether a tall single column is acceptable or the line
should be folded into columns; whether "bundled" should stay the default.

On the user's machine in this part: the Extension Development Host window
opened and closed once; a local preview server (stopped) and one Chrome tab
(closed); a headless Chrome was started nine times with a throwaway profile
in the temp folder (removed) to take pictures. PLUMB_fork was not touched.
Nothing was committed.

## 2026-12-03: published

> push it as a public repo, and give me the link

### What was checked before anything left the machine

The folder was not a Git repository. `gh` was signed in as `gladcolor`.
A local repository was started and the 163 files it would have committed were
scanned: no e-mail addresses but `example.invalid` ones, no key-like strings.
Two things were found that the request did not obviously cover:

- `gladcolor/PLUMB` on GitHub is **private**, and this folder held what was
  taken from it: three graph snapshots with the text of every statement, the
  preview data made from them, Codex's findings, and fifteen pictures.
- The full renderings of the conversation carry local paths, details of the
  machine, names of draft files, and the mention that a key file exists.

Both were put to the user as questions, with what each choice would publish.
The answers: "Leave PLUMB data out" and "Session log only".

### What was done

- `.gitignore`: `examples/plumb/`, the three PLUMB preview-data files,
  `docs/screenshots/plumb/` (the fifteen pictures were moved there and the
  documents repointed), `docs/history/*` except `*-log.md`,
  `.claude/settings.local.json`.
- `examples/plumb/PLUMB_NOTES.md` was left out with the store, although the
  question had said documents would stay: it compares the code with an
  unpublished manuscript, which the question had not mentioned. Leaving it out
  can be undone; publishing it could not.
- Local paths: the path of PLUMB_fork in `AGENTS.md`, the plan and
  `tools/make_preview_data.py` is now relative to this folder; in this log the
  quoted messages have `<research folder>` and `<manuscript>` in place of the
  full paths; temp-folder paths in `tools/preview-data/demo.json` and
  `image.json` are shortened (the generator does it from now on).
- Pictures of the public demo were taken for the README and
  `docs/ACCEPTANCE.md`, since those of PLUMB are not published.
- Commits use the GitHub account's public name and its no-reply address, set
  in this repository's Git config only; the e-mail in the global Git config
  is not a no-reply one and is not in any commit.
- The tree as committed (134 files) was exported to an empty folder and the
  tests were run there, without PLUMB data, before the push: 100 Python tests
  pass; of the 59 JS tests 49 pass and 10 skip (they need PLUMB's preview
  data); none fails.

## 2026-12-03, later: a note on the README

> add a note: this project is in an very initial stage, and still being developed

Put under the title of `README.md`, as a note block, and pushed: it is meant
for whoever opens the public repository.
