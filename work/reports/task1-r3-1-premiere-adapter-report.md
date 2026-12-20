# Adobe Premiere Pro Video Adapter 报告

## 本机技术审计

- Premiere Pro 2026 已安装：`C:\Program Files\Adobe\Adobe Premiere Pro 2026\Adobe Premiere Pro.exe`。
- 安装版本：`26.0.0.72`（PowerShell ProductVersion 字段显示 `26.0.0`，文件版本完整为 72）。
- UXP common directory 存在；另查已安装应用与候选目录，**Adobe UXP Developer Tool 不存在**。
- manifest 声明 PPRO `minVersion 25.0.0`；每个实际 member 仍在运行期 probe，不将 manifest 声明当作 API 已通过。

## 已构建包

`apps\cairn\extensions\personal-os-premiere-companion\`：

- `manifest.json`：UXP manifest v5、单个小型 connection panel、network 只允许 `http://127.0.0.1:38974`，没有 arbitrary local filesystem permission；
- `index.html/panel.css/plugin.js`：connect、refresh、disconnect 与两步 Confirm 的 timeline context share，不是第二套主 GUI；
- `src/context-provider.js`：官方对象的保守 runtime probe；
- `src/bridge-client.js`：approved client identity、loopback-only、唯一 request id；
- `test/context-provider.test.js`、`package.json`、`README.md`。

## 读取与未授权边界

运行时依次尝试 `Project.getActiveProject`、active sequence、settings、name/id、player position、in/out、video/audio track count、selection 与选中 TrackItem 的 id/name/media type/start/end/duration/in/out。每个成员单独 `attempt`；缺失/抛错时为 null 且 `capabilities.api_probe[name]=false`。不改写缺失值为零，不根据文件名猜项目。

该包只读：没有 delete/move/insert clip、effect、media replace、playhead move、export、save 或 timeline mutation 调用。`write / proposeEdit / applyApprovedEdit` 都是 unsupported。Explicit Share 仅发送有大小上限的 metadata summary 和最多 64 个用户选中 reference，不读取/上传媒体字节。

## 测试

- Premiere package Node tests：4/4 PASS，覆盖 mock official object、缺 member 不猜测、BigInt-safe tick 序列化、两步确认、无媒体字节、client isolation、manifest least privilege。
- 这些是 deterministic host-mock contract tests，**不是** Premiere real host pass。

## 真实 Premiere Host：BLOCKED_BY_MISSING_UXP_DEVELOPER_TOOL

由于本机没有 UXP Developer Tool，未加载 development package，未修改正式 Adobe 用户环境。plugin activation、active project/sequence、selection、player position、timeline share、disconnect/reconnect 和 Companion overlay 均为 **NOT_RUN / BLOCKED**。安装 UXP Developer Tool 后可按 README 的 Developer Mode / Load Plugin 步骤验收；若具体 member 在 26.0.0.72 被拒绝，必须保留 false probe，不得假定所有 Premiere 版本相同。
