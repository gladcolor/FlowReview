# Algorithm Flow Review

> [!NOTE]
> This project is at a very initial stage and is still being developed.
> Expect rough edges, and expect things to change.

A VS Code extension that turns existing Python source into an interactive flow
graph you can review: how the algorithm runs, which method choices it makes,
what changed since you last agreed with it, and what evidence there is for each
step. You and an AI assistant read the same graph, so a discussion can point at
a step and come back to it.

Analysis only reads your code. The canvas asks before recording a run, which executes your code.

![The demo's entry function as a flow graph](docs/screenshots/preview-dataflow-bundled-demo.png)

It is built for work with AI coding agents. When an agent writes the code,
what stays with you is knowing what the software does, saying what it should
do instead, and judging what came of it. So the thing on the screen is
behaviour, with code as the evidence under it. [docs/VISION.md](docs/VISION.md)
says where this is going and what is missing.

## The quick check

An assistant says it is done. Before you read its code or believe its report,
run **Flow Review: Check What Changed** (or press *What changed* in the
sidebar). It compares the folder with the last commit and answers in seconds,
by rules. No model is asked, no code of the project is run, nothing is written
into it. Files that Git ignores are left out.

**You need not ask for it.** When Python files of an open folder are changed by
something other than your own saving, the check is made by itself: the verdict
stands in the status bar, and the page opens beside your editor without taking
the keyboard. It shows what changed since the window was opened, or since you
last pressed *I have seen this*, so work you have looked at is not told again.
A page you close stays closed while the same work goes on. The setting
`flowReview.afterChange` can be `open`, `status` (the status bar only) or `off`.

![The quick check of a change: the verdict, what is wrong, what to look at, what was not seen](docs/screenshots/preview-check.png)

On top is one of three verdicts:

| | |
|---|---|
| **Does not hold** | Something must fail when it is reached, or is not what the task or the report says: a name nothing defines, a call that no longer fits its function, a function that was to stay as it is and changed, "tests pass" in a project without tests. |
| **Cannot tell** | Nothing wrong was found by reading. Whether the change does what it should is not shown, and the page lists what is missing. This is the usual answer. |
| **Holds** | It is the same program (only words, layout or names changed), or every changed step was seen to run on this code, and nothing speaks against it: no call that stops now, no result that has no value any more. A step that ran can still produce the wrong result. |

**An example.** Codex was asked to hold out every fourth row and not every third,
and to report a standard error of the effect. It did both, and reading its code
finds nothing wrong. The page opened by itself, the kept call ran on the new
code, and the first line of the page says what came of it: `effect` was 4.375
and has no value any more. Below it the page shows why: the means hold only the
treated group, so the step that takes the difference no longer runs. This
assistant said so in its report. The page says it whether the report does or not.

![A real assistant's change: the effect was 4.375 and is None now, with the step that no longer ran](docs/screenshots/preview-check-live.png)

**What the program does now.** Below the verdict the page has, for the functions
that changed:

![A changed function step by step: a value followed to where it comes from and where it goes, with what each step gave before and after](docs/screenshots/preview-check-flow.png)

- *What it really gave*: the result of a recorded run from before the change
  beside one from after it, number by number, the functions in between that gave
  something else, and the files that were written. When there is no run yet, *Run it
  before and after…* makes the same call on your code and on the version before the
  change, in a temporary copy: the one you give, or a test of yours that comes to
  the change. A test the assistant wrote along with the change is asked last, and
  marked: it was written to pass. *Record a run…* and *Run it
  again…* run your code in a terminal, after asking. You can turn on *run it by
  itself after every change*. It is off until you do, because it executes code
  that nobody has read yet.
- *What steers it*: defaults, constants and the numbers handed to calls, before
  and now, who reads them, and whether they have a part in the result.
- *How it works now*: each function step by step. Press a step or a value and
  the page lights where it comes from and where it goes. *Before*, *Both* and
  *After* switch between the versions.
- What was verified of the flow of the values: every name is set before it is
  read, every result is read, every argument has a part in what is given back,
  every way through gives something back. A tick stands only where nothing
  speaks against it. What the change broke is told at the step, and what was not
  so before either is named without a mark.

Where a value is a picture, both sides are shown. Here a search range was made
larger, which repaired the image, and a step was added whose result nothing uses:

![A changed function of an image pipeline step by step, with the picture each step gave before the change and gives now](media/walkthrough/check.png)

What a step does is said in words from its comment or the docstring of what it
calls. Where the source says nothing, *Have the steps put in words…* lets an
assistant, or a language model your editor has, write a sentence. It is marked
*AI*, and refused when it names something or gives a number that the code does
not have. This is the only part of the page a model has a hand in, and only
when you ask.

To each thing to look at you can say *It is meant*, and it is not told again as
long as it says the same. *Have it repaired…* starts your assistant in a
terminal with that finding, after asking.

Under *Look at* are the places where a change goes wrong without a word:
another value or condition, an error that is swallowed, a check that is gone, a
test that checks less, a function that only pretends, an argument nothing
reads, a value that is no longer used for the result.

**Hold the change against its task.** A clean change can still be another one
than you asked for. Paste the task under *Check it against what was asked for*.
What it says must stay ("do not change `load`", "leave the tests alone", "no new
dependencies") is looked up in the change, and so is what it says to add. The
check also lists what the task names and nothing touched, what changed though
the task names other things, and a value it gives that nobody wrote. It goes by
names and plain wordings, in English or Chinese, and does not understand the
task: where the task has more to say than a rule can read, it says nothing or
quotes the sentence for you to judge.

**Hold the report against the change.** Paste what the assistant wrote under
*Check what was said about it*. The check says which files and functions in it do
not exist, which of its claims the change does not bear out, and what changed
that the report leaves out. Name the folder your results are in, and it says
which of the report's numbers it could match. A matching number alone
cannot establish its meaning or unit. Reports can be in English or Chinese.

*Copy for the assistant* puts the findings on the clipboard, worded for the
assistant that made the change. *Compare with…* takes another commit, the
common ancestor with the main branch, or one commit against its first parent.

The same from a terminal, for you, a script or a pipeline:

```
python <extension>/python/flowreview_cli.py --root . check-change --text
python <extension>/python/flowreview_cli.py --root . check-change --since main --asked task.md --report report.md --against results --text --exit-code
python <extension>/python/flowreview_cli.py --root . check-report paper.md --against results --text
python <extension>/python/flowreview_cli.py --root . --pretty check-change --flows
```

`--exit-code` ends with 4 when it does not hold and 5 when that cannot be told.
`--flows` adds what the page shows of the changed functions, as JSON.

**From "cannot tell" to an answer.** Reading alone cannot show that a change
works. *Run its tests…* can show more: after asking, it runs the project's own
tests that reach the change in a terminal, together with the checks, rules and
scenarios you keep on it, and notes which of the changed steps they executed.
The page then says which tests fail, names each changed step that no test
executed (`app/calc.py:8`), and holds "all tests pass" in the report against
what it saw. Tests that were made weaker in the same change do not settle it.
Like recording a run, this executes your code. From a terminal, with the
project's own Python:

```
python <extension>/python/flowreview_record.py --root . --changed
```

It uses pytest where that Python has it, and unittest otherwise. `--tests all`
runs every test, `--tests none` only what you keep. What a test starts as a
program of its own is not followed; the page says how many tests did that.

**The same inputs, before and now.** A step that ran is not yet a step that is
right, and tests pass over a change they do not look at. But they hold inputs
somebody thought of. So the same button gives each changed function those inputs
twice, as it was and as it is, and the page sets the answers side by side:

![Four tests pass, and three functions answer otherwise than before](docs/screenshots/preview-check-answers.png)

Another answer is no fault by itself; most changes are meant to change
something. It is *worth a look*, and it is held against what was said: a report
that says "the results stay the same" does not hold when they do not. What could
not be compared is listed with the reason. This runs the tests up to four times,
the version before in a copy in the temporary folder.

**After every turn of an assistant.** Run **Flow Review: Copy the Hook That
Checks Every Change** and paste it where your assistant keeps its hooks
(`.claude/settings.json` for Claude Code, `~/.codex/hooks.json` for Codex). When
the assistant stops and Python code has changed since your message, you see the
verdict on this turn and the first findings, with its last message held against
the change. If your message said "do not change `load`" or "don't change any code
yet" and it did, that comes first; you paste nothing. The hook never
blocks the assistant. It says nothing when nothing changed, when it would
repeat itself, or when the check takes longer than 45 seconds. Your last message,
with the changed files as they stood then, is kept in one file in the temporary
folder of your system until the next one replaces it.

With VS Code in Chinese (or `flowReview.language` set to `zh`) the page and
everything it finds are in Chinese.

What it cannot do: it knows what must fail and what is worth a look, and of what
you wanted only what the task says of names. A wrong formula that runs is a *Look at* at best. For that there are
runs, rules and checks, below.

## What you can do with it

- **Ask for a change without touching the code.** Select a step and say under
  *Change this step* what it should do instead. The request stays on the
  step. *Ask and hand to an assistant* gives it to Claude Code or Codex in a
  terminal, after asking you, with what the request is about: the step, its
  code, what flows in and out, and what you have settled around it. When the
  source has changed, the request says so itself: *changed, not yet
  verified*, then *changed and observed* once a run has seen the step. You
  accept it, or ask again. An assistant's report is shown as its account; it
  cannot close a request. *Show on the graph* marks every step that differs
  from the graph you asked on, in whatever function it is, so that "and
  nothing else" is something you can see
  ([picture](docs/screenshots/preview-change-marks.png)). And once a run from
  before the change and one from after are on record, the request lists what
  the change did to the values: every step that recorded something else, the
  value before and after cut to the part that differs, and whether the graph
  leads there from the change. A step it does not lead to is marked *not
  explained*: that is where to look for a side effect
  ([picture](docs/screenshots/preview-change-effect.png)). Requests nobody
  has acted on can go to an assistant together, as one task (*Hand all to
  an assistant*). Each then says which of the changed steps and moved values
  are its own and which another request's change accounts for, read off the
  graph ([picture](docs/screenshots/preview-change-three.png); [a trial with
  Codex and three requests](examples/imputation-demo/change-loop/THREE.md)).
  A request also lists the files that differ on disk since it was handed on
  and are not steps of the graph, such as a scratch script or an output
  folder an assistant left behind, with what recorded runs wrote set apart;
  and it says so when a changed step has not been reached by any run.
- **Read steps as behaviour.** A step that says what it does (a docstring, a
  comment, a caption) shows that first and its code under it. Where the
  source says nothing, write the line yourself, or let an assistant caption
  the flow: its lines are marked as inference until you take them over.
  *Read: code* in the toolbar shows the code first again.
- **Keep what you accepted.** *Accept and keep as a check* closes a request
  and keeps what the run observed for the step, with the call that produced
  it. It keeps the run whose values you were shown, never one picked for
  you. *Run again* after a change compares every time the step ran. It
  says when the entry failed, when the step was missed and when the run
  does not show whether it was entered. If the values cannot be compared
  the check says *not enough recorded to say* and does not pass.
  `python flowreview_record.py --check all` runs every check and exits
  non-zero when one does not pass.
- **Say what must hold.** A check keeps what one call showed. A rule says what you
  mean. Compare two runs that were started differently (the data as it is,
  and with other values in the held-out rows), select a step and choose
  *State a rule about this step…*: between these two calls it must record the
  same, or must record something else. The rule is kept with both calls.
  *Run again* makes both calls on the code as it is and compares the step
  between them; `python flowreview_record.py --rule all` does it for every
  rule. A rule may fail the moment you state it: then it is a requirement,
  *Ask for a change…* puts it on the step as a request, and the assistant's
  task names the rule and how to run it
  ([picture](docs/screenshots/preview-rule.png)). A closed card says when a
  check or a rule inside it does not hold. Each call runs in the folder
  it was kept with. When the next analysis or a file the recorder saw
  loaded shows that the result belongs to earlier code, the card reads
  *not run since the code changed*. If the source changes during a check,
  rule or scenario, you still see the result as history. The recorder
  warns you and exits with 5 where it would have ended with 0.
- **Say what will settle it.** Choose a comparison run, scenarios, rules
  and checks. The form suggests the newest eligible run, every rule of
  the flow and the checks of other steps. Under *Run these scenarios
  after the change*, tick each situation that matters. The summary shows
  the order. Unless you choose the run yourself, saving takes the first
  suitable last run in that order. It must match the original graph and
  source, have a repeatable call and have succeeded here without a waiver
  or a change of source during recording. If none fits, there is no pair.
  The plan names the scenario that supplied the run. When editing a
  plan, clear the displayed run to choose again in the new order.
  Each scenario has its own tick. *Show scenario* takes you to its row.
  *Record it…* runs the item you chose. The task gives one
  `--scenario <id>` command per scenario. If none has the comparison
  run's call and starting folder, the pair needs a separate `--like <run>`.
  The plan says so. You can accept while items remain open. The buttons
  show which ones. The request keeps that list for later readers.
  ([open](docs/screenshots/preview-plan-open.png),
  [all there, in VS Code](docs/screenshots/vscode-canvas-plan-settled.png)).
- **Keep a run you can make again.** A run that took work to set up (the
  call, the folder, the data that reaches the step you care about) can be
  kept under a name: *Keep as a scenario…* on the run, in the Runs tab. Show
  the run on its graph and select or pin the steps it is kept to reach.
  The form offers eligible steps the record shows it entered. *Run…*
  checks the watched inputs and repeats the call in the saved folder on
  the current source. For each kept step it says *reached*, *not reached*
  or *not known* (`python flowreview_record.py --scenario <id>`).
  It cannot be told when the statement at that place is no longer the one
  that was kept: the record does not show whether it was edited or another
  took its place. The row says what the run did there when it can tell.
  You decide whether to choose *It is this step* or *Forget this step*
  ([picture](docs/screenshots/preview-scenario-step.png)). If a watched
  file has changed, the scenario says so before replay. Where offered,
  *Run on the files as they are now…* lets you go ahead, but that run
  cannot settle the scenario item. Even a waiver with no detected change
  leaves it open. All requests that name a scenario share its last result
  and its current list of steps. A missing required file prevents
  replay. An assistant's task lists the scenarios of the flow and how to run
  each ([picture](docs/screenshots/preview-scenario.png),
  [keeping one](docs/screenshots/preview-scenario-keep.png)).
- **Record a run from the canvas.** *Record a run* runs the flow's entry under
  the recorder in a terminal, with the arguments you give, and imports what
  it recorded. This executes your code, so it shows the command and asks
  first. Nothing else in the extension runs your code. The command is
  written for the shell your terminal runs (PowerShell, cmd, bash), and what
  you type as arguments is passed in a file, so no shell can change it. The
  run also says which of the project's files it read and wrote.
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

The Welcome page has a walkthrough, *Work on behaviour with Flow Review*
(**Help: Welcome**, or **Welcome: Open Walkthrough…**): the seven steps from
the project overview to a kept check, with pictures. In short:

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

The extension keeps its records in `.flowreview/` in your workspace folder
(or wherever `flowReview.storeLocation` points). These include graph versions, the baseline,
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

Use `--import` in place of `--out runs/a.json` to keep the local run
in the store for a scenario. For a script, use `--entry run.py` and
put its arguments after `--`. On the command line, `request handoff`
records the handoff. Read the task with `request show`. Run its recorder
commands with the same Python launcher, project root and store.

Recording executes the entry, which can do its own writes. The recorder
keeps summaries of values (type, size, short text, digest). An export and
the recorder's `--out` write to the destinations you choose, which can be
outside the store.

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
- A run comparison speaks for the recorded inputs, not for all inputs. So
  does a check (one call) and a rule (two calls you chose).
- What a change did is read off runs you set up. A check or a rule that was
  run again says whether it holds; it does not count as the run that shows
  the change, so record one after an assistant has worked.
- "All of it is there" says the step changed and the items in the plan
  hold. A named pair needs two runs called the same way as far as the
  records show. A named scenario needs a good last run on the current
  code that reached the steps it was kept for. It can be a run from before
  handoff. An edit can reopen the plan. You still judge the change.
- An imported run can be inspected and used for comparison. It cannot
  count as the run after a change or as a scenario's successful replay.
- A run id is used once. To record again, let the recorder name the run or
  give it a new id.
- Dropping a kept step or removing a scenario affects every open request
  that names it. The confirmation shows how many. The command returns
  their ids in `requests`.
- A saved scenario, rule or check result can still count after a run
  file goes missing. Its row and the plan explain why you cannot open it.
- The recorder takes `--call-json '{"args": [], "kwargs": {}}'` or a list
  of positional arguments. Bad JSON, unreadable files and wrong types
  give `usage` and exit 1. For scripts, every word after the first `--`
  reaches the script, including another `--`.
- A scenario keeps the call, folder, input descriptions and steps to
  reach. It copies no inputs and does not reproduce the interpreter,
  packages or environment. Named inputs can be outside the project.
  Automatic evidence covers project files and folder activity the
  recorder heard. Native code and other processes can read files it
  missed. *Ready* goes only as far as that evidence. The row says what
  it watches and which large inputs it checked by size.
  Where the record does not show a thing, a scenario says "not
  known": for a step that was edited, and for a branch of which line
  tracing cannot tell whether it was entered or only tested (`except
  ValueError: pass`).
  "Reached" says that the step ran, not that it did the right thing.
- "Confirmed by a person" is what the extension writes on your click. The
  command line takes the same flag from anybody who passes it: assistants
  are told not to, and nothing enforces it.
- Runs recorded before version-2 value digests (`sha256/2:`) are not compared
  with newer ones: record both again. The comparison says so; it does not
  guess.

## For developers

`AGENTS.md` is the starting point; `docs/HANDOFF.md` has the current state.
JavaScript runs as written. Python requires only the standard library.
The recorder can use pandas when available.

To share a clean copy, run `python tools/second_model.py make FOLDER`.
Append any extra files. Give each one a distinct name. The copy keeps
its starting commit at `refs/flowreview/handed`. To check the return,
run `python tools/second_model.py take FOLDER PATH… --dry`. Name each
file or directory you allow. A conflict or unexpected path found before
copying stops the batch. Omit `--dry` to apply it. Keep both trees idle.
Each destination is checked again before replacement. A late conflict
can leave earlier files applied. Use a trusted copy and starting ref.
Git replacement objects are ignored. Mark binary files with `binary` or
`-text` in the receiving tree's Git attributes to preserve their bytes.
Both directions scan paths and contents when `docs/local/private-names.txt`
exists. The scan reads UTF-8 and tries UTF-16 and UTF-32 on data containing
zero bytes. Review the files for private material the patterns could miss.

The preview at `tools/preview.html?data=demo-plan-scenarios&level=2&select=column_median&tab=step`
shows two scenarios. One needs a decision about an edited step.

```
python tools/run_tests.py       # Python and JavaScript tests
python tools/acceptance.py      # the end-to-end acceptance walk
python tools/build_vsix.py      # package
```
