'use strict';
// The quick check: its page (media/check.js) on a stand-in page, with the answer the command
// gave for the demo, and its host (src/check.js) with the real command on a real repository.
const test = require('node:test');
const assert = require('node:assert/strict');
const cp = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');

const REPO = path.join(__dirname, '..', '..');
const demo = JSON.parse(fs.readFileSync(path.join(REPO, 'tools', 'preview-data', 'check-demo.json'), 'utf8'));
const page = require('./page_stub').openCheck();
const all = (sel) => page.document.querySelectorAll(sel);
const text = () => page.document.getElementById('app').textContent;
const button = (label) => all('button').find((b) => b.textContent === label);
const show = (more) => {
  page.posted.length = 0;
  page.send(Object.assign({ type: 'check', data: demo.result, asked: demo.asked, said: demo.report, against: demo.against, compared: {}, settings: { language: 'en' } }, more));
};

test('the page: when the branch is another one than was looked at, that is said, and "nothing changed" does not stand alone', () => {
  const since = { ref: 'HEAD', commit: demo.result.since.commit };
  show({ data: Object.assign({}, demo.result, { since }) });
  assert.ok(text().includes('against the last commit') && !text().includes('last commit only'));
  show({ data: Object.assign({}, demo.result, { since: Object.assign({ left: { moment: 'seen', at: '2026-12-31T10:00:00Z' } }, since) }) });
  assert.match(text(), /against the last commit only\. What was there when you last looked .* is not in the history of this branch/);
});

test('the page: the verdict first, then what is wrong, what to look at, what was not seen, and what changed', () => {
  show();
  assert.match(all('h1')[0].textContent, /Does not hold/);
  const sections = () => all('.ov-sec').map((s) => s.getAttribute('id'));
  assert.deepEqual(sections(), ['wrong', 'gave', 'steers', 'flows', 'look', 'unseen', 'changed', 'touched']);
  for (const level of ['wrong', 'look', 'unseen']) assert.equal(all('.ck-item.' + level).length, demo.result.counts[level]);
  // the change nobody told of is readable without a press
  assert.ok(text().includes('column_median(train, column)') && text().includes('column_median(train + test, column)'));
  assert.ok(text().includes('was group_means'));
  // without the flows (another way to ask for the check) the rest stands as it is
  const bare = Object.assign({}, demo.result);
  delete bare.flows;
  delete bare.ran;
  show({ data: bare });
  assert.deepEqual(sections(), ['wrong', 'look', 'unseen', 'changed', 'touched']);
  assert.ok(text().includes('column_median(train, column)') && text().includes('column_median(train + test, column)'));
});

test('a changed file that is not Python: the page says what names it, and offers the tests that come to that', () => {
  const impact = { entries: [], kept: [], tests: [{ key: 'tests/test_conf.py::test_limit', file: 'tests/test_conf.py' }],
    files: [{ path: 'app/config.json', by: ['app/conf.py::limit', 'app/start.py'] }] };
  show({ data: Object.assign({}, demo.result, { impact }) });
  const touched = all('.ov-sec').find((s) => s.getAttribute('id') === 'touched').textContent;
  assert.match(touched, /Names a changed file\s*limit \(app\/config\.json\), app\/start\.py \(app\/config\.json\)/);
  assert.ok(touched.includes('test_limit'));
  // by itself, without a test or an entry, it is told as well
  show({ data: Object.assign({}, demo.result, { impact: Object.assign({}, impact, { tests: [] }) }) });
  assert.ok(text().includes('limit (app/config.json)'));
  show({ data: Object.assign({}, demo.result, { impact: { entries: [], kept: [], tests: [] } }) });     // an answer of before
  assert.ok(!all('.ov-sec').some((s) => s.getAttribute('id') === 'touched'));
});

test('a place opens in the editor, a function opens its flow, the findings go to the assistant', () => {
  show();
  assert.ok(button('analysis/stats.py:27').click());
  assert.deepEqual(page.posted.at(-1), { type: 'openSource', file: 'analysis/stats.py', line: 27 });
  assert.ok(button('Open its flow').click());
  assert.equal(page.posted.at(-1).type, 'openFlow');
  assert.ok(button('Copy for the assistant').click());
  assert.deepEqual(page.posted.at(-1), { type: 'copy' });
});

test('the tests of the project: a button that asks for them, and what they said, of this code or of an older one', () => {
  show();
  assert.ok(button('Run its tests…') === undefined, 'nothing reaches the change of the demo that could be run');
  const reach = Object.assign({}, demo.result.impact, { tests: [{ key: 'tests/test_a.py::test_a', file: 'tests/test_a.py' }] });
  const ran = { passed: 3, failed: 0, errors: 0, skipped: 1, state: 'current' };
  show({ data: Object.assign({}, demo.result, { impact: reach }) });
  assert.ok(button('Run its tests…').click());
  assert.deepEqual(page.posted, [{ type: 'runTests' }]);
  assert.ok(text().includes('nothing was run') && !all('.ck-tests').length);
  show({ data: Object.assign({}, demo.result, { impact: reach, tested: ran }) });
  assert.equal(all('.ck-tests')[0].textContent, 'Tests run on this code: 3 passed, 0 failed, 1 skipped');
  show({ data: Object.assign({}, demo.result, { impact: reach, tested: Object.assign({}, ran, { own: 2 }) }) });
  assert.equal(all('.ck-tests')[0].textContent, 'Tests run on this code: 3 passed, 0 failed, 1 skipped (2 of them written or edited with the change)');
  assert.ok(!text().includes('nothing was run'));
  show({ data: Object.assign({}, demo.result, { impact: reach, tested: Object.assign({}, ran, { state: 'stale', failed: 1 }) }) });
  assert.equal(all('.ck-tests')[0].textContent, 'Tests, last run on earlier code: 3 passed, 1 failed, 1 skipped');
  assert.ok(!all('.ck-tests')[0].className.includes('failed'), 'an old failure is not shown as one of this code');
  show({ data: Object.assign({}, demo.result, { impact: reach, until: { ref: 'abc', commit: 'abcdef0123456789' } }), compared: { until: 'two' } });
  assert.equal(button('Run its tests…'), undefined);
});

test('the same inputs, before and now: what answers otherwise, for which input, and what was not compared', () => {
  const made = JSON.parse(fs.readFileSync(path.join(REPO, 'tools', 'preview-data', 'check-answers.json'), 'utf8'));
  show({ data: made.result, said: made.report });
  assert.deepEqual(all('.ov-sec').map((s) => s.getAttribute('id')).slice(0, 3), ['wrong', 'inputs', 'gave']);
  const blocks = all('.ci-func');
  assert.deepEqual(blocks.map((b) => b.getAttribute('data-key').split('::')[1]), ['impute_missing', 'analyze', 'split_rows']);
  assert.match(blocks[1].textContent, /1 of 1 calls with the same input come to something else[\s\S]*effect-0\.137-0\.14test_the_effect_is_told/);
  assert.match(blocks[2].textContent, /It reads TEST_EVERY, which is another value now\./);
  const section = all('#inputs')[0].textContent;
  assert.match(section, /4 of 5 could be compared/);
  assert.match(section, /All as beforegroup_means \(2\)/);
  assert.match(section, /No test calls itwrite_table/);
  assert.ok(button('Show before and now'), 'from the finding to the values');
  // a claim against it stands above all of it
  assert.match(all('.ck-item.wrong')[0].textContent, /The results stay the same[\s\S]*impute_missing answers otherwise now/);
  // more than three calls, something that is not there on one side, something changed in place
  const row = Object.assign({}, made.result.answers.functions[0], { differs: 9, same: 2, through: ['a.py::inner'], reads: undefined, examples: [
    { test: 'tests/test_a.py::T::test_b', given: [], more: 4, differences: [{ at: 'rows[0]', before: '–', now: '1', changed: true }] }] });
  show({ data: Object.assign({}, made.result, { answers: { functions: [row, { key: 'a.py::gen', file: 'a.py', line: 1, state: 'generator' }], compared: 1, cut: true, first: 60 } }) });
  const said = all('#inputs')[0].textContent;
  for (const part of ['9 of 11 calls', 'It calls inner, which answers otherwise too', 'nothing', '(what it was given, afterwards)', 'and 4 more in this call', 'T.test_b', '8 more calls like these', 'It gives its results one by onegen', 'first 60', 'ended early']) assert.ok(said.includes(part), part);
  // held against another version, or not to be had
  show({ data: Object.assign({}, made.result, { answers: { other: true } }) });
  assert.match(all('#inputs')[0].textContent, /another version was set beside this one/);
  show({ data: Object.assign({}, made.result, { answers: { functions: [], why: 'the project is installed in place' } }) });
  assert.match(all('#inputs')[0].textContent, /could not be given to the version before the change: the project is installed in place/);
  const none = Object.assign({}, made.result);
  delete none.answers;
  show({ data: none });
  assert.equal(all('#inputs').length, 0);
  // in Chinese nothing of the section stays English
  show({ data: made.result, settings: { language: 'zh' } });
  assert.match(all('#inputs')[0].textContent, /同样的输入，改动前和现在[\s\S]*1 次输入相同的调用中，1 次结果不同[\s\S]*没有测试调用它/);
  show();
});

test('a commit looked at by itself: the folder may hold something else, so no place of it is opened', () => {
  show({ data: Object.assign({}, demo.result, { until: { ref: 'abc', commit: 'abcdef0123456789' } }), compared: { since: 'one', until: 'two' } });
  assert.ok(text().includes('What this commit did: two') && text().includes('analysis/stats.py:27'));
  assert.equal(button('analysis/stats.py:27'), undefined);
  assert.equal(button('Open its flow'), undefined);
});

test('a report that is being typed outlives a new answer, and is sent only when asked', () => {
  show({ said: '', against: [], data: Object.assign({}, demo.result, { numbers: undefined }) });
  assert.ok(button('Check what was said about it').click());
  const box = all('.ck-report')[0];
  box.value = 'I changed `analyze`.';
  box.dispatchEvent({ type: 'input' });
  show({ said: '', against: [] });
  assert.equal(all('.ck-report')[0].value, 'I changed `analyze`.');
  assert.deepEqual(page.posted, []);
  assert.ok(button('Check it').click());
  assert.deepEqual(page.posted, [{ type: 'said', text: 'I changed `analyze`.' }]);
  assert.ok(button('Close').click());
});

test('what was asked for: its own paper beside the report, and a finding says which line of the task it is about', () => {
  show();
  const held = all('.ck-item.wrong').find((i) => i.getAttribute('data-kind') === 'asked-not-to');
  assert.match(held.textContent, /the task says to leave impute_missing as it is, and it changed/);
  assert.match(held.textContent, /analysis\/impute\.py:\d+/);
  assert.match(held.textContent, /task, line 4/);
  show({ asked: '', said: '', against: [] });
  assert.ok(text().includes('Paste the task, or the report'));
  assert.ok(button('Check it against what was asked for').click());
  assert.ok(button('Check what was said about it').click());
  assert.equal(all('.ck-report').length, 2);
  all('.ck-report.asked')[0].value = 'Only change `load`.';
  all('.ck-report.asked')[0].dispatchEvent({ type: 'input' });
  all('.ck-report.said')[0].value = 'Done.';
  all('.ck-report.said')[0].dispatchEvent({ type: 'input' });
  show({ asked: '', said: '', against: [] });
  assert.equal(all('.ck-report.asked')[0].value, 'Only change `load`.');
  assert.ok(button('Check it').click());
  assert.deepEqual(page.posted, [{ type: 'asked', text: 'Only change `load`.' }]);
  assert.equal(all('.ck-report.said')[0].value, 'Done.', 'the other paper is not sent and not lost');
  all('button').filter((b) => b.textContent === 'Close').forEach(() => button('Close').click());
  show({ asked: 'x', said: '', against: [] });
  assert.ok(button('What was asked for') && button('Check what was said about it'));
});

test('nothing changed, and a folder without an earlier version, are told in words that say what to do', () => {
  const none = { files: [], functions: [], findings: [], impact: { entries: [], tests: [], kept: [] }, counts: { wrong: 0, look: 0, unseen: 0 }, verdict: 'holds', summary: 'Nothing changed.', since: demo.result.since, until: demo.result.until };
  show({ data: none, said: '', against: [] });
  assert.match(all('h1')[0].textContent, /Holds/);
  assert.equal(button('Copy for the assistant'), undefined);
  page.send({ type: 'error', code: 'git-missing', message: 'x', settings: { language: 'en' } });
  assert.ok(text().includes('No earlier version to compare with') && text().includes('Commit a version you trust'));
  show();
  assert.match(all('h1')[0].textContent, /Does not hold/);
});

test('a page in Chinese says what was found in Chinese, one in English does not', () => {
  show({ settings: { language: 'zh' } });
  assert.ok(text().includes('任务要求 impute_missing 保持原样，但它变了') && text().includes('处没有通过检查'));
  assert.ok(!text().includes('the task says'));
  show();
  assert.ok(text().includes('the task says to leave') && !text().includes('任务要求'));
});

test('every word of the page is there in Chinese', () => {
  const said = new Set();
  const FR = page.FR;
  const t = FR.t;
  const source = fs.readFileSync(path.join(REPO, 'media', 'check.js'), 'utf8');
  for (const m of source.matchAll(/\bt\('((?:[^'\\]|\\.)+)'/g)) said.add(m[1].replace(/\\'/g, "'"));
  for (const m of source.matchAll(/^ {4}\['\w+', '([^']+)', '([^']+)'\]/gm)) { said.add(m[1]); said.add(m[2]); }
  for (const m of (/const KEPT = \{([^}]+)\}/.exec(source)[1]).matchAll(/: '([^']+)'/g)) said.add(m[1]);
  for (const m of (/const CHANGE = \{([^}]+)\}/.exec(source)[1]).matchAll(/: '([^']+)'/g)) said.add(m[1]);
  for (const m of (/const VERDICT = \{([^}]+)\}/.exec(source)[1]).matchAll(/\['([^']+)'/g)) said.add(m[1]);
  assert.ok(said.size > 50, 'the words were found: ' + said.size);
  FR.setLanguage('zh');
  const missing = Array.from(said).filter((s) => t(s) === s);
  FR.setLanguage('en');
  assert.deepEqual(missing, []);
});

// -- the host ----------------------------------------------------------------------------

async function host(t, closed) {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'flow check ')));
  const root = path.join(base, 'project');
  fs.mkdirSync(root);
  const write = (name, body) => fs.writeFileSync(path.join(root, name), body);
  const git = (...args) => {
    const r = cp.spawnSync('git', ['-C', root, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false'].concat(args), { encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr);
  };
  write('fit.py', 'def run(rows):\n    return sum(rows) / 2\n');
  git('init', '-q');
  git('add', '-A');
  git('commit', '-q', '-m', 'first');
  const stub = require('./vscode_stub').create({ workspaceFolder: root, extensionPath: REPO });
  const load = Module._load;
  Module._load = function (id, ...args) { return id === 'vscode' ? stub.vscode : load.call(this, id, ...args); };
  for (const name of ['check', 'panel', 'record', 'assistant', 'watch']) delete require.cache[require.resolve('../../src/' + name)];
  require('../../src/record');
  require('../../src/panel');
  const { CheckPanel } = require('../../src/check');
  require('../../src/assistant');
  const { Watch } = require('../../src/watch');
  Module._load = load;
  t.after(() => {
    stub.stop();
    // Git leaves read-only objects in this temporary repository on Windows.
    if (process.platform === 'win32') {
      const objects = path.join(root, '.git', 'objects');
      for (const name of fs.readdirSync(objects, { recursive: true })) {
        const file = path.join(objects, name);
        if (fs.lstatSync(file).isFile()) fs.chmodSync(file, 0o600);
      }
    }
    fs.rmSync(base, { recursive: true, force: true, maxRetries: 5 });
  });
  const py = require('../../src/python');
  const python = await py.findPython([{ command: 'python', args: [] }]);
  const calls = [];
  const shown = [];
  const settings = {};
  const self = {
    context: { workspaceState: stub.memento(), subscriptions: [] }, roots: async () => [root],
    config: () => ({ get: (name, fallback) => (name in settings ? settings[name] : fallback) }),
    extensionPath: REPO, language: () => 'en', log() {}, showError: (e) => shown.push(e),
    python: async () => python, storeDir: () => null, storeDirResolved: (dir) => path.join(dir, '.flowreview'),
    cli: (dir, args, stdin) => { calls.push([args, stdin]); return py.run(python, REPO, args, { root: dir, stdin }); },
  };
  const panel = closed ? null : await CheckPanel.open(self, root);
  return { panel, root, write, git, calls, shown, stub, CheckPanel, vscode: stub.vscode, self, settings, Watch };
}

test('the host: what is asked for while a check runs is answered by the last answer, not by an older one', async (t) => {
  const { panel, write, calls } = await host(t);
  assert.equal(panel.data.verdict, 'holds');
  calls.length = 0;
  write('fit.py', 'def run(rows):\n    return sum(rows) / 3\n');
  const first = panel.load();
  const second = panel.onMessage({ type: 'said', text: 'I changed `walk_rows`.' });
  await Promise.all([first, second]);
  assert.equal(calls.length, 2, 'asked once more, not once for every wish');
  assert.deepEqual(calls[1][1], { said: 'I changed `walk_rows`.' });
  assert.ok(panel.data.findings.some((f) => f.kind === 'report-name'), JSON.stringify(panel.data.findings));
  assert.ok(panel.data.findings.some((f) => f.kind === 'value'));
});

test('the host: another version to compare with is picked from the history; a commit can be looked at by itself', async (t) => {
  const { panel, write, git, vscode, stub } = await host(t);
  write('fit.py', 'def run(rows):\n    return sum(rows) / 3\n');
  git('commit', '-q', '-am', 'second');
  write('fit.py', 'def run(rows):\n    return sum(rows) / 4\n');
  await panel.load();
  assert.equal(panel.data.functions[0].steps[0].before, 'return sum(rows) / 3');
  vscode.window.showQuickPick = async (items) => { stub.state.offered = items; return items.find((i) => i.since && i.since.label === 'first' && !i.until); };
  await panel.onMessage({ type: 'compare' });
  assert.deepEqual([panel.data.functions[0].steps[0].before, panel.data.functions[0].steps[0].after], ['return sum(rows) / 2', 'return sum(rows) / 4']);
  vscode.window.showQuickPick = async (items) => items.find((i) => i.until);
  await panel.onMessage({ type: 'compare' });
  assert.deepEqual([panel.data.functions[0].steps[0].before, panel.data.functions[0].steps[0].after], ['return sum(rows) / 2', 'return sum(rows) / 3']);
  vscode.window.showQuickPick = async () => undefined;
  await panel.onMessage({ type: 'compare' });
  assert.ok(panel.until, 'dismissing the list changes nothing');
});

test('the host: the tests are run only after a yes, in a terminal, and the page follows what they left in the store', async (t) => {
  const { panel, root, write, git, vscode, calls, CheckPanel } = await host(t);
  fs.mkdirSync(path.join(root, 'tests'));
  write(path.join('tests', 'test_fit.py'), 'import unittest\n\nfrom fit import run\n\n\nclass T(unittest.TestCase):\n    def test_run(self):\n        self.assertEqual(run([1, 2]), 1)\n');
  git('add', '-A');
  git('commit', '-q', '-m', 'a test');
  write('fit.py', 'def run(rows):\n    return sum(rows) / 3\n');
  await panel.load();
  assert.equal(panel.data.verdict, 'unknown');
  const asked = [];
  vscode.window.showWarningMessage = async (message, options) => { asked.push(options); return undefined; };
  assert.equal(await panel.onMessage({ type: 'runTests' }), null);
  assert.match(asked[0].detail, /EXECUTES your code[\s\S]*: 1 test file\./);
  assert.ok(asked[0].modal);
  assert.match(asked[0].detail, /run up to four times[\s\S]*in a copy in the temporary folder[\s\S]*can write files and use the network/);
  const sent = [];
  vscode.window.showWarningMessage = async (message, options, go) => go;
  vscode.window.createTerminal = (o) => ({ show() {}, sendText: (line) => sent.push([o.cwd, line]) });
  const job = await panel.onMessage({ type: 'runTests' });
  assert.equal(sent.length, 1);
  assert.equal(sent[0][0], root);
  assert.deepEqual(job.argv.slice(1), ['--root', root.split(path.sep).join('/'), '--changed']);
  const done = cp.spawnSync(job.python, job.argv, { cwd: root, encoding: 'utf8' });
  assert.equal(done.status, 0, done.stdout + done.stderr);
  for (let i = 0; i < 100 && !panel.data.tested; i++) await new Promise((r) => setTimeout(r, 100)); // nobody reloads it
  assert.deepEqual([panel.data.verdict, panel.data.tested.passed, panel.data.tested.state], ['holds', 1, 'current']);
  await panel.onMessage({ type: 'copy' });
  assert.match(await vscode.env.clipboard.readText(), /were run on this code/);
  calls.length = 0;
  CheckPanel.runsChanged(path.join(root + '-other', '.flowreview', 'runs', 'r_1.json'));
  assert.equal(panel.loading, null);
  CheckPanel.runsChanged(path.join(root, '.flowreview', 'runs', 'r_1.json'));
  await panel.loading;
  assert.equal(calls.length, 1);
});

test('the host: the task is held against the change with the real command, and goes with the report', async (t) => {
  const { panel, calls, write } = await host(t);
  write('fit.py', 'def run(rows):\n    return sum(rows) / 3\n');
  await panel.onMessage({ type: 'asked', text: 'Do not change `run`.' });
  assert.deepEqual(calls.at(-1)[1], { task: 'Do not change `run`.' });
  assert.equal(panel.data.verdict, 'fails');
  assert.deepEqual(panel.data.findings.filter((f) => f.level === 'wrong').map((f) => [f.kind, f.task.line]), [['asked-not-to', 1]]);
  await panel.onMessage({ type: 'said', text: 'I changed `run`.' });
  assert.deepEqual(calls.at(-1)[1], { task: 'Do not change `run`.', said: 'I changed `run`.' });
  await panel.onMessage({ type: 'asked', text: ' ' });
  assert.deepEqual(calls.at(-1)[1], { said: 'I changed `run`.' });
  assert.notEqual(panel.data.verdict, 'fails');
});

test('the host: numbers are looked up only where the person said, and forgotten with the report', async (t) => {
  const { panel, root, write, vscode, calls } = await host(t);
  fs.mkdirSync(path.join(root, 'out'));
  write(path.join('out', 'r.json'), '{"effect": 4.375}');
  await panel.onMessage({ type: 'said', text: 'The effect is 4.375, and it was 4.812.' });
  assert.equal(panel.data.numbers, undefined);
  vscode.window.showOpenDialog = async () => [vscode.Uri.file(path.join(root, 'out'))];
  await panel.onMessage({ type: 'against', folders: true });
  assert.deepEqual([panel.data.numbers.found.length, panel.data.numbers.missing.map((n) => n.text)], [1, ['4.812']]);
  assert.equal(panel.shown(path.join(root, 'out')), 'out');
  await panel.onMessage({ type: 'said', text: '' });
  assert.deepEqual([panel.against, calls.at(-1)[1], calls.at(-1)[0].includes('--against')], [[], undefined, false]);
});

test('the host: what was pasted for a change is forgotten with it, and not held against the next one', async (t) => {
  const { panel, write } = await host(t);
  const was = 'def run(rows):\n    return sum(rows) / 2\n';
  await panel.onMessage({ type: 'said', text: 'No functional changes.' });
  assert.equal(panel.said, 'No functional changes.', 'pasted before anything changed: it waits for the change');
  write('fit.py', 'def run(rows):\n    return sum(rows) / 3\n');
  await panel.load();
  assert.ok(panel.data.findings.some((f) => f.kind === 'report-same'), JSON.stringify(panel.data.findings));
  write('fit.py', 'def run(rows):\n    return sum(rows) / 4\n');
  await panel.onMessage({ type: 'asked', text: 'Divide by four.' });
  assert.deepEqual([panel.said, panel.asked], ['No functional changes.', 'Divide by four.'], 'the same change goes on');
  write('fit.py', was);
  write('other.py', 'def other(x):\n    return x\n');
  await panel.load();
  assert.deepEqual([panel.said, panel.asked, panel.data.files.map((f) => f.path)], ['', '', ['other.py']]);
  assert.ok(!panel.data.findings.some((f) => /^(report|asked)-/.test(f.kind)), JSON.stringify(panel.data.findings));
  panel.panel.dispose();
});

test('the host: a notebook that calls what changed is told of, and its cell is opened as a cell', async (t) => {
  const { panel, write } = await host(t);
  const cell = (source) => ({ cell_type: 'code', source, metadata: {}, outputs: [] });
  write('look.ipynb', JSON.stringify({ cells: [cell('from fit import run'), { cell_type: 'markdown', source: 'then', metadata: {} }, cell('%time run([1])')], metadata: {}, nbformat: 4, nbformat_minor: 5 }));
  write('fit.py', 'def run(rows, scale):\n    return sum(rows) / scale\n');
  await panel.load();
  const found = panel.data.findings.filter((f) => f.file === 'look.ipynb');
  assert.deepEqual(found.map((f) => [f.level, f.kind, f.cell]), [['wrong', 'call', 3]]);
  show({ data: panel.data });
  assert.ok(button('look.ipynb').click());
  assert.deepEqual(page.posted.at(-1), { type: 'openSource', file: 'look.ipynb', line: 1, cell: 3 });
  const opened = await panel.onMessage(page.posted.at(-1));
  assert.equal(path.basename(opened.notebook.uri.fsPath), 'look.ipynb');
  assert.deepEqual([opened.options.selections[0].start, opened.options.selections[0].end], [2, 3]);
  panel.panel.dispose();
});

test('the host: a saved file of this project is checked again, one of another folder is not', async (t) => {
  const { panel, root, write, calls, CheckPanel } = await host(t);
  calls.length = 0;
  write('fit.py', 'def run(rows):\n    return total(rows)\n');
  CheckPanel.sourceChanged([path.join(root + '-other', 'fit.py')]);
  assert.equal(panel.loading, null);
  CheckPanel.sourceChanged([path.join(root, 'fit.py')]);
  await panel.loading;
  assert.equal(calls.length, 1);
  assert.equal(panel.data.verdict, 'fails');
  panel.panel.dispose();
  assert.equal(CheckPanel.count(), 0);
});

test('the hook that is copied runs as it is typed, in every shell found, and says what changed', async (t) => {
  const { root, write, vscode, panel } = await host(t);
  const { copyHook } = require('../../src/check'); // the one that was loaded with this editor
  panel.panel.dispose();
  const python = await require('../../src/python').findPython([{ command: 'python', args: [] }]);
  const text = await copyHook({ python: async () => python, extensionPath: REPO, language: () => 'en' });
  assert.equal(await vscode.env.clipboard.readText(), text);
  const command = JSON.parse(text).hooks.Stop[0].hooks[0].command;
  assert.ok(!command.includes('\\'), command);
  const sent = JSON.parse(text).hooks.UserPromptSubmit[0].hooks[0];
  assert.deepEqual([sent.command, sent.timeout], [command, 10]);
  assert.match(await copyHook({ python: async () => python, extensionPath: REPO, language: () => 'zh' }), /--hook --lang zh"/);
  const shells = process.platform === 'win32'
    ? [['cmd.exe', ['/d', '/s', '/c', '"' + command + '"'], true], ['powershell.exe', ['-NoProfile', '-Command', command]], ['C:/Program Files/Git/bin/bash.exe', ['-c', command]]]
    : [['sh', ['-c', command]]];
  let ran = 0;
  shells.forEach(([shell, args, verbatim], i) => {
    const said = JSON.stringify({ hook_event_name: 'UserPromptSubmit', session_id: 's', cwd: root, prompt: 'Do not change `run`.' });
    const kept = cp.spawnSync(shell, args, { cwd: root, input: said, encoding: 'utf8', windowsVerbatimArguments: !!verbatim });
    if (kept.error && kept.error.code === 'ENOENT') return;
    assert.deepEqual([kept.status, kept.stdout], [0, '']); // what is printed there, the assistant reads
    write('fit.py', 'def run(rows):\n    return sum(rows) / ' + (3 + i) + '\n');
    const event = JSON.stringify({ hook_event_name: 'Stop', session_id: 's', cwd: root, last_assistant_message: 'Changed `run`.' });
    const r = cp.spawnSync(shell, args, { cwd: root, input: event, encoding: 'utf8', windowsVerbatimArguments: !!verbatim });
    if (r.error && r.error.code === 'ENOENT') return;
    ran += 1;
    assert.equal(r.status, 0, shell + ': ' + r.stderr);
    assert.match(JSON.parse(r.stdout).systemMessage, /^Flow Review: DOES NOT HOLD[^]*the task says to leave `run` as it is, and it changed/, shell + ': ' + r.stdout);
  });
  assert.ok(ran > 0);
});

test('the host: a call is made on both versions only after a yes that says so, and the page has the two side by side', async (t) => {
  const { panel, root, write, git, vscode, CheckPanel } = await host(t);
  fs.mkdirSync(path.join(root, 'tests'), { recursive: true });
  write(path.join('tests', 'test_fit.py'), 'import unittest\n\nfrom fit import run\n\n\nclass T(unittest.TestCase):\n    def test_run(self):\n        got = run([1, 2])\n        self.assertTrue(got)\n');
  git('add', '-A');
  git('commit', '-q', '-m', 'a test');
  write('fit.py', 'def run(rows):\n    return sum(rows) / 3\n');
  await panel.load();
  const key = 'tests/test_fit.py::T.test_run';
  assert.deepEqual(panel.data.ran.beside, { kind: 'test', tests: [key] });
  const asked = [];
  vscode.window.showWarningMessage = async (message, options) => { asked.push(options); return undefined; };
  vscode.window.createTerminal = () => assert.fail('nothing runs without a yes');
  assert.equal(await panel.onMessage({ type: 'beside' }), null);
  assert.ok(asked[0].modal);
  assert.match(asked[0].detail, /tests\/test_fit\.py::T\.test_run[\s\S]*EXECUTES your code[\s\S]*twice[\s\S]*version before the change/);
  // a run recorded from this page is made on both versions too, and its question says so
  vscode.window.showInputBox = async () => '{"rows": [1, 2]}';
  vscode.window.showQuickPick = async (items) => items[0];
  assert.equal(await panel.onMessage({ type: 'record' }), null);
  assert.match(asked[1].detail, /--beside[\s\S]*twice[\s\S]*version before the change/);
  const sent = [];
  vscode.window.showWarningMessage = async (message, options, go) => go;
  vscode.window.createTerminal = (o) => ({ show() {}, sendText: (line) => sent.push([o.cwd, line]) });
  const job = await panel.onMessage({ type: 'beside' });
  assert.equal(sent.length, 1);
  assert.deepEqual(job.argv.slice(1), ['--root', root.split(path.sep).join('/'), '--beside', '--since', panel.data.since.ref, '--test', key]);
  const done = cp.spawnSync(job.python, job.argv, { cwd: root, encoding: 'utf8' });
  assert.equal(done.status, 0, done.stdout + done.stderr);
  CheckPanel.runsChanged(path.join(root, '.flowreview', 'runs', 'r_1.json'));   // what the window's watcher says of the two runs
  await panel.loading;
  assert.deepEqual(panel.data.ran.result.map((r) => [r.name, r.after.text, r.differs]), [['got', '1.0', true]]);
  assert.equal(panel.data.ran.beside, null);
  panel.data = Object.assign({}, panel.data, { ran: Object.assign({}, panel.data.ran, { beside: { kind: 'run', run: '-r' } }) });
  assert.deepEqual((await panel.onMessage({ type: 'beside' })).argv.slice(-1), ['--like=-r'], 'a run id is no option');
});
