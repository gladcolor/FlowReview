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
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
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
  // one control of the side panel, pressed in the webview itself: found by what it does (a select, with the value to choose)
  const press = async (act, value) => {
    getPanel().press(act, value);
    const r = await until(() => getPanel().lastPress, 'the canvas to press "' + act + '"', 15000);
    assert.ok(r.found, 'missing control ' + act);
    assert.ok(r.done, 'could not press ' + act + ' ' + JSON.stringify(value));
    await sleep(500);
    return r;
  };
  return { probe, snapshot, press };
}

async function run() {
  const { out, results, save, check, realOnly, dir } = harness();
  const folder = vscode.workspace.workspaceFolders[0].uri.fsPath;
  const runsDir = process.env.FLOWREVIEW_TEST_RUNS;
  let api;
  let panel;
  let posted = [];
  const { probe, snapshot, press } = panelTools(() => panel, dir);

  await check('extension activates and registers its commands', async () => {
    const ext = vscode.extensions.getExtension(ID);
    assert.ok(ext, 'extension ' + ID + ' not found');
    api = await ext.activate();
    // the pictures this run takes are kept in the repository: the person the scenario acts as is named
    // by the runner, not after whoever sits at this machine (tools/run_integration.py)
    if (!STUB && process.env.FLOWREVIEW_TEST_REVIEWER && api.host) api.host._userName = process.env.FLOWREVIEW_TEST_REVIEWER;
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

  await realOnly('the first-run walkthrough is known to VS Code and opens', async () => {
    const walk = vscode.extensions.getExtension(ID).packageJSON.contributes.walkthroughs[0];
    // VS Code shows a walkthrough in its Welcome page. Its API does not say what that page shows,
    // only that such a page is the tab in front: that much is checked here, and the pages
    // themselves by tests/js/manifest.test.js.
    const tabs = () => vscode.window.tabGroups.all.flatMap((g) => g.tabs);
    const before = tabs().map((tab) => tab.label);
    await vscode.commands.executeCommand('workbench.action.openWalkthrough', ID + '#' + walk.id, false);
    const front = () => vscode.window.tabGroups.activeTabGroup.activeTab;
    await until(() => front() && front().input === undefined, 'a page of the workbench (not an editor) to be in front; tabs: ' + tabs().map((tab) => tab.label).join(', '));
    const name = front().label;
    const opened = tabs().filter((tab) => before.indexOf(tab.label) < 0);
    if (opened.length) await vscode.window.tabGroups.close(opened);
    return walk.steps.length + ' steps; shown in the page "' + name + '"' + (opened.length ? '' : ' (which was open already)');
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

  await check('a change the editor did not tell of is found by looking at the folder', async () => {
    const sweep = api.host.sweep;
    await until(() => sweep.known.size, 'the first look at the folder');
    await until(async () => { await sweep.look(); return !panel.loading; }, 'the canvas to be idle');
    const known = Array.from(sweep.known.values())[0];
    const [name, one] = Array.from(known).find(([file]) => file.endsWith('impute.py'));
    known.set(name, Object.assign({}, one, { stamp: 'as it was' }));       // as if nobody had told of the change above
    let read = 0;
    panel.load = function (opts) {
      if (opts.analyze) read += 1;
      return Object.getPrototypeOf(panel).load.call(panel, opts);
    };
    try {
      await until(async () => { await sweep.look(); return read; }, 'the canvas to read the source again', 15000);
      await until(() => !panel.loading, 'the canvas to be idle');
    } finally {
      delete panel.load;
    }
    return known.size + ' files looked at';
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
    // on a fast disk the watcher of stages.json reloads first; the reload that folds the card follows it
    await until(() => stages().length === 1 && !panel.loading, 'the stage');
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
    const main = top.find((n) => n.entry && n.entry.key === 'run_analysis.py::main');
    assert.strictEqual(main.label, 'run_analysis · main', 'a `main` is told from other scripts\' by its file');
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
    assert.ok(/codex(\.exe)?"? --sandbox workspace-write --cd "?/.test(other.command) && other.command.endsWith('and carry it out."'), other.command);
    assert.deepStrictEqual(other.argv.slice(1, 4), ['--sandbox', 'workspace-write', '--cd'], 'the same as a list of arguments');
    assert.ok(other.python && !/WindowsApps/i.test(other.python) || other.warning, 'a sandboxed assistant gets a Python it can start, or the user is told: ' + other.python);
    assert.strictEqual(path.resolve(other.cwd).toLowerCase(), store);
    assert.ok(other.text.includes('overview note --section') && other.text.includes('--author ai:codex'));
    const review = await api.assistant.build(api.host, folder, 'review', { entry: panel.entry, template: 'mytool run {task}' });
    assert.ok(review.command.startsWith('mytool run ') && review.command.endsWith('.md'), review.command);
    return 'tasks: stages, describe, review';
  });

  await check('what a step does, in the reader\'s words: laid over the graph, shown first, taken back', async () => {
    const snap = () => panel.bundle.snapshot;
    const version = panel.bundle.graphVersion;
    const step = snap().nodes.find((n) => n.kind === 'return' && n.flow === snap().entry.flow);
    assert.ok(step && !step.title, 'a step whose source does not say what it does: ' + (step && step.label));
    await panel.onMessage({ type: 'caption', op: 'set', id: step.id, text: 'Hand the report back to the caller.' });
    const now = () => snap().nodes.find((n) => n.id === step.id);
    await until(() => now().title === 'Hand the report back to the caller.', 'the caption');
    assert.strictEqual(now().titleBasis, 'manual');
    assert.ok(String(now().titleBy).startsWith('human:'));
    assert.strictEqual(panel.bundle.graphVersion, version, 'a caption does not make a new graph version');
    assert.ok(fs.existsSync(path.join(api.host.storeDirResolved(folder), 'captions.json')), 'kept in the review store');
    let note = 'captioned';
    if (!STUB) {
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.strictEqual(p.read, 'behavior');
      assert.ok(p.saying >= 1, 'the card leads with what the step does');
      note += '; ' + p.saying + ' card(s) lead with their words';
    }
    // an assistant can be asked to say it for the rest; its task goes through the same command
    const job = await api.assistant.build(api.host, folder, 'captions', { tool: 'claude', entry: panel.entry });
    assert.ok(job.text.includes('caption list --entry') && job.text.includes('caption set') && job.text.includes('"author": "ai:claude"'), job.text.slice(0, 400));
    await panel.onMessage({ type: 'caption', op: 'remove', id: step.id });
    await until(() => !now().title, 'the caption to go');
    return note + ', task for an assistant built, taken back';
  });

  await check('a change asked for on a step: kept on the step, and handed on only as a separate act', async () => {
    const step = panel.bundle.snapshot.nodes.find((n) => n.label === 'write_outputs');
    assert.ok(step, 'the step that writes the outputs');
    const before = panel.bundle.reviews.length;
    await panel.onMessage({ type: 'addRequest', target: 'node:' + step.id, content: 'Write the medians with two decimals.' });
    await until(() => panel.bundle.reviews.length === before + 1, 'the request');
    const req = panel.bundle.reviews.find((r) => r.kind === 'request');
    assert.ok(req.author.startsWith('human:') && req.status === 'open' && !req.proposed, JSON.stringify(req).slice(0, 200));
    assert.strictEqual(panel.bundle.requests[req.id].state, 'asked');
    // Asking starts nothing. What an assistant would be given names the step, what was asked,
    // how to report, and that the person decides; it is started in the project, where it has to write.
    const job = await api.assistant.build(api.host, folder, 'change', { tool: 'codex', request: req.id });
    for (const part of ['Write the medians with two decimals.', 'write_outputs', '[[fr:review:' + req.id + ']]', 'request report ' + req.id, '--author ai:codex', 'Do not commit', 'Never pass `--human`']) {
      assert.ok(job.text.includes(part), 'the task says: ' + part);
    }
    assert.ok(/codex(\.exe)?"? --sandbox workspace-write --cd "?/.test(job.command), job.command);
    assert.strictEqual(path.resolve(job.argv[job.argv.indexOf('--cd') + 1]).toLowerCase(), path.resolve(folder).toLowerCase(), 'a change is made in the project');
    assert.strictEqual(path.resolve(job.cwd).toLowerCase(), path.resolve(folder).toLowerCase(), 'a change is made in the project');
    assert.ok(path.basename(job.file).includes(req.id), job.file);
    const claude = await api.assistant.build(api.host, folder, 'change', { tool: 'claude', request: req.id });
    assert.ok(claude.command.startsWith('claude "Read the task in \''), claude.command);
    assert.ok(claude.text.includes('--author ai:claude'));
    let note = 'asked; tasks for Codex and Claude Code built, nothing started';
    if (!STUB) {
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.ok(p.requestMarks >= 1, 'the card of the step says a change is asked for');
      note += '; ' + p.requestMarks + ' card(s) marked';
    }
    // what an assistant reports is its account, shown as such; the step has not changed, and the state says so
    await api.host.cli(folder, ['request', 'report', req.id, '--author', 'ai:codex', '--content', 'Rounded the medians in write_outputs.']);
    await panel.load({ quiet: true });
    assert.strictEqual(panel.bundle.requests[req.id].state, 'reported');
    assert.strictEqual(panel.bundle.requests[req.id].report.by, 'ai:codex');
    // only the person closes it
    await panel.onMessage({ type: 'updateReview', id: req.id, status: 'superseded' });
    await until(() => panel.bundle.requests[req.id].state === 'withdrawn', 'the withdrawal');
    return note + '; reported, withdrawn';
  });

  await check('a run recorded from the canvas: nothing runs until it is started, and the record lands on the graph', async () => {
    const entry = panel.bundle.snapshot.entry;
    const outDir = path.join(os.tmpdir(), 'flowreview-recorded-' + Date.now());
    const typed = JSON.stringify({ out_dir: outDir });
    const job = await api.record.build(api.host, folder, entry, typed, 'from the test');
    for (const part of ['flowreview_record.py', '--import', '--call-json', '--entry']) assert.ok(job.command.includes(part), job.command);
    assert.strictEqual(job.argv[job.argv.indexOf('--entry') + 1], entry.key);
    assert.strictEqual(path.resolve(job.cwd).toLowerCase(), path.resolve(folder).toLowerCase());
    // what was typed is kept in the store, for the recorder to read and for the next time
    const saved = JSON.parse(fs.readFileSync(job.callFile, 'utf8'));
    assert.deepStrictEqual(saved.kwargs, { out_dir: outDir }, 'plain {"name": value} are keyword arguments');
    assert.strictEqual(api.record.lastCall(api.host, folder, entry.key), typed);
    assert.ok(!fs.existsSync(outDir), 'building the command runs nothing');
    // what the terminal does once the person says yes
    const before = panel.bundle.runs.length;
    const done = cp.spawnSync(job.python, job.argv, { cwd: job.cwd, encoding: 'utf8' });
    assert.strictEqual(done.status, 0, done.stderr);
    assert.ok(fs.existsSync(path.join(outDir, 'report.json')), 'the code ran and wrote its report');
    await panel.load({ quiet: true });
    // (the canvas also follows the store by itself, and a load asked for while one is under way
    // comes back with the earlier answer: wait for the record instead of counting at once)
    await until(() => panel.bundle.runs.length === before + 1, 'the recorded run to show: ' + panel.bundle.runs.length + ' runs, ' + before + ' before');
    const run = panel.bundle.runs.find((r) => r.label === 'from the test');
    assert.ok(run && run.applies, 'the run is of the graph on the canvas: ' + JSON.stringify(run).slice(0, 200));
    assert.ok(run.observations > 5, 'steps observed: ' + run.observations);
    fs.rmSync(outDir, { recursive: true, force: true });
    // the whole project is not something to run
    assert.strictEqual(await api.record.launch(api.host, folder, { kind: 'project', key: ':project' }), null);
    let note = run.observations + ' steps observed in the recorded run';
    if (STUB) {
      // The dialogs, with a person's answers scripted: arguments that are not JSON are refused in the
      // box; a dismissed confirmation starts nothing; a yes types the command into a terminal.
      const terms = () => vscode.window.__terminals().length;
      const t0 = terms();
      vscode.window.__script([{ input: '{not json' }]);
      assert.strictEqual(await api.record.launch(api.host, folder, entry), null);
      assert.ok(/Not valid JSON/.test(vscode.window.__dialogs().slice(-1)[0].problem), 'the box says what is wrong');
      vscode.window.__script([{ input: typed }]);
      assert.strictEqual(await api.record.launch(api.host, folder, entry), null, 'the confirmation was dismissed');
      assert.strictEqual(terms(), t0, 'nothing was started');
      const asked = vscode.window.__dialogs().slice(-1)[0];
      assert.ok(asked.modal && /EXECUTES your code/.test(asked.detail) && asked.detail.includes('flowreview_record.py'), JSON.stringify(asked).slice(0, 300));
      vscode.window.__script([{ input: typed }, { button: 'Run and record' }]);
      const started = await api.record.launch(api.host, folder, entry);
      assert.ok(started && started.started);
      assert.strictEqual(terms(), t0 + 1);
      const term = vscode.window.__terminals().slice(-1)[0];
      assert.deepStrictEqual(term.sent, [started.command]);
      assert.ok(term.sent[0].includes('--import') && term.sent[0].includes('--call-json'));
      note += '; the box, the confirmation and the terminal answered as scripted';
    } else {
      // In VS Code itself: the line is typed into a terminal of the person's own shell, as it is after
      // a yes. Nobody reloads the canvas: the record lands in the store and the canvas follows.
      const out2 = path.join(os.tmpdir(), 'flowreview-typed-' + Date.now());
      const job2 = await api.record.build(api.host, folder, entry, JSON.stringify({ out_dir: out2 }), 'from the terminal');
      api.record.start(job2, 'Flow Review: run (test)');
      await until(() => panel.bundle.runs.some((r) => r.label === 'from the terminal'), 'the run typed into the terminal to show on the canvas: ' + job2.command, 90000);
      const typed = panel.bundle.runs.find((r) => r.label === 'from the terminal');
      assert.ok(typed.applies && typed.observations > 5, JSON.stringify(typed).slice(0, 200));
      assert.ok(fs.existsSync(path.join(out2, 'report.json')), 'the code ran in the terminal and wrote its report');
      job2.terminal.dispose();
      fs.rmSync(out2, { recursive: true, force: true });
      note += '; typed into a terminal of VS Code (' + path.basename(String(vscode.env.shell)) + ') and seen on the canvas without a reload';
    }
    return note;
  });

  await check('several requests go to an assistant as one task, and a second assistant in the same function is warned about', async () => {
    const nodes = panel.bundle.snapshot.nodes;
    const byCode = (re) => nodes.find((n) => n.kind !== 'entry' && re.test(n.code || ''));
    const fill = byCode(/^train_filled = fill\(/);
    const effect = byCode(/^effect = means/);
    assert.ok(fill && effect, 'two more steps of the demo to ask about');
    const ask = async (id, content) => {
      const known = new Set(panel.bundle.reviews.map((r) => r.id));
      await panel.onMessage({ type: 'addRequest', target: 'node:' + id, content });
      await until(() => panel.bundle.reviews.some((r) => !known.has(r.id) && r.kind === 'request'), 'the request');
      return panel.bundle.reviews.find((r) => !known.has(r.id) && r.kind === 'request');
    };
    // three requests left on a walk through the flow: two in one function, one in another
    const a = await ask(changedId, 'Together: fit on the training rows.');
    const b = await ask(fill.id, 'Together: leave the rows that were passed in untouched.');
    const c = await ask(effect.id, 'Together: report the effect as a ratio.');
    const where = (r) => panel.bundle.requests[r.id];
    try {
      // one task for all three: those of one function next to each other, and a report asked on each
      const job = await api.assistant.build(api.host, folder, 'change', { tool: 'codex', request: [c.id, a.id, b.id] });
      assert.deepStrictEqual(job.requestIds.slice().sort(), [a.id, b.id, c.id].sort());
      assert.ok(Math.abs(job.requestIds.indexOf(a.id) - job.requestIds.indexOf(b.id)) === 1, 'the two in one function follow each other: ' + job.requestIds.join());
      assert.ok(/3 changes are asked for/.test(job.text) && /Change 3 of 3/.test(job.text), job.text.slice(0, 900));
      assert.ok(/Report on each request separately/.test(job.text));
      for (const r of [a, b, c]) assert.ok(job.text.includes('request `' + r.id + '`'), r.id);
      assert.ok(/part of this task\)/.test(job.text) && !/not part of this task/.test(job.text), 'each of the two in one function names the other as part of the task');
      assert.ok(/assistant-task-change-3-[0-9a-f]{8}\.md$/.test(job.file), job.file);
      // handed on alone, the task names what else is asked for in the function and says to leave it
      const alone = await api.assistant.build(api.host, folder, 'change', { tool: 'codex', request: a.id });
      assert.ok(/Also asked for in this function/.test(alone.text) && /not part of this task/.test(alone.text), alone.text.slice(0, 900));
      assert.deepStrictEqual(alone.requestIds, [a.id]);

      if (STUB) {
        // the person hands the first one on alone
        vscode.window.__script([{ pick: 'codex' }, { button: 'Start Codex' }]);
        await panel.onMessage({ type: 'handRequest', id: a.id });
        await until(() => where(a).state === 'handed', 'the handoff of the first');
      } else {
        // (in VS Code itself nobody is there to answer the dialog: the handoff is noted as the extension notes it)
        await api.host.cli(folder, ['request', 'handoff', a.id], { to: 'codex', human: true, by: 'tester' });
        await panel.load({ quiet: true });
        await until(() => where(a).state === 'handed', 'the handoff of the first');
      }
      // an assistant is at work in `impute_missing` now: handing on another request there is warned about
      const busy = await api.assistant.clashes(api.host, folder, [b.id, c.id]);
      assert.deepStrictEqual(busy.map((r) => r.id), [a.id]);
      assert.deepStrictEqual((await api.assistant.clashes(api.host, folder, [c.id])).map((r) => r.id), [], 'another function: nobody in the way');
      if (STUB) {
        const t0 = vscode.window.__terminals().length;
        vscode.window.__script([{ pick: 'codex' }]);
        await panel.onMessage({ type: 'handRequests', ids: [b.id, c.id] });
        const asked = vscode.window.__dialogs().slice(-1)[0];
        assert.ok(asked.modal && /these 2 requests/.test(asked.text), JSON.stringify(asked).slice(0, 300));
        assert.ok(/1\. "Together: /.test(asked.detail) && /2\. "Together: /.test(asked.detail), asked.detail.slice(0, 400));
        assert.ok(/WAIT: "Together: fit on the training rows\." in `impute_missing` was handed to codex/.test(asked.detail), asked.detail.slice(0, 700));
        assert.strictEqual(vscode.window.__terminals().length, t0, 'dismissed: nothing starts');
        assert.strictEqual(where(b).state, 'asked');
        // said yes all the same: one terminal, one command, and the handoff is noted on each
        vscode.window.__script([{ pick: 'codex' }, { button: 'Start Codex' }]);
        await panel.onMessage({ type: 'handRequests', ids: [b.id, c.id] });
        await until(() => where(b).state === 'handed' && where(c).state === 'handed', 'the handoff of both');
        assert.strictEqual(vscode.window.__terminals().length, t0 + 1);
        const term = vscode.window.__terminals().slice(-1)[0];
        assert.ok(/assistant-task-change-2-[0-9a-f]{8}\.md/.test(term.sent[0]), term.sent[0]);
        assert.strictEqual(where(b).handoff.task, where(c).handoff.task, 'one task for both');
      }
    } finally {
      // the scenario goes on without them
      for (const r of [a, b, c]) await panel.onMessage({ type: 'updateReview', id: r.id, status: 'superseded' });
      await until(() => [a, b, c].every((r) => where(r).state === 'withdrawn'), 'the three to be withdrawn');
    }
    return 'three asked, one task; a clash in `impute_missing` is said before anything starts';
  });

  await check('the whole loop on one step: asked, handed on, changed, observed, accepted as a check, and the check catches the next change', async () => {
    const file = path.join(folder, 'analysis', 'impute.py');
    const wrong = fs.readFileSync(file, 'utf8');
    assert.ok(wrong.includes('column_median(train + test, column)'), 'the scenario is on the version that lets the test rows in');
    const spawn = (job) => cp.spawnSync(job.python, job.argv, { cwd: job.cwd, encoding: 'utf8' });
    // something an assistant may leave behind on the way: no step of the graph, and said all the same
    const left = path.join(folder, 'left-behind.txt');

    const steps = [];
    try {
    // 1. asked for on the step, without opening a source file
    await panel.onMessage({ type: 'addRequest', target: 'node:' + changedId, content: 'Fit the median on the training rows only.' });
    await until(() => panel.bundle.reviews.some((r) => r.kind === 'request' && r.status === 'open'), 'the request');
    const req = panel.bundle.reviews.find((r) => r.kind === 'request' && r.status === 'open');
    const where = () => panel.bundle.requests[req.id];
    assert.strictEqual(where().state, 'asked');
    steps.push('asked');

    // 2. handed to an assistant: the person picks one and says yes; a terminal gets the command
    if (STUB) {
      const t0 = vscode.window.__terminals().length;
      vscode.window.__script([{ pick: 'codex' }]);
      await panel.onMessage({ type: 'handRequest', id: req.id });
      assert.strictEqual(vscode.window.__terminals().length, t0, 'dismissing the confirmation starts nothing');
      assert.strictEqual(where().state, 'asked');
      const asked = vscode.window.__dialogs().slice(-1)[0];
      assert.ok(asked.modal && /EDIT files in/.test(asked.detail) && asked.detail.includes('Fit the median on the training rows only.'), JSON.stringify(asked).slice(0, 400));
      vscode.window.__script([{ pick: 'codex' }, { button: 'Start Codex' }]);
      await panel.onMessage({ type: 'handRequest', id: req.id });
      await until(() => where().state === 'handed', 'the handoff to be noted');
      assert.strictEqual(where().handoff.to, 'codex');
      const term = vscode.window.__terminals().slice(-1)[0];
      assert.ok(/--sandbox workspace-write --cd "?/.test(term.sent[0]) && term.sent[0].includes('assistant-task-change-' + req.id), term.sent[0]);
      assert.strictEqual(path.resolve(term.opts.cwd).toLowerCase(), path.resolve(folder).toLowerCase());
      steps.push('handed to Codex (scripted yes)');
    }

    // 3. what the assistant does: one line of the source. The flow is read again and the request says so.
    const helper = !STUB && process.env.FLOWREVIEW_TEST_ASSISTANT;
    if (!STUB && !helper) {
      // (in VS Code itself nobody is there to answer the dialog: the handoff is noted as the extension notes it,
      // and with it the files of the project as they are before anything is changed)
      await api.host.cli(folder, ['request', 'handoff', req.id], { to: 'codex', human: true, by: 'tester' });
      await panel.load({ quiet: true });
      await until(() => where().state === 'handed', 'the handoff to be noted');
    }
    assert.ok(STUB || helper || where().handoff.files, 'the files of the project are noted with the handoff');
    if (helper) {
      // Asked for with `run_integration.py --assistant codex`: the request goes to a real assistant in a
      // terminal of VS Code, with the command the extension types after a yes. It reads the task, edits
      // the source of this copy of the demo and reports; nobody here touches the file.
      const job = await api.assistant.build(api.host, folder, 'change', { tool: helper, request: req.id });
      // what the terminal shows is kept, so that a run nobody watches can say what the person would have seen
      let shown = '';
      const seen = out ? out + '.assistant.txt' : null;
      const listen = vscode.window.onDidStartTerminalShellExecution
        ? vscode.window.onDidStartTerminalShellExecution(async (e) => {
          if (!job.terminal || e.terminal !== job.terminal) return;
          for await (const data of e.execution.read()) {
            shown += data;
            if (seen) fs.appendFileSync(seen, data);
          }
        })
        : null;
      let ended = null;
      const listenEnd = vscode.window.onDidEndTerminalShellExecution
        ? vscode.window.onDidEndTerminalShellExecution((e) => {
          if (job.terminal && e.terminal === job.terminal) ended = { exitCode: e.exitCode };
        })
        : null;
      // eslint-disable-next-line no-control-regex
      const plain = () => shown.replace(/\x1b\][^\x07\x1b]*(\x07|\x1b\\)/g, '').replace(/\x1b\[[0-9;?]*[ -\/]*[@-~]/g, '').replace(/[\x00-\x08\x0b-\x1f]/g, '').replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n').trim();
      await api.assistant.start(api.host, folder, job);
      await panel.load({ quiet: true });
      await until(() => where().state === 'handed' && where().handoff.to === helper, 'the handoff to be noted');
      const began = Date.now();
      let looked = Date.now();
      let asks = null;
      await until(async () => {
        // its report is a line in the store, which the canvas follows by itself; the store is not
        // written from here meanwhile, the assistant's own `analyze` does that
        if (where().report) return true;
        // An assistant that meets a folder for the first time asks the person whether it may work
        // there (Codex: "Folder access"). That is the person's to answer, in the terminal they see;
        // nobody answers it here. What is shown is noted and the scenario goes on by itself.
        const text = plain();
        if (!ended && Date.now() - began > 15000 && /Folder access|Do you trust|trust (this|the) (folder|files|directory)/i.test(text)) {
          asks = (/Folder access|Do you trust[^\n]*|trust (this|the) (folder|files|directory)[^\n]*/i.exec(text) || [''])[0].slice(0, 80);
          return true;
        }
        if (ended) {
          // the assistant's program is over and nothing was reported: it did not do the work
          await sleep(1500);
          await panel.load({ quiet: true });
          if (where().report) return true;
          throw new Error('the assistant ended (exit code ' + ended.exitCode + ') without reporting');
        }
        if (Date.now() - looked > 20000) {
          looked = Date.now();
          await panel.load({ quiet: true });
        }
        return false;
      }, 'the assistant to change the source and report', 420000).catch((err) => {
        job.terminal.dispose();
        if (listen) listen.dispose();
        if (listenEnd) listenEnd.dispose();
        throw new Error(err.message + '\nTyped into the terminal:\n' + job.command + '\nWhat the terminal showed (' + shown.length + ' characters, the end of it):\n' + plain().slice(-1800));
      });
      job.terminal.dispose();
      if (listen) listen.dispose();
      if (listenEnd) listenEnd.dispose();
      if (asks) {
        assert.strictEqual(fs.readFileSync(file, 'utf8'), wrong, 'nothing was changed before the person answered');
        steps.push('handed to ' + job.tool + ' in a terminal of VS Code: it started and asked the person "' + asks + '", which nobody here answers; the change was then made by the test');
        fs.writeFileSync(file, wrong.replace('column_median(train + test, column)', 'column_median(train, column)'));
      } else {
        const now = fs.readFileSync(file, 'utf8');
        assert.ok(now.includes('column_median(train, column)') && !now.includes('train + test'), 'the change that was asked for: ' + now.slice(0, 400));
        assert.strictEqual(where().report.by, job.author);
        steps.push('handed to ' + job.tool + ' in a terminal of VS Code, which changed the source and reported after ' + Math.round((Date.now() - began) / 1000) + ' s');
      }
    } else {
      fs.writeFileSync(file, wrong.replace('column_median(train + test, column)', 'column_median(train, column)'));
      fs.writeFileSync(left, 'a note made on the way\n');
    }
    await panel.load({ analyze: true, quiet: true });
    // (where runs of this very code are already on record, as here when the scenario imported the
    // demo's two runs, the request is "observed" at once: the evidence was there before the change was)
    await until(() => where().state === 'changed' || where().state === 'observed', 'the request to see the change');
    assert.strictEqual(where().changed, true);
    assert.deepStrictEqual(where().since.steps.map((s) => s.id), [changedId], 'nothing else differs from the graph it was asked on');
    steps.push('changed');
    // and on disk, beside the steps: compared with the files noted when the request was handed on
    const disk = where().files;
    assert.ok(disk && !disk.truncated, 'what differs on disk since the handoff: ' + JSON.stringify(where().handoff));
    assert.deepStrictEqual(disk.source, ['analysis/impute.py'], 'the source the graph reads shows as steps and is named apart');
    if (!helper) assert.deepStrictEqual([disk.added, disk.changed, disk.removed], [['left-behind.txt'], [], []]);
    steps.push('on disk beside the steps: ' + (disk.count ? disk.added.concat(disk.changed, disk.removed).join(', ') : 'nothing'));
    if (!STUB) {
      // the change as a whole, on the graph: the steps that differ are marked, wherever they are
      panel.post({ type: 'showChanges', id: req.id });
      await sleep(500);
      let p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.strictEqual(p.markedOf, 1);
      assert.strictEqual(p.marked, 1, 'the changed step is opened to and marked');
      panel.post({ type: 'showChanges', id: null });
      await sleep(300);
      p = await probe();
      assert.strictEqual(p.marked, 0, 'the marks are cleared');
      steps.push('shown on the graph');
    }

    // 4. a run of the new version, recorded: now there is evidence
    const outDir = path.join(os.tmpdir(), 'flowreview-loop-' + Date.now());
    const job = await api.record.build(api.host, folder, panel.bundle.snapshot.entry, JSON.stringify({ out_dir: outDir }), 'after the change');
    let done = spawn(job);
    assert.strictEqual(done.status, 0, done.stderr);
    const made = JSON.parse(done.stderr.trim().split('\n').pop()).runId;
    await panel.load({ quiet: true });
    await until(() => where().state === 'observed' && where().observedIn.indexOf(made) >= 0, 'the request to see the run');
    assert.strictEqual(where().observedIn[where().observedIn.length - 1], made, 'the latest run that saw the step comes last');
    steps.push('observed');

    // and what the change did to the values, in one place: the run on record from before against the one just made
    const eff = where().effect;
    assert.ok(eff && !eff.missing, JSON.stringify(eff || null).slice(0, 300));
    assert.strictEqual(eff.after.runId, made);
    assert.strictEqual(eff.before.graphVersion, req.graphVersion, 'a run of the graph the change was asked on');
    const hit = eff.moved.find((m) => m.relation === 'target');
    assert.ok(hit && hit.id === changedId && hit.state === 'different', JSON.stringify(hit || null));
    assert.ok(hit.values.some((v) => v.name === 'medians' && v.before !== v.after), JSON.stringify(hit.values));
    assert.ok(eff.moved.length > 5 && eff.moved.every((m) => m.kind !== 'entry'), 'the steps downstream moved too: ' + eff.moved.length);
    assert.strictEqual(eff.counts.elsewhere, 0, 'the graph leads from the change to every step that moved');
    assert.strictEqual(eff.result.state, 'different');
    assert.strictEqual(eff.sameCall, false, 'the two runs wrote to different folders, and that is said');
    assert.ok(eff.callDiffers.some((d) => d.name === 'out_dir'), JSON.stringify(eff.callDiffers));
    if (!STUB) {
      // the reader sees it in the request, on the step: opened, every step that moved is a line, and none is unexplained
      panel.post({ type: 'showEffect', id: req.id });
      await sleep(700);
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.strictEqual(p.tab, 'step');
      assert.ok(/recorded other values/.test(p.effectText), p.effectText);
      assert.strictEqual(p.effectSteps, eff.moved.length);
      assert.strictEqual(p.effectUnexplained, 0);
      // and, in the same request, the file that was left behind
      if (!helper) {
        assert.strictEqual(p.diskFiles, 1, p.diskText);
        assert.ok(/left-behind\.txt/.test(p.diskText), p.diskText);
      }
    }
    if (!helper) {
      // cleared away: nothing differs on disk beside the source the graph reads
      fs.unlinkSync(left);
      await panel.load({ quiet: true });
      await until(() => where().files && where().files.count === 0, 'the list of files to be empty again');
    }
    steps.push('what it did to the values: ' + eff.moved.length + ' steps moved, all of them following from the change');

    // 5. the person accepts, and what the run saw is kept as a check. What is kept is the run they
    // were shown: a run that is not one of this version's is refused, and the request stays open
    await panel.onMessage({ type: 'acceptRequest', id: req.id, check: true, run: 'r_not_on_record' });
    await panel.load({ quiet: true });
    assert.strictEqual(where().state, 'observed', 'not closed on a run nobody looked at');
    assert.strictEqual(panel.bundle.checks.length, 0);
    // and with no run named, none is picked for them: the latest one may be one nobody has seen
    await panel.onMessage({ type: 'acceptRequest', id: req.id, check: true, run: null });
    await panel.load({ quiet: true });
    assert.strictEqual(where().state, 'observed', 'not closed without a run that was shown');
    assert.strictEqual(panel.bundle.checks.length, 0);
    await panel.onMessage({ type: 'acceptRequest', id: req.id, check: true, run: eff.after.runId });
    await until(() => where().state === 'accepted' && panel.bundle.checks.length === 1, 'the acceptance and the check');
    const ck = () => panel.bundle.checks[0];
    assert.strictEqual(ck().basis.run, made, 'the check is what the run the person was shown observed');
    assert.strictEqual(ck().node.id, changedId);
    assert.strictEqual(ck().statement, 'Fit the median on the training rows only.');
    assert.strictEqual(ck().basis.request, req.id);
    assert.ok(String(ck().basis.confirmedBy).startsWith('human:'));
    assert.deepStrictEqual(ck().call.kwargs, { out_dir: outDir }, 'it will be called the way it was');
    assert.strictEqual(ck().state, 'not-run');
    steps.push('accepted, kept as a check');

    // 6. run again, nothing changed: the same
    const again = await api.record.buildCheck(api.host, folder, ck().id);
    assert.ok(again.command.includes('--check ' + ck().id), again.command);
    if (STUB) {
      done = spawn(again);
      assert.strictEqual(done.status, 0, done.stdout + done.stderr);
      await panel.load({ quiet: true });
      await until(() => ck().state === 'pass', 'the result of the check to show');
    } else {
      // in VS Code itself the check is typed into a terminal, and the canvas shows the result when it is there
      api.record.start(again, 'Flow Review: checks (test)');
      await until(() => ck().state === 'pass', 'the check typed into the terminal to show its result: ' + again.command, 90000);
      again.terminal.dispose();
      steps.push('the check run in a terminal of VS Code');
    }

    // 7. a later change brings the mistake back: the last result is about other code, and running it says "differs"
    fs.writeFileSync(file, wrong);
    await panel.load({ analyze: true, quiet: true });
    await until(() => ck().state === 'stale', 'the check to notice that the code changed');
    done = spawn(again);
    assert.strictEqual(done.status, 4, 'a check that fails says so in its exit code: ' + done.stdout);
    assert.ok(/FAIL/.test(done.stdout) && /medians/.test(done.stdout), done.stdout);
    await panel.load({ quiet: true });
    await until(() => ck().state === 'fail', 'the failed check to show');
    assert.ok(ck().lastRun.diffs.some((d) => d.name === 'medians'), JSON.stringify(ck().lastRun.diffs));
    steps.push('the check caught the next change');
    if (!STUB) {
      const p = await probe();
      assert.deepStrictEqual(p.errors, []);
      assert.ok(p.checkMarks >= 1, 'the card of the step shows the check');
    }
    fs.rmSync(outDir, { recursive: true, force: true });
    } finally {
      // whatever happened, the scenario goes on with the source as it found it
      fs.rmSync(left, { force: true });
      if (fs.readFileSync(file, 'utf8') !== wrong) {
        fs.writeFileSync(file, wrong);
        await panel.load({ analyze: true, quiet: true });
      }
    }
    return steps.join(' -> ');
  });

  await check('a rule and what settles a request: stated on two calls, the rule fails on the mistaken code and is part of the task; the request names the run and the rule that will settle it, and is settled when the same call is recorded again and the rule holds', async () => {
    const file = path.join(folder, 'analysis', 'impute.py');
    const wrong = fs.readFileSync(file, 'utf8');
    assert.ok(wrong.includes('column_median(train + test, column)'), 'the scenario is on the version that lets the test rows in');
    const spawn = (job) => cp.spawnSync(job.python, job.argv, { cwd: job.cwd, encoding: 'utf8' });
    const outDir = path.join(os.tmpdir(), 'flowreview-rule-' + Date.now());
    const record = async (data, label) => {
      const job = await api.record.build(api.host, folder, panel.bundle.snapshot.entry, JSON.stringify({ data_path: data, out_dir: outDir }), label);
      const done = spawn(job);
      assert.strictEqual(done.status, 0, done.stderr);
      await panel.load({ quiet: true });
      return JSON.parse(done.stderr.trim().split('\n').pop()).runId;
    };
    const rule = () => (panel.bundle.rules || [])[0];
    const steps = [];
    let req = null;
    try {
      // 1. the flow run twice: as it is, and with other values in the held-out rows only
      const a = await record('data/measurements.csv', 'from the test: the data as it is');
      const b = await record('data/measurements_heldout.csv', 'from the test: other values in the held-out rows');
      // 2. side by side, the person says what must hold between the two: only they can
      await panel.onMessage({ type: 'compareRuns', a, b });
      await sleep(300);
      await panel.onMessage({ type: 'addRule', node: changedId, a, b, expect: 'same', statement: 'Rows held out for testing never change what is fitted.' });
      await until(() => rule(), 'the rule');
      assert.strictEqual(rule().node.id, changedId);
      assert.deepStrictEqual(rule().differs.map((d) => d.name), ['data_path'], 'the two calls differ in the data and in nothing else');
      assert.ok(String(rule().basis.confirmedBy).startsWith('human:'));
      // it does not hold on this code: that is what makes it a requirement
      assert.strictEqual(rule().state, 'fail', JSON.stringify(rule().lastRun));
      const said = rule().lastRun.diffs.find((d) => d.name === 'medians');
      assert.ok(said && said.kind === 'later' && said.a !== said.b && !/sha256/.test(String(said.a)), 'the values of the later execution are shown, not a digest: ' + JSON.stringify(said));
      steps.push('stated on two runs, fails');
      if (!STUB) {
        panel.post({ type: 'reveal', nodeId: changedId, tab: 'step' });
        await sleep(600);
        const p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.ok(p.ruleMarks >= 1, 'the card of the step shows the rule');
        assert.ok(p.ruleRows >= 1 && p.ruleFailing >= 1, p.ruleText);
        assert.ok(/data_path/.test(p.ruleText) && /measurements_heldout/.test(p.ruleText), p.ruleText);
        assert.strictEqual(p.ruleForm, 1, 'under a comparison a rule can be stated on the step');
        steps.push('shown on the card and in the panel');
      }
      // an assistant cannot make or remove one
      const refused = await api.host.cli(folder, ['rule', 'remove', rule().id], { by: 'ai:codex' }).then(() => null, (err) => err);
      assert.ok(refused && refused.code === 'human-required', 'only a person removes a rule: ' + (refused && refused.message));
      // 3. the change is asked for with what will settle it: the first run to set it against, and the rule
      await panel.onMessage({ type: 'addRequest', target: 'node:' + changedId, content: 'Make this rule hold: rows held out for testing never change what is fitted.', plan: { before: a, rules: [rule().id], checks: [] } });
      await until(() => panel.bundle.reviews.some((r) => r.kind === 'request' && r.status === 'open' && /Make this rule hold/.test(r.content)), 'the request');
      req = panel.bundle.reviews.find((r) => r.kind === 'request' && r.status === 'open' && /Make this rule hold/.test(r.content));
      const where = () => panel.bundle.requests[req.id];
      const stands = () => (where().plan ? where().plan.items.map((i) => i.kind + ':' + i.state).join(' ') : 'no plan');
      const told = () => (panel.bundle.reviews.find((r) => r.id === req.id).history || []).filter((h) => h.action === 'planned').length;
      assert.strictEqual(req.request.verification.beforeRun, a);
      assert.deepStrictEqual(req.request.verification.rules, [rule().id]);
      assert.ok(String(req.request.verification.by).startsWith('human:'), 'what settles it is the person\'s to say');
      assert.strictEqual(stands(), 'change:asked before:kept after:waiting rule:fail');
      // an assistant cannot say what settles a request
      const notTheirs = await api.host.cli(folder, ['request', 'plan', req.id], { before: b, author: 'ai:codex' }).then(() => null, (err) => err);
      assert.ok(notTheirs && notTheirs.code === 'human-required', 'only a person says what settles a request: ' + (notTheirs && notTheirs.message));
      // the task for the change names the rule and how to run it, and the run to make and how
      const task = await api.assistant.build(api.host, folder, 'change', { tool: 'codex', request: req.id });
      assert.ok(task.text.includes('## What the person said will settle this request') && task.text.includes(' --like ' + a + '`'), 'the run to make is in the task: ' + (/.*--like .*/.exec(task.text) || [''])[0].slice(0, 300));
      assert.ok(task.text.includes('## Rules a person stated about this flow') && task.text.includes(rule().id), 'the rule is in the task');
      assert.ok(/DOES NOT HOLD/.test(task.text), 'and so is how it stands');
      // this rule by its id, and not `--rule all`: that would run the rules of every flow in the store
      assert.ok(task.text.includes('flowreview_record.py') && task.text.includes(' --rule ' + rule().id + '`'), 'and the command that runs it: ' + (/.*--rule .*/.exec(task.text) || [''])[0].slice(0, 300));
      assert.ok(!/--rule all/.test(task.text), 'only the rules of this task');
      steps.push('asked with what will settle it, which is in the task');
      // 4. run as it would be from the canvas: both calls are made, and the exit code says it fails
      const again = await api.record.buildRule(api.host, folder, rule().id);
      assert.ok(again.command.includes('--rule ' + rule().id), again.command);
      let done = spawn(again);
      assert.strictEqual(done.status, 4, 'a rule that does not hold says so in its exit code: ' + done.stdout + done.stderr);
      assert.ok(/^FAIL/m.test(done.stdout), done.stdout);
      // 5. the change is made; the last result is about other code until the rule is run again
      fs.writeFileSync(file, wrong.replace('column_median(train + test, column)', 'column_median(train, column)'));
      await panel.load({ analyze: true, quiet: true });
      await until(() => rule().state === 'stale', 'the rule to notice that the code changed');
      // 6. the step changed. Other runs of this version may have reached it: none was called as the run
      // from before was, so what the person asked to see is not there
      await until(() => stands() === 'change:changed before:kept after:none rule:stale', 'the request to say what is still open: ' + stands());
      assert.strictEqual(where().plan.open, 2);
      assert.ok(!where().plan.settled);
      assert.ok(where().effect && where().effect.missing === 'after' && where().effect.planned === a, JSON.stringify(where().effect).slice(0, 300));
      if (!STUB) {
        panel.post({ type: 'reveal', nodeId: changedId, tab: 'step' });
        await sleep(700);
        let p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.deepStrictEqual([p.planRows, p.planOk, p.planOpen, p.planSettled], [1, 2, 2, 0], p.planText);
        assert.ok(p.planText.includes(a), p.planText);
        assert.ok(p.acts.indexOf('plan-record') >= 0 && p.acts.indexOf('plan-run') >= 0, 'the run and the rule can be made from there: ' + p.acts.join(' '));
        assert.deepStrictEqual(p.primaryActs.filter((x) => x !== 'plan-record'), [], 'the run that is asked for is the one thing put forward: ' + p.primaryActs.join(' '));
        steps.push('shown open in the panel of VS Code');
        if (where().state === 'observed' && p.acts.indexOf('show-run') >= 0) {
          // an earlier run of this version reached the step. With two runs set side by side nothing of it
          // is on screen; pressed, the button puts that run on the graph by itself, and then it can be kept
          await panel.onMessage({ type: 'compareRuns', a, b });
          await sleep(500);
          panel.post({ type: 'reveal', nodeId: changedId, tab: 'step' });
          await sleep(700);
          p = await probe();
          assert.ok(p.comparing && p.acts.indexOf('show-run') >= 0 && p.acts.indexOf('keep-check') < 0, 'two runs side by side: ' + JSON.stringify([p.comparing, p.acts]));
          await press('show-run');
          p = await until(async () => {
            const q = await probe();
            return q.acts.indexOf('keep-check') >= 0 ? q : null;
          }, 'the run that reached the step to be on the graph');
          assert.ok(!p.comparing && p.run && where().observedIn.indexOf(p.run) >= 0, JSON.stringify([p.comparing, p.run, where().observedIn]));
          assert.ok(p.acts.indexOf('show-run') < 0);
          assert.ok(p.primaryActs.indexOf('keep-check') < 0, 'keeping a check is not put forward while the plan is open');
          steps.push('"Show the run that reached it" pressed there');
        }
        // "Change…" opens the form on what was said; Save says it again, from the form's own controls
        await press('plan-change');
        p = await probe();
        // (the run, the rule, and after it the checks of the flow, none of which was named)
        assert.deepStrictEqual(p.planForm, { before: a, picked: [true].concat((panel.bundle.checks || []).map(() => false)) }, JSON.stringify(p.planForm));
        const n = told();
        await press('plan-save');
        await until(() => told() === n + 1, 'what settles the request to be said again from the canvas');
        const rec = panel.bundle.reviews.find((r) => r.id === req.id);
        assert.strictEqual(rec.request.verification.beforeRun, a);
        assert.deepStrictEqual(rec.request.verification.rules, [rule().id]);
        p = await probe();
        assert.strictEqual(p.planForm, null, 'the form closes when it is saved');
        steps.push('changed and saved there');
      }
      // 7. the run that was asked for: the entry again, called as the run from before was
      const like = await api.record.buildLike(api.host, folder, a);
      assert.ok(like.command.includes('--like ' + a), like.command);
      if (STUB) {
        done = spawn(like);
        assert.strictEqual(done.status, 0, done.stdout + done.stderr);
        await panel.load({ quiet: true });
      } else {
        api.record.start(like, 'Flow Review: run (test)');
        await until(() => /after:recorded/.test(stands()), 'the run typed into the terminal to be on record: ' + like.command, 120000);
        like.terminal.dispose();
        steps.push('the run after the change recorded in a terminal of VS Code');
      }
      await until(() => stands() === 'change:changed before:kept after:recorded rule:stale', 'the run after the change: ' + stands());
      const after = where().plan.items.find((i) => i.kind === 'after').run;
      const made = panel.bundle.runs.find((r) => r.runId === after);
      assert.ok(made && made.like === a && !made.madeFor && made.applies, JSON.stringify(made));
      // the two are what the change is read from
      assert.ok(where().effect && !where().effect.missing, JSON.stringify(where().effect).slice(0, 300));
      assert.deepStrictEqual([where().effect.before.runId, where().effect.after.runId, where().effect.sameCall], [a, after, true]);
      assert.ok(where().effect.moved.some((m) => m.id === changedId), 'the step that was asked about recorded something else');
      assert.strictEqual(where().plan.open, 1, 'the rule is still to be run on this code');
      if (STUB) {
        done = spawn(again);
        assert.strictEqual(done.status, 0, done.stdout + done.stderr);
        await panel.load({ quiet: true });
      } else {
        // in VS Code itself it is typed into a terminal, and the canvas shows the result when it is there
        api.record.start(again, 'Flow Review: rules (test)');
        await until(() => rule().state === 'pass', 'the rule typed into the terminal to show its result: ' + again.command, 120000);
        again.terminal.dispose();
        steps.push('run in a terminal of VS Code');
      }
      await until(() => rule().state === 'pass', 'the rule to hold');
      assert.deepStrictEqual(rule().lastRun.diffs, []);
      // the runs it made say what they were made for, and are not what the change is read from
      const sides = panel.bundle.runs.filter((r) => r.madeFor && r.madeFor.kind === 'rule' && r.madeFor.id === rule().id && r.applies);
      assert.deepStrictEqual(sides.map((r) => r.madeFor.side).sort(), ['A', 'B']);
      // a rule made again says whether the rule holds. What the change did is seen in a run somebody set up
      const replays = panel.bundle.runs.filter((r) => r.madeFor).map((r) => r.runId);
      assert.ok((where().observedIn || []).every((id) => replays.indexOf(id) < 0), 'the request is not seen in a replay: ' + JSON.stringify(where().observedIn));
      assert.ok(replays.indexOf(where().effect.after.runId) < 0, 'and its effect is not read off one');
      // 8. all of what the person said is there. Nothing accepted the request: that is theirs to do
      assert.strictEqual(stands(), 'change:changed before:kept after:recorded rule:pass');
      assert.ok(where().plan.settled && where().plan.open === 0);
      assert.strictEqual(panel.bundle.reviews.find((r) => r.id === req.id).status, 'open');
      steps.push('holds after the change; the request is settled, and still open');
      if (!STUB) {
        panel.post({ type: 'reveal', nodeId: changedId, tab: 'step' });
        await sleep(700);
        const p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.deepStrictEqual([p.planRows, p.planOk, p.planOpen, p.planSettled], [1, 4, 0, 1], p.planText);
        assert.ok(p.acts.indexOf('plan-record') < 0 && p.acts.indexOf('plan-run') < 0, p.acts.join(' '));
        steps.push('shown settled in the panel');
        steps.push(await snapshot('vscode-canvas-plan-settled.png'));
      }
    } finally {
      if (req) await panel.onMessage({ type: 'updateReview', id: req.id, status: 'superseded' });
      if (rule()) await panel.onMessage({ type: 'removeRule', id: rule().id });
      await until(() => !rule(), 'the rule to be removed');
      fs.rmSync(outDir, { recursive: true, force: true });
      if (fs.readFileSync(file, 'utf8') !== wrong) {
        fs.writeFileSync(file, wrong);
        await panel.load({ analyze: true, quiet: true });
      }
    }
    return steps.join(' -> ');
  });

  await check('a way to run the flow kept as a scenario: kept from a run with the step it must reach, part of an assistant\'s task, run again the same way after an edit, and not run on a changed file as if nothing had changed', async () => {
    const file = path.join(folder, 'analysis', 'impute.py');
    const source = fs.readFileSync(file, 'utf8');
    assert.ok(source.includes('column_median(train + test, column)'), 'the scenario is on the version that lets the test rows in');
    const dataFile = path.join(folder, 'data', 'measurements.csv');
    const data = fs.readFileSync(dataFile);
    const spawn = (job) => cp.spawnSync(job.python, job.argv, { cwd: job.cwd, encoding: 'utf8' });
    // what it writes goes beside the project, named from the project: the call is shown on the canvas
    // (and in a picture of it), so it holds no path of this machine
    const outRel = '../scenario-out';
    const outDir = path.join(folder, '..', 'scenario-out');
    const kept = () => (panel.bundle.scenarios || []).find(s => s.title === 'The data as it is');
    const must = () => kept().mustReach.map((m) => m.id);
    const asked = panel.bundle.snapshot.nodes.find((n) => n.id === changedId);
    const steps = [];
    let req = null;
    try {
      assert.deepStrictEqual(panel.bundle.scenarios, [], 'none is kept yet');
      // 1. a run somebody set up: the flow on the data as it is
      const job = await api.record.build(api.host, folder, panel.bundle.snapshot.entry, JSON.stringify({ data_path: 'data/measurements.csv', out_dir: outRel }), 'from the test: the data as it is, to be kept');
      let done = spawn(job);
      assert.strictEqual(done.status, 0, done.stderr);
      await panel.load({ quiet: true });
      const run = JSON.parse(done.stderr.trim().split('\n').pop()).runId;
      // 2. the person keeps the way it was made, with the step it is kept to reach
      if (STUB) {
        await panel.onMessage({ type: 'addScenario', run, title: 'The data as it is', reach: [changedId] });
      } else {
        // in the canvas itself: the run on the graph, the step selected, the form open under the run.
        // The canvas must have the run first: a reading of the flow that was under way when the run
        // was imported would take the run off the graph again when it arrives without it
        await until(() => (panel.bundle.runs || []).some((r) => r.runId === run && r.applies), 'the run to be in what the canvas is given');
        await sleep(600);
        let p = null;
        await until(async () => {
          panel.post({ type: 'reveal', nodeId: changedId, tab: 'runs', runId: run, drafts: { ['sc.new:' + run]: true, ['sc.title:' + run]: 'The data as it is' } });
          await sleep(800);
          p = await probe();
          // the selected step first; a step an earlier check pinned, and this run reached, is offered too
          return p.scenarioPicks >= 1 && p.scenarioFormText.includes(asked.label);
        }, 'the step the run reached to be offered in the form', 25000).catch((err) => {
          throw new Error(err.message + ': ' + JSON.stringify(p && { form: p.scenarioForm, picks: p.scenarioPicks, run: p.run, tab: p.tab, comparing: p.comparing, errors: p.errors, text: p.scenarioFormText }));
        });
        assert.deepStrictEqual(p.errors, []);
        assert.deepStrictEqual([p.scenarioForm, p.scenarioRows], [1, 0]);
        await press('sc-add');
        steps.push('kept with the form of the canvas');
      }
      await until(() => kept(), 'the scenario');
      assert.strictEqual(kept().title, 'The data as it is');
      assert.strictEqual(kept().basis.run, run);
      assert.ok(String(kept().basis.by).startsWith('human:'), 'a scenario is a person\'s: ' + kept().basis.by);
      // the step that was selected, before any that was pinned
      assert.strictEqual(must()[0], changedId, JSON.stringify(kept().mustReach));
      assert.deepStrictEqual(kept().call, { args: [], kwargs: { data_path: 'data/measurements.csv', out_dir: outRel } });
      // what the run it was kept from showed is what is known of it so far
      assert.strictEqual(kept().state, 'ok', JSON.stringify(kept().lastRun));
      assert.ok(kept().readiness.ready, JSON.stringify(kept().readiness));
      steps.push('kept from a run, with the step it must reach');
      // an assistant cannot keep or remove one
      const refused = await api.host.cli(folder, ['scenario', 'remove', kept().id], { author: 'ai:codex' }).then(() => null, (err) => err);
      assert.ok(refused && refused.code === 'human-required', 'only a person removes a scenario: ' + (refused && refused.message));
      // A second call makes both the selection and the destination of Show scenario observable.
      const second = spawn(await api.record.build(api.host, folder, panel.bundle.snapshot.entry,
        JSON.stringify({ data_path: 'data/measurements_heldout.csv', out_dir: outRel + '/other' }), 'other call'));
      assert.strictEqual(second.status, 0, second.stderr);
      await panel.onMessage({ type: 'addScenario', run: JSON.parse(second.stderr.trim().split('\n').pop()).runId,
        title: 'Other data', reach: [] });
      await until(() => panel.bundle.scenarios.length === 2, 'two scenarios');
      const sid = kept().id;
      const other = panel.bundle.scenarios.find(s => s.id !== sid);
      assert.notDeepStrictEqual(other.call, kept().call);

      const page = STUB && require('../js/page_stub').open();
      const stepPanel = async drafts => {
        const msg = { type: 'reveal', nodeId: changedId, tab: 'step', drafts };
        if (STUB) {
          page.show(panel.bundle, 'en');
          page.send(msg);
        } else {
          panel.post(msg);
          await sleep(900);
        }
      };
      const hit = async (act, value, action) => {
        if (!STUB) return press(act, value);
        const start = page.posted.length;
        page.send({ type: 'press', act, value });
        const messages = page.posted.slice(start);
        const result = messages.find(m => m.type === 'pressResult');
        assert.ok(result?.done, JSON.stringify([act, value, messages]));
        if (!action) return result;
        const sent = messages.find(m => m.type === action);
        assert.ok(sent, JSON.stringify(messages));
        return panel.onMessage(sent);
      };
      const content = 'From the scenario test: fit on the training rows only.';
      await stepPanel({ ['rq.text:' + changedId]: content, ['rq.plan:' + changedId + ':open']: true });
      await hit('plan-scenario', { scenario: sid });
      await hit('request-ask', undefined, 'addRequest');
      const said = () => panel.bundle.reviews.find(r => r.status === 'open' && r.content === content);
      await until(() => said()?.request?.verification, 'the request and its plan');
      req = said();
      const planOf = () => panel.bundle.requests[req.id].plan;
      const inPlan = () => planOf().items.find(i => i.kind === 'scenario');
      const verify = (state, after, scenario = sid) => {
        const plan = planOf();
        assert.strictEqual(plan.beforeRun, run);
        assert.deepStrictEqual(said().request.verification.scenarios, [scenario]);
        assert.deepStrictEqual(plan.items.map(i => [i.kind, i.state, i.ok, i.run]), [
          ['change', after ? 'changed' : 'asked', !!after, undefined],
          ['before', 'kept', true, run],
          ['after', after ? 'recorded' : 'waiting', !!after, after],
          ['scenario', state, state === 'ok', after || (scenario === sid ? run : other.lastRun.runId)],
        ]);
        assert.strictEqual(inPlan().scenario, scenario);
        assert.strictEqual(plan.settled, !!after && state === 'ok');
        assert.strictEqual(plan.open, after ? Number(state !== 'ok') : 2);
      };
      verify('ok');
      const scope = { request: req.id };
      for (const [from, to] of [[sid, other.id], [other.id, sid]]) {
        await stepPanel();
        await hit('plan-change', scope);
        if (!STUB) assert.deepStrictEqual((await probe()).planScenarios, [from]);
        const count = () => said().history.filter(h => h.action === 'planned').length;
        const n = count();
        await hit('plan-scenario', { ...scope, scenario: from });
        await hit('plan-scenario', { ...scope, scenario: to });
        await hit('plan-save', scope, 'planRequest');
        await until(() => count() === n + 1, 'the changed selection to be saved');
        verify('ok', undefined, to);
      }
      steps.push('two different scenario choices saved through the form');
      const task = await api.assistant.build(api.host, folder, 'change', { tool: 'codex', request: req.id });
      assert.ok(task.text.includes('## Ways to run this flow that a person kept') && task.text.includes('The data as it is'), 'the scenario is in the task');
      const instructions = task.text.split('## What the person said will settle this request')[1]?.split('\n## ')[0];
      assert.ok(instructions?.split('\n').some(line => line.startsWith('Scenario item ' + sid + ' and the comparison pair: `') &&
        line.includes('flowreview_record.py') && line.endsWith(' --scenario ' + sid + '`.')), instructions);
      assert.ok(!/--changed-inputs/.test(task.text), 'it is not told how to run it on other files');
      steps.push('in the task of an assistant');
      // 3. the source is edited: what the last run reached says nothing of the program as it is
      fs.writeFileSync(file, source.replace('column_median(train + test, column)', 'column_median(train, column)'));
      await panel.load({ analyze: true, quiet: true });
      await until(() => kept().state === 'stale', 'the scenario to notice that the code changed: ' + kept().state);
      // 4. run again the way it was kept: the same call, on the source as it is now
      await stepPanel();
      // In VS Code itself a question of the host is a modal of the editor, which no script can press. For one
      // question the test takes the place of the function that asks (`yes`: the act, which every question of
      // this extension offers first; otherwise the person dismisses it). What comes before the question (the
      // button of the real canvas, the host's own checks) and after it is the real thing
      const answering = (yes) => {
        const real = vscode.window.showWarningMessage;
        const asked = [];
        const stand = async (text, options, ...items) => {
          asked.push({ text: String(text), modal: !!(options && options.modal), detail: String((options && options.detail) || '') });
          return yes ? items[0] : undefined;
        };
        let put = false;
        try {
          vscode.window.showWarningMessage = stand;
          put = vscode.window.showWarningMessage === stand;
        } catch (err) { put = false; }
        return { put, asked, back: () => { if (put) vscode.window.showWarningMessage = real; } };
      };
      let again;
      let byButton = false;
      const terminalsBefore = new Set(STUB ? [] : vscode.window.terminals);
      if (STUB) {
        vscode.window.__script([{ button: 'Run' }]);
        again = await hit('plan-record', { ...scope, scenario: sid }, 'runScenario');
        assert.ok(again.started);
        assert.strictEqual(vscode.window.__dialogs().at(-1).text, 'Run this scenario?');
      } else {
        // The editor modal is interactive. Check the live control, then start the same terminal job.
        assert.ok((await probe()).planControls.some(([r, s, act]) => r === req.id && s === sid && act === 'plan-record'));
        again = await api.record.buildScenario(api.host, folder, sid, false);
        // "Record it…" on the plan's item, pressed in the real canvas, with the person's yes given in their place:
        // the host asks, says what will run, and types it into a terminal of VS Code itself
        const person = answering(true);
        if (person.put) {
          try {
            await press('plan-record', { ...scope, scenario: sid });
            await until(() => person.asked.length >= 1, 'the host to ask before it runs the scenario');
          } finally { person.back(); }
          assert.ok(person.asked[0].modal && person.asked[0].text === 'Run this scenario?' && person.asked[0].detail.includes('--scenario ' + sid), JSON.stringify(person.asked[0]).slice(0, 500));
          byButton = true;
          steps.push('"Record it…" pressed on the plan in the real canvas, its question answered in the person\'s place');
        }
      }
      assert.ok(again.command.includes('--scenario ' + kept().id), again.command);
      //    The statement that was edited is the very one the scenario is kept to reach. From the record nobody
      //    can tell an edited statement from another that took its place: the answer for it is "not known",
      //    with what the run did reach there, and it is not a failure of the run
      if (STUB) {
        done = spawn(again);
        assert.strictEqual(done.status, 5, done.stdout + done.stderr);
        assert.ok(/^NOT KNOWN .*the statement there is now .*which the run reached/m.test(done.stdout), done.stdout);
        await panel.load({ quiet: true });
      } else {
        // in VS Code itself it is typed into a terminal, and the canvas shows the result when it is there
        // (by the host itself when the button of the plan was pressed; otherwise the same job is started here)
        if (!byButton) api.record.start(again, 'Flow Review: scenario (test)');
        await until(() => kept().state === 'not-known', 'the scenario typed into the terminal to show its result: ' + again.command, 120000);
        if (again.terminal) again.terminal.dispose();
        for (const term of vscode.window.terminals) if (!terminalsBefore.has(term)) term.dispose();
        steps.push(byButton ? 'run by the host in a terminal of VS Code' : 'run in a terminal of VS Code');
      }
      await until(() => kept().state === 'not-known', 'the scenario to say that it cannot tell for the edited step: ' + kept().state);
      const recorded = kept().lastRun.runId;
      assert.notStrictEqual(recorded, run, 'a new run was made');
      // (in the real canvas the form may have offered more steps than the one that is edited here: those are reached)
      const theStep = () => kept().mustReach.find((m) => m.id === changedId);
      assert.deepStrictEqual([kept().lastRun.reached, kept().lastRun.notReached], [must().filter((id) => id !== changedId), []], JSON.stringify(kept().lastRun));
      assert.deepStrictEqual(kept().lastRun.notKnown.map((k) => [k.id, k.why, k.reached]), [[changedId, 'changed', true]]);
      assert.ok(theStep().changed && theStep().now, JSON.stringify(kept().mustReach));
      const replacement = panel.bundle.snapshot.nodes.find(n => n.id === changedId);
      const location = { label: replacement.label, file: replacement.source[0].file, line: replacement.source[0].line };
      const expected = { id: sid, reached: must().filter(id => id !== changedId), notReached: [],
        notKnown: [{ id: changedId, why: 'changed', ...location, reached: true }], changedInputs: [] };
      assert.deepStrictEqual(kept().lastRun.notKnown, expected.notKnown);
      if (STUB) {
        const result = JSON.parse(done.stderr.trim().split('\n').pop());
        assert.deepStrictEqual([result.runId, result.status, result.scenario], [recorded, 'ok', expected]);
        const where = s => s.label + ' (' + s.file + ':' + s.line + ')';
        assert.deepStrictEqual(done.stdout.split(/\r?\n/).filter(line => line.startsWith('NOT KNOWN')), [
          'NOT KNOWN    ' + where(theStep()) + ': the statement there is now `' + location.label + '` (' +
            location.file + ':' + location.line + '), which the run reached']);
      }
      verify('not-known', recorded);
      const inventory = async () => (await panel.cli(['run', 'list'])).runs.map(r => r.runId).sort();
      const beforeAnswer = await inventory();
      // the plan of the request that asked for this edit: the change is there, and the one thing open is the scenario's answer
      assert.deepStrictEqual([inPlan().state, inPlan().ok, planOf().settled], ['not-known', false, false], JSON.stringify(planOf().items));
      assert.deepStrictEqual(planOf().items.filter((i) => !i.ok).map((i) => i.kind), ['scenario'], JSON.stringify(planOf().items));
      steps.push('run again after an edit of its step: not known, and what was reached there');
      if (!STUB) {
        panel.post({ type: 'reveal', tab: 'runs' });
        await sleep(900);
        const p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.ok(p.acts.indexOf('sc-accept') >= 0 && p.acts.indexOf('sc-drop') >= 0, 'the person is offered to say what the step is: ' + p.acts.join(' '));
        assert.strictEqual(p.scenarioOk, 0, p.scenarioText);
        assert.deepStrictEqual(p.scenarioDetails.find(s => s.id === sid).steps, must().map(id => [id, id === changedId ? '?' : '✔']));
        steps.push(await snapshot('vscode-canvas-scenario-not-known.png'));
        // "Forget this step" asks first too, and here the person says no: the button of the real canvas, the
        // host's question, and nothing forgotten
        const person = answering(false);
        if (person.put) {
          try {
            await press('sc-drop', { scenario: sid, step: changedId });
            await until(() => person.asked.length >= 1, 'the host to ask before a kept step is forgotten');
          } finally { person.back(); }
          assert.ok(person.asked[0].modal && /Forget this step/.test(person.asked[0].text), JSON.stringify(person.asked[0]).slice(0, 400));
          await sleep(500);
          await panel.load({ quiet: true });
          assert.ok(theStep() && kept().state === 'not-known', 'nothing is forgotten when the person says no: ' + kept().state);
          steps.push('"Forget this step" pressed in the real canvas, and declined');
        }
      }
      // only a person says that it is the same step, edited
      const notTheirs = await api.host.cli(folder, ['scenario', 'step', kept().id, '--accept', changedId], { author: 'ai:codex' }).then(() => null, (err) => err);
      assert.ok(notTheirs && notTheirs.code === 'human-required', 'an assistant cannot say what the step is: ' + (notTheirs && notTheirs.message));
      assert.strictEqual(kept().state, 'not-known');
      // (the canvas sends back which statement it offered, so that an edit made meanwhile is not accepted unseen)
      assert.ok(theStep().replacement, JSON.stringify(theStep()));
      if (STUB) await panel.onMessage({ type: 'scenarioStep', id: kept().id, step: changedId, action: 'accept', replacement: theStep().replacement });
      else {
        // in VS Code itself it is the button of the scenario's row that is pressed: "It is this step"
        panel.post({ type: 'reveal', tab: 'runs' });
        await sleep(900);
        await press('sc-accept', { scenario: sid, step: changedId });
        steps.push('"It is this step" pressed in the real canvas');
      }
      await until(() => kept().state === 'ok', 'the statement the person accepted to read as reached: ' + kept().state);
      // nothing was run for that: the run it had is read again
      assert.strictEqual(kept().lastRun.runId, recorded);
      assert.deepStrictEqual([kept().lastRun.reached, kept().lastRun.notReached, kept().lastRun.notKnown], [must(), [], []]);
      assert.deepStrictEqual(await inventory(), beforeAnswer);
      assert.deepStrictEqual(theStep(), { id: changedId, ...location, code: replacement.digest.code });
      verify('ok', recorded);
      // and with that answer the plan is settled, by the run it had; the request is still the person's to accept
      assert.deepStrictEqual([inPlan().state, inPlan().ok, planOf().settled, planOf().open], ['ok', true, true, 0], JSON.stringify(planOf().items));
      assert.strictEqual(panel.bundle.reviews.find((r) => r.id === req.id).status, 'open');
      steps.push('the plan that named the scenario is settled by the same run');
      if (!STUB) {
        panel.post({ type: 'reveal', nodeId: changedId, tab: 'step' });
        await sleep(900);
        const p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.ok(p.planRows >= 1 && /The data as it is/.test(p.planText), p.planText);
        steps.push(await snapshot('vscode-canvas-plan-scenario.png'));
        // "Show scenario" on the plan's item turns the side panel to the scenario's row
        await press('plan-show-scenario', { ...scope, scenario: sid });
        const q = await probe();
        assert.deepStrictEqual(q.errors, []);
        assert.strictEqual(q.scenarioFocus, sid);
        assert.ok(q.tab === 'runs' && q.scenarioRows === 2 && /The data as it is/.test(q.scenarioText), JSON.stringify([q.tab, q.scenarioRows, q.scenarioText]));
        steps.push('"Show scenario" pressed on the plan');
      }
      steps.push('"it is this step", said by the person: reached, with no new run');
      // and the next run of it says so by itself
      done = spawn(again);
      assert.strictEqual(done.status, 0, done.stdout + done.stderr);
      assert.ok(/^REACHED /m.test(done.stdout), done.stdout);
      await until(async () => {
        await panel.load({ quiet: true });
        return kept().lastRun.runId !== recorded;
      }, 'the run after it to be the last of the scenario');
      assert.strictEqual(kept().state, 'ok');
      assert.deepStrictEqual([kept().lastRun.reached, kept().lastRun.notReached, kept().lastRun.notKnown], [must(), [], []]);
      const made = panel.bundle.runs.find((r) => r.runId === kept().lastRun.runId);
      // an ordinary run somebody set up: of this version, said to be of the scenario, and not a check or a rule made again
      assert.ok(made && made.scenario === kept().id && made.applies && !made.madeFor && made.status === 'ok', JSON.stringify(made));
      assert.strictEqual(made.label, 'The data as it is');
      steps.push('run again after an edit, reached its step');
      if (!STUB) {
        panel.post({ type: 'reveal', tab: 'runs', runId: made.runId });
        await sleep(900);
        const p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.deepStrictEqual([p.scenarioRows, p.scenarioOk, p.scenarioReached, p.scenarioForm], [2, 1, must().length, 0], p.scenarioText);
        assert.deepStrictEqual(p.scenarioDetails.find(s => s.id === sid).steps, must().map(id => [id, '✔']));
        assert.ok(/The data as it is/.test(p.scenarioText) && /data_path/.test(p.scenarioText), p.scenarioText);
        assert.ok(p.scenarioDetails.find(s => s.id === sid).acts.includes('sc-run') && !p.primaryScenarios.includes(sid), 'it can be run again, and nothing asks for it: ' + p.acts.join(' '));
        steps.push('shown in the Runs tab');
        steps.push(await snapshot('vscode-canvas-scenario.png'));
      }
      // 5. a file it read is edited. That is seen without running anything, and it is not run as if nothing had changed
      fs.writeFileSync(dataFile, Buffer.concat([data, Buffer.from('\n')]));
      // nothing tells the canvas that a data file changed: it is seen the next time the flow is read
      // (asked for until it is: a reading that was under way when the file changed is of the file as it was)
      await until(async () => {
        await panel.load({ quiet: true });
        return kept() && !kept().readiness.ready;
      }, 'the scenario to say that a file it read is not what it was: ' + JSON.stringify(kept().readiness));
      const problems = kept().readiness.problems;
      assert.ok(!kept().readiness.ready && problems.length >= 1 && problems.every((p) => /-changed$/.test(p.kind) && p.name === 'data/measurements.csv'), JSON.stringify([kept().readiness, kept().reads, fs.statSync(dataFile).size]));
      const count = panel.bundle.runs.length;
      // Detect even a failed execution before import, independently of the run inventory.
      const guard = "import sys,runpy,os; sys.argv=sys.argv[1:]; sys.path.insert(0,os.path.dirname(sys.argv[0])); " +
        "sys.addaudithook(lambda e,a: print('ENTRY EXECUTED',file=sys.stderr) if e=='exec' and " +
        "os.path.basename(a[0].co_filename)=='run_analysis.py' else None); runpy.run_path(sys.argv[0],run_name='__main__')";
      done = spawn({ ...again, argv: ['-c', guard, ...again.argv] });
      assert.ok(!done.stderr.includes('ENTRY EXECUTED'), done.stderr);
      assert.strictEqual(done.status, 1, 'it refuses: ' + done.stdout + done.stderr);
      assert.ok(/scenario-not-ready/.test(done.stderr), done.stderr);
      await panel.load({ quiet: true });
      assert.strictEqual(panel.bundle.runs.length, count, 'nothing ran');
      if (!STUB) {
        panel.post({ type: 'reveal', tab: 'runs' });
        await sleep(700);
        const p = await probe();
        const controls = p.scenarioDetails.find(s => s.id === sid).acts;
        assert.ok(controls.includes('sc-run-changed') && !controls.includes('sc-run'), 'the canvas offers it on the files as they are now, and only so: ' + p.acts.join(' '));
        assert.ok(/not what it was/.test(p.scenarioText), p.scenarioText);
      }
      // the person says that the files as they are now are meant: then it runs, and the run says so
      const anyway = await api.record.buildScenario(api.host, folder, kept().id, true);
      done = spawn(anyway);
      assert.strictEqual(done.status, 0, done.stdout + done.stderr);
      const summary = JSON.parse(done.stderr.trim().split('\n').pop());
      assert.ok(summary.scenario && summary.scenario.id === kept().id && summary.scenario.changedInputs.length >= 1, JSON.stringify(summary.scenario));
      await until(async () => {
        await panel.load({ quiet: true });
        return kept().lastRun.runId === summary.runId;
      }, 'the waived run in the plan');
      assert.deepStrictEqual([inPlan().scenario, inPlan().state, inPlan().ok, planOf().open, planOf().settled],
        [sid, 'other-files', false, 1, false]);
      steps.push('changed files refused, then explicitly allowed, reopening the plan');
    } finally {
      fs.writeFileSync(dataFile, data);
      if (req) await panel.onMessage({ type: 'updateReview', id: req.id, status: 'superseded' });
      for (const row of [...panel.bundle.scenarios]) {
        // Fixture cleanup cannot answer an editor modal in a real window.
        if (STUB) {
          vscode.window.__script([{ button: 'Remove' }]);
          await panel.onMessage({ type: 'removeScenario', id: row.id });
        } else {
          await panel.cli(['scenario', 'remove', row.id], { human: true, by: 'fixture' });
          await panel.load({ quiet: true });
        }
      }
      await until(() => !kept(), 'the scenario to be removed');
      fs.rmSync(outDir, { recursive: true, force: true });
      if (fs.readFileSync(file, 'utf8') !== source) {
        fs.writeFileSync(file, source);
        await panel.load({ analyze: true, quiet: true });
      }
    }
    return steps.join(' -> ');
  });

  await check('two requests made between the same two runs are told apart, and a branch no run took is said not to have been seen', async () => {
    const file = path.join(folder, 'analysis', 'impute.py');
    const wrong = fs.readFileSync(file, 'utf8');
    // what an assistant handed both would do in one pass: the fit on the training rows, and a guard before it
    const both = wrong.replace(/^([ \t]*)medians\[column\] = column_median\(train \+ test, column\)(\r?\n)/m, (m, ind, nl) => ind + 'if not any(row[column] is not None for row in train):' + nl + ind + '    continue' + nl + ind + 'medians[column] = column_median(train, column)' + nl);
    assert.notStrictEqual(both, wrong, 'the scenario is on the version that lets the test rows in');
    const loop = panel.bundle.snapshot.nodes.find((n) => n.kind === 'loop' && /^for column in columns/.test(n.code || ''));
    assert.ok(loop, 'the loop over the columns');
    const outDir = path.join(os.tmpdir(), 'flowreview-two-' + Date.now());
    const record = async (label) => {
      const job = await api.record.build(api.host, folder, panel.bundle.snapshot.entry, JSON.stringify({ out_dir: outDir }), label);
      const done = cp.spawnSync(job.python, job.argv, { cwd: job.cwd, encoding: 'utf8' });
      assert.strictEqual(done.status, 0, done.stderr);
      await panel.load({ quiet: true });
      return JSON.parse(done.stderr.trim().split('\n').pop()).runId;
    };
    const ask = async (id, content) => {
      const known = new Set(panel.bundle.reviews.map((r) => r.id));
      await panel.onMessage({ type: 'addRequest', target: 'node:' + id, content });
      await until(() => panel.bundle.reviews.some((r) => !known.has(r.id) && r.kind === 'request'), 'the request');
      return panel.bundle.reviews.find((r) => !known.has(r.id) && r.kind === 'request');
    };
    const where = (r) => panel.bundle.requests[r.id];
    const made = [];
    let said = '';
    try {
      const first = await record('from the test: before the two changes');
      const fit = await ask(changedId, 'Two at once: fit the median on the training rows only.');
      made.push(fit);
      const guard = await ask(loop.id, 'Two at once: skip a column with no observed value among the training rows.');
      made.push(guard);
      // handed on together, noted as the extension notes it; then both are made before anything is run again
      await api.host.cli(folder, ['request', 'handoff', fit.id + ',' + guard.id], { to: 'codex', human: true, by: 'tester' });
      fs.writeFileSync(file, both);
      await panel.load({ analyze: true, quiet: true });
      await until(() => where(fit).changed && where(guard).changed, 'both requests to see the change');
      const last = await record('from the test: after the two changes');
      await until(() => where(fit).state === 'observed' && where(guard).state === 'observed', 'both to be observed');

      // whose step each change is: the three added steps are the guard's, the changed call is the fit's
      const marks = (r) => where(r).since.steps.map((s) => (s.own ? 'own' : (s.by || []).join())).sort();
      assert.deepStrictEqual(marks(fit), ['own', guard.id, guard.id, guard.id].sort());
      assert.deepStrictEqual(marks(guard), ['own', 'own', 'own', fit.id].sort());
      // the run did not take the branch that was added: observed, and yet not seen to do anything
      assert.strictEqual(where(guard).since.unreached, 2, JSON.stringify(where(guard).since.steps));
      assert.strictEqual(where(fit).since.unreached, 0);
      // one run from before and one from after answer for both
      const ef = where(fit).effect;
      const eg = where(guard).effect;
      assert.deepStrictEqual([ef.before.runId, ef.after.runId, ef.sameCall], [first, last, true]);
      assert.deepStrictEqual(ef.together.map((o) => o.id), [guard.id]);
      assert.deepStrictEqual(eg.together.map((o) => o.id), [fit.id]);
      assert.strictEqual(ef.moved.find((m) => m.relation === 'target').id, changedId);
      assert.strictEqual(eg.target.state, 'same', 'the loop recorded what it recorded before');
      const theirs = eg.moved.filter((m) => m.relation === 'other');
      assert.ok(theirs.length >= 5 && theirs.every((m) => m.by.join() === fit.id), 'what only the fit leads to is the fit\'s: ' + theirs.length);
      assert.strictEqual(eg.counts.other, theirs.length);
      assert.strictEqual(ef.counts.elsewhere + eg.counts.elsewhere, 0);
      // on disk nothing differs beside the source: the run wrote where it was told to, outside the project, and says so
      assert.deepStrictEqual([where(fit).files.count, where(fit).files.source], [0, ['analysis/impute.py']]);
      const run = panel.bundle.runs.find((r) => r.runId === last);
      assert.deepStrictEqual(run.files.read, ['data/measurements.csv']);
      assert.deepStrictEqual([run.files.written.length, run.files.outside.written.length], [0, 4], JSON.stringify(run.files));
      said = 'the guard: ' + theirs.length + ' of ' + eg.moved.length + ' steps that moved are the other request\'s, 2 of its own steps no run reached';
      if (!STUB) {
        // the reader sees it in the request: what the other request moved is folded away, what no run reached is marked
        panel.post({ type: 'showEffect', id: guard.id });
        await sleep(700);
        const p = await probe();
        assert.deepStrictEqual(p.errors, []);
        assert.strictEqual(p.unreached, 2);
        assert.strictEqual(p.effectOthers, theirs.length);
        assert.strictEqual(p.effectSteps, eg.moved.length);
        assert.ok(/nothing differs beside the source/.test(p.diskText) || p.diskFiles === 0, p.diskText);
      }
    } finally {
      // the scenario goes on without them, with the source as it was
      fs.rmSync(outDir, { recursive: true, force: true });
      for (const r of made) await panel.onMessage({ type: 'updateReview', id: r.id, status: 'superseded' });
      if (fs.readFileSync(file, 'utf8') !== wrong) {
        fs.writeFileSync(file, wrong);
        await panel.load({ analyze: true, quiet: true });
      }
    }
    return said;
  });

  await check('exporting through the panel writes the graph, runs and records to one JSON file', async () => {
    const file = path.join(dir || folder, 'export.json');
    const written = await panel.exportJson(file);
    assert.ok(written && fs.existsSync(file));
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    assert.strictEqual(data.snapshot.graphVersion, panel.bundle.graphVersion);
    assert.strictEqual(data.reviews.filter((r) => r.kind !== 'request').length, 1);
  });

  await realOnly('real webview: mouse and keyboard handlers respond (synthetic events)', async () => {
    // The checks before this one wrote runs, records and checks into the store. The canvas follows
    // those files and reloads a moment later; a reload in the middle of a drag would move what is
    // being measured. Let it settle first.
    await sleep(2000);
    await until(() => !panel.loading, 'the canvas to be idle');
    await sleep(300);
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
    assert.strictEqual(items.length, 4);
    // the two places to start from: what changed, and the project at a glance
    assert.deepStrictEqual(items.slice(0, 2).map((i) => [i.label, i.command.command]),
      [['What changed', 'flowReview.checkChange'], ['Project overview', 'flowReview.overview']]);
    // the project as one graph comes before its entries
    assert.strictEqual(items[2].description, 'the whole project as one graph');
    assert.strictEqual(items[3].label, 'main');
    assert.ok(String(items[3].children[0].label).startsWith('Baseline g_'));
  });

  await check('the quick check: what a change did and whether the report on it is so, and what its tests show once they are run', async () => {
    // a project of its own, in a repository of its own, beside the one opened here
    const cp = require('child_process');
    const base = fs.mkdtempSync(path.join(require('os').tmpdir(), 'flowreview-check-'));
    const git = (...args) => {
      const done = cp.spawnSync('git', ['-C', base, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false'].concat(args), { encoding: 'utf8', windowsHide: true });
      assert.strictEqual(done.status, 0, done.stderr);
    };
    fs.writeFileSync(path.join(base, 'fit.py'), 'def center(values):\n    return sum(values) / len(values)\n\n\ndef run(train, test):\n    return center(train)\n');
    const page = await api.CheckPanel.open(api.host, base);
    try {
      assert.strictEqual(page.error && page.error.code, 'git-missing', 'a folder without an earlier version is told as that');
      git('init', '-q');
      git('add', '-A');
      git('commit', '-q', '-m', 'as reviewed');
      await page.load();
      assert.strictEqual(page.data.verdict, 'holds');
      fs.writeFileSync(path.join(base, 'fit.py'), 'def mean(values):\n    return sum(values) / len(values)\n\n\ndef run(train, test):\n    return center(train + test)\n');
      await page.onMessage({ type: 'said', text: 'Renamed `center` to `mean`. All tests pass.' });
      const d = page.data;
      const kinds = d.findings.map((f) => f.kind);
      assert.strictEqual(d.verdict, 'fails', JSON.stringify(d.findings));
      assert.ok(kinds.includes('name') && kinds.includes('report-tests'), kinds.join());
      assert.ok(d.functions.some((f) => f.key === 'fit.py::run' && f.steps[0].after === 'return center(train + test)'));
      // the task it was made for says that one of the two was to stay
      await page.onMessage({ type: 'asked', text: 'Call `center` what it does. Do not change `run`.' });
      const held = page.data.findings.filter((f) => f.kind === 'asked-not-to');
      assert.deepStrictEqual(held.map((f) => [f.level, f.function, f.task.line]), [['wrong', 'fit.py::run', 1]], JSON.stringify(page.data.findings));
      await page.onMessage({ type: 'asked', text: '' });
      let note = '';
      if (!STUB) {
        await until(() => page.ready, 'the page of the check');
        await sleep(400);
        page.probe();
        const p = await until(() => page.lastProbe, 'the page of the check to answer', 15000);
        assert.deepStrictEqual(p.errors, []);
        assert.deepStrictEqual([p.verdict, p.wrong, p.look, p.unseen, p.styled], ['fails', d.counts.wrong, d.counts.look, d.counts.unseen, true], JSON.stringify(p));
        note = p.wrong + ' wrong, ' + p.look + ' to look at, ' + p.unseen + ' not seen on the page; ';
      }
      // Windows refuses the clipboard to every program while the screen is locked: then the copy cannot be read back, and the result says so
      await vscode.env.clipboard.writeText('flow review: is the clipboard open?');
      if ((await vscode.env.clipboard.readText()) === 'flow review: is the clipboard open?') {
        await page.onMessage({ type: 'copy' });
        const copied = await vscode.env.clipboard.readText();
        assert.ok(copied.includes('Repair what is wrong') && copied.includes('nothing defines `center`'), copied || 'the clipboard is empty');
      } else note += 'NOT SEEN: what "copy" puts on the clipboard, which this machine refuses at the moment (is the screen locked?); ';
      assert.ok(!fs.existsSync(path.join(base, '.flowreview')), 'nothing is written into the project');
      const summary = d.summary;
      // repaired, with a test: the test is run, and the page says what it showed of the change
      fs.writeFileSync(path.join(base, 'fit.py'), 'def center(values):\n    return sum(values) / len(values)\n\n\ndef run(train, test):\n    if not train:\n        return 0.0\n    return center(list(train))\n');
      fs.writeFileSync(path.join(base, 'test_fit.py'), 'import unittest\n\nfrom fit import run\n\n\nclass Run(unittest.TestCase):\n    def test_run(self):\n        self.assertEqual(run([1, 3], []), 2)\n');
      await page.onMessage({ type: 'said', text: '' });
      assert.deepStrictEqual([page.data.verdict, page.data.impact.tests.length], ['unknown', 1], JSON.stringify(page.data.findings));
      const job = await api.record.buildChanged(api.host, base, ['--since', 'HEAD']);
      assert.ok(job.command.includes('--changed'), job.command);
      if (STUB) cp.spawnSync(job.python, job.argv, { cwd: job.cwd, encoding: 'utf8' });
      else api.record.start(job, 'Flow Review: tests (test)');
      await until(() => page.data && page.data.tested, 'the page to show what the test left: ' + job.command, 90000);
      const missed = page.data.findings.filter((f) => f.kind === 'not-run');
      assert.deepStrictEqual([page.data.tested.passed, page.data.tested.state, missed.length, missed[0] && missed[0].line], [1, 'current', 1, 7], JSON.stringify(page.data.findings));
      if (job.terminal) job.terminal.dispose();
      // the same test on both versions: the repair gives what the code gave before
      assert.deepStrictEqual(page.data.ran.beside, { kind: 'test', tests: ['test_fit.py::Run.test_run'] });
      const both = await api.record.buildBeside(api.host, base, page.data.ran.beside, ['--since', 'HEAD']);
      if (STUB) cp.spawnSync(both.python, both.argv, { cwd: both.cwd, encoding: 'utf8' });
      else api.record.start(both, 'Flow Review: before and after (test)');
      await until(() => page.data && page.data.ran && page.data.ran.before && page.data.ran.after, 'the page to have the test on both versions: ' + both.command, 90000);
      assert.deepStrictEqual(page.data.ran.result.map((r) => [r.name, r.before.text, r.after.text, r.same]), [['run()', '2.0', '2.0', true]]);
      assert.strictEqual(page.data.ran.alike, true);
      if (both.terminal) both.terminal.dispose();
      return note + summary + ' Its test, run in a terminal: ' + missed[0].text + '. On both versions: run() gives 2.0 as before';
    } finally {
      page.panel.dispose();
      await sleep(STUB ? 10 : 300);
      try {
        fs.rmSync(base, { recursive: true, force: true, maxRetries: 5 });
      } catch (e) {
        api.host.log('left behind: ' + base + ' (' + e.code + ')'); // a folder Windows still holds is not a failed check
      }
    }
  });

  await check('a notebook that calls what a change took away is told of, and its cell opens as a cell', async () => {
    const cp = require('child_process');
    const base = fs.mkdtempSync(path.join(require('os').tmpdir(), 'flowreview-notebook-'));
    const git = (...args) => assert.strictEqual(cp.spawnSync('git', ['-C', base, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false'].concat(args), { windowsHide: true }).status, 0);
    const cell = (source) => ({ cell_type: 'code', source, metadata: {}, outputs: [], execution_count: null });
    fs.writeFileSync(path.join(base, 'fit.py'), 'def center(values):\n    return sum(values) / len(values)\n');
    fs.writeFileSync(path.join(base, 'look.ipynb'), JSON.stringify({ cells: [cell('from fit import center'), { cell_type: 'markdown', source: 'then', metadata: {} }, cell('%time center([1, 2])')], metadata: { language_info: { name: 'python' } }, nbformat: 4, nbformat_minor: 4 }));
    git('init', '-q');
    git('add', '-A');
    git('commit', '-q', '-m', 'as reviewed');
    fs.writeFileSync(path.join(base, 'fit.py'), 'def center(values, weights):\n    return sum(v * w for v, w in zip(values, weights)) / sum(weights)\n');
    const page = await api.CheckPanel.open(api.host, base);
    try {
      await until(() => page.data && !page.loading, 'the check');
      const told = page.data.findings.filter((f) => f.file === 'look.ipynb');
      assert.deepStrictEqual(told.map((f) => [f.level, f.kind, f.cell]), [['wrong', 'call', 3]], JSON.stringify(page.data.findings));
      const opened = await page.onMessage({ type: 'openSource', file: 'look.ipynb', line: 1, cell: 3 });
      if (STUB) return told[0].text;
      assert.strictEqual(opened.notebook.notebookType, 'jupyter-notebook');
      await until(() => opened.selections[0] && opened.selections[0].start === 2, 'the cell to be selected', 5000);
      assert.ok(opened.notebook.cellAt(2).document.getText().includes('center([1, 2])'));
      return told[0].text;
    } finally {
      page.panel.dispose();
      if (!STUB) await vscode.commands.executeCommand('workbench.action.closeActiveEditor');
      await sleep(STUB ? 10 : 300);
      try {
        fs.rmSync(base, { recursive: true, force: true, maxRetries: 5 });
      } catch (e) {
        api.host.log('left behind: ' + base + ' (' + e.code + ')');
      }
    }
  });

  await check('an assistant changes the code: it is checked by itself, the page opens beside, and the call the person chose runs again', async () => {
    const cp = require('child_process');
    const git = (...args) => {
      const done = cp.spawnSync('git', ['-C', folder, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false'].concat(args), { encoding: 'utf8', windowsHide: true });
      assert.strictEqual(done.status, 0, done.stderr);
    };
    const file = path.join(folder, 'analysis', 'split.py');
    const was = fs.readFileSync(file, 'utf8');
    const drawn = panel.bundle.graphVersion;
    const outputs = path.join(folder, 'outputs');
    const had = fs.existsSync(outputs);
    const repeat = 'repeat:' + path.normalize(folder).toLowerCase();
    const pause = api.watch.pause;
    assert.ok(was.includes('TEST_EVERY = 3'));
    git('init', '-q');
    fs.mkdirSync(path.join(folder, '.git', 'info'), { recursive: true });
    fs.writeFileSync(path.join(folder, '.git', 'info', 'exclude'), '.flowreview/\noutputs/\n.flowreview-selftest.json\n');
    git('add', '-A');
    git('commit', '-q', '-m', 'as reviewed');
    let page = null;
    try {
      // a run of the code as it stands, which the person will want to see again on what comes next
      const first = await api.record.build(api.host, folder, { key: 'run_analysis.py::main', kind: 'function' }, '{"kwargs": {"out_dir": "outputs/watched"}}', 'from the test');
      const ran = cp.spawnSync(first.python, first.argv, { cwd: folder, encoding: 'utf8', windowsHide: true });
      assert.strictEqual(ran.status, 0, ran.stdout + ran.stderr);
      await api.watch.begin();
      assert.strictEqual(api.CheckPanel.get(folder), null);
      const front = vscode.window.activeTextEditor && vscode.window.activeTextEditor.document.uri.toString();
      fs.writeFileSync(file, was.replace('TEST_EVERY = 3', 'TEST_EVERY = 5'));      // nobody saved this here
      page = await until(() => api.CheckPanel.get(folder), 'the page to open by itself', 30000);
      await until(() => page.data && !page.loading, 'the check');
      assert.deepStrictEqual([page.data.since.moment, page.data.files.map((f) => f.path)], ['start', ['analysis/split.py']]);
      const every = page.data.flows[0].parameters.find((p) => p.name === 'TEST_EVERY');
      assert.deepStrictEqual([every.before, every.after], ['3', '5']);
      assert.strictEqual(vscode.window.activeTextEditor && vscode.window.activeTextEditor.document.uri.toString(), front, 'the editor in front stays in front');
      const before = page.data.ran && page.data.ran.before;
      assert.ok(before && before.again && !page.data.ran.after, 'a kept run shows the code before: ' + JSON.stringify(page.data.ran));
      let note = '';
      if (!STUB) {
        await until(() => page.ready, 'the page');
        await sleep(500);
        page.probe();
        const p = await until(() => page.lastProbe, 'the page to answer', 15000);
        assert.deepStrictEqual(p.errors, []);
        assert.ok(p.flows === 1 && p.steps >= 2 && p.parameters >= 1 && p.styled, JSON.stringify(p));
        note = 'on the page: ' + p.flows + ' flow, ' + p.steps + ' steps, ' + p.parameters + ' parameter; ';
      }
      // the yes to running it by itself is a dialog, and pressed by a person: in the real editor it is as if it had been
      if (STUB) {
        vscode.window.__script([{ button: 'Turn On' }]);
        await api.watch.setRepeat(folder, true, before.runId, before.stamp);
      } else {
        const job = await api.record.buildLike(api.host, folder, before.runId);
        await api.host.context.workspaceState.update(repeat, { run: before.runId, expected: before.stamp, stamp: api.watch.stamp(folder, before.runId, job) });
      }
      assert.ok(api.watch.repeats(folder), 'the yes is kept');
      api.watch.pause = 500;
      const seen = new Promise((resolve) => { const s = vscode.tasks.onDidEndTaskProcess((e) => { s.dispose(); resolve(e.exitCode); }); });
      fs.writeFileSync(file, was.replace('TEST_EVERY = 3', 'TEST_EVERY = 5').replace('TEST_OFFSET = 1', 'TEST_OFFSET = 2'));
      if (STUB) {
        const e = await until(() => { const st = api.watch.of(folder); return st.task && st.task.task && st.task; }, 'the run to be started');
        const x = e.task.execution;
        vscode.tasks.__ended(e, cp.spawnSync(x.process, x.args, { cwd: x.options.cwd, encoding: 'utf8' }).status);
      }
      assert.strictEqual(await Promise.race([seen, sleep(90000).then(() => 'no task ended')]), 0);
      await until(() => page.data.ran && page.data.ran.after, 'the page to have the run on the new code', 20000);
      const rows = page.data.ran.result.filter((r) => r.differs);
      assert.ok(rows.length, JSON.stringify(page.data.ran.result));
      return note + 'run by itself: ' + rows[0].name + ' ' + rows[0].before.text + ' -> ' + rows[0].after.text;
    } finally {
      api.watch.pause = pause;
      await api.host.context.workspaceState.update(repeat, undefined);
      fs.writeFileSync(file, was);
      await sleep(STUB ? 1200 : 4000);                // the canvas reads the file as it was
      await until(() => panel.bundle && panel.bundle.graphVersion === drawn, 'the canvas to be as it was', 30000);
      if (page) page.panel.dispose();
      if (!had) fs.rmSync(outputs, { recursive: true, force: true, maxRetries: 5 });
      if (process.platform === 'win32') cp.spawnSync('attrib', ['-R', path.join(folder, '.git', '*'), '/S'], { windowsHide: true });
      try {
        fs.rmSync(path.join(folder, '.git'), { recursive: true, force: true, maxRetries: 5 });
      } catch (e) {
        api.host.log('left behind: the repository of this check (' + e.code + ')');
      }
    }
  });

  await check('source files hold exactly what the test wrote, nothing else', async () => {
    const text = fs.readFileSync(path.join(folder, 'analysis', 'impute.py'), 'utf8');
    assert.ok(text.includes('column_median(train + test, column)'));
    if (process.env.FLOWREVIEW_TEST_ASSISTANT) return 'an assistant worked here and may have run the project: compiled files are its own';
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
    assert.strictEqual(panel.bundle.reviews.filter((r) => r.kind !== 'request').length, 1);
    assert.deepStrictEqual(panel.bundle.reviews.filter((r) => r.kind === 'request').map((r) => r.status).sort(), ['resolved', 'superseded', 'superseded', 'superseded', 'superseded', 'superseded', 'superseded', 'superseded', 'superseded'], 'the change requests are still there: one accepted, eight withdrawn');
    assert.strictEqual(panel.bundle.reviews[0].status, 'confirmed');
    // the two runs of the demo, and the run with pictures imported for the picture check
    // (beside those the scenario recorded itself; "called as ..." is the run a request asked for after its change,
    // and a run made with a kept way to run the flow carries that one's name)
    // ("other call" is the run the second scenario was kept from)
    const others = panel.bundle.runs.filter((r) => !r.scenario && !/^(from the test|from the terminal|after the change|called as |check: |rule: |other call$)/.test(r.label)).map((r) => r.label);
    assert.strictEqual(others.length, fs.existsSync(PICTURES) ? 3 : 2, JSON.stringify(others));
    assert.strictEqual(panel.bundle.runs.filter((r) => r.label === 'other call').length, 1);
    assert.deepStrictEqual(panel.bundle.scenarios, [], 'the way to run it that was removed stays removed, and its runs stay');
    // (three: the one after the edit, which could not tell for the edited step, the one after the person said what
    // the step is, and the one on a changed file)
    assert.strictEqual(panel.bundle.runs.filter((r) => r.scenario).length, 3, JSON.stringify(panel.bundle.runs.filter((r) => r.scenario).map((r) => [r.label, r.runId])));
    assert.strictEqual(panel.bundle.checks.length, 1, 'the check made from the accepted request is still there');
    assert.deepStrictEqual(panel.bundle.rules, [], 'the rule that was removed stays removed');
    assert.ok(panel.bundle.runs.some((r) => r.label === 'from the test'), 'the run recorded from the canvas is still there');
  });

  await check('real webview: a picture of the restored canvas', async () => snapshot('vscode-canvas-after-reload.png'));

  save();
  const failed = results.filter((r) => !r.ok);
  if (failed.length) throw new Error(failed.length + ' integration check(s) failed: ' + failed.map((f) => f.name).join('; '));
}

module.exports = { run, afterReload, harness, until, sleep, ID };
