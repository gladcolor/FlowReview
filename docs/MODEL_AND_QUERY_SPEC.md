# Structured model and query interface

This is the contract shared by the canvas, the command line, and any AI
assistant. Everything is plain JSON in the review store. Schema names carry a
version (`flowreview.graph/1`); a reader must reject a major version it does not
know.

Implementation: `python/flowreview/` (stdlib only). The analysis and query
commands never import or execute the analyzed project.

## 1. Store layout

Default location `<project>/.flowreview/` (override with `--store` or the
`flowReview.storeLocation` setting).

| Path | Content | Keep in Git? |
|---|---|---|
| `README.md` | Orientation for people and AI assistants | yes |
| `index.json` | Entries: current graph, baseline, version history | yes |
| `snapshots/<graphVersion>.json` | One graph snapshot per version | yes (needed to open old versions) |
| `runs/<runId>.json` | Imported run records (summaries only) | yes, they are small |
| `reviews.jsonl` | Review records, one JSON object per line | yes |
| `experiments.json` | Comparison plans | yes |
| `stages.json` | Stages people and assistants made: steps grouped into a level (§3a) | yes |
| `overview.json` | Notes on the project overview, each with its author (§3b) | yes |
| `discussions/<id>.json` | Contexts sent to an AI and pasted answers | your choice |
| `exports/` | JSON exports, regression-check descriptions | your choice |
| `cache/` | Disposable | no (ignored by `.flowreview/.gitignore`) |

Raw run artifacts are never copied in; records reference them by path.

## 2. Identity and versions

- **Flow id** `f_` + sha1(`<relpath>::<qualname>`)[:10]. One flow per function,
  however many places call it. A script's top-level code is the flow
  `<relpath>::<module>`.
- **Node id** `n_` + sha1(path)[:10]. The path is structural:
  `<relpath>::<qualname>/<seg>/<seg>…` where a segment is a statement key plus
  `#k` for the k-th sibling with the same key (omitted for the first).

  | Statement | Key |
  |---|---|
  | `a, b = …` | `set(a,b)` |
  | `x += …` | `aug(x)` |
  | `f(…)` as a statement | `call(f)` |
  | `if c:` / arms | `if(<names in c>)` / `then`, `elif`, `else` |
  | `for x in …` / `while c` | `for(x)` / `while(<names>)` |
  | `with … as f` | `with(f)` |
  | `try` / arms | `try` / `body`, `except(<type>)`, `else`, `finally` |
  | `return`, `raise`, `break`, `continue`, `assert` | the keyword |
  | nested `def` / `class` | `def(name)` / `class(name)` |
  | paragraph (commented, or in a long block) | `group(<key of first member>)` |

  A stage made by a person or an assistant is not in the analyzer's snapshot;
  its node id is `n_` + sha1(`<path of its block>/stage(<first id>..<last id>)`)[:10].

  Line numbers are not part of any id. Moving code, reformatting and editing
  comments leave ids unchanged; renaming an assignment target or the enclosing
  function changes them (review records then go through re-association, §7).
- **Edge id** `e_` + sha1(`kind|from|to|label`)[:10] (label omitted for data edges).
- **Digests** per node: `code` (canonical AST of the statement or container
  header, no positions, docstrings excluded), `params` (values of the constants
  and environment knobs it reads), `impl` (code + params + children + callee
  flows). Formatting-only edits change none of them.
- **graphVersion** `g_` + sha256(entry, analysis config, flow digests, node ids
  with digests and block position, edge ids)[:12]. It excludes timestamps, line
  numbers, the code version, and groups of any kind (stages). Same source and
  config give the same version.
- **codeVersion** `{kind: "git", commit, branch, dirty, dirtyFiles, dirtyDigest,
  contentDigest}` or `{kind: "content", contentDigest}`; `contentDigest` covers
  exactly the files the graph was built from. Git is queried read-only
  (`--no-optional-locks`).

## 3. Graph snapshot `flowreview.graph/1`

```
schema, graphVersion, createdAt,
entry      {key, file, qualname, kind: function|script, flow, root}
analyzer   {name, version, python, config{maxDepth, maxFlows, maxNodes, groupByComments}}
codeVersion
files[]    {path, sha256, status: ok|parse_error, error?, line?}
flows[]    {id, key, qualname, name, file, line, endLine, kind, doc, banner[], decorators[],
            root, depth, mutatesParams[], guards[], callers[], digest, stats{nodes}}
nodes[]    see below
edges[]    {id, kind: control|data|call, from, to, label, semantics, certainty, vars[]?, via?}
diagnostics[] {level: error|warning|info, code, message, node?, file?, line?}
stats      {flows, nodes, edges, dynamicCalls, unresolvedCalls, parseErrors}
```

**Node**

| Field | Meaning |
|---|---|
| `id`, `flow`, `path` | identity (see §2) |
| `kind` | `entry`, `step`, `branch`, `arm`, `loop`, `try`, `with`, `group`, `return`, `raise`, `break`, `continue`, `def` |
| `parent`, `order`, `children[]` | display tree (a group may be the parent) |
| `block`, `blockOrder` | structural position, ignoring groups |
| `label` | short name: the called project function, or the statement text |
| `title`, `titleBasis` | description and where it came from (`docstring of f`, `comment`) |
| `code`, `source[]{file,line,endLine}` | the evidence; several segments allowed |
| `comments[]` | comments attached to the statement |
| `reads[]`, `writes[]`, `mutates[]`, `mutatesVia{var: callee}`, `loopCarried[]` | data behavior by variable (`self.x` counts as a variable) |
| `calls[]` | `{expr, name, resolution, target, flow, certainty, args{param: expr}, via?, passedTo?, candidates[]?, candidateFlows[]?, note?, repeated?, deferred?, expand?}` |
| `params[]` | effective parameters `{name, origin: default|constant|literal-arg|env|literal, value?/code?/default?, source?, note?}` |
| `io[]` | `{mode: read|write|open, api, target, targetKind, certainty}` |
| `condition`, `guardExit` | for branches, loops, asserts |
| `certainty` | `static`, `inferred`, or `unknown` (has a dynamic or unresolved call) |
| `flags[]` | `call`, `external`, `dynamic`, `unresolved`, `io`, `env`, `guard`, `import`, `main-guard`, `obscured-name`, `interpretation` |
| `digest{code, params, impl}` | see §2 |

A `group` node is a **stage**: consecutive steps of one block shown as one
level. Besides the fields above it has `basis` (`comment-paragraph`,
`paragraph`, `ai`, `manual`), `author` (for the last two), and, in every
snapshot read from the store, `stage {block, first, last, steps, author,
basis, edited}` (the block it groups, its first and last statement, and
whether the block's stages were edited), `reads` (variables its steps take
from outside it) and `writes` (variables they hand on), both from the data
edges that cross its border. Statements keep `block` / `blockOrder` whatever
stage they are shown in; their `parent` is the innermost stage.

`calls[].resolution`: `project` (a function in this project; `flow` links it),
`external` (library, black box), `builtin`, `method` (method of a value whose
type is not known; may list `candidates`), `dynamic` (target decided at run
time: callable variable, dispatch table, `getattr`, `eval`, `importlib`,
subprocess), `unresolved` (name not found, or its file failed to parse).

**Edges**

| kind | semantics | Meaning |
|---|---|---|
| `control` | `next` | after `from` completes normally, `to` starts (same block) |
| `control` | `enter` | container `from` runs `to` (first statement, or an arm) |
| `call` | `call` | call site `from` invokes the flow whose entry node is `to`; `certainty: unknown` for candidates |
| `data` | `def-use` | a value written at `from` may be read at `to`; `vars` names it |

Data edges are per function and conservative: both arms of a branch, zero or
more loop iterations, and in-place mutation (which adds a definition without
removing earlier ones).

## 3a. Stages `flowreview.stages/1`

Grouping is interpretation, kept apart from extraction.

- The **analyzer** puts into the snapshot the stages the author marked: a
  paragraph of two or more statements that starts with a comment
  (`comment-paragraph`, named by the comment), and, in a block of ten or more
  statements with more than one paragraph, also the uncommented paragraphs
  (`paragraph`, named after the project functions they call, else after their
  first statement). `--no-groups` turns both off.
- **People and assistants** regroup a block. That is stored in `stages.json`:

  ```
  schema, blocks{ <block node id>: { flow, label, updatedBy, updatedAt,
      stages[] { id, first, last, members[], title, note,
                 author: human:<name>|ai:<name>|analyzer, basis, createdAt, updatedAt } } }
  ```

  A block that has an entry is grouped by that entry alone (the first edit
  copies the analyzer's stages in, with their ids, so nothing else changes);
  deleting the entry (`stage reset`) gives it back to the analyzer.
- `Store.load_snapshot` lays the file over every snapshot it returns
  (`stages.apply`; `raw=True` skips it) and adds `stages {edited{block: {updatedBy,
  updatedAt}}, detached[]}` to the snapshot. Nothing is written to the
  snapshot file, and no node id, edge, digest or graph version changes.
- A stage is a run of consecutive statements of one block, at least two. Stages
  nest when one contains the other; a partial overlap is refused
  (`stage-overlap`), a second stage over the same run too (`stage-exists`).
- After a code change a stage is found by its `first` and `last` ids; if one
  is gone, by the `members` that remain; if none remains it is listed under
  `detached` with the reason, and kept in the file.
- An assistant's stage has `basis: ai` and is shown as an inference. A stage
  whose author is a person is changed only by a person: for `ai:` authors,
  `rename`, `remove`, `set` and `reset` on such a stage or block fail with
  `human-required`. A person's `rename` makes the stage theirs.

## 3b. Project overview `flowreview.overview/1`

`overview` scans the project (no store needed, nothing written, nothing run)
and returns:

```
schema, scannedAt, basis (how this was found, in words),
project  {name, files, functions, lines, truncated, parseErrors[]}
about    {source, text} | null        README, else a package docstring, else the first entry's module
entries[] {entry, kind: function|script, file, line, qualname, doc, signature[{name, default?}],
           why[{kind: command|run|root|decorated|script, arg?, text}], reach{functions, statements},
           score, aside, private, analyzed (its flow is in the store),
           analysis{ok, graphVersion, functions, steps, returns[], unknownCalls} (first --analyze entries)}
moreEntries
inputs   {files[{api, target, mode, kind, certainty, where[{file, line, function, entry}]}],
          env[{name, default, note, where[]}], arguments[{name, help?, default?, file, line}]}
outputs  {files[...as inputs.files, mode write]}
behavior {env[], unknown[{expr, note, file, line, function}], libraries[{name, files}]}
parts[]  {file, lines, functions, doc}
notes[]  {id, section, subject, content, author, createdAt}      from overview.json
```

Entries are found **by name**: a function is a candidate when no function
outside tests, docs and examples uses its name (`root`), when a script calls it
at top level (`run`), when it is a declared console command (`command`), or
when it is decorated and unused (`decorated`); a file whose top level does the
work is a `script`. `reach` is over the same by-name graph. `inputs`, `outputs`
and `behavior.env/unknown` come from analyzing the first `--analyze` entries
(default 5) with the ordinary analyzer, unsaved.

Notes are the only thing stored: one per author, section (`about`, `entries`,
`inputs`, `outputs`, `behavior`, `parts`) and subject; writing again replaces
the author's earlier note there. An `ai:` author cannot remove a `human:` note.

## 3c. The project graph

`analyze --entry :project` builds one snapshot for the whole project and
stores it under the entry key `:project` (`entry.kind: "project"`,
`entry.qualname`: the project's name). It is an ordinary graph snapshot with:

- a root flow (`kind: "project"`) whose root node has the flag `project` and
  whose children are one `step` per entry the scan found (flag `entry-point`),
  each with `calls[0]` pointing at the entry's flow and `entry {key, kind,
  why[], reach, graphVersion}`; small functions that nothing calls sit in a
  `group` with the flag `minor` and `basis: "scan"`;
- every flow, node and edge of the entries' own graphs, merged by id (ids do
  not depend on the entry), and a `call` edge from each entry step to its
  function;
- `contains {entry key: graphVersion}`: the version each entry has on its
  own; `project {name, files, functions, lines, about}`.

Its `graphVersion` is derived from `contains` and the analysis config. The
steps of the root are alternatives: no order is implied between them, and no
control edge is drawn from one to the next.

Because node ids are shared: stages apply to it as to any graph; a run record
`applies` to a project graph when its graph version is one of `contains`; and
`bundle` returns, for any graph, the review records of its entry **and** those
made under another entry on a node this graph also has.

## 4. Run record `flowreview.run/1`

```
schema, runId, label, graphVersion?, entry{key,file,qualname}, codeVersion?,
startedAt, durationMs, status: ok|failed, error?,
inputs{}, params{}, environment{python, platform, packages{}},
coverage{mode: line-trace|partial, files[]},
observations[] {node? | locator{file, line?, function?}, status, count, firstSeq?, doneSeq?,
                durationMs?, outputs{name: summary}, lastOutputs?, error?, derived?, artifacts[]?},
result (summary), artifacts[] {name, path, digest?, bytes?},
previews{key: base64 PNG}?
```

A value **summary** is `{type, repr (≤ 240 chars), digest?, len?/shape?,
dtype?, stats?, preview?}`. `digest: null` means "not comparable".

**Image previews.** For an array that looks like an image (2-D, or 3-D with 1,
3 or 4 channels, at least 8 pixels each way, numbers or booleans) the recorder
also keeps a small picture, so a reviewer can look at it. The summary then
carries `preview {key, w, h, channels, every, note}` and the picture itself is
in the record's top-level `previews` under that key, once however many values
share it. `every` says how many rows and columns were skipped per pixel kept
(no averaging). Values that are not 8-bit are stretched from their smallest to
their largest value and `note` says so; channel order is kept as it is, so an
OpenCV image is blue-green-red. Longest side 256 px by default
(`--preview-size N`; `0` keeps none), 24 MB of pictures per run at most.
Queries never return `previews` in bulk: `run show` replaces it with
`previewCount`, the overlay and the comparison carry only the small `preview`
descriptors, and `run preview RUN KEY` returns one picture
(`{runId, key, mime, base64}`).

On import the store adds `link {state, graphVersion, reason}`:

- `exact` - the record names a graph version that is in the store;
- `by-code` - no version named, but its `contentDigest` matches exactly one
  analyzed version;
- `unlinked` - anything else. Kept, listed separately, never overlaid.

Observations given by `locator` are resolved to node ids at import. Per node,
the overlay state is `observed`, `not-executed` (only when `coverage.mode` is
`line-trace` and the node's file was traced), or `unobserved`.

## 5. Review record `flowreview.review/1`

```
id, entry, target{type: node|edge|graph|run, id, label, path, previousIds[]},
graphVersion (written for), author: human:<name>|ai:<name>, createdAt, updatedAt,
kind: decision|question|issue|assumption|experiment|conclusion|expectation|ai_inference|note,
status: open|confirmed|resolved|superseded, proposed, provenance: human|human_confirmed|ai_inference,
content, evidence[], anchor{codeDigest, implDigest, paramsDigest, path, label, kind, file, line, code},
link{state: attached|needs_relink|orphaned, graphVersion, targetChanged, innerChanged, candidates[], reason},
confirmedBy?, confirmedAt?, history[]
```

Only a person can set `confirmed` (`--human`, passed by the extension on an
explicit click). AI-authored decisions, conclusions and expectations are
stored as `proposed`.

Experiments (`flowreview.experiment/1`): `{id, entry, node, title, replace,
keepFixed, criteria, runA, runB, expectation{text, confirmedBy, confirmedAt,
run}, status: planned|runs-attached|confirmed}`. A confirmed expectation
exports as `flowreview.regression-check/1`: the inputs and parameters of the
expected run, the node's expected output digests, the result, and who confirmed
it. It describes a check; it runs nothing.

## 6. Reference tokens

```
[[fr:node:<nodeId>@<graphVersion>]]      [[fr:edge:<edgeId>@<graphVersion>]]
[[fr:graph:<graphVersion>]]              [[fr:run:<runId>]]
[[fr:obs:<runId>/<nodeId>]]              [[fr:review:<id>]]      [[fr:exp:<id>]]
```

An optional `|label` may follow the id. `resolve` returns `ok`, `stale` (valid
in a historical graph; says whether the object still exists and whether it
changed), `missing` (with the reason) or `invalid`. In VS Code the tokens are
links in text documents, terminals and the canvas;
`vscode://flowreview-local.flow-review/open?ref=<token>` works from outside.

## 7. Behavior rules

- **Diff** (`diff_snapshots`): node `changed` when `code` or `params` digest
  differs (with `paramChanges`), `contains-change` when only `impl` differs,
  plus `added` / `removed`; edges added, removed, or (data) carrying different
  variables. Comment groups are ignored.
- **Verification**: a changed or added node is `pending` (实现已变，行为待验证)
  until a run linked to the *new* graph version observes it. Observation is
  evidence for that scenario only.
- **Run comparison**: nodes are ordered by when their outputs became available
  (`doneSeq`), so a call site comes after the steps inside its callee.
  `earliestDifference` is the first node whose output digests differ, among
  nodes observed in both runs. Differences in inputs, parameters, environment
  and code version are listed as `inconsistencies`.
- **Re-association** after each analysis: same id → attached (flagged
  `targetChanged` if the code or parameters differ from the anchor); id gone but
  exactly one node has the anchor's code → relinked automatically, with a
  history entry; several identical or merely similar nodes → `needs_relink`
  with candidates; nothing similar → `orphaned`. Content and history are never
  dropped.
- **Failed analysis**: the previous graph stays current and the error (file,
  line) is recorded on the entry. A syntax error in a file other than the
  entry's only makes calls into that file `unresolved`.

## 8. Command line

```
python python/flowreview_cli.py [--root DIR] [--store DIR] [--pretty] [--stdin] <command> …
```

One JSON object on stdout: `{"ok": true, …}` (exit 0) or
`{"ok": false, "error": {"code", "message", …}}` (exit 1). `--stdin` reads a
JSON object from stdin and uses its keys as option values (for long text).

| Command | Purpose |
|---|---|
| `symbols --file F [--line N]` | functions of a file / the function enclosing a line |
| `analyze --entry F[::QUAL] [--max-depth N] [--no-groups] [--no-save]` | extract and store the graph; `--entry :project` for the whole project as one graph (§3c) |
| `entries` | analyzed entries |
| `status [--entry E]` | baseline, changes since, pending verification, open records, runs |
| `graph [--outline] [--flow F] [--depth N] [--version G]` | snapshot, or the step tree of a flow |
| `node ID` | one node with its edges and flow |
| `neighbors ID [--direction up\|down\|both] [--kind control\|data\|call\|all] [--depth N]` | upstream / downstream |
| `evidence ID` | static, run, review and change evidence, with explicit gaps |
| `baseline show` / `baseline confirm --human --by NAME [--note T]` | baseline |
| `diff [--from G --to G]` | baseline → current, or any two versions |
| `run import FILE…` / `run list` / `run show ID` / `run overlay ID` / `run compare A B` / `run preview ID KEY` | run records; one image preview of a run |
| `review add --target node:ID --kind K --author ai:NAME --content T` / `list` / `update` / `confirm` / `relink` | review records |
| `experiment save` / `list` / `confirm` / `export` | comparison plans |
| `context --select IDS [--question T] [--run IDS] [--no-code] [--neighbors N] [--save]` | context for an AI |
| `resolve TOKEN… [--text T]` | check references |
| `discussion save` / `list` | saved contexts and answers |
| `overview [--limit N] [--analyze N]` | scan the project: entries, inputs, outputs, behaviour, parts, notes (§3b) |
| `overview note --section S [--subject K] --content T --author ai:NAME` / `overview unnote ID` | say something about a section in words / take it back |
| `stage list [--flow F]` | blocks of a function with their steps (id, kind, label, lines, reads, writes) and stages; detached stages |
| `stage add --nodes ID,ID[,…] [--title T] [--note T] --author ai:NAME` | group the run spanned by steps or stages of one block |
| `stage rename ID [--title T] [--note T]` / `stage remove ID` | rename a stage and say what it is for / dissolve it |
| `stage set --block ID --stages JSON` / `stage reset --block ID` | regroup a whole block (`[{first, last, title?, note?}]`) / back to the analyzer's paragraphs |
| `bundle [--version G]` | everything the canvas needs in one object |
| `export [--out FILE]` | write the bundle to a file |

Stage and note commands that write take `--author ai:NAME` (assistants) or
`--human --by NAME` (the extension, on a click). Their error codes:
`stage-invalid`, `stage-overlap`, `stage-exists`, `stage-missing`,
`note-invalid`, `note-missing`, `human-required`.

Error codes include `entry-not-found`, `parse-error` (with `file`, `line`,
`lastGoodGraph`), `store-empty`, `entry-required`, `snapshot-missing`,
`node-missing`, `run-invalid`, `run-missing`, `human-required`,
`target-missing`, `review-invalid`, `ref-invalid`.

The optional recorder is a separate launcher because it executes the program:

```
python python/flowreview_record.py --root DIR --entry F[::QUAL] --out FILE [--import]
       [--label T] [--call-json '{"args": [], "kwargs": {}}'] [--input NAME=PATH]
       [--param NAME=VALUE] [--artifact NAME=PATH] [-- script args]
```
