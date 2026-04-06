using System.Text.Json.Serialization;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Models;

/// <summary>
/// Response from POST /classification/{id}/recommend on the hs-service.
/// Maps directly to the FastAPI RecommendationResponse schema.
/// </summary>
public class HsRecommendationResponseModel
{
    [JsonPropertyName("classification_request_id")]
    public Guid ClassificationRequestId { get; set; }

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty;

    [JsonPropertyName("product_name")]
    public string ProductName { get; set; } = string.Empty;

    [JsonPropertyName("candidates")]
    public List<HsPredictionItemModel> Candidates { get; set; } = new();

    [JsonPropertyName("engine_version")]
    public string EngineVersion { get; set; } = string.Empty;

    [JsonPropertyName("generated_at")]
    public DateTime GeneratedAt { get; set; }
}

public class HsPredictionItemModel
{
    [JsonPropertyName("prediction_id")]
    public Guid PredictionId { get; set; }

    [JsonPropertyName("hs_code")]
    public string HsCode { get; set; } = string.Empty;

    [JsonPropertyName("description")]
    public string Description { get; set; } = string.Empty;

    [JsonPropertyName("rank")]
    public int Rank { get; set; }

    [JsonPropertyName("score")]
    public double Score { get; set; }

    [JsonPropertyName("confidence_label")]
    public string ConfidenceLabel { get; set; } = string.Empty;

    [JsonPropertyName("method")]
    public string Method { get; set; } = string.Empty;

    [JsonPropertyName("explanation")]
    public string? Explanation { get; set; }

    [JsonPropertyName("is_llm_assisted")]
    public bool IsLlmAssisted { get; set; }
}

/// <summary>
/// Used when displaying HS search results in the nopCommerce admin panel.
/// </summary>
public class HsSearchResultModel
{
    [JsonPropertyName("query")]
    public string Query { get; set; } = string.Empty;

    [JsonPropertyName("results")]
    public List<HsNodeModel> Results { get; set; } = new();

    [JsonPropertyName("total")]
    public int Total { get; set; }
}

public class HsNodeModel
{
    [JsonPropertyName("id")]
    public Guid Id { get; set; }

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("description")]
    public string Description { get; set; } = string.Empty;

    [JsonPropertyName("level")]
    public int Level { get; set; }

    [JsonPropertyName("is_leaf")]
    public bool IsLeaf { get; set; }
}
