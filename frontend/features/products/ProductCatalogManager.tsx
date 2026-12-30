"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Edit2, Plus, Search, X } from "lucide-react";
import { Feedback } from "@/components/ui";
import { apiFetch, errorMessage, formatMoneyKzt } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { AuthenticatedUser, Product, ProductCategory, ProductUnit } from "@/types/api";

interface ProductFormState {
  category_id: string;
  sku: string;
  name_ru: string;
  name_kk: string;
  unit: ProductUnit;
  qty_precision: number;
  base_price: string;
  cost_price: string;
  min_order_qty: string;
  qty_step: string;
  sort_order: number;
}

const emptyForm = (defaultCategoryId: string): ProductFormState => ({
  category_id: defaultCategoryId,
  sku: "",
  name_ru: "",
  name_kk: "",
  unit: "PIECE",
  qty_precision: 0,
  base_price: "0",
  cost_price: "",
  min_order_qty: "1",
  qty_step: "1",
  sort_order: 0,
});

export function ProductCatalogManager() {
  const { locale, t } = useLocale();
  const queryClient = useQueryClient();

  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [includeArchived, setIncludeArchived] = useState<boolean>(false);
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [form, setForm] = useState<ProductFormState>(emptyForm(""));
  const [formError, setFormError] = useState<string | null>(null);

  const { data: me } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<AuthenticatedUser>("/v1/auth/me"),
  });
  const canWrite = me?.role === "OWNER" || me?.role === "ADMIN";

  const { data: categories = [] } = useQuery({
    queryKey: ["categories"],
    queryFn: () => apiFetch<ProductCategory[]>("/v1/admin/product-categories"),
  });

  const { data: products = [], isLoading, error: loadError } = useQuery({
    queryKey: ["products", selectedCategoryId, search, includeArchived],
    queryFn: () => {
      const params = new URLSearchParams();
      if (selectedCategoryId) params.set("category_id", selectedCategoryId);
      if (search.trim()) params.set("search", search.trim());
      if (includeArchived) params.set("include_archived", "true");
      const qs = params.toString();
      return apiFetch<Product[]>(`/v1/admin/products${qs ? `?${qs}` : ""}`);
    },
  });

  const categoryMap = useMemo(() => {
    const map = new Map<string, ProductCategory>();
    for (const c of categories) map.set(c.id, c);
    return map;
  }, [categories]);

  const saveMutation = useMutation({
    mutationFn: async (state: ProductFormState) => {
      const body = {
        category_id: state.category_id,
        sku: state.sku.trim(),
        name_ru: state.name_ru.trim(),
        name_kk: state.name_kk.trim(),
        unit: state.unit,
        qty_precision: state.unit === "KG" ? Number(state.qty_precision) : 0,
        base_price: state.base_price,
        cost_price: state.cost_price.trim() ? state.cost_price.trim() : null,
        min_order_qty: state.min_order_qty,
        qty_step: state.qty_step,
        sort_order: Number(state.sort_order) || 0,
      };
      if (editingProduct) {
        return apiFetch<Product>(`/v1/admin/products/${editingProduct.id}`, {
          method: "PATCH",
          locale,
          body: JSON.stringify(body),
        });
      }
      return apiFetch<Product>("/v1/admin/products", {
        method: "POST",
        locale,
        body: JSON.stringify(body),
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["api"] });
      setModalOpen(false);
      setEditingProduct(null);
      setFormError(null);
    },
    onError: (err) => {
      setFormError(errorMessage(err));
    },
  });

  const archiveMutation = useMutation({
    mutationFn: (productId: string) =>
      apiFetch<Product>(`/v1/admin/products/${productId}/archive`, {
        method: "POST",
        locale,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["api"] });
    },
  });

  const openCreateModal = () => {
    setEditingProduct(null);
    setForm(emptyForm(categories[0]?.id ?? ""));
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (product: Product) => {
    setEditingProduct(product);
    setForm({
      category_id: product.category_id,
      sku: product.sku,
      name_ru: product.name_ru,
      name_kk: product.name_kk,
      unit: product.unit,
      qty_precision: product.qty_precision,
      base_price: product.base_price,
      cost_price: product.cost_price ?? "",
      min_order_qty: product.min_order_qty,
      qty_step: product.qty_step,
      sort_order: product.sort_order,
    });
    setFormError(null);
    setModalOpen(true);
  };

  const pageError = loadError ?? archiveMutation.error;
  return (
    <div className="space-y-6">
      {pageError && <Feedback error={errorMessage(pageError)} />}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-extrabold text-espresso-950">{t("products.title")}</h1>
          <p className="mt-1 text-sm text-espresso-700">{t("products.subtitle")}</p>
        </div>
        {canWrite && (
          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-amberbrand-500 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-amberbrand-600"
          >
            <Plus className="h-4 w-4" />
            {t("products.addProduct")}
          </button>
        )}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-4">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-espresso-700/60" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("common.search")}
            className="w-full rounded-xl border border-cream-300 bg-white py-2 pl-9 pr-3 text-sm text-espresso-950 outline-none focus:border-amberbrand-500"
          />
        </div>

        <select
          value={selectedCategoryId}
          onChange={(e) => setSelectedCategoryId(e.target.value)}
          className="rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm text-espresso-950 outline-none focus:border-amberbrand-500"
        >
          <option value="">{t("common.all")}</option>
          {categories.map((cat) => (
            <option key={cat.id} value={cat.id}>
              {locale === "kk" ? cat.name_kk : cat.name_ru}
            </option>
          ))}
        </select>

        <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-espresso-800">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => setIncludeArchived(e.target.checked)}
            className="h-4 w-4 rounded border-cream-300 accent-amberbrand-600"
          />
          {t("products.showArchived")}
        </label>
      </div>

      {/* Table */}
      <div className="overflow-x-auto rounded-2xl border border-cream-300 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-cream-200 text-left text-sm">
          <thead className="bg-cream-50 text-xs font-bold uppercase tracking-wide text-espresso-700">
            <tr>
              <th className="px-4 py-3">{t("products.sku")}</th>
              <th className="px-4 py-3">{locale === "kk" ? t("products.nameKk") : t("products.nameRu")}</th>
              <th className="px-4 py-3">{t("products.category")}</th>
              <th className="px-4 py-3">{t("products.unit")}</th>
              <th className="px-4 py-3 text-right">{t("products.basePrice")}</th>
              <th className="px-4 py-3 text-right">{t("products.minQty")} / {t("products.stepQty")}</th>
              <th className="px-4 py-3 text-right"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-cream-200">
            {isLoading ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-espresso-700">
                  {t("common.loading")}
                </td>
              </tr>
            ) : products.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-espresso-700">
                  {t("products.empty")}
                </td>
              </tr>
            ) : (
              products.map((product) => {
                const cat = categoryMap.get(product.category_id);
                return (
                  <tr key={product.id} className="hover:bg-cream-50/70">
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs font-semibold text-espresso-800">
                      {product.sku}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-espresso-950">
                        {locale === "kk" ? product.name_kk : product.name_ru}
                      </div>
                      <div className="text-xs text-espresso-700">
                        {locale === "kk" ? product.name_ru : product.name_kk}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-espresso-800">
                      {cat ? (locale === "kk" ? cat.name_kk : cat.name_ru) : "—"}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <span className="rounded-lg bg-cream-200 px-2 py-0.5 text-xs font-semibold text-espresso-900">
                        {t(`units.${product.unit}`)}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-bold tabular-nums text-espresso-950">
                      {formatMoneyKzt(product.base_price)} {t("common.currency")}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right tabular-nums text-espresso-700">
                      {product.min_order_qty} / +{product.qty_step}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      {canWrite && (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openEditModal(product)}
                            className="rounded-lg border border-cream-300 p-1.5 text-espresso-800 hover:bg-cream-200"
                            title={t("common.edit")}
                          >
                            <Edit2 className="h-3.5 w-3.5" />
                          </button>
                          {product.is_active && (
                            <button
                              type="button"
                              onClick={() => archiveMutation.mutate(product.id)}
                              className="rounded-lg border border-cream-300 p-1.5 text-espresso-700 hover:bg-red-50 hover:text-red-700"
                              title={t("common.archive")}
                            >
                              <Archive className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Create/Edit Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-espresso-950/40 p-4">
          <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-3xl border border-cream-300 bg-cream-50 p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-espresso-950">
                {editingProduct ? t("products.editProduct") : t("products.addProduct")}
              </h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-espresso-700 hover:bg-cream-200"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                saveMutation.mutate(form);
              }}
              className="mt-4 space-y-3.5"
            >
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.sku")}</label>
                  <input
                    required
                    value={form.sku}
                    onChange={(e) => setForm({ ...form, sku: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.category")}</label>
                  <select
                    required
                    value={form.category_id}
                    onChange={(e) => setForm({ ...form, category_id: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  >
                    {categories.map((c) => (
                      <option key={c.id} value={c.id}>
                        {locale === "kk" ? c.name_kk : c.name_ru}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold text-espresso-800">{t("products.nameRu")}</label>
                <input
                  required
                  value={form.name_ru}
                  onChange={(e) => setForm({ ...form, name_ru: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-espresso-800">{t("products.nameKk")}</label>
                <input
                  required
                  value={form.name_kk}
                  onChange={(e) => setForm({ ...form, name_kk: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                />
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.unit")}</label>
                  <select
                    value={form.unit}
                    onChange={(e) => {
                      const nextUnit = e.target.value as ProductUnit;
                      setForm({
                        ...form,
                        unit: nextUnit,
                        qty_precision: nextUnit === "KG" ? 2 : 0,
                      });
                    }}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="PIECE">{t("units.PIECE")}</option>
                    <option value="PACK">{t("units.PACK")}</option>
                    <option value="KG">{t("units.KG")}</option>
                  </select>
                </div>
                {form.unit === "KG" && (
                  <div>
                    <label className="text-xs font-semibold text-espresso-800">{t("products.precision")}</label>
                    <input
                      type="number"
                      min={0}
                      max={3}
                      value={form.qty_precision}
                      onChange={(e) => setForm({ ...form, qty_precision: Number(e.target.value) })}
                      className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                    />
                  </div>
                )}
              </div>
              <p className="text-xs text-espresso-700">
                {form.unit === "KG" ? t("products.kgHint") : t("products.pieceHint")}
              </p>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.basePrice")}</label>
                  <input
                    required
                    value={form.base_price}
                    onChange={(e) => setForm({ ...form, base_price: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.costPrice")}</label>
                  <input
                    value={form.cost_price}
                    onChange={(e) => setForm({ ...form, cost_price: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.minQty")}</label>
                  <input
                    required
                    value={form.min_order_qty}
                    onChange={(e) => setForm({ ...form, min_order_qty: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-espresso-800">{t("products.stepQty")}</label>
                  <input
                    required
                    value={form.qty_step}
                    onChange={(e) => setForm({ ...form, qty_step: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </div>

              {formError && (
                <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                  {formError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-xl border border-cream-300 bg-white px-4 py-2 text-sm font-semibold text-espresso-800"
                >
                  {t("common.cancel")}
                </button>
                <button
                  type="submit"
                  disabled={saveMutation.isPending}
                  className="rounded-xl bg-amberbrand-500 px-5 py-2 text-sm font-bold text-white hover:bg-amberbrand-600 disabled:opacity-60"
                >
                  {t("common.save")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
