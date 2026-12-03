'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const refs = require('../../src/refs');

test('parses every reference type with positions', () => {
  const text =
    'See [[fr:node:n_1a2b3c4d5e@g_0123456789ab|impute]] and [[fr:run:r_demo_v1]], ' +
    '[[fr:obs:r_demo_v1/n_1a2b3c4d5e]], [[fr:graph:g_0123456789ab]], [[fr:review:rv_abc]], [[fr:exp:x_1]].';
  const found = refs.parseRefs(text);
  assert.deepEqual(
    found.map((r) => [r.type, r.id, r.graphVersion, r.label]),
    [
      ['node', 'n_1a2b3c4d5e', 'g_0123456789ab', 'impute'],
      ['run', 'r_demo_v1', null, null],
      ['obs', 'r_demo_v1/n_1a2b3c4d5e', null, null],
      ['graph', 'g_0123456789ab', null, null],
      ['review', 'rv_abc', null, null],
      ['exp', 'x_1', null, null],
    ]
  );
  for (const r of found) assert.equal(text.slice(r.start, r.end), r.token);
});

test('ignores malformed tokens', () => {
  for (const bad of ['[[fr:bogus:x]]', '[fr:node:n_1]', '[[fr:node:]]', '[[node:n_1]]', '[[fr:node:n 1]]']) {
    assert.deepEqual(refs.parseRefs(bad), [], bad);
  }
});

test('formatRef round-trips and sanitizes labels', () => {
  const token = refs.formatRef('node', 'n_1', 'g_abcdef', 'a ] b\nc');
  assert.equal(token, '[[fr:node:n_1@g_abcdef|a ) b c]]');
  const back = refs.parseRefs(token)[0];
  assert.deepEqual([back.type, back.id, back.graphVersion], ['node', 'n_1', 'g_abcdef']);
  assert.throws(() => refs.formatRef('thing', 'x'));
});

test('firstRef accepts a bare reference typed by hand', () => {
  assert.equal(refs.firstRef('node:n_1a2b@g_abcdef12').token, '[[fr:node:n_1a2b@g_abcdef12]]');
  assert.equal(refs.firstRef('  fr:run:r_1 ').token, '[[fr:run:r_1]]');
  assert.equal(refs.firstRef('nothing here'), null);
  assert.equal(refs.firstRef('x [[fr:run:r_2]] y').id, 'r_2');
});

test('grammar matches the Python implementation', () => {
  const py = fs.readFileSync(path.join(__dirname, '..', '..', 'python', 'flowreview', 'context.py'), 'utf8');
  // the two regexes are written in different dialects; compare their distinguishing pieces
  for (const piece of ['node|edge|graph|run|obs|review|exp', '[A-Za-z0-9_\\-./]+?', 'g_[0-9a-f]{6,64}', '{0,200}']) {
    assert.ok(py.includes(piece), 'python REF_RE lacks ' + piece);
    assert.ok(refs.REF_SOURCE.replace(/\\\\/g, '\\').includes(piece), 'js REF_SOURCE lacks ' + piece);
  }
});
