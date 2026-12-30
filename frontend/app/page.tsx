"use client";

import Link from "next/link";
import { ChefHat, ClipboardList, ShieldCheck, Truck } from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { useLocale } from "@/lib/i18n";

export default function HomePage() {
  const { t, l } = useLocale();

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
            {l("Единая система приёма оптовых заказов, ночного производственного планирования, логистики водителей и финансового учёта взаиморасчётов.", "Көтерме тапсырыстарды қабылдау, түнгі өндірісті жоспарлау, жүргізушілер логистикасы және өзара есеп айырысудың бірыңғай жүйесі.")}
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
                  {l("Владелец, администратор, оператор, бухгалтер, пекарь, водитель", "Иесі, әкімші, оператор, бухгалтер, наубайшы, жүргізуші")}
                </div>
              </div>
            </Link>

            <Link
              href="/admin"
              className="group flex flex-col justify-between rounded-2xl border border-cream-300 bg-white p-5 transition hover:border-amberbrand-500 hover:shadow-md"
            >
              <ClipboardList className="h-7 w-7 text-amberbrand-600" />
              <div className="mt-4">
                <div className="font-bold text-espresso-950">{t("nav.dashboard")}</div>
                <div className="mt-1 text-xs text-espresso-700">
                  {l("Заказы, производство и финансы", "Тапсырыстар, өндіріс және қаржы")}
                </div>
              </div>
            </Link>

            <Link
              href="/driver"
              className="group flex flex-col justify-between rounded-2xl border border-cream-300 bg-white p-5 transition hover:border-amberbrand-500 hover:shadow-md"
            >
              <Truck className="h-7 w-7 text-amberbrand-600" />
              <div className="mt-4">
                <div className="font-bold text-espresso-950">{l("Кабинет водителя", "Жүргізуші кабинеті")}</div>
                <div className="mt-1 text-xs text-espresso-700">{l("Маршрутный лист и доставки", "Бағыт парағы және жеткізулер")}</div>
              </div>
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}
