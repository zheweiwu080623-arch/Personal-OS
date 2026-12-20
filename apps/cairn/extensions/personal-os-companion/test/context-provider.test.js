'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const { buildContext } = require('../context-provider');

function uri(path) {
  return { scheme: 'file', fsPath: path, toString: () => `file://${path.replace(/\\/g, '/')}` };
}

function mockVscode({ activePath, activeText = '', selection = null, dirty = false }) {
  const docUri = uri(activePath);
  const document = { uri: docUri, languageId: activePath.endsWith('.js') ? 'javascript' : 'markdown', isDirty: dirty, getText: () => activeText };
  return {
    env: { sessionId: 'session-test' },
    workspace: {
    workspaceFolders: [{ uri: uri('fixtures/work/one') }, { uri: uri('fixtures/work/two') }],
      asRelativePath: () => activePath,
    },
    window: { activeTextEditor: { document, selection } },
    languages: { getDiagnostics: () => [{ severity: 0 }, { severity: 1 }, { severity: 1 }] },
    DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2, Hint: 3 },
  };
}

test('context includes multi-root metadata and diagnostics counts but never automatic selection content', () => {
  const selection = { isEmpty: false, start: { line: 1, character: 2 }, end: { line: 1, character: 8 } };
  const context = buildContext(mockVscode({ activePath: 'fixtures/work/one/sample.js', activeText: 'secret!', selection }), { instanceId: 'instance', now: () => new Date('2026-12-20T00:00:00Z') });
  assert.equal(context.schema, 'personal-os.companion-context.v1');
  assert.deepEqual(context.workspace_roots, ['fixtures/work/one', 'fixtures/work/two']);
  assert.equal(context.selection.length, 7);
  assert.equal(context.selection.content, null);
  assert.equal(/secret/.test(JSON.stringify(context)), false);
  assert.deepEqual(context.diagnostics_summary, { errors: 1, warnings: 2, infos: 0, hints: 0 });
  assert.equal(context.permissions.full_file_upload, 'denied');
  assert.equal(context.active_file_dirty, false);
});

test('no workspace and unsupported active editor produce truthful nulls', () => {
  const vscode = mockVscode({ activePath: 'fixtures/work/one/sample.js', selection: null });
  vscode.workspace.workspaceFolders = undefined;
  vscode.window.activeTextEditor = undefined;
  const context = buildContext(vscode, { instanceId: 'instance' });
  assert.deepEqual(context.workspace_roots, []);
  assert.equal(context.active_file_uri, null);
  assert.equal(context.selection, null);
  assert.equal(context.active_file_language, null);
});
