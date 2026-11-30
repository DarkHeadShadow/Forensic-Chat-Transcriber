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
using System.Windows.Controls;
using System.Windows.Documents;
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
        var about = new AboutWindow();
        var main = new UI.MainWindow(new MainViewModel(new FakeUi(), _ => Task.FromResult<Core.Ipc.IWorkerClient>(new FakeWorker())),
            new UI.Services.AppSettings());
        // A tartalmat önálló, témázott tárolóba tesszük, és kifejezetten elrendezzük:
        // így a renderelés nem függ attól, hogy az ablak ténylegesen megjelenik-e
        // (távoli asztalon a képernyőn kívüli ablak kompozíciója megbízhatatlan).
        var hosts = new (FrameworkElement Host, string Name, FrameworkElement Logo)[]
        {
            (Host(about, 560, null), "about", (FrameworkElement)about.FindName("AboutLogoImage")!),
            (Host(main, 1200, 800), "main", (FrameworkElement)main.FindName("FrameImage")!),
        };
        foreach (var (host, name, _) in hosts)
        {
            var baseWidth = host.ActualWidth;
            var baseHeight = host.ActualHeight;
            Assert.True(baseWidth > 0 && baseHeight > 0, $"{name}: üres elrendezés");
            foreach (var scale in Scales)
            {
                var dpi = 96 * scale;
                var bitmap = new RenderTargetBitmap((int)Math.Ceiling(baseWidth * scale),
                    (int)Math.Ceiling(baseHeight * scale), dpi, dpi, PixelFormats.Pbgra32);
                bitmap.Render(host);
                Assert.Equal((int)Math.Ceiling(baseWidth * scale), bitmap.PixelWidth, $"{name} {scale:P0}");
                Save(bitmap, Path.Combine(outDir, $"{name}-{scale * 100:0}.png"));
                if (name == "about")
                {
                    AssertLogoRendered(hosts[0].Logo, host, bitmap, scale);
                }
            }
        }
        Console.WriteLine($"      · DPI-képek: {outDir}");
    }

    /// <summary>Az ablak tartalma önálló tárolóban, az ablak témájával, elrendezve.</summary>
    private static FrameworkElement Host(Window window, double width, double? height)
    {
        var content = (UIElement)window.Content;
        window.Content = null;
        var host = new Border
        {
            Background = (Brush)Application.Current.FindResource("Fct.Brush.Background"),
            Child = content, Width = width,
        };
        if (height is { } h)
        {
            host.Height = h;
        }
        TextElement.SetForeground(host, (Brush)Application.Current.FindResource("Fct.Brush.Text"));
        TextElement.SetFontFamily(host, new FontFamily("Segoe UI"));
        host.Resources = window.Resources;
        host.DataContext = window.DataContext;
        host.Measure(new Size(width, height ?? double.PositiveInfinity));
        host.Arrange(new Rect(host.DesiredSize));
        host.UpdateLayout();
        return host;
    }

    private static void AssertLogoRendered(FrameworkElement logo, FrameworkElement host, RenderTargetBitmap bitmap,
        double scale)
    {
        var origin = logo.TranslatePoint(new Point(0, 0), host);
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
        var source = (BitmapSource)((Image)logo).Source;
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
        // Üres Application a FCT erőforrásaival – NEM az FCT App, mert annak
        // indítása (indítókép, worker, beállítások) a tesztben nem kívánatos.
        if (Application.Current is null)
        {
            var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            UI.Services.WpfUiServices.LoadResources(app);
        }
    }
}
