# Algorithm Flow Review

> [!NOTE]
> This project is at a very initial stage and is still being developed.
> Expect rough edges, and expect things to change.

A VS Code extension that turns existing Python source into an interactive flow
graph you can review: how the algorithm runs, which method choices it makes,
what changed since you last agreed with it, and what evidence there is for each
step. You and an AI assistant read the same graph, so a discussion can point at
a step and come back to it.

Your code is only read. The extension never imports, runs or edits it.

![The demo's entry function as a flow graph](docs/screenshots/preview-dataflow-bundled-demo.png)

## What you can do with it

- **The whole project as one graph.** *Whole Project as One Graph* puts the
  project on the canvas: its entries side by side under one root, each opening
  into its stages and steps like any call. Go in as far as you like; the line
  above the graph leads back to the project.
- **Start from the whole project.** *Project Overview* scans the project
  (reading only) and puts on one page where it starts, what it takes in, what
  it produces, what changes its behaviour and what it is made of. Each entry
  is one click from its flow. You, or an AI assistant, can add notes in words;
  they stay beside the facts, with their author.
- **Hand a task to Claude Code or Codex.** *Ask a Command-Line Assistant*
  writes the task (describe the project, name the stages of a flow, review a
  flow), shows you the command, and starts the assistant in a terminal you
  watch. What it adds is stored under its name and shown as its inference.
  Flow Review itself sends nothing anywhere. Codex is started so that it can
  write only into the review store, not into your project.
- **The same at every level.** Project, function, stage, step: each says what
  it is, when it runs, what it rests on, and what is still open inside it. A
  closed card shows what waits below it, so you can see from the top where to
  look.
- **Read it level by level.** A long function opens as a handful of stages,
  not as fifty cards: its paragraphs, each one card that says how many steps
  it holds and what it hands on. Open a stage, a loop or a call where it
  stands, or double-click it to make it the graph on screen, with the way back
  above it. Select steps and group them into a stage of your own, name it,
  dissolve it; an AI assistant can propose stages through the command line,
  and they stay marked as its inference until you take them over. Grouping
  never changes the graph underneath: same steps, same edges, same version.
- **See the flow as a network.** Pick a function (or a script). Each step is a
  card; edges join the steps and name the variables they carry. A card sits
  near the cards it is connected to, below whatever it takes a value from, and
  a long flow is set in columns so that it fills the screen instead of one
  tall strip. **Drag a card** to put it where you want it; it stays there, and
  "Tidy up" puts everything back. A call to one of your own functions opens in
  place as a nested region. Calls it cannot pin down (dynamic dispatch,
  `eval`, callables passed in) are drawn as unknown rather than left out. The
  **View** switch in the toolbar gives the same steps in strict rows with the
  long edges in lanes beside them ("Rows"), or as a nested outline that
  follows the source line by line ("Outline").
- **Arrows that can be followed.** What a step hands to the next row is an
  arrow with the names of what it carries. What is kept for later goes along
  one line beside the steps: a step that needs something made further up
  takes it from the line, and says which names. Select a step and its own
  paths are picked out, from where each value is made to where it is used.
  "Data flow: all" in the toolbar draws every edge on its own instead.
- **Follow the data.** Select a step to highlight where each value it reads
  comes from and where its results go, including values changed in place.
- **See values next to the graph, like notebook output.** Pin a step (the small
  control on its card, or `V`) and what a run recorded for it appears in the
  **Values** panel under the graph: name, type and size, and the value. Images
  are shown as pictures. While two runs are compared, A and B sit side by
  side, so you can look at the two versions of an intermediate image. The
  graph itself stays clear; "Values: on cards" puts the text values under the
  cards instead. Values always come from a run record; nothing is executed to
  produce them. `examples/image-demo` is a small example with pictures.
- **See the real parameters.** Constants, defaults, literal arguments and
  environment variables in effect at each step are listed with their values.
- **Review changes.** Confirm a graph as the baseline. When the source changes,
  a revision bar marks every step whose implementation or effective parameters
  differ, even if the shape of the flow is identical. Until a run of the new
  version is imported, such a step reads "Implementation changed, behavior not
  yet verified".
- **Look at runs.** Import run records to light up the path a run took, with
  each step's output summary, duration and failures. A step without a record is
  shown as unobserved, which is not the same as "did not run".
- **Compare two runs.** Parameters, step outputs and results side by side, the
  earliest observed difference flagged, and anything not held equal pointed out.
- **Keep the judgement.** Attach decisions, questions and conclusions to a step
  and its graph version. They survive line shifts and re-analysis; when a step
  is renamed or split, the record waits for you to re-attach it.
- **Ask an AI, and come back.** Select steps, preview exactly what would be
  sent, copy it to any assistant. References like
  `[[fr:node:n_1a2b3c4d5e@g_0123456789ab]]` in the answer are clickable in
  editors, terminals and the canvas, and open the exact graph version they
  refer to.

## Install

Requirements: VS Code 1.85 or newer, and any Python 3.9+ on the machine (used
only to parse source; your project's dependencies are not needed).

```
python tools/build_vsix.py
code --install-extension dist/flow-review-0.1.0.vsix
```

To try it without installing, open this folder in VS Code and press F5.

## First five minutes

1. Open a Python project folder.
2. Put the cursor inside the function where the algorithm starts and run
   **Flow Review: Generate Flow for Function at Cursor** (editor context menu or
   command palette). For a script, use **Generate Flow for This Script**.
3. Click a step. The side panel shows its code, inputs and outputs, calls,
   parameters, guards, and what each statement rests on.
4. Click the arrow on a step that calls one of your functions to open it in place.
   Drag the background to move around, Ctrl+wheel to zoom, `0` to see everything.
5. When the flow matches your understanding, choose **Confirm this graph as the
   baseline** in the Overview tab.

`examples/imputation-demo/README.md` walks through the whole story on a small
project: a baseline, a subtly wrong new version, two real runs, and a question
to an AI.

## Where things are kept

Everything the extension writes goes to `.flowreview/` in your workspace folder
(or wherever `flowReview.storeLocation` points): graph versions, the baseline,
imported run records, review records. It is plain JSON, meant to be committed
with the project so the history travels with it. `.flowreview/README.md`
explains the files and the query commands to a newcomer, human or AI.

Uninstalling the extension leaves your project exactly as it was, plus that
folder.

## Working with an AI assistant

Run **Flow Review: Copy Query Instructions for an AI Assistant** and paste the
result into a new session (Claude Code, Codex, Copilot Chat, anything with a
shell). The assistant can then read the same model through a local command:

```
python <extension>/python/flowreview_cli.py --root <project> status
python <extension>/python/flowreview_cli.py --root <project> node <nodeId>
python <extension>/python/flowreview_cli.py --root <project> evidence <nodeId>
```

`status` alone tells a fresh session the confirmed baseline, what changed
since, what is still unverified and which questions are open. An assistant may
record its own findings; only you can mark something confirmed.

No AI service is required. Without one, everything else works the same.

## Run records

A run record is a JSON file (`flowreview.run/1`, see
`docs/MODEL_AND_QUERY_SPEC.md`) saying which steps a run reached and what they
produced. Write one from your own tooling, or use the optional recorder, which
runs your program once under a tracer and summarizes each step's outputs:

```
python <extension>/python/flowreview_record.py --root . --entry run.py::main --out runs/a.json
```

The recorder is the only part that executes your code, and only when you start
it yourself. It does not modify the program and copies no data, only summaries
(type, size, short text, digest).

## Settings

| Setting | Meaning |
|---|---|
| `flowReview.pythonPath` | Interpreter used to read source. Empty: the Python extension's interpreter, then `python` on PATH. |
| `flowReview.storeLocation` | Where the review store lives. Empty: `.flowreview` in the workspace folder. |
| `flowReview.userName` | Name recorded when you confirm something. Empty: Git user name, then OS user name. |
| `flowReview.maxDepth` | How many levels of your own function calls are extracted (default 8). |
| `flowReview.groupByComments` | Group a paragraph of statements under its leading comment. |
| `flowReview.refreshOnSave` | Re-analyze when a Python file changes while a flow is open. |
| `flowReview.language` | `auto`, `en` or `zh-cn`. |

## Limits of this version

- Python only. Analysis is static: it reads what the source says, not what a
  particular run does. Method calls on values whose type is not evident are
  listed but not followed.
- Data flow is tracked by variable name within a function, not through
  attributes of arbitrary objects or across threads.
- The recorder traces the main thread only.
- A run comparison speaks for the recorded inputs, not for all inputs.

## For developers

`AGENTS.md` is the starting point; `docs/HANDOFF.md` has the current state.
There is no build step: JavaScript runs as written, Python is stdlib only.

```
python tools/run_tests.py       # Python and JavaScript tests
python tools/acceptance.py      # the end-to-end acceptance walk
python tools/build_vsix.py      # package
```
