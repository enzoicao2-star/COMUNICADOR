using System.IO;
using System.Net.Http;
using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Comunicador.Models;
using Comunicador.Protocol;
using Comunicador.Storage;

namespace Comunicador.Services;

public sealed class SupabaseClient
{
    public static readonly TimeSpan QuotaRetryAfter = TimeSpan.FromMinutes(15);
    private static long _quotaRetryAtTicks;
    public static bool IsQuotaRestricted => DateTime.UtcNow.Ticks < Interlocked.Read(ref _quotaRetryAtTicks);

    private static void ThrowIfQuotaRestricted()
    {
        if (IsQuotaRestricted)
            throw new SupabaseQuotaExceededException();
    }
    public const string ProjectUrl = "https://yofxuiajeyxeacophgdy.supabase.co";
    public const string PublishableKey = "sb_publishable_9vE6ehPLNhoByGInnUAlug_Ndd_fTam";
    private const int LargeDeliveryPayloadThresholdBytes = 512 * 1024;
    private static readonly SocketsHttpHandler SharedHandler = new()
    {
        PooledConnectionLifetime = TimeSpan.FromMinutes(5),
        PooledConnectionIdleTimeout = TimeSpan.FromMinutes(2),
        MaxConnectionsPerServer = 8,
        AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate,
    };
    private static readonly HttpClient SharedHttpClient = new(SharedHandler, disposeHandler: false)
    {
        Timeout = TimeSpan.FromSeconds(15),
    };
    private static readonly HttpClient DeliveryHttpClient = new(SharedHandler, disposeHandler: false)
    {
        Timeout = TimeSpan.FromSeconds(90),
    };
    private static readonly HttpClient LargeDeliveryHttpClient = new(SharedHandler, disposeHandler: false)
    {
        Timeout = TimeSpan.FromMinutes(3),
    };
    private static readonly HttpClient MediaUploadHttpClient = new(SharedHandler, disposeHandler: false)
    {
        Timeout = TimeSpan.FromMinutes(5),
    };
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
    };
    private readonly HttpClient _http = SharedHttpClient;
    private readonly SemaphoreSlim _sessionGate = new(1, 1);
    private CloudSession? _session;

    public async Task<string> GetRealtimeAccessTokenAsync(CancellationToken ct = default) =>
        (await EnsureSessionAsync(ct).ConfigureAwait(false)).AccessToken;

    public async Task<CloudAdminState> RegisterDeviceAsync(
        string deviceId, string machineName, string? panelVersion, string? receiverVersion,
        bool mediaBlocked,
        CancellationToken ct = default, bool useDeliveryTimeout = false)
    {
        var result = await RpcAsync<List<CloudAdminState>>("register_device_status", new
        {
            p_device_id = deviceId,
            p_machine_name = machineName,
            p_panel_version = panelVersion,
            p_receiver_version = receiverVersion,
            p_has_panel = true,
            p_media_blocked = mediaBlocked,
        }, ct, useDeliveryTimeout ? DeliveryHttpClient : null).ConfigureAwait(false);
        return result.FirstOrDefault() ?? new CloudAdminState();
    }

    public async Task<CloudAdminResult> ToggleAdminAsync(string password, CancellationToken ct = default)
    {
        var result = await RpcAsync<List<CloudAdminResult>>("admin_login_toggle", new
        {
            p_password = password,
        }, ct).ConfigureAwait(false);
        return result.FirstOrDefault() ?? new CloudAdminResult { Status = "unavailable" };
    }

    public async Task<CloudAdminResult> RecoverAdminDeviceAsync(
        string deviceId, string password, CancellationToken ct = default)
    {
        var result = await RpcAsync<List<CloudAdminResult>>("recover_admin_device", new
        {
            p_device_id = deviceId,
            p_password = password,
        }, ct).ConfigureAwait(false);
        return result.FirstOrDefault() ?? new CloudAdminResult { Status = "unavailable" };
    }

    public async Task<CloudAdminState> GetAdminStateAsync(CancellationToken ct = default)
    {
        var result = await RpcAsync<List<CloudAdminState>>("get_admin_state", new { }, ct)
            .ConfigureAwait(false);
        return result.FirstOrDefault() ?? new CloudAdminState();
    }

    public async Task<ConfiguracaoGlobalPrograma?> GetGlobalConfigAsync(CancellationToken ct = default)
    {
        var result = await RpcAsync<List<GlobalConfigResult>>("get_global_config", new { }, ct).ConfigureAwait(false);
        return result.FirstOrDefault()?.Config;
    }

    public Task SaveGlobalConfigAsync(ConfiguracaoGlobalPrograma config, CancellationToken ct = default) =>
        RpcAsync<bool>("save_global_config", new { p_config = config }, ct);

    public async Task<IReadOnlyList<AdminAuditEntry>> GetAdminAuditAsync(CancellationToken ct = default)
    {
        using var request = await CreateRequestAsync(HttpMethod.Get,
            "/rest/v1/admin_audit?select=id,created_at,action,actor_name,target_name,summary" +
            "&order=created_at.desc&limit=200", null, ct).ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return await DeserializeAsync<List<AdminAuditEntry>>(response, ct).ConfigureAwait(false) ?? [];
    }

    public async Task<IReadOnlyList<CloudPanelProfile>> GetProfilesAsync(CancellationToken ct = default)
    {
        using var request = await CreateRequestAsync(HttpMethod.Get,
            "/rest/v1/panel_profiles?select=device_id,display_name,badges,updated_at", null, ct)
            .ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return await DeserializeAsync<List<CloudPanelProfile>>(response, ct).ConfigureAwait(false) ?? [];
    }

    public async Task<IReadOnlyList<CloudDevice>> GetDevicesAsync(CancellationToken ct = default)
    {
        using var request = await CreateRequestAsync(HttpMethod.Get,
            "/rest/v1/devices?select=device_id,machine_name,panel_version,receiver_version,has_panel,panel_uninstalled_at,media_blocked,last_seen_at",
            null, ct).ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return await DeserializeAsync<List<CloudDevice>>(response, ct).ConfigureAwait(false) ?? [];
    }

    public async Task<string> ChangeAdminPasswordAsync(string currentPassword, string newPassword,
        CancellationToken ct = default) =>
        await RpcAsync<string>("change_admin_password", new
        {
            p_current_password = currentPassword,
            p_new_password = newPassword,
        }, ct).ConfigureAwait(false);

    public async Task UpsertProfileAsync(
        string deviceId, string displayName, IEnumerable<BadgeUsuario> badges,
        CancellationToken ct = default)
    {
        var body = JsonSerializer.Serialize(new
        {
            device_id = deviceId,
            display_name = displayName,
            badges = badges.Where(b => b.Id != "__individual_permissions")
                .Take(ProtocolConstants.MaxBadgesPerComputer).Select(b => b.Clone())
                .Concat(badges.Where(b => b.Id == "__individual_permissions").Take(1)
                    .Select(b => b.Clone())).ToList(),
        }, JsonOptions);
        using var request = await CreateRequestAsync(HttpMethod.Post,
            "/rest/v1/panel_profiles?on_conflict=device_id", body, ct).ConfigureAwait(false);
        request.Headers.TryAddWithoutValidation("Prefer", "resolution=merge-duplicates,return=minimal");
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
    }

    public async Task<string> QueueDeliveryAsync(
        string senderDeviceId, string targetDeviceId, DateTimeOffset deliverAt,
        object payload, CancellationToken ct = default)
    {
        var deliveryId = Guid.NewGuid().ToString("D");
        var body = JsonSerializer.Serialize(new
        {
            id = deliveryId,
            sender_device_id = senderDeviceId,
            target_device_id = targetDeviceId,
            deliver_at = deliverAt.ToUniversalTime(),
            payload,
        }, JsonOptions);
        var client = body.Length >= LargeDeliveryPayloadThresholdBytes
            ? LargeDeliveryHttpClient
            : DeliveryHttpClient;
        using var request = await CreateRequestAsync(HttpMethod.Post, "/rest/v1/deliveries", body, ct, client)
            .ConfigureAwait(false);
        request.Headers.TryAddWithoutValidation("Prefer", "return=minimal");
        using var response = await client.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return deliveryId;
    }

    public async Task<IReadOnlyList<CloudDeliveryState>> GetDeliveryStatesAsync(
        IReadOnlyList<string> ids, CancellationToken ct = default)
    {
        var validIds = ids.Where(id => Guid.TryParse(id, out _)).Take(50).ToArray();
        if (validIds.Length == 0) return [];
        var filter = string.Join(',', validIds.Select(Guid.Parse).Select(id => id.ToString("D")));
        using var request = await CreateRequestAsync(HttpMethod.Get,
            $"/rest/v1/deliveries?select=id,status,delivered_at,responded_at&id=in.({filter})", null, ct)
            .ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return await DeserializeAsync<List<CloudDeliveryState>>(response, ct).ConfigureAwait(false) ?? [];
    }

    public async Task<string> UploadDeliveryMediaAsync(
        string targetDeviceId, byte[] data, string mimeType, CancellationToken ct = default)
    {
        if (!Guid.TryParse(targetDeviceId, out var target))
            throw new ArgumentException("Identificador do computador inválido.", nameof(targetDeviceId));
        var path = $"{target:D}/{Guid.NewGuid():N}";
        using var request = await CreateRequestAsync(HttpMethod.Post,
            $"/storage/v1/object/delivery-media/{path}", null, ct, MediaUploadHttpClient)
            .ConfigureAwait(false);
        request.Content = new ByteArrayContent(data);
        request.Content.Headers.ContentType = new System.Net.Http.Headers.MediaTypeHeaderValue(mimeType);
        using var response = await MediaUploadHttpClient.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return path;
    }

    public async Task<IReadOnlyList<CloudDelivery>> GetResponsesAsync(
        string senderDeviceId, CancellationToken ct = default)
    {
        var id = Uri.EscapeDataString(senderDeviceId);
        using var request = await CreateRequestAsync(HttpMethod.Get,
            $"/rest/v1/deliveries?select=id,target_device_id,payload,response_text,responded_at,status" +
            $"&sender_device_id=eq.{id}&status=eq.responded&sender_notified_at=is.null&order=responded_at.asc&limit=50", null, ct)
            .ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return await DeserializeAsync<List<CloudDelivery>>(response, ct).ConfigureAwait(false) ?? [];
    }

    public async Task<IReadOnlyList<CloudDelivery>> ClaimDueDeliveriesAsync(CancellationToken ct = default)
    {
        var result = await RpcAsync<List<CloudDelivery>>("claim_due_deliveries", new { }, ct)
            .ConfigureAwait(false);
        return result;
    }

    public async Task RespondToDeliveryAsync(
        string deliveryId, string responseText, CancellationToken ct = default)
    {
        var body = JsonSerializer.Serialize(new
        {
            p_delivery_id = deliveryId,
            p_response = responseText,
        }, JsonOptions);
        using var request = await CreateRequestAsync(HttpMethod.Post,
            "/rest/v1/rpc/respond_to_delivery", body, ct).ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
    }

    public async Task ClearWallpaperPreviewPayloadAsync(string deliveryId, CancellationToken ct = default)
    {
        var id = Uri.EscapeDataString(deliveryId);
        using var request = await CreateRequestAsync(HttpMethod.Patch,
            $"/rest/v1/deliveries?id=eq.{id}",
            "{\"payload\":{\"kind\":\"wallpaper_preview_result\"}}", ct).ConfigureAwait(false);
        request.Headers.TryAddWithoutValidation("Prefer", "return=minimal");
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
    }

    public async Task ClearActiveMediaSnapshotPayloadAsync(string deliveryId, CancellationToken ct = default)
    {
        var id = Uri.EscapeDataString(deliveryId);
        using var request = await CreateRequestAsync(HttpMethod.Patch,
            $"/rest/v1/deliveries?id=eq.{id}",
            "{\"payload\":{\"kind\":\"active_media_snapshot_result\"}}", ct).ConfigureAwait(false);
        request.Headers.TryAddWithoutValidation("Prefer", "return=minimal");
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
    }

    public async Task AcknowledgeResponseAsync(string deliveryId, CancellationToken ct = default)
    {
        var body = JsonSerializer.Serialize(new { p_delivery_id = deliveryId }, JsonOptions);
        using var request = await CreateRequestAsync(HttpMethod.Post,
            "/rest/v1/rpc/acknowledge_response", body, ct).ConfigureAwait(false);
        using var response = await _http.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
    }

    private async Task<T> RpcAsync<T>(string function, object payload, CancellationToken ct,
        HttpClient? client = null)
    {
        client ??= _http;
        var body = JsonSerializer.Serialize(payload, JsonOptions);
        using var request = await CreateRequestAsync(HttpMethod.Post, $"/rest/v1/rpc/{function}", body, ct, client)
            .ConfigureAwait(false);
        using var response = await client.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        return (await DeserializeAsync<T>(response, ct).ConfigureAwait(false))!;
    }

    private async Task<HttpRequestMessage> CreateRequestAsync(
        HttpMethod method, string path, string? body, CancellationToken ct, HttpClient? client = null)
    {
        ThrowIfQuotaRestricted();
        var session = await EnsureSessionAsync(ct, client).ConfigureAwait(false);
        ThrowIfQuotaRestricted();
        var request = new HttpRequestMessage(method, ProjectUrl + path);
        request.Headers.TryAddWithoutValidation("apikey", PublishableKey);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", session.AccessToken);
        if (body is not null) request.Content = new StringContent(body, Encoding.UTF8, "application/json");
        return request;
    }

    private async Task<CloudSession> EnsureSessionAsync(CancellationToken ct, HttpClient? client = null)
    {
        ThrowIfQuotaRestricted();
        client ??= _http;
        await _sessionGate.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            _session ??= LoadSession();
            if (_session is not null && _session.ExpiresAt > DateTimeOffset.UtcNow.AddMinutes(1).ToUnixTimeSeconds())
                return _session;

            // O Receptor compartilha a mesma identidade e pode ter renovado a sessão.
            var savedSession = LoadSession();
            if (savedSession is not null && (_session is null
                || savedSession.ExpiresAt > _session.ExpiresAt
                || savedSession.ExpiresAt == _session.ExpiresAt
                    && savedSession.RefreshToken != _session.RefreshToken))
            {
                _session = savedSession;
                if (_session.ExpiresAt > DateTimeOffset.UtcNow.AddMinutes(1).ToUnixTimeSeconds())
                    return _session;
            }

            if (_session is not null && !string.IsNullOrWhiteSpace(_session.RefreshToken))
            {
                try
                {
                    _session = await RequestSessionAsync(
                        $"/auth/v1/token?grant_type=refresh_token",
                        JsonSerializer.Serialize(new { refresh_token = _session.RefreshToken }), ct, client).ConfigureAwait(false);
                    SaveSession(_session);
                    return _session;
                }
                catch (HttpRequestException ex) when (ex.StatusCode is HttpStatusCode.BadRequest
                    or HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden)
                {
                    savedSession = LoadSession();
                    if (savedSession is not null
                        && savedSession.RefreshToken != _session.RefreshToken
                        && savedSession.ExpiresAt > DateTimeOffset.UtcNow.AddMinutes(1).ToUnixTimeSeconds())
                    {
                        _session = savedSession;
                        return _session;
                    }
                    _session = null;
                }
            }

            _session = await RequestSessionAsync("/auth/v1/signup", "{}", ct, client).ConfigureAwait(false);
            SaveSession(_session);
            return _session;
        }
        finally { _sessionGate.Release(); }
    }

    private async Task<CloudSession> RequestSessionAsync(string path, string body, CancellationToken ct,
        HttpClient? client = null)
    {
        ThrowIfQuotaRestricted();
        client ??= _http;
        using var request = new HttpRequestMessage(HttpMethod.Post, ProjectUrl + path);
        request.Headers.TryAddWithoutValidation("apikey", PublishableKey);
        request.Content = new StringContent(body, Encoding.UTF8, "application/json");
        using var response = await client.SendAsync(request, ct).ConfigureAwait(false);
        await EnsureSuccessAsync(response, ct).ConfigureAwait(false);
        var session = await DeserializeAsync<CloudSession>(response, ct).ConfigureAwait(false)
            ?? throw new HttpRequestException("O Supabase não retornou uma sessão.");
        session.ExpiresAt = DateTimeOffset.UtcNow.ToUnixTimeSeconds() + Math.Max(60, session.ExpiresIn);
        return session;
    }

    private static CloudSession? LoadSession()
    {
        try
        {
            var json = AtomicFileStore.ReadAllTextWithRecovery(AppPaths.CloudSessionFile);
            return json is null ? null : JsonSerializer.Deserialize<CloudSession>(json, JsonOptions);
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException) { return null; }
    }

    private static void SaveSession(CloudSession session)
    {
        try
        {
            AppPaths.EnsureCreated();
            AtomicFileStore.WriteAllTextWithRecovery(AppPaths.CloudSessionFile,
                JsonSerializer.Serialize(session, JsonOptions));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // A sessão já está em memória; a persistência local não pode impedir a requisição.
            Logger.Warning($"A sessão da nuvem não pôde ser salva localmente: {ex.Message}", "armazenamento");
        }
    }

    private static async Task<T?> DeserializeAsync<T>(HttpResponseMessage response, CancellationToken ct)
    {
        await using var stream = await response.Content.ReadAsStreamAsync(ct).ConfigureAwait(false);
        return await JsonSerializer.DeserializeAsync<T>(stream, JsonOptions, ct).ConfigureAwait(false);
    }

    private static async Task EnsureSuccessAsync(HttpResponseMessage response, CancellationToken ct)
    {
        if (response.IsSuccessStatusCode) return;
        var detail = await response.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
        if (detail.Length > 500) detail = detail[..500];
        if (response.StatusCode == HttpStatusCode.PaymentRequired
            && detail.Contains("exceed_egress_quota", StringComparison.OrdinalIgnoreCase))
        {
            Interlocked.Exchange(ref _quotaRetryAtTicks, DateTime.UtcNow.Add(QuotaRetryAfter).Ticks);
            throw new SupabaseQuotaExceededException();
        }
        throw new HttpRequestException($"Supabase respondeu {(int)response.StatusCode}: {detail}",
            null, response.StatusCode);
    }
}

public sealed class SupabaseQuotaExceededException() : HttpRequestException(
    "O Supabase suspendeu este projeto por limite de tráfego. A sincronização será tentada novamente em 15 minutos.",
    null, HttpStatusCode.PaymentRequired);

public sealed class CloudSession
{
    [JsonPropertyName("access_token")] public string AccessToken { get; set; } = string.Empty;
    [JsonPropertyName("refresh_token")] public string RefreshToken { get; set; } = string.Empty;
    [JsonPropertyName("expires_in")] public long ExpiresIn { get; set; }
    [JsonPropertyName("expires_at")] public long ExpiresAt { get; set; }
}
public class CloudAdminState
{
    public bool IsAdmin { get; set; }
    public string? AdminDeviceId { get; set; }
}
public sealed class CloudAdminResult : CloudAdminState
{
    public string Status { get; set; } = string.Empty;
}
public sealed class CloudPanelProfile
{
    public string DeviceId { get; set; } = string.Empty;
    public string DisplayName { get; set; } = string.Empty;
    public List<BadgeUsuario> Badges { get; set; } = [];
    public DateTime UpdatedAt { get; set; }
}
public sealed class CloudDevice
{
    public string DeviceId { get; set; } = string.Empty;
    public string MachineName { get; set; } = string.Empty;
    public string? PanelVersion { get; set; }
    public string? ReceiverVersion { get; set; }
    public bool HasPanel { get; set; }
    public DateTimeOffset? PanelUninstalledAt { get; set; }
    public bool MediaBlocked { get; set; }
    public DateTimeOffset LastSeenAt { get; set; }
}
public sealed class GlobalConfigResult
{
    public ConfiguracaoGlobalPrograma Config { get; set; } = new();
}
public sealed class CloudDelivery
{
    public string Id { get; set; } = string.Empty;
    public string SenderDeviceId { get; set; } = string.Empty;
    public string TargetDeviceId { get; set; } = string.Empty;
    public JsonElement Payload { get; set; }
    public string? ResponseText { get; set; }
    public DateTimeOffset? RespondedAt { get; set; }
    public string Status { get; set; } = string.Empty;
}

public sealed class CloudDeliveryState
{
    public string Id { get; set; } = string.Empty;
    public string Status { get; set; } = string.Empty;
    public DateTimeOffset? DeliveredAt { get; set; }
    public DateTimeOffset? RespondedAt { get; set; }
}
