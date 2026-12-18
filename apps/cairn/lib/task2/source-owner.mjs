// Cairn-owned Task 2 external source facts.
//
// This module extends the existing Cairn SQLite database (`codex-planner.db`);
// it does not create a second connector database. Source events are immutable,
// mappings are explicit ID bindings, and artifact versions are content-addressed.
import { createHash } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';

export const SOURCE_EVENT_SCHEMA = 'personal-os.source-event.v1';
export const MAPPING_SCHEMA = 'personal-os.entity-mapping.v1';
export const ARTIFACT_VERSION_SCHEMA = 'personal-os.artifact-version.v1';

const ENTITY_TYPES = new Set([
  'course', 'assignment', 'examination', 'calendar_event', 'artifact', 'unknown',
]);
const MAPPING_STATES = new Set(['resolved', 'unresolved', 'ambiguous']);
const RAW_STATUSES = new Set(['active', 'cancelled', 'unknown']);
const EVENT_KINDS = new Set(['created', 'updated', 'cancelled', 'superseded', 'needs_context']);
const RELATION_TYPES = new Set([
  'belongs_to', 'deadline_for', 'attachment_of', 'scheduled_as', 'derived_from', 'supersedes',
]);

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, canonical(value[key])]));
  }
  return value;
}

export function canonicalJson(value) {
  return JSON.stringify(canonical(value ?? null));
}

export function sha256(value) {
  return createHash('sha256').update(String(value), 'utf8').digest('hex').toUpperCase();
}

function text(value, field, { required = true, max = 500 } = {}) {
  const output = String(value ?? '').trim();
  if (required && !output) throw new Error(`${field} is required`);
  if (output.length > max) throw new Error(`${field} is too long`);
  return output;
}

function isoNow(factory = () => new Date().toISOString()) {
  const value = factory();
  return value instanceof Date ? value.toISOString() : String(value);
}

function parseJson(value, fallback) {
  try { return JSON.parse(value); } catch { return fallback; }
}

function sourceKey({ source, connector_instance, entity_type, external_id }) {
  return [source, connector_instance, entity_type, external_id].map((item) => String(item)).join('\u001f');
}

function mappingIdFor(key) {
  return `map_${sha256(key).toLowerCase().slice(0, 24)}`;
}

function artifactIdFor({ source, connector_instance, external_id }) {
  return `art_${sha256(sourceKey({ source, connector_instance, entity_type: 'artifact', external_id })).toLowerCase().slice(0, 24)}`;
}

function normalizeArtifactRef(ref) {
  if (!ref || typeof ref !== 'object') throw new Error('artifact_ref must be an object');
  return {
    artifact_id: text(ref.artifact_id, 'artifact_ref.artifact_id', { max: 160 }),
    version_id: text(ref.version_id, 'artifact_ref.version_id', { max: 160 }),
    content_sha256: text(ref.content_sha256, 'artifact_ref.content_sha256', { max: 64 }).toUpperCase(),
    filename: text(ref.filename, 'artifact_ref.filename', { required: false, max: 260 }),
    version: text(ref.version, 'artifact_ref.version', { required: false, max: 240 }),
  };
}

function normalizeRelations(rows) {
  if (rows === undefined) return [];
  if (!Array.isArray(rows)) throw new Error('relations must be an array');
  return rows.map((row) => {
    const type = text(row?.type, 'relation.type', { max: 60 });
    if (!RELATION_TYPES.has(type)) throw new Error(`unsupported relation type: ${type}`);
    const target = row?.target_ref || {};
    return {
      type,
      target_ref: {
        kind: text(target.kind, 'relation.target_ref.kind', { max: 80 }),
        id: text(target.id, 'relation.target_ref.id', { max: 240 }),
      },
    };
  });
}

function normalizeTarget(ref, field = 'target_ref') {
  if (!ref || typeof ref !== 'object') throw new Error(`${field} must be an object`);
  return {
    owner: text(ref.owner, `${field}.owner`, { max: 80 }),
    kind: text(ref.kind, `${field}.kind`, { max: 80 }),
    id: text(ref.id, `${field}.id`, { max: 240 }),
  };
}

export function createTask2SourceOwner({ db = null, dbPath = '', now = () => new Date().toISOString() } = {}) {
  const ownsDb = !db;
  const connection = db || new DatabaseSync(dbPath);
  connection.exec('PRAGMA foreign_keys = ON;');
  connection.exec(`
    CREATE TABLE IF NOT EXISTS task2_source_events (
      source_event_id TEXT PRIMARY KEY,
      source TEXT NOT NULL,
      connector_instance TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      external_id TEXT NOT NULL,
      source_version TEXT NOT NULL,
      payload_hash TEXT NOT NULL,
      observed_at TEXT NOT NULL,
      event_kind TEXT NOT NULL,
      raw_status TEXT NOT NULL,
      payload_json TEXT NOT NULL,
      relations_json TEXT NOT NULL,
      artifact_refs_json TEXT NOT NULL,
      recorded_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_task2_source_identity
      ON task2_source_events(source, connector_instance, entity_type, external_id, recorded_at);
    CREATE TABLE IF NOT EXISTS task2_source_entity_state (
      source TEXT NOT NULL,
      connector_instance TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      external_id TEXT NOT NULL,
      current_source_event_id TEXT NOT NULL,
      current_event_kind TEXT NOT NULL,
      raw_status TEXT NOT NULL,
      source_version TEXT NOT NULL,
      payload_hash TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      PRIMARY KEY (source, connector_instance, entity_type, external_id)
    );
    CREATE TABLE IF NOT EXISTS task2_entity_mappings (
      mapping_id TEXT PRIMARY KEY,
      source TEXT NOT NULL,
      connector_instance TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      external_id TEXT NOT NULL,
      status TEXT NOT NULL,
      basis TEXT NOT NULL,
      target_owner TEXT,
      target_kind TEXT,
      target_id TEXT,
      candidates_json TEXT NOT NULL,
      reason TEXT NOT NULL,
      revision INTEGER NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE (source, connector_instance, entity_type, external_id)
    );
    CREATE TABLE IF NOT EXISTS task2_external_artifacts (
      artifact_id TEXT PRIMARY KEY,
      source TEXT NOT NULL,
      connector_instance TEXT NOT NULL,
      external_id TEXT NOT NULL,
      current_version_id TEXT,
      course_external_id TEXT,
      assignment_external_id TEXT,
      updated_at TEXT NOT NULL,
      UNIQUE (source, connector_instance, external_id)
    );
    CREATE TABLE IF NOT EXISTS task2_artifact_versions (
      version_id TEXT PRIMARY KEY,
      artifact_id TEXT NOT NULL,
      version TEXT NOT NULL,
      content_sha256 TEXT NOT NULL,
      filename TEXT NOT NULL,
      media_type TEXT NOT NULL,
      size_bytes INTEGER NOT NULL,
      source_event_id TEXT NOT NULL,
      status TEXT NOT NULL,
      supersedes_version_id TEXT,
      course_external_id TEXT,
      assignment_external_id TEXT,
      storage_ref TEXT,
      created_at TEXT NOT NULL,
      UNIQUE (artifact_id, version, content_sha256)
    );
    CREATE INDEX IF NOT EXISTS idx_task2_artifact_versions_artifact
      ON task2_artifact_versions(artifact_id, created_at);
  `);

  function materializeEvent(row) {
    if (!row) return null;
    return {
      schema: SOURCE_EVENT_SCHEMA,
      source_event_id: row.source_event_id,
      source: row.source,
      connector_instance: row.connector_instance,
      entity_type: row.entity_type,
      external_id: row.external_id,
      source_version: row.source_version,
      payload_hash: row.payload_hash,
      observed_at: row.observed_at,
      event_kind: row.event_kind,
      raw_status: row.raw_status,
      payload: parseJson(row.payload_json, {}),
      relations: parseJson(row.relations_json, []),
      artifact_refs: parseJson(row.artifact_refs_json, []),
      recorded_at: row.recorded_at,
    };
  }

  function materializeMapping(row) {
    if (!row) return null;
    return {
      schema: MAPPING_SCHEMA,
      mapping_id: row.mapping_id,
      source: row.source,
      connector_instance: row.connector_instance,
      entity_type: row.entity_type,
      external_id: row.external_id,
      status: row.status,
      basis: row.basis,
      revision: row.revision,
      updated_at: row.updated_at,
      target_ref: row.target_id ? {
        owner: row.target_owner,
        kind: row.target_kind,
        id: row.target_id,
      } : null,
      candidates: parseJson(row.candidates_json, []),
      reason: row.reason,
    };
  }

  function materializeArtifactVersion(row) {
    if (!row) return null;
    return {
      schema: ARTIFACT_VERSION_SCHEMA,
      artifact_id: row.artifact_id,
      version_id: row.version_id,
      version: row.version,
      content_sha256: row.content_sha256,
      filename: row.filename,
      media_type: row.media_type,
      size_bytes: Number(row.size_bytes),
      source_event_id: row.source_event_id,
      status: row.status,
      created_at: row.created_at,
      supersedes_version_id: row.supersedes_version_id || null,
      course_external_id: row.course_external_id || null,
      assignment_external_id: row.assignment_external_id || null,
      storage_ref: row.storage_ref || null,
    };
  }

  function recordSourceEvent(input = {}) {
    const source = text(input.source, 'source', { max: 80 }).toLowerCase();
    const connectorInstance = text(input.connector_instance || source, 'connector_instance', { max: 120 });
    const entityType = text(input.entity_type || 'unknown', 'entity_type', { max: 80 }).toLowerCase();
    if (!ENTITY_TYPES.has(entityType)) throw new Error(`unsupported entity_type: ${entityType}`);
    const externalId = text(input.external_id, 'external_id', { max: 240 });
    const sourceVersion = text(input.source_version, 'source_version', { max: 240 });
    if (!input.payload || typeof input.payload !== 'object' || Array.isArray(input.payload)) {
      throw new Error('payload must be an object');
    }
    const payload = canonical(input.payload);
    const payloadHash = sha256(canonicalJson(payload));
    const observedAt = isoNow(now);
    const rawStatus = String(input.raw_status || (payload.status === 'cancelled' ? 'cancelled' : 'active')).toLowerCase();
    if (!RAW_STATUSES.has(rawStatus)) throw new Error(`unsupported raw_status: ${rawStatus}`);
    const relations = normalizeRelations(input.relations);
    const artifactRefs = Array.isArray(input.artifact_refs) ? input.artifact_refs.map(normalizeArtifactRef) : [];
    const identity = { source, connector_instance: connectorInstance, entity_type: entityType, external_id: externalId };
    const state = connection.prepare(`
      SELECT * FROM task2_source_entity_state
      WHERE source=? AND connector_instance=? AND entity_type=? AND external_id=?
    `).get(source, connectorInstance, entityType, externalId);
    if (state && state.payload_hash === payloadHash && state.raw_status === rawStatus) {
      const duplicate = materializeEvent(connection.prepare(
        'SELECT * FROM task2_source_events WHERE source_event_id=?',
      ).get(state.current_source_event_id));
      return {
        ok: true,
        duplicate: true,
        duplicate_reason: 'same_payload_hash_and_status',
        source_event: duplicate,
        correlation_id: `canvas:${connectorInstance}:${entityType}:${externalId}:${duplicate.source_event_id}`,
      };
    }
    const eventKind = input.event_kind || (!state ? 'created'
      : rawStatus === 'cancelled' ? 'cancelled'
        : relations.some((row) => row.type === 'supersedes') ? 'superseded'
          : entityType === 'unknown' ? 'needs_context' : 'updated');
    if (!EVENT_KINDS.has(eventKind)) throw new Error(`unsupported event_kind: ${eventKind}`);
    const sourceEventId = `sev_${sha256(canonicalJson({
      ...identity, source_version: sourceVersion, payload_hash: payloadHash, raw_status: rawStatus,
    })).toLowerCase().slice(0, 24)}`;
    const existing = connection.prepare(
      'SELECT * FROM task2_source_events WHERE source_event_id=?',
    ).get(sourceEventId);
    if (existing) {
      return {
        ok: true, duplicate: true, duplicate_reason: 'same_source_event_id',
        source_event: materializeEvent(existing),
        correlation_id: `canvas:${connectorInstance}:${entityType}:${externalId}:${sourceEventId}`,
      };
    }
    const recordedAt = isoNow(now);
    connection.exec('BEGIN IMMEDIATE');
    try {
      connection.prepare(`
        INSERT INTO task2_source_events
        (source_event_id,source,connector_instance,entity_type,external_id,source_version,payload_hash,
         observed_at,event_kind,raw_status,payload_json,relations_json,artifact_refs_json,recorded_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      `).run(
        sourceEventId, source, connectorInstance, entityType, externalId, sourceVersion, payloadHash,
        observedAt, eventKind, rawStatus, canonicalJson(payload), canonicalJson(relations),
        canonicalJson(artifactRefs), recordedAt,
      );
      connection.prepare(`
        INSERT INTO task2_source_entity_state
        (source,connector_instance,entity_type,external_id,current_source_event_id,current_event_kind,
         raw_status,source_version,payload_hash,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(source,connector_instance,entity_type,external_id) DO UPDATE SET
          current_source_event_id=excluded.current_source_event_id,
          current_event_kind=excluded.current_event_kind,
          raw_status=excluded.raw_status,
          source_version=excluded.source_version,
          payload_hash=excluded.payload_hash,
          updated_at=excluded.updated_at
      `).run(
        source, connectorInstance, entityType, externalId, sourceEventId, eventKind,
        rawStatus, sourceVersion, payloadHash, recordedAt,
      );
      connection.exec('COMMIT');
    } catch (error) {
      connection.exec('ROLLBACK');
      throw error;
    }
    return {
      ok: true,
      duplicate: false,
      source_event: materializeEvent(connection.prepare(
        'SELECT * FROM task2_source_events WHERE source_event_id=?',
      ).get(sourceEventId)),
      correlation_id: `canvas:${connectorInstance}:${entityType}:${externalId}:${sourceEventId}`,
    };
  }

  function getMapping(source, connectorInstance, entityType, externalId) {
    return materializeMapping(connection.prepare(`
      SELECT * FROM task2_entity_mappings
      WHERE source=? AND connector_instance=? AND entity_type=? AND external_id=?
    `).get(source, connectorInstance, entityType, externalId));
  }

  function putMapping(input = {}) {
    const source = text(input.source, 'source', { max: 80 }).toLowerCase();
    const connectorInstance = text(input.connector_instance || source, 'connector_instance', { max: 120 });
    const entityType = text(input.entity_type, 'entity_type', { max: 80 }).toLowerCase();
    const externalId = text(input.external_id, 'external_id', { max: 240 });
    const status = text(input.status || 'unresolved', 'status', { max: 40 }).toLowerCase();
    if (!MAPPING_STATES.has(status)) throw new Error(`unsupported mapping status: ${status}`);
    const basis = text(input.basis || (status === 'resolved' ? 'explicit_id' : 'no_explicit_id_match'), 'basis', { max: 120 });
    const reason = text(input.reason || '', 'reason', { required: false, max: 500 });
    let target = null;
    let candidates = [];
    if (status === 'resolved') {
      target = normalizeTarget(input.target_ref);
      if (candidates.length) throw new Error('resolved mapping cannot carry candidates');
    } else {
      if (input.target_ref) throw new Error(`${status} mapping cannot carry target_ref`);
      if (!Array.isArray(input.candidates)) throw new Error(`${status} mapping requires candidates`);
      candidates = input.candidates.map((row) => normalizeTarget(row, 'candidate'));
      if (status === 'ambiguous' && candidates.length < 2) throw new Error('ambiguous mapping requires at least two candidates');
      if (!reason && status === 'unresolved') throw new Error('unresolved mapping requires a reason');
    }
    const key = sourceKey({ source, connector_instance: connectorInstance, entity_type: entityType, external_id: externalId });
    const mappingId = mappingIdFor(key);
    const existing = connection.prepare('SELECT * FROM task2_entity_mappings WHERE mapping_id=?').get(mappingId);
    const comparableExisting = existing ? materializeMapping(existing) : null;
    const nextComparable = { status, basis, target_ref: target, candidates, reason };
    if (comparableExisting
      && comparableExisting.status === nextComparable.status
      && comparableExisting.basis === nextComparable.basis
      && canonicalJson(comparableExisting.target_ref) === canonicalJson(nextComparable.target_ref)
      && canonicalJson(comparableExisting.candidates) === canonicalJson(nextComparable.candidates)
      && comparableExisting.reason === nextComparable.reason) {
      return { ok: true, duplicate: true, mapping: comparableExisting };
    }
    if (existing && existing.status === 'resolved' && status === 'resolved'
      && (existing.target_owner !== target.owner || existing.target_kind !== target.kind || existing.target_id !== target.id)) {
      const error = new Error('conflicting explicit mapping: rebind would change the existing target');
      error.code = 'MAPPING_CONFLICT';
      throw error;
    }
    const ts = isoNow(now);
    const revision = existing ? Number(existing.revision) + 1 : 1;
    connection.prepare(`
      INSERT INTO task2_entity_mappings
      (mapping_id,source,connector_instance,entity_type,external_id,status,basis,target_owner,target_kind,
       target_id,candidates_json,reason,revision,updated_at)
      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(mapping_id) DO UPDATE SET
        status=excluded.status,basis=excluded.basis,target_owner=excluded.target_owner,
        target_kind=excluded.target_kind,target_id=excluded.target_id,
        candidates_json=excluded.candidates_json,reason=excluded.reason,
        revision=excluded.revision,updated_at=excluded.updated_at
    `).run(
      mappingId, source, connectorInstance, entityType, externalId, status, basis,
      target?.owner || null, target?.kind || null, target?.id || null,
      canonicalJson(candidates), reason, revision, ts,
    );
    return {
      ok: true, duplicate: false,
      mapping: materializeMapping(connection.prepare('SELECT * FROM task2_entity_mappings WHERE mapping_id=?').get(mappingId)),
    };
  }

  function registerArtifactVersion(input = {}) {
    const source = text(input.source || 'canvas', 'source', { max: 80 }).toLowerCase();
    const connectorInstance = text(input.connector_instance || source, 'connector_instance', { max: 120 });
    const externalId = text(input.external_id, 'external_id', { max: 240 });
    const version = text(input.version, 'version', { max: 240 });
    const contentSha = text(input.content_sha256, 'content_sha256', { max: 64 }).toUpperCase();
    if (!/^[A-F0-9]{64}$/.test(contentSha)) throw new Error('content_sha256 must be a 64-character hex digest');
    const filename = text(input.filename, 'filename', { max: 260 });
    const mediaType = text(input.media_type || 'application/octet-stream', 'media_type', { max: 160 });
    const sizeBytes = Number(input.size_bytes ?? 0);
    if (!Number.isInteger(sizeBytes) || sizeBytes < 0) throw new Error('size_bytes must be a non-negative integer');
    const sourceEventId = text(input.source_event_id, 'source_event_id', { max: 160 });
    const artifactId = artifactIdFor({ source, connector_instance: connectorInstance, external_id: externalId });
    const versionId = `av_${sha256(`${artifactId}\u001f${version}\u001f${contentSha}`).toLowerCase().slice(0, 24)}`;
    const existing = connection.prepare('SELECT * FROM task2_artifact_versions WHERE version_id=?').get(versionId);
    if (existing) {
      return { ok: true, duplicate: true, version: materializeArtifactVersion(existing), artifact_id: artifactId };
    }
    const artifact = connection.prepare('SELECT * FROM task2_external_artifacts WHERE artifact_id=?').get(artifactId);
    const previousId = artifact?.current_version_id || null;
    const ts = isoNow(now);
    connection.exec('BEGIN IMMEDIATE');
    try {
      if (previousId) {
        connection.prepare("UPDATE task2_artifact_versions SET status='superseded' WHERE version_id=?").run(previousId);
      }
      connection.prepare(`
        INSERT INTO task2_artifact_versions
        (version_id,artifact_id,version,content_sha256,filename,media_type,size_bytes,source_event_id,status,
         supersedes_version_id,course_external_id,assignment_external_id,storage_ref,created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      `).run(
        versionId, artifactId, version, contentSha, filename, mediaType, sizeBytes, sourceEventId,
        'available', previousId, input.course_external_id || artifact?.course_external_id || null,
        input.assignment_external_id || artifact?.assignment_external_id || null,
        input.storage_ref || null, ts,
      );
      connection.prepare(`
        INSERT INTO task2_external_artifacts
        (artifact_id,source,connector_instance,external_id,current_version_id,course_external_id,
         assignment_external_id,updated_at)
        VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(artifact_id) DO UPDATE SET
          current_version_id=excluded.current_version_id,
          course_external_id=COALESCE(excluded.course_external_id,task2_external_artifacts.course_external_id),
          assignment_external_id=COALESCE(excluded.assignment_external_id,task2_external_artifacts.assignment_external_id),
          updated_at=excluded.updated_at
      `).run(
        artifactId, source, connectorInstance, externalId, versionId,
        input.course_external_id || null, input.assignment_external_id || null, ts,
      );
      connection.exec('COMMIT');
    } catch (error) {
      connection.exec('ROLLBACK');
      throw error;
    }
    const row = connection.prepare('SELECT * FROM task2_artifact_versions WHERE version_id=?').get(versionId);
    return {
      ok: true, duplicate: false, artifact_id: artifactId,
      version: materializeArtifactVersion(row),
      ref: {
        artifact_id: artifactId, version_id: versionId, content_sha256: contentSha,
        filename, version, media_type: mediaType, size_bytes: sizeBytes,
      },
    };
  }

  function getArtifact(artifactId) {
    const artifact = connection.prepare('SELECT * FROM task2_external_artifacts WHERE artifact_id=?').get(artifactId);
    if (!artifact) return null;
    const versions = connection.prepare(
      'SELECT * FROM task2_artifact_versions WHERE artifact_id=? ORDER BY created_at ASC',
    ).all(artifactId).map(materializeArtifactVersion);
    return {
      schema: 'personal-os.external-artifact.v1',
      artifact_id: artifact.artifact_id,
      source: artifact.source,
      connector_instance: artifact.connector_instance,
      external_id: artifact.external_id,
      current_version_id: artifact.current_version_id,
      course_external_id: artifact.course_external_id || null,
      assignment_external_id: artifact.assignment_external_id || null,
      updated_at: artifact.updated_at,
      versions,
    };
  }

  function listArtifactsForAssignment(assignmentExternalId) {
    return connection.prepare(`
      SELECT artifact_id FROM task2_external_artifacts
      WHERE assignment_external_id=? ORDER BY updated_at ASC
    `).all(assignmentExternalId).map((row) => getArtifact(row.artifact_id));
  }

  function getSourceEvent(sourceEventId) {
    return materializeEvent(connection.prepare(
      'SELECT * FROM task2_source_events WHERE source_event_id=?',
    ).get(sourceEventId));
  }

  function getResolutionContext(input = {}) {
    const event = getSourceEvent(text(input.source_event_id, 'source_event_id', { max: 160 }));
    if (!event) return null;
    const base = {
      source: event.source,
      connector_instance: event.connector_instance,
      entity_type: event.entity_type,
      external_id: event.external_id,
    };
    const mapping = getMapping(base.source, base.connector_instance, base.entity_type, base.external_id);
    const courseId = String(
      event.payload?.course_external_id
      || externalIdForCourse(event.payload?.course_id || '')
      || '',
    );
    const courseMapping = courseId
      ? getMapping(base.source, base.connector_instance, 'course', courseId)
      : null;
    let targetMapping = mapping;
    if (event.entity_type === 'artifact') {
      const attachment = (event.relations || []).find((row) => row.type === 'attachment_of');
      targetMapping = attachment?.target_ref?.id
        ? getMapping(base.source, base.connector_instance, 'assignment', attachment.target_ref.id)
        : null;
    }
    const artifactRefs = [...(event.artifact_refs || [])];
    const addArtifact = (artifact) => {
      if (!artifact?.current_version_id) return;
      const current = artifact.versions.find((row) => row.version_id === artifact.current_version_id);
      if (!current) return;
      if (!artifactRefs.some((row) => row.version_id === current.version_id)) {
        artifactRefs.push({
          artifact_id: current.artifact_id,
          version_id: current.version_id,
          content_sha256: current.content_sha256,
          filename: current.filename,
          version: current.version,
        });
      }
    };
    if (event.entity_type === 'assignment') {
      for (const artifact of listArtifactsForAssignment(event.external_id)) addArtifact(artifact);
    } else if (event.entity_type === 'artifact') {
      const artifactRow = connection.prepare(`
        SELECT artifact_id FROM task2_external_artifacts
        WHERE source=? AND connector_instance=? AND external_id=?
      `).get(base.source, base.connector_instance, base.external_id);
      if (artifactRow) addArtifact(getArtifact(artifactRow.artifact_id));
    }
    return {
      schema: 'personal-os.task2.resolution-context.v1',
      source_event: event,
      mapping,
      resolution: {
        course_mapping: courseMapping,
        target_mapping: targetMapping,
        artifact_refs: artifactRefs,
      },
      related_mappings: [courseMapping, targetMapping].filter(Boolean),
      correlation_id: `canvas:${base.connector_instance}:${base.entity_type}:${base.external_id}:${event.source_event_id}`,
    };
  }

  function externalIdForCourse(courseId) {
    return courseId ? `course:${courseId}` : '';
  }

  function close() {
    if (ownsDb) connection.close();
  }

  return {
    db: connection,
    recordSourceEvent,
    getSourceEvent,
    putMapping,
    getMapping,
    getResolutionContext,
    registerArtifactVersion,
    getArtifact,
    listArtifactsForAssignment,
    close,
  };
}
