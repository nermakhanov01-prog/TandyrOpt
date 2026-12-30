"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import kk from "@/locales/kk.json";
import ru from "@/locales/ru.json";
import type { Locale } from "@/types/api";

const dictionaries = { ru, kk } as const;

interface LocaleContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  t: (path: string) => string;
  /** Inline bilingual label. */
  l: (ru: string, kk: string) => string;
}

const LocaleContext = createContext<LocaleContextValue | null>(null);

function resolveKey(obj: Record<string, unknown>, path: string): string {
  const parts = path.split(".");
  let current: unknown = obj;
  for (const part of parts) {
    if (current && typeof current === "object" && part in current) {
      current = (current as Record<string, unknown>)[part];
    } else {
      return path;
    }
  }
  return typeof current === "string" ? current : path;
}

export function LocaleProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("ru");

  useEffect(() => {
    const saved = window.localStorage.getItem("tandyropt_locale");
    if (saved === "ru" || saved === "kk") {
      setLocaleState(saved);
      document.documentElement.lang = saved;
    }
  }, []);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    if (typeof document !== "undefined") {
      document.documentElement.lang = next;
      window.localStorage.setItem("tandyropt_locale", next);
    }
  }, []);

  const l = useCallback((ruText: string, kkText: string) => (locale === "kk" ? kkText : ruText), [locale]);

  const t = useCallback(
    (path: string) => resolveKey(dictionaries[locale] as unknown as Record<string, unknown>, path),
    [locale]
  );

  return (
    <LocaleContext.Provider value={{ locale, setLocale, t, l }}>
      {children}
    </LocaleContext.Provider>
  );
}

export function useLocale(): LocaleContextValue {
  const ctx = useContext(LocaleContext);
  if (!ctx) {
    throw new Error("useLocale must be used inside LocaleProvider");
  }
  return ctx;
}
