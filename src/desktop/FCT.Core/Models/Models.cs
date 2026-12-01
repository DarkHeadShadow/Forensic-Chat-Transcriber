// =============================================================================
// FCT.Core – a worker válaszaiból képzett adatmodellek.
//
// Cél:        A JSON válaszok típusos, változtathatatlan rekordokká alakítása.
//             A mezőnevek a Python oldal (fct_engine.ipc.worker) kulcsait
//             követik; hiányzó opcionális mező null.
// Korlát:     A modellek csak megjelenítésre szolgálnak; módosítás kizárólag
//             review IPC paranccsal történik (a GUI nem ír adatbázist).
// =============================================================================

using System.Text.Json;

namespace FCT.Core.Models;

/// <summary>Biztonságos olvasó segédfüggvények <see cref="JsonElement"/>-hez.</summary>
public static class Json
{
    /// <summary>Szöveges mező, vagy null.</summary>
    /// <param name="e">Az objektum.</param>
    /// <param name="name">A mező neve.</param>
    /// <returns>Az érték vagy null.</returns>
    public static string? Str(this JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String
            ? v.GetString() : null;

    /// <summary>Egész mező, vagy null.</summary>
    /// <param name="e">Az objektum.</param>
    /// <param name="name">A mező neve.</param>
    /// <returns>Az érték vagy null.</returns>
    public static long? Long(this JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number
            ? v.GetInt64() : null;

    /// <summary>Logikai mező (hiányzó = hamis).</summary>
    /// <param name="e">Az objektum.</param>
    /// <param name="name">A mező neve.</param>
    /// <returns>Az érték.</returns>
    public static bool Bool(this JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.True;

    /// <summary>Tömb elemei (hiányzó = üres).</summary>
    /// <param name="e">Az objektum.</param>
    /// <param name="name">A mező neve.</param>
    /// <returns>Az elemek.</returns>
    public static IEnumerable<JsonElement> Arr(this JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Array
            ? v.EnumerateArray() : [];
}

/// <summary>Egy bizonyíték az ügyben.</summary>
/// <param name="EvidenceId">Azonosító.</param>
/// <param name="FileName">Eredeti fájlnév.</param>
/// <param name="Sha256">SHA-256 lenyomat.</param>
/// <param name="Integrity">VALID / INVALID.</param>
/// <param name="MediaPath">A munkapéldány útvonala (csak olvasásra).</param>
/// <param name="Processed">Van-e aktív rekonstrukció.</param>
/// <param name="StatusCounts">Üzenetszám státuszonként.</param>
/// <param name="Segments">Szegmensek (conversation_id, sorszám).</param>
public sealed record EvidenceInfo(string EvidenceId, string FileName, string Sha256, string Integrity, string MediaPath,
    bool Processed, IReadOnlyDictionary<string, int> StatusCounts, IReadOnlyList<(string Id, int Index)> Segments)
{
    /// <summary>Létrehozás a <c>case_info</c> válasz egy eleméből.</summary>
    /// <param name="e">A JSON elem.</param>
    /// <returns>A modell.</returns>
    public static EvidenceInfo From(JsonElement e)
    {
        var counts = new Dictionary<string, int>();
        if (e.TryGetProperty("status_counts", out var c) && c.ValueKind == JsonValueKind.Object)
        {
            foreach (var p in c.EnumerateObject())
            {
                counts[p.Name] = p.Value.GetInt32();
            }
        }
        var segments = e.Arr("segments").Select(s => (s.Str("conversation_id") ?? "", (int)(s.Long("segment_index") ?? 0)))
            .ToList();
        return new EvidenceInfo(e.Str("evidence_id") ?? "", e.Str("original_filename") ?? "", e.Str("sha256") ?? "",
            e.Str("integrity_status") ?? "", e.Str("media_path") ?? "", e.Str("active_job_id") is not null, counts, segments);
    }

    /// <summary>Megjelenített név.</summary>
    /// <returns>Fájlnév és integritás.</returns>
    public override string ToString() => $"{FileName} [{Integrity}]";
}

/// <summary>Egy üzenet a listában.</summary>
/// <param name="MessageId">Azonosító.</param>
/// <param name="EvidenceId">Bizonyíték.</param>
/// <param name="ConversationId">Szegmens.</param>
/// <param name="SegmentIndex">Szegmens sorszáma.</param>
/// <param name="OrderIndex">Sorrend a szegmensben.</param>
/// <param name="Status">Review-státusz.</param>
/// <param name="Revision">Revízió.</param>
/// <param name="Direction">Irány.</param>
/// <param name="Sender">Feladócímke.</param>
/// <param name="TimestampRaw">Látható idő.</param>
/// <param name="TimestampNormalized">Normalizált idő (időzóna nélkül).</param>
/// <param name="Text">A munkaváltozat szövege.</param>
/// <param name="OcrText">Nyers OCR-szöveg.</param>
/// <param name="Flags">Jelzések.</param>
/// <param name="Origin">reconstructed / manual.</param>
/// <param name="VideoPositionUs">Az első forrás videópozíciója.</param>
public sealed record MessageSummary(string MessageId, string EvidenceId, string ConversationId, int SegmentIndex,
    int OrderIndex, string Status, int Revision, string Direction, string? Sender, string? TimestampRaw,
    string? TimestampNormalized, string? Text, string? OcrText, IReadOnlyList<string> Flags, string Origin,
    long? VideoPositionUs)
{
    /// <summary>Létrehozás a <c>list_messages</c> válasz egy eleméből.</summary>
    /// <param name="e">A JSON elem.</param>
    /// <returns>A modell.</returns>
    public static MessageSummary From(JsonElement e) => new(
        e.Str("message_id") ?? "", e.Str("evidence_id") ?? "", e.Str("conversation_id") ?? "",
        (int)(e.Long("segment_index") ?? 0), (int)(e.Long("order_index") ?? 0), e.Str("review_status") ?? "",
        (int)(e.Long("revision") ?? 1), e.Str("direction") ?? "unknown", e.Str("sender_label"),
        e.Str("timestamp_raw"), e.Str("timestamp_normalized"), e.Str("text"), e.Str("text_ocr"),
        e.Arr("flags").Select(f => f.GetString() ?? "").ToList(), e.Str("origin") ?? "reconstructed",
        e.Long("video_position_us"));
}

/// <summary>Egy forrás-megfigyelés (képkocka és kivágás).</summary>
/// <param name="ObservationId">Azonosító.</param>
/// <param name="Role">primary / partial / repeat_view.</param>
/// <param name="FrameId">Képkocka.</param>
/// <param name="DecodeIndex">Dekódolási sorszám.</param>
/// <param name="Pts">PTS.</param>
/// <param name="VideoPositionUs">Videópozíció (µs).</param>
/// <param name="FrameWidth">Képkocka szélessége.</param>
/// <param name="FrameHeight">Képkocka magassága.</param>
/// <param name="FramePath">A pontos képkocka-PNG.</param>
/// <param name="CropPath">A buborék kivágása.</param>
/// <param name="Bbox">Befoglaló (x, y, szélesség, magasság).</param>
/// <param name="OcrText">A forrás nyers OCR-szövege.</param>
/// <param name="OcrEngine">OCR-motor és verzió.</param>
public sealed record SourceInfo(string ObservationId, string Role, string FrameId, int DecodeIndex, long? Pts,
    long? VideoPositionUs, int FrameWidth, int FrameHeight, string? FramePath, string? CropPath, int[] Bbox,
    string? OcrText, string? OcrEngine)
{
    /// <summary>Létrehozás a <c>message_detail</c> forráseleméből.</summary>
    /// <param name="e">A JSON elem.</param>
    /// <returns>A modell.</returns>
    public static SourceInfo From(JsonElement e) => new(
        e.Str("observation_id") ?? "", e.Str("role") ?? "", e.Str("frame_id") ?? "", (int)(e.Long("decode_index") ?? 0),
        e.Long("pts"), e.Long("video_position_us"), (int)(e.Long("frame_width") ?? 0), (int)(e.Long("frame_height") ?? 0),
        e.Str("frame_path"), e.Str("crop_path"), e.Arr("bbox").Select(x => x.GetInt32()).ToArray(),
        e.Str("ocr_text"), e.Str("ocr_engine"));
}

/// <summary>Egy review esemény (előzmény).</summary>
/// <param name="EventType">Típus.</param>
/// <param name="Field">Mező.</param>
/// <param name="OldValue">Előző érték (JSON szöveg).</param>
/// <param name="NewValue">Új érték (JSON szöveg).</param>
/// <param name="Reason">Indok.</param>
/// <param name="Examiner">Vizsgáló.</param>
/// <param name="CreatedUtc">Időpont (UTC).</param>
/// <param name="RevisionAfter">Revízió az esemény után.</param>
/// <param name="EventId">Esemény-azonosító.</param>
public sealed record HistoryEntry(string EventType, string? Field, string OldValue, string NewValue, string? Reason,
    string Examiner, string CreatedUtc, int RevisionAfter, string EventId)
{
    /// <summary>Létrehozás az előzmény egy eleméből.</summary>
    /// <param name="e">A JSON elem.</param>
    /// <returns>A modell.</returns>
    public static HistoryEntry From(JsonElement e) => new(
        e.Str("event_type") ?? "", e.Str("field"),
        e.TryGetProperty("old_value", out var o) ? o.GetRawText() : "null",
        e.TryGetProperty("new_value", out var n) ? n.GetRawText() : "null",
        e.Str("reason"), e.Str("examiner") ?? "", e.Str("created_utc") ?? "", (int)(e.Long("revision_after") ?? 0),
        e.Str("review_event_id") ?? "");
}

/// <summary>Egy mentett képkocka (előző/következő navigációhoz).</summary>
/// <param name="FrameId">Azonosító.</param>
/// <param name="DecodeIndex">Dekódolási sorszám.</param>
/// <param name="VideoPositionUs">Videópozíció.</param>
/// <param name="FramePath">PNG útvonal.</param>
public sealed record FrameInfo(string FrameId, int DecodeIndex, long? VideoPositionUs, string? FramePath)
{
    /// <summary>Létrehozás a <c>frames</c> válasz egy eleméből.</summary>
    /// <param name="e">A JSON elem.</param>
    /// <returns>A modell.</returns>
    public static FrameInfo From(JsonElement e) => new(
        e.Str("frame_id") ?? "", (int)(e.Long("decode_index") ?? 0), e.Long("video_position_us"), e.Str("frame_path"));
}

/// <summary>Egy AI-javaslat (M10): elkülönített, vizsgálói döntésre váró gépi olvasat.</summary>
/// <param name="SuggestionId">Azonosító.</param>
/// <param name="MessageId">Az üzenet.</param>
/// <param name="ObservationId">A forrásnézet, amelyet a modell látott.</param>
/// <param name="Model">A modell neve.</param>
/// <param name="ModelDigest">A modell lenyomata (SHA-256).</param>
/// <param name="Text">A modell nyers kimenete (hibánál null).</param>
/// <param name="Comparison">same / different / error (a munkaváltozathoz képest).</param>
/// <param name="Flags">Gyanújelzések (pl. repetition, text_where_ocr_empty).</param>
/// <param name="Status">ok / empty / error.</param>
/// <param name="Decision">pending / accepted / rejected.</param>
/// <param name="CreatedUtc">Létrehozás ideje (UTC).</param>
public sealed record AiSuggestion(string SuggestionId, string MessageId, string ObservationId, string Model,
    string ModelDigest, string? Text, string Comparison, IReadOnlyList<string> Flags, string Status, string Decision,
    string CreatedUtc)
{
    /// <summary>Létrehozás az <c>ai_list</c> válasz egy eleméből.</summary>
    /// <param name="e">A JSON elem.</param>
    /// <returns>A modell.</returns>
    public static AiSuggestion From(JsonElement e) => new(
        e.Str("suggestion_id") ?? "", e.Str("message_id") ?? "", e.Str("observation_id") ?? "",
        e.Str("model") ?? "", e.Str("model_digest") ?? "", e.Str("text"), e.Str("comparison") ?? "",
        e.Arr("flags").Select(f => f.GetString() ?? "").ToList(), e.Str("status") ?? "",
        e.Str("decision") ?? "pending", e.Str("created_utc") ?? "");

    /// <summary>Átvehető-e (még nem döntöttek róla, és van használható szövege).</summary>
    public bool IsUsable => Decision == "pending" && Status == "ok" && !string.IsNullOrEmpty(Text);

    /// <summary>Elbírálható-e még (elfogadás vagy elutasítás).</summary>
    public bool IsPending => Decision == "pending";

    /// <summary>Van-e gyanújelzés (a felület figyelmeztető színnel mutatja).</summary>
    public bool HasFlags => Flags.Count > 0;

    /// <summary>A jelzések vesszővel (üres, ha nincs).</summary>
    public string FlagsText => string.Join(", ", Flags);

    /// <summary>A lenyomat rövid alakja megjelenítéshez.</summary>
    public string ShortDigest => ModelDigest.Length > 12 ? ModelDigest[..12] : ModelDigest;
}
