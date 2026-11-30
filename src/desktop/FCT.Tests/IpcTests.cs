// =============================================================================
// FCT.Tests – IPC: protokoll és valódi worker (plan.md 9. szakasz M7 tesztlista).
//
// Ellenőrzött követelmények:
//   - IPC verzióhiba: mindkét irányban leállás (a worker 3-as kóddal lép ki,
//     ha eltérő verziót kap; a kliens leállítja a workert, ha az küld eltérőt);
//   - worker crash: a függő kérés hibával zárul, a Crashed esemény jelez;
//   - megszakítás: a futó feldolgozás cancel-re „cancelled” hibával áll le;
//   - review revízió: elavult revízió a valódi workeren is elutasítva.
// Előfeltételek: .venv Python; a megszakítási és revíziós teszthez ffmpeg és
// Tesseract (hiányukban SKIP, nem siker).
// =============================================================================

using System.Text.Json.Nodes;
using FCT.Core.Ipc;
using FCT.Core.Models;

namespace FCT.Tests;

/// <summary>IPC protokoll- és workertesztek.</summary>
public static class IpcTests
{
    /// <summary>Boríték: szerializálás és szigorú értelmezés.</summary>
    [Test]
    public static void EnvelopeRoundTripAndValidation()
    {
        var line = IpcProtocol.Serialize("r1", "start", new JsonObject { ["command"] = "hello", ["szöveg"] = "ő" });
        Assert.True(line.Contains("\"ő\""), "az ékezet escape nélkül megy át");
        var parsed = IpcProtocol.Parse(line);
        Assert.Equal("r1", parsed.RequestId);
        Assert.Equal("start", parsed.Type);
        var mismatch = Throws(() => IpcProtocol.Parse(line.Replace("\"schema_version\":1", "\"schema_version\":2")));
        Assert.True(mismatch.Fatal && mismatch.Code == "ipc_schema_mismatch", "verzióhiba = végzetes");
        var extra = Throws(() => IpcProtocol.Parse(line.Replace("{\"schema_version\"", "{\"x\":1,\"schema_version\"")));
        Assert.True(!extra.Fatal && extra.Code == "ipc_invalid_message", "többlet kulcs = hibás üzenet");
        var badType = Throws(() => IpcProtocol.Parse(line.Replace("\"start\"", "\"exec\"")));
        Assert.Equal("ipc_invalid_message", badType.Code);
    }

    /// <summary>A worker eltérő verziójú üzenetet kap: hiba és 3-as kilépés.</summary>
    [Test]
    public static async Task WorkerStopsOnSchemaMismatch()
    {
        var worker = await Env.StartWorker();
        var crashed = new TaskCompletionSource<WorkerCrashedException>();
        worker.Crashed += (_, e) => crashed.TrySetResult(e);
        await worker.SendRawAsync(IpcProtocol.Serialize("x", "start", new JsonObject { ["command"] = "hello" }, schemaVersion: 2));
        var error = await crashed.Task.WaitAsync(TimeSpan.FromSeconds(30));
        Assert.Equal(3, error.ExitCode, error.Message);
        Assert.True(!worker.IsAlive, "a worker leállt");
        await worker.DisposeAsync();
    }

    /// <summary>A worker eltérő verziót küld: a kliens leállítja (nincs „legjobb igyekezet”).</summary>
    [Test]
    public static async Task ClientStopsOnWorkerSchemaMismatch()
    {
        Env.RequirePython();
        // Hamis worker: egy eltérő verziójú üzenetet ír, majd vár.
        const string script = "import sys,time\n" +
                              "sys.stdout.write('{\"schema_version\":2,\"request_id\":\"\",\"job_id\":null,\"type\":\"heartbeat\",\"payload\":{}}\\n')\n" +
                              "sys.stdout.flush()\ntime.sleep(60)\n";
        var options = new WorkerOptions(Env.Python, ["-c", script], Env.RepoRoot, new Dictionary<string, string>(),
            TimeSpan.FromSeconds(30));
        var error = await Assert.ThrowsAsync<WorkerCrashedException>(() => WorkerClient.StartAsync(options));
        Assert.True(error.Message.Contains("protokollverzió", StringComparison.Ordinal), error.Message);
    }

    /// <summary>Worker crash: a függő kérés hibával zárul, a Crashed esemény jelez.</summary>
    [Test]
    public static async Task WorkerCrashIsDetected()
    {
        var worker = await Env.StartWorker();
        var crashed = new TaskCompletionSource<WorkerCrashedException>();
        worker.Crashed += (_, e) => crashed.TrySetResult(e);
        using (var process = System.Diagnostics.Process.GetProcessById(worker.ProcessId))
        {
            process.Kill();
        }
        await crashed.Task.WaitAsync(TimeSpan.FromSeconds(30));
        await Assert.ThrowsAsync<WorkerCrashedException>(() =>
            worker.RequestAsync("start", new JsonObject { ["command"] = "hello" }));
        Assert.True(!worker.IsAlive, "IsAlive hamis");
        await worker.DisposeAsync();
    }

    /// <summary>Megszakítás: ingest és feldolgozás háttérben, cancel az első progress után.</summary>
    [Test]
    public static async Task ProcessingCanBeCancelled()
    {
        Env.RequirePython();
        Env.RequireFfmpeg();
        var dir = Env.TempDir("cancel");
        var videoPath = Path.Combine(dir, "hosszú videó.mp4");
        var output = Env.RunPython([Path.Combine(Env.RepoRoot, "tests", "desktop_fixture.py"), "--video-only", videoPath],
            out var code);
        if (code == 3)
        {
            throw new SkipException("a tesztvideó előfeltétele hiányzik");
        }
        Assert.Equal(0, code, output);
        await using var worker = await Env.StartWorker();
        await worker.RequestAsync("start", new JsonObject { ["command"] = "case_create", ["case_dir"] = Path.Combine(dir, "ügy") });
        var ingest = await worker.StartJobAsync("ingest", new JsonObject { ["path"] = videoPath }, null);
        var evidenceId = (await ingest.Completion).Str("evidence_id")!;

        var firstProgress = new TaskCompletionSource<JobProgress>();
        var job = await worker.StartJobAsync("process", new JsonObject
        {
            ["evidence_id"] = evidenceId, ["profile"] = "signal-android",
        }, new SyncProgress(p => firstProgress.TrySetResult(p)));
        await firstProgress.Task.WaitAsync(TimeSpan.FromSeconds(60));
        Assert.True(await worker.CancelAsync(job.JobId), "a worker megtalálta a feladatot");
        var error = await Assert.ThrowsAsync<IpcErrorException>(() => job.Completion.WaitAsync(TimeSpan.FromSeconds(120)));
        Assert.Equal("cancelled", error.Code);
        Assert.Equal(130, error.ExitCode);
        // A worker a megszakítás után is használható.
        var hello = await worker.RequestAsync("start", new JsonObject { ["command"] = "hello" });
        Assert.Equal(1L, hello.Long("schema_version"));
    }

    /// <summary>Review revízió a valódi workeren: elavult revízió elutasítva, a javítás megmarad.</summary>
    [Test]
    public static async Task StaleRevisionRejectedByWorker()
    {
        var (caseDir, evidenceId) = Env.ProcessedCase();
        await using var worker = await Env.StartWorker(caseDir);
        var list = await worker.RequestAsync("start", new JsonObject { ["command"] = "list_messages", ["evidence_id"] = evidenceId });
        var first = MessageSummary.From(list.Arr("messages").First());
        var update = new JsonObject
        {
            ["message_id"] = first.MessageId, ["field"] = "text", ["value"] = first.Text + " (javítva)",
            ["expected_revision"] = first.Revision, ["reason"] = "teszt",
        };
        await worker.RequestAsync("review_update", update);
        var stale = (JsonObject)update.DeepClone();
        stale["value"] = "felülírná";
        var error = await Assert.ThrowsAsync<IpcErrorException>(() => worker.RequestAsync("review_update", stale));
        Assert.Equal("stale_revision", error.Code);
        var detail = await worker.RequestAsync("start", new JsonObject { ["command"] = "message_detail", ["message_id"] = first.MessageId });
        Assert.Equal(first.Text + " (javítva)", detail.GetProperty("message").Str("text_verified"));
    }

    private static IpcProtocolException Throws(Action action)
    {
        try
        {
            action();
        }
        catch (IpcProtocolException ex)
        {
            return ex;
        }
        throw new AssertException("IpcProtocolException nem keletkezett");
    }

    /// <summary>Szinkron haladásjelző (a Progress&lt;T&gt; szinkronizációs kontextusa nélkül).</summary>
    private sealed class SyncProgress(Action<JobProgress> report) : IProgress<JobProgress>
    {
        public void Report(JobProgress value) => report(value);
    }
}
