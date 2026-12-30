"use client";

import { StaffShell } from "@/components/layout/StaffShell";
import { ProductionManager } from "@/features/production/ProductionManager";
import { useLocale } from "@/lib/i18n";

export default function BakerProductionWorkspacePage() {
  const { t } = useLocale();
  return (
    <StaffShell roles={["BAKER", "OWNER", "ADMIN"]} title={t("nav.production")}>
      <ProductionManager bakerMode />
    </StaffShell>
  );
}
