"use client";

import React, { useState } from "react";
import { Badge, Btn, Card, Feedback, Money, inputAuto } from "@/components/ui";
import { ApiClientError, apiFetch, errorMessage } from "@/lib/api";
import { useLocale } from "@/lib/i18n";

interface Statement {
  balance: string; total_overdue: string; next_due_date: string | null; next_due_amount: string;
  entries: { id: string; operation_type: string; amount: string; balance_after: string; effective_date: string }[];
}

export function CustomerStatement({ verified }: { verified: boolean }) {
  const { l } = useLocale();
  const [open, setOpen] = useState(false);
  const [needPin, setNeedPin] = useState(!verified);
  const [pin, setPin] = useState("");
  const [data, setData] = useState<Statement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async (withPin: boolean) => {
    setBusy(true);
    setError(null);
    try {
      if (withPin) {
        await apiFetch("/v1/customer/step-up", { method: "POST", body: JSON.stringify({ pin }) });
        setPin("");
        setNeedPin(false);
      }
      setData(await apiFetch<Statement>("/v1/customer/statement"));
    } catch (e) {
      if (e instanceof ApiClientError && e.code === "STEP_UP_REQUIRED") setNeedPin(true);
      else setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return <Btn variant="secondary" className="w-full" onClick={() => { setOpen(true); if (!needPin) void load(false); }}>{l("Баланс и выписка", "Баланс және үзінді көшірме")}</Btn>;
  }
  return (
    <Card title={l("Баланс и выписка", "Баланс және үзінді көшірме")} actions={<button type="button" aria-label="Close" onClick={() => { setOpen(false); setData(null); }}>×</button>}>
      <div className="space-y-3">
        {needPin && (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void load(true); }}>
            <input required type="password" inputMode="numeric" pattern="\d{4,6}" placeholder="PIN" aria-label="PIN" className={`${inputAuto} flex-1`} value={pin} onChange={(e) => setPin(e.target.value)} />
            <Btn type="submit" disabled={busy}>{l("Открыть", "Ашу")}</Btn>
          </form>
        )}
        <Feedback error={error} />
        {data && (
          <>
            <div className="grid grid-cols-2 gap-2 text-sm">
              <div>{l("Задолженность", "Қарыз")}<div className="text-lg font-extrabold"><Money v={data.balance} /></div></div>
              <div>{l("Просрочено", "Мерзімі өткен")}<div className="text-lg font-extrabold text-red-700"><Money v={data.total_overdue} /></div></div>
            </div>
            {data.next_due_date && <div className="text-sm">{l("Ближайший платёж", "Келесі төлем")}: {data.next_due_date} · <Money v={data.next_due_amount} /></div>}
            <ul className="max-h-80 divide-y divide-cream-200 overflow-y-auto text-sm">
              {data.entries.map((e) => (
                <li key={e.id} className="flex items-center justify-between gap-2 py-1.5">
                  <span>{e.effective_date} <Badge s={e.operation_type} /></span>
                  <span className="text-right"><Money v={e.amount} /><span className="block text-xs text-espresso-700"><Money v={e.balance_after} /></span></span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Card>
  );
}
