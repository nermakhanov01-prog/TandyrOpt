"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Copy,
  Link2,
  MapPin,
  Plus,
  Search,
  ShieldOff,
  Upload,
  X,
} from "lucide-react";
import { ApiClientError, apiFetch, formatMoneyKzt } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type {
  Customer,
  ImportPreviewResponse,
  IssueAccessLinkResponse,
  PaymentType,
} from "@/types/api";

export function CustomerManager() {
  const { locale, t } = useLocale();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [issuedLink, setIssuedLink] = useState<{
    shopName: string;
    data: IssueAccessLinkResponse;
  } | null>(null);
  const [copied, setCopied] = useState(false);

  const [form, setForm] = useState({
    shop_name: "",
    contact_person: "",
    phone: "",
    address: "",
    district: "",
    payment_type: "MIXED" as PaymentType,
    payment_term_days: 7,
    credit_limit: "100000.00",
    step_up_pin: "",
  });
  const [formError, setFormError] = useState<string | null>(null);
  const [importPreview, setImportPreview] = useState<ImportPreviewResponse | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  const { data: customers = [], isLoading } = useQuery({
    queryKey: ["customers", search],
    queryFn: () => {
      const params = new URLSearchParams();
      if (search.trim()) params.set("search", search.trim());
      const qs = params.toString();
      return apiFetch<Customer[]>(`/v1/admin/customers${qs ? `?${qs}` : ""}`);
    },
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch<Customer>("/v1/admin/customers", {
        method: "POST",
        locale,
        body: JSON.stringify({
          shop_name: form.shop_name,
          contact_person: form.contact_person,
          phone: form.phone,
          payment_type: form.payment_type,
          payment_term_days: Number(form.payment_term_days) || 0,
          step_up_pin: form.step_up_pin.trim() || null,
          credit_settings: {
            credit_limit: form.credit_limit || "0.00",
            payment_term_days: Number(form.payment_term_days) || 0,
            credit_policy: "WARN_ONLY",
          },
          locations: [
            {
              label: "Основная точка",
              address: form.address,
              district: form.district || null,
              is_primary: true,
            },
          ],
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      setCreateOpen(false);
      setFormError(null);
    },
    onError: (err) => {
      setFormError(err instanceof ApiClientError ? err.message : "Failed to save customer");
    },
  });

  const issueLinkMutation = useMutation({
    mutationFn: async (customer: Customer) => {
      const data = await apiFetch<IssueAccessLinkResponse>(
        `/v1/admin/customers/${customer.id}/access-link`,
        {
          method: "POST",
          locale,
          body: JSON.stringify({ expires_in_days: 90 }),
        }
      );
      return { shopName: customer.shop_name, data };
    },
    onSuccess: (res) => {
      setIssuedLink(res);
      setCopied(false);
      queryClient.invalidateQueries({ queryKey: ["customers"] });
    },
  });

  const revokeLinkMutation = useMutation({
    mutationFn: (customerId: string) =>
      apiFetch(`/v1/admin/customers/${customerId}/access-link/revoke?reason=manual_admin_revoke`, {
        method: "POST",
        locale,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
    },
  });

  const commitImportMutation = useMutation({
    mutationFn: (preview: ImportPreviewResponse) =>
      apiFetch("/v1/admin/customers/import/commit", {
        method: "POST",
        locale,
        body: JSON.stringify({ rows: preview.rows, skip_duplicates: true }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      setImportPreview(null);
      setImportOpen(false);
    },
    onError: (err) => {
      setImportError(err instanceof ApiClientError ? err.message : "Import commit failed");
    },
  });

  const handleFileChange = async (file: File | undefined) => {
    if (!file) return;
    setImportError(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await apiFetch<ImportPreviewResponse>("/v1/admin/customers/import/preview", {
        method: "POST",
        locale,
        body: fd,
      });
      setImportPreview(res);
    } catch (err) {
      setImportError(err instanceof ApiClientError ? err.message : "Failed to parse file");
    }
  };

  const handleCopy = async (url: string) => {
    await navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-extrabold text-espresso-950">{t("customers.title")}</h1>
          <p className="mt-1 text-sm text-espresso-700">{t("customers.subtitle")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => {
              setImportPreview(null);
              setImportError(null);
              setImportOpen(true);
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-cream-300 bg-white px-4 py-2.5 text-sm font-semibold text-espresso-900 hover:bg-cream-200"
          >
            <Upload className="h-4 w-4" />
            {t("customers.importCsv")}
          </button>
          <button
            type="button"
            onClick={() => {
              setFormError(null);
              setCreateOpen(true);
            }}
            className="inline-flex items-center gap-2 rounded-xl bg-amberbrand-500 px-4 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-amberbrand-600"
          >
            <Plus className="h-4 w-4" />
            {t("customers.addCustomer")}
          </button>
        </div>
      </div>

      {/* Search */}
      <div className="rounded-2xl border border-cream-300 bg-cream-50 p-4">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-espresso-700/60" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("common.search")}
            className="w-full rounded-xl border border-cream-300 bg-white py-2 pl-9 pr-3 text-sm text-espresso-950 outline-none focus:border-amberbrand-500"
          />
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-cream-200 text-left text-sm">
          <thead className="bg-cream-50 text-xs font-bold uppercase tracking-wide text-espresso-700">
            <tr>
              <th className="px-4 py-3">{t("customers.shopName")}</th>
              <th className="px-4 py-3">{t("customers.contactPerson")}</th>
              <th className="px-4 py-3">{t("customers.locations")}</th>
              <th className="px-4 py-3 text-right">{t("customers.creditLimit")}</th>
              <th className="px-4 py-3">{t("customers.personalLink")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-cream-200">
            {isLoading ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-espresso-700">
                  {t("common.loading")}
                </td>
              </tr>
            ) : customers.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-espresso-700">
                  {t("customers.empty")}
                </td>
              </tr>
            ) : (
              customers.map((cust) => (
                <tr key={cust.id} className="hover:bg-cream-50/70">
                  <td className="px-4 py-3">
                    <div className="font-bold text-espresso-950">{cust.shop_name}</div>
                    <div className="text-xs text-espresso-700">
                      {cust.payment_type} · {cust.payment_term_days} дн.
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-espresso-900">{cust.contact_person}</div>
                    <div className="text-xs text-espresso-700">{cust.phone}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="space-y-1">
                      {cust.locations.map((loc) => (
                        <div key={loc.id} className="flex items-center gap-1 text-xs text-espresso-800">
                          <MapPin className="h-3.5 w-3.5 shrink-0 text-amberbrand-600" />
                          <span className="font-semibold">{loc.label}:</span>
                          <span className="truncate max-w-[220px]">{loc.address}</span>
                        </div>
                      ))}
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right font-bold tabular-nums text-espresso-950">
                    {formatMoneyKzt(cust.credit_settings?.credit_limit ?? "0.00")} ₸
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {cust.active_token && (
                        <span className="rounded-lg bg-emerald-50 px-2 py-1 font-mono text-xs font-semibold text-emerald-800">
                          {cust.active_token.token_prefix}…
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => issueLinkMutation.mutate(cust)}
                        className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-cream-50 px-2.5 py-1 text-xs font-semibold text-espresso-900 hover:bg-cream-200"
                      >
                        <Link2 className="h-3.5 w-3.5 text-amberbrand-600" />
                        {t("customers.issueLink")}
                      </button>
                      {cust.active_token && (
                        <button
                          type="button"
                          onClick={() => revokeLinkMutation.mutate(cust.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-2 py-1 text-xs font-semibold text-red-700 hover:bg-red-100"
                          title={t("customers.revokeLink")}
                        >
                          <ShieldOff className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Issued Personal Link One-Time Modal */}
      {issuedLink && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-espresso-950/40 p-4">
          <div className="w-full max-w-lg rounded-3xl border border-cream-300 bg-cream-50 p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-espresso-950">
                {t("customers.personalLink")} · {issuedLink.shopName}
              </h2>
              <button
                type="button"
                onClick={() => setIssuedLink(null)}
                className="rounded-lg p-1 text-espresso-700 hover:bg-cream-200"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="mt-2 text-xs text-amberbrand-700">{t("customers.linkOnceHint")}</p>
            <div className="mt-4 break-all rounded-xl border border-cream-300 bg-white p-3 font-mono text-xs text-espresso-950">
              {issuedLink.data.personal_url}
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => handleCopy(issuedLink.data.personal_url)}
                className="inline-flex items-center gap-2 rounded-xl bg-amberbrand-500 px-4 py-2 text-sm font-bold text-white hover:bg-amberbrand-600"
              >
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                {copied ? t("customers.copied") : t("customers.copyLink")}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create Customer Modal */}
      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-espresso-950/40 p-4">
          <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-3xl border border-cream-300 bg-cream-50 p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-espresso-950">{t("customers.addCustomer")}</h2>
              <button type="button" onClick={() => setCreateOpen(false)} className="rounded-lg p-1">
                <X className="h-5 w-5" />
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createMutation.mutate();
              }}
              className="mt-4 space-y-3"
            >
              <div>
                <label className="text-xs font-semibold">{t("customers.shopName")}</label>
                <input
                  required
                  value={form.shop_name}
                  onChange={(e) => setForm({ ...form, shop_name: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold">{t("customers.contactPerson")}</label>
                  <input
                    required
                    value={form.contact_person}
                    onChange={(e) => setForm({ ...form, contact_person: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold">{t("customers.phone")}</label>
                  <input
                    required
                    placeholder="+7701..."
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-semibold">{t("customers.address")}</label>
                <input
                  required
                  value={form.address}
                  onChange={(e) => setForm({ ...form, address: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="text-xs font-semibold">{t("customers.district")}</label>
                  <input
                    value={form.district}
                    onChange={(e) => setForm({ ...form, district: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold">{t("customers.termDays")}</label>
                  <input
                    type="number"
                    min={0}
                    max={365}
                    value={form.payment_term_days}
                    onChange={(e) => setForm({ ...form, payment_term_days: Number(e.target.value) })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold">{t("customers.creditLimit")}</label>
                  <input
                    value={form.credit_limit}
                    onChange={(e) => setForm({ ...form, credit_limit: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-semibold">PIN для просмотра баланса (4–6 цифр, опц.)</label>
                <input
                  value={form.step_up_pin}
                  onChange={(e) => setForm({ ...form, step_up_pin: e.target.value })}
                  placeholder="1234"
                  className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              {formError && (
                <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                  {formError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="rounded-xl border border-cream-300 bg-white px-4 py-2 text-sm font-semibold"
                >
                  {t("common.cancel")}
                </button>
                <button
                  type="submit"
                  disabled={createMutation.isPending}
                  className="rounded-xl bg-amberbrand-500 px-5 py-2 text-sm font-bold text-white"
                >
                  {t("common.save")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* CSV / XLSX Import Modal */}
      {importOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-espresso-950/40 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-3xl border border-cream-300 bg-cream-50 p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-espresso-950">{t("customers.importCsv")}</h2>
              <button type="button" onClick={() => setImportOpen(false)} className="rounded-lg p-1">
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="mt-1 text-xs text-espresso-700">
              Обязательные колонки: shop_name, contact_person, phone, address (поддерживаются RU/KK заголовки).
            </p>
            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={(e) => handleFileChange(e.target.files?.[0])}
              className="mt-4 block w-full rounded-xl border border-cream-300 bg-white p-2.5 text-sm"
            />
            {importError && (
              <div className="mt-3 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {importError}
              </div>
            )}
            {importPreview && (
              <div className="mt-4 space-y-3">
                <div className="flex flex-wrap gap-2 text-xs font-bold">
                  <span className="rounded-lg bg-emerald-100 px-2.5 py-1 text-emerald-900">
                    Валидных: {importPreview.valid_rows}
                  </span>
                  <span className="rounded-lg bg-amber-100 px-2.5 py-1 text-amber-900">
                    Дубликатов: {importPreview.duplicate_rows}
                  </span>
                  <span className="rounded-lg bg-red-100 px-2.5 py-1 text-red-900">
                    Ошибок: {importPreview.error_rows}
                  </span>
                </div>
                <div className="max-h-60 overflow-y-auto rounded-xl border border-cream-300 bg-white">
                  <table className="min-w-full divide-y divide-cream-200 text-xs">
                    <thead className="bg-cream-50 font-bold">
                      <tr>
                        <th className="px-3 py-2">#</th>
                        <th className="px-3 py-2">Статус</th>
                        <th className="px-3 py-2">Магазин</th>
                        <th className="px-3 py-2">Телефон</th>
                        <th className="px-3 py-2">Причина</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-cream-100">
                      {importPreview.rows.map((r) => (
                        <tr key={r.row_number}>
                          <td className="px-3 py-1.5">{r.row_number}</td>
                          <td className="px-3 py-1.5 font-semibold">{r.status}</td>
                          <td className="px-3 py-1.5">{r.shop_name}</td>
                          <td className="px-3 py-1.5">{r.phone}</td>
                          <td className="px-3 py-1.5 text-espresso-700">{r.reason ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    disabled={importPreview.valid_rows === 0 || commitImportMutation.isPending}
                    onClick={() => commitImportMutation.mutate(importPreview)}
                    className="rounded-xl bg-amberbrand-500 px-5 py-2 text-sm font-bold text-white disabled:opacity-50"
                  >
                    {t("customers.commitImport")} ({importPreview.valid_rows})
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
