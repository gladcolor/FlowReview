// The second pair of ears. The editor tells which files changed on disk, and now and then it does not: its
// watcher is a program of its own that starts late in a new window, and that can end and be started again. A
// page that was not told goes on saying what it said of the code before. So the Python files of the open
// folders are looked at from time to time, by their time and size, and what nobody told of is told then.
//
// It lists folders and asks for the times of files. It opens none, so a file that is only in the cloud stays there.
'use strict';

const fs = require('fs');
const path = require('path');

const SKIP = new Set(['__pycache__', 'node_modules', 'venv', 'env', 'site-packages', 'build', 'dist', 'htmlcov', 'eggs', 'wheels']);
const key = (file) => process.platform === 'win32' ? path.normalize(file).toLowerCase() : path.normalize(file);
const skipped = (name) => name.startsWith('.') || SKIP.has(name) || name.endsWith('.egg-info');

class Sweep {
  /** `roots()`: the folders; `tell(files)`: what nobody told of. */
  constructor(roots, tell, log) {
    Object.assign(this, { roots, tell, log });
    this.every = 20000;      // between two looks
    this.share = 50;         // and at least this many times as long as a look takes
    this.fresh = 3000;       // a file written this short ago: the editor may be about to tell
    this.most = 200000;      // entries of one folder (23,000 take 0.4 s); what has more is left to the editor
    this.known = new Map();  // folder -> its files -> {file, stamp}, or null: too many
    this.timer = null;
    this.looking = null;
    this.over = false;
  }

  begin() {
    return this.look();
  }

  dispose() {
    this.over = true;
    clearTimeout(this.timer);
  }

  next(ms) {
    clearTimeout(this.timer);
    if (this.over) return;
    this.timer = setTimeout(() => this.look(), ms);
    this.timer.unref?.();
  }

  /** One look at a time: who asks during one gets that one. */
  look() {
    if (!this.looking && !this.over) {
      clearTimeout(this.timer);
      const started = Date.now();
      this.looking = this.all().catch((err) => this.log('looking for changed files: ' + err.message)).then((soon) => {
        this.looking = null;
        this.next(soon ? this.fresh + 200 : Math.max(this.every, (Date.now() - started) * this.share));
      });
    }
    return this.looking;
  }

  async all() {
    const roots = this.roots();
    const now = new Set(roots.map(key));
    for (const root of Array.from(this.known.keys())) if (!now.has(root)) this.known.delete(root);
    let soon = false;
    const untold = [];
    for (const root of roots) {
      const known = this.known.get(key(root));
      if (known === null) continue;
      const files = await this.list(root);
      if (files === undefined) continue;              // not to be read now: that says nothing of what is in it
      if (!files) {
        this.known.set(key(root), null);
        this.log('more than ' + this.most + ' files and folders in ' + root + ': only the editor tells of changes there');
        continue;
      }
      if (!known) {
        this.known.set(key(root), files);              // the first look: how the folder stands
        continue;
      }
      for (const [k, one] of files) {
        if (known.get(k)?.stamp === one.stamp) continue;
        const now = await this.stamp(one.file);       // the editor may have told of it since the folder was listed
        if (!now || known.get(k)?.stamp === now.stamp) continue;
        const age = Date.now() - now.at;
        if (age >= 0 && age < this.fresh) soon = true;
        else {
          known.set(k, now);
          untold.push(one.file);
        }
      }
      for (const [k, one] of Array.from(known)) {
        if (files.has(k) || await this.stamp(one.file)) continue;
        if (known.delete(k)) untold.push(one.file);
      }
    }
    if (untold.length && !this.over) {
      this.log('the editor did not tell of ' + untold.length + ' changed file' + (untold.length > 1 ? 's' : '') + ': ' + untold.slice(0, 5).map((f) => path.basename(f)).join(', '));
      this.tell(untold);
    }
    return soon;
  }

  async stamp(file) {
    try {
      const st = await fs.promises.stat(file);
      return { file, at: st.mtimeMs, stamp: st.mtimeMs + ':' + st.size };
    } catch (_) {
      return null;
    }
  }

  /** The Python files below a folder; null when there is too much in it, undefined when it cannot be read. */
  async list(root) {
    const out = new Map();
    const queue = [root];
    let count = 0;
    while (queue.length && !this.over) {
      const dir = queue.pop();
      let entries;
      try {
        entries = await fs.promises.readdir(dir, { withFileTypes: true });
      } catch (_) {
        if (dir === root) return undefined;
        continue;
      }
      count += entries.length;
      if (count > this.most) return null;
      const files = [];
      for (const entry of entries) {
        if (entry.isDirectory()) {
          if (!skipped(entry.name)) queue.push(path.join(dir, entry.name));
        } else if (entry.name.endsWith('.py')) files.push(path.join(dir, entry.name));
      }
      for (const one of await Promise.all(files.map((f) => this.stamp(f)))) if (one) out.set(key(one.file), one);
    }
    return out;
  }

  /** The folder a file is looked for in, when it is one that is looked at. */
  home(file) {
    for (const [root, known] of this.known) {
      const rel = path.relative(root, key(file));
      if (known && rel && !rel.startsWith('..') && !path.isAbsolute(rel) && !path.dirname(rel).split(path.sep).some((p) => p !== '.' && skipped(p))) return known;
    }
    return null;
  }

  /** The editor told of this file. */
  async told(file) {
    const one = await this.stamp(file);
    const known = this.home(file);
    if (known && one) known.set(key(file), one);
    else if (known) known.delete(key(file));
  }

  /** Saved in the editor: if it has not told of it a moment later, it will not. */
  saved(file) {
    const timer = setTimeout(async () => {
      const one = await this.stamp(file);
      const known = this.home(file);
      if (this.over || !one || !known || known.get(key(file))?.stamp === one.stamp) return;
      known.set(key(file), one);
      this.log('the editor did not tell of a file saved in it: ' + path.basename(file));
      this.tell([file]);
    }, this.fresh / 2);
    timer.unref?.();
  }
}

module.exports = { Sweep };
