// display-layer-4-home.test.mjs —— L4 首页控制器纯函数测试
// 覆盖：NOW 选择/上限/仅 canonical 合并、观察事件按稳定引用挂载、upcoming 过滤、来源语义。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const ROOT = dirname(fileURLToPath(import.meta.url));
const PUBLIC = join(ROOT, '..', 'public');
function sandbox() {
  const s = {
    console: { log(){}, warn(){}, error(){}, info(){} },
    setTimeout, clearTimeout, setInterval: () => 0, clearInterval(){},
    AbortController, fetch: async () => { throw new Error('no network'); },
    localStorage: { getItem: () => null, setItem(){} },
    document: { getElementById: () => null, querySelector: () => null, addEventListener(){}, visibilityState: 'visible', createElement: () => ({ style:{}, classList:{add(){},toggle(){}} }) },
    window: null,
  };
  s.window = s; s.globalThis = s;
  vm.createContext(s);
  vm.runInContext(readFileSync(join(PUBLIC,'attention-contract.js'),'utf8'), s, {filename:'attention-contract.js'});
  vm.runInContext(readFileSync(join(PUBLIC,'attention-band.js'),'utf8'), s, {filename:'attention-band.js'});
  return s.window.CairnHome4;
}
const H = sandbox();
const now = new Date(2026,9,27,10,0,0).getTime();
const ids={a:'11111111-1111-1111-1111-111111111111',b:'22222222-2222-2222-2222-222222222222',c:'33333333-3333-3333-3333-333333333333',d:'44444444-4444-4444-4444-444444444444'};
const task = (id, tier, extra={}) => Object.assign({
  id:'task:'+id, ref_kind:'task', ref_id:id, tier, title:'任务 '+id, why:'为什么 '+id,
  due_at:'2026-10-28', days_left:1, source:'fixture', authority:'cairn', confidence:null,
  canonical_item_id:null, related_task_ref:null, source_refs:['cairn:task:'+id], evidence_refs:[],
  action_required:false, why_now:'', next_action:'open_task', last_changed_at:now, reasons:[],
}, extra);
const baseData = {
  now:{ total:4, items:[
    task(ids.a,'p0'), task(ids.b,'p1'),
    task(ids.c,'p0',{canonical_item_id:'canvas:1', source_refs:['cairn:task:'+ids.c]}),
    task(ids.d,'p2'),
  ]},
  observations:{ total:2, items:[
    {id:'obs1', canonical_item_id:'canvas:1', related_task_ref:'ext:cairn:task:'+ids.c, summary:'Assignment 4 状态变化', change_type:'status_changed', source:'cairn:canvas', observed_at:'2026-10-27T01:00:00+00:00', status:'ACTIONABLE', evidence_refs:['ev1']},
    {id:'obs2', canonical_item_id:'canvas:1', related_task_ref:'ext:cairn:task:'+ids.c, summary:'文件被修改', change_type:'file_modified', source:'filesystem', observed_at:'2026-10-27T01:10:00+00:00', status:'ACTIONABLE', evidence_refs:['ev2'], source_refs:['ext:cairn:task:'+ids.c]},
  ]},
  today:{ blocks:[
    {start_min:400,end_min:420,title:'已结束',origin:'external'},
    {start_min:660,end_min:700,title:'英语课',origin:'external'},
    {start_min:720,end_min:780,title:'组会',origin:'confirmed'},
    {start_min:840,end_min:900,title:'建议复习',origin:'inferred'},
    {start_min:0,end_min:0,title:'全天',all_day:true,origin:'external'},
  ], all_day:1, conflicts:0, undated_count:5 },
  counts:{ undated:5, inbox_active:3 },
};
test('NOW 只收 P0/P1（最多 2），P2 不出现', () => {
  const r = H.pickNowItems(baseData, 2);
  assert.equal(r.items.length, 2);
  assert.ok(r.items.every(it => ['p0','p1'].includes(it.tier)));
  assert.equal(r.total, 3);
  assert.equal(r.more, 1);
});
test('观察事件只按稳定引用（related_task_ref/source_refs）挂载，不按标题猜', () => {
  const r = H.pickNowItems(baseData, 3);
  const c = r.items.find(it => it.ref_id === ids.c);
  assert.ok(c.__events.length >= 2, '同一任务的观察事件应挂到主卡片');
  const a = r.items.find(it => it.ref_id === ids.a);
  assert.equal(a.__events.length, 0, '无关任务不挂事件');
});
test('只有 canonical_item_id 相同才合并为一张卡', () => {
  const d = JSON.parse(JSON.stringify(baseData));
  d.now.items = [task(ids.a,'p0',{canonical_item_id:'same:1'}), task(ids.b,'p1',{canonical_item_id:'same:1'})];
  const r = H.pickNowItems(d, 3);
  assert.equal(r.items.length, 1);
  assert.equal(r.items[0].__merged_count, 2);
  const d2 = JSON.parse(JSON.stringify(baseData));
  d2.now.items = [task(ids.a,'p0',{title:'同名'}), task(ids.b,'p1',{title:'同名'})];
  assert.equal(H.pickNowItems(d2, 3).items.length, 2, '没有稳定 ID 不按标题合并');
});
test('upcoming 只取未结束、非全天，最多 3 条', () => {
  const u = H.pickUpcoming(baseData, now, 3);
  assert.equal(u.rows.length, 3);
  assert.ok(u.rows.every(b => !b.all_day && b.end_min > u.nowMin));
  assert.equal(u.allDay, 1);
  assert.equal(u.undated, 5);
});
test('来源语义：confirmed/external/inferred/未知', () => {
  assert.equal(H.originMeta({origin:'confirmed'}).tone, 'confirmed');
  assert.equal(H.originMeta({origin:'external'}).tone, 'external');
  assert.equal(H.originMeta({origin:'inferred'}).chip, '系统建议 · 未确认');
  assert.match(H.originMeta({origin:'weird'}).chip, /确认状态未知/);
});
