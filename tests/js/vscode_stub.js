// A small stand-in for the `vscode` module, enough to run the extension host
// code (src/) and tests/integration/index.js under plain Node.
//
// It is NOT VS Code: it cannot tell you whether a webview loads its scripts or
// whether a menu shows up. It does exercise the host logic end to end - command
// registration, interpreter discovery, every CLI call, the message protocol and
// what is posted to the canvas. tools/run_integration.py runs the same scenario
// in a real VS Code instance.
'use strict';

const fs = require('fs');
const path = require('path');

function create(options) {
  const folder = options.workspaceFolder;
  const pkg = JSON.parse(fs.readFileSync(path.join(options.extensionPath, 'package.json'), 'utf8'));
  const commands = new Map();
  const linkProviders = [];
  const watchers = [];
  const state = { activeEditor: null, panels: [], messages: [], clipboard: '', exports: null };
  /** The button a scripted person presses in a dialog; undefined (dismissed) when nothing was scripted. */
  function answerButton(text, rest) {
    const options = rest.length && typeof rest[0] === 'object' && !Array.isArray(rest[0]) ? rest[0] : null;
    const buttons = rest.filter((r) => typeof r === 'string');
    const next = (state.answers || [])[0];
    (state.dialogs = state.dialogs || []).push({ kind: 'message', text, detail: options && options.detail, modal: !!(options && options.modal), buttons });
    if (!next || !('button' in next) || buttons.indexOf(next.button) < 0) return undefined;
    state.answers.shift();
    return next.button;
  }

  class Uri {
    constructor(scheme, fsPath, pathPart, query) {
      this.scheme = scheme;
      this.fsPath = fsPath || '';
      this.path = pathPart !== undefined ? pathPart : (fsPath || '').split(path.sep).join('/');
      this.query = query || '';
    }
    static file(p) {
      return new Uri('file', p);
    }
    static parse(text) {
      const m = /^([a-z][\w+.-]*):([^?]*)(?:\?(.*))?$/i.exec(text);
      return new Uri(m[1], '', m[2], m[3] ? decodeURIComponent(m[3]) : '');
    }
    toString() {
      return this.scheme + ':' + this.path;
    }
  }
  class Position {
    constructor(line, character) {
      this.line = line;
      this.character = character;
    }
  }
  class Range {
    constructor(a, b, c, d) {
      if (a instanceof Position) {
        this.start = a;
        this.end = b;
      } else {
        this.start = new Position(a, b);
        this.end = new Position(c, d);
      }
    }
  }
  class Selection extends Range {
    constructor(a, b, c, d) {
      super(a, b, c === undefined ? a : c, d === undefined ? b : d);
      this.active = this.end;
    }
    get isEmpty() {
      return this.start.line === this.end.line && this.start.character === this.end.character;
    }
  }
  class EventEmitter {
    constructor() {
      this.listeners = [];
      this.event = (fn) => {
        this.listeners.push(fn);
        return { dispose() {} };
      };
    }
    fire(value) {
      this.listeners.forEach((fn) => fn(value));
    }
  }
  class TreeItem {
    constructor(label, collapsibleState) {
      this.label = label;
      this.collapsibleState = collapsibleState;
    }
  }
  class DocumentLink {
    constructor(range, target) {
      this.range = range;
      this.target = target;
    }
  }
  class ThemeIcon {
    constructor(id) {
      this.id = id;
    }
  }
  class ThemeColor {
    constructor(id) {
      this.id = id;
    }
  }
  class ProcessExecution {
    constructor(process, args, options) { Object.assign(this, { process, args, options }); }
  }
  class Task {
    constructor(definition, scope, name, source, execution) { Object.assign(this, { definition, scope, name, source, execution }); }
  }
  /** What an extension keeps of its own, in memory. */
  const memento = () => {
    const kept = new Map();
    return { get: (k, fallback) => (kept.has(k) ? kept.get(k) : fallback), update: async (k, v) => { if (v === undefined) kept.delete(k); else kept.set(k, JSON.parse(JSON.stringify(v))); }, keys: () => Array.from(kept.keys()) };
  };
  const willSave = new EventEmitter();
  const taskEnded = new EventEmitter();

  function makeDocument(uri, text, languageId) {
    const lines = text.split('\n');
    return {
      uri, languageId, isDirty: false, lineCount: lines.length,
      getText: () => text,
      lineAt: (i) => ({ text: lines[i] || '' }),
      positionAt(offset) {
        const before = text.slice(0, offset).split('\n');
        return new Position(before.length - 1, before[before.length - 1].length);
      },
      save: async () => true,
    };
  }

  function makePanel(viewType, title, column, opts) {
    const received = new EventEmitter();
    const disposed = new EventEmitter();
    const viewState = new EventEmitter();
    const webview = {
      options: opts, cspSource: 'vscode-webview://stub', _html: '',
      asWebviewUri: (uri) => ({ toString: () => 'vscode-webview://stub' + uri.path }),
      onDidReceiveMessage: received.event,
      postMessage(message) {
        state.messages.push(message);
        return Promise.resolve(true);
      },
      set html(value) {
        webview._html = value;
        // the real webview runs main.js, which announces itself
        setTimeout(() => received.fire({ type: 'ready' }), 5);
      },
      get html() {
        return webview._html;
      },
    };
    const panel = {
      viewType, title, viewColumn: column, active: true, visible: true, webview, iconPath: null,
      onDidDispose: disposed.event, onDidChangeViewState: viewState.event,
      reveal() {},
      dispose() {
        disposed.fire();
      },
    };
    state.panels.push(panel);
    return panel;
  }

  const defaults = {};
  for (const key of Object.keys(pkg.contributes.configuration.properties)) {
    defaults[key] = pkg.contributes.configuration.properties[key].default;
  }

  const vscode = {
    Uri, Position, Range, Selection, EventEmitter, TreeItem, DocumentLink, ThemeIcon, ThemeColor, ProcessExecution, Task,
    StatusBarAlignment: { Left: 1, Right: 2 },
    TextDocumentSaveReason: { Manual: 1, AfterDelay: 2, FocusOut: 3 },
    TaskScope: { Global: 1, Workspace: 2 }, TaskRevealKind: { Always: 1, Silent: 2, Never: 3 }, TaskPanelKind: { Shared: 1, Dedicated: 2, New: 3 },
    tasks: {
      // it is noted, not run: a test runs `task.execution` itself and then says that it ended
      executeTask: async (task) => { const e = { task }; (state.tasks = state.tasks || []).push(e); return e; },
      onDidEndTaskProcess: taskEnded.event,
      __ended: (execution, exitCode) => taskEnded.fire({ execution, exitCode }),
    },
    TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 },
    ExtensionMode: { Production: 1, Development: 2, Test: 3 },
    version: null,
    ViewColumn: { One: 1, Two: 2, Beside: -2, Active: -1 },
    NotebookRange: class NotebookRange { constructor(start, end) { this.start = start; this.end = end; } },
    ProgressLocation: { SourceControl: 1, Window: 10, Notification: 15 },
    TextEditorRevealType: { InCenterIfOutsideViewport: 2 },
    env: {
      language: options.language || 'en',
      clipboard: { readText: async () => state.clipboard, writeText: async (t) => { state.clipboard = t; } },
    },
    extensions: {
      getExtension(id) {
        if (id !== pkg.publisher + '.' + pkg.name) return undefined;
        return {
          packageJSON: pkg,
          activate: async () => {
            if (!state.exports) {
              const context = {
                extensionPath: options.extensionPath, subscriptions: [], extensionMode: 3, workspaceState: memento(),
                // VS Code's own storage for the extension: outside the project
                globalStorageUri: Uri.file(path.join(path.dirname(folder), 'global-storage')),
              };
              state.exports = require(path.join(options.extensionPath, pkg.main)).activate(context);
            }
            return state.exports;
          },
        };
      },
    },
    commands: {
      registerCommand(id, fn) {
        commands.set(id, fn);
        return { dispose() {} };
      },
      async executeCommand(id, ...args) {
        if (id === 'vscode.executeLinkProvider') {
          const doc = state.documents.get(args[0]);
          const out = [];
          for (const p of linkProviders) out.push(...(await p.provideDocumentLinks(doc)));
          return out;
        }
        if (id === 'setContext' || id.startsWith('workbench.') || id === 'vscode.open') return undefined;
        const fn = commands.get(id);
        if (!fn) throw new Error("command '" + id + "' not found");
        return fn(...args);
      },
      getCommands: async () => Array.from(commands.keys()),
    },
    languages: {
      registerDocumentLinkProvider(selector, provider) {
        linkProviders.push(provider);
        return { dispose() {} };
      },
    },
    window: {
      get activeTextEditor() {
        return state.activeEditor;
      },
      createOutputChannel: () => ({ appendLine(line) { state.log.push(line); }, show() {}, dispose() {} }),
      registerTreeDataProvider: () => ({ dispose() {} }),
      registerTerminalLinkProvider: () => ({ dispose() {} }),
      registerUriHandler: () => ({ dispose() {} }),
      registerWebviewPanelSerializer: () => ({ dispose() {} }),
      createWebviewPanel: makePanel,
      createStatusBarItem: () => {
        const item = { text: '', visible: false, show() { item.visible = true; }, hide() { item.visible = false; }, dispose() {} };
        state.status = item;
        return item;
      },
      withProgress: async (options, task) => task({ report() {} }, { isCancellationRequested: false, onCancellationRequested: () => ({ dispose() {} }) }),
      createTerminal: (opts) => {
        const terminal = { opts, sent: [], show() {}, sendText(text) { terminal.sent.push(text); }, dispose() {} };
        state.terminals = (state.terminals || []).concat([terminal]);
        return terminal;
      },
      createTextEditorDecorationType: () => ({ dispose() {} }),
      showNotebookDocument: async (notebook, options) => (state.activeNotebook = { notebook, options }),
      async showTextDocument(doc) {
        const document = doc instanceof Uri ? await vscode.workspace.openTextDocument(doc) : doc;
        state.activeEditor = { document, selection: new Selection(0, 0), revealRange() {}, setDecorations() {} };
        return state.activeEditor;
      },
      // A test can say in advance what the person answers: __script([{button: 'Start Codex'}, {input: '{}'}, {pick: 'Codex'}]).
      // Without a scripted answer a dialog is dismissed, as before.
      __script: (answers) => { state.answers = (answers || []).slice(); },
      __terminals: () => state.terminals || [],
      __dialogs: () => state.dialogs || [],
      showInformationMessage: async (text, ...rest) => {
        state.notices.push(text);
        return answerButton(text, rest);
      },
      showWarningMessage: async (text, ...rest) => {
        state.notices.push('warning: ' + text);
        return answerButton(text, rest);
      },
      showErrorMessage: async (text) => { state.errors.push(text); },
      showInputBox: async (opts) => {
        const next = (state.answers || [])[0];
        if (!next || !('input' in next)) return undefined;
        state.answers.shift();
        const problem = opts && opts.validateInput ? opts.validateInput(next.input) : null;
        (state.dialogs = state.dialogs || []).push({ kind: 'input', title: opts && opts.title, value: opts && opts.value, problem });
        return problem ? undefined : next.input;
      },
      showQuickPick: async (items) => {
        const next = (state.answers || [])[0];
        if (next && 'pick' in next) {
          state.answers.shift();
          return items.find((i) => (i.label || i) === next.pick || i.id === next.pick);
        }
        return items[0];
      },
      showOpenDialog: async () => undefined,
      showSaveDialog: async () => undefined,
    },
    workspace: {
      isTrusted: true,
      workspaceFolders: [{ uri: Uri.file(folder), name: path.basename(folder), index: 0 }],
      getWorkspaceFolder(uri) {
        const rel = path.relative(folder, uri.fsPath);
        return rel.startsWith('..') ? undefined : vscode.workspace.workspaceFolders[0];
      },
      getConfiguration(section) {
        return {
          get(key, fallback) {
            const full = section + '.' + key;
            if (Object.prototype.hasOwnProperty.call(options.settings || {}, full)) return options.settings[full];
            if (Object.prototype.hasOwnProperty.call(defaults, full)) return defaults[full];
            return fallback;
          },
        };
      },
      openNotebookDocument: async (uri) => ({ uri, cellCount: JSON.parse(fs.readFileSync(uri.fsPath, 'utf8')).cells.length }),
      async openTextDocument(arg) {
        if (typeof arg === 'string') arg = Uri.file(arg);
        if (arg instanceof Uri) {
          const doc = makeDocument(arg, fs.readFileSync(arg.fsPath, 'utf8'), arg.fsPath.endsWith('.py') ? 'python' : 'plaintext');
          state.documents.set(doc.uri, doc);
          return doc;
        }
        const doc = makeDocument(new Uri('untitled', '', 'Untitled-' + state.documents.size), arg.content || '', arg.language || 'plaintext');
        state.documents.set(doc.uri, doc);
        return doc;
      },
      createFileSystemWatcher(glob) {
        // `glob` is kept so that a test can see what the extension asked to be told of, and fire one watcher alone
        const w = { glob: String(glob), change: new EventEmitter(), create: new EventEmitter(), remove: new EventEmitter() };
        watchers.push(w);
        return {
          onDidChange: w.change.event, onDidCreate: w.create.event, onDidDelete: w.remove.event,
          dispose() {},
        };
      },
      onDidChangeConfiguration: () => ({ dispose() {} }),
      onDidChangeWorkspaceFolders: () => ({ dispose() {} }),
      onDidSaveTextDocument: () => ({ dispose() {} }),
      onWillSaveTextDocument: willSave.event,
      __willSave: (document, reason) => willSave.fire({ document, reason }),
    },
  };
  state.documents = new Map();
  state.log = [];
  state.notices = [];
  state.errors = [];
  // the real watcher reports changes made by any program; poll the folder for .py edits
  const stamps = new Map();
  const scan = (dir) => {
    for (const name of fs.readdirSync(dir)) {
      if (name.startsWith('.') || name === '__pycache__') continue;
      const full = path.join(dir, name);
      const st = fs.statSync(full);
      if (st.isDirectory()) scan(full);
      else if (name.endsWith('.py')) {
        const previous = stamps.get(full);
        stamps.set(full, st.mtimeMs + ':' + st.size);
        if (previous !== undefined && previous !== stamps.get(full)) watchers.forEach((w) => w.change.fire(Uri.file(full)));
      }
    }
  };
  scan(folder);
  const timer = setInterval(() => scan(folder), 150);
  timer.unref();
  return { vscode, state, watchers, memento, stop: () => clearInterval(timer) };
}

module.exports = { create };
