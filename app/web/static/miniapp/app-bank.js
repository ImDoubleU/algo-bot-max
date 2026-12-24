const BANK_DEPOSIT_STATUS = Object.freeze({
  active: "Действует",
  matured: "Завершен",
  early_closed: "Закрыт досрочно",
  student_inactive_closed: "Закрыт после завершения обучения",
});

const BANK_OPERATION_ICON = Object.freeze({
  opened: "landmark",
  topped_up: "circle-plus",
  interest_capitalized: "badge-percent",
  rate_changed: "percent",
  matured: "circle-check",
  early_closed: "lock-open",
  student_inactive_closed: "user-minus",
});

function bankRateLabel(rateBps) {
  return `${(Number(rateBps || 0) / 100).toLocaleString("ru-RU", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}%`;
}

function bankDateLabel(value) {
  if (!value) return "Не указана";
  const date = new Date(`${value}T12:00:00`);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

function bankDateInputValue(offsetDays) {
  const date = new Date();
  date.setHours(12, 0, 0, 0);
  date.setDate(date.getDate() + offsetDays);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function normalizeBankProjection(item) {
  return {
    openedOn: item.opened_on || "",
    maturityOn: item.maturity_on || "",
    amount: Number(item.amount || 0),
    annualRateBps: Number(item.annual_rate_bps || 0),
    accrualDays: Number(item.accrual_days || 0),
    projectedInterest: Number(item.projected_interest || 0),
    projectedBalance: Number(item.projected_balance || 0),
  };
}

// Match the bank's daily rounding to 12 decimals and monthly credit in whole AC.
// The server still calculates the final preview before a real deposit is opened.
function estimateBankDeposit({ amount, annualRateBps, openedOn, maturityOn }) {
  const opened = new Date(`${openedOn}T12:00:00Z`);
  const maturity = new Date(`${maturityOn}T12:00:00Z`);
  let cursor = new Date(opened);
  cursor.setUTCDate(cursor.getUTCDate() + 1);
  let capitalizedInterest = 0;
  const scale = 1_000_000_000_000n;
  const denominator = 10_000n * 365n;
  let pendingInterest = 0n;
  let accrualDays = 0;
  const roundedInterest = () => Math.max(0, Number((pendingInterest + scale / 2n) / scale));
  while (cursor < maturity) {
    const balance = amount + capitalizedInterest;
    pendingInterest += (BigInt(balance * annualRateBps) * scale + denominator / 2n) / denominator;
    const nextDay = new Date(cursor);
    nextDay.setUTCDate(nextDay.getUTCDate() + 1);
    if (nextDay.getUTCMonth() !== cursor.getUTCMonth()) {
      const postedInterest = roundedInterest();
      capitalizedInterest += postedInterest;
      pendingInterest -= BigInt(postedInterest) * scale;
    }
    accrualDays += 1;
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  const projectedInterest = capitalizedInterest + roundedInterest();
  return normalizeBankProjection({
    opened_on: openedOn,
    maturity_on: maturityOn,
    amount,
    annual_rate_bps: annualRateBps,
    accrual_days: accrualDays,
    projected_interest: projectedInterest,
    projected_balance: amount + projectedInterest,
  });
}

function normalizeBankDeposit(item) {
  if (!item) return null;
  return {
    id: String(item.id || ""),
    status: item.status || "active",
    openedOn: item.opened_on || "",
    maturityOn: item.maturity_on || "",
    closedAt: item.closed_at || "",
    closeReason: item.close_reason || "",
    principalAmount: Number(item.principal_amount || 0),
    capitalizedInterest: Number(item.capitalized_interest || 0),
    pendingInterest: String(item.pending_interest || "0"),
    pendingInterestRounded: Number(item.pending_interest_rounded || 0),
    bankBalance: Number(item.bank_balance || 0),
    returnedAmount: Number(item.returned_amount || 0),
    forfeitedInterest: Number(item.forfeited_interest || 0),
    daysRemaining: Number(item.days_remaining || 0),
  };
}

function normalizeBankHistoryEntry(item) {
  return {
    id: String(item.id || ""),
    operationType: item.operation_type || "",
    title: item.title || "Операция по вкладу",
    amount: Number(item.amount || 0),
    direction: item.direction || "neutral",
    principalAfter: Number(item.principal_after || 0),
    interestAfter: Number(item.interest_after || 0),
    bankBalanceAfter: Number(item.bank_balance_after || 0),
    walletAfter: item.wallet_after === null || item.wallet_after === undefined
      ? null
      : Number(item.wallet_after),
    annualRateBps: item.annual_rate_bps === null || item.annual_rate_bps === undefined
      ? null
      : Number(item.annual_rate_bps),
    effectiveOn: item.effective_on || "",
    comment: item.comment || "",
    createdAt: item.created_at || "",
  };
}

function normalizeBankSummary(item) {
  return {
    tenantSlug: item.tenant_slug || "",
    studentId: String(item.student_id || ""),
    studentName: item.student_name || "Ученик",
    studentStatus: item.student_status || "active",
    personalBalance: Number(item.personal_balance || 0),
    bankBalance: Number(item.bank_balance || 0),
    totalBalance: Number(item.total_balance || 0),
    annualRateBps: Number(item.annual_rate_bps || 0),
    canOpen: Boolean(item.can_open),
    canTopUp: Boolean(item.can_top_up),
    canCloseEarly: Boolean(item.can_close_early),
    deposit: normalizeBankDeposit(item.deposit),
    history: Array.isArray(item.history)
      ? item.history.map(normalizeBankHistoryEntry)
      : [],
  };
}

function normalizeBankSettings(item) {
  return {
    tenantSlug: item.tenant_slug || "",
    annualRateBps: Number(item.annual_rate_bps || 0),
    effectiveOn: item.effective_on || "",
    updatedAt: item.updated_at || "",
  };
}

function normalizeBankReport(item) {
  return {
    tenantSlug: item.tenant_slug || "",
    annualRateBps: Number(item.annual_rate_bps || 0),
    activeDeposits: Number(item.active_deposits || 0),
    totalPrincipal: Number(item.total_principal || 0),
    totalCapitalizedInterest: Number(item.total_capitalized_interest || 0),
    totalBankBalance: Number(item.total_bank_balance || 0),
    entries: Array.isArray(item.entries)
      ? item.entries.map((entry) => ({
          studentId: String(entry.student_id || ""),
          studentName: entry.student_name || "Ученик",
          groupName: entry.group_name || "",
          teacherName: entry.teacher_name || "",
          personalBalance: Number(entry.personal_balance || 0),
          principalAmount: Number(entry.principal_amount || 0),
          capitalizedInterest: Number(entry.capitalized_interest || 0),
          pendingInterest: String(entry.pending_interest || "0"),
          bankBalance: Number(entry.bank_balance || 0),
          totalBalance: Number(entry.total_balance || 0),
          annualRateBps: Number(entry.annual_rate_bps || 0),
          openedOn: entry.opened_on || "",
          maturityOn: entry.maturity_on || "",
          status: entry.status || "active",
        }))
      : [],
  };
}

function demoBankSummary(studentId) {
  const student = students.find((item) => item.id === studentId) || students[0];
  const hasDeposit = student?.id === "demo-alisa" && queryParam("demo_deposit") !== "new";
  const today = new Date();
  const opened = new Date(today);
  opened.setDate(opened.getDate() - 24);
  const maturity = new Date(today);
  maturity.setDate(maturity.getDate() + 90);
  const dateValue = (date) => {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  };
  const deposit = hasDeposit
    ? {
        id: `demo-bank-${student.id}`,
        status: "active",
        opened_on: dateValue(opened),
        maturity_on: dateValue(maturity),
        principal_amount: 600,
        capitalized_interest: 18,
        pending_interest: "3.428493150685",
        pending_interest_rounded: 3,
        bank_balance: 618,
        returned_amount: 0,
        forfeited_interest: 0,
        days_remaining: 90,
      }
    : null;
  const history = hasDeposit
    ? [
        {
          id: `demo-bank-interest-${student.id}`,
          operation_type: "interest_capitalized",
          title: "Начисление процентов",
          amount: 18,
          direction: "credit",
          principal_after: 600,
          interest_after: 18,
          bank_balance_after: 618,
          wallet_after: null,
          annual_rate_bps: 3650,
          effective_on: dateValue(opened),
          comment: "Проценты за прошлый месяц",
          created_at: new Date(today.getTime() - 7 * 86400000).toISOString(),
        },
        {
          id: `demo-bank-open-${student.id}`,
          operation_type: "opened",
          title: "Открытие вклада",
          amount: 600,
          direction: "debit",
          principal_after: 600,
          interest_after: 0,
          bank_balance_after: 600,
          wallet_after: Number(student?.balance || 0),
          annual_rate_bps: 3650,
          effective_on: dateValue(opened),
          comment: `Срок до ${bankDateLabel(dateValue(maturity))}`,
          created_at: opened.toISOString(),
        },
      ]
    : [];
  return normalizeBankSummary({
    tenant_slug: apiContext.tenantSlug || "demo",
    student_id: student?.id || studentId,
    student_name: student?.name || "Ученик",
    student_status: student?.status || "active",
    personal_balance: Number(student?.balance || 0),
    bank_balance: deposit?.bank_balance || 0,
    total_balance: Number(student?.balance || 0) + (deposit?.bank_balance || 0),
    annual_rate_bps: 3650,
    can_open: state.role === "student" && !deposit,
    can_top_up: state.role === "student" && Boolean(deposit),
    can_close_early: state.role === "student" && Boolean(deposit),
    deposit,
    history,
  });
}

function demoBankManagement() {
  const summaries = students.slice(0, 3).map((student, index) => {
    const summary = demoBankSummary(index === 0 ? "demo-alisa" : student.id);
    const principal = index === 0 ? 600 : 300 + index * 100;
    const interest = index === 0 ? 18 : 7 + index;
    return {
      student_id: student.id,
      student_name: student.name,
      group_name: student.group,
      teacher_name: student.teacher,
      personal_balance: student.balance,
      principal_amount: principal,
      capitalized_interest: interest,
      pending_interest: summary.deposit?.pendingInterest || "1.274",
      bank_balance: principal + interest,
      total_balance: student.balance + principal + interest,
      annual_rate_bps: 3650,
      opened_on: summary.deposit?.openedOn || bankDateInputValue(-14 - index),
      maturity_on: summary.deposit?.maturityOn || bankDateInputValue(60 + index * 30),
      status: "active",
    };
  });
  return {
    settings: normalizeBankSettings({
      tenant_slug: apiContext.tenantSlug || "demo",
      annual_rate_bps: 3650,
      effective_on: bankDateInputValue(0),
      updated_at: new Date().toISOString(),
    }),
    report: normalizeBankReport({
      tenant_slug: apiContext.tenantSlug || "demo",
      annual_rate_bps: 3650,
      active_deposits: summaries.length,
      total_principal: summaries.reduce((sum, item) => sum + item.principal_amount, 0),
      total_capitalized_interest: summaries.reduce(
        (sum, item) => sum + item.capitalized_interest,
        0,
      ),
      total_bank_balance: summaries.reduce((sum, item) => sum + item.bank_balance, 0),
      entries: summaries,
    }),
  };
}

function resetBankData() {
  state.bankSummary = null;
  state.bankLoadedStudentId = "";
  state.bankLoading = false;
  state.bankRequest = null;
  state.bankError = "";
  state.bankSettings = null;
  state.bankReport = null;
  state.bankManagementLoading = false;
  state.bankManagementError = "";
  state.studentBankById = new Map();
  state.studentBankLoading = new Set();
  state.studentBankErrors = new Map();
  state.bankRequestKeys = new Map();
}

async function fetchBankSummary(studentId) {
  const response = await apiFetch(
    apiUrl("/api/v1/miniapp/bank", {
      max_user_id: apiContext.maxUserId,
      tenant_slug: apiContext.tenantSlug,
      student_id: studentId,
      history_limit: 100,
    }),
  );
  if (!response.ok) throw new Error(await parseApiError(response));
  return normalizeBankSummary(await response.json());
}

async function fetchBankSettings() {
  if (apiContext.demoMode) return demoBankManagement().settings;
  const response = await apiFetch(apiUrl("/api/v1/miniapp/bank/settings", {
    max_user_id: apiContext.maxUserId,
    tenant_slug: apiContext.tenantSlug,
  }));
  if (!response.ok) throw new Error(await parseApiError(response));
  return normalizeBankSettings(await response.json());
}

async function loadBankData(force = false) {
  if (!roleViews(state.role).includes("bank") || !state.hasAccess) return;
  if (state.role === "admin") {
    if (state.bankManagementLoading || (state.bankSettings && state.bankReport && !force)) return;
    const tenantSlug = apiContext.tenantSlug;
    state.bankManagementLoading = true;
    state.bankManagementError = "";
    renderBankView();
    try {
      if (apiContext.demoMode) {
        const demo = demoBankManagement();
        state.bankSettings = demo.settings;
        state.bankReport = demo.report;
      } else {
        const params = {
          max_user_id: apiContext.maxUserId,
          tenant_slug: apiContext.tenantSlug,
        };
        const [settings, reportResponse] = await Promise.all([
          fetchBankSettings(),
          apiFetch(apiUrl("/api/v1/miniapp/bank/report", params)),
        ]);
        if (!reportResponse.ok) throw new Error(await parseApiError(reportResponse));
        const report = normalizeBankReport(await reportResponse.json());
        if (tenantSlug !== apiContext.tenantSlug) return;
        state.bankSettings = settings;
        state.bankReport = report;
        renderCityBankSettings();
      }
    } catch (error) {
      if (tenantSlug === apiContext.tenantSlug) {
        state.bankManagementError = error.message || "Не удалось загрузить данные банка";
      }
      if (force) throw error;
    } finally {
      if (tenantSlug === apiContext.tenantSlug) {
        state.bankManagementLoading = false;
        renderBankView();
      }
    }
    return;
  }

  const studentId = String(state.activeStudentId || "");
  const tenantSlug = apiContext.tenantSlug;
  if (!studentId) {
    state.bankError = "Нет доступного профиля ученика";
    renderBankView();
    return;
  }
  if (
    (state.bankRequest?.studentId === studentId && state.bankRequest.tenantSlug === tenantSlug) ||
    (!force && state.bankSummary && state.bankLoadedStudentId === studentId)
  ) return;
  const request = { studentId, tenantSlug };
  state.bankRequest = request;
  state.bankLoading = true;
  state.bankError = "";
  if (state.bankLoadedStudentId !== studentId) state.bankSummary = null;
  state.bankLoadedStudentId = studentId;
  renderBankView();
  const isCurrent = () => state.bankRequest === request && state.activeStudentId === studentId &&
    apiContext.tenantSlug === tenantSlug;
  try {
    const summary = apiContext.demoMode
      ? state.bankSummary && state.bankSummary.studentId === studentId
        ? state.bankSummary
        : demoBankSummary(studentId)
      : await fetchBankSummary(studentId);
    if (!isCurrent()) return;
    state.bankSummary = summary;
    syncBankPersonalBalance(summary);
  } catch (error) {
    if (!isCurrent()) return;
    state.bankError = error.message || "Не удалось загрузить вклад";
    if (force) throw error;
  } finally {
    if (state.bankRequest === request) {
      state.bankRequest = null;
      state.bankLoading = false;
      renderBankView();
    }
  }
}

async function loadStudentBank(studentId, force = false) {
  const normalizedId = String(studentId || "");
  if (!normalizedId || !["teacher", "admin"].includes(state.role)) return;
  if (
    state.studentBankLoading.has(normalizedId) ||
    (state.studentBankById.has(normalizedId) && !force)
  ) return;
  state.studentBankLoading.add(normalizedId);
  state.studentBankErrors.delete(normalizedId);
  renderStudentBankPanel(normalizedId);
  try {
    let summary;
    if (apiContext.demoMode) {
      summary = demoBankSummary(normalizedId);
      summary.canOpen = false;
      summary.canTopUp = false;
      summary.canCloseEarly = false;
    } else {
      const response = await apiFetch(
        apiUrl(`/api/v1/miniapp/students/${encodeURIComponent(normalizedId)}/bank`, {
          max_user_id: apiContext.maxUserId,
          tenant_slug: apiContext.tenantSlug,
          history_limit: 100,
        }),
      );
      if (!response.ok) throw new Error(await parseApiError(response));
      summary = normalizeBankSummary(await response.json());
    }
    state.studentBankById.set(normalizedId, summary);
  } catch (error) {
    state.studentBankErrors.set(
      normalizedId,
      error.message || "Не удалось загрузить банковские данные",
    );
  } finally {
    state.studentBankLoading.delete(normalizedId);
    renderStudentBankPanel(normalizedId);
  }
}

function syncBankPersonalBalance(summary) {
  if (!summary) return;
  const student = students.find((item) => item.id === summary.studentId);
  if (student) student.balance = summary.personalBalance;
  if (state.activeStudentId === summary.studentId) state.balance = summary.personalBalance;
  renderStatus();
  renderProducts();
  renderCart();
}

const BANK_MAX_AMOUNT = 10_000_000;
const bankMoney = amount => `${amount.toLocaleString("ru-RU")} AC`;

function bankFriendlyDate(value) {
  return new Date(`${value}T12:00:00`).toLocaleDateString("ru-RU", {
    day: "numeric", month: "long", year: "numeric",
  }).replace(" г.", "");
}

function bankDurationLabel(days) {
  const unit = { one: "день", few: "дня", many: "дней" }[new Intl.PluralRules("ru").select(days)];
  return `${days} ${unit}`;
}

function bankCustomerHero(summary, active) {
  const deposit = summary.deposit;
  const parent = state.role === "parent";
  const rate = (summary.annualRateBps / 100).toLocaleString("ru-RU");
  const label = parent && sortedStudents().length < 2 ? escapeHtml(summary.studentName) : active ? "На вкладе" : "Банк астрокоинов";
  const title = active ? bankMoney(summary.bankBalance)
    : parent || !summary.canOpen ? "Вклада пока нет" : "Копишь на приз?";
  const pitch = summary.annualRateBps
    ? "Отложи часть астрокоинов. В выбранный день они вернутся на баланс вместе с процентами."
    : "Сейчас проценты не начисляются. Можно просто отложить астрокоины на потом.";
  const duration = active ? Math.max(1, (Date.parse(deposit.maturityOn) - Date.parse(deposit.openedOn)) / 86400000) : 1;
  const progress = active ? Math.min(100, Math.max(0, Math.round(100 * (1 - deposit.daysRemaining / duration)))) : 0;
  return `
    <section class="savings-hero ${active ? "has-deposit" : ""}">
      <img class="savings-coins" alt="" src="/miniapp/static/assets/bank-coins.svg" width="236" height="186">
      <div class="savings-headline ${active && summary.bankBalance >= 10000 ? "long-amount" : ""}">
        <span><i data-lucide="landmark"></i>${label}</span>
        <h2>${title}</h2>
        <span class="savings-rate">${rate}% годовых</span>
      </div>
      ${active ? `
        <div class="savings-progress">
          <div><span>Внесено <b>${bankMoney(deposit.principalAmount)}</b></span>
            <span>Проценты <b>+${bankMoney(deposit.capitalizedInterest)}</b></span></div>
          <progress value="${progress}" max="100" aria-label="Срок вклада"></progress>
          <div><time datetime="${escapeHtml(deposit.openedOn)}">${escapeHtml(bankDateLabel(deposit.openedOn))}</time>
            <b>${deposit.daysRemaining > 0 ? `Ещё ${bankDurationLabel(deposit.daysRemaining)}` : "Сегодня"}</b>
            <time datetime="${escapeHtml(deposit.maturityOn)}">${escapeHtml(bankDateLabel(deposit.maturityOn))}</time></div>
        </div>` : summary.canOpen ? `<p data-bank-pitch>${pitch}</p>` : ""}
    </section>`;
}

function bankCustomerInfo(summary, active) {
  const deposit = summary.deposit;
  const parent = state.role === "parent";
  const amount = deposit?.pendingInterestRounded || 0;
  const due = active && deposit.daysRemaining <= 0;
  const returnDate = active ? bankFriendlyDate(deposit.maturityOn) : "";
  const previous = !active && deposit ? `
    <div class="savings-return">
      <i data-lucide="check-circle-2"></i>
      <span>${escapeHtml(BANK_DEPOSIT_STATUS[deposit.status] || "Вклад закрыт")} · На баланс вернулось ${bankMoney(deposit.returnedAmount)}</span>
    </div>` : "";
  const readOnly = parent ? "Родители могут следить за вкладом. Открыть, пополнить или закрыть его можно из кабинета ученика."
    : summary.studentStatus !== "active" ? "После завершения обучения открыть вклад нельзя."
    : "Операции со вкладом сейчас недоступны.";
  const pending = active && !due && amount > 0
    ? `<p>Ещё около <b>${bankMoney(amount)}</b> ожидают начисления. Эта сумма пока не входит во вклад.</p>` : "";
  const expandRules = !active && summary.canOpen && window.matchMedia("(min-width: 1050px)").matches;
  return `
    <div class="savings-explainer">
      ${previous}
      ${active ? `
        <div class="savings-return">
          <i data-lucide="calendar-check"></i>
          <span><strong>${due ? "Срок вклада закончился" : `Возврат ${returnDate}`}</strong>
          Сумма вклада и проценты автоматически вернутся на баланс.</span>
        </div>
        <div class="savings-total"><span>Всего с учётом вклада</span><strong>${bankMoney(summary.totalBalance)}</strong></div>` : ""}
      ${!due && !(active ? summary.canTopUp || summary.canCloseEarly : summary.canOpen) ? `<p>${readOnly}</p>` : ""}
      ${!due && summary.studentStatus === "active" ? `
        <details class="savings-faq" ${expandRules ? "open" : ""}>
          <summary><i data-lucide="circle-help"></i>Как работает вклад?<i data-lucide="chevron-down"></i></summary>
          <div>
            <p><b>Один вклад на ученика.</b> Его можно пополнять. Пока астрокоины в банке, их нельзя потратить в магазине.</p>
            ${summary.annualRateBps > 0
              ? "<p><b>Банк добавит проценты.</b> Они копятся со следующего дня после взноса. В конце месяца они прибавляются ко вкладу и тоже приносят проценты.</p>"
              : "<p><b>Ставка сейчас 0%.</b> Новые проценты не начисляются.</p>"}
            ${pending}
            <p>Школа может изменить ставку. Уже начисленные проценты при этом сохранятся.</p>
            <p><b>В день возврата</b> астрокоины сами вернутся на баланс. За этот день проценты не начисляются.</p>
            <p>Забрать часть вклада нельзя. Если закрыть его раньше срока, вернутся только взносы, а проценты сгорят.</p>
          </div>
        </details>` : ""}
      ${active && !due && summary.canCloseEarly ? `
        <button type="button" class="savings-close" data-bank-early-close>
          <i data-lucide="lock-open"></i>Закрыть досрочно
        </button>` : ""}
    </div>`;
}

function bankCustomerForm(summary, active) {
  if (active ? !summary.canTopUp || summary.deposit.daysRemaining <= 0 : !summary.canOpen) return "";
  const max = Math.min(BANK_MAX_AMOUNT, summary.personalBalance);
  const title = active ? "Пополнить вклад" : "Новый вклад";
  if (max < 1) return `
    <section class="savings-form savings-empty">
      <i data-lucide="wallet"></i><h3>На балансе пока нет AC</h3>
      <p>Получай астрокоины за успехи на занятиях. Когда появится хотя бы 1 AC, ты сможешь ${active ? "пополнить" : "открыть"} вклад.</p>
    </section>`;
  const suggestions = [50, 100, 300, 500, 1000].filter(value => value <= max);
  if (max < 100) suggestions.unshift(...[10, 25].filter(value => value <= max));
  const example = active ? "" : suggestions.find(value => value >= Math.min(300, max / 4)) || Math.max(1, Math.floor(max / 3));
  return `
    <form id="${active ? "bankTopUpForm" : "bankOpenForm"}" class="savings-form" data-bank-amount-form>
      <h3>${title}</h3>
      <div class="savings-field">
        <label for="bankAmount">${active ? "Сколько добавить?" : "Сколько отложить?"}</label>
        <div class="savings-input"><input id="bankAmount" name="amount" type="number" step="1" min="1" max="${max}" placeholder="Сумма" inputmode="numeric" value="${example}" required aria-describedby="bankEstimate"><b>AC</b></div>
        ${suggestions.length ? `<div class="savings-options" role="group" aria-label="Быстрый выбор суммы">
          ${suggestions.slice(-4).map(n => `<button type="button" data-bank-choice="amount" value="${n}">${n.toLocaleString("ru-RU")}</button>`).join("")}
        </div>` : ""}
      </div>
      ${active ? `<p>${summary.deposit.daysRemaining <= 1 ? "Вклад вернётся завтра. Проценты за пополнение не успеют начислиться." :
        summary.annualRateBps ? "С завтрашнего дня проценты будут начисляться и на эту сумму. Дата возврата не изменится." :
          "Ставка сейчас 0%. Дата возврата не изменится."}</p>` : `
        <div class="savings-field">
          <label for="bankMaturity">Когда вернуть на баланс?</label>
          <input id="bankMaturity" name="maturity_on" type="date" min="${bankDateInputValue(1)}" max="${bankDateInputValue(365)}" value="${bankDateInputValue(90)}" required aria-describedby="bankEstimate">
          <div class="savings-options" role="group" aria-label="Быстрый выбор срока">
            ${[30,90,180].map(n => `<button type="button" data-bank-choice="maturity_on" value="${bankDateInputValue(n)}">${n} дней</button>`).join("")}
          </div>
        </div>`}
      <div id="bankEstimate" class="savings-estimate" role="status" aria-atomic="true"></div>
      <button class="primary-action" type="submit" disabled>
        <span>${active ? "Проверить пополнение" : "Проверить вклад"}</span><i data-lucide="arrow-right"></i>
      </button>
    </form>`;
}

function updateBankEstimate(form) {
  const summary = state.bankSummary;
  const amountField = form.elements.amount;
  const amount = amountField.valueAsNumber;
  const date = form.elements.maturity_on;
  const button = form.querySelector("[type=submit]");
  const panel = form.querySelector("#bankEstimate");
  const pitch = qs("[data-bank-pitch]");
  for (const choice of form.querySelectorAll("[data-bank-choice]")) {
    choice.setAttribute("aria-pressed", String(form.elements[choice.dataset.bankChoice].value === choice.value));
  }
  let message = "";
  if (!amountField.validity.valid || !Number.isInteger(amount)) {
    message = amountField.validity.rangeOverflow
      ? `Можно внести до ${bankMoney(Number(amountField.max))}.`
      : "Введи целую сумму от 1 AC.";
  } else if (date && !date.validity.valid) {
    message = `Выбери дату от ${bankDateLabel(date.min)} до ${bankDateLabel(date.max)}.`;
  }
  button.disabled = Boolean(message) || form.dataset.bankPreviewLoading === "true";
  panel.classList.toggle("is-invalid", Boolean(message) && (amountField.value !== "" || amountField.validity.badInput));
  if (message) {
    if (pitch) pitch.textContent = "Выбери сумму и дату. Банк покажет, сколько AC вернётся на баланс.";
    panel.textContent = message;
    return;
  }
  const estimate = date && estimateBankDeposit({
    amount, annualRateBps: summary.annualRateBps,
    openedOn: bankDateInputValue(0), maturityOn: date.value,
  });
  const result = estimate ? estimate.projectedBalance : summary.bankBalance + amount;
  if (pitch && estimate) {
    pitch.innerHTML = estimate.projectedInterest > 0
      ? `Отложи <b>${bankMoney(amount)}</b> на ${bankDurationLabel(estimate.accrualDays + 1)}. При этой ставке на баланс вернётся <b>${bankMoney(result)}</b> вместе с процентами.`
      : "Астрокоины вернутся на баланс в выбранный день. При этих условиях процентов не будет.";
  }
  const description = !estimate ? "" : estimate.projectedInterest > 0
    ? "При текущей ставке без пополнений."
    : !summary.annualRateBps ? "Сейчас ставка 0%."
    : !estimate.accrualDays ? "До завтра проценты не успеют начислиться."
    : "Проценты округлятся до 0 AC. Попробуй увеличить сумму или срок.";
  panel.innerHTML = `
    <div><span>На покупки останется</span><strong>${bankMoney(summary.personalBalance - amount)}</strong></div>
    <div class="savings-outcome"><span>${date ? "Вернётся на баланс" : "На вкладе станет"}</span><strong>${bankMoney(result)}</strong></div>
    ${estimate ? `<div class="savings-gain"><span>Из них проценты</span><strong>+${bankMoney(estimate.projectedInterest)}</strong></div><small>${description}</small>` : ""}`;
}

function bankCustomerHistory(history) {
  if (!history.length) return "";
  return `
    <section class="savings-history">
      <h3>История вклада</h3>
      ${history.map((entry) => {
        const sign = entry.direction === "debit" ? "−" : entry.direction === "credit" ? "+" : "";
        const amount = entry.direction === "neutral"
          ? (entry.annualRateBps === null ? "" : bankRateLabel(entry.annualRateBps))
          : `${sign}${bankMoney(entry.amount)}`;
        return `
          <article class="savings-operation">
            <span class="savings-icon"><i data-lucide="${BANK_OPERATION_ICON[entry.operationType] || "landmark"}"></i></span>
            <div><strong>${escapeHtml(entry.title)}</strong>
              <time datetime="${escapeHtml(entry.createdAt)}">${escapeHtml(studentLedgerDate(entry.createdAt))}</time>
              ${entry.comment ? `<small>${escapeHtml(entry.comment)}</small>` : ""}
            </div>
            <strong class="${entry.direction === "credit" ? "savings-gain" : ""}">${escapeHtml(amount)}</strong>
          </article>`;
      }).join("")}
    </section>`;
}

function renderCustomerBank(summary) {
  const active = summary.deposit?.status === "active";
  const form = bankCustomerForm(summary, active);
  const history = bankCustomerHistory(summary.history);
  return `
    <div class="savings-layout">
      <div class="savings-overview">
        ${bankCustomerHero(summary, active)}
        ${bankCustomerInfo(summary, active)}
      </div>
      ${form || history}
    </div>
    ${form ? history : ""}`;
}

document.addEventListener("input", (event) => {
  const form = event.target.closest("[data-bank-amount-form]");
  if (form) updateBankEstimate(form);
});

document.addEventListener("click", (event) => {
  const option = event.target.closest("[data-bank-choice]");
  if (!option) return;
  const form = option.form;
  form.elements[option.dataset.bankChoice].value = option.value;
  updateBankEstimate(form);
});

function bankReportFilteredEntries() {
  const normalize = (text) => text.toLocaleLowerCase("ru-RU").replaceAll("ё", "е");
  const words = normalize(state.bankReportSearch).split(/\s+/).filter(Boolean);
  return state.bankReport.entries.filter((entry) => {
    if (state.bankReportGroupFilter !== "all" && entry.groupName !== state.bankReportGroupFilter) return false;
    if (state.bankReportStatusFilter !== "all" && entry.status !== state.bankReportStatusFilter) return false;
    if (!words.length) return true;
    const searchText = normalize([entry.studentName, entry.groupName, entry.teacherName].join(" "));
    return words.every((word) => searchText.includes(word));
  });
}

function bankRateForm(settings, id = "bankRateForm") {
  return `
    <form id="${id}" class="bank-rate-form" data-bank-rate-form>
      <label>
        <span>${id === "bankRateForm" ? "Новая ставка годовых" : "Процент годовых"}</span>
        <span class="bank-rate-input"><input name="annual_rate" type="number" inputmode="decimal" min="0" max="100" step="0.01" value="${(settings.annualRateBps / 100).toFixed(2)}" required /><b>%</b></span>
      </label>
      <button class="primary-action" type="submit">Сохранить</button>
    </form>
  `;
}

function bankReportRow(entry) {
  const status = BANK_DEPOSIT_STATUS[entry.status] || entry.status;
  const group = [entry.groupName, entry.teacherName].filter(Boolean).join(" · ") || "Группа не указана";
  return `
    <details class="bank-record">
      <summary class="bank-record-line">
        <span class="bank-record-person">
          <span class="bank-record-avatar" aria-hidden="true">${escapeHtml(entry.studentName.trim()[0] || "У")}</span>
          <span><strong>${escapeHtml(entry.studentName)}</strong><small>${escapeHtml(group)}</small></span>
        </span>
        <strong class="bank-record-amount"><span class="visually-hidden">В банке </span>${bankMoney(entry.bankBalance)}</strong>
        <span class="bank-record-date"><span>Срок до </span>${escapeHtml(bankDateLabel(entry.maturityOn))}</span>
        <span class="bank-record-state ${entry.status === "active" ? "is-active" : ""}">${escapeHtml(status)}</span>
        <i data-lucide="chevron-down" aria-hidden="true"></i>
      </summary>
      <div class="bank-record-info">
        <dl>
          <div><dt>Дата открытия</dt><dd>${escapeHtml(bankDateLabel(entry.openedOn))}</dd></div>
          <div><dt>Внесено</dt><dd>${bankMoney(entry.principalAmount)}</dd></div>
          <div><dt>${entry.status === "early_closed" ? "Отменено процентов" : "Зачислено процентов"}</dt><dd>${bankMoney(entry.capitalizedInterest)}</dd></div>
          <div><dt>Ставка сейчас</dt><dd>${bankRateLabel(entry.annualRateBps)}</dd></div>
          <div><dt>Личный счёт</dt><dd>${bankMoney(entry.personalBalance)}</dd></div>
          <div><dt>Всего со вкладом</dt><dd>${bankMoney(entry.totalBalance)}</dd></div>
        </dl>
        ${entry.studentId && canViewStudentProfiles() ? `
          <button type="button" class="bank-record-profile" data-open-student-profile="${escapeHtml(entry.studentId)}">
            Карточка ученика <i data-lucide="arrow-up-right" aria-hidden="true"></i>
          </button>` : ""}
      </div>
    </details>
  `;
}

function bankReportList() {
  const total = state.bankReport.entries.length;
  const entries = bankReportFilteredEntries();
  const filtered = state.bankReportSearch || state.bankReportGroupFilter !== "all" || state.bankReportStatusFilter !== "all";
  return `
    ${filtered ? `
      <div class="bank-record-results">
        <span role="status">Найдено ${entries.length} из ${total}</span>
        <button type="button" data-bank-reset-filters>Сбросить фильтры</button>
      </div>` : ""}
    ${entries.length ? `
      <div class="bank-records">
        <div class="bank-record-line bank-record-columns" aria-hidden="true">
          <span>Ученик</span><span>В банке</span><span>Срок до</span><span>Статус</span>
        </div>
        ${entries.map(bankReportRow).join("")}
      </div>` : `
      <div class="bank-record-empty">
        <i data-lucide="${total ? "search" : "piggy-bank"}" aria-hidden="true"></i>
        <strong>${total ? "Вклады не найдены" : "Пока нет вкладов"}</strong>
        <span>${total ? "Проверьте имя или измените фильтры." : "Когда ученик откроет вклад, он появится здесь."}</span>
      </div>`}
  `;
}

function refreshBankReportList() {
  const list = qs("#bankReportList");
  if (!list || !state.bankReport || state.role !== "admin") return;
  list.innerHTML = bankReportList();
  refreshIcons();
}

document.addEventListener("click", (event) => {
  if (!event.target.closest("[data-bank-reset-filters]")) return;
  state.bankReportSearch = qs("#bankReportSearch").value = "";
  state.bankReportGroupFilter = qs("#bankReportGroupFilter").value = "all";
  state.bankReportStatusFilter = qs("#bankReportStatusFilter").value = "all";
  refreshBankReportList();
  qs("#bankReportSearch").focus({ preventScroll: true });
});

function renderBankManagement() {
  const settings = state.bankSettings;
  const report = state.bankReport;
  const groups = [...new Set(report.entries.map((entry) => entry.groupName).filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, "ru", { numeric: true }));
  if (!groups.includes(state.bankReportGroupFilter)) state.bankReportGroupFilter = "all";
  return `
    <div class="bank-management">
      <header class="bank-management-head">
        <h2>Банк астрокоинов</h2>
        <button class="bank-management-refresh" type="button" data-bank-refresh aria-label="Обновить данные банка"
          ${state.bankManagementLoading ? "disabled" : ""}>
          <i data-lucide="refresh-cw" aria-hidden="true"></i><span>Обновить</span>
        </button>
      </header>
      <section class="bank-management-overview" aria-label="Действующие вклады и ставка">
        <dl class="bank-management-stats">
          <div><dt>Всего в банке</dt><dd>${bankMoney(report.totalBankBalance)}</dd></div>
          <div><dt>Внесено</dt><dd>${bankMoney(report.totalPrincipal)}</dd></div>
          <div><dt>Проценты</dt><dd>${bankMoney(report.totalCapitalizedInterest)}</dd></div>
          <div><dt>Активных вкладов</dt><dd>${report.activeDeposits.toLocaleString("ru-RU")}</dd></div>
        </dl>
        <details class="bank-management-rate">
          <summary>
            <i data-lucide="badge-percent" aria-hidden="true"></i>
            <span><strong>${bankRateLabel(settings.annualRateBps)} годовых</strong>
              <small>Действует с ${escapeHtml(bankDateLabel(settings.effectiveOn))}</small>
            </span>
            <span class="bank-rate-toggle">
              <span>Изменить</span><span>Свернуть</span><i data-lucide="chevron-down" aria-hidden="true"></i>
            </span>
          </summary>
          <div class="bank-rate-editor">
            <p>Новая ставка действует с сегодняшнего дня для всех вкладов в городе. Уже начисленные проценты сохранятся.</p>
            ${bankRateForm(settings)}
          </div>
        </details>
      </section>
      <section class="bank-management-report" aria-label="Вклады учеников">
        <h3>Вклады учеников</h3>
        <div class="bank-record-filters">
          <label>
            <i data-lucide="search" aria-hidden="true"></i>
            <input id="bankReportSearch" type="search" value="${escapeHtml(state.bankReportSearch)}"
              aria-label="Поиск по ученику, группе или преподавателю" placeholder="Ученик, группа, преподаватель" />
          </label>
          <select id="bankReportGroupFilter" aria-label="Группа">
            <option value="all">Все группы</option>
            ${groups.map((group) => `<option value="${escapeHtml(group)}" ${state.bankReportGroupFilter === group ? "selected" : ""}>${escapeHtml(group)}</option>`).join("")}
          </select>
          <select id="bankReportStatusFilter" aria-label="Статус вклада">
            <option value="all">Все статусы</option>
            ${Object.entries(BANK_DEPOSIT_STATUS).map(([value, label]) => `<option value="${value}" ${state.bankReportStatusFilter === value ? "selected" : ""}>${label}</option>`).join("")}
          </select>
        </div>
        <div id="bankReportList">${bankReportList()}</div>
      </section>
    </div>
  `;
}

function renderBankView() {
  const content = qs("#bankContent");
  if (!content) return;
  if (!roleViews(state.role).includes("bank")) {
    content.innerHTML = "";
    return;
  }
  const loading = state.role === "admin" ? state.bankManagementLoading : state.bankLoading;
  const error = state.role === "admin" ? state.bankManagementError : state.bankError;
  if (loading && !(state.bankSummary || (state.bankSettings && state.bankReport))) {
    content.innerHTML = `
      <div class="bank-loading" role="status">
        <span class="button-spinner" aria-hidden="true"></span>
        <strong>Загружаем банк</strong>
      </div>
    `;
    return;
  }
  if (error) {
    content.innerHTML = `
      <div class="empty-state bank-error-state">
        <i data-lucide="circle-alert"></i>
        <strong>Не удалось загрузить банк</strong>
        <span>${escapeHtml(error)}</span>
        <button class="secondary-action" type="button" data-bank-refresh aria-label="Повторить загрузку банка" title="Повторить загрузку банка"><i data-lucide="refresh-cw"></i><span>Повторить</span></button>
      </div>
    `;
    refreshIcons();
    return;
  }
  if (state.role === "admin" && state.bankSettings && state.bankReport) {
    content.innerHTML = renderBankManagement();
  } else if (state.bankSummary && state.bankLoadedStudentId === state.activeStudentId) {
    content.innerHTML = renderCustomerBank(state.bankSummary);
    const form = content.querySelector("[data-bank-amount-form]");
    if (form) updateBankEstimate(form);
  } else {
    content.innerHTML = `
      <div class="bank-loading" role="status">
        <span class="button-spinner" aria-hidden="true"></span>
        <strong>Загружаем банк</strong>
      </div>
    `;
  }
  refreshIcons();
}

function studentBankTotalMarkup(studentId, balance) {
  const bank = state.studentBankById.get(studentId);
  if (!bank?.bankBalance || state.studentBankErrors.has(studentId) ||
      state.studentBankLoading.has(studentId)) return "";
  return `Всего со вкладом <b>${(balance + bank.bankBalance).toLocaleString("ru-RU")} AC</b>`;
}

function studentBankCardMarkup(studentId) {
  const normalizedId = String(studentId || "");
  if (state.studentBankLoading.has(normalizedId)) {
    return '<div class="student-ledger-state"><span class="button-spinner" aria-hidden="true"></span><span>Загружаем банк</span></div>';
  }
  const error = state.studentBankErrors.get(normalizedId);
  if (error) {
    return `
      <div class="student-ledger-state is-error">
        <span>${escapeHtml(error)}</span>
        <button class="text-action" type="button" data-retry-student-bank="${escapeHtml(normalizedId)}">Повторить</button>
      </div>
    `;
  }
  if (!state.studentBankById.has(normalizedId)) {
    return '<div class="student-ledger-state">Загружаем вклад…</div>';
  }
  const summary = state.studentBankById.get(normalizedId);
  const deposit = summary.deposit;
  const active = deposit?.status === "active";
  const header = `<div class="sp-bank-head">
    <h4><i data-lucide="landmark"></i>В банке</h4>
    ${active ? `<span>${bankRateLabel(summary.annualRateBps)} годовых</span>` : ""}
  </div>
  <strong class="sp-money">${summary.bankBalance.toLocaleString("ru-RU")} <small>AC</small></strong>`;
  if (!active) {
    const status = deposit ? BANK_DEPOSIT_STATUS[deposit.status] || "Вклад закрыт" : "Вклад не открыт";
    return `${header}<p class="sp-no-deposit">${escapeHtml(status)}</p>`;
  }
  const duration = Math.max(1, (Date.parse(deposit.maturityOn) - Date.parse(deposit.openedOn)) / 86400000);
  const remaining = Math.max(0, deposit.daysRemaining);
  const progress = Math.round(Math.max(0, 1 - remaining / duration) * 100) || 0;
  return `${header}
    <div class="sp-bank-amounts">
      <span>Внесено <b>${deposit.principalAmount.toLocaleString("ru-RU")} AC</b></span>
      <span>Проценты <b>+${deposit.capitalizedInterest.toLocaleString("ru-RU")} AC</b></span>
    </div>
    <div class="sp-bank-term">
      <div role="progressbar" aria-label="Срок вклада" aria-valuenow="${progress}">
        <span style="width:${progress}%"></span>
      </div>
      <div class="sp-bank-dates">
        <time title="Открытие вклада">${escapeHtml(bankDateLabel(deposit.openedOn))}</time>
        <strong>${remaining ? `Ещё ${remaining} дн.` : "Сегодня"}</strong>
        <time title="Завершение вклада">${escapeHtml(bankDateLabel(deposit.maturityOn))}</time>
      </div>
    </div>`;
}

function renderStudentBankPanel(studentId) {
  const panel = qsa("[data-student-bank-panel]").find(
    (item) => item.dataset.studentBankPanel === String(studentId || ""),
  );
  if (!panel) return;
  panel.innerHTML = studentBankCardMarkup(studentId);
  const student = state.adminStudents.find(item => item.id === studentId);
  const total = panel.closest(".sp-account-grid")?.querySelector("[data-wallet-total]");
  if (student && total) total.innerHTML = studentBankTotalMarkup(studentId, student.balance);
  refreshIcons();
}

function bankRequestKey(action, payload) {
  const signature = `${action}:${JSON.stringify(payload)}`;
  if (!state.bankRequestKeys.has(signature)) {
    state.bankRequestKeys.set(signature, createRequestKey());
  }
  return { signature, requestKey: state.bankRequestKeys.get(signature) };
}

function applyDemoBankMutation(action, payload) {
  const summary = state.bankSummary || demoBankSummary(state.activeStudentId);
  const now = new Date().toISOString();
  if (action === "open") {
    summary.personalBalance -= payload.amount;
    summary.bankBalance = payload.amount;
    summary.totalBalance = summary.personalBalance + summary.bankBalance;
    summary.deposit = normalizeBankDeposit({
      id: `demo-bank-${summary.studentId}-${Date.now()}`,
      status: "active",
      opened_on: bankDateInputValue(0),
      maturity_on: payload.maturity_on,
      principal_amount: payload.amount,
      capitalized_interest: 0,
      pending_interest: "0",
      pending_interest_rounded: 0,
      bank_balance: payload.amount,
      days_remaining: Math.max(
        0,
        Math.round(
          (new Date(`${payload.maturity_on}T12:00:00`) - new Date(`${bankDateInputValue(0)}T12:00:00`))
            / 86400000,
        ),
      ),
    });
    summary.history.unshift(normalizeBankHistoryEntry({
      id: `demo-open-${Date.now()}`,
      operation_type: "opened",
      title: "Открытие вклада",
      amount: payload.amount,
      direction: "debit",
      principal_after: payload.amount,
      interest_after: 0,
      bank_balance_after: payload.amount,
      wallet_after: summary.personalBalance,
      annual_rate_bps: summary.annualRateBps,
      effective_on: bankDateInputValue(0),
      created_at: now,
    }));
  } else if (action === "topup" && summary.deposit) {
    summary.personalBalance -= payload.amount;
    summary.deposit.principalAmount += payload.amount;
    summary.deposit.bankBalance += payload.amount;
    summary.bankBalance = summary.deposit.bankBalance;
    summary.totalBalance = summary.personalBalance + summary.bankBalance;
    summary.history.unshift(normalizeBankHistoryEntry({
      id: `demo-topup-${Date.now()}`,
      operation_type: "topped_up",
      title: "Пополнение вклада",
      amount: payload.amount,
      direction: "debit",
      principal_after: summary.deposit.principalAmount,
      interest_after: summary.deposit.capitalizedInterest,
      bank_balance_after: summary.deposit.bankBalance,
      wallet_after: summary.personalBalance,
      annual_rate_bps: summary.annualRateBps,
      effective_on: bankDateInputValue(0),
      created_at: now,
    }));
  } else if (action === "close" && summary.deposit) {
    const returned = summary.deposit.principalAmount;
    const forfeited = summary.deposit.capitalizedInterest;
    summary.personalBalance += returned;
    summary.deposit.status = "early_closed";
    summary.deposit.closedAt = now;
    summary.deposit.returnedAmount = returned;
    summary.deposit.forfeitedInterest = forfeited;
    summary.deposit.pendingInterest = "0";
    summary.deposit.pendingInterestRounded = 0;
    summary.deposit.bankBalance = 0;
    summary.deposit.daysRemaining = 0;
    summary.bankBalance = 0;
    summary.totalBalance = summary.personalBalance;
    summary.history.unshift(normalizeBankHistoryEntry({
      id: `demo-close-${Date.now()}`,
      operation_type: "early_closed",
      title: "Досрочное закрытие вклада",
      amount: returned,
      direction: "credit",
      principal_after: 0,
      interest_after: 0,
      bank_balance_after: 0,
      wallet_after: summary.personalBalance,
      annual_rate_bps: summary.annualRateBps,
      effective_on: bankDateInputValue(0),
      comment: `Аннулировано процентов: ${forfeited} AC`,
      created_at: now,
    }));
  }
  summary.canOpen = state.role === "student" && summary.deposit?.status !== "active";
  summary.canTopUp = state.role === "student" && summary.deposit?.status === "active";
  summary.canCloseEarly = summary.canTopUp;
  return summary;
}

function openBankConfirmation(confirmation, trigger) {
  const dialog = qs("#bankConfirmationDialog");
  if (!dialog || state.bankMutationSaving || state.bankRateSaving) return;
  state.bankConfirmation = confirmation;
  state.bankConfirmationReturnFocus = trigger instanceof HTMLElement ? trigger : null;
  qs("#bankConfirmationTitle").textContent = confirmation.title;
  qs("#bankConfirmationDescription").innerHTML = confirmation.content;
  const confirmButton = qs("#confirmBankActionButton");
  confirmButton.disabled = false;
  confirmButton.textContent = confirmation.confirmLabel || "Подтвердить";
  confirmButton.classList.toggle("is-danger", confirmation.tone === "danger");
  dialog.hidden = false;
  document.body.classList.add("dialog-open");
  refreshIcons();
  const initialFocus = confirmation.tone === "danger" ? qs("#cancelBankConfirmationButton") : confirmButton;
  window.setTimeout(() => {
    if (state.bankConfirmation === confirmation) initialFocus.focus();
  }, 40);
}

function closeBankConfirmation({ restoreFocus = true } = {}) {
  const dialog = qs("#bankConfirmationDialog");
  if (dialog) dialog.hidden = true;
  document.body.classList.remove("dialog-open");
  const returnFocus = state.bankConfirmationReturnFocus;
  const confirmButton = qs("#confirmBankActionButton");
  if (confirmButton) confirmButton.disabled = false;
  state.bankConfirmation = null;
  state.bankConfirmationReturnFocus = null;
  if (restoreFocus) returnFocus?.focus();
}

async function executeBankMutation(action, payload, endpoint) {
  if (state.bankMutationSaving) return;
  const key = bankRequestKey(action, payload);
  state.bankMutationSaving = true;
  const confirmButton = qs("#confirmBankActionButton");
  if (confirmButton) confirmButton.disabled = true;
  try {
    let summary;
    if (apiContext.demoMode) {
      await new Promise((resolve) => window.setTimeout(resolve, 120));
      summary = applyDemoBankMutation(action, payload);
    } else {
      const response = await apiFetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          max_user_id: Number(apiContext.maxUserId),
          tenant_slug: apiContext.tenantSlug || undefined,
          ...payload,
          request_key: key.requestKey,
        }),
      });
      if (!response.ok) throw new Error(await parseApiError(response));
      summary = normalizeBankSummary(await response.json());
    }
    state.bankRequestKeys.delete(key.signature);
    state.bankSummary = summary;
    state.bankLoadedStudentId = summary.studentId;
    state.bankError = "";
    syncBankPersonalBalance(summary);
    if (state.bankConfirmation?.action === action) {
      closeBankConfirmation({ restoreFocus: false });
    }
    renderBankView();
    showNotice({
      open: "Вклад открыт",
      topup: "Вклад пополнен",
      close: "Вклад закрыт досрочно",
    }[action] || "Операция выполнена");
  } catch (error) {
    showNotice(error.message || "Не удалось выполнить операцию", "danger");
  } finally {
    state.bankMutationSaving = false;
    if (confirmButton?.isConnected) confirmButton.disabled = false;
  }
}

function prepareBankTopUpConfirmation(form) {
  const summary = state.bankSummary;
  if (!summary?.canTopUp || !summary.deposit || state.bankMutationSaving || !form.reportValidity()) return;
  const amount = form.elements.amount.valueAsNumber;
  if (!Number.isInteger(amount) || amount < 1 || amount > summary.personalBalance) return;
  openBankConfirmation({
    type: "mutation",
    action: "topup",
    title: "Пополнить вклад?",
    confirmLabel: "Пополнить",
    payload: { amount },
    endpoint: `/api/v1/miniapp/bank/deposits/${encodeURIComponent(summary.deposit.id)}/top-ups`,
    content: `
      <div class="bank-confirmation-summary">
        <span><small>Пополнение</small><strong>+${bankMoney(amount)}</strong></span>
        <span><small>На покупки останется</small><strong>${bankMoney(summary.personalBalance - amount)}</strong></span>
        <span><small>На вкладе станет</small><strong>${bankMoney(summary.bankBalance + amount)}</strong></span>
        <span><small>Дата возврата</small><strong>${bankFriendlyDate(summary.deposit.maturityOn)}</strong></span>
      </div>
      <p class="savings-warning">Снять часть вклада нельзя. При досрочном закрытии сгорят все проценты.</p>`,
  }, form.querySelector("button[type=submit]"));
}

async function loadBankDepositProjection({ amount, maturityOn }) {
  if (!state.bankSummary) throw new Error("Данные банка еще не загружены");
  if (apiContext.demoMode) {
    return estimateBankDeposit({
      amount,
      annualRateBps: state.bankSummary.annualRateBps,
      openedOn: bankDateInputValue(0),
      maturityOn,
    });
  }
  const response = await apiFetch("/api/v1/miniapp/bank/deposits/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      max_user_id: Number(apiContext.maxUserId),
      tenant_slug: apiContext.tenantSlug || undefined,
      student_id: state.bankSummary.studentId,
      amount,
      maturity_on: maturityOn,
    }),
  });
  if (!response.ok) throw new Error(await parseApiError(response));
  return normalizeBankProjection(await response.json());
}

async function prepareBankOpenConfirmation(form) {
  if (state.bankMutationSaving || form.dataset.bankPreviewLoading === "true") return;
  if (!form.reportValidity() || !state.bankSummary) return;
  const data = new FormData(form);
  const amount = Number(data.get("amount"));
  const maturityOn = String(data.get("maturity_on") || "");
  if (!Number.isInteger(amount) || amount < 1 || amount > state.bankSummary.personalBalance) {
    showNotice("Укажите сумму не больше личного баланса", "danger");
    return;
  }

  const submitButton = form.querySelector("button[type='submit']");
  form.dataset.bankPreviewLoading = "true";
  if (submitButton) submitButton.disabled = true;
  try {
    const owner = state.bankSummary;
    const projection = await loadBankDepositProjection({ amount, maturityOn });
    if (!form.isConnected || state.view !== "bank" || state.bankSummary !== owner ||
        amount !== form.elements.amount.valueAsNumber || maturityOn !== form.elements.maturity_on.value) return;
    openBankConfirmation({
      type: "mutation",
      action: "open",
      title: "Открыть вклад?",
      confirmLabel: "Открыть вклад",
      payload: {
        student_id: state.bankSummary.studentId,
        amount,
        maturity_on: maturityOn,
      },
      endpoint: "/api/v1/miniapp/bank/deposits",
      content: `
        <div class="bank-confirmation-summary has-projection">
          <span><small>Во вклад</small><strong>${bankMoney(amount)}</strong></span>
          <span><small>На покупки останется</small><strong>${bankMoney(owner.personalBalance - amount)}</strong></span>
          <span><small>Дата возврата</small><strong>${bankFriendlyDate(maturityOn)}</strong></span>
          <span><small>Ставка</small><strong>${bankRateLabel(projection.annualRateBps)} годовых</strong></span>
          <span class="bank-confirmation-projection">
            <small>Расчетный доход</small>
            <strong>+${bankMoney(projection.projectedInterest)}</strong>
            <em>Вернётся на баланс <b>${bankMoney(projection.projectedBalance)}</b></em>
          </span>
        </div>
        <p>Расчёт верен, если сумма и ставка не изменятся.</p>
        <p class="savings-warning">Забрать можно только весь вклад. Если закрыть его раньше срока, все проценты сгорят.</p>
      `,
    }, submitButton);
  } catch (error) {
    showNotice(error.message || "Не удалось рассчитать доход", "danger");
  } finally {
    delete form.dataset.bankPreviewLoading;
    if (form.isConnected) updateBankEstimate(form);
  }
}

async function confirmBankAction() {
  const confirmation = state.bankConfirmation;
  if (!confirmation) return;
  if (confirmation.type === "rate") {
    await saveBankRate(confirmation.annualRateBps);
    return;
  }
  await executeBankMutation(confirmation.action, confirmation.payload, confirmation.endpoint);
}

async function saveBankRate(annualRateBps) {
  if (state.bankRateSaving) return;
  state.bankRateSaving = true;
  const tenantSlug = apiContext.tenantSlug;
  const button = qs("#confirmBankActionButton");
  if (button) button.disabled = true;
  try {
    if (apiContext.demoMode) {
      state.bankSettings.annualRateBps = annualRateBps;
      state.bankSettings.effectiveOn = bankDateInputValue(0);
      if (state.bankReport) {
        state.bankReport.annualRateBps = annualRateBps;
        state.bankReport.entries.forEach((entry) => { entry.annualRateBps = annualRateBps; });
      }
    } else {
      const response = await apiFetch("/api/v1/miniapp/bank/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          max_user_id: Number(apiContext.maxUserId),
          tenant_slug: tenantSlug || undefined,
          annual_rate_bps: annualRateBps,
        }),
      });
      if (!response.ok) throw new Error(await parseApiError(response));
      const settings = normalizeBankSettings(await response.json());
      if (tenantSlug !== apiContext.tenantSlug) return;
      state.bankSettings = settings;
      state.bankReport = null;
    }
    closeBankConfirmation({ restoreFocus: false });
    renderCityBankSettings();
    renderBankView();
    if (state.view === "bank" && !apiContext.demoMode) void loadBankData(true).catch(console.warn);
    showNotice(`Ставка ${bankRateLabel(annualRateBps)} действует с сегодняшнего дня`);
  } catch (error) {
    showNotice(error.message || "Не удалось изменить ставку", "danger");
  } finally {
    state.bankRateSaving = false;
    if (button?.isConnected) button.disabled = false;
  }
}

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  if (form.id === "bankOpenForm") {
    event.preventDefault();
    void prepareBankOpenConfirmation(form);
  } else if (form.id === "bankTopUpForm") {
    event.preventDefault();
    prepareBankTopUpConfirmation(form);
  } else if (form.matches("[data-bank-rate-form]")) {
    event.preventDefault();
    if (!form.reportValidity() || !state.bankSettings) return;
    const rate = Number(new FormData(form).get("annual_rate"));
    const rateBps = Math.round(rate * 100);
    if (!Number.isFinite(rate) || rateBps < 0 || rateBps > 10000) {
      showNotice("Укажите ставку от 0 до 100%", "danger");
      return;
    }
    if (rateBps === state.bankSettings.annualRateBps) {
      showNotice("Ставка не изменилась");
      return;
    }
    openBankConfirmation({
      type: "rate",
      title: "Изменить ставку?",
      confirmLabel: "Изменить ставку",
      annualRateBps: rateBps,
      content: `
        <div class="bank-confirmation-summary">
          <span><small>Текущая ставка</small><strong>${bankRateLabel(state.bankSettings.annualRateBps)}</strong></span>
          <span><small>Новая ставка</small><strong>${bankRateLabel(rateBps)}</strong></span>
        </div>
        <p>Новая ставка применяется ко всем действующим вкладам с сегодняшнего дня. Ранее начисленные проценты не пересчитываются.</p>
      `,
    }, form.querySelector("button[type='submit']"));
  }
});

document.addEventListener("click", (event) => {
  const target = event.target instanceof Element ? event.target.closest("button") : null;
  if (!target) return;
  if ("bankRefresh" in target.dataset) {
    void loadBankData(true).catch((error) => {
      showNotice(error.message || "Не удалось обновить банк", "danger");
    });
    return;
  }
  const retryStudentId = target.dataset.retryStudentBank;
  if (retryStudentId) {
    void loadStudentBank(retryStudentId, true);
    return;
  }
  const ledgerFilter = target.dataset.studentLedgerFilter;
  const ledgerStudentId = target.dataset.studentId;
  if (ledgerFilter && ledgerStudentId) {
    state.studentLedgerFilterById.set(ledgerStudentId, ledgerFilter);
    renderStudentLedgerPanel(ledgerStudentId);
    return;
  }
  if ("bankEarlyClose" in target.dataset && state.bankSummary?.canCloseEarly && state.bankSummary.deposit) {
    if (state.bankMutationSaving) {
      showNotice("Дождитесь завершения текущей операции", "danger");
      return;
    }
    const deposit = state.bankSummary.deposit;
    openBankConfirmation({
      type: "mutation",
      action: "close",
      title: "Закрыть вклад досрочно?",
      confirmLabel: "Закрыть вклад",
      tone: "danger",
      payload: { expected_return_amount: deposit.principalAmount },
      endpoint: `/api/v1/miniapp/bank/deposits/${encodeURIComponent(deposit.id)}/early-close`,
      content: `
        <div class="bank-confirmation-summary is-danger">
          <span><small>Вернётся на баланс</small><strong>${bankMoney(deposit.principalAmount)}</strong></span>
          <span><small>Сгорят проценты</small><strong>${bankMoney(deposit.capitalizedInterest)}</strong></span>
        </div>
        <p>Вернутся только твои взносы. Все проценты сгорят${deposit.pendingInterestRounded > 0
          ? `, в том числе ещё около ${bankMoney(deposit.pendingInterestRounded)}, которые пока не прибавились ко вкладу`
          : ""}.</p>
        <p>Чтобы сохранить проценты, дождись возврата ${bankFriendlyDate(deposit.maturityOn)}.</p>
      `,
    }, target);
    return;
  }
  if (
    target.id === "closeBankConfirmationButton" ||
    target.id === "cancelBankConfirmationButton"
  ) {
    closeBankConfirmation();
    return;
  }
  if (target.id === "confirmBankActionButton") {
    void confirmBankAction();
  }
});

document.addEventListener("input", (event) => {
  if (!(event.target instanceof HTMLInputElement) || event.target.id !== "bankReportSearch") return;
  state.bankReportSearch = event.target.value;
  refreshBankReportList();
});

document.addEventListener("change", (event) => {
  if (!(event.target instanceof HTMLSelectElement)) return;
  if (event.target.id === "bankReportGroupFilter") {
    state.bankReportGroupFilter = event.target.value;
    refreshBankReportList();
  } else if (event.target.id === "bankReportStatusFilter") {
    state.bankReportStatusFilter = event.target.value;
    refreshBankReportList();
  }
});

qs("#bankConfirmationDialog")?.addEventListener("click", (event) => {
  if (event.target === event.currentTarget) closeBankConfirmation();
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !qs("#bankConfirmationDialog")?.hidden) {
    closeBankConfirmation();
  }
});
