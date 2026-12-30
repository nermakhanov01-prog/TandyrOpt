"use client";

import React, { useState } from "react";
import { Btn, Card, Page, QueryState, Table, inputAuto, useApi } from "@/components/ui";
import { useLocale } from "@/lib/i18n";

interface Log { id: string; actor_type: string; actor_role: string | null; action: string; entity_type: string; entity_id: string | null; reason: string | null; before_state: object | null; after_state: object | null; created_at: string }
const PAGE = 100;

export default function AuditPage() {
  const { l, t } = useLocale();
  const [action, setAction] = useState("");
  const [entity, setEntity] = useState("");
  const [offset, setOffset] = useState(0);
  const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset), ...(action ? { action } : {}), ...(entity ? { entity_type: entity } : {}) });
  const q = useApi<Log[]>(`/v1/admin/audit?${qs}`);
  return (
    <Page title={t("nav.audit")}>
      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          <input className={inputAuto} placeholder={l("Действие", "Әрекет")} value={action} onChange={(e) => { setAction(e.target.value); setOffset(0); }} />
          <input className={inputAuto} placeholder={l("Объект (order, payment…)", "Объект (order, payment…)")} value={entity} onChange={(e) => { setEntity(e.target.value); setOffset(0); }} />
        </div>
        <QueryState q={q} />
        {!!q.data?.length && (
          <Table head={[l("Время", "Уақыты"), l("Кто", "Кім"), l("Действие", "Әрекет"), l("Объект", "Объект"), l("Детали", "Мәліметтер")]}>
            {q.data.map((a) => (
              <tr key={a.id}>
                <td className="whitespace-nowrap">{new Date(a.created_at).toLocaleString()}</td>
                <td>{a.actor_role ?? a.actor_type}</td>
                <td className="font-mono text-xs">{a.action}</td>
                <td>{a.entity_type}<div className="font-mono text-[10px] text-espresso-700">{a.entity_id?.slice(0, 8)}</div></td>
                <td>
                  {a.reason}
                  {(a.before_state || a.after_state) && (
                    <details><summary className="cursor-pointer text-xs underline">{l("Изменения", "Өзгерістер")}</summary>
                      <pre className="max-w-md overflow-x-auto whitespace-pre-wrap text-[11px]">{JSON.stringify({ before: a.before_state, after: a.after_state }, null, 2)}</pre>
                    </details>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
        <div className="mt-3 flex gap-2">
          <Btn variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>←</Btn>
          <Btn variant="secondary" disabled={(q.data?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>→</Btn>
        </div>
      </Card>
    </Page>
  );
}
