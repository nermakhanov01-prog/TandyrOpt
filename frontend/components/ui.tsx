"use client";

import React, { useCallback, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiClientError, apiFetch, errorMessage, formatMoneyKzt, newIdempotencyKey } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { AuthenticatedUser, Customer, Product } from "@/types/api";

export const inputCls =
  "w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm text-espresso-950 outline-none focus:border-amberbrand-500 disabled:bg-cream-100";

export const inputAuto = inputCls.replace("w-full ", "");

export function useMe() {
  return useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<AuthenticatedUser>("/v1/auth/me"),
    retry: false,
  });
}

export function useApi<T>(path: string | null, key?: string) {
  return useQuery({
    queryKey: ["api", key ?? path, path],
    queryFn: () => apiFetch<T>(path as string),
    enabled: path !== null,
  });
}

export function useCustomers(enabled = true) {
  return useApi<Customer[]>(enabled ? "/v1/admin/customers" : null);
}

export function useProducts(enabled = true) {
  return useApi<Product[]>(enabled ? "/v1/admin/products" : null);
}

/** Runs a mutation, refreshes all cached API data and keeps one idempotency key across network failures. */
export function useAction() {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const keys = useRef(new Map<string, string>());

  const run = useCallback(
    async <T = unknown,>(
      path: string,
      body?: unknown,
      opts: { method?: string; idempotent?: boolean; success?: string } = {}
    ): Promise<T | undefined> => {
      setBusy(true);
      setError(null);
      setNotice(null);
      const payload = body === undefined ? undefined : JSON.stringify(body);
      const sig = `${path}|${payload}`;
      const headers: Record<string, string> = {};
      if (opts.idempotent) {
        const k = keys.current.get(sig) ?? newIdempotencyKey();
        keys.current.set(sig, k);
        headers["Idempotency-Key"] = k;
      }
      try {
        const res = await apiFetch<T>(path, { method: opts.method ?? "POST", body: payload, headers });
        keys.current.delete(sig);
        await qc.invalidateQueries({ queryKey: ["api"] });
        if (opts.success) setNotice(opts.success);
        return res;
      } catch (err) {
        if (err instanceof ApiClientError && err.status < 500) keys.current.delete(sig);
        setError(errorMessage(err));
        return undefined;
      } finally {
        setBusy(false);
      }
    },
    [qc]
  );
  return { run, busy, error, notice, setError };
}

export function Feedback({ error, notice }: { error?: string | null; notice?: string | null }) {
  if (error)
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
        {error}
      </div>
    );
  if (notice)
    return (
      <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
        {notice}
      </div>
    );
  return null;
}

export function QueryState({ q, empty }: { q: { isLoading: boolean; error: unknown; data?: unknown }; empty?: string }) {
  const { t, l } = useLocale();
  if (q.isLoading) return <p className="py-4 text-sm text-espresso-700">{t("common.loading")}</p>;
  if (q.error) return <Feedback error={errorMessage(q.error)} />;
  if (Array.isArray(q.data) && q.data.length === 0)
    return <p className="py-4 text-sm text-espresso-700">{empty ?? l("Нет данных", "Деректер жоқ")}</p>;
  return null;
}

export function Card({ title, actions, children, className = "" }: {
  title?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-2xl border border-cream-300 bg-cream-50 p-4 sm:p-5 ${className}`}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-bold text-espresso-950">{title}</h2>}
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Page({ title, actions, children }: { title: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold text-espresso-950">{title}</h1>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  );
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" };
export function Btn({ variant = "primary", className = "", type = "button", ...rest }: BtnProps) {
  const v = {
    primary: "bg-amberbrand-500 text-white hover:bg-amberbrand-600",
    secondary: "border border-cream-300 bg-white text-espresso-900 hover:bg-cream-200",
    danger: "border border-red-200 bg-red-50 text-red-800 hover:bg-red-100",
  }[variant];
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-semibold transition disabled:opacity-50 ${v} ${className}`}
      {...rest}
    />
  );
}

export function Field({ label, children, className = "" }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={`block text-xs font-semibold text-espresso-800 ${className}`}>
      <span className="mb-1 block">{label}</span>
      {children}
    </label>
  );
}

export function Money({ v }: { v: string | null | undefined }) {
  return <span className="whitespace-nowrap tabular-nums">{formatMoneyKzt(v ?? "0")} ₸</span>;
}

const TONES: Record<string, string> = {
  CONFIRMED: "bg-emerald-100 text-emerald-800",
  APPROVED: "bg-emerald-100 text-emerald-800",
  DELIVERED: "bg-emerald-100 text-emerald-800",
  DELIVERED_FULL: "bg-emerald-100 text-emerald-800",
  COMPLETED: "bg-emerald-100 text-emerald-800",
  PAID: "bg-emerald-100 text-emerald-800",
  READY: "bg-sky-100 text-sky-800",
  DISPATCHED: "bg-sky-100 text-sky-800",
  PENDING: "bg-amber-100 text-amber-800",
  SUBMITTED: "bg-amber-100 text-amber-800",
  CANCELLED: "bg-red-100 text-red-800",
  REJECTED: "bg-red-100 text-red-800",
  REVERSED: "bg-red-100 text-red-800",
  DISCREPANCY: "bg-red-100 text-red-800",
};

export function useLabel() {
  const { l } = useLocale();
  return (code: string) => {
    const x = STATUS_LABELS[code];
    return x ? l(x[0], x[1]) : code;
  };
}

export function Badge({ s }: { s: string }) {
  const { l } = useLocale();
  const label = STATUS_LABELS[s];
  return (
    <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ${TONES[s] ?? "bg-cream-200 text-espresso-800"}`}>
      {label ? l(label[0], label[1]) : s}
    </span>
  );
}

export const STATUS_LABELS: Record<string, [string, string]> = {
  DRAFT: ["Черновик", "Жоба"],
  SUBMITTED: ["Новый", "Жаңа"],
  CONFIRMED: ["Подтверждён", "Расталды"],
  IN_PRODUCTION: ["В производстве", "Өндірісте"],
  READY: ["Готов", "Дайын"],
  DISPATCHED: ["В пути", "Жолда"],
  DELIVERED: ["Доставлен", "Жеткізілді"],
  PARTIALLY_DELIVERED: ["Частично доставлен", "Ішінара жеткізілді"],
  CANCELLED: ["Отменён", "Бас тартылды"],
  UNPAID: ["Не оплачен", "Төленбеген"],
  PARTIALLY_PAID: ["Частично оплачен", "Ішінара төленген"],
  PAID: ["Оплачен", "Төленді"],
  OVERPAID: ["Переплата", "Артық төлем"],
  PENDING: ["Ожидает", "Күтуде"],
  APPROVED: ["Одобрен", "Мақұлданды"],
  REJECTED: ["Отклонён", "Қабылданбады"],
  REVERSED: ["Сторно", "Кері қайтарылды"],
  LOADED: ["Загружен", "Тиелді"],
  IN_TRANSIT: ["В пути", "Жолда"],
  IN_PROGRESS: ["В работе", "Орындалуда"],
  COMPLETED: ["Завершён", "Аяқталды"],
  DELIVERED_FULL: ["Доставлено", "Жеткізілді"],
  DELIVERED_PARTIAL: ["Частично", "Ішінара"],
  SHOP_CLOSED: ["Магазин закрыт", "Дүкен жабық"],
  CUSTOMER_REFUSED: ["Отказ", "Бас тарту"],
  WITH_DRIVER: ["У водителя", "Жүргізушіде"],
  HANDED_OVER: ["Сдано", "Тапсырылды"],
  DISCREPANCY: ["Расхождение", "Айырмашылық"],
  OPENING_BALANCE: ["Начальный остаток", "Бастапқы қалдық"],
  DELIVERY_CHARGE: ["Поставка", "Жеткізу"],
  PAYMENT: ["Оплата", "Төлем"],
  RETURN_CREDIT: ["Возврат", "Қайтару"],
  DISCOUNT_CREDIT: ["Скидка", "Жеңілдік"],
  REFUND: ["Возврат денег", "Ақша қайтару"],
  ADJUSTMENT: ["Корректировка", "Түзету"],
  MANUAL_ADJUSTMENT_DEBIT: ["Корректировка +", "Түзету +"],
  MANUAL_ADJUSTMENT_CREDIT: ["Корректировка −", "Түзету −"],
  REVERSAL: ["Сторно", "Сторно"],
  PENALTY: ["Штраф", "Айыппұл"],
  SENT: ["Отправлено", "Жіберілді"],
  DISMISSED: ["Скрыто", "Жасырылды"],
  SUPERSEDED: ["Заменён", "Ауыстырылды"],
  OPENING: ["Входящий остаток", "Кіріс қалдығы"],
  CLOSING: ["Исходящий остаток", "Шығыс қалдығы"],
  CASH: ["Наличные", "Қолма-қол"],
  BANK_TRANSFER: ["Перевод", "Аударым"],
  KASPI_TRANSFER: ["Kaspi", "Kaspi"],
  CARD: ["Карта", "Карта"],
  QR: ["Kaspi QR", "Kaspi QR"],
  INVOICE: ["Счёт на оплату", "Төлем шоты"],
  MIXED: ["Смешанная", "Аралас"],
  CURRENT_DELIVERY: ["Текущая поставка", "Ағымдағы жеткізу"],
  PRIOR_DELIVERY: ["Прошлая поставка", "Алдыңғы жеткізу"],
};

export function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-cream-300 text-xs uppercase text-espresso-700">
            {head.map((h, i) => (
              <th key={i} className="whitespace-nowrap px-2 py-2 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-cream-200 [&_td]:px-2 [&_td]:py-2 [&_td]:align-top">{children}</tbody>
      </table>
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-3 sm:p-8" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-2xl rounded-2xl bg-cream-50 p-5 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between gap-2">
          <h2 className="text-lg font-bold">{title}</h2>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-lg px-2 py-1 text-xl leading-none hover:bg-cream-200">×</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function CustomerSelect({ value, onChange, allowAll }: { value: string; onChange: (v: string) => void; allowAll?: boolean }) {
  const { l } = useLocale();
  const customers = useCustomers();
  return (
    <select className={inputCls} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{allowAll ? l("Все клиенты", "Барлық клиенттер") : l("Выберите клиента", "Клиентті таңдаңыз")}</option>
      {customers.data?.map((c) => (
        <option key={c.id} value={c.id}>{c.shop_name}</option>
      ))}
    </select>
  );
}

export function useCustomerName() {
  const customers = useCustomers();
  const map = new Map(customers.data?.map((c) => [c.id, c.shop_name]));
  return (id: string | null | undefined) => (id ? map.get(id) ?? "…" : "—");
}

export function ReasonModal({ title, busy, error, onClose, onSubmit }: {
  title: string; busy: boolean; error?: string | null; onClose: () => void; onSubmit: (reason: string) => void;
}) {
  const { l, t } = useLocale();
  const [reason, setReason] = useState("");
  return (
    <Modal title={title} onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSubmit(reason.trim()); }}>
        <Field label={l("Причина", "Себебі")}>
          <textarea required minLength={3} rows={3} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <Feedback error={error} />
        <Btn type="submit" disabled={busy || reason.trim().length < 3}>{t("common.save")}</Btn>
      </form>
    </Modal>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: [T, string][] }) {
  return (
    <div role="tablist" className="flex flex-wrap gap-2">
      {items.map(([k, label]) => (
        <Btn key={k} role="tab" aria-selected={value === k} variant={value === k ? "primary" : "secondary"} onClick={() => onChange(k)}>{label}</Btn>
      ))}
    </div>
  );
}
