@echo off
setlocal
cd /d "%~dp0"
set CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe
if not "%PERSONAL_OS_WEBVIEW2_SDK_ROOT%"=="" (
  set SDK=%PERSONAL_OS_WEBVIEW2_SDK_ROOT%
) else (
  set SDK=%~dp0sdk
)
if not defined OUT set OUT=%~dp0..\..\..\work\tmp\companion-host
if not exist "%CSC%" exit /b 2
if not exist "%SDK%\Microsoft.Web.WebView2.WinForms.dll" exit /b 3
if not exist "%OUT%" mkdir "%OUT%"
"%CSC%" /nologo /target:winexe /platform:x64 /optimize+ /out:"%OUT%\PersonalOSCompanion.exe" /r:"%SDK%\Microsoft.Web.WebView2.Core.dll" /r:"%SDK%\Microsoft.Web.WebView2.WinForms.dll" /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll CompanionShell.cs
if errorlevel 1 exit /b 1
copy /y "%SDK%\Microsoft.Web.WebView2.Core.dll" "%OUT%\" >nul
copy /y "%SDK%\Microsoft.Web.WebView2.WinForms.dll" "%OUT%\" >nul
copy /y "%SDK%\WebView2Loader.dll" "%OUT%\" >nul
if exist "%~dp0app.ico" copy /y "%~dp0app.ico" "%OUT%\" >nul
echo BUILD OK %OUT%\PersonalOSCompanion.exe
endlocal
