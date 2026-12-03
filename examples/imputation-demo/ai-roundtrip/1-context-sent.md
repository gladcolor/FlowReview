# Flow Review context

**Question:** 测试集是否参与估计？ (Does the test set take part in the estimate?)

- Entry: `run_analysis.py::main`
- Graph version: [[fr:graph:g_a891d9494ab2]]
- Code version: content f377836f
- Baseline: [[fr:graph:g_f5215bf502a6]], confirmed by human:reviewer on 2026-11-26 - median fitted on the training set
- Since baseline: 1 node(s) changed, 0 added, 0 removed (topology unchanged)

## Selected objects

### [[fr:node:n_f4db9a1227@g_a891d9494ab2]] `column_median`
- Kind: step in `analysis/impute.py::impute_missing` - analysis/impute.py:28-28
- Described as: Median of the observed (non-missing) values of one column. _(from docstring of column_median)_
- Reads: `medians`, `column`, `train`, `test`
- Mutates in place: `medians`
- Calls `column_median` -> analysis/impute.py::column_median (project)
- Change vs baseline: **changed** (code) - Implementation changed; observed in 1 run(s) of this version (recorded scenario only)
  - code at baseline:

```python
medians[column] = column_median(train, column)
```

- Code (static evidence, analysis/impute.py:28):

```python
medians[column] = column_median(train + test, column)
```

- Data comes from: [[fr:node:n_29e1cd8824@g_a891d9494ab2]] `medians = {}` (medians); [[fr:node:n_6a10b92595@g_a891d9494ab2]] `impute_missing(train, test, columns)` (train, test); [[fr:node:n_12b6f28d34@g_a891d9494ab2]] `for column in columns` (column)
- Data goes to: [[fr:node:n_60202d9ff4@g_a891d9494ab2]] `fill` (medians); [[fr:node:n_bd7137443e@g_a891d9494ab2]] `return train_filled, test_filled, medians` (medians); [[fr:node:n_fed016029f@g_a891d9494ab2]] `fill` (medians)
- Run [[fr:run:r_demo_v1]] (v1 baseline: median from the training set), recorded for graph g_f5215bf502a6 (not this version):
  - `medians` = {'dose': 2.0} (len=1, digest=sha256:4acd6)
  - `medians`, last recorded value = {'dose': 2.0, 'response': 20.1} (len=2, digest=sha256:d79c2)
- Run [[fr:run:r_demo_v2]] (v2 new version: median from all rows): observed, status ok, executed 2 time(s) [[fr:obs:r_demo_v2/n_f4db9a1227]]
  - `medians` = {'dose': 1.875} (len=1, digest=sha256:2f5fe)
  - `medians`, last recorded value = {'dose': 1.875, 'response': 21.0} (len=2, digest=sha256:c9d31)

## Comparison of the two selected runs

- A = [[fr:run:r_demo_v1]] (v1 baseline: median from the training set), B = [[fr:run:r_demo_v2]] (v2 new version: median from all rows)
- Earliest observed difference: `observed = [row[column] for row in rows if row[column] is not None]` [[fr:node:n_2725bd3226@g_a891d9494ab2]] (outputs: observed)
- Not held equal - param `out_dir`: '../outputs/v1' vs '../outputs/v2'
- Not held equal - code `codeVersion`: 'content 5745988e' vs 'content f377836f'
- Scope: This compares what these two runs recorded. It is evidence for this scenario only, not a proof for all inputs.

## Evidence gaps

- None detected for the selected objects.

## How to answer

- Cite graph objects with the tokens shown above, e.g. `[[fr:node:n_f4db9a1227@g_a891d9494ab2]]`. They are clickable in VS Code and resolve to this exact graph version.
- Say what each claim rests on: static analysis of source, an observed run, your own inference, or a human-confirmed expectation.
- If the evidence above cannot settle the question, say so and name the run or record that would. A static difference is not proof of a behavioral difference.
- More detail is available without running any project code: `python "<flowreview_cli.py>" --root "<project>" node <id>`, `neighbors <id>`, `evidence <id>`, `status` (see `.flowreview/README.md`).
