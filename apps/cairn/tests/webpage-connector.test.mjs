// 通用「公开网页列表」连接器测试（离线为主 + 一个本地假站点）。
//
//   node tests/webpage-connector.test.mjs
//
// 验证：注册与描述符 / 纯提取（导航链接被日期条件滤掉、相对链接转绝对、包含排除、
// 时间窗、上限、按日期排序）/ 本地端到端 / 出错说人话 / 离线示例。
import { createServer } from 'node:http';

import { getConnector, listConnectorMeta, normalizeForStore } from '../lib/connectors/index.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('webpage-connector.test.mjs');

const conn = getConnector('webpage');
ok('webpage 连接器已注册', !!conn && typeof conn.fetchAll === 'function' && typeof conn.fromSample === 'function');
ok('出现在数据源清单里', listConnectorMeta().some((m) => m.id === 'webpage'));
ok('meta 声明了「进通知」', conn.meta.notify === true);
ok('必填字段只有网址', conn.meta.fields.filter((f) => f.required).map((f) => f.key).join(',') === 'url');

// ---------- 纯提取：对着 SJTU 教务处实测出来的形状 ----------
const NOW = new Date('2026-10-15T00:00:00+08:00').getTime();
const HTML = `<html><body>
  <nav><a href="../bmsz/jwcjs.htm">部门设置</a> <a href="/index.htm">首页</a></nav>
  <ul class="bottom-ul">
    <li><a href="info/1257/129061.htm">关于开展2026年度上海高校市级重点课程立项申报工作的通知</a><div class="bottom-date">2026-10-10</div></li>
    <li><a href="info/1222/129051.htm">关于大学物理（荣誉）课程选拔测试考场安排的通知</a><div class="bottom-date">2026-10-10</div></li>
    <li><a href="https://jwc.sjtu.edu.cn/info/1257/129001.htm">关于2026年12月全国大学英语四、六级考试报名的通知</a><div class="bottom-date">2026-10-08</div></li>
    <li><a href="info/1257/128000.htm">很久以前的旧通知</a><div class="bottom-date">2020-01-01</div></li>
  </ul></body></html>`;

const ex = conn.extractItems(HTML, { baseUrl: 'https://jwc.sjtu.edu.cn/', sinceDays: 60, now: NOW });
ok('抽出 3 条（导航无日期被滤掉、旧通知被时间窗滤掉）', ex.items.length === 3, String(ex.items.length));
ok('导航链接不在结果里', !ex.items.some((i) => i.title === '部门设置' || i.title === '首页'));
ok('相对链接转成了绝对链接',
  ex.items.some((i) => i.url === 'https://jwc.sjtu.edu.cn/info/1257/129061.htm'));
ok('条目形状符合平台要求',
  ex.items.every((i) => i.kind && i.title && i.external_id && typeof i.notes === 'string'));
ok('日期进了 payload 与 notes',
  ex.items.some((i) => (i.payload || {}).published_at === '2026-10-10' && i.notes.includes('2026-10-10')));
ok('按发布日期倒序', ex.items[0].payload.published_at === '2026-10-10');
ok('示例能被 normalizeForStore 接受', ex.items.every((i) => normalizeForStore(i, 'webpage').kind === 'reminder'));

const inc = conn.extractItems(HTML, { baseUrl: 'https://jwc.sjtu.edu.cn/', sinceDays: 60, include: ['报名'], now: NOW });
ok('包含词生效', inc.items.length === 1 && inc.items[0].title.includes('四、六级考试报名'));
const exc = conn.extractItems(HTML, { baseUrl: 'https://jwc.sjtu.edu.cn/', sinceDays: 60, exclude: ['物理'], now: NOW });
ok('排除词生效', exc.items.length === 2 && !exc.items.some((i) => i.title.includes('物理')));
const cap = conn.extractItems(HTML, { baseUrl: 'https://jwc.sjtu.edu.cn/', sinceDays: 60, maxResults: 1, now: NOW });
ok('上限生效', cap.items.length === 1);

// 同一条公告在首页 + 轮播里出现两次（URL 不同、日期不同）时，只留最新的那条 ——
// 否则同步一次就给「通知」页灌两条一模一样的。
const DUP_HTML = `<ul>
  <li><a href="info/1/a.htm">关于开展重点课程立项申报工作的通知</a><div class="bottom-date">2026-10-10</div></li>
  <li><a href="info/1/b.htm">关于开展重点课程立项申报工作的通知</a><div class="bottom-date">2026-10-12</div></li>
</ul>`;
const dup = conn.extractItems(DUP_HTML, { baseUrl: 'https://jwc.sjtu.edu.cn/', sinceDays: 60, now: NOW });
ok('同名公告只留一条（按标题去重）', dup.items.length === 1, String(dup.items.length));
ok('留下的是更新的那条日期', dup.items[0].payload.published_at === '2026-10-12', dup.items[0].payload.published_at);

// 人工智能学院（SAI）那种结构：日期在链接**内部**、而且是「日 + 年月」拆成两个标签，
// 标题还包在 <div class="h3"> 里（整个 <a> 有 280+ 字符）。
const SAI_HTML = `<ul>
  <li> <a href="/cn/show/525" target="_blank" class="pd">
      <div class="em"><div class="npd"><strong>20</strong><em>2026-09</em></div></div>
      <div class="h3">2027年人工智能学院招收推免生综合考核实施细则</div></a> </li>
  <li> <a href="/cn/show/523" target="_blank" class="pd">
      <div class="em"><div class="npd"><strong>08</strong><em>2026-09</em></div></div>
      <div class="h3">上海交通大学人工智能学院2027年接收推荐免试研究生（含直博生）预推免办法</div></a> </li>
</ul>`;
const sai = conn.extractItems(SAI_HTML, { baseUrl: 'https://sai.sjtu.edu.cn/', sinceDays: 120, now: NOW });
ok('SAI 形态：链接内部带日期也能抽出来', sai.items.length === 2, String(sai.items.length));
ok('SAI 形态：日期认成"日 + 年月"', sai.items.every((i) => i.payload.published_at.startsWith('2026-09-')), JSON.stringify(sai.items.map((i) => i.payload.published_at)));
ok('SAI 形态：标题里不带日期残渣',
  sai.items[0].title === '2027年人工智能学院招收推免生综合考核实施细则', sai.items[0].title);
ok('SAI 形态：抽到的是有日期那一遍（不是回退）', sai.raw.mode === 'dated', sai.raw.mode);

// 回退轮：列表服务端渲染但**不写日期**（溥渊/院系页那种）——第一遍一条都抽不到时才启用
const NO_DATE_HTML = `<div class="nav wp-navi"><ul>
    <li class="sub-item i1-1"><a class="sub-link" href="/about/team">领导团队</a></li>
    <li class="links i3"><a href="/en">English</a></li>
  </ul></div>
  <div class="artlist"><ul class="news_list list2">
    <li class="news n1 "><div class="news_title yh"><a href='/announcement/1197'>溥渊未来技术学院2027年接收推荐免试研究生报名通知</a></div></li>
    <li class="news n2 "><div class="news_title yh"><a href='/announcement/1185'>助教招募 | 2026-2027-1学期本科生课程助教</a></div></li>
  </ul></div>`;
const nodate = conn.extractItems(NO_DATE_HTML, { baseUrl: 'https://gift.sjtu.edu.cn/develop/announcements', sinceDays: 60, now: NOW });
ok('无日期列表：回退轮能抽出条目', nodate.items.length === 2, String(nodate.items.length));
ok('无日期列表：标记为回退轮（raw.mode=list）', nodate.raw.mode === 'list', nodate.raw.mode);
ok('无日期列表：导航（sub-item / links）没被当成条目',
  !nodate.items.some((i) => i.title === '领导团队' || i.title === 'English'), JSON.stringify(nodate.items.map((i) => i.title)));
ok('无日期列表：没有日期时如实留空，不编一个', nodate.items.every((i) => i.payload.published_at === null));
ok('无日期列表：也补一句人话在 notes 里', nodate.items.every((i) => i.notes.includes('没有写发布日期')));

// ---------- 离线示例 ----------
const sample = conn.fromSample(NOW);
ok('示例能产出条目', sample.items.length >= 3, String(sample.items.length));
ok('示例标题带前缀', sample.items[0].title.startsWith('示例公告:'), sample.items[0].title);

// ---------- 本地假站点：端到端 ----------
const liveNow = Date.now();
const dayFrom = (days) => new Date(liveNow - days * 86_400_000).toISOString().slice(0, 10);
const LIVE_HTML = HTML
  .replaceAll('2026-10-10', dayFrom(2))
  .replaceAll('2026-10-08', dayFrom(4))
  .replace('2020-01-01', dayFrom(365));
const server = createServer((req, res) => {
  if (req.url === '/list.htm') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(LIVE_HTML);
  }
  if (req.url === '/plain.htm') {
    res.writeHead(200, { 'Content-Type': 'text/html' });
    return res.end('<html><body><p>没有列表</p></body></html>');
  }
  res.writeHead(404); res.end('nope');
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;

const got = await conn.fetchAll({ url: `${base}/list.htm`, base_url: `${base}/`, label: '交大教务处', since_days: '60', max_results: '10' });
ok('端到端抓到条目', got.items.length === 3, String(got.items.length));
ok('标题带上短名前缀', got.items[0].title.startsWith('交大教务处: '), got.items[0].title);
ok('raw 带统计', got.raw.found >= 3 && got.raw.kept === 3, JSON.stringify(got.raw));

const cases = [
  [{}, '缺少公告页网址'],
  [{ url: 'ftp://x/y' }, 'http'],
  [{ url: `${base}/missing.htm` }, 'HTTP 404'],
  [{ url: `${base}/plain.htm` }, '没抽出条目'],
];
for (const [cfg, expect] of cases) {
  let msg = '';
  try { await conn.fetchAll(cfg); } catch (e) { msg = e.message; }
  ok(`错误提示包含「${expect}」`, msg.includes(expect), msg);
}

server.close();
console.log('');
console.log(failures === 0 ? 'webpage-connector.test: PASS' : `webpage-connector.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
