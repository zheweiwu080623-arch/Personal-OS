' Pigeon 兜底看护（常驻版）：计划任务不可用时的退路。
' 由「开始菜单 - 启动」里的 PigeonGuard.lnk 在登录后拉起，每 5 分钟检查一次。
Option Explicit
Dim fso, sh, here, root, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
sh.CurrentDirectory = root
cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ _
    & here & "\pigeon-guard-loop.ps1"" -Root """ & root & """"
sh.Run cmd, 0, False
