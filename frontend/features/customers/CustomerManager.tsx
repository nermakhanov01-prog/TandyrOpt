"use client";

import React, { useState } from "react";
import { Btn, Card, Feedback, Field, Modal, Money, Page, QueryState, Table, inputAuto, inputCls, useAction, useApi, useLabel, useMe } from "@/components/ui";
import { CREDIT_POLICIES, RETURN_POLICIES } from "@/features/customers/labels";
import { apiFetch, errorMessage } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { canApproveCredit, isManager, isOps } from "@/lib/roles";
import type { Customer, CustomerLocation, ImportPreviewResponse, IssueAccessLinkResponse, PriceList } from "@/types/api";
import type { Route } from "@/types/ops";

const PAYMENT_TYPES = ["CASH", "BANK_TRANSFER", "QR", "INVOICE", "MIXED"];
const METHODS = ["CASH", "BANK_TRANSFER", "QR", "INVOICE"];

export function CustomerManager() {
  const { l, t } = useLocale();
  const role = useMe().data?.role;
  const label = useLabel();
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState(false);
  const [editing, setEditing] = useState<Customer | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const [link, setLink] = useState<{ shop: string; url: string } | null>(null);
  const qs = new URLSearchParams({ include_archived: String(archived), ...(search.trim() ? { search: search.trim() } : {}) });
  const q = useApi<Customer[]>(`/v1/admin/customers?${qs}`);
  const act = useAction();

  return (
    <Page title={t("customers.title")} actions={
      <>
        {isManager(role) && <Btn variant="secondary" onClick={() => setImporting(true)}>{t("customers.importCsv")}</Btn>}
        {isOps(role) && <Btn onClick={() => setEditing("new")}>{t("customers.addCustomer")}</Btn>}
      </>
    }>
      <Feedback error={act.error} />
      <Card>
        <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          <input className={`${inputAuto} w-full max-w-sm`} placeholder={t("common.search")} value={search} onChange={(e) => setSearch(e.target.value)} />
          <label className="flex items-center gap-2"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />{l("Показывать неактивных", "Белсенді еместерді көрсету")}</label>
        </div>
        <QueryState q={q} empty={t("customers.empty")} />
        {!!q.data?.length && (
          <Table head={[t("customers.shopName"), t("customers.contactPerson"), t("customers.locations"), t("customers.creditLimit"), t("customers.personalLink"), ""]}>
            {q.data.map((c) => (
              <tr key={c.id} className={c.is_active ? "" : "opacity-50"}>
                <td><b>{c.shop_name}</b><div className="text-xs text-espresso-700">{label(c.payment_type)} · {c.payment_term_days} {l("дн.", "күн")}</div></td>
                <td>{c.contact_person}<div className="text-xs text-espresso-700">{c.phone}</div></td>
                <td className="text-xs">{c.locations.filter((x) => x.is_active).map((x) => <div key={x.id}>{x.label}: {x.address}</div>)}</td>
                <td><Money v={c.credit_settings?.credit_limit} /></td>
                <td>
                  {isOps(role) && (
                    <div className="flex flex-wrap items-center gap-1">
                      {c.active_token && <span className="rounded bg-emerald-100 px-1.5 text-xs text-emerald-800">{c.active_token.token_prefix}…</span>}
                      <Btn variant="secondary" className="!px-2 !py-1 text-xs" disabled={act.busy} onClick={async () => {
                        const r = await act.run<IssueAccessLinkResponse>(`/v1/admin/customers/${c.id}/access-link`, { expires_in_days: 90 });
                        if (r) setLink({ shop: c.shop_name, url: r.personal_url });
                      }}>{c.active_token ? l("Перевыпустить", "Қайта шығару") : l("Выдать ссылку", "Сілтеме беру")}</Btn>
                      {c.active_token && <Btn variant="danger" className="!px-2 !py-1 text-xs" disabled={act.busy} onClick={() => act.run(`/v1/admin/customers/${c.id}/access-link/revoke?reason=manual_admin_revoke`)}>{l("Отозвать", "Қайтарып алу")}</Btn>}
                    </div>
                  )}
                </td>
                <td><Btn variant="secondary" className="!px-2 !py-1 text-xs" onClick={() => setEditing(c)}>{t("common.edit")}</Btn></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {editing && <CustomerForm customer={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {importing && <ImportModal onClose={() => setImporting(false)} />}
      {link && (
        <Modal title={link.shop} onClose={() => setLink(null)}>
          <p className="mb-2 text-sm text-espresso-700">{l("Скопируйте ссылку сейчас: повторно она не показывается.", "Сілтемені қазір көшіріңіз: ол қайта көрсетілмейді.")}</p>
          <input readOnly aria-label="link" className={inputCls} value={link.url} onFocus={(e) => e.target.select()} />
          <Btn className="mt-3" onClick={() => navigator.clipboard?.writeText(link.url)}>{l("Копировать", "Көшіру")}</Btn>
        </Modal>
      )}
    </Page>
  );
}

function CustomerForm({ customer: c, onClose }: { customer: Customer | null; onClose: () => void }) {
  const { l, t } = useLocale();
  const role = useMe().data?.role;
  const credit = canApproveCredit(role);
  const label = useLabel();
  const routes = useApi<Route[]>("/v1/admin/routes");
  const lists = useApi<PriceList[]>(isManager(role) ? "/v1/admin/pricing/price-lists" : null);
  const act = useAction();
  const cs = c?.credit_settings;
  const [f, setF] = useState({
    shop_name: c?.shop_name ?? "", legal_name: c?.legal_name ?? "", contact_person: c?.contact_person ?? "",
    phone: c?.phone ?? "", whatsapp: c?.whatsapp ?? "", payment_type: c?.payment_type ?? "CASH",
    allowed_payment_methods: c?.allowed_payment_methods ?? ["CASH", "BANK_TRANSFER", "QR"],
    locale: c?.locale ?? "", default_route_id: c?.default_route_id ?? "", preferred_delivery_time: c?.preferred_delivery_time ?? "",
    comment: c?.comment ?? "", step_up_pin: "", is_active: c?.is_active ?? true, address: "", district: "",
    price_list_id: c?.price_list_id ?? "",
    credit_limit: cs?.credit_limit ?? "0", payment_term_days: String(cs?.payment_term_days ?? c?.payment_term_days ?? 0),
    credit_policy: cs?.credit_policy ?? "", returns_allowed: cs?.returns_allowed ?? true,
    return_credit_policy: cs?.return_credit_policy ?? "APPROVAL_REQUIRED",
  });
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((p) => ({ ...p, [k]: v }));
  const text = (k: "shop_name" | "legal_name" | "contact_person" | "phone" | "whatsapp" | "preferred_delivery_time" | "comment" | "address" | "district", label: string, req = false) => (
    <Field label={label}><input required={req} className={inputCls} value={f[k]} onChange={(e) => set(k, e.target.value)} /></Field>
  );

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {
      shop_name: f.shop_name, legal_name: f.legal_name || null, contact_person: f.contact_person, phone: f.phone,
      whatsapp: f.whatsapp || null, payment_type: f.payment_type, allowed_payment_methods: f.allowed_payment_methods,
      locale: f.locale || null, default_route_id: f.default_route_id || null,
      preferred_delivery_time: f.preferred_delivery_time || null, comment: f.comment || null,
    };
    if (f.step_up_pin) body.step_up_pin = f.step_up_pin;
    if (credit) {
      body.credit_settings = {
        credit_limit: f.credit_limit || "0", payment_term_days: Number(f.payment_term_days) || 0,
        returns_allowed: f.returns_allowed, return_credit_policy: f.return_credit_policy,
        ...(f.credit_policy ? { credit_policy: f.credit_policy } : {}),
      };
    }
    const saved = c
      ? await act.run<Customer>(`/v1/admin/customers/${c.id}`, { ...body, is_active: f.is_active }, { method: "PATCH" })
      : await act.run<Customer>("/v1/admin/customers", { ...body, locations: [{ address: f.address, district: f.district || null, route_id: f.default_route_id || null, is_primary: true }] });
    if (!saved) return;
    if (isManager(role) && f.price_list_id !== (c?.price_list_id ?? "")) {
      if (!(await act.run(`/v1/admin/pricing/customers/${saved.id}/price-list`, { price_list_id: f.price_list_id || null }, { method: "PUT" }))) return;
    }
    onClose();
  };

  return (
    <Modal title={c?.shop_name ?? t("customers.addCustomer")} onClose={onClose}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={save}>
        {text("shop_name", t("customers.shopName"), true)}
        {text("legal_name", l("Юр. название", "Заңды атауы"))}
        {text("contact_person", t("customers.contactPerson"), true)}
        {text("phone", l("Телефон", "Телефон"), true)}
        {text("whatsapp", "WhatsApp")}
        <Field label={l("Язык клиента", "Клиент тілі")}>
          <select className={inputCls} value={f.locale} onChange={(e) => set("locale", e.target.value)}><option value="">—</option><option value="ru">Русский</option><option value="kk">Қазақша</option></select>
        </Field>
        {!c && <>{text("address", l("Адрес", "Мекенжай"), true)}{text("district", l("Район", "Аудан"))}</>}
        <Field label={l("Тип оплаты", "Төлем түрі")}>
          <select className={inputCls} value={f.payment_type} onChange={(e) => set("payment_type", e.target.value as typeof f.payment_type)}>{PAYMENT_TYPES.map((p) => <option key={p} value={p}>{label(p)}</option>)}</select>
        </Field>
        <Field label={l("Маршрут по умолчанию", "Әдепкі бағыт")}>
          <select className={inputCls} value={f.default_route_id} onChange={(e) => set("default_route_id", e.target.value)}>
            <option value="">—</option>{routes.data?.map((r) => <option key={r.id} value={r.id}>{r.code} · {r.name}</option>)}
          </select>
        </Field>
        <div className="flex flex-wrap gap-3 text-sm sm:col-span-2">
          {[...new Set([...METHODS, ...f.allowed_payment_methods])].map((m) => (
            <label key={m} className="flex items-center gap-1"><input type="checkbox" checked={f.allowed_payment_methods.includes(m)}
              onChange={(e) => set("allowed_payment_methods", e.target.checked ? [...f.allowed_payment_methods, m] : f.allowed_payment_methods.filter((x) => x !== m))} />{label(m)}</label>
          ))}
        </div>
        {text("preferred_delivery_time", l("Желаемое время доставки", "Қалаулы жеткізу уақыты"))}
        <Field label={`PIN${c?.has_step_up_pin ? " ✓" : ""}`}><input inputMode="numeric" pattern="\d{4,6}" className={inputCls} value={f.step_up_pin} onChange={(e) => set("step_up_pin", e.target.value)} /></Field>
        {isManager(role) && (
          <Field label={l("Прайс-лист", "Баға тізімі")}>
            <select className={inputCls} value={f.price_list_id} onChange={(e) => set("price_list_id", e.target.value)}>
              <option value="">—</option>{lists.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
        )}
        {text("comment", l("Комментарий", "Түсініктеме"))}
        {credit && (
          <fieldset className="grid gap-3 rounded-xl border border-cream-300 p-3 sm:col-span-2 sm:grid-cols-2">
            <legend className="px-1 text-xs font-bold">{l("Кредит и возвраты", "Несие және қайтару")}</legend>
            <Field label={t("customers.creditLimit")}><input type="number" min="0" step="0.01" className={inputCls} value={f.credit_limit} onChange={(e) => set("credit_limit", e.target.value)} /></Field>
            <Field label={l("Отсрочка, дней", "Кейінге қалдыру, күн")}><input type="number" min="0" max="365" className={inputCls} value={f.payment_term_days} onChange={(e) => set("payment_term_days", e.target.value)} /></Field>
            <Field label={l("Кредитная политика", "Несие саясаты")}>
              <select className={inputCls} value={f.credit_policy} onChange={(e) => set("credit_policy", e.target.value as typeof f.credit_policy)}>
                {!c && <option value="">{l("По умолчанию", "Әдепкі")}</option>}
                {Object.entries(CREDIT_POLICIES).map(([k, v]) => <option key={k} value={k}>{l(...v)}</option>)}
              </select>
            </Field>
            <Field label={l("Политика возвратов", "Қайтару саясаты")}>
              <select className={inputCls} value={f.return_credit_policy} onChange={(e) => set("return_credit_policy", e.target.value)}>
                {Object.entries(RETURN_POLICIES).map(([k, v]) => <option key={k} value={k}>{l(...v)}</option>)}
              </select>
            </Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.returns_allowed} onChange={(e) => set("returns_allowed", e.target.checked)} />{l("Возвраты разрешены", "Қайтаруға рұқсат")}</label>
          </fieldset>
        )}
        {c && <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={f.is_active} onChange={(e) => set("is_active", e.target.checked)} />{t("common.active")}</label>}
        <div className="space-y-2 sm:col-span-2"><Feedback error={act.error} /><Btn type="submit" disabled={act.busy || !f.allowed_payment_methods.length}>{t("common.save")}</Btn></div>
      </form>
      {c && isOps(role) && <Locations customerId={c.id} routes={routes.data ?? []} />}
    </Modal>
  );
}

function Locations({ customerId, routes }: { customerId: string; routes: Route[] }) {
  const { l, t } = useLocale();
  const q = useApi<Customer>(`/v1/admin/customers/${customerId}`);
  const act = useAction();
  const [edit, setEdit] = useState<Partial<CustomerLocation> | null>(null);
  const base = `/v1/admin/customers/${customerId}/locations`;
  return (
    <div className="mt-5 space-y-2 border-t border-cream-300 pt-4">
      <div className="flex items-center justify-between"><b>{t("customers.locations")}</b><Btn variant="secondary" onClick={() => setEdit({ label: "", address: "" })}>{t("common.add")}</Btn></div>
      {q.data?.locations.map((x) => (
        <div key={x.id} className={`flex items-center justify-between gap-2 text-sm ${x.is_active ? "" : "opacity-50"}`}>
          <span>{x.is_primary && "★ "}{x.label}: {x.address}</span>
          <button type="button" className="text-xs underline" onClick={() => setEdit(x)}>{t("common.edit")}</button>
        </div>
      ))}
      {edit && (
        <form className="grid gap-2 rounded-xl bg-cream-100 p-3 sm:grid-cols-2" onSubmit={async (e) => {
          e.preventDefault();
          const body = { label: edit.label, address: edit.address, district: edit.district || null, route_id: edit.route_id || null, is_primary: !!edit.is_primary, ...(edit.id ? { is_active: edit.is_active } : {}) };
          if (await act.run(edit.id ? `${base}/${edit.id}` : base, body, { method: edit.id ? "PATCH" : "POST" })) setEdit(null);
        }}>
          <Field label={l("Название", "Атауы")}><input required className={inputCls} value={edit.label ?? ""} onChange={(e) => setEdit({ ...edit, label: e.target.value })} /></Field>
          <Field label={l("Адрес", "Мекенжай")}><input required minLength={3} className={inputCls} value={edit.address ?? ""} onChange={(e) => setEdit({ ...edit, address: e.target.value })} /></Field>
          <Field label={l("Район", "Аудан")}><input className={inputCls} value={edit.district ?? ""} onChange={(e) => setEdit({ ...edit, district: e.target.value })} /></Field>
          <Field label={l("Маршрут", "Бағыт")}>
            <select className={inputCls} value={edit.route_id ?? ""} onChange={(e) => setEdit({ ...edit, route_id: e.target.value })}><option value="">—</option>{routes.map((r) => <option key={r.id} value={r.id}>{r.code} · {r.name}</option>)}</select>
          </Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit.is_primary} onChange={(e) => setEdit({ ...edit, is_primary: e.target.checked })} />{l("Основная", "Негізгі")}</label>
          {edit.id && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} />{t("common.active")}</label>}
          <div className="space-y-2 sm:col-span-2"><Feedback error={act.error} /><Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn></div>
        </form>
      )}
    </div>
  );
}

function ImportModal({ onClose }: { onClose: () => void }) {
  const { l, t } = useLocale();
  const act = useAction();
  const [p, setP] = useState<ImportPreviewResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <Modal title={t("customers.importCsv")} onClose={onClose}>
      <div className="space-y-3">
        <input type="file" accept=".csv,.xlsx" onChange={async (e) => {
          const file = e.target.files?.[0];
          if (!file) return;
          const fd = new FormData();
          fd.append("file", file);
          setErr(null);
          try {
            setP(await apiFetch<ImportPreviewResponse>("/v1/admin/customers/import/preview", { method: "POST", body: fd }));
          } catch (x) { setErr(errorMessage(x)); }
        }} />
        <Feedback error={err ?? act.error} />
        {p && (
          <>
            <p className="text-sm">✓ {p.valid_rows} · ⧉ {p.duplicate_rows} · ✗ {p.error_rows}</p>
            <div className="max-h-72 overflow-y-auto">
              <Table head={["#", t("customers.shopName"), l("Телефон", "Телефон"), l("Статус", "Күйі")]}>
                {p.rows.map((r) => <tr key={r.row_number}><td>{r.row_number}</td><td>{r.shop_name}</td><td>{r.phone}</td><td className="text-xs">{r.status} {r.reason}</td></tr>)}
              </Table>
            </div>
            <Btn disabled={act.busy || !p.valid_rows} onClick={async () => { if (await act.run("/v1/admin/customers/import/commit", { rows: p.rows, skip_duplicates: true })) onClose(); }}>{l("Импортировать", "Импорттау")}</Btn>
          </>
        )}
      </div>
    </Modal>
  );
}
