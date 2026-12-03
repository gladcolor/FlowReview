// Hand a task to a command-line AI assistant (Claude Code, Codex) in a terminal
// the user can see. Flow Review sends nothing anywhere itself: it writes the
// task to a file in the review store, opens a terminal and types the
// assistant's command. The assistant works through the query CLI, so whatever
// it adds (notes, stages, review records) is stored as its inference, with
// its name, and never as something a person confirmed.
//
// The project stays read-only for the assistant where the tool can enforce
// it: Codex is started with the review store as its working root and its
// sandbox set to write only there, so it can read the source and cannot
// change it. Claude Code is started in the project and asks before it writes.
'use strict';

const vscode = require('vscode');
const cp = require('child_process');
const os = require('os');
const path = require('path');
const fs = require('fs');
const crypto = require('crypto');
const py = require('./python');

// What a real run of Codex on Windows showed (2026-11-26), and what is done about it here:
//   - `codex` on PATH can be a helper copy without its `codex-code-mode-host.exe`; that copy
//     cannot run a single command. A complete one ships with the Codex app and with the
//     ChatGPT extension for VS Code: findCodex() looks for it.
//   - Inside Codex's sandbox the Microsoft Store Python cannot be started ("A specified logon
//     session does not exist"), so the query command would never run. plainPython() looks for
//     a Python that is an ordinary program (conda, python.org).
//   - With the store as its working root and `--sandbox workspace-write`, writing a file into
//     the project is refused, writing into the store works, and the source can be read.
//     (Anything under the temp folder stays writable: that is Codex's own rule.)

const TOOLS = {
  claude: {
    label: 'Claude Code',
    author: 'ai:claude',
    where: 'project',
    // the prompt first: --add-dir takes several values and would swallow it.
    // A store kept outside the project has to be named, or the task in it cannot be read.
    command: (prompt, ctx) => 'claude "' + prompt + '"' + (ctx.storeOutside ? ' --add-dir "' + ctx.store + '"' : ''),
  },
  codex: {
    label: 'Codex',
    author: 'ai:codex',
    where: 'store',
    sandboxed: true,
    // its sandbox lets it write under its working root only: the review store. It reads the project from there.
    command: (prompt, ctx) => ctx.codex + ' --sandbox workspace-write --cd "' + ctx.store + '" "' + prompt + '"',
  },
};

function isFile(p) {
  try {
    return fs.statSync(p).isFile();
  } catch (e) {
    return false;
  }
}

function where(name) {
  try {
    const out = cp.execFileSync(process.platform === 'win32' ? 'where' : 'which', [name], { encoding: 'utf8', timeout: 8000, windowsHide: true });
    return out.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  } catch (e) {
    return [];
  }
}

/** The Codex to start: the one on PATH, unless that one is a copy that lacks the program it runs commands with. */
function findCodex() {
  if (process.platform !== 'win32') return 'codex';
  const complete = (exe) => isFile(exe) && isFile(path.join(path.dirname(exe), 'codex-code-mode-host.exe'));
  const onPath = where('codex')[0] || null;
  if (onPath && (!/\.exe$/i.test(onPath) || complete(onPath))) return 'codex';
  const found = [];
  const scan = (dir, sub, prefix) => {
    try {
      for (const d of fs.readdirSync(dir)) {
        if (prefix && d.indexOf(prefix) !== 0) continue;
        const exe = path.join(dir, d, sub, 'codex.exe');
        if (complete(exe)) found.push(exe);
      }
    } catch (e) {
      /* no such folder */
    }
  };
  scan(path.join(process.env.LOCALAPPDATA || '', 'OpenAI', 'Codex', 'bin'), '', '');
  scan(path.join(os.homedir(), '.vscode', 'extensions'), path.join('bin', 'windows-x86_64'), 'openai.chatgpt');
  if (!found.length) return 'codex';
  found.sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs);
  return found[0];
}

/** How the user's shell starts a program given by its path. */
function invoke(exe) {
  if (!/[\\/]/.test(exe)) return exe;
  const quoted = '"' + slash(exe) + '"';
  return /pwsh|powershell/i.test(String((vscode.env && vscode.env.shell) || '')) ? '& ' + quoted : quoted;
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

/** A Python that is an ordinary program, which a sandboxed assistant can start. */
async function plainPython() {
  const list = [];
  const add = (p) => {
    if (p && isFile(p) && !/WindowsApps/i.test(p) && !list.some((c) => c.command === p)) list.push({ command: p, args: [], source: 'found' });
  };
  const exe = process.platform === 'win32' ? 'python.exe' : path.join('bin', 'python');
  if (process.env.CONDA_PREFIX) add(path.join(process.env.CONDA_PREFIX, exe));
  for (const conda of where('conda')) add(path.join(path.dirname(path.dirname(conda)), exe));
  for (const base of [os.homedir(), process.env.ProgramData || '', process.env.LOCALAPPDATA || '']) {
    if (!base) continue;
    for (const name of ['miniconda3', 'anaconda3', 'miniforge3', 'mambaforge']) add(path.join(base, name, exe));
  }
  try {
    const dir = path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python');
    for (const d of fs.readdirSync(dir).sort().reverse()) add(path.join(dir, d, 'python.exe'));
  } catch (e) {
    /* no python.org install */
  }
  for (const p of where('python').concat(where('python3'))) add(p);
  if (!list.length) return null;
  try {
    return (await py.findPython(list)).command;
  } catch (e) {
    return null;
  }
}

const TASKS = {
  describe: { label: 'Describe this project', detail: 'What it is for, what each entry does, what it produces and what changes its behaviour: written into the project overview as notes' },
  stages: { label: 'Name the stages of a flow', detail: 'Group the steps of the function on the canvas into named stages' },
  review: { label: 'Review a flow', detail: 'Read the flow and leave questions and findings as review records on its steps' },
};

function slash(p) {
  return String(p).split(path.sep).join('/');
}

/**
 * The query command line for this project, as an assistant should type it:
 * {text, python, warning}. For an assistant that works in a sandbox the
 * interpreter must be an ordinary program.
 */
async function baseCommand(host, root, sandboxed) {
  const python = await host.python().catch(() => ({ command: 'python', args: [] }));
  let exe = (await executableOf(python)) || python.command;
  let warning = null;
  if (sandboxed && /WindowsApps/i.test(exe)) {
    const other = await plainPython();
    if (other) exe = other;
    else warning = 'The Python found is the Microsoft Store one (' + exe + '), which a sandboxed assistant cannot start. Install another Python or set flowReview.pythonPath.';
  }
  const store = host.storeDir(root);
  return {
    text: '"' + slash(exe) + '" -I "' + slash(py.cliPath(host.extensionPath)) + '" --root "' + slash(root) + '"' + (store ? ' --store "' + slash(store) + '"' : ''),
    python: exe,
    warning,
  };
}

function rules(author, lang, ctx) {
  return [
    '## Rules',
    '',
    '- The project is in `' + slash(ctx.root) + '`. Read its files there. Your working directory may be the review store (`' + slash(ctx.store) + '`), which is the only place that is written to, and only by the query command.',
    '- Do not change, create or delete any file of the project. Do not run the project. The commands below only read source and write into the review store.',
    '- Sign what you write with `--author ' + author + '`. Never pass `--human`: only the person confirms things.',
    '- Say what a statement rests on: the source you read (file and line), a recorded run, or your own inference. If you are not sure, say so in the note rather than leaving it out.',
    '- Write everything a reader will see (notes, stage titles, review records) in ' + (lang === 'zh' ? 'Chinese (中文), keeping identifiers as they are in the code' : 'English') + '. Short: a note is two to four sentences, a title a few words.',
    '- Long text or JSON does not survive shell quoting: put it in a JSON object and pass it on standard input with `--stdin` placed right after the store options, for example `<query> --stdin overview note` with `{"section": "about", "content": "...", "author": "' + author + '"}` piped in.',
    '- When you are done, say in two or three lines what you added, and stop.',
  ];
}

function taskText(kind, ctx) {
  const q = ctx.base;
  const head = ['# Task for an AI assistant, from the Flow Review extension', '', 'Project: `' + slash(ctx.root) + '`', 'Query command (called `<query>` below):', '', '```', q, '```', ''];
  let body;
  if (kind === 'describe') {
    body = [
      '## What to do',
      '',
      'Describe this project for someone who has to review how it behaves.',
      '',
      '1. Run `<query> overview`. It lists what a static scan found: the entry points, what is read and written, environment variables, command-line options, and the files. Run `<query> --help` if you need another query.',
      '2. Read the source of the main entry points (and whatever they call that you need) to understand what the software does. Reading files is fine; running them is not.',
      '3. Write these notes with `<query> overview note --section <section> [--subject <key>] --content "..." --author ' + ctx.author + '`:',
      '   - `--section about`: what the software is for and how it goes about it, in plain words.',
      '   - `--section entries --subject "<entry key>"` for each of the first three to five entries: what calling it does, step by step in one or two sentences, and what it returns.',
      '   - `--section inputs`: what it needs to be given (files, options, environment) and in what form.',
      '   - `--section outputs`: what it produces and where it puts it.',
      '   - `--section behavior`: what changes its behaviour that a user may not expect (defaults, environment variables, in-place changes, anything decided at run time).',
      '',
    ];
  } else if (kind === 'stages') {
    body = [
      '## What to do',
      '',
      'Group the steps of `' + ctx.entry + '` into named stages, so that a reader sees the method before the statements.',
      '',
      '1. Run `<query> stage list --entry "' + ctx.entry + '"`. For each block it lists the steps (id, line, label, what each reads and writes) and the stages it has now.',
      '2. For a block of about eight or more steps, decide on three to seven stages: each a run of consecutive steps that together do one thing. Read the source where the labels do not tell you enough.',
      '3. Store them with `<query> --stdin stage set --entry "' + ctx.entry + '" --block <block id> --author ' + ctx.author + '` and, on standard input, `{"stages": [{"first": "<step id>", "last": "<step id>", "title": "...", "note": "..."}]}`. A title is a short verb phrase for what the stage does; the note says what it is for and anything a reviewer should know.',
      '4. Leave as they are: short blocks; blocks whose stages a person made (the command refuses those); and blocks that already have named stages by another author than `analyzer`, unless a name is plainly wrong.',
      '5. Then do the same for the three or four largest functions the entry calls: `<query> graph --outline --entry "' + ctx.entry + '"` lists them under `otherFlows` with their sizes, and `<query> stage list --entry "' + ctx.entry + '" --flow <function name>` shows their blocks.',
      '',
    ];
  } else {
    body = [
      '## What to do',
      '',
      'Review the flow of `' + ctx.entry + '` and leave what a careful reader should look at.',
      '',
      '1. Run `<query> status --entry "' + ctx.entry + '"`, then `<query> graph --outline --entry "' + ctx.entry + '"`. Use `<query> node <id>`, `neighbors <id>` and `evidence <id>` for the steps that matter.',
      '2. Look for: defaults that contradict a comment or a docstring, values changed in place, steps whose behaviour depends on the environment, calls decided at run time, conditions that can never or always hold, results nothing uses.',
      '3. Record at most eight findings, the most important first, each on the step it is about: `<query> review add --entry "' + ctx.entry + '" --target node:<id> --kind question|issue|assumption --author ' + ctx.author + ' --content "..."`. Cite other steps as `[[fr:node:<id>@<graphVersion>]]`.',
      '',
    ];
  }
  return head.concat(body, rules(ctx.author, ctx.lang, ctx)).join('\n') + '\n';
}

/**
 * Everything needed to start an assistant on a task, without starting it:
 * the task text, the file it is written to, and the command line.
 */
async function build(host, root, kind, opts) {
  opts = opts || {};
  const tool = TOOLS[opts.tool] || null;
  const author = tool ? tool.author : 'ai:assistant';
  const query = await baseCommand(host, root, !!(tool && tool.sandboxed));
  const base = query.text;
  const store = host.storeDirResolved(root);
  const text = taskText(kind, { root, store, base, author, entry: opts.entry || '', lang: host.language() });
  // the task is kept in the store's cache: the one place every assistant can read, whatever its sandbox
  const dir = path.join(store, 'cache');
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, 'assistant-task-' + kind + (opts.entry ? '-' + crypto.createHash('sha1').update(opts.entry).digest('hex').slice(0, 6) : '') + '.md');
  fs.writeFileSync(file, text, 'utf8');
  const prompt = "Read the task in '" + slash(file) + "' and carry it out.";
  const ctx = { store: slash(store), storeOutside: !!host.storeDir(root), root: slash(root), codex: tool && tool.sandboxed ? invoke(findCodex()) : 'codex' };
  let command = null;
  if (tool) command = tool.command(prompt, ctx);
  else if (opts.template) command = String(opts.template).split('{task}').join(slash(file)).split('{prompt}').join(prompt);
  return { kind, file, text, prompt, command, tool: tool ? tool.label : 'custom', author, cwd: tool && tool.where === 'store' ? store : root, python: query.python, warning: query.warning };
}

/** Ask which task and which assistant, say what will happen, and start it in a terminal. */
async function launch(host, root, kind, opts) {
  opts = opts || {};
  if (!kind) {
    const picked = await vscode.window.showQuickPick(
      Object.keys(TASKS).map((k) => ({ label: TASKS[k].label, detail: TASKS[k].detail, kind: k })),
      { placeHolder: 'What should the assistant do?' }
    );
    if (!picked) return null;
    kind = picked.kind;
  }
  if (kind !== 'describe' && !opts.entry) {
    vscode.window.showInformationMessage('Open the flow of a function first: the assistant works on the flow that is on the canvas.');
    return null;
  }
  const cfg = host.config(vscode.Uri.file(root));
  let toolId = opts.tool || cfg.get('assistant', 'ask');
  const template = (cfg.get('assistantCommand') || '').trim();
  if (toolId === 'ask') {
    const items = Object.keys(TOOLS).map((k) => ({ label: TOOLS[k].label, description: 'runs `' + k + '` in a terminal', id: k }));
    if (template) items.push({ label: 'Custom command', description: template, id: 'custom' });
    items.push({ label: 'Only copy the task', description: 'to paste into any assistant', id: 'copy' });
    const picked = await vscode.window.showQuickPick(items, { placeHolder: 'Which assistant? (set flowReview.assistant to stop being asked)' });
    if (!picked) return null;
    toolId = picked.id;
  }
  const job = await build(host, root, kind, { tool: toolId, entry: opts.entry, template: toolId === 'custom' ? template : '' });
  if (toolId === 'copy' || !job.command) {
    await vscode.env.clipboard.writeText(job.text);
    vscode.window.showInformationMessage('The task is on the clipboard (and in ' + job.file + '). Paste it into your assistant.');
    return job;
  }
  const go = 'Start ' + job.tool;
  const answer = await vscode.window.showInformationMessage(
    TASKS[kind].label + ' with ' + job.tool + '?',
    {
      modal: true,
      detail:
        'A terminal opens and runs:\n\n' + job.command + '\n\n' +
        job.tool + ' reads your source through its own service and account. ' +
        (toolId === 'codex' ? 'It is started in the review store with its sandbox set to write only there, so it cannot change the project. ' : 'It asks before it runs commands or writes files. ') +
        (job.warning ? '\n\n' + job.warning + '\n\n' : '') +
        'Flow Review sends nothing itself. What the assistant writes is stored as "' + job.author + '" and shown as AI inference.',
    },
    go
  );
  if (answer !== go) return null;
  const terminal = vscode.window.createTerminal({ name: 'Flow Review: ' + job.tool, cwd: job.cwd });
  terminal.show();
  terminal.sendText(job.command, true);
  job.started = true;
  return job;
}

module.exports = { build, launch, taskText, findCodex, plainPython, TOOLS, TASKS };
