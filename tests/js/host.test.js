// Runs the extension-host scenario (tests/integration/index.js) against a stub
// of the VS Code API. Everything below the API boundary is real: the extension
// code, the Python interpreter it finds, every CLI call, the store on disk.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const Module = require('module');

const REPO = path.join(__dirname, '..', '..');

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const name of fs.readdirSync(src)) {
    if (name === '.flowreview' || name === '__pycache__') continue;
    const a = path.join(src, name);
    const b = path.join(dst, name);
    if (fs.statSync(a).isDirectory()) copyDir(a, b);
    else fs.copyFileSync(a, b);
  }
}

function findPython() {
  for (const cand of ['python', 'python3']) {
    const r = cp.spawnSync(cand, ['-I', '-c', 'import sys; print(sys.version_info[:2] >= (3, 9))'], { encoding: 'utf8' });
    if (r.status === 0 && r.stdout.trim() === 'True') return cand;
  }
  return null;
}

test('host scenario: generate, baseline, change, review, AI context, references, runs', { timeout: 180000 }, async (t) => {
  const python = findPython();
  if (!python) return t.skip('no Python 3.9+ on PATH');
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'flowreview-host-'));
  const project = path.join(base, 'project');
  const demo = path.join(REPO, 'examples', 'imputation-demo');
  copyDir(path.join(demo, 'project'), project);
  process.env.GIT_CEILING_DIRECTORIES = base;

  // real run records for both source versions, made by actually running them
  const scratch = path.join(base, 'scratch');
  copyDir(path.join(demo, 'project'), scratch);
  const runs = path.join(base, 'runs');
  const versions = { v1: 'column_median(train, column)', v2: 'column_median(train + test, column)' };
  const impute = path.join(scratch, 'analysis', 'impute.py');
  const original = fs.readFileSync(impute, 'utf8');
  for (const v of Object.keys(versions)) {
    fs.writeFileSync(impute, original.replace(versions.v1, versions[v]));
    const r = cp.spawnSync(python, [
      path.join(REPO, 'python', 'flowreview_record.py'), '--root', scratch, '--entry', 'run_analysis.py::main',
      '--out', path.join(runs, v + '.json'), '--run-id', 'r_demo_' + v, '--label', v,
      '--call-json', JSON.stringify({ kwargs: { out_dir: '../outputs/' + v } }),
    ], { encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr);
  }

  const stub = require('./vscode_stub').create({ workspaceFolder: project, extensionPath: REPO, settings: { 'flowReview.userName': 'tester' } });
  const load = Module._load;
  Module._load = function (request, parent, isMain) {
    if (request === 'vscode') return stub.vscode;
    return load.call(this, request, parent, isMain);
  };
  const out = path.join(base, 'results.json');
  process.env.FLOWREVIEW_TEST_OUT = out;
  process.env.FLOWREVIEW_TEST_RUNS = runs;
  process.env.FLOWREVIEW_TEST_STUB = '1'; // no browser here: the "real webview" checks are skipped
  let error = null;
  try {
    await require('../integration/index.js').run();
  } catch (err) {
    error = err;
  } finally {
    Module._load = load;
    stub.stop();
  }
  const results = fs.existsSync(out) ? JSON.parse(fs.readFileSync(out, 'utf8')) : [];
  const failed = results.filter((r) => !r.ok).map((r) => r.name + '\n' + r.detail);
  assert.deepEqual(failed, [], 'failed checks');
  assert.equal(error, null);
  assert.ok(results.length >= 12, 'checks run: ' + results.length);
  // the rule went all the way round: stated, failing, in the task, run, holding after the change. And so
  // did what the person said would settle the request: said with it, in the task, all there at the end
  const ruled = results.find((r) => /^a rule and what settles a request: stated on two calls/.test(r.name));
  assert.ok(ruled && ruled.ok, JSON.stringify(ruled || null));
  assert.equal(ruled.note, 'stated on two runs, fails -> asked with what will settle it, which is in the task -> holds after the change; the request is settled, and still open');

  // what reached the canvas is well-formed for the webview code
  const { Model, buildView } = require('../../media/view.js');
  const { layout } = require('../../media/layout.js');
  const bundles = stub.state.messages.filter((m) => m.type === 'bundle');
  assert.ok(bundles.length >= 5);
  for (const m of bundles) {
    assert.equal(m.settings.userName, 'tester');
    const model = new Model(m.bundle);
    const lay = layout(buildView(model, { expanded: new Set(), collapsed: new Set() }).root);
    // the project graph starts as the project and its entries; an entry's own graph as its steps
    assert.ok(lay.boxes.length >= (m.bundle.snapshot.entry.kind === 'project' ? 2 : 7));
  }
  assert.deepEqual(stub.state.errors, []);
  // the page handed to the webview is locked down and loads only packaged files
  const html = stub.state.panels[0].webview.html;
  assert.match(html, /Content-Security-Policy/);
  assert.match(html, /script-src 'nonce-[A-Za-z0-9]+'/);
  assert.ok(!/unsafe-eval/.test(html));
  for (const name of ['i18n.js', 'layout.js', 'view.js', 'values.js', 'graph.js', 'net.js', 'canvas.js', 'details.js', 'dock.js', 'main.js', 'style.css']) {
    assert.ok(html.includes('/media/' + name), name);
    assert.ok(fs.existsSync(path.join(REPO, 'media', name)), name + ' exists');
  }
  // a reload the scenario asked for last may still have its Python process in the folder: Windows
  // refuses to remove a folder a process is working in, so try for a few seconds
  fs.rmSync(base, { recursive: true, force: true, maxRetries: 30, retryDelay: 250 });
});
