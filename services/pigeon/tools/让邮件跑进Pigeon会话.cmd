@echo off
chcp 65001 >nul
echo 让 Pigeon 的邮件任务跑进「新建 pigeon 信箱对话」
echo （会改 Codex 的登录方式 + Pigeon 的会话绑定；两份文件都会先备份，自检不过会自动还原）
echo.
python -X utf8 "%~dp0enable-mail-thread-sync.py"
echo.
pause
