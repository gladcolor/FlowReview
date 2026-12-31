'use strict';
// Real canvas and host, with a stand-in editor. The last test also uses the real query CLI.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const cp = require('node:child_process');
const Module = require('node:module');
const repo = path.resolve(__dirname, '../..');
const demo = require('../../tools/preview-data/demo-loop.json');
const page = require('./page_stub').open();
const step = demo.ids.median;
const id = 'sc_0123456789';
const run = 'r_demo_after';
const kept = { id: step, label: 'column_median', file: 'impute.py', line: 28 };
const msg = (action) => ({ type: 'scenarioStep', id, step, action });

function draw(flags, why, lang = 'en', state = 'not-known') {
  const scenario = {
    id, title: 'Trial', state, call: {}, inputs: {}, reads: {}, mustReach: [{ ...kept, ...flags }],
    lastRun: { runId: run, status: 'ok', reached: [], notReached: [],
      notKnown: why ? [{ ...kept, why, reached: why === 'changed' ? true : undefined }] : [] },
  };
  page.show({ ...demo.bundle, scenarios: [scenario] }, lang);
  page.actions.setTab('runs');
  assert.deepEqual(page.errors(), []);
  return page.insp().querySelector('.sc-step');
}

test('the changed row sends exactly the choice pressed, even before replay', () => {
  for (const [action, label] of [['accept', 'It is this step'], ['drop', 'Forget this step']]) {
    const row = draw({ changed: true, now: kept }, null, 'en', 'stale');
    const btn = row.querySelectorAll('button').find((b) => b.textContent === label);
    assert.ok(btn, label);
    if (action === 'accept') assert.match(btn.title, /statement.*must reach.*last run/i);
    btn.click();
    assert.deepEqual(page.posted.filter((m) => m.type === 'scenarioStep'), [msg(action)]);
  }
});

test('the last run alone can explain a replacement, but a lost step can only be forgotten', () => {
  assert.match(draw({}, 'changed').textContent, /It is this step/);
  const row = draw({ lost: true }, 'changed');
  assert.doesNotMatch(row.textContent, /It is this step/);
  row.querySelector('[data-act=sc-drop]').click();
  assert.deepEqual(page.posted.at(-1), msg('drop'));
  assert.doesNotMatch(draw({}, null).textContent, /It is this step|Forget this step/);
});

test('unproven is explained on the row, with only Forget available', () => {
  const row = draw({}, 'unproven');
  assert.match(row.textContent, /entered or only tested.*inside or after/);
  assert.doesNotMatch(row.textContent, /It is this step/);
  row.querySelector('[data-act=sc-drop]').click();
  assert.deepEqual(page.posted.at(-1), msg('drop'));
});

test('Chinese covers the two actions, tooltip, unknown entry and tracing advice', () => {
  const row = draw({ changed: true }, 'changed', 'zh');
  assert.match(row.querySelector('[data-act=sc-accept]').title, /上次运行/);
  assert.match(row.querySelector('[data-act=sc-accept]').textContent, /这一步/);
  assert.match(row.querySelector('[data-act=sc-drop]').textContent, /忘记/);
  assert.match(draw({}, 'unproven', 'zh').textContent, /进入.*测试.*之后/);
  page.show({ ...demo.bundle, scenariosDamaged: [{ id, index: 1, problem: 'The scenario names an entry this store does not know.' }] }, 'zh');
  page.actions.setTab('runs');
  assert.match(page.insp().querySelector('.sc-damaged').textContent, /入口/);
});

function overlay(lang, state = 'observed') {
  page.show({ ...demo.bundle, scenarios: [] }, lang);
  page.actions.setRun(run, true);
  const ov = JSON.parse(JSON.stringify(demo.overlays[run]));
  ov.nodes[step].unproven = true;
  ov.nodes[step].state = state;
  page.send({ type: 'overlay', overlay: ov });
  page.actions.select(step, { key: null });
}

test('a header counted on the parent also gets a reason in the Step tab', () => {
  for (const state of ['unobserved', 'not-executed']) {
    overlay('en', state);
    page.actions.setTab('step');
    assert.match(page.insp().textContent, /entered or only tested/);
    assert.doesNotMatch(page.insp().textContent, /never reached this code/);
  }
});

test('the keep form leaves out an observed line whose execution is unproven', () => {
  overlay('en');
  page.actions.setTab('runs');
  page.insp().querySelector('[data-run=' + run + '] [data-act=sc-keep]').click();
  assert.ok(page.insp().querySelector('.sc-new'));
  assert.equal(page.insp().querySelectorAll('.sc-pick').length, 0);
});

test('step evidence describes a test without asserting execution in either language', () => {
  for (const lang of ['en', 'zh']) {
    overlay(lang);
    page.actions.setTab('step');
    const text = page.insp().textContent;
    assert.match(text, lang === 'en' ? /entered or only tested/ : /进入.*测试/);
    assert.doesNotMatch(text, /executed 1 time/);
  }
});

const dialog = { calls: [] };
const fake = { env: { shell: '' }, window: {
  async showWarningMessage(text, options, button) {
    dialog.calls.push({ text, options, button });
    return dialog.yes ? button : undefined;
  },
} };
const load = Module._load;
Module._load = function (name, ...args) {
  return name === 'vscode' ? fake : load.call(this, name, ...args);
};
const { FlowPanel } = require('../../src/panel');
const assistant = require('../../src/assistant');
Module._load = load;

function panel(language = 'en') {
  dialog.calls = [];
  dialog.yes = false;
  return Object.assign(Object.create(FlowPanel.prototype), {
    host: { log() {}, userName: async () => 'fixture', language: () => language, extensionPath: repo,
      python: async () => ({ command: 'python', args: [] }), storeDir: () => null },
    calls: [], errors: [], root: repo, bundle: { scenarios: [{ id, title: 'Trial', mustReach: [kept] }] },
    post(m) { if (m.type === 'error') this.errors.push(m); },
    async cli(args, payload) { this.calls.push([args, payload]); return { requests: [] }; },
    async load() { this.calls.push('load'); },
  });
}

test('accept goes straight to the CLI as the person and refreshes', async () => {
  const p = panel();
  await p.onMessage(msg('accept'));
  assert.deepEqual(p.calls, [[['scenario', 'step', id, '--accept', step], { human: true, by: 'fixture' }], 'load']);
  assert.equal(dialog.calls.length, 0);
});

test('drop requires a positive modal answer, in the chosen language', async () => {
  const p = panel('zh');
  await p.onMessage(msg('drop'));
  assert.equal(dialog.calls.length, 1);
  assert.ok(dialog.calls[0].options.modal);
  assert.match(dialog.calls[0].text, /忘记/);
  assert.match(dialog.calls[0].options.detail, /column_median/);
  const scope = [['scenario', 'show', id], undefined];
  assert.deepEqual(p.calls, [scope]);
  dialog.yes = true;
  await p.onMessage(msg('drop'));
  assert.deepEqual(p.calls, [scope, scope, [['scenario', 'step', id, '--drop', step], { human: true, by: 'fixture' }], 'load']);
});

test('a bad scenario id, step or action is refused before the dialog or CLI', async () => {
  const p = panel();
  for (const bad of [{ id: 'bad' }, { action: 'remove' }, { step: '--human' }, { step: null }]) {
    await p.onMessage({ ...msg('drop'), ...bad });
  }
  assert.equal(p.errors.length, 4);
  assert.deepEqual([p.calls, dialog.calls], [[], []]);
});

test('assistant expects exit 5 on the requested edit and leaves identity to the person', () => {
  const task = assistant.taskText('change', { root: 'proj', store: 'store', entry: 'one.py', base: 'query',
    request: 'req', author: 'ai:test', record: 'record', brief: 'brief', rules: [], plans: {}, scenarios: [{ id }] });
  assert.match(task, /step you were asked to change.*NOT KNOWN.*5/);
  assert.match(task, /whether.*statement.*reached/);
  assert.match(task, /expected.*hide.*work around/i);
  assert.match(task, /only the person.*same step/i);
  assert.match(task, /entered or only tested/);
});

test('the real host asks the real CLI before Run, then accepts an edited step without replay', async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'fr-step-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const p = panel();
  p.root = root;
  const file = path.join(root, 'job.py');
  const data = path.join(root, 'data.txt');
  fs.writeFileSync(data, 'x'.repeat(1100000));
  fs.writeFileSync(file, 'def run():\n    value = 1\n    return value\n');
  function python(script, args, payload, status = 0) {
    const r = cp.spawnSync('python', ['-I', '-B', path.join(repo, 'python', script), '--root', root, ...args],
      { encoding: 'utf8', input: JSON.stringify(payload) });
    assert.equal(r.status, status, r.stderr || r.stdout);
    return r.stdout;
  }
  const record = (args, status) => python('flowreview_record.py', args, undefined, status);
  p.cli = (args, payload) => {
    p.calls.push(args);
    return JSON.parse(python('flowreview_cli.py', payload ? ['--stdin', ...args] : args, payload));
  };
  record(['--entry', 'job.py::run', '--input', 'sample=data.txt', '--import', '--run-id', 'first']);
  const bundle = () => p.cli(['bundle', '--entry', 'job.py::run']).bundle;
  const nid = bundle().snapshot.nodes.find((n) => n.label === 'value = 1').id;
  await p.onMessage({ type: 'addScenario', run: 'first', title: 'Sample', reach: [nid] });
  const row = () => bundle().scenarios[0];
  const sid = row().id;
  fs.writeFileSync(data, 'y'.repeat(1100000));
  assert.deepEqual(row().readiness.bySize, ['sample']);
  p.calls.length = 0;
  await p.onMessage({ type: 'runScenario', id: sid });
  assert.deepEqual(p.calls[0], ['scenario', 'show', sid, '--thorough']);
  assert.equal(p.errors.pop().code, 'scenario-not-ready');
  assert.equal(dialog.calls.length, 0);
  fs.writeFileSync(data, 'x'.repeat(1100000));
  await p.onMessage({ type: 'runScenario', id: sid });
  assert.equal(dialog.calls.length, 1, JSON.stringify(p.errors));
  fs.writeFileSync(file, 'def run():\n    value = 2\n    return value\n');
  assert.match(record(['--scenario', sid], 5), /NOT KNOWN.*which the run reached/);
  const edited = row();
  assert.equal(edited.state, 'not-known');
  p.bundle = bundle();
  await p.onMessage({ type: 'scenarioStep', id: sid, step: nid, action: 'accept' });
  assert.equal(row().state, 'ok', JSON.stringify(p.errors));
  assert.equal(row().lastRun.runId, edited.lastRun.runId);
  assert.match(record(['--scenario', sid], 0), /^REACHED/m);
});
