"use client";

import React, { useState } from "react";
import { Btn, Feedback, Field, QueryState, inputAuto, inputCls, useApi } from "@/components/ui";
import { fmtQty } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { Delivery, DispatchOrder } from "@/types/ops";

export interface DeliveryPayload {
  dispatch_id: string;
  order_id: string;
  status: string;
  comment: string | null;
  items: { order_item_id: string; delivered_qty: string }[];
}

export const loadedQty = (i: DispatchOrder["items"][number]) => i.allocated_qty ?? i.ordered_qty;

export function DeliveryForm({ dispatchId, order, busy, error, onSubmit }: {
  dispatchId: string; order: DispatchOrder; busy: boolean; error?: string | null; onSubmit: (p: DeliveryPayload) => void;
}) {
  const { l, locale } = useLocale();
  const [qty, setQty] = useState<Record<string, string>>(() =>
    Object.fromEntries(order.items.map((i) => [i.order_item_id, fmtQty(loadedQty(i))]))
  );
  const [comment, setComment] = useState("");
  const full = order.items.every((i) => Number(qty[i.order_item_id]) === Number(loadedQty(i)));
  const any = order.items.some((i) => Number(qty[i.order_item_id]) > 0);
  const send = (status: string, withItems: boolean) =>
    onSubmit({
      dispatch_id: dispatchId, order_id: order.order_id, status, comment: comment.trim() || null,
      items: withItems ? order.items.map((i) => ({ order_item_id: i.order_item_id, delivered_qty: qty[i.order_item_id] || "0" })) : [],
    });
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); send(full ? "DELIVERED_FULL" : "DELIVERED_PARTIAL", true); }}>
      {order.items.map((i) => (
        <div key={i.order_item_id} className="flex items-center gap-2 text-sm">
          <span className="flex-1">{locale === "kk" && i.name_kk ? i.name_kk : i.name_ru} <span className="text-espresso-700">/ {fmtQty(loadedQty(i))}</span></span>
          <input aria-label={i.name_ru} type="number" inputMode="decimal" min="0" max={loadedQty(i)} step="any"
            className={`${inputAuto} w-24`} value={qty[i.order_item_id]} onChange={(e) => setQty({ ...qty, [i.order_item_id]: e.target.value })} />
        </div>
      ))}
      <Field label={l("Комментарий", "Түсініктеме")}><input className={inputCls} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
      <Feedback error={error} />
      <div className="grid gap-2 sm:grid-cols-3">
        <Btn type="submit" disabled={busy || !any}>{full ? l("Доставлено полностью", "Толық жеткізілді") : l("Частичная доставка", "Ішінара жеткізу")}</Btn>
        <Btn variant="secondary" disabled={busy} onClick={() => send("SHOP_CLOSED", false)}>{l("Магазин закрыт", "Дүкен жабық")}</Btn>
        <Btn variant="danger" disabled={busy} onClick={() => send("CUSTOMER_REFUSED", false)}>{l("Отказ клиента", "Клиент бас тартты")}</Btn>
      </div>
    </form>
  );
}

export const RETURN_CONDITIONS: [string, string, string][] = [
  ["REFUSED", "Отказ", "Бас тарту"],
  ["DEFECT", "Брак", "Ақау"],
  ["EXPIRED", "Просрочка", "Мерзімі өткен"],
  ["UNSOLD_AGREED", "Непроданное (по соглашению)", "Сатылмаған (келісім бойынша)"],
  ["STALE", "Чёрствое", "Қатқан"],
  ["DAMAGED", "Повреждено", "Зақымдалған"],
  ["WRONG_ITEM", "Пересорт", "Қате тауар"],
];

export function ReturnForm({ deliveryId, delivery, defaultType = "PRIOR_DELIVERY", busy, error, onSubmit }: {
  deliveryId: string; delivery?: Delivery; defaultType?: string; busy: boolean; error?: string | null; onSubmit: (p: object) => void;
}) {
  const { l } = useLocale();
  const q = useApi<Delivery>(delivery ? null : `/v1/driver/deliveries/${deliveryId}`);
  const d = delivery ?? q.data;
  const [qty, setQty] = useState<Record<string, string>>({});
  const [cond, setCond] = useState<Record<string, string>>({});
  const [type, setType] = useState(defaultType);
  const [reason, setReason] = useState("");
  const [credit, setCredit] = useState(true);
  if (!d) return <QueryState q={q} />;
  const items = d.items.filter((i) => Number(qty[i.id]) > 0);
  return (
    <form className="space-y-3" onSubmit={(e) => {
      e.preventDefault();
      onSubmit({
        delivery_id: d.id, return_type: type, reason, requires_financial_credit: credit,
        items: items.map((i) => ({ delivery_item_id: i.id, returned_qty: qty[i.id], condition: cond[i.id] ?? "DEFECT" })),
      });
    }}>
      <Field label={l("Тип возврата", "Қайтару түрі")}>
        <select className={inputCls} value={type} onChange={(e) => setType(e.target.value)}>
          <option value="CURRENT_DELIVERY">{l("Текущая поставка", "Ағымдағы жеткізу")}</option>
          <option value="PRIOR_DELIVERY">{l("Прошлая поставка", "Алдыңғы жеткізу")}</option>
        </select>
      </Field>
      {d.items.map((i) => (
        <div key={i.id} className="flex flex-wrap items-center gap-2 text-sm">
          <span className="min-w-40 flex-1">{i.product_name} <span className="text-espresso-700">/ {fmtQty(i.returnable_qty)}</span></span>
          <input aria-label={`${i.product_name} qty`} type="number" min="0" max={i.returnable_qty ?? undefined} step="any" placeholder="0"
            className={`${inputAuto} w-24`} value={qty[i.id] ?? ""} onChange={(e) => setQty({ ...qty, [i.id]: e.target.value })} />
          <select aria-label="condition" className={inputAuto} value={cond[i.id] ?? "DEFECT"} onChange={(e) => setCond({ ...cond, [i.id]: e.target.value })}>
            {RETURN_CONDITIONS.map(([v, ru, kk]) => <option key={v} value={v}>{l(ru, kk)}</option>)}
          </select>
        </div>
      ))}
      <Field label={l("Причина", "Себебі")}><input required minLength={2} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={credit} onChange={(e) => setCredit(e.target.checked)} />{l("Уменьшить долг клиента", "Клиент қарызын азайту")}</label>
      <Feedback error={error} />
      <Btn type="submit" disabled={busy || !items.length}>{l("Оформить возврат", "Қайтаруды рәсімдеу")}</Btn>
    </form>
  );
}

export function CashForm({ order, busy, error, onSubmit }: { order: DispatchOrder; busy: boolean; error?: string | null; onSubmit: (amount: string) => void }) {
  const { l } = useLocale();
  const [amount, setAmount] = useState(order.delivered_total ?? order.total_amount);
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSubmit(amount); }}>
      <Field label={l("Сумма наличных, ₸", "Қолма-қол сома, ₸")}>
        <input required type="number" min="0.01" step="0.01" className={inputCls} value={amount} onChange={(e) => setAmount(e.target.value)} />
      </Field>
      <p className="text-xs text-espresso-700">{l("Оплата будет учтена после подтверждения бухгалтером.", "Төлем бухгалтер растағаннан кейін есепке алынады.")}</p>
      <Feedback error={error} />
      <Btn type="submit" disabled={busy}>{l("Принять наличные", "Қолма-қол ақшаны қабылдау")}</Btn>
    </form>
  );
}
