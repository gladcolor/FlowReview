# The same inputs, given to both versions

Status: **the owner said yes on 2027-01-01** ("做这个功能"), to this draft as it stands. **Built the same day**; how it came out is in
`docs/HANDOFF.md`, "The same inputs, before and now". What became otherwise than it stands here:

- **What may speak against a report is stricter.** "The difference is steady" was not enough: in 46 small projects a second model made
  a true report was called wrong. Now the input has to be the very same, the answer one before and one now in two runs of each, and both seen.
- **Ids, durations and the time of the run** are recognised by being seen to move between two runs of the same code, not by how they look.
  The design did not see that without this hardly any call of a project that writes the time into its records could be paired.
- **Git in the copy** of the version before finds no repository the temporary folder happens to lie in.
- **Proof 4 is not met.** The practice project's second change is not told by this: no test there reaches the changed functions. The part
  that is given inputs by tests has nothing to say where there are none.

## Why

Flow Review is a quick check by rules, against generated code and generated
reports. On 300 real commits it said "cannot tell" 291 times, 287 of them
because nothing was seen to run. Running the tests helps only so far: a line
that ran is not a line that was judged, and tests pass over changes they do not
look at.

The tests know something else, though: inputs somebody thought of. Give those
to the function as it was and as it is, and the change can be told as behaviour:
*for this input it was that, now it is this.* No model is asked.

## What the person sees

On the page of a change, under the verdict, after one press and the question
that every run of the project's code is preceded by (made-up values):

```
The same inputs, before and now                    3 of 5 functions compared

check_dates            14 inputs, 3 with another answer
    given    start = 2024-07-26, window = 1 to 15 July
    before   good: covers your window
    now      poor: starts after your window          tests/test_dates.py::test_exact
    2 more
load_table             22 inputs, all the same
fit_model              no test comes to it
merge                  could not be compared: it is given an open database
```

Functions with another answer come first, and of these the innermost: where
`search` differs only because it calls `check_dates`, it says so.

## Goals

1. Say for which inputs a changed function answers otherwise, though every test
   passes.
2. Hold a report against it: "the results stay the same" is wrong when they do not.
3. Say plainly what was not compared, and why.

Not goals: inputs made up by the tool (may come later, on top of this); running by
itself after every change; languages other than Python; saying whether the new
answer is *right*. That is the person's to say.

What would make it a failure: a "different" that is not one. Each costs more
trust than a miss.

## Approaches

| | For | Against |
|---|---|---|
| **A. Inputs from the tests** (recommended) | Real inputs, of any type, without storing or rebuilding objects; 59 % of changed functions are named in a test (an upper bound) | Nothing where there are no tests; takes minutes |
| B. Inputs made up from the conditions of the code | Finds what nobody thought of | Safe and simple for about 10 % of changed functions |
| C. A model holds the change against what was asked | Closest to the intent | A model judging a model shares its blind spots; not the purpose of this tool |

## How it works

1. **Which functions.** Those the check calls changed and that have a version
   before, under their old name where they were renamed; and the functions that read a module
   value that changed (`_Check._readers`), though their own text is the same.
2. **Which tests.** `tested.files_of(…, "reach")`, as *Run its tests…* takes them.
3. **Both versions.** The code as it is runs in place; the version before is
   laid out in the temporary folder (`versions.lay_out`). The tests are today's on
   both sides. A test file that does not load there runs as it was then.
4. **What is noted**, in `testrun.py`, for each call of these functions: the test, the
   arguments on entry, what came back or which error was raised, and the
   arguments again on leaving. From Python 3.12 on `sys.monitoring` is asked about these
   code objects only; before, the trace function that is there already.
5. **Once more.** Test files in which something differs run a second time on both
   sides. What does not give the same twice is *unsteady* and not told as a difference.
6. **Kept** in the store's cache beside `tested.json`, with the digest of the code on
   both sides. After any edit it is stale and says nothing.

## What counts as the same input

Calls are paired within one test. Two inputs are the same when every argument is:

- equal by value, compared to the end;
- or **left at its default on both sides, even when the default changed**. A
  changed default is the plainest change of behaviour there is;
- a parameter the other version does not have counts only as left at its
  default. Given another value, it is another input;
- an object is the same when the attributes both versions have are the same.

## What counts as another answer

- Another value, another error, or an error on one side only.
- **Another state of an argument on leaving**: many functions change what they are
  given and return nothing.
- Generators and coroutines: *not compared*, in the first version.

**Not comparable, never "different"**: a value cut off at a limit of depth or size
where the rest agrees, an open file, connection or other thing whose content is not read,
and whatever only differs in an address, a temporary path or a duration.

## What it does to the verdict

- Another answer alone is **worth a look**, never wrong: most changes are meant to change something.
  The summary names how many functions and the first example.
- Where the report or the task says that results stay the same, and the
  difference is steady: **wrong**, with both values (`report-same`, as for two runs today).
- "All the same" is said of these inputs, with their number. It does not by itself turn "cannot
  tell" into "holds"; the rules for that stay as they are.

## Safety

Runs only on a press and after the question, like every run of the project's code. The question names the
number of test files, that they run up to four times, and that tests can write files and use the network.
The project's own folder is used only as *Run its tests…* uses it today. Values pass through `veil.py`.

## Limits known beforehand

Time: in the trial two minutes in the middle, seven and a half at the slow end. What a test starts as a program of its own is
not followed. A project that is installed in place cannot be compared (`foreign`), and that is said.

## How it is proved

1. **Made-up projects, one rule each**, written first and seen to fail. Three are known to
   be missed by the trial script: a changed default (`k=5` to `k=7`), a changed module value read by a function that
   was not edited, and a function that changes its argument and returns nothing.
   Further: an error on one side, a renamed function, a new parameter left at its default and one
   given a value, a method of an object that gained an attribute, an open database, a duration, a random number.
2. **The 30 commits of the trial again.** It found 22 true differences and 5 false ones. Wanted: the 22, none of the 5, and
   every further difference read by hand.
3. **Planted faults**: in copies of tested functions one comparison, constant or default is changed at a time. Of those that change an
   answer under the tests' inputs, how many are told? The number is written down, whatever it is.
4. The practice project's second change is told without a word pasted.
5. All that is there stays: Python, JS, the acceptance walk, the real VS Code.

## Calls made here, for the owner to overrule

- It runs when pressed, not by itself, because it takes minutes.
- Another answer is "worth a look", not "does not hold".
- It is the button that is there, *Run its tests…*, not a second one: the tests run anyway.
  The price: what ran the tests once runs them two to four times.
