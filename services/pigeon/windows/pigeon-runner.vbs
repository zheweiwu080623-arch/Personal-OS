' 隐藏窗口启动 Pigeon 常驻轮询
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(scriptDir)
shell.CurrentDirectory = root
shell.Run "python """ & root & "\pigeon.py"" --loop", 0, False

