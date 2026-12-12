import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import test from 'node:test';

const ROOT = resolve(import.meta.dirname, '..', '..');
const registry = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));

test('component ids are unique', () => {
  const ids = registry.components.map((component) => component.id);
  assert.equal(new Set(ids).size, ids.length);
});

test('component paths and entrypoints exist', () => {
  for (const component of registry.components) {
    if (component.path === null) continue;
    const componentRoot = join(ROOT, component.path);
    assert.equal(existsSync(componentRoot), true, component.id);
    for (const entrypoint of component.entrypoints) {
      assert.equal(existsSync(join(componentRoot, entrypoint.path)), true, `${component.id}:${entrypoint.path}`);
    }
  }
});

test('component dependency references resolve', () => {
  const ids = new Set(registry.components.map((component) => component.id));
  for (const component of registry.components) {
    for (const dependency of component.dependencies) {
      assert.equal(ids.has(dependency.component), true, `${component.id} -> ${dependency.component}`);
    }
  }
});

test('public push gate and approval state are coherent', () => {
  const gate = registry.repository.public_push_gate;
  assert.ok(['Blocked', 'Allowed', 'NeedsUserDecision'].includes(gate), gate);
  const approvalPath = join(ROOT, 'artifacts', 'publication', 'PUBLICATION_APPROVAL.json');
  const approval = existsSync(approvalPath)
    ? JSON.parse(readFileSync(approvalPath, 'utf8'))
    : null;
  if (gate === 'Blocked') {
    assert.notEqual(approval?.status, 'APPROVED', 'a blocked gate cannot have an approved publication record');
  } else if (gate === 'Allowed') {
    assert.equal(approval?.status, 'APPROVED');
    assert.ok(approval.approval_id);
    assert.ok(approval.dsh_final_review_ref);
    assert.ok(approval.approved_commit);
    assert.ok(approval.candidate_tree_oid);
    assert.ok(approval.source_target_expected_tree_sha256);
  } else {
    assert.notEqual(approval?.status, 'APPROVED');
  }
});
