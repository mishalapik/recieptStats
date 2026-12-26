import type {
  ConnectionsResponse,
  ImportReceiptsResponse,
  MailProvider,
  ReceiptSummary,
  ShoppingListResponse,
  StatsResponse,
} from "../types/api";

export const BACKEND_BASE_URL = "http://localhost:8000";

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

export async function fetchStats(from?: string, to?: string): Promise<StatsResponse> {
  const qs = new URLSearchParams();
  if (from) qs.set("from", from);
  if (to) qs.set("to", to);
  return requestJson<StatsResponse>(`/api/stats?${qs.toString()}`);
}

export async function patchItemImpulse(
  itemId: number | string,
  isImpulsive: boolean,
  category?: string
): Promise<void> {
  await requestJson(`/api/items/${encodeURIComponent(String(itemId))}`, {
    method: "PATCH",
    body: JSON.stringify({ is_impulsive: isImpulsive, category }),
  });
}

export async function fetchReceipts(): Promise<ReceiptSummary[]> {
  return requestJson<ReceiptSummary[]>("/api/receipts");
}

export async function toggleReceiptExclude(
  receiptId: number | string,
  excluded: boolean
): Promise<void> {
  await requestJson(`/api/receipts/${encodeURIComponent(String(receiptId))}/exclude`, {
    method: "PATCH",
    body: JSON.stringify({ excluded }),
  });
}

export async function fetchShoppingList(
  period: "week" | "month"
): Promise<ShoppingListResponse> {
  return requestJson<ShoppingListResponse>(
    `/api/shopping-list?period=${encodeURIComponent(period)}`
  );
}

export async function toggleShoppingItemExclude(
  id: string,
  excluded: boolean
): Promise<void> {
  await requestJson("/api/shopping-list/exclude", {
    method: "PATCH",
    body: JSON.stringify({ id, excluded }),
  });
}

export async function fetchConnections(): Promise<ConnectionsResponse> {
  return requestJson<ConnectionsResponse>("/api/connections");
}

export async function disconnectProvider(provider: MailProvider): Promise<void> {
  await requestJson(`/api/connections/${provider}`, { method: "DELETE" });
}

export function getOAuthUrl(provider: MailProvider, yandexEmail?: string): string {
  if (provider === "yandex" && yandexEmail) {
    return `${BACKEND_BASE_URL}/auth/yandex?email=${encodeURIComponent(yandexEmail)}`;
  }
  return `${BACKEND_BASE_URL}/auth/${provider}`;
}

export async function syncReceipts(
  provider?: MailProvider
): Promise<ImportReceiptsResponse> {
  return requestJson<ImportReceiptsResponse>("/api/receipts/sync", {
    method: "POST",
    body: JSON.stringify(provider ? { provider } : {}),
  });
}

export async function importFromMail(
  provider: MailProvider,
  from: string,
  to: string
): Promise<ImportReceiptsResponse> {
  return requestJson<ImportReceiptsResponse>("/api/receipts/import", {
    method: "POST",
    body: JSON.stringify({ provider, from, to }),
  });
}

export async function importFromFile(file: File): Promise<ImportReceiptsResponse> {
  const form = new FormData();
  form.append("file", file);
  return requestJson<ImportReceiptsResponse>("/api/receipts/import", {
    method: "POST",
    body: form,
  });
}
