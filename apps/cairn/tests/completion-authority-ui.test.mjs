// Completion-authority UI contract + regression tests (Goal cairn-completion-authority-ui)
//
//   node tests/completion-authority-ui.test.mjs                        # contract+fixtures always; renderer parity when module exists
//   node tests/completion-authority-ui.test.mjs --require-implementation   # fails if public/completion-authority.js is missing
//
// Owner: contract/test owner (DeepSeek Harness). Production module is Codex-owned.
// This file is the executable form of cairn/docs/COMPLETION_AUTHORITY_UI.md.
//
// Rule under test (the ONLY rule that may set verified=true):
//   verified === state==="DONE" && authority in {machine_verified,machine_and_user}
//               && machine_checked===true && evidenceIds.length>0
// status=done alone, a user claim alone, an arbitrary evidence record, or a missing
// authority field must NEVER be presented as verified completion.

import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..');
const FIXTURES = join(HERE, 'fixtures', 'completion-authority');
const CONTRACTS = join(ROOT, 'contracts');
const MODULE_PATH = join(ROOT, 'public', 'completion-authority.js');
const REQUIRE_IMPL = process.argv.includes('--require-implementation');

const KNOWN_AUTHORITIES = ['machine_verified', 'machine_and_user'];
const STATES = ['DONE', 'PARTIAL', 'BLOCKED', 'UNKNOWN'];

let checks = 0;
const failures = [];
const pending = [];

function check(name, fn) {
  checks += 1;
  try {
    fn();
  } catch (err) {
    failures.push({ name, message: err && err.message ? err.message : String(err) });
  }
}

function assert(cond, message) {
  if (!cond) throw new Error(message);
}

// ---------------------------------------------------------------- tiny JSON-Schema subset
// Supports: type, required, properties, items, enum, const, minimum, pattern, oneOf, allOf, if/then.
function typeOk(t, v) {
  const types = Array.isArray(t) ? t : [t];
  return types.some((x) => {
    if (x === 'null') return v === null;
    if (x === 'integer') return Number.isInteger(v);
    if (x === 'number') return typeof v === 'number';
    if (x === 'boolean') return typeof v === 'boolean';
    if (x === 'string') return typeof v === 'string';
    if (x === 'array') return Array.isArray(v);
    if (x === 'object') return v !== null && typeof v === 'object' && !Array.isArray(v);
    return true;
  });
}

function validate(schema, value, path) {
  const at = path || '$';
  const errs = [];
  if (schema === true || schema === undefined) return errs;
  if (typeof schema !== 'object' || schema === null) return errs;
  if (schema.type !== undefined && !typeOk(schema.type, value)) {
    return [at + ': expected type ' + JSON.stringify(schema.type) + ', got ' + (value === null ? 'null' : typeof value)];
  }
  if (schema.const !== undefined && value !== schema.const) errs.push(at + ': expected const ' + JSON.stringify(schema.const));
  if (Array.isArray(schema.enum) && !schema.enum.some((e) => e === value)) {
    errs.push(at + ': not in enum ' + JSON.stringify(schema.enum));
  }
  if (typeof schema.minimum === 'number' && typeof value === 'number' && value < schema.minimum) {
    errs.push(at + ': below minimum ' + schema.minimum);
  }
  if (typeof schema.pattern === 'string' && typeof value === 'string' && !new RegExp(schema.pattern).test(value)) {
    errs.push(at + ': does not match ' + schema.pattern);
  }
  if (Array.isArray(schema.oneOf)) {
    const okCount = schema.oneOf.filter((s) => validate(s, value, at).length === 0).length;
    if (okCount !== 1) errs.push(at + ': oneOf matched ' + okCount + ' branches');
  }
  if (Array.isArray(schema.allOf)) {
    for (const s of schema.allOf) {
      if (s && typeof s === 'object' && (s.if !== undefined || s.then !== undefined)) {
        const cond = s.if === undefined ? true : validate(s.if, value, at).length === 0;
        if (cond && s.then !== undefined) errs.push(...validate(s.then, value, at));
      } else {
        errs.push(...validate(s, value, at));
      }
    }
  }
  if (schema.if !== undefined && schema.then !== undefined && !Array.isArray(schema.allOf)) {
    const cond = validate(schema.if, value, at).length === 0;
    if (cond) errs.push(...validate(schema.then, value, at));
  }
  if (Array.isArray(schema.required)) {
    for (const k of schema.required) {
      if (value === null || typeof value !== 'object' || Array.isArray(value) || !(k in value)) {
        errs.push(at + ': missing required ' + k);
      }
    }
  }
  if (schema.properties && value !== null && typeof value === 'object' && !Array.isArray(value)) {
    for (const k of Object.keys(schema.properties)) {
      if (k in value) errs.push(...validate(schema.properties[k], value[k], at + '.' + k));
    }
  }
  if (schema.items && Array.isArray(value)) {
    value.forEach((item, i) => errs.push(...validate(schema.items, item, at + '[' + i + ']')));
  }
  return errs;
}

// ---------------------------------------------------------------- reference normalizer (executable spec)
// This is the contract; public/completion-authority.js must agree with it.
function normalizeClaim(raw) {
  if (!raw || typeof raw !== 'object') return null;
  return {
    text: typeof raw.text === 'string' ? raw.text : '',
    source: typeof raw.source === 'string' ? raw.source : '',
    evidenceId: typeof raw.evidence_id === 'string' ? raw.evidence_id : null,
    machineVerified: false,
  };
}

function referenceNormalizeRow(rawRow) {
  const degraded = [];
  const row = rawRow && typeof rawRow === 'object' && !Array.isArray(rawRow) ? rawRow : {};
  if (!rawRow || typeof rawRow !== 'object' || Array.isArray(rawRow)) degraded.push('row');
  const has = (k) => Object.prototype.hasOwnProperty.call(row, k);

  let state = row.state;
  if (!STATES.includes(state)) { degraded.push('state'); state = 'UNKNOWN'; }

  let machineChecked = false;
  if (has('machine_checked') && typeof row.machine_checked === 'boolean') machineChecked = row.machine_checked;
  else degraded.push('machine_checked');

  let evidenceIds = [];
  if (Array.isArray(row.evidence_ids)) evidenceIds = row.evidence_ids.filter((x) => typeof x === 'string' && x);
  else degraded.push('evidence_ids');

  let missing = [];
  if (Array.isArray(row.missing)) missing = row.missing.filter((x) => typeof x === 'string' && x);
  else degraded.push('missing');

  const claim = normalizeClaim(row.claim);
  if (claim === null && has('claim') && row.claim !== null && row.claim !== undefined) degraded.push('claim');

  const rawAuthority = has('completion_authority') ? row.completion_authority : undefined;
  let authority = 'none';
  let legacyAuthority = null;
  if (typeof rawAuthority === 'string' && rawAuthority) {
    if (!KNOWN_AUTHORITIES.includes(rawAuthority)) {
      authority = 'unknown';
      legacyAuthority = rawAuthority;
    } else if (state === 'DONE') {
      const consistent = machineChecked === true && evidenceIds.length > 0;
      if (consistent) authority = rawAuthority;
      else { authority = 'unknown'; legacyAuthority = rawAuthority; degraded.push('authority_not_backed'); }
    } else {
      authority = claim ? 'user_claim' : 'none';
      legacyAuthority = rawAuthority;
      degraded.push('authority_on_non_done');
    }
  } else {
    if (rawAuthority !== undefined && rawAuthority !== null) degraded.push('completion_authority');
    authority = claim ? 'user_claim' : 'none';
  }
  if (!has('completion_authority')) degraded.push('completion_authority');

  const verified = state === 'DONE'
    && KNOWN_AUTHORITIES.includes(authority)
    && machineChecked === true
    && evidenceIds.length > 0;

  return {
    ref: typeof row.ref === 'string' ? row.ref : '',
    title: typeof row.title === 'string' ? row.title : null,
    state,
    authority,
    verified,
    machineChecked,
    confidence: typeof row.confidence === 'string' ? row.confidence : null,
    evidenceIds,
    missing,
    claim,
    hasContract: row.has_contract === true,
    why: typeof row.why === 'string' ? row.why : null,
    legacyAuthority,
    degraded,
  };
}

// The producer payload can arrive raw (fixtures) or wrapped by an integration/capability
// envelope: {ok, view, data:{schema:"uos.integration.task_supervision.v1", supervision:<payload>}}.
// The contract tolerates both; the transport decision (task-3) must not leak into the UI.
function findSupervisionPayload(input) {
  const seen = new Set();
  const walk = (node, depth) => {
    if (!node || typeof node !== 'object' || depth > 6 || seen.has(node)) return null;
    seen.add(node);
    if (node.schema === 'uos.task_supervision.v1' && node.data && Array.isArray(node.data.rows)) return node;
    for (const key of ['supervision', 'data', 'payload', 'result']) {
      const found = walk(node[key], depth + 1);
      if (found) return found;
    }
    return null;
  };
  return walk(input, 0);
}

function referenceNormalizePayload(payload, opts) {
  const o = opts || {};
  const empty = {
    schema: 'completion-authority.v1',
    source: { available: false, schema: null, generatedAt: null, transport: 'none', stale: false, reason: 'payload 不可用' },
    rows: [], counts: { DONE: 0, PARTIAL: 0, BLOCKED: 0, UNKNOWN: 0, verified: 0, claimed: 0, unknownAuthority: 0 }, warnings: [],
  };
  if (!payload || typeof payload !== 'object') return empty;
  const found = findSupervisionPayload(payload);
  const data = found && found.data;
  if (!data || !Array.isArray(data.rows)) {
    return { ...empty, source: { ...empty.source, schema: found && typeof found.schema === 'string' ? found.schema : null, reason: 'payload 缺少 data.rows' } };
  }
  const rows = data.rows.map(referenceNormalizeRow);
  const counts = { DONE: 0, PARTIAL: 0, BLOCKED: 0, UNKNOWN: 0, verified: 0, claimed: 0, unknownAuthority: 0 };
  for (const r of rows) {
    counts[r.state] += 1;
    if (r.verified) counts.verified += 1;
    if (r.claim) counts.claimed += 1;
    if (r.authority === 'unknown') counts.unknownAuthority += 1;
  }
  const warnings = [];
  rows.forEach((r) => {
    if (r.degraded.length) warnings.push('row ' + r.ref + ' degraded: ' + r.degraded.join(','));
    if (r.legacyAuthority) warnings.push('row ' + r.ref + ' raw authority ' + r.legacyAuthority + ' -> ' + r.authority);
  });
  return {
    schema: 'completion-authority.v1',
    source: {
      available: true,
      schema: typeof found.schema === 'string' ? found.schema : null,
      generatedAt: typeof found.generated_at === 'string' ? found.generated_at : null,
      transport: o.transport || 'fixture',
      stale: false,
      reason: null,
    },
    rows, counts, warnings,
  };
}

// ---------------------------------------------------------------- fixtures
function loadJson(path) { return JSON.parse(readFileSync(path, 'utf8')); }

// Inline local $ref ("#/definitions/x") so the tiny validator does not need a full resolver.
function deref(schema) {
  const walk = (node) => {
    if (Array.isArray(node)) return node.map(walk);
    if (!node || typeof node !== 'object') return node;
    if (typeof node.$ref === 'string' && node.$ref.startsWith('#/')) {
      const target = node.$ref.slice(2).split('/').reduce((acc, k) => (acc && acc[k]), schema);
      const merged = { ...walk(target) };
      for (const key of Object.keys(node)) if (key !== '$ref') merged[key] = walk(node[key]);
      return merged;
    }
    const out = {};
    for (const key of Object.keys(node)) out[key] = walk(node[key]);
    return out;
  };
  return walk(schema);
}
function fixtureFiles() {
  return readdirSync(FIXTURES).filter((f) => f.endsWith('.json')).sort();
}
function loadFixture(name) { return loadJson(join(FIXTURES, name)); }

const producerSchema = deref(loadJson(join(CONTRACTS, 'uos-task-supervision.v1.schema.json')));
const uiSchema = deref(loadJson(join(CONTRACTS, 'completion-authority.v1.schema.json')));

// ---------------------------------------------------------------- contract checks
check('contract schemas are valid JSON with $id', () => {
  assert(typeof producerSchema.$id === 'string' && producerSchema.$id.includes('uos-task-supervision'), 'producer schema $id');
  assert(typeof uiSchema.$id === 'string' && uiSchema.$id.includes('completion-authority'), 'ui schema $id');
});

check('every fixture validates against the producer payload schema', () => {
  const files = fixtureFiles();
  assert(files.length >= 7, 'expected >= 7 fixtures, got ' + files.length);
  for (const f of files) {
    if (f.startsWith('envelope-')) continue;
    const errs = validate(producerSchema, loadFixture(f), '$');
    assert(errs.length === 0, f + ' -> ' + errs.slice(0, 5).join(' | '));
  }
});

check('synthetic producer-shaped capture: 2 UNKNOWN no-contract + 1 DONE/machine_verified', () => {
  const model = referenceNormalizePayload(loadFixture('supervise-synthetic.json'));
  assert(model.source.available === true, 'source available');
  assert(model.source.schema === 'uos.task_supervision.v1', 'schema echoed');
  assert(model.rows.length === 3, '3 rows');
  const unknown = model.rows.filter((r) => r.state === 'UNKNOWN');
  const done = model.rows.filter((r) => r.state === 'DONE');
  assert(unknown.length === 2 && done.length === 1, '2 unknown + 1 done');
  assert(done[0].authority === 'machine_verified' && done[0].verified === true, 'done verified');
  assert(done[0].evidenceIds.length === 4, '4 evidence ids');
  assert(unknown.every((r) => r.verified === false && r.authority === 'none'), 'unknown never verified');
  assert(model.counts.verified === 1, 'counts.verified=1');
});

const adversarialCases = [
  // name, row, expected partial fields
  ['machine_verified + checked + evidence -> verified', { ref: 'r', state: 'DONE', machine_checked: true, evidence_ids: ['e1'], completion_authority: 'machine_verified', claim: null }, { authority: 'machine_verified', verified: true }],
  ['machine_and_user + claim -> verified', { ref: 'r', state: 'DONE', machine_checked: true, evidence_ids: ['e1'], completion_authority: 'machine_and_user', claim: { authority: 'user_declared', source: 'user_confirmed_done', text: '做完了', evidence_id: 'e1', machine_verified: false } }, { authority: 'machine_and_user', verified: true }],
  ['DONE + machine authority but machine_checked=false -> unverified', { ref: 'r', state: 'DONE', machine_checked: false, evidence_ids: ['e1'], completion_authority: 'machine_verified' }, { authority: 'unknown', verified: false }],
  ['DONE + machine authority but no evidence ids -> unverified', { ref: 'r', state: 'DONE', machine_checked: true, evidence_ids: [], completion_authority: 'machine_verified' }, { authority: 'unknown', verified: false }],
  ['DONE without authority field (legacy) -> unverified', { ref: 'r', state: 'DONE', machine_checked: false, evidence_ids: [] }, { authority: 'none', verified: false }],
  ['DONE + unknown future authority -> unknown', { ref: 'r', state: 'DONE', machine_checked: true, evidence_ids: ['e1'], completion_authority: 'external_receipt' }, { authority: 'unknown', verified: false }],
  ['PARTIAL + machine authority (inconsistent) -> unverified', { ref: 'r', state: 'PARTIAL', machine_checked: true, evidence_ids: ['e1'], completion_authority: 'machine_verified' }, { authority: 'none', verified: false }],
  ['UNKNOWN + user claim only -> user_claim unverified', { ref: 'r', state: 'UNKNOWN', machine_checked: true, evidence_ids: [], completion_authority: null, claim: { authority: 'user_declared', source: 'user_confirmed_done', text: '做完了', evidence_id: 'e1', machine_verified: false } }, { authority: 'user_claim', verified: false }],
  ['PARTIAL + user claim -> user_claim unverified', { ref: 'r', state: 'PARTIAL', machine_checked: true, evidence_ids: ['e1'], completion_authority: null, claim: { authority: 'user_declared', source: 'x', text: '做完了', machine_verified: false } }, { authority: 'user_claim', verified: false }],
  ['BLOCKED -> unverified', { ref: 'r', state: 'BLOCKED', machine_checked: true, evidence_ids: ['e1'] }, { authority: 'none', verified: false }],
  ['legacy row with only ref+state -> degraded unverified', { ref: 'r', state: 'UNKNOWN' }, { authority: 'none', verified: false }],
  ['invalid lowercase state -> UNKNOWN + degraded', { ref: 'r', state: 'done', machine_checked: true, evidence_ids: ['e1'], completion_authority: 'machine_verified' }, { state: 'UNKNOWN', authority: 'none', verified: false }],
  ['claim machine_verified=true must be normalized to false', { ref: 'r', state: 'UNKNOWN', claim: { authority: 'user_declared', source: 'x', text: '做完了', machine_verified: true } }, { claimMachineVerified: false, verified: false }],
];

check('adversarial matrix: status x authority x evidence -> verified gating', () => {
  for (const [name, row, want] of adversarialCases) {
    const got = referenceNormalizeRow(row);
    if ('authority' in want) assert(got.authority === want.authority, name + ': authority ' + got.authority + ' != ' + want.authority);
    if ('verified' in want) assert(got.verified === want.verified, name + ': verified ' + got.verified);
    if ('state' in want) assert(got.state === want.state, name + ': state ' + got.state);
    if ('claimMachineVerified' in want) assert(got.claim && got.claim.machineVerified === false, name + ': claim.machineVerified');
    if (got.authority === 'user_claim' || got.authority === 'none' || got.authority === 'unknown') {
      assert(got.verified === false, name + ': non-machine authority must never verify');
    }
  }
});

check('legacy row keeps degraded fields and still renders', () => {
  const got = referenceNormalizeRow({ ref: 'r', state: 'UNKNOWN' });
  assert(got.degraded.includes('machine_checked'), 'degraded machine_checked');
  assert(got.degraded.includes('evidence_ids'), 'degraded evidence_ids');
  assert(got.degraded.includes('completion_authority'), 'degraded completion_authority');
  assert(got.evidenceIds.length === 0 && got.machineChecked === false, 'defaults');
});

check('envelope-wrapped payload normalizes identically to the raw producer payload', () => {
  const raw = referenceNormalizePayload(loadFixture('supervise-synthetic.json'));
  const wrapped = referenceNormalizePayload(loadFixture('envelope-capability-response.json'));
  assert(wrapped.source.available === true, 'envelope unwrapped');
  assert(wrapped.rows.length === raw.rows.length, 'same row count');
  assert(wrapped.counts.verified === raw.counts.verified, 'same verified count');
  wrapped.rows.forEach((r, i) => {
    assert(r.state === raw.rows[i].state && r.verified === raw.rows[i].verified && r.authority === raw.rows[i].authority,
      'row ' + i + ' differs between raw and wrapped');
  });
});

check('missing / broken payload degrades to available=false (UI shows 未接入)', () => {
  for (const bad of [null, undefined, {}, { schema: 'uos.task_supervision.v1' }, { data: { rows: 'nope' } }]) {
    const model = referenceNormalizePayload(bad);
    assert(model.source.available === false, 'available false for ' + JSON.stringify(bad));
    assert(model.rows.length === 0 && model.counts.verified === 0, 'empty rows/counts');
    assert(model.warnings.length === 0 || Array.isArray(model.warnings), 'warnings array');
  }
});

check('every normalized fixture row validates against completion-authority.v1', () => {
  for (const f of fixtureFiles()) {
    const model = referenceNormalizePayload(loadFixture(f));
    const errs = validate(uiSchema, model, '$');
    assert(errs.length === 0, f + ' -> ' + errs.slice(0, 5).join(' | '));
  }
});

check('fixtures cover all states and all authority classes', () => {
  const states = new Set();
  const auths = new Set();
  for (const f of fixtureFiles()) {
    const model = referenceNormalizePayload(loadFixture(f));
    model.rows.forEach((r) => { states.add(r.state); auths.add(r.authority); });
  }
  for (const s of STATES) assert(states.has(s), 'missing state ' + s);
  for (const a of ['machine_verified', 'machine_and_user', 'user_claim', 'none', 'unknown']) {
    assert(auths.has(a), 'missing authority class ' + a);
  }
});

check('invariant sweep: verified implies DONE + machine authority + checked + evidence', () => {
  for (const f of fixtureFiles()) {
    for (const r of referenceNormalizePayload(loadFixture(f)).rows) {
      if (r.verified) {
        assert(r.state === 'DONE', f + ': verified non-DONE');
        assert(KNOWN_AUTHORITIES.includes(r.authority), f + ': verified non-machine authority');
        assert(r.machineChecked === true, f + ': verified without machine_checked');
        assert(r.evidenceIds.length > 0, f + ': verified without evidence ids');
      }
      if (['user_claim', 'none', 'unknown'].includes(r.authority)) {
        assert(r.verified === false, f + ': ' + r.authority + ' row claimed verified');
      }
    }
  }
});

// ---------------------------------------------------------------- renderer parity (Codex module)
function deepFreeze(v) {
  if (v && typeof v === 'object' && !Object.isFrozen(v)) {
    Object.freeze(v);
    for (const k of Object.keys(v)) deepFreeze(v[k]);
  }
  return v;
}

async function rendererParity() {
  if (!existsSync(MODULE_PATH)) {
    pending.push('public/completion-authority.js 未实现（Codex task-2）——渲染等价性测试未激活');
    return;
  }
  const mod = await import(pathToFileURL(MODULE_PATH).href);
  const need = ['normalizeSupervision', 'normalizeRow', 'authorityBadge', 'completionSummary'];
  for (const name of need) assert(typeof mod[name] === 'function', 'module must export ' + name);
  assert(typeof mod.AUTHORITY === 'object' && mod.AUTHORITY, 'module must export AUTHORITY');
  assert(mod.AUTHORITY.MACHINE === 'machine_verified', 'AUTHORITY.MACHINE');
  assert(mod.AUTHORITY.MACHINE_AND_USER === 'machine_and_user', 'AUTHORITY.MACHINE_AND_USER');
  assert(mod.AUTHORITY.USER_CLAIM === 'user_claim', 'AUTHORITY.USER_CLAIM');

  for (const f of fixtureFiles()) {
    const payload = loadFixture(f);
    const frozen = deepFreeze(JSON.parse(JSON.stringify(payload)));
    const expected = referenceNormalizePayload(payload);
    const got = mod.normalizeSupervision(frozen);
    assert(got && got.schema === 'completion-authority.v1', f + ': schema');
    assert(Array.isArray(got.rows) && got.rows.length === expected.rows.length, f + ': row count');
    expected.rows.forEach((want, i) => {
      const row = got.rows[i];
      assert(row.state === want.state, f + '[' + i + ']: state ' + row.state + ' != ' + want.state);
      assert(row.authority === want.authority, f + '[' + i + ']: authority ' + row.authority + ' != ' + want.authority);
      assert(row.verified === want.verified, f + '[' + i + ']: verified ' + row.verified + ' != ' + want.verified);
      assert(row.machineChecked === want.machineChecked, f + '[' + i + ']: machineChecked');
      assert(Array.isArray(row.evidenceIds) && row.evidenceIds.length === want.evidenceIds.length, f + '[' + i + ']: evidenceIds');
      assert((row.claim === null) === (want.claim === null), f + '[' + i + ']: claim presence');
      if (want.claim) assert(row.claim.machineVerified === false, f + '[' + i + ']: claim.machineVerified must be false');
    });
    assert(got.counts && got.counts.verified === expected.counts.verified, f + ': counts.verified');
  }

  // badge contract: four visually/semantically distinct classes; only verified rows get a verified badge
  const badgeFor = (authority, verified) => mod.authorityBadge({ authority, verified, state: verified ? 'DONE' : 'UNKNOWN' });
  const machineBadge = badgeFor('machine_verified', true);
  const bothBadge = badgeFor('machine_and_user', true);
  const claimBadge = badgeFor('user_claim', false);
  const noneBadge = badgeFor('none', false);
  const unknownBadge = badgeFor('unknown', false);
  for (const [name, b] of [['machine', machineBadge], ['both', bothBadge], ['claim', claimBadge], ['none', noneBadge], ['unknown', unknownBadge]]) {
    assert(b && typeof b.label === 'string' && b.label.length > 0, name + ': badge label');
    assert(typeof b.key === 'string' && b.key.length > 0, name + ': badge key');
    assert(typeof b.tone === 'string', name + ': badge tone');
  }
  assert(machineBadge.verified === true && bothBadge.verified === true, 'verified badges');
  assert(claimBadge.verified === false && noneBadge.verified === false && unknownBadge.verified === false, 'unverified badges');
  assert(claimBadge.tone !== machineBadge.tone, 'user claim must be visually distinct from machine verification');
  const keys = new Set([machineBadge.key, bothBadge.key, claimBadge.key, noneBadge.key, unknownBadge.key]);
  assert(keys.size === 5, 'five distinct badge keys');
  assert(!/已验证|机器核实/.test(claimBadge.label), 'user claim badge must not claim verification: ' + claimBadge.label);
  assert(!/已验证|机器核实/.test(unknownBadge.label), 'unknown badge must not claim verification: ' + unknownBadge.label);

  // immutability: normalizer must not mutate its input
  const payload = loadFixture('supervise-synthetic.json');
  const before = JSON.stringify(payload);
  mod.normalizeSupervision(deepFreeze(payload));
  assert(JSON.stringify(payload) === before, 'normalizer must not mutate input');

  // purity: module must not perform requests or write storage
  const src = readFileSync(MODULE_PATH, 'utf8');
  assert(!/\bfetch\s*\(/.test(src), 'completion-authority.js must not fetch');
  assert(!/XMLHttpRequest/.test(src), 'completion-authority.js must not use XHR');
  assert(!/localStorage\s*\.\s*setItem/.test(src), 'completion-authority.js must not write localStorage');
}

// ---------------------------------------------------------------- wiring (Codex's app.js)
function wiringParity() {
  const app = join(ROOT, 'public', 'app.js');
  const html = join(ROOT, 'public', 'index.html');
  const appSrc = readFileSync(app, 'utf8');
  const htmlSrc = readFileSync(html, 'utf8');
  const mentions = /completion-authority|completionAuthority|authorityBadge/.test(appSrc);
  assert(mentions, 'public/app.js must consume the completion-authority module');
  assert(/completion-authority\.js|completionAuthority|authorityBadge/.test(htmlSrc + appSrc), 'index.html/app.js must load or import the module');
  assert(/authorityBadge\s*\(/.test(appSrc), 'app.js should use authorityBadge() for the task rows');
}

async function main() {
  await rendererParity().catch((err) => failures.push({ name: 'renderer parity', message: err.message }));
  if (existsSync(MODULE_PATH)) {
    try { wiringParity(); checks += 1; } catch (err) { failures.push({ name: 'wiring parity', message: err.message }); }
  } else {
    pending.push('public/app.js 接线未验证（等模块落地后一并检查）');
  }

  const implReady = existsSync(MODULE_PATH) && failures.length === 0;
  for (const f of failures) console.log('FAIL  ' + f.name + ' :: ' + f.message);
  if (!failures.length) console.log('ok    ' + checks + ' contract checks');
  for (const p of pending) console.log('PENDING  ' + p);
  console.log('');
  console.log('contract: ' + (failures.length ? 'FAIL' : 'PASS') + ' (' + checks + ' checks)');
  console.log('renderer parity: ' + (existsSync(MODULE_PATH) ? (failures.some((f) => f.name.startsWith('renderer') || f.name.startsWith('wiring')) ? 'FAIL' : 'PASS') : 'PENDING'));
  if (REQUIRE_IMPL && !implReady) {
    console.log('FAIL: --require-implementation set but module missing or checks failed');
    process.exit(1);
  }
  process.exit(failures.length ? 1 : 0);
}

main();
