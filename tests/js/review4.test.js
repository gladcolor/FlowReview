'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Module = require('module');
const values = require('../../media/values');
const i18n = require('../../media/i18n');
require('../../media/view');
require('../../media/details');

// Only exercise message routing. No real CLI, terminal, or user action.
const original = Module._load;
let FlowPanel, assistant;
try {
  Module._load = function (name, ...args) {
    return name === 'vscode' ? {} : original.call(this, name, ...args);
  };
  ({ FlowPanel } = require('../../src/panel'));
  assistant = require('../../src/assistant');
} finally {
  Module._load = original;
}

test('a request with no displayed after run cannot keep a later run as a check', async () => {
  const writes = [];
  const p = Object.assign(Object.create(FlowPanel.prototype), {
    host: { userName: async () => 'fixture' },
    bundle: { reviews: [{ id: 'req', entry: 'job.py', target: { type: 'node', id: 'step' } }] },
    post() {}, async load() {},
    async cli(args, payload) {
      if (args[0] === 'request') return { requests: [{ id: 'req', observedIn: ['earlier', 'unseen'] }] };
      writes.push([args[0], args[1], payload.run]);
    },
  });
  await p.onMessage({ type: 'acceptRequest', id: 'req', check: true, run: null });
  assert.deepEqual(writes, []);
});

test('the change task only suggests running the rules listed for its entry', () => {
  const task = assistant.taskText('change', { root: 'proj', store: 'store', entry: 'one.py',
    base: 'query', request: 'req', author: 'ai:test', record: 'record',
    brief: 'Rule rl_one', rules: [{ id: 'rl_one' }] });
  assert.deepEqual(task.match(/--rule [\w-]+/g), ['--rule rl_one']);
});

test('a missing digest does not let A stand for B in Values', () => {
  const side = repr => ({ outputs: { x: { repr, digest: null } } });
  const row = { a: side('alpha'), b: side('beta'), state: 'not-comparable', diffs: [] };
  const panel = values.panel('step', { comparison: {}, rowsByNode: new Map([['step', row]]) });
  assert.equal(panel.rows[0].b, 'beta');
});

test('one matching step and an incomparable target do not mean every step matched', (t) => {
  const old = globalThis.document;
  t.after(() => { globalThis.document = old; });
  globalThis.document = {
    createTextNode: text => ({ textContent: text }),
    createElement: () => ({ children: [], setAttribute() {}, addEventListener() {},
      appendChild(child) { this.children.push(child); } }),
  };
  const inspector = new globalThis.FR.Inspector(null, { state: { drafts: {} } });
  const block = inspector.effectBlock({ moved: [], counts: { same: 1, notComparable: 1 },
    before: { runId: 'a' }, after: { runId: 'b' }, status: { after: 'ok' },
    target: { state: 'not-comparable' }, sameCall: true }, 'req');
  assert.doesNotMatch(block.children[0].textContent, /every step/);
});

test('the final result comparison has Chinese words for all states', (t) => {
  t.after(() => i18n.setLanguage('en'));
  i18n.setLanguage('zh');
  for (const state of ['same', 'different', 'not-comparable']) assert.notEqual(i18n.t(state), state);
});

test('a rule result arriving mid-load queues a refresh', (t) => {
  const path = require('path');
  const p = Object.assign(Object.create(FlowPanel.prototype), {
    host: { storeDirResolved: () => 'store' }, loading: true,
  });
  FlowPanel.panels.set('review4', p);
  t.after(() => FlowPanel.panels.delete('review4'));
  FlowPanel.stagesChanged(path.join('store', 'rules.json'));
  assert.deepEqual(p.again, { quiet: true });
});

test('a stale check and an incomparable rule have no passing glyph', () => {
  require('../../media/canvas');
  const marks = globalThis.FR.Canvas.prototype._marks({}, { check: 'stale', rule: 'not-comparable' });
  assert.doesNotMatch(marks, /[✔≡]/);
});
