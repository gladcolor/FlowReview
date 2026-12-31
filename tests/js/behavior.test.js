'use strict';
// Read as behaviour: a step that has words for what it does shows them first
// and its code under them. And the change loop's states, as the canvas names them.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { Model, buildView } = require('../../media/view.js');
require('../../media/net.js');
const { graphLayout } = require('../../media/graph.js');
const FR = globalThis.FR;

const DATA = path.join(__dirname, '..', '..', 'tools', 'preview-data');
const loop = JSON.parse(fs.readFileSync(path.join(DATA, 'demo-loop.json'), 'utf8'));

function ui(more) {
  return Object.assign({ expanded: new Set(), collapsed: new Set(), level: null, focus: null, trail: [] }, more || {});
}

function lay(read) {
  const model = new Model(loop.bundle);
  const view = buildView(model, ui({ level: 2 }));
  return { model, view, lay: graphLayout(view, model, { free: true, moved: new Map(), bus: true, read }) };
}

test('read as behaviour: a statement with a caption shows the caption first; calls and stages keep their names', () => {
  const { lay: g } = lay('behavior');
  const by = (label) => g.boxes.find((b) => b.node.label === label);
  const stmt = by('rows = []');
  assert.equal(stmt.node.titleBasis, 'ai', 'an assistant said what it does');
  assert.equal(stmt.swap, true);
  const call = by('read_rows');
  assert.ok(call.node.title, 'the call has its function\'s docstring');
  assert.equal(call.swap, false, 'a call is known by the name of what it calls');
  const head = g.boxes.find((b) => b.kind === 'flowbox');
  assert.equal(head.swap, false);
  // a step that says nothing shows its code, as before
  const bare = g.boxes.find((b) => b.kind !== 'flowbox' && b.kind !== 'arm' && !b.node.title && b.node.kind !== 'group');
  assert.ok(bare && bare.swap === false);
  const swapped = g.boxes.filter((b) => b.swap);
  assert.ok(swapped.length >= 5, 'captioned statements on screen: ' + swapped.length);
  assert.ok(swapped.every((b) => !/^[A-Za-z_][\w.]*$/.test(b.node.label)), 'only labels that are code');
});

test('read as code: nothing changes places, and the cards are sized for what they show', () => {
  const a = lay('behavior').lay;
  const b = lay('code').lay;
  assert.ok(b.boxes.every((v) => !v.swap));
  assert.equal(a.boxes.length, b.boxes.length);
  const long = (g) => g.boxes.find((v) => v.node.label.startsWith('for (index, row) in enumerate'));
  // the caption is longer than the code line: the card that leads with it is at least as wide
  assert.ok(long(a).swap && long(a).w >= long(b).w, long(a).w + ' >= ' + long(b).w);
  // without a reading mode (older callers) it is code first
  const model = new Model(loop.bundle);
  const plain = graphLayout(buildView(model, ui({ level: 2 })), model, { free: true, moved: new Map(), bus: true });
  assert.ok(plain.boxes.every((v) => !v.swap));
});

test('the change loop: every state a request can be in has words, and the demo shows a request that got there', () => {
  const states = ['asked', 'handed', 'reported', 'nearby', 'changed', 'observed', 'accepted', 'withdrawn', 'lost'];
  for (const s of states) assert.ok(FR.requestWords[s], 'words for ' + s);
  assert.deepEqual(FR.requestOpen.slice().sort(), states.filter((s) => s !== 'accepted' && s !== 'withdrawn').sort());
  const reqs = loop.bundle.reviews.filter((r) => r.kind === 'request');
  assert.equal(reqs.length, 2);
  const mine = reqs.find((r) => r.author.startsWith('human:'));
  const st = loop.bundle.requests[mine.id];
  assert.equal(st.state, 'observed', 'asked, handed on, changed in the source, and seen in a run');
  assert.equal(st.handoff.to, 'codex');
  assert.equal(st.report.by, 'ai:codex');
  assert.ok(st.observedIn.indexOf('r_demo_v1') >= 0, 'the run that was on record saw the step');
  assert.deepEqual(st.since.steps.map((s) => s.id), [mine.target.id], 'nothing else differs from the graph it was asked on');
  // a behaviour accepted on the same step is kept as a check, and was run again on the code as it is now
  const kept = loop.bundle.checks;
  assert.equal(kept.length, 1);
  assert.equal(kept[0].node.id, mine.target.id);
  assert.equal(kept[0].state, 'pass');
  assert.deepEqual(kept[0].lastRun.diffs, []);
  // the check made again says that the check holds; what the change did is seen in runs somebody set up
  assert.ok(st.observedIn.indexOf(kept[0].lastRun.runId) < 0, 'a check run again is not what the change is seen in');
  assert.ok(loop.bundle.runs.some((r) => r.runId === kept[0].lastRun.runId && r.madeFor && r.madeFor.kind === 'check'), 'it is still in the list of runs');
  for (const s of ['pass', 'fail', 'not-reached', 'error', 'stale', 'not-run']) assert.ok(FR.checkWords[s], 'words for a check that is ' + s);
  // the step it is about: its code is no longer what it was when the change was asked for
  const node = loop.bundle.snapshot.nodes.find((n) => n.id === mine.target.id);
  assert.notEqual(mine.anchor.code, node.code);
  assert.match(mine.anchor.code, /train \+ test/);
  assert.doesNotMatch(node.code, /train \+ test/);
  // what an assistant proposed is a proposal, and nothing has come of it
  const theirs = reqs.find((r) => r.author.startsWith('ai:'));
  assert.equal(theirs.proposed, true);
  assert.equal(loop.bundle.requests[theirs.id].state, 'asked');
  // what the assistant is given names the step, what flows through it and what is settled
  assert.match(loop.brief, /## The change that is asked for/);
  assert.match(loop.brief, /Settled by a person/);
});

test('what a change did to the values: the steps that moved between a run before and a run after, each related to the change', () => {
  const model = new Model(loop.bundle);
  const mine = loop.bundle.reviews.find((r) => r.kind === 'request' && r.author.startsWith('human:'));
  const eff = loop.bundle.requests[mine.id].effect;
  assert.ok(eff && !eff.missing, 'a run of the graph it was asked on and a run of this one are on record');
  assert.equal(eff.before.runId, 'r_demo_v2');
  assert.equal(eff.before.graphVersion, mine.graphVersion);
  assert.equal(eff.after.graphVersion, loop.bundle.graphVersion);
  // the step that was asked about, with the value that moved
  const hit = eff.moved.filter((m) => m.relation === 'target');
  assert.deepEqual(hit.map((m) => m.id), [mine.target.id]);
  assert.deepEqual(hit[0].values, [{ name: 'medians', before: "{'dose': 1.875}", after: "{'dose': 2.0}" }]);
  // everything else that moved follows from it on the graph: nothing is unexplained
  assert.ok(eff.moved.length >= 10);
  assert.ok(eff.moved.every((m) => m.relation === 'target' || m.relation === 'follows'), eff.moved.map((m) => m.relation).join());
  assert.equal(eff.counts.elsewhere, 0);
  // each is a step of this graph the reader can go to, and whole functions are not listed beside their steps
  for (const m of eff.moved) assert.ok(model.node(m.id) && m.kind !== 'entry', m.label);
  // one group for each function
  const groups = eff.moved.map((m) => m.in + '|' + m.file).filter((g, i, all) => i === 0 || all[i - 1] !== g);
  assert.equal(new Set(groups).size, groups.length, groups.join(' '));
  // long values are cut to the part that differs
  for (const m of eff.moved) for (const v of m.values) assert.ok(String(v.before).length <= 100 && String(v.after).length <= 100, v.name);
  assert.equal(eff.result.state, 'different');
  // the run after is one the reviewer recorded on the new code, started exactly as the run before was.
  // The runs a check and a rule made are newer, and are not what the change is read from.
  assert.equal(eff.after.runId, 'r_demo_after');
  assert.equal(eff.after.madeFor, null);
  assert.ok(loop.bundle.runs.some((r) => r.madeFor && r.startedAt > eff.after.startedAt), 'a replay came later');
  assert.equal(eff.sameCall, true);
  assert.deepEqual(eff.callDiffers, []);
  // a step that writes nothing is not one of which too little was recorded
  assert.ok(eff.counts.noValues > 0 && eff.counts.notComparable < eff.counts.noValues);
  // steps the change has nothing to do with recorded the same
  assert.ok(eff.counts.same >= 20);
  // a request whose step is as it was says nothing of the kind
  const theirs = loop.bundle.reviews.find((r) => r.kind === 'request' && r.author.startsWith('ai:'));
  assert.equal(loop.bundle.requests[theirs.id].effect, undefined);
});

test('three requests made between the same two runs: whose step each change is, what each moved, and what was left on disk', () => {
  const three = JSON.parse(fs.readFileSync(path.join(DATA, 'demo-three.json'), 'utf8'));
  const b = three.bundle;
  const model = new Model(b);
  const [fit, guard, round] = three.ids.requests.map((id) => b.requests[id]);
  const [fitId, guardId, roundId] = three.ids.requests;
  for (const st of [fit, guard, round]) assert.equal(st.state, 'observed');

  // five steps differ from the graph they were asked on; each request says which are its own and whose the others are
  const marks = (st) => st.since.steps.map((s) => (s.own ? 'own' : (s.by || []).join()));
  assert.deepEqual(marks(fit), [guardId, guardId, guardId, 'own', roundId]);
  assert.deepEqual(marks(guard), ['own', 'own', 'own', fitId, roundId]);
  assert.deepEqual(marks(round), [guardId, guardId, guardId, fitId, 'own']);
  assert.deepEqual(fit.since.others.map((o) => o.id).sort(), [guardId, roundId].sort());

  // the guard was observed, and the branch it added was never taken: its two steps were not reached by a run
  assert.equal(guard.since.unreached, 2);
  assert.deepEqual(guard.since.steps.filter((s) => s.reached === false).map((s) => s.label), ['then', 'continue']);
  assert.equal(fit.since.unreached, 0, 'steps that are another request\'s are theirs to answer for');
  assert.equal(round.since.unreached, 0);

  // one run from before and one from after answer for all three: the same twenty steps moved for each
  // (three of them only after their first execution, which is why every execution is compared)
  for (const st of [fit, guard, round]) {
    assert.equal(st.effect.moved.length, 20);
    assert.equal(st.effect.moved.filter((m) => m.values.some((v) => v.later)).length, 3);
    assert.equal(st.effect.together.length, 2);
    assert.equal(st.effect.sameCall, true);
    assert.equal(st.effect.counts.elsewhere, 0);
    for (const m of st.effect.moved) assert.ok(model.node(m.id), m.label);
  }
  const kinds = (st) => {
    const out = {};
    for (const m of st.effect.moved) out[m.relation] = (out[m.relation] || 0) + 1;
    return out;
  };
  // the fit is upstream of nearly everything; the rounding is at the very end; the guard changed nothing in this run
  // the step of the rounding follows from the fit as well as being changed for its own request: said as both
  assert.deepEqual(kinds(fit), { target: 1, follows: 18, other: 1 });
  assert.deepEqual(kinds(guard), { changed: 1, follows: 9, other: 10 });
  assert.deepEqual(kinds(round), { target: 1, follows: 2, other: 17 });
  assert.equal(fit.effect.moved.filter((m) => m.relation === 'follows' && m.theirStep).length, 1);
  assert.equal(guard.effect.target.state, 'same', 'the loop recorded what it recorded before');
  // a step of another request is named as theirs, and so is what only their step leads to
  const theirs = round.effect.moved.filter((m) => m.relation === 'other');
  assert.ok(theirs.every((m) => m.by.length && m.by.every((id) => id === fitId || id === guardId)));
  assert.deepEqual(theirs.filter((m) => m.theirStep).map((m) => m.id).sort(), [three.ids.median, three.ids.guard].sort());
  // where another request leads to the step too, the value is not this change alone, and that is said
  const hit = round.effect.moved.find((m) => m.relation === 'target');
  assert.deepEqual(hit.also.slice().sort(), [fitId, guardId].sort());
  assert.equal(fit.effect.moved.find((m) => m.relation === 'target').also, undefined, 'nothing else leads to the fit');

  // on disk: the outputs of the recorded run say where they came from; the folder the assistant left does not
  const disk = fit.files;
  assert.deepEqual(disk.source, ['analysis/impute.py', 'analysis/stats.py']);
  assert.equal(disk.count, 8);
  assert.equal(disk.open, 4);
  assert.ok(disk.added.every((f) => f.startsWith('outputs/request-verification/')) && disk.added.length === 4, disk.added.join());
  assert.deepEqual(Object.keys(disk.byRun).sort(), disk.changed.slice().sort());
  assert.ok(Object.values(disk.byRun).every((r) => r === 'r_three_after'));
  // and the run itself says what it read and wrote
  const after = b.runs.find((r) => r.runId === 'r_three_after');
  assert.deepEqual(after.files.read, ['data/measurements.csv']);
  assert.equal(after.files.written.length, 4);
});

test('a rule: what a person said must hold between two calls fails on the mistaken code and holds after the change', () => {
  const told = JSON.parse(fs.readFileSync(path.join(DATA, 'demo-rule.json'), 'utf8'));
  // every state a rule can be in has words
  for (const s of ['pass', 'fail', 'not-comparable', 'not-reached', 'error', 'stale', 'not-run']) assert.ok(FR.ruleWords[s], s);

  // 1. stated by a person on two runs that differ in the data only, on the version that lets the test rows in
  const rule = told.bundle.rules[0];
  assert.equal(told.bundle.rules.length, 1);
  assert.equal(rule.id, told.ids.rule);
  assert.equal(rule.node.id, told.ids.median);
  assert.equal(rule.expect, 'same');
  assert.ok(rule.basis.confirmedBy.startsWith('human:'), 'only a person states a rule');
  assert.deepEqual(rule.differs.map((d) => [d.kind, d.name]), [['param', 'data_path']]);
  assert.equal(rule.basis.graphVersion, told.ids.current);
  // it does not hold there, and what is shown are the two values, not their digests
  assert.equal(rule.state, 'fail');
  assert.deepEqual(rule.lastRun.diffs.map((d) => [d.name, d.kind, d.state]), [['medians', 'later', 'different']]);
  const d = rule.lastRun.diffs[0];
  assert.ok(d.a !== d.b && /response/.test(d.a) && /response/.test(d.b) && !/sha256/.test(d.a + d.b), JSON.stringify(d));
  // the comparison the rule was stated under is the one of its two runs, and its step differs there in a later pass only
  assert.deepEqual([told.comparison.a.runId, told.comparison.b.runId], rule.basis.runs);
  const row = told.comparison.nodes.find((n) => n.node === told.ids.median);
  assert.equal(row.state, 'different');
  assert.equal(row.a.outputs.medians.digest, row.b.outputs.medians.digest, 'the first time both recorded the same');
  assert.equal(row.diffs[0].kind, 'later');
  assert.deepEqual(row.diffs[0].last.map((v) => v.repr), [d.a, d.b]);
  // on the canvas the step carries the rule, and a closed card above it says that something inside does not hold
  const model = new Model(told.bundle);
  assert.ok(model.node(rule.node.id), 'the step of the rule is in the graph');
  const top = buildView(model, ui()).root.children;
  const closed = top.find((c) => c.node.label === 'impute_missing');
  const roll = model.rollup(closed.id);
  assert.equal(roll.broken, 1);
  assert.equal(roll.first.broken, rule.node.id, 'and leads to the step');
  assert.ok(roll.total >= 1, 'it counts as something that waits inside');
  assert.equal(model.rollup(top.find((c) => c.node.label === 'analyze').id).broken, 0);

  // 2. after the change an assistant made for the request, the same rule holds, on the graph as it is now
  const kept = loop.bundle.rules[0];
  assert.equal(kept.id, rule.id);
  assert.equal(kept.state, 'pass');
  assert.equal(kept.lastRun.graphVersion, loop.ids.current);
  assert.deepEqual(kept.lastRun.diffs, []);
  // the two runs it made say what they were made for
  const sides = loop.bundle.runs.filter((r) => r.madeFor && r.madeFor.kind === 'rule' && r.madeFor.id === kept.id);
  assert.deepEqual(sides.map((r) => r.madeFor.side).sort(), ['A', 'B']);
  assert.deepEqual(sides.map((r) => r.runId).sort(), kept.lastRun.runs.slice().sort());
  // and nothing kept is broken any more, from the top down
  const after = new Model(loop.bundle);
  assert.equal(after.rollup(after.snapshot.entry.root).broken, 0);
});
