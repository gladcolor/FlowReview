# Sample: what static analysis cannot know, shown as unknown

`plugin_runner.py` is deliberately full of calls whose target is decided at run
time. Generate the flow for `apply` and each of them is drawn with a `?` and a
dashed outline, with the reason in the side panel:

| Line in `apply` | Why it is unknown | What the graph still offers |
|---|---|---|
| `HANDLERS[kind](value)` | dispatch through a table | the two possible targets, `double` and `negate`, as candidates you can open |
| `callback(first)` | a callable passed in by the caller | nothing more: the target is not in this function |
| `importlib.import_module("plugins." + kind)` | module chosen at run time | nothing more |
| `getattr(sys.modules[__name__], stage_name)()` | class picked by name | nothing more |
| `eval("fourth * 1")` | code built at run time | nothing more |

An unknown is a statement about the analysis, not about the program: the code
may be perfectly fine. It tells you where reading the graph is not enough and
a run record or a look at the caller is needed.

## Proof that analysis does not run your code

The first statement of the script writes `EXECUTED_PROOF.txt`. Generate the
flow for the script, or for `apply`, as often as you like: the file never
appears. Run the script yourself (`python plugin_runner.py`) and it does.
`tools/acceptance.py` checks this automatically.
