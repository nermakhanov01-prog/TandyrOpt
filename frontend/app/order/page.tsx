"use client";

import { useQuery } from "@tanstack/react-query";
import { ChefHat, MapPin, ShieldCheck } from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { apiFetch } from "@/lib/api";
import type { CustomerSession } from "@/types/api";

export default function CustomerOrderPortalPage() {
  const { data: session, isLoading, error } = useQuery({
    queryKey: ["customer", "me"],
    queryFn: () => apiFetch<CustomerSession>("/v1/customer/me"),
    retry: false,
  });

  if (isLoading) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-cream-100 text-espresso-700">
        Загрузка...
      </main>
    );
  }

  if (error || !session) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-cream-100 p-4 text-center">
        <div className="max-w-md rounded-3xl border border-cream-300 bg-cream-50 p-8 shadow-sm">
          <h1 className="text-xl font-extrabold text-espresso-950">Сессия покупателя не активна</h1>
          <p className="mt-2 text-sm text-espresso-700">
            Откройте вашу персональную ссылку, полученную от пекарни.
          </p>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-cream-100 text-espresso-900">
      <header className="border-b border-cream-300 bg-cream-50">
        <div className="mx-auto flex max-w-2xl items-center justify-between px-4 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-amberbrand-500 text-white">
              <ChefHat className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-extrabold text-espresso-950">{session.tenant_name}</div>
              <div className="text-xs text-espresso-700">{session.shop_name}</div>
            </div>
          </div>
          <LocaleSwitcher />
        </div>
      </header>

      <section className="mx-auto max-w-2xl space-y-4 px-4 py-6">
        <div className="rounded-3xl border border-cream-300 bg-cream-50 p-6 shadow-sm">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-900">
            <ShieldCheck className="h-3.5 w-3.5" />
            Защищенная сессия активна
          </div>
          <h1 className="mt-3 text-2xl font-extrabold text-espresso-950">
            Здравствуйте, {session.contact_person}!
          </h1>
          <p className="mt-1 text-sm text-espresso-700">
            Точки доставки для {session.shop_name}:
          </p>
          <div className="mt-4 space-y-2">
            {session.locations.map((loc) => (
              <div
                key={loc.id}
                className="flex items-start gap-2 rounded-2xl border border-cream-200 bg-white p-3 text-sm"
              >
                <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-amberbrand-600" />
                <div>
                  <div className="font-bold text-espresso-950">{loc.label}</div>
                  <div className="text-xs text-espresso-700">{loc.address}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
