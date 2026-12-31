'use strict';
// Review 5. Exercise the real inspector on the two preview bundles.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
require('../../media/i18n');
const { Model } = require('../../media/view');
require('../../media/details');
const { FR } = globalThis;

const all = (el) => [el, ...(el.children || []).flatMap(all)];
const text = (el) => all(el).map((e) => e.textContent || '').join('');
const buttons = (el) => all(el).filter((e) => e.tag === 'button');
const primary = (el) => buttons(el).filter((e) => /\bprimary\b/.test(e.className)).map(text);
const click = (el, name) => buttons(el).find((b) => text(b) === name).listeners.click();

function scenario(t, name = 'demo-plan') {
  const saved = globalThis.document;
  t.after(() => { globalThis.document = saved; });
  globalThis.document = {
    createTextNode: (textContent) => ({ textContent }),
    createElement: (tag) => ({
      tag, children: [], listeners: {},
      appendChild(kid) { this.children.push(kid); },
      addEventListener(key, f) { this.listeners[key] = f; },
      setAttribute(key, value) { this[key] = value; },
    }),
  };
  const { ids, bundle } = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../tools/preview-data', name + '.json'), 'utf8'));
  const request = bundle.reviews.find((r) => r.id === ids.request);
  const st = bundle.requests[ids.request];
  const state = { bundle, drafts: {}, model: new Model(bundle), overlay: null, comparison: null };
  const sent = [];
  const actions = {
    draft(k, v) { if (v) state.drafts[k] = v; else delete state.drafts[k]; },
    copy(s) { sent.push(s); },
    planRequest(id, plan) { sent.push(plan); },
  };
  const ins = new FR.Inspector(null, { state, actions });
  return { ids, st, bundle, ins, request, sent, row: () => ins.requestRow(request, true) };
}

test('editing the plan leaves Save as the only primary action', (t) => {
  const { row } = scenario(t, 'demo-loop');
  click(row(), 'Change…');
  const edit = row();
  const select = all(edit).find((e) => e.tag === 'select');
  select.value = 'r_demo_v2_heldout';
  select.listeners.change();
  assert.deepEqual(primary(edit), ['Save']);
});

test('a failed planned run is offered for retry once', (t) => {
  const { row, st } = scenario(t);
  Object.assign(st, { observedIn: ['bad'], onlyInFailedRuns: true, observedFailed: ['bad'] });
  Object.assign(st.plan.items.find((i) => i.kind === 'after'), { state: 'failed', run: 'bad' });
  assert.deepEqual(primary(row()), ['Record it…']);
});

test('a missing step cannot be reached by recording the same graph again', (t) => {
  const { row, st } = scenario(t);
  Object.assign(st, { state: 'lost', changed: false, observedIn: [] });
  Object.assign(st.plan.items[0], { state: 'lost', ok: false });
  st.plan.open++;
  assert.ok(!primary(row()).includes('Record it…'));
});

test('a plan can be removed after the last eligible item disappears', (t) => {
  const { row, bundle, st } = scenario(t);
  bundle.runs = []; bundle.checks = []; bundle.rules = [];
  for (const i of st.plan.items.slice(1)) {
    Object.assign(i, { ok: false, state: { before: 'missing', after: 'no-before', rule: 'removed' }[i.kind] });
  }
  click(row(), 'Change…');
  assert.ok(buttons(row()).some((b) => /Save|Remove|Clear/.test(text(b))), 'Only Cancel is available');
});

test('a selected run disappearing on refresh requires an explicit replacement or removal', (t) => {
  const { row, bundle, sent } = scenario(t, 'demo-loop');
  click(row(), 'Change…');
  const select = all(row()).find((e) => e.tag === 'select');
  select.value = 'r_demo_v2_heldout';
  select.listeners.change();
  bundle.runs = bundle.runs.filter((r) => r.runId !== select.value);
  const edit = row();
  const save = buttons(edit).find((b) => text(b) === 'Save');
  if (save && !save.disabled) save.listeners.click();
  assert.ok(!sent.length || sent[0].before === select.value, JSON.stringify(sent));
});

test('Copy as text gives the coding agent the chosen run and rule', (t) => {
  const { ins, ids, sent } = scenario(t);
  const section = ins.stepRequests(ids.median, []);
  all(section).find((e) => e.tag === 'textarea').value = 'Change this.';
  const selected = all(section).find((e) => e.tag === 'select').value;
  assert.ok(selected);
  click(section, 'Copy as text');
  assert.deepEqual([selected, ids.rule].filter((s) => !sent[0].includes(s)), []);
});

test('a task does not tell the assistant to run missing evidence', () => {
  const load = Module._load;
  let taskText;
  try {
    Module._load = function (name, ...args) {
      return name === 'vscode' ? {} : load.call(this, name, ...args);
    };
    ({ taskText } = require('../../src/assistant'));
  } finally {
    Module._load = load;
  }
  const plans = { a: { beforeRun: 'gone', checks: ['ck_missing', 'ck_live'], items: [
    { kind: 'before', run: 'gone', state: 'missing', ok: false },
    { kind: 'check', id: 'ck_missing', state: 'removed', ok: false },
    { kind: 'check', id: 'ck_live', state: 'stale', ok: false },
  ] } };
  const task = taskText('change', { root: 'proj', store: 'store', base: 'query', record: 'record',
    entry: 'job.py', author: 'ai:test', request: 'a', rules: [], brief: 'brief', plans });
  assert.match(task, /--check ck_live/);
  assert.doesNotMatch(task, /--like gone|--check ck_missing/);
});

