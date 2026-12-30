import { afterEach, describe, expect, it, vi } from "vitest";
import { clearOrderDraft, createInitialOrderState, loadOrderDraft, orderReducer, saveOrderDraft } from "@/features/order/orderState";
import type { CustomerOrder, QuoteResponse } from "@/types/api";

const quote = { id: "q1", total_amount: "100.00" } as QuoteResponse;

describe("orderReducer", () => {
  it("uses the customer's allowed payment method by default", () => {
    const s = orderReducer(createInitialOrderState(), { type: "HYDRATE_DEFAULTS", deliveryDate: "2026-01-02", deliveryAddressId: "l1", paymentMethod: "BANK_TRANSFER" });
    expect(s.paymentMethod).toBe("BANK_TRANSFER");
  });

  it("invalidates the quote and ignores stale responses", () => {
    let s = orderReducer(createInitialOrderState(), { type: "SET_ITEM_QTY", productId: "p", qty: "5" });
    const seq = s.quoteRequestSeq;
    s = orderReducer(s, { type: "QUOTE_SUCCESS", seq, quote });
    expect(s.quote).toBe(quote);
    s = orderReducer(s, { type: "SET_ITEM_QTY", productId: "p", qty: "6" });
    expect(s.quote).toBeNull();
    expect(orderReducer(s, { type: "QUOTE_SUCCESS", seq, quote }).quote).toBeNull();
    expect(orderReducer(s, { type: "QUOTE_ERROR", seq, message: "x" }).errorMessage).toBeNull();
  });

  it("removes zero quantities and stops loading", () => {
    let s = orderReducer(createInitialOrderState(), { type: "SET_ITEM_QTY", productId: "p", qty: "5" });
    s = orderReducer(s, { type: "SET_ITEM_QTY", productId: "p", qty: "0" });
    expect(s.items).toEqual({});
    expect(s.quoteLoading).toBe(false);
  });

  it("keeps the draft source when restoring", () => {
    const s = orderReducer(createInitialOrderState(), { type: "RESTORE_DRAFT", draft: { items: { p: "2" }, comment: "c" } });
    expect(s.source).toBe("CUSTOMER_LINK");
    expect(s.comment).toBe("c");
  });

  it("loads an existing order for editing and clears it after submit", () => {
    const order = { id: "o1", delivery_date: "2026-01-02", customer_location_id: "l1", payment_method: "QR", comment: null, items: [{ product_id: "p", ordered_qty: "3" }] } as unknown as CustomerOrder;
    let s = orderReducer(createInitialOrderState(), { type: "START_EDIT", order });
    expect(s.editingOrderId).toBe("o1");
    expect(s.items).toEqual({ p: "3" });
    s = orderReducer(s, { type: "SUBMIT_SUCCESS", order });
    expect(s.editingOrderId).toBeNull();
    expect(s.items).toEqual({});
  });

  it("requests a fresh quote after a stale quote", () => {
    const s0 = orderReducer(createInitialOrderState(), { type: "QUOTE_SUCCESS", seq: 0, quote });
    const s = orderReducer(s0, { type: "SUBMIT_STALE_QUOTE" });
    expect(s.quote).toBeNull();
    expect(s.staleNotice).toBe(true);
    expect(s.quoteRequestSeq).toBe(1);
  });
});

describe("draft storage", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("persists only selections", () => {
    const m = new Map<string, string>();
    vi.stubGlobal("window", { sessionStorage: { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => m.set(k, v), removeItem: (k: string) => m.delete(k) } });
    saveOrderDraft("c1", { ...createInitialOrderState(), items: { p: "1" }, quote });
    expect([...m.values()][0]).not.toContain("q1");
    expect(loadOrderDraft("c1")?.items).toEqual({ p: "1" });
    clearOrderDraft("c1");
    expect(loadOrderDraft("c1")).toBeNull();
  });
});
