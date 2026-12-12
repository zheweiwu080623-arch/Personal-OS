# Cairn x QQ 聊天桥（施工中）

状态（2026-10-31 19:35）

- AstrBot 4.29.3：已装并运行。虚拟环境 `astrbot-venv`，工作目录 `astrbot`，
  面板 <http://127.0.0.1:6185>（仅本机可访问）。
- NapCat Shell v4.18.42：已下载并解压到 `napcat\NapCat.Shell`，尚未登录 QQ。
- 记忆摘要：`memory-digest.md`（自动抽取 `LONG_TERM_MEMORY.md` 的 §0 / §2.8 / §5，
  约 9 KB，可作系统提示或知识库种子）。
- 面板账号：见 `data\dashboard-credentials.txt`。

## 仍缺两项（需要你提供 / 操作）

1. **LLM 凭据**：DeepSeek 或任意 OpenAI 兼容服务的 `base_url` + `API key`。
   面板 -> 服务提供商 -> 新增；或写进 `astrbot\data\cmd_config.json` 的 `provider`。
2. **QQ 登录**：运行 `napcat\NapCat.Shell\launcher.bat`（或 `NapCatWinBootMain.exe`）扫码。
   登录后把 AstrBot 的 aiocqhttp 连接指向 NapCat（OneBot v11，WS 反向端口默认 6199）。

## 启动 / 停止

- 启动：在 `astrbot` 目录执行 `..\astrbot-venv\Scripts\astrbot.exe run -p 6185`
- 停止：结束 astrbot 进程（面板或任务管理器）

## 后续顺序

P1 QQ 收发 -> P2 记忆工具（调 Cairn API，替换 9 KB 的静态摘要）-> P3 飞书官方监视
-> P4 企业微信 / 公众号。

## 备注

安装目录放在 `pigeon\chat-bridge` 下，是因为 `<PERSONAL_OS_ROOT>` 根目录
对邮件代理的沙箱不可写；如果你希望挪到 `..\chat-bridge`，在桌面端移动整个目录即可。
