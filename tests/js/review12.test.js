'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const page = require('./page_stub').openCheck();
const data = require('../../tools/preview-data/check-demo.json').result;
const show = (asked, said) => page.send({ type: 'check', data, asked, said });
const boxes = () => page.document.querySelectorAll('.ck-report');
const press = (label) => page.document.querySelectorAll('button').find((b) => b.textContent === label).click();
const type = (box, text) => { box.value = text; box.dispatchEvent({ type: 'input' }); };
show('', '');
press('Check it against what was asked for');
press('Check what was said about it');

test('an older reply arriving after send cannot replace either paper', () => {
  const task = '不要改 </textarea><script>hello()</script>';
  const report = '<b>Done</b>';
  page.posted.length = 0;
  type(boxes()[0], task);
  type(boxes()[1], report);
  press('Check it');
  show('', '');  // a reply already on its way from the host
  assert.deepEqual(page.posted, [{ type: 'asked', text: task }]);
  assert.deepEqual(boxes().map((b) => b.value), [task, report]);
  boxes()[1].dispatchEvent({ type: 'keydown', key: 'Enter', metaKey: true, preventDefault() {} });
  type(boxes()[0], '');
  show(task, '');
  assert.deepEqual(boxes().map((b) => b.value), ['', report]);
  show(task, report);
  assert.deepEqual(page.posted[1], { type: 'said', text: report });
  assert.deepEqual(boxes().map((b) => b.value), ['', report]);
  assert.equal(page.document.querySelector('script'), null);
});

test('a refresh preserves the selection in the other paper', () => {
  const box = boxes()[1];
  type(box, '修改了这里');
  box.focus();
  box.setSelectionRange(1, 4);
  show('Task', 'Done');
  assert.equal(boxes()[1].selectionStart, 1);
  assert.equal(boxes()[1].selectionEnd, 4);
});

test('Ctrl+Enter while choosing a Chinese character does not submit a draft', () => {
  page.posted.length = 0;
  const enter = { type: 'keydown', key: 'Enter', ctrlKey: true, isComposing: true, preventDefault() {} };
  boxes()[0].dispatchEvent(enter);
  assert.deepEqual(page.posted, []);
  let prevented = false;
  boxes()[0].dispatchEvent({ ...enter, isComposing: false, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(page.posted.length, 1);
});
