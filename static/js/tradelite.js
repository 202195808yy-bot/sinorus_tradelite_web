document.addEventListener("DOMContentLoaded", () => {
  // 1. Mobile sidebar toggle
  const toggleBtn = document.getElementById("sidebarToggle");
  const sidebar = document.getElementById("tlSidebar");
  if (toggleBtn && sidebar) {
    toggleBtn.addEventListener("click", () => {
      const isHidden = sidebar.classList.toggle("d-none");
      toggleBtn.setAttribute("aria-expanded", String(!isHidden));
    });
  }

  // 2. M0 Global search keyboard shortcut: "/" or Ctrl/Cmd+K
  const searchInput = document.getElementById("globalSearchInput");
  if (searchInput) {
    document.addEventListener("keydown", (e) => {
      const tag = (document.activeElement && document.activeElement.tagName) || "";
      const isTyping =
        ["INPUT", "TEXTAREA", "SELECT"].includes(tag) ||
        (document.activeElement && document.activeElement.isContentEditable);
      if ((e.key === "/" && !isTyping) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k")) {
        e.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
    });
  }

  // 3. M0 Strict Single-Language Renderer (100% RU, 100% ZH, or 100% EN)
  const lang = (document.body && document.body.dataset.lang) || "ru";
  const isZh = lang.toLowerCase().startsWith("zh");
  const isEn = lang.toLowerCase().startsWith("en");

  const RU_TO_ZH = {
    "Найти": "搜索",
    "Задачи": "待办",
    "Выйти": "退出",
    "Сброс": "重置",
    "Фильтр": "筛选",
    "Сохранить": "保存",
    "Удалить": "删除",
    "Активировать": "启用",
    "Заблокировать": "停用",
    "Сменить роль": "变更角色",
    "Номер": "单号",
    "Номер счёта": "账单号",
    "Счёт": "账单",
    "Покупатель": "买方",
    "Поставщик": "卖方",
    "Сумма": "金额",
    "Статус": "状态",
    "Действия": "操作",
    "Действие": "操作",
    "Наименование (RU / CN)": "品名（俄 / 中）",
    "Код ТН ВЭД": "HS 编码",
    "Категория": "商品分类",
    "MOQ": "最小起订量 (MOQ)",
    "Мин. партия (MOQ)": "最小起订量 (MOQ)",
    "Товар": "商品",
    "Объём": "数量",
    "Целевая цена": "目标价",
    "Дедлайн": "截止日期",
    "Предложения": "报价数",
    "Этап": "阶段",
    "Этапы": "阶段",
    "Этапы не заданы.": "暂无履约阶段。",
    "Инциденты": "异常",
    "Партия": "批次号",
    "Заказ": "订单",
    "Заказ:": "订单：",
    "Перевозчик": "承运商",
    "Трек / ТС": "运单号 / 车牌",
    "ТС / Трек": "车牌 / 运单号",
    "Тип": "类型",
    "Тип документа": "单证类型",
    "SHA-256 / Размер": "SHA-256 / 大小",
    "Срок действия": "有效期",
    "Способ": "结算方式",
    "Референс": "银行流水号",
    "Дата оплаты": "付款日期",
    "Подтвердил": "确认人",
    "Цена": "报价",
    "Срок (дн.)": "交期（天）",
    "Рейтинг": "综合评分",
    "Действительно до": "报价有效期",
    "План": "计划日期",
    "Факт": "实际日期",
    "Исполнитель": "执行人",
    "Время": "时间",
    "Инициатор": "操作人",
    "Объект": "目标对象",
    "Детали": "详情",
    "Пользователь": "用户",
    "Сущность": "实体",
    "Логин": "用户名",
    "ФИО": "姓名",
    "Роль": "角色",
    "Компания": "企业",
    "Компания (RU)": "企业俄文名",
    "Компания (CN)": "企业中文名",
    "Доступ": "状态",
    "Кол-во заказов": "订单数量",
    "Прочитано": "已读",
    "Новое": "未读",
    "Обязательный": "必填",
    "Все заказы →": "全部订单 →",
    "Все задачи →": "全部待办 →",
    "Все отгрузки →": "全部运单 →",
    "Сверка": "对账",
    "Открыть чат": "打开聊天",
    "Чат RU↔ZH": "中俄双语聊天",
    "⬇ Файл": "⬇ 下载",
    "Новый товар": "新增商品",
    "Редактирование товара": "编辑商品",
    "Вход в SinoRus TradeLite": "登录 SinoRus TradeLite",
    "Нет аккаунта?": "还没有账号？",
    "Уже есть аккаунт?": "已有账号？",
    "Записей аудита нет.": "暂无审计日志。",
    "Записей синхронизации нет.": "暂无同步日志。",
    "Пользователи не найдены.": "未找到用户。",
    "Чек-лист обязательных документов": "必备单证齐备清单",
    "R1 Покупатель": "R1 采购商",
    "R2 Поставщик": "R2 供应商",
    "R3 Логистика": "R3 物流商",
    "R4 Таможня": "R4 报关员",
    "R5 Финансы": "R5 财务",
    "R6 Админ": "R6 管理员",
    "Администратор платформы": "平台管理员",
    "SinoRus TradeLite v1.0 · ВлГУ ПРИк-223 · Соответствие 152-ФЗ / 149-ФЗ / PIPL": "SinoRus TradeLite v1.0 · 弗拉基米尔国立大学 ПРИк-223 · 符合 152-ФЗ / 149-ФЗ / PIPL 合规要求",
    "SinoRus TradeLite · ВлГУ ПРИк-223": "SinoRus TradeLite · 弗拉基米尔国立大学 ПРИк-223",
    "Создайте учётную запись участника платформы с привязкой к организации и гранулярным согласием на обработку ПДн.": "创建平台参与方账号，绑定所属企业并签署个人数据及跨境传输授权。",
    "Поддерживается поиск по номерам сделок, трек-номерам, кодам ТН ВЭД, типам документов и названиям компаний (RU/CN).": "支持按订单号、运单号、HS 编码、单证类型及中俄企业名称进行全局检索。",
    "У вашей роли недостаточно прав для просмотра этой страницы.": "当前账号角色无权访问此页面，请联系管理员。",
    "Запрошенная сделка или страница не найдена в системе.": "您访问的页面或单据不存在，请检查链接是否正确。",
    "Произошла временная ошибка. Повторите попытку позже.": "服务器暂时遇到异常，请稍后重试。",
    "Дашборд — SinoRus TradeLite": "工作台 — SinoRus TradeLite",
    "Поиск — SinoRus TradeLite": "全局检索 — SinoRus TradeLite",
    "Каталог — SinoRus TradeLite": "商品目录 — SinoRus TradeLite",
    "Запросы RFQ — SinoRus TradeLite": "询价单 — SinoRus TradeLite",
    "Заказы — SinoRus TradeLite": "订单管理 — SinoRus TradeLite",
    "Логистика — SinoRus TradeLite": "物流口岸 — SinoRus TradeLite",
    "Документы — SinoRus TradeLite": "报关单证 — SinoRus TradeLite",
    "Сообщения — SinoRus TradeLite": "双语沟通 — SinoRus TradeLite",
    "Задачи и уведомления — SinoRus TradeLite": "待办通知 — SinoRus TradeLite",
    "Аналитика и отчёты — SinoRus TradeLite": "经营分析 — SinoRus TradeLite",
    "Счета и платежи — SinoRus TradeLite": "账单付款 — SinoRus TradeLite",
    "Пользователи и RBAC — SinoRus TradeLite": "用户与权限 — SinoRus TradeLite",
    "Справочники и аудит — SinoRus TradeLite": "字典与审计 — SinoRus TradeLite",
    "Профиль — SinoRus TradeLite": "个人资料 — SinoRus TradeLite",
    "Вход — SinoRus TradeLite": "登录 — SinoRus TradeLite",
    "Регистрация — SinoRus TradeLite": "企业注册 — SinoRus TradeLite",
    "Создать RFQ — SinoRus TradeLite": "新建询价 — SinoRus TradeLite",
    "Новая отгрузка — SinoRus TradeLite": "新增运单 — SinoRus TradeLite",
    "Название RU": "俄文名称",
    "Код (PHYTO)": "代码 (如 PHYTO)",
    "Код (CAT-06)": "代码 (如 CAT-06)",
    "Фильтр action...": "按操作类型筛选...",
  };

  const ZH_REGEX_RULES = [
    [/^Стр\.\s*(\d+)\s*из\s*(\d+)$/, "第 $1 页 / 共 $2 页"],
    [/^Непрочитанные\s*\((\d+)\)$/, "未读 ($1)"],
    [/^Документы\s*\((\d+)\)$/, "单证 ($1)"],
    [/^(\d+)\s*дн\.$/, "$1 天"],
    [/^(\d+)\s*откр\.$/, "$1 条未处理"],
    [/^(\d+)\s*сообщ\.$/, "$1 条消息"],
    [/^([+-]?[\d.]+)%\s*к цели$/, "较目标价 $1%"],
    [/^до\s+(\S+)$/, "有效期至 $1"],
    [/^·\s*до\s+(\S+)$/, "· 有效期至 $1"],
    [/^Заказ\s+(\S+)\s*→$/, "订单 $1 →"],
    [/^Заказ\s+(\S+)$/, "订单 $1"],
    [/^Заказ\s+(\S+)\s*·(.*)$/, "订单 $1 ·$2"],
    [/^Открыть\s+(\S+)$/, "查看 $1"],
    [/^Новое сообщение по заказу\s+(\S+)$/, "订单 $1 收到新消息"],
    [/^Подтвердить оплату по счёту\s+(\S+)$/, "请确认账单 $1 付款"],
    [/^Ожидается подтверждение оплаты на сумму\s+(.+)$/, "待确认付款金额：$1"],
    [/^Оплата по счёту\s+(\S+)\s+подтверждена$/, "账单 $1 付款已确认"],
    [/^Подтверждён платёж\s+(.+)\s+по заказу\s+(\S+)\.?$/, "订单 $2 已确认收款 $1"],
    [/^Категория:\s*(.+)$/, "分类：$1"],
    [/^Диапазон:\s*(.+)$/, "数量区间：$1"],
    [/^Обязательные документы:\s*(.+)$/, "必备单证：$1"],
    [/^Карточка отгрузки\s+(.+)$/, "运单详情 $1"],
    [/^ИНН\/Tax ID:\s*(.+)$/, "税号：$1"],
    [/^Автор:\s*(.+)$/, "发起人：$1"],
    [/^Обновил:\s*(.+)$/, "更新人：$1"],
    [/^·\s*Закрыт:\s*(.+)$/, "· 已关闭：$1"],
    [/^Перевозчик:\s*(.+)$/, "承运商：$1"],
    [/^Предложения по\s+(\S+)\s*—\s*SinoRus TradeLite$/, "报价对比 $1 — SinoRus TradeLite"],
    [/^Заказ\s+(\S+)\s*—\s*SinoRus TradeLite$/, "订单 $1 — SinoRus TradeLite"],
    [/^Документы\s+(\S+)\s*—\s*SinoRus TradeLite$/, "单证 $1 — SinoRus TradeLite"],
    [/^Отгрузка\s+(\S+)\s*—\s*SinoRus TradeLite$/, "运单 $1 — SinoRus TradeLite"],
    [/^Чат\s+(\S+)\s*—\s*SinoRus TradeLite$/, "会话 $1 — SinoRus TradeLite"],
    [/^Сверка\s+(\S+)\s*—\s*SinoRus TradeLite$/, "对账 $1 — SinoRus TradeLite"],
    [/^Инциденты\s+(\S+)\s*—\s*SinoRus TradeLite$/, "异常 $1 — SinoRus TradeLite"],
  ];

  const STATUS_CODE_MAP = {
    prepared: ["Подготовлено", "待发运", "Prepared"],
    dispatched: ["Отгружено", "已出库", "Dispatched"],
    in_transit: ["В пути", "在途中", "In Transit"],
    at_border: ["На границе", "到达口岸", "At Border"],
    border_cleared: ["Выпущено", "已放行", "Cleared"],
    customs: ["Таможня", "清关中", "Customs"],
    customs_cleared: ["Выпущено", "已放行", "Customs Cleared"],
    delivered: ["Доставлено", "已签收", "Delivered"],
    uploaded: ["Загружен", "待审核", "Pending Review"],
    verified: ["Проверен", "已核验", "Verified"],
    rejected: ["Отклонён", "已驳回", "Rejected"],
    open: ["Открыт", "进行中", "Open"],
    draft: ["Черновик", "草稿", "Draft"],
    quoted: ["Есть предложения", "已有报价", "Quoted"],
    confirmed: ["Подтверждён", "已确认", "Confirmed"],
    cancelled: ["Отменён", "已取消", "Cancelled"],
    created: ["Создано", "已创建", "Created"],
    customs_hold: ["Задержка таможни", "海关查验", "Customs Hold"],
    pending: ["Ожидает оплаты", "待付款", "Pending"],
    paid: ["Оплачен", "已结算", "Paid"],
    partial: ["Частично", "部分付款", "Partial"],
    in_progress: ["В работе", "履约中", "In Progress"],
    completed: ["Завершён", "已完结", "Completed"],
    doc_uploaded: ["Новый документ", "新单证待审", "New Doc"],
    resolved: ["Закрыт", "已关闭", "Resolved"],
    company_review: ["Верификация", "资质审核", "Verification"],
    company_verified: ["Подтверждено", "认证通过", "Verified"],
    new_message: ["Сообщение", "新消息", "Message"],
    incident: ["Инцидент", "异常告警", "Incident"],
    shipment: ["Логистика", "物流动态", "Logistics"],
    payment_confirmed: ["Оплата", "付款确认", "Payment"],
    payment_due: ["К оплате", "待付款", "Payment Due"],
    doc_verified: ["Документ ОК", "单证通过", "Doc Approved"],
    doc_rejected: ["Документ отклонён", "单证驳回", "Doc Rejected"],
    info: ["Инфо", "系统通知", "Info"],
    offer_accepted: ["Оферта", "中标通知", "Offer Won"],
    new_offer: ["Новая оферта", "新报价", "New Offer"],
    new_rfq: ["Новый RFQ", "新询价", "New RFQ"],
  };

  const RU_TO_EN = {
    // Top bar & Sidebar
    "Найти": "Search",
    "Задачи": "Tasks",
    "Выйти": "Logout",
    "Вход": "Login",
    "Регистрация": "Register",
    "Поиск по заказам, RFQ, документам (клавиша /)": "Search orders, RFQs, docs (press /)...",
    "Поиск": "Search",
    "Основное": "Core Trade",
    "Финансы": "Finance",
    "Система": "Administration",
    "Дашборд": "Dashboard",
    "Профиль": "Profile",
    "Каталог": "Catalog",
    "Запросы RFQ": "RFQs & Quotes",
    "Заказы": "Orders",
    "Логистика": "Logistics",
    "Документы": "Documents",
    "Сообщения": "Messages",
    "Аналитика": "Analytics",
    "Расчёты": "Payments",
    "Пользователи и права": "Users & RBAC",
    "Справочники и журнал": "Dictionaries & Logs",
    "SinoRus TradeLite v1.0 · ВлГУ ПРИк-223 · Соответствие 152-ФЗ / 149-ФЗ / PIPL": "SinoRus TradeLite v1.0 · VlSU PRIk-223 · 152-FZ / 149-FZ / PIPL Compliant",

    // Roles & Badges
    "Покупатель": "Buyer",
    "Поставщик": "Supplier",
    "Логистический оператор": "Logistics",
    "Таможенный представитель": "Customs Broker",
    "Финансовый специалист": "Finance",
    "Администратор платформы": "Platform Admin",
    "Суперадмин": "Superadmin",
    "Оператор": "Ops Admin",
    "Вы": "You",
    "Текущий": "Current",

    // Common buttons & table headers
    "Сброс": "Reset",
    "Фильтр": "Filter",
    "Сохранить": "Save",
    "Отмена": "Cancel",
    "Удалить": "Delete",
    "Правка": "Edit",
    "Изменить": "Edit",
    "Активировать": "Activate",
    "Заблокировать": "Suspend",
    "Сменить роль": "Change Role",
    "Сброс пароля": "Reset Password",
    "Создать": "Create",
    "Подтвердить": "Approve",
    "Отклонить": "Reject",
    "Проверено": "Approve",
    "Снять": "Revoke",
    "Отвязать": "Unbind",
    "Отозвать согласие": "Revoke Consent",
    "Восстановить": "Restore",
    "Сравнение": "Compare",
    "Сверка": "Reconcile",
    "Чек-лист": "Checklist",
    "Файл": "Download",
    "Экспорт CSV": "Export CSV",
    "Экспорт аудита CSV": "Export Audit CSV",
    "К списку": "Back to List",
    "К заказу": "Back to Order",
    "К аналитике": "Analytics",
    "К реестру RFQ": "Back to RFQs",
    "Все диалоги": "All Chats",
    "Все заказы →": "All Orders →",
    "Все задачи →": "All Tasks →",
    "Все отгрузки →": "All Shipments →",
    "Все документы →": "All Documents →",
    "Назад": "Prev",
    "Вперёд": "Next",
    "Номер": "Number",
    "Номер счёта": "Invoice #",
    "Товар": "Product",
    "Объём": "Quantity",
    "Объём и цена": "Qty & Target",
    "Целевая цена": "Target Price",
    "Цена": "Price",
    "Сумма": "Amount",
    "Валюта": "Currency",
    "Способ": "Method",
    "Статус": "Status",
    "Действия": "Actions",
    "Действие": "Action",
    "Заказ": "Order",
    "Покупатель": "Buyer",
    "Поставщик": "Supplier",
    "Перевозчик": "Carrier",
    "Партия": "Batch",
    "Трек / ТС": "Tracking / Vehicle",
    "Тип документа": "Document Type",
    "Срок": "Expiry",
    "Срок (дн.)": "Lead Days",
    "Рейтинг": "Score",
    "Дедлайн": "Deadline",
    "Действительно до": "Valid Until",
    "Предложения": "Offers",
    "Логин": "Username",
    "ФИО": "Full Name",
    "Эл. почта": "Email",
    "Телефон": "Phone",
    "Язык интерфейса": "Interface Language",
    "Компания": "Company",
    "Компания (RU)": "Company (RU)",
    "Компания (CN)": "Company (CN)",
    "Страна": "Country",
    "ИНН": "Tax ID (INN)",
    "Юр. адрес": "Legal Address",
    "Роль": "Role",
    "Доступ": "Access",
    "Сотр.": "Staff",
    "Регистрация": "Registered",
    "Время": "Time",
    "Инициатор": "Actor",
    "Объект": "Target",
    "Детали": "Details",
    "Пользователь": "User",
    "Сущность": "Entity",
    "Этап": "Stage",
    "План": "Planned",
    "Факт": "Actual",
    "Исполнитель": "Assignee",
    "Кол-во заказов": "Orders",
    "Наименование (RU / CN)": "Product Name",
    "Код ТН ВЭД": "HS Code",
    "Категория": "Category",
    "MOQ": "Min Order Qty (MOQ)",
    "Код": "Code",
    "Название RU": "Russian Name",
    "Название CN": "Chinese Name",
    "Обяз.": "Req.",

    // Statuses & States
    "Все": "All",
    "Все статусы": "All Statuses",
    "Все роли": "All Roles",
    "Все категории": "All Categories",
    "Все статусы верификации": "All Verification Statuses",
    "Активен": "Active",
    "Заблокирован": "Suspended",
    "Подтверждена": "Verified",
    "На проверке": "Pending Review",
    "Открыт": "Open",
    "Закрыт": "Closed",
    "Черновик": "Draft",
    "Есть предложения": "Quoted",
    "Подтверждён": "Confirmed",
    "Отменён": "Cancelled",
    "В работе": "In Progress",
    "Отгружен": "Dispatched",
    "Таможня": "Customs",
    "Доставлен": "Delivered",
    "Завершён": "Completed",
    "Ожидает оплаты": "Pending",
    "Частично оплачен": "Partial",
    "Оплачен": "Paid",
    "Новое": "Unread",
    "Прочитано": "Read",
    "Тип": "Type",
    "Оферты": "Offers",
    "Верификация": "Verification",
    "Оплата": "Payments",
    "Открыть профиль компании": "Open company profile",
    "Перейти к верификации (M11)": "Review company (M11)",
    "Администратор платформы подтвердил реквизиты вашей компании.": "Platform administrator has verified your company details.",
    "Просрочен": "Expired",
    "Истекло": "Expired",
    "Истёк": "Expired",
    "Рекомендуем": "Recommended",
    "Быстрый срок": "Fastest",
    "Выполнено": "Complete",
    "Задержка": "Delay",
    "Россия": "Russia",
    "Китай": "China",

    // Page headings & tabs
    "Рабочий дашборд": "Operations Dashboard",
    "Глобальный поиск": "Global Search",
    "Профиль и организация": "Profile & Organization",
    "Профиль и компания": "Profile & Company",
    "Безопасность и пароль": "Security & Password",
    "Согласия и устройства": "Consents & Devices",
    "Личные данные": "Personal Info",
    "Организация и роль": "Organization & Role",
    "Смена пароля": "Change Password",
    "Обновить пароль": "Update Password",
    "Согласия 152-ФЗ": "Data Consents (152-FZ / PIPL)",
    "Мобильные устройства (RN и Android)": "Mobile Devices (RN & Android)",
    "Согласие на обработку ПДн (152-ФЗ / PIPL)": "Personal Data Processing Consent (152-FZ / PIPL)",
    "Согласие на трансграничный обмен данными по сделкам": "Cross-Border Trade Data Exchange Consent",
    "Обработка ФИО, контактов и реквизитов для работы в системе.": "Allows processing your name, contacts, and company credentials.",
    "Передача данных заказов и документов участникам сделки РФ ↔ КНР.": "Allows sharing order and customs documents across RU ↔ CN trade parties.",
    "Каталог номенклатуры": "Bilingual Product Catalog",
    "Добавить товар": "Add Product",
    "Реестр запросов цены (RFQ)": "RFQ & Procurement Registry",
    "Новый RFQ": "New RFQ",
    "Создать запрос RFQ": "New RFQ",
    "Создание запроса цены (RFQ)": "Create New RFQ",
    "Опубликовать запрос": "Publish RFQ",
    "Коммерческие предложения поставщиков": "Supplier Quotations",
    "По цене": "By Price",
    "По сроку": "By Lead Time",
    "Подать предложение": "Submit Offer",
    "Подать коммерческое предложение": "Submit Supplier Offer",
    "Отправить предложение": "Submit Offer",
    "Подтвердить и создать заказ": "Accept & Create Order",
    "Отменить RFQ": "Cancel RFQ",
    "Реестр заказов": "Orders Registry",
    "Шесть этапов исполнения заказа": "6-Stage Order Fulfillment",
    "Подтвердить завершение": "Confirm Completion",
    "Регистрация инцидента": "Report Incident",
    "Зарегистрировать инцидент": "Submit Incident",
    "Журнал инцидентов": "Incident Log",
    "Повреждение груза": "Cargo Damage",
    "Задержка на границе": "Border Delay",
    "Расхождение в документах": "Document Mismatch",
    "Проверка упаковки": "Packaging Check",
    "Прочее": "Other",
    "Реестр партий отгрузки": "Shipments & Border Registry",
    "Новая отгрузка": "New Shipment",
    "История трекинга": "Cross-Border Tracking Timeline",
    "Добавить событие маршрута": "Add Tracking Milestone",
    "Обновить трекинг": "Update Tracking",
    "Документы заказа": "Order Documents",
    "Центр документов (M6)": "Customs Documents Center",
    "Загрузить документ": "Upload Document",
    "Чек-лист обязательных документов": "Mandatory Document Checklist",
    "Чат RU↔ZH": "Bilingual Chat",
    "Центр диалогов (M7)": "Bilingual Deal Chats",
    "Шаблоны:": "Templates:",
    "Упаковочный лист": "Packing List",
    "Отгрузка": "Dispatched",
    "Выпуск таможни": "Customs Cleared",
    "Платёжка": "Payment Slip",
    "Приёмка груза": "Delivered OK",
    "Перевести": "Translate",
    "Отправить": "Send",
    "Центр задач и уведомлений": "Tasks & Notifications",
    "Прочитать все": "Mark All Read",
    "Очистить прочитанные": "Clear Read",
    "Аналитика и отчётность": "Analytics & Reports",
    "Аналитика и отчётность (M9)": "Analytics & Reports",
    "Перейти к верификации": "Review Company",
    "К верификации →": "Review Company →",
    "Объём заказов": "Total Order Volume",
    "Подтверждённые оплаты": "Confirmed Payments",
    "Всего заказов": "Total Orders",
    "Инциденты": "Incidents",
    "Инцидентов": "Incidents",
    "Отгрузок в пути": "Active shipments",
    "Оперативный контроль": "Live tracking",
    "Объём заказов по статусам": "Order Volume by Status",
    "Структура платежей": "Payment Status Breakdown",
    "Сводная таблица по статусам заказов": "Orders Summary by Status",
    "Реестр счетов и платежей": "Invoices & Payments",
    "Выставить счёт": "Create Invoice",
    "Создать счёт": "Submit Invoice",
    "Подтвердить оплату": "Confirm Payment",
    "Счёт PDF": "Invoice PDF",
    "Банковский перевод": "Bank Transfer",
    "Аккредитив (L/C)": "Letter of Credit (L/C)",
    "Эскроу": "Escrow",
    "Управление пользователями и ролями (RBAC)": "Users & RBAC Management",
    "Справочники и аудит": "Dictionaries & Audit",
    "Пользователи и роли": "Users & Roles",
    "Компании и верификация": "Companies & Verification",
    "Новый администратор": "Add Ops Admin",
    "Новый оператор платформы": "New Platform Ops Admin",
    "Системные справочники и журнал аудита": "Dictionaries & Audit Logs",
    "Типы документов": "Document Types",
    "Категории товаров": "Product Categories",
    "Журнал аудита": "Security Audit Log",
    "Журнал аудита (AuditLog)": "Security Audit Log",
    "Офлайн-синхронизация": "Mobile Sync Log",
    "Офлайн-синхронизация (SyncLog)": "Mobile Sync Log",
    "Добавить тип документа": "Add Document Type",
    "Добавить категорию": "Add Category",
    "Добавить категорию товаров": "Add Product Category",

    // KPI & Dashboard
    "Активные заказы": "Active Orders",
    "Непрочитанные задачи": "Unread Tasks",
    "Центр уведомлений": "Notification Center",
    "К оплате (CNY)": "Pending Payments (CNY)",
    "Сертификаты ≤30 дн.": "Expiring Docs (≤30d)",
    "Контроль сроков": "Expiry Monitor",
    "Распределение заказов по этапам": "Orders by Stage",
    "Последние заказы": "Recent Orders",
    "Уведомления и задачи": "Notifications & Tasks",
    "Активные отгрузки": "Active Shipments",
    "Сроки документов (≤30 дн.)": "Expiring Documents (≤30d)",

    // Empty states & misc
    "Заказов пока нет.": "No orders yet.",
    "Нет новых уведомлений.": "No notifications.",
    "Нет активных отгрузок.": "No active shipments.",
    "Все документы действительны.": "All documents are valid.",
    "Запросов нет.": "No RFQs found.",
    "Предложений пока нет.": "No supplier offers yet.",
    "Платежей нет.": "No invoices or payments yet.",
    "Документы не найдены.": "No documents found.",
    "Товары не найдены.": "No products found.",
    "Пользователи не найдены.": "No users found.",
    "Компании не найдены.": "No companies found.",
    "Записей аудита нет.": "No audit log entries.",
    "Записей синхронизации нет.": "No sync log entries.",
    "Сообщений пока нет.": "No messages yet.",
    "Задач и уведомлений нет.": "No tasks or notifications.",
    "Нет привязанных устройств.": "No bound mobile devices.",
    "Записей нет.": "No records.",
    "Нет данных.": "No data.",
    "Нет совпадений": "No matches",
    "Профиль обновлён.": "Profile updated.",
    "Вы вышли из системы.": "You have signed out.",
    "Смена пароля": "Change Password",
    "Текущий пароль": "Current Password",
    "Новый пароль": "New Password",
    "Подтверждение нового пароля": "Confirm New Password",

    // Demo Companies, Users, Categories, Document Types & Stages
    "ООО «ВладимирТекстильИмпорт»": "Vladimir Textile Import LLC",
    "Хэйлунцзян Текстиль": "Heilongjiang Textile Co., Ltd.",
    "ООО «ЕвразияТрансЛогистик»": "Eurasia Trans Logistics LLC",
    "Оператор платформы SinoRus TradeLite": "SinoRus TradeLite Platform Operations",
    "Иван Иванов": "Ivan Ivanov",
    "Ли Вэй (Li Wei)": "Li Wei",
    "Сергей Петров": "Sergey Petrov",
    "Елена Смирнова": "Elena Smirnova",
    "Ольга Соколова": "Olga Sokolova",
    "Янь Яо": "Yan Yao",
    "Дмитрий Морозов": "Dmitry Morozov",
    "Текстильное сырьё": "Textile Raw Materials",
    "Электронные компоненты": "Electronic Components",
    "Промышленное оборудование и подшипники": "Industrial Equipment & Bearings",
    "Автозапчасти и метизы": "Auto Parts & Hardware",
    "Товары народного потребления": "Consumer Goods",
    "Сертификат происхождения": "Certificate of Origin",
    "Внешнеторговый контракт": "Foreign Trade Contract",
    "Коммерческий инвойс": "Commercial Invoice",
    "Упаковочный лист": "Packing List",
    "Хлопковое волокно, сорт 2": "Cotton Fiber, Grade 2",
    "Согласование заказа": "Order Confirmation",
    "Производство": "Production",
    "Упаковка и маркировка": "Packaging & Labeling",
    "Отгрузка со склада": "Warehouse Dispatch",
    "Таможенная очистка": "Customs Clearance",
    "Доставка получателю": "Final Delivery",
    "Расчёты и закрытие": "Settlement & Closing",
    "Подтверждение RFQ": "RFQ Confirmation",
    "Отгрузка и транзит": "Dispatch & Transit",
    "Поиск по номеру, названию, коду категории": "Search by number, product, category...",
    "Поиск по названию (RU/CN), ТН ВЭД, поставщику": "Search by name, HS code, supplier...",
    "Поиск по логину, ФИО, компании": "Search by username, name, company...",
    "Поиск по названию, ИНН, адресу": "Search by company name, tax ID, address...",
    "Поиск по номеру счёта, заказу, референсу": "Search by invoice #, order #, bank ref...",
    "Поиск по партии, заказу, трек-номеру, ТС": "Search by batch, order, tracking, vehicle...",
    "Поиск по коду или названию": "Search by code or name...",
    "Поиск по номеру заказа, типу документа, SHA-256": "Search by order #, doc type, SHA-256...",
    "Поиск в переписке": "Search messages...",
    "Номер заказа, RFQ, трек-номер, код ТН ВЭД, тип документа, компания": "Order #, RFQ, tracking, HS code, document, company...",
    "Введите ключевое слово для поиска по платформе": "Enter a keyword to search across the platform",
    "Поддерживается поиск по номерам сделок, трек-номерам, кодам ТН ВЭД, типам документов и названиям компаний (RU/CN).": "Search by deal numbers, tracking IDs, HS codes, document types, and company names.",

    // Full-site remaining UI strings (M0-M11 complete coverage)
    "Раздел": "Scope",
    "Платежи": "Payments",
    "TR-2026 (Заказы и RFQ)": "TR-2026 (Orders & RFQs)",
    "PL (Отгрузки)": "PL (Shipments)",
    "INV (Инвойсы и счета)": "INV (Invoices & Bills)",
    "CERT (Сертификаты)": "CERT (Certificates)",
    "ТН ВЭД 520 (Текстиль)": "HS 520 (Textiles)",
    "Отгрузки": "Shipments",
    "Отгрузки в пути": "Active Shipments",
    "В ожидании": "Pending",
    "Ожидают проверки": "Pending Review",
    "Проверены": "Verified",
    "Отклонены": "Rejected",
    "Истекают ≤30 дн.": "Expiring ≤30d",
    "≤30 дн.": "≤30d",
    "Все платежи": "All Payments",
    "Пользователи и RBAC": "Users & RBAC",
    "К заказам": "Back to Orders",
    "К запросам RFQ": "Back to RFQs",
    "К платежам": "Back to Payments",
    "На главную": "Back to Dashboard",
    "КОММЕРЧЕСКИЙ СЧЁТ": "COMMERCIAL INVOICE",
    "Печать": "Print",
    "Сумма заказа": "Order Amount",
    "Сумма контракта": "Contract Amount",
    "Остаток (сальдо)": "Balance Due",
    "Дата оплаты": "Paid At",
    "Подтвердил": "Confirmed By",
    "Референс": "Bank Ref",
    "Банковский референс": "Bank Reference",
    "Способ оплаты": "Payment Method",
    "Статус оплаты": "Payment Status",
    "Детализация платежей по заказу": "Order Payment Breakdown",
    "Платежей по этому заказу пока нет.": "No payments recorded for this order yet.",
    "Счёт": "Invoice",
    "Подпись": "Signature",
    "Сверка": "Reconcile",
    "Открыть": "Open",
    "Открыть чат": "Open Chat",
    "Закрыть": "Resolve",
    "Запрос RFQ": "Request Quote",
    "Статус RFQ": "RFQ Status",
    "Лучшая цена": "Best Price",
    "Сначала новые": "Newest First",
    "MOQ по возрастанию": "MOQ: Low to High",
    "По названию": "By Name",
    "Мои": "Mine",
    "Этапы": "Stages",
    "Этапы не заданы.": "No stages defined.",
    "Прогресс этапов": "Stage Progress",
    "Открытые инциденты": "Open Incidents",
    "Инцидентов по данному заказу нет.": "No incidents for this order.",
    "Тип инцидента": "Incident Type",
    "Описание проблемы": "Issue Description",
    "Описание": "Description",
    "Фото": "Photo",
    "Ссылка на фото": "Photo URL (optional)",
    "SHA-256 / Размер": "SHA-256 / Size",
    "Загружен": "Uploaded",
    "Загрузить (SHA-256)": "Upload (SHA-256)",
    "Файл документа (PDF/JPG/PNG)": "Document File (PDF/JPG/PNG)",
    "Документы не загружены.": "No documents uploaded yet.",
    "Реестр документов и соответствия": "Documents & Compliance Registry",
    "Срок действия": "Expiry Date",
    "Срок действия до": "Valid Until",
    "Обязательный": "Required",
    "Партия отгрузки": "Shipment Batch",
    "Создание партии отгрузки": "Create Shipment Batch",
    "Создать отгрузку": "Create Shipment",
    "Отгрузок нет.": "No shipments found.",
    "Событий маршрута пока нет.": "No tracking events yet.",
    "Статус маршрута": "Route Status",
    "Трекинг": "Tracking",
    "ТС / Трек": "Vehicle / Tracking",
    "Номер ТС": "Vehicle Plate #",
    "Трек-номер": "Tracking Number",
    "Локация": "Location",
    "Подготовлено": "Prepared",
    "Отгружено": "Dispatched",
    "Отгружено со склада": "Dispatched from Warehouse",
    "В пути": "In Transit",
    "На границе": "At Border",
    "На пункте пропуска": "At Border Crossing",
    "Таможня пройдена": "Customs Cleared",
    "Выпущено": "Released",
    "Доставлено": "Delivered",
    "Двуязычные диалоги сделок (RU↔ZH)": "Bilingual Deal Chats (RU↔ZH)",
    "Диалоги по заказам": "Order Conversations",
    "Активных диалогов пока нет.": "No active conversations yet.",
    "Начать диалог по заказу": "Start Chat for Order",
    "Все ваши заказы уже имеют диалоги.": "All your orders already have active chats.",
    "Сообщение": "Message",
    "Сообщений пока нет": "No messages yet",
    "Введите сообщение": "Type a message...",
    "Язык оригинала": "Source Language",
    "Язык перевода": "Target Language",
    "Поменять языки": "Swap Languages",
    "Русский": "Russian",
    "Китайский": "Chinese",
    "Задачи и уведомления": "Tasks & Notifications",
    "Заказов нет.": "No orders found.",
    "Наименование товара": "Product Name",
    "Наименование (RU)": "Name (RU)",
    "Наименование (CN)": "Name (CN)",
    "Код категории": "Category Code",
    "Плановое количество": "Planned Quantity",
    "Мин. объём": "Min Qty (optional)",
    "Макс. объём": "Max Qty (optional)",
    "Единица изм.": "Unit",
    "Выберите или введите (шт., кг, м...)": "Select or type a unit (pcs, kg, m...)",
    "Базис поставки (Incoterms)": "Incoterms",
    "Срок приёма предложений": "Offer Deadline",
    "Цена предложения": "Offer Price",
    "Мин. партия (MOQ)": "Min Order Qty (MOQ)",
    "Минимальный заказ (MOQ)": "Minimum Order Qty (MOQ)",
    "Срок поставки (дн.)": "Lead Time (days)",
    "FOB (Франко борт)": "FOB (Free On Board)",
    "CIF (Стоимость, страхование и фрахт)": "CIF (Cost, Insurance & Freight)",
    "EXW (Франко завод)": "EXW (Ex Works)",
    "FCA (Франко перевозчик)": "FCA (Free Carrier)",
    "CFR (Стоимость и фрахт)": "CFR (Cost & Freight)",
    "CPT (Фрахт оплачен до)": "CPT (Carriage Paid To)",
    "CIP (Фрахт и страхование оплачены до)": "CIP (Carriage & Insurance Paid)",
    "DAP (Поставка в месте назначения)": "DAP (Delivered At Place)",
    "DPU (Поставка на месте выгрузки)": "DPU (Delivered at Place Unloaded)",
    "DDP (Поставка с оплатой пошлин)": "DDP (Delivered Duty Paid)",
    "Вход в SinoRus TradeLite": "Sign in to SinoRus TradeLite",
    "Платформа трансграничной торговли РФ ↔ КНР": "RU ↔ CN Cross-Border B2B Trade Platform",
    "Войти": "Sign In",
    "Нет аккаунта?": "Don't have an account?",
    "Уже есть аккаунт?": "Already have an account?",
    "Регистрация компании": "Company Registration",
    "Регистрация компании и согласия 152-ФЗ": "Company Registration & 152-FZ Consents",
    "Создайте учётную запись участника платформы с привязкой к организации и гранулярным согласием на обработку ПДн.": "Create a platform account linked to your organization with 152-FZ / PIPL consent.",
    "Зарегистрировать": "Register",
    "Учётная запись": "Account",
    "Организация": "Organization",
    "Название компании (RU)": "Company Name (RU)",
    "Название компании (CN)": "Company Name (CN)",
    "Страна регистрации": "Country of Registration",
    "Роль участника": "Participant Role",
    "Пароль": "Password",
    "Пароль (мин. 8 симв.)": "Password (min 8 chars)",
    "Подтверждение пароля": "Confirm Password",
    "Повторите новый пароль": "Repeat New Password",
    "Согласия 152-ФЗ и PIPL": "152-FZ & PIPL Consents",
    "Согласие на обработку ПДн (152-ФЗ ст. 9)": "Consent to Personal Data Processing (152-FZ)",
    "Согласие на обмен реквизитами сделки РФ↔КНР": "Consent to RU↔CN Trade Data Exchange",
    "Не назначена": "Not assigned",
    "Нет": "No",
    "Обновить": "Update",
    "Режим закрытых торгов": "Sealed-Bid Mode",
    "Ограничение доступа": "Access Restricted",
    "Режим чтения": "Read-Only Mode",
    "Ограничение обмена": "Exchange Restricted",
    "Ожидает верификации": "Pending Verification",
    "Ожидают верификации": "Pending Verification",
    "Доступ запрещён": "Access Denied",
    "У вашей роли недостаточно прав для просмотра этой страницы.": "Your role does not have permission to view this page.",
    "Страница не найдена": "Page Not Found",
    "Запрошенная сделка или страница не найдена в системе.": "The requested deal or page was not found.",
    "Внутренняя ошибка сервера": "Internal Server Error",
    "Произошла временная ошибка. Повторите попытку позже.": "A temporary error occurred. Please try again later.",
    "Код (PHYTO)": "Code (e.g. PHYTO)",
    "Код (CAT-06)": "Code (e.g. CAT-06)",
    "Фильтр action...": "Filter by action...",
    "Склад консолидации Харбин": "Harbin Consolidation Warehouse",
    "МАПП Маньчжурия": "Manzhouli Border Crossing",
    "МАПП Забайкальск": "Zabaykalsk Border Crossing",
    "Логистический хаб Новосибирск": "Novosibirsk Logistics Hub",
    "Таможенный терминал Москва": "Moscow Customs Terminal",
    "Склад получателя Владимир": "Vladimir Destination Warehouse",
    "шт.": "pcs",
    "компл.": "set",
    "кг": "kg",
    "т": "t",
    "м": "m",
    "рул.": "roll",
    "кор.": "box",
    "уп.": "pack",
    "боч.": "drum",
    "пал.": "pallet",
  };

  const EN_INLINE_ENTITIES = [
    ["ООО «ВладимирТекстильИмпорт»", "Vladimir Textile Import LLC"],
    ["Хэйлунцзян Текстиль", "Heilongjiang Textile Co., Ltd."],
    ["ООО «ЕвразияТрансЛогистик»", "Eurasia Trans Logistics LLC"],
    ["Оператор платформы SinoRus TradeLite", "SinoRus TradeLite Platform Operations"],
    ["Иван Иванов", "Ivan Ivanov"],
    ["Ли Вэй (Li Wei)", "Li Wei"],
    ["Сергей Петров", "Sergey Petrov"],
    ["Елена Смирнова", "Elena Smirnova"],
    ["Ольга Соколова", "Olga Sokolova"],
    ["Янь Яо", "Yan Yao"],
    ["Дмитрий Морозов", "Dmitry Morozov"],
    ["Сертификат происхождения", "Certificate of Origin"],
    ["Внешнеторговый контракт", "Foreign Trade Contract"],
    ["Коммерческий инвойс", "Commercial Invoice"],
    ["Упаковочный лист", "Packing List"],
    ["Текстильное сырьё", "Textile Raw Materials"],
    ["Электронные компоненты", "Electronic Components"],
    ["Промышленное оборудование и подшипники", "Industrial Equipment & Bearings"],
    ["Автозапчасти и метизы", "Auto Parts & Hardware"],
    ["Товары народного потребления", "Consumer Goods"],
    ["Хлопковое волокно, сорт 2", "Cotton Fiber, Grade 2"],
  ];

  const EN_REGEX_RULES = [
    [/^Всего запросов:\s*(\d+)$/, "Total RFQs: $1"],
    [/^Всего счетов:\s*(\d+)$/, "Total invoices: $1"],
    [/^Найдено позиций:\s*(\d+)$/, "Total products: $1"],
    [/^Стр\.\s*(\d+)\s*из\s*(\d+)$/, "Page $1 of $2"],
    [/^Непрочитанные\s*\((\d+)\)$/, "Unread ($1)"],
    [/^Документы\s*\((\d+)\)$/, "Documents ($1)"],
    [/^(\d+)\s*предл\.$/, "$1 offer(s)"],
    [/^(\d+)\s*дн\.$/, "$1 d"],
    [/^(\d+)\s*откр\.$/, "$1 open"],
    [/^(\d+)\s*сообщ\.$/, "$1 msg(s)"],
    [/^([+-]?[\d.]+)%\s*к цели$/, "$1% vs target"],
    [/^до\s+(\S+)$/, "until $1"],
    [/^Инцидентов:\s*(\d+)$/, "Incidents: $1"],
    [/^Отгрузок в пути:\s*(\d+)$/, "Active shipments: $1"],
    [/^Оплачено:\s*([\d.]+)%$/, "Collected: $1%"],
    [/^Заказ\s+(\S+)\s*→$/, "Order $1 →"],
    [/^Заказ\s+(\S+)$/, "Order $1"],
    [/^Открыть\s+(\S+)$/, "Open $1"],
    [/^Новое сообщение по заказу\s+(\S+)$/, "New message on order $1"],
    [/^Новое предложение по\s+(\S+)$/, "New supplier offer for $1"],
    [/^Новый запрос RFQ\s+(\S+)$/, "New RFQ received: $1"],
    [/^Оферта принята:\s*(\S+)$/, "Offer accepted: $1"],
    [/^Компания\s+«(.+)»\s+верифицирована$/, "Company \"$1\" has been verified"],
    [/^Новая компания на верификацию:\s*(.+)$/, "New company pending verification: $1"],
    [/^Инцидент по заказу\s+(\S+)$/, "Order incident: $1"],
    [/^Оплата по счёту\s+(\S+)\s+подтверждена$/, "Payment confirmed for invoice $1"],
    [/^Подтвердить оплату по счёту\s+(\S+)$/, "Confirm payment for invoice $1"],
    [/^Ожидается подтверждение оплаты на сумму\s+(.+)$/, "Awaiting payment confirmation for $1"],
    [/^Отгрузка\s+(\S+):\s*(.+)$/, "Shipment $1: $2"],
    [/^Категория:\s*(.+)$/, "Category: $1"],
    [/^Диапазон:\s*(.+)$/, "Range: $1"],
    [/^Сравнение предложений по\s+(\S+)$/, "Compare Offers — $1"],
    [/^Двуязычный чат сделки\s+(\S+)\s*\(RU↔ZH\)$/, "Bilingual Deal Chat — $1 (RU↔ZH)"],
    [/^Инциденты по заказу\s+(\S+)$/, "Order Incidents — $1"],
    [/^Карточка отгрузки\s+(.+)$/, "Shipment $1"],
    [/^Комплект документов по\s+(\S+)$/, "Documents — $1"],
    [/^Обязательные документы:\s*(.+)$/, "Required docs: $1"],
    [/^Автор:\s*(.+)$/, "By: $1"],
    [/^Обновил:\s*(.+)$/, "Updated by: $1"],
    [/^Перевозчик:\s*(.+)$/, "Carrier: $1"],
    [/^Участники:\s*$/, "Participants: "],
    [/^(\d+)\s*ждёт$/, "$1 pending"],
    [/^Компании, ожидающие верификации\s*\((\d+)\)$/, "Pending Companies ($1)"],
    [/^([А-Яа-яЁё\s]+)\s*\((\d+)\)$/, (_, lbl, n) => `${RU_TO_EN[lbl.trim()] || lbl.trim()} (${n})`],
  ];

  const HAS_CYR = /[А-Яа-яЁё]/;
  const HAS_CJK = /[\u4e00-\u9fff]/;
  const PREFIX_RE = /^((?:M\d+|R\d+|P-\d+|\d+\.|[A-Z0-9_-]{2,16}\s+—|[+←⬇🔍🖨⚡🔒📷])\s+)/u;

  function translateRuToEn(ruText) {
    if (!ruText) return ruText;
    const t = ruText.trim();
    if (RU_TO_EN[t]) return RU_TO_EN[t];

    // Preserve prefix like "M0 ", "+ ", "← ", "⬇ ", "🔍 ", "🖨 "
    const pfx = t.match(PREFIX_RE);
    if (pfx) {
      const rest = t.slice(pfx[1].length).trim();
      if (RU_TO_EN[rest]) return pfx[1] + RU_TO_EN[rest];
      for (const [re, rep] of EN_REGEX_RULES) {
        if (re.test(rest)) return pfx[1] + rest.replace(re, rep);
      }
    }

    if (t.endsWith(":")) {
      const base = t.slice(0, -1).trim();
      if (RU_TO_EN[base]) return RU_TO_EN[base] + ":";
    }

    for (const [re, rep] of EN_REGEX_RULES) {
      if (re.test(t)) {
        let out = t.replace(re, rep);
        for (const [ruEnt, enEnt] of EN_INLINE_ENTITIES) {
          if (out.includes(ruEnt)) out = out.split(ruEnt).join(enEnt);
        }
        return out;
      }
    }

    let replaced = t;
    for (const [ruEnt, enEnt] of EN_INLINE_ENTITIES) {
      if (replaced.includes(ruEnt)) replaced = replaced.split(ruEnt).join(enEnt);
    }
    return replaced;
  }

  function localizeText(raw) {
    if (!raw || !raw.trim()) return raw;
    const leadWs = raw.match(/^\s*/)[0];
    const trailWs = raw.match(/\s*$/)[0];
    let trimmed = raw.trim();

    // 0. Raw status code mapping (RU / ZH / EN)
    const lower = trimmed.toLowerCase();
    if (STATUS_CODE_MAP[lower]) {
      const idx = isZh ? 1 : (isEn ? 2 : 0);
      return leadWs + STATUS_CODE_MAP[lower][idx] + trailWs;
    }

    // 1. Exact dictionary match first
    if (isZh && RU_TO_ZH[trimmed]) {
      return leadWs + RU_TO_ZH[trimmed] + trailWs;
    }
    if (isEn) {
      const enDirect = translateRuToEn(trimmed);
      if (enDirect !== trimmed) {
        return leadWs + enDirect + trailWs;
      }
    }

    // 2. Bilingual "Russian / Chinese" (or "RU / EN / ZH") split
    if (trimmed.includes(" / ") && HAS_CYR.test(trimmed) && HAS_CJK.test(trimmed)) {
      const parts = trimmed.split(" / ").map((s) => s.trim());
      const ruPart = parts.find((p) => HAS_CYR.test(p) && !HAS_CJK.test(p));
      const zhPart = parts.find((p) => HAS_CJK.test(p) && !HAS_CYR.test(p));
      if (ruPart && zhPart) {
        if (isZh) {
          const pfx = ruPart.match(PREFIX_RE);
          let out = pfx && !zhPart.startsWith(pfx[1].trim()) ? pfx[1] + zhPart : zhPart;
          if (trimmed.endsWith(":") && !out.endsWith(":") && !out.endsWith("：")) {
            out += "：";
          }
          return leadWs + out + trailWs;
        } else if (isEn) {
          let out = translateRuToEn(ruPart);
          if (trimmed.endsWith(":") && !out.endsWith(":")) {
            out += ":";
          }
          return leadWs + out + trailWs;
        } else {
          let out = ruPart;
          if (trimmed.endsWith(":") && !out.endsWith(":")) {
            out += ":";
          }
          return leadWs + out + trailWs;
        }
      }
    }

    // 3. Handle trailing colon on Russian-only labels in ZH mode (e.g. "Категория:")
    if (isZh && trimmed.endsWith(":")) {
      const base = trimmed.slice(0, -1).trim();
      if (RU_TO_ZH[base]) {
        return leadWs + RU_TO_ZH[base] + "：" + trailWs;
      }
    }

    // 4. Dynamic Russian patterns in ZH mode
    if (isZh && HAS_CYR.test(trimmed)) {
      for (const [re, rep] of ZH_REGEX_RULES) {
        if (re.test(trimmed)) {
          return leadWs + trimmed.replace(re, rep) + trailWs;
        }
      }
    }

    // 5. In pure RU/EN mode, hide pure-Chinese duplicate lines on error pages (403/404/500)
    if (!isZh && HAS_CJK.test(trimmed) && !HAS_CYR.test(trimmed)) {
      if (
        trimmed.startsWith("当前账号角色") ||
        trimmed.startsWith("您访问的页面") ||
        trimmed.startsWith("服务器暂时")
      ) {
        return "";
      }
    }

    return raw;
  }

  function shouldSkip(node) {
    let el = node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
    while (el) {
      const tag = el.tagName;
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "CODE" || tag === "PRE" || tag === "TEXTAREA") {
        return true;
      }
      if (el.hasAttribute && el.hasAttribute("data-keep-bilingual")) {
        return true;
      }
      el = el.parentElement;
    }
    return false;
  }

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (shouldSkip(node)) continue;
    const updated = localizeText(node.nodeValue);
    if (updated !== node.nodeValue) {
      node.nodeValue = updated;
    }
  }

  // Localize default unit input value (шт. <-> 件) and placeholders/titles
  document.querySelectorAll('input[name="unit"]').forEach((inp) => {
    if (isZh && inp.value.trim() === "шт.") {
      inp.value = "件";
    } else if (!isZh && inp.value.trim() === "件") {
      inp.value = "шт.";
    }
  });

  document.querySelectorAll("[placeholder], [title]").forEach((el) => {
    if (shouldSkip(el)) return;
    if (el.hasAttribute("placeholder")) {
      const p = el.getAttribute("placeholder");
      const np = localizeText(p);
      if (np !== p) el.setAttribute("placeholder", np);
    }
    if (el.hasAttribute("title")) {
      const t = el.getAttribute("title");
      const nt = localizeText(t);
      if (nt !== t) el.setAttribute("title", nt);
    }
  });

  if (document.title) {
    document.title = localizeText(document.title);
  }

  // 4. Localized date input display (ZH: 年/月/日 & YYYY年MM月DD日, RU: ДД.ММ.ГГГГ)
  document.querySelectorAll('input[type="date"]').forEach((inp) => {
    if (inp.closest(".tl-date-wrap")) return;
    const wrap = document.createElement("div");
    wrap.className = "tl-date-wrap";
    inp.parentNode.insertBefore(wrap, inp);
    wrap.appendChild(inp);

    const overlay = document.createElement("span");
    overlay.className = "tl-date-display";
    wrap.appendChild(overlay);

    const renderDate = () => {
      const val = inp.value; // YYYY-MM-DD
      if (!val) {
        overlay.textContent = isZh ? "年 / 月 / 日" : (isEn ? "YYYY-MM-DD" : "ДД.ММ.ГГГГ");
        overlay.classList.add("is-empty");
      } else {
        const [y, m, d] = val.split("-");
        overlay.textContent = isZh ? `${y}年${m}月${d}日` : (isEn ? `${y}-${m}-${d}` : `${d}.${m}.${y}`);
        overlay.classList.remove("is-empty");
      }
    };

    renderDate();
    inp.addEventListener("input", renderDate);
    inp.addEventListener("change", renderDate);
    inp.addEventListener("click", () => {
      if (typeof inp.showPicker === "function") {
        try {
          inp.showPicker();
        } catch (_) {}
      }
    });
  });

  // Global bilingual confirmation guard for high-risk actions
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-confirm-zh], [data-confirm-ru]");
    if (!btn) return;
    const msg = isZh ? (btn.dataset.confirmZh || btn.dataset.confirmRu) : (btn.dataset.confirmRu || btn.dataset.confirmZh);
    if (msg && !window.confirm(msg)) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  });
});
