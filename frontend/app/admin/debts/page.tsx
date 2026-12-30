"use client";

import React, { useState } from "react";
import { Btn, Card, Feedback, Field, Modal, Money, Page, QueryState, Table, inputAuto, inputCls, useAction, useApi, useMe } from "@/components/ui";
import { useLocale } from "@/lib/i18n";
import { canApproveCredit, isFinance } from "@/lib/roles";

interface Row {
  customer_id: string; shop_name: string; contact_person: string; phone: string; balance: string; advance_balance: string;
  not_due: string; overdue_1_7: string; overdue_8_14: string; overdue_15_30: string; overdue_31_plus: string;
  total_overdue: string; max_days_overdue: number; whatsapp_reminder_url: string; credit_limit: string;
  available_credit: string; credit_policy: string; override_until: string | null; next_due_date: string | null; next_due_amount: string;
}
interface Notif { id: string; title: string; body: string; whatsapp_url: string | null; status: string; created_at: string }

export default function DebtsPage() {
  const { l, t } = useLocale();
  const role = useMe().data?.role;
  const [asOf, setAsOf] = useState("");
  const [overdue, setOverdue] = useState(false);
  const [ov, setOv] = useState<Row | null>(null);
  const qs = new URLSearchParams({ overdue_only: String(overdue), ...(asOf ? { as_of_date: asOf } : {}) });
  const q = useApi<Row[]>(`/v1/admin/debts/aging?${qs}`);
  const notes = useApi<Notif[]>("/v1/admin/notifications?status=PENDING");
  const act = useAction();
  const [generated, setGenerated] = useState<number | null>(null);
  const sum = (k: "balance" | "total_overdue") => (q.data ?? []).reduce((s, r) => s + Number(r[k]), 0).toFixed(2);
  const gen = async (all: boolean) => {
    const r = await act.run<Notif[]>(`/v1/admin/debts/reminders/generate?include_all=${all}`);
    if (r) setGenerated(r.length);
  };
  const cell = (v: string) => (Number(v) ? <Money v={v} /> : "—");

  return (
    <Page title={t("nav.debts")} actions={canApproveCredit(role) && (
      <>
        <Btn variant="secondary" disabled={act.busy} onClick={() => gen(false)}>{l("Напоминания о просрочке", "Мерзімі өткендерге еске салу")}</Btn>
        <Btn variant="secondary" disabled={act.busy} onClick={() => gen(true)}>{l("Все напоминания", "Барлық еске салулар")}</Btn>
      </>
    )}>
      <Feedback error={act.error} notice={generated !== null ? `${l("Создано напоминаний", "Жасалған еске салулар")}: ${generated}` : null} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Card title={l("Общий долг", "Жалпы қарыз")}><b className="text-2xl"><Money v={sum("balance")} /></b></Card>
        <Card title={l("Просрочено", "Мерзімі өткен")}><b className="text-2xl text-red-700"><Money v={sum("total_overdue")} /></b></Card>
      </div>
      <Card>
        <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          <input type="date" aria-label={l("На дату", "Күніне")} className={inputAuto} value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          <label className="flex items-center gap-2"><input type="checkbox" checked={overdue} onChange={(e) => setOverdue(e.target.checked)} />{l("Только просроченные", "Тек мерзімі өткендер")}</label>
        </div>
        <QueryState q={q} />
        {!!q.data?.length && (
          <Table head={[l("Клиент", "Клиент"), l("Долг", "Қарыз"), l("Не наступил", "Мерзімі келмеген"), "1–7", "8–14", "15–30", "31+", l("Лимит", "Лимит"), ""]}>
            {q.data.map((r) => (
              <tr key={r.customer_id}>
                <td>{r.shop_name}<div className="text-xs text-espresso-700">{r.phone}</div>
                  {r.next_due_date && <div className="text-xs">{r.next_due_date}: <Money v={r.next_due_amount} /></div>}
                  {r.override_until && <div className="text-xs text-amber-700">{l("Исключение до", "Ерекшелік дейін")} {new Date(r.override_until).toLocaleString()}</div>}
                </td>
                <td className="font-bold"><Money v={r.balance} />{Number(r.advance_balance) > 0 && <div className="text-xs font-normal text-emerald-700">{l("Аванс", "Аванс")} <Money v={r.advance_balance} /></div>}</td>
                <td>{cell(r.not_due)}</td>
                <td>{cell(r.overdue_1_7)}</td>
                <td>{cell(r.overdue_8_14)}</td>
                <td>{cell(r.overdue_15_30)}</td>
                <td className="text-red-700">{cell(r.overdue_31_plus)}</td>
                <td><Money v={r.credit_limit} /><div className="text-xs text-espresso-700">{l("Доступно", "Қолжетімді")} <Money v={r.available_credit} /></div></td>
                <td>
                  <div className="flex flex-col gap-1">
                    {r.whatsapp_reminder_url && <a className="text-sm font-semibold text-emerald-700 underline" href={r.whatsapp_reminder_url} target="_blank" rel="noreferrer">WhatsApp</a>}
                    {isFinance(role) && <button type="button" className="text-left text-xs underline" onClick={() => setOv(r)}>{l("Исключение", "Ерекшелік")}</button>}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Card title={l("Очередь напоминаний", "Еске салу кезегі")}>
        <QueryState q={notes} empty={l("Нет ожидающих напоминаний", "Күтудегі еске салулар жоқ")} />
        {notes.data?.map((n) => (
          <div key={n.id} className="flex flex-wrap items-start justify-between gap-2 border-b border-cream-200 py-2 text-sm">
            <div className="min-w-60 flex-1"><b>{n.title}</b><p className="whitespace-pre-line text-espresso-700">{n.body}</p></div>
            <div className="flex gap-1">
              {n.whatsapp_url && <a href={n.whatsapp_url} target="_blank" rel="noreferrer" className="rounded-xl bg-emerald-600 px-3 py-2 font-semibold text-white">WhatsApp</a>}
              <Btn variant="secondary" disabled={act.busy} onClick={() => act.run(`/v1/admin/notifications/${n.id}`, { status: "SENT" }, { method: "PATCH" })}>{l("Отправлено", "Жіберілді")}</Btn>
              <Btn variant="secondary" disabled={act.busy} onClick={() => act.run(`/v1/admin/notifications/${n.id}`, { status: "DISMISSED" }, { method: "PATCH" })}>{l("Скрыть", "Жасыру")}</Btn>
            </div>
          </div>
        ))}
      </Card>
      {ov && <Override row={ov} onClose={() => setOv(null)} />}
    </Page>
  );
}

function Override({ row, onClose }: { row: Row; onClose: () => void }) {
  const { l, t } = useLocale();
  const act = useAction();
  const [hours, setHours] = useState("24");
  const [reason, setReason] = useState("");
  return (
    <Modal title={row.shop_name} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`/v1/admin/customers/${row.customer_id}/credit-override`, { hours: Number(hours), reason })) onClose(); }}>
        <Field label={l("Часов (0 — снять исключение)", "Сағат (0 — ерекшелікті алып тастау)")}><input required type="number" min="0" max="720" className={inputCls} value={hours} onChange={(e) => setHours(e.target.value)} /></Field>
        <Field label={l("Причина", "Себебі")}><input required minLength={3} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <Feedback error={act.error} />
        <Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn>
      </form>
    </Modal>
  );
}
