'use strict';
// What a person said will settle a request (python/flowreview/plan.py), as the side panel
// shows it and as the host passes it on: said with the request, shown item by item with what
// to do about the open ones, the run after the change recorded with the call of the run
// before it, and an assistant told how to make that run. Nothing here accepts a request.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const Module = require('module');

require('../../media/i18n.js');
const { Model } = require('../../media/view.js');
require('../../media/details.js');
const FR = globalThis.FR;

// of VS Code the host code needs a dialog and a terminal here: both are scripted
const ui = { dialogs: [], typed: [], answer: undefined };
const fake = {
  env: { shell: '' },
  workspace: {},
  window: {
    showWarningMessage: async (text, options, ...buttons) => {
      ui.dialogs.push({ text, detail: options.detail, modal: options.modal, buttons });
      return ui.answer;
    },
    createTerminal: (options) => ({ show() {}, sendText: (line) => ui.typed.push({ name: options.name, cwd: options.cwd, line }) }),
  },
};
const original = Module._load;
let FlowPanel;
let assistant;
let record;
try {
  Module._load = function (name, ...args) {
    return name === 'vscode' ? fake : original.call(this, name, ...args);
  };
  ({ FlowPanel } = require('../../src/panel'));
  assistant = require('../../src/assistant');
  record = require('../../src/record');
} finally {
  Module._load = original;
}

const REPO = path.join(__dirname, '..', '..');
const DATA = path.join(REPO, 'tools', 'preview-data');
const read = (name) => JSON.parse(fs.readFileSync(path.join(DATA, name + '.json'), 'utf8'));
const open = read('demo-plan');   // the change is made, the run after it is not
const done = read('demo-loop');   // the run is made and the rule holds

// just enough of a document for the side panel to build in
function fakeDocument() {
  const el = (tag) => ({
    tag, children: [], listeners: {},
    setAttribute(k, v) { this[k] = v; },
    addEventListener(k, fn) { this.listeners[k] = fn; },
    appendChild(child) { this.children.push(child); },
    focus() { this.focused = true; },
  });
  return { createTextNode: (text) => ({ textContent: text }), createElement: el };
}

function withDocument(t) {
  const old = globalThis.document;
  t.after(() => { globalThis.document = old; });
  globalThis.document = fakeDocument();
}

function textOf(el) {
  return (el.textContent || '') + (el.children || []).map(textOf).join('');
}

function all(el, pred, out) {
  out = out || [];
  for (const kid of el.children || []) {
    if (pred(kid)) out.push(kid);
    all(kid, pred, out);
  }
  return out;
}

const hasClass = (name) => (el) => typeof el.className === 'string' && el.className.split(' ').indexOf(name) >= 0;
const buttons = (el) => all(el, hasClass('btn')).map((b) => ({ text: textOf(b), click: b.listeners.click, title: b.title, primary: hasClass('primary')(b), quiet: hasClass('quiet')(b) }));
const named = (list, text) => list.find((b) => b.text === text);

function inspector(data, change) {
  const bundle = JSON.parse(JSON.stringify(data.bundle));
  const state = { drafts: {}, bundle, model: new Model(bundle), overlay: null, comparison: null };
  const calls = [];
  const note = (name) => (...args) => calls.push([name].concat(args));
  const actions = { compare() {}, select() {}, showSince() {}, copy() {} };
  for (const name of ['acceptRequest', 'setRun', 'recordRun', 'recordLike', 'runRule', 'runCheck', 'handRequest', 'updateReview', 'planRequest', 'addRequest']) actions[name] = note(name);
  // what main.js does with a draft: keep it and draw again (drawing again is the test's to do)
  actions.draft = (key, value) => {
    if (value === undefined || value === null || value === false) delete state.drafts[key];
    else state.drafts[key] = value;
  };
  const request = bundle.reviews.find((r) => r.id === data.ids.request);
  if (change) change(bundle.requests[request.id], state, bundle);
  return { ins: new FR.Inspector(null, { state, actions }), state, bundle, calls, request };
}

test('with the change made and the run after it missing, the request says so and offers that run', (t) => {
  withDocument(t);
  const { ins, calls, request } = inspector(open);
  const row = ins.requestRow(request, true);
  const block = all(row, hasClass('rq-plan'))[0];
  assert.ok(block, 'what was said will settle it is on the request');
  assert.ok(!hasClass('settled')(block));
  const items = all(block, hasClass('plan-item'));
  assert.deepEqual(items.map((li) => textOf(all(li, hasClass('plan-mark'))[0])), ['✔', '✔', '?', '?']);
  assert.match(textOf(items[0]), /The step changed\./);
  assert.match(textOf(items[1]), /Before the change: v2 new version: median from all rows r_demo_v2/);
  // a run of this version reached the step (r_demo_v1), but it was called another way: it is not the run asked for
  assert.deepEqual(open.bundle.requests[request.id].observedIn, ['r_demo_v1']);
  assert.match(textOf(items[2]), /no run of this version was called the same way/);
  assert.match(textOf(items[3]), /Rows held out for testing never change what is fitted\.: not run since the code changed/);
  assert.match(textOf(block), /2 of 4 still open\./);
  // so the request does not read as ready to accept, though a run of this version reached the step
  assert.match(textOf(row), /a run of this version has observed it\. Not everything you said will settle this request is there yet\./);
  assert.doesNotMatch(textOf(row), /then accept or ask again/);

  const acts = buttons(row);
  // the one thing to do next is the run: nothing else is put forward
  assert.deepEqual(acts.filter((b) => b.primary).map((b) => b.text), ['Record it…']);
  named(acts, 'Record it…').click();
  assert.deepEqual(calls.pop(), ['recordLike', 'r_demo_v2', 'v2 new version: median from all rows']);
  named(buttons(block), 'Run…').click();
  assert.deepEqual(calls.pop(), ['runRule', open.ids.rule, 'Rows held out for testing never change what is fitted.']);
  // the run that reached the step can be looked at, and the request can still be accepted: the person decides
  assert.ok(named(acts, 'Show the run that reached it').quiet);
  named(acts, 'Show the run that reached it').click();
  assert.deepEqual(calls.pop(), ['setRun', 'r_demo_v1', true], 'by itself: two runs side by side give way to it');
  assert.ok(named(acts, 'Accept').quiet);
  assert.equal(named(acts, 'Accept and keep as a check'), undefined, 'no run of the pair was shown: nothing to keep');
  assert.equal(named(acts, 'Say what will settle it…'), undefined, 'it is said already');
});

test('with all of it there, the request says so and leaves accepting to the person', (t) => {
  withDocument(t);
  let { ins, calls, request } = inspector(done);
  let row = ins.requestRow(request, true);
  const block = all(row, hasClass('rq-plan'))[0];
  assert.ok(hasClass('settled')(block));
  const items = all(block, hasClass('plan-item'));
  assert.deepEqual(items.map((li) => textOf(all(li, hasClass('plan-mark'))[0])), ['✔', '✔', '✔', '✔']);
  assert.match(textOf(items[2]), /After the change, called the same way: r_demo_after/);
  assert.match(textOf(items[3]), /: holds/);
  assert.match(textOf(block), /All of it is there\. Look at it, then accept or ask again\./);
  assert.match(textOf(row), /a run of this version has observed it\. Look at what it recorded, then accept or ask again\./);
  assert.deepEqual(buttons(block).map((b) => b.text), ['Change…'], 'nothing is left to run');
  let acts = buttons(row);
  assert.deepEqual(acts.filter((b) => b.primary).map((b) => b.text), ['Accept and keep as a check']);
  named(acts, 'Accept and keep as a check').click();
  assert.deepEqual(calls.pop(), ['acceptRequest', request.id, true, 'r_demo_after']);

  // the same request with its rule not holding: keeping a check is still possible, and is not put forward
  ({ ins, calls, request } = inspector(done, (st) => {
    const rule = st.plan.items.find((i) => i.kind === 'rule');
    Object.assign(rule, { ok: false, state: 'fail' });
    Object.assign(st.plan, { settled: false, open: 1 });
  }));
  row = ins.requestRow(request, true);
  const failing = all(row, hasClass('plan-item'))[3];
  assert.equal(textOf(all(failing, hasClass('plan-mark'))[0]), '✘');
  assert.ok(hasClass('bad')(failing));
  assert.match(textOf(all(row, hasClass('rq-plan'))[0]), /1 of 4 still open\./);
  acts = buttons(row);
  const keep = named(acts, 'Accept and keep as a check');
  assert.ok(keep.quiet && !keep.primary);
  assert.match(keep.title, /Not everything you said would settle this is there yet\./);
});

test('a run that read other data is not the run that was asked for, and the request names what was not the same', (t) => {
  withDocument(t);
  const { ins, calls, request } = inspector(done, (st) => {
    const after = st.plan.items.find((i) => i.kind === 'after');
    Object.assign(after, { ok: false, state: 'other-input', differs: [{ kind: 'input', name: 'data' }, { kind: 'file', name: 'data/measurements.csv' }] });
    Object.assign(st.plan, { settled: false, open: 1 });
  });
  const row = ins.requestRow(request, true);
  const item = all(row, hasClass('plan-item'))[2];
  assert.equal(textOf(all(item, hasClass('plan-mark'))[0]), '✘');
  assert.match(textOf(item), /did not read the same data as the run from before\. r_demo_after/);
  assert.equal(textOf(all(item, hasClass('plan-differs'))[0]), 'Not the same: data, data/measurements.csv');
  // the run can be made again, with the data as it was
  named(buttons(item), 'Record it…').click();
  assert.deepEqual(calls.pop(), ['recordLike', 'r_demo_v2', 'v2 new version: median from all rows']);
  assert.match(textOf(all(row, hasClass('rq-plan'))[0]), /1 of 4 still open\./);
});

test('what a recording would not mend is not offered to be recorded, and each such state says what it is', (t) => {
  withDocument(t);
  const shown = (change) => {
    const { ins, request, calls } = inspector(done, (st, s, b) => {
      Object.assign(st.plan, { settled: false, open: 1 });
      change(st.plan.items, st.plan, b);
    });
    const row = ins.requestRow(request, true);
    const items = all(row, hasClass('plan-item'));
    return { row, items, calls, record: (i) => named(buttons(items[i]), 'Record it…') };
  };
  // handed in from a file: not a run that was seen to be made here. The run to make is offered.
  let v = shown((items) => Object.assign(items[2], { ok: false, state: 'imported', run: 'claim' }));
  assert.equal(textOf(all(v.items[2], hasClass('plan-mark'))[0]), '✘');
  assert.match(textOf(v.items[2]), /came in from a file and was not recorded here, so it does not show that this code ran\. claim/);
  v.record(2).click();
  assert.equal(v.calls.pop()[0], 'recordLike');
  // it did not trace the file of the step: it says nothing, and one that does can be made
  v = shown((items) => Object.assign(items[2], { ok: false, state: 'untraced', run: 'part' }));
  assert.equal(textOf(all(v.items[2], hasClass('plan-mark'))[0]), '?');
  assert.match(textOf(v.items[2]), /did not trace the file of this step/);
  assert.ok(v.record(2));
  // the source does not analyse: a recording mends nothing
  v = shown((items) => Object.assign(items[2], { ok: false, state: 'analysis-failed', run: undefined }));
  assert.match(textOf(v.items[2]), /the source as it is cannot be analysed/);
  assert.equal(v.record(2), undefined);
  // the run from before is there and cannot be used: why is said, and nothing is made like it
  v = shown((items, plan) => {
    Object.assign(items[1], { ok: false, state: 'unfit', reason: 'run `r_demo_v2` failed: it does not show what the step did before the change' });
    Object.assign(items[2], { ok: false, state: 'no-before', run: undefined });
    plan.open = 2;
  });
  assert.match(textOf(v.items[1]), /The run from before the change, r_demo_v2, can no longer be used\.run `r_demo_v2` failed/);
  assert.equal(v.record(2), undefined);
  assert.equal(named(buttons(v.row), 'Record the run after the change…'), undefined);
  // read off another graph than the one shown: said above the list
  v = shown((items, plan) => { plan.of = { entry: 'run_analysis.py::main', graphVersion: 'g_now' }; });
  assert.equal(textOf(all(v.row, hasClass('plan-of'))[0]), 'As it stands on the current graph of run_analysis.py::main.');
  assert.equal(all(shown(() => {}).row, hasClass('plan-of')).length, 0);
});

test('only a run a change can be set against is offered, and what was named and is gone is said', (t) => {
  withDocument(t);
  const options = (sec) => all(all(sec, (el) => el.tag === 'select')[0], (el) => el.tag === 'option').map((o) => o.value);
  const other = done.bundle.snapshot.nodes.find((n) => n.label === 'impute_missing');
  // a run that does not say what the entry was called with cannot be made again
  let { ins, bundle } = inspector(done, (st, s, b) => { b.runs.find((r) => r.runId === 'r_demo_after').replayable = false; });
  assert.ok(options(ins.stepRequests(other.id, [])).indexOf('r_demo_after') < 0);
  // nor one of other text than the graph shown is read from, though the graph is the same
  ({ ins, bundle } = inspector(done, (st, s, b) => { b.runs.find((r) => r.runId === 'r_demo_after').codeVersion = { contentDigest: 'sha256:other' }; }));
  assert.ok(options(ins.stepRequests(other.id, [])).indexOf('r_demo_after') < 0);
  assert.ok(options(inspector(done).ins.stepRequests(other.id, [])).indexOf('r_demo_after') > 0);
  // a rule the plan names that is not in the store any more: saving leaves it out, and says so first
  const edit = inspector(done, (st, s, b) => { b.rules = []; });
  edit.state.drafts['plan.edit:' + edit.request.id] = true;
  const row = edit.ins.requestRow(edit.request, true);
  assert.equal(textOf(all(row, hasClass('plan-left'))[0]), 'No longer in the store, and left out when you save: ' + done.ids.rule);
  named(buttons(row), 'Save').click();
  assert.deepEqual(edit.calls.pop(), ['planRequest', edit.request.id, { before: 'r_demo_v2', rules: [], checks: [] }]);
});

test('a request without a plan reads as before, and offers to say what will settle it', (t) => {
  withDocument(t);
  const { ins, state, calls, request } = inspector(done, (st) => { delete st.plan; });
  let row = ins.requestRow(request, true);
  assert.equal(all(row, hasClass('rq-plan')).length, 0);
  let acts = buttons(row);
  assert.deepEqual(acts.filter((b) => b.primary).map((b) => b.text), ['Accept and keep as a check']);
  named(acts, 'Say what will settle it…').click();
  assert.equal(state.drafts['plan.edit:' + request.id], true);

  // the form offers the runs of the graph the request was asked on, and starts as a new request's
  // would: the run its change is already set against, every rule, no check of this very step
  row = ins.requestRow(request, true);
  const form = all(row, hasClass('plan-new'))[0];
  assert.ok(form.open);
  const select = all(form, (el) => el.tag === 'select')[0];
  assert.deepEqual(all(select, (el) => el.tag === 'option').map((o) => o.value), ['', 'r_demo_v2_heldout', 'r_demo_v2']);
  assert.equal(select.value, 'r_demo_v2');
  const boxes = all(form, (el) => el.tag === 'input');
  assert.deepEqual(boxes.map((b) => !!b.checked), [true, false]);
  assert.match(textOf(all(form, (el) => el.tag === 'summary')[0]), /What will settle it: run r_demo_v2, 1 rule\(s\)$/);
  // the person names the other run and the check as well
  select.value = 'r_demo_v2_heldout';
  select.listeners.change();
  boxes[1].checked = true;
  boxes[1].listeners.change();
  assert.match(textOf(all(form, (el) => el.tag === 'summary')[0]), /What will settle it: run r_demo_v2_heldout, 1 rule\(s\), 1 check\(s\)$/);
  named(buttons(row), 'Save').click();
  assert.deepEqual(calls.pop(), ['planRequest', request.id, { before: 'r_demo_v2_heldout', rules: [done.ids.rule], checks: [state.bundle.checks[0].id] }]);
  assert.deepEqual(Object.keys(state.drafts), [], 'what was chosen is forgotten once it is said');

  // Cancel says nothing and closes the form
  named(buttons(ins.requestRow(request, true)), 'Say what will settle it…').click();
  named(buttons(ins.requestRow(request, true)), 'Cancel').click();
  assert.equal(calls.length, 0);
  assert.deepEqual(Object.keys(state.drafts), []);

  // a request that has a plan: "Change…" opens the form on what was said, not on what would be proposed
  const planned = inspector(done);
  named(buttons(planned.ins.requestRow(planned.request, true)), 'Change…').click();
  const again = planned.ins.requestRow(planned.request, true);
  assert.equal(all(again, hasClass('plan-items')).length, 0, 'the form stands in for the list while it is open');
  assert.equal(all(again, (el) => el.tag === 'select')[0].value, 'r_demo_v2');
  assert.deepEqual(all(again, (el) => el.tag === 'input').map((b) => !!b.checked), [true, false]);
  // with nothing named the plan is taken away
  const sel = all(again, (el) => el.tag === 'select')[0];
  sel.value = '';
  sel.listeners.change();
  const box = all(again, (el) => el.tag === 'input')[0];
  box.checked = false;
  box.listeners.change();
  named(buttons(again), 'Save').click();
  assert.deepEqual(planned.calls.pop(), ['planRequest', planned.request.id, { before: null, rules: [], checks: [] }]);
});

test('a new request is asked with what will settle it: the newest run, every rule, the checks of other steps', (t) => {
  withDocument(t);
  const { ins, state, calls, bundle } = inspector(done);
  // a step that is not the one the demo's check is on
  const other = bundle.snapshot.nodes.find((n) => n.label === 'impute_missing');
  const ask = (id, change) => {
    const sec = ins.stepRequests(id, []);
    const text = all(sec, (el) => el.tag === 'textarea')[0];
    text.value = 'Use the training rows only.';
    if (change) change(sec);
    named(buttons(sec), 'Only ask').click();
    return calls.pop();
  };
  let sent = ask(other.id);
  assert.deepEqual(sent, ['addRequest', { target: 'node:' + other.id, content: 'Use the training rows only.', hand: false,
    // r_demo_after is the newest run of this version; the runs made for a rule or a check are not offered
    plan: { before: 'r_demo_after', rules: [done.ids.rule], checks: [bundle.checks[0].id] } }]);
  // a check on the very step holds what it did before, which is what is asked to change
  sent = ask(done.ids.median);
  assert.deepEqual(sent[1].plan, { before: 'r_demo_after', rules: [done.ids.rule], checks: [] });
  // the person may name nothing
  sent = ask(other.id, (sec) => {
    const select = all(sec, (el) => el.tag === 'select')[0];
    assert.deepEqual(all(select, (el) => el.tag === 'option').map((o) => o.value), ['', 'r_demo_after', 'r_demo_v1']);
    select.value = '';
    select.listeners.change();
    for (const box of all(sec, (el) => el.tag === 'input')) {
      box.checked = false;
      box.listeners.change();
    }
    assert.match(textOf(all(sec, hasClass('plan-new'))[0]), /What will settle it: nothing said/);
  });
  assert.deepEqual(sent[1].plan, { before: null, rules: [], checks: [] });
  assert.deepEqual(Object.keys(state.drafts), []);
  // without words nothing is asked
  const sec = ins.stepRequests(other.id, []);
  named(buttons(sec), 'Only ask').click();
  assert.equal(calls.length, 0);
  // a store with no run, rule or check has nothing to name: the form is not there
  const bare = inspector(done, (st, s, b) => { b.runs = []; b.rules = []; b.checks = []; });
  assert.equal(all(bare.ins.stepRequests(other.id, []), hasClass('plan-new')).length, 0);
});

function panel(refuse) {
  const calls = [];
  const errors = [];
  const handed = [];
  const p = Object.assign(Object.create(FlowPanel.prototype), {
    host: { userName: async () => 'fixture' },
    entry: 'job.py', root: 'proj',
    bundle: { isCurrent: true, graphVersion: 'g1', reviews: [] },
    post(msg) {
      if (msg.type === 'error') errors.push(msg.message);
    },
    async load() { calls.push('load'); },
    async handRequest(id) { handed.push(id); },
    async cli(args, payload) {
      calls.push([args.join(' '), payload]);
      if (args[1] === 'add') return { request: { id: 'rv_new' } };
      if (args[1] === 'plan' && refuse) throw new Error(refuse);
      return {};
    },
  });
  return { p, calls, errors, handed };
}

test('the host says the plan with the request, as the person, before anybody is handed the task', async () => {
  let { p, calls, errors, handed } = panel();
  await p.onMessage({ type: 'addRequest', target: 'node:n1', content: 'Do it.', hand: true, plan: { before: 'r_before', rules: ['rl_a', 'rl_b'], checks: ['ck_c'] } });
  assert.deepEqual(calls, [
    ['request add --entry job.py', { target: 'node:n1', content: 'Do it.', human: true, by: 'fixture' }],
    ['request plan rv_new', { before: 'r_before', rules: 'rl_a,rl_b', checks: 'ck_c', human: true, by: 'fixture' }],
    'load',
  ]);
  assert.deepEqual(handed, ['rv_new']);
  assert.deepEqual(errors, []);

  // nothing named: no plan is written
  ({ p, calls, handed } = panel());
  await p.onMessage({ type: 'addRequest', target: 'node:n1', content: 'Do it.', hand: false, plan: { before: null, rules: [], checks: [] } });
  assert.deepEqual(calls.map((c) => (typeof c === 'string' ? c : c[0])), ['request add --entry job.py', 'load']);
  assert.deepEqual(handed, []);

  // the store refuses the plan: the request is kept and shown, the person is told, nobody is handed it
  ({ p, calls, errors, handed } = panel('that run failed'));
  await p.onMessage({ type: 'addRequest', target: 'node:n1', content: 'Do it.', hand: true, plan: { before: 'r_bad', rules: [], checks: [] } });
  assert.deepEqual(calls.map((c) => (typeof c === 'string' ? c : c[0])), ['request add --entry job.py', 'request plan rv_new', 'load']);
  assert.deepEqual(errors, ['that run failed']);
  assert.deepEqual(handed, []);

  // said later of a request that is there; with nothing named the plan is taken away
  ({ p, calls } = panel());
  await p.onMessage({ type: 'planRequest', id: 'rv_old', plan: { before: null, rules: [], checks: [] } });
  assert.deepEqual(calls, [['request plan rv_old', { before: null, rules: '', checks: '', human: true, by: 'fixture' }], 'load']);
});

test('the run after the change is typed into a terminal only after a yes, and names the run it is called like', async () => {
  const { p } = panel();
  p.host = { extensionPath: REPO, python: async () => ({ command: 'no-such-python-here', args: [] }), storeDir: () => 'the store', userName: async () => 'fixture' };
  ui.answer = undefined;   // the dialog is dismissed
  await p.onMessage({ type: 'recordLike', run: 'r_before', label: 'as it was' });
  assert.equal(ui.dialogs.length, 1);
  assert.equal(ui.dialogs[0].text, 'Record the run after the change?');
  assert.ok(ui.dialogs[0].modal);
  assert.deepEqual(ui.dialogs[0].buttons, ['Run']);
  assert.match(ui.dialogs[0].detail, /Called as "as it was" \(r_before\) was\./);
  assert.match(ui.dialogs[0].detail, /EXECUTES your code/);
  assert.match(ui.dialogs[0].detail, /what the earlier run wrote may be overwritten/);
  assert.deepEqual(ui.typed, [], 'nothing runs without a yes');

  ui.answer = 'Run';
  await p.onMessage({ type: 'recordLike', run: 'r_before', label: '' });
  assert.match(ui.dialogs[1].detail, /Called as run r_before was\./);
  assert.equal(ui.typed.length, 1);
  assert.equal(ui.typed[0].cwd, 'proj');
  const job = await record.buildLike(p.host, 'proj', 'r_before');
  assert.equal(ui.typed[0].line, job.command);
  assert.deepEqual(job.argv.slice(1), ['--root', 'proj', '--store', 'the store', '--like', 'r_before']);
  assert.match(job.argv[0], /flowreview_record\.py$/);
  assert.ok(ui.dialogs[1].detail.includes(job.command), 'the person is shown the line that is typed');
});

test('an assistant is told how to make the run and which checks to run: those the person named', () => {
  const ctx = { root: 'proj', store: 'store', entry: 'one.py', base: 'query', request: 'req', author: 'ai:test', record: 'record', brief: 'the brief', rules: [] };
  const task = (plans) => assistant.taskText('change', Object.assign({}, ctx, { plans }));
  let text = task({ req: { beforeRun: 'r_before', rules: ['rl_a'], checks: ['ck_a', 'ck_b'] } });
  assert.deepEqual(text.match(/--like [\w-]+/g), ['--like r_before']);
  assert.deepEqual(text.match(/--check [\w-]+/g), ['--check ck_a', '--check ck_b']);
  // several requests in one task: each run and each check once
  text = task({ a: { beforeRun: 'r_before', checks: ['ck_a'] }, b: { beforeRun: 'r_before', checks: ['ck_a', 'ck_c'] }, c: { beforeRun: 'r_other', checks: [] }, d: null });
  assert.deepEqual(text.match(/--like [\w-]+/g), ['--like r_before', '--like r_other']);
  assert.deepEqual(text.match(/--check [\w-]+/g), ['--check ck_a', '--check ck_c']);
  // nothing said: nothing of it in the task, and the assistant is never told to accept
  text = task({});
  assert.doesNotMatch(text, /--like|--check/);
  assert.match(text, /Never pass `--human`, and do not accept or close the request/);
  // the brief of the demo's request carries the plan and the run to make
  assert.match(open.brief, /## What the person said will settle this request/);
  assert.match(open.brief, /\[ \] A run after the change, called as `r_demo_v2` was: not recorded yet\./);
  assert.match(open.brief, /flowreview_record\.py --like r_demo_v2/);
  assert.match(done.brief, /All of it is there\./);
});

test('every word of the plan has its Chinese', () => {
  const src = fs.readFileSync(path.join(REPO, 'media', 'details.js'), 'utf8');
  const from = src.indexOf('    dropDrafts(prefix)');
  const to = src.indexOf('    filesBlock(disk)');
  assert.ok(from > 0 && to > from);
  const words = new Set();
  const re = /'((?:[^'\\\n]|\\.)*)'/g;
  let m;
  while ((m = re.exec(src.slice(from, to)))) {
    const s = m[1].replace(/\\'/g, "'");
    if (/[A-Z].*[a-z]{3}/.test(s) && /[ .:…]/.test(s)) words.add(s);
  }
  assert.ok(words.size > 25, 'the sentences of the plan were found: ' + words.size);
  const { ZH } = require('../../media/i18n.js');
  assert.deepEqual([...words].filter((s) => !Object.prototype.hasOwnProperty.call(ZH, s)), []);
});
