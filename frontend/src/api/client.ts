import { mockStore } from "../data/mockData";
import type {
  CategoryStats,
  ConnectionsResponse,
  DailySpendingPoint,
  ImportReceiptsResponse,
  ItemsResponse,
  MailProvider,
  ProductGroup,
  ReceiptItemDto,
  ReceiptSummary,
  ShoppingListItem,
  ShoppingListResponse,
  StatsResponse,
} from "../types/api";

export const BACKEND_BASE_URL = "http://localhost:8000";
const MOCK_STORAGE_KEY = "recieptstats_mock_mode";

let useMockMode = (() => {
  try {
    return window.localStorage.getItem(MOCK_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
})();

export function isMockMode(): boolean {
  return useMockMode;
}

export function setMockMode(flag: boolean): void {
  useMockMode = flag;
  try {
    window.localStorage.setItem(MOCK_STORAGE_KEY, String(flag));
  } catch {
    // ignore storage errors
  }
}

async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const isForm = options.body instanceof FormData;
  const resp = await fetch(`${BACKEND_BASE_URL}${path}`, {
    ...options,
    headers: {
      ...(isForm ? {} : { "Content-Type": "application/json" }),
      ...(options.headers || {}),
    },
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`HTTP ${resp.status}: ${text}`);
  }
  return (await resp.json()) as T;
}

/**
 * Простая клиентская классификация по умолчанию, если бэкенд parser-db
 * вернул category = null / is_impulsive = null (до подключения модуля аналитики).
 */
function inferCategory(item: ReceiptItemDto): string {
  if (item.category) return item.category;
  const lower = item.name.toLowerCase();
  if (/молок|творог|кефир|йогурт|сыр|сметан/.test(lower)) return "Молочка";
  if (/курин|филе|индейк|говяд|свин|мяс/.test(lower)) return "Мясо и птица";
  if (/хлеб|батон|булоч|круассан|торт/.test(lower)) return "Хлеб и выпечка";
  if (/чипс|кола|энергет|шоколад|сок|газир/.test(lower)) return "Снеки и напитки";
  if (/яйц|греч|рис|макарон/.test(lower)) return "Яйца и бакалея";
  if (/томат|огур|банан|яблок|картоф/.test(lower)) return "Овощи и фрукты";
  return "Прочее";
}

function inferImpulse(item: ReceiptItemDto): boolean {
  if (item.is_impulsive !== null) return item.is_impulsive;
  const lower = item.name.toLowerCase();
  return /чипс|кола|энергет|шоколад|торт|булоч|круассан|газир/.test(lower);
}

const localExcludedShoppingIds = new Set<string>();

function aggregateStatsFromItems(
  rawItems: ReceiptItemDto[],
  from?: string,
  to?: string
): StatsResponse {
  const activeItems = rawItems.filter((item) => {
    const rid = String(item.receipt_id);
    if (mockStore.excludedReceiptIds.has(rid)) return false;
    const d = item.purchased_at.slice(0, 10);
    if (from && d < from) return false;
    if (to && d > to) return false;
    return true;
  });

  let total = 0;
  let neededSum = 0;
  let impulsiveSum = 0;
  const receiptIds = new Set<string>();
  const dailyMap = new Map<string, DailySpendingPoint>();
  const topMap = new Map<string, number>();
  const catMap = new Map<
    string,
    {
      category: string;
      total: number;
      needed_sum: number;
      impulsive_sum: number;
      groups: Map<string, ProductGroup>;
    }
  >();

  for (const raw of activeItems) {
    const item: ReceiptItemDto = {
      ...raw,
      category: inferCategory(raw),
      is_impulsive: inferImpulse(raw),
    };
    const dateKey = item.purchased_at.slice(0, 10);
    receiptIds.add(String(item.receipt_id));

    total += item.line_total;
    if (item.is_impulsive) impulsiveSum += item.line_total;
    else neededSum += item.line_total;

    const day = dailyMap.get(dateKey) ?? {
      date: dateKey,
      total: 0,
      items_count: 0,
      needed_total: 0,
      needed_count: 0,
      impulsive_total: 0,
      impulsive_count: 0,
    };
    day.total += item.line_total;
    day.items_count += 1;
    if (item.is_impulsive) {
      day.impulsive_total = (day.impulsive_total ?? 0) + item.line_total;
      day.impulsive_count = (day.impulsive_count ?? 0) + 1;
    } else {
      day.needed_total = (day.needed_total ?? 0) + item.line_total;
      day.needed_count = (day.needed_count ?? 0) + 1;
    }
    dailyMap.set(dateKey, day);

    const groupKey = item.product_key || item.name;
    topMap.set(groupKey, (topMap.get(groupKey) ?? 0) + item.line_total);

    const catName = item.category ?? "Прочее";
    const cat = catMap.get(catName) ?? {
      category: catName,
      total: 0,
      needed_sum: 0,
      impulsive_sum: 0,
      groups: new Map<string, ProductGroup>(),
    };
    cat.total += item.line_total;
    if (item.is_impulsive) cat.impulsive_sum += item.line_total;
    else cat.needed_sum += item.line_total;

    const grp = cat.groups.get(groupKey) ?? {
      product_key: groupKey,
      unit: item.unit || "шт",
      total_sum: 0,
      total_qty: 0,
      variants: [],
    };
    grp.total_sum += item.line_total;
    grp.total_qty = Math.round((grp.total_qty + item.quantity) * 100) / 100;
    grp.variants.push(item);
    cat.groups.set(groupKey, grp);

    catMap.set(catName, cat);
  }

  const by_category: CategoryStats[] = Array.from(catMap.values())
    .map((c) => ({
      category: c.category,
      total: Math.round(c.total),
      needed_sum: Math.round(c.needed_sum),
      impulsive_sum: Math.round(c.impulsive_sum),
      groups: Array.from(c.groups.values()).sort((a, b) => b.total_sum - a.total_sum),
    }))
    .sort((a, b) => b.total - a.total);

  const top_products = Array.from(topMap.entries())
    .map(([name, sum]) => ({ name, sum: Math.round(sum) }))
    .sort((a, b) => b.sum - a.sum)
    .slice(0, 10);

  const daily_spending = Array.from(dailyMap.values()).sort((a, b) =>
    a.date.localeCompare(b.date)
  );

  return {
    total: Math.round(total),
    receipts_count: receiptIds.size,
    items_count: activeItems.length,
    needed_sum: Math.round(neededSum),
    impulsive_sum: Math.round(impulsiveSum),
    top_products,
    daily_spending,
    by_category,
  };
}

/**
 * 1. GET /api/items (реализовано в parser-db) + GET /api/stats (модуль аналитики)
 */
export async function fetchStats(from?: string, to?: string): Promise<StatsResponse> {
  if (!useMockMode) {
    const qs = new URLSearchParams();
    if (from) qs.set("from", from);
    if (to) qs.set("to", to);

    try {
      return await requestJson<StatsResponse>(`/api/stats?${qs.toString()}`);
    } catch {
      // Если /api/stats ещё не добавлен на бэкенде, забираем сырые позиции из parser-db GET /api/items
      const itemsRes = await requestJson<ItemsResponse>(`/api/items?${qs.toString()}`);
      return aggregateStatsFromItems(itemsRes.items, from, to);
    }
  }
  return aggregateStatsFromItems(mockStore.items, from, to);
}

/**
 * 2. PATCH /api/items/{id} (заглушка до добавления в аналитику)
 */
export async function patchItemImpulse(
  itemId: number | string,
  isImpulsive: boolean,
  category?: string
): Promise<void> {
  if (!useMockMode) {
    try {
      await requestJson(`/api/items/${encodeURIComponent(String(itemId))}`, {
        method: "PATCH",
        body: JSON.stringify({ is_impulsive: isImpulsive, category }),
      });
      return;
    } catch (err) {
      console.warn("PATCH /api/items/{id} пока не реализован на бэкенде:", err);
    }
  }

  const found = mockStore.items.find((i) => String(i.id) === String(itemId));
  if (found) {
    found.is_impulsive = isImpulsive;
    if (category) found.category = category;
  }
}

/**
 * 3. Список чеков — собирается из GET /api/items (или GET /api/receipts когда появится)
 */
export async function fetchReceipts(): Promise<ReceiptSummary[]> {
  let items = mockStore.items;

  if (!useMockMode) {
    try {
      return await requestJson<ReceiptSummary[]>("/api/receipts");
    } catch {
      const res = await requestJson<ItemsResponse>("/api/items");
      items = res.items;
    }
  }

  const map = new Map<string, ReceiptSummary>();
  for (const raw of items) {
    const rid = String(raw.receipt_id);
    const existing = map.get(rid) ?? {
      id: raw.receipt_id,
      date: raw.purchased_at.slice(0, 10),
      merchant: raw.merchant || "Пятёрочка",
      source: raw.source,
      total: 0,
      items_count: 0,
      excluded: mockStore.excludedReceiptIds.has(rid),
      items: [],
    };
    const item: ReceiptItemDto = {
      ...raw,
      category: inferCategory(raw),
      is_impulsive: inferImpulse(raw),
    };
    existing.total = Math.round(existing.total + item.line_total);
    existing.items_count += 1;
    existing.items.push(item);
    map.set(rid, existing);
  }

  return Array.from(map.values()).sort((a, b) => b.date.localeCompare(a.date));
}

/**
 * 4. [ЗАГЛУШКА] Исключение чека из статистики (PATCH /api/receipts/{id}/exclude)
 */
export async function toggleReceiptExclude(
  receiptId: number | string,
  excluded: boolean
): Promise<void> {
  if (!useMockMode) {
    try {
      await requestJson(`/api/receipts/${encodeURIComponent(String(receiptId))}/exclude`, {
        method: "PATCH",
        body: JSON.stringify({ excluded }),
      });
      return;
    } catch (err) {
      console.warn("PATCH /api/receipts/{id}/exclude пока не реализован на бэкенде:", err);
    }
  }

  const key = String(receiptId);
  if (excluded) mockStore.excludedReceiptIds.add(key);
  else mockStore.excludedReceiptIds.delete(key);
}

/**
 * 5. GET /api/shopping-list?period=week|month
 */
export async function fetchShoppingList(
  period: "week" | "month"
): Promise<ShoppingListResponse> {
  let sourceItems: ReceiptItemDto[] = mockStore.items;

  if (!useMockMode) {
    try {
      return await requestJson<ShoppingListResponse>(
        `/api/shopping-list?period=${encodeURIComponent(period)}`
      );
    } catch {
      // Фолбэк на клиентский расчёт по реальным данным GET /api/items
      const itemsRes = await requestJson<ItemsResponse>("/api/items");
      sourceItems = itemsRes.items;
    }
  }

  const factor = period === "month" ? 4 : 1;
  const agg = new Map<string, { occurrences: number; qty: number; sum: number; unit: string }>();

  for (const item of sourceItems) {
    if (mockStore.excludedReceiptIds.has(String(item.receipt_id))) continue;
    if (inferImpulse(item)) continue;
    const key = item.product_key || item.name;
    const entry = agg.get(key) ?? {
      occurrences: 0,
      qty: 0,
      sum: 0,
      unit: item.unit || "шт",
    };
    entry.occurrences += 1;
    entry.qty += item.quantity;
    entry.sum += item.line_total;
    agg.set(key, entry);
  }

  const allItems: ShoppingListItem[] = Array.from(agg.entries())
    .filter(([, v]) => v.occurrences >= 2)
    .map(([name, v]) => {
      const avgWeeklyQty = Math.max(1, Math.round(v.qty / 3));
      const unitPrice = Math.round(v.sum / v.qty);
      const avg_qty = avgWeeklyQty * factor;
      return {
        id: `shop-${name}`,
        name,
        unit: v.unit,
        avg_qty,
        unit_price: unitPrice,
        est_price: avg_qty * unitPrice,
        occurrences: v.occurrences,
        checked: false,
      };
    });

  const items = allItems.filter((i) => !localExcludedShoppingIds.has(i.id));
  const excluded_items = allItems.filter((i) => localExcludedShoppingIds.has(i.id));
  const estimated_total = items.reduce((s, i) => s + i.avg_qty * i.unit_price, 0);
  return { period, estimated_total, items, excluded_items };
}

export async function toggleShoppingItemExclude(
  id: string,
  excluded: boolean
): Promise<void> {
  if (!useMockMode) {
    try {
      await requestJson("/api/shopping-list/exclude", {
        method: "PATCH",
        body: JSON.stringify({ id, excluded }),
      });
      return;
    } catch (err) {
      console.warn("PATCH /api/shopping-list/exclude fallback:", err);
    }
  }
  if (excluded) localExcludedShoppingIds.add(id);
  else localExcludedShoppingIds.delete(id);
}

/**
 * 6. GET /api/connections и DELETE /api/connections/{provider} (реализовано в parser-db)
 */
export async function fetchConnections(): Promise<ConnectionsResponse> {
  if (!useMockMode) {
    return requestJson<ConnectionsResponse>("/api/connections");
  }
  return mockStore.connections;
}

export async function disconnectProvider(provider: MailProvider): Promise<void> {
  if (!useMockMode) {
    await requestJson(`/api/connections/${provider}`, { method: "DELETE" });
    return;
  }
  mockStore.connections[provider].connected = false;
}

export function getOAuthUrl(provider: MailProvider, yandexEmail?: string): string {
  if (provider === "yandex" && yandexEmail) {
    return `${BACKEND_BASE_URL}/auth/yandex?email=${encodeURIComponent(yandexEmail)}`;
  }
  return `${BACKEND_BASE_URL}/auth/${provider}`;
}

/**
 * 7. POST /api/receipts/import (реализовано в parser-db: JSON по почте или multipart с полем file)
 */
export async function importFromMail(
  provider: MailProvider,
  from: string,
  to: string
): Promise<ImportReceiptsResponse> {
  if (!useMockMode) {
    return requestJson<ImportReceiptsResponse>("/api/receipts/import", {
      method: "POST",
      body: JSON.stringify({ provider, from, to }),
    });
  }

  const rid = `rcp-${Date.now()}`;
  mockStore.items.unshift(
    {
      id: `itm-${Date.now()}-1`,
      receipt_id: rid,
      name: "Молоко ЭкоНива 3.2% 1л",
      product_key: "Молоко",
      quantity: 1,
      quantity_exact: "1",
      unit: "шт",
      unit_price: 115,
      line_total: 115,
      unit_price_kopecks: 11500,
      line_total_kopecks: 11500,
      merchant: "Пятёрочка",
      purchased_at: "2026-12-25",
      source: "mail",
      category: "Молочка",
      is_impulsive: false,
    },
    {
      id: `itm-${Date.now()}-2`,
      receipt_id: rid,
      name: "Круассан с шоколадом 70г",
      product_key: "Сладкая выпечка",
      quantity: 2,
      quantity_exact: "2",
      unit: "шт",
      unit_price: 55,
      line_total: 110,
      unit_price_kopecks: 5500,
      line_total_kopecks: 11000,
      merchant: "Пятёрочка",
      purchased_at: "2026-12-25",
      source: "mail",
      category: "Хлеб и выпечка",
      is_impulsive: true,
    }
  );
  return { scanned: 1, added: 1, duplicates: 0, outside_period: 0, errors: [], partial: false };
}

export async function importFromFile(file?: File): Promise<ImportReceiptsResponse> {
  if (!useMockMode && file) {
    const form = new FormData();
    form.append("file", file);
    return requestJson<ImportReceiptsResponse>("/api/receipts/import", {
      method: "POST",
      body: form,
    });
  }

  const rid = `rcp-${Date.now()}`;
  mockStore.items.unshift({
    id: `itm-${Date.now()}-f`,
    receipt_id: rid,
    name: file ? `Товар из ${file.name}` : "Сыр Российский 200г",
    product_key: "Сыр",
    quantity: 1,
    quantity_exact: "1",
    unit: "шт",
    unit_price: 189,
    line_total: 189,
    unit_price_kopecks: 18900,
    line_total_kopecks: 18900,
    merchant: "Пятёрочка",
    purchased_at: "2026-12-25",
    source: "file",
    category: "Молочка",
    is_impulsive: false,
  });
  return { scanned: 1, added: 1, duplicates: 0, outside_period: 0, errors: [], partial: false };
}
