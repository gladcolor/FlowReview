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

## Regenerating the run records

```
python make_demo.py
```

runs both versions under the optional recorder and rewrites `runs/` and
`outputs/`. Do this after upgrading the analyzer: a run record names the graph
version it was recorded against, and that version depends on the analyzer.
