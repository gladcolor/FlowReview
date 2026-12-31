'use strict';
// After an assistant changed the code: the check that is made by itself (src/watch.js), what a
// person can say to what it finds, and the page of it with the flow of each changed function
// (media/check.js, media/checkflow.js). The host runs the real command on a real repository.
const test = require('node:test');
const assert = require('node:assert/strict');
const cp = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');

const REPO = path.join(__dirname, '..', '..');
const ONE = 'def run(rows, scale=2):\n    total = sum(rows)\n    return total / scale\n';

async function host(t, settings) {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'flow watch ')));
  const root = path.join(base, 'project');
  fs.mkdirSync(root);
  const write = (name, body) => fs.writeFileSync(path.join(root, name), body);
  const git = (...args) => assert.equal(cp.spawnSync('git', ['-C', root, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false'].concat(args)).status, 0);
  write('fit.py', ONE);
  write('old.py', 'def old():\n    return 1\n');
  git('init', '-q');
  git('add', '-A');
  git('commit', '-q', '-m', 'first');
  write('old.py', 'def old():\n    return 2\n');                      // not committed, and there before anybody watched
  const stub = require('./vscode_stub').create({ workspaceFolder: root, extensionPath: REPO, settings: Object.assign({ 'flowReview.pythonPath': '' }, settings) });
  const load = Module._load;
  Module._load = function (id, ...rest) { return id === 'vscode' ? stub.vscode : load.call(this, id, ...rest); };
  for (const name of ['check', 'panel', 'record', 'assistant', 'watch', 'overview', 'tree', 'extension']) delete require.cache[require.resolve('../../src/' + name)];
  const api = await stub.vscode.extensions.getExtension('flowreview-local.flow-review').activate();
  Module._load = load;
  const { vscode, state } = stub;
  const python = await require('../../src/python').findPython([{ command: 'python', args: [] }]);
  const place = (kind) => path.join(os.tmpdir(), 'flowreview-' + kind + '-' + require('node:crypto').createHash('sha256').update(process.platform === 'win32' ? root.toLowerCase() : root).digest('hex').slice(0, 16));
  t.after(() => {
    stub.stop();
    for (const p of Array.from(api.CheckPanel.panels.values())) p.panel.dispose();
    for (const kind of ['seen', 'start']) fs.rmSync(place(kind), { force: true });
    if (process.platform === 'win32') cp.spawnSync('attrib', ['-R', path.join(root, '.git', '*'), '/S']);
    fs.rmSync(base, { recursive: true, force: true, maxRetries: 5 });
  });
  Object.assign(api.watch, { settle: 300, pause: 600, quiet: 60000 });
  const until = async (what, say) => {
    for (let i = 0; i < 150; i++) {
      const got = await what();
      if (got) return got;
      await new Promise((r) => setTimeout(r, 100));
    }
    throw new Error('did not happen: ' + say + '\n' + state.log.slice(-8).join('\n'));
  };
  await until(() => state.log.some((l) => /--mark start - \d/.test(l)), 'watching began');
  const page = () => api.CheckPanel.get(root);
  const still = () => new Promise((r) => setTimeout(r, 1500));
  return { api, root, write, git, vscode, state, until, page, still, python, watch: api.watch, deaf: () => stub.stop() };
}

test('a check that takes a while says so in the status bar, and then what was there before', async (t) => {
  const { api, root, write, state, watch, deaf } = await host(t, { 'flowReview.afterChange': 'status' });
  deaf();
  const real = api.watch.host.cli.bind(api.watch.host);
  let go;
  watch.slow = 20;
  watch.host.cli = async (...args) => { await new Promise((r) => { go = r; }); return real(...args); };
  t.after(() => { watch.host.cli = real; });
  const waiting = async () => { while (!go) await new Promise((r) => setTimeout(r, 10)); await new Promise((r) => setTimeout(r, 80)); };
  const release = () => { const f = go; go = null; f(); };
  const st = watch.of(root);

  let look = watch.look(st);
  await waiting();
  assert.equal(state.status.visible, true);
  assert.match(state.status.text, /Checking the change/);
  assert.match(state.status.tooltip, /Nothing is run/);
  release();
  await look;
  assert.equal(state.status.visible, false, 'nothing changed, and nothing stays there');

  write('fit.py', ONE.replace('rows, scale=2', 'rows, scale'));
  st.outside = true;
  look = watch.look(st);
  await waiting();
  assert.match(state.status.text, /Checking the change/);
  release();
  await look;
  const said = state.status.text;
  assert.match(said, /Change: /);
  assert.doesNotMatch(said, /Checking/);

  look = watch.look(st);
  await waiting();
  assert.match(state.status.text, /Checking the change/);
  st.revision++;                                                              // it has changed again meanwhile: this answer is not told
  release();
  await look;
  assert.equal(state.status.text, said);
});

test('a change that cannot be checked is said to be that, and a commit makes it one that can', async (t) => {
  const { root, write, git, until, page, state, watch } = await host(t);
  fs.renameSync(path.join(root, '.git'), path.join(root, '..', 'git kept'));
  write('fit.py', ONE.replace('total = sum(rows)', 'summed = sum(rows)'));
  await until(() => state.status.visible && /Change not checked/.test(state.status.text), 'the status bar says that nobody checked it');
  assert.match(state.status.tooltip, /Open the folder of one project/);
  assert.equal(page(), null);
  git('init', '-q');                                                          // a repository without a commit: the same
  write('fit.py', ONE.replace('scale=2', 'scale=5'));
  await watch.look(watch.of(root));
  assert.match(state.status.text, /Change not checked/);
  fs.rmSync(path.join(root, '.git'), { recursive: true, force: true, maxRetries: 5 });
  fs.renameSync(path.join(root, '..', 'git kept'), path.join(root, '.git'));
  write('fit.py', ONE.replace('total = sum(rows)', 'summed = sum(rows)'));
  await until(() => page() && page().data && /1 wrong/.test(state.status.text), 'it is checked now');
});

test('the assistant goes to a branch of its own and commits there: the status bar does not stay empty', async (t) => {
  const { root, write, git, until, page, state, watch } = await host(t);
  git('commit', '-q', '-a', '-m', 'second');
  await watch.host.cli(root, ['check-change', '--mark', 'start']);
  git('checkout', '-q', '-b', 'fix', 'HEAD~1');
  write('fit.py', ONE.replace('total = sum(rows)', 'summed = sum(rows)'));
  git('commit', '-q', '-a', '-m', 'on a branch of its own');
  await until(() => state.status.visible && /commits not looked at/.test(state.status.text), 'the status bar says what was not looked at');
  assert.equal(page(), null, 'going to another branch opens no page');
});

test('an assistant changes a file: the page opens beside without taking the keyboard, with this change only, and the status bar says the verdict', async (t) => {
  const { write, until, page, state } = await host(t);
  assert.equal(page(), null);
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await until(() => page() && page().data && page().ready && !page().loading, 'the page opened');
  const panel = state.panels.at(-1);
  assert.deepEqual(panel.viewColumn, { viewColumn: -2, preserveFocus: true });
  assert.deepEqual([page().data.since.moment, page().data.functions.map((f) => f.key)], ['start', ['fit.py::run']]);
  assert.equal(page().data.flows[0].parameters.find((p) => p.name === 'scale').after, '3');
  assert.match(panel.webview.html, /img-src data:/);
  const sent = await until(() => state.messages.find((m) => m.type === 'check'), 'the page was given the check');
  assert.deepEqual([sent.meant, sent.repeat, sent.canRepeat], [[], false, true]);
  assert.ok(state.status.visible);
  assert.match(state.status.text, /Change: 1/);
  // it goes on, and breaks something: the same page follows
  write('fit.py', ONE.replace('total = sum(rows)', 'summed = sum(rows)'));
  await until(() => /wrong/.test(state.status.text), 'the status bar says that it is wrong');
  assert.equal(state.panels.length, 1);
  assert.equal(page().data.verdict, 'fails');
});

test('the editor does not tell of a change: it is found, the page opens, and the page follows the next one', async (t) => {
  const { write, until, page, state, still, watch, deaf } = await host(t);
  const sweep = watch.host.sweep;
  await sweep.look();
  deaf();                                         // from here on nobody tells of anything
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await still();
  assert.equal(page(), null, 'as it was before: nothing happens');
  Object.assign(sweep, { fresh: 300, every: 400 });
  sweep.look();
  await until(() => page() && page().data && !page().loading, 'the page opened');
  assert.deepEqual(page().data.functions.map((f) => f.key), ['fit.py::run']);
  assert.ok(state.log.some((l) => /did not tell of 1 changed file: fit\.py/.test(l)));
  write('fit.py', ONE.replace('total = sum(rows)', 'summed = sum(rows)'));
  await until(() => page().data.verdict === 'fails', 'the page follows');
});

test('what the person saves is theirs: nothing opens; and with "status" or "off" nothing opens either', async (t) => {
  const { write, vscode, state, still, page, root, watch } = await host(t);
  const file = path.join(root, 'fit.py');
  await vscode.window.showTextDocument(vscode.Uri.file(file));
  vscode.workspace.__willSave(state.activeEditor.document, 1);
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await still();
  assert.deepEqual([page(), state.status.visible], [null, false]);
  // a document an assistant edits and saves inside the editor is not the one in front of the person
  watch.saved.clear();
  vscode.workspace.__willSave(await vscode.workspace.openTextDocument(path.join(root, 'old.py')), 1);
  assert.equal(watch.saved.size, 0);
});

test('"status" tells and does not open; a page that was closed does not come back while the same work goes on', async (t) => {
  const { write, until, page, state, api, still, watch } = await host(t, { 'flowReview.afterChange': 'status' });
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await until(() => state.status.visible, 'the status bar says it');
  assert.equal(page(), null);
  watch.mode = () => 'open';
  write('fit.py', ONE.replace('scale=2', 'scale=4'));
  await until(page, 'it opens where that is wanted');
  page().panel.dispose();
  write('fit.py', ONE.replace('scale=2', 'scale=5'));
  await still();
  assert.equal(page(), null);
  assert.equal(api.CheckPanel.count(), 0);
  watch.quiet = 0;
  write('fit.py', ONE.replace('scale=2', 'scale=6'));
  await until(page, 'after a break it opens again');
});

test('seen: what was looked at is not told again, what comes after it is, and what was not looked at cannot be called seen', async (t) => {
  const { write, until, page, state, vscode, root } = await host(t);
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await until(() => page() && page().data && page().ready && !page().loading, 'the page opened');
  write('fit.py', ONE.replace('scale=2', 'scale=4'));             // the page does not have this yet
  await page().onMessage({ type: 'seen' });
  assert.match(state.notices.at(-1), /has changed since this was drawn/);
  assert.equal(page().data.flows[0].parameters.find((p) => p.name === 'scale').after, '4');
  await page().onMessage({ type: 'seen' });
  assert.deepEqual([page().data.since.moment, page().data.files], ['seen', []]);
  assert.equal(state.status.visible, false);
  write('fit.py', ONE.replace('scale=2', 'scale=4').replace('sum(rows)', 'max(rows)'));
  await until(() => page().data.files.length, 'the next change');
  assert.deepEqual(page().data.flows[0].parameters.filter((p) => p.change && p.name === 'scale'), []);
  // and the whole is one choice away
  vscode.window.showQuickPick = async (items) => { state.offered = items.map((i) => i.label); return items.find((i) => i.label === 'The last commit'); };
  await page().onMessage({ type: 'compare' });
  assert.deepEqual(state.offered.slice(0, 3), ['What you saw last', 'When watching began', 'The last commit']);
  assert.deepEqual(page().data.functions.map((f) => f.key).sort(), ['fit.py::run', 'old.py::old']);
  assert.ok(!fs.existsSync(path.join(root, '.flowreview')), 'looking writes nothing into the project');
});

test('a finding can be called meant, taken back, and handed on to be repaired', async (t) => {
  const { write, until, page, state, vscode, root } = await host(t, { 'flowReview.assistant': 'custom', 'flowReview.assistantCommand': 'helper {task}' });
  const { idOf } = require('../../src/check');
  write('fit.py', 'def run(rows, scale=3):\n    total = sum(rows)\n    return totl / scale\n');
  await until(() => page() && page().data && page().ready && !page().loading, 'the page opened');
  const look = page().data.findings.find((f) => f.level === 'look');
  const wrong = page().data.findings.find((f) => f.level === 'wrong');
  assert.ok(look && wrong, JSON.stringify(page().data.findings));
  await page().onMessage({ type: 'meant', id: idOf(look), on: true });
  assert.deepEqual(state.messages.filter((m) => m.type === 'check').at(-1).meant, [idOf(look)]);
  await page().load();
  assert.deepEqual(state.messages.filter((m) => m.type === 'check').at(-1).meant, [idOf(look)], 'it stays through the next check');
  await page().onMessage({ type: 'copy' });
  assert.match(await vscode.env.clipboard.readText(), /The person said that these are meant\. Leave them as they are:\n- fit\.py::run: /);
  // not without a yes
  vscode.window.__script([]);
  assert.equal(await page().onMessage({ type: 'repair' }), null);
  assert.equal(vscode.window.__terminals().length, 0);
  assert.match(vscode.window.__dialogs().at(-1).detail, /EDIT files in/);
  vscode.window.__script([{ button: 'Start custom' }]);
  const job = await page().onMessage({ type: 'repair', id: idOf(wrong) });
  assert.equal(job.cwd, root);
  assert.match(vscode.window.__terminals()[0].sent[0], /^helper .*assistant-task-repair-\w+\.md$/);
  const task = fs.readFileSync(job.file, 'utf8');
  assert.match(task, /1\. WRONG, `fit\.py:3` in `run`: /);
  assert.match(task, /check-change --from start --text/);
  assert.ok(task.includes('Leave them as they are') && task.includes(look.text) && !/2\. TO LOOK AT/.test(task));
  await page().onMessage({ type: 'meant', id: idOf(look), on: false });
  assert.deepEqual(state.messages.filter((m) => m.type === 'check').at(-1).meant, []);
});

test('the run that is made by itself: only after a yes, once for each state of the code, never on what a run has shown', async (t) => {
  const { write, until, page, state, vscode, root, python, watch, still } = await host(t);
  const run = (argv) => cp.spawnSync(python.command, (python.args || []).concat(argv), { cwd: root, encoding: 'utf8' });
  const first = run([path.join(REPO, 'python', 'flowreview_record.py'), '--root', root, '--entry', 'fit.py::run', '--import', '--call-json', '{"args": [[1, 2, 3]]}']);
  assert.equal(first.status, 0, first.stdout + first.stderr);
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await until(() => page() && page().data && page().ready && page().data.ran, 'the page has the run from before');
  const before = page().data.ran.before;
  assert.ok(before && before.again && !page().data.ran.after);
  await still();
  assert.equal((state.tasks || []).length, 0, 'nothing runs by itself before a person turned it on');
  vscode.window.__script([]);
  await page().onMessage({ type: 'repeat', on: true, run: before.runId });
  assert.equal(watch.repeats(root), null);
  assert.match(vscode.window.__dialogs().at(-1).detail, /EXECUTES your code[^]*nobody has read yet/);
  vscode.window.__script([{ button: 'Turn On' }]);
  await page().onMessage({ type: 'repeat', on: true, run: before.runId });
  assert.equal(state.messages.filter((m) => m.type === 'check').at(-1).repeat, true);
  write('fit.py', ONE.replace('scale=2', 'scale=4'));
  const e = await until(() => (state.tasks || [])[0], 'the run is started');
  assert.deepEqual(e.task.presentationOptions.reveal, 2);
  const done = cp.spawnSync(e.task.execution.process, e.task.execution.args, { cwd: e.task.execution.options.cwd, encoding: 'utf8' });
  assert.equal(done.status, 0, done.stdout + done.stderr);
  vscode.tasks.__ended(e, 0);
  await until(() => page().data.ran && page().data.ran.after, 'the page has the run after');
  const [row] = page().data.ran.result;
  assert.deepEqual([row.before.text, row.after.text], ['3.0', '1.5']);
  // the same code once more: it was shown
  await watch.again(watch.of(root));
  assert.equal(state.tasks.length, 1);
  await page().onMessage({ type: 'repeat', on: false });
  assert.equal(watch.repeats(root), null);
});

test('sentences by a model of this editor: after a yes, under its name, and refused when they say more than the code', async (t) => {
  const { write, until, page, vscode, state } = await host(t);
  write('fit.py', ONE.replace('scale=2', 'scale=3'));
  await until(() => page() && page().data && page().ready && !page().loading, 'the page opened');
  const asked = [];
  vscode.LanguageModelChatMessage = { User: (text) => ({ text }) };
  vscode.lm = { selectChatModels: async () => [{ name: 'Some Model', family: 'some-1', vendor: 'somebody', sendRequest: async (messages) => {
    asked.push(messages[0].text);
    const steps = JSON.parse(messages[0].text.split('\n\nSteps:\n')[1]);
    const say = [{ id: steps[0].id, text: 'Adds up the rows.' }, { id: steps[1].id, text: 'Divides by 7 and `clips` it.' }];
    return { text: (async function* () { yield 'Here it is: ' + JSON.stringify({ sentences: say }); })() };
  } }] };
  vscode.window.__script([{ pick: 'Some Model' }]);
  assert.equal(await page().onMessage({ type: 'explain', function: 'fit.py::run' }), null);
  assert.equal(asked.length, 0, 'nothing is sent without a yes');
  assert.match(vscode.window.__dialogs().at(-1).detail, /goes to this model through somebody/);
  vscode.window.__script([{ pick: 'Some Model' }, { button: 'Send' }]);
  const out = await page().onMessage({ type: 'explain', function: 'fit.py::run' });
  assert.deepEqual([out.written.length, out.refused.length], [1, 1], JSON.stringify(out));
  assert.match(state.notices.at(-1), /1 sentences written by Some Model, 1 refused/);
  await until(() => page().data.flows[0].steps.some((s) => s.says), 'the page follows the store');
  const said = page().data.flows[0].steps.find((s) => s.says).says;
  assert.deepEqual([said.text, said.by, said.author], ['Adds up the rows.', 'ai', 'ai:some-1']);
});
