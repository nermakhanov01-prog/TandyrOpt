"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Tag, Trash2 } from "lucide-react";
import { Feedback, useMe } from "@/components/ui";
import { isManager } from "@/lib/roles";
import { apiFetch, errorMessage } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type {
  Customer,
  CustomerPrice,
  DiscountPriority,
  PriceList,
  Product,
} from "@/types/api";

export function PricingManager() {
  const { t, l, locale } = useLocale();
  const queryClient = useQueryClient();
  const canWrite = isManager(useMe().data?.role);
  const [tab, setTab] = useState<"lists" | "customer">("lists");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // New price list form
  const [showNewList, setShowNewList] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [deliveryFee, setDeliveryFee] = useState("1500.00");
  const [freeThreshold, setFreeThreshold] = useState("15000.00");
  const [fixedDiscount, setFixedDiscount] = useState("0.00");
  const [discountPriority, setDiscountPriority] = useState<DiscountPriority>("BEST_SINGLE");

  // Price list item editor
  const [selectedListId, setSelectedListId] = useState<string>("");
  const [itemProductId, setItemProductId] = useState<string>("");
  const [itemUnitPrice, setItemUnitPrice] = useState<string>("");

  // Customer individual price form
  const [cpCustomerId, setCpCustomerId] = useState<string>("");
  const [cpProductId, setCpProductId] = useState<string>("");
  const [cpUnitPrice, setCpUnitPrice] = useState<string>("");

  // Assign price list to customer
  const [assignCustId, setAssignCustId] = useState<string>("");
  const [assignListId, setAssignListId] = useState<string>("");

  const { data: priceLists = [], isLoading: loadingLists, error: listsError } = useQuery({
    queryKey: ["admin", "price-lists"],
    queryFn: () => apiFetch<PriceList[]>("/v1/admin/pricing/price-lists"),
  });

  const { data: customerPrices = [], error: cpError } = useQuery({
    queryKey: ["admin", "customer-prices"],
    queryFn: () => apiFetch<CustomerPrice[]>("/v1/admin/pricing/customer-prices"),
  });

  const { data: products = [] } = useQuery({
    queryKey: ["admin", "products"],
    queryFn: () => apiFetch<Product[]>("/v1/admin/products"),
  });

  const { data: customers = [] } = useQuery({
    queryKey: ["admin", "customers"],
    queryFn: () => apiFetch<Customer[]>("/v1/admin/customers"),
  });

  const productMap = new Map(products.map((p) => [p.id, p]));
  const customerMap = new Map(customers.map((c) => [c.id, c]));

  const createListMutation = useMutation({
    mutationFn: () =>
      apiFetch<PriceList>("/v1/admin/pricing/price-lists", {
        method: "POST",
        body: JSON.stringify({
          code: code.trim().toLowerCase(),
          name: name.trim(),
          delivery_fee: deliveryFee || "0.00",
          free_delivery_threshold: freeThreshold ? freeThreshold : null,
          fixed_discount_amount: fixedDiscount || "0.00",
          discount_priority: discountPriority,
          volume_discount_tiers: [],
          items: [],
        }),
      }),
    onSuccess: () => {
      setShowNewList(false);
      setCode("");
      setName("");
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "price-lists"] });
    },
    onError: (err) => setErrorMsg(errorMessage(err)),
  });

  const upsertListItemMutation = useMutation({
    mutationFn: () =>
      apiFetch<PriceList>(`/v1/admin/pricing/price-lists/${selectedListId}/items`, {
        method: "PUT",
        body: JSON.stringify([{ product_id: itemProductId, unit_price: itemUnitPrice }]),
      }),
    onSuccess: () => {
      setItemUnitPrice("");
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "price-lists"] });
    },
    onError: (err) => setErrorMsg(errorMessage(err)),
  });

  const upsertCustomerPriceMutation = useMutation({
    mutationFn: () =>
      apiFetch<CustomerPrice>("/v1/admin/pricing/customer-prices", {
        method: "PUT",
        body: JSON.stringify({
          customer_id: cpCustomerId,
          product_id: cpProductId,
          unit_price: cpUnitPrice,
        }),
      }),
    onSuccess: () => {
      setCpUnitPrice("");
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "customer-prices"] });
    },
    onError: (err) => setErrorMsg(errorMessage(err)),
  });

  const deleteCustomerPriceMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/v1/admin/pricing/customer-prices/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin", "customer-prices"] });
    },
    onError: (err) => setErrorMsg(errorMessage(err)),
  });

  const assignListMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/v1/admin/pricing/customers/${assignCustId}/price-list`, {
        method: "PUT",
        body: JSON.stringify({ price_list_id: assignListId || null }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "customers"] });
    },
    onError: (err) => setErrorMsg(errorMessage(err)),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-espresso-950">{t("pricing.title")}</h1>
          <p className="mt-1 text-sm text-espresso-700">{t("pricing.subtitle")}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setTab("lists")}
            className={`rounded-xl px-4 py-2 text-sm font-bold ${
              tab === "lists"
                ? "bg-amberbrand-500 text-white"
                : "border border-cream-300 bg-white text-espresso-800"
            }`}
          >
            {t("pricing.priceLists")} ({priceLists.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("customer")}
            className={`rounded-xl px-4 py-2 text-sm font-bold ${
              tab === "customer"
                ? "bg-amberbrand-500 text-white"
                : "border border-cream-300 bg-white text-espresso-800"
            }`}
          >
            {t("pricing.customerPrices")} ({customerPrices.length})
          </button>
        </div>
      </div>

      {(listsError ?? cpError) && <Feedback error={errorMessage(listsError ?? cpError)} />}
      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}

      {tab === "lists" ? (
        <div className="space-y-5">
          {canWrite && <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setShowNewList((v) => !v)}
              className="flex items-center gap-2 rounded-xl bg-amberbrand-500 px-4 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-amberbrand-600"
            >
              <Plus className="h-4 w-4" />
              {t("pricing.newPriceList")}
            </button>
          </div>}

          {showNewList && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createListMutation.mutate();
              }}
              className="grid gap-3 rounded-2xl border border-cream-300 bg-white p-5 shadow-sm sm:grid-cols-3"
            >
              <div>
                <label className="block text-xs font-bold text-espresso-800">
                  {t("pricing.code")}
                </label>
                <input
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="opt-region"
                  className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-xs font-bold text-espresso-800">
                  {t("pricing.name")}
                </label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={l("Оптовый прайс", "Көтерме баға")}
                  className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-espresso-800">
                  {t("pricing.deliveryFee")}
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={deliveryFee}
                  onChange={(e) => setDeliveryFee(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-espresso-800">
                  {t("pricing.freeThreshold")}
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={freeThreshold}
                  onChange={(e) => setFreeThreshold(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-espresso-800">
                  {t("pricing.fixedDiscount")}
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={fixedDiscount}
                  onChange={(e) => setFixedDiscount(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-espresso-800">
                  {t("pricing.discountPriority")}
                </label>
                <select
                  value={discountPriority}
                  onChange={(e) => setDiscountPriority(e.target.value as DiscountPriority)}
                  className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm"
                >
                  <option value="BEST_SINGLE">BEST_SINGLE</option>
                  <option value="VOLUME_ONLY">VOLUME_ONLY</option>
                  <option value="FIXED_ONLY">FIXED_ONLY</option>
                </select>
              </div>
              <div className="flex items-end gap-2 sm:col-span-2">
                <button
                  type="submit"
                  disabled={createListMutation.isPending}
                  className="rounded-xl bg-amberbrand-500 px-5 py-2 text-sm font-bold text-white"
                >
                  {t("common.save")}
                </button>
                <button
                  type="button"
                  onClick={() => setShowNewList(false)}
                  className="rounded-xl border border-cream-300 px-4 py-2 text-sm font-semibold"
                >
                  {t("common.cancel")}
                </button>
              </div>
            </form>
          )}

          {loadingLists ? (
            <div className="text-sm text-espresso-700">{t("common.loading")}</div>
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              {priceLists.map((pl) => (
                <div
                  key={pl.id}
                  className="min-w-0 rounded-2xl border border-cream-300 bg-white p-5 shadow-sm"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <Tag className="h-4 w-4 text-amberbrand-600" />
                        <h3 className="text-base font-extrabold text-espresso-950">{pl.name}</h3>
                      </div>
                      <p className="mt-0.5 text-xs text-espresso-700">
                        {pl.code} · v{pl.version} · {pl.discount_priority}
                      </p>
                    </div>
                    <span className="rounded-full bg-cream-200 px-2.5 py-1 text-xs font-bold text-espresso-800">
                      {t("pricing.deliveryFee")}: {pl.delivery_fee} ₸
                    </span>
                  </div>

                  <div className="mt-2 flex flex-wrap gap-2 text-xs text-espresso-700">
                    {pl.free_delivery_threshold !== null && (
                      <span className="rounded-lg bg-emerald-50 px-2 py-1 font-semibold text-emerald-800">
                        {t("pricing.freeThreshold")}: {pl.free_delivery_threshold} ₸
                      </span>
                    )}
                    {pl.volume_discount_tiers.map((tier, idx) => (
                      <span
                        key={idx}
                        className="rounded-lg bg-amberbrand-50 px-2 py-1 font-semibold text-amberbrand-800"
                      >
                        ≥ {tier.min_total} ₸ → −{tier.percent}%
                      </span>
                    ))}
                  </div>

                  <div className="mt-4">
                    <div className="text-xs font-bold uppercase tracking-wide text-espresso-700">
                      {t("pricing.itemsInList")} ({pl.items.length})
                    </div>
                    <div className="mt-2 divide-y divide-cream-200 text-sm">
                      {pl.items.map((it) => {
                        const prod = productMap.get(it.product_id);
                        return (
                          <div key={it.id} className="flex justify-between py-1.5">
                            <span>
                              {prod
                                ? locale === "kk"
                                  ? prod.name_kk
                                  : prod.name_ru
                                : it.product_id}
                            </span>
                            <span className="font-extrabold text-espresso-950">
                              {it.unit_price} ₸
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Add/Update Item in Price List & Assign Price List to Customer */}
          {canWrite && <div className="grid gap-4 lg:grid-cols-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                upsertListItemMutation.mutate();
              }}
              className="min-w-0 space-y-3 rounded-2xl border border-cream-300 bg-cream-50 p-4"
            >
              <h3 className="text-sm font-extrabold text-espresso-950">
                {t("pricing.itemsInList")} — {t("pricing.savePrice")}
              </h3>
              <select
                required
                value={selectedListId}
                onChange={(e) => setSelectedListId(e.target.value)}
                className="w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">— {t("pricing.priceLists")} —</option>
                {priceLists.map((pl) => (
                  <option key={pl.id} value={pl.id}>
                    {pl.name} ({pl.code})
                  </option>
                ))}
              </select>
              <select
                required
                value={itemProductId}
                onChange={(e) => setItemProductId(e.target.value)}
                className="w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">— {t("pricing.selectProduct")} —</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {locale === "kk" ? p.name_kk : p.name_ru} ({p.base_price} ₸)
                  </option>
                ))}
              </select>
              <div className="flex gap-2">
                <input
                  required
                  type="number"
                  step="0.01"
                  value={itemUnitPrice}
                  onChange={(e) => setItemUnitPrice(e.target.value)}
                  placeholder={t("pricing.unitPrice")}
                  className="min-w-0 flex-1 rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                />
                <button
                  type="submit"
                  className="rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white"
                >
                  {t("common.save")}
                </button>
              </div>
            </form>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                assignListMutation.mutate();
              }}
              className="min-w-0 space-y-3 rounded-2xl border border-cream-300 bg-cream-50 p-4"
            >
              <h3 className="text-sm font-extrabold text-espresso-950">
                {t("pricing.assignCustomer")}
              </h3>
              <select
                required
                value={assignCustId}
                onChange={(e) => setAssignCustId(e.target.value)}
                className="w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">— {t("pricing.selectCustomer")} —</option>
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.shop_name}
                  </option>
                ))}
              </select>
              <select
                value={assignListId}
                onChange={(e) => setAssignListId(e.target.value)}
                className="w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">— {l("Без индивидуального прайс-листа", "Жеке баға тізімінсіз")} —</option>
                {priceLists.map((pl) => (
                  <option key={pl.id} value={pl.id}>
                    {pl.name} ({pl.code})
                  </option>
                ))}
              </select>
              <button
                type="submit"
                className="rounded-xl bg-espresso-900 px-4 py-2 text-sm font-bold text-white"
              >
                {t("common.save")}
              </button>
            </form>
          </div>}
        </div>
      ) : (
        <div className="space-y-5">
          {canWrite && <form
            onSubmit={(e) => {
              e.preventDefault();
              upsertCustomerPriceMutation.mutate();
            }}
            className="grid gap-3 rounded-2xl border border-cream-300 bg-white p-5 shadow-sm sm:grid-cols-4"
          >
            <select
              required
              value={cpCustomerId}
              onChange={(e) => setCpCustomerId(e.target.value)}
              className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
            >
              <option value="">— {t("pricing.selectCustomer")} —</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.shop_name}
                </option>
              ))}
            </select>
            <select
              required
              value={cpProductId}
              onChange={(e) => setCpProductId(e.target.value)}
              className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
            >
              <option value="">— {t("pricing.selectProduct")} —</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {locale === "kk" ? p.name_kk : p.name_ru} ({p.base_price} ₸)
                </option>
              ))}
            </select>
            <input
              required
              type="number"
              step="0.01"
              value={cpUnitPrice}
              onChange={(e) => setCpUnitPrice(e.target.value)}
              placeholder={t("pricing.unitPrice")}
              className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white"
            >
              {t("pricing.savePrice")}
            </button>
          </form>}

          <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-cream-300 bg-cream-50 text-xs font-bold uppercase text-espresso-700">
                <tr>
                  <th className="px-4 py-3">{t("customers.shopName")}</th>
                  <th className="px-4 py-3">{t("nav.products")}</th>
                  <th className="px-4 py-3">{t("pricing.unitPrice")}</th>
                  <th className="px-4 py-3 text-right">v</th>
                  <th className="px-4 py-3" />
                </tr>
              </thead>
              <tbody className="divide-y divide-cream-200">
                {customerPrices.map((cp) => {
                  const cust = customerMap.get(cp.customer_id);
                  const prod = productMap.get(cp.product_id);
                  return (
                    <tr key={cp.id}>
                      <td className="px-4 py-3 font-bold text-espresso-950">
                        {cust?.shop_name ?? cp.customer_id}
                      </td>
                      <td className="px-4 py-3">
                        {prod
                          ? locale === "kk"
                            ? prod.name_kk
                            : prod.name_ru
                          : cp.product_id}
                      </td>
                      <td className="px-4 py-3 font-extrabold text-amberbrand-700">
                        {cp.unit_price} ₸
                      </td>
                      <td className="px-4 py-3 text-right text-xs text-espresso-700">
                        v{cp.version}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {canWrite && <button
                          type="button"
                          onClick={() => deleteCustomerPriceMutation.mutate(cp.id)}
                          className="rounded-lg p-1.5 text-red-600 hover:bg-red-50"
                          title={t("pricing.deletePrice")}
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
