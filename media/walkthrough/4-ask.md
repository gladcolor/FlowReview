# Say what a step should do instead

![A change request on a step: asked, handed to an assistant, changed in the source, seen in a run](loop.png)

Select the step and write under **Change this step** what it should do, in
your words. You do not open a source file.

The request stays on the step and says where it stands:

| It says | What that means |
|---|---|
| asked | nobody has acted on it |
| with Codex / with Claude Code | you handed it on |
| changed, not yet verified | the step reads differently now; no run has shown what it does |
| changed and observed | a run of the new version went through the step |
| accepted | you closed it |

None of this is typed in by anybody: it is worked out from the source and the
recorded runs each time you look.
