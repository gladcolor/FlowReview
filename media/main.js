// Webview bootstrap: holds UI state, talks to the extension host, and wires
// the canvas, the toolbar and the inspector together.
(function (root) {
  'use strict';
  const FR = root.FR;
  const t = (s, v) => FR.t(s, v);
  const h = FR.h;
  const add = FR.add;

  const vscode = typeof acquireVsCodeApi === 'function' ? acquireVsCodeApi() : { postMessage() {}, setState() {}, getState() { return null; } };
  const saved = vscode.getState() || {};

  const state = {
    bundle: null,
    model: null,
    settings: {},
    // what is open: said by the reader per node (expanded / collapsed), by level, or left to the view;
    // focus: the node shown as a graph of its own, trail: the nodes entered on the way to it
    ui: {
      expanded: new Set(saved.expanded || []), collapsed: new Set(saved.collapsed || []),
      level: saved.level > 0 ? saved.level : null, focus: saved.focus || null, trail: saved.trail || [],
    },
    selection: [],
    selKey: null,
    tab: saved.tab || 'overview',
    // net: a network of cards, placed by their connections and movable by hand
    // rows: the same cards in rows on one axis, long edges in lanes beside them
    // outline: nested boxes, like the source
    layout: saved.layout === 'outline' || saved.layout === 'rows' ? saved.layout : 'net',
    moved: new Map(Object.entries(saved.moved || {})), // network view: node key -> [dx, dy], where the reader dragged it
    // A graph without its edges is only boxes, so the graph view starts with its data flow drawn:
    // bundled (what is kept for later goes along one line per container, see graph.js), not every
    // edge on its own. Before there was bundling, 'all' was the only way to see it: who has that
    // saved from then gets the bundled picture.
    // behavior: a step that has words for what it does shows them first and its code under them; code: as written
    read: saved.read === 'code' ? 'code' : 'behavior',
    wires: saved.wires === 'all' && saved.wv !== 2 ? 'bundle' : saved.wires || (saved.layout === 'outline' ? 'selection' : 'bundle'), // off | selection | bundle | all
    control: saved.control !== false,
    pins: new Set(saved.pins || []), // steps whose recorded values are shown
    values: saved.values === 'all' ? 'all' : 'pinned', // pinned | all (the values panel only)
    valuesPlace: saved.valuesPlace === 'cards' ? 'cards' : 'panel', // panel under the graph | under the cards
    bgr: saved.bgr, // show 3-channel pictures with red and blue swapped; undefined: decided from the code
    dockH: saved.dockH || 248,
    runId: saved.runId || null,
    overlay: null,
    comparison: null,
    search: { q: '', hits: [], idx: -1 },
    marks: null, // { request, ids, idx, gone }: every step that differs from the graph a change was asked on, shown on the graph
    ask: { context: null, checked: null },
    drafts: {},
    failure: null,
    busy: 0,
    view: null,
    entryKey: null,
  };

  // script errors are kept so a probe can report them (and they reach the host log)
  const errors = [];
  window.addEventListener('error', (e) => {
    errors.push(String(e.message || e.error || 'error'));
    post({ type: 'log', text: 'script error: ' + String(e.message) + ' @' + String(e.filename).split('/').pop() + ':' + e.lineno });
  });
  window.addEventListener('unhandledrejection', (e) => {
    errors.push('unhandled rejection: ' + String(e.reason));
  });

  let canvas = null;
  let dock = null;
  let inspector = null;
  let els = {};
  let requestSeq = 0;
  let pendingFocus = null;
  let moveFrom = [0, 0]; // where the step being dragged was when the drag started
  let moveFrame = 0;

  function post(message) {
    vscode.postMessage(message);
  }

  function persist() {
    vscode.setState({
      root: state.settings.root, entry: state.settings.entry, pinnedVersion: state.settings.pinnedVersion || null,
      expanded: Array.from(state.ui.expanded).slice(0, 4000), collapsed: Array.from(state.ui.collapsed).slice(0, 4000),
      level: state.ui.level, focus: state.ui.focus, trail: state.ui.trail.slice(0, 40),
      tab: state.tab, wires: state.wires, wv: 2, control: state.control, layout: state.layout,
      moved: Object.fromEntries(Array.from(state.moved).slice(0, 2000)),
      pins: Array.from(state.pins).slice(0, 500), values: state.values, runId: state.runId,
      valuesPlace: state.valuesPlace, bgr: state.bgr, dockH: state.dockH, read: state.read,
    });
  }

  // change requests that are still open, in the order a request moves through them
  const REQUEST_ORDER = ['asked', 'handed', 'reported', 'lost', 'nearby', 'changed', 'observed'];

  // ---------------------------------------------------------------- decoration
  /**
   * Does this node stand for the steps in it? A stage always does. A loop or
   * a branch does while its card is closed: what its steps take and give is
   * then drawn to the card, so selecting the card has to pick those edges out.
   */
  function standsForItsSteps(node) {
    if (node.kind === 'group') return true;
    if (!(node.children || []).length || !state.view) return false;
    for (const v of state.view.index.values()) if (v.id === node.id && v.open) return false;
    return true;
  }

  function decorations() {
    const model = state.model;
    const diff = model.diff;
    const ov = state.overlay && state.overlay.applies ? state.overlay.nodes : null;
    const cmpRows = new Map();
    if (state.comparison) for (const r of state.comparison.nodes) cmpRows.set(r.node, r);
    const earliest = state.comparison && state.comparison.earliestDifference ? state.comparison.earliestDifference.node : null;
    const selected = new Set(state.selection);
    const up = new Set();
    const down = new Set();
    const related = new Set();
    const flowsOfSel = new Set();
    const upIn = new Set(); // closed containers that hold a step the selection takes data from
    const downIn = new Set();
    for (const id of state.selection) {
      const node = model.node(id);
      if (!node) continue;
      flowsOfSel.add(node.flow);
      related.add(id);
      for (const anc of model.ancestors(id)) related.add(anc);
      // descendants stay bright
      const under = [];
      const stack = (node.children || []).slice();
      while (stack.length) {
        const c = stack.pop();
        under.push(c);
        related.add(c);
        const cn = model.node(c);
        if (cn) for (const g of cn.children || []) stack.push(g);
      }
      // a stage stands for its steps: what they take from outside it, and what they hand on
      const own = standsForItsSteps(node) ? new Set(under.concat([id])) : null;
      for (const sid of own ? under.concat([id]) : [id]) {
        const reach = model.dataReach(sid);
        for (const k of reach.up.near.keys()) {
          if (own && own.has(k)) continue;
          up.add(k);
          related.add(k);
          for (const anc of model.ancestors(k)) { upIn.add(anc); related.add(anc); }
        }
        for (const k of reach.down.near.keys()) {
          if (own && own.has(k)) continue;
          down.add(k);
          related.add(k);
          for (const anc of model.ancestors(k)) { downIn.add(anc); related.add(anc); }
        }
        for (const k of reach.up.far) related.add(k);
        for (const k of reach.down.far) related.add(k);
      }
    }
    const hits = new Set(state.search.hits);
    const current = state.search.idx >= 0 ? state.search.hits[state.search.idx] : null;
    const marked = new Set(state.marks ? state.marks.ids : []);
    const markedNow = state.marks ? state.marks.ids[state.marks.idx] : null;
    const cache = new Map();
    const empty = {};
    return function deco(v) {
      if (!v || !v.id) return v && v.kind === 'callref' ? { dim: false } : empty;
      if (cache.has(v.id)) return cache.get(v.id);
      const n = v.node;
      const d = {};
      if (selected.has(v.id)) d.selected = true;
      if (state.pins.has(v.id)) d.pinned = true;
      if (selected.size && flowsOfSel.has(n.flow) && !related.has(v.id)) d.dim = true;
      if (up.has(v.id) || (!v.open && upIn.has(v.id) && !selected.has(v.id))) d.up = true;
      if (down.has(v.id) || (!v.open && downIn.has(v.id) && !selected.has(v.id))) d.down = true;
      if (diff && diff.nodes[v.id] && diff.nodes[v.id].status !== 'removed') {
        d.diff = diff.nodes[v.id].status;
        const ver = diff.verification && diff.verification[v.id];
        if (ver && ver.state === 'pending') d.pending = true;
      }
      if (ov && n.kind !== 'group') {
        const o = ov[v.id];
        if (o) {
          d.obs = o.unproven ? 'unproven' : o.state;
          d.obsCount = o.count;
          d.obsFailed = o.status === 'failed';
        }
      }
      const row = cmpRows.get(v.id);
      if (row) d.cmp = row.state === 'not-comparable' ? null : row.state;
      if (earliest === v.id) d.earliest = true;
      const recs = model.reviewsByNode.get(v.id);
      if (recs) {
        for (const r of recs) {
          if (r.kind === 'request') {
            // a change asked for here: the card says how far it has got (the furthest of several)
            const st = (state.bundle.requests || {})[r.id];
            const at = st ? REQUEST_ORDER.indexOf(st.state) : -1;
            if (at >= 0 && at >= REQUEST_ORDER.indexOf(d.request || '')) d.request = st.state;
            continue;
          }
          if (r.status === 'confirmed') d.confirmed = (d.confirmed || 0) + 1;
          else if (r.author.indexOf('ai:') === 0) d.ai = (d.ai || 0) + 1;
          else d.notes = (d.notes || 0) + 1;
        }
      }
      // behaviour that was accepted here and kept as a check: how it did when last run
      for (const c of state.bundle.checks || []) {
        if (c.node.id !== v.id) continue;
        const rank = ['pass', 'not-run', 'stale', 'unproven', 'not-reached', 'not-comparable', 'error', 'fail'];
        if (rank.indexOf(c.state) >= rank.indexOf(d.check || 'pass') || !d.check) d.check = c.state;
      }
      // a rule stated on this step: whether it held when its two calls were last made
      for (const r of state.bundle.rules || []) {
        if (r.node.id !== v.id) continue;
        const rank = ['pass', 'not-run', 'stale', 'unproven', 'not-reached', 'not-comparable', 'error', 'fail'];
        if (rank.indexOf(r.state) >= rank.indexOf(d.rule || 'pass') || !d.rule) d.rule = r.state;
      }
      // a stage an assistant proposed is its inference until a person takes it over
      if (n.kind === 'group' && n.author && n.author.indexOf('ai:') === 0) d.aiStage = n.author;
      if (n.certainty === 'unknown') {
        d.unknown = true;
        const why = (n.calls || []).filter((c) => c.resolution === 'dynamic' || c.resolution === 'unresolved').map((c) => c.expr + ': ' + (c.note || c.resolution));
        d.unknownWhy = why.join('\n');
      }
      // a closed node says what is still open inside it: the same at every level
      if (!v.open && v.canToggle) {
        const roll = model.rollup(v.id);
        if (roll.total || roll.confirmed) d.inside = roll;
      }
      if (hits.has(v.id)) d.hit = true;
      if (current === v.id) d.hitCurrent = true;
      if (marked.has(v.id)) d.mark = true;
      if (markedNow === v.id) d.markNow = true;
      cache.set(v.id, d);
      return d;
    };
  }

  // --------------------------------------------------------------------- wires
  function wirePairs(view) {
    if (state.wires === 'off') return [];
    const all = state.wires === 'all' || state.wires === 'bundle'; // the outline has its own gutter for wires: nothing to bundle
    const model = state.model;
    const selected = new Set(state.selection);
    if (state.wires === 'selection' && !selected.size) return [];
    const prefixes = new Map(); // flow id -> [prefix]
    for (const v of view.index.values()) {
      if (v.kind !== 'flowbox') continue;
      if (!prefixes.has(v.flowId)) prefixes.set(v.flowId, []);
      prefixes.get(v.flowId).push(v.prefix);
    }
    if (view.root.kind !== 'flowbox' && view.root.node && !prefixes.has(view.root.node.flow)) prefixes.set(view.root.node.flow, [view.root.prefix]);
    const rep = (prefix, id) => {
      let cur = id;
      while (cur) {
        const v = view.index.get(prefix + cur);
        if (v) return v;
        const n = model.node(cur);
        cur = n ? n.parent : null;
      }
      return null;
    };
    const pairs = [];
    const seen = new Set();
    const consider = (e) => {
      const from = model.node(e.from);
      if (!from) return;
      const cls = selected.has(e.to) ? 'up' : selected.has(e.from) ? 'down' : '';
      if (all && !cls && from.kind === 'entry') return; // parameters: shown on selection
      for (const prefix of prefixes.get(from.flow) || []) {
        const a = rep(prefix, e.from);
        const b = rep(prefix, e.to);
        if (!a || !b || a === b) continue;
        const key = a.key + '|' + b.key;
        if (seen.has(key)) continue;
        seen.add(key);
        const vars = e.vars || [];
        pairs.push({ a, b, cls, label: vars.slice(0, 3).join(', ') + (vars.length > 3 ? ' +' + (vars.length - 3) : '') });
      }
    };
    if (all) {
      for (const e of model.snapshot.edges) if (e.kind === 'data') consider(e);
    } else {
      for (const id of selected) {
        for (const e of model.edgesTo.get(id) || []) if (e.kind === 'data') consider(e);
        for (const e of model.edgesFrom.get(id) || []) if (e.kind === 'data') consider(e);
      }
    }
    return pairs.length > 600 ? pairs.filter((p) => p.cls).concat(pairs.filter((p) => !p.cls).slice(0, 600)) : pairs;
  }

  /**
   * Graph view: which links are drawn, and how. A link carries data, order of
   * execution, or both; it is drawn once, as a data edge when its data is shown.
   */
  function linkStyles(deco) {
    const selected = new Set(state.selection);
    const any = selected.size > 0;
    // the steps of the stages (and closed loops and branches) that are selected: an edge of the stage is theirs
    const staged = new Set();
    for (const id of state.selection) {
      const node = state.model.node(id);
      if (!node || !standsForItsSteps(node)) continue;
      const stack = node.children.slice();
      while (stack.length) {
        const c = stack.pop();
        staged.add(c);
        const cn = state.model.node(c);
        if (cn) for (const g of cn.children || []) stack.push(g);
      }
    }
    return function style(l) {
      let cls = '';
      for (const p of l.pairs) {
        // an edge drawn to a stage is marked for the stage; a step in it has its own edge on top
        const to = staged.has(p[1]) || (!l.lifted && selected.has(p[1]));
        const from = staged.has(p[0]) || (!l.lifted && selected.has(p[0]));
        if (to && from) continue;
        if (to) {
          cls = 'up';
          break;
        }
        if (from) cls = 'down';
      }
      // parameters reach most steps of a function: drawn only for the selected step
      const data = l.pairs.length > 0 && (state.wires === 'all' || state.wires === 'bundle' ? !!cls || !l.param : state.wires === 'selection' ? !!cls : false);
      const ctl = !!l.ctl && state.control;
      if (!data && !ctl) return null;
      const da = deco(l.a);
      const db = deco(l.b);
      return {
        data,
        cls: data ? cls : '',
        observed: ctl && da.obs === 'observed' && db.obs === 'observed',
        dim: data ? any && !cls : !!(da.dim && db.dim),
      };
    };
  }

  /**
   * Graph view with "Values: on cards": give the pinned steps a panel of their
   * recorded values under their card. The default place for values is the
   * panel under the graph (dock.js), which leaves the cards as they are.
   */
  function attachValues(view) {
    const cmp = state.comparison;
    const ctx = { overlay: state.overlay, comparison: cmp, rowsByNode: null, hasRuns: (state.bundle.runs || []).some((r) => r.applies) };
    if (cmp) {
      ctx.rowsByNode = new Map();
      for (const r of cmp.nodes) ctx.rowsByNode.set(r.node, r);
    }
    for (const v of view.index.values()) {
      if (!v.id || v.kind === 'arm' || v.node.kind === 'group') continue;
      if (state.pins.has(v.id)) v.vals = FR.values.panel(v.id, ctx);
    }
  }

  // ---------------------------------------------------------------------- draw
  function draw(opts) {
    if (!state.model) return;
    opts = opts || {};
    let view = FR.buildView(state.model, state.ui);
    if (state.ui.focus && (!view.focus || (opts.reveal && !view.index.has(opts.reveal)))) {
      // the part shown on its own is gone, or what is asked for lies outside it: back to the whole graph
      state.ui.focus = null;
      state.ui.trail = [];
      view = FR.buildView(state.model, state.ui);
      opts.fit = true;
    }
    state.view = view;
    const graph = state.layout !== 'outline';
    if (graph && state.valuesPlace === 'cards') attachValues(view);
    const exact = new Set(state.selection); // the selected steps show their own edges, from step to step
    // every edge on its own only when asked for: otherwise what has to pass a row goes along one line
    const bus = state.wires !== 'all';
    const read = state.read;
    const lay = graph ? FR.graphLayout(view, state.model, state.layout === 'net' ? { free: true, moved: state.moved, exact, bus, read } : { exact, bus, read }) : FR.layout(view.root);
    const deco = decorations();
    canvas.render(view, lay, deco, graph ? null : wirePairs(view), graph ? linkStyles(deco) : null);
    els.canvas.classList.toggle('no-control', !state.control);
    els.canvas.classList.toggle('bundled', graph && state.wires === 'bundle');
    if (opts.moving) return; // a step is being dragged: only the picture changes
    dock.render();
    dock.follow();
    canvas.top = graph ? 30 : 0; // room for the line that says where this graph is
    if (opts.fit) canvas.fit();
    else if (opts.keepFit && canvas.auto !== null) canvas.fit(canvas.auto); // still fitted: stay so while the graph grows
    if (opts.reveal) canvas.reveal(opts.reveal, opts.center);
    renderCrumbs();
    renderToolbar();
    renderBanner();
    if (!opts.keepInspector) inspector.render();
    persist();
  }

  function keyFor(id) {
    if (!state.view) return null;
    if (state.selKey && state.view.index.has(state.selKey) && state.view.index.get(state.selKey).id === id) return state.selKey;
    const keys = state.view.byId.get(id);
    return keys && keys.length ? keys[0] : null;
  }

  /**
   * Values come from a run. If the reader asks for values while no run is
   * shown, show the most recent run that belongs to this graph version.
   * Returns true when it asked the host for one.
   */
  function runForValues() {
    if (state.runId || state.comparison) return false;
    const runs = (state.bundle.runs || []).filter((r) => r.applies);
    if (!runs.length) return false;
    runs.sort((a, b) => String(b.startedAt || b.importedAt || '').localeCompare(String(a.startedAt || a.importedAt || '')));
    state.runId = runs[0].runId;
    state.overlay = null;
    post({ type: 'overlay', runId: state.runId, requestId: ++requestSeq });
    return true;
  }

  /**
   * Does the side panel list the pinned steps? It does while a run is being kept as a scenario
   * (the form in the Runs tab offers the steps that are selected or pinned). A pin then draws
   * the panel again; at any other time it leaves the panel as the reader has it.
   */
  function pinsAreListed() {
    return state.tab === 'runs' && Object.keys(state.drafts).some((key) => key.indexOf('sc.new:') === 0);
  }

  /** Say that one node is open, or closed. */
  function setOpen(key, on) {
    const ui = state.ui;
    (on ? ui.expanded : ui.collapsed).add(key);
    (on ? ui.collapsed : ui.expanded).delete(key);
  }

  function resetLevels() {
    state.ui.expanded.clear();
    state.ui.collapsed.clear();
    state.ui.level = null;
    state.ui.focus = null;
    state.ui.trail = [];
  }

  // ------------------------------------------------------------------- actions
  const actions = {
    rerender() {
      inspector.render();
    },
    setTab(tab) {
      state.tab = tab;
      inspector.render();
      persist();
    },
    showScenario(id) {
      actions.setTab('runs');
      const row = Array.from(els.insp.querySelectorAll('[data-scenario]')).find(el => el.dataset.scenario === id);
      if (row) {
        const section = row.closest('details');
        if (section) section.open = true;
        row.scrollIntoView({ block: 'center' });
        row.querySelector('button')?.focus({ preventScroll: true });
      }
    },
    /** Show or hide the recorded values of a step under its card. */
    togglePin(id) {
      if (!state.model.node(id)) return;
      if (state.pins.has(id)) state.pins.delete(id);
      else {
        state.pins.add(id);
        runForValues();
      }
      draw({ keepInspector: !pinsAreListed() });
    },
    setValues(mode) {
      state.values = mode === 'all' ? 'all' : 'pinned';
      if (state.values === 'all' && !runForValues() && !state.runId && !state.comparison) notice(t('No run record for this graph version, so no values.'));
      draw({ keepInspector: true });
    },
    /** Where recorded values are shown: in the panel under the graph, or under the pinned cards. */
    setValuesPlace(place) {
      state.valuesPlace = place === 'cards' ? 'cards' : 'panel';
      draw({ keepInspector: true });
    },
    unpinAll() {
      state.pins.clear();
      draw({ keepInspector: !pinsAreListed() });
    },
    /**
     * Network view: a step is being dragged to another place. `dx`, `dy` are
     * measured from where the drag started, in graph units.
     */
    moveNode(key, dx, dy, phase) {
      if (state.layout !== 'net' || !state.view || !state.view.index.has(key)) return;
      if (phase === 'start') {
        moveFrom = (state.moved.get(key) || [0, 0]).slice();
        return;
      }
      const x = Math.round(moveFrom[0] + dx);
      const y = Math.round(moveFrom[1] + dy);
      if (x || y) state.moved.set(key, [x, y]);
      else state.moved.delete(key);
      if (phase === 'end') {
        cancelAnimationFrame(moveFrame);
        moveFrame = 0;
        draw({ keepInspector: true });
      } else if (!moveFrame) {
        moveFrame = requestAnimationFrame(() => {
          moveFrame = 0;
          draw({ keepInspector: true, moving: true });
        });
      }
    },
    /** Network view: put every step back where the layout places it. */
    tidy() {
      if (!state.moved.size) return;
      state.moved.clear();
      draw({ keepInspector: true });
    },
    setLayout(mode) {
      state.layout = mode === 'outline' || mode === 'rows' ? mode : 'net';
      draw({ fit: true, keepInspector: true });
      if (state.selection.length) {
        const key = keyFor(state.selection[0]);
        if (key) canvas.reveal(key, true);
      }
    },
    select(id, opts) {
      opts = opts || {};
      if (!id) {
        if (!state.selection.length) return;
        state.selection = [];
        state.selKey = null;
        draw();
        return;
      }
      if (!state.model.node(id)) return;
      if (opts.additive) {
        const i = state.selection.indexOf(id);
        if (i >= 0) state.selection.splice(i, 1);
        else state.selection.push(id);
      } else {
        state.selection = [id];
      }
      let key = opts.key || null;
      if (opts.reveal) {
        const visible = state.view && state.view.byId.get(id);
        key = visible && visible.length ? visible[0] : state.model.reveal(id, state.ui);
      }
      state.selKey = key;
      if (!opts.additive && state.tab !== 'ask' && state.tab !== 'runs') state.tab = 'step';
      draw({ reveal: opts.reveal ? key : null, center: !!opts.center });
    },
    deselect(id) {
      state.selection = state.selection.filter((x) => x !== id);
      draw();
    },
    toggle(key) {
      const v = state.view.index.get(key);
      if (!v || !v.canToggle) return;
      setOpen(key, !v.open);
      draw({ reveal: key, keepFit: true });
    },
    expandNode(id) {
      const key = keyFor(id) || state.model.reveal(id, state.ui);
      if (!key) return;
      const node = state.model.node(id);
      setOpen(key, true);
      if ((node.children || []).length) for (const c of state.model.callFlows(node)) setOpen(key + '~' + c.flowId, true);
      draw({ reveal: key });
    },
    expandAll() {
      // one more level each time: opening everything at once is rarely what a reader wants
      for (const v of FR.allToggles(state.view)) if (!v.open) setOpen(v.key, true);
      draw({ keepFit: true });
    },
    /** Back to what the view opens by itself: the stages of a long function, all of a short one. */
    collapseAll() {
      const focus = state.ui.focus;
      const trail = state.ui.trail;
      resetLevels();
      state.ui.focus = focus;
      state.ui.trail = trail;
      draw({ fit: true });
    },
    /** Show everything down to level `n` (1: the top steps only); nothing: let the view decide. */
    setLevel(n) {
      state.ui.expanded.clear();
      state.ui.collapsed.clear();
      state.ui.level = n > 0 ? n : null;
      draw({ fit: true });
    },
    /** Show one container or callee as a graph of its own. */
    enter(key) {
      const v = state.view.index.get(key);
      if (!v || !v.canToggle || v.kind === 'arm') return;
      state.ui.trail = (state.view.crumbs || []).map((c) => c.key).filter(Boolean);
      state.ui.focus = key;
      draw({ fit: true });
    },
    /** Out of a part shown on its own: to the level named by `key`, or to the whole graph. */
    leave(key) {
      const crumbs = state.view.crumbs || [];
      const from = state.ui.focus;
      const at = crumbs.findIndex((c) => c.key === key);
      state.ui.trail = key && at > 0 ? crumbs.slice(0, at).map((c) => c.key).filter(Boolean) : [];
      state.ui.focus = key || null;
      draw({ fit: true });
      // where the reader came from stays in sight
      if (from && state.view.index.has(from)) canvas.reveal(from);
    },
    enterNode(id) {
      const key = keyFor(id) || state.model.reveal(id, state.ui);
      if (!key) return;
      if (!state.view.index.has(key)) draw({ keepInspector: true });
      actions.enter(key);
    },
    up() {
      const crumbs = state.view && state.view.crumbs;
      if (crumbs) actions.leave(crumbs.length > 1 ? crumbs[crumbs.length - 2].key : null);
    },
    /** Group steps into a stage, rename or dissolve one, or give a block back to its paragraphs. */
    stage(payload) {
      post(Object.assign({ type: 'stage' }, payload));
    },
    /** The selected steps can be one stage: open the place where it is named. */
    groupSelection() {
      if (!state.model.stageRange(state.selection)) return;
      state.tab = 'step';
      inspector.render();
      persist();
      const el = els.insp.querySelector('.stage-new input');
      if (el) {
        el.focus();
        el.select();
      }
    },
    openSource(nodeOrLoc) {
      const src = nodeOrLoc.source ? nodeOrLoc.source[0] : nodeOrLoc;
      post({ type: 'openSource', file: src.file, line: src.line, endLine: src.endLine || src.line });
    },
    refresh() {
      post({ type: 'refresh' });
    },
    confirmBaseline() {
      post({ type: 'confirmBaseline' });
    },
    importRun() {
      post({ type: 'importRun' });
    },
    setRun(runId, alone) {
      state.runId = runId || null;
      state.overlay = null;
      // asked for by itself (a request's "Show the run that reached it"): two runs side by side give way
      if (alone) state.comparison = null;
      if (runId) post({ type: 'overlay', runId, requestId: ++requestSeq });
      draw();
    },
    compare(a, b) {
      if (!a || !b || a === b) return notice(t('Compare two runs'));
      post({ type: 'compareRuns', a, b });
    },
    closeCompare() {
      state.comparison = null;
      draw();
    },
    addReview(payload) {
      post(Object.assign({ type: 'addReview' }, payload));
    },
    setCaption(id, text) {
      post({ type: 'caption', op: 'set', id, text });
    },
    removeCaption(id) {
      post({ type: 'caption', op: 'remove', id });
    },
    recordRun() {
      post({ type: 'recordRun' });
    },
    acceptRequest(id, check, run) {
      // `run`: the run whose values the person was shown for this request, if any
      post({ type: 'acceptRequest', id, check: !!check, run: run || null });
    },
    /**
     * A change as a whole: every step that differs from the graph the request was made on is
     * marked on the graph, wherever it is, and the way to each is opened.
     */
    showChanges(id) {
      const marks = marksOf(id);
      if (!marks) {
        notice(t('Nothing differs from the graph this change was asked on.'));
        return;
      }
      let first = null;
      for (const sid of marks.ids) {
        const key = keyFor(sid) || state.model.reveal(sid, state.ui);
        if (!first) first = key;
      }
      state.marks = marks;
      draw({ reveal: first, center: true, keepInspector: true });
    },
    stepChanges(dir) {
      const m = state.marks;
      if (!m || !m.ids.length) return;
      m.idx = (m.idx + dir + m.ids.length) % m.ids.length;
      const sid = m.ids[m.idx];
      const key = keyFor(sid) || state.model.reveal(sid, state.ui);
      draw({ reveal: key, center: true, keepInspector: true });
    },
    clearChanges() {
      state.marks = null;
      draw({ keepInspector: true });
    },
    runCheck(id, title) {
      post({ type: 'runCheck', id, title: title || '' });
    },
    removeCheck(id) {
      post({ type: 'removeCheck', id });
    },
    addRule(payload) {
      post(Object.assign({ type: 'addRule' }, payload));
    },
    /** A rule that does not hold, asked for on its step: the request form opens with it, to be edited. */
    askForRule(rule) {
      const key = 'rq.text:' + rule.node.id;
      if (!state.drafts[key]) state.drafts[key] = t('Make this rule hold: {rule}', { rule: rule.statement || rule.title });
      this.select(rule.node.id, { reveal: true });
    },
    runRule(id, title) {
      post({ type: 'runRule', id, title: title || '' });
    },
    removeRule(id) {
      post({ type: 'removeRule', id });
    },
    /** Keep the way a run was made as a scenario: {run, title, reach: the steps it is kept to reach}. */
    addScenario(payload) {
      post(Object.assign({ type: 'addScenario' }, payload));
    },
    scenarioStep(id, step, action, replacement) {
      post({ type: 'scenarioStep', id, step, action, ...(replacement ? { replacement } : {}) });
    },
    /** Run a scenario again; `changed` when the files it reads are not what they were and the reader runs it all the same. */
    runScenario(id, title, changed) {
      post({ type: 'runScenario', id, title: title || '', changed: !!changed });
    },
    removeScenario(id) {
      post({ type: 'removeScenario', id });
    },
    addRequest(payload) {
      post(Object.assign({ type: 'addRequest' }, payload));
    },
    /** Keep something the reader chose in the side panel (false forgets it), and draw the panel again. */
    draft(key, value) {
      if (value === false || value === null || value === undefined) delete state.drafts[key];
      else state.drafts[key] = value;
      inspector.render();
    },
    /** What will settle a request that is already there: {before, rules, checks}; nothing named takes it away. */
    planRequest(id, plan) {
      post({ type: 'planRequest', id, plan });
    },
    /** Record the entry again, called as an earlier run was: the run after a change. */
    recordLike(run, label) {
      post({ type: 'recordLike', run, label: label || '' });
    },
    handRequests(ids) {
      post({ type: 'handRequests', ids });
    },
    handRequest(id) {
      post({ type: 'handRequest', id });
    },
    updateReview(payload) {
      post(Object.assign({ type: 'updateReview' }, payload));
    },
    relinkReview(id, node) {
      post({ type: 'relinkReview', id, node });
    },
    saveExperiment(payload) {
      post(Object.assign({ type: 'saveExperiment' }, payload));
    },
    confirmExpectation(payload) {
      post(Object.assign({ type: 'confirmExpectation' }, payload));
    },
    exportRegression(id) {
      post({ type: 'exportRegression', id });
    },
    buildContext(opts) {
      post(Object.assign({ type: 'buildContext', requestId: ++requestSeq }, opts));
    },
    copy(text) {
      post({ type: 'copy', text });
    },
    openInChat(text) {
      post({ type: 'openInChat', text });
    },
    saveAnswer(payload) {
      post(Object.assign({ type: 'saveAnswer' }, payload));
    },
    resolveRefs(text) {
      state.ask.pendingText = text;
      post({ type: 'resolveRefs', text, requestId: ++requestSeq });
    },
    openRef(token) {
      // references into the graph on screen are handled here; the rest go through the host
      const m = /^\[\[fr:(node|obs):([^@\]|]+)(?:@(g_[0-9a-f]+))?/.exec(token);
      if (m && (!m[3] || m[3] === state.bundle.graphVersion)) {
        const id = m[1] === 'obs' ? m[2].split('/')[1] : m[2];
        if (state.model.node(id)) {
          if (m[1] === 'obs') actions.setRun(m[2].split('/')[0]);
          return actions.select(id, { reveal: true, center: true });
        }
      }
      post({ type: 'openRef', token });
    },
    openVersion(graphVersion, focus) {
      post({ type: 'openVersion', graphVersion, focus: focus || null });
    },
    openFile(path) {
      post({ type: 'openFile', path });
    },
  };

  // ------------------------------------------------------------------- toolbar
  function buildShell() {
    const app = document.getElementById('app');
    app.innerHTML = '';
    els.toolbar = h('div', { class: 'toolbar', role: 'toolbar' });
    els.banner = h('div', { class: 'banners' });
    els.canvas = h('div', { class: 'canvas' });
    els.insp = h('aside', { class: 'inspector' });
    els.grip = h('div', { class: 'grip', title: 'resize' });
    els.toast = h('div', { class: 'toast', role: 'status' });
    els.legend = buildLegend();
    els.dock = h('div', { class: 'dock hidden' });
    add(app, [els.toolbar, els.banner, h('div', { class: 'main' }, h('div', { class: 'stage' }, els.canvas, els.dock), els.grip, els.insp), els.toast]);
    dock = new FR.ValuesDock(els.dock, { state, actions, post, persist });
    canvas = new FR.Canvas(els.canvas, {
      onSelect: (id, key, additive) => actions.select(id, { key, additive }),
      onToggle: (key) => actions.toggle(key),
      onOpenSource: (node) => actions.openSource(node),
      onPin: (id) => actions.togglePin(id),
      onMove: (key, dx, dy, phase) => actions.moveNode(key, dx, dy, phase),
      onEnter: (key) => actions.enter(key),
    });
    els.crumbs = h('nav', { class: 'crumbs hidden', 'aria-label': t('Where this part is') });
    add(els.canvas, [els.legend, els.crumbs]);
    inspector = new FR.Inspector(els.insp, { state, actions });
    const width = saved.inspWidth || 400;
    els.insp.style.width = width + 'px';
    let drag = null;
    els.grip.addEventListener('pointerdown', (e) => {
      drag = { x: e.clientX, w: els.insp.getBoundingClientRect().width };
      try {
        els.grip.setPointerCapture(e.pointerId);
      } catch (err) {
        /* synthetic event: no capture */
      }
    });
    els.grip.addEventListener('pointermove', (e) => {
      if (!drag) return;
      els.insp.style.width = Math.max(260, Math.min(900, drag.w + (drag.x - e.clientX))) + 'px';
    });
    els.grip.addEventListener('pointerup', () => {
      drag = null;
    });
    document.addEventListener('keydown', (e) => {
      const tag = (e.target.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') {
        if (e.key === 'Escape') e.target.blur();
        return;
      }
      if (e.key === '/' || (e.key === 'f' && (e.ctrlKey || e.metaKey))) {
        e.preventDefault();
        els.search.focus();
        els.search.select();
      } else if (e.key === 'Escape') actions.select(null);
      else if (e.key === 'Backspace' && state.ui.focus) {
        e.preventDefault();
        actions.up();
      } else if ((e.key === 'g' || e.key === 'G') && !e.ctrlKey && !e.metaKey && state.model && state.model.stageRange(state.selection)) actions.groupSelection();
      else if (e.key === '0') canvas.fit(true);
      else if (e.key === '=' || e.key === '+') canvas.zoomBy(1.2);
      else if (e.key === '-') canvas.zoomBy(1 / 1.2);
    });
  }

  function buildLegend() {
    const item = (cls, text) => h('span', { class: 'lg' }, h('span', { class: 'mark ' + cls }), text);
    return h('div', { class: 'legend' },
      item('static', t('Source')), item('observed', t('Observed')), item('ai', t('AI inference')), item('human', t('Human-confirmed')),
      h('span', { class: 'lg' }, h('span', { class: 'bar-sample pending' }), t('Implementation changed, behavior not yet verified')),
      h('span', { class: 'lg' }, h('span', { class: 'mark unknown-sample', text: '?' }), t('unknown')),
      // the two kinds of edge, graph view only
      h('span', { class: 'lg edge' }, h('span', { class: 'edge-sample data' }), t('data, with the variables it carries')),
      h('span', { class: 'lg edge rail' }, h('span', { class: 'edge-sample rail' }), t('kept for later: one line beside the steps; select a step to see where its values go')),
      h('span', { class: 'lg edge' }, h('span', { class: 'edge-sample ctl' }), t('order of execution')));
  }

  /**
   * Where this graph is: every level above it is one click away, from the
   * project (its overview page) through the entry function down to the part
   * shown on its own.
   */
  function renderCrumbs() {
    const focused = state.view && state.view.crumbs;
    const entry = state.bundle.snapshot.entry;
    const whole = entry.kind === 'project'; // this graph is the project itself: its first level is here
    const crumbs = focused || [{ key: null, label: entry.qualname || entry.file, here: true }];
    els.crumbs.innerHTML = '';
    els.crumbs.classList.remove('hidden');
    els.canvas.classList.toggle('focused', !!focused);
    if (focused) add(els.crumbs, FR.button('←', () => actions.up(), { quiet: true, title: t('Up one level') + ' (Backspace)' }));
    const root = String(state.settings.root || '').split(/[\\/]/).filter(Boolean).pop() || t('Project');
    if (!whole) add(els.crumbs, h('button', { class: 'link top', type: 'button', text: root, title: t('The whole project as one graph'), onclick: () => post({ type: 'openProject' }) }));
    crumbs.forEach((c, i) => {
      if (i || !whole) add(els.crumbs, h('span', { class: 'sep', text: '›' }));
      if (c.here) add(els.crumbs, h('span', { class: 'here', text: c.label, title: c.label }));
      else add(els.crumbs, h('button', { class: 'link', type: 'button', text: c.label, title: c.label, onclick: () => actions.leave(c.key) }));
    });
  }

  function renderToolbar() {
    const b = state.bundle;
    const tb = els.toolbar;
    const keepFocus = document.activeElement === els.search;
    tb.innerHTML = '';
    const entry = b.snapshot.entry;
    add(tb, h('div', { class: 'tb-group ident' },
      h('button', { class: 'link strong', type: 'button', title: t('Open another flow'), onclick: () => post({ type: 'pickEntry' }) }, entry.qualname || entry.file),
      h('code', { class: 'ver', text: b.graphVersion, title: b.codeVersionLabel })));

    const runs = (b.runs || []).filter((r) => r.applies);
    const sel = h('select', { class: 'in', title: t('Run') }, h('option', { value: '', text: t('No run shown') }), runs.map((r) => h('option', { value: r.runId, text: r.label || r.runId })));
    sel.value = state.runId || '';
    sel.addEventListener('change', () => actions.setRun(sel.value || null));
    add(tb, h('label', { class: 'tb-group' }, h('span', { class: 'mark observed' }), t('Run'), sel));

    const modes = h('div', { class: 'seg pick-view', role: 'group', 'aria-label': t('View') });
    for (const mode of [
      ['net', 'Network', 'Steps as a network: each card near the cards it is connected to. Drag a card to put it where you want it.'],
      ['rows', 'Rows', 'Steps in rows on one axis, in execution order; long edges run in lanes beside them'],
      ['outline', 'Outline', 'Steps as a nested outline, like the source'],
    ]) {
      add(modes, h('button', { class: state.layout === mode[0] ? 'on' : '', type: 'button', title: t(mode[2]), onclick: () => actions.setLayout(mode[0]) }, t(mode[1])));
    }
    const viewGroup = h('div', { class: 'tb-group' }, t('View'), modes);
    if (state.layout === 'net') {
      // always there, so that the toolbar does not change its height (and the canvas its size)
      // at the moment a card is first dragged; it does something only when a card has been moved
      const tidyUp = FR.button(t('Tidy up'), () => actions.tidy(), { quiet: true, title: t('Put every step you moved back where the layout places it') });
      tidyUp.disabled = !state.moved.size;
      add(viewGroup, tidyUp);
    }
    add(tb, viewGroup);

    const seg = h('div', { class: 'seg pick-data', role: 'group', 'aria-label': t('Data flow') });
    for (const mode of [
      ['off', 'off', 'No data flow is drawn'],
      ['selection', 'for selection', 'Only what the selected step takes and gives'],
      ['bundle', 'bundled', 'What a step hands to the next row is an arrow. What is kept for later goes along one line beside the steps; a step shows what it takes from it. Select a step to see exactly where its values come from and go.'],
      ['all', 'all', 'Every edge on its own, from step to step'],
    ]) {
      add(seg, h('button', { class: state.wires === mode[0] ? 'on' : '', type: 'button', title: t(mode[2]), onclick: () => {
        // the two pictures place the cards differently: show the new one whole
        const placed = (state.wires === 'all') !== (mode[0] === 'all');
        state.wires = mode[0];
        draw({ keepInspector: true, fit: placed && state.layout !== 'outline' });
      } }, t(mode[1])));
    }
    add(tb, h('div', { class: 'tb-group' }, t('Data flow'), seg));
    if (state.layout !== 'outline') {
      const rd = h('div', { class: 'seg pick-read', role: 'group', 'aria-label': t('Read') });
      for (const mode of [
        ['behavior', 'behavior', 'A step that says what it does (a comment, a caption) shows that first, and its code under it'],
        ['code', 'code', 'Every step shows its code first'],
      ]) {
        add(rd, h('button', { class: state.read === mode[0] ? 'on' : '', type: 'button', title: t(mode[2]), onclick: () => { state.read = mode[0]; draw({ keepInspector: true }); } }, t(mode[1])));
      }
      add(tb, h('div', { class: 'tb-group' }, t('Read'), rd));
    }
    if (state.layout !== 'outline') {
      const vals = h('div', { class: 'seg pick-values', role: 'group', 'aria-label': t('Values') });
      for (const mode of [['panel', 'in a panel', 'Recorded values of pinned steps in a panel under the graph, pictures included; the graph stays clear'], ['cards', 'on cards', 'Recorded values under the cards of the steps you pin']]) {
        add(vals, h('button', { class: state.valuesPlace === mode[0] ? 'on' : '', type: 'button', title: t(mode[2]), onclick: () => actions.setValuesPlace(mode[0]) }, t(mode[1])));
      }
      add(tb, h('div', { class: 'tb-group' }, t('Values'), vals));
    }
    const ctl = h('input', { type: 'checkbox', checked: state.control });
    ctl.addEventListener('change', () => { state.control = ctl.checked; draw({ keepInspector: true }); });
    add(tb, h('label', { class: 'tb-group check' }, ctl, t('Control flow')));

    els.search = h('input', { class: 'in search', type: 'search', placeholder: t('Search steps, variables, code'), value: state.search.q, 'aria-label': t('Search steps, variables, code') });
    els.search.addEventListener('input', () => runSearch(els.search.value, false));
    els.search.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); stepSearch(e.shiftKey ? -1 : 1); }
    });
    const count = state.search.q ? (state.search.hits.length ? t('{i} of {n}', { i: state.search.idx + 1, n: state.search.hits.length }) : t('No match')) : '';
    add(tb, h('div', { class: 'tb-group grow' }, els.search, h('span', { class: 'muted hitcount', text: count })));

    // levels: what the view opens by itself, or everything down to a depth
    const lv = h('div', { class: 'seg pick-level', role: 'group', 'aria-label': t('Level') });
    const touched = state.ui.expanded.size + state.ui.collapsed.size > 0;
    add(lv, h('button', { class: !state.ui.level && !touched ? 'on' : '', type: 'button', title: t('A short function whole, a long one as its stages; open what you want to read'), onclick: () => actions.collapseAll() }, t('Auto')));
    for (const n of [1, 2, 3, 4]) {
      add(lv, h('button', { class: state.ui.level === n && !touched ? 'on' : '', type: 'button', title: t(n === 1 ? 'Only the top level' : 'Everything down to level {n}', { n }), onclick: () => actions.setLevel(n) }, String(n)));
    }
    const levels = h('div', { class: 'tb-group' }, t('Level'), lv,
      FR.button('+1', () => actions.expandAll(), { quiet: true, title: t('Open one more level of everything on screen') }));
    if (state.model.stageRange(state.selection)) {
      add(levels, FR.button(t('Group') + '…', () => actions.groupSelection(), { title: t('Make one stage of the selected steps') + ' (G)' }));
    }
    add(tb, levels);

    add(tb, h('div', { class: 'tb-group' },
      FR.button(t('Fit'), () => canvas.fit(true), { quiet: true, title: '0' }),
      FR.button('−', () => canvas.zoomBy(1 / 1.2), { quiet: true, title: t('Zoom out') }),
      FR.button('+', () => canvas.zoomBy(1.2), { quiet: true, title: t('Zoom in') })));
    add(tb, h('div', { class: 'tb-group' },
      FR.button(t('Project page'), () => post({ type: 'openOverview' }), { quiet: true, title: t('The whole project on one page: where it starts, what it takes in, what it produces') }),
      FR.button(t('Re-read source'), () => actions.refresh(), { quiet: true }),
      FR.button(t('Export JSON'), () => post({ type: 'exportJson' }), { quiet: true }),
      h('span', { class: 'busy' + (state.busy ? ' on' : ''), text: state.busy ? t('working') + '…' : '' })));
    if (keepFocus) {
      els.search.focus();
      const n = els.search.value.length;
      els.search.setSelectionRange(n, n);
    }
  }

  /** The steps a request changed that are in this graph, as marks; null when there are none. */
  function marksOf(id) {
    const st = (state.bundle.requests || {})[id];
    const steps = st && st.since ? st.since.steps : [];
    const ids = steps.filter((s) => s.status !== 'removed' && state.model.node(s.id)).map((s) => s.id);
    if (!ids.length) return null;
    return { request: id, ids, idx: 0, gone: steps.length - ids.length + ((st.since && st.since.more) || 0) };
  }

  function renderBanner() {
    const b = state.bundle;
    els.banner.innerHTML = '';
    if (state.marks) {
      const m = state.marks;
      const many = m.ids.length > 1;
      add(els.banner, h('div', { class: 'banner marks' },
        t('Marked: {n} step(s) that differ from the graph this change was asked on.', { n: m.ids.length }),
        m.gone ? ' ' + t('{n} more are not in this graph (removed, or beyond the list).', { n: m.gone }) : '', ' ',
        many ? FR.button('‹', () => actions.stepChanges(-1), { quiet: true, title: t('Previous') }) : null,
        many ? h('span', { class: 'muted', text: ' ' + t('{i} of {n}', { i: m.idx + 1, n: m.ids.length }) + ' ' }) : null,
        many ? FR.button('›', () => actions.stepChanges(1), { quiet: true, title: t('Next') }) : null, ' ',
        FR.button(t('Clear marks'), () => actions.clearChanges(), { quiet: true })));
    }
    if (!b.isCurrent) {
      add(els.banner, h('div', { class: 'banner hist' }, t('Historical graph {v}. The current graph is {c}.', { v: b.graphVersion, c: b.entry.current }), ' ', FR.button(t('Back to current'), () => actions.openVersion(null), { quiet: true })));
    }
    if (state.failure) {
      const f = state.failure;
      add(els.banner, h('div', { class: 'banner fail' }, t('Analysis failed: {m}', { m: f.message }), ' ', t('Showing the last graph that could be built ({v}).', { v: b.graphVersion }), ' ', f.file ? FR.button(t('Open file'), () => actions.openSource({ file: f.file, line: f.line || 1 }), { quiet: true }) : null));
    }
    if (state.overlay && !state.overlay.applies) add(els.banner, h('div', { class: 'banner hist' }, state.overlay.reason, ' ', state.overlay.runGraphVersion ? FR.button(t('Open its graph'), () => actions.openVersion(state.overlay.runGraphVersion, { runId: state.overlay.runId }), { quiet: true }) : null));
  }

  let toastTimer = null;
  function notice(text, bad) {
    els.toast.textContent = text;
    els.toast.className = 'toast on' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { els.toast.className = 'toast'; }, bad ? 7000 : 3200);
  }

  // -------------------------------------------------------------------- search
  function runSearch(q, keepIndex) {
    state.search.q = q;
    const needle = q.trim().toLowerCase();
    const hits = [];
    if (needle) {
      for (const n of state.model.snapshot.nodes) {
        if (n.kind === 'arm') continue;
        const hay = (n.label + '\n' + (n.title || '') + '\n' + (n.code || '') + '\n' + (n.reads || []).join(' ') + ' ' + (n.writes || []).join(' ') + ' ' + (n.params || []).map((p) => p.name).join(' ')).toLowerCase();
        if (hay.indexOf(needle) >= 0) hits.push(n.id);
      }
    }
    state.search.hits = hits;
    state.search.idx = keepIndex ? Math.min(state.search.idx, hits.length - 1) : hits.length ? 0 : -1;
    if (hits.length && !keepIndex) {
      const key = keyFor(hits[0]) || state.model.reveal(hits[0], state.ui);
      draw({ reveal: key, keepInspector: true });
    } else draw({ keepInspector: true });
  }

  function stepSearch(dir) {
    const s = state.search;
    if (!s.hits.length) return;
    s.idx = (s.idx + dir + s.hits.length) % s.hits.length;
    const id = s.hits[s.idx];
    const key = keyFor(id) || state.model.reveal(id, state.ui);
    draw({ reveal: key, center: true, keepInspector: true });
  }

  // ------------------------------------------------------------------ messages
  function applyFocus(focus) {
    if (!focus) return;
    if (focus.runId) {
      const run = (state.bundle.runs || []).find((r) => r.runId === focus.runId);
      if (run && run.applies) {
        state.runId = focus.runId;
        post({ type: 'overlay', runId: focus.runId, requestId: ++requestSeq });
      }
      if (!focus.nodeId) state.tab = 'runs';
    }
    if (focus.reviewId || focus.experimentId) state.tab = focus.nodeId ? 'step' : 'records';
    if (focus.edgeId) {
      const e = state.model.edges.get(focus.edgeId);
      if (e) focus.nodeId = e.to;
    }
    if (focus.nodeId && state.model.node(focus.nodeId)) {
      state.selection = [focus.nodeId];
      state.selKey = state.model.reveal(focus.nodeId, state.ui);
      pendingFocus = state.selKey;
      if (state.tab === 'overview') state.tab = 'step';
      // a stage just made: its steps fold into its card
      if (focus.fold && state.selKey) setOpen(state.selKey, false);
    }
    if (focus.status === 'stale' && focus.message) notice(focus.message);
  }

  function setBundle(msg) {
    const first = !state.model;
    const sameEntry = state.entryKey === msg.bundle.entry.key;
    const versionChanged = state.bundle && state.bundle.graphVersion !== msg.bundle.graphVersion;
    state.bundle = msg.bundle;
    state.settings = msg.settings || {};
    FR.setLanguage(state.settings.language || 'en');
    state.model = new FR.Model(msg.bundle);
    state.entryKey = msg.bundle.entry.key;
    state.failure = msg.failure || null;
    if (!sameEntry && !first) {
      resetLevels();
      state.pins.clear();
      state.moved.clear();
    }
    if (saved.entry && saved.entry !== state.settings.entry && first) {
      resetLevels();
      state.pins.clear();
      state.moved.clear();
    }
    state.selection = state.selection.filter((id) => state.model.node(id));
    if (versionChanged) {
      state.comparison = null;
      state.ask.context = null;
    }
    if (state.runId) {
      const run = (msg.bundle.runs || []).find((r) => r.runId === state.runId);
      if (!run || !run.applies) {
        state.runId = null;
        state.overlay = null;
      } else if (versionChanged || !state.overlay) {
        post({ type: 'overlay', runId: state.runId, requestId: ++requestSeq });
      }
    }
    if (state.pins.size || state.values === 'all') runForValues();
    if (state.search.q) runSearchQuiet();
    if (state.marks) {
      // the graph was read again: the same request, as it stands now
      const again = marksOf(state.marks.request);
      if (again) again.idx = Math.min(state.marks.idx, again.ids.length - 1);
      state.marks = again;
    }
    applyFocus(msg.focus);
    if (!document.querySelector('.legend .lg') || first) {
      els.legend.replaceWith((els.legend = buildLegend()));
    }
    draw({ fit: first || !sameEntry, reveal: pendingFocus, center: true });
    pendingFocus = null;
    if (msg.analysis && msg.analysis.changed && !first) {
      const re = msg.analysis.reassociation || {};
      const moved = (re.needsRelink || []).length + (re.orphaned || []).length;
      notice(t('Graph version') + ' ' + msg.bundle.graphVersion + (moved ? '. ' + t('Waiting to be re-associated') + ': ' + moved : ''));
    }
  }

  function runSearchQuiet() {
    const q = state.search.q;
    const needle = q.trim().toLowerCase();
    state.search.hits = [];
    if (!needle) return;
    for (const n of state.model.snapshot.nodes) {
      if (n.kind === 'arm') continue;
      const hay = (n.label + '\n' + (n.title || '') + '\n' + (n.code || '')).toLowerCase();
      if (hay.indexOf(needle) >= 0) state.search.hits.push(n.id);
    }
    state.search.idx = Math.min(state.search.idx, state.search.hits.length - 1);
  }

  // ------------------------------------------------- test aids (real webview)
  function escAttr(text) {
    return String(text).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
  }

  /**
   * A PNG of the whole view, drawn by this webview's own rendering engine: the
   * live DOM is cloned into an SVG <foreignObject> together with the stylesheet
   * and the theme variables, and painted to a canvas. Used by the integration
   * test so that someone can look at what VS Code actually rendered.
   */
  function takeSnapshot(css) {
    const app = document.getElementById('app');
    const rect = app.getBoundingClientRect();
    const w = Math.max(200, Math.ceil(rect.width));
    const h = Math.max(200, Math.ceil(rect.height));
    const clone = app.cloneNode(true);
    const live = app.querySelectorAll('input, textarea, select');
    const copy = clone.querySelectorAll('input, textarea, select');
    live.forEach((el, i) => {
      const c = copy[i];
      if (!c) return;
      if (el.type === 'checkbox') {
        if (el.checked) c.setAttribute('checked', 'checked');
        else c.removeAttribute('checked');
      } else if (el.tagName === 'TEXTAREA') c.textContent = el.value;
      else if (el.tagName === 'SELECT') {
        Array.from(c.options).forEach((o, k) => (k === el.selectedIndex ? o.setAttribute('selected', 'selected') : o.removeAttribute('selected')));
      } else c.setAttribute('value', el.value);
    });
    const vars = document.documentElement.getAttribute('style') || '';
    const markup = new XMLSerializer().serializeToString(clone);
    const svg =
      '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '" style="' + escAttr(vars) + '">' +
      '<foreignObject x="0" y="0" width="' + w + '" height="' + h + '">' +
      '<body xmlns="http://www.w3.org/1999/xhtml" class="' + escAttr(document.body.className) + '" style="margin:0;width:' + w + 'px;height:' + h + 'px">' +
      '<style><![CDATA[' + String(css).split(']]>').join('') + ' #app{height:' + h + 'px}]]></style>' +
      markup + '</body></foreignObject></svg>';
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        try {
          const cv = document.createElement('canvas');
          cv.width = w;
          cv.height = h;
          cv.getContext('2d').drawImage(img, 0, 0);
          resolve({ width: w, height: h, png: cv.toDataURL('image/png'), theme: document.body.className });
        } catch (e) {
          resolve({ width: w, height: h, svg, error: 'canvas export refused: ' + e.message });
        }
      };
      img.onerror = () => resolve({ width: w, height: h, svg, error: 'the engine would not render the snapshot image' });
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    });
  }

  /**
   * Drive the canvas with synthetic pointer and key events and report what
   * changed. These are the same handlers a mouse and keyboard reach; only the
   * events are generated here instead of by a hand.
   */
  function exercise() {
    const report = {};
    const q = (sel) => document.querySelector(sel);
    const n = (sel) => document.querySelectorAll(sel).length;
    const vp = els.canvas.querySelector('.viewport');
    const pose = () => [Math.round(canvas.scale * 1000) / 1000, Math.round(canvas.tx), Math.round(canvas.ty)];
    const click = (el, init) => el.dispatchEvent(new MouseEvent('click', Object.assign({ bubbles: true, cancelable: true }, init || {})));
    const ptr = (el, type, x, y) => el.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, pointerId: 1 }));
    const key = (el, k, init) => el.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key: k, bubbles: true, cancelable: true }, init || {})));

    actions.setTab('overview'); // from the Runs and Ask AI tabs a click deliberately does not switch tab
    actions.collapseAll();
    report.start = n('.nd');
    // the expand control of a call step opens its callee in place
    click(q('.nd.can-toggle:not(.open) .tog'));
    report.afterExpandClick = n('.nd');
    // a click selects; ctrl-click adds a second step
    click(q('.nd.k-return .hd'));
    report.selectedByClick = n('.nd.sel');
    report.tabAfterClick = state.tab;
    click(q('.nd.is-call:not(.open) .hd'), { ctrlKey: true });
    report.selectedByCtrlClick = state.selection.length;
    // two quick clicks on a call go into it: the function it calls becomes the graph on screen,
    // with the way back above it; Backspace goes back, and the graph is as it was
    const openKey = q('.nd.is-call.open').dataset.key;
    const byKey = () => document.querySelector('.nd[data-key="' + CSS.escape(openKey) + '"] .hd');
    const cardsBefore = n('.nd');
    click(byKey());
    click(byKey());
    report.enter = {
      focused: state.ui.focus === openKey, root: state.view.root.kind, crumbs: n('.crumbs .link') + n('.crumbs .here'),
      crumbsShown: els.canvas.classList.contains('focused'), cards: n('.nd'), callerGone: !byKey(),
    };
    key(document, 'Backspace');
    report.enter.back = { focused: !!state.ui.focus, cards: n('.nd') - cardsBefore, crumbsShown: els.canvas.classList.contains('focused') };
    // not inside anything, the line still says where this graph is: the project, then the entry
    report.enter.trail = Array.from(els.crumbs.querySelectorAll('.link, .here')).map((el) => el.className.split(' ').pop());
    // its control folds the opened step again
    click(q('.nd[data-key="' + CSS.escape(openKey) + '"] .tog'));
    report.afterFold = n('.nd');
    // levels: 1 is the top steps only, 2 opens what they hold, Auto is what the view opens by itself
    {
      const lv = () => document.querySelectorAll('.seg.pick-level button');
      click(lv()[1]);
      const one = n('.nd');
      click(lv()[2]);
      const two = n('.nd');
      const on = Array.from(lv()).findIndex((b) => b.classList.contains('on'));
      click(lv()[0]);
      report.levels = { one, two, on, auto: n('.nd'), level: state.ui.level, open: n('.nd.open:not(.root)') };
    }
    // two steps of one block selected: the toolbar offers to make a stage of them, and names it in the side panel
    {
      const two = Array.from(document.querySelectorAll('.nd.is-call')).slice(0, 2).map((el) => el.dataset.key);
      const hd = (k) => document.querySelector('.nd[data-key="' + CSS.escape(k) + '"] .hd');
      const offer = () => Array.from(els.toolbar.querySelectorAll('button')).find((b) => b.textContent.indexOf(t('Group')) === 0);
      click(hd(two[0]));
      const alone = !!offer();
      click(hd(two[1]), { ctrlKey: true });
      report.group = { offeredForOne: alone, offered: !!offer(), form: 0 };
      if (offer()) {
        click(offer());
        report.group.form = n('.stage-new input');
        report.group.says = (q('.stage-new p') || {}).textContent || '';
      }
      actions.select(null);
      actions.setTab('overview');
    }
    // the wheel scrolls; ctrl+wheel zooms about the pointer
    const r = vp.getBoundingClientRect();
    const p0 = pose();
    vp.dispatchEvent(new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 120 }));
    const p1 = pose();
    vp.dispatchEvent(new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -200, ctrlKey: true, clientX: r.left + 200, clientY: r.top + 200 }));
    const p2 = pose();
    report.wheelPan = p1[2] - p0[2];
    report.wheelZoom = [p1[0], p2[0]];
    // dragging the background pans
    ptr(vp, 'pointerdown', r.left + 300, r.top + 300);
    ptr(vp, 'pointermove', r.left + 220, r.top + 260);
    ptr(vp, 'pointerup', r.left + 220, r.top + 260);
    const p3 = pose();
    report.dragPan = [p3[1] - p2[1], p3[2] - p2[2]];
    // a plain click on the background clears the selection
    ptr(vp, 'pointerdown', r.left + 300, r.top + 300);
    ptr(vp, 'pointerup', r.left + 300, r.top + 300);
    report.selectedAfterBackgroundClick = state.selection.length;
    // keys: Escape clears, 0 fits everything
    click(q('.nd.k-return .hd'));
    key(document, 'Escape');
    report.selectedAfterEscape = state.selection.length;
    key(document, '0');
    report.scaleAfterFitKey = pose()[0];
    // a focused step: Enter selects, Space opens it
    const step = q('.nd.can-toggle:not(.open)');
    step.focus();
    key(step, 'Enter');
    report.selectedByEnter = state.selection.length;
    const before = n('.nd');
    key(q('.nd.sel'), ' ');
    report.openedBySpace = n('.nd') - before;
    // search finds steps inside functions that are not open and opens the way to them
    actions.collapseAll();
    els.search.value = 'observed';
    els.search.dispatchEvent(new Event('input', { bubbles: true }));
    report.searchHits = state.search.hits.length;
    report.searchVisibleHits = n('.nd.hit');
    report.boxesAfterSearch = n('.nd');
    key(els.search, 'Enter');
    report.searchIndexAfterEnter = state.search.idx;
    els.search.value = '';
    els.search.dispatchEvent(new Event('input', { bubbles: true }));
    report.hitsAfterClearing = n('.nd.hit');
    // inspector tabs, the data-flow layer switch, the control-flow switch
    click(document.querySelectorAll('.tab')[3]);
    report.tabByClick = state.tab;
    const wiresBefore = state.wires;
    const dataEdges = 'path.wire, path.ge.data';
    const pickData = (mode) => click(document.querySelectorAll('.seg.pick-data button')[['off', 'selection', 'bundle', 'all'].indexOf(mode)]);
    pickData('all');
    report.wiresMode = state.wires;
    report.wiresInAllMode = n(dataEdges);
    // bundled: the same edges, along one line per container; nothing is set in columns
    pickData('bundle');
    report.bundled = { mode: state.wires, bus: !!(canvas.lay && canvas.lay.bus), edges: n(dataEdges), columns: state.view.root.cols || 1, legend: !!q('.canvas.bundled .lg.rail') };
    pickData('off');
    report.wiresWhenOff = n(dataEdges);
    pickData(wiresBefore);
    const box = q('.tb-group.check input');
    box.checked = false;
    box.dispatchEvent(new Event('change', { bubbles: true }));
    // outline: the spine layer is hidden; graph: no order-only edge is drawn
    report.spineHidden = state.layout !== 'outline' ? n('path.ge.ctl') === 0 : getComputedStyle(els.canvas.querySelector('.links')).display === 'none';
    const box2 = q('.tb-group.check input');
    box2.checked = true;
    box2.dispatchEvent(new Event('change', { bubbles: true }));
    // the view switch: the same steps as a nested outline, in rows, and back as a network
    const layoutBefore = state.layout;
    const cards = n('.nd');
    const views = ['net', 'rows', 'outline'];
    const seen = () => ({ mode: state.layout, sameSteps: n('.nd') === cards, spine: n('line.spine'), graphEdges: n('path.ge'), regions: n('.rg'), free: els.canvas.classList.contains('free') });
    click(document.querySelectorAll('.seg.pick-view button')[2]);
    report.outline = seen();
    click(document.querySelectorAll('.seg.pick-view button')[1]);
    report.rows = seen();
    click(document.querySelectorAll('.seg.pick-view button')[0]);
    report.net = seen();
    // Network view: dragging a card puts it somewhere else, and only it; its
    // edges follow, it is not selected by that, and "Tidy up" puts it back.
    {
      const tidy = () => Array.from(els.toolbar.querySelectorAll('button')).find((b) => b.textContent === t('Tidy up') && !b.disabled);
      const movedBefore = new Map(state.moved);
      state.moved.clear();
      actions.select(null);
      draw({ keepInspector: true });
      const card = q('.nd.is-call:not(.open)');
      const other = q('.nd.k-return');
      const at = (el) => document.querySelector('.nd[data-key="' + CSS.escape(el.dataset.key) + '"]').getBoundingClientRect();
      const b0 = at(card);
      const o0 = at(other);
      const edges = n('path.ge');
      ptr(card.querySelector('.hd'), 'pointerdown', b0.left + 20, b0.top + 10);
      ptr(vp, 'pointermove', b0.left + 50, b0.top + 30);
      ptr(vp, 'pointermove', b0.left + 110, b0.top + 60);
      ptr(vp, 'pointerup', b0.left + 110, b0.top + 60);
      const b1 = at(card);
      const o1 = at(other);
      report.move = {
        by: [Math.round(b1.left - b0.left), Math.round(b1.top - b0.top)], // on screen: the card stays under the pointer
        kept: state.moved.size,
        otherStayed: Math.abs(o1.left - o0.left) < 1 && Math.abs(o1.top - o0.top) < 1,
        sameEdges: n('path.ge') === edges,
        selected: state.selection.length,
        tidyOffered: !!tidy(),
      };
      // a press and release without moving is still a click
      const b2 = at(card);
      ptr(q('.nd[data-key="' + CSS.escape(card.dataset.key) + '"] .hd'), 'pointerdown', b2.left + 20, b2.top + 10);
      ptr(vp, 'pointerup', b2.left + 20, b2.top + 10);
      report.move.stillAfterClick = state.moved.size;
      if (tidy()) click(tidy());
      const b3 = at(card);
      report.move.afterTidy = { kept: state.moved.size, back: Math.abs(b3.left - b0.left) < 1 && Math.abs(b3.top - b0.top) < 1, tidyOffered: !!tidy() };
      for (const [k, v] of movedBefore) state.moved.set(k, v);
    }
    if (layoutBefore !== state.layout) click(document.querySelectorAll('.seg.pick-view button')[views.indexOf(layoutBefore)]);
    else draw({ keepInspector: true });
    // Pinning a step gives it a cell in the values panel under the graph and leaves
    // its card alone; with "on cards" the values hang under the card instead.
    if (state.layout !== 'outline') {
      const pinsBefore = state.pins.size;
      const cellsBefore = n('.dock .cell');
      const placeBefore = state.valuesPlace;
      if (placeBefore !== 'panel') click(document.querySelectorAll('.seg.pick-values button')[0]);
      const target = q('.nd.is-call');
      const sel = '.nd[data-key="' + CSS.escape(target.dataset.key) + '"]';
      const h0 = target.getBoundingClientRect().height;
      click(target.querySelector('.pin'));
      report.pin = {
        pinned: state.pins.size - pinsBefore, cells: n('.dock .cell') - cellsBefore, dockShown: !els.dock.classList.contains('hidden'),
        cardUnchanged: Math.abs(q(sel).getBoundingClientRect().height - h0) < 1 && n('.vals') === 0,
        text: (q('.dock .cell[data-id="' + state.model.node(state.view.index.get(target.dataset.key).id).id + '"]') || {}).textContent || '',
      };
      click(document.querySelectorAll('.seg.pick-values button')[1]);
      report.pin.onCards = { place: state.valuesPlace, panels: n('.vals'), taller: q(sel).getBoundingClientRect().height > h0 + 10, dockHidden: els.dock.classList.contains('hidden') };
      click(document.querySelectorAll('.seg.pick-values button')[placeBefore === 'cards' ? 1 : 0]);
      key(q(sel), 'v');
      report.pin.afterKey = state.pins.size - pinsBefore;
    }
    // the grip between canvas and inspector resizes the inspector
    const w0 = els.insp.getBoundingClientRect().width;
    const g = els.grip.getBoundingClientRect();
    ptr(els.grip, 'pointerdown', g.left + 2, g.top + 50);
    ptr(els.grip, 'pointermove', g.left - 58, g.top + 50);
    ptr(els.grip, 'pointerup', g.left - 58, g.top + 50);
    report.inspectorResize = Math.round(els.insp.getBoundingClientRect().width - w0);
    report.errors = errors.slice(0, 5);
    return report;
  }

  function available(el) {
    if (el.disabled || (el.getClientRects && !el.getClientRects().length)) return false;
    for (let node = el; node && node.nodeType === 1; node = node.parentNode) {
      if (node.hidden || node.inert || node.disabled || node.getAttribute('aria-disabled') === 'true'
          || node.getAttribute('aria-hidden') === 'true') return false;
      if (node.tagName === 'DETAILS' && !node.open && !node.querySelector('summary')?.contains(el)) return false;
      const style = getComputedStyle(node);
      if (style.display === 'none' || ['hidden', 'collapse'].includes(style.visibility) || style.opacity === '0') return false;
    }
    return true;
  }

  // Test hook. A scoped press must resolve to just one available control.
  function pressControl(act, choice) {
    const scope = choice && typeof choice === 'object' ? choice : { value: choice };
    const matches = Array.from(els.insp.querySelectorAll('[data-act]')).filter(el =>
      el.dataset.act === act && ['request', 'scenario', 'step'].every(key =>
        scope[key] === undefined || el.closest('[data-' + key + ']')?.dataset[key] === scope[key]));
    const result = { found: !!matches.length, done: false };
    const visible = matches.filter(available);
    if (visible.length !== 1) return result;
    const el = visible[0];
    if (scope.value !== undefined) {
      if (el.tagName !== 'SELECT') return result;
      const value = String(scope.value);
      const option = Array.from(el.querySelectorAll('option')).find(o => o.value === value);
      const group = option?.closest('optgroup');
      if (!option || option.disabled || option.hidden || group?.disabled || group?.hidden) return result;
      el.value = value;
      if (el.value !== value) return result;
      el.dispatchEvent(new Event('change', { bubbles: true }));
      result.value = el.value;
      result.done = el.value === value;
    } else if (el.tagName === 'BUTTON' || el.type === 'checkbox') {
      result.done = el.click() !== false;
    }
    return result;
  }

  window.addEventListener('message', (event) => {
    const msg = event.data;
    if (!msg || !msg.type) return;
    switch (msg.type) {
      case 'bundle':
        setBundle(msg);
        break;
      case 'busy':
        state.busy = msg.on ? state.busy + 1 : Math.max(0, state.busy - 1);
        if (state.model) {
          const el = els.toolbar.querySelector('.busy');
          if (el) {
            el.className = 'busy' + (state.busy ? ' on' : '');
            el.textContent = state.busy ? t('working') + '…' : '';
          }
        }
        break;
      case 'error':
        notice(msg.message, true);
        break;
      case 'notice':
        notice(msg.text);
        break;
      case 'overlay':
        if (msg.overlay.runId !== state.runId) break;
        state.overlay = msg.overlay;
        draw();
        break;
      case 'comparison': {
        state.comparison = msg.comparison;
        state.tab = 'runs';
        // the two runs that are compared are the two the form names, however the comparison was asked for
        if (msg.comparison.a && msg.comparison.b) {
          state.drafts['cmp.a'] = msg.comparison.a.runId;
          state.drafts['cmp.b'] = msg.comparison.b.runId;
        }
        const early = msg.comparison.earliestDifference;
        if (early && state.model.node(early.node)) {
          state.selection = [early.node];
          state.selKey = state.model.reveal(early.node, state.ui);
          draw({ reveal: state.selKey, center: true });
        } else draw();
        break;
      }
      case 'context':
        state.ask.context = msg.context;
        state.tab = 'ask';
        inspector.render();
        break;
      case 'refs':
        state.ask.checked = { text: state.ask.pendingText || '', refs: msg.references.map((r) => ({ token: refToken(r), status: r.status, message: r.message })) };
        inspector.render();
        break;
      case 'answerSaved':
        state.ask.checked = { text: msg.discussion.answer, refs: msg.discussion.refs };
        delete state.drafts['ask.answer'];
        notice(t('Save answer'));
        break;
      case 'reveal':
        // with `tab`, the side panel is turned to it first (the tests ask for the step's own panel)
        if (msg.tab) state.tab = msg.tab;
        // and what is open in it (a form, a list) is as the caller says: the preview asks for a picture this way
        if (msg.drafts) Object.assign(state.drafts, msg.drafts);
        // and the run that is on the graph, by itself (what a reader gets with "Show on graph")
        if (msg.runId && msg.runId !== state.runId) actions.setRun(msg.runId, true);
        if (msg.nodeId) actions.select(msg.nodeId, { reveal: true, center: true });
        else draw();
        break;
      case 'showChanges':
        if (msg.id) actions.showChanges(msg.id);
        else actions.clearChanges();
        break;
      case 'showEffect': {
        // the list of steps whose values moved, opened in the request, on the step it was asked about
        // (the preview and the tests ask for it)
        state.drafts['fx.open:' + msg.id] = true;
        const asked = (state.bundle.reviews || []).find((r) => r.id === msg.id);
        state.tab = 'step';
        if (asked && asked.target.type === 'node' && state.model.node(asked.target.id)) actions.select(asked.target.id, { reveal: true, center: true });
        else draw();
        break;
      }
      case 'preview':
        dock.setPicture(msg);
        break;
      case 'pin':
        // the host asks for a step's recorded values to be shown (or hidden)
        if (state.model.node(msg.nodeId) && state.pins.has(msg.nodeId) !== (msg.on !== false)) actions.togglePin(msg.nodeId);
        break;
      case 'imported':
        state.tab = 'runs';
        inspector.render();
        break;
      case 'snapshot':
        takeSnapshot(msg.css || '').then((res) => post(Object.assign({ type: 'snapshotResult' }, res)));
        break;
      case 'exercise': {
        let report;
        try {
          report = exercise();
        } catch (err) {
          report = { failed: String(err && err.stack ? err.stack : err).slice(0, 600), errors: errors.slice(0, 5) };
        }
        post({ type: 'exerciseResult', report });
        break;
      }
      case 'press': {
        const result = pressControl(msg.act, msg.value);
        post({ type: 'pressResult', act: msg.act, ...result, pressed: result.done });
        break;
      }
      case 'probe': {
        // what is actually on screen, for the integration test
        const first = document.querySelector('.nd');
        const rect = first ? first.getBoundingClientRect() : null;
        post({
          type: 'probeResult',
          boxes: document.querySelectorAll('.nd').length,
          mode: state.layout,
          // network view: cards can be dragged; how many have been, and the columns the flow is set in
          free: els.canvas.classList.contains('free'),
          moved: state.moved.size,
          columns: state.view && state.view.root ? state.view.root.cols || 1 : 0,
          // data flow: off | selection | bundle | all, and whether the picture is the bundled one
          dataFlow: state.wires,
          bus: !!(canvas.lay && canvas.lay.bus),
          // order of execution: the spine of the outline, or the graph's edges that carry it
          spine: document.querySelectorAll('line.spine, path.ge.flow').length,
          wires: document.querySelectorAll('path.wire, path.ge.data').length,
          regions: document.querySelectorAll('.rg').length,
          // levels: stages on screen and how many are closed; what was asked for
          stages: document.querySelectorAll('.nd.k-group').length,
          stagesClosed: document.querySelectorAll('.nd.k-group:not(.open)').length,
          level: state.ui.level,
          focus: state.ui.focus,
          // values of pinned steps: cells of the panel under the graph, or panels under the cards
          valuePanels: document.querySelectorAll('.dock .cell, .vals').length,
          valueRows: document.querySelectorAll('.dock .vrow, .vals .vr').length,
          valuesPlace: state.valuesPlace,
          dockShown: !els.dock.classList.contains('hidden'),
          pictures: document.querySelectorAll('img.vpic').length,
          picturesLoaded: Array.from(document.querySelectorAll('img.vpic')).filter((img) => img.naturalWidth > 0).length,
          pins: state.pins.size,
          valueText: Array.from(document.querySelectorAll('.dock .cell, .vals')).map((el) => el.textContent).join(' | ').slice(0, 400),
          edgeLabels: document.querySelectorAll('text.ge-label').length,
          // cards that say a change is asked for there
          requestMarks: document.querySelectorAll('.nd .m.req').length,
          // steps marked as changed by one request ("Show on the graph")
          marked: document.querySelectorAll('.nd.marked').length,
          markedOf: state.marks ? state.marks.ids.length : 0,
          checkMarks: document.querySelectorAll('.nd .m.chk').length,
          // rules: on the cards, in the side panel, and the form that states one under a comparison
          ruleMarks: document.querySelectorAll('.nd .m.rul').length,
          ruleRows: document.querySelectorAll('li.record.rule').length,
          ruleFailing: document.querySelectorAll('li.record.rule.ck-fail').length,
          ruleForm: document.querySelectorAll('.rule-new').length,
          ruleText: Array.from(document.querySelectorAll('li.record.rule')).map((el) => el.textContent).join(' | ').slice(0, 500),
          // scenarios in the Runs tab: the ways to run it that were kept, how each stands, and the form that keeps one
          scenarioFocus: document.activeElement?.closest('[data-scenario]')?.dataset.scenario,
          primaryScenarios: Array.from(els.insp.querySelectorAll('.scenario .btn.primary[data-act=sc-run]'))
            .map(el => el.closest('[data-scenario]').dataset.scenario),
          scenarioDetails: Array.from(els.insp.querySelectorAll('li.record.scenario')).map(row => ({
            id: row.dataset.scenario,
            steps: Array.from(row.querySelectorAll('.sc-step')).map(el => [el.dataset.step, el.querySelector('.plan-mark').textContent]),
            acts: Array.from(row.querySelectorAll('[data-act]')).filter(available).map(el => el.dataset.act),
          })),
          planControls: Array.from(els.insp.querySelectorAll('.rq-plan [data-act]')).filter(available)
            .map(el => [el.closest('[data-request]')?.dataset.request, el.closest('[data-scenario]')?.dataset.scenario, el.dataset.act]),
          scenarioRows: document.querySelectorAll('li.record.scenario').length,
          scenarioOk: document.querySelectorAll('li.record.scenario.sc-ok').length,
          scenarioReached: document.querySelectorAll('li.record.scenario .sc-step.ok').length,
          scenarioForm: document.querySelectorAll('.sc-new').length,
          scenarioPicks: document.querySelectorAll('.sc-new .sc-pick').length,
          scenarioFormText: (document.querySelector('.sc-new') || { textContent: '' }).textContent.slice(0, 400),
          scenarioText: Array.from(document.querySelectorAll('li.record.scenario')).map((el) => el.textContent).join(' | ').slice(0, 600),
          // what will settle a request, in the request shown in the side panel: how each thing stands, what
          // can be done about it (by what the buttons do, not by what they say), and the form when it is open
          planRows: document.querySelectorAll('.rq-plan').length,
          planSettled: document.querySelectorAll('.rq-plan.settled').length,
          planOk: document.querySelectorAll('.rq-plan .plan-item.ok').length,
          planOpen: document.querySelectorAll('.rq-plan .plan-item.open, .rq-plan .plan-item.bad').length,
          planText: (document.querySelector('.rq-plan') || { textContent: '' }).textContent.slice(0, 600),
          planForm: (() => {
            const form = document.querySelector('.rq-plan.editing');
            if (!form) return null;
            const run = form.querySelector('select');
            return { before: run ? run.value : null, picked: Array.from(form.querySelectorAll('input[type=checkbox]')).map((el) => el.checked) };
          })(),
          planScenarios: Array.from(els.insp.querySelectorAll('.rq-plan.editing [data-act="plan-scenario"]'))
            .filter(el => el.checked).map(el => el.value),
          acts: Array.from(els.insp.querySelectorAll('[data-act]')).map((el) => el.getAttribute('data-act')),
          primaryActs: Array.from(els.insp.querySelectorAll('.btn.primary[data-act]')).map((el) => el.getAttribute('data-act')),
          run: state.runId,
          comparing: !!state.comparison,
          // what a change did to the values, in the request shown in the side panel: steps listed, and those the graph does not explain
          effectSteps: document.querySelectorAll('.rq-effect li.fx').length,
          effectOthers: document.querySelectorAll('.rq-effect .fx-foreign li.fx').length,
          unreached: document.querySelectorAll('.since-unreached').length,
          diskFiles: document.querySelectorAll('.rq-files li').length,
          diskByRun: document.querySelectorAll('.rq-files li.by-run').length,
          runFiles: document.querySelectorAll('.run-files').length,
          diskText: (document.querySelector('.rq-files') || { textContent: '' }).textContent,
          effectUnexplained: document.querySelectorAll('.rq-effect li.fx-elsewhere').length,
          effectText: (document.querySelector('.rq-effect') || { textContent: '' }).textContent.slice(0, 300),
          // read as behaviour: cards that show what the step does first, and which way the canvas reads
          read: state.read,
          saying: document.querySelectorAll('.nd.says').length,
          world: { w: Math.round(parseFloat(els.canvas.querySelector('.world').style.width) || 0), h: Math.round(parseFloat(els.canvas.querySelector('.world').style.height) || 0) },
          bars: document.querySelectorAll('.nd > .bar').length,
          pendingBars: document.querySelectorAll('.nd.pending > .bar').length,
          selected: document.querySelectorAll('.nd.sel').length,
          tabs: document.querySelectorAll('.tab').length,
          tab: state.tab,
          inspectorChars: (els.insp.textContent || '').length,
          firstBox: rect ? { w: first.offsetWidth, h: first.offsetHeight } : null, // as laid out, whatever the zoom
          scale: Math.round(canvas.scale * 100) / 100,
          viewport: (() => {
            const r = els.canvas.querySelector('.viewport').getBoundingClientRect();
            return { w: Math.round(r.width), h: Math.round(r.height) };
          })(),
          styled: first ? getComputedStyle(first).position === 'absolute' : false,
          graphVersion: state.bundle ? state.bundle.graphVersion : null,
          language: FR.language(),
          errors: errors.slice(0, 5),
        });
        break;
      }
      default:
        break;
    }
  });

  function refToken(r) {
    const ref = r.ref || {};
    return '[[fr:' + ref.type + ':' + ref.id + (ref.graphVersion ? '@' + ref.graphVersion : '') + (ref.label ? '|' + ref.label : '') + ']]';
  }

  FR.state = state;
  FR.actions = actions;
  buildShell();
  post({ type: 'ready' });
})(typeof window !== 'undefined' ? window : globalThis);
