"use client";

import React, { useState } from "react";
import { Badge, Btn, Card, CustomerSelect, Feedback, Field, Modal, Money, Page, QueryState, ReasonModal, STATUS_LABELS, Table, inputAuto, inputCls, useAction, useApi, useCustomerName, useMe, useProducts } from "@/components/ui";
import { RETURN_CONDITIONS, ReturnForm } from "@/features/dispatch/DeliveryForms";
import { fmtQty } from "@/lib/api";
import { useLocale } from "@/lib/i18n";
import { canApproveCredit, isOps } from "@/lib/roles";
import type { Delivery } from "@/types/ops";

interface Ret {
  id: string; return_number: string; customer_id: string; return_type: string; status: string; reason: string;
  rejection_reason: string | null; total_credit_amount: string; requires_financial_credit: boolean; created_at: string;
  items: { id: string; product_id: string; returned_qty: string; condition: string; line_credit_amount: string }[];
}

export default function ReturnsPage() {
  const { l, t, locale } = useLocale();
  const role = useMe().data?.role;
  const name = useCustomerName();
  const products = useProducts();
  const [status, setStatus] = useState("");
  const [cid, setCid] = useState("");
  const [creating, setCreating] = useState(false);
  const [rejecting, setRejecting] = useState<Ret | null>(null);
  const qs = new URLSearchParams({ ...(status ? { status } : {}), ...(cid ? { customer_id: cid } : {}) });
  const q = useApi<Ret[]>(`/v1/admin/returns?${qs}`);
  const act = useAction();
  const pname = (id: string) => { const p = products.data?.find((x) => x.id === id); return p ? (locale === "kk" ? p.name_kk : p.name_ru) : "—"; };
  const cond = (c: string) => { const x = RETURN_CONDITIONS.find((r) => r[0] === c); return x ? l(x[1], x[2]) : c; };

  return (
    <Page title={t("nav.returns")} actions={isOps(role) && <Btn onClick={() => setCreating(true)}>{l("Новый возврат", "Жаңа қайтару")}</Btn>}>
      {!rejecting && <Feedback error={act.error} />}
      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          <select aria-label={l("Статус", "Күйі")} className={inputAuto} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["PENDING", "APPROVED", "REJECTED"].map((s) => <option key={s} value={s}>{l(...STATUS_LABELS[s]!)}</option>)}
          </select>
          <div className="w-64"><CustomerSelect allowAll value={cid} onChange={setCid} /></div>
        </div>
        <QueryState q={q} />
        {!!q.data?.length && (
          <Table head={["№", l("Клиент", "Клиент"), l("Позиции", "Позициялар"), l("Сумма", "Сома"), l("Статус", "Күйі"), ""]}>
            {q.data.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap">{r.return_number}<div className="text-xs text-espresso-700">{new Date(r.created_at).toLocaleDateString()}</div></td>
                <td>{name(r.customer_id)}<div className="text-xs text-espresso-700">{r.reason}</div></td>
                <td className="text-xs">{r.items.map((i) => <div key={i.id}>{pname(i.product_id)} × {fmtQty(i.returned_qty)} · {cond(i.condition)}</div>)}</td>
                <td><Money v={r.total_credit_amount} />{!r.requires_financial_credit && <div className="text-xs text-espresso-700">{l("без зачёта", "есепке алынбайды")}</div>}</td>
                <td><Badge s={r.status} />{r.rejection_reason && <div className="text-xs text-red-700">{r.rejection_reason}</div>}</td>
                <td>
                  {r.status === "PENDING" && canApproveCredit(role) && (
                    <div className="flex gap-1">
                      <Btn disabled={act.busy} onClick={() => act.run(`/v1/admin/returns/${r.id}/approve`)}>{l("Одобрить", "Мақұлдау")}</Btn>
                      <Btn variant="danger" onClick={() => setRejecting(r)}>{l("Отклонить", "Қабылдамау")}</Btn>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {rejecting && <ReasonModal title={rejecting.return_number} busy={act.busy} error={act.error} onClose={() => { setRejecting(null); act.setError(null); }}
        onSubmit={async (reason) => { if (await act.run(`/v1/admin/returns/${rejecting.id}/reject`, { reason })) setRejecting(null); }} />}
      {creating && <NewReturn onClose={() => setCreating(false)} />}
    </Page>
  );
}

function NewReturn({ onClose }: { onClose: () => void }) {
  const { l } = useLocale();
  const [cid, setCid] = useState("");
  const [did, setDid] = useState("");
  const deliveries = useApi<Delivery[]>(cid ? `/v1/admin/deliveries?customer_id=${cid}` : null);
  const act = useAction();
  const d = deliveries.data?.find((x) => x.id === did);
  return (
    <Modal title={l("Новый возврат", "Жаңа қайтару")} onClose={onClose}>
      <div className="space-y-3">
        <Field label={l("Клиент", "Клиент")}><CustomerSelect value={cid} onChange={(v) => { setCid(v); setDid(""); }} /></Field>
        {cid && <QueryState q={deliveries} empty={l("Поставок нет", "Жеткізілім жоқ")} />}
        {!!deliveries.data?.length && (
          <Field label={l("Поставка", "Жеткізілім")}>
            <select className={inputCls} value={did} onChange={(e) => setDid(e.target.value)}>
              <option value="">—</option>
              {deliveries.data.filter((x) => Number(x.delivered_total) > 0).map((x) => <option key={x.id} value={x.id}>{x.delivery_date} · {x.order_number} · {x.delivered_total} ₸</option>)}
            </select>
          </Field>
        )}
        {d && <ReturnForm key={d.id} deliveryId={d.id} delivery={d} busy={act.busy} error={act.error}
          onSubmit={async (p) => { if (await act.run("/v1/admin/returns", p)) onClose(); }} />}
      </div>
    </Modal>
  );
}
