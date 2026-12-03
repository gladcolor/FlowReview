// Runs the bundled `flowreview` Python package and returns its JSON.
//
// The interpreter is started in isolated mode (-I) with the launcher script
// path, so neither the analyzed project's files nor its environment variables
// can shadow the package. The package only *reads* the project.
'use strict';

const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const MIN_VERSION = [3, 9];
const MAX_BUFFER = 256 * 1024 * 1024;

class FlowReviewError extends Error {
  constructor(code, message, extra) {
    super(message);
    this.name = 'FlowReviewError';
    this.code = code;
    this.extra = extra || {};
  }
}

function cliPath(extensionPath) {
  return path.join(extensionPath, 'python', 'flowreview_cli.py');
}

function probe(command, args) {
  return new Promise((resolve) => {
    const script = 'import sys; print("%d.%d.%d" % sys.version_info[:3])';
    let child;
    try {
      child = cp.execFile(command, args.concat(['-I', '-c', script]), { timeout: 15000, windowsHide: true }, (err, stdout) => {
        if (err) return resolve(null);
        const m = /^(\d+)\.(\d+)\.(\d+)/.exec(String(stdout).trim());
        if (!m) return resolve(null);
        const version = [Number(m[1]), Number(m[2]), Number(m[3])];
        const ok = version[0] > MIN_VERSION[0] || (version[0] === MIN_VERSION[0] && version[1] >= MIN_VERSION[1]);
        resolve({ command, args, version: version.join('.'), ok });
      });
    } catch (e) {
      return resolve(null);
    }
    child.on('error', () => resolve(null));
  });
}

/**
 * Find a usable interpreter. `candidates` is an ordered list of
 * {command, args, source}. Returns {command, args, version, source}.
 */
async function findPython(candidates) {
  const tried = [];
  for (const cand of candidates) {
    if (!cand || !cand.command) continue;
    const res = await probe(cand.command, cand.args || []);
    if (res && res.ok) return Object.assign({ source: cand.source }, res);
    tried.push(cand.command + (res ? ' (Python ' + res.version + ' is too old)' : ' (not runnable)'));
  }
  throw new FlowReviewError(
    'python-missing',
    'Flow Review needs Python ' + MIN_VERSION.join('.') + ' or newer to read your source. Tried: ' +
      (tried.join('; ') || 'nothing') +
      '. Set "Flow Review: Python Path" in Settings.',
    { tried }
  );
}

function defaultCandidates(configured, pythonExtensionPath) {
  const list = [];
  if (configured) list.push({ command: configured, args: [], source: 'flowReview.pythonPath' });
  if (pythonExtensionPath) list.push({ command: pythonExtensionPath, args: [], source: 'python.defaultInterpreterPath' });
  list.push({ command: 'python', args: [], source: 'PATH' });
  list.push({ command: 'python3', args: [], source: 'PATH' });
  if (process.platform === 'win32') list.push({ command: 'py', args: ['-3'], source: 'py launcher' });
  return list;
}

/**
 * Run one CLI command. `opts`: {root, store, stdin (object), cwd}.
 * Resolves with the parsed JSON (without the "ok" flag check failing);
 * rejects with FlowReviewError carrying the CLI's error code.
 */
function run(python, extensionPath, args, opts) {
  opts = opts || {};
  const argv = (python.args || []).concat(['-I', cliPath(extensionPath)]);
  if (opts.root) argv.push('--root', opts.root);
  if (opts.store) argv.push('--store', opts.store);
  if (opts.stdin !== undefined) argv.push('--stdin');
  for (const a of args) argv.push(String(a));
  return new Promise((resolve, reject) => {
    let child;
    try {
      child = cp.spawn(python.command, argv, {
        cwd: opts.cwd || os.tmpdir(), // never the project: nothing there may shadow a module
        windowsHide: true,
        env: Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONDONTWRITEBYTECODE: '1' }),
      });
    } catch (e) {
      return reject(new FlowReviewError('python-missing', 'Could not start Python: ' + e.message));
    }
    const out = [];
    const err = [];
    let size = 0;
    let killed = false;
    const timer = setTimeout(() => {
      killed = true;
      child.kill();
    }, opts.timeout || 180000);
    child.stdout.on('data', (d) => {
      size += d.length;
      if (size > MAX_BUFFER) {
        killed = true;
        child.kill();
        return;
      }
      out.push(d);
    });
    child.stderr.on('data', (d) => err.push(d));
    child.on('error', (e) => {
      clearTimeout(timer);
      reject(new FlowReviewError('python-missing', 'Could not start Python (' + python.command + '): ' + e.message));
    });
    child.on('close', () => {
      clearTimeout(timer);
      if (killed) return reject(new FlowReviewError('timeout', 'The analysis took too long or returned too much data and was stopped.'));
      const text = Buffer.concat(out).toString('utf8');
      let data;
      try {
        data = JSON.parse(text);
      } catch (e) {
        const detail = Buffer.concat(err).toString('utf8').trim().slice(-1500);
        return reject(new FlowReviewError('no-json', 'Flow Review got no answer from its analysis process.' + (detail ? '\n' + detail : ''), { stderr: detail }));
      }
      if (data && data.ok) return resolve(data);
      const e = (data && data.error) || { code: 'unknown', message: 'unknown error' };
      reject(new FlowReviewError(e.code || 'unknown', e.message || 'unknown error', e));
    });
    if (opts.stdin !== undefined) child.stdin.end(JSON.stringify(opts.stdin), 'utf8');
    else child.stdin.end();
  });
}

function fileExists(p) {
  try {
    return fs.statSync(p).isFile();
  } catch (e) {
    return false;
  }
}

module.exports = { FlowReviewError, findPython, defaultCandidates, run, cliPath, fileExists, MIN_VERSION };
