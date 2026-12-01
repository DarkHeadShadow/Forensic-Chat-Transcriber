// =============================================================================
// FCT.UI – a főablak kódja (csak nézetfeladatok; a logika a nézetmodellben).
//
// Feladatok:  - a videó PTS szerinti pozicionálása (SeekRequested esemény);
//             - kilépéskor figyelmeztetés mentetlen módosításra, majd a worker
//               rendezett leállítása;
//             - a beállítások (utolsó ügy, nyelv, téma) mentése;
//             - Névjegy ablak.
// =============================================================================

using System.ComponentModel;
using System.Windows;
using FCT.Core.ViewModels;
using FCT.UI.Services;
using FCT.UI.Views;

namespace FCT.UI;

/// <summary>A főablak.</summary>
public partial class MainWindow : Window
{
    private readonly MainViewModel _viewModel;
    private readonly AppSettings _settings;
    private bool _closingConfirmed;

    /// <summary>Létrehozza a főablakot.</summary>
    /// <param name="viewModel">A nézetmodell.</param>
    /// <param name="settings">A felhasználói beállítások.</param>
    public MainWindow(MainViewModel viewModel, AppSettings settings)
    {
        // Az értékátalakítók az InitializeComponent ELŐTT kerülnek az erőforrásokba
        // (a XAML StaticResource-ként hivatkozik rájuk) – lásd a MainWindow.xaml megjegyzését.
        Resources.Add("PathToImage", new PathToImageConverter());
        Resources.Add("Index", new IndexConverter());
        Resources.Add("NullToVisibility", new NullToVisibilityConverter());
        Resources.Add("InverseBoolToVisibility", new InverseBoolToVisibilityConverter());
        Resources.Add("BoolToVisibility", new System.Windows.Controls.BooleanToVisibilityConverter());
        InitializeComponent();
        _viewModel = viewModel;
        _settings = settings;
        DataContext = viewModel;
        _viewModel.SeekRequested += OnSeekRequested;
        _viewModel.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(MainViewModel.Overlay))
            {
                // A layout frissülése után görgetünk (a kép mérete ekkor ismert).
                Dispatcher.BeginInvoke(ScrollToOverlay, System.Windows.Threading.DispatcherPriority.Loaded);
            }
        };
        Closing += OnClosing;
    }

    /// <summary>Indítás: worker és (ha van) az ügy megnyitása; hiba a hibasávban jelenik meg.</summary>
    /// <param name="caseDir">Megnyitandó ügy.</param>
    public async void Initialize(string? caseDir)
    {
        // async void csak itt, az ablak-eseményhatáron; a hibát a nézetmodell jelzi.
        try
        {
            await _viewModel.InitializeAsync(caseDir);
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, ex.Message, "FCT", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void OnSeekRequested(object? sender, long positionUs)
    {
        // A videó pozicionálása közelítő (kulcskocka); a pontos forrás a PNG.
        Video.Position = TimeSpan.FromTicks(positionUs * 10);
        Video.Pause();
        VideoPosition.Text = MainViewModel.FormatPosition(positionUs);
    }

    private void ScrollToOverlay()
    {
        // A forrás-befoglaló a látható területre kerül (a nagyítással számolva).
        if (_viewModel.Overlay is not { Length: 4 } box)
        {
            return;
        }
        var zoom = _viewModel.Zoom;
        FrameScroll.ScrollToVerticalOffset(Math.Max(0, (box[1] + box[3] / 2.0) * zoom - FrameScroll.ViewportHeight / 2));
        FrameScroll.ScrollToHorizontalOffset(Math.Max(0, (box[0] + box[2] / 2.0) * zoom - FrameScroll.ViewportWidth / 2));
    }

    private Point? _dragStart;

    private void OnFrameMouseDown(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        // Téglalap-kijelölés a képkockán: a koordináták a kép saját (pixel)
        // rendszerében értendők, a nagyítástól függetlenül.
        _dragStart = e.GetPosition(FrameImage);
        ((UIElement)sender).CaptureMouse();
    }

    private void OnFrameMouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (_dragStart is { } start && e.LeftButton == System.Windows.Input.MouseButtonState.Pressed)
        {
            UpdateDraft(start, e.GetPosition(FrameImage));
        }
    }

    private void OnFrameMouseUp(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (_dragStart is { } start)
        {
            UpdateDraft(start, e.GetPosition(FrameImage));
        }
        _dragStart = null;
        ((UIElement)sender).ReleaseMouseCapture();
    }

    private void UpdateDraft(Point a, Point b)
    {
        var width = FrameImage.ActualWidth;
        var height = FrameImage.ActualHeight;
        static double Clamp(double v, double max) => Math.Clamp(v, 0, max);
        var x1 = Clamp(Math.Min(a.X, b.X), width);
        var y1 = Clamp(Math.Min(a.Y, b.Y), height);
        var x2 = Clamp(Math.Max(a.X, b.X), width);
        var y2 = Clamp(Math.Max(a.Y, b.Y), height);
        _viewModel.SetDraftBbox((int)x1, (int)y1, (int)(x2 - x1), (int)(y2 - y1));
    }

    private void OnPlay(object sender, RoutedEventArgs e) => Video.Play();

    private void OnPause(object sender, RoutedEventArgs e) => Video.Pause();

    private void OnAbout(object sender, RoutedEventArgs e) => new AboutWindow { Owner = this }.ShowDialog();

    private void OnExit(object sender, RoutedEventArgs e) => Close();

    private async void OnClosing(object? sender, CancelEventArgs e)
    {
        if (_closingConfirmed)
        {
            return;
        }
        if (_viewModel.HasUnsavedChanges &&
            MessageBox.Show(this, (string)FindResource("Str.Unsaved.Exit"), (string)FindResource("Str.Unsaved.Title"),
                MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
        {
            e.Cancel = true;
            return;
        }
        // A worker rendezett leállítása a bezárás előtt (aszinkron, ezért a
        // bezárást elhalasztjuk, majd újra kezdeményezzük).
        e.Cancel = true;
        _settings.LastCase = _viewModel.CaseDir ?? _settings.LastCase;
        _settings.Language = _viewModel.Language;
        _settings.Theme = _viewModel.Theme;
        _settings.AiEnabled = _viewModel.AiEnabled;
        _settings.Save();
        Video.Close();
        await _viewModel.ShutdownAsync();
        _closingConfirmed = true;
        Close();
    }
}
