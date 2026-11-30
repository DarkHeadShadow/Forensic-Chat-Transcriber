// =============================================================================
// FCT.Core – a Python worker subprocess kezelése és az IPC kérés–válasz réteg.
//
// Cél:        A worker indítása shell nélkül, argumentumlistával (ADR 0001),
//             kérések küldése, válaszok párosítása request_id szerint,
//             háttérfeladatok progress-szel és megszakítással, valamint az
//             összeomlás / lefagyás / verzióütközés felismerése.
// Szálkezelés: A stdout olvasása saját taszkban fut; a válaszok
//             TaskCompletionSource-on érkeznek (RunContinuationsAsynchronously,
//             hogy az olvasószál ne fusson a hívó folytatásában). Az írás
//             zárral védett (egy sor = egy üzenet).
// Diagnosztika: A worker stderr-je gyűrűpufferbe kerül (csak technikai adat,
//             chat szöveg nélkül – a worker így írja).
// =============================================================================

using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace FCT.Core.Ipc;

/// <summary>Egy háttérfeladat haladása.</summary>
/// <param name="Stage">A lépés (<c>frames</c>, <c>layout</c>, <c>ocr</c>, <c>reconstruct</c>).</param>
/// <param name="Done">Elsődleges számláló.</param>
/// <param name="Secondary">Másodlagos számláló.</param>
public sealed record JobProgress(string Stage, int Done, int Secondary);

/// <summary>Egy elindított háttérfeladat.</summary>
/// <param name="JobId">A worker által adott feladat-azonosító.</param>
/// <param name="RequestId">A kérés azonosítója.</param>
/// <param name="Completion">A végeredmény (hiba esetén kivétellel zárul).</param>
public sealed record JobHandle(string JobId, string RequestId, Task<JsonElement> Completion);

/// <summary>A worker kliens absztrakciója (a nézetmodellek ezt használják; tesztben helyettesíthető).</summary>
public interface IWorkerClient : IAsyncDisposable
{
    /// <summary>Akkor jelez, ha a worker kilépett, nem válaszol, vagy protokollhibát adott.</summary>
    event EventHandler<WorkerCrashedException>? Crashed;

    /// <summary>Igaz, amíg a worker él és a kapcsolat használható.</summary>
    bool IsAlive { get; }

    /// <summary>Egyszerű kérés (<c>start</c> parancs vagy review művelet).</summary>
    /// <param name="type">Üzenettípus (pl. <c>start</c>, <c>review_update</c>).</param>
    /// <param name="payload">A kérés tartalma.</param>
    /// <param name="cancellationToken">Megszakítás (a válaszra várást szakítja meg).</param>
    /// <returns>A <c>result</c> üzenet payloadja.</returns>
    Task<JsonElement> RequestAsync(string type, JsonObject payload, CancellationToken cancellationToken = default);

    /// <summary>Háttérfeladat indítása (<c>process</c>, <c>ingest</c>).</summary>
    /// <param name="command">A parancs.</param>
    /// <param name="payload">A paraméterek (a <c>command</c> kulcsot a kliens teszi bele).</param>
    /// <param name="progress">Haladásjelző (a hívó szinkronizációs kontextusában).</param>
    /// <returns>A feladat leírója, amint a worker elfogadta.</returns>
    Task<JobHandle> StartJobAsync(string command, JsonObject payload, IProgress<JobProgress>? progress);

    /// <summary>Futó feladat megszakítása.</summary>
    /// <param name="jobId">A feladat.</param>
    /// <returns>Igaz, ha a worker megtalálta és jelezte a megszakítást.</returns>
    Task<bool> CancelAsync(string jobId);
}

/// <summary>A worker indításához szükséges adatok.</summary>
/// <param name="PythonExe">A Python értelmező.</param>
/// <param name="Arguments">Az argumentumlista (shell nélkül).</param>
/// <param name="WorkingDirectory">Munkakönyvtár.</param>
/// <param name="Environment">További környezeti változók.</param>
/// <param name="HeartbeatTimeout">Ennyi heartbeat nélküli idő után a worker lefagyottnak számít.</param>
public sealed record WorkerOptions(
    string PythonExe,
    IReadOnlyList<string> Arguments,
    string WorkingDirectory,
    IReadOnlyDictionary<string, string> Environment,
    TimeSpan HeartbeatTimeout);

/// <summary>A Python worker subprocess kliense.</summary>
public sealed class WorkerClient : IWorkerClient
{
    private readonly Process _process;
    private readonly ConcurrentDictionary<string, PendingRequest> _pending = new();
    private readonly SemaphoreSlim _writeLock = new(1, 1);
    private readonly Queue<string> _stderrTail = new();
    private readonly TimeSpan _heartbeatTimeout;
    private readonly Timer _watchdog;
    private DateTime _lastSign = DateTime.UtcNow;
    private volatile bool _dead;
    private int _crashReported;

    private WorkerClient(Process process, TimeSpan heartbeatTimeout)
    {
        _process = process;
        _heartbeatTimeout = heartbeatTimeout;
        _watchdog = new Timer(_ => CheckAlive(), null, TimeSpan.FromSeconds(1), TimeSpan.FromSeconds(1));
    }

    /// <inheritdoc />
    public event EventHandler<WorkerCrashedException>? Crashed;

    /// <inheritdoc />
    public bool IsAlive => !_dead && !_process.HasExited;

    /// <summary>A worker stderr kimenetének utolsó sorai (diagnosztika).</summary>
    public string StderrTail
    {
        get
        {
            lock (_stderrTail)
            {
                return string.Join(Environment.NewLine, _stderrTail);
            }
        }
    }

    /// <summary>A worker folyamat azonosítója (tesztekhez és diagnosztikához).</summary>
    public int ProcessId => _process.Id;

    /// <summary>Elindítja a workert, és elvégzi a verzió-kézfogást (<c>hello</c>).</summary>
    /// <param name="options">Indítási adatok.</param>
    /// <returns>A kész kliens.</returns>
    /// <exception cref="WorkerCrashedException">A worker nem indult el vagy azonnal kilépett.</exception>
    public static async Task<WorkerClient> StartAsync(WorkerOptions options)
    {
        var utf8 = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);
        var info = new ProcessStartInfo
        {
            FileName = options.PythonExe,
            UseShellExecute = false, // shell nélkül (ADR 0001)
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardInputEncoding = utf8,
            StandardOutputEncoding = utf8,
            StandardErrorEncoding = utf8,
            WorkingDirectory = options.WorkingDirectory,
        };
        foreach (var argument in options.Arguments)
        {
            info.ArgumentList.Add(argument);
        }
        info.Environment["PYTHONUTF8"] = "1";
        info.Environment["PYTHONIOENCODING"] = "utf-8";
        foreach (var (key, value) in options.Environment)
        {
            info.Environment[key] = value;
        }
        Process process;
        try
        {
            process = Process.Start(info) ?? throw new WorkerCrashedException("A worker nem indult el.", null);
        }
        catch (System.ComponentModel.Win32Exception ex)
        {
            throw new WorkerCrashedException($"A worker nem indítható: {ex.Message}", null);
        }
        process.EnableRaisingEvents = true;
        var client = new WorkerClient(process, options.HeartbeatTimeout);
        process.Exited += (_, _) => client.OnExited();
        _ = Task.Run(client.ReadLoopAsync);
        _ = Task.Run(client.ReadStderrAsync);
        await client.RequestAsync("start", new JsonObject { ["command"] = "hello" })
            .WaitAsync(TimeSpan.FromSeconds(60)).ConfigureAwait(false);
        return client;
    }

    /// <inheritdoc />
    public Task<JsonElement> RequestAsync(string type, JsonObject payload, CancellationToken cancellationToken = default)
    {
        var pending = new PendingRequest(null);
        return SendAsync(type, payload, pending, null, cancellationToken);
    }

    /// <inheritdoc />
    public async Task<JobHandle> StartJobAsync(string command, JsonObject payload, IProgress<JobProgress>? progress)
    {
        payload["command"] = command;
        var pending = new PendingRequest(progress);
        var accepted = SendAsync("start", payload, pending, null, CancellationToken.None);
        await accepted.ConfigureAwait(false);
        return new JobHandle(pending.JobId ?? "", pending.RequestId, pending.Final.Task);
    }

    /// <summary>Tetszőleges, nyers sor küldése (protokollhiba-tesztekhez).</summary>
    /// <param name="line">A JSON sor.</param>
    public async Task SendRawAsync(string line)
    {
        await _writeLock.WaitAsync().ConfigureAwait(false);
        try
        {
            await _process.StandardInput.WriteLineAsync(line).ConfigureAwait(false);
            await _process.StandardInput.FlushAsync().ConfigureAwait(false);
        }
        finally
        {
            _writeLock.Release();
        }
    }

    /// <inheritdoc />
    public async Task<bool> CancelAsync(string jobId)
    {
        var result = await SendAsync("cancel", new JsonObject(), new PendingRequest(null), jobId, CancellationToken.None)
            .ConfigureAwait(false);
        return result.TryGetProperty("cancelled", out var c) && c.GetBoolean();
    }

    private async Task<JsonElement> SendAsync(string type, JsonObject payload, PendingRequest pending,
        string? jobId, CancellationToken cancellationToken)
    {
        if (!IsAlive)
        {
            throw new WorkerCrashedException("A worker nem fut.", SafeExitCode());
        }
        _pending[pending.RequestId] = pending;
        var line = IpcProtocol.Serialize(pending.RequestId, type, payload, jobId);
        await SendRawAsync(line).ConfigureAwait(false);
        using (cancellationToken.Register(() => pending.First.TrySetCanceled(cancellationToken)))
        {
            return await pending.First.Task.ConfigureAwait(false);
        }
    }

    private async Task ReadLoopAsync()
    {
        try
        {
            while (true)
            {
                var line = await _process.StandardOutput.ReadLineAsync().ConfigureAwait(false);
                if (line is null)
                {
                    break; // a worker lezárta a kimenetét (kilépett)
                }
                if (line.Length == 0)
                {
                    continue;
                }
                IpcMessage message;
                try
                {
                    message = IpcProtocol.Parse(line);
                }
                catch (IpcProtocolException ex) when (ex.Fatal)
                {
                    // Verzióütközés: a munkamenet nem folytatható – leállítjuk a workert.
                    ReportCrash(new WorkerCrashedException(ex.Message, null));
                    TryKill();
                    return;
                }
                catch (IpcProtocolException ex)
                {
                    AppendStderr($"[protokoll] {ex.Code}: {ex.Message}");
                    continue;
                }
                _lastSign = DateTime.UtcNow;
                Route(message);
            }
        }
        catch (IOException)
        {
            // A cső megszakadt: a kilépést az Exited esemény jelzi.
        }
        catch (ObjectDisposedException)
        {
            // Leállítás közben.
        }
    }

    private void Route(IpcMessage message)
    {
        if (message.Type == "heartbeat" && message.RequestId.Length == 0)
        {
            return; // spontán életjel – csak az időbélyeget frissítjük
        }
        if (!_pending.TryGetValue(message.RequestId, out var pending))
        {
            return; // ismeretlen vagy már lezárt kérés
        }
        var isFinal = message.Payload.TryGetProperty("final", out var f) && f.ValueKind == JsonValueKind.True;
        switch (message.Type)
        {
            case "progress":
                pending.Progress?.Report(new JobProgress(
                    message.Payload.GetProperty("stage").GetString() ?? "",
                    message.Payload.GetProperty("done").GetInt32(),
                    message.Payload.GetProperty("secondary").GetInt32()));
                break;
            case "result" when isFinal:
                pending.Final.TrySetResult(message.Payload);
                _pending.TryRemove(message.RequestId, out _);
                break;
            case "result" or "heartbeat":
                if (message.JobId is not null && pending.Progress is not null || IsAccepted(message.Payload))
                {
                    pending.JobId = message.JobId;
                    pending.First.TrySetResult(message.Payload);
                    break; // a háttérfeladat végeredménye később jön
                }
                pending.First.TrySetResult(message.Payload);
                _pending.TryRemove(message.RequestId, out _);
                break;
            case "error":
                var error = ToError(message.Payload);
                if (isFinal)
                {
                    pending.Final.TrySetException(error);
                }
                else
                {
                    pending.First.TrySetException(error);
                    pending.Final.TrySetException(error);
                    // A lezáratlan Final taszk hibáját „megfigyeltnek” jelöljük.
                    _ = pending.Final.Task.Exception;
                }
                _pending.TryRemove(message.RequestId, out _);
                break;
        }
    }

    private static bool IsAccepted(JsonElement payload) =>
        payload.TryGetProperty("accepted", out var a) && a.ValueKind == JsonValueKind.True;

    private static IpcErrorException ToError(JsonElement payload)
    {
        var code = payload.TryGetProperty("code", out var c) ? c.GetString() ?? "unknown" : "unknown";
        var message = payload.TryGetProperty("message", out var m) ? m.GetString() ?? "" : "";
        var details = payload.TryGetProperty("details", out var d) ? d.Clone() : default;
        var exit = payload.TryGetProperty("exit_code", out var e) && e.TryGetInt32(out var ec) ? ec : 4;
        return new IpcErrorException(code, message, details, exit);
    }

    private async Task ReadStderrAsync()
    {
        try
        {
            while (await _process.StandardError.ReadLineAsync().ConfigureAwait(false) is { } line)
            {
                AppendStderr(line);
            }
        }
        catch (IOException)
        {
        }
        catch (ObjectDisposedException)
        {
        }
    }

    private void AppendStderr(string line)
    {
        lock (_stderrTail)
        {
            _stderrTail.Enqueue(line);
            while (_stderrTail.Count > 50)
            {
                _stderrTail.Dequeue();
            }
        }
    }

    private void CheckAlive()
    {
        if (_dead)
        {
            return;
        }
        if (_process.HasExited)
        {
            OnExited();
            return;
        }
        if (DateTime.UtcNow - _lastSign > _heartbeatTimeout)
        {
            ReportCrash(new WorkerCrashedException("A worker nem válaszol (elmaradt heartbeat).", null));
            TryKill();
        }
    }

    private void OnExited()
    {
        ReportCrash(new WorkerCrashedException($"A worker kilépett (kód: {SafeExitCode()}).", SafeExitCode()));
    }

    private void ReportCrash(WorkerCrashedException error)
    {
        _dead = true;
        foreach (var (id, pending) in _pending)
        {
            pending.First.TrySetException(error);
            pending.Final.TrySetException(error);
            _ = pending.First.Task.Exception;
            _ = pending.Final.Task.Exception;
            _pending.TryRemove(id, out _);
        }
        if (Interlocked.Exchange(ref _crashReported, 1) == 0 && !_disposing)
        {
            Crashed?.Invoke(this, error);
        }
    }

    private int? SafeExitCode()
    {
        try
        {
            return _process.HasExited ? _process.ExitCode : null;
        }
        catch (InvalidOperationException)
        {
            return null;
        }
    }

    private void TryKill()
    {
        try
        {
            if (!_process.HasExited)
            {
                _process.Kill(entireProcessTree: true);
            }
        }
        catch (InvalidOperationException)
        {
        }
        catch (System.ComponentModel.Win32Exception)
        {
        }
    }

    private volatile bool _disposing;

    /// <summary>Rendezett leállítás: <c>shutdown</c>, várakozás, végső esetben kényszerített leállítás.</summary>
    public async ValueTask DisposeAsync()
    {
        _disposing = true;
        await _watchdog.DisposeAsync().ConfigureAwait(false);
        if (IsAlive)
        {
            try
            {
                await RequestAsync("start", new JsonObject { ["command"] = "shutdown" })
                    .WaitAsync(TimeSpan.FromSeconds(10)).ConfigureAwait(false);
                await _process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(30)).ConfigureAwait(false);
            }
            catch (Exception ex) when (ex is TimeoutException or WorkerCrashedException or IOException or IpcErrorException)
            {
                // A rendezett leállás nem sikerült – kényszerített leállítás.
            }
        }
        TryKill();
        _process.Dispose();
        _writeLock.Dispose();
    }

    /// <summary>Egy függőben lévő kérés állapota.</summary>
    private sealed class PendingRequest(IProgress<JobProgress>? progress)
    {
        public string RequestId { get; } = Guid.NewGuid().ToString();

        public IProgress<JobProgress>? Progress { get; } = progress;

        public string? JobId { get; set; }

        public TaskCompletionSource<JsonElement> First { get; } =
            new(TaskCreationOptions.RunContinuationsAsynchronously);

        public TaskCompletionSource<JsonElement> Final { get; } =
            new(TaskCreationOptions.RunContinuationsAsynchronously);
    }
}
