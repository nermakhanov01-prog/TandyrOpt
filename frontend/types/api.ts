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
