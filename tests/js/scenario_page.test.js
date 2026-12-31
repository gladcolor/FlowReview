'use strict';
// Scenarios in the page itself: media/main.js and media/details.js as the extension loads
// them, on a stand-in page (page_stub.js). scenario.test.js draws the side panel from a state
// it writes by hand; what is tested here is what only main.js does: when the side panel is
// drawn again, what a press of a button on screen posts to the host, and what the reader is
// left looking at. And, of the host, which files of the store the canvas follows.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const Module = require('module');

const REPO = path.join(__dirname, '..', '..');
const done = JSON.parse(fs.readFileSync(path.join(REPO, 'tools', 'preview-data', 'demo-loop.json'), 'utf8'));
const RUN = 'r_demo_after';
const MEDIAN = done.ids.median;
const OVERLAY = done.overlays[RUN];
// another step this run reached
const OTHER = done.bundle.snapshot.nodes.find((n) => n.kind === 'step' && n.id !== MEDIAN && OVERLAY.nodes[n.id] && OVERLAY.nodes[n.id].state === 'observed' && OVERLAY.nodes[n.id].count !== 0);

const page = require('./page_stub').open();
const state = page.state;
const actions = page.actions;

const runRow = () => page.insp().querySelectorAll('li.run').find((li) => li.getAttribute('data-run') === RUN);
const form = () => page.insp().querySelector('.sc-new');
const picks = () => form().querySelectorAll('.sc-pick').map((p) => p.textContent);
const act = (root, name) => root.querySelectorAll('[data-act]').find((el) => el.getAttribute('data-act') === name);
const byText = (root, text) => root.querySelectorAll('button').find((b) => b.textContent === text);
const added = () => page.posted.filter((m) => m.type === 'addScenario');
const overlayArrives = () => page.send({ type: 'overlay', overlay: OVERLAY });

/** The demo after a change went round, no scenario kept yet; the Runs tab open, the run on the graph, its keep form open. */
function formOpen() {
  const bundle = JSON.parse(JSON.stringify(done.bundle));
  bundle.scenarios = [];
  page.show(bundle);
  actions.setTab('runs');
  assert.ok(byText(runRow(), 'Show on graph').click());
  overlayArrives();
  assert.ok(act(runRow(), 'sc-keep').click(), '"Keep as a scenario…" is pressed');
  assert.ok(form(), 'the form is open under the run');
  page.posted.length = 0;
}

test('a step pinned while the keep form is open is listed in it, one un-pinned is taken out, and "Keep" sends what is listed', () => {
  formOpen();
  assert.deepEqual(picks(), [], 'nothing is selected or pinned yet');
  // the pin on a card: canvas.js calls onPin, which main.js wires to togglePin
  let before = page.renders();
  actions.togglePin(MEDIAN);
  assert.ok(page.renders() > before, 'the side panel is drawn again');
  assert.deepEqual(picks(), ['column_median'], 'the form on screen offers the pinned step');
  // the same when the host asks for the pin
  page.send({ type: 'pin', nodeId: OTHER.id, on: true });
  assert.deepEqual(picks(), ['column_median', OTHER.label]);
  // un-pinned: it is no longer offered
  actions.togglePin(MEDIAN);
  assert.deepEqual(picks(), [OTHER.label]);
  assert.ok(act(form(), 'sc-add').click());
  assert.deepEqual(added().map((m) => m.reach), [[OTHER.id]]);

  // all pins taken off at once (the values panel's own button)
  formOpen();
  actions.togglePin(MEDIAN);
  assert.deepEqual(picks(), ['column_median']);
  actions.unpinAll();
  assert.deepEqual(picks(), []);
  assert.deepEqual(page.errors(), []);
});

test('"Keep" sends only steps that are selected or pinned at the moment it is pressed', () => {
  formOpen();
  actions.togglePin(MEDIAN);
  actions.togglePin(OTHER.id);
  assert.deepEqual(picks(), ['column_median', OTHER.label]);
  // a pin taken off without the side panel being drawn again (as it was before pins were followed):
  // the form on screen still lists the step, and the press does not send it
  state.pins.delete(MEDIAN);
  assert.deepEqual(picks(), ['column_median', OTHER.label], 'the form on screen is the one drawn before');
  assert.ok(act(form(), 'sc-add').click());
  assert.deepEqual(added().map((m) => m.reach), [[OTHER.id]]);
});

test('with no keep form open, a pin does not draw the side panel again', () => {
  const bundle = JSON.parse(JSON.stringify(done.bundle));
  bundle.scenarios = [];
  page.show(bundle);
  actions.setTab('runs');
  const before = page.renders();
  actions.togglePin(MEDIAN);
  actions.togglePin(MEDIAN);
  actions.unpinAll();
  assert.equal(page.renders(), before, 'what the reader typed or scrolled to in the side panel stays as it is');
});

test('while two runs are compared, the form\'s own "Show on graph" closes the comparison, and the steps are then offered', () => {
  formOpen();
  actions.select(MEDIAN, { key: null });
  actions.setTab('runs');
  assert.deepEqual(picks(), ['column_median']);
  // the host's answer to "Compare": the comparison takes the graph
  const comparison = { a: { runId: 'r_demo_v1' }, b: { runId: RUN }, inconsistencies: [], nodes: [], earliestDifference: null, scope: '' };
  page.send({ type: 'comparison', comparison });
  assert.ok(state.comparison, 'two runs are compared');
  assert.deepEqual(picks(), [], 'what one run reached is not shown while two are compared');
  assert.match(form().textContent, /Show this run on the graph/);
  page.posted.length = 0;
  assert.ok(byText(form(), 'Show on graph').click());
  assert.equal(state.comparison, null, 'the comparison gave way');
  assert.deepEqual(page.posted.map((m) => [m.type, m.runId]), [['overlay', RUN]], 'the run is asked for');
  overlayArrives();
  assert.deepEqual(picks(), ['column_median'], 'the selected step is offered');
  assert.deepEqual(page.errors(), []);
});

test('"Keep" closes the form at once: a second press sends nothing', () => {
  formOpen();
  actions.select(MEDIAN, { key: null });
  actions.setTab('runs');
  page.posted.length = 0;
  const keep = act(form(), 'sc-add');
  assert.ok(keep.click(), 'the first press');
  assert.equal(added().length, 1);
  assert.ok(!form(), 'the form is gone before the host has answered');
  assert.ok(!keep.onScreen, 'the button is no longer in the page');
  // the host says it is busy; nothing of that brings the form back
  page.send({ type: 'busy', on: true, text: 'keeping the scenario' });
  assert.ok(!form());
  assert.equal(keep.click(), false, 'a second press does not reach it');
  // and a press that was already under way when the form went (the same handler, called again) sends nothing
  for (const fn of keep.listeners.click) fn({ type: 'click', target: keep });
  assert.equal(added().length, 1, JSON.stringify(added()));
  assert.deepEqual(added()[0], { type: 'addScenario', run: RUN, title: 'after the change, called as v2 was', reach: [MEDIAN] });
  page.send({ type: 'busy', on: false });
});

test('a scenario kept or removed from a terminal shows on the canvas: scenarios.json is followed as rules.json is', async (t) => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'flowreview-watch-'));
  const stub = require('./vscode_stub').create({ workspaceFolder: base, extensionPath: REPO, settings: {} });
  const load = Module._load;
  Module._load = function (request, parent, isMain) {
    return request === 'vscode' ? stub.vscode : load.call(this, request, parent, isMain);
  };
  t.after(() => {
    Module._load = load;
    stub.stop();
    fs.rmSync(base, { recursive: true, force: true });
  });
  const pkg = JSON.parse(fs.readFileSync(path.join(REPO, 'package.json'), 'utf8'));
  const api = await stub.vscode.extensions.getExtension(pkg.publisher + '.' + pkg.name).activate();
  const globs = stub.watchers.map((w) => w.glob);
  assert.ok(globs.indexOf('**/rules.json') >= 0, globs.join(' '));
  assert.ok(globs.indexOf('**/scenarios.json') >= 0, 'watched at activation: ' + globs.join(' '));

  // a canvas is open on a flow of that store: a change of the file makes it read the flow again
  const store = path.join(base, '.flowreview');
  const loads = [];
  const fakePanel = { host: { storeDirResolved: () => store }, root: base, load: (opts) => loads.push(opts) };
  api.FlowPanel.panels.set('a test panel', fakePanel);
  t.after(() => api.FlowPanel.panels.delete('a test panel'));
  const watcher = stub.watchers.find((w) => w.glob === '**/scenarios.json');
  watcher.change.fire(stub.vscode.Uri.file(path.join(store, 'scenarios.json')));
  await new Promise((r) => setTimeout(r, 900));
  assert.deepEqual(loads, [{ quiet: true }], 'the canvas of that store is given the flow again');
  // and when the file is made (the first scenario kept from a terminal)
  watcher.create.fire(stub.vscode.Uri.file(path.join(store, 'scenarios.json')));
  await new Promise((r) => setTimeout(r, 900));
  assert.equal(loads.length, 2);
  // a store elsewhere is not this canvas's
  watcher.change.fire(stub.vscode.Uri.file(path.join(base, 'other', '.flowreview', 'scenarios.json')));
  await new Promise((r) => setTimeout(r, 900));
  assert.equal(loads.length, 2);
});
