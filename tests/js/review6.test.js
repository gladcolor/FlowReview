'use strict';
// Feed the real CLI's bundles to the Runs tab. Only the throwaway projects in
// the Python tests run. The page and the VS Code host stand in for the editor.
const test = require('node:test');
const assert = require('node:assert/strict');
const cp = require('child_process');
const path = require('path');
const fs = require('fs');
const os = require('os');
const Module = require('module');
const repo = path.resolve(__dirname, '../..');
const page = require('./page_stub').open();

const project = String.raw`
import json, os, sys
sys.path.insert(0, os.path.abspath('tests/python'))
from test_scenarios_review import Job, Review, Places, DELETED, ENTRY, PERSON, SOURCE, scenarios
from pathlib import Path

out = {}
def view(name, entry=ENTRY):
    out[name] = p.cli('bundle', '--entry', entry)['bundle']

p = Review()
p.setUp()
try:
    item = p.keep()
    view('ok')
    assert not p.marker.exists()
    p.write({'work/data.txt':'abcdef'})
    p.launch(item, '--changed-inputs', '--run-id', 'changed')
    p.write({'work/data.txt':'abc'})
    view('changed')
    p.by_hand([])
    view('removed')
    p.by_hand([item])
    p.write({'trial.py': SOURCE.replace('answer', 'result')})
    p.launch(item, status=5)
    view('gone')
    record = p.handed_in()
    record.pop('files', None)
    file = Path(p._base, 'handed.json')
    file.write_text(json.dumps(record), encoding='utf8')
    p.cli('run', 'import', str(file))
    p.by_hand([])
    p.cli('--stdin', 'scenario', 'add', stdin={'human':True, 'author':PERSON,
          'title':'From a file', 'run':'handed', 'reach':p.step})
    view('imported')
    p.by_hand(p.stored() + [None] * 6 + [dict(item, id='bad-id')])
    view('damaged')
finally:
    p.tearDown()
    p.doCleanups()

p = Places()
p.setUp()
try:
    p.write({'ord.py': DELETED})
    p.launch(p.item, status=5)
    view('edited', 'ord.py::run')
finally:
    p.tearDown()
    p.doCleanups()

p = Job()
p.setUp()
try:
    item = p.start("""
        import os
        def run():
            try:
                open('extra.txt').close()
            except FileNotFoundError:
                pass
            with open('data.txt') as f:
                data = f.read()
            answer = len(os.listdir('parts'))
            return answer
    """, {'work/parts/a':'', 'work/data.txt':'a' * 1100000},
       '--input', 'sample=data.txt', '--input', 'parts=parts', '--input', 'mode=fast')
    view('listed', 'job.py::run')
    p.write({'work/parts/b':'', 'work/extra.txt':'x'})
    view('appeared', 'job.py::run')
    Path(p.root, 'work/parts').rename(Path(p.root, 'work/moved'))
    view('missing', 'job.py::run')
finally:
    p.tearDown()
p = Job()
p.setUp()
try:
    p.start("""
        def run():
            for i in range(201):
                try:
                    open('missing%d.txt' % i).close()
                except FileNotFoundError:
                    pass
            answer = 42
            return answer
    """, {'work/other.txt': ''})
    view('cut', 'job.py::run')
finally:
    p.tearDown()
print(json.dumps(out))
`;
let bundles;
test.before(() => {
  const python = ['python', 'python3'].find((exe) => cp.spawnSync(exe, ['-I', '-c', 'import sys; sys.exit(sys.version_info < (3,9))']).status === 0);
  if (!python) return;
  const r = cp.spawnSync(python, ['-I', '-B', '-c', project], { cwd: repo, encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 });
  assert.equal(r.status, 0, r.stderr);
  bundles = JSON.parse(r.stdout);
});
function draw(b, lang) {
  page.show(b, lang);
  page.actions.setTab('runs');
  assert.deepEqual(page.errors(), []);
  return page.insp();
}
function real(name, fn) {
  test(name, (t) => {
    if (!bundles) return t.skip('no Python 3.9+ on PATH');
    fn(t);
  });
}

real('the row distinguishes a kept step from a new statement at its place and from a missing step', (t) => {
  for (const [key, state, marks] of [['ok', 'ok', '✔✔'], ['edited', 'not-known', '?'], ['gone', 'not-known', '✔?']]) {
    const row = draw(bundles[key]).querySelector('.scenario');
    const signs = row.querySelectorAll('.plan-mark');
    assert.ok(row.classList.contains('sc-' + state));
    assert.equal(signs.map((s) => s.textContent).join(''), marks);
    if (key === 'edited') {
      assert.match(signs[0].title, /other.*ord.py:\d+.*which the run reached/);
      assert.match(row.textContent, /no longer the one that was kept/);
    }
    if (key === 'gone') assert.match(signs[1].title, /not in the graph of that run/);
    t.diagnostic(key + ' ' + state + ' ' + marks + ' ' + (signs.at(-1).title || ''));
  }
});

real('a run on other files still says which after the files are put back', (t) => {
  const tab = draw(bundles.changed);
  const row = tab.querySelector('.sc-other-files');
  assert.match(row.querySelector('.sc-last').textContent, /on files that were not as kept: .*sample/);
  const run = tab.querySelector('[data-run=changed]');
  assert.match(run.textContent, /a scenario run, on changed files/);
  assert.match(run.querySelector('.tag-kind').title, /sample/);
  t.diagnostic(row.querySelector('.sc-last').textContent + ' | ' + run.querySelector('.tag-kind').textContent);
  const removed = draw(bundles.removed);
  assert.ok(removed.querySelector('[data-run=changed] [data-act=sc-keep]'));
});

real('an imported record starts with no result and a scenario still draws without its run', (t) => {
  const row = draw(bundles.imported).querySelector('.sc-not-run');
  assert.ok(!row.querySelector('.sc-last'));
  assert.equal(row.querySelector('.plan-mark').textContent, '?');
  assert.match(row.textContent, /not listened to/);
  t.diagnostic(row.querySelector('.ck-state').textContent + ' | ' + row.querySelector('.sc-watched').textContent);
  const tab = draw({ ...bundles.ok, runs: [] });
  assert.ok(tab.querySelector('.scenario [data-act=sc-run]'));
  assert.ok(!tab.querySelector('[data-act=sc-show]'));
});

real('each damaged record has its own explanation even when the bad id comes seventh', () => {
  const tab = draw(bundles.damaged);
  assert.equal(tab.querySelectorAll('.scenario').length, 1);
  assert.equal(bundles.damaged.scenariosDamaged.length, 7);
  assert.match(tab.querySelector('.sc-damaged').textContent, /7 records.*bad-id.*ten/);
});

real('inputs open from the recorded working folder and the row names what was only checked by size', (t) => {
  const row = draw(bundles.listed).querySelector('.scenario');
  assert.match(row.querySelector('.sc-by-size').textContent, /sample \(data.txt\)/);
  const watched = row.querySelector('.sc-watched');
  assert.match(watched.textContent, /Watches 1 file.*Looks for 1 file.*Watches 1 folder/);
  t.diagnostic(watched.textContent + ' ' + row.querySelector('.sc-by-size').textContent);
  assert.match(row.textContent, /mode=fast/);
  row.querySelector('.arts button').click();
  assert.deepEqual(page.posted.at(-1), { type: 'openFile', path: 'work/data.txt' });
});

real('a folder input is named as a folder when it goes missing', () => {
  const row = draw(bundles.missing).querySelector('.scenario');
  assert.match(row.textContent, /An input folder is not there: parts/);
  assert.doesNotMatch(row.textContent, /An input file is not there/);
});

real('the Chinese row translates the changes in file size, folder names and damaged records', () => {
  const row = draw(bundles.appeared, 'zh').querySelector('.scenario');
  assert.match(row.textContent, /extra.txt/);
  assert.match(row.textContent, /parts/);
  assert.doesNotMatch(row.textContent, /not there|bytes| names?/);
  assert.doesNotMatch(draw(bundles.damaged, 'zh').querySelector('.sc-damaged').textContent, /not an object|Its id/);
});

real('showing the last run of a scenario leaves a comparison and shows that run alone', () => {
  const tab = draw(bundles.changed);
  page.send({ type: 'comparison', comparison: { a: { runId: 'basis' }, b: { runId: 'changed' }, inconsistencies: [], nodes: [], scope: '' } });
  assert.ok(page.state.comparison);
  tab.querySelector('[data-act=sc-show]').click();
  assert.equal(page.state.runId, 'changed');
  assert.equal(page.state.comparison, null);
});

test('a run id can start with a dash or contain Chinese letters on both lines for the run after a change', async () => {
  for (const [runId, args] of [['-case', ['--like=-case']], ['\u8fd0\u884c\u4e00', ['--like', '\u8fd0\u884c\u4e00']]]) {
    const job = await record.buildLike(panel(ready, ready).p.host, repo, runId);
    assert.deepEqual(job.argv.slice(-args.length), args);
    const text = assistant.taskText('change', {
      root: 'proj', store: 'store', entry: 'f.py', request: 'r', base: 'query', record: 'record',
      plans: { r: { beforeRun: runId } }, brief: '`flowreview_record.py --like ' + runId + '`',
    });
    assert.ok(text.includes('`record ' + args.join(' ') + '`'), runId);
    assert.doesNotMatch(text, /--like -case/);
  }
});

test('a non-ASCII run id is present in the instructions for making the same call', () => {
  const text = assistant.taskText('change', {
    root: 'proj', store: 'store', entry: 'f.py', request: 'r', base: 'query', record: 'record',
    plans: { r: { beforeRun: 'données' } },
  });
  assert.match(text, /`record --like données`/);
});

real('a positive result needs a recorded answer for each step and conflicting answers get no tick', () => {
  const b = structuredClone(bundles.ok);
  const s = b.scenarios[0];
  s.lastRun.reached.pop();
  const row = draw(b).querySelector('.scenario');
  assert.ok(!row.classList.contains('sc-ok'));
  assert.doesNotMatch(row.textContent, /reached what it is kept for/);
  s.state = 'not-reached';
  s.lastRun.notReached = [s.mustReach[0].id];
  assert.equal(draw(b).querySelector('.sc-step .plan-mark').textContent, '?');
});

real('an imported record is identified even after keeping it hides the form', () => {
  const tab = draw(bundles.imported);
  assert.match(tab.querySelector('[data-run=handed]').textContent, /imported record/);
});

real('the run lists missing paths, folders and loaded code, and the scenario names code outside the graph', () => {
  const b = structuredClone(bundles.listed);
  const code = { 'helper.py': [12, 123, 'aa'] };
  b.scenarios[0].lastRun.code = code;
  b.runs[0].files.code = code;
  const tab = draw(b);
  const run = tab.querySelector('[data-run=basis]');
  assert.match(run.textContent, /work\/extra.txt/);
  assert.match(run.textContent, /work\/parts/);
  assert.match(run.textContent, /helper.py/);
  assert.match(tab.querySelector('.scenario').textContent, /helper.py/);
});

real('no watched read does not mean the run opened no files', () => {
  const b = structuredClone(bundles.ok);
  b.scenarios[0].reads = {};
  b.runs[0].files.read = [];
  assert.ok(b.runs[0].files.written.length);
  assert.doesNotMatch(draw(b).querySelector('.sc-watched').textContent, /not heard to open/);
});

real('a missing path past the recorder limit is not described as a file the run read', () => {
  const b = bundles.cut;
  assert.deepEqual(b.runs[0].files.read, []);
  const line = draw(b).querySelector('.sc-watched').textContent;
  assert.match(line, /200 files that were not there/);
  assert.match(line, /1 file path is not watched/);
  assert.doesNotMatch(line, /the run read/);
});

test('a scenario title in the model brief is on one line without backticks too', () => {
  const title = 'My `test`\n`extra line`';
  const text = assistant.taskText('change', {
    root: 'proj', store: 'store', entry: 'trial.py::run', request: 'r', base: 'query', record: 'record',
    scenarios: [{ id, title }], brief: '## Ways to run this flow that a person kept\n\n`' + id + '` ' + title + '\nCall `trial.py::run`',
  });
  assert.match(text, /`sc_0123456789` My test extra line\nCall/);
  assert.doesNotMatch(text, /`extra line`/);
});

const stub = require('./vscode_stub').create({ workspaceFolder: __dirname, extensionPath: repo, settings: {} });
const load = Module._load;
Module._load = function (name, ...args) {
  return name === 'vscode' ? stub.vscode : load.call(this, name, ...args);
};
const { FlowPanel } = require('../../src/panel');
const assistant = require('../../src/assistant');
const record = require('../../src/record');
const extension = require('../../src/extension');
Module._load = load;
stub.stop(); // fire specific watcher events below, without polling the file system

const id = 'sc_0123456789';
const problem = { kind: 'input-changed', name: 'sample', was: 'large', now: 'different' };
const ready = { ready: true, problems: [] };
function panel(quick, thorough) {
  const calls = [], posts = [];
  const scenario = { id, title: 'Sample', entry: 'f.py', readiness: quick };
  const host = {
    extensionPath: repo, python: async () => ({ command: 'no-such-python-here', args: [] }),
    userName: async () => 'fixture', language: () => 'en', storeDir: () => null, storeDirResolved: () => 'store',
    async cli(root, args) {
      calls.push(args.join(' '));
      if (args[0] === 'bundle') return { bundle: { entry: { file: 'f.py' }, scenarios: [{ ...scenario }] } };
      return { scenario: { ...scenario, readiness: args.includes('--thorough') ? thorough : quick } };
    },
  };
  const p = Object.assign(Object.create(FlowPanel.prototype), {
    root: repo, entry: 'f.py', bundle: { isCurrent: true, scenarios: [scenario] }, host, panel: {},
    post(m) { posts.push(m); },
  });
  stub.state.terminals = [];
  stub.state.answers = [{ button: 'Run' }];
  return { p, calls, posts };
}

test('an input that was only touched is run normally after the host checks its digest', async (t) => {
  const quick = { ready: false, bySize: ['sample'], problems: [{ kind: 'file-changed', name: 'large' }] };
  for (const changed of [false, true]) {
    const { p, calls } = panel(quick, ready);
    await p.onMessage({ type: 'runScenario', id, changed });
    assert.deepEqual(calls, ['scenario show ' + id + ' --thorough']);
    const line = stub.state.terminals[0].sent[0];
    assert.match(line, /--scenario sc_0123456789$/);
    t.diagnostic(calls[0] + ' -> ' + line.slice(-24));
  }
});

test('a change that size alone missed is shown on reload and can be run only by the other button', async () => {
  const { p, posts } = panel({ ...ready, bySize: ['sample'] }, { ready: false, problems: [problem] });
  await p.onMessage({ type: 'runScenario', id, changed: false });
  assert.equal(stub.state.terminals.length, 0);
  assert.ok(posts.some((m) => m.code === 'scenario-not-ready'));
  const row = posts.find((m) => m.type === 'bundle').bundle.scenarios[0];
  assert.deepEqual(row.readiness, { ready: false, problems: [problem] });
  await p.onMessage({ type: 'runScenario', id, changed: true });
  assert.match(stub.state.terminals[0].sent[0], /--changed-inputs$/);
});

test('an incomplete answer or an unknown problem cannot authorize a scenario run', async () => {
  for (const reply of [undefined, { ready: false, problems: [] }, { ...ready, bySize: ['a'] },
    { ready: false, problems: [{ kind: 'unknown', name: 'a' }] }]) {
    const { p, posts } = panel(reply, reply);
    await p.onMessage({ type: 'runScenario', id, changed: true });
    assert.equal(stub.state.terminals.length, 0, JSON.stringify(reply));
    assert.ok(posts.some((m) => m.type === 'error'));
  }
});

test('removing scenarios.json and changing two stores in quick succession refreshes both panels', async (t) => {
  const context = { subscriptions: [], extensionPath: repo };
  extension.activate(context);
  const watcher = stub.watchers.find((w) => w.glob === '**/scenarios.json');
  const seen = [];
  for (const dir of ['a', 'b']) {
    FlowPanel.panels.set(dir, { host: { storeDirResolved: () => dir }, load: () => seen.push(dir) });
    t.after(() => FlowPanel.panels.delete(dir));
  }
  const file = (dir) => stub.vscode.Uri.file(path.join(dir, 'scenarios.json'));
  watcher.change.fire(file('a'));
  watcher.change.fire(file('b'));
  await new Promise((resolve) => setTimeout(resolve, 800));
  const changed = seen.splice(0).sort();
  watcher.remove.fire(file('a'));
  await new Promise((resolve) => setTimeout(resolve, 800));
  assert.deepEqual({ changed, removed: seen }, { changed: ['a', 'b'], removed: ['a'] });
});

test('a different Python for isolated queries never changes the interpreter of the four recorder lines', async (t) => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'flowreview-recorder-'));
  t.after(() => fs.rmSync(base, { recursive: true, force: true }));
  const { p } = panel(ready, ready);
  const host = { ...p.host, storeDirResolved: () => base, storeDir: () => base,
    cli: async () => ({ entry: 'f.py', request: { id: 'rv_test' }, text: 'the brief',
      rules: [{ id: 'rl_one' }], scenarios: [{ id }], plan: { beforeRun: 'r_before', checks: ['ck_one'] } }) };
  // A sandboxed query falls back to a different installation. No program is started here.
  t.mock.method(cp, 'execFile', (exe, args, opts, done) => {
    done(null, 'WindowsApps/project/python');
    return { on() {} };
  });
  t.mock.method(cp, 'execFileSync', (exe, args) => args[0] === 'python' ? process.execPath : 'stub');
  t.mock.method(require('../../src/python'), 'findPython', async () => ({ command: 'query/python' }));
  const job = await assistant.build(host, base, 'change', { request: 'rv_test', tool: 'codex' });
  assert.equal(job.python, 'query/python');
  const jobs = [await record.buildScenario(host, base, id), await record.buildLike(host, base, 'r_before'),
    await record.buildRule(host, base, 'rl_one'), await record.buildCheck(host, base, 'ck_one')];
  for (const person of jobs) {
    const line = job.text.split('`').find((s) => s.includes('flowreview_record.py') && s.endsWith(person.argv.slice(-2).join(' ')));
    assert.ok(line);
    const words = line.match(/"[^"]*"|\S+/g).map((w) => w.replace(/^"|"$/g, ''));
    assert.deepEqual(words, [person.python, ...person.argv]);
    t.diagnostic(words.slice(-2).join(' ') + ' uses ' + words[0] + ' without -I');
  }
});
