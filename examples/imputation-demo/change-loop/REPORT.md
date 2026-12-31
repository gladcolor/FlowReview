# A change request carried out by a real assistant

What happened when the task in [TASK.md](TASK.md) was given to Codex (codex-cli 0.174 alpha,
`codex exec --sandbox workspace-write`), on 2026-12-11, in a throwaway copy of this demo's
project that held the mistaken version of the code (`column_median(train + test, column)`).
Local paths in the task are shortened; nothing else in it was edited.

## What was asked, on the graph

> Fit the median on the training rows only. The test rows must not take part in the estimate.

On the step `column_median` in `impute_missing`, by a person (in this trial a fixture, written
the way the tests write one). A decision confirmed by a person sat on the same step: "Only the
training set may be used to fit." The task lists it under what the change must keep to.

## What the assistant did

It ran for 66 seconds and used about 30,600 tokens. Afterwards:

- **One file had changed, by one line.** `analysis/impute.py` line 28 read
  `medians[column] = column_median(train, column)`. A recursive comparison of the copy with this
  demo's project (which holds the correct version) found no difference at all.
- **The flow had been read again.** The graph version went from `g_a891d9494ab2` to `g_f5215bf502a6`.
- **The request said so itself.** `request list` gave its state as `changed`: the step differs
  from what it was when the change was asked for. Its status was still `open`: the assistant did
  not close it, and could not have.
- **The record shows who did what.** History of the request: created by `human:tester`, reported
  by `ai:codex`. Nothing was written as a person.

## What it reported

Stored on the request, shown on the canvas as the assistant's account:

> For [[fr:review:rv_0a612b19f4]], changed analysis/impute.py:28 to estimate each median from train only at [[fr:node:n_f4db9a1227@g_f5215bf502a6]]. Left the filling of both sets and all other source code unchanged. A local Python assertion check passed for the expected training median, filling both sets, independence from test values, and unchanged input rows; analyze succeeded and request show reports state changed, while diff reports no confirmed baseline. The reviewer should run run_analysis.py through Flow Review to observe the updated step and verify the resulting medians, since observedIn is still empty.

## What this does and does not show

It shows that the task text is enough for an assistant to find the step, make the change and
nothing else, refresh the graph, and report through the query command, and that the state of the
request is then read off the graph rather than taken from the report. One run, one assistant, a
one-line change in a six-file project. The interactive path (a terminal in VS Code, the person
answering the assistant's questions) was not watched; Claude Code was not tried.
