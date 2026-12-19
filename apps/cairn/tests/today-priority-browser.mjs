// 真实浏览器验收：Chrome headless + Chrome DevTools Protocol，不依赖 Playwright。
// 运行前主服务必须已在 CAIRN_BASE_URL（默认 http://127.0.0.1:3210）运行。

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const BASE = String(process.env.CAIRN_BASE_URL || 'http://127.0.0.1:3210').replace(/\/+$/, '');
const REQUESTED_PORT = Number(process.env.CDP_PORT || 0);
const STAMP = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
const OUT = join(ROOT, 'work', 'evidence', 'today-priority-browser-' + STAMP);
const PROFILE = join(OUT, 'profile');
mkdirSync(PROFILE, { recursive: true });

let failures = 0;
const results = [];
const ok = (label, cond, detail = '') => {
  const pass = !!cond;
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log((pass ? '  PASS ' : '  FAIL ') + label + (!pass && detail ? ' -- ' + detail : ''));
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browserLog = [];
const browser = spawn(CHROME, [
  '--headless=new',
  '--disable-gpu',
  '--no-first-run',
  '--no-default-browser-check',
  '--disable-background-networking',
  '--remote-debugging-address=127.0.0.1',
  '--remote-debugging-port=' + REQUESTED_PORT,
  '--user-data-dir=' + PROFILE,
  '--window-size=1600,1000',
  'about:blank',
], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
browser.stdout.on('data', (chunk) => browserLog.push(String(chunk)));
browser.stderr.on('data', (chunk) => browserLog.push(String(chunk)));

let debugPort = REQUESTED_PORT;

async function getJson(path) {
  const res = await fetch('http://127.0.0.1:' + debugPort + path);
  if (!res.ok) throw new Error('CDP HTTP ' + res.status);
  return res.json();
}

let targets = null;
for (let i = 0; i < 80; i += 1) {
  try {
    if (!debugPort) {
      const portFile = join(PROFILE, 'DevToolsActivePort');
      if (existsSync(portFile)) {
        const first = readFileSync(portFile, 'utf8').split(/\r?\n/)[0];
        const parsed = Number(first);
        if (Number.isFinite(parsed) && parsed > 0) debugPort = parsed;
      }
    }
    if (!debugPort) throw new Error('debug port pending');
    targets = await getJson('/json/list');
    if (targets.some((t) => t.type === 'page')) break;
  } catch { /* 浏览器还在启动 */ }
  await sleep(100);
}
if (!targets) {
  if (!browser.killed) browser.kill();
  throw new Error('无法连接 Chrome DevTools\n' + browserLog.join('').slice(-4000));
}
const target = targets.find((t) => t.type === 'page');
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, { once: true });
  socket.addEventListener('error', reject, { once: true });
});

let nextId = 1;
const pending = new Map();
const exceptions = [];
socket.addEventListener('message', (event) => {
  const msg = JSON.parse(String(event.data));
  if (msg.id && pending.has(msg.id)) {
    const { resolve, reject } = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.error) reject(new Error(msg.error.message));
    else resolve(msg.result);
  } else if (msg.method === 'Runtime.exceptionThrown') {
    exceptions.push(msg.params && msg.params.exceptionDetails
      && msg.params.exceptionDetails.text || 'Runtime exception');
  }
});

function call(method, params = {}) {
  const id = nextId;
  nextId += 1;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const out = await call('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
    userGesture: true,
  });
  if (out.exceptionDetails) {
    throw new Error(out.exceptionDetails.text || 'Runtime.evaluate failed');
  }
  return out.result ? out.result.value : undefined;
}

async function waitFor(expression, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    try {
      last = await evaluate(expression);
      if (last) return last;
    } catch (e) {
      last = String(e);
    }
    await sleep(150);
  }
  throw new Error('等待超时：' + expression + '（最后：' + String(last) + '）');
}

async function navigate(path = '/') {
  await call('Page.navigate', { url: BASE + path });
  await waitFor('document.readyState === "complete"', 20000);
}

async function reload() {
  await call('Page.reload', { ignoreCache: true });
  await sleep(250);
  await waitFor('document.readyState === "complete"', 20000);
}

async function shot(name) {
  const image = await call('Page.captureScreenshot', {
    format: 'png',
    fromSurface: true,
    captureBeyondViewport: false,
  });
  const path = join(OUT, name);
  writeFileSync(path, Buffer.from(image.data, 'base64'));
  return path;
}

async function viewport(width, height) {
  await call('Emulation.setDeviceMetricsOverride', {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: false,
  });
}

const injectedModuleFilter = `(() => {
  const originalFetch = window.fetch.bind(window);
  window.fetch = async function(input, init) {
    const response = await originalFetch(input, init);
    const url = typeof input === 'string' ? input : String(input && input.url || '');
    if (!url.includes('/api/modules') || localStorage.getItem('tp-disable-test') !== '1') return response;
    const data = await response.clone().json();
    data.modules = (data.modules || []).filter((m) => m.id !== 'today-priority');
    return new Response(JSON.stringify(data), {
      status: response.status,
      statusText: response.statusText,
      headers: { 'Content-Type': 'application/json' },
    });
  };
})();`;

try {
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');
  await call('Page.addScriptToEvaluateOnNewDocument', { source: injectedModuleFilter });
  await viewport(1600, 1000);
  await navigate('/?classic=1');

  await waitFor('typeof switchTab === "function"', 15000);
  await waitFor('document.querySelector("#conn-small")?.textContent.trim() !== "未连接"', 20000);
  // 主应用的 DOMContentLoaded 初始化最后会主动回主菜单；等它完全结束再切 TODAY。
  await sleep(3500);
  await evaluate('localStorage.removeItem("tp-disable-test"); switchTab("today"); true');
  await waitFor('document.querySelector("#view-today")?.classList.contains("active")', 10000);
  const layoutState = await evaluate(`({
    todayActive: document.querySelector('#view-today').classList.contains('active'),
    hubActive: document.querySelector('#view-hub').classList.contains('active'),
    todayDisplay: getComputedStyle(document.querySelector('#view-today')).display,
    hubDisplay: getComputedStyle(document.querySelector('#view-hub')).display,
    scrollHeight: document.documentElement.scrollHeight,
    hit: (() => {
      const e = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
      return e ? (e.closest('.view')?.id || e.id || e.className || e.tagName) : '';
    })(),
    moduleRect: (() => {
      const r = document.querySelector('#module-today-priority')?.getBoundingClientRect();
      return r ? { x: r.x, y: r.y, width: r.width, height: r.height } : null;
    })(),
    hubRect: (() => {
      const r = document.querySelector('#view-hub')?.getBoundingClientRect();
      return r ? { x: r.x, y: r.y, width: r.width, height: r.height } : null;
    })(),
    styles: [...document.styleSheets].map((s) => s.href).filter(Boolean)
  })`);
  ok('今日视图实际处于 active 且首页已隐藏',
    layoutState.todayActive && !layoutState.hubActive
    && layoutState.todayDisplay !== 'none' && layoutState.hubDisplay === 'none',
    JSON.stringify(layoutState));
  await waitFor('!!document.querySelector("#module-today-priority #today-priority")', 20000);
  await waitFor('document.querySelectorAll("#module-today-priority").length === 1', 5000);
  await waitFor('!!document.querySelector("#today-priority .tp-tabs")', 20000);

  const mounted = await evaluate(`({
    cards: document.querySelectorAll('#today-priority').length,
    moduleNodes: document.querySelectorAll('#module-today-priority').length,
    bandFlag: window.__todayPriorityBand === true,
    floating: document.querySelectorAll('#uos-conclusion').length,
    firstChild: document.querySelector('#view-today')?.firstElementChild?.id || '',
    layer2: !!document.querySelector('#attention-band'),
    layer4: !!document.querySelector('#attention-band .dl4-home'),
    buttons: document.querySelectorAll('#today-priority button[data-tp-tab]').length,
    roleButtons: document.querySelectorAll('#today-priority [role="button"]').length
  })`);
  ok('模块真实挂载且只出现一次', mounted.moduleNodes === 1 && mounted.cards === 1, JSON.stringify(mounted));
  ok('今日优先位于今日页第一段', mounted.firstChild === 'module-today-priority', mounted.firstChild);
  ok('Gadget 声明结论所有权', mounted.bandFlag === true);
  ok('Gadget 存在时不创建重复浮层', mounted.floating === 0, mounted.floating);
  ok('L2 与 L4 首页仍存在', mounted.layer2 && mounted.layer4, JSON.stringify(mounted));
  ok('页签全部是语义按钮且无 role=button 冒充',
    mounted.buttons >= 4 && mounted.roleButtons === 0, JSON.stringify(mounted));

  await waitFor('!!window.__uosConclusion', 20000);
  const liveConclusion = await evaluate(`({
    ok: window.__uosConclusion.ok === true,
    sourceOk: window.__uosConclusion.data && window.__uosConclusion.data.ok === true,
    view: window.__uosConclusion.data && window.__uosConclusion.data.view,
    floating: document.querySelectorAll('#uos-conclusion').length
  })`);
  ok('助理真实发布 University OS today_summary，且 Gadget 不重复浮层',
    liveConclusion.ok && liveConclusion.sourceOk && liveConclusion.view === 'today_summary'
    && liveConclusion.floating === 0, JSON.stringify(liveConclusion));

  await evaluate(`(() => {
    const payload = { at: Date.now(), ok: true, data: { data: {
      focus: [{ title: '浏览器验收重点', why: '可追溯理由', kind: 'task_due',
        source: 'Cairn', external_id: 'cairn:browser-fixture', days_left: 1,
        confidence: 'HIGH', basis: ['浏览器注入的可验证依据'] }],
      task_sources: { external: { label: 'Cairn 任务（只读）', available: true,
        count: 3, freshness: 'live', queried_at: '2026-10-31T00:00:00Z' } }
    } } };
    window.__uosConclusion = payload;
    document.dispatchEvent(new CustomEvent('cairn:uos-conclusion', { detail: payload }));
    return true;
  })()`);
  await waitFor('!!document.querySelector("#today-priority [data-tp-basis]")', 5000);
  await evaluate('document.querySelector("#today-priority [data-tp-basis]").click(); true');
  await waitFor('!!document.querySelector("#today-priority .tp-basis")', 5000);
  ok('依据可以展开',
    await evaluate('document.querySelector("#today-priority .tp-basis").textContent.includes("可验证依据")'));

  await evaluate('document.querySelector("#today-priority [data-tp-tab=ordinary]").click(); true');
  await waitFor('document.querySelector("#today-priority [data-tp-tab=ordinary]").classList.contains("on")', 5000);
  ok('普通信息页签可交互', true);

  const visualState = await evaluate(`({
    scrollY,
    todayDisplay: getComputedStyle(document.querySelector('#view-today')).display,
    moduleDisplay: getComputedStyle(document.querySelector('#module-today-priority')).display,
    moduleVisibility: getComputedStyle(document.querySelector('#module-today-priority')).visibility,
    moduleInlineDisplay: document.querySelector('#module-today-priority').style.display,
    todayClasses: document.querySelector('#view-today').className,
    moduleMatchesOverride: document.querySelector('#module-today-priority').matches('#view-today.home-v3:not(.home-v3-legacy) > #module-today-priority'),
    moduleParent: document.querySelector('#module-today-priority').parentElement?.id,
    moduleFirst: document.querySelector('#view-today').firstElementChild?.id,
    todayRect: (() => {
      const r = document.querySelector('#view-today').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    })(),
    mainRect: (() => {
      const r = document.querySelector('#main').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    })(),
    appRect: (() => {
      const r = document.querySelector('#app').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    })(),
    moduleRect: (() => {
      const r = document.querySelector('#module-today-priority').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    })(),
    cardRect: (() => {
      const r = document.querySelector('#today-priority').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    })(),
    hit: (() => {
      const e = document.elementFromPoint(innerWidth / 2, 300);
      return e ? (e.closest('.view')?.id || e.id || e.className || e.tagName) : '';
    })()
  })`);
  ok('今日优先在可视区域内且有实际尺寸',
    visualState.moduleRect.width > 0 && visualState.moduleRect.height > 0
    && visualState.moduleRect.y < 1000, JSON.stringify(visualState));

  const desktopShot = await shot('today-priority-desktop-1600.png');
  ok('桌面截图已生成', desktopShot.endsWith('.png'), desktopShot);
  await viewport(720, 1000);
  await evaluate('window.scrollTo(0, 0); true');
  await sleep(300);
  const narrowShot = await shot('today-priority-narrow-720.png');
  ok('窄屏截图已生成', narrowShot.endsWith('.png'), narrowShot);

  await evaluate('document.querySelector("#today-priority [data-tp-go=tasks]").click(); true');
  await waitFor('document.querySelector("#view-tasks")?.classList.contains("active")', 10000);
  ok('查看任务导航可用', true);
  await evaluate('switchTab("today"); true');
  await waitFor('!!document.querySelector("#module-today-priority #today-priority")', 15000);
  ok('离开再返回后模块重新挂载且不重复',
    await evaluate('document.querySelectorAll("#module-today-priority").length === 1'));

  await reload();
  await waitFor('!!document.querySelector("#module-today-priority #today-priority")', 20000);
  ok('整页 reload 后模块恢复且不重复',
    await evaluate('document.querySelectorAll("#module-today-priority").length === 1'));

  await call('Network.setBlockedURLs', { urls: ['*api/recommended*'] });
  await reload();
  await waitFor('!!document.querySelector("#module-today-priority #today-priority")', 20000);
  await waitFor('document.querySelector("#today-priority")?.textContent.includes("读不到 /api/recommended")', 10000);
  const degraded = await evaluate(`({
    sections: document.querySelectorAll('#today-priority .tp-sec').length,
    retry: !!document.querySelector('#today-priority [data-tp-retry]'),
    recommendedError: document.querySelector('#today-priority').textContent.includes('读不到 /api/recommended')
  })`);
  ok('单块失败只降级该块，其余区块继续渲染',
    degraded.recommendedError && degraded.sections >= 4 && degraded.retry, JSON.stringify(degraded));
  await call('Network.setBlockedURLs', { urls: [] });

  await evaluate(`(() => {
    const host = document.createElement('div');
    host.id = 'browser-test-uos-l3';
    document.body.appendChild(host);
    window.__browserL3State = 'loading';
    import('/modules/university-os/view.js?browser-test=' + Date.now()).then((mod) => {
      window.__browserL3State = 'imported';
      return mod.mount(host, { api: window.api, nav: window.switchTab, toast: () => {} });
    }).then(() => {
      window.__browserL3State = 'mounted';
    }).catch((e) => {
      window.__browserL3State = 'error: ' + String(e && e.stack || e);
    });
    return true;
  })()`);
  try {
    await waitFor("document.querySelector('#browser-test-uos-l3')?.getAttribute('data-uos-l3') === '1'", 15000);
  } catch (e) {
    const detail = await evaluate(`({
      state: window.__browserL3State,
      html: document.querySelector('#browser-test-uos-l3')?.innerHTML.slice(0, 500),
      api: typeof window.api
    })`);
    throw new Error(e.message + ' ' + JSON.stringify(detail));
  }
  ok('Display Layer 3 资源仍可真实加载并挂载', true);
  await evaluate('document.querySelector("#browser-test-uos-l3")?.remove(); true');

  await evaluate('localStorage.setItem("tp-disable-test", "1"); switchTab("today"); true');
  await reload();
  await waitFor('typeof switchTab === "function"', 15000);
  await evaluate('switchTab("today"); true');
  await waitFor('!document.querySelector("#module-today-priority")', 10000);
  await waitFor('!!document.querySelector("#uos-conclusion:not(.hidden)")', 20000);
  ok('Gadget 被禁用时旧浮动结论面板仍工作', true);

  await evaluate('document.querySelector("#uos-assist-fold").click(); true');
  await sleep(200);
  const expanded = await evaluate('!document.querySelector("#uos-assistant-panel").classList.contains("folded")');
  await reload();
  await waitFor('!!document.querySelector("#uos-assistant-panel")', 10000);
  const persisted = await evaluate('!document.querySelector("#uos-assistant-panel").classList.contains("folded")');
  ok('助理折叠偏好跨 reload 保留', expanded && persisted, JSON.stringify({ expanded, persisted }));
  await waitFor('!!document.querySelector("#uos-conclusion:not(.hidden)")', 20000);

  const disabledShot = await shot('today-priority-gadget-disabled.png');
  ok('Gadget 禁用态截图已生成', disabledShot.endsWith('.png'), disabledShot);

  writeFileSync(join(OUT, 'dom-assertions.json'), JSON.stringify({
    base: BASE,
    stamp: STAMP,
    results,
    exceptions,
    screenshots: [desktopShot, narrowShot, disabledShot],
  }, null, 2));
  ok('正常主流程无未捕获脚本异常', exceptions.length === 0, exceptions.join(' | '));
} catch (e) {
  failures += 1;
  console.error('BROWSER TEST ERROR: ' + (e && e.stack || e));
  results.push({ label: 'browser test completed', pass: false, detail: String(e && e.message || e) });
  try {
    writeFileSync(join(OUT, 'dom-assertions.json'), JSON.stringify({
      base: BASE,
      stamp: STAMP,
      results,
      exceptions,
      error: String(e && e.stack || e),
    }, null, 2));
  } catch { /* 诊断文件失败不覆盖主错误 */ }
} finally {
  try { socket.close(); } catch { /* 已关闭 */ }
  try { browser.kill(); } catch { /* 已退出 */ }
}

console.log('evidence=' + OUT);
process.exit(failures === 0 ? 0 : 1);
