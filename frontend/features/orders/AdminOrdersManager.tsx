"use client";

import React, { useState } from "react";
import { Badge, Btn, Card, CustomerSelect, Feedback, Field, Modal, Money, Page, QueryState, STATUS_LABELS, Table, inputAuto, inputCls, useAction, useApi, useCustomers, useLabel, useMe, useProducts } from "@/components/ui";
import { fmtQty, localDate } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { canApproveCredit, isManager, isOps } from "@/lib/roles";
import type { AdminOrder, AdminOrderDetail, Route } from "@/types/ops";

const STATUSES = ["SUBMITTED", "CONFIRMED", "IN_PRODUCTION", "READY", "DISPATCHED", "DELIVERED", "PARTIALLY_DELIVERED", "CANCELLED"];
const EDITABLE = ["DRAFT", "SUBMITTED", "CONFIRMED", "IN_PRODUCTION"];
const NEXT: Record<string, string> = { SUBMITTED: "CONFIRMED", CONFIRMED: "IN_PRODUCTION", IN_PRODUCTION: "READY" };

interface Line { product_id: string; qty: string }
interface Missing { customer_id: string; shop_name: string; phone: string; whatsapp: string | null; last_order_date: string | null }

export function AdminOrdersManager() {
  const { l, t } = useLocale();
  const role = useMe().data?.role;
  const [day, setDay] = useState("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [limit, setLimit] = useState(100);
  const [openId, setOpenId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [showMissing, setShowMissing] = useState(false);
  const params = new URLSearchParams({ limit: String(limit) });
  if (day) params.set("delivery_date", day);
  if (status) params.set("status", status);
  if (search.trim()) params.set("search", search.trim());
  const orders = useApi<AdminOrder[]>(`/v1/admin/orders?${params}`);
  const exportQs = new URLSearchParams({ ...(day ? { delivery_date: day } : {}), ...(status ? { status } : {}) });
  const missing = useApi<Missing[]>(showMissing ? `/v1/admin/orders/missing-shops${day ? `?delivery_date=${day}` : ""}` : null);

  return (
    <Page title={t("nav.orders")} actions={
      <>
        <a className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-semibold" href={`/api/v1/admin/orders/export/xlsx?${exportQs}`}>XLSX</a>
        <a className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-semibold" href={`/api/v1/admin/orders/export/pdf?${exportQs}`}>PDF</a>
        <Btn variant="secondary" onClick={() => setShowMissing((v) => !v)}>{l("Не заказали", "Тапсырыс бермегендер")}</Btn>
        {isOps(role) && <Btn onClick={() => setCreating(true)}>{l("Новый заказ", "Жаңа тапсырыс")}</Btn>}
      </>
    }>
      {showMissing && (
        <Card title={l("Магазины без заказа", "Тапсырыссыз дүкендер")}>
          <QueryState q={missing} />
          <ul className="text-sm">{missing.data?.map((m) => (
            <li key={m.customer_id} className="flex justify-between border-b border-cream-200 py-1">
              <span>{m.shop_name}</span>
              <span className="text-espresso-700">{m.phone} · {m.last_order_date ?? "—"}</span>
            </li>
          ))}</ul>
        </Card>
      )}
      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          <input type="date" aria-label={l("Дата доставки", "Жеткізу күні")} className={inputAuto} value={day} onChange={(e) => setDay(e.target.value)} />
          <select aria-label={l("Статус", "Күйі")} className={inputAuto} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {STATUSES.map((s) => <option key={s} value={s}>{l(...STATUS_LABELS[s]!)}</option>)}
          </select>
          <input className={`${inputAuto} min-w-48 flex-1`} placeholder={t("common.search")} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <QueryState q={orders} />
        {!!orders.data?.length && (
          <Table head={["№", l("Дата", "Күні"), l("Клиент", "Клиент"), l("Статус", "Күйі"), l("Оплата", "Төлем"), l("Сумма", "Сома")]}>
            {orders.data.map((o) => (
              <tr key={o.id} className="cursor-pointer hover:bg-cream-100" onClick={() => setOpenId(o.id)}>
                <td><button type="button" className="font-semibold underline-offset-2 hover:underline">{o.order_number}</button></td>
                <td>{o.delivery_date}</td>
                <td>{o.shop_name}{o.credit_warning && <span title={o.credit_warning} className="ml-1 text-red-700">⚠</span>}</td>
                <td><Badge s={o.status} /></td>
                <td><Badge s={o.payment_status} /></td>
                <td><Money v={o.total_amount} /></td>
              </tr>
            ))}
          </Table>
        )}
        {orders.data?.length === limit && limit < 500 && <Btn variant="secondary" className="mt-3" onClick={() => setLimit(Math.min(500, limit + 100))}>{l("Показать ещё", "Тағы көрсету")}</Btn>}
      </Card>
      {openId && <OrderDetail id={openId} onClose={() => setOpenId(null)} />}
      {creating && <NewOrder onClose={() => setCreating(false)} />}
    </Page>
  );
}

function LinesEditor({ lines, setLines }: { lines: Line[]; setLines: (l: Line[]) => void }) {
  const { l, locale } = useLocale();
  const products = useProducts();
  return (
    <div className="space-y-2">
      {lines.map((ln, idx) => (
        <div key={idx} className="flex gap-2" data-testid="order-line">
          <select required aria-label={l("Товар", "Тауар")} className={inputCls} value={ln.product_id} onChange={(e) => {
            const p = products.data?.find((x) => x.id === e.target.value);
            setLines(lines.map((x, i) => (i === idx ? { product_id: e.target.value, qty: p ? fmtQty(p.min_order_qty) : x.qty } : x)));
          }}>
            <option value="">{l("Товар", "Тауар")}</option>
            {products.data?.map((p) => <option key={p.id} value={p.id}>{locale === "kk" ? p.name_kk : p.name_ru}</option>)}
          </select>
          <input required aria-label={l("Количество", "Саны")} type="number" min="0" step="any" className={`${inputAuto} w-28`} value={ln.qty}
            onChange={(e) => setLines(lines.map((x, i) => (i === idx ? { ...x, qty: e.target.value } : x)))} />
          <button type="button" aria-label="Remove" className="px-2 text-red-700" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, i) => i !== idx))}>×</button>
        </div>
      ))}
      <Btn variant="secondary" onClick={() => setLines([...lines, { product_id: "", qty: "" }])}>+ {l("Позиция", "Позиция")}</Btn>
    </div>
  );
}

function NewOrder({ onClose }: { onClose: () => void }) {
  const { l, t } = useLocale();
  const role = useMe().data?.role;
  const customers = useCustomers();
  const act = useAction();
  const label = useLabel();
  const [cid, setCid] = useState("");
  const [loc, setLoc] = useState("");
  const [day, setDay] = useState(localDate(1));
  const [method, setMethod] = useState("");
  const [comment, setComment] = useState("");
  const [approve, setApprove] = useState(false);
  const [lines, setLines] = useState<Line[]>([{ product_id: "", qty: "" }]);
  const c = customers.data?.find((x) => x.id === cid);
  return (
    <Modal title={l("Новый заказ", "Жаңа тапсырыс")} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        const r = await act.run("/v1/admin/orders", {
          customer_id: cid, customer_location_id: loc, delivery_date: day, payment_method: method,
          comment: comment || null, items: lines, auto_confirm: true, credit_approved: approve,
        });
        if (r) onClose();
      }}>
        <Field label={l("Клиент", "Клиент")}>
          <CustomerSelect value={cid} onChange={(v) => {
            const n = customers.data?.find((x) => x.id === v);
            setCid(v);
            setLoc((n?.locations.find((x) => x.is_primary) ?? n?.locations[0])?.id ?? "");
            setMethod(n?.allowed_payment_methods[0] ?? "");
          }} />
        </Field>
        {c && (
          <div className="grid gap-2 sm:grid-cols-3">
            <Field label={l("Точка", "Нүкте")}>
              <select className={inputCls} value={loc} onChange={(e) => setLoc(e.target.value)}>{c.locations.filter((x) => x.is_active).map((x) => <option key={x.id} value={x.id}>{x.label} · {x.address}</option>)}</select>
            </Field>
            <Field label={l("Дата доставки", "Жеткізу күні")}><input required type="date" className={inputCls} value={day} onChange={(e) => setDay(e.target.value)} /></Field>
            <Field label={l("Оплата", "Төлем")}>
              <select className={inputCls} value={method} onChange={(e) => setMethod(e.target.value)}>{c.allowed_payment_methods.map((m) => <option key={m} value={m}>{label(m)}</option>)}</select>
            </Field>
          </div>
        )}
        <LinesEditor lines={lines} setLines={setLines} />
        <Field label={l("Комментарий", "Түсініктеме")}><input className={inputCls} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
        {canApproveCredit(role) && (
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={approve} onChange={(e) => setApprove(e.target.checked)} />{l("Одобрить превышение кредитного лимита", "Несие лимитінен асуды мақұлдау")}</label>
        )}
        <Feedback error={act.error} />
        <Btn type="submit" disabled={act.busy || !cid}>{t("common.save")}</Btn>
      </form>
    </Modal>
  );
}

function OrderDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { l, t, locale } = useLocale();
  const role = useMe().data?.role;
  const q = useApi<AdminOrderDetail>(`/v1/admin/orders/${id}`);
  const act = useAction();
  const label = useLabel();
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState(false);
  const o = q.data;
  if (!o) return <Modal title="…" onClose={onClose}><QueryState q={q} /></Modal>;
  const next = NEXT[o.status];
  const creditPending = o.status === "SUBMITTED" && o.requires_credit_approval;
  const canNext = !!next && (creditPending ? canApproveCredit(role) : next === "READY" ? isManager(role) : isOps(role));
  const canCancel = isOps(role) && ["DRAFT", "SUBMITTED", "CONFIRMED", "IN_PRODUCTION", "READY"].includes(o.status);
  const transition = (to_status: string) => act.run(`/v1/admin/orders/${id}/transition`, { to_status, reason: reason || null });

  return (
    <Modal title={`${o.order_number} · ${o.shop_name}`} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap gap-2"><Badge s={o.status} /><Badge s={o.payment_status} /><span>{o.delivery_date}</span><span>{label(o.payment_method)}</span></div>
        <div className="text-espresso-700">{o.location_address} · {o.phone}</div>
        {o.comment && <div className="italic">{o.comment}</div>}
        {o.credit_warning && <Feedback error={`${o.requires_credit_approval ? l("Требуется одобрение кредита: ", "Несиені мақұлдау қажет: ") : ""}${o.credit_warning}`} />}
        {o.cancellation_reason && <div className="text-red-700">{o.cancellation_reason}</div>}
        {editing ? <EditOrder order={o} onDone={() => setEditing(false)} /> : (
          <>
            <Table head={[l("Товар", "Тауар"), l("Кол-во", "Саны"), l("Цена", "Баға"), l("Сумма", "Сома")]}>
              {o.items.map((i) => (
                <tr key={i.id}>
                  <td>{locale === "kk" ? i.product_name_kk_snapshot : i.product_name_ru_snapshot}</td>
                  <td>{fmtQty(i.ordered_qty)}{i.allocated_qty != null && ` → ${fmtQty(i.allocated_qty)}`}</td>
                  <td><Money v={i.unit_price} /></td>
                  <td><Money v={i.line_total} /></td>
                </tr>
              ))}
            </Table>
            <div className="text-right">
              {Number(o.discount_amount) > 0 && <div>{l("Скидка", "Жеңілдік")}: −<Money v={o.discount_amount} /></div>}
              {Number(o.delivery_fee) > 0 && <div>{l("Доставка", "Жеткізу")}: <Money v={o.delivery_fee} /></div>}
              <div className="text-lg font-extrabold"><Money v={o.total_amount} /></div>
            </div>
            {(canNext || canCancel) && <input className={inputCls} placeholder={l("Причина (обязательна при отмене)", "Себебі (бас тарту үшін міндетті)")} value={reason} onChange={(e) => setReason(e.target.value)} />}
            <Feedback error={act.error} />
            <div className="flex flex-wrap gap-2">
              {canNext && <Btn disabled={act.busy} onClick={() => transition(next!)}>{creditPending ? l("Одобрить кредит", "Несиені мақұлдау") : `→ ${l(...STATUS_LABELS[next!]!)}`}</Btn>}
              {isOps(role) && EDITABLE.includes(o.status) && <Btn variant="secondary" onClick={() => setEditing(true)}>{t("common.edit")}</Btn>}
              {canCancel && <Btn variant="danger" disabled={act.busy || reason.trim().length < 3} onClick={() => transition("CANCELLED")}>{l("Отменить заказ", "Тапсырыстан бас тарту")}</Btn>}
            </div>
          </>
        )}
        <details>
          <summary className="cursor-pointer font-semibold">{l("История", "Тарих")}</summary>
          <ul className="mt-2 space-y-1 text-xs">
            {o.status_history.map((h) => <li key={h.id}>{new Date(h.created_at).toLocaleString()} · <Badge s={h.to_status} /> {h.reason}</li>)}
            {o.revisions.map((r) => <li key={r.id}>{new Date(r.created_at).toLocaleString()} · rev {r.revision_number} · {r.reason}</li>)}
          </ul>
        </details>
      </div>
    </Modal>
  );
}

function EditOrder({ order, onDone }: { order: AdminOrderDetail; onDone: () => void }) {
  const { l, t } = useLocale();
  const customers = useCustomers();
  const routes = useApi<Route[]>("/v1/admin/routes");
  const act = useAction();
  const label = useLabel();
  const initial = order.items.map((i) => ({ product_id: i.product_id, qty: fmtQty(i.ordered_qty) }));
  const [lines, setLines] = useState<Line[]>(initial);
  const [day, setDay] = useState(order.delivery_date);
  const [loc, setLoc] = useState(order.customer_location_id);
  const [route, setRoute] = useState(order.route_id ?? "");
  const [method, setMethod] = useState(order.payment_method);
  const [comment, setComment] = useState(order.comment ?? "");
  const [reason, setReason] = useState("");
  const c = customers.data?.find((x) => x.id === order.customer_id);
  return (
    <form className="space-y-3" onSubmit={async (e) => {
      e.preventDefault();
      const body: Record<string, unknown> = { reason: reason || null, comment };
      if (day !== order.delivery_date) body.delivery_date = day;
      if (loc !== order.customer_location_id) body.customer_location_id = loc;
      if (route && route !== order.route_id) body.route_id = route;
      if (method !== order.payment_method) body.payment_method = method;
      if (JSON.stringify(lines) !== JSON.stringify(initial)) body.items = lines;
      if (await act.run(`/v1/admin/orders/${order.id}`, body, { method: "PATCH" })) onDone();
    }}>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label={l("Дата доставки", "Жеткізу күні")}><input type="date" className={inputCls} value={day} onChange={(e) => setDay(e.target.value)} /></Field>
        <Field label={l("Точка", "Нүкте")}>
          <select className={inputCls} value={loc} onChange={(e) => setLoc(e.target.value)}>{c?.locations.map((x) => <option key={x.id} value={x.id}>{x.label} · {x.address}</option>)}</select>
        </Field>
        <Field label={l("Маршрут", "Бағыт")}>
          <select className={inputCls} value={route} onChange={(e) => setRoute(e.target.value)}>
            <option value="">—</option>
            {routes.data?.map((r) => <option key={r.id} value={r.id}>{r.code} · {r.name}</option>)}
          </select>
        </Field>
        <Field label={l("Оплата", "Төлем")}>
          <select className={inputCls} value={method} onChange={(e) => setMethod(e.target.value)}>{(c?.allowed_payment_methods ?? [method]).map((m) => <option key={m} value={m}>{label(m)}</option>)}</select>
        </Field>
      </div>
      <LinesEditor lines={lines} setLines={setLines} />
      <Field label={l("Комментарий", "Түсініктеме")}><input className={inputCls} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
      <Field label={l("Причина изменения", "Өзгерту себебі")}><input className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <Feedback error={act.error} />
      <div className="flex gap-2">
        <Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn>
        <Btn variant="secondary" onClick={onDone}>{t("common.cancel")}</Btn>
      </div>
    </form>
  );
}
