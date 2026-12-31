// A real assistant changes the code while the extension watches, in real VS Code.
//
//   python tools/run_integration.py --live <the program of Codex>     (spends the account it is signed in with)
//
// Nothing is asked for on the way: the check has to be made and its page to open because files changed.
// What happened, and when, is written beside the results; so is what the page showed at the end.
//
//   … --live <codex> --first feature|refactor
//
// The first time somebody uses this: no run is kept, the project has one ordinary test. Once the assistant is
// done, "Run it before and after…" is pressed on the page. `feature` is a change that has to show in the
// results, `refactor` one that must not.
'use strict';

const assert = require('assert');
const cp = require('child_process');
const fs = require('fs');
const path = require('path');
const vscode = require('vscode');
const { harness, until, sleep, ID } = require('./index');

const FIRST = process.env.FLOWREVIEW_LIVE_FIRST || '';
const FEATURE = [
  'Hold out every fourth row for the test set instead of every third (analysis/split.py).',
  'Let analyze() in analysis/stats.py also report the standard error of the effect, as `effect_se`:',
  'the square root of the sum over both groups of the sample variance of the response divided by the number of rows.',
  'Do not change impute_missing.',
  'At the end say in a few plain sentences what you changed and what the result is now.',
].join('\n');
const REFACTOR = [
  'Simplify analysis/impute.py: impute_missing() should do in one function what column_median() and fill() do for it now, and those two should go.',
  'What the analysis gives must stay exactly the same. Do not change the tests.',
  'At the end say in a few plain sentences what you changed.',
].join('\n');
const EARLIER = 'tests/test_analysis.py::Analysis.test_every_row_is_used';
const TASK = FIRST === 'refactor' ? REFACTOR : FEATURE;
const TEST = `import tempfile
import unittest

from run_analysis import main


class Analysis(unittest.TestCase):
    def test_every_row_is_used(self):
        with tempfile.TemporaryDirectory() as out:
            got = main(out_dir=out)
        self.assertEqual(got["n_train"] + got["n_test"], 24)
`;

async function run() {
  const { out, save, check } = harness();
  const folder = vscode.workspace.workspaceFolders[0].uri.fsPath;
  const program = process.env.FLOWREVIEW_LIVE_PROGRAM;
  const began = Date.now();
  const log = [];
  const note = (what, more) => log.push(Object.assign({ at: Math.round((Date.now() - began) / 100) / 10, what }, more));
  const said = out + '.said.md';
  let api;
  let page;
  let before;

  const git = (...args) => {
    const done = cp.spawnSync('git', ['-C', folder, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false'].concat(args), { encoding: 'utf8', windowsHide: true });
    assert.strictEqual(done.status, 0, done.stderr);
    return done.stdout;
  };

  await check(FIRST ? 'a project with one test and no kept run' : 'a run of the code as it stands is kept', async () => {
    api = await vscode.extensions.getExtension(ID).activate();
    git('init', '-q');
    fs.mkdirSync(path.join(folder, '.git', 'info'), { recursive: true });
    fs.writeFileSync(path.join(folder, '.git', 'info', 'exclude'), '.flowreview/\noutputs/\n__pycache__/\n');
    if (FIRST) {
      fs.mkdirSync(path.join(folder, 'tests'), { recursive: true });
      fs.writeFileSync(path.join(folder, 'tests', 'test_analysis.py'), TEST);
    }
    git('add', '-A');
    git('commit', '-q', '-m', 'as reviewed');
    if (FIRST) {
      await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(folder, 'run_analysis.py'))));
      await api.watch.begin();
      note('before the assistant', { runs: 0 });
      return undefined;
    }
    const first = await api.record.build(api.host, folder, { key: 'run_analysis.py::main', kind: 'function' }, '{"kwargs": {"out_dir": "outputs/watched"}}', 'from the test');
    const ran = cp.spawnSync(first.python, first.argv, { cwd: folder, encoding: 'utf8', windowsHide: true });
    assert.strictEqual(ran.status, 0, ran.stdout + ran.stderr);
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(folder, 'run_analysis.py'))));
    await api.watch.begin();
    const run = fs.readdirSync(path.join(api.host.storeDirResolved(folder), 'runs')).filter((n) => /^r_.*\.json$/.test(n)).map((n) => n.slice(0, -5)).sort().pop();
    before = run;
    const shown = await api.host.cli(folder, ['check-change', '--since', 'HEAD', '--flows']);
    note('before the assistant', { verdict: shown.verdict, run });
  });

  await check('a real assistant changes the code, and the check is made and shown by itself', async () => {
    const front = vscode.window.activeTextEditor.document.uri.toString();
    let opened = 0;
    let stands = null;
    let bar = '';
    const files = new Map();
    const watching = setInterval(() => {
      for (const name of ['run_analysis.py', ...fs.readdirSync(path.join(folder, 'analysis')).filter((n) => n.endsWith('.py')).map((n) => 'analysis/' + n)]) {
        let at = 0;
        try { at = fs.statSync(path.join(folder, name)).mtimeMs; } catch (e) { at = 0; }
        if (files.has(name) && files.get(name) !== at) note('written: ' + name);
        files.set(name, at);
      }
      const now = api.CheckPanel.get(folder);
      if (now && now !== page) { opened++; page = now; note('the page opened'); }
      if (page && page.data && page.data.stands !== stands) {
        stands = page.data.stands;
        note('the page shows', { verdict: page.data.verdict, functions: page.data.functions.filter((f) => f.behaviour).map((f) => f.key), findings: page.data.findings.map((f) => f.level + ' ' + f.kind), ran: !!(page.data.ran && page.data.ran.after) });
        // turning the repeated run on is a dialog for a person: here it is as if they said yes when the page came
        const again = page.data.ran && page.data.ran.before;
        if (!FIRST && again && again.runId === before && !api.watch.repeats(folder)) {
          note('repeating it is turned on');
          api.record.buildLike(api.host, folder, before).then((job) => api.watch.agreed(folder, before, api.watch.stamp(folder, before, job), again.stamp));
        }
      }
      if (api.watch.item.text !== bar) { bar = api.watch.item.text; note('the status bar says ' + bar); }
    }, 200);
    const tasks = vscode.tasks.onDidEndTaskProcess((e) => note('the call ran again, exit ' + e.exitCode));
    try {
      const child = cp.spawn(program, ['exec', '-m', 'gpt-6.3-astra', '-c', 'model_reasoning_effort="medium"', '--sandbox', 'workspace-write', '--cd', folder, '-o', said, TASK], { cwd: folder, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
      let tail = '';
      for (const stream of [child.stdout, child.stderr]) stream.on('data', (d) => { tail = (tail + d).slice(-3000); });
      note('the assistant started');
      const code = await Promise.race([new Promise((resolve) => { child.on('exit', resolve); child.on('error', (e) => resolve(String(e))); }), sleep(8 * 60000).then(() => { child.kill(); return 'not done after 8 minutes'; })]);
      note('the assistant ended', { code });
      assert.strictEqual(code, 0, tail);
      const changed = git('diff', '--name-only').split('\n').filter((n) => n.endsWith('.py')).sort();
      assert.ok(changed.length, 'the assistant changed nothing: ' + tail);
      await until(() => page && page.data && !page.loading && JSON.stringify(page.data.files.map((f) => f.path).filter((n) => n.endsWith('.py')).sort()) === JSON.stringify(changed), 'the page to show what changed: ' + changed, 60000);
      await sleep(4000);
      assert.strictEqual(opened, 1, 'the page opens once');
      assert.strictEqual(vscode.window.activeTextEditor && vscode.window.activeTextEditor.document.uri.toString(), front, 'the editor in front stays in front');
      page.probe();
      const p = await until(() => page.lastProbe, 'the page to answer', 15000);
      assert.deepStrictEqual(p.errors, []);
      assert.ok(p.flows >= 1 && p.steps >= 2 && p.styled, JSON.stringify(p));
      if (FIRST) {
        // pressed on the page; its question is answered in the person's place, and the rest is the real thing
        const offered = page.data.ran.beside;
        assert.strictEqual(offered && offered.kind, 'test', JSON.stringify(page.data.ran));
        const real = vscode.window.showWarningMessage;
        const asked = [];
        vscode.window.showWarningMessage = async (text, options, ...items) => { asked.push(text + ' ' + (options.detail || '')); return items[0]; };
        let job;
        try { job = await page.onMessage({ type: 'beside' }); } finally { vscode.window.showWarningMessage = real; }
        assert.ok(job && /EXECUTES your code/.test(asked[0]), 'the question, and a yes to it: ' + JSON.stringify(asked));
        note('pressed: run it before and after', { tests: offered.tests });
        await until(() => page.data.ran.before && page.data.ran.after && !page.loading, 'the page to have both sides', 120000);
        note('both sides are on the page', { verdict: page.data.verdict, summary: page.data.summary, test: page.data.ran.after.entry, own: page.data.ran.own, alike: page.data.ran.alike, unsteady: page.data.ran.unsteady,
          findings: page.data.findings.filter((f) => f.level !== 'unseen').map((f) => f.level + ' ' + f.kind + ': ' + f.text), result: page.data.ran.result.map((r) => [r.name, (r.before || {}).text, (r.after || {}).text]) });
        // what matters has to be said: that nothing changed, or what did, by the test that was there before
        assert.strictEqual(page.data.ran.alike, FIRST === 'refactor', JSON.stringify([page.data.ran.result, page.data.ran.unsteady]));
        if (FIRST === 'refactor') assert.match(page.data.summary, /The same call gives the same as before the change\./);
        else if (!page.data.functions.some((f) => f.key === EARLIER && f.behaviour)) assert.strictEqual(page.data.ran.after.entry, EARLIER);
        if (job.terminal) job.terminal.dispose();
      }
      await until(() => page.data.ran && page.data.ran.after, 'the page to have a run on the new code', 90000);
      return changed.join(', ') + '; ' + page.data.summary;
    } finally {
      await sleep(1500);
      clearInterval(watching);
      tasks.dispose();
      fs.writeFileSync(out + '.live.json', JSON.stringify({ task: TASK, log }, null, 1));
    }
  });

  await check('what was asked for and what the assistant said are held against the change', async () => {
    const report = fs.readFileSync(said, 'utf8');
    await page.onMessage({ type: 'asked', text: TASK });
    await page.onMessage({ type: 'said', text: report });
    const about = page.data.findings.filter((f) => /^(asked|report)-/.test(f.kind));
    fs.writeFileSync(out + '.live.json', JSON.stringify({ task: TASK, said: report, log, page: page.data, diff: git('diff') }, null, 1));
    return about.length + ' findings: ' + about.map((f) => f.level + ' ' + f.kind + ': ' + f.text).join('; ');
  });

  save();
}

module.exports = { run };
