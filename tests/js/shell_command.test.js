'use strict';
// What Flow Review types into a terminal has to work as typed, in the shell
// the person has. The other tests start the recorder as a program with a list
// of arguments, which no shell ever reads. Here the line itself is given to
// every shell found on this machine the way a terminal gives it: as a line on
// its standard input.
const test = require('node:test');
const assert = require('node:assert/strict');
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const Module = require('module');

const REPO = path.join(__dirname, '..', '..');
const shell = require('../../src/shell.js');

function findPython() {
  for (const cand of ['python', 'python3']) {
    const r = cp.spawnSync(cand, ['-I', '-c', 'import sys; print(sys.executable if sys.version_info[:2] >= (3, 9) else "")'], { encoding: 'utf8' });
    if (r.status === 0 && r.stdout.trim()) return r.stdout.trim();
  }
  return null;
}

function onPath(name) {
  const r = cp.spawnSync(process.platform === 'win32' ? 'where' : 'which', [name], { encoding: 'utf8' });
  return r.status === 0 ? r.stdout.split(/\r?\n/).map((s) => s.trim()).filter(Boolean) : [];
}

/** The shells of this machine, each with how a line is typed into it. */
function shells() {
  const out = [];
  const add = (name, exe, args, feed) => {
    if (exe && fs.existsSync(exe)) out.push({ name, exe, args, feed, kind: shell.kindOf(exe) });
  };
  if (process.platform === 'win32') {
    const sys = process.env.SystemRoot || 'C:\\Windows';
    const ps = ['-NoProfile', '-NonInteractive', '-Command', '-'];
    add('Windows PowerShell', path.join(sys, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ps, (c) => c + '\r\n');
    add('PowerShell 7', onPath('pwsh')[0], ps, (c) => c + '\r\n');
    add('cmd', path.join(sys, 'System32', 'cmd.exe'), ['/d', '/q'], (c) => c + '\r\nexit\r\n');
    // Git Bash: beside git, not the `bash.exe` of Windows that starts a Linux
    let dir = path.dirname(onPath('git')[0] || '');
    for (let i = 0; dir && i < 4; i++, dir = path.dirname(dir)) {
      const bash = path.join(dir, 'bin', 'bash.exe');
      if (fs.existsSync(bash) && !/System32/i.test(bash)) {
        add('Git Bash', bash, ['--noprofile', '--norc'], (c) => c + '\nexit\n');
        break;
      }
    }
  } else {
    for (const name of ['bash', 'zsh', 'sh']) add(name, onPath(name)[0], [], (c) => c + '\nexit\n');
  }
  return out;
}

function type(s, command, cwd) {
  return cp.spawnSync(s.exe, s.args, { input: s.feed(command), encoding: 'utf8', cwd, timeout: 120000, windowsHide: true });
}

const slash = (p) => String(p).split(path.sep).join('/');

// Words that one shell or another reads in its own way.
const WORDS = [
  'plain', 'a b', "it's", 'say "hi" now', '$HOME', '$env:TEMP', '%PATH%', '100%', 'a,b', '@x', '@C:/x/call.json',
  'C:\\dir with space\\', 'C:\\nospace\\', 'back\\slash', '\\\\server\\share', 'q\\"x', 'semi;colon', 'amp&ersand',
  '(paren)', '^caret', '!bang', 'back`tick', '', '--flag=1', 'run.py::main', 'tab\there', '*.py', '~', '{a}', '<in>',
  'a|b', "Read the task in 'C:/x y/t.md' and carry it out.",
  // a quote and a space in one word: Windows PowerShell 5 puts its own quotes round a word only when
  // a space stands outside its count of quotes, so these it used to hand on in pieces
  'x" y "z', '" start', 'a "b c" d', 'ends with a quote "', 'back\\" slash and space', 'it\'s "so" said',
  'a" --scenario sc_0123456789 --changed-inputs --label "b',
  'a\nb', 'a\rb', 'a\r\nb', 'a" b\nc"', "a\n$HOME and it's `quoted`",
];

test('a word typed for a shell reaches the program as it is, in every shell found here', { timeout: 300000 }, (t) => {
  const python = findPython();
  if (!python) return t.skip('no Python 3.9+ on PATH');
  const found = shells();
  if (!found.length) return t.skip('no shell found');
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'flowreview words (1) & co '));
  try {
    const dump = path.join(base, 'dump.py');
    fs.writeFileSync(dump, 'import json, sys\nopen(sys.argv[1], "w", encoding="utf-8").write(json.dumps(sys.argv[2:]))\n');
    for (const s of found) {
      const out = path.join(base, 'out-' + s.kind + '-' + found.indexOf(s) + '.json');
      const words = WORDS.filter((word) => {
        if (s.kind !== 'cmd' || !/[\r\n]/.test(word)) return true;
        assert.throws(() => shell.quote(word, s.kind), /line break/);
        return false;
      });
      const command = shell.line(slash(python), [dump, out].concat(words), s.kind);
      const r = type(s, command, base);
      assert.ok(fs.existsSync(out), s.name + ' did not start the program:\n' + command + '\n' + r.stdout + r.stderr);
      assert.deepEqual(JSON.parse(fs.readFileSync(out, 'utf8')), words, s.name + ' changed a word; typed:\n' + command);
      t.diagnostic(s.name + ': ' + words.length + ' words, ' + (WORDS.length - words.length) + ' refused');
    }
  } finally {
    fs.rmSync(base, { recursive: true, force: true, maxRetries: 20, retryDelay: 200 });
  }
});

test('what is written for a shell: bare where every shell agrees, quoted the shell\'s way where not', () => {
  for (const kind of ['powershell', 'pwsh', 'cmd', 'posix']) {
    assert.equal(shell.quote('--root', kind), '--root');
    assert.equal(shell.quote('run_analysis.py::main', kind), 'run_analysis.py::main');
    assert.equal(shell.quote('C:/a b/c.py', kind), '"C:/a b/c.py"', 'a path with a space reads the same everywhere');
    assert.notEqual(shell.quote('@C:/x.json', kind), '@C:/x.json', 'PowerShell would take a bare @ for something else');
    assert.equal(shell.line('codex', ['--cd', 'C:/p'], kind), 'codex --cd C:/p');
  }
  // a program given by a path with a space: PowerShell needs to be told that it is a program
  assert.equal(shell.line('C:/Program Files/x/codex.exe', ['a'], 'powershell'), '& "C:/Program Files/x/codex.exe" a');
  assert.equal(shell.line('C:/Program Files/x/codex.exe', ['a'], 'cmd'), '"C:/Program Files/x/codex.exe" a');
  assert.equal(shell.line('/opt/my tools/codex', ['a'], 'posix'), '"/opt/my tools/codex" a');
  // what a shell would look into goes where it does not look
  assert.equal(shell.quote('$HOME', 'posix'), "'$HOME'");
  assert.equal(shell.quote('$HOME', 'pwsh'), "'$HOME'");
  assert.equal(shell.quote("it's $1", 'posix'), "'it'\\''s $1'");
  assert.equal(shell.quote("it's $1", 'pwsh'), "'it''s $1'");
  assert.equal(shell.quote('100%', 'cmd'), '100^%');
  assert.equal(shell.quote('say "hi"', 'cmd'), '"say ""hi"""');
  // a quote and a space in one word: for Windows PowerShell 5 the quotes round the word are written
  // here and a quote inside is doubled, so that every space stands inside its count of quotes
  assert.equal(shell.quote('x" y "z', 'powershell'), '\'"x"" y ""z"\'');
  assert.equal(shell.quote('" start', 'powershell'), '\'""" start"\'');
  assert.equal(shell.quote('say "hi"', 'pwsh'), '\'say "hi"\'', 'PowerShell 7 escapes for the program itself');
  // the shell is known by its program
  assert.equal(shell.kindOf('C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe'), 'powershell');
  assert.equal(shell.kindOf('C:\\Program Files\\PowerShell\\7\\pwsh.exe'), 'pwsh');
  assert.equal(shell.kindOf('C:\\Windows\\System32\\cmd.exe'), 'cmd');
  assert.equal(shell.kindOf('C:\\Program Files\\Git\\bin\\bash.exe'), 'posix');
  assert.equal(shell.kindOf('/bin/zsh'), 'posix');
  assert.equal(shell.kindOf(''), process.platform === 'win32' ? 'cmd' : 'posix');
});

test('a word with a line break is not typed into cmd: there the line would end, and the rest would be run', () => {
  // an id as only a hand could write it into the store; the canvas never makes one
  assert.throws(() => shell.quote('sc_x\necho PWNED', 'cmd'), /line break/);
  assert.throws(() => shell.quote('a\rb', 'cmd'), /line break/);
  assert.throws(() => shell.line('python', ['record.py', '--scenario', 'sc_x\necho PWNED'], 'cmd'), /line break/);
  // with no terminal known on Windows the line is written for cmd: the same holds
  if (process.platform === 'win32') assert.throws(() => shell.line('python', ['a\nb'], shell.kindOf('')), /line break/);
  // a shell that keeps a quoted word together over a line break is given it whole
  assert.equal(shell.quote('a\nb', 'posix'), "'a\nb'");
  assert.equal(shell.quote('a\nb', 'pwsh'), '"a`nb"');
});

test('recording a run and running a check: the line typed into the terminal works in every shell found here', { timeout: 600000 }, async (t) => {
  const python = findPython();
  if (!python) return t.skip('no Python 3.9+ on PATH');
  const found = shells();
  if (!found.length) return t.skip('no shell found');

  // the extension's own code builds the lines; of VS Code it needs only to know the terminal's shell
  const fake = { env: { shell: '' }, window: {}, workspace: {} };
  const load = Module._load;
  Module._load = function (request, parent, isMain) {
    if (request === 'vscode') return fake;
    return load.call(this, request, parent, isMain);
  };
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'flowreview-shell-'));
  const ceiling = process.env.GIT_CEILING_DIRECTORIES;
  process.env.GIT_CEILING_DIRECTORIES = base;
  try {
    const record = require('../../src/record.js');
    const assistant = require('../../src/assistant.js');
    const copy = (src, dst) => {
      fs.mkdirSync(dst, { recursive: true });
      for (const name of fs.readdirSync(src)) {
        if (name === '.flowreview' || name === '__pycache__') continue;
        const a = path.join(src, name);
        const b = path.join(dst, name);
        if (fs.statSync(a).isDirectory()) copy(a, b);
        else fs.copyFileSync(a, b);
      }
    };
    // one project where nothing needs quotes, one where everything does, with its store kept elsewhere
    const projects = [
      { root: path.join(base, 'plain'), store: null },
      { root: path.join(base, 'with space (1) & co', 'pro ject'), store: path.join(base, 'the store', 'of it') },
    ];
    const cli = (p, args) => {
      const r = cp.spawnSync(python, ['-I', path.join(REPO, 'python', 'flowreview_cli.py'), '--root', p.root].concat(p.store ? ['--store', p.store] : [], args), { encoding: 'utf8' });
      assert.equal(r.status, 0, args.join(' ') + '\n' + r.stdout + r.stderr);
      return JSON.parse(r.stdout);
    };
    const FN = { key: 'run_analysis.py::main', kind: 'function' };
    const SCRIPT = { key: 'run_analysis.py', kind: 'script' };
    let typedLines = 0;
    for (const p of projects) {
      copy(path.join(REPO, 'examples', 'imputation-demo', 'project'), p.root);
      cli(p, ['analyze', '--entry', SCRIPT.key]);
      const snap = cli(p, ['analyze', '--entry', FN.key]) && cli(p, ['graph', '--entry', FN.key]).snapshot;
      const step = snap.nodes.find((n) => n.label === 'impute_missing');
      assert.ok(step, 'the step that fills the gaps');
      const host = {
        extensionPath: REPO,
        python: async () => ({ command: python, args: [] }),
        storeDir: () => p.store,
        storeDirResolved: () => p.store || path.join(p.root, '.flowreview'),
      };
      const runs = () => cli(p, ['run', 'list']).runs;
      let check = null;
      for (const s of found) {
        fake.env.shell = s.exe;
        const where = s.name + (p.store ? ', paths with spaces' : ', plain paths');

        // a function, called with what the person typed as JSON
        const out = path.join(p.root, '..', 'out of ' + s.kind + ' (fn)');
        let job = await record.build(host, p.root, FN, JSON.stringify({ out_dir: out }), 'typed into ' + s.name + ': a function');
        if (s.kind === 'powershell' || s.kind === 'pwsh') assert.ok(job.command.startsWith('& "') || !/^"/.test(job.command), job.command);
        let r = type(s, job.command, job.cwd);
        typedLines++;
        let run = runs().find((x) => x.label === 'typed into ' + s.name + ': a function');
        assert.ok(run, where + ': the run was not recorded. Typed:\n' + job.command + '\n' + r.stdout + r.stderr);
        assert.equal(run.status, 'ok');
        assert.ok(run.observations > 5);
        assert.deepEqual(cli(p, ['run', 'show', run.runId]).run.call, { args: [], kwargs: { out_dir: out } });
        assert.ok(fs.existsSync(path.join(out, 'report.json')), where + ': the code ran and wrote where it was told');
        const fnRun = run.runId;

        // the run after a change: the entry again, called as that run was. Its call is read from the store
        job = await record.buildLike(host, p.root, fnRun);
        assert.ok(!job.command.includes('out of '), 'the call is not on the line: ' + job.command);
        r = type(s, job.command, job.cwd);
        typedLines++;
        run = runs().find((x) => x.like === fnRun);
        assert.ok(run, where + ': the run called like ' + fnRun + ' was not recorded. Typed:\n' + job.command + '\n' + r.stdout + r.stderr);
        assert.equal(run.status, 'ok');
        assert.equal(run.label, 'called as typed into ' + s.name + ': a function');
        assert.deepEqual(cli(p, ['run', 'show', run.runId]).run.call, { args: [], kwargs: { out_dir: out } });

        // a script, with words: none of them is on the line, so no shell can change one
        const words = ['data/measurements.csv', path.join(p.root, '..', 'out of ' + s.kind + ' (script)'), 'C:\\back\\slash', '$HOME', '%PATH%', "it's", 'a,b'];
        const text = words.map((w) => (/\s/.test(w) ? '"' + w + '"' : w)).join(' ');
        job = await record.build(host, p.root, SCRIPT, text, 'typed into ' + s.name + ': a script');
        for (const w of words.slice(2)) assert.ok(!job.command.includes(w), 'what the person typed is not on the line: ' + job.command);
        r = type(s, job.command, job.cwd);
        typedLines++;
        run = runs().find((x) => x.label === 'typed into ' + s.name + ': a script');
        assert.ok(run, where + ': the run of the script was not recorded. Typed:\n' + job.command + '\n' + r.stdout + r.stderr);
        assert.equal(run.status, 'ok');
        assert.deepEqual(cli(p, ['run', 'show', run.runId]).run.call, { argv: words });
        assert.ok(fs.existsSync(path.join(words[1], 'report.json')), where + ': the script got its second word whole');
        assert.equal(record.lastCall(host, p.root, SCRIPT.key), text, 'offered again the next time');

        // a check: what the first run saw at one step, kept (a person does this in the canvas), and run again
        if (!check) {
          check = cli(p, ['check', 'add', '--entry', FN.key, '--node', step.id, '--run', fnRun, '--statement', 'Gaps are filled from the training rows.', '--human', '--by', 'tester']).check;
        }
        const before = cli(p, ['check', 'show', check.id]).check.lastRun;
        job = await record.buildCheck(host, p.root, check.id);
        r = type(s, job.command, job.cwd);
        typedLines++;
        const after = cli(p, ['check', 'show', check.id]).check;
        assert.ok(after.lastRun && (!before || after.lastRun.runId !== before.runId), where + ': the check was not run. Typed:\n' + job.command + '\n' + r.stdout + r.stderr);
        assert.equal(after.lastRun.status, 'pass', JSON.stringify(after.lastRun));
      }
      // nothing was written into the project but its own outputs and, where it is kept there, the store
      const left = fs.readdirSync(p.root).sort();
      assert.deepEqual(left.filter((n) => n !== '.flowreview' && n !== 'outputs'), ['analysis', 'data', 'run_analysis.py']);
      assert.equal(left.includes('.flowreview'), !p.store);
    }

    // an assistant's line is made the same way: its program and arguments as a list, written for the shell
    for (const s of found) {
      fake.env.shell = s.exe;
      const ctx = { root: 'C:/pro ject', store: 'C:/the store', storeOutside: true };
      const made = assistant.commandFor('codex', true, "Read the task in 'C:/the store/cache/t.md' and carry it out.", ctx);
      // (`--no-daemon` is added where the Codex installed here knows that option)
      assert.deepEqual(made.args.filter((a) => a !== '--no-daemon'), ['--sandbox', 'workspace-write', '--cd', 'C:/pro ject', '--add-dir', 'C:/the store', "Read the task in 'C:/the store/cache/t.md' and carry it out."]);
      assert.equal(made.args[made.args.length - 1].indexOf('Read the task'), 0, 'the prompt comes last');
      assert.equal(made.command, shell.line(made.program, made.args, s.kind));
      const claude = assistant.commandFor('claude', false, 'Do it.', ctx);
      assert.equal(claude.command, 'claude "Do it." --add-dir "C:/the store"');
    }
    t.diagnostic(typedLines + ' lines typed into ' + found.map((s) => s.name).join(', '));
  } finally {
    Module._load = load;
    if (ceiling === undefined) delete process.env.GIT_CEILING_DIRECTORIES;
    else process.env.GIT_CEILING_DIRECTORIES = ceiling;
    fs.rmSync(base, { recursive: true, force: true, maxRetries: 30, retryDelay: 250 });
  }
});
