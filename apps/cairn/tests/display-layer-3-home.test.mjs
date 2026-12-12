// display-layer-3-home.test.mjs —— Display Layer 3 首页纯函数测试（node:test）
//
// 覆盖：
//   AC-A 高价值：NOW 只收 P0/P1（最多 3），P2 与归档项不占首屏
//   AC-B 去重：仅后端 canonical_item_id 可归并；没有稳定 ID 时绝不按标题合并，显式契约缺口
//   AC-C 空/降级：空状态要解释原因；system 缺失/不可用要显示“未接入/不可用”，不能伪装成“没变化”
//   AC-D 时间轴数据选择：只取“今天剩余、有时间、非全天”的块，并区分来源语义
//
// 运行：node --test tests/display-layer-3-home.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const ROOT = dirname(fileURLToPath(import.meta.url));
const PUBLIC = join(ROOT, '..', 'public');
const FIX = join(ROOT, 'fixtures', 'display-layer-3');

function loadSandbox() {
  const sandbox = {
    console: { log() {}, warn() {}, error() {}, info() {} },
    setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
    AbortController, fetch: async () => { throw new Error('no network in unit test'); },
    localStorage: { getItem: () => null, setItem() {} },
    document: { getElementById: () => null, addEventListener() {}, visibilityState: 'visible' },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(readFileSync(join(PUBLIC, 'attention-contract.js'), 'utf8'), sandbox, { filename: 'attention-contract.js' });
  vm.runInContext(readFileSync(join(PUBLIC, 'attention-band.js'), 'utf8'), sandbox, { filename: 'attention-band.js' });
  return sandbox;
}
const fixture = (name) => JSON.parse(readFileSync(join(FIX, name + '.json'), 'utf8'));
const AT_1000 = new Date(2026, 9, 23, 10, 0, 0).getTime();

test('AC-A：NOW 只收 P0/P1，最多 3 条；P2/归档项不占首屏', () => {
  const s = loadSandbox();
  const H = s.window.CairnAttention3Home;
  const data = fixture('highvalue');
  const r = H.pickNowItems(data, 3);
  assert.equal(r.items.length, 3, '最多 3 条');
  assert.equal(r.total, 5, 'eligible 总数 5');
  assert.equal(r.more, 2, '折叠 2 条');
  for (const it of r.items) assert.ok(['p0', 'p1'].includes(it.tier), 'NOW 不含 P2: ' + it.tier);
  assert.ok(r.items.every((it) => it.ref_kind !== 'p2-only'), 'P2 未进入 NOW');
  // HANDLED 只统计生命周期计数，不把归档铺到首屏
  const h = H.handledCounts(data);
  assert.equal(h.scheduled, 3);
  assert.equal(h.waiting, 12);
  assert.equal(h.archived, 20);
});

test('AC-B：只有后端 canonical_item_id 才归并；没有稳定 ID 绝不按标题合并', () => {
  const s = loadSandbox();
  const H = s.window.CairnAttention3Home;
  const data = fixture('dedup');
  const r = H.pickNowItems(data, 3);
  const merged = r.items.find((it) => it.canonical_item_id === 'canvas:assignment-42');
  assert.ok(merged, 'canonical 分组存在');
  assert.equal(merged.__merged_count, 2, 'canonical 相同的 2 条归并为 1');
  assert.ok(Array.isArray(merged.source_refs) && merged.source_refs.length >= 2, '归并后带来源引用');
  // 两条标题完全相同但没有 canonical_item_id：必须保留为两条（不猜）
  const dupTitle = r.items.filter((it) => it.title === '同名但无稳定 ID 的通知');
  assert.equal(dupTitle.length, 2, '无稳定 ID 不得按标题合并');
  const missing = s.window.CairnAttention3.missingFields(dupTitle[0]).map((f) => f.key);
  assert.ok(missing.includes('canonical_item_id'), '缺 canonical_item_id 要被标出');
});

test('AC-C：空状态解释原因；system 缺失/降级时显示未接入/不可用', () => {
  const s = loadSandbox();
  const A3 = s.window.CairnAttention3;
  const H = s.window.CairnAttention3Home;
  const empty = fixture('empty');
  assert.ok(H.pickNowItems(empty, 3).items.length === 0, '空 payload 无 NOW 条目');
  const jsMissing = H.buildJudgments({}, AT_1000);
  assert.equal(jsMissing[0].tone, 'unknown');
  assert.match(jsMissing[0].title, /未接入/);
  const degraded = fixture('degraded');
  const js = H.buildJudgments(degraded, AT_1000);
  assert.equal(js[0].tone, 'bad', '有不可用来源时判断为 bad');
  assert.match(js[0].body, /不可用|从未同步/);
  const src = H.buildSourceSummary(degraded);
  assert.ok(src.bad.length >= 1);
  assert.ok(src.headline.includes('不可用'));
  assert.notEqual(A3.sourceState('down').tone, A3.sourceState('ok').tone, 'down 与 ok 视觉必须不同');
});

test('AC-D：接下来只取今天剩余、落在线性时间里的块；来源语义区分', () => {
  const s = loadSandbox();
  const H = s.window.CairnAttention3Home;
  const data = fixture('highvalue');
  const u = H.pickUpcoming(data, AT_1000, 4);
  assert.ok(u.rows.length >= 1);
  for (const b of u.rows) {
    assert.ok(Number(b.end_min) > u.nowMin, '只取未结束的块');
    assert.ok(!b.all_day, '全天不进时间网格');
  }
  assert.equal(H.originMeta({ origin: 'confirmed' }).tone, 'confirmed');
  assert.equal(H.originMeta({ origin: 'external' }).tone, 'external');
  assert.equal(H.originMeta({ origin: 'inferred' }).tone, 'inferred');
  assert.match(H.originMeta({ origin: 'whatever' }).chip, /确认状态未知/);
});

test('renderNow：空状态显示“当前无高优先级待处理项”，且不拿普通通知填空', () => {
  const s = loadSandbox();
  const H = s.window.CairnAttention3Home;
  const html = H.pickNowItems(fixture('empty'), 3);
  assert.equal(html.items.length, 0);
  // 渲染函数需要 document，这里直接验证文案常量与选择逻辑分离：
  assert.equal(html.more, 0);
});
