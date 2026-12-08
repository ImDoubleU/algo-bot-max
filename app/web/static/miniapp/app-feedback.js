// Server schedules and an account-scoped snapshot of the current workspace.
let feedbackStorageKey = `algo-max-feedback-preview-v2:${apiContext.tenantSlug || "demo"}:${apiContext.maxUserId || apiContext.demoRole || "teacher"}`;
const feedbackState = {
  tab: "groups", contextKey: "", legacyStorageKey: "", catalog: null, loading: false, scheduleSaving: false, error: "", restored: false,
  group: "", rowId: "", course: "", lesson: 1, date: feedbackToday(), offset: 0,
  customTopic: "", mode: "group", repeat: false, coins: true, absent: [], extraAbsent: "",
  text: "", generated: null, edited: false, stale: false, mobileResult: false,
  schedules: Object.create(null), serverVersions: Object.create(null), editor: null, editorDirty: false,
  messages: Object.create(null),
  editorUndo: null, groupSearch: "", ui: {}, series: null, restoringUi: false,
};

function feedbackToday() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date());
}

function feedbackShiftDate(value, days) {
  if (!feedbackValidDate(value) || !Number.isSafeInteger(days)) throw new Error("Проверьте дату занятия");
  const date = new Date(`${value}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  const result = date.toISOString().slice(0, 10);
  if (!feedbackValidDate(result)) throw new Error("Дата выходит за допустимый диапазон");
  return result;
}

function feedbackDateLabel(value) {
  if (!feedbackValidDate(value)) return "Дата не указана";
  return new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", timeZone: "UTC" })
    .format(new Date(`${value}T12:00:00Z`));
}

function feedbackStudents() {
  const visible = studentsForCurrentRole();
  if (apiContext.demoMode) return visible;
  return visible.filter((student) => student.teacherVisible);
}

function feedbackGroups() {
  return [...new Set([...feedbackStudents().map(studentGroupName).filter(Boolean),
    ...Object.keys(feedbackState.schedules).filter((group) => feedbackState.schedules[group].custom_group)])].sort((a, b) => {
    const left = feedbackGroupOrder(a), right = feedbackGroupOrder(b);
    return left[0] - right[0] || left[1] - right[1] || a.localeCompare(b, "ru");
  });
}

function feedbackCustomGroup(group = feedbackState.group) {
  return Boolean(feedbackState.schedules[group]?.custom_group)
    && !feedbackStudents().some((student) => studentGroupName(student) === group);
}

function feedbackGroupStudents(group = feedbackState.group) {
  return feedbackCustomGroup(group) ? (feedbackSchedule(group).members || []).map((name) => ({ name }))
    : feedbackStudents().filter((student) => studentGroupName(student) === group);
}

function feedbackRememberMessage() {
  if (!feedbackState.group || !feedbackState.rowId || !feedbackState.restored) return;
  const key = `${feedbackState.group}::${feedbackState.rowId}`;
  feedbackState.messages[key] = structuredClone(Object.fromEntries(
    ["text", "generated", "edited", "stale", "absent", "extraAbsent"].map((key) => [key, feedbackState[key]])));
  const keys = Object.keys(feedbackState.messages);
  keys.slice(0, Math.max(0, keys.length - 200)).forEach((key) => { delete feedbackState.messages[key]; });
}

function feedbackPersist() {
  try {
    let previous = {};
    try { previous = JSON.parse(localStorage.getItem(feedbackStorageKey) || "{}") || {}; } catch { /* Replace a corrupt cache. */ }
    feedbackRememberMessage();
    const workspace = feedbackState.restored ? feedbackWorkspaceSnapshot() : previous.workspace;
    localStorage.setItem(feedbackStorageKey, JSON.stringify({ schedules: feedbackState.schedules, messages: feedbackState.messages, workspace }));
    return true;
  } catch {
    showNotice("Не удалось сохранить состояние. Скопируйте текст перед закрытием.", "danger");
    return false;
  }
}

const feedbackWorkspaceKeys = ["tab", "group", "rowId", "course", "lesson", "date", "offset", "mode", "repeat", "coins", "absent", "extraAbsent", "text", "generated", "edited", "stale", "mobileResult", "editor", "editorDirty", "editorUndo", "series", "customTopic"];
const feedbackMobileLayout = window.matchMedia("(max-width: 640px)");

function feedbackContextStorageKey() {
  return `algo-max-feedback-preview-v2:${apiContext.tenantSlug || "demo"}:${apiContext.maxUserId || apiContext.demoRole || "teacher"}`;
}

function feedbackCaptureUi() {
  if (feedbackState.restoringUi || state.view !== "feedback" || !qs("#feedbackComposeForm")) return;
  feedbackState.ui = {
    ...feedbackState.ui, scrollY: window.scrollY,
    scheduleOpen: Boolean(qs(".feedback-schedule-settings")?.open),
    seriesOpen: Boolean(qs(".feedback-series-settings")?.open),
    messageSettingsOpen: qs(".feedback-message-settings")?.open ?? feedbackState.ui.messageSettingsOpen,
    weeksScroll: qs(".feedback-weeks")?.scrollLeft || 0,
    groupsScroll: qs(".feedback-group-grid")?.scrollLeft || 0,
    tableScroll: qs(".feedback-schedule-table-wrap")?.scrollTop || 0,
    tableScrollX: qs(".feedback-schedule-table-wrap")?.scrollLeft || 0,
    textScroll: qs("#feedbackText")?.scrollTop || 0,
    selectionStart: qs("#feedbackText")?.selectionStart || 0,
    selectionEnd: qs("#feedbackText")?.selectionEnd || 0,
  };
  const series = qs("#feedbackSeriesForm");
  if (series) {
    const values = new FormData(series);
    feedbackState.series = Object.fromEntries(["startDate", "firstLesson", "firstNumber", "count", "interval", "pattern"].map((key) => [key, values.get(key) ?? series.elements[key]?.value ?? ""]));
    feedbackState.series.weekdays = values.getAll("weekdays");
  }
}

function feedbackWorkspaceSnapshot() {
  return { version: 1, activeView: state.view,
    ...structuredClone(Object.fromEntries(feedbackWorkspaceKeys.map((key) => [key, feedbackState[key]]))),
    ui: structuredClone(feedbackState.ui) };
}

function feedbackRememberNavigation(view) {
  try {
    const key = feedbackContextStorageKey();
    const saved = JSON.parse(localStorage.getItem(key) || "{}");
    if (!saved.workspace) return;
    saved.workspace.activeView = view;
    localStorage.setItem(key, JSON.stringify(saved));
  } catch { /* A storage failure must not block navigation. */ }
}

function feedbackResumeNavigation() {
  if (!canAccessFeedback() || apiContext.productId || queryParam("focus") === "qr") return;
  try {
    const saved = JSON.parse(localStorage.getItem(feedbackContextStorageKey()) || "{}");
    if (saved.workspace?.activeView === "feedback") state.view = "feedback";
  } catch { /* Invalid snapshots are ignored. */ }
}

function feedbackRestoreWorkspace(saved, groups) {
  if (!saved || saved.version !== 1 || !["groups", "manual"].includes(saved.tab)) return;
  if (!Object.hasOwn(feedbackState.catalog, saved.course)) return;
  if (saved.tab === "groups") {
    if (!groups.includes(saved.group)) return;
    const row = feedbackSchedule(saved.group).rows.find((item) => item.id === saved.rowId && !item.skipped);
    if (!row) return;
    feedbackSelectGroup(saved.group, row.id);
  }
  try {
    const custom = saved.tab === "groups" && feedbackSchedule(saved.group).rows.find((row) => row.id === saved.rowId)?.lesson == null;
    const lesson = custom || saved.lesson === null ? null : feedbackInteger(saved.lesson, 1, feedbackState.catalog[saved.course].length, "Материал");
    const offset = feedbackInteger(saved.offset, -99, 999, "Номер");
    if (typeof saved.date !== "string" || (saved.date && !feedbackValidDate(saved.date))) return;
    Object.assign(feedbackState, { tab: saved.tab, group: saved.tab === "groups" ? saved.group : "",
      rowId: saved.tab === "groups" ? saved.rowId : "", course: saved.course, lesson, offset,
      date: saved.date, customTopic: custom ? feedbackSchedule(saved.group).rows.find((row) => row.id === saved.rowId).topic : "",
      coins: saved.tab === "groups" ? !feedbackCustomGroup(saved.group) : saved.coins !== false,
      mode: saved.tab === "groups" ? (feedbackCustomGroup(saved.group) ? feedbackSchedule(saved.group).mode : "group") : saved.mode,
      repeat: saved.tab === "groups" && Boolean(feedbackState.repeat), absent: Array.isArray(saved.absent) ? saved.absent.filter((name) => typeof name === "string").slice(0, 100) : [],
      extraAbsent: typeof saved.extraAbsent === "string" ? saved.extraAbsent.slice(0, 2000) : "",
      text: typeof saved.text === "string" ? saved.text.slice(0, 20000) : "",
      edited: Boolean(saved.edited), stale: Boolean(saved.stale), mobileResult: Boolean(saved.mobileResult && saved.text) });
    if (saved.generated) {
      feedbackValidateMessage(saved.generated, feedbackState.catalog);
      feedbackState.generated = structuredClone(saved.generated);
      if (saved.generated.mode !== feedbackState.mode || saved.generated.coins !== feedbackState.coins
        || saved.generated.repeat !== feedbackState.repeat) {
        if (feedbackState.edited) feedbackState.stale = true;
        else feedbackGenerate();
      }
    }
    if (saved.tab === "groups" && saved.editorDirty && Object.hasOwn(feedbackState.catalog, saved.editor?.course)
      && Array.isArray(saved.editor.rows) && saved.editor.rows.length > 0 && saved.editor.rows.length <= 100
      && saved.editor.rows.every((row) => row && typeof row.id === "string" && typeof row.date === "string" && (row.date === "" || feedbackValidDate(row.date)))) {
      feedbackState.editor = structuredClone(saved.editor); feedbackState.editorDirty = true;
      feedbackState.editorUndo = saved.editorUndo ? structuredClone(saved.editorUndo) : null;
    }
    feedbackState.series = saved.series && typeof saved.series === "object" ? structuredClone(saved.series) : null;
    const ui = saved.ui || {};
    feedbackState.ui = Object.fromEntries(["scrollY", "weeksScroll", "groupsScroll", "tableScroll", "tableScrollX", "textScroll", "selectionStart", "selectionEnd"].map((key) => [key, Math.max(0, Math.min(Number(ui[key]) || 0, 1000000))]));
    Object.assign(feedbackState.ui, {
      scheduleOpen: Boolean(ui.scheduleOpen),
      seriesOpen: Boolean(ui.seriesOpen),
      messageSettingsOpen: Boolean(ui.messageSettingsOpen),
    });
    feedbackState.restoringUi = true;
  } catch { /* A stale course or malformed snapshot cannot prevent opening feedback. */ }
}

function feedbackRestoreUi() {
  const ui = feedbackState.ui;
  if (qs(".feedback-schedule-settings")) qs(".feedback-schedule-settings").open = Boolean(ui.scheduleOpen);
  if (qs(".feedback-series-settings")) qs(".feedback-series-settings").open = Boolean(ui.seriesOpen);
  if (qs(".feedback-message-settings")) qs(".feedback-message-settings").open = Boolean(ui.messageSettingsOpen);
  const series = qs("#feedbackSeriesForm");
  if (series && feedbackState.series) {
    for (const key of ["startDate", "firstLesson", "firstNumber", "count", "interval", "pattern"]) {
      if (series.elements[key] && feedbackState.series[key] !== null) series.elements[key].value = String(feedbackState.series[key] ?? "");
    }
    qsa('#feedbackSeriesForm [name="weekdays"]').forEach((input) => { input.checked = (feedbackState.series.weekdays || []).includes(input.value); });
  }
  feedbackUpdateSeriesControls();
  const groups = qs(".feedback-group-grid"); if (groups) groups.scrollLeft = ui.groupsScroll || 0;
  const table = qs(".feedback-schedule-table-wrap");
  if (table) { table.scrollTop = ui.tableScroll || 0; table.scrollLeft = ui.tableScrollX || 0; }
  const text = qs("#feedbackText");
  if (text) { text.scrollTop = ui.textScroll || 0; text.setSelectionRange(ui.selectionStart || 0, ui.selectionEnd || 0); }
  if (feedbackState.restoringUi) {
    const weeks = qs(".feedback-weeks"); if (weeks) weeks.scrollLeft = ui.weeksScroll || 0;

    requestAnimationFrame(() => { window.scrollTo(0, ui.scrollY || 0); feedbackState.restoringUi = false; });
  }
}

function feedbackGenerate() {
  feedbackState.text = feedbackBuildText();
  feedbackState.generated = structuredClone(Object.fromEntries(["group", "rowId", "course", "lesson", "date", "offset", "mode", "repeat", "coins", "absent", "extraAbsent", "customTopic"].map((key) => [key, feedbackState[key]])));
  feedbackState.edited = false; feedbackState.stale = false;
}

async function feedbackScheduleRequest(payload = null, tenantSlug = apiContext.tenantSlug) {
  const response = await apiFetch(apiUrl("/api/v1/miniapp/feedback/schedules", {
    tenant_slug: tenantSlug,
  }), payload ? { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) } : {});
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "Не удалось сохранить расписание на сервере");
    error.status = response.status; throw error;
  }
  return data;
}

async function feedbackLoadServerSchedules() {
  if (apiContext.demoMode) return;
  const tenant = apiContext.tenantSlug;
  const groups = feedbackGroups();
  const local = Object.fromEntries(groups.map((group) => [group, structuredClone(feedbackSchedule(group))]));
  let remote = await feedbackScheduleRequest(null, tenant);
  if (tenant !== apiContext.tenantSlug) throw new Error("Школа изменилась. Откройте вкладку заново.");
  for (const group of groups) {
    if (!Object.hasOwn(remote.schedules, group)) {
      const schedule = local[group];
      if (!schedule.course || !schedule.rows.length) continue;
      try {
        const saved = await feedbackScheduleRequest({ group_name: group, revision: 0, schedule }, tenant);
        remote.schedules[group] = saved;
      } catch (error) {
        if (error.status !== 409) throw error;
        remote = await feedbackScheduleRequest(null, tenant);
        if (!Object.hasOwn(remote.schedules, group)) throw error;
      }
    }
    if (tenant !== apiContext.tenantSlug) throw new Error("Школа изменилась. Откройте вкладку заново.");
  }
  for (const [group, entry] of Object.entries(remote.schedules)) {
    if (!entry.schedule.custom_group) entry.schedule.mode = "group";
    feedbackValidateSchedule(entry.schedule, feedbackState.catalog);
    feedbackState.schedules[group] = entry.schedule;
    feedbackState.serverVersions[group] = entry.revision;
  }
  feedbackPersist();
}

async function feedbackSaveSchedule(group, schedule) {
  if (apiContext.demoMode) return schedule;
  const context = feedbackState.contextKey;
  const tenant = apiContext.tenantSlug;
  const saved = await feedbackScheduleRequest({ group_name: group,
    revision: feedbackState.serverVersions[group] || 0, schedule }, tenant);
  if (context !== feedbackState.contextKey || tenant !== apiContext.tenantSlug) {
    throw new Error("Расписание сохранено в прежней школе. Откройте вкладку выбранной школы заново.");
  }
  feedbackState.serverVersions[group] = saved.revision;
  return saved.schedule;
}

function feedbackSchedule(group) {
  if (!Object.hasOwn(feedbackState.schedules, group)) {
    const student = feedbackStudents().find((item) => studentGroupName(item) === group);
    const course = feedbackResolveCourse(student?.course || (apiContext.demoMode ? "Питон Старт 1-й год" : ""), feedbackState.catalog);
    if (!course) {
      feedbackState.schedules[group] = { course: "", mode: "group", rows: [] };
      return feedbackState.schedules[group];
    }
    const today = feedbackToday();
    const day = feedbackGroupOrder(group)[0];
    const weekday = day < 7 ? (day + 1) % 7 : new Date(`${today}T12:00:00Z`).getUTCDay();
    const lastDate = feedbackShiftDate(today, -((new Date(`${today}T12:00:00Z`).getUTCDay() - weekday + 7) % 7));
    feedbackState.schedules[group] = { course, mode: "group", cadence: { kind: "interval", interval: 7 }, rows: feedbackSeries(course,
      lastDate, 1, 1, feedbackState.catalog[course].length, 7, feedbackState.catalog) };
  }
  return feedbackState.schedules[group];
}

function feedbackSelectGroup(group, rowId = "") {
  feedbackRememberMessage();
  const schedule = feedbackSchedule(group);
  const rows = schedule.rows;
  const row = rows.find((item) => item.id === rowId && !item.skipped)
    || feedbackCurrentRow(schedule, feedbackToday());
  const custom = feedbackCustomGroup(group);
  Object.assign(feedbackState, {
    group, rowId: row?.id || "", course: schedule.course, lesson: row?.lesson == null ? null : Number(row.lesson), date: row?.date || feedbackToday(),
    customTopic: row?.lesson == null ? row?.topic || "" : "",
    offset: Number(row?.number || 1) - Number(row?.lesson), mode: custom ? schedule.mode : "group", absent: [], extraAbsent: "",
    repeat: row?.repeat || false, coins: !custom, text: "", generated: null, edited: false, stale: false, mobileResult: false,
    editor: structuredClone(schedule), editorDirty: false, editorUndo: null, series: null,
  });
  const cached = feedbackState.messages[`${group}::${row?.id}`];
  if (cached && typeof cached.text === "string") {
    Object.assign(feedbackState, {
      text: cached.text.slice(0, 20000), generated: cached.generated ? structuredClone(cached.generated) : null,
      edited: cached.edited === true, stale: cached.stale === true,
      absent: feedbackUniqueNames(Array.isArray(cached.absent) ? cached.absent : []),
      extraAbsent: typeof cached.extraAbsent === "string" ? cached.extraAbsent.slice(0, 2000) : "",
    });
    const signature = (value) => JSON.stringify([value.course, value.lesson, value.date, value.offset, value.mode, value.repeat, value.coins]);
    if (cached.generated && signature(cached.generated) !== signature(feedbackState)) {
      if (cached.edited) feedbackState.stale = true;
      else if (row) feedbackGenerate();
    }
    if (row && !cached.generated && !cached.edited && !cached.text.trim()) feedbackGenerate();
  } else if (row) feedbackGenerate();
}

async function renderFeedback() {
  if (!canAccessFeedback()) return;
  const key = feedbackContextStorageKey();
  if (feedbackState.contextKey !== key) {
    const legacy = feedbackState.contextKey ? "" : feedbackStorageKey;
    feedbackStorageKey = key;
    Object.assign(feedbackState, { contextKey: key, legacyStorageKey: legacy, catalog: null,
      schedules: Object.create(null), serverVersions: Object.create(null), messages: Object.create(null),
      group: "", rowId: "", text: "", generated: null, edited: false, mobileResult: false,
      editor: null, customTopic: "", editorDirty: false, editorUndo: null, restored: false, ui: {}, series: null, restoringUi: false, tab: "groups" });
  }
  const root = qs("#feedbackWorkspace");
  if (!root) return;
  if (!feedbackState.catalog) {
    if (feedbackState.loading) return;
    feedbackState.loading = true;
    root.innerHTML = '<div class="empty-state compact-empty">Загружаем материалы курсов…</div>';
    try {
      const response = await apiFetch(apiUrl("/api/v1/miniapp/feedback/catalog"));
      if (!response.ok) throw new Error("Не удалось загрузить материалы курсов");
      const raw = await response.json();
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("Материалы курсов повреждены");
      const courses = Object.entries(raw).filter(([, lessons]) => Array.isArray(lessons) && lessons.length
        && lessons.every((item) => item && typeof item.title === "string" && typeof item.educational_results === "string"));
      if (!courses.length) throw new Error("В каталоге нет доступных уроков");
      feedbackState.catalog = Object.fromEntries(courses);
      feedbackState.course = courses[0][0];
      let saved = {};
      let recovered = false;
      try {
        const current = localStorage.getItem(feedbackStorageKey) || (feedbackState.legacyStorageKey ? localStorage.getItem(feedbackState.legacyStorageKey) : null);
        const legacy = !current && apiContext.demoRole === "teacher" ? localStorage.getItem("algo-max-feedback-preview-v1") : null;
        saved = JSON.parse(current || legacy || "{}");
      } catch { recovered = true; }
      const storedGroups = [...new Set([...feedbackStudents().map(studentGroupName).filter(Boolean),
        ...Object.keys(saved.schedules || {}).filter((group) => saved.schedules[group]?.custom_group === true)])];
      const restored = feedbackRestore(saved, feedbackState.catalog, storedGroups);
      feedbackState.schedules = restored.schedules;
      if (saved.messages && typeof saved.messages === "object" && !Array.isArray(saved.messages)) {
        feedbackState.messages = Object.assign(Object.create(null), saved.messages);
      }
      await feedbackLoadServerSchedules();
      if (apiContext.demoMode) feedbackPersist();
      feedbackRestoreWorkspace(saved.workspace, feedbackGroups());
      feedbackState.restored = true; feedbackState.error = "";
      if (recovered || restored.recovered) showNotice("Повреждённые записи пропущены. Остальные настройки расписания сохранены.", "danger");
    } catch (error) {
      feedbackState.catalog = null;
      feedbackState.error = error.message;
      root.innerHTML = `<div class="empty-state compact-empty"><span>${escapeHtml(error.message)}</span>
        <button class="secondary-action" data-feedback-retry>Попробовать ещё раз</button></div>`;
      return;
    } finally { feedbackState.loading = false; }
  }
  if (!["teacher", "admin"].includes(state.role)) return;
  const groups = feedbackGroups();
  feedbackCaptureUi();
  if (feedbackState.tab === "groups" && !groups.includes(feedbackState.group)) {
    if (groups[0]) feedbackSelectGroup(groups[0]);
  }
  const compact = feedbackMobileLayout.matches;
  const byGroup = feedbackState.tab === "groups";
  const nextGroup = byGroup ? groups[groups.indexOf(feedbackState.group) + 1] : "";
  root.innerHTML = `
    <div class="feedback-tabs" role="tablist" aria-label="Обратная связь">
      ${[["groups", "По группам", "users"], ["manual", "Создать вручную", "square-pen"]]
        .map(([tab, label, icon]) => `<button id="feedbackTab-${tab}" type="button" role="tab" aria-controls="feedbackTabPanel" aria-selected="${feedbackState.tab === tab}" tabindex="${feedbackState.tab === tab ? 0 : -1}"
          class="${feedbackState.tab === tab ? "is-active" : ""}" data-feedback-tab="${tab}">
          <i data-lucide="${icon}"></i>${label}</button>`).join("")}
    </div>
    <div id="feedbackTabPanel" role="tabpanel" aria-labelledby="feedbackTab-${feedbackState.tab}">
      ${byGroup ? feedbackGroupMarkup(groups) : ""}
      <div class="feedback-workspace-grid ${feedbackState.mobileResult ? "has-mobile-result" : ""}">
        <form id="feedbackComposeForm" class="feedback-compose-card" novalidate>
          <div class="feedback-card-heading"><span class="feedback-step">1</span><div><h2>Настройки</h2></div></div>
          ${feedbackFormMarkup(compact && byGroup)}
          <button class="primary-action feedback-generate" type="submit" ${!feedbackState.course || (feedbackState.tab === "groups" && !feedbackState.group) ? "hidden disabled" : ""}><i data-lucide="sparkles"></i>${feedbackState.lesson === null ? "Подготовить шаблон" : "Подготовить сообщение"}</button>
        </form>
        <section class="feedback-output-card" aria-label="Обратная связь">
          <div class="feedback-card-heading"><span class="feedback-step">2</span><div><h2>Обратная связь</h2></div></div>
          <div class="feedback-output-meta" id="feedbackOutputMeta" ${feedbackState.generated ? "" : "hidden"}>${feedbackOutputMeta()}</div>
          <p class="feedback-stale-note" ${feedbackState.stale ? "" : "hidden"}>Параметры изменены. Обновите сообщение.</p>
          <label class="feedback-editor-label" for="feedbackText">Текст сообщения</label>
          <textarea id="feedbackText" class="feedback-text" maxlength="20000" placeholder="Сообщение о занятии" ${feedbackState.generated || (feedbackState.rowId && feedbackState.lesson === null) ? "" : "disabled"}>${escapeHtml(feedbackState.text)}</textarea>
          <div class="feedback-output-actions">
            <button class="primary-action" data-feedback-copy type="button" ${feedbackState.text.trim() && !feedbackState.stale ? "" : "disabled"}><i data-lucide="copy"></i>Скопировать</button>
            <button class="secondary-action feedback-mobile-action" data-feedback-new type="button">Сформировать новое</button>
            ${nextGroup ? `<button class="secondary-action feedback-mobile-action" data-feedback-group="${escapeHtml(nextGroup)}" type="button">Следующая группа <i data-lucide="arrow-right"></i></button>` : ""}
          </div>
        </section>
      </div>
    </div>${feedbackGroupDialogMarkup()}`;
  refreshIcons();
  feedbackRestoreUi();
  const weeks = qs(".feedback-weeks");
  const selected = weeks?.querySelector(".is-active");
  if (!feedbackState.restoringUi && weeks && selected) weeks.scrollLeft = selected.offsetLeft - weeks.offsetLeft - (weeks.clientWidth - selected.offsetWidth) / 2;
  feedbackPersist();
}

function feedbackOutputMeta() {
  const meta = feedbackState.generated;
  return meta ? `<span class="feedback-ready-dot"></span>Урок ${meta.lesson + meta.offset} · ${feedbackDateLabel(meta.date)}`
    : "";
}

function feedbackGroupMarkup(groups) {
  const toolbar = `<div class="feedback-group-toolbar"><span>Мои группы</span><button class="secondary-action" type="button" data-feedback-add-group><i data-lucide="plus"></i>Добавить группу</button></div>`;
  if (!groups.length) return `${toolbar}<div class="empty-state compact-empty">Добавьте свою группу или выберите «Создать вручную».</div>`;
  const schedule = feedbackSchedule(feedbackState.group);
  const rows = schedule.rows.filter((row) => !row.skipped);
  const mobileGroups = `<div class="feedback-mobile-groups">
    <label for="feedbackGroupSelect">Мои группы</label>
    <select id="feedbackGroupSelect">
      ${groups.map((group) => `<option value="${escapeHtml(group)}" ${group === feedbackState.group ? "selected" : ""}>${escapeHtml(group)}</option>`).join("")}
    </select>
    ${schedule.course ? `<button class="icon-button" type="button" data-feedback-schedule-toggle aria-controls="feedbackScheduleSettings" aria-expanded="${Boolean(feedbackState.ui.scheduleOpen)}" aria-label="Редактировать расписание" title="Редактировать расписание"><i data-lucide="calendar-days"></i></button>` : ""}
    <button class="icon-button" type="button" data-feedback-add-group aria-label="Добавить группу" title="Добавить группу"><i data-lucide="plus"></i></button>
  </div>`;
  const grid = `${mobileGroups}${toolbar}<div class="feedback-group-grid">${groups.map((group) => {
    const config = feedbackSchedule(group);
    const count = feedbackGroupStudents(group).length;
    return `<button type="button" class="feedback-group-card ${group === feedbackState.group ? "is-active" : ""}" data-feedback-group="${escapeHtml(group)}">
      <span class="feedback-group-icon"><i data-lucide="${feedbackCustomGroup(group) ? "user-plus" : "users"}"></i></span><span><strong>${escapeHtml(group)}</strong><small>${escapeHtml(config.course || "Курс не выбран")} · учеников: ${count}${feedbackCustomGroup(group) ? " · Своя группа" : ""}</small></span><i data-lucide="chevron-right"></i></button>`;
  }).join("")}</div>`;
  if (!schedule.course) return `${grid}<form id="feedbackAssignCourseForm" class="feedback-assign-course">
    <label>Курс группы<select name="course" required>${feedbackCourseOptions("")}</select></label>
    <label>Дата первого занятия<input name="firstDate" type="date" value="${feedbackToday()}" required min="2000-01-01" max="2100-12-31"></label>
    <button class="primary-action" type="submit">Назначить курс</button></form>`;
  const selected = rows.find((row) => row.id === feedbackState.rowId) || rows[0];
  const lessonTopic = (row) => `${feedbackRowTopic(schedule.course, row)}${row.repeat ? " (повтор)" : ""}`;
  return `${grid}
    ${feedbackScheduleSettingsMarkup()}
    <div class="feedback-week-heading"><h2>Занятия группы</h2><button class="text-action" type="button" data-feedback-current>К актуальному</button></div>
    <div class="feedback-lesson-picker">
      <div class="feedback-lesson-field">
        <div class="feedback-lesson-label" aria-hidden="true">
          ${selected ? `<span class="feedback-lesson-number">№${escapeHtml(selected.number)} ·</span>
            <span class="feedback-lesson-topic-value">${escapeHtml(lessonTopic(selected))}</span>` : "Нет занятий"}
        </div>
        <i data-lucide="chevron-down" aria-hidden="true"></i>
        <select id="feedbackActiveLesson" aria-label="Занятие" ${selected ? "" : "disabled"}>
          ${selected ? rows.map((row) => `<option value="${escapeHtml(row.id)}" ${row.id === selected.id ? "selected" : ""}>${escapeHtml(`№${row.number} · ${lessonTopic(row)}`)}</option>`).join("") : "<option>Нет занятий</option>"}
        </select>
      </div>
      ${selected ? `<p class="feedback-lesson-date">${escapeHtml(feedbackDateLabel(selected.date))}</p>` : ""}
    </div>
    <div class="feedback-weeks">${rows.map((row) => {
      return `<button type="button" data-feedback-row="${escapeHtml(row.id)}" class="${row.id === feedbackState.rowId ? "is-active" : ""} ${row.skipped ? "is-skipped" : ""}">
        <small>${feedbackDateLabel(row.date)}</small><strong>Занятие ${row.number}</strong>
        <span class="feedback-lesson-topic">${escapeHtml(feedbackRowTopic(schedule.course, row))}</span>
        ${row.repeat ? '<span class="feedback-repeat-badge">Повторение</span>' : ""}
        </button>`;
    }).join("")}</div>`;
}

function feedbackScheduleSettingsMarkup() {
  return `<details id="feedbackScheduleSettings" class="feedback-schedule-settings"><summary><i data-lucide="calendar-days"></i><span>Редактировать расписание</span><i class="feedback-settings-chevron" data-lucide="chevron-down"></i></summary>
      <div id="feedbackScheduleEditor">${feedbackScheduleEditorMarkup()}</div>
    </details>`;
}

function feedbackCourseOptions(selected) {
  return `${!selected ? '<option value="" selected disabled>Выберите курс</option>' : ""}${Object.keys(feedbackState.catalog).map((course) => `<option value="${escapeHtml(course)}" ${course === selected ? "selected" : ""}>${escapeHtml(course)}</option>`).join("")}`;
}

function feedbackModeOptions(mode) {
  return [["online", "Онлайн-группа"], ["individual", "Индивидуальные занятия"], ["group", "Очная группа"]]
    .map(([value, label]) => `<option value="${value}" ${mode === value ? "selected" : ""}>${label}</option>`).join("");
}

function feedbackGroupDialogMarkup() {
  return `<dialog id="feedbackGroupDialog" class="feedback-repeat-dialog feedback-group-dialog"><form id="feedbackGroupForm">
    <h3>Своя группа</h3><label>Название<input name="name" maxlength="200" required placeholder="Например: Онлайн Python, пн 18:00"></label>
    <label>Курс<select name="course" required>${feedbackCourseOptions("")}</select></label>
    <label>Формат<select name="mode">${feedbackModeOptions("online")}</select></label>
    <label>Дата первого занятия<input name="firstDate" type="date" min="2000-01-01" max="2100-12-31" value="${feedbackToday()}" required></label>
    <label>Ученики<textarea name="members" maxlength="12000" rows="3" placeholder="Имя и фамилия — каждый ученик с новой строки"></textarea></label>
    <div class="feedback-schedule-actions"><button type="button" class="secondary-action" data-feedback-close-group>Отмена</button><button type="submit" class="primary-action">Добавить группу</button></div>
  </form></dialog>`;
}

function feedbackLessonOptions(course, selected) {
  const lessons = feedbackState.catalog[course] || [];
  const invalid = selected == null || !Number.isInteger(Number(selected)) || Number(selected) < 1 || Number(selected) > lessons.length;
  return `<option value="" ${invalid ? "selected" : ""}>Без темы</option>${lessons.map((lesson, index) => `<option value="${index + 1}" ${index + 1 === Number(selected) ? "selected" : ""}>${escapeHtml(lesson.title)}${lesson.topic ? ` — ${escapeHtml(lesson.topic)}` : ""}</option>`).join("")}`;
}

function feedbackLessonTopic(course, lesson) {
  const material = feedbackState.catalog[course]?.[Number(lesson) - 1];
  return material?.topic || material?.title || "Материал занятия";
}

function feedbackRowTopic(course, row) {
  return row.lesson == null ? row.topic || "Без темы" : feedbackLessonTopic(course, row.lesson);
}

function feedbackScheduleEditorMarkup() {
  const editor = feedbackState.editor || structuredClone(feedbackSchedule(feedbackState.group));
  const cadence = feedbackCadence(editor);
  feedbackState.editor = editor;
  return `<form id="feedbackScheduleForm">
      <div class="feedback-schedule-header ${feedbackCustomGroup() ? "has-format" : ""}"><label>Курс группы<select name="course">${feedbackCourseOptions(editor.course)}</select></label>
        <label class="feedback-first-date">Дата первого занятия<input name="firstDate" type="date" min="2000-01-01" max="2100-12-31" value="${editor.rows.find((row) => !row.skipped)?.date || feedbackToday()}" required></label>
        ${feedbackCustomGroup() ? `<label>Формат<select name="mode">${feedbackModeOptions(editor.mode)}</select></label>` : ""}</div>
      ${feedbackCustomGroup() ? `<label class="feedback-group-members">Ученики<textarea name="members" maxlength="12000" rows="3">${escapeHtml((editor.members || []).join("\n"))}</textarea></label>` : ""}
      <div class="feedback-schedule-table-wrap"><table class="feedback-schedule-table"><thead><tr><th scope="col">№ занятия</th><th scope="col">Дата</th><th scope="col">Материал курса</th><th scope="col">Повторение</th><th scope="col">Выключено</th><th scope="col"><span class="feedback-editor-label">Действия</span></th></tr></thead>
      <tbody>${editor.rows.map((row) => `<tr class="${row.skipped ? "feedback-disabled-row" : ""}" data-feedback-schedule-row="${escapeHtml(row.id)}">
        <td data-label="№ занятия"><input name="number" type="number" min="1" max="999" step="1" value="${escapeHtml(row.number)}" ${row.skipped ? 'disabled title="Выключенное занятие не имеет номера в календаре"' : ""} required aria-label="Номер занятия"></td>
        <td data-label="Дата"><input name="date" type="date" min="2000-01-01" max="2100-12-31" value="${escapeHtml(row.date)}" required aria-label="Дата занятия ${escapeHtml(row.number)}"></td>
        <td data-label="Тема"><select name="lesson" aria-label="Материал занятия ${escapeHtml(row.number)}">${feedbackLessonOptions(editor.course, row.lesson)}</select>${row.lesson == null ? `<input name="topic" maxlength="200" placeholder="Название темы (необязательно)" value="${escapeHtml(row.topic || "")}" aria-label="Тема занятия ${escapeHtml(row.number)}">` : ""}</td>
        <td class="feedback-row-kind">${row.skipped || row.lesson == null ? "" : row.repeat ? '<span class="feedback-repeat-badge">Повторение</span>' : '<span class="feedback-new-material">Новая тема</span>'}</td>
        <td class="feedback-row-enabled"><input name="skipped" type="checkbox" ${row.skipped ? "checked" : ""} aria-label="Выключить занятие ${escapeHtml(row.number)}"></td>
        <td class="feedback-row-delete"><button class="icon-button" type="button" data-feedback-remove-row="${escapeHtml(row.id)}" aria-label="Удалить занятие ${escapeHtml(row.number)}"><i data-lucide="trash-2"></i></button></td></tr>`).join("")}</tbody></table></div>
      <div class="feedback-schedule-actions"><button class="secondary-action" type="button" data-feedback-add-row ${editor.rows.some((row) => !row.skipped && row.lesson != null) ? "" : "disabled"}><i data-lucide="copy-plus"></i>Добавить повтор</button>
        <button class="secondary-action" type="button" data-feedback-add-custom><i data-lucide="plus"></i>Добавить занятие</button>
        <button class="secondary-action" type="button" data-feedback-undo ${feedbackState.editorUndo ? "" : "disabled"}><i data-lucide="undo-2"></i>Отменить изменение</button>
        <button class="primary-action" type="submit">Сохранить расписание</button></div>
    </form>
    <dialog id="feedbackRepeatDialog" class="feedback-repeat-dialog">
      <form id="feedbackRepeatForm"><h3>Добавить повторение</h3>
        <label>Номер повторяемого занятия<select name="repeatRow" required>${editor.rows.filter((row) => !row.skipped && row.lesson != null).map((row) => `<option value="${escapeHtml(row.id)}">№${row.number} — ${escapeHtml(feedbackRowTopic(editor.course, row))}</option>`).join("")}</select></label>
        <div class="feedback-schedule-actions"><button type="button" class="secondary-action" data-feedback-close-repeat>Отмена</button><button type="submit" class="primary-action">Добавить повторение</button></div>
      </form>
    </dialog>
    <details class="feedback-series-settings"><summary>Заполнить даты</summary>
      <form id="feedbackSeriesForm"><label>Первая дата<input name="startDate" type="date" min="2000-01-01" max="2100-12-31" value="${editor.rows[0]?.date || feedbackToday()}" required></label>
        <label>Первый материал<input name="firstLesson" type="number" min="1" max="${feedbackState.catalog[editor.course].length}" value="1" required></label>
        <label>Первый номер<input name="firstNumber" type="number" min="1" max="999" value="1" required></label>
        <label>Количество занятий<input name="count" type="number" min="1" max="${feedbackState.catalog[editor.course].length}" value="${feedbackState.catalog[editor.course].length}" required></label>
        <label>Как идут занятия<select name="pattern"><option value="interval" ${cadence.kind === "interval" ? "selected" : ""}>По интервалу</option><option value="weekdays" ${cadence.kind === "weekdays" ? "selected" : ""}>По дням недели</option></select></label>
        <label data-feedback-interval>Интервал, дней<input name="interval" type="number" min="1" max="60" value="${cadence.interval || 7}" required></label>
        <fieldset class="feedback-weekdays" data-feedback-weekdays hidden><legend>Дни занятий</legend>${[[1,"Пн"],[2,"Вт"],[3,"Ср"],[4,"Чт"],[5,"Пт"],[6,"Сб"],[0,"Вс"]].map(([day,label]) => `<label><input type="checkbox" name="weekdays" value="${day}" ${cadence.weekdays?.includes(day) ? "checked" : ""}><span>${label}</span></label>`).join("")}</fieldset>
        <output class="feedback-series-preview" aria-live="polite"></output>
        <button class="secondary-action" type="submit">Заполнить таблицу</button></form>
    </details>`;
}

function feedbackCaptureSchedule() {
  const form = qs("#feedbackScheduleForm");
  if (!form) return feedbackState.editor;
  return feedbackMarkRepeats({ ...feedbackState.editor, course: form.elements.course.value,
    mode: feedbackCustomGroup() ? form.elements.mode.value : "group",
    members: feedbackCustomGroup() ? feedbackUniqueNames(form.elements.members.value.split(/[,;\n]/)) : [],
    rows: [...form.querySelectorAll("[data-feedback-schedule-row]")].map((row) => ({
      id: row.dataset.feedbackScheduleRow, number: Number(row.querySelector('[name="number"]').value),
      date: row.querySelector('[name="date"]').value, lesson: row.querySelector('[name="lesson"]').value === "" ? null : Number(row.querySelector('[name="lesson"]').value),
      ...(row.querySelector('[name="lesson"]').value === "" ? { topic: row.querySelector('[name="topic"]')?.value || "" } : {}),
      repeat: false, skipped: row.querySelector('[name="skipped"]').checked,
    })) });
}

function feedbackRedrawEditor() {
  qs("#feedbackScheduleEditor").innerHTML = feedbackScheduleEditorMarkup();
  feedbackRestoreUi();
  refreshIcons();
  feedbackPersist();
}

function feedbackFormMarkup(compact = false) {
  if (!feedbackState.course || (feedbackState.tab === "groups" && !feedbackState.group)) return "";
  const lesson = feedbackState.catalog[feedbackState.course]?.[feedbackState.lesson - 1];
  const groupStudents = feedbackState.group ? feedbackGroupStudents() : [];
  const details = `<label>Курс<select name="course" id="feedbackCourse">${feedbackCourseOptions(feedbackState.course)}</select></label>
    <div class="feedback-fields-two"><label>Материал курса<select name="lesson" id="feedbackLesson">${feedbackLessonOptions(feedbackState.course, feedbackState.lesson)}</select></label>
      <label>Дата занятия<input type="date" name="date" min="2000-01-01" max="2100-12-31" value="${feedbackState.date}" required></label></div>
    ${lesson ? `<div class="feedback-material"><span><i data-lucide="book-open"></i>Из материалов курса</span><p>${escapeHtml((lesson.educational_results || "").slice(0, 200))}${(lesson.educational_results || "").length > 200 ? "…" : ""}</p></div>` : ""}`;
  const attendance = `<div class="feedback-attendance"><h3>Кого не было на занятии?</h3>
      <div class="feedback-student-chips">${groupStudents.map((student) => `<label><input type="checkbox" name="absent" value="${escapeHtml(student.name)}" ${feedbackState.absent.includes(student.name) ? "checked" : ""}><span>${escapeHtml(student.name)}<i data-lucide="check"></i></span></label>`).join("")}</div>
      <label class="feedback-add-names">${groupStudents.length ? "Другие имена" : "Отсутствующие ученики"}<input name="extraAbsent" maxlength="2000" value="${escapeHtml(feedbackState.extraAbsent)}" placeholder="Имена через запятую"></label></div>`;
  return `${compact ? `${attendance}<details class="feedback-message-settings"><summary>Курс, тема и дата</summary>${details}</details>` : `${details}${attendance}`}
    ${feedbackState.repeat ? '<p class="feedback-repeat-note"><span class="feedback-repeat-badge">Повторение</span></p>' : ""}
    ${feedbackState.tab === "manual" ? `<label class="feedback-checkbox"><input type="checkbox" name="coins" ${feedbackState.coins ? "checked" : ""}><span><strong>Астрокоины</strong></span></label>` : ""}
    `;
}

function feedbackReadForm(validate = false) {
  const form = qs("#feedbackComposeForm");
  if (!form) return false;
  if (validate && !form.checkValidity()) {
    form.reportValidity(); return false;
  }
  const values = new FormData(form);
  if (!feedbackState.course) return false;
  const lesson = values.get("lesson") === "" ? null : Number(values.get("lesson"));
  const row = feedbackState.group ? feedbackSchedule(feedbackState.group).rows.find((item) => item.id === feedbackState.rowId) : null;
  const number = row ? row.number : Number(feedbackState.lesson) + feedbackState.offset;
  const offset = row || lesson === null || feedbackState.lesson === null ? number - Number(lesson) : feedbackState.offset;
  Object.assign(feedbackState, { course: values.get("course"), lesson, date: values.get("date"),
    offset, customTopic: lesson === null ? row?.topic || "" : "", mode: feedbackState.group ? (feedbackCustomGroup() ? feedbackSchedule(feedbackState.group).mode : "group") : (values.has("coins") ? "group" : "online"), repeat: lesson !== null && Boolean(row?.repeat), coins: feedbackState.group ? !feedbackCustomGroup() : values.has("coins"),
    absent: values.getAll("absent"), extraAbsent: values.get("extraAbsent").trim() });
  return true;
}

function feedbackCoinText(message) {
  if (!message.coins) return "";
  const number = Number(message.lesson) + Number(message.offset);
  const date = message.date.split("-").reverse().join(".");
  return `Начислены астрокоины за урок №${String(number).padStart(2, "0")} от ${date}.\n\nБаланс астрокоинов и магазин — в Алгоботе MAX:\nhttps://max.ru/id525601030904_3_bot`;
}

function feedbackUpdateCoins() {
  const message = feedbackState.generated;
  if (!message || message.coins === feedbackState.coins) return;
  const before = feedbackCoinText(message);
  const after = feedbackCoinText({ ...message, coins: feedbackState.coins });
  if (before && !feedbackState.text.includes(before)) {
    feedbackState.stale = true;
    return;
  }
  if (before) feedbackState.text = after ? feedbackState.text.replace(before, after)
    : feedbackState.text.replace(`\n\n${before}`, "").replace(before, "");
  else {
    const footer = "На онлайн-платформе «Алгоритмика»";
    const index = feedbackState.text.indexOf(footer);
    feedbackState.text = index < 0 ? `${feedbackState.text}\n\n${after}`
      : `${feedbackState.text.slice(0, index)}${after}\n\n${feedbackState.text.slice(index)}`;
  }
  const beforeAbsent = feedbackAbsentText(message);
  const afterAbsent = feedbackAbsentText({ ...message, mode: feedbackState.mode });
  if (beforeAbsent !== afterAbsent) {
    if (feedbackState.text.includes(beforeAbsent)) feedbackState.text = feedbackState.text.replace(beforeAbsent, afterAbsent);
    else feedbackState.stale = true;
  }
  message.coins = feedbackState.coins; message.mode = feedbackState.mode;
  qs("#feedbackText").value = feedbackState.text;
}

function feedbackAbsentText(message) {
  const names = feedbackUniqueNames([...message.absent, ...message.extraAbsent.split(/[,;\n]/)]);
  const absentNames = names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} и ${names.at(-1)}`;
  return names.length ? message.mode !== "group"
    ? `${absentNames}, свяжитесь с преподавателем, чтобы договориться об отработке пропущенного занятия.`
    : `${absentNames}, ждем на отработке за 30 минут до начала следующего занятия.` : "";
}

function feedbackUpdateAttendance() {
  const message = feedbackState.generated;
  if (!message) return;
  const before = feedbackAbsentText(message), after = feedbackAbsentText(feedbackState);
  if (before !== after) {
    if (before && feedbackState.text.includes(before)) feedbackState.text = feedbackState.text.replace(before, after);
    else if (before) feedbackState.stale = true;
    else if (after) {
      const footer = "На онлайн-платформе «Алгоритмика»";
      const index = feedbackState.text.indexOf(footer);
      feedbackState.text = index < 0 ? `${feedbackState.text}\n\n${after}`
        : `${feedbackState.text.slice(0, index)}${after}\n\n${feedbackState.text.slice(index)}`;
    }
  }
  message.absent = [...feedbackState.absent]; message.extraAbsent = feedbackState.extraAbsent;
  qs("#feedbackText").value = feedbackState.text;
}

function feedbackBuildText() {
  const { number } = feedbackValidateMessage(feedbackState, feedbackState.catalog);
  const lesson = feedbackState.catalog[feedbackState.course][feedbackState.lesson - 1];
  const formattedDate = feedbackState.date.split("-").reverse().join(".");
  const hour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Moscow", hour: "2-digit", hourCycle: "h23" }).format(new Date()));
  const greeting = hour >= 6 && hour < 12 ? "Доброе утро" : hour >= 12 && hour < 18 ? "Добрый день" : "Добрый вечер";
  const educational = lesson ? (feedbackState.repeat ? "Сегодня мы с ребятами повторяли тему предыдущего занятия, чтобы укрепить знания по ней." : lesson.educational_results) : "";
  const absentText = feedbackAbsentText(feedbackState);
  const heading = [`Обратная связь урок №${String(number).padStart(2, "0")} от ${formattedDate}`,
    `${greeting}, уважаемые родители!`].join("\n\n");
  return heading + (educational ? "\n\n" : "\n\n\n\n") + [educational, absentText,
    feedbackCoinText(feedbackState),
    "На онлайн-платформе «Алгоритмика» предоставлен весь материал, пройденный на уроках, и прогресс ребенка.", "Удачной недели!"].filter(Boolean).join("\n\n");
}

async function feedbackCanLeaveEditor() {
  if (!feedbackState.editorDirty) return true;
  return requestConfirmation({ title: "Выйти без сохранения расписания?", message: "Изменения дат и уроков ещё не сохранены.", confirmLabel: "Выйти без сохранения", cancelLabel: "Продолжить настройку", destructive: true });
}

async function feedbackChangeGroup(group) {
  if (!await feedbackCanLeaveEditor()) return false;
  feedbackReadForm();
  feedbackSelectGroup(group);
  const schedule = qs(".feedback-schedule-settings");
  if (schedule && feedbackMobileLayout.matches) schedule.open = false;
  await renderFeedback();
  return true;
}

document.addEventListener("submit", async (event) => {
  if (!canAccessFeedback() || !event.target.id.startsWith("feedback")) return;
  event.preventDefault();
  if (feedbackState.scheduleSaving) return;
  try {
    if (["feedbackGroupForm", "feedbackAssignCourseForm"].includes(event.target.id)) {
      if (!event.target.reportValidity()) return;
      const values = new FormData(event.target);
      const creating = event.target.id === "feedbackGroupForm";
      const group = creating ? String(values.get("name")).trim().replace(/\s+/g, " ") : feedbackState.group;
      if (creating && feedbackGroups().some((name) => name.toLocaleLowerCase("ru") === group.toLocaleLowerCase("ru"))) throw new Error("Группа с таким названием уже есть");
      const course = values.get("course");
      const schedule = { course, custom_group: creating, mode: creating ? values.get("mode") : "group",
        members: creating ? feedbackUniqueNames(String(values.get("members")).split(/[,;\n]/)) : [],
        cadence: { kind: "interval", interval: 7 },
        rows: feedbackSeries(course, values.get("firstDate"), 1, 1, feedbackState.catalog[course].length, 7, feedbackState.catalog) };
      feedbackValidateSchedule(schedule, feedbackState.catalog);
      feedbackState.scheduleSaving = true;
      try { feedbackState.schedules[group] = structuredClone(await feedbackSaveSchedule(group, schedule)); }
      finally { feedbackState.scheduleSaving = false; }
      if (creating) qs("#feedbackGroupDialog").close();
      feedbackState.tab = "groups"; feedbackSelectGroup(group); await renderFeedback();
      showNotice(creating ? "Группа добавлена" : "Курс назначен");
    } else if (event.target.id === "feedbackComposeForm") {
      if (!feedbackReadForm(true)) return;
      const row = feedbackState.group ? feedbackSchedule(feedbackState.group).rows.find((item) => item.id === feedbackState.rowId) : null;
      if (row?.skipped) throw new Error("Занятие отмечено отменённым. Сначала измените отметку в расписании.");
      if (feedbackState.edited && !await requestConfirmation({ title: "Подготовить текст заново?", message: "Ручные правки в текущем сообщении будут заменены текстом по материалам урока.", confirmLabel: "Подготовить заново", cancelLabel: "Оставить правки" })) return;
      feedbackGenerate();
      feedbackState.mobileResult = feedbackMobileLayout.matches;
      await renderFeedback();
      if (window.matchMedia("(max-width: 900px)").matches) qs(".feedback-output-card")?.scrollIntoView({ block: "start" });
      if (feedbackState.mobileResult) qs("[data-feedback-copy]")?.focus({ preventScroll: true });
    } else if (event.target.id === "feedbackScheduleForm") {
      if (!event.target.reportValidity()) return;
      const schedule = feedbackCaptureSchedule();
      feedbackValidateSchedule(schedule, feedbackState.catalog);
      const group = feedbackState.group;
      const controls = [...event.target.elements].map((element) => [element, element.disabled]);
      feedbackState.scheduleSaving = true;
      controls.forEach(([element]) => { element.disabled = true; });
      let saved;
      try { saved = await feedbackSaveSchedule(group, schedule); }
      finally { controls.forEach(([element, disabled]) => { element.disabled = disabled; }); feedbackState.scheduleSaving = false; }
      feedbackState.schedules[group] = structuredClone(saved);
      feedbackState.editorDirty = false;
      const rowId = feedbackState.rowId;
      const persisted = feedbackPersist();
      feedbackSelectGroup(feedbackState.group, rowId); await renderFeedback();
      if (!apiContext.demoMode || persisted) showNotice(apiContext.demoMode ? "Уроки и даты сохранены на этом устройстве" : "Расписание сохранено на сервере и привязано к вашему аккаунту преподавателя");
    } else if (event.target.id === "feedbackSeriesForm") {
      if (!event.target.reportValidity()) return;
      const values = new FormData(event.target);
      const editor = feedbackCaptureSchedule();
      const rows = feedbackSeries(editor.course, values.get("startDate"), values.get("firstLesson"), values.get("firstNumber"), values.get("count"), values.get("interval"), feedbackState.catalog, values.get("pattern") === "weekdays" ? values.getAll("weekdays") : null);
      if (!await requestConfirmation({ title: "Заменить таблицу занятий?", message: "Индивидуальные даты и выбранные материалы в таблице будут заменены. Сохранённое расписание изменится только после нажатия «Сохранить расписание».", confirmLabel: "Заполнить таблицу", cancelLabel: "Оставить таблицу" })) return;
      const cadence = values.get("pattern") === "weekdays" ? { kind: "weekdays", weekdays: values.getAll("weekdays").map(Number) }
        : { kind: "interval", interval: Number(values.get("interval")) };
      feedbackState.editorUndo = structuredClone(editor); feedbackState.editor = { ...editor, rows, cadence }; feedbackState.editorDirty = true; feedbackRedrawEditor();
    } else if (event.target.id === "feedbackRepeatForm") {
      const editor = feedbackCaptureSchedule();
      feedbackValidateSchedule(editor, feedbackState.catalog);
      const next = feedbackInsertRepeat(editor, new FormData(event.target).get("repeatRow"));
      feedbackValidateSchedule(next, feedbackState.catalog);
      qs("#feedbackRepeatDialog").close();
      feedbackState.editorUndo = structuredClone(editor);
      feedbackState.editor = next; feedbackState.editorDirty = true; feedbackRedrawEditor();
    }
  } catch (error) { showNotice(error.message, "danger"); }
});

document.addEventListener("change", async (event) => {
  if (!canAccessFeedback() || feedbackState.scheduleSaving) return;
  if (event.target.id === "feedbackGroupSelect") {
    if (!await feedbackChangeGroup(event.target.value)) event.target.value = feedbackState.group;
    return;
  }
  if (event.target.id === "feedbackActiveLesson") {
    if (!await feedbackCanLeaveEditor()) { await renderFeedback(); return; }
    feedbackReadForm(); feedbackSelectGroup(feedbackState.group, event.target.value); await renderFeedback(); return;
  }
  if (event.target.closest("#feedbackScheduleForm")) {
    if (event.target.name === "course") {
      try {
        const before = structuredClone(feedbackState.editor);
        const next = feedbackChangeCourse(before, event.target.value, feedbackState.catalog);
        feedbackState.editorUndo = before;
        feedbackState.editor = next; feedbackState.editorDirty = true; feedbackRedrawEditor();
        showNotice(`Курс изменён: ${feedbackState.catalog[next.course].length} тем, ${next.rows.length} занятий. Сохраните расписание.`);
      } catch (error) { showNotice(error.message, "danger"); feedbackRedrawEditor(); }
      return;
    }
    if (["firstDate", "skipped"].includes(event.target.name)) {
      try {
        const before = structuredClone(feedbackState.editor);
        const next = event.target.name === "firstDate"
          ? feedbackRebaseSchedule(before, event.target.value)
          : feedbackToggleLesson(before, event.target.closest("[data-feedback-schedule-row]").dataset.feedbackScheduleRow, event.target.checked);
        feedbackValidateSchedule(next, feedbackState.catalog);
        feedbackState.editorUndo = before;
        feedbackState.editor = next; feedbackState.editorDirty = true; feedbackRedrawEditor();
      } catch (error) { showNotice(error.message, "danger"); feedbackRedrawEditor(); }
      return;
    }
    if (event.target.name === "date" && event.target.closest("[data-feedback-schedule-row]").dataset.feedbackScheduleRow === feedbackState.editor.rows.find((row) => !row.skipped)?.id) {
      try {
        const before = structuredClone(feedbackState.editor);
        feedbackState.editor = feedbackRebaseSchedule(before, event.target.value);
        feedbackState.editorUndo = before; feedbackState.editorDirty = true; feedbackRedrawEditor();
      } catch (error) { showNotice(error.message, "danger"); feedbackRedrawEditor(); }
      return;
    }
    feedbackState.editorDirty = true;
    feedbackState.editor = feedbackCaptureSchedule();
    if (event.target.name === "lesson") feedbackRedrawEditor();
    if (event.target.name === "date") {
      qs('#feedbackScheduleForm [name="firstDate"]').value = feedbackState.editor.rows.find((row) => !row.skipped).date;
    }
  }
  if (event.target.closest("#feedbackComposeForm")) {
    feedbackReadForm();
    if (event.target.name === "coins") feedbackUpdateCoins();
    else if (["absent", "extraAbsent"].includes(event.target.name)) {
      if (feedbackState.edited) feedbackUpdateAttendance(); else feedbackGenerate();
    }
    else feedbackState.stale = Boolean(feedbackState.generated);
    if (event.target.id === "feedbackCourse") feedbackState.lesson = 1;
    if (event.target.id === "feedbackLesson" && !feedbackState.edited && feedbackValidDate(feedbackState.date)) feedbackGenerate();
    if (["feedbackCourse", "feedbackLesson"].includes(event.target.id)) void renderFeedback();
    else {
      const note = qs(".feedback-stale-note"); if (note) note.hidden = !feedbackState.stale;
      if (["absent", "extraAbsent"].includes(event.target.name) && !feedbackState.edited) qs("#feedbackText").value = feedbackState.text;
      qs("[data-feedback-copy]").disabled = !feedbackState.text.trim() || feedbackState.stale;
    }
  }
});

document.addEventListener("input", (event) => {
  if (!canAccessFeedback() || feedbackState.scheduleSaving) return;
  if (event.target.closest("#feedbackScheduleForm")) {
    if (["firstDate", "skipped", "course"].includes(event.target.name)) return;
    if (event.target.name === "date" && event.target.closest("[data-feedback-schedule-row]").dataset.feedbackScheduleRow === feedbackState.editor.rows.find((row) => !row.skipped)?.id) return;
    feedbackState.editorDirty = true; feedbackState.editor = feedbackCaptureSchedule();
  }
  if (event.target.id === "feedbackText") {
    feedbackState.text = event.target.value; feedbackState.edited = true;
    qsa("[data-feedback-copy]").forEach((button) => { button.disabled = !feedbackState.text.trim() || feedbackState.stale; });
  }
});

document.addEventListener("click", async (event) => {
  if (!canAccessFeedback() || feedbackState.scheduleSaving) return;
  const button = event.target.closest("button"); if (!button) return;
  const data = button.dataset;
  try {
    if (data.feedbackGroup) {
      if (await feedbackChangeGroup(data.feedbackGroup) && button.classList.contains("feedback-mobile-action")) {
        const groupSelect = qs("#feedbackGroupSelect");
        groupSelect?.focus({ preventScroll: true });
        groupSelect?.scrollIntoView({ block: "center" });
      }
    } else if ("feedbackScheduleToggle" in data) {
      const schedule = qs("#feedbackScheduleSettings");
      schedule.open = !schedule.open;
    } else if ("feedbackNew" in data) {
      feedbackState.mobileResult = false;
      await renderFeedback();
      qs(".feedback-generate")?.focus({ preventScroll: true });
      qs(".feedback-compose-card")?.scrollIntoView({ block: "start" });
    } else if (data.feedbackTab || data.feedbackRow) {
      if (!await feedbackCanLeaveEditor()) return;
      if (data.feedbackTab && data.feedbackTab !== "manual" && feedbackState.tab === "manual"
        && feedbackState.edited && feedbackState.text.trim()
        && !await requestConfirmation({ title: "Закрыть сообщение?", message: "Скопируйте текст, чтобы сохранить ручные правки.", confirmLabel: "Перейти", cancelLabel: "Остаться" })) return;
      if (feedbackState.editorDirty) {
        feedbackState.editor = feedbackState.group ? structuredClone(feedbackSchedule(feedbackState.group)) : null;
        feedbackState.editorDirty = false;
      }
      feedbackReadForm();
      feedbackRememberMessage();
      if (data.feedbackTab) {
        feedbackState.tab = data.feedbackTab;
        feedbackState.mobileResult = false;
        if (data.feedbackTab === "manual") {
          feedbackState.repeat = false;
          feedbackState.group = ""; feedbackState.rowId = ""; feedbackState.customTopic = ""; feedbackState.lesson ||= 1; feedbackState.offset = 0; feedbackState.editorDirty = false;
          feedbackState.course ||= Object.keys(feedbackState.catalog)[0];
          if (feedbackState.generated?.group) { feedbackState.text = ""; feedbackState.generated = null; feedbackState.edited = false; }
        }
      } else if (data.feedbackRow) feedbackSelectGroup(feedbackState.group, data.feedbackRow);

      await renderFeedback();
      if (data.feedbackRow && window.matchMedia("(max-width: 640px)").matches) {
        qs(".feedback-compose-card")?.scrollIntoView({ block: "start", behavior: "auto" });
      }
    } else if ("feedbackAddGroup" in data) {
      if (!await feedbackCanLeaveEditor()) return;
      qs("#feedbackGroupDialog").showModal(); qs('#feedbackGroupForm [name="name"]').focus();
    } else if ("feedbackCloseGroup" in data) qs("#feedbackGroupDialog").close();
    else if ("feedbackCurrent" in data) {
      if (!await feedbackCanLeaveEditor()) return;
      feedbackReadForm(); feedbackSelectGroup(feedbackState.group); await renderFeedback();
    } else if ("feedbackRetry" in data) await renderFeedback();
    else if ("feedbackCopy" in data) {
      if (!feedbackState.text.trim() || feedbackState.stale) return;
      try { await navigator.clipboard.writeText(feedbackState.text); showNotice("Сообщение скопировано"); }
      catch { qs("#feedbackText")?.focus(); qs("#feedbackText")?.select(); showNotice("Выделили текст — скопируйте его вручную"); }
    } else if ("feedbackAddCustom" in data) {
      const editor = feedbackCaptureSchedule();
      feedbackValidateSchedule(editor, feedbackState.catalog);
      feedbackState.editorUndo = structuredClone(editor);
      feedbackState.editor = feedbackAppendLesson(editor);
      feedbackState.editorDirty = true; feedbackRedrawEditor();
      const input = qs('[data-feedback-schedule-row]:last-child [name="topic"]');
      input?.scrollIntoView({ block: "nearest" }); input?.focus(); input?.select();
    } else if ("feedbackAddRow" in data) {
      const editor = feedbackCaptureSchedule();
      feedbackValidateSchedule(editor, feedbackState.catalog);
      if (editor.rows.length >= 100) throw new Error("Максимум 100 занятий в расписании");
      const dialog = qs("#feedbackRepeatDialog");
      dialog.showModal(); dialog.querySelector("select")?.focus();
    } else if ("feedbackCloseRepeat" in data) {
      qs("#feedbackRepeatDialog")?.close();
    } else if (data.feedbackRemoveRow) {
      const editor = feedbackCaptureSchedule();
      if (editor.rows.length === 1) throw new Error("Оставьте хотя бы одно занятие");
      if (!await requestConfirmation({ title: "Удалить занятие из расписания?", message: "Занятие будет удалено после сохранения расписания. Вместо удаления можно выключить его из расписания.", confirmLabel: "Удалить занятие", cancelLabel: "Оставить", destructive: true })) return;
      feedbackState.editorUndo = structuredClone(editor);
      feedbackState.editor = feedbackRemoveLesson(editor, data.feedbackRemoveRow);
      feedbackState.editorDirty = true; feedbackRedrawEditor();
    } else if ("feedbackUndo" in data && feedbackState.editorUndo) {
      const current = feedbackCaptureSchedule(); feedbackState.editor = feedbackState.editorUndo; feedbackState.editorUndo = current;
      feedbackState.editorDirty = true; feedbackRedrawEditor();
    }
  } catch (error) { showNotice(error.message, "danger"); }
});

document.addEventListener("keydown", (event) => {
  if (!canAccessFeedback() || !event.target.matches("[data-feedback-tab]") || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const tabs = qsa("[data-feedback-tab]"); const index = tabs.indexOf(event.target);
  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  const tab = tabs[next].dataset.feedbackTab; tabs[next].click();
  window.setTimeout(() => qs(`[data-feedback-tab="${tab}"]`)?.focus(), 0);
});


function feedbackUpdateSeriesControls() {
  const form = qs("#feedbackSeriesForm"); if (!form) return;
  const byDays = form.elements.pattern.value === "weekdays";
  qs("[data-feedback-interval]").hidden = byDays;
  form.elements.interval.disabled = byDays;
  qs("[data-feedback-weekdays]").hidden = !byDays;
  try {
    const values = new FormData(form);
    const rows = feedbackSeries(feedbackState.editor.course, values.get("startDate"), values.get("firstLesson"), values.get("firstNumber"), values.get("count"), values.get("interval"), feedbackState.catalog, byDays ? values.getAll("weekdays") : null);
    qs(".feedback-series-preview").textContent = rows.slice(0, 3).map((row) => feedbackDateLabel(row.date)).join(" · ") + (rows.length > 3 ? " …" : "");
  } catch (error) { qs(".feedback-series-preview").textContent = error.message; }
}

for (const type of ["input", "change"]) document.addEventListener(type, (event) => {
  if (!canAccessFeedback() || !event.target.closest("#feedbackWorkspace")) return;
  if (event.target.closest("#feedbackComposeForm")) feedbackReadForm();
  if (event.target.closest("#feedbackSeriesForm")) feedbackUpdateSeriesControls();
  feedbackCaptureUi(); feedbackPersist();
});
document.addEventListener("toggle", (event) => {
  if (!event.target.matches(".feedback-schedule-settings, .feedback-series-settings, .feedback-message-settings")) return;
  if (event.target.id === "feedbackScheduleSettings") {
    qs("[data-feedback-schedule-toggle]")?.setAttribute("aria-expanded", String(event.target.open));
  }
  feedbackCaptureUi(); feedbackPersist();
}, true);
let feedbackScrollTimer;
document.addEventListener("scroll", () => {
  if (state.view !== "feedback" || !feedbackState.restored || feedbackState.restoringUi) return;
  clearTimeout(feedbackScrollTimer);
  feedbackScrollTimer = setTimeout(() => { feedbackCaptureUi(); feedbackPersist(); }, 100);
}, true);
for (const type of ["pagehide", "blur"]) window.addEventListener(type, () => {
  if (state.view === "feedback" && feedbackState.restored) { feedbackCaptureUi(); feedbackPersist(); }
});
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden" && state.view === "feedback" && feedbackState.restored) { feedbackCaptureUi(); feedbackPersist(); }
});


document.addEventListener("wheel", (event) => {
  const weeks = event.target.closest?.(".feedback-weeks");
  if (!weeks || event.ctrlKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
  const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? weeks.clientWidth : 1);
  if (!delta || (delta < 0 && weeks.scrollLeft <= 0) || (delta > 0 && weeks.scrollLeft >= weeks.scrollWidth - weeks.clientWidth - 1)) return;
  event.preventDefault(); weeks.scrollLeft += delta;
}, { passive: false });
