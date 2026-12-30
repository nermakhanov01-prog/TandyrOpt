"use client";

import React, { useState } from "react";
import { Btn, Card, Feedback, Field, Page, QueryState, inputCls, useAction, useApi, useMe } from "@/components/ui";
import { CREDIT_POLICIES } from "@/features/customers/labels";
import { useLocale } from "@/lib/i18n";

interface Settings {
  tenant_name: string; tenant_slug: string; default_currency: string; timezone: string; order_cutoff_time: string;
  cutoff_lead_days: number; default_credit_policy: string; default_delivery_fee: string; free_delivery_threshold: string | null;
  allow_operator_post_cutoff_edit: boolean; auto_confirm_cashier_cash: boolean; default_locale: string;
}

export default function SettingsPage() {
  const { t } = useLocale();
  const q = useApi<Settings>("/v1/admin/settings");
  return (
    <Page title={t("nav.settings")}>
      <QueryState q={q} />
      {q.data && <SettingsForm s={q.data} />}
    </Page>
  );
}

function SettingsForm({ s }: { s: Settings }) {
  const { l, t } = useLocale();
  const owner = useMe().data?.role === "OWNER";
  const act = useAction();
  const [f, setF] = useState({ ...s, free_delivery_threshold: s.free_delivery_threshold ?? "" });
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((p) => ({ ...p, [k]: v }));
  return (
    <Card title={`${s.tenant_name} · ${s.tenant_slug} · ${s.default_currency}`}>
      <form onSubmit={(e) => {
        e.preventDefault();
        void act.run("/v1/admin/settings", {
          timezone: f.timezone, order_cutoff_time: f.order_cutoff_time, cutoff_lead_days: Number(f.cutoff_lead_days),
          default_credit_policy: f.default_credit_policy, default_delivery_fee: f.default_delivery_fee,
          free_delivery_threshold: f.free_delivery_threshold || null, allow_operator_post_cutoff_edit: f.allow_operator_post_cutoff_edit,
          auto_confirm_cashier_cash: f.auto_confirm_cashier_cash, default_locale: f.default_locale,
        }, { method: "PATCH", success: l("Настройки сохранены", "Баптаулар сақталды") });
      }}>
        <fieldset disabled={!owner} className="grid gap-3 sm:grid-cols-2">
          <Field label={l("Часовой пояс", "Уақыт белдеуі")}><input required className={inputCls} value={f.timezone} onChange={(e) => set("timezone", e.target.value)} /></Field>
          <Field label={l("Язык по умолчанию", "Әдепкі тіл")}><select className={inputCls} value={f.default_locale} onChange={(e) => set("default_locale", e.target.value)}><option value="ru">Русский</option><option value="kk">Қазақша</option></select></Field>
          <Field label={l("Время закрытия приёма заказов", "Тапсырыс қабылдаудың жабылу уақыты")}><input required type="time" className={inputCls} value={f.order_cutoff_time.slice(0, 5)} onChange={(e) => set("order_cutoff_time", e.target.value)} /></Field>
          <Field label={l("За сколько дней до доставки", "Жеткізуден неше күн бұрын")}><input required type="number" min="0" max="7" className={inputCls} value={f.cutoff_lead_days} onChange={(e) => set("cutoff_lead_days", Number(e.target.value))} /></Field>
          <Field label={l("Кредитная политика по умолчанию", "Әдепкі несие саясаты")}><select className={inputCls} value={f.default_credit_policy} onChange={(e) => set("default_credit_policy", e.target.value)}>{Object.entries(CREDIT_POLICIES).map(([k, v]) => <option key={k} value={k}>{l(...v)}</option>)}</select></Field>
          <Field label={l("Стоимость доставки, ₸", "Жеткізу құны, ₸")}><input required type="number" min="0" step="0.01" className={inputCls} value={f.default_delivery_fee} onChange={(e) => set("default_delivery_fee", e.target.value)} /></Field>
          <Field label={l("Бесплатная доставка от, ₸", "Тегін жеткізу шегі, ₸")}><input type="number" min="0" step="0.01" className={inputCls} value={f.free_delivery_threshold} onChange={(e) => set("free_delivery_threshold", e.target.value)} /></Field>
          <div className="space-y-2 text-sm sm:col-span-2">
            <label className="flex items-center gap-2"><input type="checkbox" checked={f.allow_operator_post_cutoff_edit} onChange={(e) => set("allow_operator_post_cutoff_edit", e.target.checked)} />{l("Оператор может менять заказы после закрытия приёма", "Оператор қабылдау жабылғаннан кейін тапсырысты өзгерте алады")}</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={f.auto_confirm_cashier_cash} onChange={(e) => set("auto_confirm_cashier_cash", e.target.checked)} />{l("Автоматически подтверждать наличные кассира", "Кассирдің қолма-қол ақшасын автоматты растау")}</label>
          </div>
          {owner && <div className="space-y-2 sm:col-span-2"><Feedback error={act.error} notice={act.notice} /><Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn></div>}
        </fieldset>
      </form>
    </Card>
  );
}
