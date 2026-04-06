using Nop.Plugin.Misc.HsCodeRecommendation.Domain;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Services;

/// <summary>
/// Manages the HsCode_ProductHsCode extension table in nopCommerce.
///
/// Responsibilities:
///   - Read the current confirmed HS code for a product
///   - Write (upsert) a confirmed HS code after operator confirmation
///   - Update sync status after hs-service acknowledgement
///
/// This service owns the nopCommerce-side persistence for HS codes.
/// It does NOT call hs-service — that is HsCodeService's responsibility.
/// </summary>
public interface IProductHsCodeService
{
    /// <summary>
    /// Returns the confirmed HS code record for a product, or null if none exists.
    /// </summary>
    Task<ProductHsCode?> GetByProductIdAsync(
        int nopProductId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Upserts the confirmed HS code for a product.
    /// Creates a new row or overwrites the existing row for this ProductId.
    /// </summary>
    Task UpsertAsync(
        int nopProductId,
        string hsCode,
        Guid classificationRequestId,
        Guid? acceptedPredictionId,
        string selectionType,
        string? confirmedBy,
        string? note,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Marks the sync status of a product's HS code record.
    /// Called after the hs-service mark-synced call succeeds or fails.
    /// </summary>
    Task UpdateSyncStatusAsync(
        int nopProductId,
        string syncStatus,   // ok | pending | failed
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Returns a paged list of products by their HS code sync status.
    /// Used by the review queue to surface products needing attention.
    /// </summary>
    Task<(IReadOnlyList<ProductHsCode> Items, int TotalCount)> GetPagedByStatusAsync(
        string? syncStatus,
        int pageIndex,
        int pageSize,
        CancellationToken cancellationToken = default);
}
