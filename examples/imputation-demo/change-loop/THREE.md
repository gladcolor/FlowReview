# Three change requests handed to an assistant as one task

What happened when the task in [TASK-THREE.md](TASK-THREE.md) was given to Codex (codex-cli
0.173.0, `codex exec --sandbox workspace-write`) on 2026-12-11, in a throwaway copy of this
demo's project that held the mistaken version of the code. It was tried twice. The first try
showed something the tool did not show; the tool was extended; the second try is with the
extension. Local paths in the task are shortened; nothing else in it was edited.

## What was asked, on the graph

Three requests, by a person (in this trial a fixture, written the way the tests write one):

| On the step | In | The request |
|---|---|---|
| `medians[column] = column_median(train + test, column)` | `impute_missing` | Fit the median on the training rows only. The test rows must not take part in the estimate. |
| `for column in columns` | `impute_missing` | A column whose training rows hold no observed value must not stop the run: skip it, and leave its gaps unfilled. |
| `return {...}` | `analyze` | Round the effect and the group means to 3 decimals, not 4. |

Two are about steps of one function, the third about another function. A decision confirmed by
a person sat on the first step: "Only the training set may be used to fit." A run of the
mistaken version was on record before anything was handed on.

## What the assistant did

Both tries ended with the same source, to the byte:

```diff
 # analysis/impute.py
     for column in columns:
-        medians[column] = column_median(train + test, column)
+        if not any(row[column] is not None for row in train):
+            continue
+        medians[column] = column_median(train, column)

 # analysis/stats.py
-        "test_means": {group: round(value, 4) for group, value in means.items()},
-        "effect": round(effect, 4),
+        "test_means": {group: round(value, 3) for group, value in means.items()},
+        "effect": round(effect, 3),
```

- **Nothing else in the source changed.** The graph went from `g_a891d9494ab2` to
  `g_4f776dccd4aa`; five steps differ: three added (the guard, its arm, `continue`) and two
  changed.
- **The two requests in one function did not disturb each other.** The step of the first
  request kept its identity through the edit of the second, so both requests still point at
  their steps.
- **Each request was reported on separately**, as `ai:codex`. Each read `changed` and was
  still open: the assistant closed nothing, and could not have.
- First try: 93 seconds, about 44,600 tokens. Second try: 86 seconds, about 51,100 tokens.

## What the first try showed that the tool did not

To see for itself, Codex ran the analysis into a folder of its own,
`outputs/request-verification/`, and left the four files there. Its report mentioned the
folder. Nothing on the graph did: a file is not a step.

That is a hole in "the person is shown everything that differs". An assistant that edits a
data file, or leaves a script behind, changes what the project does without changing a step.
So the tool now notes the files of the project when a request is handed on, and afterwards
lists the files that were added, changed or removed, beside the steps. The task tells the
assistant that this list exists and that the person sees it.

In the second try, with that sentence in the task, the same assistant removed what it had made
and said so: "Only analysis/impute.py and analysis/stats.py remain changed, and temporary
verification outputs were removed." The list on the request was empty.

## What the tool said about each request, after one more recorded run

One run from before and one from after have to answer for three changes. Twenty steps
moved, the same twenty for each request: nineteen recorded other values, and one, new, was
reached only after. The graph tells them apart where it leads to a step from one request and
not from another:

| Request | Its own steps | Of the 20 steps that moved | What the reviewer is told |
|---|---|---|---|
| Fit on the training rows | the call, changed | 1 its step, 18 follow from it, 1 is another request's step | `medians`: `{'dose': 1.875}` became `{'dose': 2.0}`. Everything downstream follows. |
| Skip a column with no observed training value | three steps added | 1 its own, 9 follow, 10 are the fit's and not its own | The loop recorded the same values as before. Two of its three new steps were reached by no run: what they do has not been observed. |
| Round to 3 decimals | the return, changed | 1 its step, 2 follow, 17 are other requests' | The step's value moved, and not by this change alone: both other requests lead there too. |

These are the numbers the tool gives today (`tools/preview-data/demo-three.json`). On the day
of the run it compared only the first execution of a step and counted seventeen; since
2026-12-12 it compares every execution, which brought in three steps that differ only in a
later pass of a loop.

The estimated effect went from 4.6 to 4.375.

The second and third rows are the useful ones. Both requests read "changed and observed",
and for neither does this run show that the change works: the input has no column without
observed values, and 4.375 has three decimals whether it is rounded to three or to four. The
tool does not claim otherwise. It says which steps no run reached, and where a value has more
than one change behind it. Whoever accepts those two requests needs a run with input that
reaches them.

The files written by the recorded run (`outputs/latest/…`) are on the list of what changed on
disk, marked as written by that run. The recorder notes which files a run opens.

## What this does and does not show

It shows that one task for three requests is enough for an assistant to make all three in one
pass, report on each, and leave nothing else behind once it is told that what it leaves is
seen. It shows what the graph can say about several changes made between two runs, and where
it stops: it relates steps to changes by what leads where, not by trying each change alone.

One assistant, two tries, a six-file project. The interactive path (a terminal in VS Code, the
person answering the assistant's questions) was not watched; Claude Code was not tried.

To look at it without an assistant: `tools/make_preview_data.py` makes the same three edits
on a copy of the project (and leaves the folder of the first try behind), and
`tools/preview.html?data=demo-three` shows the result. A picture:
[preview-change-three.png](../../../docs/screenshots/preview-change-three.png).
