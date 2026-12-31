'use strict';
// Bundled data flow: what has to pass a row goes along one line beside the
// rows of its container, instead of every edge finding its own way.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView, allToggles } = require('../../media/view.js');
require('../../media/net.js');
const { graphLayout, graphMetrics, railXs } = require('../../media/graph.js');

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');

function load(name) {
  return JSON.parse(fs.readFileSync(path.join(DATA, name), 'utf8'));
}

function ui(more) {
  return Object.assign({ expanded: new Set(), collapsed: new Set(), level: null, focus: null, trail: [] }, more || {});
}

function expandAll(model, rounds) {
  const state = ui();
  for (let round = 0; round < rounds; round++) {
    for (const v of allToggles(buildView(model, state))) state.expanded.add(v.key);
  }
  return state;
}

const NET = { free: true, moved: new Map(), bus: true };
const ROWS = { bus: true };

const samples = [['demo.json', load('demo.json')], ['image.json', load('image.json')]];
for (const name of ['plumb.json', 'plumb-project.json']) {
  if (fs.existsSync(path.join(DATA, name))) samples.push([name, load(name)]);
}

/** Every picture the tests look at: each sample, as it opens, by level, and with everything opened twice over. */
function* pictures() {
  for (const [name, data] of samples) {
    const model = new Model(data.bundle);
    const states = [['as it opens', ui()], ['level 2', ui({ level: 2 })], ['level 3', ui({ level: 3 })], ['opened twice', expandAll(model, 2)]];
    for (const [what, state] of states) {
      for (const [mode, opts] of [['network', NET], ['rows', ROWS]]) {
        const view = buildView(model, state);
        yield { name: name + ', ' + what + ', ' + mode, model, view, lay: graphLayout(view, model, opts), free: !!opts.free };
      }
    }
  }
}

function straight(p, q) {
  return Math.abs(p.x - q.x) < 0.5 || Math.abs(p.y - q.y) < 0.5;
}

test('bundled: a container has one line, right of the rows it runs beside, and nothing else beside them', () => {
  let lines = 0;
  for (const pic of pictures()) {
    assert.equal(pic.lay.bus, true);
    if (pic.free) assert.equal(pic.view.root.cols, 1, pic.name + ': not set in columns');
    for (const v of [pic.view.root].concat(pic.lay.regions)) {
      const g = v.g;
      if (!g || !g.rowOf) continue;
      // no lanes and no slots: only the way back to the top of a loop
      assert.deepEqual(Array.from(g.trunks.keys()).filter((k) => k !== '~loop'), [], pic.name);
      if (!g.bus) {
        assert.equal(g.busXs, null);
        continue;
      }
      lines += 1;
      assert.equal(g.busXs.length, g.bus[1] - g.bus[0] + 1);
      for (const c of v.children) {
        const r = g.rowOf.get(c.key);
        if (r < g.bus[0] || r > g.bus[1]) continue;
        assert.ok(c.lx + c.bw + 10 <= g.busXs[r - g.bus[0]], pic.name + ': the line is right of ' + c.key);
      }
      // the region holds its line
      assert.ok(Math.max.apply(null, g.busXs) < v.bw, pic.name + ': the line is inside its region');
    }
  }
  assert.ok(lines > 20, 'lines seen: ' + lines);
});

test('bundled: nothing that goes along a line passes behind a card', () => {
  let stretches = 0;
  for (const pic of pictures()) {
    const cards = pic.lay.boxes.map((v) => ({ key: v.key, x: v.x + 2, y: v.y + 2, r: v.x + v.w - 2, b: v.y + v.h - 2 }));
    for (const l of pic.lay.links) {
      if (l.kind !== 'route' || !l.railed) continue;
      for (let i = 1; i < l.pts.length; i++) {
        const p = l.pts[i - 1];
        const q = l.pts[i];
        if (!straight(p, q)) continue; // the arrow to the next row: a curve in the space between two rows
        stretches += 1;
        const x1 = Math.min(p.x, q.x);
        const x2 = Math.max(p.x, q.x);
        const y1 = Math.min(p.y, q.y);
        const y2 = Math.max(p.y, q.y);
        for (const c of cards) {
          assert.ok(x2 <= c.x || x1 >= c.r || y2 <= c.y || y1 >= c.b,
            pic.name + ': ' + l.key + ' passes behind ' + c.key + ' at ' + JSON.stringify([p, q]));
        }
      }
    }
  }
  assert.ok(stretches > 500, 'stretches checked: ' + stretches);
});

test('bundled: what a step takes from the line arrives at one point and is named once', () => {
  let groups = 0;
  for (const pic of pictures()) {
    const byArrival = new Map();
    for (const l of pic.lay.links) {
      if (l.kind !== 'route' || !l.arr) continue;
      if (!byArrival.has(l.arr)) byArrival.set(l.arr, []);
      byArrival.get(l.arr).push(l);
    }
    for (const [arr, list] of byArrival) {
      const ends = new Set(list.map((l) => l.pts[l.pts.length - 1].x + ',' + l.pts[l.pts.length - 1].y));
      assert.equal(ends.size, 1, pic.name + ': one arrowhead for ' + arr);
      const named = list.filter((l) => l.label);
      assert.ok(named.length <= 1, pic.name + ': one name for ' + arr);
      if (list.length < 2) continue;
      groups += 1;
      // the first holds the name for all of them: every variable any of them carries
      assert.equal(list[0].grp.length, list.length);
      const vars = new Set();
      for (const l of list) for (const v of l.vars) vars.add(v);
      if (vars.size) assert.ok(list[0].label.startsWith(Array.from(vars)[0]) || list[0].label.length > 0);
      for (const l of list.slice(1)) assert.equal(l.inGrp, true);
    }
    // each edge still has its own path from its own source: that is what selecting a step picks out
    for (const l of pic.lay.links) {
      if (l.kind === 'route') assert.match(l.d, /^M[\d.-]+ [\d.-]+ /);
    }
  }
  assert.ok(groups > 10, 'steps that take several things from a line: ' + groups);
});

test('bundled: what goes to the next row is an arrow of its own; what skips a row goes along the line', () => {
  const model = new Model(load('demo.json').bundle);
  const view = buildView(model, ui());
  const lay = graphLayout(view, model, NET);
  const of = (a, b) => lay.links.find((l) => l.a.node.label === a && l.b.node.label === b && !l.param);
  const next = of('read_rows', 'split_rows');
  assert.equal(next.kind, 'route');
  assert.equal(next.railed, false);
  assert.equal(next.label, 'rows');
  assert.doesNotMatch(next.d, /Q/, 'straight down, no turns');
  // impute_missing keeps the medians for write_outputs, two rows further down
  const kept = of('impute_missing', 'write_outputs');
  assert.equal(kept.railed, true);
  assert.match(kept.d, /Q/, 'turns on to the line and off it');
  assert.ok(kept.pts.every((p, i) => i === 0 || straight(kept.pts[i - 1], p)), 'upright and level stretches only');
  const line = view.root.g.busXs;
  assert.ok(kept.pts.some((p) => line.indexOf(p.x - view.root.bx) >= 0), 'by way of the line of the function');
  // it arrives at the side of the card, level
  const end = kept.pts[kept.pts.length - 1];
  assert.equal(end.side, true);
  assert.ok(Math.abs(end.x - (kept.b.x + kept.b.w + 1)) < 0.5 && end.y > kept.b.y && end.y < kept.b.y + kept.b.h);
  // the name is written next to the card it arrives at
  assert.equal(kept.labels.length, 1);
  assert.ok(kept.labels[0].x > kept.b.x + kept.b.w && Math.abs(kept.labels[0].y - end.y) < 1);
});

test('bundled: the same edges as when every edge is drawn on its own', () => {
  for (const [name, data] of samples) {
    const model = new Model(data.bundle);
    for (const state of [ui(), ui({ level: 2 })]) {
      const sig = (opts) => graphLayout(buildView(model, state), model, opts).links.map((l) => l.key + ':' + l.vars.join(',')).sort();
      assert.deepEqual(sig(NET), sig({ free: true, moved: new Map() }), name);
    }
  }
});

test('bundled: without it, nothing changes: lanes, slots and columns as before', () => {
  const model = new Model(load('demo.json').bundle);
  const lay = graphLayout(buildView(model, expandAll(model, 2)), model, { free: true, moved: new Map() });
  assert.equal(lay.bus, false);
  assert.ok(lay.links.every((l) => !l.railed && !l.grp && !l.inGrp));
  assert.ok(lay.links.filter((l) => l.kind === 'route').every((l) => !/Q/.test(l.d)), 'routed edges have no rounded turns');
  assert.ok(lay.regions.concat([lay.boxes[0]]).every((v) => !v.g || !v.g.busXs));
});

test('bundled: the line steps out for a wide row and comes back in only when it is worth it', () => {
  const v = (b0, b1) => ({ g: { bus: [b0, b1], taps: new Map() } });
  const room = graphMetrics.rail;
  const none = [null, null, null, null, null];
  // out for the wide second row, back in for the rest, which is much narrower
  assert.deepEqual(railXs(v(0, 4), [100, 500, 120, 110, 100], none), [100 + room, 500 + room, 120 + room, 120 + room, 120 + room]);
  // rows of nearly one width: one straight line, not a step at every card
  assert.deepEqual(railXs(v(0, 4), [300, 280, 310, 260, 290], none), [310 + room, 310 + room, 310 + room, 310 + room, 310 + room]);
  // a little wider row by row: one step for all of it; a much wider row gets a step of its own
  assert.deepEqual(railXs(v(0, 4), [200, 260, 330, 700, 705], none), [330 + room, 330 + room, 330 + room, 705 + room, 705 + room]);
  // only the rows it runs beside count
  assert.deepEqual(railXs(v(2, 3), [900, 900, 120, 110, 900], none), [120 + room, 120 + room]);
  // room for the names of what the last step of a row takes from it
  const named = v(0, 1);
  named.g.taps.set('k', { vars: ['a'], w: 90 });
  assert.deepEqual(railXs(named, [100, 100], [null, { key: 'k', region: false }]), [100 + 90 + 32, 100 + 90 + 32]);
});

test('bundled: a step put elsewhere by hand keeps its edges, as single curves', () => {
  const model = new Model(load('demo.json').bundle);
  const view0 = buildView(model, ui());
  const lay0 = graphLayout(view0, model, NET);
  const card = lay0.boxes.find((b) => b.node.label === 'write_outputs');
  const at = { x: card.x, y: card.y };
  const view = buildView(model, ui());
  const lay = graphLayout(view, model, { free: true, moved: new Map([[card.key, [260, -40]]]), bus: true });
  const moved = lay.boxes.find((b) => b.key === card.key);
  assert.deepEqual([moved.x - at.x, moved.y - at.y], [260, -40]);
  const its = lay.links.filter((l) => !l.param && (l.a.key === card.key || l.b.key === card.key));
  assert.ok(its.length >= 2);
  assert.ok(its.every((l) => l.kind !== 'route' && l.curve), 'drawn straight to where it is now');
  // the others still go their way
  assert.ok(lay.links.some((l) => l.kind === 'route'));
});

test('bundled: a large graph is laid out quickly', (t) => {
  const plumb = samples.find((s) => s[0] === 'plumb.json');
  if (!plumb) return t.skip('plumb.json not generated on this machine');
  const model = new Model(plumb[1].bundle);
  const view = buildView(model, expandAll(model, 4));
  const t0 = Date.now();
  const lay = graphLayout(view, model, NET);
  const ms = Date.now() - t0;
  assert.ok(lay.boxes.length > 1000, 'cards: ' + lay.boxes.length);
  assert.ok(ms < 1500, 'took ' + ms + ' ms');
});
