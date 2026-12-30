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
  meta?: Record<string, unknown>;
  errors?: { loc: (string | number)[]; msg: string }[];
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
  route_id?: string | null;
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
  locale?: string | null;
  comment?: string | null;
  price_list_id?: string | null;
  default_route_id?: string | null;
  customer_group_id?: string | null;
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

export type DiscountPriority = "VOLUME_ONLY" | "FIXED_ONLY" | "BEST_SINGLE";
export type PriceSource = "CUSTOMER_PRICE" | "GROUP_PRICE_LIST" | "BASE_PRICE";

export interface VolumeDiscountTier {
  min_total: string;
  percent: string;
}

export interface PriceListItem {
  id: string;
  price_list_id: string;
  product_id: string;
  unit_price: string;
  updated_at: string;
}

export interface PriceList {
  id: string;
  tenant_id: string;
  code: string;
  name: string;
  version: number;
  valid_from: string | null;
  valid_to: string | null;
  volume_discount_tiers: VolumeDiscountTier[];
  fixed_discount_amount: string;
  discount_priority: DiscountPriority;
  delivery_fee: string;
  free_delivery_threshold: string | null;
  is_active: boolean;
  items: PriceListItem[];
  created_at: string;
  updated_at: string;
}

export interface CustomerPrice {
  id: string;
  tenant_id: string;
  customer_id: string;
  product_id: string;
  unit_price: string;
  valid_from: string | null;
  valid_to: string | null;
  version: number;
  updated_at: string;
}

export interface CustomerCatalogCategory {
  id: string;
  slug: string;
  name_ru: string;
  name_kk: string;
  sort_order: number;
}

export interface CustomerCatalogProduct {
  id: string;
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
  unit_price: string;
  price_source: PriceSource;
  min_order_qty: string;
  qty_step: string;
  sort_order: number;
}

export interface CustomerCatalogResponse {
  pricing_version: string;
  currency: string;
  timezone: string;
  order_cutoff_time: string;
  earliest_delivery_date: string;
  available_delivery_dates: string[];
  delivery_fee: string;
  free_delivery_threshold: string | null;
  volume_discount_tiers: VolumeDiscountTier[];
  categories: CustomerCatalogCategory[];
  products: CustomerCatalogProduct[];
}

export interface QuoteLine {
  product_id: string;
  sku: string;
  name_ru: string;
  name_kk: string;
  unit: ProductUnit;
  qty: string;
  unit_price: string;
  base_price: string;
  line_total: string;
  price_source: PriceSource;
}

export interface QuoteResponse {
  id: string;
  customer_id: string;
  pricing_version: string;
  items: QuoteLine[];
  subtotal_amount: string;
  discount_amount: string;
  discount_rule_applied: string;
  delivery_fee: string;
  free_delivery_threshold: string | null;
  amount_to_free_delivery: string | null;
  total_amount: string;
  currency: string;
  expires_at: string;
  created_at: string;
}

export interface OrderItem {
  id: string;
  product_id: string;
  product_sku_snapshot: string;
  product_name_ru_snapshot: string;
  product_name_kk_snapshot: string;
  unit_snapshot: ProductUnit;
  ordered_qty: string;
  unit_price: string;
  discount_amount: string;
  line_total: string;
  price_source: PriceSource;
}

export interface CustomerOrder {
  id: string;
  tenant_id: string;
  order_number: string;
  customer_id: string;
  customer_location_id: string;
  status: string;
  payment_status: string;
  payment_method: string;
  order_business_date: string;
  production_date: string;
  delivery_date: string;
  preferred_delivery_time: string | null;
  comment: string | null;
  pricing_version: string;
  quote_id: string | null;
  subtotal_amount: string;
  discount_amount: string;
  delivery_fee: string;
  total_amount: string;
  currency: string;
  revision_number: number;
  source: string;
  can_customer_edit: boolean;
  items: OrderItem[];
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PreviousOrderItemPreview {
  product_id: string;
  sku: string;
  name_ru: string;
  name_kk: string;
  qty: string;
  previous_unit_price: string;
  current_unit_price: string | null;
  is_available: boolean;
  price_changed: boolean;
}

export interface PreviousOrderResponse {
  found: boolean;
  order_id: string | null;
  order_number: string | null;
  delivery_date: string | null;
  customer_location_id: string | null;
  payment_method: string | null;
  items: PreviousOrderItemPreview[];
  unavailable_count: number;
  price_changed_count: number;
}
