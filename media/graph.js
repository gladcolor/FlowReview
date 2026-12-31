// Graph view: lays the view tree out as a layered node-link diagram.
// Pure geometry, no DOM, so it runs in the webview and under node:test alike.
//
// What the picture means
//   - Every step is a card. An opened container (a called function, a loop, a
//     branch) is a region: its own card at the top, its steps below it.
//   - Rows run in execution order, top to bottom, and left to right within a
//     row. Steps share a row only when no data flows between them, so a step
//     always sits below whatever it takes a value from.
//   - There is one edge per pair of steps. If data flows along it, it names
//     the variables; otherwise it only shows the order.
//   - An edge that has to pass other rows runs beside them in a lane. All
//     edges out of one step share a lane, like a trunk with branches.
//   - A stage (a group of steps) stands for its steps: what flows between a
//     step in an opened stage and anything outside it is drawn to the stage,
//     one edge for all of it. The exact edges of a step are drawn when the
//     reader selects it.
//   - Bundled (`opts.bus`, what the canvas shows unless asked for every
//     edge): there are no lanes. A container has one line on the right of its
//     rows; see "the line" below.
//
// The graph comes from structured source, so no general graph-layout engine is
// needed: each container is laid out on its own, children first, and then
// treated as one item of its parent. The same view always gives the same
// picture.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});

  const G = {
    minW: 124, // narrowest card
    maxW: 300, // widest step card; longer text is cut with an ellipsis
    maxHeadW: 360, // widest function-signature card
    subMax: 272, // a description or outputs line widens a card up to this
    titleH: 30, subH: 17, footH: 19, chipH: 22, slimH: 24,
    gapX: 30, // between steps that share a row
    rowGap: 38, // between rows: room for an edge and its label
    headGap: 30, // between a container's own card and its first row
    lane: 12, // between two long edges running side by side
    laneClear: 14, // between a row and the first long edge beside it
    bend: 5, // how far past a row a lane runs before it turns
    portGap: 22, // between two edges arriving at one card
    maxRow: 4, // most steps in one row
    maxRowW: 940, // widest row
    margin: 36, // canvas margin
    // bundled data flow: the line beside the rows of a container
    rail: 28, // from the last card of a row to the line
    railPad: 12, // from the line to the border of the region
    feed: 10, // below a row: where the steps that are not last in it reach the line
    tap: 12, // above a row: where the line reaches the steps that are not last in it
    railIn: 120, // the line comes back in after wide rows only if that brings it at least this much nearer
    railStep: 140, // going out, it takes along the rows ahead that need no more than this much further
    corner: 7, // radius of a turn
  };
  const BUS = '~bus'; // what a hop along the line of a container is known by

  // Padding of a region by kind: x (sides), t (above its card), b (below its last row).
  const PAD = {
    flowbox: { x: 14, t: 12, b: 14 },
    loop: { x: 12, t: 10, b: 20 },
    branch: { x: 10, t: 10, b: 10 },
    try: { x: 10, t: 10, b: 10 },
    with: { x: 10, t: 10, b: 10 },
    group: { x: 10, t: 10, b: 10 },
    arm: { x: 2, t: 0, b: 2 },
    root: { x: 4, t: 0, b: 8 },
    site: { x: 0, t: 0, b: 8 }, // an opened call site: the region drawn is the callee's
  };

  function padOf(v) {
    if (v.isRoot) return PAD.root;
    return PAD[v.kind] || PAD.site;
  }

  function clamp(x, lo, hi) {
    return Math.max(lo, Math.min(hi, x));
  }

  function round4(x) {
    return Math.ceil(x / 4) * 4;
  }

  /** Text length in Latin-letter widths; CJK and other wide characters count double. */
  function units(text) {
    text = String(text === null || text === undefined ? '' : text);
    let n = 0;
    for (let i = 0; i < text.length; i++) n += text.charCodeAt(i) > 0x2e7f ? 1.9 : 1;
    return n;
  }

  function footerUnits(n) {
    const mut = n.mutates || [];
    const writes = (n.writes || []).filter((w) => mut.indexOf(w) < 0);
    let u = 0;
    if (writes.length) u += units(writes.join(', ')) + 3.5;
    if (mut.length) u += units(mut.join(', ')) + 3.5;
    for (const io of n.io || []) u += Math.min(28, units(io.target || io.api)) + 3.5;
    return u;
  }

  /** Does the card list what the node takes in? Only a stage shown as a graph of its own. */
  function takes(v) {
    return !!(v.isRoot && v.node && v.node.kind === 'group' && (v.node.reads || []).length);
  }

  /** Size of a node's own card, estimated from its text (the canvas cuts what does not fit). */
  function cardSize(v) {
    const n = v.node;
    if (v.kind === 'arm') return { w: round4(clamp(units(n.label) * 6.6 + 26 + (v.canToggle ? 18 : 0), 64, 280)), h: G.chipH };
    if (v.kind === 'callref') return { w: round4(clamp(units(v.label) * 6.8 + 84, 120, 280)), h: G.slimH };
    const sub = !!(v.rows && v.rows.subtitle);
    const foot = !!(v.rows && v.rows.footer && v.kind !== 'flowbox');
    let h = G.titleH;
    if (sub) h += G.subH;
    if (foot) h += G.footH;
    // label, padding, the two controls that appear on hover, the expand control, room for a mark or two
    // (read as behaviour, a step's words come first and are set in the text face, its code under them)
    let w = (v.swap ? units(n.title) * 6.3 : units(n.label) * 7) + 15 + 22 + 22 + (v.canToggle ? 22 : 0) + 22;
    if (sub) w = Math.max(w, Math.min(G.subMax, units(v.swap ? n.label : n.title || '00 steps') * (v.swap ? 6.7 : 6.2) + 20));
    if (foot) w = Math.max(w, Math.min(G.subMax, footerUnits(n) * 6.5 + 22));
    if (takes(v)) {
      // a stage shown on its own: nothing around it says what it takes in, so its card does
      h += G.footH;
      w = Math.max(w, Math.min(G.subMax, units(n.reads.join(', ')) * 6.5 + 44));
    }
    w = round4(clamp(w, G.minW, v.kind === 'flowbox' ? G.maxHeadW : G.maxW));
    const base = h;
    if (v.vals && FR.values) {
      // recorded values pinned under the card (see values.js) widen and lengthen it
      w = Math.max(w, round4(FR.values.width(v.vals)));
      h += FR.values.fit(v.vals, w);
    }
    return { w, h, base };
  }

  // ------------------------------------------------------------------- links
  function gOf(v) {
    return v.g || (v.g = { internal: [], ins: [], outs: [] });
  }

  /**
   * Read as behaviour: does this card put what the step does first, and its
   * code under it? A step whose label is code (a statement, a condition) and
   * that has words for what it does: yes. A call is known by the name of
   * what it calls and a stage by its own name: they stay as they are.
   */
  function says(v) {
    const n = v.node;
    if (!n || !n.title || v.kind === 'flowbox' || v.kind === 'callref' || v.kind === 'arm' || n.kind === 'group' || n.kind === 'entry') return false;
    return !/^[A-Za-z_][\w.]*$/.test(n.label || '');
  }

  function index(viewRoot, moved, read) {
    let seq = 0;
    (function walk(v, parent, depth) {
      v.parentV = parent;
      v.depth = depth;
      v.seq = seq++;
      v.g = null;
      v.swap = read === 'behavior' && says(v);
      v.moved = !!(moved && parent && moved.has(v.key)); // network view: put somewhere else by the reader
      if (v.open) for (const c of v.children) walk(c, v, depth + 1);
    })(viewRoot, null, 0);
  }

  function label(vars) {
    return vars.slice(0, 3).join(', ') + (vars.length > 3 ? ' +' + (vars.length - 3) : '');
  }

  /** Is `a` the node `b`, or around it? */
  function around(a, b) {
    for (let p = b; p; p = p.parentV) if (p === a) return true;
    return false;
  }

  /**
   * What stands for `v` in an edge to `other`: the outermost opened stage
   * that holds `v` and not `other`, or `v` itself.
   */
  function unit(v, other) {
    let top = v;
    for (let p = v.parentV; p && !around(p, other); p = p.parentV) if (p.kind === 'group') top = p;
    return top;
  }

  /**
   * Data edges between the nodes that are on screen. An edge whose end is
   * hidden inside a closed container is drawn to that container, one whose
   * end is a step of an opened stage to that stage; edges that then join the
   * same two nodes are merged. `exact` (node ids) names the steps whose own
   * edges are drawn as well, from step to step.
   */
  function dataLinks(view, model, exact) {
    const links = new Map();
    const prefixes = new Map(); // flow id -> prefix of every instance on screen
    for (const v of view.index.values()) {
      if (v.kind !== 'flowbox') continue;
      if (!prefixes.has(v.flowId)) prefixes.set(v.flowId, []);
      prefixes.get(v.flowId).push(v.prefix);
    }
    // a part shown on its own (a stage, a loop) still belongs to an instance of its function
    const top = view.root;
    if (top.kind !== 'flowbox' && top.node) {
      if (!prefixes.has(top.node.flow)) prefixes.set(top.node.flow, []);
      if (prefixes.get(top.node.flow).indexOf(top.prefix) < 0) prefixes.get(top.node.flow).push(top.prefix);
    }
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
    for (const e of model.snapshot.edges) {
      if (e.kind !== 'data') continue;
      const from = model.node(e.from);
      if (!from) continue;
      for (const prefix of prefixes.get(from.flow) || []) {
        const a0 = rep(prefix, e.from);
        const b0 = rep(prefix, e.to);
        if (!a0 || !b0 || a0 === b0) continue;
        const a = unit(a0, b0);
        const b = unit(b0, a0);
        const lifted = a !== a0 || b !== b0;
        join(a, b, e, lifted, false);
        // the reader is looking at this step: its own edge, on top of the stage's
        if (lifted && exact && (exact.has(e.from) || exact.has(e.to))) join(a0, b0, e, false, true);
      }
    }
    function join(a, b, e, lifted, own) {
      // a function's parameters reach every step that uses them: shown on request, not routed
      const param = a.kind === 'flowbox';
      const key = (own ? 'x:' : param ? 'p:' : '') + a.key + '|' + b.key;
      let l = links.get(key);
      if (!l) {
        l = { key, a, b, vars: [], pairs: [], ctl: null, param, back: !param && b.seq < a.seq, hops: null, lifted: false, exact: own };
        links.set(key, l);
      }
      if (lifted) l.lifted = true;
      for (const name of e.vars || []) if (l.vars.indexOf(name) < 0) l.vars.push(name);
      l.pairs.push([e.from, e.to]);
    }
    return links;
  }

  function isFinally(v) {
    return v.kind === 'arm' && /^finally\b/.test(v.node.label || '');
  }

  /** Order of execution: into a container, and from each step to the next. */
  function controlLinks(view, links) {
    const ctl = (a, b, kind) => {
      const key = a.key + '|' + b.key;
      const l = links.get(key);
      if (l) l.ctl = kind;
      else links.set(key, { key, a, b, vars: [], pairs: [], ctl: kind, param: false, back: false, hops: null });
    };
    for (const v of view.index.values()) {
      if (!v.open || !v.children.length) continue;
      if (v.layout === 'h') {
        const arms = v.children.filter((c) => !isFinally(c));
        for (const c of arms) ctl(v, c, 'enter');
        for (const f of v.children.filter(isFinally)) for (const c of arms) ctl(c, f, 'next');
        continue;
      }
      if (v.parallel || (v.children.length > 1 && v.children.every((c) => c.kind === 'flowbox'))) {
        // the entries of a project, or the candidate callees of one call site: alternatives, not a sequence
        for (const c of v.children) ctl(v, c, 'enter');
        continue;
      }
      ctl(v, v.children[0], 'enter');
      for (let i = 0; i + 1 < v.children.length; i++) {
        if (!FR.isTerminal(v.children[i])) ctl(v.children[i], v.children[i + 1], 'next');
      }
    }
  }

  /**
   * Split every link into hops, one per container it runs through: out of the
   * containers around its source, across the lowest container that holds both
   * ends, and into the containers around its target.
   */
  function isMoved(v) {
    return v.moved;
  }

  function register(links, bus) {
    for (const l of links.values()) {
      if (l.param || l.back || l.exact) continue;
      let x = l.a;
      let y = l.b;
      const ca = [];
      const cb = [];
      while (x.depth > y.depth) { ca.push(x); x = x.parentV; }
      while (y.depth > x.depth) { cb.push(y); y = y.parentV; }
      while (x !== y && x.parentV !== y.parentV) {
        ca.push(x);
        cb.push(y);
        x = x.parentV;
        y = y.parentV;
      }
      const key = l.a.key;
      const hops = [];
      let across;
      // a step the reader has moved no longer sits where its edges were routed
      l.free = ca.some(isMoved) || cb.some(isMoved) || (x !== y && (x.moved || y.moved));
      // Bundled, a hop is not known by its source: all that passes a row in a
      // container goes along the one line there. `sk` and `tk` say what the
      // hop is known by inside the regions it comes out of and goes into.
      const hop = (kind, s, t, own, sk, tk) => (bus ? { kind, s, t, key: BUS, sk, tk, own, link: l } : { kind, s, t, key, own, link: l });
      if (x === y) {
        // the source is the container itself: from its own card down to the target
        if (x !== l.a || !cb.length) continue;
        across = hop('x', null, cb[cb.length - 1], cb.length === 1, null, cb.length > 1 ? BUS : null);
        gOf(x).internal.push(across);
        hops.push({ v: x, h: across });
      } else {
        ca.push(x);
        cb.push(y);
        for (let i = 1; i < ca.length; i++) {
          const h = hop('out', ca[i - 1], null, false, i > 1 ? BUS : null, null);
          gOf(ca[i]).outs.push(h);
          hops.push({ v: ca[i], h });
        }
        across = hop('x', x, y, cb.length === 1, ca.length > 1 ? BUS : null, cb.length > 1 ? BUS : null);
        gOf(x.parentV).internal.push(across);
        hops.push({ v: x.parentV, h: across });
      }
      for (let i = cb.length - 1; i >= 1; i--) {
        const h = hop('in', null, cb[i - 1], i === 1, null, i > 1 ? BUS : null);
        gOf(cb[i]).ins.push(h);
        hops.push({ v: cb[i], h });
      }
      for (let i = 0; i < hops.length; i++) {
        hops[i].h.prev = i ? hops[i - 1].h : null;
        hops[i].h.next = i + 1 < hops.length ? hops[i + 1].h : null;
      }
      l.hops = hops;
    }
  }

  // ---------------------------------------------------------------- the line
  // Every edge that has to pass a row, drawn on its own, makes a bundle of
  // near-parallel curves beside the steps, and the more a function keeps for
  // later the thicker the bundle. Bundled, a container has one line on the
  // right of its rows instead. A step that makes something used further down
  // puts it on the line; a step that uses something made further up takes it
  // off, and the arrow says which names. What goes from a step to the row
  // right below it is still an arrow of its own.
  //
  // Read downwards, the line is what has been made so far: the names in
  // scope. It enters a region where the region's own card is and leaves it
  // below the last row. Each edge keeps its own path along the line, so
  // selecting a step shows exactly where its values come from and go.
  function skOf(h) {
    return h.sk !== undefined ? h.sk : h.key;
  }

  function tkOf(h) {
    return h.tk !== undefined ? h.tk : h.key;
  }

  /** Heights on a card at which the line gives to it and takes from it. */
  function tapY(c) {
    return Math.round(c.ch0 * 0.34);
  }

  function feedY(c) {
    return Math.round(c.ch0 * 0.7);
  }

  /**
   * Which hops of the container `v` go along its line, beside which rows the
   * line therefore runs, and the names each step takes from it. Called when
   * the rows are known; `last` is the number of the last row.
   */
  function busPlan(v, last) {
    const g = v.g;
    g.busMode = true;
    g.bus = null;
    g.taps = new Map();
    const reach = (r1, r2) => {
      g.bus = g.bus ? [Math.min(g.bus[0], r1), Math.max(g.bus[1], r2)] : [r1, r2];
    };
    const onto = (h) => {
      h.rail = true;
      h.key = BUS;
      // (an edge of a card the reader dragged away is drawn as a curve, but the room for its name
      // stays: the place a card came from counts as still taken, so that nothing else moves)
      if (!h.t || !h.own) return;
      let tp = g.taps.get(h.t.key);
      if (!tp) g.taps.set(h.t.key, (tp = { vars: [], w: 0 }));
      for (const name of h.link.vars) if (tp.vars.indexOf(name) < 0) tp.vars.push(name);
    };
    for (const h of g.internal) {
      h.rs = h.s ? g.rowOf.get(h.s.key) : 0;
      h.rt = g.rowOf.get(h.t.key);
      h.rail = false;
      if (h.rt <= h.rs) {
        h.link.flat = true; // side by side: drawn straight across
        continue;
      }
      if (h.rt > h.rs + 1) {
        onto(h);
        reach(h.rs, h.rt - 1);
      } else h.key = 'd:' + (h.s ? h.s.key : v.key); // to the next row: one arrow from each thing in the row above
    }
    for (const h of g.ins) {
      h.rt = g.rowOf.get(h.t.key);
      onto(h);
      reach(0, h.rt - 1);
    }
    for (const h of g.outs) {
      h.rs = g.rowOf.get(h.s.key);
      h.rail = true;
      reach(h.rs, last);
    }
    // The last step of a row is reached sideways where the line goes on
    // beside its row. Where the line ends above a row, having nothing to
    // take up there or below, every step of the row is reached from above.
    g.tapRows = new Set(); // rows with a stretch above them, from the line to the steps that are not reached sideways
    g.feedRows = new Set(); // rows with a stretch below them, from such steps to the line
    const side = (h) => {
      h.side = !!(h.t.sideItem && h.rt <= g.bus[1]);
      if (!h.side) g.tapRows.add(h.rt);
    };
    for (const h of g.internal) {
      if (!h.rail) continue;
      side(h);
      if (h.s && !h.s.sideItem) g.feedRows.add(h.rs);
    }
    for (const h of g.ins) side(h);
    for (const h of g.outs) if (!h.s.sideItem) g.feedRows.add(h.rs);
    for (const tp of g.taps.values()) tp.w = tp.vars.length ? Math.round(units(label(tp.vars)) * 6.1 + 8) : 0;
  }

  /** Bundled: how much more room there is under row r, for the stretches between the line and the steps. */
  function gapExtra(v, r) {
    const g = v.g;
    if (!g.busMode || !g.bus) return 0;
    return (g.feedRows.has(r) ? 10 : 0) + (g.tapRows.has(r + 1) ? 14 : 0);
  }

  /**
   * Where the line runs beside each row it passes: right of the row, with
   * room for the names of what the last step of a row takes from it. It steps
   * outwards where a wider row comes. It comes back in only when every row
   * still to come is a good deal narrower, so it goes out, then in, and does
   * not follow every card. `rights[r]` is the right end of row r, `lasts[r]`
   * its last step (null: the container's card).
   */
  function railXs(v, rights, lasts) {
    const g = v.g;
    const b0 = g.bus[0];
    const b1 = g.bus[1];
    let room = G.rail;
    for (let r = b0; r <= b1; r++) {
      const c = lasts[r];
      const tp = c && !c.region ? g.taps.get(c.key) : null;
      if (tp && tp.w) room = Math.max(room, tp.w + 32);
    }
    const need = [];
    for (let r = b0; r <= b1; r++) need.push(Math.ceil(rights[r] + room));
    const ahead = need.slice(); // the most any row from here on needs
    for (let i = ahead.length - 2; i >= 0; i--) ahead[i] = Math.max(ahead[i], ahead[i + 1]);
    const xs = [];
    let x = -Infinity;
    for (let i = 0; i < need.length; i++) {
      if (x - ahead[i] > G.railIn) x = ahead[i];
      else if (need[i] > x) {
        // going out: rows just ahead that need a little more come along, instead of a step at each
        let to = need[i];
        for (let k = i + 1; k < need.length && need[k] - to <= G.railStep; k++) to = Math.max(to, need[k]);
        x = to;
      }
      xs.push(x);
    }
    return xs;
  }

  /** x of the line of `v` beside row r. */
  function railAt(v, r) {
    const b = v.g.bus;
    return v.g.busXs[clamp(r, b[0], b[1]) - b[0]];
  }

  /**
   * The line from beside row r1 to beside row r2: where it steps sideways on
   * the way, half-way between two rows. What leaves the row above joins the
   * line before the step, what goes to the row below leaves it after.
   */
  function railRun(v, pts, r1, r2) {
    for (let r = r1; r < r2; r++) {
      const a = railAt(v, r);
      const b = railAt(v, r + 1);
      if (Math.abs(a - b) < 0.5) continue;
      const y = Math.round((rowBottom(v, r) + rowTop(v, r + 1)) / 2);
      pts.push({ x: a, y }, { x: b, y });
    }
  }

  /** Did the edge come along the line of the container around `v`, and from there sideways into `v`? */
  function viaSide(v, h) {
    const p = h.prev;
    return !!(p && p.rail && p.side);
  }

  function toSide(v, h) {
    const n = h.next;
    return !!(v.sideItem && n && (n.kind === 'out' || n.rail));
  }

  /**
   * A hop along the line of `v`: on to the line, down it, and off it. The
   * last step of a row is reached and left sideways; the others through the
   * space above and below their row.
   */
  function railPoints(v, h) {
    const g = v.g;
    const pts = [];
    let r1;
    if (h.kind === 'in') {
      r1 = 0;
      pts.push({ x: railAt(v, 0), y: viaSide(v, h) ? g.sideIn : 0 });
    } else {
      const s = h.s;
      r1 = h.rs;
      const x1 = railAt(v, r1);
      if (!s) {
        const y = v.cy + feedY(v);
        pts.push({ x: v.cx + v.cw, y }, { x: x1, y });
      } else {
        const deep = !!(h.sk && s.g && s.g.outX && s.g.outX.has(h.sk)); // it comes out of the region `s`
        if (s.sideItem) {
          const y = s.ly + (s.region ? s.g.sideOut : feedY(s));
          pts.push({ x: s.lx + (deep ? s.g.outX.get(h.sk) : s.bw), y }, { x: x1, y });
        } else {
          const x = s.lx + (deep ? s.g.outX.get(h.sk) : s.region ? s.ax : s.cw - Math.min(16, s.cw / 4));
          const y = rowBottom(v, r1) + G.feed;
          pts.push({ x, y: s.ly + s.bh }, { x, y }, { x: x1, y });
        }
      }
    }
    if (h.kind === 'out') {
      railRun(v, pts, r1, g.last);
      pts.push({ x: railAt(v, g.last), y: toSide(v, h) ? g.sideOut : v.bh });
      return pts;
    }
    const t = h.t;
    const tp = h.own ? g.taps.get(t.key) : null;
    const w = tp ? tp.w : 0;
    if (h.side) {
      railRun(v, pts, r1, h.rt);
      const x2 = railAt(v, h.rt);
      if (!h.own) {
        const y = t.ly + t.g.sideIn;
        pts.push({ x: x2, y }, { x: t.lx + t.g.inX.get(h.tk), y });
      } else {
        const y = t.ly + t.cy + tapY(t);
        // a closed stage is drawn as a stack of cards: the arrow stops at the stack
        const x = t.lx + t.cx + t.cw + (t.kind === 'group' && !t.open ? 6 : 0);
        pts.push({ x: x2, y }, { x: x + 1, y, side: true });
        h.link.seg0 = [{ x: x + 14, y }, { x: x + 14 + w, y }];
      }
    } else {
      // through the space above the row (where the line ends above a row, it is where it was beside the last one)
      railRun(v, pts, r1, h.rt);
      const x2 = railAt(v, h.rt);
      const y = rowTop(v, h.rt) - G.tap;
      if (!h.own) {
        const x = t.lx + t.g.inX.get(h.tk);
        pts.push({ x: x2, y }, { x, y }, { x, y: t.ly });
      } else {
        const p = inPoint(t, BUS, true);
        pts.push({ x: x2, y }, { x: p.x, y }, p);
        // the names go on the stretch that comes from the line, if it is long enough for them
        const right = x2 >= p.x ? x2 - p.x >= w + 20 : x2 - p.x > -(w + 20);
        h.link.seg0 = right ? [{ x: p.x + 8, y }, { x: p.x + 8 + w, y }] : [{ x: p.x - 8 - w, y }, { x: p.x - 8, y }];
      }
    }
    return pts;
  }

  // -------------------------------------------------------------------- rows
  /** Arms of a branch or try sit side by side; a `finally` goes below them. */
  function armRows(v) {
    const arms = v.children.filter((c) => !isFinally(c));
    const fin = v.children.filter(isFinally);
    const rows = [];
    if (arms.length) rows.push(arms);
    if (fin.length) rows.push(fin);
    return rows;
  }

  /**
   * Steps in execution order, packed into rows. A step starts a new row when
   * it takes data from a step of the current row; otherwise it joins the row.
   */
  function stepRows(v) {
    const deps = new Map(); // item key -> keys of the items it takes data from
    for (const h of v.g.internal) {
      if (!h.s || !h.link.pairs.length) continue;
      if (!deps.has(h.t.key)) deps.set(h.t.key, new Set());
      deps.get(h.t.key).add(h.s.key);
    }
    const rows = [];
    let cur = null;
    for (const c of v.children) {
      const alone = c.kind === 'callref' || FR.isTerminal(c);
      const io = !!(c.node && (c.node.io || []).length);
      let fresh = !cur || alone || cur.alone || cur.items.length >= G.maxRow || cur.width + G.gapX + c.bw > G.maxRowW || (io && cur.io);
      if (!fresh) {
        const need = deps.get(c.key);
        if (need) for (const it of cur.items) if (need.has(it.key)) { fresh = true; break; }
      }
      if (fresh) {
        cur = { items: [], alone, io: false, width: -G.gapX };
        rows.push(cur);
      }
      cur.items.push(c);
      cur.width += G.gapX + c.bw;
      cur.io = cur.io || io;
    }
    return rows.map((r) => r.items);
  }

  // ----------------------------------------------------------------- measure
  function measure(v, bus) {
    const card = cardSize(v);
    v.cw = card.w;
    v.ch = card.h;
    v.ch0 = card.base || card.h; // without a value panel
    v.ports = null;
    v.region = !!(v.open && v.children.length);
    if (!v.region) {
      v.bw = v.cw;
      v.bh = v.ch;
      v.ax = v.cw / 2;
      v.cx = 0;
      v.cy = 0;
      return;
    }
    for (const c of v.children) measure(c, bus);
    const g = gOf(v);
    const pad = padOf(v);

    // rows, measured from the axis (the vertical line through the container's own card)
    const rows = [{ items: [], y: pad.t, h: v.ch, left: v.cw / 2, right: v.cw / 2 }];
    g.rowOf = new Map();
    let y = pad.t + v.ch + G.headGap;
    for (const items of v.layout === 'h' ? armRows(v) : stepRows(v)) {
      const row = { items, y, h: 0, left: 0, right: 0 };
      let total = G.gapX * (items.length - 1);
      for (const c of items) {
        total += c.bw;
        row.h = Math.max(row.h, c.bh);
      }
      // a step alone in its row lines up with the cards above and below it
      let x = items.length === 1 ? -items[0].ax : -total / 2;
      row.left = -x;
      row.right = total + x;
      for (const c of items) {
        c.rel = x;
        c.ly = y;
        c.sideItem = c === items[items.length - 1];
        x += c.bw + G.gapX;
        g.rowOf.set(c.key, rows.length);
      }
      rows.push(row);
      y += row.h + G.rowGap;
    }
    y -= G.rowGap;
    const last = rows.length - 1;
    const center = (c) => c.rel + c.ax;
    if (bus) {
      busPlan(v, last);
      // the rows again, with room for the stretches between the line and the steps
      y = pad.t + v.ch + G.headGap + gapExtra(v, 0);
      for (let r = 1; r <= last; r++) {
        rows[r].y = y;
        for (const c of rows[r].items) c.ly = y;
        y += rows[r].h + (r < last ? G.rowGap + gapExtra(v, r) : 0);
      }
    }

    // lanes: one per source whose edges have to pass at least one row
    const trunks = new Map();
    const want = (key, r1, r2, lean, side) => {
      if (r2 < r1) return;
      let tr = trunks.get(key);
      if (!tr) trunks.set(key, (tr = { key, r1, r2, lean: 0, n: 0, dflt: side, first: false }));
      tr.r1 = Math.min(tr.r1, r1);
      tr.r2 = Math.max(tr.r2, r2);
      tr.lean += lean;
      tr.n += 1;
    };
    for (const h of bus ? [] : g.internal) {
      h.rs = h.s ? g.rowOf.get(h.s.key) : 0;
      h.rt = g.rowOf.get(h.t.key);
      if (h.rt <= h.rs) {
        h.link.flat = true; // side by side: drawn straight across
        continue;
      }
      if (h.rt > h.rs + 1) want(h.key, h.rs + 1, h.rt - 1, ((h.s ? center(h.s) : 0) + center(h.t)) / 2, 1);
    }
    for (const h of bus ? [] : g.ins) {
      h.rt = g.rowOf.get(h.t.key);
      want(h.key, 0, h.rt - 1, center(h.t), -1);
    }
    for (const h of bus ? [] : g.outs) {
      h.rs = g.rowOf.get(h.s.key);
      if (h.rs < last) want(h.key, h.rs + 1, last, center(h.s), 1);
    }
    if (v.kind === 'loop' && last >= 1) {
      // the way back to the top of a loop keeps the lane next to its steps
      trunks.set('~loop', { key: '~loop', r1: 1, r2: last, lean: 0, n: 1, dflt: -1, first: true, fixed: true });
    }
    const occL = rows.map((r) => r.left + G.laneClear);
    const occR = rows.map((r) => r.right + G.laneClear);
    const order = Array.from(trunks.values()).sort(
      (p, q) => (p.first ? 0 : 1) - (q.first ? 0 : 1) || p.r2 - p.r1 - (q.r2 - q.r1) || p.r1 - q.r1 || (p.key < q.key ? -1 : p.key > q.key ? 1 : 0)
    );
    let reachL = 0;
    let reachR = 0;
    for (const tr of order) {
      const lean = tr.lean / tr.n;
      tr.side = tr.fixed ? tr.dflt : lean < -6 ? -1 : lean > 6 ? 1 : tr.dflt;
      const occ = tr.side < 0 ? occL : occR;
      // A lane keeps close to the rows it passes: it steps outwards where a
      // wider row comes, and never back in. The way back up a loop is one
      // straight line.
      let d = 0;
      if (tr.fixed) for (let r = tr.r1; r <= tr.r2; r++) d = Math.max(d, occ[r]);
      tr.d = [];
      for (let r = tr.r1; r <= tr.r2; r++) {
        d = Math.max(d, occ[r]);
        tr.d.push(d);
        occ[r] = d + G.lane;
      }
      if (tr.side < 0) reachL = Math.max(reachL, d);
      else reachR = Math.max(reachR, d);
    }
    let L = reachL ? reachL + 8 : 0;
    let R = reachR ? reachR + 8 : 0;
    for (const row of rows) {
      L = Math.max(L, row.left + pad.x);
      R = Math.max(R, row.right + pad.x);
    }
    let rail = null; // the line, measured from the axis
    if (bus && g.bus) {
      rail = railXs(v, rows.map((row) => row.right), rows.map((row) => (row.items.length ? row.items[row.items.length - 1] : null)));
      R = Math.max(R, Math.max.apply(null, rail) + G.railPad);
    }
    L = Math.ceil(L);
    R = Math.ceil(R);

    v.ax = L;
    v.bw = L + R;
    v.bh = y + pad.b;
    if (rail && g.outs.length) v.bh = Math.max(v.bh, y + G.feed + 8); // room to leave below the last row
    v.cx = L - v.cw / 2;
    v.cy = pad.t;
    for (const c of v.children) c.lx = L + c.rel;
    g.busXs = rail ? rail.map((x) => L + x) : null;
    g.rows = rows;
    g.last = last;
    g.trunks = trunks;
    finish(v);
  }

  /** Spread the edges that arrive at one card along its top, ordered by where each comes from. */
  function spread(arrivals) {
    for (const entry of arrivals.values()) {
      const t = entry.t;
      const list = Array.from(entry.from.entries()).sort((p, q) => p[1] - q[1] || (p[0] < q[0] ? -1 : p[0] > q[0] ? 1 : 0));
      const lo = t.cx + Math.min(16, t.cw / 4);
      const hi = t.cx + t.cw - Math.min(16, t.cw / 4);
      const sep = list.length > 1 ? Math.min(G.portGap, (hi - lo) / (list.length - 1)) : 0;
      const xs = list.map((item) => clamp(item[1] - t.lx, lo, hi));
      for (let i = 1; i < xs.length; i++) xs[i] = Math.max(xs[i], xs[i - 1] + sep);
      for (let i = xs.length - 1; i >= 0; i--) xs[i] = Math.min(xs[i], i === xs.length - 1 ? hi : xs[i + 1] - sep);
      t.ports = new Map();
      list.forEach((item, i) => t.ports.set(item[0], xs[i]));
    }
  }

  /** Bundled: where the line of a region meets its border, and where arrows arrive on top of each card in it. */
  function finishBus(v) {
    const g = v.g;
    g.inX = new Map();
    g.outX = new Map();
    if (g.ins.length) g.inX.set(BUS, railAt(v, 0));
    if (g.outs.length) g.outX.set(BUS, railAt(v, g.last));
    g.sideIn = v.cy + tapY(v); // beside the region's own card
    g.sideOut = rowBottom(v, g.last) + G.feed; // below its last row
    const arrivals = new Map();
    const arrive = (t, key, fromX) => {
      if (!arrivals.has(t.key)) arrivals.set(t.key, { t, from: new Map() });
      const m = arrivals.get(t.key).from;
      if (!m.has(key)) m.set(key, fromX);
    };
    for (const h of g.internal) {
      if (!h.own || h.link.flat || h.link.free) continue;
      if (!h.rail) arrive(h.t, h.key, h.s ? outX(h.s, h.sk) : v.ax);
      else if (!h.side) arrive(h.t, BUS, railAt(v, h.rt));
    }
    for (const h of g.ins) if (h.own && !h.link.free && !h.side) arrive(h.t, BUS, railAt(v, h.rt));
    spread(arrivals);
  }

  /** Where edges cross a region's border, and where they arrive on each card in it. */
  function finish(v) {
    const g = v.g;
    if (g.busMode) return finishBus(v);
    const last = g.last;
    // where bundles cross this region's border, for the parent to connect to
    g.inX = new Map();
    for (const h of g.ins) if (!g.inX.has(h.key)) g.inX.set(h.key, trunkX(v, h.key, 0));
    g.outX = new Map();
    for (const h of g.outs) {
      if (g.outX.has(h.key)) continue;
      g.outX.set(h.key, h.rs === last ? outX(h.s, h.key) : trunkX(v, h.key, last));
    }

    // arrival points along the top of each card, ordered by where the edge comes from
    const arrivals = new Map();
    const arrive = (t, key, fromX) => {
      if (!arrivals.has(t.key)) arrivals.set(t.key, { t, from: new Map() });
      const m = arrivals.get(t.key).from;
      if (!m.has(key)) m.set(key, fromX);
    };
    for (const h of g.internal) {
      if (!h.own || h.link.flat || h.link.free) continue; // a free link is drawn straight to the card, not to a port
      arrive(h.t, h.key, h.rt === h.rs + 1 ? (h.s ? outX(h.s, h.key) : v.ax) : trunkX(v, h.key, h.rt - 1));
    }
    for (const h of g.ins) if (h.own) arrive(h.t, h.key, g.inX.get(h.key));
    // each edge arrives as nearly straight above where it comes from as the card allows
    spread(arrivals);
  }

  // Hop geometry, in the coordinates of the container `v`.
  /** x of the lane of source `key` where it passes row `r`. */
  function trunkX(v, key, r) {
    const tr = v.g.trunks.get(key);
    return tr.x ? tr.x[r - tr.r1] : v.ax + tr.side * tr.d[r - tr.r1];
  }

  /** The straight runs of a lane beside rows r1..r2, top to bottom. */
  function lanePoints(v, key, r1, r2) {
    const pts = [];
    for (let r = r1; r <= r2; r++) {
      const x = trunkX(v, key, r);
      pts.push({ x, y: rowTop(v, r) - G.bend }, { x, y: rowBottom(v, r) + G.bend });
    }
    return pts;
  }

  /** x, within the parent, at which edges of source `key` leave the item `s`. */
  function outX(s, key) {
    if (s.key === key || !s.g || !s.g.outX || !s.g.outX.has(key)) return s.lx + s.ax;
    return s.lx + s.g.outX.get(key);
  }

  /**
   * Where an edge of source `key` leaves the item `s` (or the container's own
   * card when `s` is null). An edge bound for a lane (`r` is the first row the
   * lane passes) leaves from the corner on that lane's side, so it does not
   * sweep across the edges going straight down; in the network view, from the
   * point of the card that is nearest to the lane.
   */
  function outPoint(v, s, key, r) {
    const card = s || v;
    const own = !s || s.key === key || !s.g || !s.g.outX || !s.g.outX.has(key);
    const x0 = s ? outX(s, key) : v.ax;
    let shift = 0;
    if (own && r !== undefined) {
      const tr = v.g.trunks.get(key);
      const reach = Math.max(0, Math.min(card.cw / 2 - 18, 110));
      shift = tr.x ? clamp(trunkX(v, key, r) - x0, -reach, reach) : tr.side * reach;
    }
    if (!s) return { x: x0 + shift, y: v.cy + v.ch };
    return { x: x0 + shift, y: s.ly + s.bh };
  }

  function inPoint(t, key, own) {
    if (own) return { x: t.lx + (t.ports && t.ports.has(key) ? t.ports.get(key) : t.cx + t.cw / 2), y: t.ly + t.cy };
    return { x: t.lx + t.g.inX.get(key), y: t.ly };
  }

  function rowTop(v, r) {
    return v.g.rows[r].y;
  }

  function rowBottom(v, r) {
    return v.g.rows[r].y + v.g.rows[r].h;
  }

  function hopPoints(v, h) {
    if (h.rail) return railPoints(v, h);
    if (h.kind === 'in') {
      const pts = lanePoints(v, h.key, 0, h.rt - 1);
      pts[0].y = 0; // from the region's top border
      pts.push(inPoint(h.t, h.key, h.own));
      return pts;
    }
    if (h.kind === 'out') {
      if (h.rs === v.g.last) {
        const p0 = outPoint(v, h.s, h.key);
        return [p0, { x: p0.x, y: v.bh }];
      }
      const pts = lanePoints(v, h.key, h.rs + 1, v.g.last);
      pts[pts.length - 1].y = v.bh; // to the region's bottom border
      pts.unshift(outPoint(v, h.s, h.key, h.rs + 1));
      return pts;
    }
    const p1 = inPoint(h.t, h.own ? h.key : tkOf(h), h.own);
    if (h.rt === h.rs + 1) return [outPoint(v, h.s, skOf(h)), p1];
    const pts = lanePoints(v, h.key, h.rs + 1, h.rt - 1);
    pts.unshift(outPoint(v, h.s, h.key, h.rs + 1));
    pts.push(p1);
    return pts;
  }

  // ------------------------------------------------------------------- place
  function place(v, bx, by, out) {
    v.bx = bx;
    v.by = by;
    // x, y, w, h describe the card: that is what the canvas draws and scrolls to
    v.x = bx + v.cx;
    v.y = by + v.cy;
    v.w = v.cw;
    v.h = v.ch;
    v.headH = v.ch0;
    out.boxes.push(v);
    if (!v.region) return;
    v.rx = bx;
    v.ry = by;
    v.rw = v.bw;
    v.rh = v.bh;
    out.regions.push(v);
    for (const c of v.children) place(c, bx + c.lx, by + c.ly, out);
  }

  function f(x) {
    return Math.round(x * 10) / 10;
  }

  /**
   * A smooth path through the points: straight where two of them line up,
   * upright or level, an S-curve where they do not, and a rounded turn where
   * an upright stretch meets a level one.
   */
  function pathOf(pts) {
    const upright = (p, q) => Math.abs(p.x - q.x) < 0.5;
    const level = (p, q) => Math.abs(p.y - q.y) < 0.5;
    let d = 'M' + f(pts[0].x) + ' ' + f(pts[0].y);
    let p = pts[0]; // where the pen is
    for (let i = 1; i < pts.length; i++) {
      const q = pts[i];
      if (!upright(p, q) && !level(p, q)) {
        const m = f((p.y + q.y) / 2);
        d += ' C' + f(p.x) + ' ' + m + ' ' + f(q.x) + ' ' + m + ' ' + f(q.x) + ' ' + f(q.y);
        p = q;
        continue;
      }
      const n = pts[i + 1];
      let r = 0;
      if (n && upright(p, q) !== upright(q, n) && (upright(q, n) || level(q, n))) {
        r = Math.min(G.corner, (Math.abs(p.x - q.x) + Math.abs(p.y - q.y)) / 2, (Math.abs(n.x - q.x) + Math.abs(n.y - q.y)) / 2);
      }
      if (r < 1) {
        d += ' L' + f(q.x) + ' ' + f(q.y);
        p = q;
        continue;
      }
      const a = { x: q.x + Math.sign(p.x - q.x) * r, y: q.y + Math.sign(p.y - q.y) * r };
      const b = { x: q.x + Math.sign(n.x - q.x) * r, y: q.y + Math.sign(n.y - q.y) * r };
      d += ' L' + f(a.x) + ' ' + f(a.y) + ' Q' + f(q.x) + ' ' + f(q.y) + ' ' + f(b.x) + ' ' + f(b.y);
      p = b;
    }
    return d;
  }

  function routed(l) {
    const pts = [];
    for (const step of l.hops) {
      for (const p of hopPoints(step.v, step.h)) {
        const q = { x: step.v.bx + p.x, y: step.v.by + p.y };
        if (p.side) q.side = true; // arrives level, at the side of a card
        const prev = pts[pts.length - 1];
        if (prev && Math.abs(prev.x - q.x) < 0.5 && Math.abs(prev.y - q.y) < 0.5) continue;
        pts.push(q);
      }
    }
    if (pts.length < 2) return false;
    if (!pts[pts.length - 1].side) pts[pts.length - 1].y -= 1; // the arrowhead stops at the card's border
    l.kind = 'route';
    l.pts = pts;
    l.d = pathOf(pts);
    const end = l.hops[l.hops.length - 1].h;
    l.railed = l.hops.some((step) => step.h.rail);
    // edges that arrive at one card together (bundled: along the line, or out of one region) are named together
    l.arr = end.t ? end.t.key + '|' + end.key : null;
    // name the variables on the last stretch, next to the step that uses them
    l.segs = [];
    l.labels = [];
    if (end.rail) {
      // where the last hop said its names go, which it said in its container's own coordinates
      const o = l.hops[l.hops.length - 1].v;
      if (l.seg0) l.segs.push(l.seg0.map((p) => ({ x: o.bx + p.x, y: o.by + p.y })));
      return true;
    }
    let lastSeg = 0;
    for (let i = pts.length - 1; i >= 1; i--) {
      if (pts[i].y - pts[i - 1].y < 20) continue;
      l.segs.push([pts[i - 1], pts[i]]);
      lastSeg = i;
      break;
    }
    // and, on a long edge, also where it sets off
    if (!l.railed && l.segs.length && pts[pts.length - 1].y - pts[0].y > 420) {
      for (let i = 1; i < lastSeg; i++) {
        if (pts[i].y - pts[i - 1].y < 20 || Math.abs(pts[i].x - pts[i - 1].x) < 0.5) continue;
        l.segs.push([pts[i - 1], pts[i]]);
        break;
      }
    }
    return true;
  }

  /** The point at `t` (0..1) along the stretch from p to q, as pathOf draws it. */
  function along(p, q, t) {
    const u = 1 - t;
    const m = (p.y + q.y) / 2;
    return { x: p.x * u * u * (1 + 2 * t) + q.x * t * t * (3 - 2 * t), y: p.y * u * u * u + 3 * m * t * u + q.y * t * t * t };
  }

  /**
   * Put each edge's variable names on the edge, sliding a name along its edge
   * when it would cover a name that is already there.
   */
  function placeLabels(links, cards) {
    const grid = new Map();
    const setOff = new Set();
    const CW = 128;
    const CH = 32;
    const cells = (r, visit) => {
      for (let cx = Math.floor(r.x / CW); cx <= Math.floor((r.x + r.w) / CW); cx++) {
        for (let cy = Math.floor(r.y / CH); cy <= Math.floor((r.y + r.h) / CH); cy++) {
          if (visit(cx + ':' + cy)) return true;
        }
      }
      return false;
    };
    const taken = (r) =>
      cells(r, (key) => (grid.get(key) || []).some((o) => r.x < o.x + o.w + 3 && o.x < r.x + r.w + 3 && r.y < o.y + o.h && o.y < r.y + r.h));
    const put = (r) =>
      cells(r, (key) => {
        if (!grid.has(key)) grid.set(key, []);
        grid.get(key).push(r);
        return false;
      });
    // network view: a curve may pass behind a card, and its name must not end up there
    for (const c of cards || []) put({ x: c.x, y: c.y, w: c.w, h: c.h });
    // parameters are drawn for the selected step only: their names come last, so that they
    // do not take the room of a name that is always shown
    for (const l of links.filter((x) => !x.param).concat(links.filter((x) => x.param))) {
      if (!l.label) continue;
      const w = Math.round(units(l.label) * 6.1 + 8);
      if (l.curve) {
        let best = null;
        for (const t of [0.5, 0.62, 0.38, 0.74, 0.26, 0.86, 0.14]) {
          const p = bezier(l.curve[0], l.curve[1], l.curve[2], l.curve[3], t);
          const r = { x: p.x - w / 2, y: p.y - 7, w, h: 14 };
          if (!best) best = r;
          if (!taken(r)) {
            best = r;
            break;
          }
        }
        put(best);
        l.labels.push({ x: f(best.x + w / 2), y: f(best.y + 7), w });
        continue;
      }
      if (l.kind !== 'route') {
        for (const p of l.labels) p.w = w;
        continue;
      }
      for (let i = 0; i < l.segs.length; i++) {
        const seg = l.segs[i];
        if (i > 0) {
          // edges out of one step set off together: name what they carry once, not once per edge
          const once = l.a.key + '|' + l.label;
          if (setOff.has(once)) continue;
          setOff.add(once);
        }
        let best = null;
        let free = false;
        // along the edge first, then beside it
        for (const side of [0, 1, -1]) {
          for (const t of [0.5, 0.34, 0.66, 0.2, 0.8]) {
            const p = along(seg[0], seg[1], t);
            const r = { x: p.x - w / 2 + side * (w / 2 + 5), y: p.y - 7, w, h: 14 };
            if (!best) best = r;
            if (!taken(r)) {
              best = r;
              free = true;
              break;
            }
          }
          if (free) break;
        }
        // where several edges meet there is not room for every name: an edge keeps its name in its
        // tooltip, and shows it when one of its ends is selected
        if (!free && i === 0 && l.segs.length === 1) l.crowded = true;
        put(best);
        l.labels.push({ x: f(best.x + w / 2), y: f(best.y + 7), w, crowded: !free });
      }
    }
  }

  function holds(a, b) {
    for (let p = b.parentV; p; p = p.parentV) if (p === a) return true;
    return false;
  }

  /** The point at `t` (0..1) on a cubic Bézier curve. */
  function bezier(p0, c1, c2, p1, t) {
    const u = 1 - t;
    return {
      x: u * u * u * p0.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * p1.x,
      y: u * u * u * p0.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * p1.y,
    };
  }

  /**
   * Network view: one curve from a step to another, wherever the two are.
   * It leaves and arrives on the sides that face each other: downwards when
   * the target is below, sideways when it is beside, and around the left when
   * it is above.
   */
  function connect(l) {
    const a = l.a;
    const b = l.b;
    // an opened container hands on what it made from the bottom of its region
    const A = a.region && !holds(a, b) ? { x: a.rx, y: a.ry, w: a.rw, h: a.rh, mid: a.y - a.ry + a.ch0 / 2 } : { x: a.x, y: a.y, w: a.w, h: a.h, mid: a.ch0 / 2 };
    const B = { x: b.x, y: b.y, w: b.w, h: b.h, mid: b.ch0 / 2 };
    const acx = A.x + A.w / 2;
    const bcx = B.x + B.w / 2;
    const lean = (from, to, w) => from + clamp((to - from) * 0.4, -Math.max(0, w / 2 - 16), Math.max(0, w / 2 - 16));
    let p0;
    let p1;
    let c1;
    let c2;
    l.labels = [];
    if (B.y >= A.y + A.h + 10) {
      p0 = { x: lean(acx, bcx, A.w), y: A.y + A.h };
      p1 = { x: lean(bcx, acx, B.w), y: B.y - 1 };
      const m = (p0.y + p1.y) / 2;
      c1 = { x: p0.x, y: m };
      c2 = { x: p1.x, y: m };
      l.kind = 'direct';
    } else if (B.x >= A.x + A.w + 10 || A.x >= B.x + B.w + 10) {
      const right = B.x >= A.x + A.w + 10;
      // curves that meet at one card spread a little along its side, in the order they come from
      const tilt = clamp((A.y + A.mid - (B.y + B.mid)) * 0.03, -9, 9);
      p0 = { x: right ? A.x + A.w : A.x, y: A.y + A.mid - tilt };
      p1 = { x: right ? B.x - 1 : B.x + B.w + 1, y: B.y + B.mid + tilt };
      const m = (p0.x + p1.x) / 2;
      c1 = { x: m, y: p0.y };
      c2 = { x: m, y: p1.y };
      l.kind = 'side';
    } else if (A.y >= B.y + B.h + 10) {
      // back up to an earlier step (a value carried into the next round of a loop): around the left side
      p0 = { x: A.x, y: A.y + A.mid };
      p1 = { x: B.x - 1, y: B.y + B.mid };
      const bulge = clamp(Math.abs(p0.y - p1.y) * 0.32, 26, 130);
      c1 = { x: p0.x - bulge, y: p0.y };
      c2 = { x: p1.x - bulge, y: p1.y };
      l.kind = 'back';
    } else {
      // the two overlap: nothing sensible to draw but the shortest line
      p0 = { x: acx, y: A.y + A.mid };
      p1 = { x: bcx, y: B.y + B.mid };
      c1 = p0;
      c2 = p1;
      l.kind = 'direct';
    }
    l.pts = [p0, p1];
    l.d = 'M' + f(p0.x) + ' ' + f(p0.y) + ' C' + f(c1.x) + ' ' + f(c1.y) + ' ' + f(c2.x) + ' ' + f(c2.y) + ' ' + f(p1.x) + ' ' + f(p1.y);
    l.curve = [p0, c1, c2, p1]; // placeLabels() puts the name somewhere along it
  }

  /** Edges that are not routed through lanes: straight across a row, backwards, or shown on request. */
  function direct(l, free) {
    const a = l.a;
    const b = l.b;
    const ay = a.y + a.ch0 / 2;
    const by = b.y + b.ch0 / 2;
    l.labels = [];
    if (free && (!l.flat || l.free)) return connect(l);
    if (l.flat) {
      // neighbours in a row
      const leftToRight = b.bx >= a.bx;
      const x1 = leftToRight ? a.bx + a.bw : a.bx;
      const x2 = leftToRight ? b.bx - 1 : b.bx + b.bw + 1;
      const yy = Math.min(ay, by);
      l.kind = 'row';
      l.pts = [{ x: x1, y: yy }, { x: x2, y: yy }];
      l.d = 'M' + f(x1) + ' ' + f(yy) + ' L' + f(x2) + ' ' + f(yy);
      if (l.pairs.length) l.labels.push({ x: f((x1 + x2) / 2), y: f(yy - 7) });
      return;
    }
    if (b.y >= a.y + a.h + 8) {
      // downwards, as the crow flies
      const x1 = a.x + a.w / 2;
      const y1 = a.y + a.h;
      const x2 = b.x + b.w / 2;
      const y2 = b.y - 1;
      l.kind = 'direct';
      l.pts = [{ x: x1, y: y1 }, { x: x2, y: y2 }];
      l.d = pathOf(l.pts);
      l.labels.push({ x: f(x2 + (x1 - x2) * 0.12), y: f(y2 - Math.min(22, (y2 - y1) / 2)) });
      return;
    }
    // back up to an earlier step (a value carried into the next round of a loop): around the left side
    const bulge = clamp(Math.abs(ay - by) * 0.32, 26, 130);
    l.kind = 'back';
    l.pts = [{ x: a.x, y: ay }, { x: b.x - 1, y: by }];
    l.d = 'M' + f(a.x) + ' ' + f(ay) + ' C' + f(a.x - bulge) + ' ' + f(ay) + ' ' + f(b.x - bulge) + ' ' + f(by) + ' ' + f(b.x - 1) + ' ' + f(by);
    l.labels.push({ x: f(Math.min(a.x, b.x) - bulge * 0.62), y: f((ay + by) / 2) });
  }

  /** The arrow from the end of a loop's body back to its header. */
  function loopBack(v) {
    const tr = v.g.trunks.get('~loop');
    const lx = v.bx + trunkX(v, '~loop', tr.r1);
    const yb = v.by + rowBottom(v, v.g.last) + 9;
    const hy = v.y + v.ch0 / 2;
    const r = 7;
    const d =
      'M' + f(v.bx + v.ax) + ' ' + f(yb) +
      ' L' + f(lx + r) + ' ' + f(yb) +
      ' Q' + f(lx) + ' ' + f(yb) + ' ' + f(lx) + ' ' + f(yb - r) +
      ' L' + f(lx) + ' ' + f(hy + r) +
      ' Q' + f(lx) + ' ' + f(hy) + ' ' + f(lx + r) + ' ' + f(hy) +
      ' L' + f(v.x - 1) + ' ' + f(hy);
    return { key: v.key + '|~loop', a: v, b: v, vars: [], pairs: [], ctl: 'repeat', param: false, back: false, kind: 'loop', d, labels: [], pts: [{ x: v.bx + v.ax, y: yb }, { x: v.x - 1, y: hy }] };
  }

  /**
   * Lay out a view (the result of FR.buildView) as a graph.
   * Returns the cards in paint order (parents first), the regions of opened
   * containers, and the links with their paths.
   */
  /**
   * Bundled: edges that arrive at one card together carry one name between
   * them. The first of them holds it (`grp`); the canvas writes on it what
   * the edges it is drawing carry.
   */
  function nameTogether(links) {
    const groups = new Map();
    for (const l of links) {
      if (l.kind !== 'route' || !l.arr) continue;
      if (!groups.has(l.arr)) groups.set(l.arr, []);
      groups.get(l.arr).push(l);
    }
    for (const list of groups.values()) {
      if (list.length < 2) continue;
      const vars = [];
      for (const l of list) for (const name of l.vars) if (vars.indexOf(name) < 0) vars.push(name);
      list[0].grp = list;
      list[0].label = label(vars);
      for (let i = 1; i < list.length; i++) {
        list[i].label = '';
        list[i].inGrp = true;
      }
    }
  }

  // What the network view (net.js) shares with this one.
  const parts = { G, cardSize, padOf, gOf, armRows, stepRows, finish, clamp, busPlan, railXs, gapExtra };

  /**
   * `opts.free` lays the same rows out as a network (net.js): nothing is tied
   * to one axis, long edges pass between the cards, and `opts.moved` (a Map of
   * node key -> [dx, dy]) puts steps where the reader dragged them.
   * `opts.bus` bundles the data flow: one line per container for everything
   * that has to pass a row (see "the line" above).
   */
  function graphLayout(view, model, opts) {
    const viewRoot = view.root;
    const free = !!(opts && opts.free && FR.netMeasure);
    const bus = !!(opts && opts.bus);
    const moved = free && opts.moved && opts.moved.size ? opts.moved : null;
    index(viewRoot, moved, opts && opts.read);
    const links = dataLinks(view, model, opts && opts.exact ? opts.exact : null);
    controlLinks(view, links);
    register(links, bus);
    if (free) FR.netMeasure(viewRoot, parts, moved, bus);
    else measure(viewRoot, bus);
    const out = { mode: 'graph', free, bus, boxes: [], regions: [], links: [], width: 0, height: 0, focusX: 0, ox: 0, oy: 0 };
    place(viewRoot, G.margin, G.margin, out);
    for (const l of links.values()) {
      l.label = label(l.vars);
      if (l.exact) {
        // drawn over the routed edges, from card to card, and never part of the layout
        l.free = true;
        connect(l);
      } else if (l.param || l.back || l.flat || !l.hops || l.free || !routed(l)) direct(l, free);
      out.links.push(l);
    }
    for (const v of out.regions) if (v.g && v.g.trunks && v.g.trunks.has('~loop')) out.links.push(loopBack(v));
    if (bus) nameTogether(out.links);
    placeLabels(out.links, free || bus ? out.boxes : null);
    out.width = viewRoot.bw + G.margin * 2;
    out.height = viewRoot.bh + G.margin * 2;
    out.focusX = viewRoot.bx + viewRoot.ax;
    // how far the picture was pushed right and down to make room for steps dragged past its top or left
    out.ox = viewRoot.sx || 0;
    out.oy = viewRoot.sy || 0;
    return out;
  }

  FR.graphMetrics = G;
  FR.says = says;
  FR.edgeLabel = label;
  FR.takes = takes;
  FR.textUnits = units;
  FR.graphLayout = graphLayout;
  if (typeof module !== 'undefined' && module.exports) module.exports = { graphLayout, graphMetrics: G, railXs };
})(typeof window !== 'undefined' ? window : globalThis);
