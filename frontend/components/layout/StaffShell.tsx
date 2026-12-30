"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { Feedback, useMe } from "@/components/ui";
import { ApiClientError, apiFetch, errorMessage } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { homeForRole } from "@/lib/roles";
import type { StaffRole } from "@/types/api";

export function useLogout() {
  const router = useRouter();
  const qc = useQueryClient();
  return async () => {
    try {
      await apiFetch("/v1/auth/logout", { method: "POST" });
    } catch {
      /* session already gone */
    }
    qc.clear();
    router.replace("/login");
  };
}

/** Guarded mobile-first shell for driver and baker workspaces. */
export function StaffShell({ roles, title, children }: { roles: StaffRole[]; title: string; children: React.ReactNode }) {
  const router = useRouter();
  const { t } = useLocale();
  const me = useMe();
  const logout = useLogout();
  const user = me.data;
  const allowed = !!user && roles.includes(user.role);

  useEffect(() => {
    if (me.error instanceof ApiClientError && me.error.status === 401) router.replace("/login");
    else if (user && !allowed) router.replace(homeForRole(user.role));
  }, [me.error, user, allowed, router]);

  if (me.error && !(me.error instanceof ApiClientError && me.error.status === 401)) {
    return <div className="p-6"><Feedback error={errorMessage(me.error)} /></div>;
  }
  if (!user || !allowed) {
    return <div className="flex min-h-screen items-center justify-center bg-cream-100">{t("common.loading")}</div>;
  }
  return (
    <div className="min-h-screen bg-cream-100 text-espresso-900">
      <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-2 border-b border-cream-300 bg-cream-50 px-4 py-3">
        <div className="min-w-0">
          <div className="truncate font-extrabold">{title}</div>
          <div className="truncate text-xs text-espresso-700">{user.tenant_name} · {user.full_name}</div>
        </div>
        <div className="flex items-center gap-2">
          <LocaleSwitcher />
          <button type="button" onClick={logout} aria-label={t("common.logout")} className="rounded-xl border border-cream-300 bg-white p-2">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-5xl p-4">{children}</main>
    </div>
  );
}
