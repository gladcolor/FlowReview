'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const page = require('./page_stub').openCheck();
const demo = require('../../tools/preview-data/check-demo.json').result;
const show = (data, compared = {}) => page.send({ type: 'check', data: { ...demo, ...data }, compared });
const all = (s) => page.document.querySelectorAll(s);
const text = () => page.document.getElementById('app').textContent;

test('project text stays text and thousands of findings start folded', () => {
  const literal = '<img src=x> & "a"';
  show({ findings: Array(5000).fill({ text: literal, level: 'look', kind: 'value' }) });
  assert.equal(all('img').length, 0);
  assert.ok(text().includes(literal));
  assert.equal(all('.ck-item').length, 12);
});

test('a deleted file has no live link and an unread file is not called unchanged', () => {
  show({ files: [{ path: 'gone.py', status: 'removed' }, { path: 'types.pyi', status: 'added' }],
    findings: [{ text: 'gone', file: 'gone.py', kind: 'test-removed', level: 'look' }], functions: [] });
  assert.ok(!all('button').some((b) => b.textContent === 'gone.py'));
  assert.ok(text().includes('types.pyi'));
  assert.ok(!text().includes('No step of the program.'));
});

test('an untitled commit still says which two versions were compared', () => {
  show({ until: { commit: '1234567890' } });
  assert.ok(text().includes('12345678'));
  assert.ok(!text().includes('folder as it is'));
});

test('a failed reload clears the last verdict', () => {
  show({});
  page.send({ type: 'error', code: 'root-missing', message: 'gone' });
  assert.equal(page.FR.check.state.data, null);
});

async function panel(t) {
  const root = __dirname;
  const extensionPath = path.resolve(root, '../..');
  const stub = require('./vscode_stub').create({ workspaceFolder: root, extensionPath });
  const load = Module._load;
  Module._load = function (id, ...rest) { return id === 'vscode' ? stub.vscode : load.call(this, id, ...rest); };
  let CheckPanel;
  try {
    for (const name of ['panel', 'check']) delete require.cache[require.resolve('../../src/' + name)];
    require('../../src/panel');
    CheckPanel = require('../../src/check').CheckPanel;
  } finally { Module._load = load; }
  const errors = [];
  const host = { context: { workspaceState: stub.memento() }, extensionPath, cli: async () => demo, language: () => 'en', storeDirResolved: dir => path.join(dir, '.flowreview'), showError: e => errors.push(e) };
  const cp = await CheckPanel.open(host, root);
  t.after(() => { cp.panel.dispose(); stub.stop(); });
  return { cp, errors, vscode: stub.vscode };
}

test('a history lookup that fails after the folder disappears is reported', async t => {
  const { cp, errors } = await panel(t);
  cp.host.cli = async () => { throw new Error('gone'); };
  await cp.onMessage({ type: 'compare' });
  assert.equal(errors[0].message, 'gone');
});

test('a late history picker cannot replace the newer choice', async t => {
  const { cp, vscode } = await panel(t);
  let release;
  cp.host.cli = async () => new Promise(resolve => { release = resolve; });
  const old = cp.onMessage({ type: 'compare' });
  cp.host.cli = async () => ({ commits: [] });
  vscode.window.showQuickPick = async () => ({ since: { ref: 'new' } });
  await cp.onMessage({ type: 'compare' });
  vscode.window.showQuickPick = async () => ({ since: { ref: 'old' } });
  release({ commits: [] });
  await old;
  assert.equal(cp.since.ref, 'new');
});

test('an error after disposal does not alert the reader', async t => {
  const { cp, errors } = await panel(t);
  cp.host.cli = async () => { cp.panel.dispose(); throw new Error('gone'); };
  await cp.load();
  assert.deepEqual(errors, []);
});

test('clearing a report also cancels a pending file choice', async t => {
  const { cp, vscode } = await panel(t);
  cp.said = 'The score was 3.456.';
  let release;
  vscode.window.showOpenDialog = () => new Promise(resolve => { release = resolve; });
  const old = cp.onMessage({ type: 'against' });
  await cp.onMessage({ type: 'said', text: '' });
  release([{ fsPath: 'old.csv' }]);
  await old;
  assert.deepEqual(cp.against, []);
});

test('copy during a reload waits for the answer and never copies the one before', async t => {
  const { cp, vscode } = await panel(t);
  let release;
  cp.host.cli = () => new Promise(resolve => { release = resolve; });
  const pending = cp.load();
  const copied = cp.onMessage({ type: 'copy' });
  await Promise.resolve();
  assert.equal(await vscode.env.clipboard.readText(), '');
  release(Object.assign({}, demo, { told: 'the answer of now' }));
  await Promise.all([pending, copied]);
  assert.match(await vscode.env.clipboard.readText(), /the answer of now$/);
});

