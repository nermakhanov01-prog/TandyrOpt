"use client";

import { useQuery } from "@tanstack/react-query";
import { OrderContainer } from "@/features/order/OrderContainer";
import { apiFetch } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { CustomerSession } from "@/types/api";

export default function CustomerOrderPortalPage() {
  const { t, l } = useLocale();
  const { data: session, isLoading, error } = useQuery({
    queryKey: ["customer", "me"],
    queryFn: () => apiFetch<CustomerSession>("/v1/customer/me"),
    retry: false,
  });

  if (isLoading) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-cream-100 text-espresso-700">
        {t("common.loading")}
      </main>
    );
  }

  if (error || !session) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-cream-100 p-4 text-center">
        <div className="max-w-md rounded-3xl border border-cream-300 bg-cream-50 p-8 shadow-sm">
          <h1 className="text-xl font-extrabold text-espresso-950">{l("Сессия покупателя не активна", "Сатып алушы сессиясы белсенді емес")}</h1>
          <p className="mt-2 text-sm text-espresso-700">
            {l("Откройте вашу персональную ссылку, полученную от пекарни.", "Наубайханадан алған жеке сілтемеңізді ашыңыз.")}
          </p>
        </div>
      </main>
    );
  }

  return <OrderContainer session={session} />;
}
