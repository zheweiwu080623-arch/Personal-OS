' Pigeon entry (hidden console): start the mail bridge + tray icon together.
' Put a shortcut to this file into shell:startup for logon auto-start.
'
' NOTE 2026-10-14: the unified PowerShell launcher (PigeonLauncher.ps1) is blocked by a
' third-party AV false positive, so this entry composes the two safe pieces instead:
'   * pigeon-runner.vbs  -> mail bridge daemon (python, no PowerShell)
'   * tray-pigeon.ps1    -> tray icon (standalone NotifyIcon)
Option Explicit
Dim fso, sh, here, root
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
sh.CurrentDirectory = root
sh.Run "wscript.exe """ & here & "\pigeon-runner.vbs""", 0, False
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ _
    & here & "\tray-pigeon.ps1""", 0, False
