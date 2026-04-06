"""
Import all models here so Alembic can discover them automatically.
"""

from app.models.base import Base  # noqa: F401
from app.models.hs_taxonomy import HsNode, HsKeyword, HsExample  # noqa: F401
from app.models.classification import (  # noqa: F401
    ProductClassificationRequest,
    ProductHsPrediction,
    ProductHsSelection,
)
from app.models.feedback import HsFeedbackLog  # noqa: F401
from app.models.integration import IntegrationSyncLog, ClassificationAuditEvent  # noqa: F401
