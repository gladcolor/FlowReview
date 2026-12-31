# Task for an AI assistant, from the Flow Review extension

Project: `<project>`
Query command (called `<query>` below):

```
python -I "<flow-review>/python/flowreview_cli.py" --root "<project>"
```

A person reviewing how this software behaves asked for a change, on the step it is about. You are asked to make it in the source.

## The change that is asked for

> Fit the median on the training rows only. The test rows must not take part in the estimate.

Asked by human:tester on 2026-12-11. Request `rv_0a612b19f4`, cite it as [[fr:review:rv_0a612b19f4]].

## Where

Step [[fr:node:n_f4db9a1227@g_a891d9494ab2]] `column_median`: Median of the observed (non-missing) values of one column.
`analysis/impute.py:28` in `impute_missing`, entry `run_analysis.py::main`.

```python
medians[column] = column_median(train + test, column)
```

Reads: medians, column, train, test
Writes or changes: medians

Its values come from:
- [[fr:node:n_29e1cd8824@g_a891d9494ab2]] `medians = {}` (analysis/impute.py:26), carrying medians
- [[fr:node:n_6a10b92595@g_a891d9494ab2]] `impute_missing(train, test, columns)` (analysis/impute.py:24), carrying train, test
- [[fr:node:n_12b6f28d34@g_a891d9494ab2]] `for column in columns` (analysis/impute.py:27), carrying column

Its results go to:
- [[fr:node:n_60202d9ff4@g_a891d9494ab2]] `fill` (analysis/impute.py:30), carrying medians
- [[fr:node:n_bd7137443e@g_a891d9494ab2]] `return train_filled, test_filled, medians` (analysis/impute.py:31), carrying medians
- [[fr:node:n_fed016029f@g_a891d9494ab2]] `fill` (analysis/impute.py:29), carrying medians

## Settled by a person around this step: the change must keep to it

- decision on `column_median`, confirmed by human:tester: Only the training set may be used to fit. [[fr:review:rv_6e175b2eb4]]

## How it will be checked

After the source changes the flow is read again. The person sees the step as "implementation changed, behaviour not yet verified" until a run of the new version has observed it. No baseline has been confirmed for this entry.
So change what the request needs and nothing else: every other difference is a question you will be asked.

## What to do

1. Read the code the request names. `<query> request show rv_0a612b19f4` gives the request again; `<query> node <id>`, `<query> neighbors <id>` and `<query> graph --outline --entry "run_analysis.py::main"` show the flow around it.
2. Change the source so that the step does what is asked, and nothing else: the person is shown every step that differs afterwards and will ask about each.
3. Run `<query> analyze --entry "run_analysis.py::main"`, then `<query> request show rv_0a612b19f4`. Its `state.state` should now be `changed` (the step itself differs) or `nearby` (the function around it does). If it is neither, look again at what you edited.
4. Run `<query> diff --entry "run_analysis.py::main"`. It lists what differs from the baseline, if one was confirmed. Undo what you did not mean to change.
5. Report with `<query> request report rv_0a612b19f4 --author ai:codex --content "..."`: in two to five sentences what you changed and where, citing steps of the new graph as `[[fr:node:<id>@<graphVersion>]]`; what you left alone; and what the person should check or run. The report is your account. Whether the request is met is read off the graph and decided by the person.

## Rules

- Edit only the files of the project (`<project>`) that the change needs. Do not edit anything in the review store (`<project>/.flowreview`) by hand: the query command writes there.
- Do not commit, push or change Git history. Leave the change in the working tree for the person to look at.
- Keep to what is listed under "Settled by a person". If the request cannot be met without breaking it, stop and say so in your report instead of choosing.
- You may run the project's own tests if it has them. Do not run anything that writes outside the project, needs the network or takes long; say in your report what you ran and what it showed.
- Sign what you write with `--author ai:codex`. Never pass `--human`, and do not accept or close the request: the person does that, after looking at the graph and at a run.
- Write your report in English.
- Long text does not survive shell quoting: pass it as JSON on standard input with `--stdin` placed right after the store options, for example `<query> --stdin request report rv_0a612b19f4` with `{"content": "...", "author": "ai:codex"}` piped in.
- When you have reported, say in two or three lines what you did, and stop.
