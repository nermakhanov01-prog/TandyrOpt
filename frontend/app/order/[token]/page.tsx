"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ChefHat, ShieldAlert } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiClientError, apiFetch, errorMessage } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { CustomerSession } from "@/types/api";

export default function CustomerPersonalLinkExchangePage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const { l } = useLocale();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);
  const rawToken = params?.token;

  useEffect(() => {
    if (!rawToken || started.current) return;
    started.current = true;
    (async () => {
      try {
        await apiFetch<CustomerSession>("/v1/customer/session", {
          method: "POST",
          body: JSON.stringify({ token: rawToken }),
        });
        qc.removeQueries({ queryKey: ["customer"] });
        // Immediately scrub raw token from browser history and Referer
        router.replace("/order");
      } catch (err) {
        setError(err instanceof ApiClientError ? errorMessage(err) : "");
      }
    })();
  }, [rawToken, router, qc]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-cream-100 p-4 text-espresso-900">
      <div className="w-full max-w-md rounded-3xl border border-cream-300 bg-cream-50 p-8 text-center shadow-sm">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amberbrand-500 text-white">
          {error !== null ? <ShieldAlert className="h-6 w-6" /> : <ChefHat className="h-6 w-6" />}
        </div>
        {error !== null ? (
          <>
            <h1 className="mt-4 text-xl font-extrabold text-espresso-950">{l("Доступ ограничен", "Кіру шектелген")}</h1>
            <p className="mt-2 text-sm text-espresso-700">{error || l("Персональная ссылка недействительна или была отозвана.", "Жеке сілтеме жарамсыз немесе қайтарып алынған.")}</p>
            <p className="mt-4 text-xs text-espresso-700">
              {l("Обратитесь к менеджеру пекарни для получения новой персональной ссылки.", "Жаңа жеке сілтеме алу үшін наубайхана менеджеріне хабарласыңыз.")}
            </p>
          </>
        ) : (
          <>
            <h1 className="mt-4 text-xl font-extrabold text-espresso-950">
              {l("Проверка персональной ссылки...", "Жеке сілтеме тексерілуде...")}
            </h1>
            <p className="mt-2 text-sm text-espresso-700">{l("Открываем ваш личный кабинет заказа", "Тапсырыс беру кабинеті ашылуда")}</p>
          </>
        )}
      </div>
    </main>
  );
}
