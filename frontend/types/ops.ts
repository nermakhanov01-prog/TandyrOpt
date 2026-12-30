export interface OrderItem {
  id: string;
  product_id: string;
  product_sku_snapshot: string;
  product_name_ru_snapshot: string;
  product_name_kk_snapshot: string;
  unit_snapshot: string;
  ordered_qty: string;
  allocated_qty: string | null;
  unit_price: string;
  line_total: string;
}

export interface AdminOrder {
  id: string;
  order_number: string;
  customer_id: string;
  customer_location_id: string;
  status: string;
  payment_status: string;
  payment_method: string;
  delivery_date: string;
  preferred_delivery_time: string | null;
  comment: string | null;
  subtotal_amount: string;
  discount_amount: string;
  delivery_fee: string;
  total_amount: string;
  revision_number: number;
  requires_credit_approval: boolean;
  credit_warning: string | null;
  shop_name: string;
  phone: string;
  location_address: string | null;
  route_id: string | null;
  is_post_cutoff_modified: boolean;
  cancellation_reason: string | null;
  items: OrderItem[];
}

export interface AdminOrderDetail extends AdminOrder {
  status_history: { id: string; from_status: string | null; to_status: string; reason: string | null; created_at: string }[];
  revisions: { id: string; revision_number: number; reason: string | null; created_at: string }[];
}

export interface Driver { id: string; user_id: string | null; full_name: string; phone: string; vehicle_id: string | null; is_active: boolean }
export interface Vehicle { id: string; plate_number: string; model: string; capacity_kg: string | null }
export interface Route {
  id: string; code: string; name: string; default_driver_id: string | null; default_vehicle_id: string | null;
  stops: { id: string; customer_location_id: string; stop_order: number }[];
}

export interface DispatchOrder {
  dispatch_item_id: string;
  order_id: string;
  order_number: string;
  stop_order: number;
  order_status: string;
  customer_id: string;
  shop_name: string;
  phone: string;
  address: string;
  total_amount: string;
  delivery_id: string | null;
  delivery_status: string | null;
  delivered_total: string | null;
  payment_method: string;
  preferred_delivery_time: string | null;
  comment: string | null;
  latitude: string | null;
  longitude: string | null;
  items: { order_item_id: string; name_ru: string; name_kk?: string; unit?: string; ordered_qty: string; allocated_qty: string | null; unit_price: string }[];
}

export interface Dispatch {
  id: string;
  dispatch_number: string;
  delivery_date: string;
  route_id: string | null;
  driver_id: string;
  driver_name: string;
  status: string;
  orders: DispatchOrder[];
}

export interface Delivery {
  id: string;
  order_id: string;
  order_number: string | null;
  customer_id: string | null;
  shop_name: string | null;
  delivery_date: string | null;
  status: string;
  delivered_total: string;
  items: { id: string; product_name: string | null; delivered_qty: string; returnable_qty: string | null; unit_price_snapshot: string }[];
}

export interface CashCollection {
  id: string; driver_id: string; customer_id: string; order_id: string | null; payment_id: string;
  amount: string; status: string; collected_at: string;
}

export interface Staff { user_id: string; email: string; full_name: string; role: string; is_active: boolean }
