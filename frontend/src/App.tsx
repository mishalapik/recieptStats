import { useCallback, useRef, useState } from "react";
import { DashboardTab } from "./components/DashboardTab";
import { ImportTab } from "./components/ImportTab";
import { ReceiptsTab } from "./components/ReceiptsTab";
import { ShoppingListTab } from "./components/ShoppingListTab";

type TabKey = "dashboard" | "receipts" | "shopping" | "import";

export function App() {
  const [activeTab, setActiveTab] = useState<TabKey>("dashboard");
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToastMsg(null);
    }, 2800);
  }, []);

  return (
    <div>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand-row">
            <div className="brand">
              <span className="brand-mark" aria-hidden="true">
                5
              </span>
              <div>
                <h1 className="brand-title">Анализатор чеков</h1>
                <p className="brand-subtitle">Пятёрочка / X5 · Учёт покупок</p>
              </div>
            </div>
          </div>

          <nav className="tabs" aria-label="Разделы приложения">
            {(
              [
                ["dashboard", "Дашборд"],
                ["receipts", "Чеки"],
                ["shopping", "Список покупок"],
                ["import", "Почта и импорт"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`tab-btn ${activeTab === key ? "active" : ""}`}
                onClick={() => setActiveTab(key)}
              >
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="main-container">
        {activeTab === "dashboard" && (
          <DashboardTab onToast={showToast} refreshSignal={refreshSignal} />
        )}
        {activeTab === "receipts" && (
          <ReceiptsTab onToast={showToast} refreshSignal={refreshSignal} />
        )}
        {activeTab === "shopping" && (
          <ShoppingListTab onToast={showToast} refreshSignal={refreshSignal} />
        )}
        {activeTab === "import" && (
          <ImportTab
            onToast={showToast}
            onDataChanged={() => setRefreshSignal((s) => s + 1)}
          />
        )}
      </main>

      {toastMsg && (
        <div className="toast" role="status" aria-live="polite">
          {toastMsg}
        </div>
      )}
    </div>
  );
}
export default App;
