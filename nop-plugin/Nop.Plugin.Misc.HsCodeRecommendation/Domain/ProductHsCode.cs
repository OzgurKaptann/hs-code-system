using Nop.Core;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Domain;

/// <summary>
/// nopCommerce extension table: stores the confirmed HS code for a product.
///
/// Design decisions:
///   - One canonical row per product (ProductId is unique-indexed via migration).
///   - Upsert on every confirm so the row always reflects the latest confirmed state.
///   - ClassificationRequestId links to the hs-service audit trail for full history.
///   - SyncStatus tracks whether the write-back call to hs-service was acknowledged.
///     "pending"  = saved locally but hs-service mark-synced not yet called
///     "ok"       = hs-service acknowledged the write-back
///     "failed"   = hs-service call failed; this record was still saved locally
///
/// nopCommerce is the system-of-record for the confirmed code.
/// hs-service holds the full prediction history and audit trail.
/// </summary>
public class ProductHsCode : BaseEntity
{
    /// <summary>FK to nopCommerce Product.Id.</summary>
    public int ProductId { get; set; }

    /// <summary>
    /// Confirmed HS code string, e.g. "731020".
    /// Stored without dots for consistency with hs-service.
    /// </summary>
    public string HsCode { get; set; } = string.Empty;

    /// <summary>
    /// UUID of the classification request in hs-service.
    /// Use this to fetch the full audit trail via GET /classification/{id}/audit.
    /// </summary>
    public Guid ClassificationRequestId { get; set; }

    /// <summary>
    /// UUID of the accepted prediction in hs-service.
    /// NULL when the operator entered a manual override (no matching prediction).
    /// </summary>
    public Guid? AcceptedPredictionId { get; set; }

    /// <summary>
    /// How the code was chosen:
    ///   accepted_recommendation | manual_override | bulk_import
    /// </summary>
    public string SelectionType { get; set; } = string.Empty;

    /// <summary>Username or email of the operator who confirmed.</summary>
    public string? ConfirmedBy { get; set; }

    /// <summary>UTC timestamp when the operator confirmed the code.</summary>
    public DateTime ConfirmedAtUtc { get; set; }

    /// <summary>When this record was last written or updated.</summary>
    public DateTime? LastSyncedAtUtc { get; set; }

    /// <summary>
    /// ok | pending | failed
    /// Tracks synchronisation state between nopCommerce write and hs-service acknowledgement.
    /// </summary>
    public string SyncStatus { get; set; } = "pending";

    /// <summary>Optional operator note or override reason.</summary>
    public string? Note { get; set; }
}
