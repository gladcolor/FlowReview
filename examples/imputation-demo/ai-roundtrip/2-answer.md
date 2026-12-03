**Yes. In the current version the test set takes part in the estimate.**

1. **Source (static analysis, certain for this code version).** The step [[fr:node:n_f4db9a1227@g_a891d9494ab2]] now calls `column_median(train + test, column)`. At the confirmed baseline the same step, [[fr:node:n_f4db9a1227@g_f5215bf502a6]], called `column_median(train, column)`. The data edges agree with the code: the step now reads both `train` and `test` from [[fr:node:n_6a10b92595@g_a891d9494ab2]]. Held-out rows are therefore in the sample the median is fitted on.

2. **Observed runs (this input only).** The two recorded runs differ at exactly this step. In [[fr:run:r_demo_v1]] the medians end as `{'dose': 2.0, 'response': 20.1}`; in [[fr:run:r_demo_v2]] they end as `{'dose': 1.875, 'response': 21.0}` ([[fr:obs:r_demo_v2/n_f4db9a1227]]). The earliest observed difference is one level down, in the list of values the median is taken over, [[fr:node:n_2725bd3226@g_a891d9494ab2]], which is what a larger fitting sample produces.

3. **Consequence (my inference).** The medians flow into both fill steps, [[fr:node:n_fed016029f@g_a891d9494ab2]] and [[fr:node:n_60202d9ff4@g_a891d9494ab2]]. Imputed values in the test set now depend on test-set values, which is leakage from the held-out set into preprocessing.

**What this evidence does not settle**

- How much the final conclusion moves. The context gives the medians, not the downstream estimate; compare the results of the two runs, or look at the `analyze` step.
- Other inputs. Both runs use one fixed file. A different dataset could show a larger or a negligible shift.
- The runs are not otherwise identical: `out_dir` differs (it should not affect the numbers) and the code version differs (the change under review).

**Suggested next step.** Restore `column_median(train, column)`, record a run of that version, and check that this step again ends with `{'dose': 2.0, 'response': 20.1}`.
