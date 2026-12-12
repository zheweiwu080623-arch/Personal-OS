# 附件自动归档插件（attachment-router）

> 目标：**平板收到的邮件附件，按名称自动放进它该去的文件夹。**
> 已实现并测通的是 PC 这一侧的全部逻辑；平板侧需要一个**一次性设置**（见 §3，只有三个选项，选一个）。

## 1 · 它插在哪一步

```
平板收到邮件（附件）
      ↓  ① 转发到中转邮箱  或  ② 存到固定目录后插线回传      ← 平板侧的一次性设置
Pigeon 把附件落到 <PERSONAL_OS_ROOT>\pigeon\workspace\inbox_files\<日期>\<uid>_<原名>
   或  ADB 拉回  <USER_HOME>\Documents\平板回传\mail-inbox\
      ↓  ③  ← **本插件做的就是这个**：按文件名判断该去哪、改名、放好、记账
Desktop\FA26课程资料\<课程代码>\<作业|讲义|考试|大纲>\FA26_<课程代码>_Week<n>_<原名>.pdf
```

Pigeon 已经在做①②之间的落盘（`attachments.enabled = true`），所以**这一步不用新建任何东西**。

## 2 · 判定规则（全部写在 `personal/attachments/rules.json`）

```json
{
  "semester_tag": "FA26",
  "semester_start": "2026-09-14",
  "filename_template": "{semester}_{course}_Week{week}_{stem}{ext}",
  "sources": ["<PERSONAL_OS_ROOT>\\pigeon\\workspace\\inbox_files"],
  "allowed_roots": ["<USER_HOME>\\Desktop\\FA26课程资料"],
  "rules": [
    {"id": "fa26-course", "priority": 50, "pattern": "(?<![A-Za-z0-9])([A-Za-z]{2,5})[\\s_-]?(\\d{3,4})[\\s_-]?([A-Za-z]?)(?![A-Za-z0-9])",
     "target": "<USER_HOME>\\Desktop\\FA26课程资料\\{course}",
     "subdir_by_keyword": true, "mode": "copy"}
  ]
}
```

| 字段 | 作用 |
| --- | --- |
| `sources` | 从哪些目录扫（可以多个；Pigeon 的附件目录 + 平板回传目录） |
| `allowed_roots` | **只允许往这些根里写**；之外一律拒绝（防规则写错） |
| `rules[].pattern` | 正则，对**还原后的原名**匹配（Pigeon 加的 `<数字>_` 前缀会先去掉） |
| `rules[].target` | 目标目录，`{course}` 会被替换成识别出的课程代码 |
| `rules[].subdir_by_keyword` | 按关键词自动分 `作业 / 讲义 / 考试 / 大纲 / 实验` 子目录 |
| `rules[].extensions` | 只处理这些扩展名（不写=全都收） |
| `rules[].mode` | `copy`（默认，原件留着）或 `move` |
| `semester_start` | 第 1 周的周一（FA26 = 2026-09-14），用来把日期折算成 Week 几 |

## 3 · 平板侧要做什么（只有这一步需要你动手）

附件在平板邮件 App 的沙箱里，PC 上的插件够不着 —— 所以"平板自动把附件拿出来"这件事，
必须在平板上有一个落点。三个选项，**按推荐顺序**：

### 选项 A（推荐，最省事）：让邮件**到中转邮箱**，不用管平板
如果那封邮件是发到某个**你也在电脑上能配规则**的邮箱，直接在邮箱服务端加一条
"含附件的邮件自动转发到中转邮箱（user@example.invalid）"。
→ 平板完全不用动，Pigeon 收到就落盘，插件自动归位。**这是唯一真正全自动的路。**

### 选项 B：在平板上"转发"到中转邮箱
收到邮件 → 转发 → 收件人填中转邮箱 → 发送。附件原样变成一封新邮件。
→ 每封信一次点击，但**不需要数据线、不需要装任何 App**。
（可以把它设成平板的"快捷短语"，点两下就发出去。）

### 选项 C：让平板的邮件 App 把附件存到一个固定目录，插线时回传
华为邮件 App 里把附件"另存为"到 `Documents/mail-inbox`（或设置默认下载位置到那里），
插线时 `平板同步\3-同步一次.cmd` 会把它拉回
`<USER_HOME>\Documents\平板回传\mail-inbox`，插件同样归档。
→ 已经帮你在 `sync.config.json` 里加好了这条 `pull` 规则（`/sdcard/Documents/mail-inbox`）。
→ 注意：ADB 对**中文文件名**有时会乱码（他们自己的 README 里也写了），所以这条路更适合 ASCII 文件名。

> 三个都不做也可以：你手动把附件丢进 `inbox_files` 或 `mail-inbox`，插件照样按名字归位。
> **不需要为这个功能装任何 App，也不需要给系统额外权限。**

## 4 · 三条安全底线（写进代码，不是写进文档）

1. **只往 `allowed_roots` 里写** —— 目标越界直接拒绝并留痕（`test_target_outside_allowed_roots_is_refused`）。
2. **不覆盖、不删除**：同名先比内容哈希 → 一样就跳过（已归档）；不一样就加 ` (2)`；默认 `copy`。
   重复跑**不会**产生第二份（`test_rerun_is_idempotent_same_content`）。
3. **拿不准就不动**：没有规则命中、或认不出课程代码 → 进待确认队列，一个字节都不移
   （`test_unmatched_is_not_moved`）。这就是它和"猜"的区别。

归档动作全部进审计（`audit.jsonl`）与台账（`ledger.jsonl`），可以回答"这份文件是谁、什么时候、按哪条规则放进去的"。
加 `--evidence` 还会往证据层写一条 `file_exists`（MEDIUM），于是 `task why` 也能用上它。

## 5 · 命令

```bash
python run.py attach rules              # 看现在的规则（首次会写一份默认规则）
python run.py attach plan               # 预演：会放到哪（**不动任何文件**）
python run.py attach apply              # 真的归档
python run.py attach apply --evidence   # 顺便写证据
python run.py attach pending            # 看"拿不准"的那些
python run.py attach resolve <id> --to "C:\...\FA26课程资料\MATH1860J"
python run.py attach log -n 20          # 归档台账
```

### 让它自己跑

```powershell
# 每 15 分钟归档一次（Windows 任务计划程序；这属于系统级动作，需要你自己点一下）
schtasks /create /tn "UniversityOS-附件归档" /sc minute /mo 15 ^
  /tr "<USER_HOME>\scoop\apps\python\current\python.exe <PERSONAL_OS_ROOT>\university-os\run.py attach apply"
```

也可以只在"插线同步之后"跑一次 —— 把 `python run.py attach apply` 追加到
`平板同步\3-同步一次.cmd` 的最后一行即可（那是个 .cmd，随时能改回来）。

## 6 · 现在的真实情况（2026-10-12 实跑）

`<PERSONAL_OS_ROOT>\pigeon\workspace\inbox_files\20261008\` 里已有**两封真实附件**，
预演结果是：

```
- 扫到 2 个文件：归位 0、待确认 2
  - quiz1第一题内容(1).pdf：没有规则匹配这个文件名
  - quiz1第一题内容_1.pdf：没有规则匹配这个文件名
```

**这是正确行为，不是失败**：这两个文件名里没有课程代码，插件不猜。
一句话告诉我是哪门课（例如 `math 1860j`），我就把它们归档进去：

```bash
python run.py attach plan        # 先看
python run.py attach resolve <id> --to "<USER_HOME>\Desktop\FA26课程资料\MATH1860J"
```

想让它以后自动认出来，二选一：
* 在规则里给这门课加一条**别名**规则（比如 `"pattern": "(?i)quiz1第一题|math\\s*1860j"` → 目标该课程目录）；
* 或者让发件人以后把文件名带上课程代码（最省事）。

## 7 · 已知边界（如实说）

| 边界 | 说明 |
| --- | --- |
| 不解析 PDF 内容 | **只看文件名**（这也是你要的"按名称"）。内容识别属于另一件事，没做。 |
| 课程代码识别靠形状 | `MATH1860J` 这种能认；"quiz1"、"第一章" 这种认不出 → 进待确认 |
| Week 由日期推断 | 以 `semester_start` 为基准；日期取自 Pigeon 的 `YYYYMMDD` 目录名，没有就用文件 mtime |
| 平板侧不能全自动 | 见 §3：附件在邮件 App 沙箱里，除非走"服务端转发"（选项 A） |
| 中文文件名 + ADB | 可能乱码，建议走邮件通道（选项 A/B） |
| 没有通知 | 归档结果写在命令输出与台账里；要不要推到手机（Cairn 通知/Bark）等你一句话再加 |

