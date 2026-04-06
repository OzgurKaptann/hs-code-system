using Microsoft.AspNetCore.Mvc;
using Nop.Web.Framework.Components;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Components;

/// <summary>
/// ViewComponent that renders the HS Code panel into the nopCommerce product edit page.
///
/// Registered via HsCodeRecommendationPlugin.GetWidgetViewComponentName().
/// The widget zone name is "admin_product_details_block" (nopCommerce admin).
///
/// The component reads the productId from additionalData passed by the widget zone.
/// It renders a loading container that the plugin JS fills via an async AJAX call
/// to /Admin/HsCodeAdmin/ProductHsPanel/{productId} — keeping the page load fast
/// even when hs-service is slow.
///
/// NOTE: Verify the exact admin widget zone name for your nopCommerce version
/// in Views/Admin/Product/Edit.cshtml or by checking AdminWidgetZones class.
/// Common zone in nopCommerce 4.60-4.70: "admin_product_details_block"
/// </summary>
[ViewComponent(Name = "HsCodePanel")]
public class HsCodePanelViewComponent : NopViewComponent
{
    public IViewComponentResult Invoke(string widgetZone, object? additionalData)
    {
        // additionalData from the product edit page widget zone contains the product ID.
        // nopCommerce passes it as an int or string depending on the zone.
        var productId = 0;

        if (additionalData is int intId)
        {
            productId = intId;
        }
        else if (additionalData is string strId && int.TryParse(strId, out var parsed))
        {
            productId = parsed;
        }

        if (productId <= 0)
        {
            // Cannot inject panel without a valid product ID.
            // This happens on the "create new product" page — panel is not shown.
            return Content(string.Empty);
        }

        // Pass the product ID as a simple integer to the partial view.
        // The actual panel data is loaded asynchronously via AJAX by the panel JS.
        return View(
            "~/Plugins/Misc.HsCodeRecommendation/Views/HsCodeAdmin/ProductHsPanelWidget.cshtml",
            productId);
    }
}
