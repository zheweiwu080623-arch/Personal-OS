// 决策日志的验证（可观测性闭环 · Phase 3 / Phase 5）。
//
//   node tests/decision-log.test.mjs
//
// 用**隔离的临时数据目录**起一个真库（不碰真库），验证：
//   幂等记录 / 只追加（历史不被后来者改写）/ 不知道就记 UNKNOWN / 计数 / 人话描述 /
//   跨天算新决策 / 越界收敛 / 与通知同库（不建平行数据库）。

import { mkdirSync, mkdtempSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const TMP = process.env.PLANNER_TEST_TMP || '';
if (!TMP) {
  console.error('需要 PLANNER_TEST_TMP（run_all_suites.py 会设置）');
  process.exit(2);
}
const dataDir = join(TMP, `decision-log-${Date.now()}`);
mkdirSync(dataDir, { recursive: true });
// **必须先设数据目录再 import store**（store.mjs 在 import 时就把库打开了）
process.env.PLANNER_DATA_DIR = dataDir;

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const { store } = await import('../lib/store.mjs');
const { createDecisionLog, decisionKey, describeDecision, normalizeDecision, REASON_LABELS } =
  await import('../lib/decision-log.mjs');

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('decision-log.test.mjs');

const log = createDecisionLog({ store });
const DAY = 86400000;
const NOW = new Date('2026-10-15T10:00:00+08:00').getTime();

// ---------- 1. 记一条：字段齐、能读回 ----------
{
  const rec = log.record({
    at: NOW, kind: 'relevance', outcome: 'suppressed', reason_code: 'relevance-drop',
    reason: '发件人被画像标为无关', subject: '某群发通知', subject_id: 'connector:email:42',
    source: 'email', score: -100, refs: ['sender-blocked(-100)'],
    context: { profile_enabled: true },
  });
  ok('落库成功且拿到 id', Boolean(rec.id) && rec.deduped === false);
  const list = log.list({ limit: 5 });
  ok('能读回、schema 正确', list.schema === 'cairn.decision-log.v1' && list.total === 1);
  const item = list.items[0];
  ok('关键字段都在（对象/来源/分数/依据引用）',
    item.subject_id === 'connector:email:42' && item.source === 'email'
    && item.score === -100 && item.refs.length === 1 && item.context.profile_enabled === true);
  ok('人话描述可用', item.describe.includes('建议忽略') && item.describe.includes('某群发通知'), item.describe);
}

// ---------- 2. 幂等：同一决策重复发生只累加次数 ----------
{
  const again = log.record({
    at: NOW + 60000, kind: 'relevance', outcome: 'suppressed', reason_code: 'relevance-drop',
    reason: '发件人被画像标为无关', subject: '某群发通知', subject_id: 'connector:email:42',
    source: 'email', score: -100,
  });
  ok('重复决策没有新增行（只累加 seen_count）', again.deduped === true && again.seen_count === 2);
  ok('表里仍然只有 1 行', store.countDecisions() === 1, String(store.countDecisions()));
  const item = log.list({ limit: 5 }).items[0];
  ok('次数记下来了（seen_count=2）、首次时间没被改写',
    item.seen_count === 2 && item.at === NOW, JSON.stringify({ n: item.seen_count, at: item.at }));
}

// ---------- 3. 只追加：后来者不改写历史 ----------
{
  log.record({
    at: NOW + 120000, kind: 'relevance', outcome: 'surfaced', reason_code: 'relevance-push',
    subject: '某群发通知', subject_id: 'connector:email:42', source: 'email', score: 60,
  });
  const rows = store.listDecisions({ limit: 10 });
  const first = rows.find((r) => r.outcome === 'suppressed');
  ok('新的判断产生新行，不被覆盖', rows.length === 2, String(rows.length));
  ok('历史那条还是原样（分数、原因、时间都没变）',
    first.score === -100 && first.reason_code === 'relevance-drop' && first.at === NOW,
    JSON.stringify({ score: first.score, code: first.reason_code, at: first.at }));
}

// ---------- 4. 不知道就记 UNKNOWN（不编造） ----------
{
  const bare = log.record({ at: NOW, kind: 'nonsense-kind', outcome: 'nonsense-outcome' });
  ok('认不出的层/结果落成 unknown', bare.kind === 'unknown' && bare.outcome === 'unknown');
  ok('原因缺省也是 unknown，而不是随便编一个',
    bare.reason_code === 'unknown' && REASON_LABELS.unknown.includes('未知'));
  const norm = normalizeDecision({ title: 'x'.repeat(500), subject: 'y'.repeat(500) });
  ok('超长文本被截断（表不会被撑爆）', norm.subject.length === 200, String(norm.subject.length));
  // 没给分数就是"没有分数"，不能凭空写成 0 分（2026-10-15 实测踩到：Number(null) === 0）
  const noScore = log.record({ at: NOW + 5000, kind: 'notification', outcome: 'served',
    reason_code: 'served-page', subject: '页面取数' });
  ok('没给分数的记录保持 null', noScore.score === null && !describeDecision(noScore).includes('0 分'),
    describeDecision(noScore));
  ok('给了 0 分仍然是 0（不误伤真实的 0 分）', normalizeDecision({ score: 0 }).score === 0);
}

// ---------- 5. 计数与人话 ----------
{
  const list = log.list({ limit: 20 });
  ok('按层与结果各有一份计数',
    list.summary.by_kind.relevance === 2 && list.summary.by_outcome.suppressed === 1,
    JSON.stringify(list.summary));
  ok('可以只看某一层', log.list({ kind: 'relevance' }).items.every((x) => x.kind === 'relevance'));
  ok('没有原因码时描述不崩', typeof describeDecision({ kind: 'x', outcome: 'y' }) === 'string');
}

// ---------- 6. 跨天算新决策 ----------
{
  const before = store.countDecisions();
  const nextDay = log.record({
    at: NOW + DAY, kind: 'relevance', outcome: 'suppressed', reason_code: 'relevance-drop',
    subject: '某群发通知', subject_id: 'connector:email:42', source: 'email',
  });
  // 不写死行数（前面每加一个用例都会变），只验证"确实是新的一行、总数 +1"
  ok('第二天的同一决策是新的一行', nextDay.deduped === false && store.countDecisions() === before + 1,
    `${before} -> ${store.countDecisions()}`);
  ok('同一个键只跟"同一天"有关', decisionKey({ at: NOW, kind: 'a', subject_id: 'b', outcome: 'c', reason_code: 'd' })
    .endsWith('2026-10-15'));
}

// ---------- 7. 与通知同一个库（不建平行数据库） ----------
{
  const files = readdirSync(dataDir).filter((f) => f.endsWith('.sqlite3') || f.endsWith('.db'));
  ok('临时数据目录里只有一个数据库文件', files.length === 1, JSON.stringify(files));
  const inDb = store.db.prepare("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='decision_log'").get().n;
  ok('decision_log 就和 notifications 在同一张库里', inDb === 1);
  const hasNotif = store.db.prepare("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='notifications'").get().n;
  ok('通知表也还在同一个库', hasNotif === 1);
}

// ---------- 8. 接线守卫：三个决策点真的会记 ----------
{
  const fs = await import('node:fs');
  const read = (p) => fs.readFileSync(join(ROOT, p), 'utf8');
  ok('相关度裁决点会记决策（lib/autosync.mjs）',
    /kind: 'relevance'/.test(read('lib/autosync.mjs')) && /createDecisionLog/.test(read('lib/autosync.mjs')));
  ok('来源成功/失败都会记（lib/autosync.mjs）',
    /'source', outcome: 'observed'/.test(read('lib/autosync.mjs'))
    && /'source', outcome: 'failed'/.test(read('lib/autosync.mjs')));
  ok('自动推送的选中/跳过/送达都会记（lib/autopush-run.mjs）',
    /'autopush', outcome: 'surfaced'/.test(read('lib/autopush-run.mjs'))
    && /'autopush', outcome: 'deferred'/.test(read('lib/autopush-run.mjs'))
    && /'delivery', outcome/.test(read('lib/autopush-run.mjs')));
  ok('推荐通知页取数会记"被展示"并把最近决定回给界面（lib/recommended.mjs）',
    /outcome: 'served'/.test(read('lib/recommended.mjs')) && /decisions: decisions \?/.test(read('lib/recommended.mjs')));
  ok('跳过原因与选取判据同源（lib/autopush.mjs 的 explainAutopushSkip）',
    /export function explainAutopushSkip/.test(read('lib/autopush.mjs')));
}

console.log('');
console.log(failures === 0 ? 'decision-log.test: PASS' : `decision-log.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
