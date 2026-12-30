import type { CustomerOrder, QuoteResponse } from "@/types/api";

export const ORDER_DRAFT_SCHEMA_VERSION = 1;

export type OrderStep = 1 | 2 | 3;

export interface OrderState {
  schemaVersion: number;
  activeStep: OrderStep;
  /** Map productId -> decimal quantity string (e.g. "50" or "2.5"). Derived counts are NOT duplicated. */
  items: Record<string, string>;
  deliveryDate: string;
  deliveryAddressId: string;
  paymentMethod: string;
  comment: string;
  source: "CUSTOMER_LINK" | "REPEAT_ORDER";
  quote: QuoteResponse | null;
  quoteRequestSeq: number;
  quoteLoading: boolean;
  status: "idle" | "submitting" | "success" | "error";
  submittedOrder: CustomerOrder | null;
  errorMessage: string | null;
  staleNotice: boolean;
  editingOrderId: string | null;
}

export type OrderAction =
  | { type: "HYDRATE_DEFAULTS"; deliveryDate: string; deliveryAddressId: string; paymentMethod: string }
  | { type: "SET_STEP"; step: OrderStep }
  | { type: "SET_ITEM_QTY"; productId: string; qty: string | null }
  | { type: "APPLY_REPEAT_ORDER"; items: Record<string, string>; deliveryAddressId?: string; paymentMethod?: string }
  | { type: "SET_DELIVERY_DATE"; deliveryDate: string }
  | { type: "SET_DELIVERY_ADDRESS"; deliveryAddressId: string }
  | { type: "SET_PAYMENT_METHOD"; paymentMethod: string }
  | { type: "SET_COMMENT"; comment: string }
  | { type: "QUOTE_START"; seq: number }
  | { type: "QUOTE_SUCCESS"; seq: number; quote: QuoteResponse }
  | { type: "QUOTE_ERROR"; seq: number; message: string }
  | { type: "SUBMIT_START" }
  | { type: "SUBMIT_STALE_QUOTE" }
  | { type: "SUBMIT_SUCCESS"; order: CustomerOrder }
  | { type: "SUBMIT_ERROR"; message: string }
  | { type: "RESTORE_DRAFT"; draft: Partial<OrderState> }
  | { type: "START_EDIT"; order: CustomerOrder }
  | { type: "RESET_FOR_NEW_ORDER"; deliveryDate: string; deliveryAddressId: string; paymentMethod: string };

export function createInitialOrderState(): OrderState {
  return {
    schemaVersion: ORDER_DRAFT_SCHEMA_VERSION,
    activeStep: 1,
    items: {},
    deliveryDate: "",
    deliveryAddressId: "",
    paymentMethod: "",
    comment: "",
    source: "CUSTOMER_LINK",
    quote: null,
    quoteRequestSeq: 0,
    quoteLoading: false,
    status: "idle",
    submittedOrder: null,
    errorMessage: null,
    staleNotice: false,
    editingOrderId: null,
  };
}

export function orderReducer(state: OrderState, action: OrderAction): OrderState {
  switch (action.type) {
    case "HYDRATE_DEFAULTS":
      return {
        ...state,
        deliveryDate: state.deliveryDate || action.deliveryDate,
        deliveryAddressId: state.deliveryAddressId || action.deliveryAddressId,
        paymentMethod: state.paymentMethod || action.paymentMethod,
      };

    case "RESTORE_DRAFT":
      return {
        ...state,
        items: action.draft.items ?? {},
        deliveryDate: action.draft.deliveryDate || state.deliveryDate,
        deliveryAddressId: action.draft.deliveryAddressId || state.deliveryAddressId,
        paymentMethod: action.draft.paymentMethod || state.paymentMethod,
        comment: action.draft.comment ?? "",
        quote: null,
        quoteRequestSeq: state.quoteRequestSeq + 1,
      };

    case "START_EDIT":
      return {
        ...createInitialOrderState(),
        editingOrderId: action.order.id,
        items: Object.fromEntries(action.order.items.map((i) => [i.product_id, i.ordered_qty])),
        deliveryDate: action.order.delivery_date,
        deliveryAddressId: action.order.customer_location_id,
        paymentMethod: action.order.payment_method,
        comment: action.order.comment ?? "",
        quoteRequestSeq: state.quoteRequestSeq + 1,
      };

    case "SET_STEP":
      return { ...state, activeStep: action.step, errorMessage: null };

    case "SET_ITEM_QTY": {
      const nextItems = { ...state.items };
      if (!action.qty || Number(action.qty) <= 0) {
        delete nextItems[action.productId];
      } else {
        nextItems[action.productId] = action.qty;
      }
      // Immediately invalidate stale quote & increment monotonic request seq
      return {
        ...state,
        items: nextItems,
        quote: null,
        quoteLoading: Object.keys(nextItems).length > 0,
        quoteRequestSeq: state.quoteRequestSeq + 1,
        errorMessage: null,
        staleNotice: false,
      };
    }

    case "APPLY_REPEAT_ORDER":
      return {
        ...state,
        items: action.items,
        deliveryAddressId: action.deliveryAddressId || state.deliveryAddressId,
        paymentMethod: action.paymentMethod || state.paymentMethod,
        source: "REPEAT_ORDER",
        quote: null,
        quoteRequestSeq: state.quoteRequestSeq + 1,
        errorMessage: null,
        staleNotice: false,
      };

    case "SET_DELIVERY_DATE":
      return {
        ...state,
        deliveryDate: action.deliveryDate,
        quote: null,
        quoteRequestSeq: state.quoteRequestSeq + 1,
        staleNotice: false,
      };

    case "SET_DELIVERY_ADDRESS":
      return { ...state, deliveryAddressId: action.deliveryAddressId };

    case "SET_PAYMENT_METHOD":
      return {
        ...state,
        paymentMethod: action.paymentMethod,
        quote: null,
        quoteRequestSeq: state.quoteRequestSeq + 1,
        staleNotice: false,
      };

    case "SET_COMMENT":
      return { ...state, comment: action.comment };

    case "QUOTE_START":
      if (action.seq < state.quoteRequestSeq) return state;
      return { ...state, quoteLoading: true, errorMessage: null };

    case "QUOTE_SUCCESS":
      // Race-condition protection: ignore out-of-order responses with stale seq
      if (action.seq < state.quoteRequestSeq) {
        return state;
      }
      return { ...state, quote: action.quote, quoteLoading: false };

    case "QUOTE_ERROR":
      if (action.seq < state.quoteRequestSeq) {
        return state;
      }
      return { ...state, quote: null, quoteLoading: false, errorMessage: action.message };

    case "SUBMIT_START":
      return { ...state, status: "submitting", errorMessage: null, staleNotice: false };

    case "SUBMIT_STALE_QUOTE":
      return {
        ...state,
        status: "idle",
        quote: null,
        quoteRequestSeq: state.quoteRequestSeq + 1,
        staleNotice: true,
        errorMessage: null,
      };

    case "SUBMIT_SUCCESS":
      return {
        ...state,
        status: "success",
        submittedOrder: action.order,
        items: {},
        quote: null,
        comment: "",
        editingOrderId: null,
        quoteLoading: false,
        errorMessage: null,
        staleNotice: false,
      };

    case "SUBMIT_ERROR":
      return { ...state, status: "error", errorMessage: action.message };

    case "RESET_FOR_NEW_ORDER":
      return {
        ...createInitialOrderState(),
        quoteRequestSeq: state.quoteRequestSeq + 1,
        deliveryDate: action.deliveryDate,
        deliveryAddressId: action.deliveryAddressId,
        paymentMethod: action.paymentMethod,
      };
  }
}

interface PersistedDraft {
  schemaVersion: number;
  activeStep: OrderStep;
  items: Record<string, string>;
  deliveryDate: string;
  deliveryAddressId: string;
  paymentMethod: string;
  comment: string;
}

function draftStorageKey(opaqueSessionId: string): string {
  return `tandyropt_order_draft_v${ORDER_DRAFT_SCHEMA_VERSION}_${opaqueSessionId}`;
}

export function loadOrderDraft(opaqueSessionId: string): Partial<OrderState> | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(draftStorageKey(opaqueSessionId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as PersistedDraft;
    if (parsed.schemaVersion !== ORDER_DRAFT_SCHEMA_VERSION) return null;
    return {
      activeStep: parsed.activeStep,
      items: parsed.items ?? {},
      deliveryDate: parsed.deliveryDate ?? "",
      deliveryAddressId: parsed.deliveryAddressId ?? "",
      paymentMethod: parsed.paymentMethod ?? "",
      comment: parsed.comment ?? "",
    };
  } catch {
    return null;
  }
}

export function saveOrderDraft(opaqueSessionId: string, state: OrderState): void {
  if (typeof window === "undefined") return;
  try {
    // Never persist tokens, balances, or financial snapshots — only non-sensitive draft selections
    const payload: PersistedDraft = {
      schemaVersion: ORDER_DRAFT_SCHEMA_VERSION,
      activeStep: state.activeStep,
      items: state.items,
      deliveryDate: state.deliveryDate,
      deliveryAddressId: state.deliveryAddressId,
      paymentMethod: state.paymentMethod,
      comment: state.comment,
    };
    window.sessionStorage.setItem(draftStorageKey(opaqueSessionId), JSON.stringify(payload));
  } catch {
    // Ignore storage quota issues gracefully
  }
}

export function clearOrderDraft(opaqueSessionId: string): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(draftStorageKey(opaqueSessionId));
  } catch {
    // Ignore
  }
}
