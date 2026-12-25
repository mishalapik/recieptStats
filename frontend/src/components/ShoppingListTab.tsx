import { FormEvent, useCallback, useEffect, useState } from "react";
import { fetchShoppingList, toggleShoppingItemExclude } from "../api/client";
import type { ShoppingListItem } from "../types/api";

const CUSTOM_ITEMS_KEY = "recieptstats_custom_shopping_items";

function loadCustomItems(): ShoppingListItem[] {
  try {
    const raw = window.localStorage.getItem(CUSTOM_ITEMS_KEY);
    return raw ? (JSON.parse(raw) as ShoppingListItem[]) : [];
  } catch {
    return [];
  }
}

function saveCustomItems(items: ShoppingListItem[]): void {
  try {
    window.localStorage.setItem(CUSTOM_ITEMS_KEY, JSON.stringify(items));
  } catch {
    // ignore storage errors
  }
}

interface ShoppingListTabProps {
  onToast: (msg: string) => void;
  refreshSignal: number;
}

function fmtRub(val: number): string {
  return `${Math.round(val).toLocaleString("ru-RU")} ₽`;
}

export function ShoppingListTab({ onToast, refreshSignal }: ShoppingListTabProps) {
  const [period, setPeriod] = useState<"week" | "month">("week");
  const [items, setItems] = useState<ShoppingListItem[]>([]);
  const [excludedItems, setExcludedItems] = useState<ShoppingListItem[]>([]);
  const [showExcluded, setShowExcluded] = useState(false);
  const [customItems, setCustomItems] = useState<ShoppingListItem[]>(() => loadCustomItems());
  const [newName, setNewName] = useState("");
  const [newQty, setNewQty] = useState(1);
  const [newPrice, setNewPrice] = useState("");

  const loadList = useCallback(async () => {
    try {
      const res = await fetchShoppingList(period);
      setItems([...res.items, ...customItems]);
      setExcludedItems(res.excluded_items ?? []);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка загрузки списка");
    }
  }, [period, customItems, onToast]);

  useEffect(() => {
    void loadList();
  }, [loadList, refreshSignal]);

  const toggleChecked = (idx: number) => {
    setItems((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, checked: !item.checked } : item))
    );
  };

  const changeQty = (idx: number, delta: number) => {
    setItems((prev) =>
      prev.map((item, i) => {
        if (i !== idx) return item;
        if (item.unit === "кг") {
          const next = Math.round(Math.max(0.1, item.avg_qty + delta * 0.1) * 10) / 10;
          return { ...item, avg_qty: next };
        }
        return { ...item, avg_qty: Math.max(1, item.avg_qty + delta) };
      })
    );
  };

  const handleRemoveOrExclude = async (item: ShoppingListItem) => {
    if (item.id.startsWith("custom-")) {
      const nextCustom = customItems.filter((c) => c.id !== item.id);
      setCustomItems(nextCustom);
      saveCustomItems(nextCustom);
      onToast("Товар удалён из списка");
      return;
    }
    await toggleShoppingItemExclude(item.id, true);
    onToast(`«${item.name}» исключён из списка`);
    await loadList();
  };

  const handleRestore = async (item: ShoppingListItem) => {
    await toggleShoppingItemExclude(item.id, false);
    onToast(`«${item.name}» возвращён в список`);
    await loadList();
  };

  const handleAdd = (e: FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    const unitPrice = Math.max(0, Number(newPrice) || 100);
    const created: ShoppingListItem = {
      id: `custom-${Date.now()}`,
      name,
      unit: "шт",
      avg_qty: Math.max(1, newQty),
      unit_price: unitPrice,
      est_price: Math.max(1, newQty) * unitPrice,
      occurrences: 0,
      checked: false,
    };
    const nextCustom = [...customItems, created];
    setCustomItems(nextCustom);
    saveCustomItems(nextCustom);
    setNewName("");
    setNewQty(1);
    setNewPrice("");
    onToast("Товар добавлен в список покупок");
  };

  const totalBudget = items.reduce((sum, item) => sum + item.avg_qty * item.unit_price, 0);

  return (
    <section>
      <div className="section-toolbar">
        <div className="segmented" role="group" aria-label="Период списка покупок">
          {(["week", "month"] as const).map((p) => (
            <button
              key={p}
              type="button"
              className={`seg-btn ${period === p ? "active" : ""}`}
              onClick={() => setPeriod(p)}
            >
              {p === "week" ? "На неделю" : "На месяц"}
            </button>
          ))}
        </div>

        <div className="budget-summary">
          <span className="metric-label">Прогноз корзины:</span>
          <strong className="budget-total tabular">~{fmtRub(totalBudget)}</strong>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h2 className="panel-title">Регулярные нужные товары</h2>
            <p className="panel-subtitle">
              Сформировано на основе товаров с отметкой «Нужное», купленных 2 и более раз за историю
            </p>
          </div>
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={() => setItems((prev) => prev.map((i) => ({ ...i, checked: false })))}
          >
            Сбросить отметки
          </button>
        </div>

        {items.length === 0 ? (
          <div className="empty-state">Регулярных нужных товаров пока нет.</div>
        ) : (
          <div className="ledger-list">
            {items.map((item, idx) => (
              <div key={item.id} className={`shopping-row ${item.checked ? "checked" : ""}`}>
                <label className="shopping-left">
                  <input
                    type="checkbox"
                    className="shopping-check"
                    checked={item.checked}
                    onChange={() => toggleChecked(idx)}
                  />
                  <div>
                    <span className="shopping-name row-title">{item.name}</span>
                    <div className="row-sub tabular">
                      {item.occurrences > 0
                        ? `Куплено в ${item.occurrences} чеках`
                        : "Добавлено вручную"}{" "}
                      · ~{fmtRub(item.unit_price)}/{item.unit || "шт"}
                    </div>
                  </div>
                </label>
                <div className="ledger-right">
                  <div className="stepper">
                    <button type="button" onClick={() => changeQty(idx, -1)}>
                      −
                    </button>
                    <span>{item.avg_qty}</span>
                    <button type="button" onClick={() => changeQty(idx, 1)}>
                      +
                    </button>
                  </div>
                  <span className="row-amount tabular">
                    ~{fmtRub(item.avg_qty * item.unit_price)}
                  </span>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    title="Убрать из списка"
                    onClick={() => void handleRemoveOrExclude(item)}
                  >
                    ×
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <form className="add-item-form" onSubmit={handleAdd}>
          <input
            type="text"
            className="input-hairline"
            placeholder="+ Добавить свой товар (например, Масло сливочное)"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            required
          />
          <input
            type="number"
            className="input-hairline"
            min={1}
            value={newQty}
            onChange={(e) => setNewQty(Math.max(1, Number(e.target.value) || 1))}
            aria-label="Количество"
          />
          <input
            type="number"
            className="input-hairline"
            min={0}
            placeholder="Цена ₽"
            value={newPrice}
            onChange={(e) => setNewPrice(e.target.value)}
            aria-label="Ориентировочная цена"
          />
          <button type="submit" className="btn btn-primary">
            Добавить
          </button>
        </form>
      </div>

      {excludedItems.length > 0 && (
        <div className="panel">
          <div
            className="ledger-row-main"
            onClick={() => setShowExcluded((prev) => !prev)}
            style={{ padding: "2px 0" }}
          >
            <div className="ledger-left">
              <span className="chevron">{showExcluded ? "▾" : "▸"}</span>
              <span className="panel-title">
                Исключено из списка ({excludedItems.length})
              </span>
            </div>
          </div>

          {showExcluded && (
            <div className="ledger-list" style={{ marginTop: 10 }}>
              {excludedItems.map((item) => (
                <div key={item.id} className="shopping-row">
                  <div className="shopping-left">
                    <div>
                      <span className="row-title">{item.name}</span>
                      <div className="row-sub tabular">
                        {typeof item.unit_price === "number" && Number.isFinite(item.unit_price)
                          ? `~${fmtRub(item.unit_price)}/${item.unit || "шт"}`
                          : `Скрыто из автосписка · ${item.unit || "шт"}`}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() => void handleRestore(item)}
                  >
                    Вернуть
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
