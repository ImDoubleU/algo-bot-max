let launchAttempt = "";

function recordLaunchStage(stage, started) {
  document.body.dataset.launchStage = stage;
  performance.mark(`algo-max:${stage}`);
  if (!["api_ready", "interface_ready"].includes(stage)) {
    console.info("Algo MAX", { attempt: launchAttempt, stage, durationMs: Math.round(performance.now() - started) });
  }
}

async function loadSession() {
  if (apiContext.demoMode) return;
  const started = performance.now();
  launchAttempt = globalThis.crypto?.randomUUID?.() || "";
  if (!apiContext.maxUserId) {
    state.hasAccess = false;
    state.accessReason = "launch_missing";
    state.accessMessage = "MAX не передал данные входа. Закройте эту страницу и заново откройте мини-приложение в MAX.";
    recordLaunchStage(window.WebApp ? "launch_data_missing" : "max_sdk_missing", started);
    return;
  }
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 12000);
  try {
    const response = await apiFetch(
      apiUrl("/api/v1/miniapp/session", {
        max_user_id: apiContext.maxUserId,
        tenant_slug: apiContext.tenantSlug,
      }),
      { headers: launchAttempt ? { "X-Request-ID": launchAttempt } : {}, signal: controller.signal },
    );
    if (!response.ok) {
      const error = new Error(await parseApiError(response));
      error.accessReason = response.status === 401 ? "auth_required" : "connection_failed";
      error.launchStage = response.status === 401 ? "launch_rejected" : "api_failed";
      throw error;
    }
    applySession(await response.json());
    recordLaunchStage(state.hasAccess ? "api_ready" : "access_denied", started);
    syncTenantToUrl();
  } catch (error) {
    state.hasAccess = false;
    state.accessReason = error.accessReason || "connection_failed";
    state.accessMessage = error.accessReason ? error.message : "Проверьте интернет и нажмите «Повторить».";
    recordLaunchStage(error.launchStage || (controller.signal.aborted ? "api_timeout" : "network_failed"), started);
    throw error;
  } finally {
    window.clearTimeout(timeout);
  }
}

async function retryAccessCheck() {
  const button = qs("#retryAccessButton");
  if (button?.disabled) return;
  if (button) {
    button.disabled = true;
    button.textContent = "Проверяем…";
  }
  try {
    await loadSession();
    if (!applyAccessGate()) window.location.reload();
  } catch {
    applyAccessGate();
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = state.accessReason === "connection_failed" ? "Повторить" : "Проверить доступ";
    }
  }
}

async function loadCatalog() {
  if (apiContext.demoMode) return;
  if (!state.hasAccess) return;

  const params = { tenant_slug: apiContext.tenantSlug };
  if (apiContext.maxUserId) params.max_user_id = apiContext.maxUserId;
  if (canUseAdminCatalog()) {
    params.include_inactive = "true";
  }
  const response = await apiFetch(
    apiUrl("/api/v1/miniapp/catalog", params),
  );
  if (!response.ok) throw new Error(await parseApiError(response));
  const catalog = await response.json();
  if (params.tenant_slug === apiContext.tenantSlug) applyCatalog(catalog);
}

const pendingViewCatalogs = new Map();

function loadViewCatalog() {
  if (apiContext.demoMode || !state.hasAccess) return Promise.resolve();
  const tenant = apiContext.tenantSlug;
  const pending = pendingViewCatalogs.get(tenant);
  if (pending) return pending;
  if (state.catalogLoaded) return Promise.resolve();
  const request = loadCatalog().then(async () => {
    if (tenant !== apiContext.tenantSlug) return;
    if (["parent", "student"].includes(state.role)) {
      if (!state.loadedCartStudentIds.has(state.activeStudentId)) restoreCart();
      await loadServerCart();
    }
    if (tenant === apiContext.tenantSlug) renderAll();
  }).catch((error) => {
    if (tenant === apiContext.tenantSlug) showNotice(error.message || "Не удалось загрузить магазин", "danger");
  }).finally(() => pendingViewCatalogs.delete(tenant));
  pendingViewCatalogs.set(tenant, request);
  return request;
}

function normalizeRegistryStudent(item) {
  return {
    id: String(item.student_id || ""),
    lmsId: item.lms_student_id || "",
    name: item.display_name || "Без имени",
    firstName: item.first_name || "",
    lastName: item.last_name || "",
    birthDate: item.birth_date || "",
    group: item.group_name || "",
    course: item.course_name || "",
    venue: item.venue_name || "",
    teacher: item.teacher_name || "",
    linkedTeachers: Array.isArray(item.linked_teacher_names)
      ? item.linked_teacher_names.filter(Boolean)
      : [],
    status: item.status || "active",
    balance: Number(item.balance || 0),
    importedAt: item.imported_at || "",
    updatedAt: item.updated_at || "",
    statusUpdatedAt: item.status_updated_at || "",
    departedAt: item.departed_at || "",
    parentContactIds: Array.isArray(item.parent_contact_ids) ? item.parent_contact_ids : [],
    parentNames: Array.isArray(item.parent_names) ? item.parent_names : [],
    parentMaxUserIds: Array.isArray(item.parent_max_user_ids) ? item.parent_max_user_ids : [],
    studentMaxUserIds: Array.isArray(item.student_max_user_ids) ? item.student_max_user_ids : [],
    studentMaxNames: Array.isArray(item.student_max_names) ? item.student_max_names : [],
    history: Array.isArray(item.history)
      ? item.history.map((event) => ({
          id: event.id ? String(event.id) : "",
          eventType: event.event_type || "updated",
          fromStatus: event.from_status || "",
          toStatus: event.to_status || "active",
          fromGroupName: event.from_group_name || "",
          toGroupName: event.to_group_name || "",
          changedFields: Array.isArray(event.changed_fields) ? event.changed_fields : [],
          source: event.source || "",
          actorName: event.actor_name || "",
          occurredAt: event.occurred_at || "",
        }))
      : [],
  };
}

function demoAdminStudentRegistry() {
  const now = new Date().toISOString();
  return {
    students: students.map((student) => ({
      student_id: student.id,
      lms_student_id: student.lmsId || null,
      display_name: student.name,
      first_name: student.name.split(" ").slice(1).join(" ") || student.name,
      last_name: student.name.split(" ")[0] || "",
      birth_date: student.birthDate || null,
      group_name: student.group || null,
      course_name: student.course || null,
      venue_name: student.venue || null,
      teacher_name: student.teacher || null,
      linked_teacher_names: student.teacher ? [student.teacher] : [],
      status: student.status || "active",
      balance: Number(student.balance || 0),
      imported_at: student.importedAt || now,
      updated_at: student.updatedAt || now,
      status_updated_at: student.statusUpdatedAt || now,
      departed_at: student.departedAt || null,
      parent_contact_ids: student.parentContactIds || (student.contact ? [student.contact] : []),
      parent_names: student.parentNames || [],
      parent_max_user_ids: student.parentMaxUserIds || accessLinks.filter(link =>
        link.studentId === student.id && link.role === "parent" && link.status === "active"
      ).map(link => link.maxUserId),
      student_max_user_ids: [],
      student_max_names: [],
      history: [
        {
          event_type: "imported",
          to_status: student.status || "active",
          to_group_name: student.group || null,
          changed_fields: ["student"],
          source: "demo",
          occurred_at: student.importedAt || now,
        },
      ],
    })),
  };
}

function applyAdminStudentRegistry(result) {
  state.studentOptions = {
    course: result?.course_names || [],
    venue: result?.venue_names || [],
    restricted: Boolean(result?.venue_scope_restricted),
  };
  state.adminStudents = Array.isArray(result?.students)
    ? result.students.map(normalizeRegistryStudent)
    : [];
  state.adminStudentsLoaded = true;
  state.adminStudentsError = "";
}

function normalizeStudentLedgerEntry(item) {
  const amount = Number(item.amount || 0);
  const direction = item.direction === "debit"
    ? "debit"
    : item.direction === "credit"
      ? "credit"
      : "neutral";
  return {
    id: String(item.id || ""),
    studentId: String(item.student_id || ""),
    direction,
    amount,
    amountLabel: direction === "neutral"
      ? "Без движения AC"
      : `${direction === "debit" ? "-" : "+"}${amount} AC`,
    category: item.category || "accrual",
    entryType: item.entry_type || "",
    correlationKey: item.correlation_key || "",
    reason: item.reason || "Операция с балансом",
    comment: item.comment || "",
    createdAt: item.created_at || "",
  };
}

function demoStudentLedger(studentId) {
  return ledger
    .filter(([, , , entryStudentId]) => !entryStudentId || entryStudentId === studentId)
    .map(([date, reason, amount, , category = "accrual"], index) => {
      const numericAmount = Number(String(amount).replace(/[^\d,.-]/g, "").replace(",", ".")) || 0;
      return {
        id: `demo-${studentId}-${index}`,
        studentId,
        direction: numericAmount < 0 ? "debit" : "credit",
        amount: Math.abs(numericAmount),
        amountLabel: amount,
        category,
        entryType: "",
        correlationKey: "",
        reason,
        comment: "",
        createdAt: date,
      };
    });
}

async function loadStudentLedger(studentId, force = false) {
  const normalizedStudentId = String(studentId || "");
  if (!normalizedStudentId) return;
  if (
    state.studentLedgerLoading.has(normalizedStudentId) ||
    (state.studentLedgerById.has(normalizedStudentId) && !force)
  ) return;

  state.studentLedgerLoading.add(normalizedStudentId);
  state.studentLedgerErrors.delete(normalizedStudentId);
  if (typeof renderStudentLedgerPanel === "function") {
    renderStudentLedgerPanel(normalizedStudentId);
  }
  try {
    if (apiContext.demoMode) {
      state.studentLedgerById.set(normalizedStudentId, demoStudentLedger(normalizedStudentId));
      return;
    }
    const response = await apiFetch(
      apiUrl(`/api/v1/miniapp/students/${encodeURIComponent(normalizedStudentId)}/ledger`, {
        max_user_id: apiContext.maxUserId,
        tenant_slug: apiContext.tenantSlug,
        limit: 100,
      }),
    );
    if (!response.ok) throw new Error(await parseApiError(response));
    const result = await response.json();
    state.studentLedgerById.set(
      normalizedStudentId,
      Array.isArray(result) ? result.map(normalizeStudentLedgerEntry) : [],
    );
  } catch (error) {
    state.studentLedgerErrors.set(
      normalizedStudentId,
      error.message || "Не удалось загрузить операции",
    );
  } finally {
    state.studentLedgerLoading.delete(normalizedStudentId);
    if (typeof renderStudentLedgerPanel === "function") {
      renderStudentLedgerPanel(normalizedStudentId);
    }
  }
}

async function loadAdminStudents(force = false) {
  if (apiContext.demoMode) {
    applyAdminStudentRegistry(demoAdminStudentRegistry());
    if (force) {
      state.studentLedgerById = new Map();
      state.studentLedgerErrors = new Map();
    }
    if (isStaffStudentHistoryView()) renderStudentRegistry();
    return;
  }
  if (
    !["teacher", "admin"].includes(state.role) ||
    !state.hasAccess ||
    !apiContext.maxUserId
  ) return;
  if (
    state.adminStudentsLoading ||
    (state.adminStudentsLoaded && !force)
  ) return;

  state.adminStudentsLoading = true;
  state.adminStudentsError = "";
  if (isStaffStudentHistoryView()) renderStudentRegistry();
  try {
    const response = await apiFetch(
      apiUrl("/api/v1/miniapp/students/registry", {
        max_user_id: apiContext.maxUserId,
        tenant_slug: apiContext.tenantSlug,
      }),
    );
    if (!response.ok) throw new Error(await parseApiError(response));
    const result = await response.json();
    applyAdminStudentRegistry(result);
    if (force) {
      state.studentLedgerById = new Map();
      state.studentLedgerErrors = new Map();
    }
  } catch (error) {
    state.adminStudentsError = error.message || "Не удалось загрузить учеников";
    showNotice(state.adminStudentsError, "danger");
  } finally {
    state.adminStudentsLoading = false;
    if (isStaffStudentHistoryView()) renderStudentRegistry();
  }
}

function normalizeAdminHistoryEntry(item) {
  return {
    id: String(item.id || ""),
    action: item.action || "",
    title: item.title || "Системное действие",
    category: item.category || "Система",
    status: item.status || "success",
    actorName: item.actor_name || "Система",
    actorMaxUserId: item.actor_max_user_id || null,
    tenantName: item.tenant_name || "",
    tenantSlug: item.tenant_slug || "",
    explanation: item.explanation || "",
    requestId: item.request_id || "",
    ipAddress: item.ip_address || "",
    entityType: item.entity_type || "",
    entityId: item.entity_id || "",
    payload: item.payload && typeof item.payload === "object" ? item.payload : {},
    createdAt: item.created_at || "",
  };
}

async function loadAdminHistory(force = false) {
  const kind = state.adminTab === "audit" ? "audit" : "actions";
  if (force || !auditFeed(kind).loaded) await loadAuditFeed(kind, force);
}

async function refreshOrderAndInventoryState() {
  await loadSession();
  if (applyAccessGate()) return;
  await loadCatalog();
}

function syncTenantToUrl() {
  if (apiContext.demoMode || !apiContext.tenantSlug) return;
  const url = new URL(window.location.href);
  url.searchParams.set("tenant_slug", apiContext.tenantSlug);
  window.history.replaceState(null, "", url);
}

function renderTenantControl() {
  const button = qs("#tenantSwitcherButton");
  const title = qs("#tenantTitle");
  const canSwitch = !apiContext.demoMode && state.canManageTenants;
  document.body.dataset.canSwitchTenants = canSwitch ? "true" : "false";
  if (button) button.hidden = !canSwitch;
  if (title) {
    title.textContent = state.currentTenant?.city_name || tenantTitle();
    title.title = tenantTitle();
  }
}

function renderTenantDialog() {
  const list = qs("#tenantList");
  if (!list) return;
  const currentSlug = apiContext.tenantSlug;
  const query = state.tenantSearch.trim().toLowerCase();
  const visibleTenants = state.availableTenants.filter((tenant) =>
    !query || `${tenant.city_name} ${tenant.partner_name} ${tenant.tenant_name} ${tenant.tenant_slug}`.toLowerCase().includes(query),
  );
  list.innerHTML = visibleTenants
    .map((tenant) => {
      const isCurrent = tenant.tenant_slug === currentSlug;
      return `
        <button class="tenant-option ${isCurrent ? "is-current" : ""}" type="button" data-tenant-switch="${escapeHtml(tenant.tenant_slug)}" ${isCurrent ? "disabled" : ""}>
          <span>${escapeHtml(tenant.city_name)}</span>
          <strong>${escapeHtml(tenant.partner_name)}</strong>
          <small>${escapeHtml(tenant.tenant_name)}</small>
        </button>
      `;
    })
    .join("") || '<div class="empty-state compact-empty"><strong>Партнеры не найдены</strong></div>';
  Array.from(list.querySelectorAll("[data-tenant-switch]")).forEach((button) => {
    button.addEventListener("click", () => switchTenant(button.dataset.tenantSwitch || ""));
  });
}

function setTenantCreateMode(enabled) {
  const form = qs("#tenantCreateForm");
  const list = qs("#tenantList");
  const hint = qs("#tenantDialogHint");
  const showButton = qs("#showTenantCreateButton");
  const cancelButton = qs("#cancelTenantCreateButton");
  const saveButton = qs("#saveTenantButton");
  if (form) form.hidden = !enabled;
  if (list) list.hidden = enabled;
  const searchField = qs("#tenantSearchField");
  if (searchField) searchField.hidden = enabled;
  if (hint) hint.textContent = enabled
    ? "Добавьте нового партнера. Его данные будут храниться отдельно."
    : "Выберите город и партнера.";
  if (showButton) showButton.hidden = enabled || !state.canCreateTenants;
  if (cancelButton) cancelButton.hidden = !enabled;
  if (saveButton) saveButton.hidden = !enabled;
}

function openTenantDialog() {
  if (!state.canManageTenants) return;
  state.tenantSearch = "";
  const search = qs("#tenantSearch");
  if (search) search.value = "";
  renderTenantDialog();
  setTenantCreateMode(false);
  const dialog = qs("#tenantDialog");
  if (dialog) dialog.hidden = false;
}

function closeTenantDialog() {
  const dialog = qs("#tenantDialog");
  if (dialog) dialog.hidden = true;
}

async function switchTenant(tenantSlug) {
  if (state.refreshing) return;
  if (!state.canManageTenants || !tenantSlug || tenantSlug === apiContext.tenantSlug) {
    closeTenantDialog();
    return;
  }
  const previousTenantSlug = apiContext.tenantSlug;
  saveCart(state.activeStudentId, { sync: false, bumpVersion: false });
  apiContext.tenantSlug = tenantSlug;
  resetBankData();
  closeAccrualRulesDialog();
  closeBankConfirmation({ restoreFocus: false });
  state.carts = new Map();
  state.loadedCartStudentIds = new Set();
  state.cartVersions = new Map();
  state.adminStudents = [];
  state.studentOptions = null;
  state.adminStudentsLoaded = false;
  state.adminStudentsError = "";
  state.studentLedgerById = new Map();
  state.studentLedgerLoading = new Set();
  state.studentLedgerErrors = new Map();
  state.studentCreateOpen = false;
  state.studentProfileId = "";
  state.studentProfileOrigin = null;
  state.crmImportPreview = null;
  state.crmPreviewCity = null;
  state.crmImportError = "";
  state.studentMutationSaving = "";
  resetAuditFeeds();
  state.adminHistory = [];
  state.adminHistoryLoaded = false;
  state.adminHistoryError = "";
  state.studentRegistrySearch = "";
  state.studentRegistryTeacherFilter = "";
  state.studentAccessPolicyOpen = false;
  state.studentRegistryGroupFilter = "all";
  state.studentRegistryVisibleCount = STUDENT_REGISTRY_PAGE_SIZE;
  state.studentRegistryBulkMode = false;
  state.studentRegistrySelection.clear();
  state.teacherInvitations = new Map();
  closeParentInvitationPreview();
  state.teacherInvitationsLoaded = false;
  state.teacherInvitationGroup = "all";
  syncTenantToUrl();
  closeTenantDialog();
  try {
    await loadSession();
    if (applyAccessGate()) return;
    await loadCatalog();
    if (isStaffStudentHistoryView()) await loadAdminStudents();
    if (["history", "audit"].includes(state.adminTab)) await loadAdminHistory();
    state.studentInvitations = new Map();
    state.studentInvitationsLoaded = false;
    state.favorites = new Set();
    state.accrualReport = null;
    state.accrualReportTeacherFilter = "all";
    state.accrualReportGroupFilter = "all";
    state.broadcastHistory = [];
    state.broadcastHistoryLoaded = false;
    state.broadcastPreview = null;
    state.broadcastPreviewSignature = "";
    state.broadcastSelectedGroups = new Set();
    state.broadcastAllGroups = true;
    state.broadcastTargetOptions = null;
    state.broadcastTargetOptionsLoaded = false;
    state.broadcastTargetOptionsLoading = false;
    state.broadcastTargetOptionsError = "";
    state.broadcastSelectedVenues = new Set();
    state.broadcastSelectedLessonModes = new Set();
    state.broadcastVenueEditorOpen = false;
    state.broadcastVenueDraft = null;
    state.broadcastVenueSaving = false;
    qs("#broadcastForm")?.reset();
    clearBroadcastPhoto();
    restoreBroadcastDraft();
    restoreCart();
    await loadServerCart(state.activeStudentId);
    restoreFavorites();
    setRole(state.role);
    state.lastSyncAt = new Date();
    renderAll();
    renderSyncStatus();
    showNotice("Партнер выбран");
  } catch (error) {
    apiContext.tenantSlug = previousTenantSlug;
    syncTenantToUrl();
    showNotice(error.message || "Не удалось выбрать партнера", "danger");
  }
}

async function createTenantFromForm(event) {
  event.preventDefault();
  if (!state.canCreateTenants || !apiContext.maxUserId) return;
  const cityName = qs("#tenantCityName")?.value.trim() || "";
  const partnerName = qs("#tenantPartnerName")?.value.trim() || "";
  const directorId = qs("#tenantDirectorMaxUserId")?.value.trim() || "";
  const directorName = qs("#tenantDirectorName")?.value.trim() || "";
  if (!cityName || !partnerName) {
    showNotice("Укажите город и партнера", "danger");
    return;
  }
  const payload = {
    max_user_id: Number(apiContext.maxUserId),
    tenant_slug: apiContext.tenantSlug || undefined,
    city_name: cityName,
    partner_name: partnerName,
  };
  if (directorId) payload.partner_director_max_user_id = Number(directorId);
  if (directorName) payload.partner_director_display_name = directorName;

  state.tenantSaving = true;
  const saveButton = qs("#saveTenantButton");
  if (saveButton) saveButton.disabled = true;
  try {
    const response = await apiFetch("/api/v1/miniapp/tenants", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw new Error(await parseApiError(response));
    const result = await response.json();
    qs("#tenantCreateForm")?.reset();
    await switchTenant(result.tenant.tenant_slug);
    showNotice(result.created ? "Партнер создан" : "Партнер уже существует и открыт");
  } catch (error) {
    showNotice(error.message || "Не удалось создать партнера", "danger");
  } finally {
    state.tenantSaving = false;
    if (saveButton) saveButton.disabled = false;
  }
}

function renderSyncStatus() {
  const label = qs("#lastSyncTime");
  const buttons = qsa("#refreshDataButton, [data-refresh-fulfillment]");
  if (!label || buttons.length === 0) return;
  const refreshLabel = qs("#refreshDataButton span");
  if (state.refreshing) {
    label.textContent = "Обновление";
    if (refreshLabel) refreshLabel.textContent = "Обновление...";
  } else if (state.lastSyncAt) {
    label.textContent = `Обновлено ${state.lastSyncAt.toLocaleTimeString("ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
    })}`;
    if (refreshLabel) refreshLabel.textContent = "Обновить";
  } else {
    label.textContent = "Данные не обновлялись";
    if (refreshLabel) refreshLabel.textContent = "Обновить";
  }
  buttons.forEach((button) => {
    button.disabled = state.refreshing;
    button.classList.toggle("is-loading", state.refreshing);
    button.setAttribute("aria-busy", String(state.refreshing));
  });
}

// Wait for an earlier request before forcing a fresh one; loaders otherwise skip it.
async function refreshWhenIdle(busy, load) {
  const deadline = Date.now() + 15000;
  while (busy()) {
    if (Date.now() >= deadline) throw new Error("Предыдущий запрос ещё выполняется");
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return load();
}

async function refreshFeedbackData() {
  if (apiContext.demoMode || !canAccessFeedback()) return;
  await refreshWhenIdle(() => feedbackState.loading || feedbackState.scheduleSaving, async () => {
    const context = feedbackContextStorageKey();
    const [response, remote] = await Promise.all([
      apiFetch(apiUrl("/api/v1/miniapp/feedback/catalog")), feedbackScheduleRequest(),
    ]);
    if (!response.ok) throw new Error(await parseApiError(response));
    const catalog = await response.json();
    if (!catalog || typeof catalog !== "object" || Array.isArray(catalog)
        || !Object.keys(catalog).length || Object.values(catalog).some((lessons) =>
          !Array.isArray(lessons) || !lessons.length || lessons.some((lesson) =>
            !lesson || typeof lesson.title !== "string" || typeof lesson.educational_results !== "string"))) {
      throw new Error("Не удалось обновить материалы курсов");
    }
    for (const entry of Object.values(remote.schedules)) feedbackValidateSchedule(entry.schedule, catalog);
    // An unopened workspace still needs its normal account-scoped initialization.
    if (context !== feedbackContextStorageKey() || feedbackState.contextKey !== context || !feedbackState.restored) return;
    feedbackCaptureUi();
    feedbackRememberMessage();
    const dirtyGroup = feedbackState.editorDirty ? feedbackState.group : "";
    const schedules = Object.assign(Object.create(null), feedbackState.schedules);
    const versions = { ...feedbackState.serverVersions };
    for (const group of Object.keys(versions)) {
      if (group !== dirtyGroup && !Object.hasOwn(remote.schedules, group)) {
        delete schedules[group]; delete versions[group];
      }
    }
    for (const [group, entry] of Object.entries(remote.schedules)) {
      if (group === dirtyGroup) continue; // Keep the original revision for conflict detection on save.
      schedules[group] = entry.schedule; versions[group] = entry.revision;
    }
    feedbackState.catalog = catalog;
    feedbackState.schedules = schedules; feedbackState.serverVersions = versions;
    if (!dirtyGroup && feedbackState.tab === "groups" && schedules[feedbackState.group]) {
      const row = schedules[feedbackState.group].rows.find((item) => item.id === feedbackState.rowId);
      if (row) {
        const next = { course: schedules[feedbackState.group].course, lesson: row.lesson, date: row.date,
          offset: row.number - Number(row.lesson), repeat: row.repeat, customTopic: row.topic || "" };
        if (Object.entries(next).some(([key, value]) => feedbackState[key] !== value) && feedbackState.text) feedbackState.stale = true;
        Object.assign(feedbackState, next, { editor: structuredClone(schedules[feedbackState.group]) });
      }
    }
    feedbackPersist();
    if (state.view === "feedback") await renderFeedback();
  });
}

async function refreshAllData() {
  if (state.refreshing || state.tenantSaving) return;
  state.refreshing = true;
  renderSyncStatus();
  const errors = [];
  const run = async (label, load) => {
    try { await load(); } catch (error) { errors.push({ label, error }); }
  };
  try {
    // Session is authoritative for permissions, students, balances, links and orders.
    await loadSession();
    if (applyAccessGate()) return;
    const staff = ["teacher", "admin"].includes(state.role);
    const views = roleViews(state.role);
    const tasks = [run("Магазин", loadCatalog)];
    if (views.includes("bank")) tasks.push(run("Банк", () => refreshWhenIdle(
      () => state.bankLoading || state.bankManagementLoading, () => loadBankData(true))));
    if (staff) tasks.push(run("Ученики", () => refreshWhenIdle(() => state.adminStudentsLoading, async () => {
      await loadAdminStudents(true);
      if (state.adminStudentsError) throw new Error(state.adminStudentsError);
    })));
    const historyKinds = new Set([...auditFeeds.keys()].filter((kind) =>
      (kind === "actions" && staff) || (kind === "audit" && fullAuditEnabled()) ||
      (kind.startsWith("student:") && staff && kind.slice(8) === state.studentProfileId)));
    auditFeeds.forEach((feed, kind) => {
      if (kind.startsWith("student:") && !historyKinds.has(kind)) {
        feed.abort?.abort(); feed.generation += 1; feed.loading = false;
        feed.loaded = false; feed.rows = []; feed.snapshot = ""; feed.more = false;
      }
    });
    if (staff) historyKinds.add("actions");
    if (fullAuditEnabled() && (state.adminTab === "audit" || auditFeeds.has("audit"))) historyKinds.add("audit");
    for (const kind of historyKinds) tasks.push(run(kind === "audit" ? "Аудит" : "История", async () => {
      await loadAuditFeed(kind, true);
      if (auditFeed(kind).error) throw new Error(auditFeed(kind).error);
    }));
    if (hasStudentQrCapabilities()) tasks.push(run("QR-коды", () => refreshWhenIdle(
      () => state.teacherInvitationsLoading, () => loadTeacherInvitations(true, true))));
    if (state.availableRoles.includes("parent")) tasks.push(run("Подключения детей", () => refreshWhenIdle(
      () => state.studentInvitationsLoading, async () => {
        await loadParentInvitations(true);
        if ([...state.studentInvitations.values()].some((item) => item.error)) throw new Error("Не все QR-коды загружены");
      })));
    if (views.includes("broadcasts")) tasks.push(run("Рассылки", () => refreshWhenIdle(
      () => state.broadcastHistoryLoading || state.broadcastTargetOptionsLoading, async () => {
        await Promise.all([loadBroadcastHistory(), loadBroadcastTargetOptions(true)]);
        if (state.broadcastTargetOptionsError) throw new Error(state.broadcastTargetOptionsError);
      })));
    if (views.includes("report") && qs("#acReportDateFrom")?.value && qs("#acReportDateTo")?.value) {
      tasks.push(run("Отчёт AC", () => refreshWhenIdle(() => state.accrualReportLoading, () => loadAccrualReport(true))));
    }
    if (!apiContext.demoMode) {
      tasks.push(run("Сборы", () => refreshWhenIdle(() => pizzaState.loading, () => pizzaLoad(true))));
      tasks.push(run("Поддержка", async () => {
        await supportLoadContext(true);
        if (supportState.owner) await refreshWhenIdle(() => supportState.deleting.size > 0
          || Boolean(qs("[data-support-update][data-saving]")) || supportState.saving, () => supportLoadInbox(true));
      }));
      tasks.push(run("Обратная связь", refreshFeedbackData));
    }
    await Promise.all(tasks);
    if (["student", "parent"].includes(state.role) && !apiContext.demoMode) {
      state.loadedCartStudentIds.clear();
      await run("Корзина", () => loadServerCart(state.activeStudentId, { strict: true, readOnly: true }));
    }
    // Registry refresh invalidates ledgers; reload the open card afterwards.
    state.studentBankById?.clear();
    if (state.studentProfileId && canViewStudentProfiles()) {
      const id = state.studentProfileId;
      await Promise.all([
        run("История ученика", () => refreshWhenIdle(() => state.studentLedgerLoading.has(id), async () => {
          await loadStudentLedger(id, true);
          if (state.studentLedgerErrors.get(id)) throw new Error(state.studentLedgerErrors.get(id));
        })),
        run("Вклад ученика", () => refreshWhenIdle(() => state.studentBankLoading.has(id), async () => {
          await loadStudentBank(id, true);
          if (state.studentBankErrors.get(id)) throw new Error(state.studentBankErrors.get(id));
        })),
      ]);
    }
    // Keep actual editor nodes (including chosen files) across the final repaint.
    const editors = qsa("#adminPanel .admin-editor").map((node) => ({ node, selector:
      "." + [...node.classList].filter((name) => name !== "admin-editor").join(".") }));
    refreshFulfillmentStageSnapshot();
    renderAll();
    editors.forEach(({ node, selector }) => qs(`#adminPanel ${selector}`)?.replaceWith(node));
    if (!errors.length) state.lastSyncAt = new Date();
  } catch (error) {
    errors.push({ label: "Доступ и профиль", error });
    applyAccessGate();
  } finally {
    state.refreshing = false;
    renderSyncStatus();
    if (errors.length) {
      showNotice(`Не удалось обновить: ${[...new Set(errors.map((item) => item.label))].join(", ")}. Попробуйте ещё раз.`, "danger");
    } else if (state.hasAccess) showNotice("Все данные обновлены");
  }
}

function writeViewHistory(view, { push = false } = {}) {
  const url = new URL(window.location.href);
  url.searchParams.set("view", view);
  const studentProfile = view === "wallet" && state.studentProfileId
    ? { id: state.studentProfileId, tenant: apiContext.tenantSlug }
    : null;
  const entry = { algoView: view, studentProfile };
  if (push) window.history.pushState(entry, "", url);
  else window.history.replaceState(entry, "", url);
}

function setView(view, { push = false } = {}) {
  const allowedViews = roleViews(state.role);
  const nextView = allowedViews.includes(view) ? view : "dashboard";
  const previousView = state.view;
  if (previousView === "wallet" && nextView !== "wallet" && state.studentProfileId) {
    state.studentProfileId = "";
    state.studentProfileOrigin = null;
  }
  if (previousView === "games" && nextView !== "games") window.algoGames?.close();
  if (nextView === "games") {
    if (window.AlgoArcadePilot) void window.AlgoArcadePilot.render();
    else window.algoGames?.render();
  }
  if ((nextView === "store" || (["orders", "wallet"].includes(nextView) &&
      ["student", "parent"].includes(state.role))) && typeof pizzaLoad === "function") void pizzaLoad();
  if (previousView === "feedback" && typeof feedbackCaptureUi === "function" && feedbackState.restored) { feedbackCaptureUi(); feedbackPersist(); }
  if (previousView !== nextView) hideNotice();
  if (nextView !== "store") state.storeFiltersOpen = false;
  state.view = nextView;
  if (nextView === "dashboard" && state.role === "parent") void loadParentInvitations();
  if (["store", "cart", "orders"].includes(nextView) ||
      (nextView === "admin" && ["products", "warehouses"].includes(state.adminTab))) {
    void loadViewCatalog();
  }
  if (typeof feedbackRememberNavigation === "function") feedbackRememberNavigation(nextView);
  writeViewHistory(nextView, { push });
  document.body.dataset.activeView = nextView;
  qsa(".nav-button").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.view === nextView);
  });
  qsa("[data-view-panel]").forEach((panel) => {
    panel.classList.toggle("is-active", panel.dataset.viewPanel === nextView);
  });
  closeMobileMorePanel();
  renderMobileNavigation();
  if (previousView !== nextView && window.matchMedia("(max-width: 640px)").matches) {
    window.scrollTo({ top: 0, behavior: "auto" });
  }
  if (
    nextView === "broadcasts" &&
    !state.broadcastHistoryLoaded &&
    !state.broadcastHistoryLoading
  ) {
    loadBroadcastHistory().catch((error) => {
      showNotice(error.message || "Не удалось загрузить историю рассылок", "danger");
    });
  }
  renderStatus();
  if (nextView !== "help" && typeof pauseHelpVideos === "function") pauseHelpVideos();
  if (nextView === "wallet") {
    renderLedger();
    if (isStaffStudentHistoryView()) void loadAdminStudents();
  }
  if (nextView === "admin" && ["history", "audit"].includes(state.adminTab)) {
    void loadAdminHistory();
  }
  if (nextView === "admin" && state.adminTab === "settings") renderAdminPanel();
  if (nextView === "bank" && typeof loadBankData === "function") {
    renderBankView();
    void loadBankData();
  }
  if (nextView === "report") renderAccrualReport();
  if (nextView === "broadcasts") renderBroadcasts();
  if (nextView === "feedback") void renderFeedback();
}

function canAccessFeedback() {
  return ["teacher", "admin"].includes(state.role) && (
    (apiContext.demoMode && apiContext.feedbackPreview) ||
    (!apiContext.demoMode && (primaryStaffRole() === "superadmin" || (state.feedbackEnabled && state.staffRoles.includes("teacher"))))
  );
}

function roleViews(role) {
  const views = (ROLE_VIEWS[role] || ROLE_VIEWS.student).filter(
    (view) => (view !== "feedback" || canAccessFeedback()) && (view !== "help" || canAccessHelp()),
  );
  if ((localDemoHost && apiContext.demoMode && window.ALGO_GAMES_PROTOTYPE) ||
      window.AlgoArcadePilot?.canOpen()) views.push("games");
  if (role === "teacher" && primaryStaffRole() === "teacher") {
    return views.filter((view) => !["report", "broadcasts"].includes(view));
  }
  return views;
}

function cartCountForStudent(studentId) {
  const cart = state.carts.get(studentId || "unassigned");
  if (!cart) return 0;
  return [...cart.values()].reduce((total, item) => total + Number(item.quantity || 0), 0);
}

function renderChildSwitcher() {
  const bar = qs("#childSwitcherBar");
  if (!bar) return;
  const roleStudents = sortedStudents();
  const visible = state.role === "parent" && roleStudents.length > 1;
  bar.hidden = !visible;
  if (!visible) {
    bar.innerHTML = "";
    return;
  }
  const active = roleStudents.find((item) => item.id === state.activeStudentId) || roleStudents[0];
  const count = cartCountForStudent(active.id);
  const open = bar.dataset.selectedChild === active.id && bar.querySelector("details")?.open;
  const selecting = bar.contains(document.activeElement);
  bar.dataset.selectedChild = active.id;
  bar.innerHTML = `
    <details class="child-switcher-picker" ${open ? "open" : ""}>
      <summary aria-label="Выбор ребёнка. Сейчас выбран профиль ${escapeHtml(active.name)}">
        <span>${escapeHtml(active.name)}</span>${count ? `<b aria-label="Товаров в корзине: ${count}">${count}</b>` : ""}
        <i data-lucide="chevron-down" aria-hidden="true"></i>
      </summary>
      <div class="child-switcher-options" role="group" aria-label="Дети">
      ${roleStudents
        .map((student) => {
          const count = cartCountForStudent(student.id);
          return `
            <button
              class="child-switcher-button ${student.id === state.activeStudentId ? "is-active" : ""}"
              type="button"
              data-active-student="${escapeHtml(student.id)}"
              aria-pressed="${student.id === state.activeStudentId}"
            >
              <span>${escapeHtml(student.name)}</span>
              ${count ? `<b title="Товаров в корзине">${count}</b>` : ""}
            </button>`;
        })
        .join("")}
      </div>
    </details>`;
  if (selecting) bar.querySelector("summary")?.focus({ preventScroll: true });
}

document.addEventListener("pointerdown", (event) => {
  const picker = qs(".child-switcher-picker[open]");
  if (picker && !picker.contains(event.target)) picker.open = false;
});

document.addEventListener("keydown", (event) => {
  const picker = qs(".child-switcher-picker[open]");
  if (event.key === "Escape" && picker?.contains(document.activeElement)) {
    picker.open = false;
    picker.querySelector("summary")?.focus();
    event.preventDefault();
  }
});

function usesTeacherMobileNavigation() {
  return state.role === "teacher" && primaryStaffRole() === "teacher";
}

function mobilePrimaryViews() {
  const allowed = roleViews(state.role);
  if (usesTeacherMobileNavigation()) {
    return ["dashboard", "accrual", "feedback"].filter((view) => allowed.includes(view));
  }
  if (localDemoHost && window.ALGO_GAMES_PROTOTYPE && apiContext.demoMode &&
      ["student", "parent"].includes(state.role)) {
    return ["dashboard", "games", "store", "orders"].filter(view => allowed.includes(view));
  }
  return (ROLE_MOBILE_PRIMARY[state.role] || ROLE_MOBILE_PRIMARY.student).filter((view) =>
    allowed.includes(view),
  );
}

function navigationLabel(view) {
  if (view === "wallet" && ["teacher", "admin"].includes(state.role)) return "Ученики";
  return VIEW_META[view].label;
}

function navButtonMarkup(view, className = "") {
  const meta = VIEW_META[view];
  if (!meta) return "";
  const count = view === "cart" ? cartCount() : 0;
  const shortFeedback = view === "feedback" && usesTeacherMobileNavigation();
  const label = navigationLabel(view);
  const shortLabel = shortFeedback ? "ОС" : view === "admin" ? "Город" : label;
  return `
    <button class="nav-button ${className} ${state.view === view ? "is-active" : ""}" type="button" data-view="${view}" aria-label="${label}">
      <span class="mobile-nav-icon" aria-hidden="true"><i data-lucide="${meta.icon}"></i></span>
      <span>${shortLabel}</span>
      ${view === "cart" ? `<span class="mobile-nav-count" data-cart-count ${count ? "" : "hidden"}>${count}</span>` : ""}
    </button>`;
}

function renderMobileNavigation() {
  const nav = qs("#mobileBottomNav");
  const actions = qs("#mobileMoreActions");
  const tenant = qs("#mobileMoreTenant");
  if (!nav || !actions) return;
  const teacherNavigation = usesTeacherMobileNavigation();
  const primary = mobilePrimaryViews();
  const allowed = roleViews(state.role);
  const moreOrder = teacherNavigation ? ["wallet", "store", "orders", ...allowed] : allowed;
  const secondary = [...new Set(moreOrder.filter((view) => allowed.includes(view) && !primary.includes(view)))];
  const moreActive = secondary.includes(state.view);
  document.body.classList.toggle("teacher-mobile-navigation", teacherNavigation);
  const moreButton = `
    <button id="mobileMoreButton" class="nav-button ${moreActive ? "is-active" : ""}" type="button" data-mobile-more
      aria-controls="mobileMorePanel" aria-expanded="false">
      <span class="mobile-nav-icon" aria-hidden="true"><i data-lucide="menu"></i></span>
      <span>Ещё</span>
    </button>`;
  nav.innerHTML = primary.map((view) => navButtonMarkup(view)).join("") + moreButton;
  actions.innerHTML = secondary
    .map((view) => {
      const meta = VIEW_META[view];
      if (!meta) return "";
      return `
        <button class="mobile-more-action ${state.view === view ? "is-active" : ""}" type="button" data-view="${view}">
          <span class="mobile-more-action-icon" aria-hidden="true"><i data-lucide="${meta.icon}"></i></span>
          <span class="mobile-more-action-label">${navigationLabel(view)}</span>
          <i class="mobile-more-action-chevron" data-lucide="chevron-right" aria-hidden="true"></i>
        </button>`;
    })
    .join("") + (apiContext.maxUserId && ["teacher", "admin"].includes(state.role)
      ? `<button class="mobile-more-action" type="button" data-start-staff-guide>
           <span class="mobile-more-action-icon" aria-hidden="true"><i data-lucide="book-open"></i></span>
           <span class="mobile-more-action-label">Гайд по кабинету</span>
         </button>` : "");
  if (tenant) tenant.textContent = ["teacher", "admin"].includes(state.role) ? tenantTitle() : "";
  refreshIcons();
}

function applyRailState() {
  document.body.classList.toggle("rail-collapsed", state.railCollapsed);
  const button = qs("#railCollapseButton");
  if (!button) return;
  button.setAttribute("aria-expanded", String(!state.railCollapsed));
  button.setAttribute("aria-label", state.railCollapsed ? "Развернуть меню" : "Свернуть меню");
  button.title = state.railCollapsed ? "Развернуть меню" : "Свернуть меню";
  const icon = button.querySelector("i");
  if (icon) icon.setAttribute("data-lucide", state.railCollapsed ? "panel-left-open" : "panel-left-close");
  const label = button.querySelector("span");
  if (label) label.textContent = state.railCollapsed ? "Развернуть" : "Свернуть";
  refreshIcons();
}

function canUseStoreCart() {
  return ["student", "parent"].includes(state.role);
}

function setRole(role) {
  if (!state.availableRoles.includes(role)) return;
  const roleChanged = state.role !== role;
  state.role = role;
  if (roleChanged) {
    closeCheckoutDialog();
    closeProductDialog();
    closeOrderDialog();
    closeBankConfirmation({ restoreFocus: false });
    closeParentInvitationPreview();
    state.studentGroupFilter = "all";
    state.accrualGroup = "";
    state.accrualNameFilter = "";
    state.fulfillmentStageSnapshot = null;
    state.selectedFulfillmentOrders.clear();
    state.fulfillmentPickDraft.clear();
  }
  const roleStudents = studentsForCurrentRole();
  const nextStudentId = roleStudents.some(
    (student) => student.id === state.activeStudentId,
  )
    ? state.activeStudentId
    : roleStudents[0]?.id || "";
  changeActiveStudent(nextStudentId);
  if (roleChanged && ["parent", "student"].includes(role)) void loadServerCart(nextStudentId);
  document.body.dataset.activeRole = role;
  const allowedViews = roleViews(role);
  qsa(".nav-button[data-view]").forEach((button) => {
    const allowed = allowedViews.includes(button.dataset.view);
    button.disabled = !allowed;
    button.hidden = !allowed;
  });
  qsa("[data-view-jump]").forEach((button) => {
    const allowed = allowedViews.includes(button.dataset.viewJump);
    button.disabled = !allowed;
    button.hidden = !allowed;
  });

  const cartButton = qs("#openCartButton");
  if (cartButton) cartButton.hidden = !allowedViews.includes("cart");
  renderMobileNavigation();

  if (!allowedViews.includes(state.view)) {
    setView("dashboard");
  }
  renderAll();
  if (
    role === "parent" && state.view === "dashboard" &&
    !state.studentInvitationsLoaded &&
    !state.studentInvitationsLoading
  ) {
    loadParentInvitations().catch((error) => console.warn(error));
  }
  if (
    hasStudentQrCapabilities() &&
    state.dashboardMode === "qr" &&
    !state.teacherInvitationsLoaded &&
    !state.teacherInvitationsLoading
  ) {
    loadTeacherInvitations().catch((error) => console.warn(error));
  }
}

function closeMobileMorePanel() {
  const panel = qs("#mobileMorePanel");
  const backdrop = qs("#mobileMoreBackdrop");
  if (panel) panel.hidden = true;
  if (backdrop) backdrop.hidden = true;
  qsa("[data-mobile-more]").forEach((button) => button.setAttribute("aria-expanded", "false"));
  document.body.classList.remove("mobile-more-open");
}

function toggleMobileMorePanel() {
  const panel = qs("#mobileMorePanel");
  const backdrop = qs("#mobileMoreBackdrop");
  if (!panel) return;
  const willOpen = panel.hidden;
  panel.hidden = !willOpen;
  if (backdrop) backdrop.hidden = !willOpen;
  qsa("[data-mobile-more]").forEach((button) => button.setAttribute("aria-expanded", String(willOpen)));
  document.body.classList.toggle("mobile-more-open", willOpen);
  if (willOpen) qs("#closeMobileMoreButton")?.focus();
}

function setActiveStudent(studentId) {
  if (!studentsForCurrentRole().some((student) => student.id === studentId)) return;
  changeActiveStudent(studentId);
  savePreferences();
  renderAll();
  void loadServerCart(studentId);
  if (state.view === "bank" && typeof loadBankData === "function") {
    void loadBankData(true);
  }
}

function renderStatus() {
  const student = selectedStudent();
  const isStaff = ["teacher", "admin"].includes(state.role);
  const primaryRole =
    primaryStaffRole() || (state.role === "admin" ? "admin" : "teacher");
  const accountName =
    staffProfileDisplayName() ||
    state.account?.display_name?.trim() ||
    "";
  const profileRole = state.staffRoles.length
    ? state.staffRoles.map(staffRoleProfileLabel).join(", ")
    : staffRoleProfileLabel(primaryRole);
  const roleStudents = studentsForCurrentRole();
  const linkedCount = roleStudents.length;
  const statusStrip = qs(".status-strip");
  const guideButton = qs("#openStaffGuide");
  if (guideButton) guideButton.hidden = !isStaff || !apiContext.maxUserId || apiContext.demoMode;
  const rolePicker = qs("#workspaceRole");
  if (rolePicker) {
    const labels = { parent: "Семейный кабинет", student: "Кабинет ученика",
      teacher: "Кабинет преподавателя", admin: "Кабинет администратора" };
    const roles = state.availableRoles.filter((role) => labels[role]);
    rolePicker.hidden = apiContext.demoMode || roles.length < 2;
    if (!rolePicker.hidden) {
      const signature = roles.join(",");
      if (signature !== rolePicker.dataset.roles) {
        rolePicker.replaceChildren(...roles.map((role) => new Option(labels[role], role)));
        rolePicker.dataset.roles = signature;
      }
      rolePicker.value = state.role;
    }
  }
  const studentContext = qs("#studentContext");
  if (studentContext) {
    studentContext.hidden = true;
  }
  if (statusStrip) statusStrip.classList.toggle("has-no-students", linkedCount === 0);
  if (statusStrip) statusStrip.classList.toggle("is-staff-profile", isStaff);
  if (statusStrip) {
    statusStrip.classList.toggle(
      "has-student-context",
      Boolean(studentContext && !studentContext.hidden),
    );
  }
  const balancePanel = qs(".status-balance");
  if (balancePanel) balancePanel.hidden = isStaff;
  const profileLabel = qs(".status-profile-label");
  if (profileLabel) {
    profileLabel.hidden = isStaff;
    if (!isStaff) profileLabel.textContent = state.role === "parent" ? "Профиль родителя" : "Профиль ученика";
  }
  qs("#statusStaffMeta").hidden = !isStaff;
  qs("#statusRoleTitle").textContent = profileRole;
  qs("#statusTenantTitle").textContent = state.currentTenant?.city_name || "";
  qs("#editableProfileName").textContent = accountName || staffRoleLabel(primaryRole);
  qs("#editTeacherProfileButton").setAttribute("aria-label", `Изменить ФИО: ${accountName || staffRoleLabel(primaryRole)}`);
  const labels = {
    student: student ? `${student.name}, ученик` : "Ученик",
    parent: accountName
      ? `${accountName}, родитель`
      : linkedCount > 0
        ? `Родитель, ${linkedCount} учен.`
        : "Родитель",
    teacher: accountName || staffRoleLabel(primaryRole),
    admin: accountName || staffRoleLabel(primaryRole),
  };

  state.balance = student?.balance || 0;
  const compactProfileName = ["store", "bank"].includes(state.view) && !isStaff
    ? (state.role === "student" ? student?.name : accountName)
    : "";
  qs("#profileTitle").textContent = compactProfileName || labels[state.role] || "Профиль";
  qs(".status-balance-label").textContent = state.view === "bank" ? "На покупки" : "Баланс";
  const contextLabel = qs("#studentContextLabel");
  if (contextLabel) {
    contextLabel.textContent = {
      store: "Получатель заказа",
      cart: "Получатель",
      wallet: "История ученика",
    }[state.view] || "Ученик";
  }
  qs("#balanceValue").textContent = state.balance.toLocaleString("ru-RU");
  qsa('.nav-button[data-view="wallet"] span:not([aria-hidden])').forEach((walletNavLabel) => {
    walletNavLabel.textContent = navigationLabel("wallet");
  });
  const nameParts = student?.name?.trim().split(/\s+/).filter(Boolean) || [];
  const firstName = student?.firstName || (nameParts.length > 1 ? nameParts[1] : nameParts[0] || "");
  const welcome = studentWelcome(firstName);
  const dashboardSpotlight = qs("#dashboardSpotlight");
  if (dashboardSpotlight) dashboardSpotlight.hidden = state.role === "admin";
  const spotlightByRole = {
    student: {
      kicker: "Личный кабинет",
      title: welcome.title,
      text: welcome.text,
    },
    parent: {
      kicker: "Семейный кабинет",
      title: student?.name || "Семейный кабинет",
      text: student?.group || "",
    },
    teacher: {
      kicker: "",
      title: primaryRole === "curator" ? "Ученики филиала" : "Мои ученики",
      text:
        primaryRole === "curator"
          ? "Ученики, начисления, заказы и рассылки по филиалу."
          : "Ученики, начисления, заказы и QR-коды ваших групп.",
    },
  };
  const spotlight = spotlightByRole[state.role];
  const dashboardRoleKicker = qs("#dashboardRoleKicker");
  if (dashboardRoleKicker && spotlight) {
    dashboardRoleKicker.textContent = spotlight.kicker;
    dashboardRoleKicker.hidden = !spotlight.kicker;
  }
  if (spotlight) {
    qs("#dashboardSpotlightTitle").textContent = spotlight.title;
    qs("#dashboardSpotlightText").textContent = spotlight.text;
  }
  const accessNotice = qs("#studentAccessNotice");
  if (accessNotice) {
    const showParentNotice =
      state.role === "student" && Boolean(student) && !student.parentConnected;
    const showDepartedNotice =
      !showParentNotice && !isStaff && student?.status === "departed" && student.accessUntil;
    accessNotice.hidden = !showParentNotice && !showDepartedNotice;
    accessNotice.classList.toggle("requires-parent", showParentNotice);
    if (showParentNotice) {
      accessNotice.innerHTML = `
        <i data-lucide="mail-check"></i>
        <span>
          <strong>Родителю нужно подтвердить связь</strong>
          <small>Попросите родителя открыть письмо от школы и перейти по персональной ссылке. Затем нажмите «Обновить».</small>
        </span>
      `;
    } else if (showDepartedNotice) {
      const accessDate = new Intl.DateTimeFormat("ru-RU", {
        day: "numeric",
        month: "long",
        year: "numeric",
      }).format(new Date(`${student.accessUntil}T12:00:00`));
      accessNotice.innerHTML = `
        <i data-lucide="clock-3"></i>
        <span>
          <strong>Доступ сохранен до ${escapeHtml(accessDate)}</strong>
          <small>${student.accessPaused ? "Отсчет сейчас приостановлен школой." : "До этой даты доступны баланс, магазин и история заказов."}</small>
        </span>
      `;
    } else {
      accessNotice.innerHTML = "";
    }
  }
  const taskActions = qs("#dashboardTaskActions");
  if (taskActions) {
    const actions = state.role === "teacher"
      ? [
          ["accrual", "circle-plus", "Начислить AC"],
          ["orders", "package-check", "К выдаче", "order"],
          ...(canAccessFeedback() ? [["feedback", "message-square-text", "Обратная связь"]] : []),
        ]
      : [];
    taskActions.hidden = actions.length === 0;
    taskActions.innerHTML = actions
      .map(
        ([view, icon, label, actionType], index) => `
          <button class="${index === 0 ? "primary-action" : "secondary-action"}" type="button" ${actionType === "order" ? 'data-order-status="to_issue"' : `data-view-jump="${view}"`}>
            <i data-lucide="${icon}"></i><span>${label}</span>
          </button>`,
      )
      .join("");
    if (state.role === "parent" && student) {
      const recent = ordersForCurrentRole().filter((order) => order.studentId === student.id && isOpenOrderStatus(order.rawStatus))
        .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))[0];
      taskActions.hidden = !recent;
      if (recent) taskActions.innerHTML = `<button type="button" class="secondary-action family-recent-order" data-open-order="${escapeHtml(recent.backendId || recent.id)}">
        <i data-lucide="package-check" aria-hidden="true"></i><span><strong>Заказ №${escapeHtml(recent.id)}</strong>
        <small>${escapeHtml(orderDisplayStatus(recent))}</small></span><i data-lucide="chevron-right" aria-hidden="true"></i></button>`;
    }
  }
  qs("#dashboardOrdersTitle").textContent = {
    student: "Мои заказы",
    parent: "Заказы детей",
    teacher: primaryRole === "teacher" ? "Передано вам к выдаче" : "Заказы к выдаче",
    admin: "Заказы к выдаче",
  }[state.role] || "Заказы";
  qs("#studentPanelTitle").textContent = {
    student: "Мой профиль",
    parent: "Мои дети",
    teacher: primaryRole === "curator" ? "Ученики филиала" : "Мои ученики",
    admin: "Ученики и группы",
  }[state.role] || "Ученики";
  const select = qs("#studentSelect");
  select.innerHTML = sortedStudents()
    .map(
      (item) =>
        `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)} - ${escapeHtml(
          item.group,
        )}</option>`,
    )
    .join("");
  select.value = state.activeStudentId || "";
  select.disabled = roleStudents.length <= 1;

  const groupFilter = qs("#studentGroupFilter");
  if (groupFilter) {
    groupFilter.hidden = ["student", "parent"].includes(state.role);
    const groups = studentGroups();
    if (state.studentGroupFilter !== "all" && !groups.includes(state.studentGroupFilter)) {
      state.studentGroupFilter = "all";
    }
    groupFilter.innerHTML = [
      '<option value="all">Все группы</option>',
      ...groups.map((group) => `<option value="${escapeHtml(group)}">${escapeHtml(group)}</option>`),
    ].join("");
    groupFilter.value = state.studentGroupFilter;
    renderTeacherGroupActions();
  }
  renderChildSwitcher();
  refreshIcons();
}

function renderTeacherGroupActions() {
  const container = qs("#teacherGroupActions");
  if (!container) return;
  const group = state.studentGroupFilter;
  container.hidden = primaryStaffRole() !== "teacher" || !group || group === "all";
  container.innerHTML = container.hidden ? "" : [
    ["accrual", "Начислить"], ["qr", "QR-коды"],
    ...(canAccessFeedback() ? [["feedback", "Обратная связь"]] : []),
  ].map(([action, label]) => `<button class="secondary-action" type="button" data-teacher-group-action="${action}">${label}</button>`).join("");
}
