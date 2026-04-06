using FluentMigrator.Builders.Create.Table;
using Nop.Data.Mapping.Builders;
using Nop.Plugin.Misc.HsCodeRecommendation.Domain;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Data.Mapping;

/// <summary>
/// Linq2DB / FluentMigrator entity mapping for ProductHsCode.
///
/// This class serves two purposes:
///   1. Informs the nopCommerce data layer (Linq2DB) how to map the entity
///      at runtime — enabling IRepository&lt;ProductHsCode&gt; to work correctly.
///   2. Describes the schema for INopDataProvider.CreateTableAsync&lt;T&gt;().
///
/// Table name: HsCode_ProductHsCode
/// (prefixed with "HsCode_" to avoid collisions with nopCommerce core tables)
/// </summary>
public class ProductHsCodeMap : NopEntityBuilder<ProductHsCode>
{
    public override void MapEntity(CreateTableExpressionBuilder table)
    {
        table
            .WithColumn(nameof(ProductHsCode.ProductId))
                .AsInt32().NotNullable()
            .WithColumn(nameof(ProductHsCode.HsCode))
                .AsString(20).NotNullable()
            .WithColumn(nameof(ProductHsCode.ClassificationRequestId))
                .AsGuid().NotNullable()
            .WithColumn(nameof(ProductHsCode.AcceptedPredictionId))
                .AsGuid().Nullable()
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
    }
}
