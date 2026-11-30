# SinoRus TradeLite — Python / Django 5 Web Application

Платформа совместной работы участников трансграничной торговли России и Китая (курс «Разработка веб-приложений на Python», ВлГУ, группа ПРИк-223).
中俄跨境贸易轻量化协同平台 Web 应用完整代码框架（支持对接 React Native 移动端 DRF + JWT 接口）。

## Архитектура проекта (10 приложений Django, 23 модели ORM, 24 страницы)

- `core` — базовый шаблон, дашборд (`P-01`), глобальный поиск (`P-05`), RBAC-миксины, команда `seed_demo_data`
- `accounts` — `Role`, `Company`, `User` (`AUTH_USER_MODEL`), `Consent` (152-ФЗ), `Device` (React Native push/sync); `P-02`–`P-04`
- `catalog` — `Category`, `Product`; `P-06`, `P-07`
- `procurement` — `Request` (RFQ + `qty_min`/`qty_max`), `Offer`; `P-08`–`P-10`
- `orders` — `Order`, `OrderStage` (6 этапов), `Incident`; `P-11`–`P-13`
- `logistics` — `Shipment`, `TrackingEvent`; `P-14`, `P-15`
- `documents` — `DocumentType`, `Document` (SHA-256 + `expires_at`); `P-16`, `P-17`
- `comms` — `MessageThread`, `ThreadParticipant`, `Message` (RU↔ZH), `Notification`; `P-18`, `P-19`
- `finance` — `Payment`, аналитика (`P-20`), платежи (`P-21`), сверка (`P-22`)
- `admin_panel` — `AuditLog`, `SyncLog`; `P-23`, `P-24`

## Быстрый старт / 快速启动

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver
```

Откройте `http://127.0.0.1:8000/` (демо-аккаунты: `buyer_ivan`, `supplier_li`, `logistics_sergey`, `customs_elena`, `finance_olga`, `admin_yao`, пароль для всех: `TradeLite2026!`).

## REST API для мобильного клиента React Native (Задача №3)

- `POST /api/v1/token/` — получение JWT Access & Refresh токенов
- `POST /api/v1/token/refresh/` — обновление JWT токена
- `GET /api/v1/me/` — профиль пользователя, роль и организация
- `GET/POST /api/v1/rfq/` — запросы цены (поддерживает `qty`, `qty_min`, `qty_max`)
- `GET/POST /api/v1/offers/` — коммерческие предложения
- `GET/POST /api/v1/orders/` — заказы и этапы исполнения
- `GET/POST /api/v1/shipments/` — отгрузки и события трекинга
- `GET/POST /api/v1/documents/` — документы и проверка комплектности
- `GET/POST /api/v1/messages/` — двуязычные сообщения
- `GET/POST /api/v1/payments/` — счета и подтверждение оплат
- `POST /api/v1/sync/` — пакетная офлайн-синхронизация `sync_log` (идемпотентность по `operation_uid`)
