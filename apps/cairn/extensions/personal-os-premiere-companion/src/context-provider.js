'use strict';

const COMMON_SCHEMA = 'personal-os.application-context.v2';
const TYPED_SCHEMA = 'personal-os.video-context.v1';

function id(prefix) {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') return `${prefix}_${globalThis.crypto.randomUUID()}`;
  return `${prefix}_${Date.now()}_${Math.random().toString(16).slice(2)}`;
}

function safeJson(value) {
  try {
    return JSON.parse(JSON.stringify(value, (_key, item) => {
      if (typeof item === 'bigint') return item.toString();
      if (typeof item === 'function') return undefined;
      return item;
    }));
  } catch {
    return null;
  }
}

function tickValue(value) {
  if (value === null || value === undefined) return null;
  if (typeof value === 'number' || typeof value === 'string') return value;
  if (typeof value === 'bigint') return value.toString();
  const record = safeJson(value);
  if (!record || typeof record !== 'object') return null;
  const picked = {};
  for (const key of ['ticks', 'value', 'seconds', 'framerate', 'frameRate', 'timecode']) {
    if (record[key] !== undefined) picked[key] = record[key];
  }
  return Object.keys(picked).length ? picked : null;
}

async function attempt(probe, missingReason) {
  try {
    return { supported: true, value: await probe() };
  } catch (error) {
    return { supported: false, value: null, reason: String(error && error.message || error || missingReason) };
  }
}

function methodNames(object) {
  if (!object) return [];
  const names = new Set();
  let cursor = object;
  while (cursor && cursor !== Object.prototype) {
    for (const name of Object.getOwnPropertyNames(cursor)) if (typeof object[name] === 'function') names.add(name);
    cursor = Object.getPrototypeOf(cursor);
  }
  return [...names].sort();
}

async function callFirst(object, names) {
  if (!object) throw new Error('host object unavailable');
  for (const name of names) {
    if (typeof object[name] === 'function') return await object[name]();
  }
  throw new Error(`unsupported API member: ${names.join(' / ')}`);
}

async function propertyOrCall(object, properties, methods) {
  if (!object) throw new Error('host object unavailable');
  for (const key of properties) if (object[key] !== undefined && typeof object[key] !== 'function') return object[key];
  for (const method of methods) if (typeof object[method] === 'function') return await object[method]();
  throw new Error(`unsupported API member: ${[...properties, ...methods].join(' / ')}`);
}

async function activeProjectFrom(ppro) {
  if (ppro && ppro.Project && typeof ppro.Project.getActiveProject === 'function') return await ppro.Project.getActiveProject();
  if (ppro && ppro.app && ppro.app.project && typeof ppro.app.project.getActiveProject === 'function') return await ppro.app.project.getActiveProject();
  throw new Error('unsupported API member: app.Project.getActiveProject');
}

async function describeClip(item, index) {
  const probe = {};
  const value = async (name, callback) => {
    const result = await attempt(callback, name);
    probe[name] = result.supported;
    return result.value;
  };
  const name = await value('name', () => propertyOrCall(item, ['name'], ['getName']));
  const explicitId = await value('id', () => propertyOrCall(item, ['id', 'uid'], []));
  const start = await value('start', () => callFirst(item, ['getStartTime']));
  const end = await value('end', () => callFirst(item, ['getEndTime']));
  const duration = await value('duration', () => callFirst(item, ['getDuration']));
  const inPoint = await value('in_point', () => callFirst(item, ['getInPoint']));
  const outPoint = await value('out_point', () => callFirst(item, ['getOutPoint']));
  const mediaType = await value('media_type', () => propertyOrCall(item, ['mediaType', 'type'], ['getMediaType']));
  return {
    ordinal: index,
    clip_id: explicitId === null || explicitId === undefined ? null : String(explicitId),
    name: name === null || name === undefined ? null : String(name),
    media_type: mediaType === null || mediaType === undefined ? null : String(mediaType),
    start_time: tickValue(start),
    end_time: tickValue(end),
    duration: tickValue(duration),
    in_point: tickValue(inPoint),
    out_point: tickValue(outPoint),
    api_probe: probe,
  };
}

function defaultCapabilities() {
  return {
    read: ['active_project', 'project_identity', 'active_sequence', 'sequence_name', 'sequence_settings', 'player_position', 'in_out_points', 'video_track_count', 'audio_track_count', 'selected_clip_metadata'],
    event_subscriptions: ['manual_refresh', 'heartbeat_publication'],
    explicit_user_action: ['timeline_context', 'shareTimelineContext'],
    write: 'unsupported',
    proposeEdit: 'unsupported',
    applyApprovedEdit: 'unsupported',
    revision_model: 'Premiere project and sequence remain authoritative; observation timestamp only',
    conflict_handling: 'Premiere remains the only editing environment; no timeline mutation is authorized',
    freshness: 'UXP heartbeat plus observation timestamp; bridge stale timeout',
    permission_scopes: ['project_metadata', 'sequence_metadata', 'selected_clip_metadata', 'media_file:denied', 'timeline_write:denied', 'project_save:denied'],
    unavailable_reason: 'Every Premiere API member is runtime-probed; unsupported members remain null and are named in api_probe',
  };
}

/**
 * Runtime-probes official Premiere UXP objects. It never calls save, export,
 * playback, mutation, effect, track insertion or sequence-setting methods.
 */
async function buildContext(ppro, {
  instanceId = '',
  contextId = '',
  now = () => new Date(),
  freshness = 'live',
  maxClips = 64,
} = {}) {
  const apiProbe = {};
  const observed = await attempt(async () => {
    const project = await activeProjectFrom(ppro);
    apiProbe.get_active_project = true;
    let sequence = null;
    const sequenceProbe = await attempt(() => propertyOrCall(project, [], ['getActiveSequence']), 'getActiveSequence unavailable');
    apiProbe.get_active_sequence = sequenceProbe.supported;
    sequence = sequenceProbe.value;
    if (!project) throw new Error('Premiere did not return an active project');

    const projectIdentity = await attempt(async () => ({
      name: await propertyOrCall(project, ['name'], ['getName']),
      path: await propertyOrCall(project, ['path'], ['getPath']),
    }));
    apiProbe.project_identity = projectIdentity.supported;
    const dirty = await attempt(() => propertyOrCall(project, ['isDirty', 'dirty'], ['isDirty']));
    apiProbe.project_dirty = dirty.supported;
    if (!sequence) return { project, sequence: null, projectIdentity, projectDirty: dirty, sequenceData: null };

    const settingProbe = await attempt(() => callFirst(sequence, ['getSettings']));
    apiProbe.sequence_settings = settingProbe.supported;
    const settings = safeJson(settingProbe.value) || null;
    const read = async (name, callback) => {
      const value = await attempt(callback, `${name} unavailable`);
      apiProbe[name] = value.supported;
      return value.value;
    };
    const sequenceName = await read('sequence_name', () => propertyOrCall(sequence, ['name'], ['getName']));
    const playhead = await read('player_position', () => callFirst(sequence, ['getPlayerPosition']));
    const sequenceIn = await read('sequence_in_point', () => callFirst(sequence, ['getInPoint']));
    const sequenceOut = await read('sequence_out_point', () => callFirst(sequence, ['getOutPoint']));
    const videoTracks = await read('video_track_count', () => propertyOrCall(sequence, ['videoTrackCount'], ['getVideoTrackCount']));
    const audioTracks = await read('audio_track_count', () => propertyOrCall(sequence, ['audioTrackCount'], ['getAudioTrackCount']));
    const selectionProbe = await attempt(() => callFirst(sequence, ['getSelection']), 'getSelection unavailable');
    apiProbe.get_selection = selectionProbe.supported;
    const rawSelection = selectionProbe.value;
    const selectedItems = Array.isArray(rawSelection) ? rawSelection : (rawSelection && Array.isArray(rawSelection.items) ? rawSelection.items : []);
    const clipList = selectedItems.slice(0, Math.max(0, maxClips));
    const clips = [];
    for (let index = 0; index < clipList.length; index += 1) clips.push(await describeClip(clipList[index], index));
    let sequenceIdentity = null;
    const identityProbe = await attempt(() => propertyOrCall(sequence, ['id', 'uid'], []));
    apiProbe.sequence_identity = identityProbe.supported;
    if (identityProbe.supported && identityProbe.value !== null && identityProbe.value !== undefined) sequenceIdentity = String(identityProbe.value);
    return {
      project,
      sequence,
      projectIdentity,
      projectDirty: dirty,
      sequenceData: {
        name: sequenceName === null || sequenceName === undefined ? null : String(sequenceName),
        identity: sequenceIdentity,
        settings,
        playhead: tickValue(playhead),
        in_point: tickValue(sequenceIn),
        out_point: tickValue(sequenceOut),
        video_track_count: Number.isFinite(videoTracks) ? videoTracks : null,
        audio_track_count: Number.isFinite(audioTracks) ? audioTracks : null,
        selection_count: selectedItems.length,
        selection_truncated: selectedItems.length > maxClips,
        clips,
      },
    };
  }, 'Premiere active project unavailable');

  const observedAt = now().toISOString();
  const project = observed.value && observed.value.project || null;
  const projectIdentity = observed.value && observed.value.projectIdentity && observed.value.projectIdentity.value || {};
  const sequenceData = observed.value && observed.value.sequenceData || null;
  const projectPath = projectIdentity.path || null;
  const projectName = projectIdentity.name || null;
  const projectIdentityValue = projectPath || (projectName ? `host_ref:${projectName}` : null);
  const activeResource = sequenceData ? {
    kind: 'premiere_sequence',
    name: sequenceData.name,
    identity: sequenceData.identity,
  } : project ? { kind: 'premiere_project', name: projectName, identity: projectIdentityValue } : null;
  const capabilities = {
    ...defaultCapabilities(),
    host_connected: observed.supported,
    api_probe: apiProbe,
    unavailable_reason: observed.supported
      ? 'Missing or false API probe members are unsupported by this host/version and were not guessed.'
      : observed.reason,
  };

  return {
    schema: COMMON_SCHEMA,
    schema_version: '2.0',
    context_id: contextId || id('ctx'),
    application_id: 'adobe-premiere-pro',
    application_instance_id: instanceId || id('premiere'),
    typed_context_schema: TYPED_SCHEMA,
    process_identity: { product: 'Adobe Premiere Pro', executable: 'Adobe Premiere Pro.exe', pid: null, instance_id: instanceId || null },
    document_or_project_identity: {
      kind: 'premiere_project',
      identity: projectIdentityValue,
      name: projectName,
      path: projectPath,
    },
    active_resource: activeResource,
    selection_metadata: sequenceData ? {
      count: sequenceData.selection_count,
      truncated: sequenceData.selection_truncated,
      clip_refs: sequenceData.clips.map((clip) => clip.clip_id).filter(Boolean),
    } : null,
    observed_at: observedAt,
    freshness,
    permissions: {
      project_metadata: 'allowed',
      sequence_metadata: 'allowed',
      selected_clip_metadata: 'allowed_bounded',
      media_file_content: 'denied',
      media_file_path_upload: 'denied',
      timeline_write: 'denied',
      project_save: 'denied',
      export: 'denied',
      credentials: 'denied',
    },
    provenance: [
      'Premiere UXP ppro.Project.getActiveProject runtime probe',
      'active sequence and selected TrackItem reads through official objects',
      'unsupported members recorded in capabilities.api_probe',
    ],
    linked_project_ref: null,
    linked_task_ref: null,
    capabilities,
    typed_context: {
      active_project: { name: projectName, path: projectPath, identity: projectIdentityValue, dirty: observed.value && observed.value.projectDirty && observed.value.projectDirty.supported ? observed.value.projectDirty.value : null },
      active_sequence: sequenceData,
      host_api: { connected: observed.supported, probe: apiProbe, available_methods: observed.supported ? methodNames(observed.value && observed.value.sequence).slice(0, 120) : [] },
      media_status: { media_files_uploaded: false, policy: 'clip metadata only; no media payload' },
    },
  };
}

function buildTimelineSharePayload(context, {
  confirmed = false,
  selected_media_references = [],
} = {}) {
  if (!context || context.application_id !== 'adobe-premiere-pro') throw new Error('Premiere context is required');
  if (confirmed !== true) throw new Error('explicit confirmation is required');
  const references = Array.isArray(selected_media_references)
    ? selected_media_references.filter((item) => typeof item === 'string' && item.length <= 500).slice(0, 64)
    : [];
  const summaryObject = {
    project: context.typed_context && context.typed_context.active_project || null,
    sequence: context.typed_context && context.typed_context.active_sequence || null,
    media_references: references,
    boundary: 'metadata_and_user_selected_references_only_no_media_bytes',
  };
  return {
    schema: 'personal-os.companion-timeline-share.v1',
    context_id: context.context_id,
    permission_scope: 'explicit_user_action',
    confirmed: true,
    selection_count: context.selection_metadata && context.selection_metadata.count || 0,
    summary: JSON.stringify(summaryObject),
  };
}

module.exports = {
  COMMON_SCHEMA,
  TYPED_SCHEMA,
  buildContext,
  buildTimelineSharePayload,
  tickValue,
  safeJson,
};
