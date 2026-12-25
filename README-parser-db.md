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
Дополнительный параметр category (точное название из /api/categories). Можно
фильтровать только по категории или сочетать её с одним или обоими ограничениями
даты. Например GET /api/items?from=2026-12-01&to=2026-12-25&category=Напитки
(значение URL-кодируется клиентом). Неуказанный параметр не ограничивает выборку.

Каждая позиция: id, receipt_id, name, product_key, quantity (число),
quantity_exact (строка), unit, unit_price/line_total (рубли для UI),
unit_price_kopecks/line_total_kopecks, merchant, purchased_at, source,
category и is_impulsive (true, false или null). purchased_at — локальное время
в чеке (Москва для текущего набора).

GET /api/categories — {"categories":[...],"reference":"https://www.perekrestok.ru/catalog"}.
Варианты для выпадающего списка, включая «Прочее». Отображаются и пустые
категории, а также ранее сохранённые пользовательские категории.

PATCH /api/items/{id} — JSON с одним или двумя полями:
    {"category":"Бакалея","is_impulsive":false}
Неуказанные поля не меняются; category=null означает «Прочее»,
is_impulsive=null означает неопределённую необходимость. Неизвестная категория
отклоняется (422), неизвестный id — 404. Исправление применяется ко всем
позициям с тем же product_key, в том числе будущим покупкам.

Модели в db.py: Receipt, ReceiptItem, ProductRule. product_rules хранит правила
по уникальному product_key (без маркировки [М]/[М+]). При первом импорте и
запуске с существующей базой отсутствующие правила заполняются автоматически;
существующие решения не перезаписываются. Сервис аналитики может использовать
read_items(session_factory, start, end, category=None) или SQL JOIN этих моделей,
добавляя stats и shopping-list в своём модуле.

Категории в classifier.py — компактное дерево на основе публичного каталога
[Перекрёстка](https://www.perekrestok.ru/catalog). Это не копия всего каталога
товаров и не онлайн-сопоставление SKU: детерминированные правила по названию,
с приоритетом конкретных видов товаров над вкусами, брендами и ингредиентами.
Неизвестные позиции получают «Прочее» и null. suggested is_impulsive — только
условная метка MVP, её нельзя считать утверждением о мотиве покупки.
Запросы к каталогу при импорте не выполняются, личные данные туда не отправляются.

DELETE /api/connections/google (или yandex) — удалить локальную авторизацию;
сохранённые чеки не удаляются.

## Проверки

    .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

Тесты используют синтетические данные, временную SQLite и имитаторы провайдера;
секреты и реальные письма не нужны.


## Аналитика и исключение чеков

Контракт соответствует frontend/src/types/api.ts (ветка frontend).
- GET /api/stats?from=YYYY-MM-DD&to=YYYY-MM-DD: границы включительны, без дат — вся история. Возвращает total, receipts_count, items_count, needed_sum, impulsive_sum, top_products, daily_spending, by_category. Суммы агрегируются в копейках, ответ в рублях. Каждый daily_spending сохраняет date, total, items_count и дополнительно содержит needed_total, needed_count, impulsive_total, impulsive_count. Неопределённый is_impulsive (null) учитывается как «Нужное» по конвенции существующего фронтенда, а не как установленный мотив покупки.
- В categories.groups однообразные товары объединяются по базовому названию и единице измерения; variants содержат оригинальные DTO с точным product_key для PATCH. Разные единицы не суммируются. Верхний топ — по сумме базового товара.
- GET /api/shopping-list?period=week|month: регулярные неимпульсивные товары в двух или более разных включённых чеках, без кассовых пакетов. Средняя величина рассчитывается по истории (минимум 7 дней) и масштабируется на 7 или 30 дней; unit_price — средневзвешенная цена. Суммы округляются до копеек. Возвращает также excluded_items (id, name, unit). Скрытые товары не участвуют в items и estimated_total.
- PATCH /api/shopping-list/exclude: {"id":"shop-Холодный чай-шт","excluded":true} скрывает товар в обоих периодах; false возвращает. Ответ содержит id и excluded. Таблица excluded_shopping_items создаётся при запуске. Скрытые ID сохраняются даже если исходные чеки исчезают из аналитики; повторный PATCH безопасен.
- GET /api/receipts: массив ReceiptSummary со всеми чеками, включая excluded, items_count и items.
- PATCH /api/receipts/{id}/exclude: {"excluded":true} исключает, false возвращает. Состояние хранится в excluded_receipts; receipts/receipt_items не удаляются. Аналитика и список покупок исключают такие записи, GET /api/items остаётся сырым историческим списком.
- PATCH /api/items/{id}: ручное правило сохраняется по исходному product_key, не по общему названию. Применяется и к будущим чекам.

При первом запуске новой версии новая таблица excluded_receipts создаётся автоматически. Однократная миграция улучшенной классификации обновляет только поля, совпадающие с предыдущим автоматическим значением. Поля, отличающиеся от прежнего правила, сохраняются; старый формат не позволял отличить вручную выставленное значение, в точности совпадающее с автоматическим. Последующие PATCH не перезаписываются при старте.
