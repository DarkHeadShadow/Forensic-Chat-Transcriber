// =============================================================================
// FCT.Core – üzenetlista-elem és üzenetszerkesztő nézetmodell.
//
// Cél:        A lista elemei megjelenítési adatokat adnak (státusz szövegesen,
//             ikonnal és színosztállyal – soha nem csak színnel; ismeretlen
//             feladó és idő látható jelzéssel – plan.md 7. szakasz).
//             A szerkesztő a nyers OCR és a szerkeszthető munkaváltozat
//             egymás melletti megjelenítését és a módosítás-követést adja
//             (mentetlen változás figyelmeztetéséhez – plan.md 15.).
// =============================================================================

using System.Collections.ObjectModel;
using System.Text.Json;
using FCT.Core.Models;

namespace FCT.Core.ViewModels;

/// <summary>A státuszok megjelenítési osztálya (a téma színe ehhez tartozik).</summary>
public static class StatusKinds
{
    /// <summary>A státusz osztálya: <c>ok</c> (ellenőrzött), <c>warn</c> (ellenőrizendő), <c>err</c>.</summary>
    /// <param name="status">Review-státusz.</param>
    /// <returns>Az osztály neve.</returns>
    public static string KindOf(string status) => status switch
    {
        "verified" or "corrected" => "ok",
        "unreadable" or "excluded" => "err",
        _ => "warn",
    };

    /// <summary>A státusz ikonja (a szín mellett).</summary>
    /// <param name="status">Review-státusz.</param>
    /// <returns>Egy karakteres ikon.</returns>
    public static string IconOf(string status) => status switch
    {
        "verified" or "corrected" => "✔",
        "needs_review" => "!",
        "unreadable" => "✖",
        "excluded" => "⊘",
        _ => "?",
    };
}

/// <summary>Egy üzenet a listában.</summary>
public sealed class MessageItemViewModel : ObservableObject
{
    private readonly IUiServices _ui;
    private MessageSummary _model;

    /// <summary>Létrehozza az elemet.</summary>
    /// <param name="model">Az adatmodell.</param>
    /// <param name="ui">Felületi szolgáltatások (lokalizáció).</param>
    public MessageItemViewModel(MessageSummary model, IUiServices ui)
    {
        _model = model;
        _ui = ui;
    }

    /// <summary>Az adatmodell.</summary>
    public MessageSummary Model
    {
        get => _model;
        set
        {
            if (Set(ref _model, value))
            {
                Refresh();
            }
        }
    }

    /// <summary>Azonosító.</summary>
    public string MessageId => _model.MessageId;

    /// <summary>A munkaváltozat szövege (vagy jelzés, ha nincs).</summary>
    public string DisplayText => string.IsNullOrEmpty(_model.Text) ? _ui.T("Str.NoText") : _model.Text!;

    /// <summary>Lokalizált státusz.</summary>
    public string StatusLabel => _ui.T("Str.Status." + _model.Status);

    /// <summary>Státuszosztály (szín).</summary>
    public string StatusKind => StatusKinds.KindOf(_model.Status);

    /// <summary>Státuszikon.</summary>
    public string StatusIcon => StatusKinds.IconOf(_model.Status);

    /// <summary>Kimenő-e (a buborék jobbra igazodik).</summary>
    public bool IsOutgoing => _model.Direction == "outgoing";

    /// <summary>Feladó, ismeretlennél látható jelzéssel.</summary>
    public string SenderLabel => _model.Sender ?? _ui.T("Str.UnknownSender");

    /// <summary>Idő, ismeretlennél látható jelzéssel.</summary>
    public string TimeLabel => _model.TimestampRaw ?? _ui.T("Str.UnknownTime");

    /// <summary>Igaz, ha a feladó vagy az idő ismeretlen (figyelmeztető jelölés).</summary>
    public bool HasUnknowns => _model.TimestampRaw is null || (_model.Sender is null && _model.Direction == "incoming");

    /// <summary>Szegmens és sorszám.</summary>
    public string Position => $"{_model.SegmentIndex}:{_model.OrderIndex:000}";

    /// <summary>Jelzések egy sorban.</summary>
    public string FlagsLabel => string.Join(", ", _model.Flags.Select(f => _ui.T("Str.Flag." + f)));

    /// <summary>Minden lokalizált szöveg frissítése (nyelvváltáskor).</summary>
    public void Refresh() => OnPropertyChanged(null);
}

/// <summary>A kiválasztott üzenet szerkesztője (nyers OCR + munkaváltozat + források).</summary>
public sealed class MessageEditorViewModel : ObservableObject
{
    private string _text = "";
    private string _sender = "";
    private string _direction = "unknown";
    private string _timestampRaw = "";
    private string _reason = "";
    private bool _senderUnknown;
    private bool _timeUnknown;
    private SourceInfo? _selectedSource;

    /// <summary>Létrehozás a <c>message_detail</c> válaszból.</summary>
    /// <param name="detail">A válasz payloadja.</param>
    public MessageEditorViewModel(JsonElement detail)
    {
        var m = detail.GetProperty("message");
        MessageId = m.Str("message_id") ?? "";
        ConversationId = m.Str("conversation_id") ?? "";
        EvidenceId = m.Str("evidence_id") ?? "";
        Revision = (int)(m.Long("revision") ?? 1);
        Status = m.Str("review_status") ?? "";
        Origin = m.Str("origin") ?? "";
        OcrText = m.Str("text_candidate") ?? "";
        IsCurrent = m.Bool("current");
        Flags = m.Arr("flags").Select(f => f.GetString() ?? "").ToList();
        OriginalText = m.Str("text_verified") ?? m.Str("text_candidate") ?? "";
        OriginalSender = m.Str("sender_label");
        OriginalDirection = m.Str("direction") ?? "unknown";
        OriginalTimestampRaw = m.Str("timestamp_raw");
        Sources = new ObservableCollection<SourceInfo>(detail.Arr("sources").Select(SourceInfo.From));
        History = new ObservableCollection<HistoryEntry>(detail.Arr("history").Select(HistoryEntry.From));
        ResetEdits();
        _selectedSource = Sources.FirstOrDefault();
    }

    /// <summary>Az üzenet azonosítója.</summary>
    public string MessageId { get; }

    /// <summary>A szegmens azonosítója.</summary>
    public string ConversationId { get; }

    /// <summary>A bizonyíték azonosítója.</summary>
    public string EvidenceId { get; }

    /// <summary>A betöltött revízió (optimistic concurrency).</summary>
    public int Revision { get; }

    /// <summary>A betöltött review-státusz.</summary>
    public string Status { get; }

    /// <summary>Eredet (reconstructed / manual).</summary>
    public string Origin { get; }

    /// <summary>A nyers OCR-szöveg (soha nem szerkeszthető).</summary>
    public string OcrText { get; }

    /// <summary>A munkaváltozatbeli (aktív rekonstrukcióhoz tartozó) üzenet-e.</summary>
    public bool IsCurrent { get; }

    /// <summary>Rekonstrukciós jelzések.</summary>
    public IReadOnlyList<string> Flags { get; }

    /// <summary>A betöltött munkaváltozat-szöveg.</summary>
    public string OriginalText { get; }

    /// <summary>A betöltött feladó.</summary>
    public string? OriginalSender { get; }

    /// <summary>A betöltött irány.</summary>
    public string OriginalDirection { get; }

    /// <summary>A betöltött idő.</summary>
    public string? OriginalTimestampRaw { get; }

    /// <summary>Források (képkocka, kivágás, nyers OCR).</summary>
    public ObservableCollection<SourceInfo> Sources { get; }

    /// <summary>Módosítási előzmény.</summary>
    public ObservableCollection<HistoryEntry> History { get; }

    /// <summary>A kiválasztott forrás.</summary>
    public SourceInfo? SelectedSource
    {
        get => _selectedSource;
        set => Set(ref _selectedSource, value);
    }

    /// <summary>A szerkeszthető szöveg (magyar ékezetekkel, sortörésekkel).</summary>
    public string Text
    {
        get => _text;
        set => SetDirty(ref _text, value);
    }

    /// <summary>A szerkeszthető feladócímke.</summary>
    public string Sender
    {
        get => _sender;
        set => SetDirty(ref _sender, value);
    }

    /// <summary>Ismeretlennek jelölt feladó.</summary>
    public bool SenderUnknown
    {
        get => _senderUnknown;
        set => SetDirty(ref _senderUnknown, value);
    }

    /// <summary>A szerkeszthető irány.</summary>
    public string Direction
    {
        get => _direction;
        set => SetDirty(ref _direction, value);
    }

    /// <summary>A szerkeszthető látható idő.</summary>
    public string TimestampRaw
    {
        get => _timestampRaw;
        set => SetDirty(ref _timestampRaw, value);
    }

    /// <summary>Ismeretlennek jelölt idő.</summary>
    public bool TimeUnknown
    {
        get => _timeUnknown;
        set => SetDirty(ref _timeUnknown, value);
    }

    /// <summary>A javítás indoka (kötelező a mentéshez).</summary>
    public string Reason
    {
        get => _reason;
        set => Set(ref _reason, value);
    }

    /// <summary>A mentésre váró mezőváltozások (mező, érték, ismeretlen?).</summary>
    public IReadOnlyList<(string Field, string? Value, bool Unknown)> Changes
    {
        get
        {
            var changes = new List<(string, string?, bool)>();
            if (_text != OriginalText)
            {
                changes.Add(("text", _text, false));
            }
            if (_senderUnknown && OriginalSender is not null)
            {
                changes.Add(("sender_label", null, true));
            }
            else if (!_senderUnknown && _sender != (OriginalSender ?? "") && _sender.Length > 0)
            {
                changes.Add(("sender_label", _sender, false));
            }
            if (_direction != OriginalDirection)
            {
                changes.Add(("direction", _direction, false));
            }
            if (_timeUnknown && OriginalTimestampRaw is not null)
            {
                changes.Add(("timestamp_raw", null, true));
            }
            else if (!_timeUnknown && _timestampRaw != (OriginalTimestampRaw ?? "") && _timestampRaw.Length > 0)
            {
                changes.Add(("timestamp_raw", _timestampRaw, false));
            }
            return changes;
        }
    }

    /// <summary>Van-e mentetlen módosítás.</summary>
    public bool IsDirty => Changes.Count > 0;

    /// <summary>A szerkesztett értékek visszaállítása a betöltött állapotra.</summary>
    public void ResetEdits()
    {
        _text = OriginalText;
        _sender = OriginalSender ?? "";
        _senderUnknown = false;
        _direction = OriginalDirection;
        _timestampRaw = OriginalTimestampRaw ?? "";
        _timeUnknown = false;
        OnPropertyChanged(null);
    }

    /// <summary>Korábbi (még nem mentett) szerkesztések újraalkalmazása, pl. elavult revízió utáni újratöltéskor.</summary>
    /// <param name="previous">A korábbi szerkesztő.</param>
    public void ReapplyEdits(MessageEditorViewModel previous)
    {
        _text = previous._text;
        _sender = previous._sender;
        _senderUnknown = previous._senderUnknown;
        _direction = previous._direction;
        _timestampRaw = previous._timestampRaw;
        _timeUnknown = previous._timeUnknown;
        _reason = previous._reason;
        OnPropertyChanged(null);
    }

    private void SetDirty<T>(ref T field, T value, [System.Runtime.CompilerServices.CallerMemberName] string? name = null)
    {
        if (Set(ref field, value, name))
        {
            OnPropertyChanged(nameof(IsDirty));
        }
    }
}
