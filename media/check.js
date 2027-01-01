// The page of the quick check: the verdict, what speaks against the change,
// what is worth a look, what could not be told, and what changed. The data is
// the `check-change` command's; this file only shows it and sends the reader's
// clicks back to the extension host.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  const t = (s, v) => FR.t(s, v);
  const vscode = typeof acquireVsCodeApi === 'function' ? acquireVsCodeApi() : { postMessage() {}, setState() {}, getState() { return null; } };
  const post = (m) => vscode.postMessage(m);
  const state = { data: null, compared: {}, settings: {}, busy: false, error: null, asked: '', said: '', drafts: {}, against: [], open: {}, flows: {}, meant: [], repeat: false, canRepeat: true, at: null };
  const errors = [];
  window.addEventListener('error', (e) => errors.push(String(e.message || e.error || 'error')));

  const VERDICT = { fails: ['Does not hold', '✕'], unknown: ['Cannot tell', '?'], holds: ['Holds', '✓'] };
  const LEVELS = [
    ['wrong', 'Wrong', 'This must fail when it is reached, fails already, or is not so.'],
    ['look', 'Look at', 'Allowed, and often meant. These are the places where a change goes wrong without a word.'],
    ['unseen', 'Not seen', 'Reading cannot tell. A run, or a person, has to show it.'],
  ];
  const KEPT = {
    pass: 'holds', holds: 'holds', fail: 'fails', failed: 'fails', stale: 'last run on earlier code', 'not-run': 'not run yet',
    'not-comparable': 'cannot be compared', unproven: 'not proven', 'other-files': 'run with other files', waived: 'run with an input waived',
    'not-reached': 'a step was not reached', 'not-known': 'not known',
  };
  const CHANGE = { added: 'new', removed: 'gone', changed: 'changed', moved: 'moved', renames: 'follows a rename', text: 'words only', imports: 'imports only' };

  const { h, add } = FR.dom;

  const nameOf = (k) => String(k || '').split('::')[1] || '';
  const live = () => !state.data || !state.data.until || !state.data.until.commit;

  /** What the check found, in the language of the page where the check has it. */
  const told = (f) => (FR.language() === 'zh' && f.shown) || f.text;

  /** A sentence of the check: what it puts in backticks is code. */
  function words(text) {
    return String(text).split('`').map((part, i, all) => (i % 2 && i < all.length - 1 ? h('code', { text: part }) : part));
  }

  function where(file, line, cell) {
    const label = file + (line ? ':' + line : '');
    // a commit looked at by itself is not what the folder holds: its places are named, not opened
    const gone = state.data && state.data.files.some((f) => f.path === file && f.status === 'removed');
    return live() && !gone ? h('button', { class: 'link ck-where', type: 'button', title: t('Open in editor'), text: label, onclick: () => post(Object.assign({ type: 'openSource', file, line: line || 1 }, cell ? { cell } : {})) })
      : h('span', { class: 'ck-where muted', text: label });
  }

  function flow(entry, label) {
    return live() ? h('button', { class: 'link', type: 'button', text: label || t('Open its flow'), onclick: () => post({ type: 'openFlow', entry }) }) : label ? h('span', { text: label }) : null;
  }

  function code(before, after) {
    const box = h('div', { class: 'ck-code' });
    if (before !== undefined && before !== null) add(box, h('code', { class: 'ck-old' }, h('span', { class: 'ck-sign', text: '−' }), before));
    if (after !== undefined && after !== null) add(box, h('code', { class: 'ck-new' }, h('span', { class: 'ck-sign', text: '+' }), after));
    return box;
  }

  /** What makes a finding the same one after the next check: its line may have moved. */
  const idOf = (f) => [f.kind, f.function || f.file || '', f.name || '', f.text].join('|');
  const meant = (f) => state.meant.includes(idOf(f));

  /** What a person can say to a finding: it is meant, or it is to be repaired. */
  function answers(f) {
    if (!live() || f.level === 'unseen') return null;
    const id = idOf(f);
    if (meant(f)) return h('span', { class: 'ck-answers' }, h('span', { class: 'muted', text: t('You said: it is meant.') }), ' ', h('button', { class: 'link', type: 'button', text: t('Take that back'), onclick: () => post({ type: 'meant', id, on: false }) }));
    return h('span', { class: 'ck-answers' },
      f.level === 'look' ? h('button', { class: 'link', type: 'button', title: t('Yours to say. It is not told again as long as it says the same, and the assistant is told to leave it.'), text: t('It is meant'), onclick: () => post({ type: 'meant', id, on: true }) }) : null,
      h('button', { class: 'link', type: 'button', title: t('Starts your assistant in a terminal with this finding, after asking.'), text: t('Have it repaired…'), onclick: () => post({ type: 'repair', id }) }));
  }

  /** A finding at the step it is about, inside a flow. */
  function note(f) {
    return h('li', { class: f.level + (meant(f) ? ' meant' : '') }, h('span', { class: 'cf-tick', 'aria-hidden': 'true', text: f.level === 'wrong' ? '✕' : '!' }), h('span', null, words(told(f)), ' ', answers(f)));
  }

  function finding(f) {
    const name = nameOf(f.function);
    const place = f.report && f.report.line ? h('span', { class: 'ck-where muted', text: t('report, line {n}', { n: f.report.line }) })
      : [f.file ? where(f.file, f.line, f.cell) : null, f.task && f.task.line ? h('span', { class: 'ck-where muted', text: t('task, line {n}', { n: f.task.line }) }) : null].filter(Boolean);
    return h('li', { class: 'ck-item ' + f.level, 'data-kind': f.kind },
      h('p', { class: 'ck-text' }, name ? [h('b', { text: name }), ' '] : null, words(told(f))),
      f.before !== undefined || f.after !== undefined ? code(f.before, f.after) : null,
      !Array.isArray(place) || place.length ? h('p', { class: 'ck-place' }, place) : null,
      h('p', { class: 'ck-say' }, f.kind === 'other-answer' && f.function ? h('button', { class: 'link', type: 'button', text: t('Show before and now'), onclick: () => {
        const el = Array.from(document.querySelectorAll('.ci-func')).find((x) => x.getAttribute('data-key') === f.function);
        if (el) el.scrollIntoView({ block: 'center' });
      } }) : null, hasFlow(f) ? h('button', { class: 'link', type: 'button', text: t('Show it in the flow'), onclick: () => showIn(f) }) : null, answers(f)));
  }

  const hasFlow = (f) => !!(state.data.flows && f.function && state.data.flows.some((x) => x.key === f.function));

  function card(key) {
    return Array.from(document.querySelectorAll('.cf-card')).find((el) => el.getAttribute('data-flow') === key);
  }

  /** Bring a function into view, and light what is asked for. */
  function reveal(key, what) {
    if (!card(key)) { state.open.flows = true; render(); }
    const el = card(key);
    if (!el) return;
    const st = state.flows[key];
    if (what && JSON.stringify(st.pick) !== JSON.stringify(what)) el.cfPick(what);
    const row = what && what.step !== undefined && el.querySelector('[data-step="' + what.step + '"]');
    (row || el).scrollIntoView({ block: row ? 'center' : 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }

  function showIn(f) {
    const flow = state.data.flows.find((x) => x.key === f.function);
    const input = f.name && flow.inputs.find((i) => i.name === f.name);
    reveal(flow.key, f.row !== undefined && f.row !== null ? { step: f.row } : input ? { from: input.id, name: input.name } : null);
  }

  // -- the same inputs, before and now --------------------------------------------------

  const UNKNOWN = {
    none: 'No test calls it', missed: 'It is called only where calls are not noted (outside of any test, or after the last one that is)', generator: 'It gives its results one by one', unknown: 'What it is given or gives back cannot be seen to its end',
    unsteady: 'It gives something else each time it is run', alone: 'The version before was never given the same',
  };

  /** What the changed functions answer to what the tests give them, on both versions. */
  function inputs(d) {
    const told = d.answers;
    if (!told) return null;
    const title = t('The same inputs, before and now');
    const press = runnable(d) ? h('div', { class: 'ov-actions' }, h('button', { class: 'btn', type: 'button', text: t('Run its tests…'), onclick: () => post({ type: 'runTests' }) })) : null;
    if (told.other) return section('inputs', title, t('When the tests were run, another version was set beside this one. Run them again to see what the same inputs give here.'), press);
    if (told.why) return section('inputs', title, null, h('p', { class: 'ov-hint' }, t('The inputs of the tests could not be given to the version before the change:') + ' ' + told.why));
    if (!told.functions.length) return null;
    const names = (rows, count) => rows.map((r, i) => [i ? ', ' : '', h('code', { text: nameOf(r.key) || r.key, title: r.key }), count ? ' (' + (r.left ? t('{n} of {m} calls', { n: r.same, m: r.same + r.left }) : r.same) + ')' : '']);
    const line = (label, rows, count) => rows.length ? h('p', { class: 'cf-files' }, h('span', { class: 'cf-label', text: label }), names(rows, count)) : null;
    const of = (state) => told.functions.filter((r) => r.state === state);
    return section('inputs', title, t('What the tests give to the changed functions was given to both versions: {n} of {m} could be compared. Another answer is no fault by itself. Whether it is meant is yours to say.', { n: told.compared, m: told.functions.length }), [
      h('div', null, more('inputs', of('differs'), 6, answered)),
      line(t('All as before'), of('same').filter((r) => !r.left), true),
      line(t('As before, where it could be compared'), of('same').filter((r) => r.left), true),
      Object.keys(UNKNOWN).map((state) => line(t(UNKNOWN[state]), of(state))),
      told.first ? h('p', { class: 'ov-hint', text: t('Only the first {n} changed functions were watched.', { n: told.first }) }) : null,
      told.cut ? h('p', { class: 'ov-hint', text: t('Noting the calls took too long and was ended early: later calls are missing.') }) : null,
    ]);
  }

  /** One function that answers otherwise: for which inputs, what it was, what it is. */
  function answered(r) {
    const value = (text) => (text === '–' ? h('span', { class: 'cf-none', text }) : h('code', { text }));
    const rest = r.differs - r.examples.length;
    return h('div', { class: 'ci-func', 'data-key': r.key },
      h('p', { class: 'ci-head' }, h('b', { text: nameOf(r.key) || r.key }), ' ',
        h('span', { text: t('{n} of {m} calls with the same input come to something else', { n: r.differs, m: r.differs + r.same }) }), ' ',
        r.left ? h('span', { class: 'muted', text: t('{n} more could not be compared.', { n: r.left }) + ' ' }) : null,
        r.reads ? h('span', { class: 'muted', text: t('It reads {name}, which is another value now.', { name: r.reads }) + ' ' }) : null,
        r.through ? h('span', { class: 'muted', text: t('It calls {names}, which answers otherwise too.', { names: r.through.map((k) => nameOf(k)).join(', ') }) + ' ' }) : null,
        where(r.file, r.line)),
      h('div', { class: 'cf-scroll' }, h('table', { class: 'cf-table ci-table' },
        h('thead', null, h('tr', null, h('th', { text: t('given') }), h('th', { text: t('what') }), h('th', { text: t('before') }), h('th', { text: t('now') }), h('th', { text: t('by the test') }))),
        h('tbody', null, r.examples.map((e) => e.differences.map((x, i) => h('tr', { class: 'other' },
          i ? null : h('th', { scope: 'rowgroup', rowspan: String(e.differences.length), class: 'ci-given' }, e.given.length ? e.given.map(([name, text]) => h('code', { text: name + ' = ' + text })) : h('span', { class: 'muted', text: t('nothing') })),
          h('td', null, x.at ? h('code', { text: x.at }) : t('the result'), x.changed ? h('span', { class: 'muted', text: ' ' + t('(what it was given, afterwards)') }) : null,
            e.more && i === e.differences.length - 1 ? h('div', { class: 'muted', text: t('and {n} more in this call', { n: e.more }) }) : null),
          h('td', null, value(x.before)), h('td', { class: 'ci-now' }, value(x.now)),
          i ? null : h('td', { rowspan: String(e.differences.length), class: 'muted', title: e.test, text: e.test.split('::').slice(1).join('.') }))))))),
      rest > 0 ? h('p', { class: 'ov-hint', text: t(rest === 1 ? 'One more call like these.' : '{n} more calls like these.', { n: rest }) }) : null);
  }

  // -- what it really gave --------------------------------------------------------------

  const clock = (at) => { const d = new Date(at); return isNaN(d) ? '' : d.toLocaleString(FR.language() === 'zh' ? 'zh-CN' : undefined, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }); };

  function results(d) {
    const ran = d.ran;
    if (!ran || !d.flows.length) return null;
    const a = ran.before;
    const b = ran.after;
    const one = b || a;
    const press = (label, primary, message, title) => live() ? h('button', { class: 'btn' + (primary ? ' primary' : ''), type: 'button', text: label, title, onclick: () => post(message) }) : null;
    const costs = t("Runs the project's code in a terminal, after asking.");
    const bar = [];
    const again = (b && b.again && b) || (a && a.again && a);
    const both = ran.beside;
    if (both) {
      bar.push(press(both.kind === 'run' ? t('Run the version before too…') : t('Run it before and after…'), true, { type: 'beside' },
        both.kind === 'run' ? t('The same call is made on this code and on the version before the change, in a copy in the temporary folder. After asking.')
          : t('Each is run on this code and on the version before the change, in a copy in the temporary folder. After asking.')));
    }
    if (again) bar.push(press(b ? t('Run it again…') : t('Run it on the code as it is now…'), !b, { type: 'rerun', run: again.runId }, costs));
    else if (d.impact.entries.length || d.flows.some((f) => f.kind === 'function')) bar.push(press(t('Record a run…'), !one && !both, { type: 'record' }, costs));
    if (live() && (state.repeat || again && state.canRepeat)) {
      bar.push(h('label', { class: 'cf-only', title: t("Off until you turn it on: it executes the project's code each time an assistant has changed it.") },
        Object.assign(h('input', { type: 'checkbox', onchange: (e) => post({ type: 'repeat', on: e.target.checked, run: again && again.runId, stamp: again && again.stamp }) }), { checked: state.repeat }), t('run it by itself after every change')));
    }
    const told = !one && both ? t('No kept run shows this code, or the code before it. Nearest to the change: {names}. Run on both versions, a test shows what the change does to the values; of several, the one that shows the most is kept.', { names: both.tests.map(nameOf).join(', ') })
      : !one ? t('No kept run shows this code, or the code before it. Record one: the call is made on this code and on the version before, and what was and what is stand here side by side.')
      : a && b && b.test ? t('The test {name}, run on the version before the change ({a}) and on this one ({b}): what it got from the project.', { name: nameOf(b.entry), a: clock(a.at), b: clock(b.at) })
      : a && b ? t('Two runs of {name} with the same call, before the change ({a}) and after it ({b}).', { name: nameOf(b.entry) || b.entry, a: clock(a.at), b: clock(b.at) })
        : b ? t('A run of {name} on this code ({b}). No matching run is shown from before the change.', { name: nameOf(b.entry) || b.entry, b: clock(b.at) })
          : t('The last run of {name} is from before the change ({a}). What the new code gives is not known yet.', { name: nameOf(a.entry) || a.entry, a: clock(a.at) });
    const body = [h('p', { class: 'ov-hint' }, told, one && one.call ? [' ', h('code', { text: one.call })] : null)];
    if (ran.own) body.push(h('p', { class: 'ov-hint' }, t(ran.own === 'added' ? 'This test came with the change: whoever wrote the change wrote it to pass. It shows what the code gives, not that this is right.'
      : 'This test was edited with the change: it may expect what the code gives now because the code gives it. It shows what the code gives, not that this is right.')));
    // a test that fails the same way on both sides says nothing of the change; its values were noted all the same
    const alike = a && b && b.test && a.error && a.error === b.error;
    if (alike) body.push(h('p', { class: 'ov-hint' }, t('The test does not pass on either version, for the same reason: {why}', { why: a.error.split(/(?<=\.)\s|\n/)[0].slice(0, 200) })));
    // the tests are today's on both sides: one that passes now and not there expects something else than the old code gave
    else if (a && b && b.test && b.status === 'ok' && a.status !== 'ok') body.push(h('p', { class: 'ov-hint' }, t('As it is written now, this test passes on this code and not on the version before the change: {why}', { why: (a.error || a.status).split('\n')[0].slice(0, 200) })));
    else for (const [run, label] of [[b, t('The run on this code failed:')], [a, t('The run from before failed:')]]) if (run && run.status !== 'ok') body.push(h('p', { class: 'cf-error' }, label + ' ' + (run.error || run.status)));
    if (ran.unsteady && ran.unsteady.length) body.push(h('p', { class: 'cf-error' }, t('It gives something else each time it is run, on the same code too ({names}). A difference here need not come from the change.', { names: ran.unsteady.map((k) => nameOf(k) || k).slice(0, 4).join(', ') })));
    if (ran.result.length && (a && b ? true : one)) body.push(gives(ran, a, b));
    if (ran.alike) body.push(h('p', { class: 'ov-hint' }, t(ran.unsteady && ran.unsteady.length ? 'But for that, nothing comes out otherwise in this call: the change keeps what the code does, or this call does not come to where it matters.' : 'Nothing comes out otherwise in this call: the change keeps what the code does, or this call does not come to where it matters.')));
    if (ran.moved.length) body.push(moved(d, ran));
    if (ran.written.length) {
      body.push(h('p', { class: 'cf-files' }, h('span', { class: 'cf-label', text: t('Files it wrote') }), ran.written.map((w, i) => [i ? ', ' : '', h('code', { text: w.path }),
        a && b ? h('span', { class: w.change ? 'cf-mark ' + w.change : 'muted', text: ' ' + t(w.change === 'changed' ? 'other contents' : w.change === 'added' ? 'new' : w.change === 'removed' ? 'not written any more' : 'as before') }) : null])));
    }
    if (bar.some(Boolean)) body.push(h('div', { class: 'ov-actions' }, bar));
    return section('gave', t('What it really gave'), null, body);
  }

  const either = (a, b) => b || a || {};

  function gives(ran, a, b) {
    const ctx = { pictures: ran.pictures };
    const two = a && b;
    const all = state.open.result || ran.result.length <= 12;
    const rows = all ? ran.result : ran.result.slice().sort((x, y) => !!y.differs - !!x.differs).slice(0, 12);
    const cell = (v) => h('td', null, v ? FR.checkflow.value(v, [0, 0], ctx) : h('span', { class: 'cf-none', text: '–' }));
    return h('div', { class: 'cf-scroll' }, h('table', { class: 'cf-table' },
      h('thead', null, h('tr', null, h('th', { text: either(a, b).test ? t('What the test got') : t('What it gives back') }), two || !b ? h('th', { text: t('before') }) : null, b ? h('th', { text: t('now') }) : null, two ? h('th', { text: t('difference') }) : null)),
      h('tbody', null, rows.map((r) => h('tr', { class: r.differs ? 'other' : null },
        h('th', { scope: 'row' }, r.name ? h('code', { text: r.name }) : t('the result')), two || !b ? cell(r.before) : null, b ? cell(r.after) : null,
        two ? h('td', null, r.by !== undefined ? bar(r.by, r.of) : r.empty ? h('span', { class: 'cf-mark empty', text: '! ' + t('no value any more') }) : r.differs ? h('span', { class: 'cf-mark', text: t(!r.before ? 'new' : !r.after ? 'gone' : 'other') }) : r.same ? h('span', { class: 'muted', text: t('the same') }) : null) : null)))),
      all && ran.result.length <= 12 ? null : h('button', { class: 'link', type: 'button', text: all ? t('Show fewer') : t('Show all {n}', { n: ran.result.length }), onclick: () => { state.open.result = !all; render(); } }));
  }

  /** A difference as a share, with a bar that leans to the side it went. */
  function bar(by, of) {
    const long = Math.min(1, Math.abs(by)) * 50;
    return h('span', { class: 'cf-by' }, h('span', { class: 'cf-lean', 'aria-hidden': 'true' }, h('span', { style: (by < 0 ? 'right:50%' : 'left:50%') + ';width:' + Math.max(1.5, long) + '%' })), of === 'mean' ? h('span', { class: 'cf-kind', text: t('mean') }) : null, FR.checkflow.share(by));
  }

  /** The functions that gave something else, in the order they ended. */
  function moved(d, ran) {
    const open = state.open.moved;
    const item = ran.moved.find((m) => m.key === open);
    return h('div', { class: 'cf-moved' }, h('p', { class: 'cf-label', text: t('These gave something else than before, in the order they ran') }),
      h('ol', null, ran.moved.map((m) => h('li', null, h('button', { class: 'cf-chip' + (m.edited ? ' changed' : ''), type: 'button', 'aria-pressed': m.key === open ? 'true' : 'false', title: m.edited ? t('edited') : t('not edited: it was given something else, or reads something that changed'),
        onclick: () => { state.open.moved = m.key === open ? null : m.key; render(); } }, h('code', { text: nameOf(m.key) || m.key }), m.edited ? h('span', { class: 'cf-tag', text: ' ' + t('edited') }) : null)))),
      item ? h('div', { class: 'cf-back' }, FR.checkflow.gave(item.gave, 'both', { pictures: ran.pictures }, true)) : null);
  }

  const comma = () => (FR.language() === 'zh' ? '，' : ', ');

  // -- what steers it ----------------------------------------------------------------------

  function parameters(d) {
    if (!d.flows) return null;
    const every = [];
    for (const f of d.flows) for (const p of f.parameters) if (!every.some((q) => p.kind === 'constant' && q.p.kind === 'constant' && q.p.name === p.name && q.p.file === p.file) && !every.some((q) => q.p.kind === 'set' && q.f.kind === 'module' && p.kind === 'constant' && p.file === q.f.file && p.name === q.p.name)) every.push({ f, p });
    if (!every.length) return null;
    // the same value given in the same way at several steps of a function is one line
    const alike = new Map();
    for (const x of every) {
      const same = JSON.stringify([x.f.key, x.p.kind, x.p.name, x.p.of || null, x.p.before, x.p.after, x.p.change, x.p.reaches]);
      if (x.p.kind === 'setting' || x.p.kind === 'argument') { if (alike.has(same)) { alike.get(same).times += 1; continue; } alike.set(same, x); }
      x.times = 1;
    }
    const told = every.filter((x) => x.times);
    const changed = told.filter((x) => x.p.change);
    const rest = told.filter((x) => !x.p.change);
    const all = state.open.parameters;
    const shown = changed.concat(all ? rest : changed.length ? [] : rest.slice(0, 6));
    const says = ({ f, p }) => {
      const here = nameOf(f.key) || f.file;
      if (p.kind === 'default') return t('default in {name}', { name: here });
      if (p.kind === 'constant') return t('set in {name}', { name: p.file });
      if (p.kind === 'setting') return t('given to {of} in {name}', { of: p.of + '()', name: here });
      if (p.kind === 'argument') return t('argument {n} of {of} in {name}', { n: p.name, of: p.of + '()', name: here });
      return t('in {name}', { name: here });
    };
    const label = (p) => p.kind === 'argument' ? p.of + '(…)' : p.kind === 'gives' ? 'return' : p.name;
    const cell = (text, is) => h('td', null, text === null || text === undefined ? h('span', { class: 'cf-none', text: '–' }) : h('code', { text }), is ? h('span', { class: 'cf-kind', text: ' = ' + is }) : null);
    const light = ({ f, p }) => reveal(f.key, p.row !== undefined ? { step: p.row } : { from: p.input, name: p.name });
    return section('steers', t('What steers it'), changed.length ? null : t('No default, constant or number in the changed functions is another one than before.'), [
      h('div', { class: 'cf-scroll' }, h('table', { class: 'cf-table' },
        h('thead', null, h('tr', null, h('th', { text: t('Parameter') }), h('th', { text: t('before') }), h('th', { text: t('now') }), h('th', { text: t('Where') }))),
        h('tbody', null, shown.map((x) => h('tr', { class: x.p.change ? 'other' : null },
          h('th', { scope: 'row' }, h('button', { class: 'link cf-param', type: 'button', title: t('Show in the flow what it has a part in'), onclick: () => light(x) }, h('code', { text: label(x.p) }))),
          cell(x.p.before, x.p.beforeIs), cell(x.p.after, x.p.afterIs),
          h('td', { class: 'muted' }, says(x), x.times > 1 ? [comma(), t('at {n} steps', { n: x.times })] : null, x.p.readers && x.p.readers.length ? [comma(), t('read by') + ' ', x.p.readers.map((r, i) => [i ? comma() : '', live() ? h('button', { class: 'link', type: 'button', text: nameOf(r.key), onclick: () => post({ type: 'openSource', file: r.key.split('::')[0], line: r.line }) }) : nameOf(r.key)])] : null,
            x.p.reaches && x.p.kind !== 'gives' ? [comma(), t('has a part in the result')] : null)))))),
      rest.length > (changed.length ? 0 : 6) ? h('button', { class: 'link cf-more', type: 'button', text: all ? t('Show fewer') : t(changed.length ? '{n} more that did not change' : 'Show all {n}', { n: rest.length }), onclick: () => { state.open.parameters = !all; render(); } }) : null,
    ]);
  }

  // -- how it works now ----------------------------------------------------------------------

  function flows(d) {
    if (!d.flows || !d.flows.length) return null;
    const limit = state.open.flows ? d.flows.length : 6;
    const act = {
      source: (file, line) => post({ type: 'openSource', file, line }), note,
      flow: live() ? (entry) => post({ type: 'openFlow', entry }) : null,
      explain: live() ? (key) => post({ type: 'explain', function: key }) : null,
    };
    // what is wrong first, then the ones with the most to see
    const weight = (f) => d.findings.filter((x) => x.function === f.key && x.level !== 'unseen').reduce((n, x) => n + (x.level === 'wrong' ? 100 : 1), 0) * 1000 + f.steps.filter((s) => s.change).length;
    const sorted = d.flows.slice().sort((x, y) => weight(y) - weight(x));
    return section('flows', t('How it works now'), t('Each changed function step by step. Press a step or a value to follow it: where it comes from, and where it goes.'), [
      sorted.slice(0, limit).map((f) => FR.checkflow.draw(f, {
        pictures: d.ran && d.ran.pictures, state: (state.flows[f.key] = state.flows[f.key] || {}), act,
        findings: d.findings.filter((x) => x.level !== 'unseen' && (x.function === f.key || (f.kind === 'module' && !x.function && x.file === f.file && x.line)) && !/^(asked|report)-/.test(x.kind)),
      })),
      d.flows.length > 6 ? h('p', null, h('button', { class: 'link', type: 'button', text: limit > 6 ? t('Show fewer') : t('Show all {n}', { n: d.flows.length }), onclick: () => { state.open.flows = limit <= 6; render(); } })) : null,
    ]);
  }

  /** Everything the page has, one press away. */
  function nav(d) {
    const has = (id, label, n) => h('a', { class: 'ov-jump', href: '#' + id, onclick: (e) => { e.preventDefault(); const el = document.getElementById(id); if (el) el.scrollIntoView({ block: 'start' }); } }, label, n ? h('span', { class: 'muted', text: String(n) }) : null);
    const count = (level) => d.findings.filter((f) => f.level === level && !meant(f)).length;
    return h('nav', { class: 'ck-nav', 'aria-label': t('On this page') },
      count('wrong') ? has('wrong', t('Wrong'), count('wrong')) : null,
      d.answers ? has('inputs', t('Same inputs'), ((d.answers || {}).functions || []).filter((r) => r.state === 'differs').length) : null,
      d.ran ? has('gave', t('Result')) : null, d.flows.some((f) => f.parameters.length) ? has('steers', t('Parameters'), d.flows.reduce((n, f) => n + f.parameters.filter((p) => p.change).length, 0)) : null,
      has('flows', t('Steps'), d.flows.length),
      count('look') ? has('look', t('Look at'), count('look')) : null, count('unseen') ? has('unseen', t('Not seen'), count('unseen')) : null);
  }

  function more(key, items, limit, draw) {
    const all = state.open[key] || items.length <= limit;
    const out = [(all ? items : items.slice(0, limit)).map(draw)];
    if (items.length > limit) {
      out.push(h('li', { class: 'ck-more' }, h('button', { class: 'link', type: 'button', text: all ? t('Show fewer') : t('Show all {n}', { n: items.length }), onclick: () => { state.open[key] = !all; render(); } })));
    }
    return out;
  }

  function section(id, title, hint, body) {
    return h('section', { class: 'ov-sec', id }, h('h2', { text: title }), hint ? h('p', { class: 'ov-hint', text: hint }) : null, body);
  }

  const MOMENT = {
    seen: 'What changed since you last said you had seen it ({what})', start: 'What changed since this window was opened ({what})',
    asked: 'What changed since your last message to the assistant ({what})',
  };

  function comparedWith() {
    const d = state.data;
    if (!live()) return t('What this commit did: {what}', { what: state.compared.until || d.until.commit.slice(0, 8) });
    if (d.since.moment) return t(MOMENT[d.since.moment] || 'The folder as it is, against {what}', { what: clock(d.since.at) });
    if (d.since.left) return t('The folder as it is, against the last commit only. What was there when you last looked ({what}) is not in the history of this branch, and what is committed already is not told', { what: clock(d.since.left.at) });
    if (d.since.ref === 'HEAD') return t('The folder as it is, against the last commit');
    return t('The folder as it is, against {what}', { what: state.compared.since || d.since.commit.slice(0, 8) });
  }

  /** What the project's own tests said, when a person had them run. */
  function tests(d) {
    const r = d.tested;
    if (!r) return null;
    const failed = r.failed + r.errors;
    const count = [t(r.passed === 1 ? '1 passed' : '{n} passed', { n: r.passed }), t(failed === 1 ? '1 failed' : '{n} failed', { n: failed })];
    if (r.skipped) count.push(t(r.skipped === 1 ? '1 skipped' : '{n} skipped', { n: r.skipped }));
    return h('p', { class: 'ck-tests' + (r.state !== 'current' ? ' old' : failed ? ' failed' : '') },
      h('span', { text: r.state === 'current' ? t('Tests run on this code:') : t('Tests, last run on earlier code:') }), ' ', h('b', { text: count.join(', ') }),
      r.own && r.state === 'current' ? h('span', { class: 'muted', text: ' ' + t('({n} of them written or edited with the change)', { n: r.own }) }) : null);
  }

  /** Whether something is open that an assistant could settle in the source. */
  const repairable = (d) => d.findings.some((f) => f.level !== 'unseen' && !meant(f));

  /** What could be run to see more: tests that reach the change, and kept items whose result is not of this code. */
  function runnable(d) {
    return live() && d.impact && (d.impact.tests.length || d.impact.kept.some((k) => k.state === 'stale' || k.state === 'not-run'));
  }

  /** The two papers a person can hold the change against: the task it was made for, and what was said about it. */
  function papers() {
    const open = (which, label) => state.open[which] ? null : h('button', { class: 'link', type: 'button', text: label, onclick: () => { state.open[which] = true; render(); const el = document.querySelector('.ck-report.' + which); if (el) el.focus(); } });
    const links = [open('asked', state.asked ? t('What was asked for') : t('Check it against what was asked for')),
      open('said', state.said ? t('What was said about it') : t('Check what was said about it'))].filter(Boolean);
    return [
      links.length ? h('p', { class: 'ck-said ck-papers' }, links,
        state.asked || state.said || links.length < 2 ? null : h('span', { class: 'muted', text: t('Paste the task, or the report of the assistant that made the change.') })) : null,
      state.open.asked ? paper('asked', t('What was asked for'), t('The task, as it was given')) : null,
      state.open.said ? paper('said', t('What was said about it'), t('The report, as it was written')) : null,
    ];
  }

  function paper(which, label, placeholder) {
    const input = h('textarea', { class: 'in ck-report ' + which, rows: '7', placeholder, 'aria-label': label });
    const draft = state.drafts[which];
    input.value = draft === undefined ? state[which] : draft;
    input.addEventListener('input', () => { state.drafts[which] = input.value; });
    // A reply to the other paper may already be on its way. Keep the local text across replies.
    const send = () => { state[which] = state.drafts[which] = input.value; post({ type: which, text: input.value }); };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.isComposing && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); }
    });
    const numbers = state.data && state.data.numbers;
    return h('div', { class: 'ck-said open' },
      h('h2', { class: 'ck-paper', text: label }),
      input,
      h('div', { class: 'ov-actions' },
        h('button', { class: 'btn primary', type: 'button', text: t('Check it'), title: 'Ctrl+Enter', onclick: send }),
        h('button', { class: 'btn quiet', type: 'button', text: t('Close'), onclick: () => { state.open[which] = false; render(); } })),
      which === 'said' && state.said ? h('p', { class: 'ck-numbers' },
        state.against.length ? [t('Its numbers are looked up in') + ' ', state.against.map((p, i) => [i ? ', ' : '', h('code', { text: p })]), '. ',
          numbers ? t('{found} found, {missing} not, {short} too short to tell.', { found: numbers.found.length, missing: numbers.missing.length, short: numbers.short.length }) + ' ' : '',
          h('button', { class: 'link', type: 'button', text: t('Look nowhere'), onclick: () => post({ type: 'dropAgainst' }) }), ' ',
        ] : numbers && numbers.run ? t('Its numbers were looked up in what the run on this code gave.') + ' '
          + t('{found} found, {missing} not, {short} too short to tell.', { found: numbers.found.length, missing: numbers.missing.length, short: numbers.short.length }) + ' '
          : t('Its numbers are not looked up yet. Name the results they come from:') + ' ',
        h('button', { class: 'link', type: 'button', text: t('add files'), onclick: () => post({ type: 'against' }) }), ' ',
        h('button', { class: 'link', type: 'button', text: t('add a folder'), onclick: () => post({ type: 'against', folders: true }) })) : null);
  }

  function changed(d) {
    const drawn = new Set((d.flows || []).map((f) => f.key));   // shown above, step by step
    const rows = d.functions.filter((f) => f.behaviour && !drawn.has(f.key));
    const quiet = d.functions.filter((f) => !f.behaviour);
    const row = (f) => {
      const id = 'f|' + f.key;
      const steps = f.steps || [];
      const few = steps.length <= 3 && rows.length <= 8; // little enough to be read at once
      const open = state.open[id] === undefined ? few : state.open[id];
      const count = steps.length || f.count || 0;
      return h('li', { class: 'ck-func' },
        h('div', { class: 'ck-row' },
          h('span', { class: 'ck-change ' + f.change, text: t(CHANGE[f.change] || f.change) }),
          h('b', { class: 'ck-name', text: nameOf(f.key) || t('outside functions') }),
          where(f.file, f.change === 'removed' ? null : f.line),
          count ? h('span', { class: 'muted', text: t(count === 1 ? '1 step' : '{n} steps', { n: count }) }) : null,
          f.from && nameOf(f.from) !== nameOf(f.key) ? h('span', { class: 'muted', text: t('was {name}', { name: nameOf(f.from) }) }) : null,
          steps.length ? h('button', { class: 'link', type: 'button', 'aria-expanded': open ? 'true' : 'false', text: open ? t('Hide the steps') : t('Show the steps'), onclick: () => { state.open[id] = !open; render(); } }) : null,
          f.kind === 'function' && f.change !== 'removed' ? flow(f.key) : null),
        f.signature ? code(nameOf(f.key) + '(' + f.signature.before + ')', nameOf(f.key) + '(' + f.signature.after + ')') : null,
        open ? steps.map((s) => code(s.before, s.after)) : null);
    };
    const others = d.files.filter((f) => !/\.py$/.test(f.path));
    if (drawn.size && !rows.length && !quiet.length && !others.length) return null;
    return section('changed', drawn.size ? t('What else changed') : t('What changed'), null, [
      drawn.size && !rows.length ? null : rows.length ? h('ul', { class: 'ck-list' }, more('changed', rows, 14, row)) : h('p', { class: 'muted', text: t('No changed Python step to show.') }),
      quiet.length ? h('p', { class: 'ck-quiet muted' }, t('Other Python edits:') + ' ', quiet.slice(0, 12).map((f, i) => [i ? ', ' : '', (nameOf(f.key) || f.file) + ' (' + (f.from && nameOf(f.from) !== nameOf(f.key) ? t('was {name}', { name: nameOf(f.from) }) : t(CHANGE[f.change] || f.change)) + ')']), quiet.length > 12 ? ' ' + t('and {n} more', { n: quiet.length - 12 }) : '') : null,
      others.length ? h('p', { class: 'ck-quiet muted' }, t('Other files, not judged:') + ' ', others.slice(0, 8).map((f) => f.path).join(', '), others.length > 8 ? ' ' + t('and {n} more', { n: others.length - 8 }) : '') : null,
    ]);
  }

  function touched(d) {
    const i = d.impact;
    const named = [].concat(...((i && i.files) || []).map((f) => f.by.map((key) => ({ key, path: f.path }))));
    if (!i || !(i.entries.length || i.tests.length || i.kept.length || named.length)) return null;
    const line = (label, items, draw) => items.length ? h('p', { class: 'ck-touch' }, h('span', { class: 'ck-label', text: label }), items.slice(0, 10).map((x, n) => [n ? ', ' : '', draw(x)]), items.length > 10 ? ' ' + t('and {n} more', { n: items.length - 10 }) : '') : null;
    return section('touched', t('What it may touch'), t('Everything that reaches a changed function or a changed file, as far as reading can follow.'), [
      line(t('Names a changed file'), named, (x) => h('span', { text: (nameOf(x.key) || x.key) + ' (' + x.path + ')', title: x.key })),
      line(t('Starts here'), i.entries, (e) => flow(e.entry, nameOf(e.entry) || e.entry)),
      line(t('Tests'), i.tests, (x) => h('span', { text: nameOf(x.key), title: x.file })),
      i.kept.map((k) => h('p', { class: 'ck-touch' }, h('span', { class: 'ck-label', text: t(k.kind === 'check' ? 'Kept check' : k.kind === 'rule' ? 'Kept rule' : 'Kept scenario') }),
        k.title + ': ' + t(KEPT[k.state] || k.state) + ' ', h('code', { text: k.run }))),
    ]);
  }

  function render() {
    const app = document.getElementById('app');
    const top = document.scrollingElement ? document.scrollingElement.scrollTop : 0;
    const typing = document.activeElement && document.activeElement.classList.contains('ck-report') ? document.activeElement : null;
    const focus = typing ? [typing.classList.contains('asked') ? 'asked' : 'said', typing.selectionStart, typing.selectionEnd, typing.selectionDirection] : null;
    app.textContent = '';
    const wrap = h('main', { class: 'ov-wrap' });
    const busy = h('span', { class: 'busy' + (state.busy ? ' on' : ''), role: 'status', text: state.busy ? t('working') + '…' : '' });
    const d = state.data;
    if (state.error) {
      const git = state.error.code === 'git-missing';
      add(wrap, h('header', { class: 'ov-head' }, h('h1', { text: git ? t('No earlier version to compare with') : t('The check could not be made') }),
        h('p', { class: git ? 'ov-about' : 'ov-about ov-error', text: git ? t('The check reads the last version from Git, and Git has none of this folder. Commit a version you trust, then let the change be made. When this folder holds several projects, open the folder of one of them instead.') : state.error.message }),
        h('div', { class: 'ov-actions' }, h('button', { class: 'btn', type: 'button', text: t('Check again'), onclick: () => post({ type: 'again' }) }),
          git ? null : h('button', { class: 'btn quiet', type: 'button', text: t('Compare with…'), onclick: () => post({ type: 'compare' }) }), busy)));
    } else if (!d) {
      add(wrap, h('p', { class: 'ov-wait', role: 'status', text: t('Comparing with the last version. Nothing is run.') }));
    } else {
      const v = VERDICT[d.verdict] || VERDICT.unknown;
      add(wrap, h('header', { class: 'ov-head ck-head ' + d.verdict },
        h('h1', null, h('span', { class: 'ck-mark', 'aria-hidden': 'true', text: v[1] }), t(v[0])),
        h('p', { class: 'ov-about' }, words(told({ text: d.summary, shown: d.summaryShown }))),
        h('p', { class: 'ov-count' }, comparedWith() + ' ', h('button', { class: 'link', type: 'button', text: t('Compare with…'), onclick: () => post({ type: 'compare' }) }), ' ',
          h('button', { class: 'link', type: 'button', text: t('Check again'), title: state.at ? t('Checked at {time}', { time: clock(state.at) }) : null, onclick: () => post({ type: 'again' }) })),
        tests(d),
        h('div', { class: 'ov-actions' },
          live() && state.repeat && (!d.ran || !d.flows.length) ? h('label', { class: 'cf-only' },
            Object.assign(h('input', { type: 'checkbox', onchange: () => post({ type: 'repeat', on: false }) }), { checked: true }),
            t('run it by itself after every change')) : null,
          live() && repairable(d) ? h('button', { class: 'btn' + (d.verdict === 'fails' ? ' primary' : ''), type: 'button', title: t('Starts your assistant in a terminal with every finding that is open, after asking.'), text: t('Have it repaired…'), onclick: () => post({ type: 'repair' }) }) : null,
          live() && d.stands && d.files.length ? h('button', { class: 'btn' + (d.verdict === 'fails' ? '' : ' primary'), type: 'button', title: t('From now on only what changes later is shown here. Nothing is committed or accepted by it.'), text: t('I have seen this'), onclick: () => post({ type: 'seen', stands: d.stands }) }) : null,
          runnable(d) ? h('button', { class: 'btn', type: 'button', title: t('Runs the project\'s code in a terminal, after asking: the tests that reach the change, which of the changed steps they execute, and what the changed functions answer to the same inputs before the change and now'), text: t('Run its tests…'), onclick: () => post({ type: 'runTests' }) }) : null,
          d.findings.length ? h('button', { class: 'btn quiet', type: 'button', title: t('The findings as text, for the assistant that made the change'), text: t('Copy for the assistant'), onclick: () => post({ type: 'copy' }) }) : null,
          busy),
        papers()));
      if (d.flows && d.flows.length) add(wrap, nav(d));
      for (const [level, title, hint] of LEVELS) {
        const items = d.findings.filter((f) => f.level === level && !meant(f));
        if (items.length) add(wrap, section(level, t(title) + ' (' + items.length + ')', t(hint), h('ul', { class: 'ck-list' }, more(level, items, 12, finding))));
        if (level === 'wrong') add(wrap, [inputs(d), results(d), parameters(d), flows(d)]);
      }
      const settled = d.findings.filter(meant);
      if (settled.length) add(wrap, section('meant', t('You said these are meant') + ' (' + settled.length + ')', null, h('ul', { class: 'ck-list' }, more('meant', settled, 3, finding))));
      if (d.files.length) add(wrap, changed(d));
      add(wrap, touched(d));
      add(wrap, h('footer', { class: 'ov-foot' }, h('p', { text: d.tested && d.tested.state === 'current'
        ? t('Found by rules, from Git, the source and the tests that were run; no model was asked. What is not listed was not found, which is not the same as being right.')
        : d.ran && (d.ran.before || d.ran.after)
          ? t('Found by rules, from Git, the source and the runs that were kept; no model was asked, and the check itself ran nothing. What is not listed was not found, which is not the same as being right.')
          : t('Found by rules, from Git and the source; no model was asked and nothing was run. What is not listed was not found, which is not the same as being right.') })));
    }
    wrap.classList.toggle('busy', state.busy);
    add(app, wrap);
    place();
    if (document.scrollingElement) document.scrollingElement.scrollTop = top;
    if (focus !== null) {
      const el = document.querySelector('.ck-report.' + focus[0]);
      if (el) { el.focus(); el.setSelectionRange(focus[1], focus[2], focus[3]); }
    }
  }

  /** The lines beside the steps are drawn where the steps came to stand. */
  function place() {
    document.querySelectorAll('.cf-card').forEach((el) => el.cfPlace && el.cfPlace());
  }
  let waiting = null;
  window.addEventListener('resize', () => { clearTimeout(waiting); waiting = setTimeout(place, 60); });
  window.addEventListener('load', place);

  window.addEventListener('message', (event) => {
    const msg = event.data;
    if (!msg || !msg.type) return;
    if (msg.type === 'check' || msg.type === 'error') {
      state.settings = msg.settings || state.settings;
      FR.setLanguage(state.settings.language || 'en');
      if (msg.type === 'error') state.data = null;
      state.error = msg.type === 'error' ? { message: msg.message, code: msg.code } : null;
      if (msg.type === 'check') {
        state.data = msg.data;
        state.asked = msg.asked || '';
        state.said = msg.said || '';
        state.against = msg.against || [];
        state.compared = msg.compared || {};
        state.meant = msg.meant || [];
        state.repeat = !!msg.repeat;
        state.canRepeat = msg.canRepeat !== false;
        state.at = Date.now();
      }
      render();
    } else if (msg.type === 'busy') {
      state.busy = !!msg.on;
      const el = document.querySelector('.busy[role=status]');
      const wrap = document.querySelector('.ov-wrap');
      if (wrap) wrap.classList.toggle('busy', state.busy);
      if (el) {
        el.className = 'busy' + (state.busy ? ' on' : '');
        el.textContent = state.busy ? t('working') + '…' : '';
      }
    } else if (msg.type === 'probe') {
      const q = (s) => document.querySelectorAll(s).length;
      post({
        type: 'probeResult', verdict: state.data && state.data.verdict, title: (document.querySelector('h1') || {}).textContent || '',
        wrong: q('.ck-item.wrong'), look: q('.ck-item.look'), unseen: q('.ck-item.unseen'), functions: q('.ck-func'), flows: q('.cf-card'), steps: q('.cf-row'), wires: q('.cf-wire'), parameters: q('#steers tbody tr'), results: q('#gave tbody tr'), sections: q('.ov-sec'),
        styled: !!document.querySelector('.ck-item') && getComputedStyle(document.querySelector('.ck-item')).listStyleType === 'none',
        language: FR.language(), errors: errors.slice(0, 5),
      });
    }
  });

  FR.check = { state, render };
  render();
  post({ type: 'ready' });
})(typeof window !== 'undefined' ? window : globalThis);
