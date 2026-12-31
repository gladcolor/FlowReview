'use strict';
// A changed function step by step (media/checkflow.js) and the page around it (media/check.js):
// where a value comes from and goes to, which steps are drawn, what a run gave before and after.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const REPO = path.join(__dirname, '..', '..');
const demo = JSON.parse(fs.readFileSync(path.join(REPO, 'tools', 'preview-data', 'check-flow.json'), 'utf8'));
const page = require('./page_stub').openCheck();
const cf = page.FR.checkflow;
const all = (sel) => page.document.querySelectorAll(sel);
const app = () => page.document.getElementById('app');
const text = () => app().textContent;
const button = (label, inside) => (inside || app()).querySelectorAll('button').find((b) => b.textContent === label);
const show = (more) => {
  page.posted.length = 0;
  page.send(Object.assign({ type: 'check', data: demo.result, asked: '', said: '', against: [], compared: {}, meant: [], repeat: false, settings: { language: 'en' } }, more));
};
const card = (name) => all('.cf-card').find((el) => el.getAttribute('data-flow').endsWith('::' + name));

/** ['x = a', 'if x:', '  y = 1', …] with links [from, name, to, change?]. */
function flow(lines, links, change) {
  return {
    key: 'a.py::f', kind: 'function', change: 'changed', file: 'a.py', line: 1, inputs: [{ id: 'in:a', name: 'a', change: null }],
    steps: lines.map((l, i) => ({ id: i, depth: l.length - l.trimStart().length >> 1, text: l.trim(), tag: /^(if|for|while) /.test(l.trim()) ? l.trim().split(' ')[0] : 'step', change: (change || {})[i] || null })),
    links: links.map(([from, name, to, c]) => ({ from, name, to, change: c || null })),
  };
}

test('what a step rests on, and what rests on it: over values, over the test that decides whether it runs, and into a loop', () => {
  const f = flow(['x = a', 'z = 9', 'if x:', '  y = z', 'w = y', 'q = 1'], [['in:a', 'a', 0], [0, 'x', 2], [1, 'z', 3], [3, 'y', 4]]);
  const at = (pick, side) => { const c = cf.chain(f, pick, side || 'both'); return [Array.from(c.up).sort(), Array.from(c.down).sort()]; };
  assert.deepEqual(at({ step: 4 }), [[0, 1, 2, 3, 'in:a'], []]);
  assert.deepEqual(at({ step: 0 }), [['in:a'], [2, 3, 4]], 'the test decides whether the step in it runs');
  assert.deepEqual(at({ from: 'in:a', name: 'a' })[1], [0, 2, 3, 4]);
  assert.deepEqual(at({ step: 5 }), [[], []]);
  const loop = flow(['s = 0', 'for a in a:', '  s = s + a'], [[0, 's', 2], ['in:a', 'a', 1], [1, 'a', 2], [2, 's', 2]]);
  assert.deepEqual(Array.from(cf.chain(loop, { step: 2 }, 'both').up).sort(), [0, 1, 'in:a']);
});

test('a line that is gone is followed in the code as it was, and one that is new only in the code as it is', () => {
  const f = flow(['x = a', 'y = x', 'y = 2'], [['in:a', 'a', 0], [0, 'x', 1, 'removed'], [0, 'x', 2, 'added']], { 1: 'removed', 2: 'added' });
  assert.deepEqual(Array.from(cf.chain(f, { step: 0 }, 'before').down), [1]);
  assert.deepEqual(Array.from(cf.chain(f, { step: 0 }, 'after').down), [2]);
});

test('what a real assistant did: a result that has no value any more is said to have none, not only to be another', () => {
  const live = JSON.parse(fs.readFileSync(path.join(REPO, 'tools', 'preview-data', 'check-live.json'), 'utf8'));
  show({ data: live.result, asked: live.asked, said: live.report });
  const row = all('.cf-table tr').find((tr) => tr.textContent.startsWith('effect4.375'));
  assert.match(row.textContent, /None! no value any more$/);
  assert.match(text(), /the same call has no value any more for effect \(4\.375 → None\)/);
  assert.match(text(), /without executing effect = round/);
  // the first thing the page says is what the run showed, and the step that came to it
  assert.match(all('.ov-about')[0].textContent, /^The same call has no value any more for effect \(4\.375 → None\)\. Nothing wrong was found by reading/);
  assert.deepEqual(all('.ov-about code').map((c) => c.textContent), ['effect']);
  assert.match(text(), /ran before \(1×\), not now/);
  assert.match(all('.ov-foot')[0].textContent, /the runs that were kept; no model was asked, and the check itself ran nothing/);
  button('What was said about it').click();
  assert.match(text(), /looked up in what the run on this code gave\. 0 found, 0 not, 2 too short to tell/);
  button('Close').click();
  show({});
});

test('only what changed: the steps it is in are kept, the rest folds, and a fold of one step is the step', () => {
  const lines = ['a1 = 1', 'a2 = 2', 'if a:', '  b = 1', '  c = 2', 'd = 3', 'e = 4', 'g = 5'];
  const f = flow(lines, [], { 4: 'changed' });
  const said = (view) => cf.rows(f, Object.assign({ side: 'both', only: true }, view)).map((r) => (r.fold ? r.fold.map((s) => s.id) : r.step.id));
  assert.deepEqual(said({}), [[0, 1], 2, 3, 4, [5, 6, 7]]);
  assert.deepEqual(said({ open: { 5: true } }), [[0, 1], 2, 3, 4, 5, 6, 7]);
  assert.deepEqual(said({ lit: [6] }), [[0, 1], 2, 3, 4, 5, 6, 7]);
  assert.equal(said({ only: false }).length, lines.length);
});

test('lanes: two values never lie on each other, and those that do not fit are counted, not dropped without a word', () => {
  const n = 12;
  const lines = Array.from({ length: n * 2 }, (_, i) => 'v' + i + ' = 1');
  const f = flow(lines, Array.from({ length: n }, (_, i) => [i, 'v' + i, n * 2 - 1 - i]));
  const at = new Map(lines.map((_, i) => [i, i]));
  const plan = cf.lanes(f, at, 'both', null);
  assert.equal(plan.wires.length + plan.over, n);
  assert.ok(plan.over > 0);
  for (const a of plan.wires) for (const b of plan.wires) if (a !== b && a.lane === b.lane) assert.ok(a.bottom <= b.top || b.bottom <= a.top, a.name + ' lies on ' + b.name);
  const lit = new Set(f.links.map((k) => k.from + '|' + k.name + '|' + k.to));
  assert.equal(cf.lanes(f, at, 'both', lit).over, 0, 'what is lit is always drawn');
});

test('two lines word by word, two long values from where they differ, a change as a share', () => {
  assert.deepEqual(cf.apart('round(x, 1)', 'round(x, 2)'), [['round(x, ', 0], ['1', -1], ['2', 1], [')', 0]]);
  assert.deepEqual(cf.apart('same', 'same'), [['same', 0]]);
  const joined = (a, b, side) => cf.apart(a, b).filter((p) => p[1] === 0 || p[1] === side).map((p) => p[0]).join('');
  const a = 'median(train, column) + shift(a, b)';
  const b = 'median(train + test, column) + shift(b)';
  assert.deepEqual([joined(a, b, -1), joined(a, b, 1)], [a, b]);
  const long = '[' + '1.25, '.repeat(60);
  const [x, y] = cf.around(long + '3.5]', long + '4.5]', 60);
  assert.ok(x.length <= 61 && x.includes('3.5]') && y.includes('4.5]') && x.startsWith('…'));
  assert.equal(cf.around('a', 'a', 60), null);
  assert.deepEqual([cf.share(1 / 3), cf.share(-0.0305), cf.share(-0.375)], ['+33%', '−3.1%', '−38%']);
});

test('the page: what it gave, what steers it and each function, before what is only to be looked at', () => {
  show();
  assert.deepEqual(all('.ov-sec').map((s) => s.getAttribute('id')), ['gave', 'steers', 'flows', 'look', 'changed', 'touched']);
  const rows = all('#gave tbody tr').map((r) => r.children.map((c) => c.textContent));
  assert.deepEqual(rows[0].slice(0, 3), ['n_test', '8', '5']);
  assert.match(rows[0][3], /−38%/);
  assert.ok(all('#steers tbody tr').some((r) => /TEST_EVERY.*3.*5/.test(r.textContent)));
  assert.equal(all('.cf-card').length, demo.result.flows.length);
  assert.match(card('impute_missing').textContent, /AI/, 'a sentence an assistant wrote says so');
});

test('a step that is pressed lights what it rests on and where it goes; a parameter does it from its row; Escape lets go', () => {
  show();
  const steps = () => card('impute_missing').querySelectorAll('.cf-row');
  const row = (n) => steps().find((r) => r.getAttribute('data-step') === String(n));
  assert.match(card('impute_missing').querySelector('.cf-told').textContent, /^2 of 7 steps differ\.$/);
  assert.ok(row(3).querySelector('.cf-pick').click());
  assert.ok(row(3).classList.contains('at') && row(2).classList.contains('up') && row(4).classList.contains('down'));
  assert.match(card('impute_missing').querySelector('.cf-told').textContent, /^rests on 3 steps and on /);
  card('impute_missing').dispatchEvent({ type: 'keydown', key: 'Escape', stopPropagation() {} });
  assert.ok(!all('.cf-row.at').length);
  const digits = all('#steers tbody tr').find((r) => /^digits/.test(r.textContent));
  assert.ok(digits.querySelector('button').click());
  assert.ok(card('impute_missing').querySelectorAll('.cf-chip').find((c) => c.getAttribute('data-input') === 'in:digits').classList.contains('at'));
});

test('what a person can say: a finding is meant or is to be repaired, all of it has been seen, a run is to be repeated', () => {
  show();
  const look = all('.ck-item.look')[0];
  assert.ok(button('It is meant', look).click());
  const { id } = page.posted.at(-1);
  assert.deepEqual(page.posted.at(-1), { type: 'meant', id, on: true });
  assert.ok(button('Have it repaired…', look).click());
  assert.deepEqual(page.posted.at(-1), { type: 'repair', id });
  show({ meant: [id] });
  assert.equal(all('#look .ck-item').length, demo.result.counts.look - 1);
  assert.equal(all('#meant .ck-item').length, 1);
  assert.ok(button('Take that back').click());
  assert.deepEqual(page.posted.at(-1), { type: 'meant', id, on: false });
  // when nothing is open that could be repaired, the first thing to press is that it was seen
  const ids = demo.result.findings.filter((f) => f.level !== 'unseen').map((f) => [f.kind, f.function || f.file || '', f.name || '', f.text].join('|'));
  show({ meant: ids, data: Object.assign({}, demo.result, { stands: 'x' }) });
  assert.equal(button('Have it repaired…', all('.ck-head')[0]), undefined);
  assert.ok(button('I have seen this').classList.contains('primary'));
  assert.ok(button('I have seen this').click());
  assert.deepEqual(page.posted.at(-1), { type: 'seen', stands: 'x' });
  assert.ok(button('Run it again…').click());
  assert.equal(page.posted.at(-1).type, 'rerun');
  const box = all('#gave input')[0];
  assert.ok(box.click());
  assert.deepEqual([page.posted.at(-1).type, page.posted.at(-1).on], ['repeat', true]);
  show({ canRepeat: false });
  assert.equal(all('#gave input').length, 0, 'not offered where the folder is not trusted');
});

test('a tick stands only where nothing speaks against it', () => {
  const ticks = (checks) => {
    const data = structuredClone(demo.result);
    Object.assign(data.flows[0], { checks });
    show({ data });
    return all('.cf-card')[0].querySelectorAll('.cf-checks li').map((el) => el.textContent);
  };
  assert.deepEqual(ticks([{ id: 'set', count: 4, bad: 0, left: [] }, { id: 'back', count: 0, bad: 0, left: [] }]), ['✓every name is set before it is read (4)']);
  assert.deepEqual(ticks([{ id: 'read', count: 4, bad: 1, left: [] }]), ['!not read by any later step: 1']);
  assert.deepEqual(ticks([{ id: 'read', count: 4, bad: 0, left: ['a', 'b'] }]), ['–not read by any later step: a, b']);
  assert.equal(ticks([]).length, 0);
});

test('the same number given in the same way at several steps is one line; pictures of both sides stand beside each other', () => {
  const data = structuredClone(demo.result);
  const f = data.flows.find((x) => x.steps.some((s) => s.gave && s.gave.values.length));
  const axis = (row) => ({ kind: 'setting', name: 'axis', of: 'mean', before: null, after: '2', change: 'added', reaches: true, row });
  f.parameters = [axis(0), axis(1), Object.assign(axis(1), { after: '1' })];
  const step = f.steps.find((s) => s.gave && s.gave.values.length);
  step.gave = { before: { times: 1 }, after: { times: 1 }, state: 'different', values: [{ name: 'image', before: { text: 'a', type: 'uint8', shape: [2, 2], picture: 'p1' }, after: { text: 'a', type: 'uint8', shape: [2, 2], picture: 'p2' }, differs: true }] };
  data.ran.pictures = { p1: 'AAAA', p2: 'BBBB' };
  show({ data });
  const rows = all('#steers tbody tr').map((el) => el.textContent).filter((s) => s.startsWith('axis'));
  assert.equal(rows.length, 2);
  assert.match(rows[0], /given to mean\(\) in \w+, at 2 steps, has a part/);
  assert.doesNotMatch(rows[1], /steps/);
  const value = all('.cf-value').find((el) => el.classList.contains('seen'));
  assert.deepEqual(value.querySelectorAll('img').map((el) => el.getAttribute('src')), ['data:image/png;base64,AAAA', 'data:image/png;base64,BBBB']);
  assert.equal(value.querySelectorAll('.cf-to').length, 1);
});

test('the host and the page mean the same finding', () => {
  const Module = require('node:module');
  const load = Module._load;
  Module._load = function (name, ...rest) { return name === 'vscode' ? {} : load.call(this, name, ...rest); };
  const { idOf } = require('../../src/check');
  Module._load = load;
  show();
  all('.ck-item.look').forEach((el, i) => {
    button('It is meant', el).click();
    assert.equal(page.posted.at(-1).id, idOf(demo.result.findings.filter((f) => f.level === 'look')[i]));
  });
});

test('what it is compared with is said: a commit, or the moment it was seen', () => {
  show({ data: Object.assign({}, demo.result, { since: { ref: 'abc', commit: 'abcdef0123', moment: 'seen', at: '2026-12-30T10:00:00Z' } }) });
  assert.match(text(), /What changed since you last said you had seen it \(/);
  show({ data: Object.assign({}, demo.result, { until: { ref: 'abc', commit: 'abcdef0123456789' } }), compared: { until: 'two' } });
  for (const label of ['It is meant', 'Have it repaired…', 'I have seen this', 'Run it again…']) assert.equal(button(label), undefined, label);
});

test('every word of the flow is there in Chinese', () => {
  const source = fs.readFileSync(path.join(REPO, 'media', 'checkflow.js'), 'utf8') + fs.readFileSync(path.join(REPO, 'media', 'check.js'), 'utf8');
  const said = new Set(Array.from(source.matchAll(/\bt\((?:'((?:[^'\\]|\\.)+)'|"([^"]+)")/g), (m) => (m[1] || m[2]).replace(/\\'/g, "'")));
  for (const m of source.matchAll(/ \? '([^'\\]+)' : '([^'\\]+)'\)/g)) if (/\bt\([^()]*$/.test(source.slice(Math.max(0, m.index - 60), m.index))) { said.add(m[1]); said.add(m[2]); }
  for (const m of (/const MOMENT = \{([^}]+\}[^}]+\}[^}]+\}[^}]*)\}/.exec(source)[1]).matchAll(/: '([^']+)'/g)) said.add(m[1]);
  for (const m of /const SAID = \{([^;]+)\};/.exec(source)[1].matchAll(/'([^']+)'/g)) said.add(m[1]);
  assert.ok(said.size > 105, 'the words were found: ' + said.size);
  page.FR.setLanguage('zh');
  const missing = Array.from(said).filter((s) => page.FR.t(s) === s);
  page.FR.setLanguage('en');
  assert.deepEqual(missing, []);
});

test('without a run the page offers to make one on both versions, and shows what a test got on each side', () => {
  const none = (ran) => Object.assign({}, demo.result, { ran: Object.assign({}, demo.result.ran, { before: null, after: null, result: [], moved: [], written: [] }, ran) });
  show({ data: none({ beside: { kind: 'test', tests: ['tests/test_a.py::TestA.test_b', 'tests/test_a.py::test_c'] } }) });
  assert.match(text(), /Nearest to the change: TestA\.test_b, test_c\. Run on both versions/);
  assert.doesNotMatch(text(), /Nothing comes out otherwise/);
  show({ data: Object.assign({}, demo.result, { ran: Object.assign({}, demo.result.ran, { alike: true }) }) });
  assert.match(text(), /Nothing comes out otherwise in this call/);
  assert.doesNotMatch(text(), /came with the change/);
  show({ data: Object.assign({}, demo.result, { ran: Object.assign({}, demo.result.ran, { alike: true, unsteady: ['a.py::f'], own: 'added' }) }) });
  assert.match(text(), /But for that, nothing comes out otherwise in this call/);
  assert.match(text(), /This test came with the change: whoever wrote the change wrote it to pass/);
  show({ data: none({ beside: { kind: 'test', tests: ['tests/test_a.py::TestA.test_b', 'tests/test_a.py::test_c'] } }) });
  assert.ok(button('Run it before and after…').classList.contains('primary'));
  assert.ok(button('Run it before and after…').click());
  assert.deepEqual(page.posted.at(-1), { type: 'beside' });
  // no test, no run: a run recorded from here is made on both versions
  show({ data: none({ beside: null }) });
  assert.match(text(), /the call is made on this code and on the version before/);
  assert.equal(button('Run it before and after…'), undefined);
  // a run on this code only
  const after = Object.assign({}, demo.result.ran.after, { test: true, entry: 'tests/test_a.py::test_c' });
  show({ data: none({ after, beside: { kind: 'run', run: after.runId } }) });
  assert.ok(button('Run the version before too…').click());
  assert.deepEqual(page.posted.at(-1), { type: 'beside' });
  // both: an array by its mean, and a test that never passed says so once
  const array = (mean) => ({ text: 'float32 array 3x4', shape: [3, 4], type: 'float32', stats: { min: 0, max: 9, mean } });
  const failed = { status: 'failed', error: "AttributeError: no attribute 'float'. It was removed." };
  show({ data: none({ after: Object.assign({}, after, failed), before: Object.assign({}, after, { runId: 'r_0' }, failed), unsteady: ['a.py::f'],
    result: [{ name: 'out', before: array(2), after: array(1), differs: true, by: -0.5, of: 'mean' }] }) });
  assert.match(text(), /The test test_c, run on the version before the change/);
  assert.match(text(), /does not pass on either version, for the same reason: AttributeError: no attribute 'float'\./);
  assert.doesNotMatch(text(), /The run on this code failed/);
  assert.match(text(), /What the test got/);
  assert.match(all('.cf-table tr').find((tr) => tr.textContent.startsWith('out')).textContent, /mean.*50%$/);
  assert.match(text(), /something else each time it is run, on the same code too \(f\)/);
  // an assistant that makes the test expect what its change gives: the old code is not what is broken
  show({ data: none({ after, before: Object.assign({}, after, { runId: 'r_0', status: 'failed', error: 'AssertionError: 4.375 is not None' }), own: 'changed',
    result: [{ name: 'got.effect', before: { text: '4.375' }, after: { text: 'None' }, differs: true, empty: true }] }) });
  assert.match(text(), /This test was edited with the change/);
  assert.match(text(), /passes on this code and not on the version before the change: AssertionError: 4\.375 is not None/);
  assert.doesNotMatch(text(), /The run from before failed/);
  show({});
});
