'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const page = require('./page_stub').open();
const FR = globalThis.FR;
const load = Module._load;
Module._load = function (name, ...args) {
  return name === 'vscode' ? {} : load.call(this, name, ...args);
};
const assistant = require('../../src/assistant');
Module._load = load;

test('checks and rules distinguish a miss from no evidence in both languages', () => {
  for (const words of [FR.checkWords, FR.ruleWords]) {
    assert.match(words.unproven || '', /does not show whether/);
    FR.setLanguage('zh');
    assert.match(FR.t(words.unproven), /是否/);
    FR.setLanguage('en');
  }
});

test('a request and its plan explain uncertain entry', () => {
  const demo = require('../../tools/preview-data/demo-plan.json');
  const st = Object.values(demo.bundle.requests).find(s => s.plan);
  st.unprovenIn = ['r'];
  st.plan.items.find(i => i.kind === 'after').state = 'unproven';
  for (const lang of ['en', 'zh']) {
    page.show(demo.bundle, lang);
    page.actions.select(demo.ids.median, { key: null });
    page.actions.setTab('step');
    const text = page.insp().textContent;
    assert.match(text, lang === 'en' ? /does not show whether/ : /是否/);
    assert.doesNotMatch(text, /unproven/);
  }
});

test('the assistant knows what exit 5 means even with no scenarios', () => {
  const text = assistant.taskText('change', { root: 'p', store: 's', entry: 'e', request: 'q',
    base: 'query', record: 'record', author: 'ai:test', rules: [{ id: 'rl_a' }],
    plans: { q: { checks: ['ck_a'] } } });
  assert.match(text, /exit 5.*source changed/i);
  assert.doesNotMatch(text, /--cwd/);
});
