// 今日优先：对正在运行的 Cairn 主服务做真实 API 契约检查。
// 运行：node tests/today-priority-live.test.mjs

const BASE = String(process.env.CAIRN_BASE_URL || 'http://127.0.0.1:3210').replace(/\/+$/, '');
let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log('  PASS ' + label);
  else {
    failures += 1;
    console.log('  FAIL ' + label + (detail ? ' -- ' + detail : ''));
  }
};

async function json(path, init) {
  const res = await fetch(BASE + path, init);
  const body = await res.json().catch(() => null);
  return { res, body };
}

console.log('today-priority-live.test.mjs');
console.log('  BASE ' + BASE);

const modules = await json('/api/modules');
const mine = modules.body && Array.isArray(modules.body.modules)
  ? modules.body.modules.find((m) => m.id === 'today-priority') : null;
ok('GET /api/modules 真实发现 today-priority',
  modules.res.ok && !!mine && !mine.error,
  JSON.stringify(mine && mine.error));
ok('模块由主服务声明为 today gadget',
  !!mine && mine.kind === 'gadget' && mine.mount_into === 'today'
  && mine.entry && mine.entry.view === 'view.js');

const priority = await json('/api/priority');
ok('GET /api/priority 符合 priority.v1',
  priority.res.ok && priority.body.schema === 'priority.v1'
  && Array.isArray(priority.body.ranked) && priority.body.counts);

const recommended = await json('/api/recommended');
ok('GET /api/recommended 返回 items / counts / total',
  recommended.res.ok && Array.isArray(recommended.body.items)
  && recommended.body.counts && Number.isFinite(Number(recommended.body.total)));

const morning = await json('/api/digest?kind=morning');
const evening = await json('/api/digest?kind=evening');
ok('两种 GET /api/digest 返回 digest.v1 brief 与 generated_at',
  morning.res.ok && morning.body.schema === 'digest.v1'
  && morning.body.brief && morning.body.brief.generated_at
  && evening.res.ok && evening.body.schema === 'digest.v1'
  && evening.body.brief && evening.body.brief.generated_at);

const state = await json('/api/state');
ok('GET /api/state 提供 notifications / insights.tasks / student_view.undone',
  state.res.ok && Array.isArray(state.body.notifications)
  && state.body.insights && state.body.insights.tasks
  && state.body.student_view && Array.isArray(state.body.student_view.undone));

const started = Date.now();
const probe = await json('/api/capabilities/invoke', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ id: 'uos.read', input: { view: 'task_supervision', limit: 3 } }),
});
const elapsed = Date.now() - started;
const out = probe.body && probe.body.output;
ok('POST /api/capabilities/invoke(uos.read, task_supervision) 返回真实契约',
  probe.res.ok && out && out.ok === true && out.os_available === true
  && out.data && out.data.schema === 'uos.integration.task_supervision.v1'
  && out.data.supervision && out.data.supervision.schema === 'uos.task_supervision.v1'
  && out.data.supervision.data && Array.isArray(out.data.supervision.data.rows));
ok('任务监督在合理预算内返回', elapsed < 20000, elapsed + 'ms');

const html = await fetch(BASE + '/?today-priority-live=1');
const text = await html.text();
ok('主首页仍加载助理与 Display Layer 资源',
  html.ok && text.includes('/uos-assistant.js?v=20261031a')
  && text.includes('/display-layer-2.css') && text.includes('/display-layer-3.css')
  && text.includes('/display-layer-4.css'));
ok('主首页没有替换或移除公共应用脚本',
  text.includes('/app.js') && text.includes('/dashboard-cards.js') && text.includes('/vm-bridge.js'));

console.log(failures === 0 ? 'today-priority-live.test: PASS' : `today-priority-live.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
