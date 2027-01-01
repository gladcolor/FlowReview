// The quick check of a change: one page that says what a change did to the
// program, whether it is what was asked for, and whether what was said about it is so. The `check-change` command
// finds it from Git and the source by rules; nothing is run and nothing is
// written. The page is where to look first after an assistant has worked.
'use strict';

const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { cliPath } = require('./python');

const SCRIPTS = ['i18n.js', 'checkflow.js', 'check.js'];
const key = (root) => process.platform === 'win32' ? path.normalize(root).toLowerCase() : path.normalize(root);

class CheckPanel {
  static get(root) {
    return CheckPanel.panels.get(key(root)) || null;
  }

  /** `opts`: `data`, a check that was made already, and `aside`, to show it without taking the keyboard. */
  static async open(host, root, opts) {
    opts = opts || {};
    let cp = CheckPanel.get(root);
    if (!cp) {
      const column = opts.aside ? { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true } : vscode.ViewColumn.Active;
      const panel = vscode.window.createWebviewPanel('flowReview.check', 'What changed: ' + path.basename(root), column, {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [vscode.Uri.file(path.join(host.extensionPath, 'media'))],
      });
      cp = new CheckPanel(host, panel, root);
    } else {
      cp.panel.reveal(undefined, !!opts.aside);
    }
    if (opts.data && !cp.loading) cp.show(opts.data);
    else await cp.load();
    return cp;
  }

  static count() {
    return CheckPanel.panels.size;
  }

  static reloadAll() {
    for (const cp of CheckPanel.panels.values()) cp.load();
  }

  /** Python files were saved: what the page says about them is out of date. */
  static sourceChanged(files) {
    for (const cp of CheckPanel.panels.values()) {
      const root = key(cp.root) + path.sep;
      if (files.some((f) => key(f).startsWith(root))) cp.load();
    }
  }

  /** A recorded run came into the store, or is gone from it. */
  static runsChanged(file) {
    for (const cp of CheckPanel.panels.values()) {
      if (key(path.dirname(path.dirname(file))) === key(cp.host.storeDirResolved(cp.root))) cp.load();
    }
  }

  constructor(host, panel, root) {
    this.host = host;
    this.panel = panel;
    this.root = root;
    this.since = { moment: 'auto', label: '' };
    this.until = null;
    this.asked = '';
    this.said = '';
    this.against = [];
    this.choosing = null;
    this.data = null;
    this.ready = false;
    this.queue = [];
    this.loading = null;
    this.again = false;
    CheckPanel.panels.set(key(root), this);
    // what the project's tests showed is written when they end. The project can lie outside the
    // folders of this window, and so can its store, where the editor's own watcher does not look
    // and so are the sentences an assistant wrote about the steps, and the runs that were recorded
    const store = host.storeDirResolved(root);
    const files = [path.join(store, 'cache', 'tested.json'), path.join(store, 'explained.json')];
    if (!vscode.workspace.getWorkspaceFolder(vscode.Uri.file(store))) files.push(path.join(store, 'runs'));
    const ended = (now, was) => { if (now.nlink || was.nlink) this.load(); };
    for (const file of files) fs.watchFile(file, { interval: 1000, persistent: false }, ended);
    panel.iconPath = vscode.Uri.file(path.join(host.extensionPath, 'media', 'activity.svg'));
    panel.webview.html = this.html();
    panel.webview.onDidReceiveMessage((msg) => this.onMessage(msg));
    panel.onDidDispose(() => {
      this.gone = true;
      for (const file of files) fs.unwatchFile(file, ended);
      CheckPanel.panels.delete(key(root));
      if (host.watch) host.watch.closed(root);
    });
  }

  html() {
    const webview = this.panel.webview;
    const n = crypto.randomBytes(16).toString('hex');
    const uri = (name) => webview.asWebviewUri(vscode.Uri.file(path.join(this.host.extensionPath, 'media', name)));
    const csp = ["default-src 'none'", 'style-src ' + webview.cspSource + " 'unsafe-inline'", "script-src 'nonce-" + n + "'", 'img-src data:', 'font-src ' + webview.cspSource].join('; ');
    return (
      '<!DOCTYPE html>\n<html lang="' + this.host.language() + '">\n<head>\n<meta charset="utf-8">\n' +
      '<meta http-equiv="Content-Security-Policy" content="' + csp + '">\n' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">\n' +
      '<link rel="stylesheet" href="' + uri('style.css') + '">\n<title>Flow Review: what changed</title>\n</head>\n' +
      '<body class="overview-page check-page">\n<div id="app"></div>\n' +
      SCRIPTS.map((s) => '<script nonce="' + n + '" src="' + uri(s) + '"></script>').join('\n') +
      '\n</body>\n</html>'
    );
  }

  post(message) {
    if (this.gone) return;
    if (this.ready) this.panel.webview.postMessage(message);
    else this.queue.push(message);
  }

  /** Check, and check once more when something was asked for meanwhile: the last answer shown
   *  is always about what was asked last. */
  load() {
    if (this.gone) return Promise.resolve();
    if (this.loading) {
      this.again = true;
      return this.loading;
    }
    this.loading = (async () => {
      this.post({ type: 'busy', on: true });
      try {
        do {
          this.again = false;
          await this.ask();
        } while (this.again && !this.gone);
      } finally {
        this.loading = null;
        this.post({ type: 'busy', on: false });
      }
    })();
    return this.loading;
  }

  async ask() {
    const args = checkArgs(this.host, this.since, this.until);
    if (this.said.trim() && this.against.length) args.push('--against', ...this.against);
    try {
      const papers = {};
      if (this.asked.trim()) papers.task = this.asked;
      if (this.said.trim()) papers.said = this.said;
      const out = await this.host.cli(this.root, args, Object.keys(papers).length ? papers : undefined);
      if (this.again || this.gone) return;
      if (Object.keys(papers).length && this.elsewhere(out)) {
        this.asked = this.said = '';
        this.against = [];
        this.again = true; // once more, without them
        return;
      }
      this.show(out);
    } catch (err) {
      if (this.again || this.gone) return;
      this.data = null;
      this.error = err;
      if (!this.until && this.host.watch) this.host.watch.hide(this.root);
      this.post({ type: 'error', message: err.message, code: err.code, settings: { language: this.host.language(), root: this.root } });
      if (err.code !== 'git-missing' && err.code !== 'commit-missing') this.host.showError(err, 'Could not check the change');
    }
  }

  /** Whether this is another change than the one on the page: that one was undone, committed or seen, and no file of
   *  it is in this one. A task or a report that was pasted for it says nothing of what is there now. */
  elsewhere(out) {
    const had = this.data && !this.until ? this.data.files.map((f) => f.path) : [];
    return had.length > 0 && this.data.since.commit === out.since.commit && !out.files.some((f) => had.includes(f.path) || had.includes(f.from));
  }

  /** Put a check on the page, with what the person said about its findings before. */
  show(out) {
    this.data = out;
    this.error = null;
    this.post({
      type: 'check', data: out, asked: this.asked, said: this.said, against: this.against.map((p) => this.shown(p)),
      compared: { since: this.since.label, until: this.until ? this.until.label : '' },
      meant: this.meant(), repeat: !!(this.host.watch && this.host.watch.repeats(this.root)), canRepeat: vscode.workspace.isTrusted !== false,
      settings: { language: this.host.language(), root: this.root },
    });
    if (!this.until && this.host.watch) this.host.watch.told(this.root, out, this.divided(out).open);
  }

  /** The findings a person called meant, by what makes each the same one after the next check. */
  meant() {
    const kept = this.host.context.workspaceState.get('meant:' + key(this.root));
    return Array.isArray(kept) ? kept : [];
  }

  /** The findings of a check: those the person called meant, and those that are open. */
  divided(out) {
    const known = new Set(this.meant());
    const is = (f) => known.has(idOf(f));
    return { settled: out.findings.filter(is), open: out.findings.filter((f) => !is(f)) };
  }

  async setMeant(id, on) {
    const known = this.meant().filter((x) => x !== id);
    if (on) known.push(id);
    await this.host.context.workspaceState.update('meant:' + key(this.root), known.slice(-500));
    if (this.data) this.show(this.data);
  }

  /** The person has seen this: from now on only what changes later is told. */
  async seen(stands) {
    const looked = stands || (this.data && this.data.stands);          // what is on the page as it is pressed
    if (!looked || this.until) return null;
    if (this.loading) await this.loading;
    if (this.gone || this.until || !this.data) return null;
    const moved = () => vscode.window.showInformationMessage('The folder has changed since this was drawn. Look at what is there now first.');
    if (looked !== this.data.stands) return void moved();   // the page shows it already
    try {
      await this.host.cli(this.root, ['check-change', '--mark', 'seen', '--expect', looked]);
    } catch (err) {
      if (err.code !== 'moved-on') throw err;
      moved();
      return this.load();
    }
    if (this.gone || this.until) return null;
    this.since = { moment: 'auto', label: '' };
    return this.load();
  }

  /** What an assistant is told to do about one finding, or about all that are open. */
  repair(id) {
    if (!this.data || this.until) return null;
    const { open, settled } = this.divided(this.data);
    const findings = open.filter((f) => (id ? idOf(f) === id : f.level !== 'unseen'));
    if (!findings.length) return null;
    return require('./assistant').launch(this.host, this.root, 'repair', { findings, settled, since: sinceArgs(this.since, this.data) });
  }

  /** Record a run: of the entry the change can be seen from, when there is a choice the person's. */
  async record() {
    if (!this.data || this.until) return null;
    const kinds = new Map();
    for (const e of this.data.impact.entries) kinds.set(e.entry, 'an entry that reaches the change');
    for (const f of this.data.flows || []) if (f.kind === 'function' && f.change !== 'removed' && !kinds.has(f.key)) kinds.set(f.key, 'changed');
    const items = Array.from(kinds, ([entry, detail]) => ({ label: entry.split('::')[1] || entry, description: entry.split('::')[1] ? entry.split('::')[0] : '', detail, entry }));
    const picked = items.length > 1 ? await vscode.window.showQuickPick(items, { placeHolder: 'Run what? The steps it reaches are the ones it can show.', matchOnDescription: true }) : items[0];
    if (!picked || this.gone) return null;
    const [file, qualname] = picked.entry.split('::');
    return require('./record').launch(this.host, this.root, { key: picked.entry, kind: qualname ? 'function' : 'script', qualname: qualname || '', file }, sinceArgs(this.since, this.data));
  }

  shown(file) {
    const rel = path.relative(this.root, file);
    return (rel && !rel.startsWith('..') && !path.isAbsolute(rel) ? rel : file).split(path.sep).join('/');
  }

  /** What to compare with, picked from the project's own history. */
  async pickBase() {
    const request = this.picking = {};
    const found = await this.host.cli(this.root, ['check-change', '--commits']);
    if (this.gone || this.picking !== request) return null;
    const commits = found.commits || [];
    const short = (c) => c.commit.slice(0, 8);
    const items = [];
    const MOMENTS = {
      seen: ['What you saw last', (m) => 'you said you had seen it, ' + when(m.at)],
      start: ['When watching began', (m) => 'this window was opened, ' + when(m.at)],
      asked: ['Your last message to the assistant', (m) => when(m.at) + ', "' + String(m.said || '').slice(0, 80) + '"'],
    };
    for (const m of found.moments || []) if (MOMENTS[m.moment]) items.push({ label: MOMENTS[m.moment][0], description: MOMENTS[m.moment][1](m), since: { moment: m.moment, label: '' }, until: null });
    items.push({ label: 'The last commit', description: 'what is not committed yet', since: { ref: 'HEAD', label: '' }, until: null });
    if (found.branch) {
      items.push({
        label: 'Where this branch left ' + found.branch.name, description: found.branch.commit.slice(0, 8) + ', everything on this branch',
        since: { ref: found.branch.commit, label: found.branch.name }, until: null,
      });
    }
    commits.slice(1).forEach((c) => items.push({
      label: c.subject || short(c), description: short(c) + ', ' + c.date.slice(0, 10) + ', everything since', since: { ref: c.commit, label: c.subject }, until: null,
    }));
    if (commits.length > 1) items.push({ label: 'One commit by itself', kind: vscode.QuickPickItemKind ? vscode.QuickPickItemKind.Separator : -1 });
    commits.slice(0, -1).forEach((c, i) => items.push({
      label: c.subject || short(c), description: short(c) + ', ' + c.date.slice(0, 10) + ', what it did alone',
      since: { ref: commits[i + 1].commit, label: commits[i + 1].subject }, until: { ref: c.commit, label: c.subject },
    }));
    const picked = await vscode.window.showQuickPick(items, { placeHolder: 'Compare the folder with which version?', matchOnDescription: true });
    if (this.gone || this.picking !== request || !picked || !picked.since) return null;
    this.since = picked.since;
    this.until = picked.until;
    return this.load();
  }

  async onMessage(msg) {
    if (this.gone || !msg || typeof msg.type !== 'string') return null;
    const FlowPanel = require('./panel').FlowPanel;
    try {
      switch (msg.type) {
        case 'ready': {
          this.ready = true;
          const queued = this.queue;
          this.queue = [];
          for (const m of queued) this.panel.webview.postMessage(m);
          return null;
        }
        case 'again':
          return this.load();
        case 'compare':
          return await this.pickBase();
        case 'asked':
          this.asked = String(msg.text || '');
          return this.load();
        case 'said':
          this.choosing = null;
          this.said = String(msg.text || '');
          if (!this.said.trim()) this.against = [];
          return this.load();
        case 'against': {
          const request = this.choosing = {};
          const picked = await vscode.window.showOpenDialog({
            defaultUri: vscode.Uri.file(this.root), canSelectMany: true, canSelectFiles: true, canSelectFolders: !!msg.folders,
            openLabel: 'Look the Numbers Up Here', title: 'Where are the results the report speaks of?',
          });
          if (this.gone || this.choosing !== request || !picked || !picked.length) return null;
          this.against = Array.from(new Set(this.against.concat(picked.map((u) => u.fsPath))));
          return this.load();
        }
        case 'dropAgainst':
          this.against = [];
          this.choosing = null;
          return this.load();
        case 'runTests':
          if (!this.data || this.until) return null;
          return await require('./record').launchChanged(this.host, this.root, sinceArgs(this.since, this.data), this.data.impact);
        case 'meant':
          return await this.setMeant(String(msg.id), !!msg.on);
        case 'seen':
          return await this.seen(msg.stands);
        case 'repair':
          return await this.repair(msg.id === undefined ? null : String(msg.id));
        case 'explain':
          return await require('./assistant').launch(this.host, this.root, 'explain', { function: msg.function ? String(msg.function) : '', since: this.data ? this.data.since.commit : 'HEAD' });
        case 'record':
          return await this.record();
        case 'beside': {
          const both = !this.until && this.data && this.data.ran && this.data.ran.beside;
          return both ? await require('./record').launchBeside(this.host, this.root, both, sinceArgs(this.since, this.data)) : null;
        }
        case 'rerun':
          return await require('./record').launchLike(this.host, this.root, String(msg.run));
        case 'repeat':
          if (this.host.watch) {
            const ran = this.data && this.data.ran;
            const selected = ran && [ran.before, ran.after].find((r) => r && r.again && r.runId === msg.run);
            const as = !msg.on || (selected && !this.until && !this.loading && (!msg.stamp || selected.stamp === msg.stamp));
            if (as) await this.host.watch.setRepeat(this.root, !!msg.on, msg.run, selected && selected.stamp);
          }
          if (this.data) this.show(this.data);
          return null;
        case 'openFlow': {
          const fp = await FlowPanel.open(this.host, this.root, String(msg.entry), { analyze: true });
          if (this.host.tree) this.host.tree.refresh();
          return fp;
        }
        case 'openSource': {
          const file = path.join(this.root, String(msg.file).split('/').join(path.sep));
          if (msg.cell) { // a cell of a notebook, all of them counted: as a text it would be a page of JSON
            const at = new vscode.NotebookRange(msg.cell - 1, msg.cell);
            const book = await vscode.workspace.openNotebookDocument(vscode.Uri.file(file));
            return vscode.window.showNotebookDocument(book, { viewColumn: vscode.ViewColumn.Beside, preview: true, selections: [at] });
          }
          const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(file));
          const line = Math.max(0, (msg.line || 1) - 1);
          const editor = await vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.Beside, preview: true });
          editor.selection = new vscode.Selection(line, 0, line, 0);
          editor.revealRange(new vscode.Range(line, 0, line, 0), vscode.TextEditorRevealType.InCenterIfOutsideViewport);
          return editor;
        }
        case 'copy': {
          if (this.loading) await this.loading; // the findings of now, not those of the question before
          if (!this.data || this.gone) return null;
          await vscode.env.clipboard.writeText(
            'A check by rule of the change in this folder found the following. ' +
            (this.data.tested && this.data.tested.state === 'current' ? 'The tests it speaks of were run on this code. ' : 'Nothing was run for it. ') +
            'Repair what is wrong. For each thing to look at, repair it or say why it is meant. ' +
            'For what was not seen, show it: run it and give the command and its output.\n\n' + this.data.told + leave(this.divided(this.data).settled));
          vscode.window.showInformationMessage('The findings are on the clipboard, worded for the assistant that made the change.');
          return null;
        }
        case 'probeResult':
          this.lastProbe = msg;
          return null;
        default:
          this.host.log('unknown message from the check: ' + msg.type);
          return null;
      }
    } catch (err) {
      if (!this.gone) this.host.showError(err, 'Flow Review');
      return null;
    }
  }

  probe() {
    this.lastProbe = null;
    this.post({ type: 'probe' });
  }
}

CheckPanel.panels = new Map();

/** What makes a finding the same one after the next check: its line may have moved. The page has the same words for it. */
const idOf = (f) => [f.kind, f.function || f.file || '', f.name || '', f.text].join('|');

/** What the person said is meant, for an assistant to leave. */
function leave(findings) {
  if (!findings.length) return '';
  return '\nThe person said that these are meant. Leave them as they are:\n' + findings.map((f) => '- ' + (f.function || f.file || '') + ': ' + f.text).join('\n') + '\n';
}

/** The options that name what the folder is compared with. */
function sinceArgs(since, data) {
  if (since.ref) return ['--since', since.ref];
  return data && !data.since.moment ? ['--since', data.since.ref] : ['--from', data ? data.since.moment : since.moment];
}

/** The check with everything the page shows. */
function checkArgs(host, since, until) {
  const args = ['check-change'].concat(sinceArgs(since), ['--flows']);
  if (until) args.push('--until', until.ref);
  if (host.language() === 'zh') args.push('--lang', 'zh');
  return args;
}

function when(at) {
  const d = new Date(at);
  return isNaN(d) ? 'at a time that was not kept' : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

/**
 * The hooks that run this check when an assistant ends its turn, and that note the message it was
 * sent (what it says to leave alone, and where the folder stood), as the text its settings take. Copied, never written: what runs by itself in someone's assistant is theirs to put there.
 * The command has to read the same in cmd, PowerShell and a POSIX shell: slashes go forward, and
 * the program is quoted only when it must be.
 */
async function copyHook(host) {
  const python = await host.python();
  const slashes = (s) => String(s).split('\\').join('/');
  const quote = (s) => (/[^\w./:\\~+-]/.test(s) ? '"' + s + '"' : s);
  const command = [slashes(python.command)].concat(python.args || [], ['-I', slashes(cliPath(host.extensionPath)), 'check-change', '--hook'], host.language() === 'zh' ? ['--lang', 'zh'] : []).map(quote).join(' ');
  const run = (timeout) => [{ hooks: [{ type: 'command', command, timeout }] }];
  const text = JSON.stringify({ hooks: { UserPromptSubmit: run(10), Stop: run(60) } }, null, 2) + '\n';
  await vscode.env.clipboard.writeText(text);
  vscode.window.showInformationMessage(
    'The two hooks are on the clipboard. For Claude Code, add it to .claude/settings.json of the project; for Codex, to ~/.codex/hooks.json, then trust it with /hooks. ' +
    'If the file has hooks already, add each to the list of its event. When the assistant stops and Python code has changed since your message, you see the verdict, and what you said to leave alone and was not. ' +
    'They never block the assistant.');
  return text;
}

module.exports = { CheckPanel, copyHook, checkArgs, idOf, leave };
