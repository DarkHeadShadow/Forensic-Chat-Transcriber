// =============================================================================
// FCT.Tests – a főablak nézetmodelljének tesztjei hamis workerrel.
//
// Ellenőrzött követelmények (plan.md 7. és 15. szakasz):
//   - szűrés státusz, irány, szöveg (ékezet nélkül is) és dátum szerint; számlálók;
//   - mentetlen módosítás: üzenetváltáskor megerősítés, elutasításnál marad;
//   - mentés ≠ jóváhagyás: mentés indokkal, review_update a látott revízióval;
//     jóváhagyás mentetlen módosítással tiltva;
//   - elavult revízió: friss állapot betöltése, a saját szerkesztés megtartva;
//   - kötegelt jóváhagyás csak előnézettel, rekordonként külön művelettel;
//   - worker-összeomlás: hibasáv; nyelvváltás: címkék frissülnek.
// =============================================================================

using System.Text.Json.Nodes;
using FCT.Core.Ipc;
using FCT.Core.ViewModels;

namespace FCT.Tests;

/// <summary>Nézetmodell-tesztek.</summary>
public static class ViewModelTests
{
    private const string Evidence =
        "{\"evidence\":[{\"evidence_id\":\"e1\",\"original_filename\":\"a.mp4\",\"sha256\":\"x\"," +
        "\"integrity_status\":\"VALID\",\"media_path\":\"a.mp4\",\"active_job_id\":\"j\",\"status_counts\":{}," +
        "\"segments\":[]}]}";

    private static string Messages(params (string Id, string Status, string Dir, string Text, string? Day, int Rev)[] rows) =>
        "{\"messages\":[" + string.Join(",", rows.Select((r, i) =>
            $"{{\"message_id\":\"{r.Id}\",\"evidence_id\":\"e1\",\"conversation_id\":\"c\",\"segment_index\":0," +
            $"\"order_index\":{i},\"review_status\":\"{r.Status}\",\"revision\":{r.Rev},\"direction\":\"{r.Dir}\"," +
            $"\"sender_label\":null,\"timestamp_raw\":\"9:0{i}\",\"timestamp_normalized\":" +
            (r.Day is null ? "null" : $"\"{r.Day}T09:00\"") +
            $",\"text\":\"{r.Text}\",\"text_ocr\":\"{r.Text}\",\"flags\":[],\"origin\":\"reconstructed\"}}")) + "]}";

    private static string Detail(string id, string text, int revision, string? verified = null) =>
        $"{{\"message\":{{\"message_id\":\"{id}\",\"conversation_id\":\"c\",\"evidence_id\":\"e1\"," +
        $"\"revision\":{revision},\"review_status\":\"unreviewed\",\"origin\":\"reconstructed\"," +
        $"\"text_candidate\":\"{text}\",\"text_verified\":{(verified is null ? "null" : $"\"{verified}\"")}," +
        "\"current\":true,\"flags\":[],\"direction\":\"incoming\",\"sender_label\":null,\"timestamp_raw\":\"9:00\"}," +
        "\"sources\":[{\"observation_id\":\"o1\",\"role\":\"primary\",\"frame_id\":\"f1\",\"decode_index\":3," +
        "\"video_position_us\":1000000,\"frame_width\":100,\"frame_height\":100,\"frame_path\":null," +
        "\"crop_path\":null,\"bbox\":[1,2,30,40]}],\"history\":[]}";

    private static readonly (string, string, string, string, string?, int)[] Rows =
    [
        ("m1", "needs_review", "incoming", "Szia, holnap találkozunk?", "2026-11-28", 1),
        ("m2", "verified", "outgoing", "OK", "2026-11-28", 2),
        ("m3", "unreviewed", "incoming", "Hozom a hűtőt", "2026-11-29", 1),
        ("m4", "unreviewed", "outgoing", "Köszönöm", null, 1),
    ];

    private static async Task<(MainViewModel Vm, FakeWorker Worker, FakeUi Ui)> Create()
    {
        var worker = new FakeWorker();
        var revisions = Rows.ToDictionary(r => r.Item1, r => r.Item6);
        worker.Handler = (type, payload) =>
        {
            var command = payload["command"]?.GetValue<string>();
            return (type, command) switch
            {
                ("start", "case_info") => Evidence,
                ("start", "list_messages") => Messages(Rows),
                ("start", "frames") => "{\"frames\":[{\"frame_id\":\"f0\",\"decode_index\":0},{\"frame_id\":\"f1\",\"decode_index\":3}]}",
                ("start", "message_detail") => Detail(payload["message_id"]!.GetValue<string>(), "Szia, holnap talalkozunk?",
                    revisions[payload["message_id"]!.GetValue<string>()]),
                ("review_update", _) => $"{{\"revisions\":{{\"{payload["message_id"]}\":{payload["expected_revision"]!.GetValue<int>() + 1}}}}}",
                _ => "{}",
            };
        };
        var ui = new FakeUi();
        var vm = new MainViewModel(ui, _ => Task.FromResult<IWorkerClient>(worker));
        await vm.InitializeAsync("C:\\ügy");
        return (vm, worker, ui);
    }

    /// <summary>Szűrés és számlálók.</summary>
    [Test]
    public static async Task FiltersAndCounters()
    {
        var (vm, _, _) = await Create();
        Assert.Equal(4, vm.Messages.Count);
        vm.StatusFilter = "unreviewed";
        Assert.Equal(2, vm.Messages.Count);
        vm.StatusFilter = "all";
        vm.DirectionFilter = "outgoing";
        Assert.Equal(2, vm.Messages.Count);
        vm.DirectionFilter = "all";
        vm.TextFilter = "HUTOT"; // kis-nagybetű és ékezet nélkül is illeszkedik
        Assert.Equal("m3", vm.Messages.Single().MessageId);
        vm.TextFilter = "";
        vm.DateFrom = "2026-11-29";
        Assert.Equal("m3", vm.Messages.Single().MessageId); // ismeretlen dátum nem illeszkedik
        vm.DateFrom = "";
        Assert.True(vm.CountersText.Contains("(4,4)") || vm.CountersText.Contains("4,4"), vm.CountersText);
        Assert.Equal("hu:Str.UnknownSender", vm.Messages[0].SenderLabel); // ismeretlen feladó látható jelzéssel
    }

    /// <summary>Mentetlen módosítás: váltáskor megerősítés; elutasításnál a kijelölés marad.</summary>
    [Test]
    public static async Task UnsavedChangesGuardSelection()
    {
        var (vm, _, ui) = await Create();
        vm.SelectedMessage = vm.Messages[0];
        Assert.True(vm.Editor is not null && !vm.HasUnsavedChanges, "betöltve, tisztán");
        vm.Editor!.Text = "Szia, holnap találkozunk?";
        Assert.True(vm.HasUnsavedChanges, "módosítva");
        ui.ConfirmAnswer = false;
        vm.SelectedMessage = vm.Messages[2];
        Assert.Equal("m1", vm.SelectedMessage!.MessageId);
        Assert.True(vm.HasUnsavedChanges, "a szerkesztés megmaradt");
        ui.ConfirmAnswer = true;
        vm.SelectedMessage = vm.Messages[2];
        Assert.Equal("m3", vm.SelectedMessage!.MessageId);
        Assert.Equal(2, ui.Confirms.Count);
    }

    /// <summary>Mentés indokkal és a látott revízióval; jóváhagyás mentés előtt tiltva.</summary>
    [Test]
    public static async Task SaveRequiresReasonAndUsesRevision()
    {
        var (vm, worker, ui) = await Create();
        vm.SelectedMessage = vm.Messages[0];
        vm.Editor!.Text = "Szia, holnap találkozunk?";
        await vm.ApproveCommand.ExecuteAsync(null);
        Assert.True(ui.Errors.Contains("hu:Str.SaveFirst"), "mentés és jóváhagyás külön");
        await vm.SaveCommand.ExecuteAsync(null);
        Assert.True(ui.Errors.Contains("hu:Str.ReasonRequired"), "indok nélkül nincs mentés");
        Assert.True(!worker.Requests.Any(r => r.Type == "review_update"), "nem ment el kérés");
        vm.Editor.Reason = "ékezet a kivágás alapján";
        await vm.SaveCommand.ExecuteAsync(null);
        var update = worker.Requests.Single(r => r.Type == "review_update").Payload;
        Assert.Equal("text", update["field"]!.GetValue<string>());
        Assert.Equal(1, update["expected_revision"]!.GetValue<int>());
        Assert.Equal("Szia, holnap találkozunk?", update["value"]!.GetValue<string>());
    }

    /// <summary>Elavult revízió: friss állapot, a saját szerkesztés megtartva.</summary>
    [Test]
    public static async Task StaleRevisionReloadsAndKeepsEdits()
    {
        var (vm, worker, ui) = await Create();
        var inner = worker.Handler;
        worker.Handler = (type, payload) => type == "review_update"
            ? throw new IpcErrorException("stale_revision", "elavult", default, 3)
            : inner(type, payload);
        vm.SelectedMessage = vm.Messages[0];
        vm.Editor!.Text = "Saját javítás";
        vm.Editor.Reason = "indok";
        await vm.SaveCommand.ExecuteAsync(null);
        Assert.True(ui.Errors.Contains("hu:Str.Conflict.Text"), "ütközés jelezve");
        Assert.Equal("Saját javítás", vm.Editor!.Text);
        Assert.True(vm.HasUnsavedChanges, "a szerkesztés mentetlenként megmaradt");
    }

    /// <summary>Kötegelt jóváhagyás: előnézet nélkül/elutasítva nincs művelet; jóváhagyva rekordonként egy.</summary>
    [Test]
    public static async Task BatchApproveNeedsPreview()
    {
        var (vm, worker, ui) = await Create();
        var selected = vm.Messages.ToList(); // m2 már ellenőrzött → kimarad
        ui.BatchAnswer = false;
        await vm.BatchApproveCommand.ExecuteAsync(selected);
        Assert.Equal(3, ui.BatchLines.Count);
        Assert.True(!worker.Requests.Any(r => r.Type == "review_approve"), "elutasítva: nincs művelet");
        ui.BatchAnswer = true;
        await vm.BatchApproveCommand.ExecuteAsync(selected);
        var approvals = worker.Requests.Where(r => r.Type == "review_approve").ToList();
        Assert.Equal(3, approvals.Count);
        Assert.True(approvals.All(a => a.Payload["expected_revision"] is not null), "revízióval");
    }

    /// <summary>Ugrás a forrásra: képkocka és befoglaló; worker-összeomlás: hibasáv.</summary>
    [Test]
    public static async Task JumpToSourceAndCrash()
    {
        var (vm, worker, _) = await Create();
        long? seek = null;
        vm.SeekRequested += (_, us) => seek = us;
        vm.SelectedMessage = vm.Messages[0];
        Assert.Equal("f1", vm.CurrentFrame!.FrameId);
        Assert.Equal(30, vm.Overlay![2]);
        Assert.Equal(1_000_000L, seek);
        vm.PrevFrameCommand.Execute(null);
        Assert.True(vm.Overlay is null, "más képkockán nincs befoglaló");
        worker.Crash();
        Assert.True(vm.ErrorBanner is not null && vm.ErrorBanner.Contains("Str.WorkerCrashed"), "hibasáv");
    }

    /// <summary>Nyelvváltás: a felület és a címkék frissülnek.</summary>
    [Test]
    public static async Task LanguageSwitchRefreshesLabels()
    {
        var (vm, _, ui) = await Create();
        Assert.Equal("hu:Str.Status.needs_review", vm.Messages[0].StatusLabel);
        vm.Language = "en";
        Assert.Equal("en", ui.Language);
        Assert.Equal("en:Str.Status.needs_review", vm.Messages[0].StatusLabel);
        Assert.Equal("en:Str.Status.all", vm.StatusFilters[0].Label);
    }

    /// <summary>Szerkezeti javítások a felületről: összevonás, szétválasztás, átsorolás, kézi felvétel.</summary>
    [Test]
    public static async Task StructuralOperations()
    {
        var (vm, worker, ui) = await Create();
        vm.SelectedMessage = vm.Messages[0];
        vm.Editor!.Reason = "szerkezeti javítás";

        // Összevonás: pontosan két kijelölt üzenet, a látott revíziókkal.
        await vm.MergeCommand.ExecuteAsync(new[] { vm.Messages[0] });
        Assert.True(ui.Errors.Contains("hu:Str.MergeNeedsTwo"), "egy üzenet nem vonható össze");
        await vm.MergeCommand.ExecuteAsync(new[] { vm.Messages[0], vm.Messages[1] });
        var merge = worker.Requests.Single(r => r.Type == "review_merge").Payload;
        Assert.Equal(2, merge["message_ids"]!.AsArray().Count);
        Assert.Equal(2, merge["expected_revisions"]![1]!.GetValue<int>());

        // Szétválasztás a „---” sor mentén.
        vm.SelectedMessage = vm.Messages[0];
        vm.Editor!.Reason = "két buborék";
        vm.Editor.Text = "OK\n---\nOK";
        await vm.SplitCommand.ExecuteAsync(null);
        var split = worker.Requests.Single(r => r.Type == "review_split").Payload;
        Assert.Equal(2, split["parts"]!.AsArray().Count);
        Assert.Equal("OK", split["parts"]![1]!.GetValue<string>());

        // Átsorolás lefelé: a következő üzenet után kerül.
        vm.SelectedMessage = vm.Messages[0];
        vm.Editor!.Reason = "sorrend";
        await vm.MoveDownCommand.ExecuteAsync(null);
        var reorder = worker.Requests.Single(r => r.Type == "review_reorder").Payload;
        Assert.Equal("m2", reorder["after_message_id"]!.GetValue<string>());

        // Kézi felvétel: csak kijelölt téglalappal és szöveggel; képkocka + bbox forrás.
        vm.Editor!.Reason = "kimaradt buborék";
        Assert.True(!vm.AddMessageCommand.CanExecute(null), "téglalap nélkül nem vehető fel");
        vm.SetDraftBbox(10, 20, 200, 80);
        vm.NewMessageText = "Hiányzó üzenet";
        await vm.AddMessageCommand.ExecuteAsync(null);
        var add = worker.Requests.Single(r => r.Type == "review_add").Payload;
        Assert.Equal("f1", add["frame_id"]!.GetValue<string>());
        Assert.Equal(200, add["bbox"]![2]!.GetValue<int>());
        Assert.Equal("m1", add["after_message_id"]!.GetValue<string>());
        Assert.True(vm.DraftBbox is null && vm.NewMessageText.Length == 0, "felvétel után a kijelölés törlődik");
    }

    /// <summary>
    /// M10 AI-javaslatok: kikapcsolva nincs AI-kérés; bekapcsolva a javaslat elkülönítve
    /// jelenik meg, átvétele indokkal, megerősítéssel és a látott revízióval történik.
    /// </summary>
    [Test]
    public static async Task AiSuggestionsAreOptInAndReviewed()
    {
        var (vm, worker, ui) = await Create();
        var inner = worker.Handler;
        worker.Handler = (type, payload) => payload["command"]?.GetValue<string>() switch
        {
            "ai_list" => "{\"suggestions\":[{\"suggestion_id\":\"s1\",\"message_id\":\"m1\"," +
                         "\"observation_id\":\"o1\",\"model\":\"minicpm\",\"model_digest\":\"abcdef0123456789\"," +
                         "\"text\":\"Szia, holnap találkozunk?\",\"comparison\":\"different\",\"flags\":[]," +
                         "\"status\":\"ok\",\"decision\":\"pending\",\"created_utc\":\"2026-12-01T10:00:00Z\"}]}",
            "ai_accept" => "{\"revision\":2}",
            _ => inner(type, payload),
        };

        // Alapból kikapcsolva: üzenetválasztáskor semmilyen AI-kérés nem megy ki.
        Assert.True(!vm.AiEnabled, "az AI alapból kikapcsolt");
        vm.SelectedMessage = vm.Messages[0];
        Assert.True(!worker.Requests.Any(r => r.Payload["command"]?.GetValue<string>()?.StartsWith("ai_") == true),
            "kikapcsolt AI mellett nincs AI-kérés");
        Assert.True(!vm.AiSuggestCommand.CanExecute(null), "kikapcsolva a kérés gomb tiltott");

        // Bekapcsolva: a kijelölt üzenet javaslatai betöltődnek.
        vm.AiEnabled = true;
        await Task.Delay(50);
        Assert.Equal(1, vm.AiSuggestions.Count);
        Assert.Equal("s1", vm.SelectedAiSuggestion!.SuggestionId);

        // Átvétel indok nélkül: hiba, kérés nélkül.
        await vm.AiAcceptCommand.ExecuteAsync(null);
        Assert.True(ui.Errors.Contains("hu:Str.ReasonRequired"), "indok nélkül nincs átvétel");
        Assert.True(!worker.Requests.Any(r => r.Payload["command"]?.GetValue<string>() == "ai_accept"), "nem ment ki");

        // Átvétel indokkal és megerősítéssel: a látott revízióval.
        vm.Editor!.Reason = "a kivágáson ékezetes";
        await vm.AiAcceptCommand.ExecuteAsync(null);
        var accept = worker.Requests.Single(r => r.Payload["command"]?.GetValue<string>() == "ai_accept").Payload;
        Assert.Equal("s1", accept["suggestion_id"]!.GetValue<string>());
        Assert.Equal(1, accept["expected_revision"]!.GetValue<int>());
        Assert.Equal("a kivágáson ékezetes", accept["reason"]!.GetValue<string>());
        Assert.True(ui.Confirms.Count >= 1, "az átvétel megerősítést kér");

        // Kikapcsoláskor a javaslatok eltűnnek.
        vm.AiEnabled = false;
        Assert.Equal(0, vm.AiSuggestions.Count);
    }
}
