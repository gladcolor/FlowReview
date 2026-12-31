// After a change that did not come from the person's own keyboard, the check is made by itself.
//
// An assistant works in a terminal, in another window or in the background: what tells that it
// changed something is that a Python file is another one on disk and nobody here saved it. When
// the files have been still for a moment, the change is checked by the same command as everywhere,
// the verdict stands in the status bar, and the page opens beside what the person is doing, without
// taking the keyboard. Checking reads the source and runs nothing.
//
// One thing can be run by itself, and only after the person turned it on for this project: the call
// of a run they chose, again, so that the page has what the new code really gives.
'use strict';

const vscode = require('vscode');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const { CheckPanel, checkArgs } = require('./check');
const record = require('./record');

const key = (root) => process.platform === 'win32' ? path.normalize(root).toLowerCase() : path.normalize(root);

class Watch {
  constructor(host) {
    this.host = host;
    this.settle = 2500;        // the files have been still this long: look
    this.pause = 20000;        // and this long: the assistant is not in the middle of it, run
    this.quiet = 5 * 60000;    // a page that was closed stays closed until there was a break this long
    this.byHand = 5000;        // a file that was saved here this short ago was changed by the person
    this.slow = 800;           // a check that takes longer than this is said to be going on
    this.roots = new Map();
    this.saved = new Map();
    this.item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
    this.item.name = 'Flow Review';
    host.context.subscriptions.push(
      this.item,
      vscode.workspace.onWillSaveTextDocument((e) => {
        // an assistant inside the editor edits documents and saves them too: the one in front of the person is theirs
        const active = vscode.window.activeTextEditor;
        const file = key(e.document.uri.fsPath);
        if ((active && active.document === e.document) || e.reason === vscode.TextDocumentSaveReason.FocusOut) this.saved.set(file, Date.now());
        else this.saved.delete(file);
      }),
      vscode.workspace.onDidSaveTextDocument((doc) => {
        const file = key(doc.uri.fsPath);
        if (typeof this.saved.get(file) === 'number') {
          const mark = { at: Date.now(), text: doc.getText() };
          this.saved.set(file, mark);
          setTimeout(() => { if (this.saved.get(file) === mark) this.saved.delete(file); }, this.byHand).unref();
        }
      }),
      vscode.workspace.onDidChangeConfiguration(() => {
        for (const st of this.roots.values()) {
          if (this.mode(st.root) === 'off') {
            clearTimeout(st.timer);
            clearTimeout(st.later);
            st.later = null;
            st.revision++;
            st.consent++;
            this.hide(st.root);
          }
        }
      }),
      vscode.workspace.onDidChangeWorkspaceFolders(({ removed, added }) => {
        for (const f of removed) this.forget(f.uri.fsPath);
        this.begin(added.map((f) => f.uri.fsPath)).catch((err) => this.host.log(err.message));
      }),
      vscode.tasks.onDidEndTaskProcess((e) => this.ended(e)),
      { dispose: () => { for (const st of this.roots.values()) this.forget(st.root); } }
    );
    if (vscode.tasks.onDidEndTask) host.context.subscriptions.push(vscode.tasks.onDidEndTask((e) => this.ended(e)));
  }

  forget(root) {
    const st = this.roots.get(key(root));
    if (!st) return;
    clearTimeout(st.timer);
    clearTimeout(st.later);
    this.roots.delete(key(root));
    this.hide(root);
  }

  hide(root) {
    if (this.shown !== key(root)) return;
    this.now = null;
    this.item.hide();
  }

  /** A large project takes some seconds to read. Until the returned function is called the status bar
   * says so, and then it says again what it said before. */
  working(root) {
    let before;
    const timer = setTimeout(() => {
      before = this.now || null;
      const zh = this.host.language() === 'zh';
      this.say(root, zh ? '$(sync~spin) 正在检查改动…' : '$(sync~spin) Checking the change…',
        zh ? '正在读代码，比较改动前后。不运行任何代码。' : 'Reading the code before and after the change. Nothing is run.');
    }, this.slow);
    return () => {
      clearTimeout(timer);
      if (before === undefined) return;
      if (before) this.say(...before);
      else this.hide(root);
    };
  }

  active(st) {
    const folder = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(st.root));
    return this.roots.get(key(st.root)) === st && folder && key(folder.uri.fsPath) === key(st.root)
      && this.mode(st.root) !== 'off' && fs.existsSync(st.root);
  }

  mode(root) {
    return this.host.config(vscode.Uri.file(root)).get('afterChange', 'open');
  }

  of(root) {
    if (!this.roots.has(key(root))) this.roots.set(key(root), { root, outside: false, last: 0, closed: false, told: false, task: null, tried: new Set(), revision: 0, consent: 0 });
    return this.roots.get(key(root));
  }

  /** Where the folder stands now is what the first change is held against, unless the person said they had seen it later than that. */
  async begin(roots) {
    await Promise.all((roots || await this.host.roots()).map(async (root) => {
      if (this.mode(root) === 'off') return;
      try {
        await this.host.cli(root, ['check-change', '--mark', 'start']);
      } catch (err) {
        this.host.log('not watching ' + root + ': ' + err.message);
      }
    }));
  }

  /** A Python file is another one on disk. */
  changed(uri) {
    const folder = vscode.workspace.getWorkspaceFolder(uri);
    if (!folder || this.mode(folder.uri.fsPath) === 'off') return;
    const st = this.of(folder.uri.fsPath);
    const now = Date.now();
    const file = key(uri.fsPath);
    const saved = this.saved.get(file);
    let manual = saved && now - (saved.at || saved) <= this.byHand;
    if (manual && saved.text !== undefined) {
      try { manual = fs.readFileSync(uri.fsPath, 'utf8').replace(/^\uFEFF/, '') === saved.text; }
      catch (_) { manual = false; }
    }
    if (!manual) this.saved.delete(file);
    st.revision++;
    st.retry = false;
    const pending = !!st.later;
    clearTimeout(st.later);
    st.later = null;
    if (!manual) {
      if (st.closed && now - Math.max(st.last, st.closed) > this.quiet) st.closed = 0;
      st.outside = true;
      st.last = now;
    } else if (!pending && !st.outside && !st.told && !st.looking) return;
    // What is written while the call runs can be its own work. It is checked, and looked at again when the call has ended.
    if (st.task && !this.after(st, uri)) st.during = st.during || !manual;
    else if ((!manual || pending) && this.repeats(st.root)) {
      st.rounds = 0;
      this.soon(st, this.pause);
    }
    this.schedule(st);
  }

  /** Written when the call had ended: not by it, though what it wrote last is still being told. */
  after(st, uri) {
    if (!st.ended) return false;
    try { return fs.statSync(uri.fsPath).mtimeMs > st.endedAt; } catch (_) { return false; }
  }

  schedule(st) {
    clearTimeout(st.timer);
    st.timer = setTimeout(() => this.look(st).catch((e) => this.host.log('not checked: ' + e.message)), this.settle);
  }

  async look(st) {
    if (st.looking) { st.once = true; return st.looking; }
    st.looking = (async () => {
      do {
        st.once = false;
        if (!this.active(st)) return;
        const revision = st.revision;
        try {
          await this.check(st, st.outside, revision);
          if (revision === st.revision && !st.once) st.outside = false;
        } catch (err) {
          this.hide(st.root);
          if (!st.once && !st.retry && this.active(st)) {
            st.retry = true;
            this.schedule(st);
          } else if (!st.once) this.unchecked(st.root, err);
          this.host.log('not checked: ' + err.message);
        }
      } while (st.once);
    })();
    try {
      return await st.looking;
    } finally {
      st.looking = null;
    }
  }

  async check(st, outside, revision) {
    const { root } = st;
    const page = CheckPanel.get(root);
    if (page && !page.until) {                          // it follows the files by itself, where that is not turned off
      if (page.loading) await page.loading;
      if (!page.gone && (!this.host.config().get('refreshOnSave', true) || page.error)) await page.load();
      if (!page.gone) return;
    }
    let data;
    const done = this.working(root);
    try {
      data = await this.host.cli(root, checkArgs(this.host, { moment: 'auto' }));
      done();
    } catch (err) {
      done();
      if (err.code !== 'git-missing' && err.code !== 'commit-missing') throw err;
      if (st.outside) this.unchecked(root, err);        // nothing to compare with
      else this.hide(root);
      return;
    }
    if (st.once || revision !== st.revision || !this.active(st)) return;                                // it has changed again meanwhile
    if (CheckPanel.get(root) && !CheckPanel.get(root).until) return;
    const something = data.findings.length || data.functions.some((f) => f.behaviour);
    if (something && outside && !st.closed && !page && this.mode(root) === 'open') await CheckPanel.open(this.host, root, { data, aside: true });
    else this.told(root, data, data.findings);
  }

  /** The code was changed and nobody checked it: an empty place in the status bar would pass for "nothing wrong". */
  unchecked(root, err) {
    if (!this.active(this.of(root))) return;
    const zh = this.host.language() === 'zh';
    const none = err.code === 'git-missing' || err.code === 'commit-missing';
    this.say(root, zh ? '$(question) 改动未检查' : '$(question) Change not checked', !none ? err.message
      : zh ? 'Git 里没有这个文件夹的旧版本，所以查不了这里的改动。请打开单个项目自己的文件夹，或先提交一个你信得过的版本。'
        : 'Git has no earlier version of this folder, so what is changed here cannot be checked. Open the folder of one project, or commit a version you trust.');
  }

  say(root, text, tooltip, background) {
    this.shown = key(root);
    this.now = [root, text, tooltip, background];
    this.item.text = text;
    this.item.tooltip = 'Flow Review, ' + path.basename(root) + '\n' + tooltip;
    this.item.backgroundColor = background;
    this.item.command = { command: 'flowReview.checkChange', title: 'What changed', arguments: [root] };
    this.item.show();
  }

  /** What the last check of this folder said, in the status bar. */
  told(root, data, open) {
    const st = this.of(root);
    if (!this.active(st)) return this.hide(root);
    const zh = this.host.language() === 'zh';
    const wrong = open.filter((f) => f.level === 'wrong').length;
    const look = open.filter((f) => f.level === 'look').length;
    const functions = data.functions.filter((f) => f.behaviour).length;
    st.told = !!(functions || open.length);
    const summary = (zh && data.summaryShown) || data.summary;
    if (!st.told && data.since && data.since.left && this.mode(root) !== 'off') {       // another branch: what is committed on it was not looked at
      return this.say(root, zh ? '$(question) 改动：已提交的未查看' : '$(question) Change: commits not looked at', summary);
    }
    if (!st.told || this.mode(root) === 'off') {
      this.hide(root);
      return;
    }
    this.say(root, wrong ? (zh ? '$(error) 改动：' + wrong + ' 处不对' : '$(error) Change: ' + wrong + ' wrong')
      : look ? (zh ? '$(eye) 改动：' + look + ' 处要看' : '$(eye) Change: ' + look + ' to look at')
        : data.verdict === 'holds' ? (zh ? '$(pass) 改动：成立' : '$(pass) Change: holds')
          : zh ? '$(git-compare) 改动：' + functions + ' 处，未见有错' : '$(git-compare) Change: ' + functions + ' changed, nothing wrong found',
    summary, wrong ? new vscode.ThemeColor('statusBarItem.errorBackground') : undefined);
  }

  /** The page was closed by the person: while the same work goes on it does not come back by itself. */
  closed(root) {
    this.of(root).closed = Date.now();
  }

  // -- running it again -------------------------------------------------------------------

  repeats(root) {
    const kept = this.host.context.workspaceState.get('repeat:' + key(root));
    return kept && kept.run && kept.stamp && kept.expected ? kept : null;
  }

  async setRepeat(root, on, run, expected) {
    const where = 'repeat:' + key(root);
    const st = this.of(root);
    const consent = ++st.consent;
    clearTimeout(st.later);
    st.later = null;
    if (!on || !run) {
      st.disabled = true;
      return this.host.context.workspaceState.update(where, undefined);
    }
    if (!expected || !this.active(st) || vscode.workspace.isTrusted === false) return null;
    const job = await record.buildLike(this.host, root, run);
    const stamp = this.stamp(root, run, job);
    const go = 'Turn On';
    const answer = await vscode.window.showWarningMessage('Run this by itself after every change?', {
      modal: true,
      detail:
        'Now, and each time Python files here were changed by something other than your own saving and have then been still for ' + Math.round(this.pause / 1000) + ' seconds, this runs in the background:\n\n' + job.command + '\n\n' +
        'This EXECUTES your code with ' + job.python + ', with the arguments of the run you see here, on what was just written and nobody has read yet. ' +
        'It reads and writes whatever that code reads and writes: what an earlier run wrote may be overwritten. ' +
        'Its output is in the terminal panel. It stays on for this project until you turn it off on the page.',
    }, go);
    if (answer !== go || st.consent !== consent || !this.active(st) || vscode.workspace.isTrusted === false) return null;
    return this.agreed(root, run, stamp, expected);
  }

  /** The person said yes. What is there now has not been run yet, and they are looking at it: it is the first. */
  async agreed(root, run, stamp, expected) {
    const st = this.of(root);
    const consent = st.consent;
    st.disabled = false;
    st.tried.clear();
    await this.host.context.workspaceState.update('repeat:' + key(root), { run, stamp, expected, at: new Date().toISOString() });
    if (st.consent === consent && !st.later) this.soon(st, this.settle);
    return true;
  }

  soon(st, wait) {
    st.later = setTimeout(() => {
      st.later = null;
      if (st.task && st.ended) return this.soon(st, wait);        // in a moment
      if (st.task) { st.during = true; return; }
      this.again(st).catch((e) => this.host.log('not run again: ' + e.message));
    }, wait);
  }

  stamp(root, run, job) {
    // A run id can be reused, and the interpreter or store can change.
    if (!/^[\p{L}\p{N}_-]+$/u.test(run)) throw new Error('run-invalid');
    const file = path.join(this.host.storeDirResolved(root), 'runs', run + '.json');
    return crypto.createHash('sha256').update(JSON.stringify([job.python, job.argv])).update(fs.readFileSync(file)).digest('hex');
  }

  /** The call the person chose, on the code as it is now: once for each state of the code. */
  async again(st) {
    const kept = this.repeats(st.root);
    const { revision, consent } = st;
    const allowed = () => kept && kept.stamp && !st.disabled && !st.task && this.active(st)
      && vscode.workspace.isTrusted !== false && st.revision === revision && st.consent === consent
      && (this.repeats(st.root) || {}).stamp === kept.stamp;
    if (!allowed()) return null;
    const data = await this.host.cli(st.root, checkArgs(this.host, { moment: 'auto' }));
    const code = data.code || data.stands;
    if (!allowed() || !data.stands || st.tried.has(code) || (data.ran && data.ran.after)
        || !data.functions.some((f) => f.behaviour)) return null;
    const job = await record.buildLike(this.host, st.root, kept.run);
    if (!allowed() || st.tried.has(code)) return null;
    if (this.stamp(st.root, kept.run, job) !== kept.stamp) {
      // The yes was to another command or another run: it is asked for again, and the page does not say it is on.
      await this.setRepeat(st.root, false);
      this.host.log('not run again, and turned off: the run or the interpreter is not the one that was agreed to');
      const page = CheckPanel.get(st.root);
      if (page && page.data) page.show(page.data);
      return null;
    }
    const folder = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(st.root));
    const processJob = new vscode.ProcessExecution(job.python, job.argv, { cwd: st.root, env: { FLOWREVIEW_EXPECT_RUN: kept.expected } });
    const task = new vscode.Task({ type: 'flow-review', run: kept.run }, folder, 'run after a change', 'Flow Review', processJob, []);
    task.presentationOptions = { reveal: vscode.TaskRevealKind.Silent, focus: false, panel: vscode.TaskPanelKind.Dedicated, clear: true, showReuseMessage: false };
    st.tried.add(code);
    st.ended = false;
    st.task = { task };
    try {
      const execution = await vscode.tasks.executeTask(task);
      if (st.task && st.task.task === task && !st.ended) st.task = execution;
    } catch (err) {
      st.task = null;
      st.tried.delete(code);
      throw err;
    }
    this.host.log('run again after a change: ' + job.command);
    return st.task;
  }

  ended(e) {
    for (const st of this.roots.values()) {
      if (!st.task || (st.task !== e.execution && st.task.task !== e.execution.task)) continue;
      if (st.ended) continue;
      st.ended = true;
      st.endedAt = Date.now();
      this.host.log('the run after a change ended with ' + e.exitCode);
      const page = CheckPanel.get(st.root);
      if (page) page.load();
      else if (this.active(st)) this.schedule(st);
      // Let late file notifications settle. They still trigger a read-only check.
      const task = st.task;
      setTimeout(() => {
        if (st.task !== task) return;
        st.task = null;
        // The assistant may have gone on meanwhile. A program that writes its own files anew each time must not go round for ever.
        if (st.during && !st.later && this.active(st) && this.repeats(st.root)) {
          st.rounds = (st.rounds || 0) + 1;
          if (st.rounds <= 2) this.soon(st, this.pause);
          else this.host.log('not run again: Python files changed during each of the last runs');
        }
        st.during = false;
      }, 1500);
    }
  }
}

module.exports = { Watch };
