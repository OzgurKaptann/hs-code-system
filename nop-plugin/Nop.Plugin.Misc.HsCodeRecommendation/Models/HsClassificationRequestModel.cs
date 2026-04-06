using System.Text.Json.Serialization;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Models;

// ---------------------------------------------------------------
// GET /classification/product/{id}/latest
// ---------------------------------------------------------------

public class ProductLatestSelectionModel
{
    [JsonPropertyName("hs_code")]
    public string HsCode { get; set; } = string.Empty;

    [JsonPropertyName("selection_type")]
    public string SelectionType { get; set; } = string.Empty;

    [JsonPropertyName("confirmed_by")]
    public string? ConfirmedBy { get; set; }

    [JsonPropertyName("confirmation_note")]
    public string? ConfirmationNote { get; set; }

    [JsonPropertyName("accepted_prediction_id")]
    public Guid? AcceptedPredictionId { get; set; }

    [JsonPropertyName("synced_to_nop")]
    public bool SyncedToNop { get; set; }

    [JsonPropertyName("confirmed_at")]
    public DateTime ConfirmedAt { get; set; }
}

public class ProductLatestResponseModel
{
    [JsonPropertyName("nop_product_id")]
    public string NopProductId { get; set; } = string.Empty;

    [JsonPropertyName("classification_request_id")]
    public Guid ClassificationRequestId { get; set; }

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty;

    [JsonPropertyName("product_name")]
    public string ProductName { get; set; } = string.Empty;

    [JsonPropertyName("candidate_count")]
    public int CandidateCount { get; set; }

    [JsonPropertyName("created_at")]
    public DateTime CreatedAt { get; set; }

    [JsonPropertyName("selection")]
    public ProductLatestSelectionModel? Selection { get; set; }
}

// ---------------------------------------------------------------
// GET /classification/{id}/audit
// ---------------------------------------------------------------

public class HsAuditEventModel
{
    [JsonPropertyName("id")]
    public Guid Id { get; set; }

    [JsonPropertyName("event_type")]
    public string EventType { get; set; } = string.Empty;

    [JsonPropertyName("actor")]
    public string? Actor { get; set; }

    [JsonPropertyName("actor_type")]
    public string ActorType { get; set; } = string.Empty;

    [JsonPropertyName("occurred_at")]
    public string OccurredAt { get; set; } = string.Empty;

    [JsonPropertyName("previous_state")]
    public string? PreviousState { get; set; }

    [JsonPropertyName("new_state")]
    public string? NewState { get; set; }

    [JsonPropertyName("hs_code")]
    public string? HsCode { get; set; }
}

public class HsAuditTrailModel
{
    [JsonPropertyName("classification_request_id")]
    public Guid ClassificationRequestId { get; set; }

    [JsonPropertyName("product_name")]
    public string ProductName { get; set; } = string.Empty;

    [JsonPropertyName("nop_product_id")]
    public string NopProductId { get; set; } = string.Empty;

    [JsonPropertyName("events")]
    public List<HsAuditEventModel> Events { get; set; } = new();
}

// ---------------------------------------------------------------
// GET /integration/nopcommerce/review-queue
// ---------------------------------------------------------------

public class HsReviewQueueSelectionSummary
{
    [JsonPropertyName("hs_code")]
    public string HsCode { get; set; } = string.Empty;

    [JsonPropertyName("selection_type")]
    public string SelectionType { get; set; } = string.Empty;

    [JsonPropertyName("confirmed_by")]
    public string? ConfirmedBy { get; set; }

    [JsonPropertyName("confirmed_at")]
    public DateTime ConfirmedAt { get; set; }
}

public class HsReviewQueueItemModel
{
    [JsonPropertyName("classification_request_id")]
    public Guid ClassificationRequestId { get; set; }

    [JsonPropertyName("nop_product_id")]
    public string NopProductId { get; set; } = string.Empty;

    [JsonPropertyName("nop_vendor_id")]
    public string? NopVendorId { get; set; }

    [JsonPropertyName("product_name")]
    public string ProductName { get; set; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty;

    [JsonPropertyName("candidate_count")]
    public int CandidateCount { get; set; }

    [JsonPropertyName("top_hs_code")]
    public string? TopHsCode { get; set; }

    [JsonPropertyName("top_confidence")]
    public string? TopConfidence { get; set; }

    [JsonPropertyName("request_source")]
    public string RequestSource { get; set; } = string.Empty;

    [JsonPropertyName("requested_by")]
    public string? RequestedBy { get; set; }

    [JsonPropertyName("created_at")]
    public DateTime CreatedAt { get; set; }

    [JsonPropertyName("selection")]
    public HsReviewQueueSelectionSummary? Selection { get; set; }
}

public class HsReviewQueueResponseModel
{
    [JsonPropertyName("total_count")]
    public int TotalCount { get; set; }

    [JsonPropertyName("page")]
    public int Page { get; set; }

    [JsonPropertyName("page_size")]
    public int PageSize { get; set; }

    [JsonPropertyName("status_filter")]
    public string? StatusFilter { get; set; }

    [JsonPropertyName("items")]
    public List<HsReviewQueueItemModel> Items { get; set; } = new();
}



/// <summary>
/// Sent to POST /classification/request on the hs-service.
/// Maps directly to the FastAPI ClassificationRequestCreate schema.
/// </summary>
public class HsClassificationRequestModel
{
    [JsonPropertyName("nop_product_id")]
    public string NopProductId { get; set; } = string.Empty;

    [JsonPropertyName("nop_vendor_id")]
    public string? NopVendorId { get; set; }

    [JsonPropertyName("nop_store_id")]
    public string? NopStoreId { get; set; }

    [JsonPropertyName("product_name")]
    public string ProductName { get; set; } = string.Empty;

    [JsonPropertyName("product_description")]
    public string? ProductDescription { get; set; }

    [JsonPropertyName("product_category")]
    public string? ProductCategory { get; set; }

    /// <summary>
    /// Arbitrary key-value product attributes (material, weight, use-case, etc.)
    /// Serialized as a JSON object.
    /// </summary>
    [JsonPropertyName("product_attributes")]
    public Dictionary<string, object>? ProductAttributes { get; set; }

    [JsonPropertyName("requested_by")]
    public string? RequestedBy { get; set; }

    [JsonPropertyName("request_source")]
    public string RequestSource { get; set; } = "nop_onboarding";
}
