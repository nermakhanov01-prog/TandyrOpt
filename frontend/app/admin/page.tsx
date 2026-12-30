"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Card, Money, Page, QueryState, inputAuto, useApi } from "@/components/ui";
import { fmtQty, localDate } from "@/lib/api";
import { useLocale } from "@/lib/i18n";

type Dash = Record<string, string | number>;

export default function DashboardPage() {
  const { l, t } = useLocale();
  const [day, setDay] = useState(localDate());
  const q = useApi<Dash>(`/v1/admin/dashboard?target_date=${day}`);
  const d = q.data;
  const tiles: [string, React.ReactNode, string?][] = d ? [
    [l("Заказы", "Тапсырыстар"), <>{d.orders_count} · <Money v={String(d.ordered_value)} /></>, "/admin/orders"],
    [l("Доставки", "Жеткізулер"), <>{d.deliveries_count} · <Money v={String(d.delivered_value)} /></>, "/admin/orders"],
    [l("Поступления", "Түсімдер"), <Money key="c" v={String(d.collected_payments)} />, "/admin/payments"],
    [l("Оплаты на проверке", "Тексерудегі төлемдер"), d.pending_payments_count, "/admin/payments"],
    [l("Возвраты", "Қайтарулар"), <Money key="r" v={String(d.approved_returns_value)} />, "/admin/returns"],
    [l("Дебиторка", "Дебиторлық қарыз"), <Money key="a" v={String(d.total_ar)} />, "/admin/debts"],
    [l("Просрочено", "Мерзімі өткен"), <span key="o" className="text-red-700"><Money v={String(d.overdue_ar)} /></span>, "/admin/debts"],
    [l("Авансы клиентов", "Клиент аванстары"), <Money key="v" v={String(d.customer_advances)} />, "/admin/debts"],
    [l("Наличные у водителей", "Жүргізушілердегі қолма-қол"), <Money key="w" v={String(d.cash_with_drivers)} />, "/admin/payments"],
    [l("Производство: план / факт / брак", "Өндіріс: жоспар / нақты / ақау"), `${fmtQty(String(d.production_planned_qty))} / ${fmtQty(String(d.production_good_qty))} / ${fmtQty(String(d.production_defect_qty))}`],
    [l("Магазины без заказа", "Тапсырыссыз дүкендер"), d.missing_shops_count, "/admin/orders"],
  ] : [];
  return (
    <Page title={t("nav.dashboard")} actions={<input type="date" aria-label={l("Дата", "Күні")} className={inputAuto} value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />}>
      <QueryState q={q} />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {tiles.map(([label, value, href]) => {
          const body = <Card className="h-full"><div className="text-xs font-semibold text-espresso-700">{label}</div><div className="mt-1 text-xl font-extrabold">{value}</div></Card>;
          return href ? <Link key={label} href={href}>{body}</Link> : <div key={label}>{body}</div>;
        })}
      </div>
    </Page>
  );
}
