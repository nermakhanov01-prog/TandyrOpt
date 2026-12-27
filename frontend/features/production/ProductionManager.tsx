"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileText, Flame, Plus, RefreshCw } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";

interface PlanItem {
  id: string;
  product_id: string;
  product_sku: string;
  product_name_ru: string;
  unit: string;
  ordered_qty: string;
  reserve_qty: string;
  planned_qty: string;
  produced_qty: string;
  defect_qty: string;
  good_qty: string;
  shortage_qty: string;
  surplus_qty: string;
  status: string;
}

interface ProductionPlan {
  id: string;
  production_date: string;
  delivery_date: string;
  status: string;
  revision_number: number;
  diff_summary_json: { changes?: Array<{ sku: string; delta: string }> } | null;
  linked_order_count: number;
  items: PlanItem[];
}

export function ProductionManager({ bakerMode = false }: { bakerMode?: boolean }) {
  const queryClient = useQueryClient();
  const [deliveryDate, setDeliveryDate] = useState(
    new Date(Date.now() + 86400000).toISOString().slice(0, 10)
  );
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [batchQty, setBatchQty] = useState<Record<string, { prod: string; def: string }>>({});

  const { data: plans = [], isLoading } = useQuery({
    queryKey: ["admin", "production", "plans"],
    queryFn: () => apiFetch<ProductionPlan[]>("/v1/admin/production/plans"),
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      apiFetch<ProductionPlan>("/v1/admin/production/plans/generate", {
        method: "POST",
        body: JSON.stringify({ delivery_date: deliveryDate }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "production"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка генерации плана"),
  });

  const batchMutation = useMutation({
    mutationFn: ({
      planId,
      productId,
      produced_qty,
      defect_qty,
    }: {
      planId: string;
      productId: string;
      produced_qty: string;
      defect_qty: string;
    }) =>
      apiFetch(`/v1/admin/production/plans/${planId}/batches`, {
        method: "POST",
        body: JSON.stringify({
          product_id: productId,
          produced_qty,
          defect_qty: defect_qty || "0",
        }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "production"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка ввода партии"),
  });

  const completeMutation = useMutation({
    mutationFn: (planId: string) =>
      apiFetch(`/v1/admin/production/plans/${planId}/complete`, { method: "POST" }),
    onSuccess: () => {
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["admin", "production"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка завершения"),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
            <Flame className="h-6 w-6 text-amberbrand-600" />
            {bakerMode ? "Рабочее место пекаря" : "Производство и выпуск"}
          </h1>
          <p className="text-sm text-espresso-700">
            Агрегация подтверждённых заказов, резерв, учёт партий и брака, дефициты
          </p>
        </div>

        {!bakerMode && (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="date"
              value={deliveryDate}
              onChange={(e) => setDeliveryDate(e.target.value)}
              className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
            />
            <button
              type="button"
              onClick={() => generateMutation.mutate()}
              disabled={generateMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white shadow-sm hover:bg-amberbrand-600"
            >
              <RefreshCw className="h-4 w-4" /> Сформировать / обновить план
            </button>
          </div>
        )}
      </div>

      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}

      {isLoading ? (
        <div className="rounded-2xl border border-cream-300 bg-white p-8 text-center text-espresso-700">
          Загрузка планов производства...
        </div>
      ) : plans.length === 0 ? (
        <div className="rounded-2xl border border-cream-300 bg-white p-8 text-center text-espresso-700">
          Активных планов производства пока нет. Подтвердите заказы и нажмите «Сформировать план».
        </div>
      ) : (
        plans.map((plan) => (
          <section
            key={plan.id}
            className="rounded-3xl border border-cream-300 bg-white p-5 shadow-sm"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-cream-200 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-lg font-extrabold text-espresso-950">
                    Доставка {plan.delivery_date}
                  </span>
                  <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-xs font-bold text-espresso-900">
                    Rev {plan.revision_number}
                  </span>
                  <span className="rounded-full bg-amberbrand-100 px-2.5 py-0.5 text-xs font-bold text-amberbrand-900">
                    {plan.status}
                  </span>
                </div>
                <p className="mt-1 text-xs text-espresso-700">
                  Связано заказов: {plan.linked_order_count}
                  {plan.diff_summary_json?.changes?.length
                    ? ` · Изменения: ${plan.diff_summary_json.changes
                        .map((c) => `${c.sku} (${c.delta})`)
                        .join(", ")}`
                    : ""}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <a
                  href={`/api/v1/admin/production/plans/${plan.id}/sheet.pdf`}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-cream-300 px-3 py-2 text-xs font-bold text-espresso-900 hover:bg-cream-100"
                >
                  <FileText className="h-4 w-4" /> Ведомость PDF
                </a>
                {plan.status === "IN_PROGRESS" && (
                  <button
                    type="button"
                    onClick={() => completeMutation.mutate(plan.id)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-700"
                  >
                    <CheckCircle2 className="h-4 w-4" /> Завершить смену
                  </button>
                )}
              </div>
            </div>

            <div className="mt-4 grid gap-3 md:grid-cols-2">
              {plan.items.map((item) => {
                const key = `${plan.id}:${item.product_id}`;
                const inputs = batchQty[key] ?? { prod: "", def: "0" };
                return (
                  <div
                    key={item.id}
                    className="rounded-2xl border border-cream-200 bg-cream-50/70 p-4"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-extrabold text-espresso-950">
                          {item.product_name_ru}
                        </div>
                        <div className="text-xs text-espresso-700">
                          {item.product_sku} · Заказ: {item.ordered_qty} + Резерв:{" "}
                          {item.reserve_qty} = План: <strong>{item.planned_qty}</strong>
                        </div>
                      </div>
                      <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-bold text-espresso-900">
                        {item.status}
                      </span>
                    </div>

                    <div className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
                      <div className="rounded-xl bg-white p-2">
                        <div className="text-espresso-700">Годных</div>
                        <div className="text-base font-extrabold text-emerald-700">
                          {item.good_qty}
                        </div>
                      </div>
                      <div className="rounded-xl bg-white p-2">
                        <div className="text-espresso-700">Брак</div>
                        <div className="text-base font-extrabold text-red-700">
                          {item.defect_qty}
                        </div>
                      </div>
                      <div className="rounded-xl bg-white p-2">
                        <div className="text-espresso-700">Дефицит</div>
                        <div className="text-base font-extrabold text-amberbrand-700">
                          {item.shortage_qty}
                        </div>
                      </div>
                    </div>

                    {plan.status === "IN_PROGRESS" && (
                      <div className="mt-3 flex items-center gap-2">
                        <input
                          type="number"
                          step="any"
                          placeholder="Выпуск"
                          value={inputs.prod}
                          onChange={(e) =>
                            setBatchQty((prev) => ({
                              ...prev,
                              [key]: { ...inputs, prod: e.target.value },
                            }))
                          }
                          className="w-24 rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-bold"
                        />
                        <input
                          type="number"
                          step="any"
                          placeholder="Брак"
                          value={inputs.def}
                          onChange={(e) =>
                            setBatchQty((prev) => ({
                              ...prev,
                              [key]: { ...inputs, def: e.target.value },
                            }))
                          }
                          className="w-20 rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                        />
                        <button
                          type="button"
                          onClick={() => {
                            if (!inputs.prod) return;
                            batchMutation.mutate({
                              planId: plan.id,
                              productId: item.product_id,
                              produced_qty: inputs.prod,
                              defect_qty: inputs.def || "0",
                            });
                            setBatchQty((prev) => ({ ...prev, [key]: { prod: "", def: "0" } }));
                          }}
                          className="inline-flex flex-1 items-center justify-center gap-1 rounded-xl bg-espresso-900 px-3 py-2 text-xs font-bold text-white hover:bg-espresso-800"
                        >
                          <Plus className="h-4 w-4" /> Партия
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        ))
      )}
    </div>
  );
}
