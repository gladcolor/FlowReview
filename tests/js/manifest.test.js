'use strict';
// The manifest says what VS Code shows of the extension before any of its code runs: commands,
// the first-run walkthrough. What it points at has to exist, in the folder and in the package.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const REPO = path.join(__dirname, '..', '..');
const pkg = JSON.parse(fs.readFileSync(path.join(REPO, 'package.json'), 'utf8'));

test('the walkthrough: every step has its page, every picture is there, every link is a command of this extension', () => {
  const commands = new Set(pkg.contributes.commands.map((c) => c.command));
  const walks = pkg.contributes.walkthroughs || [];
  assert.equal(walks.length, 1);
  const steps = walks[0].steps;
  assert.ok(steps.length >= 5, 'the loop takes more than a step or two to show');
  const ids = new Set();
  for (const s of steps) {
    assert.ok(!ids.has(s.id), 'step ids are told apart: ' + s.id);
    ids.add(s.id);
    assert.ok(s.title && s.description, s.id);
    const page = path.join(REPO, s.media.markdown);
    assert.ok(fs.existsSync(page), 'missing page ' + s.media.markdown);
    assert.ok(/^media\//.test(s.media.markdown) && /\.md$/.test(s.media.markdown), 'pages are packed with media/: ' + s.media.markdown);
    const text = fs.readFileSync(page, 'utf8');
    for (const m of text.matchAll(/!\[[^\]]*\]\(([^)]+)\)/g)) {
      assert.ok(!/^https?:/.test(m[1]), 'pictures come with the extension, not from the network: ' + m[1]);
      assert.ok(fs.existsSync(path.join(path.dirname(page), m[1])), s.media.markdown + ' shows a picture that is not there: ' + m[1]);
    }
    const links = Array.from(s.description.matchAll(/\(command:([\w.]+)\)/g)).map((m) => m[1]);
    for (const c of links) assert.ok(commands.has(c), s.id + ' links to a command that is not contributed: ' + c);
    for (const e of s.completionEvents || []) {
      const m = /^onCommand:(.+)$/.exec(e);
      assert.ok(m && commands.has(m[1]), s.id + ' waits for something that never happens: ' + e);
    }
  }
  // the quick check, and then the steps of the loop, in its order
  assert.deepEqual(steps.map((s) => s.id), ['check', 'overview', 'flow', 'read', 'ask', 'hand', 'record', 'accept']);
});

test('the walkthrough says what the canvas says: its words for where a request and a check stand', () => {
  require('../../media/view.js');
  const FR = globalThis.FR;
  const ask = fs.readFileSync(path.join(REPO, 'media', 'walkthrough', '4-ask.md'), 'utf8');
  for (const state of ['asked', 'changed', 'observed', 'accepted']) assert.ok(ask.includes(FR.requestWords[state]), 'the page on asking names "' + FR.requestWords[state] + '"');
  const accept = fs.readFileSync(path.join(REPO, 'media', 'walkthrough', '7-accept.md'), 'utf8').replace(/\s+/g, ' ');
  for (const state of ['pass', 'fail', 'not-reached']) assert.ok(accept.includes(FR.checkWords[state]), 'the page on accepting names "' + FR.checkWords[state] + '"');
});
