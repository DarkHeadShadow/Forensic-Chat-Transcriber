// =============================================================================
// FCT.Core – a főablak nézetmodellje.
//
// Cél:        A plan.md 7. és 15. szakaszának munkafolyamata, WPF nélkül:
//             - bal oldalt ügy és bizonyítékok; feladatsor (ingest, feldolgozás)
//               progress-szel és megszakítással;
//             - középen a pontos képkocka a forrás-befoglalóval (és a videó
//               PTS szerinti pozícionálása), előző/következő képkocka, nagyítás;
//             - jobb oldalt az üzenetek (szűrés státusz, irány, dátum, szöveg
//               szerint; számlálók) és a review szerkesztő (nyers OCR mellett a
//               szerkeszthető munkaváltozat; mentés és jóváhagyás külön);
//             - kötegelt jóváhagyás csak előnézettel és megerősítéssel,
//               rekordonként külön IPC művelettel (és így külön naplóval);
//             - mentetlen módosításnál figyelmeztetés (üzenetváltás, kilépés);
//             - elavult revíziónál a friss állapot betöltése, a saját
//               (még nem mentett) szerkesztés megtartásával;
//             - a worker összeomlásának jelzése és újraindítás;
//             - M10: opcionális AI-javaslatok (alapból kikapcsolva). A javaslat
//               elkülönítve jelenik meg; átvétele vizsgálói döntés, indokkal,
//               a látott revízióval (review „update”), elutasítása is naplózott.
// Korlát:     Minden adatmódosítás a workeren keresztül, IPC-vel történik.
// =============================================================================

using System.Collections.ObjectModel;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using FCT.Core.Ipc;
using FCT.Core.Models;

namespace FCT.Core.ViewModels;

/// <summary>A főablak nézetmodellje.</summary>
public sealed class MainViewModel : ObservableObject
{
    private readonly IUiServices _ui;
    private readonly Func<string?, Task<IWorkerClient>> _workerFactory;
    private readonly SynchronizationContext? _sync;
    private IWorkerClient? _worker;
    private string? _caseDir;
    private EvidenceInfo? _selectedEvidence;
    private MessageItemViewModel? _selectedMessage;
    private MessageEditorViewModel? _editor;
    private List<MessageItemViewModel> _all = [];
    private string _statusFilter = "all";
    private string _directionFilter = "all";
    private string _textFilter = "";
    private string _dateFrom = "";
    private string _dateTo = "";
    private string _statusText = "";
    private string? _errorBanner;
    private string? _jobText;
    private string? _runningJobId;
    private double _zoom = 1.0;
    private int _frameIndex = -1;
    private List<FrameInfo> _frames = [];
    private int[]? _overlay;
    private int[]? _draftBbox;
    private string _newMessageText = "";
    private string _newMessageDirection = "unknown";
    private string _profile = "signal-android";
    private string _ocrLanguages = "hun,eng";
    private string _exportFormat = "html";
    private string _exportVariant = "current";
    private string _language = "hu";
    private string _theme = "dark";
    private bool _suppressSelection;
    private bool _aiEnabled;
    private AiSuggestion? _selectedAiSuggestion;

    /// <summary>Létrehozza a nézetmodellt.</summary>
    /// <param name="ui">Felületi szolgáltatások.</param>
    /// <param name="workerFactory">Worker indító (paraméter: a megnyitandó ügy); tesztben hamis worker.</param>
    public MainViewModel(IUiServices ui, Func<string?, Task<IWorkerClient>> workerFactory)
    {
        _ui = ui;
        _workerFactory = workerFactory;
        // A felületi szál kontextusa: a worker eseményei (más szálról) ide kerülnek.
        _sync = SynchronizationContext.Current;
        StatusFilters = Option.Many(ui, "Str.Status.",
            "all", "needs_review", "unreviewed", "verified", "corrected", "unreadable", "excluded");
        DirectionFilters = Option.Many(ui, "Str.Direction.", "all", "incoming", "outgoing", "unknown");
        DirectionOptions = Option.Many(ui, "Str.Direction.", "incoming", "outgoing", "unknown");
        ExportVariants = Option.Many(ui, "Str.Variant.", "current", "approved", "raw", "comparison");
        void OnError(Exception ex) => ReportError(ex);
        bool HasCase(object? _) => _worker is not null && _caseDir is not null;
        bool HasEditor(object? _) => _editor is not null && _editor.IsCurrent && _worker is not null;
        bool Idle(object? _) => HasCase(null) && _runningJobId is null;
        OpenCaseCommand = new AsyncCommand(_ => OpenCaseInteractiveAsync(), OnError);
        CreateCaseCommand = new AsyncCommand(_ => CreateCaseInteractiveAsync(), OnError);
        AddEvidenceCommand = new AsyncCommand(_ => AddEvidenceAsync(), OnError, Idle);
        ProcessCommand = new AsyncCommand(_ => ProcessAsync(), OnError, _ => Idle(null) && _selectedEvidence is not null);
        CancelJobCommand = new AsyncCommand(_ => CancelJobAsync(), OnError, _ => _runningJobId is not null);
        RefreshCommand = new AsyncCommand(_ => ReloadAsync(), OnError, HasCase);
        SaveCommand = new AsyncCommand(_ => SaveAsync(), OnError, _ => HasEditor(null) && _editor!.IsDirty);
        ApproveCommand = new AsyncCommand(_ => ApproveAsync(), OnError, HasEditor);
        ExcludeCommand = new AsyncCommand(_ => ExcludeAsync(), OnError, HasEditor);
        RevertCommand = new AsyncCommand(_ => RevertAsync(), OnError, HasEditor);
        DiscardCommand = new RelayCommand(_ => _editor?.ResetEdits(), _ => _editor is not null);
        BatchApproveCommand = new AsyncCommand(BatchApproveAsync, OnError, HasCase);
        ExportCommand = new AsyncCommand(_ => ExportInteractiveAsync(), OnError, HasCase);
        NextReviewCommand = new RelayCommand(_ => MoveReview(+1), HasCase);
        PrevReviewCommand = new RelayCommand(_ => MoveReview(-1), HasCase);
        NextFrameCommand = new RelayCommand(_ => MoveFrame(+1), _ => _frames.Count > 0);
        PrevFrameCommand = new RelayCommand(_ => MoveFrame(-1), _ => _frames.Count > 0);
        JumpToSourceCommand = new RelayCommand(p => JumpToSource(p as SourceInfo), _ => _editor?.SelectedSource is not null);
        RestartWorkerCommand = new AsyncCommand(_ => RestartWorkerAsync(), OnError);
        MergeCommand = new AsyncCommand(MergeAsync, OnError, HasEditor);
        SplitCommand = new AsyncCommand(_ => SplitAsync(), OnError, HasEditor);
        MoveUpCommand = new AsyncCommand(_ => MoveAsync(-1), OnError, HasEditor);
        MoveDownCommand = new AsyncCommand(_ => MoveAsync(+1), OnError, HasEditor);
        AddMessageCommand = new AsyncCommand(_ => AddMessageAsync(), OnError,
            _ => HasEditor(null) && _draftBbox is not null && CurrentFrame is not null);
        // M10: az AI-parancsok csak bekapcsolt AI mellett aktívak.
        AiSuggestCommand = new AsyncCommand(_ => AiSuggestAsync(), OnError,
            _ => _aiEnabled && HasEditor(null) && Idle(null));
        AiAcceptCommand = new AsyncCommand(_ => AiAcceptAsync(), OnError,
            _ => _aiEnabled && HasEditor(null) && _selectedAiSuggestion is { IsUsable: true });
        AiRejectCommand = new AsyncCommand(_ => AiRejectAsync(), OnError,
            _ => _aiEnabled && HasEditor(null) && _selectedAiSuggestion is { IsPending: true });
        SetLanguageCommand = new RelayCommand(p => Language = p as string ?? "hu");
        SetThemeCommand = new RelayCommand(p => Theme = p as string ?? "dark");
    }

    // --- események a nézet felé ---------------------------------------------

    /// <summary>A videólejátszó pozicionálása (µs; a PTS-ből számolt videópozíció).</summary>
    public event EventHandler<long>? SeekRequested;

    // --- parancsok --------------------------------------------------------------

    /// <summary>Ügy megnyitása.</summary>
    public AsyncCommand OpenCaseCommand { get; }

    /// <summary>Új ügy létrehozása.</summary>
    public AsyncCommand CreateCaseCommand { get; }

    /// <summary>Bizonyíték felvétele (ingest).</summary>
    public AsyncCommand AddEvidenceCommand { get; }

    /// <summary>A kiválasztott bizonyíték feldolgozása.</summary>
    public AsyncCommand ProcessCommand { get; }

    /// <summary>A futó feladat megszakítása.</summary>
    public AsyncCommand CancelJobCommand { get; }

    /// <summary>Újratöltés.</summary>
    public AsyncCommand RefreshCommand { get; }

    /// <summary>Mentés (nem jóváhagyás).</summary>
    public AsyncCommand SaveCommand { get; }

    /// <summary>Jóváhagyás.</summary>
    public AsyncCommand ApproveCommand { get; }

    /// <summary>Kizárás.</summary>
    public AsyncCommand ExcludeCommand { get; }

    /// <summary>Visszaállítás az eredeti (rekonstruált) állapotra.</summary>
    public AsyncCommand RevertCommand { get; }

    /// <summary>A mentetlen szerkesztések elvetése.</summary>
    public RelayCommand DiscardCommand { get; }

    /// <summary>Kijelölt üzenetek kötegelt jóváhagyása (előnézettel).</summary>
    public AsyncCommand BatchApproveCommand { get; }

    /// <summary>Export.</summary>
    public AsyncCommand ExportCommand { get; }

    /// <summary>Következő ellenőrizendő üzenet.</summary>
    public RelayCommand NextReviewCommand { get; }

    /// <summary>Előző ellenőrizendő üzenet.</summary>
    public RelayCommand PrevReviewCommand { get; }

    /// <summary>Következő képkocka.</summary>
    public RelayCommand NextFrameCommand { get; }

    /// <summary>Előző képkocka.</summary>
    public RelayCommand PrevFrameCommand { get; }

    /// <summary>Ugrás a forrásra (képkocka + videópozíció).</summary>
    public RelayCommand JumpToSourceCommand { get; }

    /// <summary>A worker újraindítása összeomlás után.</summary>
    public AsyncCommand RestartWorkerCommand { get; }

    /// <summary>Két kijelölt, szomszédos üzenet összevonása (téves duplikátum / szétesett üzenet).</summary>
    public AsyncCommand MergeCommand { get; }

    /// <summary>A kiválasztott üzenet szétválasztása a munkaváltozat „---” sorai mentén.</summary>
    public AsyncCommand SplitCommand { get; }

    /// <summary>Az üzenet eggyel feljebb sorolása.</summary>
    public AsyncCommand MoveUpCommand { get; }

    /// <summary>Az üzenet eggyel lejjebb sorolása.</summary>
    public AsyncCommand MoveDownCommand { get; }

    /// <summary>Hiányzó üzenet felvétele a képkockán kijelölt téglalap forrással.</summary>
    public AsyncCommand AddMessageCommand { get; }

    /// <summary>Nyelvváltás.</summary>
    public RelayCommand SetLanguageCommand { get; }

    /// <summary>Témaváltás.</summary>
    public RelayCommand SetThemeCommand { get; }

    // --- állapot ----------------------------------------------------------------

    /// <summary>A megnyitott ügy mappája.</summary>
    public string? CaseDir
    {
        get => _caseDir;
        private set
        {
            if (Set(ref _caseDir, value))
            {
                OnPropertyChanged(nameof(Title));
                RaiseAll();
            }
        }
    }

    /// <summary>Ablakcím.</summary>
    public string Title => _caseDir is null ? "FCT – Forensic Chat Transcriber" : $"FCT – {Path.GetFileName(_caseDir.TrimEnd('\\', '/'))}";

    /// <summary>Az ügy bizonyítékai.</summary>
    public ObservableCollection<EvidenceInfo> Evidence { get; } = [];

    /// <summary>A kiválasztott bizonyíték.</summary>
    public EvidenceInfo? SelectedEvidence
    {
        get => _selectedEvidence;
        set
        {
            if (Set(ref _selectedEvidence, value))
            {
                OnPropertyChanged(nameof(MediaPath));
                RaiseAll();
                _ = LoadEvidenceSafeAsync();
            }
        }
    }

    /// <summary>A kiválasztott bizonyíték videója (csak olvasásra).</summary>
    public string? MediaPath => _selectedEvidence?.MediaPath;

    /// <summary>A szűrt üzenetlista.</summary>
    public ObservableCollection<MessageItemViewModel> Messages { get; } = [];

    /// <summary>A kiválasztott üzenet; mentetlen módosításnál megerősítést kér.</summary>
    public MessageItemViewModel? SelectedMessage
    {
        get => _selectedMessage;
        set
        {
            if (_suppressSelection || ReferenceEquals(value, _selectedMessage))
            {
                return;
            }
            if (_editor is { IsDirty: true } &&
                !_ui.Confirm(_ui.T("Str.Unsaved.Title"), _ui.T("Str.Unsaved.SwitchMessage")))
            {
                // A váltás elutasítva: a nézet visszaáll a korábbi kijelölésre.
                OnPropertyChanged();
                return;
            }
            _selectedMessage = value;
            OnPropertyChanged();
            _ = LoadDetailSafeAsync();
        }
    }

    /// <summary>A kiválasztott üzenet szerkesztője.</summary>
    public MessageEditorViewModel? Editor
    {
        get => _editor;
        private set
        {
            var otherMessage = _editor?.MessageId != value?.MessageId;
            if (_editor is not null)
            {
                _editor.PropertyChanged -= OnEditorChanged;
            }
            Set(ref _editor, value);
            if (_editor is not null)
            {
                _editor.PropertyChanged += OnEditorChanged;
            }
            if (otherMessage)
            {
                // Másik üzenetnél (vagy üzenet nélkül) a korábbi üzenet javaslatai
                // nem maradhatnak kijelölhetők: rossz üzenetre vehetnék át őket.
                AiSuggestions.Clear();
                SelectedAiSuggestion = null;
            }
            RaiseAll();
        }
    }

    /// <summary>Van-e mentetlen módosítás (kilépéskor figyelmeztetés).</summary>
    public bool HasUnsavedChanges => _editor?.IsDirty ?? false;

    /// <summary>Státuszszűrő (<c>all</c> vagy egy státusz).</summary>
    public string StatusFilter
    {
        get => _statusFilter;
        set
        {
            if (Set(ref _statusFilter, value))
            {
                ApplyFilter();
            }
        }
    }

    /// <summary>Iránysszűrő (<c>all</c>, <c>incoming</c>, <c>outgoing</c>, <c>unknown</c>).</summary>
    public string DirectionFilter
    {
        get => _directionFilter;
        set
        {
            if (Set(ref _directionFilter, value))
            {
                ApplyFilter();
            }
        }
    }

    /// <summary>Szövegszűrő (kis-nagybetű és ékezet nélkül is illeszkedik).</summary>
    public string TextFilter
    {
        get => _textFilter;
        set
        {
            if (Set(ref _textFilter, value))
            {
                ApplyFilter();
            }
        }
    }

    /// <summary>Dátumszűrő kezdete (ÉÉÉÉ-HH-NN; normalizált idő szerint).</summary>
    public string DateFrom
    {
        get => _dateFrom;
        set
        {
            if (Set(ref _dateFrom, value))
            {
                ApplyFilter();
            }
        }
    }

    /// <summary>Dátumszűrő vége (ÉÉÉÉ-HH-NN).</summary>
    public string DateTo
    {
        get => _dateTo;
        set
        {
            if (Set(ref _dateTo, value))
            {
                ApplyFilter();
            }
        }
    }

    /// <summary>Választható státuszszűrők (lokalizált címkével).</summary>
    public IReadOnlyList<Option> StatusFilters { get; }

    /// <summary>Választható iránysszűrők.</summary>
    public IReadOnlyList<Option> DirectionFilters { get; }

    /// <summary>Az irány választható értékei a szerkesztőben.</summary>
    public IReadOnlyList<Option> DirectionOptions { get; }

    /// <summary>Számlálók: státuszonként és szűrve.</summary>
    public string CountersText
    {
        get
        {
            var counts = _all.GroupBy(m => m.Model.Status).ToDictionary(g => g.Key, g => g.Count());
            var parts = StatusFilters.Skip(1).Select(s => $"{s.Label}: {counts.GetValueOrDefault(s.Value)}");
            return _ui.T("Str.Counters", Messages.Count, _all.Count) + " · " + string.Join(" · ", parts);
        }
    }

    /// <summary>Állapotsor szövege.</summary>
    public string StatusText
    {
        get => _statusText;
        private set => Set(ref _statusText, value);
    }

    /// <summary>Hibasáv (pl. a worker összeomlott); null, ha nincs.</summary>
    public string? ErrorBanner
    {
        get => _errorBanner;
        private set => Set(ref _errorBanner, value);
    }

    /// <summary>A futó feladat szövege (progress).</summary>
    public string? JobText
    {
        get => _jobText;
        private set
        {
            if (Set(ref _jobText, value))
            {
                OnPropertyChanged(nameof(IsBusy));
            }
        }
    }

    /// <summary>Fut-e háttérfeladat.</summary>
    public bool IsBusy => _runningJobId is not null;

    /// <summary>Feldolgozási profil.</summary>
    public string Profile
    {
        get => _profile;
        set => Set(ref _profile, value);
    }

    /// <summary>
    /// Az opcionális AI-javaslatok engedélyezése (M10; alapból kikapcsolva). Kikapcsolt
    /// állapotban a GUI semmilyen AI-kérést nem küld, a program teljes funkcionalitású.
    /// </summary>
    public bool AiEnabled
    {
        get => _aiEnabled;
        set
        {
            if (Set(ref _aiEnabled, value))
            {
                if (!value)
                {
                    AiSuggestions.Clear();
                    SelectedAiSuggestion = null;
                }
                else if (_editor is not null && _worker is not null)
                {
                    _ = LoadAiSuggestionsSafeAsync();
                }
                RaiseAll();
            }
        }
    }

    /// <summary>A kijelölt üzenet AI-javaslatai (a legújabb elöl).</summary>
    public ObservableCollection<AiSuggestion> AiSuggestions { get; } = [];

    /// <summary>A kijelölt AI-javaslat.</summary>
    public AiSuggestion? SelectedAiSuggestion
    {
        get => _selectedAiSuggestion;
        set
        {
            if (Set(ref _selectedAiSuggestion, value))
            {
                AiAcceptCommand.RaiseCanExecuteChanged();
                AiRejectCommand.RaiseCanExecuteChanged();
            }
        }
    }

    /// <summary>AI-javaslat kérése a kijelölt üzenethez (háttérfeladat).</summary>
    public AsyncCommand AiSuggestCommand { get; }

    /// <summary>A kijelölt javaslat átvétele a munkaváltozatba (mentés, nem jóváhagyás).</summary>
    public AsyncCommand AiAcceptCommand { get; }

    /// <summary>A kijelölt javaslat elutasítása.</summary>
    public AsyncCommand AiRejectCommand { get; }

    /// <summary>Választható profilok (M9: WhatsApp és Viber Android is).</summary>
    public IReadOnlyList<string> Profiles { get; } = ["signal-android", "whatsapp-android", "viber-android", "generic"];

    /// <summary>OCR-nyelvek (pl. <c>hun,eng</c>).</summary>
    public string OcrLanguages
    {
        get => _ocrLanguages;
        set => Set(ref _ocrLanguages, value);
    }

    /// <summary>Exportformátum.</summary>
    public string ExportFormat
    {
        get => _exportFormat;
        set => Set(ref _exportFormat, value);
    }

    /// <summary>Választható exportformátumok.</summary>
    public IReadOnlyList<string> ExportFormats { get; } = ["html", "json", "csv", "txt"];

    /// <summary>Exportváltozat.</summary>
    public string ExportVariant
    {
        get => _exportVariant;
        set => Set(ref _exportVariant, value);
    }

    /// <summary>Választható exportváltozatok.</summary>
    public IReadOnlyList<Option> ExportVariants { get; }

    /// <summary>A felület nyelve (hu / en).</summary>
    public string Language
    {
        get => _language;
        set
        {
            if (Set(ref _language, value))
            {
                _ui.SetLanguage(value);
                foreach (var item in _all)
                {
                    item.Refresh();
                }
                foreach (var option in StatusFilters.Concat(DirectionFilters).Concat(DirectionOptions).Concat(ExportVariants))
                {
                    option.Refresh();
                }
                OnPropertyChanged(nameof(CountersText));
                OnPropertyChanged(nameof(FrameLabel));
            }
        }
    }

    /// <summary>A téma (dark / light).</summary>
    public string Theme
    {
        get => _theme;
        set
        {
            if (Set(ref _theme, value))
            {
                _ui.SetTheme(value);
            }
        }
    }

    /// <summary>Nagyítás a képkocka-nézetben (0,25–4).</summary>
    public double Zoom
    {
        get => _zoom;
        set => Set(ref _zoom, Math.Clamp(value, 0.25, 4.0));
    }

    /// <summary>A megjelenített képkocka.</summary>
    public FrameInfo? CurrentFrame => _frameIndex >= 0 && _frameIndex < _frames.Count ? _frames[_frameIndex] : null;

    /// <summary>A megjelenített képkocka szövege (sorszám, pozíció).</summary>
    public string FrameLabel => CurrentFrame is { } f
        ? _ui.T("Str.FrameLabel", f.DecodeIndex, FormatPosition(f.VideoPositionUs), _frameIndex + 1, _frames.Count)
        : _ui.T("Str.NoFrame");

    /// <summary>Kézzel kijelölt téglalap a megjelenített képkockán (hiányzó üzenet forrása).</summary>
    public int[]? DraftBbox
    {
        get => _draftBbox;
        private set
        {
            if (Set(ref _draftBbox, value))
            {
                AddMessageCommand.RaiseCanExecuteChanged();
            }
        }
    }

    /// <summary>A felveendő hiányzó üzenet szövege.</summary>
    public string NewMessageText
    {
        get => _newMessageText;
        set => Set(ref _newMessageText, value);
    }

    /// <summary>A felveendő üzenet iránya.</summary>
    public string NewMessageDirection
    {
        get => _newMessageDirection;
        set => Set(ref _newMessageDirection, value);
    }

    /// <summary>A kijelölt téglalap beállítása (a nézet egérhúzásból, képkocka-pixelben).</summary>
    /// <param name="x">Bal felső x.</param>
    /// <param name="y">Bal felső y.</param>
    /// <param name="width">Szélesség.</param>
    /// <param name="height">Magasság.</param>
    public void SetDraftBbox(int x, int y, int width, int height) =>
        DraftBbox = width >= 4 && height >= 4 ? [Math.Max(0, x), Math.Max(0, y), width, height] : null;

    /// <summary>A forrás befoglalója a megjelenített képkockán (null, ha az nem a forrás képkockája).</summary>
    public int[]? Overlay
    {
        get => _overlay;
        private set
        {
            if (Set(ref _overlay, value))
            {
                OnPropertyChanged(nameof(OverlayLabel));
            }
        }
    }

    /// <summary>A forrás-befoglaló szövegesen (x,y szélesség×magasság), vagy null.</summary>
    public string? OverlayLabel => _overlay is { Length: 4 } b
        ? _ui.T("Str.OverlayLabel", b[0], b[1], b[2], b[3])
        : null;

    // --- életciklus -------------------------------------------------------------

    /// <summary>Indítás: worker, és ha megadták, az ügy megnyitása.</summary>
    /// <param name="caseDir">Megnyitandó ügy (opcionális).</param>
    /// <returns>A művelet.</returns>
    public async Task InitializeAsync(string? caseDir)
    {
        await StartWorkerAsync(caseDir);
        if (caseDir is not null)
        {
            CaseDir = caseDir;
            await ReloadAsync();
        }
        StatusText = _ui.T("Str.Ready");
    }

    /// <summary>Leállítás (a worker rendezett leállítása).</summary>
    /// <returns>A művelet.</returns>
    public async Task ShutdownAsync()
    {
        if (_worker is not null)
        {
            _worker.Crashed -= OnWorkerCrashed;
            await _worker.DisposeAsync();
            _worker = null;
        }
    }

    private async Task StartWorkerAsync(string? caseDir)
    {
        if (_worker is not null)
        {
            _worker.Crashed -= OnWorkerCrashed;
            await _worker.DisposeAsync();
        }
        _worker = await _workerFactory(caseDir);
        _worker.Crashed += OnWorkerCrashed;
        ErrorBanner = null;
    }

    private void OnWorkerCrashed(object? sender, WorkerCrashedException e)
    {
        // A worker szálán érkezik: a felületi szálra továbbítjuk (a parancsok
        // és a kötések csak ott frissíthetők).
        if (_sync is not null && SynchronizationContext.Current != _sync)
        {
            _sync.Post(_ => OnWorkerCrashed(sender, e), null);
            return;
        }
        ErrorBanner = _ui.T("Str.WorkerCrashed", e.Message);
        _runningJobId = null;
        JobText = null;
        RaiseAll();
    }

    private async Task RestartWorkerAsync()
    {
        await StartWorkerAsync(_caseDir);
        if (_caseDir is not null)
        {
            await ReloadAsync();
        }
    }

    // --- ügy és bizonyíték ------------------------------------------------------

    private async Task OpenCaseInteractiveAsync()
    {
        if (!ConfirmDiscard())
        {
            return;
        }
        var dir = _ui.PickFolder(_ui.T("Str.OpenCase"));
        if (dir is not null)
        {
            await OpenCaseAsync(dir);
        }
    }

    /// <summary>Ügy megnyitása (újranyitás is).</summary>
    /// <param name="dir">Az ügymappa.</param>
    /// <returns>A művelet.</returns>
    public async Task OpenCaseAsync(string dir)
    {
        await Worker.RequestAsync("start", new JsonObject { ["command"] = "case_open", ["case_dir"] = dir });
        CaseDir = dir;
        await ReloadAsync();
    }

    private async Task CreateCaseInteractiveAsync()
    {
        if (!ConfirmDiscard())
        {
            return;
        }
        var dir = _ui.PickFolder(_ui.T("Str.CreateCase"));
        if (dir is null)
        {
            return;
        }
        await Worker.RequestAsync("start", new JsonObject { ["command"] = "case_create", ["case_dir"] = dir });
        CaseDir = dir;
        await ReloadAsync();
    }

    /// <summary>Az ügy adatainak újratöltése (bizonyítékok, üzenetek, képkockák).</summary>
    /// <returns>A művelet.</returns>
    public async Task ReloadAsync()
    {
        var info = await Worker.RequestAsync("start", new JsonObject { ["command"] = "case_info" });
        var selectedId = _selectedEvidence?.EvidenceId;
        Evidence.Clear();
        foreach (var e in info.Arr("evidence").Select(EvidenceInfo.From))
        {
            Evidence.Add(e);
        }
        _selectedEvidence = Evidence.FirstOrDefault(e => e.EvidenceId == selectedId) ?? Evidence.FirstOrDefault();
        OnPropertyChanged(nameof(SelectedEvidence));
        OnPropertyChanged(nameof(MediaPath));
        await LoadEvidenceAsync();
    }

    private async Task LoadEvidenceSafeAsync()
    {
        try
        {
            await LoadEvidenceAsync();
        }
        catch (Exception ex)
        {
            ReportError(ex);
        }
    }

    private async Task LoadEvidenceAsync()
    {
        var keep = _selectedMessage?.MessageId;
        if (_selectedEvidence is null || !_selectedEvidence.Processed)
        {
            _all = [];
            _frames = [];
            _frameIndex = -1;
            ApplyFilter();
            Editor = null;
            RaiseFrame();
            return;
        }
        var list = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "list_messages", ["evidence_id"] = _selectedEvidence.EvidenceId,
        });
        _all = list.Arr("messages").Select(m => new MessageItemViewModel(MessageSummary.From(m), _ui)).ToList();
        var frames = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "frames", ["evidence_id"] = _selectedEvidence.EvidenceId,
        });
        _frames = frames.Arr("frames").Select(FrameInfo.From).ToList();
        _frameIndex = _frames.Count > 0 ? 0 : -1;
        ApplyFilter();
        RaiseFrame();
        var again = keep is null ? null : Messages.FirstOrDefault(m => m.MessageId == keep);
        if (again is not null)
        {
            _selectedMessage = again;
            OnPropertyChanged(nameof(SelectedMessage));
            await LoadDetailAsync();
        }
        else
        {
            Editor = null;
        }
    }

    // --- szűrés -----------------------------------------------------------------

    private void ApplyFilter()
    {
        var selected = _selectedMessage;
        var needle = Fold(_textFilter.Trim());
        _suppressSelection = true;
        Messages.Clear();
        foreach (var item in _all.Where(m => Matches(m.Model, needle)))
        {
            Messages.Add(item);
        }
        _suppressSelection = false;
        if (selected is not null && !Messages.Contains(selected) && _editor is { IsDirty: false })
        {
            _selectedMessage = null;
            Editor = null;
            OnPropertyChanged(nameof(SelectedMessage));
        }
        OnPropertyChanged(nameof(CountersText));
    }

    private bool Matches(MessageSummary m, string needle)
    {
        if (_statusFilter != "all" && m.Status != _statusFilter)
        {
            return false;
        }
        if (_directionFilter != "all" && m.Direction != _directionFilter)
        {
            return false;
        }
        if (needle.Length > 0 && !Fold(m.Text ?? "").Contains(needle, StringComparison.Ordinal) &&
            !Fold(m.OcrText ?? "").Contains(needle, StringComparison.Ordinal))
        {
            return false;
        }
        if (_dateFrom.Length > 0 || _dateTo.Length > 0)
        {
            // Dátumszűrésnél csak normalizált (teljes dátumú) idővel rendelkező
            // üzenet illeszkedhet; az ismeretlen dátum nem találgatható.
            var day = m.TimestampNormalized is { Length: >= 10 } ts ? ts[..10] : null;
            if (day is null)
            {
                return false;
            }
            if (_dateFrom.Length > 0 && string.CompareOrdinal(day, _dateFrom) < 0)
            {
                return false;
            }
            if (_dateTo.Length > 0 && string.CompareOrdinal(day, _dateTo) > 0)
            {
                return false;
            }
        }
        return true;
    }

    /// <summary>Kisbetűs, ékezet nélküli alak (a szövegszűréshez).</summary>
    /// <param name="text">A szöveg.</param>
    /// <returns>A „hajtogatott” szöveg.</returns>
    public static string Fold(string text)
    {
        var normalized = text.ToLowerInvariant().Normalize(NormalizationForm.FormD);
        var builder = new StringBuilder(normalized.Length);
        foreach (var c in normalized)
        {
            if (CharUnicodeInfo.GetUnicodeCategory(c) != UnicodeCategory.NonSpacingMark)
            {
                builder.Append(c);
            }
        }
        return builder.ToString();
    }

    // --- részletek, navigáció ---------------------------------------------------

    private async Task LoadDetailSafeAsync()
    {
        try
        {
            await LoadDetailAsync();
        }
        catch (Exception ex)
        {
            ReportError(ex);
        }
    }

    private async Task LoadDetailAsync()
    {
        if (_selectedMessage is null)
        {
            Editor = null;
            return;
        }
        var detail = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "message_detail", ["message_id"] = _selectedMessage.MessageId,
        });
        Editor = new MessageEditorViewModel(detail);
        JumpToSource(Editor.SelectedSource);
        await LoadAiSuggestionsAsync();
    }

    private void MoveReview(int step)
    {
        if (Messages.Count == 0)
        {
            return;
        }
        var start = _selectedMessage is null ? (step > 0 ? -1 : Messages.Count) : Messages.IndexOf(_selectedMessage);
        for (var i = start + step; i >= 0 && i < Messages.Count; i += step)
        {
            if (Messages[i].Model.Status is "needs_review" or "unreviewed")
            {
                SelectedMessage = Messages[i];
                return;
            }
        }
        StatusText = _ui.T("Str.NoMoreReview");
    }

    private void MoveFrame(int step)
    {
        if (_frames.Count == 0)
        {
            return;
        }
        _frameIndex = Math.Clamp(_frameIndex + step, 0, _frames.Count - 1);
        DraftBbox = null;
        UpdateOverlay();
        RaiseFrame();
        if (CurrentFrame?.VideoPositionUs is { } pos)
        {
            SeekRequested?.Invoke(this, pos);
        }
    }

    /// <summary>A forrás képkockájának megjelenítése a befoglalóval, és a videó pozicionálása.</summary>
    /// <param name="source">A forrás (null: a szerkesztő kiválasztott forrása).</param>
    public void JumpToSource(SourceInfo? source)
    {
        source ??= _editor?.SelectedSource;
        if (source is null)
        {
            return;
        }
        if (_editor is not null)
        {
            _editor.SelectedSource = source;
        }
        var index = _frames.FindIndex(f => f.FrameId == source.FrameId);
        if (index < 0)
        {
            // A forrás képkockája nem a munkaváltozat képkockasorában van
            // (pl. kézi kivágás): külön elemként jelenítjük meg.
            _frames.Add(new FrameInfo(source.FrameId, source.DecodeIndex, source.VideoPositionUs, source.FramePath));
            _frames.Sort((a, b) => a.DecodeIndex.CompareTo(b.DecodeIndex));
            index = _frames.FindIndex(f => f.FrameId == source.FrameId);
        }
        _frameIndex = index;
        UpdateOverlay();
        RaiseFrame();
        if (source.VideoPositionUs is { } pos)
        {
            SeekRequested?.Invoke(this, pos);
        }
    }

    private void UpdateOverlay()
    {
        var source = _editor?.SelectedSource;
        Overlay = source is not null && CurrentFrame?.FrameId == source.FrameId ? source.Bbox : null;
    }

    private void RaiseFrame()
    {
        OnPropertyChanged(nameof(CurrentFrame));
        OnPropertyChanged(nameof(FrameLabel));
        NextFrameCommand.RaiseCanExecuteChanged();
        PrevFrameCommand.RaiseCanExecuteChanged();
        AddMessageCommand.RaiseCanExecuteChanged();
    }

    /// <summary>Videópozíció olvasható alakban.</summary>
    /// <param name="us">Mikroszekundum.</param>
    /// <returns>óó:pp:mm.mmm, vagy „?”.</returns>
    public static string FormatPosition(long? us) =>
        us is null ? "?" : TimeSpan.FromTicks(us.Value * 10).ToString(@"hh\:mm\:ss\.fff", CultureInfo.InvariantCulture);

    // --- review műveletek ---------------------------------------------------------

    private async Task SaveAsync()
    {
        var editor = _editor!;
        if (string.IsNullOrWhiteSpace(editor.Reason))
        {
            _ui.ShowError(_ui.T("Str.Save"), _ui.T("Str.ReasonRequired"));
            return;
        }
        var revision = editor.Revision;
        try
        {
            foreach (var (field, value, unknown) in editor.Changes)
            {
                var payload = new JsonObject
                {
                    ["message_id"] = editor.MessageId, ["field"] = field, ["expected_revision"] = revision,
                    ["reason"] = editor.Reason, ["unknown"] = unknown,
                };
                if (!unknown)
                {
                    payload["value"] = value;
                }
                var result = await Worker.RequestAsync("review_update", payload);
                revision = result.GetProperty("revisions").GetProperty(editor.MessageId).GetInt32();
            }
            StatusText = _ui.T("Str.Saved");
            await RefreshMessageAsync(editor.MessageId);
        }
        catch (IpcErrorException ex) when (ex.Code == "stale_revision")
        {
            // Más vizsgáló módosított: friss állapot, a saját szerkesztés megtartva.
            _ui.ShowError(_ui.T("Str.Conflict.Title"), _ui.T("Str.Conflict.Text"));
            await RefreshMessageAsync(editor.MessageId, keepEditsFrom: editor);
        }
    }

    private async Task ApproveAsync()
    {
        var editor = _editor!;
        if (editor.IsDirty)
        {
            // Mentés és jóváhagyás külön művelet (plan.md 15.).
            _ui.ShowError(_ui.T("Str.Approve"), _ui.T("Str.SaveFirst"));
            return;
        }
        await ReviewAsync("review_approve", editor, new JsonObject { ["reason"] = NullIfEmpty(editor.Reason) });
    }

    private async Task ExcludeAsync()
    {
        var editor = _editor!;
        if (string.IsNullOrWhiteSpace(editor.Reason))
        {
            _ui.ShowError(_ui.T("Str.Exclude"), _ui.T("Str.ReasonRequired"));
            return;
        }
        if (!_ui.Confirm(_ui.T("Str.Exclude"), _ui.T("Str.ExcludeConfirm")))
        {
            return;
        }
        await ReviewAsync("review_exclude", editor, new JsonObject { ["reason"] = editor.Reason });
    }

    private async Task RevertAsync()
    {
        var editor = _editor!;
        if (string.IsNullOrWhiteSpace(editor.Reason))
        {
            _ui.ShowError(_ui.T("Str.Revert"), _ui.T("Str.ReasonRequired"));
            return;
        }
        if (!_ui.Confirm(_ui.T("Str.Revert"), _ui.T("Str.RevertConfirm")))
        {
            return;
        }
        await ReviewAsync("review_revert", editor, new JsonObject { ["reason"] = editor.Reason, ["to_original"] = true });
    }

    private async Task ReviewAsync(string type, MessageEditorViewModel editor, JsonObject payload)
    {
        payload["message_id"] = editor.MessageId;
        payload["expected_revision"] = editor.Revision;
        try
        {
            await Worker.RequestAsync(type, payload);
            StatusText = _ui.T("Str.Done");
            await RefreshMessageAsync(editor.MessageId);
        }
        catch (IpcErrorException ex) when (ex.Code == "stale_revision")
        {
            _ui.ShowError(_ui.T("Str.Conflict.Title"), _ui.T("Str.Conflict.Text"));
            await RefreshMessageAsync(editor.MessageId);
        }
    }

    private async Task BatchApproveAsync(object? parameter)
    {
        var selected = (parameter as System.Collections.IEnumerable)?.OfType<MessageItemViewModel>().ToList() ?? [];
        // Csak az ellenőrizendő / nem ellenőrzött üzenetek (a már jóváhagyottak kimaradnak).
        var targets = selected.Where(m => m.Model.Status is "needs_review" or "unreviewed").ToList();
        if (targets.Count == 0)
        {
            _ui.ShowError(_ui.T("Str.BatchApprove"), _ui.T("Str.BatchNothing"));
            return;
        }
        if (HasUnsavedChanges)
        {
            _ui.ShowError(_ui.T("Str.BatchApprove"), _ui.T("Str.SaveFirst"));
            return;
        }
        // Előnézet: minden érintett rekord látható, csak kifejezett jóváhagyással fut.
        var preview = targets.Select(m => $"{m.Position} [{m.StatusLabel}] {m.DisplayText.Replace('\n', ' ')}").ToList();
        if (!_ui.ConfirmBatch(_ui.T("Str.BatchApprove"), preview))
        {
            return;
        }
        var failed = new List<string>();
        foreach (var item in targets)
        {
            try
            {
                // Rekordonként külön művelet → külön review esemény és audit.
                await Worker.RequestAsync("review_approve", new JsonObject
                {
                    ["message_id"] = item.MessageId, ["expected_revision"] = item.Model.Revision,
                    ["reason"] = _ui.T("Str.BatchReason"),
                });
            }
            catch (IpcErrorException ex)
            {
                failed.Add($"{item.Position}: {ex.Message}");
            }
        }
        await LoadEvidenceAsync();
        StatusText = _ui.T("Str.BatchDone", targets.Count - failed.Count, targets.Count);
        if (failed.Count > 0)
        {
            _ui.ShowError(_ui.T("Str.BatchApprove"), string.Join(Environment.NewLine, failed));
        }
    }

    private async Task RefreshMessageAsync(string messageId, MessageEditorViewModel? keepEditsFrom = null)
    {
        var list = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "list_messages", ["evidence_id"] = _selectedEvidence?.EvidenceId,
        });
        var fresh = list.Arr("messages").Select(MessageSummary.From).FirstOrDefault(m => m.MessageId == messageId);
        var item = _all.FirstOrDefault(m => m.MessageId == messageId);
        if (fresh is not null && item is not null)
        {
            item.Model = fresh;
        }
        var detail = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "message_detail", ["message_id"] = messageId,
        });
        var editor = new MessageEditorViewModel(detail);
        if (keepEditsFrom is not null)
        {
            editor.ReapplyEdits(keepEditsFrom);
        }
        Editor = editor;
        UpdateOverlay();
        OnPropertyChanged(nameof(CountersText));
        await LoadAiSuggestionsAsync();
    }

    // --- AI-javaslatok (M10) ------------------------------------------------------

    private async Task LoadAiSuggestionsSafeAsync()
    {
        try
        {
            await LoadAiSuggestionsAsync();
        }
        catch (Exception ex)
        {
            ReportError(ex);
        }
    }

    /// <summary>A kijelölt üzenet javaslatainak betöltése (kikapcsolt AI mellett nincs kérés).</summary>
    private async Task LoadAiSuggestionsAsync()
    {
        AiSuggestions.Clear();
        SelectedAiSuggestion = null;
        if (!_aiEnabled || _editor is null || _worker is null)
        {
            return;
        }
        var list = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "ai_list", ["message_id"] = _editor.MessageId,
        });
        foreach (var item in list.Arr("suggestions").Select(AiSuggestion.From))
        {
            AiSuggestions.Add(item);
        }
        SelectedAiSuggestion = AiSuggestions.FirstOrDefault(s => s.IsPending);
    }

    private async Task AiSuggestAsync()
    {
        var messageId = _editor!.MessageId;
        await RunJobAsync("ai_suggest", new JsonObject { ["message_ids"] = new JsonArray(messageId) });
        if (_editor?.MessageId == messageId)
        {
            await LoadAiSuggestionsAsync();
        }
    }

    private async Task AiAcceptAsync()
    {
        var editor = _editor!;
        var suggestion = _selectedAiSuggestion!;
        if (suggestion.MessageId != editor.MessageId)
        {
            // Védőkorlát: a javaslat csak a saját üzenetébe vehető át.
            await LoadAiSuggestionsAsync();
            return;
        }
        if (editor.IsDirty)
        {
            // A saját mentetlen szerkesztés nem íródhat felül csendben.
            _ui.ShowError(_ui.T("Str.Ai.Accept"), _ui.T("Str.SaveFirst"));
            return;
        }
        if (string.IsNullOrWhiteSpace(editor.Reason))
        {
            _ui.ShowError(_ui.T("Str.Ai.Accept"), _ui.T("Str.ReasonRequired"));
            return;
        }
        // A megerősítés emlékeztet: a gépi olvasat nem bizonyíték, a kivágással
        // kell összevetni (plan.md M10: az AI-szöveg csak javaslat).
        if (!_ui.Confirm(_ui.T("Str.Ai.Accept"), _ui.T("Str.Ai.AcceptConfirm")))
        {
            return;
        }
        try
        {
            await Worker.RequestAsync("start", new JsonObject
            {
                ["command"] = "ai_accept", ["suggestion_id"] = suggestion.SuggestionId,
                ["expected_revision"] = editor.Revision, ["reason"] = editor.Reason,
            });
            StatusText = _ui.T("Str.Ai.Accepted");
            await RefreshMessageAsync(editor.MessageId);
        }
        catch (IpcErrorException ex) when (ex.Code == "stale_revision")
        {
            _ui.ShowError(_ui.T("Str.Conflict.Title"), _ui.T("Str.Conflict.Text"));
            await RefreshMessageAsync(editor.MessageId);
        }
    }

    private async Task AiRejectAsync()
    {
        var editor = _editor!;
        if (string.IsNullOrWhiteSpace(editor.Reason))
        {
            _ui.ShowError(_ui.T("Str.Ai.Reject"), _ui.T("Str.ReasonRequired"));
            return;
        }
        await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "ai_reject", ["suggestion_id"] = _selectedAiSuggestion!.SuggestionId,
            ["reason"] = editor.Reason,
        });
        StatusText = _ui.T("Str.Ai.Rejected");
        await LoadAiSuggestionsAsync();
    }

    // --- feladatok ----------------------------------------------------------------

    private async Task AddEvidenceAsync()
    {
        var file = _ui.PickFile(_ui.T("Str.AddEvidence"), _ui.T("Str.MediaFilter"));
        if (file is null)
        {
            return;
        }
        await RunJobAsync("ingest", new JsonObject { ["path"] = file });
    }

    private async Task ProcessAsync()
    {
        await RunJobAsync("process", new JsonObject
        {
            ["evidence_id"] = _selectedEvidence!.EvidenceId, ["profile"] = _profile, ["lang"] = _ocrLanguages,
        });
    }

    /// <summary>Háttérfeladat futtatása haladásjelzéssel; a végén újratöltés.</summary>
    /// <param name="command">A parancs.</param>
    /// <param name="payload">A paraméterek.</param>
    /// <returns>A művelet.</returns>
    public async Task RunJobAsync(string command, JsonObject payload)
    {
        var progress = new Progress<JobProgress>(p =>
            JobText = _ui.T("Str.Job." + p.Stage, p.Done, p.Secondary));
        var handle = await Worker.StartJobAsync(command, payload, progress);
        _runningJobId = handle.JobId;
        JobText = _ui.T("Str.JobStarted");
        RaiseAll();
        try
        {
            var result = await handle.Completion;
            StatusText = command == "process" && !result.Bool("ok") ? _ui.T("Str.JobPartial") : _ui.T("Str.JobDone");
        }
        catch (IpcErrorException ex) when (ex.Code == "cancelled")
        {
            StatusText = _ui.T("Str.JobCancelled");
        }
        finally
        {
            _runningJobId = null;
            JobText = null;
            RaiseAll();
        }
        if (_worker is { IsAlive: true })
        {
            await ReloadAsync();
        }
    }

    private async Task CancelJobAsync()
    {
        if (_runningJobId is { } id && _worker is not null)
        {
            await _worker.CancelAsync(id);
            JobText = _ui.T("Str.JobCancelling");
        }
    }

    // --- szerkezeti műveletek (plan.md 15.) -----------------------------------------

    private bool RequireReason(string titleKey)
    {
        if (_editor is null || string.IsNullOrWhiteSpace(_editor.Reason))
        {
            _ui.ShowError(_ui.T(titleKey), _ui.T("Str.ReasonRequired"));
            return false;
        }
        if (_editor.IsDirty)
        {
            _ui.ShowError(_ui.T(titleKey), _ui.T("Str.SaveFirst"));
            return false;
        }
        return true;
    }

    private async Task MergeAsync(object? parameter)
    {
        var selected = (parameter as System.Collections.IEnumerable)?.OfType<MessageItemViewModel>().ToList() ?? [];
        if (selected.Count != 2)
        {
            _ui.ShowError(_ui.T("Str.Merge"), _ui.T("Str.MergeNeedsTwo"));
            return;
        }
        if (!RequireReason("Str.Merge") || !_ui.Confirm(_ui.T("Str.Merge"), _ui.T("Str.MergeConfirm")))
        {
            return;
        }
        await Worker.RequestAsync("review_merge", new JsonObject
        {
            ["message_ids"] = new JsonArray(selected.Select(m => (JsonNode)m.MessageId).ToArray()),
            ["expected_revisions"] = new JsonArray(selected.Select(m => (JsonNode)m.Model.Revision).ToArray()),
            ["reason"] = _editor!.Reason,
        });
        StatusText = _ui.T("Str.Done");
        await LoadEvidenceAsync();
    }

    private async Task SplitAsync()
    {
        var editor = _editor!;
        // A részhatár egy csak „---”-t tartalmazó sor a munkaváltozat szövegében.
        var parts = editor.Text.Replace("\r\n", "\n").Split("\n---\n")
            .Select(p => p.Trim('\n')).Where(p => p.Trim().Length > 0).ToList();
        if (parts.Count < 2)
        {
            _ui.ShowError(_ui.T("Str.Split"), _ui.T("Str.SplitHint"));
            return;
        }
        if (string.IsNullOrWhiteSpace(editor.Reason))
        {
            _ui.ShowError(_ui.T("Str.Split"), _ui.T("Str.ReasonRequired"));
            return;
        }
        await Worker.RequestAsync("review_split", new JsonObject
        {
            ["message_id"] = editor.MessageId, ["expected_revision"] = editor.Revision,
            ["parts"] = new JsonArray(parts.Select(p => (JsonNode)p).ToArray()), ["reason"] = editor.Reason,
        });
        StatusText = _ui.T("Str.Done");
        editor.ResetEdits();
        await LoadEvidenceAsync();
    }

    private async Task MoveAsync(int step)
    {
        if (!RequireReason("Str.Reorder"))
        {
            return;
        }
        var editor = _editor!;
        // A szegmens sorrendje a teljes (szűretlen) lista szerint.
        var segment = _all.Where(m => m.Model.ConversationId == editor.ConversationId)
            .OrderBy(m => m.Model.OrderIndex).ToList();
        var index = segment.FindIndex(m => m.MessageId == editor.MessageId);
        var target = index + step;
        if (index < 0 || target < 0 || target >= segment.Count)
        {
            return;
        }
        // Feljebb: a cél előtti elem után (vagy az elejére); lejjebb: a következő után.
        string? after = step < 0 ? (target == 0 ? null : segment[target - 1].MessageId) : segment[target].MessageId;
        await Worker.RequestAsync("review_reorder", new JsonObject
        {
            ["message_id"] = editor.MessageId, ["expected_revision"] = editor.Revision,
            ["after_message_id"] = after, ["reason"] = editor.Reason,
        });
        StatusText = _ui.T("Str.Done");
        await LoadEvidenceAsync();
    }

    private async Task AddMessageAsync()
    {
        var editor = _editor!;
        if (string.IsNullOrWhiteSpace(_newMessageText))
        {
            _ui.ShowError(_ui.T("Str.AddMessage"), _ui.T("Str.AddMessageNeedsText"));
            return;
        }
        if (!RequireReason("Str.AddMessage"))
        {
            return;
        }
        var bbox = _draftBbox!;
        var result = await Worker.RequestAsync("review_add", new JsonObject
        {
            ["conversation_id"] = editor.ConversationId, ["after_message_id"] = editor.MessageId,
            ["text"] = _newMessageText, ["direction"] = _newMessageDirection, ["reason"] = editor.Reason,
            ["frame_id"] = CurrentFrame!.FrameId,
            ["bbox"] = new JsonArray(bbox.Select(v => (JsonNode)v).ToArray()),
        });
        NewMessageText = "";
        DraftBbox = null;
        StatusText = _ui.T("Str.Done");
        var created = result.Arr("created_message_ids").Select(e => e.GetString()).FirstOrDefault();
        await LoadEvidenceAsync();
        var item = Messages.FirstOrDefault(m => m.MessageId == created);
        if (item is not null)
        {
            SelectedMessage = item;
        }
    }

    // --- export ---------------------------------------------------------------------

    private async Task ExportInteractiveAsync()
    {
        var ext = _exportFormat;
        var stamp = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmss'Z'", CultureInfo.InvariantCulture);
        var path = _ui.SaveFile(_ui.T("Str.Export"), $"{ext.ToUpperInvariant()}|*.{ext}", $"fct_{_exportVariant}_{stamp}.{ext}",
            _caseDir is null ? null : Path.Combine(_caseDir, "exports"));
        if (path is null)
        {
            return;
        }
        await ExportAsync(path);
    }

    /// <summary>Export a megadott fájlba (a manifest mellé kerül).</summary>
    /// <param name="path">A kimeneti fájl (nem létezhet).</param>
    /// <returns>Az export eredménye.</returns>
    public async Task<JsonElement> ExportAsync(string path)
    {
        var result = await Worker.RequestAsync("start", new JsonObject
        {
            ["command"] = "export", ["format"] = _exportFormat, ["variant"] = _exportVariant, ["output"] = path,
            ["with_history"] = true,
        });
        var partial = result.Bool("is_partial");
        StatusText = _ui.T(partial ? "Str.ExportPartial" : "Str.ExportDone", path);
        return result;
    }

    // --- segédek --------------------------------------------------------------------

    private IWorkerClient Worker => _worker is { IsAlive: true } w
        ? w
        : throw new WorkerCrashedException(_ui.T("Str.WorkerNotRunning"), null);

    private bool ConfirmDiscard() =>
        !HasUnsavedChanges || _ui.Confirm(_ui.T("Str.Unsaved.Title"), _ui.T("Str.Unsaved.SwitchMessage"));

    private static string? NullIfEmpty(string s) => string.IsNullOrWhiteSpace(s) ? null : s;

    private void OnEditorChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(MessageEditorViewModel.IsDirty) or null)
        {
            OnPropertyChanged(nameof(HasUnsavedChanges));
            SaveCommand.RaiseCanExecuteChanged();
        }
        if (e.PropertyName == nameof(MessageEditorViewModel.SelectedSource))
        {
            JumpToSourceCommand.RaiseCanExecuteChanged();
        }
    }

    private void ReportError(Exception ex)
    {
        switch (ex)
        {
            case IpcErrorException ipc:
                _ui.ShowError(_ui.T("Str.Error"), $"{ipc.Message} ({ipc.Code})");
                break;
            case WorkerCrashedException crash:
                ErrorBanner = _ui.T("Str.WorkerCrashed", crash.Message);
                break;
            default:
                _ui.ShowError(_ui.T("Str.Error"), ex.Message);
                break;
        }
        StatusText = _ui.T("Str.Error");
    }

    private void RaiseAll()
    {
        OnPropertyChanged(nameof(IsBusy));
        OnPropertyChanged(nameof(HasUnsavedChanges));
        foreach (var command in new[]
                 {
                     AddEvidenceCommand, ProcessCommand, CancelJobCommand, RefreshCommand, SaveCommand,
                     ApproveCommand, ExcludeCommand, RevertCommand, BatchApproveCommand, ExportCommand,
                     MergeCommand, SplitCommand, MoveUpCommand, MoveDownCommand, AddMessageCommand,
                     AiSuggestCommand, AiAcceptCommand, AiRejectCommand,
                 })
        {
            command.RaiseCanExecuteChanged();
        }
        DiscardCommand.RaiseCanExecuteChanged();
        NextReviewCommand.RaiseCanExecuteChanged();
        PrevReviewCommand.RaiseCanExecuteChanged();
        JumpToSourceCommand.RaiseCanExecuteChanged();
    }
}

/// <summary>Lokalizált választási lehetőség (érték + nyelvváltáskor frissülő címke).</summary>
public sealed class Option : ObservableObject
{
    private readonly IUiServices _ui;

    /// <summary>Létrehozza a lehetőséget.</summary>
    /// <param name="ui">Felületi szolgáltatások.</param>
    /// <param name="value">A gépi érték.</param>
    /// <param name="key">A címke szövegkulcsa.</param>
    public Option(IUiServices ui, string value, string key)
    {
        _ui = ui;
        Value = value;
        Key = key;
    }

    /// <summary>A gépi érték.</summary>
    public string Value { get; }

    /// <summary>A címke szövegkulcsa.</summary>
    public string Key { get; }

    /// <summary>A lokalizált címke.</summary>
    public string Label => _ui.T(Key);

    /// <summary>Több lehetőség egy előtaggal képzett kulcsokkal.</summary>
    /// <param name="ui">Felületi szolgáltatások.</param>
    /// <param name="prefix">Kulcselőtag.</param>
    /// <param name="values">Az értékek.</param>
    /// <returns>A lehetőségek.</returns>
    public static IReadOnlyList<Option> Many(IUiServices ui, string prefix, params string[] values) =>
        values.Select(v => new Option(ui, v, prefix + v)).ToList();

    /// <summary>A címke frissítése (nyelvváltáskor).</summary>
    public void Refresh() => OnPropertyChanged(nameof(Label));

    /// <summary>A címke (a kombók alapértelmezett megjelenítéséhez).</summary>
    /// <returns>A címke.</returns>
    public override string ToString() => Label;
}
