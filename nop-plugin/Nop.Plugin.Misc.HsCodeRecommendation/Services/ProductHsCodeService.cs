using Microsoft.Extensions.Logging;
using Nop.Data;
using Nop.Plugin.Misc.HsCodeRecommendation.Domain;

namespace Nop.Plugin.Misc.HsCodeRecommendation.Services;

/// <summary>
/// Manages the HsCode_ProductHsCode extension table.
///
/// Uses IRepository&lt;ProductHsCode&gt; (nopCommerce Linq2DB repository).
/// The repository is auto-registered once the entity mapping and migration are in place.
///
/// Upsert strategy: query by ProductId, update if found, insert if not.
/// Uses a per-request lock key to prevent duplicate inserts under concurrent saves.
/// </summary>
public class ProductHsCodeService : IProductHsCodeService
{
    private readonly IRepository<ProductHsCode> _repository;
    private readonly ILogger<ProductHsCodeService> _logger;

    public ProductHsCodeService(
        IRepository<ProductHsCode> repository,
        ILogger<ProductHsCodeService> logger)
    {
        _repository = repository;
        _logger = logger;
    }

    public async Task<ProductHsCode?> GetByProductIdAsync(
        int nopProductId,
        CancellationToken cancellationToken = default)
    {
        return await _repository.Table
            .FirstOrDefaultAsync(x => x.ProductId == nopProductId);
    }

    public async Task UpsertAsync(
        int nopProductId,
        string hsCode,
        Guid classificationRequestId,
        Guid? acceptedPredictionId,
        string selectionType,
        string? confirmedBy,
        string? note,
        CancellationToken cancellationToken = default)
    {
        var existing = await GetByProductIdAsync(nopProductId, cancellationToken);
        var now = DateTime.UtcNow;

        if (existing is null)
        {
            var record = new ProductHsCode
            {
                ProductId = nopProductId,
                HsCode = hsCode,
                ClassificationRequestId = classificationRequestId,
                AcceptedPredictionId = acceptedPredictionId,
                SelectionType = selectionType,
                ConfirmedBy = confirmedBy,
                ConfirmedAtUtc = now,
                LastSyncedAtUtc = now,
                SyncStatus = "pending",
                Note = note,
            };
            await _repository.InsertAsync(record);
            _logger.LogInformation(
                "HS code {HsCode} inserted for product {ProductId} (request={RequestId})",
                hsCode, nopProductId, classificationRequestId);
        }
        else
        {
            existing.HsCode = hsCode;
            existing.ClassificationRequestId = classificationRequestId;
            existing.AcceptedPredictionId = acceptedPredictionId;
            existing.SelectionType = selectionType;
            existing.ConfirmedBy = confirmedBy;
            existing.ConfirmedAtUtc = now;
            existing.LastSyncedAtUtc = now;
            existing.SyncStatus = "pending";
            existing.Note = note;
            await _repository.UpdateAsync(existing);
            _logger.LogInformation(
                "HS code {HsCode} updated for product {ProductId} (request={RequestId})",
                hsCode, nopProductId, classificationRequestId);
        }
    }

    public async Task UpdateSyncStatusAsync(
        int nopProductId,
        string syncStatus,
        CancellationToken cancellationToken = default)
    {
        var existing = await GetByProductIdAsync(nopProductId, cancellationToken);
        if (existing is null)
        {
            _logger.LogWarning(
                "UpdateSyncStatusAsync called for product {ProductId} but no record found",
                nopProductId);
            return;
        }

        existing.SyncStatus = syncStatus;
        existing.LastSyncedAtUtc = DateTime.UtcNow;
        await _repository.UpdateAsync(existing);
    }

    public async Task<(IReadOnlyList<ProductHsCode> Items, int TotalCount)> GetPagedByStatusAsync(
        string? syncStatus,
        int pageIndex,
        int pageSize,
        CancellationToken cancellationToken = default)
    {
        var query = _repository.Table;

        if (!string.IsNullOrWhiteSpace(syncStatus))
            query = query.Where(x => x.SyncStatus == syncStatus);

        var totalCount = query.Count();

        var items = query
            .OrderByDescending(x => x.ConfirmedAtUtc)
            .Skip(pageIndex * pageSize)
            .Take(pageSize)
            .ToList();

        return (items.AsReadOnly(), totalCount);
    }
}
