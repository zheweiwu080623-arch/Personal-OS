' silent-run.vbs -- start a PowerShell script from this folder in a FULLY hidden window.
' Usage (planned-task action):  wscript.exe "<this file>" "<script-name>" [extra args...]
'
' Why this file exists: powershell.exe -WindowStyle Hidden still creates a console first and
' hides it afterwards, so a task firing every 5 minutes flashes a black window.
' wscript.exe has no console at all, and Run(cmd, 0, False) starts the child hidden.
Option Explicit
Dim fso, sh, here, root, script, i, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
If WScript.Arguments.Count < 1 Then WScript.Quit 1
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
script = WScript.Arguments(0)
cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & here & "\" & script & """ -Root """ & root & """"
For i = 1 To WScript.Arguments.Count - 1
    cmd = cmd & " " & WScript.Arguments(i)
Next
sh.CurrentDirectory = root
sh.Run cmd, 0, False
