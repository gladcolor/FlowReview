// The values panel: a strip under the graph with one cell per step of interest,
// in the order the steps finished in the run. Text values are written out,
// image values are shown as pictures, and while two runs are compared A and B
// sit side by side. Keeping values here leaves the graph free of them; a
// pinned step only carries a small mark.
//
// The panel computes nothing. Every value is one a run record observed (see
// values.js); pictures are the small previews the recorder kept, fetched from
// the host one by one when they scroll into view.
(function (root) {
  'use strict';
  const FR = root.FR;
  const t = (s, v) => FR.t(s, v);
  const h = FR.h;
  const add = FR.add;

  const MAX_CELLS = 120;

  class ValuesDock {
    /** `ctx`: { state, actions, post(message), persist() } */
    constructor(host, ctx) {
      this.host = host;
      this.state = ctx.state;
      this.actions = ctx.actions;
      this.post = ctx.post;
      this.persist = ctx.persist;
      this.pictures = new Map(); // "<run>/<key>" -> data URI, or null when the host could not supply it
      this.asked = new Set();
      this.watcher = null;
      this.body = null;
    }

    /** Whether steps that use OpenCV appear in this graph: their colour images are blue-green-red. */
    usesOpenCv() {
      const model = this.state.model;
      if (model._cv === undefined) {
        model._cv = model.snapshot.nodes.some((n) => (n.calls || []).some((c) => /^cv2\./.test(String(c.target || c.expr || c.name || ''))));
      }
      return model._cv;
    }

    bgr() {
      return this.state.bgr === undefined || this.state.bgr === null ? this.usesOpenCv() : !!this.state.bgr;
    }

    /** The steps shown, each with its panel of values (values.js), in the order their results appeared. */
    cells() {
      const s = this.state;
      const cmp = s.comparison;
      const ov = s.overlay && s.overlay.applies ? s.overlay : null;
      const ctx = { overlay: s.overlay, comparison: cmp, rowsByNode: null, hasRuns: (s.bundle.runs || []).some((r) => r.applies) };
      if (cmp) {
        ctx.rowsByNode = new Map();
        for (const r of cmp.nodes) ctx.rowsByNode.set(r.node, r);
      }
      const ids = new Set(s.pins);
      if (s.values === 'all') {
        if (cmp) for (const r of cmp.nodes) ids.add(r.node);
        else if (ov) for (const id of Object.keys(ov.nodes)) if (ov.nodes[id].state === 'observed') ids.add(id);
      }
      const at = (id) => {
        const v = cmp ? (ctx.rowsByNode.get(id) || {}).order : ov && ov.nodes[id] ? ov.nodes[id].doneSeq : null;
        return v === null || v === undefined ? Infinity : v;
      };
      const out = [];
      for (const id of ids) {
        const node = s.model.node(id);
        if (!node || node.kind === 'arm' || node.kind === 'group') continue;
        const panel = FR.values.panel(id, ctx);
        if (!s.pins.has(id) && !panel.rows.length) continue; // "all" means every step with a value to show
        out.push({ id, node, panel, at: at(id), pinned: s.pins.has(id) });
      }
      out.sort((a, b) => a.at - b.at || (a.node.order || 0) - (b.node.order || 0));
      return out;
    }

    source() {
      const s = this.state;
      if (s.comparison) return 'A  ' + (s.comparison.a.label || s.comparison.a.runId) + '     B  ' + (s.comparison.b.label || s.comparison.b.runId);
      if (s.overlay && s.overlay.applies) return s.overlay.label || s.overlay.runId;
      return '';
    }

    render() {
      const s = this.state;
      const host = this.host;
      const keep = this.body ? this.body.scrollLeft : 0;
      if (this.watcher) this.watcher.disconnect();
      this.watcher = null;
      host.innerHTML = '';
      const on = !!s.model && s.valuesPlace === 'panel';
      host.classList.toggle('hidden', !on);
      if (!on) return;
      const cells = this.cells();
      const shown = cells.slice(0, MAX_CELLS);
      const hasPictures = shown.some((c) => c.panel.rows.some((r) => r.img || r.imgA || r.imgB));

      const grip = h('div', { class: 'dock-grip', title: 'resize' });
      this.bindGrip(grip);
      const which = h('div', { class: 'seg pick-which', role: 'group', 'aria-label': t('Values') });
      for (const mode of [['pinned', t('pinned') + (s.pins.size ? ' ' + s.pins.size : ''), 'The steps you pinned (the control on a step, or V)'], ['all', t('all'), 'Every step the run recorded a value for']]) {
        add(which, h('button', { class: s.values === mode[0] ? 'on' : '', type: 'button', title: t(mode[2]), onclick: () => this.actions.setValues(mode[0]) }, mode[1]));
      }
      const head = h('div', { class: 'dock-head' }, h('strong', { text: t('Values') }), which, h('span', { class: 'muted dock-source', text: this.source() }));
      if (hasPictures) {
        const box = h('input', { type: 'checkbox', checked: this.bgr() });
        box.addEventListener('change', () => {
          s.bgr = box.checked;
          this.persist();
          this.render();
        });
        add(head, h('label', { class: 'check', title: t('OpenCV keeps colour images as blue-green-red. Tick to show them with red and blue swapped back.') }, box, t('blue-green-red images')));
      }
      if (s.pins.size) add(head, h('button', { class: 'link small dock-clear', type: 'button', onclick: () => this.actions.unpinAll() }, t('Unpin all')));

      this.body = h('div', { class: 'dock-body' });
      if (!shown.length) {
        add(this.body, h('div', { class: 'dock-empty muted', text: s.values === 'all' ? t('No run is shown, so there are no values. Pick a run in the toolbar.') : t('Pin a step to see here what a run recorded for it: the small control on the step, or V.') }));
        host.style.height = '';
      } else {
        host.style.height = (s.dockH || 248) + 'px';
        const selected = new Set(s.selection);
        for (const c of shown) add(this.body, this.cell(c, selected.has(c.id)));
        if (cells.length > shown.length) add(this.body, h('div', { class: 'dock-empty muted', text: t('{n} more steps are not shown. Pin the ones you need.', { n: cells.length - shown.length }) }));
      }
      // red and blue swapped, for images kept as blue-green-red
      const swap = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><filter id="fr-swap-rb" color-interpolation-filters="sRGB"><feColorMatrix type="matrix" values="0 0 1 0 0  0 1 0 0 0  1 0 0 0 0  0 0 0 1 0"/></filter></svg>';
      const holder = h('div');
      holder.innerHTML = swap;
      add(host, [grip, head, this.body, holder.firstChild]);
      this.body.scrollLeft = keep;
      this.watch();
    }

    cell(c, selected) {
      const p = c.panel;
      const node = c.node;
      const src = node.source && node.source[0] ? node.source[0].file + ':' + node.source[0].line : '';
      const pictures = p.rows.some((r) => r.imgA || r.imgB);
      const el = h('section', { class: 'cell' + (selected ? ' sel' : '') + (p.cls ? ' ' + p.cls : '') + (p.kind === 'note' ? ' note' : '') + (pictures ? ' wide' : ''), 'data-id': c.id });
      add(el, h('header', { class: 'cell-head' },
        h('button', { class: 'link cell-title', type: 'button', title: node.label + (src ? '\n' + src : '') + '\n' + t('Show this step in the graph'), onclick: () => this.actions.select(c.id, { reveal: true, center: true }) }, node.label),
        h('button', { class: 'cell-pin' + (c.pinned ? ' on' : ''), type: 'button', 'aria-pressed': c.pinned ? 'true' : 'false', title: t(c.pinned ? 'Unpin' : 'Keep this step here'), onclick: () => this.actions.togglePin(c.id) }, c.pinned ? '×' : '+')));
      add(el, h('div', { class: 'cell-sub' }, p.kind === 'note' ? null : h('span', { class: 'mark observed' }), p.note || p.head));
      const body = h('div', { class: 'cell-body' });
      for (const r of p.rows) add(body, this.row(r));
      if (p.more) add(body, h('div', { class: 'muted', text: '+' + p.more + ' ' + t('more in the side panel') }));
      add(el, body);
      return el;
    }

    row(r) {
      const s = this.state;
      const el = h('div', { class: 'vrow' + (r.differs ? ' differs' : ''), title: r.name + ' = ' + r.tip });
      add(el, h('div', { class: 'vrow-head' }, h('code', { class: 'vn', text: r.name }), h('span', { class: 'vm', text: r.meta || '' })));
      const line = (tag, text, meta) => h('div', { class: 'vtext' }, tag ? h('span', { class: 'vk', text: tag }) : null, h('span', { class: 'vt', text: text.length > 600 ? text.slice(0, 599) + '…' : text }), meta ? h('span', { class: 'vm', text: meta }) : null);
      if (s.comparison && (r.imgA || r.imgB)) {
        // pictures of the two runs side by side
        add(el, h('div', { class: 'vpair' },
          this.figure(s.comparison.a.runId, r.imgA, 'A', r.metaA),
          r.b === null ? null : this.figure(s.comparison.b.runId, r.imgB, 'B', r.metaB)));
        if (r.b === null) add(el, h('div', { class: 'muted', text: t('the same picture in A and B') }));
      } else if (r.img && s.overlay) {
        add(el, this.figure(s.overlay.runId, r.img, '', ''));
      } else if (r.b !== null) {
        add(el, [line('A', r.a, r.metaA), line('B', r.b, r.metaB)]);
      } else add(el, line('', r.a, ''));
      if (r.extra) add(el, h('div', { class: 'vtext vx', text: r.extra }));
      return el;
    }

    figure(runId, d, tag, meta) {
      const fig = h('figure', { class: 'vfig' });
      if (tag) add(fig, h('div', { class: 'vfig-tag' }, h('span', { class: 'vk', text: tag }), meta ? h('span', { class: 'vm', text: meta }) : null));
      if (!d) {
        add(fig, h('div', { class: 'vnone muted', text: t('no picture recorded') }));
        return fig;
      }
      const key = runId + '/' + d.key;
      const img = h('img', {
        class: 'vpic' + (d.channels === 3 && this.bgr() ? ' bgr' : ''), alt: '', width: d.w, height: d.h, 'data-pic': key, 'data-run': runId, 'data-key': d.key,
        title: t('{w}×{h} preview', { w: d.w, h: d.h }) + (d.every > 1 ? ', ' + t('every {n}th pixel of the original', { n: d.every }) : ''),
      });
      if (this.pictures.get(key)) img.src = this.pictures.get(key);
      else if (this.pictures.has(key)) img.classList.add('missing');
      add(fig, img);
      if (d.note) add(fig, h('figcaption', { class: 'muted', text: d.note }));
      return fig;
    }

    /** Ask the host for the pictures that are in view and not here yet. */
    watch() {
      const todo = Array.from(this.body.querySelectorAll('img.vpic')).filter((img) => !this.pictures.has(img.dataset.pic));
      if (!todo.length) return;
      const ask = (img) => {
        const key = img.dataset.pic;
        if (this.asked.has(key)) return;
        this.asked.add(key);
        this.post({ type: 'preview', runId: img.dataset.run, key: img.dataset.key });
      };
      if (typeof IntersectionObserver !== 'function') {
        todo.forEach(ask);
        return;
      }
      this.watcher = new IntersectionObserver((entries) => {
        for (const e of entries) {
          if (!e.isIntersecting) continue;
          ask(e.target);
          this.watcher.unobserve(e.target);
        }
      }, { root: this.body, rootMargin: '0px 300px 0px 300px' });
      todo.forEach((img) => this.watcher.observe(img));
    }

    /** The host's answer to a picture request. */
    setPicture(msg) {
      const key = msg.runId + '/' + msg.key;
      this.pictures.set(key, msg.uri || null);
      if (!this.body) return;
      for (const img of this.body.querySelectorAll('img.vpic')) {
        if (img.dataset.pic !== key) continue;
        if (msg.uri) img.src = msg.uri;
        else {
          img.classList.add('missing');
          img.title = msg.error || '';
        }
      }
    }

    /** Scroll the selected step's cell into view, if it has one. */
    follow() {
      if (!this.body) return;
      const el = this.body.querySelector('.cell.sel');
      if (!el) return;
      const left = el.offsetLeft - this.body.offsetLeft;
      if (left < this.body.scrollLeft || left + el.offsetWidth > this.body.scrollLeft + this.body.clientWidth) this.body.scrollLeft = Math.max(0, left - 24);
    }

    bindGrip(grip) {
      let drag = null;
      grip.addEventListener('pointerdown', (e) => {
        drag = { y: e.clientY, h: this.host.getBoundingClientRect().height };
        try {
          grip.setPointerCapture(e.pointerId);
        } catch (err) {
          /* synthetic event: no capture */
        }
      });
      grip.addEventListener('pointermove', (e) => {
        if (!drag) return;
        const next = Math.max(120, Math.min(window.innerHeight * 0.7, drag.h + (drag.y - e.clientY)));
        this.state.dockH = Math.round(next);
        this.host.style.height = this.state.dockH + 'px';
      });
      grip.addEventListener('pointerup', () => {
        if (drag) this.persist();
        drag = null;
      });
    }
  }

  FR.ValuesDock = ValuesDock;
})(typeof window !== 'undefined' ? window : globalThis);
