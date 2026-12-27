"use client";

import { useLocale } from "@/lib/i18n";

export function LocaleSwitcher() {
  const { locale, setLocale } = useLocale();

  return (
    <div
      className="inline-flex items-center rounded-lg border border-cream-300 bg-cream-50 p-0.5 text-xs font-semibold"
      role="group"
      aria-label="Language switcher"
    >
      <button
        type="button"
        onClick={() => setLocale("ru")}
        className={`rounded-md px-2.5 py-1 transition-colors ${
          locale === "ru"
            ? "bg-espresso-900 text-cream-50"
            : "text-espresso-700 hover:bg-cream-200"
        }`}
      >
        RU
      </button>
      <button
        type="button"
        onClick={() => setLocale("kk")}
        className={`rounded-md px-2.5 py-1 transition-colors ${
          locale === "kk"
            ? "bg-espresso-900 text-cream-50"
            : "text-espresso-700 hover:bg-cream-200"
        }`}
      >
        KK
      </button>
    </div>
  );
}
