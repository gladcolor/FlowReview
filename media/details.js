// The inspector beside the canvas: overview, the selected step, runs, review
// records and the AI bridge. It only renders state and calls actions.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  const t = (s, v) => FR.t(s, v);

  function scenarioIds(plan) {
    return plan?.scenarios || (plan?.scenario ? [plan.scenario] : []);
  }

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
    // `act` names what the button does whatever the language it is written in (tests press it by that)
    return h('button', { class: 'btn' + (opts.primary ? ' primary' : '') + (opts.quiet ? ' quiet' : ''), onclick, title: opts.title, disabled: opts.disabled, type: 'button', 'data-act': opts.act }, label);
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
    if (s.digest) parts.push(String(s.digest).replace(/^sha256[^:]*:/, '').slice(0, 10));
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
          for (const ch of d.importChanges || []) add(row, this.importChange(ch));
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

      // what has been asked to change, and how far each request has got
      const asked = (b.reviews || []).filter((r) => r.kind === 'request');
      if (asked.length) {
        const states = b.requests || {};
        const open = asked.filter((r) => states[r.id] && FR.requestOpen.indexOf(states[r.id].state) >= 0);
        const closed = asked.filter((r) => open.indexOf(r) < 0);
        const list = h('ul', { class: 'list records' }, open.concat(closed.slice(0, 5)).map((r) => this.requestRow(r, true)));
        // those nobody has acted on yet can go to an assistant together, as one task
        const waiting = open.filter((r) => states[r.id].state === 'asked' && !r.proposed);
        const box = waiting.length > 1
          ? h('div', null, h('div', { class: 'row' }, button(t('Hand all {n} to an assistant…', { n: waiting.length }), () => this.actions.handRequests(waiting.map((r) => r.id)),
            { title: t('One task for all the requests nobody has acted on yet: the assistant makes them in one pass and reports on each. It asks you first.') })), list)
          : list;
        out.push(section(t('Changes asked for'), box, { count: open.length || null, open: open.length > 0 }));
      }

      // behaviour that was accepted and kept to be run again
      const checks = b.checks || [];
      if (checks.length) {
        const bad = checks.filter((c) => c.state !== 'pass').length;
        const box = h('div', null, h('ul', { class: 'list records' }, checks.map((c) => this.checkRow(c, true))),
          h('div', { class: 'row' }, button(t('Run all checks…'), () => this.actions.runCheck('all', ''), { quiet: true, title: t('Runs your code in a terminal, after asking, called the way it was when each behaviour was accepted') })));
        out.push(section(t('Checks'), box, { count: bad || null, open: bad > 0 || checks.length <= 4 }));
      }

      // what a person said must hold between two calls of this flow
      const rules = b.rules || [];
      if (rules.length) {
        const bad = rules.filter((r) => r.state !== 'pass').length;
        const box = h('div', null, h('ul', { class: 'list records' }, rules.map((r) => this.ruleRow(r, true))),
          h('div', { class: 'row' }, button(t('Run all rules…'), () => this.actions.runRule('all', ''), { quiet: true, title: t('Runs your code in a terminal, after asking: twice for each rule, once with each of its two calls') })));
        out.push(section(t('Rules'), box, { count: bad || null, open: bad > 0 || rules.length <= 4 }));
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
      const attention = (b.reviews || []).filter((r) => r.kind !== 'request' && (r.link.state !== 'attached' || r.link.targetChanged || r.status === 'open'));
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
      row(r.broken, 'broken', '{n} check(s) or rule(s) that do not hold');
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
      if (node.title && node.kind !== 'group' && (node.titleBasis === 'ai' || node.titleBasis === 'manual')) {
        // words somebody put on the step: whose they are, and what the source says if it says anything
        const ai = node.titleBasis === 'ai';
        add(head, h('p', { class: 'desc' }, h('span', { class: 'mark ' + (ai ? 'ai' : 'note') }), ' ', node.title,
          h('span', { class: 'basis', text: ' (' + (ai ? t('said by {who}: an inference, until you take it over', { who: String(node.titleBy || 'AI').replace(/^ai:/, '') }) : t('your words')) + (node.titleStale ? '; ' + t('written before this step\'s code changed') : '') + ')' })));
        if (node.titleSource) add(head, h('p', { class: 'muted', text: t('The source says') + ': ' + node.titleSource.text }));
      } else if (node.title) add(head, h('p', { class: 'desc' }, node.title, h('span', { class: 'basis', text: ' (' + t('from') + ' ' + (node.titleBasis || 'source') + ')' })));
      if (node.captionAside) add(head, h('p', { class: 'muted' }, h('span', { class: 'mark ai' }), ' ', t('{who} puts it', { who: String(node.captionAside.author || 'AI').replace(/^ai:/, '') }) + ': ' + node.captionAside.text));
      if (node.kind !== 'group' && node.kind !== 'arm' && node.kind !== 'entry') add(head, this.captionBox(id, node));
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
      cell('observed', t('Observed'), ov?.unproven ? '?' : ov ? t(ov.state === 'observed' ? (ov.status === 'failed' ? 'failed' : 'observed') : ov.state === 'not-executed' ? 'not executed in this run' : 'unobserved') : '–');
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

      // what is asked to change about it: the person says what it should do, an assistant edits the code
      if (node.kind !== 'entry') out.push(this.stepRequests(id, recs.filter((r) => r.kind === 'request')));

      const stated = (state.bundle.rules || []).filter((r) => r.node.id === id);
      if (stated.length) out.push(section(t('Rules on this step'), h('ul', { class: 'list records' }, stated.map((r) => this.ruleRow(r, false))), { count: stated.length }));

      const kept = (state.bundle.checks || []).filter((c) => c.node.id === id);
      if (kept.length) out.push(section(t('Checks on this step'), h('ul', { class: 'list records' }, kept.map((c) => this.checkRow(c, false))), { count: kept.length }));

      // change
      const diff = model.diff;
      if (diff) {
        const item = diff.nodes[id];
        if (item) {
          const box = h('div', { class: 'callout change' });
          const ver = diff.verification[id];
          add(box, h('p', null, h('span', { class: 'tag tag-' + item.status, text: t(item.status === 'contains-change' ? 'contains a change' : item.status) }), ' ', ver ? h('span', { class: 'ver ver-' + ver.state, text: ver.state === 'pending' ? t('Implementation changed, behavior not yet verified') : t('Implementation changed; observed in {n} run(s) of this version', { n: ver.runs.length }) }) : null));
          for (const ch of item.paramChanges || []) add(box, h('div', { class: 'mono', text: ch.name + ': ' + fmtParam(ch.before) + ' → ' + fmtParam(ch.after) }));
          for (const ch of item.importChanges || []) add(box, this.importChange(ch));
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
      out.push(this.stepRecords(id, recs.filter((r) => r.kind !== 'request')));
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
          add(box, h('p', null, h('span', { class: 'tag tag-cmp-' + row.state, text: t(row.empty ? 'no values' : { same: 'same', different: 'different', 'only-a': 'only in A', 'only-b': 'only in B', 'not-comparable': 'not comparable' }[row.state]) }), cmp.earliestDifference && cmp.earliestDifference.node === id ? h('span', { class: 'tag tag-first', text: t('Earliest observed difference') }) : null));
          add(box, this.sideBySide(row, cmp));
          add(box, this.ruleForm(id, row, cmp));
          if (row.empty) add(box, h('p', { class: 'muted', text: t('This step records no values. Both runs executed it the same number of times.') }));
          else if (row.state === 'not-comparable' && row.reason) add(box, h('p', { class: 'muted', text: t('Not enough was recorded to say they agree:') + ' ' + row.reason }));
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
      if (o?.unproven && o.state !== 'observed') {
        add(box, h('p', { class: 'muted', text: t('The record cannot tell whether this was entered or only tested.') }));
      } else if (!o || o.state === 'unobserved') {
        add(box, h('p', null, h('span', { class: 'tag tag-unobserved', text: t('unobserved') }), ' ', t('No observation was recorded for this step. That does not mean it did not run.')));
      } else if (o.state === 'not-executed') {
        add(box, h('p', null, h('span', { class: 'tag tag-notrun', text: t('not executed in this run') }), ' ', t('The recorder traced this file and never reached this code.')));
      } else {
        const evidence = o.unproven ? t('The record cannot tell whether this was entered or only tested.')
          : t('executed {n} time(s)', { n: o.count });
        add(box, h('p', null, h('span', { class: 'tag ' + (o.status === 'failed' ? 'tag-removed' : 'tag-observed'), text: t(o.status === 'failed' ? 'failed' : 'observed') }), ' ', evidence, o.durationMs !== null && o.durationMs !== undefined ? ', ' + fmtMs(o.durationMs) : ''));
        if (o.error) add(box, h('pre', { class: 'code error', text: String(o.error) }));
        add(box, this.outputs(o.outputs, t('first values')));
        if (o.lastOutputs && Object.keys(o.lastOutputs).length) add(box, this.outputs(o.lastOutputs, t('last values')));
      }
      add(box, h('p', { class: 'muted', text: '[[fr:run:' + state.overlay.runId + ']] ' + (state.overlay.label || '') }));
      return section(t('Run evidence'), box);
    }

    /** The text of the step is as it was; a name in it is imported from somewhere else. */
    importChange(ch) {
      const was = ch.before === null || ch.before === undefined ? t('not imported') : ch.before;
      const now = ch.after === null || ch.after === undefined ? t('not imported') : ch.after;
      return h('div', { class: 'imp-change' }, h('code', { text: ch.name }), ' ',
        h('span', { class: 'muted', text: t('is imported from somewhere else:') }), ' ',
        h('span', { class: 'mono fx-a', text: was }), ' → ', h('span', { class: 'mono fx-b', text: now }));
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
      // a value that is the same the first time and differs later has its own row below
      const differing = new Set((row.diffs || []).filter((d) => d.state === 'different' && d.kind !== 'later').map((d) => d.name));
      for (const name of names) {
        add(table, h('tr', { class: differing.has(name) ? 'differs' : '' }, h('td', null, h('code', { text: name })), h('td', { class: 'mono', text: row.a && row.a.outputs[name] ? fmtValue(row.a.outputs[name]) : '–' }), h('td', { class: 'mono', text: row.b && row.b.outputs[name] ? fmtValue(row.b.outputs[name]) : '–' })));
      }
      for (const d of row.diffs || []) {
        if (d.name.charAt(0) !== '<' || d.name === '<return>') continue;
        add(table, h('tr', { class: 'differs' }, h('td', { class: 'muted', text: t(d.name.replace(/[<>]/g, '')) }), h('td', { class: 'mono', text: fmtValue(d.a) }), h('td', { class: 'mono', text: fmtValue(d.b) })));
      }
      for (const d of row.diffs || []) {
        if (d.kind !== 'later') continue;
        const what = h('td', null, h('code', { text: d.name }), h('span', { class: 'muted', text: ' ' + t('later') }));
        if (d.last) add(table, h('tr', { class: 'differs' }, what, h('td', { class: 'mono', text: fmtValue(d.last[0]) }), h('td', { class: 'mono', text: fmtValue(d.last[1]) })));
        else add(table, h('tr', { class: 'differs' }, what, h('td', { class: 'muted', colspan: 2, text: t('the same the first time; it differs in a later execution, of which no value was kept') })));
      }
      add(table, h('tr', null, h('td', { class: 'muted', text: t('times executed') }), h('td', { class: 'mono', text: row.a ? String(row.a.count) : '–' }), h('td', { class: 'mono', text: row.b ? String(row.b.count) : '–' })));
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
      }, { primary: true }))]);
      add(box, [h('div', { class: 'cap', text: t('Add a record') }), form]);
      return section(t('Records on this step'), box, { count: recs.length || null });
    }

    /** "What it does", in the reader's words: kept beside the graph, shown on the card. */
    captionBox(id, node) {
      const box = h('details', { class: 'caption-box' });
      const ai = node.titleBasis === 'ai';
      const mine = node.titleBasis === 'manual';
      add(box, h('summary', { class: 'link small', text: t(mine ? 'Change your words for what it does' : 'Say in your words what it does') }));
      const text = this.input('cap.text:' + id, { rows: 2, placeholder: t('One line: what this step does, not how') }, ai || mine ? node.title : '');
      const row = h('div', { class: 'row' }, button(t('Save'), () => {
        if (!text.value.trim()) return text.focus();
        this.actions.setCaption(id, text.value);
        delete this.state.drafts['cap.text:' + id];
      }, { primary: true }));
      if (ai) add(row, button(t('Keep as mine'), () => this.actions.setCaption(id, node.title), { quiet: true, title: t('Take the assistant\'s line over as your own') }));
      if (ai || mine) add(row, button(t('Remove'), () => this.actions.removeCaption(id), { quiet: true, title: t('The step shows what the source says again') }));
      add(box, [text, row]);
      return box;
    }

    /**
     * "Change this step": the reader says what the step should do instead.
     * They do not edit code. The request is kept on the step; an assistant
     * can be handed it, and how far it has got is read off the graph.
     */
    stepRequests(id, reqs) {
      const box = h('div', null);
      if (reqs.length) add(box, h('ul', { class: 'list records' }, reqs.map((r) => this.requestRow(r, false))));
      const form = h('div', { class: 'form' });
      const text = this.input('rq.text:' + id, { rows: 3, placeholder: t('Say what this step should do instead. You do not edit the code: an assistant does, and the graph shows what became of it.') });
      // what will settle it, said with the request: the newest run of this version to set the change
      // against, every rule of the flow, and the checks that are not about this very step (those
      // hold what it did before, which is what is asked to change)
      const b = this.state.bundle;
      const plan = this.planForm('rq.plan:' + id + ':', b.graphVersion, {
        rules: (b.rules || []).map((r) => r.id),
        checks: (b.checks || []).filter((c) => c.node.id !== id).map((c) => c.id),
        content: ((b.snapshot || {}).codeVersion || {}).contentDigest,
      });
      const save = (hand) => {
        if (!text.value.trim()) return text.focus();
        if (plan?.gone()) return;
        this.actions.addRequest({ target: 'node:' + id, content: text.value, hand, plan: plan ? plan.read() : null });
        delete this.state.drafts['rq.text:' + id];
        this.dropDrafts('rq.plan:' + id + ':');
      };
      add(form, [text, plan ? plan.el : null, h('div', { class: 'row' },
        button(t('Ask and hand to an assistant…'), () => save(true), { primary: true, title: t('Keeps the request on this step and starts Claude Code or Codex on it in a terminal, after asking you') }),
        button(t('Only ask'), () => save(false), { act: 'request-ask', quiet: true, title: t('Keeps the request on this step, to hand on later') }),
        button(t('Copy as text'), () => {
          if (!text.value.trim()) return text.focus();
          if (plan?.gone()) return;
          // with what the person chose to look at: the copied task names the same run, rules and checks
          this.actions.copy(this.changeRequest(id, text.value, plan ? plan.read() : null));
        }, { quiet: true, title: t('For a coding agent: names this step, its source location and its current code. Flow Review itself never edits source.') }))]);
      add(box, form);
      // what a change did to the values is read off a run from before it: say so while there is none
      if (this.state.bundle.isCurrent && !(this.state.bundle.runs || []).some((r) => r.applies)) {
        add(box, h('div', { class: 'muted small rq-hint' }, t('No run of this version is on record. Record one before you ask, and the request will show what the change did to the values.'), ' ',
          button(t('Record a run…'), () => this.actions.recordRun(), { quiet: true, title: t('Runs this flow\'s entry under the recorder in a terminal, after asking you, and imports what it records') })));
      }
      const states = this.state.bundle.requests || {};
      const open = reqs.filter((r) => states[r.id] && FR.requestOpen.indexOf(states[r.id].state) >= 0).length;
      return section(t('Change this step'), box, { count: open || null });
    }

    /** One check: what was accepted, how it did when last run, and running it again. */
    checkRow(c, withTarget) {
      const li = h('li', { class: 'record kept ck-' + c.state }); // not `check`: that class is the checkbox label's
      add(li, h('div', { class: 'record-head' }, h('span', { class: 'mark human' }), h('span', { class: 'tag tag-kind', text: t('check') }),
        h('span', { class: 'tag ck-state ck-' + c.state, text: t(FR.checkWords[c.state] || c.state) }),
        h('span', { class: 'muted', text: who(c.basis.confirmedBy) + ', ' + when(c.basis.confirmedAt) })));
      add(li, h('div', { class: 'record-text', text: c.statement || c.title }));
      const meta = h('div', { class: 'record-meta' });
      if (withTarget) add(meta, [this.model.node(c.node.id) ? this.nodeLink(c.node.id, c.node.label) : h('code', { text: c.node.label }), ' ']);
      const outs = Object.keys((c.expect && c.expect.outputs) || {});
      if (outs.length) add(meta, h('div', { class: 'muted mono', text: t('accepted') + ': ' + outs.map((n) => n + ' = ' + String(c.expect.outputs[n].repr).slice(0, 60)).join('; ') }));
      if (c.historical) add(meta, h('div', { class: 'muted', text: t('This result is historical because the run can no longer be opened.') }));
      const last = c.lastRun;
      if (last && c.state !== 'stale') {
        for (const d of last.diffs || []) {
          const kept = d.expected !== null && d.expected !== undefined;
          add(meta, h('div', { class: 'warn-text mono', text: d.later && !kept
            ? d.name + ': ' + t('as accepted the first time; a later execution differs')
            : d.name + ': ' + t('accepted') + ' ' + d.expected + ', ' + t('now') + ' ' + d.got + (d.later ? ' ' + t('(a later execution; the first is as accepted)') : '') }));
        }
        if (c.state === 'not-comparable' && last.reason) add(meta, h('div', { class: 'warn-text', text: t('Not enough was recorded to say it is the same:') + ' ' + t(last.reason) }));
        if (last.error) add(meta, h('div', { class: 'warn-text', text: last.error }));
        if (last.runId && !c.historical) add(meta, h('div', { class: 'muted', text: '[[fr:run:' + last.runId + ']] ' + when(last.at) }));
      }
      add(li, meta);
      add(li, h('div', { class: 'row actions' },
        button(t('Run again…'), () => this.actions.runCheck(c.id, c.title), { quiet: c.state === 'pass', primary: c.state !== 'pass', title: t('Runs your code in a terminal, after asking, called the way it was when each behaviour was accepted') }),
        button(t('Remove'), () => this.actions.removeCheck(c.id), { quiet: true })));
      return li;
    }

    /**
     * A rule: how one step must compare between two calls that differ. It is made by a person
     * from two recorded runs, may fail from the start (then it is a requirement), and is run
     * again by making both calls on the code as it is.
     */
    ruleRow(r, withTarget) {
      const li = h('li', { class: 'record kept rule ck-' + r.state });
      add(li, h('div', { class: 'record-head' }, h('span', { class: 'mark human' }), h('span', { class: 'tag tag-kind', text: t('rule') }),
        h('span', { class: 'tag ck-state ck-' + r.state, text: t(FR.ruleWords[r.state] || r.state) }),
        h('span', { class: 'muted', text: who(r.basis.confirmedBy) + ', ' + when(r.basis.confirmedAt) })));
      add(li, h('div', { class: 'record-text', text: r.statement || r.title }));
      const meta = h('div', { class: 'record-meta' });
      const known = this.model.node(r.node.id);
      if (withTarget) add(meta, [known ? this.nodeLink(r.node.id, r.node.label) : h('code', { text: r.node.label }), ' ']);
      if (!known) add(meta, h('div', { class: 'warn-text', text: t('The step this rule is about is not in this graph.') }));
      const val = (v) => (typeof v === 'string' ? v : JSON.stringify(v));
      const outs = (r.outputs || []).join(', ');
      add(meta, h('div', { class: 'muted' }, t(r.expect === 'same' ? 'Must record the same' : 'Must record something else'), outs ? [' ', t('in'), ' ', h('code', { text: outs })] : null, ' ', t('between two calls that differ in')));
      for (const d of r.differs || []) add(meta, h('div', { class: 'mono rule-call' }, h('span', { class: 'fx-name', text: d.name }), ' ', h('span', { class: 'muted', text: 'A ' }), val(d.a), h('span', { class: 'muted', text: '  B ' }), val(d.b)));
      if (r.historical) add(meta, h('div', { class: 'muted', text: t('This result is historical because the run can no longer be opened.') }));
      const last = r.lastRun;
      if (last && r.state !== 'stale') {
        let said = 0;
        for (const d of last.diffs || []) {
          if (d.state !== 'different') continue;
          said++;
          const none = d.a === null || d.a === undefined;
          add(meta, h('div', { class: (r.state === 'fail' ? 'warn-text' : 'muted') + ' mono', text: d.kind === 'later' && none
            ? d.name + ': ' + t('the same the first time; it differs in a later execution, of which no value was kept')
            : d.name + ': A ' + d.a + ', B ' + d.b + (d.kind === 'later' ? ' ' + t('(a later execution; the first time both recorded the same)') : '') }));
        }
        // the reason, where the lines above have not already said it
        if (r.state !== 'pass' && r.state !== 'unproven' && last.reason && !said) add(meta, h('div', { class: 'warn-text', text: t(last.reason) }));
        const pair = (last.runs || []).filter(Boolean);
        if (pair.length === 2 && !r.historical) {
          add(meta, h('div', { class: 'muted' }, when(last.at) + ' ',
            button(t('Compare its two runs'), () => this.actions.compare(pair[0], pair[1]), { quiet: true, title: t('Shows what both runs recorded on the cards, and where they first differ') })));
        }
      }
      add(li, meta);
      const acts = h('div', { class: 'row actions' });
      add(acts, button(t('Run again…'), () => this.actions.runRule(r.id, r.title), { quiet: r.state === 'pass', primary: r.state !== 'pass', title: t('Runs your code in a terminal, after asking: twice for each rule, once with each of its two calls') }));
      // a rule that does not hold is a requirement: asked for on the step, with the rule as what it is checked by
      if (r.state === 'fail' && known && known.kind !== 'entry') add(acts, button(t('Ask for a change…'), () => this.actions.askForRule(r), { quiet: true, title: t('Writes a change request on the step, to make this rule hold; you can edit it before it is saved') }));
      add(acts, button(t('Remove'), () => this.actions.removeRule(r.id), { quiet: true }));
      add(li, acts);
      return li;
    }

    /** Under a comparison of two runs: say how this step must compare between the two calls. */
    ruleForm(id, row, cmp) {
      if (!row.a || !row.b) return null;
      const p = 'rule.' + id + '.';
      const text = this.input(p + 'text', { rows: 2, placeholder: t('What must hold, for example: rows held out for testing never change what is fitted') }, '');
      const expect = h('select', { class: 'in' }, h('option', { value: 'same', text: t('must record the same in both') }), h('option', { value: 'differs', text: t('must record something else in each') }));
      expect.value = this.draft(p + 'expect', 'same');
      expect.addEventListener('change', () => {
        this.state.drafts[p + 'expect'] = expect.value;
      });
      const now = { same: 'In these two runs it recorded the same.', different: 'In these two runs it recorded something else.' }[row.state] || 'These two runs do not say: not enough was recorded.';
      const box = h('details', { class: 'rq-diff rule-new', open: this.draft(p + 'open', false) });
      box.addEventListener('toggle', () => {
        this.state.drafts[p + 'open'] = box.open;
      });
      add(box, h('summary', { text: t('State a rule about this step…') }));
      add(box, h('div', { class: 'muted', text: t('A rule says how this step must compare between two calls that differ: here A and B. It is kept with both calls and can be run again after every change. It may fail now: then it is a requirement to hand to an assistant.') }));
      add(box, h('div', { class: 'form' }, text, h('label', null, t('Between A and B this step') + ' ', expect), h('div', { class: 'muted', text: t(now) }),
        h('div', { class: 'row' }, button(t('Keep as a rule'), () => this.actions.addRule({ node: id, a: cmp.a.runId, b: cmp.b.runId, expect: expect.value, statement: text.value }), { primary: true, title: t('Only you can state a rule. An assistant can read it and run it.') }))));
      return box;
    }

    /** One change request: what was asked, how far it has got, and what can be done about it. */
    requestRow(r, withTarget) {
      const st = (this.state.bundle.requests || {})[r.id] || { state: r.status === 'resolved' ? 'accepted' : r.status === 'superseded' ? 'withdrawn' : 'asked' };
      const open = FR.requestOpen.indexOf(st.state) >= 0;
      const ai = r.author.indexOf('ai:') === 0;
      const li = h('li', { 'data-request': r.id, class: 'record request rq-' + st.state + (r.link.state !== 'attached' ? ' loose' : '') });
      const words = st.state === 'handed' && st.handoff ? t('with {who}', { who: st.handoff.to }) : t(FR.requestWords[st.state] || st.state);
      const head = h('div', { class: 'record-head' }, h('span', { class: 'mark ' + (ai ? 'ai' : 'note') }), h('span', { class: 'tag tag-kind', text: t('change request') }), h('span', { class: 'tag rq-state rq-' + st.state, text: words }), h('span', { class: 'muted', text: who(r.author) + ', ' + when(r.createdAt) }));
      if (r.proposed && open) add(head, h('span', { class: 'tag tag-ai', text: t('proposed by AI') }));
      add(li, head);
      add(li, h('div', { class: 'record-text', text: r.content }));
      const meta = h('div', { class: 'record-meta' });
      if (withTarget && r.target.type === 'node') add(meta, [this.nodeLink(r.target.id, r.target.label || r.target.id), ' ']);
      if (st.handoff) add(meta, h('div', { class: 'muted', text: t('Handed to {who}, {when}', { who: st.handoff.to, when: when(st.handoff.at) }) }));
      const say = {
        reported: 'The assistant says it is done, but this step reads as it did when you asked.',
        nearby: 'The function around this step changed after you asked; the step itself did not.',
        changed: 'This step changed after you asked. Implementation changed, behavior not yet verified: import a run of the new version to see what it does now.',
        observed: 'This step changed after you asked, and a run of this version has observed it. Look at what it recorded, then accept or ask again.',
        lost: 'The step this was asked about cannot be found in this graph.',
      }[st.state];
      const failedOnly = st.state === 'observed' && st.onlyInFailedRuns;
      if (failedOnly) add(meta, h('div', { class: 'warn-text', text: t('This step changed after you asked. The only run of this version that reached it failed: it was seen to run, not seen to work.') }));
      // a run reached the step, and the person said beforehand what they would look at: while some of
      // that is missing, the request does not read as ready to accept
      else if (st.state === 'observed' && st.plan && !st.plan.settled) add(meta, h('div', { class: 'warn-text', text: t('This step changed after you asked, and a run of this version has observed it. Not everything you said will settle this request is there yet.') }));
      else if (say) add(meta, h('div', { class: st.state === 'observed' ? 'ok-text' : 'warn-text', text: t(say) }));
      if (!failedOnly && (st.observedFailed || []).length) add(meta, h('div', { class: 'warn-text', text: t('{n} of the runs that observed it failed.', { n: st.observedFailed.length }) }));
      // a branch added for it that no run took has not been seen to do anything
      if (st.state === 'observed' && st.since && st.since.unreached) add(meta, h('div', { class: 'warn-text', text: t('{n} of the steps that changed were not reached by any run of this version: what they do has not been observed. Run the flow with input that reaches them.', { n: st.since.unreached }) }));
      if (st.unprovenIn?.length) add(meta, h('div', { class: 'warn-text', text: t('The record does not show whether the step was entered in these runs: {runs}', { runs: st.unprovenIn.join(', ') }) }));
      if ((st.notReachedIn || []).length) add(meta, h('div', { class: 'warn-text', text: t('{n} run(s) of this version ended without reaching this step. It runs only under the conditions above it: run the flow with input that meets them.', { n: st.notReachedIn.length }) }));
      if (st.since && st.since.steps.length) {
        // what "and nothing else" is judged by: every step that differs from the graph the change was asked on
        const only = st.since.steps.length === 1 && st.since.steps[0].id === r.target.id && !st.since.more;
        const show = st.since.steps.some((s) => s.status !== 'removed' && this.model.node(s.id))
          ? button(t('Show on the graph'), () => this.actions.showChanges(r.id), { quiet: true, title: t('Marks every step that differs from the graph you asked on, wherever it is, and opens the way to each') })
          : null;
        if (only) add(meta, h('div', { class: 'muted' }, t('Nothing else differs from the graph you asked on.'), ' ', show));
        else {
          const n = st.since.steps.length + (st.since.more || 0);
          const ul = h('ul', { class: 'list tight' });
          // several requests made on one graph: a step another request asked to change is theirs to answer for
          const asked = {};
          for (const o of st.since.others || []) asked[o.id] = o;
          // a step two requests asked about is this one's and theirs
          const theirs = st.since.steps.filter((s) => (s.by || []).length && !s.own).length;
          for (const s of st.since.steps) {
            const by = (s.by || []).map((id) => (asked[id] ? '“' + asked[id].content + '” (' + asked[id].label + ')' : id)).join('; ');
            const mine = s.own || !by;
            add(ul, h('li', { class: by && !s.own ? 'since-theirs' : null }, h('span', { class: 'tag tag-' + s.status, text: t(s.status) }), ' ',
              s.status !== 'removed' && this.model.node(s.id) ? this.nodeLink(s.id, s.label) : h('code', { text: s.label }),
              s.id === r.target.id ? h('span', { class: 'muted', text: ' ' + t('(the step you asked about)') }) : null,
              by ? h('span', { class: 'muted', title: by, text: ' ' + t(s.own ? '(for another request as well)' : '(for another request)') }) : null,
              (s.reasons || []).indexOf('imports') >= 0 ? h('span', { class: 'muted', text: ' ' + t('(a name it uses is imported from somewhere else)') }) : null,
              // said only where a run could have reached it: a run that did not trace the file says nothing
              s.reached === false && mine ? h('span', { class: 'warn-text since-unreached', text: ' ' + t('(no run reached it)') }) : null,
              h('span', { class: 'muted', text: ' ' + (s.file || '').split('/').pop() + ':' + s.line })));
          }
          if (st.since.more) add(ul, h('li', { class: 'muted', text: t('and {n} more', { n: st.since.more }) }));
          add(meta, h('details', { class: 'rq-diff', open: n <= 6 }, h('summary', { text: theirs
            ? t('{n} step(s) differ from the graph you asked on, {m} of them for other requests', { n, m: theirs })
            : t('{n} step(s) differ from the graph you asked on', { n }) }), ul, show));
        }
      }
      for (const event of r.history || []) {
        if (event.openAtAcceptance?.length) add(meta, this.openItems(event.openAtAcceptance, true));
      }
      const editing = open && this.draft('plan.edit:' + r.id, false);
      if (st.plan && !editing) add(meta, this.planBlock(st.plan, r));
      if (editing) add(meta, this.planEdit(r, st.plan, st.effect));
      if (st.files) add(meta, this.filesBlock(st.files));
      if (st.effect) add(meta, this.effectBlock(st.effect, r.id));
      if (st.report) {
        add(meta, h('div', { class: 'rq-report' }, h('div', { class: 'cap' }, h('span', { class: 'mark ai' }), ' ', who(st.report.by) + ', ' + when(st.report.at) + ': ' + t('what it says it did')), this.answerBlock(st.report.content, [])));
      }
      const node = r.target.type === 'node' ? this.model.node(r.target.id) : null;
      if (st.changed && node && r.anchor && r.anchor.code && r.anchor.code !== node.code) {
        add(meta, h('details', { class: 'rq-diff' }, h('summary', { text: t('What it read when you asked, and now') }),
          h('div', { class: 'cap', text: t('When asked') }), h('pre', { class: 'code before', text: r.anchor.code }),
          h('div', { class: 'cap', text: t('Now') }), h('pre', { class: 'code after', text: node.code || '' })));
      }
      add(li, meta);
      const acts = h('div', { class: 'row actions' });
      if (open) {
        const moved = st.state === 'changed' || st.state === 'observed' || st.state === 'nearby' || st.state === 'reported';
        // with a run named to set the change against, the run to record is one called the same way
        const like = st.plan && st.plan.beforeRun && st.plan.items.some((i) => i.kind === 'before' && i.ok) ? st.plan.beforeRun : null;
        const record = like
          ? [t('Record the run after the change…'), () => this.actions.recordLike(like), t('Runs this flow\'s entry in a terminal, after asking you, called as the run from before the change was, and imports what it records')]
          : [t('Record a run…'), () => this.actions.recordRun(), t('Runs this flow\'s entry under the recorder in a terminal, after asking you, and imports what it records')];
        // everything the person said would settle it is there, or they said nothing. Not while
        // they are saying something else: what is there was there for the plan being replaced
        const settled = !editing && (!st.plan || st.plan.settled);
        // the plan offers the run to record itself ("Record it…"): one button for one thing
        const offered = !editing && st.plan && this.planRecords(st.plan);
        if (moved && st.plan?.open) add(acts, this.openItems(st.plan.items.filter(i => !i.ok)));
        if (failedOnly && !offered && !scenarioIds(st.plan).length) add(acts, button(record[0], record[1], { primary: true, title: record[2] }));
        // what is kept is what the reader was shown: the run after the change, where its values are listed
        // here, or else the run that is on the graph now (what it recorded for the step is in the step's panel)
        const good = (id) => (st.observedIn || []).indexOf(id) >= 0 && (st.observedFailed || []).indexOf(id) < 0;
        const ov = this.state.overlay;
        const onGraph = ov && ov.applies && !this.state.comparison && good(ov.runId) ? ov.runId : null;
        const shown = st.effect && !st.effect.missing && st.effect.status.after === 'ok' && good(st.effect.after.runId) ? st.effect.after.runId : onGraph;
        if (failedOnly) { /* nothing to keep yet */ } else if (st.state === 'observed' && r.target.type === 'node') {
          if (shown) add(acts, button(t('Accept and keep as a check'), () => this.actions.acceptRequest(r.id, true, shown), { act: 'keep-check', primary: settled, quiet: !settled, title: t('Closes the request and keeps what the run observed for this step, so that it can be run again after later changes') + ' (' + shown + ')' + (settled ? '' : ' ' + t('Not everything you said would settle this is there yet.')) }));
          else {
            // no run's values were shown with this request: nothing is kept that nobody has looked at
            const latest = (st.observedIn || []).filter(good).pop();
            // (with something the person said would settle it still open, that is what comes first)
            // (alone: two runs set side by side give way to it, or the request would go on offering this)
            if (latest) add(acts, button(t('Show the run that reached it'), () => this.actions.setRun(latest, true), { act: 'show-run', primary: settled, quiet: !settled, title: t('Puts the run on the graph, so that you see what it recorded for this step before keeping that as a check') }));
          }
        }
        if (moved) add(acts, button(t('Accept'), () => this.actions.acceptRequest(r.id, false), { quiet: true, title: t('Close the request as done. Only you can.') }));
        add(acts, button(t(st.handoff ? 'Hand on again…' : 'Hand to an assistant…'), () => this.actions.handRequest(r.id), { quiet: moved || !!st.handoff, primary: !moved && !st.handoff, title: t('Starts Claude Code or Codex on this request in a terminal, after asking you. It edits the source; Flow Review does not.') }));
        if (!scenarioIds(st.plan).length && (st.state === 'changed' || st.state === 'nearby')) add(acts, button(record[0], record[1], { quiet: true, title: record[2] }));
        if (!st.plan && !editing) add(acts, button(t('Say what will settle it…'), () => this.actions.draft('plan.edit:' + r.id, true), { act: 'plan-say', quiet: true, title: t('Name the run to set the change against, the rules that must hold and the checks that must still pass. An assistant is told.') }));
        add(acts, button(t('Withdraw'), () => this.actions.updateReview({ id: r.id, status: 'superseded' }), { quiet: true }));
      } else add(acts, button(t('Reopen'), () => this.actions.updateReview({ id: r.id, status: 'open' }), { quiet: true }));
      add(acts, button(t('Copy'), () => this.actions.copy('[[fr:review:' + r.id + ']]'), { quiet: true, title: '[[fr:review:' + r.id + ']]' }));
      add(li, acts);
      return li;
    }

    /** Forget what was typed or chosen under a prefix of the drafts. */
    dropDrafts(prefix) {
      for (const key of Object.keys(this.state.drafts)) if (key.indexOf(prefix) === 0) delete this.state.drafts[key];
    }

    /** What a plan names, in a few words. */
    planWords(v) {
      const parts = [];
      for (const id of scenarioIds(v)) parts.push(t('scenario') + ' ' + ((this.state.bundle.scenarios || []).find(s => s.id === id)?.title || id));
      if (v.before) parts.push(t('run {id}', { id: v.before }));
      if (v.rules.length) parts.push(t('{n} rule(s)', { n: v.rules.length }));
      if (v.checks.length) parts.push(t('{n} check(s)', { n: v.checks.length }));
      return parts.length ? parts.join(', ') : t('nothing said');
    }

    /**
     * What will settle a request (python/flowreview/plan.py): the run the change is set against,
     * the rules that must hold, the checks that must still pass. It is said with the request, so
     * that whoever makes the change and whoever judges it mean the same by "done".
     * `version` is the graph the request is asked on: the run from before is one of that graph.
     * `start` is what is chosen to begin with ({before, rules, checks}; without `before`, the
     * newest run). Returns {el, read}, or null when the store holds nothing to name.
     */
    planForm(p, version, start) {
      const b = this.state.bundle;
      const at = (r) => String(r.startedAt || r.importedAt || '');
      // the runs a change can be set against (plan._fit): of this entry and this graph, ended well,
      // set up by somebody, with a call that can be made again, and of the text it is asked on
      const runs = (b.runs || []).filter((r) => r.mine && r.graphVersion === version && r.status === 'ok' && !r.madeFor && r.replayable !== false
        && (!start.content || r.codeVersion?.contentDigest === start.content)).sort((x, y) => at(y).localeCompare(at(x)));
      const rules = b.rules || [];
      const checks = b.checks || [];
      const scenarios = (b.scenarios || []).filter(s => !start.entry || s.entry === start.entry);
      let selected = this.draft(p + 'scenarios', scenarioIds(start));
      if (!runs.length && !rules.length && !checks.length && !scenarios.length && !selected.length) return null;
      const first = start.before === undefined ? (runs[0] ? runs[0].runId : '') : start.before || '';
      const before = h('select', { class: 'in' }, h('option', { value: '', text: t('no run') }));
      const ineligible = [];
      for (const r of runs) {
        const option = h('option', { value: r.runId, text: r.label ? r.label + ' (' + r.runId + ')' : r.runId });
        if (r.origin === 'import' || r.sourceMoved || r.changedInputs?.length || r.waived) ineligible.push(option);
        add(before, option);
      }
      const wanted = this.draft(p + 'before', selected.length && (start.before === undefined || start.suggested) ? '' : first);
      const lost = selected.filter(id => !scenarios.some(s => s.id === id));
      const missing = () => lost.some(id => selected.includes(id));
      // a run that was chosen and is not offered any more stays chosen, and said to be gone: it
      // does not turn into "no run" behind the person's back
      const lostRun = wanted && !runs.some((r) => r.runId === wanted) ? wanted : null;
      if (lostRun) add(before, h('option', { value: lostRun, text: t('{id} (cannot be chosen any more)', { id: lostRun }) }));
      before.value = wanted || '';
      const watchers = [];
      const incompatible = () => !!selected.length && ineligible.some(o => o.value === before.value);
      const gone = () => incompatible() || (!!lostRun && before.value === lostRun) || missing();
      const on = (kind, id, list) => !!this.draft(p + kind + ':' + id, (list || []).indexOf(id) >= 0);
      const read = () => ({
        before: before.value || null,
        ...(selected.length ? { scenarios: selected.slice() } : {}),
        rules: rules.filter((r) => on('rule', r.id, start.rules)).map((r) => r.id),
        checks: checks.filter((c) => on('check', c.id, start.checks)).map((c) => c.id),
      });
      const summary = h('summary');
      const say = () => {
        summary.textContent = t('What will settle it') + ': ' + this.planWords(read());
      };
      const note = h('div', { class: 'warn-text plan-gone', text: t('The run chosen is not on record any more, or cannot be used: choose another, or "no run".') });
      const scenarioNote = h('div', { class: 'warn-text', text: t('Untick unavailable scenarios before saving.') });
      const auto = h('div', { class: 'muted', text: t('In the order you tick them, the first scenario with a suitable last run supplies the comparison.') });
      const sync = () => {
        for (const option of ineligible) option.disabled = !!selected.length;
        note.hidden = !incompatible() && (!lostRun || before.value !== lostRun);
        scenarioNote.hidden = !missing();
        auto.hidden = !selected.length || !!before.value;
        for (const f of watchers) f();
      };
      const picks = scenarios.concat(lost.map(id => ({ id }))).map(s => {
        const box = h('input', { type: 'checkbox', value: s.id, checked: selected.includes(s.id),
          'data-act': 'plan-scenario', 'data-scenario': s.id });
        box.addEventListener('change', () => {
          selected = selected.filter(id => id !== s.id);
          if (box.checked) selected.push(s.id);
          this.state.drafts[p + 'scenarios'] = selected;
          // A suggestion gives way to the scenarios. A person's explicit choice stays.
          if ((start.before === undefined || start.suggested) && this.state.drafts[p + 'before'] === undefined) {
            before.value = selected.length ? '' : first;
          }
          say();
          sync();
        });
        const label = s.title ? s.title + ' (' + t(s.state === 'ok' && !s.mustReach?.length ? 'ended well' : FR.scenarioWords[s.state]) + ')'
          : t('{id} (cannot be chosen any more)', { id: s.id });
        return h('label', { class: 'check plan-pick' }, box, h('span', { text: label }));
      });
      before.addEventListener('change', () => {
        this.state.drafts[p + 'before'] = before.value;
        say();
        sync();
      });
      const pick = (kind, item, list) => {
        const box = h('input', { type: 'checkbox', checked: on(kind, item.id, list) });
        box.addEventListener('change', () => {
          this.state.drafts[p + kind + ':' + item.id] = box.checked;
          say();
        });
        return h('label', { class: 'check plan-pick' }, box, h('span', { class: 'tag tag-kind', text: t(kind) }), h('span', { text: item.statement || item.title }), h('span', { class: 'muted', text: item.node.label }));
      };
      const el = h('details', { class: 'rq-diff plan-new', open: this.draft(p + 'open', false) });
      el.addEventListener('toggle', () => {
        this.state.drafts[p + 'open'] = el.open;
      });
      add(el, [summary,
        h('div', { class: 'muted', text: t('Say now what you will look at to decide that this is done. An assistant is told, and can make the run and run the rules and checks itself.') }),
        runs.length || lostRun
          ? h('label', { class: 'plan-row' }, t('Set the change against') + ' ', before)
          : h('div', { class: 'muted', text: t('No run of this version is on record to set the change against.') }),
        lostRun || ineligible.length ? note : null,
        picks.length ? [h('div', { class: 'cap', text: t('Run these scenarios after the change') }), picks, auto, scenarioNote] : null,
        rules.map((r) => pick('rule', r, start.rules)),
        checks.map((c) => pick('check', c, start.checks))]);
      // rules and checks that were named and are not in the store any more: said, since saving leaves them out
      const left = (start.rules || []).filter((id) => !rules.some((r) => r.id === id)).concat((start.checks || []).filter((id) => !checks.some((c) => c.id === id)));
      if (left.length) add(el, h('div', { class: 'muted plan-left', text: t('No longer in the store, and left out when you save:') + ' ' + left.join(', ') }));
      say();
      sync();
      return { el, read, gone, watch: (f) => watchers.push(f) };
    }

    /** Whether the plan block offers the run after the change to be recorded ("Record it…"). */
    planRecords(plan) {
      const kept = plan.items.some((i) => i.kind === 'before' && i.ok);
      const lost = plan.items.some((i) => i.kind === 'change' && i.state === 'lost');
      // nothing a recording would mend: the step is as it was or not found, or the source does not analyse
      return kept && !lost && plan.items.some((i) => i.kind === 'after' && !i.ok && i.state !== 'waiting' && i.state !== 'analysis-failed');
    }

    /**
     * The same form for a request that is already there, with Save and Cancel. One that has no
     * plan yet starts as a new request would, with the run its change is already set against
     * (`effect`), where there is one.
     */
    planEdit(r, plan, effect) {
      const p = 'plan.' + r.id + '.';
      const done = () => {
        this.dropDrafts(p);
        this.actions.draft('plan.edit:' + r.id, false);
      };
      const b = this.state.bundle;
      const content = (r.request || {}).contentDigest;
      const form = this.planForm(p, r.graphVersion, plan
        ? { before: plan.beforeRun || '', scenarios: scenarioIds(plan), entry: r.entry, rules: plan.rules, checks: plan.checks, content }
        : {
          entry: r.entry,
          before: (effect && effect.before && effect.before.runId) || undefined, suggested: true,
          rules: (b.rules || []).map((x) => x.id),
          checks: (b.checks || []).filter((c) => c.node.id !== r.target.id).map((c) => c.id),
          content,
        });
      if (!form) {
        // nothing is left to choose from. A plan that names what is gone can still be taken away.
        return h('div', { class: 'muted' }, t('The store holds no run of the version this was asked on, no rule and no check: there is nothing to name yet.'), ' ',
          plan ? button(t('Remove what was said'), () => {
            done();
            this.actions.planRequest(r.id, { before: null, rules: [], checks: [] });
          }, { act: 'plan-remove', title: t('Only you say what settles a request. With nothing named, the plan is taken away.') }) : null, ' ',
          button(t('Cancel'), done, { act: 'plan-cancel', quiet: true }));
      }
      form.el.open = true;
      const save = button(t('Save'), () => {
        if (form.gone()) return;
        const said = form.read();
        done();
        this.actions.planRequest(r.id, said);
      }, { act: 'plan-save', primary: true, title: t('Only you say what settles a request. With nothing named, the plan is taken away.') });
      // a run that is gone is not saved as chosen, and not dropped either: the person says which
      const sync = () => {
        save.disabled = form.gone();
      };
      form.watch(sync);
      sync();
      return h('div', { class: 'rq-plan editing' }, form.el, h('div', { class: 'row' }, save,
        button(t('Cancel'), done, { act: 'plan-cancel', quiet: true })));
    }

    openItems(items, past = false) {
      return h('div', { class: 'rq-open warn-text' },
        t(past ? 'Open at acceptance' : 'Still open') + ' · ' +
        items.map(i => {
          const words = { scenario: FR.scenarioWords, check: FR.checkWords, rule: FR.ruleWords, change: FR.requestWords }[i.kind];
          const what = { change: 'change request', before: 'Before the change:', after: 'After the change, called the same way:' };
          const why = { unproven: 'the run does not show whether the step was entered',
            removed: 'no longer in the store', damaged: 'damaged scenario', unfit: 'run cannot be used',
            waiting: 'waiting for the change', none: 'no matching run', imported: 'imported run',
            stale: 'run is out of date',
            'other-input': 'Not the same:', 'not-reached': 'The step you asked about was not reached after the change.',
            'no-before': 'The earlier run is missing or unusable.',
            'analysis-failed': 'After the change: the source as it is cannot be analysed, so no run can be said to be a run of it.' };
          return [t(what[i.kind] || i.kind), i.title || i.run || i.like || i.id,
            t(words?.[i.state] || why[i.state] || i.state)].filter(Boolean).join(' ');
        }).join(', '));
    }

    /** Show each requirement and the actions available for it. */
    planBlock(plan, r) {
      const box = h('div', { class: 'rq-plan' + (plan.settled ? ' settled' : '') });
      add(box, h('div', { class: 'cap' }, t('What you said will settle it') + (plan.at ? ' (' + when(plan.at) + ')' : ''), ' ',
        button(t('Change…'), () => this.actions.draft('plan.edit:' + r.id, true), { act: 'plan-change', quiet: true, title: t('Name another run, other rules or other checks') })));
      // read off another graph than the one shown (an earlier version, or the graph of another
      // entry that holds the step too): it is said of the program as it is, and of its own entry
      if (plan.of) add(box, h('div', { class: 'muted plan-of', text: t('As it stands on the current graph of {entry}.', { entry: plan.of.entry }) }));
      const ul = h('ul', { class: 'list tight plan-items' });
      const kept = plan.items.find((i) => i.kind === 'before' && i.ok);
      const records = this.planRecords(plan);
      if (plan.damagedChoices) add(box, h('div', { class: 'warn-text', text: t('The saved scenario choices conflict or are invalid. Revise the plan.') }));
      if (plan.separate) add(box, h('div', { class: 'muted', text: t(scenarioIds(plan).length === 1 ? 'Two runs are needed. The call or starting folder differs.' : 'The comparison needs a separate run. Its call or starting folder differs.') }));
      const bad = { damaged: 1, fail: 1, error: 1, failed: 1, missing: 1, unfit: 1, lost: 1, removed: 1, 'no-before': 1, 'other-input': 1, imported: 1, 'analysis-failed': 1 };
      for (const it of plan.items) {
        const li = h('li', { 'data-scenario': it.kind === 'scenario' ? it.scenario : undefined, class: 'plan-item ' + (it.ok ? 'ok' : bad[it.state] ? 'bad' : 'open') }, h('span', { class: 'plan-mark', text: it.ok ? '✔' : bad[it.state] ? '✘' : '?' }), ' ');
        if (it.kind === 'change') {
          add(li, t({ changed: 'The step changed.', lost: 'The step cannot be found in this graph.', nearby: 'The function around the step changed; the step itself did not.' }[it.state] || 'The step has not changed yet.'));
        } else if (it.kind === 'before') {
          add(li, it.ok
            ? [t('Before the change:') + ' ', it.label ? it.label + ' ' : null, h('code', { text: it.run })]
            : it.state === 'unfit'
              ? [t('The run from before the change, {id}, can no longer be used.', { id: it.run }), it.reason ? h('div', { class: 'muted', text: t(it.reason) }) : null]
              : t('The run from before the change, {id}, is no longer in the store.', { id: it.run }));
          if (plan.beforeScenario) {
            const source = plan.items.find(i => i.kind === 'scenario' && i.scenario === plan.beforeScenario);
            add(li, ' ' + t('from scenario {name}', { name: source?.title || plan.beforeScenario }));
          }
        } else if (it.kind === 'after') {
          const words = {
            recorded: 'After the change, called the same way:', none: 'After the change: no run of this version was called the same way.',
            'other-input': 'After the change: the run that was called the same way did not read the same data as the run from before.',
            failed: 'After the change: the run that was called the same way failed.', 'not-reached': 'After the change: the run that was called the same way ended without reaching this step.',
            unproven: 'After the change: the run does not show whether the step was entered.',
            untraced: 'After the change: the run that was called the same way did not trace the file of this step, so it does not say whether the step ran.',
            imported: 'After the change: the run that was called the same way came in from a file and was not recorded here, so it does not show that this code ran.',
            stale: 'After the change: the source was edited again after the run that was called the same way.',
            'analysis-failed': 'After the change: the source as it is cannot be analysed, so no run can be said to be a run of it.',
            waiting: 'After the change: a run called the same way, once the step has changed.', 'no-before': 'The earlier run is missing or unusable.',
          };
          add(li, [t(words[it.state] || it.state), it.run ? [' ', h('code', { text: it.run })] : null]);
          // what was not the same: a file both read, an input both named
          if ((it.differs || []).length) add(li, h('div', { class: 'muted plan-differs', text: t('Not the same:') + ' ' + it.differs.map((d) => d.name).join(', ') }));
          if ((!scenarioIds(plan).length || plan.separate) && !it.ok && records) {
            add(li, [' ', button(t('Record it…'), () => this.actions.recordLike(kept.run, kept.label), { act: 'plan-record', primary: true, title: t('Runs this flow\'s entry in a terminal, after asking you, called as the run from before the change was, and imports what it records') })]);
          }
        } else if (it.kind === 'scenario') {
          const row = (this.state.bundle.scenarios || []).find(s => s.id === it.scenario);
          const word = it.state === 'removed' ? 'no longer in the store' : it.state === 'damaged' ? 'damaged scenario'
            : it.ok && !it.steps ? 'ended well' : FR.scenarioWords[it.state];
          add(li, [h('span', { class: 'tag tag-kind', text: t('scenario') }), ' ', it.title, ': ', t(word)]);
          const note = text => add(li, h('div', { class: 'muted', text }));
          if (!plan.beforeRun) note(t('No run from before fitted when this scenario was named.'));
          if (it.imported) note(t('The run was handed in from a file. Record the scenario here.'));
          if (it.sourceMoved) note(t('The source changed during the run. Its result is historical.'));
          for (const p of it.problems || []) note(t(FR.scenarioProblems[p.kind], { name: p.name }));
          if (it.state === 'not-known') {
            for (const u of it.notKnown || []) {
              if (u.why === 'changed') note(t('The statement changed. If it is the same step, choose “It is this step” in Runs.') + ' ' + u.label);
              else if (u.why === 'gone') note(t(FR.scenarioUnknown.gone) + ' ' + u.id);
              else note(t('The record cannot tell whether this was entered or only tested.') + ' ' + u.label);
            }
          }
          if (row && !['removed', 'damaged'].includes(it.state)) {
            // An ordinary run can answer the comparison while the scenario still needs a replay.
            const needsReplay = !it.ok && it.state !== 'not-known' && plan.items[0].ok &&
              !plan.items.some(i => i.kind === 'after' && i.state === 'analysis-failed');
            if (!it.problems?.length && ((records && !plan.separate && plan.items.some(i => i.kind === 'after' && (i.replayScenario || i.scenario || plan.scenario) === row.id)) || needsReplay)) {
              add(li, [' ', button(t('Record it…'), () => this.actions.runScenario(row.id, row.title, false), { act: 'plan-record', primary: true })]);
            }
            add(li, [' ', button(t('Show scenario'), () => this.actions.showScenario(row.id), { act: 'plan-show-scenario', quiet: true })]);
          }
        } else {
          const rule = it.kind === 'rule';
          const said = it.state === 'removed' ? t('no longer in the store') : t((rule ? FR.ruleWords : FR.checkWords)[it.state] || it.state);
          add(li, [h('span', { class: 'tag tag-kind', text: t(it.kind) }), ' ', it.title || it.id, ': ', h('span', { class: it.ok ? 'ok-text' : bad[it.state] ? 'warn-text' : 'muted', text: said })]);
          if (it.reason && it.state !== 'unproven') add(li, h('div', { class: 'muted', text: t(it.reason) }));
          if (!it.ok && it.state !== 'removed') {
            add(li, [' ', button(t('Run…'), () => (rule ? this.actions.runRule(it.id, it.title) : this.actions.runCheck(it.id, it.title)), { act: 'plan-run', quiet: true, title: t(rule ? 'Runs your code in a terminal, after asking: twice for each rule, once with each of its two calls' : 'Runs your code in a terminal, after asking, called the way it was when each behaviour was accepted') })]);
          }
        }
        if (it.historical) add(li, h('div', { class: 'muted', text: t('This result is historical because the run can no longer be opened.') }));
        add(ul, li);
      }
      add(box, ul);
      add(box, plan.settled
        ? h('div', { class: 'ok-text', text: t('All of it is there. Look at it, then accept or ask again.') })
        : h('div', { class: 'warn-text', text: t('{n} of {m} still open.', { n: plan.open, m: plan.items.length }) }));
      return box;
    }

    /**
     * What changed on disk beside the steps since the request was handed on: a data file
     * edited, output left behind. None of it is a step, so the graph does not show it.
     */
    filesBlock(disk) {
      if (disk.truncated) return h('div', { class: 'muted', text: t('The project holds too many files to say what changed on disk beside the steps.') });
      // what was not looked at is said: the list claims no more than was compared
      const unread = disk.unreadCount || (disk.unread || []).length;
      const limits = [];
      if (unread) limits.push(h('div', { class: 'warn-text', title: (disk.unread || []).join('\n'), text: t('{n} file(s) or folder(s) could not be read, then or now, and were not compared.', { n: unread }) }));
      if (disk.bySizeAndTime) limits.push(h('div', { class: 'muted small', text: t('{n} large file(s) were compared by size and time only.', { n: disk.bySizeAndTime }) }));
      if (!disk.count) {
        const none = h('div', { class: 'muted', text: t(unread ? 'On disk, nothing differs beside the source the graph reads, in what could be compared.' : 'On disk, nothing differs beside the source the graph reads.') });
        return limits.length ? h('div', { class: 'rq-files' }, none, limits) : none;
      }
      // a file that a run recorded since then wrote says where it came from: the others are the ones to look at
      const by = disk.byRun || {};
      const again = disk.afterRun || {};
      const open = disk.open === undefined ? disk.count : disk.open;
      const runs = {};
      for (const r of this.state.bundle.runs || []) runs[r.runId] = r.label || r.runId;
      const items = [];
      for (const kind of ['added', 'changed', 'removed']) for (const file of disk[kind]) items.push({ kind, file, run: by[file], again: again[file] });
      items.sort((a, b) => (a.run ? 1 : 0) - (b.run ? 1 : 0));
      const ul = h('ul', { class: 'list tight' });
      for (const it of items) {
        add(ul, h('li', { class: it.run ? 'by-run' : null }, h('span', { class: 'tag tag-' + it.kind, text: t(it.kind) }), ' ',
          it.kind === 'removed' ? h('code', { text: it.file }) : h('button', { class: 'link', type: 'button', text: it.file, title: t('Open in editor'), onclick: () => this.actions.openFile(it.file) }),
          it.run ? h('span', { class: 'muted', text: ' ' + t('written by the run {run}', { run: runs[it.run] || it.run }) }) : null,
          it.again ? h('span', { class: 'warn-text', text: ' ' + t('changed again after the run {run} wrote it', { run: runs[it.again] || it.again }) }) : null));
      }
      if (disk.more) add(ul, h('li', { class: 'muted', text: t('and {n} more', { n: disk.more }) }));
      const head = open
        ? t('On disk, {n} file(s) differ that are not steps of the graph', { n: open }) + (disk.count > open ? ' ' + t('(and {m} that recorded runs wrote)', { m: disk.count - open }) : '')
        : t('On disk, only what recorded runs wrote differs: {n} file(s)', { n: disk.count });
      return h('details', { class: 'rq-diff rq-files', open: open > 0 && disk.count <= 8 },
        h('summary', { text: head }), ul, limits,
        h('div', { class: 'muted small', text: t('Since you handed the request on. Not steps, so the graph does not show them.') }));
    }

    /**
     * What the change did to the values: a run from before it against a run
     * from after, and how the graph relates each step that moved to the change.
     */
    effectBlock(eff, id) {
      if (eff.missing) {
        // without a run of the new graph the state already asks for one
        if (eff.missing !== 'before') return null;
        return h('div', { class: 'muted', text: t('What the change did to the values cannot be shown: no run of the graph you asked on is on record.') });
      }
      const n = eff.moved.length + (eff.more || 0);
      // open by itself while the list is short; once the reader has opened or closed it, it stays as they left it
      const box = h('details', { class: 'rq-diff rq-effect', open: this.draft('fx.open:' + id, n <= 8) });
      box.addEventListener('toggle', () => {
        this.state.drafts['fx.open:' + id] = box.open;
      });
      // nothing set against anything is not the same as nothing having changed
      const blind = !n && !eff.counts.same;
      const vague = eff.counts.notComparable || 0;
      // agreement is said of what could be compared: with steps that could not, it is not "every step"
      add(box, h('summary', { text: n ? t('In a run, {n} step(s) recorded other values and {same} the same', { n, same: eff.counts.same })
        : blind ? t('The two runs have no step whose values can be compared')
          : vague ? t('In a run, {same} step(s) recorded the same values as before and {n} could not be compared', { same: eff.counts.same, n: vague })
            : t('In a run, every step recorded the same values as before') }));
      const name = (run) => run.label || run.runId;
      add(box, h('div', { class: 'muted' }, t('{a} (before) against {b} (after)', { a: name(eff.before), b: name(eff.after) }), ' ',
        button(t('Compare on the graph'), () => this.actions.compare(eff.before.runId, eff.after.runId), { quiet: true, title: t('Shows what both runs recorded on the cards, and where they first differ') })));
      const warn = (text) => add(box, h('div', { class: 'warn-text', text }));
      if (eff.stale) warn(t('The later run used earlier source or the source changed during recording. Record it again.'));
      if (!eff.sameCall) {
        const how = (eff.callDiffers || []).map((d) => (d.kind === 'file' ? t('the file {name} they read had other content', { name: d.name }) : d.name + ': ' + String(d.before) + ' → ' + String(d.after))).join('; ');
        warn(t('The two runs were not started the same way, so some of this may come from the input.') + (how ? ' (' + how + ')' : ''));
      }
      if (eff.status.after !== 'ok') warn(t('The run after the change failed.') + (eff.error ? ' ' + eff.error : ''));
      if (blind) warn(t('No step was observed by both runs with values that can be compared: these two runs say nothing about what the change did.'));
      else if (!n) warn(t(vague ? 'Where the two runs can say, the change does not show in this call. They do not say that nothing changed.' : 'The change does not show in this call.'));
      if (vague) add(box, h('div', { class: 'muted', text: t('{n} step(s) could not be compared: not enough of them was recorded.', { n: vague }) }));
      // other requests carried out between the same two runs: the runs cannot tell them apart
      const others = {};
      for (const o of eff.together || []) others[o.id] = o;
      const whose = (ids) => (ids || []).map((id) => (others[id] ? '“' + others[id].content + '” (' + others[id].label + ')' : id)).join('; ');
      if ((eff.together || []).length) {
        add(box, h('div', { class: 'muted fx-together', title: whose(eff.together.map((o) => o.id)) },
          t('{n} other request(s) changed steps between these two runs. The runs cannot tell the changes apart; the graph can, where it leads to a step from one and not from the other.', { n: eff.together.length })));
      }
      const about = eff.target && {
        same: 'The step you asked about recorded the same values in both runs.',
        'not-observed': 'Neither run observed the step you asked about.',
        'only-before': eff.target.gone ? 'The step you asked about is no longer in the graph.'
          : eff.target.unproven ? 'After the change: the run does not show whether the step was entered.'
          : eff.target.untraced ? 'The step you asked about was observed before the change. The run after it did not record that part of the program, so whether it ran is not known.'
            : 'The step you asked about was not reached after the change.',
        'not-comparable': 'What the step you asked about recorded cannot be compared between the two runs: they do not say what the change did to it.',
      }[eff.target.state];
      if (about && (n || eff.target.state === 'not-comparable')) warn(t(about));
      const words = { target: 'asked about', changed: 'changed', elsewhere: 'not explained', other: 'other request' };
      const tips = {
        target: 'The step you asked about',
        changed: 'Its code changed too',
        follows: 'The graph leads here from a changed step: it takes values from it, is inside it, or holds it',
        elsewhere: 'The graph shows no way from the change to this step. Data flow is by variable name inside one function, so look before taking it for a side effect.',
        other: 'The graph leads here from the step of another request, and not from the one this request is about:',
        theirs: 'This step was changed for another request:',
        also: 'Another request leads here too:',
      };
      const rows = (list, into) => {
       let where = null;
       let ul = null;
       for (const m of list) {
        const key = (m.in || '') + '|' + (m.file || '');
        if (key !== where) {
          where = key;
          add(into, h('div', { class: 'cap fx-in' }, t('in'), ' ', h('code', { text: m.in || '?' }), h('span', { class: 'muted', text: ' ' + (m.file || '').split('/').pop() })));
          ul = h('ul', { class: 'list tight' });
          add(into, ul);
        }
        const li = h('li', { class: 'fx fx-' + m.relation });
        // a tag only where it says something: most steps simply follow from the change
        const tip = m.relation === 'other' ? t(tips[m.theirStep ? 'theirs' : 'other']) + ' ' + whose(m.by) : t(tips[m.relation]);
        if (m.relation !== 'follows') add(li, [h('span', { class: 'tag rel-' + m.relation, text: t(words[m.relation]), title: tip }), ' ']);
        add(li, !m.gone && this.model.node(m.id) ? this.nodeLink(m.id, m.label) : h('code', { text: m.label }));
        if (m.relation === 'follows') li.title = t(tips.follows);
        // it follows from this change, and from another request's as well: not this change alone
        if ((m.also || []).length) add(li, h('span', { class: 'fx-also', text: ' +' + m.also.length, title: t(tips.also) + ' ' + whose(m.also) }));
        // changed for another request too: what it recorded is not this change alone
        if (m.theirStep && m.relation !== 'other') add(li, h('span', { class: 'fx-also', text: ' ✎', title: t(tips.theirs) + ' ' + whose(m.also || m.by) }));
        // a run that did not record that part of the program cannot say the step did not run
        if (m.state === 'only-before') add(li, h('span', { class: 'muted', text: ' ' + t(m.unproven ? 'observed before, entry unknown after' : m.untraced ? 'observed before; the run after did not record it' : 'reached before, not after') }));
        if (m.state === 'only-after') add(li, h('span', { class: 'muted', text: ' ' + t(m.unproven ? 'observed after, entry unknown before' : m.untraced ? 'observed after; the run before did not record it' : 'reached after, not before') }));
        for (const v of m.values) {
          if (v.later && (v.before === null || v.before === undefined)) {
            add(li, h('div', { class: 'fx-val' }, h('span', { class: 'fx-name', text: v.name }), ' ',
              h('span', { class: 'muted', text: t('the same the first time; it differs in a later execution, of which no value was kept') })));
            continue;
          }
          add(li, h('div', { class: 'fx-val' }, h('span', { class: 'fx-name', text: v.name }), ' ',
            h('span', { class: 'fx-a', text: v.before === null ? '—' : v.before }), ' → ', h('span', { class: 'fx-b', text: v.after === null ? '—' : v.after }),
            v.later ? h('span', { class: 'muted', text: ' ' + t('(a later execution; the first time both recorded the same)') }) : null,
            v.beyond ? h('span', { class: 'muted', text: ' ' + t(v.beyond === 'elements' ? '(the same shape and range: the elements differ)' : '(they differ in a part the recorder did not keep)') }) : null));
        }
        if (m.moreValues) add(li, h('div', { class: 'muted', text: t('and {n} more', { n: m.moreValues }) }));
        add(ul, li);
       }
      };
      // what this change did first; what other requests moved, and this one did not, folded away under it
      const foreign = eff.moved.filter((m) => m.relation === 'other');
      rows(eff.moved.filter((m) => m.relation !== 'other'), box);
      if (eff.more) {
        // the ones left out, said as what they are
        const kinds = { target: 'the step you asked about', changed: 'whose code changed too', follows: 'that follow from the change', elsewhere: 'that the graph does not explain', other: 'that another request moved' };
        const parts = Object.keys(eff.moreBy || {}).map((k) => eff.moreBy[k] + ' ' + t(kinds[k] || k));
        add(box, h('div', { class: 'muted', text: parts.length ? t('and {n} more:', { n: eff.more }) + ' ' + parts.join(', ') : t('and {n} more that follow from the change', { n: eff.more }) }));
      }
      if (eff.counts.elsewhere) warn(t('{n} of them the graph does not explain: nothing it shows leads there from the change. Look at each.', { n: eff.counts.elsewhere }));
      else if (n > foreign.length) add(box, h('div', { class: 'ok-text', text: t(foreign.length ? 'The graph leads from this change to every one of these.' : 'The graph leads from the change to every one of them.') }));
      if (foreign.length) {
        const fold = h('details', { class: 'fx-foreign', open: this.draft('fx.other:' + id, false) });
        fold.addEventListener('toggle', () => {
          this.state.drafts['fx.other:' + id] = fold.open;
        });
        add(fold, h('summary', { text: t('{n} more step(s) moved that the graph leads to from another request\'s change, and not from this one', { n: eff.counts.other }) }));
        rows(foreign, fold);
        add(box, fold);
      }
      if (eff.result) {
        if (eff.result.kind === 'exit') add(box, h('div', { class: 'muted', text: t('Script exit codes') + ' ' + eff.result.before + ' → ' + eff.result.after }));
        else if (eff.result.state === 'same') add(box, h('div', { class: 'muted', text: t('The result is the same.') }));
        else if (eff.result.state === 'not-comparable') add(box, h('div', { class: 'muted', text: t('The two results cannot be compared.') + (eff.result.reason ? ' (' + eff.result.reason + ')' : '') }));
        else add(box, h('div', { class: 'fx-val' }, h('span', { class: 'fx-name', text: t('The result differs:') }), ' ', h('span', { class: 'fx-a', text: String(eff.result.before) }), ' → ', h('span', { class: 'fx-b', text: String(eff.result.after) })));
      }
      add(box, h('div', { class: 'muted small', text: t('Two recorded runs, one call: what moved for this input, not for every input.') }));
      return box;
    }

    /** A request a separate coding agent can act on; the edit itself happens outside this tool. */
    changeRequest(id, text, plan) {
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
      if (plan && (scenarioIds(plan).length || plan.before || plan.rules.length || plan.checks.length)) {
        const named = (list, id) => (list || []).find((x) => x.id === id) || {};
        lines.push('', 'What the person will look at to decide that this is done:');
        for (const id of scenarioIds(plan)) lines.push('- Scenario item ' + id + ' (flowreview_record.py --scenario ' + id + ').');
        if (plan.before && scenarioIds(plan).length) lines.push('- Compare against ' + plan.before + '. If no scenario has its call and starting folder, also run flowreview_record.py --like ' + plan.before + '.');
        else if (plan.before) lines.push('- A run after the change, called as run `' + plan.before + '` was (`flowreview_record.py --like ' + plan.before + '`), set against that run.');
        for (const rid of plan.rules) lines.push('- Rule `' + rid + '` must hold: ' + (named(b.rules, rid).statement || named(b.rules, rid).title || ''));
        for (const cid of plan.checks) lines.push('- Check `' + cid + '` must still pass: ' + (named(b.checks, cid).statement || named(b.checks, cid).title || ''));
      }
      lines.push('', 'Edit the source in the normal way; leave the .flowreview folder alone.',
        'After the edit the flow is re-analyzed and the change is shown against ' + (base ? 'baseline ' + base.graphVersion : 'the previous graph') +
        ' as "implementation changed, behavior not yet verified" until a run of the new version is imported.');
      return lines.join('\n');
    }

    recordRow(r, withTarget) {
      if (r.kind === 'request') return this.requestRow(r, withTarget);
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
      const out = [h('div', { class: 'row' },
        button(t('Record a run…'), () => this.actions.recordRun(), { primary: true, title: t('Runs this flow\'s entry under the recorder in a terminal, after asking you, and imports what it records') }),
        button(t('Import run record…'), () => this.actions.importRun(), { quiet: true }))];
      const scenarios = state.bundle.scenarios || [];
      // records of scenarios.json that the model could not read: left where they are, and said
      const damaged = state.bundle.scenariosDamaged || [];
      // the ways to run it that were kept come first: they are what is run again after a change.
      // A scenario carries its own call, so it is listed, and can be run, with no run record in the store.
      if (scenarios.length || damaged.length) {
        const body = [];
        if (scenarios.length) {
          body.push(h('p', { class: 'muted', text: t('A scenario runs the entry again the way a run was made. It says whether the steps it is kept for were reached, not whether they are right.') }));
          body.push(h('p', { class: 'muted', text: t('Each row lists what the recorder could watch. It hears Python open files and list folders. It cannot tell what a library read by other means.') }));
          body.push(h('ul', { class: 'list records' }, scenarios.map((s) => this.scenarioRow(s))));
        }
        if (damaged.length) {
          const note = h('div', { class: 'warn-text sc-damaged' }, damaged.length === 1 ? t('1 record of scenarios.json is damaged and is not shown.') : t('{n} records of scenarios.json are damaged and are not shown.', { n: damaged.length }));
          // each by its place in the file and, when it has one, its id; what is wrong with it is the model's sentence
          for (const d of damaged) add(note, h('div', { class: 'muted small', text: '[' + d.index + ']' + (typeof d.id === 'string' && d.id ? ' ' + d.id.slice(0, 60) : '') + ': ' + FR.scenarioDetail(d.problem || '') }));
          body.push(note);
        }
        out.push(section(t('Scenarios: ways to run it that you kept'), body, { count: scenarios.length || null }));
      }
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
        const li = h('li', { class: 'run' + (state.runId === r.runId ? ' on' : ''), 'data-run': r.runId });
        const of = r.scenario ? scenarios.find((s) => s.id === r.scenario) : null;
        // a scenario run that was allowed on files that were not as kept (the run record notes which)
        const notAsKept = Array.isArray(r.changedInputs) ? r.changedInputs.filter((p) => p && p.name) : [];
        const tagTitle = [of ? of.title : r.scenario, notAsKept.length ? t('on files that were not as kept: {names}', { names: notAsKept.map((p) => p.name).join(', ') }) : null].filter(Boolean).join('\n');
        add(li, h('div', { class: 'record-head' }, h('span', { class: 'mark observed' }), h('strong', { text: r.label || r.runId }), r.status !== 'ok' ? h('span', { class: 'tag tag-removed', text: t('failed') }) : null,
          r.origin === 'import' ? h('span', { class: 'tag', text: t('imported record') }) : null,
          // a check or a rule run again, not a run you set up
          r.madeFor ? h('span', { class: 'tag tag-kind', text: t(r.madeFor.kind === 'rule' ? 'a rule run again' : r.madeFor.kind === 'beside' ? 'the version before a change' : 'a check run again') }) : null,
          r.scenario || notAsKept.length ? h('span', { class: 'tag tag-kind', title: tagTitle, text: notAsKept.length ? t('a scenario run, on changed files') : t('a scenario run') }) : null));
        add(li, h('div', { class: 'muted', text: [r.runId, when(r.startedAt), r.observations + ' ' + t('steps'), r.durationMs !== null && r.durationMs !== undefined ? fmtMs(r.durationMs) : null].filter(Boolean).join(', ') }));
        const acts = h('div', { class: 'row actions' });
        const showing = state.runId === r.runId && !state.comparison;
        if (r.applies) add(acts, button(showing ? t('Hide') : t('Show on graph'), () => this.actions.setRun(showing ? null : r.runId, true), { quiet: showing, primary: !showing }));
        else if (r.graphVersion) add(acts, button(t('Open its graph') + ' ' + r.graphVersion, () => this.actions.openVersion(r.graphVersion, { runId: r.runId }), { quiet: true }));
        add(acts, button(t('Copy'), () => this.actions.copy('[[fr:run:' + r.runId + ']]'), { quiet: true, title: '[[fr:run:' + r.runId + ']]' }));
        // the way a run was made can be kept under a name: of a run of this graph that somebody set up,
        // that ended well and whose call can be made again; not one that is a scenario already. A run
        // made by a scenario that is no longer in the store is not one: keeping it is the way to have it again
        const keepable = r.applies && r.mine !== false && r.status === 'ok' && !r.madeFor && r.replayable !== false
          && !of && !scenarios.some((s) => s.basis && s.basis.run === r.runId);
        const keeping = keepable && this.draft('sc.new:' + r.runId, false);
        if (keepable && !keeping) add(acts, button(t('Keep as a scenario…'), () => this.actions.draft('sc.new:' + r.runId, true), { act: 'sc-keep', quiet: true, title: t('Keeps the way this run was made, under a name, to be run again the same way: its call, the folder it was started in and its input files') }));
        add(li, acts);
        if (keeping) add(li, this.scenarioForm(r));
        if (!r.graphVersion && r.link) add(li, h('div', { class: 'warn-text', text: r.link.reason }));
        const arts = r.artifacts || [];
        if (arts.length) {
          const al = h('div', { class: 'arts' }, h('span', { class: 'muted', text: t('Kept products') + ': ' }));
          for (const a of arts) add(al, a.available === false ? h('span', { class: 'gone', text: a.name + ' (' + t('missing') + ')', title: a.resolvedPath || a.path }) : h('button', { class: 'link small', type: 'button', text: a.name, title: a.resolvedPath || a.path, onclick: () => this.actions.openFile(a.resolvedPath || a.path) }));
          add(li, al);
        }
        // the files the run opened, as far as the recorder heard them
        const fl = r.files;
        const names = (label, list, extra, plain) => {
          if (!list.length && !extra) return;
          const el = h('div', { class: 'arts run-files' }, h('span', { class: 'muted', text: t(label) + ': ' }));
          for (const file of list.slice(0, 8)) add(el, plain ? h('span', { class: 'small', text: file }) :
            h('button', { class: 'link small', type: 'button', text: file, title: t('Open in editor'), onclick: () => this.actions.openFile(file) }));
          if (list.length > 8) add(el, h('span', { class: 'muted', text: ' ' + t('and {n} more', { n: list.length - 8 }) }));
          if (extra) add(el, h('span', { class: 'muted', title: extra.title, text: ' ' + extra.text }));
          add(li, el);
        };
        if (fl) {
          const out = (fl.outside || {}).written || [];
          names('Files read', fl.read || [], null);
          names('Files written', fl.written || [], out.length ? { text: t((fl.written || []).length ? 'and {n} outside the project' : '{n} outside the project', { n: out.length }), title: out.join('\n') } : null);
          if (Array.isArray(fl.absent)) names('Files not found', fl.absent, null, true);
          names('Folders listed', Object.keys(fl.listed || {}), null, true);
          names('Code loaded outside the graph', Object.keys(fl.code || {}), null, true);
          for (const [n, label] of [[fl.moreRead, 'Additional reads not listed'], [fl.unwatched, 'Files not watched'],
            [fl.moreListed, 'Additional folders not listed'], [fl.moreCode, 'Additional code files not listed']]) {
            if (n > 0) add(li, h('div', { class: 'muted small', text: t(label) + ': ' + n }));
          }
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

    /**
     * A way to run the entry that a person kept (scenarios.py): its call, the steps it is kept
     * to reach with what its last run did of each, and whether it can be run now. The row says
     * what the model says and no more: a step the last run cannot be judged by is marked as not
     * known, with the reason; what is watched is said with what is not; a last run on files that
     * were not as kept is said to be one. A scenario of before these were recorded draws as it did.
     */
    scenarioRow(s) {
      const must = s.mustReach || [];
      const last = s.lastRun;
      // A damaged result can have an empty list of misses without a single recorded hit.
      if (s.state === 'ok' && (!last || last.status !== 'ok' || last.changedInputs?.length ||
          last.notReached?.length || last.notKnown?.length ||
          must.some((m) => m.lost || m.changed || !last.reached?.includes(m.id)))) {
        s = Object.assign({}, s, { state: 'incomplete' });
      }
      // only a run of the program as it is says what was reached: after an edit that is not known
      const known = !!last && s.state !== 'stale' && s.state !== 'not-run';
      const cls = { ok: 'pass', 'not-reached': 'not-reached', failed: 'error', stale: 'stale', 'not-known': 'not-comparable', 'other-files': 'stale' }[s.state] || 'not-run';
      const word = s.state === 'ok' && !must.length ? 'ended well' : FR.scenarioWords[s.state] || 'incomplete run record';
      const li = h('li', { class: 'record kept scenario sc-' + s.state, 'data-scenario': s.id });
      add(li, h('div', { class: 'record-head' }, h('span', { class: 'mark human' }), h('span', { class: 'tag tag-kind', text: t('scenario') }),
        h('span', { class: 'tag ck-state ck-' + cls, text: t(word) }),
        h('span', { class: 'muted', text: who((s.basis || {}).by) + ', ' + when((s.basis || {}).at) })));
      add(li, h('div', { class: 'record-text', text: s.title }));
      const meta = h('div', { class: 'record-meta' });
      add(meta, h('div', { class: 'mono sc-call', text: callText(s.entry, s.call) }));
      if (s.cwd) add(meta, h('div', { class: 'muted', text: t('Started in the folder {dir}', { dir: s.cwd }) }));
      const inputs = Object.keys(s.inputs || {});
      // Named paths start in the run's folder. The host opens paths from the project root.
      const fromRoot = (path) => !s.cwd || /^(?:[a-z]:|[\\/])/i.test(path) ? path : s.cwd.replace(/\/+$/, '') + '/' + path;
      if (inputs.length) {
        const al = h('div', { class: 'arts' }, h('span', { class: 'muted', text: t('Inputs') + ': ' }));
        for (const name of inputs) {
          const given = s.inputs[name] || {};
          // an input can be a word (`--input mode=fast`): said as it was given, not as a file to open
          // ... or a folder (`--input captures=captures`): named, and not offered as a file to open
          if (given.path && given.folder) add(al, h('span', { class: 'small sc-word', title: name, text: given.path.replace(/\/*$/, '/') }));
          else if (given.path) add(al, h('button', { class: 'link small', type: 'button', text: given.path, title: name, onclick: () => this.actions.openFile(fromRoot(given.path)) }));
          else add(al, h('span', { class: 'small sc-word', text: name + '=' + (given.value === undefined ? t('unknown') : given.value) }));
        }
        add(meta, al);
      }
      // what its "can be run as it was" rests on, as far as the record of that run goes: the files the
      // run was heard to open, each looked at again; the files it looked for and did not find; the
      // folders it listed; and, said with them, what it read or listed that is not watched.
      // An input too large to read each time the flow is shown is taken by its size, and that is said
      const reads = s.reads || {};
      const watched = Object.keys(reads).filter((name) => reads[name] !== null);
      const absent = Object.keys(reads).filter((name) => reads[name] === null);
      const folders = Object.keys(s.folders || {});
      const more = s.unwatched > 0 ? s.unwatched : 0;
      const moreFolders = s.unwatchedFolders > 0 ? s.unwatchedFolders : 0;
      const says = [];
      if (s.listened === false) {
        says.push(t('The run was not listened to: no file is watched.'));
      } else {
        if (watched.length) says.push(watched.length === 1 ? t('Watches 1 file the run opened in the project.') : t('Watches {n} files the run opened in the project.', { n: watched.length }));
        else if (!more) says.push(t('No files are watched for changes to their contents.'));
        // The same count includes missing paths past the limit. Those files were never read.
        if (more) says.push(more === 1 ? t('1 file path is not watched.') : t('{n} file paths are not watched.', { n: more }));
        if (absent.length) says.push(absent.length === 1 ? t('Looks for 1 file that was not there.') : t('Looks for {n} files that were not there.', { n: absent.length }));
        if (folders.length) says.push(folders.length === 1 ? t('Watches 1 folder the run listed.') : t('Watches {n} folders the run listed.', { n: folders.length }));
        if (moreFolders && folders.length) says.push(moreFolders === 1 ? t('1 more is not watched.') : t('{n} more are not watched.', { n: moreFolders }));
        else if (moreFolders) says.push(moreFolders === 1 ? t('1 folder the run listed is not watched.') : t('{n} folders the run listed are not watched.', { n: moreFolders }));
      }
      const some = (list, n, by) => list.slice(0, n).join(by) + (list.length > n ? by + '…' : '');
      // sentences in a row: with a space between them, where the language writes one
      add(meta, h('div', { class: 'muted sc-watched', text: says.join(FR.language && FR.language() === 'zh' ? '' : ' '),
        title: [watched.length ? some(watched, 40, '\n') : null, absent.length ? t('Was not there') + ': ' + some(absent, 20, ', ') : null,
          folders.length ? t('Folders') + ': ' + some(folders, 20, ', ') : null].filter(Boolean).join('\n') }));
      const bySize = ((s.readiness && s.readiness.bySize) || []).map((name) => ((s.inputs || {})[name] && s.inputs[name].path && s.inputs[name].path !== name ? name + ' (' + s.inputs[name].path + ')' : name));
      if (bySize.length) {
        add(meta, h('div', { class: 'muted sc-by-size', title: t('Over 1 MB: it is not read again each time the flow is shown. Before a run the recorder reads it, and refuses if it is not what it was.'),
          text: t('Of the size it was, and not read again: {names}', { names: bySize.join(', ') }) }));
      }
      if (must.length) {
        const ul = h('ul', { class: 'list tight plan-items sc-reach' });
        // a step the last run could not be judged by: it is no longer in that run's graph, or the
        // statement there is another one than was kept. Neither reached nor missed, and the mark says why
        const unknown = Object.create(null);
        for (const u of last?.notKnown || []) if (u && u.id) unknown[u.id] = u;
        const where = (x) => (x.file || '') + (x.line === undefined || x.line === null ? '' : ':' + x.line);
        for (const m of must) {
          const here = !m.lost && this.model.node(m.id);
          const previous = unknown[m.id];
          const u = known && previous;
          const hit = known && !u && here && !m.changed && (last.reached || []).includes(m.id);
          const miss = known && !u && here && !m.changed && (last.notReached || []).includes(m.id);
          const reached = hit && !miss;
          const missed = miss && !hit;
          const unproven = previous?.why === 'unproven';
          const why = !u ? undefined : unproven ? t('The record cannot tell whether this was entered or only tested.')
            : u.why === 'changed' ? t(FR.scenarioUnknown[u.reached ? 'reached' : 'missed'], { label: u.label || '', where: where(u) }) : t(FR.scenarioUnknown.gone);
          // and against the graph as it is now: the step is gone from it, or is another statement there
          const now = m.lost ? h('span', { class: 'warn-text', text: t('is no longer in the graph') })
            : !here ? h('span', { class: 'warn-text', text: t('is not in this graph') })
              : m.changed ? h('span', { class: 'warn-text', title: m.now ? t('It is now `{label}` ({where})', { label: m.now.label || '', where: where(m.now) }) : undefined, text: t('the statement there is no longer the one that was kept') })
                : null;
          const row = h('li', { 'data-step': m.id, class: 'plan-item sc-step ' + (reached ? 'ok' : missed ? 'bad' : 'open') }, h('span', { class: 'sc-name' }, h('span', { class: 'plan-mark', title: why, text: reached ? '✔' : missed ? '✘' : '?' }), ' ',
            here ? this.nodeLink(m.id, m.label) : h('code', { text: m.label })), now ? [' ', now] : null);
          if (u?.why === 'changed' && m.changed) add(row, h('span', { class: 'muted small', text:
            t(u.reached ? 'The last run reached the statement that is there now.' : 'The last run did not reach the statement that is there now.') }));
          if (unproven) add(row, h('span', { class: 'muted small', text:
            t('The record cannot tell whether this was entered or only tested.') + ' ' +
            t('Put a statement on its own line in the arm, or keep the scenario for a step inside or after it.') }));
          if (!m.lost && (m.changed || previous?.why === 'changed')) {
            add(row, button(t('It is this step'), () => this.actions.scenarioStep(s.id, m.id, 'accept', m.replacement), {
              act: 'sc-accept', quiet: true, title: t('The statement here now becomes the step this scenario must reach. Its last run is read again.') }));
          }
          if (m.changed || m.lost || unproven) {
            add(row, button(t('Forget this step'), () => this.actions.scenarioStep(s.id, m.id, 'drop'), { act: 'sc-drop', quiet: true }));
          }
          add(ul, row);
        }
        add(meta, [h('div', { class: 'muted', text: t('Kept to reach') + ':' }), ul]);
      } else {
        add(meta, h('div', { class: 'muted', text: t('Kept as a way to run: no step is named that it must reach.') }));
      }
      if (last && s.state === 'failed' && last.error) add(meta, h('div', { class: 'warn-text mono', text: last.error }));
      // what it needs, looked at without running anything: a file gone, a file that is not what it was,
      // a file it looked for that is there now, a folder that holds other names
      const problems = (s.readiness && s.readiness.problems) || [];
      const said = FR.scenarioProblems;
      // a named input is said by its name and its path; when the run also read that file, the
      // file is not said a second time under "a file it read"
      const pathOf = (p) => (/^input-/.test(p.kind) && (s.inputs || {})[p.name] ? s.inputs[p.name].path : null);
      const named = new Set(problems.map(pathOf).filter(Boolean).map(fromRoot));
      const shown = problems.filter((p) => !(/^file-/.test(p.kind) && named.has(p.name)));
      for (const p of shown.slice(0, 6)) {
        const path = pathOf(p);
        const label = p.kind === 'input-missing' && p.was === 'folder' ? 'An input folder is not there: {name}' : said[p.kind];
        add(meta, h('div', { class: 'warn-text sc-problem' }, t(label || p.kind + ': {name}', { name: path && path !== p.name ? p.name + ' (' + path + ')' : p.name }),
          /-(changed|appeared)$/.test(p.kind) && p.was && p.now ? h('div', { class: 'muted small', text: FR.scenarioDetail(p.was) + ' → ' + FR.scenarioDetail(p.now) }) : null));
      }
      if (shown.length > 6) add(meta, h('div', { class: 'muted', text: t('and {n} more', { n: shown.length - 6 }) }));
      if (last) {
        // a run that was allowed on files that were not as kept says which: it does not speak for the scenario as kept
        const other = Array.isArray(last.changedInputs) ? last.changedInputs.filter((p) => p && p.name) : [];
        add(meta, h('div', { class: 'muted sc-last', title: other.length ? other.map((p) => p.name + (p.was && p.now ? ': ' + FR.scenarioDetail(p.was) + ' → ' + FR.scenarioDetail(p.now) : '')).join('\n') : undefined,
          text: t('Last run') + ': ' + when(last.at) + ', ' + last.runId
            + (other.length ? ', ' + t('on files that were not as kept: {names}', { names: other.slice(0, 6).map((p) => p.name).join(', ') + (other.length > 6 ? ', …' : '') }) : '') }));
        const code = Object.keys(last.code || {});
        if (code.length) add(meta, h('div', { class: 'muted small', title: code.join('\n'), text: t('Code loaded outside the graph') + ': ' + some(code, 6, ', ') }));
      }
      add(li, meta);
      const acts = h('div', { class: 'row actions' });
      if (s.historical) add(meta, h('div', { class: 'muted', text: t('This result is historical because the run can no longer be opened.') }));
      const off = s.state !== 'ok';
      if (problems.some((p) => /-missing$/.test(p.kind))) {
        add(acts, button(t('Run…'), () => {}, { act: 'sc-run', disabled: true, title: t('Something this way of running needs is not there: it cannot be run as it was kept.') }));
      } else if (problems.length) {
        // not run as if nothing had changed: the reader says that the files as they are now are meant
        add(acts, button(t('Run on the files as they are now…'), () => this.actions.runScenario(s.id, s.title, true), { act: 'sc-run-changed', primary: off, quiet: !off, title: t('Runs it in a terminal, after asking you, though the files it reads are not what they were when it was kept; the run record notes what was not as kept') }));
      } else {
        add(acts, button(t('Run…'), () => this.actions.runScenario(s.id, s.title, false), { act: 'sc-run', primary: off, quiet: !off, title: t('Runs this flow\'s entry in a terminal, after asking you, the way it was kept: the same call, folder and input files, on the source as it is now') }));
      }
      const run = known && !s.historical ? (this.state.bundle.runs || []).find((r) => r.runId === last.runId && r.applies) : null;
      if (run && (this.state.runId !== run.runId || this.state.comparison)) add(acts, button(t('Show its last run'), () => this.actions.setRun(run.runId, true), { act: 'sc-show', quiet: true, title: t('Shows on the graph what that run recorded') }));
      add(acts, button(t('Remove'), () => this.actions.removeScenario(s.id), { act: 'sc-remove', quiet: true }));
      add(li, acts);
      return li;
    }

    /**
     * Under a run: keep the way it was made as a scenario. The steps it is kept to reach are
     * chosen among those the reader selected or pinned on the graph, of the run that is shown
     * there: only of that run is it known here what was reached.
     */
    scenarioForm(r) {
      const state = this.state;
      const forget = () => {
        for (const key of Object.keys(state.drafts)) if (key.indexOf('sc.') === 0 && key.split(':')[1] === r.runId) delete state.drafts[key];
      };
      const box = h('div', { class: 'form sc-new' });
      const title = this.input('sc.title:' + r.runId, { placeholder: t('A name for this way of running it') }, r.label || r.runId);
      add(box, h('div', { class: 'muted', text: t('Keeps the way this run was made, to be run again the same way after the code changes: its call, the folder it was started in and its input files.') }));
      // a record handed in from a file can be kept (it brings a call from elsewhere), and what that makes is said
      if (r.origin === 'import') add(box, h('div', { class: 'muted sc-import', text: t('This run record was handed in from a file: it does not show that the code ran here. The scenario reads "not run yet" until it has been run.') }));
      add(box, h('label', null, t('Name') + ' ', title));
      const ov = state.overlay && state.overlay.applies && state.overlay.runId === r.runId && !state.comparison ? state.overlay : null;
      const picks = [];
      if (ov) {
        const seen = new Set();
        for (const id of Array.from(state.selection || []).concat(Array.from(state.pins || []))) {
          if (seen.has(id)) continue;
          seen.add(id);
          const node = this.model.node(id);
          const o = ov.nodes[id];
          // whatever the run's overlay says was observed is offered: a step, and a group or a stage
          // (the model says of those that they were observed when one of their steps was)
          if (!node || node.kind === 'entry' || !o || o.state !== 'observed' || o.count === 0 || o.unproven) continue;
          const key = 'sc.reach:' + r.runId + ':' + id;
          const check = h('input', { type: 'checkbox', checked: this.draft(key, true) });
          check.addEventListener('change', () => {
            state.drafts[key] = check.checked;
          });
          picks.push({ id, check, label: node.label });
        }
      }
      if (!ov) {
        // by itself: a comparison of two runs gives way, or what this one reached could not be listed here
        add(box, h('div', { class: 'muted sc-how' }, t('Show this run on the graph, then select or pin the steps it is kept to reach: they are listed here. Without any, it is kept as a way to run only.'), ' ',
          button(t('Show on graph'), () => this.actions.setRun(r.runId, true), { quiet: true })));
      } else if (!picks.length) {
        add(box, h('div', { class: 'muted sc-how', text: t('Select or pin, on the graph, the steps this run reached that it is kept for: they are listed here. Without any, it is kept as a way to run only.') }));
      } else {
        add(box, h('div', { class: 'muted', text: t('Kept to reach the steps ticked. A later run of it that does not reach one says so.') }));
        for (const x of picks) add(box, h('label', { class: 'check sc-pick' }, x.check, h('span', { text: x.label })));
      }
      let sent = false;
      add(box, h('div', { class: 'row' },
        button(t('Keep'), () => {
          // one press keeps one scenario: a second press of this same button (a double click, a press
          // while the host is still at it) sends nothing
          if (sent) return;
          const name = String(title.value || '').trim();
          if (!name) {
            title.focus();
            return;
          }
          // what is listed was chosen when the form was drawn: a step that is no longer selected or
          // pinned when "Keep" is pressed is not one the reader is choosing now, and is not sent
          const chosen = new Set(Array.from(state.selection || []).concat(Array.from(state.pins || [])));
          const reach = picks.filter((x) => x.check.checked && chosen.has(x.id)).map((x) => x.id);
          sent = true;
          forget();
          // the form goes with the press, before the host has answered
          this.actions.draft('sc.new:' + r.runId, false);
          this.actions.addScenario({ run: r.runId, title: name, reach });
        }, { act: 'sc-add', primary: true, title: t('Only you can keep a scenario. An assistant can read it and run it.') }),
        button(t('Cancel'), () => {
          forget();
          this.actions.draft('sc.new:' + r.runId, false);
        }, { act: 'sc-cancel', quiet: true })));
      return box;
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
        const heading = cmp.result.a?.type === 'exit' && cmp.result.b?.type === 'exit' ? 'Script exit codes' : 'Final result';
        add(out, [h('div', { class: 'cap', text: t(heading) + ': ' + t(cmp.result.state) }), h('table', { class: 'grid halves' }, h('tr', { class: cmp.result.state === 'different' ? 'differs' : '' }, h('td', { class: 'mono', text: 'A  ' + fmtValue(cmp.result.a) }), h('td', { class: 'mono', text: 'B  ' + fmtValue(cmp.result.b) })))]);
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

  /** A call as a person would write it: a function with its arguments, or a script with its words. */
  function callText(entry, call) {
    call = call || {};
    const show = (v) => {
      const s = JSON.stringify(v);
      return s === undefined ? String(v) : s;
    };
    let text;
    if (Array.isArray(call.argv)) {
      text = [String(entry || '').split('::')[0]].concat(call.argv.map((w) => (/^[\w./:=+-]+$/.test(String(w)) ? String(w) : show(String(w))))).join(' ');
    } else {
      const kw = call.kwargs || {};
      const name = String(entry || '').split('::')[1] || String(entry || '');
      text = name + '(' + (call.args || []).map(show).concat(Object.keys(kw).map((k) => k + '=' + show(kw[k]))).join(', ') + ')';
    }
    return text.length > 320 ? text.slice(0, 319) + '…' : text;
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
