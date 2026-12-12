// Completion-authority view model (Goal cairn-completion-authority-ui).
//
// This module is intentionally pure: it never performs a request, never writes
// storage, and never infers completion from a task's status.  The one and only
// rule that can set `verified` is:
//
//   state === "DONE" && authority in {machine_verified, machine_and_user}
//   && machineChecked === true && evidenceIds.length > 0
//
// The producer is University OS (`uos.task_supervision.v1`).  Missing fields in
// legacy payloads are represented explicitly and never upgraded to verified.

export const COMPLETION_AUTHORITY_SCHEMA = 'completion-authority.v1';

export const AUTHORITY = Object.freeze({
  MACHINE: 'machine_verified',
  MACHINE_AND_USER: 'machine_and_user',
  USER_CLAIM: 'user_claim',
  NONE: 'none',
  UNKNOWN: 'unknown',
});

const KNOWN_AUTHORITIES = Object.freeze([
  AUTHORITY.MACHINE,
  AUTHORITY.MACHINE_AND_USER,
]);
const STATES = Object.freeze(['DONE', 'PARTIAL', 'BLOCKED', 'UNKNOWN']);

function emptyCounts() {
  return {
    DONE: 0, PARTIAL: 0, BLOCKED: 0, UNKNOWN: 0,
    verified: 0, claimed: 0, unknownAuthority: 0,
  };
}

/**
 * Normalize the producer's claim object.  A claim is always a user report,
 * never a machine verification, even if a malformed producer says otherwise.
 */
export function normalizeClaim(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  return {
    text: typeof raw.text === 'string' ? raw.text : '',
    source: typeof raw.source === 'string' ? raw.source : '',
    evidenceId: typeof raw.evidence_id === 'string' ? raw.evidence_id : null,
    machineVerified: false,
  };
}

/**
 * Normalize one `uos.task_supervision.v1` row.
 *
 * `authority` is the *effective* authority after consistency checks.  A raw
 * machine authority without machine checking or without an evidence id is
 * downgraded to `unknown`; the raw value stays in `legacyAuthority` for
 * diagnostics only.
 */
export function normalizeRow(rawRow) {
  const degraded = [];
  const row = rawRow && typeof rawRow === 'object' && !Array.isArray(rawRow) ? rawRow : {};
  if (!rawRow || typeof rawRow !== 'object' || Array.isArray(rawRow)) degraded.push('row');
  const has = (key) => Object.prototype.hasOwnProperty.call(row, key);

  let state = row.state;
  if (!STATES.includes(state)) {
    degraded.push('state');
    state = 'UNKNOWN';
  }

  let machineChecked = false;
  if (has('machine_checked') && typeof row.machine_checked === 'boolean') {
    machineChecked = row.machine_checked;
  } else {
    degraded.push('machine_checked');
  }

  let evidenceIds = [];
  if (Array.isArray(row.evidence_ids)) {
    evidenceIds = row.evidence_ids.filter((item) => typeof item === 'string' && item);
  } else {
    degraded.push('evidence_ids');
  }

  let missing = [];
  if (Array.isArray(row.missing)) {
    missing = row.missing.filter((item) => typeof item === 'string' && item);
  } else {
    degraded.push('missing');
  }

  const claim = normalizeClaim(row.claim);
  if (claim === null && has('claim') && row.claim !== null && row.claim !== undefined) {
    degraded.push('claim');
  }

  const rawAuthority = has('completion_authority') ? row.completion_authority : undefined;
  let authority = AUTHORITY.NONE;
  let legacyAuthority = null;

  if (typeof rawAuthority === 'string' && rawAuthority) {
    if (!KNOWN_AUTHORITIES.includes(rawAuthority)) {
      authority = AUTHORITY.UNKNOWN;
      legacyAuthority = rawAuthority;
    } else if (state === 'DONE') {
      const consistent = machineChecked === true && evidenceIds.length > 0;
      if (consistent) {
        authority = rawAuthority;
      } else {
        authority = AUTHORITY.UNKNOWN;
        legacyAuthority = rawAuthority;
        degraded.push('authority_not_backed');
      }
    } else {
      authority = claim ? AUTHORITY.USER_CLAIM : AUTHORITY.NONE;
      legacyAuthority = rawAuthority;
      degraded.push('authority_on_non_done');
    }
  } else {
    if (rawAuthority !== undefined && rawAuthority !== null) degraded.push('completion_authority');
    authority = claim ? AUTHORITY.USER_CLAIM : AUTHORITY.NONE;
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

function findSupervisionPayload(input) {
  const seen = new Set();
  const walk = (node, depth) => {
    if (!node || typeof node !== 'object' || depth > 6 || seen.has(node)) return null;
    seen.add(node);
    if (node.schema === 'uos.task_supervision.v1'
      && node.data && Array.isArray(node.data.rows)) return node;
    for (const key of ['supervision', 'data', 'payload', 'result']) {
      const found = walk(node[key], depth + 1);
      if (found) return found;
    }
    return null;
  };
  return walk(input, 0);
}

/**
 * Normalize a raw producer payload or a capability/integration envelope.
 * The envelope may be `{data:{supervision:payload}}`, `{supervision:payload}`,
 * `{payload:payload}` or `{result:payload}`; the raw payload wins by schema.
 */
export function normalizeSupervision(payload, opts) {
  const options = opts || {};
  const empty = {
    schema: COMPLETION_AUTHORITY_SCHEMA,
    source: {
      available: false, schema: null, generatedAt: null,
      transport: 'none', stale: false, reason: 'payload 不可用',
    },
    rows: [],
    counts: emptyCounts(),
    warnings: [],
  };

  if (!payload || typeof payload !== 'object') return empty;
  const found = findSupervisionPayload(payload);
  const data = found && found.data;
  if (!data || !Array.isArray(data.rows)) {
    return {
      ...empty,
      source: {
        ...empty.source,
        schema: found && typeof found.schema === 'string' ? found.schema : null,
        reason: 'payload 缺少 data.rows',
      },
    };
  }

  const rows = data.rows.map(normalizeRow);
  const counts = emptyCounts();
  for (const row of rows) {
    counts[row.state] += 1;
    if (row.verified) counts.verified += 1;
    if (row.claim) counts.claimed += 1;
    if (row.authority === AUTHORITY.UNKNOWN) counts.unknownAuthority += 1;
  }

  const warnings = [];
  rows.forEach((row) => {
    if (row.degraded.length) warnings.push('row ' + row.ref + ' degraded: ' + row.degraded.join(','));
    if (row.legacyAuthority) {
      warnings.push('row ' + row.ref + ' raw authority ' + row.legacyAuthority + ' -> ' + row.authority);
    }
  });

  return {
    schema: COMPLETION_AUTHORITY_SCHEMA,
    source: {
      available: true,
      schema: typeof found.schema === 'string' ? found.schema : null,
      generatedAt: typeof found.generated_at === 'string' ? found.generated_at : null,
      transport: options.transport || 'fixture',
      stale: false,
      reason: null,
    },
    rows,
    counts,
    warnings,
  };
}

/**
 * A display badge for one normalized row.  The five keys are intentionally
 * distinct so CSS can style machine verification, user claims, missing data and
 * unknown outcomes differently.  Only the two machine authorities can be
 * marked `verified`, and only when the row itself passed the gate.
 */
export function authorityBadge(row) {
  const source = row || {};
  const rawAuthority = source.authority;
  const verified = source.verified === true
    && (rawAuthority === AUTHORITY.MACHINE || rawAuthority === AUTHORITY.MACHINE_AND_USER);

  if (rawAuthority === AUTHORITY.MACHINE && verified) {
    return {
      key: AUTHORITY.MACHINE,
      label: '机器核实',
      shortLabel: '机器核实',
      tone: 'verified',
      title: '判据全部有合格证据',
      verified: true,
    };
  }
  if (rawAuthority === AUTHORITY.MACHINE_AND_USER && verified) {
    return {
      key: AUTHORITY.MACHINE_AND_USER,
      label: '机器核实 + 你确认',
      shortLabel: '机器+确认',
      tone: 'verified',
      title: '证据齐 + 任务关联的用户确认',
      verified: true,
    };
  }
  if (rawAuthority === AUTHORITY.USER_CLAIM) {
    return {
      key: AUTHORITY.USER_CLAIM,
      label: '你的声明（未核实）',
      shortLabel: '声明·未核实',
      tone: 'claim',
      title: '只是你说过，未经过判据',
      verified: false,
    };
  }
  if (rawAuthority === AUTHORITY.NONE) {
    return {
      key: AUTHORITY.NONE,
      label: '未验证',
      shortLabel: '未验证',
      tone: 'muted',
      title: '没有完成判据结论',
      verified: false,
    };
  }
  return {
    key: AUTHORITY.UNKNOWN,
    label: '无法判断',
    shortLabel: '无法判断',
    tone: 'warn',
    title: '没有完成条件 / 策略不受支持 / 未知权威 / 数据不一致',
    verified: false,
  };
}

/** A short, non-boastful summary for the task page. */
export function completionSummary(model) {
  if (!model || !model.source || model.source.available !== true) {
    return {
      text: '完成判据：未接入',
      verified: 0, claimed: 0, none: 0, unknown: 0, available: false,
    };
  }
  const rows = Array.isArray(model.rows) ? model.rows : [];
  const machine = rows.filter((row) => row.authority === AUTHORITY.MACHINE).length;
  const both = rows.filter((row) => row.authority === AUTHORITY.MACHINE_AND_USER).length;
  // A claim that is already part of a verified machine_and_user row is counted
  // on the "机器+确认" side, not as a standalone unverified claim.
  const claimed = rows.filter((row) => row.claim && !row.verified).length;
  const none = rows.filter((row) => row.authority === AUTHORITY.NONE).length;
  const unknown = rows.filter((row) => row.authority === AUTHORITY.UNKNOWN).length;
  const stateDone = Number(model.counts && model.counts.DONE) || 0;
  const statePartial = Number(model.counts && model.counts.PARTIAL) || 0;
  const stateBlocked = Number(model.counts && model.counts.BLOCKED) || 0;
  const stateUnknown = Number(model.counts && model.counts.UNKNOWN) || 0;
  return {
    text: '完成判据：机器核实 ' + machine
      + ' · 机器核实+你确认 ' + both
      + ' · 你的声明（未核实） ' + claimed
      + ' · 未验证 ' + none
      + ' · 权威无法判断 ' + unknown
      + ' · 监督窗口状态 DONE ' + stateDone
      + ' / PARTIAL ' + statePartial
      + ' / BLOCKED ' + stateBlocked
      + ' / UNKNOWN ' + stateUnknown,
    verified: Number(model.counts && model.counts.verified) || 0,
    claimed,
    none,
    unknown,
    stateUnknown,
    available: true,
  };
}

/**
 * Join key for a producer row.  Cairn tasks use the UUID from
 * `ext:cairn:task:<uuid>`; local University OS tasks use `uos:task:<id>`.
 * Return null for any other ref so callers do not guess.
 */
export function taskIdFromRef(ref) {
  const text = String(ref || '');
  let match = /^ext:cairn:task:([^:]+)$/.exec(text);
  if (match) return match[1];
  match = /^uos:task:([^:]+)$/.exec(text);
  if (match) return match[1];
  return null;
}

/**
 * Build a task-id -> normalized-row index without mutating the model.
 * Pass `{source:"cairn"}` to ignore local `uos:task:` rows (and vice versa),
 * so two systems that happen to reuse an id cannot leak authority across.
 */
export function indexRowsByTaskId(model, opts) {
  const index = new Map();
  if (!model || !Array.isArray(model.rows)) return index;
  const source = opts && opts.source;
  for (const row of model.rows) {
    const ref = String(row.ref || '');
    if (source === 'cairn' && !ref.startsWith('ext:cairn:task:')) continue;
    if (source === 'uos' && !ref.startsWith('uos:task:')) continue;
    const taskId = taskIdFromRef(row.ref);
    if (taskId) index.set(taskId, row);
  }
  return index;
}
