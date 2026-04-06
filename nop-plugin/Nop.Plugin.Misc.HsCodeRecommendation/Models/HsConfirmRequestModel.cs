using System.Text.Json.Serialization;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Models;

/// <summary>
/// Sent to POST /classification/{id}/confirm on the hs-service.
/// Maps directly to the FastAPI ConfirmSelectionRequest schema.
/// </summary>
public class HsConfirmRequestModel
{
    [JsonPropertyName("selected_hs_code")]
    public string SelectedHsCode { get; set; } = string.Empty;

    /// <summary>
    /// Set if user accepted a system recommendation.
    /// NULL for manual override.
    /// </summary>
    [JsonPropertyName("accepted_prediction_id")]
    public Guid? AcceptedPredictionId { get; set; }

    /// <summary>
    /// accepted_recommendation | manual_override | bulk_import
    /// </summary>
    [JsonPropertyName("selection_type")]
    public string SelectionType { get; set; } = string.Empty;

    [JsonPropertyName("confirmed_by")]
    public string? ConfirmedBy { get; set; }

    [JsonPropertyName("confirmation_note")]
    public string? ConfirmationNote { get; set; }
}

/// <summary>
/// Response from POST /classification/{id}/confirm.
/// </summary>
public class HsConfirmResponseModel
{
    [JsonPropertyName("classification_request_id")]
    public Guid ClassificationRequestId { get; set; }

    [JsonPropertyName("selected_hs_code")]
    public string SelectedHsCode { get; set; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty;

    [JsonPropertyName("confirmed_by")]
    public string? ConfirmedBy { get; set; }

    [JsonPropertyName("confirmed_at")]
    public DateTime ConfirmedAt { get; set; }
}
