<div align="center">

# SinoRus TradeLite — Веб-приложение для российско-китайской трансграничной B2B-торговли

**🇷🇺 Русский** | 🇨🇳 [简体中文](README.zh-CN.md) | 🇬🇧 [English](README.en.md)

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.1%2B-092E20?logo=django&logoColor=white)
![DRF](https://img.shields.io/badge/DRF-JWT%20API-A30000)
![Database](https://img.shields.io/badge/DB-PostgreSQL%2016%20%7C%20SQLite-336791?logo=postgresql&logoColor=white)
![i18n](https://img.shields.io/badge/UI-RU%20%7C%20%E4%B8%AD%E6%96%87%20%7C%20EN-1D4E89)
![Compliance](https://img.shields.io/badge/Compliance-152--%D0%A4%D0%97%20%7C%20149--%D0%A4%D0%97%20%7C%20PIPL-0F766E)

*Лёгкая платформа сквозного сопровождения сделок между российскими импортёрами и китайскими поставщиками.*  
*Курсовой проект по дисциплине «Разработка веб-приложений на Python», ВлГУ, гр. ПРИк-223 (Янь Яо).*

</div>

---

## 📋 О проекте

**SinoRus TradeLite** автоматизирует полный жизненный цикл трансграничной B2B-сделки РФ ↔ КНР — от каталога товаров и запроса коммерческих предложений (RFQ) до исполнения шести этапов заказа, отслеживания прохождения границы, проверки комплектности таможенных документов (с контролем целостности SHA-256), двуязычного чата и финансовой сверки в CNY/RUB.

### Ключевые возможности
- **Сквозной цикл сделки**: Каталог (ТН ВЭД, MOQ) → Запросы RFQ и многокритериальное сравнение оферт → Транзакционное создание заказа (`Order` + 6 этапов) → Логистика и инциденты → Таможенный реестр документов (`SHA-256`, контроль сроков `≤30 дн.`) → Расчёты и акты сверки (`CNY / RUB`).
- **Строгая ролевая модель (RBAC) и защита от IDOR**: 6 ролей (`R1–R6`), серверные миксины `RoleRequiredMixin`, скоупинг выборки сделок `_scoped_orders`, защита от самосделок (`buyer_company ≠ supplier_company`).
- **Нейтральный надзор и региональное администрирование (CN / RU)**: Суперадминистраторы и региональные операционные администраторы РФ (`RU`) и КНР (`CN`) разделяют полномочия по верификации компаний и сбросу паролей, соблюдая запрет на вмешательство в коммерческие операции (создание RFQ/оферт/заказов).
- **Трёхъязычный интерфейс (`RU / 中文 / EN`)**: Мгновенное переключение языка в шапке без потери контекста + двуязычный чат по заказу с хранением оригинала и перевода (`149-ФЗ`).
- **Безопасность и соответствие требованиям**: Согласия на обработку ПДн (`152-ФЗ` / `PIPL`), защита CSRF/XSS, подтверждение критических действий (`data-confirm`), неизменяемый журнал аудита (`AuditLog`).
- **REST API + офлайн-синхронизация**: Полноценный `/api/v1/` (DRF + SimpleJWT) и идемпотентный эндпоинт `/api/v1/sync/` (`SyncLog`) для мобильного клиента на React Native.

---

## 🖼 Скриншоты интерфейса

### Рабочий дашборд (`P-03`) и сравнение предложений RFQ (`P-09`)
| Рабочий дашборд покупателя (RU) | Сравнение коммерческих предложений RFQ |
| :---: | :---: |
| ![Рабочий дашборд](docs/images/screen_dashboard_ru.png) | ![Сравнение предложений RFQ](docs/images/screen_rfq_ru.png) |

### Карточка заказа (`P-11`) и панель управления RBAC (`P-23`)
| Карточка заказа и 6 этапов исполнения | Управление пользователями и ролями (CN / RU) |
| :---: | :---: |
| ![Карточка заказа](docs/images/screen_order_ru.png) | ![Панель администратора RBAC](docs/images/screen_admin_ru.png) |

---

## 🏗 Архитектура проекта

Проект состоит из **10 приложений Django**, **23 моделей ORM**, **11 ограничений целостности БД**, **15 составных индексов**, **24 веб-страниц** и **32 HTML-шаблонов**.

| Приложение | Назначение и модели ORM | Веб-страницы |
| :--- | :--- | :--- |
| `core` | Базовый шаблон `base.html`, контекстный процессор навигации, RBAC-миксины (`RoleRequiredMixin`), `_scoped_orders`, дашборд, глобальный поиск, команда `seed_demo_data` | `P-01` (Дашборд), `P-05` (Поиск) |
| `accounts` | `Role`, `Company`, `User` (`AUTH_USER_MODEL`), `Consent` (152-ФЗ), `Device` (push/sync) | `P-02`–`P-04` (Вход, регистрация, профиль) |
| `catalog` | `Category` (иерархия), `Product` (ТН ВЭД, MOQ, ед. изм.) | `P-06`, `P-07` (Каталог и карточка товара) |
| `procurement` | `Request` (RFQ + `qty_min`/`qty_max`, `title_translated`), `Offer` | `P-08`–`P-10` (Реестр RFQ, сравнение оферт) |
| `orders` | `Order`, `OrderStage` (6 этапов), `Incident` | `P-11`–`P-13` (Заказы, детали, инциденты) |
| `logistics` | `Shipment`, `TrackingEvent` (контрольные точки границы) | `P-14`, `P-15` (Отгрузки и трекинг) |
| `documents` | `DocumentType`, `Document` (`SHA-256`, `expires_at`, статусы проверки) | `P-16`, `P-17` (Реестр и чек-лист документов) |
| `comms` | `MessageThread`, `ThreadParticipant`, `Message` (RU↔ZH), `Notification` | `P-18`, `P-19` (Чат и центр задач) |
| `finance` | `Payment` (счета, банковские референсы, подтверждение) | `P-20`–`P-22` (Аналитика, платежи, сверка) |
| `admin_panel` | `AuditLog` (неизменяемый аудит), `SyncLog` (офлайн-синхронизация) | `P-23`, `P-24` (Пользователи, справочники и аудит) |

### Диаграммы системы

<details>
<summary><b>📐 Обобщённая ER-диаграмма базы данных (23 таблицы, 9 приложений)</b></summary>
<br>
<img src="docs/images/fig6_er_ru.png" alt="ER-диаграмма SinoRus TradeLite" width="100%">
</details>

<details>
<summary><b>👤 Диаграмма вариантов использования (UML Use Case, роли R1–R6)</b></summary>
<br>
<img src="docs/images/usecase_ru.png" alt="UML Use Case SinoRus TradeLite" width="100%">
</details>

<details>
<summary><b>🔄 Диаграмма последовательности и состояний сквозной сделки</b></summary>
<br>
<img src="docs/images/sequence_ru.png" alt="Диаграмма последовательности сделки" width="100%">
</details>

---

## 👥 Ролевая модель (RBAC) и демо-аккаунты

После выполнения `python manage.py seed_demo_data` создаются готовые учётные записи для всех ролей (пароль для всех: **`TradeLite2026!`**):

| Код | Роль | Логин | Компания / Зона ответственности |
| :---: | :--- | :--- | :--- |
| `R1` | Покупатель (РФ) | `buyer_ivan` | ООО «ВладимирТекстильИмпорт» — создание RFQ, выбор оферт, заказы, оплата |
| `R2` | Поставщик (КНР) | `supplier_li` | Хэйлунцзян Текстиль — каталог, подача оферт, подтверждение отгрузки |
| `R3` | Логист | `logistics_sergey` | ООО «ЕвразияТрансЛогистик» — отгрузки, трекинг границы, инциденты |
| `R4` | Таможенный брокер | `customs_elena` | ООО «ЕвразияТрансЛогистик» — проверка документов и сертификатов |
| `R5` | Финансист / Менеджер | `finance_olga` | ООО «ВладимирТекстильИмпорт» — аналитика, платежи, акты сверки |
| `R6` | Суперадминистратор (CN/RU) | `admin_yao` / `admin_ru` | Оператор платформы — верификация KYB, управление ролями, справочники и аудит |

---

## 🚀 Быстрый старт

### 1. Клонирование и виртуальное окружение
```bash
git clone https://github.com/202195808yy-bot/sinorus_tradelite_web.git
cd sinorus_tradelite_web

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate
```

### 2. Установка зависимостей и настройка БД
```bash
pip install -r requirements.txt
cp .env.example .env          # Windows: copy .env.example .env
python manage.py migrate
python manage.py seed_demo_data
```

### 3. Запуск локального сервера
```bash
python manage.py runserver
```
Откройте в браузере: **http://127.0.0.1:8000/**

### 4. Проверка тестов
```bash
python manage.py test
```

---

## 🔌 REST API для мобильного клиента React Native (`/api/v1/`)

| Метод | Эндпоинт | Описание |
| :---: | :--- | :--- |
| `POST` | `/api/v1/token/` | Получение пары JWT-токенов (`access`, `refresh`) |
| `POST` | `/api/v1/token/refresh/` | Обновление `access`-токена |
| `GET` | `/api/v1/me/` | Текущий профиль пользователя, роль и компания |
| `GET / POST` | `/api/v1/rfq/` | Список и создание запросов RFQ (`qty`, `qty_min`, `qty_max`) |
| `GET / POST` | `/api/v1/offers/` | Коммерческие предложения поставщиков |
| `GET / POST` | `/api/v1/orders/` | Заказы и этапы исполнения |
| `GET / POST` | `/api/v1/shipments/` | Отгрузки и события трекинга |
| `GET / POST` | `/api/v1/documents/` | Таможенные документы и проверка SHA-256 |
| `GET / POST` | `/api/v1/messages/` | Двуязычные сообщения по заказам |
| `GET / POST` | `/api/v1/payments/` | Счета и подтверждение оплат |
| `POST` | `/api/v1/sync/` | Пакетная офлайн-синхронизация (`SyncLog`, идемпотентность по `operation_uid`) |

---

## 📁 Структура репозитория

```text
sinorus_tradelite_web/
├── sinorus_tradelite/   # Конфигурация Django (settings, urls, wsgi/asgi)
├── core/                # Дашборд, поиск, RBAC-миксины, контекстные процессоры, seed_demo_data
├── accounts/            # Пользователи, роли, компании, согласия 152-ФЗ, устройства
├── catalog/             # Категории и каталог товаров (ТН ВЭД)
├── procurement/         # Запросы RFQ и коммерческие предложения (Offer)
├── orders/              # Заказы, 6 этапов исполнения, инциденты
├── logistics/           # Отгрузки и события прохождения границы
├── documents/           # Реестр документов, SHA-256 и контроль сроков
├── comms/               # Двуязычный чат (RU↔ZH) и уведомления
├── finance/             # Платежи, аналитика и акты сверки
├── admin_panel/         # Управление пользователями (CN/RU), справочники, AuditLog, SyncLog
├── api/                 # DRF + SimpleJWT REST API для React Native
├── templates/           # 32 HTML-шаблона (base.html + модульные экраны)
├── static/              # tradelite.css, tradelite.js (локализация RU/中文/EN, Chart.js)
├── docs/images/         # Скриншоты интерфейса и архитектурные диаграммы
├── manage.py
└── requirements.txt
```

---

## 📄 Автор и лицензия

- **Автор**: Янь Яо (严尧), ВлГУ, ИИТР, гр. ПРИк-223
- **Дисциплина**: «Разработка веб-приложений на Python» (проверяющий: Спирин Иван)
- **Репозиторий**: [github.com/202195808yy-bot/sinorus_tradelite_web](https://github.com/202195808yy-bot/sinorus_tradelite_web)
