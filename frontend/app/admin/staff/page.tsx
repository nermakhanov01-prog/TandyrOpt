"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Shield } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";

interface StaffRow {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
}

export default function AdminStaffPage() {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("OPERATOR");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: staff = [] } = useQuery({
    queryKey: ["admin", "staff"],
    queryFn: () => apiFetch<StaffRow[]>("/v1/admin/staff"),
  });

  const createStaff = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/staff", {
        method: "POST",
        body: JSON.stringify({ email, full_name: fullName, password, role }),
      }),
    onSuccess: () => {
      setEmail("");
      setFullName("");
      setPassword("");
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "staff"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка создания"),
  });

  return (
    <div className="space-y-5">
      <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
        <Shield className="h-6 w-6 text-amberbrand-600" /> Персонал и роли (RBAC)
      </h1>
      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          createStaff.mutate();
        }}
        className="grid gap-3 rounded-2xl border border-cream-300 bg-white p-4 shadow-sm sm:grid-cols-5"
      >
        <input
          required
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        />
        <input
          required
          placeholder="ФИО"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        />
        <input
          required
          type="password"
          minLength={8}
          placeholder="Пароль (8+)"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        />
        <select
          value={role}
          onChange={(e) => setRole(e.target.value)}
          className="rounded-xl border border-cream-300 px-3 py-2 text-sm"
        >
          {["OWNER", "ADMIN", "OPERATOR", "BAKER", "DRIVER", "ACCOUNTANT"].map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1 rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white"
        >
          <Plus className="h-4 w-4" /> Добавить
        </button>
      </form>

      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-cream-300 bg-cream-50 text-xs font-bold uppercase text-espresso-700">
            <tr>
              <th className="px-4 py-3">ФИО</th>
              <th className="px-4 py-3">Email</th>
              <th className="px-4 py-3">Роль</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-cream-200">
            {staff.map((s) => (
              <tr key={s.user_id}>
                <td className="px-4 py-3 font-bold text-espresso-950">{s.full_name}</td>
                <td className="px-4 py-3 text-xs">{s.email}</td>
                <td className="px-4 py-3">
                  <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-xs font-bold">
                    {s.role}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
