"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { MapPin, Phone, RefreshCw } from "lucide-react";
import { StaffShell } from "@/components/layout/StaffShell";
import { Badge, Btn, Card, Feedback, Modal, Money, QueryState, useAction, useApi, useLabel, useMe } from "@/components/ui";
import { CashForm, DeliveryForm, ReturnForm, loadedQty } from "@/features/dispatch/DeliveryForms";
import { type QueuedAction, enqueue, flushQueue, indexedDbStore, isRetryable } from "@/features/driver/offlineQueue";
import { ApiClientError, apiFetch, errorMessage, fmtQty, newIdempotencyKey } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { CashCollection, Dispatch, DispatchOrder } from "@/types/ops";

const statusOf = (e: unknown) => (e instanceof ApiClientError ? e.status : undefined);

function mapUrl(o: DispatchOrder): string {
  const q = o.latitude && o.longitude ? `${o.latitude},${o.longitude}` : o.address;
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`;
}

export default function DriverPage() {
  const { l } = useLocale();
  return (
    <StaffShell roles={["DRIVER"]} title={l("Маршрутный лист", "Бағыт парағы")}>
      <DriverWorkspace />
    </StaffShell>
  );
}

function DriverWorkspace() {
  const { l, locale } = useLocale();
  const label = useLabel();
  const userId = useMe().data!.user_id;
  const qc = useQueryClient();
  const dispatches = useApi<Dispatch[]>("/v1/driver/dispatches");
  const cash = useApi<CashCollection[]>("/v1/admin/my-cash-collections");
  const store = useMemo(() => indexedDbStore(), []);
  const [queue, setQueue] = useState<QueuedAction[]>([]);
  const [online, setOnline] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [modal, setModal] = useState<{ kind: "deliver" | "cash" | "return"; d: Dispatch; o: DispatchOrder } | null>(null);
  const retAct = useAction();
  const syncing = useRef(false);

  const reload = useCallback(async () => setQueue((await store.all()).filter((a) => a.userId === userId)), [store, userId]);
  const send = useCallback(async (a: QueuedAction) => {
    await apiFetch(a.path, { method: "POST", body: JSON.stringify(a.body), headers: { "Idempotency-Key": a.id } });
  }, []);
  const sync = useCallback(async () => {
    if (syncing.current) return;
    syncing.current = true;
    try {
      const r = await flushQueue(store, userId, send, statusOf);
      await reload();
      if (r.sent) await qc.invalidateQueries({ queryKey: ["api"] });
    } finally {
      syncing.current = false;
    }
  }, [store, userId, send, reload, qc]);

  useEffect(() => {
    const on = () => { setOnline(true); void sync(); };
    const off = () => setOnline(false);
    setOnline(navigator.onLine);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    void sync();
    const timer = setInterval(() => void sync(), 30_000);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); clearInterval(timer); };
  }, [sync]);

  const close = () => { setModal(null); setError(null); retAct.setError(null); };

  const submit = async (path: string, body: unknown, label: string) => {
    setBusy(true);
    setError(null);
    const action: QueuedAction = { id: newIdempotencyKey(), userId, path, body, label, createdAt: Date.now() };
    try {
      await send(action);
      await qc.invalidateQueries({ queryKey: ["api"] });
      setNotice(l("Сохранено", "Сақталды"));
      close();
    } catch (e) {
      if (isRetryable(statusOf(e))) {
        try {
          await enqueue(store, action);
          await reload();
          setNotice(l("Нет связи: действие сохранено и будет отправлено автоматически", "Байланыс жоқ: әрекет сақталды және автоматты түрде жіберіледі"));
          close();
        } catch (qe) {
          setError(errorMessage(qe));
        }
      } else {
        setError(errorMessage(e));
      }
    } finally {
      setBusy(false);
    }
  };

  const held = (cash.data ?? []).filter((c) => c.status === "WITH_DRIVER").reduce((s, c) => s + Number(c.amount), 0);
  const queuedOrders = new Set(queue.filter((a) => !a.error && a.path === "/v1/driver/deliveries").map((a) => (a.body as { order_id: string }).order_id));
  const list = (dispatches.data ?? []).slice(0, 10);

  return (
    <div className="space-y-4">
      {!online && <div className="rounded-xl bg-amber-100 px-4 py-2 text-sm font-semibold text-amber-900">{l("Офлайн-режим", "Офлайн режим")}</div>}
      <Feedback notice={notice} />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div><div className="text-xs text-espresso-700">{l("Наличные к сдаче", "Тапсырылатын қолма-қол")}</div><b className="text-xl"><Money v={held.toFixed(2)} /></b></div>
          <Btn variant="secondary" onClick={() => { void sync(); void dispatches.refetch(); }}><RefreshCw className="h-4 w-4" />{l("Обновить", "Жаңарту")}</Btn>
        </div>
      </Card>
      {queue.length > 0 && (
        <Card title={`${l("Очередь отправки", "Жіберу кезегі")}: ${queue.length}`}>
          {queue.map((a) => (
            <div key={a.id} className="flex items-center justify-between gap-2 py-1 text-sm">
              <span>{a.label}{a.error && <span className="block text-xs text-red-700">{a.error}</span>}</span>
              {a.error && <Btn variant="danger" onClick={async () => { await store.remove(a.id); await reload(); }}>{l("Удалить", "Жою")}</Btn>}
            </div>
          ))}
        </Card>
      )}
      <QueryState q={dispatches} empty={l("Назначенных рейсов нет", "Тағайындалған рейс жоқ")} />
      {list.map((d) => (
        <section key={d.id} className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-extrabold">{d.delivery_date} · {d.dispatch_number}</h2>
            <Badge s={d.status} />
            <a className="ml-auto text-sm font-semibold text-amberbrand-700 underline" href={`/api/v1/admin/dispatches/${d.id}/load-sheet.pdf`}>PDF</a>
          </div>
          {d.orders.map((o) => {
            const queued = queuedOrders.has(o.order_id);
            const collected = (cash.data ?? []).filter((c) => c.order_id === o.order_id && c.status !== "CANCELLED");
            return (
              <Card key={o.order_id}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-bold">{o.stop_order}. {o.shop_name}</div>
                    <div className="text-sm text-espresso-700">{o.address}</div>
                    <div className="text-xs text-espresso-700">{o.order_number} · {label(o.payment_method)}{o.preferred_delivery_time ? ` · ${o.preferred_delivery_time}` : ""}</div>
                    {o.comment && <div className="mt-1 text-xs italic">{o.comment}</div>}
                  </div>
                  <div className="text-right">
                    <Badge s={queued ? "PENDING" : o.delivery_status ?? o.order_status} />
                    <div className="mt-1 font-bold"><Money v={o.delivered_total ?? o.total_amount} /></div>
                  </div>
                </div>
                <ul className="my-2 text-sm">
                  {o.items.map((i) => <li key={i.order_item_id}>{locale === "kk" && i.name_kk ? i.name_kk : i.name_ru} × {fmtQty(loadedQty(i))}</li>)}
                </ul>
                {collected.map((c) => <div key={c.id} className="text-xs">{l("Принято наличными", "Қолма-қол қабылданды")}: <Money v={c.amount} /></div>)}
                <div className="mt-2 flex flex-wrap gap-2">
                  <a href={`tel:${o.phone}`} className="inline-flex items-center gap-1 rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"><Phone className="h-4 w-4" />{o.phone}</a>
                  <a href={mapUrl(o)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"><MapPin className="h-4 w-4" />{l("Карта", "Карта")}</a>
                  {!o.delivery_id && !queued && <Btn onClick={() => setModal({ kind: "deliver", d, o })}>{l("Отметить доставку", "Жеткізуді белгілеу")}</Btn>}
                  {o.delivery_id && Number(o.delivered_total) > 0 && (
                    <>
                      <Btn variant="secondary" onClick={() => setModal({ kind: "cash", d, o })}>{l("Наличные", "Қолма-қол")}</Btn>
                      <Btn variant="secondary" onClick={() => setModal({ kind: "return", d, o })}>{l("Возврат", "Қайтару")}</Btn>
                    </>
                  )}
                </div>
              </Card>
            );
          })}
        </section>
      ))}
      {modal && (
        <Modal title={modal.o.shop_name} onClose={close}>
          {modal.kind === "deliver" && <DeliveryForm dispatchId={modal.d.id} order={modal.o} busy={busy} error={error}
            onSubmit={(p) => submit("/v1/driver/deliveries", p, `${modal.o.shop_name} · ${p.status}`)} />}
          {modal.kind === "cash" && <CashForm order={modal.o} busy={busy} error={error}
            onSubmit={(amount) => submit("/v1/admin/cash-collections", { dispatch_id: modal.d.id, customer_id: modal.o.customer_id, order_id: modal.o.order_id, amount }, `${modal.o.shop_name} · ${amount} ₸`)} />}
          {modal.kind === "return" && modal.o.delivery_id && <ReturnForm deliveryId={modal.o.delivery_id} defaultType="CURRENT_DELIVERY" busy={retAct.busy} error={retAct.error}
            onSubmit={async (p) => { if (await retAct.run("/v1/admin/returns", p)) { setNotice(l("Возврат оформлен", "Қайтару рәсімделді")); close(); } }} />}
        </Modal>
      )}
    </div>
  );
}
