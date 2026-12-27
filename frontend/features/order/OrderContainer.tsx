"use client";

import React, { useEffect, useMemo, useReducer, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiClientError, apiFetch } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type {
  CustomerCatalogResponse,
  CustomerOrder,
  CustomerSession,
  PreviousOrderResponse,
  QuoteResponse,
} from "@/types/api";
import {
  DeliveryDateSelector,
  OrderConfirmation,
  OrderHeader,
  OrderNavigation,
  OrderProgress,
  OrderSuccess,
  OrderSummary,
  PaymentMethodSelector,
  ProductCatalog,
  RepeatOrderButton,
  formatMoney,
  formatShortDate,
} from "./components";
import {
  clearOrderDraft,
  createInitialOrderState,
  loadOrderDraft,
  orderReducer,
  saveOrderDraft,
} from "./orderState";

export function OrderContainer({ session }: { session: CustomerSession }) {
  const { t, locale } = useLocale();
  const queryClient = useQueryClient();
  const [viewMode, setViewMode] = useState<"new" | "history">("new");
  const [selectedCategoryId, setSelectedCategoryId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [state, dispatch] = useReducer(orderReducer, undefined, createInitialOrderState);
  const hydratedRef = useRef(false);
  const idempotencyKeyRef = useRef<string | null>(null);

  const { data: catalog, isLoading: catalogLoading } = useQuery({
    queryKey: ["customer", "catalog", session.customer_id],
    queryFn: () => apiFetch<CustomerCatalogResponse>("/v1/customer/catalog"),
  });

  const { data: previousOrder } = useQuery({
    queryKey: ["customer", "previous-order", session.customer_id],
    queryFn: () => apiFetch<PreviousOrderResponse>("/v1/customer/previous-order"),
  });

  const { data: orders = [] } = useQuery({
    queryKey: ["customer", "orders", session.customer_id],
    queryFn: () => apiFetch<CustomerOrder[]>("/v1/customer/orders"),
  });

  // Restore non-sensitive sessionStorage draft once & fill defaults
  useEffect(() => {
    if (!catalog || hydratedRef.current) return;
    hydratedRef.current = true;
    const primaryLoc = session.locations.find((l) => l.is_primary) ?? session.locations[0];
    const defaultDate = catalog.available_delivery_dates[0] ?? catalog.earliest_delivery_date;
    const defaultPay = session.allowed_payment_methods[0] ?? "CASH";
    const draft = loadOrderDraft(session.customer_id);
    if (draft?.items && Object.keys(draft.items).length > 0) {
      dispatch({
        type: "APPLY_REPEAT_ORDER",
        items: draft.items,
        deliveryAddressId: draft.deliveryAddressId || primaryLoc?.id,
        paymentMethod: draft.paymentMethod || defaultPay,
      });
      if (draft.deliveryDate && catalog.available_delivery_dates.includes(draft.deliveryDate)) {
        dispatch({ type: "SET_DELIVERY_DATE", deliveryDate: draft.deliveryDate });
      }
      if (draft.comment) {
        dispatch({ type: "SET_COMMENT", comment: draft.comment });
      }
    }
    dispatch({
      type: "HYDRATE_DEFAULTS",
      deliveryDate: defaultDate,
      deliveryAddressId: primaryLoc?.id ?? "",
      paymentMethod: defaultPay,
    });
  }, [catalog, session]);

  // Persist draft in sessionStorage (preserving state across RU/KK locale switch and refresh)
  useEffect(() => {
    if (!hydratedRef.current || state.status === "success") return;
    saveOrderDraft(session.customer_id, state);
  }, [session.customer_id, state]);

  const itemEntries = useMemo(
    () =>
      Object.entries(state.items)
        .filter(([, qty]) => Number(qty) > 0)
        .map(([product_id, qty]) => ({ product_id, qty })),
    [state.items]
  );

  // Server-authoritative quote recalculation with monotonic sequence guard
  useEffect(() => {
    if (itemEntries.length === 0) return;
    const seq = state.quoteRequestSeq;
    const timer = setTimeout(async () => {
      dispatch({ type: "QUOTE_START", seq });
      try {
        const quote = await apiFetch<QuoteResponse>("/v1/customer/quotes", {
          method: "POST",
          body: JSON.stringify({ items: itemEntries }),
        });
        dispatch({ type: "QUOTE_SUCCESS", seq, quote });
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Ошибка расчёта";
        dispatch({ type: "QUOTE_ERROR", seq, message: msg });
      }
    }, 220);
    return () => clearTimeout(timer);
  }, [itemEntries, state.quoteRequestSeq]);

  const handleRepeatOrder = (prev: PreviousOrderResponse) => {
    const nextItems: Record<string, string> = {};
    for (const item of prev.items) {
      if (item.is_available) {
        nextItems[item.product_id] = item.qty;
      }
    }
    dispatch({
      type: "APPLY_REPEAT_ORDER",
      items: nextItems,
      deliveryAddressId: prev.customer_location_id ?? undefined,
      paymentMethod: prev.payment_method ?? undefined,
    });
  };

  const handleSubmitOrder = async () => {
    if (!state.quote || itemEntries.length === 0 || state.status === "submitting") return;
    dispatch({ type: "SUBMIT_START" });
    if (!idempotencyKeyRef.current) {
      idempotencyKeyRef.current =
        typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    }
    try {
      const created = await apiFetch<CustomerOrder>("/v1/customer/orders", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKeyRef.current },
        body: JSON.stringify({
          customer_location_id: state.deliveryAddressId,
          delivery_date: state.deliveryDate,
          payment_method: state.paymentMethod,
          comment: state.comment.trim() || null,
          quote_id: state.quote.id,
          source: state.source,
          items: itemEntries,
        }),
      });
      idempotencyKeyRef.current = null;
      clearOrderDraft(session.customer_id);
      dispatch({ type: "SUBMIT_SUCCESS", order: created });
      queryClient.invalidateQueries({ queryKey: ["customer", "orders"] });
      queryClient.invalidateQueries({ queryKey: ["customer", "previous-order"] });
    } catch (err) {
      if (
        err instanceof ApiClientError &&
        err.status === 409 &&
        (err.code === "STALE_PRICE_QUOTE" || err.code === "QUOTE_EXPIRED")
      ) {
        idempotencyKeyRef.current = null;
        dispatch({ type: "SUBMIT_STALE_QUOTE" });
        queryClient.invalidateQueries({ queryKey: ["customer", "catalog"] });
        return;
      }
      idempotencyKeyRef.current = null;
      const msg = err instanceof ApiClientError ? err.message : "Не удалось отправить заказ";
      dispatch({ type: "SUBMIT_ERROR", message: msg });
    }
  };

  const selectedLocation = session.locations.find((l) => l.id === state.deliveryAddressId);
  const canProceed =
    state.activeStep === 1
      ? itemEntries.length > 0 && !state.quoteLoading && state.quote !== null
      : state.activeStep === 2
        ? Boolean(state.deliveryDate && state.deliveryAddressId && state.paymentMethod)
        : Boolean(state.quote && !state.quoteLoading);

  return (
    <div className="min-h-screen bg-cream-100 pb-28 text-espresso-900">
      <OrderHeader
        session={session}
        viewMode={viewMode}
        onToggleView={setViewMode}
        ordersCount={orders.length}
      />

      <main className="mx-auto max-w-3xl space-y-4 px-4 py-5">
        {viewMode === "history" ? (
          <section className="space-y-3">
            <h1 className="text-xl font-extrabold text-espresso-950">{t("order.myOrders")}</h1>
            {orders.length === 0 ? (
              <div className="rounded-2xl border border-cream-300 bg-cream-50 p-6 text-center text-sm text-espresso-700">
                {t("order.noOrdersYet")}
              </div>
            ) : (
              orders.map((ord) => (
                <div
                  key={ord.id}
                  className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-sm font-extrabold text-espresso-950">
                        {ord.order_number}
                      </div>
                      <div className="text-xs text-espresso-700">
                        {t("order.deliveryDate")}: {formatShortDate(ord.delivery_date, locale)} ·{" "}
                        {ord.payment_method}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-base font-extrabold text-amberbrand-700">
                        {formatMoney(ord.total_amount)}
                      </div>
                      <span className="inline-block rounded-full bg-cream-200 px-2.5 py-0.5 text-[11px] font-bold text-espresso-800">
                        {ord.status}
                      </span>
                    </div>
                  </div>
                  <div className="mt-3 space-y-1 border-t border-cream-200 pt-2 text-xs text-espresso-800">
                    {ord.items.map((it) => (
                      <div key={it.id} className="flex justify-between gap-2">
                        <span>
                          {locale === "kk"
                            ? it.product_name_kk_snapshot
                            : it.product_name_ru_snapshot}{" "}
                          × {it.ordered_qty} {t(`units.${it.unit_snapshot}`)}
                        </span>
                        <span className="font-semibold">{formatMoney(it.line_total)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </section>
        ) : state.status === "success" && state.submittedOrder ? (
          <OrderSuccess
            order={state.submittedOrder}
            onViewOrders={() => setViewMode("history")}
            onNewOrder={() => {
              const primaryLoc = session.locations.find((l) => l.is_primary) ?? session.locations[0];
              dispatch({
                type: "RESET_FOR_NEW_ORDER",
                deliveryDate: catalog?.available_delivery_dates[0] ?? "",
                deliveryAddressId: primaryLoc?.id ?? "",
                paymentMethod: session.allowed_payment_methods[0] ?? "CASH",
              });
            }}
          />
        ) : catalogLoading || !catalog ? (
          <div className="rounded-2xl border border-cream-300 bg-cream-50 p-8 text-center text-sm text-espresso-700">
            {t("common.loading")}
          </div>
        ) : (
          <>
            <OrderProgress
              activeStep={state.activeStep}
              canGoStep2={itemEntries.length > 0}
              onSelectStep={(step) => dispatch({ type: "SET_STEP", step })}
            />

            {state.errorMessage && (
              <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
                {state.errorMessage}
              </div>
            )}

            {state.activeStep === 1 && (
              <>
                <RepeatOrderButton previousOrder={previousOrder} onRepeat={handleRepeatOrder} />
                <ProductCatalog
                  categories={catalog.categories}
                  products={catalog.products}
                  items={state.items}
                  selectedCategoryId={selectedCategoryId}
                  search={search}
                  onSelectCategory={setSelectedCategoryId}
                  onSearchChange={setSearch}
                  onChangeQty={(productId, qty) =>
                    dispatch({ type: "SET_ITEM_QTY", productId, qty })
                  }
                />
              </>
            )}

            {state.activeStep === 2 && (
              <>
                <DeliveryDateSelector
                  availableDates={catalog.available_delivery_dates}
                  selectedDate={state.deliveryDate}
                  cutoffTime={catalog.order_cutoff_time}
                  locations={session.locations}
                  selectedLocationId={state.deliveryAddressId}
                  onSelectDate={(deliveryDate) =>
                    dispatch({ type: "SET_DELIVERY_DATE", deliveryDate })
                  }
                  onSelectLocation={(deliveryAddressId) =>
                    dispatch({ type: "SET_DELIVERY_ADDRESS", deliveryAddressId })
                  }
                />
                <PaymentMethodSelector
                  allowedMethods={session.allowed_payment_methods}
                  selectedMethod={state.paymentMethod}
                  comment={state.comment}
                  onSelectMethod={(paymentMethod) =>
                    dispatch({ type: "SET_PAYMENT_METHOD", paymentMethod })
                  }
                  onCommentChange={(comment) => dispatch({ type: "SET_COMMENT", comment })}
                />
              </>
            )}

            {state.activeStep === 3 && (
              <OrderConfirmation
                quote={state.quote}
                deliveryDate={state.deliveryDate}
                location={selectedLocation}
                paymentMethod={state.paymentMethod}
                comment={state.comment}
                staleNotice={state.staleNotice}
              />
            )}

            <OrderSummary
              quote={state.quote}
              quoteLoading={state.quoteLoading}
              selectedCount={itemEntries.length}
            />

            <OrderNavigation
              activeStep={state.activeStep}
              canProceed={canProceed}
              isSubmitting={state.status === "submitting"}
              totalAmount={state.quote?.total_amount ?? null}
              onBack={() =>
                dispatch({
                  type: "SET_STEP",
                  step: (state.activeStep - 1) as 1 | 2,
                })
              }
              onNext={() =>
                dispatch({
                  type: "SET_STEP",
                  step: (state.activeStep + 1) as 2 | 3,
                })
              }
              onSubmit={handleSubmitOrder}
            />
          </>
        )}
      </main>
    </div>
  );
}
