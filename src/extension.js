// Algorithm Flow Review - extension entry point.
//
// The extension is a thin UI. Every model operation goes through the bundled
// Python CLI (python/flowreview_cli.py), the same interface AI assistants use,
// so the canvas and an assistant can never disagree about the graph.
//
// Read-only promise: nothing here writes to the analyzed project except inside
// the review store directory, and nothing here executes project code.
'use strict';

const vscode = require('vscode');
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const py = require('./python');
const refs = require('./refs');
const { FlowPanel } = require('./panel');
const { OverviewPanel } = require('./overview');
const { CheckPanel, copyHook } = require('./check');
const { Sweep } = require('./sweep');
const { Watch } = require('./watch');
const assistant = require('./assistant');
const record = require('./record');
const { EntriesTree } = require('./tree');

class Host {
  constructor(context) {
    this.context = context;
    this.extensionPath = context.extensionPath;
    this.output = vscode.window.createOutputChannel('Flow Review');
    this._python = null;
    this._userName = null;
    this.tree = null;
  }

  log(text) {
    this.output.appendLine('[' + new Date().toISOString().slice(11, 19) + '] ' + text);
  }

  config(resource) {
    return vscode.workspace.getConfiguration('flowReview', resource);
  }

  python() {
    if (!this._python) {
      const configured = (this.config().get('pythonPath') || '').trim();
      let fromPythonExt = '';
      if (vscode.workspace.isTrusted) {
        fromPythonExt = (vscode.workspace.getConfiguration('python').get('defaultInterpreterPath') || '').trim();
        const folder = (vscode.workspace.workspaceFolders || [])[0];
        if (fromPythonExt.includes('${workspaceFolder}') && folder) {
          fromPythonExt = fromPythonExt.replace('${workspaceFolder}', folder.uri.fsPath);
        }
        if (fromPythonExt === 'python' || fromPythonExt.includes('${')) fromPythonExt = '';
      }
      this._python = py.findPython(py.defaultCandidates(configured, fromPythonExt)).then(
        (found) => {
          this.log('using Python ' + found.version + ' (' + found.command + ', from ' + found.source + ')');
          return found;
        },
        (err) => {
          this._python = null;
          throw err;
        }
      );
    }
    return this._python;
  }

  resetPython() {
    this._python = null;
  }

  storeDir(root) {
    const setting = (this.config(vscode.Uri.file(root)).get('storeLocation') || '').trim();
    if (!setting) return null; // CLI default: <root>/.flowreview
    const expanded = setting.replace('${workspaceFolder}', root);
    return path.isAbsolute(expanded) ? expanded : path.join(root, expanded);
  }

  storeDirResolved(root) {
    return this.storeDir(root) || path.join(root, '.flowreview');
  }

  /** Run a CLI command for a project root. */
  async cli(root, args, stdin) {
    const python = await this.python();
    const started = Date.now();
    try {
      const out = await py.run(python, this.extensionPath, args, { root, store: this.storeDir(root), stdin });
      this.log(args.slice(0, 3).join(' ') + ' - ' + (Date.now() - started) + ' ms');
      return out;
    } catch (err) {
      this.log(args.slice(0, 3).join(' ') + ' - failed: ' + err.code + ' ' + err.message);
      throw err;
    }
  }

  async userName() {
    if (this._userName) return this._userName;
    let name = (this.config().get('userName') || '').trim();
    if (!name) {
      name = await new Promise((resolve) => {
        cp.execFile('git', ['config', '--get', 'user.name'], { timeout: 5000, windowsHide: true }, (err, stdout) =>
          resolve(err ? '' : String(stdout).trim())
        );
      });
    }
    if (!name) {
      try {
        name = os.userInfo().username;
      } catch (e) {
        name = 'user';
      }
    }
    this._userName = name.replace(/[\r\n:]/g, ' ').trim() || 'user';
    return this._userName;
  }

  language() {
    const setting = this.config().get('language') || 'auto';
    const lang = setting === 'auto' ? vscode.env.language || 'en' : setting;
    return lang.toLowerCase().startsWith('zh') ? 'zh' : 'en';
  }

  analysisArgs(root) {
    const cfg = this.config(vscode.Uri.file(root));
    const args = ['--max-depth', String(cfg.get('maxDepth', 8)), '--cli-path', py.cliPath(this.extensionPath)];
    if (!cfg.get('groupByComments', true)) args.push('--no-groups');
    return args;
  }

  /** Roots of open workspace folders that already have a review store. */
  async roots() {
    return (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath);
  }

  rootFor(uri) {
    const folder = vscode.workspace.getWorkspaceFolder(uri);
    if (folder) return folder.uri.fsPath;
    return uri.scheme === 'file' ? path.dirname(uri.fsPath) : null;
  }

  showError(err, prefix) {
    const message = (prefix ? prefix + ': ' : '') + (err && err.message ? err.message : String(err));
    this.log('error: ' + message + (err && err.extra && err.extra.trace ? '\n' + err.extra.trace : ''));
    if (err && err.code === 'python-missing') {
      vscode.window.showErrorMessage(message, 'Open Settings').then((choice) => {
        if (choice) vscode.commands.executeCommand('workbench.action.openSettings', 'flowReview.pythonPath');
      });
    } else {
      vscode.window.showErrorMessage(message, 'Show Log').then((choice) => {
        if (choice) this.output.show();
      });
    }
  }
}

function relEntry(root, fsPath, qualname) {
  const rel = path.relative(root, fsPath).split(path.sep).join('/');
  return qualname ? rel + '::' + qualname : rel;
}

async function pickPythonDocument(uriArg) {
  if (uriArg instanceof vscode.Uri) return { uri: uriArg, line: null };
  const editor = vscode.window.activeTextEditor;
  if (!editor || editor.document.languageId !== 'python') {
    vscode.window.showInformationMessage('Open a Python file first, then generate its flow.');
    return null;
  }
  if (editor.document.isDirty) {
    const choice = await vscode.window.showWarningMessage(
      'This file has unsaved changes. Flow Review reads the file on disk.',
      'Save and Continue',
      'Use Saved Version'
    );
    if (!choice) return null;
    if (choice === 'Save and Continue') await editor.document.save();
  }
  return { uri: editor.document.uri, line: editor.selection.active.line + 1 };
}

async function generate(host, mode, uriArg) {
  const target = await pickPythonDocument(uriArg);
  if (!target) return;
  if (target.uri.scheme !== 'file') {
    vscode.window.showInformationMessage('Flow Review works on files on disk.');
    return;
  }
  const root = host.rootFor(target.uri);
  let entry;
  try {
    if (mode === 'file') {
      entry = relEntry(root, target.uri.fsPath, '');
    } else {
      const rel = relEntry(root, target.uri.fsPath, '');
      let symbol = null;
      if (target.line) {
        const res = await host.cli(root, ['symbols', '--file', rel, '--line', String(target.line)]);
        symbol = res.enclosing;
      }
      if (!symbol) {
        const res = await host.cli(root, ['symbols', '--file', rel]);
        const items = res.symbols.map((s) => ({
          label: s.qualname,
          description: 'line ' + s.line,
          detail: s.doc || undefined,
          entry: s.entry,
        }));
        if (res.script && res.script.hasTopLevelCode) {
          // after the functions: with the cursor outside every function, pressing Enter on the
          // first item must not silently give the module's top-level assignments instead of an algorithm
          items.push({ label: 'The script itself (top-level code, not a function)', description: rel, entry: res.script.entry });
        }
        if (!items.length) {
          vscode.window.showInformationMessage('No function found in ' + rel + '.');
          return;
        }
        const picked = await vscode.window.showQuickPick(items, {
          placeHolder: 'Which function is the entry of the algorithm?',
          matchOnDetail: true,
        });
        if (!picked) return;
        entry = picked.entry;
      } else {
        entry = symbol.entry;
      }
    }
    await FlowPanel.open(host, root, entry, { analyze: true });
    if (host.tree) host.tree.refresh();
  } catch (err) {
    host.showError(err, 'Could not generate the flow');
  }
}

async function listEntries(host) {
  const out = [];
  for (const root of await host.roots()) {
    try {
      const res = await host.cli(root, ['entries']);
      for (const e of res.entries) out.push({ root, entry: e });
    } catch (err) {
      if (err.code === 'python-missing') throw err;
      host.log('entries failed for ' + root + ': ' + err.message);
    }
  }
  return out;
}

async function openFlow(host) {
  try {
    const entries = await listEntries(host);
    if (!entries.length) {
      vscode.window.showInformationMessage(
        'No flow has been generated in this workspace yet. Open a Python file and run "Flow Review: Generate Flow for Function at Cursor".'
      );
      return;
    }
    const picked = await vscode.window.showQuickPick(
      entries.map((x) => ({
        label: x.entry.qualname || path.basename(x.entry.file),
        description: x.entry.file + '  ' + (x.entry.current || ''),
        detail: x.entry.baseline
          ? 'Baseline ' + x.entry.baseline.graphVersion + ' confirmed by ' + x.entry.baseline.confirmedBy
          : 'No baseline confirmed',
        item: x,
      })),
      { placeHolder: 'Open which flow?' }
    );
    if (picked) await FlowPanel.open(host, picked.item.root, picked.item.entry.key, {});
  } catch (err) {
    host.showError(err, 'Could not list flows');
  }
}

/** Resolve a reference token against every workspace store and open it. */
async function openReference(host, text) {
  let token = text;
  if (!token) {
    const editor = vscode.window.activeTextEditor;
    let preset = '';
    if (editor && !editor.selection.isEmpty) preset = editor.document.getText(editor.selection);
    if (!refs.firstRef(preset)) {
      const clip = await vscode.env.clipboard.readText();
      if (refs.firstRef(clip)) preset = refs.firstRef(clip).token;
    }
    token = await vscode.window.showInputBox({
      prompt: 'Reference to open, e.g. [[fr:node:n_1a2b3c4d5e@g_0123456789ab]]',
      value: refs.firstRef(preset) ? refs.firstRef(preset).token : '',
      ignoreFocusOut: true,
    });
    if (!token) return;
  }
  const ref = refs.firstRef(token);
  if (!ref) {
    vscode.window.showErrorMessage('Not a Flow Review reference: ' + String(token).slice(0, 80) + '. Expected [[fr:<type>:<id>@<graphVersion>]].');
    return;
  }
  try {
    let best = null;
    for (const root of await host.roots()) {
      let res;
      try {
        res = (await host.cli(root, ['resolve', ref.token])).references[0];
      } catch (err) {
        if (err.code === 'python-missing') throw err;
        continue;
      }
      if (res.status === 'ok' || res.status === 'stale') {
        best = { root, res };
        break;
      }
      if (!best && res.status === 'missing') best = { root, res };
    }
    if (!best) {
      vscode.window.showErrorMessage('No workspace folder with a Flow Review store is open, so ' + ref.token + ' cannot be resolved.');
      return;
    }
    const { root, res } = best;
    if (res.status === 'missing' && !(res.run && res.entry)) {
      vscode.window.showErrorMessage('Cannot open ' + ref.token + ': ' + res.message);
      return;
    }
    if (!res.entry) {
      vscode.window.showWarningMessage(ref.token + ': ' + (res.message || 'this object is not tied to a flow.'));
      return;
    }
    const focus = { token: ref.token, type: ref.type, message: res.message || null, status: res.status };
    if (res.node) focus.nodeId = res.node.id;
    else if (res.nodeId) focus.nodeId = res.nodeId;
    if (res.edge) focus.edgeId = res.edge.id;
    if (res.run) focus.runId = res.run.runId;
    if (res.review) focus.reviewId = res.review.id;
    if (res.experiment) focus.experimentId = res.experiment.id;
    await FlowPanel.open(host, root, res.entry, { version: res.graphVersion || undefined, focus });
    if (res.status === 'stale' && res.message) vscode.window.showInformationMessage(ref.token + ' ' + res.message);
  } catch (err) {
    host.showError(err, 'Could not open the reference');
  }
}

async function showStatus(host) {
  try {
    const parts = [];
    for (const root of await host.roots()) {
      const res = await host.cli(root, ['--pretty', 'status']);
      parts.push('// ' + root + '\n' + JSON.stringify(res, null, 1));
    }
    const doc = await vscode.workspace.openTextDocument({ content: parts.join('\n\n') || '{}', language: 'jsonc' });
    await vscode.window.showTextDocument(doc, { preview: true });
  } catch (err) {
    host.showError(err, 'Could not read the review status');
  }
}

async function copyAiInstructions(host) {
  const roots = await host.roots();
  if (!roots.length) {
    vscode.window.showInformationMessage('Open the project folder first.');
    return;
  }
  const root = roots[0];
  const python = await host.python().catch(() => ({ command: 'python' }));
  const store = host.storeDirResolved(root);
  const base =
    '"' + python.command + '" -I "' + py.cliPath(host.extensionPath) + '" --root "' + root + '"' +
    (host.storeDir(root) ? ' --store "' + store + '"' : '');
  const text = [
    'This project has an algorithm flow graph and review history kept by the Flow Review extension.',
    'Read them instead of guessing; none of these commands runs project code.',
    '',
    'Start here:   ' + base + ' status',
    'Step tree:    ' + base + ' graph --outline',
    'One node:     ' + base + ' node <nodeId>        (also: neighbors <nodeId>, evidence <nodeId>)',
    'Changes:      ' + base + ' diff',
    'Runs:         ' + base + ' run list   |   run compare <a> <b>',
    'Reviews:      ' + base + ' review list',
    'Leave a note: ' + base + ' review add --target node:<nodeId> --kind question --author ai:<your name> --content "..."',
    '',
    'Cite graph objects as [[fr:node:<nodeId>@<graphVersion>]] (also run:, obs:<run>/<node>, review:, graph:) so I can click back to the canvas.',
    'Say what each claim rests on (static source, an observed run, your inference, or a human-confirmed record), and name missing evidence.',
    'Only I may confirm baselines, review records or expected results: never pass --human.',
    'More detail: ' + path.join(store, 'README.md'),
  ].join('\n');
  await vscode.env.clipboard.writeText(text);
  vscode.window.showInformationMessage('Query instructions for an AI assistant copied to the clipboard.');
}

function activate(context) {
  const host = new Host(context);
  context.subscriptions.push(host.output);
  host.tree = new EntriesTree(host, listEntries);
  host.watch = new Watch(host);
  context.subscriptions.push(vscode.window.registerTreeDataProvider('flowReview.entries', host.tree));

  const reg = (id, fn) => context.subscriptions.push(vscode.commands.registerCommand(id, fn));
  reg('flowReview.generateFromFunction', (uri) => generate(host, 'function', uri));
  reg('flowReview.generateFromFile', (uri) => generate(host, 'file', uri));
  reg('flowReview.openFlow', () => openFlow(host));
  reg('flowReview.openEntry', (root, entryKey) => FlowPanel.open(host, root, entryKey, {}).catch((e) => host.showError(e)));
  reg('flowReview.refresh', () => {
    const panel = FlowPanel.active();
    if (panel) panel.load({ analyze: true });
    else vscode.window.showInformationMessage('Open a flow first.');
  });
  reg('flowReview.refreshEntries', () => host.tree.refresh());
  reg('flowReview.confirmBaseline', () => {
    const panel = FlowPanel.active();
    if (panel) panel.confirmBaseline();
    else vscode.window.showInformationMessage('Open a flow first.');
  });
  reg('flowReview.importRun', () => {
    const panel = FlowPanel.active();
    if (panel) panel.importRun();
    else vscode.window.showInformationMessage('Open a flow first, then import the run record into it.');
  });
  reg('flowReview.recordRun', () => {
    const panel = FlowPanel.active() || FlowPanel.any();
    if (panel) return panel.recordRun().catch((e) => host.showError(e, 'Flow Review'));
    vscode.window.showInformationMessage('Open the flow of the function or script you want to run, then record a run of it.');
    return null;
  });
  reg('flowReview.exportJson', () => {
    const panel = FlowPanel.active();
    if (panel) panel.exportJson();
    else vscode.window.showInformationMessage('Open a flow first.');
  });
  reg('flowReview.openReference', (token) => openReference(host, typeof token === 'string' ? token : undefined));
  reg('flowReview.copyAiInstructions', () => copyAiInstructions(host));
  reg('flowReview.showStatus', () => showStatus(host));
  // what a change did, found by rules: the place to look first after an assistant has worked
  reg('flowReview.checkChange', async (rootArg) => {
    const roots = await host.roots();
    const editor = vscode.window.activeTextEditor;
    const here = editor && editor.document.uri.scheme === 'file' ? host.rootFor(editor.document.uri) : null;
    const root = typeof rootArg === 'string' ? rootArg : roots.includes(here) ? here : roots[0];
    if (!root) {
      vscode.window.showInformationMessage('Open the project folder first.');
      return null;
    }
    return CheckPanel.open(host, root).catch((e) => host.showError(e, 'Could not check the change'));
  });
  reg('flowReview.copyCheckHook', () => copyHook(host).catch((e) => host.showError(e, 'Flow Review')));
  // the project at a glance, found by scanning it: the place to start from
  reg('flowReview.overview', async (rootArg) => {
    const roots = await host.roots();
    const root = typeof rootArg === 'string' ? rootArg : roots[0];
    if (!root) {
      vscode.window.showInformationMessage('Open the project folder first.');
      return null;
    }
    return OverviewPanel.open(host, root).catch((e) => host.showError(e, 'Could not scan the project'));
  });
  // the whole project as one graph: its entries under one root, each opening into its own flow
  reg('flowReview.projectGraph', async (rootArg) => {
    const roots = await host.roots();
    const root = typeof rootArg === 'string' ? rootArg : roots[0];
    if (!root) {
      vscode.window.showInformationMessage('Open the project folder first.');
      return null;
    }
    try {
      const fp = await vscode.window.withProgress({ location: vscode.ProgressLocation.Window, title: 'Flow Review: reading the whole project' },
        () => FlowPanel.open(host, root, ':project', { analyze: true }));
      if (host.tree) host.tree.refresh();
      return fp;
    } catch (e) {
      host.showError(e, 'Could not build the project graph');
      return null;
    }
  });
  reg('flowReview.askAssistant', async () => {
    const panel = FlowPanel.active() || FlowPanel.any();
    const roots = await host.roots();
    const root = panel ? panel.root : roots[0];
    if (!root) {
      vscode.window.showInformationMessage('Open the project folder first.');
      return null;
    }
    return assistant.launch(host, root, null, { entry: panel ? panel.entry : '' }).catch((e) => host.showError(e, 'Flow Review'));
  });
  reg('flowReview.revealInFlow', () => {
    const editor = vscode.window.activeTextEditor;
    const panel = FlowPanel.active() || FlowPanel.any();
    if (!editor || !panel) return;
    panel.revealSource(editor.document.uri.fsPath, editor.selection.active.line + 1);
  });

  // References are clickable wherever text shows up: documents, terminals, and vscode:// links.
  const linkProvider = {
    provideDocumentLinks(document) {
      const links = [];
      const text = document.getText();
      if (text.indexOf('[[fr:') < 0) return links;
      for (const ref of refs.parseRefs(text)) {
        const range = new vscode.Range(document.positionAt(ref.start), document.positionAt(ref.end));
        const link = new vscode.DocumentLink(
          range,
          vscode.Uri.parse('command:flowReview.openReference?' + encodeURIComponent(JSON.stringify([ref.token])))
        );
        link.tooltip = 'Open in the flow canvas';
        links.push(link);
      }
      return links;
    },
  };
  context.subscriptions.push(
    vscode.languages.registerDocumentLinkProvider([{ scheme: 'file' }, { scheme: 'untitled' }, { scheme: 'vscode-chat-code-block' }], linkProvider)
  );
  const terminalLinks = {
    provideTerminalLinks(ctx) {
      return refs.parseRefs(ctx.line).map((ref) => ({
        startIndex: ref.start,
        length: ref.end - ref.start,
        tooltip: 'Open in the flow canvas',
        token: ref.token,
      }));
    },
    handleTerminalLink(link) {
      return openReference(host, link.token);
    },
  };
  context.subscriptions.push(vscode.window.registerTerminalLinkProvider(terminalLinks));
  const uriHandler = {
    handleUri(uri) {
      // vscode://flowreview-local.flow-review/open?ref=<token>
      const params = new URLSearchParams(uri.query);
      const token = params.get('ref');
      return token ? openReference(host, token) : undefined;
    },
  };
  context.subscriptions.push(vscode.window.registerUriHandler(uriHandler));
  context.subscriptions.push(
    vscode.window.registerWebviewPanelSerializer('flowReview.canvas', {
      async deserializeWebviewPanel(panel, state) {
        try {
          if (!state || !state.root || !state.entry) throw new Error('no saved state');
          await FlowPanel.revive(host, panel, state);
        } catch (err) {
          host.log('could not restore a flow panel: ' + err.message);
          panel.dispose();
        }
      },
    })
  );

  // Re-analyze when source changes on disk (edits, git checkout, another tool).
  let timer = null;
  const pending = new Set();
  const schedule = (uri) => {
    if (uri.fsPath.split(path.sep).includes('.flowreview')) return;
    host.watch.changed(uri);
    if (!host.config().get('refreshOnSave', true) || !(FlowPanel.count() + CheckPanel.count())) return;
    pending.add(uri.fsPath);
    clearTimeout(timer);
    timer = setTimeout(() => {
      const files = Array.from(pending);
      pending.clear();
      FlowPanel.sourceChanged(files);
      CheckPanel.sourceChanged(files);
    }, 700);
  };
  // the editor's own watcher misses some: what it did not tell of is looked for (sweep.js)
  const followed = (root) => host.config().get('refreshOnSave', true) || host.watch.mode(root) !== 'off';
  const sweep = host.sweep = new Sweep(() => (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath).filter(followed),
    (files) => files.forEach((file) => schedule(vscode.Uri.file(file))), (line) => host.log(line));
  const told = (uri) => {
    schedule(uri);
    sweep.told(uri.fsPath);
  };
  const watcher = vscode.workspace.createFileSystemWatcher('**/*.py');
  watcher.onDidChange(told);
  watcher.onDidCreate(told);
  watcher.onDidDelete(told);
  context.subscriptions.push(watcher, sweep,
    vscode.workspace.onDidSaveTextDocument((doc) => { if (doc.uri.scheme === 'file' && doc.uri.fsPath.endsWith('.py')) sweep.saved(doc.uri.fsPath); }));
  if (vscode.window.onDidChangeWindowState) context.subscriptions.push(vscode.window.onDidChangeWindowState((e) => { if (e.focused) sweep.look(); }));
  sweep.begin();
  host.watch.begin().catch((e) => host.log('not watching: ' + e.message));
  // Stages regrouped from outside the canvas (an assistant using the command line) show up by themselves.
  const stageTimers = new Map();
  const stagesChanged = (uri) => {
    if (!FlowPanel.count()) return;
    // A write in a second store must not cancel the first store's refresh.
    const dir = path.dirname(uri.fsPath);
    clearTimeout(stageTimers.get(dir));
    stageTimers.set(dir, setTimeout(() => {
      stageTimers.delete(dir);
      FlowPanel.stagesChanged(uri.fsPath);
    }, 500));
  };
  // notes on the project overview written from a terminal (an assistant) show up the same way
  let noteTimer = null;
  const notesChanged = (uri) => {
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => OverviewPanel.storeChanged(uri.fsPath), 500);
  };
  const noteWatcher = vscode.workspace.createFileSystemWatcher('**/overview.json');
  noteWatcher.onDidChange(notesChanged);
  noteWatcher.onDidCreate(notesChanged);
  context.subscriptions.push(noteWatcher);
  // what an assistant reports on a change request, or any record it leaves, shows up on the canvas by itself
  let reviewTimer = null;
  const reviewsChanged = (uri) => {
    if (!FlowPanel.count()) return;
    clearTimeout(reviewTimer);
    reviewTimer = setTimeout(() => FlowPanel.reviewsChanged(uri.fsPath), 600);
  };
  // the project page lists the changes that are asked for: it follows the records too
  const reviewsForPage = (uri) => {
    reviewsChanged(uri);
    notesChanged(uri);
  };
  const reviewWatcher = vscode.workspace.createFileSystemWatcher('**/reviews.jsonl');
  reviewWatcher.onDidChange(reviewsForPage);
  reviewWatcher.onDidCreate(reviewsForPage);
  context.subscriptions.push(reviewWatcher);
  // a recorded run that has ended is in the store: the canvas shows it
  let runTimer = null;
  const runWatcher = vscode.workspace.createFileSystemWatcher('**/runs/*.json');
  const runsChanged = (uri) => {
    if (!FlowPanel.count()) return;
    clearTimeout(runTimer);
    runTimer = setTimeout(() => FlowPanel.runsChanged(uri.fsPath), 700);
  };
  runWatcher.onDidCreate(runsChanged);
  runWatcher.onDidChange(runsChanged);
  context.subscriptions.push(runWatcher);
  // the quick check reads the kept runs too: one of them can have executed what changed
  let checkTimer = null;
  const runsForCheck = (uri) => {
    if (!CheckPanel.count()) return;
    clearTimeout(checkTimer);
    checkTimer = setTimeout(() => CheckPanel.runsChanged(uri.fsPath), 700);
  };
  runWatcher.onDidCreate(runsForCheck);
  runWatcher.onDidChange(runsForCheck);
  // a check that was run again in a terminal has its result in the store
  const checkWatcher = vscode.workspace.createFileSystemWatcher('**/checks.json');
  checkWatcher.onDidChange(stagesChanged);
  checkWatcher.onDidCreate(stagesChanged);
  context.subscriptions.push(checkWatcher);
  // and so has a rule
  const ruleWatcher = vscode.workspace.createFileSystemWatcher('**/rules.json');
  ruleWatcher.onDidChange(stagesChanged);
  ruleWatcher.onDidCreate(stagesChanged);
  context.subscriptions.push(ruleWatcher);
  // and a scenario: kept or removed from a terminal, or run there, it is in the store
  const scenarioWatcher = vscode.workspace.createFileSystemWatcher('**/scenarios.json');
  scenarioWatcher.onDidChange(stagesChanged);
  scenarioWatcher.onDidCreate(stagesChanged);
  scenarioWatcher.onDidDelete(stagesChanged);
  context.subscriptions.push(scenarioWatcher);
  const captionWatcher = vscode.workspace.createFileSystemWatcher('**/captions.json');
  captionWatcher.onDidChange(stagesChanged);
  captionWatcher.onDidCreate(stagesChanged);
  context.subscriptions.push(captionWatcher);
  const stageWatcher = vscode.workspace.createFileSystemWatcher('**/stages.json');
  stageWatcher.onDidChange(stagesChanged);
  stageWatcher.onDidCreate(stagesChanged);
  stageWatcher.onDidDelete(stagesChanged);
  context.subscriptions.push(stageWatcher);
  context.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration('flowReview.pythonPath') || e.affectsConfiguration('python.defaultInterpreterPath')) host.resetPython();
      if (e.affectsConfiguration('flowReview.userName')) host._userName = null;
      if (e.affectsConfiguration('flowReview.language')) {
        FlowPanel.reloadAll();
        CheckPanel.reloadAll();
      }
    })
  );
  context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders(() => host.tree.refresh()));
  const api = {
    host,
    FlowPanel,
    OverviewPanel,
    CheckPanel,
    assistant,
    record,
    watch: host.watch,
    openReference: (token) => openReference(host, token),
    // the registered providers, so tests can call them the way VS Code does
    links: { document: linkProvider, terminal: terminalLinks, uri: uriHandler },
  };
  setTimeout(() => selfTest(context, host), 300);
  return api;
}

/**
 * Development aid, inert in an installed extension: when this extension is
 * loaded from source (F5 / --extensionDevelopmentPath) and the opened folder
 * holds `.flowreview-selftest.json`, run this repository's own integration
 * script inside the extension host and write the results where the marker says.
 * Only tests/integration/index.js of this extension is ever run; the packaged
 * VSIX does not contain it. See tools/run_integration.py.
 */
async function selfTest(context, host) {
  if (context.extensionMode !== vscode.ExtensionMode.Development) return;
  const folder = (vscode.workspace.workspaceFolders || [])[0];
  if (!folder) return;
  const marker = path.join(folder.uri.fsPath, '.flowreview-selftest.json');
  const script = path.join(context.extensionPath, 'tests', 'integration', 'index.js');
  let cfg;
  try {
    cfg = JSON.parse(fs.readFileSync(marker, 'utf8'));
  } catch (e) {
    return;
  }
  if (!fs.existsSync(script) || !cfg || typeof cfg.out !== 'string') return;
  process.env.FLOWREVIEW_TEST_OUT = cfg.out;
  process.env.FLOWREVIEW_TEST_RUNS = cfg.runs || '';
  process.env.FLOWREVIEW_TEST_ASSISTANT = cfg.assistant || '';
  process.env.FLOWREVIEW_TEST_REVIEWER = cfg.reviewer || '';
  const phaseFile = cfg.out + '.phase';
  let phase = 1;
  try {
    phase = Number(fs.readFileSync(phaseFile, 'utf8')) || 1;
  } catch (e) {
    phase = 1;
  }
  host.log('self-test phase ' + phase + ' requested by ' + marker);
  const test = require(script);
  let error = null;
  if (phase === 1) {
    try {
      await test.run();
    } catch (err) {
      error = String(err && err.message ? err.message : err);
    }
    if (cfg.reload !== false && typeof test.afterReload === 'function') {
      // Reload the window for real: the canvas has to come back through the panel
      // serializer and the webview's own saved state. Phase 2 checks that it did.
      fs.writeFileSync(phaseFile, '2');
      vscode.commands.executeCommand('workbench.action.reloadWindow');
      return;
    }
  } else {
    try {
      await test.afterReload();
    } catch (err) {
      error = String(err && err.message ? err.message : err);
    }
  }
  try {
    fs.writeFileSync(cfg.out + '.done', JSON.stringify({ error, vscode: vscode.version, finishedAt: new Date().toISOString() }));
  } catch (e) {
    host.log('could not write the self-test result: ' + e.message);
  }
  if (cfg.closeWindow !== false) vscode.commands.executeCommand('workbench.action.closeWindow');
}

function deactivate() {}

module.exports = { activate, deactivate };
