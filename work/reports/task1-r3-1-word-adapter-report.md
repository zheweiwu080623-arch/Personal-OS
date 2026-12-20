# Microsoft Word Adapter 报告

## 本机技术审计

- Microsoft Word Desktop 已安装：`C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE`。
- 版本：`16.0.20625.20232`。
- R3.1 选择官方 Office.js / Word JavaScript API，而不是屏幕识别或私自 COM 写文档。

## 已构建包

`apps\cairn\extensions\personal-os-word-companion\`：

- `manifest.xml`：TaskPaneApp，`ReadDocument`，只允许 document host；
- `taskpane.html/css/js`：极小的 Bridge Host，不是第二套 Companion GUI；
- `src/context-provider.js`：`Word.run`、`document.getSelection()` 的局部 hash、选择性属性 probe；
- `src/bridge-client.js`：只连接 `127.0.0.1`，固定 client identity，唯一 request id；
- `test/context-provider.test.js`、`README.md`。

自动 context 只把选区文本在本地计算 SHA-256 后丢弃，不进入 JSON；显式 Share 必须先在任务页输入一次性 token，再在用户点击与二次确认后单独 POST。完整文档正文、写入、任意文件访问、credentials 均 denied。

## API 能力策略

稳定路径为 `Word.run`、`document.getSelection()`、range 文本长度与本地 hash。以下成员逐项试探并写入 `capabilities.read_support`：`getFileProperties`、`document.url`、`saved`、`mode`、`selection.paragraphs`。失败时字段为 `UNKNOWN_UNSUPPORTED`，不从文档标题猜测。heading outline 只提供显式 on-demand probe，不参与自动发布，避免高频或全量扫描。

## 验证

- Word package Node 测试：3/3 PASS（metadata、无自动正文、explicit confirmation、client isolation）。
- XML/文件/read-only 权限静态校验 PASS：`task1-r31-evidence\word-package-validation.json`。
- 浏览器 bridge 能返回 taskpane 与 manifest，CSP 允许 Microsoft Office.js 官方来源。

## 真实 Word Host：BLOCKED_REAL_HOST_TEST

Word 已安装，但隔离包使用 `http://127.0.0.1:38974` loopback HTTP，未配置受信任 HTTPS Office 开发源、签名或 developer trusted catalog。修改系统信任库、Office 安全策略或安装证书超出本阶段安全边界，因此没有伪称 Add-in 已在 Word 激活。真实 selection change、显式 Share 命令、modified state 和 disconnect/reconnect 均为 **NOT_RUN / BLOCKED**。README 给出人工 developer sideload 步骤；Node 测试不等于真实 Word 集成 PASS。
