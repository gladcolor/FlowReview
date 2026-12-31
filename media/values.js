// Value panels: what a pinned step shows under its card, the way a notebook
// shows a cell's output. Pure data in, pure data out (no DOM).
//
// Nothing is computed here. Analysis never runs the code, so a value on the
// canvas is always one that a run record observed: the run shown in the
// toolbar, or the two runs being compared. Without such a record the panel
// says so instead of showing a value.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  // the canvas translates; on its own (tests) the English text is used as it is
  const t = (s, v) => (FR.t ? FR.t(s, v) : s.replace(/\{(\w+)\}/g, (m, k) => (v && k in v ? String(v[k]) : m)));

  const V = {
    rowH: 16, // one line of a value
    headH: 18, // the line saying where the values come from
    pad: 5,
    char: 6.1, // width of one character of the panel's type
    minW: 232,
    maxW: 348,
    maxRows: 6, // variables shown per step; the rest are in the side panel
  };

  function units(text) {
    text = String(text === null || text === undefined ? '' : text);
    let n = 0;
    for (let i = 0; i < text.length; i++) n += text.charCodeAt(i) > 0x2e7f ? 1.9 : 1;
    return n;
  }

  /** The value itself, as the recorder summarised it. */
  function text(s) {
    if (s === null || s === undefined) return '';
    if (typeof s !== 'object') return String(s);
    return s.repr !== undefined && s.repr !== null ? String(s.repr) : '<' + (s.type || 'value') + '>';
  }

  /** Type and size, e.g. "dict · 2" or "float32 · 480×640". */
  function meta(s) {
    if (!s || typeof s !== 'object') return '';
    const parts = [];
    if (s.dtype) parts.push(s.dtype);
    else if (s.type) parts.push(String(s.type).split('.').pop());
    if (s.shape) parts.push(s.shape.join('×'));
    else if (s.len !== undefined && s.len !== null) parts.push(String(s.len));
    return parts.join(' · ');
  }

  /** Extra line for arrays: the numbers a reader checks first. */
  function stats(s) {
    if (!s || !s.stats) return '';
    const n = (x) => (Math.abs(x) >= 1000 || (Math.abs(x) < 0.01 && x !== 0) ? x.toExponential(2) : String(Math.round(x * 1000) / 1000));
    return 'min ' + n(s.stats.min) + '  max ' + n(s.stats.max) + '  mean ' + n(s.stats.mean);
  }

  function shown(name) {
    return name === '<return>' ? t('returns') : name;
  }

  function note(text_, cls) {
    return { kind: 'note', cls: cls || '', note: text_, head: null, rows: [], more: 0 };
  }

  /**
   * The panel for one step.
   * `ctx`: { overlay, comparison, rowsByNode, hasRuns }
   *   overlay     the overlay of the run shown, or null
   *   comparison  the comparison in progress, or null (then rowsByNode maps node id -> its row)
   *   hasRuns     whether any run record applies to this graph version
   */
  function panel(nodeId, ctx) {
    if (ctx.comparison) return comparePanel(nodeId, ctx);
    const ov = ctx.overlay;
    if (!ov) return note(ctx.hasRuns ? t('No run is shown. Pick a run to see values.') : t('No run record for this graph version, so no values.'));
    if (!ov.applies) return note(t('The run shown belongs to another graph version.'));
    const o = ov.nodes[nodeId];
    const uncertain = o?.unproven && t('The record cannot tell whether this was entered or only tested.');
    if (uncertain && o.state !== 'observed') return note(uncertain);
    if (!o || o.state === 'unobserved') return note(t('No observation was recorded for this step.'));
    if (o.state === 'not-executed') return note(t('not executed in this run'), 'notrun');
    const first = o.outputs || {};
    const last = o.lastOutputs || {};
    const names = Object.keys(first);
    for (const name of Object.keys(last)) if (names.indexOf(name) < 0) names.push(name);
    const rows = [];
    for (const name of names.slice(0, V.maxRows)) {
      const s = last[name] || first[name];
      rows.push({ name: shown(name), meta: meta(s), a: text(s), extra: stats(s), b: null, differs: false, tip: text(s), img: (s && s.preview) || null });
    }
    const failed = o.status === 'failed';
    let head = o.count > 1 ? t('ran {n} times, last values', { n: o.count }) : t('ran once');
    // the recorder keeps the values of the first few passes only: do not call an early pass the last one
    if (o.count > 1 && o.outputsTruncated) head = t('ran {n} times, values of an early pass', { n: o.count });
    if (failed) head = t('failed');
    if (!rows.length && !failed) head = o.count > 1 ? t('ran {n} times, no values recorded', { n: o.count }) : t('ran once, no values recorded');
    if (uncertain) head = uncertain;
    const p = { kind: 'values', cls: failed ? 'failed' : '', head, rows, more: Math.max(0, names.length - V.maxRows), note: null };
    if (failed && o.error) p.rows.unshift({ name: t('error'), meta: '', a: String(o.error).split('\n').pop(), extra: '', b: null, differs: true, tip: String(o.error) });
    return p;
  }

  function comparePanel(nodeId, ctx) {
    const row = ctx.rowsByNode.get(nodeId);
    if (!row || (!row.a && !row.b)) return note(t('No observation was recorded for this step.'));
    const differing = new Set((row.diffs || []).filter((d) => d.state === 'different').map((d) => d.name));
    // the same the first time and something else later: the last value kept is the one to show
    const later = {};
    for (const d of row.diffs || []) if (d.kind === 'later') later[d.name] = d;
    const names = [];
    for (const side of [row.a, row.b]) for (const name of Object.keys((side && side.outputs) || {})) if (names.indexOf(name) < 0) names.push(name);
    names.sort((p, q) => (differing.has(q) ? 1 : 0) - (differing.has(p) ? 1 : 0)); // what differs comes first
    const rows = [];
    for (const name of names.slice(0, V.maxRows)) {
      const d = later[name];
      const a = d && d.last ? d.last[0] : row.a && row.a.outputs ? row.a.outputs[name] : null;
      const b = d && d.last ? d.last[1] : row.b && row.b.outputs ? row.b.outputs[name] : null;
      const differs = differing.has(name);
      // one value stands for both runs only where both are known to be it: two digests, the same.
      // Without them what is shown is two shortened texts, and B may be something else.
      const both = !differs && !!(a && b && a.digest && b.digest && a.digest === b.digest);
      if (d && !d.last) {
        rows.push({ name: shown(name), a: a ? text(a) : '–', b: t('differs in a later pass; no value of it was kept'), extra: '', differs, meta: '', metaA: meta(a), metaB: '', tip: t('the same the first time; it differs in a later execution, of which no value was kept'), imgA: null, imgB: null });
        continue;
      }
      rows.push({
        name: shown(name) + (d ? ' ' + t('(a later pass)') : ''), a: a ? text(a) : '–', b: both ? null : b ? text(b) : '–', extra: '', differs,
        // two long values can differ past the point where they are cut: their sizes are shown side by side too
        meta: both ? meta(b || a) : '', metaA: both ? '' : meta(a), metaB: both ? '' : meta(b),
        tip: 'A: ' + (a ? text(a) : '–') + '\nB: ' + (b ? text(b) : '–'),
        // pictures the recorder kept of image values, for the values panel
        imgA: (a && a.preview) || null, imgB: (b && b.preview) || null,
      });
    }
    const head = { same: t('A and B agree'), different: t('A and B differ'), 'only-a': t('only in A'), 'only-b': t('only in B') }[row.state] || t('A and B cannot be compared here');
    return { kind: 'compare', cls: row.state === 'different' ? 'differs' : '', head, rows, more: Math.max(0, names.length - V.maxRows), note: null };
  }

  /** Width the panel would like, in px. */
  function width(p) {
    let chars = units(p.note || p.head || '') + 4;
    for (const r of p.rows) {
      chars = Math.max(chars, units(r.name) + 3 + units(r.a) + 2 + units(r.meta || r.metaA));
      if (r.b !== null) chars = Math.max(chars, 3 + units(r.b) + 2 + units(r.metaB));
    }
    return Math.max(V.minW, Math.min(V.maxW, Math.ceil(chars * V.char + 20)));
  }

  /**
   * Decide how each row is set at width `w` and return the panel's height.
   * A short value sits on the line of its name; a long one gets its own line.
   */
  function fit(p, w) {
    const cap = Math.floor((w - 20) / V.char);
    let lines = p.kind === 'note' ? 1 : 0;
    for (const r of p.rows) {
      r.own = r.b !== null || units(r.name) + 3 + units(r.a) + 2 + units(r.meta) > cap; // the value on its own line(s)
      r.lines = (r.own ? 1 : 0) + 1 + (r.b !== null ? 1 : 0) + (r.extra ? 1 : 0);
      lines += r.lines;
    }
    if (p.more) lines += 1;
    p.w = w;
    p.h = V.pad * 2 + (p.head ? V.headH : 0) + lines * V.rowH;
    return p.h;
  }

  FR.values = { panel, width, fit, metrics: V };
  if (typeof module !== 'undefined' && module.exports) module.exports = FR.values;
})(typeof window !== 'undefined' ? window : globalThis);
