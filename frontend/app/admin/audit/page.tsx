"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface AuditRow {
  id: string;
  actor_type: string;
  actor_role: string | null;
  action: string;
  entity_type: string;
  reason: string | null;
  created_at: string;
}

export default function AdminAuditPage() {
  const { data: logs = [], isLoading } = useQuery({
    queryKey: ["admin", "audit"],
    queryFn: () => apiFetch<AuditRow[]>("/v1/admin/audit"),
  });

  return (
    <div className="space-y-5">
      <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
        <FileText className="h-6 w-6 text-amberbrand-600" /> Журнал аудита
      </h1>
      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-cream-300 bg-cream-50 font-bold uppercase text-espresso-700">
            <tr>
              <th className="px-4 py-3">Время (UTC)</th>
              <th className="px-4 py-3">Роль</th>
              <th className="px-4 py-3">Событие</th>
              <th className="px-4 py-3">Сущность</th>
              <th className="px-4 py-3">Причина</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-cream-200">
            {isLoading ? (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-espresso-700">
                  Загрузка...
                </td>
              </tr>
            ) : (
              logs.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-2.5 whitespace-nowrap">{l.created_at}</td>
                  <td className="px-4 py-2.5 font-bold">{l.actor_role ?? l.actor_type}</td>
                  <td className="px-4 py-2.5 font-extrabold text-espresso-950">{l.action}</td>
                  <td className="px-4 py-2.5">{l.entity_type}</td>
                  <td className="px-4 py-2.5 text-espresso-700">{l.reason ?? "—"}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
