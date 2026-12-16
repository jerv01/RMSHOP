import type { OrderItem, OrderStatusCode } from "@/features/orders/types";

export interface AdminOrderCustomer {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  full_name: string;
}
export interface AdminOrderSummary {
  order_number: string;
  customer: AdminOrderCustomer;
  created_at: string;
  total: string;
  status: OrderStatusCode;
  status_label: string;
}
export interface AdminOrdersPage {
  count: number;
  next: string | null;
  previous: string | null;
  results: AdminOrderSummary[];
  message: string | null;
}
export interface AdminOrderHistoryEntry {
  id: number;
  from_status: OrderStatusCode | "";
  from_status_label: string;
  to_status: OrderStatusCode;
  to_status_label: string;
  is_automatic: boolean;
  note: string;
  created_at: string;
  origin: "Sistema" | "Cliente" | "Administrador";
}
export interface AdminOrderDetail extends AdminOrderSummary {
  municipality: string;
  address_line: string;
  recipient_name: string;
  phone: string;
  subtotal: string;
  shipping_cost: string;
  payment_expires_at: string;
  updated_at: string;
  items: OrderItem[];
  status_history: AdminOrderHistoryEntry[];
}
export type ManualOrderStatus = "in_preparation" | "shipped" | "delivered";
