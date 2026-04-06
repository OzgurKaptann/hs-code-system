using Nop.Core.Configuration;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Settings;

/// <summary>
/// Plugin settings stored in the nopCommerce settings store (nop_setting table).
/// Injected via ISettingService — editable from the plugin Configure page.
/// </summary>
public class HsCodeRecommendationSettings : ISettings
{
    /// <summary>
    /// Base URL of the hs-service FastAPI instance.
    /// Example: http://localhost:8000
    /// Must NOT have a trailing slash.
    /// </summary>
    public string HsServiceBaseUrl { get; set; } = "http://localhost:8000";

    /// <summary>
    /// API key sent with all calls to hs-service integration endpoints.
    /// Must match NOP_INTEGRATION_API_KEY in hs-service environment.
    /// </summary>
    public string NopIntegrationApiKey { get; set; } = "nop-dev-key";

    /// <summary>
    /// Per-request timeout in seconds for outbound hs-service HTTP calls.
    /// Keeps nopCommerce admin UI responsive when hs-service is slow.
    /// </summary>
    public int RequestTimeoutSeconds { get; set; } = 10;

    /// <summary>
    /// Number of HS code candidates to request per classification.
    /// </summary>
    public int MaxCandidates { get; set; } = 5;
}
