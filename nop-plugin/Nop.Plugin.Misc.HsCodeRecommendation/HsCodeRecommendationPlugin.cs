using Nop.Core;
using Nop.Services.Cms;
using Nop.Services.Plugins;
using Nop.Web.Framework.Infrastructure;
using Nop.Plugin.Misc.HsCodeRecommendation.Components;
using Nop.Plugin.Misc.HsCodeRecommendation.Settings;
using Nop.Services.Configuration;

namespace Nop.Plugin.Misc.HsCodeRecommendation;

/// <summary>
/// nopCommerce plugin entry point.
///
/// Implements IWidgetPlugin to inject the HS Code panel into the product edit admin page.
///
/// RESPONSIBILITIES:
///   - InstallAsync: run FluentMigrator migration (creates HsCode_ProductHsCode table),
///     seed default plugin settings
///   - UninstallAsync: run down migration (drops table), clean up settings
///   - GetWidgetZones: declare where to inject the HS panel
///   - GetWidgetViewComponentName: map zone → ViewComponent
///
/// WHAT THIS PLUGIN DOES NOT DO:
///   - Contain classification logic (lives in hs-service)
///   - Make HS code decisions (HsCodeService is a coordinator, not a classifier)
///   - Store HS taxonomy (lives in hs-service PostgreSQL)
/// </summary>
public class HsCodeRecommendationPlugin : BasePlugin, IWidgetPlugin
{
    private readonly IWebHelper _webHelper;
    private readonly ISettingService _settingService;

    // Admin widget zone where the HS Code panel is injected.
    // This is the zone inside the product edit page "Product info" panel.
    // Verify this zone name against your nopCommerce 4.70 installation:
    //   src/Presentation/Nop.Web/Areas/Admin/Views/Product/Edit.cshtml
    // or check the AdminWidgetZones class.
    // Common zone in nopCommerce 4.60-4.70:
    //   "admin_product_details_block" injects AFTER the basic product info block.
    private const string ProductEditWidgetZone = "admin_product_details_block";

    public HsCodeRecommendationPlugin(
        IWebHelper webHelper,
        ISettingService settingService)
    {
        _webHelper = webHelper;
        _settingService = settingService;
    }

    // ---------------------------------------------------------------
    // Install / Uninstall
    // ---------------------------------------------------------------

    /// <summary>
    /// Called when the plugin is installed from the nopCommerce admin plugins page.
    ///
    /// The FluentMigrator migration (HsCodeInstallMigration) is automatically
    /// discovered and run by nopCommerce's migration runner when the plugin
    /// assembly is first loaded. This method seeds the default settings.
    ///
    /// If the table already exists (reinstall), the migration is a no-op
    /// because of the Schema.Table().Exists() guard in HsCodeInstallMigration.Up().
    /// </summary>
    public override async Task InstallAsync()
    {
        // Seed default settings (storeId=0 = shared across all stores)
        await _settingService.SaveSettingAsync(new HsCodeRecommendationSettings
        {
            HsServiceBaseUrl = "http://localhost:8000",
            NopIntegrationApiKey = "nop-dev-key",
            RequestTimeoutSeconds = 10,
            MaxCandidates = 5,
        });

        await base.InstallAsync();
    }

    /// <summary>
    /// Called when the plugin is uninstalled from the nopCommerce admin plugins page.
    ///
    /// The FluentMigrator AutoReversingMigration handles dropping the table
    /// via the migration runner's down path.
    /// </summary>
    public override async Task UninstallAsync()
    {
        await _settingService.DeleteSettingAsync<HsCodeRecommendationSettings>();
        await base.UninstallAsync();
    }

    // ---------------------------------------------------------------
    // Widget plugin
    // ---------------------------------------------------------------

    /// <summary>
    /// Returns the admin widget zones where the HS Code panel should be injected.
    /// </summary>
    public Task<IList<string>> GetWidgetZonesAsync()
    {
        return Task.FromResult<IList<string>>(new List<string>
        {
            ProductEditWidgetZone,
        });
    }

    /// <summary>
    /// Maps a widget zone to a ViewComponent name.
    /// </summary>
    public string GetWidgetViewComponentName(string widgetZone)
    {
        // The ViewComponent is named "HsCodePanel" — see HsCodePanelViewComponent.
        return "HsCodePanel";
    }

    // ---------------------------------------------------------------
    // Configuration page URL
    // ---------------------------------------------------------------

    /// <summary>
    /// URL for the plugin's settings page.
    /// Shown in the nopCommerce plugins list.
    /// </summary>
    public override string GetConfigurationPageUrl()
    {
        return $"{_webHelper.GetStoreLocation()}Admin/HsCodeAdmin/Configure";
    }
}
