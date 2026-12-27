"use client";

import Link from "next/link";
import { ChefHat, ClipboardList, ShieldCheck, Truck } from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { useLocale } from "@/lib/i18n";

export default function HomePage() {
  const { t } = useLocale();

  return (
    <main className="min-h-screen bg-cream-100 text-espresso-900">
      <header className="mx-auto flex max-w-5xl items-center justify-between px-4 py-6">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amberbrand-500 text-white shadow-sm">
            <ChefHat className="h-5 w-5" />
          </div>
          <div>
            <div className="text-lg font-bold tracking-tight">{t("brand.name")}</div>
            <div className="text-xs text-espresso-700">
              {t("brand.pilot")} · {t("brand.tagline")}
            </div>
          </div>
        </div>
        <LocaleSwitcher />
      </header>

      <section className="mx-auto max-w-5xl px-4 py-12">
        <div className="rounded-3xl border border-cream-300 bg-cream-50 p-8 shadow-sm md:p-12">
          <span className="inline-flex items-center rounded-full bg-amberbrand-500/15 px-3 py-1 text-xs font-semibold text-amberbrand-700">
            HAN-NAN · Mini-SaaS v1.0
          </span>
          <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-espresso-950 md:text-4xl">
            {t("brand.name")} — {t("brand.tagline")}
          </h1>
          <p className="mt-3 max-w-2xl text-base text-espresso-700">
            Единая система приема оптовых заказов, ночного производственного планирования,
            логистики водителей и неизменяемого финансового регистра взаиморасчетов (KZT).
          </p>

          <div className="mt-8 grid gap-4 sm:grid-cols-3">
            <Link
              href="/login"
              className="group flex flex-col justify-between rounded-2xl border border-cream-300 bg-white p-5 transition hover:border-amberbrand-500 hover:shadow-md"
            >
              <ShieldCheck className="h-7 w-7 text-amberbrand-600" />
              <div className="mt-4">
                <div className="font-bold text-espresso-950">{t("auth.title")}</div>
                <div className="mt-1 text-xs text-espresso-700">
                  Владелец, администратор, оператор, бухгалтер
                </div>
              </div>
            </Link>

            <Link
              href="/admin/products"
              className="group flex flex-col justify-between rounded-2xl border border-cream-300 bg-white p-5 transition hover:border-amberbrand-500 hover:shadow-md"
            >
              <ClipboardList className="h-7 w-7 text-amberbrand-600" />
              <div className="mt-4">
                <div className="font-bold text-espresso-950">{t("products.title")}</div>
                <div className="mt-1 text-xs text-espresso-700">
                  Stage 1 · Каталог товаров RU / KK, шт / уп / кг
                </div>
              </div>
            </Link>

            <div className="flex flex-col justify-between rounded-2xl border border-dashed border-cream-300 bg-cream-100/70 p-5 opacity-80">
              <Truck className="h-7 w-7 text-espresso-700" />
              <div className="mt-4">
                <div className="font-bold text-espresso-900">
                  Персональные ссылки · Пекарь · Водитель
                </div>
                <div className="mt-1 text-xs text-espresso-700">
                  Активируются на Stages 2–6 по плану реализации
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}
