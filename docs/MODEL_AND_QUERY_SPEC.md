# Structured model and query interface

This is the contract shared by the canvas, the command line, and any AI
assistant. The store uses JSON and JSON Lines. Schema names such as
`flowreview.graph/1` carry a version. Check the version before consuming a
file. Some readers assume the current layout.

The implementation in `python/flowreview/` has no required third-party
dependencies. The recorder can use pandas to hash tables when recording
a project that uses it. Analysis and query commands never import or
execute the analyzed project.

## 1. Store layout

Default location `<project>/.flowreview/` (override with `--store` or the
`flowReview.storeLocation` setting).

| Path | Content | Keep in Git? |
|---|---|---|
| `README.md` | Orientation for people and AI assistants | yes |
| `index.json` | Entries: current graph, baseline, version history | yes |
| `snapshots/<graphVersion>.json` | One graph snapshot per version | yes (needed to open old versions) |
| `runs/<runId>.json` | Local and imported records, including optional image previews | review size and private data first |
| `reviews.jsonl` | Review records, one JSON object per line | yes |
| `experiments.json` | Comparison plans | yes |
| `stages.json` | Stages people and assistants made: steps grouped into a level (§3a) | yes |
| `captions.json` | Step captions and their authors (§3d) | yes |
| `overview.json` | Notes on the project overview, each with its author (§3b) | yes |
| `checks.json` | Behaviour a person accepted, kept to be run again (§5b) | yes |
| `rules.json` | What a person said must hold between two calls (§5c) | yes |
| `scenarios.json` | Ways to run an entry that a person kept, to be run again the same way (§5d) | yes |
| `manifests/<id>.json` | The project's files (size, time, digest) as noted when a request was handed on (§5a) | your choice |
| `discussions/<id>.json` | Contexts sent to an AI and pasted answers | your choice |
| `exports/` | JSON exports, regression-check descriptions | your choice |
| `reviews.lock` | Temporary marker for writers | no |
| `cache/` | Writer guard and run reservations, among other temporary files | no (ignored by the store's `.gitignore`) |

`index.json` has `schema: flowreview.index/1`, `tool` and `entries` keyed by
entry. Each entry has `key`, `file`, `qualname`, `kind`, `current`, `baseline`,
`baselineHistory` and `history`. It can also have `config`, `analyzedAt` and
`lastError`. History keeps up to 200 versions with `graphVersion`, `codeVersion`
and `analyzedAt`. A baseline records `graphVersion`, `confirmedAt`,
`confirmedBy` and `note`. Confirmation requires a snapshot of the chosen
entry. A version from a different entry gives `snapshot-missing`. Reanalysis can refresh a snapshot under the same id.

Artifacts are referenced by path. The record itself can contain paths,
arguments, values and pictures. Check these before sharing a store.
Leave the cache in place while the store is in use. An idle lock file can
outlive its owner. The operating system releases the lock when the handle closes.
Store writes check that the resolved destination stays inside the chosen
store. An explicit export can name a different destination. Use a trusted
store directory. These checks do not protect against a directory being
replaced during a write.

## 2. Identity and versions

- **Flow id** `f_` + sha1(`<relpath>::<qualname>`)[:10]. One flow per function,
  however many places call it. A script's top-level code is the flow
  `<relpath>::<module>`. The script's entry key is just `<relpath>`.
- **Node id** `n_` + sha1(path)[:10]. The path is structural:
  `<relpath>::<qualname>/<seg>/<seg>…` where a segment is a statement key plus
  `#k` for repeated keys. The first has no suffix, the second has `#1`.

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
  | `import` / `from … import` | `import(<aliases or names>)` |
  | `del`, `yield`, other expression | `del(<targets>)`, `yield`, `expr` |
  | `match` / arms | `match(<subject names>)` / `case` |
  | nested `def` / `class` | `def(name)` / `class(name)` |
  | paragraph (commented, or in a long block) | `group(<key of first member>)` |

  A stage made by a person or an assistant is not in the analyzer's snapshot;
  its node id is `n_` + sha1(`<path of its block>/stage(<first id>..<last id>)`)[:10].

  Line numbers do not enter the id. Changing blocks, reordering siblings with
  the same key or renaming a target or function can change which statement an
  id names. See §7 for re-association.
- **Edge id** `e_` + sha1(`kind|from|to|label`)[:10] (empty label for data edges).
- **Digests** per node: `code` (canonical AST of the statement or container
  header, no positions, docstrings excluded), `params` (values of the constants
  and environment knobs it reads), `impl` (code + params + children + callee
  flows). Formatting-only edits change none of them. A step that uses an
  imported name also has `imports` (what its names are bound to:
  `{local: "module.name"}`, also on the node as `imports`) and, with what it
  contains, `importsAll`: the same text calls something else when the import
  behind a name changes, and then the step reads as changed. Snapshots made
  before these two existed do not have them and are not read as changed for it.
- **graphVersion** `g_` + sha256(schema, entry, analysis config, flow digests, node ids
  with digests and block position, edge ids, and the import bindings of the
  steps that use any)[:12]. It excludes timestamps, line numbers, the code
  version, and groups of any kind (stages). Same source and config give the
  same version.
- **codeVersion** `{kind: "git", commit, branch?, dirty, dirtyFiles?, dirtyDigest?,
  contentDigest, files}` or `{kind: "content", contentDigest, files}`. Git status can
  be unavailable (`dirty: null`, optional `dirtyFiles` and `dirtyDigest`).
  `files` counts the files. `dirtyFiles` lists at most 50 paths.
  `contentDigest` covers exactly the files the graph was built from. Git is queried read-only
  (`--no-optional-locks`).

## 3. Graph snapshot `flowreview.graph/1`

```
schema, graphVersion, createdAt,
entry      {key, file, qualname, kind: function|script|project, flow, root}
analyzer   {name, version, python, config{maxDepth, maxFlows, maxNodes, groupByComments}}
codeVersion
files[]    {path, sha256, status: ok|parse_error, error?, line?}
flows[]    {id, key, qualname, name, file, line, endLine, kind, doc, banner[], decorators[],
            root, depth, mutatesParams[], guards[], callers[], digest, imports? (digest), skipped{}? (script), stats{nodes}}
nodes[]    see below
edges[]    {id, kind: control|data|call, from, to, label, semantics, certainty, vars[]?, via?}
diagnostics[] {level: error|warning|info, code, message, node?, file?, line?}
stats      {flows, nodes, edges, dynamicCalls, unresolvedCalls, parseErrors, entries?}
```

**Node**

| Field | Meaning |
|---|---|
| `id`, `flow`, `path` | identity (see §2) |
| `kind` | `entry`, `step`, `branch`, `arm`, `loop`, `try`, `with`, `group`, `return`, `raise`, `break`, `continue`, `def` |
| `parent`, `order`, `children[]` | display tree (a group may be the parent) |
| `block?`, `blockOrder?` | structural position, ignoring groups |
| `label` | short name: the called project function, or the statement text |
| `title`, `titleBasis` | description and where it came from (`docstring of f`, `comment`) |
| `code`, `source[]{file,line,endLine}` | the evidence; several segments allowed |
| `comments[]` | comments attached to the statement |
| `reads[]`, `writes[]`, `mutates[]`, `mutatesVia{var: callee}?`, `loopCarried[]?` | data behavior by variable (`self.x` counts as a variable) |
| `calls[]` | `{expr, name, resolution, target, flow, certainty, args{param: expr}, via?, passedTo?, candidates[]?, candidateFlows[]?, note?, repeated?, deferred?, expand?}` |
| `params[]` | effective parameters `{name, origin: default|constant|literal-arg|env|literal, value?/code?/default?, source?, note?}` |
| `io[]` | `{mode: read|write|open, api, target, targetKind: literal\|expression\|receiver, certainty}` |
| `condition`, `guardExit?`, `bodySharesLine?` | for branches, loops, asserts |
| `certainty` | `static`, `inferred`, or `unknown` (has a dynamic or unresolved call) |
| `flags[]` | `call`, `external`, `dynamic`, `unresolved`, `io`, `env`, `guard`, `import`, `main-guard`, `obscured-name`, `swallows-error`, `interpretation` |
| `imports{local: "module.name"}` | the imports the step's names are bound to, when it uses any |
| `digest{code, params, impl, imports?, importsAll?}` | see §2 |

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
  is gone, by the `members` that remain; one survivor can suffice.
  A missing range, reversed endpoints or incompatible overlaps can leave a
  stage `detached`. A missing block can hide the whole edit. It stays on disk.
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
work is a `script`. `reach` is over the same by-name graph. `inputs.files`, `outputs.files`
and `behavior.env/unknown` come from analyzing the first `--analyze` entries
(default 5) with the ordinary analyzer, unsaved. The default listing limit
is 12. A failed analysis gives `{ok: false, error}`. The `unknown` list
reports dynamic calls. The scan prefers public entries outside the
secondary folders when any exist. It returns up to 20 parse errors, 60
items per input or output list, 40 unknown calls, 24 libraries and 120
parts. An analyzed entry shows at most four return labels.

Notes are the only thing stored: one per author, section (`about`, `entries`,
`inputs`, `outputs`, `behavior`, `parts`) and subject; writing again replaces
the author's earlier note there. An `ai:` author cannot remove a `human:` note.

## 3c. The project graph

`analyze --entry :project` builds one snapshot for the whole project and
uses up to 16 entry candidates. The analyzer skips entries that fail and
records an `entry-skipped` diagnostic. It stores the graph under the entry key `:project` (`entry.kind: "project"`,
`entry.qualname`: the project's name). The snapshot includes

- a root flow (`kind: "project"`) whose root node has the flag `project` and
  whose children include one `step` per successfully analyzed entry (flag `entry-point`),
  each with `calls[0]` pointing at the entry's flow and `entry {key, kind,
  why[], reach, graphVersion}`; small functions that nothing calls sit in a
  `group` with the flag `minor` and `basis: "scan"`;
- every flow, node and edge of the entries' own graphs, merged by id (ids do
  not depend on the entry), and a `call` edge from each entry step to its
  function;
- `contains {entry key: graphVersion}`: the version each entry has on its
  own; `project {name, files, functions, lines, about, truncated, parseErrors, moreEntries}`.

The project root flow and node ids use `:project` as the hash input.
Its `graphVersion` is derived from `contains` and the analysis config. The
steps of the root are alternatives: no order is implied between them, and no
control edge is drawn from one to the next.

Because node ids are shared: stages apply to it as to any graph; a run record
`applies` to a project graph when its graph version is one of `contains`; and
`bundle` returns, for any graph, the review records of its entry **and** those
made under another entry on a node this graph also has.

## 3d. Captions `flowreview.captions/1`

`<store>/captions.json`: `{schema, captions: {<node id>: {text, author, code,
createdAt, updatedAt}}}`. A caption has at most 240 characters. It is
laid over every snapshot when it is loaded, after the stages, and changes no
id, edge or graph version.

- An assistant's caption (`ai:<name>`) fills a node whose source says nothing
  (no title, or `titleBasis` of `location` / `steps`): `title` becomes the
  text, `titleBasis: "ai"`, `titleBy` the author. Where the source does say
  something, the caption is kept aside as `captionAside {text, author}`.
- A person's caption is shown whatever was there: `titleBasis: "manual"`, and
  a stronger source title is kept in `titleSource {text, basis}`. An assistant
  cannot write over or remove it.
- `code` is the code digest of the node when the caption was written. If the
  node's code has changed since, a displayed caption gets `titleStale: true`.
- Stages (`group`) and arms are not captioned: a stage has a name of its own.

## 4. Run record `flowreview.run/1`

```
schema, runId, label, graphVersion?, entry{key,file,qualname}, codeVersion?,
startedAt, durationMs, status: ok|failed, error?, cwd?, origin?, recordDigest?,
link{state, graphVersion, reason}?, importedAt?, importedFrom?,
importSummary{observations, unresolvedObservations}?,
recorder{name, maxCaptures, previewSize?, previewsSkipped?}?,
call{args, kwargs} | {argv} | {test: pytest|unittest|call}, madeFor{kind: check|rule|beside, id, side?}?, like?, scenario?,
steady?, sources[]?, unsteady[]?,
inputs{}, params{}, environment{python, platform, packages{}},
coverage{mode: line-trace|partial, files[], note?},
observations[] {node? | locator{file, line?, function?}, status, count, tested?, firstSeq?, doneSeq?,
                durationMs?, outputs{name: summary}, lastOutputs?, outputsTruncated?,
                outputEvidence{name: {firstDigest, count, missing, digest, note?}}?,
                error?, derived?, unproven?, unknownNode?, resolvedBy?, artifacts[]?},
result (summary), artifacts[] {name, path, digest?, bytes?, available?, resolvedPath?},
previews{key: base64 PNG}?,
files{read[], written[], absent[]?, outside{read, written[]}, state{path: [size, mtime_ns, digest|null]}?,
      code{path: [size, mtime_ns, digest|null]}?, listed{folder: {names, digest?, wrote[]?}}?,
      note, more?, moreRead?, unwatched?, moreCode?, moreListed?}?,
changedInputs[]?, scenarioBasis?, waived?, sourceMoved?
```

A value **summary** is `{type, repr, digest?, len?/shape?, dtype?, columns[]?,
stats?, fields[]?, preview?, note?}`. Ordinary representations are capped at 240
characters. Arrays and tables have their own summaries. A tensor is described as the array it
holds, and one number of NumPy as the number. `fields` are the parts of a dataclass, a named tuple or a
table with words as keys, where the text does not say them all: `{name, …summary}`, at most 40, nested
names joined by a dot. `digest: null` means "not comparable".

**Value digests** are `sha256/2:` and 32 hex digits. The part before the colon
is the format: in format 2 strings, bytes and the members of a set are
length-prefixed, so that `['a;s:b']` and `['a', 'b']` no longer share a
digest (they did in the first format, `sha256:`). Two digests of different
formats are never compared, whether they are of one value or of a whole
sequence of executions: the comparison says "recorded with another digest
format" and the step is not comparable. Record both runs again to compare
them.

The recorder hashes structure. It sorts dictionary entries by the printed
form of each key. A change of insertion order alone can therefore leave an
output digest unchanged. Call arguments keep their order. A set uses sorted
member digests. A member with no stable digest leaves the set without one.
`bytes` and `bytearray`, `set` and `frozenset` are distinct. A pandas
DataFrame contributes row and index hashes, column labels and column types.

**The call** is noted before the entry runs, as it was made (an argument the
code changes in place does not change what is on record), so that a check or
a rule can make it again. The keys under `call` are kept in the order they
were given, in the record and in the store (everywhere else the store writes
keys in order): a dict that is handed to a function is read in its order, so
two calls that differ in it alone are two calls. What stands under `params`
is a note on a run, not a call: a check or a rule is made only of a run that
has `call` (`check-invalid`, `rule-invalid` otherwise). `madeFor` marks a run
the recorder made while running a check or one side of a rule, or on the version before
a change (`beside`, with the id of the run on the code as it is). `steady` is on a run that was started
with the usual random generators at the same place (`--steady`; `--beside` and `--test` do), the names that `tempfile` gives
included; a test has a temporary folder of its own, emptied before and after it. `sources`
are `src` folders the recorder put on the path because this Python does not find their packages:
the project was never installed. `like` is the
id of an earlier run whose call this one was given (`--like`, §8): the run
after a change, made to be set against the one from before. `scenario` is
the id of the scenario a run was made with (`--scenario`, §5d): a run
somebody set up, like any other. An ordinary recording gets a run id of
the form `r_<date>-<time>_<8 random hex digits>`. A check or a rule run
again gets `r_<16 random hex digits>` for each call.

A call is `unrepeatable` (with the reason under that key) when it cannot be
written down as JSON, or does not come back from JSON as it was given: a
tuple comes back a list and a number as a key comes back a string, and what
would be made again is another call. `cwd` is the folder the entry was
started in when that was not the project's, relative to it where possible
and absolute on another drive. `--like` and `--scenario` start there again.
A check keeps `cwd` and a rule keeps `cwds {a, b}`. Each call starts in its
own saved folder. All four refuse `--cwd`. The files named with `--input` are summed before the
entry runs, since it may write to them. A function entry sees `sys.argv` as
`[its file]`, not the recorder's own options. While a run is recorded the
project's own modules are compiled from their source: bytecode left in
`__pycache__` is taken for the source when the file has the size and time
it had, and the record would name the new text and hold what the old code
did. Libraries are loaded as usual. When the record goes into a store the
graph is made with the analysis settings the entry was last analysed with.

**A record in the store.** `origin` says how it came: `recorder` when the
recorder made it here, `import` when `run import` read it from a file
somebody handed in (what a run made elsewhere looks like, and what a record
written by hand looks like). It is shown as any run; it does not settle what
a person said they wanted to see recorded (§5a). `recordDigest` is a digest
of the evidence excluding `entry` and store bookkeeping. Linkage and
argument order are checked separately. **A run id is taken
once**: another record under an id that is in the store is refused
(`run-exists`). A recording to be imported under an explicit id reserves
it before executing the entry. Another recording or import cannot take it
meanwhile. Importing the same linked record again leaves its origin as it
was. Order inside arguments matters. The order of `args` and `kwargs`
in the envelope does not. An id needs at least one letter or digit.
It can use Unicode letters, digits, `_` and `-`, when a record is read from the store
as when one is put in. A record that names a graph and an entry that is not
that graph's is tied to no graph (`link.state: unlinked`, with the reason).
Run listings use files named exactly `<runId>.json`. A second file with
the same internal id and a different filename cannot replace the named run.
On import, omitted `status` defaults to `ok` and omitted `coverage` to
`{mode: "partial"}`. The importer generates a missing run id. An observation
without `count` defaults to one. An observation with `count: 0` says the step was watched and did not run:
it is not an observation of the step. In a bundle a run carries
`replayable` (it says what the entry was called with, in the shape the
entry takes, so that the call can be made again) and `origin`.

**Repeated executions.** `outputs` is what the step recorded the first time
and `lastOutputs` the last time a value was kept (`--max-captures`, 3 by
default; `outputsTruncated` says values were left out). A summary in
`lastOutputs` carries `execution`, the number of the execution it is of
(from 1): two runs recorded with different limits keep different ones, and
those are never shown as the pair that differs. These are for
showing. What is compared is `outputEvidence`, kept for every execution
however many there are: for each output the digest of the first value, how
many executions gave a value (`count`), how many did not (`missing`), and
`digest`, one hash over all of them in order (`sha256/2:` and 64 hex digits;
null, with a `note`, when an execution gave no digest). A record made before
this existed says nothing about executions after the first.

**Image previews.** For an array that looks like an image (2-D, or 3-D with 1,
3 or 4 channels, at least 8 pixels each way, numbers or booleans) the recorder
also keeps a small picture, so a reviewer can look at it. The summary then
carries `preview {key, w, h, channels, every, note}` and the picture itself is
in the record's top-level `previews` under that key, once however many values
share it. `every` is the sampling stride along both axes. A stride of 1
keeps every pixel. Booleans become a mask. Other non-uint8 values use the
sampled range. `note` describes the conversion. Channel order stays as read, so an
OpenCV image is blue-green-red. Longest side 256 px by default
(`--preview-size N`; `0` keeps none), new previews stop once the run has
reached 24 MiB. The last image can take it over that limit.
Queries never return `previews` in bulk: `run show` replaces it with
`previewCount`, the overlay and the comparison carry only the small `preview`
descriptors, and `run preview RUN KEY` returns one picture
(`{runId, key, mime, base64}`).

**Files.** While the target runs the recorder notes the files Python opens in
that process (an audit hook on `open`). `files.read` and `files.written` are
paths inside the project, relative to its root, with code left out of
`read`; `outside.read` counts what was read elsewhere and `outside.written`
names what was written elsewhere, relative to the project where that is
possible (`../out/x`; `<temp>/…`, `~/…`; an absolute path only on another
drive). `state` is how the run found or left each file it names in the
project. It holds size, modification time and, for files up to 1 MiB
within a shared budget of 16 MiB, a digest. At most 400 reads, 400 writes,
400 states, 200 absent names and 200 outside writes are kept. `more` counts
omitted read, write and outside-write names, `moreRead` omitted read names.
`unwatched` includes unchanged reads without a retained state and omitted
absent names. Nothing under the store is listed. What native code or
another process opens is not heard.

A file counts as **written** when it is not, at the end of the run, what it
was when the run first opened it: opened for writing and changed, or read
and then replaced (a temporary file renamed over it). Which process
changed it cannot always be told. `absent` names the
files the run tried to read that were not there, then or at the end: a run
that looks for an optional file reads something else on the day the file
exists. `listed` are the folders the run listed (`os.listdir`,
`os.scandir`, so `glob` and `Path.iterdir` too), each as it was when first
listed: how many names, and a digest of the sorted names without
`__pycache__`, the store, and the names the run itself wrote there
(`wrote`); a folder of more than 5000 names has no digest, at most 100
folders are kept and `moreListed` counts the rest. `code` are the
project's own Python source files that the run loaded and that are not
files of its graph (heard as they were opened, and read off `sys.modules`
when the entry returned; not under `site-packages`): a module reached
through `getattr`, `importlib`, a base class or a decorator runs without
being in the graph, and an edit to it changes what the run does. A module
loaded from bytecode that has no source beside it (`.pyc`) is among them.
At most 400, `moreCode` counts the rest: of those nothing can be said
later, and a result made from the run carries the count and says so.

`changedInputs` is on a run made with `--scenario … --changed-inputs` that
was allowed to run though files were not as the scenario keeps them: the
problems, as §5d `readiness` gives them. With them it carries
`scenarioBasis`, the run the scenario was kept from: set against that run
(a plan, §5a) it was not called on the same input. If the option was given
and no difference was found, the record says `waived: true` instead.
`sourceMoved: true` is
on a run during which its source changed (§8). `inputs` names a file by its
digest, a folder as `{path, folder: true}`, a word as `{value}`.

An arm that has a header line of its own (`elif …:`, `except …:`) is
observed with the `count` of its body: the largest among its members, 0
when none ran. How often the header line itself ran is `tested`. A count
of 0 is not an observation of the step.

The recorder traces the main thread. One line event cannot distinguish
several simple statements on that line. An early return can skip the rest.
Line tracing cannot always tell testing a header from entering what it
guards. An arm with no statement in the graph (`except ValueError: pass`)
or a statement sharing a line with a condition, loop or `with` header
can read `unproven: true`. This includes the last line of a continued
header. The overlay can say so even when the event was recorded on the
parent. An `else` or a `finally` with no statement in the graph has no
observation of its own.

`runs.EntryEvidence` distinguishes a miss from a gap. A positive count
that establishes entry is evidence the step ran. A watched zero or a
line trace of the step's file with no hit can establish a miss. An
ambiguous hit, a step absent from the run's graph or a partial record
silent about the step cannot. A check, a rule, a plan and a request's
account of the change all use that distinction. Whether the recorded
*values* can be compared is a separate question (§7).

On import the store adds `link {state, graphVersion, reason}`:

- `exact` - the record names a graph version that is in the store;
- `by-code` - no version named, but its `contentDigest` matches exactly one
  analyzed version;
- `unlinked` - anything else. Kept, listed separately, never overlaid.

The importer records artifact `available` and `resolvedPath` at import time.
It tries to resolve each `locator` to a node id. A match carries
`resolvedBy: locator`. An unresolved observation can have `unknownNode: true`. A step
has one observation, with `count` and what all its executions recorded: a
record with two observations of the same step is refused (`run-invalid`),
since keeping one would drop what the other holds. Per node,
the overlay state is `observed`, `not-executed` (a traced file, or an arm
whose recorded test shows its body did not run), or `unobserved`. The
`unproven` flag takes precedence over the mark for that state.

A run header uses `observations` and `failedObservations` as counts. `entry`
is the key, `graphVersion` comes from the link and `coverage` is the mode.
In a bundle `mine` includes the entry's runs and unlinked runs. `applies`
requires a matching graph or one contained in this project graph. An overlay
names both `runGraphVersion` and the displayed `graphVersion`. If it cannot
apply, it gives a `reason` and empty `nodes`. Otherwise it returns `status`,
`coverage`, `nodes` and a `summary` counting display states and failures.
A failed test of an arm can appear as an observation with a zero body count.
The `evidence` command needs positive, unambiguous entry for its aggregate
`observed` state. It reports `not-executed` only if all current overlays
show a miss. Otherwise it reports `unobserved`.

## 5. Review record `flowreview.review/1`

```
schema, id, entry, target{type: node|edge|graph|run, id, label?, path?, previousIds[]?},
graphVersion (written for), author: human:<name>|ai:<name>, createdAt, updatedAt,
kind: decision|question|issue|assumption|experiment|conclusion|expectation|ai_inference|note|request,
status: open|confirmed|resolved|superseded, proposed, provenance: human|human_confirmed|ai_inference,
content, evidence[], anchor{codeDigest, implDigest, paramsDigest, importsDigest?, importsAllDigest?,
                            path, label, kind, file, line, code},
link{state: attached|needs_relink|orphaned, graphVersion, targetChanged, innerChanged?, candidates[]?, reason?},
confirmedBy?, confirmedAt?, history[]
```

A node anchor keeps up to 600 characters of code. An edge anchor keeps
`kind`, `from`, `to` and `label`. Other targets can omit node fields.
Only a person can set `confirmed` (`--human`, passed by the extension on an
explicit click). AI-authored decisions, conclusions and expectations are
stored as `proposed`.

Experiments (`flowreview.experiment/1`): `{schema, id, entry, node, nodeLabel,
graphVersion, anchor, author, createdAt, updatedAt, history[], title, replace,
keepFixed, criteria, runA, runB, expectation{text, confirmedBy, confirmedAt,
run}, status: planned|runs-attached|confirmed}`. A confirmed expectation
exports as `flowreview.regression-check/1`: the inputs and parameters of the
expected run, the node's expected output digests, the result, and who confirmed
it. The export contains `schema`, `id`, `title`, `entry`, `node`,
`graphVersion`, `given {inputs, params, environment, keepFixed}`, `expect
{statement, nodeOutputs, result, criteria}`, `basis {experiment, run,
confirmedBy, confirmedAt}`, `scope` and `createdAt`. It runs nothing.

## 5a. Change requests

A review record with `kind: "request"` asks for a behaviour to change. Its
content is what the step should do instead. It carries
`request {handoffs[{at, to, by, task, files?, filesAt?}], reports[{at, by,
content, graphVersion}], contentDigest?, verification?, scope{flow, name, flowDigest, flowImports?}}`. An
assistant's request is
`proposed`. Only a person changes its status: `resolved` means accepted,
`superseded` withdrawn; an assistant that tries gets `human-required`.

Where a request stands is never stored. It is computed from the record, the
current graph and the runs of that graph (`bundle.requests[<id>]`,
`request list`, `status`):

| `state` | Meaning |
|---|---|
| `asked` | nobody has acted on it |
| `handed` | a person gave it to an assistant (`handoffs`) |
| `reported` | somebody reported on it, and the step is as it was |
| `nearby` | the steps of the function around it differ from `scope.flowDigest`; the step itself does not |
| `changed` | the step's code, parameters, contents or import bindings differ from the record's anchor |
| `observed` | changed, and a run of the current graph version observed the step (`observedIn`, the latest last) |
| `accepted` / `withdrawn` | closed by a person |
| `lost` | the step cannot be found in the current graph |

What a request is seen in are the runs somebody set up to look at. A check
or a rule that was run again (`madeFor`) says whether that check or rule
holds; it is made with the call that was kept for it, a rule's second call
with other input on purpose, and nobody chose it to see what this change
did. Such a run is in the list of runs and in the history of its check or
rule, and it is absent from `observedIn`, `notReachedIn`, `unprovenIn` and `effect`
(`runs.for_requests`).

For a changed step with no observation, the bundle and `request show`
name successful runs of the current graph under `notReachedIn` where the
record shows a miss and `unprovenIn` where it cannot say (§4).
`observedFailed` names the observing runs that failed, and
`onlyInFailedRuns: true` says no other run observed the step: it ran, and it
was not seen to work. The canvas then offers to record a run, not to accept.
`request list` and the open requests in `status.entries[]` carry the same
run ids and failure flags.

An open request's state also carries `since {from, to, steps[{id, status,
label, file, line, reasons}], more}`: every step that differs between the
graph the request was made on and the current one, when both are of the same
entry and the old one is still in the store. When other requests were
carried out between the same two graphs, each step says whose change it is:
`own: true`, or `by [request ids]`, and `since.others` counts the steps that
are another request's. A changed step belongs to the request that is about
it; one that no request is about belongs to the request whose step holds it
(what the step contains and what it calls). Another request counts when it
is not withdrawn, is no longer as asked on the current graph, and was not
closed before this one was made. Where runs of the current graph are on
record, each step that was not removed carries `reached`: true when a run
observed it, false when the successful runs all show a miss, absent when
there are none or entry remains uncertain. `since.unreached` counts the steps of the
request, or of nobody, that are known not to have been reached.

Where the step asked about or the function around it has changed, the state
also carries `effect`: what the change did to the values, read off two runs
(`python/flowreview/effect.py`). `graphBefore` and `graphAfter` identify the
versions. `before` and `after` hold run headers when available. Without a named `beforeRun`, it prefers
a matching recorded call, an `after` that reached the step and, within
those choices, more recent runs. It can show a run that missed. With
`sameCall: false`, `callDiffers[{kind, name, before, after}]` gives the
differences (`param`, `input`, `file` or `folder`). Neither run is ever
a check or a rule run again. `missing`
(`before`, `after`, `both`, `graph`) stands in for the rest when a run or
the old graph is not on record. If a pinned record no longer fits,
`missing: "both"` and `unfit` explain why there is no comparison.
`stale: true` warns that the later run used different source or that
source changed during recording. A comparison includes these fields.

- `moved[{id, label, kind, in, file, line, gone, state, relation,
  values[{name, before, after, beyond?, later?}], moreValues, untraced?, unproven?}]`:
  the steps that recorded something else, one group for each function (`in`),
  in the order of the run. `state` is `different`, `only-before` or
  `only-after`. On the last two, `unproven: true` means the other run
  cannot say whether the step was entered. `untraced: true` says it did
  not trace that file.
  Values are text, cut to the part in which the two differ; `beyond` says
  they read the same as far as the recorder kept them (`"elements"`: two
  arrays of one shape and range); `later: true` marks a value that was the
  same the first time and differs in a later execution (`before` and `after`
  are then the last values kept, or null when none was). A function as a
  whole is not listed beside its return step.
- `relation`: `target` (the step the request is about), `changed` (another
  step whose code differs), `follows` (the graph leads there from a changed
  step: it takes values from one, is inside one, is called with them, or is
  the call of a function that holds one; or it comes after a branch or loop
  that was reached, and only how often it ran differs) or `elsewhere` (the
  graph shows no way from the change to it).
- `counts {same, different, onlyBefore, onlyAfter, notComparable, noValues,
  elsewhere}` (`noValues`: steps that record nothing and ran as often in
  both, which is neither agreement nor a gap), `target {id, state, untraced?, unproven?,
  gone?}`, `result {state, before, after, kind?}` (`not-comparable` when the two
  were recorded with different digest formats), `status {before, after}`,
  `more` (steps left out of `moved`: another request's first, then
  `follows`) with `moreBy {relation: count}`. When `result.kind` is
  `exit`, the two values are exit codes. Equal codes say nothing about
  the contents of output files.
- With other requests carried out between the same two runs: `relation:
  other` and `by [request ids]` on a step the graph leads to from another
  request's change and not from this one's (`theirStep: true` when it is the
  step that request changed); `also [request ids]` on a `target` or `follows`
  step that another request's change leads to as well; `together [{id, label,
  content, steps}]` names those requests, and `counts.other` their steps.

`elsewhere` is where to look, not a verdict: data flow is by variable name
inside one function. `request effect <id>` returns the same with `text`.

Handing a request on (`request handoff`) also takes a note of the project's
files: `<store>/manifests/<id>.json`, `{schema: flowreview.files/1, id,
takenAt, files{path: [size, mtime_ns, digest|null]}, truncated}`. The store,
dot-folders and the folders the scan skips are left out; at most 20,000 files
are noted, and content is hashed up to 1 MiB a file and 64 MiB in all (size
and time stand in beyond that). One note serves all the requests handed on
together; each handoff item carries `files: <manifest id>`, and the first
handoff that took a note stays the baseline (`state.manifest`). The state of
a request somebody has acted on (`reported`, `nearby`, `changed`, `observed`,
`lost`) then carries, on the current graph, `files {since, manifest,
added[], removed[], changed[], source[], byRun{path: runId}, afterRun{path:
runId}, open, count, more, truncated, unread[], unreadCount, bySizeAndTime}`:
what differs on disk from the note. `source` are files the graph reads
(their changes show as steps); `added`, `removed` and `changed` are the rest,
40 named at most; `byRun` gives for a path the recorded run that wrote it
since, when the file still is as that run left it (`files.state` of the
run), and `afterRun` the run that wrote it when it was changed again
afterwards; `open` counts the files no run accounts for, those included. A
file rewritten with the same content is not a change. What could not be
compared is said: `unread` (folders or files that could not be read, then or
now, with `unreadCount`), `bySizeAndTime` (files too large to hash, compared
by size and time), `truncated` (more files than are noted). "Nothing else
differs" is said only of what was compared. Several handoffs can share one manifest file. The comparison uses the
time of this request's first handoff with a manifest (`filesAt` on that
handoff and `manifestAt` in the state).

**What will settle a request** (`python/flowreview/plan.py`). A person
can say what they will look at when they ask (`request add`), or set,
revise or remove it while the request is open, even after handoff
(`request plan`). Only a person says it (`human-required` otherwise).
The record keeps `request.verification {beforeRun?, beforeCall?, beforeScenario?, scenarios[]?, scenario?, rules[],
checks[], by, at}` and notes `planned` or `unplanned` in its history.
Naming nothing takes the plan away. `beforeRun` is a run somebody set up
on the entry and graph the request was asked on. It ended well and says
what it was called
with in the shape the entry takes: `{args, kwargs}` for a function, `{argv}`
for a script (`plan-invalid` for a check or rule run again, a failed run, a
run of another entry or graph, a run without such a call). A request keeps
the digest of the text it was asked on (`request.contentDigest`), and the
run from before must be a run of that text: two texts can have one graph (a
name bound at module level) and behave differently. A request made before
that was kept is held to the graph only. A request with a plan is moved to
another step (`review relink`) by a person only. Resetting the anchor at
the same id also needs a person if the statement changed. A missing run
id gives `run-missing`.

A plan can name several scenarios (§5d). Each id must name a distinct,
whole scenario of this entry in this store. A duplicate, missing or
invalid choice gives `plan-invalid`. Repeat `--scenario ID` on `request add`
or `request plan`. The store keeps the ordered ids in `scenarios`. An
older `scenario` reads as a list of one. The saved and computed plans
also include the singular field when there is exactly one.
If saved choices disagree, repeat an id or have the wrong shape,
`damagedChoices: true` leaves the scenario items open as `damaged`.
The plan shows the recognizable ids or `?`. Save the plan again to repair it.

There is at most one comparison pair. A named run takes precedence.
When scenarios are named, the run must have been recorded here without
an input waiver or a change of source during recording. Otherwise a plan
can also name an imported run. With no explicit choice, the model examines
each scenario's last run at save time. It takes the first eligible one.
First means command-line order, stdin list order or the order of ticking
the boxes under *Run these scenarios after the change*. Unticking and
ticking again puts a choice last. The summary shows the order. No earlier
run of that scenario is tried. Both commands return `plan.beforeRun`.
`beforeScenario` identifies the scenario that supplied it automatically.
New plans save a digest of the call and starting folder in `beforeCall`.
Replacing the record with a different call or folder makes it unfit.
If no run fits, it is null and both comparison items are absent.
A later replay leaves this choice in place. Replacing the plan without
`--before` chooses again. The canvas keeps the displayed run until cleared.

A scenario need not require the requested step. Each available scenario
gets its own command and item. The first matching call and starting folder
can also supply the comparison. The `after` item names that route in
`replayScenario`. Until a run is found, `scenario` also names that route.
With a run, `scenario` names the selected scenario actually replayed, if any.
An ordinary recording has no such credit. `matches` counts candidates
when more than one matched the call.
If the available calls or folders all differ, `plan.separate: true` means
the pair needs its own `--like <beforeRun>`. One scenario then needs two
recordings in all. Use `--like=-id` for an id starting with a dash.
The usual input and reach tests still apply.
The task identifies which item each command supplies. *Record it…* on
each item starts that recording after confirmation. *Show scenario*
opens the corresponding row. Keeping another scenario under the same
title gives it a different id.

On stdin the plan fields are `scenarios` (an array of ids, or use
`scenario` for a single id), `before`, `rules` and `checks`
alongside the other fields of the command. The saved name of `before`
is `beforeRun`. Leaving all four choices empty on `request plan` removes
the plan. A single `request add` validates its plan before saving
anything. The canvas saves the request and then the plan. If the second
call fails, it keeps the request and stops before handing it on.

Where it stands is computed, like the state: an open request's state carries
`plan {beforeRun, beforeScenario?, scenarios[], scenario?, damagedChoices?, separate?, rules, checks, by, at, items[], open, settled}`, one item
for each thing that was named:

| `kind` | `ok` when | `state` |
|---|---|---|
| `change` | the step differs from when it was asked | `changed`, else the request's state (`asked`, `handed`, `reported`, `nearby`), `lost` |
| `before` | the run is in the store and still one a change can be set against (it is looked at again each time) | `kept` (with `run`, `label`, `call`), `missing`, `unfit` (with `reason`: the record is not as it was when it was named) |
| `after` | a run of the current graph and entry, recorded here on the current source, called as `beforeRun` was on the same input, ended well and reached the step, outside a check or rule replay | `recorded` (with `run`, `label`), `waiting` (the graph or step has not changed, or the step is lost), `none`, `failed`, `imported`, `other-input` (with `differs[{kind: input\|file\|folder, name, before, after}]`), `unproven` (§4), `not-reached`, `stale`, `analysis-failed`, `no-before` |
| `scenario` | the scenario's listing reads `ok` (§5d) | the listed state, `removed` or `damaged` |
| `rule` | the rule holds on the code as it is (§5c) | the rule's state, `removed` |
| `check` | the check passes on the code as it is (§5b) | the check's state, `removed` |

`open` counts the items that are not ok; `settled` is `open == 0`. A plan is
said of the program as it is and of the request's own entry: in a bundle of
an earlier graph, or of another entry whose graph holds the step too, it is
the plan as it stands on the current graph of its entry, with `of {entry,
graphVersion}` saying so. "Called as" means the same `call` (the order of
the keys of an argument included; the order of `args` and `kwargs` in the
record is not part of it), a call that was written down as one in both
records, and nothing on record that
tells the two starts apart (`plan.started_differently`, which `effect` uses
for `sameCall` too). Differences in a named input (including a word or a
folder path), a file both read and neither wrote, or a file one read and
the other looked for in vain give `other-input`. An equal full digest of
a named input outweighs a change of time. A different working folder
counts as `folder` named `cwd`. Two listings of a folder are compared by
digest when they excluded the same written names. A run allowed through
on changed files differs from the run the scenario was kept from
(`changedInputs`, `scenarioBasis`, §4). A run during which its source
moved (`sourceMoved`) is not taken as the run after the change, and
neither is one that loaded code outside the graph (`files.code`) which is
no longer what it was: the plan is then not settled, or no longer. A
run that did not say what it read says nothing about it. A run of this version that
reached the step and was called another way makes the request `observed` and
leaves `after` at `none` if no call matched. A record marked `origin:
import` cannot count as `after`. Older records without an origin are
treated as local. With `beforeRun` named, `effect` uses that run and the
candidate chosen by `plan.after_run` (`effect.planned`). It can show a
candidate the plan declines, with the reason on the item. `missing:
"after"` means there was no candidate.

The `scenario` item carries `scenario` (the id), `title`, `ok`, `state`
and, for a listed scenario, `steps` (how many), `problems` from readiness
and the last `run` id if there is one. It includes `notKnown`, `notReached`,
`changedInputs`, `waived` and `sourceMoved` where they apply. An imported
basis with no local result is marked `imported` when its record is there.
A missing or damaged scenario stays in the plan, open, under its id.
A change to the files since a good run can leave its tick in place and
prevent the next run. Even a waiver with no detected difference prevents that tick.
All open requests naming an id share the scenario's latest result and the
steps still required. Dropping the last step leaves the call. There is no
handoff time cutoff. A replay before handoff can count. A later edit can
reopen a settled plan. Closing one request removes its computed plan and
leaves its saved choices and the other requests alone.

A person can accept with items still open. Both acceptance actions show
what remains beside the buttons. On resolution the model reads the plan
again under the writer lock. The status event in `history[]` keeps
`openAtAcceptance`, the array of unsatisfied plan items, empty for a
settled plan. Each later acceptance has its own event.

A scenario, check or rule can retain a result after a run file is lost.
Its listing and plan item then carry `historical: true`. For a rule,
either missing run suffices. The saved result still counts if otherwise
current. The listing derives this flag from missing files. A saved flag
cannot hide a contradiction in an available record. The canvas says
the run cannot be opened and omits the link or comparison button.
The pair itself still requires both records.

`request list` carries the plan too. The task (`request show`) lists each
item under "What the person said will settle this request". For each named
scenario both the task and *Record it…* use `flowreview_record.py
--scenario <id>`. The host checks the files and asks first. Any run that
meets the ordinary `after` rule still counts there. If it leaves the
scenario stale, the plan can still offer *Record it…* for that scenario. If the named scenario
is gone or damaged the task leaves that choice to the person. Without a
scenario the command is `--like <beforeRun>` when that run is still fit.
Several requests in one task carry `plans {<id>: plan}`. They share one
command per scenario. The task marks historical rules even outside a plan.
A settled plan
says the evidence is there to look at. Only a person accepts the request.

`request show <id>` returns the record, `state`, `plan` and `text`: what an
assistant needs to act on it (the request, the step with its source location
and code, what it reads and writes, where its values come from and go, the
records a person confirmed on the step, what holds it and its data
neighbours, and how the change will be checked). A report is an account. It
changes the state only from `handed` or `asked` to `reported`.

## 5b. Checks `flowreview.checks/1`

`<store>/checks.json` holds `{schema, checks: [{id, title, statement, entry, node{id,
label, file, line}, call{args, kwargs} | {argv}, cwd?, createdAt?, expect{outputs{name:
{digest, repr, type}}, lastOutputs{name: {…, execution}}?, outputEvidence?,
count, tested?, result}, basis{run, graphVersion, confirmedBy, confirmedAt,
request?}, lastRun}]}`.

A check keeps a behaviour a person accepted: what one run observed for one
step, with the call that run was started with (a run record carries `call`).
Only a person makes or removes one (`human-required` otherwise). It takes
a run linked to a graph of the selected entry with a replayable call.
A missing graph gives `run-unlinked`, a wrong entry or unusable call
`check-invalid`, a step without evidence of entry `not-observed` and a
failed run or failed observation `run-failed`.

Running a check executes the project's code, so the query command does not do
it. `flowreview_record.py --root R [--store S] --check <id>|all` calls the
entry in its saved folder as `call` says, imports the run (marked `madeFor
{kind: "check", id}`), and writes `lastRun {status, runId, graphVersion,
contentDigest, at, reason?, diffs[{name, expected, got, later?}], error?,
code?, moreCode?, sourceMoved?, reachVerified?}`.
With `all`, each check is made in an interpreter of its own, as its call was
when it was first made: what one check left in a module is not there for the
next. The step as accepted
and the step as it ran now are compared as two observations are (§7): `pass`
(the same, over every execution), `fail` (a difference is known),
`not-comparable` (not enough was recorded to say: an expectation from before
`outputEvidence`, a value without a digest, another digest format),
`not-reached` (a demonstrated miss), `unproven` (the run does not show
whether the step was entered) or `error` (the run failed). `later: true`
on a diff marks a value that agrees the first time
and differs later; `expected` and `got` are then the last values kept, where
both are of the same execution, and absent otherwise. See §8 for exit codes.

`check show` returns the saved record. `check list` and `bundle.checks`
add `currentGraph` and `state`. For a pass, failure or miss the listing
checks available records even with `reachVerified`. It checks the entry,
call, folder, source and step evidence. With all records present it checks
the comparison again. An unsupported comparison reads
`not-comparable` and an unsupported miss `unproven`. The historical result
stays in the store. Otherwise the state is the last status, `not-run` or
`stale`. A last result is stale (for a check and for a rule alike,
`checks.freshness`) when it does not speak for the program as it is: the
entry's source no longer analyzes (`lastError`); or the result is of another
graph version than the entry's current one; or it is of the same graph and a
file of the flow reads differently than when it ran (`lastRun.contentDigest`
against the content digest of the entry's current version); or a Python
file of the project that the run loaded and the graph does not hold is not
what it was (`lastRun.code`, the run's `files.code` of §4, against the
files on disk: by digest, or by size and time where there is none; a file
that is gone counts); or the run was made while its source moved
(`lastRun.sourceMoved`, §8: stale from the start). A step that is a group
(a stage somebody made) is observed through its members, here as
everywhere (§5d): a check or a rule on one compares what there is to
compare and says "not comparable" where the group has no values of its
own. The graph does not see everything a file does (a
name bound at module level, say) nor every file that runs (a module
reached through `getattr` or `importlib`, a base class, a decorator), so a
pass on other text is a pass of something else. This makes a pass stale
after an edit that changed nothing, too; it costs one more run.

When a person accepts a change request and keeps it as a check, the check is
made from the run they were shown (`acceptRequest` carries its id): the run
whose values the request lists, or the run that is on the graph. With no run
named nothing is kept, and none is picked for them: the latest run may be
one nobody has looked at. A run that did not observe the step on this
version, or failed, is refused. In each case the request stays open.

## 5c. Rules `flowreview.rules/1`

A check remembers what one step produced for one call; it cannot say what
was meant. A rule is a statement about the behaviour itself, between two
calls: *between these two calls, this step must record the same* (or: *must
record something else*). "Rows held out for testing never change what is
fitted" is one: call the flow with the data as it is and with other values
in the held-out rows, and the step that fits must record the same.

`<store>/rules.json`: `{schema, rules: [{id ("rl_…"), statement, title,
entry, node{id, label, file, line}, expect: same|differs, outputs[]?,
calls{a, b}, cwds{a, b}?, differs[{kind: "param", name, a, b}], basis{runs[a, b],
graphVersion, confirmedBy, confirmedAt, outputs[], request?}, createdAt,
lastRun}]}`.

- Only a person makes or removes one (`human-required` otherwise), from two
  runs in the store that are of one graph version and one entry, did not
  fail, both observed the step, both say what the entry was called with,
  have equal recorded source digests (two older records can both lack
  one) and were started with different calls. Argument order counts.
  A difference in the contents of a file alone gives `rule-invalid`.
- A rule is about the outputs it names (`outputs`), or else about every
  output the step has been seen to write: those of the two runs it was
  stated on (`basis.outputs`) and those accumulated in `lastRun.outputs`.
  An unsuccessful comparison does not erase earlier names. If an output
  disappears and the remaining evidence cannot establish the relation,
  the result is `not-comparable`.
- It is evaluated at once on those two runs, so it has a `lastRun` from the
  start, and it may fail from the start. Then it is a requirement: the
  canvas offers to ask for a change on the step, and the task for an
  assistant (`request show`) lists every rule of the flow with how it
  stands.
- `lastRun {runs[a, b], graphVersion, contentDigest, outputs[]?, at, status,
  reason, diffs[{name, kind, state, a, b}], code?, moreCode?, sourceMoved?,
  reachVerified?, observations?}`. New comparisons keep two digests of
  the step observations in `observations`. This lets the listing check
  a surviving record for changed values when the other is missing.
  Older comparisons lack those digests. `status` is `pass`, `fail`,
  `not-comparable` (gaps alone establish neither relation; or the two calls
  ran on different graph versions, or on one graph and different source
  text, including a recorded difference in loaded code outside the graph),
  `not-reached`, `unproven` or `error`. A demonstrated miss on either side
  takes precedence over uncertain entry on the other. The reason names
  the sides. `kind` is `first`, `later`, `count`,
  `status` or `missing`; for `later`, `a` and `b` are the last values kept
  on each side where both are of the same execution, and null otherwise.
- `flowreview_record.py --root R [--store S] --rule <id>|all` makes both
  calls, each in its saved folder in a fresh interpreter, imports both runs
  (labelled `rule: <title> (A)` and `(B)`, marked `madeFor {kind: "rule",
  id, side}`), compares the new A with the new B and writes `lastRun`. It
  prints one line for each rule. See §8 for exit codes.
- `rule show` returns the saved record. `rule list` and `bundle.rules`
  add `state` and `currentGraph` and check older results as in §5b.
- The task for an assistant names each rule of its flows with the command
  that runs it, `--rule <id>`, and not `--rule all`: that would run the
  rules of every flow in the store, and with them code the task is not
  about.

A rule that holds is evidence about these two calls and no others.

## 5d. Scenarios `flowreview.scenarios/1`

Getting one useful run of a real project takes work: the right call, the
folder to start in, the data. A scenario keeps that work. A person keeps a
run under a name, and the recorder makes the same call again, in the same
folder, on the same input files, on the source as it is now. A scenario
answers two questions and keeps them apart: are the files it needs still
what they were, and which of the steps it is kept for did its last run
reach. It is a recipe, not a claim: reaching a step says nothing about
whether what the step did is right. That is what a check (§5b) and a rule
(§5c) are for.

`<store>/scenarios.json`: `{schema, scenarios: [{id ("sc_" + 10 hex), title,
entry, call{args, kwargs} | {argv}, cwd, inputs{name: {path, bytes, digest}
| {path, folder: true} | {value}}, reads{path: [size, mtime_ns, digest|null]
| null}, unwatched?, listened?, folders{path: {names, digest, wrote[]}}?,
unwatchedFolders?, mustReach[{id, label, file, line, code?, members?}], basis{run,
graphVersion, by, at}, createdAt, lastRun}]}`. It is written under the lock
of the review records. A store in which no scenario was ever kept has no
such file; after the last one is removed it holds an empty list.

The rule of this section: a scenario says what its record shows, and where
the record does not show, it says "not known" and never "reached", "ok" or
"ready".

- Only a person keeps or removes one (`human-required` otherwise), from a
  run in the store (`run-missing`) that is tied to a graph of its entry
  (`run-unlinked`), ended well, is not a check or a rule run again, and says
  what the entry was called with in a way that can be made again
  (`scenario-invalid` otherwise, as for a blank title). Removing one leaves
  its runs in the store.
- The same run is not kept twice for the same steps (`scenario-invalid`,
  naming the scenario that has it).
- `call` is the run's, key order kept. `cwd` is the folder the run was
  started in as in §4 (null for the project itself). `inputs`
  are what the run named with `--input`, by their path from that folder: a
  file (looked at by its digest), a folder (`folder: true`: only looked
  for), or a word that names neither (`value`: not looked for).
- What it watches, all taken from what the recorder heard of the run it was
  kept from (§4, `files`), inside the project and outside the store:
  - `reads`: the files the run opened and did not write or replace, as they
    were when it read them (the names of `files.read` that have a state and
    are not in `files.written`), and with `null` the files it looked for
    that were not there (`files.absent`): one that is there now changes
    what the run reads;
  - `folders`: the folders the run listed, each by the digest of its names
    when first listed, leaving out the names the run itself wrote there
    (`wrote`): a file added to a folder the run went through is a change.
    A later run of the scenario that makes another name there (a numbered
    output) adds that name to `wrote`; the digest of the names that were
    there stays as it was kept, also after a run on changed files;
  - `unwatched` counts reads without retained states, omitted absent names
    and unusable read evidence. `unwatchedFolders` counts listings without
    comparable evidence. Neither counts activity the recorder never heard.
    `listened: false` means the run has no `files` record. Each
    is there only when it applies.

  What the recorder does not hear (a library reading in native code,
  another process) is not there: a scenario can be ready while a file it
  does not know of has changed. It keeps neither the interpreter nor its
  packages nor the environment.
- `mustReach` are steps of the run's graph that the run reached (a count of
  zero is not reaching; `scenario-invalid` for a step it did not reach or
  that is not in that graph). A group, the analyzer's or a stage somebody
  made, is reached when one of its members is; an `elif` or `except` arm
  when its body is, not when its header line was tested. It may be empty:
  then it is kept as a way to run only. Each step keeps `code`, the digest
  of its statement when it was kept: a node's id is a place (the names in
  the statement and the blocks around it), and after an edit another
  statement can stand in that place. A group has no code of its own: it
  keeps `members`, a digest of the statements inside it, in order and at
  any depth, since a stage keeps its id while a statement inside it
  changes. A step whose observation is `unproven` (§4) is not one the run
  reached and cannot be kept.
- A run answers, for each step of `mustReach`, one of three. **Reached**:
  the id is in the run's graph, the statement there is the one that was
  kept, and the run observed it. **Not reached**: the id is there with the
  statement that was kept, and the run did not observe it. **Not known**:
  the id is not in the run's graph (`why: "gone"`), or the statement under
  it is another one than was kept (`why: "changed"`; whether it is the kept
  statement edited or another that took its place, the record cannot
  tell), or the trace cannot establish entry (`why: "unproven"`, §4).
  Ambiguity takes precedence even for a replacement. The listing reports
  the change of statement separately. A step kept
  before `code` was kept is compared by its id alone.
- What a kept step is, a person can say, and only a person
  (`human-required` otherwise): `scenario step <id> --accept NODE` ("it is
  this step") makes the statement that stands under the id in the entry's
  current graph the kept step: its `label`, `file`, `line` and `code` (for
  a group its `members`) replace what was kept. `scenario step <id> --drop
  NODE` ("forget this step") takes the step out of `mustReach`; a scenario
  left with none is a way to run only. `scenario-invalid` for a node that
  is not a step of the scenario or, to accept, not in the current graph.
  After either, the answers are worked out anew if the original local
  run and its graph are still there and the id, entry, call, folder,
  status and source evidence agree. A check or rule replay cannot stand
  in for that run. The run's id, date, status, changed inputs and code
  stay. So a step that read "not known: the statement there is now …,
  which the run reached" reads reached without a new run, and one the run
  did not reach reads not reached: accepting does not make an answer.
  Nothing of the project is run. If the evidence is unavailable, accepting
  leaves the answers as they were and dropping removes that step's answer.
  Both answer as `scenario show <id>` does. The response includes
  `requests`, an array of open request ids naming this scenario.
  `scenario remove` returns `removed` and the same list. Before dropping
  a step or removing a scenario, the host asks how to proceed and gives
  the current count. A decision applies to all those plans. For an unchanged `unproven` step
  the canvas offers *Forget this step*. The command can accept an existing
  current step, but cannot make an ambiguous trace establish entry.
- `lastRun {runId, status: ok|failed, graphVersion, contentDigest, at,
  reached[], notReached[], notKnown[{id, why, label?, file?, line?,
  reached?}], changedInputs[]?, waived?, code{}?, moreCode?, sourceMoved?, error?}`
  is replaced by each run
  made with `--scenario`. `at` is when that run started. For `why:
  "changed"`, `label`, `file`, `line` are of the statement now under the id
  and `reached` says whether the run observed that one. `changedInputs` are
  the problems a run with `--changed-inputs` was allowed to run with (§8):
  such a run is the scenario's last run and does not speak for the scenario
  as kept. `code` are the project's Python files the run loaded that its
  graph does not hold (§4 `files.code`), kept so that an edit to one of
  them makes the result stale; `moreCode` counts those the run record does
  not hold, and the text says that their changes cannot be seen.
  `sourceMoved` is the run's (§8): such a result is stale from the start.
  A scenario starts with what the run it was
  kept from shows; one kept from a record that was handed in from a file
  (`origin: import`) starts with `lastRun: null`: such a record does not
  show that the code ran here. A missing run file can leave a historical
  summary in place. When a record exists, the listing checks successful
  summaries against it. A different scenario's replay can serve as the
  original run kept here. It cannot replace this scenario's own replay.
  A conflicting call, entry, version or imported run
  gives `not-run`. A recorded waiver or source change still counts. Silence
  in a partial record cannot prove a kept step ran or was missed.
- `scenario list [--entry E]`, `scenario show <id>` (with `text`: the same
  for a person or an assistant to read) and `bundle.scenarios` add:
  - `state`, the first of these that applies: `not-run`; `stale` when the
    last run does not speak for the program as the store last read it (as
    for a check, §5b: another graph, other source text, a source that no
    longer analyses, source movement or a change to `lastRun.code`).
    A step previously reached that is gone or differs can also make the
    result stale even at the same graph version. Next come `failed`,
    `other-files` (the last run has `changedInputs`), `waived` (the option
    was given without a detected difference), `not-reached` (a known
    miss), `not-known` (no miss and at least one unknown) and `ok`.
    Graph and text are as of the latest analysis. Automatic refresh on
    save needs an open canvas and `refreshOnSave`. Recorded loaded code
    is checked separately on disk.
  - `mustReach[i].lost: true` for a step that is not in the entry's current
    graph, and `changed: true` with `now {label, file, line}` for one whose
    place holds another statement there than was kept (the stored record
    keeps where and what the step was). A step offered for acceptance
    carries `replacement`, a digest of the current statement or group.
    The canvas returns it on stdin. The model checks it under the lock
    and refuses a later edit (`scenario-invalid`).
  - `readiness {ready, problems[{kind, name, was, now}], bySize?[name]}`, from the files
    on disk alone: nothing of the project is imported or run. `kind` is
    `entry-missing`, `cwd-missing`, `input-missing`, `input-changed` (by
    digest; `name` is the input's name), `file-missing`, `file-changed`
    (a file of `reads`, by its path: by digest where both have one, else by
    size and time; not by size and time when it is a named input whose
    digest was just found equal), `file-appeared` (a file that was looked
    for and was not there is there now), `folder-missing` or
    `folder-changed` (a folder of `folders`: its names, without those the
    run wrote, are not the ones it had). `was` and `now` are short words
    for a person.

  `state` and `readiness` are two facts: the last run may have reached
  everything (`ok`) and a file may have changed since (`ready: false`).
  The ordinary listing defers hashing same-size named files over 1 MiB.
  It names them in `bySize`. `scenario show <id> --thorough`, like replay,
  hashes existing named files whose sizes still match. A missing file
  or a different size needs no digest. The thorough answer has no
  `bySize`. The host asks for it before typing a scenario's command.
- `flowreview_record.py --root R [--store S] --scenario <id>` runs it (§8).
  The run is an ordinary run somebody set up: `origin: recorder`, no
  `madeFor`, `scenario: <id>`, labelled with the scenario's title unless
  given another. A plan can name the scenario (§5a). Its item takes the
  listed state. For an edited step, *Show scenario* leads to the row in
  Runs. It says what the last run did at the replacement when the trace
  can tell. *It is this step* can settle the plan on that same run.
  A step the run missed still reads missed. Neither action accepts a request.
- `scenarios.json` is read with care, since it travels with a store (a
  merge, a clone, an edit by hand). A record is whole when its `id` is
  `sc_` and ten lower-case hex digits, `title` and `entry` are strings and
  the call is replayable. Inputs must be words or usable paths. `reads`
  maps relative project paths to null or `[size, mtime_ns, digest|null]`.
  `folders` maps such paths to `{names, digest, wrote[]}`. `mustReach`
  lists steps with `id`, `label`, `file` and `line` and no id twice.
  The `entry` must be one the store knows,
  and `lastRun`, when there is one, a result the recorder could have
  written: a status of its two, one answer for each kept step and none
  twice, and each `notKnown` with one of the three reasons and what that
  reason carries. Only whole records are listed, shown, run or put into
  a task; one that is not is left in the file as it is (adding, removing
  and noting a result write the others around it) and is reported:
  `scenario list` returns `scenariosDamaged [{index, id, problem}]`,
  as does the bundle when any are damaged. Two otherwise whole records
  with the same id are both damaged. Asking for an unavailable id gives
  `scenario-missing`, or `scenario-invalid` for an unregistered entry.
- `request show` returns `scenarios` (those of the request's entry; of
  several requests, each once) and says them in its text under "Ways to run
  this flow that a person kept". The extension adds the line that runs
  each. An assistant is not told how to run one on files that changed: that
  is the person's to decide.

## 5e. The quick check of a change

`check-change` starts from a change in Git, whoever made it. It needs no graph,
no request and no run. Both versions are read, function by function; nothing is
executed from the project, checked out or written. Git runs without optional
locks, hooks, filters or an external diff program, and fetches nothing. The
person's own Git settings hold (line ends, trusted folders); of a filter that any
configuration names, Git LFS included, the program is not started.

```
check-change [--since REF] [--until REF] [--asked FILE|-] [--report FILE|-] [--against PATH…] [--lang zh] [--text] [--exit-code]
check-change --flows […]
check-change --from seen|start|asked|auto […]
check-change --mark seen|start [--expect DIGEST]
check-change --commits
check-change --hook
explain list|set [--since REF] [--until REF] [--function KEY] [--author ai:NAME]
check-report FILE|- [--against PATH…] [--text] [--exit-code]
```

`--since` is the version to compare with (default `HEAD`), `--until` a later
commit to stop at (default: the folder as it is, including untracked files
unless Git ignores them). `--asked` is the task the change was made for, `--report`
what was said about it. With `--stdin` they can be given as `{"task": "…", "said": "…"}`.

**Moments.** A change can be held against how the folder stood at a moment instead of
against a commit. `--mark seen` keeps how it stands now: the person said they had
looked at it (agents do not pass this). `--mark start` is kept by the extension when a
window opens. `--from` compares with such a moment, or with the last message the hook
kept (`asked`); `auto` takes `seen`, else `start`, else `--since`. `since` then has
`moment` and `at`. A moment counts while the commit it was kept on is in the history
of what is checked out, or the branch it was kept on is still the one checked out (its commits were
written again: `--amend`, a rebase, also one that stopped half way); otherwise `moment-missing`. With
`auto` the comparison is then with the last commit, and `since.left` (`moment`, `at`) says which
moment did not count: what is committed already is not told, so the verdict is `unknown` where
it would be `holds`. Like the message of the hook it is one file
in the temporary folder of the system, for its owner only. With `--flows` the result has
`stands`, a digest of how the folder stood when it was checked; `--expect` with it refuses the mark
(`moved-on`) when something has changed since, because nobody has looked at that. If the digests
taken before and after the check differ, `stands` is null. A live check also has `code`, the
Python source digest used to avoid repeating a task on the same code. A moment can only
be compared with the working folder, so `--from` and `--until` together are refused.

```
{ "since": {"ref", "commit"}, "until": {"ref", "commit"},
  "verdict": "fails" | "unknown" | "holds", "summary": "…", "lead": "…" | null,
  "counts": {"wrong", "look", "unseen"},
  "files": [{"path", "status", "from"?, "untracked"?}],
  "functions": [{"key", "file", "line", "kind", "test", "change", "behaviour", "steps", "signature"?, "from"?, "count"?}],
  "findings": [{"level", "kind", "text", "file", "line", "function", "before"?, "after"?, "lines"?, "cell"?, "report"?: {"line"}, "task"?: {"line"}, "shown"?}],
  "impact": {"entries", "tests", "kept", "files": [{"path", "by"}]},
  "seen": {"ran", "of"},
  "tested"?: {"state": "current" | "stale", "passed", "failed", "errors", "skipped", "failing", "missing", "empty",
              "before"?: {test: "passed" | "same" | "other" | "unsteady" | "unknown"}, "own", "scope", "whole", "runner", "python", "at"},
  "answers"?: {"compared", "functions": [{"key", "file", "line", "state", "calls", "same", "differs", "many", "sure"?,
               "through"?, "reads"?, "examples"?: [{"test", "given": [[name, text]], "differences": [{"at", "before", "now"}]}]}],
               "why"?, "first"?, "cut"?} | {"other": true},
  "numbers"?: {"found", "missing", "short", "read", "unread", "values", "run"?},
  "flows"?: […], "ran"?: {…}, "stands"?: "…",
  "told": "the result as text" }
```

`change` of a function is `added`, `removed`, `changed`, `moved` (another name
or file; `from` says which), `renames` (it only follows the new name of a
function it calls), `text` (words, layout, type notes) or `imports`. `behaviour`
is false for a change that leaves the program the same. Each step has its
`change` (`added`, `removed`, `changed`, `moved`), its code `before` and `after`,
and the lines.

**The verdict.** `fails`: at least one finding of level `wrong`. `unknown`: none,
but something of level `unseen`. `holds`: neither. Findings of level `look` do
not decide the verdict; they are what a person would want to see first. Five kinds are the
exception, with which a change is `unknown` at best, though every step ran: `import-gone`,
`tests-fail-anew`, `tests-unsteady`, and the two that come from a run, `result-empty` and `run-fails`. A finding of
these last two is the `lead`, the first sentence of `summary`.
`--exit-code` ends with 4 for `fails`, 5 for `unknown`, 0 for `holds`; without
it the exit is 0. An error is 1.

| Level | Kinds |
|---|---|
| `wrong` | `syntax`, `import` (the project does not have it), `name` (nothing defines it), `attribute` (a module of the project does not have it), `call` (it does not fit the function it calls), `unpack` (a function gives back another number of values than a caller takes apart), `flow-unset` (a name is read and no way there sets it), `run-fails` (where runs are kept: the call of a kept run went through before the change and stops on this code; `look` where the error comes from outside, such as a missing file or library, or an input file is another one), `tests-fail` (tests of the project fail on this code, and were not seen to fail before the change), `kept-fails` (a kept check, rule or scenario failed on this code), `report-path` and `report-claim` (what the report says it added, changed or removed is not so), `report-tests` (tests pass, and there are none, or some failed when they were run on this code), `report-same` (the report says that the behaviour or the results stay the same, of the whole change, and the same call gives something else now, run with `--beside`, with the same input and the same result when it is repeated; `look` where one of these is not so or the sentence speaks of a part; `unseen` where nothing was run; or a changed function answers otherwise to the inputs of the tests, see `answers` below), `asked-same` (the task says of a function it names that it must stay as it is, and given the same inputs that function answers otherwise), `asked-not-to` (the task says plainly that it must stay, and it changed), `asked-missing` (the task says to add it, and it is not there) |
| `look` | `import-gone` (a file that was imported is gone or has another name, and an import of it is left; a library of that name may be meant, so it is not `wrong`, but the verdict is not `holds` either), in the code: `value`, `condition`, `signature`, `shift` (a value given by place lands in another argument), `guard` (a check that stopped the program is gone), `hidden-error` (an error is caught and dropped), `effect` (it writes, deletes, uses the network, reads the environment, starts a program), `random`, `machine-path` (a path of one computer), `stub`, `placeholder`, `unused-argument`, `unused-value`, `unused-function`, `unreachable`, `library`, `import-swapped`, `defined-twice` (the name of the new definition was in use in that scope: whoever calls the one that was there gets this one, and where a call does not fit it, that is `call`, `wrong`); of the tests: `tests-failed-before` (they fail on this code and failed before the change with the same words), `tests-fail-anew` (they failed before too, in another way: the words then are the `before` of the finding and the words now its `after`, for the first three), `tests-unsteady` (they failed in one run on this code and passed in another); of the runs: `result-empty` (the same call gave a value before and gives None, not a number or nothing now), `other-answer` (given the same inputs by the tests, a changed function answers otherwise than before the change: see `answers` below); of the data flow: `flow-unset`, `flow-unread`, `flow-input`, `flow-key`, `flow-back`, `flow-gap`; in tests: `test-removed`, `test-empty`, `test-skipped`, `test-fewer`, `test-hidden`, `test-expectation`, `test-replaced` (another test of the same name in the same scope is never run any more); in the report: `report-name`, `report-claim`, `report-unsaid` (it changed and nothing in the report names it: not the function, the file, a name that is new in it, or the new value in figures or words), `report-value` (where runs are kept: the report gives a value by name, and the run on this code gave another), `report-same` ("nothing changed", and something did), `report-tests` (tests pass, and only some of them were run, or another number did); in the task: `asked-not-to` (the sentence has more to it, and is quoted), `asked-same` (what the program does was to stay, and something speaks against it), `asked-untouched` (the change does not touch what the task is about), `asked-beyond` (it changed, and the task names other things), `asked-value` (a value of the task is in nothing that was written), `asked-missing` (it was to go, and is still defined) |
| `unseen` | `not-run` (neither a kept run nor the tests executed it on this code), `tests-changed` (the tests pass, but this change made them weaker), `tests-cut` (something kept tests from running or from being followed), `dynamic`, `unread` (the syntax of a newer Python), `away` (files whose contents are only in the cloud, OneDrive for example: changed ones, and those that may use what changed; no check fetches them, and a file that is as Git has it is read from there), `base-unread`, `outside`, `other-files` (not Python, or a repository inside this folder), `truncated`, `report-tests`, `report-number`, `asked-unread` (the task is too long to be read) |

A problem that was there before the change is not a finding of the change.
Where reading cannot settle something (a name bound twice, a decorator that
may change a signature, a star import, a module with `__getattr__`) the check
is silent about it. Of a function defined twice with nothing in between that could have called
it, a caller gets the last. An error that is caught, or that a test waits for
(`pytest.raises`, `assertRaises`, `suppress`), is not a finding. A function that may be found by a name put together while the
program runs (`globals()["read_" + kind]`, `getattr(self, kind)()`) is not called unused: where part of the name is written down, the
functions that fit it are left out, and where none is, all functions of that file or all methods.

**The data flow** (`dataflow.py`). Each changed function is followed value by value, over
branches, loops, `try` and `with`, in both versions, and the two are laid over each other.
What is told as a finding is new with the change: `flow-unset` (`wrong` when no way sets the name,
`look` when only some do), `flow-unread` (a value is set and nothing reads it), `flow-input`
(an argument had a part in what is given back and has none now), `flow-gap` (a way through gives
nothing back and there was none such before), `flow-back` (a function gives nothing back any more and its result
is used), `flow-key` (a key is read and nothing writes it any more). A name is also set where a question about another one says so:
after `best = None; for n, s in x: …; if best is None: return`, whatever gave `best` its value has set `n` as well. A function too long to be followed has `whole: false` and no checks.

`checks` says what was verified of a function as it is now, and of how much (`count`): `set` (names that are read
are set before), `read` (what a step sets is read by a later one), `parts` (arguments have a part in what is given back),
`back` (every way through gives something back). `bad` counts what a finding speaks of, and `left` names what is not so either
without being one: it was so before the change, or the function is new and another rule told of it or it may be meant. Only
with `bad` 0 and `left` empty does the sentence hold of all of it. What another scope reads or sets is not counted, and a line that cannot be
said is left out: `parts` and `back` of a function that gives nothing back, `back` where a `return` gives nothing on purpose,
all of them for the statements of a module. A check is also left out where the order of the steps does not settle it:
a generator that is read later, a `return` inside `finally`, a `with` whose manager may swallow an error.

`--flows` gives it to be drawn:

```
flows: [{ "key", "file", "line", "kind": "function" | "module", "change", "whole",
  "about": {"text", "by"} | null,
  "inputs": [{"id": "in:<name>", "name", "change", "reaches"}],
  "steps": [{"id", "depth", "tag", "text", "before"?, "line", "oldLine", "change", "sets", "gives",
             "says"?: {"text", "by": "comment" | "docstring" | "ai", "of"?, "author"?},
             "gave"?: {"before"?: {"times"}, "after"?: {"times"}, "values": [{"name", "before"?, "after"?, "differs"?}], "state"?}}],
  "links": [{"from": step | input, "name", "to": step, "change"}],
  "checks": [{"id": "set" | "read" | "parts" | "back", "count", "bad", "left": [name]}],
  "called"?: what the whole call was given and gave, like "gave",
  "parameters": [{"kind": "default" | "constant" | "set" | "limit" | "setting" | "argument" | "factor" | "gives",
                  "name", "of"?, "before", "after", "beforeIs"?, "afterIs"?, "change", "reaches", "row"?, "input"?, "readers"?}] }]
```

A value whose name says that it is secret (`password`, `api_key`, `access_token`), or that looks like a known kind of key, is
given as `•••`, in code, parameters, results and findings alike; the line around it stays. Under the bare
names `key` and `token` only a value that looks random is hidden. This keeps a secret from being passed on by accident: one
under an ordinary name is not seen (`veil.py`).

**What it really gave** (`outcome.py`, `ran`). `{"before", "after", "result", "moved", "alike", "unsteady", "steady", "entry", "own", "beside", "written", "pictures"}`.
`steady`: the code gave the same when it was run twice and both runs read the same files, so another result comes from the change. Without `--flows` it is there too where a run of the store speaks for a side.
A run of the store speaks for a side of the change when every file it was recorded on is, on that side, as it
was then, whatever its line ends. Records that fit both versions, lack a digest for additional
loaded source or show no execution of a relevant function are left out. The latest pair with the same
entry, ordered call and working folder is taken. Without such a pair, only the latest run after the
change is shown if available, otherwise the latest one before. `result` is what the entry gave back, taken apart
into its numbers, with `by` for a difference divided by the magnitude of the previous number.
It is omitted for a zero base, nonfinite or nonnumeric values and shares outside the display range. `moved` are the functions that gave something else, in
the order they ended. A run in which the source moved is not used. A result made of named parts (a dataclass, a named
tuple, a table with words as keys) is told part by part (`result.lift`), an array by its mean (`"of": "mean"`).
`alike` is true when the call went through on both sides and nothing came out otherwise: the change keeps what the code
does, or this call does not come to where it matters. What is in `unsteady` is not counted, and the `summary`, which says so, says that too.

A run can be one of a **test** (`about.test`). A test gives nothing back, so `result` holds what it got from the project: the
values it put a name to, else what the first function it called gave. Test files may be those of today on both sides. A
test that passes on the version before and fails now is `run-fails`, `wrong`. One that fails in the same way on both is `unseen`.
`own` is `added` or `changed` when the test itself came with the change: it shows what the code gives, and is no independent word on whether that is right.

**One call on both versions** (`beside.py`). Without a pair, `beside` says what could be run on both sides:
`{"kind": "run", "run": id}` (the call of the run on this code) or `{"kind": "test", "tests": [up to 3]}` (known to fail since the
change first, then the nearest to it; tests that came with the change after those that were there before, with the last place kept for one of them). This makes the pair, when a person asks for it:

```
python python/flowreview_record.py --root <project> --beside [--since REF | --from auto|seen|start|asked]
       [--entry F[::QUAL] [--call-json …] | --test FILE::NAME … | --like <runId>] [--store DIR]
```

With none of the three it takes what `beside` offers. The call is made on the folder as it is, then on the version before, laid
out in the temporary folder and removed afterwards, and a third time on the folder when the first took a minute or
less. A function that gives something else in the first and the third is in `unsteady`: a difference there need not come from
the change. The version before gets the tests of today and the files that are not in Git and that the first run read (1 GB at most). Of
several tests one pair is kept: a test the change broke, else one that shows a difference, else one that gives the same.
Exit 0 with both sides there and the call gone through, 3 otherwise, 2 for a wrong use. It EXECUTES the project's code.

**Sentences** (`account.py`, `explain`). `explain list` gives the steps of the changed functions whose source
says nothing, each with an id made from its code and the names around it. `explain set` takes
`{"sentences": [{"id", "text"}], "author": "ai:<name>"}` on stdin and keeps them in `explained.json`
of the store. A sentence is refused when no step waits for it, when it is longer than 240 characters, or when it
mentions an absent marked or code-like identifier or an absent number. An explicit percentage
can match a share. Unmarked ordinary words and the meaning of the sentence remain for review. An edited step has another id, so
a sentence never outlives the code it is about.

**The task.** `taskcheck.py` looks up what the words of the task say of names,
paths and values, in English and Chinese. Fenced blocks, questions, quoted speech,
conditions, examples and what a program printed are not read as orders. Only a plain
order ("do not change `f`", "leave the tests alone") can be `wrong`; "if possible",
"no need to", "do not change how `f` rounds", and a name that several functions
carry are quoted under `look`. What a function "must not change" is about the program
and is not read as an order. Where the project lists its dependencies, a new library
that no list names is `look`, and one that was listed before is nothing. `asked-beyond` needs every sentence of
the task to name something of the project, or "only"/"nothing else": otherwise a change
can be what an unnamed wish meant. What is directly connected with something the task
names is never beyond it. A task that names nothing of the project yields nothing.
One with a line over 4,096 characters, or over 131,072 in all, is not read, and the
result says so.

**Chinese.** With `--lang zh` every finding has its sentence in Chinese as `shown`,
and the result `summaryShown`, beside the English ones (`chinese.py`). `told`, which is
for an assistant, stays English.

**The tests as evidence.** `check-change` runs nothing. This does, when a person
asks for it, with the Python that starts it:

```
python python/flowreview_record.py --root <project> --changed [--since REF | --from MOMENT] [--tests reach|all|none] [--store DIR]
```

First the kept checks, rules and scenarios on what changed whose last result is not of
this code; then the project's tests, by default the test files with a test that
reaches the change and those that changed. pytest runs them when that Python has it
(without its cache folder, worker processes or coverage), unittest otherwise. Which
lines ran is noted with `sys.monitoring` from Python 3.12 on, and before that with a
trace function on the changed files. Then it prints the quick check and ends with its
exit status: 0 it holds, 4 it does not, 5 that cannot be told; 1 is an error.

The result is kept in the store as `cache/tested.json`. It speaks for the code only
while every Python file of the project is as it was: after an edit its `state` is
`stale` and it decides nothing. A failing test makes the verdict `fails`, unless it failed before
the change too: the test files with a failure are run again on the version before, in a copy in the
temporary folder, and `before` has for each failing test `passed`, `same` (it failed there with the
same words), `other` (in another way) or `unknown` (it is not there, or could not be asked). `same`
and `other` are no evidence against the change; with `other` the verdict is not `holds` either, since
what a test says that failed before and fails otherwise now is for a person to judge. The words are
compared without what is made for one run: the folder of the project, temporary folders (the one
pytest numbers for each run too), addresses in memory and the time of the run.
What would be held against the change after that is run once more on this code, as it was run on the version
before: only the test files with a failure, and no call noted. What passes there is `unsteady`: another
test file left something behind, or the test fails now and then, or noting its calls disturbs it. That is no
evidence, and the verdict is not `holds`. So a change that breaks a test only together with another test file is
told as `tests-unsteady`, not as `wrong`. What kept a
test from starting (a module this Python does not have, settings pytest does not take,
no pytest) is `tests-cut` and no evidence against the change. A changed step nobody
executed is a `not-run` finding with its file and line. `own` counts the tests that passed and were
written or edited with the change; the `summary` says so. "Executed" is all this says of
a step: whether a test looks at what the step produced is not known. What a test starts
as a program of its own is not followed: where a changed step was not seen to run, the
number of tests that started a Python program is told with it (`look`, `tests-cut`).

**Files that are not Python.** A file that changed is not read, but what may depend on it is found by its name:
`impact.files` has for each such file what names it in a string, `{"path", "by"}`: a function (`file::name`), also by
a value of the module that is made from the name, or a file (`file`) where code outside of functions uses it or no use
was found. Docstrings and comments do not count. These functions are treated as if they had changed: the tests that come
to them are among `impact.tests` and are run, a test that reads `static/app.js` itself too. After an edit of one of these
files the result is `stale`, as after an edit of the code (`data` and `ended` in `cache/tested.json`: their digests, and when
the tests had run; what a test wrote itself is older than that). A document (`.md`, a picture) that only tests name is no
`other-files` finding once these tests passed on it. Not found: a name that is put together from parts (`"conf" + ext`), a
folder that is gone through (`glob("*.json")`), a path that comes from outside.

**How far it reaches.** `seen`: `{"ran", "of"}`, the changed steps outside of tests that were seen to run on this code, by
tests or kept runs, and all of them. The `summary` says it where tests passed and the verdict is `unknown`.

**The same inputs, given to both versions.** The same command then asks what the changed
functions answer. While the tests run, the calls of each changed function are noted (what it was given, what
came back or which error was raised, and what it left in its arguments). The same test files then run on the version
before, which is laid out in the temporary folder, and the calls one test makes with the same input are set side by side. Files in
which something differs, or in which the inputs differ by a name or a duration only, run once more on both sides: what does not give the same twice is
`unsteady` and is not told as a difference. So the tests run up to four times, and a file in which
a test fails, or which does not load on the version before, one time more. Watched are the functions that changed and have a version before, under
their old name where they have a new one, and the functions that read a value of a module or a
class that changed (`reads` names it): 60 at most, and `first` says so when there are more.

`answers` is there while the result is `current`, and `{"other": true}` when it was made against
another version than the one the check compares with now. `state` of a function is one of

| `state` | |
|---|---|
| `differs` | given the same, it answered otherwise in `differs` of `differs` + `same` calls; `examples` has the first three |
| `same` | it answered the same in every call that could be compared (`same` of them) |
| `none` | no test calls it |
| `missed` | it is called where calls are not noted: outside of any test (`setUpModule`, an import), or after the last call that is |
| `alone` | the version before was never given the same |
| `unknown` | what it is given or gives back cannot be seen to its end: an open file, a connection, a value cut off at a limit; or which error left it is not known |
| `unsteady` | it gives something else each time it is run |
| `generator` | it gives its results one by one |

`many` is how often it was called in all. `left` counts the calls nothing is said of; the page and the text say that number beside "the
same", and a function that has one is never "seen to be the same".

**How many calls are noted.** Of one function at most 20 in a test; 4 once 300 are noted, 1 after 1,200, none after 3,000. Of
a value up to 600,000 parts are read, and writing down what the calls were given takes at most 90 seconds for all functions and 30 for
one; the slower a function, the fewer calls of one test are noted, so that many tests come in. The version before notes the calls
that were noted on the code as it is. Calls are set side by side within one test only: what a program loads once and keeps is
loaded by whichever test comes first, and that can be another one on each version.

Two inputs are the same when each argument is equal by value, or is left at its default on both
sides: a default that changed is a change of what the function answers. A parameter the other
version does not have counts only when it is left at its default. Objects are held against each
other by the attributes both versions have. Where only the order of a given `dict` or of the columns of a table differs, they are the same input, and an answer that differs then is
`unknown`; so it is where one list or object stands in two places of one input and in one place of the other. What each run makes up is no other input. The time it is now and the name of a temporary folder are
written as what they are (`<now: YYYY-MM-DDThh:mm:ss>`, `<temp>`). Any
name or id, and how long something took, is recognised by running the same code twice: where it moves on both versions and nothing else
in the input differs, the calls are the same one, and what moved of the value (not what it begins or ends with) is replaced in the answers too (`<made up: session.id>`). Another number is another
input, always. An input that was not seen to its end makes the call `unknown`, also where the answers agree. A number of an answer that is called like a duration, in a file that
reads a clock, is no other answer: where it is another one each time it is left out, and else the call is `unknown`. Called several times with the same, a function
is compared answer by answer in the order of the calls; where the number of calls or only the order of the answers is another one, that is `unknown` too. A value too long to be told part by part is held against the other by a digest, to its end.

Nothing of the project is asked anything for this: no `repr`, `==`, property or `__getattr__` of its classes runs while a value is described.
A test can notice a few things all the same: an argument that no weak reference can point to (a list, say) lives until the function returns, also when the function drops
it earlier; the others have one weak reference more; before Python 3.12 both hold of every argument and of an error that was caught. And there, a function in which several errors were under way has "not known" in place of the one that left it.

**What "the same" does not say.** It is said of values. Not told: whether what comes back is the very list that was given or a copy of it; an attribute
that only one version has, when its name begins with `_` or it was there from the start; something the function did to its own class or module; what it did to an argument it was not given.
Two functions are told apart by file, line and name, so one that `exec` makes under the name of a file is taken for that file's.
`through` names a changed function it calls that answers
otherwise too; these come last. `direct` has the test files that call the function itself and show it *plainly*: given the very same, with nothing that had to be recognised or put
in order, it gave one answer before and one now, each twice, in the thread of the test, and both values were seen (not only a digest, and not only more of it). `sure` is set when one of these files was not edited with the change.
`why` stands in place of the functions when the version before could not be run at all.

An `other-answer` finding is of level `look` and does not decide the verdict: most changes are
meant to change something. It decides where somebody said otherwise. "The results stay the same" in the
report (`report-same`), when the sentence is about the whole change or names the function, and "must stay
the same" in the task (`asked-same`), when the task names the function, are `wrong` for a
function that is `sure`, and `look` for the others. That every call gave the same is
said with the number of calls. It is not taken for more than that: the verdict needs what it needed before.

**Numbers.** A number of the report counts as found when a file under
`--against` holds a value that rounds to it, a percentage or its share included.
JSON, JSON Lines, CSV, TSV, YAML, text, logs, Markdown, HTML, TeX and notebooks are
read, 40 MB in all; what was not read is in `unread`. Years, dates, versions and the
numbers of figures, tables and sections are no results. A number of one or two
digits that was found is listed as `short`: finding it says little. With `--flows` and a run on this code, the numbers are
also looked up in what that run gave and in what the run before gave, with their differences and ratios (`run` names it). A run alone
does not speak against a small count that is not in it.

**`--commits`** answers `{"commits": [{"commit", "date", "subject"}], "branch":
{"commit", "name"} | null, "moments": [{"moment", "at", "commit", "said"?}]}`: commits along the first-parent history, the
common ancestor with the main branch, and the moments that `--from` can take.

**`--hook`** is for two hooks of Claude Code and Codex, with one command. It reads
their event from stdin, exits 0 and never blocks. With `--lang zh` it speaks Chinese.

- On `UserPromptSubmit` it prints nothing (the assistant would read it). It keeps
  `prompt`, `session_id`, the commit, and how the folder differed from it: the text
  of readable Python files within the size limit, a digest or size and time of
  others, and the checked-out revision of a changed submodule. If more than
  20,000 paths differ or the note would exceed 32 MiB, no message is kept.
- On `Stop` it prints `{"systemMessage": "…"}`, or nothing on timeout, an unchanged
  folder or a repeated result in that turn. It compares with the folder as it stood at the
  message (`since.asked: true`), so earlier uncommitted work is not told again and a
  commit made in the turn is seen. After a turn that did not end in `Stop`, it starts from
  the first message that was not answered (`since.asked: "earlier"`). If that
  comparison is empty, the last message can still show an undo. `last_assistant_message`
  is the report; a claim fails only when it is wrong of this turn and of all that
  is not committed. Of the message, only a `wrong` `asked-not-to` is told: in a
  conversation nothing can be said to be missing yet.
- Without a kept message (only the `Stop` hook is installed, another session,
  another branch that does not come after it) it compares with `HEAD`, as `check-change` does.

The project is `CLAUDE_PROJECT_DIR` when `cwd` lies in it, else `cwd` (or `--root`).
Two files for a project lie in the temporary folder of the system, for their owner
only: `flowreview-asked-…` (the message and the state) and `flowreview-hook-…` (the digest
of what was told last).

**A task that says to change nothing** ("don't change any code yet", 先不要改代码) and a
change is a `wrong` `asked-not-to` only for an unqualified order. A competing
request can supersede even a temporary restriction. "Code" means what runs, outside tests.

**Errors.** `git-missing` (no repository, none that holds a version of this
folder, or one in which nothing is committed yet), `commit-missing`, `git-failed` (also: no Git on
this machine, or Git does not read the folder because it is another person's), `report-missing`, `task-missing`, `moment-missing`,
`moved-on`, `too-much` (more is not committed than is kept of a moment), `mark-unwritable`.

## 6. Reference tokens

```
[[fr:node:<nodeId>@<graphVersion>]]      [[fr:edge:<edgeId>@<graphVersion>]]
[[fr:graph:<graphVersion>]]              [[fr:run:<runId>]]
[[fr:obs:<runId>/<nodeId>]]              [[fr:review:<id>]]      [[fr:exp:<id>]]
```

An optional `|label` goes after the id and any `@graphVersion`. The label
can contain up to 200 characters excluding `]` and newline. The parser
accepts ASCII letters, digits and `_ - . /` in ids. Some Unicode run ids
therefore work on the CLI but cannot be written as tokens. `resolve` returns `ok`, `stale` (valid
in a historical graph; says whether the object still exists and whether it
changed), `missing` (with the reason) or `invalid`. In VS Code the tokens are
links in text documents, terminals and the canvas;
`vscode://flowreview-local.flow-review/open?ref=<token>` works from outside.

## 7. Behavior rules

- **Diff** (`diff_snapshots`): node `changed` when `code`, `params` or
  `imports` digest differs (`reasons` names which; with `paramChanges` and
  `importChanges[{name, before, after}]`), `contains-change` when only `impl`
  or `importsAll` differs, plus `added` / `removed`; edges added, removed, or
  (data) carrying different variables. Groups are ignored.
  A diff carries `from`, `to`, `entry`, `nodes`, `edges`, `flows`, `summary`
  and `note`. A code change can include `codeBefore` and `codeAfter`.
  The summary gives `identical`, `topologyChanged`, `nodesAdded`,
  `nodesRemoved`, `nodesChanged`, `nodesContainingChange`, `edgesAdded`,
  `edgesRemoved`, `edgesChanged`, `flowsAdded`, `flowsRemoved` and
  `flowsChanged`. With neither version specified, `diff` uses the baseline
  and includes verification. Without a baseline it returns `diff: null` and
  `status: missing`.
- **Verification**: a changed or added node is `pending` (实现已变，行为待验证)
  until a run linked to the *new* graph version observes it. Observation is
  evidence for that scenario only.
- **Run comparison**: nodes are ordered by when their outputs became available
  (`doneSeq`), so a call site comes after the steps inside its callee.
  The comparison has headers `a` and `b`, `graphA`, `graphB`, `sameGraph`,
  `nodes`, `summary`, `scope`, `result`, `inconsistencies` and
  `earliestDifference`. A row includes `inA`, `inB`, `order` and the two
  observations `a` and `b` where available. `earliestDifference` includes
  `graphVersionA`, `graphVersionB` and the differing `outputs` when found.
  It is the first demonstrated difference among steps
  observed in both runs. Execution count and status can differ too.
  `inconsistencies` covers inputs, parameters, environment, code version,
  entry and run status. A node observed on just one side is `only-a` or
  `only-b`. `unproven: true` means the other side cannot establish a miss.
  Recorded calls also expose `args`, `argv`, named
  arguments, keyword order and the starting folder (`folder`, `cwd`). `result
  {a, b, state, reason?}` says whether the two results agree: on their
  digests, of one format. A summary without a digest is shortened text, and
  two values that are cut at the same place read the same and need not be,
  so the answer is then `not-comparable`, with the `reason`.
- **Two observations of one step** (`runs.compare_observations`, used by the
  comparison, the effect of a change, checks and rules) give `{state, reason,
  diffs[{name, kind, state, a, b, last?}]}`. `same` needs the same status, the
  same number of executions and, for every output, complete evidence that
  agrees over all executions. `different` needs one known difference: `kind`
  is `first` (the first value), `later` (the first agrees, the sequence does
  not; `last` holds the last value kept on each side when both kept one of
  the same execution and the two differ), `count` or `status`. Everything
  else is `not-comparable`, with the gap named in `reason`: an output
  missing on one side, a value without a digest, a record that kept the
  first execution only, digests of different formats (of a value or of a
  sequence). Two sequences in which an execution has no digest differ
  whether or not any value did, since where the hole is changes the hash:
  that is a gap too, not a difference.
  A step that records nothing and ran as often in both is `not-comparable`
  with `empty: true`.
- **Re-association** after each analysis: same id → attached (flagged
  `targetChanged` for a change in code, parameters or import bindings). If the
  id is gone, a single same-kind node with identical code is relinked
  automatically with a history entry. Several identical or similar matches
  give `needs_relink` with up to five candidates. No match gives `orphaned`. Content and history are never
  dropped.
- **Failed analysis**: the previous graph stays current and the error (file,
  line) is recorded on the entry. A syntax error in a file other than the
  entry's only makes calls into that file `unresolved`.

## 8. Command line

```
python python/flowreview_cli.py [--root DIR] [--store DIR] [--pretty] [--stdin] <command> …
```

After argument parsing the query writes one JSON object on stdout,
`{"ok": true, …}` (exit 0) or `{"ok": false, "error": {"code", "message", …}}`
(exit 1). Parser errors can print usage and exit 2 before that handler
runs. `--version-info` prints the tool version and exits 0. `--pretty`
indents JSON. `--stdin` overrides parsed values with a JSON object. Use
parser field names such as `max_depth` and `from_version`. Required command
line arguments must still be present.

`graph`, `node`, `neighbors`, `evidence`, `baseline`, `run`, `review`,
`request`, `context`, `discussion`, `stage`, `caption`, `bundle` and `export`
accept `--entry E` and `--version G`. Only actions that select a snapshot
use the version. `diff`, `experiment`, `status`, `check`, `rule` and
`scenario` accept `--entry E`.

| Command | Purpose |
|---|---|
| `symbols --file F [--line N]` | functions of a file / the function enclosing a line |
| `analyze --entry F[::QUAL] [--max-depth N] [--no-groups] [--no-save [--full]] [--cli-path PATH]` | extract and store the graph; `--entry :project` for the whole project as one graph (§3c) |
| `entries` | analyzed entries |
| `status [--entry E]` | baseline, changes since, pending verification, open records, runs |
| `graph [--outline] [--flow F] [--depth N] [--version G]` | snapshot, or the step tree of a flow |
| `node ID` | one node with its edges and flow |
| `neighbors ID [--direction up\|down\|both] [--kind control\|data\|call\|all] [--depth N]` | upstream / downstream |
| `evidence ID` | static, run, review and change evidence, with explicit gaps |
| `baseline show` / `baseline confirm --human --by NAME [--note T]` | baseline |
| `diff [--from G --to G]` | baseline → current, or any two versions |
| `run import FILE…` / `run list` / `run show ID` / `run overlay ID` / `run compare A B` / `run preview ID KEY` | run records; one image preview of a run |
| `review add --target TYPE:ID --kind K --author ai:NAME --content T [--evidence JSON] [--status S]` | write a review |
| `review list [--node ID] [--kind K] [--status S] [--attention]` | filter reviews |
| `review update ID [--content T] [--status S]` / `review confirm ID --human` / `review relink ID --node N` | edit, confirm or change the target |
| `experiment save [ID] --node N [--title T] [--replace T] [--keep-fixed T] [--criteria T] [--run-a A] [--run-b B]` / `experiment list` | comparison plans |
| `experiment confirm ID --expectation T [--expected-run R] --human` / `experiment export ID` | confirm or return a regression check |
| `context --select IDS [--question T] [--run IDS] [--no-code] [--neighbors N] [--save] [--with-json]` | context for an AI |
| `resolve TOKEN… [--text T]` | check references |
| `discussion save [ID] [--select IDS] [--question T] [--context T] [--answer T] [--author ai:NAME]` / `discussion list` | saved contexts and answers |
| `overview [show] [--limit N] [--analyze N] [--max-depth N]` | scan the project: entries, inputs, outputs, behaviour, parts, notes (§3b) |
| `overview note --section S [--subject K] --content T --author ai:NAME` / `overview unnote ID` | say something about a section in words / take it back |
| `request list [--open]` | change requests with where each stands |
| `request show <id>[,<id>…]` | one request, its state, and the text an assistant is given; several ids make one task of them |
| `request effect <id>` | compare the runs for this request and return `effect` and `text` |
| `request add --target node:<id> --content … [--scenario ID]… [--before RUN] [--rules a,b] [--checks c,d] --human` | ask with a plan, validated before saving (§5a) |
| `request add --target node:<id> --content … --author ai:<name>` | propose a change (a person's come from the canvas) |
| `request report <id> --author ai:<name> --content …` | say what was done for a request |
| `request handoff <id>[,<id>…] --to <assistant> [--task FILE] --human` | noted by the extension when a person starts an assistant on it, or on several at once; takes the note of the project's files (§5a) |
| `request plan <id> [--scenario ID]… [--before RUN] [--rules a,b] [--checks c,d] --human` | set or replace the plan on an open request, or remove it with nothing named (§5a) |
| `check list` / `check show <id>` / `check remove <id> --human` | list results, read a saved check or remove it |
| `check add --node <id> --run <run> --statement … [--title T] [--request ID] --human` | made by the extension when a person accepts a request and keeps it |
| `rule list [--entry E]` / `rule show <id>` | what a person said must hold between two calls, with how each stood when last run (§5c) |
| `rule add --entry E --target node:<id> --runs A,B --expect same\|differs --statement … [--outputs x,y] [--request ID] --human` / `rule remove <id> --human` | made and removed by the extension, on a person's click |
| `scenario list [--entry E]` / `scenario show <id> [--thorough]` | readiness and last result (§5d), with a full check of named inputs on request |
| `scenario add --run RUN --title T [--reach id,id] --human` / `scenario remove <id> --human` | kept and removed by the extension, on a person's click |
| `scenario step <id> --accept NODE --human` / `scenario step <id> --drop NODE --human` | a person says what a kept step is: the statement that is there now, or no longer a step to reach (§5d); the last run is read again, nothing is run |
| `caption list [--flow F] [--all]` | steps of a function that do not say what they do (with `--all`, every step) |
| `caption set [<id> --text …] [--captions JSON] --author ai:<name>` | write captions; answers `written` and `refused` |
| `caption remove <id>` | take a caption off a step |
| `stage list [--flow F]` | blocks of a function with their steps (id, kind, label, lines, reads, writes) and stages; detached stages |
| `stage add --nodes ID,ID[,…] [--title T] [--note T] --author ai:NAME` | group the run spanned by steps or stages of one block |
| `stage rename ID [--title T] [--note T]` / `stage remove ID` | rename a stage and say what it is for / dissolve it |
| `stage set --block ID --stages JSON` / `stage reset --block ID` | regroup a whole block (`[{first, last, title?, note?}]`) / back to the analyzer's paragraphs |
| `bundle [--version G]` | everything the canvas needs in one object |
| `export [--out FILE]` | write the bundle to a file |

`status` returns `entries`, `unlinkedRuns` and `cite`. Without a store it
returns an empty `entries` array and a `note`. Each entry summarizes the
current graph, last analysis, baseline, changes, reviews, checks, open
requests, runs and experiments. Use the separate rule and scenario lists
for their full results.

`bundle` returns `entry`, `graphVersion`, `isCurrent`, `isBaseline`,
`snapshot`, `diff`, `runs`, `reviews`, `requests`, `experiments`, `checks`,
`rules`, `scenarios`, `discussions`, `versions` (last 30), `codeVersionLabel`
and, when needed, `scenariosDamaged`. `export` adds `exportedBy` to the
file and returns `exportedTo` and `graphVersion`.

`context --with-json` includes structured `json` alongside `markdown`.
`--save` adds a `discussion` id. A `flowreview.discussion/1` record holds
`schema`, `id`, `entry`, `graphVersion`, `selection`, `question`, `context`,
`createdAt`, `answer`, `answerAuthor` and `refs`. An answer adds `answeredAt`
and `provenance: ai_inference`. Each resolved reference keeps `token`,
`status` and `message`. `experiment export` also writes
`exports/regression-<id>.json` and returns its path in `exportedTo`.

`analyze --no-save --full` includes the snapshot. `--cli-path` sets the CLI
path in the generated store README. A bundle reads through a per-call cache.
It retries if store metadata changes during the read. This does not freeze
the project or turn several saves into one transaction.

Review, experiment, caption, stage and note writes take `--author ai:NAME` (assistants) or
`--human --by NAME` (the extension, on a click). Confirmation needs a person.
Stage and note errors include
`stage-invalid`, `stage-overlap`, `stage-exists`, `stage-missing`,
`note-invalid`, `note-missing`, `human-required`.

Other errors include `root-missing`, `entry-unknown`, `flow-missing`,
`author-invalid`, `review-missing`, `request-invalid`, `experiment-missing`,
`discussion-missing`, `caption-invalid`, `caption-missing`, `not-found`,
`query-invalid`, `invalid-input`, `internal`, `store-corrupt`, `entry-not-found`, `parse-error` (with `file`, `line`,
`lastGoodGraph` when available), `store-empty`, `entry-required`, `snapshot-missing`,
`node-missing`, `run-invalid`, `run-missing`, `run-unlinked`, `run-failed`,
`run-exists`, `payload-invalid` (standard input that is not an object, or
`human` that is not `true` or `false`: the string `"false"` is not a no),
`not-observed`, `human-required`, `target-missing`, `review-invalid`,
`check-invalid`, `check-missing`, `rule-invalid`, `rule-missing`,
`plan-invalid`, `scenario-invalid`, `scenario-missing` (no whole record
with that id in `scenarios.json`), `scenario-not-ready` (with `problems`),
`ref-invalid` and `store-busy` (writer lock timeout or repeated changes
during a bundle read). Writers serialize index and review updates with
`cache/reviews.guard` and the `reviews.lock` marker.

**What `--human` is.** The flag says that a person did this, and the
command line cannot check it: anybody who can run the command can pass it.
It is a convention between the extension, which passes it on a click, and
assistants, which are told never to (and whose tasks say so). It keeps an
honest assistant from confirming its own work by mistake. It does not stop
a program that means to, and nothing in a store proves that a person was
there. A store that has to be trusted against its writers needs more than
this: see `docs/VISION.md`, "What is missing".

An export writes under `exports/` by default. An explicit `export --out`
or recorder `--out` writes to the named file, which can be outside the
store. The separate recorder executes the project with its own reads
and writes.

```
python python/flowreview_record.py --root DIR [--store DIR] --entry F[::QUAL] [--out FILE] [--import]
       [--cwd DIR] [--run-id ID] [--max-captures N] [--preview-size N]
       [--label T] [--call-json '{"args": [], "kwargs": {}}'] [--input NAME=PATH]
       [--param NAME=VALUE] [--artifact NAME=PATH] [-- script args]
python python/flowreview_record.py --root DIR [--store DIR] --check <id>|all
python python/flowreview_record.py --root DIR [--store DIR] --rule <id>|all
python python/flowreview_record.py --root DIR [--store DIR] --like <runId> [--label T]
python python/flowreview_record.py --root DIR [--store DIR] --scenario <id> [--changed-inputs] [--label T]
python python/flowreview_record.py --root DIR [--store DIR] --test FILE::NAME [--import]
python python/flowreview_record.py --root DIR [--store DIR] --beside …      (§5e)
```

The recorder writes its JSON summary to stderr for completed runs and
handled errors. `--made-for` is internal
metadata for child recordings. `--import` stores a run locally. Without
`--out` there is no separate JSON file. An ordinary recording exits 0 on success and 3 on target failure.
Use `--out` or `--import` to keep the record. A completed `--check` or `--rule` exits 4 if any comparison did
not pass. If all passed it exits 0, or 5 if the source moved.
A refusal, lookup or recording error such as `record-error` can exit 1.
An unavailable starting folder is a recording error. An exception during
module initialization is an entry failure. All four replay
modes refuse `--cwd` (`usage`, exit 1). A check uses its saved folder and
a rule the folder saved for each side. Replay modes are mutually exclusive
(parser error, exit 2).

`--like <runId>` records the entry of an earlier run of the store again,
with that run's call and the input files it named, on the source as it is
now, and imports the record (`like: <runId>`, labelled `called as <the
earlier label>`). This is how a plan without a named scenario repeats
the run from before (§5a). It is started in the
folder the earlier run was started in. It takes no call, no input files and
no folder of its own (`--call-json`, script words, `--input` or `--cwd` with
it are refused), and refuses a check or rule run again, a run that does not
say what it was called with, a run that is not tied to a graph of its entry
in this store, a call that is not of the kind that entry takes, a
`--run-id` that is taken (the earlier run's own least of all), and an
`--entry` that is not the earlier run's. The source may have been edited
since it was last analysed: the recorder analyses what it runs, and the run
is a run of that graph, which becomes current unless the source moved.

Every run the recorder imports is a run of the text it started on. When
the entry has returned, the recorder looks again: if a graph file changed,
if another project source file in `files.code` changed, or the store has since
been given another current graph for the entry, the run and its graph
are stored without making that graph
the current one, and the record and the summary say `sourceMoved: true`.
A graph already in the store under that id is not written over. The run is
then a run of an earlier text, and whatever is computed from it (a check,
a rule, a scenario's state, a plan's run after the change) reads stale or
unsettled at once, before anything is analysed again, until a run of the
text as it is exists. For a check, rule or scenario the recorder prints
the historical comparison, then warns that the source changed while it
ran and the result says nothing about the program as it is. Exit 5
replaces 0 only. Exits 3 and 4 stand. A plain recording still exits 0
on success. The JSON summary keeps `sourceMoved: true`.

`--scenario <id>` records the entry the way a scenario was kept (§5d): its
call, its folder and its named input files, with the entry's stored
analysis settings, on the source as it is now, and imports the record. It
refuses explicit call, input and working-folder options or an `--entry`
other than the saved entry (`usage`, exit 1). A scenario naming an entry
the store does not know is
refused before anything of the project is imported or run
(`scenario-invalid`, exit 1). `--scenario` together with `--check`, `--rule` or `--like`,
and `--changed-inputs` without `--scenario`, end with the option parser's
message and exit 2. Before anything of the project runs it looks at the
files: one that is missing always refuses, one that changed, appeared, or
a folder whose names changed refuses unless `--changed-inputs` is given
(`scenario-not-ready`, exit 1, with `error.problems`; the last run is left
as it was). A run that was allowed to run on such files says so in its
record (`changedInputs`, §4) and in the scenario's `lastRun`. It prints
one line for each step the scenario is kept to reach, on the recorder's
own output whatever the entry did with `sys.stdout`, with the file and
line the step has in the graph of this run:

```
REACHED      <label> (<file>:<line>)
NOT REACHED  <label> (<file>:<line>)
NOT KNOWN    <kept label> (<kept file>:<kept line>): this step is not in the graph of this run
NOT KNOWN    <kept label> (<kept file>:<kept line>): the statement there is now `<label>` (<file>:<line>), which the run reached
NOT KNOWN    <label> (<file>:<line>): the record cannot tell whether this was entered or only tested
```

(or "…, which the run did not reach"), and the summary on stderr gains
`scenario {id, reached[], notReached[], notKnown[], changedInputs[]}`. It
exits 3 if the entry failed, 4 if it ended well and missed a step, 5
if it missed none but a step could not be judged or the source moved,
and 0 otherwise. After an edit to a kept statement, 5 is expected if no
failure or miss takes precedence. Where the trace can tell, the line
says whether the replacement ran. The person decides whether it is the
same step (§5d). A step dropped during the run stays dropped.

If the whole scenario was removed meanwhile, the run stays in the store
and the scenario stays removed. The recorder exits 1 with
`scenario-removed` and the message “the entry ran and its run <id> is in
the store; the scenario was removed meanwhile and nothing was noted”.
An exit of 1 alone does not establish that nothing ran.

`--call-json` accepts JSON or `@file` with UTF-8 JSON. The recorder
rejects duplicate keys. For a function,
use `{"args": [...], "kwargs": {...}}`. An omitted field defaults to an
empty list or object. A bare list supplies `args`. In the canvas prompt
only, an object without either field supplies keyword arguments. For a script, use
`{"argv": ["word", ...]}` or put the words after `--`. The first separator
is removed. Every later word reaches the script unchanged, including
empty strings and further `--` words. The canvas file can also contain
`text`, the original input for the next prompt. Invalid JSON, an unreadable
file or the wrong shape gives exit 1 and
`{"ok":false,"error":{"code":"usage","message":"..."}}` on stderr before
the entry runs.

