export type MailProvider = "google" | "yandex";

export interface ProviderStatus {
  connected: boolean;
  configured: boolean;
  last_synced_at?: string | null;
}

export type ConnectionsResponse = Record<MailProvider, ProviderStatus>;

/**
 * Позиция чека в формате ветки parser-db (GET /api/items)
 */
export interface ReceiptItemDto {
  id: number | string;
  receipt_id: number | string;
  name: string;
  product_key: string;
  quantity: number;
  quantity_exact: string;
  unit: string;
  unit_price: number;
  line_total: number;
  unit_price_kopecks: number;
  line_total_kopecks: number;
  merchant: string;
  purchased_at: string; // YYYY-MM-DD или ISO-строка
  source: "mail" | "file" | string;
  category: string | null;
  is_impulsive: boolean | null;
}

export interface ItemsResponse {
  items: ReceiptItemDto[];
  total_items: number;
}

/**
 * Ответ POST /api/receipts/import (ветка parser-db)
 */
export interface ImportReceiptsResponse {
  scanned: number;
  added: number;
  duplicates: number;
  outside_period: number;
  errors: string[];
  partial: boolean;
}

/**
 * Агрегированный базовый товар (например, «Молоко» объединяет разные марки)
 */
export interface ProductGroup {
  product_key: string;
  unit: string;
  total_sum: number;
  total_qty: number;
  variants: ReceiptItemDto[];
}

export interface CategoryStats {
  category: string;
  total: number;
  needed_sum: number;
  impulsive_sum: number;
  groups: ProductGroup[];
}

export interface DailySpendingPoint {
  date: string;
  total: number;
  items_count: number;
  needed_total?: number;
  needed_count?: number;
  impulsive_total?: number;
  impulsive_count?: number;
}

export interface StatsResponse {
  total: number;
  receipts_count: number;
  items_count: number;
  needed_sum: number;
  impulsive_sum: number;
  top_products: Array<{ name: string; sum: number }>;
  daily_spending: DailySpendingPoint[];
  by_category: CategoryStats[];
}

export interface ReceiptSummary {
  id: number | string;
  date: string;
  merchant: string;
  source: string;
  total: number;
  items_count: number;
  excluded: boolean;
  items: ReceiptItemDto[];
}

export interface ShoppingListItem {
  id: string;
  name: string;
  unit: string;
  avg_qty: number;
  unit_price: number;
  est_price: number;
  occurrences: number;
  checked: boolean;
}

export interface ShoppingListResponse {
  period: "week" | "month";
  estimated_total: number;
  items: ShoppingListItem[];
  excluded_items?: ShoppingListItem[];
}
