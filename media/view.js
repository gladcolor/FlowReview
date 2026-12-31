// Model index and view-tree construction. Pure data in, pure data out
// (no DOM), so it runs in the webview and under node:test alike.
//
// A function's flow is extracted once and can be shown at every place it is
// called. A *view node* is therefore an instance of a model node, identified
// by a key that spells the chain of call sites leading to it:
//
//     <nodeId>                       a node of the entry flow
//     <siteKey>><flowId>:<nodeId>    a node of a callee flow opened at siteKey
//     <containerKey>~<flowId>        the "calls ..." row of a container header
//
// Levels. A graph is read from the top: a container (a stage, a loop, a
// branch) or a call is open or closed, and what is open is what is on screen.
//   - The reader says so for one node (ui.expanded / ui.collapsed), or
//   - asks for a level (ui.level = n: everything down to depth n), or
//   - leaves it to the view: a container shows as many of its levels as fit
//     without crowding (Model.fits), so a short function is seen whole and a
//     long one as its stages.
// A callee is another function: by itself it is closed, and opens when asked.
// ui.focus names a node that is shown as a graph of its own, without what is
// around it; the view then starts at that node and says how it got there
// (view.crumbs).
//
// The same thing at every scale. A project opens into entries, an entry into
// stages, a stage into steps, a call into another function, which opens the
// same way. Whatever its level, a node is read the same way: what it is, where
// it applies, what it rests on, what happened to it, and what is still open in
// it. The last is rolled up (Model.rollup): a closed node says what waits
// inside it, so the place that needs attention can be seen from the top.
(function (root) {
  'use strict';
  const FR = (root.FR = root.FR || {});

  const TERMINAL = { return: 1, raise: 1, break: 1, continue: 1 };
  const CONTAINER = { entry: 1, branch: 1, arm: 1, loop: 1, try: 1, with: 1, group: 1 };
  // Change requests (python/flowreview/changereq.py): the states one can be in, and which are still open.
  FR.requestWords = {
    asked: 'asked', handed: 'with an assistant', reported: 'reported done, step unchanged', nearby: 'changed nearby',
    changed: 'changed, not yet verified', observed: 'changed and observed', accepted: 'accepted', withdrawn: 'withdrawn', lost: 'step not found',
  };
  // Checks (python/flowreview/checks.py): how a kept behaviour did when it was last run again.
  FR.checkWords = {
    pass: 'same as accepted', fail: 'differs from what was accepted', 'not-reached': 'the step was not reached',
    unproven: 'the run does not show whether the step was entered',
    'not-comparable': 'not enough recorded to compare',
    error: 'the run failed', stale: 'not run since the code changed', 'not-run': 'not run yet',
  };
  // Rules (python/flowreview/rules.py): how a step compared between the two calls of a rule when they were last made.
  FR.ruleWords = {
    pass: 'holds', fail: 'does not hold', 'not-reached': 'the step was not reached',
    unproven: 'the run does not show whether the step was entered',
    'not-comparable': 'not enough recorded to say',
    error: 'a run failed', stale: 'not run since the code changed', 'not-run': 'not run yet',
  };
  // Scenarios (python/flowreview/scenarios.py): what the last run of a way to run the entry showed.
  // Nothing passes: it reached the steps it is kept for, or it did not, or that is not known.
  FR.scenarioWords = {
    waived: 'changed inputs were allowed, though no difference was found',
    ok: 'reached what it is kept for', 'not-reached': 'did not reach a step it is kept for', failed: 'the run failed',
    stale: 'not run since the code changed', 'not-run': 'not run yet',
    // the last run does not speak for the scenario as kept: a step is no longer the statement
    // that was kept, or the run was allowed on files that were not as kept
    'not-known': 'cannot say for a step it is kept for', 'other-files': 'its last run was on files that were not as kept',
  };
  // What is not as it was when a scenario was kept, by the kind the model gives (scenarios.readiness).
  FR.scenarioProblems = {
    'entry-missing': 'The file of the entry is not there: {name}', 'cwd-missing': 'The folder it is started in is not there: {name}',
    'input-missing': 'An input file is not there: {name}', 'input-changed': 'An input file is not what it was: {name}',
    'file-missing': 'A file it read is not there: {name}', 'file-changed': 'A file it read is not what it was: {name}',
    'file-appeared': 'A file it looked for and did not find is there now: {name}',
    'folder-missing': 'A folder it listed is not there: {name}', 'folder-changed': 'A folder it listed does not hold what it held: {name}',
  };
  // Why the last run could not be judged by a step it is kept for (lastRun.notKnown): the words the recorder prints.
  FR.scenarioUnknown = {
    gone: 'this step is not in the graph of that run',
    reached: 'the statement there is now `{label}` ({where}), which the run reached',
    missed: 'the statement there is now `{label}` ({where}), which the run did not reach',
  };
  // The sign on a card. Only a result of the code as it is says that something holds or does not:
  // stale, not run, not reached and not comparable are all "not known", and look it.
  FR.checkGlyph = (state) => (state === 'pass' ? '✔' : state === 'fail' || state === 'error' ? '✘' : '?');
  FR.ruleGlyph = (state) => (state === 'pass' ? '≡' : state === 'fail' || state === 'error' ? '≢' : '?');
  FR.requestOpen = ['asked', 'handed', 'reported', 'nearby', 'changed', 'observed', 'lost'];

  const BUDGET = 24; // cards a container shows by itself; beyond that its inner levels start closed

  class Model {
    constructor(bundle) {
      this.bundle = bundle;
      this.snapshot = bundle.snapshot;
      this.graphVersion = bundle.graphVersion;
      this.nodes = new Map();
      this.flows = new Map();
      this.flowOfRoot = new Map();
      this.edgesFrom = new Map();
      this.edgesTo = new Map();
      this.edges = new Map();
      this.byFlow = new Map();
      for (const n of this.snapshot.nodes) {
        this.nodes.set(n.id, n);
        if (!this.byFlow.has(n.flow)) this.byFlow.set(n.flow, []);
        this.byFlow.get(n.flow).push(n);
      }
      for (const f of this.snapshot.flows) {
        this.flows.set(f.id, f);
        this.flowOfRoot.set(f.root, f);
      }
      for (const e of this.snapshot.edges) {
        this.edges.set(e.id, e);
        if (!this.edgesFrom.has(e.from)) this.edgesFrom.set(e.from, []);
        if (!this.edgesTo.has(e.to)) this.edgesTo.set(e.to, []);
        this.edgesFrom.get(e.from).push(e);
        this.edgesTo.get(e.to).push(e);
      }
      this.entryFlow = this.snapshot.entry.flow;
      this.diff = bundle.diff && !bundle.diff.missing ? bundle.diff : null;
      this.reviewsByNode = new Map();
      for (const r of bundle.reviews || []) {
        if (r.target.type !== 'node') continue;
        if (!this.reviewsByNode.has(r.target.id)) this.reviewsByNode.set(r.target.id, []);
        this.reviewsByNode.get(r.target.id).push(r);
      }
      this.experimentsByNode = new Map();
      for (const x of bundle.experiments || []) {
        if (!this.experimentsByNode.has(x.node)) this.experimentsByNode.set(x.node, []);
        this.experimentsByNode.get(x.node).push(x);
      }
      this._paths = null;
    }

    node(id) {
      return this.nodes.get(id);
    }

    flow(id) {
      return this.flows.get(id);
    }

    /** Distinct callee flows reachable from a node's own calls, in call order. */
    callFlows(node) {
      const out = [];
      const seen = new Set();
      for (const call of node.calls || []) {
        const targets = [];
        if (call.flow) targets.push({ flowId: call.flow, candidate: call.resolution !== 'project' });
        for (const f of call.candidateFlows || []) targets.push({ flowId: f, candidate: true });
        for (const t of targets) {
          if (seen.has(t.flowId) || !this.flows.has(t.flowId)) continue;
          seen.add(t.flowId);
          out.push({ flowId: t.flowId, candidate: t.candidate, call });
        }
      }
      return out;
    }

    ancestors(id) {
      const out = [];
      let cur = this.nodes.get(id);
      while (cur && cur.parent) {
        out.push(cur.parent);
        cur = this.nodes.get(cur.parent);
      }
      return out;
    }

    /** Data-edge neighbours within one hop and transitively (same flow). */
    dataReach(id) {
      const walk = (table, end) => {
        const near = new Map();
        const far = new Set();
        const queue = [];
        for (const e of table.get(id) || []) {
          if (e.kind !== 'data') continue;
          near.set(e[end], e);
          queue.push(e[end]);
        }
        while (queue.length) {
          const cur = queue.pop();
          for (const e of table.get(cur) || []) {
            if (e.kind !== 'data' || near.has(e[end]) || far.has(e[end]) || e[end] === id) continue;
            far.add(e[end]);
            queue.push(e[end]);
          }
        }
        return { near, far };
      };
      return { up: walk(this.edgesTo, 'from'), down: walk(this.edgesFrom, 'to') };
    }

    /** For every flow: one chain of call sites from the entry flow that reaches it. */
    callPaths() {
      if (this._paths) return this._paths;
      const paths = new Map([[this.entryFlow, []]]);
      const sites = new Map();
      for (const n of this.snapshot.nodes) {
        const calls = this.callFlows(n);
        if (!calls.length) continue;
        if (!sites.has(n.flow)) sites.set(n.flow, []);
        for (const c of calls) sites.get(n.flow).push({ nodeId: n.id, flowId: c.flowId });
      }
      const queue = [this.entryFlow];
      while (queue.length) {
        const fid = queue.shift();
        for (const s of sites.get(fid) || []) {
          if (paths.has(s.flowId)) continue;
          paths.set(s.flowId, paths.get(fid).concat([s]));
          queue.push(s.flowId);
        }
      }
      this._paths = paths;
      return paths;
    }

    /** The functions a function reaches through its calls, itself included. */
    reach(flowId) {
      if (!this._reach) this._reach = new Map();
      if (this._reach.has(flowId)) return this._reach.get(flowId);
      const seen = new Set([flowId]);
      const queue = [flowId];
      while (queue.length) {
        for (const n of this.byFlow.get(queue.pop()) || []) {
          for (const c of this.callFlows(n)) {
            if (seen.has(c.flowId)) continue;
            seen.add(c.flowId);
            queue.push(c.flowId);
          }
        }
      }
      this._reach.set(flowId, seen);
      return seen;
    }

    /**
     * What is still open inside a node, at any level: under a stage or a loop
     * its steps, under a call the function called and everything that one
     * reaches. Counts, and the first node of each kind so that it can be gone
     * to: unknown (a call decided at run time), pending (changed since the
     * baseline and not observed since), open (a record nobody confirmed), ai
     * (an assistant's finding nobody has taken up), confirmed, and broken (a
     * check or a rule a person kept that did not hold when last run). A stage an
     * assistant named is not counted: its own card says so, and a name is
     * not a finding.
     */
    rollup(id) {
      if (!this._roll) this._roll = new Map();
      if (this._roll.has(id)) return this._roll.get(id);
      const out = { unknown: 0, pending: 0, open: 0, ai: 0, confirmed: 0, broken: 0, total: 0, first: {} };
      if (!this._broken) {
        // kept behaviour that did not hold when it was last run, by the step it is about
        this._broken = new Map();
        for (const k of (this.bundle.checks || []).concat(this.bundle.rules || [])) {
          if (k.state === 'fail' || k.state === 'error') this._broken.set(k.node.id, (this._broken.get(k.node.id) || 0) + 1);
        }
      }
      const hit = (kind, n, by) => {
        out[kind] += by || 1;
        if (!out.first[kind]) out.first[kind] = n.id;
      };
      const verify = (this.diff && this.diff.verification) || {};
      const count = (n) => {
        if (n.certainty === 'unknown' && n.kind !== 'group' && n.kind !== 'entry') hit('unknown', n);
        if (verify[n.id] && verify[n.id].state === 'pending') hit('pending', n);
        if (this._broken.has(n.id)) hit('broken', n, this._broken.get(n.id));
        for (const r of this.reviewsByNode.get(n.id) || []) {
          if (r.status === 'confirmed') hit('confirmed', n);
          else if (r.author.indexOf('ai:') === 0) hit('ai', n);
          else if (r.status !== 'resolved' && r.status !== 'superseded') hit('open', n);
        }
      };
      const flows = new Set();
      const walk = (nid, self) => {
        const n = this.nodes.get(nid);
        if (!n) return;
        if (!self) count(n);
        for (const c of this.callFlows(n)) for (const f of this.reach(c.flowId)) flows.add(f);
        for (const k of n.children || []) walk(k, false);
      };
      walk(id, true);
      const node = this.nodes.get(id);
      if (node) flows.delete(node.flow); // recursion: the function it is in is not "inside" it
      for (const f of flows) for (const n of this.byFlow.get(f) || []) count(n);
      out.total = out.unknown + out.pending + out.open + out.ai + out.broken;
      this._roll.set(id, out);
      return out;
    }

    /**
     * The run of steps that a selection of steps and stages would make one
     * stage of: they must sit in one block (a function body, a loop body, a
     * branch arm), and the stage is everything from the first to the last.
     * Null when they cannot be one stage.
     */
    stageRange(ids) {
      if (!ids || !ids.length) return null;
      let block = null;
      const ends = [];
      for (const id of ids) {
        const n = this.nodes.get(id);
        if (!n || n.kind === 'arm' || n.kind === 'entry') return null;
        const b = n.kind === 'group' ? n.stage && n.stage.block : n.block;
        if (!b || (block && b !== block)) return null;
        block = b;
        if (n.kind === 'group') ends.push(n.stage.first, n.stage.last);
        else ends.push(id);
      }
      const at = ends.map((id) => (this.nodes.get(id) || {}).blockOrder);
      const lo = Math.min.apply(null, at);
      const hi = Math.max.apply(null, at);
      if (!(hi - lo >= 1)) return null;
      const members = this.snapshot.nodes
        .filter((n) => n.kind !== 'group' && n.block === block && n.blockOrder >= lo && n.blockOrder <= hi)
        .sort((a, b) => a.blockOrder - b.blockOrder);
      if (members.some((m) => m.kind === 'arm')) return null;
      // exactly an existing stage: nothing to group
      if (ids.length === 1) return null;
      for (const n of this.snapshot.nodes) {
        if (n.kind === 'group' && n.stage && n.stage.block === block && n.stage.first === members[0].id && n.stage.last === members[members.length - 1].id) return null;
      }
      return { block, count: members.length, first: members[0], last: members[members.length - 1] };
    }

    /**
     * How many levels of a container fit on screen at once: 1 is its own
     * steps, 2 also the steps of the containers among them, and so on, for as
     * long as that stays under BUDGET cards. The arms of a branch belong to it
     * and open with it. Callees are not counted: they open when asked.
     */
    fits(id) {
      if (!this._fits) this._fits = new Map();
      if (this._fits.has(id)) return this._fits.get(id);
      const cards = (nid, deeper) => {
        let n = 0;
        for (const cid of this.nodes.get(nid).children || []) {
          const c = this.nodes.get(cid);
          n += 1;
          if (!(c.children || []).length) continue;
          if (c.kind === 'arm') n += cards(cid, deeper);
          else if (deeper > 0) n += cards(cid, deeper - 1);
        }
        return n;
      };
      let levels = 1;
      let shown = cards(id, 0);
      for (;;) {
        const next = cards(id, levels);
        if (next === shown || next > BUDGET) break;
        shown = next;
        levels += 1;
      }
      this._fits.set(id, levels);
      return levels;
    }

    /**
     * Expansion state changes needed to make `nodeId` visible, and its key.
     * Returns null when the node cannot be reached from the entry flow.
     */
    reveal(nodeId, ui) {
      const node = this.nodes.get(nodeId);
      if (!node) return null;
      const path = this.callPaths().get(node.flow);
      if (!path) return null;
      let prefix = '';
      const show = (key) => {
        ui.expanded.add(key);
        ui.collapsed.delete(key);
      };
      const open = (id) => {
        for (const anc of this.ancestors(id)) {
          const up = this.nodes.get(anc);
          if (up && up.parent) show(prefix + anc); // the function's own card is always open
        }
      };
      for (const step of path) {
        open(step.nodeId);
        const site = this.nodes.get(step.nodeId);
        const isContainer = (site.children || []).length > 0;
        const siteKey = isContainer ? prefix + step.nodeId + '~' + step.flowId : prefix + step.nodeId;
        if (isContainer) show(prefix + step.nodeId);
        show(siteKey);
        prefix = siteKey + '>' + step.flowId + ':';
      }
      open(nodeId);
      return prefix + nodeId;
    }
  }

  function hasFooter(node) {
    return (node.writes || []).length > 0 || (node.mutates || []).length > 0 || (node.io || []).length > 0;
  }

  /** Build the tree of visible node instances for the current UI state. */
  function buildView(model, ui) {
    let index = new Map(); // key -> view node
    let byId = new Map(); // node id -> [keys]
    const level = ui.level > 0 ? ui.level : 0;
    // what the reader said about one node: true (open), false (closed), null (nothing)
    // (the node shown on its own, and the nodes entered on the way to it, count as opened)
    const trail = ui.trail || [];
    const said = (key) => (key === ui.focus || trail.indexOf(key) >= 0 || ui.expanded.has(key) ? true : ui.collapsed.has(key) ? false : null);

    function reg(v) {
      index.set(v.key, v);
      if (v.id) {
        if (!byId.has(v.id)) byId.set(v.id, []);
        byId.get(v.id).push(v.key);
      }
      return v;
    }

    // ctx: { depth, auto } - how deep these steps are, and how many more
    // levels below them open by themselves
    function flowChildren(flowId, prefix, flowPath, ctx) {
      const flow = model.flow(flowId);
      const rootNode = model.node(flow.root);
      return rootNode.children.map((cid) => build(cid, prefix, flowPath, ctx));
    }

    /** The callee flow(s) opened under a call site. `asked`: the reader opened this one. */
    function calleeChildren(siteKey, calls, flowPath, depth, asked) {
      const out = [];
      for (const c of calls) {
        const flow = model.flow(c.flowId);
        const ctx = { depth, auto: asked || !level ? model.fits(flow.root) - 1 : 0 };
        const prefix = siteKey + '>' + c.flowId + ':';
        const box = reg({
          key: prefix + flow.root, id: flow.root, kind: 'flowbox', node: model.node(flow.root),
          layout: 'v', open: true, canToggle: false, candidate: c.candidate, call: c.call,
          // the call site right above already shows the description
          flowId: c.flowId, prefix, rows: { subtitle: false, footer: false },
          children: [],
        });
        box.children = flowChildren(c.flowId, prefix, flowPath.concat([c.flowId]), ctx);
        out.push(box);
      }
      return out;
    }

    function build(nodeId, prefix, flowPath, ctx) {
      const node = model.node(nodeId);
      const key = prefix + nodeId;
      const kids = node.children || [];
      const calls = model.callFlows(node);
      const live = calls.filter((c) => flowPath.indexOf(c.flowId) < 0);
      const recursive = calls.length > live.length;
      const v = reg({
        key, id: nodeId, kind: node.kind, node, prefix, children: [], open: false, canToggle: false,
        layout: 'leaf', recursive, rows: { subtitle: !!node.title || node.kind === 'group', footer: hasFooter(node) },
      });
      if (node.kind === 'group') v.steps = kids.length;
      // side by side, not one after the other: the lesser entries of a project
      const minor = (node.flags || []).indexOf('minor') >= 0;
      if (minor) v.parallel = true;
      if (kids.length || CONTAINER[node.kind]) {
        const arm = node.kind === 'arm';
        const asked = said(key);
        v.canToggle = kids.length > 0;
        v.open = kids.length > 0 && (asked !== null ? asked : arm || ctx.depth < level || (ctx.auto > 0 && !minor));
        // an arm is part of its branch: its steps are as deep as the branch's other arms
        const inner = arm ? ctx : { depth: ctx.depth + 1, auto: asked === true ? model.fits(nodeId) - 1 : Math.max(0, ctx.auto - 1) };
        v.layout = (node.kind === 'branch' && kids.length > 1) || node.kind === 'try' ? 'h' : 'v';
        if (node.kind === 'branch' && kids.length === 1) v.layout = 'v';
        if (v.open) {
          const children = [];
          if (v.layout === 'v') {
            for (const c of live) {
              // calls made by the container's own header (condition, iterable, context manager)
              const flow = model.flow(c.flowId);
              const ck = key + '~' + c.flowId;
              const rowAsked = said(ck);
              const row = reg({
                key: ck, id: null, kind: 'callref', node, prefix, call: c.call, flowId: c.flowId,
                label: flow.name, candidate: c.candidate, children: [], canToggle: true,
                open: rowAsked !== null ? rowAsked : inner.depth < level, layout: 'leaf', rows: { subtitle: false, footer: false },
              });
              if (row.open) {
                row.layout = 'v';
                row.children = calleeChildren(ck, [c], flowPath, inner.depth + 1, rowAsked === true);
              }
              children.push(row);
            }
          }
          for (const cid of kids) children.push(build(cid, prefix, flowPath, inner));
          v.children = children;
        }
        return v;
      }
      if (live.length) {
        const asked = said(key);
        v.canToggle = true;
        v.open = asked !== null ? asked : ctx.depth < level;
        if (v.open) {
          v.layout = 'v';
          v.children = calleeChildren(key, live, flowPath, ctx.depth + 1, asked === true);
        }
      }
      return v;
    }

    const entry = model.flow(model.entryFlow);
    const rootNode = model.node(entry.root);
    const rootView = reg({
      key: entry.root, id: entry.root, kind: 'flowbox', node: rootNode, prefix: '', layout: 'v',
      open: true, canToggle: false, flowId: entry.id, isRoot: true,
      rows: { subtitle: !!rootNode.title, footer: false }, children: [],
      // a project: its entries are ways in, none comes before another
      parallel: (rootNode.flags || []).indexOf('project') >= 0,
    });
    rootView.children = flowChildren(entry.id, '', [entry.id], { depth: 1, auto: level ? 0 : model.fits(entry.root) - 1 });

    // One node as a graph of its own: the view starts there. For a call, at
    // the function it calls. What is around it is not on screen.
    const at = ui.focus ? index.get(ui.focus) : null;
    if (!at || at === rootView || at.kind === 'arm' || !at.open || !at.children.length) {
      return { root: rootView, index, byId, crumbs: null, focus: null };
    }
    const crumbs = [];
    (function find(v, path) {
      if (v === at) {
        for (let i = 0; i < path.length; i++) {
          const p = path[i];
          const next = path[i + 1] || at;
          // a call and the function it opens are one step on the way
          if (p.kind !== 'flowbox' && next.kind === 'flowbox' && p.children.length === 1) continue;
          if (p.kind === 'arm' && p.children.length) continue;
          crumbs.push({ key: p === rootView ? null : p.kind === 'flowbox' && i ? path[i - 1].key : p.key, label: p.kind === 'flowbox' ? model.flow(p.flowId).name : p.kind === 'callref' ? p.label : p.node.label });
        }
        return true;
      }
      if (!v.open) return false;
      for (const c of v.children) if (find(c, path.concat([v]))) return true;
      return false;
    })(rootView, []);
    const top = at.children.length === 1 && at.children[0].kind === 'flowbox' ? at.children[0] : at;
    crumbs.push({ key: at.key, label: top.kind === 'flowbox' ? model.flow(top.flowId).name : at.kind === 'callref' ? at.label : at.node.label, here: true });
    top.isRoot = true;
    top.canToggle = false;
    if (top.kind === 'flowbox') top.rows = { subtitle: !!top.node.title, footer: false };
    index = new Map();
    byId = new Map();
    (function keep(v) {
      reg(v);
      if (v.open) for (const c of v.children) keep(c);
    })(top);
    return { root: top, index, byId, crumbs, focus: at.key };
  }

  /** Keys of every container/call site, for "expand all" / "collapse all". */
  function allToggles(view) {
    const out = [];
    for (const v of view.index.values()) if (v.canToggle) out.push(v);
    return out;
  }

  function isTerminal(v) {
    return !!TERMINAL[v.kind];
  }

  FR.Model = Model;
  FR.buildView = buildView;
  FR.allToggles = allToggles;
  FR.isTerminal = isTerminal;
  FR.CONTAINER = CONTAINER;
  FR.BUDGET = BUDGET;
  if (typeof module !== 'undefined' && module.exports) module.exports = { Model, buildView, allToggles, isTerminal, BUDGET };
})(typeof window !== 'undefined' ? window : globalThis);
