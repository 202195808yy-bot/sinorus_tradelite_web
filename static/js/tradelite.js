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

  // 3. M0 Strict Single-Language Renderer (either 100% RU or 100% ZH)
  const lang = (document.body && document.body.dataset.lang) || "ru";
  const isZh = lang.toLowerCase().startsWith("zh");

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
    prepared: ["Подготовлено", "待发运"],
    dispatched: ["Отгружено", "已出库"],
    in_transit: ["В пути", "在途中"],
    at_border: ["На границе", "到达口岸"],
    border_cleared: ["Выпущено", "已放行"],
    customs: ["Таможня", "清关中"],
    customs_cleared: ["Выпущено", "已放行"],
    delivered: ["Доставлено", "已签收"],
    uploaded: ["Загружен", "待审核"],
    verified: ["Проверен", "已核验"],
    rejected: ["Отклонён", "已驳回"],
    open: ["Открыт", "处理中"],
    resolved: ["Закрыт", "已关闭"],
    company_review: ["Верификация", "资质审核"],
    company_verified: ["Подтверждено", "认证通过"],
    new_message: ["Сообщение", "新消息"],
    incident: ["Инцидент", "异常告警"],
    shipment: ["Логистика", "物流动态"],
    payment_confirmed: ["Оплата", "付款确认"],
    offer_accepted: ["Оферта", "中标通知"],
    new_offer: ["Новая оферта", "新报价"],
    new_rfq: ["Новый RFQ", "新询价"],
  };

  const HAS_CYR = /[А-Яа-яЁё]/;
  const HAS_CJK = /[\u4e00-\u9fff]/;
  const PREFIX_RE = /^((?:M\d+|R\d+|P-\d+|\d+\.|[A-Z0-9_-]{2,16}\s+—|[+←⬇🔍🖨⚡🔒📷])\s+)/;

  function localizeText(raw) {
    if (!raw || !raw.trim()) return raw;
    const leadWs = raw.match(/^\s*/)[0];
    const trailWs = raw.match(/\s*$/)[0];
    let trimmed = raw.trim();

    // 0. Raw status code mapping (both RU and ZH)
    const lower = trimmed.toLowerCase();
    if (STATUS_CODE_MAP[lower]) {
      return leadWs + STATUS_CODE_MAP[lower][isZh ? 1 : 0] + trailWs;
    }

    // 1. Exact dictionary match first
    if (isZh && RU_TO_ZH[trimmed]) {
      return leadWs + RU_TO_ZH[trimmed] + trailWs;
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
          // Preserve trailing colon if present on original string
          if (trimmed.endsWith(":") && !out.endsWith(":") && !out.endsWith("：")) {
            out += "：";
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

    // 5. In pure RU mode, hide pure-Chinese duplicate lines on error pages (403/404/500)
    if (!isZh && HAS_CJK.test(trimmed) && !HAS_CYR.test(trimmed)) {
      // Only strip known Chinese UI sentences, keep company/product data intact when inside tables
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
        overlay.textContent = isZh ? "年 / 月 / 日" : "ДД.ММ.ГГГГ";
        overlay.classList.add("is-empty");
      } else {
        const [y, m, d] = val.split("-");
        overlay.textContent = isZh ? `${y}年${m}月${d}日` : `${d}.${m}.${y}`;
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
