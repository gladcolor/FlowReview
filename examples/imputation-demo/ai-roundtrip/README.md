# A real round trip with an AI assistant

The demo's question, "测试集是否参与估计？ (Does the test set take part in the
estimate?)", asked about the changed step and answered by an AI assistant
(Claude, 2026-11-25) from the context alone. Nothing here was edited afterwards
except that the scratch folder path in the context was replaced by `<project>`.

| File | What it is |
|---|---|
| `1-context-sent.md` | Exactly what the tool builds when you select `column_median`, tick both runs and ask the question: object ids, graph version, baseline, code before and now, data in and out, both runs' values, the comparison, evidence gaps, and how to cite. No raw data, no whole files. |
| `2-answer.md` | The assistant's answer. It separates what rests on source, on observed runs and on its own inference, and lists what the evidence does not settle. |
| `3-references-resolved.json` | Every `[[fr:…]]` reference in the answer, resolved by the tool: 8 are current and open the step or run; 1 points at the baseline version and is reported as `stale`, which opens the historical graph. |

Two more things the same session showed:

- The answer was stored as a discussion with provenance `ai_inference`.
- The assistant could leave its conclusion on the step as a review record, which
  is stored as a proposal. Its attempt to confirm that record itself was refused
  (`human-required`). Only a person can confirm.

To repeat it: follow the demo walk-through to step 7, copy the context into any
assistant, and paste the answer into the Ask AI tab. The references become
buttons.
