<div align="center">

# SinoRus TradeLite — Cross-Border B2B Trade Collaboration Platform

🇷🇺 [Русский](README.md) | 🇨🇳 [简体中文](README.zh-CN.md) | **🇬🇧 English**

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.1%2B-092E20?logo=django&logoColor=white)
![DRF](https://img.shields.io/badge/DRF-JWT%20API-A30000)
![Database](https://img.shields.io/badge/DB-PostgreSQL%2016%20%7C%20SQLite-336791?logo=postgresql&logoColor=white)
![i18n](https://img.shields.io/badge/UI-RU%20%7C%20%E4%B8%AD%E6%96%87%20%7C%20EN-1D4E89)
![Compliance](https://img.shields.io/badge/Compliance-152--FZ%20%7C%20149--FZ%20%7C%20PIPL-0F766E)

*A lightweight Django 5 web platform streamlining Russia–China cross-border B2B trade workflows, with a companion DRF + JWT API for React Native mobile clients.*  
*Course Project for "Python Web Application Development", Vladimir State University (VlSU), Group PRIk-223 (Yan Yao).*

</div>

---

## 📋 Overview

**SinoRus TradeLite** digitizes the end-to-end Russia–China B2B trade lifecycle — from product catalog & HS code management and multi-supplier RFQ comparison to atomic order creation, six-stage fulfillment tracking, border logistics telemetry, SHA-256 customs document verification, bilingual order messaging, and CNY/RUB settlement reconciliation.

### Key Highlights
- **End-to-End Trade Workflow**: Catalog (HS Code, MOQ, 1-click custom RFQ CTA) → RFQ & Multi-Criteria Offer Comparison → Transactional Order (`Order` + 6 fulfillment stages) → Logistics & Bidirectional Incident Closure → Customs Document Registry (`SHA-256`, `≤30d` expiry alerts) → Settlements & Reconciliation (`CNY / RUB`).
- **Strict 6-Role RBAC & Tenant Isolation**: Server-side `RoleRequiredMixin` and `_scoped_orders` strictly scope `buyer`/`supplier`/`finance` to their own `company_id`; `finance` is isolated from catalog/RFQ/logistics/documents; commercial pricing is hidden from `logistics`/`customs`; DB-level self-dealing guard (`buyer_company ≠ supplier_company`).
- **Maker-Checker Document Control & Customs Clearance Gate**: Role-scoped uploads (`CONTRACT` by supplier/buyer, `INVOICE`/`CERT_ORIG` by supplier, `PACKING` by supplier/logistics); `customs` brokers exclusively verify/reject with self-approval and expired-doc blocks; `CUSTOMS` stage completion requires all mandatory docs verified; collapsible grouped-by-order Document Center.
- **Neutral Platform Oversight & Regional Admin Split (CN / RU)**: Platform admins are strictly barred from creating RFQs, offers, or orders; super-admins and regional CN/RU ops admins govern company KYB verification, role assignments, and password resets within their respective jurisdictions.
- **Trilingual Interface (`RU / 中文 / EN`) & Actionable Collaboration**: Instant language switching, single-column global search with live scope counts, domain-grouped task notifications with inline mark-read, bidirectional incident alerts across all order parties, and `149-FZ` bilingual order messaging.
- **Security, Compliance & Mobile REST API**: Personal data consents (`152-FZ` / `PIPL`), CSRF/XSS hardening, two-step confirmation guards (`data-confirm`), immutable `AuditLog`, plus `/api/v1/` (DRF + SimpleJWT) and idempotent `/api/v1/sync/` (`SyncLog`) for React Native mobile apps.

---

## 🖼 Live Interface Screenshots

### Operations Dashboard (`P-03`) & RFQ Offer Comparison (`P-09`)
| Buyer Operations Dashboard | Multi-Supplier RFQ Offer Comparison |
| :---: | :---: |
| ![Dashboard](docs/images/screen_dashboard_en.png) | ![RFQ Comparison](docs/images/screen_rfq_en.png) |

### Order Execution (`P-11`) & RBAC Admin Console (`P-23`)
| Order Detail & 6-Stage Fulfillment | Users & Roles Admin Console (CN / RU) |
| :---: | :---: |
| ![Order Detail](docs/images/screen_order_en.png) | ![RBAC Admin Console](docs/images/screen_admin_en.png) |

---

## 🏗 System Architecture

The codebase comprises **10 Django apps**, **23 ORM models**, **11 database integrity constraints**, **15 composite indexes**, **24 web pages**, and **32 HTML templates**.

| Django App | Responsibilities & ORM Models | Web Pages |
| :--- | :--- | :--- |
| `core` | `base.html`, navigation context processor, `RoleRequiredMixin`, `_scoped_orders`, dashboard, global search, `seed_demo_data` | `P-01` (Dashboard), `P-05` (Search) |
| `accounts` | `Role`, `Company`, `User` (`AUTH_USER_MODEL`), `Consent` (152-FZ), `Device` (push/sync) | `P-02`–`P-04` (Login, Register, Profile) |
| `catalog` | `Category` (hierarchical), `Product` (HS code, MOQ, unit) | `P-06`, `P-07` (Catalog & Product Detail) |
| `procurement` | `Request` (RFQ + `qty_min`/`qty_max`, `title_translated`), `Offer` | `P-08`–`P-10` (RFQ List & Comparison) |
| `orders` | `Order`, `OrderStage` (6 stages), `Incident` | `P-11`–`P-13` (Orders, Detail, Incidents) |
| `logistics` | `Shipment`, `TrackingEvent` (border checkpoints) | `P-14`, `P-15` (Shipments & Tracking) |
| `documents` | `DocumentType`, `Document` (`SHA-256`, `expires_at`, verification status) | `P-16`, `P-17` (Registry & Checklist) |
| `comms` | `MessageThread`, `ThreadParticipant`, `Message` (RU↔ZH), `Notification` | `P-18`, `P-19` (Chat & Task Center) |
| `finance` | `Payment` (invoices, bank references, confirmation) | `P-20`–`P-22` (Analytics, Payments, Reconciliation) |
| `admin_panel` | `AuditLog` (immutable audit trail), `SyncLog` (offline sync queue) | `P-23`, `P-24` (Users, Dictionaries & Audit) |

### Architecture & UML Diagrams

<details>
<summary><b>📐 Database ER Diagram (23 Tables across 9 Apps)</b></summary>
<br>
<img src="docs/images/fig6_er_en.png" alt="SinoRus TradeLite ER Diagram" width="100%">
</details>

<details>
<summary><b>👤 UML Use Case Diagram (6 Roles & System Boundary)</b></summary>
<br>
<img src="docs/images/usecase_en.png" alt="SinoRus TradeLite UML Use Case Diagram" width="100%">
</details>

<details>
<summary><b>🔄 End-to-End Trade Sequence & State Diagram</b></summary>
<br>
<img src="docs/images/sequence_en.png" alt="End-to-End Trade Sequence Diagram" width="100%">
</details>

---

## 👥 RBAC Roles & Demo Accounts

Running `python manage.py seed_demo_data` seeds ready-to-use accounts for every role (password for all accounts: **`TradeLite2026!`**):

| Code | Role | Username | Organization / Scope |
| :---: | :--- | :--- | :--- |
| `R1` | Buyer (RU) | `buyer_ivan` | VladimirTextileImport LLC — create RFQs, compare & accept offers, own-company orders, upload signed `CONTRACT`, payments |
| `R2` | Supplier (CN) | `supplier_li` | Heilongjiang Textile Co. — product catalog, submit offers, own-company orders, upload export docs (`CONTRACT`/`INVOICE`/`PACKING`/`CERT_ORIG`) |
| `R3` | Logistics Operator | `logistics_sergey` | EurasiaTransLogistics LLC — shipments, border tracking, upload `PACKING`, incident reporting (no commercial prices) |
| `R4` | Customs Broker | `customs_elena` | EurasiaTransLogistics LLC — exclusive doc review & SHA-256 verification (no self-approval/expired approval), `CUSTOMS` clearance gate |
| `R5` | Finance / Manager | `finance_olga` | VladimirTextileImport LLC — own-company orders, analytics, payment confirmation & reconciliation (isolated from catalog/RFQ/logistics/docs) |
| `R6` | Platform Admin (CN / RU) | `admin_yao` / `admin_ru` | Platform Operator — KYB verification, regional RBAC governance, dictionaries & audit |

---

## 🚀 Quick Start

### 1. Clone & Create Virtual Environment
```bash
git clone https://github.com/202195808yy-bot/sinorus_tradelite_web.git
cd sinorus_tradelite_web

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate
```

### 2. Install Dependencies & Seed Database
```bash
pip install -r requirements.txt
cp .env.example .env          # Windows: copy .env.example .env
python manage.py migrate
python manage.py seed_demo_data
```

### 3. Start Development Server
```bash
python manage.py runserver
```
Open **http://127.0.0.1:8000/** in your browser.

### 4. Run Tests
```bash
python manage.py test
```

---

## 🔌 REST API for React Native Mobile Client (`/api/v1/`)

| Method | Endpoint | Description |
| :---: | :--- | :--- |
| `POST` | `/api/v1/token/` | Obtain JWT `access` & `refresh` tokens |
| `POST` | `/api/v1/token/refresh/` | Refresh JWT `access` token |
| `GET` | `/api/v1/me/` | Authenticated user profile, role, and company |
| `GET / POST` | `/api/v1/rfq/` | List & create RFQs (`qty`, `qty_min`, `qty_max`) |
| `GET / POST` | `/api/v1/offers/` | List & submit supplier commercial offers |
| `GET / POST` | `/api/v1/orders/` | Orders & six-stage execution updates |
| `GET / POST` | `/api/v1/shipments/` | Shipments & border tracking events |
| `GET / POST` | `/api/v1/documents/` | Customs documents & SHA-256 compliance checks |
| `GET / POST` | `/api/v1/messages/` | Bilingual order messaging threads |
| `GET / POST` | `/api/v1/payments/` | Invoices & payment confirmation |
| `POST` | `/api/v1/sync/` | Batch offline synchronization (`SyncLog`, idempotent via `operation_uid`) |

---

## 📁 Project Structure

```text
sinorus_tradelite_web/
├── sinorus_tradelite/   # Django project configuration (settings, urls, wsgi/asgi)
├── core/                # Dashboard, search, RBAC mixins, context processors, seed_demo_data
├── accounts/            # Users, roles, companies, 152-FZ consents, devices
├── catalog/             # Categories and product catalog (HS codes)
├── procurement/         # RFQ requests and supplier offers
├── orders/              # Orders, 6 fulfillment stages, incidents
├── logistics/           # Shipments and border tracking events
├── documents/           # Customs documents, SHA-256 hashing, expiry alerts
├── comms/               # Bilingual chat (RU↔ZH) and notifications
├── finance/             # Payments, analytics, and reconciliation statements
├── admin_panel/         # Regional CN/RU user admin, dictionaries, AuditLog, SyncLog
├── api/                 # DRF + SimpleJWT REST API for React Native
├── templates/           # 32 HTML templates (base.html + module views)
├── static/              # tradelite.css, tradelite.js (RU/中文/EN localization, Chart.js)
├── docs/images/         # UI screenshots and architecture diagrams
├── manage.py
└── requirements.txt
```

---

## 📄 Author

- **Author**: Yan Yao (Янь Яо / 严尧), Vladimir State University (VlSU), Group PRIk-223
- **Course**: Python Web Application Development (*Разработка веб-приложений на Python*)
- **Repository**: [github.com/202195808yy-bot/sinorus_tradelite_web](https://github.com/202195808yy-bot/sinorus_tradelite_web)
