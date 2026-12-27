"use client";

import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CloudOff, Phone, RefreshCw, Truck } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface DriverDispatch {
  id: string;
  dispatch_number: string;
  delivery_date: string;
  status: string;
  orders: Array<{
    order_id: string;
    order_number: string;
    shop_name: string;
    phone: string;
    address: string;
    total_amount: string;
    delivery_status: string | null;
  }>;
}

interface QueuedDelivery {
  idempotencyKey: string;
  dispatch_id: string;
  order_id: string;
  status: string;
}

const OFFLINE_QUEUE_KEY = "tandyropt_driver_offline_queue_v1";

function loadQueue(): QueuedDelivery[] {
  if (typeof window === "undefined") return [];
  try {
    return JSON.parse(localStorage.getItem(OFFLINE_QUEUE_KEY) ?? "[]");
  } catch {
    return [];
  }
}

function saveQueue(items: QueuedDelivery[]): void {
  if (typeof window !== "undefined") {
    localStorage.setItem(OFFLINE_QUEUE_KEY, JSON.stringify(items));
  }
}

export default function DriverMobileWorkspacePage() {
  const qc = useQueryClient();
  const [queue, setQueue] = useState<QueuedDelivery[]>([]);
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    setQueue(loadQueue());
  }, []);

  const { data: dispatches = [], isLoading } = useQuery({
    queryKey: ["driver", "dispatches"],
    queryFn: () => apiFetch<DriverDispatch[]>("/v1/driver/dispatches"),
  });

  async function flushQueue() {
    const items = loadQueue();
    if (items.length === 0) return;
    setSyncing(true);
    const remaining: QueuedDelivery[] = [];
    for (const item of items) {
      try {
        await apiFetch("/v1/driver/deliveries", {
          method: "POST",
          headers: { "Idempotency-Key": item.idempotencyKey },
          body: JSON.stringify({
            dispatch_id: item.dispatch_id,
            order_id: item.order_id,
            status: item.status,
          }),
        });
      } catch {
        remaining.push(item);
      }
    }
    saveQueue(remaining);
    setQueue(remaining);
    setSyncing(false);
    qc.invalidateQueries({ queryKey: ["driver", "dispatches"] });
  }

  async function confirmOrder(dispatchId: string, orderId: string, status: string) {
    const idemKey = `drv-${orderId}-${Date.now()}`;
    try {
      await apiFetch("/v1/driver/deliveries", {
        method: "POST",
        headers: { "Idempotency-Key": idemKey },
        body: JSON.stringify({ dispatch_id: dispatchId, order_id: orderId, status }),
      });
      qc.invalidateQueries({ queryKey: ["driver", "dispatches"] });
    } catch {
      const next = [...loadQueue(), { idempotencyKey: idemKey, dispatch_id: dispatchId, order_id: orderId, status }];
      saveQueue(next);
      setQueue(next);
    }
  }

  return (
    <main className="mx-auto min-h-screen max-w-lg bg-cream-100 px-3 py-5">
      <header className="mb-4 flex items-center justify-between rounded-2xl bg-espresso-900 px-4 py-3 text-white">
        <div className="flex items-center gap-2 font-extrabold">
          <Truck className="h-5 w-5 text-amberbrand-400" />
          Рейс водителя
        </div>
        {queue.length > 0 && (
          <button
            type="button"
            onClick={flushQueue}
            disabled={syncing}
            className="inline-flex items-center gap-1 rounded-xl bg-amberbrand-500 px-3 py-1 text-xs font-bold text-white"
          >
            <CloudOff className="h-3.5 w-3.5" />
            Синхр. ({queue.length})
            {syncing && <RefreshCw className="h-3 w-3 animate-spin" />}
          </button>
        )}
      </header>

      {isLoading ? (
        <div className="rounded-2xl bg-white p-6 text-center text-sm text-espresso-700">
          Загрузка маршрута...
        </div>
      ) : dispatches.length === 0 ? (
        <div className="rounded-2xl bg-white p-6 text-center text-sm text-espresso-700">
          На вас пока не назначено активных рейсов.
        </div>
      ) : (
        dispatches.map((d) => (
          <div key={d.id} className="mb-4 space-y-3">
            <div className="px-1 text-xs font-bold uppercase text-espresso-700">
              {d.dispatch_number} · {d.delivery_date}
            </div>
            {d.orders.map((o) => (
              <article
                key={o.order_id}
                className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm"
              >
                <div className="flex items-start justify-between">
                  <div>
                    <div className="text-base font-extrabold text-espresso-950">{o.shop_name}</div>
                    <div className="text-xs text-espresso-700">{o.address}</div>
                  </div>
                  <a
                    href={`tel:${o.phone}`}
                    className="rounded-xl bg-cream-200 p-2 text-espresso-900"
                    aria-label="Позвонить"
                  >
                    <Phone className="h-4 w-4" />
                  </a>
                </div>
                <div className="mt-2 flex items-center justify-between text-xs">
                  <span className="font-bold text-espresso-800">{o.order_number}</span>
                  <span className="text-sm font-extrabold text-amberbrand-700">
                    {o.total_amount} ₸
                  </span>
                </div>
                {o.delivery_status ? (
                  <div className="mt-3 flex items-center gap-1.5 rounded-xl bg-emerald-50 px-3 py-2 text-xs font-bold text-emerald-800">
                    <CheckCircle2 className="h-4 w-4" /> {o.delivery_status}
                  </div>
                ) : (
                  <div className="mt-3 grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => confirmOrder(d.id, o.order_id, "DELIVERED_FULL")}
                      className="rounded-xl bg-emerald-600 py-3 text-xs font-extrabold text-white"
                    >
                      Доставлено полностью
                    </button>
                    <button
                      type="button"
                      onClick={() => confirmOrder(d.id, o.order_id, "SHOP_CLOSED")}
                      className="rounded-xl border border-red-300 py-3 text-xs font-bold text-red-700"
                    >
                      Магазин закрыт
                    </button>
                  </div>
                )}
              </article>
            ))}
          </div>
        ))
      )}
    </main>
  );
}
