// Activity-bar tree: the flows that exist in this workspace, so a reopened
// project shows the same review state it was left in.
'use strict';

const vscode = require('vscode');
const path = require('path');

class EntriesTree {
  constructor(host, listEntries) {
    this.host = host;
    this.listEntries = listEntries;
    this._emitter = new vscode.EventEmitter();
    this.onDidChangeTreeData = this._emitter.event;
  }

  refresh() {
    this._emitter.fire();
  }

  getTreeItem(element) {
    return element;
  }

  async getChildren(element) {
    if (element) return element.children || [];
    let entries;
    try {
      entries = await this.listEntries(this.host);
    } catch (err) {
      const item = new vscode.TreeItem(err.message, vscode.TreeItemCollapsibleState.None);
      item.iconPath = new vscode.ThemeIcon('warning');
      item.command = { command: 'workbench.action.openSettings', title: 'Open Settings', arguments: ['flowReview.pythonPath'] };
      return [item];
    }
    const manyRoots = new Set(entries.map((e) => e.root)).size > 1;
    // the place to start from: the project at a glance, found by scanning it
    const tops = [];
    if (entries.length) {
      const roots = Array.from(new Set(entries.map((e) => e.root)));
      for (const root of roots) {
        const change = new vscode.TreeItem('What changed', vscode.TreeItemCollapsibleState.None);
        change.description = manyRoots ? path.basename(root) : 'the quick check, by rules';
        change.iconPath = new vscode.ThemeIcon('checklist');
        change.tooltip = 'What the folder does differently from the last commit, and what speaks against it. Nothing is run.';
        change.command = { command: 'flowReview.checkChange', title: 'Check What Changed', arguments: [root] };
        change.contextValue = 'check';
        tops.push(change);
        const over = new vscode.TreeItem('Project overview', vscode.TreeItemCollapsibleState.None);
        over.description = manyRoots ? path.basename(root) : 'entries, inputs, outputs, behaviour';
        over.iconPath = new vscode.ThemeIcon('compass');
        over.tooltip = 'Scan the project: where it starts, what it takes in, what it produces, what changes its behaviour';
        over.command = { command: 'flowReview.overview', title: 'Project Overview', arguments: [root] };
        over.contextValue = 'overview';
        tops.push(over);
      }
    }
    // the project as one graph comes first, then its entries
    entries.sort((a, b) => (a.entry.kind === 'project' ? 0 : 1) - (b.entry.kind === 'project' ? 0 : 1));
    return tops.concat(entries.map(({ root, entry }) => {
      const whole = entry.kind === 'project';
      const label = entry.qualname || path.basename(entry.file);
      const item = new vscode.TreeItem(label, vscode.TreeItemCollapsibleState.Collapsed);
      item.description = whole ? 'the whole project as one graph' : entry.file + (manyRoots ? '  (' + path.basename(root) + ')' : '');
      item.iconPath = new vscode.ThemeIcon(entry.lastError ? 'warning' : whole ? 'type-hierarchy' : 'type-hierarchy-sub');
      item.tooltip = entry.key + '\ncurrent graph ' + entry.current;
      item.command = { command: 'flowReview.openEntry', title: 'Open Flow', arguments: [root, entry.key] };
      const kids = [];
      const base = entry.baseline;
      const baseItem = new vscode.TreeItem(
        base ? 'Baseline ' + base.graphVersion : 'No baseline confirmed',
        vscode.TreeItemCollapsibleState.None
      );
      baseItem.description = base ? 'by ' + base.confirmedBy.replace(/^human:/, '') + ', ' + base.confirmedAt.slice(0, 10) : '';
      baseItem.iconPath = new vscode.ThemeIcon(base ? 'verified' : 'circle-outline');
      if (base && base.graphVersion !== entry.current) {
        baseItem.description += '  (source changed since)';
        baseItem.iconPath = new vscode.ThemeIcon('diff');
      }
      baseItem.command = item.command;
      kids.push(baseItem);
      const cur = new vscode.TreeItem('Current graph ' + entry.current, vscode.TreeItemCollapsibleState.None);
      cur.description = entry.analyzedAt ? 'analyzed ' + entry.analyzedAt.slice(0, 16).replace('T', ' ') : '';
      cur.iconPath = new vscode.ThemeIcon('git-commit');
      cur.command = item.command;
      kids.push(cur);
      if (entry.lastError) {
        const err = new vscode.TreeItem('Last analysis failed', vscode.TreeItemCollapsibleState.None);
        err.description = entry.lastError.message;
        err.tooltip = entry.lastError.message;
        err.iconPath = new vscode.ThemeIcon('error');
        kids.push(err);
      }
      item.children = kids;
      return item;
    }));
  }
}

module.exports = { EntriesTree };
