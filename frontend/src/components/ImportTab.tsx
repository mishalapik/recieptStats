import { ChangeEvent, DragEvent, useCallback, useEffect, useState } from "react";
import {
  disconnectProvider,
  fetchConnections,
  getOAuthUrl,
  importFromFile,
  importFromMail,
  isMockMode,
} from "../api/client";
import { mockStore } from "../data/mockData";
import type { ConnectionsResponse, MailProvider } from "../types/api";

interface ImportTabProps {
  onToast: (msg: string) => void;
  onDataChanged: () => void;
}

export function ImportTab({ onToast, onDataChanged }: ImportTabProps) {
  const [connections, setConnections] = useState<ConnectionsResponse>({
    google: { connected: false, configured: false },
    yandex: { connected: false, configured: false },
  });
  const [yandexEmail, setYandexEmail] = useState("");
  const [syncFrom, setSyncFrom] = useState("2026-12-01");
  const [syncTo, setSyncTo] = useState("2026-12-25");
  const [syncNote, setSyncNote] = useState("");
  const [uploadNote, setUploadNote] = useState("");
  const [dragOver, setDragOver] = useState(false);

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
    if (isMockMode()) {
      mockStore.connections[provider].connected = true;
      onToast(`${provider === "google" ? "Gmail" : "Яндекс Почта"} подключена (MOCK)`);
      void loadConnections();
      return;
    }
    window.open(getOAuthUrl(provider, yandexEmail.trim() || undefined), "_blank");
  };

  const handleDisconnect = async (provider: MailProvider) => {
    await disconnectProvider(provider);
    onToast(`Отключено: ${provider}`);
    await loadConnections();
  };

  const handleMailSync = async (provider: MailProvider) => {
    try {
      const res = await importFromMail(provider, syncFrom, syncTo);
      setSyncNote(
        `Просмотрено: ${res.scanned} · Добавлено: ${res.added} · Дубликатов: ${res.duplicates}`
      );
      onToast(`Импорт завершён: +${res.added}`);
      onDataChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Ошибка синхронизации");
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

  return (
    <section className="import-grid">
      <div className="panel">
        <div className="panel-head">
          <div>
            <h2 className="panel-title">Подключение почты (parser-db)</h2>
            <p className="panel-subtitle">
              Поиск писем от ОФД (ofdreceipt@beeline.ru) в режиме только чтение
            </p>
          </div>
          <div className="ledger-right">
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => {
                void loadConnections();
                onToast("Статус подключений обновлён");
              }}
            >
              Обновить статус
            </button>
            <span className="mono-tag">GET /api/connections</span>
          </div>
        </div>

        {(["google", "yandex"] as MailProvider[]).map((provider) => {
          const st = connections[provider];
          const label = provider === "google" ? "Gmail (OAuth)" : "Яндекс Почта (IMAP OAuth)";
          return (
            <div key={provider} className="provider-row">
              <div>
                <div className="row-title">{label}</div>
                <div className="mono-status">
                  {st.connected ? "ПОДКЛЮЧЕНО" : "НЕ ПОДКЛЮЧЕНО"} ·{" "}
                  {st.configured ? "настроено" : "нет конфига"}
                </div>
              </div>
              <div className="ledger-right">
                {st.connected ? (
                  <>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => void handleMailSync(provider)}
                    >
                      Импорт
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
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

        <div className="custom-dates" style={{ marginTop: 10 }}>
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
        </div>

        {syncNote && <div className="mono-note" style={{ marginTop: 10 }}>{syncNote}</div>}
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

        <div className="sync-row">
          {isMockMode() && (
            <button
              type="button"
              className="btn btn-outline"
              onClick={async () => {
                const res = await importFromFile();
                setUploadNote(`Тестовый чек: +${res.added}`);
                onToast("Тестовый чек добавлен");
                onDataChanged();
              }}
            >
              Добавить тестовый чек (Mock)
            </button>
          )}
          {uploadNote && <span className="mono-note">{uploadNote}</span>}
        </div>
      </div>
    </section>
  );
}
