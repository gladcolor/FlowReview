// The flow of one changed function, on the page of the quick check: its steps in
// reading order, what each does in words, the lines its values travel along, and
// what the steps really gave in a run from before the change and one after it.
//
// The first half is plain data in, plain data out (which steps are shown, where a
// value comes from and where it goes, which lane it travels in). The second half
// draws that and answers clicks. Nothing is worked out here that the model could
// say: the steps, links, values and checks are those of `check-change --flows`.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  const t = (s, v) => (FR.t ? FR.t(s, v) : s.replace(/\{(\w+)\}/g, (m, k) => (v && k in v ? String(v[k]) : m)));

  const LANES = 7; // beside the steps; what does not fit is drawn only while it is lit
  const LANE = 9; // px from one lane to the next
  const FOLD = 14; // steps from which on the unchanged ones are folded at first

  // -- which steps, which links --------------------------------------------------

  const gone = (x) => x.change === 'removed';
  const fresh = (x) => x.change === 'added';
  const onSide = (x, side) => (side === 'before' ? !fresh(x) : side === 'after' ? !gone(x) : true);

  /** The step a step stands in: the nearest one above it that is less deep. */
  function parents(steps) {
    const out = [];
    const open = [];
    steps.forEach((s, i) => {
      while (open.length && steps[open[open.length - 1]].depth >= s.depth) open.pop();
      out.push(open.length ? open[open.length - 1] : null);
      open.push(i);
    });
    return out;
  }

  /**
   * Everything a step or a value rests on, and everything that rests on it.
   * `pick`: { step } or { from, name } (`from`: a step or the id of an input).
   * A link that is gone is followed only when the page shows the code as it was.
   */
  function chain(flow, pick, side) {
    const links = flow.links.filter((k) => (side === 'before' ? !fresh(k) : !gone(k)));
    const above = parents(flow.steps);
    const into = new Map();
    const outof = new Map();
    const put = (map, key, k) => { if (!map.has(key)) map.set(key, []); map.get(key).push(k); };
    for (const k of links) { put(into, k.to, k); put(outof, k.from, k); }
    const up = new Set();
    const down = new Set();
    const lit = new Set();
    const id = (k) => k.from + '|' + k.name + '|' + k.to;
    const climb = (start) => {
      const queue = [start];
      while (queue.length) {
        const n = queue.pop();
        for (const k of into.get(n) || []) {
          lit.add(id(k));
          if (!up.has(k.from)) { up.add(k.from); if (typeof k.from === 'number') queue.push(k.from); }
        }
        const over = typeof n === 'number' ? above[n] : null; // whether it runs is decided there
        if (over !== null && over !== undefined && !up.has(over)) { up.add(over); queue.push(over); }
      }
    };
    const fall = (first) => {
      const queue = [];
      const take = (k) => { lit.add(id(k)); if (!down.has(k.to)) { down.add(k.to); queue.push(k.to); } };
      first.forEach(take);
      while (queue.length) {
        const n = queue.pop();
        (outof.get(n) || []).forEach(take);
        if (/^(if|while|for|match|case)$/.test(flow.steps[n].tag)) {
          flow.steps.forEach((s, i) => { if (above[i] === n && !down.has(i)) { down.add(i); queue.push(i); } });
        }
      }
    };
    if (pick.step !== undefined) {
      climb(pick.step);
      fall(outof.get(pick.step) || []);
      up.delete(pick.step);
      down.delete(pick.step);
      return { at: pick.step, up, down, links: lit };
    }
    if (typeof pick.from === 'number') climb(pick.from);
    fall((outof.get(pick.from) || []).filter((k) => k.name === pick.name));
    down.delete(pick.from);
    return { at: pick.from, up, down, links: lit };
  }

  /**
   * The rows to draw: steps, and folds that stand for unchanged steps nobody asked to see.
   * `open` holds the folds a reader opened (by their first step).
   */
  function rows(flow, view) {
    const steps = flow.steps.filter((s) => onSide(s, view.side));
    if (!view.only) return steps.map((s) => ({ step: s }));
    const above = parents(flow.steps);
    const keep = new Set();
    const hold = (i) => { while (i !== null && i !== undefined && !keep.has(i)) { keep.add(i); i = above[i]; } };
    for (const s of flow.steps) if (s.change || (view.found && view.found.has(s.id))) hold(s.id);
    for (const k of flow.links) if (k.change) { hold(k.to); if (typeof k.from === 'number') hold(k.from); }
    if (view.lit) for (const i of view.lit) if (typeof i === 'number') hold(i);
    const out = [];
    for (const s of steps) {
      const last = out[out.length - 1];
      if (keep.has(s.id)) out.push({ step: s });
      else if (last && last.fold) last.fold.push(s);
      else out.push({ fold: [s] });
    }
    // a fold of one step is no shorter than the step
    return out.reduce((all, r) => all.concat(r.fold && (r.fold.length < 2 || (view.open && view.open[r.fold[0].id])) ? r.fold.map((s) => ({ step: s, opened: r.fold.length > 1 })) : [r]), []);
  }

  /**
   * One lane for each value that travels: from the step that sets it to the last one that reads it.
   * `at`: Map of step id -> its place among the rows. Lanes that would be too many are left out
   * and named in `over`.
   */
  function lanes(flow, at, side, lit) {
    const wires = new Map();
    for (const k of flow.links) {
      if (!onSide(k, side) || !at.has(k.to)) continue;
      const input = typeof k.from !== 'number';
      const on = !!(lit && lit.has(k.from + '|' + k.name + '|' + k.to));
      if (input ? !(on || (k.change && !lit)) : !at.has(k.from)) continue;
      const key = k.from + '|' + k.name;
      if (!wires.has(key)) wires.set(key, { from: k.from, name: k.name, ends: [], lit: false });
      const w = wires.get(key);
      w.ends.push({ to: k.to, row: at.get(k.to), change: k.change, lit: on });
      w.lit = w.lit || on;
    }
    const all = Array.from(wires.values()).map((w) => {
      w.start = typeof w.from === 'number' ? at.get(w.from) : -1;
      const places = w.ends.map((e) => e.row).concat(w.start);
      w.top = Math.min(...places);
      w.bottom = Math.max(...places);
      w.change = w.ends.every((e) => e.change === 'added') ? 'added' : w.ends.every((e) => e.change === 'removed') ? 'removed' : null;
      return w;
    });
    // what is lit or changed is placed first and so stays; short ones lie next to the steps
    all.sort((a, b) => b.lit - a.lit || !!b.change - !!a.change || (a.bottom - a.top) - (b.bottom - b.top) || a.top - b.top);
    const taken = [];
    let over = 0;
    const placed = [];
    for (const w of all) {
      let lane = 0;
      while ((taken[lane] || []).some((o) => w.top < o.bottom && o.top < w.bottom)) lane += 1;
      if (lane >= LANES && !w.lit) { over += 1; continue; }
      (taken[lane] = taken[lane] || []).push(w);
      placed.push(Object.assign(w, { lane }));
    }
    return { wires: placed, count: taken.length, over };
  }

  /**
   * Two texts word by word: [[text, side]], side 0 for what both have, -1 for what only the first
   * has, 1 for what only the second has.
   */
  function apart(a, b) {
    const cut = (x) => x.match(/\w+|\s+|[^\w\s]/g) || [];
    const p = cut(a);
    const q = cut(b);
    let i = 0;
    while (i < p.length && i < q.length && p[i] === q[i]) i += 1;
    let j = 0;
    while (j < p.length - i && j < q.length - i && p[p.length - 1 - j] === q[q.length - 1 - j]) j += 1;
    const x = p.slice(i, p.length - j);
    const y = q.slice(i, q.length - j);
    const out = [];
    const put = (text, side) => {
      if (!text) return;
      const last = out[out.length - 1];
      if (last && last[1] === side) last[0] += text;
      else out.push([text, side]);
    };
    put(p.slice(0, i).join(''), 0);
    if (x.length * y.length > 40000) { // too long to be set word against word
      put(x.join(''), -1);
      put(y.join(''), 1);
    } else {
      const n = y.length + 1;
      const len = new Uint16Array((x.length + 1) * n);
      for (let u = x.length - 1; u >= 0; u--) for (let v = y.length - 1; v >= 0; v--) len[u * n + v] = x[u] === y[v] ? len[(u + 1) * n + v + 1] + 1 : Math.max(len[(u + 1) * n + v], len[u * n + v + 1]);
      let u = 0;
      let v = 0;
      while (u < x.length || v < y.length) {
        if (u < x.length && v < y.length && x[u] === y[v]) { put(x[u], 0); u += 1; v += 1; }
        else if (v >= y.length || (u < x.length && len[(u + 1) * n + v] >= len[u * n + v + 1])) { put(x[u], -1); u += 1; }
        else { put(y[v], 1); v += 1; }
      }
    }
    put(j ? p.slice(p.length - j).join('') : '', 0);
    return out;
  }

  /** Two long texts, each from shortly before they differ; null when what was kept of them does not. */
  function around(a, b, room) {
    if (a === b) return null;
    if (a.length <= room && b.length <= room) return [a, b];
    let i = 0;
    while (i < a.length && a[i] === b[i]) i += 1;
    let from = Math.max(0, i - Math.round(room / 3));
    while (from > 0 && from < i && /[\w.]/.test(a[from - 1])) from += 1;
    const cut = (x) => (from ? '…' : '') + (x.length - from > room ? x.slice(from, from + room - 1) + '…' : x.slice(from));
    return [cut(a), cut(b)];
  }

  const short = (n) => (Math.abs(n) >= 100000 || (Math.abs(n) < 0.001 && n !== 0) ? n.toExponential(2) : String(Math.round(n * 1000) / 1000));

  /** A change as a share: 0.3333 -> "+33%". */
  function share(by) {
    const p = by * 100;
    return (p > 0 ? '+' : '−') + (Math.abs(p) >= 10 ? Math.round(Math.abs(p)) : Math.round(Math.abs(p) * 10) / 10) + '%';
  }

  // -- drawing ----------------------------------------------------------------------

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

  function svg(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const k of Object.keys(attrs || {})) el.setAttribute(k, attrs[k]);
    return el;
  }

  /** What a value is, beside its text: `float64 96×160`. */
  function kind(v) {
    const parts = [];
    if (v.shape) parts.push((v.type || '') + ' ' + v.shape.join('×'));
    else if (v.len !== undefined && !/^(str|int|float|bool)$/.test(v.type || '')) parts.push((v.type || '') + ' ' + v.len);
    return parts.join('').trim();
  }

  /** The spread of an array on the scale of both sides: least, mean, most. */
  function spread(v, scale) {
    const s = v.stats;
    if (!s || !(scale[1] > scale[0])) return null;
    const x = (n) => Math.round(((n - scale[0]) / (scale[1] - scale[0])) * 1000) / 10;
    return h('span', { class: 'cf-spread', role: 'img', 'aria-label': t('least {min}, mean {mean}, most {max}', { min: short(s.min), mean: short(s.mean), max: short(s.max) }) },
      h('span', { class: 'cf-range', style: 'left:' + x(s.min) + '%;width:' + Math.max(1, x(s.max) - x(s.min)) + '%' }),
      h('span', { class: 'cf-mean', style: 'left:' + x(s.mean) + '%' }));
  }

  /** One value of one side. */
  function value(v, scale, ctx) {
    if (!v) return h('span', { class: 'cf-none', text: '–' });
    const picture = v.picture && ctx.pictures && ctx.pictures[v.picture];
    if (picture) return h('span', { class: 'cf-val seen' }, h('img', { class: 'cf-img', src: 'data:image/png;base64,' + picture, alt: kind(v) }), h('span', { class: 'cf-kind', text: kind(v) }));
    if (v.stats && v.shape) {
      return h('span', { class: 'cf-val', title: v.text }, h('span', { class: 'cf-kind', text: kind(v) }), spread(v, scale),
        h('span', { class: 'cf-nums', text: short(v.stats.min) + ' … ' + short(v.stats.max) + ', ' + t('mean') + ' ' + short(v.stats.mean) }));
    }
    return h('span', { class: 'cf-val', title: kind(v) || null }, h('code', { text: v.text }));
  }

  /** A value on both sides: what it was, what it is. The same is said once. */
  function pair(item, side, ctx, full) {
    let a = item.before;
    let b = item.after;
    if (a && b && side === 'both' && item.differs && !full && !a.stats && !b.stats && !a.picture) {
      const two = around(a.text, b.text, 84);
      if (!two) return [value(b, [0, 0], ctx), h('span', { class: 'cf-kind', text: t('it differs further on than what was kept of it') })];
      a = Object.assign({}, a, { text: two[0] });
      b = Object.assign({}, b, { text: two[1] });
    }
    const all = [a, b].filter((v) => v && v.stats).map((v) => v.stats);
    const scale = all.length ? [Math.min(...all.map((s) => s.min)), Math.max(...all.map((s) => s.max))] : [0, 0];
    if (side === 'before') return [value(a, scale, ctx)];
    if (side === 'after' || (item.same && b)) return [value(b, scale, ctx)];
    if (a && b) return [h('span', { class: 'cf-was' }, value(a, scale, ctx)), h('span', { class: 'cf-to', 'aria-label': t('now'), text: '→' }), h('span', { class: 'cf-is' }, value(b, scale, ctx))];
    return [a ? h('span', { class: 'cf-was' }, value(a, scale, ctx)) : value(b, scale, ctx)];
  }

  /** How often a step ran on both sides, where the runs say it and it differs. */
  function rounds(g) {
    const [a, b] = [g.before, g.after].map((s) => s && s.times);
    if (typeof a !== 'number' || typeof b !== 'number' || a === b) return null;
    return !b ? t('ran before ({a}×), not now', { a }) : !a ? t('runs now ({b}×), not before', { b }) : t('ran {a}×, now {b}×', { a, b });
  }

  function gave(g, side, ctx, all) {
    if (!g) return null;
    const box = h('div', { class: 'cf-gave' + (g.state === 'different' ? ' differs' : '') });
    const one = g[side === 'before' ? 'before' : 'after'] || g.after || g.before;
    const times = [g.before, g.after].filter(Boolean).map((s) => s.times);
    const error = one && one.error;
    if (error) add(box, h('p', { class: 'cf-error', text: error }));
    if (!g.values.length) {
      if (times.every((n) => n === 0)) add(box, h('p', { class: 'cf-quiet', text: t('did not run') }));
      else if (side === 'both' && rounds(g)) add(box, h('p', { class: 'cf-times', text: rounds(g) }));
      return box;
    }
    const shown = all ? g.values : g.values.slice(0, 2);
    for (const item of shown) {
      if (side !== 'both' && !item[side]) continue;
      const seen = ctx.pictures && ['before', 'after'].some((k) => item[k] && item[k].picture && ctx.pictures[item[k].picture]);
      add(box, h('p', { class: 'cf-value' + (item.differs ? ' differs' : item.same ? ' same' : '') + (all ? ' all' : '') + (seen ? ' seen' : '') },
        item.name ? h('span', { class: 'cf-name', text: item.name }) : null, pair(item, side, ctx, all)));
    }
    const rest = g.values.length - shown.length + (g.more || 0);
    const notes = [];
    if (rest > 0) notes.push(t(rest === 1 ? 'and 1 more value' : 'and {n} more values', { n: rest }));
    if (rounds(g)) notes.push(rounds(g));
    else if (one && one.times > 1) notes.push(t('last of {n} times', { n: one.times }));
    if (notes.length) add(box, h('p', { class: 'cf-times', text: notes.join(', ') }));
    return box;
  }

  // all of it holds; a finding speaks of some of it; some of it is not so and no finding: it was so before, or may be meant
  const SAID = {
    set: ['every name is set before it is read ({n})', 'read before it is set: {bad}', 'not set on every way to where it is read: {names}'],
    read: ['every result is read by a later step ({n})', 'not read by any later step: {bad}', 'not read by any later step: {names}'],
    parts: ['every argument has a part in what is given back ({n})', 'arguments that lost their part: {bad}', 'without a part in what is given back: {names}'],
    back: ['every way through it gives something back', 'there is a way that gives nothing back', 'there is a way that gives nothing back'],
  };

  /** What was verified of the flow, and what came of it. A tick only where nothing speaks against it. */
  function checks(flow) {
    const all = flow.checks.filter((c) => c.count);
    if (!all.length) return null;
    const zh = FR.language && FR.language() === 'zh';
    return h('ul', { class: 'cf-checks' }, all.map((c) => {
      const left = c.left || [];
      const how = c.bad ? 1 : left.length ? 2 : 0;
      const names = left.slice(0, 4).join(zh ? '、' : ', ') + (left.length > 4 ? ' …' : '');
      return h('li', { class: ['good', 'bad', 'left'][how] }, h('span', { class: 'cf-tick', 'aria-hidden': 'true', text: ['✓', '!', '–'][how] }),
        t(SAID[c.id][how], { n: c.count, bad: c.bad, names }));
    }));
  }

  /**
   * The card of one function. `ctx`: { pictures, findings, state, ran, act } where `state` is the
   * card's own ({ side, only, pick, open }) and `act` the actions of the page: { source, flow, note }.
   */
  function draw(flow, ctx) {
    const st = ctx.state;
    const both = flow.change === 'changed';
    if (!st.side) st.side = flow.change === 'removed' ? 'before' : both ? 'both' : 'after';
    if (st.only === undefined) st.only = both && flow.steps.length > FOLD;
    const card = h('article', { class: 'cf-card', 'data-flow': flow.key });
    const found = new Map();
    for (const f of ctx.findings) {
      let row = f.row;
      if (row === undefined || row === null) {
        const s = f.line && f.kind !== 'signature' && f.kind.indexOf('flow-') ? flow.steps.find((x) => x.line && x.line <= f.line && f.line <= (x.endLine || x.line)) : null;
        row = s ? s.id : null;
      }
      if (!found.has(row)) found.set(row, []);
      found.get(row).push(f);
    }
    let lit = null;
    let list = null;
    let wires = null;
    let elements = new Map();

    const pick = (p) => {
      const same = st.pick && p && JSON.stringify(st.pick) === JSON.stringify(p);
      st.pick = same ? null : p;
      paint();
    };

    function step(s, index) {
      const code = h('div', { class: 'cf-code' });
      if (s.change === 'changed' && st.side === 'both') {
        const parts = apart(s.before || '', s.text);
        const line = (side, tag) => parts.filter((p) => p[1] === 0 || p[1] === side).map((p) => (p[1] ? h(tag, { text: p[0] }) : p[0]));
        add(code, h('code', { class: 'cf-old' }, line(-1, 'del')));
        add(code, h('code', { class: 'cf-new' }, line(1, 'ins')));
      } else {
        add(code, h('code', { class: gone(s) ? 'cf-old' : fresh(s) && both ? 'cf-new' : null, text: s.change === 'changed' && st.side === 'before' ? s.before : s.text }));
      }
      const line = st.side === 'before' ? s.oldLine : s.line;
      const says = s.says;
      const mine = found.get(s.id) || [];
      const el = h('div', {
        class: 'cf-row' + (s.change ? ' ' + s.change : '') + (s.gives ? ' gives' : ''), 'data-step': s.id, style: '--deep:' + s.depth,
        onclick: (e) => { if (!e.target.closest || !e.target.closest('button, a, .cf-found')) if (!String(root.getSelection ? root.getSelection() : '')) pick({ step: s.id }); },
      },
      h('div', { class: 'cf-what' },
        says ? h('p', { class: 'cf-says' }, says.by === 'ai' ? h('span', { class: 'cf-ai', title: t('Written by an assistant. Its names and numbers were held against the code; the rest is its reading.'), text: 'AI' }) : null, says.text) : null,
        code),
      h('div', { class: 'cf-side' }, gave(s.gave, st.side, ctx, st.pick && st.pick.step === s.id)),
      h('div', { class: 'cf-tools' },
        h('button', { class: 'cf-pick', type: 'button', 'aria-pressed': 'false', title: t('Where its values come from, and where they go'), 'aria-label': t('Follow the values of line {n}', { n: line || '' }), onclick: () => pick({ step: s.id }) }),
        line && st.side !== 'before' ? h('button', { class: 'link cf-line', type: 'button', title: t('Open in editor'), text: String(line), onclick: () => ctx.act.source(flow.file, line) }) : h('span', { class: 'cf-line', text: line ? String(line) : '' })),
      mine.length ? h('ul', { class: 'cf-found' }, mine.map((f) => ctx.act.note(f))) : null);
      elements.set(s.id, el);
      el.cfRow = index;
      return el;
    }

    function chip(i) {
      const p = flow.parameters.find((x) => x.input === i.id);
      const now = p && (st.side === 'before' ? p.before : p.after);
      return h('button', {
        class: 'cf-chip' + (i.change ? ' ' + i.change : ''), type: 'button', 'data-input': i.id, 'aria-pressed': 'false',
        title: i.kind === 'mod' ? t('A value of the module. Press to see where it goes.') : t('An argument. Press to see where it goes.'),
        onclick: () => pick({ from: i.id, name: i.name }),
      }, h('code', { text: i.name }), now ? h('span', { class: 'cf-is', text: ' = ' + now }) : null,
      p && st.side === 'both' && p.change === 'changed' ? h('span', { class: 'cf-was', text: ' ' + t('was {value}', { value: p.before }) }) : null,
      both && i.change ? h('span', { class: 'cf-tag', text: ' ' + t(i.change === 'added' ? 'new' : 'gone') }) : null);
    }

    function wire() {
      const at = new Map();
      list.querySelectorAll('.cf-row').forEach((el, n) => { if (el.getAttribute('data-step') !== null) at.set(Number(el.getAttribute('data-step')), n); });
      const plan = lanes(flow, at, st.side, lit && lit.links);
      const old = list.querySelector('svg.cf-wires');
      if (old) old.remove();
      const width = Math.max(1, Math.max(plan.count, 1)) * LANE + 12;
      list.style.setProperty('--gutter', width + 'px');
      const box = list.getBoundingClientRect();
      if (!box.height) return;
      const tops = [];
      list.querySelectorAll('.cf-row').forEach((el) => {
        const mark = el.querySelector('.cf-code') || el;
        const r = mark.getBoundingClientRect();
        tops.push(r.top - box.top + Math.min(11, r.height / 2));
      });
      wires = svg('svg', { class: 'cf-wires' + (lit ? ' following' : ''), width, height: box.height, 'aria-hidden': 'true' });
      for (const w of plan.wires.slice().reverse()) {
        const x = width - 10 - w.lane * LANE;
        const y = (row) => (row < 0 ? 0 : tops[row]);
        const cls = (e) => 'cf-wire' + (e.change ? ' ' + e.change : '') + (e.lit ? (lit.up.has(e.to) || lit.at === e.to ? ' in' : ' out') : '');
        const start = y(w.start);
        for (const e of w.ends.slice().sort((a, b) => a.lit - b.lit)) {
          const end = y(e.row) + (e.row === w.start ? 5 : 0);
          const from = w.start < 0 ? 'M' + x + ' 0' : 'M' + (width - 2) + ' ' + start + 'H' + (x + 4) + 'Q' + x + ' ' + start + ' ' + x + ' ' + (start + (end >= start ? 4 : -4));
          const g = svg('path', { class: cls(e), d: from + 'V' + (end - (end >= start ? 4 : -4)) + 'Q' + x + ' ' + end + ' ' + (x + 4) + ' ' + end + 'H' + (width - 5) });
          const tip = svg('title');
          tip.textContent = w.name;
          g.appendChild(tip);
          wires.appendChild(g);
          wires.appendChild(svg('path', { class: cls(e) + ' cf-tip', d: 'M' + (width - 5) + ' ' + (end - 3) + 'l4 3l-4 3z' }));
        }
      }
      list.insertBefore(wires, list.firstChild);
      const note = card.querySelector('.cf-over');
      if (note) note.textContent = plan.over ? t('{n} more values travel here; press a step to see its own.', { n: plan.over }) : '';
    }

    /** What is chosen lights its chain; the rest steps back. No row moves, unless a fold has to open. */
    function paint() {
      lit = st.pick ? chain(flow, st.pick, st.side) : null;
      const want = rows(flow, { side: st.side, only: st.only, open: st.open || {}, lit: lit && [lit.at, ...lit.up, ...lit.down], found: new Set(Array.from(found.keys())) });
      list.textContent = '';
      elements = new Map();
      let n = 0;
      for (const r of want) {
        if (r.fold) {
          add(list, h('button', { class: 'cf-row cf-fold', type: 'button', style: '--deep:' + Math.min(...r.fold.map((s) => s.depth)), text: t('{n} steps as before', { n: r.fold.length }), onclick: () => { (st.open = st.open || {})[r.fold[0].id] = true; paint(); } }));
        } else add(list, step(r.step, n));
        n += 1;
      }
      card.classList.toggle('following', !!lit);
      for (const [id, el] of elements) {
        const is = !lit ? '' : lit.at === id ? 'at' : lit.up.has(id) && lit.down.has(id) ? 'up down' : lit.up.has(id) ? 'up' : lit.down.has(id) ? 'down' : '';
        if (is) is.split(' ').forEach((c) => el.classList.add(c));
        const b = el.querySelector('.cf-pick');
        if (b) b.setAttribute('aria-pressed', lit && lit.at === id ? 'true' : 'false');
      }
      card.querySelectorAll('.cf-chip').forEach((el) => {
        const id = el.getAttribute('data-input');
        const at = !!lit && lit.at === id;
        el.classList.toggle('at', at);
        el.classList.toggle('up', !!lit && lit.up.has(id));
        el.setAttribute('aria-pressed', at ? 'true' : 'false');
      });
      const told = card.querySelector('.cf-told');
      if (told) told.textContent = lit ? legend() : touched();
      wire();
    }

    /** With nothing chosen: how much of the function is another than before. */
    function touched() {
      const n = flow.steps.filter((s) => s.change).length;
      if (!both || !flow.steps.length) return '';
      return n ? t('{n} of {all} steps differ.', { n, all: flow.steps.length }) : t('No step of its own differs.');
    }

    function legend() {
      const zh = FR.language && FR.language() === 'zh';
      const steps = (set) => Array.from(set).filter((x) => typeof x === 'number').length;
      const inputs = Array.from(lit.up).filter((x) => typeof x !== 'number').map((x) => x.split(':')[1]);
      const out = Array.from(lit.down).some((x) => typeof x === 'number' && flow.steps[x].gives) || (typeof lit.at === 'number' && flow.steps[lit.at].gives);
      const parts = [];
      if (typeof lit.at === 'number') parts.push(t('rests on {n} steps', { n: steps(lit.up) }) + (inputs.length ? (zh ? '' : ' ') + t('and on {names}', { names: inputs.join(zh ? '、' : ', ') }) : ''));
      parts.push(steps(lit.down) ? t('goes to {n} steps', { n: steps(lit.down) }) : t('no later step takes it'));
      parts.push(out ? t('has a part in what is given back') : t('has no part in what is given back'));
      return parts.join(zh ? '；' : '; ') + (zh ? '。' : '.');
    }

    const again = () => { const next = draw(flow, ctx); card.replaceWith(next); if (next.cfPlace) next.cfPlace(); };
    const choose = (name, label) => h('button', { type: 'button', class: 'cf-seg', 'aria-pressed': st.side === name ? 'true' : 'false', text: label, onclick: () => { st.side = name; st.pick = null; again(); } });
    const name = String(flow.key).split('::')[1];
    add(card, h('header', { class: 'cf-head' },
      h('h3', null, h('code', { text: name || t('outside functions') }), ' ', h('button', { class: 'link ck-where', type: 'button', title: t('Open in editor'), text: flow.file + ':' + flow.line, onclick: () => ctx.act.source(flow.file, flow.line) })),
      flow.about ? h('p', { class: 'cf-about' }, flow.about.by === 'ai' ? h('span', { class: 'cf-ai', text: 'AI' }) : null, flow.about.text) : null,
      h('div', { class: 'cf-bar' },
        both ? h('div', { class: 'cf-segs', role: 'group', 'aria-label': t('Which version') }, choose('before', t('Before')), choose('both', t('Both')), choose('after', t('After'))) : h('span', { class: 'ck-change ' + flow.change, text: t(flow.change === 'added' ? 'new' : 'gone') }),
        both && flow.steps.length > 4 ? h('label', { class: 'cf-only' }, Object.assign(h('input', { type: 'checkbox', onchange: (e) => { st.only = e.target.checked; paint(); } }), { checked: !!st.only }), t('only what changed')) : null,
        flow.kind === 'function' && flow.change !== 'removed' && ctx.act.flow ? h('button', { class: 'link', type: 'button', text: t('Open its flow'), onclick: () => ctx.act.flow(flow.key) }) : null,
        flow.steps.length && !flow.steps.every((s) => s.says) && ctx.act.explain ? h('button', { class: 'link', type: 'button', title: t('An assistant writes one sentence for each step whose source says nothing. The sentences are marked, and refused when they name what the code does not have.'), text: t('Have the steps put in words…'), onclick: () => ctx.act.explain(flow.key) }) : null)));
    const inputs = flow.inputs.filter((i) => onSide(i, st.side));
    if (inputs.length) add(card, h('div', { class: 'cf-inputs' }, h('span', { class: 'cf-label', text: t('Takes') }), inputs.map(chip)));
    add(card, h('p', { class: 'cf-told', role: 'status' }));
    list = h('div', { class: 'cf-steps' });
    add(card, list);
    const back = flow.steps.filter((s) => s.tag === 'step' && /^return /.test(s.text) && s.gave && s.gave.values.length); // said there already
    if (flow.called && flow.called.values.length && back.length !== 1) {
      add(card, h('div', { class: 'cf-back' }, h('span', { class: 'cf-label', text: t('Gave back') }), gave(flow.called, st.side, ctx, true)));
    }
    add(card, h('p', { class: 'cf-over' }));
    const loose = found.get(null) || [];
    if (loose.length) add(card, h('ul', { class: 'cf-found' }, loose.map((f) => ctx.act.note(f))));
    add(card, flow.whole ? checks(flow) : h('p', { class: 'cf-quiet', text: t('Too long to follow its values.') }));
    card.addEventListener('keydown', (e) => { if (e.key === 'Escape' && st.pick) { e.stopPropagation(); pick(null); } });
    paint();
    // a picture that is there only now, another width, a font: the wires go where the rows went
    if (root.ResizeObserver) {
      let was = '';
      new root.ResizeObserver(() => {
        const now = Array.from(list.querySelectorAll('.cf-row')).map((el) => el.offsetTop).join();
        if (now !== was) { was = now; wire(); }
      }).observe(list);
    }
    card.cfPlace = wire;
    card.cfPick = pick;
    return card;
  }

  FR.dom = { h, add };
  FR.checkflow = { parents, chain, rows, lanes, apart, around, share, draw, pair, gave, value };
  if (typeof module !== 'undefined' && module.exports) module.exports = FR.checkflow;
})(typeof window !== 'undefined' ? window : globalThis);
