// =============================================================================
// FCT.Tests – közös segédek: útvonalak, valódi Python fixture, hamis worker és
// hamis felületi szolgáltatás a nézetmodell-tesztekhez.
// =============================================================================

using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using FCT.Core.Ipc;
using FCT.Core.ViewModels;

namespace FCT.Tests;

/// <summary>Útvonalak és külső eszközök.</summary>
public static class Env
{
    /// <summary>A repository gyökere (a tesztfuttató mappájától felfelé keresve).</summary>
    public static string RepoRoot { get; } = FindRoot();

    /// <summary>A virtuális környezet Python értelmezője.</summary>
    public static string Python => Path.Combine(RepoRoot, ".venv", "Scripts", "python.exe");

    /// <summary>A lefordított FCT.exe (a tesztekkel azonos konfigurációban).</summary>
    public static string FctExe => Path.Combine(AppContext.BaseDirectory, "FCT.exe");

    /// <summary>Ideiglenes munkamappa (ékezetes, szóközös névvel – ez is teszt).</summary>
    /// <param name="name">Névrész.</param>
    /// <returns>A létrehozott mappa.</returns>
    public static string TempDir(string name)
    {
        var dir = Path.Combine(Path.GetTempPath(), "fct-desktop-tests", $"{name} ő {Guid.NewGuid():N}");
        Directory.CreateDirectory(dir);
        return dir;
    }

    /// <summary>Kihagyás, ha a valódi worker nem futtatható.</summary>
    public static void RequirePython()
    {
        if (!File.Exists(Python))
        {
            throw new SkipException("a .venv Python értelmező nem található");
        }
    }

    /// <summary>Kihagyás, ha az ffmpeg nem érhető el a PATH-on.</summary>
    public static void RequireFfmpeg()
    {
        var found = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator)
            .Any(p => File.Exists(Path.Combine(p, "ffmpeg.exe")));
        if (!found && Environment.GetEnvironmentVariable("FCT_FFMPEG") is null)
        {
            throw new SkipException("ffmpeg nem érhető el");
        }
    }

    /// <summary>Feldolgozott, szintetikus ügy (tests/desktop_fixture.py).</summary>
    /// <returns>(ügymappa, bizonyíték-azonosító).</returns>
    public static (string CaseDir, string EvidenceId) ProcessedCase()
    {
        RequirePython();
        RequireFfmpeg();
        var caseDir = Path.Combine(TempDir("fixture"), "ügy");
        var output = RunPython([Path.Combine(RepoRoot, "tests", "desktop_fixture.py"), caseDir], out var code);
        if (code == 3)
        {
            throw new SkipException("a fixture előfeltétele hiányzik (ffmpeg / Tesseract / betűk)");
        }
        Assert.Equal(0, code, output);
        var json = JsonNode.Parse(output.Trim().Split('\n').Last())!;
        return (caseDir, (string)json["evidence_id"]!);
    }

    /// <summary>Python futtatása a repository gyökeréből.</summary>
    /// <param name="args">Argumentumok.</param>
    /// <param name="exitCode">Kilépési kód.</param>
    /// <returns>A stdout.</returns>
    public static string RunPython(IEnumerable<string> args, out int exitCode)
    {
        var info = new ProcessStartInfo(Python)
        {
            UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true,
            WorkingDirectory = RepoRoot, StandardOutputEncoding = Encoding.UTF8,
        };
        foreach (var a in args)
        {
            info.ArgumentList.Add(a);
        }
        info.Environment["PYTHONIOENCODING"] = "utf-8";
        var tessdata = Path.Combine(RepoRoot, "models", "tessdata");
        if (Environment.GetEnvironmentVariable("FCT_TESSDATA") is null && Directory.Exists(tessdata))
        {
            info.Environment["FCT_TESSDATA"] = tessdata;
        }
        using var process = Process.Start(info)!;
        var stderr = process.StandardError.ReadToEndAsync();
        var stdout = process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        exitCode = process.ExitCode;
        return stdout + (exitCode != 0 ? stderr.Result : "");
    }

    /// <summary>Valódi worker indítása.</summary>
    /// <param name="caseDir">Megnyitandó ügy.</param>
    /// <returns>A kliens.</returns>
    public static Task<WorkerClient> StartWorker(string? caseDir = null)
    {
        RequirePython();
        return WorkerClient.StartAsync(WorkerLocator.CreateOptions("desktop-teszt", caseDir, RepoRoot));
    }

    private static string FindRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !Directory.Exists(Path.Combine(dir.FullName, "src", "engine", "fct_engine")))
        {
            dir = dir.Parent;
        }
        return dir?.FullName ?? throw new InvalidOperationException("A repository gyökere nem található.");
    }
}

/// <summary>Hamis felületi szolgáltatás: a szöveg a kulcs, a párbeszédek programozhatók.</summary>
public sealed class FakeUi : IUiServices
{
    /// <summary>A Confirm válasza.</summary>
    public bool ConfirmAnswer { get; set; } = true;

    /// <summary>A kötegelt előnézet válasza.</summary>
    public bool BatchAnswer { get; set; } = true;

    /// <summary>Megjelenített hibák.</summary>
    public List<string> Errors { get; } = [];

    /// <summary>Feltett kérdések.</summary>
    public List<string> Confirms { get; } = [];

    /// <summary>A kötegelt előnézet sorai.</summary>
    public List<string> BatchLines { get; } = [];

    /// <summary>A beállított nyelv.</summary>
    public string Language { get; private set; } = "hu";

    /// <inheritdoc />
    public string T(string key, params object[] args) =>
        args.Length == 0 ? $"{Language}:{key}" : $"{Language}:{key}({string.Join(",", args)})";

    /// <inheritdoc />
    public string? PickFolder(string title) => null;

    /// <inheritdoc />
    public string? PickFile(string title, string filter) => null;

    /// <inheritdoc />
    public string? SaveFile(string title, string filter, string defaultName, string? initialDirectory) => null;

    /// <inheritdoc />
    public bool Confirm(string title, string message)
    {
        Confirms.Add(message);
        return ConfirmAnswer;
    }

    /// <inheritdoc />
    public void ShowError(string title, string message) => Errors.Add(message);

    /// <inheritdoc />
    public bool ConfirmBatch(string title, IReadOnlyList<string> lines)
    {
        BatchLines.AddRange(lines);
        return BatchAnswer;
    }

    /// <inheritdoc />
    public void SetLanguage(string language) => Language = language;

    /// <inheritdoc />
    public void SetTheme(string theme)
    {
    }
}

/// <summary>Hamis worker: rögzíti a kéréseket, és programozott válaszokat ad.</summary>
public sealed class FakeWorker : IWorkerClient
{
    /// <summary>A beérkezett kérések (típus, payload).</summary>
    public List<(string Type, JsonObject Payload)> Requests { get; } = [];

    /// <summary>Válaszadó: (típus, payload) → JSON szöveg, vagy kivétel.</summary>
    public Func<string, JsonObject, string> Handler { get; set; } = (_, _) => "{}";

    /// <inheritdoc />
    public event EventHandler<WorkerCrashedException>? Crashed;

    /// <inheritdoc />
    public bool IsAlive { get; set; } = true;

    /// <summary>Összeomlás szimulálása.</summary>
    public void Crash()
    {
        IsAlive = false;
        Crashed?.Invoke(this, new WorkerCrashedException("szimulált összeomlás", 1));
    }

    /// <inheritdoc />
    public Task<JsonElement> RequestAsync(string type, JsonObject payload, CancellationToken cancellationToken = default)
    {
        Requests.Add((type, (JsonObject)payload.DeepClone()));
        var text = Handler(type, payload);
        return Task.FromResult(JsonDocument.Parse(text).RootElement.Clone());
    }

    /// <inheritdoc />
    public Task<JobHandle> StartJobAsync(string command, JsonObject payload, IProgress<JobProgress>? progress)
    {
        Requests.Add(("start:" + command, payload));
        return Task.FromResult(new JobHandle("job", "req", Task.FromResult(JsonDocument.Parse("{\"ok\":true}").RootElement)));
    }

    /// <inheritdoc />
    public Task<bool> CancelAsync(string jobId) => Task.FromResult(true);

    /// <inheritdoc />
    public ValueTask DisposeAsync() => ValueTask.CompletedTask;
}
