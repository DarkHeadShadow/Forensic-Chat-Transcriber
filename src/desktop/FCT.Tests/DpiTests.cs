// =============================================================================
// FCT.Tests – DPI renderteszt (docs/BRANDING.md B6).
//
// Ellenőrzött követelmény: a Névjegy ablak (logó, szöveg) és a főablak
// 100%, 125%, 150% és 200% nagyításon (96/120/144/192 DPI) arányosan
// renderelődik, a logó nem üres és nem torzul (méretarány megmarad).
// Korlát:     ez a WPF renderelő DPI-paraméterével készült teszt; a valódi
//             monitorbeállítás-váltás (Windows „Méretezés”, monitoronkénti DPI)
//             kézi ellenőrzés, mert a rendszerbeállítás módosítása nem
//             automatizálható jogosultság nélkül. A képek a teszt ideiglenes
//             mappájába kerülnek (vizuális ellenőrzéshez), a repositoryba nem.
// =============================================================================

using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using FCT.Core.ViewModels;
using FCT.UI.Views;

namespace FCT.Tests;

/// <summary>DPI-renderelési tesztek.</summary>
public static class DpiTests
{
    private static readonly double[] Scales = [1.0, 1.25, 1.5, 2.0];

    /// <summary>A Névjegy ablak és a főablak minden nagyításon arányos, a logó látható.</summary>
    [Test]
    public static void RendersAtStandardScales()
    {
        EnsureApplication();
        var outDir = Env.TempDir("dpi");
        var about = new AboutWindow { WindowStartupLocation = WindowStartupLocation.Manual, Left = -10000 };
        var main = new UI.MainWindow(new MainViewModel(new FakeUi(), _ => Task.FromResult<Core.Ipc.IWorkerClient>(new FakeWorker())),
            new UI.Services.AppSettings()) { Left = -10000, Width = 1200, Height = 800 };
        try
        {
            about.Show();
            main.Show();
            foreach (var (window, name) in new (Window, string)[] { (about, "about"), (main, "main") })
            {
                // Az ablak gyökér-vizuálisa (a háttérrel együtt), hogy a kép a valós megjelenést adja.
                var content = (FrameworkElement)VisualTreeHelper.GetChild(window, 0);
                content.UpdateLayout();
                var baseWidth = content.ActualWidth;
                var baseHeight = content.ActualHeight;
                Assert.True(baseWidth > 0 && baseHeight > 0, $"{name}: üres elrendezés");
                foreach (var scale in Scales)
                {
                    var dpi = 96 * scale;
                    var bitmap = new RenderTargetBitmap((int)Math.Ceiling(baseWidth * scale),
                        (int)Math.Ceiling(baseHeight * scale), dpi, dpi, PixelFormats.Pbgra32);
                    bitmap.Render(content);
                    Assert.Equal((int)Math.Ceiling(baseWidth * scale), bitmap.PixelWidth, $"{name} {scale:P0}");
                    Save(bitmap, Path.Combine(outDir, $"{name}-{scale * 100:0}.png"));
                    if (name == "about")
                    {
                        AssertLogoRendered(about, bitmap, scale);
                    }
                }
            }
            Console.WriteLine($"      · DPI-képek: {outDir}");
        }
        finally
        {
            about.Close();
            main.Close();
        }
    }

    private static void AssertLogoRendered(AboutWindow about, RenderTargetBitmap bitmap, double scale)
    {
        var logo = (FrameworkElement)about.FindName("AboutLogoImage")!;
        var origin = logo.TranslatePoint(new Point(0, 0), (UIElement)VisualTreeHelper.GetChild(about, 0));
        var rect = new Int32Rect((int)(origin.X * scale), (int)(origin.Y * scale),
            (int)(logo.ActualWidth * scale), (int)(logo.ActualHeight * scale));
        Assert.True(rect.Width > 50 && rect.Height > 20, $"a logó mérete {scale:P0}-on");
        var pixels = new byte[rect.Width * rect.Height * 4];
        bitmap.CopyPixels(rect, pixels, rect.Width * 4, 0);
        var colours = new HashSet<int>();
        for (var i = 0; i < pixels.Length; i += 4 * 97)
        {
            colours.Add(pixels[i] | pixels[i + 1] << 8 | pixels[i + 2] << 16);
        }
        Assert.True(colours.Count > 8, $"a logó nem üres ({scale:P0})");
        // A méretarány megmarad (Stretch=Uniform): a forráskép aránya ±2%.
        var source = (BitmapSource)((System.Windows.Controls.Image)logo).Source;
        var expected = source.PixelWidth / (double)source.PixelHeight;
        Assert.True(Math.Abs(logo.ActualWidth / logo.ActualHeight - expected) / expected < 0.02, "torzítatlan logó");
    }

    private static void Save(BitmapSource bitmap, string path)
    {
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var stream = File.Create(path);
        encoder.Save(stream);
    }

    /// <summary>WPF alkalmazás-erőforrások betöltése a tesztfolyamatban (téma, szöveg, stílus).</summary>
    private static void EnsureApplication()
    {
        if (Application.Current is null)
        {
            var app = new UI.App();
            app.InitializeComponent();
            app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
        }
    }
}
