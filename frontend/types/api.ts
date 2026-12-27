export type Locale = "ru" | "kk";

export type ProductUnit = "PIECE" | "PACK" | "KG";

export type StaffRole =
  | "OWNER"
  | "ADMIN"
  | "OPERATOR"
  | "BAKER"
  | "DRIVER"
  | "ACCOUNTANT";

export interface AuthenticatedUser {
  user_id: string;
  email: string;
  full_name: string;
  role: StaffRole;
  tenant_id: string;
  tenant_slug: string;
  tenant_name: string;
  csrf_token?: string | null;
}

export interface ProductCategory {
  id: string;
  tenant_id: string;
  slug: string;
  name_ru: string;
  name_kk: string;
  sort_order: number;
  is_active: boolean;
}

export interface Product {
  id: string;
  tenant_id: string;
  category_id: string;
  sku: string;
  name_ru: string;
  name_kk: string;
  description_ru: string | null;
  description_kk: string | null;
  image_url: string | null;
  unit: ProductUnit;
  qty_precision: number;
  base_price: string;
  cost_price: string | null;
  min_order_qty: string;
  qty_step: string;
  default_reserve_type: "FIXED" | "PERCENT";
  default_reserve_value: string;
  is_active: boolean;
  archived_at: string | null;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface ApiErrorBody {
  code?: string;
  detail?: string;
  status?: number;
}

export type PaymentType = "CASH" | "BANK_TRANSFER" | "QR" | "INVOICE" | "MIXED";
export type CreditPolicy = "WARN_ONLY" | "REQUIRE_MANAGER_APPROVAL" | "BLOCK_ORDER";

export interface CustomerLocation {
  id: string;
  tenant_id: string;
  customer_id: string;
  label: string;
  address: string;
  district: string | null;
  preferred_delivery_time: string | null;
  is_primary: boolean;
  is_active: boolean;
}

export interface CustomerCreditSettings {
  id: string;
  credit_limit: string;
  payment_term_days: number;
  credit_policy: CreditPolicy;
  returns_allowed: boolean;
  return_credit_policy: string;
}

export interface CustomerAccessTokenSummary {
  id: string;
  token_prefix: string;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface Customer {
  id: string;
  tenant_id: string;
  shop_name: string;
  legal_name: string | null;
  contact_person: string;
  phone: string;
  whatsapp: string | null;
  payment_type: PaymentType;
  allowed_payment_methods: string[];
  payment_term_days: number;
  preferred_delivery_time: string | null;
  is_active: boolean;
  has_step_up_pin: boolean;
  locations: CustomerLocation[];
  credit_settings: CustomerCreditSettings | null;
  active_token: CustomerAccessTokenSummary | null;
}

export interface IssueAccessLinkResponse {
  token_id: string;
  token_prefix: string;
  personal_url: string;
  raw_token: string;
  expires_at: string | null;
}

export interface CustomerSession {
  customer_id: string;
  tenant_id: string;
  tenant_name: string;
  shop_name: string;
  contact_person: string;
  allowed_payment_methods: string[];
  preferred_delivery_time: string | null;
  locations: CustomerLocation[];
  step_up_verified: boolean;
  csrf_token?: string | null;
}

export interface ImportRowPreview {
  row_number: number;
  status: "VALID" | "DUPLICATE_EXISTING" | "DUPLICATE_IN_FILE" | "ERROR";
  reason: string | null;
  shop_name: string | null;
  contact_person: string | null;
  phone: string | null;
  whatsapp: string | null;
  address: string | null;
  district: string | null;
  payment_type: string;
  payment_term_days: number;
  credit_limit: string;
}

export interface ImportPreviewResponse {
  total_rows: number;
  valid_rows: number;
  duplicate_rows: number;
  error_rows: number;
  rows: ImportRowPreview[];
}
