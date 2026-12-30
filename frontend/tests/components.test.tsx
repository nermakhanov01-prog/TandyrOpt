import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Badge, Feedback } from "@/components/ui";
import { DeliveryForm, loadedQty } from "@/features/dispatch/DeliveryForms";
import { OrderNavigation, PaymentMethodSelector } from "@/features/order/components";
import { LocaleProvider } from "@/lib/i18n";
import { homeForRole } from "@/lib/roles";
import type { DispatchOrder } from "@/types/ops";

const html = (el: React.ReactElement) => renderToStaticMarkup(<LocaleProvider>{el}</LocaleProvider>);
const noop = () => {};

describe("components", () => {
  it("renders localized status and alerts", () => {
    expect(html(<Badge s="DELIVERED" />)).toContain("Доставлен");
    expect(html(<Feedback error="boom" />)).toContain('role="alert"');
  });

  it("delivery form defaults to allocated quantity", () => {
    const item = { order_item_id: "i", name_ru: "Нан", ordered_qty: "10", allocated_qty: "8.000", unit_price: "1" };
    expect(loadedQty(item)).toBe("8.000");
    const out = html(<DeliveryForm dispatchId="d" order={{ order_id: "o", items: [item] } as unknown as DispatchOrder} busy={false} onSubmit={noop} />);
    expect(out).toContain('value="8"');
    expect(out).toContain("Доставлено полностью");
  });

  it("disables submit without a quote", () => {
    const out = html(<OrderNavigation activeStep={3} canProceed={false} isSubmitting={false} totalAmount={null} onBack={noop} onNext={noop} onSubmit={noop} />);
    expect(out).toContain("disabled");
  });

  it("offers only allowed payment methods", () => {
    const out = html(<PaymentMethodSelector allowedMethods={["BANK_TRANSFER"]} selectedMethod="BANK_TRANSFER" comment="" onSelectMethod={noop} onCommentChange={noop} />);
    expect(out).not.toContain("CASH");
  });

  it("routes roles to their workspace", () => {
    expect(homeForRole("DRIVER")).toBe("/driver");
    expect(homeForRole("BAKER")).toBe("/production");
    expect(homeForRole("OWNER")).toBe("/admin");
  });
});
