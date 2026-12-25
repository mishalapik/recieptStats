# recieptStats — Анализатор электронных чеков «Пятёрочки» (X5)

Учебный командный проект (курс «Управление программными проектами»). Сервис импортирует электронные чеки X5 (формат Beeline ОФД) из почты или загруженных `.eml`/`.html` файлов, разделяет покупки на **«Нужное»** и **«Импульсивное»**, группирует однородные товары (например, разные марки молока в единое «Молоко») и формирует список регулярных покупок на неделю или месяц.

---

## Используемые технологии

### Frontend (`frontend/`)
* **React 18** + **TypeScript 5** (строгая типизация `strict: true`)
* **Vite 6** (сборка и dev-сервер на `http://localhost:5173`)
* **CSS3** (дизайн-система в стиле Swiss Editorial: тёплый бумажный фон, 1px рамки, табличные цифры `IBM Plex Mono`, адаптив под десктоп и мобильные экраны)
* **SVG-графика** (кастомный столбчатый график трат по дням без тяжёлых сторонних библиотек)

### Backend (ветка `parser-db` в репозитории `mishalapik/recieptStats`)
* **Python 3.10+**
* **FastAPI** + **Uvicorn** (REST API на `http://127.0.0.1:8000`)
* **SQLAlchemy 2** + **SQLite** (модели `Receipt`, `ReceiptItem`, `ProductRule`)
* **httpx**, **python-dotenv**, **python-multipart**
* **OAuth 2.0** (Gmail API `gmail.readonly` и Яндекс Почта IMAP `mail:imap_ro`)

---

## Что реализовано и как устроен API

### Уже работает в ветке `parser-db`
* `GET /health` — проверка состояния сервиса
* `GET /api/connections` — статус подключения `google` и `yandex`
* `GET /auth/google` и `GET /auth/yandex?email=...` — OAuth-авторизация
* `DELETE /api/connections/{provider}` — отключение почтового провайдера
* `POST /api/receipts/import` — импорт из почты (`{"provider","from","to"}`) или загрузка `.eml`/`.html` файла (поле `file`, до 5 МБ) с защитой от дублей по `(ФН, ФД, ФПД)`
* `GET /api/items?from=...&to=...` — список позиций чеков с `product_key`, суммами в рублях и копейках

### Эндпоинты аналитики и заглушки на фронтенде
Пока модуль аналитики на бэкенде дописывается, в `frontend/src/api/client.ts` предусмотрены:
* **Автоматический `MOCK`-режим** (работает без бэкенда на локальных данных из `frontend/src/data/mockData.ts`).
* **Клиентский фолбэк** при подключении к `parser-db`: если `GET /api/stats` ещё недоступен, дашборд и список чеков автоматически строятся из `GET /api/items`.
* **Заглушки:** `PATCH /api/items/{id}` (переключение «Нужное / Импульсивное»), `GET /api/shopping-list?period=week|month`, `GET /api/receipts`, `PATCH /api/receipts/{id}/exclude` (исключение чека из статистики).

---

## Инструкция по запуску

### 1. Запуск Frontend (React + TypeScript + Vite)

**Требования:** Node.js 18+ (проверено на `v22.14.0`).

Откройте проект в **VS Code** (`code "e:\Универ\4 курс\упп"`) и выполните в терминале:

```powershell
cd frontend
npm install
npm run dev
```

После запуска откройте в браузере: **http://localhost:5173**

Для проверки сборки TypeScript и production-бандла:
```powershell
npm run build
```

> В правом верхнем углу приложения есть кнопка переключения **`РЕЖИМ: MOCK` / `РЕЖИМ: API (localhost:8000)`**. По умолчанию включён `MOCK`, чтобы можно было проверять весь интерфейс без запущенного бэкенда.

---

### 2. Запуск Backend (ветка `parser-db`)

Если хотите подключить реальный сервер из ветки `parser-db`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log
```

* Swagger-документация: **http://localhost:8000/docs**
* CORS на бэкенде уже разрешён для `http://localhost:5173`.
* Для запуска тестов бэкенда:
  ```powershell
  .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
  ```
