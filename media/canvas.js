// The canvas: draws the laid-out view tree and every evidence / change mark,
// either as a graph (cards, regions, routed edges, value panels) or as the
// nested outline (boxes, a spine, data wires in the gutter). Owns pan, zoom and
// pointer handling, including dragging a card to another place in the network
// view; knows nothing about where the data comes from.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});
  const t = (s, v) => FR.t(s, v);

  function esc(text) {
    return String(text === null || text === undefined ? '' : text)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  const SVG = 'http://www.w3.org/2000/svg';

  class Canvas {
    constructor(host, handlers) {
      this.host = host;
      this.handlers = handlers;
      this.scale = 1;
      this.tx = 0;
      this.ty = 0;
      this.view = null;
      this.lay = null;
      this.byKey = new Map();
      this.lastClick = { key: null, at: 0 };
      host.innerHTML =
        '<div class="viewport" tabindex="-1">' +
        '<div class="world">' +
        '<div class="regions"></div>' +
        '<div class="boxes"></div>' +
        '<svg class="links" xmlns="' + SVG + '"></svg>' +
        '<svg class="wires" xmlns="' + SVG + '"></svg>' +
        '</div></div>';
      this.viewport = host.querySelector('.viewport');
      this.world = host.querySelector('.world');
      this.regions = host.querySelector('.regions');
      this.boxes = host.querySelector('.boxes');
      this.links = host.querySelector('.links');
      this.wires = host.querySelector('.wires');
      // The kind of fit to keep (null: none). A graph that was fitted stays
      // fitted while its panel changes size, until the reader scrolls or zooms.
      this.auto = null;
      this.top = 0; // height kept free at the top (the way back out of a part shown on its own)
      this._bind();
      if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(() => {
          if (this.auto !== null && this.lay) this.fit(this.auto);
        }).observe(this.viewport);
      }
    }

    // -- pan / zoom ----------------------------------------------------------
    _apply() {
      this.world.style.transform = 'translate(' + this.tx + 'px,' + this.ty + 'px) scale(' + this.scale + ')';
    }

    zoomAt(factor, cx, cy) {
      const next = Math.max(0.12, Math.min(2.5, this.scale * factor));
      const k = next / this.scale;
      this.tx = cx - (cx - this.tx) * k;
      this.ty = cy - (cy - this.ty) * k;
      this.scale = next;
      this._apply();
    }

    zoomBy(factor) {
      const r = this.viewport.getBoundingClientRect();
      this.auto = null;
      this.zoomAt(factor, r.width / 2, r.height / 2);
    }

    /**
     * Fit the graph into the viewport. By default the text stays readable: a
     * long flow in rows or as an outline is fitted by width and starts at the
     * top; a network is shown whole unless that makes it smaller than 40%.
     * `whole` shows all of it at once, however small.
     */
    fit(whole) {
      if (!this.lay) return;
      this.auto = !!whole;
      const r = this.viewport.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const byWidth = (r.width - 24) / this.lay.width;
      const byHeight = (r.height - 24 - this.top) / this.lay.height;
      this.scale = whole ? Math.max(0.12, Math.min(1, byWidth, byHeight)) : Math.max(0.62, Math.min(1, byWidth));
      const spare = r.width - this.lay.width * this.scale;
      if (this.lay.free) {
        // a network spreads both ways and is first seen whole, unless that would make it very small;
        // a small one (an overview of a few stages) is shown larger, to be read from where one sits
        this.scale = whole ? Math.max(0.12, Math.min(1.4, byWidth, byHeight)) : Math.max(0.4, Math.min(1.4, byWidth, byHeight));
        // a flow much taller than the panel (bundled, it is one column) cannot be seen whole at a size
        // that can be read: it is fitted by its width and starts at its top, to be read downwards
        if (!whole && byHeight < 0.5) this.scale = Math.max(0.62, Math.min(1, byWidth));
        this.tx = r.width - this.lay.width * this.scale >= 24 ? (r.width - this.lay.width * this.scale) / 2 : 12;
      } else if (this.lay.mode === 'graph') {
        // a graph is centred; one too wide to fit keeps its entry step in the middle
        this.tx = spare >= 24 ? spare / 2 : r.width / 2 - this.lay.focusX * this.scale;
      } else this.tx = Math.max(12, Math.min(48, spare / 2));
      this.ty = 12 + this.top;
      this._apply();
    }

    /** Scroll a node into view (only as far as needed), optionally centering. */
    reveal(key, center) {
      const v = this.byKey.get(key);
      if (!v) return false;
      const r = this.viewport.getBoundingClientRect();
      const h = Math.min(v.h, v.headH || v.h);
      const left = v.x * this.scale + this.tx;
      const top = v.y * this.scale + this.ty;
      const right = left + Math.min(v.w, 320) * this.scale;
      const bottom = top + h * this.scale;
      const pad = 40;
      if (center || left < pad || top < pad || right > r.width - pad || bottom > r.height - pad) {
        this.auto = null;
        // someone asked for this step (a search hit, a reference, the first difference): show it at a size that can be read
        if (center && this.scale < 0.6) this.scale = 0.9;
        if (this.lay && this.lay.mode === 'graph') {
          this.tx = r.width / 2 - (v.x + v.w / 2) * this.scale;
        } else {
          this.tx = Math.min(r.width * 0.25, r.width / 2 - (v.x + Math.min(v.w, 320) / 2) * this.scale);
          if (this.tx > pad && v.x * this.scale + this.tx > r.width * 0.5) this.tx = pad - v.x * this.scale + r.width * 0.2;
        }
        this.ty = r.height * 0.35 - (v.y + h / 2) * this.scale;
        this._apply();
      }
      return true;
    }

    _bind() {
      const vp = this.viewport;
      vp.addEventListener(
        'wheel',
        (e) => {
          e.preventDefault();
          this.auto = null;
          const r = vp.getBoundingClientRect();
          if (e.ctrlKey || e.metaKey) {
            this.zoomAt(Math.exp(-e.deltaY * 0.0022), e.clientX - r.left, e.clientY - r.top);
          } else {
            this.tx -= e.shiftKey ? e.deltaY : e.deltaX;
            this.ty -= e.shiftKey ? 0 : e.deltaY;
            this._apply();
          }
        },
        { passive: false }
      );
      let drag = null;
      let grab = null; // network view: the card being dragged to another place
      vp.addEventListener('pointerdown', (e) => {
        this.dropped = false; // a new gesture: its click is its own
        if (e.button !== 0 && e.button !== 1) return;
        const nd = e.button === 0 ? e.target.closest('.nd') : null;
        if (nd) {
          // the entry step stays: moving it would only move everything
          if (this.lay && this.lay.free && this.handlers.onMove && !nd.classList.contains('root') && !e.target.closest('.tog, .src, .pin')) {
            grab = { key: nd.dataset.key, x: e.clientX, y: e.clientY, id: e.pointerId, moving: false };
          }
          return;
        }
        drag = { x: e.clientX, y: e.clientY, tx: this.tx, ty: this.ty, moved: false, id: e.pointerId };
        try {
          vp.setPointerCapture(e.pointerId);
        } catch (err) {
          /* no such active pointer (synthetic event): dragging still works without capture */
        }
        vp.classList.add('panning');
      });
      vp.addEventListener('pointermove', (e) => {
        if (grab) {
          if (!grab.moving) {
            if (Math.abs(e.clientX - grab.x) + Math.abs(e.clientY - grab.y) < 5) return; // still a click
            grab.moving = true;
            try {
              vp.setPointerCapture(grab.id);
            } catch (err) {
              /* synthetic event: no capture */
            }
            vp.classList.add('moving');
            this.handlers.onMove(grab.key, 0, 0, 'start');
          }
          grab.dx = (e.clientX - grab.x) / this.scale;
          grab.dy = (e.clientY - grab.y) / this.scale;
          this.handlers.onMove(grab.key, grab.dx, grab.dy, 'move');
          return;
        }
        if (!drag) return;
        const dx = e.clientX - drag.x;
        const dy = e.clientY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) {
          drag.moved = true;
          this.auto = null;
        }
        this.tx = drag.tx + dx;
        this.ty = drag.ty + dy;
        this._apply();
      });
      const end = (e) => {
        if (grab) {
          const g = grab;
          grab = null;
          if (!g.moving) return; // a click: the card's own handler takes it
          try {
            vp.releasePointerCapture(g.id);
          } catch (err) {
            /* already released */
          }
          vp.classList.remove('moving');
          this.dropped = true; // the click that may follow belongs to the drag
          this.handlers.onMove(g.key, g.dx, g.dy, 'end'); // where the pointer last was: a cancelled drag has no position of its own
          return;
        }
        if (!drag) return;
        const moved = drag.moved;
        try {
          vp.releasePointerCapture(drag.id);
        } catch (err) {
          /* already released */
        }
        drag = null;
        vp.classList.remove('panning');
        if (!moved && e.type === 'pointerup' && !e.target.closest('.nd')) this.handlers.onSelect(null, null, false);
      };
      vp.addEventListener('pointerup', end);
      vp.addEventListener('pointercancel', end);

      this.boxes.addEventListener('click', (e) => {
        const el = e.target.closest('.nd');
        if (!el) return;
        if (this.dropped) {
          this.dropped = false; // the end of a drag, not a click
          return;
        }
        const key = el.dataset.key;
        const v = this.byKey.get(key);
        if (!v) return;
        if (e.target.closest('.tog')) {
          this.handlers.onToggle(key);
          return;
        }
        if (e.target.closest('.src')) {
          this.handlers.onOpenSource(v.node);
          return;
        }
        if (e.target.closest('.pin')) {
          if (v.id) this.handlers.onPin(v.id);
          return;
        }
        const now = Date.now();
        if (this.lastClick.key === key && now - this.lastClick.at < 380 && v.canToggle) {
          // two quick clicks go into a container or a callee: it becomes the graph on screen
          this.lastClick = { key: null, at: 0 };
          if (v.kind !== 'arm' && this.handlers.onEnter) this.handlers.onEnter(key);
          else this.handlers.onToggle(key);
          return;
        }
        this.lastClick = { key, at: now };
        const id = v.id || (v.kind === 'callref' ? v.node.id : null);
        this.handlers.onSelect(id, key, e.ctrlKey || e.metaKey || e.shiftKey);
      });
      this.boxes.addEventListener('keydown', (e) => {
        const el = e.target.closest('.nd');
        if (!el) return;
        const v = this.byKey.get(el.dataset.key);
        if (!v) return;
        if (e.key === 'Enter') {
          e.preventDefault();
          this.handlers.onSelect(v.id || v.node.id, v.key, e.ctrlKey || e.metaKey || e.shiftKey);
        } else if (e.key === ' ' && v.canToggle) {
          e.preventDefault();
          this.handlers.onToggle(v.key);
        } else if ((e.key === 'e' || e.key === 'E') && v.canToggle && v.kind !== 'arm' && this.handlers.onEnter) {
          this.handlers.onEnter(v.key);
        } else if (e.key === 'o' || e.key === 'O') {
          this.handlers.onOpenSource(v.node);
        } else if ((e.key === 'v' || e.key === 'V') && v.id) {
          this.handlers.onPin(v.id);
        }
      });
    }

    // -- drawing -------------------------------------------------------------
    /**
     * @param view   result of FR.buildView
     * @param lay    result of FR.layout
     * @param deco   function(viewNode) -> decoration flags
     * @param wires  [{a, b, label, cls}] already resolved to view nodes
     */
    render(view, lay, deco, wires, linkStyle) {
      const focused = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.key : null;
      if (this.lay && this.lay.free && lay.free && (lay.ox !== this.lay.ox || lay.oy !== this.lay.oy)) {
        // A step was dragged past the top or the left of the graph, which made
        // the graph grow that way: scroll by as much, so that nothing but the
        // dragged step moves on screen.
        this.tx -= (lay.ox - this.lay.ox) * this.scale;
        this.ty -= (lay.oy - this.lay.oy) * this.scale;
        this._apply();
      }
      this.view = view;
      this.lay = lay;
      this.byKey = view.index;
      const graph = lay.mode === 'graph';
      this.host.classList.toggle('graph', graph);
      this.host.classList.toggle('free', !!lay.free);
      const html = [];
      for (const v of lay.boxes) html.push(this._node(v, deco(v)));
      this.boxes.innerHTML = html.join('');
      if (graph) this._graph(lay, deco, linkStyle);
      else this._outline(lay, deco, wires);
      if (focused) {
        const el = this.boxes.querySelector('[data-key="' + (root.CSS && CSS.escape ? CSS.escape(focused) : focused) + '"]');
        if (el) el.focus({ preventScroll: true });
      }
    }

    _size(width, height) {
      this.world.style.width = width + 'px';
      this.world.style.height = height + 'px';
      for (const svg of [this.links, this.wires]) {
        svg.setAttribute('width', width);
        svg.setAttribute('height', height);
      }
    }

    /**
     * Graph view: regions of opened containers at the back, edges over them,
     * cards on top. `linkStyle(link)` says whether a link is shown and how.
     */
    _graph(lay, deco, linkStyle) {
      const rg = [];
      for (const v of lay.regions) {
        const d = deco(v);
        const cls = ['rg', 'k-' + v.kind];
        if (v.isRoot) cls.push('root');
        if (v.candidate) cls.push('candidate');
        if (d.selected) cls.push('sel');
        if (d.dim) cls.push('dim');
        rg.push('<div class="' + cls.join(' ') + '" style="left:' + v.rx + 'px;top:' + v.ry + 'px;width:' + v.rw + 'px;height:' + v.rh + 'px"></div>');
      }
      this.regions.innerHTML = rg.join('');
      this._size(lay.width, lay.height);
      const under = [];
      const over = [];
      const text = [];
      const styles = new Map();
      for (const l of lay.links) {
        const s = linkStyle(l);
        if (!s) continue;
        styles.set(l, s);
        const cls =
          'ge ' + (s.data ? 'data' : 'ctl') + (l.ctl ? ' flow' : '') + (s.cls ? ' ' + s.cls : '') + (s.observed ? ' observed' : '') +
          (s.dim ? ' dim' : '') + (l.kind === 'back' ? ' back' : '') + (l.param ? ' param' : '') + (l.kind === 'loop' ? ' loop' : '') +
          (l.free ? ' far' : '');
        const marker = s.observed ? 'fr-arrow-obs' : !s.data ? 'fr-arrow' : s.cls === 'up' ? 'fr-wire-up' : s.cls === 'down' ? 'fr-wire-down' : 'fr-wire';
        const tip = s.data && l.vars.length ? '<title>' + esc(l.vars.join(', ')) + '</title>' : '';
        (s.cls || s.observed ? over : under).push('<path class="' + cls + '" d="' + l.d + '" marker-end="url(#' + marker + ')">' + tip + '</path>');
      }
      for (const l of lay.links) {
        if (l.inGrp) continue; // named by the first of the edges it arrives with
        let s = styles.get(l);
        let name = l.label;
        if (l.grp) {
          // Edges that arrive at a card together have one name between them:
          // what the picked-out ones carry, or, when none is, all of it.
          const shown = l.grp.filter((m) => styles.has(m) && styles.get(m).data);
          if (!shown.length) continue;
          const picked = shown.filter((m) => styles.get(m).cls);
          const vars = [];
          for (const m of picked.length ? picked : shown) for (const v of m.vars) if (vars.indexOf(v) < 0) vars.push(v);
          name = FR.edgeLabel(vars);
          s = { data: true, cls: picked.length ? styles.get(picked[0]).cls : '', dim: !picked.length && shown.every((m) => styles.get(m).dim) };
        }
        if (!s || !s.data || !name) continue;
        // a plate under the name, so the edge does not run through the letters
        const extra = (s.cls ? ' ' + s.cls : '') + (s.dim ? ' dim' : '');
        for (const p of l.labels) {
          if (p.crowded && !s.cls) continue; // no room among the other names: shown when the edge is picked out
          const w = (!l.grp && p.w) || Math.round(FR.textUnits(name) * 6.1 + 8);
          text.push(
            '<rect class="ge-plate' + extra + '" x="' + (p.x - w / 2) + '" y="' + (p.y - 7) + '" width="' + w + '" height="14" rx="3"/>' +
              '<text class="ge-label' + extra + '" x="' + p.x + '" y="' + (p.y + 3.5) + '" text-anchor="middle">' + esc(name) + '</text>'
          );
        }
      }
      this.links.innerHTML = this._defs() + under.join('') + over.join('') + text.join('');
      this.wires.innerHTML = '';
    }

    _defs() {
      return (
        '<defs>' +
        // drawn pointing along +x; orient="auto" turns them to follow the line
        '<marker id="fr-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">' +
        '<path d="M2 1 L7 4 L2 7" class="arrowhead"/></marker>' +
        '<marker id="fr-arrow-obs" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">' +
        '<path d="M2 1 L7 4 L2 7" class="arrowhead obs"/></marker>' +
        '<marker id="fr-wire" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">' +
        '<path d="M1 1 L7 4 L1 7" class="wirehead"/></marker>' +
        '<marker id="fr-wire-up" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">' +
        '<path d="M1 1 L7 4 L1 7" class="wirehead up"/></marker>' +
        '<marker id="fr-wire-down" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">' +
        '<path d="M1 1 L7 4 L1 7" class="wirehead down"/></marker>' +
        '</defs>'
      );
    }

    /** Outline view: nested boxes, a spine for the order, data wires in the gutter. */
    _outline(lay, deco, wires) {
      this.regions.innerHTML = '';
      const routed = FR.routeWires(wires || []);
      let reach = lay.width;
      for (const w of routed) reach = Math.max(reach, w.reach + 150);
      this._size(reach, lay.height);
      const defs = this._defs();
      const parts = [defs];
      for (const l of lay.links) {
        const a = deco(this.byKey.get(l.from));
        const b = deco(this.byKey.get(l.to));
        const obs = a.obs === 'observed' && b.obs === 'observed';
        const dim = a.dim && b.dim;
        parts.push(
          '<line class="spine' + (obs ? ' observed' : '') + (dim ? ' dim' : '') + '" x1="' + l.x1 + '" y1="' + l.y1 +
            '" x2="' + l.x2 + '" y2="' + (l.y2 - 1) + '" marker-end="url(#fr-arrow' + (obs ? '-obs' : '') + ')"/>'
        );
      }
      this.links.innerHTML = parts.join('');
      const wp = [defs];
      for (const w of routed) {
        const marker = w.cls === 'up' ? 'fr-wire-up' : w.cls === 'down' ? 'fr-wire-down' : 'fr-wire';
        wp.push('<path class="wire ' + esc(w.cls || '') + '" d="' + w.path + '" marker-end="url(#' + marker + ')"/>');
        if (w.label) {
          for (const y of w.labels) {
            wp.push('<text class="wire-label ' + esc(w.cls || '') + '" x="' + w.labelX + '" y="' + (y + 4) + '">' + esc(w.label) + '</text>');
          }
        }
      }
      this.wires.innerHTML = wp.join('');
    }

    _marks(v, d) {
      const m = [];
      if (d.earliest) m.push('<span class="m first" title="' + esc(t('Earliest observed difference')) + '">' + esc(t('first difference')) + '</span>');
      if (d.cmp === 'different') m.push('<span class="m cmp-diff" title="' + esc(t('different')) + '">≠</span>');
      else if (d.cmp === 'same') m.push('<span class="m cmp-same" title="' + esc(t('same')) + '">=</span>');
      else if (d.cmp === 'only-a') m.push('<span class="m cmp-only" title="' + esc(t('only in A')) + '">A</span>');
      else if (d.cmp === 'only-b') m.push('<span class="m cmp-only" title="' + esc(t('only in B')) + '">B</span>');
      if (d.obs === 'unproven') {
        m.push('<span class="m obs unseen" title="' + esc(t('The record cannot tell whether this was entered or only tested.')) + '">?</span>');
      } else if (d.obs === 'observed') {
        if (d.obsFailed) m.push('<span class="m obs failed" title="' + esc(t('failed')) + '">✕</span>');
        else m.push('<span class="m obs seen" title="' + esc(t('executed {n} time(s)', { n: d.obsCount })) + '"><i></i>' + (d.obsCount > 1 ? '×' + d.obsCount : '') + '</span>');
      } else if (d.obs === 'not-executed') {
        m.push('<span class="m obs notrun" title="' + esc(t('not executed in this run')) + '"><i></i></span>');
      } else if (d.obs === 'unobserved') {
        m.push('<span class="m obs unseen" title="' + esc(t('No observation was recorded for this step. That does not mean it did not run.')) + '"><i></i></span>');
      }
      if (d.confirmed) m.push('<span class="m rv human" title="' + esc(t('Human-confirmed')) + '"><i></i>' + (d.confirmed > 1 ? d.confirmed : '') + '</span>');
      if (d.notes) m.push('<span class="m rv note" title="' + esc(t('Records on this step')) + '"><i></i>' + (d.notes > 1 ? d.notes : '') + '</span>');
      if (d.ai) m.push('<span class="m rv ai" title="' + esc(t('AI inference')) + '"><i></i>' + (d.ai > 1 ? d.ai : '') + '</span>');
      if (d.check) m.push('<span class="m chk ck-' + d.check + '" title="' + esc(t('Accepted behaviour kept as a check') + ': ' + t(FR.checkWords[d.check] || d.check)) + '">' + FR.checkGlyph(d.check) + '</span>');
      if (d.rule) m.push('<span class="m rul ck-' + d.rule + '" title="' + esc(t('A rule is stated on this step') + ': ' + t(FR.ruleWords[d.rule] || d.rule)) + '">' + FR.ruleGlyph(d.rule) + '</span>');
      if (d.request) m.push('<span class="m req rq-' + d.request + '" title="' + esc(t('A change is asked for here') + ': ' + t(FR.requestWords[d.request] || d.request)) + '">✎</span>');
      if (d.aiStage) m.push('<span class="m rv ai" title="' + esc(t('Grouped and named by {who}: an inference, until you take it over', { who: d.aiStage })) + '"><i></i></span>');
      if (d.unknown) m.push('<span class="m unk" title="' + esc(d.unknownWhy || t('unknown parts')) + '">?</span>');
      if (d.inside) {
        // what is still open inside a closed node, so that it can be seen from the level above
        const r = d.inside;
        const bits = [];
        const say = [];
        const part = (n, cls, glyph, text) => {
          if (!n) return;
          bits.push('<b class="' + cls + '">' + glyph + (n > 1 ? n : '') + '</b>');
          say.push(t(text, { n }));
        };
        part(r.broken, 'b', '✘', '{n} check(s) or rule(s) that do not hold');
        part(r.unknown, 'u', '?', '{n} call(s) decided at run time');
        part(r.pending, 'p', '!', '{n} changed step(s) not yet observed');
        part(r.open, 'o', '□', '{n} open record(s)');
        part(r.ai, 'a', '◇', '{n} AI inference(s)');
        part(r.confirmed, 'c', '✓', '{n} confirmed record(s)');
        m.push('<span class="m roll" title="' + esc(t('Inside') + ': ' + say.join(', ')) + '">' + bits.join('') + '</span>');
      }
      return m.join('');
    }

    _node(v, d) {
      const n = v.node;
      const cls = ['nd', 'k-' + v.kind];
      if (v.open) cls.push('open');
      if (v.region) cls.push('head'); // graph view: the card at the top of an opened container's region
      if (v.canToggle) cls.push('can-toggle');
      if (d.selected) cls.push('sel');
      if (d.dim) cls.push('dim');
      if (d.up) cls.push('up');
      if (d.down) cls.push('down');
      if (d.diff) cls.push('d-' + d.diff);
      if (d.pending) cls.push('pending');
      if (d.obs) cls.push('o-' + d.obs);
      if (d.unknown) cls.push('unknown');
      if (d.hit) cls.push('hit');
      if (d.hitCurrent) cls.push('hit-current');
      if (d.mark) cls.push('marked');
      if (d.markNow) cls.push('marked-now');
      if (d.earliest) cls.push('earliest');
      if (v.candidate) cls.push('candidate');
      if (v.isRoot) cls.push('root');
      if (n.flags && n.flags.indexOf('import') >= 0) cls.push('quiet');
      if (n.flags && n.flags.indexOf('call') >= 0 && v.kind !== 'flowbox') cls.push('is-call');
      if (v.swap) cls.push('says'); // read as behaviour: what the step does first, its code under it
      const style = 'left:' + v.x + 'px;top:' + v.y + 'px;width:' + v.w + 'px;height:' + v.h + 'px';
      const out = ['<div class="' + cls.join(' ') + '" data-key="' + esc(v.key) + '" style="' + style + '" tabindex="0" role="button">'];
      if (d.diff) {
        const tip = d.diff === 'changed'
          ? d.pending ? t('Implementation changed, behavior not yet verified') : t('changed')
          : d.diff === 'added' ? t('added') : t('contains a change');
        out.push('<div class="bar" title="' + esc(tip) + '"></div>');
      }
      let label;
      let title = '';
      if (v.kind === 'callref') {
        label = '<span class="kw">' + esc(t('calls')) + '</span> ' + esc(v.label);
        title = v.call && v.call.note ? v.call.note : '';
      } else if (v.kind === 'flowbox') {
        label = esc(n.label);
        if (v.candidate) label = '<span class="kw">' + esc(t('candidate')) + '</span> ' + label;
      } else {
        label = esc(v.swap ? n.title : n.label);
      }
      // whose words they are, when they are not the source's: an assistant's are its inference
      const by = n.titleBasis === 'ai' ? '<span class="by ai" title="' + esc(t('Said by {who}: an inference, until you take it over', { who: String(n.titleBy || 'AI').replace(/^ai:/, '') }) + (n.titleStale ? '. ' + t('Written before this step\'s code changed.') : '')) + '">◇</span>' : '';
      if (v.swap) {
        label = by + label;
        title = n.title + '\n' + n.label;
      }
      const head = ['<div class="hd" style="height:' + Math.min(v.headH || v.h, FR.metrics.headH) + 'px" title="' + esc(title || n.label) + '">'];
      head.push('<span class="ttl">' + label + '</span>');
      const marks = v.kind === 'callref' ? '' : this._marks(v, d);
      if (marks) head.push('<span class="marks">' + marks + '</span>');
      if (v.recursive) head.push('<span class="m rec" title="' + esc(t('recursive call')) + '">↺</span>');
      if (v.id && v.kind !== 'arm' && n.kind !== 'group') {
        head.push('<span class="pin' + (d.pinned ? ' on' : '') + '" role="button" aria-pressed="' + (d.pinned ? 'true' : 'false') + '" title="' + esc(t(d.pinned ? 'Hide the recorded values' : 'Show the recorded values here')) + ' (V)"><i></i></span>');
      }
      if (v.kind !== 'callref' && v.kind !== 'arm') head.push('<span class="src" title="' + esc(t('Open in editor')) + '" role="button">↗</span>');
      if (v.canToggle) head.push('<span class="tog" role="button" aria-expanded="' + (v.open ? 'true' : 'false') + '" title="' + esc(t(v.open ? 'Close' : 'Open here') + (v.kind === 'arm' ? '' : '. ' + t('Double-click the card to show it as a graph of its own.'))) + '">' + (v.open ? '▾' : '▸') + '</span>');
      head.push('</div>');
      out.push(head.join(''));
      if (v.kind !== 'callref' && v.kind !== 'arm') {
        // a stage says how much is in it, when nobody has said what it is for
        const sub = v.swap ? n.label : n.kind === 'group' && !n.title ? t(v.steps === 1 ? '1 step' : '{n} steps', { n: v.steps }) : n.title;
        if (v.rows.subtitle) out.push('<div class="sub' + (n.titleStale ? ' stale' : '') + '" title="' + esc(sub) + '">' + (v.swap ? '' : by) + esc(sub) + '</div>');
        if (FR.takes && FR.takes(v)) out.push('<div class="ft"><span class="takes" title="' + esc(t('Reads') + ': ' + n.reads.join(', ')) + '">← ' + esc(n.reads.join(', ')) + '</span></div>');
        if (v.rows.footer && v.kind !== 'flowbox') out.push(this._footer(n));
        if (v.vals) out.push(this._values(v.vals));
      }
      out.push('</div>');
      return out.join('');
    }

    /** Recorded values under a card, like the output of a notebook cell (see values.js). */
    _values(p) {
      const out = ['<div class="vals ' + p.kind + (p.cls ? ' ' + p.cls : '') + '" style="height:' + p.h + 'px">'];
      if (p.kind === 'note') out.push('<div class="vl">' + esc(p.note) + '</div>');
      else {
        out.push('<div class="vh"><span class="mark observed"></span>' + esc(p.head) + '</div>');
        const cut = (s) => (s.length > 400 ? s.slice(0, 399) + '…' : s);
        for (const r of p.rows) {
          out.push('<div class="vr' + (r.differs ? ' differs' : '') + '" title="' + esc(r.name + ' = ' + r.tip) + '">');
          out.push('<div class="vl"><span class="vn">' + esc(r.name) + '</span>' + (r.own ? '' : '<span class="vv">' + esc(cut(r.a)) + '</span>') + '<span class="vm">' + esc(r.meta) + '</span></div>');
          if (r.own) out.push('<div class="vl"><span class="vk">' + (r.b !== null ? 'A' : '') + '</span><span class="vv">' + esc(cut(r.a)) + '</span>' + (r.metaA ? '<span class="vm">' + esc(r.metaA) + '</span>' : '') + '</div>');
          if (r.b !== null) out.push('<div class="vl"><span class="vk">B</span><span class="vv">' + esc(cut(r.b)) + '</span>' + (r.metaB ? '<span class="vm">' + esc(r.metaB) + '</span>' : '') + '</div>');
          if (r.extra) out.push('<div class="vl"><span class="vk"></span><span class="vv vx">' + esc(r.extra) + '</span></div>');
          out.push('</div>');
        }
        if (p.more) out.push('<div class="vl vmore">+' + p.more + ' ' + esc(t('more in the side panel')) + '</div>');
      }
      out.push('</div>');
      return out.join('');
    }

    _footer(n) {
      const parts = [];
      const mut = n.mutates || [];
      const writes = (n.writes || []).filter((w) => mut.indexOf(w) < 0);
      if (writes.length) parts.push('<span class="out" title="' + esc(t('Writes') + ': ' + writes.join(', ')) + '">→ ' + esc(writes.join(', ')) + '</span>');
      if (mut.length) parts.push('<span class="mut" title="' + esc(t('Changes in place') + ': ' + mut.join(', ')) + '">⟲ ' + esc(mut.join(', ')) + '</span>');
      for (const io of n.io || []) {
        const arrow = io.mode === 'write' ? '⇡' : '⇣';
        parts.push('<span class="io io-' + esc(io.mode) + '" title="' + esc(io.api + ' ' + (io.target || '')) + '">' + arrow + ' ' + esc(shortTarget(io.target || io.api)) + '</span>');
      }
      return '<div class="ft">' + parts.join('') + '</div>';
    }
  }

  function shortTarget(text) {
    text = String(text);
    return text.length > 28 ? '…' + text.slice(-27) : text;
  }

  FR.Canvas = Canvas;
  FR.esc = esc;
})(typeof window !== 'undefined' ? window : globalThis);
