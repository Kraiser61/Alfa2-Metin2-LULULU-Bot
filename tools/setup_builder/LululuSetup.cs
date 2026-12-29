// LULULU - Alfa2 Metin2 Bot | Modern Dark-Graphite Online Installer (Zero CMD)
// Compiled with Windows built-in .NET Framework 4.x csc.exe (zero external dependencies)
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Collections.Generic;

[assembly: System.Reflection.AssemblyTitle("LULULU Kurulum")]
[assembly: System.Reflection.AssemblyDescription("Alfa2 Metin2 - LULULU Bot Çevrimiçi Kurulum Aracı")]
[assembly: System.Reflection.AssemblyProduct("Alfa2 Metin2 - LULULU Bot")]
[assembly: System.Reflection.AssemblyVersion("4.0.1.0")]
[assembly: System.Reflection.AssemblyFileVersion("4.0.1.0")]

namespace LululuSetup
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
        public static readonly Color AccentGreenHov = Color.FromArgb(37, 157, 104); // #259D68
        public static readonly Color AccentGreenTxt = Color.FromArgb(110, 231, 183);// #6EE7B7

        public static readonly Color AccentBlue     = Color.FromArgb(46, 103, 178); // #2E67B2
        public static readonly Color AccentBlueBg   = Color.FromArgb(27, 50, 82);   // #1B3252
        public static readonly Color AccentBlueTxt  = Color.FromArgb(147, 197, 253);// #93C5FD

        public static readonly Color AccentRed      = Color.FromArgb(189, 59, 59);  // #BD3B3B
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
            BarColor = Theme.AccentGreen;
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

    internal sealed class SetupForm : Form
    {
        private const string RepoSlug = "Kraiser61/Alfa2-Metin2-LULULU-Bot";
        private const string RuntimeZipUrl = "https://github.com/" + RepoSlug + "/releases/download/runtime-v1/lululu_runtime_v1.zip";
        private const string VersionJsonUrl = "https://github.com/" + RepoSlug + "/releases/latest/download/version.json";

        private readonly Icon _appIcon;
        private readonly TextBox _txtPath;
        private readonly FlatRoundButton _btnBrowse;
        private readonly CheckBox _chkShortcut;
        private readonly CheckBox _chkLaunch;
        private readonly Label _lblBadge;
        private readonly CardPanel _infoCard;
        private readonly Label _lblStage;
        private readonly Label _lblDetail;
        private readonly Label _lblPct;
        private readonly SmoothProgressBar _progress;
        private readonly Panel _featuresPanel;
        private readonly Panel _progressPanel;
        private readonly FlatRoundButton _btnCancel;
        private readonly FlatRoundButton _btnPrimary;

        private CancellationTokenSource _cts;
        private bool _installing;
        private bool _finished;
        private string _installedDir = "";

        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int val, int size);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        public SetupForm()
        {
            Text = "LULULU Kurulum — Alfa2 Metin2 Bot";
            ClientSize = new Size(520, 386);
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

            string defaultDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "LULULU");

            // Header bar (Icon + Title + Badge)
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
                Text = "LULULU Kurulum",
                Location = new Point(78, 21),
                Size = new Size(290, 26),
                Font = Theme.PickFont(15f, FontStyle.Bold),
                ForeColor = Theme.TextPrimary,
                BackColor = Color.Transparent
            };
            Controls.Add(lblTitle);

            var lblSub = new Label
            {
                Text = "Alfa2 Metin2 Bot",
                Location = new Point(79, 47),
                Size = new Size(320, 20),
                Font = Theme.PickFont(9.0f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Color.Transparent
            };
            Controls.Add(lblSub);

            _lblBadge = new Label
            {
                Text = "v4",
                Location = new Point(448, 28),
                Size = new Size(50, 24),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = new Font("Consolas", 8.8f, FontStyle.Bold),
                ForeColor = Theme.AccentBlueTxt,
                BackColor = Theme.AccentBlueBg
            };
            Controls.Add(_lblBadge);

            // Card 1: Install Location + Options
            var pathCard = new CardPanel
            {
                Location = new Point(20, 82),
                Size = new Size(480, 114)
            };
            Controls.Add(pathCard);

            var lblPathTitle = new Label
            {
                Text = "Kurulum Klasörü",
                Location = new Point(16, 13),
                Size = new Size(240, 18),
                Font = Theme.PickFont(9f, FontStyle.Bold),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard
            };
            pathCard.Controls.Add(lblPathTitle);

            var pathInset = new CardPanel
            {
                Location = new Point(16, 36),
                Size = new Size(364, 34),
                FillColor = Theme.BgInset,
                BorderColor = Theme.BorderFocus,
                CornerRadius = 6
            };
            pathCard.Controls.Add(pathInset);

            _txtPath = new TextBox
            {
                Text = defaultDir,
                Location = new Point(10, 8),
                Size = new Size(344, 20),
                BorderStyle = BorderStyle.None,
                BackColor = Theme.BgInset,
                ForeColor = Theme.TextPrimary,
                Font = Theme.PickFont(9.2f, FontStyle.Regular)
            };
            pathInset.Controls.Add(_txtPath);

            _btnBrowse = new FlatRoundButton
            {
                Text = "Gözat",
                Location = new Point(388, 36),
                Size = new Size(76, 34),
                NormalBg = Theme.BtnSecBg,
                HoverBg = Theme.BtnSecHov,
                BorderColor = Theme.BorderFocus
            };
            _btnBrowse.Click += OnBrowse;
            pathCard.Controls.Add(_btnBrowse);

            _chkShortcut = new CheckBox
            {
                Text = "Masaüstüne kısayol oluştur",
                Checked = true,
                Location = new Point(17, 81),
                Size = new Size(215, 22),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard,
                Font = Theme.PickFont(8.8f, FontStyle.Regular),
                Cursor = Cursors.Hand
            };
            pathCard.Controls.Add(_chkShortcut);

            _chkLaunch = new CheckBox
            {
                Text = "Kurulum bitince uygulamayı aç",
                Checked = true,
                Location = new Point(242, 81),
                Size = new Size(225, 22),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard,
                Font = Theme.PickFont(8.8f, FontStyle.Regular),
                Cursor = Cursors.Hand
            };
            pathCard.Controls.Add(_chkLaunch);

            // Card 2: Feature Summary (idle) / Live Progress (installing)
            _infoCard = new CardPanel
            {
                Location = new Point(20, 210),
                Size = new Size(480, 108)
            };
            Controls.Add(_infoCard);

            _featuresPanel = new Panel
            {
                Location = new Point(16, 12),
                Size = new Size(448, 84),
                BackColor = Theme.BgCard
            };
            _infoCard.Controls.Add(_featuresPanel);

            string[] bullets = new[]
            {
                "Metin taşlarını otomatik tarar, bulur ve keser.",
                "Takılma, duvar ve dolu metin durumlarında otomatik yön değiştirir.",
                "Bot kontrol çıkınca durup uyarır, çözünce devam eder."
            };
            for (int i = 0; i < bullets.Length; i++)
            {
                var dot = new Label
                {
                    Text = "●",
                    Location = new Point(2, 4 + i * 26),
                    Size = new Size(16, 20),
                    Font = new Font("Segoe UI", 7.5f, FontStyle.Regular),
                    ForeColor = Theme.AccentGreenTxt,
                    BackColor = Theme.BgCard
                };
                var txt = new Label
                {
                    Text = bullets[i],
                    Location = new Point(20, 2 + i * 26),
                    Size = new Size(428, 22),
                    Font = Theme.PickFont(8.8f, FontStyle.Regular),
                    ForeColor = Theme.TextSecondary,
                    BackColor = Theme.BgCard
                };
                _featuresPanel.Controls.Add(dot);
                _featuresPanel.Controls.Add(txt);
            }

            _progressPanel = new Panel
            {
                Location = new Point(16, 14),
                Size = new Size(448, 82),
                BackColor = Theme.BgCard,
                Visible = false
            };
            _infoCard.Controls.Add(_progressPanel);

            _lblStage = new Label
            {
                Text = "Kuruluma hazırlanıyor...",
                Location = new Point(0, 2),
                Size = new Size(375, 22),
                Font = Theme.PickFont(10f, FontStyle.Bold),
                ForeColor = Theme.TextPrimary,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblStage);

            _lblPct = new Label
            {
                Text = "%0",
                Location = new Point(386, 2),
                Size = new Size(60, 22),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = new Font("Consolas", 8.8f, FontStyle.Bold),
                ForeColor = Theme.AccentGreenTxt,
                BackColor = Theme.BgInset
            };
            _progressPanel.Controls.Add(_lblPct);

            _progress = new SmoothProgressBar
            {
                Location = new Point(0, 34),
                Size = new Size(446, 12),
                Value = 0f
            };
            _progressPanel.Controls.Add(_progress);

            _lblDetail = new Label
            {
                Text = "Lütfen bekleyin, kurulum penceresini kapatmayın.",
                Location = new Point(0, 54),
                Size = new Size(446, 22),
                Font = Theme.PickFont(8.6f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblDetail);

            // Footer (clean, minimal)
            _btnCancel = new FlatRoundButton
            {
                Text = "Kapat",
                Location = new Point(276, 333),
                Size = new Size(88, 36),
                NormalBg = Theme.BtnSecBg,
                HoverBg = Theme.BtnSecHov,
                BorderColor = Theme.BorderFocus
            };
            _btnCancel.Click += OnCancelOrClose;
            Controls.Add(_btnCancel);

            _btnPrimary = new FlatRoundButton
            {
                Text = "Kurulumu Başlat",
                Location = new Point(372, 333),
                Size = new Size(128, 36),
                NormalBg = Theme.AccentGreen,
                HoverBg = Theme.AccentGreenHov,
                BorderColor = Color.Transparent,
                TextColor = Color.White
            };
            _btnPrimary.Click += OnPrimaryClick;
            Controls.Add(_btnPrimary);

            Load += (s, e) =>
            {
                EnableDarkTitleBar();
                _txtPath.SelectionStart = _txtPath.Text.Length;
                _txtPath.SelectionLength = 0;
                _btnPrimary.Focus();
            };
            FormClosing += (s, e) =>
            {
                if (_installing && _cts != null)
                {
                    var ans = MessageBox.Show(
                        this,
                        "Kurulum devam ediyor. İptal edip kapatmak istiyor musunuz?",
                        "LULULU Kurulum",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Warning);
                    if (ans != DialogResult.Yes) { e.Cancel = true; return; }
                    _cts.Cancel();
                }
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

        private void OnBrowse(object sender, EventArgs e)
        {
            using (var dlg = new FolderBrowserDialog())
            {
                dlg.Description = "LULULU kurulum klasörünü seçin";
                dlg.SelectedPath = _txtPath.Text;
                if (dlg.ShowDialog(this) == DialogResult.OK)
                {
                    string picked = dlg.SelectedPath;
                    if (!picked.EndsWith("LULULU", StringComparison.OrdinalIgnoreCase))
                        picked = Path.Combine(picked, "LULULU");
                    _txtPath.Text = picked;
                }
            }
        }

        private void OnCancelOrClose(object sender, EventArgs e)
        {
            if (_installing && _cts != null)
            {
                _btnCancel.Enabled = false;
                _lblDetail.Text = "Kurulum iptal ediliyor...";
                _cts.Cancel();
                return;
            }
            Close();
        }

        private async void OnPrimaryClick(object sender, EventArgs e)
        {
            if (_finished)
            {
                LaunchApp(_installedDir);
                Close();
                return;
            }
            if (_installing) return;

            string targetDir = _txtPath.Text.Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show(this, "Lütfen geçerli bir kurulum klasörü seçin.", "LULULU Kurulum",
                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _installing = true;
            _cts = new CancellationTokenSource();
            _txtPath.Enabled = false;
            _btnBrowse.Enabled = false;
            _chkShortcut.Enabled = false;
            _chkLaunch.Enabled = false;
            _btnPrimary.Enabled = false;
            _btnCancel.Text = "İptal";
            _featuresPanel.Visible = false;
            _progressPanel.Visible = true;
            _progress.BarColor = Theme.AccentGreen;
            _lblPct.ForeColor = Theme.AccentGreenTxt;

            bool makeShortcut = _chkShortcut.Checked;
            bool autoLaunch = _chkLaunch.Checked;
            string tempDir = Path.Combine(Path.GetTempPath(), "lululu_setup_" + Guid.NewGuid().ToString("N").Substring(0, 10));

            try
            {
                await Task.Run(() => RunInstall(targetDir, tempDir, makeShortcut, _cts.Token));

                _installedDir = targetDir;
                _installing = false;
                _finished = true;
                UpdateProgress(100f, "Kurulum tamamlandı!", "LULULU kullanıma hazır. İyi oyunlar!");
                _btnPrimary.Text = "Uygulamayı Aç";
                _btnPrimary.Enabled = true;
                _btnCancel.Text = "Kapat";
                _btnCancel.Enabled = true;
                _lblBadge.Text = "HAZIR";
                _lblBadge.ForeColor = Theme.AccentGreenTxt;
                _lblBadge.BackColor = Color.FromArgb(22, 59, 43);

                if (autoLaunch)
                {
                    await Task.Delay(700);
                    LaunchApp(targetDir);
                    Close();
                }
            }
            catch (OperationCanceledException)
            {
                _installing = false;
                _progress.BarColor = Theme.AccentBlue;
                _lblStage.Text = "Kurulum iptal edildi";
                _lblDetail.Text = "İstediğiniz zaman tekrar başlatabilirsiniz.";
                RestoreIdleButtons();
            }
            catch (Exception ex)
            {
                _installing = false;
                _progress.BarColor = Theme.AccentRed;
                _lblPct.ForeColor = Theme.AccentRedTxt;
                _lblStage.Text = "Kurulum başarısız oldu";
                _lblDetail.Text = ex.Message;
                RestoreIdleButtons();
            }
            finally
            {
                try { if (Directory.Exists(tempDir)) Directory.Delete(tempDir, true); } catch { }
                if (_cts != null) { _cts.Dispose(); _cts = null; }
            }
        }

        private void RestoreIdleButtons()
        {
            _txtPath.Enabled = true;
            _btnBrowse.Enabled = true;
            _chkShortcut.Enabled = true;
            _chkLaunch.Enabled = true;
            _btnPrimary.Enabled = true;
            _btnPrimary.Text = "Tekrar Dene";
            _btnCancel.Text = "Kapat";
            _btnCancel.Enabled = true;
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

        private void RunInstall(string targetDir, string tempDir, bool makeShortcut, CancellationToken ct)
        {
            ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072 | (SecurityProtocolType)768;
            Directory.CreateDirectory(targetDir);
            Directory.CreateDirectory(tempDir);

            // 1. Download runtime (.python311 + models)
            bool hasRuntime = File.Exists(Path.Combine(targetDir, ".python311", "python.exe"))
                           && File.Exists(Path.Combine(targetDir, "models", "genel.onnx"));
            if (!hasRuntime)
            {
                string rtZip = Path.Combine(tempDir, "lululu_runtime.zip");
                UpdateProgress(3f, "Gerekli dosyalar indiriliyor...", "Sunucuya bağlanılıyor...");
                DownloadFile(RuntimeZipUrl, rtZip, 3f, 44f, "Gerekli dosyalar indiriliyor...", ct);

                UpdateProgress(45f, "Dosyalar hazırlanıyor...", "Lütfen bekleyin...");
                SafeExtractZip(rtZip, targetDir, ct);
            }
            else
            {
                UpdateProgress(48f, "Mevcut dosyalar bulundu", "Güncel sürüm alınıyor...");
            }

            ct.ThrowIfCancellationRequested();

            // 2. Fetch latest version.json and patch zip
            UpdateProgress(50f, "Son sürüm kontrol ediliyor...", "Bağlantı kuruluyor...");
            string cbUrl = VersionJsonUrl + "?_cb=" + DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            string manifestJson = DownloadString(cbUrl);
            var serializer = new JavaScriptSerializer();
            var manifest = serializer.Deserialize<Dictionary<string, object>>(manifestJson);
            if (manifest == null || !manifest.ContainsKey("zip_url"))
                throw new Exception("Sürüm bilgisi alınamadı. İnternet bağlantınızı kontrol edin.");

            string remoteVer = manifest.ContainsKey("version") ? Convert.ToString(manifest["version"]) : "4.0.1";
            string patchUrl = Convert.ToString(manifest["zip_url"]);
            string expectedHash = manifest.ContainsKey("sha256") ? Convert.ToString(manifest["sha256"]).Trim().ToUpperInvariant() : "";

            string patchZip = Path.Combine(tempDir, "lululu_patch.zip");
            DownloadFile(patchUrl, patchZip, 52f, 60f, "Uygulama indiriliyor (v" + remoteVer + ")...", ct);

            if (!string.IsNullOrEmpty(expectedHash))
            {
                UpdateProgress(61f, "Dosyalar doğrulanıyor...", "Güvenlik kontrolü yapılıyor...");
                string actual = ComputeSha256(patchZip);
                if (!string.Equals(actual, expectedHash, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("İndirilen dosya bozuk görünüyor. Lütfen tekrar deneyin.");
            }

            UpdateProgress(63f, "Uygulama kuruluyor...", "Son düzenlemeler yapılıyor...");
            SafeExtractZip(patchZip, targetDir, ct);
            File.WriteAllText(Path.Combine(targetDir, "version.json"), manifestJson, new UTF8Encoding(false));

            ct.ThrowIfCancellationRequested();

            // 3. Create .venv & install required packages (CUDA auto-detect with CPU fallback)
            string embPy = Path.Combine(targetDir, ".python311", "python.exe");
            string venvDir = Path.Combine(targetDir, ".venv");
            string venvPy = Path.Combine(venvDir, "Scripts", "python.exe");

            if (!File.Exists(venvPy))
            {
                UpdateProgress(66f, "Kurulum hazırlanıyor...", "Bu işlem yalnızca ilk seferde yapılır...");
                RunHidden(embPy, "-m venv \"" + venvDir + "\"", targetDir, ct);
            }

            bool hasCorePkgs = (RunHiddenExitCode(venvPy, "-c \"import numpy, cv2, PIL, mss, onnxruntime\"", targetDir) == 0);
            if (!hasCorePkgs)
            {
                bool hasNvidia = CheckHasNvidia();
                WriteReqFiles(targetDir);

                if (hasNvidia)
                {
                    UpdateProgress(72f, "Ekran kartı desteği kuruluyor...", "İnternet hızınıza göre birkaç dakika sürebilir...");
                    int rcCuda = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cuda.txt", targetDir, ct, true);
                    if (rcCuda == 0)
                    {
                        UpdateProgress(82f, "Hızlandırma dosyaları yükleniyor...", "Lütfen bekleyin, biraz sürebilir...");
                        int rcTorch = RunHidden(venvPy, "-m pip install --no-cache-dir torch==2.5.1+cu124 --index-url https://download.pytorch.org/whl/cu124", targetDir, ct, true);
                        if (rcTorch != 0)
                        {
                            UpdateProgress(88f, "Standart kurulum yapılıyor...", "Gerekli bileşenler yükleniyor...");
                            int rcCpuFb = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cpu.txt", targetDir, ct, true);
                            if (rcCpuFb != 0) throw new Exception("Kurulum tamamlanamadı. İnternet bağlantınızı kontrol edin.");
                        }
                    }
                    else
                    {
                        UpdateProgress(76f, "Standart kurulum yapılıyor...", "Gerekli bileşenler yükleniyor...");
                        int rcCpuFb = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cpu.txt", targetDir, ct, true);
                        if (rcCpuFb != 0) throw new Exception("Kurulum tamamlanamadı. İnternet bağlantınızı kontrol edin.");
                    }
                }
                else
                {
                    UpdateProgress(74f, "Standart kurulum yapılıyor...", "Gerekli bileşenler yükleniyor...");
                    int rcCpu = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cpu.txt", targetDir, ct, true);
                    if (rcCpu != 0) throw new Exception("Kurulum tamamlanamadı. İnternet bağlantınızı kontrol edin.");
                }
            }
            else
            {
                UpdateProgress(90f, "Dosyalar hazır", "Mevcut kurulum doğrulandı.");
            }

            ct.ThrowIfCancellationRequested();

            // 4. Desktop Shortcut
            if (makeShortcut)
            {
                UpdateProgress(95f, "Masaüstü kısayolu ekleniyor...", "Az kaldı...");
                CreateDesktopShortcut(targetDir);
            }
        }

        private static void WriteReqFiles(string targetDir)
        {
            string cpuReq = Path.Combine(targetDir, "requirements-cpu.txt");
            string cudaReq = Path.Combine(targetDir, "requirements-cuda.txt");
            if (!File.Exists(cpuReq))
                File.WriteAllText(cpuReq, "numpy==1.26.4\r\nopencv-python==4.10.0.84\r\npillow==10.4.0\r\nmss==9.0.2\r\nonnxruntime>=1.20.1\r\n", new UTF8Encoding(false));
            if (!File.Exists(cudaReq))
                File.WriteAllText(cudaReq, "numpy==1.26.4\r\nopencv-python==4.10.0.84\r\npillow==10.4.0\r\nmss==9.0.2\r\nonnxruntime-gpu>=1.20.1\r\n", new UTF8Encoding(false));
        }

        private static bool CheckHasNvidia()
        {
            try
            {
                if (RunHiddenExitCode("nvidia-smi", "", Environment.SystemDirectory) == 0)
                    return true;
                string p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe");
                if (File.Exists(p) && RunHiddenExitCode(p, "", Environment.SystemDirectory) == 0)
                    return true;
            }
            catch { }
            return false;
        }

        private void DownloadFile(string url, string destPath, float pStart, float pEnd, string stage, CancellationToken ct)
        {
            var req = (HttpWebRequest)WebRequest.Create(url);
            req.UserAgent = "LULULU-Setup/4";
            req.AllowAutoRedirect = true;
            req.Timeout = 30000;
            req.ReadWriteTimeout = 60000;

            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var stream = resp.GetResponseStream())
            using (var outFs = File.Create(destPath))
            {
                long total = resp.ContentLength;
                var buf = new byte[32768];
                long readTotal = 0;
                int n;
                long lastUiTick = 0;
                while ((n = stream.Read(buf, 0, buf.Length)) > 0)
                {
                    ct.ThrowIfCancellationRequested();
                    outFs.Write(buf, 0, n);
                    readTotal += n;
                    long nowTick = Environment.TickCount;
                    if (nowTick - lastUiTick >= 60 || (total > 0 && readTotal == total))
                    {
                        lastUiTick = nowTick;
                        if (total > 0)
                        {
                            float frac = Math.Min(1f, (float)readTotal / total);
                            float p = pStart + frac * (pEnd - pStart);
                            string detail = total >= 1048576
                                ? string.Format("{0:0.0} / {1:0.0} MB", readTotal / 1048576.0, total / 1048576.0)
                                : string.Format("{0:0} / {1:0} KB", readTotal / 1024.0, total / 1024.0);
                            UpdateProgress(p, stage, detail);
                        }
                        else
                        {
                            UpdateProgress((pStart + pEnd) * 0.5f, stage, string.Format("{0:0.0} MB indirildi...", readTotal / 1048576.0));
                        }
                    }
                }
            }
        }

        private static string DownloadString(string url)
        {
            var req = (HttpWebRequest)WebRequest.Create(url);
            req.UserAgent = "LULULU-Setup/4";
            req.AllowAutoRedirect = true;
            req.Timeout = 15000;
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
            {
                return sr.ReadToEnd();
            }
        }

        private static string ComputeSha256(string filePath)
        {
            using (var sha = SHA256.Create())
            using (var fs = File.OpenRead(filePath))
            {
                return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToUpperInvariant();
            }
        }

        private static void SafeExtractZip(string zipPath, string destDir, CancellationToken ct)
        {
            string fullDest = Path.GetFullPath(destDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            using (var archive = ZipFile.OpenRead(zipPath))
            {
                foreach (var entry in archive.Entries)
                {
                    ct.ThrowIfCancellationRequested();
                    string entryPath = Path.GetFullPath(Path.Combine(destDir, entry.FullName));
                    if (!entryPath.StartsWith(fullDest, StringComparison.OrdinalIgnoreCase))
                        throw new Exception("Arşivde geçersiz dosya yolu: " + entry.FullName);

                    if (string.IsNullOrEmpty(entry.Name))
                    {
                        Directory.CreateDirectory(entryPath);
                        continue;
                    }
                    // Never overwrite existing user config or map data on reinstall
                    string rel = entry.FullName.Replace('/', '\\').TrimStart('\\');
                    if ((string.Equals(rel, "config.json", StringComparison.OrdinalIgnoreCase) ||
                         rel.StartsWith("maps\\", StringComparison.OrdinalIgnoreCase)) &&
                        File.Exists(entryPath))
                    {
                        continue;
                    }
                    Directory.CreateDirectory(Path.GetDirectoryName(entryPath));
                    entry.ExtractToFile(entryPath, true);
                }
            }
        }

        private static int RunHidden(string exe, string args, string cwd, CancellationToken ct, bool allowFail = false)
        {
            var psi = new ProcessStartInfo
            {
                FileName = exe,
                Arguments = args,
                WorkingDirectory = cwd,
                CreateNoWindow = true,
                UseShellExecute = false
            };
            using (var proc = Process.Start(psi))
            {
                while (!proc.WaitForExit(150))
                {
                    if (ct.IsCancellationRequested)
                    {
                        try { proc.Kill(); } catch { }
                        ct.ThrowIfCancellationRequested();
                    }
                }
                if (!allowFail && proc.ExitCode != 0)
                    throw new Exception("Kurulum adımı hata verdi (kod: " + proc.ExitCode + ").");
                return proc.ExitCode;
            }
        }

        private static int RunHiddenExitCode(string exe, string args, string cwd)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = args,
                    WorkingDirectory = cwd,
                    CreateNoWindow = true,
                    UseShellExecute = false
                };
                using (var proc = Process.Start(psi))
                {
                    if (!proc.WaitForExit(6000)) { try { proc.Kill(); } catch { } return -1; }
                    return proc.ExitCode;
                }
            }
            catch { return -1; }
        }

        private static void CreateDesktopShortcut(string targetDir)
        {
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string lnkPath = Path.Combine(desktop, "LULULU.lnk");
            string pyw = Path.Combine(targetDir, ".venv", "Scripts", "pythonw.exe");
            string mainPy = Path.Combine(targetDir, "main.py");
            string ico = Path.Combine(targetDir, "templates", "app_icon.ico");

            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(shellType);
            dynamic sc = shell.CreateShortcut(lnkPath);
            sc.TargetPath = pyw;
            sc.Arguments = "\"" + mainPy + "\"";
            sc.WorkingDirectory = targetDir;
            if (File.Exists(ico)) sc.IconLocation = ico + ",0";
            sc.WindowStyle = 1;
            sc.Description = "Alfa2 Metin2 - LULULU Bot";
            sc.Save();
        }

        private static void LaunchApp(string targetDir)
        {
            try
            {
                string pyw = Path.Combine(targetDir, ".venv", "Scripts", "pythonw.exe");
                string mainPy = Path.Combine(targetDir, "main.py");
                if (File.Exists(pyw) && File.Exists(mainPy))
                {
                    Process.Start(new ProcessStartInfo
                    {
                        FileName = pyw,
                        Arguments = "\"" + mainPy + "\"",
                        WorkingDirectory = targetDir,
                        UseShellExecute = false,
                        CreateNoWindow = true
                    });
                }
            }
            catch { }
        }

        [STAThread]
        private static void Main()
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
        }
    }
}
