'use strict';

const { createHash, randomUUID } = require('node:crypto');
const { pathToFileURL } = require('node:url');

function fileFsPath(uri, vscode) {
  try {
    if (!uri || uri.scheme !== 'file') return null;
    return vscode.workspace.asRelativePath(uri, false);
  } catch {
    return null;
  }
}

function selectRepository(vscode, api, activeUri) {
  const repositories = Array.isArray(api?.repositories) ? api.repositories : [];
  if (!repositories.length) return null;
  const activePath = activeUri?.fsPath?.toLowerCase() || '';
  return repositories.find((repo) => repo.rootUri?.fsPath && activePath.startsWith(repo.rootUri.fsPath.toLowerCase()))
    || repositories.find((repo) => (repo.ui?.selected || false))
    || repositories[0];
}

function buildContext(vscode, { instanceId, contextId, gitApi = null, now = () => new Date(), freshness = 'live' } = {}) {
  const editor = vscode.window.activeTextEditor || null;
  const document = editor?.document || null;
  const activeUri = document?.uri?.scheme === 'file' ? document.uri : null;
  const repository = selectRepository(vscode, gitApi, activeUri);
  const head = repository?.state?.HEAD || null;
  const selection = editor?.selection || null;
  const selectedText = selection && !selection.isEmpty ? document.getText(selection) : '';
  const diagnostics = activeUri ? vscode.languages.getDiagnostics(activeUri) : [];
  const counts = { errors: 0, warnings: 0, infos: 0, hints: 0 };
  for (const diagnostic of diagnostics) {
    if (diagnostic.severity === vscode.DiagnosticSeverity.Error) counts.errors += 1;
    else if (diagnostic.severity === vscode.DiagnosticSeverity.Warning) counts.warnings += 1;
    else if (diagnostic.severity === vscode.DiagnosticSeverity.Information) counts.infos += 1;
    else counts.hints += 1;
  }
  const observedAt = now().toISOString();
  return {
    schema: 'personal-os.companion-context.v1',
    context_id: contextId || `ctx_${randomUUID()}`,
    schema_version: '1.0',
    application_id: 'vscode',
    application_instance_id: instanceId || vscode.env?.sessionId || randomUUID(),
    workspace_roots: (vscode.workspace.workspaceFolders || []).map((folder) => folder.uri.fsPath),
    repository: repository?.rootUri?.fsPath || null,
    git_branch: head ? (head.name || (head.commit ? 'detached' : null)) : null,
    git_commit: head?.commit || null,
    active_file_uri: activeUri ? activeUri.toString() : null,
    active_file_language: activeUri ? document.languageId || null : null,
    active_file_dirty: activeUri ? Boolean(document.isDirty) : null,
    selection: selection && !selection.isEmpty ? {
      start: [selection.start.line, selection.start.character],
      end: [selection.end.line, selection.end.character],
      length: selectedText.length,
      content: null,
      content_hash: selectedText ? createHash('sha256').update(selectedText, 'utf8').digest('hex') : null,
    } : selection ? {
      start: [selection.start.line, selection.start.character],
      end: [selection.end.line, selection.end.character],
      length: 0,
      content: null,
      content_hash: null,
    } : null,
    diagnostics_summary: counts,
    linked_project_ref: null,
    linked_task_ref: null,
    observed_at: observedAt,
    freshness,
    permissions: {
      workspace_metadata: 'allowed',
      selection_range: 'allowed',
      selection_content: 'explicit_user_action_only',
      full_file_upload: 'denied',
      terminal_output: 'denied',
      environment_variables: 'denied',
      credentials: 'denied',
    },
    provenance: [
      'vscode.workspace.workspaceFolders',
      'vscode.git API repository state',
      'vscode.window.activeTextEditor.document metadata',
      'vscode.languages.getDiagnostics counts only',
    ],
  };
}

function previewUris(vscode, folderPath) {
  const base = pathToFileURL(folderPath);
  return {
    sample: `${base.href.replace(/\/$/, '')}/companion-context-sample.js`,
    other: `${base.href.replace(/\/$/, '')}/companion-context-other.md`,
  };
}

module.exports = { buildContext, previewUris, fileFsPath };
