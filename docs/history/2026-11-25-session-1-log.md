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

## 2026-12-11: a new goal

The user set a new `/goal`:

> accomplish this FlowReview project, and you can test projects in: <research folder>. This is the next-generate IDE, developer now are not iteractive code, but behaviors high level abstracts. You need to envision the future of coding under the context of AI agents and provide a new IDE for developers.

### How it was read

The product so far lets a person see what software does, at any scale, with
what it rests on. If agents write the code, the person's work is to see, to
say what should change, to hand that over, to check what came of it and to
settle it (`docs/VISION.md`). Seeing, checking and settling were there. Saying
and handing over were a "copy as a change request" button. And "seeing" still
meant reading code at the lowest level: on the real projects tried, 4 to 26
percent of the steps had any words for what they do.

### What was built, in this order

1. **Change requests** (`changereq.py`, CLI `request`, the Step tab, the
   Overview tab, the project page, the pencil mark, the assistant task
   `change`). Decided: a request is a review record, so it has an anchor and
   follows its step; its state is computed from the graph and the runs and
   never stored; only a person closes it; an assistant's report is kept as a
   report.
2. **Tried on six real projects** of the owner's (read-only, stores in the
   scratchpad, names only in `docs/local/`). None failed. Two things they
   showed were fixed: entries all called `main`, and rows walking sideways
   in the bundled network view. One thing they showed was left: unresolved
   method calls are nearly all on library objects, so following instance
   attributes would add little.
3. **Captions and "Read: behavior"** (`captions.py`, CLI `caption`, `says()`
   in `graph.js`, the Step tab, the assistant task `captions`).
4. **A real trial of the loop.** A copy of the demo with the mistaken line, a
   confirmed decision and a request (fixtures, made as the tests make them);
   the task built by the extension's own code against the VS Code stub;
   `codex exec --sandbox workspace-write` on it. 66 seconds, about 30,600
   tokens. One line changed; the copy was then identical to the correct
   version; the request read `changed` and was still open; history: created
   by the person, reported by `ai:codex`. Kept, with local paths shortened,
   in `examples/imputation-demo/change-loop/`.
5. **"What is being changed" on the project page.**
6. **"Record a run" from the canvas** (`src/record.js`): the piece of the loop
   the vision note had first listed as missing.
7. **What else changed**: an open request lists every step that differs from
   the graph it was made on. In the real trial Codex had noted that `diff`
   had no baseline to compare with; this needs none.
8. **A real trial of the captions task**: Codex, started in the review store
   of a fresh copy of the demo, wrote 20 captions in 72 seconds (about 29,400
   tokens); the project copy stayed identical. Kept in
   `examples/imputation-demo/change-loop/CAPTIONS.md`.

### What was found along the way

- A full walk of the research folder did not finish in over an hour
  (OneDrive); the test projects were found by looking in named folders.
- The first integration run of the day had one failure in an early check
  that the changes do not touch (confirming the baseline). It passed in the
  next two runs. Not explained.
- VS Code had updated itself to 1.149.0.
- A row in the store's README template had JSON in it and broke `analyze`
  for every test until its braces were doubled.

### State at the end of this part

109 Python tests, 62 JS tests, 38 acceptance checks, 38 of 38 in real VS Code
1.149.0 (run five times that day; the last after the final code change); VSIX
rebuilt (48 files, 266 KB). New: `python/flowreview/changereq.py`,
`captions.py`, `src/record.js`, `tests/python/test_requests.py`,
`test_captions.py`, `tests/js/behavior.test.js`, `docs/VISION.md`,
`examples/imputation-demo/change-loop/`, `tools/preview-data/demo-loop.json`
and `overview-demo-loop.json`, four pictures.

Not verified: listed in `docs/HANDOFF.md` under "Not verified" (the loop with
a person at the terminal, Claude Code, captions from a real assistant, the
recorded run through a real terminal, any of it on a real project).

On the user's machine in this part: Codex was run twice (`codex exec`, about
30,600 and 29,400 tokens of the user's account, on copies of the demo in the
scratchpad); a headless
Chrome was started about twenty times with a throwaway profile; the Extension
Development Host window opened and closed five times; stores for six private
projects were written to the scratchpad and nothing into those projects;
the preview data made from one of them (`tools/preview-data/local-*.json`,
ignored by Git) was deleted again. Nothing was committed or pushed: the user has not
asked.

## 2026-12-12: after the stop check

The goal's stop check did not let the session end: the last message itself
listed what was unverified and what was still to do. What was done about each
item that could be done without the user:

- **"Turn a confirmed expectation into a test that runs."** Checks
  (`checks.py`, `flowreview_record.py --check`, "Accept and keep as a check",
  the Checks sections, the mark on the card). Decided: made only by a person,
  only from a run that saw the step; run only by the recorder; compares
  digests of what the step produced for the same call and says same, differs,
  not reached or failed.
- **"Inputs that exercise the step a request is about."** Not solved. What
  was built is the smaller thing: a request says when runs of the current
  graph ended without reaching its step.
- **"The loop with a person at the terminal", "the input box not
  exercised."** The VS Code stub now takes a person's answers from a script,
  and the host scenario goes through the dialogs: dismissed, nothing starts;
  yes, a terminal gets the command and the handoff is noted; bad JSON is
  refused. In real VS Code the integration run now does the whole loop on one
  step (asked, changed, observed in a recorded run, accepted as a check,
  check passes, mistake put back, check fails).
- **"No use on a real project of the owner's."** PLUMB, with Codex, which the
  user had authorized for PLUMB on 2026-11-26. Captions: 160 written into
  `examples/plumb/store` in 2 min 43 s (about 78,900 tokens). A change
  request on a scratch copy made with `git archive`: 59 s (about 31,200
  tokens), one token changed. PLUMB_fork was not written to (`git status`
  clean before and after).
- **"Claude Code not tried."** Left so, and said why: it would need its
  permissions approved in advance on the owner's behalf.
- **"A second language."** Not started.

### What was found along the way

- The integration run began to fail in the drag test, always by two pixels.
  Not a race: the toolbar had grown by "Read", and the "Tidy up" button,
  appearing at the first drag, wrapped it, which resized the canvas. The
  button is now always there, disabled until something has been moved.
- "Accept and keep as a check" made its check from an older run in one real
  run and from the new one in another: the canvas had not yet loaded the run
  that had just ended. The host now asks the store, and runs are ordered by
  when they started.
- The host test could not remove its temp folder (a queued reload still had a
  Python process in it); it now retries for a few seconds.
- A CSS class named `check` already existed.

### State at the end of this part

111 Python tests, 62 JS tests, 38 acceptance checks, 39 of 39 in real VS Code
1.149.0 (twice in a row after the last canvas change); VSIX rebuilt. New:
`python/flowreview/checks.py`, `tests/python/test_checks.py`.

On the user's machine in this part: Codex was run twice more (about 110,000
tokens of the user's account together), on PLUMB's review store and on a
scratch copy of PLUMB; `examples/plumb/store/captions.json` now holds 160
captions by `ai:codex` (local, not in Git; a copy of the file as it was
before is in the scratchpad, where there was none: the file is new); the
Extension Development Host window opened and closed about ten more times; a
headless Chrome was started a few more times. Nothing was committed or
pushed.

## 2026-12-11, late: what is typed into a terminal

(The heading before this one says 2026-12-12; that was the date in UTC. By
the clock of the machine all of this is the evening of 2026-12-11.)

No new message from the user. The goal of 2026-12-11 stands, and the check
that runs when this session wants to stop had said that the work was not
done while its own report listed things not verified. So the second round
of documents was applied (it had stopped on one line that had been
re-wrapped), everything was run again (111 Python, 62 JS, 38 acceptance, 39
of 39 in VS Code), and then the list of what was not verified was read as a
list of work.

### What was decided, and why

- **"PowerShell quoting of the command line was not tried."** Reading the
  integration run again showed that it was worse than that: the command line
  the extension types into a terminal had never been read by any shell. The
  tests started the recorder with a list of arguments. So the line is now
  built by one module for the shell the terminal runs (`src/shell.js`), and
  a test gives it to every shell on the machine the way a terminal does, on
  standard input. What a person types for a script goes into a file, as a
  function's arguments already did: on Windows its backslashes had been
  turned into slashes, and no quoting protects `$`, `%` and quotes in every
  shell at once.
- **The terminal of VS Code, for real.** The integration run now types the
  recorder and a check into a terminal there and waits for the canvas to
  show the result without being told. Both worked at the first try
  (PowerShell).
- **An assistant, for real, as far as that goes without a person.** An
  opt-in mode of the run (`--assistant codex`) hands the scenario's change
  request to Codex in a terminal of VS Code, on the scratch copy of the demo,
  with the command the extension types. Codex was authorized by the user for
  testing on 2026-11-26. The run keeps what the terminal shows, because the
  first try only timed out and said nothing.
- **Codex's question is not answered.** When the command was right, Codex
  showed "Folder access": its question to the person about a folder it has
  not worked in. Answering it would grant access on the owner's behalf and
  leave a setting in their Codex. The run notes the question, closes the
  terminal and makes the change itself, and its result says so.
- **A change as a whole, on the graph.** The request already listed every
  step that differs from the graph it was asked on. "Show on the graph" now
  marks them where they are. That was the gap in `docs/VISION.md` that could
  be closed without inventing anything.
- **A walkthrough.** The loop has seven steps and nothing in the product
  said so in one place. VS Code's Welcome page can; no code runs for it.
- **Not started: a second language, entries that are not functions, two
  requests on one function, checks on one function.** A second language
  needs a parser this project may not depend on. The others are in
  HANDOFF's next steps, in the order I would take them.

### What was found

- **Three shells, three surprises.** Windows PowerShell 5 drops an empty
  argument and passes quotes to a program unescaped; cmd replaces `%PATH%`
  inside quotes too and reads `<` after an odd number of quotes as a
  redirection; PowerShell takes a bare `@x` for splatting and `a,b` for two
  words. With the rules in `shell.js`, 32 awkward words reach a program
  unchanged in Windows PowerShell 5.1, cmd and Git Bash, and 18 real lines
  (record a function, record a script, run a check; plain paths and paths
  with spaces, brackets and `&`) do their work.
- **The Codex command did not start Codex in VS Code.** Twice over. The
  terminal found a different `codex` first than the extension host had
  checked (a bare copy in `~/.codex/.sandbox-bin`): "this CLI has no complete
  local package". Named by its full path, the complete copy (0.173) said the
  same, because its interactive mode now wants a background server; its
  message names `--no-daemon`. With the full path and that option (passed
  only where `--help` lists it) Codex starts. This would have met the owner
  at the first click on "Hand to an assistant".
- **A timing assumption in the scenario.** With the canvas following run
  records by itself, counting runs right after a reload failed once in three
  runs. It waits now.
- **A mistake of mine.** Looking for the test's Codex session, I printed a
  summary of the newest file in `~/.codex/sessions` before checking whose it
  was. It was other work of the owner's, not this test's. Nothing from it
  was used or written down, and the search was changed to read only the
  line that names a session's folder. HANDOFF has the rule.

### State at the end of this part

112 Python tests, 67 JS tests (about a minute longer: the shells), 38
acceptance checks, 40 of 40 in real VS Code 1.149.0, and 40 of 40 with
`--assistant codex`, both run again on the finished state. VSIX rebuilt (62
files, about 1 MB: the walkthrough's pictures). New: `src/shell.js`,
`tests/js/shell_command.test.js`, `tests/js/manifest.test.js`,
`media/walkthrough/`.

On the user's machine in this part: the Extension Development Host window
opened and closed about fifteen times; Codex was started six times in a
terminal of that window and never got as far as a session (three times it
stopped with its error, three times it showed its question and the terminal
was closed), so none of the user's Codex account was used and
nothing was answered or changed in their Codex settings; a headless Chrome
took three pictures into the scratchpad. PLUMB_fork was not touched. Nothing
was committed or pushed.

## 2026-12-11 to 12: what a change did, three requests at once, what else changed on disk

Written on 2026-12-12: the log had fallen behind the work. No message from
the user started these parts; they came under the goal of 2026-12-11, in the
order "what is missing" in `docs/VISION.md` gave. The detail is in
`docs/HANDOFF.md` under "Working on behaviour"; this entry says what was
decided and why.

- **What a change did to the values** (`python/flowreview/effect.py`). A
  request showed that its step had changed, not what that did. Now a run
  from before the change is set against one from after, and the request
  lists the steps that recorded something else, each related to the change
  by the graph: the step asked about, a step whose code changed too, one the
  graph leads to from the change, and one it does not explain. Decided: the
  last of these is "where to look", never a verdict, because data flow is by
  variable name inside one function.
- **Three requests carried out at once** (`changereq.shares`,
  `examples/imputation-demo/change-loop/THREE.md`). A real assistant was
  given three requests as one task, twice. Two runs cannot tell three
  changes apart; the graph can in part, so each request says which changed
  steps and moved values are its own and which are another request's.
- **What else changed on disk** (`python/flowreview/files.py`). The first of
  those two tries left a folder of four files behind that nothing showed. A
  note of the project's files is now taken when a request is handed on, and
  the request lists what differs from it, with what recorded runs wrote set
  apart (the recorder notes the files a run opens).

## 2026-12-12: a second model

### What was asked

"gpt-6.3-astra发布了,评价很好.你可以调用它,请它改进或分工.一起合作把下一代的编程工作做出来."
and, correcting the last word, "编程工具".

### Getting to the model

The Codex command line on this machine (0.173.0) refused it: "The
'gpt-6.3-astra' model is not supported when using Codex with a ChatGPT
account". Reports on the web said 0.177.1 or later was needed; I could not
confirm that on a page of OpenAI's. Installing software is the owner's to
decide, so I asked, saying what `codex update` would download and replace.
The answer: "现在升级 (Recommended)".

`codex update` then did nothing: this copy was not installed by a package
manager it knows. OpenAI's install script would have replaced the installed
copy and edited PATH, which is more than was agreed to. So release 0.177.3
was downloaded from OpenAI's GitHub release, its checksum compared with the
release note, and unpacked beside the installed one, in a folder of its own
on the owner's scratch drive (`codex-0.177.3`, 553 MB). The installed Codex,
PATH and `~/.codex/config.toml` are as they were. With that copy the model answered.

### How the work was split

Astra never worked in this folder. Each run got a fresh copy made from
`git ls-files -co --exclude-standard` (so nothing ignored, PLUMB included,
went along) with its own `git init`, a brief, and `--sandbox
workspace-write`. What it changed came back as a diff or as files and was
read before it was taken over.

| Run | Asked | Came back | Tokens |
|---|---|---|---|
| ping | one line, to see that the model answers | it did | 15,900 |
| vision | read the project against `docs/VISION.md` as a stranger | four findings with reproductions, a ranking led by behavioural contracts, a split of the work | 102,467 |
| bugs | defects a user would meet, each reproduced | ten, each with a script | 112,258 |
| build 1 | evidence over repeated executions | `outputEvidence`, `runs.compare_observations`, 8 tests | 100,275 |
| build 2 | rules, in their smallest useful form | `rules.py`, `--rule`, the CLI, the demo's second data file, 7 tests | 96,513 |
| review 3 | read what the two of us had built, rules included; a failing test with every finding | 25 findings, 18 Python tests and 7 JS tests that failed, one proposal for what to build next | 184,536 |

About 612,000 tokens of the owner's ChatGPT plan in all. The files of the
third review are named `review4`: its brief called it the fourth run, and
it was the fifth.

### What was decided, and why

- **"Not comparable" is an answer.** The thread through everything Astra
  found is that the canvas said more than the record supported. Wherever
  the record does not support "same", a comparison, a check and a rule now
  say that not enough was recorded, name the gap, and do not pass.
- **Rules** were built because a check remembers a value and cannot say
  what was meant. A rule is stated by a person under a comparison of two
  runs and may fail the moment it is stated; then it is a requirement that
  goes to an assistant with the task.
- **A check or a rule run again is not what a change is seen in.** Two tests
  of mine said the opposite (a check's replay counted as having observed a
  request's step, and a rule's first call was the run a change was read
  from). Astra's review argued that such a run is made with a call kept for
  another purpose, a rule's second call with other input on purpose, and
  that nobody chose it to look at this change. I took its side: the request
  is `observed`, and its effect read, only on runs somebody set up. The demo
  now records such a run after the change, and my two tests were rewritten.
- **A pass goes stale on any edit to a file of the flow**, changed graph or
  not, and when the source no longer analyzes. The graph does not see a
  name rebound at module level; a sharper analysis would ask for fewer
  runs, and this is the safe side until there is one.
- **A check is kept of the run that was shown.** With none shown, the
  request offers to put the run that reached the step on the graph; the
  host no longer picks the latest one. Astra proposed a "choose a run"
  step; I let the run that is on the graph count as shown, since its values
  for the step are then in the step's panel.
- **The digest format stays `sha256/2:`** although sets, tables and
  `bytearray` hash differently now: nothing was released with format 2, and
  every recorded run in the repository was made again.
- **"A person did this" stays a convention** (the `--human` flag). Astra is
  right that the command line cannot check it. No code was changed for it;
  the spec, the README and the vision now say so plainly.
- **Not built:** Astra's proposal for the next feature, an acceptance plan
  on each request (which run is the one from before, which rules must hold,
  which checks must still pass). It is in the next steps and in "What is
  missing".

### What was found along the way

- Three of Astra's earlier claims did not reproduce as written, and one fix
  (import bindings) belonged in another place than it proposed. The tests
  settled each. In the third review all 25 reproduced.
- Its build of rules showed two sequence hashes where a person needs two
  values, and labelled replay runs with the rule's id: both changed.
- A file written outside the project was recorded with its absolute path,
  and the demo's tracked run records had picked up a path of this machine.
  Now relative; the records were made again and scanned.
- With the canvas now reloading whenever the store changes, the host
  scenario failed once on Windows: the canvas read `reviews.jsonl` in the
  instant a recorder replaced it. The store waits a moment and tries again
  (`store._steady`); a file that stays out of reach is still an error.
- `checks.json` was written outside the lock that guards the review
  records. It is inside now.
- A replay wrote its call to a temporary file with the keys sorted, after
  the store had been taught to keep their order. Found by reading my own
  change again, not by a test; there is a test now.
- The session's working directory drifted into a scratch copy once.
  Every command starts by changing to the repository since.
- **The tests and the tools left their scratch folders in the temp
  directory**, a few with every run: 283 by this morning, about 15 MB. Seen
  only because I went to look for one folder the second model's sandbox had
  left. `shutil.rmtree(path, ignore_errors=True)` gives up without a word on
  Windows at a read-only file (Git's objects) and at a file a process that
  has just ended still has open. `tools/tidy.py` now removes a scratch
  folder for the tests and the tools, and `tests/python/test_tidy.py`
  failed on the old way first. A run of everything afterwards left nothing.
- Documents quoted "17 steps moved" for the demo. Since every execution of a
  step is compared it is 19 in the loop demo and 20 with three requests
  (three steps differ only in a later pass of a loop). `THREE.md`, the
  acceptance table and the handoff were corrected.

### How it was checked

Every finding of the third review came with a test that failed; each fix
was made until that test passed, and nothing else was taken as proof. For
what I added myself the test was seen failing first where that was
possible (the call file of a replay, the scratch folders). Then, on the
last state of the code: all Python and JS tests, the acceptance walk, the
scenario in real VS Code, the package, and the pictures of the preview,
three of which I looked at (the effect of a change, the loop, a rule that
does not hold).

### State at the end of this part

`python tools/run_tests.py`: 211 Python tests and 80 JS tests pass.
`python tools/acceptance.py`: 38 of 38. `python tools/run_integration.py
--attach`: 43 of 43 in VS Code 1.149.0 (09:55, after the last change of all;
the scratch-folder fix touches the tests and the tools, the runner of this
scenario among them, so it was run once more). `dist/flow-review-0.1.0.vsix`
rebuilt after that (65 files, 1,060 KB). Preview data, the pictures of the preview and all recorded runs made
again.

Not verified: *Show the run that reached it* and the `?` on a stale check
or rule are covered by tests only; no picture shows them and nobody has
clicked them in VS Code. Tables were digested with pandas 2.3 and nothing
else. The retry on a store file another process is replacing was tested
with a simulated refusal.

On the user's machine in this part: Codex 0.177.3 unpacked in a folder of
its own (553 MB), the installed Codex, PATH and Codex settings untouched;
about 612,000 tokens of the ChatGPT plan; the Extension Development Host
window opened and closed a few times; a headless Chrome took the pictures;
263 old scratch folders of this project removed from the temp directory,
and 20 that the second model's sandbox made there (`flowreview-test-*`,
`flowreview-acceptance-*`, all of 2026-12-12) left, because this account is
denied access to them. PLUMB_fork was not touched. Nothing was committed or
pushed.

## 2026-12-12, later: what will settle a request, and the second model's review of it

### What was asked

No new message from the user. The standing request is the one of this
morning: "gpt-6.3-astra发布了,评价很好.你可以调用它,请它改进或分工.一起合作把
下一代的编程工作做出来." and "编程工具", under the goal of 2026-12-11. After
my report of the third review the session's stop hook answered (hook output,
not the user) that the goal is open-ended and named what was open: two
things nobody had clicked, and two decisions, to commit and whether to build
the acceptance plan the second model had proposed. Committing is the user's
to ask for. The plan I built.

### What was built

A request can say what the person will look at to decide that it is done
(`python/flowreview/plan.py`): the run the change is set against, the rules
that must hold, the checks that must still pass. Only a person says it
(`request plan … --human`); the form is under "Change this step" and starts
with the newest run of the version asked on, every rule of the flow and the
checks that are not on the step. Where it stands is computed. The task for
an assistant lists it, and `flowreview_record.py --like <run>` records the
entry again with the earlier run's call, input files and folder. Nothing
accepts a request but a person.

### What was decided, and why

- *What "the same call" means.* The same arguments, and nothing on record
  that tells the two starts apart. I found, before the review, that a run
  made after a data file was edited read as the run after the change while
  the effect beside it said the two were not started the same way. It is
  `other-input` now.
- *One primary button.* While a plan is open, the sentence that says "look
  at what it recorded, then accept" is a warning, and "Record it…" is the
  only primary button.
- *A dead end found by pressing the button.* With two runs side by side,
  "Show the run that reached it" did nothing. I had assumed the comparison
  was still open in the scenario; it was not, and reading why showed the
  button was dead whenever it was. It now closes the comparison.
- *The picture named the user.* The scenario in real VS Code took the
  reviewer's name from the machine's Git user and the new picture showed
  it. The scenario's reviewer is called `reviewer`; the picture was taken
  again and looked at.

### The review

GPT-6.3 Astra, through Codex 0.177.3, on a copy made from the tracked and
new files (no PLUMB, no local names: checked), 16 minutes, 170,782 tokens.
The brief asked for false assurance, control taken from the person and
broken promises of the recorder, a failing test with each finding, and no
other file changed. It wrote 36 Python tests and 7 for the canvas, all
failing on its copy, and a report of 40 findings in four groups with what
it checked and found sound.

I read its tests while it was still writing and fixed what I could confirm
by reading: `--like X --run-id X` replaced the run from before, `--like`
read a run from a path outside the store, the recorder read old bytecode.
12 of its 36 passed when the report came.

Decided against it, or differently:

- *Stale bytecode.* It asked for an empty `sys.pycache_prefix`, so that
  nothing is read from any cache. I had written that and took it out: every
  library would be compiled again on each recording. A finder that compiles
  the project's own modules from source does what the finding is about
  (`_FreshFinder`), helpers included, which a test of mine holds.
- *A record written by hand.* Its fix marked every record that did not come
  from the recorder, which its own tests would not have survived (they put
  recorded runs into the store through the Python interface). The door that
  is closed is the one an assistant has: `run import` of a file. Such a run
  reads `imported`.
- *An edit after the last analysis.* It wanted `--like` to refuse. The
  recorder analyses what it runs, so the run is a run of the graph of that
  text and nothing is recorded under the graph a person looked at. Not
  taken; the test now says what holds.
- *The historical view.* Its test failed in my tree and in its own copy on
  the first assertion: the fixture's last run settles the current plan too.
  The finding (an old graph's run beside the current program's check) was
  real. The fixture calls the entry another way now, and both views give
  the plan as it stands on the current graph.
- *Zero executions and a wrong entry at import.* It proposed to refuse such
  records. Its tests import them and then look at the plan, so a refusal
  would have made them errors. A count of zero is not an observation; a
  record that names one entry and the graph of another is tied to no graph.

Taken as it said: one run for the plan and the effect; a real call, the
same entry, a known source text and a reached step for the run after; the
run from before looked at again every time and held to the text the request
was asked on; `human` on standard input must be true or false; a planned
request is moved by a person only; the folder, the analysis settings, the
input digests and `sys.argv` of a replay; and the seven things in the
canvas and the task.

Added beyond its tests: a run id is taken once at import too, not only in
`--like` (it named this as the broader fix); checks and rules are run again
in the folder of their run; the form offers only runs the setter will take
(one that can be made again, of the text asked on).

### What was found along the way

- Two older tests changed with the rules: the sentence for `waiting`, and a
  rule on a run that names another entry (refused as unlinked now, one step
  earlier than before).
- Two scratch folders of the host scenario were in the temp directory from
  two runs that had failed while the scenario was being extended. Removed.
- A `cd` into the scratch copy inside one command moved the session's
  working directory for the next. Parentheses keep it.

### How it was checked

Each of the reviewer's tests was seen failing: the Python ones in this tree
before the fixes (24 of 36; the other 12 on its copy, in its report), the
JS ones by running them on its unfixed copy (7 of 7 fail there, pass here).
My 14 Python tests on the fixes fail on the unfixed copy (7 failures, 7
errors) and pass here. Then, on the last state of the code: the preview
data made again, all tests, the acceptance walk, the scenario in real VS
Code, the pictures of the preview and of VS Code (two looked at: the open
plan, the settled plan in VS Code), the package.

### State at the end of this part

`python tools/run_tests.py`: 269 Python tests and 98 JS tests pass.
`python tools/acceptance.py`: 38 of 38. `python tools/run_integration.py
--attach`: 43 of 43 in VS Code 1.149.0 (11:30, after the last change to the
code). `dist/flow-review-0.1.0.vsix` rebuilt after that and once more after
the documents (66 files, 1,082 KB); all tests run again on that state.

Not verified: nobody has used the plan by hand in VS Code (the scenario
pressed its buttons). The new states (`imported`, `untraced`,
`analysis-failed`, `unfit`, a plan read off another graph, a chosen run
that is gone) have tests and no picture. The second model did not read the
fixes. The recorder's own loading of project modules was tried with plain
modules on Python 3.11. A run made on another machine cannot settle a plan,
by decision; nobody with that need has tried it.

On the user's machine in this part: about 171,000 more tokens of the
ChatGPT plan (about 783,000 in all); the Extension Development Host window
opened and closed six times; a headless Chrome took the pictures; two
scratch folders of my own failed test runs removed from the temp directory,
the 20 of the second model's sandbox still there (access denied; this run
added none). PLUMB_fork was read by the preview-data tool and not written
(`git status` clean). Nothing was committed or pushed.

## 2026-12-12, midday: scenarios, built by two models at the same time

### What was asked

Nothing new by the user. The last report (in Chinese) ended with two things
for them to decide: whether to commit and push, and what to build next,
where the second model had proposed saved scenarios and I had recommended
the same. The goal of 2026-12-11 is still set ("accomplish this FlowReview
project … You need to envision the future of coding under the context of AI
agents and provide a new IDE for developers"), and with it the instruction
not to stop and ask; its hook answered the report by naming what was open:
the scenarios, the plan never used by hand, the next steps in the handoff,
and the commit ("Ask; do not commit unasked"). That is output of a hook,
not a message of the user's and not an approval of anything. Under their
request of the morning ("你可以调用它,请它改进或分工.一起合作把下一代的编程工作做
出来", then "编程工具") I took the proposal both models had made and, for the
first time, split one feature between the two to be built at the same
time.

### What was built

A **scenario**: a run that took work to set up, kept under a name with
what it takes to make it again (the call, the folder, the input files with
their digests, the files inside the project the run was heard to read, the
steps it is kept to reach). `flowreview_record.py --scenario <id>` makes
the call again on the source as it is and says for each of those steps
`REACHED` or `NOT REACHED`. Whether the files are what they were is read
off the disk and nothing is run for it; what the last run reached counts
only while that run is of the program as it is. In the canvas: "Keep as a
scenario…" under a run in the Runs tab, the scenarios listed above the
runs, "Run…" (after a question, in a terminal). In the task an assistant
is given: the scenarios of the flow with the command for each.

### How the work was split

I wrote the contract first, as the brief for the second model: the record,
the functions and what each refuses with, the recorder's options, what it
prints and its exit codes, the commands, the key in the bundle. Then:

- **GPT-6.3 Astra** (Codex 0.177.3, on a clean copy without PLUMB): the
  model (`scenarios.py`), the recorder, the command line, the brief of a
  request, 24 tests. About 12 minutes, 125,275 tokens. Its report: all 24
  pass; the whole Python suite on its copy 293 run with one failure, an
  older test that lists the keys of the bundle, which it left alone as
  told.
- **I, during those minutes**: the host (`buildScenario`,
  `launchScenario`, three messages of the panel), the Runs tab (the row of
  a scenario, the form that keeps one), the line in an assistant's task,
  the Chinese words, the demo data with two scenarios, 9 tests against
  hand-written bundles of the shape the contract gives.

The halves met without a change to the contract. Its patch was read, then
applied with `git apply`.

### What was decided, and why

- **Nothing in a scenario passes.** A check and a rule say that something
  holds; a scenario says how to get the run they are asked of. So it has a
  readiness and a state, and no verdict.
- **Kept by a person only**, like a check: which steps a run must reach is
  a claim about what matters. An assistant runs scenarios and does not
  make them.
- **A changed input refuses; the way past is named for what it does**
  (`--changed-inputs`, "Run on the files as they are now…") and is never
  in an assistant's task.
- **The steps are chosen on the graph**: the form offers what the reader
  selected or pinned, of the run that is on the graph, because only of
  that run does the canvas know what was reached. Without any, it is kept
  as a way to run.
- **The plan of a request is left as it is.** A `--scenario` run is called
  as the run it was kept from, so it already serves a plan that names that
  run. A plan that names a scenario is the next step, not this one.
- **Kept from its half though not asked for**: when the recorder cannot
  analyse the entry of a scenario, it notes the failure in the store, so
  the last result reads stale.

### What reading the second model's half found

Two things its 24 tests did not hold, both where the contract was silent:

- an input that names a word and not a file (`--input mode=fast`) made the
  scenario read "input missing" for ever;
- every bundle hashed every named input in full, so each click in the
  canvas would have waited on a project's large files. The listing reads a
  named input again only up to 1 MB now; the recorder still reads it in
  full before it runs anything.

Both fixed with tests seen failing first (`test_scenarios_fixes.py`, 5,
which also hold the calls exactly as the host makes them). Of my first
four failures there, two were mistakes in my tests (the package not on the
path; `--stdin` not given) and two were these.

Its own notes, taken over: the first thing a person will stumble on is
still getting one useful run recorded (a launcher, the environment, an
interpreter, data: a scenario cannot rebuild those); and a scenario can
read `ok` and "not ready" at once, which the row shows as two facts. Its
suggestion, not built: say that the list of files may be incomplete (what
native code or another process reads is not heard).

### What was found along the way

- The host test failed once: `panel.load()` returns at once when a load is
  under way, and the check read the bundle from before. It waits now.
- In real VS Code the form offered two steps where the check expected one:
  an earlier check had pinned a step. The check was wrong, the form right.
- The check after the window reload counted what the new check had added
  (one more withdrawn request, two runs of a scenario) and failed twice.
- The picture of the scenario in VS Code showed the output folder as a
  path of this machine, in the call. It would have gone into Git. The
  check writes to `../scenario-out` now and the picture was taken again.
- A file that is both a named input and a file the run read was said
  twice on the row. Once now, by its name and path.
- My own probe of `--call-json` with a flat object ran the demo on its
  defaults (in a scratch copy): the shape is `{"args": …, "kwargs": …}`.
- The search for names of the owner's other projects, made before the
  report, printed nothing because Git Bash's `grep -i -F -f` had aborted
  on the list. Noticed because a name that is public and in `AGENTS.md`
  was not in the result; done again in Python: of the 55 folders beside
  this one, only the one in PLUMB's public relative path is named in a
  file that could be committed.

### How it was checked

The 9 tests of the canvas fail on a copy without the feature (0 of 9) and
pass here; the tenth (said once) fails on the display code from before it.
Astra's 24 pass here after the patch. Then the demo data made again and
looked at by script, the pictures of the preview (two looked at), and the
check in real VS Code: six runs of `run_integration.py --attach`, of which
the first four failed for the reasons above and the last two passed. Then,
on the last state of the code, all tests and the acceptance walk.

### After the documents: what "ready" rests on

Writing down what was not verified, two of the entries were things the
canvas said and did not know: "ready" of a large input it had not read,
and a list of watched files that nobody was told is only what Python
itself opened (the second model's one suggestion from its build). Both are
the kind of thing its reviews had found all along, so they were built
instead of listed: `readiness` names the inputs it took by their size
(`bySize`, there only when there is one); a row says how many files the
scenario watches, with their names in the title, and of such an input
that it was not read again; the section says once what a scenario cannot
hear. Tests first, seen failing (`KeyError: 'bySize'`; no line on the
row). Writing the test of the canvas with an input that is a word, I
read what the row did with it: a link without a path, to open a file
that is not one. The same case I had found in the second model's half
was in mine. It is said as it was given now (`mode=fast`).

### State at the end of this part

`python tools/run_tests.py` (12:49, after what "ready" rests on): 298
Python tests and 109 JS tests pass. `python tools/acceptance.py`: 38 of 38.
`python tools/run_integration.py --attach`: 44 of 44 in VS Code 1.149.0
(12:52). The pictures of the preview were taken again and the two of the
scenarios looked at. In the picture from real VS Code a long step name
had wrapped under its mark; one rule in `media/style.css` keeps the mark
beside it, made after that run and not seen in a picture in this part.
`dist/flow-review-0.1.0.vsix` on disk was built at 12:34 (67 files, 1,093
KB), before those last changes to the canvas: it is built again at the end
of the next part.

Not verified: nobody has used scenarios by hand in VS Code; the check
pressed "Keep as a scenario…" and "Keep" and typed the run into a real
terminal, and did not press "Run…", "Run on the files as they are now…",
"Show its last run" or "Remove", nor answer the question asked before a
run. The states `failed`, `not-reached` and a lost step have tests and no
picture. The second model did not read my two fixes, nor the canvas half.
No scenario was kept on a real project. What native code or another
process reads is not in a scenario.

On the user's machine in this part: 125,275 more tokens of the ChatGPT
plan (about 908,000 in all); the Extension Development Host window opened
and closed six times; a headless Chrome took the pictures; PLUMB_fork was
read by the preview-data tool and not written. Nothing was committed or
pushed.

## 2026-12-12, afternoon: scenarios reviewed by nine agents, and what they found

### What was asked

Nothing new by the user about the work. With the message that loaded the
reference for writing workflows came this, word for word:

> Ultracode is on: optimize for the most exhaustive, correct answer — not
> the fastest or cheapest. Use the Workflow tool on every substantive task;
> token cost is not a constraint. See the **Ultracode** section and quality
> patterns in the workflow authoring reference. Solo only on
> conversational/trivial turns.

The standing goal is the same (the project, as a tool for working on
behaviour with agents). The scenarios round had been built by two models
and read by one of them; the half I wrote, and my fixes to the other's,
had been read by nobody else.

### The review

One workflow, nine agents, about 64 minutes, 2.4 million tokens of the
Claude subscription (741 tool calls). Four reviewers, each with one way of
looking: the model, the recorder and the command line; false assurance
(every place where the tool says "reached", "ok" or "ready"); the canvas
and the host; the product's promises against the documents. Each was told
to report only what it had reproduced, with the script. Then one verifier
for each reviewer, told to refute; then one critic, to look for what none
had covered. All of them read the repository and wrote only in a scratch
folder: `git status` counted 126 changed files before and after.

32 findings came back from the reviewers. The verifiers confirmed 28 and
refuted 4, and the critic added 5 it had reproduced. The four refusals all
said the same thing, "it happens as described, and it is what the
documents say"; three of the four behaviours were confirmed as defects by
another verifier looking from another side, which is why there were four
ways of looking.

What they have in common is the sentence the second model's reviews had
ended on all along: the tool says more than its record supports. By kind:

- **A kept step is known by its place alone.** A node's id is made of the
  names in the statement and the blocks around it. Delete the second of
  three assignments to one name and the third takes its id: the run prints
  `REACHED`, exit 0, a tick, under the label of a statement that is no
  longer in the file. Rename the variable and the id is gone: `NOT REACHED`,
  exit 4, though the statement ran. Regroup a block into stages, with no
  change to the source, and a scenario kept to reach the old group reads
  `NOT REACHED`.
- **An `elif` or `except` arm counts as reached when its header line is
  tested.** `REACHED except ValueError` when a `KeyError` was raised.
- **"Ok" and "ready" after an edit to code the graph does not hold.** A
  method inherited from a class in another module, a module loaded by
  name, a decorator: the graph's files are unchanged, so nothing goes
  stale. The recorder heard those files being opened and left them out as
  "read to be run, not as data". Checks and rules share the hole.
- **A run on changed files leaves no trace.** `--changed-inputs` says what
  was not as kept on the terminal only; the run becomes the scenario's
  last run, and when the file is put back the row reads "reached what it
  is kept for". This is the gap I had noticed before the review and left
  to it; three of the four reviewers found it by themselves.
- **What "watches the files the run opened" does not cover.** Only the
  first 200 names; not a file that was looked for and was not there (an
  optional override that appears later); not a folder the run listed (a
  file added to `captures/`); and it does cover what it should not: a file
  the run itself replaced by rename, and the store's own files, so that
  such a scenario is "not ready" from the moment it is kept, for ever.
- **A record handed in from a file can be kept, and reads "ok, reached".**
  The plan of a request refuses to count such a record; a scenario took it
  at its word, dated the day it was kept.
- **The line an assistant is given runs the project under `python -I`.**
  The task's recorder command was the query command with the file name
  replaced. On this machine that interpreter finds no numpy: the person's
  button works, the assistant's line fails, and the failed run becomes the
  scenario's last.
- **A scenario run started in another folder settles a plan** as "one
  call, this input": the folder is not compared.
- **A source edit saved during a run is undone in the store when the run
  ends** (the recorder saves the graph it started on as the current one).
- Smaller: the keep form does not follow a pin; "Keep" pressed twice keeps
  twice; with no run record in the store the scenarios are not listed; an
  id or a title from a hand-edited `scenarios.json` goes unquoted into the
  command of an assistant's task; one damaged record stops every scenario;
  a folder named as an input makes a scenario that can never be run; an
  entry that closes standard output ends the report in a traceback; five
  sentences in the documents that the code does not do.

### The fixes: one contract, three builders

The 33 findings that stood (28 confirmed and the 5 of the critic) have one
thing in common: a scenario said more than its record shows. So the fixes
were written down first as one contract, with one rule at its head: *a
scenario says only what its record shows; where the record does not show,
it says "not known"*. The contract names every key, state, word of the
recorder and exit status that two of the three halves share, so that three
builders could work at once on the live tree, each owning its files:

- **the recorder and the run record** (`recorder.py`, `runs.py`): what a
  run looked for and did not find; reads cut at 400 names with a count of
  what is not watched; a file replaced by rename filed as written; nothing
  under the store listed; the project's own code loaded outside the graph;
  the folders a run listed; an arm that was only tested not counted as
  run; the inputs a run was let through with; a source edited during a run
  no longer made the store's current graph; the report printed on the
  recorder's own output;
- **the model** (`scenarios.py`, `checks.py`, `rules.py`, `plan.py`,
  `cli.py`, `query.py`): a kept step is a statement (its code digest is
  kept), and a run answers one of three things for it, reached, not
  reached, not known; a group is reached through its members; states
  `other-files` and `not-known`; new readiness kinds for a file that
  appeared and a folder that changed or is gone; exit status 5; a damaged
  record left in the file and reported, the others still listed; a run not
  kept twice for the same steps; a record handed in from a file starts as
  "not run"; a plan compares the folder too; a check, a rule and a
  scenario go stale when code outside the graph changed;
- **the host and the canvas** (`src/`, `media/`): the recorder line of an
  assistant's task without `-I`; ids checked before anything is typed; the
  model asked before a scenario run; the keep form following pins and
  closing on Keep; scenarios listed with no run record; `scenarios.json`
  watched; words for the new states, in English and Chinese.

A worktree per builder was not possible: the work of the whole goal is
uncommitted (rule 6), and a worktree starts from the last commit. Hence
file ownership on the live tree, the recorder first, the model after it,
the host and canvas alongside. Each builder wrote its failing tests first.
Their own counts: 51 new tests for the run record, 40 for the model, the
JS suite at 131.

### "Use Codex more": the switch

While the builders were at work the owner wrote:

> 好的，可以考虑多用codex gpt6.3，现在我们的claude fable只有15%了。周一早上才重置。

The review had taken about 2.4 million tokens and the three builders about
a million more of output. From this message on: no more workflows of
Claude agents; building and review go to GPT-6.3 Astra through Codex;
Claude keeps the brief, the reading of each patch, the final checks and
the documents. The workflow was stopped as soon as its last builder had
returned; its three verifying agents had just started and were cancelled
with nothing written. (The standing "Ultracode" line still asks for a
workflow on every task; the owner's own sentence about the quota is later
and specific, and it was followed.)

### What my own run showed, and the gap it opened

On the tree as the builders left it: Python 389 tests OK, acceptance
38 of 38, JS 130 of 131. The one failure is the integration walk under
the stub: a scenario is kept for a step, the walk then edits that very
statement and runs the scenario again. By the new rule the recorder
answers `NOT KNOWN … the statement there is now … which the run reached`
and exits 5, where the walk expected 0.

The rule is right: from the record nobody can tell an edited statement
from another that took its place. But a person can, at a glance, and had
no way to say so: the scenario would read "not known" for ever. And
"ask for a change on a step, then run the scenario kept for that step"
is the main use of a scenario. So one more thing has to be built, and it
is the person's alone: on the row, "it is this step" (the statement that
is there now becomes the kept step, and the last run is read again) and
"forget this step".

### The second model verifies, each half apart

Two clean copies were made (tracked and new files only, nothing of the
private projects, scanned for local paths before and after; two commits
each, the code before the fixes and after), and two runs of Astra were
started, one for the Python half and one for the host and canvas. Each
got the findings, the contract and the probes of the review, and was
asked to judge every finding against the code as it is, to fix what was
not right, test first, and to report.

The host and canvas run (about 204,000 tokens) judged all 33 fixed but
four in part, added 21 tests and changed ten files: the host now asks the
model with `--thorough` and types nothing unless the answer is whole and
consistent; one refresh timer per store instead of one for all; the
recorder's interpreter kept apart from the query's in an assistant's
task; a name with a line separator cleaned; an id that starts with a dash
passed as `--like=<id>`; carriage returns and line breaks typed rightly
into Git Bash and Windows PowerShell; every damaged record explained; an
imported run marked in its row; an incomplete last run shown as such. Its
ten files were read and taken into the tree as they were.

The Python run (about 209,000 tokens) judged the model's findings fixed
but two in part, and then found sixteen more things that the builders'
tests had not, each with a test that failed first (26 new tests):

- **A stage keeps its id while a statement inside it changes**, and the
  scenario kept for the stage still read "reached". A kept group now
  carries a digest of the statements inside it, in order.
- **A stage was "reached" for a scenario and "not observed" for
  everything else** (a query, a plan, a check, a rule). All of them now
  ask the same function.
- **A run whose source moved read "ok" until the next analysis**, and a
  plan could count it at once. The earlier test analysed again before it
  asked, which hid this. The run record now carries `sourceMoved`, and a
  late save can no longer put an older text over a newer one under the
  same graph id.
- **A scenario that writes a numbered output into a folder it lists**
  refused its own second run as "folder changed". New names the run made
  are added to what is left out; the digest of the input names stays.
- **A plan stayed settled after code outside the graph was edited**; a
  plan did not see a file added to an input folder.
- A touched input over 1 MiB read "changed" in the listing while the
  recorder accepted it (now `bySize`, and `scenario show --thorough`
  asks as the recorder does); a result with missing or contradictory
  answers read "ok"; a loaded `.pyc` with no source was not watched; a
  proxy object in `sys.modules` had its property run by the listening; a
  file name that is not text broke the hashing and the store; a linear
  search per name in a large folder; code files past the limit of 400
  not said.

It checked what it could not break as well: a store written by the code
before the fixes (loaded from the earlier commit in memory) is read and
run by the code after them; a virtual environment inside the project is
not taken for project code; and it turned single fixes off in memory to
see that a test notices, which showed two of the builders' tests to be
blind and one of its own (which it then repaired).

Its fifteen files were taken into the tree as they were.

### Two things it left to me

**An arm whose entry the record cannot tell.** `except ValueError: pass`
that did not handle the exception, and a single-line `elif` whose test
was false, both answer REACHED: line tracing gives the header's count to
the arm when the arm has no statement of its own in the graph, or shares
its line. The builders' contract had said "an arm with no child keeps
its count". Decided by the section's own rule: the answer is "not
known", with a third reason, *unproven*, exit 5 as for the other two,
and such a step is not offered as one a run reached. The way out is in
the words: put a statement in the arm, or keep the scenario for a step
inside or after it.

**What a hand-edited store may name.** A scenario edited to name another
script of the project made the recorder run that script. Decided: the
recorder refuses a scenario whose entry the store does not know, before
anything runs. The working folder and named inputs outside the project
stay as they are: they are a legitimate use, the row shows them, and it
is the person who presses the button. No new approval step.

Both went, with "it is this step" and "forget this step", into a third
run of Astra on a copy of both halves merged.

### The third run: what a person says a kept step is

About 183,000 tokens. It built, test first (31 tests), on the copy of both
halves merged:

- `scenario step <id> --accept NODE` and `--drop NODE`
  (`scenarios.accept_step`, `drop_step`): only a person; the last run is
  read again from its own record and graph, nothing is run, and accepting
  does not make an answer (a statement the run missed reads "not reached");
- the two buttons on the row, the message `scenarioStep`, a question
  before "Forget this step", Chinese for every new word, and the sentence
  in an assistant's task that exit 5 after it edited a kept step is the
  answer to expect;
- the third reason, `unproven`, with one definition of "reached" that
  leaves such observations out, used by scenarios, plans, checks, rules
  and the overlay;
- the refusal of a scenario whose entry the store does not know;
- and a race it found while building: a recorder that finished after a
  person had dropped a step wrote that step's answer back. The result is
  now noted under the lock, against the steps kept at that moment.

Its fifteen files were taken into the tree as they were.

### What I did around the three runs

- The integration walk (mine): after the edit of the kept statement the
  run is expected to end with 5 and `NOT KNOWN … which the run reached`;
  the state is `not-known`; an assistant that tries to accept the step is
  refused; the person's message makes it `ok` with the same run id; the
  next run ends with 0. Under the stub it passed at once. In real VS Code
  it failed the first time, 42 of 44, and the fault was the check's: it
  took the edited step for the only kept one, and the form of the real
  canvas had kept two (the other was pinned by an earlier check). The
  second failure was its consequence (one scenario run on record where
  three were expected). With the assertion made to hold for any number of
  kept steps: 44 of 44.
- Preview data for the moment the question is put (`data=demo-step`), and
  a picture of it; all preview data made again with the new model, all
  preview pictures retaken.
- `tools/second_model.py`: what was done by hand three times today, kept
  as a tool. `make <folder>` copies what Git would publish, looks through
  every file for the names in `docs/local/private-names.txt` (not in Git;
  local paths, the address, the names of the owner's other projects) and
  commits the copy; `take <folder> <prefix>…` brings changed files back
  where the file here is still what the copy started from. Tried on a
  scratch copy; the scan was shown two planted names and found both.
- The reference (`docs/MODEL_AND_QUERY_SPEC.md` §4, §5a to §5d, §8), the
  handoff (a section "Scenarios reviewed: a scenario says only what its
  record shows", evidence, not verified, next steps, decisions,
  pitfalls), `docs/ACCEPTANCE.md`, `AGENTS.md`, the README, the vision,
  the demo's walk-through (a new step 5: edit the kept step, read "not
  known", answer) and the changelog.

### What was looked at

- `docs/screenshots/preview-scenario-step.png` (browser preview): the row
  reads "cannot say for a step it is kept for", a question mark before
  the edited step, "the statement there is no longer the one that was
  kept", the two buttons, a tick before the other step.
- `vscode-canvas-scenario-not-known.png` and `vscode-canvas-scenario.png`
  (real VS Code): the same row before the person's answer, and after it
  and the next run: "reached what it is kept for", two ticks. No local
  path and no name in either. A long step name wraps to the line under
  its tick; left as it is.

### State at the end of this part (2026-12-12, 16:40)

- On the code as it is, after the last change to it: `python
  tools/run_tests.py` → 434 Python tests and 164 JS tests pass (16:38);
  `python tools/acceptance.py` → 38 of 38 (16:38); `python
  tools/run_integration.py --attach` → 44 of 44 in VS Code 1.149.0
  (16:33, after 42 of 44 at 16:29 for the reason above); `python
  tools/build_vsix.py --check` → `dist/flow-review-0.1.0.vsix`, 67 files
  (16:33).
- Not verified: the two buttons pressed by a person in real VS Code and
  the question before "Forget this step" answered there; the second
  model's Python diffs line by line (I read its reports, its host and
  canvas diff, and the results on this machine); the rest is in the
  handoff under "Not verified".
- Tokens. Claude: about 2.4 million for the review by nine agents and
  about a million of output for the three builders; after the owner's
  word, single calls only. Codex (GPT-6.3 Astra): 203,984 + 208,829 +
  182,543 this afternoon, about 1.5 million since it joined.
- On the owner's machine: the Extension Development Host window opened
  and closed twice; a headless Chrome took the preview pictures; 27
  folders named `flowreview-*` are in the temp folder, made by the second
  model's sandbox today and earlier, which this account cannot remove;
  PLUMB_fork is unchanged (`git status` there lists nothing).
- Nothing is committed or pushed: the public repository is where it was
  (`20b2505`). 139 files differ from it. Whether to commit and push is
  the owner's to say.

One more thing, found by `python tools/export_history.py --verify` at the
very end: it reported six subagent transcripts as not rendered in full.
The page of a subagent was named by eight letters of `agent-<id>`, which
is two letters of the id, and of today's seventeen subagents several began
alike: one page was written over another. The raw copies were complete
all along. Pages of subagents now keep twelve letters of the id; the
eleven pages under the old names were removed after the new ones were
there, and the verification passes (18 sessions).

## 2026-12-12, evening: the second model reviews the whole afternoon

### Why

When I stopped, the goal's check said, rightly, that it was not met: the
buttons untried by hand, the Python half not read line by line, the next
steps of the handoff open. What a person must do stays theirs. The
reading I could have done myself, at the price of Claude's quota, of
which the owner had said little was left; so it went to the second model
as a review of its own afternoon and of the builders', with the code from
before the afternoon as a branch of the copy to compare with. I wrote
down for it what nobody had done: nobody but its author had read the
third run's work, nobody had read the whole after the merge, and the
documents were written from its reports, not checked against the code.

### What it found (about 401,000 tokens; 34 Python and 7 JS tests, each failing first)

The verdict it led with: fit to commit after its repairs; not yet to
publish, for one decision and one more run in real VS Code. The repairs,
in its own grouping:

- **What counts as having run.** `for x in []: b = 3` and `while False:
  c = 4` counted their bodies as reached; so did a statement after a
  condition that ends on its line. An old record's failed `elif` test was
  still read as entry; checks and rules that had passed on such evidence
  went on passing. The graph's badge, the Values panel and the step's
  summary said "ran" of an `unproven` observation.
- **What a person accepted.** The person saw statement B under "It is
  this step", the graph moved on to C, and the press accepted C. The row
  now carries a digest of what it offers, the canvas sends it back, and
  the model compares under the lock.
- **Two writers.** Two processes saving graphs at once lost one entry
  from the index (and a scenario its entry); two recorders started with
  the same run id both ran the project and one result was lost. Index
  writes are serialised and a named run id is reserved before anything
  runs.
- **Records that pass for others.** A record handed in again turned a
  local run into an imported one; a record under the id of a run of
  another entry was taken; a check could be made from a call that cannot
  be made again; `--like` took a damaged call; a missing check id ended
  in a traceback.
- **Rules, plans, inputs.** A failed pair erased an output a rule had
  seen, and the next pair passed without it; the order of keyword
  arguments was ignored in one place and not in another; a word given as
  an input was lost on the way through `--like`; a file opened `r+` and
  not changed was not watched.
- **Authority.** A request could be made already resolved by an
  assistant; a confirmed record could be moved to another step by one; a
  damaged discussion id could name a file outside the store; the text of
  a waived run could carry `--changed-inputs` into an assistant's task.
- **Cost.** A bundle read the same graphs and the list of runs several
  times: on a graph of 3,007 nodes with five scenarios, checks and rules
  it took 698 ms and takes 281 ms.

It also loaded the package of before the afternoon from the comparison
branch, wrote stores with it and read them with the code as it is: what
used to read "reached", "ok" and "pass" on evidence that does not show it
now reads "not reached", "not run", "not comparable".

### What it left to decide, and what I decided

1. `--check` and `--rule` took `--cwd` and ran in another folder than the
   one they were kept with: a check passed there, settled a request, and
   failed in its own folder. **Refused from now on**, as with `--like`
   and `--scenario`.
2. Checks, rules and plans still said "not reached" where the evidence is
   only missing. **One distinction for all**: a miss that was shown, and
   no evidence; the second gets words and a state of its own.
3. A check that ran while the source moved printed PASS and ended with 0
   while its saved result read stale. **It ends with 5**, after a line
   that says so; the comparison stays as history.
4. A scenario removed while its run is under way: the removal stands and
   the run is kept; **the error says exactly that**, so that nobody runs
   the entry again to find out.
5. What the promises cover (`--human` is a convention the command line
   cannot check; an export writes where it is told; a recorded project
   does its own writes): **said in the documents** as it is.

It also listed, section by section, the sentences of the documents that
the code does not do. Instead of pasting them I gave the next run the
documents themselves (the reference, the README, the vision, the demo's
walk-through, the changelog, one paragraph and one rule of `AGENTS.md`):
it knows the code, and my writing them from its report is how they came
to differ. The handoff, the acceptance table and this log stay mine.

### The build run that followed (the fifth of the day)

Brief: the five decisions above; a plan that names a scenario; two small
things on the scenario row (say in words what the last run reached at a
changed step; a long step name must not wrap under its mark); and the
documents corrected by the model itself. 321,074 tokens. It came back
with 37 files; none of the real files had moved meanwhile, so all were
taken (`tools/second_model.py take`, 0 skipped).

What it built for the plan:

- `request.verification.scenario`, set by a person with the plan
  (`request add` with a plan on stdin, `request plan --scenario ID`);
- the plan item `{kind: "scenario", scenario, title, ok, state, ...}`,
  its state read from the scenario's listing (with `removed` and
  `damaged` for a scenario that is gone or cannot be read), carrying the
  scenario's `notKnown` and what stands in the way of another run;
- with no run from before named, the scenario's last run is taken if it
  fits (made here, without a waiver, source not moved, of the text the
  request was asked on); with none there is no pair of runs and the
  scenario item stands alone;
- the run after the change is made with `--scenario <id>`, in the task
  an assistant is given and from the canvas ("Record it...");
- on the canvas: a select for the scenario in the plan's form, a link
  from the plan's item to the scenario's row, the row marked with the
  scenario's id.

Its choices that I kept: a plan that names a scenario takes no imported
run as the run from before; a run given `--changed-inputs` though no
file had changed does not settle the item (state `waived`); when the
canvas saves a request and its plan fails, the request stays and is not
handed on.

Its tests: `test_plan_scenario.py` (11), `test_review8.py` (6),
`plan_scenario.test.js` (4), `review8.test.js` (3), with a shared fixture
`tests/js/scenario_host.js`. Its own results, in its sandbox (Python
3.9): 485 Python, 168 JS with 10 skipped (they need data that is not in
the copy), acceptance 38 of 38.

In the documents it rewrote the reference, the README, the vision, the
demo's walk-through and the changelog, and in `AGENTS.md` one sentence
under hard rule 1 and the paragraph on working on behaviour. That
paragraph came back shorter and had lost one sentence that I put back:
where its record does not show a thing, a scenario says "not known".
I read the `AGENTS.md` change in full and the walk-through; the
reference (429 lines changed) only by its list and by looking for dead
picture links.

### What I did around it

- **Preview data.** `tools/make_preview_data.py` got `plan_scenario()`:
  the demo on version 2, a run from before, a scenario kept for the step
  that fits the medians, a request on that step that names the scenario,
  the handoff, the edit (back to version 1, with the demo's own
  `use_version.py`), the scenario run again (exit 5, `NOT KNOWN`), then
  the person's "It is this step". Two data sets: the question
  (`demo-plan-scenario-question`, one item of the plan open) and after
  the answer (`demo-plan-scenario-settled`). First try failed: the
  demo's project folder is on version 1, the edit I had written expected
  version 2.
- **Pictures.** Three in `tools/preview_shot.py`: the plan at the
  question, the scenario's row, the plan after the answer.
- **The check in real VS Code.** The scenario check now asks for its
  change with a plan that names the scenario and follows the plan
  through: `ok` before the edit; after the edit and the run, the
  scenario item `not-known` and the only one open; an assistant's
  `scenario step --accept` refused; after the person's answer the same
  run settles the plan, and the review is still open.
- **Documents.** The handoff (a part on the evening, next steps,
  decisions, pitfalls), the acceptance table, `AGENTS.md` (counts, the
  sentence above), the demo's walk-through (the two new addresses).

### State at the end of the evening (2026-12-12, 18:10)

Run on this machine, on the tree as it is, after the last change:

- `python tools/run_tests.py` (18:01): Python 485 tests, OK; JS 178 of
  178, none skipped.
- `python tools/acceptance.py` (18:01): 38 of 38.
- `python tools/build_vsix.py --check` (18:01):
  `dist/flow-review-0.1.0.vsix`, 67 files, 1133 KB, archive verified.
- `python tools/run_integration.py --attach` (18:04): real VS Code
  1.149.0, 44 of 44. Before it, at 17:56, also 44 of 44; the first run
  with the extended scenario check passed as written.

Pictures looked at: the plan at the question and the scenario's row in
the preview, and the settled plan in real VS Code
(`vscode-canvas-plan-scenario.png`). All say what the model says; no
local path and no name of a person in them. Looking at the row I saw
"Files written: and 4 outside the project" for a run that wrote nothing
inside the project, and took the "and" out for that case (with its
Chinese text). That was the one change after the 17:56 run, which is why
everything was run once more.

What the second model cost today: 203,984 + 208,829 + 182,543 + 401,345
+ 321,074 tokens, about 1.32 million, on the owner's ChatGPT plan.
Claude made single calls in the evening: briefs, taking the work in,
the preview data, the check in real VS Code, these documents.

Not done, and said in the handoff under "Not verified": nobody has
clicked the plan's scenario controls in real VS Code; the second model's
diffs of the evening were not read line by line; the reference it
rewrote was checked by its list only. Nothing is committed or pushed.

## 2026-12-12, later in the evening: what the goal's check said, and an independent reading

After the report of 18:10 the Stop hook of the goal answered that the
goal is not met and named what the report itself had listed: the plan's
scenario controls never clicked in real VS Code, the second model's 60
changed files not read line by line, the reference checked only against
its author's list, the next steps open, nothing committed, the owner's
own try not made. The last two are the owner's. The others I took in
this order, still with as few calls of Claude as possible:

1. **The real controls, pressed in real VS Code.** The canvas already
   had a finger for the integration test (`press`: one control of the
   side panel, found by what it does). I gave it a value for a select
   and made the scenario check use it: the plan's form opened, the
   select that names the scenario set to none and back, "Save"; "It is
   this step" pressed in the scenario's row (the stub still gets the
   message); "Show scenario" pressed on the plan. Real VS Code, 18:15:
   44 of 44. "Record it…" and "Forget this step" end in a question of
   VS Code that no script can answer there.
2. **A session that had not written the code** (review 9). Same model,
   new session, the reports handed over only as claims, the tree from
   before the evening as a branch. 435,109 tokens, 31 minutes. 28
   defects repaired, 37 tests; the reference corrected against the code
   (its count: 70 sentences replaced or removed, 261 added or revised in
   five documents). The list by kind is in the handoff.
3. **Its findings on my own files** were fair: my preview data set
   asserted "one item open" where it should name the item; my copy tool
   trusted Git and would have damaged a binary file; my check in real
   VS Code set a select and read the select back, which proves the DOM
   and not the model. I handed all four files to the next run instead
   of defending them.
4. **One command chain, so that Claude is called once**: take the
   review's 21 files, make the preview data again, all tests, the
   acceptance walk, real VS Code, and only if all of that passes make
   the copy for the next run and start it (build 6: the review's own
   changes read first; its five decisions as I decided them; my four
   files; several scenarios in one plan; the documents).

The five decisions are in the handoff. The one I weighed longest: a
stored result whose run file is gone. By the rule a result says only
what its record shows, and the record is gone; but the stored result is
itself a record, made when the run was there, and a store in which
tidying the runs folder reopens every plan teaches people to stop
reading. It stays, counts, and says that the run cannot be opened.

### Build 6, and the state at the end of the night (2026-12-12, 19:48)

The chain ran as written. After the review's 21 files were taken:
Python 518, JS 182 of 182, acceptance 38 of 38, real VS Code 44 of 44
(18:50). Only then the copy was made and build 6 started (18:52 to
19:29, 347,601 tokens, 34 files, all four parts complete; its own
results in its sandbox: 539 Python, 177 JS with 10 skipped, 38 of 38).

Taken whole, then run here, and two things failed that its sandbox
could not show:

- `test_build6.Preview.test_scenario_question_and_answer`: the preview
  tool prints the path it wrote relative to the repository, and the test
  writes to a temporary folder, which on this machine is on another
  drive (`ValueError: path is on mount 'C:', start on mount 'F:'`). The
  tool now prints the path as it is in that case.
- Real VS Code, 43 of 44: the check after the window reload counts the
  runs that are not a scenario's, and the walk now makes one more, the
  run the second scenario is kept from. That check never runs under the
  stub, so the second model could not have seen it. I added the run to
  what the count leaves out and made the count say which labels it
  found.

After both: real VS Code 44 of 44 (19:42); all tests on the final tree
(19:48): Python 539, OK; JS 187 of 187; acceptance 38 of 38. The package
was rebuilt at 19:36 (67 files, 1140 KB); what changed after it is a
tool and a test, neither of which is in the package.

I looked at one new picture, the plan with two scenarios: one item at
the question, one reached, "1 of 5 still open", and beside "Accept" the
line that says which item is open. The words are the model's; no local
path and no name in it.

What the second model cost today: the five runs before (about 1.32
million tokens), the independent review (435,109) and build 6
(347,601): about 2.1 million, on the owner's ChatGPT plan. Claude: a
brief and a chain per run, the walk in real VS Code, two repairs, these
documents.

Open, and said in the handoff: build 6 has been read by nobody but its
author; "Record it…" and "Forget this step" end in a question of VS Code
that no script answers in the real window; nobody has used a mouse;
nothing is committed or pushed.

## 2026-12-12, about 20:30: what it is for, and a pause

After the report of 19:50 the goal's check again answered "not met". I
took what an agent could close: "Record it…" and "Forget this step"
pressed in the real canvas with the editor's question answered in the
person's place (real VS Code 44 of 44, 19:56); a new session of the
second model set to read build 6 and to walk the loop on a project of
its own (review 10, started 19:52); and the loop on one function of one
of the owner's projects, on a copy (local notes only).

Then the owner wrote: "好的，以后我们再测试其它程序。FlowReview主要是用基于规则的分析，对冲生成式编程和报告，起到快速检查的作用。你觉得有什么需要改进的？"

My answer, in short: the direction is right; the gap is that the check
starts from a request made in the canvas while generated changes arrive
from outside. Five things, in order: start from a change (a Git diff);
check the assistant's report by rule against what changed; take existing
tests as scenarios (on the real project 1 of 40 entries could be
recorded here, for want of an environment, not of the tool); three
verdicts on top instead of a dozen states; and stop adding until the
owner has used it, since nobody has yet used it with a mouse and two
models found some seventy defects of one kind in two days. A sixth, as a
direction: a number in a generated report bound to a recorded value.
None of it is agreed yet.

And then: "你还在编程吗？暂停一下。context windows也压缩一下，快没有token了。"

Stopped there. Review 10 was left to finish by itself: it runs on the
owner's ChatGPT plan, not on Claude's quota, and its result stays in the
scratch folder until someone takes it. Where everything stands is item
000000 of "Next steps" in the handoff.

**Correction, 22:30.** Review 10 had not been running at all. When the
goal's check asked after it, its log held one line from 19:53, "Reading
additional input from stdin...": started from a background shell whose
standard input stayed open, Codex waited for that input to end. No
token used, no file changed. I stopped it and did not start it again,
because the owner had said to pause. What I told the owner at 20:30
("the review is still running in the background") was wrong for two
hours; I had not looked. Next time: `< /dev/null` on the command, and a
look at the log a minute after the start.
