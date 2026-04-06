namespace Nop.Plugin.Misc.HsCodeRecommendation.Models;

/// <summary>
/// View model for the HS Review Queue admin page.
///
/// Combines data from hs-service (classification state) with
/// data from the nopCommerce extension table (local sync state).
/// </summary>
public class HsReviewQueueModel
{
    public List<HsReviewQueueRowModel> Items { get; set; } = new();
    public int TotalCount { get; set; }
    public int PageIndex { get; set; }
    public int PageSize { get; set; }
    public int TotalPages => TotalCount == 0 ? 1 : (int)Math.Ceiling((double)TotalCount / PageSize);

    /// <summary>Active filter: all | pending | recommended | confirmed | failed | unconfirmed</summary>
    public string? StatusFilter { get; set; }

    public bool IsHsServiceAvailable { get; set; } = true;
    public string? ServiceStatusMessage { get; set; }
}

/// <summary>
/// One row in the review queue table.
/// </summary>
public class HsReviewQueueRowModel
{
    public Guid ClassificationRequestId { get; set; }
    public string NopProductId { get; set; } = string.Empty;
    public string? NopVendorId { get; set; }
    public string ProductName { get; set; } = string.Empty;

    /// <summary>hs-service side status: pending | recommended | confirmed | failed</summary>
    public string Status { get; set; } = string.Empty;

    public int CandidateCount { get; set; }
    public string? TopHsCode { get; set; }
    public string? TopConfidence { get; set; }
    public string? RequestedBy { get; set; }
    public string RequestSource { get; set; } = string.Empty;
    public DateTime CreatedAt { get; set; }

    // Confirmed state (from hs-service selection)
    public string? ConfirmedHsCode { get; set; }
    public string? ConfirmedSelectionType { get; set; }
    public string? ConfirmedBy { get; set; }
    public DateTime? ConfirmedAt { get; set; }

    // nopCommerce-side sync state (from local extension table)
    public bool HasLocalRecord { get; set; }
    public string? LocalSyncStatus { get; set; }

    // ---------------------------------------------------------------
    // View helpers
    // ---------------------------------------------------------------

    public string StatusBadgeClass => Status switch
    {
        "pending" => "label-default",
        "processing" => "label-info",
        "recommended" => "label-warning",
        "confirmed" => "label-success",
        "failed" => "label-danger",
        _ => "label-default",
    };

    public string LocalSyncBadgeClass => LocalSyncStatus switch
    {
        "ok" => "label-success",
        "pending" => "label-warning",
        "failed" => "label-danger",
        _ => "label-default",
    };

    public bool NeedsAction =>
        Status is "recommended" or "pending" or "failed"
        || LocalSyncStatus is "pending" or "failed";
}

/// <summary>
/// Filter/search parameters for the review queue page form.
/// </summary>
public class HsReviewQueueFilterModel
{
    public string? StatusFilter { get; set; }
    public int PageIndex { get; set; } = 0;
    public int PageSize { get; set; } = 20;
}
