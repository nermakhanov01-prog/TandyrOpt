"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RotateCcw, X } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";

interface ReturnRecord {
  id: string;
  return_number: string;
  return_type: string;
  status: string;
  reason: string;
  total_credit_amount: string;
  created_at: string;
}

export default function AdminReturnsPage() {
  const qc = useQueryClient();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: returns = [], isLoading } = useQuery({
    queryKey: ["admin", "returns"],
    queryFn: () => apiFetch<ReturnRecord[]>("/v1/admin/returns"),
  });

  const approveMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/v1/admin/returns/${id}/approve`, { method: "POST" }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "returns"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка"),
  });

  const rejectMut = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      apiFetch(`/v1/admin/returns/${id}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "returns"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка"),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
          <RotateCcw className="h-6 w-6 text-amberbrand-600" /> Управление возвратами
        </h1>
        <p className="text-sm text-espresso-700">
          Исторический снэпшот цены, контроль количества и строгое не-пополнение склада для прошлых поставок
        </p>
      </div>

      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}

      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-cream-300 bg-cream-50 text-xs font-bold uppercase text-espresso-700">
            <tr>
              <th className="px-4 py-3">№ возврата</th>
              <th className="px-4 py-3">Тип</th>
              <th className="px-4 py-3">Причина</th>
              <th className="px-4 py-3">Статус</th>
              <th className="px-4 py-3 text-right">Кредит</th>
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
            ) : returns.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-espresso-700">
                  Возвратов нет
                </td>
              </tr>
            ) : (
              returns.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-3 font-extrabold text-espresso-950">{r.return_number}</td>
                  <td className="px-4 py-3 text-xs">{r.return_type}</td>
                  <td className="px-4 py-3 text-xs text-espresso-800">{r.reason}</td>
                  <td className="px-4 py-3">
                    <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-xs font-bold">
                      {r.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right font-extrabold text-amberbrand-700">
                    {r.total_credit_amount} ₸
                  </td>
                  <td className="px-4 py-3 text-right">
                    {r.status === "PENDING" && (
                      <div className="flex justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => approveMut.mutate(r.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-bold text-white"
                        >
                          <Check className="h-3.5 w-3.5" /> Одобрить
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            const reason = window.prompt("Причина отклонения:");
                            if (reason) rejectMut.mutate({ id: r.id, reason });
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-red-300 px-2.5 py-1 text-xs font-bold text-red-700"
                        >
                          <X className="h-3.5 w-3.5" /> Отклонить
                        </button>
                      </div>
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
