'use strict';

const vscode = require('vscode');
const { randomUUID } = require('node:crypto');
const { BridgeClient, readSession } = require('./bridge-client');
const { buildContext } = require('./context-provider');

let runtime = null;

function sessionFile() {
  return process.env.PERSONAL_OS_COMPANION_SESSION_FILE
    || vscode.workspace.getConfiguration('personalOS').get('sessionFile')
    || '';
}

async function getGitApi() {
  try {
    const extension = vscode.extensions.getExtension('vscode.git');
    if (!extension) return null;
    const exports = extension.isActive ? extension.exports : await extension.activate();
    return exports?.getAPI ? exports.getAPI(1) : null;
  } catch {
    return null;
  }
}

function disposeRuntime() {
  if (!runtime) return;
  runtime.disposed = true;
  clearTimeout(runtime.timer);
  clearInterval(runtime.controlTimer);
  for (const disposable of runtime.disposables) {
    try { disposable.dispose(); } catch { /* already disposed */ }
  }
  try { runtime.status.dispose(); } catch { /* already disposed */ }
  runtime = null;
}

async function stop({ notifyBridge = true } = {}) {
  if (!runtime) return;
  const current = runtime;
  disposeRuntime();
  if (notifyBridge) {
    try { await current.client.disconnect(); } catch { /* disconnected bridge is already closed */ }
  }
}

async function publishCurrent({ notify = false } = {}) {
  if (!runtime || runtime.disposed) return null;
  runtime.gitApi ||= await getGitApi();
  runtime.attachGitListeners?.();
  const context = buildContext(vscode, {
    instanceId: runtime.instanceId,
    contextId: runtime.contextId,
    gitApi: runtime.gitApi,
  });
  try {
    await runtime.client.publishContext(context);
    runtime.lastContext = context;
    runtime.lastPublishAt = Date.now();
    runtime.status.text = '$(radio-tower) Personal OS: Connected';
    runtime.status.tooltip = `Local Companion context published · ${context.active_file_uri || 'no active file'}`;
    if (notify) vscode.window.showInformationMessage('Personal OS context refreshed.');
    return context;
  } catch (error) {
    runtime.status.text = '$(debug-disconnect) Personal OS: Bridge unavailable';
    runtime.status.tooltip = `Use Personal OS: Connect Companion after the local bridge restarts. ${error.message}`;
    if (notify) vscode.window.showWarningMessage(`Personal OS bridge is unavailable: ${error.message}`);
    return null;
  }
}

function schedulePublish(delay = 550) {
  if (!runtime || runtime.disposed) return;
  clearTimeout(runtime.timer);
  runtime.timer = setTimeout(() => { void publishCurrent(); }, delay);
}

async function connect() {
  await stop({ notifyBridge: true });
  let session;
  try { session = readSession(sessionFile()); }
  catch (error) {
    vscode.window.showErrorMessage(`Personal OS Companion cannot connect: ${error.message}`);
    return null;
  }
  const gitApi = await getGitApi();
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 35);
  status.command = 'personalOS.refresh';
  status.show();
  const current = {
    client: new BridgeClient(session),
    gitApi,
    instanceId: randomUUID(),
    contextId: `ctx_${randomUUID()}`,
    status,
    disposables: [],
    timer: null,
    controlTimer: null,
    lastPublishAt: 0,
    lastRefreshSequence: 0,
    disposed: false,
    attachGitListeners: null,
    lastContext: null,
  };
  runtime = current;
  const debounced = () => schedulePublish();
  current.disposables.push(vscode.window.onDidChangeActiveTextEditor(debounced));
  current.disposables.push(vscode.window.onDidChangeTextEditorSelection(debounced));
  current.disposables.push(vscode.workspace.onDidChangeTextDocument((event) => { if (event.document === vscode.window.activeTextEditor?.document) debounced(); }));
  current.disposables.push(vscode.workspace.onDidChangeWorkspaceFolders(debounced));
  current.disposables.push(vscode.languages.onDidChangeDiagnostics(debounced));
  current.disposables.push(vscode.workspace.onDidOpenTextDocument(() => {
    const document = vscode.window.activeTextEditor?.document;
    if (document) current.disposables.push(document.onDidChangeDirty?.(debounced) || { dispose() {} });
  }));
  current.attachGitListeners = () => {
    current.gitListenersDisposed?.();
    const listeners = (current.gitApi?.repositories || []).map((repository) => repository.state.onDidChange(debounced));
    if (!current.gitGlobalListenersAttached && current.gitApi?.onDidOpenRepository) {
      current.gitGlobalListenersAttached = true;
      current.disposables.push(current.gitApi.onDidOpenRepository(() => {
        current.attachGitListeners();
        schedulePublish(150);
      }));
      if (current.gitApi.onDidCloseRepository) current.disposables.push(current.gitApi.onDidCloseRepository(debounced));
    }
    current.gitListenersDisposed = () => { for (const listener of listeners) { try { listener.dispose(); } catch {} } };
  };
  current.attachGitListeners();
  current.controlTimer = setInterval(async () => {
    if (!runtime || runtime.disposed) return;
    try {
      const control = await runtime.client.control();
      if (control.refresh_sequence > runtime.lastRefreshSequence) {
        runtime.lastRefreshSequence = control.refresh_sequence;
        await publishCurrent();
      }
      if (Date.now() - (runtime.lastPublishAt || 0) > 10000) await publishCurrent();
    } catch {
      runtime.status.text = '$(debug-disconnect) Personal OS: Bridge unavailable';
    }
  }, 1500);
  const context = await publishCurrent();
  if (context) vscode.window.showInformationMessage('Personal OS Companion connected through the authenticated loopback bridge.');
  return context;
}

async function refresh() {
  if (!runtime) {
    vscode.window.showWarningMessage('Personal OS Companion is not connected. Run “Personal OS: Connect Companion”.');
    return null;
  }
  return publishCurrent({ notify: true });
}

async function shareSelection(options = {}) {
  if (!runtime || !vscode.window.activeTextEditor || vscode.window.activeTextEditor.selection.isEmpty) {
    vscode.window.showWarningMessage('Select text in an active VS Code editor first.');
    return null;
  }
  const editor = vscode.window.activeTextEditor;
  const range = editor.selection;
  const text = editor.document.getText(range);
  const confirmation = options?.confirmed === true
    ? 'Share'
    : await vscode.window.showWarningMessage(
      `Share ${text.length} characters from the active selection with the local Personal OS Companion? Full file, terminal output, environment variables and credentials are never included.`,
      { modal: true },
      'Share',
    );
  if (confirmation !== 'Share') return null;
  await publishCurrent();
  try {
    const result = await runtime.client.shareSelection({
      schema: 'personal-os.companion-selection-share.v1',
      context_id: runtime.contextId,
      permission_scope: 'explicit_user_action',
      confirmed: true,
      text,
      active_file_uri: editor.document.uri.toString(),
      range: { start: [range.start.line, range.start.character], end: [range.end.line, range.end.character] },
    });
    vscode.window.showInformationMessage(`Selection shared with the local Companion (${result.share_id}).`);
    return result;
  } catch (error) {
    vscode.window.showErrorMessage(`Selection was not shared: ${error.message}`);
    return null;
  }
}

async function activate(context) {
  context.subscriptions.push(
    vscode.commands.registerCommand('personalOS.connect', connect),
    vscode.commands.registerCommand('personalOS.disconnect', async () => { await stop({ notifyBridge: true }); vscode.window.showInformationMessage('Personal OS Companion disconnected.'); }),
    vscode.commands.registerCommand('personalOS.refresh', refresh),
    vscode.commands.registerCommand('personalOS.shareSelection', shareSelection),
  );
  if (process.env.PERSONAL_OS_R3_E2E_AUTORUN === '1') {
    setImmediate(async () => {
      try {
        await require('./test/integration').run();
      } catch (error) {
        try { console.error('Personal OS R3 extension integration failed', error); } catch { /* ignore */ }
      } finally {
        try { await vscode.commands.executeCommand('workbench.action.quit'); } catch { /* host will close */ }
      }
    });
  } else if (process.env.PERSONAL_OS_R3_E2E_AUTOCONNECT === '1') {
    setImmediate(async () => {
      try {
        if (process.env.PERSONAL_OS_R3_E2E_SAMPLE_FILE) {
          const document = await vscode.workspace.openTextDocument(process.env.PERSONAL_OS_R3_E2E_SAMPLE_FILE);
          const editor = await vscode.window.showTextDocument(document);
          editor.selection = new vscode.Selection(0, 0, 0, Math.min(15, document.lineAt(0).text.length));
        }
      } catch { /* sample preview hook only */ }
      await connect();
    });
  }
  return { connect, refresh, shareSelection, getState: () => runtime ? { connected: true, contextId: runtime.contextId, lastContext: runtime.lastContext } : { connected: false } };
}

async function deactivate() {
  await stop({ notifyBridge: true });
}

module.exports = { activate, deactivate };
