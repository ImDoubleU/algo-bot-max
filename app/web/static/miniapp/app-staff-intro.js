const staffIntroRoles = {
  teacher: [1, "преподавателя"],
  curator: [2, "куратора"],
  admin: [3, "администратора"],
  partner_director: [4, "директора"],
  superadmin: [5, "суперадминистратора"],
};

const staffIntroSteps = [
  { level: 1, title: "Имя, город и обновление", view: "dashboard", profileHeader: true,
    instruction: () => `Вверху видны ваше имя и выбранный город. Если у вас несколько городов, нажмите на название, чтобы выбрать нужный. ${usesTeacherMobileNavigation() && window.matchMedia("(max-width: 640px)").matches
      ? "На телефоне кнопка «Обновить» находится рядом с заголовком раздела «Ученики»."
      : "Кнопка «Обновить» загружает актуальные данные кабинета."}` },
  { level: 1, title: "Ученики", view: "wallet", nav: true, openList: true,
    targets: [".student-registry-controls", "#staffStudentHistory"],
    instruction: "Найдите ученика по имени или выберите группу в фильтре. Нажмите на строку, чтобы открыть его карточку." },
  { level: 1, title: "Карточка ученика", view: "wallet",
    nav: true, openProfile: true, workspace: ".student-profile-page",
    targets: ["[data-open-student-profile]", "#studentRegistrySearch", ".student-registry-heading"],
    instruction: () => canManageStudentRecords()
      ? "В карточке видны группа, преподаватель, связи с MAX, баланс и история. Менять данные можно во вкладке «Данные». «Назад» возвращает к списку учеников."
      : "Откройте «Астрокоины», чтобы проверить баланс и начисления ученика. «Назад» возвращает к списку." },
  { level: 1, title: "QR-код ученика", view: "dashboard", openQr: true, nav: true,
    tabSelector: "#dashboardQrTab",
    targets: [".teacher-qr-card:not(.is-unavailable)", "#dashboardQrTab"],
    available: hasStudentQrCapabilities,
    instruction: "В «Главная → QR-коды» найдите ребёнка, сверьте имя и группу, нажмите «Показать».",
    details: [
      "Ребёнок сканирует свой код на телефоне со своим аккаунтом MAX. Можно отправить ему ссылку из окна QR.",
      "В боте он нажимает «Начать», если кнопка появилась, затем «Открыть». Если родитель ещё не подключён, кабинет станет доступен после его входа.",
    ] },
  { level: 1, title: "Ссылка для родителя", view: "dashboard", openQr: true,
    targets: ["[data-open-parent-invitation]", ".teacher-qr-statuses", "#dashboardQrTab"],
    available: hasStudentQrCapabilities,
    instruction: "В списке «QR-коды» нажмите «Родитель не подключен» у нужного ребёнка.",
    details: [
      "Скопируйте персональную ссылку и передайте её родителю. Он открывает её из своего MAX и нажимает «Начать», если кнопка появилась, затем «Открыть».",
      "После входа родитель может сам показать ребёнку код в «Главная → QR-коды детей → Увеличить». У каждого свой аккаунт MAX.",
    ] },
  { level: 1, title: "Магазин", view: "store",
    targets: ["#productGrid [data-product-details]", "#catalogResultCount"],
    instruction: "Найдите товар через поиск или категории и откройте его карточку. Там видны цена в астрокоинах, наличие и описание. Ученик или родитель добавляет покупку кнопкой «В корзину»." },
  { level: 1, title: "Корзина ученика", view: "store",
    example: "/miniapp/static/assets/staff-intro-cart.png",
    instruction: "В корзине семья проверяет получателя, количество и итог в астрокоинах. После оформления статус покупки появится в «Заказах»." },
  { level: 1, newAt: [3, 4, 5], title: () => staffIntro.seen >= 3 ? "Заказы по городам" : "Выдать заказ",
    view: "orders", nav: true, workspace: true,
    instruction: () => {
      const role = primaryStaffRole();
      const scope = role === "superadmin" ? "Здесь видны заказы всех городов. " :
        role === "partner_director" ? "Здесь видны заказы ваших городов. " : "";
      if (staffIntro.seen >= 3) {
        return `${scope}Для настройки одного города выберите его в шапке и откройте «Управление».`;
      }
      if (canManageStudentRecords()) {
        return `${scope}Назначьте склад и отметьте доставку. Преподаватель принимает заказ на площадке и выдаёт ученику. Электронные заказы подтверждаются отдельно.`;
      }
      return "В «Заказах» нажмите «Принять заказ», когда получили его на площадке, и «Выдать ученику», когда передали покупку.";
    } },
  { level: 1, title: "Начислить астрокоины", view: "accrual", nav: true, workspace: true,
    instruction: "В «Начислениях» выберите группу, отметьте учеников и укажите причину. Проверьте сумму перед подтверждением." },
  { level: 1, title: "Обратная связь", view: "feedback", nav: true, workspace: true,
    available: canAccessFeedback,
    revealWorkspaceWhen: "#feedbackComposeForm",
    instruction: "Выберите группу и занятие, отметьте отсутствующих и нажмите «Подготовить сообщение». Проверьте текст и нажмите «Скопировать»." },
  { level: 2, title: "Отчёт по начислениям", view: "report", nav: true, workspace: true,
    instruction: "Откройте «Отчет АС». Выберите период, группу или преподавателя и проверьте начисления." },
  { level: 2, title: "Отправить рассылку", view: "broadcasts", nav: true, workspace: true,
    instruction: "В «Рассылках» выберите получателей и группы, напишите сообщение и проверьте, кому оно придёт." },
  { level: 3, title: "Управление городом", view: "admin", tab: "settings", nav: true,
    targets: () => window.matchMedia("(max-width: 720px)").matches
      ? ['[data-city-setting="bank"]', '[data-admin-tab="settings"]']
      : [".city-settings-grid"],
    instruction: "В «Управление → Настройки города» задайте ставку банка и срок доступа после выбытия. Там же открываются правила начислений, сотрудники, импорт учеников, товары, склады, площадки для рассылок и варианты сбора." },
  { level: 3, title: "Импорт данных", view: "admin", tab: "crm", nav: true,
    targets: ["#crmImportButton", ".crm-cell-errors", ".crm-preview-error", ".crm-import-controls"],
    instruction: "Скачайте шаблон, заполните его и нажмите «Выбрать XLSX». Система проверит файл и покажет, какие строки добавятся или изменятся.",
    details: ["Если есть ошибки, исправьте указанные ячейки и загрузите файл снова. Проверьте результат и нажмите «Импортировать»."] },
  { level: 3, title: "Приглашение сотрудника", view: "admin", tab: "staff", nav: true, openStaffInvitation: true,
    targets: [".staff-invitation-link-row", ".staff-invitation-controls", "#staffInviteButton"],
    instruction: "В «Сотрудниках» нажмите «Пригласить сотрудника». Выберите роль и нажмите «Создать ссылку». Затем скопируйте её и отправьте сотруднику лично.",
    details: ["Сотрудник открывает ссылку из своего MAX и нажимает «Начать», если появится кнопка. Ссылка действует 7 дней и рассчитана на одно подключение."] },
  { level: 3, title: "Групповое изменение учеников", view: "wallet",
    targets: [".student-bulk-toolbar", "[data-student-bulk-toggle]"],
    openList: true,
    instruction: "В «Учениках» выберите группу или преподавателя в фильтрах и нажмите «Выбрать». Отметьте нужных учеников по одному или нажмите «Выбрать по фильтру».",
    details: [
      "Нажмите «Изменить» и задайте общую группу, преподавателя, курс или площадку.",
      "Проверьте количество выбранных учеников перед сохранением. Остальные поля можно оставить «Без изменений».",
    ] },
  { level: 3, title: "Вкладка «Связи»", view: "admin", tab: "contacts", nav: true,
    targets: [".access-child[open] .access-child-links", ".access-connection-toolbar", '[data-admin-tab="contacts"]'],
    instruction: "В «Управление → Связи» найдите ученика по имени, группе или MAX ID. Раскройте его строку, чтобы увидеть аккаунты ученика и родителей, их MAX ID и статусы.",
    details: ["Через «Фильтры» можно найти семьи без подключения. Кнопка «Экспорт в Excel» выгружает список для проверки."] },
];

let staffIntro = null;
const staffIntroAcknowledged = new Map();
const staffIntroDismissed = new Set();
let staffIntroFrame = 0;
const staffIntroObserver = new MutationObserver(queueStaffIntroTarget);

function maybeShowStaffIntro({ manual = false, trigger = document.activeElement } = {}) {
  if (document.body.classList.contains("is-booting")) return;
  const role = primaryStaffRole();
  const spec = staffIntroRoles[role];
  if (!spec || !state.hasAccess || !["teacher", "admin"].includes(state.role)) {
    if (staffIntro) closeStaffIntro();
    return;
  }
  const account = apiContext.maxUserId;
  const seen = Math.max(state.staffIntroLevel || 0, staffIntroAcknowledged.get(account) || 0);
  const launchKey = `${account}:${role}`;
  if (staffIntro && (staffIntro.account !== account || staffIntro.role !== role || (!staffIntro.manual && seen >= spec[0]))) {
    closeStaffIntro();
  }
  if (staffIntro || (!manual && (seen >= spec[0] || staffIntroDismissed.has(launchKey))) || state.teacherProfileDialogOpen || !account ||
      apiContext.demoMode || qs(".dialog-backdrop:not([hidden]), dialog[open]")) return;

  const coveredLevel = manual ? 0 : seen;
  const views = roleViews(state.role);
  const steps = staffIntroSteps.filter((step) =>
    [step.level, ...(step.newAt || [])].some((level) => level > coveredLevel && level <= spec[0]) &&
    views.includes(step.view) &&
    (!step.available || step.available()));
  staffIntro = { account, role, level: spec[0], roleLabel: spec[1], seen: coveredLevel,
    steps, index: -1, manual, launchKey, trigger };
  staffIntroObserver.observe(qs(".app-shell"), {
    childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "open"],
  });
  qsa(".dialog-backdrop").forEach((dialog) => {
    staffIntroObserver.observe(dialog, { attributes: true, attributeFilter: ["hidden"] });
  });
  renderStaffIntro();
}

function renderStaffIntro() {
  const intro = staffIntro;
  const step = intro.steps[intro.index];
  const welcome = !step;
  const title = welcome
    ? (intro.seen ? `Новые возможности ${intro.roleLabel}` : `Кабинет ${intro.roleLabel}`)
    : (typeof step.title === "function" ? step.title() : step.title);
  const instruction = welcome
    ? "Ученики, начисления и другие разделы вашего кабинета."
    : (typeof step.instruction === "function" ? step.instruction() : step.instruction);
  const guide = qs("#staffIntroGuide");
  guide.classList.toggle("staff-intro-welcome", welcome);
  guide.classList.toggle("staff-intro-guide-example", Boolean(step?.example));
  guide.classList.remove("staff-intro-guide-above", "staff-intro-guide-left");
  guide.innerHTML = `
    <section class="staff-intro-panel" aria-labelledby="staffIntroTitle" ${welcome ? 'role="dialog" aria-modal="true"' : ""}>
      <header class="staff-intro-heading">
        <div>
          ${welcome ? "" : `<span class="staff-intro-progress">Шаг ${intro.index + 1} из ${intro.steps.length}</span>`}
          <h2 id="staffIntroTitle" tabindex="-1">${title}</h2>
        </div>
        <button type="button" class="icon-action staff-intro-close" data-staff-intro="dismissed" aria-label="Закрыть гайд" title="Закрыть гайд">
          <i data-lucide="x"></i>
        </button>
      </header>
      <div class="staff-intro-body">
        <p>${instruction}</p>
        ${step?.details ? `<ul>${step.details.map((text) => `<li>${text}</li>`).join("")}</ul>` : ""}
        ${step?.example ? `<img class="staff-intro-example" src="${step.example}?v=3" alt="Товар с выбором количества, получатель, итог и кнопка оформления заказа." />` : ""}
      </div>
      <div class="staff-intro-buttons">
        <button type="button" class="secondary-action" data-staff-intro="${welcome ? "skipped" : "back"}">${welcome ? "Пропустить" : "Назад"}</button>
        <button type="button" class="primary-action" data-staff-intro="next">${welcome ? "Начать" : intro.index + 1 === intro.steps.length ? "Завершить" : "Далее"}</button>
      </div>
      <p class="staff-intro-error" role="alert" hidden></p>
    </section>
  `;
  guide.hidden = false;
  refreshIcons();
  qs("#staffIntroTitle")?.focus({ preventScroll: true });
}

function queueStaffIntroTarget() {
  if (!staffIntro || staffIntroFrame) return;
  staffIntroFrame = window.requestAnimationFrame(() => {
    staffIntroFrame = 0;
    positionStaffIntroTarget();
  });
}

function staffIntroVisible(selectors, root = document) {
  for (const selector of selectors) {
    const element = Array.from(root.querySelectorAll(selector)).find((candidate) => candidate.getClientRects().length);
    if (element) return { selector, element };
  }
  return null;
}

function openStaffIntroProfile() {
  if (staffIntro.profileOpened || state.studentProfileOpening || !state.adminStudentsLoaded) return;
  const row = qs("#staffStudentHistory [data-open-student-profile]");
  const id = row?.dataset.openStudentProfile || state.adminStudents[0]?.id;
  if (!id) return;
  staffIntro.profileOpened = true;
  if (!state.studentProfileId) void openAdminStudentProfile(id, { trigger: row, push: false }).catch(console.warn);
}

function staffIntroFocusBox(element, kind, bottom, top = 4) {
  const rect = element.getBoundingClientRect();
  const padding = kind === "name" || kind === "city" ? 2 : 4;
  const bounds = kind === "tab" ? element.parentElement.closest(".admin-tabs")?.getBoundingClientRect() : null;
  const box = {
    kind,
    left: Math.max(4, rect.left - padding, bounds?.left ?? 0),
    top: Math.max(top, rect.top - padding),
    right: Math.min(window.innerWidth - 4, rect.right + padding, bounds?.right ?? window.innerWidth),
    bottom: Math.min(bottom, rect.bottom + padding),
  };
  return box.right > box.left && box.bottom > box.top ? box : null;
}

function placeStaffIntroGuide(guide, boxes) {
  if (window.matchMedia("(max-width: 720px)").matches) return;
  const { width, height } = guide.getBoundingClientRect();
  let best = null;
  for (const [above, leftAligned] of [[false, false], [true, false], [false, true], [true, true]]) {
    const x = leftAligned ? 22 : window.innerWidth - width - 22;
    const y = above ? 22 : window.innerHeight - height - 22;
    const overlap = boxes.reduce((area, box) => area +
      Math.max(0, Math.min(box.right, x + width) - Math.max(box.left, x)) *
      Math.max(0, Math.min(box.bottom, y + height) - Math.max(box.top, y)), 0);
    if (!best || overlap < best.overlap) best = { above, leftAligned, overlap };
  }
  guide.classList.toggle("staff-intro-guide-above", best.above);
  guide.classList.toggle("staff-intro-guide-left", best.leftAligned);
}

function renderStaffIntroSpotlights(boxes) {
  const rects = boxes.map(({ kind, left, top, right, bottom }) =>
    `<rect x="${left}" y="${top}" width="${right - left}" height="${bottom - top}" rx="8" data-focus="${kind}" />`).join("");
  qs("#staffIntroCutouts").innerHTML = rects;
  qs("#staffIntroOutlines").innerHTML = rects;
}

function revealStaffIntroTab(tab) {
  const bar = tab.closest(".admin-tabs");
  if (!bar || bar.scrollWidth <= bar.clientWidth) return;
  const bounds = bar.getBoundingClientRect();
  const rect = tab.getBoundingClientRect();
  const offset = Math.min(0, rect.left - bounds.left) + Math.max(0, rect.right - bounds.right);
  if (offset) bar.scrollBy({ left: offset, behavior: "instant" });
}

function positionStaffIntroTarget() {
  const frame = qs("#staffIntroTarget");
  const step = staffIntro?.steps[staffIntro.index];
  if (!step || step.view !== state.view || (step.tab && step.tab !== state.adminTab) ||
      qs(".dialog-backdrop:not([hidden]), dialog[open]")) {
    frame.setAttribute("hidden", "");
    return;
  }
  frame.removeAttribute("hidden");
  if (step.example) {
    renderStaffIntroSpotlights([]);
    return;
  }
  if (step.openProfile) openStaffIntroProfile();

  const view = qs(`[data-view-panel="${step.view}"]`);
  const tabSelector = step.tabSelector || (step.tab && `.admin-tab[data-admin-tab="${step.tab}"]`);
  const tab = tabSelector && staffIntroVisible([tabSelector], view);
  if (staffIntro.viewportWidth !== window.innerWidth) {
    staffIntro.viewportWidth = window.innerWidth;
    staffIntro.spotlightSelector = null;
    if (tab) revealStaffIntroTab(tab.element);
  }
  const mobile = window.matchMedia("(max-width: 720px)").matches;
  const guide = qs("#staffIntroGuide");
  const viewportBottom = window.innerHeight - 4;
  const guideTop = guide.getBoundingClientRect().top;
  const contentBottom = mobile ? guideTop - 8 : viewportBottom;
  document.body.classList.toggle("staff-intro-scroll-room", mobile);
  document.body.style.setProperty("--staff-intro-scroll-space",
    mobile ? `${Math.ceil(guide.getBoundingClientRect().height) + 12}px` : "0px");
  const selectors = typeof step.targets === "function" ? step.targets() : (step.targets || []);
  const primary = step.profileHeader ? null : step.workspace === true ? { selector: step.view, element: view } :
    staffIntroVisible([
      ...(step.workspace ? [step.workspace] : []), ...selectors, ".section-heading",
    ], view);
  const target = primary?.element;
  const contentTop = Math.max(4, qs(".topbar").getBoundingClientRect().bottom);
  if (mobile && step.revealWorkspaceWhen && qs(step.revealWorkspaceWhen) &&
      staffIntro.spotlightSelector !== step.view) {
    staffIntro.spotlightSelector = step.view;
    const offset = view.getBoundingClientRect().top - contentTop - 8;
    if (offset > 0) window.scrollBy({ top: offset, behavior: "instant" });
  }
  if (target && !step.workspace && staffIntro.spotlightSelector !== primary.selector) {
    staffIntro.spotlightSelector = primary.selector;
    const targetRect = target.getBoundingClientRect();
    if (targetRect.bottom + 4 > contentBottom || targetRect.top < 65) {
      target.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
      if (mobile && target.getBoundingClientRect().bottom + 4 > contentBottom) {
        window.scrollBy({ top: target.getBoundingClientRect().bottom + 12 - contentBottom, behavior: "instant" });
      }
    }
  }

  const boxes = [];
  if (target) {
    boxes.push(staffIntroFocusBox(target, "main", contentBottom, contentTop));
  }
  if (step.nav) {
    const selector = `[data-view="${step.view}"]`;
    const nav = staffIntroVisible([
      `.rail ${selector}`, `#mobileMoreActions ${selector}`, `#mobileBottomNav ${selector}`, "#mobileMoreButton",
    ]);
    if (nav) boxes.push(staffIntroFocusBox(nav.element, "nav", viewportBottom));
  }
  if (tab && tab.element !== target) boxes.push(staffIntroFocusBox(tab.element, "tab", viewportBottom));
  if (step.profileHeader) {
    const profileTargets = {
      name: ["#editableProfileName", "#profileTitle"],
      refresh: ["#refreshDataButton"],
      city: ["#tenantSwitcherButton", "#statusTenantTitle"],
    };
    for (const [kind, options] of Object.entries(profileTargets)) {
      const item = staffIntroVisible(options);
      if (item) boxes.push(staffIntroFocusBox(item.element, kind, viewportBottom));
    }
  }
  const visibleBoxes = boxes.filter(Boolean);
  placeStaffIntroGuide(guide, visibleBoxes);
  renderStaffIntroSpotlights(visibleBoxes);
}

function showStaffIntroStep(index) {
  document.body.classList.remove("staff-intro-scroll-room");
  document.body.style.removeProperty("--staff-intro-scroll-space");
  staffIntro.index = index;
  staffIntro.spotlightSelector = null;
  staffIntro.profileOpened = false;
  staffIntro.viewportWidth = 0;
  const step = staffIntro.steps[index];
  if (step) {
    window.scrollTo({ top: 0, behavior: "instant" });
    if (step.tab) {
      state.adminTab = step.tab;
      state.adminEntitySearch = "";
      renderAdminPanel();
    }
    if (step.openList && state.studentProfileId) {
      state.studentProfileId = "";
      state.studentProfileOrigin = null;
    }
    setView(step.view);
    if (step.openQr && state.dashboardMode !== "qr") qs("#dashboardQrTab").click();
    if (step.openStaffInvitation && !state.staffInvitationOpen) qs("#staffInviteButton")?.click();
  }
  renderStaffIntro();
  queueStaffIntroTarget();
}

function closeStaffIntro() {
  const trigger = staffIntro?.trigger;
  const restoreFocus = qs("#staffIntroGuide").contains(document.activeElement);
  staffIntro = null;
  staffIntroObserver.disconnect();
  document.body.classList.remove("staff-intro-scroll-room");
  document.body.style.removeProperty("--staff-intro-scroll-space");
  qs("#staffIntroGuide").hidden = true;
  qs("#staffIntroTarget").setAttribute("hidden", "");
  if (restoreFocus && trigger?.getClientRects().length) trigger.focus({ preventScroll: true });
}

async function finishStaffIntro(outcome) {
  const intro = staffIntro;
  if (intro.saving) return;
  intro.saving = true;
  const guide = qs("#staffIntroGuide");
  const errorOutput = guide.querySelector(".staff-intro-error");
  errorOutput.hidden = true;
  guide.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  try {
    const response = await apiFetch("/api/v1/miniapp/staff/intro", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_user_id: Number(intro.account), tenant_slug: apiContext.tenantSlug, role: intro.role, outcome,
      }),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    const result = await response.json();
    if (outcome === "dismissed") staffIntroDismissed.add(intro.launchKey);
    else staffIntroAcknowledged.set(intro.account, result.staff_intro_level);
    if (staffIntro !== intro) return;
    state.staffIntroLevel = result.staff_intro_level;
    closeStaffIntro();
  } catch (error) {
    if (staffIntro !== intro) return;
    errorOutput.textContent = error.message || "Не удалось сохранить. Попробуйте ещё раз.";
    errorOutput.hidden = false;
  } finally {
    intro.saving = false;
    if (staffIntro === intro) guide.querySelectorAll("button").forEach((button) => { button.disabled = false; });
  }
}

qs("#staffIntroGuide").addEventListener("click", (event) => {
  const button = event.target.closest("[data-staff-intro]");
  if (!button || !staffIntro || staffIntro.saving) return;
  const action = button.dataset.staffIntro;
  if (action === "back") showStaffIntroStep(staffIntro.index - 1);
  else if (action === "next" && staffIntro.index + 1 < staffIntro.steps.length) {
    showStaffIntroStep(staffIntro.index + 1);
  } else void finishStaffIntro(action === "next" ? "completed" : action);
});

document.addEventListener("keydown", (event) => {
  if (!staffIntro) return;
  const guide = qs("#staffIntroGuide");
  if (event.key === "Escape" && guide.contains(document.activeElement)) {
    event.preventDefault();
    event.stopPropagation();
    void finishStaffIntro("dismissed");
  }
  if (event.key !== "Tab" || staffIntro.index >= 0) return;
  const buttons = qsa("#staffIntroGuide button:not([disabled])");
  const first = buttons[0];
  const last = buttons.at(-1);
  if (!first || !last) {
    event.preventDefault();
    return;
  }
  const active = document.activeElement;
  if (!buttons.includes(active) || (event.shiftKey ? active === first : active === last)) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  }
}, true);

window.addEventListener("resize", queueStaffIntroTarget);
document.addEventListener("scroll", queueStaffIntroTarget, { passive: true, capture: true });
