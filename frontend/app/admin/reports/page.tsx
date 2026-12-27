"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, Download, FileText } from "lucide-react";
import { apiFetch } from "@/lib/api";

const REPORTS = [
  { code: "owner_daily", label: "1. Сводный дневной отчёт владельца" },
  { code: "customers", label: "2. Продажи и баланс по клиентам" },
  { code: "products", label: "3. Товары и оценочная маржа" },
  { code: "routes", label: "4. Эффективность маршрутов" },
  { code: "drivers", label: "5. Водители и наличные" },
  { code: "returns", label: "6. Анализ возвратов" },
  { code: "payments", label: "7. Реестр оплат" },
  { code: "debt_aging", label: "8. Дебиторка и просрочка (Aging)" },
  { code: "reconciliation_act", label: "9. Управленческий акт сверки" },
  { code: "order_history", label: "10. История заказов" },
];

interface ReportResult {
  report_code: string;
  title: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
}

export default function AdminReportsPage() {
  const [code, setCode] = useState("owner_daily");
  const today = new Date().toISOString().slice(0, 10);
  const monthStart = `${today.slice(0, 8)}01`;
  const [dateFrom, setDateFrom] = useState(monthStart);
  const [dateTo, setDateTo] = useState(today);

  const qs = `date_from=${dateFrom}&date_to=${dateTo}`;
  const { data: report, isLoading } = useQuery({
    queryKey: ["admin", "report", code, dateFrom, dateTo],
    queryFn: () => apiFetch<ReportResult>(`/v1/admin/reports/${code}?${qs}`),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
            <BarChart3 className="h-6 w-6 text-amberbrand-600" /> Отчёты и экспорт (10 отчётов)
          </h1>
          <p className="text-sm text-espresso-700">
            Экспорт в XLSX, PDF и CSV напрямую из актуальных данных БД
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href={`/api/v1/admin/reports/${code}/export/xlsx?${qs}`}
            className="inline-flex items-center gap-1 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-bold"
          >
            <Download className="h-3.5 w-3.5" /> XLSX
          </a>
          <a
            href={`/api/v1/admin/reports/${code}/export/pdf?${qs}`}
            className="inline-flex items-center gap-1 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-bold"
          >
            <FileText className="h-3.5 w-3.5" /> PDF
          </a>
          <a
            href={`/api/v1/admin/reports/${code}/export/csv?${qs}`}
            className="inline-flex items-center gap-1 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-bold"
          >
            <Download className="h-3.5 w-3.5" /> CSV
          </a>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-cream-300 bg-white p-4">
        <select
          value={code}
          onChange={(e) => setCode(e.target.value)}
          className="flex-1 rounded-xl border border-cream-300 px-3 py-2 text-sm font-bold"
        >
          {REPORTS.map((r) => (
            <option key={r.code} value={r.code}>
              {r.label}
            </option>
          ))}
        </select>
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        />
      </div>

      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        {isLoading ? (
          <div className="p-6 text-center text-sm text-espresso-700">Формирование отчёта...</div>
        ) : !report ? null : (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-cream-300 bg-cream-50 font-bold uppercase text-espresso-700">
              <tr>
                {report.columns.map((c) => (
                  <th key={c} className="px-3 py-3">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-cream-200">
              {report.rows.length === 0 ? (
                <tr>
                  <td colSpan={report.columns.length} className="px-4 py-6 text-center text-espresso-700">
                    За выбранный период данных нет
                  </td>
                </tr>
              ) : (
                report.rows.map((row, idx) => (
                  <tr key={idx}>
                    {report.columns.map((c) => (
                      <td key={c} className="px-3 py-2.5">
                        {String(row[c] ?? "")}
                      </td>
                    ))}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
