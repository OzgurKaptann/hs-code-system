using Microsoft.Extensions.Logging;
using Nop.Core.Domain.Catalog;
using Nop.Plugin.Misc.HsCodeRecommendation.Models;
using Nop.Services.Catalog;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Services;

/// <summary>
/// Orchestrates the HS code classification workflow within nopCommerce.
///
/// Responsibilities:
///   - Load product data from nopCommerce (IProductService)
///   - Call hs-service for recommendations and confirmations
///   - Write confirmed HS codes to the nopCommerce extension table
///   - Signal hs-service that write-back succeeded (best-effort)
///   - Fail safely: hs-service unavailability must not crash nopCommerce
///
/// What this service does NOT do:
///   - Contain classification logic
///   - Make HS code decisions
///   - Access the hs-service database directly
/// </summary>
public class HsCodeService : IHsCodeService
{
    private readonly IHsRecommendationClient _client;
    private readonly IProductHsCodeService _productHsCodeService;
    private readonly IProductService _productService;
    private readonly ILogger<HsCodeService> _logger;

    public HsCodeService(
        IHsRecommendationClient client,
        IProductHsCodeService productHsCodeService,
        IProductService productService,
        ILogger<HsCodeService> logger)
    {
        _client = client;
        _productHsCodeService = productHsCodeService;
        _productService = productService;
        _logger = logger;
    }

    public async Task<ProductHsPanelModel> GetPanelDataAsync(
        int nopProductId,
        CancellationToken cancellationToken = default)
    {
        var model = new ProductHsPanelModel { NopProductId = nopProductId };

        // 1. Read current confirmed state from nopCommerce extension table (fast, local)
        var confirmed = await _productHsCodeService.GetByProductIdAsync(nopProductId, cancellationToken);
        if (confirmed is not null)
        {
            model.HasConfirmedCode = true;
            model.ConfirmedHsCode = confirmed.HsCode;
            model.ConfirmedBy = confirmed.ConfirmedBy;
            model.ConfirmedAtUtc = confirmed.ConfirmedAtUtc;
            model.SelectionType = confirmed.SelectionType;
            model.Note = confirmed.Note;
            model.ClassificationRequestId = confirmed.ClassificationRequestId;
            model.SyncStatus = confirmed.SyncStatus;
        }

        // 2. Load product name for display
        var product = await _productService.GetProductByIdAsync(nopProductId);
        model.ProductName = product?.Name;

        // 3. Check hs-service for latest recommendation state (non-blocking)
        try
        {
            var latest = await _client.GetProductLatestAsync(
                nopProductId.ToString(), cancellationToken);

            model.IsHsServiceAvailable = true;

            if (latest is not null)
            {
                model.ClassificationRequestId ??= latest.ClassificationRequestId;
                model.RecommendationStatus = latest.Status;

                // If there are candidates in hs-service, fetch them for display
                // (only useful when status = "recommended" and user returns to page)
                if (latest.Status == "recommended" && latest.CandidateCount > 0)
                {
                    var recs = await _client.GetRecommendationsAsync(
                        latest.ClassificationRequestId, cancellationToken);

                    model.Candidates = recs.Candidates
                        .Select(c => new HsCandidateModel
                        {
                            PredictionId = c.PredictionId,
                            HsCode = c.HsCode,
                            Description = c.Description,
                            Rank = c.Rank,
                            Score = c.Score,
                            ConfidenceLabel = c.ConfidenceLabel,
                            Explanation = c.Explanation,
                            IsLlmAssisted = c.IsLlmAssisted,
                        })
                        .ToList();
                }
            }
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex,
                "GetPanelDataAsync: hs-service unavailable for product {ProductId}. " +
                "Showing local data only.", nopProductId);
            model.IsHsServiceAvailable = false;
            model.ServiceStatusMessage = "hs-service is currently unavailable. " +
                                          "Showing last confirmed code from local record.";
        }

        return model;
    }

    public async Task<ProductHsPanelModel> RequestRecommendationsAsync(
        int nopProductId,
        string? requestedBy,
        CancellationToken cancellationToken = default)
    {
        var model = new ProductHsPanelModel { NopProductId = nopProductId };

        // Load product
        var product = await _productService.GetProductByIdAsync(nopProductId);
        if (product is null)
        {
            model.IsHsServiceAvailable = false;
            model.ServiceStatusMessage = $"Product {nopProductId} not found in nopCommerce.";
            return model;
        }

        model.ProductName = product.Name;

        // Build category label (best-effort)
        var categoryNames = await _productService.GetProductCategoriesByProductIdAsync(nopProductId);
        var categoryLabel = categoryNames.FirstOrDefault()?.Category?.Name;

        try
        {
            // 1. Create classification request in hs-service
            var createRequest = new HsClassificationRequestModel
            {
                NopProductId = nopProductId.ToString(),
                ProductName = product.Name,
                ProductDescription = product.ShortDescription,
                ProductCategory = categoryLabel,
                RequestedBy = requestedBy,
                RequestSource = "nop_onboarding",
                ProductAttributes = BuildAttributeMap(product),
            };

            var created = await _client.CreateClassificationRequestAsync(
                createRequest, cancellationToken);

            _logger.LogInformation(
                "Classification request created for product {ProductId}: {RequestId}",
                nopProductId, created.Id);

            // 2. Run recommendation engine
            var recommendations = await _client.GetRecommendationsAsync(
                created.Id, cancellationToken);

            model.ClassificationRequestId = created.Id;
            model.RecommendationStatus = recommendations.Status;
            model.IsHsServiceAvailable = true;
            model.Candidates = recommendations.Candidates
                .Select(c => new HsCandidateModel
                {
                    PredictionId = c.PredictionId,
                    HsCode = c.HsCode,
                    Description = c.Description,
                    Rank = c.Rank,
                    Score = c.Score,
                    ConfidenceLabel = c.ConfidenceLabel,
                    Explanation = c.Explanation,
                    IsLlmAssisted = c.IsLlmAssisted,
                })
                .ToList();

            _logger.LogInformation(
                "Recommendations ready for product {ProductId}: {Count} candidates",
                nopProductId, model.Candidates.Count);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex,
                "RequestRecommendationsAsync failed for product {ProductId}", nopProductId);
            model.IsHsServiceAvailable = false;
            model.ServiceStatusMessage = "Failed to get recommendations from hs-service. " +
                                          "You can still enter a code manually.";
        }

        // Include any existing confirmed code in the response
        var confirmed = await _productHsCodeService.GetByProductIdAsync(nopProductId, cancellationToken);
        if (confirmed is not null)
        {
            model.HasConfirmedCode = true;
            model.ConfirmedHsCode = confirmed.HsCode;
            model.ConfirmedBy = confirmed.ConfirmedBy;
            model.ConfirmedAtUtc = confirmed.ConfirmedAtUtc;
            model.SelectionType = confirmed.SelectionType;
            model.SyncStatus = confirmed.SyncStatus;
        }

        return model;
    }

    public async Task<(bool Success, string? ErrorMessage)> ConfirmHsCodeAsync(
        int nopProductId,
        Guid classificationRequestId,
        string selectedHsCode,
        Guid? acceptedPredictionId,
        string selectionType,
        string? confirmedBy,
        string? note,
        CancellationToken cancellationToken = default)
    {
        // 1. Confirm in hs-service (authoritative audit trail)
        try
        {
            var confirmRequest = new HsConfirmRequestModel
            {
                SelectedHsCode = selectedHsCode,
                AcceptedPredictionId = acceptedPredictionId,
                SelectionType = selectionType,
                ConfirmedBy = confirmedBy,
                ConfirmationNote = note,
            };

            await _client.ConfirmSelectionAsync(
                classificationRequestId, confirmRequest, cancellationToken);

            _logger.LogInformation(
                "hs-service confirmed HS code {HsCode} for product {ProductId} (request={RequestId})",
                selectedHsCode, nopProductId, classificationRequestId);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex,
                "hs-service confirmation failed for product {ProductId}, request {RequestId}. " +
                "Will still write to nopCommerce — sync status will be 'failed'.",
                nopProductId, classificationRequestId);
            // Continue: write to nopCommerce even if hs-service is down.
            // SyncStatus="pending" in this case so it can be reconciled.
        }

        // 2. Write confirmed code to nopCommerce extension table (primary write-back)
        try
        {
            await _productHsCodeService.UpsertAsync(
                nopProductId,
                selectedHsCode,
                classificationRequestId,
                acceptedPredictionId,
                selectionType,
                confirmedBy,
                note,
                cancellationToken);

            _logger.LogInformation(
                "HS code {HsCode} written to nopCommerce extension table for product {ProductId}",
                selectedHsCode, nopProductId);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex,
                "Failed to write HS code {HsCode} to nopCommerce for product {ProductId}",
                selectedHsCode, nopProductId);
            return (false, "Failed to save HS code to database. Please try again.");
        }

        // 3. Notify hs-service that write-back succeeded (best-effort, fire-and-forget)
        // Uses a separate fire-and-forget task so it does not block the HTTP response.
        _ = Task.Run(async () =>
        {
            await _client.MarkSyncedAsync(classificationRequestId, CancellationToken.None);
            await _productHsCodeService.UpdateSyncStatusAsync(
                nopProductId, "ok", CancellationToken.None);
        });

        return (true, null);
    }

    public async Task<HsAuditTrailModel?> GetAuditTrailAsync(
        Guid classificationRequestId,
        CancellationToken cancellationToken = default)
    {
        try
        {
            return await _client.GetAuditTrailAsync(classificationRequestId, cancellationToken);
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex,
                "GetAuditTrailAsync failed for request {RequestId}", classificationRequestId);
            return null;
        }
    }

    // ---------------------------------------------------------------
    // Private helpers
    // ---------------------------------------------------------------

    private static Dictionary<string, object>? BuildAttributeMap(Product product)
    {
        // Build a minimal attribute map from core nopCommerce product fields.
        // Extend this to include specification attributes or product attribute mappings
        // if needed for better classification accuracy.
        var attrs = new Dictionary<string, object>();

        if (!string.IsNullOrWhiteSpace(product.Sku))
            attrs["sku"] = product.Sku;

        if (product.Weight > 0)
            attrs["weight"] = product.Weight;

        if (!string.IsNullOrWhiteSpace(product.FullDescription))
            attrs["long_description"] = product.FullDescription;

        return attrs.Count > 0 ? attrs : null;
    }
}
