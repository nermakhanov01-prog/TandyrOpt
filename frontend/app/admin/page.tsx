"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Package } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { Product, ProductCategory } from "@/types/api";

export default function AdminDashboardPage() {
  const { t } = useLocale();
  const { data: products = [] } = useQuery({
    queryKey: ["products", "active"],
    queryFn: () => apiFetch<Product[]>("/v1/admin/products"),
  });
  const { data: categories = [] } = useQuery({
    queryKey: ["categories"],
    queryFn: () => apiFetch<ProductCategory[]>("/v1/admin/product-categories"),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold text-espresso-950">{t("nav.dashboard")}</h1>
        <p className="mt-1 text-sm text-espresso-700">
          Stage 1 активен: аутентификация, RBAC, мультитенантность и каталог продукции.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <div className="rounded-2xl border border-cream-300 bg-cream-50 p-6">
          <div className="text-xs font-semibold uppercase tracking-wide text-espresso-700">
            {t("products.title")}
          </div>
          <div className="mt-2 text-4xl font-black text-espresso-950">{products.length}</div>
          <Link
            href="/admin/products"
            className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-amberbrand-600 hover:text-amberbrand-700"
          >
            <Package className="h-4 w-4" />
            Открыть каталог <ArrowRight className="h-4 w-4" />
          </Link>
        </div>

        <div className="rounded-2xl border border-cream-300 bg-cream-50 p-6">
          <div className="text-xs font-semibold uppercase tracking-wide text-espresso-700">
            {t("products.category")}
          </div>
          <div className="mt-2 text-4xl font-black text-espresso-950">{categories.length}</div>
        </div>
      </div>
    </div>
  );
}
