import { useCallback, useEffect, useState } from "react";
import { fetchStats, patchItemImpulse } from "../api/client";
import type { StatsResponse } from "../types/api";
import { DailyChart } from "./DailyChart";

type PeriodMode = "week" | "month" | "all" | "custom";
type ImpulseFilter = "all" | "needed" | "impulsive";

interface DashboardTabProps {
  onToast: (msg: string) => void;
  refreshSignal: number;
}

function fmtRub(val: number): string {
  return `${Math.round(val).toLocaleString("ru-RU")} ₽`;
}

export function DashboardTab({ onToast, refreshSignal }: DashboardTabProps) {
  const [period, setPeriod] = useState<PeriodMode>("all");
  const [dateFrom, setDateFrom] = useState("2026-12-01");
  const [dateTo, setDateTo] = useState("2026-12-31");
  const [impulseFilter, setImpulseFilter] = useState<ImpulseFilter>("all");
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [expandedCats, setExpandedCats] = useState<Set<string>>(() => new Set(["Молочка"]));
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(
    () => new Set(["Молочка::Молоко"])
  );

  const getRange = useCallback(() => {
    if (period === "all") {
      return { from: undefined, to: undefined, label: "За всё время" };
    }
    if (period === "week") {
      return { from: "2026-12-18", to: "2026-12-25", label: "За неделю (18–25 дек)" };
    }
    if (period === "month") {
      return { from: "2026-12-01", to: "2026-12-31", label: "За декабрь 2026" };
    }
    return { from: dateFrom, to: dateTo, label: `${dateFrom} — ${dateTo}` };
  }, [period, dateFrom, dateTo]);

  const loadStats = useCallback(async () => {
    const { from, to } = getRange();
    try {
      const data = await fetchStats(from, to);
      setStats(data);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка загрузки статистики");
    }
  }, [getRange, onToast]);

  useEffect(() => {
    void loadStats();
  }, [loadStats, refreshSignal]);

  const toggleCat = (cat: string) => {
    setExpandedCats((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  };

  const toggleGroup = (key: string) => {
    setExpandedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const handleToggleImpulse = async (itemId: number | string, nextImpulsive: boolean) => {
    await patchItemImpulse(itemId, nextImpulsive);
    onToast(nextImpulsive ? "Отмечено как «Импульсивное»" : "Отмечено как «Нужное»");
    await loadStats();
  };

  const { label: periodLabel } = getRange();
  const total = stats?.total ?? 0;
  const neededPct = total > 0 && stats ? Math.round((stats.needed_sum / total) * 100) : 0;
  const impulsivePct = total > 0 ? 100 - neededPct : 0;
  const topProduct = stats?.top_products[0];

  const filteredCategories = (stats?.by_category ?? [])
    .map((cat) => {
      const groups = cat.groups
        .map((grp) => {
          const variants = grp.variants.filter((v) => {
            if (impulseFilter === "needed") return !v.is_impulsive;
            if (impulseFilter === "impulsive") return Boolean(v.is_impulsive);
            return true;
          });
          const sum = variants.reduce((s, v) => s + v.line_total, 0);
          const qty = Math.round(variants.reduce((s, v) => s + v.quantity, 0) * 100) / 100;
          return { ...grp, variants, total_sum: sum, total_qty: qty };
        })
        .filter((g) => g.variants.length > 0);

      const filteredTotal = groups.reduce((s, g) => s + g.total_sum, 0);
      return { ...cat, groups, filteredTotal };
    })
    .filter((c) => c.groups.length > 0);

  return (
    <section>
      <div className="section-toolbar">
        <div className="segmented" role="group" aria-label="Выбор периода">
          {(["week", "month", "all", "custom"] as PeriodMode[]).map((mode) => (
            <button
              key={mode}
              type="button"
              className={`seg-btn ${period === mode ? "active" : ""}`}
              onClick={() => setPeriod(mode)}
            >
              {mode === "week"
                ? "Неделя"
                : mode === "month"
                  ? "Месяц"
                  : mode === "all"
                    ? "Всё время"
                    : "Свой период"}
            </button>
          ))}
        </div>

        {period === "custom" && (
          <div className="custom-dates">
            <label className="date-label">
              <span>с</span>
              <input
                type="date"
                className="input-hairline input-date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </label>
            <label className="date-label">
              <span>по</span>
              <input
                type="date"
                className="input-hairline input-date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </label>
            <button type="button" className="btn btn-outline btn-sm" onClick={() => void loadStats()}>
              Применить
            </button>
          </div>
        )}

        <div className="segmented" role="group" aria-label="Фильтр типа трат">
          {(
            [
              ["all", "Все"],
              ["needed", "Нужное"],
              ["impulsive", "Импульсивное"],
            ] as const
          ).map(([key, text]) => (
            <button
              key={key}
              type="button"
              className={`seg-btn ${impulseFilter === key ? "active" : ""}`}
              onClick={() => setImpulseFilter(key)}
            >
              {text}
            </button>
          ))}
        </div>
      </div>

      {/* Summary Strip */}
      <div className="panel">
        <div className="summary-metrics">
          <div className="metric-block">
            <span className="metric-label">Всего потрачено</span>
            <span className="metric-value tabular">{fmtRub(total)}</span>
            <span className="metric-meta tabular">
              {stats?.receipts_count ?? 0} чеков · {stats?.items_count ?? 0} поз.
            </span>
          </div>
          <div className="metric-divider" />
          <div className="metric-block">
            <span className="metric-label">Нужное</span>
            <span className="metric-value text-essential tabular">
              {fmtRub(stats?.needed_sum ?? 0)}
            </span>
            <span className="metric-meta tabular">{neededPct}% от трат</span>
          </div>
          <div className="metric-divider" />
          <div className="metric-block">
            <span className="metric-label">Импульсивное</span>
            <span className="metric-value text-impulse tabular">
              {fmtRub(stats?.impulsive_sum ?? 0)}
            </span>
            <span className="metric-meta tabular">{impulsivePct}% от трат</span>
          </div>
          <div className="metric-divider" />
          <div className="metric-block">
            <span className="metric-label">Топ-товар по расходам</span>
            <span className="metric-value metric-value-sm">{topProduct?.name ?? "—"}</span>
            <span className="metric-meta tabular">{topProduct ? fmtRub(topProduct.sum) : "0 ₽"}</span>
          </div>
        </div>

        <div className="proportion-wrap">
          <div className="proportion-bar" aria-label="Соотношение нужное и импульсивное">
            <div className="proportion-needed" style={{ width: `${neededPct}%` }} />
            <div className="proportion-impulsive" style={{ width: `${impulsivePct}%` }} />
          </div>
          <div className="proportion-legend">
            <span className="legend-item">
              <span className="swatch swatch-essential" />
              Нужное <strong className="tabular">{neededPct}%</strong>
            </span>
            <span className="legend-item">
              <span className="swatch swatch-impulse" />
              Импульсивное <strong className="tabular">{impulsivePct}%</strong>
            </span>
          </div>
        </div>
      </div>

      {/* Daily Chart */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h2 className="panel-title">
              Траты по дням
              {impulseFilter === "needed"
                ? " · Нужное"
                : impulseFilter === "impulsive"
                  ? " · Импульсивное"
                  : ""}
            </h2>
            <p className="panel-subtitle">Наведите на столбец, чтобы увидеть сумму и число позиций</p>
          </div>
          <span className="mono-tag">{periodLabel}</span>
        </div>
        <DailyChart data={stats?.daily_spending ?? []} mode={impulseFilter} />
      </div>

      {/* Categories Ledger */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h2 className="panel-title">Категории и товары</h2>
            <p className="panel-subtitle">
              Нажмите на категорию, чтобы увидеть сводку по базовым товарам (например, все виды молока вместе)
            </p>
          </div>
          <span className="mono-tag">{filteredCategories.length} категорий</span>
        </div>

        {filteredCategories.length === 0 ? (
          <div className="empty-state">Нет позиций для выбранных фильтров.</div>
        ) : (
          <div className="ledger-list">
            {filteredCategories.map((cat) => {
              const isCatOpen = expandedCats.has(cat.category);
              const share = total > 0 ? Math.round((cat.filteredTotal / total) * 100) : 0;

              return (
                <div key={cat.category} className="ledger-row">
                  <div className="ledger-row-main" onClick={() => toggleCat(cat.category)}>
                    <div className="ledger-left">
                      <span className="chevron">{isCatOpen ? "▾" : "▸"}</span>
                      <span className="row-title">{cat.category}</span>
                      <span className="row-sub tabular">{cat.groups.length} базовых позиций</span>
                    </div>
                    <div className="ledger-right">
                      <span className="row-share tabular">{share}%</span>
                      <span className="row-amount tabular">{fmtRub(cat.filteredTotal)}</span>
                    </div>
                  </div>

                  {isCatOpen && (
                    <div className="nested-group">
                      {cat.groups.map((grp) => {
                        const groupKey = `${cat.category}::${grp.product_key}`;
                        const isGrpOpen = expandedGroups.has(groupKey);
                        return (
                          <div key={groupKey} className="product-group-row">
                            <div
                              className="product-group-head"
                              onClick={() => toggleGroup(groupKey)}
                            >
                              <div className="ledger-left">
                                <span className="chevron">{isGrpOpen ? "▾" : "▸"}</span>
                                <span className="row-title">{grp.product_key}</span>
                                <span className="row-sub tabular">
                                  {grp.total_qty} {grp.unit} · {grp.variants.length} пок.
                                </span>
                              </div>
                              <span className="row-amount tabular">{fmtRub(grp.total_sum)}</span>
                            </div>

                            {isGrpOpen && (
                              <div className="product-variants">
                                {grp.variants.map((v) => (
                                  <div key={String(v.id)} className="variant-line">
                                    <div>
                                      <span>{v.name}</span>
                                      <span className="row-sub tabular">
                                        {" "}
                                        · {v.quantity_exact} {v.unit} · {v.purchased_at.slice(0, 10)}
                                      </span>
                                    </div>
                                    <div className="ledger-right">
                                      <span className="tabular">{fmtRub(v.line_total)}</span>
                                      <button
                                        type="button"
                                        className={`toggle-pill ${v.is_impulsive ? "is-impulse" : ""}`}
                                        onClick={() =>
                                          void handleToggleImpulse(v.id, !v.is_impulsive)
                                        }
                                      >
                                        {v.is_impulsive ? "Импульсивное" : "Нужное"}
                                      </button>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
