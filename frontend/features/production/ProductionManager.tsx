"use client";

import React, { useState } from "react";
import { Badge, Btn, Card, Feedback, Field, Modal, Page, QueryState, Table, inputAuto, inputCls, useAction, useApi, useMe, useProducts } from "@/components/ui";
import { fmtQty, localDate } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { isManager } from "@/lib/roles";
import type { AdminOrder } from "@/types/ops";

interface PlanItem {
  id: string; product_id: string; product_sku: string; product_name_ru: string; product_name_kk: string; unit: string;
  ordered_qty: string; reserve_qty: string; planned_qty: string; produced_qty: string; defect_qty: string;
  good_qty: string; shortage_qty: string; status: string;
}
interface Plan {
  id: string; delivery_date: string; status: string; revision_number: number; linked_order_count: number;
  linked_order_ids: string[]; diff_summary_json: { changes?: { sku: string; delta: string }[] } | null; items: PlanItem[];
}
interface Shift { id: string; code: string; name: string; start_time: string; end_time: string }
interface Stock { product_id: string; product_sku: string; product_name_ru: string; available_qty: string }

export function ProductionManager({ bakerMode = false }: { bakerMode?: boolean }) {
  const { l, t, locale } = useLocale();
  const role = useMe().data?.role;
  const [day, setDay] = useState(localDate(1));
  const [shift, setShift] = useState("");
  const plans = useApi<Plan[]>("/v1/admin/production/plans");
  const shifts = useApi<Shift[]>(bakerMode ? null : "/v1/admin/production/shifts");
  const act = useAction();
  const [batch, setBatch] = useState<Record<string, { p: string; d: string }>>({});
  const [alloc, setAlloc] = useState<{ plan: Plan; item: PlanItem } | null>(null);
  const canBake = role === "OWNER" || role === "ADMIN" || role === "BAKER";
  const visible = (plans.data ?? []).filter((p) => !bakerMode || p.status === "IN_PROGRESS" || p.delivery_date >= localDate());

  return (
    <Page
      title={bakerMode ? l("Рабочее место пекаря", "Наубайшының жұмыс орны") : t("nav.production")}
      actions={!bakerMode && (
        <>
          <input type="date" aria-label={l("Дата доставки", "Жеткізу күні")} className={inputAuto} value={day} onChange={(e) => setDay(e.target.value)} />
          {!!shifts.data?.length && (
            <select className={inputAuto} value={shift} onChange={(e) => setShift(e.target.value)}>
              <option value="">{l("Все смены", "Барлық ауысымдар")}</option>
              {shifts.data.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          )}
          <Btn disabled={act.busy} onClick={() => act.run("/v1/admin/production/plans/generate", { delivery_date: day, shift_id: shift || null })}>
            {l("Сформировать план", "Жоспар құру")}
          </Btn>
        </>
      )}
    >
      <Feedback error={act.error} notice={act.notice} />
      <QueryState q={plans} empty={l("Планов пока нет. Подтвердите заказы и сформируйте план.", "Жоспар жоқ. Тапсырыстарды растап, жоспар құрыңыз.")} />
      {visible.map((plan) => (
        <Card
          key={plan.id}
          title={<span className="flex flex-wrap items-center gap-2">{l("Доставка", "Жеткізу")} {plan.delivery_date} · rev {plan.revision_number} <Badge s={plan.status} /></span>}
          actions={
            <>
              <a className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-semibold" href={`/api/v1/admin/production/plans/${plan.id}/sheet.pdf`}>PDF</a>
              {plan.status === "IN_PROGRESS" && canBake && (
                <Btn disabled={act.busy} onClick={() => act.run(`/v1/admin/production/plans/${plan.id}/complete`)}>{l("Завершить смену", "Ауысымды аяқтау")}</Btn>
              )}
            </>
          }
        >
          <p className="mb-3 text-xs text-espresso-700">
            {l("Заказов", "Тапсырыс")}: {plan.linked_order_count}
            {plan.diff_summary_json?.changes?.map((c) => ` · ${c.sku} ${fmtQty(c.delta)}`).join("")}
          </p>
          <div className="grid gap-3 md:grid-cols-2">
            {plan.items.map((it) => {
              const key = `${plan.id}:${it.product_id}`;
              const b = batch[key] ?? { p: "", d: "0" };
              return (
                <div key={it.id} className="rounded-xl border border-cream-300 bg-white p-3" data-testid="plan-item">
                  <div className="font-bold">{locale === "kk" ? it.product_name_kk : it.product_name_ru}</div>
                  <div className="text-xs text-espresso-700">
                    {it.product_sku} · {l("Заказ", "Тапсырыс")} {fmtQty(it.ordered_qty)} + {l("резерв", "қор")} {fmtQty(it.reserve_qty)} = <b>{fmtQty(it.planned_qty)}</b>
                  </div>
                  <div className="my-2 grid grid-cols-3 gap-2 text-center text-xs">
                    <div><div>{l("Годных", "Жарамды")}</div><b className="text-base text-emerald-700">{fmtQty(it.good_qty)}</b></div>
                    <div><div>{l("Брак", "Ақау")}</div><b className="text-base text-red-700">{fmtQty(it.defect_qty)}</b></div>
                    <div><div>{l("Дефицит", "Тапшылық")}</div><b className="text-base text-amberbrand-700">{fmtQty(it.shortage_qty)}</b></div>
                  </div>
                  {plan.status === "IN_PROGRESS" && canBake && (
                    <form className="flex items-end gap-2" onSubmit={async (e) => {
                      e.preventDefault();
                      const r = await act.run(`/v1/admin/production/plans/${plan.id}/batches`, { product_id: it.product_id, produced_qty: b.p, defect_qty: b.d || "0" });
                      if (r) setBatch((s) => ({ ...s, [key]: { p: "", d: "0" } }));
                    }}>
                      <Field label={l("Выпуск", "Шығарылым")}><input required type="number" min="0" step="any" className={inputCls} value={b.p} onChange={(e) => setBatch((s) => ({ ...s, [key]: { ...b, p: e.target.value } }))} /></Field>
                      <Field label={l("Брак", "Ақау")}><input type="number" min="0" step="any" className={inputCls} value={b.d} onChange={(e) => setBatch((s) => ({ ...s, [key]: { ...b, d: e.target.value } }))} /></Field>
                      <Btn type="submit" disabled={act.busy}>{l("Партия", "Партия")}</Btn>
                    </form>
                  )}
                  {plan.status === "IN_PROGRESS" && isManager(role) && Number(it.shortage_qty) > 0 && Number(it.good_qty) > 0 && (
                    <Btn variant="secondary" className="mt-2 w-full" onClick={() => setAlloc({ plan, item: it })}>{l("Распределить дефицит", "Тапшылықты бөлу")}</Btn>
                  )}
                </div>
              );
            })}
          </div>
        </Card>
      ))}
      {!bakerMode && <StockPanel day={day} />}
      {!bakerMode && isManager(role) && <ShiftsPanel shifts={shifts.data ?? []} />}
      {alloc && <AllocModal plan={alloc.plan} item={alloc.item} onClose={() => setAlloc(null)} />}
    </Page>
  );
}

function AllocModal({ plan, item, onClose }: { plan: Plan; item: PlanItem; onClose: () => void }) {
  const { l, t } = useLocale();
  const orders = useApi<AdminOrder[]>(`/v1/admin/orders?delivery_date=${plan.delivery_date}&status=IN_PRODUCTION&limit=500`);
  const act = useAction();
  const [vals, setVals] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const rows = (orders.data ?? [])
    .filter((o) => plan.linked_order_ids.includes(o.id))
    .flatMap((o) => o.items.filter((i) => i.product_id === item.product_id).map((i) => ({ o, i })));
  const val = (i: AdminOrder["items"][number]) => vals[i.id] ?? fmtQty(i.allocated_qty ?? i.ordered_qty);
  const total = rows.reduce((s, r) => s + Number(val(r.i) || 0), 0);
  return (
    <Modal title={l("Распределение дефицита", "Тапшылықты бөлу")} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        const r = await act.run(`/v1/admin/production/plans/${plan.id}/allocate-shortage`, {
          product_id: item.product_id, reason,
          allocations: rows.map(({ o, i }) => ({ order_id: o.id, order_item_id: i.id, allocated_qty: val(i) || "0" })),
        });
        if (r) onClose();
      }}>
        <p className="text-sm">{l("Доступно", "Бар")}: <b>{fmtQty(item.good_qty)}</b> · {l("Распределено", "Бөлінді")}: <b>{total}</b></p>
        <QueryState q={orders} />
        {rows.map(({ o, i }) => (
          <div key={i.id} className="flex items-center gap-2 text-sm">
            <span className="flex-1">{o.shop_name} ({fmtQty(i.ordered_qty)})</span>
            <input type="number" min="0" max={i.ordered_qty} step="any" className={`${inputAuto} w-28`} value={val(i)} onChange={(e) => setVals((v) => ({ ...v, [i.id]: e.target.value }))} />
          </div>
        ))}
        <Field label={l("Причина", "Себебі")}><input required minLength={2} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <Feedback error={act.error} />
        <Btn type="submit" disabled={act.busy || !rows.length}>{t("common.save")}</Btn>
      </form>
    </Modal>
  );
}

function StockPanel({ day }: { day: string }) {
  const { l } = useLocale();
  const role = useMe().data?.role;
  const stock = useApi<Stock[]>(`/v1/admin/production/stock?delivery_date=${day}`);
  const products = useProducts(isManager(role));
  const act = useAction();
  const [f, setF] = useState({ product_id: "", qty_delta: "", movement_type: "WRITEOFF", reason: "" });
  return (
    <Card title={`${l("Склад на", "Қойма")} ${day}`}>
      <QueryState q={stock} />
      {!!stock.data?.length && (
        <Table head={["SKU", l("Товар", "Тауар"), l("Остаток", "Қалдық")]}>
          {stock.data.map((s) => <tr key={s.product_id}><td>{s.product_sku}</td><td>{s.product_name_ru}</td><td>{fmtQty(s.available_qty)}</td></tr>)}
        </Table>
      )}
      {isManager(role) && (
        <form className="mt-3 grid gap-2 sm:grid-cols-5" onSubmit={async (e) => {
          e.preventDefault();
          if (await act.run("/v1/admin/production/stock/adjust", { ...f, delivery_date: day })) setF({ ...f, qty_delta: "", reason: "" });
        }}>
          <select required aria-label="product" className={inputCls} value={f.product_id} onChange={(e) => setF({ ...f, product_id: e.target.value })}>
            <option value="">{l("Товар", "Тауар")}</option>
            {products.data?.map((p) => <option key={p.id} value={p.id}>{p.name_ru}</option>)}
          </select>
          <select className={inputCls} value={f.movement_type} onChange={(e) => setF({ ...f, movement_type: e.target.value })}>
            <option value="WRITEOFF">{l("Списание", "Есептен шығару")}</option>
            <option value="MANUAL_ADJUSTMENT">{l("Корректировка ±", "Түзету ±")}</option>
          </select>
          <input required type="number" step="any" placeholder={l("Кол-во", "Саны")} className={inputCls} value={f.qty_delta} onChange={(e) => setF({ ...f, qty_delta: e.target.value })} />
          <input required minLength={2} placeholder={l("Причина", "Себебі")} className={inputCls} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
          <Btn type="submit" variant="secondary" disabled={act.busy}>{l("Провести", "Өткізу")}</Btn>
        </form>
      )}
      <div className="mt-2"><Feedback error={act.error} /></div>
    </Card>
  );
}

function ShiftsPanel({ shifts }: { shifts: Shift[] }) {
  const { l, t } = useLocale();
  const act = useAction();
  const [f, setF] = useState({ code: "", name: "", start_time: "22:00", end_time: "06:00" });
  return (
    <Card title={l("Смены", "Ауысымдар")}>
      <ul className="mb-3 text-sm">{shifts.map((s) => <li key={s.id}>{s.code} · {s.name} · {s.start_time.slice(0, 5)}–{s.end_time.slice(0, 5)}</li>)}</ul>
      <form className="grid gap-2 sm:grid-cols-5" onSubmit={async (e) => {
        e.preventDefault();
        if (await act.run("/v1/admin/production/shifts", f)) setF({ ...f, code: "", name: "" });
      }}>
        <input required minLength={2} placeholder="CODE" className={inputCls} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
        <input required minLength={2} placeholder={l("Название", "Атауы")} className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input type="time" className={inputCls} value={f.start_time} onChange={(e) => setF({ ...f, start_time: e.target.value })} />
        <input type="time" className={inputCls} value={f.end_time} onChange={(e) => setF({ ...f, end_time: e.target.value })} />
        <Btn type="submit" variant="secondary" disabled={act.busy}>{t("common.add")}</Btn>
      </form>
      <div className="mt-2"><Feedback error={act.error} /></div>
    </Card>
  );
}
