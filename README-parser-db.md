# recieptStats — импорт чеков и SQLite

Python 3.10+, FastAPI, SQLAlchemy 2, SQLite. Ветка parser-db. Работа только локально,
однопользовательский режим; не открывайте порт приложения в Интернет. Аналитика и
фронтенд реализуются отдельно. Поддерживаем присланный формат Beeline ОФД X5
(Перекрёсток и обнаруженные варианты юрлиц Пятёрочки); возвраты намеренно не
учитываются как покупки, незнакомые форматы и несовпадающие суммы отклоняются.

## Запуск (PowerShell)

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log

Swagger: http://localhost:8000/docs. Health: http://localhost:8000/health.

## Настройка OAuth

- Google Cloud: включить Gmail API, External/Testing, добавить пользователя к
  тестировщикам, OAuth Web client, redirect http://localhost:8000/auth/google/callback,
  scope gmail.readonly. Сохранить client_secret_*.json в корень проекта (или указать
  GOOGLE_CLIENT_FILE в .env). Открыть http://localhost:8000/auth/google.
- Яндекс OAuth: приложение для авторизации пользователей, веб-платформа, redirect
  http://localhost:8000/auth/yandex/callback, право mail:imap_ro, разрешить IMAP
  в Почте. В .env задать YANDEX_CLIENT_ID и YANDEX_CLIENT_SECRET (или существующие
  CLIENT_ID, CLIENT_SECRET). Открыть http://localhost:8000/auth/yandex?email=example%40yandex.ru
  (указать свой адрес). Выбрать этот же аккаунт на странице OAuth.
- Полученные токены сохраняются только локально в .local/tokens/; не публиковать
  этот каталог, .env, client secrets или SQLite. Токены могут быть отозваны
  провайдером; в таком случае повторно подключить почту. DELETE connection удаляет
  локальный токен, отзывать согласие у провайдера можно в настройках аккаунта.
- Для демонстрации Testing Gmail может потребовать повторную авторизацию через
  7 дней. Яндекс OAuth реального ящика проверяется отдельно.
- Gmail API только на чтение; Яндекс IMAP INBOX только на чтение (EXAMINE и BODY.PEEK).
  Поиск по ofdreceipt@beeline.ru, буфер по дате получения и проверка даты покупки.
  Импорт не отмечает письма прочитанными, не открывает рекламные ссылки, не сохраняет
  исходные письма и данные покупателя. Не более 2000 подходящих писем за один запрос;
  если достигнут лимит, возвращается partial и нужно разбить период.

## API для команды

GET /api/connections — статус configured/connected для google и yandex.

POST /api/receipts/import с application/json:
    {"provider":"google","from":"2026-12-01","to":"2026-12-25"}

Или multipart/form-data с одним файлом .eml/.html, поле file (до 5 МиБ).
Ответ:
    {"scanned":3,"added":3,"duplicates":0,"outside_period":0,"errors":[],"partial":false}

Даты включительно. partial=true означает ошибку разбора, сбой провайдера или
лимит; просматривать errors/provider_error. Повторный импорт корректно
сохранённого чека возвращает duplicates. Один чек и все позиции сохраняются в
транзакции, уникальность определяется (ФН, ФД, ФПД), в том числе между почтой и
файлом. Денежные поля *_kopecks — целые числа; сумма line_total_kopecks
совпадает с total_kopecks. Цена за единицу не заменяет фискальную сумму позиции.

GET /api/items?from=2026-12-01&to=2026-12-25 — {"items":[...],"total_items":N}.
Каждая позиция: id, receipt_id, name, product_key, quantity (число),
quantity_exact (строка), unit, unit_price/line_total (рубли для UI),
unit_price_kopecks/line_total_kopecks, merchant, purchased_at, source,
category и is_impulsive (null до классификации). purchased_at — локальное время
в чеке (Москва для текущего набора).

Модели в db.py: Receipt, ReceiptItem, ProductRule. product_rules хранит решения
по product_key (уникальный ключ, без маркировки [М]/[М+]); значения category и
is_impulsive nullable для ещё не классифицированных позиций. Сервис аналитики
может импортировать модели и добавлять PATCH /api/items/{id}, stats и
shopping-list в своём модуле; этот слой не реализует классификатор.

DELETE /api/connections/google (или yandex) — удалить локальную авторизацию;
сохранённые чеки не удаляются.

## Проверки

    .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

Тесты используют синтетические данные, временную SQLite и имитаторы провайдера;
секреты и реальные письма не нужны.
