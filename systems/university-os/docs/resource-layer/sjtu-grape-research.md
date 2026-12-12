# 交大葡萄（pt.sjtu.edu.cn）资源来源研究

> Phase 0（Research only）交付物。每条结论都带证据标签：
> **[OFFICIAL]** 站点自己的页面/文档 ｜ **[THIRD_PARTY]** 第三方资料（NexusPHP、现成工具）
> ｜ **[OBSERVED]** 本机实测（我自己跑的匿名探测，或上一轮会话记录的实测）
> ｜ **[INFERRED]** 我的推断 ｜ **[UNKNOWN]** 还不知道
>
> 实测时间：2026-10-12 ｜ 我自己的匿名探测脚本：`work/grape_probe_ru.py`、`work/grape_probe_endpoints.py`、`work/grape_fetch_public.py`
> ｜ 上一轮会话的实测记录：`2026-10-12/cha/outputs/交大葡萄_账号与可用性核查_2026-10-12.md`
> ｜ 记忆条目：第 270–272 轮
>
> **本文件里不出现任何凭据**（用户名、密码、passkey 都不写）。所有探测都是**匿名**的。

---

## 1 · 定位

葡萄是 University-OS **Resource Layer 的第一个 tracker 类 Provider**。

它的价值不是"多一个下载站"，而是回答这个研究问题的一部分：

> **Personal Agent 能不能在授权与版权边界内，用同一套接口（ResourceProvider）
> 访问"我本来就有权访问"的个人媒体资源？**

所以这一层的成败标准不是"搜到了多少资源"，而是：**它在不能做的时候，会不会如实说"不能"**。

## 2 · 背景

| 项 | 内容 | 证据 |
| --- | --- | --- |
| 站点 | 上海交通大学私有 PT 站（NexusPHP 系） | [OBSERVED]（`/rules.php` 内容形态、`catNNN` 参数、`details.php?id=` 均为 NexusPHP 特征） |
| 账号 | **已有**：`SyntheticUser`（UID 000000），2026-08-08 由 edu 邮箱自助邀请注册 | [OBSERVED·上一轮]（注册验证邮件取证） |
| 登录方式 | **站内用户名 + 密码**；**没有** jAccount / 邮箱 SSO；邮箱只用于注册验证与找回 | [OBSERVED·上一轮] |
| 站点规模 | 种子 154,965 · 总量 3.058 PB · 用户 19,268 | [OBSERVED·上一轮] |
| 本机客户端 | qBittorrent 5.2.3（DHT/PeX/LSD 已按站规关闭，配置已备份） | [OBSERVED·上一轮] |
| tracker | `tracker.sjtu.edu.cn`（202.120.58.156）与 `pt.sjtu.edu.cn/announce.php` 同一台 | [OBSERVED]（我今天实测 `/scrape.php` → 301 到 tracker 主机） |

## 3 · 平台结构

* 前端是**服务端渲染的 PHP 页面**（NexusPHP 的经典形态）：列表在 `torrents.php`、
  详情在 `details.php?id=`、下载在 `download.php?id=`、账号在 `usercp.php`。 [OBSERVED]
* 分类用 `catNNN=1` 参数筛选，分类图标 `pic/catNNN.gif`，`alt` 是中文分类名。 [OBSERVED]
* **匿名访问一律 302 到 `login.php?returnto=<原路径>`**（列表 / 详情 / RSS / 论坛 / 日志 / 上传 / 榜单都是）。
  `index.php` 也重定向到登录页。 [OBSERVED]（今日实测）
* 公开页（不需要登录）：`/rules.php`、`/faq.php`、`/opensearch.xml`、`/takeinvite.php`、`/shoutbox.php`。 [OBSERVED]

## 4 · API 是否存在

| 探测 | 结果 | 证据 |
| --- | --- | --- |
| `/ajax.php` | **404** | [OBSERVED]（今日实测） |
| `/api.php` | **404** | [OBSERVED]（今日实测） |
| `/browse.php`、`/catalog.php`、`/rsstest.php`、`/getusertorrentlist.php` | 404 | [OBSERVED] |
| `/opensearch.xml` | **200**，`text/xml`，公开可读 | [OFFICIAL] |

**结论：没有 JSON API。** [OBSERVED]
唯一的机器可读公开物是 OpenSearch 描述符，它的模板揭示了搜索的 URL 形状：

```xml
<ShortName>Pt.sjtu torrent search </ShortName>
<Url type="text/html" template="https://pt.sjtu.edu.cn/torrents.php?search={searchTerms}"/>
```

⇒ 我们的 `search_url()` 就按这个模板构建（含 `catNNN=1` 筛选），**不自创 URL 形状**。 [OFFICIAL]

### 4.1 登录机制（为什么最终不走"自己登录"这条路）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| 登录形式 | `login.php`，表单 POST 账号密码；**页面上没有 CSRF token** | [OBSERVED]（实测 login.php 的表单字段） |
| 会话 | 服务端 PHP session，靠 cookie 维持（具体 cookie 属性在上一轮的核查文档里，本文不复制） | [OBSERVED·上一轮] |
| 15 分钟不活动机制 | **未实测、口径未公开** —— 构建指令把它列为待查项，我们没有验证它的具体规则 | [UNKNOWN] |
| 注册 | **自由注册已关闭**；交大用户的入口是 `getinvitation.php`（自助邀请），需要**邮箱 + 图形验证码** | [OBSERVED·上一轮] |
| 图片验证码 | 邀请入口有图形验证码（`getcheckcode.php`）；**登录页本身未见验证码** | [OBSERVED·上一轮] |
| 第三方 SSO / OAuth（jaccount 等）| 上一轮检查登录页时**没有找到** SSO / OAuth 入口 | [OBSERVED·上一轮·负结果] |

**推论**：没有 CSRF token 这一点，恰好说明"**用你自己浏览器里的登录态**"比"程序自己带账号密码登录"
更贴近站点的正常使用方式：会话本来就只活在浏览器里，我们不去复制它，而是让浏览器把**页面**交出来。 [INFERRED]

⇒ 因此选定 §9 的 Option A（浏览器 + 本地桥），并把 Option B（credential vault）留在"将来真有正式 API/OAuth 时"再谈。

> 注：桥的"15 分钟新鲜度"是**我们自己的规则**（防止拿一份两天前的页面当现状），**不是**站点那个
> "15 分钟不活动"机制 —— 两者无关，别混。

## 5 · RSS

| 项 | 结论 | 证据 |
| --- | --- | --- |
| `/rss.php`、`/getrss.php`、`/getrss.php?cat435=1` | **需要登录**（302 → login） | [OBSERVED]（今日实测） |
| RSS 内容性质 | **发现型 feed**：给标题/链接，**不含下载链接** | [OBSERVED·上一轮] |
| passkey | 出现在 announce/RSS 相关链接里，**属账号密钥，不可外泄** | [OBSERVED·上一轮] |

⇒ RSS **不能**当下载通道，只能当"新资源提醒"。而且它要登录 ⇒ 仍然回到"会话从哪来"的问题（见 §9）。

## 6 · NexusPHP 结构（我们要解析的东西）

* 列表页：一行一个种子，列序为 **分类 · 标题 · 评论 · 存活时间 · 大小 · 种子 · 下载 · 完成**。 [THIRD_PARTY]
* 标题单元格里**嵌了一张 `<table class="torrentname">`** —— 这会让"按 `<tr>` 切行"的解析把一行劈成两半。 [OBSERVED]
  （我们的解析器改成**以 `details.php?id=` 为锚点切段**，这个坑被 fixture 测试抓到过。）
* 详情页：`<h1>` 是标题，信息表是「标签格 + 数值格」两列（中文标签：大小 / 类型 / 编码 / 音频编码 / 字幕 / 分辨率）。 [OBSERVED]
* 账号页：`usercp.php` 同样是两列表格（等级 / 分享率 / 上传量 / 下载量 / 魔力值 / 邀请 / 加入日期），**没有冒号**。 [OBSERVED]
* 下载：`download.php?id=` 返回 `application/x-bittorrent`（新手测试通过后；实测样本 22.30 MB，`private=1`）。 [OBSERVED·上一轮]

## 7 · 现成工具（先看别人怎么做的，再决定要不要自己写）

| 工具/思路 | 是什么 | 我们怎么用 |
| --- | --- | --- |
| NexusPHP 生态的刮削/辅助脚本 | 大量针对 NexusPHP 的解析器（MoviePilot / PT Helper / 各类浏览器扩展） | **只借鉴结构知识**（列序、字段名）；不引入它们的 HTTP 登录逻辑 |
| 浏览器扩展 + 本地桥 | 让**已登录的浏览器**取页面，再交给本机程序 | **这是我们选的路线**（§9–§10） |
| 直接 HTTP 登录（用户名+密码） | 脚本自己 POST `login.php` | **明确不做**（§11） |
| passkey + tracker announce 读 peer 数 | 用 announce 拿 seeder/leecher | **不写进 Provider**：它会用账号密钥发请求，属"动账号"的动作，且没有真实收益（页面里已有种子/下载数） |

## 8 · Endpoint 清单（今日匿名实测）

| Endpoint | 匿名结果 | 性质 |
| --- | --- | --- |
| `/`、`/index.php` | 302 → login | 需登录 |
| `/login.php` | 200 | **公开**（登录页） |
| `/rules.php`、`/faq.php` | 200 | **公开**（站规 / 常见问题） |
| `/opensearch.xml` | 200 `text/xml` | **公开**（搜索模板） |
| `/takeinvite.php`、`/shoutbox.php` | 200 | 公开 |
| `/torrents.php[...]` | 302 → login | 需登录（**读取目标**） |
| `/details.php?id=N` | 302 → login | 需登录（详情） |
| `/download.php?id=N` | **302 → `/newcomertest.php`** | 需登录；**新手测试门槛先于登录判断**（实测） |
| `/usercp.php`、`/userdetails.php?id=N` | 302 → login | 需登录（账号） |
| `/mybonus.php`、`/messages.php`、`/forums.php`、`/log.php`、`/upload.php`、`/topten.php`、`/comment.php`、`/newcomertest.php` | 302 → login | 需登录 |
| `/scrape.php` | 301 → `http://tracker.sjtu.edu.cn//scrape.php` | tracker 主机 |
| `/ajax.php`、`/api.php`、`/browse.php`、`/catalog.php`、`/rsstest.php`、`/getusertorrentlist.php` | 404 | 不存在 |

> 说明：`/download.php` 匿名时**不是**回登录页而是回新手测试页 —— 这是一个反直觉但已实测的细节，
> 说明站点把"能不能下载"的门槛摆在认证之前。 [OBSERVED]

## 9 · Browser Adapter 设计（Option A：浏览器扩展 + 本地桥）

```
Chrome / Edge（你的登录态）
      ↓  扩展抓取当前页（DOM → HTML）
Local Bridge（本机 127.0.0.1 或一个目录）
      ↓  只读
University-OS → ResourceProvider
```

职责边界（**这就是这一层的安全模型**）：

| 谁 | 做什么 | 不做什么 |
| --- | --- | --- |
| 浏览器扩展 | 在**已登录的页面**上取 HTML、POST 给桥 | 不上传 cookie、不碰密码栏、不代你点"下载" |
| 桥 | 存 `{url, kind, html, captured_at}`，只认新鲜（默认 **15 分钟**） | 不登录、不持有凭据、不发任何外部请求 |
| Provider | 解析 HTML → Resource | 不发请求、不下载、不猜 |

**反面模式（绝不允许）**：`LLM → username/password → 站点`。
本实现里连"密码"这个字段名都不能出现在 Provider 配置里（构造函数会直接报错，有测试）。

## 10 · Local Bridge 设计

| 项 | 设计 | 现状 |
| --- | --- | --- |
| 形态 | 先落地为**一个目录**：`personal/resources/captures/cap_*.json`（扩展/脚本都能写） | ✅ 已实现（`resources/bridge.py`） |
| 传什么 | `kind`（torrents / details / usercp / page）+ `url` + `html` + `captured_at` | ✅ |
| 新鲜度 | 默认 15 分钟；`find(fresh=False)` 可显式放宽（元数据允许 24h 内） | ✅ 有测试 |
| 拒收 | 太短的 HTML（<40 字符）视为抓取失败；未知 kind 直接拒 | ✅ 有测试 |
| 手动入口 | `python run.py resource bridge-ingest --kind torrents --url <U> --file page.html` | ✅（今天就能用，不必等扩展） |
| HTTP 形态 | 下一步：给扩展一个 `POST /capture` 的本机端点（仍只收 HTML） | [UNKNOWN] 未做 |

使用流程（今天可行）：在浏览器里登录葡萄 → 打开搜索页 → **另存为 HTML**（或让扩展抓）
→ `resource bridge-ingest --file 那个.html --url 那个页面地址` → `resource search 关键词`。

## 11 · Security model

| 风险 | 处理 | 实现位置 |
| --- | --- | --- |
| 凭据进入 LLM / prompt / 日志 / 仓库 | Provider **不接受**凭据字段（构造即报错）；桥只收 HTML；审计对 `token/secret/password/授权码` 等键打码 | `sjtu_grape.py` / `bridge.py` / `registry.py` |
| passkey 外泄 | 不读、不存、不打印；`download.php` 也**不代取** | 全层 |
| 会话被误用 | 会话始终在浏览器里；本层没有"登录"这个动作 | 设计约束 |
| 越权抓取 | 只读页面；不做任何写操作（不发帖、不上传、不改账号） | 设计约束 |
| 上一轮遗留的 `work/decrypt_edge_pw.py` | **不使用**（那类脚本会去解浏览器密码库）——留在原目录，本层不引用 | 明确声明 |

## 12 · Account-risk model（账号风险，来自站规 [OFFICIAL]）

| 项 | 站规原文要点 | 对本层的影响 |
| --- | --- | --- |
| 分享率 | 下载量越高要求分享率越高（>20G 需 ≥0.3，逐级升到 >400G 需 ≥0.7），不达标降级、8 天改善期后封号 | **任何下载都是用户的选择**；本层只提示风险 |
| 零流量删号 | 上传/下载都为 0 且**连续 30 天不登录**删号；普通账号 120 天不登录删号 | 与"要不要偶尔登录一下"直接相关（已记进 OPEN_ISSUES） |
| 同时下载 | 线程上限按等级：peasant 1 / **user 2** / power user 5 / elite 8 / crazy 10 | 写进 `download_options.gates` |
| 客户端 | **只能**用允许的客户端；**严禁迅雷**；**必须关 DHT**（视为 PeX 欺诈） | 已写进 gates；本机 qBittorrent 已合规 |
| Free 规则 | **语言类与专业课类学习资料 Free 永久**；非 Free 的学习资料 50% 永久 | "学习资料"是**零分享率成本**的入口；但见 §13 的版权提醒 |
| FAQ 的客户端清单 | 列了 uTorrent / Azureus / BitTorrent 6.4 / Deluge 1.2.3 / Transmission 1.92+ | **已过时**：tracker 实测拒绝 Deluge/Vuze/BitTorrent/aria2/Motrix，却放行清单里没有的 qBittorrent ⇒ **以 tracker 白名单为准** [OBSERVED·上一轮] + [OFFICIAL] 对照 |

## 13 · Resource schema

按构建指令的字段，加两个**刻意保守**的状态位（实现在 `resources/schema.py`）：

```json
{"id": "254178", "provider": "sjtu_grape", "title": "聊斋志异 全本.pdf",
 "category": "book", "size": "22.30 MB", "quality": "", "codec": "PDF",
 "audio": "", "subtitle": "中文（内嵌书签）", "seeders": 12, "leechers": 3,
 "published_at": "2026-10-10 22:15:31",
 "resource_url": "https://pt.sjtu.edu.cn/details.php?id=254178",
 "download_available": true,
 "authorization_status": "requires_user_confirmation",
 "copyright_status": "unknown"}
```

**两个状态位的语义（本层最重要的一条规定）**：

* `authorization_status` 默认 `unknown`；`download_options` 一律返回 `requires_user_confirmation`。
  只有"你自己的本地文件"才自动是 `authorized`。
* `copyright_status` **永远默认 unknown** —— 包括本地文件。
  **站内 "Free" ≠ 版权许可**：Free 只表示"不计你的下载量"（分享率维度），与版权无关。
  这条区别写进了 `download_options.note`，也有测试盯着。

## 14 · Provider interface

```python
class ResourceProvider:            # resources/provider.py
    def search(self, query, filters=None) -> list[Resource]
    def get_resource(self, resource_id) -> Resource | None
    def get_metadata(self, resource_id) -> dict
    def get_account_status(self) -> dict
    def get_download_options(self, resource_id) -> dict   # 只出选项，不下载
    def health_check(self) -> dict
```

| Provider | 状态 | 今天能做什么 |
| --- | --- | --- |
| `sjtu_grape` | ✅ 已实现（桥驱动） | 有抓取就能搜/看详情/看账号；没有就如实说"去打开这个页面" |
| `local_library` | ✅ 已实现（本地扫） | **现在就能用**：本机 671 个媒体文件 / 60.53 GB 已可搜索 |
| `AppleMusicProvider` | 未实现（Phase 4） | 需要 MusicKit / 导出；先把接口占位 |
| `OfficialMediaProvider` / `InternetArchiveProvider` / `OtherInstitutionProvider` | 未实现 | 同上，等真实需求 |

跨 provider 搜索的规矩：**一个来源失败不影响其它来源**，失败原因原样返回（有测试）。

## 15 · MVP 计划与进度

| Phase | 内容 | 状态 |
| --- | --- | --- |
| 0 | Research only（本文档） | ✅ 完成 |
| 1 | 只读 Browser Adapter（登录 / 搜索 / 抓取 / 解析） | 🟡 解析与桥已完成；**"抓取"这一步需要你的扩展或手工另存** |
| 2 | Resource 规范化 | ✅ `schema.py` + 6 个字段映射 + 分类规整 |
| 3 | University-OS 集成（自然语言 → Resource Agent → Provider） | ✅ 5 个 `uos.resource.*` 工具 + `resource` CLI；自然语言入口走编排器 |
| 4 | Apple Music Provider | ⛔ 未做（需要 MusicKit 或导出） |
| 5 | Local Media Library | ✅ **已做**（超出原计划：它离线可用，先把管道跑通） |
| 6 | 种子/客户端集成（.torrent → qBittorrent） | ⛔ 明确不做：`download_options` 只给选项，**不代下载** |

## 16 · 不做什么（明确清单）

* **不**碰密码库、**不**解密浏览器保存的密码（上一轮留下的 `decrypt_edge_pw.py` 不引用）；
* **不**自己登录、**不**持有会话 cookie；
* **不**代下载 .torrent、**不**调用 qBittorrent、**不**开始任何任务；
* **不**用 passkey 发 tracker announce 去抓 peer 数；
* **不**替用户判断版权、**不**把"站内 Free"当授权；
* **不**做自动发布 / 上传 / 灌水换魔力值；
* **不**把这一层做成"找资源工具" —— 它的产出是**结构化资源 + 门槛提示**，决策权在用户。

## 17 · 结论

1. **技术上可行且已经跑通**：解析器 + 桥 + Provider + 工具链都有测试（31 项），
   真实本地库已可用；葡萄一侧只差"把你的页面交给桥"这一步。
2. **但正确的形态不是"让 Agent 登录去下"**，而是 **你的浏览器取页面 → 桥 → OS 解析**：
   站点没有 API、会话只能在浏览器里，这条路既唯一又最安全。
3. **账号风险是真实的**（分享率红线、同时下载上限、客户端白名单、必须关 DHT），
   所以这一层**只建议、不执行**；任何下载都由你按门槛自己决定。
4. **版权与授权分开记**是这套设计里最不该省的一条：站内 Free 解决的是分享率，
   不解决版权；系统只如实记录 `unknown`，不替你盖章。
5. **下一步（等你选）**：① 写一个最小浏览器扩展（或用"另存为 HTML + bridge-ingest"先跑）；
   ② 决定要不要把"学习资料 Free"作为默认检索偏好；③ Apple Music / 电子书库要不要接（Phase 4/5）。
