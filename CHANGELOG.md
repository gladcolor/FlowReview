# Changelog

## 0.1.0

First version.

- **The quick check.** *Check What Changed* compares the folder with an
  earlier version in Git and says, by rules, what must fail, where a change
  goes wrong without a word, and what reading cannot tell. A report on the
  change can be held against it, and the numbers in a report looked up in
  the files its results are in. On the command line: `check-change` and
  `check-report`; as a Stop hook of Claude Code or Codex: `--hook`
  (*Copy the Hook That Checks Every Change*). It runs nothing and writes
  nothing into the project.
- **After every change, by itself.** When Python files are changed by something
  other than your own saving, the check is made, the verdict stands in the
  status bar and the page opens beside, without taking the keyboard
  (`flowReview.afterChange`: `open`, `status`, `off`). It shows what is new
  since you last pressed *I have seen this*. A change that VS Code does not tell its
  extensions of is found as well, at the latest some 20 seconds later (longer in very large folders).
  A change that was committed and then amended or rebased is told like any other. When
  you have gone to another branch, the page says that it tells only what is not committed.
  When a change could not be checked (no Git in the folder, say), the status bar says so.
- A file that was deleted or renamed and is still imported somewhere is told with the line.
- When a report says that the results stay the same and the same call gives something else now, the check says that it does not hold, with both values. A result that changed is named in the first lines.
- The command line and the hook judge by the kept runs as the page does.
- A task or a report pasted for one change is forgotten with it, and not held against the next one.
- A notebook that still calls a function the old way, or imports one that is gone, is told with its cell, and a press opens that cell.
- Large projects are checked three to four times as fast as before, and the status bar says when a check is going on.
- Python files that OneDrive (or the like) keeps only in the cloud are not fetched by a check or by the overview; it says which were not read.
- The parameters of a function called `top` are no longer said to be undefined.
- **What the program does now.** The page has the flow of every changed function
  step by step, with a value followed on a press; the parameters that steer it,
  before and now; what a run before the change and one after it really gave;
  and what was verified of the flow of the values (a name read that nothing set,
  a result nothing reads, an argument that lost its part in the result, a key
  nothing writes, a result taken apart into the wrong number of values). Values
  that are pictures stand beside each other. A run can be repeated by itself
  after each change, once you turn that on.
- **Before and after, from the first change on.** *Run it before and after…* on the
  page, or `flowreview_record.py --beside`, makes one call on your code and on the
  version before the change, in a temporary copy. Without a run to repeat it takes
  the tests nearest to the change and keeps the one that shows the most. A result with
  named parts is told part by part. A test that passed before and fails now is wrong.
  One that failed before the change too is not held against it, also where its message names
  a temporary folder; where it fails in another way now, you see what it said then and what it says now.
  A test that fails only together with other test files, or only now and then, is not held against it either.
  Tests that were there before the change are tried before those that came with it,
  and a test that came with it is marked as such, also where passing tests are counted.
- When a file that is not Python changed (a configuration, a web page, a table), the tests that come to the code
  that names it are found and run as well. Before, "no test reaches what changed" was said of a configuration that
  two tests read.
- A change of `requirements.txt` alone is no longer called "the same program".
- Where tests passed and something is still open, the first line says how many of the changed steps were seen to run.
- What two runs show by themselves is told: a call that went through and stops
  now, and a result that has no value any more. It is the first sentence of the
  page, and such a change is never said to hold. A step the run did not come to is
  named. The numbers of a report are held against what the run on this code gave.
- Turning the repeated run on is a yes to one command and one kept run, and runs
  what is there now. When either is another one later, it is off again. Passwords and keys written out in
  the code or given to a run are shown as `•••`.
- **In words, where you ask for it.** An assistant or a language model of the
  editor writes a sentence for the steps that have none (`explain`). It is
  marked, and refused when it names what the code does not have.
- A definition whose name was in use is told: it replaces the one that was there, a
  call that does not fit it any more is wrong, and a test of the same name is never run.
  A wrong call inside `pytest.raises` or `assertRaises` is what the test is about, and no finding.
- Three false notices less, found in the history of real projects: a function that is called by a name put
  together at run time is not called unused; a value that comes with one that was looked for and found is
  not called unset; nor is a list that is made and filled under the same condition.
- A project whose packages import everything from each other (`from … import *`) no longer keeps the check busy for minutes.
  When Git fails to read something it is asked once more, and the error says what Git said.
- A finding can be called meant, or handed to an assistant to be repaired.
- **What was asked for.** The task can be held against the change
  (*Check it against what was asked for*, `--asked`): what it says must stay
  and changed, what it says to add and is not there, what it names and nothing
  touched, what changed beyond it. By names and plain wordings, in English and
  Chinese.
- **The hook knows the message.** It is told when you send one, so after a turn it
  speaks of that turn only, sees what was committed in it, and says when something was
  changed that the message said to leave alone. "Don't change any code yet" is
  understood too.
- The findings of the quick check are in Chinese on a page in Chinese, in the
  hook copied from it, and with `--lang zh` on the command line.
- **Its tests, when asked.** *Run its tests…* on that page, or
  `flowreview_record.py --changed`, runs the project's tests that reach the
  change and what is kept on it, notes which of the changed steps they
  executed, and names the ones they did not. "Tests pass" in a report is held
  against the result.
- **The same inputs, before and now.** The same button gives each changed function
  the inputs of the tests on both versions, and the page shows for which of them it
  answers otherwise, though every test passes. "The results stay the same" in a
  report is held against it.
- Two projects can have a test recorded at the same moment. Both used one
  temporary folder, and the second emptied it under the first.
- The version before a change is laid out in the temporary folder, and a Git
  command of a test that runs there does not find a repository that folder
  happens to lie in.
- A matching ordinary run can finish the comparison while a named scenario
  still needs a replay. The plan now offers *Record it…* in that case.
  The listing checks successful scenario summaries against available run
  records. Older checks and rules need evidence of entry for failures too.
- Forgetting a step or removing a scenario shows how many open requests
  share it. The response lists their ids. Acceptance keeps outstanding
  items in the status history. A missing run file leaves a historical
  result that can still count. The canvas omits unavailable links.
- The recorder accepts positional lists and checks call JSON before
  running. Invalid calls give `usage` and exit 1. Scripts keep every
  argument after the first `--`. Run comparisons retain folder differences
  even without saved calls. Lock files stay inside the store.
- The preview checks both runs and includes the historical graph.
  The integration check saves distinct choices and verifies the exact
  recording. Its test controls check visibility, scope and enabled options.
  The handoff tool checks Git, paths, private names and conflicts before
  applying a batch. It preserves binary bytes.
- Writers now distinguish threads and keep their lock throughout long
  updates. A bundle retries when it detects a concurrent save. A failed
  module import no longer executes the module a second time.
- A plan can name several scenarios. Repeat `--scenario` on `request add`
  or `request plan`. Older single choices still work. Each item has a
  recording command and a link to its row. One comparison uses the named
  run or the first suitable last run in the order chosen. A separate
  call or folder needs its own `--like` recording. *Show scenario* leads to the row, which
  says what the last run did at an edited step when the record shows it.
  *It is this step* can settle the plan without a second run. Removing a
  scenario leaves its item open. Removing it during replay leaves the
  run in the store and reports its id (`scenario-removed`, exit 1).
- Checks, rules, requests and effects distinguish a miss from a run that
  does not show whether the step was entered (`unproven`). Checks and
  rules refuse `--cwd` and use each call's saved folder. A change of
  source during a check, rule or scenario keeps the comparison as history
  and adds a warning. Exit 5 replaces 0. Exits 3 and 4 stand.
- Scenarios say only what their record shows. A review of the entry below
  by nine agents found 33 ways in which a scenario said more. A kept step
  is a statement (`mustReach[i].code`, for a group `members`): a run
  answers reached, not reached or **not known** (`gone`, `changed`,
  `unproven`; `NOT KNOWN …`, exit 5; states `not-known` and
  `other-files`). What an edited step is, a person says: *It is this
  step* / *Forget this step* (`scenario step <id> --accept|--drop NODE`),
  and the last run is read again with nothing run. A run record says what
  a run looked for and did not find, the folders it listed, the project's
  code it loaded outside the graph (`files.absent`, `listed`, `code`) and
  whether its source moved while it ran (`sourceMoved`). Changes to source
  or loaded code can invalidate scenarios, checks, rules and plans.
  Changes to watched data affect readiness for another run and can
  disqualify a plan's run after the change. A waiver cannot settle the
  scenario item, even when no difference is found (`waived`). A scenario
  lists gaps in its evidence. A damaged record stays in the file while
  the others work. A run handed in from a file starts as "not run".
  The recorder's line in an assistant's task no
  longer runs the project under `-I`; the extension asks the model
  (`scenario show <id> --thorough`) before it types a scenario's line.
  Built by three Claude agents to a written contract, then verified and
  finished by GPT-6.3 Astra in three runs (each half apart, then across
  both), which found 16 more defects and added 78 tests.
  `tools/second_model.py` makes the clean copy such a run works in and
  takes its changes back.
- Scenarios: a way to run an entry that a person kept, to be run again the
  same way (`python/flowreview/scenarios.py`, `scenarios.json` in the store,
  `scenario add|list|show|remove|step`, `bundle.scenarios`). Kept from a run that
  is on record: its call, the folder it was started in, the input files it
  named and the files it read, and the steps it is kept to reach.
  `flowreview_record.py --scenario <id>` makes the call again on the source
  as it is and prints `REACHED`, `NOT REACHED` or `NOT KNOWN` for each step.
  A completed replay exits 3 on entry failure and otherwise 4 on a known
  miss. If neither applies, uncertainty or source movement gives 5.
  Otherwise it exits 0. It checks the watched files before
  replay. A missing required file prevents it. `--changed-inputs` allows
  certain differences. *Keep as a scenario…* in the Runs tab offers
  eligible selected or pinned steps the run demonstrably entered.
  The canvas shows the scenarios of the flow with their call,
  what the last run reached and what is not as it was; how many files it
  watches, and which input was taken by its size because it is too large to
  read each time (`readiness.bySize`); *Run…*, or *Run on the files as they
  are now…*. The run it makes is an ordinary run somebody
  set up, so it can be the run after a change of a plan. The task for an
  assistant lists the scenarios with the line that runs each. Proposed by
  GPT-6.3 Astra in its review of the plan; built by the two models at the
  same time to a written contract (Astra: model, recorder, command line and
  24 tests; Claude: extension host, canvas, the checks in real VS Code).
  Reading the other half added two things: an input that names a word and
  not a file is not looked for, and the canvas does not read a large input
  file again each time it asks.
- What will settle a request, said when it is asked
  (`python/flowreview/plan.py`, `request plan`, `request.verification` in
  the record). A plan can name a comparison run, scenarios, rules and checks. Only a person says it. The task for an
  assistant lists it. With a comparison run alone, the command that makes the run
  after the change is `flowreview_record.py --like <run>`. It records the entry
  again with the call and named inputs of an earlier run (`like`). The
  request shows where each thing stands (`plan.items`, `open`, `settled`),
  offers what is missing, and reads the effect of the change off the pair
  of runs that was named and no other. A run of the new version that was
  called another way does not count as the run after the change. Nothing
  accepts a request but a person. The form of the plan was proposed by
  GPT-6.3 Astra in its third review; Claude built it.
- After GPT-6.3 Astra reviewed the plan (43 failing tests, one for each
  thing it found; `tests/python/test_review5_plan.py`,
  `tests/js/review5.test.js`), what counts as the run after a change is
  narrower, and says why when it does not count: a run of the same entry
  with a call written down as one, of the text the files have now, that
  reached the step, on the same input, and recorded here. New states of the
  item: `imported` (the record came in with `run import`), `unproven`,
  `analysis-failed`; of the run from before: `unfit`, with the reason. The
  run the request shows and the run the plan ticks are one run. On an
  earlier graph, and on the graph of another entry that holds the step, a
  plan is shown as it stands on the current graph of its own entry.
- A run id is taken once: `run import` and the recorder refuse another
  record under an id that is in the store (`run-exists`). Before, `--like X
  --run-id X` replaced the run from before with the run after.
- The recorder makes a call again as it was made: the project's own modules
  are compiled from their source (bytecode of the same size and time is no
  longer run in place of an edited file), input files are summed before the
  entry runs, the folder it was started in is kept and used by `--like`,
  `--check` and `--rule`, a function entry no longer sees the recorder's
  options in `sys.argv`, a folder of the entry's name beside it is not
  imported in its place, the graph is made with the settings the entry was
  analysed with, and a call that does not come back from JSON as it was
  given (a tuple, a number as a key) is marked as one that cannot be made
  again.
- `"human": "false"` on standard input is refused (`payload-invalid`); it
  counted as a person. A request that says what will settle it is moved to
  another step by a person only. A check or rule result that does not say
  which text it was got on is stale. A run that names one entry and the
  graph of another is tied to no graph.
- In the side panel: while the plan is being changed, *Save* is the only
  primary button; a failed run is offered for recording once; a step that
  cannot be found is not offered a recording; a plan can be taken away when
  nothing is left to choose from; a chosen run that is gone stays chosen and
  is said to be gone, and *Save* waits for another choice; *Copy as text*
  carries the run, the rules and the checks; the task for an assistant
  names no run or check that is not there.
- *Show the run that reached it* puts that run on the graph by itself: two
  runs set side by side give way to it (before, the button did nothing
  while a comparison was open).
- The pictures `tools/run_integration.py` takes in VS Code name the person
  of the scenario `reviewer`, not the Git user of the machine.
- Rules: what a person says must hold between two calls. Under a comparison
  of two runs that were started differently, *State a rule about this step…*
  keeps "between these two calls this step must record the same" (or
  "something else") with both calls (`rules.json`, `rule add|list|show|remove`,
  `bundle.rules`). `flowreview_record.py --rule <id>|all` makes both calls
  again and compares the step between them. A rule that fails when it is
  stated is a requirement: *Ask for a change…* writes the request, and the
  task for an assistant lists the rules of the flow, how each stands and the
  command that runs them. A closed card says when a check or a rule inside
  it does not hold. The rules model and its recorder mode were written by
  GPT-6.3 Astra on a copy of the repository and taken over as a patch.
- Evidence over every execution of a step (`outputEvidence` in a run
  record): a step in a loop is no longer compared by its first execution
  only. A value that agrees the first time and differs later is shown with
  the last values kept. Where the record does not support "same", a
  comparison, a check or a rule says *not comparable* and names the gap; a
  check has the new status `not-comparable` and does not pass on it. Also by
  GPT-6.3 Astra, as a patch.
- Found by a review that GPT-6.3 Astra made of the project, and fixed, each
  with the test that showed it: a changed import did not show as a changed
  step (the imports a step's names are bound to are now part of its digest:
  `digest.imports`, diff reason `imports`; graph versions of flows that use
  imports changed for it); two different values could share a digest
  (value digests are now `sha256/2:`, with length-prefixed strings; digests
  of different formats are never compared); the call of a run was noted
  after the code had run and could show arguments the code had changed; a
  failed run counted as having observed a step (`observedFailed`, and
  accepting is not offered on failed runs only); a file was credited to a
  run that had only opened it (`files.state`, `afterRun`); "nothing else
  differs on disk" was said of what had not been compared (`unread`,
  `bySizeAndTime`); two processes writing review records at once could lose
  one (`reviews.lock`, `store-busy`); a file written outside the project was
  recorded with its absolute path.
- Accepting a request and keeping it as a check keeps the run the person was
  shown, and is refused for a run that did not observe the step. With no
  run shown nothing is kept: the request offers to put the run that reached
  the step on the graph first.
- Runs the recorder makes for a check or a rule say so (`madeFor`). They say
  whether the check or the rule holds, and are not what a change is seen in:
  a request is `observed`, and its effect read, only on runs somebody set up.
- Found by a second review that GPT-6.3 Astra made, of the project with
  rules in it (25 findings, each with a failing test), and fixed: a rule
  passed when the output it was about had disappeared (`basis.outputs`,
  `lastRun.outputs`); two runs of one graph and different source text were
  set side by side (`contentDigest`; a rule on them is refused, a replay is
  not comparable); a pass stayed current when the source no longer analyzed
  or a file of the flow was edited without changing the graph (stale);
  two sequences with an execution without a digest in each were called
  different; a sequence digest of another format was compared; a set was
  hashed by what its members print as, a table without its column names,
  `bytes` like `bytearray`; a result without a digest could read "same";
  a record with two observations of one step lost one; a note under
  `params` could stand in for a call; storing a call sorted the keys of a
  dict argument; two runs in one second shared an id; `--check all` ran
  every check in one interpreter; an import used as a default did not
  change the graph; a later value was shown against one of another
  execution (`execution`); `request list` left out failed runs; the task
  told an assistant to run every rule in the store (`--rule <id>` now); a
  rule result that arrived while the canvas was loading was missed; a
  stale check drew the sign of a pass.

- Several change requests as one task: the requests nobody has acted on can
  be handed to an assistant together (*Hand all to an assistant…*, `request
  show a,b`, `request handoff a,b`). When several were carried out between
  the same two graph versions, each says which changed steps are its own
  and which another request's (`state.since.steps[].own` / `by`), and what a
  change did to the values sets apart the steps that moved because of
  another request's change (relation `other`).
- What else changed on disk: a note of the project's files is taken when a
  request is handed on (`manifests/` in the store), and the request then
  lists the files that differ and are not source the graph reads
  (`state.files`), with what recorded runs wrote set apart. An assistant is
  told to remove what it made on the way and to name what stays.
- A recorded run says which files of the project it read and wrote (`files`
  in the run record: what Python opened while the target ran), and the Runs
  tab lists them.
- A changed step that no run of the current graph reached is said not to
  have been seen, on the request and in its list of changed steps.
- What is typed into a terminal is written for the shell that terminal runs
  (PowerShell, cmd, bash and the like: `src/shell.js`), and what you type for
  a run never goes on the command line: a script's words are read from a
  file, as a function's arguments already were. Before, a script's
  backslashes were turned into slashes on Windows, and nothing had ever been
  run through a shell.
- Codex is started by the full path of the copy that was found complete, and
  with `--no-daemon` where the installed version knows that option. In a
  terminal of VS Code the bare name could find another copy, which stopped
  with "this CLI has no complete local package".
- What a change did to the values, in the request (`python/flowreview/effect.py`,
  `request effect <id>`, `bundle.requests[id].effect`): the last run of the
  graph the change was asked on against the latest run of the current graph,
  started the same way where such a pair is on record. Every step that
  recorded something else is listed by function, with the value before and
  after cut to the part that differs, and related to the change by the graph:
  the step asked about, another changed step, one that follows from the
  change, or one the graph does not explain. An assistant handed the request
  again reads the same in its task.
- *Show on the graph* on a change request marks every step that differs from
  the graph the change was asked on, wherever it is, opens the way to each
  and steps through them.
- A walkthrough in the Welcome page (*Work on behaviour with Flow Review*):
  the loop in seven steps, with pictures.
- Change requests: say on a step what it should do instead (`request add`,
  *Change this step*). A request is handed to Claude Code or Codex with a task
  built from the model (`request show`), the assistant reports through
  `request report`, and where the request stands is read off the graph:
  asked, handed, reported, changed nearby, changed, observed, accepted,
  withdrawn. Only a person accepts or withdraws. The project page lists what
  is being changed.
- Checks (`check add`, `check list`, `flowreview_record.py --check <id>|all`):
  an accepted behaviour of a step, kept with the call that produced it and
  run again on demand; "Accept and keep as a check" on a request that a run
  has observed. A request also says which steps differ from the graph it was
  made on, and when a run ended without reaching its step.
- Captions (`caption list`, `caption set`): one line on what a step does,
  where the source has no docstring or comment, from an assistant (marked as
  inference) or a person. An overlay like stages: no new graph version.
  *Read: behavior* shows a step's words first and its code under them.
- *Record a Run of This Flow*: runs the entry under the recorder in a
  terminal, after asking, and imports the record.
- In the project graph an entry called `main` (or a name several entries
  share) is labelled by its file, and says what its file's docstring says.
- Network view, bundled: rows of independent statements no longer walk
  sideways; the line takes small steps in one.
- Static flow extraction for Python: steps, branches, loops, try/with blocks,
  project calls opened in place, data flow by variable, in-place mutation,
  effective parameters, data reads and writes, explicit unknowns.
- Canvas with pan, zoom, search, collapsing, control and data flow layers.
- The whole project as one graph (`analyze --entry :project`, the command
  *Whole Project as One Graph*): the entries a scan finds under one root, each
  a call to its function; stages, review records and runs show on it as on an
  entry's own graph.
- The same at every scale: the line above the graph starts at the project; a
  closed stage, loop or call says what is still open inside it (calls decided
  at run time, changes not observed, open records, an assistant's findings),
  rolled up through calls; a step says under which conditions it runs.
- Codex is started in the review store with its sandbox set to write only
  there, so the project is read-only for it; a complete Codex and an ordinary
  Python are looked for when the ones on PATH cannot be used in its sandbox.
- Project overview: a scan of the whole project (nothing run, nothing
  written) shown on one page: entries, inputs, outputs, what changes behaviour,
  files. `overview` on the CLI; notes with authors in `overview.json`.
- Ask a command-line assistant (Claude Code, Codex, or your own command) to
  describe the project, name the stages of a flow or review a flow: the task
  is written to a file, the command is shown, the assistant runs in a terminal.
- The function picker lists functions before "the script itself".
- Levels. A long function opens as its stages: groups of consecutive steps,
  taken from the paragraphs of the source, proposed by an assistant through
  `stage add` / `stage set`, or made on the canvas (select steps, "Group…").
  Stages are stored in `stages.json` beside the graph and change no node,
  edge or graph version. "Level: Auto 1 2 3 4" in the toolbar; by default a
  container shows as many of its levels as fit under 24 cards. Double-click a
  stage, loop, branch or call to see it as a graph of its own, with the way
  back above it. An opened stage stands for its steps in the edges; the exact
  edges of a step show when it is selected.
- Bundled data flow (the default): an arrow to the next row; everything kept
  for later along one line beside the steps of its container, taken off it
  with one arrow per step that names what is taken; straight stretches and
  rounded turns that pass behind no card; one column, read downwards.
  Selecting a step picks out its own paths. "Data flow: all" draws every edge
  on its own, as before. A closed loop or branch, selected, now stands for the
  steps in it, as a stage does.
- Network view (the default): steps as cards, each placed near the cards it is
  connected to; edges that name the variables they carry; opened functions,
  loops and branches as nested regions; a long flow set in columns. A card can
  be dragged to another place and stays there; "Tidy up" puts all back.
- Rows view: the same cards in rows on one axis, in execution order, with long
  edges in lanes beside them. Outline view: nested boxes that follow the source.
- Values panel: what a run recorded for the steps you pin, in a strip under the
  graph, with both runs side by side during a comparison. Optionally under the
  cards instead.
- Image values: the recorder keeps small previews of image-like arrays, and the
  values panel shows them as pictures (`run preview` returns one to a script).
- Baseline confirmation and comparison, including implementation and parameter
  changes that leave the flow's shape unchanged.
- Run record import, observed-path overlay, and comparison of two runs.
- Review records bound to steps and graph versions, with re-association.
- Comparison plans and export of a human-confirmed expectation as a regression
  check description.
- AI bridge: previewable context, clickable `[[fr:...]]` references, and a local
  query command line shared with assistants.
- Optional run recorder.
