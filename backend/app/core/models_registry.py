"""Import all SQLAlchemy models here so Base.metadata is complete for Alembic."""

from app.core.models import BackgroundJob, IdempotencyKey
from app.domains.audit.models import AuditLog
from app.domains.auth.models import TenantMembership, User
from app.domains.customers.models import (
    Customer,
    CustomerAccessToken,
    CustomerCreditSettings,
    CustomerGroup,
    CustomerLocation,
)
from app.domains.products.models import Product, ProductCategory
from app.domains.tenants.models import Tenant, TenantSettings

__all__ = [
    "AuditLog",
    "BackgroundJob",
    "Customer",
    "CustomerAccessToken",
    "CustomerCreditSettings",
    "CustomerGroup",
    "CustomerLocation",
    "IdempotencyKey",
    "Product",
    "ProductCategory",
    "Tenant",
    "TenantMembership",
    "TenantSettings",
    "User",
]
