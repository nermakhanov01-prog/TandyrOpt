"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CreditCard, Plus } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";
import type { Customer } from "@/types/api";

interface PaymentRow {
  id: string;
  payment_number: string;
  customer_id: string;
  method: string;
  status: string;
  amount: string;
  payment_date: string;
  notes: string | null;
}

interface CashCollectionRow {
  id: string;
  driver_id: string;
  customer_id: string;
  amount: string;
  status: string;
  collected_at: string;
}

export default function AdminPaymentsPage() {
  const qc = useQueryClient();
  const [customerId, setCustomerId] = useState("");
  const [method, setMethod] = useState("CASH");
  const [amount, setAmount] = useState("");
  const [notes, setNotes] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: payments = [] } = useQuery({
    queryKey: ["admin", "payments"],
    queryFn: () => apiFetch<PaymentRow[]>("/v1/admin/payments"),
  });
  const { data: cashCollections = [] } = useQuery({
    queryKey: ["admin", "cash-collections"],
    queryFn: () => apiFetch<CashCollectionRow[]>("/v1/admin/cash-collections"),
  });
  const { data: customers = [] } = useQuery({
    queryKey: ["admin", "customers"],
    queryFn: () => apiFetch<Customer[]>("/v1/admin/customers"),
  });

  const custMap = Object.fromEntries(customers.map((c) => [c.id, c.shop_name]));

  const createPay = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/payments", {
        method: "POST",
        body: JSON.stringify({
          customer_id: customerId,
          method,
          amount,
          notes: notes || undefined,
          auto_confirm: true,
        }),
      }),
    onSuccess: () => {
      setAmount("");
      setNotes("");
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "payments"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка платежа"),
  });

  const confirmPay = useMutation({
    mutationFn: (id: string) => apiFetch(`/v1/admin/payments/${id}/confirm`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "payments"] }),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
          <CreditCard className="h-6 w-6 text-amberbrand-600" /> Оплаты и касса (3-этапная инкассация)
        </h1>
        <p className="text-sm text-espresso-700">
          Неизменяемый финансовый журнал (Ledger), FIFO-аллокация и контроль наличных у водителей
        </p>
      </div>

      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          createPay.mutate();
        }}
        className="grid gap-3 rounded-2xl border border-cream-300 bg-white p-4 shadow-sm sm:grid-cols-5"
      >
        <select
          required
          value={customerId}
          onChange={(e) => setCustomerId(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        >
          <option value="">— Клиент —</option>
          {customers.map((c) => (
            <option key={c.id} value={c.id}>
              {c.shop_name}
            </option>
          ))}
        </select>
        <select
          value={method}
          onChange={(e) => setMethod(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        >
          <option value="CASH">Наличные</option>
          <option value="KASPI_TRANSFER">Kaspi перевод</option>
          <option value="BANK_TRANSFER">Безнал (банк)</option>
          <option value="CARD">Карта</option>
        </select>
        <input
          required
          type="number"
          step="0.01"
          placeholder="Сумма ₸"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm font-bold"
        />
        <input
          placeholder="Комментарий"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        />
        <button
          type="submit"
          disabled={createPay.isPending}
          className="inline-flex items-center justify-center gap-1 rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white"
        >
          <Plus className="h-4 w-4" /> Провести оплату
        </button>
      </form>

      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-cream-300 bg-cream-50 text-xs font-bold uppercase text-espresso-700">
            <tr>
              <th className="px-4 py-3">№ платежа</th>
              <th className="px-4 py-3">Дата</th>
              <th className="px-4 py-3">Клиент</th>
              <th className="px-4 py-3">Способ</th>
              <th className="px-4 py-3">Статус</th>
              <th className="px-4 py-3 text-right">Сумма</th>
              <th className="px-4 py-3 text-right">Действие</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-cream-200">
            {payments.map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-3 font-extrabold text-espresso-950">{p.payment_number}</td>
                <td className="px-4 py-3 text-xs">{p.payment_date}</td>
                <td className="px-4 py-3 font-semibold">{custMap[p.customer_id] ?? p.customer_id}</td>
                <td className="px-4 py-3 text-xs">{p.method}</td>
                <td className="px-4 py-3">
                  <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-xs font-bold">
                    {p.status}
                  </span>
                </td>
                <td className="px-4 py-3 text-right font-extrabold text-emerald-700">
                  {p.amount} ₸
                </td>
                <td className="px-4 py-3 text-right">
                  {p.status === "PENDING" && (
                    <button
                      type="button"
                      onClick={() => confirmPay.mutate(p.id)}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-bold text-white"
                    >
                      <Check className="h-3.5 w-3.5" /> Подтвердить
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {cashCollections.length > 0 && (
        <section className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
          <h2 className="font-extrabold text-espresso-950">Наличные у водителей ({cashCollections.length})</h2>
          <ul className="mt-2 divide-y divide-cream-200 text-xs">
            {cashCollections.map((c) => (
              <li key={c.id} className="flex justify-between py-2">
                <span>{custMap[c.customer_id] ?? c.customer_id}</span>
                <span className="font-bold">
                  {c.amount} ₸ · {c.status}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
