'use strict';
// What the fixes after the fourth review must keep doing, beside the review's own
// counterexamples (review4.test.js): a check is kept only of a run that was shown,
// and a sign on a card says "holds" only for a result of the code as it is.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const Module = require('module');

require('../../media/i18n.js');
const { Model } = require('../../media/view.js');
require('../../media/details.js');
require('../../media/canvas.js');
const FR = globalThis.FR;

const original = Module._load;
let FlowPanel;
try {
  Module._load = function (name, ...args) {
    return name === 'vscode' ? {} : original.call(this, name, ...args);
  };
  ({ FlowPanel } = require('../../src/panel'));
} finally {
  Module._load = original;
}

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');
const loop = JSON.parse(fs.readFileSync(path.join(DATA, 'demo-loop.json'), 'utf8'));

test('only a result of the code as it is draws the sign of holding or of not holding', () => {
  const states = ['pass', 'fail', 'error', 'stale', 'not-run', 'not-reached', 'not-comparable'];
  assert.deepEqual(states.map(FR.checkGlyph), ['✔', '✘', '✘', '?', '?', '?', '?']);
  assert.deepEqual(states.map(FR.ruleGlyph), ['≡', '≢', '≢', '?', '?', '?', '?']);
  const marks = (d) => FR.Canvas.prototype._marks({}, d);
  assert.match(marks({ check: 'pass', rule: 'pass' }), /✔.*≡/);
  assert.match(marks({ check: 'fail', rule: 'error' }), /✘.*≢/);
  for (const s of ['stale', 'not-run', 'not-reached', 'not-comparable']) assert.doesNotMatch(marks({ check: s, rule: s }), /[✔≡✘≢]/, s);
});

function panel(observedIn, observedFailed) {
  const writes = [];
  const errors = [];
  const p = Object.assign(Object.create(FlowPanel.prototype), {
    host: { userName: async () => 'fixture' },
    bundle: { reviews: [{ id: 'req', entry: 'job.py', content: 'Do it.', target: { type: 'node', id: 'step' } }] },
    post(msg) {
      if (msg.type === 'error') errors.push(msg.message);
    },
    async load() {},
    async cli(args, payload) {
      if (args[0] === 'request') return { requests: [{ id: 'req', observedIn, observedFailed: observedFailed || [] }] };
      writes.push([args[0], args[1], payload.run || payload.status]);
    },
  });
  return { p, writes, errors };
}

test('a check is kept of the run that was shown, and of no other', async () => {
  // the run the canvas showed: kept, and the request is closed
  let { p, writes, errors } = panel(['earlier', 'shown']);
  await p.onMessage({ type: 'acceptRequest', id: 'req', check: true, run: 'shown' });
  assert.deepEqual(writes, [['check', 'add', 'shown'], ['review', 'update', 'resolved']]);
  assert.deepEqual(errors, []);
  // a run that is not one that reached the step: nothing is written, and the person is told
  ({ p, writes, errors } = panel(['earlier']));
  await p.onMessage({ type: 'acceptRequest', id: 'req', check: true, run: 'gone' });
  assert.deepEqual(writes, []);
  assert.match(errors[0], /no longer a run of this version/);
  // a run that reached it and failed is not kept either
  ({ p, writes, errors } = panel(['bad'], ['bad']));
  await p.onMessage({ type: 'acceptRequest', id: 'req', check: true, run: 'bad' });
  assert.deepEqual(writes, []);
  // no run named: none is picked for them
  ({ p, writes, errors } = panel(['earlier', 'unseen']));
  await p.onMessage({ type: 'acceptRequest', id: 'req', check: true, run: null });
  assert.deepEqual(writes, []);
  assert.match(errors[0], /Look at what a run recorded/);
  // accepting without a check needs no run
  ({ p, writes, errors } = panel(['earlier']));
  await p.onMessage({ type: 'acceptRequest', id: 'req', check: false });
  assert.deepEqual(writes, [['review', 'update', 'resolved']]);
});

// just enough of a document for the side panel to build a row in
function fakeDocument() {
  const el = () => ({
    children: [], listeners: {},
    setAttribute(k, v) { this[k] = v; },
    addEventListener(k, fn) { this.listeners[k] = fn; },
    appendChild(child) { this.children.push(child); },
  });
  return { createTextNode: (text) => ({ textContent: text }), createElement: el };
}

function buttons(el, out) {
  out = out || [];
  for (const kid of el.children || []) {
    if (kid.listeners && kid.listeners.click && kid.className && /\bbtn\b/.test(kid.className)) {
      out.push({ text: kid.children.map((c) => c.textContent || '').join(''), click: kid.listeners.click, title: kid.title });
    }
    buttons(kid, out);
  }
  return out;
}

test('the request offers to keep a check only of a run whose values are on the screen', (t) => {
  const old = globalThis.document;
  t.after(() => { globalThis.document = old; });
  globalThis.document = fakeDocument();
  const mine = loop.bundle.reviews.find((r) => r.kind === 'request' && r.author.startsWith('human:'));
  const calls = [];
  const actions = {
    acceptRequest: (id, check, run) => calls.push(['accept', check, run]),
    setRun: (run) => calls.push(['setRun', run]),
    compare() {}, select() {}, recordRun() {}, handRequest() {}, updateReview() {}, copy() {}, showSince() {},
  };
  const row = (change) => {
    const bundle = JSON.parse(JSON.stringify(loop.bundle));
    const state = { drafts: {}, bundle, model: new Model(bundle), overlay: null, comparison: null };
    change(bundle.requests[mine.id], state);
    return buttons(new FR.Inspector(null, { state, actions }).requestRow(mine, true));
  };
  const named = (list, text) => list.find((b) => b.text === text);

  // 1. the request lists what the run after the change recorded: that run is the one kept
  let acts = row(() => {});
  named(acts, 'Accept and keep as a check').click();
  assert.deepEqual(calls.pop(), ['accept', true, 'r_demo_after']);
  assert.equal(named(acts, 'Show the run that reached it'), undefined);

  // 2. no run from before is on record, so no values are listed here: nothing can be kept unseen.
  // The way on is to put the latest run that reached the step on the graph
  const blind = (st) => { st.effect = { missing: 'before' }; };
  acts = row(blind);
  assert.equal(named(acts, 'Accept and keep as a check'), undefined);
  named(acts, 'Show the run that reached it').click();
  const latest = loop.bundle.requests[mine.id].observedIn.slice(-1)[0];
  assert.deepEqual(calls.pop(), ['setRun', latest]);
  assert.ok(named(acts, 'Accept'), 'accepting without a check stays possible');

  // 3. with that run on the graph its values for the step are in the step\'s panel: it can be kept
  acts = row((st, state) => { blind(st); state.overlay = { applies: true, runId: latest, nodes: {} }; });
  named(acts, 'Accept and keep as a check').click();
  assert.deepEqual(calls.pop(), ['accept', true, latest]);

  // 4. a run on the graph that did not reach the step, or two runs side by side, show nothing to keep
  acts = row((st, state) => { blind(st); state.overlay = { applies: true, runId: 'r_demo_v2', nodes: {} }; });
  assert.equal(named(acts, 'Accept and keep as a check'), undefined);
  acts = row((st, state) => { blind(st); state.overlay = { applies: true, runId: latest, nodes: {} }; state.comparison = {}; });
  assert.equal(named(acts, 'Accept and keep as a check'), undefined);
});
