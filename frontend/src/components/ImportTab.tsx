import { ChangeEvent, DragEvent, useCallback, useEffect, useState } from "react";
import {
  disconnectProvider,
  fetchConnections,
  getOAuthUrl,
  importFromFile,
  importFromMail,
  syncReceipts,
} from "../api/client";
import type { ConnectionsResponse, MailProvider } from "../types/api";

interface ImportTabProps {
  onToast: (msg: string) => void;
  onDataChanged: () => void;
}

function toLocalIsoDate(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function getDefaultFromDate(): string {
  const d = new Date();
  d.setDate(d.getDate() - 30);
  return toLocalIsoDate(d);
}

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = d.getFullYear();
  const hh = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");
  return `${dd}.${mm}.${yyyy} ${hh}:${min}`;
}

function getStoredSyncTime(provider: MailProvider): string | null {
  try {
    return window.localStorage.getItem(`recieptstats_last_sync_${provider}`);
  } catch {
    return null;
  }
}

function setStoredSyncTime(provider: MailProvider, iso: string): void {
  try {
    window.localStorage.setItem(`recieptstats_last_sync_${provider}`, iso);
  } catch {
    // ignore storage errors
  }
}

export function ImportTab({ onToast, onDataChanged }: ImportTabProps) {
  const [connections, setConnections] = useState<ConnectionsResponse>({
    google: { connected: false, configured: false },
    yandex: { connected: false, configured: false },
  });
  const [yandexEmail, setYandexEmail] = useState("");
  const [syncFrom, setSyncFrom] = useState<string>(() => getDefaultFromDate());
  const [syncTo, setSyncTo] = useState<string>(() => toLocalIsoDate(new Date()));
  const [syncNote, setSyncNote] = useState("");
  const [uploadNote, setUploadNote] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const [busyProvider, setBusyProvider] = useState<MailProvider | null>(null);

  const loadConnections = useCallback(async () => {
    try {
      const data = await fetchConnections();
      setConnections(data);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Не удалось проверить подключения");
    }
  }, [onToast]);

  useEffect(() => {
    void loadConnections();
  }, [loadConnections]);

  const handleConnect = (provider: MailProvider) => {
    window.open(getOAuthUrl(provider, yandexEmail.trim() || undefined), "_blank");
  };

  const handleDisconnect = async (provider: MailProvider) => {
    await disconnectProvider(provider);
    onToast(`Отключено: ${provider}`);
    await loadConnections();
  };

  const handleQuickSync = async (provider: MailProvider) => {
    setBusyProvider(provider);
    try {
      const res = await syncReceipts(provider);
      setStoredSyncTime(provider, new Date().toISOString());
      setSyncNote(
        `Просмотрено: ${res.scanned} · Новых: ${res.added} · Дубликатов: ${res.duplicates}`
      );
      onToast(`Найдено новых чеков: +${res.added}`);
      await loadConnections();
      onDataChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка проверки новых чеков");
    } finally {
      setBusyProvider(null);
    }
  };

  const handlePeriodImport = async (provider: MailProvider) => {
    setBusyProvider(provider);
    try {
      const res = await importFromMail(provider, syncFrom, syncTo);
      setStoredSyncTime(provider, new Date().toISOString());
      setSyncNote(
        `Импорт за период · Просмотрено: ${res.scanned} · Добавлено: ${res.added} · Дубликатов: ${res.duplicates}`
      );
      onToast(`Найдено новых чеков: +${res.added}`);
      await loadConnections();
      onDataChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка импорта за период");
    } finally {
      setBusyProvider(null);
    }
  };

  const handleFile = async (file?: File) => {
    if (!file) return;
    try {
      const res = await importFromFile(file);
      setUploadNote(`Файл ${file.name}: +${res.added} чек (дубл.: ${res.duplicates})`);
      onToast(`Файл обработан: +${res.added}`);
      onDataChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка разбора файла");
    }
  };

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    void handleFile(file);
    e.target.value = "";
  };

  const handleDrop = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setDragOver(false);
    void handleFile(e.dataTransfer.files?.[0]);
  };

  const connectedProviders = (["google", "yandex"] as MailProvider[]).filter(
    (p) => connections[p].connected
  );

  return (
    <section className="import-grid">
      <div className="panel">
        <div className="panel-head">
          <div>
            <h2 className="panel-title">Подключение почты</h2>
            <p className="panel-subtitle">
              Поиск писем от ОФД (ofdreceipt@beeline.ru) в режиме только чтение
            </p>
          </div>
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={() => {
              void loadConnections();
              onToast("Подключение проверено");
            }}
          >
            Проверить подключение
          </button>
        </div>

        {(["google", "yandex"] as MailProvider[]).map((provider) => {
          const st = connections[provider];
          const label = provider === "google" ? "Gmail (OAuth)" : "Яндекс Почта (IMAP OAuth)";
          const lastSyncIso = st.last_sync ?? getStoredSyncTime(provider);
          const isBusy = busyProvider === provider;

          return (
            <div key={provider} className="provider-row">
              <div>
                <div className="row-title">{label}</div>
                <div className="mono-status">
                  {st.connected ? "ПОДКЛЮЧЕНО" : "НЕ ПОДКЛЮЧЕНО"} ·{" "}
                  {st.configured ? "настроено" : "нет конфига"}
                </div>
                {st.connected && (
                  <div className="row-sub tabular">
                    Последнее обновление: {lastSyncIso ? formatDateTime(lastSyncIso) : "—"}
                  </div>
                )}
              </div>
              <div className="ledger-right">
                {st.connected ? (
                  <>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={isBusy}
                      onClick={() => void handleQuickSync(provider)}
                    >
                      {isBusy ? "Проверка..." : "Проверить новые чеки"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      disabled={isBusy}
                      onClick={() => void handleDisconnect(provider)}
                    >
                      Отключить
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() => handleConnect(provider)}
                  >
                    Подключить
                  </button>
                )}
              </div>
            </div>
          );
        })}

        <div className="custom-dates" style={{ marginTop: 12 }}>
          <label className="date-label">
            <span>Яндекс email</span>
            <input
              type="email"
              className="input-hairline"
              placeholder="name@yandex.ru"
              value={yandexEmail}
              onChange={(e) => setYandexEmail(e.target.value)}
            />
          </label>
        </div>

        {/* Вторичный вариант: Импорт за период */}
        <div style={{ marginTop: 16, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
          <div className="row-sub" style={{ marginBottom: 8 }}>
            Импорт за период (вторичный вариант)
          </div>
          <div className="custom-dates">
            <label className="date-label">
              <span>с</span>
              <input
                type="date"
                className="input-hairline input-date"
                value={syncFrom}
                onChange={(e) => setSyncFrom(e.target.value)}
              />
            </label>
            <label className="date-label">
              <span>по</span>
              <input
                type="date"
                className="input-hairline input-date"
                value={syncTo}
                onChange={(e) => setSyncTo(e.target.value)}
              />
            </label>
            {connectedProviders.map((provider) => (
              <button
                key={`period-${provider}`}
                type="button"
                className="btn btn-outline btn-sm"
                disabled={busyProvider === provider}
                onClick={() => void handlePeriodImport(provider)}
              >
                Импорт за период ({provider === "google" ? "Gmail" : "Яндекс"})
              </button>
            ))}
          </div>
        </div>

        {syncNote && (
          <div className="mono-note" style={{ marginTop: 10 }}>
            {syncNote}
          </div>
        )}
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h2 className="panel-title">Ручная загрузка чека</h2>
            <p className="panel-subtitle">
              Отправка файла в POST /api/receipts/import (поле file, до 5 МБ)
            </p>
          </div>
          <span className="mono-tag">.eml / .html</span>
        </div>

        <label
          className={`dropzone ${dragOver ? "dragover" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
        >
          <input type="file" accept=".eml,.html,.htm" hidden onChange={handleInputChange} />
          <span className="dropzone-title">Перетащите файл сюда или нажмите для выбора</span>
          <span className="dropzone-formats">Поддерживаются: .eml, .html (Beeline ОФД X5)</span>
        </label>

        {uploadNote && (
          <div className="sync-row">
            <span className="mono-note">{uploadNote}</span>
          </div>
        )}
      </div>
    </section>
  );
}
