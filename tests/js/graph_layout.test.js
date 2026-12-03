'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView, allToggles } = require('../../media/view.js');
const { graphLayout, graphMetrics } = require('../../media/graph.js');

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');

function load(name) {
  return JSON.parse(fs.readFileSync(path.join(DATA, name), 'utf8'));
}

function ui(expanded, collapsed) {
  return { expanded: new Set(expanded || []), collapsed: new Set(collapsed || []) };
}

/** The space a node takes among its siblings: its region when open, else its card. */
function box(v) {
  return v.region ? { x: v.rx, y: v.ry, w: v.rw, h: v.rh } : { x: v.x, y: v.y, w: v.w, h: v.h };
}

function overlaps(a, b) {
  return a.x < b.x + b.w - 0.5 && b.x < a.x + a.w - 0.5 && a.y < b.y + b.h - 0.5 && b.y < a.y + a.h - 0.5;
}

function inside(outer, inner) {
  return inner.x >= outer.x - 0.5 && inner.y >= outer.y - 0.5 && inner.x + inner.w <= outer.x + outer.w + 0.5 && inner.y + inner.h <= outer.y + outer.h + 0.5;
}

/** Cards sit in their regions, children inside parents, siblings apart. Returns the number of nodes checked. */
function checkGeometry(v) {
  if (!v.region) return 1;
  const region = box(v);
  const card = { x: v.x, y: v.y, w: v.w, h: v.h };
  assert.ok(inside(region, card), 'the card of ' + v.key + ' sticks out of its region');
  let count = 1;
  for (let i = 0; i < v.children.length; i++) {
    const c = box(v.children[i]);
    assert.ok(inside(region, c), v.children[i].key + ' sticks out of ' + v.key);
    assert.ok(c.y >= card.y + card.h, v.children[i].key + ' is not below the card of ' + v.key);
    for (let j = i + 1; j < v.children.length; j++) {
      assert.ok(!overlaps(c, box(v.children[j])), v.children[i].key + ' overlaps ' + v.children[j].key);
    }
    count += checkGeometry(v.children[i]);
  }
  return count;
}

function checkLinks(lay) {
  for (const l of lay.links) {
    assert.match(l.d, /^M-?[\d.]+ -?[\d.]+( [LCQ]-?[\d. -]+)+$/, 'path of ' + l.key + ': ' + l.d);
    assert.ok(['route', 'row', 'direct', 'back', 'loop'].includes(l.kind), l.kind);
    for (const p of l.labels) assert.ok(Number.isFinite(p.x) && Number.isFinite(p.y));
    if (l.kind !== 'route') continue;
    // a routed edge only ever runs downwards, from below its source to the top of its target
    for (let i = 1; i < l.pts.length; i++) assert.ok(l.pts[i].y >= l.pts[i - 1].y - 0.5, 'edge ' + l.key + ' turns back up');
    const from = box(l.a);
    const first = l.pts[0];
    const end = l.pts[l.pts.length - 1];
    if (l.b.parentV !== l.a && !isInside(l.a, l.b)) assert.ok(Math.abs(first.y - (from.y + from.h)) < 1, 'edge ' + l.key + ' does not start under its source');
    assert.ok(Math.abs(end.y - (l.b.y - 1)) < 1, 'edge ' + l.key + ' does not end on its target: ' + end.y + ' vs ' + l.b.y);
    assert.ok(end.x > l.b.x && end.x < l.b.x + l.b.w, 'edge ' + l.key + ' misses its target sideways');
  }
}

function isInside(container, v) {
  for (let p = v.parentV; p; p = p.parentV) if (p === container) return true;
  return false;
}

function expandAll(model, rounds) {
  const state = ui();
  for (let round = 0; round < rounds; round++) {
    for (const v of allToggles(buildView(model, state))) state.expanded.add(v.key);
  }
  return state;
}

const demo = load('demo.json');

test('the entry flow is a graph: one card per step, one edge per pair, data named on it', () => {
  const model = new Model(demo.bundle);
  const view = buildView(model, ui());
  const lay = graphLayout(view, model);
  assert.equal(lay.mode, 'graph');
  assert.equal(lay.boxes.length, 7);
  assert.equal(lay.regions.length, 1, 'only the entry function is open');
  checkGeometry(view.root);
  checkLinks(lay);
  const steps = view.root.children;
  // order of execution: into the function, then step to step, nothing after the return
  const flow = lay.links.filter((l) => l.ctl);
  assert.equal(flow.length, 6);
  assert.equal(flow.some((l) => l.a === steps[5]), false);
  // read_rows -> split_rows carries `rows`, on the same edge that shows the order
  const first = lay.links.find((l) => l.a === steps[0] && l.b === steps[1]);
  assert.equal(first.ctl, 'next');
  assert.deepEqual(first.vars, ['rows']);
  assert.equal(first.labels.length, 1);
  assert.equal(lay.links.filter((l) => l.a === steps[0] && l.b === steps[1]).length, 1);
});

test('a step sits below every step it takes data from', () => {
  const model = new Model(demo.bundle);
  const state = expandAll(model, 3);
  const view = buildView(model, state);
  const lay = graphLayout(view, model);
  let checked = 0;
  for (const l of lay.links) {
    if (!l.pairs.length || l.param || l.kind === 'back' || isInside(l.a, l.b)) continue;
    const from = box(l.a);
    assert.ok(l.b.y >= from.y + from.h, l.a.node.label + ' -> ' + l.b.node.label + ' does not run downwards');
    checked += 1;
  }
  assert.ok(checked > 20, 'data edges checked: ' + checked);
});

test('steps that do not feed each other share a row', () => {
  const model = new Model(demo.bundle);
  const impute = [...model.nodes.values()].find((n) => n.label === 'impute_missing');
  const view = buildView(model, ui([impute.id]));
  const lay = graphLayout(view, model);
  checkGeometry(view.root);
  checkLinks(lay);
  const callee = view.index.get(impute.id).children[0];
  assert.equal(callee.kind, 'flowbox');
  assert.equal(callee.region, true);
  const [init, loop, fillTrain, fillTest, ret] = callee.children;
  assert.equal(fillTrain.node.label, 'fill');
  assert.equal(fillTrain.y, fillTest.y, 'the two fills are independent of each other');
  assert.ok(fillTest.x >= fillTrain.x + fillTrain.w + graphMetrics.gapX - 1);
  assert.ok(init.y < loop.y && loop.y < fillTrain.y && fillTrain.y < ret.y);
  // both take the medians from the step inside the loop: two edges that leave
  // that step, and the loop's region, at one point and then fan out
  const median = loop.children[0];
  assert.equal(median.node.label, 'column_median');
  const fan = lay.links.filter((l) => l.a === median && (l.b === fillTrain || l.b === fillTest));
  assert.equal(fan.length, 2);
  assert.ok(fan.every((l) => l.vars.includes('medians') && l.kind === 'route'));
  assert.deepEqual(fan[0].pts[0], fan[1].pts[0]);
  assert.deepEqual(fan[0].pts[1], fan[1].pts[1]);
  assert.ok(Math.abs(fan[0].pts[1].y - (loop.ry + loop.rh)) < 1, 'the shared point is on the bottom border of the loop region');
  assert.notEqual(fan[0].pts[fan[0].pts.length - 1].x, fan[1].pts[fan[1].pts.length - 1].x);
  // neighbours in a row are joined left to right by an order edge
  const across = lay.links.find((l) => l.a === fillTrain && l.b === fillTest);
  assert.equal(across.kind, 'row');
  assert.equal(across.ctl, 'next');
});

test('an edge that skips a row runs beside it, never through its cards', () => {
  const model = new Model(demo.bundle);
  const view = buildView(model, ui());
  const lay = graphLayout(view, model);
  const steps = view.root.children;
  const long = lay.links.filter((l) => l.kind === 'route' && l.pts.length > 2);
  assert.ok(long.length >= 1, 'the demo has a value used two steps later');
  for (const l of long) {
    for (let i = 1; i < l.pts.length; i++) {
      const p = l.pts[i - 1];
      const q = l.pts[i];
      if (Math.abs(p.x - q.x) > 0.5) continue; // only the straight runs
      for (const s of steps) {
        if (s === l.a || s === l.b) continue;
        const hit = p.x > s.x - 2 && p.x < s.x + s.w + 2 && p.y < s.y + s.h && q.y > s.y;
        assert.ok(!hit, 'the edge ' + l.a.node.label + ' -> ' + l.b.node.label + ' crosses ' + s.node.label);
      }
    }
  }
});

test('an opened loop is a region with its own card on top and an arrow back to it', () => {
  const model = new Model(demo.bundle);
  const state = ui();
  const key = model.reveal(demo.ids.median, state);
  const view = buildView(model, state);
  const lay = graphLayout(view, model);
  const median = view.index.get(key);
  const loop = median.parentV;
  assert.equal(loop.kind, 'loop');
  assert.equal(loop.region, true);
  assert.ok(loop.y < median.y, 'the loop card is above its body');
  assert.ok(median.x >= loop.rx && median.x + median.w <= loop.rx + loop.rw);
  const back = lay.links.filter((l) => l.kind === 'loop' && l.a === loop);
  assert.equal(back.length, 1);
  assert.equal(back[0].ctl, 'repeat');
  // the loop variable flows from the loop card into the body
  const into = lay.links.find((l) => l.a === loop && l.b === median && l.pairs.length);
  assert.ok(into && into.vars.includes('column'));
});

test('branch arms sit side by side under the branch card', () => {
  const model = new Model(demo.bundle);
  const branch = [...model.nodes.values()].find((n) => n.kind === 'branch' && n.children.length === 2);
  const state = ui();
  model.reveal(branch.children[0], state);
  const view = buildView(model, state);
  graphLayout(view, model);
  const inst = view.index.get(view.byId.get(branch.id)[0]);
  const [a, b] = inst.children;
  assert.equal(box(a).y, box(b).y);
  assert.ok(box(b).x >= box(a).x + box(a).w);
  assert.ok(inst.y + inst.h < box(a).y);
});

test('everything open: nothing overlaps, every edge is drawn, and the picture is deterministic', () => {
  const model = new Model(demo.bundle);
  const state = expandAll(model, 4);
  const view = buildView(model, state);
  const lay = graphLayout(view, model);
  assert.ok(checkGeometry(view.root) > 40);
  checkLinks(lay);
  assert.ok(lay.width > 300 && lay.height > 400);
  assert.ok(lay.focusX > 0 && lay.focusX < lay.width);
  const again = graphLayout(buildView(model, state), model);
  assert.deepEqual(again.boxes.map((b) => [b.key, b.x, b.y, b.w, b.h]), lay.boxes.map((b) => [b.key, b.x, b.y, b.w, b.h]));
  assert.deepEqual(again.links.map((l) => [l.key, l.kind, l.d]), lay.links.map((l) => [l.key, l.kind, l.d]));
});

test('parameters and loop-carried values are drawn directly, not through lanes', () => {
  const model = new Model(demo.bundle);
  const state = expandAll(model, 3);
  const view = buildView(model, state);
  const lay = graphLayout(view, model);
  const params = lay.links.filter((l) => l.param);
  assert.ok(params.length > 5);
  assert.ok(params.every((l) => l.a.kind === 'flowbox' && l.kind === 'direct' && !l.ctl));
  for (const l of lay.links.filter((x) => x.kind === 'back')) {
    assert.ok(l.b.seq < l.a.seq);
    assert.ok(l.pairs.length > 0);
  }
});

test('a real, large project lays out as a graph (PLUMB)', (t) => {
  if (!fs.existsSync(path.join(DATA, 'plumb.json'))) return t.skip('plumb.json not generated on this machine');
  const plumb = load('plumb.json');
  const model = new Model(plumb.bundle);
  const state = expandAll(model, 3);
  const view = buildView(model, state);
  const started = Date.now();
  const lay = graphLayout(view, model);
  const took = Date.now() - started;
  assert.ok(took < 2500, 'layout stays interactive: ' + took + ' ms');
  assert.ok(lay.boxes.length > 500, 'boxes: ' + lay.boxes.length);
  checkGeometry(view.root);
  checkLinks(lay);
  t.diagnostic(lay.boxes.length + ' cards, ' + lay.regions.length + ' regions, ' + lay.links.length + ' links, ' + lay.width + ' x ' + lay.height + ' px, ' + took + ' ms');
});
