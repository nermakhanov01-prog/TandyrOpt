"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3, ChefHat, ClipboardList, CreditCard, Factory, FileText, Home, LogOut, MapPin, Menu,
  Package, RotateCcw, Settings, Shield, Tag, Truck, Users, Wallet, X,
} from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { useLogout } from "@/components/layout/StaffShell";
import { Feedback, useMe } from "@/components/ui";
import { ApiClientError, errorMessage } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { NAV_ROLES, homeForRole } from "@/lib/roles";

const NAV_ITEMS = [
  { key: "dashboard", href: "/admin", icon: Home },
  { key: "orders", href: "/admin/orders", icon: ClipboardList },
  { key: "customers", href: "/admin/customers", icon: Users },
  { key: "products", href: "/admin/products", icon: Package },
  { key: "pricing", href: "/admin/pricing", icon: Tag },
  { key: "production", href: "/admin/production", icon: Factory },
  { key: "dispatches", href: "/admin/dispatches", icon: Truck },
  { key: "routes", href: "/admin/routes", icon: MapPin },
  { key: "drivers", href: "/admin/drivers", icon: Users },
  { key: "returns", href: "/admin/returns", icon: RotateCcw },
  { key: "payments", href: "/admin/payments", icon: CreditCard },
  { key: "debts", href: "/admin/debts", icon: Wallet },
  { key: "reports", href: "/admin/reports", icon: BarChart3 },
  { key: "staff", href: "/admin/staff", icon: Shield },
  { key: "settings", href: "/admin/settings", icon: Settings },
  { key: "audit", href: "/admin/audit", icon: FileText },
] as const;

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { t, l } = useLocale();
  const { data: user, error } = useMe();
  const logout = useLogout();
  const [open, setOpen] = useState(false);
  const unauthorized = error instanceof ApiClientError && error.status === 401;
  const workspace = user ? homeForRole(user.role) : "/admin";

  useEffect(() => {
    if (unauthorized) router.replace("/login");
    else if (workspace !== "/admin") router.replace(workspace);
  }, [unauthorized, workspace, router]);

  useEffect(() => setOpen(false), [pathname]);

  if (error && !unauthorized) return <div className="p-6"><Feedback error={errorMessage(error)} /></div>;
  if (!user || workspace !== "/admin") {
    return <div className="flex min-h-screen items-center justify-center bg-cream-100 text-espresso-700">{t("common.loading")}</div>;
  }

  const items = NAV_ITEMS.filter((i) => NAV_ROLES[i.key]?.includes(user.role));
  const current = NAV_ITEMS.find((i) => i.href === pathname);
  const permitted = !current || NAV_ROLES[current.key]?.includes(user.role);

  return (
    <div className="flex min-h-screen bg-cream-100 text-espresso-900">
      {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}
      <aside
        className={`${open ? "fixed inset-y-0 left-0 z-40 flex" : "hidden"} w-64 shrink-0 flex-col border-r border-cream-300 bg-cream-50 lg:sticky lg:top-0 lg:flex lg:h-screen`}
      >
        <div className="flex items-center gap-3 border-b border-cream-300 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-amberbrand-500 text-white">
            <ChefHat className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-extrabold text-espresso-950">{user.tenant_name}</div>
            <div className="truncate text-xs text-espresso-700">TandyrOpt · {user.role}</div>
          </div>
          <button type="button" className="lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}>
            <X className="h-5 w-5" />
          </button>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto p-3">
          {items.map(({ key, href, icon: Icon }) => (
            <Link
              key={key}
              href={href}
              className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold transition ${
                pathname === href ? "bg-amberbrand-500 text-white shadow-sm" : "text-espresso-800 hover:bg-cream-200"
              }`}
            >
              <Icon className="h-4 w-4" />
              {t(`nav.${key}`)}
            </Link>
          ))}
        </nav>
        <div className="border-t border-cream-300 p-4">
          <div className="truncate text-xs font-semibold text-espresso-900">{user.full_name}</div>
          <div className="truncate text-xs text-espresso-700">{user.email}</div>
          <button
            type="button"
            onClick={logout}
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs font-semibold text-espresso-800 transition hover:bg-cream-200"
          >
            <LogOut className="h-3.5 w-3.5" />
            {t("common.logout")}
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-2 border-b border-cream-300 bg-cream-50 px-4 py-3 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button type="button" aria-label={l("Меню", "Мәзір")} onClick={() => setOpen(true)} className="rounded-lg border border-cream-300 p-1.5 lg:hidden">
              <Menu className="h-5 w-5" />
            </button>
            <span className="truncate text-sm font-bold text-espresso-950 lg:hidden">{user.tenant_name}</span>
            <span className="hidden text-xs font-semibold text-espresso-700 lg:inline">{user.tenant_slug} · {user.role}</span>
          </div>
          <LocaleSwitcher />
        </header>
        <main className="flex-1 p-4 lg:p-8">
          {permitted ? children : <Feedback error={l("Недостаточно прав для этого раздела", "Бұл бөлімге рұқсат жоқ")} />}
        </main>
      </div>
    </div>
  );
}
