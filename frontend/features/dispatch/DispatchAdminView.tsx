"use client";

import React, { useState } from "react";
import { Badge, Btn, Card, Feedback, Field, Modal, Money, Page, QueryState, Table, inputAuto, inputCls, useAction, useApi, useCustomers, useMe } from "@/components/ui";
import { CashForm, DeliveryForm, ReturnForm } from "@/features/dispatch/DeliveryForms";
import { localDate } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { isManager } from "@/lib/roles";
import type { AdminOrder, Dispatch, DispatchOrder, Driver, Route, Staff, Vehicle } from "@/types/ops";

export function DispatchAdminView({ mode }: { mode: "routes" | "drivers" | "dispatches" }) {
  if (mode === "drivers") return <DriversView />;
  if (mode === "routes") return <RoutesView />;
  return <DispatchesView />;
}

function DispatchesView() {
  const { l, t } = useLocale();
  const role = useMe().data?.role;
  const [day, setDay] = useState(localDate(1));
  const [routeId, setRouteId] = useState("");
  const [driverId, setDriverId] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const dispatches = useApi<Dispatch[]>(`/v1/admin/dispatches?delivery_date=${day}`);
  const ready = useApi<AdminOrder[]>(`/v1/admin/orders?delivery_date=${day}&status=READY&limit=500`);
  const drivers = useApi<Driver[]>("/v1/admin/drivers");
  const routes = useApi<Route[]>("/v1/admin/routes");
  const act = useAction();
  const modalAct = useAction();
  const [modal, setModal] = useState<{ kind: "deliver" | "cash" | "return"; d: Dispatch; o: DispatchOrder } | null>(null);
  const candidates = (ready.data ?? []).filter((o) => !routeId || !o.route_id || o.route_id === routeId);
  const selected = picked.filter((id) => candidates.some((o) => o.id === id));
  const close = () => { setModal(null); modalAct.setError(null); };

  return (
    <Page title={t("nav.dispatches")} actions={
      <input type="date" aria-label={l("Дата", "Күні")} className={inputAuto} value={day} onChange={(e) => { setDay(e.target.value); setPicked([]); }} />
    }>
      <Card title={l("Новая отгрузка", "Жаңа жөнелтім")}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={l("Маршрут", "Бағыт")}>
            <select className={inputCls} value={routeId} onChange={(e) => {
              const r = routes.data?.find((x) => x.id === e.target.value);
              setRouteId(e.target.value);
              if (r?.default_driver_id) setDriverId(r.default_driver_id);
            }}>
              <option value="">—</option>
              {routes.data?.map((r) => <option key={r.id} value={r.id}>{r.code} · {r.name}</option>)}
            </select>
          </Field>
          <Field label={l("Водитель", "Жүргізуші")}>
            <select className={inputCls} value={driverId} onChange={(e) => setDriverId(e.target.value)}>
              <option value="">—</option>
              {drivers.data?.filter((d) => d.is_active).map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
            </select>
          </Field>
        </div>
        <div className="my-3">
          <QueryState q={ready} empty={l("Нет готовых заказов на эту дату", "Бұл күнге дайын тапсырыс жоқ")} />
          {candidates.length > 0 && (
            <>
              <label className="mb-1 flex items-center gap-2 text-xs font-semibold">
                <input type="checkbox" checked={selected.length === candidates.length} onChange={(e) => setPicked(e.target.checked ? candidates.map((o) => o.id) : [])} />
                {l("Выбрать все", "Барлығын таңдау")}
              </label>
              {candidates.map((o) => (
                <label key={o.id} className="flex items-center gap-2 border-b border-cream-200 py-1.5 text-sm">
                  <input type="checkbox" checked={picked.includes(o.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, o.id] : picked.filter((x) => x !== o.id))} />
                  <span className="flex-1">{o.shop_name} · {o.order_number} · <span className="text-espresso-700">{o.location_address}</span></span>
                  <Money v={o.total_amount} />
                </label>
              ))}
            </>
          )}
        </div>
        <Feedback error={act.error} notice={act.notice} />
        <Btn className="mt-2" disabled={act.busy || !selected.length || !driverId} onClick={async () => {
          const r = await act.run("/v1/admin/dispatches", { delivery_date: day, driver_id: driverId, route_id: routeId || null, order_ids: selected }, { success: l("Отгрузка создана", "Жөнелтім құрылды") });
          if (r) setPicked([]);
        }}>{l("Создать отгрузку", "Жөнелтім құру")} ({selected.length})</Btn>
      </Card>

      <QueryState q={dispatches} empty={l("Отгрузок на эту дату нет", "Бұл күнге жөнелтім жоқ")} />
      {dispatches.data?.map((d) => (
        <Card key={d.id} title={<span className="flex flex-wrap items-center gap-2">{d.dispatch_number} · {d.driver_name} <Badge s={d.status} /></span>}
          actions={<a className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm font-semibold" href={`/api/v1/admin/dispatches/${d.id}/load-sheet.pdf`}>PDF</a>}>
          <Table head={["#", l("Клиент", "Клиент"), l("Заказ", "Тапсырыс"), l("Сумма", "Сома"), l("Статус", "Күйі"), ""]}>
            {d.orders.map((o) => (
              <tr key={o.order_id}>
                <td>{o.stop_order}</td>
                <td><b>{o.shop_name}</b><div className="text-xs text-espresso-700">{o.address}</div></td>
                <td>{o.order_number}</td>
                <td><Money v={o.delivered_total ?? o.total_amount} /></td>
                <td><Badge s={o.delivery_status ?? o.order_status} /></td>
                <td className="space-x-1 whitespace-nowrap">
                  {isManager(role) && !o.delivery_id && <Btn variant="secondary" onClick={() => setModal({ kind: "deliver", d, o })}>{l("Доставка", "Жеткізу")}</Btn>}
                  {isManager(role) && o.delivery_id && Number(o.delivered_total) > 0 && (
                    <>
                      <Btn variant="secondary" onClick={() => setModal({ kind: "cash", d, o })}>{l("Наличные", "Қолма-қол")}</Btn>
                      <Btn variant="secondary" onClick={() => setModal({ kind: "return", d, o })}>{l("Возврат", "Қайтару")}</Btn>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </Card>
      ))}

      {modal && (
        <Modal title={`${modal.o.shop_name} · ${modal.o.order_number}`} onClose={close}>
          {modal.kind === "deliver" && <DeliveryForm dispatchId={modal.d.id} order={modal.o} busy={modalAct.busy} error={modalAct.error}
            onSubmit={async (p) => { if (await modalAct.run("/v1/driver/deliveries", p, { idempotent: true })) close(); }} />}
          {modal.kind === "cash" && <CashForm order={modal.o} busy={modalAct.busy} error={modalAct.error}
            onSubmit={async (amount) => { if (await modalAct.run("/v1/admin/cash-collections", { driver_id: modal.d.driver_id, dispatch_id: modal.d.id, customer_id: modal.o.customer_id, order_id: modal.o.order_id, amount }, { idempotent: true })) close(); }} />}
          {modal.kind === "return" && modal.o.delivery_id && <ReturnForm deliveryId={modal.o.delivery_id} defaultType="CURRENT_DELIVERY" busy={modalAct.busy} error={modalAct.error}
            onSubmit={async (p) => { if (await modalAct.run("/v1/admin/returns", p)) close(); }} />}
        </Modal>
      )}
    </Page>
  );
}

function DriversView() {
  const { l, t } = useLocale();
  const manage = isManager(useMe().data?.role);
  const drivers = useApi<Driver[]>("/v1/admin/drivers");
  const vehicles = useApi<Vehicle[]>("/v1/admin/vehicles");
  const staff = useApi<Staff[]>(manage ? "/v1/admin/staff" : null);
  const act = useAction();
  const [f, setF] = useState({ full_name: "", phone: "", user_id: "", vehicle_id: "" });
  const [v, setV] = useState({ plate_number: "", model: "", capacity_kg: "" });
  const driverUsers = (staff.data ?? []).filter((s) => s.role === "DRIVER" && s.is_active);
  const freeUsers = driverUsers.filter((s) => !drivers.data?.some((d) => d.user_id === s.user_id));

  return (
    <Page title={t("nav.drivers")}>
      <Feedback error={act.error} notice={act.notice} />
      <Card title={t("nav.drivers")}>
        <QueryState q={drivers} />
        {!!drivers.data?.length && (
          <Table head={[l("ФИО", "Аты-жөні"), l("Телефон", "Телефон"), l("Учётная запись", "Тіркелгі"), l("Авто", "Көлік"), ""]}>
            {drivers.data.map((d) => (
              <tr key={d.id} className={d.is_active ? "" : "opacity-50"}>
                <td>{d.full_name}</td>
                <td>{d.phone}</td>
                <td>{manage ? (
                  <select aria-label="user" className={inputAuto} value={d.user_id ?? ""} onChange={(e) => act.run(`/v1/admin/drivers/${d.id}`, { user_id: e.target.value || null }, { method: "PATCH" })}>
                    <option value="">—</option>
                    {driverUsers.filter((s) => s.user_id === d.user_id || freeUsers.includes(s)).map((s) => <option key={s.user_id} value={s.user_id}>{s.email}</option>)}
                  </select>
                ) : d.user_id ? "✓" : "—"}</td>
                <td>{manage ? (
                  <select aria-label="vehicle" className={inputAuto} value={d.vehicle_id ?? ""} onChange={(e) => act.run(`/v1/admin/drivers/${d.id}`, { vehicle_id: e.target.value || null }, { method: "PATCH" })}>
                    <option value="">—</option>
                    {vehicles.data?.map((x) => <option key={x.id} value={x.id}>{x.plate_number}</option>)}
                  </select>
                ) : vehicles.data?.find((x) => x.id === d.vehicle_id)?.plate_number ?? "—"}</td>
                <td>{manage && <Btn variant="secondary" onClick={() => act.run(`/v1/admin/drivers/${d.id}`, { is_active: !d.is_active }, { method: "PATCH" })}>{d.is_active ? l("Отключить", "Өшіру") : l("Включить", "Қосу")}</Btn>}</td>
              </tr>
            ))}
          </Table>
        )}
        {manage && (
          <form className="mt-4 grid gap-2 sm:grid-cols-5" onSubmit={async (e) => {
            e.preventDefault();
            if (await act.run("/v1/admin/drivers", { ...f, user_id: f.user_id || null, vehicle_id: f.vehicle_id || null })) setF({ full_name: "", phone: "", user_id: "", vehicle_id: "" });
          }}>
            <select aria-label={l("Учётная запись", "Тіркелгі")} className={inputCls} value={f.user_id} onChange={(e) => {
              const u = freeUsers.find((s) => s.user_id === e.target.value);
              setF({ ...f, user_id: e.target.value, full_name: f.full_name || u?.full_name || "" });
            }}>
              <option value="">{l("Без учётной записи", "Тіркелгісіз")}</option>
              {freeUsers.map((s) => <option key={s.user_id} value={s.user_id}>{s.email}</option>)}
            </select>
            <input required minLength={2} placeholder={l("ФИО", "Аты-жөні")} className={inputCls} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
            <input required minLength={6} placeholder={l("Телефон", "Телефон")} className={inputCls} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
            <select className={inputCls} value={f.vehicle_id} onChange={(e) => setF({ ...f, vehicle_id: e.target.value })}>
              <option value="">{l("Авто", "Көлік")}</option>
              {vehicles.data?.map((x) => <option key={x.id} value={x.id}>{x.plate_number}</option>)}
            </select>
            <Btn type="submit" disabled={act.busy}>{t("common.add")}</Btn>
          </form>
        )}
      </Card>
      <Card title={l("Транспорт", "Көліктер")}>
        <QueryState q={vehicles} />
        <ul className="text-sm">{vehicles.data?.map((x) => <li key={x.id}>{x.plate_number} · {x.model} {x.capacity_kg ? `· ${x.capacity_kg} кг` : ""}</li>)}</ul>
        {manage && (
          <form className="mt-3 grid gap-2 sm:grid-cols-4" onSubmit={async (e) => {
            e.preventDefault();
            if (await act.run("/v1/admin/vehicles", { ...v, capacity_kg: v.capacity_kg || null })) setV({ plate_number: "", model: "", capacity_kg: "" });
          }}>
            <input required minLength={2} placeholder={l("Госномер", "Мемлекеттік нөмір")} className={inputCls} value={v.plate_number} onChange={(e) => setV({ ...v, plate_number: e.target.value })} />
            <input required minLength={2} placeholder={l("Модель", "Моделі")} className={inputCls} value={v.model} onChange={(e) => setV({ ...v, model: e.target.value })} />
            <input type="number" min="0" placeholder={l("Грузоподъёмность, кг", "Жүк көтергіштік, кг")} className={inputCls} value={v.capacity_kg} onChange={(e) => setV({ ...v, capacity_kg: e.target.value })} />
            <Btn type="submit" variant="secondary" disabled={act.busy}>{t("common.add")}</Btn>
          </form>
        )}
      </Card>
    </Page>
  );
}

function RoutesView() {
  const { l, t } = useLocale();
  const manage = isManager(useMe().data?.role);
  const routes = useApi<Route[]>("/v1/admin/routes");
  const drivers = useApi<Driver[]>("/v1/admin/drivers");
  const vehicles = useApi<Vehicle[]>("/v1/admin/vehicles");
  const customers = useCustomers();
  const act = useAction();
  const [f, setF] = useState({ code: "", name: "", default_driver_id: "", default_vehicle_id: "" });
  const [stops, setStops] = useState<string[]>([]);
  const locations = (customers.data ?? []).flatMap((c) => c.locations.filter((x) => x.is_active).map((x) => ({ id: x.id, label: `${c.shop_name} — ${x.address}` })));
  const label = (id: string) => locations.find((x) => x.id === id)?.label ?? id.slice(0, 8);

  return (
    <Page title={t("nav.routes")}>
      <QueryState q={routes} />
      <div className="grid gap-3 md:grid-cols-2">
        {routes.data?.map((r) => (
          <Card key={r.id} title={`${r.code} · ${r.name}`}>
            <p className="text-sm text-espresso-700">{drivers.data?.find((d) => d.id === r.default_driver_id)?.full_name ?? "—"} · {vehicles.data?.find((x) => x.id === r.default_vehicle_id)?.plate_number ?? "—"}</p>
            <ol className="mt-2 list-decimal pl-5 text-sm">{[...r.stops].sort((a, b) => a.stop_order - b.stop_order).map((s) => <li key={s.id}>{label(s.customer_location_id)}</li>)}</ol>
          </Card>
        ))}
      </div>
      {manage && (
        <Card title={l("Новый маршрут", "Жаңа бағыт")}>
          <form className="space-y-3" onSubmit={async (e) => {
            e.preventDefault();
            const r = await act.run("/v1/admin/routes", {
              code: f.code, name: f.name, default_driver_id: f.default_driver_id || null, default_vehicle_id: f.default_vehicle_id || null,
              stops: stops.map((id, i) => ({ customer_location_id: id, stop_order: i + 1 })),
            });
            if (r) { setF({ code: "", name: "", default_driver_id: "", default_vehicle_id: "" }); setStops([]); }
          }}>
            <div className="grid gap-2 sm:grid-cols-4">
              <input required minLength={2} placeholder="CODE" className={inputCls} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
              <input required minLength={2} placeholder={l("Название", "Атауы")} className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
              <select className={inputCls} value={f.default_driver_id} onChange={(e) => setF({ ...f, default_driver_id: e.target.value })}>
                <option value="">{l("Водитель", "Жүргізуші")}</option>
                {drivers.data?.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
              </select>
              <select className={inputCls} value={f.default_vehicle_id} onChange={(e) => setF({ ...f, default_vehicle_id: e.target.value })}>
                <option value="">{l("Авто", "Көлік")}</option>
                {vehicles.data?.map((x) => <option key={x.id} value={x.id}>{x.plate_number}</option>)}
              </select>
            </div>
            <select aria-label={l("Добавить остановку", "Аялдама қосу")} className={inputCls} value="" onChange={(e) => e.target.value && setStops([...stops, e.target.value])}>
              <option value="">{l("+ Добавить остановку", "+ Аялдама қосу")}</option>
              {locations.filter((x) => !stops.includes(x.id)).map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
            </select>
            <ol className="list-decimal pl-5 text-sm">
              {stops.map((id) => <li key={id}>{label(id)} <button type="button" className="ml-2 text-red-700" onClick={() => setStops(stops.filter((s) => s !== id))}>×</button></li>)}
            </ol>
            <Feedback error={act.error} />
            <Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn>
          </form>
        </Card>
      )}
    </Page>
  );
}
