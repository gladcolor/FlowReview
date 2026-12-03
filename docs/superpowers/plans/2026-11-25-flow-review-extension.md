# Algorithm Flow Review (VS Code extension) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Live status is in `docs/HANDOFF.md`; tick boxes here as tasks land.

**Goal:** A VS Code extension that turns existing Python source into an interactive, reviewable algorithm flow graph shared by humans (canvas) and AI (query CLI + JSON), with baselines, run evidence, run comparison and review records — read-only on the analyzed project.

**Architecture:** All model logic lives in a stdlib-only Python package (`python/flowreview`) that parses target code with `ast` (never imports or runs it) and persists a versioned store in `<project>/.flowreview/`. The extension (`src/`, plain CommonJS, no build step) is a thin UI that shells out to that package's CLI and renders a webview canvas (`media/`). Humans and AI therefore read the same model through the same code path.

**Tech Stack:** Python >= 3.9 stdlib only (`ast`, `hashlib`, `json`, `argparse`, `unittest`); VS Code extension API >= 1.85 in plain JavaScript (no TypeScript, no npm, no bundler — this machine has no Node/npm; JS tests run with `ELECTRON_RUN_AS_NODE=1 Code.exe --test`); VSIX packed by `tools/build_vsix.py` (zipfile).

**Spec:** `algorithm-flow-review-spec.md` (repo root, Chinese). Test target for hard-to-read real code: `<research folder>\larvae\jello_restore\PLUMB_fork` (entry `plumb/pipeline.py::restore_capture`) — **never write inside it**; use `--store` pointing into this repo.

## Global Constraints

- Read-only on the analyzed project: analysis must not import/execute target modules, inject logging, or modify source, dependencies, config or Git history (spec §2). Only `.flowreview/` (or `--store`) is written. Git is queried with `--no-optional-locks`.
- The only component that executes target code is the optional, user-invoked recorder (`python/flowreview_record.py`); the extension never launches it.
- Python package: stdlib only; must run under `python -I` with cwd anywhere.
- No Node toolchain: no `npm install`, no transpile. Extension and webview are hand-written JS loadable as-is.
- Human-confirmed status (baseline, review confirmation, expectation) is only set by explicit user action in the UI (`--human` flag on the CLI, never used by agents) (spec §4).
- Missing evidence is reported as `unobserved`/`unknown`/`missing` — never as "not executed" or success (spec §3 F3, §4).
- Same source + same analysis config ⇒ same node/edge IDs and same `graphVersion` (spec §5). IDs never depend on line numbers.
- Reference token format (AI ↔ canvas): `[[fr:<type>:<id>@<graphVersion>]]`, types `node|edge|graph|run|obs|review|exp`.

## Review Focus

1. A project file with a syntax error → analysis still returns a graph, the diagnostic names the file, and the last good snapshot stays in the store (`test_analyzer.test_parse_error_is_scoped`).
2. Recursive / mutually recursive calls and repeated call sites → analysis terminates, flows are extracted once (`test_analyzer.test_recursion_terminates`).
3. Line shifts, comment and formatting edits → identical IDs and `graphVersion`; a real code edit changes only that node's code digest (`test_analyzer.test_ids_stable_under_line_shift`, `test_diff.test_formatting_only_is_not_a_change`).
4. A run record made for another graph version or with no provable version → listed as unlinked, never overlaid on the current graph (`test_runs.test_unlinked_run_not_overlaid`).
5. Paths with spaces / non-ASCII, CRLF or BOM sources, non-Git folders → analyze, store and query all work (`test_store.test_non_git_and_odd_paths`).

---

## File Structure

```
package.json                 extension manifest (commands, menus, views, settings)
src/extension.js             activate(): commands, tree view, URI handler, link providers, save watcher
src/python.js                find interpreter, run CLI, parse JSON, surface errors
src/panel.js                 webview panel per entry; host<->webview message protocol
src/refs.js                  [[fr:...]] token regex/parse/format (shared rules with Python)
src/tree.js                  activity-bar tree: entries -> baseline / runs / attention items
media/layout.js              pure layout of the outline view: view tree -> boxes + spine (Node-testable)
media/graph.js               pure layout of the graph view (the default): cards, regions, routed edges
media/values.js              pure: panels of recorded values under pinned steps
media/view.js                model + UI state -> view tree (expansion, filters, overlays)
media/canvas.js              DOM/SVG rendering, pan/zoom, selection, search
media/details.js             side panel: overview, node details, evidence, reviews, experiments, AI
media/i18n.js                en + zh-CN strings
media/main.js                bootstrap + message wiring
media/style.css
python/flowreview_cli.py     launcher (works under `python -I`)
python/flowreview_record.py  launcher for the optional run recorder (user-invoked)
python/flowreview/model.py       schema ids, id/digest helpers, canonical JSON
python/flowreview/project.py     file discovery, parse cache, symbol tables, import resolution
python/flowreview/consts.py      safe constant folding (literals, chr()/str concat, f-strings)
python/flowreview/analyzer.py    AST -> flows/nodes/edges, def-use, calls, I/O, digests, snapshot
python/flowreview/codeversion.py git commit + dirty digest, or content digest
python/flowreview/store.py       .flowreview layout, atomic JSON IO, index, baselines
python/flowreview/diffing.py     snapshot diff + verification state
python/flowreview/runs.py        run import/link, overlay, compare
python/flowreview/reviews.py     review records, re-association, experiments, discussions
python/flowreview/query.py       neighbors, evidence, status, bundle
python/flowreview/context.py     AI context builder, token resolve
python/flowreview/recorder.py    sys.settrace recorder -> run record
python/flowreview/cli.py         argparse front-end, JSON envelopes
tests/python/test_*.py       unittest
tests/js/*.test.js           node:test (layout, refs, view)
tests/integration/           extension-host smoke test (isolated profile)
examples/imputation-demo/    spec §8 demo: v1/v2 source, fixed input, real run records
examples/dynamic-calls/      unknown/dynamic-call sample + "must not execute" sentinel
examples/plumb/              store + exported graph from analyzing PLUMB_fork
tools/build_vsix.py  tools/run_tests.py  tools/acceptance.py  tools/export_history.py  tools/preview.html
docs/HANDOFF.md  docs/MODEL_AND_QUERY_SPEC.md  docs/ACCEPTANCE.md  docs/history/
AGENTS.md  CLAUDE.md  README.md
```

## Data contracts (decided here; full reference goes to `docs/MODEL_AND_QUERY_SPEC.md`)

- **IDs.** `flow`: `f_`+sha1(`<relpath>::<qualname>`)[:10]. `node`: `n_`+sha1(path)[:10] where path = `<relpath>::<qualname>/<seg>/...`, seg = statement key + `#k` ordinal among same-key siblings (`#0` omitted). Keys: `set(a,b)`, `call(f)`, `aug(a)`, `if(names)`, `for(target)`, `while(names)`, `with(names)`, `try`, `then`, `elif#k`, `else`, `body`, `except(X)`, `finally`, `return`, `raise`, `import(x)`, `def(x)`, `group(<first member key>)`. `edge`: `e_`+sha1(`kind|from|to|label`)[:10]. `graphVersion`: `g_`+sha256(canonical structure + digests + config)[:12]; excludes timestamps, line numbers and code version.
- **Node:** `id, flow, path, kind (entry|step|branch|arm|loop|try|with|group|return|raise|break|continue|def), parent, order, label, title, titleBasis, code, source[{file,line,endLine}], comments[], reads[], writes[], mutates[], calls[{expr,name,resolution(project|external|builtin|method|dynamic|unresolved),target,flow,certainty,via,args}], params[{name,value,origin}], io[{mode,api,target,certainty}], condition, guards[], certainty (static|inferred|unknown), flags[], digest{code,params,impl}`.
- **Edge:** `id, kind (control|data|call), from, to, label, semantics (next|enter|call|def-use), vars[], certainty`.
- **Snapshot** `flowreview.graph/1`: `graphVersion, entry{key,file,qualname,kind,flow}, createdAt, analyzer{version,python,config}, codeVersion, files[{path,sha256,status,error}], flows[], nodes[], edges[], diagnostics[{level,code,message,node,file,line}]`.
- **Run** `flowreview.run/1`: `runId, label, graphVersion, entry, codeVersion, startedAt, durationMs, status, inputs, params, environment, coverage{mode,files}, observations[{node,locator,status,count,firstSeq,durationMs,outputs{name:{type,repr,digest,shape,len}},error}], result, artifacts[{name,path,digest}]` + store-added `link{state: exact|by-code|unlinked, graphVersion, reason}`.
- **Review** `flowreview.review/1`: `id, target{type,id,path,label}, entry, graphVersion, author (human:<n>|ai:<n>), createdAt, kind (decision|question|issue|assumption|experiment|conclusion|expectation|ai_inference|note), status (open|confirmed|resolved|superseded), content, evidence[], anchor{codeDigest,implDigest,path,label}, link{state: attached|changed|needs_relink|orphaned, candidates[]}, history[]`.
- **CLI envelope:** stdout is one JSON object `{"ok": true, ...}` or `{"ok": false, "error": {"code", "message"}}`; exit 0/1.

---

### Task 1: Static analyzer and snapshot

**Files:** Create `python/flowreview/{__init__,model,project,consts,analyzer,codeversion}.py`, `python/flowreview_cli.py`; Test `tests/python/test_analyzer.py`, `tests/python/test_consts.py`.

**Interfaces — Produces:**
- `project.Project(root: str)`; `.module_for(relpath) -> ModuleInfo`; `.resolve_name(module, dotted) -> Resolution`
- `consts.fold(node: ast.AST, env: dict|None=None) -> (ok: bool, value)`
- `analyzer.analyze(root: str, entry: str, config: dict|None=None) -> dict` (snapshot); `entry` = `"rel/file.py"` or `"rel/file.py::qual.name"`
- `analyzer.list_symbols(root, relpath) -> list[dict]`; `analyzer.enclosing_symbol(root, relpath, line) -> dict|None`
- `codeversion.code_version(root, relpaths: list[str]) -> dict`
- `model.short_id(prefix, text)`, `model.canonical_json(obj) -> str`, `model.digest(text, n=16)`

- [x] Tests: sequence/branch/loop/try/with extraction; def-use data edges incl. loop-carried and in-place mutation; project/external/builtin/method/dynamic call classification; re-export and alias resolution; callback references; constant folding of `chr()` chains and env-var knobs; I/O detection; the five Review Focus items 1–3.
- [x] Implement; run `python tools/run_tests.py python`.
- [x] Smoke on PLUMB_fork: `analyze --root <PLUMB_fork> --store examples/plumb/store --entry plumb/pipeline.py::restore_capture` produces >= 20 flows, resolves `em.chain_detrend`, and surfaces the hidden `PLUMB_MINMAG` env knob.

### Task 2: Store, baseline, diff

**Files:** Create `python/flowreview/{store,diffing}.py`; Test `tests/python/test_store.py`, `tests/python/test_diff.py`.

**Interfaces — Produces:**
- `store.Store(root, store_dir=None)`: `.save_snapshot(snap) -> dict`, `.load_snapshot(graph_version) -> dict|None`, `.entries() -> dict`, `.current(entry_key)`, `.confirm_baseline(entry_key, graph_version, by, note)`, `.baseline(entry_key)`
- `diffing.diff_snapshots(old, new) -> {"nodes": {id: {status, reasons[]}}, "edges": {...}, "summary": {...}}`; status ∈ `added|removed|changed|contains-change|unchanged`
- `diffing.verification(diff, runs_for_new) -> {nodeId: "pending"|"observed"}` — `pending` renders as 「实现已变，行为待验证」

- [x] Tests incl. Review Focus 3 and 5; implement; run suite.

### Task 3: Runs, reviews, query, AI context, CLI

**Files:** Create `python/flowreview/{runs,reviews,query,context,cli}.py`; Test `tests/python/test_runs.py`, `test_reviews.py`, `test_query_cli.py`.

**Interfaces — Produces:**
- `runs.import_run(store, record: dict) -> dict`; `runs.overlay(store, run_id, snapshot) -> dict` (per node `observed|not-executed|unobserved`); `runs.compare(store, a, b) -> dict` with `earliestDifference`, `inconsistencies[]`
- `reviews.add(store, rec) -> dict`; `.update`, `.confirm(store, id, by)` (human only), `.reassociate(store, entry_key, new_snapshot) -> report`, `.relink(store, id, node_id)`; experiments `save_experiment`, `export_regression`
- `query.neighbors(snapshot, node_id, direction, kind, depth)`, `query.evidence(store, entry_key, node_id)`, `query.status(store, entry_key=None)`, `query.bundle(store, entry_key, version=None)`
- `context.build(store, entry_key, selection: list[str], question, run_id=None, options=None) -> {"markdown", "json"}`; `context.parse_refs(text) -> list`; `context.resolve(store, token) -> dict`
- CLI subcommands: `symbols analyze entries graph node neighbors baseline diff run evidence review experiment context resolve status bundle export discussion`

- [x] Tests incl. Review Focus 4, AI-cannot-confirm, relink ambiguity; implement; run suite.

### Task 4: Recorder, demo projects, acceptance script

**Files:** Create `python/flowreview/recorder.py`, `python/flowreview_record.py`, `examples/imputation-demo/**`, `examples/dynamic-calls/**`, `tools/acceptance.py`; Test `tests/python/test_recorder.py`, `tests/python/test_acceptance.py`.

- [x] Demo pipeline (stdlib only): read → split → impute → analyze → write; v1 imputes with the **training-set median**, v2 with the **all-rows median**; fixed CSV where the two medians differ; `use_version.py` switches source.
- [x] `tools/acceptance.py` walks spec §8 at the model level and asserts: imputation node `changed` + `pending` before runs; earliest observed difference at the imputation step after importing both runs; old run resolves to old graph; review note survives re-analysis and is found by `status` in a fresh process; dynamic-call sample shows `dynamic`; sentinel proves no execution; source hashes and `git status` unchanged.

### Task 5: Extension host

**Files:** Create `package.json`, `src/{extension,python,panel,refs,tree}.js`; Test `tests/js/refs.test.js`, `tests/integration/`.

- [x] Commands: `flowReview.generateFromFile`, `.generateFromFunction`, `.openFlow`, `.refresh`, `.confirmBaseline`, `.importRun`, `.openReference`, `.exportJson`, `.copyAiInstructions`, `.showStatus`.
- [x] Reference round-trip: URI handler, document link provider, terminal link provider all route to `flowReview.openReference`.
- [x] Re-analysis on Python file save (debounced) when a canvas is open.

### Task 6: Webview canvas and side panel

**Files:** Create `media/*`, `tools/preview.html`; Test `tests/js/layout.test.js`, `tests/js/view.test.js`.

- [x] Structured layout (sequence vertical, branch arms side by side, containers collapsible, callee flows expand inline); zoom/pan/search; control vs data flow toggles; selection highlights upstream/downstream.
- [x] Overlays: baseline diff, run observation, run comparison; provenance badges (static / observed / AI-inferred / human-confirmed).
- [x] Side panel: overview (changes, unknowns, attention list), node details, reviews, experiments, Ask-AI preview/copy, paste-answer with clickable references.

### Task 7: Packaging, docs, handoff

**Files:** Create `tools/build_vsix.py`, `README.md`, `docs/MODEL_AND_QUERY_SPEC.md`, `docs/ACCEPTANCE.md`, `docs/HANDOFF.md`, `AGENTS.md`, `CLAUDE.md`, `tools/export_history.py`.

- [x] `python tools/build_vsix.py` → `dist/flow-review-<version>.vsix`; verify with `code --install-extension` into an isolated `--extensions-dir`. (Done 2026-11-25: install reported success.)
- [x] Conversation history exported into `docs/history/`; HANDOFF lists verified state, gaps and next steps.
- [x] `python tools/run_integration.py --attach` in real VS Code 1.147.0: 31 of 31 checks pass (2026-11-25, after the graph view, the Values panel and image previews; again on 2026-11-26 after the network view), including synthetic pointer/key input, pictures of the canvas and a real window reload. The isolated mode was blocked by a staged VS Code update; see `docs/HANDOFF.md`, "Not verified".

## Addendum (same day, after the user saw the canvas)

Two requests changed the canvas; both are done and tested.

- [x] **Graph view.** "is it possible to make it as a graph-based UI? Current
  seems a verticle sheet". `media/graph.js`: a layered node-link layout that is
  now the default; the nested outline stays as the other view. Rows run in
  execution order; a step starts a new row only when it takes data from the
  current row; long edges run in lanes beside the rows they pass; opened
  containers are regions laid out on their own and treated as one item of their
  parent. Tests: `tests/js/graph_layout.test.js`.
- [x] **Value panels.** "is it possible to show the variable values for the
  interested nodes? slightly like Jupyter but in a graph UI". `media/values.js`:
  the values a run record holds for a pinned step, shown under its card; both
  runs' values during a comparison. Nothing is executed to get a value. Tests:
  `tests/js/values.test.js`.
- [x] **Values in their own panel, and images.** "the variable values in where
  should be suitable? such as images? How about in another panel to keep the
  graph clear?" `media/dock.js`: a strip under the graph with one cell per
  pinned step. `recorder.preview_png`: small PNG previews of image-like arrays,
  kept in the run record under `previews`; `run preview RUN KEY` returns one.
  Example: `examples/image-demo`. Tests: `tests/python/test_previews.py`, and
  the picture checks in `tests/integration/index.js`.
- [x] **No grid.** "no need to show the grid in the canvas". Removed.

## Addendum (2026-11-27): the whole project as one graph

- [x] **"把整个项目做成画布上的一张图".** `python/flowreview/projectgraph.py` (entry key
  `:project`, built from the entries' own graphs, `contains`); `cmd_analyze`
  in `cli.py`; `runs.overlay` and `_reviews_on` in `query.py` so that runs and
  records carry over; `parallel` in `media/view.js`, `graph.js`, `layout.js`;
  the project link and the "Project page" button in `media/main.js`; the
  command `flowReview.projectGraph`, the tree and the overview page. Tests:
  `tests/python/test_projectgraph.py`, one in `tests/js/levels.test.js`, one
  check in `tests/integration/index.js`.
- [x] Re-verified: 100 Python tests, 50 JS tests, 38 acceptance checks, 35 of
  35 checks in real VS Code 1.147.0.

## Addendum (2026-11-26, night): a real Codex run; the same thing at every scale

- [x] **Run Codex for real** ("用codex cli 实际跑一遍试试", "codex还有不少tokens ，你可以
  用它多测试"). Done with `codex exec`: probes, the demo, then describe / stages
  / review on PLUMB_fork. `src/assistant.js` changed by what it showed (task
  in the store's cache, Codex sandboxed to the store, `findCodex`,
  `plainPython`). Results in `examples/plumb/store`.
- [x] **The hierarchy after the user's Fractal Research Graph** ("you can refer
  to my fractal research graph的概念，开发层级graph"). `Model.rollup` / `Model.reach`
  in `media/view.js`, the roll-up pill in `media/canvas.js`, "Inside this" and
  "Runs when" in `media/details.js`, the project as the first crumb in
  `media/main.js`. Tests in `tests/js/levels.test.js`.
- [ ] Not done: the interactive Codex and Claude Code paths watched by a
  person; one graph object for the whole project.

## Addendum (2026-11-26, evening): the project overview and assistants

- [x] **Scan by itself; a concise page of entries, exits, functions,
  behaviour; work with Claude Code or Codex.** "那不能让程序自动扫描？我觉得可以配合
  claude code cli 或codex cli，你觉得呢？" and "应该有一个简洁的界面，用来和用户进行
  交互，告诉用户软件的入口，出口，功能，行为等等。" Done as: `python/flowreview/scan.py`
  and the `overview` command (entries by a by-name call graph, facts from
  analyzing the first entries, notes in `overview.json`); the page in
  `src/overview.js` + `media/overview.js` (preview: `tools/overview.html`);
  `src/assistant.js` (task file, confirmation, terminal) with the commands
  `flowReview.overview` and `flowReview.askAssistant` and the settings
  `flowReview.assistant`, `flowReview.assistantCommand`. Tests:
  `tests/python/test_scan.py`, two checks in `tests/integration/index.js`, one
  in `tools/acceptance.py`.
- [x] Re-verified: 94 Python tests, 47 JS tests, 38 acceptance checks, 34 of 34
  checks in real VS Code 1.147.0.
- [ ] Not done: a real run of Claude Code or Codex from the extension (the
  user's to start).

## Addendum (2026-11-26, later): levels

- [x] **A multi-level graph, on demand, automatic or by hand.** "感觉有点乱，有没有可能做
  一个按需（自动或人工）的多级graph?" and "或者你思考、测试一下更好的交互。" Done as:
  stages (`group` nodes) from the source's paragraphs in the analyzer
  (`PARAGRAPH_MIN_BLOCK` in `analyzer.py`), from people and assistants in
  `stages.json` (`python/flowreview/stages.py`, laid over every snapshot by
  `Store.load_snapshot`, `stage` commands in `cli.py`); what is open by
  itself, by level or by hand, and one part shown on its own, in
  `media/view.js` (`Model.fits`, `ui.level`, `ui.focus`, `ui.trail`,
  `view.crumbs`); edges drawn to an opened stage instead of to its steps, and
  a selected step's own edges on top (`dataLinks`, `unit` in
  `media/graph.js`); toolbar, crumbs and actions in `media/main.js`; the
  stage forms in `media/details.js`; the `stage` message in `src/panel.js`.
  Tests: `tests/python/test_stages.py`, `tests/js/levels.test.js`, the stage
  check and the exercise in `tests/integration/index.js`, two checks in
  `tools/acceptance.py`.
- [x] Re-verified: 88 Python tests, 47 JS tests, 37 acceptance checks, 32 of 32
  checks in real VS Code 1.147.0.

## Addendum (2026-11-26): the network view

- [x] **Nodes placed freely.** "能不能做得有点像researchArchitect.ai那样的？节点可以
  自由一点，现在是硬挤成一列" (can it be a bit like researchArchitect.ai? let the nodes
  be freer; now they are squeezed into one column). That tool draws its graphs
  with Cytoscape: nodes spread over the canvas by a layered layout, curved
  edges, every node draggable. Done as a third view, now the default:
  `media/net.js` places the rows of `media/graph.js` as a network (cards drawn
  towards their neighbours, slots for long edges between the cards, the entry
  function's rows in columns), `connect()` in `graph.js` draws a single curve
  between two cards wherever they are, and the canvas lets a card be dragged
  (`moved` in the webview state; "Tidy up" clears it). The earlier graph is
  kept as "Rows". Tests: `tests/js/net_layout.test.js`, and the move checks of
  the interaction exercise in `tests/integration/index.js`.
