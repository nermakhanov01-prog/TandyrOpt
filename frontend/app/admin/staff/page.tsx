"use client";

import React, { useState } from "react";
import { Btn, Card, Feedback, Field, Modal, Page, QueryState, Table, inputCls, useAction, useApi, useMe } from "@/components/ui";
import { useLocale } from "@/lib/i18n";
import type { Staff } from "@/types/ops";

const ROLES: Record<string, [string, string]> = {
  OWNER: ["Владелец", "Иесі"], ADMIN: ["Администратор", "Әкімші"], OPERATOR: ["Оператор", "Оператор"],
  BAKER: ["Пекарь", "Наубайшы"], DRIVER: ["Водитель", "Жүргізуші"], ACCOUNTANT: ["Бухгалтер", "Бухгалтер"],
};

export default function StaffPage() {
  const { l, t } = useLocale();
  const me = useMe().data!;
  const q = useApi<Staff[]>("/v1/admin/staff");
  const [edit, setEdit] = useState<Staff | "new" | null>(null);
  const allowed = Object.keys(ROLES).filter((r) => me.role === "OWNER" || ["OPERATOR", "BAKER", "DRIVER"].includes(r));
  return (
    <Page title={t("nav.staff")} actions={<Btn onClick={() => setEdit("new")}>{l("Добавить сотрудника", "Қызметкер қосу")}</Btn>}>
      <Card>
        <QueryState q={q} />
        {!!q.data?.length && (
          <Table head={[l("Имя", "Аты"), "Email", l("Роль", "Рөлі"), l("Статус", "Күйі"), ""]}>
            {q.data.map((s) => (
              <tr key={s.user_id}>
                <td>{s.full_name}</td><td>{s.email}</td><td>{ROLES[s.role] ? l(...ROLES[s.role]!) : s.role}</td>
                <td>{s.is_active ? t("common.active") : l("Отключён", "Өшірілген")}</td>
                <td>{allowed.includes(s.role) && <Btn variant="secondary" onClick={() => setEdit(s)}>{t("common.edit")}</Btn>}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {edit && <StaffForm staff={edit === "new" ? null : edit} roles={allowed} self={edit !== "new" && edit.user_id === me.user_id} onClose={() => setEdit(null)} />}
    </Page>
  );
}

function StaffForm({ staff, roles, self, onClose }: { staff: Staff | null; roles: string[]; self: boolean; onClose: () => void }) {
  const { l, t } = useLocale();
  const act = useAction();
  const [f, setF] = useState({ email: staff?.email ?? "", full_name: staff?.full_name ?? "", role: staff?.role ?? "OPERATOR", password: "", is_active: staff?.is_active ?? true });
  return (
    <Modal title={staff?.full_name ?? l("Новый сотрудник", "Жаңа қызметкер")} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        let r;
        if (staff) {
          const body: Record<string, unknown> = {};
          if (f.full_name !== staff.full_name) body.full_name = f.full_name;
          if (f.role !== staff.role) body.role = f.role;
          if (f.is_active !== staff.is_active) body.is_active = f.is_active;
          if (f.password) body.password = f.password;
          r = await act.run(`/v1/admin/staff/${staff.user_id}`, body, { method: "PATCH" });
        } else {
          r = await act.run("/v1/admin/staff", { email: f.email, full_name: f.full_name, role: f.role, password: f.password });
        }
        if (r) onClose();
      }}>
        <Field label={l("Имя", "Аты")}><input required minLength={2} className={inputCls} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Email"><input required type="email" disabled={!!staff} className={inputCls} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label={l("Роль", "Рөлі")}><select disabled={self} className={inputCls} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{roles.map((r) => <option key={r} value={r}>{l(...ROLES[r]!)}</option>)}</select></Field>
        <Field label={staff ? l("Новый пароль", "Жаңа құпиясөз") : l("Пароль", "Құпиясөз")}><input required={!staff} type="password" autoComplete="new-password" minLength={8} className={inputCls} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        {staff && !self && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />{t("common.active")}</label>}
        <Feedback error={act.error} />
        <Btn type="submit" disabled={act.busy}>{t("common.save")}</Btn>
      </form>
    </Modal>
  );
}
