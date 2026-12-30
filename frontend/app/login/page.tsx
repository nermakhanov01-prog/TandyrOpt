"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { homeForRole } from "@/lib/roles";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { ChefHat, Lock } from "lucide-react";
import { z } from "zod";
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher";
import { ApiClientError, apiFetch } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import type { AuthenticatedUser } from "@/types/api";

const loginSchema = z.object({
  email: z.string().email(),
  password: z.string().min(6),
  tenant_slug: z.string().optional(),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { locale, t } = useLocale();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      email: "",
      password: "",
      tenant_slug: "",
    },
  });

  const onSubmit = async (values: LoginFormValues) => {
    setServerError(null);
    try {
      const user = await apiFetch<AuthenticatedUser>("/v1/auth/login", {
        method: "POST",
        locale,
        body: JSON.stringify({
          email: values.email,
          password: values.password,
          tenant_slug: values.tenant_slug?.trim() || undefined,
        }),
      });
      qc.clear();
      qc.setQueryData(["auth", "me"], user);
      router.replace(homeForRole(user.role));
    } catch (err) {
      if (err instanceof ApiClientError) {
        setServerError(err.message);
      } else {
        setServerError(t("auth.invalid"));
      }
    }
  };

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-cream-100 px-4 py-8">
      <div className="mb-6 flex w-full max-w-md items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-amberbrand-500 text-white">
            <ChefHat className="h-5 w-5" />
          </div>
          <span className="text-lg font-bold text-espresso-950">TandyrOpt</span>
        </div>
        <LocaleSwitcher />
      </div>

      <div className="w-full max-w-md rounded-3xl border border-cream-300 bg-cream-50 p-7 shadow-sm">
        <div className="flex items-center gap-2 text-amberbrand-600">
          <Lock className="h-4 w-4" />
          <span className="text-xs font-semibold uppercase tracking-wide">Staff RBAC</span>
        </div>
        <h1 className="mt-2 text-2xl font-extrabold text-espresso-950">{t("auth.title")}</h1>
        <p className="mt-1 text-sm text-espresso-700">{t("auth.subtitle")}</p>

        <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-espresso-900" htmlFor="email">
              {t("auth.email")}
            </label>
            <input
              id="email"
              type="email"
              autoComplete="email"
              {...register("email")}
              className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3.5 py-2.5 text-sm text-espresso-950 outline-none focus:border-amberbrand-500 focus:ring-2 focus:ring-amberbrand-500/20"
              placeholder="owner@han-nan.kz"
            />
            {errors.email && (
              <p className="mt-1 text-xs text-red-700">{errors.email.message}</p>
            )}
          </div>

          <div>
            <label className="block text-sm font-medium text-espresso-900" htmlFor="password">
              {t("auth.password")}
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              {...register("password")}
              className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3.5 py-2.5 text-sm text-espresso-950 outline-none focus:border-amberbrand-500 focus:ring-2 focus:ring-amberbrand-500/20"
            />
            {errors.password && (
              <p className="mt-1 text-xs text-red-700">{errors.password.message}</p>
            )}
          </div>

          <div>
            <label className="block text-sm font-medium text-espresso-900" htmlFor="tenant_slug">
              {t("auth.tenantSlug")}
            </label>
            <input
              id="tenant_slug"
              type="text"
              {...register("tenant_slug")}
              className="mt-1 w-full rounded-xl border border-cream-300 bg-white px-3.5 py-2.5 text-sm text-espresso-950 outline-none focus:border-amberbrand-500 focus:ring-2 focus:ring-amberbrand-500/20"
              placeholder="han-nan"
            />
          </div>

          {serverError && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800">
              {serverError}
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-xl bg-amberbrand-500 px-4 py-3 text-sm font-bold text-white shadow-sm transition hover:bg-amberbrand-600 disabled:opacity-60"
          >
            {isSubmitting ? t("common.loading") : t("auth.submit")}
          </button>
        </form>
      </div>
    </main>
  );
}
