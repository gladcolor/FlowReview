# Handoff — live status

_Last updated: 2027-01-01 (session 2). Everything above "Where things stood
on 2026-12-12" is the state now; what follows it is older, kept because it explains why
things are as they are, and dated where it matters._

Read `AGENTS.md` first (it is short), then this section. That is enough to
start.

## Now

**What it is for**, in the owner's words (2026-12-12):
"FlowReview主要是用基于规则的分析，对冲生成式编程和报告，起到快速检查的作用。"
(FlowReview is mainly for hedging generative programming and reports with
rule-based analysis, as a quick check.) That is the yardstick for what to
build next.

**What was added for it** (2026-12-29): the quick check. It starts from a
change in Git, whoever made it, and holds the assistant's report against it.
When a person asks, the project's own tests are run and noted as evidence.
When the task is pasted, the change is held against that too; the hook of an
assistant takes it from the message itself.
Everything built before (requests, runs, rules, checks, scenarios) is what
turns its "cannot tell" into an answer.

**What the owner asked for next** (2026-12-30), verbatim:
"这个插件要有很强的交互，每次AI改了代码后，插件需要以rule-based的方法，提取流程，verify data flow" and
"插件需要以直观的方式，汇报代码的实际运行结果，重要参数、算法等等，可以使用一定的LLM。"
(Strong interaction: after every change by an AI, extract the flow by rule and verify the data flow;
report in an intuitive way what the code really gives, its important parameters and its algorithm; some use of an
LLM is fine.) Built: the check is made by itself after such a change and its page opens beside; the page has
the results, the parameters and each changed function step by step. See "After every change" below.

| | |
|---|---|
| In the editor | *Flow Review: Check What Changed*, "What changed" in the sidebar: `src/check.js`, `media/check.js`, preview `tools/check.html?data=demo` (`&lang=zh`, `&theme=light`, `&said=1`, `&asked=1`, `&error=git-missing`) |
| On the command line | `check-change`, `check-report` (reference: `docs/MODEL_AND_QUERY_SPEC.md` §5e) |
| After every change | `src/watch.js`, setting `flowReview.afterChange`; the flow in `dataflow.py`, parameters and sentences in `account.py`, what runs showed in `outcome.py`, drawn by `media/checkflow.js` (preview `tools/check.html?data=flow`, `&pick=impute_missing:3`) |
| Its tests, when asked | *Run its tests…* on the page, `flowreview_record.py --changed`: `python/flowreview/tested.py` (what to run, what became of it, `cache/tested.json` in the store) and `testrun.py` (the program that carries the tests out and notes the lines; one file, no import from the package) |
| The same inputs, before and now | the same button: `python/flowreview/answers.py` and `given.py`; the page `tools/check.html?data=answers` |
| One call on both versions | *Run it before and after…* on the page, `flowreview_record.py --beside`: `python/flowreview/beside.py`. So the first change anybody looks at has results to show |
| In an assistant | `check-change --hook`, for `UserPromptSubmit` and `Stop`; the command *Copy the Hook That Checks Every Change* gives the text for its settings |
| The model | `versions.py` (two versions, one held in memory), `steps.py` (a function as steps, side by side), `problems.py` (what must fail), `changecheck.py` (what to look at, what was not seen, the verdict), `reportcheck.py` (the report, its numbers), `taskcheck.py` (the task), `asked.py` (the message the hook keeps), `chinese.py` (the sentences in Chinese), all in `python/flowreview/` |

**Verified on 2027-01-01**, on the code as it is: Python 1094 tests (2 skipped), JS 275, acceptance 38 of 38, the package built and its content checked,
real VS Code 1.151.1 48 of 48 checks. The test files of "The same inputs, before and now" and of what runs the tests (`test_answers`, `test_review15`, `test_review16`, `test_tested`, `test_beside`) and `test_named_files` also pass on Python 3.9 and 3.12. **One run on 2026-12-31 had 27 of 46**: the canvas did not follow a file that was written while it was open, and nearly all the rest hangs on that step.
VS Code's own logs of that window have no event for the file, which was written some 24 seconds after the window opened, and in another window its file watcher had crashed and been started again.
So the editor can miss a change, and a page that was not told goes on showing the old verdict. `src/sweep.js` looks for what it missed ("After every change" below).
Why the event did not come in that one window is not known, and the failure was not made to happen again: the repair is shown with a watcher that was made deaf, not with that window. `test_beside.py` (22) also passed under
Python 3.10 without pytest and 3.12 with it, where a real tensor of torch was tried too. The run with a real assistant (`--live`, 3 of 3) is from
earlier that day, before `--beside`. The first use was rehearsed on the code as it is now (`--live … --first refactor|feature`, "The first use, with a real assistant" below): 3 of 3 each. `test_beside.py` also passed again under
3.10 and 3.12. On 2026-12-29 `test_tested.py` also
passed under Python 3.12 with pytest, and 3.10 and 3.12 without.

**Not verified:** the hook inside a running Claude Code or Codex (its input
and output follow what both document; the command was run in cmd, PowerShell
and Git Bash with an event on its input). A language model of the editor writing the sentences (the call is tested
against a stand-in). The yes to running on both versions and to
running by itself, pressed by a person: the run in VS Code sets it. Two folders in one real window (only on the stand-in of the editor). Nobody has used any of this with a
mouse. The owner had this build installed on 2026-12-30 (22:16), and has not said anything about using it yet: **what they find comes before any new feature**.
On the same evening they said yes to committing and pushing all of this. Every later commit is theirs to ask for again. What was
repaired in the night to 2026-12-31 (false notices, the endless search for a name, Git asked twice) they had committed, pushed and installed the next morning.
`src/sweep.js` came after that; they said yes to committing, pushing and installing it the same day.
The repair of the false "does not hold" for tests that had failed before (2027-01-01) is the latest; they said yes to committing, pushing and installing it the same day.
The repair of the kept moments (a rebase or `--amend` hid a change, "After every change" below) is later still; they said yes to committing, pushing and installing that too, the same day.
What had passed in silence (`tests/python/test_quiet.py`, "Nothing changed" below) was repaired after that; they said yes to committing, pushing and installing it, and that they have not tried the page yet.
After that (night of 2026-12-31): the speed on a large project, files that are only in the cloud, "Checking the change…" in the status bar, the function called `top`
(`tests/python/test_large.py`; "It has to be quick" below); they said yes to committing, pushing and installing it. `test_large.py` and `test_changecheck.py` also passed under Python 3.9, 3.10 and 3.12. In the run in real VS Code the clipboard could not be looked at (locked screen).

### The quick check: what holds it together

- **"Nothing changed" and an empty status bar are claims too.** On 2026-12-31 some twenty ways a wrong change can arrive were tried, each in a
  repository of its own (`tests/python/test_quiet.py` has those that had been told wrongly). A folder without Git, a refusal of Git and a check that failed twice are said in the
  status bar ("Change not checked", `Watch.unchecked`) and by the hook ("NOT CHECKED"). A repository inside the folder is noticed when its Python files change (`versions._inner`), and not read. An
  import of a file that is gone is named with its line (`import-gone`): to look at, because a library of that name may be meant, and never "holds" while it is there.
  **What still passes in silence:** a change in a folder Git ignores; a submodule whose files changed without a commit in it, when it was clean before; what an edited notebook
  itself does (only that it changed is told).
- **"The results stay the same" is held against both runs** (`reportcheck._trust`, `outcome.otherwise`, `outcome.steady`, 2026-12-31). Found with the practice project below: an assistant's "only tidied up, the results are the same" stood beside
  5.42 → 4.05 from two recorded runs, and the verdict was "holds". It is `wrong` only where nothing else can explain it: said of the whole change (`_PARTLY`, `_of_a_part`, `_under`), made by `--beside`, the same when repeated, the same input. Git lays the version before out
  with other line ends on Windows; that is no other input (`_Check._as_committed`). A difference below 1e-6 is rounding. The command line and the hook looked at no runs without `--flows` and could say something else than the page; they look now.
- **A practice project for the owner's trial** lies outside the repository (the owner was told where): three changes to double-click, one with calls left behind, one that leaks the test rows into a mean and says that nothing changed, one harmless. The answers are in it.
  The whole guide was walked through in a VS Code of its own (the files started as by a double click, the dialogs answered by a script): the page comes by itself after 2 to 4 s, both sides after 5 s, all three verdicts right. Not seen that way: the question
  whether the folder is trusted, and a person. It showed that a report pasted for one change was held against the next (`CheckPanel.elsewhere`). A script that answers dialogs has to lie inside the folder of the extension: one outside has another `vscode` object, and the real dialog waits for ever.
- **Notebooks that call what changed** (`notebooks.py`, 2026-12-31). A notebook is no file of the project: no graph, no steps. Its cells are put one after the other and held against the code before
  and after; only what fitted before and does not now is told, with the cell (`cell` in the finding; the page opens it as a cell). They are read only when a change takes something away or adds a name, 168 MB of them in 0.9 s.
  Silent where it cannot be sure: a cell that is not Python, a name set twice, anything after `%run`. Shown on real code: 781 commits of four projects with 6,665 callers rewritten as notebooks gave no false one;
  with functions changed in memory, 96 broken uses were told of files and the same 96 of notebooks; all 49 code cells of the five real notebooks at hand could be read. What 301 commits without notebooks give is the same, letter for letter.
- **Before a push, look for private names with something that proves it ran.** On 2026-12-31 `grep -i -F -f names` of Git Bash crashed, printed nothing, and I read that as "clean"; its `grep.exe.stackdump` went into the
  commit with `git add -A`. The scan was made again in Python, with a line that must be found: nothing private in the last five commits. The file is out again. Look at `git diff --cached --name-only` before a commit.
- **It has to be quick on a large project, and fetch nothing.** The trial steps the owner was given, rehearsed on a copy of a real project of theirs (650 Python
  files, 9,000 data files not committed): the verdict was right and took 31 s, 17 s with nothing changed, with nothing on the screen meanwhile. Now 9 s and 4 s, and the status bar says
  "Checking the change…" after 0.8 s (`Watch.working`). What it had been: `read(limit)` made room for 64 MB before each small file (6.6 s, twice); every function's reach followed anew (now
  once for all, `_Scan._close`); both versions parsed (`Project.twin`: what is the same is parsed once); the same tree walked by some eight rules (`ModuleInfo.nodes`); Python's garbage collection going
  through all of it (`flowreview_cli.py`). Where nothing changed the project is not scanned at all. What is left is Git (20 calls), the look at 9,000 files by size and time, and parsing.
  **Files only in the cloud** (`project.in_the_cloud`): 453 Python files of that project were; a check, the overview and the note of the files would each have fetched them one by one. They are left there and
  said to be unread (`away`). To try it on a real project without risk, `open` was replaced by one that refuses such files: nothing asked for one.
  On that project itself, in OneDrive's folder and with the change made in memory only, a check takes about 5 s with nothing changed and 10 s with the change.
  Held against its last commit (*Compare with…*: 677 changed parts, 9,600 files) it took 53 s, now 31: the name of each of some 5,000 documents was searched in each of 650 files (`_in_the_code`), and what a
  function gives back was worked out anew each time it was asked (`Flow._gives_on`). The page of it (3.7 MB, 7,000 elements) is drawn in 0.25 s, with the three true errors on top.
- **Three levels; two decide.** `wrong` makes the verdict "does not hold",
  `unseen` makes it "cannot tell", `look` decides nothing (but `import-gone` rules out "holds"). An intended change
  of a value is not a defect.
- **Silence where reading cannot settle it** (`problems.py`). A false "wrong"
  costs more than a missed one. When you add a rule, run it over real history
  first: that is how every one of the present exceptions was found.
- **A name that was taken** (`problems.taken`, `_Module.last`, `changecheck._taken`): a second definition in the same scope replaces the first without a
  word. I did it to `changecheck._alike` myself; reading said nothing, only the whole test suite did. Tried on 26,863 files of installed
  packages: 11 found, every one a real double, most of them tests that never run. The same trial showed a false "wrong" that had been there for long: a call that
  is meant to be refused, inside `pytest.raises(TypeError)` (`_guarded`). Over google/genai, numba, pandas and scikit-learn (3,097 files) `call` says nothing now.
- **A function can be found by a name that is made up while the program runs** (`changecheck.looked_up`, `_looks_up`). In the history of a real
  project 8 of 10 functions called unused were reached by `globals()["prefix_" + kind]`. Where a part of the name is written down it is a pattern;
  where not, every function of the file (or every method) is left alone. `getattr(x, name)` counts for the methods of others only where the result is called.
- **A function called `top`** had every parameter "not defined": `symtable` takes a table of that name for the module (seen in Python 3.9 to 3.12). Found by running the check on the owner's project as it stands
  (678 changed parts), where the other three of four "wrong" were true.
- **Files that import everything from each other** made the search for a name try every way through them, which are millions (`Project.resolve_in_module`,
  `Problems.defines`). One file of an installed library kept the check busy for minutes. Each file is asked once per name now, and the answer is kept.
- **Only what is new.** `_as_before` drops what was so in the old version.
- **A step is compared by its code**, not its text: layout, comments, type
  notes and docstrings do not count. A caller that only follows a rename is
  `renames`, not a change of behaviour (`_renames`, `_follow`).
- **"Holds" needs every changed step seen to run** (`_waiting`). What leaves no
  step behind is shown otherwise: a file or function that is gone, when all
  tests pass; another order of definitions or other imports, when the file was
  loaded.
- **The old version stays in memory.** `VersionProject` answers for files that
  are not on disk. Nothing is checked out.
- **Git starts no program and fetches nothing** (`versions.git`): filters of any
  configuration are switched off by name, `GIT_*` of the environment is
  dropped, Git is started by its full path. The person's own settings stay:
  without `core.autocrlf` every file with other line ends counts as changed,
  without `safe.directory` a trusted folder is refused.
- **Git must hold this folder**, not just some repository around it. A
  home folder can be a Git repository, and every project without one of its
  own lies in it then.
- **The page asks again when Python files are saved**; an answer that was
  overtaken by a newer question is never shown (`CheckPanel.load`).

### After every change: what holds it together

- **What counts as an assistant's change** (`Watch.changed`): a Python file that differs on disk and was not saved in
  the last five seconds from the editor in front of the person. An assistant inside the editor that edits the very document
  the person looks at passes for the person: the status bar follows, the page does not open by itself.
- **What it is compared with** is the moment the person last said *I have seen this*, else the moment
  the window was opened (`asked.mark`, `asked.moment`, `check-change --from auto`), else the last commit. Such a moment counts
  while its commit is in the history of what is checked out, and also after that on the branch it was kept on: the commit was
  written again (`--amend`, a rebase, one that has stopped half way too), and what was changed on the way is still new. **Until 2026-12-31 it was void then**, and a wrong
  change that was committed and rebased was told as "Holds. Nothing changed."; the hook of an assistant was silent for the same reason.
  On another branch it is void, and `since.left` has it: the text and the page say that only what is not committed is told, the status bar
  says "commits not looked at", and the verdict is never "holds" (`changecheck.left`). *Seen* is refused when the folder has moved on since the page
  was drawn (`stands`, `--expect`).
- **The editor's word is not the only one** (`src/sweep.js`). Its file watcher misses changes now and then. The Python files of
  the open folders are looked at by time and size, every 20 seconds, when the window gets the focus and after a save, and what
  nobody told of goes the same way as an event. The wait is at least 50 times as long as a look takes (measured: some 10 ms here,
  0.4 s in a folder of 23,000 entries), a file written in the last three seconds is left to the editor first, and a folder of more
  than 200,000 entries to the editor alone; the log says so. It lists folders and opens no file. What it finds stands in the log as "the editor did not tell of". A change that keeps
  both time and size is not seen.
- **The page never takes the keyboard**, and once closed stays closed until there was a break of five
  minutes. Changes come in bursts: it looks after 2.5 seconds of quiet.
- **Nothing runs by itself until the person turned it on**, in a modal question, for one call of their choosing.
  Then: once for each state of the code, after 20 seconds of quiet, never where a run has shown this code already, as a task
  of the editor. What is written during such a run is checked, and when the call has ended the code is looked at once more: a file
  written after its end was not written by it, and runs again; one written during it may be its own work, and runs again twice in a row at most.
- **The yes is to one command and one record** (`Watch.stamp`): the interpreter, the arguments and the content of the
  kept run. When one of them is another, the yes is taken back, and the page shows it as off; everything is looked at again
  just before the task starts, and the recorder compares the record it loads (`FLOWREVIEW_EXPECT_RUN`). Turning it off does not
  stop a task that VS Code already has.
- **A constant shows in the functions that read it.** When only `RATE = 2` changed, the runs that count are those that
  reached a reader of it (`_readers`). Before that, tuning one number showed no result at all.
- **A run speaks for a side only when every file it was recorded on is as it was**, whatever the line ends, and
  when it can be told which side that is. Two runs stand side by side only when they were called alike: entry, arguments, folder.
- **A tick is a claim too** (`Change.verify`, `checks`): "every result is read" stood under a function whose new result
  nothing read, because another rule had told of it. `bad` counts what any finding speaks of, `left` names what is not
  so without being one, and only with neither is there a tick. What cannot be said (a module, a function that gives
  nothing back, a `return` that gives nothing on purpose) is left out. In doubt there are two grades: no tick
  (`skip`), or no tick and no finding (`doubt`). An ordinary `with open(…)`, `and`, `or` or conditional value is no doubt.
- **A real assistant has worked under it** (`tests/integration/live.js`, `run_integration.py --live`; the preview `data=live` is what it did).
  Codex changed two files in one go; the page was open 4 seconds after the first write, the kept call had run on the new code 5 seconds later. Three
  runs of it showed what no test had: an edit less than a second after the repeated run was taken for that run's own and never run
  (`Watch.after`, `during`, `rounds`: looked at again when the call has ended, at most twice in a row); a yes given
  while a change is on the page did not run that change (`agreed`); "every fourth row" was not taken for `TEST_EVERY = 4`, nor `effect_se` for the function that gives
  it now (`reportcheck.says_value`, `_new_names`).
- **What two runs show is a finding too** (`outcome.stopped`, `emptied`): the split that Codex was asked for leaves no control rows, and `effect` became None. That stood in a
  table and nowhere else. It is the first sentence of the page now (`lead`, `changecheck._lead`), and a change after which every step ran and a value
  is gone is no longer "Holds, and nothing speaks against it": it cannot be told.
- **The first change has two sides too** (`beside.py`). On a real library there was no kept run, and the page could only ask for one and
  promise something for the change after. Now the same call is made on the folder and on the version before, in the temporary folder, after one question.
- **A library's tests are its calls.** It has no entry that could be started by itself. What a test got from the project is its result (`outcome._gives`).
- **The test that the change broke is the one to show** (`beside._worth`). The first version took the first test that passed. On a real library the first
  one had failed because of the change; it was passed over for the next, and the page said "Holds". Every test that comes to the change is
  run on both versions now, until one passed before and fails now.
- **What differs each time is not the change's doing**: seeds are set, and the present code is run once more (`unsteady`).
- **The first use, with a real assistant** (`run_integration.py --live <codex> --first refactor|feature`: no kept run, one ordinary test, the button pressed when the
  assistant is done). Both passed the first time, and both pages were poor. After a refactoring every number was the same and the page did not say so: the test
  wrote into a `TemporaryDirectory`, whose name is random (`recorder._Names`, a temporary folder of its own for a test). After a new feature the page showed the
  numbers of a toy test: Codex had written three tests, they call the changed function themselves, so they were the nearest, and the test that was there
  before, by which the effect goes from 4.375 to None, was not tried.
- **A test that came with the change is a weaker witness** (`_own_tests`, `_nearest`, `ran.own`, `tested.own`). Whoever wrote the change wrote it to pass. The others are
  tried first, one place is kept for it (what is new may be reached by nothing else), and where it is shown or counted the page says where it is from.
  Codex also made the earlier test expect the lost value. It fails on the version before then, which is no fault of the old code: `check.js` words it so.
- **Packages in `src` that nobody installed** (`testrun.sources`, `reach`): their tests are started with `src` on the path, by a script or by hand. The recorder and
  `--changed` find them now, also in a folder of a larger repository, and leave an installed project alone.
- **A page outside the window's folders** looks at the runs of its store by itself: the editor's watcher does not see them.
- **A loop is counted by its rounds**, by the first step inside it: its own line runs once more.
- **A question about one name can answer for another** (`dataflow.Flow._came`, `_Places`): `best = None`, a loop that sets `best` and `n`, `if best is None: return`,
  and `n` is set. Every statement that can have given `best` a value that passes the question has to be one with which `n` is set; anything else (a `del`, an `except … as`, an
  error that may be caught in between, a list that is filled instead of set) and it is told as before. It takes away a notice and gives a tick, so it was held against
  execution: 130,000 random small functions, in 4,432 of them it spoke, 532,000 runs, never wrong; made worse on purpose in two ways, the trial noticed both.
  `if log: seen = []` with `if log: seen.append(v)` in a loop is silent too: the `append` had been taken for the place that makes the list.
- **A corpus holds the rules to the truth** (`test_review14.py`): 138 small functions are executed, and every tick and finding has to
  agree with what they did. It also asks for at least 290 ticks, because saying nothing would pass the rest.
- **Secrets**: `veil.py` takes the value out and leaves the line. It goes by names and by the look of a key, so it is no
  guarantee.
- **The wires are drawn again when the rows move** (`ResizeObserver` in `checkflow.js`): pictures load after the first drawing.
- **The model's sentences are checked like an assistant's report**: a name or a number that the code of the step does not
  have refuses the sentence (`account.doubts`). The id of a step is made from its code, so a sentence ends with the code it was about.
- **Meant** is the person's word on one finding: kept in the editor's own storage for the project, by kind, place and wording
  (`idOf`, the same in `src/check.js` and `media/check.js`; a test holds them together). The hook and the command line do not know it.

### The tests as evidence: what holds it together

- **Only on a person's word**: a modal question in the editor, a command of its
  own in a terminal. `check-change` still runs nothing; it reads the last result.
- **A result is of one state of the code** (`tested.code_of`: every Python file).
  After any edit it is `stale` and decides nothing.
- **What kept a test from running is no evidence against the change**
  (`tests-cut`): a missing third-party module, settings pytest does not take, no
  pytest. Only a test that ran and failed is `wrong`.
- **A failure is held against the version before the change** (`tested._before`):
  the old version is laid out in the temporary folder and the failing test files
  run there. Failed with the same words: worth a look, not wrong (`tests-failed-before`).
  Failed there with other words: not wrong either, but the verdict is "cannot tell"
  and both words are shown (`tests-fail-anew`). Until 2027-01-01 that was `wrong`, and the words
  were compared with the numbered folder pytest makes for each run in them: every test with
  `tmp_path` in its message that had failed for months made a change "does not hold".
  What is made for one run is taken out before the words are cut and compared
  (`given.Describe.clean`, `testrun.Outcomes.failed`).
  What passed there, or is not there, and fails here is run once more on this code under the
  same conditions as there (`tested._once_more`): only the files with a failure, no calls noted,
  no fixed hash seed. Passes it now, it is `tests-unsteady`, "cannot tell". Without that a test which
  fails only after another test file was told as broken by the change. Where the
  project is installed in place, the copy would be tested on the new code
  (`foreign`), and nothing is said.
- **Files that are not Python are followed by their name** (`changecheck._named_files`, 2027-01-01): a function with the
  name of a changed file in a string counts as touched, so the tests that come to it run. Until then an assistant could
  break two tests with an edit of `config.json` and the page said that no test reaches the change. A result is an old one
  after an edit of such a file (`_stands`), but not because a test wrote it itself.
- **Weaker tests do not settle it** (`tests-changed`).
- **A test can take the trace function away** (Python before 3.12): it is put
  back before the next test, and how often that was needed is told.
- **What a test starts as a program of its own is not followed, and that is said**
  (`testrun.Lines._starts`, an audit hook): how many tests started a Python program is
  told wherever a step is said not to have run.
- **The page follows by itself**: it polls the one file (`fs.watchFile`), because
  the project or its store can lie outside the folders of the window.

### The same inputs, before and now: what holds it together

Built on 2027-01-01 (`python/flowreview/answers.py`, and `given.py` in the process of the tests; the design:
`docs/superpowers/specs/2026-12-31-same-inputs-both-versions-design.md`; the page: `tools/check.html?data=answers`).

- **A "different" that is not one costs more than a miss.** So every doubt ends in "not compared", with its reason, and
  never in "the same" either. Look at `differences`: three levels, and `unknown` wins over `differs` wherever a part was not seen.
- **Another answer is no fault.** It is `look`. It is `wrong` only against somebody's words (`report-same`, `asked-same`), and only where nothing had to be
  worked out to see it (`sure`; `plain` in `answers.compare`, `_solid`): the very same input, one answer before and one now, each twice, in the test's own thread, both values seen, by a test nobody
  edited with the change. This is the line of defence that counts: in 46 of the 177 projects of the second review a true report was called wrong, each time by another weakness of describing or pairing. New
  weaknesses will turn up; they must end at "look".
- **What each run makes up is no other input.** The first build paired calls only where the input was the same to the letter, and was
  blind on any project that writes the time into its records: of this project's own functions hardly one could be compared. A second instrument
  (the script of the first trial, kept for that) showed it, no test did. The time of the run and the names of temporary folders are
  written as what they are (`given.Describe`); any id, a random UUID too, and a duration, is *seen to move* between two runs of the same code,
  on both versions, and then replaced in the answer too (`answers._anew`). A mask for everything that looks like a UUID hid a fixed one that the change made another. A number that is no duration never gets this: two draws can
  agree by chance and a third not.
- **Nothing of the project is asked anything.** No `repr`, `==`, property or `__getattr__` of its classes runs while a value is described;
  a class written in C has something "not seen". Types are told apart by what they are (`id`), never by `==` or a hash: a metaclass can have both. The same for
  code: `def f(x): return 1` at line 1 of two files are equal to Python, and one of two modules was told as "never called" (`Given.of`). What is too long to be told has a digest; where another digest does not prove another value
  (`soft`: the last digits of a sum, an attribute an object gained), it is `unknown`.
- **The tests are today's on both sides.** A test file that does not load on the version before runs there as it was then, and the
  other files still run (`--continue-on-collection-errors`: without it one such file made pytest run nothing at all).
- **The tests run as they would without it.** No error of the noting reaches a test, what the noting needs is bound when it is loaded (a test may replace `json.dumps`, `weakref.ref` or a clock), and what a class has is
  asked of `type` (`_of_class`, `_MRO`, `_OWN`), never of its metaclass. Compare types with `is`: a tuple of types and `in` asks `==`. What a test can notice all the same is in the reference.
  `frame.f_locals.clear()` in a trace function (before 3.12) takes the function its variables away: it is done on 3.12 only.
- **The version before is a copy in the temporary folder, and that folder can lie in a repository** (the owner's does). A Git command of a test would have found it and could have written into it. `versions.apart` sets
  `GIT_CEILING_DIRECTORIES` for everything that runs there (`tested._tests`, `beside._record`). The copy has an empty `.git`, because code looks for that to find its own folder; files Git does not have come along when they are older than the
  commit, or when the tests read them and did not write them.
- **Calls are paired within one test, and that has a price.** What a process loads once and keeps falls to the test that comes first. Where a new test fails on the version before, the loading is another
  test's there, and its calls are "no counterpart" (seen once: a function that folds accents, called for a list of countries). To pair across tests would compare what two tests had set up differently. Left so.
- **A value that is too big is "not compared"**, and how big is a matter of `FEED`. At 200,000 parts an object that held 3 MB of records as a list, by id and by word was not seen to its end, and 23 of 35
  calls of its search could not be compared. 600,000 take under a second; `SECONDS` is the limit for all of it, and one function may use `SHARE` of that. Without the share this search took all 90 seconds, and a function with a true difference was called
  the same, from 9 of its 194 calls. The slower a function, the fewer calls one test may have noted, so that many tests come in. **The other runs note the calls the first one noted** (`only`): while each of them stopped
  where its time was over, they had noted other tests, and a search that could be compared 28 times had no counterpart at all. What nothing is said of stands beside "the same" on the page (`left`). An id or a duration deep in such a value is only a part of its digest and is not recognised: "no counterpart".
- **What a function reads from outside is no input here**: a folder, a repository, a clock. Two calls with the same input can stand before and after the test changed the folder. So which call stands beside which matters
  (`compare`: the place among the calls that are alike; one more or one less of them, and another answer is "not compared"). Found by reading a difference that was told of this project's own `versions.git`.
- **The price** is that the tests run two to four times. It runs only when pressed.
- **Two runs at once must not share a folder.** The recorder gives the temporary files of a test fixed names, for both sides to have the same; the folder is the project's own (`recorder._test_files`). Two recordings of one project at the same moment still share it.

### The task: what holds it together

- **Names and plain wordings, nothing else** (`taskcheck.py`). It never says that
  a task was done.
- **`wrong` needs a sentence with nothing more to it**: an order not to change
  something, a name, and only filler words around both (`_things`, "plain").
  Everything else that looks like an order is quoted under *Look at*.
- **"Beyond the task" needs a task that names what it is about in every sentence**
  (`_Task.open`). With one unnamed wish in it, any change can be what was meant:
  the first version did not know this and spoke up on 28 of 253 real commits, held
  against their own messages, almost always for nothing.
- **A condition, a quotation or an example silences its whole sentence**
  (`_CONTEXT`), and a heading that has one silences what is listed under it.
- **Where the check did not read, it says so** (`asked-unread`): silence about a
  task nobody read would pass for agreement.
- **The Chinese sentences are made from the English ones** by a table of
  templates. The tests of the check provoke most sentences and fail on one that
  the table does not have.

### The hook and the message: what holds it together

- **Review 13 (Codex).** The CLI replay of 100 messages (50 Chinese or mixed)
  flagged 68 of 80 deliberately ambiguous or permissive messages before the fix
  and none afterward. All 20 prohibitions were caught both times. The examples
  in `test_review13.py` share the same edit for speed. The CLI trials made it
  anew each time. The rules can still miss a prohibition in a longer message.
- A repeated Stop uses the same comparison, including interrupted work. A new
  message gets a new turn ID. If the combined diff is empty, also check the
  latest turn for an undo. Compare submodule revisions and honor Git's spelling
  of removed names even on a case-insensitive disk.
- The temporary directory must be outside the project. On Windows, create
  files with an owner-only ACL. Above 20,000 changed paths or a 32 MiB note
  the hook drops the message and Stop falls back to HEAD. Oversized Python
  files use metadata. A same-size edit with a preserved timestamp can escape it.
- On Windows with Python 3.9.18 the seven focused files ran 182 tests, 180
  passed and two POSIX tests were skipped. Next, run those on POSIX and try
  both events in the actual clients..

- **Two events with documented fields** (`prompt`, `last_assistant_message`). The
  transcript is not read: its format is documented by nobody.
- **This turn, not everything since the last commit** (`asked.py`,
  `versions.standing`, `pair(was=…)`). The state at the message is the commit and what
  differed from it. Before, a folder with old uncommitted work got the same list
  after every turn, and an assistant that committed was not seen at all.
- **A turn that was interrupted has no `Stop`**, and a message can be sent while the
  assistant works. What nobody was told stays in the next check (`since`); what the new
  message says to leave alone counts from that message.
- **From a message only a broken "do not" is told.** The assistant can have stopped to
  ask, and half of the task can be in earlier messages: nothing is "missing".
- **A claim of the report has to fail twice** (this turn, and all that is not
  committed): "added `f`" can be about the turn before.
- **It prints nothing on `UserPromptSubmit`**: the assistant would read it. A person
  waits for that one, so it gives up after 8 seconds and then keeps no message.
- **The words of the person are kept in the temporary folder**, for their owner only, one
  message for a project. Nothing is written to the project.

### How good it is, as measured

Read from Git alone, over the history of 20 private repositories: 190 distinct
commits were judged both before and after Review 11. Now 4 "does not hold", all
of them true; 180 "cannot tell"; 6 "holds". Three verdicts changed, all towards
caution: a false "does not hold" (the syntax of a newer Python) and two "holds"
(moved files, other imports) are "cannot tell" now. (An earlier count of 305 commits had 42 of
them twice, from copies of the same repository.) A commit takes 0.7 s in the
middle and 8 s at the slow end; this project's own change of 198 files takes 12 s.
Known faults planted one at a time in a copy of this project's code: 52 of 54
named at the level expected.

**The task.** The messages of 215 distinct commits of the same repositories, taken as
their tasks: no "wrong", and 4 times "beyond the task", all true ("Updated README.md",
and a class changed). Sentences made for 77 of these commits: of 497 orders not
to change something that did change, 413 were called wrong and 84 quoted, because
several functions have the name; none was missed. 1,617 orders about things that did
not change: 14 were called wrong, and both names behind them had in fact changed, in
the code of a script that my trial did not look at. 355 sentences that only look like
such an order ("don't forget to update `f`"): silent. These are my sentences; nobody's
real tasks have been tried.

**The state at the message.** 117 throw-away repositories with random work (write, delete,
rename, stage, commit, ignore) before and after a moment: what the check says differed, and the
old files it reads, were the true ones in all 117. On a copy of this project (270 files)
keeping a message takes 0.4 s, a check after a turn 7 to 9 s, and 1 s when nothing changed.
The commit trial above was run again with the new rule ("change nothing"): 146 distinct
commits, no "wrong".

**The data flow.** 156 distinct commits of the same repositories, after Review 14 (2026-12-30): no error; 5 "does not
hold", 147 "cannot tell", 4 "holds"; of the data flow 3 `wrong`, all copies of one real fault (a value read after the line that
set it was commented out), and 7 to look at. The findings on the 145 commits that the engine from before the review had
answered are the same. 0.8 s in the middle, 19 s at the slow end. On the 138 small functions that are executed: no false finding and no false tick
(before the review 17 and 18 on 126 of them).

**Real histories again, for false notices** (night to 2026-12-31): every commit of three private repositories as a change, 301 commits, read from Git alone. 4 commits
"does not hold", all four true: a test that uses a module which that commit does not have, one that uses a function it does not have, a call with an argument the function
did not take until hours later, and a name that nothing defines. The last one is still in the code today and stops its script. Two of the four are the same mistake: the
test was committed and the code it tests was not. On the 229 commits that the version before had answered too, the 12 false notices that were found are gone and the other
1,219 findings are the same. One known false notice is left: `if exc is None: try: r = … except: exc = e`,
then `if exc is not None: r = …` (both ways set `r`; the rule does not follow two questions about one name). Over 30,129 functions of installed libraries
`flow-unset` speaks 240 times instead of 329; a sample of 12 of these cannot be settled by reading (mostly `if`/`elif` without `else`). 4.9 s for a commit in the middle (three
projects at once on this machine), 23 s at the slow end.
After the repair of the speed (night of 2026-12-31) the same 301 commits were checked by the program from before and by the one from after: every answer, with its flows and what it reaches, is the same letter for letter
(1,998 findings), in 262 s instead of 387 (five at a time; read from Git, where the largest part of the gain, the reading of the folder, does not show).
One read of Git out of some ten thousand failed for no reason that could be found (8,665 more, twelve at a time, went through). What must be readable is asked for once more
now, and the error has Git's own words in it (`versions._required`).

**The same inputs, before and now** (2027-01-01). *Real commits*: 24 of two private projects, run in clones, with at most 12 test files each. 145 changed functions with a version before them; 34 were called by none of these
tests. Of the 111 others 53 answer as before, 20 answer otherwise, 38 could not be compared (20 cannot be seen to their end, 14 were never given the same before, 3 are generators, 1 gives something else each time). All 20 were
read: true changes. The trial that came before the design had 21 in these commits: 14 are told, 5 are "cannot be compared" (they are given an open database, or only a duration differs), **2 are not told** (one is called
with more than is noted, one is loaded in another test on the version before). In the middle a commit takes one minute, at the slow end six (three at a time). On 8 commits of this project most functions have nothing to be held against,
because the tests written with them do not load before them.
*Planted faults*: 60 single changes (a comparison, a constant, a default) in tested functions of this project. The tests notice 29. 33 are told here, 8 of them where every test passes. Of the 28 that a second instrument, written before
this part, saw as another answer, all 28 are told. Of the 29 the tests notice 4 are not told: two show only in a program the tests start, one function gives its results one by one, and in one the input is too large to recognise its durations.
*Small projects*: 93 and then 177 by a second model, to break it; what came of them is in `test_review15.py` and `test_review16.py`.
*Not met*: the design wanted the second change of the practice project told. No test there reaches it.
*With every test file that reaches the change*, as the button runs them (42 to 108 files; 5 of these commits): 2 to 7 minutes, not cut off by its time limit, nothing lost against
the runs with 12 files, more functions compared, one more difference, a true one.
*The verdict in the same runs*: of 32 commits (24 and 8 of this project) 5 were "does not hold", **all five false**: tests that had failed before the change too, and named a temporary folder.
After the repair (`tests-failed-before`, `tests-fail-anew`, `tests-unsteady` above): none of the 32, and no error. What the functions answer came out as before, but for what the
time limit cuts off in this project's own slow tests, and for one further difference, a true one. On these commits the check has not been seen to miss a fault either, but none of them is known to have one.
Why real commits end as "cannot tell": of the 24 private ones, with every test, 23 had tests that could not start, because the Python of my trial does not have the libraries of these projects. For 5 that was
the only reason. 17 had changed steps that no test executes, 13 files that are not Python, 8 tests that were changed too.
*Files that are not Python* (2027-01-01): the last 60 commits of both projects, read from Git alone, by the check before and after. In 53 and 40 of them such files changed. In 21 and 17 more tests are found now, where there
were none in 13 and 17; nowhere fewer. Three verdicts are another one, "holds" for documents that only a remark names, all right. It takes as long as before. 24 of these commits were run, with a median of 66 s: no "does not hold",
and 2 with a test that fails in one run and passes in the next. 15 commits made for it, one line taken out of a web page, a script, a table: 3 "does not hold", all true, where there was not one before, since no test was run. The other 12 no test
of the project notices.

### Next, in order

1. **The owner tries it**, on a change of their own: install the package
   (`code --install-extension dist/flow-review-0.1.0.vsix --force`), open a
   project that is in Git, and let an assistant change something. The page should open by itself. What they
   say outranks this list.
   What the project's tests give to a changed function is given to both versions of it since 2027-01-01, with the owner's yes ("The same inputs, before and now" above; why this and not another gap is in the
   design, `docs/superpowers/specs/2026-12-31-same-inputs-both-versions-design.md`). Nobody but its makers has pressed the button yet.
   A change of files that are not Python *alone* does not start a check by itself: `src/extension.js` and `src/sweep.js` look at `*.py` only.
   *Check again* or the next change of a Python file tells it.
2. **Following the programs that tests start.** The lines a test executes are noted in its
   own process only (many of this project's own tests start its command line). The
   check says so now and does not follow them. A
   `.pth` file or `sitecustomize` in the child's path could do it, but not
   under `python -I`, and it must not change what the child does.
3. **The kept message on the page.** *Compare with…* offers "your last message to the assistant" when
   the hook kept one; its words are still not held against the change there. A change request made on the canvas has
   its words in the store too.
   Looked at alone (`--until`), a commit's files that are not Python are not read, so
   a missing function is not told where such files changed too.
4. **What a person called meant** should reach the hook and the command line. It is a person's word, so it belongs with
   the other things of that kind in the store, which the quick check so far never writes to.
5. Open questions of Review 11, for the owner: may "tests pass" be called wrong
   when the project has no tests that can be found (now: only when it has no
   scripts, JavaScript, notebooks or doctests either); should a pure rename
   "hold" though code outside the repository may use the old name (now: yes,
   unless the old name occurs in a string).

## Where things stood on 2026-12-12

_As written then (session 1, continued under the goal of 2026-12-11, with a
second model, GPT-6.3 Astra, as reviewer and second engineer)._


For what was asked then and how the work went, read
`docs/history/2026-11-25-session-1-log.md`. The architecture and data contracts
are in `docs/superpowers/plans/2026-11-25-flow-review-extension.md` and
`docs/MODEL_AND_QUERY_SPEC.md`.

## Where things stand (2026-12-12)

The first version described by `algorithm-flow-review-spec.md` is implemented
and has been run inside real VS Code: analyzer, store, baseline diff, run
records, run comparison, review records, comparison plans, AI context and
references, the query CLI, the optional recorder, the extension host, the
canvas, the demo, the VSIX.

After seeing each result the user steered further, message by message (all quoted
in the session log). What they led to (details under "The canvas" below):

- **use the second model more** (2026-12-12, afternoon, the latest):
  "好的，可以考虑多用codex gpt6.3，现在我们的claude fable只有15%了。周一早上才重置。"
  (Claude's quota stood at 15% and comes back on Monday morning; use Codex
  with GPT-6.3 more.) Said while three Claude agents were fixing what a
  review of scenarios by nine had found. Since then GPT-6.3 Astra does the
  building and the reviewing, through Codex on clean copies
  (`tools/second_model.py`), and Claude writes the briefs, reads and takes
  in each patch, runs the final checks and keeps the documents. See
  "Scenarios reviewed: a scenario says only what its record shows" below;
- **a second model** (2026-12-12): "gpt-6.3-astra发布了,评价很好.
  你可以调用它,请它改进或分工.一起合作把下一代的编程工作做出来." (GPT-6.3 Astra
  is out and well reviewed; you may call it, ask it to improve things or
  split the work; build the next generation of programming together), then,
  correcting the last word: "编程工具" (programming *tool*). It reviewed the
  project four times and built two things on copies; what it found changed
  what the tool is willing to say. The last thing built is its proposal:
  a request says what will settle it. After that, its next proposal:
  a run that took work to set up is kept as a **scenario** and made again
  the same way. The two models built that at the same time, each a half,
  to a written contract. See "Working with a second model", "The plan of
  a request, and its review" and "Scenarios: a run kept to be made again"
  below;
- **working on behaviour, not code** (2026-12-11). The user set
  a new goal: "accomplish this FlowReview project, and you can test projects
  in: [the research folder]. This is the next-generate IDE, developer now are
  not iteractive code, but behaviors high level abstracts. You need to
  envision the future of coding under the context of AI agents and provide a
  new IDE for developers." What that led to is under "Working on behaviour"
  below and in `docs/VISION.md`: a change is asked for on a step and handed
  to an assistant; steps say what they do; a run is recorded from the canvas;
- **bundled data flow** (2026-11-27): "可不可以自动排版？现在有些箭头看上去很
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
| Python model and CLI | `python tools/run_tests.py python` → 539 tests pass on 2026-12-12, 19:48 (241 more than at noon. From the evening: 33 of the review by a session that had not written the code, `test_review9.py`; 10 of the build after it, `test_build6.py`; 11 on the tool that makes the copy for a second model, `test_second_model.py`; 34 that the second model wrote in its review of the whole afternoon, `test_review7.py`; 6 on the decisions that review left open, `test_review8.py`; 11 on a plan that names a scenario, `test_plan_scenario.py`. From the afternoon, all on scenarios and the run record under them: 51 on what a run record says of files, folders and code, `test_run_files.py`; 40 on the review's findings in the model, `test_scenarios_review.py`; 26 that the second model added when it verified those fixes, `test_review6.py`; 19 on what a person says a kept step is, on arms whose entry cannot be told and on an entry the store does not know, `test_scenario_steps.py`. Of the 298 before: 29 on scenarios: 24 that the second model wrote with its half and 5 of mine on what reading it found and on the calls as the host makes them; 58 on what will settle a request: 8 of mine, 36 that the second model's fourth review wrote and 14 of mine on its fixes; 5 on scratch folders that are really removed, `test_tidy.py`; 50 from the work with the second model: 7 on rules, 11 on every execution of a step, 18 that its third review wrote and 14 of mine on the fixes; 12 of them on stages, 6 on the scan, 6 on the project graph, 5 on change requests, 6 on what a change did to the values, 4 on captions, 2 on checks; 6, on image previews, need NumPy and are skipped without it) |
| Spec §8 chain at the model level | `python tools/acceptance.py` → 38 of 38 checks pass (2026-12-12, 19:48); both demo versions are really run |
| Canvas logic (levels, network, rows and outline layout, value panels), references, extension host against an API stub | `python tools/run_tests.py js` → 187 tests pass on 2026-12-12, 19:48 (78 more than at noon. From the evening: 4 of the independent review, `review9.test.js`; 5 of the build after it, `build6.test.js`; 7 of the review, `review7.test.js`, which run the real command line under the real host code (`scenario_host.js`); 3 on its open decisions, `review8.test.js`; 4 on a plan that names a scenario, `plan_scenario.test.js`. From the afternoon: 22 with the fixes of the host and canvas, among them `scenario_page.test.js`, which presses the buttons of the real page on a stand-in for the browser, `page_stub.js`; 21 that the second model added when it verified them, `review6.test.js`; 12 on the two buttons of a kept step, `scenario_steps.test.js`. Of the 109 before: 11 on scenarios: what a row says in each state, what is not as it was, what its "ready" rests on, which runs can be kept, the form and the steps it offers, the host's three messages, the line in an assistant's task; 11 on what will settle a request and 7 that the second model's fourth review wrote; 7 that the second model's third review wrote and 3 of mine on its fixes, 1 on a rule in the demo data, 10 on levels, the roll-up and the project graph, 11 on the network layout, 9 on bundled data flow, 3 on reading as behaviour and the states of a request, 3 on what is typed into a terminal, 2 on the manifest and its walkthrough) |
| A real assistant | Codex 0.171 alpha, three tasks on PLUMB_fork: 9 notes, 37 stages, 8 review records in `examples/plumb/store`; PLUMB_fork unchanged. Details under "What a real run of Codex showed" |
| **Real VS Code 1.149.0** | `python tools/run_integration.py --attach` → 44 of 44 checks pass (2026-12-12 19:42, on the code as it is; 43 of 44 at 19:38, when the count of runs after the reload did not know of the run the second scenario is kept from, in a check that only real VS Code runs; 44 of 44 at 18:50 with the independent review's repairs, at 18:15 with the real controls pressed, at 18:04 and 17:56, and before the plan could name a scenario at 17:22 and 16:32; 42 of 44 at 16:29, when the changed check was itself wrong: it took the edited step for the only kept one, and the form of the real canvas had kept two; 44 of 44 at 12:52 and 12:27, 43 of 43 at 11:30, 40 of 40 on 2026-12-11). Since 19:42 the scenario check keeps two scenarios with different calls, names them in the plan with the form's own controls, saves another choice and the first one again, and compares the plan's items in full at each stage; the controls are pressed by `press` with the request, scenario or step they belong to. Since 17:56 the change in the scenario check is asked for with a plan that names the scenario: the plan's scenario item is `ok` before the edit, `not-known` and the only item open after the edit and the run, and settled by that same run once the person has said "it is this step", with the request still open (`vscode-canvas-plan-scenario.png`). Since 16:32 the scenario check edits the very step the scenario is kept for: the run typed into a real terminal answers "not known" for it, the canvas offers the two buttons (`vscode-canvas-scenario-not-known.png`), an assistant is refused, the person's message makes it reached with no new run (`vscode-canvas-scenario.png`), and the next run reaches it by itself. The check from noon keeps a run as a scenario in the real canvas (the form under the run, with the step the reader selected as what it must reach), finds it in the task for an assistant, makes the run again in a real terminal after an edit to the source and reads that the step was reached, and then sees that with the data file changed the canvas offers only "Run on the files as they are now…". The one before it states a rule on two recorded runs, sees it fail on the card and in the panel, asks for a change with what will settle it (the run from before and that rule), finds both in the task for an assistant, sees the plan open in the panel, presses "Show the run that reached it", "Change…" and "Save" there, records the run after the change in a terminal of VS Code with `--like`, runs the rule there and sees the plan settled with the request still open (`vscode-canvas-plan-settled.png`). One of them is the whole loop on one step, in which the recorder and a check are typed into a terminal of VS Code and the changed step is marked on the real canvas; another opens the walkthrough. With `--assistant codex`: 40 of 40 on the same state, the request handed to Codex in a terminal, which started and asked for "Folder access" (nobody answers it there; the scenario then makes the change itself). On 2026-12-11, in the first of several runs, "confirming the baseline is recorded with the person's name" failed once and never again; the cause was not found (the machine was busy; first run after VS Code updated itself) |
| The loop on real code | A scratch copy of PLUMB (the original is never written to), Codex: a request about a default that contradicted a comment. 59 s, one token changed in one file; the request read `nearby` (the step asked about was as before, the function's signature had changed) and `since` listed that one step; the report cited both steps in the new graph and said what to run. Also on PLUMB itself, through its review store: 160 captions for `restore_capture` and four callees in 2 min 43 s, 21 of 41 steps without words down to 7, PLUMB_fork unchanged. Details: `docs/local/REAL_PROJECTS.md` (not in Git) |
| The dialogs and the terminal | In the host scenario against the stub a person's answers are scripted (`vscode.window.__script`): a dismissed confirmation starts nothing; a yes creates a terminal with the command and notes the handoff; arguments that are not JSON are refused in the input box |
| What is typed into a terminal | `tests/js/shell_command.test.js` gives the lines the extension builds to every shell found (Windows PowerShell 5.1, cmd, Git Bash here), as a terminal does, on standard input: 32 awkward words arrive unchanged in each; 24 lines (record a function, record a script, run a check, record again like an earlier run; plain paths and paths with spaces, brackets and `&`) do their work. In real VS Code the integration run types the recorder and a check into a terminal (PowerShell) and waits for the canvas to show the result by itself |
| A change request with a real assistant | `examples/imputation-demo/change-loop/`: Codex (0.174 alpha, `codex exec`) was given the task for a request on a copy of the demo. In 66 s it changed one line, had the flow read again and reported. The copy was then identical to the correct version; the request read `changed`, still open |
| Captions with a real assistant | `examples/imputation-demo/change-loop/CAPTIONS.md`: Codex, started in the review store, wrote 20 captions for the demo's steps in 72 s; the project copy stayed identical |
| Six real projects | The owner's own, 2 to 119 files, read-only, stores in a scratch folder: scan and whole-project graph, none failed. The largest: 1,318 functions, 8,333 nodes, 10 MB, 14 s, and the canvas drew it. Names and details: `docs/local/REAL_PROJECTS.md` (not in Git) |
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
  still there;
- **a scenario** (2026-12-12): a run of the demo recorded in a real terminal
  is put on the graph, a step is selected, "Keep as a scenario…" opens the
  form under that run with that step offered, "Keep" stores it as the
  person; the task for an assistant names it with `--scenario`; after an
  edit to the source the host types the scenario's run into a terminal and
  the bundle says the step was reached by a run of the program as it is;
  after an edit to the data file the scenario is not ready and the row
  offers "Run on the files as they are now…" in place of "Run…". The check
  puts back the data file and the source and removes the scenario. The
  modal question before a run is not answered by the check (it calls the
  host's function behind it), and "Run…", "Run on the files as they are
  now…" and "Remove" were seen on the row, not pressed.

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

- **Pressed in real VS Code by the test's finger, not by a mouse**
  (since 18:15; scoped since 19:42): the controls that name scenarios in
  the plan's form and "Save", "It is this step" in the scenario's row,
  "Show scenario" on the plan's item. `press` in `media/main.js` finds
  the one visible, enabled control of a request, scenario or step in the
  real webview and operates it, and says "found" apart from "done". Two
  controls lead to a question of VS Code that a script cannot answer
  there: "Record it…" (the host asks before it types into a terminal;
  the real check sees the control and starts the same run through the
  terminal) and "Forget this step" (a modal). Those are pressed on the
  stand-in page and answered against the stub.
- **Who has read what the second model wrote.** The evening's two runs
  (23 and 37 files) were taken whole and then read by a third session of
  the same model that had not written them and was told to trust no
  report (review 9: 28 more defects, each repaired with a test that
  failed first; the reference checked against the code sentence by
  sentence and corrected). That review's own repairs (19 files) were read
  by the session after it, as the first part of its work (two more
  defects). **The last build (34 files) has been read by nobody but its
  author**: the next session should begin with it, as this one did.
  Claude read the reports, the pictures, `AGENTS.md`, the outline of the
  copy tool and the walk-through, and ran everything on this machine;
  not the diffs line by line.
- **Of the pictures taken at 19:36 I looked at one**, the plan with two
  scenarios (`preview-plan-scenarios.png`). The others were retaken by
  the same tool from data sets whose order of keys changed (the preview
  writer no longer sorts keys, so that a call's arguments keep their
  order); the JS tests read the same data and pass.
- **The fixes of the afternoon were verified by the second model and by
  tests, not read a third time by Claude.** The three Claude agents that
  were to verify the builders were cancelled when the owner asked to save
  quota. I read Astra's reports in full and its host and canvas diff; of
  its Python diffs I read the reports, the file lists and the test
  results on this machine, not every line.
- **Arms whose entry cannot be told** (`unproven`) are held by tests on
  the cases found: an arm with no statement of its own, a statement on its
  header's line, several on one line, `match` cases under Python 3.10 (in
  the second model's sandbox). An `else` or `finally` with no statement in
  the graph has no observation at all and cannot be kept as a step.
- **A store that came from somewhere else** can still name a working
  folder and input files outside the project; only an entry the store does
  not know is refused. The row shows the folder and the files, and it is
  the person who presses "Run…".
- **The pictures retaken this afternoon**: `preview-scenario-step.png` and
  the two the real VS Code took of the scenario were looked at; the other
  preview pictures were retaken and not each looked at again. One small
  thing seen and left: a long step name wraps to the line under its tick
  in a scenario's row (`vscode-canvas-scenario.png`).

- **Scenarios, by hand.** In real VS Code the check pressed "Keep as a
  scenario…" and "Keep" in the canvas and typed the scenario's run into a
  terminal; a person has not. "Run…", "Run on the files as they are now…",
  "Show its last run" and "Remove" are held by tests against a stand-in for
  the document, and the question asked before a run by the test of the host
  against the stub; none was pressed in the real window. The states
  `failed`, `not-reached` and a step that is not in the graph any more are
  not in a picture (`preview-scenario.png` shows `ok` and `stale`).
- **The second model did not read the two fixes to its half** (an input
  that is a value; a large input not hashed for every bundle). Its 24 tests
  pass with them, and 5 of mine hold what they added.
- **A scenario on a real project.** Tried on the demo only. PLUMB has no
  recorded run (it needs data and libraries), so no scenario was kept there.
- **What a scenario cannot know.** The files noted are those Python's
  `open` saw inside the project. What native code reads (NumPy, pandas and
  image libraries open files themselves), what another process reads, the
  environment, the time and random seeds are not in it: a scenario can read
  "ready" though something it depends on moved. The canvas says what it
  does know (the second model's suggestion, built after the halves met):
  each row says how many files it watches, with their names in the title,
  and the section says once that what a library read by other means is not
  known. Which files are missing from the list it cannot say.
- **A large input of the same size.** The canvas reads a named input
  again only up to 1 MB, so it can say "ready" of a larger file that was
  rewritten to the same size; the recorder reads it in full and refuses.
  By design (a bundle must not wait on gigabytes). The row names such an
  input ("Of the size it was, and not read again: …", from
  `readiness.bySize`); held by tests, tried with no real large file.

- **The plan of a request, by hand.** In real VS Code the scenario pressed
  "Show the run that reached it", "Change…" and "Save" in the side panel
  and typed the run after the change into a terminal; a person has not. The
  states the fourth review led to (`imported`, `untraced`,
  `analysis-failed`, a run from before that is `unfit`, the line that says a
  plan was read off another graph, a chosen run that cannot be chosen any
  more, "Remove what was said") are covered by tests against a stand-in for
  the document; no picture shows them. `preview-plan-open.png` shows a rule
  that is stale (`?` on the card, "not run since the code changed").
- **The fixes after the fourth review were not read by the second model.**
  Each of its tests passes, and 14 of mine hold what the fixes added; it did
  not see the fixes.
- **The recorder's own compiling of the project's modules** (`_FreshFinder`)
  was tried on Python 3.11 with a module and a helper it imports. Not with
  a package that has its own import hooks, a zipped project or a namespace
  package; those fall back to Python's usual loading, which reads
  `__pycache__` as before.
- **A run made on another machine cannot settle a plan** (it comes in from
  a file and reads `imported`). Right for a record nobody saw being made,
  and a limit for a project that only runs elsewhere. Not tried with a
  person who has that need.
- **The retry on a file another process is replacing** was tested with a
  simulated refusal, not with two real processes meeting.
- **The 20 scratch folders the second model's sandbox made** in the temp
  directory: access is denied to this account, so what is in them was not
  looked at and they were not removed.
- **Tables.** The digest of a table now holds its column names and types.
  It was tried with the pandas on this machine (2.3) and nothing else.
- **Stores made before 2026-12-12.** Graph versions of flows that use an
  imported name in a default or a decorator changed again; a rule or check
  in such a store reads stale until it is run again. The owner's PLUMB store
  has neither.

- **Physical input.** The handlers were exercised with synthetic events, not a
  hand on a mouse. Trackpad pinch and scroll inertia are untested.
- **Native dialogs and menus.** The file dialogs for importing a run and
  exporting JSON, and the context-menu entries, are declared and their code paths
  run, but nobody has clicked them.
- **Themes other than Dark.** The pictures are from the default dark theme. The
  light theme was looked at only in the browser preview.
- **The whole scenario in the isolated test mode** (`tools/run_integration.py` without `--attach`).
  It could not start while VS Code had an update staged; the runner detects that and falls back to `--attach`. Since 2026-12-30 it
  starts: `--live` runs in it. The scenario of 47 checks has been run with `--attach` only.
- **Scale.** PLUMB (about 1,600 steps) is the largest project tried. Its graph
  with data flow set to "all" is busy: a function with many long-lived
  variables gets many lanes. "bundled", the default now, is the answer to that.
- **The change loop with a person in it.** Codex carried the task out twice,
  run non-interactively (`codex exec`): on a copy of the demo and on a copy
  of PLUMB. In a terminal of VS Code, typed as the extension types it
  (`run_integration.py --assistant codex`), Codex starts and asks the person
  for "Folder access"; nobody answers that for the owner, so what the
  interactive session does after a yes has not been seen. Also not seen: a
  change that needs more than one line or more than one file; a request the
  assistant should refuse because it breaks something settled.
- **Claude Code.** Not run, on purpose: started from here it could edit only
  with its permissions approved in advance, and approving those for the
  owner is not this agent's to do. Its command line is built and checked;
  whether it carries the task out is for the owner to try.
- **Dialogs by hand.** The input box and the confirmations are answered by a
  script in the stub; nobody has clicked them in VS Code. The terminals are
  real now: the integration run types the recorder and a check into one.
  Shells not on this machine were not tried (PowerShell 7, zsh, fish, a
  remote or WSL terminal); `%NAME%` in cmd is kept literal only at a prompt,
  not in a batch file.
- **The walkthrough, looked at.** Its pages, pictures, links and words are
  checked by a test, and VS Code opens its Welcome page for it. What that
  page looks like was not seen.
- **A check on real code.** Checks were run on the demo and on small test
  projects. PLUMB needs data and libraries to run, so no run, and therefore
  no check, exists for it.
- **Captions from a real assistant, beyond the demo.** Codex was run once on
  the task, on a copy of the demo (20 captions in 72 s, the project
  untouched: `examples/imputation-demo/change-loop/CAPTIONS.md`). Not tried:
  a real project, where the lines matter; Claude Code. The captions in the
  preview data were written by hand to look at the canvas.
- **Reading as behaviour on a large project.** Looked at on the demo. On the
  private projects there are no captions yet, so the canvas reads as before.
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
- **A real assistant, interactively.** See "The change loop with a person in
  it" above: the command now starts Codex in a terminal of VS Code, and Codex
  then waits for the person. Claude Code was not started at all (its `--help`
  was read).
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

## Working on behaviour: requests, captions, recorded runs

`docs/VISION.md` says what this is for. What exists (2026-12-11):

**Change requests** (`python/flowreview/changereq.py`,
`tests/python/test_requests.py`). The reviewer selects a step and writes
under "Change this step" what it should do instead. That is a review record
of kind `request`.

- *Where it stands is computed, not stored*: from the record's anchor (the
  step's digests when it was asked), the current graph and its runs. States:
  asked, handed, reported, nearby, changed, observed, accepted, withdrawn,
  lost (table in `docs/MODEL_AND_QUERY_SPEC.md` §5a). "Changed" is the step
  itself; "nearby" is the function's own steps (`own_digest`: not what it
  calls, or a change in a callee would mark every request in the caller).
- *Handing it on* (`src/assistant.js`, task `change`): the task is the text
  of `request show <id>` (the request, the step with its code, what flows in
  and out, the records a person confirmed around it as constraints) plus
  what to do and the rules. It is the one task in which the source is
  edited, and the confirmation says so. Claude Code starts in the project;
  Codex with `--sandbox workspace-write --cd <project>` and `--add-dir
  <store>` when the store is elsewhere. The handoff is noted on the request
  by the extension, as the person's act.
- *The report* (`request report`) is the assistant's account, shown as such
  with its references clickable. It moves a request from asked or handed to
  "reported" and no further.
- *Only a person closes a request*: `review update --status resolved`
  (accept) or `superseded` (withdraw) needs `--human`.
- *What else changed*: an open request also says which steps differ between
  the graph it was made on and the current one (`since_asked`, shown in the
  request and given to the assistant). "Nothing else differs" is the line a
  reviewer wants to read; a baseline is not needed for it.
- On the canvas: a pencil mark on the card (grey, orange when changed, green
  when observed); "Change this step" in the Step tab with the request, its
  state, the handoff, the report, "what it read when you asked, and now",
  and Accept / Hand on / Record a run / Withdraw; "Changes asked for" in the
  Overview tab; "What is being changed" on the project page.
- A watcher on `reviews.jsonl` reloads the canvas and the project page when
  an assistant reports from its terminal.

**Captions and reading as behaviour** (`python/flowreview/captions.py`,
`tests/python/test_captions.py`, `tests/js/behavior.test.js`). On six real
projects only 4 to 26 percent of the steps had any words for what they do.
A caption is one line on a step, in `captions.json`, laid over the graph
like a stage: an assistant's fills only where the source is silent and is
marked as inference; a person's is shown whatever was there; a caption on a
step whose code changed since is said to be stale. "Read: behavior" (the
default; `says()` in `graph.js`) puts a step's words first and its code
under them, for steps whose label is code; a call keeps the name of what it
calls. The Step tab has "Say in your words what it does". The assistant
task `captions` asks for the lines through `caption list` / `caption set`.

**A run recorded from the canvas** (`src/record.js`). "Record a run…" (Runs
tab, a changed request, the command palette) asks for the arguments (JSON
for a function, words for a script; the last ones are remembered in the
store's cache), shows the command and, after a yes, runs the entry under the
recorder in a terminal with `--import`. A watcher on `runs/*.json` reloads
the canvas. This executes the user's code and says so. The recorder reads
its arguments from a file (`--call-json @file`), because JSON does not
survive every shell's quoting. Since 2026-12-11 the same holds for a
script's words (`{"argv": [...]}` in that file): nothing a person types is
on the command line.

**What is typed into a terminal** (`src/shell.js`,
`tests/js/shell_command.test.js`). `kindOf(vscode.env.shell)` says which
family the terminal's shell is (powershell, pwsh, cmd, posix), `quote` writes
one argument for it and `line` a whole command (`& ` in front of a quoted
program in PowerShell). `record.js` and `assistant.js` build argument lists
and get their command line from there; `record.start(job)` and
`assistant.start(host, root, job)` are the step after the person's yes
(terminal, `sendText`, for a change the handoff), which the integration run
calls directly. Three things only a real shell showed: Windows PowerShell 5
drops an empty argument and does not escape quotes for the program; cmd
replaces `%NAME%` inside quotes too (written `^%` outside the quotes, a name
that ends in a caret is no variable at a prompt); a bare `@x` or `a,b` means
something else to PowerShell.

**Starting Codex** (`findCodex`, `codexFlags` in `src/assistant.js`). The
complete copy is named by its full path, and `--no-daemon` is passed when
that copy's `--help` lists it. Both came out of
`run_integration.py --assistant codex`, which keeps what the terminal shows:
the terminal of VS Code found another `codex` first than the extension host
did (a bare copy in `~/.codex/.sandbox-bin`), and the complete one, 0.173,
would not start a session without its background server either ("this CLI
has no complete local package ... rerun the same command with
--no-daemon"). With both, Codex starts and shows "Folder access", its
question to the person about a folder it has not worked in. The dialog
before the terminal now says that this question may come.

**A change shown on the graph** (`showChanges` in `media/main.js`). "Show on
the graph" on a request marks the steps of `since.steps` that are in the
graph (a frame of their own around the card: `.nd.marked`), opens the way to
each, and a banner steps through them and clears them. The marks follow the
request when the graph is read again. `tools/preview.html?...&changes=1`
shows it for the first request that changed something.

**What a change did to the values** (`python/flowreview/effect.py`,
`tests/python/test_effect.py`, `effectBlock` in `media/details.js`). A
request whose step, or the function around it, has changed carries `effect`
in the bundle: the latest run of the graph it was asked on against the
latest run of the current graph that reached the step (a pair started with
the same call if there is one; otherwise the newest of each, and it says
so). Every step that recorded something else is listed, grouped by function,
with the value before and after cut to the part that differs, and with how
the graph relates it to the change: `target`, `changed`, `follows`,
`elsewhere`. `reach()` decides `follows`, and it is exact about three things
that a plain "everything downstream" gets wrong: a function that was only
handed changed values does not touch its other callers; what holds a changed
step (a loop, a function) does not pass the change to what uses its own
names (the loop variable, a parameter); and a step that only runs more
often, less often or not at all after a reached branch is not a surprise.
`elsewhere` is honest about its limit (data flow is by variable name inside
one function). Nothing is stored. Without a run from before the change the
request says that there is nothing to compare with; so "Change this step"
says, while the graph has no run, to record one before asking. On the demo: 19 steps moved, none
unexplained (17 before every execution of a step was compared). On a scratch copy of the image demo (a request to widen the
search for the row shifts): 11 steps, among them `error` going from "max
99.3, mean 2.96" to all zero, which is the behaviour that was asked for,
read without opening the source. `request effect <id>` prints it; the task
of an assistant handed the request again contains it.
`tools/preview.html?data=demo-loop&select=column_median&effect=1` shows it
(`docs/screenshots/preview-change-effect.png`).

**The walkthrough** (`contributes.walkthroughs` in `package.json`, pages and
pictures in `media/walkthrough/`, `tests/js/manifest.test.js`): seven steps
from the overview to a kept check. The pictures are copies of five in
`docs/screenshots/` (the demo only); the VSIX grew to about 1 MB (62 files)
with them.

**Checks** (`python/flowreview/checks.py`, `tests/python/test_checks.py`). A
behaviour a person accepted, kept so that it can be run again: what one run
observed for one step, and the call that run was started with (run records
now carry `call`). "Accept and keep as a check" on a request a run has
observed makes one from the latest run that saw the step (the host asks the
store, not what the canvas last loaded). Running one executes code, so the
query command does not: `flowreview_record.py --check <id>|all` calls the
entry the same way, compares, writes `lastRun` and exits 4 when a check does
not pass. States: pass, fail (with accepted and current value), not-reached,
error, stale (not run since the code changed), not-run. On the canvas: a ✔ or
✘ on the card, "Checks on this step", "Checks" with "Run all checks…" in the
Overview tab. The integration run does the whole loop on the demo: the check
passes on the corrected code and fails when the mistake is put back.

**A run that does not reach the step**: a request that is changed and not
observed lists the runs of the current graph that ended without reaching its
step (`notReachedIn`), and the canvas says to run with input that meets the
conditions the step sits under.

**Seen on real projects, and fixed**: entries all called `main` are labelled
by their file and say what the file's docstring says (`projectgraph.py`); in
the bundled network view the order link from the end of one row to the start
of the next no longer pulls sideways, and every card keeps to its place in a
centred row (`wHome` in `net.js`): rows of independent statements had walked
one card further right each; the line takes rows that need a little more
along in one step (`railStep`).

## Working with a second model: evidence that says what it covers, and rules

**How it is called.** Codex CLI with `-m gpt-6.3-astra`. The Codex installed
on this machine (0.173.0) refuses that model for a ChatGPT account; the user
chose "upgrade now". `codex update` did nothing (this copy was not installed
by a package manager it knows) and OpenAI's install script would have
replaced the installed copy and edited PATH, so neither was used: release
0.177.3 was downloaded from OpenAI's GitHub release, its checksum compared
with the release note, and unpacked beside the installed one in
`f:\tmp\codex-0.177.3` (553 MB). The installed Codex, PATH and
`~/.codex/config.toml` are as they were. A run is

```
codex exec -m gpt-6.3-astra -c model_reasoning_effort="high" --sandbox workspace-write \
      --cd <a copy of the repository> -o <report.md> "<the brief>"
```

always on a **copy** made from `git ls-files -co --exclude-standard` (so
nothing that is ignored, PLUMB included, goes along) with its own `git init`.
What it changed came back as `git diff` and was taken over with `git apply`
after reading it. It never worked in this folder.

**The runs** (2026-12-12; tokens as Codex reported them):

| Run | Asked | Came back | Tokens |
|---|---|---|---|
| vision | Read the project against `docs/VISION.md`: where does it fall short, what would you build next, how to split the work | Four findings with reproductions (below), a ranking led by *behavioural contracts*, a split | 102,467 |
| bugs | Find defects a user would meet; reproduce each | Ten, each with a script | 112,258 |
| build 1 | Evidence over repeated executions | `outputEvidence`, `runs.compare_observations`, checks that cannot pass on a gap; 8 tests | 100,275 |
| build 2 | Rules, in their smallest useful form | `rules.py`, `--rule`, `rule` in the CLI, `bundle.rules`, the second data file of the demo; 7 tests | 96,513 |
| review 3 | Read what the two had built together, rules included, for false assurance; a failing test with every finding | 25 findings; `tests/python/test_review4_evidence.py` (18) and `tests/js/review4.test.js` (7), all failing; one proposal for what to build next | 184,536 |

With a one-line ping (15,900) that is about 612,000 tokens of the owner's
ChatGPT plan. Two runs came after these: the review of the plan of a
request (170,782; "The plan of a request, and its review") and the Python
half of scenarios (125,275; "Scenarios: a run kept to be made again"):
about 908,000 in all. The files of the third review are named `review4`, after its
brief, which called it the fourth run (it was the fifth).

**What it found, and what was done.** The common thread: the canvas said
more than the record supported.

| Finding | Fix | Test |
|---|---|---|
| A step in a loop was compared by its first execution, so a check passed on a changed later value | `outputEvidence`: one hash over every execution; `compare_observations` (same / different / not comparable, with the gap named); check status `not-comparable` | `test_runs_repeated.py` |
| A changed import did not show as a changed step: `from a import f` → `from b import f` left every digest as it was | The imports a step's names are bound to are part of its digest (`digest.imports`, `importsAll`; diff reason `imports`; anchors, request scope). Graph versions of flows that use imports changed for it | `test_imports_bound.py` (4 of 7 red before) |
| Two different values could share a digest (`['a;s:b']` and `['a', 'b']`) | Value digest format 2, `sha256/2:`, length-prefixed; digests of different formats are never compared | `test_recorder_values.py` (4 red before) |
| The call of a run was noted after the code ran: an argument changed in place was recorded changed | Noted before, as a JSON round trip | same file |
| A failed run counted as having observed a step, and "accept" was offered | `observedFailed`, `onlyInFailedRuns`; accepting is not offered then | `test_effect_cases.py` |
| A file was credited to a run that had only tried to open it, or had written it before somebody else did | The recorder notes how it left each file (`files.state`); `byRun` only when the file still is so, else `afterRun` | `test_files.py` |
| "Nothing else differs on disk" was said of folders that could not be read and of files compared by size and time | `unread`, `unreadCount`, `bySizeAndTime`, and the sentence says "in what could be compared" | `test_files.py` |
| A note of the files taken at an earlier handoff credited later requests with runs made before they were handed on | The comparison is from this request's handoff (`filesAt`) | `test_files.py` |
| Two processes writing review records at once lost one (a report made while a handoff was walking the files) | `reviews.lock`; the record is read again under the lock; `store-busy` after 15 s | `test_files.py` |
| A step a run did not trace read as "did not run"; trimming the list could hide the asked-for step; another request's change was called this one's | `untraced`, `reached` absent = unknown, the target is never trimmed, `also` / `theirStep` | `test_effect_cases.py` |

Found on the way, by me: a file written outside the project was recorded
with its absolute path, and the demo's tracked run records had picked up a
path of this machine (now relative, `../out/x`; records re-made; scanned);
13 demo steps read "not comparable" only because they record nothing
(`empty`, counted as `noValues`); after a rule had been run, what a change
did to the values was read from the rule's other call (`madeFor`; since
the third review no replay is taken at all, see below).

**The third review** (the brief and the report are in the scratchpad,
`astra-out/brief-review4.md` and `review4.md`; they are not in the
repository). All 25 reproduced. What each led to:

| Finding | Fix | Test |
|---|---|---|
| A rule passed when the output it was about had disappeared from the step | The outputs a rule is about are kept (`basis.outputs`, `lastRun.outputs`); one that is gone makes it `not-comparable` | `test_disappearing_output` |
| Two runs of one graph and different source text were set side by side; an import used as a default did not change the graph | `contentDigest` in `lastRun`; `rule add` refuses such a pair, a replay on two texts is `not-comparable`; names read in defaults and decorators are part of the entry step's `imports` | `test_mixed_source`, `test_default_import`, `test_a_rule_is_not_stated_on_two_texts_of_one_graph` |
| A pass stayed current when the source no longer analyzed | `checks.freshness`, one predicate for checks and rules: stale on `lastError`, on another graph, and on the same graph with other text | `test_failed_analysis`, `test_a_pass_is_stale_once_a_file_of_the_flow_reads_differently` |
| Two sequences with an execution without a digest in each were called different; a sequence digest of another format was compared | Holes and formats are gaps (`runs.compare_observations`) | `test_gap_positions`, `test_sequence_format` |
| A set was hashed by what its members print as; a table without its column names and types; `bytes` like `bytearray` | Members by their own digests, type tags, the table's schema in its digest (`recorder._feed`, `_value_digest`) | `test_set_repr`, `Digests` in `test_review4_fixes.py` |
| The final result could read "same" on two shortened texts | `runs.result_state`: digests of one format, else `not-comparable` with the reason | `test_result_without_digest` |
| A record with two observations of one step lost one | Refused at import (`run-invalid`) | `test_duplicate_observations` |
| A note under `params` stood in for a call | A check and a rule need a run with `call` (`check-invalid`, `rule-invalid`) | `test_non_call_params`, `test_a_check_is_not_made_of_a_run_that_does_not_say_how_it_was_called` |
| Storing a call sorted the keys of a dict argument | The store keeps the order under `call` and `calls`; two calls that differ in it are two calls (`model.ordered_json`); a replay's call file is written as given | `test_ordered_call`, `test_what_an_entry_is_called_with_keeps_its_order_and_the_rest_is_in_order`, `test_a_call_is_made_again_in_the_order_it_was_given` |
| Two runs in one second shared an id | Eight random hex digits after the time | `test_run_id` |
| A check could be kept of a run nobody had looked at | The host keeps only the run named by the canvas; with none shown the request offers *Show the run that reached it* | `review4.test.js`, `review4_fixes.test.js`, and in the VS Code scenario |
| A check or a rule run again counted as the run that shows a change | `runs.for_requests`: `observedIn`, `notReachedIn` and `effect` are of runs somebody set up | `test_replay_effect`, `test_replay_observed`, `test_a_check_run_again_stays_a_run_and_is_not_what_a_request_is_seen_in`, `behavior.test.js` |
| `request list` left out the failed runs the host asks it for | `observedFailed`, `onlyInFailedRuns` in the listing | `test_listing_failed` |
| A later value was shown against one of another execution | `execution` on a kept later value; shown as a pair only when equal | `test_later_samples`, `test_a_later_value_says_which_execution_it_is_of` |
| `--check all` ran every check in one interpreter | Each in its own, like a rule's sides (`recorder._replay`) | `test_check_batch` |
| The comparison left out a changed positional argument | `inconsistencies` name `args` / `argv` | `test_positional_input` |
| The task told an assistant to run every rule in the store | `--rule <id>` for the rules of its flows | `review4.test.js`, the VS Code scenario |
| Values showed one value for A and B without knowing they agree | Only on two equal digests | `review4.test.js` |
| "Every step recorded the same" with steps that could not be compared | Said of what could be compared, in the canvas and in `effect.text` | `review4.test.js`, `Words` in `test_review4_fixes.py` |
| A rule result that arrived while the canvas was loading was missed | The watchers always ask; `load` queues one more | `review4.test.js` |
| A stale check drew ✔, an incomparable rule ≡ | `FR.checkGlyph`, `FR.ruleGlyph`: a sign of holding only on `pass` | `review4.test.js`, `review4_fixes.test.js` |
| Chinese lacked words for `not-comparable` and `status` | Added | `review4.test.js` |
| An unused `runDetail` message in the host | Removed | |
| "A person did this" is a flag the command line cannot check | No code: said plainly in the spec (§8), the README and `docs/VISION.md` | |

Found by me while fixing these: on Windows the canvas could read a store
file in the instant a recorder replaced it and report a damaged store (the
host scenario failed once in three runs after the watchers were changed;
`store._steady` now tries again for a moment, `TwoProcesses` in
`test_review4_fixes.py`); `checks.json` was written outside the lock; and a
replay's call file had its keys sorted after the store had been taught not
to.

And, found while writing this up: **the tests and the tools left their
scratch folders in the temp directory**, a few with every run, 283 by
2026-12-12 (about 15 MB). `shutil.rmtree(path, ignore_errors=True)` fails
without a word on Windows on a read-only file (the objects Git writes) and
on a file a process that has just ended still has open. `tools/tidy.py`
(`remove_tree`: makes writable, tries again for three seconds, says whether
the folder is gone) is now what `tests/python/helpers.py` and the tools
use; `tests/python/test_tidy.py` failed on the old way and passes. After
it, a run of everything (preview data, all tests, the acceptance walk) left
nothing. 263 of the old folders were removed; 20 made inside the second
model's sandbox on 2026-12-12 (`flowreview-test-*`, `flowreview-acceptance-*`)
cannot be read or removed by this account and are still there.

Its proposal for the next feature was an acceptance plan on each request.
That is built: see "The plan of a request, and its review".

**Rules** (`python/flowreview/rules.py`, `rules.json`,
`tests/python/test_rules.py`; schema in `docs/MODEL_AND_QUERY_SPEC.md` §5c).
A rule is what a person says must hold between two calls: *between these two
calls this step must record the same* (or *something else*). It is stated in
the canvas under a comparison of two runs (`ruleForm` in `media/details.js`
→ `addRule` in `src/panel.js` → `rule add --human`), kept with both calls,
and evaluated at once, so it may fail from the start. Then:

- the step's card carries a mark (`.m.rul`), a closed card above it says
  that something inside does not hold (`rollup().broken` in `media/view.js`),
  the Overview tab lists the rules and the Step tab those of the step
  (`ruleRow`);
- *Ask for a change…* writes a request on the step from the rule;
- the task an assistant gets (`changereq.brief`, `src/assistant.js`) lists
  the rules of the flow, how each stands, and the command that runs each
  (`--rule <id>`, never `--rule all`: the store may hold rules about other
  flows);
- *Run again…* (`record.launchRule`) types `flowreview_record.py --rule <id>`
  into a terminal after asking: both calls are made, each in a fresh
  interpreter, and the step is compared between the two new runs;
- the two runs say what they were made for (`madeFor`), so they are not
  taken for runs a person made, and are not what a request is seen in;
- a result is `stale` once a file of the flow reads differently, changed
  graph or not, and the card then shows `?`, not the sign of holding.

The demo: `tools/preview.html?data=demo-rule&level=2&select=column_median&compare=1&tab=step`
(the rule fails on v2: `response` 21.0 against 18.4, in a later execution of
the step) and `data=demo-loop` (after the assistant's change it holds).
`examples/imputation-demo/README.md` walks through it.

**What the collaboration was like**, for whoever does it next:

- Give it the code and a question, not a conclusion. The useful findings
  came from the brief that said "read it as a stranger".
- Ask for a failing test with every finding. Three of its claims did not
  reproduce as written and one fix (import bindings) needed a different
  place than it proposed; the tests settled each.
- Say which files it may touch. In build 2 it was told which files I was
  editing in parallel and kept out of them; its patch applied cleanly.
- It writes dense, correct reference notes (`DOC_NOTES*.md` in the
  scratchpad; folded into the spec). Its code needed two changes of mine
  after the fact: a rule's later-execution difference showed two sequence
  hashes where the canvas needs two values, and replay runs were labelled
  with the rule's id.
- One run costs about 100,000 tokens of the owner's ChatGPT plan and takes
  10 to 15 minutes; the third review, of more code, 185,000 and 25 minutes.
- The most useful brief was the last: "you built part of this; now read it
  for where it gives false assurance". It found the faults in its own rules
  as readily as in my code.
- Where its finding contradicted a test of mine (replays as evidence), the
  question was which behaviour a reviewer would want, not which test was
  there first. Decide it, write it down under "Decisions", change the test.

## The plan of a request, and its review

**What it is** (`python/flowreview/plan.py`, `tests/python/test_plan.py`,
`tests/js/plan.test.js`; schema in `docs/MODEL_AND_QUERY_SPEC.md`, "What
will settle a request"). The second model's proposal after its third
review, built by Claude on 2026-12-12. A request may say what the person
will look at to decide that it is done: `request.verification =
{beforeRun, rules[], checks[], by, at}`. Only a person sets it (`request
plan <id> --before RUN --rules a,b --checks c,d --human`), best with the
request: the form under "Change this step" starts with the newest run of
the version asked on, every rule of the flow, and the checks that are not
on the step itself (those hold what it did before, which is what is asked
to change). The task an assistant gets lists it and how each part stands,
with the commands that make the run (`flowreview_record.py --like <run>`:
the entry recorded again with the call, the input files and the folder of
the earlier run) and that run the rules and checks. Where it stands is
computed, never stored (`plan.stand`): the step changed; the run from
before is there and still fit; a run after it, called the same way; each
rule holds; each check passes. Settled means all of it is there to look
at. Nothing accepts a request but a person.

On the canvas (`planForm`, `planEdit`, `planBlock` in `media/details.js`):
one line for each thing with ✔, ✘ or ?, "Record it…" and "Run…" where that
would mend it, "Change…" to say something else. While a plan is open the
sentence under the request's state is a warning, and "Record it…" is the
only primary button. Pictures: `docs/screenshots/preview-plan-open.png`,
`preview-plan-settled-zh.png`, `vscode-canvas-plan-settled.png`.
`tools/preview.html?data=demo-plan&level=2&select=column_median` is the
moment before the run, `data=demo-loop` the moment after.

**The review** (GPT-6.3 Astra's fourth; 16 minutes, 170,782 tokens; its
tests are `tests/python/test_review5_plan.py` and `tests/js/review5.test.js`,
numbered like the third review's `review4`). The brief: read it for where
it gives false assurance, takes control from the person or breaks what the
recorder promises; a failing test with each finding; change no other file.
It brought 43 failing tests, 36 in Python and 7 for the canvas. 12 of the
Python ones passed by the time its report arrived: I had read its tests as
it wrote them and fixed the recorder and the run ids first, and one
(`other-input`) I had found before it. The rest failed here as it said,
but for two.

What changed, by what was wrong:

- *The run that is ticked and the run that is shown could be two runs.*
  The plan took the freshest matching run, the effect the latest. Both now
  ask `plan.after_run` with the same arguments.
- *A run counted as "after the change" on too little.* It must now be a
  run of the same entry, with a call written down as one (not `params`), of
  the text the files have now (a record that does not say which text is
  not fresh), that reached the step with a count above zero, started from
  the same input (`other-input`), and recorded here: a record handed in
  with `run import` is shown as any run and reads `imported`. A run that
  did not trace the step's file reads `untraced`, not "did not reach it".
  While the step itself has not changed the item is `waiting`. A source
  that no longer analyses reads `analysis-failed`.
- *The run from before was trusted by its id.* It is checked again every
  time (`unfit`, with the reason), must be of the text the request was
  asked on (`request.contentDigest`, kept from now on) and its call of the
  kind the entry takes.
- *A run id could be used twice.* `--like X --run-id X` replaced the
  person's run from before with the run after. `runs.import_run` refuses
  another record under an id that is taken (`run-exists`; the same record
  again is fine: `recordDigest`), and the recorder refuses before it runs
  anything.
- *The recorder did not make a call again as it was made.* It read
  bytecode left in `__pycache__` (same size and time: the old code ran and
  the record named the new text); summed the input files after the run,
  which may have written them; forgot the folder it was started in; let
  its own options into `sys.argv` of a function; imported a package of the
  same name before the file; analysed with default settings whatever the
  entry was analysed with; wrote a tuple down as a list. All in
  `recorder.py` now: the project's own modules are compiled from source
  during a recording (`_FreshFinder`; libraries keep their cache), `cwd` is
  in the record and used by `--like`, `--check` and `--rule`, the stored
  analysis settings of the entry are used, a call that does not come back
  from JSON as it was given is `unrepeatable`.
- *Doors for something other than a person.* `{"human": "false"}` on
  standard input counted as a person; an assistant could move a planned
  request to another step (`review relink`); `--like` read a run from a
  path outside the store, and a record that named one entry and the graph
  of another (such a record is now tied to no graph: `runs.link`).
- *The same plan read differently from elsewhere.* On an earlier graph it
  was put together from that graph's run and the current program's checks;
  on the graph of another entry that holds the step it had lost its run
  from before. Both now show the plan as it stands on the current graph of
  its own entry, and say so (`plan.of`, `changereq.own_plan`).
- *The canvas.* Editing a settled plan left "Accept and keep as a check"
  primary beside "Save"; a failed run was offered for recording twice; a
  lost step was offered a recording that cannot reach it; a plan could not
  be taken away once nothing was left to choose from; a chosen run that
  had disappeared became "no run" on Save; "Copy as text" left the plan
  out; the task told the assistant to make a run like one that is gone.

Two of its tests were changed, and say so where they stand. *The
historical view:* its fixture recorded a run that settles the current plan
too, so the test failed on its first line, for another reason than the one
it names (seen by running it on the unfixed copy); the fixture now calls
the entry another way, and the finding itself was real. *`--like` after an
edit nobody analysed:* it asked for a refusal. Not taken: the recorder
analyses the text it is about to run and ties the run to that graph, which
becomes the current one, so nothing is recorded under the graph a person
looked at before the edit. The test now holds that.

What it checked and found sound is in its report: 21 suspicions, among
them that an `ai:` author cannot set or remove a plan, that a missing rule
or check never reads as passing, that a run made for a check never counts,
that settling does not accept, and that analysis executes nothing.

Asked what the weakest link is for someone using this on their own
project, it said: getting a trustworthy, repeatable execution of the
behaviour they care about. A real project starts through a launcher, reads
its settings from the working folder, depends on several files and takes
long to reach the branch that matters. Its proposal is in "Next steps":
saved execution scenarios.

## Scenarios: a run kept to be made again

**What it is** (`python/flowreview/scenarios.py`; schema and commands in
`docs/MODEL_AND_QUERY_SPEC.md` §5d and §8). The second model's proposal
after its fourth review: on a real project the weakest link is getting one
trustworthy, repeatable run of the behaviour the person cares about. A
person keeps a run under a name; kept with it are the call, the folder it
was started in, the input files it named (path, size, digest), the files
inside the project it was heard to read and did not write (size, time,
digest), and the steps it is kept to reach. `flowreview_record.py
--scenario <id>` makes the call again on the source as it is, imports the
run (an ordinary run somebody set up, with `scenario: <id>` and the
scenario's title as its label) and prints `REACHED` or `NOT REACHED` for
each of those steps. Two things are kept apart: `readiness` (are the files
what they were: read off the disk, nothing is run) and `state` (what the
last run reached: `ok`, `not-reached`, `failed`, and `stale` when that run
is not of the program as it is). A file that is gone refuses; a file that
changed refuses unless `--changed-inputs` is given. It is a recipe, not a
claim: nothing passes.

**How it was built** (2026-12-12, about 25 minutes side by side). I wrote
the contract first (the brief is kept outside the repository, in the
session's scratch folder; what it fixed is what §5d says): the record,
the functions and their refusals, the recorder's options, output and exit
codes, the commands, the bundle key. GPT-6.3 Astra built the model, the
recorder and the command line on a clean copy (125,275 tokens; 24 tests,
`tests/python/test_scenarios.py`, unchanged here). At the same time I
built against the contract: `buildScenario` and `launchScenario` in
`src/record.js`, the messages `addScenario`, `runScenario`,
`removeScenario` in `src/panel.js`, the Runs tab in `media/details.js`
(`scenarioRow`, `scenarioForm`), the line in the assistant's task
(`src/assistant.js`), the demo data and the checks. The halves met with no
change to the contract. Its patch was read before it was applied
(`git apply`), and reading it found two things its tests did not hold:

- an input that named a word and not a file (`--input mode=fast`, kept as
  `{"value": …}`) made the scenario read `input-missing` for ever: such an
  input is not looked for now;
- every bundle hashed every named input in full: a project whose inputs
  are large files would have waited on each click. The listing now reads a
  named input again only up to 1 MB (`files.HASH_BYTES`); a larger one of
  another size has changed, one of the same size is left to its entry
  under `reads` (size and time). The recorder still reads it whatever its
  size before it runs anything (`readiness(..., thorough=True)`).

Both with tests of mine (`tests/python/test_scenarios_fixes.py`, 5), which
also hold the calls exactly as the host makes them. One thing of its I
kept though the contract did not ask for it: when the recorder cannot
analyse the entry of a scenario it notes the failure in the store
(`record_failure`), as the canvas would, so the last result reads stale.
`--like`, `--check` and `--rule` do not do that.

**On the canvas.** Runs tab: "Keep as a scenario…" on a run of the graph
shown that somebody set up, that ended well and can be called again (not a
check or rule made again, not one that is a scenario's already). The form
names it (the run's label to start with) and offers, as what it must
reach, the steps the reader selected or pinned on the graph, where the run
is the one on the graph and reached them: only of that run is it known in
the canvas what was reached. Without any it is kept as a way to run. The
scenarios of the flow are listed above the runs: state, title, the call
as a person would write it, input files, each step with ✔, ✘ or ? (a `?`
when the last run is stale or the step is not in this graph), what is not
as it was (a named input is said once, by its name and path, though the
run also read that file), the last run, how many files it watches (their names in the title) and,
of an input over 1 MB of the size it was, that it was not read again. An
input that is a word (`mode=fast`) is said as it was given, not as a file
to open. "Run…" is the primary button only
when the state is not `ok`; with a changed file it reads "Run on the files
as they are now…" (that passes `--changed-inputs`); with a missing one it
is disabled. Pictures: `docs/screenshots/preview-scenario.png`,
`preview-scenario-keep.png`, `vscode-canvas-scenario.png`.
`tools/preview.html?data=demo-scenario&level=2&tab=runs` (`&run=<id>` puts
a run on the graph, `&keep=<id>` opens the form under it).

**With the plan of a request.** Nothing in the plan changed. A run made
with `--scenario` is called as the run it was kept from, so it is the run
after a change for a plan whose run from before is that run (Astra's test
7 holds it). A plan does not name a scenario; see "Next steps".

## Scenarios reviewed: a scenario says only what its record shows

**What happened** (2026-12-12, afternoon). With "Ultracode" on, the
scenarios of the morning were reviewed by a workflow of nine Claude agents
(five reviewers, each from its own side, with probes on scratch projects;
verifiers that tried to refute each finding; a critic that looked for
what all had missed): 32 findings, 28 confirmed, 4 refuted, and 5 more
from the critic. They are one finding thirty-three times: *a scenario
said more than its record shows*. "Reached" for a step that was deleted
and whose place another statement took; "ready" while a file the run had
looked for in vain had appeared; "ok" after an edit to a module the graph
does not hold; "ok, reached" for a record handed in from a file.

**The rule, and where it is written.** The fixes were written down first
as one contract with one rule at its head, which is now the rule of
`docs/MODEL_AND_QUERY_SPEC.md` §5d: a scenario says what its record
shows, and where the record does not show, it says "not known" and never
"reached", "ok" or "ready". What follows from it (all in §4, §5a to §5d
and §8):

- **A kept step is a statement**, not only a place: `mustReach[i].code`,
  and for a group `members`, a digest of the statements inside it. A run
  answers one of three: reached, not reached, **not known**, with why:
  `gone` (not in the run's graph), `changed` (another statement stands
  there than was kept; the line says whether the run reached that one) or
  `unproven` (line tracing cannot tell entering an arm from testing its
  header: `except ValueError: pass`, `elif x: y = 1`). The recorder
  prints `NOT KNOWN …` and exits 5 when no step was missed and one could
  not be told. States `not-known` and `other-files` (the last run was let
  through on changed files and does not speak for the scenario as kept).
- **What an edited step is, only a person says.** Asking for a change on
  a step and then running the scenario kept for that step is the main use
  of a scenario, and by the rule it ends in "not known": the record
  cannot tell an edited statement from another in its place. A person
  can, at a glance. On the row: **It is this step** (the statement there
  now becomes the kept step) and **Forget this step**; `scenario step <id>
  --accept|--drop NODE`, `scenarios.accept_step` / `drop_step`, the canvas
  message `scenarioStep`. The last run is then read again from its own
  record and graph: nothing is run, and accepting does not make an
  answer (a statement the run missed reads not reached). An assistant is
  refused (`human-required`), and its task says that exit 5 after it
  edited the kept step is the expected answer.
- **What a run record says** (`recorder.py`, `runs.py`): the files it
  looked for and did not find (`files.absent`), the folders it listed by
  their names (`listed`), the project's own code it loaded that the graph
  does not hold (`code`, `.pyc` too), how much of each it could not keep
  (`unwatched`, `moreRead`, `moreCode`, `moreListed`), the problems a run
  on changed files was let through with (`changedInputs`), and
  `sourceMoved` when the source changed while it ran: such a run is kept
  as history, never becomes the store's current graph, and what is
  computed from it is stale at once. A scenario watches all of these and
  lists what it could not watch; checks, rules and plans go stale by the
  same code (`checks.freshness`).
- **One definition of "reached"** (`runs.reached_nodes`): a group through
  its members, an arm through its body and not its header, an `unproven`
  observation not at all. Scenarios, queries, plans, request effects,
  checks, rules and the overlay all ask it.
- **The file is read with care**: a damaged record stays in the file and
  is reported (`scenariosDamaged`), the others still list and run; a
  result with missing or contradictory answers, a step named twice and an
  entry the store does not know count as damaged. A run handed in from a
  file starts a scenario as "not run".
- **The host asks before it types.** `scenario show <id> --thorough`
  reads every named input as the recorder does; the canvas types nothing
  unless the answer is whole and consistent. The recorder's line in an
  assistant's task is the line the person's button types, without `-I`
  (under `-I` the project's own packages were not found, and the failed
  run became the scenario's last).

**How the work was split.** Three Claude agents built the fixes at the
same time on the live tree, each owning its files (recorder and run
record; model; host and canvas), test first: 51, 40 and 22 new tests. A
worktree each was not possible, since the work is uncommitted and a
worktree starts from the last commit. Then the owner asked to save
Claude's quota: the workflow was stopped when its last builder returned
(its three verifying agents had only started), and the verifying went to
GPT-6.3 Astra in two runs on clean copies with two commits each (before
and after the fixes), one for each half. It judged the 33 findings fixed
but six in part, and found what the builders' tests had not: sixteen
more defects on the Python side (a stage that keeps its id while a
statement inside it changes; "reached" meaning one thing for scenarios
and another for checks, rules and plans; a run whose source moved reading
"ok" until the next analysis, which the earlier test hid by analysing
before it asked; a scenario refusing its own second run because it writes
a numbered output into a folder it lists; a plan that stayed settled
after code outside the graph changed), and on the host side a refresh
timer shared by all stores, the query's interpreter used for the
recorder, line breaks typed wrongly into two shells. It turned single
fixes off to see that a test notices, which showed two of the builders'
tests to be blind. A third run, on both halves merged, built the two
buttons, the `unproven` answer and the refusal of an unknown entry (31
tests). Codex tokens this afternoon: 203,984 + 208,829 + 182,543; about
1.5 million since the second model joined. Claude's: about 2.4 million
for the review and about a million of output for the three builders,
which is why the rest went to Codex.

Each patch was taken into the tree only where the file here was still
what the copy started from (`tools/second_model.py take`); the briefs,
the contract, the findings and the three reports are in the session's
scratch folder, outside the repository, and what they fixed is in the
reference.

**Decisions of mine in this part** (the last three were the second
model's questions): no workflow of Claude agents after the owner's word
on the quota, though "Ultracode" asks for one on every task: the later
and more specific instruction was followed; an arm whose entry cannot be
told answers "not known" and is not offered as reached, instead of the
contract's first "keeps its header's count"; a scenario that names an
entry the store does not know is refused before anything runs; a working
folder or an input outside the project needs no new approval, since it
is a legitimate use, the row shows it and a person presses the button.

**Pictures and preview.** `docs/screenshots/preview-scenario-step.png`
and `tools/preview.html?data=demo-step&level=2&tab=runs&run=r_demo_step`:
a scenario whose kept step was edited, with the question mark, what the
row says and the two buttons. In real VS Code:
`vscode-canvas-scenario-not-known.png`, then `vscode-canvas-scenario.png`
after the person's answer and the next run.

### The evening: reviewed as a whole, and a plan that names a scenario

**Why another round.** When I stopped in the afternoon, three things were
open that an agent could close: nobody but its author had read the third
run's work, nobody had read the whole after the merge, and the documents
had been written from reports. All three went to the second model, to
keep Claude's quota: a review on a copy that also held the code from
before the afternoon as a branch (`before`) to compare with.

**The review** (about 401,000 tokens; 34 Python and 7 JS tests, each
failing first; `tests/python/test_review7.py`, `tests/js/review7.test.js`).
Its verdict: fit to commit after its repairs. What it repaired, by kind:

- *what counts as having run*: the body of `for x in []:` and of `while
  False:` counted as reached, as did a statement after a condition that
  ends on its line; a failed `elif` test in an old record was read as
  entry, and checks and rules that had passed on such evidence went on
  passing (they read "not comparable" now, the stored answer untouched);
  the graph's badge, the Values panel and the step's summary said "ran"
  of an `unproven` observation;
- *what the person accepted*: they saw statement B under "It is this
  step", the graph moved on to C, and the press accepted C. A row now
  carries a digest of what it offers (`mustReach[i].replacement`), the
  canvas sends it back and the model compares it under the lock;
- *two writers*: two processes saving graphs lost one entry from
  `index.json`; two recorders given the same run id both ran the project.
  Index writes are serialised; a named run id is reserved before
  anything runs (a lock file of its own, so that a long run does not
  keep a person from dropping a step);
- *records that pass for others*: a record handed in again turned a
  local run into an imported one; a run of another entry under the same
  id was taken; a check could be made from a call that cannot be made
  again; a missing check id ended in a traceback;
- *rules, plans, inputs*: a failed pair erased an output a rule had seen;
  the order of keyword arguments counted in one place and not in
  another; a word given as an input was lost through `--like`; a file
  opened `r+` and left alone was not watched;
- *authority*: an assistant could make a request that was already
  resolved, or move a confirmed record to another step; a damaged
  discussion id could name a file outside the store;
- *cost*: one bundle read the same graphs and the list of runs several
  times. On a graph of 3,007 nodes with five scenarios, checks and rules:
  698 ms before, 281 ms after (model time, in process).

It wrote stores with the package of branch `before` and read them with
the code as it is, and ran the real command line under the real host
code where tests had used scripted answers.

**The decisions it left, and what was decided** (built by the next run,
`test_review8.py`, `review8.test.js`):

1. `--check` and `--rule` took `--cwd`: a check passed in another folder
   and settled a request, then failed in its own. Refused now (`usage`),
   as with `--like` and `--scenario`.
2. A miss that is not shown is not a miss: `runs.EntryEvidence` is one
   distinction for checks, rules, requests, plans and effects; the state
   `unproven` where one is given, `unprovenIn` beside `notReachedIn`.
3. A check, a rule or a scenario run during which the source moved ends
   with 5 where it would have ended with 0, after a line that says so.
4. A scenario removed while its run is under way: `scenario-removed`,
   exit 1, naming the run that was kept.
5. What the promises cover is said in the documents: `--human` is what
   the caller asserts; an export and `--out` write where they are told;
   a recorded project does its own writes.

**A plan that names a scenario** (about 321,000 tokens with the five
decisions and the documents; `test_plan_scenario.py`, 11;
`plan_scenario.test.js`, 4). `request.verification.scenario`, said by a
person with the plan (`request add` with a plan, `request plan
--scenario`). When no run from before is named, the scenario's last run
is taken if it fits (of the text the request was asked on, recorded
here, not on changed files, source not moved); with none, the plan has
no pair of runs and the scenario item stands alone. The item takes its
state from the scenario's listing and carries its `notKnown` and its
readiness problems. The run after the change is made with `--scenario`
(the task, and "Record it…" on the plan, with the host's question). The
main case, in the demo and in the check in real VS Code: a change is
asked for on a step, the scenario kept for that step is named, the edit
is made, the scenario is run. The run after the change counts; one item
stays open, the scenario's answer for the edited step; the person says
"It is this step", and the same run settles the plan. The request is
still theirs to accept. Choices of the second model that I kept: a plan
that names a scenario takes no imported run as the run from before (a
plan without one still may); a run given `--changed-inputs` though no
file had changed does not settle the item (`waived`); when the canvas
saves a request and its plan fails, the request stays and is not handed
on.

Two small things on the row went with it: it says in words what the last
run reached at a changed step, and a long step name wraps inside its own
box instead of under its mark.

**The documents.** The second model listed the sentences the code does
not do, section by section. Instead of pasting them I let its next run
write them in: the reference, the README, the vision, the demo's
walk-through, the changelog, and in `AGENTS.md` one paragraph and one
sentence under hard rule 1. I read the `AGENTS.md` change in full and
the walk-through; the rest by its list. This file, the acceptance table
and the session log are mine.

**Pictures and preview.** `tools/preview.html?data=demo-plan-scenario-question`
(`&level=2&select=column_median&tab=step` for the plan, `&tab=runs` for
the row) and `data=demo-plan-scenario-settled`;
`docs/screenshots/preview-plan-scenario-question.png`, `-row.png`,
`-settled.png`; in real VS Code `vscode-canvas-plan-scenario.png`.

### Later that evening: read by a session that had not written it

**Why.** The two runs of the evening had been read by nobody but their
author, and the reference by nobody at all. A new session of the second
model got the repository, the two reports "so that you know what was
claimed", and the tree from before the evening as a branch (review 9,
18:12 to 18:43, about 435,000 tokens).

**Verdict:** the evening's work is substantially sound; fit to commit
after its repairs. It found 28 more defects and repaired them (33 Python
tests in `test_review9.py`, 4 JS in `review9.test.js`). By kind:

- *a result that says more than its record*: a saved scenario result
  could claim success against a contradicting imported run, or hide a
  waiver, moved source, another call or missing observations; a partial
  record's silence was told as a shown miss; `request list` and `status`
  left out shown misses and uncertain entry; `evidence` summed an
  ambiguous observation as execution; a statement after an early return
  on one line counted as reached;
- *the recorder*: a module whose import failed could be executed twice
  and the failure turn into success; a failed parent package could be
  passed by; a missing starting folder ended in a traceback; source
  moved in a module loaded at run time left a replay successful;
- *authority*: an assistant could wipe the apparent change of a planned
  request by linking it to the id it already had; an author string alone
  passed for a person in the stage and overview commands; a baseline
  could be confirmed against another entry's graph;
- *the store*: two threads could enter the same writer lock; a writer at
  work for more than a minute could lose its lock; a linked destination
  inside the store could send a write outside it; a backup copy of a run
  file could stand in for the named run; one bundle could hold an old
  list of runs with a new scenario;
- *the canvas*: after an ordinary recording the button that runs a stale
  scenario again was gone.

**Its findings on Claude's files** (read, not edited): the plan's preview
data set asserts too little and leaves a setting in the environment;
`tools/second_model.py` trusts Git's answers, converts line endings in
binary files, matches prefixes as text and does not scan on the way
back; the scenario check in real VS Code can pass without proving
several things its comments say; `press` can reach a hidden control.
All four are handed to the next run to repair, with tests.

**The five decisions it left, as decided:**

1. A scenario and a run from before of another call both stay possible;
   the plan, the task and the canvas say which command supplies which
   item (two runs where call or folder differ).
2. Dropping a kept step or removing a scenario stays one decision for
   every plan that names it; the question says how many open requests
   that is.
3. A person may accept with a plan still open; what stood open is said
   at that moment and kept on the record.
4. A stored result whose run file is gone stays, counts, and says that
   the run can no longer be opened.
5. The recorder: `--call-json` is an object with `args` and `kwargs` (a
   bare list stays accepted); anything malformed is a `usage` error, not
   a traceback; what follows the first `--` reaches the script as it is.

### The build after it: the decisions, several scenarios in one plan, and Claude's four files

About 348,000 tokens (18:52 to 19:29); 34 files, taken whole.

- **It read the review's own changes first** and repaired two more
  things: comparing two older runs without recorded calls could lose a
  difference in starting folders; the lock for reviews and the
  reservation of a run id could follow a lock file name that pointed
  outside the store.
- **The five decisions as built.** (1) `after.scenario` says that a
  scenario's run also supplied the pair; `plan.separate: true` that two
  runs are needed, and the canvas and the task then give one command per
  item. (2) `scenario show`, `scenario step` and `scenario remove` list
  the open requests that name the scenario (`requests`), and both
  questions say how many. (3) "Still open" beside the buttons, "Open at
  acceptance" afterwards, `history[].openAtAcceptance` on the record.
  (4) `historical: true` on a result whose run file is gone: it counts,
  says so, and offers no "Show the run". (5) a malformed call is a
  `usage` error with exit 1; words after the first `--` reach the script.
- **Several scenarios in one plan.** `verification.scenarios[]`, in the
  order chosen; one choice is also written as `scenario`, and an older
  record with only that reads as a list of one. `--scenario` may be
  repeated on `request add` and `request plan`. Each is one item; the
  plan is settled when all are. One pair of runs: the run that was named,
  else the last run of the first scenario, in that order, that fits at
  the time the plan is saved. Canvas: checkboxes, one item and one link
  per scenario. Preview: `tools/preview.html?data=demo-plan-scenarios`
  (one item at the question, one reached;
  `docs/screenshots/preview-plan-scenarios.png`).
- **Claude's four files.** The preview data set of the plan now reads
  the recorder's own answer, compares the plan in full and the list of
  runs before and after the person's answer, and writes nothing before
  all of it holds. `tools/second_model.py` checks every answer of Git,
  compares paths by their parts, leaves binary files alone, scans on the
  way back too, checks the whole batch before it writes, and keeps the
  commit that was handed over in `refs/flowreview/handed` (a copy made by
  the older tool has no such reference: `git update-ref` it, or take
  with the older tool as was done here). The scenario check of the real
  VS Code walk uses two scenarios with different calls and compares the
  plan's four items at each stage. `press` takes the request, scenario
  or step a control belongs to.

**What only this machine could show**, both repaired by Claude after the
take: the new test of the preview data set wrote to a temporary folder
on another drive than the repository, where `os.path.relpath` raises
(its sandbox has one drive); and the check after the window reload,
which the stub never runs, counted the runs that are not a scenario's
and did not know of the run the second scenario is kept from (43 of 44,
then 44 of 44).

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

## Next steps as they were on 2026-12-12

_The list to work from is "Next, in order" at the top of this file._

000000. (2026-12-12, about 20:30) **Paused at the owner's word**, with
   Claude's quota nearly used up. (The pause ended on 2026-12-29; review 10,
   which is said below never to have happened, was run then and taken in.)
   Where it stopped:
   - *In the tree and verified here*: everything up to build 6 (Python
     539, JS 187, acceptance 38 of 38 at 19:48). Real VS Code 44 of 44 at
     19:56, after one more change to the walk: "Record it…" on the plan
     and "Forget this step" are pressed in the real canvas, and the
     editor's question is answered by the test in the person's place
     (`answering` in `tests/integration/index.js`: yes for the first, and
     the host then runs the scenario in a real terminal; no for the
     second, and nothing is forgotten). The lists "Not verified" and the
     evidence table above do not say this yet.
   - *Never happened*: a reading of build 6 by a new session of the
     second model, with a trial of the whole loop on a small project of
     its own making (review 10). Started at 19:52, it sat for two and a
     half hours on "Reading additional input from stdin..." and did
     nothing: no token used, no file changed, nothing to take. Stopped at
     22:30. **Build 6 is still read by nobody but its author.** The brief
     is ready (`astra-out/brief-review10.md` in the session's scratch
     folder; what it asks is the item below plus the trial). When it is
     run again, give the command an empty standard input
     (`codex exec … < /dev/null`): started from a background shell whose
     input stays open, this version of Codex waits for it to end.
   - *Written only in `docs/local/REAL_PROJECTS.md`*: the whole loop on
     one function of one of the owner's projects, on a copy, with a
     stand-in input file (the real one is cloud-only and could not be
     read). Every answer of the tool was right; nothing had to be adapted.
   - *What this is for, in the owner's words that evening*: rule-based
     analysis, as a quick check that hedges generated code and generated
     reports. Other programs will be tried later. What I proposed in
     answer, **not yet agreed**: (1) a check that starts from a change (a
     Git diff), not from a request made here; (2) the assistant's report
     checked by rule against what changed ("said and did"); (3) existing
     tests as scenarios; (4) three verdicts on top, the many states
     below; (5) no new features until the owner has used it.
   - Nothing is committed or pushed.
00000. (2026-12-12, night) **Begin with a reading of the last build**
   (`git diff` of the 34 files of build 6 is not kept as a branch here:
   the copy the second model worked in is in the session's scratch
   folder and may be gone; `tests/python/test_build6.py`,
   `tests/js/build6.test.js` and the report's list say what was built).
   Then, in the order I would take it: the owner's own try; a scenario
   on a project of the owner's that takes work to run (a copy of it in a
   scratch folder, because a recorded project does its own writes); what
   a change did to the values per scenario, where a plan names several
   (today there is one pair of runs); then the older list.
0000. (2026-12-12, evening) What the second model would not yet stand
   behind, and what is next. *Several scenarios in one plan is built
   (see above).* Nothing of its review is open in the code.
   Open by its own account: negative answers of older records where the
   evidence was only missing are read anew, but a record that never kept
   line events cannot be read anew; `--human` is a convention. Next, in
   the order I would take it: the owner's own try (keep a scenario, ask
   with it, hand it to Codex, answer the question); several scenarios in
   one plan; a scenario on a project of the owner's that takes work to
   run; then the older list (checks that look at one function, entries
   that are not functions).
000. (2026-12-12, afternoon) **Until Claude's quota is back, build and
   review with Codex.** `python tools/second_model.py make <folder>` makes
   the clean copy (it stops if a private name is in it; the names are in
   `docs/local/private-names.txt`, not in Git), the brief says which files
   may be edited and asks for tests first and a report, `take` brings the
   files back. The command line of Codex is under "Working with a second
   model". What comes next for scenarios, in the order I would take it:
   the owner trying "It is this step" by hand on a project of theirs; the
   row saying what the run reached at a changed step without a hover (it
   is in the title of the question mark now); a plan that names a
   scenario (below); the two limits Astra named and left: an `else` or
   `finally` with no statement cannot be kept, and a store from elsewhere
   may name folders outside the project.
0. The user is using it on PLUMB_fork now. Their first run left an untracked
   `.flowreview` inside PLUMB_fork (the store setting was not set yet); it is
   theirs to delete. `flowReview.storeLocation` should point at
   `examples/plumb/store` in this repository to see the stages and notes.
00. The new goal (2026-12-11) is open-ended: "the next-generation IDE".
   `docs/VISION.md` ends with what is missing. What only the owner can do
   next: carry one request through in VS Code by hand, with Claude Code or
   Codex in the terminal, on a project of theirs that can be run (PLUMB with
   a capture and its libraries), and keep the result as a check. What an
   agent can do next, in the order I would take it: checks that look at
   one function instead of re-running the entry;
   two requests on one function; entries that are not functions (web routes,
   notebook cells); a second language.
   For the owner's first try with Codex from VS Code: it will ask for
   "Folder access" in the terminal the first time; and
   `python tools/run_integration.py --assistant codex` shows in two minutes
   whether the command still starts it after a Codex update.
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
3a. **Scenarios are built** (2026-12-12; "Scenarios: a run kept to be made
   again" above). What stays open there, in the order I would take it:
   - *a plan that names a scenario*: built on 2026-12-12, evening (see
     "The evening" under "Scenarios reviewed"). One scenario per plan;
   - *the second model reading the two fixes to its half and the canvas
     half*: done, twice (the afternoon's verification and the evening's
     review);
   - *a scenario on a real project*: PLUMB with a capture and its
     libraries. That is where it matters: the run that took an afternoon
     to set up;
   - the analysis settings a run was made with are in the run, not in the
     scenario; a scenario of a store whose settings changed is run with
     the new ones.
   Smaller things from the fourth review, open: say on the canvas when the run
   after the change was recorded before the request was asked (it is taken,
   as equal evidence; the words "after the change" claim an order nobody
   checks); a way for the person to say that a run handed in from a file
   counts; the digest of the run from before kept in the plan, so that a
   record replaced by writing into the store is noticed; `Store.run_path`
   checked against links inside the store. From the third review, still
   open: a reason code beside the English reason of a comparison; module-level
   aliases in the graph (a pass goes stale on any edit meanwhile); proof
   that a person confirmed something.
4. Git: the folder is a repository, public since 2026-12-03 (see "The public
   repository"). Everything since the README note (`20b2505`) is in the
   working tree only: the user has not asked for a commit or a push of the
   work on behaviour (requests, captions, checks, recorded runs, the shell
   quoting, the walkthrough), nor of the work with the second model
   (evidence, rules, the plan of a request, the fixes, scenarios). Ask; do
   not commit unasked.

## Decisions and why

- **A check is made from a run, by a person, and run by the recorder.** What
  is expected is what was observed and looked at, not what somebody typed;
  an assistant cannot make or remove one; and the query command still never
  executes the project.
- **The "Tidy up" button is always in the toolbar** (disabled until a card
  has been moved). Appearing at the first drag, it could wrap the toolbar,
  which made the canvas smaller and moved everything by a pixel or two
  under the pointer. The integration run caught it once the toolbar had
  grown by "Read".
- **A request is a review record, and its state is computed.** Records
  already had an anchor (what the step was when the record was written) and
  were re-associated when the graph changed, so "did anything come of it" is
  a comparison that was there to be made. Storing a state would have meant
  trusting whoever set it; the assistant's report is kept as a report.
- **The assistant that changes code is started by the person, in a terminal,
  with the project as its workspace.** The extension still edits nothing and
  sends nothing. The spec says the same of the first version ("交给独立的
  coding agent 正常编辑"); what is new is that the request is kept, the task
  is built from the model, and the outcome is read back.
- **Captions never replace what the source says, unless a person writes
  them.** An inference shown instead of a docstring would make the graph
  less true than the code.
- **Behaviour first is the default reading.** It changes only steps that
  have words and whose label is code, so a graph without captions looks as
  it did.
- **Private projects are tried, never recorded.** Their stores go to a
  scratch folder and their names to `docs/local/`, which Git ignores.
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
- **A check or a rule run again is not what a change is seen in**
  (2026-12-12, from the second model's third review, against two tests of
  mine). Such a run is made
  with a call kept for another purpose, a rule's second call with other
  input on purpose. A request is `observed`, and its effect read, only on
  runs somebody set up (`runs.for_requests`). The price: after an assistant
  ran the checks and rules, the request still asks for a run.
- **A pass is stale on any edit to a file of its flow**, and when the source
  does not analyze (`checks.freshness`). The graph misses a name rebound at
  module level; until it does not, a comment costs one more run.
- **A check is kept only of a run that was shown**: the one whose values the
  request lists, or the one on the graph. The host picks none.
- **One observation of a step in a record**, with its count. A second is
  refused, not merged.
- **A check and a rule need a recorded call.** `params` is a note.
- **The digest format stayed `sha256/2:`** when sets, tables and bytearrays
  changed their hash: nothing was released with it, and every run record in
  the repository was made again the same day. The next change to what a
  digest covers must take a new number.
- **`--human` is a convention, and the documents say so.** Nothing in a
  store proves that a person was there.
- **What a new request names by default**: the newest run of the version it
  is asked on that ended well, was set up by somebody and can be made again;
  every rule of the flow; the checks that are not on the step itself. The
  person can untick all of it.
- **Settled is said of records made here.** A run handed in from a file
  (`run import`) is shown as any run and never settles a plan (`imported`):
  it is what a run made elsewhere looks like, and what a record written by
  hand looks like. The price: a run made on another machine cannot settle;
  the person can still look at it and accept. Somebody who writes into the
  store directly is not stopped by this, and the documents say so.
- **A run id is taken once**, at import and in the recorder. The same
  record handed in again is the same record. The price: a script that
  recorded under a fixed id into a store that is kept must take a new one.
- **`--like` runs the text that is there.** The second model asked for a
  refusal when the source was edited after the last analysis. The recorder
  analyses what it is about to run, statically, and the run is a run of
  that graph; a refusal would stop the plain case of recording right after
  an edit and add nothing the record does not already say.
- **A plan is one answer wherever it is shown.** On an earlier graph, and on
  the graph of another entry that holds the step, it is the plan as it
  stands on the current graph of its own entry, and the canvas says so.
- **The project's modules are compiled from source during a recording;
  libraries are not.** The second model asked for the whole import tree
  (`sys.pycache_prefix`). That makes every library compile again on each
  recording, seconds for NumPy or pandas, to guard code a change request
  does not edit. `site-packages` under the project root is left alone too.
- **While the step itself has not changed, the run after the change is
  `waiting`**, also when the function around it changed. The two runs are
  still set side by side under the request.
- **A request is asked on a text, not only on a graph** (`contentDigest`).
  One made before this was kept is not held to it.
- **A result that does not say which text it was got on is stale**
  (`checks.freshness`), where before it was taken as fresh.
- **A run that read other data than the run from before is not "the same
  call"** (`other-input`), though the arguments are the same.
- **A button has a name that does not depend on the language** (`data-act`),
  and the webview presses one when a test asks (`press`): the scenario in
  real VS Code clicks what a person would. The reviewer in that scenario is
  called `reviewer`; the machine's Git user would be in a picture otherwise.
- **Test aids live in the product code, inert in normal use**: the webview
  answers `probe`, `snapshot` and `exercise` messages, and the extension has a
  development-only self-test trigger. Neither does anything unless asked, and
  the VSIX ships no test script.
- **A scenario is a recipe, and nothing in it passes.** Two questions are
  kept apart on purpose: are the files what they were (`readiness`, read
  off the disk) and what did the last run reach (`state`, which counts only
  while that run is of the program as it is). A check or a rule is where
  something is said to hold; a scenario says how to get the run they are
  asked of. Kept by a person only, like a check: what a run must reach is a
  claim about what matters.
- **A changed input refuses, and the way past it is named for what it
  does.** `--changed-inputs` on the command line, "Run on the files as they
  are now…" on the canvas, and never in the task an assistant is given: an
  assistant that meets a changed file is to say so, not to run past it.
- **What a scenario must reach is chosen on the graph, not typed.** The
  form offers the steps the reader selected or pinned, of the run that is
  on the graph: the canvas knows what a run reached only for that run. So
  the way to keep a run with a step is: put the run on the graph, select
  the step, keep.
- **Two models at once need the interface written first.** The contract
  named the record, the functions, the refusals, the exit codes and the
  bundle key; each half was built and tested against it alone, and nothing
  had to change when they met. What it did not fix (how large an input may
  be read for a bundle, what an input that is a word means) is where the
  defects were.
- **A scenario says only what its record shows; else "not known".** One
  rule instead of thirty-three fixes: it decided each finding of the
  review, and later the two questions the builders' contract had answered
  wrongly (an arm with no statement, a stage whose inside changed). A
  third answer costs something: a scenario kept for the step that is then
  edited ends in "not known". That is why the person's "it is this step"
  had to be built with it.
- **What a kept step is, only a person says.** The record cannot tell an
  edited statement from another in its place, and an agent that made the
  edit is the last one to ask. Accepting reads the old run again and does
  not make an answer: a statement the run missed stays missed.
- **The owner's sentence about the quota over the standing "Ultracode"
  line.** The line asks for a workflow of agents on every task and says
  that tokens do not matter; the owner then wrote that 15% was left until
  Monday and to use Codex more. The later, specific sentence of the
  person was followed: the Claude workflow was stopped after its builders,
  and verification and the rest of the building went to the second model.
- **Each run of the second model begins by reading the run before it.**
  A session that did not write the code, told to trust no report, found
  28 defects in work whose every test passed and whose author had called
  it fit to commit; the session after it found two more in the review's
  own repairs. The reading costs a fraction of a build and is the only
  reading the code gets while Claude's quota is short.
- **Take, verify here, and only then start the next run, in one
  command.** `take` → preview data → all tests → acceptance → real
  VS Code → copy → the next run, each step only if the one before it
  passed. Claude is called once per run instead of four times, and
  nothing is built on a tree that fails here.
- **The reviewer writes the reference.** The schema and command reference
  was written three times from reports and each time differed from the
  code in a dozen sentences. The model that has just read the code writes
  it now; Claude reads the change. The handoff and the logs, which say
  what was asked and decided, stay with whoever talked to the owner.
- **A second model's review of its own afternoon was worth more than its
  price.** It was asked as a stranger would be (the code from before as
  a branch to compare with, and a list of what nobody had read), and it
  found some forty defects in code whose every test passed, among them
  its own.
- **The second model verifies each half apart, then builds across both.**
  Apart, each run could read its half whole and against the review's
  probes; the thing that crossed both halves (a person's answer for a
  step) went to one run on the merged tree, so that no interface had to
  be agreed between two runs.

## Things that bit during this session

- **A run comparison names a step as the older graph did.** `runs.compare`
  takes labels from both graphs and the older one wins; `effect.py` looks
  the step up in the current graph again. A step that calls a project
  function is labelled by that function's name, not by its code: tests find
  steps by `code`.
- **What holds a step has data edges of its own.** A function's entry node
  hands its parameters to the steps that use them, a loop its variable.
  Following those from "something inside changed" marks half the function
  as affected. `reach()` in `effect.py` keeps the cases apart.
- **A message `{type: 'exercise'}` to the canvas runs the whole
  self-exercise**, whatever else the message carries. To open something for
  a test, give it a message of its own (`showChanges`, `showEffect`).
- **`await panel.load()` may return before the data is there.** A load asked
  for while another is running is queued and the call returns at once.
  Tests that read `panel.bundle` right after it must wait for the value
  they expect (`until`), and host code that needs fresh facts asks the CLI.
- **The canvas reloads when files in the store change** (records, runs,
  checks, captions, stages). A test that drags or measures right after
  writing to the store has to let that settle first.
- **`.check` is already a CSS class** (the checkbox label). A list row with
  that class is laid out as one line.
- **`README_TEMPLATE` in `store.py` is a format string.** A row with JSON in
  it needs its braces doubled, or every `analyze` fails with a `KeyError`.
- **The scratchpad can be emptied between days.** `patchlib.py` was gone on
  2026-12-11 and had to be written again.
- **A walk of the whole research folder does not finish** (OneDrive): look
  in named folders, a few levels deep.
- **After `cd` into another folder in a Bash call the session stays there.**
  Start the next command with `cd` to the repository.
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
- **A terminal is not the extension host.** It can find another program
  under the same name (it did: `codex`), and it reads the line with a shell,
  which a list of arguments given to `spawn` never meets. Whatever is typed
  into a terminal needs a test that types it. `run_integration.py` keeps
  what an assistant's terminal shows (shell integration:
  `onDidStartTerminalShellExecution`, `execution.read()`); without that, a
  command that fails at once looks like an assistant that is slow.
- **Looking for a Codex session, look only at the test's own.** The folder
  `~/.codex/sessions` holds the owner's other work. Read the first line of a
  file (it names the working folder) and nothing more unless that folder is
  the scratch copy. On 2026-12-11 the newest file was read without that
  check and was unrelated work of the owner's; nothing from it was kept.
- **`tasklist` can hang for minutes** on this machine; `Get-Process` answers.
- **`shutil.rmtree(path, ignore_errors=True)` is not a cleanup on Windows.**
  It gives up on the first read-only file and says nothing. Use
  `remove_tree` from `tools/tidy.py` for a scratch folder, and look at the
  temp directory after a change to how tests make their folders
  (`flowreview-*`).
- **Two processes and one store file, on Windows.** A file cannot be opened
  while it is replaced, nor replaced while it is read. With the canvas
  reloading on every change of the store this showed as "PermissionError …
  reviews.jsonl", once in three runs of the host scenario. `store._steady`
  waits; if it shows again, look for a reader that does not go through
  `Store.read_json` or `load_reviews`.
- **A second model works on a copy.** Make it with `git ls-files -co
  --exclude-standard` piped through `tar`, give it its own `git init`, take
  the result back as a diff or as files, and read it first. And start every
  command with `cd` to the repository: the session's working directory
  followed a `cd` into such a copy once.
- **`python tools/run_tests.py js <pattern>` runs everything**: the pattern
  only applies to the Python tests. To run one JS file: `ELECTRON_RUN_AS_NODE=1
  "<Code.exe>" --test tests/js/<file>`.
- **Recorded data must be made again after a change to the recorder**:
  `python tools/make_preview_data.py`, `python examples/imputation-demo/make_demo.py`
  and `python make_runs.py` in `examples/image-demo`, or tests on the demo
  data compare digests of two recorders.
- **`await panel.load()` and the watcher.** Now that the canvas follows
  `runs/*.json` by itself, a load asked for while one is under way returns
  the earlier bundle: after writing to the store, wait with `until`, do not
  count at once (the recorded-run check failed once in three runs that way).
- **`tools/preview-data/plumb.json` changes when anybody regroups PLUMB.** It
  now holds Codex's stages and review records; tests on it assert structure,
  not names or counts.
- **Awaiting a notification holds the caller** until the user dismisses it. Use
  `.then()` for "Open" actions on `showInformationMessage`.
- **A reviewer's test can fail for another reason than the one it gives.**
  One of the second model's 43 failed on its first assertion, about the
  current plan, before it reached the line the finding was about. Run each
  on the unfixed copy and read which line fails.
- **`sys.pycache_prefix` pointed at an empty folder** stops stale bytecode
  for everything, and makes every library compile from source on each
  recording. A finder for the project's own files does the part that
  matters (`_FreshFinder` in `recorder.py`).
- **A test that fails skips its cleanup**: two `flowreview-host-*` folders
  were left in the temp directory by two failing runs of the host scenario
  and removed by hand.
- **In a Bash call, `cd` elsewhere inside parentheses.** A plain `cd` into
  a scratch copy moved the session's working directory twice, and the next
  command ran in the copy.
- **In the real webview a change of graph version clears a comparison**,
  what the form ticks depends on what the store holds from earlier checks,
  and a run made with `--like` is labelled `called as …`: three
  expectations of the scenario that were wrong before they were right.
- **The harness transcript is not a complete record of what the assistant
  showed.** Some short status lines never reach it. Write a session log.
- **`panel.load()` returns at once when a load is under way** (it notes
  that another is wanted and leaves). A test that calls it and then reads
  the bundle may read the old one: wait for what is expected
  (`until(...)`), in the host test and in the scenario alike.
- **A picture that goes into Git shows whatever the run was called with.**
  The scenario check first wrote to a folder in the temp directory, and the
  call on the row read `out_dir="C:\\Users\\…"`: this machine's path in a
  tracked picture. It writes to `../scenario-out` now. Look at a picture
  before it is kept, for paths and names as well as for layout.
- **Earlier checks leave state in the real window.** The form offered two
  steps where the check expected one (another check had pinned a step), and
  the count of runs and of withdrawn requests after the reload moved by
  what the new check added. Expect "at least", and count by what a record
  is (`r.scenario`), not by how many there are.
- **`--call-json` wants `{"args": [...], "kwargs": {...}}`** (or
  `{"argv": [...]}`). A flat object of keyword arguments is read as a call
  with no arguments, without a complaint; the entry then runs on its
  defaults.
- **A git command after a failed `cd` changes another repository.** The scratch and temporary folders can lie inside a
  repository that is no part of this one: `git remote remove origin` behind a `cd` that failed took the remote of that one (put back
  with the owner's consent). Write `cd X || exit 1`, and `git -C <folder>` for everything that writes.
- **A test file beside `helpers.py` imports it first** (`import helpers`
  puts the package on the path), and the command line reads a payload only
  with `--stdin`: both cost a failing test that said nothing about the
  code.
- **A scan that crashes reads as a scan that found nothing.** Before a
  push the files are searched for names of the owner's other projects. Git
  Bash's `grep -i -F -f <list>` aborted on that list (a core dump, its
  message lost in the pipe), and the search printed no match. Seen only
  because one name that is public, and in `AGENTS.md`, was missing from
  the result. Do that search in Python, and make sure it finds something
  that is known to be there. The crash also left `grep.exe.stackdump` in
  the repository root, untracked and not ignored: removed.
- **A test that analyses before it asks hides a stale result.** The
  builders' test for "the source moved during a run" read the flow again
  and then asked whether the result was stale; it was, by then. Until the
  next analysis the run read "ok" and a plan could count it. Found by the
  second model turning the fix off and seeing the test still pass. When a
  test is about a moment, ask at that moment.
- **Agents working on an uncommitted tree cannot have a worktree each.**
  A worktree starts from the last commit, and here that is the public
  repository of weeks ago. Three builders shared the live tree by file
  ownership, in an order (the recorder first, the model after it), and
  the second model worked on copies (`tools/second_model.py`).
- **The contract handed to the second model held one path of this
  machine** (the interpreter the JS tests run on). It was found by the
  scan after the copies were committed, so both commits of each copy were
  written again. Scan what is handed over before it is committed, briefs
  and reports included: `second_model.py make` does it in that order now.
- **A `cd` into a scratch folder moved the session's working directory**
  for the commands that followed. Use `git -C <folder>` for a copy.
- **Git in a copy with `core.autocrlf` on shows every line of a file as
  changed** where the engineer's tool wrote other line endings. The copies
  are made with it off, and `take` keeps the endings the file has here.
- **A check that only real VS Code runs cannot be kept right by the
  second model.** `afterReload` in `tests/integration/index.js` never
  runs under the stub. When the walk changes what it leaves behind
  (another run, another scenario), read that function too.
- **The temporary folder is on another drive than the repository on this
  machine.** `os.path.relpath` raises there; a test written where both
  are on one drive passes there and fails here.
- **A fixture that edits the kept step to test a missed branch tests
  something else.** Two older tests changed the identity of the step
  they meant to keep; they passed for the wrong reason until identity
  counted. Seen by the second model when its change made them fail.
- **Preview data must be made again after the model changes shape**, and
  before the JS tests: they read it (`tools/make_preview_data.py`, then
  `tools/run_tests.py`). The demo's project folder is on version 1; a
  data set that needs the wrong version switches with the demo's own
  `use_version.py`, loaded from the repository (the copy `demo()`
  imports is gone when the next function runs).
- **A day with many subagents wrote one history page over another.**
  `export_history.py` named a subagent's page by eight letters of
  `agent-<id>`, two of the id. With seventeen subagents on one day several
  began alike; `--verify` said so (6 problems), the raw copies were whole.
  The pages keep twelve letters of the id now. Run `--verify` after a day
  of workflows, not only the export.

## Conversation history

`docs/history/INDEX.md` lists every session. For each there is a session log
written by the agent, a Markdown rendering with every message in full, and the
complete transcript under `docs/history/raw/` with its size and SHA-256 in
`MANIFEST.json`. A Stop / SessionEnd hook in `.claude/settings.json` refreshes
them for Claude Code sessions and is active: it exported the closing messages of
this session by itself. `python tools/export_history.py --verify` proves the
copies are complete. Agents that are not Claude Code should write a session log
by hand.
