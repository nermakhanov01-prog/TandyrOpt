# Отчёт о выполненной работе — TandyrOpt v1.0 (HAN-NAN)

**Проект:** TandyrOpt v1.0 — Multi-tenant Mini-SaaS для управления оптовой пекарней (пилотный клиент **HAN-NAN**, `Asia/Almaty`, `KZT`, локализация **RU / KK**)  
**Репозиторий:** `/Users/a/Developer/Projects/TandyrOpt` (ветка `main`)  
**Дата отчёта:** 28 декабря 2026  
**Текущий статус:** Этапы **0, 1, 2** + глубокий аудит и hardening полностью реализованы, протестированы и развёрнуты в Docker.

---

## 1. Инфраструктура и среда выполнения

- **Размещение проекта:** перенесён из iCloud Drive (`/Users/a/Desktop/Projects/TandyrOpt`) в локальный путь `/Users/a/Developer/Projects/TandyrOpt` для исключения файловых сбоев macOS (`errno -11`).
- **Контейнеризация (Docker Compose):**
  - `tandyr-postgres` (`postgres:16.6-alpine`) — `127.0.0.1:5435 -> 5432`
  - `tandyr-backend` (`FastAPI`, Python 3.12, non-root, multi-stage) — `0.0.0.0:8020 -> 8000`
  - `tandyr-frontend` (`Next.js 15`, TypeScript strict, Tailwind CSS, TanStack Query, `node:22-alpine`, non-root) — `0.0.0.0:3020 -> 3000`
  - Ограничение памяти: `mem_limit: 512m` на сервис (учтены ограничения Docker VM `3.82 GiB` и 13 соседних работающих контейнеров; ни один существующий контейнер или volume не затронут).
- **Интеграция с внешним Auth Service:** подтверждена доступность `http://127.0.0.1:8001/.well-known/jwks.json` (`RS256`, `kid: services-local-key-1`); реализован dual-mode Auth (`local` + `external` JWKS).

---

## 2. Выполненные этапы и коммиты

| Этап | Коммит (local `main`) | Содержание |
|---|---|---|
| **Stage 0** | `2eff276` | Environment Gate, архитектура, доменная модель, финансовые правила, план реализации |
| **Stage 1** | `126a821` | Ядро backend/frontend, multi-tenant изоляция, Auth/RBAC, каталог товаров, сид HAN-NAN |
| **Stage 2** | `f50c406` | Клиенты (магазины), мульти-локации, импорт CSV/XLSX с предпросмотром, персональные ссылки |
| **Audit & Hardening** | `b83f5cd` | Полный аудит безопасности, БД, миграций, валидации, изоляция тестовой БД |

---

### Этап 0 — Архитектура и проектирование (`2eff276`)

Создана проектная и архитектурная документация (8 файлов, +1 068 строк):
- `docs/ENVIRONMENT_GATE.md` — аудит среды, портов, памяти и Auth Service.
- `docs/ARCHITECTURE.md` — многотенантная архитектура, схема слоёв, безопасность и проксирование.
- `docs/DOMAIN_MODEL.md` — модель сущностей и инварианты БД.
- `docs/FINANCIAL_RULES.md` — правила расчётов в `Decimal`, append-only ledger (запрет мутабельного `balance`).
- `docs/IMPLEMENTATION_PLAN.md` — поэтапный план реализации (Этапы 0–13).
- `.env.example`, `.gitignore`, `README.md`.

---

### Этап 1 — Ядро платформы, Auth/RBAC и каталог товаров (`126a821`)

Реализовано ядро системы (75 файлов, +5 364 строки):

**Backend (`FastAPI` + `SQLAlchemy 2 async` + `Alembic`):**
- Миграция `0001_stage1_core_auth_products.py`: таблицы `tenants`, `tenant_settings`, `users`, `tenant_memberships`, `audit_logs`, `idempotency_keys`, `background_jobs`, `product_categories`, `products`.
- Строгая multi-tenant изоляция на уровне запросов и БД: составной FK `(tenant_id, category_id)` + `CHECK`-ограничения целочисленности для `PIECE`/`PACK` и десятичной точности для `KG`.
- Dual-mode аутентификация:
  - `local`: `Argon2id`, `HttpOnly` JWT cookie, CSRF-защита.
  - `external`: верификация `RS256` через JWKS внешнего `Auth_Service`.
- 7 ролей RBAC: `OWNER`, `ADMIN`, `OPERATOR`, `BAKER`, `DRIVER`, `ACCOUNTANT`, `CUSTOMER`.
- Локализация ошибок и справочников **RU / KK**, структурированное JSON-логирование со скраббером PII и секретов/токенов, fail-fast проверка конфигурации для `production`, эндпоинты `/health/live` и `/health/ready`.
- Идемпотентный сид `backend/seeds/han_nan_seed.py`: тенант **HAN-NAN**, 6 ролей персонала, 6 категорий и 6 оптовых позиций.

**Frontend (`Next.js 15` App Router):**
- Тема HAN-NAN (тёплые кремово-янтарные тона), переключатель языка **RU / KK** (`LocaleSwitcher`), same-origin прокси `/api/v1/*`.
- Страницы: `/`, `/login`, `/admin`, `/admin/products` (полный CRUD категорий и товаров).

---

### Этап 2 — Оптовые клиенты, мульти-локации, импорт и персональные ссылки (`f50c406`)

Реализован модуль работы с магазинами (26 файлов, +3 476 строк):

**База данных и бизнес-логика:**
- Миграция `0002_stage2_customers_and_tokens.py`: `customer_groups`, `customers` (**без** мутабельной колонки `balance`), `customer_locations`, `customer_credit_settings`, `customer_access_tokens`.
- CRUD клиентов и групп, поддержка нескольких торговых точек (`locations`) на одного клиента с привязкой основной точки (`is_primary`).
- Импорт из **CSV / XLSX** (`import_service.py`):
  - dry-run предпросмотр с валидацией строк;
  - обнаружение дубликатов как внутри файла, так и против существующей БД;
  - транзакционный commit.
- Безопасные персональные ссылки для клиентов:
  - 256-битные токены хранятся исключительно в виде HMAC-SHA256 хэшей (plaintext никогда не сохраняется в БД);
  - выпуск/перевыпуск (автоматически отзывает предыдущие токены) и ручной отзыв;
  - обмен токена через `POST /v1/customer/session` (в JSON-теле, с rate limiting, установка `HttpOnly` cookie и заголовков `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow, noarchive`, `Cache-Control: no-store`);
  - проверка отзыва токена на каждый запрос в `get_current_customer_principal`;
  - step-up PIN-проверка для чувствительных финансовых данных (`POST /v1/customer/step-up` -> `GET /v1/customer/financial-access-check`).
- Сид `han_nan_seed.py` дополнен 3 группами клиентов и 3 пилотными оптовыми магазинами.

**Frontend:**
- `/admin/customers` (`CustomerManager.tsx`): управление клиентами и точками, модалка одноразового показа персональной ссылки, мастер импорта CSV/XLSX с предпросмотром.
- `/order/[token]`: обмен токена на `HttpOnly`-сессию с немедленной очисткой токена из URL (`router.replace("/order")`).
- `/order`: защищённый клиентский кабинет.

---

### Аудит и Hardening (`b83f5cd`)

По результатам комплексной проверки внесены и закреплены тестами 9 усилений (16 файлов, +249 / -30 строк):

1. **Разделены CSRF-cookie** для персонала и клиентов (`tandyr_staff_csrf` и `tandyr_cust_csrf`) — устранена коллизия при открытии клиентской ссылки из браузера сотрудника.
2. **CSRF-защита на Logout** (`POST /v1/auth/logout`, `POST /v1/customer/logout`) через проверку активного principal.
3. **Потоковый лимит тела запроса (`413`)** в `RequestSizeLimitMiddleware` (защита от `Transfer-Encoding: chunked` без `Content-Length`) и жёсткий cap `file.read(max_bytes + 1)` при загрузке файлов импорта.
4. **Усиленный Rate Limiter:** отдельный жёсткий лимит на `/v1/customer/step-up` (`5 попыток / 5 мин`) и ограничение памяти (`MAX_BUCKETS = 10_000`).
5. **Безопасный парсинг CSV/XLSX:** лимит `MAX_IMPORT_ROWS = 2000` и корректный `422` (вместо `500`) на повреждённых `.xlsx`.
6. **Синхронизация доменных правил:** валидация телефона в `CustomerUpdate`, синхронизация `payment_term_days` между `customer` и `credit_settings`, автоматический сброс `is_primary` у соседних локаций, проверка целочисленности `FIXED`-резерва для `PIECE`/`PACK` и ограничения `PERCENT <= 100`.
7. **Нулевой дрейф Alembic:** добавлен `UniqueConstraint("email", name="uq_users_email")` в модель `User` — `alembic check` проходит без единого расхождения.
8. **Изоляция тестовой БД:** `make test-backend` переключён на выделенную БД `tandyropt_test`; dev-БД `tandyropt` очищена от тестовых тенантов и содержит только чистый пилот `han-nan`.
9. **Регрессионные тесты и линтинг:** добавлен комплексный тест на все hardening-сценарии, устранены замечания `ruff`.

---

## 3. Результаты верификации

| Проверка | Команда / Метод | Статус |
|---|---|---|
| Линтер Python | `ruff check --no-cache app seeds tests migrations` | **PASS** (0 ошибок) |
| Проверка схемы БД | `alembic check` (dev и test) | **PASS** (0 расхождений) |
| Цикл миграций | `alembic downgrade base -> upgrade head -> check` | **PASS** |
| Юнит- и интеграционные тесты | `make test-backend` (`tandyropt_test`) | **14 / 14 PASSED** (coverage `71%`) |
| Типизация и сборка UI | `tsc --noEmit && next build` (в Docker) | **PASS** (9 маршрутов) |
| Живой E2E через прокси | API `:3020/api/v1/*` + SSR `/`, `/login`, `/admin*`, `/order` | **PASS 100%** |
| Состояние контейнеров | `docker compose ps` | Все 3 **`Up (healthy)`** |

---

## 4. Доступ к запущенному стенду (пилот HAN-NAN)

- **Админка (вход):** `http://localhost:3020/login` (tenant slug: `han-nan`)
- **Backend API / Health:** `http://localhost:8020/health/ready`
- **Демо-аккаунты:**
  - `OWNER`: `owner@han-nan.kz` / `HanNanOwner123!`
  - `ADMIN`: `admin@han-nan.kz` / `HanNanAdmin123!`
  - `OPERATOR`: `operator@han-nan.kz` / `HanNanOper123!`
  - `BAKER`: `baker@han-nan.kz` / `HanNanBaker123!`
  - `DRIVER`: `driver@han-nan.kz` / `HanNanDriver123!`
  - `ACCOUNTANT`: `accountant@han-nan.kz` / `HanNanAcc123!`

---

## 5. Следующий шаг

Готов к старту **Этапа 3** — индивидуальные прайс-листы, матрица цен и движок расчёта оптовых цен.
