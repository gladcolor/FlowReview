// Record a run from the canvas.
//
// A request reads "changed, not yet verified" until a run of the new version
// has observed the step. This starts that run: the entry on the canvas, under
// the recorder, in a terminal the user can see, and imports what it recorded.
//
// It is the one place where the user's code is executed at this extension's
// suggestion, so it says so, shows the command and asks first. Analysis still
// never runs anything.
'use strict';

const vscode = require('vscode');
const cp = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const shell = require('./shell');

function slash(p) {
  return String(p).split(path.sep).join('/');
}

/** Where the interpreter really is: the command may be a bare `python`. */
function executableOf(python) {
  return new Promise((resolve) => {
    try {
      cp.execFile(python.command, (python.args || []).concat(['-I', '-c', 'import sys; print(sys.executable)']), { timeout: 15000, windowsHide: true },
        (err, out) => resolve(err ? null : String(out).trim() || null)).on('error', () => resolve(null));
    } catch (e) {
      resolve(null);
    }
  });
}

/**
 * The words that start the recorder on this project: its file, the project and, where the
 * review store is kept elsewhere, the store. Every line that runs the project's code begins
 * with them: the ones typed into a terminal here, and the ones an assistant is given in its
 * task (assistant.js), so that the two are the same line.
 */
function recorderArgv(host, root) {
  const argv = [slash(path.join(host.extensionPath, 'python', 'flowreview_record.py')), '--root', slash(root)];
  const store = host.storeDir(root);
  if (store) argv.push('--store', slash(store));
  return argv;
}

/** Where the arguments of the last recorded run of an entry are kept: in the store, beside its cache. */
function callFile(host, root, entry) {
  return path.join(host.storeDirResolved(root), 'cache', 'call-' + crypto.createHash('sha1').update(entry).digest('hex').slice(0, 8) + '.json');
}

/** What the entry was last called with, as the text the user typed; '' if never. */
function lastCall(host, root, entry) {
  try {
    const saved = JSON.parse(fs.readFileSync(callFile(host, root, entry), 'utf8'));
    return typeof saved.text === 'string' ? saved.text : '';
  } catch (e) {
    return '';
  }
}

function functionCall(text) {
  const value = JSON.parse(text || '{}', (_, v) => {
    if (typeof v === 'number' && !Number.isFinite(v)) throw new Error('Invalid number in arguments');
    return v;
  });
  if (Array.isArray(value)) return { args: value, kwargs: {} };
  if (!value || typeof value !== 'object') throw new Error('Expected a JSON object or list of arguments');
  if (!('args' in value) && !('kwargs' in value)) return { args: [], kwargs: value };
  const { args = [], kwargs = {} } = value;
  if (!Array.isArray(args) || !kwargs || typeof kwargs !== 'object' || Array.isArray(kwargs)
      || Object.keys(value).some(k => k !== 'args' && k !== 'kwargs')) {
    throw new Error('Invalid arguments. Use an args list and a kwargs object.');
  }
  return { args, kwargs };
}

/**
 * Everything needed to record a run, without starting it: the argument list
 * of the recorder and the same as one command line.
 * `entry` is the graph's entry ({key, kind}); `text` is what the user typed:
 * for a function a JSON object {"args": [...], "kwargs": {...}} (or empty),
 * for a script its command-line arguments.
 *
 * What the user typed never goes on the command line: it is written to a file
 * in the store and the recorder reads it there. A terminal is a shell, and no
 * two shells agree on quotes, `$`, `%` and backslashes. What does go on the
 * line (paths, the entry, a label) is written for the shell the terminal runs.
 */
async function build(host, root, entry, text, label, since) {
  text = String(text || '').trim();
  const python = await host.python();
  const exe = (await executableOf(python)) || python.command;
  const argv = recorderArgv(host, root);
  argv.push('--entry', entry.key, ...(since ? ['--beside', ...since] : ['--import']), '--label', label || 'recorded from the canvas');
  const file = callFile(host, root, entry.key);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  if (entry.kind === 'script') {
    // a script takes words, as on a command line: split at spaces, "..." keeps a word with spaces together
    const words = text ? text.match(/"[^"]*"|\S+/g).map((w) => w.replace(/^"|"$/g, '')) : [];
    fs.writeFileSync(file, JSON.stringify({ text, argv: words }), 'utf8');
  } else {
    fs.writeFileSync(file, JSON.stringify({ text, ...functionCall(text) }), 'utf8');
  }
  argv.push('--call-json', '@' + slash(file));
  return { python: exe, argv, command: typed(exe, argv), callFile: file, cwd: root };
}

/** The command as it is typed into the terminal VS Code opens: for the shell that terminal runs. */
function typed(exe, argv) {
  return shell.line(slash(exe), argv, shell.kindOf(vscode.env && vscode.env.shell));
}

/** Open a terminal the person can see and type the command into it. Only after they said yes. */
function start(job, name) {
  const terminal = vscode.window.createTerminal({ name: name || 'Flow Review: run', cwd: job.cwd });
  terminal.show();
  terminal.sendText(job.command, true);
  job.started = true;
  job.terminal = terminal;
  return job;
}

/** Ask what to call the entry with, say what will happen, and run it under the recorder in a terminal.
 *  With `since` (the options that name a version) the call is made on that version too. */
async function launch(host, root, entry, since) {
  if (!entry || entry.kind === 'project') {
    vscode.window.showInformationMessage('A run is a run of one entry. Open the flow of the function or script you want to run, then record it there.');
    return null;
  }
  const script = entry.kind === 'script';
  const text = await vscode.window.showInputBox({
    title: 'Record a run of ' + (entry.qualname || entry.file),
    prompt: script ? 'Command-line arguments for ' + entry.file + ' (may be empty)' : 'Arguments as JSON: {"name": value, ...}, or {"args": [...], "kwargs": {...}}. Empty: the defaults.',
    value: lastCall(host, root, entry.key),
    validateInput: (v) => {
      if (script || !String(v).trim()) return null;
      try {
        functionCall(v);
        return null;
      } catch (e) {
        return e instanceof SyntaxError ? 'Not valid JSON: ' + e.message : e.message;
      }
    },
  });
  if (text === undefined) return null;
  const when = new Date();
  const label = 'recorded ' + when.toISOString().slice(0, 16).replace('T', ' ');
  const job = await build(host, root, entry, text, label, since);
  const go = 'Run and record';
  const answer = await vscode.window.showWarningMessage(
    'Run ' + entry.key + ' and record what it does?',
    {
      modal: true,
      detail:
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + '. It reads and writes whatever your code reads and writes. ' + (since ? TWICE : '') +
        'The recorder notes which steps ran and what they produced; the record is imported into the review store and shows on the canvas when the run ends.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: run');
}

// A run id may start with a dash. Given separately, argparse reads it as an option.
function likeArgs(id) {
  return id.startsWith('-') ? ['--like=' + id] : ['--like', id];
}

/** The command that runs one check of the store again (or `all`), without starting it. */
async function buildCheck(host, root, id, flag) {
  const python = await host.python();
  const exe = (await executableOf(python)) || python.command;
  const argv = recorderArgv(host, root);
  if (flag === '--like') argv.push(...likeArgs(String(id)));
  else if (id === null) argv.push(flag);
  else argv.push(flag || '--check', String(id));
  return { python: exe, argv, command: typed(exe, argv), cwd: root };
}

/** The same for a rule: both of its calls are made, and the step is compared between them. */
function buildRule(host, root, id) {
  return buildCheck(host, root, id, '--rule');
}

/** Run a rule again in a terminal, after saying that this runs the project's code, twice. */
async function launchRule(host, root, id, title) {
  const job = await buildRule(host, root, id);
  const go = 'Run';
  const answer = await vscode.window.showWarningMessage(
    id === 'all' ? 'Run every rule of this project again?' : 'Run this rule again?',
    {
      modal: true,
      detail:
        (title ? '"' + String(title).slice(0, 200) + '"\n\n' : '') +
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + ', twice for each rule: once with each of the two calls the rule was stated on. ' +
        'It then compares what the step recorded in the two. It reads and writes whatever your code reads and writes.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: rules');
}

/** Run a check again in a terminal, after saying that this runs the project's code. */
async function launchCheck(host, root, id, title) {
  const job = await buildCheck(host, root, id);
  const go = 'Run';
  const answer = await vscode.window.showWarningMessage(
    id === 'all' ? 'Run every check of this project again?' : 'Run this check again?',
    {
      modal: true,
      detail:
        (title ? '"' + String(title).slice(0, 200) + '"\n\n' : '') +
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + ', called the way it was when the behaviour was accepted, and compares what the step produces now. ' +
        'It reads and writes whatever your code reads and writes.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: checks');
}

/** The command that records the entry again, called as an earlier run of the store was. */
function buildLike(host, root, runId) {
  return buildCheck(host, root, runId, '--like');
}

/**
 * Record the run after a change: the entry, called as the run from before was, on the
 * source as it is now. The two are then set side by side on the request.
 */
async function launchLike(host, root, runId, label) {
  const job = await buildLike(host, root, runId);
  const go = 'Run';
  const answer = await vscode.window.showWarningMessage(
    'Record the run after the change?',
    {
      modal: true,
      detail:
        'Called as ' + (label ? '"' + String(label).slice(0, 200) + '" (' + runId + ')' : 'run ' + runId) + ' was.\n\n' +
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + ', with the arguments of that earlier run, on the source as it is now, and imports what it records. ' +
        'It reads and writes whatever your code reads and writes: what the earlier run wrote may be overwritten.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: run');
}

/**
 * The command that runs a scenario of the store: the entry, called the way a person kept.
 * `changed` lets it run though the files it reads are not what they were when it was kept.
 */
async function buildScenario(host, root, id, changed) {
  const job = await buildCheck(host, root, id, '--scenario');
  if (changed) {
    job.argv.push('--changed-inputs');
    job.command = typed(job.python, job.argv);
  }
  return job;
}

// What the model says is not as a scenario was kept (scenarios.readiness), in words.
const NOT_AS_KEPT = {
  'entry-missing': 'the file of the entry is not there', 'cwd-missing': 'the folder it is started in is not there',
  'input-missing': 'an input file is not there', 'input-changed': 'an input file is not what it was',
  'file-missing': 'a file it read is not there', 'file-changed': 'a file it read is not what it was',
  'file-appeared': 'a file it looked for and did not find is there now',
  'folder-missing': 'a folder it listed is not there', 'folder-changed': 'a folder it listed does not hold what it held',
};

/** The problems of a scenario as one line a person can read: what each is, and the file or folder it is about. */
function notAsKept(problems) {
  const list = (problems || []).filter((p) => p && p.kind);
  const said = list.slice(0, 6).map((p) => (p.kind === 'input-missing' && p.was === 'folder'
    ? 'an input folder is not there' : NOT_AS_KEPT[p.kind] || p.kind) + ': ' + p.name);
  if (list.length > 6) said.push('and ' + (list.length - 6) + ' more');
  return said.join('; ');
}

/**
 * Run a scenario in a terminal, after saying that this runs the project's code. `problems` is
 * what the model found not to be as the scenario was kept, when it is run on such files all the same.
 */
async function launchScenario(host, root, id, title, changed, problems) {
  const job = await buildScenario(host, root, id, changed);
  const what = changed ? notAsKept(problems) : '';
  const go = 'Run';
  const answer = await vscode.window.showWarningMessage(
    'Run this scenario?',
    {
      modal: true,
      detail:
        (title ? '"' + String(title).slice(0, 200) + '"\n\n' : '') +
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + ', on the source as it is now, with the call, the folder and the input files the scenario was kept with, and imports what it records. ' +
        (changed ? 'The files it reads are not what they were when it was kept' + (what ? ' (' + what + ')' : '') + ': it runs on them as they are now, and the run record notes what was not as kept. ' : '') +
        'It reads and writes whatever your code reads and writes: what an earlier run wrote may be overwritten.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: run');
}

/** What is said of a run that is made on both versions, before the person agrees to it. */
const TWICE = 'It is made twice, and a third time where that is quick: on the code as it is, in this folder, and on the version before the change, '
  + 'in a copy in the temporary folder that is removed afterwards. Files that are not in Git and that the first run read are copied for it. ';

/** The command that makes one call on both sides of a change: that of a kept run, or a test. */
async function buildBeside(host, root, both, since) {
  const job = await buildCheck(host, root, null, '--beside');
  job.argv.push(...since, ...(both.kind === 'run' ? likeArgs(String(both.run)) : both.tests.flatMap((key) => ['--test', String(key)])));
  job.command = typed(job.python, job.argv);
  return job;
}

/** Run the version before a change beside the one that is there, after saying that this runs the project's code. */
async function launchBeside(host, root, both, since) {
  const job = await buildBeside(host, root, both, since);
  const go = 'Run';
  const answer = await vscode.window.showWarningMessage(
    both.kind === 'run' ? 'Make the same call on the version before the change?' : 'Run a test before and after the change?',
    {
      modal: true,
      detail:
        (both.kind === 'run' ? 'Called as run ' + both.run + ' was.\n\n' : (both.tests.length > 1 ? 'Nearest to the change, one after the other until one shows what it broke: ' : 'It comes to what changed: ') + both.tests.join(', ') + '.\n\n') +
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + '. ' + TWICE +
        'What your code writes outside the project folder it writes there both times.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: before and after');
}

/** The command that runs what speaks for a change: the kept items on it and the tests that reach it. */
async function buildChanged(host, root, since) {
  const job = await buildCheck(host, root, null, '--changed');
  if (since && since.join(' ') !== '--since HEAD') job.argv.push(...since);
  job.command = typed(job.python, job.argv);
  return job;
}

/** Run the tests that reach a change in a terminal, after saying that this runs the project's code. */
async function launchChanged(host, root, since, impact) {
  const job = await buildChanged(host, root, since);
  const files = new Set(impact.tests.map((x) => x.file)).size;
  const kept = impact.kept.filter((k) => k.state === 'stale' || k.state === 'not-run').length;
  const what = [files ? files + ' test file' + (files === 1 ? '' : 's') : '', kept ? kept + ' kept check' + (kept === 1 ? '' : 's') + ', rule' + (kept === 1 ? '' : 's') + ' or scenario' + (kept === 1 ? '' : 's') : ''].filter(Boolean).join(' and ');
  const go = 'Run';
  const answer = await vscode.window.showWarningMessage(
    'Run what reaches this change?',
    {
      modal: true,
      detail:
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + ': ' + what + '. ' +
        'It notes which tests pass and which of the changed steps they executed, and the page shows it when they are done.\n\n' +
        'The tests run up to four times, and the files in which one fails once more: on the code as it is, in this folder, and on the version before the change, in a copy in the temporary folder that is removed afterwards. ' +
        'So the page can show what the changed functions answer to the same inputs, before and now. Files that are not in Git and that the tests read are copied for it.\n\n' +
        'Tests can write files and use the network, each time they run.',
    },
    go
  );
  if (answer !== go) return null;
  return start(job, 'Flow Review: tests');
}

module.exports = { buildBeside, launchBeside, buildChanged, launchChanged, executableOf, likeArgs, build, launch, start, lastCall, recorderArgv, buildCheck, launchCheck, buildRule, launchRule, buildLike, launchLike, buildScenario, launchScenario, notAsKept };
