"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, Factory, Package, Truck, Users, Wallet } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface DashboardData {
  date: string;
  currency: string;
  orders_count: number;
  ordered_value: string;
  deliveries_count: number;
  delivered_value: string;
  collected_payments: string;
  approved_returns_value: string;
  total_ar: string;
  overdue_ar: string;
  customer_advances: string;
  cash_with_drivers: string;
  production_planned_qty: string;
  production_good_qty: string;
  production_defect_qty: string;
  missing_shops_count: number;
}

export default function AdminDashboardPage() {
  const [targetDate, setTargetDate] = useState(new Date().toISOString().slice(0, 10));

  const { data } = useQuery({
    queryKey: ["admin", "dashboard", targetDate],
    queryFn: () => apiFetch<DashboardData>(`/v1/admin/dashboard?target_date=${targetDate}`),
  });

  const kpis = [
    {
      label: "Заказано (Ordered Value)",
      value: `${data?.ordered_value ?? "0.00"} ₸`,
      sub: `Заказов: ${data?.orders_count ?? 0}`,
      icon: Package,
    },
    {
      label: "Доставлено (Delivered Value)",
      value: `${data?.delivered_value ?? "0.00"} ₸`,
      sub: `Доставок: ${data?.deliveries_count ?? 0}`,
      icon: Truck,
    },
    {
      label: "Собрано оплат (Collected)",
      value: `${data?.collected_payments ?? "0.00"} ₸`,
      sub: `Возвраты: ${data?.approved_returns_value ?? "0.00"} ₸`,
      icon: BarChart3,
    },
    {
      label: "Общая дебиторка (Total AR)",
      value: `${data?.total_ar ?? "0.00"} ₸`,
      sub: `Просрочка: ${data?.overdue_ar ?? "0.00"} ₸ · Авансы: ${data?.customer_advances ?? "0.00"} ₸`,
      icon: Wallet,
    },
    {
      label: "Наличные у водителей",
      value: `${data?.cash_with_drivers ?? "0.00"} ₸`,
      sub: "Ожидают инкассации в кассу",
      icon: Truck,
    },
    {
      label: "Производство (План / Годных)",
      value: `${data?.production_good_qty ?? "0"} / ${data?.production_planned_qty ?? "0"}`,
      sub: `Брак: ${data?.production_defect_qty ?? "0"} · Без заказа: ${data?.missing_shops_count ?? 0} маг.`,
      icon: Factory,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-espresso-950">Дашборд владельца HAN-NAN</h1>
          <p className="text-sm text-espresso-700">
            Строго разделённые финансовые и операционные показатели из неизменяемого Ledger
          </p>
        </div>
        <input
          type="date"
          value={targetDate}
          onChange={(e) => setTargetDate(e.target.value)}
          className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-bold"
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {kpis.map((k) => {
          const Icon = k.icon;
          return (
            <div
              key={k.label}
              className="rounded-2xl border border-cream-300 bg-white p-5 shadow-sm"
            >
              <div className="flex items-center justify-between text-xs font-bold uppercase text-espresso-700">
                <span>{k.label}</span>
                <Icon className="h-4 w-4 text-amberbrand-600" />
              </div>
              <div className="mt-2 text-2xl font-extrabold text-espresso-950">{k.value}</div>
              <div className="mt-1 text-xs text-espresso-700">{k.sub}</div>
            </div>
          );
        })}
      </div>

      <div className="rounded-2xl border border-cream-300 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2 font-extrabold text-espresso-950">
          <Users className="h-5 w-5 text-amberbrand-600" />
          Все 16 разделов управления и 10 аналитических отчётов активны
        </div>
        <p className="mt-1 text-xs text-espresso-700">
          Используйте навигацию слева для работы с заказами, производством, маршрутами, возвратами, оплатами, дебиторкой и отчётами.
        </p>
      </div>
    </div>
  );
}
