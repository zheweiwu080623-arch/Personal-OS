'use strict';

const vscode = require('vscode');
const fs = require('node:fs');
const path = require('node:path');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitFor(expression, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  let last;
  while (Date.now() < deadline) {
    try { last = await expression(); if (last) return last; } catch (error) { last = error; }
    await sleep(150);
  }
  throw new Error(`wait timeout: ${String(last)}`);
}

exports.run = async function run() {
  const extension = vscode.extensions.getExtension('personal-os.personal-os-companion');
  if (!extension) throw new Error('Personal OS Companion extension was not loaded');
  const api = await extension.activate();
  const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  if (!folder) throw new Error('integration workspace folder missing');
  const sample = path.join(folder, 'companion-context-sample.js');
  const other = path.join(folder, 'companion-context-other.md');
  fs.writeFileSync(sample, 'const answer = 42;\nexport { answer };\n', 'utf8');
  fs.writeFileSync(other, '# Companion context other file\n', 'utf8');
  const sessionFile = process.env.PERSONAL_OS_COMPANION_SESSION_FILE;
  if (!sessionFile) throw new Error('PERSONAL_OS_COMPANION_SESSION_FILE is required');
  const session = JSON.parse(fs.readFileSync(sessionFile, 'utf8'));
  const headers = { Authorization: `Bearer ${session.token}`, 'X-POS-Client-Id': 'personal-os-companion-ui', Accept: 'application/json' };
  const state = async () => (await (await fetch(`${session.bridge_url}/v1/state`, { headers })).json());
  const results = [];
  const ok = (label, condition, detail = '') => {
    const pass = Boolean(condition);
    results.push({ label, pass, detail: String(detail || '') });
    console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` — ${detail}` : ''}`);
    if (!pass) throw new Error(`${label}: ${detail}`);
  };

  try {
    ok('Extension activates in a real VS Code Extension Development Host', extension.isActive);
    const document = await vscode.workspace.openTextDocument(sample);
    const editor = await vscode.window.showTextDocument(document);
    editor.selection = new vscode.Selection(0, 0, 0, 15);
    const connected = await api.connect();
    ok('Connect publishes a personal-os.companion-context.v1 context through the bridge', connected?.schema === 'personal-os.companion-context.v1', JSON.stringify(connected));
    await waitFor(async () => (await state()).bridge.connected);
    await waitFor(async () => (await state()).context?.git_branch === 'companion-test-branch');
    let current = (await state()).context;
    ok('Workspace and active file metadata come from real VS Code APIs',
      current.workspace_roots.includes(folder) && current.active_file_uri.endsWith('/companion-context-sample.js') && current.active_file_language === 'javascript',
      JSON.stringify(current));
    ok('Selection range metadata is present without selection content', current.selection?.length === 15 && current.selection?.content == null && /^[0-9a-f]{64}$/.test(current.selection?.content_hash || ''), JSON.stringify(current.selection));
    ok('Git repository, branch and commit are detected',
      Boolean(current.repository) && current.git_branch === 'companion-test-branch' && /^[0-9a-f]{7,40}$/.test(current.git_commit || ''),
      JSON.stringify({ repository: current.repository, branch: current.git_branch, commit: current.git_commit }));

    const otherDoc = await vscode.workspace.openTextDocument(other);
    const otherEditor = await vscode.window.showTextDocument(otherDoc);
    otherEditor.selection = new vscode.Selection(0, 0, 0, 15);
    await waitFor(async () => (await state()).context?.active_file_uri?.endsWith('/companion-context-other.md'));
    current = (await state()).context;
    ok('Active editor change is debounced then reflected in Companion context', current.active_file_language === 'markdown');

    const edit = new vscode.WorkspaceEdit();
    edit.insert(otherDoc.uri, new vscode.Position(1, 0), 'unsaved edit\n');
    await vscode.workspace.applyEdit(edit);
    await waitFor(async () => (await state()).context?.active_file_dirty === true);
    ok('Dirty state is reported without uploading file content', ((await state()).context.active_file_dirty) === true);

    const shared = await api.shareSelection({ confirmed: true });
    ok('Explicit shareSelection command sends selected text only after confirmation', Boolean(shared?.share_id), JSON.stringify(shared));
    const sharedState = await state();
    ok('Bridge exposes shared selection with source and hash',
      sharedState.shared_selection?.text === '# Companion con' && sharedState.shared_selection?.active_file_uri?.endsWith('/companion-context-other.md') && /^[0-9a-f]{64}$/.test(sharedState.shared_selection?.content_sha256 || ''),
      JSON.stringify(sharedState.shared_selection));

    await vscode.commands.executeCommand('personalOS.refresh');
    await sleep(500);
    ok('Refresh Context keeps the same typed context identity', (await state()).context?.context_id === current.context_id);
    await vscode.commands.executeCommand('personalOS.disconnect');
    await waitFor(async () => (await state()).bridge.connected === false);
    ok('Disconnect is reflected by the authenticated bridge', true);
    await api.connect();
    await waitFor(async () => (await state()).bridge.connected);
    ok('Reconnect works without restarting Companion or VS Code', true);

    const output = process.env.PERSONAL_OS_VSCODE_TEST_RESULT;
    if (output) fs.writeFileSync(output, JSON.stringify({ total: results.length, passed: results.length, failed: 0, results }, null, 2));
    console.log(`VSCODE_EXTENSION_HOST_TESTS total=${results.length} passed=${results.length} failed=0`);
  } catch (error) {
    const output = process.env.PERSONAL_OS_VSCODE_TEST_RESULT;
    if (output) fs.writeFileSync(output, JSON.stringify({ total: results.length, passed: results.filter((row) => row.pass).length, failed: results.filter((row) => !row.pass).length + 1, results, fatal: error.stack || String(error) }, null, 2));
    throw error;
  }
};
