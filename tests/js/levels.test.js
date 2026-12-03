'use strict';
// Levels: what is open by itself, by level and by hand; one part shown as a
// graph of its own; stages standing for their steps in the edges.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView, allToggles, BUDGET } = require('../../media/view.js');
require('../../media/net.js');
const { graphLayout } = require('../../media/graph.js');

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');

function load(name) {
  return JSON.parse(fs.readFileSync(path.join(DATA, name), 'utf8'));
}

function ui(more) {
  return Object.assign({ expanded: new Set(), collapsed: new Set(), level: null, focus: null, trail: [] }, more || {});
}

function cards(view) {
  return Array.from(view.index.values());
}

const demo = load('demo.json');
const hasPlumb = fs.existsSync(path.join(DATA, 'plumb.json'));
const plumb = hasPlumb ? load('plumb.json') : null;

// PLUMB's entry function is 21 statements long. In the example store an
// assistant grouped them into named stages (examples/plumb/store/stages.json);
// without that file the analyzer groups them by paragraph. The tests hold for
// either: they look for stages by what is in them.
function stageWith(kids, model, test) {
  return kids.find((c) => c.kind === 'group' && c.node.children.some((id) => test(model.node(id))));
}

test('a short function is shown whole, calls closed', () => {
  const model = new Model(demo.bundle);
  assert.equal(model.fits(model.snapshot.entry.root), 1);
  const view = buildView(model, ui());
  assert.equal(view.root.children.length, 6);
  assert.ok(view.root.children.every((c) => !c.open));
  assert.equal(view.crumbs, null);
  // a callee that is opened shows as many of its levels as fit: here all of them
  const impute = view.root.children.find((c) => c.node.label === 'impute_missing');
  const open = buildView(model, ui({ expanded: new Set([impute.key]) }));
  const box = open.index.get(impute.key).children[0];
  const loop = box.children.find((c) => c.kind === 'loop');
  assert.equal(loop.open, true, 'a small loop opens with its function');
  assert.ok(box.children.filter((c) => c.node.label === 'fill').every((c) => !c.open), 'calls stay closed until asked for');
});

test('a level opens everything down to that depth, calls included', () => {
  const model = new Model(demo.bundle);
  const one = buildView(model, ui({ level: 1 }));
  assert.ok(allToggles(one).every((v) => !v.open));
  const two = buildView(model, ui({ level: 2 }));
  const sites = two.root.children.filter((c) => c.canToggle);
  assert.ok(sites.length >= 5 && sites.every((c) => c.open), 'level 2 opens the calls of the entry function');
  for (const site of sites) {
    for (const inner of site.children[0].children) {
      if (inner.canToggle) assert.equal(inner.open, false, inner.node.label + ' is at level 2 and stays closed');
    }
  }
  const three = buildView(model, ui({ level: 3 }));
  assert.ok(cards(three).length > cards(two).length);
  // said for one node, it holds whatever the level
  const key = sites[0].key;
  assert.equal(buildView(model, ui({ level: 2, collapsed: new Set([key]) })).index.get(key).open, false);
  assert.equal(buildView(model, ui({ level: 1, expanded: new Set([key]) })).index.get(key).open, true);
});

test('a long function opens as its stages (PLUMB)', (t) => {
  if (!hasPlumb) return t.skip('plumb.json not generated on this machine');
  const model = new Model(plumb.bundle);
  const root = model.snapshot.entry.root;
  assert.equal(model.fits(root), 1);
  const view = buildView(model, ui());
  const kids = view.root.children;
  const stages = kids.filter((c) => c.kind === 'group');
  assert.ok(stages.length >= 3 && kids.length <= 9, 'the 21 statements are read as a handful of stages: ' + kids.map((c) => c.kind));
  assert.ok(kids.some((c) => c.kind === 'loop'));
  assert.ok(kids.every((c) => c.canToggle && !c.open));
  assert.ok(cards(view).length <= BUDGET);
  assert.equal(stages.reduce((n, c) => n + c.steps, 0) + kids.length - stages.length, 21);
  assert.ok(stages.every((c) => c.steps === c.node.children.length && c.steps >= 2));
  assert.ok(kids[0].rows.subtitle && kids[0].rows.footer, 'a stage says how many steps it holds and what it hands on');
  assert.equal(kids[0].steps, 7);
  assert.deepEqual(kids[0].node.writes, ['caps', 'files', 'und', 'mapx', 'mapy', 'sift', 'veg']);
  // opened by hand, a stage shows the levels that fit: its steps and the small branch among them
  const withBranch = stageWith(kids, model, (n) => n.kind === 'branch');
  const open = buildView(model, ui({ expanded: new Set([withBranch.key]) }));
  const stage = open.index.get(withBranch.key);
  assert.equal(stage.children.length, withBranch.steps);
  const branch = stage.children.find((c) => c.kind === 'branch');
  assert.equal(branch.open, true);
  assert.equal(branch.children[0].open, true, 'the arm opens with its branch');
  assert.ok(stage.children.filter((c) => c.node.flags.indexOf('call') >= 0).every((c) => !c.open));
  // level 2 is the old picture: every top container open
  const two = buildView(model, ui({ level: 2 }));
  assert.ok(two.root.children.every((c) => c.open));
  assert.ok(cards(two).length > 21, 'every statement of the entry function is on screen: ' + cards(two).length);
});

test('one part as a graph of its own: a stage, then a call inside it (PLUMB)', (t) => {
  if (!hasPlumb) return t.skip('plumb.json not generated on this machine');
  const model = new Model(plumb.bundle);
  const whole = buildView(model, ui());
  const stage = stageWith(whole.root.children, model, (n) => n.label === 'collect_band_samples');
  const state = ui({ focus: stage.key });
  const view = buildView(model, state);
  assert.equal(view.root.key, stage.key);
  assert.equal(view.root.isRoot, true);
  assert.equal(view.root.canToggle, false);
  assert.equal(view.focus, stage.key);
  assert.deepEqual(view.crumbs.map((c) => [c.key, c.label, !!c.here]), [[null, 'restore_capture', false], [stage.key, stage.node.label, true]]);
  assert.equal(view.index.has(whole.root.children[0].key), false, 'what is around it is not on screen');
  assert.equal(view.index.has(whole.root.key), false);
  assert.equal(view.root.children.length, stage.steps);
  // it lays out like any graph, with the edges among its own steps
  for (const opts of [{ free: true, moved: new Map() }, null]) {
    const lay = graphLayout(buildView(model, state), model, opts);
    assert.equal(lay.boxes[0].key, stage.key);
    assert.ok(lay.links.some((l) => l.pairs.length), 'data edges inside the stage are drawn');
    for (const l of lay.links) assert.ok(lay.boxes.indexOf(l.a) >= 0 && lay.boxes.indexOf(l.b) >= 0);
  }
  // a call inside it: the view starts at the function called, and remembers the way
  const site = view.root.children.find((c) => c.node.label === 'collect_band_samples');
  const deeper = ui({ focus: site.key, trail: [stage.key] });
  const inner = buildView(model, deeper);
  assert.equal(inner.root.kind, 'flowbox');
  assert.equal(model.flow(inner.root.flowId).name, 'collect_band_samples');
  assert.deepEqual(inner.crumbs.map((c) => c.label), ['restore_capture', stage.node.label, 'collect_band_samples']);
  assert.deepEqual(inner.crumbs.map((c) => c.key), [null, stage.key, site.key]);
  assert.ok(inner.root.children.length >= 2, 'the callee has its own steps or stages: ' + inner.root.children.length);
  const lay = graphLayout(inner, model, { free: true, moved: new Map() });
  assert.ok(lay.links.some((l) => l.pairs.length), 'the callee keeps its data edges');
  // without the way to it the call is not on screen, and the view falls back to the whole graph
  const lost = buildView(model, ui({ focus: site.key }));
  assert.equal(lost.focus, null);
  assert.equal(lost.root.key, whole.root.key);
  // nothing else changed: back out and the overview is as it was
  const back = buildView(model, ui());
  assert.deepEqual(cards(back).map((v) => [v.key, v.open]), cards(whole).map((v) => [v.key, v.open]));
});

test('an opened stage stands for its steps in the edges; a selected step shows its own (PLUMB)', (t) => {
  if (!hasPlumb) return t.skip('plumb.json not generated on this machine');
  const model = new Model(plumb.bundle);
  const closed = buildView(model, ui());
  const stageKey = closed.root.children[0].key;
  const before = graphLayout(closed, model, { free: true, moved: new Map() });
  const outOfStage = (lay) => lay.links.filter((l) => l.a.key === stageKey && l.pairs.length).map((l) => l.b.key + ':' + l.vars.join(',')).sort();
  const state = ui({ expanded: new Set([stageKey]) });
  const view = buildView(model, state);
  const lay = graphLayout(view, model, { free: true, moved: new Map() });
  const stage = view.index.get(stageKey);
  const inside = new Set(stage.children.map((c) => c.key));
  // the same edges leave the stage whether it is open or closed
  assert.deepEqual(outOfStage(lay), outOfStage(before));
  for (const l of lay.links) {
    if (!l.pairs.length) continue;
    assert.equal(inside.has(l.a.key) && !inside.has(l.b.key) && l.b.key !== stageKey, false, 'an edge leaves the stage from a step: ' + l.key);
  }
  assert.ok(lay.links.some((l) => inside.has(l.a.key) && inside.has(l.b.key) && l.pairs.length), 'inside the stage the steps keep their edges');
  // selecting a step adds its own edges on top and moves nothing
  const veg = stage.children.find((c) => c.node.label === 'vegetation_mask');
  const picked = graphLayout(buildView(model, state), model, { free: true, moved: new Map(), exact: new Set([veg.id]) });
  const own = picked.links.filter((l) => l.exact);
  assert.ok(own.length >= 2, 'vegetation_mask hands `veg` to several steps outside its stage');
  assert.ok(own.every((l) => l.a.key === veg.key && l.vars.indexOf('veg') >= 0 && l.d && l.curve));
  assert.deepEqual(picked.boxes.map((v) => [v.key, v.x, v.y]), lay.boxes.map((v) => [v.key, v.x, v.y]));
  assert.deepEqual(picked.links.filter((l) => !l.exact).map((l) => l.d), lay.links.map((l) => l.d));
  // the rows view draws them too
  const rows = graphLayout(buildView(model, state), model, { exact: new Set([veg.id]) });
  assert.equal(rows.links.filter((l) => l.exact).length, own.length);
});

test('a closed node says what is still open inside it, at every level', () => {
  const model = new Model(demo.bundle);
  const top = buildView(model, ui()).root.children;
  const by = (label) => top.find((c) => c.node.label === label);
  // the whole function: the question on a step, and through a call the AI inference and the confirmed decision
  const whole = model.rollup(model.snapshot.entry.root);
  assert.deepEqual([whole.open, whole.ai, whole.confirmed, whole.unknown], [1, 1, 1, 0]);
  assert.equal(whole.first.open, demo.ids.split);
  assert.equal(whole.first.ai, demo.ids.median);
  // a call: what waits in the function it calls, and in the functions that one reaches
  const impute = model.rollup(by('impute_missing').id);
  assert.deepEqual([impute.open, impute.ai, impute.confirmed, impute.total], [0, 1, 1, 1]);
  // a node's own records are its own, not "inside" it
  assert.equal(model.rollup(by('split_rows').id).total, 0);
  assert.equal(model.rollup(by('return result').id).total, 0);
  // reach: the functions behind a function, itself included, each once
  const reach = model.reach(model.entryFlow);
  assert.ok(reach.has(model.entryFlow) && reach.size === model.flows.size, 'the entry reaches every function of the graph');
});

test('the roll-up goes through stages and calls alike (PLUMB)', (t) => {
  if (!hasPlumb) return t.skip('plumb.json not generated on this machine');
  const model = new Model(plumb.bundle);
  const kids = buildView(model, ui()).root.children;
  const whole = model.rollup(model.snapshot.entry.root);
  assert.equal(whole.unknown, 3, 'the three calls decided at run time are somewhere inside');
  // a closed stage reports the unknown call that sits two functions below one of its steps
  const withUnknown = kids.filter((c) => model.rollup(c.id).unknown > 0);
  assert.ok(withUnknown.length >= 1 && withUnknown.every((c) => !c.open));
  const first = model.node(model.rollup(withUnknown[0].id).first.unknown);
  assert.equal(first.certainty, 'unknown');
  assert.notEqual(first.flow, model.entryFlow, 'it was found through a call');
  // what an assistant found is counted where it is; the names it gave to stages are not findings
  const records = (plumb.bundle.reviews || []).filter((r) => r.author.indexOf('ai:') === 0 && r.status !== 'confirmed' && r.target.type === 'node');
  const inEntry = records.filter((r) => model.node(r.target.id) && model.node(r.target.id).flow === model.entryFlow && r.target.id !== model.snapshot.entry.root).length;
  assert.ok(whole.ai >= inEntry, whole.ai + ' of ' + records.length);
});

test('the whole project is one graph: entries side by side, each opening into its own flow (PLUMB)', (t) => {
  const file = path.join(DATA, 'plumb-project.json');
  if (!fs.existsSync(file)) return t.skip('plumb-project.json not generated on this machine');
  const project = load('plumb-project.json');
  const model = new Model(project.bundle);
  assert.equal(model.snapshot.entry.kind, 'project');
  const view = buildView(model, ui());
  assert.equal(view.root.parallel, true, 'entries are alternatives, not a sequence');
  const kids = view.root.children;
  assert.ok(kids.length >= 3 && kids.length <= 12);
  assert.ok(kids.every((c) => c.canToggle && !c.open), 'the top level is the entries, all closed');
  const entry = kids.find((c) => c.node.label === 'restore_capture');
  assert.ok(entry && entry.node.flags.indexOf('entry-point') >= 0);
  const aside = kids.find((c) => c.kind === 'group');
  if (aside) assert.equal(aside.parallel, true);
  // nothing says one entry runs before another: only links from the project to each of them
  for (const opts of [{ free: true, moved: new Map() }, null]) {
    const lay = graphLayout(buildView(model, ui()), model, opts);
    const order = lay.links.filter((l) => l.ctl);
    assert.equal(order.length, kids.length);
    assert.ok(order.every((l) => l.a.key === view.root.key && l.ctl === 'enter'), 'no "next" between entries');
    assert.equal(lay.boxes.length, kids.length + 1);
  }
  // an entry opens in place into its function, as a call does anywhere
  const open = buildView(model, ui({ expanded: new Set([entry.key]) }));
  const box = open.index.get(entry.key).children[0];
  assert.equal(box.kind, 'flowbox');
  assert.equal(model.flow(box.flowId).name, 'restore_capture');
  assert.ok(box.children.length >= 4 && box.children.every((c) => !c.open), 'its own first level: stages, closed');
  const lay = graphLayout(open, model, { free: true, moved: new Map() });
  assert.ok(lay.boxes.length > kids.length + 4);
  // going in: the way back starts at the project
  const inside = buildView(model, ui({ focus: entry.key }));
  assert.deepEqual(inside.crumbs.map((c) => c.label), [model.snapshot.entry.qualname, 'restore_capture']);
  assert.equal(inside.crumbs[0].key, null);
  // what is open anywhere in the project is seen from its top
  const whole = model.rollup(model.snapshot.entry.root);
  assert.ok(whole.unknown >= 3, 'calls decided at run time, somewhere below: ' + whole.unknown);
  assert.equal(model.rollup(entry.id).unknown, 3);
});

test('which selections can become one stage', () => {
  const model = new Model(demo.bundle);
  const top = buildView(model, ui()).root.children;
  const ids = top.map((c) => c.id);
  assert.equal(model.stageRange([]), null);
  assert.equal(model.stageRange([ids[0]]), null, 'one step is not a stage');
  const two = model.stageRange([ids[1], ids[2]]);
  assert.deepEqual([two.count, two.first.label, two.last.label], [2, 'split_rows', 'impute_missing']);
  assert.equal(two.block, model.snapshot.entry.root);
  // the two ends are enough: the stage is the run between them, whatever the order they were picked in
  const run = model.stageRange([ids[3], ids[0]]);
  assert.deepEqual([run.count, run.first.label, run.last.label], [4, 'read_rows', 'analyze']);
  // steps of different blocks cannot be one stage
  const inner = [...model.nodes.values()].find((n) => n.flow !== model.entryFlow && n.kind === 'step');
  assert.equal(model.stageRange([ids[0], inner.id]), null);
  assert.equal(model.stageRange([ids[0], model.snapshot.entry.root]), null);
});

test('stages take part in a selection (PLUMB)', (t) => {
  if (!hasPlumb) return t.skip('plumb.json not generated on this machine');
  const model = new Model(plumb.bundle);
  const kids = buildView(model, ui()).root.children;
  assert.equal(kids[0].kind, 'group');
  assert.equal(kids[1].kind, 'group');
  assert.equal(model.stageRange([kids[0].id]), null, 'a stage alone is already one');
  const both = model.stageRange([kids[0].id, kids[1].id]);
  assert.equal(both.count, kids[0].steps + kids[1].steps);
  // a stage and the loop after it
  const at = kids.findIndex((c) => c.kind === 'loop');
  assert.equal(kids[at - 1].kind, 'group');
  const withLoop = model.stageRange([kids[at - 1].id, kids[at].id]);
  assert.deepEqual([withLoop.count, withLoop.last.kind], [kids[at - 1].steps + 1, 'loop']);
});
