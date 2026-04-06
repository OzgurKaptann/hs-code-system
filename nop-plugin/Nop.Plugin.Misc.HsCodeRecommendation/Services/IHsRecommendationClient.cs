using Nop.Plugin.Misc.HsCodeRecommendation.Models;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Services;

/// <summary>
/// Typed HTTP client for the hs-service recommendation API.
///
/// Contract rules:
///   - All methods are async and accept a CancellationToken.
///   - Network/HTTP failures are NOT silenced here — callers decide fallback.
///   - Logging is done inside the implementation.
///   - Retry-safe: all GET/POST-confirm methods are idempotent.
///     CreateClassificationRequestAsync creates a new row — callers should
///     check GetProductLatestAsync first to avoid duplicate requests.
/// </summary>
public interface IHsRecommendationClient
{
    /// <summary>
    /// POST /classification/request
    /// Creates a new classification request in hs-service.
    /// </summary>
    Task<HsClassificationResponseModel> CreateClassificationRequestAsync(
        HsClassificationRequestModel request,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// POST /classification/{id}/recommend
    /// Triggers the rule engine and returns ranked HS code candidates.
    /// </summary>
    Task<HsRecommendationResponseModel> GetRecommendationsAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// POST /classification/{id}/confirm
    /// Records the operator's confirmed HS code selection in hs-service.
    /// </summary>
    Task<HsConfirmResponseModel> ConfirmSelectionAsync(
        Guid classificationRequestId,
        HsConfirmRequestModel request,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// GET /classification/product/{nopProductId}/latest
    /// Returns the latest classification request and its selection (if confirmed).
    /// Returns null if no request exists for this product (404 mapped to null).
    /// </summary>
    Task<ProductLatestResponseModel?> GetProductLatestAsync(
        string nopProductId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// GET /classification/{id}/audit
    /// Returns the full ordered audit trail for a classification request.
    /// Returns null if the request is not found.
    /// </summary>
    Task<HsAuditTrailModel?> GetAuditTrailAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// GET /integration/nopcommerce/review-queue
    /// Returns a paginated review queue filtered by classification status.
    /// </summary>
    Task<HsReviewQueueResponseModel> GetReviewQueueAsync(
        string? statusFilter = null,
        int page = 1,
        int pageSize = 20,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// POST /integration/nopcommerce/mark-synced/{requestId}
    /// Notifies hs-service that the confirmed code was written back to nopCommerce.
    /// Failures are logged but must not block the confirmation flow — call after local write.
    /// </summary>
    Task MarkSyncedAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// GET /hs/search
    /// Searches the HS code taxonomy. Returns empty result on failure.
    /// </summary>
    Task<HsSearchResultModel> SearchHsCodesAsync(
        string query,
        int? level = null,
        int limit = 20,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// GET /health
    /// Returns true if hs-service is reachable.
    /// </summary>
    Task<bool> IsHealthyAsync(CancellationToken cancellationToken = default);
}

/// <summary>
/// Response from POST /classification/request
/// </summary>
public class HsClassificationResponseModel
{
    public Guid Id { get; set; }
    public string NopProductId { get; set; } = string.Empty;
    public string Status { get; set; } = string.Empty;
    public DateTime CreatedAt { get; set; }
}
