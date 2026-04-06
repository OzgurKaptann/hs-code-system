namespace Nop.Plugin.Misc.HsCodeRecommendation.Models;

/// <summary>
/// View model for the HS Code panel injected into the nopCommerce product edit page.
///
/// Populated by HsCodeAdminController.GetPanelData / RequestRecommendations.
/// Rendered by Views/HsCodeAdmin/ProductHsPanel.cshtml.
/// </summary>
public class ProductHsPanelModel
{
    public int NopProductId { get; set; }
    public string? ProductName { get; set; }

    // ---------------------------------------------------------------
    // Current confirmed state (from nopCommerce extension table)
    // ---------------------------------------------------------------

    /// <summary>True if a confirmed code exists in the extension table.</summary>
    public bool HasConfirmedCode { get; set; }

    /// <summary>The confirmed HS code string (e.g. "731020").</summary>
    public string? ConfirmedHsCode { get; set; }

    public string? ConfirmedBy { get; set; }
    public DateTime? ConfirmedAtUtc { get; set; }

    /// <summary>accepted_recommendation | manual_override | bulk_import</summary>
    public string? SelectionType { get; set; }

    public string? Note { get; set; }

    /// <summary>hs-service classification request ID backing this confirmation.</summary>
    public Guid? ClassificationRequestId { get; set; }

    /// <summary>ok | pending | failed — write-back sync state.</summary>
    public string? SyncStatus { get; set; }

    // ---------------------------------------------------------------
    // Recommendation candidates (populated after RequestRecommendations)
    // ---------------------------------------------------------------

    public List<HsCandidateModel> Candidates { get; set; } = new();

    /// <summary>pending | processing | recommended | confirmed | failed</summary>
    public string? RecommendationStatus { get; set; }

    // ---------------------------------------------------------------
    // Service availability
    // ---------------------------------------------------------------

    public bool IsHsServiceAvailable { get; set; } = true;
    public string? ServiceStatusMessage { get; set; }

    // ---------------------------------------------------------------
    // Helpers for view rendering
    // ---------------------------------------------------------------

    public string SelectionTypeBadge => SelectionType switch
    {
        "accepted_recommendation" => "System recommendation",
        "manual_override" => "Manual override",
        "bulk_import" => "Bulk import",
        _ => SelectionType ?? "Unknown",
    };

    public string SyncStatusBadge => SyncStatus switch
    {
        "ok" => "Synced",
        "pending" => "Pending sync",
        "failed" => "Sync failed",
        _ => SyncStatus ?? "Unknown",
    };
}

/// <summary>
/// A single HS code candidate shown in the recommendation panel.
/// </summary>
public class HsCandidateModel
{
    public Guid PredictionId { get; set; }
    public string HsCode { get; set; } = string.Empty;
    public string Description { get; set; } = string.Empty;
    public int Rank { get; set; }
    public double Score { get; set; }

    /// <summary>low | medium | high</summary>
    public string ConfidenceLabel { get; set; } = string.Empty;

    public string? Explanation { get; set; }
    public bool IsLlmAssisted { get; set; }

    public string ConfidenceBadgeClass => ConfidenceLabel switch
    {
        "high" => "label-success",
        "medium" => "label-warning",
        "low" => "label-default",
        _ => "label-default",
    };

    public int ScorePercent => (int)Math.Round(Score * 100);
}
