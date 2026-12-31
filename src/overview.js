// The project overview: one page that says where the software starts, what it
// takes in, what it produces, what changes its behaviour and what it is made
// of, found by scanning the project (the `overview` command; nothing is run).
// From here an entry is one click away from its flow.
'use strict';

const vscode = require('vscode');
const path = require('path');
const crypto = require('crypto');
const assistant = require('./assistant');

const SCRIPTS = ['i18n.js', 'overview.js'];

function nonce() {
  return crypto.randomBytes(16).toString('base64').replace(/[^A-Za-z0-9]/g, '');
}

class OverviewPanel {
  static get(root) {
    return OverviewPanel.panels.get(path.normalize(root).toLowerCase()) || null;
  }

  static any() {
    return OverviewPanel.panels.values().next().value || null;
  }

  static async open(host, root) {
    let op = OverviewPanel.get(root);
    if (!op) {
      const panel = vscode.window.createWebviewPanel('flowReview.overview', 'Overview: ' + path.basename(root), vscode.ViewColumn.Active, {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [vscode.Uri.file(path.join(host.extensionPath, 'media'))],
      });
      op = new OverviewPanel(host, panel, root);
    } else {
      op.panel.reveal(undefined, false);
    }
    await op.load();
    return op;
  }

  /** The store changed (a note was written from a terminal): show it. */
  static storeChanged(file) {
    const dir = path.normalize(path.dirname(file)).toLowerCase();
    for (const op of OverviewPanel.panels.values()) {
      if (path.normalize(op.host.storeDirResolved(op.root)).toLowerCase() === dir && !op.loading) op.load({ quiet: true });
    }
  }

  constructor(host, panel, root) {
    this.host = host;
    this.panel = panel;
    this.root = root;
    this.data = null;
    this.ready = false;
    this.queue = [];
    this.loading = false;
    OverviewPanel.panels.set(path.normalize(root).toLowerCase(), this);
    panel.iconPath = vscode.Uri.file(path.join(host.extensionPath, 'media', 'activity.svg'));
    panel.webview.html = this.html();
    panel.webview.onDidReceiveMessage((msg) => this.onMessage(msg));
    panel.onDidDispose(() => OverviewPanel.panels.delete(path.normalize(root).toLowerCase()));
  }

  html() {
    const webview = this.panel.webview;
    const n = nonce();
    const uri = (name) => webview.asWebviewUri(vscode.Uri.file(path.join(this.host.extensionPath, 'media', name)));
    const csp = ["default-src 'none'", 'style-src ' + webview.cspSource + " 'unsafe-inline'", "script-src 'nonce-" + n + "'", 'font-src ' + webview.cspSource].join('; ');
    return (
      '<!DOCTYPE html>\n<html lang="' + this.host.language() + '">\n<head>\n<meta charset="utf-8">\n' +
      '<meta http-equiv="Content-Security-Policy" content="' + csp + '">\n' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">\n' +
      '<link rel="stylesheet" href="' + uri('style.css') + '">\n<title>Flow Review overview</title>\n</head>\n' +
      '<body class="overview-page">\n<div id="app"></div>\n' +
      SCRIPTS.map((s) => '<script nonce="' + n + '" src="' + uri(s) + '"></script>').join('\n') +
      '\n</body>\n</html>'
    );
  }

  post(message) {
    if (this.ready) this.panel.webview.postMessage(message);
    else this.queue.push(message);
  }

  async load(opts) {
    opts = opts || {};
    if (this.loading) return;
    this.loading = true;
    if (!opts.quiet) this.post({ type: 'busy', on: true });
    try {
      const cfg = this.host.config(vscode.Uri.file(this.root));
      const res = await this.host.cli(this.root, ['overview', '--max-depth', String(cfg.get('maxDepth', 8))]);
      this.data = res.overview;
      // what has been asked to change, in any flow of the project, and how far each request has got
      let requests = [];
      try {
        requests = (await this.host.cli(this.root, ['request', 'list', '--open'])).requests || [];
      } catch (e) {
        requests = []; // no review store yet: nothing has been asked
      }
      this.requests = requests;
      this.post({
        type: 'overview',
        data: this.data,
        requests,
        settings: { language: this.host.language(), root: this.root, store: this.host.storeDirResolved(this.root), storeInside: !this.host.storeDir(this.root) },
      });
    } catch (err) {
      this.post({ type: 'error', message: err.message, code: err.code });
      this.host.showError(err, 'Could not scan the project');
    } finally {
      this.loading = false;
      this.post({ type: 'busy', on: false });
    }
  }

  async who() {
    return { human: true, by: await this.host.userName() };
  }

  async onMessage(msg) {
    if (!msg || typeof msg.type !== 'string') return;
    const FlowPanel = require('./panel').FlowPanel;
    try {
      switch (msg.type) {
        case 'ready': {
          this.ready = true;
          const queued = this.queue;
          this.queue = [];
          for (const m of queued) this.panel.webview.postMessage(m);
          return;
        }
        case 'rescan':
          return this.load();
        case 'openEntry': {
          // the flow of an entry, generated if it is not there yet
          const fp = await FlowPanel.open(this.host, this.root, String(msg.entry), { analyze: true });
          if (this.host.tree) this.host.tree.refresh();
          return fp;
        }
        case 'openRequest': {
          // a change that was asked for: its flow, at the step it is about
          const focus = msg.node ? { nodeId: String(msg.node) } : null;
          const fp = await FlowPanel.open(this.host, this.root, String(msg.entry), { focus });
          if (this.host.tree) this.host.tree.refresh();
          return fp;
        }
        case 'openSource': {
          const file = path.join(this.root, String(msg.file).split('/').join(path.sep));
          const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(file));
          const line = Math.max(0, (msg.line || 1) - 1);
          const editor = await vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.Beside, preview: true });
          editor.selection = new vscode.Selection(line, 0, line, 0);
          editor.revealRange(new vscode.Range(line, 0, line, 0), vscode.TextEditorRevealType.InCenterIfOutsideViewport);
          return;
        }
        case 'note':
          await this.host.cli(this.root, ['overview', 'note'], Object.assign({ section: msg.section, subject: msg.subject || '', content: msg.content || '' }, await this.who()));
          return this.load({ quiet: true });
        case 'unnote':
          await this.host.cli(this.root, ['overview', 'unnote', String(msg.id)], await this.who());
          return this.load({ quiet: true });
        case 'assistant':
          return assistant.launch(this.host, this.root, msg.task || 'describe', { entry: msg.entry || '' });
        case 'openProject':
          return vscode.commands.executeCommand('flowReview.projectGraph', this.root);
        case 'storeSetting':
          return vscode.commands.executeCommand('workbench.action.openSettings', 'flowReview.storeLocation');
        case 'probeResult':
          this.lastProbe = msg;
          return;
        default:
          this.host.log('unknown message from the overview: ' + msg.type);
      }
    } catch (err) {
      this.post({ type: 'error', message: err.message, code: err.code });
      this.host.showError(err, 'Flow Review');
    }
  }

  probe() {
    this.lastProbe = null;
    this.post({ type: 'probe' });
  }
}

OverviewPanel.panels = new Map();

module.exports = { OverviewPanel };
