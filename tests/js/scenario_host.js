'use strict';
// The editor is a stand-in. The panel, its CLI transport, the store and recorder are real.
const assert = require('node:assert/strict');
const cp = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');
const repo = path.resolve(__dirname, '../..');
const py = require('../../src/python');
const page = require('./page_stub').open();
const entry = 'demo.py::run';

async function setup(t) {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'flow review7 '));
  const root = path.join(base, 'project'), store = path.join(base, 'store');
  fs.mkdirSync(root);
  const file = path.join(root, 'demo.py'), data = path.join(root, 'input.txt');
  const write = expr => fs.writeFileSync(file, 'def run(n=1):\n    value = ' + expr + '\n    return value\n');
  write('n');
  fs.writeFileSync(data, 'a'.repeat(1100000));
  const stub = require('./vscode_stub').create({ workspaceFolder: root, extensionPath: repo });
  t.after(() => { stub.stop(); fs.rmSync(base, { recursive: true, force: true }); });
  const load = Module._load;
  Module._load = function (id, ...args) { return id === 'vscode' ? stub.vscode : load.call(this, id, ...args); };
  const { FlowPanel } = require('../../src/panel');
  const assistant = require('../../src/assistant');
  Module._load = load;
  const python = await py.findPython([{ command: 'python', args: [] }]);
  const host = { extensionPath: repo, language: () => 'en', userName: async () => 'fixture',
    storeDir: () => store, storeDirResolved: () => store, python: async () => python,
    cli: (dir, args, stdin) => py.run(python, repo, args, { root: dir, store, stdin }),
    showError(err) { throw err; } };
  const errors = [];
  const panel = Object.assign(Object.create(FlowPanel.prototype), { host, root, entry, panel: {},
    post(m) { if (m.type === 'error') errors.push(m); } });
  function run(argv, status = 0) {
    const r = cp.spawnSync(python.command, argv, { cwd: root, encoding: 'utf8' });
    assert.equal(r.status, status, r.stderr || r.stdout);
    return JSON.parse(r.stderr.trim().split('\n').at(-1));
  }
  const record = (...words) => run(['-I', '-B', path.join(repo, 'python', 'flowreview_record.py'),
    '--root', root, '--store', store, '--entry', entry, '--import', ...words]);
  record('--input', 'sample=input.txt', '--run-id', 'basis');
  await panel.load({});
  const node = panel.bundle.snapshot.nodes.find(n => n.label === 'value = n').id;
  const send = (type, msg) => panel.onMessage({ type, ...msg });
  await send('addScenario', { title: 'trial', run: 'basis', reach: [node] });
  assert.deepEqual(errors, []);
  const id = panel.bundle.scenarios[0].id;
  function draw() {
    page.show(panel.bundle, 'en');
    page.actions.setTab('runs');
    assert.deepEqual(page.errors(), []);
    return page.insp().querySelector('.scenario');
  }
  return { id, node, panel, send, draw, errors, data, write, run, record, root, store, assistant, ui: stub.state };
}

module.exports = { setup, entry, page };
