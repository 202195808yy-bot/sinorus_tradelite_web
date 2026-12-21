<div align="center">

# SinoRus TradeLite — 中俄跨境 B2B 贸易轻量化协同平台

🇷🇺 [Русский](README.md) | **🇨🇳 简体中文** | 🇬🇧 [English](README.en.md)

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.1%2B-092E20?logo=django&logoColor=white)
![DRF](https://img.shields.io/badge/DRF-JWT%20API-A30000)
![Database](https://img.shields.io/badge/DB-PostgreSQL%2016%20%7C%20SQLite-336791?logo=postgresql&logoColor=white)
![i18n](https://img.shields.io/badge/UI-RU%20%7C%20%E4%B8%AD%E6%96%87%20%7C%20EN-1D4E89)
![Compliance](https://img.shields.io/badge/Compliance-152--%D0%A4%D0%97%20%7C%20149--%D0%A4%D0%97%20%7C%20PIPL-0F766E)

*面向中俄中小企业跨境贸易的端到端 Web 协同管理系统（统一后端，1:1 对接原生 Kotlin Android 客户端 REST API）。*  
*弗拉基米尔国立大学（ВлГУ）ПРИк-223 班《Python Web 应用开发》课程设计（作者：严尧 / Янь Яо）。*

</div>

---

## 📋 项目简介

**SinoRus TradeLite** 覆盖中俄跨境 B2B 贸易的全业务闭环——从商品目录与 HS 编码管理、询报价（RFQ / Offer）多维比价，到事务性成单与手写电子签名（`63-ФЗ`）、七阶段履约追踪、第三方承运商物流轨迹同步、报关单证 SHA-256 校验与临期预警、中俄双语沟通以及多币种（CNY / RUB）结算对账。

### 核心特性
- **端到端跨境交易闭环**：二级双语商品目录（5 大类 × 10 小类、4 家行业对口中国供应商、质量认证、参考单价与常规交期、点击上传图片自动压缩直传 Google Cloud Storage / 数据库持久化、点击大图详情弹窗）→ RFQ 询价（自动按参考单价 × MOQ 预填目标总价）与多维比价 → 确认报价时弹出手写电子签名模态框（记录 `signed_at` 与 `SHA-256`）并原子化生成订单与 **7 阶段**履约节点（含自动结单 `SETTLED`）→ 口岸物流时间线追踪（支持第三方承运商同步接口与扫码去重）及异常双向闭环 → 报关单证合规库（防空文件上传、按角色拆分缺失单证）→ 财务核销自动完结 `SETTLED` 阶段与对账单（CNY / RUB）。
- **6 角色严格 RBAC 与多租户数据隔离**：基于服务端 `RoleRequiredMixin` 与 `_scoped_orders` 隔离，`buyer`/`supplier`/`finance` 严格限定仅查看本企业订单；财务角色与商品目录/询报价/物流/单证隔离；物流与报关角色隐藏合同价格与结算敏感信息，并内置防自买自卖约束（`buyer_company ≠ supplier_company`）。
- **报关单证职责分离（Maker-Checker）与清关门禁**：按真实外贸分工限制上传权限（`CONTRACT` 供需双签上传、`INVOICE`/`CERT_ORIG` 仅供应商上传、`PACKING` 供应商/物流商上传）；报关代理专职核验并禁止自审及放行过期单证；`CUSTOMS` 清关阶段强制校验必备单证全部核验通过后方可完成；单证中心支持按订单折叠分组与平铺切换。
- **统一身份认证与多组织切换（SoD 职责分离）**：支持工作邮箱/用户名 + 密码或 6 位一次性验证码（OTP）登录，内置 5 次失败自动锁定 15 分钟防爆破保护（HTTP `429`）并签发 JWT；支持集团用户通过 `UserOrganization` 在关联企业间一键切换，实时同步数据视野、操作权限与重签 JWT，严格防止跨交易对手越权。
- **企业 KYB 审核闭环与零改表邀请码**：平台管理员仅可只读审阅企业申报资料，信息有误时须填写原因驳回并通知企业自助修改重提；企业认证通过后自动生成 HMAC-SHA256 企业同事邀请码（`SR-<id>-<6HEX>`），供同公司其他岗位同事注册加入。
- **平台中立监管与中/俄属地 PII 严格隔离（152-ФЗ + PIPL）**：平台管理员严格禁止代发询价、代报价或代下单；独立设立中方（`CN`）与俄方（`RU`）平台运营主体，后台用户与企业列表在数据库 Queryset 查询层严格按属地隔离（中方仅见中方、俄方仅见俄方），安全辖区绑定运营主体且与界面语言完全解耦。
- **三语界面（`RU / 中文 / EN`）与高效协同中心**：顶栏一键切换三语；单列分区全局检索（带实时命中数）；报关单证缺失项按当前语言本地化展示；待办通知按业务域分组计数；双语沟通留存原文与译文（`149-ФЗ`）。
- **合规安全与 Android 原生端 REST API**：个人数据同意书（`152-ФЗ` / `PIPL`）、CSRF/XSS 防护、敏感操作二次确认（`data-confirm`）、不可篡改 `AuditLog`，以及对接原生 Kotlin/Compose Android 客户端的 DRF + SimpleJWT `/api/v1/` 与幂等离线同步 `/api/v1/sync/batch/`。

---

## 🖼 系统实机截图

### 工作台概览（`P-03`）与 RFQ 报价对比（`P-09`）
| 采购商工作台概览（中文界面） | RFQ 供应商报价多维对比 |
| :---: | :---: |
| ![工作台概览](docs/images/screen_dashboard_zh.png) | ![RFQ 报价对比](docs/images/screen_rfq_zh.png) |

### 订单七阶段履约（`P-11`）与 RBAC 管理控制台（`P-23`）
| 订单详情与七阶段履约进度 | 用户与角色管理（CN / RU 分域治理） |
| :---: | :---: |
| ![订单详情](docs/images/screen_order_zh.png) | ![RBAC 用户权限管理](docs/images/screen_admin_zh.png) |

---

## 🏗 系统架构

项目包含 **10 个 Django 应用**、**25 个 ORM 数据模型**、**11 项数据库完整性约束**、**15 个复合查询索引**、**24 个核心网页**与 **32 个 HTML 模板**（支持 Google Cloud Run 持续部署与 Google Cloud Storage 图片持久化）。

| Django 应用 | 核心职责与 ORM 模型 | 对应页面 |
| :--- | :--- | :--- |
| `core` | 基础模板 `base.html`、导航上下文处理器、RBAC 混入（`RoleRequiredMixin`）、`_scoped_orders`、工作台、全局检索、`seed_demo_data` | `P-01`（工作台）、`P-05`（全局检索） |
| `accounts` | `Role`、`Company`（含驳回状态）、`User`、`UserOrganization`（多组织关联）、`Consent`（152-ФЗ）、`Device`、`auth_security`（OTP/防爆破/HMAC 邀请码） | `P-02`–`P-04`（登录/OTP、企业注册/邀请加入、个人中心） |
| `catalog` | `Category`（二级分类）、`Product`（HS 编码、MOQ、质量认证、双语规格、`ref_price`、`lead_days`）、`UploadedImage`（Pillow 压缩 + Google Cloud Storage `GCS_BUCKET_NAME` 直传持久化） | `P-06`、`P-07`（商品目录大图弹窗与上传编辑） |
| `procurement` | `Request`（RFQ 询价、`qty_min`/`qty_max`、`title_translated`）、`Offer`（供应商报价） | `P-08`–`P-10`（询价列表与报价对比） |
| `orders` | `Order`（含 `signed_at`）、`OrderStage`（7 阶段履约与发货/清关/付款门禁）、`Incident`（异常事件） | `P-11`–`P-13`（订单列表、详情、异常处理） |
| `logistics` | `Shipment`（运单）、`TrackingEvent`（口岸轨迹时间线与扫码去重）、第三方承运商追踪扩展（`sync_carrier`） | `P-14`、`P-15`（物流运单与轨迹追踪） |
| `documents` | `DocumentType`、`Document`（SHA-256 校验、有效期监控、审核状态） | `P-16`、`P-17`（单证库与合规清单） |
| `comms` | `MessageThread`、`ThreadParticipant`、`Message`（RU↔ZH 双语）、`Notification` | `P-18`、`P-19`（双语消息与待办通知） |
| `finance` | `Payment`（结算单、银行水单号、财务核销） | `P-20`–`P-22`（统计报表、付款、对账单） |
| `admin_panel` | `AuditLog`（不可篡改审计日志）、`SyncLog`（移动端离线同步日志） | `P-23`、`P-24`（用户权限、字典与审计） |

### 架构与 UML 图表

<details>
<summary><b>📐 完整数据库 ER 架构图（25 张表，10 个 Django 应用）</b></summary>
<br>
<img src="docs/images/fig6_er_zh.png" alt="SinoRus TradeLite ER 图" width="100%">
</details>

<details>
<summary><b>👤 UML 用例图（6 类角色与核心功能边界）</b></summary>
<br>
<img src="docs/images/usecase_zh.png" alt="SinoRus TradeLite UML 用例图" width="100%">
</details>

<details>
<summary><b>🔄 跨境交易端到端时序图与订单状态流转</b></summary>
<br>
<img src="docs/images/sequence_zh.png" alt="跨境交易时序图" width="100%">
</details>

---

## 👥 角色权限模型（RBAC）与演示账号

运行 `python manage.py seed_demo_data` 后将自动初始化全套演示账号（统一密码：**`TradeLite2026!`**）：

| 编号 | 角色名称 | 登录账号 | 所属企业 / 权限范围 |
| :---: | :--- | :--- | :--- |
| `R1` | 俄罗斯采购商 | `buyer_ivan` | 弗拉基米尔纺织进口有限公司 — 发询价、比价选标、本企业订单、上传回签 `CONTRACT`、付款签收 |
| `R2` | 中国供应商 | `supplier_li` | 黑龙江纺织有限公司 — 维护目录、参与报价、本企业订单、上传出口单证（`CONTRACT`/`INVOICE`/`PACKING`/`CERT_ORIG`） |
| `R3` | 物流专员 | `logistics_sergey` | 欧亚跨境物流公司 — 创建运单、录入满洲里等口岸轨迹、上传 `PACKING`、上报异常（隐藏合同价格） |
| `R4` | 报关代理 | `customs_elena` | 欧亚跨境物流公司 — 专职核验/驳回单证（禁止自审及放行过期单证）、把关 `CUSTOMS` 清关放行 |
| `R5` | 财务 / 业务经理 | `finance_olga` | 弗拉基米尔纺织进口有限公司 — 本企业订单、统计分析、财务核销与对账（与目录/询报价/物流/单证隔离） |
| `R6` | 平台管理员（CN / RU） | `admin_yao` / `admin_ru` | 平台运营方 — 企业 KYB 认证、分域账号治理、字典维护、全局审计 |

---

## 🚀 快速启动

### 1. 克隆仓库并创建虚拟环境
```bash
git clone https://github.com/202195808yy-bot/sinorus_tradelite_web.git
cd sinorus_tradelite_web

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate
```

### 2. 安装依赖与初始化数据库
```bash
pip install -r requirements.txt
cp .env.example .env          # Windows: copy .env.example .env
python manage.py migrate
python manage.py seed_demo_data
```

### 3. 启动本地开发服务器
```bash
python manage.py runserver
```
浏览器访问：**http://127.0.0.1:8000/**

### 4. 运行自动化测试
```bash
python manage.py test
```

---

## 🔌 Android 原生客户端 REST API（`/api/v1/`）

| 方法 | 路径 | 功能说明 |
| :---: | :--- | :--- |
| `POST` | `/api/v1/auth/login/` | 工作邮箱/用户名 + 密码或 OTP 登录，含 5 次失败锁定（`429`）并签发 JWT |
| `POST` | `/api/v1/auth/otp/request/` | 申请 6 位一次性登录验证码（5 分钟有效、单次消费） |
| `POST` | `/api/v1/auth/otp/verify/` | 校验一次性验证码并签发 JWT `access` / `refresh` |
| `POST` | `/api/v1/token/` / `token/refresh/` | SimpleJWT 标准令牌获取与刷新 |
| `GET / POST` | `/api/v1/organizations/` · `switch/` | 查询用户关联企业列表、切换组织并同步权限与重签 JWT |
| `GET` | `/api/v1/me/` | 获取当前用户资料、角色、辖区及企业信息 |
| `GET / POST` | `/api/v1/rfq/` | 询价列表与发布（支持 `qty`、`qty_min`、`qty_max`） |
| `GET / POST` | `/api/v1/offers/` | 供应商报价查询与提交 |
| `GET / POST` | `/api/v1/orders/` · `{id}/sign/` · `stages/{code}/complete/` | 订单列表、63-ФЗ 电签及七阶段门禁流转 |
| `GET / POST` | `/api/v1/shipments/` · `{id}/sync_carrier/` | 物流运单、口岸追踪事件与第三方承运商同步（RBAC 保护） |
| `GET / POST` | `/api/v1/documents/upload/` · `{id}/verify/` | 报关单证非空校验上传（GCS + SHA-256）与报关核验 |
| `GET / POST` | `/api/v1/messages/` | 订单中俄双语沟通消息 |
| `GET / POST` | `/api/v1/payments/` · `{id}/confirm/` | 账单查询（按企业隔离）与财务/管理员核销确认（自动完结 `SETTLED`） |
| `POST` | `/api/v1/sync/batch/batch/` | 离线队列批量同步（基于 `SyncLog` 与 `operation_uid` 幂等去重） |

---

## 📁 目录结构

```text
sinorus_tradelite_web/
├── sinorus_tradelite/   # Django 项目配置（settings, urls, wsgi/asgi）
├── core/                # 工作台、全局检索、RBAC 混入、上下文处理器、演示数据脚本
├── accounts/            # 用户、角色、企业、152-ФЗ 同意书、移动设备
├── catalog/             # 商品分类与产品目录（HS 编码）
├── procurement/         # RFQ 询价与 Offer 报价对比
├── orders/              # 订单、7 阶段履约门禁与异常事件
├── logistics/           # 运单与边境口岸追踪节点
├── documents/           # 报关单证库、SHA-256 校验与临期监控
├── comms/               # 中俄双语聊天与待办通知
├── finance/             # 支付核销、数据报表与对账单
├── admin_panel/         # CN/RU 分域用户管理、数据字典、AuditLog 与 SyncLog
├── api/                 # 面向 Android 原生客户端的 DRF + SimpleJWT REST API
├── templates/           # 32 个 HTML 模板（base.html + 各模块页面）
├── static/              # tradelite.css、tradelite.js（三语切换与 Chart.js 图表）
├── docs/images/         # 实机界面截图与系统架构图
├── manage.py
└── requirements.txt
```

---

## 📄 作者信息

- **作者**：严尧（Янь Яо），弗拉基米尔国立大学（ВлГУ），ПРИк-223 班
- **课程**：《Python Web 应用开发》（Разработка веб-приложений на Python）
- **仓库地址**：[github.com/202195808yy-bot/sinorus_tradelite_web](https://github.com/202195808yy-bot/sinorus_tradelite_web)
