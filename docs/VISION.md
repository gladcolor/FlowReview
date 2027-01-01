# Where this is going: an IDE for behaviour

Flow Review started as a way to read an algorithm as a graph. This note says
what it is meant to become, why, how far it has got, and what is missing. It
is a position, written down so that it can be argued with.

## The work is moving

When an AI agent writes the code, the person's work is no longer typing it,
and soon not reading it line by line either. What stays with the person is
what an agent cannot be trusted with on its own:

- knowing what the software does, well enough to be answerable for it;
- deciding what it should do instead;
- judging whether a change did that, and nothing else;
- keeping what was decided, so that the next person or the next agent starts
  from it.

A text editor with a chat panel serves the part that is going away. It shows
code, which the person reads less and less, and a conversation, which is gone
when the session ends. The thing the person is responsible for, how the
software behaves, has no place of its own in it.

So the object on the screen should be **behaviour**: what the software does,
at whatever scale the question is asked, with what it rests on. Code is the
evidence under it, one click away, not the thing to work on.

## Five things a person does, and what each needs

| The person | Needs | Here |
|---|---|---|
| **Sees** what the software does | The whole at a glance, any part on demand, in words before code | Project page and project graph; levels and stages; captions and "Read: behavior"; bundled data flow |
| **Says** what it should do instead | A place to say it that is tied to the behaviour, not to a line number, a way to say what must always hold, and a way to say what will count as done | "Change this step": a request kept on the step, with what will settle it (a run to set the change against, scenarios, rules, checks). A rule: how a step must compare between two calls, stated under a comparison of two runs |
| **Hands** the work to an agent | The agent given exactly what the request is about, what must not break and what the person will look at | A task built from the model: the step, its code, what flows in and out, what a person settled around it, the rules of the flow with how each stands, what will settle the request, and the commands that run the rules and make the run |
| **Checks** what came of it | Not the agent's word: what changed in behaviour, and what a run shows | The request's state, read off the graph; baseline differences; "implementation changed, behaviour not yet verified"; what the person said would settle it, item by item; a run recorded from the canvas, called as the one from before; run comparison; what the change did to the values |
| **Settles** it | Decisions that stay, with who made them and on what basis, and that hold against the next change | Review records with the person's confirmation, the baseline, checks, rules and scenarios to run again, the store in the project |

Everything in the right-hand column exists and is tested. How well it serves
is for use to show.

## The way in: a change that is already there

Most generated code does not start here. An assistant was asked in a
terminal or a chat, it worked, and it says it is done. What the person has
then is a changed folder and a report, both written by the same author.

So the first thing this tool does is a **quick check by rules**, against that
author. It starts from the change in Git, whoever made it, and needs no
request, no graph and no run. It says what must fail, which places go wrong
without a word, what reading cannot tell, and which claims and numbers of the
report are not borne out. It takes seconds, costs no tokens, gives the same
answer twice, and cannot be talked into anything. A model reviewing a model
shares its blind spots; a rule has others.

It does not wait to be asked. When something other than the person's own
saving changes the code, the check is made and its page opens beside what they are
doing. The page answers the four questions a person has about work they did not do:
what does it do now (the changed functions, step by step), what steers it (defaults,
constants, thresholds, before and now), what does it really give (a run before and
one after, side by side), and does everything still flow where it should. All of
that is read off the code and the runs. A model may put a step in words, where the
source has none, and there the rules turn around and check the model: a sentence
that names what the code does not have is refused.

What the person has seen is theirs to say, with one press. From then on only
what is new is shown. That is the unit of this way of working: not the commit,
not the file, but what changed since I last looked.

It has one of three answers: *does not hold*, *cannot tell*, *holds*. The
second is the usual one, and the honest one: whether a change does what was
wanted is not in the text. Everything below is what turns "cannot tell" into
an answer: a run, a rule, a check, a person who looks at the step.

## What a change looks like

1. On the canvas a reviewer selects the step that fits a median and writes
   under "Change this step": *Fit the median on the training rows only.* They
   have not opened a source file. Under the words the request already names
   what will settle it: the run recorded a moment ago, to set the change
   against, and the rule of the flow. They leave it.
2. "Ask and hand to an assistant" builds the task and shows the command.
   After a yes, Claude Code or Codex starts in a terminal, in the project,
   with leave to edit it. Flow Review itself still edits nothing.
3. The assistant changes the source, has the flow read again and reports
   through the same command line the canvas uses.
4. The request now reads **changed, not yet verified**: the step differs from
   what it was when the change was asked for. What it read then and what it
   reads now are both there, and so is every other step that differs from
   the graph the change was asked on ("nothing else differs" is the line to
   look for). The assistant's report is shown as its account.
5. The request lists what was said would settle it, and what of it is
   there: the step changed, the run from before is on record, the run after
   it is not, the rule has not been run on this code. "Record it" runs the
   entry under the recorder, in a terminal, after asking, called as the run
   from before was: this is the one place where the tool has the code
   executed, and it says so. (The assistant was told the same command and
   may have made the run already.) The request then reads **changed and
   observed**, with what the change did to the values between the two runs;
   when the rule has been run and holds, *all of it is there*. The reviewer
   looks and accepts, or asks again. The assistant leaves that to them.
6. "Accept and keep as a check" keeps what the run observed for the step,
   with the call that produced it. Run again after any later change, by a
   person or an agent, it says whether the step still does what was accepted:
   same, differs, not reached, or the run failed.

Steps 1 to 4 were run for real with Codex, twice: on a copy of the demo (one
line changed, nothing else, 66 seconds;
`examples/imputation-demo/change-loop/REPORT.md`) and on a copy of a private
research project of 17 files and 1,600 steps, where the request was about a
default that contradicted a comment (one token changed; the request rightly
read "changed nearby", because the step asked about stayed as it was and the
function's signature changed). Steps 5 and 6 are run by the tests on the
demo, where the check then catches the mistake when it is put back. A third
time three requests went to Codex as one task
(`examples/imputation-demo/change-loop/THREE.md`): one pass, 86 seconds, and
after one more run each request said which of the steps that had moved
were its own and which another request's change accounted for. The first
try of that left a folder of scratch output in the project, which nothing
showed; the request now lists what differs on disk beside the steps.

![A request that was handed on, came back changed and was seen in a run](screenshots/preview-change-loop.png)

## Saying what must hold

A check remembers what one step produced for one call. That catches a later
change, and it cannot tell a right change from a wrong one, because it does
not know what was meant. What a person means is usually a relation: *rows
held out for testing never change what is fitted.* No single run can show
that. Two can.

So a reviewer runs the flow twice, with the data as it is and with other
values in the held-out rows only, sets the two runs side by side, and on the
step that fits the medians says: *between these two calls, this step must
record the same.* That is a **rule**. It is kept with both calls, and running
it makes both calls again on the code as it is and compares the step between
them.

On the version of the demo that lets the test rows into the fit the rule
fails the moment it is stated (the median of `response` is 21.0 in one call
and 18.4 in the other). A rule that fails is a requirement: the canvas turns
it into a change request on the step, the task for the assistant names the
rule and the command that runs it, and after the change the rule holds. It
stays, and the next change, by a person or an agent, is held to it.

![A rule that does not hold, on the step it is about, beside the comparison of its two runs](screenshots/preview-rule.png)

A rule that holds is evidence about those two calls and no others. It is
still the first thing here that states intent in a form that can be run.

## A run worth keeping

Everything above rests on runs, and on a real project one useful run is the
expensive part: the right call, the folder to start in, the data that takes
the program down the branch in question. Once a person has it, it should
not have to be found again. So a run can be kept as a **scenario**: a name,
the call, the folder, what is known of the inputs, and the steps the run
is kept to reach. "Run" repeats the saved call on the current source.
For each step the answer is reached, not reached or not known.

A scenario keeps two things apart that are easily taken for one. Whether it
*can* be run as it was is read off the files without running anything.
The person can allow a change to a watched input. A missing required
file prevents the run. What the last run *reached* counts for the program
as it is only until the next analysis or the evidence of code loaded
during the run shows otherwise. A change to the data can prevent the
next run while the last result still stands.

And it says only what its record shows. A kept step is a statement, not
only a place in the code: when the statement there is another one than was
kept, the answer is "not known". Where the trace can tell, the row says
whether the run reached the statement there now. The person who can tell
an edit from a replacement can say "It is this step" or "Forget this
step". The agent that edited the very step a scenario is kept for is
told to expect that question and to leave it to the person.
The rule came out of a review of the first version by nine agents,
which found thirty-three ways
in which a scenario had said more than it knew; a second model then
verified the fixes and found sixteen more.

![A scenario whose kept step was edited: a question mark, and the question put to the person](screenshots/preview-scenario-step.png)

Reaching a step says nothing about whether it did the right thing. A
check compares what was accepted for one call. A rule tests what a
person said should hold between two calls. Neither proves correctness.

A request can ask for the same change to work in several situations.
Each scenario has its own item and its own run. All must hold for the
plan to settle. The person still sees one comparison of values. They
can choose the run from before. Otherwise the first suitable last run
in the order chosen supplies it when the plan is saved. If none fits,
there is no comparison. A scenario with the same call and starting
folder can supply the run after the change too. A different comparison
needs a separate run. The task and the canvas say which run supplies
each item.

A scenario belongs to the entry. Forgetting a step or removing a
scenario changes every plan that names it. The person sees the number
of open requests before deciding. Answering “It is this step” can
settle an item from the same run. A later edit can reopen it.

A person can accept with evidence outstanding. They see the gaps and
the request keeps them with that decision. A stored result can still
count after its run file is lost. The reader sees that the run can no
longer be opened.

![Two scenarios in the Runs tab: one run again on the code as it is, one not run since the change](screenshots/preview-scenario.png)

## What it holds to

- **Behaviour first, code as evidence.** A step shows what it does when
  anything says so, and its code under that. Where the source is silent, an
  assistant may say it, marked as its inference.
- **Four kinds of basis, kept apart.** What the source says, what a run
  showed, what an AI inferred, what a person confirmed. They never merge.
- **Evidence says what it covers.** "Same" is said only where the record
  supports it over every execution of a step; where it does not, the answer
  is "not enough was recorded to say", with the gap named. A step the
  run may only have tested cannot be called missed. If the source moves
  during a check, rule or scenario, the comparison stands as history
  and the recorder warns and exits with 5 where it would have returned 0.
- **An agent's report is an account, not a result.** Whether a request is met
  is read off the graph and the runs.
- **Only a person confirms, accepts or withdraws.** The command line
  requires `--human` and takes the caller's word for it.
- **One model for people and agents.** The canvas and an assistant read and
  write through the same commands, and point at the same steps with the same
  references.
- **Analysis only reads the project.** Review records go in the store.
  An export and the recorder's `--out` write where asked. A recorded
  program does its own writes. An assistant can edit when asked.
- **The same thing at every scale.** Project, entry, stage, step: each opens
  into the next, and each carries the same marks.
- **The memory is in the project.** Requests, decisions, captions and stages
  are files beside the code. A new session, of a person or an agent, starts
  from them.

## What is missing

Said plainly, because a position is only useful with its gaps:

- **"Executed" is not "judged".** When a person asks, the tests that reach a
  change are run, and each changed step that none of them executed is named.
  A step that was executed may still be wrong: whether a test looks at what
  the step produced is not known. The inputs of the tests are given to both
  versions, so a changed function that answers otherwise is told of even
  where every test passes; whether the new answer is the right one is the
  person's to say. Where no test comes, nothing is compared. What a test starts
  as a program of its own is not followed, so a project tested through its
  command line is mostly *not seen*.
- **It knows what was asked for only by its names.** The words of the task are
  not in Git; a person pastes them. What the task says of functions, files and
  values is looked up, "do not change" first of all. A change that does
  something other than what was asked, cleanly and in the right function, is
  not found.
- **Python only.** The model does not depend on the language; the analyzer
  does. Files in other languages are listed by the quick check as not judged.
- **A run is of the whole entry.** It is started from the canvas with the
  arguments the person gives. When a run ends without reaching the step a
  request is about, the request says so and shows the conditions the step
  runs under; choosing input that meets them is still the person's work.
  Once found, such a run can be kept as a scenario and made again; nothing
  finds the first one.
- **A scenario keeps no copy of the inputs.** It can know a named input
  outside the project. What it gathers for itself covers project files
  and folder activity the recorder heard, up to its recording limits.
  Large inputs may be checked by size. A scenario can read "ready" while
  a file used by a native library or another process has changed. It
  does not reproduce the interpreter, packages or environment.
- **One assistant at a time.** Several requests can go to one assistant as
  one task, and each then says which changed steps and moved values are its
  own, read off the graph. Two requests about the same step cannot be told
  apart that way, and nothing coordinates two assistants working at once.
- **A check compares, it does not judge.** It says whether a step produces
  what it produced when its behaviour was accepted, for the one recorded
  call. It cannot say that a different value is also right, and it re-runs
  the whole entry to look at one step.
- **A rule is about two calls a person chose.** Nothing proposes the calls
  that would test a statement, and nothing searches for a call that breaks
  it. The two calls must differ in their arguments: two runs that differ
  only in the content of a file they read cannot be made again, so no rule
  can be stated on them. Running a rule runs the whole entry twice, each
  time in the folder kept with that call. A check likewise keeps its
  folder. The program can write on every run.
- **What a change amounts to is said for one call.** *Show on the graph*
  marks every step that differs from the graph a request was made on, and
  the request lists what that did to the values between a run before and a
  run after: which steps recorded something else, and whether the graph
  leads there from the change. Both runs must be on record, so a run has to
  be made before the change is asked for; and a step is called *not
  explained* on the strength of data flow by variable name inside one
  function, which misses what travels through objects, files and globals.
  It is where to look, not a verdict. What a run read and wrote on disk is
  listed, and what differs on disk since a request was handed on; neither
  is tied to the step that did it, and only what Python itself opened is
  heard.
- **What settles a request is only what the person named.** A request now
  can name a run from before, scenarios, rules and checks.
  Nothing proposes what else would be worth looking at: another call that
  reaches the branch the change added, a rule that the request implies and
  nobody stated. And "called the same way" is the same arguments and the
  same files as far as the recorder heard them read: what native code
  opened, what another process did, the environment, the clock and chance
  are not in it.
- **"A person did this" is a convention.** The command line takes a flag
  that says so and cannot check it. It keeps an honest assistant from
  confirming its own work by mistake; it does not stop a program that means
  to, and nothing in a store proves that a person was there.
- **The graph does not see everything a file does.** A name bound at module
  level and used in a function, a value changed through an object: an edit
  there leaves the graph as it was. So a check or a rule that passed is
  called stale as soon as a file of its flow reads differently, changed
  graph or not, which is safe and asks for one more run than a sharper
  analysis would.
- **Entries are functions and scripts.** Web routes, notebook cells and
  scheduled jobs are not recognised as ways in.
- **One assistant, and no person at the terminal.** Codex did the work when
  run non-interactively. Typed into a terminal of VS Code as the extension
  types it, Codex starts and then asks the person for access to the folder,
  the first time it meets one; that is the person's to answer and was left
  unanswered, so the interactive session itself has not been seen to the
  end. The recorder and a check, typed the same way, ran to the end.
  Claude Code was not run: starting it with leave to edit would mean
  approving its permissions on the owner's behalf.
- **Tried on little.** Six private projects of up to 119 files were analysed
  without failure. On one of them an assistant captioned 160 steps and
  carried out one change request (on a copy). Nobody has yet done a week's
  work in it.

## Built by two models and a person

On 2026-12-12 a second model joined the work, and from then this was built
the way it says software will be built. The owner said what it should
become. Claude (Anthropic) wrote most of it.
GPT-6.3 Astra (OpenAI), run through the Codex command line on a copy of the
repository, was asked to read it as a stranger: first for where it falls
short of its own position, then for defects, each with a failing test. It
found that the evidence was weaker than the words on the canvas: a step in
a loop was compared by its first execution only, so a check could pass on a
changed value; a changed import did not show as a change; a failed run
counted as having observed a step; two different values could share a
digest. Those are fixed, each with the test that showed it. It then built
two things on its own copy, which were taken over as patches: evidence over
every execution of a step, and rules.

Asked once more, to read what the two had built together, it brought
twenty-five findings and a failing test with each. Most were the same kind
again, one level down: a rule could pass because the output it was about had
disappeared; two sequences with a gap in each were called different on no
value at all; a table's digest did not hold its column names; a check could
be kept of a run nobody had looked at; a rule made again with other input on
purpose was taken for the run that shows what a change did. All are fixed,
and the canvas now marks a check or a rule as holding only on a result of
the program as it is. The gaps it named that are not closed are in the list
above.

Its proposal for what to build next was that a request should say what will
settle it. Claude built that, and the second model was given it to read for
where it promises more than it holds. It came back with forty-three failing
tests. The plan could be settled by a record nobody had seen being made, by
a run of another entry, by a run that had read other data; the run from
before could be replaced under its own id by the run after; and the
recorder, asked to make a call again, could run bytecode of the file as it
was before the edit and write the new text's name on the result. Forty-one
of the tests pass as it wrote them. One had a fixture that failed for
another reason than the finding it was about, and one asked for a refusal
that was argued and not taken: both say so where they stand.

Its next proposal was the scenario, because on a real project the weakest
link is getting one trustworthy, repeatable run at all. This time the two
models worked at the same time, each on a half, to a contract written
beforehand: the second model built the model, the recorder and the command
line on its copy, with twenty-four tests; Claude built the extension host
and the canvas against the same contract in the working tree. The halves
met without a change to the contract. Reading the other half still found
two things its tests did not: an input that names a word and not a file
made a scenario read "missing" for ever, and a large input file was read
in full every time the canvas asked. And the first run of the two halves
together failed on Claude's side: a check that looked at the canvas before
it had read the flow again.

What that showed about the work itself: the second model was most useful
where it did not share the first one's assumptions, a claim was settled by a
test that fails and then passes and never by either model's say-so, and the
person's part was direction and the decisions that are theirs (what to
publish, what to install, what to accept).
