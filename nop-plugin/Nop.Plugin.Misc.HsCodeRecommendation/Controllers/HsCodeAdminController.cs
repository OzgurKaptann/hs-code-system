using Microsoft.AspNetCore.Mvc;
using Nop.Services.Security;
using Nop.Web.Framework;
using Nop.Web.Framework.Controllers;
using Nop.Web.Framework.Mvc.Filters;
using Nop.Plugin.Misc.HsCodeRecommendation.Models;
using Nop.Plugin.Misc.HsCodeRecommendation.Services;
using Nop.Plugin.Misc.HsCodeRecommendation.Settings;
using Nop.Services.Configuration;
using Nop.Core;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Controllers;

/// <summary>
/// Admin controller for the HS Code Recommendation plugin.
///
/// Endpoints:
///   GET  Configure                    — Plugin settings page
///   POST Configure                    — Save plugin settings
///   GET  ProductHsPanel/{productId}   — Render the HS panel partial (for widget injection)
///   POST RequestRecommendations       — Get fresh HS recommendations (AJAX)
///   POST ConfirmHsCode                — Confirm a code selection (AJAX)
///   GET  GetCurrentStatus/{productId} — Read current confirmed state (AJAX)
///   GET  SearchHsCodes?q=...          — Live HS code search (AJAX)
///   GET  AuditTrail/{requestId}       — Show audit trail for a request
/// </summary>
[AuthorizeAdmin]
[Area(AreaNames.Admin)]
public class HsCodeAdminController : BasePluginController
{
    private readonly IHsCodeService _hsCodeService;
    private readonly IHsRecommendationClient _client;
    private readonly ISettingService _settingService;
    private readonly IWorkContext _workContext;
    private readonly IStoreContext _storeContext;

    public HsCodeAdminController(
        IHsCodeService hsCodeService,
        IHsRecommendationClient client,
        ISettingService settingService,
        IWorkContext workContext,
        IStoreContext storeContext)
    {
        _hsCodeService = hsCodeService;
        _client = client;
        _settingService = settingService;
        _workContext = workContext;
        _storeContext = storeContext;
    }

    // ---------------------------------------------------------------
    // Plugin configuration page
    // ---------------------------------------------------------------

    [HttpGet]
    public async Task<IActionResult> Configure()
    {
        var storeId = (await _storeContext.GetCurrentStoreAsync()).Id;
        var settings = await _settingService.LoadSettingAsync<HsCodeRecommendationSettings>(storeId);
        var isHealthy = await _client.IsHealthyAsync();

        var model = new ConfigureModel
        {
            HsServiceBaseUrl = settings.HsServiceBaseUrl,
            NopIntegrationApiKey = settings.NopIntegrationApiKey,
            RequestTimeoutSeconds = settings.RequestTimeoutSeconds,
            MaxCandidates = settings.MaxCandidates,
            IsHsServiceHealthy = isHealthy,
            HsServiceStatusMessage = isHealthy
                ? "hs-service is reachable and healthy."
                : "hs-service is NOT reachable. Check that Docker Compose is running and the URL is correct.",
        };

        return View("~/Plugins/Misc.HsCodeRecommendation/Views/HsCodeAdmin/Configure.cshtml", model);
    }

    [HttpPost]
    [FormValueRequired("save")]
    public async Task<IActionResult> Configure(ConfigureModel model)
    {
        if (!ModelState.IsValid)
            return await Configure();

        var storeId = (await _storeContext.GetCurrentStoreAsync()).Id;
        var settings = await _settingService.LoadSettingAsync<HsCodeRecommendationSettings>(storeId);

        settings.HsServiceBaseUrl = model.HsServiceBaseUrl.TrimEnd('/');
        settings.NopIntegrationApiKey = model.NopIntegrationApiKey;
        settings.RequestTimeoutSeconds = model.RequestTimeoutSeconds;
        settings.MaxCandidates = model.MaxCandidates;

        await _settingService.SaveSettingAsync(settings, storeId);

        ViewBag.SaveResult = "Settings saved.";
        return await Configure();
    }

    // ---------------------------------------------------------------
    // Product HS Code panel (widget injection target)
    // ---------------------------------------------------------------

    /// <summary>
    /// Renders the HS Code panel partial for a specific product.
    /// Called by HsCodePanelViewComponent when the widget zone fires.
    /// </summary>
    [HttpGet]
    public async Task<IActionResult> ProductHsPanel(int productId)
    {
        var model = await _hsCodeService.GetPanelDataAsync(productId);
        return PartialView(
            "~/Plugins/Misc.HsCodeRecommendation/Views/HsCodeAdmin/ProductHsPanel.cshtml",
            model);
    }

    // ---------------------------------------------------------------
    // AJAX: Request recommendations
    // ---------------------------------------------------------------

    /// <summary>
    /// POST /Admin/HsCodeAdmin/RequestRecommendations
    /// Body: { nopProductId: int }
    ///
    /// Creates a classification request in hs-service and runs the engine.
    /// Returns JSON with candidates for the panel to render.
    /// </summary>
    [HttpPost]
    public async Task<IActionResult> RequestRecommendations([FromBody] RequestRecommendationsInput input)
    {
        if (input.NopProductId <= 0)
            return BadRequest(new { error = "Invalid product ID." });

        var customer = await _workContext.GetCurrentCustomerAsync();
        var requestedBy = customer.Email ?? customer.Username;

        var model = await _hsCodeService.RequestRecommendationsAsync(
            input.NopProductId, requestedBy);

        return Json(new
        {
            success = model.IsHsServiceAvailable,
            error = model.ServiceStatusMessage,
            classificationRequestId = model.ClassificationRequestId,
            recommendationStatus = model.RecommendationStatus,
            candidates = model.Candidates.Select(c => new
            {
                predictionId = c.PredictionId,
                hsCode = c.HsCode,
                description = c.Description,
                rank = c.Rank,
                score = c.Score,
                scorePercent = c.ScorePercent,
                confidenceLabel = c.ConfidenceLabel,
                confidenceBadgeClass = c.ConfidenceBadgeClass,
                explanation = c.Explanation,
                isLlmAssisted = c.IsLlmAssisted,
            }),
        });
    }

    // ---------------------------------------------------------------
    // AJAX: Confirm HS code
    // ---------------------------------------------------------------

    /// <summary>
    /// POST /Admin/HsCodeAdmin/ConfirmHsCode
    /// Body: ConfirmHsCodeInput JSON
    ///
    /// Confirms the selected HS code:
    ///   1. Records in hs-service (audit trail)
    ///   2. Writes to nopCommerce extension table
    ///   3. Signals hs-service mark-synced (async)
    /// </summary>
    [HttpPost]
    public async Task<IActionResult> ConfirmHsCode([FromBody] ConfirmHsCodeInput input)
    {
        if (input.NopProductId <= 0 || string.IsNullOrWhiteSpace(input.SelectedHsCode))
            return BadRequest(new { error = "Product ID and HS code are required." });

        if (input.ClassificationRequestId == Guid.Empty)
            return BadRequest(new { error = "A classification request ID is required." });

        var validSelectionTypes = new[] { "accepted_recommendation", "manual_override", "bulk_import" };
        if (!validSelectionTypes.Contains(input.SelectionType))
            return BadRequest(new { error = "Invalid selection type." });

        var customer = await _workContext.GetCurrentCustomerAsync();
        var confirmedBy = customer.Email ?? customer.Username;

        var (success, errorMessage) = await _hsCodeService.ConfirmHsCodeAsync(
            nopProductId: input.NopProductId,
            classificationRequestId: input.ClassificationRequestId,
            selectedHsCode: input.SelectedHsCode.Trim(),
            acceptedPredictionId: input.AcceptedPredictionId,
            selectionType: input.SelectionType,
            confirmedBy: confirmedBy,
            note: input.Note?.Trim());

        if (!success)
            return Json(new { success = false, error = errorMessage });

        return Json(new
        {
            success = true,
            hsCode = input.SelectedHsCode.Trim(),
            confirmedBy,
            confirmedAt = DateTime.UtcNow,
        });
    }

    // ---------------------------------------------------------------
    // AJAX: Get current confirmed status
    // ---------------------------------------------------------------

    /// <summary>
    /// GET /Admin/HsCodeAdmin/GetCurrentStatus?productId=123
    ///
    /// Returns the current confirmed HS code for a product.
    /// Used to refresh the panel header without a full page reload.
    /// </summary>
    [HttpGet]
    public async Task<IActionResult> GetCurrentStatus(int productId)
    {
        var model = await _hsCodeService.GetPanelDataAsync(productId);
        return Json(new
        {
            hasConfirmedCode = model.HasConfirmedCode,
            confirmedHsCode = model.ConfirmedHsCode,
            confirmedBy = model.ConfirmedBy,
            confirmedAt = model.ConfirmedAtUtc,
            selectionType = model.SelectionTypeBadge,
            syncStatus = model.SyncStatusBadge,
            isHsServiceAvailable = model.IsHsServiceAvailable,
        });
    }

    // ---------------------------------------------------------------
    // AJAX: HS code search
    // ---------------------------------------------------------------

    /// <summary>
    /// GET /Admin/HsCodeAdmin/SearchHsCodes?q=...
    ///
    /// Proxies to hs-service /hs/search.
    /// Used by the manual override search input in the panel.
    /// </summary>
    [HttpGet]
    public async Task<IActionResult> SearchHsCodes(string q, int limit = 20)
    {
        if (string.IsNullOrWhiteSpace(q) || q.Length < 2)
            return Json(new { results = Array.Empty<object>() });

        var results = await _client.SearchHsCodesAsync(q, limit: limit);
        return Json(results);
    }

    // ---------------------------------------------------------------
    // Audit trail view
    // ---------------------------------------------------------------

    /// <summary>
    /// GET /Admin/HsCodeAdmin/AuditTrail/{requestId}
    ///
    /// Shows the full classification audit trail for a request.
    /// </summary>
    [HttpGet]
    public async Task<IActionResult> AuditTrail(Guid requestId)
    {
        var trail = await _hsCodeService.GetAuditTrailAsync(requestId);
        if (trail is null)
        {
            ViewBag.ErrorMessage = "Audit trail not found or hs-service is unavailable.";
            return View("~/Plugins/Misc.HsCodeRecommendation/Views/HsCodeAdmin/AuditTrail.cshtml", null);
        }

        return View("~/Plugins/Misc.HsCodeRecommendation/Views/HsCodeAdmin/AuditTrail.cshtml", trail);
    }
}

// ---------------------------------------------------------------
// Input models (AJAX request bodies)
// ---------------------------------------------------------------

public class RequestRecommendationsInput
{
    public int NopProductId { get; set; }
}

public class ConfirmHsCodeInput
{
    public int NopProductId { get; set; }
    public Guid ClassificationRequestId { get; set; }
    public string SelectedHsCode { get; set; } = string.Empty;
    public Guid? AcceptedPredictionId { get; set; }

    /// <summary>accepted_recommendation | manual_override | bulk_import</summary>
    public string SelectionType { get; set; } = "accepted_recommendation";

    public string? Note { get; set; }
}

/// <summary>
/// View model for the plugin Configure page.
/// </summary>
public class ConfigureModel
{
    public string HsServiceBaseUrl { get; set; } = string.Empty;
    public string NopIntegrationApiKey { get; set; } = string.Empty;
    public int RequestTimeoutSeconds { get; set; } = 10;
    public int MaxCandidates { get; set; } = 5;
    public bool IsHsServiceHealthy { get; set; }
    public string? HsServiceStatusMessage { get; set; }
}
