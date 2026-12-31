'use strict';
// Drive the editor events explicitly so every await point is reproducible.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
function gate() {
  let release;
  const wait = new Promise((resolve) => { release = resolve; });
  return { wait, release };
}
const data = (stands) => ({ stands, functions: [{ behaviour: true }], findings: [], verdict: 'holds', summary: stands });

function setup(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'fr14-'));
  const extensionPath = path.resolve(__dirname, '../..');
  const stub = require('./vscode_stub').create({ workspaceFolder: root, extensionPath });
  stub.stop();
  const { vscode: v, state } = stub;
  const saved = new v.EventEmitter(), folders = new v.EventEmitter(), ended = new v.EventEmitter();
  const config = new v.EventEmitter();
  v.workspace.onDidChangeConfiguration = config.event;
  v.workspace.onDidSaveTextDocument = saved.event;
  v.workspace.onDidChangeWorkspaceFolders = folders.event;
  v.tasks.onDidEndTask = ended.event;
  const load = Module._load;
  Module._load = function (id, ...args) { return id === 'vscode' ? v : load.call(this, id, ...args); };
  for (const id of ['watch', 'check', 'record', 'panel']) delete require.cache[require.resolve('../../src/' + id)];
  const { Watch } = require('../../src/watch');
  const { CheckPanel } = require('../../src/check');
  const record = require('../../src/record');
  require('../../src/panel');
  Module._load = load;
  const host = {
    extensionPath, config: () => ({ get: (k, fallback) => fallback }), language: () => 'en',
    context: { subscriptions: [], workspaceState: stub.memento() },
    cli: async () => data('new'), log: () => {}, storeDirResolved: () => root,
    showError: (e) => { throw e; },
  };
  const watch = host.watch = new Watch(host);
  const st = watch.of(root);
  watch.settle = 10000;
  const uri = v.Uri.file(path.join(root, 'sample.py'));
  const run = path.join(root, 'runs', 'sample.json');
  fs.mkdirSync(path.dirname(run));
  fs.writeFileSync(run, '{"call":{"args":[1]}}');
  record.buildLike = async () => ({ python: 'python', argv: ['--like', 'sample'], command: 'example' });
  const enable = async () => { v.window.__script([{ button: 'Turn On' }]); await watch.setRepeat(root, true, 'sample', 'approved'); };
  t.after(() => {
    for (const cp of CheckPanel.panels.values()) cp.panel.dispose();
    for (const d of host.context.subscriptions) d.dispose();
    fs.rmSync(root, { recursive: true, force: true });
  });
  return { v, root, uri, host, state, st, watch, enable, record, run, saved, folders, ended, CheckPanel, config };
}

test('only the newest change opens the page, even after a rejected check', async (t) => {
  const { host, state, watch, st, uri, CheckPanel, root } = setup(t);
  let n = 0;
  const g = gate();
  host.cli = async () => { if (++n === 1) return g.wait; return data('last'); };
  watch.changed(uri);
  const checking = watch.look(st);
  watch.changed(uri);
  watch.look(st);
  g.release(data('first'));
  await checking;
  assert.equal(CheckPanel.get(root).data.stands, 'last');
  assert.equal(state.panels.length, 1);
  assert.equal(n, 2);
  CheckPanel.get(root).panel.dispose();
  st.closed = false;
  host.cli = async () => { if (++n === 3) throw new Error('transient'); return data('retry'); };
  watch.settle = 5;
  watch.changed(uri);
  await watch.look(st);
  assert.equal(state.status.visible, false);
  await delay(80);
  assert.equal(CheckPanel.get(root).data.stands, 'retry');
  assert.equal(n, 4);
});

test('a manual save and a different write to that file inside five seconds', async (t) => {
  const { watch, st, saved, uri, v, state } = setup(t);
  const doc = { uri, getText: () => 'x=1' };
  state.activeEditor = { document: doc };
  v.workspace.__willSave(doc, 1);
  fs.writeFileSync(uri.fsPath, doc.getText());
  saved.fire(doc);
  watch.changed(uri);
  assert.equal(st.outside, false);
  fs.writeFileSync(uri.fsPath, 'x=2');
  watch.changed(uri);
  assert.equal(st.outside, true);
});

test('seen belongs to the rendered page, disposal during a load cannot mark it', async (t) => {
  const { host, root, CheckPanel, state } = setup(t);
  const page = await CheckPanel.open(host, root, { data: data('one') });
  const calls = [], g = gate();
  host.cli = (_, args) => { calls.push(args); return g.wait; };
  page.show(data('two'));
  const told = state.notices.length;
  await page.onMessage({ type: 'seen', stands: 'one' });
  assert.equal(calls.length, 0);
  assert.match(state.notices.slice(told).join(), /folder has changed since this was drawn/);
  const load = page.load();
  const mark = page.onMessage({ type: 'seen', stands: 'two' });
  page.panel.dispose();
  g.release(data('three'));
  await Promise.all([load, mark]);
  assert.equal(calls.length, 1);
  assert.equal(CheckPanel.get(root), null);
  assert.doesNotMatch(state.status.tooltip, /three/);
});

test('a removed folder cannot launch a task or take the other folder’s status', async (t) => {
  const { v, root, host, watch, st, state, folders, enable } = setup(t);
  await enable();
  const other = path.join(root, 'other');
  fs.mkdirSync(other);
  const first = v.workspace.workspaceFolders[0];
  const second = { uri: v.Uri.file(other) };
  v.workspace.workspaceFolders.push(second);
  v.workspace.getWorkspaceFolder = (uri) => v.workspace.workspaceFolders.find((f) => f.uri.fsPath === uri.fsPath);
  const g = gate();
  host.cli = () => g.wait;
  const check = watch.look(st), run = watch.again(st);
  watch.told(other, data('second'), []);
  v.workspace.workspaceFolders.shift();
  folders.fire({ removed: [first], added: [] });
  g.release(data('first'));
  await Promise.all([check, run]);
  assert.match(state.status.tooltip, /second/);
  assert.equal(state.tasks, undefined);
});

test('switching the setting off invalidates pending work even when switched back on', async (t) => {
  const { st, watch, enable, config, uri, state } = setup(t);
  await enable();
  watch.changed(uri);
  assert.ok(st.later);
  watch.mode = () => 'off';
  config.fire({});
  watch.mode = () => 'open';
  assert.equal(st.later, null);
  assert.equal(state.tasks, undefined);
});

for (const reason of ['off', 'trust', 'setting', 'edit', 'replacement', 'interpreter']) {
  test('repeat checks again just before launch, ' + reason, async (t) => {
    const { watch, st, root, state, record, enable, uri, v, run } = setup(t);
    await enable();
    const g = gate(), started = gate();
    const job = await record.buildLike();
    record.buildLike = () => { started.release(); return g.wait; };
    const pending = watch.again(st);
    await started.wait;
    if (reason === 'off') await watch.setRepeat(root, false);
    if (reason === 'trust') v.workspace.isTrusted = false;
    if (reason === 'setting') watch.mode = () => 'off';
    if (reason === 'edit') watch.changed(uri);
    if (reason === 'replacement') fs.writeFileSync(run, '{"call":{"args":[2]}}');
    if (reason === 'interpreter') job.python = 'other';
    g.release(job);
    await pending;
    assert.equal(state.tasks, undefined);
    if (reason === 'replacement' || reason === 'interpreter') assert.equal(watch.repeats(root), null, 'a yes to something else is not kept, and not shown as on');
  });
}

test('failed launch, concurrent starts, writes during an unending task, failed task and repeated code', async (t) => {
  const { watch, st, enable, uri, v, state, host, ended } = setup(t);
  await enable();
  const execute = v.tasks.executeTask;
  v.tasks.executeTask = async () => { throw new Error('start failed'); };
  await assert.rejects(watch.again(st), /start failed/);
  v.tasks.executeTask = execute;
  await Promise.all([watch.again(st), watch.again(st)]);
  assert.equal(state.tasks.length, 1);
  assert.equal(state.tasks[0].task.execution.options.env.FLOWREVIEW_EXPECT_RUN, 'approved');
  host.cli = async () => data('during');
  watch.changed(uri);
  assert.ok(st.timer);
  assert.equal(st.later, null);
  await watch.look(st);
  assert.match(state.status.tooltip, /during/);
  await watch.again(st);
  assert.equal(state.tasks.length, 1);
  const execution = state.tasks[0];
  v.tasks.__ended(execution, 1);
  ended.fire({ execution });
  await delay(1550);
  assert.equal(st.task, null);
  host.cli = async () => data('new');
  await watch.again(st);
  assert.equal(state.tasks.length, 1);
  host.cli = async () => data('next');
  await watch.again(st);
  assert.equal(state.tasks.length, 2);
});

test('a yes runs what is there now, and turning it off again at once does not', async (t) => {
  const { watch, st, root, enable, state } = setup(t);
  watch.settle = 20;
  await enable();
  await watch.setRepeat(root, false);
  await delay(120);
  assert.equal(state.tasks, undefined);
  await enable();
  await delay(300);
  assert.equal(state.tasks.length, 1);
  assert.equal(st.later, null);
});

test('an edit while the call runs is run too, and a program that rewrites itself does not go round for ever', async (t) => {
  const { watch, st, root, enable, state, v, ended, uri, host } = setup(t);
  watch.pause = 20;
  await enable();
  let n = 0;
  host.cli = async () => data('state ' + n);
  await watch.again(st);
  // between the end of the call and the moment its last writes have been told: an edit of somebody else
  const finish = () => { const e = state.tasks[state.tasks.length - 1]; v.tasks.__ended(e, 0); ended.fire({ execution: e }); };
  finish();
  await delay(30);
  n++;
  fs.writeFileSync(uri.fsPath, 'x=9');
  watch.changed(uri);
  await delay(1700);
  assert.equal(state.tasks.length, 2);
  // written during each call: twice more, and then no more
  for (const want of [3, 4, 4]) {
    n++;
    fs.writeFileSync(uri.fsPath, 'x=' + n);
    watch.changed(uri);
    if (st.task) finish();
    await delay(1700);
    assert.equal(state.tasks.length, want);
  }
  assert.equal(st.later, null);
});

test('a task that ends before executeTask resolves cannot block future runs', async (t) => {
  const { watch, st, enable, v, ended } = setup(t);
  await enable();
  v.tasks.executeTask = async (task) => {
    const execution = { task };
    ended.fire({ execution });
    return execution;
  };
  await watch.again(st);
  await delay(1550);
  assert.equal(st.task, null);
});
