<div align="center">

# SinoRus TradeLite — Cross-Border B2B Trade Collaboration Platform

🇷🇺 [Русский](README.md) | 🇨🇳 [简体中文](README.zh-CN.md) | **🇬🇧 English**

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.1%2B-092E20?logo=django&logoColor=white)
![DRF](https://img.shields.io/badge/DRF-JWT%20API-A30000)
![Database](https://img.shields.io/badge/DB-PostgreSQL%2016%20%7C%20SQLite-336791?logo=postgresql&logoColor=white)
![i18n](https://img.shields.io/badge/UI-RU%20%7C%20%E4%B8%AD%E6%96%87%20%7C%20EN-1D4E89)
![Compliance](https://img.shields.io/badge/Compliance-152--FZ%20%7C%20149--FZ%20%7C%20PIPL-0F766E)

*A lightweight Django 5 web platform streamlining Russia–China cross-border B2B trade workflows, with a unified DRF + JWT API for the native Kotlin Android client.*  
*Course Project for "Python Web Application Development", Vladimir State University (VlSU), Group PRIk-223 (Yan Yao).*

</div>

---

## 📋 Overview

**SinoRus TradeLite** digitizes the end-to-end Russia–China B2B trade lifecycle — from product catalog & HS code management and multi-supplier RFQ comparison to handwritten e-signature offer acceptance (`63-FZ`), seven-stage fulfillment tracking, third-party carrier logistics sync, SHA-256 customs document verification, bilingual order messaging, and CNY/RUB settlement reconciliation.

### Key Highlights
- **End-to-End Trade Workflow**: Two-level Bilingual Catalog (5 parent × 10 subcategories, 4 industry-matched Chinese suppliers, quality grades, reference unit price & lead time, click-to-upload image with Pillow compression & Google Cloud Storage / DB persistence, zoom lightbox modal) → RFQ (auto target-total calculation) & Multi-Criteria Offer Comparison → Handwritten E-Signature Modal on offer acceptance (`signed_at` + `Order` + **7 fulfillment stages** incl. auto-settled `SETTLED`) → Redesigned Logistics Timeline (pluggable third-party carrier tracking sync + scan dedupe) & Bidirectional Incident Closure → Customs Document Registry (non-empty upload guard, role-owned missing doc split, `SHA-256`, `≤30d` expiry alerts) → Finance-restricted Payment Confirmation (auto-completing `SETTLED`) & Reconciliation (`CNY / RUB`).
- **Strict 6-Role RBAC & Tenant Isolation**: Server-side `RoleRequiredMixin` and `_scoped_orders` strictly scope `buyer`/`supplier`/`finance` to their own `company_id`; `finance` is isolated from catalog/RFQ/logistics/documents; commercial pricing is hidden from `logistics`/`customs`; DB-level self-dealing guard (`buyer_company ≠ supplier_company`).
- **Maker-Checker Document Control & Customs Clearance Gate**: Role-scoped uploads (`CONTRACT` by supplier/buyer, `INVOICE`/`CERT_ORIG` by supplier, `PACKING` by supplier/logistics); `customs` brokers exclusively verify/reject with self-approval and expired-doc blocks; `CUSTOMS` stage completion requires all mandatory docs verified; collapsible grouped-by-order Document Center.
- **Unified Auth (Password / OTP) & Multi-Org Switching (SoD)**: Work email/username + password or 6-digit one-time passcode (OTP) authentication with 5-attempt / 15-minute brute-force lockout (`429`) and JWT issuance; `UserOrganization` multi-company switcher that atomically refreshes data scope, role permissions, and JWTs while enforcing Segregation of Duties.
- **KYB Review Loop & Zero-Schema HMAC Invite Codes**: Read-only admin compliance review with mandatory rejection reason and company self-edit/resubmit; verified companies unlock an HMAC-SHA256 colleague invite code (`SR-<id>-<6HEX>`) for onboarding other roles into the same organization.
- **Neutral Oversight & Strict CN/RU Queryset PII Isolation (152-FZ + PIPL)**: Dedicated CN (`0000000002`) and RU (`0000000001`) platform operator entities; admin user and company tables enforce row-level jurisdictional filtering (CN admins see only CN, RU admins see only RU), strictly bound to operator entity and decoupled from UI locale.
- **Trilingual Interface (`RU / 中文 / EN`) & Actionable Collaboration**: Instant language switching, localized missing-document labels in the customs center, single-column global search, domain-grouped task notifications, and `149-FZ` bilingual order messaging.
- **Security, Compliance & Native Android REST API**: Personal data consents (`152-FZ` / `PIPL`), CSRF/XSS hardening, two-step confirmation guards (`data-confirm`), immutable `AuditLog`, plus `/api/v1/` (DRF + SimpleJWT) and idempotent `/api/v1/sync/batch/` (`SyncLog`) for the native Kotlin/Compose Android client.

---

## 🖼 Live Interface Screenshots

### Operations Dashboard (`P-03`) & RFQ Offer Comparison (`P-09`)
| Buyer Operations Dashboard | Multi-Supplier RFQ Offer Comparison |
| :---: | :---: |
| ![Dashboard](docs/images/screen_dashboard_en.png) | ![RFQ Comparison](docs/images/screen_rfq_en.png) |

### Order Execution (`P-11`) & RBAC Admin Console (`P-23`)
| Order Detail & 7-Stage Fulfillment | Users & Roles Admin Console (CN / RU) |
| :---: | :---: |
| ![Order Detail](docs/images/screen_order_en.png) | ![RBAC Admin Console](docs/images/screen_admin_en.png) |

---

## 🏗 System Architecture

The codebase comprises **10 Django apps**, **25 ORM models**, **11 database integrity constraints**, **15 composite indexes**, **24 web pages**, and **32 HTML templates** (deployed on Google Cloud Run with Google Cloud Storage media persistence).

| Django App | Responsibilities & ORM Models | Web Pages |
| :--- | :--- | :--- |
| `core` | `base.html`, navigation context processor, `RoleRequiredMixin`, `_scoped_orders`, dashboard, global search, `seed_demo_data` | `P-01` (Dashboard), `P-05` (Search) |
| `accounts` | `Role`, `Company` (with rejection workflow), `User`, `UserOrganization`, `Consent` (152-FZ), `Device`, `auth_security` (OTP, lockout, HMAC invite codes) | `P-02`–`P-04` (Login/OTP, Register/Join, Profile) |
| `catalog` | `Category` (2-level hierarchy), `Product` (HS code, MOQ, quality grade, RU/CN specs, `ref_price`, `lead_days`), `UploadedImage` (Pillow compression + Google Cloud Storage `GCS_BUCKET_NAME` direct upload) | `P-06`, `P-07` (Catalog Lightbox & Upload Form) |
| `procurement` | `Request` (RFQ + `qty_min`/`qty_max`, `title_translated`), `Offer` | `P-08`–`P-10` (RFQ List & Comparison) |
| `orders` | `Order` (`signed_at`), `OrderStage` (7 stages with shipment/customs/payment guards), `Incident` | `P-11`–`P-13` (Orders, Detail, Incidents) |
| `logistics` | `Shipment`, `TrackingEvent` (timeline + scan dedupe), third-party carrier tracking provider (`sync_carrier`) | `P-14`, `P-15` (Shipments & Tracking) |
| `documents` | `DocumentType`, `Document` (`SHA-256`, `expires_at`, verification status) | `P-16`, `P-17` (Registry & Checklist) |
| `comms` | `MessageThread`, `ThreadParticipant`, `Message` (RU↔ZH), `Notification` | `P-18`, `P-19` (Chat & Task Center) |
| `finance` | `Payment` (invoices, bank references, confirmation) | `P-20`–`P-22` (Analytics, Payments, Reconciliation) |
| `admin_panel` | `AuditLog` (immutable audit trail), `SyncLog` (offline sync queue) | `P-23`, `P-24` (Users, Dictionaries & Audit) |

### Architecture & UML Diagrams

<details>
<summary><b>📐 Database ER Diagram (25 Tables across 10 Apps)</b></summary>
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

## 🔌 REST API for Native Android Client (`/api/v1/`)

| Method | Endpoint | Description |
| :---: | :--- | :--- |
| `POST` | `/api/v1/auth/login/` | Work email/username + password or OTP login, 5-attempt lockout (`429`), JWT issuance |
| `POST` | `/api/v1/auth/otp/request/` | Request a single-use 6-digit OTP (5-min TTL) |
| `POST` | `/api/v1/auth/otp/verify/` | Verify OTP and issue JWT `access` & `refresh` tokens |
| `POST` | `/api/v1/token/` · `token/refresh/` | Standard SimpleJWT token obtain & refresh |
| `GET / POST` | `/api/v1/organizations/` · `switch/` | List user organizations & switch active company with permission sync and JWT re-issue |
| `GET` | `/api/v1/me/` | Authenticated user profile, role, jurisdiction, and company |
| `GET / POST` | `/api/v1/rfq/` | List & create RFQs (`qty`, `qty_min`, `qty_max`) |
| `GET / POST` | `/api/v1/offers/` | List & submit supplier commercial offers |
| `GET / POST` | `/api/v1/orders/` · `{id}/sign/` · `stages/{code}/complete/` | Orders, 63-FZ e-signature & 7-stage guarded transitions |
| `GET / POST` | `/api/v1/shipments/` · `{id}/sync_carrier/` | Shipments, border tracking timeline & carrier sync (RBAC-guarded) |
| `GET / POST` | `/api/v1/documents/upload/` · `{id}/verify/` | Non-empty customs doc upload (GCS + SHA-256) & broker verification |
| `GET / POST` | `/api/v1/messages/` | Bilingual order messaging threads |
| `GET / POST` | `/api/v1/payments/` · `{id}/confirm/` | Company-isolated invoices & finance/admin confirmation (auto-settles `SETTLED`) |
| `POST` | `/api/v1/sync/batch/batch/` | Batch offline synchronization (`SyncLog`, idempotent via `operation_uid`) |

---

## 📁 Project Structure

```text
sinorus_tradelite_web/
├── sinorus_tradelite/   # Django project configuration (settings, urls, wsgi/asgi)
├── core/                # Dashboard, search, RBAC mixins, context processors, seed_demo_data
├── accounts/            # Users, roles, companies, 152-FZ consents, devices
├── catalog/             # Categories and product catalog (HS codes)
├── procurement/         # RFQ requests and supplier offers
├── orders/              # Orders, 7 fulfillment stages & guards, incidents
├── logistics/           # Shipments and border tracking events
├── documents/           # Customs documents, SHA-256 hashing, expiry alerts
├── comms/               # Bilingual chat (RU↔ZH) and notifications
├── finance/             # Payments, analytics, and reconciliation statements
├── admin_panel/         # Regional CN/RU user admin, dictionaries, AuditLog, SyncLog
├── api/                 # DRF + SimpleJWT REST API for Native Android Client (Kotlin / Compose)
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
