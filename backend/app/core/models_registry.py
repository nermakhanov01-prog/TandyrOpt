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
from app.domains.orders.models import Order, OrderItem, OrderRevision, OrderStatusHistory
from app.domains.pricing.models import CustomerPrice, OrderQuote, PriceList, PriceListItem
from app.domains.production.models import (
    InventoryMovement,
    ProductionBatch,
    ProductionPlan,
    ProductionPlanItem,
    ProductionPlanOrderLink,
    ProductionShift,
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
    "CustomerPrice",
    "IdempotencyKey",
    "InventoryMovement",
    "Order",
    "OrderItem",
    "OrderQuote",
    "OrderRevision",
    "OrderStatusHistory",
    "PriceList",
    "PriceListItem",
    "Product",
    "ProductCategory",
    "ProductionBatch",
    "ProductionPlan",
    "ProductionPlanItem",
    "ProductionPlanOrderLink",
    "ProductionShift",
    "Tenant",
    "TenantMembership",
    "TenantSettings",
    "User",
]
