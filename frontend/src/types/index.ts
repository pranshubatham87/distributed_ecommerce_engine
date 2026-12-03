export type UserRole = 'guest' | 'customer' | 'vendor' | 'admin';

export interface Product {
  id: number;
  vendor_id: number;
  category_id?: number | null;
  sku: string;
  name: string;
  description: string;
  price_cents: number;
  is_flagged?: boolean;
  version: number;
  stock?: number;
  routed_node?: string;
}

export interface CartItem {
  id: number;
  product_id: number;
  product_name: string;
  unit_price_cents: number;
  quantity: number;
  line_total_cents: number;
}

export interface Order {
  id: number;
  global_order_uid: string;
  customer_id: number;
  shard_id: string;
  status: string;
  total_cents: number;
  idempotency_key: string;
  routed_node: string;
  created_at: string;
  items: Array<{
    id: number;
    product_id: number;
    vendor_id: number;
    product_name: string;
    quantity: number;
    unit_price_cents: number;
    fulfilment_status: string;
  }>;
}

export interface ReplicaTelemetry {
  replica_id: string;
  healthy: boolean;
  lag_bytes: number;
  lag_seconds: number;
  eligible: boolean;
}
