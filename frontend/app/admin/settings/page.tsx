"use client";

import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, Settings } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface TenantSettingsData {
  timezone: string;
  order_cutoff_time: string;
  cutoff_lead_days: number;
  allow_operator_post_cutoff_edit: boolean;
  default_locale: string;
}

export default function AdminSettingsPage() {
  const qc = useQueryClient();
  const { data } = useQuery({
    queryKey: ["admin", "tenant-settings"],
    queryFn: () => apiFetch<TenantSettingsData>("/v1/admin/tenant/settings"),
  });

  const [cutoff, setCutoff] = useState("21:00:00");
  const [allowOp, setAllowOp] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (data) {
      setCutoff(data.order_cutoff_time);
      setAllowOp(data.allow_operator_post_cutoff_edit);
    }
  }, [data]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/tenant/settings", {
        method: "PATCH",
        body: JSON.stringify({
          order_cutoff_time: cutoff,
          allow_operator_post_cutoff_edit: allowOp,
        }),
      }),
    onSuccess: () => {
      setSaved(true);
      qc.invalidateQueries({ queryKey: ["admin", "tenant-settings"] });
      setTimeout(() => setSaved(false), 3000);
    },
  });

  return (
    <div className="space-y-5">
      <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
        <Settings className="h-6 w-6 text-amberbrand-600" /> Настройки пекарни
      </h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          saveMut.mutate();
        }}
        className="max-w-xl space-y-4 rounded-2xl border border-cream-300 bg-white p-6 shadow-sm"
      >
        <div>
          <label className="block text-xs font-bold uppercase text-espresso-700">Часовой пояс</label>
          <div className="mt-1 rounded-xl bg-cream-100 px-3 py-2 text-sm font-bold">
            {data?.timezone ?? "Asia/Almaty"}
          </div>
        </div>
        <div>
          <label className="block text-xs font-bold uppercase text-espresso-700">
            Время cutoff приёма заказов (HH:MM:SS)
          </label>
          <input
            value={cutoff}
            onChange={(e) => setCutoff(e.target.value)}
            className="mt-1 w-full rounded-xl border border-cream-300 px-3 py-2 text-sm font-bold"
          />
        </div>
        <label className="flex items-center gap-2 text-sm font-semibold text-espresso-900">
          <input
            type="checkbox"
            checked={allowOp}
            onChange={(e) => setAllowOp(e.target.checked)}
          />
          Разрешить оператору править заказы после cutoff (с обязательной причиной)
        </label>
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-xl bg-amberbrand-500 px-5 py-2.5 text-sm font-bold text-white"
        >
          <Save className="h-4 w-4" /> Сохранить настройки
        </button>
        {saved && <span className="ml-3 text-xs font-bold text-emerald-700">Сохранено!</span>}
      </form>
    </div>
  );
}
