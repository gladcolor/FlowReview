'use strict';
// The editor is a stand-in. The panel, its CLI transport, the store and recorder are real.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
require('../../media/canvas');
const Canvas = globalThis.FR.Canvas;
const { setup, entry, page } = require('./scenario_host');

test('a pin, badge and step summary cannot assert execution or a miss from a test alone', () => {
  const demo = require('../../tools/preview-data/demo-loop.json');
  const step = demo.ids.median, run = 'r_demo_after';
  const overlay = JSON.parse(JSON.stringify(demo.overlays[run]));
  const o = overlay.nodes[step];
  o.unproven = true;
  page.show(demo.bundle, 'en');
  page.actions.setRun(run, true);
  const pin = () => globalThis.FR.values.panel(step, { overlay });
  assert.match(pin().head, /only tested/);
  assert.ok(pin().rows.length);
  assert.match(Canvas.prototype._marks({}, { obs: 'unproven' }), /only tested/);
  o.state = 'not-executed';
  assert.match(pin().note, /only tested/);
  page.send({ type: 'overlay', overlay });
  page.actions.select(step, { key: null });
  page.actions.setTab('step');
  assert.doesNotMatch(page.insp().querySelector('.basis-row').textContent, /not executed/);
});

// Use the same editor stub for every case in this session.
test('a saved call crosses the host and model in both directions', async t => {
  const { panel, id, node, send, errors, draw, data, write, run, ui, root, store, assistant } = await setup(t);
  await send('addRequest', { target: 'node:' + node, content: 'increase', plan: { before: 'basis' } });
  assert.deepEqual(errors, []);
  const request = panel.bundle.reviews[0].id;
  await t.test('thorough refusal, explicit waiver, task and plan agree about other files', async () => {
    fs.writeFileSync(data, 'b'.repeat(1100000));
    assert.deepEqual(panel.bundle.scenarios[0].readiness.bySize, ['sample']);
    await send('runScenario', { id });
    assert.equal(errors.pop().code, 'scenario-not-ready');
    assert.ok(draw().querySelector('[data-act=sc-run-changed]'));
    ui.answers = [{ button: 'Run' }];
    const job = await send('runScenario', { id, changed: true });
    assert.ok(job.started);
    assert.equal(job.argv.at(-1), '--changed-inputs');
    write('n + 1');
    assert.equal(run(job.argv, 5).scenario.notKnown[0].why, 'changed');
    await panel.load({});
    assert.equal(panel.bundle.scenarios[0].state, 'other-files');
    const brief = await panel.cli(['request', 'show', request]);
    assert.equal(brief.plan.settled, false);
    const task = assistant.taskText('change', { root, store, entry, request, base: 'query', record: 'record',
      author: 'ai:fixture', brief: brief.text, scenarios: brief.scenarios, rules: [], plans: {} });
    assert.match(task, /does not speak for the scenario as kept/);
    assert.doesNotMatch(task, /--changed-inputs/);
    assert.match(task, /when the trace can tell/i);
    assert.match(task, /exit 1.*already run/i);
  });
  await t.test('an acceptance cannot silently select a third statement the person never saw', async () => {
    draw().querySelector('[data-act=sc-accept]').click();
    const press = page.posted.at(-1);
    write('n + 2');
    await panel.cli(['analyze', '--entry', entry]);
    await panel.onMessage(press);
    assert.equal(errors.pop()?.code, 'scenario-invalid');
    await panel.load({});
    assert.equal(panel.bundle.scenarios[0].mustReach[0].changed, true);
  });
  await t.test('a historical replacement after a revert also binds the statement shown', async () => {
    write('n');
    await panel.cli(['analyze', '--entry', entry]);
    await panel.load({});
    draw().querySelector('[data-act=sc-accept]').click();
    const press = page.posted.at(-1);
    write('n + 2');
    await panel.cli(['analyze', '--entry', entry]);
    await panel.onMessage(press);
    assert.equal(errors.pop()?.code, 'scenario-invalid');
  });
  await t.test('a fresh replay can settle the plan, then accept, drop and remove through the panel', async () => {
    fs.writeFileSync(data, 'a'.repeat(1100000));
    write('n + 3');
    ui.answers = [{ button: 'Run' }];
    const job = await send('runScenario', { id });
    const result = run(job.argv, 5);
    await panel.load({});
    assert.equal((await panel.cli(['request', 'show', request])).plan.settled, true);
    draw().querySelector('[data-act=sc-accept]').click();
    await panel.onMessage(page.posted.at(-1));
    assert.equal(panel.bundle.scenarios[0].lastRun.runId, result.runId);
    assert.equal(panel.bundle.scenarios[0].state, 'ok');
    write('n + 4');
    await panel.cli(['analyze', '--entry', entry]);
    await panel.load({});
    draw().querySelector('[data-act=sc-drop]').click();
    const press = page.posted.at(-1);
    await panel.onMessage(press);
    assert.equal(panel.bundle.scenarios[0].mustReach.length, 1);
    ui.answers = [{ button: 'Forget this step' }];
    await panel.onMessage(press);
    assert.deepEqual(panel.bundle.scenarios[0].mustReach, []);
    ui.answers = [{ button: 'Remove' }];
    await send('removeScenario', { id });
    assert.deepEqual(panel.bundle.scenarios, []);
    assert.deepEqual(errors, []);
    assert.equal(fs.existsSync(path.join(root, '.flowreview')), false);
  });
  await t.test('missing, failed, missed, gone and restored on the real recorder', async () => {
    write('n');
    await panel.cli(['analyze', '--entry', entry]);
    await send('addScenario', { title: 'again', run: 'basis', reach: [node] });
    const id = panel.bundle.scenarios[0].id;
    fs.unlinkSync(data);
    await send('runScenario', { id, changed: true });
    assert.equal(errors.pop()?.code, 'scenario-not-ready');
    fs.writeFileSync(data, 'a'.repeat(1100000));
    for (const [body, code, state] of [
      ["raise ValueError('bad')", 3, 'failed'],
      ['if n:\n        return 0\n    value = n\n    return value', 4, 'not-reached'],
      ['return 0', 5, 'not-known'],
      ['value = n\n    return value', 0, 'ok']
    ]) {
      fs.writeFileSync(path.join(root, 'demo.py'), 'def run(n=1):\n    ' + body + '\n');
      ui.answers = [{ button: 'Run' }];
      const job = await send('runScenario', { id });
      const summary = run(job.argv, code);
      await panel.load({});
      assert.equal(panel.bundle.scenarios[0].state, state);
      const row = draw();
      assert.ok(row);
      if (state === 'not-known') {
        assert.equal(summary.scenario.notKnown[0].why, 'gone');
        assert.ok(row.querySelector('[data-act=sc-drop]'));
        assert.equal(row.querySelector('[data-act=sc-accept]'), null);
      }
    }
    assert.deepEqual(errors, []);
  });
});
