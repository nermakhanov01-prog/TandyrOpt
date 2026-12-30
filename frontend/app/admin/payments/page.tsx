"use client";

import React, { useState } from "react";
import { Badge, Btn, Card, CustomerSelect, Feedback, Field, Modal, Money, Page, QueryState, ReasonModal, STATUS_LABELS, Table, Tabs, inputAuto, inputCls, useAction, useApi, useCustomerName, useMe } from "@/components/ui";
import { localDate } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { isFinance } from "@/lib/roles";
import type { AdminOrder, CashCollection, Driver } from "@/types/ops";

interface Payment { id: string; payment_number: string; customer_id: string; method: string; status: string; amount: string; payment_date: string; reference_code: string | null; notes: string | null; rejection_reason: string | null }
interface Entry { id: string; customer_id: string; operation_type: string; amount_signed: string; balance_after: string; effective_date: string; due_date: string | null; reversed_entry_id: string | null; reason: string }
interface Handover { id: string; driver_id: string; expected_amount: string; actual_amount: string; discrepancy_amount: string; notes: string | null; handed_over_at: string }

const METHODS: [string, string, string][] = [
  ["CASH", "Наличные", "Қолма-қол"], ["KASPI_TRANSFER", "Kaspi", "Kaspi"], ["BANK_TRANSFER", "Банковский перевод", "Банк аударымы"], ["CARD", "Карта", "Карта"],
];

export default function PaymentsPage() {
  const { l, t } = useLocale();
  const [tab, setTab] = useState<"payments" | "ledger" | "cash">("payments");
  return (
    <Page title={t("nav.payments")}>
      <Tabs value={tab} onChange={setTab} items={[["payments", l("Оплаты", "Төлемдер")], ["ledger", l("Взаиморасчёты", "Өзара есеп айырысу")], ["cash", l("Касса водителей", "Жүргізушілер кассасы")]]} />
      {tab === "payments" && <Payments />}
      {tab === "ledger" && <Ledger />}
      {tab === "cash" && <Cash />}
    </Page>
  );
}

function Payments() {
  const { l, t } = useLocale();
  const fin = isFinance(useMe().data?.role);
  const name = useCustomerName();
  const [cid, setCid] = useState("");
  const [status, setStatus] = useState("");
  const [creating, setCreating] = useState(false);
  const [rejecting, setRejecting] = useState<Payment | null>(null);
  const qs = new URLSearchParams({ ...(cid ? { customer_id: cid } : {}), ...(status ? { status } : {}) });
  const q = useApi<Payment[]>(`/v1/admin/payments?${qs}`);
  const act = useAction();
  const method = (m: string) => { const x = METHODS.find((r) => r[0] === m); return x ? l(x[1], x[2]) : m; };
  return (
    <Card actions={<Btn onClick={() => setCreating(true)}>{l("Новая оплата", "Жаңа төлем")}</Btn>}>
      <div className="mb-3 flex flex-wrap gap-2">
        <div className="w-64"><CustomerSelect allowAll value={cid} onChange={setCid} /></div>
        <select aria-label={l("Статус", "Күйі")} className={inputAuto} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{t("common.all")}</option>
          {["PENDING", "CONFIRMED", "REJECTED", "REVERSED"].map((s) => <option key={s} value={s}>{l(...STATUS_LABELS[s]!)}</option>)}
        </select>
      </div>
      {!rejecting && <Feedback error={act.error} />}
      <QueryState q={q} />
      {!!q.data?.length && (
        <Table head={["№", l("Дата", "Күні"), l("Клиент", "Клиент"), l("Способ", "Тәсілі"), l("Сумма", "Сома"), l("Статус", "Күйі"), ""]}>
          {q.data.map((p) => (
            <tr key={p.id}>
              <td className="whitespace-nowrap">{p.payment_number}</td>
              <td>{p.payment_date}</td>
              <td>{name(p.customer_id)}{p.notes && <div className="text-xs text-espresso-700">{p.notes}</div>}</td>
              <td>{method(p.method)}{p.reference_code && <div className="text-xs text-espresso-700">{p.reference_code}</div>}</td>
              <td><Money v={p.amount} /></td>
              <td><Badge s={p.status} />{p.rejection_reason && <div className="text-xs text-red-700">{p.rejection_reason}</div>}</td>
              <td>
                {fin && p.status === "PENDING" && (
                  <div className="flex gap-1">
                    <Btn disabled={act.busy} onClick={() => act.run(`/v1/admin/payments/${p.id}/confirm`)}>{l("Подтвердить", "Растау")}</Btn>
                    <Btn variant="danger" onClick={() => setRejecting(p)}>{l("Отклонить", "Қабылдамау")}</Btn>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {creating && <NewPayment onClose={() => setCreating(false)} />}
      {rejecting && <ReasonModal title={rejecting.payment_number} busy={act.busy} error={act.error} onClose={() => { setRejecting(null); act.setError(null); }}
        onSubmit={async (reason) => { if (await act.run(`/v1/admin/payments/${rejecting.id}/reject`, { reason })) setRejecting(null); }} />}
    </Card>
  );
}

function NewPayment({ onClose }: { onClose: () => void }) {
  const { l, t } = useLocale();
  const fin = isFinance(useMe().data?.role);
  const act = useAction();
  const [f, setF] = useState({ customer_id: "", order_id: "", method: "CASH", amount: "", payment_date: localDate(), reference_code: "", notes: "", auto_confirm: false });
  const set = (k: keyof typeof f, v: string | boolean) => setF((p) => ({ ...p, [k]: v }));
  const orders = useApi<AdminOrder[]>(f.customer_id ? `/v1/admin/orders?customer_id=${f.customer_id}&limit=50` : null);
  const bal = useApi<{ balance: string }>(f.customer_id ? `/v1/admin/customers/${f.customer_id}/balance` : null);
  return (
    <Modal title={l("Новая оплата", "Жаңа төлем")} onClose={onClose}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (e) => {
        e.preventDefault();
        const r = await act.run("/v1/admin/payments", { ...f, order_id: f.order_id || null, reference_code: f.reference_code || null, notes: f.notes || null }, { idempotent: true });
        if (r) onClose();
      }}>
        <Field className="sm:col-span-2" label={l("Клиент", "Клиент")}><CustomerSelect value={f.customer_id} onChange={(v) => setF((p) => ({ ...p, customer_id: v, order_id: "" }))} /></Field>
        {bal.data && <div className="text-sm sm:col-span-2">{l("Текущий долг", "Ағымдағы қарыз")}: <b><Money v={bal.data.balance} /></b></div>}
        <Field label={l("Сумма, ₸", "Сома, ₸")}><input required type="number" min="0.01" step="0.01" className={inputCls} value={f.amount} onChange={(e) => set("amount", e.target.value)} /></Field>
        <Field label={l("Способ", "Тәсілі")}><select className={inputCls} value={f.method} onChange={(e) => set("method", e.target.value)}>{METHODS.map(([v, ru, kk]) => <option key={v} value={v}>{l(ru, kk)}</option>)}</select></Field>
        <Field label={l("Дата оплаты", "Төлем күні")}><input required type="date" className={inputCls} value={f.payment_date} onChange={(e) => set("payment_date", e.target.value)} /></Field>
        <Field label={l("Заказ", "Тапсырыс")}>
          <select className={inputCls} value={f.order_id} onChange={(e) => set("order_id", e.target.value)}>
            <option value="">{l("По очереди (FIFO)", "Кезекпен (FIFO)")}</option>
            {orders.data?.filter((o) => o.payment_status !== "PAID" && o.status !== "CANCELLED").map((o) => <option key={o.id} value={o.id}>{o.order_number} · {o.total_amount} ₸</option>)}
          </select>
        </Field>
        <Field label={l("Номер документа", "Құжат нөмірі")}><input className={inputCls} value={f.reference_code} onChange={(e) => set("reference_code", e.target.value)} /></Field>
        <Field label={l("Комментарий", "Түсініктеме")}><input className={inputCls} value={f.notes} onChange={(e) => set("notes", e.target.value)} /></Field>
        {fin && <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={f.auto_confirm} onChange={(e) => set("auto_confirm", e.target.checked)} />{l("Сразу подтвердить", "Бірден растау")}</label>}
        <div className="space-y-2 sm:col-span-2"><Feedback error={act.error} /><Btn type="submit" disabled={act.busy || !f.customer_id}>{t("common.save")}</Btn></div>
      </form>
    </Modal>
  );
}

function Ledger() {
  const { l } = useLocale();
  const fin = isFinance(useMe().data?.role);
  const name = useCustomerName();
  const [cid, setCid] = useState("");
  const [adj, setAdj] = useState(false);
  const [rev, setRev] = useState<Entry | null>(null);
  const q = useApi<Entry[]>(`/v1/admin/ledger${cid ? `?customer_id=${cid}` : ""}`);
  const bal = useApi<{ balance: string }>(cid ? `/v1/admin/customers/${cid}/balance` : null);
  const act = useAction();
  const reversed = new Set(q.data?.map((e) => e.reversed_entry_id).filter(Boolean));
  return (
    <Card actions={fin && <Btn onClick={() => setAdj(true)}>{l("Корректировка", "Түзету")}</Btn>}>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="w-64"><CustomerSelect allowAll value={cid} onChange={setCid} /></div>
        {bal.data && <b>{l("Баланс", "Баланс")}: <Money v={bal.data.balance} /></b>}
      </div>
      <QueryState q={q} />
      {!!q.data?.length && (
        <Table head={[l("Дата", "Күні"), l("Клиент", "Клиент"), l("Операция", "Операция"), l("Сумма", "Сома"), l("Баланс", "Баланс"), ""]}>
          {q.data.map((e) => (
            <tr key={e.id}>
              <td className="whitespace-nowrap">{e.effective_date}{e.due_date && <div className="text-xs text-espresso-700">{l("до", "дейін")} {e.due_date}</div>}</td>
              <td>{name(e.customer_id)}</td>
              <td><Badge s={e.operation_type} /><div className="max-w-xs text-xs text-espresso-700">{e.reason}</div></td>
              <td className={Number(e.amount_signed) < 0 ? "text-emerald-700" : ""}><Money v={e.amount_signed} /></td>
              <td><Money v={e.balance_after} /></td>
              <td>{fin && e.operation_type !== "REVERSAL" && !reversed.has(e.id) && <Btn variant="secondary" onClick={() => setRev(e)}>{l("Сторно", "Сторно")}</Btn>}</td>
            </tr>
          ))}
        </Table>
      )}
      {adj && <Adjustment initial={cid} onClose={() => setAdj(false)} />}
      {rev && <ReasonModal title={l("Сторнирование записи", "Жазбаны сторнолау")} busy={act.busy} error={act.error} onClose={() => { setRev(null); act.setError(null); }}
        onSubmit={async (reason) => { if (await act.run(`/v1/admin/ledger/${rev.id}/reverse`, { reason })) setRev(null); }} />}
    </Card>
  );
}

function Adjustment({ initial, onClose }: { initial: string; onClose: () => void }) {
  const { l, t } = useLocale();
  const act = useAction();
  const [f, setF] = useState({ customer_id: initial, operation_type: "ADJUSTMENT", direction: "DEBIT", amount: "", effective_date: localDate(), reason: "" });
  const set = (k: keyof typeof f, v: string) => setF((p) => ({ ...p, [k]: v }));
  const needsDir = f.operation_type === "ADJUSTMENT" || f.operation_type === "OPENING_BALANCE";
  return (
    <Modal title={l("Корректировка", "Түзету")} onClose={onClose}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (e) => {
        e.preventDefault();
        if (await act.run("/v1/admin/ledger/manual-adjustment", { ...f, direction: needsDir ? f.direction : null }, { idempotent: true })) onClose();
      }}>
        <Field className="sm:col-span-2" label={l("Клиент", "Клиент")}><CustomerSelect value={f.customer_id} onChange={(v) => set("customer_id", v)} /></Field>
        <Field label={l("Операция", "Операция")}>
          <select className={inputCls} value={f.operation_type} onChange={(e) => set("operation_type", e.target.value)}>
            {["ADJUSTMENT", "OPENING_BALANCE", "DISCOUNT_CREDIT", "PENALTY", "REFUND"].map((o) => <option key={o} value={o}>{l(...STATUS_LABELS[o]!)}</option>)}
          </select>
        </Field>
        {needsDir && (
          <Field label={l("Направление", "Бағыты")}>
            <select className={inputCls} value={f.direction} onChange={(e) => set("direction", e.target.value)}>
              <option value="DEBIT">{l("Увеличить долг", "Қарызды көбейту")}</option>
              <option value="CREDIT">{l("Уменьшить долг", "Қарызды азайту")}</option>
            </select>
          </Field>
        )}
        <Field label={l("Сумма, ₸", "Сома, ₸")}><input required type="number" min="0.01" step="0.01" className={inputCls} value={f.amount} onChange={(e) => set("amount", e.target.value)} /></Field>
        <Field label={l("Дата", "Күні")}><input required type="date" className={inputCls} value={f.effective_date} onChange={(e) => set("effective_date", e.target.value)} /></Field>
        <Field className="sm:col-span-2" label={l("Причина", "Себебі")}><input required minLength={3} className={inputCls} value={f.reason} onChange={(e) => set("reason", e.target.value)} /></Field>
        <div className="space-y-2 sm:col-span-2"><Feedback error={act.error} /><Btn type="submit" disabled={act.busy || !f.customer_id}>{t("common.save")}</Btn></div>
      </form>
    </Modal>
  );
}

function Cash() {
  const { l, t } = useLocale();
  const fin = isFinance(useMe().data?.role);
  const name = useCustomerName();
  const drivers = useApi<Driver[]>("/v1/admin/drivers");
  const cols = useApi<CashCollection[]>("/v1/admin/cash-collections");
  const handovers = useApi<Handover[]>(fin ? "/v1/admin/cash-handovers" : null);
  const act = useAction();
  const [h, setH] = useState<{ driver_id: string; actual_amount: string; notes: string } | null>(null);
  const dname = (id: string) => drivers.data?.find((d) => d.id === id)?.full_name ?? "—";
  const held = new Map<string, number>();
  for (const c of cols.data ?? []) if (c.status === "WITH_DRIVER") held.set(c.driver_id, (held.get(c.driver_id) ?? 0) + Number(c.amount));
  return (
    <div className="space-y-4">
      <Card title={l("Наличные у водителей", "Жүргізушілердегі қолма-қол")}>
        {held.size === 0 && <p className="text-sm text-espresso-700">{l("Нет несданных наличных", "Тапсырылмаған қолма-қол жоқ")}</p>}
        {[...held].map(([id, sum]) => (
          <div key={id} className="flex items-center justify-between gap-2 border-b border-cream-200 py-2 text-sm">
            <span>{dname(id)} · <b><Money v={sum.toFixed(2)} /></b></span>
            {fin && <Btn onClick={() => setH({ driver_id: id, actual_amount: sum.toFixed(2), notes: "" })}>{l("Принять кассу", "Кассаны қабылдау")}</Btn>}
          </div>
        ))}
      </Card>
      <Card title={l("Сборы", "Жиналымдар")}>
        <QueryState q={cols} />
        {!!cols.data?.length && (
          <Table head={[l("Время", "Уақыты"), l("Водитель", "Жүргізуші"), l("Клиент", "Клиент"), l("Сумма", "Сома"), l("Статус", "Күйі")]}>
            {cols.data.map((c) => <tr key={c.id}><td>{new Date(c.collected_at).toLocaleString()}</td><td>{dname(c.driver_id)}</td><td>{name(c.customer_id)}</td><td><Money v={c.amount} /></td><td><Badge s={c.status} /></td></tr>)}
          </Table>
        )}
      </Card>
      {fin && (
        <Card title={l("Сдачи кассы", "Касса тапсыру")}>
          <QueryState q={handovers} />
          {!!handovers.data?.length && (
            <Table head={[l("Время", "Уақыты"), l("Водитель", "Жүргізуші"), l("Ожидалось", "Күтілген"), l("Факт", "Нақты"), l("Расхождение", "Айырма")]}>
              {handovers.data.map((x) => <tr key={x.id}><td>{new Date(x.handed_over_at).toLocaleString()}</td><td>{dname(x.driver_id)}{x.notes && <div className="text-xs">{x.notes}</div>}</td><td><Money v={x.expected_amount} /></td><td><Money v={x.actual_amount} /></td><td className={Number(x.discrepancy_amount) ? "font-bold text-red-700" : ""}><Money v={x.discrepancy_amount} /></td></tr>)}
            </Table>
          )}
        </Card>
      )}
      {h && (
        <Modal title={dname(h.driver_id)} onClose={() => setH(null)}>
          <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); if (await act.run("/v1/admin/cash-handovers", { ...h, notes: h.notes || null })) setH(null); }}>
            <Field label={l("Фактически принято, ₸", "Нақты қабылданды, ₸")}><input required type="number" min="0" step="0.01" className={inputCls} value={h.actual_amount} onChange={(e) => setH({ ...h, actual_amount: e.target.value })} /></Field>
            <Field label={l("Комментарий", "Түсініктеме")}><input className={inputCls} value={h.notes} onChange={(e) => setH({ ...h, notes: e.target.value })} /></Field>
            <Feedback error={act.error} />
            <Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn>
          </form>
        </Modal>
      )}
    </div>
  );
}
