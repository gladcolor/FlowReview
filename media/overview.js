// The project overview page: where the software starts, what it takes in,
// what it produces, what changes its behaviour, what it is made of. The data
// is the `overview` command's (a static scan); this file only shows it and
// sends the reader's clicks back to the extension host.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  const t = (s, v) => FR.t(s, v);
  const vscode = typeof acquireVsCodeApi === 'function' ? acquireVsCodeApi() : { postMessage() {}, setState() {}, getState() { return null; } };
  const post = (m) => vscode.postMessage(m);
  const state = { data: null, settings: {}, busy: false, error: null, drafts: {}, open: {} };
  const errors = [];
  window.addEventListener('error', (e) => errors.push(String(e.message || e.error || 'error')));

  function h(tag, props) {
    const el = document.createElement(tag);
    if (props) {
      for (const k of Object.keys(props)) {
        const v = props[k];
        if (v === null || v === undefined || v === false) continue;
        if (k === 'class') el.className = v;
        else if (k === 'text') el.textContent = v;
        else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), v);
        else el.setAttribute(k, v === true ? '' : v);
      }
    }
    for (let i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }

  function add(el, kid) {
    if (kid === null || kid === undefined || kid === false) return el;
    if (Array.isArray(kid)) kid.forEach((k) => add(el, k));
    else el.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
    return el;
  }

  const num = (n) => Number(n || 0).toLocaleString('en-US');

  function where(w) {
    return h('button', { class: 'link ov-where', type: 'button', title: t('Open in editor'), text: w.file + ':' + w.line, onclick: (e) => { e.stopPropagation(); post({ type: 'openSource', file: w.file, line: w.line }); } });
  }

  function wheres(list) {
    const out = h('span', { class: 'ov-wheres' });
    (list || []).slice(0, 2).forEach((w) => add(out, where(w)));
    if ((list || []).length > 2) add(out, h('span', { class: 'muted', text: '+' + (list.length - 2) }));
    return out;
  }

  /** What a person or an assistant said about a section, kept apart from what was found. */
  function notes(section, subject, quiet) {
    const mine = ((state.data && state.data.notes) || []).filter((n) => n.section === section && (n.subject || '') === (subject || ''));
    if (quiet && !mine.length) return null;
    const box = h('div', { class: 'ov-notes' });
    for (const n of mine) {
      const ai = String(n.author).indexOf('ai:') === 0;
      add(box, h('div', { class: 'ov-note' + (ai ? ' ai' : ' human'), 'data-note': n.id },
        h('span', { class: 'mark ' + (ai ? 'ai' : 'note'), title: ai ? t('AI inference') : t('Written by a person') }),
        h('div', { class: 'ov-note-body' },
          h('p', { text: n.content }),
          h('span', { class: 'muted ov-note-by', text: (ai ? t('inferred by {who}', { who: n.author }) : String(n.author).replace(/^human:/, '')) + ', ' + String(n.createdAt || '').slice(0, 10) })),
        h('button', { class: 'ov-x', type: 'button', title: t('Remove this note'), 'aria-label': t('Remove this note'), text: '×', onclick: () => post({ type: 'unnote', id: n.id }) })));
    }
    const key = section + '|' + (subject || '');
    if (state.open[key]) {
      const input = h('textarea', { class: 'in', rows: '2', placeholder: t('Your note on this'), 'aria-label': t('Your note on this') });
      input.value = state.drafts[key] || '';
      input.addEventListener('input', () => { state.drafts[key] = input.value; });
      const save = () => {
        if (!input.value.trim()) return;
        post({ type: 'note', section, subject: subject || '', content: input.value.trim() });
        delete state.drafts[key];
        state.open[key] = false;
      };
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) save(); });
      add(box, h('div', { class: 'ov-add' }, input, h('button', { class: 'btn primary', type: 'button', text: t('Save note'), title: 'Ctrl+Enter', onclick: save })));
      setTimeout(() => input.focus(), 0);
    } else if (!quiet) {
      add(box, h('button', { class: 'link ov-addlink', type: 'button', text: t('Add a note'), onclick: () => { state.open[key] = true; render(); } }));
    }
    return box;
  }

  /** Why a function is taken as an entry, in the reader's language. */
  function reason(w) {
    if (w.kind === 'run') return t('called when {f} is run', { f: w.arg });
    if (w.kind === 'command') return t('installed as the command {c}', { c: w.arg });
    if (w.kind === 'decorated') return t('registered by @{d}', { d: w.arg });
    return t(w.text);
  }

  function signature(e) {
    const sig = h('span', { class: 'ov-sig' });
    add(sig, h('span', { class: 'ov-name', text: e.qualname || e.file }));
    if (e.kind !== 'function') return sig;
    add(sig, '(');
    const args = e.signature || [];
    args.slice(0, 6).forEach((a, i) => {
      if (i) add(sig, ', ');
      add(sig, h('span', { class: 'ov-arg', text: a.name }));
      if (a.default !== undefined) add(sig, h('span', { class: 'ov-default', text: '=' + a.default }));
    });
    if (args.length > 6) add(sig, ', …');
    add(sig, ')');
    return sig;
  }

  function entryCard(e, main) {
    const open = () => post({ type: 'openEntry', entry: e.entry });
    const an = e.analysis && e.analysis.ok ? e.analysis : null;
    const facts = h('div', { class: 'ov-facts' });
    if (an) {
      add(facts, h('span', { text: t('{f} functions, {s} steps', { f: num(an.functions), s: num(an.steps) }) }));
      if (an.returns && an.returns.length) add(facts, h('span', { class: 'ov-ret', title: an.returns.join('\n'), text: '→ ' + an.returns[0].replace(/^return\s*/, '') + (an.returns.length > 1 ? ' +' + (an.returns.length - 1) : '') }));
      if (an.unknownCalls) add(facts, h('span', { class: 'ov-unk', text: t('{n} call(s) decided at run time', { n: an.unknownCalls }) }));
    } else {
      add(facts, h('span', { text: t('reaches about {f} functions', { f: num(e.reach.functions) }) }));
    }
    return h('li', { class: 'ov-entry' + (main ? '' : ' minor'), 'data-entry': e.entry },
      h('div', { class: 'ov-card', role: 'button', tabindex: '0', title: t('Open its flow'), onclick: open, onkeydown: (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); open(); } } },
        h('div', { class: 'ov-top' }, signature(e), where(e)),
        e.doc ? h('div', { class: 'ov-doc', text: e.doc }) : null,
        h('div', { class: 'ov-why', text: (e.why || []).map(reason).join('; ') }),
        h('div', { class: 'ov-bottom' }, facts, h('span', { class: 'btn ov-go' + (main ? ' primary' : ''), text: t(e.analyzed ? 'Open flow' : 'Show flow') }))),
      main ? notes('entries', e.entry, true) : null);
  }

  const SHORT = 5; // rows of a list shown at first

  function rows(items, make, key) {
    const list = h('ul', { class: 'ov-rows' });
    const all = !key || state.open['rows|' + key] || items.length <= SHORT + 1;
    (all ? items : items.slice(0, SHORT)).forEach((it) => add(list, make(it)));
    if (all && items.length <= SHORT + 1) return list;
    return [list, h('button', { class: 'link ov-all', type: 'button', text: all ? t('Show fewer') : t('Show all {n}', { n: items.length }), onclick: () => { state.open['rows|' + key] = !all; render(); } })];
  }

  function group(title, count, body, emptyText) {
    return h('div', { class: 'ov-group' },
      h('h3', null, title, count ? h('span', { class: 'count', text: String(count) }) : null),
      count ? body : h('p', { class: 'muted', text: emptyText }));
  }

  function ioRow(r) {
    return h('li', null, h('code', { class: 'ov-api', text: r.api }), h('span', { class: 'ov-target', title: r.target, text: r.target || '' }),
      r.certainty && r.certainty !== 'static' ? h('span', { class: 'muted', text: t(r.certainty) }) : null, wheres(r.where));
  }

  function envRow(r) {
    const name = String(r.name).replace(/^env:/, '');
    return h('li', null, h('code', { class: 'ov-api', text: name }),
      h('span', { class: 'ov-target', text: r.default === null || r.default === undefined ? t('no default') : t('default') + ' ' + JSON.stringify(r.default) }),
      r.note ? h('span', { class: 'ov-warn', text: r.note }) : null, wheres(r.where));
  }

  function section(id, title, hint, body) {
    return h('section', { class: 'ov-sec', id: 'ov-' + id }, h('h2', { text: title }), hint ? h('p', { class: 'ov-hint', text: hint }) : null, body, notes(id));
  }

  function render() {
    const app = document.getElementById('app');
    const d = state.data;
    app.innerHTML = '';
    if (!d) {
      add(app, h('div', { class: 'ov-wrap' }, h('p', { class: 'ov-wait', text: state.error || t('Reading the project…') })));
      return;
    }
    const wrap = h('div', { class: 'ov-wrap' + (state.busy ? ' busy' : '') });
    const p = d.project;

    // what it is
    const head = h('header', { class: 'ov-head' });
    add(head, h('h1', { text: p.name }));
    add(head, h('p', { class: 'ov-count', text: t('{a} Python files, {b} functions, {c} lines', { a: num(p.files), b: num(p.functions), c: num(p.lines) }) + (p.truncated ? ' (' + t('only the first files were read') + ')' : '') }));
    if (p.away) add(head, h('p', { class: 'ov-count', text: t('{a} more Python files were not read: their contents are only in the cloud, and reading a project does not fetch them', { a: num(p.away) }) }));
    if (d.about) add(head, h('p', { class: 'ov-about' }, d.about.text, ' ', h('span', { class: 'muted', text: '(' + t('from') + ' ' + d.about.source + ')' })));
    add(head, notes('about'));
    add(head, h('div', { class: 'ov-actions' },
      h('button', { class: 'btn primary', type: 'button', text: t('Open as one graph'), title: t('The whole project on the canvas: its entries, each opening into its stages and steps'), onclick: () => post({ type: 'openProject' }) }),
      h('button', { class: 'btn quiet', type: 'button', text: t('Scan again'), onclick: () => post({ type: 'rescan' }) }),
      h('button', { class: 'btn quiet', type: 'button', text: t('Ask an assistant to describe it') + '…', title: t('Starts Claude Code or Codex in a terminal, after asking you. What it writes appears here, marked as its inference.'), onclick: () => post({ type: 'assistant', task: 'describe' }) }),
      h('span', { class: 'busy' + (state.busy ? ' on' : ''), text: state.busy ? t('working') + '…' : '' })));
    if (state.error) add(head, h('p', { class: 'ov-error', text: state.error }));
    const jump = (id, label, n) => h('a', { class: 'ov-jump', href: '#ov-' + id }, label, h('span', { class: 'count', text: String(n) }));
    add(head, h('nav', { class: 'ov-nav', 'aria-label': t('On this page') },
      jump('entries', t('Entries'), (d.entries || []).length + (d.moreEntries || 0)),
      jump('inputs', t('Takes in'), d.inputs.arguments.length + d.inputs.files.length),
      jump('outputs', t('Produces'), d.outputs.files.length),
      jump('behavior', t('Behaviour'), d.behavior.env.length + d.behavior.unknown.length),
      jump('parts', t('Parts'), (d.parts || []).length)));
    add(wrap, head);

    // where it starts
    const entries = d.entries || [];
    const isMinor = (e, i) => i > 0 && !(e.why || []).some((w) => w.kind !== 'root') && e.reach.functions <= 3;
    const main = entries.filter((e, i) => !isMinor(e, i));
    const minor = entries.filter((e, i) => isMinor(e, i));
    const list = h('ol', { class: 'ov-entries' });
    main.forEach((e) => add(list, entryCard(e, true)));
    const startBody = [list];
    if (minor.length || d.moreEntries) {
      const more = h('details', { class: 'ov-more' }, h('summary', { text: t('{n} more functions that nothing else in the project calls', { n: minor.length + (d.moreEntries || 0) }) }),
        h('p', { class: 'ov-hint', text: t('Small helpers, parts of an interface for other code, or code that is no longer used.') }));
      const small = h('ol', { class: 'ov-entries small' });
      minor.forEach((e) => add(small, entryCard(e, false)));
      add(more, small);
      startBody.push(more);
    }
    // what is being changed: the requests made on the graph that are still open, wherever they are
    const asked = state.requests || [];
    if (asked.length) {
      const words = { asked: 'asked', handed: 'with an assistant', reported: 'reported done, step unchanged', nearby: 'changed nearby', changed: 'changed, not yet verified', observed: 'changed and observed', lost: 'step not found' };
      const list = h('ul', { class: 'ov-work' });
      for (const r of asked) {
        const where = r.target.type === 'node' ? r.target.label || r.target.id : t('the whole flow');
        add(list, h('li', null, h('button', { class: 'ov-ask', type: 'button', title: t('Open its flow at this step'), onclick: () => post({ type: 'openRequest', entry: r.entry, node: r.target.type === 'node' ? r.target.id : null }) },
          h('span', { class: 'tag rq-state rq-' + r.state, text: r.state === 'handed' && r.handoff ? t('with {who}', { who: r.handoff.to }) : t(words[r.state] || r.state) }),
          h('span', { class: 'ov-ask-text', text: r.content.split('\n')[0] }),
          h('span', { class: 'ov-ask-where' }, h('code', { text: where }), ' ', t('in') + ' ' + r.entry))));
      }
      add(wrap, h('section', { class: 'ov-sec', id: 'ov-work' }, h('h2', { text: t('What is being changed') }),
        h('p', { class: 'ov-hint', text: t('Changes asked for on the graph, and how far each has got. Nobody edits code here: an assistant is handed a request, and the graph shows what became of it.') }), list));
    }

    add(wrap, section('entries', t('Where it starts'), t('Functions that the project itself never calls, and what its scripts run. Click one to see its flow.'), entries.length ? startBody : h('p', { class: 'muted', text: t('No function was found.') })));

    // what it takes in
    const first = main[0];
    const args = first && first.kind === 'function' ? (first.signature || []) : [];
    add(wrap, section('inputs', t('What it takes in'), null, [
      args.length ? group(t('Arguments of {f}', { f: first.qualname }), args.length, rows(args, (a) => h('li', null, h('code', { class: 'ov-api', text: a.name }), h('span', { class: 'ov-target', text: a.default !== undefined ? t('default') + ' ' + a.default : t('required') })), 'args'), '') : null,
      group(t('Command-line options'), d.inputs.arguments.length, rows(d.inputs.arguments, (a) => h('li', null, h('code', { class: 'ov-api', text: a.name }), h('span', { class: 'ov-target', title: a.help || '', text: (a.help || '') + (a.default !== undefined && a.default !== null ? ' (' + t('default') + ' ' + a.default + ')' : '') }), wheres([a])), 'cli'), t('None declared with argparse or click.')),
      group(t('Files it reads'), d.inputs.files.length, rows(d.inputs.files, ioRow, 'reads'), t('No file is read in the flows that were analyzed.')),
    ]));

    // what it produces
    const returning = main.filter((e) => e.analysis && e.analysis.ok && e.analysis.returns.length);
    add(wrap, section('outputs', t('What it produces'), null, [
      group(t('Returned to the caller'), returning.length, rows(returning, (e) => h('li', null, h('code', { class: 'ov-api', text: e.qualname || e.file }), h('span', { class: 'ov-target', title: e.analysis.returns.join('\n'), text: e.analysis.returns.map((r) => r.replace(/^return\s*/, '')).join(' | ') }))), t('The analyzed entries return nothing.')),
      group(t('Files it writes'), d.outputs.files.length, rows(d.outputs.files, ioRow, 'writes'), t('No file is written in the flows that were analyzed.')),
    ]));

    // what changes its behaviour
    const defaults = args.filter((a) => a.default !== undefined);
    add(wrap, section('behavior', t('What changes its behaviour'), null, [
      group(t('Environment variables'), d.behavior.env.length, rows(d.behavior.env, envRow, 'env'), t('None is read in the flows that were analyzed.')),
      defaults.length ? group(t('Defaults of {f}', { f: first.qualname }), defaults.length, h('p', { class: 'ov-defaults' }, defaults.map((a) => h('code', { text: a.name + '=' + a.default }))), '') : null,
      group(t('Calls decided at run time'), d.behavior.unknown.length, rows(d.behavior.unknown, (u) => h('li', null, h('code', { class: 'ov-api', text: u.expr }), h('span', { class: 'ov-target', title: u.note, text: u.note }), wheres([u])), 'unknown'), t('Every call could be followed.')),
      group(t('Libraries it relies on'), d.behavior.libraries.length, h('p', { class: 'ov-defaults' }, d.behavior.libraries.map((l) => h('code', { title: t('imported in {n} file(s)', { n: l.files }), text: l.name }))), t('Only the standard library.')),
    ]));

    // what it is made of
    const parts = h('table', { class: 'ov-parts' });
    const allParts = state.open['rows|parts'] || (d.parts || []).length <= 9;
    (allParts ? d.parts || [] : d.parts.slice(0, 8)).forEach((part) => add(parts, h('tr', null,
      h('td', null, h('button', { class: 'link', type: 'button', text: part.file, onclick: () => post({ type: 'openSource', file: part.file, line: 1 }) })),
      h('td', { class: 'n', text: num(part.lines) }), h('td', { class: 'n', text: num(part.functions) }),
      h('td', { class: 'ov-partdoc', title: part.doc || '', text: part.doc || '' }))));
    add(wrap, section('parts', t('What it is made of'), t('Files, with their lines, their functions and what each says it is.'), [parts,
      (d.parts || []).length > 9 ? h('button', { class: 'link ov-all', type: 'button', text: allParts ? t('Show fewer') : t('Show all {n}', { n: d.parts.length }), onclick: () => { state.open['rows|parts'] = !allParts; render(); } }) : null]));

    // how this was found, and where the records are
    const foot = h('footer', { class: 'ov-foot' });
    add(foot, h('p', { text: t('Found by reading the source; nothing was run. A function counts as an entry when no other function of the project uses its name. What is read, written and returned comes from analyzing the first entries in full.') }));
    if (state.settings.store) {
      add(foot, h('p', null, t('Records are kept in') + ' ', h('code', { text: state.settings.store }), state.settings.storeInside ? [' ', t('(inside the project folder).'), ' ', h('button', { class: 'link', type: 'button', text: t('Keep them somewhere else'), onclick: () => post({ type: 'storeSetting' }) })] : null));
    }
    add(wrap, foot);
    add(app, wrap);
  }

  window.addEventListener('message', (event) => {
    const msg = event.data;
    if (!msg || !msg.type) return;
    if (msg.type === 'overview') {
      state.requests = msg.requests || [];
      state.data = msg.data;
      state.settings = msg.settings || {};
      state.error = null;
      FR.setLanguage(state.settings.language || 'en');
      render();
    } else if (msg.type === 'busy') {
      state.busy = !!msg.on;
      const wrap = document.querySelector('.ov-wrap');
      if (wrap) wrap.classList.toggle('busy', state.busy);
      const el = document.querySelector('.ov-actions .busy');
      if (el) {
        el.className = 'busy' + (state.busy ? ' on' : '');
        el.textContent = state.busy ? t('working') + '…' : '';
      }
    } else if (msg.type === 'error') {
      state.error = msg.message;
      render();
    } else if (msg.type === 'probe') {
      const q = (s) => document.querySelectorAll(s).length;
      post({
        type: 'probeResult', entries: q('.ov-entries:not(.small) > .ov-entry'), minor: q('.ov-entries.small > .ov-entry'), sections: q('.ov-sec'),
        groups: q('.ov-group'), rows: q('.ov-rows > li'), parts: q('.ov-parts tr'), notes: q('.ov-note'), aiNotes: q('.ov-note.ai'),
        title: (document.querySelector('.ov-head h1') || {}).textContent || '', firstEntry: (document.querySelector('.ov-entry .ov-name') || {}).textContent || '',
        styled: !!document.querySelector('.ov-card') && getComputedStyle(document.querySelector('.ov-card')).cursor === 'pointer',
        language: FR.language(), errors: errors.slice(0, 5),
      });
    }
  });

  FR.overview = { state, render };
  render();
  post({ type: 'ready' });
})(typeof window !== 'undefined' ? window : globalThis);
