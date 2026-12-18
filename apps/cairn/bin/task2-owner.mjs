#!/usr/bin/env node
// Typed stdin/stdout owner API for Cairn Task 2 external-source records.
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { resolveDbPath } from '../lib/paths.mjs';
import { createTask2SourceOwner } from '../lib/task2/source-owner.mjs';

const repoDir = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const dbPath = resolveDbPath({ repoDir });
const owner = createTask2SourceOwner({ dbPath });

function emit(payload, code = 0) {
  process.stdout.write(`${JSON.stringify(payload)}\n`);
  owner.close();
  process.exit(code);
}

try {
  const request = JSON.parse(readFileSync(0, 'utf8') || '{}');
  const command = String(request.command || '').trim();
  const input = request.input && typeof request.input === 'object' ? request.input : {};
  let data;
  if (command === 'record_source_event') data = owner.recordSourceEvent(input);
  else if (command === 'get_source_event') data = owner.getSourceEvent(String(input.source_event_id || ''));
  else if (command === 'put_mapping') data = owner.putMapping(input);
  else if (command === 'get_mapping') {
    data = owner.getMapping(
      String(input.source || '').toLowerCase(),
      String(input.connector_instance || input.source || ''),
      String(input.entity_type || '').toLowerCase(),
      String(input.external_id || ''),
    );
  } else if (command === 'get_resolution_context') data = owner.getResolutionContext(input);
  else if (command === 'register_artifact_version') data = owner.registerArtifactVersion(input);
  else if (command === 'get_artifact') data = owner.getArtifact(String(input.artifact_id || ''));
  else if (command === 'list_artifacts_for_assignment') {
    data = owner.listArtifactsForAssignment(String(input.assignment_external_id || ''));
  } else {
    throw Object.assign(new Error(`unsupported command: ${command || '(empty)'}`), { code: 'UNSUPPORTED_COMMAND' });
  }
  emit({ ok: true, owner: 'cairn', command, data });
} catch (error) {
  emit({
    ok: false,
    owner: 'cairn',
    error: String(error?.message || error),
    code: String(error?.code || 'SOURCE_OWNER_ERROR'),
  }, 1);
}
