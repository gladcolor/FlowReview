// The inspector beside the canvas: overview, the selected step, runs, review
// records and the AI bridge. It only renders state and calls actions.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  const t = (s, v) => FR.t(s, v);

  function h(tag, props) {
    const el = document.createElement(tag);
    if (props) {
      for (const key of Object.keys(props)) {
        const value = props[key];
        if (value === null || value === undefined || value === false) continue;
        if (key === 'class') el.className = value;
        else if (key === 'text') el.textContent = value;
        else if (key.slice(0, 2) === 'on') el.addEventListener(key.slice(2), value);
        else if (key === 'value') el.value = value;
        else if (key === 'checked') el.checked = !!value;
        else if (key === 'disabled') el.disabled = !!value;
        else el.setAttribute(key, value === true ? '' : value);
      }
    }
    for (let i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }

  function add(el, kid) {
    if (kid === null || kid === undefined || kid === false) return;
    if (Array.isArray(kid)) kid.forEach((k) => add(el, k));
    else if (typeof kid === 'string' || typeof kid === 'number') el.appendChild(document.createTextNode(String(kid)));
    else el.appendChild(kid);
  }

  function section(title, body, opts) {
    opts = opts || {};
    const d = h('details', { class: 'sec' + (opts.cls ? ' ' + opts.cls : '') });
    if (opts.open !== false) d.open = true;
    const sum = h('summary', null, h('span', { class: 'sec-title', text: title }));
    if (opts.count !== undefined && opts.count !== null) add(sum, h('span', { class: 'count', text: String(opts.count) }));
    add(d, sum);
    add(d, h('div', { class: 'sec-body' }, body));
    return d;
  }

  function button(label, onclick, opts) {
    opts = opts || {};
    return h('button', { class: 'btn' + (opts.primary ? ' primary' : '') + (opts.quiet ? ' quiet' : ''), onclick, title: opts.title, disabled: opts.disabled, type: 'button' }, label);
  }

  function fmtValue(s) {
    if (s === null || s === undefined) return '';
    if (typeof s !== 'object') return String(s);
    let text = s.repr !== undefined && s.repr !== null ? String(s.repr) : '<' + (s.type || 'value') + '>';
    if (text.length > 220) text = text.slice(0, 219) + '…';
    return text;
  }

  function fmtMeta(s) {
    if (!s || typeof s !== 'object') return '';
    const parts = [];
    if (s.type) parts.push(s.type);
    if (s.shape) parts.push('shape ' + s.shape.join('×'));
    else if (s.len !== undefined) parts.push('len ' + s.len);
    if (s.digest) parts.push(String(s.digest).replace(/^sha256:/, '').slice(0, 10));
    else parts.push(t('not comparable'));
    return parts.join(', ');
  }

  function fmtParam(v) {
    if (v === undefined) return '';
    const text = typeof v === 'string' ? JSON.stringify(v) : JSON.stringify(v);
    return text && text.length > 120 ? text.slice(0, 119) + '…' : text;
  }

  function who(author) {
    return String(author || '').replace(/^human:/, '').replace(/^ai:/, 'AI ');
  }

  /** The calendar date in the reader's own time zone (records store UTC). */
  function when(iso) {
    const d = new Date(iso);
    if (!iso || isNaN(d.getTime())) return String(iso || '').slice(0, 10);
    const pad = (x) => (x < 10 ? '0' : '') + x;
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  class Inspector {
    constructor(host, ctx) {
      this.host = host;
      this.ctx = ctx; // {state, actions}
      this.scroll = {};
    }

    get state() {
      return this.ctx.state;
    }

    get model() {
      return this.ctx.state.model;
    }

    get actions() {
      return this.ctx.actions;
    }

    draft(key, fallback) {
      const d = this.state.drafts;
      return Object.prototype.hasOwnProperty.call(d, key) ? d[key] : fallback === undefined ? '' : fallback;
    }

    input(key, props, fallback) {
      const multiline = props && props.rows;
      const el = h(multiline ? 'textarea' : 'input', Object.assign({ class: 'in', value: this.draft(key, fallback) }, props || {}));
      el.addEventListener('input', () => {
        this.state.drafts[key] = el.value;
      });
      return el;
    }

    nodeLink(id, label, extra) {
      const node = this.model.node(id);
      const text = label || (node ? node.label : id);
      if (!node) return h('span', { class: 'gone', text });
      return h('button', { class: 'link node-link', type: 'button', title: node.source[0].file + ':' + node.source[0].line, onclick: () => this.actions.select(id, { reveal: true }) }, text, extra || null);
    }

    render() {
      const state = this.state;
      const body = this.host.querySelector('.insp-body');
      if (body) this.scroll[this._tab] = body.scrollTop;
      this.host.innerHTML = '';
      if (!state.model) return;
      const tabs = [
        ['overview', t('Overview'), null],
        ['step', t('Step'), state.selection.length > 1 ? state.selection.length : null],
        ['runs', t('Runs'), (state.bundle.runs || []).length || null],
        ['records', t('Records'), (state.bundle.reviews || []).length || null],
        ['ask', t('Ask AI'), null],
      ];
      const bar = h('div', { class: 'tabs', role: 'tablist' });
      for (const tab of tabs) {
        add(bar, h('button', { class: 'tab' + (state.tab === tab[0] ? ' on' : ''), role: 'tab', type: 'button', 'aria-selected': state.tab === tab[0] ? 'true' : 'false', onclick: () => this.actions.setTab(tab[0]) }, tab[1], tab[2] ? h('span', { class: 'count', text: String(tab[2]) }) : null));
      }
      add(this.host, bar);
      const content = h('div', { class: 'insp-body' });
      this._tab = state.tab;
      const fn = { overview: this.overview, step: this.step, runs: this.runs, records: this.records, ask: this.ask }[state.tab] || this.overview;
      add(content, fn.call(this));
      add(this.host, content);
      content.scrollTop = this.scroll[state.tab] || 0;
    }

    // ---------------------------------------------------------------- overview
    overview() {
      const state = this.state;
      const b = state.bundle;
      const snap = b.snapshot;
      const out = [];
      const facts = h('dl', { class: 'facts' });
      const fact = (k, v) => add(facts, [h('dt', { text: k }), h('dd', null, v)]);
      fact(t('Entry'), h('code', { text: snap.entry.key }));
      fact(t('Graph version'), h('code', { text: snap.graphVersion, title: 'click to copy a reference', class: 'copyable', onclick: () => this.actions.copy('[[fr:graph:' + snap.graphVersion + ']]') }));
      fact(t('Code version'), b.codeVersionLabel);
      fact(t('Functions in this graph'), snap.stats.flows + ', ' + snap.stats.nodes + ' ' + t('steps'));
      out.push(facts);

      // baseline
      const base = b.entry.baseline;
      const baseBox = h('div', { class: 'callout' + (base ? '' : ' empty') });
      if (!base) {
        add(baseBox, h('p', { text: t('No baseline confirmed yet.') }));
        if (b.isCurrent) add(baseBox, button(t('Confirm this graph as the baseline'), () => this.actions.confirmBaseline(), { primary: true }));
      } else {
        add(baseBox, h('p', null, h('span', { class: 'mark human' }), ' ', h('code', { text: base.graphVersion }), ' ', t('Confirmed by {who} on {when}', { who: who(base.confirmedBy), when: when(base.confirmedAt) })));
        if (base.note) add(baseBox, h('p', { class: 'muted', text: base.note }));
        if (b.isBaseline) add(baseBox, h('p', { class: 'muted', text: t('This graph is the baseline.') }));
        else if (b.isCurrent) add(baseBox, h('div', { class: 'row' }, button(t('Open the baseline graph'), () => this.actions.openVersion(base.graphVersion), { quiet: true }), button(t('Make this the new baseline'), () => this.actions.confirmBaseline(), { quiet: true })));
      }
      out.push(section(t('Baseline'), baseBox));

      // changes
      const diff = this.model.diff;
      if (diff && !b.isBaseline) {
        const items = [];
        const order = { changed: 0, added: 1, 'contains-change': 3, removed: 2 };
        const ids = Object.keys(diff.nodes).filter((id) => diff.nodes[id].status !== 'contains-change');
        ids.sort((p, q) => order[diff.nodes[p].status] - order[diff.nodes[q].status] || p.localeCompare(q));
        for (const id of ids) {
          const d = diff.nodes[id];
          const brief = d.after || d.before;
          const row = h('li', { class: 'chg chg-' + d.status });
          add(row, h('span', { class: 'tag tag-' + d.status, text: t(d.status) }));
          if (d.status === 'removed') add(row, h('span', { class: 'gone', text: brief.label, title: brief.file + ':' + brief.line }));
          else add(row, this.nodeLink(id, brief.label));
          const ver = diff.verification[id];
          if (ver) {
            add(row, h('div', { class: 'ver ver-' + ver.state, text: ver.state === 'pending' ? t('Implementation changed, behavior not yet verified') : t('Implementation changed; observed in {n} run(s) of this version', { n: ver.runs.length }) }));
          }
          if (d.paramChanges) {
            for (const ch of d.paramChanges) add(row, h('div', { class: 'muted mono', text: ch.name + ': ' + fmtParam(ch.before) + ' → ' + fmtParam(ch.after) }));
          }
          items.push(row);
        }
        for (const eid of Object.keys(diff.edges)) {
          const e = diff.edges[eid];
          if (e.edge.kind !== 'data' || e.status !== 'changed') continue;
          const row = h('li', { class: 'chg' });
          add(row, [h('span', { class: 'tag tag-changed', text: t('Data flow') }), this.nodeLink(e.edge.to), h('div', { class: 'muted mono', text: t('now carries') + ' ' + (e.after || []).join(', ') + ' (' + t('used to carry') + ' ' + (e.before || []).join(', ') + ')' })]);
          items.push(row);
        }
        const body = items.length ? h('ul', { class: 'list' }, items) : h('p', { class: 'muted', text: t('No differences from the baseline.') });
        out.push(section(t('Changes since the baseline'), body, { count: items.length || null }));
      }

      // unknowns
      const unknown = (snap.diagnostics || []).filter((d) => d.code === 'dynamic-call' || d.code === 'parse-error' || d.code === 'unresolved-call');
      const ul = h('ul', { class: 'list' });
      for (const d of unknown.slice(0, 60)) {
        const li = h('li', { class: 'diag diag-' + d.level });
        add(li, h('span', { class: 'tag tag-' + (d.code === 'parse-error' ? 'removed' : 'unknown'), text: d.code === 'parse-error' ? t('Analysis failed: {m}', { m: '' }).replace(/[:：]\s*$/, '') : '?' }));
        if (d.node && this.model.node(d.node)) add(li, this.nodeLink(d.node));
        else if (d.file) add(li, h('button', { class: 'link', type: 'button', text: d.file + (d.line ? ':' + d.line : ''), onclick: () => this.actions.openSource({ file: d.file, line: d.line || 1 }) }));
        add(li, h('div', { class: 'muted', text: d.message }));
        add(ul, li);
      }
      out.push(section(t('Unknowns'), unknown.length ? ul : h('p', { class: 'muted', text: t('Nothing unresolved: every call was resolved or is an ordinary library call.') }), { count: unknown.length || null, open: unknown.length > 0 && unknown.length < 12 }));

      // stages somebody made whose steps the code no longer has: said, not silently dropped
      const lost = (snap.stages && snap.stages.detached) || [];
      if (lost.length) {
        const list = h('ul', { class: 'list' });
        for (const d of lost) add(list, h('li', null, h('strong', { text: d.title || d.id }), h('div', { class: 'muted', text: (d.author || '') + ': ' + d.reason })));
        out.push(section(t('{n} stage(s) could not be placed after the code changed', { n: lost.length }), list, { count: lost.length }));
      }

      // environment knobs
      const env = [];
      const ios = [];
      for (const n of snap.nodes) {
        for (const p of n.params || []) if (p.origin === 'env') env.push({ n, p });
        for (const io of n.io || []) ios.push({ n, io });
      }
      if (env.length) {
        const list = h('ul', { class: 'list' });
        for (const item of env) {
          add(list, h('li', null, h('code', { text: item.p.name.replace(/^env:/, '') }), ' ', h('span', { class: 'muted', text: t('default') + ' ' + fmtParam(item.p.default) }), ' ', this.nodeLink(item.n.id, item.n.source[0].file.split('/').pop() + ':' + item.n.source[0].line), item.p.note ? h('div', { class: 'warn-text', text: item.p.note }) : null));
        }
        out.push(section(t('Environment variables that change behavior'), list, { count: env.length }));
      }
      if (ios.length) {
        const list = h('ul', { class: 'list' });
        for (const item of ios.slice(0, 80)) {
          add(list, h('li', null, h('span', { class: 'tag tag-io-' + item.io.mode, text: t(item.io.mode) }), h('code', { text: String(item.io.target || item.io.api) }), ' ', this.nodeLink(item.n.id, item.n.source[0].file.split('/').pop() + ':' + item.n.source[0].line)));
        }
        out.push(section(t('Data read and written'), list, { count: ios.length, open: ios.length <= 10 }));
      }

      // attention
      const attention = (b.reviews || []).filter((r) => r.link.state !== 'attached' || r.link.targetChanged || r.status === 'open');
      if (attention.length) {
        const list = h('ul', { class: 'list' });
        for (const r of attention.slice(0, 20)) add(list, this.recordRow(r, true));
        out.push(section(t('Needs attention'), list, { count: attention.length }));
      }

      // functions
      const flows = h('ul', { class: 'list flows' });
      for (const f of snap.flows) {
        add(flows, h('li', null, this.nodeLink(f.root, f.name), ' ', h('span', { class: 'muted', text: f.file + ':' + f.line + ', ' + f.stats.nodes + ' ' + t('steps') }), f.mutatesParams.length ? h('span', { class: 'mut', title: t('Changes in place'), text: ' ⟲ ' + f.mutatesParams.join(', ') }) : null));
      }
      out.push(section(t('Functions in this graph'), flows, { count: snap.flows.length, open: snap.flows.length <= 10 }));
      return out;
    }

    // ------------------------------------------------------------------- open
    /** What waits inside a node: unknown calls, changes not observed, records nobody confirmed. */
    openHere(id, node) {
      const model = this.model;
      const r = model.rollup(id);
      const own = model.reviewsByNode.get(id) || [];
      const kids = (node.children || []).length || model.callFlows(node).length;
      if (!kids || !(r.total || r.confirmed)) return null;
      const list = h('ul', { class: 'list tight' });
      const row = (n, kind, text) => {
        if (!n) return;
        add(list, h('li', null, h('button', { class: 'link', type: 'button', text: t(text, { n }), title: t('Go to the first one'), onclick: () => this.actions.select(r.first[kind], { reveal: true, center: true }) })));
      };
      row(r.unknown, 'unknown', '{n} call(s) decided at run time');
      row(r.pending, 'pending', '{n} changed step(s) not yet observed');
      row(r.open, 'open', '{n} open record(s)');
      row(r.ai, 'ai', '{n} AI inference(s)');
      row(r.confirmed, 'confirmed', '{n} confirmed record(s)');
      return section(t('Inside this'), list, { count: r.total || null, open: r.total > 0 || !own.length });
    }

    // ------------------------------------------------------------------ stages
    /** Where a stage comes from. Grouping is interpretation, and says what it rests on. */
    stageBasis(node) {
      const st = node.stage || {};
      if (st.basis === 'comment-paragraph') return t('A stage: a commented paragraph of the source. Grouping is interpretation; the steps are the evidence.');
      if (st.basis === 'paragraph') return t('A stage: a paragraph of the source, set off by blank lines. Grouping is interpretation; the steps are the evidence.');
      if (st.basis === 'ai') return t('A stage proposed by {who}: an inference, until you take it over.', { who: st.author || 'ai' });
      return t('A stage grouped by {who}.', { who: String(st.author || '').replace(/^human:/, '') });
    }

    /** The selected steps as one stage: name it and group. */
    stageNew(range) {
      const key = 'stage.new';
      const name = this.input(key, { placeholder: t('Name of the stage (optional)'), 'aria-label': t('Name of the stage (optional)') });
      const go = () => {
        this.actions.stage({ op: 'add', nodes: this.state.selection.slice(), title: name.value.trim() });
        delete this.state.drafts[key];
      };
      name.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          go();
        }
      });
      return h('div', { class: 'callout stage-new' },
        h('p', null, t('Group {n} steps into one stage: from {a} to {b}', { n: range.count, a: range.first.label, b: range.last.label })),
        h('div', { class: 'stage-row' }, name, button(t('Group'), go, { primary: true })));
    }

    /** Rename a stage, say what it is for, dissolve it, or give its block back to the analyzer. */
    stageEdit(node) {
      const st = node.stage || {};
      const k = 'stage.' + node.id;
      const title = this.input(k + '.title', { 'aria-label': t('Name') }, node.label);
      const note = this.input(k + '.note', { placeholder: t('What this stage is for (optional)'), 'aria-label': t('Purpose') }, node.title || '');
      const forget = () => {
        delete this.state.drafts[k + '.title'];
        delete this.state.drafts[k + '.note'];
      };
      const save = () => {
        this.actions.stage({ op: 'rename', id: node.id, title: title.value.trim(), note: note.value.trim() });
        forget();
      };
      for (const el of [title, note]) {
        el.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            save();
          }
        });
      }
      return section(t('Stage'), h('div', { class: 'stage-edit' },
        h('label', { class: 'stage-row' }, h('span', { class: 'k', text: t('Name') }), title),
        h('label', { class: 'stage-row' }, h('span', { class: 'k', text: t('Purpose') }), note),
        h('div', { class: 'row actions' },
          button(t(st.basis === 'ai' ? 'Keep as mine' : 'Save'), save, { primary: true }),
          button(t('Ungroup'), () => {
            this.actions.stage({ op: 'remove', id: node.id });
            forget();
          }, { quiet: true, title: t('Dissolve this stage: its steps go back to the level above') }),
          st.edited ? button(t('Automatic grouping'), () => this.actions.stage({ op: 'reset', block: st.block }), { quiet: true, title: t('Forget the changes made to the stages of this block and group it by its paragraphs again') }) : null)));
    }

    // -------------------------------------------------------------------- step
    step() {
      const state = this.state;
      const model = this.model;
      const id = state.selection[state.selection.length - 1];
      const node = id ? model.node(id) : null;
      if (!node) return h('p', { class: 'empty', text: t('Select a step on the canvas to see what it does and what is known about it.') });
      const out = [];
      const src = node.source[0];
      const flow = model.flow(node.flow);
      const head = h('div', { class: 'step-head' });
      add(head, h('h2', { text: node.label }));
      add(head, h('div', { class: 'row' },
        h('button', { class: 'link', type: 'button', text: src.file + ':' + src.line + (src.endLine > src.line ? '-' + src.endLine : ''), title: t('Open in editor'), onclick: () => this.actions.openSource(node) }),
        h('span', { class: 'muted', text: node.kind + (flow ? ' in ' + flow.name : '') })));
      if (node.title) add(head, h('p', { class: 'desc' }, node.title, h('span', { class: 'basis', text: ' (' + t('from') + ' ' + (node.titleBasis || 'source') + ')' })));
      if (node.kind === 'group') add(head, h('p', { class: 'muted', text: this.stageBasis(node) }));
      // where it applies: the conditions and loops it sits in, outermost first
      const scope = [];
      for (const anc of model.ancestors(id)) {
        const a = model.node(anc);
        if (!a) continue;
        if (a.kind === 'arm') {
          const owner = model.node(a.parent);
          scope.unshift({ id: a.id, text: (owner && owner.kind !== 'loop' ? owner.label + ' → ' : '') + a.label });
        } else if (a.kind === 'loop' || a.kind === 'with' || a.kind === 'try') scope.unshift({ id: a.id, text: a.label });
      }
      if (scope.length) {
        add(head, h('p', { class: 'scope' }, h('span', { class: 'muted', text: t('Runs when') + ' ' }),
          scope.map((sc, i) => [i ? h('span', { class: 'muted', text: ' › ' }) : null, h('button', { class: 'link mono', type: 'button', text: sc.text, onclick: () => this.actions.select(sc.id, { reveal: true }) })])));
      }
      out.push(head);
      // what is still open in it, whatever its level: a step, a stage, a call and all it reaches
      const next = this.openHere(id, node);
      if (next) out.push(next);
      // several steps selected in one block: they can become one stage
      const range = model.stageRange(state.selection);
      if (range) out.push(this.stageNew(range));
      if (node.kind === 'group') out.push(this.stageEdit(node));

      // what it rests on: four kinds of basis, kept apart
      const recs = model.reviewsByNode.get(id) || [];
      const confirmed = recs.filter((r) => r.status === 'confirmed');
      const ai = recs.filter((r) => r.status !== 'confirmed' && r.author.indexOf('ai:') === 0);
      const ov = state.overlay && state.overlay.applies ? state.overlay.nodes[id] : null;
      const basis = h('div', { class: 'basis-row' });
      const cell = (cls, name, value) => add(basis, h('div', { class: 'basis-cell ' + cls }, h('span', { class: 'mark ' + cls }), h('span', { class: 'basis-name', text: name }), h('span', { class: 'basis-val', text: value })));
      cell('static', t('Source'), node.certainty === 'static' ? t('certain') : node.certainty === 'inferred' ? t('inferred') : t('unknown parts'));
      cell('observed', t('Observed'), ov ? t(ov.state === 'observed' ? (ov.status === 'failed' ? 'failed' : 'observed') : ov.state === 'not-executed' ? 'not executed in this run' : 'unobserved') : '–');
      cell('ai', t('AI inference'), ai.length ? String(ai.length) : '–');
      cell('human', t('Human-confirmed'), confirmed.length ? String(confirmed.length) : '–');
      out.push(basis);

      const actions = h('div', { class: 'row actions' });
      add(actions, button(t('Ask AI about this step'), () => this.actions.setTab('ask'), { quiet: true }));
      const calls = model.callFlows(node);
      if (calls.length) add(actions, button(t('Show callee'), () => this.actions.expandNode(id), { quiet: true }));
      if (calls.length || ((node.children || []).length && node.kind !== 'arm' && node.kind !== 'entry')) {
        add(actions, button(t('Open as its own graph'), () => this.actions.enterNode(id), { quiet: true, title: t('Show only this part, with the way back above it. Double-click its card does the same.') }));
      }
      out.push(actions);

      // change
      const diff = model.diff;
      if (diff) {
        const item = diff.nodes[id];
        if (item) {
          const box = h('div', { class: 'callout change' });
          const ver = diff.verification[id];
          add(box, h('p', null, h('span', { class: 'tag tag-' + item.status, text: t(item.status === 'contains-change' ? 'contains a change' : item.status) }), ' ', ver ? h('span', { class: 'ver ver-' + ver.state, text: ver.state === 'pending' ? t('Implementation changed, behavior not yet verified') : t('Implementation changed; observed in {n} run(s) of this version', { n: ver.runs.length }) }) : null));
          for (const ch of item.paramChanges || []) add(box, h('div', { class: 'mono', text: ch.name + ': ' + fmtParam(ch.before) + ' → ' + fmtParam(ch.after) }));
          if (item.codeBefore !== undefined) {
            add(box, [h('div', { class: 'cap', text: t('Before (baseline)') }), h('pre', { class: 'code before', text: item.codeBefore }), h('div', { class: 'cap', text: t('Now') }), h('pre', { class: 'code after', text: item.codeAfter })]);
          }
          out.push(section(t('Change against the baseline'), box));
        }
      }

      if (node.condition) out.push(section(t('Condition'), h('pre', { class: 'code', text: node.condition })));
      if (node.code) out.push(section(t('Code'), h('pre', { class: 'code', text: node.code }), { open: !(diff && diff.nodes[id] && diff.nodes[id].codeBefore !== undefined) }));

      // data in / out
      const reach = model.dataReach(id);
      const io = h('div', { class: 'flowio' });
      const vars = (label, names, cls) => {
        if (!names || !names.length) return;
        add(io, h('div', { class: 'kv' }, h('span', { class: 'k', text: label }), h('span', { class: 'v ' + (cls || '') }, names.map((n) => h('code', { text: n })))));
      };
      vars(t('Reads'), node.reads);
      vars(t('Writes'), (node.writes || []).filter((w) => (node.mutates || []).indexOf(w) < 0));
      if ((node.mutates || []).length) {
        const via = node.mutatesVia || {};
        add(io, h('div', { class: 'kv' }, h('span', { class: 'k', text: t('Changes in place') }), h('span', { class: 'v mut' }, node.mutates.map((m) => h('code', { text: m + (via[m] ? ' (' + t('inside {f}', { f: via[m] }) + ')' : '') })))));
      }
      if ((node.loopCarried || []).length) vars(t('Reads itself across iterations'), node.loopCarried);
      const edgeList = (label, map, end) => {
        if (!map.size) return;
        const ul = h('ul', { class: 'list tight' });
        for (const [other, edge] of map) add(ul, h('li', null, this.nodeLink(other), ' ', h('span', { class: 'mono muted', text: (edge.vars || []).join(', ') })));
        add(io, h('div', { class: 'kv block' }, h('span', { class: 'k ' + end, text: label }), ul));
      };
      edgeList(t('Comes from'), reach.up.near, 'up');
      edgeList(t('Goes to'), reach.down.near, 'down');
      if (io.childNodes.length) out.push(section(t('Data'), io));

      // calls
      if ((node.calls || []).length) {
        const groups = { project: [], external: [], dynamic: [], unresolved: [], method: [] };
        for (const c of node.calls) if (groups[c.resolution]) groups[c.resolution].push(c);
        const box = h('div', null);
        const callRow = (c) => {
          const li = h('li', null, h('code', { text: c.expr }));
          if (c.flow && model.flow(c.flow)) add(li, [' → ', this.nodeLink(model.flow(c.flow).root, model.flow(c.flow).name)]);
          else if (c.target) add(li, h('span', { class: 'muted', text: ' ' + c.target }));
          if (c.via === 'callback') add(li, h('div', { class: 'muted', text: t('passed as a callback to {f}', { f: c.passedTo }) }));
          else if (c.note) add(li, h('div', { class: 'muted', text: c.note }));
          if (c.candidates && c.candidates.length) add(li, h('div', { class: 'muted', text: t('possible targets') + ': ' + c.candidates.join(', ') }));
          if (c.args && Object.keys(c.args).length) add(li, h('div', { class: 'mono muted', text: Object.keys(c.args).map((k) => k + ' ← ' + c.args[k]).join('; ') }));
          return li;
        };
        const group = (label, list, cls) => {
          if (!list.length) return;
          add(box, [h('div', { class: 'cap ' + (cls || ''), text: label }), h('ul', { class: 'list tight' }, list.map(callRow))]);
        };
        group(t('Decided at run time'), groups.dynamic, 'warn-text');
        group(t('Not resolved'), groups.unresolved, 'warn-text');
        group(t('Project function'), groups.project);
        if (groups.external.length) {
          const names = Array.from(new Set(groups.external.map((c) => c.target || c.expr)));
          add(box, [h('div', { class: 'cap', text: t('Library (black box)') }), h('div', { class: 'mono muted', text: names.join(', ') })]);
        }
        const cand = groups.method.filter((c) => c.candidates);
        group(t('possible targets'), cand);
        out.push(section(t('Calls'), box, { open: groups.dynamic.length + groups.unresolved.length + groups.project.length > 0 }));
      }

      // parameters
      const params = node.params || [];
      if (params.length) {
        const table = h('table', { class: 'grid' });
        const label = { default: t('default'), constant: t('constant'), 'literal-arg': t('fixed at this call'), env: t('environment variable'), literal: t('literal in code') };
        for (const p of params) {
          const value = p.value !== undefined ? fmtParam(p.value) : p.code !== undefined ? p.code : fmtParam(p.default);
          const name = h('td', null, h('code', { text: p.name.replace(/^env:/, '') }));
          if (p.source) add(name, h('button', { class: 'link small', type: 'button', text: ' ' + p.source.file.split('/').pop() + ':' + p.source.line, onclick: () => this.actions.openSource(p.source) }));
          const tr = h('tr', null, name, h('td', { class: 'mono', text: value }), h('td', { class: 'muted', text: label[p.origin] || p.origin }));
          add(table, tr);
          if (p.note) add(table, h('tr', null, h('td', { colspan: '3', class: 'warn-text', text: p.note })));
        }
        out.push(section(t('Parameters in effect'), table, { count: params.length }));
      }

      // assumptions / guards of the flow this node opens or belongs to
      const guardFlow = model.flowOfRoot.get(id) || (calls.length === 1 ? model.flow(calls[0].flowId) : null);
      const guards = [];
      if (node.flags.indexOf('guard') >= 0) guards.push(node);
      if (guardFlow) for (const gid of guardFlow.guards) if (model.node(gid) && gid !== id) guards.push(model.node(gid));
      const assumptions = recs.filter((r) => r.kind === 'assumption');
      if (guards.length || assumptions.length) {
        const ul = h('ul', { class: 'list tight' });
        for (const g of guards) add(ul, h('li', null, this.nodeLink(g.id), g.guardExit ? h('span', { class: 'muted', text: ' → ' + g.guardExit }) : null));
        for (const r of assumptions) add(ul, h('li', null, h('span', { class: 'mark ' + (r.status === 'confirmed' ? 'human' : r.author.indexOf('ai:') === 0 ? 'ai' : 'note') }), ' ', r.content));
        out.push(section(t('Assumptions and guards'), ul, { count: guards.length + assumptions.length, open: guards.length + assumptions.length <= 8 }));
      }

      if ((node.io || []).length) {
        const ul = h('ul', { class: 'list tight' });
        for (const item of node.io) add(ul, h('li', null, h('span', { class: 'tag tag-io-' + item.mode, text: t(item.mode) }), h('code', { text: String(item.target || '') }), h('span', { class: 'muted', text: ' ' + item.api + (item.certainty !== 'static' ? ' (' + t('inferred') + ')' : '') })));
        out.push(section(t('Data read and written'), ul));
      }

      out.push(this.stepRun(id));
      out.push(this.stepRecords(id, recs));
      out.push(this.stepExperiment(id));
      return out;
    }

    stepRun(id) {
      const state = this.state;
      const box = h('div', null);
      const cmp = state.comparison;
      if (cmp) {
        const row = cmp.nodes.find((r) => r.node === id);
        if (row) {
          add(box, h('p', null, h('span', { class: 'tag tag-cmp-' + row.state, text: t({ same: 'same', different: 'different', 'only-a': 'only in A', 'only-b': 'only in B', 'not-comparable': 'not comparable' }[row.state]) }), cmp.earliestDifference && cmp.earliestDifference.node === id ? h('span', { class: 'tag tag-first', text: t('Earliest observed difference') }) : null));
          add(box, this.sideBySide(row, cmp));
        } else {
          add(box, h('p', { class: 'muted', text: t('unobserved') + ': ' + t('No observation was recorded for this step. That does not mean it did not run.') }));
        }
        return section(t('Run evidence'), box);
      }
      if (!state.overlay) {
        add(box, h('p', { class: 'muted', text: t('No run is selected. Pick one in the toolbar or the Runs tab.') }));
        return section(t('Run evidence'), box, { open: false });
      }
      if (!state.overlay.applies) {
        add(box, h('p', { class: 'muted', text: state.overlay.reason }));
        return section(t('Run evidence'), box);
      }
      const o = state.overlay.nodes[id];
      if (!o || o.state === 'unobserved') {
        add(box, h('p', null, h('span', { class: 'tag tag-unobserved', text: t('unobserved') }), ' ', t('No observation was recorded for this step. That does not mean it did not run.')));
      } else if (o.state === 'not-executed') {
        add(box, h('p', null, h('span', { class: 'tag tag-notrun', text: t('not executed in this run') }), ' ', t('The recorder traced this file and never reached this code.')));
      } else {
        add(box, h('p', null, h('span', { class: 'tag ' + (o.status === 'failed' ? 'tag-removed' : 'tag-observed'), text: t(o.status === 'failed' ? 'failed' : 'observed') }), ' ', t('executed {n} time(s)', { n: o.count }), o.durationMs !== null && o.durationMs !== undefined ? ', ' + fmtMs(o.durationMs) : ''));
        if (o.error) add(box, h('pre', { class: 'code error', text: String(o.error) }));
        add(box, this.outputs(o.outputs, t('first values')));
        if (o.lastOutputs && Object.keys(o.lastOutputs).length) add(box, this.outputs(o.lastOutputs, t('last values')));
      }
      add(box, h('p', { class: 'muted', text: '[[fr:run:' + state.overlay.runId + ']] ' + (state.overlay.label || '') }));
      return section(t('Run evidence'), box);
    }

    outputs(outs, caption) {
      const names = Object.keys(outs || {});
      if (!names.length) return null;
      const table = h('table', { class: 'grid' });
      for (const name of names) add(table, h('tr', null, h('td', null, h('code', { text: name })), h('td', { class: 'mono', text: fmtValue(outs[name]) }), h('td', { class: 'muted', text: fmtMeta(outs[name]) })));
      return [h('div', { class: 'cap', text: caption }), table];
    }

    sideBySide(row, cmp) {
      const table = h('table', { class: 'grid sbs' });
      add(table, h('tr', null, h('th', null), h('th', { text: 'A  ' + (cmp.a.label || cmp.a.runId) }), h('th', { text: 'B  ' + (cmp.b.label || cmp.b.runId) })));
      const names = new Set();
      for (const side of [row.a, row.b]) if (side) Object.keys(side.outputs || {}).forEach((n) => names.add(n));
      const differing = new Set((row.diffs || []).filter((d) => d.state === 'different').map((d) => d.name));
      for (const name of names) {
        add(table, h('tr', { class: differing.has(name) ? 'differs' : '' }, h('td', null, h('code', { text: name })), h('td', { class: 'mono', text: row.a && row.a.outputs[name] ? fmtValue(row.a.outputs[name]) : '–' }), h('td', { class: 'mono', text: row.b && row.b.outputs[name] ? fmtValue(row.b.outputs[name]) : '–' })));
      }
      for (const d of row.diffs || []) {
        if (d.name.charAt(0) !== '<' || d.name === '<return>') continue;
        add(table, h('tr', { class: 'differs' }, h('td', { class: 'muted', text: d.name.replace(/[<>]/g, '') }), h('td', { class: 'mono', text: fmtValue(d.a) }), h('td', { class: 'mono', text: fmtValue(d.b) })));
      }
      add(table, h('tr', null, h('td', { class: 'muted', text: t('executed {n} time(s)', { n: '' }).replace(/\s+$/, '') }), h('td', { class: 'mono', text: row.a ? String(row.a.count) : '–' }), h('td', { class: 'mono', text: row.b ? String(row.b.count) : '–' })));
      return table;
    }

    stepRecords(id, recs) {
      const box = h('div', null);
      if (recs.length) add(box, h('ul', { class: 'list records' }, recs.map((r) => this.recordRow(r, false))));
      const form = h('div', { class: 'form' });
      const kinds = ['decision', 'question', 'issue', 'assumption', 'conclusion', 'expectation', 'note'];
      const sel = h('select', { class: 'in' }, kinds.map((k) => h('option', { value: k, text: t(k) })));
      sel.value = this.draft('rv.kind', 'decision');
      sel.addEventListener('change', () => {
        this.state.drafts['rv.kind'] = sel.value;
      });
      const text = this.input('rv.text:' + id, { rows: 3, placeholder: t('What did you decide, notice or want to know?') });
      const check = h('input', { type: 'checkbox', checked: this.draft('rv.confirmed', true) });
      check.addEventListener('change', () => {
        this.state.drafts['rv.confirmed'] = check.checked;
      });
      add(form, [h('div', { class: 'row' }, sel, h('label', { class: 'check' }, check, ' ', t('Confirmed by me'))), text, h('div', { class: 'row' }, button(t('Save record'), () => {
        if (!text.value.trim()) return text.focus();
        this.actions.addReview({ target: 'node:' + id, kind: sel.value, content: text.value, confirmed: check.checked });
        delete this.state.drafts['rv.text:' + id];
      }, { primary: true }), button(t('Copy as a change request'), () => {
        if (!text.value.trim()) return text.focus();
        this.actions.copy(this.changeRequest(id, text.value));
      }, { quiet: true, title: t('For a coding agent: names this step, its source location and its current code. Flow Review itself never edits source.') }))]);
      add(box, [h('div', { class: 'cap', text: t('Add a record') }), form]);
      return section(t('Records on this step'), box, { count: recs.length || null });
    }

    /** A request a separate coding agent can act on; the edit itself happens outside this tool. */
    changeRequest(id, text) {
      const node = this.model.node(id);
      const src = node.source[0];
      const b = this.state.bundle;
      const base = b.entry.baseline;
      const lines = [
        'Change request from a flow review',
        '',
        'Step: [[fr:node:' + id + '@' + b.graphVersion + ']] `' + node.label + '`',
        'Where: ' + src.file + ':' + src.line + (src.endLine > src.line ? '-' + src.endLine : '') + ' (entry ' + b.entry.key + ')',
        '',
        'Requested change:',
        text.trim(),
        '',
        'Current code of this step:',
        '```python',
        node.code || '',
        '```',
      ];
      if ((node.reads || []).length) lines.push('Reads: ' + node.reads.join(', '));
      const out = (node.writes || []).concat(node.mutates || []);
      if (out.length) lines.push('Writes or changes: ' + Array.from(new Set(out)).join(', '));
      lines.push('', 'Edit the source in the normal way; leave the .flowreview folder alone.',
        'After the edit the flow is re-analyzed and the change is shown against ' + (base ? 'baseline ' + base.graphVersion : 'the previous graph') +
        ' as "implementation changed, behavior not yet verified" until a run of the new version is imported.');
      return lines.join('\n');
    }

    recordRow(r, withTarget) {
      const li = h('li', { class: 'record st-' + r.status + (r.link.state !== 'attached' ? ' loose' : '') });
      const prov = r.status === 'confirmed' ? 'human' : r.author.indexOf('ai:') === 0 ? 'ai' : 'note';
      const head = h('div', { class: 'record-head' }, h('span', { class: 'mark ' + prov }), h('span', { class: 'tag tag-kind', text: t(r.kind) }), h('span', { class: 'muted', text: who(r.author) + ', ' + when(r.createdAt) }));
      if (r.status === 'confirmed') add(head, h('span', { class: 'tag tag-confirmed', text: t('Confirmed') + (r.confirmedBy && r.confirmedBy !== r.author ? ' ' + who(r.confirmedBy) : '') }));
      else if (r.proposed) add(head, h('span', { class: 'tag tag-ai', text: t('proposed by AI, not confirmed') }));
      else if (r.status !== 'open') add(head, h('span', { class: 'tag', text: t('Closed') }));
      add(li, head);
      add(li, h('div', { class: 'record-text', text: r.content }));
      const meta = h('div', { class: 'record-meta' });
      if (withTarget && r.target.type === 'node') add(meta, [this.nodeLink(r.target.id, r.target.label || r.target.id), ' ']);
      if (r.graphVersion !== this.state.bundle.graphVersion) add(meta, h('button', { class: 'link small', type: 'button', text: t('written for {v}', { v: r.graphVersion }), onclick: () => this.actions.openVersion(r.graphVersion, { nodeId: (r.target.previousIds || [])[0] || r.target.id }) }));
      if (r.link.targetChanged) add(meta, h('div', { class: 'warn-text', text: t('The step this record was written for changed afterwards.') }));
      if (r.link.state === 'needs_relink' || r.link.state === 'orphaned') {
        add(meta, h('div', { class: 'warn-text', text: t('Waiting to be re-associated') + ': ' + (r.link.reason || '') }));
        for (const c of r.link.candidates || []) {
          add(meta, h('div', { class: 'row' }, this.nodeLink(c.id, c.label), h('span', { class: 'muted', text: c.file + ':' + c.line }), button(t('Attach to'), () => this.actions.relinkReview(r.id, c.id), { quiet: true })));
        }
        const sel = this.state.selection[this.state.selection.length - 1];
        if (sel && this.model.node(sel)) add(meta, h('div', { class: 'row' }, button(t('Attach to') + ' ' + this.model.node(sel).label, () => this.actions.relinkReview(r.id, sel), { quiet: true })));
      }
      add(li, meta);
      const acts = h('div', { class: 'row actions' });
      if (r.status !== 'confirmed') add(acts, button(t('Confirm'), () => this.actions.updateReview({ id: r.id, status: 'confirmed' }), { quiet: true }));
      if (r.status === 'open') add(acts, button(t('Mark resolved'), () => this.actions.updateReview({ id: r.id, status: 'resolved' }), { quiet: true }));
      else add(acts, button(t('Reopen'), () => this.actions.updateReview({ id: r.id, status: 'open' }), { quiet: true }));
      add(acts, button(t('Copy'), () => this.actions.copy('[[fr:review:' + r.id + ']]'), { quiet: true, title: '[[fr:review:' + r.id + ']]' }));
      add(li, acts);
      return li;
    }

    stepExperiment(id) {
      const state = this.state;
      const exps = this.model.experimentsByNode.get(id) || [];
      const runs = state.bundle.runs || [];
      const box = h('div', null);
      const runSelect = (key, current) => {
        const sel = h('select', { class: 'in' }, h('option', { value: '', text: '–' }), runs.map((r) => h('option', { value: r.runId, text: (r.label || r.runId) + (r.graphVersion ? ' (' + r.graphVersion + ')' : '') })));
        sel.value = this.draft(key, current || '');
        sel.addEventListener('change', () => {
          this.state.drafts[key] = sel.value;
        });
        return sel;
      };
      const form = (x) => {
        const p = 'x.' + (x ? x.id : 'new:' + id) + '.';
        const f = h('div', { class: 'form' });
        const title = this.input(p + 'title', { placeholder: t('Title') }, x ? x.title : '');
        const replace = this.input(p + 'replace', { rows: 2, placeholder: t('Step being replaced, and with what') }, x ? x.replace : '');
        const keep = this.input(p + 'keep', { rows: 2, placeholder: t('Inputs that must stay identical') }, x ? x.keepFixed : '');
        const crit = this.input(p + 'crit', { rows: 2, placeholder: t('How the outcome is judged') }, x ? x.criteria : '');
        const a = runSelect(p + 'a', x ? x.runA : '');
        const b = runSelect(p + 'b', x ? x.runB : '');
        add(f, [title, replace, keep, crit, h('div', { class: 'row' }, h('label', null, t('Run A'), ' ', a), h('label', null, t('Run B'), ' ', b))]);
        const row = h('div', { class: 'row' }, button(t('Save plan'), () => this.actions.saveExperiment({ id: x ? x.id : null, node: id, title: title.value, replace: replace.value, keepFixed: keep.value, criteria: crit.value, runA: a.value, runB: b.value }), { primary: !x }));
        if (x && x.runA && x.runB) add(row, button(t('Compare these runs'), () => this.actions.compare(x.runA, x.runB), { quiet: true }));
        add(f, row);
        if (x) {
          if (x.expectation) {
            add(f, h('div', { class: 'callout' }, h('p', null, h('span', { class: 'mark human' }), ' ', x.expectation.text), h('p', { class: 'muted', text: t('Confirmed by {who} on {when}', { who: who(x.expectation.confirmedBy), when: when(x.expectation.confirmedAt) }) }), button(t('Export regression check'), () => this.actions.exportRegression(x.id), { quiet: true })));
          } else {
            const exp = this.input(p + 'exp', { rows: 2, placeholder: t('Expected result, confirmed by a person') });
            const er = runSelect(p + 'er', x.runA || '');
            add(f, [exp, h('div', { class: 'row' }, er, button(t('Confirm expected result'), () => {
              if (!exp.value.trim()) return exp.focus();
              this.actions.confirmExpectation({ id: x.id, expectation: exp.value, expectedRun: er.value });
            }, { quiet: true }))]);
          }
        }
        return f;
      };
      for (const x of exps) add(box, h('div', { class: 'plan' }, h('div', { class: 'cap', text: (x.title || x.id) + '  [[fr:exp:' + x.id + ']]' }), form(x)));
      add(box, h('details', { class: 'sub-details' }, h('summary', { text: t('Comparison plan') + ' +' }), form(null)));
      return section(t('Comparison plans'), box, { count: exps.length || null, open: exps.length > 0 });
    }

    // -------------------------------------------------------------------- runs
    runs() {
      const state = this.state;
      const runs = state.bundle.runs || [];
      const out = [h('div', { class: 'row' }, button(t('Import run record…'), () => this.actions.importRun(), { primary: true }))];
      if (!runs.length) {
        out.push(h('p', { class: 'empty', text: t('No run record has been imported for this flow.') }));
        out.push(h('p', { class: 'muted', text: t('Run records come from your own runs. The optional recorder can produce them:') }));
        out.push(h('pre', { class: 'code', text: 'python flowreview_record.py --root . --entry ' + state.bundle.entry.key + ' --out runs/a.json' }));
        return out;
      }
      const mine = runs.filter((r) => r.applies);
      const other = runs.filter((r) => !r.applies && r.graphVersion && r.mine !== false);
      const loose = runs.filter((r) => !r.graphVersion);
      const row = (r) => {
        const li = h('li', { class: 'run' + (state.runId === r.runId ? ' on' : '') });
        add(li, h('div', { class: 'record-head' }, h('span', { class: 'mark observed' }), h('strong', { text: r.label || r.runId }), r.status !== 'ok' ? h('span', { class: 'tag tag-removed', text: t('failed') }) : null));
        add(li, h('div', { class: 'muted', text: [r.runId, when(r.startedAt), r.observations + ' ' + t('steps'), r.durationMs !== null && r.durationMs !== undefined ? fmtMs(r.durationMs) : null].filter(Boolean).join(', ') }));
        const acts = h('div', { class: 'row actions' });
        if (r.applies) add(acts, button(state.runId === r.runId ? t('Hide') : t('Show on graph'), () => this.actions.setRun(state.runId === r.runId ? null : r.runId), { quiet: state.runId === r.runId, primary: state.runId !== r.runId }));
        else if (r.graphVersion) add(acts, button(t('Open its graph') + ' ' + r.graphVersion, () => this.actions.openVersion(r.graphVersion, { runId: r.runId }), { quiet: true }));
        add(acts, button(t('Copy'), () => this.actions.copy('[[fr:run:' + r.runId + ']]'), { quiet: true, title: '[[fr:run:' + r.runId + ']]' }));
        add(li, acts);
        if (!r.graphVersion && r.link) add(li, h('div', { class: 'warn-text', text: r.link.reason }));
        const arts = r.artifacts || [];
        if (arts.length) {
          const al = h('div', { class: 'arts' }, h('span', { class: 'muted', text: t('Kept products') + ': ' }));
          for (const a of arts) add(al, a.available === false ? h('span', { class: 'gone', text: a.name + ' (' + t('missing') + ')', title: a.resolvedPath || a.path }) : h('button', { class: 'link small', type: 'button', text: a.name, title: a.resolvedPath || a.path, onclick: () => this.actions.openFile(a.resolvedPath || a.path) }));
          add(li, al);
        }
        return li;
      };
      if (mine.length) out.push(section(t('Runs of this graph version'), h('ul', { class: 'list records' }, mine.map(row)), { count: mine.length }));
      if (other.length) out.push(section(t('Runs of other graph versions'), h('ul', { class: 'list records' }, other.map(row)), { count: other.length }));
      if (loose.length) out.push(section(t('Not tied to a graph version'), [h('p', { class: 'muted', text: t('These records are kept but never drawn on a graph.') }), h('ul', { class: 'list records' }, loose.map(row))], { count: loose.length }));

      // compare
      const linked = runs.filter((r) => r.graphVersion);
      if (linked.length >= 2) {
        const pick = (key, fallback) => {
          const sel = h('select', { class: 'in' }, linked.map((r) => h('option', { value: r.runId, text: (r.label || r.runId) })));
          sel.value = this.draft(key, fallback);
          sel.addEventListener('change', () => {
            this.state.drafts[key] = sel.value;
          });
          return sel;
        };
        const a = pick('cmp.a', linked[0].runId);
        const b = pick('cmp.b', linked[linked.length - 1].runId);
        const box = h('div', null, h('div', { class: 'form' }, h('label', null, 'A ', a), h('label', null, 'B ', b), h('div', { class: 'row' }, button(t('Compare'), () => this.actions.compare(a.value, b.value), { primary: true }), state.comparison ? button(t('Close comparison'), () => this.actions.closeCompare(), { quiet: true }) : null)));
        if (state.comparison) add(box, this.comparison(state.comparison));
        out.push(section(t('Compare two runs'), box));
      }
      return out;
    }

    comparison(cmp) {
      const out = h('div', { class: 'cmp' });
      const early = cmp.earliestDifference;
      const box = h('div', { class: 'callout' + (early ? ' change' : '') });
      if (early) {
        add(box, [h('div', { class: 'cap', text: t('Earliest observed difference') }), h('p', null, this.nodeLink(early.node, early.label), ' ', h('span', { class: 'mono muted', text: early.outputs.join(', ') })), h('p', { class: 'muted', text: early.note })]);
      } else {
        add(box, h('p', { text: t('No difference among the steps observed in both runs.') }));
      }
      add(out, box);
      if (cmp.inconsistencies.length) {
        const table = h('table', { class: 'grid sbs incons' });
        add(table, h('tr', null, h('th', null), h('th', { text: 'A' }), h('th', { text: 'B' })));
        for (const inc of cmp.inconsistencies) add(table, h('tr', null, h('td', null, h('span', { class: 'muted', text: t({ input: 'Inputs', param: 'Parameters', environment: 'Environment', code: 'Code version', entry: 'Entry', status: 'status' }[inc.kind] || inc.kind) + ' ' }), h('code', { text: inc.name })), h('td', { class: 'mono', text: fmtParam(inc.a) }), h('td', { class: 'mono', text: fmtParam(inc.b) })));
        add(out, [h('div', { class: 'cap', text: t('Not held equal between the runs') }), table]);
      }
      if (cmp.result) {
        add(out, [h('div', { class: 'cap', text: t('Final result') + ': ' + t(cmp.result.state) }), h('table', { class: 'grid halves' }, h('tr', { class: cmp.result.state === 'different' ? 'differs' : '' }, h('td', { class: 'mono', text: 'A  ' + fmtValue(cmp.result.a) }), h('td', { class: 'mono', text: 'B  ' + fmtValue(cmp.result.b) })))]);
      }
      const onlyDiff = this.draft('cmp.only', true);
      const check = h('input', { type: 'checkbox', checked: onlyDiff });
      check.addEventListener('change', () => {
        this.state.drafts['cmp.only'] = check.checked;
        this.actions.rerender();
      });
      add(out, h('div', { class: 'row' }, h('div', { class: 'cap', text: t('Steps in the order their results appeared') }), h('label', { class: 'check' }, check, ' ', t('Only differences'))));
      const ul = h('ul', { class: 'list tight cmp-rows' });
      const label = { same: '=', different: '≠', 'only-a': 'A', 'only-b': 'B', 'not-comparable': '·' };
      for (const row of cmp.nodes) {
        if (onlyDiff && row.state !== 'different') continue;
        const known = this.model.node(row.node);
        add(ul, h('li', { class: 'cmp-' + row.state + (early && early.node === row.node ? ' first' : '') }, h('span', { class: 'cmp-mark', text: label[row.state] }), known ? this.nodeLink(row.node, row.label) : h('span', { class: 'gone', text: row.label }), row.file ? h('span', { class: 'muted', text: ' ' + row.file.split('/').pop() + ':' + row.line }) : null));
      }
      add(out, ul);
      add(out, h('p', { class: 'muted', text: cmp.scope }));
      return out;
    }

    // ----------------------------------------------------------------- records
    records() {
      const b = this.state.bundle;
      const recs = b.reviews || [];
      const out = [];
      if (!recs.length) out.push(h('p', { class: 'empty', text: t('No review record yet. Select a step and add one.') }));
      const loose = recs.filter((r) => r.link.state !== 'attached');
      const open = recs.filter((r) => r.link.state === 'attached' && r.status === 'open');
      const confirmed = recs.filter((r) => r.link.state === 'attached' && r.status === 'confirmed');
      const closed = recs.filter((r) => r.link.state === 'attached' && r.status !== 'open' && r.status !== 'confirmed');
      const group = (title, list, openIt) => {
        if (list.length) out.push(section(title, h('ul', { class: 'list records' }, list.map((r) => this.recordRow(r, true))), { count: list.length, open: openIt }));
      };
      group(t('Waiting to be re-associated'), loose, true);
      group(t('Open'), open, true);
      group(t('Confirmed'), confirmed, true);
      group(t('Closed'), closed, false);
      const exps = b.experiments || [];
      if (exps.length) {
        const ul = h('ul', { class: 'list records' });
        for (const x of exps) add(ul, h('li', { class: 'record' }, h('div', { class: 'record-head' }, h('span', { class: 'mark ' + (x.expectation ? 'human' : 'note') }), h('strong', { text: x.title || x.id }), h('span', { class: 'tag', text: x.status })), h('div', { class: 'record-meta' }, this.nodeLink(x.node, x.nodeLabel)), x.expectation ? h('div', { class: 'record-text', text: x.expectation.text }) : null));
        out.push(section(t('Comparison plans'), ul, { count: exps.length }));
      }
      const discs = b.discussions || [];
      if (discs.length) {
        const ul = h('ul', { class: 'list records' });
        for (const d of discs.slice().reverse()) {
          const li = h('li', { class: 'record' }, h('div', { class: 'record-head' }, h('span', { class: 'mark ' + (d.answer ? 'ai' : 'note') }), h('span', { class: 'muted', text: when(d.createdAt) + (d.answerAuthor ? ', ' + who(d.answerAuthor) : '') })), h('div', { class: 'record-text', text: d.question || '(no question)' }));
          if (d.answer) add(li, this.answerBlock(d.answer, d.refs));
          add(li, h('div', { class: 'row actions' }, button(t('Go to step'), () => this.actions.select((d.selection || [])[0], { reveal: true }), { quiet: true, disabled: !(d.selection || []).length || !this.model.node(d.selection[0]) }), button(t('Copy'), () => this.actions.copy(d.context), { quiet: true })));
          add(ul, li);
        }
        out.push(section(t('Discussions with AI'), ul, { count: discs.length, open: false }));
      }
      return out;
    }

    /** Render an answer with its reference tokens turned into buttons. */
    answerBlock(text, refs) {
      const status = {};
      for (const r of refs || []) status[r.token] = r;
      const re = /\[\[fr:(node|edge|graph|run|obs|review|exp):([A-Za-z0-9_\-./]+?)(?:@(g_[0-9a-f]{6,64}))?(?:\|([^\]\n]{0,200}))?\]\]/g;
      const box = h('div', { class: 'answer' });
      let last = 0;
      let m;
      while ((m = re.exec(text)) !== null) {
        if (m.index > last) add(box, text.slice(last, m.index));
        const token = m[0];
        const st = status[token] ? status[token].status : null;
        let label = m[4];
        if (!label) {
          if (m[1] === 'node' && this.model.node(m[2])) label = this.model.node(m[2]).label;
          else if (m[1] === 'obs') label = m[2].split('/')[0];
          else label = m[2];
        }
        add(box, h('button', { class: 'ref ref-' + m[1] + (st ? ' ref-' + st : ''), type: 'button', title: token + (status[token] && status[token].message ? '\n' + status[token].message : ''), onclick: () => this.actions.openRef(token) }, h('span', { class: 'ref-kind', text: m[1] }), label, m[3] && m[3] !== this.state.bundle.graphVersion ? h('span', { class: 'ref-old', text: ' ' + t('older graph version') }) : null, st === 'missing' ? h('span', { class: 'ref-old', text: ' ' + t('reference not found') }) : null));
        last = m.index + token.length;
      }
      if (last < text.length) add(box, text.slice(last));
      return box;
    }

    // --------------------------------------------------------------------- ask
    ask() {
      const state = this.state;
      const ask = state.ask;
      const out = [];
      const sel = state.selection.filter((id) => this.model.node(id));
      const chips = h('div', { class: 'chips' });
      for (const id of sel) add(chips, h('span', { class: 'chip' }, this.nodeLink(id), h('button', { class: 'x', type: 'button', title: 'remove', onclick: () => this.actions.deselect(id) }, '×')));
      out.push(section(t('Selected steps'), sel.length ? chips : h('p', { class: 'muted', text: t('Nothing selected. Click a step; Ctrl-click adds more.') })));

      const form = h('div', { class: 'form' });
      const q = this.input('ask.q', { rows: 3, placeholder: t('Your question') });
      const code = h('input', { type: 'checkbox', checked: this.draft('ask.code', true) });
      code.addEventListener('change', () => {
        this.state.drafts['ask.code'] = code.checked;
      });
      const nb = h('input', { type: 'checkbox', checked: this.draft('ask.nb', true) });
      nb.addEventListener('change', () => {
        this.state.drafts['ask.nb'] = nb.checked;
      });
      add(form, [q, h('label', { class: 'check' }, code, ' ', t('Include source of the selected steps')), h('label', { class: 'check' }, nb, ' ', t('Include neighbouring steps (data flow)'))]);
      const runs = (state.bundle.runs || []).filter((r) => r.graphVersion);
      const chosen = [];
      if (runs.length) {
        const box = h('div', { class: 'runpick' }, h('div', { class: 'muted', text: t('Include run evidence from') }));
        for (const r of runs) {
          const key = 'ask.run.' + r.runId;
          const c = h('input', { type: 'checkbox', checked: this.draft(key, state.runId === r.runId || (state.comparison && (state.comparison.a.runId === r.runId || state.comparison.b.runId === r.runId))) });
          c.addEventListener('change', () => {
            this.state.drafts[key] = c.checked;
          });
          chosen.push([r.runId, c]);
          add(box, h('label', { class: 'check' }, c, ' ', r.label || r.runId));
        }
        add(form, box);
      }
      const build = (save) => this.actions.buildContext({ select: sel, question: q.value, includeCode: code.checked, neighbors: nb.checked ? 1 : 0, runs: chosen.filter((x) => x[1].checked).map((x) => x[0]), save });
      add(form, h('div', { class: 'row' }, button(t('Preview what will be sent'), () => build(false), { primary: true, disabled: !sel.length })));
      out.push(section(t('Your question'), form));

      if (ask.context) {
        const ctx = ask.context;
        const box = h('div', null);
        add(box, h('p', { class: 'muted', text: t('Only what is shown below leaves this window, and only when you copy or send it. It contains summaries, never raw data or whole files.') }));
        add(box, h('div', { class: 'row' }, button(t('Copy'), () => this.actions.copy(ctx.markdown), { primary: true }), button(t('Open in chat'), () => this.actions.openInChat(ctx.markdown), { quiet: true }), button(t('Keep as discussion'), () => build(true), { quiet: true, disabled: !!ctx.discussion }), h('span', { class: 'muted', text: t('{n} characters', { n: ctx.stats.characters }) })));
        if ((ctx.gaps || []).length) add(box, [h('div', { class: 'cap', text: t('Evidence gaps') }), h('ul', { class: 'list tight' }, ctx.gaps.map((g) => h('li', null, this.answerBlock(g, []))))]);
        add(box, h('pre', { class: 'code preview', text: ctx.markdown }));
        out.push(section(t('Preview what will be sent'), box));
      }

      const ans = h('div', { class: 'form' });
      const answer = this.input('ask.answer', { rows: 6, placeholder: t('Paste the answer here to make its references clickable') });
      const author = this.input('ask.author', { placeholder: t('Assistant name') }, 'assistant');
      add(ans, [answer, h('div', { class: 'row' }, author, button(t('Check references'), () => this.actions.resolveRefs(answer.value), { quiet: true }), button(t('Save answer'), () => {
        if (!answer.value.trim()) return answer.focus();
        this.actions.saveAnswer({ id: ask.context ? ask.context.discussion || null : null, answer: answer.value, author: author.value, question: q.value, context: ask.context ? ask.context.markdown : '', select: sel });
      }, { primary: true }))]);
      if (ask.checked) add(ans, this.answerBlock(ask.checked.text, ask.checked.refs));
      out.push(section(t('Paste the answer here to make its references clickable'), ans));
      return out;
    }
  }

  function fmtMs(ms) {
    if (ms >= 1000) return (ms / 1000).toFixed(2) + ' s';
    return (Math.round(ms * 10) / 10) + ' ms';
  }

  FR.Inspector = Inspector;
  FR.h = h;
  FR.add = add;
  FR.button = button;
})(typeof window !== 'undefined' ? window : globalThis);
