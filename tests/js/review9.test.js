'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { setup, page, entry } = require('./scenario_host');

// Each panel must bind to the editor stub that answers its own dialogs.
test.afterEach(() => {
  for (const file of Object.keys(require.cache)) if (/[\\/]src[\\/]/.test(file)) delete require.cache[file];
});

const act = name => page.insp().querySelector('[data-act=' + name + ']');
function show(panel, node) {
  page.show(panel.bundle, 'en');
  page.actions.select(node, { key: null });
  page.actions.setTab('step');
  assert.deepEqual(page.errors(), []);
}

test('an ordinary matching run leaves a stale scenario to record on the plan', async t => {
  const { panel, node, id, send, write, record, errors, ui, run } = await setup(t);
  await send('addRequest', { target: 'node:' + node, content: 'change', plan: { scenario: id } });
  write('n + 1');
  record('--run-id', 'ordinary');
  await panel.load({});
  show(panel, node);
  const plan = () => Object.values(panel.bundle.requests)[0].plan;
  assert.equal(plan().items.find(i => i.kind === 'after').state, 'recorded');
  assert.equal(plan().items.find(i => i.kind === 'scenario').state, 'stale');
  assert.ok(act('plan-record'));
  act('plan-record').click();
  const message = page.posted.at(-1);
  assert.equal(message.id, id);
  ui.answers = [{ button: 'Run' }];
  const job = await panel.onMessage(message);
  assert.deepEqual(job.argv.slice(-2), ['--scenario', id]);
  run(job.argv, 5);
  await panel.load({});
  show(panel, node);
  act('plan-show-scenario').click();
  act('sc-accept').click();
  await panel.onMessage(page.posted.at(-1));
  assert.ok(plan().settled);
  write('n + 2');
  await panel.cli(['analyze', '--entry', entry]);
  await panel.load({});
  assert.equal(plan().settled, false);
  assert.deepEqual(errors, []);
});

test('a removed scenario is not silently replaced by a new one with the same title', async t => {
  const { panel, node, id, send, record, errors, ui } = await setup(t);
  await send('addRequest', { target: 'node:' + node, content: 'first', plan: { scenario: id } });
  ui.answers = [{ button: 'Remove' }];
  await send('removeScenario', { id });
  record('--run-id', 'other', '--call-json', '{"args":[2]}');
  await send('addScenario', { title: 'trial', run: 'other', reach: [node] });
  assert.deepEqual(errors, []);
  show(panel, node);
  assert.equal(panel.bundle.scenarios.length, 1);
  assert.notEqual(panel.bundle.scenarios[0].id, id);
  assert.equal(Object.values(panel.bundle.requests)[0].plan.items.at(-1).state, 'removed');
  assert.ok(!act('plan-record') && !act('plan-show-scenario'));
  act('plan-change').click();
  assert.equal(page.insp().querySelectorAll('[data-act=plan-scenario]').find(el => el.checked).value, id);
  assert.ok(act('plan-save').disabled);
});

test('assistant can distinguish a saved run after removal from a refusal', async t => {
  const { assistant, root, store, id, panel, node, send } = await setup(t);
  await send('addRequest', { target: 'node:' + node, content: 'change', plan: { scenario: id } });
  const request = panel.bundle.reviews[0].id;
  const brief = await panel.cli(['request', 'show', request]);
  const task = assistant.taskText('change', { entry, root, store, request, base: 'query', record: 'record',
    author: 'ai:fixture', brief: brief.text, scenarios: brief.scenarios, rules: [], plans: { [request]: brief.plan } });
  assert.match(task, /scenario-removed.*run id/i);
});

test('a waiver and a damaged result cannot close two plans that share a scenario', async t => {
  const { panel, node, id, send, record, store, errors, ui } = await setup(t);
  for (const content of ['first', 'second']) {
    await send('addRequest', { target: 'node:' + node, content, plan: { scenario: id } });
  }
  record('--scenario', id, '--changed-inputs');
  await panel.load({});
  const items = () => Object.values(panel.bundle.requests).map(r => r.plan.items.at(-1));
  assert.deepEqual(items().map(i => i.state), ['waived', 'waived']);
  show(panel, node);
  act('plan-show-scenario').click();
  ui.answers = [{ button: 'Forget this step' }];
  await send('scenarioStep', { id, action: 'drop', step: node });
  assert.deepEqual(items().map(i => i.steps), [0, 0]);
  const fs = require('node:fs');
  const file = require('node:path').join(store, 'scenarios.json');
  const data = JSON.parse(fs.readFileSync(file, 'utf8'));
  data.scenarios[0].lastRun.runId = '';
  fs.writeFileSync(file, JSON.stringify(data));
  await panel.load({});
  show(panel, node);
  assert.deepEqual(items().map(i => i.state), ['damaged', 'damaged']);
  assert.ok(!act('plan-record') && !act('plan-show-scenario'));
  assert.deepEqual(errors, []);
});
