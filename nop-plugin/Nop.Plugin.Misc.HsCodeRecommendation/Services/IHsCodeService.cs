using Nop.Plugin.Misc.HsCodeRecommendation.Models;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Services;

/// <summary>
/// High-level HS code orchestration service for use inside nopCommerce.
///
/// This is the single integration facade used by controllers.
/// It coordinates:
///   1. Loading product data from nopCommerce (IProductService)
///   2. Calling hs-service via IHsRecommendationClient
///   3. Writing confirmed HS code back to nopCommerce (IProductHsCodeService)
///
/// Business logic stays in hs-service.
/// This service is a coordinator, not a classifier.
/// </summary>
public interface IHsCodeService
{
    /// <summary>
    /// Returns the current HS code panel data for a product.
    /// Reads from nopCommerce extension table (fast) and optionally checks hs-service state.
    /// Never throws — returns a model with error/unavailable state on failure.
    /// </summary>
    Task<ProductHsPanelModel> GetPanelDataAsync(
        int nopProductId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Requests new HS code recommendations for a product.
    /// Creates a new classification request in hs-service and runs the engine.
    /// Returns the panel model populated with candidates.
    /// On hs-service failure, returns the model with IsHsServiceAvailable=false.
    /// </summary>
    Task<ProductHsPanelModel> RequestRecommendationsAsync(
        int nopProductId,
        string? requestedBy,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Confirms an HS code selection.
    ///
    /// Flow:
    ///   1. Calls hs-service to confirm the selection (audit trail)
    ///   2. Writes the confirmed code to the nopCommerce extension table
    ///   3. Calls hs-service mark-synced (best-effort, non-blocking)
    ///
    /// Returns false if hs-service confirmation failed.
    /// nopCommerce write is still attempted even if hs-service is slow.
    /// </summary>
    Task<(bool Success, string? ErrorMessage)> ConfirmHsCodeAsync(
        int nopProductId,
        Guid classificationRequestId,
        string selectedHsCode,
        Guid? acceptedPredictionId,
        string selectionType,
        string? confirmedBy,
        string? note,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Returns the audit trail for a product's last classification.
    /// Returns null if hs-service is unavailable or no request exists.
    /// </summary>
    Task<HsAuditTrailModel?> GetAuditTrailAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default);
}

/// <summary>
/// A single HS code candidate presented to the nopCommerce admin UI.
/// </summary>
public record HsCandidate(
    Guid PredictionId,
    string HsCode,
    string Description,
    int Rank,
    double Score,
    string ConfidenceLabel,
    string? Explanation,
    bool IsLlmAssisted
);
