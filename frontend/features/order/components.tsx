"use client";

import React from "react";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  ChefHat,
  ClipboardList,
  CreditCard,
  MapPin,
  Minus,
  Plus,
  RotateCcw,
  ShoppingBag,
  Truck,
} from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { useLabel } from "@/components/ui";
import { useLocale } from "@/lib/i18n";
import type {
  CustomerCatalogCategory,
  CustomerCatalogProduct,
  CustomerLocation,
  CustomerOrder,
  CustomerSession,
  PreviousOrderResponse,
  QuoteResponse,
} from "@/types/api";
import type { OrderStep } from "./orderState";

export function formatMoney(amount: string | number | null | undefined): string {
  const num = Number(amount ?? 0);
  return `${num.toLocaleString("ru-RU", { minimumFractionDigits: 0, maximumFractionDigits: 2 })} ₸`;
}

export function formatShortDate(isoDate: string, locale: "ru" | "kk"): string {
  try {
    const dt = new Date(`${isoDate}T00:00:00`);
    return dt.toLocaleDateString(locale === "kk" ? "kk-KZ" : "ru-RU", {
      weekday: "short",
      day: "numeric",
      month: "short",
    });
  } catch {
    return isoDate;
  }
}

// 1. OrderHeader
export function OrderHeader({
  session,
  viewMode,
  onToggleView,
  ordersCount,
}: {
  session: CustomerSession;
  viewMode: "new" | "history";
  onToggleView: (mode: "new" | "history") => void;
  ordersCount: number;
}) {
  const { t } = useLocale();
  return (
    <header className="sticky top-0 z-20 border-b border-cream-300 bg-cream-50/95 backdrop-blur">
      <div className="mx-auto flex max-w-3xl items-center justify-between gap-2 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-amberbrand-500 text-white shadow-sm">
            <ChefHat className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-extrabold text-espresso-950">
              {session.tenant_name}
            </div>
            <div className="truncate text-xs text-espresso-700">{session.shop_name}</div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            aria-label={viewMode === "new" ? t("order.myOrders") : t("order.newOrder")}
            onClick={() => onToggleView(viewMode === "new" ? "history" : "new")}
            className="flex items-center gap-1.5 rounded-xl border border-cream-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-espresso-800 hover:bg-cream-200"
          >
            {viewMode === "new" ? (
              <>
                <ClipboardList className="h-3.5 w-3.5 text-amberbrand-600" />
                <span className="hidden sm:inline">{t("order.myOrders")}</span>
                {ordersCount > 0 && (
                  <span className="rounded-full bg-amberbrand-100 px-1.5 py-0.5 text-[10px] font-bold text-amberbrand-800">
                    {ordersCount}
                  </span>
                )}
              </>
            ) : (
              <>
                <ShoppingBag className="h-3.5 w-3.5 text-amberbrand-600" />
                <span>{t("order.newOrder")}</span>
              </>
            )}
          </button>
          <LocaleSwitcher />
        </div>
      </div>
    </header>
  );
}

// 2. OrderProgress
export function OrderProgress({
  activeStep,
  onSelectStep,
  canGoStep2,
}: {
  activeStep: OrderStep;
  onSelectStep: (step: OrderStep) => void;
  canGoStep2: boolean;
}) {
  const { t } = useLocale();
  const steps: { step: OrderStep; label: string }[] = [
    { step: 1, label: t("order.stepProducts") },
    { step: 2, label: t("order.stepDelivery") },
    { step: 3, label: t("order.stepConfirm") },
  ];

  return (
    <nav aria-label="Order progress" className="grid grid-cols-3 gap-2">
      {steps.map(({ step, label }) => {
        const active = activeStep === step;
        const done = activeStep > step;
        const disabled = step > 1 && !canGoStep2;
        return (
          <button
            key={step}
            type="button"
            disabled={disabled}
            onClick={() => onSelectStep(step)}
            className={`flex items-center justify-center gap-2 rounded-2xl border px-3 py-2.5 text-xs font-bold transition ${
              active
                ? "border-amberbrand-500 bg-amberbrand-500 text-white shadow-sm"
                : done
                  ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                  : "border-cream-300 bg-cream-50 text-espresso-700 disabled:opacity-50"
            }`}
          >
            <span
              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-extrabold ${
                active
                  ? "bg-white/25 text-white"
                  : done
                    ? "bg-emerald-600 text-white"
                    : "bg-cream-200 text-espresso-800"
              }`}
            >
              {step}
            </span>
            <span className="truncate">{label}</span>
          </button>
        );
      })}
    </nav>
  );
}

// 3. RepeatOrderButton
export function RepeatOrderButton({
  previousOrder,
  onRepeat,
}: {
  previousOrder: PreviousOrderResponse | undefined;
  onRepeat: (prev: PreviousOrderResponse) => void;
}) {
  const { t, locale } = useLocale();
  if (!previousOrder || !previousOrder.found || previousOrder.items.length === 0) {
    return null;
  }

  return (
    <div className="rounded-2xl border border-amberbrand-300 bg-amberbrand-50 p-3.5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-sm font-extrabold text-espresso-950">
            <RotateCcw className="h-4 w-4 text-amberbrand-600" />
            {t("order.repeatOrder")}
          </div>
          <p className="mt-0.5 text-xs text-espresso-700">
            #{previousOrder.order_number} ·{" "}
            {previousOrder.delivery_date
              ? formatShortDate(previousOrder.delivery_date, locale)
              : ""}{" "}
            ({previousOrder.items.length} {locale === "kk" ? "позиция" : "поз."}) · {t("order.repeatHint")}
          </p>
          {previousOrder.price_changed_count > 0 && (
            <p className="mt-1 text-xs font-semibold text-amberbrand-800">
              {t("order.priceChangedNote")}: {previousOrder.price_changed_count}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() => onRepeat(previousOrder)}
          className="rounded-xl bg-amberbrand-500 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-amberbrand-600"
        >
          {t("order.repeatOrder")}
        </button>
      </div>
    </div>
  );
}

// 4. QuantityStepper
export function QuantityStepper({
  product,
  qtyString,
  onChange,
}: {
  product: CustomerCatalogProduct;
  qtyString: string | undefined;
  onChange: (nextQty: string | null) => void;
}) {
  const { t, l, locale } = useLocale();
  const minQty = Number(product.min_order_qty);
  const step = Number(product.qty_step);
  const current = Number(qtyString ?? 0);
  const isKg = product.unit === "KG";
  const quickIncrements = isKg ? [0.5, 1, 5] : [10, 50, 100];

  const formatQtyVal = (val: number): string => {
    if (!isKg) return String(Math.round(val));
    return Number(val.toFixed(product.qty_precision)).toString();
  };

  const applyQty = (rawNext: number) => {
    if (rawNext <= 0) {
      onChange(null);
      return;
    }
    const clamped = rawNext < minQty ? minQty : rawNext;
    // Snap cleanly to step from minQty
    const stepsAboveMin = Math.round((clamped - minQty) / step);
    const snapped = minQty + Math.max(0, stepsAboveMin) * step;
    onChange(formatQtyVal(snapped));
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <button
          type="button"
          aria-label={l("Уменьшить количество", "Санын азайту")}
          disabled={current <= 0}
          onClick={() => {
            if (current <= minQty) onChange(null);
            else applyQty(current - step);
          }}
          className="flex h-10 w-10 items-center justify-center rounded-xl border border-cream-300 bg-white text-espresso-900 hover:bg-cream-200 disabled:opacity-40"
        >
          <Minus className="h-4 w-4" />
        </button>

        <input
          type="number"
          aria-label={locale === "kk" ? product.name_kk : product.name_ru}
          inputMode={isKg ? "decimal" : "numeric"}
          min={0}
          step={step}
          value={current > 0 ? qtyString : ""}
          placeholder="0"
          onChange={(e) => {
            const v = e.target.value;
            if (!v || Number(v) <= 0) onChange(null);
            else onChange(v);
          }}
          onBlur={() => {
            if (current > 0) applyQty(current);
          }}
          className="h-10 w-24 rounded-xl border border-cream-300 bg-white text-center text-base font-extrabold text-espresso-950 focus:border-amberbrand-500 focus:outline-none"
        />

        <button
          type="button"
          aria-label={l("Увеличить количество", "Санын көбейту")}
          onClick={() => applyQty(current <= 0 ? minQty : current + step)}
          className="flex h-10 w-10 items-center justify-center rounded-xl bg-amberbrand-500 text-white shadow-sm hover:bg-amberbrand-600"
        >
          <Plus className="h-4 w-4" />
        </button>

        <span className="text-xs font-semibold text-espresso-700">
          {t(`units.${product.unit}`)}
        </span>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {quickIncrements.map((inc) => (
          <button
            key={inc}
            type="button"
            onClick={() => applyQty(current + inc)}
            className="rounded-lg border border-cream-300 bg-cream-100 px-2.5 py-1 text-xs font-bold text-espresso-800 hover:border-amberbrand-400 hover:bg-amberbrand-50"
          >
            +{inc}
          </button>
        ))}
      </div>
    </div>
  );
}

// 5. ProductCard
export function ProductCard({
  product,
  qtyString,
  onChangeQty,
}: {
  product: CustomerCatalogProduct;
  qtyString: string | undefined;
  onChangeQty: (qty: string | null) => void;
}) {
  const { t, locale } = useLocale();
  const title = locale === "kk" ? product.name_kk : product.name_ru;
  const hasPersonalDiscount = Number(product.unit_price) < Number(product.base_price);
  const qtyNum = Number(qtyString ?? 0);

  return (
    <article
      className={`rounded-2xl border p-4 transition ${
        qtyNum > 0
          ? "border-amberbrand-400 bg-white shadow-sm"
          : "border-cream-300 bg-cream-50"
      }`}
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-extrabold text-espresso-950">{title}</h3>
            {product.price_source === "CUSTOMER_PRICE" && (
              <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                {t("order.personalPrice")}
              </span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-baseline gap-2">
            <span className="text-lg font-extrabold text-amberbrand-700">
              {formatMoney(product.unit_price)}
            </span>
            <span className="text-xs text-espresso-700">/ {t(`units.${product.unit}`)}</span>
            {hasPersonalDiscount && (
              <span className="text-xs text-espresso-700/60 line-through">
                {formatMoney(product.base_price)}
              </span>
            )}
          </div>
          <div className="mt-1 text-[11px] text-espresso-700">
            {product.sku} · {t("order.minShort")} {product.min_order_qty}{" "}
            {t(`units.${product.unit}`)} · {t("order.stepShort")} {product.qty_step}
          </div>
        </div>

        <div className="shrink-0">
          <QuantityStepper product={product} qtyString={qtyString} onChange={onChangeQty} />
        </div>
      </div>
    </article>
  );
}

// 6. ProductCatalog
export function ProductCatalog({
  categories,
  products,
  items,
  selectedCategoryId,
  search,
  onSelectCategory,
  onSearchChange,
  onChangeQty,
}: {
  categories: CustomerCatalogCategory[];
  products: CustomerCatalogProduct[];
  items: Record<string, string>;
  selectedCategoryId: string | null;
  search: string;
  onSelectCategory: (id: string | null) => void;
  onSearchChange: (q: string) => void;
  onChangeQty: (productId: string, qty: string | null) => void;
}) {
  const { t, locale } = useLocale();

  const filtered = products.filter((p) => {
    if (selectedCategoryId && p.category_id !== selectedCategoryId) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      return (
        p.name_ru.toLowerCase().includes(q) ||
        p.name_kk.toLowerCase().includes(q) ||
        p.sku.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <section className="space-y-3">
      <input
        type="search"
        value={search}
        onChange={(e) => onSearchChange(e.target.value)}
        placeholder={t("common.search")}
        className="w-full rounded-2xl border border-cream-300 bg-white px-4 py-2.5 text-sm text-espresso-950 placeholder:text-espresso-700/50 focus:border-amberbrand-500 focus:outline-none"
      />

      <div className="flex gap-1.5 overflow-x-auto pb-1">
        <button
          type="button"
          onClick={() => onSelectCategory(null)}
          className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-bold ${
            selectedCategoryId === null
              ? "bg-espresso-900 text-white"
              : "border border-cream-300 bg-cream-50 text-espresso-800"
          }`}
        >
          {t("common.all")}
        </button>
        {categories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => onSelectCategory(cat.id)}
            className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-bold ${
              selectedCategoryId === cat.id
                ? "bg-espresso-900 text-white"
                : "border border-cream-300 bg-cream-50 text-espresso-800"
            }`}
          >
            {locale === "kk" ? cat.name_kk : cat.name_ru}
          </button>
        ))}
      </div>

      <div className="space-y-2.5">
        {filtered.map((product) => (
          <ProductCard
            key={product.id}
            product={product}
            qtyString={items[product.id]}
            onChangeQty={(q) => onChangeQty(product.id, q)}
          />
        ))}
      </div>
    </section>
  );
}

// 7. DeliveryDateSelector (includes multi-location selection)
export function DeliveryDateSelector({
  availableDates,
  selectedDate,
  cutoffTime,
  locations,
  selectedLocationId,
  onSelectDate,
  onSelectLocation,
}: {
  availableDates: string[];
  selectedDate: string;
  cutoffTime: string;
  locations: CustomerLocation[];
  selectedLocationId: string;
  onSelectDate: (d: string) => void;
  onSelectLocation: (id: string) => void;
}) {
  const { t, locale } = useLocale();
  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-cream-300 bg-cream-50 p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-extrabold text-espresso-950">
            <Calendar className="h-4 w-4 text-amberbrand-600" />
            {t("order.deliveryDate")}
          </h3>
          <span className="text-xs text-espresso-700">
            {t("order.cutoffHint")} {cutoffTime}
          </span>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {availableDates.slice(0, 7).map((d) => {
            const active = selectedDate === d;
            return (
              <button
                key={d}
                type="button"
                onClick={() => onSelectDate(d)}
                className={`rounded-xl border px-3 py-2.5 text-left text-xs font-bold transition ${
                  active
                    ? "border-amberbrand-500 bg-amberbrand-500 text-white shadow-sm"
                    : "border-cream-300 bg-white text-espresso-900 hover:border-amberbrand-400"
                }`}
              >
                <div className="capitalize">{formatShortDate(d, locale)}</div>
                <div className={`text-[10px] ${active ? "text-white/80" : "text-espresso-700"}`}>
                  {d}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      <div className="rounded-2xl border border-cream-300 bg-cream-50 p-4">
        <h3 className="flex items-center gap-2 text-sm font-extrabold text-espresso-950">
          <MapPin className="h-4 w-4 text-amberbrand-600" />
          {t("order.deliveryLocation")}
        </h3>
        <div className="mt-3 space-y-2">
          {locations.map((loc) => {
            const active = selectedLocationId === loc.id;
            return (
              <button
                key={loc.id}
                type="button"
                onClick={() => onSelectLocation(loc.id)}
                className={`flex w-full items-start gap-2.5 rounded-xl border p-3 text-left transition ${
                  active
                    ? "border-amberbrand-500 bg-white ring-2 ring-amberbrand-200"
                    : "border-cream-300 bg-white/70 hover:bg-white"
                }`}
              >
                <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-amberbrand-600" />
                <div>
                  <div className="text-sm font-bold text-espresso-950">{loc.label}</div>
                  <div className="text-xs text-espresso-700">{loc.address}</div>
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

// 8. PaymentMethodSelector
export function PaymentMethodSelector({
  allowedMethods,
  selectedMethod,
  comment,
  onSelectMethod,
  onCommentChange,
}: {
  allowedMethods: string[];
  selectedMethod: string;
  comment: string;
  onSelectMethod: (m: string) => void;
  onCommentChange: (c: string) => void;
}) {
  const { t } = useLocale();
  const labelFor = (m: string) => {
    switch (m) {
      case "CASH":
        return t("order.payCash");
      case "BANK_TRANSFER":
        return t("order.payBankTransfer");
      case "QR":
        return t("order.payQr");
      case "INVOICE":
        return t("order.payInvoice");
      default:
        return m;
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-cream-300 bg-cream-50 p-4">
        <h3 className="flex items-center gap-2 text-sm font-extrabold text-espresso-950">
          <CreditCard className="h-4 w-4 text-amberbrand-600" />
          {t("order.paymentMethod")}
        </h3>
        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {allowedMethods.map((m) => {
            const active = selectedMethod === m;
            return (
              <button
                key={m}
                type="button"
                onClick={() => onSelectMethod(m)}
                className={`rounded-xl border px-3.5 py-3 text-left text-sm font-bold transition ${
                  active
                    ? "border-amberbrand-500 bg-amberbrand-500 text-white shadow-sm"
                    : "border-cream-300 bg-white text-espresso-900 hover:border-amberbrand-400"
                }`}
              >
                {labelFor(m)}
              </button>
            );
          })}
        </div>
      </div>

      <div className="rounded-2xl border border-cream-300 bg-cream-50 p-4">
        <label className="block text-sm font-extrabold text-espresso-950">
          {t("order.comment")}
        </label>
        <textarea
          rows={3}
          maxLength={1000}
          value={comment}
          onChange={(e) => onCommentChange(e.target.value)}
          placeholder={t("order.commentPlaceholder")}
          className="mt-2 w-full rounded-xl border border-cream-300 bg-white p-3 text-sm text-espresso-950 focus:border-amberbrand-500 focus:outline-none"
        />
      </div>
    </div>
  );
}

// 9. OrderConfirmation
export function OrderConfirmation({
  quote,
  deliveryDate,
  location,
  paymentMethod,
  comment,
  staleNotice,
}: {
  quote: QuoteResponse | null;
  deliveryDate: string;
  location: CustomerLocation | undefined;
  paymentMethod: string;
  comment: string;
  staleNotice: boolean;
}) {
  const { t, locale } = useLocale();
  const label = useLabel();
  return (
    <div className="space-y-4">
      {staleNotice && (
        <div className="flex items-start gap-2 rounded-2xl border border-amberbrand-400 bg-amberbrand-50 p-3.5 text-sm font-semibold text-amberbrand-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amberbrand-600" />
          <span>{t("order.stalePriceNotice")}</span>
        </div>
      )}

      <div className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
        <h3 className="text-sm font-extrabold text-espresso-950">{t("order.stepDelivery")}</h3>
        <dl className="mt-2 space-y-1.5 text-sm">
          <div className="flex justify-between gap-2">
            <dt className="text-espresso-700">{t("order.deliveryDate")}:</dt>
            <dd className="font-bold text-espresso-950">
              {formatShortDate(deliveryDate, locale)} ({deliveryDate})
            </dd>
          </div>
          {location && (
            <div className="flex justify-between gap-2">
              <dt className="text-espresso-700">{t("order.deliveryLocation")}:</dt>
              <dd className="text-right font-bold text-espresso-950">
                {location.label} — {location.address}
              </dd>
            </div>
          )}
          <div className="flex justify-between gap-2">
            <dt className="text-espresso-700">{t("order.paymentMethod")}:</dt>
            <dd className="font-bold text-espresso-950">{label(paymentMethod)}</dd>
          </div>
          {comment && (
            <div className="flex justify-between gap-2">
              <dt className="text-espresso-700">{t("order.comment")}:</dt>
              <dd className="text-right text-espresso-900">{comment}</dd>
            </div>
          )}
        </dl>
      </div>

      {quote && (
        <div className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-extrabold text-espresso-950">{t("order.stepProducts")}</h3>
          <div className="mt-3 divide-y divide-cream-200">
            {quote.items.map((line) => (
              <div key={line.product_id} className="flex items-center justify-between gap-2 py-2.5 text-sm">
                <div className="min-w-0">
                  <div className="font-bold text-espresso-950">
                    {locale === "kk" ? line.name_kk : line.name_ru}
                  </div>
                  <div className="text-xs text-espresso-700">
                    {line.qty} {t(`units.${line.unit}`)} × {formatMoney(line.unit_price)}
                  </div>
                </div>
                <div className="shrink-0 font-extrabold text-espresso-950">
                  {formatMoney(line.line_total)}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// 10. OrderSummary
export function OrderSummary({
  quote,
  quoteLoading,
  selectedCount,
}: {
  quote: QuoteResponse | null;
  quoteLoading: boolean;
  selectedCount: number;
}) {
  const { t } = useLocale();
  if (selectedCount === 0) return null;

  return (
    <div className="rounded-2xl border border-cream-300 bg-cream-50 p-4 shadow-sm">
      {quoteLoading && (
        <div className="text-xs font-semibold text-amberbrand-700">{t("order.calculating")}</div>
      )}
      {quote && (
        <div className="space-y-1.5 text-sm">
          <div className="flex justify-between text-espresso-700">
            <span>{t("order.subtotal")}</span>
            <span className="font-semibold text-espresso-950">
              {formatMoney(quote.subtotal_amount)}
            </span>
          </div>
          {Number(quote.discount_amount) > 0 && (
            <div className="flex justify-between text-emerald-700">
              <span>{t("order.discount")}</span>
              <span className="font-bold">−{formatMoney(quote.discount_amount)}</span>
            </div>
          )}
          <div className="flex justify-between text-espresso-700">
            <span className="flex items-center gap-1">
              <Truck className="h-3.5 w-3.5" />
              {t("order.delivery")}
            </span>
            <span className="font-semibold text-espresso-950">
              {Number(quote.delivery_fee) === 0 ? t("order.free") : formatMoney(quote.delivery_fee)}
            </span>
          </div>
          {quote.amount_to_free_delivery !== null && Number(quote.amount_to_free_delivery) > 0 && (
            <div className="rounded-xl bg-amberbrand-50 px-3 py-1.5 text-xs font-semibold text-amberbrand-800">
              {t("order.freeDeliveryLeft")}: {formatMoney(quote.amount_to_free_delivery)}
            </div>
          )}
          {quote.free_delivery_threshold !== null &&
            Number(quote.free_delivery_threshold) > 0 &&
            Number(quote.delivery_fee) === 0 && (
              <div className="rounded-xl bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800">
                {t("order.freeDeliveryUnlocked")}
              </div>
            )}
          <div className="flex justify-between border-t border-cream-300 pt-2 text-base font-extrabold text-espresso-950">
            <span>{t("order.total")}</span>
            <span className="text-amberbrand-700">{formatMoney(quote.total_amount)}</span>
          </div>
        </div>
      )}
    </div>
  );
}

// 11. OrderNavigation (Sticky mobile bottom action bar)
export function OrderNavigation({
  activeStep,
  canProceed,
  isSubmitting,
  totalAmount,
  onBack,
  onNext,
  onSubmit,
}: {
  activeStep: OrderStep;
  canProceed: boolean;
  isSubmitting: boolean;
  totalAmount: string | null;
  onBack: () => void;
  onNext: () => void;
  onSubmit: () => void;
}) {
  const { t } = useLocale();
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-cream-300 bg-cream-50/95 px-4 py-3 backdrop-blur">
      <div className="mx-auto flex max-w-3xl items-center justify-between gap-3">
        {activeStep > 1 ? (
          <button
            type="button"
            onClick={onBack}
            className="rounded-xl border border-cream-300 bg-white px-4 py-3 text-sm font-bold text-espresso-800 hover:bg-cream-200"
          >
            {t("order.back")}
          </button>
        ) : (
          <div className="text-sm font-extrabold text-espresso-950">
            {totalAmount ? formatMoney(totalAmount) : t("order.emptyCart")}
          </div>
        )}

        {activeStep < 3 ? (
          <button
            type="button"
            disabled={!canProceed}
            onClick={onNext}
            className="flex-1 rounded-xl bg-amberbrand-500 px-5 py-3 text-sm font-extrabold text-white shadow-sm hover:bg-amberbrand-600 disabled:opacity-40 sm:flex-none"
          >
            {t("order.next")}
          </button>
        ) : (
          <button
            type="button"
            disabled={!canProceed || isSubmitting}
            onClick={onSubmit}
            className="flex-1 rounded-xl bg-emerald-600 px-6 py-3 text-sm font-extrabold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-40 sm:flex-none"
          >
            {isSubmitting ? t("order.submitting") : t("order.confirmOrder")}
          </button>
        )}
      </div>
    </div>
  );
}

// 12. OrderSuccess
export function OrderSuccess({
  order,
  onNewOrder,
  onViewOrders,
}: {
  order: CustomerOrder;
  onNewOrder: () => void;
  onViewOrders: () => void;
}) {
  const { t, locale } = useLocale();
  return (
    <div className="rounded-3xl border border-emerald-300 bg-white p-6 text-center shadow-sm">
      <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
        <CheckCircle2 className="h-8 w-8" />
      </div>
      <h2 className="mt-4 text-2xl font-extrabold text-espresso-950">{t("order.successTitle")}</h2>
      <p className="mt-1 text-sm text-espresso-700">{t("order.successSubtitle")}</p>

      <div className="mx-auto mt-5 max-w-sm rounded-2xl border border-cream-300 bg-cream-50 p-4 text-left text-sm">
        <div className="flex justify-between">
          <span className="text-espresso-700">{t("order.orderNumber")}:</span>
          <span className="font-extrabold text-espresso-950">{order.order_number}</span>
        </div>
        <div className="mt-1.5 flex justify-between">
          <span className="text-espresso-700">{t("order.deliveryDate")}:</span>
          <span className="font-bold text-espresso-950">
            {formatShortDate(order.delivery_date, locale)}
          </span>
        </div>
        <div className="mt-1.5 flex justify-between border-t border-cream-300 pt-2">
          <span className="text-espresso-700">{t("order.total")}:</span>
          <span className="text-base font-extrabold text-amberbrand-700">
            {formatMoney(order.total_amount)}
          </span>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <button
          type="button"
          onClick={onViewOrders}
          className="rounded-xl border border-cream-300 bg-cream-50 px-5 py-2.5 text-sm font-bold text-espresso-900 hover:bg-cream-200"
        >
          {t("order.myOrders")}
        </button>
        <button
          type="button"
          onClick={onNewOrder}
          className="rounded-xl bg-amberbrand-500 px-5 py-2.5 text-sm font-extrabold text-white shadow-sm hover:bg-amberbrand-600"
        >
          {t("order.newOrder")}
        </button>
      </div>
    </div>
  );
}
