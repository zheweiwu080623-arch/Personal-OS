@echo off
rem 修复"每隔几分钟闪一下 PowerShell 窗口"：把计划任务改成 wscript 隐藏启动，并自检
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0fix-task-flash.ps1"
echo.
pause
