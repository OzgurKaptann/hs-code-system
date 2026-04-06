using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.Extensions.Logging;
using Nop.Plugin.Misc.HsCodeRecommendation.Models;
using Nop.Plugin.Misc.HsCodeRecommendation.Settings;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Services;

/// <summary>
/// HTTP client implementation for the hs-service recommendation API.
///
/// Design principles:
///   - Thin: no business logic; pure HTTP translation
///   - Typed: all responses deserialized to model classes
///   - Explicit error handling: log + rethrow for callers to decide fallback
///   - Correlation: X-Correlation-Id header propagated for request tracing
///   - Idempotency: GET/mark-synced/confirm are safe to retry
/// </summary>
public class HsRecommendationClient : IHsRecommendationClient
{
    private readonly HttpClient _httpClient;
    private readonly ILogger<HsRecommendationClient> _logger;
    private readonly HsCodeRecommendationSettings _settings;

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
    };

    public HsRecommendationClient(
        HttpClient httpClient,
        ILogger<HsRecommendationClient> logger,
        HsCodeRecommendationSettings settings)
    {
        _httpClient = httpClient;
        _logger = logger;
        _settings = settings;
    }

    public async Task<HsClassificationResponseModel> CreateClassificationRequestAsync(
        HsClassificationRequestModel request,
        CancellationToken cancellationToken = default)
    {
        var response = await _httpClient.PostAsJsonAsync(
            "/classification/request", request, cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            _logger.LogError(
                "hs-service {StatusCode} on CreateClassificationRequest for product {ProductId}: {Body}",
                (int)response.StatusCode, request.NopProductId, body);
            response.EnsureSuccessStatusCode();
        }

        return await response.Content.ReadFromJsonAsync<HsClassificationResponseModel>(
            JsonOptions, cancellationToken)
            ?? throw new InvalidOperationException("Empty response from hs-service on CreateClassificationRequest");
    }

    public async Task<HsRecommendationResponseModel> GetRecommendationsAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default)
    {
        var response = await _httpClient.PostAsync(
            $"/classification/{classificationRequestId}/recommend",
            content: null,
            cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            _logger.LogError(
                "hs-service {StatusCode} on GetRecommendations({Id}): {Body}",
                (int)response.StatusCode, classificationRequestId, body);
            response.EnsureSuccessStatusCode();
        }

        return await response.Content.ReadFromJsonAsync<HsRecommendationResponseModel>(
            JsonOptions, cancellationToken)
            ?? throw new InvalidOperationException("Empty response from hs-service on GetRecommendations");
    }

    public async Task<HsConfirmResponseModel> ConfirmSelectionAsync(
        Guid classificationRequestId,
        HsConfirmRequestModel request,
        CancellationToken cancellationToken = default)
    {
        var response = await _httpClient.PostAsJsonAsync(
            $"/classification/{classificationRequestId}/confirm",
            request,
            cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            _logger.LogError(
                "hs-service {StatusCode} on ConfirmSelection({Id}): {Body}",
                (int)response.StatusCode, classificationRequestId, body);
            response.EnsureSuccessStatusCode();
        }

        return await response.Content.ReadFromJsonAsync<HsConfirmResponseModel>(
            JsonOptions, cancellationToken)
            ?? throw new InvalidOperationException("Empty response from hs-service on ConfirmSelection");
    }

    public async Task<ProductLatestResponseModel?> GetProductLatestAsync(
        string nopProductId,
        CancellationToken cancellationToken = default)
    {
        var response = await _httpClient.GetAsync(
            $"/classification/product/{Uri.EscapeDataString(nopProductId)}/latest",
            cancellationToken);

        if (response.StatusCode == HttpStatusCode.NotFound)
        {
            _logger.LogDebug(
                "hs-service: no classification found for product {ProductId}", nopProductId);
            return null;
        }

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            _logger.LogWarning(
                "hs-service {StatusCode} on GetProductLatest({ProductId}): {Body}",
                (int)response.StatusCode, nopProductId, body);
            return null;
        }

        return await response.Content.ReadFromJsonAsync<ProductLatestResponseModel>(
            JsonOptions, cancellationToken);
    }

    public async Task<HsAuditTrailModel?> GetAuditTrailAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default)
    {
        var response = await _httpClient.GetAsync(
            $"/classification/{classificationRequestId}/audit",
            cancellationToken);

        if (response.StatusCode == HttpStatusCode.NotFound)
            return null;

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            _logger.LogWarning(
                "hs-service {StatusCode} on GetAuditTrail({Id}): {Body}",
                (int)response.StatusCode, classificationRequestId, body);
            return null;
        }

        return await response.Content.ReadFromJsonAsync<HsAuditTrailModel>(
            JsonOptions, cancellationToken);
    }

    public async Task<HsReviewQueueResponseModel> GetReviewQueueAsync(
        string? statusFilter = null,
        int page = 1,
        int pageSize = 20,
        CancellationToken cancellationToken = default)
    {
        var url = $"/integration/nopcommerce/review-queue" +
                  $"?api_key={Uri.EscapeDataString(_settings.NopIntegrationApiKey)}" +
                  $"&page={page}&page_size={pageSize}";

        if (!string.IsNullOrWhiteSpace(statusFilter))
            url += $"&status_filter={Uri.EscapeDataString(statusFilter)}";

        var response = await _httpClient.GetAsync(url, cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            var body = await response.Content.ReadAsStringAsync(cancellationToken);
            _logger.LogError(
                "hs-service {StatusCode} on GetReviewQueue(status={Status}): {Body}",
                (int)response.StatusCode, statusFilter, body);
            response.EnsureSuccessStatusCode();
        }

        return await response.Content.ReadFromJsonAsync<HsReviewQueueResponseModel>(
            JsonOptions, cancellationToken)
            ?? new HsReviewQueueResponseModel();
    }

    public async Task MarkSyncedAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default)
    {
        try
        {
            var url = $"/integration/nopcommerce/mark-synced/{classificationRequestId}" +
                      $"?api_key={Uri.EscapeDataString(_settings.NopIntegrationApiKey)}";

            var response = await _httpClient.PostAsync(url, content: null, cancellationToken);

            if (!response.IsSuccessStatusCode)
            {
                var body = await response.Content.ReadAsStringAsync(cancellationToken);
                _logger.LogWarning(
                    "hs-service {StatusCode} on MarkSynced({Id}): {Body}. " +
                    "nopCommerce write was already saved — this is non-fatal.",
                    (int)response.StatusCode, classificationRequestId, body);
            }
        }
        catch (Exception ex)
        {
            // MarkSynced is best-effort. The nopCommerce record is already written.
            // Log and continue. A reconciliation job can re-sync later.
            _logger.LogWarning(ex,
                "MarkSyncedAsync failed for request {Id} — hs-service may be unavailable. " +
                "nopCommerce record was saved. Sync status remains pending.",
                classificationRequestId);
        }
    }

    public async Task<HsSearchResultModel> SearchHsCodesAsync(
        string query,
        int? level = null,
        int limit = 20,
        CancellationToken cancellationToken = default)
    {
        var url = $"/hs/search?q={Uri.EscapeDataString(query)}&limit={limit}";
        if (level.HasValue)
            url += $"&level={level.Value}";

        var response = await _httpClient.GetAsync(url, cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            _logger.LogWarning(
                "hs-service {StatusCode} on HsSearch(q={Query})",
                (int)response.StatusCode, query);
            return new HsSearchResultModel { Query = query, Results = new(), Total = 0 };
        }

        return await response.Content.ReadFromJsonAsync<HsSearchResultModel>(
            JsonOptions, cancellationToken)
            ?? new HsSearchResultModel { Query = query, Results = new(), Total = 0 };
    }

    public async Task<bool> IsHealthyAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            var response = await _httpClient.GetAsync("/health", cancellationToken);
            return response.IsSuccessStatusCode;
        }
        catch (Exception ex)
        {
            _logger.LogWarning("hs-service health check failed: {Message}", ex.Message);
            return false;
        }
    }
}
