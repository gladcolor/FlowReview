# Session log, 2026-12-29: the quick check

Written by the assistant from the conversation itself. What the owner wrote is
quoted word for word. The conversation is the one of session 1, taken up again
after a pause of seventeen days; the model changed to Claude Opus 5.6.

## What was asked

Before the pause, on 2026-12-12, the owner had said what the tool is for:

> 好的，以后我们再测试其它程序。FlowReview主要是用基于规则的分析，对冲生成式编程和报告，起到快速检查的作用。你觉得有什么需要改进的？

(Later we test other programs. FlowReview is mainly for using rule-based
analysis to hedge generative programming and reports, as a quick check. What do
you think needs improving?)

I had answered that the direction is right and that the check starts in the
wrong place: from a request made on the canvas, while generated changes arrive
from outside. Today the owner wrote:

> resume your goal

and, after the session was cut off once,

> resume

So the pause is over, and I built the first two of the things I had proposed:
a check that starts from a change, and a report held against the change by rule.
With them came the three verdicts, and a way to look a report's numbers up in
the files its results are in.

## What was built

- `check-change`: what a Git diff did to the program, told by rules. The model
  is in `python/flowreview/`: `versions.py` (two versions of a project, one of
  them held in memory), `steps.py` (a function as steps, two versions side by
  side), `problems.py` (what must fail, told from text), `changecheck.py` (what
  is worth a look, what could not be told, the verdict).
- `check-report`, and `--report` of the first: `reportcheck.py`.
- `--hook`: the same as the Stop hook of Claude Code or Codex.
- **Flow Review: Check What Changed** in the editor: `src/check.js`,
  `media/check.js`, an entry in the sidebar, a button in its title.
- Codex's tenth review was taken in (below).

## Decisions, and why

- **Three levels of findings, and only two of them decide the verdict.** What
  must fail makes it "does not hold". What reading cannot tell makes it "cannot
  tell". What is worth a look decides nothing: an intended change of a value is
  not a defect, and a check that cries at every one is switched off in a day.
- **"Holds" is rare on purpose.** It needs the same program, or a kept run of
  every changed step on this code. A static check that said "holds" because it
  found nothing would be the thing this tool is meant to hedge.
- **Silence where reading cannot settle it.** A false "wrong" costs more than a
  missed one. Star imports, `__getattr__`, a name bound twice: no finding.
- **Only what is new.** A problem that was there before the change is not told.
- **The other version is never checked out.** It stays in memory, read from
  Git, so the project folder is not touched.
- **The findings go back to the assistant as text**, by the clipboard, with
  what to do for each level. Nothing is sent anywhere.

## How it was tried

On history: every recent commit of 20 of the owner's repositories, read from
Git alone, 305 commits, no crash. Six were called "does not hold". Five are
true, verified by hand (an import that was missing, a test helper that
imported a function nobody had written, a file of constants lacking names, in
two copies, a file committed with broken syntax and repaired two commits
later). One was false: an f-string that Python 3.12 can read and the 3.11 in
use here cannot. Such a file is now "not seen", not "wrong". No names here;
they are in local notes.

With planted faults: one known fault at a time put into a copy of this
project's own code. 95 of 96 were found, 87 of 90 when tests were among the
places. Each miss led to a new rule (a call that still fits but hands its value
to another argument; a check hidden in a `try`; a function emptied to a
constant).

On my own mistakes: while writing the `--commits` option I used a module I had
not imported. The tests of the day would have found it later; I ran the check
first, on the whole uncommitted work of 185 files. It named the line as the one
wrong thing. It also found an argument in `changereq.py` that nothing reads.

## What went wrong, and what it taught

- **A folder further up can be a Git repository.** A project without a
  repository of its own lies inside it, and the check took every file for new.
  Git now has to hold an earlier version of the folder itself; otherwise the
  answer is "no earlier version to compare with". Found because a test of mine
  that expected exactly that answer failed on this machine.
- **A followed rename was noise.** After a function got a new name, a test that
  only used the new name was said to "expect something else". A caller that
  follows a rename is now told as that and counts as the same program.
- **The JS test runner hid why a test failed.** It printed the first 200 lines
  of a long report. It prints what the failing tests say now.
- The tenth review of the second model was cut off with the session and
  finished in its own session with `codex exec resume`.

## The tenth review by GPT-6.3 Astra

It read the build of 2026-12-12 as a stranger and walked the whole loop on a
small project of its own (five modules, a command-line scorer). It repaired 26
defects and wrote tests for them: a replay in another folder that was claimed
as a good one, a pinned run that was replaced, stale evidence in listings,
doubled fields in the recorder's JSON, arguments from the canvas that were not
what they should be, private names written with other Unicode forms. As a user
it met two misleading answers and repaired both. It never needed a dozen of
the tool's words, which is worth more than the repairs: the many states are
for the maker, not for the reader. Tokens: 321,726 in the second part of the
run, on the owner's ChatGPT plan.

## The tests as evidence

"Cannot tell" was the answer to nearly every change, and the way out of it
was a list of commands. So the next step was built the same evening:
`flowreview_record.py --changed`, and the button *Run its tests…* on the page.
It runs the project's tests that reach the change, in the Python that starts
it, and notes which lines they executed. The check then names each changed
step no test executed, and "all tests pass" in a report is held against what
was seen.

What I decided, and why:

- **A person starts it.** It executes the project. The page asks first and
  shows the command; the check by itself still runs nothing.
- **A result is of one state of the code.** After any edit of a Python file it
  is an old result and decides nothing.
- **"Could not run" is not "failed".** A Python without the project's modules
  says nothing about the change. My first version called that wrong.
- **A failing test is run again on the version before the change**, laid out in
  the temporary folder. An assistant's favourite sentence is that a failure was
  there before; now it is looked up. If the project is installed in place, the
  copy would be tested on the new code, and nothing is said.
- **Tests weakened in the same change do not settle it.**

What trying it on this repository taught: 666 tests passed and the answer was
still that nothing is known of the executed lines, because some tests here set
a trace function of their own and so ended the noting. It is put back before
each test now. A warning of Python 3.12 about our own source came up on the
way and is repaired; a test compiles every file with warnings on. And a changed
value of a module or a class had never been followed to the functions that
read it, so no test was found for it; it is now.

## The eleventh review by GPT-6.3 Astra

It was given the quick check to attack, on a clean copy. It wrote 48 Python
tests and 9 JavaScript tests, of which 42 and 8 failed on the code it was
given, and repaired what they showed: conditional imports, shadowed names and
patched functions that were called wrong; class edits, removed files, swapped
definitions and imports that were called "holds"; plans and denials in a
report read as claims; a hook that waited for the end of an input that stays
open; an old answer of the page that came back late. Tokens: 220,637, on the
owner's ChatGPT plan.

I took it in by a three-way merge, because I had gone on in the same files, and
changed three things:

- It refused every repository whose Git configuration names a filter, an
  include, another work tree or a partial clone. Git LFS and submodules are of
  that kind, and they are common. Filters are now switched off by name, for
  Git's own list of them; a test plants a filter that would leave a mark.
- It dropped the person's own Git settings. On Windows every file with other
  line ends would then count as changed. They are kept.
- It let nothing but a run of the changed step count, and a new argument or a
  removed step could never be shown. A run of the function on this code counts
  for those; a removed file counts as shown when all tests pass.

Then the whole history was read again with the merged rules, and the faults
planted again. Read from Git alone, over the history of 20 private repositories: 190 distinct
commits were judged both before and after Review 11. Now 4 "does not hold", all
of them true; 180 "cannot tell"; 6 "holds". Three verdicts changed, all towards
caution: a false "does not hold" (the syntax of a newer Python) and two "holds"
(moved files, other imports) are "cannot tell" now. (An earlier count of 305 commits had 42 of
them twice, from copies of the same repository.) A commit takes 0.7 s in the
middle and 8 s at the slow end; this project's own change of 198 files takes 12 s.
Known faults planted one at a time in a copy of this project's code: 52 of 54
named at the level expected.

## Where it stands at the end of the day

Python 722 tests, JS 216, acceptance 38 of 38, real VS Code 45 of 45 checks
(with the new one, which types the tests of a small project into a terminal and
sees the page follow). Nothing is committed or pushed. Nobody but me has used
the page, and the hook has not run inside a live assistant.

## Later the same day: what was asked for

The standing goal asks to go on, and nobody else had written. I took the next
point of the list that needs no word of the owner: a change can be clean and
still be another one than was asked for, and the check could not see that.

**What was built.** The task is pasted beside the report (*Check it against what
was asked for*, `--asked`), and `taskcheck.py` looks up what its words say of
names, files and values: what must stay and changed, what was to be added and is
not there, what it names and nothing touched, what changed though the task
names other things, a value nobody wrote, "the same results" with a changed
value under it. English and Chinese.

**Decisions.**

- *By names and plain wordings only.* It never says that a task was done. It
  can only say that a sentence of the task and the change do not go together.
- *"Wrong" needs a sentence with nothing more to it.* "Do not change `f`" is an
  order. "Do not change how `f` rounds" is quoted, and a person looks. "`g` must
  not change `f`" is about the program and is not read as an order at all.
- *"Beyond the task" was too talkative.* Held against their own commit messages,
  28 of 253 real commits were called that, because one name had come up in a
  long text. It now needs a task that names something in every sentence, or an
  "only" or "nothing else".
- *The findings are in Chinese on a page in Chinese.* A table of templates in
  `chinese.py`, on the side where the sentences are made, because there the tests
  provoke nearly every sentence, and a sentence without a Chinese one fails them.
  What is copied for an assistant stays English.

**The twelfth review by GPT-6.3 Astra** (144,570 tokens, on the owner's ChatGPT
plan, on a clean copy). It wrote 192 tasks the way people write them, 75 of them
with Chinese, against 12 changes. My rules were right on 103 of them and said
"wrong" falsely on 61: conditions across a comma, quoted speech, "don't leave
`f` unchanged", a file the *program* should create, "no new dependencies, except
requests". After its repairs, none of the 192 is falsely "wrong"; it says itself
that the same tasks were used for repairing, so this is no measure of accuracy. It
also found one pattern that took exponential time and three faults of the page
(text lost to a late answer, a selection that collapsed, Ctrl+Enter while a
Chinese character is being chosen).

I took it in by a three-way merge and changed what had become too silent:

- With any list of dependencies in the project it said nothing about a new
  library. Now a library that no list names is worth a look.
- With any changed file that is not Python it said nothing about a missing
  function. Now it looks whether that file has the name.
- A name that several functions carry was passed over. Now the sentence is
  quoted and the place shown.
- A task with a line over 1,024 characters was not read, and nobody was told.
  The bound is 4,096 now, and the page says that the task was not read.
- Added what prompts are full of: `**Do not**`, `IMPORTANT:`, 千万不要, "I would
  like you to … without changing …".
- It had also stopped looking for a function in the most ordinary sentence there
  is ("Add a function `f(x)` that returns …"). My own trial showed that, not a
  test; it is one now.

**Tried on real history.** The messages of 215 distinct commits of the same repositories, taken as
their tasks: no "wrong", and 4 times "beyond the task", all true ("Updated README.md",
and a class changed). Sentences made for 77 of these commits: of 497 orders not
to change something that did change, 413 were called wrong and 84 quoted, because
several functions have the name; none was missed. 1,617 orders about things that did
not change: 14 were called wrong, and both names behind them had in fact changed, in
the code of a script that my trial did not look at. 355 sentences that only look like
such an order ("don't forget to update `f`"): silent. These are my sentences; nobody's
real tasks have been tried.

Python 777 tests, JS 222, acceptance 38 of 38, real VS Code 45 of 45 checks (one
of them now pastes a task). Nothing is committed or pushed.

## Later the same day: the task without pasting it

No new message from the owner; the work went on under the standing goal ("Next" item 3
of the handoff).

**What I found out first.** I had meant to read the last message from the transcript that the
hook's event names, whose format nobody documents. Both assistants document another event,
`UserPromptSubmit`, with the typed text in `prompt`. So nothing has to be guessed: the same
command is registered for both events.

**What that made possible beyond the task.** At the message the state of the folder can be kept
too. The check after a turn then speaks of this turn. Before, it compared with the last commit:
with old uncommitted work the same list came after every turn, and an assistant that
committed its work was not seen at all.

**Decisions.**

- From a message only a broken "do not" is told, never that something is missing: the
  assistant can have stopped to ask.
- New rule: a message that says to change nothing ("don't change any code yet", 先不要改代码),
  and something changed. If the task asks for a change as well and does not say "yet" or "for
  now", nothing is said, because then it means something narrower than its words.
- A turn that the person interrupts has no `Stop`. I noticed this after the first version, which
  would have lost that turn's work for good. It is checked with the next turn now.
- A claim in the report has to be wrong of this turn and of everything not committed.
- The hook speaks Chinese when it is copied from a VS Code in Chinese.
- An assistant that has gone into a folder of the project (`cd`) is still checked for the whole
  project (`CLAUDE_PROJECT_DIR`).
- The message and the changed files as they stood lie in the temporary folder of the system, in
  one file for their owner only. The README says so.

**What the check found in this project's own change**: two new tests that "check nothing by
themselves". One was a false alarm: it runs a program with `check=True`, which is a check. The rule
knows that now, and `check_call` and `check_output`.

**Tried.** 117 random repositories (HANDOFF, "How good it is"): the state at the message was the true
one in all. The commit trial again: 146 distinct commits, no "wrong". Two turns walked on a copy
of this project, in Chinese: "先不要改代码" and a change after it gives 不成立, 任务要求不改代码，但有 1
处变了.

**Tests that start programs** ("Next" item 2). "The tests passed without executing …" could be
untrue when a test starts the project's command line, because what runs there is not noted. To
follow it, the environment or the command of the child would have to be changed, and then the test
is no longer the project's. I chose to say it instead: the number of tests that started a Python
program is told wherever a step is said not to have run.

**Not done**: following such programs. The hook has not run inside a live Claude Code or Codex.

## 2026-12-30: after every change, by itself; and what the program really does

Two messages of the owner, verbatim:

> 这个插件要有很强的交互，每次AI改了代码后，插件需要以rule-based的方法，提取流程，verify data flow

> 插件需要以直观的方式，汇报代码的实际运行结果，重要参数、算法等等，可以使用一定的LLM。

**How I read them** (told to the owner, who can correct it): after each change an assistant makes,
the plugin extracts the flow of the changed functions by rule and opens a page that says four
things: the algorithm as it is now, the parameters that steer it, what it really gave before and
after, and whether the values still flow where they should. A model may write sentences, no more.

**Decisions.**

- *What counts as a change by an assistant*: a Python file that is another one on disk and was not
  saved a moment ago in the editor that is in front of the person. An assistant that works inside the editor
  on the very document the person looks at cannot be told apart, and then only the status bar follows.
- *What it is compared with*: not the last commit. A folder with days of uncommitted work would
  show all of it after every turn. The moment is "when the person last said they had seen it", else
  when the window was opened. I first thought of cutting the work into rounds by the pauses
  between edits, and dropped it: nobody could predict what such a page shows. "Unread until you say so" can be explained in one line.
- *Seen* is refused when the folder has moved on since the page was drawn: nobody has looked at that.
- The page opens beside and does not take the keyboard; once closed it stays closed until there
  was a break of five minutes. The setting `flowReview.afterChange` turns it down or off.
- *Running by itself* is off, and turning it on is a modal question that says what it means: code nobody has read yet is
  executed. It repeats one call the person chose, once for each state of the code, after 20 seconds of quiet, as
  a task of the editor in the background.
- *The model's part* is one sentence for a step whose source says nothing. It is marked, kept under the
  model's name, tied to the code it is about, and refused when it names something or gives a number that code
  does not have. This turns the hedge around: here the rules check a model.
- A finding can be called meant. That is kept in the editor's own storage and is told to the
  assistant with *Copy for the assistant*; the hook does not know of it.

**What the work itself showed.**

- The scenario in the editor failed at first, and rightly: when only a constant was changed (`TEST_EVERY`
  3 to 5) and no function, no kept run was found to show what it did, because runs were looked for by
  changed function. That is the most common thing to change of all. The functions that read the constant count now.
- *Unread* values of a module were a false alarm (another file can read them), and so was "may not be set" on
  loops that try again and raise the last time. Both were found on real history: 216 commits, no
  errors, 5 `flow-unset` as wrong, all copies of one real bug (a value read after the line that set it was
  commented out); of 13 as "look", 5 were the retry loops, since repaired. At most 1.9 s for a commit, 0.8 s in the middle.
- Looking at the page: with the verdict *Holds* the first button must not be *Have it repaired…*.
- Looking at it once more with the image example, whose values are pictures, showed five faults that no
  test had: the wires were drawn before the pictures were there and pointed beside the rows; "every result is read"
  was ticked under a function with a finding that one is not; "every name is set before it is read" was ticked under
  "nothing defines `group_means`"; a function that is gone was said "not to have been run"; the two pictures stood under each other.
  The ticks had claimed more than was looked at for modules, for functions that give nothing back, and for
  what had been so before the change. They count now, and name what is left.
- The clipboard check of the real VS Code run failed twice. Windows refuses the clipboard to every program while the
  screen is locked (`OpenClipboard`, error 5, with `LogonUI` running). The check now tries the clipboard first, and
  says "not seen" when it is closed.
- The walkthrough did not mention the quick check at all, though it is what the plugin is for. It is the first step now.

**Review 13, by Codex (GPT-6.3 Astra)**, on a clean copy, of the hook and the message: 68 of 80
challenging messages that forbid nothing were called broken orders before it, none after; 20 of 20
real prohibitions were caught before and after. It also gave the kept file an owner-only access list on Windows, a
size limit, and its own name for each turn. Not checked by it: POSIX permissions, symbolic links, a second account
on the machine, a live assistant.

**Review 14, by Codex (GPT-6.3 Astra)**, on a clean copy, of the data flow and of the check that is made by itself. The brief
asked it to write at least 100 small functions, decide what is true of each, and execute them to settle doubt.

- *What it found.* Over 126 functions, 17 findings called wrong that were not, 18 ticks that were not true, one overflow. In the
  watcher: a change during a check could be lost or told twice; "seen" could be pressed for a state that was not the one drawn; a run
  could start after the person had turned it off, or with another interpreter or record than the one they said yes to; two runs that were
  not called alike could stand side by side; a password in a default or an argument was shown.
- *What I took*: all of it, with its 13 tests of the watcher and its corpus.
- *What I loosened*, because silence has a price too: it withheld every tick of a function that has a `with`, an `and` or a conditional
  value, so that ordinary functions had none (273 ticks where there had been 361), and it hid each whole line that contained `key` or `token`,
  `sorted(rows, key=…)` included, and whole runs with it. Now only what may really swallow an error withholds a tick, and only the value of a secret is
  taken out (`veil.py`). On its corpus, grown to 138 functions, there are 316 ticks and still no false one and no false finding. The test asks for 290, so that
  a later repair cannot win by saying nothing.
- *What the merge broke, and a test found*: the check in the editor kept the yes to running in the old form, without the stamp, and no run started.
  Looking at that showed that a yes gone stale stayed ticked on the page while nothing ran. It is taken back now, and the page
  says so. "Seen" pressed on a page that was overtaken did nothing and said nothing; it says why again.
- *Its limits, in its words*: no real rebase, no interactive session; two readings of the folder are no snapshot; names and numbers can be checked, prose cannot.
- *What real history showed about the merged rules*: the engine from before the review and the one after it, over the same 145 commits, differ in
  one finding. A counter that starts at 0, is counted up in a loop and is never looked at was no longer told, because the repair took every `x += …` for a
  reading of `x`. It is one only when x may be somebody else's list (`dataflow.grown`). The other way round, "every result is read"
  was ticked over such a counter when it had been there before; the line that counts is not a reader now.

**At the end of 2026-12-30**: Python 904 tests (2 skipped), JS 255, acceptance 38 of 38, real VS Code 1.151.1 46 of 46 checks (the
content of the clipboard was not seen, the screen was locked), the package built. 156 commits of real history without an error. Nothing is
committed or pushed. What was not verified is listed in `docs/HANDOFF.md`, "Now".

## 2026-12-30, later: a real assistant under the eyes of the extension

Until here "an assistant changes the code" was a test that writes a file. Now Codex (GPT-6.3 Astra) really does it: a copy of the demo in a
neutral folder, a VS Code of its own (the isolated start works again), nothing pressed. The task: hold out every fourth row instead
of every third, and report the standard error of the effect. `tests/integration/live.js`, started by `run_integration.py --live`; it writes down
what happened and when. Three runs; each one before the last failed for a reason worth knowing.

| At second (third run) | |
|---|---|
| 4 | the assistant starts |
| 32 to 33 | it writes two files |
| 37 | the page opens by itself: 2 functions, 1 to look at, no run on this code |
| 37 | repeating the call is turned on (set by the test: the dialog is for a person) |
| 42 | the call has run on the new code |
| 44 | the status bar says 2 to look at: `effect` was 4.375 and is None |
| 46 | the assistant ends, with a report that says the same |

What it showed that no test had:

- *The change was correct and the result was gone.* Every fourth row holds only treated ones, so there is nothing to compare with. The page had that in a table, as
  "other". It is a finding now (`result-empty`), and so is a call that went through before and stops now (`run-fails`).
- *An edit that was never run.* In the second run Codex edited a file again 0.7 seconds after the repeated call had ended. Review 14
  had made all writes around a run count as the run's own. They are looked at again now when the call has ended, twice in a row at most, so that a program that
  rewrites its own files does not go round for ever.
- *A yes that did nothing.* Whoever turns the repeated run on is looking at a change that has not been run. It runs now.
- *Two sentences that were not true.* "The report does not say so" was told of `TEST_EVERY = 4` though the report said "every fourth row", and of
  `analyze` though it named `effect_se`. Numbers in words are read now, a new name in a function stands for its change, and the sentence claims
  only what was looked at: nothing in the report *names* it.
- *Numbers that could have been confirmed.* "18 training rows and 6 test rows" stood unchecked beside a run that gave 18 and 6. They are looked up there. A value
  given by name that the run did not give is told (`report-value`), also when it is the one from before the change.
- *A step that did not run.* "No kept run shows analyze" was said though a run went through it. It names the step now: the one that works out the effect.
- *A loop counted once too often*: `for row in test` was run "7 times" over 6 rows.

**What the page says first.** Looking at the picture of that change as somebody who has ten seconds: the headline said "Nothing wrong was found
by reading. 2 places are worth a look", and the one thing that matters stood in the fourth row of a table. What a run showed is the first sentence now
("The same call has no value any more for `effect` (4.375 → None)"), on the page, in the tip of the status bar and in the text for an assistant. Working on it
showed something worse: had the run come to every changed step, the verdict would have been "Holds, and nothing speaks against it" over a
result that is gone. A result without a value, or a call that stops, now keeps a change at "Cannot tell" at best. Smaller things: "ran 1 times, now 0" is
"ran before (1×), not now", and the last line of the page no longer says "nothing was run" under a table of what runs gave.

The change is kept as an example: `tools/check.html?data=live`, with the task and the report as they were, and a picture in the README. In a first version the README said
that the assistant's report had been silent about the lost result. I read the report again: it says so plainly. The text was put right.

**At the end**: Python 916 tests (2 skipped), JS 258, acceptance 38 of 38, real VS Code 1.151.1 46 of 46, and a fourth run with Codex, 3 of 3: two files
written at second 32, the page open at 36, the call run on the new code at 41, the lost value in the status bar at 43 and first on the page. The package is built from this
code. Six files had been saved with other line ends than they have in Git, which made the whole of each look changed; they are back. 293 files
that Git would take were searched for private names and local paths: none. Nothing is committed or pushed.

## 2026-12-30, evening: the first change has two sides

The goal asked to go on. I took a commit of a real library as if an assistant had just made it, in a clone, and looked at the page as
its owner would. It said what had changed and had nothing to say about results: there was no kept run, and all it offered was to record one, which would
show something after the *next* change. The owner had asked for the real results of the code after every change, so this was the largest gap.

**What was built**: `flowreview_record.py --beside`, *Run it before and after…* on the page. One question, then the same call is made on the folder and on the
version before the change, laid out in the temporary folder.

| Decision | Why |
|---|---|
| A test of the project is the call, where nobody gave another | A library has no entry that could be started by itself. Its tests are calls somebody thought about, with their data |
| What a test *got from the project* is its result | A test gives nothing back |
| The tests are those of today on both sides | Here the test is the call, and a call has to be the same on both |
| Seeds are set, and the present code is run a second time | What differs from run to run is not the change's doing, and is said to be so |
| It never starts without a yes | It executes the project |

**What real projects showed**, each repaired:

- *A false "Holds", the worst thing this tool can say.* On a small metrics library I took out the two lines that treat equal scores together. The first test tried failed
  because of it. The tool passed it over, took the next one, which passed, and said "Holds, and nothing speaks against it". Every test that comes to the change is
  run on both versions now, and one that passed before and fails now is the one that is kept. The same page now says "does not hold", with the measure going from 0 to 0.167.
- *Its packages were not found.* They lie in `src` in a folder of the repository and were never installed. Reading had found them, running had not.
- *Its result was one line of text, cut off.* It was a dataclass with 25 numbers in it. Results with named parts are told part by part now. One number of NumPy was
  shown as "float64 array scalar", and a tensor could not be compared at all. NaN was not recognised as a lost value.
- *A test that fails on both sides for a reason of its own* (an old NumPy name) still shows the values it had got by then, and decides nothing.
- *The page did not hear of runs in a store outside the window's folders.* Found by the check in real VS Code.

- *Looking at a mock is calling it.* Tests use stand-ins that have every method one asks for and count the calls. The recorder no longer looks into them:
  it would have changed what the test then asserts. Found by thinking about the repair for tensors, before anybody met it.

**A mistake of mine outside this project.** A clone failed, so the `cd` into it failed too, and the `git remote remove origin` behind it on the same line ran in the
repository around the scratch folder, which is no part of this project. Its remote was gone; commits, branches and files were untouched. I found the address in
that repository's own records, told the owner, and put the remote and its tracking reference back after they said yes. Since then a failed `cd` ends the command and
every git command that writes names its repository.

**At the end of the evening**: Python 935 tests (2 skipped), JS 260, acceptance 38 of 38, real VS Code 1.151.1 46 of 46 (this time the clipboard
could be read back), the package built. Nothing is committed or pushed.

## 2026-12-30, night: the first use, with a real assistant

The goal asked to go on. No real assistant had changed code since one call could be made on both versions, so I rehearsed the first use: a copy of the demo with **no
kept run** and one ordinary test, Codex (GPT-6.3 Astra) on a task, the button pressed when it is done. Two tasks: a refactoring that must change nothing, and a
feature that must (`run_integration.py --live <codex> --first refactor|feature`).

Both rehearsals passed at the first try. Then I read what the page had shown, and both pages were poor:

| What the page did | Why | Now |
|---|---|---|
| After the refactoring every number was the same, and the page did not say so | The test writes into a `TemporaryDirectory`. Its name is random, so a function that gives a path back gave "something else each time" | Temporary files get the same names in every recorded test, in a folder of its own that is emptied before and after. What differs from run to run no longer hides that the rest is the same: it is named and not counted |
| After the feature the page showed the numbers of a toy test | Codex had written three tests of its own. They call the changed function themselves, so they were "nearest" and took all three places. The test that was there before, by which the effect goes from 4.375 to None, was not tried | Tests that were there before go first. One place is kept for a test that came with the change |

The second matters more than it looks. The owner's sentence for this tool is that rules hedge what is generated. A test the assistant wrote along with its change is
generated too, and it was written to pass. So the page says it where such a test is shown ("This test came with the change…"), and where passing tests are counted
("3 of the tests that passed were written or edited with the change").

Rehearsed again, with the checks made strict about it: after the refactoring the summary ends with "The same call gives the same as before the change"; after the feature
its first sentence is "The same call has no value any more for `got.effect` (4.375 → None)". That time Codex had also edited the earlier test, and the page said that too.
The picture of that page showed one more thing. Codex had made the earlier test expect `None`. On the version before the change it therefore fails, and the page said in red
"The run from before failed", as if the old code were broken. It says now that the test, as it is written now, passes on this code and not on the version before.

**A rule from my own mistake.** For the sentence about the same call I wrote a helper `_alike(result)` into `changecheck.py`. The file had an `_alike(a, b)` 1,300 lines
above. Python takes the last, so every change with a renamed function stopped the check. The quick tests passed; one test of the whole suite failed, 16 minutes
later. That is a mistake an assistant makes easily, and FlowReview itself had nothing to say about it: I tried it on the same case in small. It has now: the name was taken
(`look`), and a call that does not fit the new definition is `wrong`, where nothing that ran in between could have got the first.

Tried on real code before it stayed: 26,863 files of installed packages, 11 found, all of them real doubles, most of them tests that are never run. The trial also showed a
**false "wrong" of an older rule**: `with pytest.raises(TypeError): f(1, role=2)` was told as a call that does not fit. An assistant that adds such a test would
have got "does not hold" for it. Errors that a test waits for are left alone now. Over four large libraries (3,097 files) the rule about calls says nothing.

The lesson for the rehearsals: a check that asks whether something is on the page is not a check of whether the page says what matters.

**At the end of the night**: Python 952 tests (2 skipped), JS 260, acceptance 38 of 38, real VS Code 1.151.1 46 of 46, both rehearsals with Codex on the final code 3 of 3,
the package built. Nothing is committed or pushed.

**What the owner decided** (2026-12-30, 22:16, asked with two questions): "提交并推送 (Recommended)" and "帮我安装 (Recommended)". The package was installed into VS Code (every file
in it compared with the package: the same, but for the note VS Code adds to `package.json`). Before the push all 38 new or changed pictures were looked at, and the text of
every file searched for paths, addresses, keys and private names. What was said here about the owner's own folders was made neutral.

## 2026-12-30 to 31, late: real histories, for what it says wrongly

No new features until the owner has tried it: that is what I told them. The goal names their own projects as the place to test, so I replayed three of them: every commit as if
it were a change made just now, read from Git objects only. Nothing in those folders was written or run.

**What it said wrongly, and does not any more:**

| Said | Why it was false | Now |
|---|---|---|
| "`…` is new and nothing in the project uses it", 8 of 10 times | The functions are called by a name put together at run time, `globals()["prefix_" + kind]` | Where part of the name is written down it is a pattern; where not, all functions of that file are left alone |
| "`y` is read here, and on one way to this step nothing has set it", 4 of 4 | `got = None`, a loop that sets `y` and then `got`, `if not got: return`. After that `y` is set for sure | A question about one name can answer for another. Held against execution of random functions before it stayed |
| The same, for `if log: seen = []` and `if log: seen.append(v)` in a loop | The `append` was taken for the place that makes the list. Found when I counted the rule over installed libraries | Something that needs the name itself does not say where it was made |

**What came out of the counting itself.** My counting script did not end. I took it for slow and nearly gave it more time; the stack showed the search for a name going round in packages that
import everything from each other: every way through them was tried, up to twelve steps deep. That was in the product, not in my script. One file of an installed library kept the
quick check busy for minutes.

**One replay had a failure** the two before it did not have: Git could not list the files of a commit that it had listed twice. 60 more tries and then 8,665, twelve at a time, all went through. I do not know why it
happened. Reading is harmless to repeat, so it is asked once more, and if it fails again the error carries what Git said, which it had not.

**What it said rightly.** Four of 301 commits "do not hold". I looked at each in the repository: all four are true. A test committed without the module it tests, another without the function, a call with an
argument the function got only hours later, and an undefined name that is in that project to this day. That is what this tool is for, and it is the first time I have seen it on
history that nobody made for the purpose. The owner was told about the last one in the conversation; nothing in that project was touched.

**At the end of the night**: Python 959 tests (2 skipped), JS 260, acceptance 38 of 38, the package built, real VS Code 46 of 46.

That last number I had first left out, with the reason that no JavaScript had changed. Then I ran it after all, and 19 of 46 failed. The version that was pushed, run as a control from a copy,
had 2 failures, others; the new one from a copy the same 2. So it was not the change. The 2 were the check's own: on a fast disk the watcher of `stages.json` reloads the canvas before the
reload that folds the new card, and the check looked in between. It waits now, and the copy where it had failed twice has 46 of 46. The 19 came once and not again in the four runs of the new code after it: the
canvas had not heard of a file written seconds after the window opened. I do not know why; it is in the handoff as open. Nothing of this is committed, pushed or installed; that is the owner's to say.

**What the owner decided** (2026-12-31, morning, asked with two questions): "提交并推送 (Recommended)" and "帮我更新 (Recommended)".

## 2026-12-31, morning: why 19 checks had failed

I had written "I do not know why" and left it open. The harness named it as missing, and it was: a check that fails once and then passes has still said something.

**What the logs said.** VS Code keeps the logs of the windows a run opens. In the window that failed, the extension wrote no `analyze` after the file was changed, so it had never been told of the change, some 24 seconds
after the window opened. My guess in the handoff, "a few seconds, not watching yet", was too kind. In the logs of another window VS Code's file watcher had crashed (code 3221225477) and been started again. Why the event
did not come in the first window I cannot say; that the editor can miss one is enough.

**Why it matters.** The page would go on showing the verdict of the code before, and nobody would know. For a tool whose use is a quick check after every change that is the worst way to fail: quietly.
It is a repair and not a feature, so what I told the owner (nothing new before they have tried it) stands.

**What I did.** `src/sweep.js` looks at the time and size of the Python files in the open folders and tells what the editor did not. Decided on the way:

- *Looking, not a second watcher.* A second watcher would rest on the same mechanism.
- *The editor first.* A file written in the last three seconds is left alone, so that nothing is told twice.
- *No file is opened*, so what is only in the cloud stays there.
- *The cost bounds itself*: the wait is at least 50 times the length of a look. I first stopped at 20,000 entries. Then I measured four real folders (listing only): the largest has 22,833, so the one that needed it most would have been left out.
  A look at it takes 0.4 s (1.3 s the first time) and never held the extension for more than 12 ms. The limit is 200,000 now.

**Shown by:** seven new JavaScript tests, one of them the whole way with an editor that has gone deaf (changed, found, the page opens, the page follows the next change), and one new check in real VS Code, where the note of a file is set back as if nobody had told
of it. With the telling taken out, three of the tests fail. My first try at taking it out had not changed the file, and the tests "passed"; I noticed because the script had said so. The failure itself I could not make happen again.

**Now**: JS 267, real VS Code 47 of 47, the package built with the new file in it. Python (959) and acceptance (38) are from before; no Python has changed.

**What the owner decided** (2026-12-31, asked with three questions): "提交并推送 (Recommended)", "帮我更新 (Recommended)", and on the undefined name in their other project "先给我看改法": show the change first, touch nothing.

## 2026-12-31, afternoon: a rebase hid a wrong change

`src/sweep.js` was committed (`edb4930`), pushed and installed. For the owner's other project I tried the two-line change in a scratch copy, with made-up pictures through the whole path, and showed it to them; nothing there was touched.

While waiting for their trial I took two things from the list "not verified" in the handoff, no new features. One was "a rebase between two changes".

**What I found.** The person has seen the code. The assistant gives a function a second argument, forgets the caller, commits and rebases. The check: "HOLDS. Nothing changed." With a plain commit in place of the rebase it said
"DOES NOT HOLD", with the line. The same with `--amend`, and in the hook of an assistant, which stayed silent. Assistants do both all the time.

**Why.** A kept moment counted only while its commit was in the history of what is checked out, so that going to another branch does not pour out that branch. After a rebase the commit is not in the history either, and the check fell back
to the last commit, which by then held the change. A test of mine (`test_review14.py`) had even written this down as right. It was a decision about branches that nobody had thought through for commits that are written again.

**Now.** The moment keeps the name of its branch. On the same branch it counts, whatever became of the commit (half way through a rebase too, when Git has no branch checked out). What the rebase brought in is told with it, as after a merge.
On another branch the check still falls back, and now it says so (`since.left`), in the text and on the page: what is committed there is not told.

**Shown by** seven new tests of the moments and the hook, six of which I saw fail first (the seventh, the rebase that stops, came with the last part of the repair), and one of the page. The rebase was also tried by hand in a repository of its own before the repair.

**The other one**, `--beside` on a project that is installed in place, was right: it is refused, no run is kept as "before". It has a test now. The case showed a limit that stays: a package in a folder such as `lib/`, found only through the environment,
is not followed by the static analysis, so the run on the new code is not matched to the changed function, and the page says that no kept run shows it.

**Now**: Python 966 (2 skipped), JS 268, acceptance 38 of 38, real VS Code 47 of 47. In the full run one test failed, the new one about `--beside`: I had expected more of the page than it can know, and then written the verdict's name wrongly. It was corrected twice and its file run again by itself.

**What the owner decided** (2026-12-31, asked with two questions): "提交、推送并更新 (Recommended)", and for the undefined name in their other project "改，并补一个测试 (Recommended)".

## 2026-12-31, evening: what else passes in silence

The rebase was committed (`ec4a850`), pushed and installed, and the owner's other project got its two lines and a test (not committed there). One item of the list "not verified" had hidden a serious miss, so I asked the question
in general: in which ways can a wrong change arrive and the check says that all is well, or nothing? I made some twenty repositories, one for each way an assistant works (rename, delete, squash, stash, a branch of its own, a repository inside,
other encodings, notebooks, no Git), put the same wrong change into each, and read the verdicts. Most were right. These were not:

| Case | It said | Now |
|---|---|---|
| A module is deleted or renamed, and another file still imports it | that a file is gone; not where it is still imported | the line, `import-gone`: to look at, since a library of that name may be meant; "wrong" where it is imported by a dot or out of a package of the project. Never "holds" |
| A folder without Git, or one that holds several projects | nothing: the status bar was empty | "Change not checked", with what to do |
| Git refuses the folder, or is not there | "not in a Git repository", and the hook was silent | what Git said; the hook says "NOT CHECKED" |
| The assistant commits on a branch of its own | "Holds. Nothing changed.", with a sentence beside it since this afternoon | "Cannot tell", and the status bar says that commits were not looked at |
| A repository inside the folder, changed and not committed there | "Holds. Nothing changed." | it is named, with the advice to open it by itself |

**Left as they are, and written down:** a folder Git ignores; a clean submodule whose files change; a notebook that calls a function the old way.

**The new rule on real history**, before it stayed: the 301 commits of the three projects again, Git objects only. It never spoke, so there is no false notice, and no true one either: that it finds something is shown by the tests only.
One commit had 24 findings more than last time: it was the one whose replay had failed then.

**A mistake on the way**: I had the whole test run going when I saw that a notice "to look at" does not keep the verdict from being "holds". With every test green, the import of a vanished file would have been a green answer. I stopped the run, repaired that, and ran everything again.

**Now**: Python 978 (2 skipped), JS 270, acceptance 38 of 38, real VS Code 47 of 47, the package built.

**What the owner decided** (2026-12-31, asked with two questions): "提交、推送并更新 (Recommended)"; and whether they had tried the page: "还没试".

## 2026-12-31, night: the owner's trial, rehearsed

The rest was committed (`28c20d8`), pushed and installed. The owner has not tried the page. Before they do, I went through the steps I had given them myself, with the installed version, on a copy of one of their projects (its Python files as they are,
stand-ins of the same size for the data).

**What I found.** The verdict was right, with the eleven calls that do not fit any more and their lines. But it took 31 seconds, 17 when nothing had changed, and nothing on the screen said that it was working. I had told the owner "a few seconds". A
check that is to be quick, in the owner's own words, was not, on the very project they would try it on. I had only measured commits read from Git, where the folder is not read.

**Why, measured before anything was changed.** The largest part was one careless line: a file was read with a limit of 64 MB, and Python makes room for the limit first, 650 times, twice for each check. Then work done again and again: which functions each function
comes to, followed anew for 1,800 of them; the version before parsed as well, though nearly every file is the same; each parsed file walked by some eight rules.

| On that project | Before | Now |
|---|---|---|
| Nothing changed | 16 to 17 s | 4 s |
| A function takes another argument | 29 to 31 s | 9 s |
| A change inside a function | 20 s | 7 s |

That nothing else changed: the 301 commits of the three projects once more, by the program from before and by the one from after. Every answer is the same, letter for letter.

I tried one more thing, to keep what was read of files that are not committed: it saved nothing, because the time went into asking for the size and time of 9,000 data files, so it came out again.

**Files that are only in the cloud.** 453 Python files of the real project are only in OneDrive's cloud. A check would have opened each and so fetched it, after every change, unasked. They are left there now, and the check says how many it did not read and which.
Then I ran it on the real project, with an `open` that refuses such files and refuses to write: it was never asked for one, and there were 453 before and after.

**What that run showed besides.** Four things were called wrong. One was my mistake: the parameter of a function called `top` "is not defined", a quirk of Python's own `symtable`. It is repaired. The other three are true: two test files use a name that the
module does not have. It is in a copy of the module that OneDrive had put beside it, from another computer: the same fault was repaired on two machines in two ways, and the tests that are there belong to the other one. Nothing was touched; the owner is told.

On the real project, where the files are in OneDrive's folder, a check takes about 5 seconds with nothing changed and 10 with a change (made in memory, nothing written).

One more small thing in the spirit of the rest: `tools/run_tests.py` said PASS when its pattern matched no test at all. It says FAIL now.

**Now**: Python 990 (2 skipped), JS 271, acceptance 38 of 38, real VS Code 47 of 47 (the clipboard could not be looked at: the screen was locked), the package built.

**What the owner decided** (2026-12-31, asked with one question): "提交、推送并更新 (Recommended)".

**A mistake of mine in carrying it out**: the commit (`0a6e2ef`) took a stray file with it, `grep.exe.stackdump`, addresses in memory and names of system libraries. It was left by a crash of `grep`, and the crash had been my search for private names, whose silence
I had told the owner was "clean". The search was made again in another way, over the last five commits, with a line in it that must be found: nothing private. The file was taken out in a commit of its own.

**Then one more way the trial could go**: the project held against its last commit, with all that the owner's assistants have not committed (677 changed parts, 9,600 files). It took 53 seconds. Two places had most of it.
The name of every document that is not Python was searched in the text of each of 650 files; now it is searched only where the words of the name are found at all (`_in_the_code`). And what a function gives back was worked out anew each time it was asked.
It takes 31 seconds now. That is still long, but it is a rare question, and the status bar says that it is going on.

That the answers are the same: the 301 commits once more, letter for letter; and the new search against the plain one for 2,500 names. The page of that result (3.7 MB, 7,000 elements) is drawn in a quarter of a second, with the three true errors on top. Two tests more: Python 992, JS 271, acceptance 38 of 38, real VS Code 47 of 47.

**What the owner decided** (2026-12-31, asked with two questions): "提交、推送并更新 (Recommended)"; and whether they had tried the page: "还没试".

It was committed (`4c9fa9b`), pushed and installed.

## 2026-12-31, later that night: notebooks

The goal was put to me again (by the hook that repeats it; no word of the owner). I had said that nothing new is added before they have tried the page, and kept to it. But one thing on the list of what passes in silence is likely in a folder of research: a function takes
another argument, and a notebook still calls it the old way. The check said nothing, so "holds" could be wrong. That is a repair, not a feature.

**What it does now.** The Python of a notebook is put together cell by cell and held against the project before and after the change. Only what fitted before and does not now is told, with the cell, and a press on the page opens that cell. Without this the page would have opened the
notebook as a text of JSON. A new function that only a notebook uses is no longer called unused.

**What I decided.** It counts as wrong, not as something to look at, because the call fails as surely as one in a script. An old notebook nobody will run again is told of too; if that turns out to be a nuisance, the owner will say so. What happens inside an edited notebook is still not told.

**How it was tried.** Callers of real projects were rewritten as notebooks, one cell for each statement. Over 781 commits: nothing false, but nothing to find either, since no commit had left a broken caller in a file it did not touch. So functions were changed in memory, and what is told of files and of their notebooks compared: 96 and the same 96. In five real
notebooks every code cell could be read.

**A mistake of mine on the way**: a comparison of 301 commits said "no difference", and the same line said that it had compared 16. I had taken the wrong key. It was made again, with a count of what was compared and a letter changed on purpose: 301 commits, 55 million characters, no difference.

**What the owner decided** (2026-12-31, asked with one question): "提交、推送并更新 (Recommended)".

## 2026-12-31, late: a practice project, and what it showed

It was pushed (`7e5528a`) and installed. One thing I had told the owner was not exact: in the five real notebooks 56 of 64 pairs were told, not 58; the other 8 do not use the function at all, its name stands in a string or in a longer name. Nothing was missed.

What is still missing is the owner's own trial. To make it cheap I built a small project outside this repository, with three changes an "assistant" makes on a double click, and a page that says what to do. Before handing it over I went through it myself.

**The second change was the one that mattered.** The assistant says "I only tidied the code, the results stay the same" and has put the test rows into the mean. Reading cannot know. So the page said "cannot tell", which is right. Then both versions were run: 5.42 before, 4.05 now. And the verdict was "holds". The sentence had been recognised, but it was held against what reading
had found and not against the two runs, and the summary did not name the other result. This is the very thing the tool is for.

**What it does now.** Such a sentence is wrong when the same call gives something else, and the line has both values. To be sure of it: the sentence speaks of the whole change, the code gives the same when it is run twice, and the input is the same. Else it is a thing to look at; where nothing was run, the sentence is listed as not shown. The first lines of the page name a result that changed.
On the way I saw that the command line and the hook of an assistant did not look at kept runs at all, unless the flow was asked for, so an assistant could be told "holds" where the page said otherwise. They look now.

**A trap of Windows**: at first it was only "to look at", because the data file of the two runs differed. Git had written the version before with other line ends. What Git calls unchanged, and nobody has touched since the run, is the same input now.

I looked at 6,226 sentences of real commit messages for the wider wording: one more is recognised than before.

**Now**: Python 1010 (2 skipped), JS 272, acceptance 38 of 38, real VS Code 48 of 48. **What the owner decided** (2026-12-31, asked with one question): "提交、推送并更新 (Recommended)".

## 2026-12-31, later still: the practice walked through in a real window

It was pushed (`a8c8c58`) and installed. I had told the owner that one thing was not tried: the double click, the page that opens by itself, the buttons. So I tried it, in a VS Code of its own with the installed version and a copy of the practice project. The page comes 2 to 4 seconds after the double click, both versions have run 5 seconds after the yes, and the three verdicts are right.

It showed two things. **What was pasted for the second change was still there at the third** and was held against it. A task or a report is forgotten now when the change on the page is gone and no file of it is in the new one. **And the guide named Chinese buttons, while the owner's VS Code is in English**, so the page would have been too. The practice project asks for Chinese itself now, and the guide says what each of the three English dialogs wants.

**Now**: JS 273, real VS Code 48 of 48; no Python changed since the 1010. **What the owner decided** (2026-12-31, asked with one question): "提交、推送并更新 (Recommended)".

## 2026-12-31, last thing: what to build next, measured before it is proposed

The goal was put to me again (by the hook; no word of the owner). I had offered two ways on: the owner's own trial, or the vision, for which I would show a proposal first. The proposal needs no yes, so I worked on it. No code of the product was changed.

**I had meant to propose made-up inputs**: take the numbers out of the conditions and call both versions of a changed function with them. The count spoke against it. Of 300 real commits 291 are "cannot tell", 287 of them because nothing was seen to run. Only about 10 % of the changed functions are plain enough, and free of effects, to be called with made-up values. But 59 % are called by name in a test that is already there.

**So the proposal is**: run the tests that reach the change on both versions, note what each changed function was given and gave, and show for which inputs the answer is another one. The tests can pass and this can still speak: that is the gap between "executed" and "judged".

**Tried with a throw-away script** on the eight latest commits of this repository that have a version before them. Two could not be tried, since the tests written with the change do not load on the old version. In the other six: 115 changed functions, 94 called, 78 with an input both versions got, 72 the same throughout, 6 different. I read all six. Four are true changes, in tests that pass. Two are false and come from the script: it compared objects only to a depth.

**Then on projects that are not this one.** I had told the owner that this was not known, and it needed no decision of theirs: they said that the projects of the folder can be tested. One of the three has no Python tests, so the proposal gives it nothing. Of the two others the twelve newest commits in which a test names a changed function were laid out in the scratch folder and run there.

**What kept it safe.** The environment was emptied (no keys), the home and storage folders were put inside the copy, and a guard refused the network, other programs, and every write or delete outside the copy. The guard was tried first on a test that does all of this on purpose, and that showed a hole: SQLite could write outside, by a mistake in one of my patterns. It was closed before anything of the owner's ran. The originals are as they were.

**What came of it**, this repository included: 30 commits, 256 changed functions, 203 called, 165 comparable, 27 with another answer. I read all 27: 22 true, 5 false. The false ones: an object compared only to a depth, a commit hash my script had blanked, an open database whose content is not looked at, a duration, and a parameter that is new. In both private projects every difference lay in a test that passes.

**The design is written as a draft**, so that one yes of the owner is enough: `docs/superpowers/specs/2026-12-31-same-inputs-both-versions-design.md`. Writing it, I thought of three changes the trial would miss, and tried them on a project of ten lines. All three are missed: a changed default is taken for another input, a function that reads a changed value of its module is not looked at, and a function that changes the list it is given was called "the same". They are the first tests of the design.

**What I did not do**: build it. The hook repeats the goal; it does not choose between the ways I put to the owner. It waits for their yes.

**What the owner decided** (2027-01-01, asked with two questions): "做这个功能 (Recommended)"; the documents: "提交并推送 (Recommended)".

## 2027-01-01: the same inputs, given to both versions

Built after the owner's yes, from the design as it stood. The button is the one that was there, *Run its tests…*. While the tests run, the calls of each changed function are noted; the same tests then run on the version before, and for the same input the two answers are set side by side. The page, the command line and the finding list say for which inputs the answer is another one.

**The first build was nearly blind, and every test passed.** I had planned to plant faults in tested functions and count how many are told, with a second instrument beside it: the script of the first trial, written before. It saw differences where the new part said "never given the same". The reason: this project writes the time into its records, so no input was ever the same to the letter. Values were also cut off where they are long. Now the time of the run is written as the time of the run, and a long value has a digest to its end. Of 1,236 calls of the same code run twice, 1,236 were then recognised.

**Ids and durations** came next, from the real commits. An id is not recognised by how it looks. The same code is run twice, and what moves each time, on both versions, is taken for what it is.

**Then Codex was asked to break it** (GPT-6.3 Astra, in a clean copy without private names). It wrote 93 small projects and reproduced 61 defects: 20 differences that were none, 26 times "the same" without a reason, 13 tests that ran otherwise because they were watched, 2 crashes. This was worth more than all my own tests. The describing half was written anew for it. What I took from it as a rule: nothing of the project is asked anything while its values are described, not even whether two types are equal.
Three things I left as they are: a member of an enum is the same by its name; `Decimal("1.0")` and `Decimal("1.00")` are written differently; handing over a function's own default counts as leaving it at the default.

**One more that the cases of the review showed, when they all ran together**: a function that was called was told as "no test calls it". Two files had the same function at the same line, and to Python two such pieces of code are equal. They are told apart by identity now.

**Then Codex looked at the repair**, as a stranger, with 177 new projects: 46 behaved as they should. In 46 others a report that said "the results stay the same" was called wrong although it was right. Each had another cause: two ids that changed places, a call that came once more, 1 that became 1.0 behind the hundredth item, a module named in the sentence and a method of a class that changed. I drew two conclusions.

- **Repairing one cause after the other is not enough.** What may speak against a report is now a question of its own, and a strict one: the very same input, one answer before and one now, each seen twice, both values seen, in the test's own thread. Everything else that differs is a thing to look at. So the next weakness, which will come, costs a look and no false accusation.
- **Where to stop.** What a project can really meet is repaired. Not repaired, and written down in the reference: whether a list that comes back is the same one or a copy, a class that the function itself changes, the memory layout of an array, a function that `exec` makes under the name of another file.

**What I found on the way, and nobody had asked about**: the version before the change lies in the temporary folder, and on the owner's machine that folder lies in a repository, because the home folder is one. A test that runs a Git command there would have found it, and a `git add` in a test would have written into it. Git is now told not to look above the copy. The single call on both versions (*Run it before and after…*, in use since 2026-12-30) had the same hole. No test had done it: what that repository has staged and its history are older than this project.

**The real commits once more, and a fault of my own.** One function of a real project holds 3 MB of records in three ways, and my limit for one value was too low since the repair: 23 of its 35 calls could not be compared. I raised the limit. That made it worse elsewhere, and only the repetition of all commits showed it: this one function now took the 90 seconds that all of them share, and another one, with a true difference, was called "the same" from 9 of its 194 calls. One function may use 30 of the 90 seconds now. The page had said that calls were missing, but the word beside it was "the same". The next repetition showed what the share did: each run stopped where its time was over, each at other calls, and nothing had a counterpart any more. The later runs note the calls the first one noted now. Three repetitions of 32 commits for one limit; no test of mine would have shown either.

**A mistake of reading**: I took a file of results from two hours before for the new one, and looked for a fault in a test that had been repaired long since. It cost half an hour. An old result has to be deleted before its run is repeated.

**The numbers at the end.** 24 real commits of two private projects, run in clones: 145 changed functions, 111 called by the tests, 53 answer as before, 20 otherwise (all read, all true), 38 could not be compared. Of the 21 differences the first trial had there, 14 are told, 5 are "cannot be compared", 2 are not told. Of 60 planted faults 33 are told, 8 of these where every test passes, and all 28 that a second instrument saw. One proof of the design is not met: the practice project's second change is not told, because no test there reaches it.
Python 1076 tests (2 skipped), JS 274, acceptance 38 of 38, real VS Code 48 of 48.

**A difference that was none, found by reading.** I read every difference the repetitions told, and one was false: a function of this project that runs Git. What it is given has an id in it, such calls were paired by their number in the test, and the new version makes one call more before. So a call from before an edit stood beside one from after it. They are paired by their place among the calls that are alike now, and where there is one more or one less of these, another answer is "not compared".

**Two at once.** At the very end I ran one test file on two versions of Python at the same moment, only to save time, and six tests failed. The single call on both versions (in use since 2026-12-30) gives the temporary files of a test fixed names, so that both sides have the same, in one fixed folder for all projects. Whoever began second emptied it under the first. Two windows, or two assistants at work, would have done that. Each project has a folder of its own now. Two runs of one and the same project at one moment still share it.

**What the owner decided** (2027-01-01, asked with one question, after the result and what it does not do had been shown): "提交、推送并更新 (Recommended)".

**Two guesses I had written down as probable, and then tried**: that one difference lies beyond the calls that are noted (wrong: the list of countries it needs is loaded in another test on the version before, and calls are paired within one test), and that two planted faults are missed for a weakness of the comparison (wrong: in one the tests go through the command line, which is not followed; in the other the input is so large that the durations in it are part of a digest).

**After the push: the same button with every test, as the owner will press it.** My trials had run at most 12 test files for each commit. Five commits with all of theirs (42 to 108 files) took 2 to 7 minutes each and lost nothing.

**What I found there is worse than slowness**: a change whose tests had been failing for long was told as "does not hold". A failure is held against the version before the change, and is no fault of the change when it was the same there. "The same" meant the same words, and pytest writes the folder it made for the run into them, `pytest-0` the first time and `pytest-1` the second. So no failure that names such a folder was ever the same. In the trial of 32 real commits 5 were "does not hold", and all 5 were this. I had looked at these results before and only asked whether the differences told were true, not whether the verdict was.

Two repairs, because there were two mistakes:
- What is made for one run is taken out of the words before they are cut to length and compared.
- A test that failed before and fails in another way now is not `wrong` any more. It proves nothing against the change. It does not speak for it either: my first version said "holds" there, which the tests showed at once. Now it is "cannot tell", with what the test said then and what it says now.

**And a second way to the same false word**, found by asking how the two sides are run. On this code all test files run together; on the version before only those with a failure. So a test that fails only because another file left something behind passes there, and was told as "passed before the change". An example of eight lines did it. The same goes for a test that fails now and then, and for one that is disturbed because its calls are noted, which is done on this code only. What looks like a fault of the change is now run once more on this code, in the way it was run on the version before. If it passes there, it settles nothing, and the page says so. What this costs: one more run of the files with a failure, and a change that really breaks a test only together with another file is now "cannot tell" instead of "does not hold".

**A hole in the hiding of passwords**, seen in passing: the message of a failing test can have the whole environment in it, and a text that is cut off within a value has no closing quote, by which the value was recognised. It is hidden up to the end of the text now (`veil.py`).

**The 32 commits again with the finished code**: no "does not hold", no error, and one further difference, which I read: true. Python 1085 tests (2 skipped), JS without a failure, acceptance 38 of 38, real VS Code 48 of 48.

**What the owner decided** (2027-01-01, asked with one question, after the fault, the repair and its cost had been shown): "提交、推送并更新 (Recommended)".

**After that push: every one of the 32 commits had ended as "cannot tell".** A word that is always the same says nothing, so I looked for the reasons, with every test and not only 12 files. Most of it was my own trial: the Python I ran it with does not have the libraries of these projects, so tests could not start. What was left had two things in it that can be repaired.

- **The first line did not say how far it reaches.** One step that nobody executed and a hundred read the same. It says "41 of 47 changed steps were seen to run" now, and where all of them ran, that this is so and that something else is open.
- **Files that are not Python led to no test.** I had first thought that documents were counted without need. That was wrong, they were not, but following it I tried a small case: an edit of `config.json` and of a web page that breaks two tests. The check said "no test reaches what changed" and did not even offer the button. Whoever lets an assistant work on a web page or a configuration meets this on the first day. Code that has the name of a changed file in a string is now treated as if it had changed, so the tests that come to it are found by what was there already. In one real project 21 of the last 60 commits have more tests now, 13 of them had none.

And one more on the way: a change of `requirements.txt` alone, numpy 1.26 to 2.1, was "the same program: only words, layout or names changed". It ends in `.txt`, and that made it a document.

What I did not build: a check that starts by itself when only such a file changed. The editor tells of every file that is written, logs and results too, and what a check after each of them costs has to be thought about first.

Python 1094 tests (2 skipped), JS 275, acceptance 38 of 38, real VS Code 48 of 48. The new test file also on Python 3.9 and 3.12.

**What the owner decided** (2027-01-01, two questions, after the results had been shown): committing, pushing and installing: "提交、推送并更新 (Recommended)"; whether a change of files that are not Python alone should start the check by itself: "只管代码提到的文件 (Recommended)" (only the files that code names).
