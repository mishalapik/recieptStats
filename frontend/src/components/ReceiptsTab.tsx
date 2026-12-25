import { useCallback, useEffect, useState } from "react";
import { fetchReceipts, toggleReceiptExclude } from "../api/client";
import type { ReceiptSummary } from "../types/api";

type ReceiptFilter = "all" | "included" | "excluded";

interface ReceiptsTabProps {
  onToast: (msg: string) => void;
  refreshSignal: number;
}

function fmtRub(val: number): string {
  return `${Math.round(val).toLocaleString("ru-RU")} ₽`;
}

interface ReceiptDetailsProps {
  receipt: ReceiptSummary;
  onToggleExclude: (r: ReceiptSummary) => void;
}

function ReceiptDetails({ receipt, onToggleExclude }: ReceiptDetailsProps) {
  return (
    <>
      <div className="receipt-paper-head">
        <div>
          <h3 className="panel-title">{receipt.merchant}</h3>
          <p className="panel-subtitle tabular">
            {receipt.date} · ID чека: {String(receipt.id)}
          </p>
        </div>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          onClick={() => onToggleExclude(receipt)}
        >
          {receipt.excluded ? "Вернуть в статистику" : "Исключить из статистики"}
        </button>
      </div>

      <table className="receipt-items-table">
        <thead>
          <tr>
            <th>Товар</th>
            <th className="num">Кол-во</th>
            <th className="num">Сумма</th>
          </tr>
        </thead>
        <tbody>
          {receipt.items.map((item) => (
            <tr key={String(item.id)}>
              <td>
                <div>{item.name}</div>
                <div className="row-sub">
                  {item.category ?? "Прочее"} ·{" "}
                  {item.is_impulsive ? "Импульсивное" : "Нужное"}
                </div>
              </td>
              <td className="num tabular">
                {item.quantity_exact} {item.unit}
              </td>
              <td className="num tabular">{fmtRub(item.line_total)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="receipt-paper-foot">
        <span className="metric-label">Итого по чеку</span>
        <strong className="metric-value-sm tabular">{fmtRub(receipt.total)}</strong>
      </div>
    </>
  );
}

export function ReceiptsTab({ onToast, refreshSignal }: ReceiptsTabProps) {
  const [receipts, setReceipts] = useState<ReceiptSummary[]>([]);
  const [filter, setFilter] = useState<ReceiptFilter>("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | number | null>(null);

  const loadReceipts = useCallback(async () => {
    try {
      const list = await fetchReceipts();
      setReceipts(list);
      setSelectedId((prev) => prev ?? list[0]?.id ?? null);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка загрузки чеков");
    }
  }, [onToast]);

  useEffect(() => {
    void loadReceipts();
  }, [loadReceipts, refreshSignal]);

  const filtered = receipts.filter((r) => {
    if (filter === "included" && r.excluded) return false;
    if (filter === "excluded" && !r.excluded) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    const hay = [r.date, r.merchant, String(r.total), ...r.items.map((i) => i.name)]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  });

  const selected = receipts.find((r) => String(r.id) === String(selectedId)) ?? null;

  const handleToggleExclude = async (r: ReceiptSummary) => {
    const nextExcluded = !r.excluded;
    await toggleReceiptExclude(r.id, nextExcluded);
    onToast(nextExcluded ? "Чек исключён из статистики" : "Чек возвращён в статистику");
    await loadReceipts();
  };

  return (
    <section>
      <div className="section-toolbar">
        <div className="search-wrap">
          <input
            type="search"
            className="input-hairline search-input"
            placeholder="Поиск по дате, товару или сумме..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="segmented" role="group" aria-label="Статус чеков">
          {(
            [
              ["all", "Все"],
              ["included", "В статистике"],
              ["excluded", "Исключены"],
            ] as const
          ).map(([key, text]) => (
            <button
              key={key}
              type="button"
              className={`seg-btn ${filter === key ? "active" : ""}`}
              onClick={() => setFilter(key)}
            >
              {text}
            </button>
          ))}
        </div>
      </div>

      <div className="receipts-layout">
        <div className="panel">
          <div className="panel-head">
            <h2 className="panel-title">История чеков</h2>
            <span className="mono-tag">{filtered.length} чеков</span>
          </div>

          {filtered.length === 0 ? (
            <div className="empty-state">Чеки не найдены.</div>
          ) : (
            <div className="ledger-list">
              {filtered.map((r) => {
                const isSelected = String(r.id) === String(selectedId);
                return (
                  <div
                    key={String(r.id)}
                    className={`ledger-row ${isSelected ? "receipt-row-selected" : ""}`}
                  >
                    <div
                      className="ledger-row-main"
                      onClick={() => setSelectedId(isSelected ? null : r.id)}
                    >
                      <div className="ledger-left">
                        <div>
                          <div className="row-title">
                            <span className="tabular">{r.date}</span> · {r.merchant}
                          </div>
                          <div className="row-sub">
                            Источник: {r.source} · {r.items_count} поз.
                          </div>
                        </div>
                      </div>
                      <div className="ledger-right">
                        <span className={`receipt-status-badge ${r.excluded ? "excluded" : ""}`}>
                          {r.excluded ? "Исключён" : "В статистике"}
                        </span>
                        <span className="row-amount tabular">{fmtRub(r.total)}</span>
                      </div>
                    </div>

                    {isSelected && (
                      <div className="receipt-inline-detail">
                        <ReceiptDetails
                          receipt={r}
                          onToggleExclude={(rec) => void handleToggleExclude(rec)}
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <aside className="panel receipt-detail-panel">
          {!selected ? (
            <div className="empty-state">Выберите чек слева, чтобы увидеть детали.</div>
          ) : (
            <ReceiptDetails
              receipt={selected}
              onToggleExclude={(rec) => void handleToggleExclude(rec)}
            />
          )}
        </aside>
      </div>
    </section>
  );
}
