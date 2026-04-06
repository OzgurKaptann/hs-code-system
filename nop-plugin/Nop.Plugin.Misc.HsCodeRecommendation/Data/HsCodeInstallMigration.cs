using FluentMigrator;
using Nop.Data.Migrations;
using Nop.Plugin.Misc.HsCodeRecommendation.Domain;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Data;

/// <summary>
/// FluentMigrator migration that creates (Up) and drops (Down)
/// the HsCode_ProductHsCode extension table.
///
/// nopCommerce discovers this migration automatically via reflection
/// when the plugin assembly is loaded. The migration runs during
/// plugin install (Up) and plugin uninstall/reverse (Down).
///
/// Version string format required by nopCommerce: "YYYY/MM/DD HH:mm:ss:N"
/// The last segment (N) disambiguates multiple migrations in the same assembly.
/// </summary>
[NopMigration(
    "2026/04/06 12:00:00:1",
    "HsCodeRecommendation: create ProductHsCode extension table",
    MigrationProcessType.Installation)]
public class HsCodeInstallMigration : AutoReversingMigration
{
    public override void Up()
    {
        // Guard: skip if already created (e.g. reinstall without prior uninstall)
        if (Schema.Table("HsCode_ProductHsCode").Exists())
            return;

        Create.Table("HsCode_ProductHsCode")
            // nopCommerce BaseEntity uses an int identity PK named "Id"
            .WithColumn(nameof(ProductHsCode.Id))
                .AsInt32().PrimaryKey().Identity().NotNullable()
            .WithColumn(nameof(ProductHsCode.ProductId))
                .AsInt32().NotNullable()
            .WithColumn(nameof(ProductHsCode.HsCode))
                .AsString(20).NotNullable()
            .WithColumn(nameof(ProductHsCode.ClassificationRequestId))
                .AsCustom("uniqueidentifier").NotNullable()
            .WithColumn(nameof(ProductHsCode.AcceptedPredictionId))
                .AsCustom("uniqueidentifier").Nullable()
            .WithColumn(nameof(ProductHsCode.SelectionType))
                .AsString(50).NotNullable()
            .WithColumn(nameof(ProductHsCode.ConfirmedBy))
                .AsString(200).Nullable()
            .WithColumn(nameof(ProductHsCode.ConfirmedAtUtc))
                .AsDateTime2().NotNullable()
            .WithColumn(nameof(ProductHsCode.LastSyncedAtUtc))
                .AsDateTime2().Nullable()
            .WithColumn(nameof(ProductHsCode.SyncStatus))
                .AsString(20).NotNullable().WithDefaultValue("pending")
            .WithColumn(nameof(ProductHsCode.Note))
                .AsString(1000).Nullable();

        // One confirmed HS code per product — upsert pattern enforces this uniqueness.
        Create.Index("IX_HsCode_ProductHsCode_ProductId")
            .OnTable("HsCode_ProductHsCode")
            .OnColumn(nameof(ProductHsCode.ProductId))
            .Unique();
    }
}
