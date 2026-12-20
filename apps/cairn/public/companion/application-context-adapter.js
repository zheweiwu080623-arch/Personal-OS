/**
 * R3.1 application-context boundary.
 *
 * The native Companion UI consumes one normalized contract, while each
 * professional application keeps its own typed context and capability
 * declaration. No adapter can write to an external application.
 */

export const APPLICATION_NAMES = Object.freeze({
  vscode: 'VS Code',
  'microsoft-word': 'Microsoft Word',
  'adobe-premiere-pro': 'Adobe Premiere Pro',
});

export const APPLICATION_PROCESSES = Object.freeze({
  vscode: ['code.exe'],
  'microsoft-word': ['winword.exe'],
  'adobe-premiere-pro': ['adobe premiere pro.exe'],
});

export const CONTEXT_SCHEMAS = Object.freeze({
  vscode: 'personal-os.code-context.v1',
  'microsoft-word': 'personal-os.document-context.v1',
  'adobe-premiere-pro': 'personal-os.video-context.v1',
});

function cap({ read, events = [], explicit = [], write = 'unsupported', propose = 'unsupported', apply = 'unsupported', revision, conflict, freshness, permissions, reason = null }) {
  return Object.freeze({
    read: Object.freeze(read),
    event_subscriptions: Object.freeze(events),
    explicit_user_action: Object.freeze(explicit),
    write,
    proposeEdit: propose,
    applyApprovedEdit: apply,
    revision_model: revision,
    conflict_handling: conflict,
    freshness,
    permission_scopes: Object.freeze(permissions),
    unavailable_reason: reason,
  });
}

export const CAPABILITY_DECLARATIONS = Object.freeze({
  vscode: cap({
    read: ['workspace_roots', 'repository', 'git_branch', 'git_commit', 'active_file', 'language', 'dirty_state', 'diagnostics_counts', 'selection_metadata'],
    events: ['active_editor', 'selection', 'document_change', 'workspace_folders', 'diagnostics', 'git_state'],
    explicit: ['selection_text', 'copy_context_summary'],
    revision: 'document dirty flag, content hash for explicit selection, git commit observation',
    conflict: 'VS Code remains authoritative; Companion is read-only',
    freshness: 'extension heartbeat and publish timestamp; bridge stale timeout',
    permissions: ['workspace_metadata', 'selection_range', 'selection_content:explicit_only', 'full_file:denied', 'terminal:denied', 'credentials:denied'],
    reason: 'R3.1 is observation-only; edit proposal and application remain unauthorized',
  }),
  'microsoft-word': cap({
    read: ['document_identity', 'document_name', 'document_uri', 'file_cloud_source', 'document_mode', 'modified_state', 'selection_metadata', 'paragraph_context', 'heading_outline'],
    events: ['document_selection_changed', 'paragraph_changed', 'content_control_changed', 'document_mode_changed_if_supported', 'manual_refresh_fallback'],
    explicit: ['selection_text', 'copy_context_summary'],
    revision: 'Office.js document/saved state plus observation timestamp; no document content revision is inferred',
    conflict: 'Word remains authoritative; Companion never writes document content',
    freshness: 'Office.js event publication plus a ten-second heartbeat; bridge stale timeout',
    permissions: ['document_metadata', 'selection_range', 'selection_content:explicit_only', 'full_document:denied', 'write:denied', 'credentials:denied'],
    reason: 'R3.1 package is read-only; real Office.js API availability is reported by the host and remains unverified until Word sideload acceptance',
  }),
  'adobe-premiere-pro': cap({
    read: ['active_project', 'project_path_identity', 'active_sequence', 'sequence_settings', 'resolution', 'timebase_frame_rate', 'player_position', 'in_out_points', 'track_counts', 'selected_clip_metadata'],
    events: ['manual_refresh', 'host_capability_probe', 'successful_context_publication'],
    explicit: ['timeline_context', 'copy_context_summary'],
    revision: 'Premiere project/sequence objects remain authoritative; observation timestamp is the only revision signal',
    conflict: 'Premiere remains the only editing authority; no project save or timeline mutation is authorized',
    freshness: 'UXP publication plus a ten-second heartbeat; bridge stale timeout',
    permissions: ['project_metadata', 'sequence_metadata', 'selected_clip_metadata:explicit_share_or_bounded_context', 'media_file:denied', 'timeline_write:denied', 'project_save:denied', 'credentials:denied'],
    reason: 'R3.1 package is observation-only; API members are probed before use and real UXP host testing is required',
  }),
});

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function legacySelectionToMetadata(selection) {
  if (!selection || typeof selection !== 'object') return null;
  return {
    start: selection.start || null,
    end: selection.end || null,
    length: Number.isFinite(selection.length) ? selection.length : null,
    content_sha256: selection.content_hash || selection.content_sha256 || null,
  };
}

/** Convert the retained R3 VS Code v1 payload into the v2 observation view. */
export function normalizeContext(raw) {
  if (!raw || typeof raw !== 'object') return null;
  if (raw.schema === 'personal-os.application-context.v2') return raw;
  if (raw.schema !== 'personal-os.companion-context.v1') return raw;
  const selection = legacySelectionToMetadata(raw.selection);
  return {
    schema: 'personal-os.application-context.v2',
    schema_version: '2.0',
    context_id: raw.context_id,
    application_id: 'vscode',
    application_instance_id: raw.application_instance_id,
    typed_context_schema: CONTEXT_SCHEMAS.vscode,
    process_identity: { product: 'Visual Studio Code', executable: 'Code.exe', pid: null, instance_id: raw.application_instance_id },
    document_or_project_identity: {
      kind: 'workspace',
      workspace_roots: asArray(raw.workspace_roots),
      repository: raw.repository || null,
    },
    active_resource: raw.active_file_uri ? {
      uri: raw.active_file_uri,
      language: raw.active_file_language || null,
      dirty: raw.active_file_dirty,
      kind: 'file',
    } : null,
    selection_metadata: selection,
    observed_at: raw.observed_at,
    freshness: raw.freshness || 'unknown',
    permissions: raw.permissions || {},
    provenance: asArray(raw.provenance),
    linked_project_ref: raw.linked_project_ref || null,
    linked_task_ref: raw.linked_task_ref || null,
    capabilities: CAPABILITY_DECLARATIONS.vscode,
    typed_context: {
      workspace_roots: asArray(raw.workspace_roots),
      repository: raw.repository || null,
      git_branch: raw.git_branch || null,
      git_commit: raw.git_commit || null,
      active_file_uri: raw.active_file_uri || null,
      active_file_language: raw.active_file_language || null,
      active_file_dirty: raw.active_file_dirty ?? null,
      selection,
      diagnostics_summary: raw.diagnostics_summary || null,
    },
    compatibility: { source_schema: raw.schema, normalized_by: 'VSCodeContextAdapter' },
  };
}

export class ApplicationContextAdapter {
  constructor(identity, capabilities) {
    if (new.target === ApplicationContextAdapter) throw new TypeError('ApplicationContextAdapter is abstract');
    this.identity = Object.freeze({ ...identity });
    this._capabilities = Object.freeze({ ...capabilities });
  }
  async connect() { throw new Error('connect() must be implemented by an application adapter'); }
  async disconnect() { throw new Error('disconnect() must be implemented'); }
  async health() { throw new Error('health() must be implemented'); }
  async getContext() { throw new Error('getContext() must be implemented'); }
  subscribeContextChanges() { throw new Error('subscribeContextChanges() must be implemented'); }
  async shareSelection() { throw new Error('shareSelection() must be implemented'); }
  async openResource() { throw new Error('openResource() must be implemented'); }
  async revealLocation() { throw new Error('revealLocation() must be implemented'); }
  async capabilities() { return this._capabilities; }
  dispose() { this._disposed = true; }
  async proposeEdit() { return { supported: false, reason: 'not_authorized_in_r3_1' }; }
  async applyApprovedEdit() { return { supported: false, reason: 'not_authorized_in_r3_1' }; }
}

class ReadOnlyCompanionAdapter extends ApplicationContextAdapter {
  constructor(applicationId, readState, { normalize = false } = {}) {
    super(
      { adapter_id: `personal-os-${applicationId}-context-adapter`, application_id: applicationId, schema_version: '2.0', common_contract: 'personal-os.application-context.v2', typed_contract: CONTEXT_SCHEMAS[applicationId] },
      CAPABILITY_DECLARATIONS[applicationId],
    );
    this.applicationId = applicationId;
    this.readState = readState;
    this.normalize = normalize;
  }
  async connect() { return this.health(); }
  async disconnect() { return { supported: false, reason: 'disconnect is owned by the application-specific adapter package' }; }
  async health() {
    const state = this.readState() || {};
    return {
      connected: Boolean(state.bridge?.connected && state.active_application === this.applicationId),
      stale: Boolean(state.bridge?.stale),
      age_ms: state.bridge?.age_ms ?? null,
      adapter: state.adapters?.[this.applicationId] || null,
    };
  }
  async getContext() {
    const state = this.readState() || {};
    if (state.active_application !== this.applicationId) return null;
    const raw = state.context || null;
    return this.normalize ? normalizeContext(raw) : raw;
  }
  subscribeContextChanges(listener) {
    let last = '';
    const timer = setInterval(async () => {
      const context = await this.getContext();
      const key = context ? `${context.context_id}:${context.observed_at}` : '';
      if (key !== last) { last = key; listener(context); }
    }, 500);
    return () => clearInterval(timer);
  }
  async shareSelection() {
    return { supported: false, reason: 'selection sharing is an explicit command inside the trusted application adapter' };
  }
  async openResource(uri) { return { supported: true, uri }; }
  async revealLocation(uri, location) { return { supported: true, uri, location }; }
}

export class VSCodeContextAdapter extends ReadOnlyCompanionAdapter {
  constructor(readState) { super('vscode', readState, { normalize: true }); }
}

export class DocumentContextAdapter extends ReadOnlyCompanionAdapter {
  constructor(readState) { super('microsoft-word', readState); }
}

export class VideoContextAdapter extends ReadOnlyCompanionAdapter {
  constructor(readState) { super('adobe-premiere-pro', readState); }
  async shareTimelineContext() {
    return { supported: false, reason: 'timeline sharing is an explicit command inside the Premiere UXP adapter' };
  }
}

export function adapterFor(applicationId, readState) {
  if (applicationId === 'vscode') return new VSCodeContextAdapter(readState);
  if (applicationId === 'microsoft-word') return new DocumentContextAdapter(readState);
  if (applicationId === 'adobe-premiere-pro') return new VideoContextAdapter(readState);
  return null;
}

export function freshnessFor(context, bridge = {}, nowMs = Date.now()) {
  if (!context) return { state: 'disconnected', age_ms: null, label: 'DISCONNECTED' };
  if (!bridge.connected) return { state: 'stale', age_ms: bridge.age_ms ?? null, label: 'STALE' };
  const parsed = Date.parse(context.observed_at);
  const age = Number.isFinite(parsed) ? Math.max(0, nowMs - parsed) : bridge.age_ms;
  return { state: 'live', age_ms: age ?? null, label: 'LIVE' };
}
