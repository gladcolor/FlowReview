// One webview canvas per (project root, entry). The panel owns no model state:
// it asks the CLI for a "bundle" and forwards user actions to the CLI.
'use strict';

const vscode = require('vscode');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const SCRIPTS = ['i18n.js', 'layout.js', 'view.js', 'values.js', 'graph.js', 'net.js', 'canvas.js', 'details.js', 'dock.js', 'main.js'];

function nonce() {
  return crypto.randomBytes(16).toString('base64').replace(/[^A-Za-z0-9]/g, '');
}

class FlowPanel {
  static key(root, entry) {
    return path.normalize(root).toLowerCase() + '\n' + entry;
  }

  static count() {
    return FlowPanel.panels.size;
  }

  static active() {
    for (const p of FlowPanel.panels.values()) if (p.panel.active) return p;
    return FlowPanel.last && FlowPanel.panels.has(FlowPanel.last.key) ? FlowPanel.last : FlowPanel.any();
  }

  static any() {
    for (const p of FlowPanel.panels.values()) return p;
    return null;
  }

  static reloadAll() {
    for (const p of FlowPanel.panels.values()) p.load({});
  }

  /** Python files changed on disk: re-analyze the flows that live in those roots. */
  static sourceChanged(files) {
    for (const p of FlowPanel.panels.values()) {
      const root = path.normalize(p.root).toLowerCase() + path.sep;
      if (files.some((f) => path.normalize(f).toLowerCase().startsWith(root))) p.load({ analyze: true, quiet: true });
    }
  }

  /** The stages of a store were changed from outside (an assistant on the command line): show them. */
  static stagesChanged(file) {
    const dir = path.normalize(path.dirname(file)).toLowerCase();
    for (const p of FlowPanel.panels.values()) {
      if (path.normalize(p.host.storeDirResolved(p.root)).toLowerCase() === dir && !p.loading) p.load({ quiet: true });
    }
  }

  static async open(host, root, entry, opts) {
    opts = opts || {};
    let resolved = entry;
    let first = null;
    if (opts.analyze) {
      first = await host.cli(root, ['analyze', '--entry', entry].concat(host.analysisArgs(root)));
      resolved = first.entry;
    }
    const key = FlowPanel.key(root, resolved);
    let fp = FlowPanel.panels.get(key);
    if (!fp) {
      const column = vscode.window.activeTextEditor ? vscode.ViewColumn.Beside : vscode.ViewColumn.One;
      const panel = vscode.window.createWebviewPanel('flowReview.canvas', 'Flow', column, {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [vscode.Uri.file(path.join(host.extensionPath, 'media'))],
      });
      fp = new FlowPanel(host, panel, root, resolved);
    } else {
      fp.panel.reveal(undefined, false);
    }
    await fp.load({ version: opts.version, focus: opts.focus, analysis: first });
    return fp;
  }

  static async revive(host, panel, state) {
    const fp = new FlowPanel(host, panel, state.root, state.entry);
    await fp.load({ version: state.pinnedVersion || undefined });
    return fp;
  }

  constructor(host, panel, root, entry) {
    this.host = host;
    this.panel = panel;
    this.root = root;
    this.entry = entry;
    this.key = FlowPanel.key(root, entry);
    this.pinnedVersion = null; // set while showing a historical graph
    this.bundle = null;
    this.ready = false;
    this.queue = [];
    this.loading = false;
    this.again = null;
    FlowPanel.panels.set(this.key, this);
    FlowPanel.last = this;
    vscode.commands.executeCommand('setContext', 'flowReview.hasPanel', true);
    panel.iconPath = vscode.Uri.file(path.join(host.extensionPath, 'media', 'activity.svg'));
    panel.webview.options = {
      enableScripts: true,
      localResourceRoots: [vscode.Uri.file(path.join(host.extensionPath, 'media'))],
    };
    panel.webview.html = this.html();
    panel.webview.onDidReceiveMessage((msg) => this.onMessage(msg));
    panel.onDidChangeViewState(() => {
      if (panel.active) FlowPanel.last = this;
    });
    panel.onDidDispose(() => {
      FlowPanel.panels.delete(this.key);
      if (FlowPanel.last === this) FlowPanel.last = null;
      if (!FlowPanel.panels.size) vscode.commands.executeCommand('setContext', 'flowReview.hasPanel', false);
    });
  }

  html() {
    const webview = this.panel.webview;
    const n = nonce();
    const uri = (name) => webview.asWebviewUri(vscode.Uri.file(path.join(this.host.extensionPath, 'media', name)));
    const scripts = SCRIPTS.map((s) => '<script nonce="' + n + '" src="' + uri(s) + '"></script>').join('\n');
    const csp = [
      "default-src 'none'",
      'style-src ' + webview.cspSource + " 'unsafe-inline'",
      "script-src 'nonce-" + n + "'",
      'img-src ' + webview.cspSource + ' data:',
      'font-src ' + webview.cspSource,
    ].join('; ');
    return (
      '<!DOCTYPE html>\n<html lang="' + this.host.language() + '">\n<head>\n<meta charset="utf-8">\n' +
      '<meta http-equiv="Content-Security-Policy" content="' + csp + '">\n' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">\n' +
      '<link rel="stylesheet" href="' + uri('style.css') + '">\n<title>Flow Review</title>\n</head>\n' +
      '<body>\n<div id="app"></div>\n' + scripts + '\n</body>\n</html>'
    );
  }

  post(message) {
    if (this.ready) this.panel.webview.postMessage(message);
    else this.queue.push(message);
  }

  /** (Re)load the bundle; with `analyze` the source is re-read first. */
  async load(opts) {
    opts = opts || {};
    if (this.loading) {
      this.again = Object.assign({}, this.again || {}, opts);
      return;
    }
    this.loading = true;
    let failure = null;
    try {
      if (opts.version !== undefined) this.pinnedVersion = opts.version || null;
      let analysis = opts.analysis || null;
      if (opts.analyze) {
        if (!opts.quiet) this.post({ type: 'busy', on: true, text: 'reading source' });
        try {
          analysis = await this.host.cli(this.root, ['analyze', '--entry', this.entry].concat(this.host.analysisArgs(this.root)));
        } catch (err) {
          if (err.code === 'python-missing') throw err;
          failure = { code: err.code, message: err.message, file: err.extra.file, line: err.extra.line, lastGoodGraph: err.extra.lastGoodGraph };
        }
      }
      const args = ['bundle', '--entry', this.entry];
      if (this.pinnedVersion) args.push('--version', this.pinnedVersion);
      const res = await this.host.cli(this.root, args);
      this.bundle = res.bundle;
      if (this.pinnedVersion && this.bundle.isCurrent) this.pinnedVersion = null;
      const entry = this.bundle.entry;
      const name = entry.qualname || path.basename(entry.file);
      this.panel.title = 'Flow: ' + name + (this.bundle.isCurrent ? '' : ' @ ' + this.bundle.graphVersion);
      this.post({
        type: 'bundle',
        bundle: this.bundle,
        focus: opts.focus || null,
        failure: failure || (entry.lastError && this.bundle.isCurrent ? entry.lastError : null),
        analysis: analysis ? { changed: analysis.changed, previous: analysis.previous, reassociation: analysis.reassociation } : null,
        settings: {
          language: this.host.language(),
          userName: await this.host.userName(),
          root: this.root,
          entry: this.entry,
          pinnedVersion: this.pinnedVersion,
          store: this.host.storeDirResolved(this.root),
        },
      });
      if (this.host.tree) this.host.tree.refresh();
    } catch (err) {
      this.post({ type: 'error', message: err.message, code: err.code });
      this.host.showError(err, 'Flow Review');
    } finally {
      this.post({ type: 'busy', on: false });
      this.loading = false;
      if (this.again) {
        const next = this.again;
        this.again = null;
        this.load(next);
      }
    }
  }

  async human() {
    return ['--human', '--by', await this.host.userName()];
  }

  async act(label, fn) {
    try {
      this.post({ type: 'busy', on: true, text: label });
      return await fn();
    } catch (err) {
      this.post({ type: 'error', message: err.message, code: err.code });
      if (err.code === 'python-missing') this.host.showError(err);
      return null;
    } finally {
      this.post({ type: 'busy', on: false });
    }
  }

  cli(args, stdin) {
    return this.host.cli(this.root, args, stdin);
  }

  async confirmBaseline(note) {
    if (!this.bundle) return;
    if (note === undefined) {
      note = await vscode.window.showInputBox({
        title: 'Confirm graph ' + this.bundle.graphVersion + ' as the baseline',
        prompt: 'Optional note: what makes this version the reference? Later versions are compared against it.',
        ignoreFocusOut: true,
      });
      if (note === undefined) return;
    }
    await this.act('confirming baseline', async () => {
      const args = ['baseline', 'confirm', '--entry', this.entry, '--version', this.bundle.graphVersion].concat(await this.human());
      await this.cli(args, { note: note || '' });
      await this.load({});
    });
  }

  /** Import run records. Without `files` the user picks them in a dialog. */
  async importRun(files) {
    if (!files) {
      const picked = await vscode.window.showOpenDialog({
        canSelectMany: true,
        openLabel: 'Import run record',
        filters: { 'Run records (JSON)': ['json'] },
        defaultUri: vscode.Uri.file(this.root),
      });
      if (!picked || !picked.length) return;
      files = picked.map((u) => u.fsPath);
    }
    await this.act('importing run records', async () => {
      const res = await this.cli(['run', 'import'].concat(files));
      await this.load({});
      const imported = res.imported || [];
      const unlinked = imported.filter((r) => !r.graphVersion);
      const other = imported.filter((r) => r.graphVersion && r.graphVersion !== this.bundle.graphVersion);
      this.post({ type: 'imported', runs: imported });
      if (unlinked.length) {
        vscode.window.showWarningMessage(
          unlinked.length + ' run record(s) could not be tied to a graph version and are listed separately: ' + unlinked[0].link.reason
        );
      } else if (other.length) {
        vscode.window.showInformationMessage(
          other.length + ' run record(s) belong to another graph version (' + other[0].graphVersion + '). Open that version from the Runs tab to see them on their graph.'
        );
      }
    });
  }

  /** Export the bundle as JSON. Without `file` the user picks the destination in a dialog. */
  async exportJson(file) {
    if (!this.bundle) return null;
    if (!file) {
      const target = await vscode.window.showSaveDialog({
        defaultUri: vscode.Uri.file(path.join(this.host.storeDirResolved(this.root), 'exports', 'flow-' + this.bundle.graphVersion + '.json')),
        filters: { JSON: ['json'] },
      });
      if (!target) return null;
      file = target.fsPath;
    }
    return this.act('exporting', async () => {
      const res = await this.cli(['export', '--entry', this.entry, '--version', this.bundle.graphVersion, '--out', file]);
      // not awaited: a notification stays up until dismissed and must not hold the busy state
      vscode.window.showInformationMessage('Exported graph, runs and review records to ' + res.exportedTo, 'Open').then((choice) => {
        if (choice) vscode.window.showTextDocument(vscode.Uri.file(res.exportedTo));
      });
      return res.exportedTo;
    });
  }

  /** Ask the canvas for a picture of itself, rendered by the webview's own engine. */
  snapshot() {
    this.lastSnapshot = null;
    let css = '';
    try {
      css = fs.readFileSync(path.join(this.host.extensionPath, 'media', 'style.css'), 'utf8');
    } catch (e) {
      css = '';
    }
    this.post({ type: 'snapshot', css });
  }

  /** Have the canvas run its interaction self-exercise (synthetic pointer and key events). */
  exercise() {
    this.lastExercise = null;
    this.post({ type: 'exercise' });
  }

  /** Ask the canvas what it is showing (used by the integration test). */
  probe() {
    this.lastProbe = null;
    this.post({ type: 'probe' });
  }

  /** Reveal the innermost node that covers a source line. */
  revealSource(fsPath, line) {
    if (!this.bundle) return;
    const rel = path.relative(this.root, fsPath).split(path.sep).join('/');
    let best = null;
    for (const node of this.bundle.snapshot.nodes) {
      const src = node.source[0];
      if (src.file !== rel || line < src.line || line > src.endLine) continue;
      if (node.kind === 'group' || node.kind === 'arm') continue;
      const span = src.endLine - src.line;
      if (!best || span < best.span) best = { span, id: node.id };
    }
    if (!best) {
      vscode.window.showInformationMessage('That line is not part of the flow shown (' + this.entry + ').');
      return;
    }
    this.panel.reveal(undefined, true);
    this.post({ type: 'reveal', nodeId: best.id });
  }

  async openSource(msg) {
    const file = path.join(this.root, msg.file.split('/').join(path.sep));
    try {
      const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(file));
      const start = Math.max(0, (msg.line || 1) - 1);
      const end = Math.max(start, (msg.endLine || msg.line || 1) - 1);
      const range = new vscode.Range(start, 0, end, doc.lineAt(Math.min(end, doc.lineCount - 1)).text.length);
      const column = this.panel.viewColumn === vscode.ViewColumn.One ? vscode.ViewColumn.Two : vscode.ViewColumn.One;
      const editor = await vscode.window.showTextDocument(doc, { viewColumn: column, preserveFocus: false, preview: true });
      editor.selection = new vscode.Selection(range.start, range.start);
      editor.revealRange(range, vscode.TextEditorRevealType.InCenterIfOutsideViewport);
      const deco = vscode.window.createTextEditorDecorationType({
        backgroundColor: new vscode.ThemeColor('editor.findMatchHighlightBackground'),
        isWholeLine: true,
      });
      editor.setDecorations(deco, [range]);
      setTimeout(() => deco.dispose(), 1600);
    } catch (err) {
      vscode.window.showWarningMessage('Could not open ' + msg.file + ': ' + err.message);
    }
  }

  async onMessage(msg) {
    if (!msg || typeof msg.type !== 'string') return;
    switch (msg.type) {
      case 'ready': {
        this.ready = true;
        const queued = this.queue;
        this.queue = [];
        for (const m of queued) this.panel.webview.postMessage(m);
        return;
      }
      case 'state':
        return;
      case 'refresh':
        return this.load({ analyze: true });
      case 'openSource':
        return this.openSource(msg);
      case 'confirmBaseline':
        return this.confirmBaseline(msg.note);
      case 'importRun':
        return this.importRun();
      case 'exportJson':
        return this.exportJson();
      case 'openVersion':
        return this.load({ version: msg.graphVersion || null, focus: msg.focus || null });
      case 'openRef':
        return vscode.commands.executeCommand('flowReview.openReference', msg.token);
      case 'copy':
        await vscode.env.clipboard.writeText(msg.text || '');
        this.post({ type: 'notice', text: msg.notice || 'Copied to the clipboard.' });
        return;
      case 'openInChat':
        await vscode.env.clipboard.writeText(msg.text || '');
        try {
          await vscode.commands.executeCommand('workbench.action.chat.open', { query: msg.text || '', isPartialQuery: true });
          this.post({ type: 'notice', text: 'Opened in chat (also copied to the clipboard).' });
        } catch (err) {
          this.post({ type: 'notice', text: 'No chat view is available here. The context is on the clipboard: paste it into your assistant.' });
        }
        return;
      case 'overlay':
        return this.act('loading run', async () => {
          const res = await this.cli(['run', 'overlay', msg.runId, '--entry', this.entry, '--version', this.bundle.graphVersion]);
          this.post({ type: 'overlay', overlay: res.overlay, requestId: msg.requestId });
        });
      case 'preview':
        // one image preview of a run record, fetched when the values panel is about to show it
        return (async () => {
          try {
            const res = await this.cli(['run', 'preview', String(msg.runId), String(msg.key)]);
            this.post({ type: 'preview', runId: msg.runId, key: msg.key, uri: 'data:' + res.preview.mime + ';base64,' + res.preview.base64 });
          } catch (err) {
            this.post({ type: 'preview', runId: msg.runId, key: msg.key, error: String((err && err.message) || err) });
          }
        })();
      case 'runDetail':
        return this.act('loading run', async () => {
          const res = await this.cli(['run', 'show', msg.runId]);
          this.post({ type: 'runDetail', run: res.run });
        });
      case 'compareRuns':
        return this.act('comparing runs', async () => {
          const res = await this.cli(['run', 'compare', msg.a, msg.b]);
          this.post({ type: 'comparison', comparison: res.comparison });
        });
      case 'addReview':
        return this.act('saving record', async () => {
          const payload = {
            target: msg.target,
            kind: msg.kind,
            content: msg.content,
            status: msg.confirmed ? 'confirmed' : 'open',
            human: true,
            by: await this.host.userName(),
            evidence: msg.evidence || null,
          };
          const args = ['review', 'add', '--entry', this.entry];
          if (!this.bundle.isCurrent) args.push('--version', this.bundle.graphVersion);
          await this.cli(args, payload);
          await this.load({});
        });
      case 'stage':
        // steps grouped into a stage on the canvas: the person at the canvas is the author
        return this.act('saving stages', async () => {
          const who = { human: true, by: await this.host.userName() };
          const at = ['--entry', this.entry];
          if (!this.bundle.isCurrent) at.push('--version', this.bundle.graphVersion);
          let focus = null;
          if (msg.op === 'add') {
            const res = await this.cli(['stage', 'add'].concat(at), Object.assign({ nodes: (msg.nodes || []).join(','), title: msg.title || '', note: msg.note || '' }, who));
            focus = { nodeId: res.stage.id, fold: true };
          } else if (msg.op === 'rename') {
            await this.cli(['stage', 'rename', String(msg.id)].concat(at), Object.assign({ title: msg.title || '', note: msg.note || '' }, who));
            focus = { nodeId: String(msg.id) };
          } else if (msg.op === 'remove') {
            await this.cli(['stage', 'remove', String(msg.id)].concat(at), who);
          } else if (msg.op === 'reset') {
            await this.cli(['stage', 'reset', '--block', String(msg.block)].concat(at), who);
          } else {
            throw new Error('unknown stage operation: ' + msg.op);
          }
          await this.load({ focus });
        });
      case 'updateReview':
        return this.act('saving record', async () => {
          const payload = { human: true, by: await this.host.userName() };
          if (msg.content !== undefined) payload.content = msg.content;
          if (msg.status !== undefined) payload.status = msg.status;
          await this.cli(['review', 'update', msg.id], payload);
          await this.load({});
        });
      case 'relinkReview':
        return this.act('re-associating record', async () => {
          await this.cli(['review', 'relink', msg.id, '--node', msg.node].concat(await this.human()));
          await this.load({});
        });
      case 'saveExperiment':
        return this.act('saving comparison plan', async () => {
          const payload = {
            node: msg.node, title: msg.title, replace: msg.replace, keep_fixed: msg.keepFixed,
            criteria: msg.criteria, run_a: msg.runA || null, run_b: msg.runB || null,
            human: true, by: await this.host.userName(),
          };
          const args = ['experiment', 'save'];
          if (msg.id) args.push(msg.id);
          args.push('--entry', this.entry);
          await this.cli(args, payload);
          await this.load({});
        });
      case 'confirmExpectation':
        return this.act('confirming expected result', async () => {
          await this.cli(['experiment', 'confirm', msg.id], {
            expectation: msg.expectation, expected_run: msg.expectedRun || null, human: true, by: await this.host.userName(),
          });
          await this.load({});
        });
      case 'exportRegression':
        return this.act('exporting regression check', async () => {
          const res = await this.cli(['experiment', 'export', msg.id]);
          const file = res.regressionCheck.exportedTo;
          vscode.window.showInformationMessage('Regression check description written to ' + file, 'Open').then((choice) => {
            if (choice) vscode.window.showTextDocument(vscode.Uri.file(file));
          });
        });
      case 'buildContext':
        return this.act('building context', async () => {
          const payload = { select: (msg.select || []).join(','), question: msg.question || '', run: (msg.runs || []).join(',') };
          const args = ['context', '--entry', this.entry, '--version', this.bundle.graphVersion, '--neighbors', String(msg.neighbors === undefined ? 1 : msg.neighbors)];
          if (msg.includeCode === false) args.push('--no-code');
          if (msg.save) args.push('--save');
          const res = await this.cli(args, payload);
          this.post({ type: 'context', context: res, requestId: msg.requestId });
          if (msg.save) await this.load({});
        });
      case 'saveAnswer':
        return this.act('saving answer', async () => {
          const args = ['discussion', 'save'];
          if (msg.id) args.push(msg.id);
          args.push('--entry', this.entry, '--version', this.bundle.graphVersion);
          const res = await this.cli(args, {
            answer: msg.answer, author: 'ai:' + (msg.author || 'assistant').replace(/[\s:]+/g, '-'),
            question: msg.question || '', context: msg.context || '', select: (msg.select || []).join(','),
          });
          this.post({ type: 'answerSaved', discussion: res.discussion });
          await this.load({});
        });
      case 'resolveRefs':
        return this.act('checking references', async () => {
          const res = await this.cli(['resolve'], { text: msg.text || '' }).catch((err) => {
            if (err.code === 'ref-invalid') return { references: [] };
            throw err;
          });
          this.post({ type: 'refs', references: res.references, requestId: msg.requestId });
        });
      case 'openFile': {
        const file = msg.path;
        if (file && fs.existsSync(file)) {
          vscode.commands.executeCommand('vscode.open', vscode.Uri.file(file));
        } else {
          vscode.window.showWarningMessage('This artifact is not at the recorded location any more: ' + file);
        }
        return;
      }
      case 'pickEntry':
        return vscode.commands.executeCommand('flowReview.openFlow');
      case 'openOverview':
        return vscode.commands.executeCommand('flowReview.overview', this.root);
      case 'openProject':
        // one level up from an entry function: the whole project as one graph
        return vscode.commands.executeCommand('flowReview.projectGraph', this.root);
      case 'log':
        this.host.log('[canvas] ' + msg.text);
        return;
      case 'probeResult':
        this.lastProbe = msg;
        return;
      case 'snapshotResult':
        this.lastSnapshot = msg;
        return;
      case 'exerciseResult':
        this.lastExercise = msg;
        return;
      default:
        this.host.log('unknown message from canvas: ' + msg.type);
    }
  }
}

FlowPanel.panels = new Map();
FlowPanel.last = null;

module.exports = { FlowPanel };
