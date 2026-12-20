(function initContextProvider(root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PersonalOSWordContext = factory();
}(typeof globalThis !== 'undefined' ? globalThis : this, function contextProviderFactory() {
  'use strict';

  const COMMON_SCHEMA = 'personal-os.application-context.v2';
  const TYPED_SCHEMA = 'personal-os.document-context.v1';

  function randomId(prefix) {
    if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') return `${prefix}_${globalThis.crypto.randomUUID()}`;
    return `${prefix}_${Date.now()}_${Math.random().toString(16).slice(2)}`;
  }

  async function sha256Hex(text, digest) {
    if (typeof digest === 'function') return digest(text);
    if (!globalThis.crypto || !globalThis.crypto.subtle) throw new Error('SHA-256 is unavailable');
    const bytes = new TextEncoder().encode(text);
    const value = await globalThis.crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(value), (part) => part.toString(16).padStart(2, '0')).join('');
  }

  function sourceFromUrl(url) {
    const value = String(url || '');
    if (/^https?:\/\//i.test(value)) return 'cloud_or_web';
    if (/^file:\/\//i.test(value)) return 'local_file';
    if (/^https?:\/\/.+sharepoint|^https?:\/\/.+onedrive/i.test(value)) return 'cloud';
    return value ? 'host_reported_other' : 'unknown';
  }

  function documentNameFrom(url, title) {
    try {
      const parsed = new URL(url);
      const part = decodeURIComponent(parsed.pathname.split('/').filter(Boolean).pop() || '');
      if (part) return part;
    } catch { /* title fallback */ }
    return title || 'Untitled Word document';
  }

  function basePermissions() {
    return {
      document_metadata: 'allowed',
      selection_length_and_hash: 'allowed_local_only',
      selection_content: 'explicit_user_action_only',
      full_document_content: 'denied',
      document_write: 'denied',
      credentials: 'denied',
    };
  }

  function defaultCapabilities() {
    return {
      read: ['document_identity', 'document_name', 'selection_length', 'selection_text_hash'],
      event_subscriptions: ['document_selection_changed', 'manual_refresh_fallback'],
      explicit_user_action: ['selection_text', 'shareSelection'],
      write: 'unsupported',
      proposeEdit: 'unsupported',
      applyApprovedEdit: 'unsupported',
      revision_model: 'Office.js document state if available plus observation timestamp; no inferred content revision',
      conflict_handling: 'Word remains authoritative; bridge is observation-only',
      freshness: 'Office.js event publication plus heartbeat; configured bridge stale timeout',
      permission_scopes: ['document_metadata', 'selection_range_length_hash', 'selection_content:explicit_only', 'full_document:denied', 'write:denied'],
      unavailable_reason: 'Per-member Office.js availability is filled by the capability report after Word.run succeeds',
    };
  }

  async function optionalObservation(attempt) {
    try { return { supported: true, value: await attempt() }; }
    catch (error) { return { supported: false, value: null, reason: String(error && error.message || error || 'unsupported') }; }
  }

  /**
   * Read only the active selection and optional supported document properties.
   * The selection text is hashed locally then discarded; it is never inserted
   * into the returned context or transmitted by publishContext().
   */
  async function buildContext(word, {
    instanceId = '',
    contextId = '',
    now = () => new Date(),
    freshness = 'live',
    digest = null,
  } = {}) {
    if (!word || typeof word.run !== 'function') throw new TypeError('Office.js Word global is required');
    const report = {};
    const observation = await word.run(async (context) => {
      const document = context.document;
      const selection = document.getSelection();
      selection.load('text');
      await context.sync();
      const text = String(selection.text || '');
      const selectedHash = text ? await sha256Hex(text, digest) : null;

      const fileProperties = await optionalObservation(async () => {
        if (typeof document.getFileProperties !== 'function') throw new Error('Document.getFileProperties is not available in this Word host');
        const properties = document.getFileProperties();
        properties.load('title,author,lastSaveTime,revisionNumber');
        await context.sync();
        return {
          title: properties.title || null,
          author: properties.author || null,
          last_save_time: properties.lastSaveTime ? new Date(properties.lastSaveTime).toISOString() : null,
          revision_number: properties.revisionNumber || null,
        };
      });
      report.file_properties = fileProperties.supported;

      const urlObservation = await optionalObservation(async () => {
        document.load('url');
        await context.sync();
        return document.url || null;
      });
      report.url = urlObservation.supported;

      const savedObservation = await optionalObservation(async () => {
        document.load('saved');
        await context.sync();
        return Boolean(document.saved);
      });
      report.saved = savedObservation.supported;

      const modeObservation = await optionalObservation(async () => {
        document.load('mode');
        await context.sync();
        return document.mode ? String(document.mode).toLowerCase() : null;
      });
      report.mode = modeObservation.supported;

      const paragraphObservation = await optionalObservation(async () => {
        const paragraphs = selection.paragraphs;
        paragraphs.load('items');
        await context.sync();
        return { selection_paragraph_count: paragraphs.items.length };
      });
      report.paragraph_collection = paragraphObservation.supported;

      return {
        selectedHash,
        selectionLength: text.length,
        title: fileProperties.value && fileProperties.value.title || null,
        author: fileProperties.value && fileProperties.value.author || null,
        lastSaveTime: fileProperties.value && fileProperties.value.last_save_time || null,
        revisionNumber: fileProperties.value && fileProperties.value.revision_number || null,
        url: urlObservation.value,
        saved: savedObservation.value,
        mode: modeObservation.value,
        paragraphCount: paragraphObservation.value && paragraphObservation.value.selection_paragraph_count || null,
      };
    });

    const observedAt = now().toISOString();
    const documentName = documentNameFrom(observation.url, observation.title);
    const documentIdentity = observation.url || (observation.title ? `word-title:${observation.title}` : `word-session:${instanceId}`);
    const capabilities = {
      ...defaultCapabilities(),
      read_support: {
        file_properties: report.file_properties,
        document_url: report.url,
        saved_state: report.saved,
        document_mode: report.mode,
        paragraph_collection: report.paragraph_collection,
        heading_outline: false,
      },
      unavailable_reason: 'Heading outline is not collected automatically. Optional members marked false were rejected by this Word host.',
    };

    return {
      schema: COMMON_SCHEMA,
      schema_version: '2.0',
      context_id: contextId || randomId('ctx'),
      application_id: 'microsoft-word',
      application_instance_id: instanceId || randomId('word'),
      typed_context_schema: TYPED_SCHEMA,
      process_identity: { product: 'Microsoft Word', executable: 'WINWORD.EXE', pid: null, instance_id: instanceId || null },
      document_or_project_identity: {
        kind: 'word_document',
        identity: documentIdentity,
        name: documentName,
        uri: observation.url || null,
        source: sourceFromUrl(observation.url),
        title: observation.title || null,
        author: observation.author || null,
        revision_number: observation.revisionNumber || null,
        last_save_time: observation.lastSaveTime || null,
      },
      active_resource: {
        kind: 'word_selection',
        document_identity: documentIdentity,
        name: documentName,
      },
      selection_metadata: {
        length: observation.selectionLength,
        content_sha256: observation.selectedHash,
        has_selection: observation.selectionLength > 0,
        paragraph_count: observation.paragraphCount,
      },
      observed_at: observedAt,
      freshness,
      permissions: basePermissions(),
      provenance: [
        'Word.run + context.document.getSelection().text (hashed locally; discarded)',
        'optional Document/FileProperties observations guarded by member probes',
      ],
      linked_project_ref: null,
      linked_task_ref: null,
      capabilities,
      typed_context: {
        document_name: documentName,
        document_uri: observation.url || null,
        document_identity: documentIdentity,
        file_cloud_source: sourceFromUrl(observation.url),
        document_mode: report.mode ? observation.mode : 'UNKNOWN_UNSUPPORTED',
        modified_state: report.saved ? !observation.saved : 'UNKNOWN_UNSUPPORTED',
        saved: report.saved ? observation.saved : null,
        selection: {
          length: observation.selectionLength,
          content_sha256: observation.selectedHash,
          paragraph_count: observation.paragraphCount,
        },
        paragraph_context: {
          selection_paragraph_count: observation.paragraphCount,
          heading: 'UNKNOWN_UNSUPPORTED',
        },
        heading_outline: { supported: false, items: [] },
        document_freshness: { observed_at: observedAt, state: freshness },
        read_support: capabilities.read_support,
      },
    };
  }

  /**
   * Explicit on-demand structure probe. It reads style names only and caps the
   * result. It is intentionally not called by automatic context publication.
   */
  async function probeHeadingOutline(word, { limit = 80 } = {}) {
    if (!word || typeof word.run !== 'function') return { supported: false, reason: 'Office.js unavailable', items: [] };
    try {
      return await word.run(async (context) => {
        const paragraphs = context.document.body.paragraphs;
        paragraphs.load('items/style');
        await context.sync();
        const items = [];
        for (const paragraph of paragraphs.items.slice(0, Math.max(0, limit))) {
          const style = String(paragraph.style || '');
          if (/^heading\s+\d+/i.test(style) || /^标题\s*\d+/.test(style)) items.push({ style });
        }
        return { supported: true, items, truncated: paragraphs.items.length > limit };
      });
    } catch (error) {
      return { supported: false, reason: String(error && error.message || error), items: [] };
    }
  }

  function selectionSharePayload(context, text, {
    confirmed = false,
    digest = null,
  } = {}) {
    if (!context || context.application_id !== 'microsoft-word') throw new Error('Word context is required');
    if (confirmed !== true) throw new Error('explicit confirmation is required');
    if (typeof text !== 'string' || !text.length) throw new Error('non-empty selection text is required');
    return {
      schema: 'personal-os.companion-selection-share.v1',
      context_id: context.context_id,
      permission_scope: 'explicit_user_action',
      confirmed: true,
      text,
      active_resource: context.active_resource,
      document_uri: context.typed_context && context.typed_context.document_uri || null,
      range: context.selection_metadata || null,
      content_sha256: digest || null,
    };
  }

  return {
    COMMON_SCHEMA,
    TYPED_SCHEMA,
    buildContext,
    probeHeadingOutline,
    selectionSharePayload,
    documentNameFrom,
    sourceFromUrl,
    sha256Hex,
  };
}));
