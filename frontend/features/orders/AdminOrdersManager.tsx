"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, FileText, Plus, X } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { Customer, CustomerOrder, Product } from "@/types/api";

interface AdminOrder extends CustomerOrder {
  shop_name: string;
  contact_person: string;
  phone: string;
  location_label: string | null;
  location_address: string | null;
  is_post_cutoff_modified: boolean;
  cancellation_reason: string | null;
}

interface MissingShop {
  customer_id: string;
  shop_name: string;
  contact_person: string;
  phone: string;
  whatsapp: string | null;
  last_order_date: string | null;
  delivery_date: string;
}

export function AdminOrdersManager() {
  const { locale } = useLocale();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"orders" | "missing">("orders");
  const [deliveryDate, setDeliveryDate] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showManual, setShowManual] = useState(false);
  const [manualCustId, setManualCustId] = useState("");
  const [manualLocId, setManualLocId] = useState("");
  const [manualDate, setManualDate] = useState(
    new Date(Date.now() + 86400000).toISOString().slice(0, 10)
  );
  const [manualProdId, setManualProdId] = useState("");
  const [manualQty, setManualQty] = useState("10");

  const qs = new URLSearchParams();
  if (deliveryDate) qs.set("delivery_date", deliveryDate);
  if (statusFilter) qs.set("status", statusFilter);
  if (search.trim()) qs.set("search", search.trim());

  const { data: orders = [], isLoading } = useQuery({
    queryKey: ["admin", "orders", deliveryDate, statusFilter, search],
    queryFn: () => apiFetch<AdminOrder[]>(`/v1/admin/orders?${qs.toString()}`),
  });

  const { data: missingShops = [] } = useQuery({
    queryKey: ["admin", "orders", "missing", deliveryDate],
    queryFn: () =>
      apiFetch<MissingShop[]>(
        `/v1/admin/orders/missing-shops${deliveryDate ? `?delivery_date=${deliveryDate}` : ""}`
      ),
  });

  const { data: customers = [] } = useQuery({
    queryKey: ["admin", "customers"],
    queryFn: () => apiFetch<Customer[]>("/v1/admin/customers"),
  });

  const { data: products = [] } = useQuery({
    queryKey: ["admin", "products"],
    queryFn: () => apiFetch<Product[]>("/v1/admin/products"),
  });

  const selectedCustomer = customers.find((c) => c.id === manualCustId);

  const transitionMutation = useMutation({
    mutationFn: ({ id, to_status, reason }: { id: string; to_status: string; reason?: string }) =>
      apiFetch(`/v1/admin/orders/${id}/transition`, {
        method: "POST",
        body: JSON.stringify({ to_status, reason }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "orders"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiClientError ? err.message : "Ошибка перехода"),
  });

  const manualCreateMutation = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/orders", {
        method: "POST",
        body: JSON.stringify({
          customer_id: manualCustId,
          customer_location_id: manualLocId || selectedCustomer?.locations[0]?.id,
          delivery_date: manualDate,
          payment_method: "CASH",
          auto_confirm: true,
          items: [{ product_id: manualProdId, qty: manualQty }],
        }),
      }),
    onSuccess: () => {
      setShowManual(false);
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "orders"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiClientError ? err.message : "Ошибка создания"),
  });

  const exportQuery = deliveryDate ? `?delivery_date=${deliveryDate}` : "";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-espresso-950">
            {locale === "kk" ? "Тапсырыстарды басқару" : "Управление заказами"}
          </h1>
          <p className="text-sm text-espresso-700">
            {locale === "kk"
              ? "Күй машинасы, cutoff бақылауы, қолмен құру және XLSX/PDF экспорт"
              : "Машина состояний, контроль cutoff, ручное создание и экспорт XLSX / PDF"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={`/api/v1/admin/orders/export/xlsx${exportQuery}`}
            className="flex items-center gap-1.5 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-bold text-espresso-900 hover:bg-cream-200"
          >
            <Download className="h-3.5 w-3.5" /> XLSX
          </a>
          <a
            href={`/api/v1/admin/orders/export/pdf${exportQuery}`}
            className="flex items-center gap-1.5 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-bold text-espresso-900 hover:bg-cream-200"
          >
            <FileText className="h-3.5 w-3.5" /> PDF
          </a>
          <button
            type="button"
            onClick={() => setShowManual((v) => !v)}
            className="flex items-center gap-1.5 rounded-xl bg-amberbrand-500 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-amberbrand-600"
          >
            <Plus className="h-4 w-4" /> Новый заказ
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}

      {showManual && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            manualCreateMutation.mutate();
          }}
          className="grid gap-3 rounded-2xl border border-cream-300 bg-white p-4 shadow-sm sm:grid-cols-5"
        >
          <select
            required
            value={manualCustId}
            onChange={(e) => {
              setManualCustId(e.target.value);
              const c = customers.find((x) => x.id === e.target.value);
              setManualLocId(c?.locations[0]?.id ?? "");
            }}
            className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
          >
            <option value="">— Клиент —</option>
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.shop_name}
              </option>
            ))}
          </select>
          <input
            required
            type="date"
            value={manualDate}
            onChange={(e) => setManualDate(e.target.value)}
            className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
          />
          <select
            required
            value={manualProdId}
            onChange={(e) => setManualProdId(e.target.value)}
            className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
          >
            <option value="">— Товар —</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name_ru} (шаг {p.qty_step})
              </option>
            ))}
          </select>
          <input
            required
            type="number"
            step="any"
            value={manualQty}
            onChange={(e) => setManualQty(e.target.value)}
            placeholder="Кол-во"
            className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={manualCreateMutation.isPending}
            className="rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white"
          >
            Создать
          </button>
        </form>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setTab("orders")}
            className={`rounded-xl px-4 py-2 text-xs font-bold ${
              tab === "orders"
                ? "bg-espresso-900 text-white"
                : "border border-cream-300 bg-white text-espresso-800"
            }`}
          >
            Заказы ({orders.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("missing")}
            className={`rounded-xl px-4 py-2 text-xs font-bold ${
              tab === "missing"
                ? "bg-amberbrand-500 text-white"
                : "border border-cream-300 bg-white text-espresso-800"
            }`}
          >
            Магазины без заказов ({missingShops.length})
          </button>
        </div>

        <div className="flex flex-wrap gap-2">
          <input
            type="date"
            value={deliveryDate}
            onChange={(e) => setDeliveryDate(e.target.value)}
            className="rounded-xl border border-cream-300 bg-white px-3 py-1.5 text-xs"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-cream-300 bg-white px-3 py-1.5 text-xs"
          >
            <option value="">Все статусы</option>
            {[
              "SUBMITTED",
              "CONFIRMED",
              "IN_PRODUCTION",
              "READY",
              "DISPATCHED",
              "PARTIALLY_DELIVERED",
              "DELIVERED",
              "CANCELLED",
            ].map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Поиск по № или магазину..."
            className="rounded-xl border border-cream-300 bg-white px-3 py-1.5 text-xs"
          />
        </div>
      </div>

      {tab === "orders" ? (
        <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-cream-300 bg-cream-50 text-xs font-bold uppercase text-espresso-700">
              <tr>
                <th className="px-4 py-3">№ заказа</th>
                <th className="px-4 py-3">Доставка</th>
                <th className="px-4 py-3">Магазин</th>
                <th className="px-4 py-3">Статус</th>
                <th className="px-4 py-3 text-right">Сумма</th>
                <th className="px-4 py-3 text-right">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cream-200">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-espresso-700">
                    Загрузка...
                  </td>
                </tr>
              ) : orders.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-espresso-700">
                    Заказы не найдены
                  </td>
                </tr>
              ) : (
                orders.map((o) => (
                  <tr key={o.id}>
                    <td className="px-4 py-3 font-extrabold text-espresso-950">
                      {o.order_number}
                      {o.is_post_cutoff_modified && (
                        <span className="ml-1.5 rounded bg-amberbrand-100 px-1.5 py-0.5 text-[10px] font-bold text-amberbrand-800">
                          POST-CUTOFF
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs">{o.delivery_date}</td>
                    <td className="px-4 py-3">
                      <div className="font-bold text-espresso-950">{o.shop_name}</div>
                      <div className="text-xs text-espresso-700">{o.location_label}</div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-xs font-bold text-espresso-900">
                        {o.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right font-extrabold text-amberbrand-700">
                      {o.total_amount} ₸
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-1.5">
                        {o.status === "SUBMITTED" && (
                          <button
                            type="button"
                            onClick={() =>
                              transitionMutation.mutate({ id: o.id, to_status: "CONFIRMED" })
                            }
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-bold text-white"
                          >
                            <Check className="h-3.5 w-3.5" /> Подтвердить
                          </button>
                        )}
                        {["SUBMITTED", "CONFIRMED"].includes(o.status) && (
                          <button
                            type="button"
                            onClick={() => {
                              const reason = window.prompt("Причина отмены заказа:");
                              if (reason) {
                                transitionMutation.mutate({
                                  id: o.id,
                                  to_status: "CANCELLED",
                                  reason,
                                });
                              }
                            }}
                            className="inline-flex items-center gap-1 rounded-lg border border-red-300 px-2.5 py-1 text-xs font-bold text-red-700 hover:bg-red-50"
                          >
                            <X className="h-3.5 w-3.5" /> Отмена
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {missingShops.map((m) => (
            <div
              key={m.customer_id}
              className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm"
            >
              <div className="font-extrabold text-espresso-950">{m.shop_name}</div>
              <div className="mt-1 text-xs text-espresso-700">
                {m.contact_person} · {m.phone}
              </div>
              <div className="mt-2 text-xs text-espresso-700">
                Последний заказ: {m.last_order_date ?? "—"}
              </div>
              {m.whatsapp && (
                <a
                  target="_blank"
                  rel="noopener noreferrer"
                  href={`https://wa.me/${m.whatsapp.replace(/\D/g, "")}?text=${encodeURIComponent(
                    `Здравствуйте, ${m.contact_person}! Напоминаем о приёме заявок HAN-NAN на ${m.delivery_date}.`
                  )}`}
                  className="mt-3 inline-block rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white"
                >
                  Написать в WhatsApp
                </a>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
