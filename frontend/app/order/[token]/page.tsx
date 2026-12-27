"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ChefHat, ShieldAlert } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";
import type { CustomerSession } from "@/types/api";

export default function CustomerPersonalLinkExchangePage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const rawToken = params?.token;
    if (!rawToken) return;

    let cancelled = false;
    (async () => {
      try {
        await apiFetch<CustomerSession>("/v1/customer/session", {
          method: "POST",
          body: JSON.stringify({ token: rawToken }),
        });
        if (!cancelled) {
          // Immediately scrub raw token from browser history and Referer
          router.replace("/order");
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof ApiClientError
              ? err.message
              : "Персональная ссылка недействительна или была отозвана."
          );
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [params, router]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-cream-100 p-4 text-espresso-900">
      <div className="w-full max-w-md rounded-3xl border border-cream-300 bg-cream-50 p-8 text-center shadow-sm">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amberbrand-500 text-white">
          {error ? <ShieldAlert className="h-6 w-6" /> : <ChefHat className="h-6 w-6" />}
        </div>
        {error ? (
          <>
            <h1 className="mt-4 text-xl font-extrabold text-espresso-950">Доступ ограничен</h1>
            <p className="mt-2 text-sm text-espresso-700">{error}</p>
            <p className="mt-4 text-xs text-espresso-700">
              Обратитесь к менеджеру пекарни для получения новой персональной ссылки.
            </p>
          </>
        ) : (
          <>
            <h1 className="mt-4 text-xl font-extrabold text-espresso-950">
              Проверка персональной ссылки...
            </h1>
            <p className="mt-2 text-sm text-espresso-700">Открываем ваш личный кабинет заказа</p>
          </>
        )}
      </div>
    </main>
  );
}
