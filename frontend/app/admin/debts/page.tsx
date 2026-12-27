"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, MessageCircle, Wallet } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface AgingRow {
  customer_id: string;
  shop_name: string;
  contact_person: string;
  phone: string;
  balance: string;
  advance_balance: string;
  not_due: string;
  overdue_1_7: string;
  overdue_8_14: string;
  overdue_15_30: string;
  overdue_31_plus: string;
  total_overdue: string;
  max_days_overdue: number;
  whatsapp_reminder_url: string;
}

export default function AdminDebtsPage() {
  const qc = useQueryClient();
  const [overdueOnly, setOverdueOnly] = useState(false);

  const { data: rows = [], isLoading } = useQuery({
    queryKey: ["admin", "debts", "aging", overdueOnly],
    queryFn: () =>
      apiFetch<AgingRow[]>(`/v1/admin/debts/aging${overdueOnly ? "?overdue_only=true" : ""}`),
  });

  const genRem = useMutation({
    mutationFn: () => apiFetch("/v1/admin/debts/reminders/generate", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "debts"] }),
  });

  const totalAr = rows.reduce((acc, r) => acc + Math.max(0, Number(r.balance)), 0);
  const totalOverdue = rows.reduce((acc, r) => acc + Number(r.total_overdue), 0);
  const totalAdvances = rows.reduce((acc, r) => acc + Number(r.advance_balance), 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
            <Wallet className="h-6 w-6 text-amberbrand-600" /> Дебиторка и просрочка (FIFO Aging)
          </h1>
          <p className="text-sm text-espresso-700">
            Возрастная структура долга, авансы клиентов, кредитные лимиты и WhatsApp-напоминания
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-2 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-bold">
            <input
              type="checkbox"
              checked={overdueOnly}
              onChange={(e) => setOverdueOnly(e.target.checked)}
            />
            Только просроченные
          </label>
          <button
            type="button"
            onClick={() => genRem.mutate()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amberbrand-500 px-4 py-2 text-xs font-bold text-white"
          >
            <Bell className="h-4 w-4" /> Сформировать напоминания
          </button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-cream-300 bg-white p-4">
          <div className="text-xs font-bold uppercase text-espresso-700">Общая дебиторка (AR)</div>
          <div className="mt-1 text-2xl font-extrabold text-espresso-950">
            {totalAr.toLocaleString("ru-RU")} ₸
          </div>
        </div>
        <div className="rounded-2xl border border-red-200 bg-red-50/70 p-4">
          <div className="text-xs font-bold uppercase text-red-700">Просроченная дебиторка</div>
          <div className="mt-1 text-2xl font-extrabold text-red-800">
            {totalOverdue.toLocaleString("ru-RU")} ₸
          </div>
        </div>
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
          <div className="text-xs font-bold uppercase text-emerald-700">Авансы клиентов</div>
          <div className="mt-1 text-2xl font-extrabold text-emerald-800">
            {totalAdvances.toLocaleString("ru-RU")} ₸
          </div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-cream-300 bg-cream-50 font-bold uppercase text-espresso-700">
            <tr>
              <th className="px-3 py-3">Магазин</th>
              <th className="px-3 py-3 text-right">Баланс</th>
              <th className="px-3 py-3 text-right">В срок</th>
              <th className="px-3 py-3 text-right">1–7 дн</th>
              <th className="px-3 py-3 text-right">8–14 дн</th>
              <th className="px-3 py-3 text-right">15–30 дн</th>
              <th className="px-3 py-3 text-right">31+ дн</th>
              <th className="px-3 py-3 text-right">Напомнить</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-cream-200">
            {isLoading ? (
              <tr>
                <td colSpan={8} className="px-4 py-6 text-center text-espresso-700">
                  Загрузка...
                </td>
              </tr>
            ) : (
              rows.map((r) => (
                <tr key={r.customer_id}>
                  <td className="px-3 py-3">
                    <div className="font-bold text-espresso-950">{r.shop_name}</div>
                    <div className="text-[11px] text-espresso-700">{r.phone}</div>
                  </td>
                  <td className="px-3 py-3 text-right font-extrabold">{r.balance} ₸</td>
                  <td className="px-3 py-3 text-right">{r.not_due}</td>
                  <td className="px-3 py-3 text-right">{r.overdue_1_7}</td>
                  <td className="px-3 py-3 text-right">{r.overdue_8_14}</td>
                  <td className="px-3 py-3 text-right">{r.overdue_15_30}</td>
                  <td className="px-3 py-3 text-right font-bold text-red-700">
                    {r.overdue_31_plus}
                  </td>
                  <td className="px-3 py-3 text-right">
                    {Number(r.total_overdue) > 0 && r.whatsapp_reminder_url && (
                      <a
                        target="_blank"
                        rel="noopener noreferrer"
                        href={r.whatsapp_reminder_url}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 font-bold text-white"
                      >
                        <MessageCircle className="h-3.5 w-3.5" /> WA
                      </a>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
