"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, MapPin, Plus, Truck } from "lucide-react";
import { ApiClientError, apiFetch } from "@/lib/api";

interface Driver {
  id: string;
  full_name: string;
  phone: string;
  vehicle_id: string | null;
}

interface Vehicle {
  id: string;
  plate_number: string;
  model: string;
}

interface RouteRow {
  id: string;
  code: string;
  name: string;
  default_driver_id: string | null;
}

interface DispatchRow {
  id: string;
  dispatch_number: string;
  delivery_date: string;
  driver_name: string;
  status: string;
  orders: Array<{
    order_id: string;
    order_number: string;
    shop_name: string;
    address: string;
    order_status: string;
    delivery_status: string | null;
    total_amount: string;
  }>;
}

export function DispatchAdminView({ mode }: { mode: "routes" | "drivers" | "dispatches" }) {
  const qc = useQueryClient();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [plate, setPlate] = useState("");
  const [model, setModel] = useState("");
  const [routeCode, setRouteCode] = useState("");
  const [routeName, setRouteName] = useState("");

  const { data: drivers = [] } = useQuery({
    queryKey: ["admin", "drivers"],
    queryFn: () => apiFetch<Driver[]>("/v1/admin/drivers"),
  });
  const { data: vehicles = [] } = useQuery({
    queryKey: ["admin", "vehicles"],
    queryFn: () => apiFetch<Vehicle[]>("/v1/admin/vehicles"),
  });
  const { data: routes = [] } = useQuery({
    queryKey: ["admin", "routes"],
    queryFn: () => apiFetch<RouteRow[]>("/v1/admin/routes"),
  });
  const { data: dispatches = [] } = useQuery({
    queryKey: ["admin", "dispatches"],
    queryFn: () => apiFetch<DispatchRow[]>("/v1/admin/dispatches"),
  });

  const addDriver = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/drivers", {
        method: "POST",
        body: JSON.stringify({ full_name: fullName, phone }),
      }),
    onSuccess: () => {
      setFullName("");
      setPhone("");
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "drivers"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка"),
  });

  const addVehicle = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/vehicles", {
        method: "POST",
        body: JSON.stringify({ plate_number: plate, model }),
      }),
    onSuccess: () => {
      setPlate("");
      setModel("");
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "vehicles"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка"),
  });

  const addRoute = useMutation({
    mutationFn: () =>
      apiFetch("/v1/admin/routes", {
        method: "POST",
        body: JSON.stringify({ code: routeCode, name: routeName }),
      }),
    onSuccess: () => {
      setRouteCode("");
      setRouteName("");
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["admin", "routes"] });
    },
    onError: (e) => setErrorMsg(e instanceof ApiClientError ? e.message : "Ошибка"),
  });

  return (
    <div className="space-y-5">
      <h1 className="flex items-center gap-2 text-2xl font-extrabold text-espresso-950">
        {mode === "routes" && (
          <>
            <MapPin className="h-6 w-6 text-amberbrand-600" /> Маршруты доставки
          </>
        )}
        {mode === "drivers" && (
          <>
            <Truck className="h-6 w-6 text-amberbrand-600" /> Водители и транспорт
          </>
        )}
        {mode === "dispatches" && (
          <>
            <Truck className="h-6 w-6 text-amberbrand-600" /> Отгрузки и маршрутные листы
          </>
        )}
      </h1>

      {errorMsg && (
        <div className="rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800">
          {errorMsg}
        </div>
      )}

      {mode === "drivers" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <section className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
            <h2 className="font-extrabold text-espresso-950">Водители ({drivers.length})</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addDriver.mutate();
              }}
              className="mt-3 flex gap-2"
            >
              <input
                required
                placeholder="ФИО"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="flex-1 rounded-xl border border-cream-300 px-3 py-2 text-sm"
              />
              <input
                required
                placeholder="+7701..."
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-40 rounded-xl border border-cream-300 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-xl bg-amberbrand-500 px-3 py-2 text-xs font-bold text-white"
              >
                <Plus className="h-4 w-4" /> Добавить
              </button>
            </form>
            <ul className="mt-4 divide-y divide-cream-200 text-sm">
              {drivers.map((d) => (
                <li key={d.id} className="flex justify-between py-2">
                  <span className="font-bold text-espresso-950">{d.full_name}</span>
                  <span className="text-espresso-700">{d.phone}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
            <h2 className="font-extrabold text-espresso-950">Транспорт ({vehicles.length})</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addVehicle.mutate();
              }}
              className="mt-3 flex gap-2"
            >
              <input
                required
                placeholder="Госномер"
                value={plate}
                onChange={(e) => setPlate(e.target.value)}
                className="w-36 rounded-xl border border-cream-300 px-3 py-2 text-sm"
              />
              <input
                required
                placeholder="Модель (Gazelle...)"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                className="flex-1 rounded-xl border border-cream-300 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-xl bg-espresso-900 px-3 py-2 text-xs font-bold text-white"
              >
                <Plus className="h-4 w-4" /> Добавить
              </button>
            </form>
            <ul className="mt-4 divide-y divide-cream-200 text-sm">
              {vehicles.map((v) => (
                <li key={v.id} className="flex justify-between py-2">
                  <span className="font-bold text-espresso-950">{v.plate_number}</span>
                  <span className="text-espresso-700">{v.model}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {mode === "routes" && (
        <section className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              addRoute.mutate();
            }}
            className="flex flex-wrap gap-2"
          >
            <input
              required
              placeholder="Код (NORTH-1)"
              value={routeCode}
              onChange={(e) => setRouteCode(e.target.value)}
              className="w-40 rounded-xl border border-cream-300 px-3 py-2 text-sm"
            />
            <input
              required
              placeholder="Название маршрута"
              value={routeName}
              onChange={(e) => setRouteName(e.target.value)}
              className="flex-1 rounded-xl border border-cream-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-xl bg-amberbrand-500 px-4 py-2 text-xs font-bold text-white"
            >
              <Plus className="h-4 w-4" /> Создать маршрут
            </button>
          </form>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {routes.map((r) => (
              <div key={r.id} className="rounded-2xl border border-cream-200 bg-cream-50 p-4">
                <div className="text-xs font-bold text-amberbrand-700">{r.code}</div>
                <div className="mt-1 font-extrabold text-espresso-950">{r.name}</div>
              </div>
            ))}
          </div>
        </section>
      )}

      {mode === "dispatches" && (
        <div className="space-y-3">
          {dispatches.length === 0 ? (
            <div className="rounded-2xl border border-cream-300 bg-white p-6 text-center text-espresso-700">
              Отгрузок пока нет.
            </div>
          ) : (
            dispatches.map((d) => (
              <div key={d.id} className="rounded-2xl border border-cream-300 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-extrabold text-espresso-950">{d.dispatch_number}</span>
                    <span className="ml-2 text-xs text-espresso-700">
                      {d.delivery_date} · {d.driver_name}
                    </span>
                  </div>
                  <a
                    href={`/api/v1/admin/dispatches/${d.id}/load-sheet.pdf`}
                    className="inline-flex items-center gap-1 rounded-xl border border-cream-300 px-3 py-1.5 text-xs font-bold text-espresso-900"
                  >
                    <FileText className="h-3.5 w-3.5" /> Маршрутный лист PDF
                  </a>
                </div>
                <ul className="mt-3 divide-y divide-cream-200 text-xs">
                  {d.orders.map((o) => (
                    <li key={o.order_id} className="flex justify-between py-2">
                      <span>
                        <strong>{o.order_number}</strong> · {o.shop_name} ({o.address})
                      </span>
                      <span className="font-bold text-amberbrand-700">
                        {o.delivery_status ?? o.order_status} · {o.total_amount} ₸
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
