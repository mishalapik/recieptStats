import type { ConnectionsResponse, ReceiptItemDto, ShoppingListItem } from "../types/api";

export interface MockStore {
  connections: ConnectionsResponse;
  excludedReceiptIds: Set<string>;
  items: ReceiptItemDto[];
  customShoppingItems: ShoppingListItem[];
}

function makeItem(
  id: string,
  receipt_id: string,
  date: string,
  name: string,
  product_key: string,
  category: string,
  quantity: number,
  unit_price: number,
  is_impulsive: boolean,
  unit = "шт"
): ReceiptItemDto {
  const line_total = Math.round(quantity * unit_price * 100) / 100;
  return {
    id,
    receipt_id,
    name,
    product_key,
    quantity,
    quantity_exact: String(quantity),
    unit,
    unit_price,
    line_total,
    unit_price_kopecks: Math.round(unit_price * 100),
    line_total_kopecks: Math.round(line_total * 100),
    merchant: "Пятёрочка",
    purchased_at: date,
    source: "mail",
    category,
    is_impulsive,
  };
}

export const mockStore: MockStore = {
  connections: {
    google: { connected: true, configured: true },
    yandex: { connected: false, configured: true },
  },
  excludedReceiptIds: new Set<string>(["rcp-105"]),
  items: [
    makeItem("itm-1001", "rcp-101", "2026-12-24", "Молоко Домик в деревне 3.2% 1л", "Молоко", "Молочка", 2, 110, false),
    makeItem("itm-1002", "rcp-101", "2026-12-24", "Творог Простоквашино 5% 250г", "Творог", "Молочка", 2, 140, false),
    makeItem("itm-1003", "rcp-101", "2026-12-24", "Филе грудки куриной Петелинка 750г", "Куриное филе", "Мясо и птица", 1, 389, false),
    makeItem("itm-1004", "rcp-101", "2026-12-24", "Хлеб Бородинский нарезка 350г", "Хлеб", "Хлеб и выпечка", 1, 59, false),
    makeItem("itm-1005", "rcp-101", "2026-12-24", "Чипсы Lays Сметана и лук 140г", "Чипсы", "Снеки и напитки", 2, 149, true),
    makeItem("itm-1006", "rcp-101", "2026-12-24", "Энергетик Adrenaline Rush 0.449л", "Энергетики", "Снеки и напитки", 1, 139, true),

    makeItem("itm-1007", "rcp-102", "2026-12-21", "Молоко Простоквашино 2.5% 930мл", "Молоко", "Молочка", 2, 105, false),
    makeItem("itm-1008", "rcp-102", "2026-12-21", "Яйцо куриное С1 Красная цена 10шт", "Яйца", "Яйца и бакалея", 1, 119, false),
    makeItem("itm-1009", "rcp-102", "2026-12-21", "Крупа гречневая Global Village 900г", "Гречка", "Яйца и бакалея", 1, 89, false),
    makeItem("itm-1010", "rcp-102", "2026-12-21", "Шоколад Ritter Sport цельный орех 100г", "Шоколад", "Снеки и напитки", 2, 165, true),
    makeItem("itm-1011", "rcp-102", "2026-12-21", "Булочка с корицей свежая выпечка", "Сладкая выпечка", "Хлеб и выпечка", 2, 65, true),

    makeItem("itm-1012", "rcp-103", "2026-12-18", "Молоко Красная цена 3.2% 900мл", "Молоко", "Молочка", 2, 84, false),
    makeItem("itm-1013", "rcp-103", "2026-12-18", "Творог Савушкин 5% 180г", "Творог", "Молочка", 2, 92, false),
    makeItem("itm-1014", "rcp-103", "2026-12-18", "Филе индейки Индилайт 600г", "Индейка", "Мясо и птица", 1, 369, false),
    makeItem("itm-1015", "rcp-103", "2026-12-18", "Томаты черри Global Village 250г", "Томаты", "Овощи и фрукты", 2, 159, false),
    makeItem("itm-1016", "rcp-103", "2026-12-18", "Напиток Добрый Кола 1л", "Газировка", "Снеки и напитки", 2, 115, true),

    makeItem("itm-1017", "rcp-104", "2026-12-12", "Куриное филе охлаждённое 1кг", "Куриное филе", "Мясо и птица", 1, 419, false),
    makeItem("itm-1018", "rcp-104", "2026-12-12", "Яйцо куриное С1 Окское 10шт", "Яйца", "Яйца и бакалея", 1, 129, false),
    makeItem("itm-1019", "rcp-104", "2026-12-12", "Бананы весовые", "Бананы", "Овощи и фрукты", 1.4, 139, false, "кг"),
    makeItem("itm-1020", "rcp-104", "2026-12-12", "Хлеб пшеничный нарезной", "Хлеб", "Хлеб и выпечка", 1, 49, false),

    makeItem("itm-1021", "rcp-105", "2026-12-05", "Торт Mirel Прага 600г", "Торты", "Хлеб и выпечка", 1, 689, true),
    makeItem("itm-1022", "rcp-105", "2026-12-05", "Сок Rich Яблоко 1л", "Соки", "Снеки и напитки", 2, 169, true),
  ],
  customShoppingItems: [],
};
