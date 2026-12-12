// 通用「公开网页列表」连接器 —— 给**没有 RSS**的公告页用（例如 SJTU 教务处）。
//
// 为什么需要它：RSS 覆盖不到很多高校公告页（实测 SJTU 教务处/主页/新闻/浦江学院都返回
// 纯 HTML、没有 feed）。它做的事很小：GET 一个列表页 → 抽出「标题 + 链接（+ 邻近日期）」→
// 变成平台条目。**配置驱动、零依赖、不爬整站**（只抓你给的那一个网址）。
//
// 提取规则（对着 SJTU 教务处实测出来的形状）：
//   <a href="info/1257/129061.htm">关于开展…的通知</a> … <div class="bottom-date">2026-10-10</div>
// 即：**认「链接后面不远处有日期」的那些 <a>** —— 这一条同时把导航栏里的无日期链接滤掉。
//
// 2026-10-15 补的一条回退（对着交大院系站实测）：很多院系页的列表**服务端渲染但不写日期**
//（例：溥渊未来技术学院 `<li class="news n1"><div class="news_title"><a href="/announcement/1197">…`）。
// 这种页面上"链接+日期"一条都抽不到，但列表本身是好的。于是：**第一遍一条都没抽到时**，
// 才回退到"按列表块抽" —— 只认 class/id 里带 list/news/article/post/item/notice/announce 的
// `<li>` / `<article>` / `<tr>` 块，日期有就带上（块里或链接里都行），没有就留空。
// 两遍都抽不到才算这个页面不能用。

export const meta = {
  id: 'webpage',
  name: '公开网页列表（公告页）',
  icon: '📄',
  notify: true,                      // 抓来的公告进「通知」，与邮箱/Canvas/RSS 行为一致
  description: '贴一个**公开的公告列表页**网址（没有 RSS 也能用）：抽出标题+链接+日期。只抓这一个页面，不爬整站。',
  fields: [
    { key: 'url', label: '公告列表页网址', type: 'text', required: true, placeholder: 'https://jwc.sjtu.edu.cn/' },
    { key: 'base_url', label: '相对链接的基准网址（留空=用上面的网址）', type: 'text', required: false, placeholder: 'https://jwc.sjtu.edu.cn/' },
    { key: 'label', label: '给这个源的短名字（可选）', type: 'text', required: false, placeholder: '如：交大教务处' },
    { key: 'trust', label: '权威等级 official/verified/unknown/low（默认 unknown）', type: 'text', required: false, placeholder: 'official' },
    { key: 'since_days', label: '只看最近 N 天（默认 60）', type: 'text', required: false, placeholder: '60' },
    { key: 'max_results', label: '每次最多收几条（默认 30）', type: 'text', required: false, placeholder: '30' },
    { key: 'include', label: '只要标题含这些词（逗号分隔，可留空）', type: 'text', required: false, placeholder: '报名, 考试' },
    { key: 'exclude', label: '排除标题含这些词（逗号分隔，可留空）', type: 'text', required: false, placeholder: '讲座, 招聘' },
  ],
};

const DAY = 86400000;
const splitList = (v) => String(v || '').split(/[,，;；]+/).map((s) => s.trim()).filter(Boolean);

/** 容错解码：先按 UTF-8，若出现大量替换字符再退回 GBK（很多老公告页是 GBK）。 */
export function decodeBody(buf) {
  let text = new TextDecoder('utf-8').decode(buf);
  if ((text.match(/\uFFFD/g) || []).length > 20) {
    try { text = new TextDecoder('gbk').decode(buf); } catch { /* 保持 utf-8 */ }
  }
  return text;
}

const pad = (n) => String(n).padStart(2, '0');

/**
 * 日期识别：三种写法，按顺序试，**并校验取值范围**（年 2000–2100、月 1–12、日 1–31）。
 * 校验很关键：`2026-2027-1学期` 这种，宽松规则会把它锯成"2026-20"或"2027-1"。
 */
const DATE_PATTERNS = [
  { re: /(20\d\d)\s?[-./年]\s?(\d{1,2})\s?[-./月]\s?(\d{1,2})/, y: 1, m: 2, d: 3 },                 // 2026-10-10 / 2026年10月10日
  { re: /(\d{1,2})\s*<\/[a-z]+>\s*<[a-z]+[^>]*>\s*(20\d\d)[-./](\d{1,2})/i, y: 2, m: 3, d: 1 },    // <strong>20</strong><em>2026-09</em>（日 + 年月）
  { re: /(\d{1,2})\.(\d{1,2})\s*<\/[a-z]+>\s*<[a-z]+[^>]*>\s*[^0-9]{0,12}(20\d\d)/i, y: 3, m: 1, d: 2 },   // <span>07.07</span><em>/ / 2026</em>（月.日 + 年）
];

/** 从一段文字里取一个 yyyy-mm-dd（取不到给空串）。 */
function pickDay(text) {
  const s = String(text || '');
  for (const p of DATE_PATTERNS) {
    const m = s.match(p.re);
    if (!m) continue;
    const y = Number(m[p.y]);
    const mo = Number(m[p.m]);
    const d = Number(m[p.d]);
    if (!(y >= 2000 && y <= 2100) || mo < 1 || mo > 12 || d < 1 || d > 31) continue;
    return `${y}-${pad(mo)}-${pad(d)}`;
  }
  return '';
}

/**
 * 回退用：块本身的 class/id 得像"列表项"才认（挡住导航/页脚）。
 * 按**词元**匹配（开头或结尾），不能只做子串 —— 否则 `sub-item` 这种导航会被误当成列表项。
 */
const LIST_TOKEN_RE = /^(list|news|article|post|notice|announce|entry)|(list|news|article|post|notice|announce|entry)\d*$/i;
const isListBlock = (cls) => String(cls || '').split(/\s+/).some((t) => t && LIST_TOKEN_RE.test(t));

/** 回退轮：列表块里没有日期的页面（交大很多院系页都是这样）。 */
function undatedListItems(text) {
  const found = [];
  for (const m of text.matchAll(/<(li|article|tr)\b([^>]*)>([\s\S]*?)<\/\1>/gi)) {
    const cls = (String(m[2] || '').match(/(?:class|id)\s*=\s*["']([^"']*)["']/i) || [])[1] || '';
    if (!isListBlock(cls)) continue;
    const inner = m[3];
    for (const a of inner.matchAll(/<a\b[^>]*href=["']([^"']+)["'][^>]*>([\s\S]{0,160}?)<\/a>/gi)) {
      const href = String(a[1] || '').trim();
      const title = titleOf(a[2]);
      if (!href || title.length < 6) continue;
      if (/^(javascript:|mailto:|#|tel:)/i.test(href)) continue;
      // 日期可能在块里，也可能就写在链接里（例：WordPress 的 /2026-10-13/164878/）
      found.push({ href, title, day: pickDay(inner) || pickDay(href) });
    }
  }
  return found;
}

/**
 * 在一段 HTML 里找「锚点 + 紧邻日期」。
 * 关键点：日期窗口只看到**下一个 <a> 之前**为止 —— 这样导航栏里那些没日期的链接
 * 不会「借用」下面列表第一条的日期（第一版就是这个 bug）。
 */
/** 只由数字和日期符号组成的片段（抽标题时丢掉：那是"日 + 年月"那种日期标记）。 */
const DATEISH_RE = /^[\s\d.\-/年月日:：]+$/;

/** 链接内部 → 干净标题：去标签、丢掉纯日期片段、限长。 */
function titleOf(inner) {
  const text = String(inner || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  const kept = text.split(' ').filter((s) => s && !DATEISH_RE.test(s));
  return (kept.join(' ') || text).slice(0, 120).trim();
}

function candidatesIn(chunk) {
  const found = [];
  // 内容上限放到 900：人工智能学院的链接里有"日期块 + 标题块"（284 字），
  // 新闻区那几条还带图片标记（>400 字）；上限 160 时整个链接直接匹配不上，一条都抽不出来。
  // 懒匹配 + 只到第一个 </a>，所以放宽上限不会跨链接串味。
  const anchors = [...chunk.matchAll(/<a\b[^>]*href=["']([^"']+)["'][^>]*>([\s\S]{0,900}?)<\/a>/gi)];
  for (let i = 0; i < anchors.length; i += 1) {
    const m = anchors[i];
    const href = String(m[1] || '').trim();
    const title = titleOf(m[2]);
    if (!href || !title || title.length < 4) continue;
    if (/^(javascript:|mailto:|#|tel:)/i.test(href)) continue;
    const inner = m[2];
    const from = m.index + m[0].length;
    const until = i + 1 < anchors.length ? anchors[i + 1].index : chunk.length;
    const window = chunk.slice(from, Math.min(until, from + 400));
    // 日期可能在链接**里面**（人工智能学院那种：`…<strong>20</strong><em>2026-09</em>…`），
    // 也可能在链接后面不远处（教务处那种）。两处都看。
    const day = pickDay(inner) || pickDay(window);
    if (!day) continue;
    found.push({ href, title, day });
  }
  return found;
}

/**
 * 纯函数：从列表页 HTML 抽出条目。**不联网**，方便离线测试。
 * 先按 <li> 切块（一个列表项 = 一条公告，日期通常在同一块里）；页面没有 <li> 时
 * 退化成整页扫描 + 「下一个 <a> 之前」的日期窗口。
 * @returns {{items: object[], raw: object}}
 */
export function extractItems(html, { baseUrl = '', sinceDays = 60, maxResults = 30, include = [], exclude = [], now = Date.now(), trust = 'unknown' } = {}) {
  const text = String(html || '');
  const blocks = [...text.matchAll(/<li\b[^>]*>([\s\S]*?)<\/li>/gi)];
  const dated = blocks.length
    ? blocks.flatMap((b) => candidatesIn(b[1]))
    : candidatesIn(text);
  let found = dated;
  let mode = 'dated';
  if (!dated.length) { found = undatedListItems(text); mode = 'list'; }
  const out = [];
  const seen = new Set();
  const seenTitles = new Map();   // 同一条公告在首页/轮播里会出现两次（URL 不同）→ 只留最新的那条
  for (const c of found) {
    const { href, title, day } = c;
    let url = href;
    try { url = new URL(href, baseUrl || undefined).href; } catch { /* 相对链接且无基准就保留原样 */ }
    if (seen.has(url)) continue;
    const dup = seenTitles.get(title);
    if (dup && dup.day >= day) continue;      // 已经收过更新的一条
    if (dup) out.splice(out.indexOf(dup.item), 1);
    if (include.length && !include.some((w) => title.includes(w))) continue;
    if (exclude.length && exclude.some((w) => title.includes(w))) continue;
    if (day) {
      const age = (now - new Date(`${day}T00:00:00+08:00`).getTime()) / DAY;
      if (Number.isFinite(age) && age > sinceDays) continue;
    }
    seen.add(url);
    const row = {
      kind: 'reminder',
      external_id: url,
      title,
      url,
      due_at: null,
      start_at: null,
      end_at: null,
      notes: day ? `发布于 ${day}` : '来自列表页（该页没有写发布日期）',
      payload: { from: 'webpage', published_at: day || null, authority: trust },
    };
    seenTitles.set(title, { day, item: row });
    out.push(row);
  }
  out.sort((a, b) => String((b.payload || {}).published_at || '').localeCompare(String((a.payload || {}).published_at || '')));
  const kept = out.slice(0, Math.max(1, Number(maxResults) || 30));
  return { items: kept, raw: { found: out.length, kept: kept.length, mode } };
}

async function fetchText(url, timeoutMs = 30000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      signal: controller.signal,
      redirect: 'follow',
      headers: {
        'User-Agent': 'Mozilla/5.0 (compatible; Cairn/1.0; personal notice reader)',
        Accept: 'text/html,application/xhtml+xml,*/*',
      },
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return decodeBody(new Uint8Array(await res.arrayBuffer()));
  } catch (e) {
    if (e?.name === 'AbortError') throw new Error('aborted（等满 30 秒还没响应）');
    const code = e?.cause?.code || e?.code || '';
    if (code) throw new Error(`${code}: 无法连接 ${url}`);
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

/** 抓一个公告页并转成平台条目。config 见上面的 fields。 */
export async function fetchAll(config = {}) {
  const url = String(config.url || '').trim();
  if (!url) throw new Error('缺少公告页网址');
  if (!/^https?:\/\//i.test(url)) throw new Error('网址要以 http:// 或 https:// 开头');
  const html = await fetchText(url);
  const { items, raw } = extractItems(html, {
    baseUrl: String(config.base_url || '').trim() || url,
    sinceDays: Number(config.since_days) || 60,
    maxResults: Number(config.max_results) || 30,
    include: splitList(config.include),
    exclude: splitList(config.exclude),
    trust: String(config.trust || 'unknown').trim() || 'unknown',
  });
  if (!items.length) {
    throw new Error('这个页面没抽出条目（可能是 JS 渲染，或结构不一样）。可以换一个列表页网址再试。');
  }
  const label = String(config.label || '').trim();
  if (label) { for (const it of items) it.title = `${label}: ${it.title}`; }
  return { items, raw: { ...raw, url } };
}

/** 离线示例：没网也能在「示例演示」里看到效果。 */
export function fromSample(now = Date.now()) {
  const dayAgo = (days) => new Date(now - days * 86_400_000).toISOString().slice(0, 10);
  const html = `<ul class="bottom-ul">
    <li><div><a href="info/1257/129061.htm">关于开展重点课程立项申报工作的通知</a></div><div class="bottom-date">${dayAgo(1)}</div></li>
    <li><div><a href="info/1222/129051.htm">关于大学物理（荣誉）课程选拔测试考场安排的通知</a></div><div class="bottom-date">${dayAgo(3)}</div></li>
    <li><div><a href="info/1257/129001.htm">关于全国大学英语四、六级考试报名的通知</a></div><div class="bottom-date">${dayAgo(5)}</div></li>
    <li><div><a href="info/1257/128900.htm">关于XX讲座的通知</a></div><div class="bottom-date">${dayAgo(8)}</div></li>
  </ul>`;
  const { items, raw } = extractItems(html, { baseUrl: 'https://jwc.sjtu.edu.cn/', now });
  for (const it of items) it.title = `示例公告: ${it.title}`;
  return { items, raw: { ...raw, demo: true } };
}
