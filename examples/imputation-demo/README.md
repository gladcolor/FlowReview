# Demo: a median that quietly started using the test set

A small, ordinary analysis: read data → split samples → impute missing values →
analyze → write results. Version 1 fits the imputation median on the training
rows. Version 2 fits it on all rows. The flow has exactly the same shape in
both, the code still runs, and the reported effect moves from 4.375 to 4.6.

This walk-through shows how that is caught and settled on the flow graph.

```
project/            the project you open in VS Code (starts on v1)
versions/v1, v2     the two versions of analysis/impute.py
use_version.py      switches the project between them (stands in for "someone edited the code")
runs/v1.json, v2.json   run records made by really running each version
outputs/v1, v2      what those runs wrote: filled tables, medians, report
make_demo.py        re-creates runs/ and outputs/
```

The input is fixed (`project/data/measurements.csv`, 24 rows) and the split is
deterministic, so the two medians differ in a known way: `response` 20.1 from
the training rows, 21.0 from all rows.

## Walk-through

1. **Open** the `project` folder in VS Code. Open `run_analysis.py`, put the
   cursor inside `main`, and run **Flow Review: Generate Flow for Function at
   Cursor**.

   You see a network: `read_rows → split_rows → impute_missing → analyze →
   write_outputs → return result`, each a card with its one-line description
   and what it produces, joined by edges that name the data (`rows`,
   `train, test`, ...). Drag any card to put it somewhere else, and use
   **Tidy up** in the toolbar to undo that. The small arrow on a card opens
   the function it calls where it stands; a double-click shows that function
   as a graph of its own, with the way back above it (Backspace goes up).
   Ctrl-click two steps and press **Group…** to fold them into one named
   stage; its Step tab renames or dissolves it. A function as short as this
   one needs no stages; a long one opens as its stages by itself.

2. **Look inside the imputation.** Click the arrow on `impute_missing`, then
   select `column_median`. The two `fill` steps sit side by side below it:
   neither feeds the other, both take `medians`. The side panel separates the
   data used for the estimate from the data being filled: *Comes from* lists
   `train`; the two `fill` steps read `test` and `medians`.

3. **Confirm the baseline.** Overview tab → **Confirm this graph as the
   baseline**. Add a note such as "median fitted on the training set".

4. **Change the code.** In a terminal, from this folder:

   ```
   python use_version.py v2
   ```

   The canvas re-analyzes. Nothing moved, but `column_median` now has a hatched
   bar in the margin: *Implementation changed, behavior not yet verified*. The
   Overview lists the change and adds that the data into that step "now
   carries train, test (used to carry train)". The Step tab shows the code
   before and now.

5. **Import the runs.** Runs tab → **Import run record…** → select
   `runs/v1.json` and `runs/v2.json`.

   - The bar turns solid: the new version has been observed once.
   - Pick the v2 run in the toolbar. The path the run took lights up. Pin
     `column_median` (the small control on its card, or `V`): the medians that
     run computed appear in the Values panel under the graph, like the output
     of a notebook cell.
   - `v1` is listed under *Runs of other graph versions*. **Open its graph**
     shows the baseline graph with the original run on it.

6. **Compare.** Runs tab → **Compare**. The canvas jumps to the earliest
   observed difference, inside `column_median`: `observed` holds 15 values in one
   run and 22 in the other (training rows only, versus all rows). Pinned steps
   now show both runs' values in the Values panel, A above B. The panel lists what was not held
   equal (the code version, and the output folder) and the two results side by
   side.

7. **Ask.** Select `column_median`, open the Ask AI tab, type
   "测试集是否参与估计？", tick both runs, and **Preview what will be sent**. Copy
   it into your assistant. Paste the answer back: its references are buttons.
   One that points at the baseline opens the old graph. `ai-roundtrip/` holds a
   real example: the context, an assistant's answer, and its references resolved.

8. **Decide.** Step tab → **Add a record**: decision, "仅允许训练集参与拟合",
   confirmed by you. Use **Copy as a change request** to hand the fix to a
   coding agent.

9. **Come back later.** Close VS Code and reopen the folder: the baseline, the
   change, the runs and your decision are all there. A new AI session gets the
   same from one command (*Flow Review: Copy Query Instructions for an AI
   Assistant*).

To start over: `python use_version.py v1` and delete `project/.flowreview`.

## Asking for the change instead of making it

The walk-through above ends with a finding: version 2 lets the test rows into
the median. What follows is the other half: having it put right without
editing the code yourself.

1. With version 2 on the canvas, select the step `column_median` (open
   `impute_missing` to see it).
2. Under **Change this step** write what it should do: *Fit the median on the
   training rows only. The test rows must not take part in the estimate.*
   Choose **Only ask** to keep it on the step, or **Ask and hand to an
   assistant…** to start Claude Code or Codex on it. You are shown the
   command and asked first: this assistant is there to edit the source.
3. The card of the step gets a pencil mark, and the request is listed under
   *Changes asked for* in the Overview tab and on the project page.
4. When the assistant has edited `analysis/impute.py`, the flow is read again
   by itself. The request reads **changed, not yet verified**, with what the
   step read when you asked and what it reads now, and the assistant's report
   as its account.
5. **Record a run…** (on the request, or in the Runs tab) runs `main` under
   the recorder in a terminal, after asking, and imports the record. The
   request reads **changed and observed**. (With a run named under *What
   will settle it*, see below, the button reads **Record the run after the
   change…** and makes the same call as that run.)
6. Look at what the run recorded for the step, then **Accept and keep as a
   check**, or write what is still wrong and hand it on again.
7. Put the mistake back (`python use_version.py v2`) and choose **Run
   again…** on the check, in the Step tab or under *Checks* in the Overview
   tab: it says *differs from what was accepted*, with the medians it
   accepted and the ones it got. From a terminal:
   `python <flow-review>/python/flowreview_record.py --root project --check all`.

To see the end state without doing it: `python -m http.server 8765` from the
repository root, then
`http://localhost:8765/tools/preview.html?data=demo-loop&level=2`.
`change-loop/` in this folder holds what happened when the task was given to
Codex for real.

## Saying what must hold: a rule

The check in step 6 keeps what one call showed. It would also "catch" a correct change
that moves the median, and it does not say why version 2 is wrong. What is
wrong can be said directly: *rows held out for testing never change what is
fitted.* One run cannot show that; two can.

`project/data/measurements_heldout.csv` is `measurements.csv` with other
values in the eight held-out rows (rows 2, 5, 8, … of the file) and nothing
else changed.

1. With version 2 on the canvas, **Record a run…** twice: once as it is, and
   once with `{"data_path": "data/measurements_heldout.csv"}` as the
   arguments.
2. In the Runs tab, **Compare** the two. The first difference is in reading
   the file, as it should be.
3. Select `column_median` and open *Run evidence* in the Step tab. The step
   ran twice in each run. For `dose` both recorded 1.875; for `response` one
   recorded 21.0 and the other 18.4: the held-out rows reached the fit.
4. **State a rule about this step…**: write the sentence above, leave *must
   record the same in both*, and **Keep as a rule**. It reads **does not
   hold** at once, with both values. The card of the step carries the mark,
   and so does the closed `impute_missing` above it.
5. **Ask for a change…** on the rule writes the request on the step. Under
   its words, *What will settle it* already names the newest run of this
   version and the rule; open it to choose the first run instead (the data
   as it is), then **Ask and hand to an assistant…**. The task lists the
   rule, that it does not hold, the command that runs it, and the run to
   make after the change (`flowreview_record.py --like <that run>`).
6. When the source is changed, the request lists what you said and what of
   it is there: ✔ the step changed, ✔ the run from before, ? no run of this
   version was called the same way, ? the rule has not been run since the
   code changed. **Record it…** runs `main` again in a terminal, called as
   the run from before was; the request then shows what the change did to
   the values between the two. **Run…** on the rule makes both of its calls
   and it reads **holds**. From a terminal:
   `python <flow-review>/python/flowreview_record.py --root project --rule
   all` (0 when every rule holds, 4 for a completed comparison that
   does not pass). Each call runs in its saved folder, as a check does.
   A run that cannot show whether the step was entered cannot prove a
   miss. If source changes during a check, rule or scenario you see the
   result as history and a warning, with exit 5 in place of 0. Here the
   request says *All of it is there*. Look at it, then accept or ask again.
7. The two runs the rule made are in the list of runs, marked as made for
   it. They are not what the request is seen in, and neither is a run that
   was called another way: version 1's own run (`r_demo_v1`) is of the same
   code as the change produces, and the request still asks for the run that
   was named.

On version 1 the same rule holds from the start (dose 2.0 and response 20.1
in both calls). To see it without doing it:
`tools/preview.html?data=demo-rule&level=2&select=column_median&compare=1&tab=step`
(failing), `data=demo-plan&level=2&select=column_median` (the change is
made; the run that was asked for is not), and
`data=demo-loop&level=2&select=column_median` (holding, after the change an
assistant made, with all that was asked for there).

## A run worth keeping: a scenario

A run that took work to set up (the right file, the right arguments, the
folder it must start in) is worth more than its record: it is the way to
ask the same question of the code again. This example starts with the
mistake in version 2. In `examples/imputation-demo`, run
`python use_version.py v2` and analyse `main` again. Use a disposable
copy for the edits below.

1. **Record a run…** in the *Runs* tab runs `main` in a terminal, after
   asking. Press **Show on graph** on that run, then select `column_median`
   on the graph.
2. **Keep as a scenario…** under the run. The form offers the selected
   or pinned steps for which the run shows entry. Here that includes
   `column_median`. Pin `write_outputs` too and it is offered as well.
   **Keep**.
3. The row shows the call, any inputs named explicitly and the steps with
   ✔ (reached), ✘ (not reached) or ? (not known). Look at the watched
   files and folders. The ordinary canvas run found `measurements.csv`
   when the entry read it. The scenario keeps no copy.
4. Change the source somewhere else than the kept step (`medians = {}` to
   `medians = dict()`, say). After analysis the scenario reads **not run
   since the code changed** (`stale`). **Run…** checks the files, asks, then
   types the run into a terminal: `python
   <flow-review>/python/flowreview_record.py --root project --scenario
   <id>`. It prints `REACHED`, `NOT REACHED` or `NOT KNOWN` for each step
   when the scenario is still present. Entry failure gives exit 3. Otherwise
   a known miss gives 4. Uncertain entry or source movement gives 5 if
   there was no miss. A successful replay with none of these gives 0.
5. Now change the kept statement itself: `column_median(train + test,
   column)` to `column_median(train, column)`, the correction this demo is
   about. **Run…** again. The line for that step reads `NOT KNOWN … the
   statement there is now … which the run reached`, the run ends with 5,
   and the row says that it cannot say for a step it is kept for. From the
   record nobody can tell an edited statement from another that took its
   place. The row says that the run reached the statement there now.
   **It is this step** keeps that statement and reads the evidence again.
   Here the ? becomes ✔ with nothing run. **Forget this step** removes
   the requirement. The assistant is told to leave both to you.
6. Change `data/measurements.csv`. Refresh the canvas or press **Run…**
   to check again. **Run on the files as they are now…** explicitly
   allows this change (`--changed-inputs`). That run cannot settle the
   scenario item of a plan. Temporarily move the required file away and
   refresh. **Run…** is disabled. Restore the original file and contents.

To try this with a request, run `python use_version.py v2` and analyse again. Record a run here
and keep a scenario for `column_median`. On that step ask to fit the
median on the training rows only. Under **Run these scenarios after the
change** tick the scenario. Leave the run to it and untick the rules
and checks for this walk. Hand the request on. Once the change to
version 1 is made, refresh the graph. If the assistant has not already
recorded the scenario, press **Record it…** and agree to the run.
The run after the change counts, but the scenario reads *not known*.
**Show scenario** takes you to the question. Choose **It is this step**.
The same run settles the plan. The request is still yours to accept.

An assistant that is handed a request on this flow finds the scenario in
its task, with the command, and never with `--changed-inputs`. To see it
without doing it: `tools/preview.html?data=demo-scenario&level=2&tab=runs`
(two scenarios, one whose last run reached both steps and one that is
stale; add `&run=r_demo_v1&select=column_median&keep=r_demo_v1` for the
form). Step 5, before the answer:
`tools/preview.html?data=demo-step&level=2&tab=runs&run=r_demo_step`.
The walk with a request, at the question and after the answer:
`tools/preview.html?data=demo-plan-scenario-question&level=2&select=column_median&tab=step`
and `data=demo-plan-scenario-settled`.

Try two situations in the same plan. Keep a second run using
`data/measurements_heldout.csv`. Tick both scenarios, the ordinary
data first. Leave the comparison run empty. Saving uses the first
suitable last run in tick order. Each *Record it…* runs its own item.
If you choose a comparison with a different call or starting folder
from both, use the extra button for that pair.

Open `tools/preview.html?data=demo-plan-scenarios&level=2&select=column_median&tab=step`.
The held-out call was kept on the corrected code and is already settled.
The original call still asks about the edited step. Follow *Show scenario*
to read the question. In VS Code you can answer it without another run.
If you accept early, the request keeps the outstanding items. Before you
forget a step or remove a scenario, check how many requests share it.
A historical result can count even when the run cannot be opened.

## Regenerating the run records

```
python make_demo.py
```

runs both versions under the optional recorder and rewrites `runs/` and
`outputs/`. Do this after upgrading the analyzer: a run record names the graph
version it was recorded against, and that version depends on the analyzer.
