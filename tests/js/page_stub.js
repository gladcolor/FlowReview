// A small page to run the canvas's own code in: media/main.js and media/details.js as the
// extension loads them (the scripts of src/panel.js, in its order), under plain Node.
//
// It is NOT a browser: it lays nothing out and draws nothing. Elements form a real tree, so
// what "is on screen" in the side panel is what main.js last drew into it, and a button is
// pressed by calling click() on the element that is in that tree. Only the graph canvas and
// the values panel under it are replaced, by objects that accept anything: the tests that use
// this page are about the side panel and about what main.js keeps and posts.
'use strict';

const path = require('path');

const MEDIA = path.join(__dirname, '..', '..', 'media');

class Text {
  constructor(text) { this.nodeType = 3; this._text = String(text); this.parentNode = null; }
  get textContent() { return this._text; }
  set textContent(v) { this._text = String(v); }
}

class ClassList {
  constructor(el) { this.el = el; }
  _list() { return String(this.el.className || '').split(/\s+/).filter(Boolean); }
  contains(c) { return this._list().indexOf(c) >= 0; }
  add(...cs) { const l = this._list(); for (const c of cs) if (l.indexOf(c) < 0) l.push(c); this.el.className = l.join(' '); }
  remove(...cs) { this.el.className = this._list().filter((c) => cs.indexOf(c) < 0).join(' '); }
  toggle(c, on) { const want = on === undefined ? !this.contains(c) : !!on; if (want) this.add(c); else this.remove(c); return want; }
}

// selectors as the canvas code writes them: tag, #id, .class, [attr], [attr=value], with spaces (inside) and commas (or)
function parseCompound(s) {
  const out = { tag: null, classes: [], attrs: [] };
  const re = /^([a-zA-Z][\w-]*)|\.([\w-]+)|\[([\w-]+)(?:=("?)([^\]"]*)\4)?\]|#([\w-]+)/y;
  let i = 0;
  while (i < s.length) {
    re.lastIndex = i;
    const m = re.exec(s);
    if (!m) throw new Error('selector not supported by this stand-in: ' + s);
    if (m[1]) out.tag = m[1].toLowerCase();
    else if (m[2]) out.classes.push(m[2]);
    else if (m[6]) out.attrs.push(['id', m[6]]);
    else out.attrs.push([m[3], m[5] === undefined ? null : m[5]]);
    i = re.lastIndex;
  }
  return out;
}

function matchesCompound(el, c) {
  if (c.tag && el.tagName.toLowerCase() !== c.tag) return false;
  for (const k of c.classes) if (!el.classList.contains(k)) return false;
  for (const [name, value] of c.attrs) {
    const got = el.getAttribute(name);
    if (got === null || got === undefined) return false;
    if (value !== null && String(got) !== value) return false;
  }
  return true;
}

function matchesSelector(el, selector) {
  return selector.split(',').some((one) => {
    const parts = one.trim().split(/\s+/).map(parseCompound);
    if (!matchesCompound(el, parts[parts.length - 1])) return false;
    let i = parts.length - 2;
    let node = el.parentNode;
    while (i >= 0 && node) {
      if (node.nodeType === 1 && matchesCompound(node, parts[i])) i--;
      node = node.parentNode;
    }
    return i < 0;
  });
}

class Element {
  constructor(tag) {
    this.nodeType = 1;
    this.tagName = String(tag).toUpperCase();
    this.childNodes = [];
    this.parentNode = null;
    this.className = '';
    this.attrs = {};
    this.listeners = {};
    this.style = { setProperty(k, v) { this[k] = v; }, removeProperty(k) { delete this[k]; } };
    this.dataset = {};
    this.classList = new ClassList(this);
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.value = '';
  }
  get children() { return this.childNodes.filter((n) => n.nodeType === 1); }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  get textContent() { return this.childNodes.map((n) => n.textContent).join(''); }
  set textContent(v) { this.childNodes = []; if (v !== '' && v !== null && v !== undefined) this.appendChild(new Text(v)); }
  set innerHTML(v) {
    if (v !== '') throw new Error('this stand-in only clears with innerHTML');
    for (const n of this.childNodes) n.parentNode = null;
    this.childNodes = [];
  }
  get innerHTML() { return ''; }
  setAttribute(k, v) {
    this.attrs[k] = String(v);
    if (k.indexOf('data-') === 0) this.dataset[k.slice(5).replace(/-([a-z])/g, (m, c) => c.toUpperCase())] = String(v);
    if (k === 'class') this.className = String(v);
    if (k === 'open') this.open = true;
    if (k === 'type') this.type = String(v);
    if (k === 'title') this.title = String(v);
  }
  getAttribute(k) { return k === 'class' ? this.className : Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); }
  appendChild(kid) { if (kid.parentNode) kid.parentNode.removeChild(kid); kid.parentNode = this; this.childNodes.push(kid); return kid; }
  append(...kids) { for (const k of kids) this.appendChild(typeof k === 'string' ? new Text(k) : k); }
  insertBefore(kid, ref) {
    if (kid.parentNode) kid.parentNode.removeChild(kid);
    const at = ref ? this.childNodes.indexOf(ref) : -1;
    kid.parentNode = this;
    if (at < 0) this.childNodes.push(kid);
    else this.childNodes.splice(at, 0, kid);
    return kid;
  }
  removeChild(kid) { const at = this.childNodes.indexOf(kid); if (at >= 0) this.childNodes.splice(at, 1); kid.parentNode = null; return kid; }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceWith(other) {
    const p = this.parentNode;
    if (!p) return;
    const at = p.childNodes.indexOf(this);
    if (other.parentNode) other.parentNode.removeChild(other);
    p.childNodes[at] = other;
    other.parentNode = p;
    this.parentNode = null;
  }
  replaceChildren(...kids) { this.innerHTML = ''; this.append(...kids); }
  contains(other) { for (let n = other; n; n = n.parentNode) if (n === this) return true; return false; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); }
  dispatchEvent(ev) { if (ev instanceof Event) ev = { type: ev.type }; ev.target = ev.target || this; for (const fn of (this.listeners[ev.type] || []).slice()) fn(ev); return true; }
  /** Is it in the page, as drawn last? An element the side panel was drawn without is not. */
  get onScreen() { for (let n = this; n; n = n.parentNode) if (n === Element.root) return true; return false; }
  /**
   * A press by a person: true when the press reached the button. Nothing happens on a button
   * that is disabled or that is no longer in the page, as in a browser.
   */
  click() {
    if (this.disabled || !this.onScreen) return false;
    if (this.type === 'checkbox') this.checked = !this.checked;
    this.dispatchEvent({ type: 'click', target: this, preventDefault() {}, stopPropagation() {} });
    if (this.type === 'checkbox') this.dispatchEvent({ type: 'change' });
    return true;
  }
  focus() { Element.active = this; }
  blur() { if (Element.active === this) Element.active = null; }
  select() {}
  setSelectionRange(from, to) { this.selectionStart = from; this.selectionEnd = to; }
  scrollIntoView() {}
  setPointerCapture() {}
  releasePointerCapture() {}
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 400, height: 300, x: 0, y: 0 }; }
  get offsetWidth() { return 400; }
  get offsetHeight() { return 300; }
  get clientWidth() { return 400; }
  get clientHeight() { return 300; }
  matches(sel) { return matchesSelector(this, sel); }
  closest(sel) { for (let n = this; n && n.nodeType === 1; n = n.parentNode) if (matchesSelector(n, sel)) return n; return null; }
  querySelectorAll(sel) {
    const out = [];
    const walk = (el) => { for (const k of el.children) { if (matchesSelector(k, sel)) out.push(k); walk(k); } };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
Element.root = null;
Element.active = null;

function makeDocument() {
  const html = new Element('html');
  const body = new Element('body');
  const app = new Element('div');
  app.setAttribute('id', 'app');
  html.appendChild(body);
  body.appendChild(app);
  Element.root = html;
  return {
    documentElement: html, body,
    createElement: (tag) => new Element(tag),
    createElementNS: (ns, tag) => new Element(tag),
    createTextNode: (text) => new Text(text),
    getElementById: (id) => (id === 'app' ? app : html.querySelectorAll('[id=' + id + ']')[0] || null),
    querySelector: (sel) => html.querySelector(sel),
    querySelectorAll: (sel) => html.querySelectorAll(sel),
    addEventListener() {},
    removeEventListener() {},
    get activeElement() { return Element.active; },
  };
}

/** Something that takes any call and any property: stands in for the graph canvas and the values panel only. */
function anything() {
  const f = function () {};
  return new Proxy(f, {
    get(target, prop) {
      if (prop === Symbol.toPrimitive) return () => 0;
      if (prop === 'then') return undefined;
      if (prop in target) return target[prop];
      return anything();
    },
    set(target, prop, value) { target[prop] = value; return true; },
    apply() { return anything(); },
    construct() { return anything(); },
  });
}

let opened = null;

/**
 * The canvas page, once per process (main.js keeps its state in the page it was loaded in).
 * Returns what a test needs to act as the host (`send` a message, read what was `posted`) and
 * as the reader (`insp()`: the side panel as it is on screen; press with click()).
 */
function open() {
  if (opened) return opened;
  const posted = [];
  const listeners = {};
  const document = makeDocument();
  globalThis.window = globalThis;
  globalThis.document = document;
  globalThis.addEventListener = (kind, fn) => { (listeners[kind] = listeners[kind] || []).push(fn); };
  globalThis.acquireVsCodeApi = () => ({ postMessage: (m) => posted.push(JSON.parse(JSON.stringify(m))), setState() {}, getState() { return null; } });
  globalThis.requestAnimationFrame = () => 0;
  globalThis.cancelAnimationFrame = () => {};
  globalThis.getComputedStyle = () => ({});
  for (const name of ['i18n.js', 'layout.js', 'view.js', 'values.js', 'graph.js', 'net.js', 'canvas.js', 'details.js', 'dock.js']) require(path.join(MEDIA, name));
  const FR = globalThis.FR;
  FR.Canvas = function () { return anything(); };
  FR.ValuesDock = function () { return anything(); };
  // how often the side panel is drawn: the real render, counted
  let renders = 0;
  const render = FR.Inspector.prototype.render;
  FR.Inspector.prototype.render = function () { renders++; return render.call(this); };
  require(path.join(MEDIA, 'main.js'));
  const send = (msg) => { for (const fn of listeners.message || []) fn({ data: JSON.parse(JSON.stringify(msg)) }); };
  opened = {
    FR, posted, send, document,
    insp: () => document.querySelector('.inspector'),
    renders: () => renders,
    state: FR.state, actions: FR.actions,
    /** Script errors the page reported to the host. */
    errors: () => posted.filter((m) => m.type === 'log'),
    /** A flow is given to the page as the host gives it; what the reader had chosen before is forgotten. */
    show(bundle, language) {
      const s = FR.state;
      s.pins.clear();
      s.selection = [];
      s.selKey = null;
      s.comparison = null;
      s.runId = null;
      s.overlay = null;
      for (const key of Object.keys(s.drafts)) delete s.drafts[key];
      posted.length = 0;
      send({ type: 'bundle', bundle, settings: { language: language || 'en', entry: bundle.entry.key, root: 'proj' } });
    },
  };
  return opened;
}

/** The page of the quick check (media/check.js), once per process like the canvas. */
function openCheck() {
  const posted = [];
  const listeners = {};
  const document = makeDocument();
  globalThis.window = globalThis;
  globalThis.document = document;
  globalThis.addEventListener = (kind, fn) => { (listeners[kind] = listeners[kind] || []).push(fn); };
  globalThis.acquireVsCodeApi = () => ({ postMessage: (m) => posted.push(JSON.parse(JSON.stringify(m))), setState() {}, getState() { return null; } });
  globalThis.getComputedStyle = () => ({});
  globalThis.matchMedia = () => ({ matches: false });
  for (const name of ['i18n.js', 'checkflow.js', 'check.js']) require(path.join(MEDIA, name));
  return { FR: globalThis.FR, posted, document, send: (msg) => { for (const fn of listeners.message || []) fn({ data: JSON.parse(JSON.stringify(msg)) }); } };
}

module.exports = { open, openCheck, Element, Text };
