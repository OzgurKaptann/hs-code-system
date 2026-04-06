using Microsoft.Extensions.DependencyInjection;
using Nop.Core.Configuration;
using Nop.Core.Infrastructure;
using Nop.Plugin.Misc.HsCodeRecommendation.Services;
using Nop.Plugin.Misc.HsCodeRecommendation.Settings;
using Nop.Services.Configuration;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Infrastructure;

/// <summary>
/// Registers plugin services into the nopCommerce DI container.
///
/// Registration order:
///   1. HsCodeRecommendationSettings (loaded from ISettingService at runtime)
///   2. IHsRecommendationClient / HsRecommendationClient (typed HttpClient)
///   3. IProductHsCodeService / ProductHsCodeService (extension table access)
///   4. IHsCodeService / HsCodeService (orchestrator)
///
/// IRepository&lt;ProductHsCode&gt; is auto-registered by nopCommerce when the
/// entity mapping (ProductHsCodeMap) is discovered — no explicit registration needed.
/// </summary>
public class DependencyRegistrar : IDependencyRegistrar
{
    public void Register(IServiceCollection services, ITypeFinder typeFinder)
    {
        // Settings: resolved from ISettingService at request time.
        // Using a factory so the settings are read after install has seeded defaults.
        services.AddScoped<HsCodeRecommendationSettings>(provider =>
        {
            var settingService = provider.GetRequiredService<ISettingService>();
            // storeId=0 returns the shared/default setting across all stores
            return settingService.LoadSettingAsync<HsCodeRecommendationSettings>(0)
                .GetAwaiter().GetResult();
        });

        // Typed HttpClient for hs-service.
        // BaseAddress and timeout are configured from settings at registration time.
        // If settings change, the next DI scope will pick up the updated values
        // because HsCodeRecommendationSettings is registered as Scoped.
        services.AddHttpClient<IHsRecommendationClient, HsRecommendationClient>(
            (provider, client) =>
            {
                var settings = provider.GetRequiredService<HsCodeRecommendationSettings>();
                client.BaseAddress = new Uri(settings.HsServiceBaseUrl.TrimEnd('/') + "/");
                client.Timeout = TimeSpan.FromSeconds(settings.RequestTimeoutSeconds);
                client.DefaultRequestHeaders.Add("Accept", "application/json");
            });

        // Extension table service
        services.AddScoped<IProductHsCodeService, ProductHsCodeService>();

        // Orchestration service
        services.AddScoped<IHsCodeService, HsCodeService>();
    }

    /// <summary>
    /// Order=3 runs after nopCommerce core services (order 1-2).
    /// </summary>
    public int Order => 3;
}
