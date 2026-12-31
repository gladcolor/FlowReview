// Network view: places the cards of the graph view the way a graph-layout
// engine would, instead of stacking them on one axis with lanes at the sides.
// Pure geometry, no DOM, so it runs in the webview and under node:test alike.
//
// What stays the same as in the rows view (graph.js)
//   - the cards, the regions of opened containers, and which steps share a
//     row: rows still run in execution order, so a step never sits above
//     something it takes a value from;
//   - one edge per pair of steps, split into hops per container.
//
// What is different
//   - A row is not centred on its container's card. Every card is drawn
//     towards the cards it is connected to, above and below, so the picture
//     spreads sideways where the flow does.
//   - A long edge is not sent out to a lane beside the rows. It gets a slot
//     in every row it passes, between the cards, and the slots of one edge are
//     kept in line: the edge runs as straight as it can to where it is going.
//     Edges out of one step still share their slots, like a trunk.
//   - A long flow does not become one tall tower. The rows of the entry
//     function are set in columns, like the text of a newspaper: down the
//     first column, then on at the top of the next. An edge from one column
//     to another is one curve, straight from step to step.
//   - A step can be put somewhere else by hand (`moved`). The layout then
//     treats the place it came from as still taken, so nothing else jumps;
//     the edges of a moved step are drawn straight to it (see connect() in
//     graph.js).
//
// Bundled (`bus`, see "the line" in graph.js): no slots and no columns. What
// has to pass a row goes along one line on the right of the container's rows,
// so only the arrows between neighbouring rows pull the cards sideways.
//
// How: the usual layered scheme. Order the slots of each row among its cards
// by where their neighbours are, then find positions that keep every item as
// close as possible to its neighbours without overlapping (a least-squares
// problem per row, solved exactly by pooling adjacent violators), sweeping
// down and up until it settles. The same view always gives the same picture.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});

  const N = {
    rowGap: 46, // between rows: room for a curve and a label
    headGap: 34, // between a container's own card and its first row
    slotGap: 13, // between two long edges passing a row side by side
    slotClear: 16, // between a card and a long edge passing beside it
    edge: 10, // between the outermost long edge and the region's border
    colGap: 96, // between two columns of rows: room for the curves that cross over
    colMin: 1100, // a flow no taller than this stays in one column: about what fits on screen above the values panel
    colMax: 8, // most columns
    aspect: 1.35, // columns are added until the picture is about this much wider than tall
    rounds: 4, // times the slots are re-ordered
    sweeps: 6, // down-and-up sweeps per positioning
    // how strongly two things hold on to each other sideways
    wSlot: 3, // two slots of one long edge: keep it straight
    wData: 2, // a step right below a step it takes data from
    wEnd: 1, // a step and the long edge that leaves or reaches it
    wOrder: 1, // a step and the next one in execution order
    wHome: 0.3, // bundled: a step and its place in a row centred under the container's card
  };

  /**
   * Weighted least squares under an order constraint: the non-decreasing
   * sequence y that minimises sum(w[i] * (y[i] - t[i])^2).
   */
  function isotonic(t, w) {
    const sum = [];
    const wt = [];
    const cnt = [];
    for (let i = 0; i < t.length; i++) {
      sum.push(t[i] * w[i]);
      wt.push(w[i]);
      cnt.push(1);
      while (sum.length > 1 && sum[sum.length - 2] / wt[wt.length - 2] > sum[sum.length - 1] / wt[wt.length - 1]) {
        const s = sum.pop();
        const ww = wt.pop();
        const c = cnt.pop();
        sum[sum.length - 1] += s;
        wt[wt.length - 1] += ww;
        cnt[cnt.length - 1] += c;
      }
    }
    const y = [];
    for (let b = 0; b < sum.length; b++) for (let k = 0; k < cnt[b]; k++) y.push(sum[b] / wt[b]);
    return y;
  }

  /**
   * Measure the container `v`: sizes of its region, places of its children
   * and of the long edges passing through it, all in its own coordinates.
   * `P` holds what graph.js shares; `moved` is a Map of key -> [dx, dy].
   */
  function measure(v, P, moved, bus) {
    const G = P.G;
    const card = P.cardSize(v);
    v.cw = card.w;
    v.ch = card.h;
    v.ch0 = card.base || card.h; // without a value panel
    v.ports = null;
    v.sx = 0;
    v.sy = 0;
    v.region = !!(v.open && v.children.length);
    if (!v.region) {
      v.bw = v.cw;
      v.bh = v.ch;
      v.ax = v.cw / 2;
      v.cx = 0;
      v.cy = 0;
      return;
    }
    for (const c of v.children) measure(c, P, moved, bus);
    const g = P.gOf(v);
    const pad = P.padOf(v);

    // ------------------------------------------------------------ the rows
    // Row 0 holds the container's own card. An item is a card (or a child's
    // whole region) or a slot for a long edge; x is its centre.
    let ord = 0;
    const item = (real, w, ax, child, key) => ({ real, w, ax, child, key, x: 0, ord: ord++, up: [], down: [] });
    const head = item(true, v.cw, v.cw / 2, null, v.key);
    const rows = [{ y: pad.t, h: v.ch, w: v.cw, col: 0, items: [head] }];
    const itemOf = new Map();
    g.rowOf = new Map();
    for (const group of v.layout === 'h' ? P.armRows(v) : P.stepRows(v)) {
      const row = { y: 0, h: 0, w: -G.gapX, col: 0, items: [] };
      for (const c of group) {
        const it = item(true, c.bw, c.ax, c, c.key);
        itemOf.set(c.key, it);
        row.items.push(it);
        row.h = Math.max(row.h, c.bh);
        row.w += c.bw + G.gapX;
        c.sideItem = c === group[group.length - 1];
        g.rowOf.set(c.key, rows.length);
      }
      rows.push(row);
    }
    const last = rows.length - 1;
    if (bus) P.busPlan(v, last);

    // Columns. Only the entry function is set in columns: nothing enters or
    // leaves it, so no edge has to find its way in from a border. Bundled,
    // there are none: the line of a container runs down beside all its rows.
    const ncol = !bus && v.isRoot && v.layout !== 'h' ? columns(rows) : 1;
    const bottoms = [];
    for (let c = 0, r = 1; c < ncol; c++) {
      let y = c === 0 ? pad.t + v.ch + N.headGap + P.gapExtra(v, 0) : pad.t;
      let bottom = y;
      for (; r <= last && rows[r].col === c; r++) {
        rows[r].y = y;
        bottom = y + rows[r].h;
        y = bottom + N.rowGap + P.gapExtra(v, r); // bundled: room for the stretches between the line and the steps
      }
      bottoms.push(bottom);
    }

    // ------------------------------------------- long edges and their slots
    const trunks = new Map();
    const want = (key, r1, r2, side) => {
      if (r2 < r1) return;
      let tr = trunks.get(key);
      if (!tr) trunks.set(key, (tr = { key, r1, r2, side }));
      tr.r1 = Math.min(tr.r1, r1);
      tr.r2 = Math.max(tr.r2, r2);
    };
    for (const h of bus ? [] : g.internal) {
      h.rs = h.s ? g.rowOf.get(h.s.key) : 0;
      h.rt = g.rowOf.get(h.t.key);
      h.cross = rows[h.rs].col !== rows[h.rt].col;
      if (h.cross) {
        h.link.free = true; // from one column to another: one curve, step to step
        continue;
      }
      if (h.rt <= h.rs) {
        h.link.flat = true; // side by side: drawn straight across
        continue;
      }
      if (h.rt > h.rs + 1) want(h.key, h.rs + 1, h.rt - 1, 1);
    }
    for (const h of bus ? [] : g.ins) {
      h.rt = g.rowOf.get(h.t.key);
      want(h.key, 0, h.rt - 1, -1);
    }
    for (const h of bus ? [] : g.outs) {
      h.rs = g.rowOf.get(h.s.key);
      if (h.rs < last) want(h.key, h.rs + 1, last, 1);
    }
    const pending = rows.map(() => ({ left: [], right: [] }));
    for (const tr of trunks.values()) {
      tr.slots = [];
      for (let r = tr.r1; r <= tr.r2; r++) {
        const it = item(false, 0, 0, null, tr.key);
        tr.slots.push(it);
        // to start with: edges from outside on the left, the others on the right
        (tr.side < 0 ? pending[r].left : pending[r].right).push(it);
      }
    }
    rows.forEach((row, r) => {
      row.items = pending[r].left.concat(row.items, pending[r].right);
    });

    // --------------------------------------------- who pulls on whom sideways
    // Between an item of one row and an item of the next: `uo` and `lo` are
    // where the edge touches each of them, measured from its left side.
    const tied = new Set();
    const tie = (u, uo, l, lo, w) => {
      const id = u.ord + ':' + l.ord;
      if (tied.has(id)) return;
      tied.add(id);
      u.down.push({ it: l, o: lo, me: uo, w });
      l.up.push({ it: u, o: uo, me: lo, w });
    };
    const slot = (key, r) => {
      const tr = trunks.get(key);
      return tr.slots[r - tr.r1];
    };
    const leaves = (s, key) => (s && s.key !== key && s.g && s.g.outX && s.g.outX.has(key) ? s.g.outX.get(key) : s ? s.ax : head.ax);
    const reaches = (t, key, own) => (own || !t.g || !t.g.inX || !t.g.inX.has(key) ? t.ax : t.g.inX.get(key));
    for (const tr of trunks.values()) for (let i = 0; i + 1 < tr.slots.length; i++) tie(tr.slots[i], 0, tr.slots[i + 1], 0, N.wSlot);
    for (const h of g.internal) {
      if (h.rt <= h.rs || h.cross) continue;
      const s = h.s ? itemOf.get(h.s.key) : head;
      const t = itemOf.get(h.t.key);
      if (h.rt === h.rs + 1) {
        // bundled, what comes out of a region does so at its line, at one side: the regions
        // are lined up on their own cards all the same, so that the flow reads straight down
        if (bus) {
          // From the last step of one row to the first of the next, the order of execution is a
          // carriage return, not a reason to stand under each other: on real code (a dozen
          // independent statements, two to a row) it walked every row one card further right.
          // What hands on data pulls, and so do two steps that are alone in their rows.
          const data = h.link.pairs.length > 0;
          const lone = rows[h.rs].items.length === 1 && rows[h.rt].items.length === 1;
          if (data || lone) tie(s, h.s ? h.s.ax : head.ax, t, h.t.ax, data ? N.wData : N.wOrder);
        } else tie(s, leaves(h.s, h.key), t, reaches(h.t, h.key, h.own), h.link.pairs.length ? N.wData : N.wOrder);
      } else if (!bus) {
        tie(s, leaves(h.s, h.key), slot(h.key, h.rs + 1), 0, N.wEnd);
        tie(slot(h.key, h.rt - 1), 0, t, reaches(h.t, h.key, h.own), N.wEnd);
      }
    }
    for (const h of bus ? [] : g.ins) tie(slot(h.key, h.rt - 1), 0, itemOf.get(h.t.key), reaches(h.t, h.key, h.own), N.wEnd);
    for (const h of bus ? [] : g.outs) if (h.rs < last) tie(itemOf.get(h.s.key), leaves(h.s, h.key), slot(h.key, h.rs + 1), 0, N.wEnd);

    // ------------------------------------------------------------ positions
    const gap = (a, b) => (a.real && b.real ? G.gapX : a.real || b.real ? N.slotClear : N.slotGap);
    const sep = (a, b) => a.w / 2 + b.w / 2 + gap(a, b);
    /** Where the neighbours on the given sides would like the centre of `it` to be. */
    const pull = (it, up, down) => {
      let s = 0;
      let w = 0;
      if (up) for (const n of it.up) { s += (n.it.x - n.it.w / 2 + n.o - n.me + it.w / 2) * n.w; w += n.w; }
      if (down) for (const n of it.down) { s += (n.it.x - n.it.w / 2 + n.o - n.me + it.w / 2) * n.w; w += n.w; }
      return w ? { x: s / w, w } : null;
    };
    const pack = (row) => {
      const its = row.items;
      its[0].x = 0;
      for (let i = 1; i < its.length; i++) its[i].x = its[i - 1].x + sep(its[i - 1], its[i]);
      const a = its[0];
      const b = its[its.length - 1];
      const mid = (a.x - a.w / 2 + b.x + b.w / 2) / 2;
      for (const it of its) {
        it.x -= mid;
        it.home = it.x; // where it stands when nothing pulls it: its row centred
      }
    };
    /** Put the items of a row as near as the order allows to where their neighbours pull them. */
    const settle = (row, up, down) => {
      const its = row.items;
      const t = [];
      const w = [];
      let off = 0;
      const offs = [];
      for (let i = 0; i < its.length; i++) {
        if (i) off += sep(its[i - 1], its[i]);
        offs.push(off);
        const p = pull(its[i], up, down);
        if (bus && p) {
          // bundled: a step also keeps to its place in the centred row, so that a chain of
          // one-sided pulls does not carry the rows off to one side
          t.push((p.x * p.w + its[i].home * N.wHome) / (p.w + N.wHome) - off);
          w.push(p.w + N.wHome);
          continue;
        }
        t.push((p ? p.x : its[i].x) - off);
        w.push(p ? p.w : 0.02); // nothing pulls on it from that side: it stays, but gives way
      }
      const yy = isotonic(t, w);
      for (let i = 0; i < its.length; i++) its[i].x = yy[i] + offs[i];
    };
    const relax = (sweeps) => {
      for (let i = 0; i < sweeps; i++) {
        for (let r = 1; r <= last; r++) settle(rows[r], true, false);
        for (let r = last - 1; r >= 0; r--) settle(rows[r], false, true);
      }
      for (let i = 0; i < 4; i++) for (let r = 0; r <= last; r++) settle(rows[r], true, true);
    };
    /** Edges between neighbouring rows that cross each other. */
    const crossings = () => {
      let n = 0;
      for (let r = 0; r < last; r++) {
        const segs = [];
        for (const it of rows[r].items) for (const d of it.down) segs.push([it.x - it.w / 2 + d.me, d.it.x - d.it.w / 2 + d.o]);
        for (let i = 0; i < segs.length; i++) {
          for (let j = i + 1; j < segs.length; j++) {
            if ((segs[i][0] - segs[j][0]) * (segs[i][1] - segs[j][1]) < -0.25) n++;
          }
        }
      }
      return n;
    };
    /**
     * Move the slots of a row to where their neighbours are. The cards of a
     * row keep their order, which is the order of execution.
     */
    const reorder = (row, up, down) => {
      for (const it of row.items) {
        const p = it.real ? null : pull(it, up, down);
        it.k = p ? p.x : it.x;
      }
      const before = row.items.map((it) => it.ord).join(',');
      row.items.sort((a, b) => a.k - b.k || a.ord - b.ord);
      return before !== row.items.map((it) => it.ord).join(',');
    };

    for (const row of rows) pack(row);
    relax(N.sweeps);
    if (trunks.size) {
      let best = { n: crossings(), order: rows.map((row) => row.items.slice()), xs: rows.map((row) => row.items.map((it) => it.x)) };
      for (let round = 0; round < N.rounds && best.n > 0; round++) {
        let changed = false;
        for (let r = 1; r <= last; r++) changed = reorder(rows[r], true, false) || changed;
        for (let r = last - 1; r >= 0; r--) changed = reorder(rows[r], false, true) || changed;
        if (!changed) break;
        relax(N.sweeps);
        const n = crossings();
        if (n < best.n) best = { n, order: rows.map((row) => row.items.slice()), xs: rows.map((row) => row.items.map((it) => it.x)) };
      }
      rows.forEach((row, r) => {
        row.items = best.order[r];
        row.items.forEach((it, i) => { it.x = best.xs[r][i]; });
      });
    }

    // -------------------------------------------- the region and what is in it
    // Each column has been placed on its own; now they are put side by side.
    const L = [];
    const R = [];
    for (let c = 0; c < ncol; c++) {
      L.push(Infinity);
      R.push(-Infinity);
    }
    let bodyLeft = Infinity; // the leftmost thing in the rows below the container's card
    rows.forEach((row, r) => {
      for (const it of row.items) {
        const l = it.x - it.w / 2;
        L[row.col] = Math.min(L[row.col], l - (it.real ? 0 : N.edge));
        R[row.col] = Math.max(R[row.col], it.x + it.w / 2 + (it.real ? 0 : N.edge));
        if (r >= 1) bodyLeft = Math.min(bodyLeft, l);
      }
    });
    if (v.kind === 'loop' && last >= 1) {
      // the way back to the top of a loop: one straight line, left of everything in the loop
      const x = bodyLeft - N.slotClear;
      trunks.set('~loop', { key: '~loop', r1: 1, r2: last, side: -1, slots: Array.from({ length: last }, () => ({ x })) });
      L[0] = Math.min(L[0], x - N.edge);
    }
    const shift = [];
    let x0 = pad.x;
    for (let c = 0; c < ncol; c++) {
      shift.push(x0 - Math.floor(L[c]));
      x0 += Math.ceil(R[c] - Math.floor(L[c])) + (c + 1 < ncol ? N.colGap : pad.x);
    }
    rows.forEach((row) => {
      for (const it of row.items) it.x = Math.round((it.x + shift[row.col]) * 2) / 2;
    });
    for (const tr of trunks.values()) {
      if (tr.key === '~loop') for (const s of tr.slots) s.x = Math.round((s.x + shift[0]) * 2) / 2;
      tr.x = tr.slots.map((s) => s.x);
    }
    v.bw = x0;
    v.bh = Math.max.apply(null, bottoms) + pad.b;
    g.busXs = null;
    if (bus && g.bus) {
      // the line: right of the rows it runs beside
      const ends = rows.map((row) => row.items[row.items.length - 1]);
      g.busXs = P.railXs(v, ends.map((it) => it.x + it.w / 2), ends.map((it) => it.child));
      v.bw = Math.max(v.bw, Math.max.apply(null, g.busXs) + G.railPad);
      if (g.outs.length) v.bh = Math.max(v.bh, bottoms[0] + G.feed + 8); // room to leave below the last row
    }
    v.cols = ncol;
    v.ax = head.x;
    v.cx = Math.round(head.x - v.cw / 2);
    v.cy = pad.t;
    rows.forEach((row) => {
      for (const it of row.items) {
        if (!it.child) continue;
        it.child.lx = Math.round(it.x - it.w / 2);
        it.child.ly = row.y;
      }
    });
    g.rows = rows;
    g.last = last;
    g.trunks = trunks;
    P.finish(v);

    // ---------------------------------------- steps the reader put elsewhere
    if (!moved) return;
    let left = 0;
    let top = 0;
    let right = v.bw;
    let bottom = v.bh;
    for (const c of v.children) {
      const m = c.moved ? moved.get(c.key) : null;
      if (!m) continue;
      c.lx += m[0];
      c.ly += m[1];
      left = Math.min(left, c.lx - pad.x);
      top = Math.min(top, c.ly - Math.max(pad.t, 8));
      right = Math.max(right, c.lx + c.bw + pad.x);
      bottom = Math.max(bottom, c.ly + c.bh + pad.b);
    }
    if (left < 0 || top < 0) {
      // the region grows to the left or upwards: everything in it shifts the other way
      v.sx = -left;
      v.sy = -top;
      v.ax += v.sx;
      v.cx += v.sx;
      v.cy += v.sy;
      for (const c of v.children) {
        c.lx += v.sx;
        c.ly += v.sy;
      }
      for (const row of rows) row.y += v.sy;
      for (const tr of trunks.values()) tr.x = tr.x.map((x) => x + v.sx);
      for (const m of [g.inX, g.outX]) for (const k of Array.from(m.keys())) m.set(k, m.get(k) + v.sx);
      if (g.busXs) g.busXs = g.busXs.map((x) => x + v.sx);
      if (g.busMode) {
        g.sideIn += v.sy;
        g.sideOut += v.sy;
      }
    }
    v.bw = right - left;
    v.bh = bottom - top;
  }

  /**
   * Set the rows below the first in columns of about the same height, enough
   * of them for the picture to come out wider than tall. Rows keep their
   * order: down one column, then on at the top of the next. Returns how many.
   */
  function columns(rows) {
    const last = rows.length - 1;
    let total = 0;
    let wide = 0;
    for (let r = 1; r <= last; r++) {
      total += rows[r].h + N.rowGap;
      wide = Math.max(wide, rows[r].w);
    }
    if (total <= N.colMin || last < 4) return 1;
    wide = Math.max(wide, 320) + 60; // long edges passing take room too
    let k = 1;
    while (k < N.colMax && k < last && (k * wide + (k - 1) * N.colGap) / (total / k) < N.aspect) k++;
    if (k === 1) return 1;
    // fill each column to the height they would all have if the rest were shared out evenly
    let col = 0;
    let filled = 0;
    let rest = total;
    let target = rest / k;
    for (let r = 1; r <= last; r++) {
      const h = rows[r].h + N.rowGap;
      if (filled > 0 && col < k - 1 && filled + h / 2 > target) {
        rest -= filled;
        col += 1;
        filled = 0;
        target = rest / (k - col);
      }
      rows[r].col = col;
      filled += h;
    }
    return col + 1;
  }

  FR.netMeasure = measure;
  FR.netMetrics = N;
  if (typeof module !== 'undefined' && module.exports) module.exports = { netMeasure: measure, netMetrics: N, isotonic, columns };
})(typeof window !== 'undefined' ? window : globalThis);
