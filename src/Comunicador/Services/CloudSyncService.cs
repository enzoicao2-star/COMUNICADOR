using System.IO;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;
using System.Collections.Concurrent;
using Comunicador.Models;
using Comunicador.Protocol;
using Comunicador.Storage;

namespace Comunicador.Services;

public sealed class CloudSyncService : IDisposable
{
    private readonly SupabaseClient _client;
    private readonly AppSettings _settings;
    private readonly PerfilComputadorRepository _profiles;
    private readonly CancellationTokenSource _cts = new();
    private readonly SemaphoreSlim _deviceRegistrationGate = new(1, 1);
    private readonly SemaphoreSlim _profileWriteGate = new(1, 1);
    private readonly SemaphoreSlim _deliveryWake = new(0, 1);
    private readonly HashSet<string> _responsesSeen = new(StringComparer.OrdinalIgnoreCase);
    private readonly ConcurrentDictionary<string, (string DeviceId, int MonitorIndex, DateTimeOffset SentAt)> _wallpaperRequests = new();
    private readonly ConcurrentDictionary<string, (string DeviceId, DateTimeOffset SentAt)> _activeMediaRequests = new();
    private readonly ConcurrentDictionary<string, DateTimeOffset> _trackedDeliveries = new(StringComparer.OrdinalIgnoreCase);
    private DateTimeOffset _lastDeliveryStatePoll = DateTimeOffset.MinValue;
    private Task? _loop;
    private Task? _deliveryLoop;
    private Task? _realtimeLoop;
    private CloudAdminState? _lastDeviceRegistration;
    private DateTimeOffset _lastDeviceRegistrationAt = DateTimeOffset.MinValue;
    private CloudPanelProfile? _lastCloudOwnProfile;
    private string? _lastGlobalConfigJson;

    public event Action? StateChanged;
    public event Action<CloudDelivery>? ResponseReceived;
    public event Action<CloudDelivery>? DeliveryReceived;
    public event Action<CloudDeliveryState>? DeliveryStateReceived;
    public event Action<string, int, byte[]>? WallpaperPreviewReceived;
    public event Action<string, JsonElement>? ActiveMediaSnapshotReceived;
    public event Action<IReadOnlyList<CloudDevice>>? DevicesReceived;
    public event Action<ConfiguracaoGlobalPrograma>? GlobalConfigReceived;
    public bool IsAdmin { get; private set; }
    public bool IsDelegatedAdmin { get; private set; }
    public string? AdminDeviceId { get; private set; }
    public string Status { get; private set; } = "Conectando ao Supabase…";
    public ConfiguracaoGlobalPrograma? GlobalConfig { get; private set; }
    public long GlobalConfigRevision { get; private set; }

    public async Task SaveGlobalConfigAsync(ConfiguracaoGlobalPrograma config, CancellationToken ct = default)
    {
        if (!IsAdmin && !HasPermission("customize_panel") && !HasPermission("manage_shared_content"))
            throw new UnauthorizedAccessException("Este painel não tem permissão para alterar as configurações compartilhadas.");
        await _client.SaveGlobalConfigAsync(config, ct).ConfigureAwait(false);
        ApplyGlobalConfig(config);
    }

    public Task<IReadOnlyList<AdminAuditEntry>> GetAdminAuditAsync(CancellationToken ct = default)
    {
        if (!IsAdmin) throw new UnauthorizedAccessException("Somente o OWNER pode ver a auditoria administrativa.");
        return _client.GetAdminAuditAsync(ct);
    }

    public async Task<string> ResolveRegisteredDeviceIdAsync(
        string deviceId, string machineName, CancellationToken ct = default)
    {
        var devices = await _client.GetDevicesAsync(ct).ConfigureAwait(false);
        var exact = devices.FirstOrDefault(device =>
            string.Equals(device.DeviceId, deviceId, StringComparison.OrdinalIgnoreCase));
        if (exact is not null) return exact.DeviceId;

        var matches = devices.Where(device =>
                string.Equals(device.MachineName?.Trim(), machineName?.Trim(),
                    StringComparison.OrdinalIgnoreCase))
            .Take(2)
            .ToArray();
        return matches.Length switch
        {
            1 => matches[0].DeviceId,
            0 => throw new InvalidOperationException(
                "Este computador ainda não está registrado na nuvem. Quando o receptor voltar a ficar online, ele poderá se registrar e receber novas solicitações."),
            _ => throw new InvalidOperationException(
                "Há mais de um computador com esse nome na nuvem; não foi possível identificar o destino com segurança."),
        };
    }

    public Task<string> ChangeAdminPasswordAsync(string currentPassword, string newPassword,
        CancellationToken ct = default)
    {
        if (!IsAdmin) throw new UnauthorizedAccessException("Somente o OWNER pode trocar a senha administrativa.");
        return _client.ChangeAdminPasswordAsync(currentPassword, newPassword, ct);
    }

    public CloudSyncService(SupabaseClient client, AppSettings settings, PerfilComputadorRepository profiles)
    {
        _client = client;
        _settings = settings;
        _profiles = profiles;
#if TEST_BUILD
        _loop = Task.CompletedTask;
        IsAdmin = true;
        AdminDeviceId = settings.PainelId;
        settings.EstePainelEhOwner = true;
#endif
    }

#if TEST_BUILD
    public void Start() { }
#else
    public void Start()
    {
        _loop ??= Task.Run(() => RunAsync(_cts.Token));
        _deliveryLoop ??= Task.Run(() => RunDeliveryActivityAsync(_cts.Token));
        _realtimeLoop ??= Task.Run(() => RunRealtimeSignalsAsync(_cts.Token));
    }
#endif

    public async Task<CloudAdminResult> ToggleAdminAsync(string password, CancellationToken ct = default)
    {
        try
        {
            await RegisterCurrentDeviceAsync(ct).ConfigureAwait(false);
        }
        catch (HttpRequestException ex) when (ex.Message.Contains("device id already registered", StringComparison.OrdinalIgnoreCase))
        {
            var recovery = await _client.RecoverAdminDeviceAsync(_settings.PainelId, password, ct).ConfigureAwait(false);
            if (recovery.Status != "recovered") return recovery;

            _lastDeviceRegistration = null;
            var recoveredState = await RegisterCurrentDeviceAsync(ct).ConfigureAwait(false);
            SetAdmin(recoveredState.IsAdmin, recoveredState.AdminDeviceId);
            recovery.IsAdmin = recoveredState.IsAdmin;
            recovery.AdminDeviceId = recoveredState.AdminDeviceId;
            Status = "Acesso administrativo recuperado neste computador.";
            StateChanged?.Invoke();
            return recovery;
        }
        var result = await _client.ToggleAdminAsync(password, ct).ConfigureAwait(false);
        SetAdmin(result.IsAdmin, result.AdminDeviceId);
        Status = result.Status switch
        {
            "created" => "Senha criada. Este computador agora é o admin supremo.",
            "transferred" => "Acesso administrativo transferido para este computador.",
            "disabled" => "Este computador deixou de ser administrador.",
            "invalid_password" => "Senha de administrador incorreta.",
            "password_too_short" => "A senha precisa ter pelo menos 8 caracteres.",
            "device_not_admin" => "A senha só recupera o painel que já é o administrador.",
            "session_has_another_device" => "Esta sessão já está vinculada a outro computador.",
            _ => "Não foi possível alterar o administrador.",
        };
        StateChanged?.Invoke();
        return result;
    }

    public async Task SaveProfileAsync(Computador computer, CancellationToken ct = default)
    {
        var badges = computer.Badges.Select(b => b.Clone()).ToList();
        if (computer.PermissoesIndividuais.Count > 0)
            badges.Add(new BadgeUsuario
            {
                Id = "__individual_permissions",
                PermissoesIndividuais = computer.PermissoesIndividuais.ToList(),
            });
        await SaveProfileAsync(computer.Id, computer.NomeExibicao, badges, ct).ConfigureAwait(false);
    }

    public async Task SaveProfileAsync(
        string deviceId, string displayName, IEnumerable<BadgeUsuario> badges,
        CancellationToken ct = default)
    {
        // panel_profiles.device_id references devices.device_id. Register the
        // local panel first, including when the user saves before the sync loop's
        // first request has completed.
        await RegisterCurrentDeviceAsync(ct).ConfigureAwait(false);
        if (!CanEdit(deviceId)) throw new UnauthorizedAccessException("Somente o próprio painel ou o admin pode alterar este perfil.");
        var normalized = NormalizeBadges(deviceId, badges);
        var revisao = _profiles.Obter(deviceId)?.RevisaoLocalPendente;
        await UploadProfileAsync(deviceId, displayName, normalized, revisao, ct).ConfigureAwait(false);
        await SynchronizeOnceAsync(ct).ConfigureAwait(false);
    }

    private List<BadgeUsuario> NormalizeBadges(string deviceId, IEnumerable<BadgeUsuario> badges)
    {
        var normalized = badges.Where(b => b.Id != "owner").Select(b => b.Clone()).ToList();
        if (string.Equals(deviceId, AdminDeviceId, StringComparison.OrdinalIgnoreCase))
        {
            var owner = badges.FirstOrDefault(b => b.Id == "owner")?.Clone() ?? new BadgeUsuario
            {
                Id = "owner", Texto = "OWNER", Cor = "#F2B84B", Estilo = "Holográfica",
                Icone = "Coroa", Brilho = true, EfeitoMouse = true,
            };
            normalized.Insert(0, owner);
        }
        return normalized;
    }

    private async Task<bool> UploadProfileAsync(string deviceId, string displayName,
        IEnumerable<BadgeUsuario> badges, string? revisao, CancellationToken ct)
    {
        await _profileWriteGate.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            // Uma edição mais nova pode ter sido feita enquanto a requisição
            // anterior aguardava. Nunca publique a versão antiga por último.
            if (revisao is not null && _profiles.Obter(deviceId)?.RevisaoLocalPendente != revisao)
                return false;
            await _client.UpsertProfileAsync(deviceId, displayName, badges, ct).ConfigureAwait(false);
            _profiles.ConfirmarSincronizacao(deviceId, revisao);
            return true;
        }
        finally
        {
            _profileWriteGate.Release();
        }
    }

    public bool CanEdit(string deviceId)
    {
        if (IsAdmin || string.Equals(deviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase)) return true;
        if (!(HasPermission("manage_profiles") || HasPermission("manage_badges"))
            || string.Equals(deviceId, AdminDeviceId, StringComparison.OrdinalIgnoreCase)) return false;
        var target = _profiles.Obter(deviceId);
        return target is null || target.Badges.All(b => b.Id != "admin");
    }

    public bool HasPermission(string permission) => IsAdmin || HasPermissionForDevice(_settings.PainelId, permission);

    private void EnsureTargetIsNotOwner(string targetDeviceId)
    {
        if (!string.IsNullOrWhiteSpace(AdminDeviceId)
            && string.Equals(targetDeviceId, AdminDeviceId, StringComparison.OrdinalIgnoreCase))
        {
            throw new UnauthorizedAccessException("O OWNER está protegido e não pode receber envios.");
        }
    }

    public async Task<bool> IsCurrentAdminDeviceAsync(string senderDeviceId, CancellationToken ct = default)
    {
        try
        {
            var state = await _client.GetAdminStateAsync(ct).ConfigureAwait(false);
            return !string.IsNullOrWhiteSpace(state.AdminDeviceId)
                && string.Equals(state.AdminDeviceId, senderDeviceId, StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or JsonException)
        {
            Logger.Warning($"Mídia remota recusada: falha ao validar OWNER: {ex.Message}");
            return false;
        }
    }

    public bool HasPermissionForDevice(string deviceId, string permission)
    {
        if (string.Equals(deviceId, AdminDeviceId, StringComparison.OrdinalIgnoreCase)) return true;
        var profile = _profiles.Obter(deviceId);
        if (profile?.Badges.FirstOrDefault(b => b.Id == "__individual_permissions")?
                .PermissoesIndividuais.Contains(permission, StringComparer.Ordinal) == true) return true;
        if (permission is "customize_panel" or "manage_shared_content"
            && profile?.Badges.Any(b => b.Id == "admin") == true) return true;
        if (permission is "manage_profiles" or "remote_command"
            && profile?.Badges.Any(b => b.Id == "admin") == true) return true;
        if (GlobalConfig?.ModelosBadge is not { } roles || profile is null) return false;
        return profile.Badges.Any(b => b.RoleId is not null
            && roles.Any(role => role.Id == b.RoleId && role.Permissoes.Contains(permission)));
    }

    public Task QueueReminderAsync(
        string targetDeviceId, DateTime deliverAt, string title, string message,
        bool allowReply, CancellationToken ct = default) => QueueReminderCoreAsync(
            targetDeviceId, deliverAt, title, message, allowReply, ct);

    private async Task QueueReminderCoreAsync(
        string targetDeviceId, DateTime deliverAt, string title, string message,
        bool allowReply, CancellationToken ct)
    {
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId,
            new DateTimeOffset(deliverAt.ToUniversalTime()), new
            {
                kind = "reminder",
                sender = _settings.NomePainel,
                title,
                message,
                allow_reply = allowReply,
                display_mode = ProtocolConstants.DisplayMode.Toast,
            }, ct).ConfigureAwait(false);
    }

    public async Task<string> QueueNotificationAsync(
        string targetDeviceId, EnvioPendente notification, string? receiverVersion = null,
        CancellationToken ct = default)
    {
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        static bool NeedsStorage(string mime, string data, string? cacheId) =>
            cacheId is null && (mime == "image/gif" || data.Length > 64 * 1024 * 4 / 3);
        var usesStorage = notification.Imagem is { } image
                && NeedsStorage(image.MimeType, image.DataBase64, image.MediaCacheId)
            || notification.ImagensPorMonitor.Any(item => NeedsStorage(
                item.Image.MimeType, item.Image.DataBase64, item.Image.MediaCacheId))
            || notification.Video is { } video
                && NeedsStorage(video.MimeType, video.DataBase64, video.MediaCacheId)
            || notification.VideosPorMonitor.Any(item => NeedsStorage(
                item.Video.MimeType, item.Video.DataBase64, item.Video.MediaCacheId))
            || notification.Audio is { } audio
                && NeedsStorage(audio.MimeType, audio.DataBase64, audio.MediaCacheId);
        if (usesStorage && (!Version.TryParse(receiverVersion, out var installed)
            || installed < new Version(2, 5, 34)))
            throw new IOException("Este computador precisa atualizar o Receptor para a versão 2.5.34 antes de receber mídias grandes pela nuvem.");
        notification = await PrepareCloudMediaAsync(targetDeviceId, notification, ct).ConfigureAwait(false);
        var deliveryId = await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new
            {
                kind = "notification",
                sender = _settings.NomePainel,
                title = notification.Titulo,
                message = notification.Mensagem,
                allow_reply = notification.PermitirResposta,
                confirmation_required = notification.ConfirmacaoObrigatoria,
                buttons = notification.Botoes,
                display_mode = notification.ModoExibicao,
                image = notification.Imagem,
                screen_images = notification.ImagensPorMonitor,
                image_duration_seconds = notification.DuracaoSegundos,
                allow_manual_close = notification.PermitirFecharManualmente,
                appearance = notification.Aparencia,
                video = notification.Video,
                screen_videos = notification.VideosPorMonitor,
                video_loop = notification.RepetirVideo,
                audio = notification.Audio,
                audio_loop = notification.RepetirAudio,
            }, ct).ConfigureAwait(false);
        return deliveryId;
    }

    public void TrackDelivery(string deliveryId, DateTimeOffset? createdAt = null)
    {
        if (Guid.TryParse(deliveryId, out var id))
            _trackedDeliveries.TryAdd(id.ToString("D"), createdAt ?? DateTimeOffset.UtcNow);
    }

    private async Task<EnvioPendente> PrepareCloudMediaAsync(
        string targetDeviceId, EnvioPendente original, CancellationToken ct)
    {
        const int inlineLimit = 64 * 1024;

        async Task<(string Data, string? Path, string? Digest)> StoreAsync(
            string dataBase64, byte[]? rawData, string mimeType)
        {
            var bytes = rawData ?? Convert.FromBase64String(dataBase64);
            if (bytes.Length <= inlineLimit && mimeType != "image/gif")
                return (dataBase64, null, null);
            var digest = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            var path = await _client.UploadDeliveryMediaAsync(targetDeviceId, bytes, mimeType, ct)
                .ConfigureAwait(false);
            return (string.Empty, path, digest);
        }

        async Task<ConteudoImagem?> ImageAsync(ConteudoImagem? content)
        {
            if (content is null || content.MediaCacheId is not null) return content;
            var stored = await StoreAsync(content.DataBase64, content.RawData, content.MimeType)
                .ConfigureAwait(false);
            return new ConteudoImagem { Name = content.Name, MimeType = content.MimeType,
                DataBase64 = stored.Data, MediaStoragePath = stored.Path,
                MediaStorageSha256 = stored.Digest };
        }

        async Task<ConteudoVideo?> VideoAsync(ConteudoVideo? content)
        {
            if (content is null || content.MediaCacheId is not null) return content;
            var stored = await StoreAsync(content.DataBase64, content.RawData, content.MimeType)
                .ConfigureAwait(false);
            return new ConteudoVideo { Name = content.Name, MimeType = content.MimeType,
                DataBase64 = stored.Data, MediaStoragePath = stored.Path,
                MediaStorageSha256 = stored.Digest };
        }

        async Task<ConteudoAudio?> AudioAsync(ConteudoAudio? content)
        {
            if (content is null || content.MediaCacheId is not null) return content;
            var stored = await StoreAsync(content.DataBase64, content.RawData, content.MimeType)
                .ConfigureAwait(false);
            return new ConteudoAudio { Name = content.Name, MimeType = content.MimeType,
                DataBase64 = stored.Data, MediaStoragePath = stored.Path,
                MediaStorageSha256 = stored.Digest };
        }

        var images = new List<ImagemMonitor>(original.ImagensPorMonitor.Count);
        foreach (var item in original.ImagensPorMonitor)
            images.Add(new ImagemMonitor { PersistentId = item.PersistentId,
                MonitorIndex = item.MonitorIndex, WidthPercent = item.WidthPercent,
                XPercent = item.XPercent, YPercent = item.YPercent,
                KeepUntilRemoved = item.KeepUntilRemoved,
                RestoreAfterRestart = item.RestoreAfterRestart,
                Image = (await ImageAsync(item.Image).ConfigureAwait(false))! });
        var videos = new List<VideoMonitor>(original.VideosPorMonitor.Count);
        foreach (var item in original.VideosPorMonitor)
            videos.Add(new VideoMonitor { MonitorIndex = item.MonitorIndex,
                WidthPercent = item.WidthPercent,
                Video = (await VideoAsync(item.Video).ConfigureAwait(false))! });
        return new EnvioPendente
        {
            Titulo = original.Titulo, Mensagem = original.Mensagem,
            PermitirResposta = original.PermitirResposta,
            ConfirmacaoObrigatoria = original.ConfirmacaoObrigatoria,
            Botoes = original.Botoes, ModoExibicao = original.ModoExibicao,
            Imagem = await ImageAsync(original.Imagem).ConfigureAwait(false),
            ImagensPorMonitor = images,
            Video = await VideoAsync(original.Video).ConfigureAwait(false),
            VideosPorMonitor = videos,
            Audio = await AudioAsync(original.Audio).ConfigureAwait(false),
            DuracaoSegundos = original.DuracaoSegundos,
            PermitirFecharManualmente = original.PermitirFecharManualmente,
            RepetirVideo = original.RepetirVideo, RepetirAudio = original.RepetirAudio,
            Aparencia = original.Aparencia,
        };
    }

    public async Task QueuePersistentImageControlAsync(
        string targetDeviceId, string imageId, string action,
        double xPercent, double yPercent, int widthPercent, int? durationSeconds = null,
        CancellationToken ct = default)
    {
        if (!HasPermission("send_media"))
            throw new UnauthorizedAccessException("Este painel não tem permissão para controlar imagens.");
        if (string.IsNullOrWhiteSpace(imageId) || action is not ("move" or "resize" or "remove" or "set_timeout")
            || (action == "set_timeout" && durationSeconds is not (>= 1 and <= 86400)))
            throw new ArgumentException("Controle de imagem inválido.");
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new
            {
                kind = "persistent_image_control",
                image_control_id = imageId,
                image_control_action = action,
                image_control_x_percent = Math.Clamp(xPercent, 0, 100),
                image_control_y_percent = Math.Clamp(yPercent, 0, 100),
                image_control_width_percent = Math.Clamp(widthPercent, 10, 100),
                image_control_duration_seconds = durationSeconds,
            }, ct).ConfigureAwait(false);
    }

    public async Task QueueActiveMediaSnapshotRequestAsync(string targetDeviceId,
        CancellationToken ct = default)
    {
        if (!HasPermission("send_media"))
            throw new UnauthorizedAccessException("Este painel não tem permissão para consultar mídias na tela.");
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        var now = DateTimeOffset.UtcNow;
        foreach (var expired in _activeMediaRequests.Where(x => now - x.Value.SentAt > TimeSpan.FromMinutes(5)))
            _activeMediaRequests.TryRemove(expired.Key, out _);
        var requestId = Guid.NewGuid().ToString("N");
        _activeMediaRequests[requestId] = (targetDeviceId, now);
        try
        {
            await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, now,
                new { kind = "active_media_snapshot_request", request_id = requestId,
                    expires_at = now.AddMinutes(2).ToString("O") }, ct).ConfigureAwait(false);
            _ = Task.Run(() => WatchLocalActiveMediaResponseAsync(requestId, ct), CancellationToken.None);
        }
        catch { _activeMediaRequests.TryRemove(requestId, out _); throw; }
    }

    private async Task WatchLocalActiveMediaResponseAsync(string requestId, CancellationToken ct)
    {
        var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Comunicador", "Receptor", "active-media-responses", $"{Guid.Parse(requestId)}.json");
        for (var attempt = 0; attempt < 60 && !_cts.IsCancellationRequested && !ct.IsCancellationRequested; attempt++)
        {
            try
            {
                if (File.Exists(path))
                {
                    using var document = JsonDocument.Parse(await File.ReadAllTextAsync(path, ct).ConfigureAwait(false));
                    var root = document.RootElement;
                    var sender = root.GetProperty("sender_device_id").GetString() ?? "";
                    var payload = root.GetProperty("payload");
                    TryApplyActiveMediaSnapshotResult(sender, payload);
                    File.Delete(path);
                    return;
                }
                await Task.Delay(500, ct).ConfigureAwait(false);
            }
            catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
            {
                Logger.Warning($"Não foi possível ler a resposta local das mídias: {ex.Message}");
                await Task.Delay(500, ct).ConfigureAwait(false);
            }
            catch (OperationCanceledException) { return; }
        }
        _activeMediaRequests.TryRemove(requestId, out _);
    }

    public async Task QueueActiveMediaSnapshotResultAsync(string targetDeviceId,
        string requestId, JsonElement items, CancellationToken ct = default)
    {
        if (!Guid.TryParse(requestId, out _) || items.ValueKind != JsonValueKind.Array) return;
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new { kind = "active_media_snapshot_result", request_id = requestId, items }, ct)
            .ConfigureAwait(false);
    }

    public bool TryHandleActiveMediaSnapshotResult(CloudDelivery delivery)
    {
        var payload = delivery.Payload;
        if (payload.ValueKind != JsonValueKind.Object
            || !payload.TryGetProperty("kind", out var kind)
            || kind.GetString() != "active_media_snapshot_result") return false;
        TryApplyActiveMediaSnapshotResult(delivery.SenderDeviceId, payload);
        return true;
    }

    private void TryApplyActiveMediaSnapshotResult(string senderDeviceId, JsonElement payload)
    {
        if (!payload.TryGetProperty("request_id", out var idNode)
            || idNode.ValueKind != JsonValueKind.String
            || !_activeMediaRequests.TryRemove(idNode.GetString() ?? "", out var request)
            || !string.Equals(request.DeviceId, senderDeviceId, StringComparison.OrdinalIgnoreCase)
            || DateTimeOffset.UtcNow - request.SentAt > TimeSpan.FromMinutes(5)
            || !payload.TryGetProperty("items", out var items)
            || items.ValueKind != JsonValueKind.Array || items.GetArrayLength() > 16) return;
        ActiveMediaSnapshotReceived?.Invoke(request.DeviceId, items.Clone());
    }

    public async Task QueuePanelUpdateNoticeAsync(
        string targetDeviceId, string message, CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(targetDeviceId)
            || string.Equals(targetDeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase)) return;

        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        try { EnsureTargetIsNotOwner(targetDeviceId); }
        catch (UnauthorizedAccessException) { return; }

        // Use the existing durable notification delivery so offline panels receive
        // the announcement when they reconnect. The empty sender keeps the notice
        // focused on the update, without exposing a person's name.
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new
            {
                kind = "notification",
                sender = string.Empty,
                title = "Atualização do Comunicador",
                message,
                allow_reply = false,
                display_mode = ProtocolConstants.DisplayMode.Toast,
            }, ct).ConfigureAwait(false);
    }

    public async Task QueueAdminCommandAsync(string targetDeviceId, string command, CancellationToken ct = default)
    {
        var permission = command switch
        {
            "install_panel" or "update_panel" or "reinstall_panel" => "remote_install",
            "disable_panel" or "enable_panel" => "remote_panel_access",
            "reinstall_receiver" => "remote_receiver",
            _ => throw new ArgumentOutOfRangeException(nameof(command)),
        };
        if (!HasPermission(permission)) throw new UnauthorizedAccessException("Esta conta não tem permissão para esta ação.");
        if (string.Equals(targetDeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Escolha outro computador para esta ação.");
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new { kind = "admin_command", command, sender = _settings.NomePainel }, ct).ConfigureAwait(false);
    }

    public async Task QueueWallpaperPreviewRequestAsync(string targetDeviceId, int monitorIndex,
        CancellationToken ct = default)
    {
        if (string.Equals(targetDeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase)) return;
        if (monitorIndex is < 0 or >= ProtocolConstants.MaxMonitors) return;
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        var now = DateTimeOffset.UtcNow;
        foreach (var expired in _wallpaperRequests.Where(item => now - item.Value.SentAt > TimeSpan.FromMinutes(5)))
            _wallpaperRequests.TryRemove(expired.Key, out _);
        if (_wallpaperRequests.Values.Any(item => item.DeviceId == targetDeviceId
            && item.MonitorIndex == monitorIndex && now - item.SentAt < TimeSpan.FromMinutes(1))) return;
        var requestId = Guid.NewGuid().ToString("N");
        _wallpaperRequests[requestId] = (targetDeviceId, monitorIndex, now);
        try
        {
            await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, now,
                new { kind = "wallpaper_preview_request", request_id = requestId,
                    monitor_index = monitorIndex, expires_at = now.AddMinutes(2).ToString("O") }, ct)
                .ConfigureAwait(false);
        }
        catch { _wallpaperRequests.TryRemove(requestId, out _); throw; }
    }

    public async Task QueueWallpaperPreviewResultAsync(string targetDeviceId, string requestId,
        int monitorIndex, byte[] bytes, CancellationToken ct = default)
    {
        if (!Guid.TryParse(requestId, out _) || bytes.Length is 0 or > 512 * 1024
            || !ConteudoImagem.AssinaturaCorresponde("image/jpeg", bytes)) return;
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new { kind = "wallpaper_preview_result", request_id = requestId,
                monitor_index = monitorIndex, image_base64 = Convert.ToBase64String(bytes) }, ct)
            .ConfigureAwait(false);
    }

    public bool TryHandleWallpaperPreviewResult(CloudDelivery delivery)
    {
        var payload = delivery.Payload;
        if (payload.ValueKind != JsonValueKind.Object
            || !payload.TryGetProperty("kind", out var kind)
            || kind.ValueKind != JsonValueKind.String
            || kind.GetString() != "wallpaper_preview_result") return false;
        if (!payload.TryGetProperty("request_id", out var requestNode)
            || requestNode.ValueKind != JsonValueKind.String
            || !_wallpaperRequests.TryRemove(requestNode.GetString() ?? string.Empty, out var request)
            || !string.Equals(delivery.SenderDeviceId, request.DeviceId, StringComparison.OrdinalIgnoreCase)
            || DateTimeOffset.UtcNow - request.SentAt > TimeSpan.FromMinutes(5)
            || !payload.TryGetProperty("monitor_index", out var monitorNode)
            || monitorNode.ValueKind != JsonValueKind.Number
            || !monitorNode.TryGetInt32(out var index) || index != request.MonitorIndex
            || !payload.TryGetProperty("image_base64", out var imageNode)
            || imageNode.ValueKind != JsonValueKind.String) return true;
        var encoded = imageNode.GetString();
        if (encoded is null || encoded.Length > 700_000) return true;
        try
        {
            var bytes = Convert.FromBase64String(encoded);
            if (bytes.Length is > 0 and <= 512 * 1024
                && ConteudoImagem.AssinaturaCorresponde("image/jpeg", bytes))
                WallpaperPreviewReceived?.Invoke(request.DeviceId, index, bytes);
        }
        catch (FormatException) { }
        return true;
    }

    public async Task QueueRemoteCommandAsync(
        string targetDeviceId, string command, string requestId, CancellationToken ct = default)
    {
        if (!HasPermission("remote_command"))
            throw new UnauthorizedAccessException("Este painel não tem permissão para enviar comandos CMD remotos.");
        if (!RemoteCommandExecutor.IsValid(command))
            throw new ArgumentException("Digite um comando de até 500 caracteres.", nameof(command));
        if (string.IsNullOrWhiteSpace(requestId))
            throw new ArgumentException("Identificador da solicitação inválido.", nameof(requestId));
        if (string.Equals(targetDeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Escolha outro computador para esta ação.");
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new { kind = "admin_command", command = "run_cmd", request_id = requestId, line = command.Trim(),
                expires_at = DateTimeOffset.UtcNow.AddMinutes(5).ToString("O"), sender = _settings.NomePainel }, ct)
            .ConfigureAwait(false);
    }

    public async Task QueueRemoteCommandCancellationAsync(
        string targetDeviceId, string requestId, CancellationToken ct = default)
    {
        if (!HasPermission("remote_command"))
            throw new UnauthorizedAccessException("Este painel não tem permissão para cancelar comandos remotos.");
        if (!Guid.TryParse(requestId, out _))
            throw new ArgumentException("Identificador do comando inválido.", nameof(requestId));
        if (string.Equals(targetDeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Escolha outro computador para esta ação.");
        await RegisterCurrentDeviceAsync(ct, forUserDelivery: true).ConfigureAwait(false);
        EnsureTargetIsNotOwner(targetDeviceId);
        await _client.QueueDeliveryAsync(_settings.PainelId, targetDeviceId, DateTimeOffset.UtcNow,
            new { kind = "admin_command", command = "cancel_cmd", request_id = requestId,
                expires_at = DateTimeOffset.UtcNow.AddMinutes(5).ToString("O"), sender = _settings.NomePainel }, ct)
            .ConfigureAwait(false);
    }

    public Task RespondToDeliveryAsync(string deliveryId, string response, CancellationToken ct = default) =>
        _client.RespondToDeliveryAsync(deliveryId, response, ct);

    public Task ClearWallpaperPreviewPayloadAsync(string deliveryId, CancellationToken ct = default) =>
        _client.ClearWallpaperPreviewPayloadAsync(deliveryId, ct);

    public Task ClearActiveMediaSnapshotPayloadAsync(string deliveryId, CancellationToken ct = default) =>
        _client.ClearActiveMediaSnapshotPayloadAsync(deliveryId, ct);

    public async Task SynchronizeOnceAsync(CancellationToken ct = default,
        CloudAdminState? registeredState = null)
    {
        // Os três dados são independentes; buscar em paralelo elimina esperas de
        // rede em série. O registro do ciclo já traz o estado admin atualizado.
        var adminTask = registeredState is null
            ? _client.GetAdminStateAsync(ct)
            : Task.FromResult(registeredState);
        var profilesTask = _client.GetProfilesAsync(ct);
        var devicesTask = _client.GetDevicesAsync(ct);
        var configTask = GetGlobalConfigOptionalAsync(ct);
        await Task.WhenAll(adminTask, profilesTask, devicesTask, configTask).ConfigureAwait(false);
        var admin = await adminTask.ConfigureAwait(false);
        SetAdmin(admin.IsAdmin, admin.AdminDeviceId);
        var cloudProfiles = await profilesTask.ConfigureAwait(false);
        _lastCloudOwnProfile = cloudProfiles.FirstOrDefault(profile =>
            string.Equals(profile.DeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase));
        var globalConfig = await configTask.ConfigureAwait(false);
        if (globalConfig is not null) ApplyGlobalConfig(globalConfig);
        IsDelegatedAdmin = cloudProfiles.FirstOrDefault(profile =>
            string.Equals(profile.DeviceId, _settings.PainelId, StringComparison.OrdinalIgnoreCase))
            ?.Badges.Any(b => b.Id == "admin" || b.RoleId is not null && globalConfig?.ModelosBadge
                .Any(role => role.Id == b.RoleId && role.Permissoes.Contains("manage_profiles")) == true) == true;
        _profiles.MesclarDaNuvem(cloudProfiles.Select(profile => new PerfilComputadorSincronizado
        {
            ComputerId = profile.DeviceId,
            DisplayName = profile.DisplayName,
            IsOwner = string.Equals(profile.DeviceId, AdminDeviceId, StringComparison.OrdinalIgnoreCase),
            Badges = profile.Badges,
            UpdatedAt = profile.UpdatedAt.ToUniversalTime().ToString("o"),
            UpdatedBy = profile.DeviceId,
        }));
        var devices = await devicesTask.ConfigureAwait(false);
        _profiles.PrepararPerfisLegados(
            devices.Where(device => CanEdit(device.DeviceId)).Select(device => device.DeviceId),
            cloudProfiles.Select(profile => profile.DeviceId));
        DevicesReceived?.Invoke(devices);
        Status = "Sincronização Supabase ativa.";
        StateChanged?.Invoke();
    }

    private async Task<ConfiguracaoGlobalPrograma?> GetGlobalConfigOptionalAsync(CancellationToken ct)
    {
        try { return await _client.GetGlobalConfigAsync(ct).ConfigureAwait(false); }
        catch (HttpRequestException ex) when (!ct.IsCancellationRequested)
        {
            Logger.Warning($"Configuração global indisponível; mantendo sincronização normal: {ex.Message}");
            return null;
        }
    }

    private void ApplyGlobalConfig(ConfiguracaoGlobalPrograma config)
    {
        var fingerprint = JsonSerializer.Serialize(config);
        if (string.Equals(fingerprint, _lastGlobalConfigJson, StringComparison.Ordinal)) return;
        _lastGlobalConfigJson = fingerprint;
        GlobalConfig = config;
        GlobalConfigRevision++;
        GlobalConfigReceived?.Invoke(config);
    }

    private async Task RunDeliveryActivityAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            var retryDelay = TimeSpan.FromSeconds(5);
            try
            {
                var deliveriesTask = _client.ClaimDueDeliveriesAsync(ct);
                var responsesTask = _client.GetResponsesAsync(_settings.PainelId, ct);
                await Task.WhenAll(deliveriesTask, responsesTask).ConfigureAwait(false);

                foreach (var delivery in await deliveriesTask.ConfigureAwait(false))
                    DeliveryReceived?.Invoke(delivery);

                foreach (var response in (await responsesTask.ConfigureAwait(false)).OrderBy(r => r.RespondedAt))
                {
                    if (!_responsesSeen.Add(response.Id)) continue;
                    await _client.AcknowledgeResponseAsync(response.Id, ct).ConfigureAwait(false);
                    ResponseReceived?.Invoke(response);
                }

                if (_trackedDeliveries.Count > 0
                    && DateTimeOffset.UtcNow - _lastDeliveryStatePoll >= TimeSpan.FromSeconds(15))
                {
                    _lastDeliveryStatePoll = DateTimeOffset.UtcNow;
                    var ids = _trackedDeliveries.OrderByDescending(item => item.Value)
                        .Take(50).Select(item => item.Key).ToArray();
                    foreach (var state in await _client.GetDeliveryStatesAsync(ids, ct).ConfigureAwait(false))
                    {
                        if (state.Status is not ("delivered" or "responded" or "failed")) continue;
                        _trackedDeliveries.TryRemove(state.Id, out _);
                        DeliveryStateReceived?.Invoke(state);
                    }
                    foreach (var stale in _trackedDeliveries.Where(item =>
                        DateTimeOffset.UtcNow - item.Value > TimeSpan.FromHours(24)))
                    {
                        if (_trackedDeliveries.TryRemove(stale.Key, out _))
                            DeliveryStateReceived?.Invoke(new CloudDeliveryState
                                { Id = stale.Key, Status = "unconfirmed" });
                    }
                }
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                return;
            }
            catch (SupabaseQuotaExceededException)
            {
                retryDelay = SupabaseClient.QuotaRetryAfter;
                Logger.Warning("Busca de entregas suspensa por 15 minutos: limite de tráfego do Supabase.",
                    "sincronizacao");
            }
            catch (Exception ex)
            {
                Logger.Warning($"Busca de entregas pela nuvem será repetida: {ex.Message}",
                    "sincronizacao", ex.ToString());
            }

            try
            {
                if (retryDelay == SupabaseClient.QuotaRetryAfter)
                    await Task.Delay(retryDelay, ct).ConfigureAwait(false);
                else
                    await _deliveryWake.WaitAsync(retryDelay, ct).ConfigureAwait(false);
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested) { return; }
        }
    }

    private async Task RunRealtimeSignalsAsync(CancellationToken ct)
    {
        var listener = new SupabaseRealtimeDeliveryListener(_client, _settings.PainelId);
        await listener.RunAsync(() =>
        {
            try { _deliveryWake.Release(); }
            catch (SemaphoreFullException) { }
            catch (ObjectDisposedException) { }
        }, ct).ConfigureAwait(false);
    }

    private async Task RunAsync(CancellationToken ct)
    {
        var nextFullSync = DateTimeOffset.MinValue;
        while (!ct.IsCancellationRequested)
        {
            // A presença precisa ser recente para o card não ficar offline. Perfis,
            // badges e configuração global mudam raramente e são bem maiores.
            var retryDelay = TimeSpan.FromSeconds(30);
            try
            {
                var state = await RegisterCurrentDeviceAsync(ct).ConfigureAwait(false);
                if (DateTimeOffset.UtcNow >= nextFullSync)
                {
                    // Primeiro recebe o perfil compartilhado. Enviar o cache local antes
                    // disso restaurava apelidos antigos por cima da edicao de outro painel.
                    await SynchronizeOnceAsync(ct, state).ConfigureAwait(false);
                    if (_profiles.Obter(_settings.PainelId) is null && _lastCloudOwnProfile is null)
                    {
                        _profiles.Salvar(_settings.PainelId, _settings.NomePainel, IsAdmin,
                            [], _settings.PainelId);
                    }
                    var profileChanged = false;
                    var pendingRejected = false;
                    foreach (var pending in _profiles.ObterPendentes())
                    {
                        if (!CanEdit(pending.ComputerId))
                        {
                            _profiles.DescartarPendente(pending.ComputerId, pending.RevisaoLocalPendente);
                            pendingRejected = true;
                            continue;
                        }
                        try
                        {
                            profileChanged |= await UploadProfileAsync(pending.ComputerId,
                                pending.NomePublico, NormalizeBadges(pending.ComputerId, pending.Badges),
                                pending.RevisaoLocalPendente, ct).ConfigureAwait(false);
                        }
                        catch (HttpRequestException ex) when (!ct.IsCancellationRequested)
                        {
                            // Um perfil sem permissão não deve impedir mensagens e
                            // lembretes de serem recebidos neste mesmo ciclo.
                            Logger.Warning($"Perfil de {pending.ComputerId} ainda não sincronizado: {ex.Message}");
                            Status = $"Perfil pendente de sincronização: {ex.Message}";
                            StateChanged?.Invoke();
                        }
                    }
                    if (profileChanged || pendingRejected) await SynchronizeOnceAsync(ct).ConfigureAwait(false);
                    nextFullSync = DateTimeOffset.UtcNow.AddMinutes(2);
                }
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                return;
            }
            catch (SupabaseQuotaExceededException)
            {
                retryDelay = SupabaseClient.QuotaRetryAfter;
                Status = "Supabase suspenso por limite de tráfego. Nova tentativa em 15 minutos.";
                Logger.Warning(Status, "sincronizacao");
                StateChanged?.Invoke();
            }
            catch (Exception ex)
            {
                Status = $"Supabase indisponível: {ex.Message}";
                Logger.Error($"Falha na sincronização com o Supabase: {ex.Message}",
                    "sincronizacao", ex.ToString());
                try { StateChanged?.Invoke(); }
                catch (Exception notificationError)
                {
                    Logger.Warning($"Falha ao atualizar o estado da sincronização: {notificationError.Message}",
                        "sincronizacao", notificationError.ToString());
                }
            }

            try { await Task.Delay(retryDelay, ct).ConfigureAwait(false); }
            catch (OperationCanceledException) { return; }
        }
    }

    private async Task<CloudAdminState> RegisterCurrentDeviceAsync(CancellationToken ct,
        bool forUserDelivery = false)
    {
        await _deviceRegistrationGate.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            if (_lastDeviceRegistration is not null
                && DateTimeOffset.UtcNow - _lastDeviceRegistrationAt < TimeSpan.FromSeconds(15))
            {
                return _lastDeviceRegistration;
            }

            var state = await _client.RegisterDeviceAsync(
                _settings.PainelId, Environment.MachineName,
                ProtocolConstants.CurrentPanelVersion, ProtocolConstants.CurrentReceiverVersion,
                !_settings.AceitarImagensDeOutrosPaineis, ct, forUserDelivery).ConfigureAwait(false);
            _lastDeviceRegistration = state;
            _lastDeviceRegistrationAt = DateTimeOffset.UtcNow;
            SetAdmin(state.IsAdmin, state.AdminDeviceId);
            return state;
        }
        finally
        {
            _deviceRegistrationGate.Release();
        }
    }

    private void SetAdmin(bool isAdmin, string? adminDeviceId)
    {
        var changed = IsAdmin != isAdmin ||
            !string.Equals(AdminDeviceId, adminDeviceId, StringComparison.OrdinalIgnoreCase);
        IsAdmin = isAdmin;
        AdminDeviceId = adminDeviceId;
        _settings.EstePainelEhOwner = isAdmin;
        if (changed) SettingsStore.SaveBestEffort(_settings);
    }

    public void Dispose()
    {
        _cts.Cancel();
        try { Task.WaitAll(new[] { _loop, _deliveryLoop, _realtimeLoop }.OfType<Task>().ToArray(), TimeSpan.FromSeconds(2)); } catch { }
        _cts.Dispose();
        _deliveryWake.Dispose();
        _deviceRegistrationGate.Dispose();
        _profileWriteGate.Dispose();
    }
}
