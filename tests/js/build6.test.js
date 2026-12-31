'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { setup, page, entry } = require('./scenario_host');

test.afterEach(() => {
  for (const file of Object.keys(require.cache)) if (/[\\/]src[\\/]/.test(file)) delete require.cache[file];
});
const all = sel => Array.from(page.insp().querySelectorAll(sel));
const act = name => all('[data-act=' + name + ']')[0];
function show(panel, node) {
  page.show(panel.bundle, 'en');
  page.actions.select(node, { key: null });
  page.actions.setTab('step');
  assert.deepEqual(page.errors(), []);
}

test('independent items run their own commands and acceptance keeps the gaps', async t => {
  const { panel, node, id, send, record, write, assistant, root, store } = await setup(t);
  record('--run-id', 'second', '--call-json', '[4]');
  await send('addRequest', { target: 'node:' + node, content: 'change', plan: { scenario: id, before: 'second' } });
  const request = panel.bundle.reviews[0].id;
  const brief = await panel.cli(['request', 'show', request]);
  const task = assistant.taskText('change', { entry, root, store, request, base: 'query', record: 'record',
    author: 'ai:test', brief: brief.text, scenarios: brief.scenarios, rules: [], plans: { [request]: brief.plan } });
  assert.match(task, /record --like second/);
  assert.match(task, new RegExp('record --scenario ' + id));
  write('n + 1');
  await panel.cli(['analyze', '--entry', entry]);
  await panel.load({});
  show(panel, node);
  const buttons = all('[data-act=plan-record]');
  assert.equal(buttons.length, 2);
  buttons[0].click();
  assert.equal(page.posted.at(-1).run, 'second');
  buttons[1].click();
  assert.equal(page.posted.at(-1).id, id);
  assert.match(all('.rq-open')[0].textContent, /trial/);
  await send('scenarioStep', { id, step: node, action: 'accept' });
  await panel.load({});
  // A good scenario run can leave just the comparison open.
  record('--scenario', id);
  await panel.load({});
  show(panel, node);
  assert.equal(all('[data-act=plan-record]').length, 1);
  await send('acceptRequest', { id: request });
  show(panel, node);
  assert.match(all('.rq-open')[0].textContent, /Open at acceptance.*second/);
});

test('both questions count shared requests, and cancellation leaves the scenario', async t => {
  const { panel, node, id, send, ui } = await setup(t);
  for (const content of ['a', 'b']) await send('addRequest', { target: 'node:' + node, content, plan: { scenario: id } });
  for (const type of ['scenarioStep', 'removeScenario']) {
    await send(type, { id, step: node, action: 'drop' });
    assert.match(ui.dialogs.at(-1).detail, /2 open requests/);
    assert.equal(panel.bundle.scenarios[0].mustReach.length, 1);
  }
});

test('a missing scenario recording still counts and has no show control', async t => {
  const { panel, node, id, send, store, draw } = await setup(t);
  await send('addRequest', { target: 'node:' + node, content: 'change', plan: { scenario: id } });
  require('node:fs').unlinkSync(require('node:path').join(store, 'runs', 'basis.json'));
  await panel.load({});
  assert.match(draw().textContent, /This result is historical because the run can no longer be opened\./);
  assert.ok(!act('sc-show'));
  show(panel, node);
  assert.match(all('.rq-plan')[0].textContent, /This result is historical because the run can no longer be opened\./);
});

test('press reports scoped matches separately from successful visible actions', () => {
  page.show(require('../../tools/preview-data/demo-step.json').bundle, 'en');
  const make = (tag, parent, act) => {
    const el = page.document.createElement(tag);
    if (act) el.setAttribute('data-act', act);
    parent.appendChild(el);
    return el;
  };
  const press = (value, act = 'pick') => {
    page.send({ type: 'press', act, value });
    const result = page.posted.at(-1);
    return [result.found, result.done];
  };
  const row = make('details', page.insp());
  row.setAttribute('data-request', 'one');
  const select = make('select', row, 'pick');
  const option = make('option', select);
  option.value = 'ok';
  const value = { request: 'one', value: 'ok' };
  let changes = 0;
  select.addEventListener('change', () => changes++);
  assert.deepEqual(press(value), [true, false]);
  row.open = true;
  row.hidden = true;
  assert.deepEqual(press(value), [true, false]);
  row.hidden = false;
  option.disabled = true;
  assert.deepEqual(press(value), [true, false]);
  option.disabled = false;
  assert.deepEqual(press('unknown'), [true, false]);
  assert.equal(changes, 0);
  assert.deepEqual(press(value), [true, true]);
  assert.equal(changes, 1);
  const btn = make('button', row, 'button');
  let hits = 0;
  btn.addEventListener('click', () => hits++);
  assert.deepEqual(press('x', 'button'), [true, false]);
  assert.deepEqual(press({ request: 'two' }, 'button'), [false, false]);
  btn.disabled = true;
  assert.deepEqual(press(undefined, 'button'), [true, false]);
  btn.disabled = false;
  make('button', page.insp(), 'button');
  assert.deepEqual(press(undefined, 'button'), [true, false]);
  assert.deepEqual(press({ request: 'one' }, 'button'), [true, true]);
  assert.equal(hits, 1);
});

test('tick two scenarios, save, follow each row and run only the item still missing', async t => {
  const { panel, node, id, send, record, write, assistant, root, store } = await setup(t);
  record('--run-id', 'other', '--call-json', '[4]');
  await send('addScenario', { run: 'other', title: 'other', reach: [] });
  const second = panel.bundle.scenarios.find(s => s.id !== id).id;
  show(panel, node);
  const ticks = all('[data-act=plan-scenario]');
  assert.equal(ticks.length, 2);
  for (const el of ticks.reverse()) {
    assert.equal(el.type, 'checkbox');
    el.click();
  }
  all('.plan-new')[0].parentNode.querySelector('textarea').value = 'change';
  all('button').find(b => b.textContent === 'Only ask').click();
  await panel.onMessage(page.posted.at(-1));
  const request = panel.bundle.reviews[0].id;
  const plan = () => panel.bundle.requests[request].plan;
  assert.deepEqual(plan().scenarios, [second, id]);
  assert.equal(plan().beforeRun, 'other');
  show(panel, node);
  act('plan-change').click();
  act('plan-save').click();
  assert.deepEqual(page.posted.at(-1).plan.scenarios, [second, id]);
  const brief = await panel.cli(['request', 'show', request]);
  const task = assistant.taskText('change', { entry, root, store, request, base: 'query', record: 'record',
    author: 'ai:test', brief: brief.text, scenarios: brief.scenarios, rules: [], plans: { [request]: brief.plan } });
  for (const sid of [second, id]) {
    assert.equal(task.split('--scenario ' + sid).length, 2);
    assert.match(task, new RegExp('Scenario item ' + sid + '.*record --scenario ' + sid));
  }
  write('n + 1');
  record('--scenario', second);
  await panel.load({});
  assert.equal(plan().open, 1);
  show(panel, node);
  assert.equal(all('[data-act=plan-record]').length, 1);
  act('plan-record').click();
  assert.equal(page.posted.at(-1).id, id);
  for (const scenario of [second, id]) {
    show(panel, node);
    page.send({ type: 'press', act: 'plan-show-scenario', value: { request, scenario } });
    assert.equal(page.posted.at(-1).done, true);
    assert.equal(require('./page_stub').Element.active.closest('[data-scenario]').dataset.scenario, scenario);
  }
});
