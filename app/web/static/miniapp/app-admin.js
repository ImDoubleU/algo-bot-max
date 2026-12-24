function studentRegistryStatus(status) {
  const statuses = {
    active: { label: "Обучается", tone: "active" },
    departed: { label: "Выбыл", tone: "departed" },
    archived: { label: "Архив", tone: "archived" },
  };
  return statuses[status] || statuses.active;
}

function studentHistoryChangedFields(fields) {
  const labels = {
    crm_deal_id: "данные импорта",
    crm_uuid: "данные импорта",
    lms_student_id: "ID ученика",
    parent_contact_ids: "ID родителя в CRM",
    first_name: "имя",
    last_name: "фамилия",
    birth_date: "дата рождения",
    group_name: "группа",
    course_name: "курс",
    venue_name: "площадка",
    teacher_name: "преподаватель",
    status: "состояние",
  };
  return [...new Set((fields || []).map((field) => labels[field] || field))];
}

function studentHistoryCopy(event) {
  if (event.eventType === "created") {
    return {
      title: "Добавлен вручную",
      detail: "",
    };
  }
  if (event.eventType === "imported") {
    return {
      title: "Добавлен из файла",
      detail: "",
    };
  }
  if (event.eventType === "status_changed") {
    const from = studentRegistryStatus(event.fromStatus || "active").label;
    const to = studentRegistryStatus(event.toStatus).label;
    return {
      title: "Смена статуса",
      detail: `${from} → ${to}`,
    };
  }
  if (event.eventType === "group_changed") {
    return {
      title: "Переведен в другую группу",
      detail: `${event.fromGroupName || "Без группы"} → ${event.toGroupName || "Без группы"}`,
    };
  }
  const changedFields = studentHistoryChangedFields(event.changedFields);
  return {
    title: changedFields.length ? "Данные обновлены" : "Повторный импорт",
    detail: changedFields.length ? changedFields.join(", ") : "Без изменений",
  };
}

function studentCreateEditor() {
  if (!state.studentCreateOpen) return "";
  return `
    <section class="student-create-editor">
      <div class="student-create-heading">
        <span><i data-lucide="user-plus"></i></span>
        <div>
          <strong>Новый ученик</strong>
        </div>
        <button class="icon-button" type="button" data-close-student-create title="Закрыть" aria-label="Закрыть">×</button>
      </div>
      <form id="studentCreateForm" class="student-create-form">
        <fieldset class="student-create-section">
          <legend>Ученик</legend>
          <div class="student-create-fields">
            <label><span>Фамилия</span><input name="last_name" maxlength="120" autocomplete="family-name" required /></label>
            <label><span>Имя</span><input name="first_name" maxlength="120" autocomplete="given-name" required /></label>
            <label><span>Дата рождения</span><input name="birth_date" type="date" /></label>
            <label><span>Состояние</span><select name="status"><option value="active">Обучается</option><option value="departed">Выбыл</option><option value="archived">Архив</option></select></label>
          </div>
        </fieldset>
        <fieldset class="student-create-section">
          <legend>Обучение</legend>
          <div class="student-create-fields">
            <label><span>ID ученика</span><input name="lms_student_id" maxlength="120" /></label>
            ${studentTrainingFields("student-create")}
          </div>
        </fieldset>
        <fieldset class="student-create-section">
          <legend>Родитель</legend>
          <div class="student-create-fields">
            <label><span>ФИО родителя</span><input name="parent_name" maxlength="160" autocomplete="name" /></label>
            <label><span>ID родителя</span><input name="parent_contact_id" maxlength="120" inputmode="numeric" /></label>
            <label><span>MAX ID, необязательно</span><input name="parent_max_user_id" type="number" min="1" inputmode="numeric" /></label>
            <label><span>Имя в MAX, необязательно</span><input name="parent_max_username" maxlength="120" placeholder="без @" /></label>
          </div>
        </fieldset>
        <fieldset class="student-create-section student-create-balance">
          <legend>Астрокоины</legend>
          <div class="student-create-fields">
            <label><span>Начальный баланс</span><input name="initial_balance" type="number" min="0" max="10000000" inputmode="numeric" value="0" required /></label>
          </div>
        </fieldset>
        <div class="student-create-actions">
          <button class="secondary-action" type="button" data-close-student-create>Отмена</button>
          <button class="primary-action" type="submit"><i data-lucide="user-plus"></i><span>Добавить ученика</span></button>
        </div>
      </form>
    </section>
  `;
}

function canEditStudentAccessPolicy() {
  return canManageStudentRecords();
}

function studentAccessPolicyEditor({ embedded = false } = {}) {
  if (!canEditStudentAccessPolicy()) return "";
  const policy = state.studentAccessPolicy || {};
  const prefix = embedded ? "city-" : "";
  return `
    <div id="${prefix}studentAccessPolicyEditor" class="${embedded ? "city-access-editor" : "student-access-policy"}" ${embedded || state.studentAccessPolicyOpen ? "" : "hidden"}>
      ${embedded ? "" : "<h4>Доступ после выбытия</h4>"}
      <form id="${prefix}studentAccessPolicyForm" class="student-access-policy-form" data-student-access-policy-form>
        <label>
          <span>${embedded ? "Дней доступа" : "Срок доступа, дней"}</span>
          <input id="${prefix}departedAccessDays" name="departed_access_days" type="number" min="1" max="365" inputmode="numeric" value="${Number(policy.departedAccessDays || 30)}" required />
        </label>
        <label>
          <span>Пауза с</span>
          <input id="${prefix}studentAccessFreezeFrom" name="freeze_from" type="date" value="${escapeHtml(policy.freezeFrom || "")}" />
        </label>
        <label>
          <span>Пауза до</span>
          <input id="${prefix}studentAccessFreezeUntil" name="freeze_until" type="date" value="${escapeHtml(policy.freezeUntil || "")}" />
        </label>
        <div class="student-access-policy-actions">
          <button class="text-action" type="button" data-clear-access-freeze>Очистить даты</button>
          <button class="primary-action" type="submit" ${state.studentAccessPolicySaving ? "disabled" : ""}>
            ${state.studentAccessPolicySaving ? '<span class="button-spinner" aria-hidden="true"></span> Сохраняем' : "Сохранить"}
          </button>
        </div>
      </form>
    </div>
  `;
}

async function saveStudentAccessPolicy(event) {
  event.preventDefault();
  if (state.studentAccessPolicySaving || !apiContext.maxUserId || !canEditStudentAccessPolicy()) return;
  const form = event.target;
  const tenantSlug = apiContext.tenantSlug;
  const fields = form.elements;
  const departedAccessDays = Number(fields.departed_access_days.value);
  const freezeFrom = fields.freeze_from.value;
  const freezeUntil = fields.freeze_until.value;
  if (!Number.isInteger(departedAccessDays) || departedAccessDays < 1 || departedAccessDays > 365) {
    showNotice("Укажите срок от 1 до 365 дней", "danger");
    return;
  }
  if (Boolean(freezeFrom) !== Boolean(freezeUntil)) {
    showNotice("Укажите обе даты паузы или очистите обе", "danger");
    return;
  }
  if (freezeFrom && freezeUntil && freezeFrom > freezeUntil) {
    showNotice("Дата начала паузы должна быть раньше даты окончания", "danger");
    return;
  }

  state.studentAccessPolicySaving = true;
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  submit.textContent = "Сохраняем";
  try {
    const response = await apiFetch("/api/v1/miniapp/students/access-policy", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_user_id: Number(apiContext.maxUserId),
        tenant_slug: tenantSlug || undefined,
        departed_access_days: departedAccessDays,
        freeze_from: freezeFrom || null,
        freeze_until: freezeUntil || null,
      }),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    const result = await response.json();
    if (tenantSlug !== apiContext.tenantSlug) return;
    state.studentAccessPolicy = {
      departedAccessDays: Number(result.departed_access_days || 30),
      freezeFrom: result.freeze_from || "",
      freezeUntil: result.freeze_until || "",
    };
    for (const otherForm of qsa("[data-student-access-policy-form]")) {
      if (otherForm === form) continue;
      otherForm.elements.departed_access_days.value = state.studentAccessPolicy.departedAccessDays;
      otherForm.elements.freeze_from.value = state.studentAccessPolicy.freezeFrom;
      otherForm.elements.freeze_until.value = state.studentAccessPolicy.freezeUntil;
    }
    showNotice("Настройки доступа сохранены");
  } catch (error) {
    if (tenantSlug === apiContext.tenantSlug) {
      showNotice(error.message || "Не удалось сохранить настройки доступа", "danger");
    }
  } finally {
    state.studentAccessPolicySaving = false;
    qsa('[data-student-access-policy-form] button[type="submit"]').forEach((button) => {
      button.disabled = false;
      button.textContent = "Сохранить";
    });
  }
}

async function createAdminStudent(event) {
  event.preventDefault();
  if (state.studentMutationSaving || !apiContext.maxUserId) return;
  const form = event.target;
  const data = new FormData(form);
  const firstName = String(data.get("first_name") || "").trim();
  const lastName = String(data.get("last_name") || "").trim();
  if (!firstName || !lastName) {
    showNotice("Укажите имя и фамилию ученика", "danger");
    return;
  }
  const parentContactId = String(data.get("parent_contact_id") || "").trim();
  const parentName = String(data.get("parent_name") || "").trim();
  const parentMaxIdRaw = String(data.get("parent_max_user_id") || "").trim();
  const parentMaxUserId = parentMaxIdRaw ? Number(parentMaxIdRaw) : null;
  if ((parentName || parentMaxUserId) && !parentContactId) {
    showNotice("Для связи с родителем укажите ID родителя", "danger");
    return;
  }
  if (parentMaxIdRaw && (!Number.isInteger(parentMaxUserId) || parentMaxUserId <= 0)) {
    showNotice("Проверьте MAX ID родителя", "danger");
    return;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  state.studentMutationSaving = "create";
  if (submitButton) submitButton.disabled = true;
  try {
    const response = await apiFetch("/api/v1/miniapp/students", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_user_id: Number(apiContext.maxUserId),
        tenant_slug: apiContext.tenantSlug || undefined,
        first_name: firstName,
        last_name: lastName,
        birth_date: String(data.get("birth_date") || "") || null,
        lms_student_id: String(data.get("lms_student_id") || "").trim() || null,
        group_name: String(data.get("group_name") || "").trim() || null,
        course_name: String(data.get("course_name") || "").trim() || null,
        venue_name: String(data.get("venue_name") || "").trim() || null,
        teacher_name: String(data.get("teacher_name") || "").trim() || null,
        status: String(data.get("status") || "active"),
        parent_contact_id: parentContactId || null,
        parent_name: parentName || null,
        parent_max_user_id: parentMaxUserId,
        parent_max_username: String(data.get("parent_max_username") || "").trim() || null,
        initial_balance: Number(data.get("initial_balance") || 0),
      }),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    applyAdminStudentRegistry(await response.json());
    state.studentCreateOpen = false;
    showNotice("Ученик добавлен");
    renderStudentRegistry();
  } catch (error) {
    showNotice(error.message || "Не удалось добавить ученика", "danger");
  } finally {
    state.studentMutationSaving = "";
    if (submitButton?.isConnected) submitButton.disabled = false;
  }
}

async function updateAdminStudent(event) {
  event.preventDefault();
  if (state.studentMutationSaving || !apiContext.maxUserId) return;
  const form = event.target;
  const studentId = form.dataset.studentProfileForm || "";
  const data = new FormData(form);
  const parentChanges = [...form.querySelectorAll("[data-parent-contact]:not([readonly])")]
    .map(input => ({ previous_id: input.dataset.parentContact || null, contact_id: input.value.trim() }))
    .filter(change => (change.previous_id || "") !== change.contact_id);
  if (parentChanges.some(change => !change.contact_id || /[,;/~]/.test(change.contact_id))) {
    showNotice("Укажите один ID родителя в каждом поле", "danger");
    form.querySelector(".sp-ids").open = true;
    return;
  }
  const firstName = String(data.get("first_name") || "").trim();
  const lastName = String(data.get("last_name") || "").trim();
  if (!firstName || !lastName) {
    showNotice("Укажите имя и фамилию ученика", "danger");
    return;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  state.studentMutationSaving = studentId;
  if (submitButton) submitButton.disabled = true;
  try {
    const response = await apiFetch(`/api/v1/miniapp/students/${encodeURIComponent(studentId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_user_id: Number(apiContext.maxUserId),
        parent_contact_changes: parentChanges.length ? parentChanges : undefined,
        tenant_slug: apiContext.tenantSlug || undefined,
        first_name: firstName,
        last_name: lastName,
        birth_date: String(data.get("birth_date") || "") || null,
        lms_student_id: String(data.get("lms_student_id") || "").trim() || null,
        group_name: String(data.get("group_name") || "").trim() || null,
        course_name: String(data.get("course_name") || "").trim() || null,
        venue_name: String(data.get("venue_name") || "").trim() || null,
        teacher_name: String(data.get("teacher_name") || "").trim() || null,
        status: String(data.get("status") || "active"),
      }),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    applyAdminStudentRegistry(await response.json());
    if (parentChanges.length) {
      state.teacherInvitations.delete(studentId);
      state.teacherInvitationsLoaded = false;
    }
    state.studentProfileTab = "overview";
    showNotice("Данные ученика сохранены");
    state.studentMutationSaving = "";
    renderStudentRegistry();
  } catch (error) {
    showNotice(error.message || "Не удалось сохранить данные ученика", "danger");
  } finally {
    state.studentMutationSaving = "";
    if (submitButton?.isConnected) submitButton.disabled = false;
  }
}

function studentFinancePanel(student, canManage) {
  const id = escapeHtml(student.id);
  return `<div class="sp-account-grid">
    <section class="sp-wallet">
      <div class="sp-wallet-art" aria-hidden="true"><b>А</b></div>
      <h4><i data-lucide="wallet"></i>Личный счёт</h4>
      <strong class="sp-money">${student.balance.toLocaleString("ru-RU")} <small>AC</small></strong>
      <div class="sp-wallet-foot">
        <span data-wallet-total>${studentBankTotalMarkup(student.id, student.balance)}</span>
        ${canManage ? `<button type="button" class="sp-adjust" aria-controls="spAdjustment" aria-expanded="false">
          <i data-lucide="pencil"></i>Изменить баланс
        </button>` : ""}
      </div>
    </section>
    ${canManage ? `<form class="student-balance-form" id="spAdjustment" data-student-balance-form="${id}" hidden>
      <label><span>Новый баланс, AC</span>
        <input id="spNewBalance" name="balance" type="number" min="0" max="10000000" inputmode="numeric" value="${student.balance}" required>
      </label>
      <label><span>Причина изменения</span><input name="comment" maxlength="500" placeholder="Необязательно"></label>
      <div class="sp-adjust-actions">
        <output for="spNewBalance" aria-live="polite">Без изменений</output>
        <button class="secondary-action" data-cancel-adjustment type="button">Отмена</button>
        <button class="primary-action" type="submit" disabled>Сохранить</button>
      </div>
    </form>` : ""}
    <section class="student-bank-history" aria-label="Банк" data-student-bank-panel="${id}">
      ${studentBankCardMarkup(student.id)}
    </section>
  </div>
  <section class="sp-block student-ledger-history">
    <h4><i data-lucide="arrow-left-right"></i>Последние операции</h4>
    <div data-student-ledger-panel="${id}">${studentLedgerMarkup(student.id)}</div>
  </section>`;
}

document.addEventListener("click", event => {
  const button = event.target.closest(".sp-adjust, [data-cancel-adjustment]");
  if (!button || state.studentMutationSaving) return;
  const panel = button.closest(".sp-account-grid");
  const toggle = panel.querySelector(".sp-adjust");
  const form = panel.querySelector("form");
  const open = form.hidden;
  form.hidden = !open;
  toggle.setAttribute("aria-expanded", String(open));
  if (open) {
    form.elements.balance.select();
  } else {
    form.reset();
    previewStudentBalance(form);
    toggle.focus({preventScroll:true});
  }
});

function previewStudentBalance(form) {
  const input = form.elements.balance;
  const delta = input.valueAsNumber - Number(input.defaultValue);
  const output = form.querySelector("output");
  output.className = "";
  if (!input.validity.valid) output.textContent = "От 0 до 10 000 000 AC";
  else if (!delta) output.textContent = "Без изменений";
  else {
    output.className = delta > 0 ? "is-credit" : "is-debit";
    output.textContent = `${delta > 0 ? "Начисление" : "Списание"} · ${Math.abs(delta).toLocaleString("ru-RU")} AC`;
  }
  form.querySelector('[type="submit"]').disabled = !input.validity.valid || !delta || Boolean(state.studentMutationSaving);
}

document.addEventListener("input", event => {
  if (event.target.matches("[data-student-balance-form] [name=balance]")) {
    previewStudentBalance(event.target.form);
  }
});

async function updateAdminStudentBalance(event) {
  event.preventDefault();
  if (state.studentMutationSaving || !apiContext.maxUserId) return;
  const form = event.target;
  const studentId = form.dataset.studentBalanceForm || "";
  const data = new FormData(form);
  const balance = form.elements.balance.valueAsNumber;
  if (balance === Number(form.elements.balance.defaultValue)) return;
  if (!Number.isInteger(balance) || balance < 0 || balance > 10000000) {
    showNotice("Укажите итоговый баланс от 0 до 10 000 000 AC", "danger");
    return;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  state.studentMutationSaving = studentId;
  if (submitButton) submitButton.disabled = true;
  try {
    const response = await apiFetch(`/api/v1/miniapp/students/${encodeURIComponent(studentId)}/balance`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_user_id: Number(apiContext.maxUserId),
        tenant_slug: apiContext.tenantSlug || undefined,
        balance,
        reason: "Ручная корректировка баланса",
        comment: String(data.get("comment") || "").trim() || null,
      }),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    applyAdminStudentRegistry(await response.json());
    const updated = state.adminStudents.find(item => item.id === studentId);
    const current = students.find(item => item.id === studentId);
    if (current && updated) current.balance = updated.balance;
    state.studentLedgerFilterById.set(studentId, "all");
    showNotice("Баланс обновлён");
    renderStudentRegistry();
    await Promise.all([loadStudentLedger(studentId, true), loadStudentBank(studentId, true)]);
  } catch (error) {
    showNotice(error.message || "Не удалось изменить баланс", "danger");
  } finally {
    state.studentMutationSaving = "";
    if (submitButton?.isConnected) submitButton.disabled = false;
  }
}

function studentLedgerDate(value) {
  if (/^\d{2}\.\d{2}$/.test(String(value || ""))) return String(value);
  const formatted = formatRegistryDate(value);
  return formatted === "Не указана" ? String(value || "Дата не указана") : formatted;
}

function studentLedgerMarkup(studentId) {
  const normalizedStudentId = String(studentId || "");
  if (state.studentLedgerLoading.has(normalizedStudentId)) {
    return `
      <div class="student-ledger-state" role="status">
        <span class="button-spinner" aria-hidden="true"></span>
        <span>Загружаем операции</span>
      </div>
    `;
  }
  const error = state.studentLedgerErrors.get(normalizedStudentId);
  if (error) {
    return `
      <div class="student-ledger-state is-error">
        <span>${escapeHtml(error)}</span>
        <button class="text-action" type="button" data-retry-student-ledger="${escapeHtml(normalizedStudentId)}">Повторить</button>
      </div>
    `;
  }
  if (!state.studentLedgerById.has(normalizedStudentId)) {
    return '<div class="student-ledger-state">Загружаем операции…</div>';
  }
  const entries = state.studentLedgerById.get(normalizedStudentId) || [];
  const selectedFilter = state.studentLedgerFilterById.get(normalizedStudentId) || "all";
  const filters = [
    ["all", "Все"],
    ["accrual", "Начисления"],
    ["purchase", "Покупки"],
    ["bank", "Банк"],
  ];
  const visibleEntries = selectedFilter === "all"
    ? entries
    : entries.filter((entry) => entry.category === selectedFilter);
  return `
    <div class="student-ledger-filters" role="group" aria-label="Фильтр истории астрокоинов">
      ${filters.map(([value, label]) => `
        <button
          class="student-ledger-filter ${selectedFilter === value ? "is-active" : ""}"
          type="button"
          data-student-ledger-filter="${value}"
          data-student-id="${escapeHtml(normalizedStudentId)}"
          aria-pressed="${selectedFilter === value}"
        >${label}</button>
      `).join("")}
    </div>
    <div class="student-ledger-list">
      ${visibleEntries.length ? visibleEntries.map((entry) => `
        <article class="student-ledger-entry is-${entry.direction}">
          <span class="student-ledger-sign" aria-hidden="true">${entry.direction === "debit" ? "−" : entry.direction === "credit" ? "+" : "·"}</span>
          <span class="student-ledger-copy">
            <strong>${escapeHtml(entry.reason)}</strong>
            ${entry.comment ? `<span>${escapeHtml(entry.comment)}</span>` : ""}
            <time datetime="${escapeHtml(entry.createdAt)}">${escapeHtml(studentLedgerDate(entry.createdAt))}</time>
          </span>
          <strong class="student-ledger-amount">${escapeHtml(entry.amountLabel)}</strong>
        </article>
      `).join("") : '<div class="student-ledger-state">Операций по выбранному фильтру пока нет.</div>'}
    </div>
  `;
}

function renderStudentLedgerPanel(studentId) {
  const normalizedStudentId = String(studentId || "");
  const panel = qsa("[data-student-ledger-panel]").find(
    (item) => item.dataset.studentLedgerPanel === normalizedStudentId,
  );
  if (!panel) return;
  panel.innerHTML = studentLedgerMarkup(normalizedStudentId);
}

function studentProfileFact(label, value, description = "") {
  return `
    <span class="student-profile-fact">
      <small>${escapeHtml(label)}</small>
      <strong>${escapeHtml(value || "Не указано")}</strong>
      ${description ? `<span>${escapeHtml(description)}</span>` : ""}
    </span>
  `;
}

function studentProfileChoice(name, label, value, choices, {
  emptyLabel = "Не указано", idPrefix = "student-profile", restricted = false,
} = {}) {
  const labels = new Map();
  for (const raw of [value, ...choices]) {
    const item = String(raw || "").trim();
    const key = item.toLocaleLowerCase("ru");
    if (item && item.length <= 160 && !labels.has(key)) labels.set(key, item);
  }
  const options = [...labels.values()].sort((a, b) => a.localeCompare(b, "ru", {numeric:true}));
  const current = String(value || "").trim();
  const fieldId = `${idPrefix}-${name}`;
  return `<div class="student-choice-field">
    <label class="student-choice-label" for="${fieldId}-list">${escapeHtml(label)}</label>
    <select id="${fieldId}-list" data-student-profile-choice="${name}" data-last-option="${escapeHtml(current)}" ${restricted && idPrefix !== "student-bulk" ? "required" : ""}>
      <option value="" ${!current ? "selected" : ""}>${escapeHtml(emptyLabel)}</option>
      ${options.map((item) => `<option value="${escapeHtml(item)}" ${item === current ? "selected" : ""}>${escapeHtml(item)}</option>`).join("")}
      ${restricted ? "" : '<option value="__manual__">Указать вручную</option>'}
    </select>
    <div class="student-choice-manual" hidden>
      <input id="${fieldId}-input" name="${name}" maxlength="160" value="${escapeHtml(current)}" placeholder="${escapeHtml(label)}" />
      <button class="icon-button" type="button" data-student-choice-list title="Выбрать из списка" aria-label="Выбрать из списка"><i data-lucide="list"></i></button>
    </div>
  </div>`;
}

function updateStudentProfileChoice(select) {
  const field = select.closest(".student-choice-field");
  const manual = select.value === "__manual__";
  const input = field.querySelector("input");
  field.querySelector("label").htmlFor = manual ? input.id : select.id;
  field.querySelector(".student-choice-manual").hidden = !manual;
  select.hidden = manual;
  if (select.form?.id === "studentBulkEditForm") input.required = manual;
  if (!manual) {
    select.dataset.lastOption = select.value;
    input.value = select.value;
  }
  (manual ? input : select).focus();
}

const STUDENT_TRAINING_FIELDS = [
  ["group_name", "Группа", "group"],
  ["teacher_name", "Преподаватель", "teacher"],
  ["course_name", "Курс", "course"],
  ["venue_name", "Площадка", "venue"],
];
const MAX_STUDENT_BULK_SELECTION = 5000;
let studentRegistrySearchTimer;

function studentTrainingFields(idPrefix, student = null) {
  const bulk = idPrefix === "student-bulk";
  return STUDENT_TRAINING_FIELDS.map(([field, label, key]) => {
    const restricted = key === "venue" && state.studentOptions?.restricted;
    const values = [...(state.studentOptions?.[key] || [])];
    if (!restricted) {
      for (const record of state.adminStudents) values.push(record[key]);
    }
    if (key === "teacher") {
      for (const item of staffAssignments) {
        if (item.role === "teacher" && item.status === "active") {
          values.push([item.lastName, item.firstName].filter(Boolean).join(" ") || item.displayName);
        }
      }
    }
    const title = student && key === "teacher" ? "Преподаватель в LMS" : label;
    return studentProfileChoice(field, title, student?.[key], values, {
      idPrefix, restricted, emptyLabel: bulk ? "Без изменений" : restricted ? "Выберите площадку" : "Не указано",
    });
  }).join("");
}

function openStudentBulkEditor() {
  if (!canManageStudentRecords() || !state.studentRegistrySelection.size) return;
  const dialog = qs("#studentBulkDialog");
  qs("#studentBulkCount").textContent = `Выбрано: ${state.studentRegistrySelection.size}`;
  qs("#studentBulkError").hidden = true;
  qs("#studentBulkFields").innerHTML = studentTrainingFields("student-bulk");
  dialog.showModal();
  refreshIcons();
  qs("#studentBulkFields select")?.focus();
}

async function saveStudentBulkEdit(event) {
  event.preventDefault();
  if (state.studentBulkSaving || !canManageStudentRecords() || !apiContext.maxUserId) return;
  const form = event.target;
  const ids = [...state.studentRegistrySelection];
  if (!ids.length || !form.reportValidity()) return;
  const values = new FormData(form);
  const changes = Object.fromEntries(STUDENT_TRAINING_FIELDS.map(([field]) =>
    [field, String(values.get(field) || "").trim()],
  ).filter(([, value]) => value));
  const errorLabel = qs("#studentBulkError");
  errorLabel.hidden = true;
  const missingManualValue = STUDENT_TRAINING_FIELDS.some(([field]) =>
    form.elements[field].required && !changes[field],
  );
  if (missingManualValue) {
    errorLabel.textContent = "Введите значение для поля с ручным вводом";
    errorLabel.hidden = false;
    return;
  }
  if (!Object.keys(changes).length) {
    errorLabel.textContent = "Выберите, что изменить";
    errorLabel.hidden = false;
    return;
  }
  const tenant = apiContext.tenantSlug;
  const controls = [...form.elements];
  state.studentBulkSaving = true;
  controls.forEach((element) => { element.disabled = true; });
  try {
    const response = await apiFetch("/api/v1/miniapp/students/bulk-edit", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_user_id: Number(apiContext.maxUserId), tenant_slug: tenant,
        student_ids: ids, changes }),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    const result = await response.json();
    qs("#studentBulkDialog").close();
    if (tenant !== apiContext.tenantSlug) return;
    state.studentRegistryBulkMode = false;
    state.studentRegistrySelection.clear();
    const refresh = await Promise.allSettled([loadSession(), loadAdminStudents(true)]);
    renderAll();
    for (const kind of ["actions", "audit"]) {
      if (auditFeeds.has(kind)) void loadAuditFeed(kind, true);
    }
    ids.forEach((id) => {
      auditFeeds.get(`student:${id}`)?.abort?.abort();
      auditFeeds.delete(`student:${id}`);
    });
    showNotice(result.updated ? `Обновлено: ${result.updated}${result.unchanged ? ` · Без изменений: ${result.unchanged}` : ""}` : "Изменений нет");
    if (refresh.some((item) => item.status === "rejected") || state.adminStudentsError) {
      showNotice(`Сохранено (${result.updated}). Обновите список учеников.`, "danger");
    }
    qs("[data-student-bulk-toggle]")?.focus({ preventScroll: true });
  } catch (error) {
    errorLabel.textContent = error.message || "Не удалось изменить данные учеников";
    errorLabel.hidden = false;
  } finally {
    state.studentBulkSaving = false;
    controls.forEach((element) => { element.disabled = false; });
  }
}

function selectRegistryStudentsByFilter() {
  const ids = new Set([
    ...state.studentRegistrySelection,
    ...filteredRegistryStudents(state.adminStudents).map((student) => student.id),
  ]);
  if (ids.size > MAX_STUDENT_BULK_SELECTION) {
    showNotice("За раз можно изменить до 5000 учеников. Уточните фильтр.", "danger");
    return;
  }
  state.studentRegistrySelection = ids;
  renderStudentRegistry();
}

function studentEditPanel(student, attributes) {
  const field = (name, label, value, options = 'maxlength="160"') =>
    `<label><span>${label}</span><input name="${name}" value="${escapeHtml(value || "")}" ${options}></label>`;
  const statusOptions = [["active","Обучается"],["departed","Выбыл"],["archived","Архив"]];
  const saving = state.studentMutationSaving === student.id;
  const parentConnected = student.parentMaxUserIds.length > 0;
  const contactIds = student.parentContactIds.length ? student.parentContactIds : [""];
  return `<form class="student-profile-form" ${attributes} data-student-profile-form="${escapeHtml(student.id)}">
    <section class="sp-block">
      <h4><i data-lucide="user-round"></i>Личные данные</h4>
      <div class="student-profile-fields">
        ${field("last_name", "Фамилия", student.lastName, 'maxlength="120" required')}
        ${field("first_name", "Имя", student.firstName, 'maxlength="120" required')}
        ${field("birth_date", "Дата рождения", student.birthDate, 'type="date"')}
        <label><span>Статус</span><select name="status" data-initial-status="${escapeHtml(student.status)}">
          ${statusOptions.map(([value, name]) => `<option value="${value}" ${student.status === value ? "selected" : ""}>${name}</option>`).join("")}
        </select></label>
      </div>
      <p class="sp-warning" role="status" hidden></p>
    </section>
    <section class="sp-block">
      <h4><i data-lucide="graduation-cap"></i>Обучение</h4>
      <div class="student-profile-fields">
        ${studentTrainingFields("student-profile", student)}
      </div>
    </section>
    <details class="sp-ids">
      <summary><i data-lucide="fingerprint"></i>Системные идентификаторы<i data-lucide="chevron-down"></i></summary>
      <div class="student-profile-fields">
        ${field("lms_student_id", "ID ученика", student.lmsId, 'maxlength="120"')}
        ${contactIds.map((id, i) => field("parent_contact_ids",
          contactIds.length > 1 ? `ID родителя ${i + 1} в CRM` : "ID родителя в CRM", id,
          `maxlength="120" data-parent-contact="${escapeHtml(id)}" ${parentConnected
            ? 'readonly placeholder="Нет контакта" title="Родитель подключён к MAX"'
            : 'placeholder="Введите ID" autocomplete="off"'}`)).join("")}
      </div>
    </details>
    <footer class="student-profile-savebar">
      <button type="button" class="secondary-action" data-student-profile-cancel ${saving ? "disabled" : ""}>Отмена</button>
      <button type="submit" class="primary-action" ${saving ? "disabled" : ""}>
        <i data-lucide="check"></i>${saving ? "Сохраняем…" : "Сохранить"}
      </button>
    </footer>
  </form>`;
}

function studentAccessPanel(student) {
  const contacts = student.parentContactIds;
  const canInvite = hasStudentQrCapabilities() && student.status === "active";
  const person = role => {
    const parent = role === "parent";
    const ids = parent ? student.parentMaxUserIds : student.studentMaxUserIds;
    const connected = ids.length > 0;
    const names = parent ? student.parentNames : student.studentMaxNames;
    const identifier = parent
      ? (canManageStudentRecords() && contacts.length ? `ID в CRM · ${contacts.join(", ")}` : "")
      : (student.lmsId ? `ID ученика · ${student.lmsId}` : "");
    const label = parent
      ? (contacts.length > 1 ? "Выбрать родителя" : "Скопировать ссылку")
      : "Показать QR-код";
    const action = parent && !contacts.length
      ? '<p class="sp-contact-missing">Для приглашения нужен ID родителя в CRM.</p>'
      : `<button class="secondary-action" type="button" data-profile-invitation="${role}">
           <i data-lucide="${parent ? "copy" : "qr-code"}"></i>${label}
         </button>`;
    return `<section class="sp-access-person">
      <header>
        <h4><i data-lucide="${parent ? "user-round" : "backpack"}"></i>${parent ? "Родитель" : "Ученик"}</h4>
        <span class="${connected ? "sp-online" : "sp-offline"}">${connected ? "Подключён" : "Не подключён"}</span>
      </header>
      <div class="sp-access-info">
        ${names.filter(Boolean).length ? `<strong>${escapeHtml(names.filter(Boolean).join(", "))}</strong>` : ""}
        ${identifier ? `<span>${escapeHtml(identifier)}</span>` : ""}
        ${connected ? `<span>MAX ID · ${escapeHtml(ids.join(", "))}</span>` : ""}
      </div>
      ${!connected && canInvite ? action : ""}
    </section>`;
  };
  return `<h4><i data-lucide="link"></i>Связи и доступ</h4>
    <div class="sp-access-grid">${person("parent")}${person("student")}</div>
    ${studentProfileFact("Преподаватели, связанные через MAX", (student.linkedTeachers || []).join(", ") || "Не привязаны")}`;
}

async function handleProfileInvitation(button) {
  const student = invitationProfileStudent(state.studentProfileId);
  const parent = button.dataset.profileInvitation === "parent";
  if (!student || button.disabled || state.studentProfileTab !== "access") return;
  if (parent ? student.parentMaxUserIds.length || !student.parentContactIds.length
             : student.studentMaxUserIds.length) return;
  const tenant = apiContext.tenantSlug;
  const current = () => button.isConnected && state.view === "wallet" &&
    state.studentProfileTab === "access" && state.studentProfileId === student.id &&
    tenant === apiContext.tenantSlug && hasStudentQrCapabilities();
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    // Check this pupil again in case the family connected after the list was loaded.
    const data = apiContext.demoMode ? {
      student_id: student.id, demo: true,
      parent_connected: Boolean(student.parentMaxUserIds.length),
      student_connected: Boolean(student.studentMaxUserIds.length),
      qr_data_url: "/miniapp/static/assets/safe-qr-placeholder.svg",
      parent_invitations: student.parentContactIds.map((id, i) => ({
        parent_name: student.parentNames[i],
        bot_url: `https://example.invalid/parent/${encodeURIComponent(id)}`,
      })),
    } : await fetchStudentInvitation(student.id);
    if (!current()) return;
    if (String(data.student_id) !== student.id || data.available === false) {
      throw new Error("Приглашение недоступно");
    }
    if (parent ? data.parent_connected !== false : data.student_connected !== false) {
      showNotice(parent ? "Родитель уже подключён" : "Ученик уже подключён");
      await loadAdminStudents(true);
      return;
    }
    state.teacherInvitations.set(student.id, {data, error:""});
    if (!parent) {
      if (!data.qr_data_url) throw new Error("QR-код недоступен");
      openStudentQrPreview(student.id);
      return;
    }
    const links = data.parent_invitations || [];
    if (!links.length) throw new Error("Нет ссылки. Проверьте ID родителя в CRM.");
    if (links.length === 1 && await copyTextToClipboard(links[0].bot_url)) {
      if (current()) showNotice(data.demo ? "Тестовая ссылка скопирована" : "Ссылка для родителя скопирована");
    } else if (current()) {
      openParentInvitationPreview(student.id);
    }
  } catch (error) {
    if (current()) showNotice(error.message || "Не удалось получить приглашение", "danger");
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}

function studentProfileMarkup(student) {
  const canManage = canManageStudentRecords();
  const canViewDetails = canManage || hasTeacherCapabilities();
  const tabs = [
    ["overview","Обзор","layout-grid"], ["data","Данные",canManage ? "pencil" : "user-round"],
    ["access","Связи","link"], ["finance","Астрокоины","wallet"], ["history","История","history"],
  ].filter(([tab]) => canViewDetails || ["overview","finance"].includes(tab));
  const active = tabs.some(([key]) => key === state.studentProfileTab) ? state.studentProfileTab : "overview";
  const panel = key => `data-profile-panel="${key}" ${active === key ? "" : "hidden"}`;
  const status = studentRegistryStatus(student.status);
  const birth = student.birthDate
    ? new Date(`${student.birthDate.slice(0, 10)}T12:00:00`).toLocaleDateString("ru-RU") : "—";
  const initials = student.name.trim().split(/\s+/).slice(0,2).map(word => word[0]).join("").toUpperCase();
  const history = [...student.history].sort((a,b) => new Date(b.occurredAt) - new Date(a.occurredAt));
  const family = student.parentNames.join(", ");
  const connected = (name, detail, icon, ids) => `<button type="button" class="sp-person" data-profile-tab="access">
    <i data-lucide="${icon}"></i>
    <span>${escapeHtml(name)}${detail ? `<span class="sp-person-detail">${escapeHtml(detail)}</span>` : ""}</span>
    <small class="${ids.length ? "sp-online" : "sp-offline"}">${ids.length ? "Есть связь" : "Нет связи"}</small>
    <i data-lucide="chevron-right"></i></button>`;
  const fact = studentProfileFact;
  return `<div class="student-profile-page">
    <div class="sp-top">
      <button type="button" data-close-student-profile class="student-profile-back">
        <i data-lucide="arrow-left"></i>${state.studentProfileOrigin ? "Назад" : "К ученикам"}
      </button>
      ${canManage ? '<button class="sp-edit" type="button" data-profile-tab="data"><i data-lucide="pencil"></i>Редактировать</button>' : ""}
    </div>
    <header class="sp-identity">
      <span class="sp-avatar" aria-hidden="true">${escapeHtml(initials || "У")}</span>
      <div class="sp-name"><h3>${escapeHtml(student.name)}</h3>
        <span class="student-registry-status is-${status.tone}">${escapeHtml(status.label)}</span>
      </div>
      <button type="button" class="sp-balance" data-profile-tab="finance" title="Открыть операции">
        <span class="sp-coin" aria-hidden="true">А</span>
        <strong>${Number(student.balance).toLocaleString("ru-RU")} AC</strong>
        <i data-lucide="chevron-right"></i>
      </button>
    </header>
    <nav class="student-profile-tabs" aria-label="Разделы карточки ученика">
      ${tabs.map(([key,label,icon]) => `<button type="button" data-profile-tab="${key}" aria-pressed="${active === key}"><i data-lucide="${icon}"></i><span>${label}</span></button>`).join("")}
    </nav>
    <section class="sp-overview" ${panel("overview")}>
      <section class="sp-block">
        <h4><i data-lucide="graduation-cap"></i>Обучение</h4>
        <div class="sp-facts">
          ${fact("Группа", student.group)}
          ${fact("Курс", student.course)}
          ${fact("Преподаватель", registryStudentTeachers(student).join(", "))}
          ${fact("Площадка", student.venue)}
        </div>
      </section>
      <section class="sp-block">
        <h4><i data-lucide="users"></i>Семья</h4>
        ${canViewDetails ? `<div class="sp-connections">
          ${connected(student.parentNames.length > 1 ? "Родители" : "Родитель", family, "user-round", student.parentMaxUserIds)}
          ${connected("Ученик", student.birthDate ? `${birth} г. р.` : "", "backpack", student.studentMaxUserIds)}
        </div>` : `<div class="sp-facts">${fact("Родитель", family || "—")}${fact("Дата рождения ученика", birth)}</div>`}
      </section>
    </section>
    ${canManage ? studentEditPanel(student, panel("data")) : canViewDetails ? `
      <section class="sp-block" ${panel("data")}>
        <div class="sp-facts">${fact("Фамилия",student.lastName)}${fact("Имя",student.firstName)}
          ${fact("Дата рождения",birth)}${fact("Статус",status.label)}${fact("ID ученика в LMS",student.lmsId)}</div>
      </section>` : ""}
    ${canViewDetails ? `<section class="sp-block" ${panel("access")}>
      ${studentAccessPanel(student)}
    </section>` : ""}
    <section class="sp-finance" ${panel("finance")}>${studentFinancePanel(student, canManage)}</section>
    ${canManage ? `<section class="sp-block" ${panel("history")}>
      <div class="sp-facts sp-dates">
        ${fact("Добавлен",formatRegistryDate(student.importedAt))}
        ${fact("Обновлён",formatRegistryDate(student.updatedAt))}
        ${fact("Статус изменён",formatRegistryDate(student.statusUpdatedAt))}
        ${fact("Выбыл",student.departedAt ? formatRegistryDate(student.departedAt) : "—")}
      </div>
    </section>
    <section class="sp-block" ${panel("history")}><div id="studentActionTimeline">${auditPanel(`student:${student.id}`,true)}</div></section>` : ""}
    ${canViewDetails ? `<section class="sp-block student-history" ${panel("history")}>
      <h4><i data-lucide="history"></i>Изменения карточки <small>${history.length}</small></h4>
      <div class="student-history-list">
        ${history.length ? history.map(event => {
          const copy = studentHistoryCopy(event);
          return `<article class="student-history-item is-${escapeHtml(event.eventType)}">
            <span class="student-history-dot" aria-hidden="true"></span>
            <span class="student-history-copy"><strong>${escapeHtml(copy.title)}</strong>
              ${copy.detail && copy.detail !== copy.title ? `<span>${escapeHtml(copy.detail)}</span>` : ""}
              ${event.actorName ? `<small>${escapeHtml(event.actorName)}</small>` : ""}
            </span>
            <time datetime="${escapeHtml(event.occurredAt)}">${formatRegistryDate(event.occurredAt)}</time>
          </article>`;
        }).join("") : '<div class="empty-state compact-empty">История пока пуста</div>'}
      </div>
    </section>` : ""}
  </div>`;
}

document.addEventListener("change", event => {
  const select = event.target.closest("[data-student-profile-form] [name=status]");
  if (!select) return;
  const note = select.form.querySelector(".sp-warning");
  note.hidden = select.value === select.dataset.initialStatus || select.value === "active";
  note.textContent = select.value === "departed"
    ? "При выбытии вклад закроется. Срок доступа зависит от настроек города."
    : "Проверьте статус перед сохранением. Ученик уйдёт из списка активных.";
});

document.addEventListener("click", event => {
  if (!event.target.closest("[data-student-profile-cancel]") || state.studentMutationSaving) return;
  state.studentProfileTab = "overview";
  renderStudentRegistry();
  qs(".sp-edit")?.focus({preventScroll:true});
  qs(".student-profile-page")?.scrollIntoView({block:"start"});
});

function registryStudentTeachers(student) {
  const names = student.linkedTeachers?.length ? student.linkedTeachers : [student.teacher];
  return names.map((name) => String(name || "").trim()).filter(Boolean);
}

function filteredRegistryStudents(students) {
  const query = state.studentRegistrySearch.trim().toLowerCase();
  const teacher = state.studentRegistryTeacherFilter;
  return students.filter((student) => {
    const matchesTeacher = !teacher ||
      registryStudentTeachers(student).some((name) => name.toLocaleLowerCase("ru") === teacher);
    const matchesGroup = state.studentRegistryGroupFilter === "all" ||
      student.group === state.studentRegistryGroupFilter;
    const searchText = [
      student.name, student.lmsId, student.group, student.course, student.venue,
      student.teacher, ...(student.linkedTeachers || []),
    ].join(" ").toLowerCase();
    return matchesTeacher && matchesGroup && (!query || searchText.includes(query));
  }).sort((left, right) => {
    const statusOrder = { active: 0, departed: 1, archived: 2 };
    const statusCompare = (statusOrder[left.status] ?? 3) - (statusOrder[right.status] ?? 3);
    const groupCompare = (left.group || "").localeCompare(right.group || "", "ru");
    return statusCompare || groupCompare || left.name.localeCompare(right.name, "ru");
  });
}

function renderStudentRegistry() {
  window.clearTimeout(studentRegistrySearchTimer);
  const panel = qs("#staffStudentHistory");
  if (!panel) return;

  if (state.adminStudentsLoading || (!state.adminStudentsLoaded && !state.adminStudentsError)) {
    panel.innerHTML = `
      <div class="student-registry-loading" role="status">
        <span class="button-spinner" aria-hidden="true"></span>
        <strong>Загружаем учеников</strong>
      </div>
    `;
    return;
  }

  if (state.adminStudentsError) {
    panel.innerHTML = `
      <div class="empty-state student-registry-error">
        <i data-lucide="circle-alert"></i>
        <strong>Не удалось загрузить учеников</strong>
        <span>${escapeHtml(state.adminStudentsError)}</span>
        <button class="secondary-action" type="button" data-retry-student-registry>
          <i data-lucide="refresh-cw"></i><span>Повторить</span>
        </button>
      </div>
    `;
    refreshIcons();
    return;
  }

  const allStudents = state.adminStudents;
  if (state.studentProfileId) {
    const selectedStudent = allStudents.find((student) => student.id === state.studentProfileId);
    if (!selectedStudent || !canViewStudentProfiles()) {
      state.studentProfileId = "";
    } else {
      panel.innerHTML = studentProfileMarkup(selectedStudent);
      refreshIcons();
      return;
    }
  }
  const groups = [...new Set(allStudents.map((student) => student.group).filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, "ru"));
  const teachers = new Map(allStudents.flatMap(registryStudentTeachers)
    .map((name) => [name.toLocaleLowerCase("ru"), name]));
  if (!teachers.has(state.studentRegistryTeacherFilter)) state.studentRegistryTeacherFilter = "";
  const filteredStudents = filteredRegistryStudents(allStudents);
  const visibleStudents = filteredStudents.slice(
    0,
    Math.max(STUDENT_REGISTRY_PAGE_SIZE, state.studentRegistryVisibleCount),
  );
  const remainingStudents = Math.max(0, filteredStudents.length - visibleStudents.length);
  const staffRole = primaryStaffRole();
  const canManage = canManageStudentRecords();
  const selecting = canManage && state.studentRegistryBulkMode;
  if (selecting) {
    const availableIds = new Set(allStudents.map((student) => student.id));
    state.studentRegistrySelection = new Set([...state.studentRegistrySelection].filter((id) => availableIds.has(id)));
  }
  const selection = state.studentRegistrySelection;
  const allMatchingSelected = filteredStudents.every((student) => selection.has(student.id));
  const registryTitle = staffRole === "teacher"
    ? "Мои ученики"
    : staffRole === "curator"
      ? "Ученики филиала"
      : "Ученики";

  panel.innerHTML = `
    <div class="admin-section-toolbar student-registry-heading ${canManage ? "can-manage" : ""}">
      <h3>${registryTitle}</h3>
      <div class="student-registry-heading-actions">
        ${canManage ? `
          <button class="secondary-action" type="button" data-student-bulk-toggle aria-pressed="${selecting}">
            <i data-lucide="${selecting ? "x" : "list-checks"}"></i><span>${selecting ? "Отмена" : "Выбрать"}</span>
          </button>
        ` : ""}
        ${canManage && !selecting ? `
          <button class="primary-action" type="button" data-toggle-student-create>
            <i data-lucide="user-plus"></i><span>Добавить</span>
          </button>
        ` : ""}
        <button class="secondary-action student-registry-refresh" type="button" data-retry-student-registry aria-label="Обновить список учеников" title="Обновить список учеников">
          <i data-lucide="refresh-cw"></i><span>Обновить</span>
        </button>
        ${canEditStudentAccessPolicy() ? `
          <button class="icon-button student-registry-settings" type="button" data-toggle-student-access-policy
            aria-controls="studentAccessPolicyEditor" aria-expanded="${state.studentAccessPolicyOpen}"
            aria-label="Доступ после выбытия" title="Доступ после выбытия"><i data-lucide="settings-2"></i></button>
        ` : ""}
      </div>
    </div>
    ${studentAccessPolicyEditor()}
    ${canManage ? studentCreateEditor() : ""}
    <div class="student-registry-controls">
    <div class="admin-filter-toolbar student-registry-filters">
      <label class="search-field">
        <i data-lucide="search"></i>
        <input id="studentRegistrySearch" type="search" value="${escapeHtml(state.studentRegistrySearch)}" placeholder="ФИО, группа, ID или преподаватель" />
        <button class="search-clear" type="button" data-clear-student-registry-search ${state.studentRegistrySearch ? "" : "hidden"}><i data-lucide="x"></i></button>
      </label>
      <select id="studentRegistryGroupFilter" aria-label="Группа">
        <option value="all">Все группы</option>
        ${groups.map((group) => `<option value="${escapeHtml(group)}" ${state.studentRegistryGroupFilter === group ? "selected" : ""}>${escapeHtml(group)}</option>`).join("")}
      </select>
      <select id="studentRegistryTeacherFilter" aria-label="Преподаватель">
        <option value="">Все преподаватели</option>
        ${[...teachers].sort(([, a], [, b]) => a.localeCompare(b, "ru")).map(([id, name]) =>
          `<option value="${escapeHtml(id)}" ${id === state.studentRegistryTeacherFilter ? "selected" : ""}>${escapeHtml(name)}</option>`,
        ).join("")}
      </select>
    </div>
    ${selecting ? `<div class="student-bulk-toolbar">
      <strong aria-live="polite">Выбрано: ${selection.size}</strong>
      <div>
        <button class="text-action" type="button" data-student-bulk-all ${allMatchingSelected ? "disabled" : ""}>Выбрать по фильтру (${filteredStudents.length})</button>
        ${selection.size ? '<button class="text-action" type="button" data-student-bulk-clear>Снять выбор</button>' : ""}
      </div>
      <button class="primary-action" type="button" data-student-bulk-edit ${selection.size ? "" : "disabled"}>Изменить</button>
    </div>` : ""}
    </div>
    <div class="student-registry-list">
      ${visibleStudents.length ? visibleStudents.map((student) => {
        const status = studentRegistryStatus(student.status);
        const meta = [student.group, ...registryStudentTeachers(student)].filter(Boolean);
        const checked = selecting && selection.has(student.id);
        return `
          <button class="student-registry-card ${selecting ? "is-selecting" : ""}" type="button"
            ${selecting ? `data-student-bulk-id="${escapeHtml(student.id)}" aria-label="${escapeHtml(student.name)}" aria-pressed="${checked}"`
              : canViewStudentProfiles() ? `data-open-student-profile="${escapeHtml(student.id)}"` : "disabled"}>
              ${selecting ? '<span class="student-registry-checkbox" aria-hidden="true"><i data-lucide="check"></i></span>' : ""}
              <span class="student-registry-mark">${escapeHtml(student.name.trim().slice(0, 1).toUpperCase() || "У")}</span>
              <span class="student-registry-main">
                <span class="student-registry-name-row">
                  <strong>${escapeHtml(student.name)}</strong>
                  ${student.status === "active"
                    ? `<span class="student-registry-balance">${student.balance} AC</span>`
                    : `<span class="student-registry-status is-${status.tone}">${status.label}</span>`}
                </span>
                ${meta.length ? `<span class="student-registry-meta">${meta.map((item) => `<span>${escapeHtml(item)}</span>`).join("")}</span>` : ""}
              </span>
          </button>
        `;
      }).join("") : `
        <div class="empty-state student-registry-empty">
          <i data-lucide="users"></i>
          <strong>Ученики не найдены</strong>
          <button class="secondary-action" type="button" data-reset-student-registry>Сбросить фильтры</button>
        </div>
      `}
    </div>
    ${remainingStudents ? `
      <div class="student-registry-pagination">
        <span>${visibleStudents.length} из ${filteredStudents.length}</span>
        <button class="secondary-action" type="button" data-show-more-students>
          <i data-lucide="chevrons-down"></i>
          <span>Показать ещё ${Math.min(STUDENT_REGISTRY_PAGE_SIZE, remainingStudents)}</span>
        </button>
      </div>
    ` : ""}
  `;
  refreshIcons();
}

async function openAdminStudentProfile(studentId, { tenant = "", trigger = null, push = true, fromHistory = false } = {}) {
  if (!canViewStudentProfiles()) return;
  const normalizedId = String(studentId || "");
  if (!normalizedId || state.studentProfileOpening || state.studentProfileReturning) return;
  if (state.view === "wallet" && state.studentProfileId === normalizedId &&
      (!tenant || tenant === apiContext.tenantSlug)) return;
  state.studentProfileOpening = true;
  const orderDialog = qs("#orderDialog");
  const sourceFeed = trigger?.closest("[data-audit-panel]")?.dataset.auditPanel;
  const feed = sourceFeed ? auditFeed(sourceFeed) : null;
  const origin = {
    view: state.view,
    tenant: apiContext.tenantSlug,
    adminTab: state.adminTab,
    profileId: state.view === "wallet" ? state.studentProfileId : "",
    profileTab: state.studentProfileTab,
    previous: state.view === "wallet" ? state.studentProfileOrigin : null,
    usesBrowserHistory: push || fromHistory,
    scroll: window.scrollY,
    orderId: orderDialog.hidden ? "" : orderDialog.dataset.orderId,
    orderScroll: qs("#orderDialogContent").scrollTop,
    registrySearch: state.studentRegistrySearch,
    registryGroup: state.studentRegistryGroupFilter,
    registryTeacher: state.studentRegistryTeacherFilter,
    registryCount: state.studentRegistryVisibleCount,
    storeFiltersOpen: state.storeFiltersOpen,
    trigger,
    auditEntryId: trigger?.closest("[data-audit-entry]")?.dataset.auditEntry,
    auditGroupId: trigger?.closest("[data-audit-group]")?.dataset.auditGroup,
    audit: feed ? {
      kind: sourceFeed, filters: { ...feed.filters }, filtersOpen: feed.filtersOpen,
      count: feed.rows.length, groupMinutes: feed.groupMinutes, openGroups: [...feed.openGroups],
    } : null,
  };
  try {
    if (tenant && tenant !== apiContext.tenantSlug) {
      await switchTenant(tenant);
      if (apiContext.tenantSlug !== tenant) {
        showNotice("Ученик недоступен в выбранном городе", "danger");
        return;
      }
    }
    if (!state.adminStudentsLoaded) await loadAdminStudents();
    if (!state.adminStudents.some((student) => student.id === normalizedId)) {
      if (origin.tenant && origin.tenant !== apiContext.tenantSlug) await switchTenant(origin.tenant);
      showNotice("Ученик не найден в выбранном городе", "danger");
      return;
    }
    state.studentProfileOrigin = origin;
    state.studentProfileTab = canManageStudentRecords() || hasTeacherCapabilities() ? "overview" : "finance";
    state.studentProfileId = normalizedId;
    closeOrderDialog();
    if (state.view !== "wallet") setView("wallet", { push });
    else {
      writeViewHistory("wallet", { push });
      renderStudentRegistry();
    }
    window.scrollTo({ top: 0, behavior: "instant" });
    qs("[data-close-student-profile]")?.focus({ preventScroll: true });
    await Promise.all([
      loadStudentLedger(normalizedId),
      typeof loadStudentBank === "function" ? loadStudentBank(normalizedId) : Promise.resolve(),
    ]);
  } finally {
    state.studentProfileOpening = false;
  }
}

async function returnFromStudentProfile() {
  if (state.studentProfileReturning) return;
  const origin = state.studentProfileOrigin;
  if (!origin) {
    state.studentProfileId = "";
    renderStudentRegistry();
    return;
  }
  const switching = Boolean(origin.tenant && origin.tenant !== apiContext.tenantSlug);
  if (switching) {
    const profileId = state.studentProfileId;
    state.studentProfileReturning = true;
    try { await switchTenant(origin.tenant); }
    finally { state.studentProfileReturning = false; }
    if (apiContext.tenantSlug !== origin.tenant) {
      state.studentProfileId = profileId;
      state.studentProfileOrigin = origin;
      return;
    }
  }
  state.studentProfileOrigin = origin.previous;
  state.studentProfileId = origin.profileId;
  state.studentProfileTab = origin.profileTab;
  state.studentRegistrySearch = origin.registrySearch;
  state.studentRegistryGroupFilter = origin.registryGroup;
  state.studentRegistryTeacherFilter = origin.registryTeacher;
  state.studentRegistryVisibleCount = origin.registryCount;
  state.adminTab = origin.adminTab;
  state.storeFiltersOpen = origin.storeFiltersOpen;
  if (origin.view === "wallet" && state.view === "wallet") {
    writeViewHistory("wallet");
    renderStudentRegistry();
  } else setView(origin.view);
  if (origin.view === "admin") renderAdminPanel();
  if (origin.view === "store") renderProducts();
  if (switching && origin.audit && state.view === origin.view) {
    const saved = origin.audit;
    const feed = auditFeed(saved.kind);
    Object.assign(feed, { filters: saved.filters, filtersOpen: saved.filtersOpen, groupMinutes: saved.groupMinutes });
    await loadAuditFeed(saved.kind, true);
    while (feed.more && !feed.error && feed.rows.length < saved.count) {
      const count = feed.rows.length;
      await loadAuditFeed(saved.kind);
      if (feed.rows.length <= count) break;
    }
    feed.openGroups = new Set(saved.openGroups);
    renderAuditCurrent(saved.kind);
  }
  if (state.view !== origin.view) return;
  if (origin.orderId) {
    await openOrderDetails(origin.orderId);
    qs("#orderDialogContent").scrollTop = origin.orderScroll;
  }
  requestAnimationFrame(() => {
    if (state.view !== origin.view) return;
    window.scrollTo({ top: origin.scroll, behavior: "instant" });
    const original = origin.trigger;
    if (!original) return;
    const selector = original.dataset.auditStudent
      ? `[data-audit-student="${CSS.escape(original.dataset.auditStudent)}"]`
      : original.dataset.openStudentProfile
        ? `[data-open-student-profile="${CSS.escape(original.dataset.openStudentProfile)}"]`
        : "";
    const panel = origin.orderId ? qs("#orderDialog") : qs(".view.is-active");
    const source = origin.auditEntryId
      ? panel?.querySelector(`[data-audit-entry="${CSS.escape(origin.auditEntryId)}"]`)
      : origin.auditGroupId
        ? panel?.querySelector(`[data-audit-group="${CSS.escape(origin.auditGroupId)}"] > summary`)
        : panel;
    (original.isConnected ? original : selector ? source?.querySelector(selector) : null)
      ?.focus({ preventScroll: true });
  });
}

function adminHistoryStatus(status) {
  return {
    success: { label: "Выполнено", icon: "check" },
    partial: { label: "Требует внимания", icon: "triangle-alert" },
    error: { label: "Ошибка", icon: "x" },
  }[status] || { label: "Выполнено", icon: "check" };
}

function adminHistoryFacts(entry) {
  const payload = entry.payload || {};
  const facts = [];
  const add = (label, value) => {
    if (value === undefined || value === null || value === "") return;
    facts.push([label, String(value)]);
  };
  if (entry.action === "amocrm.students_synced") {
    add("Получено сделок", Array.isArray(payload.lead_ids) ? payload.lead_ids.length : 0);
    add("Создано учеников", Number(payload.created_students || 0));
    add("Уже были в системе", Number(payload.existing_students || 0));
    add("Не хватает данных", Object.keys(payload.incomplete_leads || {}).length);
  } else if (entry.action === "amocrm.student_status_updated") {
    add("Найдено учеников", Number(payload.matched_students || 0));
    add("Статус изменен", Number(payload.updated_students || 0));
    add("Не найдены", Array.isArray(payload.unmatched_lead_ids) ? payload.unmatched_lead_ids.length : 0);
  } else if (entry.action === "amocrm.sync_failed") {
    add("Причина", payload.error || "Синхронизация не выполнена");
  } else {
    add("Файл", payload.filename);
    add("Товар", payload.name || payload.sku);
    const number = publicOrderNumber(payload);
    add("Заказ", number ? `№${number}` : "");
    add("Создано", payload.created_students ?? payload.created_products);
    add("Обновлено", payload.updated_students ?? payload.updated_products);
    add("Количество", payload.quantity ?? payload.credited_students);
    add("Сумма", payload.total_astrocoins ? `${payload.total_astrocoins} AC` : "");
    add("Роль", payload.role || payload.staff_role);
  }
  return facts.slice(0, 5);
}

function renderAdminHistory() {
  const panel = qs("#adminPanel");
  if (!panel) return;
  const query = normalizeOrderQuery(state.adminEntitySearch).toLowerCase();
  const entries = state.adminHistory.filter((entry) => {
    const isAmoCrmEvent = entry.action.startsWith("amocrm.");
    if (isAmoCrmEvent) return false;
    const text = [
      entry.title,
      entry.category,
      entry.actorName,
      entry.action,
      JSON.stringify(entry.payload || {}),
    ].join(" ").toLowerCase();
    return !query || text.includes(query);
  });
  const issueCount = entries.filter((entry) => entry.status !== "success").length;

  panel.innerHTML = `
    <div class="admin-section-toolbar admin-history-heading">
      <div><h3>Действия сотрудников</h3><span>Изменения товаров, заказов, складов, доступов и настроек</span></div>
      <button class="secondary-action" type="button" data-retry-admin-history ${state.adminHistoryLoading ? "disabled" : ""}>
        <i data-lucide="refresh-cw"></i><span>Обновить</span>
      </button>
    </div>
    <div class="admin-history-controls">
      <label class="search-field"><i data-lucide="search"></i><input id="adminEntitySearch" type="search" value="${escapeHtml(state.adminEntitySearch)}" placeholder="Событие или сотрудник" /><button class="search-clear" type="button" data-clear-admin-search ${state.adminEntitySearch ? "" : "hidden"}><i data-lucide="x"></i></button></label>
      <select id="adminHistoryPeriod" aria-label="Период истории">
        ${[[7, "7 дней"], [30, "30 дней"], [90, "3 месяца"], [365, "Год"]].map(([days, label]) => `<option value="${days}" ${state.adminHistoryPeriod === days ? "selected" : ""}>${label}</option>`).join("")}
      </select>
    </div>
    <div class="admin-history-summary">
      <span><strong>${entries.length}</strong> событий</span>
      <span class="${issueCount ? "has-issues" : ""}"><strong>${issueCount}</strong> требуют внимания</span>
    </div>
    ${state.adminHistoryLoading ? `
      <div class="admin-history-loading"><span class="loading-spinner"></span><strong>Загружаем историю</strong></div>
    ` : state.adminHistoryError ? `
      <div class="empty-state admin-history-empty"><i data-lucide="circle-alert"></i><strong>${escapeHtml(state.adminHistoryError)}</strong><button class="secondary-action" type="button" data-retry-admin-history>Повторить</button></div>
    ` : `
      <div class="admin-history-list">
        ${entries.length ? entries.map((entry) => {
          const status = adminHistoryStatus(entry.status);
          const facts = adminHistoryFacts(entry);
          return `<article class="admin-history-entry is-${escapeHtml(entry.status)}">
            <span class="admin-history-mark"><i data-lucide="${status.icon}"></i></span>
            <div class="admin-history-main">
              <div class="admin-history-title"><strong>${escapeHtml(entry.title)}</strong><span>${escapeHtml(entry.category)}</span></div>
              ${facts.length ? `<div class="admin-history-facts">${facts.map(([label, value]) => `<span><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong></span>`).join("")}</div>` : ""}
              <div class="admin-history-meta"><span>${escapeHtml(entry.actorName)}</span>${entry.actorMaxUserId ? `<span>MAX ID ${entry.actorMaxUserId}</span>` : ""}<span>${escapeHtml(status.label)}</span></div>
            </div>
            <time datetime="${escapeHtml(entry.createdAt)}">${formatRegistryDate(entry.createdAt)}</time>
          </article>`;
        }).join("") : `<div class="empty-state admin-history-empty"><i data-lucide="history"></i><strong>Событий за этот период нет</strong><span>Новые действия появятся здесь автоматически.</span></div>`}
      </div>
    `}
  `;
  refreshIcons();
}

if (apiContext.demoMode && !state.adminHistory.length) {
  const now = new Date();
  state.adminHistory = [
    normalizeAdminHistoryEntry({
      id: "demo-history-product",
      action: "product.updated",
      title: "Товар изменен",
      category: "Товары",
      status: "success",
      actor_name: "Администратор",
      actor_max_user_id: 53364725,
      payload: { name: "Набор для творчества", sku: "CREATIVE-01" },
      created_at: now.toISOString(),
    }),
    normalizeAdminHistoryEntry({
      id: "demo-history-order",
      action: "miniapp_order.cancelled",
      title: "Заказ отменен",
      category: "Заказы",
      status: "success",
      actor_name: "Директор",
      payload: { order_number: 184 },
      created_at: new Date(now.getTime() - 45 * 60 * 1000).toISOString(),
    }),
  ];
  state.adminHistoryLoaded = true;
}

function crmPreviewMarkup(preview) {
  const rows = preview.preview_rows || [];
  if (!rows.length) return "";
  const statuses = {
    all: "Все", new: "Новые", updated: "Изменятся", unchanged: "Без изменений", error: "Ошибки",
  };
  const fieldLabels = {
    status: "Статус", status_name: "Статус", city: "Город", group_name: "Группа",
    teacher_name: "Преподаватель", venue_name: "Площадка",
    course_name: "Курс", first_name: "Имя", last_name: "Фамилия", birth_date: "Дата рождения",
    deal_id: "Сделка CRM", crm_deal_id: "Сделка CRM", uuid: "UUID CRM", crm_uuid: "UUID CRM",
    lms_student_id: "LMS ID", parent_contact_ids: "ID родителя в CRM", contacts: "Связанные контакты", contact_ids: "ID контактов", contact_names: "Имена контактов",
  };
  const cities = new Map();
  for (const row of rows) {
    const city = row.city_name || "";
    cities.set(city, (cities.get(city) || 0) + 1);
  }
  const cityRows = state.crmPreviewCity === null ? rows : rows.filter((row) => (row.city_name || "") === state.crmPreviewCity);
  const filtered = !preview.dry_run || state.crmPreviewFilter === "all" ? cityRows
    : cityRows.filter((row) => row.result === state.crmPreviewFilter);
  const value = (field, input) => field === "status" && input
    ? studentRegistryStatus(input).label : input || "—";
  const renderRow = (row) => {
    const result = escapeHtml(row.result);
    if (preview.dry_run && row.result === "error") {
      return `<article class="crm-preview-row" data-result="${result}">
        ${row.errors?.length ? `<ul class="crm-cell-errors" aria-label="Ячейки и типы ошибок">${row.errors.map((error) =>
          `<li>${error.cell ? `<code>${escapeHtml(error.cell)}</code>` : ""}<span>${escapeHtml(error.message)}</span></li>`,
        ).join("")}</ul>` : `<p class="crm-preview-error">${escapeHtml(row.error || "Строка не прошла проверку")}</p>`}
      </article>`;
    }
    const name = escapeHtml(row.student_name || "Без имени");
    if (preview.dry_run && row.result === "updated" && row.changes?.length) {
      return `<article class="crm-preview-row crm-preview-change-row" data-result="${result}">
        <strong>${name}</strong>
        <dl>${row.changes.map((change) => `<div>
          <dt>${escapeHtml(fieldLabels[change.field] || change.field)}</dt>
          <dd><span>${escapeHtml(value(change.field, change.before))}</span><b aria-label="изменится на">→</b><strong>${escapeHtml(value(change.field, change.after))}</strong></dd>
        </div>`).join("")}</dl>
      </article>`;
    }
    return `<article class="crm-preview-row" data-result="${result}">
      <div class="crm-preview-row-title"><strong>${name}</strong>
        ${preview.dry_run ? `<span>${escapeHtml(statuses[row.result] || "")}</span>` : ""}</div>
      <dl class="crm-preview-row-facts">
        ${[["Город", row.city_name], ["Группа", row.group_name], ["Преподаватель", row.teacher_name], ["Строка", row.row_number]].map(([label, fact]) =>
          `<div><dt>${label}</dt><dd>${escapeHtml(fact || "—")}</dd></div>`).join("")}
      </dl>
    </article>`;
  };
  return `<section class="crm-preview-review" aria-label="Строки импорта">
    ${cities.size > 1 ? `<div class="crm-preview-filters crm-preview-cities" role="group" aria-label="Город">
      ${[...cities.entries()].sort(([a], [b]) => a.localeCompare(b, "ru")).map(([city, count]) => `<button class="secondary-action" type="button"
        data-crm-preview-city="${escapeHtml(city)}" aria-pressed="${state.crmPreviewCity === city}">
        ${escapeHtml(city || "Город не указан")} <strong>${count}</strong></button>`).join("")}
    </div>` : ""}
    ${preview.dry_run ? `<div class="crm-preview-filters" role="group" aria-label="Результат строки">
      ${Object.entries(statuses).map(([key, label]) => `<button class="secondary-action" type="button"
        data-crm-preview-filter="${key}" aria-pressed="${state.crmPreviewFilter === key}">
        ${label} <strong>${key === "all" ? cityRows.length : cityRows.filter((row) => row.result === key).length}</strong></button>`).join("")}
    </div>` : ""}
    <div class="crm-preview-rows">
      ${filtered.slice(0, state.crmPreviewLimit).map(renderRow).join("") || '<div class="empty-state compact-empty">Строк с таким результатом нет</div>'}
    </div>
    ${filtered.length > state.crmPreviewLimit ? '<button class="secondary-action" type="button" data-crm-preview-more>Показать ещё строки</button>' : ""}
  </section>`;
}

function renderAdminPanel() {
  if (["summary", "inventory", "students"].includes(state.adminTab)) state.adminTab = "settings";
  const adminTitles = {
    settings: "Настройки города",
    products: "Товары и остатки",
    warehouses: "Склады",
    crm: "Импорт учеников и групп",
    contacts: "Связи доступа",
    staff: "Сотрудники",
    history: "История",
    audit: "Аудит действий",
  };
  qs("#adminViewTitle").textContent = adminTitles[state.adminTab] || "Операции";
  const adminRoleEyebrow = qs("#adminRoleEyebrow");
  if (adminRoleEyebrow) {
    adminRoleEyebrow.hidden = ["history", "settings"].includes(state.adminTab);
    adminRoleEyebrow.textContent =
      primaryStaffRole() === "partner_director" ? "Директор" : "Админ";
  }
  qsa(".admin-tab").forEach((button) => {
    if (button.dataset.adminTab === "audit") button.hidden = !fullAuditEnabled();
    button.classList.toggle("is-active", button.dataset.adminTab === state.adminTab);
  });

  if (["history", "audit"].includes(state.adminTab)) {
    renderAdminHistory();
    return;
  }

  if (state.adminTab === "settings") {
    renderCitySettingsPanel();
    return;
  }

  if (state.adminTab === "products") {
    const importingDisabled = state.productImporting ? "disabled" : "";
    const savingDisabled = state.productSaving || state.deletingProductId ? "disabled" : "";
    const editing = products.find((product) => product.id === state.editingProductId);
    const editorOpen = state.productEditorOpen || Boolean(editing);
    const photoPreviewUrl = state.productPhotoPreviewUrl || (state.productPhotoRemoved ? "" : editing?.photoUrl || "");
    const catalogWarehouseOptions = allCatalogWarehouses();
    const editingInventories = new Map(
      (editing ? productWarehouses(editing) : []).map((warehouse) => [warehouse.id, warehouse]),
    );
    const editingStockTotal = [...editingInventories.values()].reduce(
      (total, warehouse) => total + Number(warehouse.stock || 0),
      0,
    );
    const inventoryRows = catalogWarehouseOptions
      .map((warehouse, index) => {
        const current = editingInventories.get(warehouse.id);
        const selected = Boolean(current) || (
          !editing && (
            state.defaultWarehouseId
              ? warehouse.id === state.defaultWarehouseId
              : index === 0
          )
        );
        const reserved = Number(current?.reserved || 0);
        const stock = Number(current?.stock || 0);
        return `
          <div class="product-inventory-row ${selected ? "is-selected" : ""}" data-product-inventory-row="${escapeHtml(warehouse.id)}">
            <label class="product-warehouse-choice">
              <input
                type="checkbox"
                data-product-warehouse-select="${escapeHtml(warehouse.id)}"
                ${selected ? "checked" : ""}
                ${reserved > 0 ? "disabled" : ""}
              />
              <span class="product-warehouse-check"><i data-lucide="check"></i></span>
              <span class="product-warehouse-copy">
                <strong>${escapeHtml(warehouse.name)}</strong>
                <small>${escapeHtml(warehouse.address || "Без примечания")}</small>
              </span>
            </label>
            <label class="product-stock-field">
              <span>Количество</span>
              <input
                type="number"
                inputmode="numeric"
                min="${reserved}"
                max="1000000"
                value="${stock}"
                data-product-warehouse-quantity="${escapeHtml(warehouse.id)}"
                ${selected ? "" : "disabled"}
              />
            </label>
            <div
              class="product-stock-state"
              data-product-warehouse-free="${escapeHtml(warehouse.id)}"
              data-reserved-quantity="${reserved}"
            >
              ${reserved > 0 ? `<span class="status-badge warn">В резерве ${reserved}</span>` : ""}
              <span>${selected ? `Свободно ${Math.max(stock - reserved, 0)} шт.` : "Не используется"}</span>
            </div>
          </div>
        `;
      })
      .join("");
    const productQuery = state.adminEntitySearch.trim().toLowerCase();
    const productCategoryMap = new Map();
    products.forEach((product) => {
      const label = normalizeProductCategoryName(product.category);
      const key = productCategoryKey(label);
      if (!productCategoryMap.has(key)) productCategoryMap.set(key, label);
    });
    const productCategories = Array.from(
      productCategoryMap,
      ([key, label]) => ({ key, label }),
    ).sort((left, right) => left.label.localeCompare(right.label, "ru"));
    if (state.productCategoryFilter !== "all") {
      const selectedCategoryKey = productCategoryKey(state.productCategoryFilter);
      state.productCategoryFilter = productCategoryMap.has(selectedCategoryKey)
        ? selectedCategoryKey
        : "all";
    }
    const productWarehouseOptions = allCatalogWarehouses();
    const productWarehouseIds = new Set(productWarehouseOptions.map((warehouse) => warehouse.id));
    if (
      state.productWarehouseFilter !== "all" &&
      !productWarehouseIds.has(state.productWarehouseFilter)
    ) {
      state.productWarehouseFilter = "all";
    }
    const visibleProducts = products.filter((product) => {
      const matchesQuery = !productQuery || productSearchText(product).includes(productQuery);
      const matchesStatus = state.productStatusFilter === "all" || (product.status || "active") === state.productStatusFilter;
      const matchesCategory = state.productCategoryFilter === "all" || productCategoryKey(product.category) === state.productCategoryFilter;
      const matchesWarehouse = state.productWarehouseFilter === "all" || productWarehouses(product).some(
        (warehouse) => warehouse.id === state.productWarehouseFilter,
      );
      return matchesQuery && matchesStatus && matchesCategory && matchesWarehouse;
    });
    qs("#adminPanel").innerHTML = `
      <div class="admin-section-toolbar">
        <div>
          <h3>Каталог товаров</h3>
          <span>${activeProducts().length} активных из ${products.length}</span>
        </div>
        ${
          editorOpen
            ? ""
            : `<div class="product-catalog-actions"><button class="secondary-action" type="button" data-export-products ${state.productExporting ? "disabled" : ""}><i data-lucide="file-down"></i><span>${state.productExporting ? "Выгружаем…" : "Выгрузить товары XLSX"}</span></button><button id="productCreateButton" class="primary-action" type="button">Добавить товар</button></div>`
        }
      </div>
      ${editorOpen ? "" : `<div class="admin-filter-toolbar product-catalog-filters">
        <label class="search-field"><i data-lucide="search"></i><input id="adminEntitySearch" type="search" value="${escapeHtml(state.adminEntitySearch)}" placeholder="Название или категория" /><button class="search-clear" type="button" data-clear-admin-search ${state.adminEntitySearch ? "" : "hidden"}><i data-lucide="x"></i></button></label>
        <select id="productStatusFilter" aria-label="Статус товара">
          <option value="all">Все статусы</option>
          <option value="active" ${state.productStatusFilter === "active" ? "selected" : ""}>Активные</option>
          <option value="hidden" ${state.productStatusFilter === "hidden" ? "selected" : ""}>Скрытые</option>
          <option value="archived" ${state.productStatusFilter === "archived" ? "selected" : ""}>В архиве</option>
        </select>
        <select id="productCategoryFilter" aria-label="Категория товара">
          <option value="all">Все категории</option>
          ${productCategories.map(({ key, label }) => `<option value="${escapeHtml(key)}" ${state.productCategoryFilter === key ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}
        </select>
        <select id="productWarehouseFilter" aria-label="Склад товара">
          <option value="all">Все склады</option>
          ${productWarehouseOptions.map((warehouse) => `<option value="${escapeHtml(warehouse.id)}" ${state.productWarehouseFilter === warehouse.id ? "selected" : ""}>${escapeHtml(warehouse.name)}</option>`).join("")}
        </select>
        <span>${visibleProducts.length} из ${products.length}</span>
      </div>`}
      ${editorOpen ? `
      <div class="product-editor admin-editor">
        <div class="product-editor-heading">
          <div>
            <h3>${editing ? "Редактирование товара" : "Новый товар"}</h3>
            <span>${editing ? "Измените данные и сохраните" : "Заполните карточку целиком"}</span>
          </div>
          <button
            id="productCancelEditButton"
            class="icon-button"
            type="button"
            title="Закрыть редактор"
            aria-label="Закрыть редактор"
            ${savingDisabled}
          ><i data-lucide="x"></i></button>
        </div>

        <div class="product-editor-main">
          <div class="product-photo-field">
            <span>Фото товара</span>
            <label class="product-photo-picker ${photoPreviewUrl ? "has-preview" : ""}">
              <input
                id="productPhotoFile"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                ${savingDisabled}
              />
              ${
                photoPreviewUrl
                  ? `<img src="${escapeHtml(photoPreviewUrl)}" alt="Фото товара" />`
                  : `<span class="product-photo-placeholder">
                      <i data-lucide="image-plus"></i>
                      <strong>Добавить фото</strong>
                      <small>JPEG, PNG или WebP до 10 МБ</small>
                    </span>`
              }
              <span class="product-photo-action">
                <i data-lucide="camera"></i>
                ${photoPreviewUrl ? "Заменить фото" : "Выбрать фото"}
              </span>
            </label>
            ${
              state.productPhotoFileName
                ? `<small class="product-photo-name">${escapeHtml(
                    state.productPhotoFileName,
                  )}</small>`
                : ""
            }
            ${photoPreviewUrl ? `<div class="product-photo-tools">
              <button type="button" class="secondary-action" data-crop-product-photo><i data-lucide="crop"></i><span>Изменить кадрирование</span></button>
              <button type="button" class="secondary-action danger-action" data-remove-product-photo><i data-lucide="trash-2"></i><span>Удалить</span></button>
            </div>` : ""}
          </div>

          <div class="product-form-grid">
            <label>
              <span>Статус</span>
              <select id="productStatus">
                ${["active", "hidden", "archived"]
                  .map(
                    (status) => `<option value="${status}" ${
                      (editing?.status || "active") === status ? "selected" : ""
                    }>${escapeHtml(productStatusLabel(status))}</option>`,
                  )
                  .join("")}
              </select>
            </label>
            <label class="product-field-wide">
              <span>Способ выдачи</span>
              <select id="productFulfillmentType">
                <option value="warehouse" ${(editing?.fulfillmentType || "warehouse") === "warehouse" ? "selected" : ""}>Со склада</option>
                <option value="digital_manual" ${["digital_manual", "digital_code"].includes(editing?.fulfillmentType) ? "selected" : ""}>Электронный товар</option>
              </select>
            </label>
            <label class="product-field-wide" data-digital-instant-option ${["digital_manual", "digital_code"].includes(editing?.fulfillmentType) ? "" : "hidden"}>
              <span><input id="productInstantDelivery" type="checkbox" ${editing?.fulfillmentType === "digital_code" ? "checked" : ""} /> Мгновенная выдача</span>
            </label>
            <label class="product-field-wide" ${editing?.fulfillmentType === "digital_manual" ? "" : "hidden"}>
              <span>Данные при покупке</span>
              <select id="productRecipientField">
                ${[["", "Не запрашивать"], ["steam_login", "Логин Steam"], ["roblox_username", "Username Roblox"], ["phone", "Номер телефона"]].map(([value, label]) => `<option value="${value}" ${(editing?.recipientField || "") === value ? "selected" : ""}>${label}</option>`).join("")}
              </select>
            </label>
            <label class="product-field-wide">
              <span>Название</span>
              <input id="productName" value="${escapeHtml(editing?.name || "")}" placeholder="Название товара" />
            </label>
            <label>
              <span>Категория</span>
              <input id="productCategory" value="${escapeHtml(editing?.category || "Без категории")}" />
            </label>
            <label>
              <span>Цена, AC</span>
              <input id="productPrice" type="number" min="0" value="${editing?.price ?? 0}" />
            </label>
            <label class="product-field-wide">
              <span>Описание</span>
              <textarea id="productDescription" rows="4" placeholder="Краткое описание товара">${escapeHtml(
                editing?.description || "",
              )}</textarea>
            </label>
            <section class="product-field-wide product-inventory-editor" ${(editing?.fulfillmentType || "warehouse") === "warehouse" ? "" : "hidden"}>
              <div class="product-inventory-head">
                <div>
                  <strong>Склады и остатки</strong>
                  <span>Выберите, где хранится товар, и укажите фактическое количество.</span>
                </div>
                <strong data-product-inventory-total>${editingStockTotal} шт.</strong>
              </div>
              ${
                inventoryRows
                  ? `<div class="product-inventory-list">${inventoryRows}</div>`
                  : `<div class="product-inventory-empty">
                      <i data-lucide="warehouse"></i>
                      <div><strong>Сначала добавьте склад</strong><span>После этого здесь можно будет указать остаток товара.</span></div>
                      <button class="secondary-action" type="button" data-open-product-warehouses>Перейти к складам</button>
                    </div>`
              }
            </section>
            <div class="product-field-wide product-code-editor" ${editing?.fulfillmentType === "digital_code" ? "" : "hidden"}>
              <div class="product-code-editor-head">
                <div>
                  <strong>Коды для автовыдачи</strong>
                  <span>По одному коду в строке. Уже сохраненные коды не заменяются.</span>
                </div>
                <span>${Number(editing?.stock || 0)} доступно · ${Number(editing?.issuedCodeCount || 0)} выдано</span>
              </div>
              <textarea id="productNewCodes" rows="6" placeholder="ROBLOX-XXXX-XXXX&#10;ROBLOX-YYYY-YYYY"></textarea>
              ${
                Array.isArray(editing?.codes) && editing.codes.length
                  ? `<details class="product-code-history"><summary>История кодов (${editing.codes.length})</summary><div>${editing.codes
                      .map(
                        (code) => {
                          const number = publicOrderNumber(code);
                          return `<div><code>${escapeHtml(code.code)}</code><span class="status-badge ${code.status === "available" ? "ok" : code.status === "issued" ? "info" : "danger"}">${code.status === "available" ? "Доступен" : code.status === "issued" ? "Выдан" : "Отключен"}</span>${code.student_name ? `<small>${escapeHtml(code.student_name)}</small>` : ""}${number ? `<small>Заказ №${escapeHtml(number)}</small>` : ""}${code.issued_at ? `<small>${escapeHtml(new Date(code.issued_at).toLocaleString("ru-RU"))}</small>` : ""}</div>`;
                        },
                      )
                      .join("")}</div></details>`
                  : ""
              }
            </div>
          </div>
        </div>

        <div class="product-editor-actions">
          <button id="productSaveButton" class="primary-action" type="button" ${savingDisabled}>
            <i data-lucide="save"></i>
            ${state.productSaving ? "Сохранение..." : "Сохранить товар"}
          </button>
          <button id="productCancelEditButtonBottom" class="secondary-action" type="button" ${savingDisabled}>
            Отмена
          </button>
        </div>
      </div>
      ` : ""}
      <details class="product-import-panel" ${state.productImportFileName ? "open" : ""}>
        <summary>
          <span class="product-import-icon"><i data-lucide="file-spreadsheet"></i></span>
          <span>
            <strong>Массовый импорт</strong>
            <small>Загрузка каталога из CSV или XLSX</small>
          </span>
          <i class="product-import-chevron" data-lucide="chevron-down"></i>
        </summary>
        <div class="product-import-controls">
          <a class="secondary-action" href="/api/v1/miniapp/products/import-template" download="algo-max-products-template.xlsx">
            <i data-lucide="download"></i><span>Скачать шаблон XLSX</span>
          </a>
          <p class="product-import-hint">
            Фото можно загрузить по прямой ссылке, из Яндекс Диска или Google Drive. В облаке должен быть открыт доступ по ссылке.
          </p>
          <label class="file-picker">
            <input id="productImportFile" type="file" accept=".xlsx,.csv,text/csv" />
            <span>${escapeHtml(state.productImportFileName || "Выбрать CSV или XLSX")}</span>
          </label>
          <button id="productImportButton" class="primary-action" type="button" ${importingDisabled}>
            ${state.productImporting ? "Импорт..." : "Импортировать"}
          </button>
        </div>
      </details>
      <div class="admin-card-list">
      ${
        products.length === 0
          ? '<div class="empty-state compact-empty"><i data-lucide="package-plus"></i><strong>Товаров пока нет</strong><span>Добавьте первый товар целиком: фото, название, цену и описание.</span></div>'
          : visibleProducts.length === 0
            ? '<div class="empty-state compact-empty"><strong>Товары не найдены</strong><button class="secondary-action" type="button" data-clear-admin-search>Сбросить фильтры</button></div>'
          : visibleProducts
              .map(
                (product) => `
            <article class="admin-entity-card">
              <div class="admin-product-thumb">
                <span>${escapeHtml(product.mark)}</span>
                ${
                  product.photoThumbnailUrl || product.photoUrl
                    ? `<img src="${escapeHtml(product.photoThumbnailUrl || product.photoUrl)}" alt="" width="480" height="480" loading="lazy" decoding="async" data-product-image />`
                    : ""
                }
              </div>
              <div class="admin-entity-main">
                <div class="admin-entity-title">
                  <strong>${escapeHtml(product.name)}</strong>
                  <span class="status-badge ${
                    (product.status || "active") === "active"
                      ? "ok"
                      : (product.status || "active") === "hidden"
                        ? "warn"
                        : "danger"
                  }">${escapeHtml(productStatusLabel(product.status))}</span>
                </div>
                <div class="admin-entity-meta">
                  <span>${escapeHtml(normalizeProductCategoryName(product.category))}</span>
                  <span>${
                    product.fulfillmentType === "digital_code"
                      ? `${product.stock} кодов доступно`
                      : product.fulfillmentType === "digital_manual"
                      ? "Электронный товар · код отправляет сотрудник"
                      : `${productWarehouses(product).reduce((total, warehouse) => total + warehouse.stock, 0)} шт.${
                          productWarehouses(product).some((warehouse) => warehouse.reserved > 0)
                            ? ` · ${productWarehouses(product).reduce((total, warehouse) => total + warehouse.reserved, 0)} в резерве`
                            : ""
                        } · ${
                          productWarehouses(product).length
                            ? productWarehouses(product).map((warehouse) => escapeHtml(warehouse.name)).join(", ")
                            : "склад не выбран"
                        }`
                  }</span>
                </div>
              </div>
              <div class="admin-entity-actions">
                <strong>${product.price} AC</strong>
                <button class="icon-button product-status-toggle" type="button" data-toggle-product-status="${escapeHtml(product.id)}" title="${(product.status || "active") === "active" ? "Товар доступен. Нажмите, чтобы скрыть" : "Товар скрыт. Нажмите, чтобы опубликовать"}" aria-label="${(product.status || "active") === "active" ? "Товар доступен. Скрыть товар" : "Товар скрыт. Опубликовать товар"}" ${savingDisabled}><i data-lucide="${(product.status || "active") === "active" ? "eye" : "eye-off"}"></i></button>
                <button class="secondary-action" type="button" data-edit-product="${escapeHtml(product.id)}" ${savingDisabled}>Редактировать</button>
                <button class="icon-button danger-action entity-delete-action ${state.deletingProductId === product.id ? "is-loading" : ""}" type="button" data-delete-product="${escapeHtml(product.id)}" title="Удалить товар" aria-label="Удалить товар ${escapeHtml(product.name)}" ${savingDisabled}><i data-lucide="${state.deletingProductId === product.id ? "loader-circle" : "trash-2"}"></i></button>
              </div>
            </article>
          `,
              )
              .join("")
      }
      </div>
    `;
    refreshIcons();
    return;
  }

  if (state.adminTab === "crm") {
    const preview = state.crmImportPreview;
    const busy = state.crmImporting ? "disabled" : "";
    qs("#adminPanel").innerHTML = `
      <div class="crm-import-controls">
        <label class="crm-import-status">
          <span>Статус учеников</span>
          <select id="crmStudentStatus" ${busy}>
            <option value="active" ${state.crmStudentStatus === "active" ? "selected" : ""}>Активные ученики</option>
            <option value="departed" ${state.crmStudentStatus === "departed" ? "selected" : ""}>Выбывшие ученики</option>
          </select>
        </label>
        <label class="file-picker crm-import-picker">
          <input id="crmImportFile" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" ${busy} />
          <span>Выбрать XLSX</span>
        </label>
        <a class="secondary-action crm-import-template" href="/miniapp/import-template.xlsx?v=20261219.1" download="algo-max-students-import-template.xlsx"><i data-lucide="file-down"></i>Скачать шаблон</a>
      </div>
      ${state.crmImportFileName ? `<div class="crm-file-info"><strong>${escapeHtml(state.crmImportFileName)}</strong>
        ${state.crmImporting ? `<span role="status">${preview ? "Импортируем…" : "Проверяем файл…"}</span>` : ""}</div>` : ""}
      ${state.crmImportError ? `<p class="crm-preview-error crm-file-error" role="alert">${escapeHtml(state.crmImportError)}</p>` : ""}
      ${preview ? `
            <div class="crm-import-result">
              ${preview.dry_run ? "" : `<strong role="status">Импорт завершён. Новых ${Number(preview.created_students || 0)}, обновлено ${Number(preview.updated_students || 0)}.</strong>`}
              ${crmPreviewMarkup(preview)}
              ${preview.dry_run && preview.can_import !== false
                ? `<div class="crm-import-actions"><button id="crmImportButton" class="primary-action" type="button" ${busy}>Импортировать</button></div>` : ""}
            </div>` : ""}
    `;
    return;
  }

  if (state.adminTab === "warehouses") {
    const editing = catalogWarehouses.find((item) => item.id === state.editingWarehouseId);
    const editorOpen = state.warehouseEditorOpen || Boolean(editing);
    const disabled = state.warehouseSaving || state.deletingWarehouseId ? "disabled" : "";
    const rows = allCatalogWarehouses()
      .map(
        (warehouse) => `
          <article class="admin-entity-card warehouse-entity-card">
            <div class="warehouse-name-mark">${escapeHtml(
              String(warehouse.name || "С").slice(0, 1).toUpperCase(),
            )}</div>
            <div class="admin-entity-main">
              <div class="admin-entity-title">
                <strong>${escapeHtml(warehouse.name)}</strong>
                ${warehouse.isOwner ? "" : '<span class="status-badge info">Подключен</span>'}
              </div>
              <div class="admin-entity-meta">
                <span>${escapeHtml(warehouse.address || "Адрес или примечание не указаны")}</span>
              </div>
            </div>
            <div class="admin-entity-actions">
              <button class="secondary-action" type="button" data-edit-warehouse="${escapeHtml(
                warehouse.id,
              )}" ${disabled}>Редактировать</button>
              <button
                class="icon-button danger-action entity-delete-action ${state.deletingWarehouseId === warehouse.id ? "is-loading" : ""}"
                type="button"
                data-delete-warehouse="${escapeHtml(warehouse.id)}"
                title="${warehouse.isOwner ? "Удалить склад" : "Отключить склад от города"}"
                aria-label="${warehouse.isOwner ? "Удалить склад" : "Отключить склад от города"} ${escapeHtml(warehouse.name)}"
                ${disabled}
              ><i data-lucide="${state.deletingWarehouseId === warehouse.id ? "loader-circle" : "trash-2"}"></i></button>
            </div>
          </article>
        `,
      )
      .join("");

    qs("#adminPanel").innerHTML = `
      <div class="admin-section-toolbar">
        <div>
          <h3>Склады</h3>
          <span>${allCatalogWarehouses().length} складов у выбранного партнера</span>
        </div>
        ${
          editorOpen
            ? ""
            : '<button id="warehouseCreateButton" class="primary-action" type="button">Добавить склад</button>'
        }
      </div>
      ${editorOpen ? `
      <div class="warehouse-form admin-editor">
        <label>
          <span>Название</span>
          <input id="warehouseName" value="${escapeHtml(editing?.name || "")}" placeholder="Например, Центральный склад" />
        </label>
        <label>
          <span>Адрес или примечание</span>
          <input id="warehouseAddress" value="${escapeHtml(editing?.address || "")}" placeholder="Например, ул. Большая Покровская, 10" />
        </label>
        <button id="warehouseSaveButton" class="primary-action" type="button" ${disabled}>
          ${state.warehouseSaving ? "Сохранение..." : editing ? "Сохранить" : "Создать"}
        </button>
        ${
          editing
            ? '<button id="warehouseCancelEditButton" class="secondary-action" type="button">Отмена</button>'
            : ""
        }
      </div>
      ` : ""}
      <div class="warehouse-preference">
        <div>
          <strong>Мой основной склад</strong>
          <span>Будет выбран заранее в новых зарезервированных заказах.</span>
        </div>
        <select id="defaultWarehouseSelect">
          <option value="">Выберите склад</option>
          ${allCatalogWarehouses()
            .map(
              (warehouse) => `<option value="${escapeHtml(warehouse.id)}" ${
                warehouse.id === state.defaultWarehouseId ? "selected" : ""
              }>${escapeHtml(warehouse.name)}</option>`,
            )
            .join("")}
        </select>
        <button
          id="saveWarehousePreferenceButton"
          class="secondary-action"
          type="button"
          ${state.warehousePreferenceSaving ? "disabled" : ""}
        >${state.warehousePreferenceSaving ? "Сохранение..." : "Сохранить"}</button>
      </div>
      <div class="admin-card-list">
        ${rows || '<div class="empty-state">Складов пока нет</div>'}
      </div>
    `;
    refreshIcons();
    return;
  }

  if (state.adminTab === "contacts") {
    const activeLinks = accessLinks.filter((link) => link.status === "active").length;
    const shopInvitationTemplateRows = state.shopInvitationTemplates
      .map(
        (template) => `
          <article class="shop-invitation-template-row">
            <div class="shop-invitation-template-city">
              <strong>${escapeHtml(template.cityName)}</strong>
              <span>${escapeHtml(template.tenantName)}</span>
            </div>
            <div class="shop-invitation-template-link">
              <input type="text" readonly value="${escapeHtml(template.inviteUrlTemplate)}" aria-label="Шаблон ссылки для города ${escapeHtml(template.cityName)}" />
              <button class="secondary-action" type="button" data-copy-shop-invitation="${escapeHtml(template.inviteUrlTemplate)}">
                <i data-lucide="copy"></i><span>Скопировать</span>
              </button>
            </div>
          </article>
        `,
      )
      .join("");
    const accessQuery = state.adminEntitySearch.trim().toLowerCase();
    const openChildren = new Set(qsa("[data-access-child][open]")
      .map((element) => element.dataset.accessChild));
    const children = new Map(students
      .filter((student) => apiContext.demoMode || student.staffVisible)
      .map((student) => [student.id, {
        studentName: student.name, group: student.group, lmsId: student.lmsId, links: [],
      }]));
    accessLinks.forEach((link) => {
      if (!children.has(link.studentId)) children.set(link.studentId, {
        studentName: link.studentName, group: link.group, links: [],
      });
      children.get(link.studentId).links.push(link);
    });
    const connected = (child, role) => child.links.some(
      (link) => link.role === role && link.status === "active",
    );
    const connectionFilters = [
      ["all", "Все"], ["parent", "Родитель не подключён"], ["student", "Ученик не подключён"],
    ];
    const rows = [...children.entries()]
      .filter(([, child]) => {
        const searchText = [child.studentName, child.group, child.lmsId,
          ...child.links.map((link) => `${link.maxUserId} ${link.displayName} ${link.username}`),
        ].join(" ").toLowerCase();
        const matchesQuery = !accessQuery || searchText.includes(accessQuery);
        const matchesConnection = state.accessConnectionFilter === "all"
          || !connected(child, state.accessConnectionFilter);
        return matchesQuery && matchesConnection;
      })
      .sort(([, left], [, right]) => left.studentName.localeCompare(right.studentName, "ru"))
      .map(([studentId, child]) => {
        const links = child.links;
        const badges = [["parent", "Родитель"], ["student", "Ученик"]].map(([role, label]) =>
          `<span class="access-child-status ${connected(child, role) ? "is-connected" : ""}"><i data-lucide="${connected(child, role) ? "circle-check" : "circle-dashed"}"></i>${label}: ${connected(child, role) ? "подключён" : "не подключён"}</span>`).join("");
        return `<details class="access-child" data-access-child="${escapeHtml(studentId)}" ${openChildren.has(studentId) ? "open" : ""}>
          <summary><span class="access-child-heading"><strong>${escapeHtml(child.studentName)}</strong><small>${escapeHtml(child.group || "Без группы")}</small></span><span class="access-child-statuses">${badges}</span><i data-lucide="chevron-down"></i></summary>
          <div class="access-child-links">${links.slice().sort((a, b) => a.role.localeCompare(b.role)).map((link) => `
            <div class="access-account-row">
              <span class="access-account-icon"><i data-lucide="${link.role === "parent" ? "user-round" : "graduation-cap"}"></i></span>
              <div class="access-account-copy"><strong>${escapeHtml(accessRoleLabel(link.role))}${link.displayName ? ` · ${escapeHtml(link.displayName)}` : ""}</strong><small>MAX ID ${escapeHtml(link.maxUserId)}${link.username ? ` · @${escapeHtml(link.username)}` : ""}</small><span class="status-badge ${link.status === "active" ? "ok" : "danger"}">${link.status === "active" ? "Подключён" : "Отключён"}</span></div>
              <button class="secondary-action access-detach-button" type="button" data-toggle-contact="${escapeHtml(link.id)}" ${state.accessLinkSaving ? "disabled" : ""}><i data-lucide="unlink"></i><span>${link.status === "active" ? "Отвязать аккаунт" : "Сбросить привязку"}</span></button>
            </div>`).join("") || '<div class="empty-state compact-empty">Подключений пока нет</div>'}</div>
        </details>`;
      }).join("");

    qs("#adminPanel").innerHTML = `
      <div class="admin-section-toolbar">
        <div>
          <h3>Связи доступа</h3>
          <span>${activeLinks} активных из ${accessLinks.length}</span>
        </div>
        <button class="secondary-action connection-export-button" type="button" data-open-connection-export><i data-lucide="download"></i><span>Экспорт в Excel</span></button>
      </div>
      ${shopInvitationTemplateRows ? `
        <section class="shop-invitation-templates" aria-labelledby="shopInvitationTemplatesTitle">
          <div class="shop-invitation-templates-heading">
            <span class="shop-invitation-templates-icon"><i data-lucide="link"></i></span>
            <div>
              <strong id="shopInvitationTemplatesTitle">Ссылки приглашения для родителей</strong>
              <span>Замените &lt;ID_родителя&gt; на ID родителя из CRM перед отправкой.</span>
            </div>
          </div>
          <div class="shop-invitation-template-list">${shopInvitationTemplateRows}</div>
        </section>
      ` : ""}
      <div class="admin-filter-toolbar access-connection-toolbar">
        <label class="search-field"><i data-lucide="search"></i><input id="adminEntitySearch" type="search" value="${escapeHtml(state.adminEntitySearch)}" placeholder="Ученик, группа или MAX ID" /><button class="search-clear" type="button" data-clear-admin-search ${state.adminEntitySearch ? "" : "hidden"}><i data-lucide="x"></i></button></label>
        <button type="button" class="secondary-action compact-list-filter-toggle" data-toggle-access-connection-filters
          aria-controls="accessConnectionStatusFilters" aria-expanded="${state.accessConnectionFiltersOpen}">Фильтры${state.accessConnectionFilter !== "all" ? " · 1" : ""}</button>
        <div id="accessConnectionStatusFilters" class="access-connection-filters ${state.accessConnectionFiltersOpen ? "is-open" : ""}" role="group" aria-label="Подключение к приложению">
          ${connectionFilters.map(([value, label]) => `<button type="button" data-access-connection-filter="${value}" aria-pressed="${state.accessConnectionFilter === value}">${label}</button>`).join("")}
        </div>
      </div>
      <div class="admin-card-list">
        ${rows || '<div class="empty-state compact-empty"><strong>Связи не найдены</strong><button class="secondary-action" type="button" data-clear-admin-search>Сбросить фильтры</button></div>'}
      </div>
    `;
    refreshIcons();
    return;
  }

  const disabled = state.staffSaving ? "disabled" : "";
  const staffGroups = groupedStaffAssignments()
    .map((group) => ({
      ...group,
      assignments: group.assignments.filter((assignment) => assignment.status === "active"),
    }))
    .filter((group) => group.assignments.length > 0);
  const activeStaff = staffGroups.length;
  const activeRoleCount = staffAssignments.filter((item) => item.status === "active").length;
  const staffQuery = state.adminEntitySearch.trim().toLowerCase();
  const visibleStaffGroups = staffGroups.filter((group) => {
    const matchesRole = state.staffRoleFilter === "all" || group.assignments.some(
      (assignment) => assignment.role === state.staffRoleFilter,
    );
    const searchable = [
      group.displayName,
      group.username,
      group.maxUserId,
      ...group.assignments.map((assignment) => staffRoleLabel(assignment.role)),
    ].join(" ").toLowerCase();
    const matchesQuery = !staffQuery || searchable.includes(staffQuery);
    return matchesRole && matchesQuery;
  });
  const actorRole = primaryStaffRole();
  const canManageStaffNotifications = canManageStudentRecords();
  const invitableRoles = {
    superadmin: ["partner_director", "admin", "curator", "teacher"],
    partner_director: ["admin", "curator", "teacher"],
    admin: ["admin", "curator", "teacher"],
  }[actorRole] || [];
  const protectedStaffAccountIds = new Set(
    staffAssignments
      .filter(
        (item) =>
          item.status === "active" && ["superadmin", "partner_director"].includes(item.role),
      )
      .map((item) => item.accountId),
  );
  const canToggleStaffAssignment = (assignment) => {
    if (assignment.role === "superadmin") return false;
    if (actorRole === "superadmin") return true;
    if (["partner_director", "admin"].includes(actorRole)) {
      return (
        !protectedStaffAccountIds.has(assignment.accountId) &&
        ["admin", "curator", "teacher"].includes(assignment.role)
      );
    }
    return false;
  };
  const rows =
    visibleStaffGroups.length === 0
      ? `<div class="empty-state">${
          activeRoleCount === 0
            ? "Сотрудников пока нет"
            : "Активные сотрудники не найдены"
        }</div>`
      : visibleStaffGroups
          .map(
            (group) => {
              const activeAssignments = group.assignments;
              const primaryAssignment = activeAssignments[0];
              const roleLabels = activeAssignments.map((assignment) =>
                staffRoleLabel(assignment.role),
              );
              const toggleableAssignments = group.assignments.filter(
                canToggleStaffAssignment,
              );
              const additionalRoles = additionalStaffRolesForAccount(group.accountId);
              const roleEditorOpen = state.staffRoleEditorAccountId === group.accountId;
              const profileEditorOpen = state.staffProfileEditorAccountId === group.accountId;
              const canEditProfile = canManageStaffProfileForGroup(group);
              const canManageNotifications = canManageStaffNotifications && activeAssignments.some(
                (assignment) => ["admin", "curator"].includes(assignment.role),
              );
              const menuAvailable =
                canEditProfile || additionalRoles.length > 0 || toggleableAssignments.length > 0;
              return `
              <article class="admin-entity-card staff-entity-card ${roleEditorOpen || profileEditorOpen ? "is-editing" : ""}">
                <div class="staff-role-mark">${escapeHtml(
                  staffRoleLabel(primaryAssignment.role).slice(0, 1),
                )}</div>
                <div class="admin-entity-main">
                  <div class="admin-entity-title">
                    <strong>${escapeHtml(
                      group.displayName || group.username || "Без имени",
                    )}</strong>
                    <span class="status-badge ok">Активен</span>
                  </div>
                  <div class="admin-entity-meta">
                    <span class="staff-role-list">${escapeHtml(roleLabels.join(", "))}</span>
                    <span>MAX ID ${escapeHtml(group.maxUserId)}</span>
                    ${group.username ? `<span>@${escapeHtml(group.username)}</span>` : ""}
                  </div>
                </div>
                <div class="admin-entity-actions">
                  ${
                    canManageNotifications
                      ? `<button
                          class="secondary-action staff-notification-button"
                          type="button"
                          data-staff-notifications="${escapeHtml(group.accountId)}"
                        ><i data-lucide="bell-ring"></i><span>Уведомления</span></button>`
                      : ""
                  }
                  ${
                    menuAvailable
                      ? `<details class="admin-row-menu">
                          <summary class="icon-button" title="Действия" aria-label="Действия с сотрудником"><i data-lucide="ellipsis-vertical"></i></summary>
                          <div class="admin-row-menu-popover">
                            ${canEditProfile ? `
                              <button type="button" data-edit-staff-profile="${escapeHtml(group.accountId)}">
                                Изменить ФИО
                              </button>
                            ` : ""}
                            ${additionalRoles.length ? `
                              <button type="button" data-add-staff-role="${escapeHtml(group.accountId)}">
                                Добавить роль
                              </button>
                            ` : ""}
                            ${toggleableAssignments.map((assignment) => `
                              <button
                                class="danger-action"
                                type="button"
                                data-toggle-staff="${escapeHtml(group.maxUserId)}"
                                data-staff-role="${escapeHtml(assignment.role)}"
                              >Отозвать: ${escapeHtml(staffRoleLabel(assignment.role))}</button>
                            `).join("")}
                          </div>
                        </details>`
                      : ""
                  }
                </div>
                ${roleEditorOpen && additionalRoles.length ? `
                  <div class="staff-card-role-editor">
                    <div>
                      <strong>Добавить роль</strong>
                      <span>${escapeHtml(group.displayName || group.username || `MAX ID ${group.maxUserId}`)}</span>
                    </div>
                    <select data-staff-additional-role-select aria-label="Новая роль сотрудника" ${disabled}>
                      ${additionalRoles.map((role) => `<option value="${escapeHtml(role)}" ${state.staffRoleEditorRole === role ? "selected" : ""}>${escapeHtml(staffRoleLabel(role))}</option>`).join("")}
                    </select>
                    <button class="primary-action" type="button" data-save-additional-staff-role="${escapeHtml(group.accountId)}" ${disabled}>
                      ${state.staffSaving ? "Сохранение..." : "Добавить"}
                    </button>
                    <button class="secondary-action" type="button" data-cancel-additional-staff-role>Отмена</button>
                  </div>
                ` : ""}
                ${profileEditorOpen && canEditProfile ? `
                  <div class="staff-card-profile-editor">
                    <div class="staff-card-editor-heading">
                      <strong>Изменить ФИО</strong>
                      <span>Имя обновится во всех ролях сотрудника.</span>
                    </div>
                    <label>
                      <span>Фамилия</span>
                      <input
                        data-managed-staff-last-name
                        type="text"
                        minlength="2"
                        maxlength="80"
                        value="${escapeHtml(state.staffProfileEditorLastName)}"
                        placeholder="Фамилия"
                        ${disabled}
                      />
                    </label>
                    <label>
                      <span>Имя</span>
                      <input
                        data-managed-staff-first-name
                        type="text"
                        minlength="2"
                        maxlength="80"
                        value="${escapeHtml(state.staffProfileEditorFirstName)}"
                        placeholder="Имя"
                        ${disabled}
                      />
                    </label>
                    <button class="primary-action" type="button" data-save-staff-profile="${escapeHtml(group.accountId)}" ${disabled}>
                      ${state.staffSaving ? "Сохранение..." : "Сохранить"}
                    </button>
                    <button class="secondary-action" type="button" data-cancel-staff-profile>Отмена</button>
                  </div>
                ` : ""}
              </article>
            `;
            },
          )
          .join("");

  const directRoleOptions = directlyAssignableStaffRoles()
    .map((role) => `<option value="${escapeHtml(role)}">${escapeHtml(staffRoleLabel(role))}</option>`)
    .join("");
  const invitationRoleOptions = invitableRoles
    .map(
      (role) => `<option value="${escapeHtml(role)}" ${
        state.staffInvitationRole === role ? "selected" : ""
      }>${escapeHtml(staffRoleLabel(role))}</option>`,
    )
    .join("");

  qs("#adminPanel").innerHTML = `
    <div class="admin-section-toolbar">
      <div>
        <h3>Сотрудники</h3>
        <span>${activeStaff} активных сотрудников · ${activeRoleCount} активных ролей</span>
      </div>
      ${
        state.staffEditorOpen || state.staffInvitationOpen
          ? ""
          : `<div class="admin-section-actions">
              <button id="staffInviteButton" class="primary-action" type="button">
                <i data-lucide="user-plus"></i><span>Пригласить сотрудника</span>
              </button>
              <button id="staffCreateButton" class="secondary-action" type="button">
                Выдать по MAX ID
              </button>
            </div>`
      }
    </div>
    ${state.staffInvitationOpen ? `
      <section class="staff-invitation-panel admin-editor">
        <div class="staff-invitation-heading">
          <span class="staff-invitation-icon"><i data-lucide="link"></i></span>
          <div>
            <strong>Ссылка для нового сотрудника</strong>
            <span>Выберите роль. Ссылка действует 7 дней и сработает один раз.</span>
          </div>
        </div>
        <div class="staff-invitation-controls">
          <label>
            <span>Роль сотрудника</span>
            <select id="staffInvitationRoleSelect">${invitationRoleOptions}</select>
          </label>
          <button id="staffInvitationCreateButton" class="primary-action" type="button" ${
            state.staffInvitationSaving ? "disabled" : ""
          }>
            <i data-lucide="link-2"></i><span>${
              state.staffInvitationSaving
                ? "Создание..."
                : state.staffInvitationLink
                  ? "Создать новую ссылку"
                  : "Создать ссылку"
            }</span>
          </button>
          <button id="staffInvitationCancelButton" class="secondary-action" type="button">Закрыть</button>
        </div>
        ${state.staffInvitationLink ? `
          <div class="staff-invitation-result" aria-live="polite">
            <div>
              <strong>${escapeHtml(staffRoleLabel(state.staffInvitationRole))}</strong>
              <span>Действует до ${escapeHtml(formatRegistryDate(state.staffInvitationExpiresAt))}</span>
            </div>
            <div class="staff-invitation-link-row">
              <input type="text" readonly value="${escapeHtml(state.staffInvitationLink)}" aria-label="Ссылка приглашения" />
              <button id="staffInvitationCopyButton" class="secondary-action" type="button">
                <i data-lucide="copy"></i><span>Скопировать</span>
              </button>
            </div>
            <small>Отправьте ссылку сотруднику лично. После первого перехода она станет недействительной.</small>
          </div>
        ` : ""}
      </section>
    ` : ""}
    <div class="admin-filter-toolbar">
      <label class="search-field"><i data-lucide="search"></i><input id="adminEntitySearch" type="search" value="${escapeHtml(state.adminEntitySearch)}" placeholder="Имя, MAX ID или роль" /><button class="search-clear" type="button" data-clear-admin-search ${state.adminEntitySearch ? "" : "hidden"}><i data-lucide="x"></i></button></label>
      <select id="staffRoleFilter" aria-label="Роль сотрудника">
        <option value="all">Все роли</option>
        ${["teacher", "curator", "admin", "partner_director", "superadmin"].map((role) => `<option value="${role}" ${state.staffRoleFilter === role ? "selected" : ""}>${escapeHtml(staffRoleLabel(role))}</option>`).join("")}
      </select>
    </div>
    ${state.staffEditorOpen ? `
    <div class="staff-form admin-editor">
      <label>
        <span>MAX user_id</span>
        <input id="staffMaxUserId" inputmode="numeric" placeholder="53364725" />
      </label>
      <label>
        <span>Имя</span>
        <input id="staffDisplayName" placeholder="ФИО или ник" />
      </label>
      <label>
        <span>Роль</span>
        <select id="staffRoleSelect">
          ${directRoleOptions}
        </select>
      </label>
      <button id="staffSaveButton" class="primary-action" type="button" ${disabled}>
        ${state.staffSaving ? "Сохранение..." : "Выдать роль"}
      </button>
      <button id="staffCancelButton" class="secondary-action" type="button">Отмена</button>
    </div>
    ` : ""}
    <div class="admin-card-list">
      ${rows}
    </div>
  `;
  refreshIcons();
}
