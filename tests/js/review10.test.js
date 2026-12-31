'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { page, setup } = require('./scenario_host');
const find = s => page.insp().querySelector(s);
const act = s => find('[data-act=' + s + ']');
function show(bundle, node, language = 'en') {
  page.show(bundle, language);
  page.actions.select(node, { key: null });
  page.actions.setTab('step');
  assert.deepEqual(page.errors(), []);
}
test.afterEach(() => {
  for (const key of Object.keys(require.cache)) if (/[\\/]src[\\/]/.test(key)) delete require.cache[key];
});

test('the source is visible and changing scenarios preserves the displayed run until cleared', async t => {
  const { panel, node, send, record, id } = await setup(t);
  record('--run-id', 'second', '--call-json', '[2]');
  await send('addScenario', { run: 'second', title: 'second', reach: [] });
  const other = panel.bundle.scenarios.find(s => s.id !== id).id;
  await send('addRequest', { target: 'node:' + node, content: 'change', plan: { scenarios: [id, other] } });
  const request = panel.bundle.reviews[0].id;
  show(panel.bundle, node, 'zh');
  assert.match(find('.rq-plan').textContent, /来自场景.*trial/);
  show(panel.bundle, node);
  act('plan-change').click();
  find('.editing [data-scenario=' + id + ']').click();
  act('plan-save').click();
  const change = page.posted.at(-1);
  assert.equal(change.plan.before, 'basis');
  await panel.onMessage(change);
  assert.equal(panel.bundle.requests[request].plan.separate, true);
  show(panel.bundle, node);
  act('plan-change').click();
  find('.editing select').value = '';
  act('plan-save').click();
  await panel.onMessage(page.posted.at(-1));
  assert.equal(panel.bundle.requests[request].plan.beforeRun, 'second');
  show(panel.bundle, node, 'zh');
  assert.match(find('.rq-plan').textContent, /来自场景.*second/);
});

test('the plan form does not offer an imported run without the required source digest', async t => {
  const { panel, node } = await setup(t);
  const runs = panel.bundle.runs;
  runs.push({ ...runs[0], runId: 'foreign', origin: 'import', codeVersion: {} });
  show(panel.bundle, node);
  assert.doesNotMatch(find('.plan-new').textContent, /foreign/);
});

test('a malformed canvas call cannot become a valid default call', async t => {
  const { panel, root } = await setup(t);
  const recorder = require('../../src/record');
  for (const text of ['{"args":false}', '{"kwargs":null}', '{"args":[],"unexpected":1}', '{"n":1e500}']) {
    await assert.rejects(recorder.build(panel.host, root, panel.bundle.snapshot.entry, text), /arguments|number/);
  }
});

test('an unfit run is not described as gone or explained in English in Chinese', () => {
  const data = structuredClone(require('../../tools/preview-data/demo-plan-scenarios.json'));
  const plan = data.bundle.requests[data.ids.request].plan;
  Object.assign(plan.items[1], { state: 'unfit', ok: false, reason: 'the saved call or starting folder has changed' });
  Object.assign(plan.items[2], { state: 'no-before', ok: false });
  for (const lang of ['en', 'zh']) {
    show(data.bundle, data.ids.median, lang);
    assert.doesNotMatch(find('.rq-plan').textContent, lang === 'en' ? /run from before is gone/ : /the saved call/);
  }
});

test('every open item has Chinese text in both summaries', () => {
  page.show(require('../../tools/preview-data/demo-plan-scenarios.json').bundle, 'zh');
  const open = page.FR.Inspector.prototype.openItems;
  const groups = { before: ['unfit', 'missing'], after: ['waiting', 'none', 'failed', 'imported',
    'other-input', 'unproven', 'not-reached', 'stale', 'analysis-failed', 'no-before'],
    change: ['asked', 'handed', 'reported', 'nearby', 'lost'], scenario: ['removed', 'damaged',
      ...Object.keys(page.FR.scenarioWords)], rule: ['removed', ...Object.keys(page.FR.ruleWords)],
    check: ['removed', ...Object.keys(page.FR.checkWords)] };
  const items = Object.entries(groups).flatMap(([kind, states]) => states.map(state => ({ kind, state })));
  for (const past of [true, false]) assert.doesNotMatch(open(items, past).textContent, /[a-zA-Z]/);
});

test('an effect labels script exits and warns when the recorded code is stale', () => {
  const data = structuredClone(require('../../tools/preview-data/demo-plan-scenarios.json'));
  const st = data.bundle.requests[data.ids.request];
  st.effect.stale = true;
  st.effect.result = { state: 'same', kind: 'exit', before: '0', after: '0' };
  for (const lang of ['en', 'zh']) {
    show(data.bundle, data.ids.median, lang);
    assert.match(page.insp().textContent, lang === 'en' ? /exit code/ : /退出码/);
    assert.match(find('.rq-effect').textContent, lang === 'en' ? /earlier source/ : /旧版源码/);
  }
});

test('press cannot claim a hidden input with type checkbox when an ancestor is aria-hidden', () => {
  page.show(require('../../tools/preview-data/demo-step.json').bundle, 'en');
  const parent = page.document.createElement('div');
  parent.setAttribute('aria-hidden', 'true');
  page.insp().appendChild(parent);
  const el = page.document.createElement('input');
  el.type = 'checkbox';
  el.setAttribute('data-act', 'hidden-pick');
  parent.appendChild(el);
  page.send({ type: 'press', act: 'hidden-pick' });
  assert.equal(page.posted.at(-1).done, false);
});
