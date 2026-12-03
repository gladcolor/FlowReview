'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView, allToggles } = require('../../media/view.js');
const { layout, routeWires, metrics } = require('../../media/layout.js');

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');

function load(name) {
  return JSON.parse(fs.readFileSync(path.join(DATA, name), 'utf8'));
}

function ui(expanded, collapsed) {
  return { expanded: new Set(expanded || []), collapsed: new Set(collapsed || []) };
}

function overlaps(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

function contains(outer, inner) {
  return inner.x >= outer.x && inner.y >= outer.y && inner.x + inner.w <= outer.x + outer.w + 0.5 && inner.y + inner.h <= outer.y + outer.h + 0.5;
}

/** Every box sits inside its parent and no two siblings overlap. */
function checkGeometry(v) {
  if (!v.open) return 0;
  let count = 0;
  for (let i = 0; i < v.children.length; i++) {
    const c = v.children[i];
    assert.ok(contains(v, c), 'child ' + c.key + ' sticks out of ' + v.key);
    assert.ok(c.y >= v.y + v.headH, 'child ' + c.key + ' overlaps the header of ' + v.key);
    for (let j = i + 1; j < v.children.length; j++) {
      assert.ok(!overlaps(c, v.children[j]), c.key + ' overlaps ' + v.children[j].key);
    }
    count += 1 + checkGeometry(c);
  }
  return count;
}

const demo = load('demo.json');

test('entry flow shows the method steps in source order', () => {
  const model = new Model(demo.bundle);
  const view = buildView(model, ui());
  assert.equal(view.root.kind, 'flowbox');
  assert.deepEqual(
    view.root.children.map((c) => c.node.label),
    ['read_rows', 'split_rows', 'impute_missing', 'analyze', 'write_outputs', 'return result']
  );
  assert.ok(view.root.children.slice(0, 5).every((c) => c.canToggle && !c.open));
  assert.equal(view.root.children[5].canToggle, false);
});

test('a call site expands into the callee flow, and the same function can be shown twice', () => {
  const model = new Model(demo.bundle);
  const impute = [...model.nodes.values()].find((n) => n.label === 'impute_missing');
  const view = buildView(model, ui([impute.id]));
  const site = view.index.get(impute.id);
  assert.equal(site.open, true);
  assert.equal(site.children.length, 1);
  const box = site.children[0];
  assert.equal(box.kind, 'flowbox');
  assert.equal(model.flow(box.flowId).key, 'analysis/impute.py::impute_missing');
  const labels = box.children.map((c) => c.node.label);
  assert.deepEqual(labels, ['medians = {}', 'for column in columns', 'fill', 'fill', 'return train_filled, test_filled, medians']);
  // `fill` is called twice: opening both call sites yields two independent instances
  const fills = box.children.filter((c) => c.node.label === 'fill');
  const both = buildView(model, ui([impute.id, fills[0].key, fills[1].key]));
  const fillFlow = [...model.flows.values()].find((f) => f.key === 'analysis/impute.py::fill');
  const instances = both.byId.get(fillFlow.root);
  assert.equal(instances.length, 2);
  assert.notEqual(instances[0], instances[1]);
});

test('reveal opens exactly the call chain to a deep node', () => {
  const model = new Model(demo.bundle);
  const state = ui();
  const key = model.reveal(demo.ids.median, state);
  assert.ok(key.endsWith(demo.ids.median));
  // the call site, and the loop the node sits in
  assert.equal(state.expanded.size, 2);
  const view = buildView(model, state);
  assert.ok(view.index.has(key), 'revealed node is visible');
  assert.equal(view.index.get(key).node.label, 'column_median');
  assert.equal(view.root.children.filter((c) => c.open).length, 1, 'only the call on the way is opened');
  // one more level: a statement inside column_median, reached through two call sites
  const observed = [...model.nodes.values()].find((n) => n.label.startsWith('observed = '));
  const state2 = ui();
  const key2 = model.reveal(observed.id, state2);
  const view2 = buildView(model, state2);
  assert.ok(view2.index.has(key2));
  assert.equal([...view2.index.values()].filter((v) => v.kind === 'flowbox').length, 3, 'the entry and the two functions on the way');
  assert.equal(model.reveal('n_missing', ui()), null);
});

test('collapsing a container hides its body', () => {
  const model = new Model(demo.bundle);
  const state = ui();
  const key = model.reveal(demo.ids.median, state);
  const loopKey = buildView(model, state).index.get(key).prefix + model.node(demo.ids.median).parent;
  state.collapsed.add(loopKey);
  state.expanded.delete(loopKey);
  const view = buildView(model, state);
  assert.equal(view.index.has(key), false);
  assert.equal(view.index.get(loopKey).open, false);
  model.reveal(demo.ids.median, state); // revealing again re-opens it
  assert.ok(buildView(model, state).index.has(key));
});

test('layout nests boxes without overlap and is deterministic', () => {
  const model = new Model(demo.bundle);
  const state = ui();
  for (const v of allToggles(buildView(model, state))) state.expanded.add(v.key);
  for (let round = 0; round < 3; round++) {
    for (const v of allToggles(buildView(model, state))) state.expanded.add(v.key);
  }
  const view = buildView(model, state);
  const a = layout(view.root);
  assert.ok(checkGeometry(view.root) > 40);
  assert.ok(a.width > metrics.leafW && a.height > 400);
  const again = layout(buildView(model, state).root);
  assert.deepEqual(
    again.boxes.map((b) => [b.key, b.x, b.y, b.w, b.h]),
    a.boxes.map((b) => [b.key, b.x, b.y, b.w, b.h])
  );
});

test('spine links run downwards between consecutive steps and stop after a return', () => {
  const model = new Model(demo.bundle);
  const view = buildView(model, ui());
  const out = layout(view.root);
  const kids = view.root.children;
  const next = out.links.filter((l) => l.kind === 'next');
  assert.equal(next.length, kids.length - 1);
  for (const l of out.links) {
    assert.ok(l.y2 > l.y1, 'link goes down');
    assert.equal(l.x1, l.x2);
  }
  assert.equal(out.links.some((l) => l.from === kids[kids.length - 1].key), false);
  assert.equal(out.links.filter((l) => l.kind === 'enter').length, 1);
});

test('branch arms are laid out side by side', () => {
  const model = new Model(demo.bundle);
  const branch = [...model.nodes.values()].find((n) => n.kind === 'branch' && n.children.length === 2);
  const state = ui();
  model.reveal(branch.children[0], state);
  const view = buildView(model, state);
  layout(view.root);
  const inst = view.byId.get(branch.id).map((k) => view.index.get(k))[0];
  assert.equal(inst.layout, 'h');
  const [a, b] = inst.children;
  assert.equal(a.y, b.y);
  assert.ok(b.x >= a.x + a.w);
});

test('wires are routed to the right of both ends, in separate lanes when they overlap', () => {
  const boxes = [
    { key: 'a', x: 0, y: 0, w: 100, h: 30 },
    { key: 'b', x: 0, y: 60, w: 140, h: 30 },
    { key: 'c', x: 0, y: 120, w: 100, h: 30 },
  ];
  const wires = routeWires([
    { a: boxes[0], b: boxes[2], label: 'x' },
    { a: boxes[0], b: boxes[1], label: 'y' },
    { a: boxes[1], b: boxes[2], label: 'z' },
  ]);
  const by = Object.fromEntries(wires.map((w) => [w.label, w]));
  assert.ok(by.x.reach > 140 && by.y.reach > 140 && by.z.reach > 140);
  // a->c spans both others, and a->b / b->c meet at b: all three need their own lane
  assert.equal(new Set([by.x.lane, by.y.lane, by.z.lane]).size, 3);
  // wires far apart share the innermost lane
  const apart = routeWires([
    { a: boxes[0], b: boxes[0], label: 'p' },
    { a: boxes[2], b: boxes[2], label: 'q' },
  ]);
  assert.deepEqual(apart.map((w) => w.lane), [0, 0]);
  for (const w of wires) assert.match(w.path, /^M[\d.]+ [\d.]+ H/);
});

test('a real, large project lays out cleanly (PLUMB)', (t) => {
  if (!fs.existsSync(path.join(DATA, 'plumb.json'))) return t.skip('plumb.json not generated on this machine');
  const plumb = load('plumb.json');
  const model = new Model(plumb.bundle);
  const state = ui();
  let view = buildView(model, state);
  assert.equal(view.root.node.label.startsWith('restore_capture('), true);
  // open everything three levels deep: the stages, their steps' callees, and what those hold
  for (let round = 0; round < 3; round++) {
    for (const v of allToggles(view)) state.expanded.add(v.key);
    view = buildView(model, state);
  }
  const started = Date.now();
  const out = layout(view.root);
  assert.ok(Date.now() - started < 1500, 'layout stays interactive');
  assert.ok(out.boxes.length > 500, 'boxes: ' + out.boxes.length);
  checkGeometry(view.root);
  // recursion guard: no flow appears inside itself
  for (const v of view.index.values()) {
    if (v.kind !== 'flowbox' || v.isRoot) continue;
    const chain = v.key.split('>').map((part) => part.split(':')[0]).filter((p) => p.startsWith('f_'));
    assert.equal(new Set(chain).size, chain.length, 'flow repeated in ' + v.key);
  }
  // every flow is reachable through reveal()
  const unreachable = [...model.flows.values()].filter((f) => model.reveal(f.root, ui()) === null);
  assert.deepEqual(unreachable.map((f) => f.key), []);
});
