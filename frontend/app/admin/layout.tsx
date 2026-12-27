"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  ChefHat,
  ClipboardList,
  CreditCard,
  Factory,
  FileText,
  Home,
  LogOut,
  MapPin,
  Package,
  RotateCcw,
  Settings,
  Shield,
  Tag,
  Truck,
  Users,
  Wallet,
} from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { ApiClientError, apiFetch } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { AuthenticatedUser } from "@/types/api";

const NAV_ITEMS = [
  { key: "dashboard", href: "/admin", icon: Home, ready: true },
  { key: "orders", href: "/admin/orders", icon: ClipboardList, ready: false },
  { key: "customers", href: "/admin/customers", icon: Users, ready: false },
  { key: "products", href: "/admin/products", icon: Package, ready: true },
  { key: "pricing", href: "/admin/pricing", icon: Tag, ready: false },
  { key: "production", href: "/admin/production", icon: Factory, ready: false },
  { key: "dispatches", href: "/admin/dispatches", icon: Truck, ready: false },
  { key: "routes", href: "/admin/routes", icon: MapPin, ready: false },
  { key: "drivers", href: "/admin/drivers", icon: Users, ready: false },
  { key: "returns", href: "/admin/returns", icon: RotateCcw, ready: false },
  { key: "payments", href: "/admin/payments", icon: CreditCard, ready: false },
  { key: "debts", href: "/admin/debts", icon: Wallet, ready: false },
  { key: "reports", href: "/admin/reports", icon: BarChart3, ready: false },
  { key: "staff", href: "/admin/staff", icon: Shield, ready: false },
  { key: "settings", href: "/admin/settings", icon: Settings, ready: false },
  { key: "audit", href: "/admin/audit", icon: FileText, ready: false },
] as const;

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { t } = useLocale();

  const { data: user, isLoading, error } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<AuthenticatedUser>("/v1/auth/me"),
    retry: false,
  });

  useEffect(() => {
    if (error instanceof ApiClientError && error.status === 401) {
      router.replace("/login");
    }
  }, [error, router]);

  const handleLogout = async () => {
    await apiFetch("/v1/auth/logout", { method: "POST" });
    router.replace("/login");
  };

  if (isLoading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-cream-100 text-espresso-700">
        {t("common.loading")}
      </div>
    );
  }

  return (
    <div className="flex min-h-screen bg-cream-100 text-espresso-900">
      <aside className="hidden w-64 shrink-0 flex-col border-r border-cream-300 bg-cream-50 lg:flex">
        <div className="flex items-center gap-3 border-b border-cream-300 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-amberbrand-500 text-white">
            <ChefHat className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-extrabold text-espresso-950">
              {user.tenant_name}
            </div>
            <div className="truncate text-xs text-espresso-700">TandyrOpt · {user.role}</div>
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            if (!item.ready) {
              return (
                <div
                  key={item.key}
                  className="flex items-center justify-between rounded-xl px-3 py-2 text-xs font-medium text-espresso-700/50"
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4" />
                    {t(`nav.${item.key}`)}
                  </span>
                </div>
              );
            }
            return (
              <Link
                key={item.key}
                href={item.href}
                className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold transition ${
                  active
                    ? "bg-amberbrand-500 text-white shadow-sm"
                    : "text-espresso-800 hover:bg-cream-200"
                }`}
              >
                <Icon className="h-4 w-4" />
                {t(`nav.${item.key}`)}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-cream-300 p-4">
          <div className="truncate text-xs font-semibold text-espresso-900">{user.full_name}</div>
          <div className="truncate text-xs text-espresso-700">{user.email}</div>
          <button
            type="button"
            onClick={handleLogout}
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-semibold text-espresso-800 transition hover:bg-cream-200"
          >
            <LogOut className="h-3.5 w-3.5" />
            {t("common.logout")}
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-cream-300 bg-cream-50 px-4 py-3 lg:px-8">
          <div className="flex items-center gap-3">
            <Link href="/admin/products" className="text-sm font-bold text-espresso-950 lg:hidden">
              {user.tenant_name}
            </Link>
            <span className="hidden text-xs font-semibold text-espresso-700 lg:inline">
              {user.tenant_slug} · {user.role}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <LocaleSwitcher />
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-8">{children}</main>
      </div>
    </div>
  );
}
