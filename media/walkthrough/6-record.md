# See it run

![Two recorded runs side by side on the steps they went through](runs.png)

A changed step is only "changed, not yet verified" until a run has gone
through it. **Record a run…** starts the flow's way in under a recorder, in a
terminal, with the arguments you give. It asks first, because this runs your
code.

The record says which steps ran, which branches were taken and what each step
produced (numbers, tables, pictures in small). It lands on the graph by
itself. Two runs can be compared step by step.

If a run from before the change is on record too, the request says what the
change did to the values: every step that recorded something else, before and
after, and whether the graph leads there from the change. A step it does not
lead to is marked *not explained*. So record a run before you ask.
