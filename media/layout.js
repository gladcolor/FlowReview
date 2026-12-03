// Structured layout of the view tree. Pure geometry, no DOM.
//
// The flow reads top to bottom along a spine near the left edge of each box.
// Nested blocks (callee flows, loop bodies) indent to the right like code;
// the arms of a branch or try sit side by side. Because the graph comes from
// structured source, this needs no general graph-layout engine and is
// deterministic: the same view always gives the same picture.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});

  const M = {
    leafW: 292, // width of a step
    titleH: 30, // one-line node
    subH: 17, // extra height for a description line
    footH: 19, // extra height for the outputs / data line
    headH: 30, // header of an open container
    slimH: 24, // callref row
    armHeadH: 24,
    padL: 18, padR: 12, padT: 10, padB: 12,
    gap: 18, // vertical gap between steps (room for the spine arrow)
    gapH: 12, // horizontal gap between branch arms
    spineX: 20, // where the spine sits, measured from a box's left edge
    margin: 28, // canvas margin
  };

  function leafHeight(v) {
    if (v.kind === 'callref') return M.slimH;
    let h = M.titleH;
    if (v.rows && v.rows.subtitle) h += M.subH;
    if (v.rows && v.rows.footer) h += M.footH;
    return h;
  }

  function headHeight(v) {
    if (v.kind === 'arm') return M.armHeadH;
    if (v.kind === 'callref') return M.slimH;
    let h = M.headH;
    if (v.rows && v.rows.subtitle) h += M.subH;
    if (v.rows && v.rows.footer && v.kind !== 'flowbox') h += M.footH;
    return h;
  }

  function measure(v) {
    if (!v.open || !v.children.length) {
      v.w = v.kind === 'arm' ? 150 : M.leafW;
      v.h = v.kind === 'arm' ? M.armHeadH + 8 : leafHeight(v);
      v.headH = v.h;
      return;
    }
    for (const c of v.children) measure(c);
    v.headH = headHeight(v);
    if (v.layout === 'h') {
      let w = 0;
      let h = 0;
      for (const c of v.children) {
        w += c.w;
        h = Math.max(h, c.h);
      }
      v.w = M.padL + w + M.gapH * (v.children.length - 1) + M.padR;
      v.h = v.headH + M.padT + h + M.padB;
    } else {
      let w = 0;
      let h = 0;
      for (const c of v.children) {
        w = Math.max(w, c.w);
        h += c.h;
      }
      v.w = M.padL + w + M.padR;
      v.h = v.headH + M.padT + h + M.gap * (v.children.length - 1) + M.padB;
    }
    v.w = Math.max(v.w, M.leafW);
  }

  function place(v, x, y, out) {
    v.x = x;
    v.y = y;
    out.boxes.push(v);
    if (!v.open || !v.children.length) return;
    if (v.layout === 'h') {
      let cx = x + M.padL;
      const cy = y + v.headH + M.padT;
      for (const c of v.children) {
        place(c, cx, cy, out);
        cx += c.w + M.gapH;
      }
      return;
    }
    let cy = y + v.headH + M.padT;
    const cx = x + M.padL;
    // the spine: from the header down into the first step, then step to step
    let prev = null;
    for (const c of v.children) {
      place(c, cx, cy, out);
      const sx = cx + M.spineX;
      if (prev === null) {
        out.links.push({ from: v.key, to: c.key, x1: sx, y1: y + v.headH, x2: sx, y2: cy, kind: 'enter' });
      } else if (!FR.isTerminal(prev) && !v.parallel) {
        out.links.push({ from: prev.key, to: c.key, x1: sx, y1: prev.y + prev.h, x2: sx, y2: cy, kind: 'next' });
      }
      prev = c;
      cy += c.h + M.gap;
    }
  }

  /** Lay out a view tree. Returns boxes in paint order (parents first) and spine links. */
  function layout(viewRoot) {
    measure(viewRoot);
    const out = { boxes: [], links: [], width: 0, height: 0 };
    place(viewRoot, M.margin, M.margin, out);
    out.width = viewRoot.w + M.margin * 2;
    out.height = viewRoot.h + M.margin * 2;
    return out;
  }

  /**
   * Route data-flow wires in the gutter to the right of the boxes.
   * `pairs`: [{a, b, label, cls}] where a/b are placed view nodes (a above b
   * or not). Wires leave and enter at the right edge; overlapping spans are
   * pushed to further lanes so they stay distinguishable.
   */
  function routeWires(pairs) {
    const items = pairs
      .map((p) => {
        const ay = p.a.y + Math.min(p.a.headH || p.a.h, p.a.h) / 2;
        const by = p.b.y + Math.min(p.b.headH || p.b.h, p.b.h) / 2;
        return Object.assign({}, p, {
          ax: p.a.x + p.a.w, ay, bx: p.b.x + p.b.w, by,
          top: Math.min(ay, by), bottom: Math.max(ay, by),
        });
      })
      .sort((p, q) => p.bottom - p.top - (q.bottom - q.top) || p.top - q.top);
    const lanes = [];
    for (const it of items) {
      let lane = 0;
      for (; lane < lanes.length; lane++) {
        if (!lanes[lane].some((o) => !(it.bottom < o.top - 4 || it.top > o.bottom + 4))) break;
      }
      if (lane === lanes.length) lanes.push([]);
      lanes[lane].push(it);
      it.lane = lane;
      const reach = Math.max(it.ax, it.bx) + 22 + lane * 16;
      it.reach = reach;
      const r = Math.min(10, Math.abs(it.by - it.ay) / 2);
      const dir = it.by >= it.ay ? 1 : -1;
      it.path =
        'M' + it.ax + ' ' + it.ay +
        ' H' + (reach - r) +
        ' Q' + reach + ' ' + it.ay + ' ' + reach + ' ' + (it.ay + dir * r) +
        ' V' + (it.by - dir * r) +
        ' Q' + reach + ' ' + it.by + ' ' + (reach - r) + ' ' + it.by +
        ' H' + (it.bx + 1);
      it.labelX = reach + 5;
      it.labelY = (it.ay + it.by) / 2;
      // a long wire names its variables at both ends, so the name is in sight wherever you look
      // Name the variable where it helps: at the far end for wires of the selected
      // step (they all meet at that step, so labels there would pile up), at both
      // ends of a long unselected wire, otherwise in the middle.
      const far = Math.abs(it.by - it.ay) > 60;
      if (it.cls === 'down' && far) it.labels = [it.by - dir * 12];
      else if (it.cls === 'up' && far) it.labels = [it.ay + dir * 16];
      else if (Math.abs(it.by - it.ay) > 220) it.labels = [it.ay + dir * 16, it.by - dir * 12];
      else it.labels = [it.labelY];
    }
    return items;
  }

  FR.metrics = M;
  FR.layout = layout;
  FR.routeWires = routeWires;
  if (typeof module !== 'undefined' && module.exports) module.exports = { layout, routeWires, metrics: M };
})(typeof window !== 'undefined' ? window : globalThis);
