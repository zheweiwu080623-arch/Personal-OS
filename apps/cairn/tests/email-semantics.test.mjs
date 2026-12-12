// P0-1: acquisition must not turn every email into a task or treat mail time as due_at.
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { getConnector, normalizeForStore } from '../lib/connectors/index.mjs';
import { informationItemFromEnvelope } from '../lib/connectors/email.mjs';
import { createAutoSync } from '../lib/autosync.mjs';
import { mergeLearned, recordFeedback } from '../lib/learning.mjs';
import { scoreItem } from '../lib/relevance.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('email-semantics.test.mjs');

const env = {
  uid: '101',
  date: '2026-11-02T08:30:00.000Z',
  subject: '作业 3 截止 11 月 8 日',
  from: 'teacher@example.edu',
  messageId: '<mail-101@example.edu>',
};
const item = informationItemFromEnvelope(env, { host: 'mail.example.edu', user: 'me@example.edu' });
ok('邮件首先是 information，不是 task', item.kind === 'information', item.kind);
ok('邮件时间不作为 due_at', item.due_at === undefined && item.observed_at === env.date);
ok('保留发件人与 Message-ID', item.sender === env.from && item.payload.message_id === env.messageId);
ok('保留正文/附件引用和同步状态',
  item.payload.body_ref?.kind === 'mailbox_url'
  && Array.isArray(item.payload.attachment_refs)
  && item.payload.sync_status === 'envelope_only');

const normalized = normalizeForStore(item, 'email_sjtu');
ok('归一化后仍没有 due_at', normalized.due_at === null);
ok('归一化后 sender/from 在顶层可读',
  normalized.sender === env.from && normalized.from === env.from);
ok('原始 acquisition 语义被保留',
  normalized.payload.acquisition === 'information_only'
  && normalized.payload.observed_at === env.date);

// Use a disposable real SQLite store so this covers two complete sync rounds,
// including the connector table's clear + external-id idempotency behavior.
process.env.PLANNER_DATA_DIR = mkdtempSync(join(tmpdir(), 'cairn-email-sync-'));
const { store } = await import('../lib/store.mjs');
store.setConnector('email_sjtu', '{}', 'ok');

const repeatedItem = informationItemFromEnvelope({ ...env, uid: null }, { host: 'mail.example.edu', user: 'me@example.edu' });
ok('重复同步使用 Message-ID 作为稳定 external identity',
  repeatedItem.external_id === env.messageId && repeatedItem.payload.message_id === env.messageId);

let fetchedRounds = 0;
let pushed = 0;
const sync = createAutoSync({
  store,
  getConnector: () => ({
    fetchAll: async () => {
      fetchedRounds += 1;
      return { items: [repeatedItem], raw: { messages: 1 } };
    },
  }),
  normalizeForStore,
  scoreItem: () => ({ verdict: 'push', score: 90, reasons: [{ rule: 'test', note: 'would push', delta: 1 }] }),
  summarizeVerdicts: () => ({ push: 1, review: 0, drop: 0 }),
  effectiveProfile: () => ({ enabled: true }),
  pushItemToPlanner: () => { pushed += 1; return 1; },
  getAutoSync: () => ({ connectors: { email_sjtu: true }, auto_approve: true }),
  setAutoSync: () => {},
});
const results = [];
for (let round = 0; round < 2; round += 1) {
  results.push(await sync.runAutoSync({ connectors: { email_sjtu: true }, auto_approve: true }));
}
const stored = store.listConnectorData('email_sjtu');
ok('两轮真实同步都执行了', fetchedRounds === 2 && results.every((r) => r.total === 1), String(fetchedRounds));
ok('即使评分为 push，邮件也不会自动变任务', pushed === 0 && store.listTasks().length === 0, String(pushed));
ok('重复同步后只保留一条 information，approved=0',
  stored.length === 1 && stored[0].kind === 'information' && stored[0].approved === 0,
  JSON.stringify(stored.map((x) => ({ kind: x.kind, approved: x.approved, external_id: x.external_id }))));
ok('重复同步不会把邮件时间写成 due_at',
  stored.length === 1 && stored[0].due_at === null && stored[0].external_id === env.messageId,
  JSON.stringify(stored.map((x) => ({ due_at: x.due_at, external_id: x.external_id }))));
ok('落库后仍明确标记 envelope_only',
  stored.length === 1 && JSON.parse(stored[0].payload).sync_status === 'envelope_only');
ok('同步结果如实标为 0 条推送', results.every((r) => r.results.email_sjtu.pushed === 0));
ok('示例连接器同样返回 information',
  getConnector('email').fromSample().items.every((x) => x.kind === 'information'));

let learning = null;
for (let i = 0; i < 3; i += 1) {
  learning = recordFeedback(learning, {
    action: 'delete', key: env.from, label: env.from,
  }).learning;
}
const merged = mergeLearned({
  enabled: true, keywords: [], courseCodes: [], denySenders: [], allowSenders: [],
}, learning);
const scoredNext = scoreItem({
  source: 'email_sjtu', title: '下一条同类信息', notes: '', sender: env.from,
}, merged.profile);
ok('反馈规则能在下一条同发件人信息上命中',
  scoredNext.reasons.some((r) => r.rule === 'deny-sender')
  && scoredNext.verdict === 'drop',
  JSON.stringify(scoredNext.reasons));

console.log('');
console.log(failures === 0 ? 'email-semantics.test: PASS' : `email-semantics.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
