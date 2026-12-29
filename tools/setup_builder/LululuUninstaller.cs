// LULULU - Alfa2 Metin2 Bot | Safe Dark-Graphite Uninstaller (Zero CMD)
// Compiled with Windows built-in .NET Framework 4.x csc.exe (zero external dependencies)
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Management;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("LULULU Kaldır")]
[assembly: System.Reflection.AssemblyDescription("Alfa2 Metin2 - LULULU Bot Güvenli Kaldırma Aracı")]
[assembly: System.Reflection.AssemblyProduct("Alfa2 Metin2 - LULULU Bot")]
[assembly: System.Reflection.AssemblyVersion("4.0.3.0")]
[assembly: System.Reflection.AssemblyFileVersion("4.0.3.0")]

namespace LululuUninstaller
{
    internal static class Theme
    {
        public static readonly Color BgApp        = Color.FromArgb(18, 19, 22);     // #121316
        public static readonly Color BgCard       = Color.FromArgb(25, 27, 32);     // #191B20
        public static readonly Color BgInset      = Color.FromArgb(19, 21, 26);     // #13151A
        public static readonly Color BgTrack      = Color.FromArgb(14, 16, 20);     // #0E1014
        public static readonly Color BorderSubtle = Color.FromArgb(38, 41, 50);     // #262932
        public static readonly Color BorderFocus  = Color.FromArgb(56, 61, 74);     // #383D4A

        public static readonly Color TextPrimary   = Color.FromArgb(243, 244, 246); // #F3F4F6
        public static readonly Color TextSecondary = Color.FromArgb(164, 170, 184); // #A4AAB8
        public static readonly Color TextMuted     = Color.FromArgb(118, 124, 139); // #767C8B

        public static readonly Color AccentGreen    = Color.FromArgb(31, 138, 91);  // #1F8A5B
        public static readonly Color AccentGreenBg  = Color.FromArgb(22, 59, 43);   // #163B2B
        public static readonly Color AccentGreenTxt = Color.FromArgb(110, 231, 183);// #6EE7B7

        public static readonly Color AccentRed      = Color.FromArgb(189, 59, 59);  // #BD3B3B
        public static readonly Color AccentRedHov   = Color.FromArgb(209, 71, 71);  // #D14747
        public static readonly Color AccentRedBg    = Color.FromArgb(62, 26, 28);   // #3E1A1C
        public static readonly Color AccentRedTxt   = Color.FromArgb(252, 165, 165);// #FCA5A5

        public static readonly Color BtnSecBg       = Color.FromArgb(35, 38, 46);   // #23262E
        public static readonly Color BtnSecHov      = Color.FromArgb(44, 48, 59);   // #2C303B

        public static Font PickFont(float size, FontStyle style)
        {
            try
            {
                using (var test = new Font("Segoe UI Variable Text", size, style))
                {
                    if (test.Name.IndexOf("Segoe UI Variable", StringComparison.OrdinalIgnoreCase) >= 0)
                        return new Font("Segoe UI Variable Text", size, style);
                }
            }
            catch { }
            return new Font("Segoe UI", size, style);
        }

        public static GraphicsPath RoundedRect(Rectangle rect, int radius)
        {
            int d = radius * 2;
            var path = new GraphicsPath();
            if (radius <= 0) { path.AddRectangle(rect); return path; }
            path.AddArc(rect.X, rect.Y, d, d, 180, 90);
            path.AddArc(rect.Right - d, rect.Y, d, d, 270, 90);
            path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
            path.AddArc(rect.X, rect.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }
    }

    internal sealed class CardPanel : Panel
    {
        public Color FillColor { get; set; }
        public Color BorderColor { get; set; }
        public int CornerRadius { get; set; }

        public CardPanel()
        {
            DoubleBuffered = true;
            FillColor = Theme.BgCard;
            BorderColor = Theme.BorderSubtle;
            CornerRadius = 10;
            BackColor = Color.Transparent;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var rect = new Rectangle(0, 0, Width - 1, Height - 1);
            using (var path = Theme.RoundedRect(rect, CornerRadius))
            using (var br = new SolidBrush(FillColor))
            using (var pen = new Pen(BorderColor, 1f))
            {
                e.Graphics.FillPath(br, path);
                e.Graphics.DrawPath(pen, path);
            }
        }
    }

    internal sealed class FlatRoundButton : Control
    {
        public Color NormalBg { get; set; }
        public Color HoverBg { get; set; }
        public Color BorderColor { get; set; }
        public Color TextColor { get; set; }
        public int CornerRadius { get; set; }
        private bool _hover;
        private bool _pressed;

        public FlatRoundButton()
        {
            DoubleBuffered = true;
            Cursor = Cursors.Hand;
            NormalBg = Theme.BtnSecBg;
            HoverBg = Theme.BtnSecHov;
            BorderColor = Theme.BorderFocus;
            TextColor = Theme.TextPrimary;
            CornerRadius = 7;
            Font = Theme.PickFont(9.2f, FontStyle.Bold);
            Size = new Size(120, 36);
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.SupportsTransparentBackColor, true);
            BackColor = Color.Transparent;
        }

        protected override void OnMouseEnter(EventArgs e) { _hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { _hover = false; _pressed = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { if (e.Button == MouseButtons.Left) { _pressed = true; Invalidate(); } base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { _pressed = false; Invalidate(); base.OnMouseUp(e); }
        protected override void OnEnabledChanged(EventArgs e) { Cursor = Enabled ? Cursors.Hand : Cursors.Default; Invalidate(); base.OnEnabledChanged(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var rect = new Rectangle(0, 0, Width - 1, Height - 1);
            Color bg = !Enabled ? Color.FromArgb(30, 33, 40) : (_pressed ? ControlPaint.Dark(NormalBg, 0.08f) : (_hover ? HoverBg : NormalBg));
            Color fg = !Enabled ? Theme.TextMuted : TextColor;
            using (var path = Theme.RoundedRect(rect, CornerRadius))
            using (var br = new SolidBrush(bg))
            using (var pen = new Pen(BorderColor == Color.Transparent ? bg : BorderColor, 1f))
            {
                e.Graphics.FillPath(br, path);
                if (BorderColor != Color.Transparent)
                    e.Graphics.DrawPath(pen, path);
            }
            TextRenderer.DrawText(e.Graphics, Text, Font, new Rectangle(0, 0, Width, Height), fg,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine);
        }
    }

    internal sealed class SmoothProgressBar : Control
    {
        private float _value;
        public float Value
        {
            get { return _value; }
            set { _value = Math.Max(0f, Math.Min(100f, value)); Invalidate(); }
        }
        public Color BarColor { get; set; }

        public SmoothProgressBar()
        {
            DoubleBuffered = true;
            BarColor = Theme.AccentRed;
            Height = 12;
            BackColor = Theme.BgCard;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var track = new Rectangle(0, 0, Width - 1, Height - 1);
            using (var tPath = Theme.RoundedRect(track, 5))
            using (var tBr = new SolidBrush(Theme.BgTrack))
            using (var tPen = new Pen(Theme.BorderFocus, 1f))
            {
                e.Graphics.FillPath(tBr, tPath);
                if (_value > 0.2f)
                {
                    int fw = Math.Max(8, (int)Math.Round((Width - 2) * (_value / 100f)));
                    var fill = new Rectangle(1, 1, Math.Min(Width - 2, fw), Height - 2);
                    using (var fPath = Theme.RoundedRect(fill, 4))
                    using (var fBr = new SolidBrush(BarColor))
                    {
                        e.Graphics.FillPath(fBr, fPath);
                    }
                }
                e.Graphics.DrawPath(tPen, tPath);
            }
        }
    }

    internal sealed class UninstallResult
    {
        public bool Success;
        public bool FolderRemoved;
        public int PreservedExternalItems;
        public int ShortcutsRemoved;
        public int ProcessesStopped;
        public int TempDirsRemoved;
        public int LockedItemsCount;
        public string ErrorMessage = "";
    }

    internal static class SafeUninstallerEngine
    {
        // Strict allowlist of directories created exclusively by LULULU
        private static readonly string[] AllowedDirectories = new[]
        {
            ".venv",
            ".python311",
            ".config",
            "src",
            "tools",
            "templates",
            "models",
            "maps",
            "captures",
            "logs",
            "__pycache__"
        };

        // Strict allowlist of files created exclusively by LULULU
        private static readonly string[] AllowedFiles = new[]
        {
            "main.py",
            "setup_assets.py",
            "config.json",
            "version.json",
            "BASLAT.bat",
            "GUNCELLE.bat",
            "KURULUM_VE_BASLAT.bat",
            "KURULUM_REHBERI.txt",
            "KULLANIM_KILAVUZU.md",
            "requirements-cpu.txt",
            "requirements-cuda.txt",
            "LULULU_Kaldir.exe"
        };

        public static string NormalizeDir(string path)
        {
            if (string.IsNullOrWhiteSpace(path)) return "";
            try
            {
                string full = Path.GetFullPath(path.Trim());
                string root = Path.GetPathRoot(full);
                if (!string.Equals(full, root, StringComparison.OrdinalIgnoreCase))
                    full = full.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                return full;
            }
            catch
            {
                return "";
            }
        }

        /// <summary>
        /// Returns true if targetDir is a critical system/user directory that must NEVER be deleted
        /// and should never be treated as an isolated LULULU folder.
        /// </summary>
        public static bool IsStrictlyForbiddenPath(string targetDir)
        {
            string norm = NormalizeDir(targetDir);
            if (string.IsNullOrEmpty(norm)) return true;
            if (norm.StartsWith(@"\\", StringComparison.Ordinal)) return true; // UNC path

            string root = Path.GetPathRoot(norm);
            if (string.Equals(norm, root, StringComparison.OrdinalIgnoreCase)) return true;

            var forbidden = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            Action<string> addF = p =>
            {
                string n = NormalizeDir(p);
                if (!string.IsNullOrEmpty(n)) forbidden.Add(n);
            };

            addF(Environment.GetFolderPath(Environment.SpecialFolder.Windows));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.System));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.SystemX86));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.CommonProgramFiles));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.MyPictures));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.MyMusic));
            addF(Environment.GetFolderPath(Environment.SpecialFolder.MyVideos));
            addF(Path.GetTempPath());

            string userProf = NormalizeDir(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile));
            if (!string.IsNullOrEmpty(userProf))
            {
                string usersParent = NormalizeDir(Path.GetDirectoryName(userProf));
                addF(usersParent);
                addF(Path.Combine(userProf, "Downloads"));
                addF(Path.Combine(userProf, "OneDrive"));
            }

            if (forbidden.Contains(norm)) return true;

            // Never operate anywhere inside Windows or System directories
            string winDir = NormalizeDir(Environment.GetFolderPath(Environment.SpecialFolder.Windows));
            if (!string.IsNullOrEmpty(winDir) &&
                norm.StartsWith(winDir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }

            return false;
        }

        /// <summary>
        /// Returns true if targetDir is a user Desktop directory (in which case we never delete the folder itself,
        /// only allowlisted LULULU items if valid LULULU markers exist).
        /// </summary>
        public static bool IsProtectedSharedFolder(string targetDir)
        {
            string norm = NormalizeDir(targetDir);
            if (string.IsNullOrEmpty(norm)) return true;
            if (IsStrictlyForbiddenPath(norm)) return true;

            var shared = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            Action<string> addS = p =>
            {
                string n = NormalizeDir(p);
                if (!string.IsNullOrEmpty(n)) shared.Add(n);
            };

            addS(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));
            addS(Environment.GetFolderPath(Environment.SpecialFolder.Desktop));
            addS(Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory));
            string userProf = NormalizeDir(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile));
            if (!string.IsNullOrEmpty(userProf))
            {
                addS(Path.Combine(userProf, "Desktop"));
                addS(Path.Combine(userProf, "OneDrive", "Desktop"));
                addS(Path.Combine(userProf, "OneDrive", "Masaüstü"));
            }

            return shared.Contains(norm);
        }

        /// <summary>
        /// Verifies with high confidence that targetDir actually contains a LULULU installation
        /// (full or partially installed), preventing accidental runs in unrelated folders.
        /// </summary>
        public static bool ValidateLululuDirectory(string targetDir, out string reason)
        {
            reason = "";
            string norm = NormalizeDir(targetDir);
            if (string.IsNullOrEmpty(norm) || !Directory.Exists(norm))
            {
                reason = "Hedef klasör bulunamadı.";
                return false;
            }
            if (IsStrictlyForbiddenPath(norm))
            {
                reason = "Güvenlik nedeniyle bu sistem veya kullanıcı kök klasöründe işlem yapılamaz.";
                return false;
            }

            // Check 1: version.json belongs to LULULU
            string verPath = Path.Combine(norm, "version.json");
            if (File.Exists(verPath))
            {
                try
                {
                    string txt = File.ReadAllText(verPath, Encoding.UTF8);
                    if (txt.IndexOf("Alfa2-Metin2-LULULU-Bot", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        txt.IndexOf("lululu_patch", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        return true;
                    }
                }
                catch { }
            }

            // Check 2: main.py exists and actually belongs to LULULU / Alfa2
            string mainPath = Path.Combine(norm, "main.py");
            if (File.Exists(mainPath))
            {
                try
                {
                    string txt = File.ReadAllText(mainPath, Encoding.UTF8);
                    if (txt.IndexOf("src.state_machine", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        txt.IndexOf("Alfa2", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        txt.IndexOf("LULULU", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        return true;
                    }
                }
                catch { }
            }

            // Check 3: Interrupted/partial setup inside a dedicated LULULU folder
            string dirName = Path.GetFileName(norm);
            if (string.Equals(dirName, "LULULU", StringComparison.OrdinalIgnoreCase) && !IsProtectedSharedFolder(norm))
            {
                bool hasEmbPy = File.Exists(Path.Combine(norm, ".python311", "python.exe"));
                bool hasModel = File.Exists(Path.Combine(norm, "models", "genel.onnx"));
                bool hasVenv  = File.Exists(Path.Combine(norm, ".venv", "Scripts", "python.exe"));
                if (hasEmbPy && (hasModel || hasVenv))
                    return true;
            }

            reason = "Bu klasörde geçerli bir LULULU kurulumu bulunamadı. Güvenlik için hiçbir dosya silinmedi.";
            return false;
        }

        public static UninstallResult ExecuteUninstall(string targetDir, Action<float, string, string> progress, bool cleanShortcutsAndTemp = true)
        {
            var result = new UninstallResult();
            string norm = NormalizeDir(targetDir);

            string validationErr;
            if (!ValidateLululuDirectory(norm, out validationErr))
            {
                result.Success = false;
                result.ErrorMessage = validationErr;
                return result;
            }

            progress(8f, "Çalışan LULULU penceresi kontrol ediliyor...", "Açık uygulama varsa kapatılıyor...");
            result.ProcessesStopped = StopLululuProcesses(norm);
            if (result.ProcessesStopped > 0)
                Thread.Sleep(700);

            // Collect allowlisted items that exist inside targetDir
            var dirsToDelete = new List<string>();
            foreach (string d in AllowedDirectories)
            {
                string full = Path.Combine(norm, d);
                if (Directory.Exists(full)) dirsToDelete.Add(full);
            }

            var filesToDelete = new List<string>();
            foreach (string f in AllowedFiles)
            {
                string full = Path.Combine(norm, f);
                if (File.Exists(full)) filesToDelete.Add(full);
            }

            int totalUnits = Math.Max(1, dirsToDelete.Count + filesToDelete.Count);
            int doneUnits = 0;

            foreach (string d in dirsToDelete)
            {
                string name = Path.GetFileName(d);
                float pct = 15f + (65f * doneUnits / totalUnits);
                progress(pct, "LULULU dosyaları kaldırılıyor...", "Temizleniyor: " + FriendlyName(name));
                if (!SafeDeleteDirectory(d))
                    result.LockedItemsCount++;
                doneUnits++;
            }

            foreach (string f in filesToDelete)
            {
                float pct = 15f + (65f * doneUnits / totalUnits);
                progress(pct, "LULULU dosyaları kaldırılıyor...", "Uygulama bileşenleri siliniyor...");
                if (!SafeDeleteFile(f))
                    result.LockedItemsCount++;
                doneUnits++;
            }

            if (cleanShortcutsAndTemp)
            {
                progress(85f, "Masaüstü kısayolu kontrol ediliyor...", "Sadece LULULU kısayolu kaldırılıyor...");
                result.ShortcutsRemoved = RemoveMatchingDesktopShortcuts(norm);

                progress(91f, "Geçici kurulum dosyaları temizleniyor...", "Az kaldı...");
                result.TempDirsRemoved = CleanLululuTempFolders();
            }

            progress(96f, "Klasör kontrol ediliyor...", "Diğer dosyalarınız kontrol ediliyor...");

            // Remove targetDir itself ONLY IF it is NOT a protected shared folder AND is completely empty!
            if (!IsProtectedSharedFolder(norm) && Directory.Exists(norm))
            {
                try
                {
                    var remaining = Directory.GetFileSystemEntries(norm);
                    if (remaining.Length == 0)
                    {
                        // Retry briefly in case Windows Explorer holds a transient handle
                        for (int attempt = 0; attempt < 4; attempt++)
                        {
                            try
                            {
                                Directory.Delete(norm, false);
                                result.FolderRemoved = true;
                                break;
                            }
                            catch
                            {
                                Thread.Sleep(250);
                            }
                        }
                    }
                    else
                    {
                        result.PreservedExternalItems = remaining.Length;
                    }
                }
                catch { }
            }

            result.Success = (result.LockedItemsCount == 0);
            if (!result.Success)
            {
                result.ErrorMessage = "Bazı LULULU dosyaları kullanımda olduğu için silinemedi. Açık pencereleri kapatıp tekrar deneyin.";
            }
            return result;
        }

        private static string FriendlyName(string folderName)
        {
            switch (folderName.ToLowerInvariant())
            {
                case ".venv":
                case ".python311":
                case ".config":
                    return "Çalışma dosyaları";
                case "models":
                    return "Görsel tanıma dosyaları";
                case "maps":
                    return "Harita kayıtları";
                case "captures":
                    return "Ekran görüntüleri";
                case "logs":
                    return "Kayıt dosyaları";
                default:
                    return "Uygulama dosyaları";
            }
        }

        /// <summary>
        /// Stops ONLY python.exe / pythonw.exe / powershell.exe processes whose ExecutablePath or CommandLine
        /// strictly references targetDir. Never touches unrelated system or user processes.
        /// </summary>
        private static int StopLululuProcesses(string normTargetDir)
        {
            int stopped = 0;
            int myPid = Process.GetCurrentProcess().Id;
            string needleWithSep = normTargetDir + Path.DirectorySeparatorChar;

            try
            {
                const string query = "SELECT ProcessId, Name, ExecutablePath, CommandLine FROM Win32_Process " +
                                     "WHERE Name='python.exe' OR Name='pythonw.exe' OR Name='powershell.exe'";
                using (var searcher = new ManagementObjectSearcher(query))
                using (var results = searcher.Get())
                {
                    foreach (ManagementObject obj in results)
                    {
                        try
                        {
                            int pid = Convert.ToInt32(obj["ProcessId"]);
                            if (pid == myPid || pid <= 4) continue;

                            string exe = Convert.ToString(obj["ExecutablePath"]) ?? "";
                            string cmd = Convert.ToString(obj["CommandLine"]) ?? "";

                            bool exeMatch = exe.StartsWith(needleWithSep, StringComparison.OrdinalIgnoreCase);
                            bool cmdMatch = cmd.IndexOf(needleWithSep, StringComparison.OrdinalIgnoreCase) >= 0 ||
                                            cmd.IndexOf("\"" + normTargetDir + "\"", StringComparison.OrdinalIgnoreCase) >= 0;

                            if (!exeMatch && !cmdMatch) continue;

                            using (var proc = Process.GetProcessById(pid))
                            {
                                try
                                {
                                    proc.CloseMainWindow();
                                    if (!proc.WaitForExit(1200))
                                    {
                                        proc.Kill();
                                        proc.WaitForExit(2000);
                                    }
                                    stopped++;
                                }
                                catch { }
                            }
                        }
                        catch { }
                    }
                }
            }
            catch { }

            return stopped;
        }

        private static bool IsReparsePoint(FileSystemInfo info)
        {
            return (info.Attributes & FileAttributes.ReparsePoint) == FileAttributes.ReparsePoint;
        }

        private static bool SafeDeleteFile(string path)
        {
            if (!File.Exists(path)) return true;
            for (int i = 0; i < 4; i++)
            {
                try
                {
                    var attr = File.GetAttributes(path);
                    if ((attr & FileAttributes.ReadOnly) == FileAttributes.ReadOnly)
                        File.SetAttributes(path, attr & ~FileAttributes.ReadOnly);
                    File.Delete(path);
                    return true;
                }
                catch
                {
                    Thread.Sleep(200);
                }
            }
            return !File.Exists(path);
        }

        /// <summary>
        /// Recursively deletes a directory WITHOUT ever following symlinks/junctions (ReparsePoints).
        /// </summary>
        private static bool SafeDeleteDirectory(string dirPath)
        {
            if (!Directory.Exists(dirPath)) return true;
            try
            {
                var di = new DirectoryInfo(dirPath);
                if (IsReparsePoint(di))
                {
                    di.Delete(false);
                    return true;
                }

                bool allOk = true;
                foreach (var fi in di.GetFiles())
                {
                    if (!SafeDeleteFile(fi.FullName))
                        allOk = false;
                }
                foreach (var sub in di.GetDirectories())
                {
                    if (!SafeDeleteDirectory(sub.FullName))
                        allOk = false;
                }

                for (int i = 0; i < 4; i++)
                {
                    try
                    {
                        if ((di.Attributes & FileAttributes.ReadOnly) == FileAttributes.ReadOnly)
                            di.Attributes &= ~FileAttributes.ReadOnly;
                        Directory.Delete(dirPath, false);
                        return allOk;
                    }
                    catch
                    {
                        Thread.Sleep(200);
                    }
                }
                return !Directory.Exists(dirPath);
            }
            catch
            {
                return !Directory.Exists(dirPath);
            }
        }

        /// <summary>
        /// Deletes LULULU.lnk on Desktop ONLY IF its TargetPath, WorkingDirectory, or Arguments
        /// strictly points to normTargetDir.
        /// </summary>
        public static int RemoveMatchingDesktopShortcuts(string normTargetDir)
        {
            int removed = 0;
            var candidates = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            Action<string> addDesk = d =>
            {
                string nd = NormalizeDir(d);
                if (!string.IsNullOrEmpty(nd) && Directory.Exists(nd))
                    candidates.Add(Path.Combine(nd, "LULULU.lnk"));
            };

            addDesk(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));
            addDesk(Environment.GetFolderPath(Environment.SpecialFolder.Desktop));
            string userProf = NormalizeDir(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile));
            if (!string.IsNullOrEmpty(userProf))
            {
                addDesk(Path.Combine(userProf, "Desktop"));
                addDesk(Path.Combine(userProf, "OneDrive", "Desktop"));
                addDesk(Path.Combine(userProf, "OneDrive", "Masaüstü"));
            }

            string needleWithSep = normTargetDir + Path.DirectorySeparatorChar;
            Type shellType = null;
            dynamic shell = null;
            try
            {
                shellType = Type.GetTypeFromProgID("WScript.Shell");
                if (shellType != null) shell = Activator.CreateInstance(shellType);
            }
            catch { }

            if (shell == null) return 0;

            foreach (string lnk in candidates)
            {
                if (!File.Exists(lnk)) continue;
                try
                {
                    dynamic sc = shell.CreateShortcut(lnk);
                    string target = NormalizeDir(Convert.ToString(sc.TargetPath) ?? "");
                    string workDir = NormalizeDir(Convert.ToString(sc.WorkingDirectory) ?? "");
                    string args = Convert.ToString(sc.Arguments) ?? "";

                    bool matches =
                        string.Equals(workDir, normTargetDir, StringComparison.OrdinalIgnoreCase) ||
                        target.StartsWith(needleWithSep, StringComparison.OrdinalIgnoreCase) ||
                        args.IndexOf(needleWithSep, StringComparison.OrdinalIgnoreCase) >= 0;

                    if (matches && SafeDeleteFile(lnk))
                        removed++;
                }
                catch { }
            }

            return removed;
        }

        private static int CleanLululuTempFolders()
        {
            int removed = 0;
            try
            {
                string tmp = Path.GetTempPath();
                string[] patterns = new[] { "lululu_setup_*", "lululu_upd_*", "lululu_pack_*" };
                foreach (string pat in patterns)
                {
                    foreach (string dir in Directory.GetDirectories(tmp, pat))
                    {
                        if (SafeDeleteDirectory(dir))
                            removed++;
                    }
                }

                string selfPath = NormalizeDir(Application.ExecutablePath);
                foreach (string exe in Directory.GetFiles(tmp, "lululu_uninst_*.exe"))
                {
                    if (string.Equals(NormalizeDir(exe), selfPath, StringComparison.OrdinalIgnoreCase))
                        continue;
                    SafeDeleteFile(exe);
                }
            }
            catch { }
            return removed;
        }
    }

    internal sealed class UninstallForm : Form
    {
        private readonly string _targetDir;
        private readonly Icon _appIcon;
        private readonly Panel _infoPanel;
        private readonly Panel _progressPanel;
        private readonly Label _lblStage;
        private readonly Label _lblPct;
        private readonly SmoothProgressBar _progress;
        private readonly Label _lblDetail;
        private readonly FlatRoundButton _btnCancel;
        private readonly FlatRoundButton _btnPrimary;

        private bool _working;
        private bool _finished;

        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int val, int size);

        public UninstallForm(string targetDir)
        {
            _targetDir = SafeUninstallerEngine.NormalizeDir(targetDir);

            Text = "LULULU Kaldır — Alfa2 Metin2 Bot";
            ClientSize = new Size(476, 224);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Theme.BgApp;
            ForeColor = Theme.TextPrimary;
            Font = Theme.PickFont(9.5f, FontStyle.Regular);
            DoubleBuffered = true;

            try
            {
                _appIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                if (_appIcon != null) Icon = _appIcon;
            }
            catch { }

            // Header
            var picIcon = new PictureBox
            {
                Location = new Point(22, 20),
                Size = new Size(44, 44),
                SizeMode = PictureBoxSizeMode.Zoom,
                BackColor = Color.Transparent
            };
            if (_appIcon != null)
            {
                try { picIcon.Image = _appIcon.ToBitmap(); } catch { }
            }
            Controls.Add(picIcon);

            var lblTitle = new Label
            {
                Text = "LULULU Kaldır",
                Location = new Point(78, 21),
                Size = new Size(350, 26),
                Font = Theme.PickFont(15f, FontStyle.Bold),
                ForeColor = Theme.TextPrimary,
                BackColor = Color.Transparent
            };
            Controls.Add(lblTitle);

            var lblSub = new Label
            {
                Text = "Alfa2 Metin2 Bot",
                Location = new Point(79, 47),
                Size = new Size(350, 20),
                Font = Theme.PickFont(9.0f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Color.Transparent
            };
            Controls.Add(lblSub);

            // Single compact card: Short summary / Live Progress
            var infoCard = new CardPanel
            {
                Location = new Point(20, 82),
                Size = new Size(436, 76)
            };
            Controls.Add(infoCard);

            _infoPanel = new Panel
            {
                Location = new Point(16, 8),
                Size = new Size(404, 60),
                BackColor = Theme.BgCard
            };
            infoCard.Controls.Add(_infoPanel);

            var lblDesc = new Label
            {
                Text = "Uygulamanın bilgisayarınızdan güvenle kaldırılmasını sağlar.",
                Location = new Point(2, 0),
                Size = new Size(400, 60),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = Theme.PickFont(9.2f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard
            };
            _infoPanel.Controls.Add(lblDesc);

            _progressPanel = new Panel
            {
                Location = new Point(16, 8),
                Size = new Size(404, 60),
                BackColor = Theme.BgCard,
                Visible = false
            };
            infoCard.Controls.Add(_progressPanel);

            _lblStage = new Label
            {
                Text = "Kaldırmaya hazırlanıyor...",
                Location = new Point(0, 0),
                Size = new Size(336, 20),
                Font = Theme.PickFont(9.6f, FontStyle.Bold),
                ForeColor = Theme.TextPrimary,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblStage);

            _lblPct = new Label
            {
                Text = "%0",
                Location = new Point(342, 0),
                Size = new Size(60, 20),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = new Font("Consolas", 8.8f, FontStyle.Bold),
                ForeColor = Theme.AccentRedTxt,
                BackColor = Theme.BgInset
            };
            _progressPanel.Controls.Add(_lblPct);

            _progress = new SmoothProgressBar
            {
                Location = new Point(0, 26),
                Size = new Size(402, 12),
                Value = 0f
            };
            _progressPanel.Controls.Add(_progress);

            _lblDetail = new Label
            {
                Text = "Lütfen bekleyin...",
                Location = new Point(0, 42),
                Size = new Size(402, 18),
                Font = Theme.PickFont(8.4f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblDetail);

            // Footer Buttons
            _btnCancel = new FlatRoundButton
            {
                Text = "Vazgeç",
                Location = new Point(232, 172),
                Size = new Size(96, 36),
                NormalBg = Theme.BtnSecBg,
                HoverBg = Theme.BtnSecHov,
                BorderColor = Theme.BorderFocus
            };
            _btnCancel.Click += (s, e) => { if (!_working) Close(); };
            Controls.Add(_btnCancel);

            _btnPrimary = new FlatRoundButton
            {
                Text = "Kaldır",
                Location = new Point(336, 172),
                Size = new Size(120, 36),
                NormalBg = Theme.AccentRed,
                HoverBg = Theme.AccentRedHov,
                BorderColor = Color.Transparent,
                TextColor = Color.White
            };
            _btnPrimary.Click += OnPrimaryClick;
            Controls.Add(_btnPrimary);

            Load += (s, e) =>
            {
                EnableDarkTitleBar();
                _btnCancel.Focus();
            };

            FormClosing += (s, e) =>
            {
                if (_working) e.Cancel = true;
            };
        }

        private void EnableDarkTitleBar()
        {
            try
            {
                int val = 1;
                if (DwmSetWindowAttribute(Handle, 20, ref val, sizeof(int)) != 0)
                    DwmSetWindowAttribute(Handle, 19, ref val, sizeof(int));
            }
            catch { }
        }

        private void UpdateProgress(float pct, string stage, string detail)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => UpdateProgress(pct, stage, detail)));
                return;
            }
            _progress.Value = pct;
            _lblPct.Text = "%" + ((int)Math.Round(Math.Max(0f, Math.Min(100f, pct)))).ToString();
            if (stage != null) _lblStage.Text = stage;
            if (detail != null) _lblDetail.Text = detail;
        }

        private async void OnPrimaryClick(object sender, EventArgs e)
        {
            if (_finished)
            {
                Close();
                return;
            }
            if (_working) return;

            var ans = MessageBox.Show(
                this,
                "Uygulamayı bilgisayarınızdan kaldırmak istediğinize emin misiniz?",
                "LULULU Kaldır",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Question,
                MessageBoxDefaultButton.Button2);
            if (ans != DialogResult.Yes) return;

            _working = true;
            _btnCancel.Enabled = false;
            _btnPrimary.Enabled = false;
            _infoPanel.Visible = false;
            _progressPanel.Visible = true;
            _progress.BarColor = Theme.AccentRed;
            _lblPct.ForeColor = Theme.AccentRedTxt;

            UninstallResult res = null;
            try
            {
                res = await Task.Run(() => SafeUninstallerEngine.ExecuteUninstall(_targetDir, UpdateProgress, true));
            }
            catch (Exception ex)
            {
                res = new UninstallResult { Success = false, ErrorMessage = ex.Message };
            }

            _working = false;
            _finished = true;

            if (res != null && res.Success)
            {
                _progress.BarColor = Theme.AccentGreen;
                _lblPct.ForeColor = Theme.AccentGreenTxt;

                string doneDetail = res.PreservedExternalItems > 0
                    ? "Uygulama kaldırıldı. Diğer dosyalarınıza dokunulmadı."
                    : "Uygulama ve masaüstü kısayolu temizlendi.";
                UpdateProgress(100f, "Kaldırma tamamlandı!", doneDetail);

                _btnCancel.Visible = false;
                _btnPrimary.Text = "Kapat";
                _btnPrimary.NormalBg = Theme.AccentGreen;
                _btnPrimary.HoverBg = Color.FromArgb(37, 157, 104);
                _btnPrimary.Enabled = true;
            }
            else
            {
                _progress.BarColor = Theme.AccentRed;
                _lblPct.ForeColor = Theme.AccentRedTxt;
                UpdateProgress(100f, "Kaldırma tamamlanamadı", res != null ? res.ErrorMessage : "Bilinmeyen hata.");
                _btnCancel.Visible = false;
                _btnPrimary.Text = "Kapat";
                _btnPrimary.NormalBg = Theme.BtnSecBg;
                _btnPrimary.HoverBg = Theme.BtnSecHov;
                _btnPrimary.BorderColor = Theme.BorderFocus;
                _btnPrimary.Enabled = true;
            }
        }
    }

    internal static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        private static void WaitParentExit(int parentPid)
        {
            if (parentPid <= 0) return;
            try
            {
                using (var p = Process.GetProcessById(parentPid))
                {
                    p.WaitForExit(5000);
                }
            }
            catch { }
        }

        private static void ScheduleSelfDelete(string exePath)
        {
            try
            {
                string tmpRoot = SafeUninstallerEngine.NormalizeDir(Path.GetTempPath());
                string normExe = SafeUninstallerEngine.NormalizeDir(exePath);
                if (!normExe.StartsWith(tmpRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    return;

                var psi = new ProcessStartInfo
                {
                    FileName = "cmd.exe",
                    Arguments = "/c ping -n 2 127.0.0.1 >nul & del /f /q \"" + normExe + "\"",
                    CreateNoWindow = true,
                    UseShellExecute = false,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                Process.Start(psi);
            }
            catch { }
        }

        [STAThread]
        private static int Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool staged = false;
            string targetArg = "";
            int parentPid = 0;
            string sandboxTestTarget = "";

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (string.Equals(a, "--staged", StringComparison.OrdinalIgnoreCase))
                    staged = true;
                else if (string.Equals(a, "--target", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                    targetArg = args[++i];
                else if (string.Equals(a, "--parent-pid", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                    int.TryParse(args[++i], out parentPid);
                else if (string.Equals(a, "--selftest-temp", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                    sandboxTestTarget = args[++i];
            }

            // Headless automated test mode: strictly restricted to subdirectories inside %TEMP%
            if (!string.IsNullOrEmpty(sandboxTestTarget))
            {
                string tmpRoot = SafeUninstallerEngine.NormalizeDir(Path.GetTempPath());
                string normTest = SafeUninstallerEngine.NormalizeDir(sandboxTestTarget);
                if (string.IsNullOrEmpty(normTest) ||
                    !normTest.StartsWith(tmpRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                {
                    return 20;
                }
                var testRes = SafeUninstallerEngine.ExecuteUninstall(normTest, (p, s, d) => { }, false);
                return testRes.Success ? 0 : 21;
            }

            string exePath = SafeUninstallerEngine.NormalizeDir(Application.ExecutablePath);
            string exeDir = SafeUninstallerEngine.NormalizeDir(Path.GetDirectoryName(exePath));
            string targetDir = string.IsNullOrEmpty(targetArg) ? exeDir : SafeUninstallerEngine.NormalizeDir(targetArg);

            // Validate before staging so invalid locations fail cleanly right away
            string reason;
            if (!SafeUninstallerEngine.ValidateLululuDirectory(targetDir, out reason))
            {
                MessageBox.Show(reason, "LULULU Kaldır", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return 2;
            }

            // If running directly from inside targetDir, stage a copy into %TEMP% so targetDir is completely unlocked
            if (!staged && string.Equals(exeDir, targetDir, StringComparison.OrdinalIgnoreCase))
            {
                try
                {
                    string stagedExe = Path.Combine(
                        Path.GetTempPath(),
                        "lululu_uninst_" + Guid.NewGuid().ToString("N").Substring(0, 10) + ".exe");
                    File.Copy(exePath, stagedExe, true);
                    int curPid = Process.GetCurrentProcess().Id;
                    Process.Start(new ProcessStartInfo
                    {
                        FileName = stagedExe,
                        Arguments = "--staged --target \"" + targetDir + "\" --parent-pid " + curPid,
                        WorkingDirectory = Path.GetTempPath(),
                        UseShellExecute = false
                    });
                    return 0;
                }
                catch (Exception ex)
                {
                    MessageBox.Show(
                        "Kaldırma aracı başlatılamadı: " + ex.Message,
                        "LULULU Kaldır",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error);
                    return 3;
                }
            }

            if (staged && parentPid > 0)
                WaitParentExit(parentPid);

            try
            {
                Application.Run(new UninstallForm(targetDir));
            }
            finally
            {
                if (staged)
                    ScheduleSelfDelete(exePath);
            }

            return 0;
        }
    }
}
