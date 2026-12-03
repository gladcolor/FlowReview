# Changelog

## 0.1.0

First version.

- Static flow extraction for Python: steps, branches, loops, try/with blocks,
  project calls opened in place, data flow by variable, in-place mutation,
  effective parameters, data reads and writes, explicit unknowns.
- Canvas with pan, zoom, search, collapsing, control and data flow layers.
- The whole project as one graph (`analyze --entry :project`, the command
  *Whole Project as One Graph*): the entries a scan finds under one root, each
  a call to its function; stages, review records and runs show on it as on an
  entry's own graph.
- The same at every scale: the line above the graph starts at the project; a
  closed stage, loop or call says what is still open inside it (calls decided
  at run time, changes not observed, open records, an assistant's findings),
  rolled up through calls; a step says under which conditions it runs.
- Codex is started in the review store with its sandbox set to write only
  there, so the project is read-only for it; a complete Codex and an ordinary
  Python are looked for when the ones on PATH cannot be used in its sandbox.
- Project overview: a scan of the whole project (nothing run, nothing
  written) shown on one page: entries, inputs, outputs, what changes behaviour,
  files. `overview` on the CLI; notes with authors in `overview.json`.
- Ask a command-line assistant (Claude Code, Codex, or your own command) to
  describe the project, name the stages of a flow or review a flow: the task
  is written to a file, the command is shown, the assistant runs in a terminal.
- The function picker lists functions before "the script itself".
- Levels. A long function opens as its stages: groups of consecutive steps,
  taken from the paragraphs of the source, proposed by an assistant through
  `stage add` / `stage set`, or made on the canvas (select steps, "Group…").
  Stages are stored in `stages.json` beside the graph and change no node,
  edge or graph version. "Level: Auto 1 2 3 4" in the toolbar; by default a
  container shows as many of its levels as fit under 24 cards. Double-click a
  stage, loop, branch or call to see it as a graph of its own, with the way
  back above it. An opened stage stands for its steps in the edges; the exact
  edges of a step show when it is selected.
- Bundled data flow (the default): an arrow to the next row; everything kept
  for later along one line beside the steps of its container, taken off it
  with one arrow per step that names what is taken; straight stretches and
  rounded turns that pass behind no card; one column, read downwards.
  Selecting a step picks out its own paths. "Data flow: all" draws every edge
  on its own, as before. A closed loop or branch, selected, now stands for the
  steps in it, as a stage does.
- Network view (the default): steps as cards, each placed near the cards it is
  connected to; edges that name the variables they carry; opened functions,
  loops and branches as nested regions; a long flow set in columns. A card can
  be dragged to another place and stays there; "Tidy up" puts all back.
- Rows view: the same cards in rows on one axis, in execution order, with long
  edges in lanes beside them. Outline view: nested boxes that follow the source.
- Values panel: what a run recorded for the steps you pin, in a strip under the
  graph, with both runs side by side during a comparison. Optionally under the
  cards instead.
- Image values: the recorder keeps small previews of image-like arrays, and the
  values panel shows them as pictures (`run preview` returns one to a script).
- Baseline confirmation and comparison, including implementation and parameter
  changes that leave the flow's shape unchanged.
- Run record import, observed-path overlay, and comparison of two runs.
- Review records bound to steps and graph versions, with re-association.
- Comparison plans and export of a human-confirmed expectation as a regression
  check description.
- AI bridge: previewable context, clickable `[[fr:...]]` references, and a local
  query command line shared with assistants.
- Optional run recorder.
