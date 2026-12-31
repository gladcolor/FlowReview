'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { setup, page, entry } = require('./scenario_host');
const find = sel => page.insp().querySelector(sel);
const act = name => find('[data-act=' + name + ']');
const press = label => page.insp().querySelectorAll('button').find(b => b.textContent === label).click();
function show(bundle, node, lang = 'en') {
  page.show(bundle, lang);
  page.actions.select(node, { key: null });
  page.actions.setTab('step');
  assert.deepEqual(page.errors(), []);
}
function choose(select, value) {
  select.value = value;
  select.dispatchEvent({ type: 'change' });
}

test('a replacement says what the last run did, with the mark beside its name', () => {
  const demo = require('../../tools/preview-data/demo-step.json');
  const bundle = JSON.parse(JSON.stringify(demo.bundle));
  const item = bundle.scenarios.find(s => s.state === 'not-known');
  const changed = item.lastRun.notKnown.find(u => u.why === 'changed');
  for (const reached of [true, false]) {
    changed.reached = reached;
    for (const lang of ['en', 'zh']) {
      page.show(bundle, lang);
      page.actions.setTab('runs');
      const row = find('[data-act=sc-accept]').closest('.sc-step');
      assert.match(row.textContent, lang === 'zh' ? /上次运行/ : reached ? /last run reached/ : /last run did not reach/);
      assert.ok(row.querySelector('.sc-name .plan-mark'));
      assert.ok(row.querySelector('.sc-name .node-link'));
    }
  }
});

test('the assistant uses the planned scenario once, keeping unrelated plans', () => {
  const Module = require('node:module');
  const load = Module._load;
  Module._load = function (name, ...args) { return name === 'vscode' ? {} : load.call(this, name, ...args); };
  const assistant = require('../../src/assistant');
  Module._load = load;
  for (const id of Object.keys(require.cache)) if (/[\\/]src[\\/]/.test(id)) delete require.cache[id];
  const id = 'sc_0123456789';
  const text = assistant.taskText('change', { entry, root: 'p', store: 's', request: 'q', base: 'query',
    record: 'record', author: 'ai:test', scenarios: [{ id, title: 'Trial' }], rules: [],
    plans: { q: { scenario: id, beforeRun: 'basis' }, r: { beforeRun: 'other' } } });
  assert.doesNotMatch(text, /--like basis/);
  assert.match(text, /--like other/);
  assert.equal(text.split('--scenario ' + id).length, 2);
});

test('the form keeps a chosen local run and refuses an imported one with a scenario', () => {
  const demo = require('../../tools/preview-data/demo-scenario.json');
  const bundle = JSON.parse(JSON.stringify(demo.bundle));
  show(bundle, demo.ids.median);
  const form = page.insp().querySelectorAll('.plan-new').at(-1);
  const before = form.querySelector('select');
  const scenario = form.querySelector('[data-act=plan-scenario]');
  choose(before, 'r_demo_after');
  scenario.click();
  assert.equal(before.value, 'r_demo_after');
  assert.equal(before.querySelectorAll('option').find(o => o.value === 'r_demo_v1').disabled, true);
  scenario.click();
  assert.equal(before.querySelectorAll('option').find(o => o.value === 'r_demo_v1').disabled, false);
});

test('choose, save, replay, answer on the row and read the same run again', async t => {
  const { panel, id, node, errors, write, run, ui, assistant, root, store } = await setup(t);
  const pageFor = lang => show(panel.bundle, node, lang);
  pageFor();
  const pick = act('plan-scenario');
  assert.ok(pick);
  assert.match(pick.parentNode.textContent, /trial.*reached/);
  pick.click();
  find('.plan-new').parentNode.querySelector('textarea').value = 'increase';
  press('Only ask');
  const ask = page.posted.at(-1);
  assert.deepEqual(ask.plan, { before: null, scenarios: [id], rules: [], checks: [] });
  await panel.onMessage(ask);
  assert.deepEqual(errors, []);
  const request = panel.bundle.reviews[0].id;
  const plan = () => panel.bundle.requests[request].plan;
  assert.equal(plan().scenario, id);
  assert.equal(plan().beforeRun, 'basis');
  pageFor();
  act('plan-change').click();
  assert.equal(act('plan-scenario').value, id);
  act('plan-save').click();
  const edit = page.posted.at(-1);
  assert.equal(edit.type, 'planRequest');
  assert.deepEqual(edit.plan.scenarios, [id]);
  await panel.onMessage(edit);
  const brief = await panel.cli(['request', 'show', request]);
  const task = assistant.taskText('change', { entry, root, store, request, base: 'query', record: 'record',
    author: 'ai:test', brief: brief.text, scenarios: brief.scenarios, rules: [], plans: { [request]: brief.plan } });
  assert.match(task, new RegExp('record --scenario ' + id));
  assert.doesNotMatch(task, /--like/);
  write('n + 1');
  await panel.cli(['analyze', '--entry', entry]);
  await panel.load({});
  pageFor();
  act('plan-record').click();
  const msg = page.posted.at(-1);
  assert.deepEqual(msg, { type: 'runScenario', id, title: 'trial', changed: false });
  assert.ok(!(await panel.onMessage(msg))?.started);
  ui.answers = [{ button: 'Run' }];
  const job = await panel.onMessage(msg);
  assert.ok(job.started);
  assert.deepEqual(job.argv.slice(-2), ['--scenario', id]);
  const after = run(job.argv, 5);
  await panel.load({});
  assert.equal(plan().open, 1);
  pageFor('zh');
  assert.doesNotMatch(find('.rq-plan').textContent, /not-known|It is this step|Show scenario/);
  assert.match(find('.rq-plan').textContent, /这一步/);
  pageFor();
  assert.match(find('.rq-plan').textContent, /trial.*It is this step/s);
  act('plan-show-scenario').click();
  assert.equal(page.state.tab, 'runs');
  act('sc-accept').click();
  await panel.onMessage(page.posted.at(-1));
  assert.deepEqual(errors, []);
  assert.equal(plan().settled, true);
  assert.equal(panel.bundle.scenarios[0].lastRun.runId, after.runId);
  pageFor();
  assert.ok(find('.rq-plan.settled'));
});
