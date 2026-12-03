'use strict';
// The network view: the cards and edges of the graph, placed by their
// connections, set in columns when the flow is long, and movable by hand.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView, allToggles } = require('../../media/view.js');
const { isotonic, columns, netMetrics } = require('../../media/net.js');
const { graphLayout } = require('../../media/graph.js');

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');

function load(name) {
  return JSON.parse(fs.readFileSync(path.join(DATA, name), 'utf8'));
}

function ui(expanded) {
  return { expanded: new Set(expanded || []), collapsed: new Set() };
}

function expandAll(model, rounds) {
  const state = ui();
  for (let round = 0; round < rounds; round++) {
    for (const v of allToggles(buildView(model, state))) state.expanded.add(v.key);
  }
  return state;
}

function net(model, state, moved) {
  const view = buildView(model, state);
  const lay = graphLayout(view, model, { free: true, moved: moved || new Map() });
  return { view, lay };
}

/** The space a node takes among its siblings: its region when open, else its card. */
function box(v) {
  return v.region ? { x: v.rx, y: v.ry, w: v.rw, h: v.rh } : { x: v.x, y: v.y, w: v.w, h: v.h };
}

function card(v) {
  return { x: v.x, y: v.y, w: v.w, h: v.h };
}

function overlaps(a, b) {
  return a.x < b.x + b.w - 0.5 && b.x < a.x + a.w - 0.5 && a.y < b.y + b.h - 0.5 && b.y < a.y + a.h - 0.5;
}

function inside(outer, inner) {
  return inner.x >= outer.x - 0.5 && inner.y >= outer.y - 0.5 && inner.x + inner.w <= outer.x + outer.w + 0.5 && inner.y + inner.h <= outer.y + outer.h + 0.5;
}

function isInside(container, v) {
  for (let p = v.parentV; p; p = p.parentV) if (p === container) return true;
  return false;
}

/** Cards sit in their regions, children inside parents, nothing on top of anything else. Returns the number of nodes checked. */
function checkGeometry(v) {
  if (!v.region) return 1;
  const region = box(v);
  assert.ok(inside(region, card(v)), 'the card of ' + v.key + ' sticks out of its region');
  let count = 1;
  for (let i = 0; i < v.children.length; i++) {
    const c = box(v.children[i]);
    assert.ok(inside(region, c), v.children[i].key + ' sticks out of ' + v.key);
    assert.ok(!overlaps(c, card(v)), v.children[i].key + ' covers the card of ' + v.key);
    for (let j = i + 1; j < v.children.length; j++) {
      assert.ok(!overlaps(c, box(v.children[j])), v.children[i].key + ' overlaps ' + v.children[j].key);
    }
    count += checkGeometry(v.children[i]);
  }
  return count;
}

function checkLinks(lay) {
  let routed = 0;
  for (const l of lay.links) {
    assert.match(l.d, /^M-?[\d.]+ -?[\d.]+( [LCQ]-?[\d. -]+)+$/, 'path of ' + l.key + ': ' + l.d);
    assert.ok(['route', 'row', 'direct', 'side', 'back', 'loop'].includes(l.kind), l.kind);
    for (const p of l.labels) assert.ok(Number.isFinite(p.x) && Number.isFinite(p.y));
    if (l.kind !== 'route') continue;
    routed += 1;
    // a routed edge only ever runs downwards, from below its source to the top of its target
    for (let i = 1; i < l.pts.length; i++) assert.ok(l.pts[i].y >= l.pts[i - 1].y - 0.5, 'edge ' + l.key + ' turns back up');
    const from = box(l.a);
    const first = l.pts[0];
    const end = l.pts[l.pts.length - 1];
    if (!isInside(l.a, l.b)) assert.ok(Math.abs(first.y - (from.y + from.h)) < 1, 'edge ' + l.key + ' does not start under its source');
    assert.ok(Math.abs(end.y - (l.b.y - 1)) < 1, 'edge ' + l.key + ' does not end on its target');
    assert.ok(end.x > l.b.x && end.x < l.b.x + l.b.w, 'edge ' + l.key + ' misses its target sideways');
  }
  return routed;
}

/** No straight run of a routed edge goes through a card. */
function checkClear(lay) {
  const cards = lay.boxes.map((v) => ({ v, r: card(v) }));
  let runs = 0;
  for (const l of lay.links) {
    if (l.kind !== 'route') continue;
    for (let i = 1; i < l.pts.length; i++) {
      const p = l.pts[i - 1];
      const q = l.pts[i];
      if (Math.abs(p.x - q.x) > 0.5) continue;
      runs += 1;
      for (const c of cards) {
        if (c.v === l.a || c.v === l.b || isInside(c.v, l.a) || isInside(c.v, l.b)) continue;
        const hit = p.x > c.r.x - 2 && p.x < c.r.x + c.r.w + 2 && p.y < c.r.y + c.r.h && q.y > c.r.y;
        assert.ok(!hit, 'the edge ' + l.a.node.label + ' -> ' + l.b.node.label + ' runs through ' + c.v.node.label);
      }
    }
  }
  return runs;
}

const demo = load('demo.json');

test('least squares under an order constraint (the placement of one row)', () => {
  assert.deepEqual(isotonic([1, 2, 3], [1, 1, 1]), [1, 2, 3], 'already in order: nothing moves');
  assert.deepEqual(isotonic([3, 1], [1, 1]), [2, 2], 'two that would swap meet in the middle');
  assert.deepEqual(isotonic([3, 1], [3, 1]), [2.5, 2.5], 'nearer to the heavier one');
  const y = isotonic([5, 0, 4, 1, 9], [1, 1, 1, 1, 1]);
  for (let i = 1; i < y.length; i++) assert.ok(y[i] >= y[i - 1]);
  assert.equal(y[4], 9);
});

test('the network shows the same cards and edges as the rows view, and is free', () => {
  const model = new Model(demo.bundle);
  const rows = graphLayout(buildView(model, ui()), model);
  const { view, lay } = net(model, ui());
  assert.equal(lay.mode, 'graph');
  assert.equal(lay.free, true);
  assert.equal(rows.free, false);
  assert.deepEqual(lay.boxes.map((b) => b.key).sort(), rows.boxes.map((b) => b.key).sort());
  assert.deepEqual(lay.links.map((l) => l.key).sort(), rows.links.map((l) => l.key).sort());
  assert.equal(lay.regions.length, 1);
  checkGeometry(view.root);
  assert.ok(checkLinks(lay) >= 5);
  const steps = view.root.children;
  const first = lay.links.find((l) => l.a === steps[0] && l.b === steps[1]);
  assert.deepEqual(first.vars, ['rows']);
  assert.equal(first.labels.length, 1);
});

test('everything open: nothing overlaps, long edges pass between the cards, the picture is deterministic', () => {
  const model = new Model(demo.bundle);
  const state = expandAll(model, 4);
  const { view, lay } = net(model, state);
  assert.ok(checkGeometry(view.root) > 40);
  assert.ok(checkLinks(lay) > 40);
  assert.ok(checkClear(lay) > 20);
  const again = net(model, state).lay;
  assert.deepEqual(again.boxes.map((b) => [b.key, b.x, b.y, b.w, b.h]), lay.boxes.map((b) => [b.key, b.x, b.y, b.w, b.h]));
  assert.deepEqual(again.links.map((l) => [l.key, l.kind, l.d]), lay.links.map((l) => [l.key, l.kind, l.d]));
});

test('a step sits below every step it takes data from, unless they are in different columns', () => {
  const model = new Model(demo.bundle);
  const { lay } = net(model, expandAll(model, 3));
  let checked = 0;
  for (const l of lay.links) {
    if (!l.pairs.length || l.param || l.kind === 'back' || l.free || isInside(l.a, l.b)) continue;
    const from = box(l.a);
    assert.ok(l.b.y >= from.y + from.h, l.a.node.label + ' -> ' + l.b.node.label + ' does not run downwards');
    checked += 1;
  }
  assert.ok(checked > 20, 'data edges checked: ' + checked);
});

test('how many columns: none for a short flow, more the longer it is', () => {
  const flow = (n, h) => {
    const rows = [{ h: 40, w: 300, col: 0 }];
    for (let i = 0; i < n; i++) rows.push({ h, w: 240, col: 0 });
    return rows;
  };
  assert.equal(columns(flow(3, 70)), 1, 'three steps');
  assert.equal(columns(flow(4, 60)), 1, 'no taller than ' + netMetrics.colMin + ' px');
  // six steps are a chain one reads top to bottom: columns are for what does not fit
  assert.equal(columns(flow(6, 70)), 1, 'six steps stay one column');
  const twelve = flow(12, 70);
  const n = columns(twelve);
  assert.ok(n >= 2, 'twelve steps are set in columns: ' + n);
  const filled = twelve.slice(1).map((r) => r.col);
  const per = Array.from({ length: n }, (_, c) => filled.filter((x) => x === c).length);
  assert.ok(Math.max(...per) - Math.min(...per) <= 1, 'filled evenly: ' + per);
  assert.deepEqual(filled, filled.slice().sort((a, b) => a - b), 'in order');
  const many = flow(30, 70);
  const k = columns(many);
  assert.ok(k >= 3 && k <= netMetrics.colMax, 'columns for thirty steps: ' + k);
  const cols = many.slice(1).map((r) => r.col);
  for (let i = 1; i < cols.length; i++) assert.ok(cols[i] === cols[i - 1] || cols[i] === cols[i - 1] + 1);
  // one step much taller than the rest (an opened function) gets a column to itself rather than splitting
  const lumpy = flow(6, 70);
  lumpy[3].h = 2000;
  columns(lumpy);
  assert.deepEqual(lumpy.slice(1).map((r) => r.col), [0, 0, 1, 2, 2, 2]);
});

test('a long flow is set in columns, in reading order, wider than tall', () => {
  const model = new Model(demo.bundle);
  const state = expandAll(model, 1);
  const tower = graphLayout(buildView(model, state), model);
  const { view, lay } = net(model, state);
  assert.ok(tower.height > netMetrics.colMin, 'the rows view is one tall tower: ' + tower.height);
  assert.ok(view.root.cols >= 2, 'columns: ' + view.root.cols);
  assert.ok(lay.height < tower.height * 0.7, 'not as tall: ' + lay.height + ' vs ' + tower.height);
  assert.ok(lay.width > tower.width, 'wider: ' + lay.width + ' vs ' + tower.width);
  checkGeometry(view.root);
  // down one column, then on at the top of the next one, to the right
  const steps = view.root.children;
  let turns = 0;
  for (let i = 1; i < steps.length; i++) {
    const a = box(steps[i - 1]);
    const b = box(steps[i]);
    if (b.y >= a.y) continue;
    turns += 1;
    assert.ok(b.x >= a.x + a.w, steps[i].key + ' starts a column that is not to the right');
  }
  assert.equal(turns, view.root.cols - 1);
  // an edge from one column to another is one curve, from step to step
  const across = lay.links.filter((l) => l.free);
  assert.ok(across.length >= 1);
  for (const l of across) {
    assert.ok(['side', 'direct', 'back'].includes(l.kind), l.kind);
    assert.match(l.d, /^M[-\d. ]+ C[-\d. ]+$/);
  }
});

test('a step dragged somewhere else moves alone, and its edges go straight to it', () => {
  const model = new Model(demo.bundle);
  const before = net(model, ui());
  const at = new Map(before.lay.boxes.map((b) => [b.key, [b.x, b.y]]));
  const paths = new Map(before.lay.links.map((l) => [l.key, l.d]));
  const target = before.view.root.children[2];
  const moved = new Map([[target.key, [150, 20]]]);
  const { view, lay } = net(model, ui(), moved);
  assert.deepEqual([lay.ox, lay.oy], [0, 0]);
  for (const b of lay.boxes) {
    const was = at.get(b.key);
    if (b.key === target.key) assert.deepEqual([b.x - was[0], b.y - was[1]], [150, 20]);
    else assert.deepEqual([b.x, b.y], was, b.key + ' moved too');
  }
  const mine = lay.links.filter((l) => l.a.key === target.key || l.b.key === target.key);
  assert.ok(mine.length >= 2);
  for (const l of mine) {
    assert.notEqual(l.kind, 'route');
    assert.match(l.d, /^M[-\d. ]+ C[-\d. ]+$/, 'one curve');
  }
  for (const l of lay.links) {
    if (mine.includes(l)) continue;
    assert.equal(l.d, paths.get(l.key), 'the edge ' + l.key + ' changed although neither end moved');
  }
  assert.ok(inside(box(view.root), box(view.index.get(target.key))), 'the graph grew to hold it');
});

test('a step dragged past the top left makes the graph grow that way, and says by how much', () => {
  const model = new Model(demo.bundle);
  const before = net(model, ui());
  const at = new Map(before.lay.boxes.map((b) => [b.key, [b.x, b.y]]));
  const target = before.view.root.children[1];
  const { view, lay } = net(model, ui(), new Map([[target.key, [-700, -400]]]));
  assert.ok(lay.ox > 0 && lay.oy > 0, JSON.stringify([lay.ox, lay.oy]));
  // everything else is where it was, once the canvas scrolls by (ox, oy)
  for (const b of lay.boxes) {
    if (b.key === target.key) continue;
    const was = at.get(b.key);
    assert.deepEqual([b.x - lay.ox, b.y - lay.oy], was, b.key);
  }
  const t = view.index.get(target.key);
  assert.deepEqual([t.x - lay.ox - at.get(target.key)[0], t.y - lay.oy - at.get(target.key)[1]], [-700, -400]);
  assert.ok(t.x >= 0 && t.y >= 0);
  assert.ok(lay.width > before.lay.width && lay.height > before.lay.height);
});

test('a step moved inside an opened function stays in it: the region grows', () => {
  const model = new Model(demo.bundle);
  const impute = [...model.nodes.values()].find((n) => n.label === 'impute_missing');
  const state = ui([impute.id]);
  const before = net(model, state);
  const callee0 = before.view.index.get(impute.id).children[0];
  assert.equal(callee0.cols, 1, 'only the entry function is set in columns');
  const fill = callee0.children.find((c) => c.node.label === 'fill');
  const { view, lay } = net(model, state, new Map([[fill.key, [0, 600]]]));
  const callee = view.index.get(impute.id).children[0];
  const moved = view.index.get(fill.key);
  assert.equal(moved.y - fill.y, 600);
  assert.ok(inside(box(callee), box(moved)));
  assert.ok(callee.rh > callee0.rh + 300, 'the region grew: ' + callee0.rh + ' -> ' + callee.rh);
  // and the steps of the caller make room for the larger region
  const steps = view.root.children;
  for (let i = 0; i < steps.length; i++) {
    for (let j = i + 1; j < steps.length; j++) assert.ok(!overlaps(box(steps[i]), box(steps[j])), steps[i].key + ' overlaps ' + steps[j].key);
  }
  checkLinks(lay);
});

test('offsets of steps that are not on screen are ignored', () => {
  const model = new Model(demo.bundle);
  const a = net(model, ui());
  const b = net(model, ui(), new Map([['no-such-step', [300, 300]], [a.view.root.key, [50, 50]]]));
  assert.deepEqual(b.lay.boxes.map((v) => [v.key, v.x, v.y]), a.lay.boxes.map((v) => [v.key, v.x, v.y]), 'the entry step itself does not move');
  assert.deepEqual(b.lay.links.map((l) => l.d), a.lay.links.map((l) => l.d));
});

test('a real, large project lays out as a network (PLUMB)', (t) => {
  if (!fs.existsSync(path.join(DATA, 'plumb.json'))) return t.skip('plumb.json not generated on this machine');
  const plumb = load('plumb.json');
  const model = new Model(plumb.bundle);
  // at first it is an overview: the stages of the entry function, one column
  const overview = net(model, ui());
  assert.ok(overview.lay.boxes.length <= 12, 'cards at first: ' + overview.lay.boxes.length);
  assert.equal(overview.view.root.cols, 1);
  checkGeometry(overview.view.root);
  checkLinks(overview.lay);
  checkClear(overview.lay);
  // every top container open: a long flow, set in columns
  const first = net(model, Object.assign(ui(), { level: 2 }));
  assert.ok(first.view.root.cols >= 2, 'the entry flow of PLUMB is long: columns ' + first.view.root.cols);
  assert.ok(first.lay.width > first.lay.height, first.lay.width + ' x ' + first.lay.height);
  checkGeometry(first.view.root);
  checkLinks(first.lay);
  checkClear(first.lay);
  const state = expandAll(model, 3);
  const view = buildView(model, state);
  const started = Date.now();
  const lay = graphLayout(view, model, { free: true, moved: new Map() });
  const took = Date.now() - started;
  assert.ok(took < 2500, 'layout stays interactive: ' + took + ' ms');
  assert.ok(lay.boxes.length > 500, 'boxes: ' + lay.boxes.length);
  checkGeometry(view.root);
  checkLinks(lay);
  t.diagnostic(overview.lay.boxes.length + ' cards at first; level 2: ' + first.lay.boxes.length + ' cards in ' + first.view.root.cols + ' columns, ' + first.lay.width + ' x ' + first.lay.height + ' px; three levels open: ' + lay.boxes.length + ' cards, ' + lay.links.length + ' links, ' + lay.width + ' x ' + lay.height + ' px, ' + took + ' ms');
});
