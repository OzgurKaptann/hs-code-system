using Microsoft.AspNetCore.Mvc;
using Nop.Web.Framework;
using Nop.Web.Framework.Controllers;
using Nop.Web.Framework.Mvc.Filters;
using Nop.Plugin.Misc.HsCodeRecommendation.Models;
using Nop.Plugin.Misc.HsCodeRecommendation.Services;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Controllers;

/// <summary>
/// Admin controller for the HS Review Queue.
///
/// Provides a dedicated admin page where operators can:
///   - See all products with pending/recommended/failed classification states
///   - Filter by status, page through results
///   - Navigate to individual product edit pages for review
///   - See sync health at a glance
///
/// Data source: hs-service review-queue API + nopCommerce extension table.
/// This controller does not perform classifications — it only reads state.
/// </summary>
[AuthorizeAdmin]
[Area(AreaNames.Admin)]
public class HsReviewQueueController : BasePluginController
{
    private readonly IHsRecommendationClient _client;
    private readonly IProductHsCodeService _productHsCodeService;

    public HsReviewQueueController(
        IHsRecommendationClient client,
        IProductHsCodeService productHsCodeService)
    {
        _client = client;
        _productHsCodeService = productHsCodeService;
    }

    /// <summary>
    /// GET /Admin/HsReviewQueue/Index
    ///
    /// Renders the review queue page with a table of products needing HS code attention.
    /// Supports status filter and pagination via query string.
    /// </summary>
    [HttpGet]
    public async Task<IActionResult> Index(
        string? statusFilter = "unconfirmed",
        int pageIndex = 0,
        int pageSize = 20)
    {
        var model = new HsReviewQueueModel
        {
            StatusFilter = statusFilter,
            PageIndex = pageIndex,
            PageSize = pageSize,
        };

        try
        {
            var queueResponse = await _client.GetReviewQueueAsync(
                statusFilter: statusFilter,
                page: pageIndex + 1, // hs-service is 1-indexed
                pageSize: pageSize);

            model.IsHsServiceAvailable = true;
            model.TotalCount = queueResponse.TotalCount;

            // Overlay nopCommerce-side sync state onto each row
            foreach (var item in queueResponse.Items)
            {
                int.TryParse(item.NopProductId, out var productId);
                ProductHsCode? localRecord = productId > 0
                    ? await _productHsCodeService.GetByProductIdAsync(productId)
                    : null;

                model.Items.Add(new HsReviewQueueRowModel
                {
                    ClassificationRequestId = item.ClassificationRequestId,
                    NopProductId = item.NopProductId,
                    NopVendorId = item.NopVendorId,
                    ProductName = item.ProductName,
                    Status = item.Status,
                    CandidateCount = item.CandidateCount,
                    TopHsCode = item.TopHsCode,
                    TopConfidence = item.TopConfidence,
                    RequestedBy = item.RequestedBy,
                    RequestSource = item.RequestSource,
                    CreatedAt = item.CreatedAt,
                    ConfirmedHsCode = item.Selection?.HsCode,
                    ConfirmedSelectionType = item.Selection?.SelectionType,
                    ConfirmedBy = item.Selection?.ConfirmedBy,
                    ConfirmedAt = item.Selection?.ConfirmedAt,
                    HasLocalRecord = localRecord is not null,
                    LocalSyncStatus = localRecord?.SyncStatus,
                });
            }
        }
        catch (Exception ex)
        {
            model.IsHsServiceAvailable = false;
            model.ServiceStatusMessage = "hs-service is unavailable. Cannot load review queue. " +
                                          $"Error: {ex.Message}";
        }

        return View("~/Plugins/Misc.HsCodeRecommendation/Views/HsReviewQueue/Index.cshtml", model);
    }

    /// <summary>
    /// POST /Admin/HsReviewQueue/Index (filter form submit)
    /// Redirects to GET with updated filter parameters.
    /// </summary>
    [HttpPost]
    [FormValueRequired("apply-filter")]
    public IActionResult Index(HsReviewQueueFilterModel filter)
    {
        return RedirectToAction(nameof(Index), new
        {
            statusFilter = filter.StatusFilter,
            pageIndex = 0,
            pageSize = filter.PageSize,
        });
    }
}
