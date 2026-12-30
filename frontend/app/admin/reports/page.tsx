"use client";

import React, { useState } from "react";
import { Btn, Card, CustomerSelect, Feedback, Field, Page, QueryState, STATUS_LABELS, Table, inputCls, useApi, useProducts } from "@/components/ui";
import { localDate } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { Driver, Route } from "@/types/ops";

interface Report { title: string; date_from: string; date_to: string; columns: string[]; rows: Record<string, unknown>[]; truncated: boolean }

const CODES: Record<string, [string, string]> = {
  owner_daily: ["Сводка за день", "Күндік қорытынды"],
  customers: ["Клиенты", "Клиенттер"],
  products: ["Продукция", "Өнімдер"],
  routes: ["Маршруты", "Бағыттар"],
  drivers: ["Водители", "Жүргізушілер"],
  returns: ["Возвраты", "Қайтарулар"],
  payments: ["Оплаты", "Төлемдер"],
  debt_aging: ["Возраст долга", "Қарыз мерзімі"],
  reconciliation_act: ["Акт сверки", "Салыстыру актісі"],
  order_history: ["История заказов", "Тапсырыстар тарихы"],
};

const COLS: Record<string, [string, string]> = {
  Metric: ["Показатель", "Көрсеткіш"], Value: ["Значение", "Мәні"],
  shop_name: ["Клиент", "Клиент"], phone: ["Телефон", "Телефон"], deliveries_count: ["Доставок", "Жеткізулер"],
  sales_total: ["Продажи", "Сатылым"], balance: ["Баланс", "Баланс"], total_overdue: ["Просрочено", "Мерзімі өткен"],
  advance_balance: ["Аванс", "Аванс"], max_days_overdue: ["Дней просрочки", "Кешігу күндері"],
  sku: ["SKU", "SKU"], product_name: ["Товар", "Тауар"], delivered_qty: ["Доставлено", "Жеткізілді"],
  delivered_revenue: ["Выручка", "Түсім"], estimated_gross_margin: ["Валовая маржа", "Жалпы маржа"],
  route_code: ["Код", "Код"], route_name: ["Маршрут", "Бағыт"], orders_count: ["Заказов", "Тапсырыстар"],
  ordered_total: ["Заказано", "Тапсырыс берілді"], delivered_total: ["Доставлено", "Жеткізілді"],
  driver_name: ["Водитель", "Жүргізуші"], dispatches_count: ["Рейсов", "Рейстер"], cash_collected: ["Собрано", "Жиналды"],
  cash_with_driver: ["У водителя", "Жүргізушіде"], return_number: ["№", "№"], return_type: ["Тип", "Түрі"],
  status: ["Статус", "Күйі"], reason: ["Причина", "Себебі"], total_credit_amount: ["Сумма", "Сома"], created_at: ["Создан", "Құрылды"],
  payment_number: ["№", "№"], payment_date: ["Дата", "Күні"], method: ["Способ", "Тәсілі"], amount: ["Сумма", "Сома"],
  not_due: ["Не наступил", "Мерзімі келмеген"], overdue_1_7: ["1–7", "1–7"], overdue_8_14: ["8–14", "8–14"],
  overdue_15_30: ["15–30", "15–30"], overdue_31_plus: ["31+", "31+"], effective_date: ["Дата", "Күні"], entry_seq: ["№", "№"],
  operation_type: ["Операция", "Операция"], amount_signed: ["Сумма", "Сома"], balance_after: ["Баланс", "Баланс"],
  order_number: ["№", "№"], delivery_date: ["Дата", "Күні"], payment_status: ["Оплата", "Төлем"],
  payment_method: ["Способ", "Тәсілі"], total_amount: ["Сумма", "Сома"], revision_number: ["Версия", "Нұсқа"],
};

const METRICS: Record<string, [string, string]> = {
  date: ["Дата", "Күні"], currency: ["Валюта", "Валюта"],
  orders_count: ["Заказов", "Тапсырыстар"], ordered_value: ["Сумма заказов", "Тапсырыс сомасы"],
  deliveries_count: ["Доставок", "Жеткізулер"], delivered_value: ["Сумма доставок", "Жеткізу сомасы"],
  collected_payments: ["Поступления", "Түсімдер"], pending_payments_count: ["Оплаты на проверке", "Тексерудегі төлемдер"],
  approved_returns_value: ["Одобренные возвраты", "Мақұлданған қайтарулар"], total_ar: ["Дебиторка", "Дебиторлық қарыз"],
  overdue_ar: ["Просрочено", "Мерзімі өткен"], customer_advances: ["Авансы клиентов", "Клиент аванстары"],
  cash_with_drivers: ["Наличные у водителей", "Жүргізушілердегі қолма-қол"],
  production_planned_qty: ["План производства", "Өндіріс жоспары"], production_good_qty: ["Годный выпуск", "Жарамды шығарылым"],
  production_defect_qty: ["Брак", "Ақау"], missing_shops_count: ["Магазины без заказа", "Тапсырыссыз дүкендер"],
};

const FILTERS: Record<string, string[]> = {
  owner_daily: [],
  customers: ["customer_id", "route_id"],
  products: ["customer_id", "route_id", "driver_id", "product_id"],
  routes: ["customer_id", "route_id"],
  drivers: ["customer_id", "route_id", "driver_id"],
  returns: ["customer_id"],
  payments: ["customer_id"],
  debt_aging: ["customer_id"],
  reconciliation_act: ["customer_id"],
  order_history: ["customer_id", "route_id"],
};

export default function ReportsPage() {
  const { l, t, locale } = useLocale();
  const today = localDate();
  const [code, setCode] = useState("owner_daily");
  const [f, setF] = useState<Record<string, string>>({ date_from: `${today.slice(0, 8)}01`, date_to: today, customer_id: "", route_id: "", driver_id: "", product_id: "" });
  const [query, setQuery] = useState<{ code: string; qs: string } | null>(null);
  const routes = useApi<Route[]>("/v1/admin/routes");
  const drivers = useApi<Driver[]>("/v1/admin/drivers");
  const products = useProducts();
  const q = useApi<Report>(query ? `/v1/admin/reports/${query.code}?${query.qs}` : null);
  const has = (k: string) => FILTERS[code]?.includes(k) ?? false;
  const set = (k: string, v: string) => setF((p) => ({ ...p, [k]: v }));
  const sel = (k: string, label: string, opts: [string, string][]) => has(k) && (
    <Field label={label}>
      <select className={inputCls} value={f[k]} onChange={(e) => set(k, e.target.value)}>
        <option value="">{t("common.all")}</option>
        {opts.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
      </select>
    </Field>
  );
  const fmt = (v: unknown) => { const s = v == null ? "" : String(v); const x = STATUS_LABELS[s] ?? METRICS[s]; return x ? l(x[0], x[1]) : s; };
  const r = q.data;
  return (
    <Page title={t("nav.reports")}>
      <Card>
        <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => {
          e.preventDefault();
          setQuery({ code, qs: new URLSearchParams(Object.entries(f).filter(([k, v]) => v && (k.startsWith("date_") || has(k)))).toString() });
        }}>
          <Field label={l("Отчёт", "Есеп")}><select className={inputCls} value={code} onChange={(e) => setCode(e.target.value)}>{Object.entries(CODES).map(([k, v]) => <option key={k} value={k}>{l(...v)}</option>)}</select></Field>
          <Field label={l("С", "Бастап")}><input required type="date" className={inputCls} value={f.date_from} onChange={(e) => set("date_from", e.target.value)} /></Field>
          <Field label={l("По", "Дейін")}><input required type="date" className={inputCls} value={f.date_to} onChange={(e) => set("date_to", e.target.value)} /></Field>
          {has("customer_id") && <Field label={code === "reconciliation_act" ? l("Клиент (обязательно)", "Клиент (міндетті)") : l("Клиент", "Клиент")}><CustomerSelect allowAll value={f.customer_id ?? ""} onChange={(v) => set("customer_id", v)} /></Field>}
          {sel("route_id", l("Маршрут", "Бағыт"), routes.data?.map((x) => [x.id, `${x.code} ${x.name}`]) ?? [])}
          {sel("driver_id", l("Водитель", "Жүргізуші"), drivers.data?.map((x) => [x.id, x.full_name]) ?? [])}
          {sel("product_id", l("Товар", "Тауар"), products.data?.map((x) => [x.id, locale === "kk" ? x.name_kk : x.name_ru]) ?? [])}
          <div className="flex items-end"><Btn type="submit" disabled={code === "reconciliation_act" && !f.customer_id}>{l("Сформировать", "Қалыптастыру")}</Btn></div>
        </form>
      </Card>
      <QueryState q={q} />
      {r && query && (
        <Card title={`${CODES[query.code] ? l(...CODES[query.code]!) : r.title} · ${r.date_from} — ${r.date_to}`} actions={["xlsx", "csv", "pdf"].map((x) => (
          <a key={x} className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-semibold uppercase" href={`/api/v1/admin/reports/${query.code}/export/${x}?${query.qs}`}>{x}</a>
        ))}>
          {r.truncated && <Feedback error={l("Показаны первые 10 000 строк. Сузьте период.", "Алғашқы 10 000 жол көрсетілді. Кезеңді қысқартыңыз.")} />}
          {r.rows.length === 0 ? <p className="text-sm text-espresso-700">{l("Нет данных", "Деректер жоқ")}</p> : (
            <Table head={r.columns.map((c) => (COLS[c] ? l(...COLS[c]!) : c))}>
              {r.rows.map((row, i) => <tr key={i}>{r.columns.map((c) => <td key={c}>{fmt(row[c])}</td>)}</tr>)}
            </Table>
          )}
        </Card>
      )}
    </Page>
  );
}
