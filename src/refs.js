// Reference tokens that tie an AI answer (or any text) back to the graph:
//
//   [[fr:node:<id>@<graphVersion>]]     [[fr:edge:<id>@<graphVersion>]]
//   [[fr:run:<runId>]]                  [[fr:obs:<runId>/<nodeId>]]
//   [[fr:review:<id>]]  [[fr:exp:<id>]] [[fr:graph:<graphVersion>]]
//
// An optional "|label" may follow. The grammar is identical to
// python/flowreview/context.py (REF_RE); keep the two in step.
'use strict';

const REF_TYPES = ['node', 'edge', 'graph', 'run', 'obs', 'review', 'exp'];
const REF_SOURCE =
  '\\[\\[fr:(node|edge|graph|run|obs|review|exp):([A-Za-z0-9_\\-./]+?)' +
  '(?:@(g_[0-9a-f]{6,64}))?(?:\\|([^\\]\\n]{0,200}))?\\]\\]';

function refRegExp() {
  return new RegExp(REF_SOURCE, 'g');
}

/** All reference tokens in `text`, in order. */
function parseRefs(text) {
  const out = [];
  if (!text) return out;
  const re = refRegExp();
  let m;
  while ((m = re.exec(text)) !== null) {
    out.push({
      type: m[1],
      id: m[2],
      graphVersion: m[3] || null,
      label: m[4] || null,
      start: m.index,
      end: m.index + m[0].length,
      token: m[0],
    });
  }
  return out;
}

function formatRef(type, id, graphVersion, label) {
  if (!REF_TYPES.includes(type)) throw new Error('unknown reference type ' + type);
  let text = '[[fr:' + type + ':' + id;
  if (graphVersion) text += '@' + graphVersion;
  if (label) text += '|' + String(label).replace(/\]/g, ')').replace(/\n/g, ' ').slice(0, 120);
  return text + ']]';
}

/** First token in `text`, or null. Accepts a bare `node:<id>@<g>` as a convenience. */
function firstRef(text) {
  const refs = parseRefs(text);
  if (refs.length) return refs[0];
  const bare = /^\s*(?:fr:)?(node|edge|graph|run|obs|review|exp):([A-Za-z0-9_\-./]+?)(?:@(g_[0-9a-f]{6,64}))?\s*$/.exec(
    text || ''
  );
  if (!bare) return null;
  const token = formatRef(bare[1], bare[2], bare[3] || null);
  return { type: bare[1], id: bare[2], graphVersion: bare[3] || null, label: null, start: 0, end: token.length, token };
}

module.exports = { REF_TYPES, REF_SOURCE, refRegExp, parseRefs, formatRef, firstRef };
