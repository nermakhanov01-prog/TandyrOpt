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
from app.domains.dispatch.models import (
    Delivery,
    DeliveryItem,
    Dispatch,
    DispatchItem,
    Driver,
    Route,
    RouteStop,
    Vehicle,
)
from app.domains.finance.models import (
    CashCollection,
    CashHandover,
    FinancialLedgerEntry,
    Payment,
    PaymentAllocation,
)
from app.domains.notifications.models import Notification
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
from app.domains.returns.models import ReturnItem, ReturnRecord
from app.domains.tenants.models import Tenant, TenantSettings

__all__ = [
    "AuditLog",
    "BackgroundJob",
    "CashCollection",
    "CashHandover",
    "Customer",
    "CustomerAccessToken",
    "CustomerCreditSettings",
    "CustomerGroup",
    "CustomerLocation",
    "CustomerPrice",
    "Delivery",
    "DeliveryItem",
    "Dispatch",
    "DispatchItem",
    "Driver",
    "FinancialLedgerEntry",
    "IdempotencyKey",
    "InventoryMovement",
    "Notification",
    "Order",
    "OrderItem",
    "OrderQuote",
    "OrderRevision",
    "OrderStatusHistory",
    "Payment",
    "PaymentAllocation",
    "PriceList",
    "PriceListItem",
    "Product",
    "ProductCategory",
    "ProductionBatch",
    "ProductionPlan",
    "ProductionPlanItem",
    "ProductionPlanOrderLink",
    "ProductionShift",
    "ReturnItem",
    "ReturnRecord",
    "Route",
    "RouteStop",
    "Tenant",
    "TenantMembership",
    "TenantSettings",
    "User",
    "Vehicle",
]
