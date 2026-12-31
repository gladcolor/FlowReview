# Hand it to an assistant

![The request after the assistant's change: the step it changed is framed on the graph, and the request says what the assistant reports](marks.png)

**Hand to an assistant…** on the request writes a task (the step, its code,
what flows in and out, what you have already settled) and starts Claude Code
or Codex on it in a terminal, after showing you the command and asking.

This is the one task in which your source is edited, and the dialog says so.
Nothing is committed.

Afterwards the flow is read again. The request lists **every step that now
differs** from the graph you asked on, and **Show on the graph** frames each
of them where it is, in whatever function. So "and nothing else" is something
you can see. The request also shows what the assistant says it did.

The first time an assistant works in a folder it may ask, in the terminal,
whether it may. That question is yours.
