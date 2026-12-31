'use strict';
// What the editor's own watcher did not tell of (src/sweep.js): in one of six runs in real VS Code a file
// written soon after the window opened was never told of, and in another the watcher ended and was started again.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { Sweep } = require('../../src/sweep');

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function folder(t, settings) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'flow sweep ')));
  const told = [], log = [];
  const roots = [root];
  const sweep = Object.assign(new Sweep(() => roots, (files) => told.push(files.map((f) => path.relative(root, f).split(path.sep).join('/')).sort()), (line) => log.push(line)), { every: 1e6 }, settings);
  /** Written `ago` milliseconds ago. */
  const write = (name, text, ago = 60000) => {
    const file = path.join(root, name);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, text);
    const at = new Date(Date.now() - ago);
    fs.utimesSync(file, at, at);
    return file;
  };
  t.after(() => { sweep.dispose(); fs.rmSync(root, { recursive: true, force: true, maxRetries: 5 }); });
  return { root, roots, told, log, sweep, write };
}

test('a change nobody told of is told once: a file that is another one, a new one, one that is gone', async (t) => {
  const { root, told, log, sweep, write } = folder(t);
  write('fit.py', 'x = 1\n', 90000);
  write('pkg/old.py', 'y = 1\n', 90000);
  write('notes.txt', 'n', 90000);
  await sweep.begin();
  assert.deepEqual(told, [], 'how the folder stands is no change');
  await sweep.look();
  assert.deepEqual(told, []);
  write('fit.py', 'x = 2\n');
  write('pkg/new.py', 'z = 1\n');
  write('notes.txt', 'nn');
  fs.rmSync(path.join(root, 'pkg/old.py'));
  await sweep.look();
  assert.deepEqual(told, [['fit.py', 'pkg/new.py', 'pkg/old.py']]);
  assert.match(log.join('\n'), /did not tell of 3 changed files/);
  await sweep.look();
  assert.equal(told.length, 1);
});

test('what the editor told of is not told again, and it gets a moment to do so', async (t) => {
  const { root, told, sweep, write } = folder(t, { fresh: 400 });
  write('fit.py', 'x = 1\n');
  await sweep.begin();
  const file = write('fit.py', 'x = 20\n', 0);
  await sweep.look();
  assert.deepEqual(told, [], 'just written: the editor may be about to tell');
  await sweep.told(file);
  await wait(800);
  await sweep.look();
  assert.deepEqual(told, []);
  write('fit.py', 'x = 300\n', 0);
  await sweep.look();
  for (let i = 0; i < 40 && !told.length; i++) await wait(100);
  assert.deepEqual(told, [['fit.py']], 'it looks again by itself soon after');
  fs.rmSync(file);
  await sweep.told(file);
  await sweep.look();
  assert.equal(told.length, 1, 'a file that is gone was told of too');
  assert.equal(path.basename(root).startsWith('flow sweep'), true);
});

test('a file saved in the editor is told within the time in which it counts as the person\'s', async (t) => {
  const { told, sweep, write } = folder(t, { fresh: 400 });
  write('fit.py', 'x = 1\n');
  await sweep.begin();
  const file = write('fit.py', 'x = 20\n', 0);
  sweep.saved(file);
  await sweep.told(file);
  await wait(500);
  assert.deepEqual(told, [], 'the editor told of it');
  write('fit.py', 'x = 300\n', 0);
  sweep.saved(file);
  await wait(500);
  assert.deepEqual(told, [['fit.py']]);
});

test('folders of packages and tools are left out, and so is a folder with too much in it', async (t) => {
  const { root, roots, told, log, sweep, write } = folder(t, { most: 12 });
  const aside = ['.venv/a.py', 'node_modules/b/b.py', 'lib/site-packages/c.py', '.flowreview/runs/d.py', '__pycache__/e.py'];
  for (const name of aside) write(name, 'x = 1\n', 90000);
  await sweep.begin();
  for (const name of aside) {
    await sweep.told(write(name, 'x = 22\n'));
  }
  await sweep.look();
  assert.deepEqual(told, []);
  assert.equal(sweep.known.get(Array.from(sweep.known.keys())[0]).size, 0);
  for (let i = 0; i < 15; i++) write('many/m' + i + '.py', 'x = 1\n');
  await sweep.look();
  await sweep.look();
  assert.deepEqual(told, []);
  assert.equal(log.filter((l) => /only the editor tells/.test(l)).length, 1);
  roots.length = 0;                               // the folder is closed, and opened again
  await sweep.look();
  assert.equal(sweep.known.size, 0);
  assert.ok(root);
});

test('a folder that cannot be read for a moment has not lost its files, and what is told during a look is not told again', async (t) => {
  const { root, told, sweep, write } = folder(t);
  const file = write('fit.py', 'x = 1\n', 90000);
  await sweep.begin();
  fs.renameSync(root, root + ' away');
  await sweep.look();
  fs.renameSync(root + ' away', root);
  await sweep.look();
  assert.deepEqual(told, []);
  const list = sweep.list;
  sweep.list = async function (dir) {
    const files = await list.call(this, dir);         // listed, and then another one is written and told of
    write('fit.py', 'x = 22\n');
    await sweep.told(file);
    return files;
  };
  await sweep.look();
  sweep.list = list;
  await sweep.look();
  assert.deepEqual(told, []);
});

test('it takes a small part of the time, however long a look takes', async (t) => {
  const { sweep } = folder(t, { every: 10, share: 50 });
  const waits = [];
  sweep.next = (ms) => waits.push(ms);
  sweep.all = async () => { await wait(60); return false; };
  await sweep.look();
  assert.ok(waits[0] >= 50 * 55, 'waits ' + waits[0]);
  const both = [sweep.look(), sweep.look()];
  assert.equal(both[0], both[1], 'one look at a time');
  await both[0];
  sweep.dispose();
  assert.equal(await sweep.look(), null);
});
