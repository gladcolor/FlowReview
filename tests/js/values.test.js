'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView } = require('../../media/view.js');
const values = require('../../media/values.js');
const { graphLayout } = require('../../media/graph.js');

const demo = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'tools', 'preview-data', 'demo.json'), 'utf8'));
const overlay = demo.overlays.r_demo_v2;
const median = demo.ids.median;

function compareCtx() {
  const rowsByNode = new Map();
  for (const r of demo.comparison.nodes) rowsByNode.set(r.node, r);
  return { overlay: null, comparison: demo.comparison, rowsByNode, hasRuns: true };
}

test('a pinned step shows the values the run recorded for it, the last ones when it ran more than once', () => {
  const p = values.panel(median, { overlay, comparison: null, hasRuns: true });
  assert.equal(p.kind, 'values');
  assert.equal(p.head, 'ran 2 times, last values');
  assert.equal(p.rows.length, 1);
  assert.equal(p.rows[0].name, 'medians');
  assert.equal(p.rows[0].a, "{'dose': 1.875, 'response': 21.0}");
  assert.equal(p.rows[0].meta, 'dict · 2');
  assert.equal(p.rows[0].b, null);
  const w = values.width(p);
  assert.ok(w >= values.metrics.minW && w <= values.metrics.maxW);
  const h = values.fit(p, w);
  assert.equal(p.rows[0].own, false, 'a short value sits on the line of its name');
  assert.equal(h, values.metrics.pad * 2 + values.metrics.headH + values.metrics.rowH);
});

test('a long value gets a line of its own and never widens the panel past its limit', () => {
  const split = demo.ids.split;
  const p = values.panel(split, { overlay, comparison: null, hasRuns: true });
  assert.deepEqual(p.rows.map((r) => r.name).sort(), ['test', 'train']);
  assert.equal(p.head, 'ran once');
  const w = values.width(p);
  assert.equal(w, values.metrics.maxW);
  values.fit(p, w);
  assert.ok(p.rows.every((r) => r.own && r.lines === 2));
  assert.match(p.rows[0].meta, /^list · \d+$/);
});

test('without a run there is a note, not a value', () => {
  assert.match(values.panel(median, { overlay: null, comparison: null, hasRuns: true }).note, /Pick a run/);
  assert.match(values.panel(median, { overlay: null, comparison: null, hasRuns: false }).note, /No run record/);
  assert.match(values.panel(median, { overlay: demo.overlays.r_demo_v1, comparison: null, hasRuns: true }).note, /another graph version/);
  const unseen = values.panel('n_not_there', { overlay, comparison: null, hasRuns: true });
  assert.equal(unseen.kind, 'note');
  assert.equal(values.fit(unseen, 240), values.metrics.pad * 2 + values.metrics.rowH);
});

test('while two runs are compared, the panel shows both values where they differ', () => {
  const p = values.panel(median, compareCtx());
  assert.equal(p.kind, 'compare');
  assert.equal(p.cls, 'differs');
  assert.equal(p.head, 'A and B differ');
  assert.deepEqual([p.rows[0].name, p.rows[0].a, p.rows[0].b, p.rows[0].differs], ['medians', "{'dose': 2.0}", "{'dose': 1.875}", true]);
  values.fit(p, 240);
  assert.equal(p.rows[0].lines, 3, 'name, A, B');
  // two long lists look alike where they are cut, so each side also says how long it is
  const early = values.panel(demo.comparison.earliestDifference.node, compareCtx());
  assert.deepEqual([early.rows[0].name, early.rows[0].metaA, early.rows[0].metaB], ['observed', 'list · 15', 'list · 22']);
  // where the two runs agree, the value is shown once
  const same = demo.comparison.nodes.find((r) => r.state === 'same' && r.a && Object.keys(r.a.outputs).length);
  const q = values.panel(same.node, compareCtx());
  assert.equal(q.head, 'A and B agree');
  assert.ok(q.rows.every((r) => r.b === null && !r.differs));
});

test('in the graph, a card with pinned values grows and everything below moves down', () => {
  const model = new Model(demo.bundle);
  const ui = { expanded: new Set(), collapsed: new Set() };
  const plain = buildView(model, ui);
  graphLayout(plain, model);
  const pinned = buildView(model, ui);
  const split = pinned.index.get(demo.ids.split);
  split.vals = values.panel(demo.ids.split, { overlay, comparison: null, hasRuns: true });
  const lay = graphLayout(pinned, model);
  const before = plain.index.get(demo.ids.split);
  assert.equal(split.h, before.h + split.vals.h);
  assert.ok(split.w >= split.vals.w && split.vals.w >= values.metrics.minW);
  assert.equal(split.headH, before.h, 'the header keeps its height; the values hang below it');
  const steps = pinned.root.children;
  const i = steps.indexOf(split);
  assert.ok(steps[i + 1].y >= split.y + split.h + 20, 'the next step starts below the panel');
  assert.equal(steps[i + 1].y - plain.root.children[i + 1].y, split.vals.h);
  // the edge to the next step leaves from under the panel
  const next = lay.links.find((l) => l.a === split && l.b === steps[i + 1]);
  assert.ok(Math.abs(next.pts[0].y - (split.y + split.h)) < 1);
});
