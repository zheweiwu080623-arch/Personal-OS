// Personal OS R3.1 Native Companion peer-overlay host (.NET Framework 4.x + WebView2).
// Independent top-level WinForms window; it never embeds into or edits another application.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class CompanionShell
{
    static readonly string AppDir = AppContext.BaseDirectory.TrimEnd('\\');
    static readonly string[] TrackingProcesses = { "code.exe", "winword.exe", "adobe premiere pro.exe" };
    static readonly HashSet<string> TrackingModes = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { "reserved", "overlay", "compact", "expanded" };
    static Form form;
    static Panel host;
    static WebView2 web;
    static NotifyIcon tray;
    static Mutex mutex;
    static System.Windows.Forms.Timer trackingTimer;
    static System.Windows.Forms.Timer selfTestTimer;
    static bool quitting;
    static bool webReady;
    static bool userHidden;
    static bool interacting;
    static bool suppressAnchorUpdate;
    static string currentMode = "reserved";
    static string url;
    static string stateDir;
    static string logPath;
    static Rectangle floatingBounds;
    static Rectangle lastTargetBounds = Rectangle.Empty;
    static Rectangle lastAppliedBounds = Rectangle.Empty;
    static IntPtr targetHwnd = IntPtr.Zero;
    static string targetProcessName = "";
    static string targetWindowTitle = "";
    static int targetPid;
    static string trackerState = "waiting_for_foreground";
    static string zOrderState = "not_managed";
    static int overlayOpacityPercent = 88;
    static IntPtr reservedTargetHwnd = IntPtr.Zero;
    static bool hasReservedTargetPlacement;
    static WINDOWPLACEMENT reservedTargetPlacement;
    static Rectangle selfTestPreReservedBounds = Rectangle.Empty;
    static double anchorXRatio = 0.98;
    static double anchorYRatio = 0.08;
    static readonly Dictionary<string, Size> modeSizes = new Dictionary<string, Size>(StringComparer.OrdinalIgnoreCase);
    static string selfTestJson;
    static int selfTestStep = -1;
    static Form selfTestTarget;
    static JavaScriptSerializer serializer = new JavaScriptSerializer();
    static List<Dictionary<string, object>> selfTestStates = new List<Dictionary<string, object>>();
    static int ownPid = Process.GetCurrentProcess().Id;

    const uint SWP_NOSIZE = 0x0001;
    const uint SWP_NOMOVE = 0x0002;
    const uint SWP_NOZORDER = 0x0004;
    const uint SWP_NOACTIVATE = 0x0010;
    const uint SWP_SHOWWINDOW = 0x0040;
    const uint GW_HWNDNEXT = 0x0002;
    const uint GW_HWNDPREV = 0x0003;
    const uint GA_ROOTOWNER = 0x0003;
    const int SW_RESTORE = 9;
    const int GWL_EXSTYLE = -20;
    const int WS_EX_TOPMOST = 0x00000008;
    static readonly IntPtr HWND_BOTTOM = new IntPtr(1);
    static readonly IntPtr HWND_NOTOPMOST = new IntPtr(-2);

    [StructLayout(LayoutKind.Sequential)]
    struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int X; public int Y; }
    [StructLayout(LayoutKind.Sequential)]
    struct WINDOWPLACEMENT
    {
        public int length;
        public int flags;
        public int showCmd;
        public POINT ptMinPosition;
        public POINT ptMaxPosition;
        public RECT rcNormalPosition;
    }

    [DllImport("user32.dll")]
    static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    [DllImport("user32.dll")]
    static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")]
    static extern bool IsWindow(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern bool IsZoomed(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern IntPtr GetWindow(IntPtr hWnd, uint command);
    [DllImport("user32.dll")]
    static extern IntPtr GetTopWindow(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern IntPtr GetAncestor(IntPtr hWnd, uint flags);
    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")]
    static extern bool GetWindowPlacement(IntPtr hWnd, ref WINDOWPLACEMENT placement);
    [DllImport("user32.dll")]
    static extern bool SetWindowPlacement(IntPtr hWnd, ref WINDOWPLACEMENT placement);
    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hWnd, int command);
    [DllImport("user32.dll")]
    static extern int GetWindowLong(IntPtr hWnd, int index);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int maxCount);
    [DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")]
    static extern bool SetProcessDpiAwarenessContext(IntPtr value);

    [STAThread]
    static void Main()
    {
        EnableDpiAwareness();
        url = Environment.GetEnvironmentVariable("PERSONAL_OS_COMPANION_URL") ?? "";
        stateDir = Environment.GetEnvironmentVariable("PERSONAL_OS_COMPANION_STATE_DIR");
        if (String.IsNullOrWhiteSpace(stateDir))
            stateDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PersonalOS", "Companion");
        Directory.CreateDirectory(stateDir);
        logPath = Path.Combine(stateDir, "companion-host.log");
        selfTestJson = Environment.GetEnvironmentVariable("PERSONAL_OS_COMPANION_SELFTEST_JSON");
        Log("CompanionShell R3.1 start");

        bool created;
        mutex = new Mutex(true, @"Local\PersonalOSCompanionShell_v1", out created);
        if (!created) { Log("second instance rejected"); return; }
        Uri parsed;
        if (!Uri.TryCreate(url, UriKind.Absolute, out parsed) || parsed.Host != "127.0.0.1")
        {
            Log("refusing missing or non-loopback Companion URL");
            return;
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        InitializeModeSizes();
        LoadState();
        BuildForm();
        BuildTray();
        BuildTracker();
        ApplyMode(String.IsNullOrWhiteSpace(selfTestJson) ? "reserved" : "overlay", false);
        if (!String.IsNullOrWhiteSpace(selfTestJson)) PrepareSelfTest();
        Application.Run(form);
        RestoreReservedTarget(false);
        SaveState();
        try { trackingTimer.Stop(); trackingTimer.Dispose(); } catch { }
        try { if (selfTestTarget != null) selfTestTarget.Close(); } catch { }
        try { tray.Visible = false; tray.Dispose(); } catch { }
        Log("CompanionShell exit");
    }

    static void EnableDpiAwareness()
    {
        try { SetProcessDpiAwarenessContext(new IntPtr(-4)); return; } catch { }
        try { SetProcessDPIAware(); } catch { }
    }

    static void InitializeModeSizes()
    {
        modeSizes["overlay"] = new Size(560, 720);
        modeSizes["compact"] = new Size(520, 176);
        modeSizes["expanded"] = new Size(860, 760);
    }

    static void Log(string message)
    {
        try { File.AppendAllText(logPath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + message + Environment.NewLine); } catch { }
    }

    static void LogSafeNavigation(string uri)
    {
        try
        {
            Uri parsed = new Uri(uri);
            Log("navigating loopback origin " + parsed.Scheme + "://" + parsed.Host + ":" + parsed.Port);
        }
        catch { Log("navigation URI parse failed"); }
    }

    static void BuildForm()
    {
        form = new Form();
        form.Text = "Personal OS Companion";
        form.Width = 620;
        form.Height = 760;
        form.MinimumSize = new Size(300, 160);
        form.StartPosition = FormStartPosition.Manual;
        form.ShowInTaskbar = true;
        form.AutoScaleMode = AutoScaleMode.Dpi;
        try { form.Icon = new Icon(Path.Combine(AppDir, "app.ico")); } catch { }
        host = new Panel();
        host.Dock = DockStyle.Fill;
        form.Controls.Add(host);
        form.Load += async delegate { await InitWeb(); };
        form.FormClosing += OnFormClosing;
        form.ResizeBegin += delegate { interacting = true; };
        form.ResizeEnd += delegate
        {
            interacting = false;
            CaptureUserBounds();
            SaveState();
            NotifyNativeState();
        };
        form.Move += delegate { if (!suppressAnchorUpdate && !interacting) CaptureUserBounds(); };
        form.Shown += delegate { trackerState = "ready"; NotifyNativeState(); };
    }

    static async System.Threading.Tasks.Task InitWeb()
    {
        try
        {
            string userData = Path.Combine(stateDir, "webview2");
            Directory.CreateDirectory(userData);
            CoreWebView2EnvironmentOptions options = new CoreWebView2EnvironmentOptions();
            if (Environment.GetEnvironmentVariable("PERSONAL_OS_COMPANION_DEBUG_ARGS") == "1")
                options.AdditionalBrowserArguments = "--no-sandbox --disable-gpu";
            CoreWebView2Environment env = await CoreWebView2Environment.CreateAsync(null, userData, options);
            web = new WebView2();
            web.Dock = DockStyle.Fill;
            host.Controls.Add(web);
            await web.EnsureCoreWebView2Async(env);
            web.CoreWebView2.Settings.IsStatusBarEnabled = false;
            web.CoreWebView2.Settings.IsPasswordAutosaveEnabled = false;
            web.CoreWebView2.Settings.AreDevToolsEnabled = Environment.GetEnvironmentVariable("PERSONAL_OS_COMPANION_DEVTOOLS") == "1";
            web.CoreWebView2.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs e)
            {
                Uri target;
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out target) || target.Host != "127.0.0.1") e.Cancel = true;
            };
            web.CoreWebView2.NavigationCompleted += delegate(object sender, CoreWebView2NavigationCompletedEventArgs e)
            {
                webReady = e.IsSuccess;
                Log("WebView navigation " + (e.IsSuccess ? "completed" : "failed"));
                AddSelfTestState("navigation", e.IsSuccess);
                NotifyNativeState();
            };
            web.CoreWebView2.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs e)
            {
                e.Handled = true;
                try { Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true }); } catch { }
            };
            web.CoreWebView2.WebMessageReceived += OnWebMessage;
            LogSafeNavigation(url);
            web.Source = new Uri(url);
        }
        catch (Exception ex)
        {
            Log("WebView initialization failed: " + ex.Message);
            if (String.IsNullOrWhiteSpace(selfTestJson)) MessageBox.Show("Companion UI initialization failed. Verify WebView2 Runtime and the loopback bridge.", "Personal OS Companion");
        }
    }

    static void OnWebMessage(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        try
        {
            Dictionary<string, object> message = serializer.Deserialize<Dictionary<string, object>>(e.WebMessageAsJson);
            object rawType;
            if (!message.TryGetValue("type", out rawType)) return;
            string type = Convert.ToString(rawType);
            if (type == "companion-mode")
            {
                ApplyMode(Convert.ToString(message["mode"]), true);
            }
            else if (type == "companion-hide")
            {
                HideCompanion();
            }
            else if (type == "companion-opacity")
            {
                double value = Convert.ToDouble(message["opacity"]);
                SetOverlayOpacity(value);
            }
            else if (type == "companion-target")
            {
                string applicationId = message.ContainsKey("application_id") ? Convert.ToString(message["application_id"]) : "";
                SelectTargetApplication(applicationId);
            }
        }
        catch (Exception ex) { Log("invalid WebMessage rejected: " + ex.Message); }
    }

    static string NormalizeMode(string requested)
    {
        string mode = String.IsNullOrWhiteSpace(requested) ? "reserved" : requested.Trim().ToLowerInvariant();
        if (mode == "reserved" || mode == "overlay" || mode == "compact" || mode == "expanded" || mode == "standalone" ||
            mode == "floating" || mode == "docked" || mode == "focus") return mode;
        return "reserved";
    }

    static void ApplyMode(string requested, bool save)
    {
        string mode = NormalizeMode(requested);
        string previousMode = currentMode;
        if (previousMode == "reserved" && mode != "reserved") RestoreReservedTarget(false);
        if (mode == "docked" || mode == "focus") form.TopMost = true;
        else
        {
            form.TopMost = false;
            if (form.IsHandleCreated) ClearUnexpectedTopmost();
        }
        form.FormBorderStyle = FormBorderStyle.Sizable;
        form.ShowInTaskbar = true;
        currentMode = mode;
        lastAppliedBounds = Rectangle.Empty;
        lastTargetBounds = Rectangle.Empty;
        suppressAnchorUpdate = true;
        try
        {
            if (mode == "standalone" || mode == "floating")
            {
                targetHwnd = IntPtr.Zero;
                targetProcessName = "";
                targetWindowTitle = "";
                targetPid = 0;
                trackerState = "standalone_detached";
                zOrderState = "peer_non_topmost";
                form.Opacity = 1.0;
                Rectangle restored = floatingBounds;
                restored = EnsureVisible(restored);
                form.Bounds = restored;
            }
            else if (mode == "docked")
            {
                Rectangle area = Screen.PrimaryScreen.WorkingArea;
                int width = 430;
                int configured;
                if (Int32.TryParse(Environment.GetEnvironmentVariable("PERSONAL_OS_COMPANION_DOCK_WIDTH") ?? "", out configured))
                    width = Math.Max(360, Math.Min(720, configured));
                form.Opacity = 1.0;
                form.Bounds = new Rectangle(area.Right - width, area.Top, width, area.Height);
                trackerState = "legacy_docked_compatibility";
                zOrderState = "legacy_topmost";
            }
            else if (mode == "focus")
            {
                Rectangle area = Screen.PrimaryScreen.WorkingArea;
                int width = Math.Min(470, area.Width - 24);
                int height = Math.Min(700, area.Height - 24);
                form.Opacity = 1.0;
                form.Bounds = new Rectangle(area.Right - width - 12, area.Top + 12, width, height);
                trackerState = "legacy_focus_compatibility";
                zOrderState = "legacy_topmost";
            }
            else if (mode == "reserved")
            {
                form.FormBorderStyle = FormBorderStyle.None;
                form.Opacity = 1.0;
                if (!IsWindow(targetHwnd))
                {
                    IntPtr foreground = GetForegroundWindow();
                    if (!TryAttachSupportedForeground(foreground)) TryAttachAnySupportedWindow();
                }
                PositionReservedRail();
                if (IsWindow(targetHwnd)) ApplyReservedTargetWindow();
                trackerState = IsWindow(targetHwnd) ? "reserved_right_rail" : "reserved_rail_waiting_for_target";
                zOrderState = IsActuallyTopmost() ? "unexpected_topmost" : "reserved_rail_non_topmost";
            }
            else
            {
                form.Opacity = overlayOpacityPercent / 100.0;
                if (!IsWindow(targetHwnd))
                {
                    IntPtr foreground = GetForegroundWindow();
                    if (!TryAttachSupportedForeground(foreground)) trackerState = "no_supported_target";
                }
                PositionOverlayForTarget();
            }
            if (!userHidden) form.Show();
        }
        finally { suppressAnchorUpdate = false; }
        Log("mode=" + mode + " bounds=" + form.Bounds + " target=" + targetProcessName + " tracker=" + trackerState);
        AddSelfTestState("mode-" + mode, true);
        if (save) SaveState();
        NotifyNativeState();
    }

    static void SetOverlayOpacity(double value)
    {
        int percent = Math.Max(55, Math.Min(100, (int)Math.Round(value * 100.0)));
        overlayOpacityPercent = percent;
        if (TrackingModes.Contains(currentMode)) form.Opacity = percent / 100.0;
        foreach (Control control in form.Controls)
        {
            foreach (Control child in control.Controls)
            {
                if (child.Name == "opacity") { }
            }
        }
        Log("opacity=" + percent);
        NotifyNativeState();
    }

    static void HideCompanion()
    {
        userHidden = true;
        if (currentMode == "reserved") RestoreReservedTarget(false);
        if (currentMode == "standalone" || currentMode == "floating") floatingBounds = form.Bounds;
        form.Hide();
        Log("companion hidden");
        AddSelfTestState("hidden", true);
        NotifyNativeState();
    }

    static void ShowCompanion()
    {
        userHidden = false;
        form.Show();
        if (form.WindowState == FormWindowState.Minimized) form.WindowState = FormWindowState.Normal;
        if (currentMode == "reserved")
        {
            PositionReservedRail();
            if (IsWindow(targetHwnd)) ApplyReservedTargetWindow();
        }
        else if (!TrackingModes.Contains(currentMode)) form.Activate();
        Log("companion shown");
        NotifyNativeState();
    }

    static void BuildTray()
    {
        tray = new NotifyIcon();
        try { tray.Icon = new Icon(Path.Combine(AppDir, "app.ico")); } catch { tray.Icon = SystemIcons.Application; }
        tray.Text = "Personal OS Companion";
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add("Show Companion", null, delegate { ShowCompanion(); });
        menu.Items.Add("Reserve Right Rail (default)", null, delegate { ShowCompanion(); ApplyMode("reserved", true); });
        menu.Items.Add("Overlay", null, delegate { ShowCompanion(); ApplyMode("overlay", true); });
        menu.Items.Add("Compact", null, delegate { ShowCompanion(); ApplyMode("compact", true); });
        menu.Items.Add("Expanded", null, delegate { ShowCompanion(); ApplyMode("expanded", true); });
        menu.Items.Add("Standalone", null, delegate { ShowCompanion(); ApplyMode("standalone", true); });
        menu.Items.Add("-");
        menu.Items.Add("Legacy Floating", null, delegate { ShowCompanion(); ApplyMode("floating", true); });
        menu.Items.Add("Legacy Docked", null, delegate { ShowCompanion(); ApplyMode("docked", true); });
        menu.Items.Add("Legacy Focus", null, delegate { ShowCompanion(); ApplyMode("focus", true); });
        menu.Items.Add("-");
        menu.Items.Add("Exit Companion", null, delegate { quitting = true; form.Close(); });
        tray.ContextMenuStrip = menu;
        tray.DoubleClick += delegate { ShowCompanion(); };
        tray.Visible = true;
    }

    static void BuildTracker()
    {
        trackingTimer = new System.Windows.Forms.Timer();
        trackingTimer.Interval = 120;
        trackingTimer.Tick += delegate { TrackOnce(); };
        trackingTimer.Start();
    }

    static bool TryAttachSupportedForeground(IntPtr candidate)
    {
        if (candidate == IntPtr.Zero || !IsWindow(candidate)) return false;
        uint pidValue;
        GetWindowThreadProcessId(candidate, out pidValue);
        if (pidValue == 0) return false;
        try
        {
            Process process = Process.GetProcessById((int)pidValue);
            string name = process.ProcessName + ".exe";
            IntPtr stableWindow = ResolveTrackingWindow(candidate, (int)pidValue, name);
            if (candidate != form.Handle && stableWindow != IntPtr.Zero && IsTrackingProcess(name))
            {
                AttachTarget(stableWindow, name, ReadWindowTitle(stableWindow), (int)pidValue);
                return true;
            }
        }
        catch { }
        return false;
    }

    static bool TryAttachAnySupportedWindow()
    {
        Process[] processes = Process.GetProcesses();
        for (int i = 0; i < processes.Length; i++)
        {
            try
            {
                string name = processes[i].ProcessName + ".exe";
                if (!IsTrackingProcess(name)) continue;
                IntPtr stableWindow = ResolveTrackingWindow(processes[i].MainWindowHandle, processes[i].Id, name);
                if (stableWindow == IntPtr.Zero) continue;
                AttachTarget(stableWindow, name, ReadWindowTitle(stableWindow), processes[i].Id);
                return true;
            }
            catch { }
        }
        return false;
    }

    static bool IsTrackingProcess(string processName)
    {
        string lower = (processName ?? "").ToLowerInvariant();
        for (int i = 0; i < TrackingProcesses.Length; i++) if (lower == TrackingProcesses[i]) return true;
        return false;
    }

    static IntPtr ResolveTrackingWindow(IntPtr candidate, int expectedPid, string processName)
    {
        if (expectedPid <= 0 || !IsTrackingProcess(processName) || candidate == IntPtr.Zero || !IsWindow(candidate)) return IntPtr.Zero;
        if (candidate == form.Handle) return IntPtr.Zero;
        IntPtr stable = GetAncestor(candidate, GA_ROOTOWNER);
        if (stable == IntPtr.Zero) stable = candidate;
        if (!IsWindow(stable) || !IsWindowVisible(stable) || IsIconic(stable)) return IntPtr.Zero;
        uint actualPid;
        GetWindowThreadProcessId(stable, out actualPid);
        if ((int)actualPid != expectedPid) return IntPtr.Zero;
        Rectangle bounds = ReadWindowBounds(stable);
        if (bounds.Width < 300 || bounds.Height < 200) return IntPtr.Zero;
        return stable;
    }

    static void AttachTarget(IntPtr hwnd, string processName, string title, int pid)
    {
        if (reservedTargetHwnd != IntPtr.Zero && reservedTargetHwnd != hwnd) RestoreReservedTarget(false);
        targetHwnd = hwnd;
        targetProcessName = processName ?? "";
        targetWindowTitle = title ?? "";
        targetPid = pid;
        trackerState = "attached_to_foreground_or_explicit_target";
        lastTargetBounds = Rectangle.Empty;
        Log("target attached process=" + targetProcessName + " pid=" + targetPid + " bounds=" + ReadTargetBounds());
        NotifyNativeState();
    }

    static void DetachTarget(string reason)
    {
        RestoreReservedTarget(false);
        targetHwnd = IntPtr.Zero;
        targetProcessName = "";
        targetWindowTitle = "";
        targetPid = 0;
        trackerState = reason;
        lastTargetBounds = Rectangle.Empty;
        lastAppliedBounds = Rectangle.Empty;
        Log("target detached: " + reason);
        NotifyNativeState();
    }

    static string ReadWindowTitle(IntPtr hwnd)
    {
        try
        {
            StringBuilder buffer = new StringBuilder(512);
            GetWindowText(hwnd, buffer, buffer.Capacity);
            return buffer.ToString();
        }
        catch { return ""; }
    }

    static Rectangle ReadTargetBounds()
    {
        return ReadWindowBounds(targetHwnd);
    }

    static Rectangle ReadWindowBounds(IntPtr hwnd)
    {
        if (!IsWindow(hwnd)) return Rectangle.Empty;
        RECT rect;
        if (!GetWindowRect(hwnd, out rect)) return Rectangle.Empty;
        return Rectangle.FromLTRB(rect.Left, rect.Top, rect.Right, rect.Bottom);
    }

    static void TrackOnce()
    {
        if (form == null || form.Disposing || !form.IsHandleCreated) return;
        if (!TrackingModes.Contains(currentMode)) return;
        try
        {
            IntPtr foreground = GetForegroundWindow();
            if (foreground != IntPtr.Zero && foreground != form.Handle && IsTrackingProcessNameForHandle(foreground))
            {
                uint foregroundPid;
                GetWindowThreadProcessId(foreground, out foregroundPid);
                string foregroundName = "";
                try { foregroundName = Process.GetProcessById((int)foregroundPid).ProcessName + ".exe"; } catch { }
                IntPtr stableForeground = ResolveTrackingWindow(foreground, (int)foregroundPid, foregroundName);
                if (stableForeground != IntPtr.Zero && stableForeground != targetHwnd)
                {
                    AttachTarget(stableForeground, foregroundName, ReadWindowTitle(stableForeground), (int)foregroundPid);
                }
            }
            if (!IsWindow(targetHwnd))
            {
                if (targetHwnd != IntPtr.Zero) DetachTarget("target_window_closed");
                if (!TryAttachAnySupportedWindow())
                {
                    trackerState = "waiting_for_supported_target";
                    zOrderState = "non_topmost_waiting";
                }
                if (!userHidden && !form.Visible)
                {
                    suppressAnchorUpdate = true;
                    try
                    {
                        form.Bounds = EnsureVisible(floatingBounds);
                        form.Show();
                    }
                    finally { suppressAnchorUpdate = false; }
                }
                return;
            }
            if (IsIconic(targetHwnd))
            {
                trackerState = "target_minimized_auto_hidden";
                if (form.Visible) form.Hide();
                return;
            }
            if (!userHidden && !form.Visible)
            {
                suppressAnchorUpdate = true;
                try { form.Show(); } finally { suppressAnchorUpdate = false; }
                trackerState = "target_restored";
            }
            if (currentMode == "reserved")
            {
                PositionReservedRail();
                ApplyReservedTargetWindow();
            }
            else if (!interacting)
            {
                PositionOverlayForTarget();
            }
            string previousZOrderState = zOrderState;
            if (foreground == targetHwnd)
            {
                int result = EnsureWindowAbovePeer(targetHwnd);
                zOrderState = IsActuallyTopmost() ? "unexpected_topmost" : result > 0 ? "raised_above_target_without_activation" : result == 0 ? "already_above_target" : "failed_to_raise_above_target";
            }
            else if (foreground == form.Handle)
            {
                zOrderState = "companion_has_user_focus";
            }
            else if (foreground != IntPtr.Zero && foreground != targetHwnd)
            {
                int result = EnsureWindowBelowPeer(foreground);
                zOrderState = IsActuallyTopmost() ? "unexpected_topmost" : result > 0 ? "moved_below_other_foreground" : result == 0 ? "already_below_other_foreground" : "failed_to_move_below_other_foreground";
            }
            if (zOrderState != previousZOrderState)
            {
                Log("z-order=" + zOrderState + " foreground=" + foreground.ToInt64() + " target=" + targetHwnd.ToInt64());
                NotifyNativeState();
            }
            trackerState = IsZoomed(targetHwnd) ? "tracking_maximized_target" : "tracking_target";
        }
        catch (Exception ex) { Log("tracker error: " + ex.Message); }
    }

    static bool IsTrackingProcessNameForHandle(IntPtr hwnd)
    {
        uint pid;
        GetWindowThreadProcessId(hwnd, out pid);
        if (pid == ownPid) return selfTestTarget != null && hwnd == selfTestTarget.Handle;
        try { return IsTrackingProcess(Process.GetProcessById((int)pid).ProcessName + ".exe"); }
        catch { return false; }
    }

    static bool IsWindowBelow(IntPtr lower, IntPtr upper)
    {
        IntPtr cursor = GetTopWindow(IntPtr.Zero);
        bool sawUpper = false;
        while (cursor != IntPtr.Zero)
        {
            if (cursor == upper) sawUpper = true;
            else if (sawUpper && cursor == lower) return true;
            cursor = GetWindow(cursor, GW_HWNDNEXT);
        }
        return false;
    }

    static bool IsActuallyTopmost()
    {
        if (form == null || !form.IsHandleCreated) return false;
        return form.TopMost || (GetWindowLong(form.Handle, GWL_EXSTYLE) & WS_EX_TOPMOST) != 0;
    }

    static void ClearUnexpectedTopmost()
    {
        if (!IsActuallyTopmost()) return;
        form.TopMost = false;
        SetWindowPos(form.Handle, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    }

    static int EnsureWindowAbovePeer(IntPtr peer)
    {
        if (!IsWindow(form.Handle) || !IsWindow(peer)) return -1;
        ClearUnexpectedTopmost();
        if (!IsWindowBelow(form.Handle, peer)) return 0;
        bool positioned = SetWindowPos(form.Handle, IntPtr.Zero, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        return positioned && !IsWindowBelow(form.Handle, peer) && !IsActuallyTopmost() ? 1 : -1;
    }

    static int EnsureWindowBelowPeer(IntPtr peer)
    {
        if (!IsWindow(form.Handle) || !IsWindow(peer)) return -1;
        ClearUnexpectedTopmost();
        bool peerIsTopmost = (GetWindowLong(peer, GWL_EXSTYLE) & WS_EX_TOPMOST) != 0;
        if (peerIsTopmost) return IsActuallyTopmost() ? -1 : 0;
        if (IsWindowBelow(form.Handle, peer)) return 0;
        bool positioned = SetWindowPos(form.Handle, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        return positioned && IsWindowBelow(form.Handle, peer) && !IsActuallyTopmost() ? 1 : -1;
    }

    static int ReservedRailWidth(Rectangle workArea)
    {
        return Math.Max(300, Math.Min(600, (int)Math.Round(workArea.Width * 0.22)));
    }

    static Rectangle ReservedRailBounds()
    {
        Rectangle workArea = IsWindow(targetHwnd) ? Screen.FromRectangle(ReadTargetBounds()).WorkingArea : Screen.FromControl(form).WorkingArea;
        int width = ReservedRailWidth(workArea);
        return new Rectangle(workArea.Right - width, workArea.Top, width, workArea.Height);
    }

    static void PositionReservedRail()
    {
        Rectangle rail = ReservedRailBounds();
        suppressAnchorUpdate = true;
        try
        {
            SetWindowPos(form.Handle, IntPtr.Zero, rail.X, rail.Y, rail.Width, rail.Height, SWP_NOZORDER | SWP_NOACTIVATE);
            if (form.Bounds != rail) form.Bounds = rail;
            lastAppliedBounds = rail;
        }
        finally { suppressAnchorUpdate = false; }
    }

    static void ApplyReservedTargetWindow()
    {
        if (!IsWindow(targetHwnd)) return;
        if (reservedTargetHwnd != targetHwnd)
        {
            RestoreReservedTarget(false);
            WINDOWPLACEMENT placement = new WINDOWPLACEMENT();
            placement.length = Marshal.SizeOf(typeof(WINDOWPLACEMENT));
            if (GetWindowPlacement(targetHwnd, ref placement))
            {
                reservedTargetPlacement = placement;
                hasReservedTargetPlacement = true;
                reservedTargetHwnd = targetHwnd;
            }
        }
        Rectangle targetBounds = ReadTargetBounds();
        if (targetBounds.Width < 40 || targetBounds.Height < 40) return;
        Rectangle workArea = Screen.FromRectangle(targetBounds).WorkingArea;
        int railWidth = ReservedRailWidth(workArea);
        Rectangle leftArea = new Rectangle(workArea.Left, workArea.Top, Math.Max(300, workArea.Width - railWidth), workArea.Height);
        if (IsZoomed(targetHwnd))
        {
            IntPtr foreground = GetForegroundWindow();
            if (foreground != targetHwnd && foreground != form.Handle) return;
            ShowWindow(targetHwnd, SW_RESTORE);
        }
        Rectangle current = ReadTargetBounds();
        if (Math.Abs(current.Left - leftArea.Left) > 2 || Math.Abs(current.Top - leftArea.Top) > 2 ||
            Math.Abs(current.Width - leftArea.Width) > 2 || Math.Abs(current.Height - leftArea.Height) > 2)
        {
            SetWindowPos(targetHwnd, IntPtr.Zero, leftArea.Left, leftArea.Top, leftArea.Width, leftArea.Height,
                SWP_NOZORDER | SWP_NOACTIVATE);
        }
    }

    static void RestoreReservedTarget(bool save)
    {
        IntPtr previous = reservedTargetHwnd;
        WINDOWPLACEMENT placement = reservedTargetPlacement;
        bool shouldRestore = hasReservedTargetPlacement;
        reservedTargetHwnd = IntPtr.Zero;
        hasReservedTargetPlacement = false;
        reservedTargetPlacement = new WINDOWPLACEMENT();
        if (shouldRestore && previous != IntPtr.Zero && IsWindow(previous))
        {
            SetWindowPlacement(previous, ref placement);
            Log("reserved target restored bounds=" + ReadWindowBounds(previous));
        }
        if (save) SaveState();
    }

    static void PositionOverlayForTarget()
    {
        Rectangle targetRect = ReadTargetBounds();
        if (targetRect.Width < 40 || targetRect.Height < 40) return;
        Rectangle work = Screen.FromRectangle(targetRect).WorkingArea;
        Size desired = modeSizes.ContainsKey(currentMode) ? modeSizes[currentMode] : new Size(560, 720);
        int availableWidth = Math.Max(280, targetRect.Width - 12);
        int availableHeight = Math.Max(140, targetRect.Height - 12);
        int width = Math.Min(Math.Max(300, desired.Width), Math.Max(300, availableWidth));
        int height = Math.Min(Math.Max(160, desired.Height), Math.Max(160, availableHeight));
        if (availableWidth < 300) width = availableWidth;
        if (availableHeight < 160) height = availableHeight;
        int slackX = Math.Max(0, targetRect.Width - width);
        int slackY = Math.Max(0, targetRect.Height - height);
        int x = targetRect.Left + (int)Math.Round(slackX * anchorXRatio);
        int y = targetRect.Top + (int)Math.Round(slackY * anchorYRatio);
        Rectangle bounds = new Rectangle(x, y, width, height);
        bounds = ClampToWorkArea(bounds, work);
        if (bounds != lastAppliedBounds || targetRect != lastTargetBounds)
        {
            suppressAnchorUpdate = true;
            try
            {
                SetWindowPos(form.Handle, IntPtr.Zero, bounds.X, bounds.Y, bounds.Width, bounds.Height, SWP_NOZORDER | SWP_NOACTIVATE);
                if (form.Bounds != bounds) form.Bounds = bounds;
            }
            finally { suppressAnchorUpdate = false; }
            lastAppliedBounds = bounds;
            lastTargetBounds = targetRect;
            NotifyNativeState();
        }
    }

    static Rectangle ClampToWorkArea(Rectangle bounds, Rectangle work)
    {
        int width = Math.Min(bounds.Width, work.Width);
        int height = Math.Min(bounds.Height, work.Height);
        int x = Math.Max(work.Left, Math.Min(bounds.X, work.Right - width));
        int y = Math.Max(work.Top, Math.Min(bounds.Y, work.Bottom - height));
        return new Rectangle(x, y, width, height);
    }

    static Rectangle EnsureVisible(Rectangle bounds)
    {
        Rectangle screen = Screen.FromRectangle(bounds).WorkingArea;
        return ClampToWorkArea(bounds, screen);
    }

    static void CaptureUserBounds()
    {
        if (form == null || suppressAnchorUpdate) return;
        if (TrackingModes.Contains(currentMode) && IsWindow(targetHwnd))
        {
            Rectangle targetRect = ReadTargetBounds();
            if (targetRect.Width > 0 && targetRect.Height > 0)
            {
                double slackX = Math.Max(1, targetRect.Width - form.Width);
                double slackY = Math.Max(1, targetRect.Height - form.Height);
                anchorXRatio = Math.Max(0.0, Math.Min(1.0, (form.Left - targetRect.Left) / slackX));
                anchorYRatio = Math.Max(0.0, Math.Min(1.0, (form.Top - targetRect.Top) / slackY));
                modeSizes[currentMode] = form.Size;
            }
        }
        else if (currentMode == "standalone" || currentMode == "floating") floatingBounds = form.Bounds;
    }

    static void SelectTargetApplication(string applicationId)
    {
        if (String.IsNullOrWhiteSpace(applicationId))
        {
            ApplyMode("standalone", true);
            return;
        }
        string processName = "";
        if (applicationId == "vscode") processName = "code.exe";
        else if (applicationId == "microsoft-word") processName = "winword.exe";
        else if (applicationId == "adobe-premiere-pro") processName = "adobe premiere pro.exe";
        else return;
        IntPtr foreground = GetForegroundWindow();
        if (TryAttachSupportedForeground(foreground) && String.Equals(targetProcessName, processName, StringComparison.OrdinalIgnoreCase))
        {
            if (!TrackingModes.Contains(currentMode)) ApplyMode("overlay", true);
            return;
        }
        Process[] processes = Process.GetProcesses();
        for (int i = 0; i < processes.Length; i++)
        {
            try
            {
                string candidateName = processes[i].ProcessName + ".exe";
                if (!String.Equals(candidateName, processName, StringComparison.OrdinalIgnoreCase) || processes[i].MainWindowHandle == IntPtr.Zero) continue;
                AttachTarget(processes[i].MainWindowHandle, candidateName, processes[i].MainWindowTitle, processes[i].Id);
                if (!TrackingModes.Contains(currentMode)) ApplyMode("overlay", true);
                return;
            }
            catch { }
        }
        trackerState = "requested_application_has_no_window";
        NotifyNativeState();
    }

    static void OnFormClosing(object sender, FormClosingEventArgs e)
    {
        if (quitting) return;
        e.Cancel = true;
        HideCompanion();
    }

    static string StateFile() { return Path.Combine(stateDir, "window-state.json"); }

    static void LoadState()
    {
        try
        {
            Dictionary<string, object> state = serializer.Deserialize<Dictionary<string, object>>(File.ReadAllText(StateFile()));
            floatingBounds = new Rectangle(Convert.ToInt32(state["x"]), Convert.ToInt32(state["y"]), Convert.ToInt32(state["width"]), Convert.ToInt32(state["height"]));
            object value;
            if (state.TryGetValue("opacity_percent", out value)) overlayOpacityPercent = Math.Max(55, Math.Min(100, Convert.ToInt32(value)));
            if (state.TryGetValue("anchor_x", out value)) anchorXRatio = Math.Max(0.0, Math.Min(1.0, Convert.ToDouble(value)));
            if (state.TryGetValue("anchor_y", out value)) anchorYRatio = Math.Max(0.0, Math.Min(1.0, Convert.ToDouble(value)));
            if (state.TryGetValue("overlay_width", out value)) modeSizes["overlay"] = new Size(Math.Max(380, Convert.ToInt32(value)), modeSizes["overlay"].Height);
            if (state.TryGetValue("overlay_height", out value)) modeSizes["overlay"] = new Size(modeSizes["overlay"].Width, Math.Max(160, Convert.ToInt32(value)));
        }
        catch
        {
            Rectangle area = Screen.PrimaryScreen.WorkingArea;
            floatingBounds = new Rectangle(area.Right - 860, area.Top + 60, 820, 720);
        }
    }

    static void SaveState()
    {
        try
        {
            Dictionary<string, object> state = new Dictionary<string, object>();
            state["schema"] = "personal-os.companion-window-state.v2";
            state["mode"] = currentMode;
            state["x"] = floatingBounds.X; state["y"] = floatingBounds.Y;
            state["width"] = floatingBounds.Width; state["height"] = floatingBounds.Height;
            state["opacity_percent"] = overlayOpacityPercent;
            state["anchor_x"] = anchorXRatio; state["anchor_y"] = anchorYRatio;
            state["overlay_width"] = modeSizes["overlay"].Width;
            state["overlay_height"] = modeSizes["overlay"].Height;
            state["dpi_awareness"] = "per_monitor_v2_requested";
            string tmp = StateFile() + ".tmp";
            File.WriteAllText(tmp, serializer.Serialize(state), new UTF8Encoding(false));
            File.Copy(tmp, StateFile(), true);
            File.Delete(tmp);
        }
        catch (Exception ex) { Log("state save failed: " + ex.Message); }
    }

    static void NotifyNativeState()
    {
        if (web == null || web.CoreWebView2 == null || !webReady) return;
        try
        {
            Dictionary<string, object> state = new Dictionary<string, object>();
            state["schema"] = "personal-os.companion-native-overlay-state.v1";
            state["mode"] = currentMode;
            state["attached"] = targetHwnd != IntPtr.Zero;
            state["target_label"] = targetPid > 0 ? targetProcessName + " · PID " + targetPid + " · " + targetWindowTitle : "";
            state["process_name"] = targetProcessName;
            state["pid"] = targetPid;
            state["tracker"] = trackerState;
            state["z_order"] = zOrderState;
            state["topmost"] = IsActuallyTopmost();
            state["opacity_percent"] = overlayOpacityPercent;
            state["anchor_x"] = anchorXRatio;
            state["anchor_y"] = anchorYRatio;
            state["bounds"] = form != null ? form.Bounds.ToString() : "";
            state["target_bounds"] = IsWindow(targetHwnd) ? ReadTargetBounds().ToString() : "";
            state["foreground_is_companion"] = GetForegroundWindow() == form.Handle;
            state["foreground_is_target"] = targetHwnd != IntPtr.Zero && GetForegroundWindow() == targetHwnd;
            state["monitors"] = Screen.AllScreens.Length;
            state["reserved_layout_active"] = currentMode == "reserved" && reservedTargetHwnd == targetHwnd && targetHwnd != IntPtr.Zero;
            if (IsWindow(targetHwnd))
            {
                Rectangle workArea = Screen.FromRectangle(ReadTargetBounds()).WorkingArea;
                int railWidth = ReservedRailWidth(workArea);
                state["reserved_rail_width"] = railWidth;
                state["reserved_rail_percent"] = Math.Round(railWidth * 100.0 / workArea.Width, 2);
            }
            string json = serializer.Serialize(state);
            web.CoreWebView2.ExecuteScriptAsync("window.setNativeOverlayStateFromHost && window.setNativeOverlayStateFromHost(" + json + ")");
        }
        catch { }
    }

    static Dictionary<string, object> StateRow(string name, bool ok)
    {
        Dictionary<string, object> row = new Dictionary<string, object>();
        row["name"] = name; row["ok"] = ok; row["mode"] = currentMode;
        row["visible"] = form != null && form.Visible;
        row["topmost"] = IsActuallyTopmost();
        row["attached"] = targetHwnd != IntPtr.Zero;
        row["target_process"] = targetProcessName;
        row["tracker"] = trackerState;
        row["z_order"] = zOrderState;
        if (form != null) { row["x"] = form.Left; row["y"] = form.Top; row["width"] = form.Width; row["height"] = form.Height; }
        return row;
    }

    static void AddSelfTestState(string name, bool ok)
    {
        if (String.IsNullOrWhiteSpace(selfTestJson)) return;
        selfTestStates.Add(StateRow(name, ok));
    }

    static void PrepareSelfTest()
    {
        selfTestTarget = new Form();
        selfTestTarget.Text = "Personal OS Native Tracker Selftest Target";
        selfTestTarget.StartPosition = FormStartPosition.Manual;
        selfTestTarget.FormBorderStyle = FormBorderStyle.Sizable;
        selfTestTarget.Bounds = new Rectangle(120, 120, 1080, 760);
        selfTestTarget.Show();
        AttachTarget(selfTestTarget.Handle, "selftest-target.exe", selfTestTarget.Text, ownPid);
        selfTestTimer = new System.Windows.Forms.Timer();
        selfTestTimer.Interval = 700;
        selfTestTimer.Tick += delegate { RunSelfTestStep(); };
        selfTestTimer.Start();
    }

    static bool Within(Rectangle child, Rectangle parent, int tolerance)
    {
        return child.Left >= parent.Left - tolerance && child.Top >= parent.Top - tolerance &&
            child.Right <= parent.Right + tolerance && child.Bottom <= parent.Bottom + tolerance;
    }

    static void RunSelfTestStep()
    {
        selfTestStep++;
        if (selfTestStep == 0) { AttachTarget(selfTestTarget.Handle, "selftest-target.exe", selfTestTarget.Text, ownPid); ApplyMode("overlay", false); return; }
        if (selfTestStep == 1)
        {
            selfTestTarget.Activate();
            int oldX = form.Left; int oldY = form.Top;
            selfTestTarget.Bounds = new Rectangle(selfTestTarget.Left + 90, selfTestTarget.Top + 55, selfTestTarget.Width, selfTestTarget.Height);
            TrackOnce();
            bool followed = form.Left == oldX + 90 && form.Top == oldY + 55;
            selfTestStates.Add(StateRow("overlay-follows-move", followed));
            return;
        }
        if (selfTestStep == 2)
        {
            selfTestTarget.Bounds = new Rectangle(selfTestTarget.Left, selfTestTarget.Top, 920, 650);
            TrackOnce();
            bool inside = Within(form.Bounds, ReadTargetBounds(), 2) || Within(form.Bounds, Screen.FromRectangle(ReadTargetBounds()).WorkingArea, 2);
            selfTestStates.Add(StateRow("overlay-follows-resize-max-bounds", inside));
            IntPtr foregroundBefore = GetForegroundWindow();
            bool zOrderCall = SetWindowPos(form.Handle, IntPtr.Zero, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            bool didNotStealFocus = GetForegroundWindow() == foregroundBefore;
            selfTestStates.Add(StateRow("z-order-above-without-activation", zOrderCall && didNotStealFocus && !IsActuallyTopmost()));
            bool peerMovedAbove = SetWindowPos(selfTestTarget.Handle, IntPtr.Zero, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            bool companionWasBelow = peerMovedAbove && IsWindowBelow(form.Handle, selfTestTarget.Handle);
            IntPtr reconcileForeground = GetForegroundWindow();
            int reconcileResult = EnsureWindowAbovePeer(selfTestTarget.Handle);
            bool reconciled = reconcileResult > 0 && !IsWindowBelow(form.Handle, selfTestTarget.Handle) && GetForegroundWindow() == reconcileForeground && !IsActuallyTopmost();
            Dictionary<string, object> reconcileRow = StateRow("z-order-reconciles-after-target-raised", companionWasBelow && reconciled);
            reconcileRow["companion_was_below_peer"] = companionWasBelow;
            reconcileRow["helper_result"] = reconcileResult;
            reconcileRow["foreground_unchanged"] = GetForegroundWindow() == reconcileForeground;
            selfTestStates.Add(reconcileRow);
            form.TopMost = true;
            int relativeCall = EnsureWindowBelowPeer(selfTestTarget.Handle);
            bool belowPeer = IsWindowBelow(form.Handle, selfTestTarget.Handle);
            if (belowPeer) zOrderState = "selftest_below_explicit_peer_no_topmost";
            Dictionary<string, object> relativeRow = StateRow("relative-z-order-below-peer-without-topmost", relativeCall > 0 && belowPeer && !IsActuallyTopmost());
            relativeRow["relative_call_succeeded"] = relativeCall;
            relativeRow["below_peer_in_z_order"] = belowPeer;
            relativeRow["target_window_handle"] = selfTestTarget.Handle.ToInt64();
            selfTestStates.Add(relativeRow);
            return;
        }
        if (selfTestStep == 3) { ApplyMode("compact", false); return; }
        if (selfTestStep == 4) { AddSelfTestState("compact-non-topmost-and-smaller", !IsActuallyTopmost() && form.Height <= 240); ApplyMode("expanded", false); return; }
        if (selfTestStep == 5) { AddSelfTestState("expanded-non-topmost", !IsActuallyTopmost() && form.Width > 520); selfTestTarget.Activate(); TrackOnce(); AddSelfTestState("target-retained-or-reacquired", IsWindow(targetHwnd)); return; }
        if (selfTestStep == 6) { ApplyMode("standalone", false); return; }
        if (selfTestStep == 7) { AddSelfTestState("standalone-non-topmost-detached", !IsActuallyTopmost() && targetHwnd == IntPtr.Zero && form.Visible); HideCompanion(); return; }
        if (selfTestStep == 8) { ShowCompanion(); AttachTarget(selfTestTarget.Handle, "selftest-target.exe", selfTestTarget.Text, ownPid); ApplyMode("overlay", false); return; }
        if (selfTestStep == 9) { selfTestPreReservedBounds = selfTestTarget.Bounds; ApplyMode("reserved", false); return; }
        if (selfTestStep == 10)
        {
            Rectangle work = Screen.FromRectangle(selfTestTarget.Bounds).WorkingArea;
            int railWidth = ReservedRailWidth(work);
            Rectangle rail = ReservedRailBounds();
            Rectangle targetBounds = ReadTargetBounds();
            bool railOnRight = form.Left == work.Right - railWidth && form.Width == railWidth && form.Top == work.Top && form.Height == work.Height;
            bool targetOnLeft = targetBounds.Left == work.Left && targetBounds.Width == work.Width - railWidth && targetBounds.Right <= form.Left + 2;
            Dictionary<string, object> reservedRow = StateRow("reserved-right-rail-and-target-left", railOnRight && targetOnLeft && !IsActuallyTopmost());
            reservedRow["rail_width"] = rail.Width;
            reservedRow["rail_percent"] = Math.Round(rail.Width * 100.0 / work.Width, 2);
            reservedRow["target_bounds"] = targetBounds.ToString();
            reservedRow["work_area"] = work.ToString();
            selfTestStates.Add(reservedRow);
            ApplyMode("docked", false);
            return;
        }
        if (selfTestStep == 11)
        {
            selfTestStates.Add(StateRow("leaving-reserved-restores-target-bounds", selfTestTarget.Bounds == selfTestPreReservedBounds));
            ApplyMode("focus", false);
            return;
        }
        if (selfTestStep == 12) { ApplyMode("floating", false); return; }
        selfTestTimer.Stop();
        Dictionary<string, object> result = new Dictionary<string, object>();
        result["schema"] = "personal-os.companion-native-overlay-selftest.v2";
        result["legacy_schema"] = "personal-os.companion-native-selftest.v1";
        result["started"] = true;
        result["single_instance"] = true;
        result["webview_ready"] = webReady;
        result["states"] = selfTestStates;
        result["monitor_count"] = Screen.AllScreens.Length;
        result["multi_monitor_hardware_exercised"] = false;
        result["dpi_awareness"] = "per-monitor-v2 requested";
        result["no_global_topmost_in_primary_modes"] = !HasFailedTopmostPrimaryState();
        result["shutdown"] = true;
        try { File.WriteAllText(selfTestJson, serializer.Serialize(result), new UTF8Encoding(false)); } catch { }
        quitting = true;
        try { selfTestTarget.Close(); } catch { }
        form.Close();
    }

    static bool HasFailedTopmostPrimaryState()
    {
        foreach (Dictionary<string, object> row in selfTestStates)
        {
            string name = Convert.ToString(row["name"]);
            bool topmost = row.ContainsKey("topmost") && Convert.ToBoolean(row["topmost"]);
            if (topmost && (name == "mode-reserved" || name == "mode-overlay" || name == "mode-compact" || name == "mode-expanded" || name == "mode-standalone" ||
                name == "standalone-non-topmost-detached" || name == "compact-non-topmost-and-smaller" || name == "expanded-non-topmost")) return true;
        }
        return false;
    }
}
