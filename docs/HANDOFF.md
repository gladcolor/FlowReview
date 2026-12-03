# Handoff — live status

_Last updated: 2026-12-03 (session 1: the network view, levels, the project overview, a real Codex run, the same thing at every scale, the whole project as one graph, bundled data flow; then published)._

Read `AGENTS.md` first (it is short). This file is the current state. For what
was asked and how the work went, read
`docs/history/2026-11-25-session-1-log.md` (it ends with the part of
2026-11-26). The architecture and data contracts
are in `docs/superpowers/plans/2026-11-25-flow-review-extension.md` and
`docs/MODEL_AND_QUERY_SPEC.md`.

## Where things stand

The first version described by `algorithm-flow-review-spec.md` is implemented
and has been run inside real VS Code: analyzer, store, baseline diff, run
records, run comparison, review records, comparison plans, AI context and
references, the query CLI, the optional recorder, the extension host, the
canvas, the demo, the VSIX.

After seeing each result the user steered further, message by message (all quoted
in the session log). What they led to (details under "The canvas" below):

- **bundled data flow** (2026-11-27, the latest): "可不可以自动排版？现在有些箭头看上去很
  密，不好理解" (can it lay itself out? some arrows look dense now and are hard
  to follow). The placing was automatic already; what was dense was the
  bundle of long edges beside the steps. Now what a step hands to the next row
  is an arrow, and everything kept for later goes along **one line** beside
  the steps of its container: see "Bundled data flow" under "The canvas";
- the **whole project as one graph** (2026-11-27): "把整个项目做成画布上
  的一张图" (make the whole project one graph on the canvas). A project graph
  whose root is the project and whose steps are its entries, each opening into
  its own flow: see "The same thing at every scale" below;
- a **project overview** (2026-11-26, evening). The user installed
  the extension, got the wrong flow on the first try (a script's top-level
  assignments instead of the function they meant) and asked: "那不能让程序自动扫描？
  我觉得可以配合claude code cli 或codex cli" (can the program not scan by itself?
  it could work with the Claude Code or Codex CLI), then: "应该有一个简洁的界面，用来
  和用户进行交互，告诉用户软件的入口，出口，功能，行为等等" (there should be a
  concise interface that tells the user the software's entries, exits,
  functions, behaviour and so on). So: one page per project, found by a scan,
  with the entries one click from their flows; and a way to hand a task to a
  command-line assistant in a terminal;
- **levels** (2026-11-26, the latest). The network view of PLUMB was still
  "有点乱" (a bit messy); the user asked for "一个按需（自动或人工）的多级graph"
  (a multi-level graph on demand, automatic or by hand), "或者你思考、测试一下更好
  的交互" (or think about and test a better interaction). So: a long function
  now opens as a handful of **stages**; a stage, loop, branch or call opens in
  place or, with a double-click, becomes the graph on screen with the way back
  above it; stages come from the code's own paragraphs, from an assistant
  through the command line, or from the person at the canvas, who can group,
  name and dissolve them;
- a **network view** (2026-11-26, now the default). The user compared the
  graph with researchArchitect.ai, their own tool, where a Cytoscape canvas
  spreads the nodes out and lets them be dragged: "节点可以自由一点，现在是硬挤成
  一列" (let the nodes be freer; now they are squeezed into one column). So:
  cards are placed by what they are connected to instead of on one axis, a
  long flow is set in columns instead of one tower, and any card can be
  dragged to another place;
- a **graph view** instead of the nested "vertical sheet" (2026-11-25; it is
  now the "Rows" view, the outline is the third), without a background grid;
- **recorded values, "slightly like Jupyter"**: pin a step and what a run
  recorded for it is shown. First built under the cards; the user then asked
  for "another panel to keep the graph clear", so values now live in a
  **Values panel under the graph** (under the cards is an option);
- **images as values**: the recorder keeps small previews of image-like arrays
  and the Values panel shows them as pictures, A and B side by side during a
  comparison.

Everything below was re-run after the last code change.

| Area | Evidence (2026-11-26) |
|---|---|
| Python model and CLI | `python tools/run_tests.py python` → 100 tests pass (12 of them on stages, 6 on the scan, 6 on the project graph; 6, on image previews, need NumPy and are skipped without it) |
| Spec §8 chain at the model level | `python tools/acceptance.py` → 38 of 38 checks pass; both demo versions are really run |
| Canvas logic (levels, network, rows and outline layout, value panels), references, extension host against an API stub | `python tools/run_tests.py js` → 59 tests pass (10 on levels, the roll-up and the project graph, 11 on the network layout, 9 on bundled data flow) |
| A real assistant | Codex 0.171 alpha, three tasks on PLUMB_fork: 9 notes, 37 stages, 8 review records in `examples/plumb/store`; PLUMB_fork unchanged. Details under "What a real run of Codex showed" |
| **Real VS Code 1.147.0** | `python tools/run_integration.py --attach` → 35 of 35 checks pass (details below) |
| Bundled data flow | `tests/js/bus_layout.test.js` on the demo, the image example, PLUMB and PLUMB's project graph, each as it opens, at levels 2 and 3 and with everything opened twice, in both graph views: one line per container, right of its rows; no stretch of an edge along a line passes behind a card; what a step takes from the line arrives at one point under one name. Looked at in the browser preview (PLUMB at "Auto" and level 2, a stage opened in place, a step selected, the demo, the project graph). Pictures, taken by `python tools/preview_shot.py` with a headless Chrome: `docs/screenshots/plumb/preview-dataflow-all.png` (before) and `plumb/preview-dataflow-bundled.png` (after), `-bundled-selected.png`, `-all-level2.png` and `-bundled-level2.png`, `-bundled-demo.png`, `-bundled-zh-light.png` |
| The whole project as one graph | `docs/screenshots/plumb/preview-project-graph.jpg` and `-open.jpg` (browser preview): PLUMB_fork with its four entries and the group of small unused functions; `restore_capture` opened in place. Building it takes about 3.7 s |
| The project overview on PLUMB | `docs/screenshots/plumb/preview-overview-plumb.jpg` (browser preview, Chinese): entries, the assistant's notes with the AI mark, inputs. The scan of PLUMB_fork takes about 2.6 s |
| Levels at work on PLUMB | `docs/screenshots/preview-levels-*.png/jpg` (browser preview): the entry function as five named stages and a loop; a stage opened in place with one step selected; a stage, and a call inside it, as graphs of their own |
| What the canvas looks like in VS Code | `docs/screenshots/vscode-*.png` (network view, data flow bundled since 2026-11-27; the Values panel in the comparison picture), rendered by the webview itself during that run and looked at |
| The network view at work | `docs/screenshots/plumb/preview-network-plumb.jpg`: PLUMB's entry function with everything open, 49 cards in 3 columns (browser preview, before levels; it is what "Level 2" shows now, with fewer edges). Dragging was tried there with a real mouse |
| Pictures in the Values panel | `docs/screenshots/preview-values-panel.jpg`: the image example in the browser preview, two runs compared, network view. In VS Code itself the picture's path is checked (record → CLI → host → message), not its display |
| VSIX | `python tools/build_vsix.py --check`; `code --install-extension` into a throwaway `--extensions-dir` succeeds; the installed copy contains no test code |
| A real AI round trip | `examples/imputation-demo/ai-roundtrip/`: context, the assistant's answer, all 9 references resolved |
| PLUMB_fork | analyzed read-only: 71 functions, about 1,580 steps, about 1 s; its `git status` is clean and it has no `.flowreview` |
| Conversation history | `python tools/export_history.py --verify` → byte-identical raw copies, every message in full |

### What the real VS Code run covers

Inside an Extension Development Host window of the running VS Code:

- activation, command registration, the activity-bar container and its view;
- interpreter discovery; generate-from-cursor opening a canvas; the webview
  loading its scripts under its content security policy;
- the canvas as drawn in the network view: cards, the region of the open
  function, order links, data edges and the variable names on them, revision
  bars, stylesheet applied, no script errors;
- **the whole project as one graph**: the command builds it for the demo
  project and opens a second canvas; its root is the project, its one step the
  entry `main`, whose own graph version it names; the review record and the
  runs of the entry show on it; the real webview draws two cards and the link
  between them, without script errors;
- **the project overview**: the page is opened on the demo project; the scan
  puts `run_analysis.py::main` first, says it is already analyzed, and lists
  what is read and written; in the real webview the page shows one entry, five
  sections, eleven rows and six files, styled and without script errors; a note
  is added and removed through the page's messages; the entry's "open flow"
  message gives the canvas of that entry. The tree's first item is "Project
  overview". An assistant's task (for Claude Code, Codex and a custom command)
  is written outside the project and its command line is checked; no assistant
  is started;
- **levels**: two steps are grouped into a stage through the panel (the same
  message the side panel sends), and the stage arrives on the canvas folded and
  selected, in `stages.json` of the store, with the graph version unchanged; it
  is renamed and dissolved; an assistant's attempt to dissolve it from the
  command line is refused. In the webview, with synthetic events: a
  double-click goes into a call (the callee alone, two crumbs above it),
  Backspace comes back to exactly the cards there were, the level buttons give
  7 cards, then more, then "Auto" 7 again, and two selected steps bring up the
  "Group" offer and its name field;
- **moving a card** (synthetic pointer events on the real webview): it follows
  the pointer by exactly the distance dragged, nothing else moves, no edge is
  lost, the step is not selected by it, a press without movement is still a
  click, "Tidy up" appears and puts the card back;
- the Values panel: two pinned steps each get a cell showing what both compared
  runs recorded ("A and B differ", one median of 2.0 against 1.875), while
  their cards stay as they were; "on cards" moves the values under the card;
- a picture kept in a run record is fetched through the host and arrives as a
  PNG data URI; asking for one that does not exist is answered with an error;
- the view switch, network → outline → rows → network (same steps in each; a
  spine in the outline, the same edges and regions in the other two), the pin
  control and the `V` key;
- baseline confirmation; a source edit on disk picked up by the file watcher and
  shown as "implementation changed, behavior not yet verified";
- review records, AI context, reference resolution, opening a historical graph;
- references as document links, terminal links and `vscode://` links;
- run import and JSON export through the panel; run comparison marking the
  first difference;
- mouse and keyboard handlers, driven with synthetic events in the real webview:
  expand, select, ctrl-select, fold, wheel pan, ctrl+wheel zoom,
  background drag, Escape, fit, Enter and Space on a focused step, search,
  tabs, the data-flow and control-flow switches, the resize grip;
- **a real window reload**: the canvas comes back through the panel serializer
  with the same expanded view and tab, and the baseline, record and runs are
  still there.

## The project overview, and command-line assistants

Where to start when the project is not known yet. `Flow Review: Project
Overview (Scan This Project)`, the compass in the Flow Review view, or the
view's welcome text.

**The scan** (`python/flowreview/scan.py`, `overview` on the CLI;
`tests/python/test_scan.py`). Read-only, nothing is run, nothing is written
(no store is created). Two passes:

1. Every Python file is parsed and a call graph *by name* is built. A function
   is an entry candidate when no other function outside tests uses its name,
   when a script calls it at top level (`if __name__ == "__main__": main()`),
   or when `pyproject.toml` / `setup.cfg` declares it as a command. Candidates
   are ranked by how much of the project they reach. Private functions, tests,
   docs and examples are left out; a file whose top level does the work itself
   is listed as a script, a file of constants is not.
2. The first five are analyzed in full (not saved) and what their flows read,
   write, return, take from the environment and cannot resolve is collected.

Plus: command-line options (`add_argument`, `click.option` by literal name),
third-party libraries, the files with their sizes and docstrings, and a
paragraph on what the project says it is (README, else a package docstring,
else the first entry's module docstring).

**The page** (`src/overview.js`, `media/overview.js`, styles under "project
overview" in `media/style.css`; without VS Code: `tools/overview.html?data=plumb`).
Five sections after the title: where it starts (entries as cards, each one
click from its flow; small unused functions folded away), what it takes in
(arguments of the first entry, command-line options, files read), what it
produces (returns, files written), what changes its behaviour (environment
variables, defaults, calls decided at run time, libraries), what it is made of
(files). Long lists start with five rows. Every file and line is a link.

**Notes.** What a person or an assistant says in words is kept beside the
facts, never mixed in: `overview.json` in the store, one note per author,
section and subject, shown with the author's mark (the AI diamond or a
person's). `overview note --section about|entries|inputs|outputs|behavior|parts
[--subject KEY] --content T --author ai:NAME`; a person adds and removes notes
on the page. An assistant cannot remove a person's note.

**Assistants** (`src/assistant.js`; `Flow Review: Ask a Command-Line
Assistant…`, and "Ask an assistant to describe it" on the page). Three tasks:
describe the project (writes the notes above), name the stages of the flow on
the canvas and of the largest functions it calls (`stage set`), review a flow
(`review add`). The extension writes the task to `<store>/cache/` (the one
place every assistant can read, whatever its sandbox), asks in a modal dialog
that shows the exact command, then opens a terminal and types it. Flow Review
sends nothing anywhere itself. Everything the assistant stores goes through
the query CLI under `ai:claude` / `ai:codex` and shows as AI inference; the
canvas and the page reload when `stages.json` or `overview.json` change.

- **Codex** is started in the review store with its sandbox set to write only
  there: `codex --sandbox workspace-write --cd "<store>" "Read the task in
  '…' and carry it out."`. The project is then read-only for it.
- **Claude Code** is started in the project and asks before it writes:
  `claude "Read the task in '…' and carry it out."` (plus `--add-dir "<store>"`
  when the store is kept outside the project).
- `flowReview.assistantCommand` is the user's own command line (`{task}`,
  `{prompt}`).

**What a real run of Codex showed** (2026-11-26, at the user's request; Codex
0.171 alpha on Windows, non-interactive `codex exec` with the same options the
extension types). Four things had to be learnt from it:

1. `codex` on PATH was a helper copy (`~/.codex/.sandbox-bin/codex.exe`)
   without its `codex-code-mode-host.exe`; it could not run one command, and
   `codex update` could not update it ("could not detect the installation
   method"). A complete, newer Codex ships with the Codex app and with the
   ChatGPT extension for VS Code. `findCodex()` now picks a complete one when
   the one on PATH is not.
2. Inside Codex's sandbox the Microsoft Store Python cannot be started
   ("A specified logon session does not exist"), so the query command never
   ran. `plainPython()` now looks for an ordinary Python (conda, python.org)
   for a sandboxed assistant, and the dialog says so when there is none.
3. With the store as working root, writing a file into the project is refused
   ("Access to the path … is denied"), writing into the store works, source
   can be read. Checked in a throwaway project outside the temp folder:
   anything under `%TEMP%` stays writable, by Codex's own rule.
4. A task file outside the working root could not be relied on, hence the
   store's `cache/`.

Then the three tasks, first on a throwaway copy of the demo (five notes with
file and line, sources byte-identical afterwards), then on PLUMB_fork with the
store in `examples/plumb/store`:

| Task | Result | Time, tokens |
|---|---|---|
| describe | 9 notes in Chinese with source lines, signed `ai:codex` | 152 s, 71k |
| stages | 37 stages in 9 blocks of the 4 largest callees (`collect_band_samples`, `parse_rgb_meta`, `row_prior`, `measure`); the stages already named at the top were left alone, as the task says | 240 s, 62k |
| review | 8 review records (4 issues, 3 questions, 1 assumption) on the steps they concern, each citing lines and other nodes | 149 s, 73k |

`git status` inside PLUMB_fork lists nothing after the three runs. The
findings are an assistant's inferences from reading, none run or confirmed;
they are in the store for the user to take up or discard.

PLUMB's store now holds, side by side: six notes and five stage names by the
assistant of this session (`ai:claude`, written through the same CLI
commands), and Codex's nine notes, 37 stages and eight review records
(`ai:codex`).

## The same thing at every scale

The user pointed at their own concept for this: the **Fractal Research Graph**
(Ning 2026; the Agent-Hive paper). In it a graph is fractal: "a question opens
into sub-questions, claims, variables, datasets, models, and checks, each
itself a node that can be opened further", so "the same structure holds a
broad research program and a single tested detail"; its unit, the research
cell, binds a core idea to its scope, its evidence, its history and its next
actions; agents propose, a check and a person decide. How Flow Review follows
it (the wording here is the assistant's reading of the user's drafts in
`f:\tmp`, not the user's):

| Fractal Research Graph | In Flow Review |
|---|---|
| a node opens into a graph of the same kind | project → entry → stage → step; a call → another function, which opens the same way. Open in place, or go in; the line above the graph leads back up, and its first link is the project |
| core idea | a node's name and one line on what it does (docstring, comment, or a name given by a person or an assistant) |
| scope: where it holds | "Runs when": the branches and loops a step sits in; a stage's inputs; an entry's arguments and defaults |
| evidence, with its kind | source / observed run / AI inference / human-confirmed, the four marks |
| history | change against the baseline, the trail of a review record |
| next actions | "Inside this": what is still open in a node, rolled up from every level below it (calls decided at run time, changes not observed, records nobody confirmed, an assistant's findings) |
| agents propose typed updates, people review | `--author ai:…` proposals marked as inference; only a person confirms; an assistant cannot undo a person's stage or note |
| grow, split, merge, change, retire | group steps into a stage, nest stages, dissolve, rename; stages follow the code or are listed as detached |

Built for this (2026-11-26, last part of the day):

- **The project is the top level.** The line above the graph always starts
  with the project (its overview page), then the entry function, then whatever
  was gone into (`renderCrumbs` in `main.js`).
- **Roll-up** (`Model.rollup` in `view.js`). A closed stage, loop, branch or
  call carries a small dotted pill saying what waits inside it, through calls
  and all: `?2 ◇3` is two calls decided at run time and three findings of an
  assistant. The Step tab lists the same under "Inside this", each line a link
  to the first place. Names an assistant gave to stages are not counted: a
  name is not a finding.
- **Scope of a step**: "Runs when" under its title, the conditions and loops
  around it, outermost first, each a link.

**The whole project as one graph** (2026-11-27; `python/flowreview/projectgraph.py`,
`tests/python/test_projectgraph.py`). `Flow Review: Whole Project as One
Graph`, "Open as one graph" on the overview page, or the project link at the
start of the line above any graph. The entry key is `:project`.

- The scan finds the entries; each is analyzed as usual and the results are
  merged: a function reached from two entries is one function, one set of
  nodes. A root flow is added whose steps are the entries, each a call to its
  function, so everything the canvas does with a call works: open in place,
  go in, roll-up, levels. Small functions that merely nothing calls are put
  together in one closed group.
- At the top the steps are alternatives, not a sequence. The root (and that
  group) is `parallel` in the view: links go from the project to each entry,
  none from one entry to the next.
- Node ids are the same in every graph that holds a function. So a stage made
  anywhere shows everywhere; a review record on a step shows on every graph
  that has the step (`_reviews_on` in `query.py`); and a run recorded for one
  entry can be shown on the project graph, which knows the graph version each
  entry has on its own (`contains`).
- On PLUMB: 4 entries and a group of 10, 88 functions, 2,043 nodes, built in
  about 3.7 s. `restore_capture` opened in place shows its five stages and the
  loop inside the project's picture.

Not built: edges between entries (a script that starts another as a
subprocess, shared files); inputs and outputs as nodes of the project graph
(they are on the overview page); cell statuses beyond proposed / confirmed;
typed edges beyond data, order and call. The entry's own canvas and the
project canvas are two panels; an entry opened from the overview page still
gets its own.

## Levels: stages, what is open, and one part on its own

The answer to "a bit messy": show less at once, and let the reader go down.
Three things work together (`tests/js/levels.test.js`,
`tests/python/test_stages.py`).

**Stages** are groups of consecutive steps of one block (a function body, a
loop body, a branch arm), shown as one card that opens into its steps. They
are `group` nodes, the interpretation layer the spec asks for ("折叠分组", "AI 辅助
命名或分组属于解释层，要保留提取依据"): they change no node id, edge, digest or graph
version. Where they come from, in order of precedence per block:

1. *The reader* (`basis: manual`): select steps (ctrl-click; the two ends are
   enough), "Group…" in the toolbar or `G`, name it in the side panel. A stage
   and its neighbours can be grouped again, so stages nest. The Step tab of a
   stage renames it, says what it is for, dissolves it ("Ungroup") or gives the
   block back to the analyzer ("Automatic grouping").
2. *An assistant* (`basis: ai`), through the command line: `stage list` shows
   the blocks with their steps, `stage add` / `stage set` group them. Such a
   stage carries the AI mark until a person saves it as their own; an
   assistant cannot rename or dissolve a person's stage (`human-required`).
   The canvas reloads when `stages.json` changes.
3. *The analyzer* (`basis: comment-paragraph` or `paragraph`): a commented
   paragraph of two or more statements, as before, and now also the uncommented
   paragraphs (blank-line separated) of a block of ten or more statements,
   named after the project functions they call.

Human and assistant stages live in `<store>/stages.json` (`stages.py`), keyed
by the block's node id, each naming its first and last step by id. They are
laid over a snapshot whenever one is read (`Store.load_snapshot`), so the
canvas, the outline, `node`, `context` and the rest see the same levels. The
first edit of a block copies the analyzer's stages of that block into the
file, so nothing else changes. When code changes, a stage follows the ids; if
its ends are gone it keeps the members it still finds; if none is left it is
listed as detached (Overview tab, `stage list`) and kept in the file. Every
group node carries `reads` (what its steps take from outside it) and `writes`
(what they hand on), from the data edges that cross its border.

**What is open** (`media/view.js`). Each container or call is open or closed:
because the reader said so for that node (`ui.expanded` / `ui.collapsed`),
because a level was asked for (`ui.level`: everything down to depth n, calls
included; the toolbar's "Level 1 2 3 4"), or, by default ("Auto"), because it
fits: a container shows as many of its levels as stay under 24 cards
(`Model.fits`). So a short function is seen whole, PLUMB's entry function as
six cards, and an opened stage with its small branch already open. A call is
never opened by "Auto": a callee is another function. "+1" opens one more
level of everything on screen.

**One part on its own.** Double-click a stage, a loop, a branch or a call (or
`E`, or "Open as its own graph" in the Step tab): the view starts at that
node, for a call at the function it calls, and nothing around it is drawn.
Above the graph is the way back, every level a link ("restore_capture ›
Collect displacement samples › collect_band_samples"); Backspace goes up one.
A stage shown this way lists what it takes in on its card ("← und, files"),
because nothing around it says so any more. Search, references and "first
difference" leave this view by themselves when their target lies outside it.
`ui.focus` is the node, `ui.trail` the nodes entered on the way; neither
changes what is open in the whole graph.

**Edges follow the levels** (`dataLinks` in `media/graph.js`). A stage stands
for its steps: an edge between a step in an opened stage and anything outside
it is drawn to the stage, one edge for all of them, exactly the edges the
closed card had. Opening a stage therefore adds its inner edges and nothing
else. The exact step-to-step edges are drawn, in the highlight colours, for
the step that is selected, on top of the layout and without moving anything.
Selecting a stage marks what its steps take and hand on; a closed card that
holds an input or a consumer of the selection gets the blue or pink bar.
Loops and branches are not treated this way: an edge into a loop body still
goes to the step that reads the value.

A small network is now fitted up to 140% (an overview of six cards should be
readable from where one sits), and a graph that is still fitted stays fitted
when something is opened.

## The canvas: three views, and values on it

**Bundled data flow (the default since 2026-11-27; "Data flow: bundled").**
`graph.js`, the part headed "the line"; `tests/js/bus_layout.test.js`.

A function that keeps many values for later has many edges that skip rows.
Drawn one by one they made a bundle of near-parallel curves beside the steps
and a row of arrowheads on the cards at the end: six cards at the top of
PLUMB's `restore_capture` had fourteen edges, eight of them into the last two
cards. That is what the user called dense. Bundled:

- **To the next row: an arrow of its own**, named, as before.
- **Past a row: along the line.** Every container (function, stage, loop,
  branch, arm) has at most one line, on the right of its rows. A step that
  makes something used further down puts it on the line; a step that uses
  something made further up takes it off. One arrowhead per card for all of
  it, with the names of what is taken. Read downwards the line is what has
  been made so far: the names in scope.
- **Exact on request.** Each edge keeps its own path along the line, from its
  own source to its own target. Select a step and its edges are picked out,
  and the name at each card it reaches says what comes from that step only.
  A closed loop or branch now stands for its steps when selected, as a stage
  does (`standsForItsSteps` in `main.js`).
- **Straight stretches, rounded turns.** The last card of a row is reached and
  left sideways; the others through the space above and below their row,
  which is made taller for that. Nothing along a line passes behind a card
  (tested on every sample at four depths in both views).
- **Into and out of a region.** The line of the container around it comes in
  beside the region's own card and goes on as the region's line; what leaves
  the region goes out below its last row. Through the top and the bottom
  border when it comes from the row above or goes to the row below.
- **Where the line runs.** Right of the rows it passes, with room for the
  names. It steps out for a wider row and comes back in only when every row
  still to come is at least 120 px narrower (`railXs`): out, then in, not a
  step at every card.
- **No columns.** Bundled, the entry function is one column, read downwards;
  a picture much taller than the panel is fitted by its width and starts at
  its top (`Canvas.fit`). "Data flow: all" is the old picture, every edge on
  its own, with slots, lanes and columns, unchanged and still tested.

How it is built: `register()` gives hops along a line the key `~bus` instead
of their source's key, with `sk`/`tk` for what a hop is known by inside the
regions at its ends; `busPlan()` (called by both `measure`s when the rows are
known) says which hops go along the line and what each step takes from it;
`railXs()` places the line; `railPoints()` draws a hop; `nameTogether()` gives
edges that arrive together one name, and `canvas.js` writes on it what the
edges it is drawing carry. A webview state saved with "all" from before
bundling existed opens bundled (`wv` in the saved state).

**Network view (default), `media/net.js` on top of `media/graph.js`.** The
toolbar's "View: Network | Rows | Outline". It shows the same cards, regions
and edges as the rows view below, and differs in where things go
(`tests/js/net_layout.test.js` pins this down):

- **Placed by connection.** Which steps share a row is unchanged (rows run in
  execution order), but a row is no longer centred on its container's card:
  every card is drawn towards the cards it is connected to, above and below.
- **Long edges pass between the cards.** An edge that skips rows gets a slot in
  each row it passes, among the cards, and its slots are kept in line; edges
  out of one step share their slots. No lanes at the sides.
- **Columns.** The rows of the entry function are set in columns, like
  newspaper text: down the first, on at the top of the next. A flow taller
  than about 1100 px gets as many columns as make the picture wider than tall
  (`columns()` in `net.js`). (It was 560 px for a day, so that even the
  six-step demo had two columns. With levels a flow is short most of the
  time, and a short flow reads best as one chain: the curves from one column
  to the next were a good part of what looked messy.) An edge from one column to another is one curve
  from step to step; it may pass behind cards, so it is drawn lighter. Only
  the entry function gets columns: nothing enters or leaves it, so no edge has
  to find its way in from a border. An opened callee is still one stack.
- **Movable.** Drag a card and it stays where it is dropped; dragging the card
  of an opened container moves its whole region. Offsets are kept per node key
  in the webview state (`moved`, with the pins and the view) and survive a
  reload. The layout treats the place a card came from as still taken, so
  nothing else jumps; the edges of a moved card become single curves
  (`connect()` in `graph.js`: down, sideways, or around the left when the
  target is above). A region grows to keep a card dragged past its border;
  past the top or left of the whole graph, the canvas scrolls by as much so
  that only the dragged card moves on screen. "Tidy up" in the toolbar puts
  everything back. The entry step itself does not move.
- **First seen whole**, down to 40% of its size (`Canvas.fit`); a fitted graph
  stays fitted while its panel changes size, until the reader scrolls or
  zooms. Jumping to a step (search hit, reference, first difference) zooms in
  to a readable size if the picture was smaller than 60%.

How the placement works: the usual layered scheme. The slots of a row are
ordered among its cards by where their neighbours are (the cards keep their
order, which is the order of execution), then every item is put as near to its
neighbours as the order allows, a least-squares problem per row solved exactly
by pooling adjacent violators (`isotonic`), sweeping down and up. PLUMB's entry
function (49 cards) takes about 8 ms; two levels open (2,328 cards) about
120 ms.

**Rows view, `media/graph.js`** (the default until 2026-11-26, then called
"Graph"). What the picture means, which is also what
`tests/js/graph_layout.test.js` pins down:

- every step is a card; an opened container (called function, loop, branch,
  `with`, `try`) is a region with its own card at the top;
- rows run in execution order, top to bottom and left to right; a step starts a
  new row only when it takes data from a step of the current row, so a step is
  always below what it reads from and independent steps sit side by side;
- one edge per pair of steps: solid and named when data flows along it, dotted
  when it only shows the order (the model's `next` and `enter` control edges);
- an edge that passes other rows runs in a lane beside them; all edges out of
  one source share a lane; a lane steps outwards for a wider row, never back;
- parameters of a function (they reach most steps) and loop-carried values
  (they go back up) are drawn directly; parameters only for the selected step.

The layout is recursive and deterministic: each container is laid out on its
own, children first, then treated as one item of its parent. An edge is split
into hops, one per container it runs through (`register` in `graph.js`). PLUMB
with every call opened two levels deep (2,328 cards, 5,184 links) lays out in
about 50 ms.

**Outline view, `media/layout.js`.** The first design: nested boxes that follow
the source, a spine for the order, data wires in the right gutter. Pinning and
the Values panel work in it too; "on cards" does not.

**Values panel, `media/values.js` (what to show) and `media/dock.js` (the
panel).** The pin control on a card (or `V` on a focused card, or the host
message `{type: 'pin', nodeId, on}`) marks a step as one the reader wants to
watch. The Values panel is a strip under the graph with one cell per pinned
step, in the order the steps finished in the run: name, type and size, the
value, min/max/mean for arrays, and a picture for image values. "all" in the
panel shows every step the run recorded a value for. Clicking a cell's title
finds the step in the graph. During a comparison each cell shows A and B side
by side, with each side's size, because two long values can differ past the
point where their text is cut. A step that ran several times shows its last
values, or says "values of an early pass" when the recorder stopped keeping
them (it keeps the first `--max-captures` passes). "Values: on cards" in the
toolbar hangs the text values under the pinned cards instead (network and rows
views only, no pictures). Nothing is executed to get a value: with no run record that fits
the graph version, the cell says so. Pins, the view, the place of the values
and the shown run are kept in the webview state and survive a reload.

**Pictures.** The recorder (`preview_png` in `recorder.py`, standard library
only: it uses the array's own methods and writes the PNG itself) keeps a small
preview of every value that looks like an image; the run record holds them
under `previews`, and each value summary names its own with `preview.key`.
The panel asks the host for a picture when its cell scrolls into view
(`{type: 'preview', runId, key}` → `run preview` → a data URI). OpenCV images
are blue-green-red: the panel has a switch that swaps red and blue for
display, on by default when the graph calls `cv2`. `examples/image-demo` is the
example to try it on; its preview data is `tools/preview-data/image.json`
(`tools/preview.html?data=image`).

## Not verified

Short, and none of it blocks working on the code.

- **Physical input.** The handlers were exercised with synthetic events, not a
  hand on a mouse. Trackpad pinch and scroll inertia are untested.
- **Native dialogs and menus.** The file dialogs for importing a run and
  exporting JSON, and the context-menu entries, are declared and their code paths
  run, but nobody has clicked them.
- **Themes other than Dark.** The pictures are from the default dark theme. The
  light theme was looked at only in the browser preview.
- **The isolated test mode** (`tools/run_integration.py` without `--attach`).
  VS Code had an update staged and refuses a second process until restarted; the
  runner detects that and falls back to `--attach`. After a restart the isolated
  mode should work; it has not been seen to.
- **Scale.** PLUMB (about 1,600 steps) is the largest project tried. Its graph
  with data flow set to "all" is busy: a function with many long-lived
  variables gets many lanes. "bundled", the default now, is the answer to that.
- **Bundled data flow in VS Code, by hand.** Looked at in the browser preview
  only; in VS Code the integration run checks that the canvas opens bundled,
  in one column, with the legend entry, and that the switch works. Light
  theme and the Chinese toolbar text for it were not looked at. Whether one
  line is enough in a function with very many values kept for later (the
  names at a card are cut after three, "+N") is for the user to say.
- **Tall pictures.** Bundled there are no columns: PLUMB's entry function at
  level 2 is about 1,280 x 2,440 px, with everything opened twice 2,270 x
  24,000. It is read by scrolling down; it cannot be seen whole. Folding the
  line into columns (down one, back up, on at the top of the next) is designed
  in the session log and not built.
- **Pictures inside VS Code.** That a picture travels from the record to the
  webview was checked in VS Code; that it is then drawn was seen only in the
  browser preview, with the same files. Nobody has pinned a step of the image
  example in VS Code yet.
- **Pictures of real PLUMB data.** The image example is synthetic (160 x 96).
  Full-size captures, 16-bit bands and masks go through the same code, covered
  by unit tests on arrays of those types, but no PLUMB run has been recorded.
- **The network view by hand, in VS Code.** In the browser preview it was
  looked at (demo, image example and PLUMB; dark and light; English and
  Chinese) and two cards were dragged with a real mouse. In VS Code the drag is
  driven with synthetic pointer events and the result is in the pictures;
  nobody has worked in it there with a mouse yet.
- **Whether the user likes it.** The user saw the network view (pictures of
  it) and found it "有点乱"; levels answer that and have not been seen yet.
  What may still be wanted from researchArchitect.ai and is not built: a
  choice of layouts (it offers hierarchical, force, breadth-first, circle,
  grid, concentric), zooming with the plain wheel, small round nodes instead
  of cards. Its workspace was looked at once, read-only, in the user's own
  browser session, without clicking anything.
- **A real assistant, interactively.** Codex was run for real, but with
  `codex exec`; the command the extension types starts the interactive
  program in a terminal, with the same options, and nobody has watched that.
  Claude Code was not started at all (its `--help` was read): the user asked
  for Codex. The modal dialog and the terminal are not covered by a test.
- **Whether Codex's findings hold.** Eight review records and nine notes on
  PLUMB are inferences from reading the source. The assistant of this session
  read them and found them plausible and well cited; none was checked against
  a run.
- **The scan on a large project.** PLUMB (17 files) takes 2.6 s, the demo
  less. The file walk stops at 1,500 files and says so; nothing bigger was
  tried. Entries are found by name, so a function called only through a
  registry (`HANDLERS["x"] = f`) is not listed, and one that shares its name
  with something called elsewhere is not either.
- **The overview by hand.** In VS Code the page was probed and driven through
  its messages; nobody has clicked an entry card there with a mouse. In the
  browser preview the page was read (Chinese and English, dark and light).
- **The project graph by hand, and on something large.** Looked at in the
  browser preview for PLUMB (opened an entry in place, went in two levels) and
  probed in VS Code for the demo. Sixteen entries at most are analyzed; a
  project with hundreds of functions reachable from each would make a large
  snapshot (PLUMB's is 2.4 MB as JSON) and has not been tried. Baseline,
  diff and "pending" on the project graph use the same code as for an entry
  and were not exercised there.
- **Grouping by hand, with a hand.** In VS Code a stage was made, renamed and
  dissolved through the panel's message handler and the offer was clicked with
  synthetic events; in the browser preview the form was looked at (English
  and Chinese) but cannot save, there being no host. Nobody has typed a name
  into the field and pressed Enter in VS Code.
- **The canvas reloading when an assistant regroups.** The watcher on
  `stages.json` is registered and its handler is simple; no test changes the
  file from outside while a canvas is open.
- **Stage names made by the analyzer.** An uncommented paragraph is named
  after the project functions it calls ("index_captures, undistort_rgb +2"),
  or its first statement. That is a label, not a description; PLUMB's five
  named stages in `examples/plumb/store/stages.json` were proposed by the
  assistant of this session through the CLI and carry the AI mark.
- **Edges that meet in one place.** Where several edges arrive at neighbouring
  cards their names can still crowd; a name that finds no room is dropped
  (it stays in the edge's tooltip and shows when an end is selected).
- **Column breaks when the graph changes.** Opening or closing a step can move
  rows from one column to the next. The opened step is scrolled into view, but
  the jump has not been judged by a person. Offsets of moved cards are relative
  to where the layout puts the card, so a card that changes column takes its
  offset along.
- **PLUMB runs.** No run of PLUMB has been recorded: that needs its environment
  (OpenCV, sample captures; the fork has no `sample_data/`).

## The public repository

https://github.com/gladcolor/FlowReview, public since 2026-12-03 ("push it as
a public repo, and give me the link"). Branch `main`.

Before pushing, the folder was checked for what should not be public, and the
user was asked about two things that were found. Their answers:

- **Nothing taken from PLUMB.** `gladcolor/PLUMB` is a private repository, and
  the review store held the text of every statement of its code. Left out of
  Git: `examples/plumb/` (store and notes; the notes also compare the code
  with an unpublished manuscript), `tools/preview-data/plumb.json`,
  `plumb-project.json` and `overview-plumb.json`, and the fifteen pictures
  taken on PLUMB, now in `docs/screenshots/plumb/`. The documents still name
  PLUMB, some of its functions and what the review found; the user accepted
  that.
- **Of the conversation, the session log only**, with local paths shortened
  (`<research folder>`, `<manuscript>`). The two full renderings, `INDEX.md`,
  `MANIFEST.json` and `raw/` stay in the working folder.

Also done for the public copy: the local path of PLUMB_fork is given relative
to this folder (`../larvae/jello_restore/PLUMB_fork`; `FLOWREVIEW_PLUMB`
overrides it in `tools/make_preview_data.py`); temp-folder paths in the demo
preview data are `/tmp/flowreview-preview`; commits are made as the GitHub
account's public name with its no-reply address (set in this repository's own
Git config), not with the e-mail in the global config.

What follows from it for whoever works here:

- A clone has no PLUMB data. The JS tests that use it skip themselves (59 run
  here; in a clone 49 run and 10 skip); `preview.html?data=plumb` works only in
  this working folder; links in the documents to `screenshots/plumb/…` and to
  `examples/plumb/…` lead nowhere on GitHub.
- The published tree was exported to an empty folder and tested there before
  the push (see the session log for the numbers).
- Rule 7 in `AGENTS.md` is the standing instruction.

## Next steps, in order

0. The user is using it on PLUMB_fork now. Their first run left an untracked
   `.flowreview` inside PLUMB_fork (the store setting was not set yet); it is
   theirs to delete. `flowReview.storeLocation` should point at
   `examples/plumb/store` in this repository to see the stages and notes.
0a. Ask what the user thinks of the bundled data flow (2026-11-27): whether
   one line per container says enough, whether the tall single column is
   acceptable, whether it should stay the default. If columns are wanted
   back, the fold of the line is sketched in the session log ("arrows too
   dense"). A small thing seen and left: where the line comes in again right
   after a wide region, the region's way out makes a short hook to the right
   first (`plumb/preview-dataflow-bundled-level2.png`, under the first stage).
1. Install the VSIX (`code --install-extension dist/flow-review-0.1.0.vsix`) and
   walk `examples/imputation-demo/README.md` and `examples/image-demo/README.md`
   by hand. The user is steering the canvas actively and has not yet said what
   they think of levels, the Values panel or the pictures. Ask before
   investing in more canvas work (a choice of layouts, node shapes, how dense
   the edges should be). For levels the open questions are the user's:
   whether double-click should go in (now) or fold (before), whether "Auto"
   opens too little or too much (the 24-card budget in `view.js`), whether
   loops and branches should stand for their steps in the edges as stages do.
2. Use it on PLUMB_fork: record the five review questions in
   `examples/plumb/PLUMB_NOTES.md` as review records, confirm a baseline, then
   make one change at a time.
3. Known gaps worth closing:
   - Method calls on values of unknown type are listed but not followed (only
     `self.x()`, constructor-typed locals and annotated parameters are). PLUMB
     is function-style, so it hardly matters there; a class-heavy project would
     show many opaque calls.
   - Data flow is by variable name inside one function. It does not look inside
     containers (`blk[:, 2]` is "reads `blk`"), which is what review question 2
     in the PLUMB notes would need.
   - The canvas redraws everything on each change. Fine at 2,300 boxes (about
     240 ms for two expand-all rounds); an order of magnitude more needs drawing
     only what is visible.
   - Not built: selecting an edge or a multi-step subgraph as a review target in
     the UI (the model and CLI accept edges); drag-select; a minimap.
   - Overview, not built: restoring the page after a window reload (it has no
     serializer; reopen it from the view); choosing where the store goes at
     the first run instead of in a setting; entries of other kinds (web
     routes, notebook cells); a resolved call graph instead of names; running
     an assistant without a terminal and showing its progress on the page.
   - Levels, not built: dragging a card into or out of a stage; stages that
     are not a run of consecutive steps; an automatic split of a long
     paragraph that has no blank lines (a cut by data flow was considered and
     left out: on PLUMB the place a reader would cut is where the most values
     cross, not the fewest); arrows for what enters and leaves a part shown
     on its own (its card lists the names); a stage's recorded values (pin
     its steps); asking an AI for stages from the canvas (an assistant with a
     terminal uses `stage list` / `stage set`; the store's README tells it
     how).
   - Network view, not built: a left-to-right direction; other layouts; a
     way to put back one card instead of all; saving positions in the review
     store (they live in the webview state, so they are per window and are not
     shared with a colleague or an AI); routing around a moved card (edges not
     attached to it keep their routes and may pass under it). The number of
     columns is estimated before the rows are placed, so the picture can come
     out wider than intended (PLUMB: about 2.2 to 1).
   - Values panel, not built: a larger view of a picture (it is shown at the
     panel's width; the preview is at most 256 px, so there is little more to
     show without recording bigger ones), a difference image for A against B,
     a common brightness scale for two stretched pictures, pictures of values
     other than arrays (figures, PIL images).
   - Left for later by the spec: automatic run capture from the extension, other
     languages, MCP, cross-service tracing.
4. The folder is not a Git repository and nothing was committed (the user did
   not ask). If it becomes one, `.gitignore` is ready.

## Decisions and why

- **Bundled data flow is the default; every edge on its own is a setting.**
  The user said twice that the picture was crowded (the first time led to
  levels). The second time it was the edges themselves. One line per container
  takes fourteen separate edges at the top of PLUMB down to five arrows and a
  line, and loses nothing that cannot be had by selecting a step or reading
  the names: the line is the function's scope, which is how the code itself
  hands values on. The alternatives weighed: an orthogonal router for
  separate edges (tidy, but as many lines as before), fading long edges (still
  there), replacing long edges by labels at both ends (no line to follow).
- **Not a second layout engine.** The bundled picture uses the same rows,
  regions, hops and ports; only what a hop along a line is known by, and how
  it is drawn, differ. `opts.bus` off gives the old layout bit for bit.

- **Plain JavaScript, no build step.** No Node/npm on this machine. JS tests run
  on VS Code's bundled runtime (`ELECTRON_RUN_AS_NODE=1 Code.exe --test`); the
  VSIX is zipped by `tools/build_vsix.py`.
- **All logic in Python; the extension is a thin UI.** The canvas and an AI
  assistant go through the same CLI, so they cannot disagree about the model.
- **Function-level flows, context-insensitive node ids.** A function is
  extracted once and shown inline wherever it is called. Ids come from the
  structural path, never from line numbers.
- **Comment groups are an overlay.** They never affect ids, edges, the diff or
  `graphVersion` (caught by `test_ids_stable_under_line_shift`).
- **The scan is by name, and says so.** A resolved call graph of a whole
  project costs an analysis per function; names cost one parse per file and
  err on the side of connecting too much, which only hides an entry, never
  invents a reach. The page states the rule at its foot, and the facts about
  reads and writes come from real analyses of the first entries.
- **Facts and words are kept apart on the overview.** What was found is the
  page; what somebody says about it is a note with an author. An assistant's
  description is useful and can be wrong, so it never looks like a finding.
- **An assistant runs in a terminal the user watches, after a dialog that
  shows the command.** The user's account, the user's permission prompts, the
  user's eyes on it. The extension itself sends nothing to any service, which
  keeps its own promise simple: it reads source and writes its store.
- **The project graph is made of the entries' own graphs.** Merging what the
  ordinary analysis gives for each entry, rather than a second kind of
  analysis, keeps node ids, stages, records and runs the same in both, and
  makes the project graph's version a function of the entries' versions.
- **Stages are the same overlay, and one more file.** What the analyzer finds
  (paragraphs) is in the snapshot; what people and assistants decide is in
  `stages.json` and laid over the snapshot when it is read, in one place
  (`Store.load_snapshot`), so no reader can disagree about the levels. The
  paragraph rule has no config key: the config is part of the graph version,
  and a new key would have given every existing graph a new version.
- **A stage is a run of consecutive steps of one block.** Then a closed stage
  has one place in the order of execution and the picture of a flow stays a
  flow. Stages nest by containing each other; a partial overlap is refused.
- **Overview first, by a budget, not by a fixed depth.** "As many levels as
  fit under 24 cards" keeps a short function whole and a long one short
  without a setting, and is a property of the code, so the same function opens
  the same way everywhere. Levels 1 to 4 are there for the reader who wants a
  depth.
- **In place and on its own, both.** Opening in place keeps the surroundings;
  going in gives a small graph and the way back. The first costs room, the
  second context; a reader needs one or the other at different moments.
  Double-click goes in because a single click on the control already opens.
- **A stage stands for its steps in the edges.** Before this, opening a stage
  let loose one edge per step to everything outside, and the picture was a
  fan of curves (tried on PLUMB and looked at). The step-level edges are one
  click away, on the step.
- **An assistant proposes, a person disposes, for stages too.** Same rule as
  review records: AI stages are marked as inference; an assistant cannot undo
  a person's stage. Agents never pass `--human`.
- **Run evidence is strict about versions.** A run overlays only the graph
  version it provably belongs to.
- **Run comparison orders by completion** (`doneSeq`): a call site's outputs
  exist only after the steps inside its callee, so "earliest difference" lands
  inside the callee, not on the caller.
- **`--human`** marks actions only the UI may take. A convention between tools,
  not a security boundary.
- **Canvas layout is structural, written here, not a library.** The graph
  comes from structured source, so each container can be laid out on its own
  and the result is deterministic. The network and rows views order rows by
  data dependency; the outline view keeps a spine for order and a gutter for
  data wires. researchArchitect.ai uses Cytoscape with dagre; that was not
  brought in: no npm here, cards with text and nested regions are not what it
  lays out best, and the layered scheme needed is about 300 lines (`net.js`).
- **The network keeps execution order.** Rows are the same as in the rows view
  and cards keep their order within a row; only slots for long edges are
  reordered. Layering by dependency alone was tried on the data first: it gives
  the same number of rows for PLUMB and the demos (the code is chain-like), so
  nothing would be gained by giving up the reading order.
- **Columns, because a chain stays a chain.** PLUMB's entry function is 16 rows
  deep whatever the layering, so any top-to-bottom layout is a tower; that
  tower is what the user called "one column". Setting the rows in columns
  keeps the reading order and uses the width of the screen. The price: edges
  between columns are direct curves that can pass behind cards.
- **A moved card is an offset from where the layout puts it**, not an absolute
  position: when a step above is opened the card moves down with its
  neighbours instead of being left behind under the new region.
- **In the graph, an edge is drawn once.** Data that flows between two
  consecutive steps is also their order of execution; drawing both would double
  every edge of a pipeline.
- **Values come only from run records.** Showing a value never runs code,
  which keeps the read-only promise. The price: a step shows values only after
  a run of that graph version has been recorded or imported.
- **Values have their own panel.** The user's call ("another panel to keep the
  graph clear"). A strip under the graph rather than a tab of the side panel,
  so the step's details stay visible beside it and pictures get room.
- **Pictures are small copies inside the run record.** One file still holds a
  whole run; queries leave the pictures out and hand over one at a time, so the
  overlay stays small. The cost is record size (a few tens of KB per picture),
  which is why they are previews and capped.
- **No grid on the canvas.** Tried, and the user did not want it.
- **Test aids live in the product code, inert in normal use**: the webview
  answers `probe`, `snapshot` and `exercise` messages, and the extension has a
  development-only self-test trigger. Neither does anything unless asked, and
  the VSIX ships no test script.

## Things that bit during this session

- **A hop speaks in its container's coordinates.** `routed()` in `graph.js`
  moves every point of a hop to the canvas; anything else a hop hands back
  (where its name goes: `seg0`) has to be moved too, and a flag on a point
  (`side`) is lost unless copied. Both went wrong once: names 36 px off, and
  an arrow arriving 1 px lower than the stretch before it.
- **Names of edges that are not drawn still took room.** Parameter edges are
  drawn for the selected step only, but their names were placed first and
  pushed visible names out ("crowded"). `placeLabels()` now places them last.
- **The browser tool can lose screenshots while scripts still run** (window
  minimized or the screen locked, presumably). `javascript_tool` still
  answers; read the DOM instead. Pictures can be taken without it:
  `python tools/preview_shot.py` opens the preview in a headless Chrome with a
  throwaway profile, and the preview takes what to show from its address
  (`&flow=`, `&level=`, `&view=`, `&select=`).

- **Heredocs in the Bash tool collapse `\\` to `\`.** Python or JS written
  through a heredoc gets its escapes mangled (`'\\n'` became a real newline,
  three times). Use the Write and Edit tools for anything containing backslashes.
- **The default text encoding here is GBK.** Always pass `encoding="utf-8"` to
  `open()` and `subprocess.run(text=True)`, and do not print non-ASCII without
  `sys.stdout.reconfigure(encoding="utf-8")` or `python -X utf8`.
- **A Git repository exists somewhere above the temp folder**, so throwaway
  projects in `%TEMP%` look like Git checkouts. Tests set
  `GIT_CEILING_DIRECTORIES`.
- **VS Code's binary is a GUI program**: when run as Node from Python its output
  must be captured explicitly, or it is lost.
- **VS Code checks its update lock only when starting as a new process.** A
  launch that forwards to the instance already running skips it, which is what
  `tools/run_integration.py --attach` relies on. `--extensionTestsPath` is not
  allowed that way, hence the self-test trigger (`selfTest` in
  `src/extension.js`, marker file `.flowreview-selftest.json`).
- **This folder is on OneDrive.** Freshly emptied directories can stay locked
  for a while; `.selftest/` may be left behind empty after an attach run. That
  once stopped the next run cold (`FileExistsError`), so the runner now works in
  a fresh `.selftest/run-<time>/` each time.
- **Run records name a graph version**, and the version depends on the analyzer.
  After changing digests or ids, regenerate:
  `python examples/imputation-demo/make_demo.py` and
  `python tools/make_preview_data.py`.
- **Selected containers must not get a z-index**: boxes are DOM siblings, so a
  raised container paints over the steps nested in it.
- **Do not reuse a layer's class name for a toolbar control.** `.wires` is the
  absolutely positioned wire layer; a `seg wires` switch landed in the top-left
  corner of the page. The switches are `pick-view`, `pick-data`, `pick-values`.
- **Chrome caches `tools/preview.html`.** The media files are loaded with a
  time stamp, the page itself is not: after changing its script list the old
  page kept loading without the new script (the layout silently fell back to
  rows). Add any query parameter (`&r=2`) to get the page afresh.
- **After a drag the browser sends a click.** Without pointer capture it lands
  on the card and would select it. The canvas ignores the click that follows a
  drag until the next pointer-down, not for a time span: a timed guard
  swallowed a real click made right after a drag.
- **The Extension Development Host window of the attach run starts small**
  (the first probe saw a 434 x 199 canvas) and grows later. A graph fitted then
  stayed tiny in the pictures; hence the re-fit on resize and the zoom on
  reveal described above.
- **Card sizes are estimated from character counts** (`cardSize` in `graph.js`,
  `fit` in `values.js`), because layout has no DOM. If fonts or paddings in
  `style.css` change, change the estimates with them; the canvas cuts text that
  does not fit, so an underestimate shows as an ellipsis.
- **`ui.expanded` now also means "opened by the reader" for containers**, not
  only for calls, and wins over `ui.collapsed`. Code that closes a node must
  remove it from one set and add it to the other (`setOpen` in `main.js`);
  `Model.reveal` does the same for the nodes on the way.
- **`tools/preview-data/plumb.json` follows `examples/plumb/store`.** Stages
  made there (the assistant's five) are in the preview data and in the JS
  tests' fixture, so those tests look for stages by what is in them, not by
  name or position.
- **The preview has no host.** Grouping, renaming and anything else that
  needs the CLI does nothing in `tools/preview.html`; try those in VS Code.
- **First use goes wrong in two predictable ways** (it did, for the user, on
  2026-11-26). "Generate Flow for This Script" sits next to "Generate Flow for
  Function at Cursor" in the editor menu and gives a module's top-level
  assignments; the function picker used to list "The script itself" first and
  now lists it last. And without `flowReview.storeLocation` the store is
  created inside the project that is open, which for PLUMB_fork is exactly
  what is not wanted: say so before the first run, with the absolute path.
  Install commands need an absolute path to the VSIX too.
- **Codex on Windows, three traps** (all met on 2026-11-26): the `codex` on
  PATH may be a copy that cannot run commands; the Microsoft Store Python does
  not start inside its sandbox; everything under `%TEMP%` is writable in
  `workspace-write`, so a sandbox test must live elsewhere. `src/assistant.js`
  has the details in its header.
- **`tools/preview-data/plumb.json` changes when anybody regroups PLUMB.** It
  now holds Codex's stages and review records; tests on it assert structure,
  not names or counts.
- **Awaiting a notification holds the caller** until the user dismisses it. Use
  `.then()` for "Open" actions on `showInformationMessage`.
- **The harness transcript is not a complete record of what the assistant
  showed.** Some short status lines never reach it. Write a session log.

## Conversation history

`docs/history/INDEX.md` lists every session. For each there is a session log
written by the agent, a Markdown rendering with every message in full, and the
complete transcript under `docs/history/raw/` with its size and SHA-256 in
`MANIFEST.json`. A Stop / SessionEnd hook in `.claude/settings.json` refreshes
them for Claude Code sessions and is active: it exported the closing messages of
this session by itself. `python tools/export_history.py --verify` proves the
copies are complete. Agents that are not Claude Code should write a session log
by hand.
