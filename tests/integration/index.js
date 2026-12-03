// Extension-host scenario: drives the extension the way a user would and checks
// what happens, inside the extension host.
//
//   python tools/run_integration.py     real VS Code (see that file for the two ways it starts one)
//   python tools/run_tests.py js        the same scenario against a stub of the VS Code API
//
// Results go to the file named by FLOWREVIEW_TEST_OUT. Checks marked "real
// webview" ask the canvas what it actually rendered, take pictures of it and
// drive it with synthetic pointer and key events; they are skipped under the
// stub, which has no browser. run() is the main scenario; afterReload() runs in
// the same window after VS Code has really reloaded it.
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vscode = require('vscode');

const ID = 'flowreview-local.flow-review';
const STUB = process.env.FLOWREVIEW_TEST_STUB === '1';

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function until(fn, what, timeout) {
  const started = Date.now();
  for (;;) {
    const value = await fn();
    if (value) return value;
    if (Date.now() - started > (timeout || 30000)) throw new Error('timed out waiting for ' + what);
    await sleep(100);
  }
}

/** Shared bookkeeping for both phases. */
function harness() {
  const out = process.env.FLOWREVIEW_TEST_OUT;
  let results = [];
  if (out && fs.existsSync(out + '.phase')) {
    try {
      results = JSON.parse(fs.readFileSync(out, 'utf8'));
    } catch (e) {
      results = [];
    }
  }
  const save = () => {
    if (out) fs.writeFileSync(out, JSON.stringify(results, null, 1));
  };
  const check = async (name, fn) => {
    try {
      const note = await fn();
      results.push({ name, ok: true, note: typeof note === 'string' ? note : undefined });
    } catch (err) {
      results.push({ name, ok: false, detail: String(err && err.stack ? err.stack : err).slice(0, 1500) });
    }
    save();
  };
  const realOnly = async (name, fn) => {
    if (STUB) {
      results.push({ name: name + ' [real webview only: skipped under the stub]', ok: true, skipped: true });
      save();
      return;
    }
    await check(name, fn);
  };
  return { out, results, save, check, realOnly, dir: out ? path.dirname(out) : null };
}

/** A run record of the image example: its steps produce pictures, which the recorder kept as previews. */
const PICTURES = path.join(__dirname, '..', '..', 'examples', 'image-demo', 'runs', 'r_wobble_6.json');

function panelTools(getPanel, dir) {
  const probe = async () => {
    getPanel().probe();
    return until(() => getPanel().lastProbe, 'the canvas to answer a probe', 15000);
  };
  const snapshot = async (name) => {
    getPanel().snapshot();
    const s = await until(() => getPanel().lastSnapshot, 'the canvas snapshot', 25000);
    if (!s.png) throw new Error(s.error || 'the canvas returned no image');
    fs.writeFileSync(path.join(dir, name), Buffer.from(s.png.split(',')[1], 'base64'));
    return name + ' ' + s.width + 'x' + s.height + ' (' + (s.theme || 'theme?') + ')';
  };
  return { probe, snapshot };
}

async function run() {
  const { out, results, save, check, realOnly, dir } = harness();
  const folder = vscode.workspace.workspaceFolders[0].uri.fsPath;
  const runsDir = process.env.FLOWREVIEW_TEST_RUNS;
  let api;
  let panel;
  let posted = [];
  const { probe, snapshot } = panelTools(() => panel, dir);

  await check('extension activates and registers its commands', async () => {
    const ext = vscode.extensions.getExtension(ID);
    assert.ok(ext, 'extension ' + ID + ' not found');
    api = await ext.activate();
    const commands = await vscode.commands.getCommands(true);
    for (const c of ext.packageJSON.contributes.commands) assert.ok(commands.includes(c.command), 'not registered: ' + c.command);
    return 'VS Code ' + (vscode.version || '(stub)');
  });

  await realOnly('the activity-bar container and its view exist in the workbench', async () => {
    const commands = await vscode.commands.getCommands(true);
    assert.ok(commands.includes('workbench.view.extension.flowReview'), 'view container not contributed');
    assert.ok(commands.includes('flowReview.entries.focus'), 'view not contributed');
    await vscode.commands.executeCommand('flowReview.entries.focus');
  });

  await check('a usable Python is found', async () => {
    const py = await api.host.python();
    assert.ok(/^3\.(9|\d\d)/.test(py.version), 'python ' + py.version);
    return 'Python ' + py.version + ' from ' + py.source;
  });

  await check('generate flow for the function at the cursor opens a canvas', async () => {
    const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(folder, 'run_analysis.py')));
    const editor = await vscode.window.showTextDocument(doc);
    const line = doc.getText().split('\n').findIndex((l) => l.includes('rows = read_rows'));
    editor.selection = new vscode.Selection(line, 4, line, 4);
    await vscode.commands.executeCommand('flowReview.generateFromFunction');
    panel = await until(() => api.FlowPanel.any(), 'the flow panel');
    await until(() => panel.bundle, 'the bundle');
    assert.strictEqual(panel.entry, 'run_analysis.py::main');
    assert.strictEqual(panel.bundle.snapshot.entry.key, 'run_analysis.py::main');
    assert.ok(panel.bundle.snapshot.stats.flows >= 8);
    assert.ok(panel.panel.title.startsWith('Flow: main'));
    // capture what the host posts to the webview from here on
    const original = panel.panel.webview.postMessage.bind(panel.panel.webview);
    panel.panel.webview.postMessage = (m) => {
      posted.push(m);
      return original(m);
    };
  });

  await check('the webview loads its scripts and reports ready', async () => {
    await until(() => panel.ready, 'the webview "ready" message', 45000);
  });

  await realOnly('real webview: the canvas draws the flow, styled, without script errors', async () => {
    const p = await probe();
    assert.deepStrictEqual(p.errors, []);
    assert.strictEqual(p.graphVersion, panel.bundle.graphVersion);
    assert.strictEqual(p.boxes, 7, 'the entry flow and its six steps');
    assert.strictEqual(p.spine, 6, 'into the function, then step to step');
    assert.strictEqual(p.tabs, 5);
    assert.strictEqual(p.styled, true, 'style.css applied');
    // the canvas opens as a network: cards joined by edges that name the data they carry
    assert.strictEqual(p.mode, 'net');
    assert.strictEqual(p.free, true, 'cards can be dragged');
    // the data flow is bundled: what is kept for later goes along one line beside the steps
    assert.strictEqual(p.dataFlow, 'bundle');
    assert.strictEqual(p.bus, true);
    assert.strictEqual(p.columns, 1);
    assert.strictEqual(p.regions, 1, 'only the entry function is open');
    assert.ok(p.wires >= 5, 'data edges: ' + p.wires);
    assert.ok(p.edgeLabels >= 5, 'variable names on the edges: ' + p.edgeLabels);
    assert.ok(p.firstBox && p.firstBox.w > 150 && p.firstBox.h > 25, JSON.stringify(p.firstBox));
    assert.ok(p.world.w > 300 && p.world.h > 300, JSON.stringify(p.world));
    assert.ok(p.inspectorChars > 80);
    return p.boxes + ' cards, ' + p.spine + ' order links, ' + p.wires + ' data edges, ' + p.edgeLabels + ' names on edges; graph ' + p.world.w + 'x' + p.world.h + ' in ' + p.viewport.w + 'x' + p.viewport.h + ' at scale ' + p.scale;
  });

  await check('only the review store was added to the project', async () => {
    const scaffolding = new Set(['.git', '.vscode', '.flowreview-selftest.json']);
    const names = fs.readdirSync(folder).filter((n) => !scaffolding.has(n)).sort();
    assert.deepStrictEqual(names, ['.flowreview', 'analysis', 'data', 'run_analysis.py']);
    assert.ok(fs.existsSync(path.join(folder, '.flowreview', 'README.md')));
  });

  await check('confirming the baseline is recorded with the person\'s name', async () => {
    await panel.onMessage({ type: 'confirmBaseline', note: 'integration test' });
    await until(() => panel.bundle.entry.baseline, 'the baseline');
    assert.ok(panel.bundle.entry.baseline.confirmedBy.startsWith('human:'));
    assert.strictEqual(panel.bundle.isBaseline, true);
  });

  let g1;
  let changedId;
  await check('a source change on disk re-analyzes and shows the change as pending', async () => {
    g1 = panel.bundle.graphVersion;
    const file = path.join(folder, 'analysis', 'impute.py');
    const text = fs.readFileSync(file, 'utf8');
    fs.writeFileSync(file, text.replace('column_median(train, column)', 'column_median(train + test, column)'));
    await until(() => panel.bundle.graphVersion !== g1, 'the re-analysis after the file changed', 45000);
    const diff = panel.bundle.diff;
    assert.strictEqual(diff.summary.nodesChanged, 1);
    assert.strictEqual(diff.summary.topologyChanged, false);
    changedId = Object.keys(diff.nodes).find((k) => diff.nodes[k].status === 'changed');
    assert.strictEqual(diff.verification[changedId].state, 'pending');
  });

  await realOnly('real webview: revealing the changed step opens its callee and shows the hatched revision bar', async () => {
    await sleep(300);
    panel.post({ type: 'reveal', nodeId: changedId });
    await sleep(400);
    const p = await probe();
    assert.deepStrictEqual(p.errors, []);
    assert.strictEqual(p.selected, 1);
    assert.ok(p.boxes > 7, 'the callee flow is now open: ' + p.boxes);
    assert.ok(p.pendingBars >= 1, 'pending revision bar');
    assert.ok(p.wires >= 1, 'data wires of the selected step');
    assert.strictEqual(p.tab, 'step');
    return p.boxes + ' boxes, ' + p.wires + ' wires, ' + p.pendingBars + ' pending bar; graph ' + p.world.w + 'x' + p.world.h + ' in ' + p.viewport.w + 'x' + p.viewport.h + ' at scale ' + p.scale;
  });

  await realOnly('real webview: a picture of the canvas with the pending change', async () => {
    // give the canvas the whole (throwaway) window so the picture shows the normal two-column layout
    for (const command of ['workbench.action.closeSidebar', 'workbench.action.closePanel', 'workbench.action.maximizeEditorHideSidebar']) {
      try {
        await vscode.commands.executeCommand(command);
      } catch (e) {
        /* not in this VS Code version */
      }
    }
    await sleep(900);
    panel.post({ type: 'reveal', nodeId: changedId });
    await sleep(400);
    return snapshot('vscode-canvas-change-pending.png');
  });

  await check('review records are saved through the canvas and come back in the bundle', async () => {
    await panel.onMessage({ type: 'addReview', target: 'node:' + changedId, kind: 'decision', content: 'Only the training set may be used to fit.', confirmed: true });
    await until(() => (panel.bundle.reviews || []).length === 1, 'the review record');
    const rec = panel.bundle.reviews[0];
    assert.strictEqual(rec.status, 'confirmed');
    assert.strictEqual(rec.provenance, 'human_confirmed');
  });

  await check('context for an AI is built and the reference in it resolves', async () => {
    const id = panel.bundle.reviews[0].target.id;
    posted = [];
    await panel.onMessage({ type: 'buildContext', select: [id], question: 'Does the test set take part?', requestId: 1 });
    const ctx = await until(() => posted.find((m) => m.type === 'context'), 'the context message');
    const token = '[[fr:node:' + id + '@' + panel.bundle.graphVersion + ']]';
    assert.ok(ctx.context.markdown.includes(token));
    assert.strictEqual(ctx.context.stats.containsRawData, false);
    posted = [];
    await panel.onMessage({ type: 'resolveRefs', text: 'see ' + token + ' and [[fr:node:n_nope@' + g1 + ']]', requestId: 2 });
    const refs = await until(() => posted.find((m) => m.type === 'refs'), 'the refs message');
    assert.deepStrictEqual(refs.references.map((r) => r.status), ['ok', 'missing']);
  });

  await check('opening a reference to the old version shows the historical graph', async () => {
    const id = panel.bundle.reviews[0].target.id;
    await api.openReference('[[fr:node:' + id + '@' + g1 + ']]');
    await until(() => panel.bundle.graphVersion === g1, 'the historical graph');
    assert.strictEqual(panel.bundle.isCurrent, false);
    assert.ok(panel.panel.title.includes(g1));
    await panel.onMessage({ type: 'openVersion', graphVersion: null });
    await until(() => panel.bundle.isCurrent, 'the current graph again');
  });

  await check('a reference printed in a terminal becomes a link that opens the canvas', async () => {
    const token = '[[fr:graph:' + g1 + ']]';
    const links = api.links.terminal.provideTerminalLinks({ line: '> see ' + token + ' for the baseline' });
    assert.strictEqual(links.length, 1);
    assert.strictEqual(links[0].startIndex, 6);
    assert.strictEqual(links[0].length, token.length);
    await api.links.terminal.handleTerminalLink(links[0]);
    await until(() => panel.bundle.graphVersion === g1, 'the baseline graph opened from the terminal link');
    await panel.onMessage({ type: 'openVersion', graphVersion: null });
    await until(() => panel.bundle.isCurrent, 'the current graph again');
  });

  await check('a vscode:// link to a reference is handled', async () => {
    const id = panel.bundle.reviews[0].target.id;
    const token = '[[fr:node:' + id + '@' + g1 + ']]';
    const uri = vscode.Uri.parse('vscode://' + ID + '/open?ref=' + encodeURIComponent(token));
    await api.links.uri.handleUri(uri);
    await until(() => panel.bundle.graphVersion === g1, 'the historical graph opened from the URI');
    await panel.onMessage({ type: 'openVersion', graphVersion: null });
    await until(() => panel.bundle.isCurrent, 'the current graph again');
  });

  if (runsDir && fs.existsSync(path.join(runsDir, 'v2.json'))) {
    await check('run records imported through the panel link to their versions and turn "pending" into "observed"', async () => {
      await panel.importRun([path.join(runsDir, 'v1.json'), path.join(runsDir, 'v2.json')]);
      const runs = panel.bundle.runs;
      assert.strictEqual(runs.length, 2);
      assert.strictEqual(runs.filter((r) => r.applies).length, 1);
      const diff = panel.bundle.diff;
      const id = Object.keys(diff.nodes).find((k) => diff.nodes[k].status === 'changed');
      assert.strictEqual(diff.verification[id].state, 'observed');
      posted = [];
      await panel.onMessage({ type: 'compareRuns', a: 'r_demo_v1', b: 'r_demo_v2' });
      const cmp = await until(() => posted.find((m) => m.type === 'comparison'), 'the comparison');
      assert.strictEqual(cmp.comparison.earliestDifference.file, 'analysis/impute.py');
    });

    await realOnly('real webview: the comparison marks the first difference and the run tab shows it', async () => {
      await sleep(500);
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.strictEqual(p.tab, 'runs');
      assert.strictEqual(p.pendingBars, 0, 'the change has been observed, so no hatched bar');
      assert.ok(p.bars >= 1);
      assert.strictEqual(p.selected, 1, 'the earliest difference is selected');
      return p.boxes + ' boxes after the comparison';
    });

    await realOnly('real webview: pinned steps show the values both runs recorded, in the panel under the graph', async () => {
      const early = posted.find((m) => m.type === 'comparison').comparison.earliestDifference.node;
      panel.post({ type: 'pin', nodeId: changedId, on: true });
      panel.post({ type: 'pin', nodeId: early, on: true });
      await sleep(500);
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.strictEqual(p.pins, 2);
      assert.deepStrictEqual([p.valuesPlace, p.dockShown], ['panel', true]);
      assert.strictEqual(p.valuePanels, 2, 'one cell per pinned step');
      assert.ok(p.valueRows >= 2, 'values shown: ' + p.valueRows);
      assert.ok(/A and B differ/.test(p.valueText) && /1\.875/.test(p.valueText), p.valueText);
      return p.valuePanels + ' panels, ' + p.valueRows + ' values: ' + p.valueText.slice(0, 90);
    });

    await realOnly('real webview: a picture of the canvas during the run comparison', async () => snapshot('vscode-canvas-run-comparison.png'));

    await check('asking for a picture a run does not have is answered, not left hanging', async () => {
      posted = [];
      await panel.onMessage({ type: 'preview', runId: 'r_demo_v2', key: 'p_nope' });
      const answer = await until(() => posted.find((m) => m.type === 'preview'), 'the answer to the picture request');
      assert.ok(!answer.uri && /no preview/.test(answer.error), JSON.stringify(answer));
    });

    if (fs.existsSync(PICTURES)) {
      await check('a picture kept in a run record reaches the canvas as an image', async () => {
        const rec = JSON.parse(fs.readFileSync(PICTURES, 'utf8'));
        const key = Object.keys(rec.previews)[0];
        // a run of another program: the store keeps it, tied to no graph of this project
        await panel.cli(['run', 'import', PICTURES]);
        posted = [];
        await panel.onMessage({ type: 'preview', runId: rec.runId, key });
        const answer = await until(() => posted.find((m) => m.type === 'preview'), 'the picture');
        assert.ok(/^data:image\/png;base64,iVBOR/.test(answer.uri || ''), JSON.stringify(answer).slice(0, 200));
        assert.strictEqual(answer.uri.length, 'data:image/png;base64,'.length + rec.previews[key].length);
        return Object.keys(rec.previews).length + ' pictures in the record, one fetched (' + Math.round(answer.uri.length / 1024) + ' KB)';
      });
    }
  }

  await check('steps grouped into a stage from the canvas: kept beside the graph, renamed, dissolved', async () => {
    const snap = () => panel.bundle.snapshot;
    const top = () => snap().nodes.find((n) => n.id === snap().entry.root).children;
    const stages = () => snap().nodes.filter((n) => n.kind === 'group' && n.flow === snap().entry.flow);
    const before = top();
    const version = panel.bundle.graphVersion;
    assert.strictEqual(stages().length, 0);
    await panel.onMessage({ type: 'stage', op: 'add', nodes: [before[1], before[2]], title: 'Prepare the data' });
    await until(() => stages().length === 1, 'the stage');
    const stage = stages()[0];
    assert.strictEqual(stage.label, 'Prepare the data');
    assert.ok(stage.author.startsWith('human:'), 'the person at the canvas is the author: ' + stage.author);
    assert.strictEqual(stage.basis, 'manual');
    assert.deepStrictEqual(stage.children, [before[1], before[2]]);
    assert.deepStrictEqual(top(), [before[0], stage.id].concat(before.slice(3)));
    assert.ok(stage.writes.length >= 1 && stage.reads.length >= 1, 'a stage says what it takes in and hands on');
    assert.strictEqual(panel.bundle.graphVersion, version, 'grouping steps does not make a new graph version');
    const file = path.join(api.host.storeDirResolved(folder), 'stages.json');
    assert.ok(fs.existsSync(file), 'kept in the review store');
    let note = '';
    if (!STUB) {
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.deepStrictEqual([p.stages, p.stagesClosed, p.selected], [1, 1, 1], 'the new stage is on the canvas, folded and selected');
      note = p.boxes + ' cards with the stage folded; ';
    }
    await panel.onMessage({ type: 'stage', op: 'rename', id: stage.id, title: 'Split and impute', note: 'no test rows in the fit' });
    await until(() => stages().length === 1 && stages()[0].label === 'Split and impute', 'the new name');
    assert.strictEqual(stages()[0].title, 'no test rows in the fit');
    assert.strictEqual(stages()[0].id, stage.id, 'a renamed stage is the same node');
    // an assistant may add stages through the command line, but not undo a person's
    const refused = await api.host.cli(folder, ['stage', 'remove', stage.id, '--entry', panel.entry, '--author', 'ai:test']).then(() => null, (err) => err);
    assert.ok(refused && refused.code === 'human-required', 'an assistant cannot dissolve a stage a person made');
    await panel.onMessage({ type: 'stage', op: 'remove', id: stage.id });
    await until(() => stages().length === 0, 'the stage to be dissolved');
    assert.deepStrictEqual(top(), before);
    return note + 'grouped, renamed, dissolved; graph version unchanged';
  });

  await check('the project overview: a scan finds where the project starts, what it reads and writes, and opens the flow', async () => {
    const op = await api.OverviewPanel.open(api.host, folder);
    await until(() => op.data, 'the overview');
    const d = op.data;
    const first = d.entries[0];
    assert.strictEqual(first.entry, 'run_analysis.py::main');
    assert.ok(first.why.some((w) => w.kind === 'run' || w.kind === 'root'), JSON.stringify(first.why));
    assert.ok(first.analysis.ok && first.analysis.functions >= 5 && first.analysis.steps > 20, JSON.stringify(first.analysis));
    assert.strictEqual(first.analyzed, true, 'its flow is already in the store');
    assert.ok(d.inputs.files.length >= 1, 'it reads the measurements');
    assert.ok(d.outputs.files.length >= 1, 'it writes its outputs');
    assert.ok(d.parts.some((p) => p.file === 'analysis/impute.py'));
    assert.strictEqual(d.project.parseErrors.length, 0);
    // what the reader adds in words is kept beside what was found, under their name
    await op.onMessage({ type: 'note', section: 'about', content: 'Estimates a treatment effect after filling in missing values.' });
    await until(() => (op.data.notes || []).length === 1, 'the note');
    assert.ok(op.data.notes[0].author.startsWith('human:'));
    let note = '';
    if (!STUB) {
      await until(() => op.ready, 'the overview page');
      await sleep(400);
      op.probe();
      const p = await until(() => op.lastProbe, 'the overview page to answer', 15000);
      assert.deepStrictEqual(p.errors, []);
      assert.ok(p.entries >= 1 && p.firstEntry === 'main', JSON.stringify(p));
      assert.deepStrictEqual([p.sections, p.notes, p.aiNotes, p.styled], [5, 1, 0, true], JSON.stringify(p));
      assert.ok(p.rows >= 3 && p.parts >= 3, JSON.stringify(p));
      note = p.entries + ' entries, ' + p.rows + ' rows, ' + p.parts + ' files on the page; ';
    }
    await op.onMessage({ type: 'unnote', id: op.data.notes[0].id });
    await until(() => (op.data.notes || []).length === 0, 'the note to be removed');
    // an entry is one click from its flow
    const fp = await op.onMessage({ type: 'openEntry', entry: first.entry });
    assert.strictEqual(fp, panel, 'the canvas of that entry');
    op.panel.dispose();
    await sleep(STUB ? 10 : 600);
    return note + d.entries.length + ' entries found, first ' + first.entry;
  });

  await check('the whole project as one graph: its entries under one root, on the same canvas', async () => {
    const fp = await vscode.commands.executeCommand('flowReview.projectGraph', folder);
    assert.ok(fp && fp !== panel, 'a canvas of its own');
    await until(() => fp.bundle && fp.ready, 'the project canvas');
    const snap = fp.bundle.snapshot;
    assert.strictEqual(snap.entry.kind, 'project');
    assert.strictEqual(fp.entry, ':project');
    const nodes = new Map(snap.nodes.map((n) => [n.id, n]));
    const top = nodes.get(snap.entry.root).children.map((id) => nodes.get(id));
    const main = top.find((n) => n.label === 'main');
    assert.ok(main && main.flags.includes('entry-point'), 'the entry of the project is a step of the project graph');
    assert.strictEqual(snap.contains['run_analysis.py::main'], panel.bundle.graphVersion, 'the same graph the entry has on its own');
    // what was recorded on a step under the entry is seen here too, and so are the entry's runs
    assert.strictEqual(fp.bundle.reviews.length, panel.bundle.reviews.length);
    assert.ok(fp.bundle.runs.some((r) => r.applies), 'a run of the entry can be shown on the project graph');
    let note = top.length + ' entries';
    if (!STUB) {
      await sleep(600);
      fp.probe();
      const p = await until(() => fp.lastProbe, 'the project canvas to answer a probe', 15000);
      assert.deepStrictEqual(p.errors, []);
      assert.strictEqual(p.boxes, top.length + 1, 'the project and its entries');
      assert.strictEqual(p.mode, 'net');
      note += '; ' + p.boxes + ' cards, ' + p.spine + ' links from the project';
    }
    fp.panel.dispose();
    panel.panel.reveal();
    await sleep(STUB ? 10 : 600);
    return note;
  });

  await check('a task for a command-line assistant is written into the review store, and nothing is started by itself', async () => {
    const store = path.resolve(api.host.storeDirResolved(folder)).toLowerCase();
    const job = await api.assistant.build(api.host, folder, 'stages', { tool: 'claude', entry: panel.entry });
    assert.ok(fs.existsSync(job.file));
    assert.ok(path.resolve(job.file).toLowerCase().startsWith(path.join(store, 'cache')), 'the task file is in the store\'s cache: ' + job.file);
    const text = fs.readFileSync(job.file, 'utf8');
    assert.ok(text.includes('stage set') && text.includes('--author ai:claude') && text.includes('Never pass `--human`'), text.slice(0, 300));
    assert.ok(text.includes('flowreview_cli.py') && text.includes(panel.entry));
    // Claude Code starts in the project; the store is inside it here, so nothing more has to be named
    assert.ok(job.command.startsWith('claude "Read the task in \'') && !job.command.includes('--add-dir'), job.command);
    assert.strictEqual(path.resolve(job.cwd).toLowerCase(), path.resolve(folder).toLowerCase());
    // Codex starts in the store and may write only there: the project is read-only for it
    const other = await api.assistant.build(api.host, folder, 'describe', { tool: 'codex' });
    assert.ok(/codex(\.exe)?"? --sandbox workspace-write --cd "/.test(other.command) && other.command.endsWith('and carry it out."'), other.command);
    assert.ok(other.python && !/WindowsApps/i.test(other.python) || other.warning, 'a sandboxed assistant gets a Python it can start, or the user is told: ' + other.python);
    assert.strictEqual(path.resolve(other.cwd).toLowerCase(), store);
    assert.ok(other.text.includes('overview note --section') && other.text.includes('--author ai:codex'));
    const review = await api.assistant.build(api.host, folder, 'review', { entry: panel.entry, template: 'mytool run {task}' });
    assert.ok(review.command.startsWith('mytool run ') && review.command.endsWith('.md'), review.command);
    return 'tasks: stages, describe, review';
  });

  await check('exporting through the panel writes the graph, runs and records to one JSON file', async () => {
    const file = path.join(dir || folder, 'export.json');
    const written = await panel.exportJson(file);
    assert.ok(written && fs.existsSync(file));
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    assert.strictEqual(data.snapshot.graphVersion, panel.bundle.graphVersion);
    assert.strictEqual(data.reviews.length, 1);
  });

  await realOnly('real webview: mouse and keyboard handlers respond (synthetic events)', async () => {
    panel.exercise();
    const r = (await until(() => panel.lastExercise, 'the interaction exercise', 20000)).report;
    assert.ok(!r.failed, r.failed);
    assert.deepStrictEqual(r.errors, []);
    assert.strictEqual(r.start, 7);
    assert.ok(r.afterExpandClick > 7, 'click on the expand control opens the callee');
    assert.strictEqual(r.selectedByClick, 1);
    assert.strictEqual(r.tabAfterClick, 'step');
    assert.strictEqual(r.selectedByCtrlClick, 2, 'ctrl-click adds to the selection');
    // double-click goes into the call: the callee alone, the way back above it; Backspace returns
    assert.deepStrictEqual([r.enter.focused, r.enter.root, r.enter.crumbs, r.enter.crumbsShown, r.enter.callerGone], [true, 'flowbox', 3, true, true], JSON.stringify(r.enter));
    // back at the entry, the line above the graph is still there: the project, then the entry function
    assert.deepStrictEqual(r.enter.trail, ['top', 'here'], JSON.stringify(r.enter));
    assert.ok(r.enter.cards >= 3, 'the callee has its steps: ' + r.enter.cards);
    assert.deepStrictEqual(r.enter.back, { focused: false, cards: 0, crumbsShown: false });
    assert.strictEqual(r.afterFold, 7, 'the control folds the step again');
    // levels: the top steps only, then one level more; Auto goes back to what the view opens by itself
    assert.strictEqual(r.levels.one, 7);
    assert.ok(r.levels.two > 12, 'level 2 opens the calls: ' + r.levels.two);
    assert.deepStrictEqual([r.levels.on, r.levels.auto, r.levels.level, r.levels.open], [2, 7, null, 0], JSON.stringify(r.levels));
    // two steps selected: a stage is offered, and named in the side panel
    assert.deepStrictEqual([r.group.offeredForOne, r.group.offered, r.group.form], [false, true, 1], JSON.stringify(r.group));
    assert.strictEqual(r.wheelPan, -120, 'wheel scrolls');
    assert.ok(r.wheelZoom[1] > r.wheelZoom[0], 'ctrl+wheel zooms in');
    assert.deepStrictEqual(r.dragPan, [-80, -40], 'dragging the background pans');
    assert.strictEqual(r.selectedAfterBackgroundClick, 0);
    assert.strictEqual(r.selectedAfterEscape, 0);
    assert.strictEqual(r.selectedByEnter, 1, 'Enter on a focused step selects it');
    assert.ok(r.openedBySpace > 0, 'Space on a focused step opens it');
    assert.ok(r.searchHits >= 2 && r.searchVisibleHits >= 1 && r.boxesAfterSearch > 7, 'search opens the way to a hit');
    assert.strictEqual(r.searchIndexAfterEnter, 1);
    assert.strictEqual(r.hitsAfterClearing, 0);
    assert.strictEqual(r.tabByClick, 'records');
    assert.strictEqual(r.wiresMode, 'all');
    assert.ok(r.wiresInAllMode > 5);
    assert.deepStrictEqual({ mode: r.bundled.mode, bus: r.bundled.bus, columns: r.bundled.columns, legend: r.bundled.legend },
      { mode: 'bundle', bus: true, columns: 1, legend: true }, 'bundled: one line per container, and the legend says what it is');
    assert.ok(r.bundled.edges > 5, 'the same data edges, bundled: ' + r.bundled.edges);
    assert.strictEqual(r.wiresWhenOff, 0, 'the data-flow switch hides the data edges');
    assert.strictEqual(r.spineHidden, true, 'the control-flow switch hides the order of execution');
    assert.strictEqual(r.inspectorResize, 60, 'the grip resizes the inspector');
    // the view switch: the same steps as a nested outline with a spine, in rows, and back as a network
    assert.deepStrictEqual([r.outline.mode, r.outline.sameSteps, r.outline.graphEdges, r.outline.regions], ['outline', true, 0, 0]);
    assert.ok(r.outline.spine > 5, 'the outline has its spine: ' + r.outline.spine);
    assert.deepStrictEqual([r.rows.mode, r.rows.sameSteps, r.rows.spine, r.rows.free], ['rows', true, 0, false]);
    assert.ok(r.rows.graphEdges > 5 && r.rows.regions >= 1, JSON.stringify(r.rows));
    assert.deepStrictEqual([r.net.mode, r.net.sameSteps, r.net.spine, r.net.free], ['net', true, 0, true]);
    assert.strictEqual(r.net.graphEdges, r.rows.graphEdges, 'the network and the rows show the same edges');
    // network view: dragging a card moves it, and only it; a click does not; "Tidy up" puts it back
    assert.ok(Math.abs(r.move.by[0] - 90) <= 1 && Math.abs(r.move.by[1] - 50) <= 1, 'the card follows the pointer by (90, 50): ' + JSON.stringify(r.move));
    assert.deepStrictEqual([r.move.kept, r.move.otherStayed, r.move.sameEdges, r.move.selected, r.move.tidyOffered], [1, true, true, 0, true], JSON.stringify(r.move));
    assert.strictEqual(r.move.stillAfterClick, 1);
    assert.deepStrictEqual(r.move.afterTidy, { kept: 0, back: true, tidyOffered: false });
    // the pin control on a step: its values appear in the panel under the graph and the card stays as it was
    assert.deepStrictEqual([r.pin.pinned, r.pin.cells, r.pin.dockShown, r.pin.cardUnchanged], [1, 1, true, true], JSON.stringify(r.pin));
    assert.ok(r.pin.text.length > 5, 'the cell of the pinned step says something: ' + r.pin.text);
    // "on cards" moves the values under the card instead; the V key unpins
    assert.deepStrictEqual([r.pin.onCards.place, r.pin.onCards.taller, r.pin.onCards.dockHidden], ['cards', true, true], JSON.stringify(r.pin));
    assert.ok(r.pin.onCards.panels >= 1);
    assert.strictEqual(r.pin.afterKey, 0);
    return 'expand, select, multi-select, enter and back, fold, levels, group offer, wheel, zoom, drag, keys, search, tabs, layers, resize, view switch, move a card, pin values';
  });

  await check('references in a text document are links to the canvas', async () => {
    const id = panel.bundle.reviews[0].target.id;
    // a real file outside the project: nothing unsaved is left behind in the window
    const file = path.join(dir || folder, 'answer.md');
    fs.writeFileSync(file, 'answer: [[fr:node:' + id + '@' + panel.bundle.graphVersion + ']] done\n');
    const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(file));
    const links = await vscode.commands.executeCommand('vscode.executeLinkProvider', doc.uri);
    const mine = (links || []).filter((l) => l.target && l.target.scheme === 'command' && l.target.path === 'flowReview.openReference');
    assert.strictEqual(mine.length, 1);
  });

  await check('the tree lists the flow with its baseline', async () => {
    const items = await api.host.tree.getChildren();
    assert.strictEqual(items.length, 3);
    assert.strictEqual(items[0].label, 'Project overview');
    assert.strictEqual(items[0].command.command, 'flowReview.overview');
    // the project as one graph comes before its entries
    assert.strictEqual(items[1].description, 'the whole project as one graph');
    assert.strictEqual(items[2].label, 'main');
    assert.ok(String(items[2].children[0].label).startsWith('Baseline g_'));
  });

  await check('source files hold exactly what the test wrote, nothing else', async () => {
    const text = fs.readFileSync(path.join(folder, 'analysis', 'impute.py'), 'utf8');
    assert.ok(text.includes('column_median(train + test, column)'));
    assert.ok(!fs.existsSync(path.join(folder, '__pycache__')));
    assert.ok(!fs.existsSync(path.join(folder, 'analysis', '__pycache__')));
  });

  if (!STUB && out) {
    // leave a known view behind, so the reload check can tell that it came back
    panel.post({ type: 'reveal', nodeId: changedId });
    await sleep(500);
    const p = await probe();
    fs.writeFileSync(out + '.state', JSON.stringify({ boxes: p.boxes, graphVersion: p.graphVersion, tab: p.tab }));
  }

  save();
  const failed = results.filter((r) => !r.ok);
  if (failed.length) throw new Error(failed.length + ' integration check(s) failed: ' + failed.map((f) => f.name).join('; '));
}

/** Runs after the window was really reloaded (see selfTest in src/extension.js). */
async function afterReload() {
  const { out, results, save, check, dir } = harness();
  let api;
  let panel;
  const { probe, snapshot } = panelTools(() => panel, dir);
  const before = JSON.parse(fs.readFileSync(out + '.state', 'utf8'));

  await check('after a real window reload the canvas is restored by itself', async () => {
    api = await vscode.extensions.getExtension(ID).activate();
    panel = await until(() => api.FlowPanel.any(), 'the flow panel to be revived by VS Code', 60000);
    await until(() => panel.bundle && panel.ready, 'the revived canvas to load', 60000);
    assert.strictEqual(panel.entry, 'run_analysis.py::main');
    assert.strictEqual(panel.bundle.graphVersion, before.graphVersion);
  });

  await check('real webview: the restored canvas shows the same expanded view and tab as before the reload', async () => {
    await sleep(500);
    const p = await probe();
    assert.deepStrictEqual(p.errors, []);
    assert.strictEqual(p.boxes, before.boxes, 'expansion state survived the reload');
    assert.strictEqual(p.tab, before.tab);
    return p.boxes + ' boxes, tab "' + p.tab + '"';
  });

  await check('the baseline, the review record and the runs are still there after the reload', async () => {
    assert.ok(panel.bundle.entry.baseline);
    assert.strictEqual(panel.bundle.reviews.length, 1);
    assert.strictEqual(panel.bundle.reviews[0].status, 'confirmed');
    // the two runs of the demo, and the run with pictures imported for the picture check
    assert.strictEqual(panel.bundle.runs.length, fs.existsSync(PICTURES) ? 3 : 2);
  });

  await check('real webview: a picture of the restored canvas', async () => snapshot('vscode-canvas-after-reload.png'));

  save();
  const failed = results.filter((r) => !r.ok);
  if (failed.length) throw new Error(failed.length + ' integration check(s) failed: ' + failed.map((f) => f.name).join('; '));
}

module.exports = { run, afterReload };
