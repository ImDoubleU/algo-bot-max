// Server schedules and an account-scoped snapshot of the current workspace.
let feedbackStorageKey = `algo-max-feedback-preview-v2:${apiContext.tenantSlug || "demo"}:${apiContext.maxUserId || apiContext.demoRole || "teacher"}`;
const feedbackState = {
  tab: "groups", contextKey: "", legacyStorageKey: "", catalog: null, loading: false, scheduleSaving: false, error: "", restored: false,
  group: "", rowId: "", followsSchedule: false, course: "", lesson: 1, date: feedbackToday(), offset: 0,
  customTopic: "", mode: "group", repeat: false, coins: true, absent: [], extraAbsent: "",
  text: "", generated: null, edited: false, stale: false, stage: "lesson", managing: false, manualBody: null, includePlatform: true,
  schedules: Object.create(null), serverVersions: Object.create(null), editor: null, editorDirty: false,
  messages: Object.create(null),
  editorUndo: null, ui: {}, series: null, restoringUi: false,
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
  const groups = new Set([
    ...feedbackStudents().map(studentGroupName).filter(Boolean),
    ...Object.keys(feedbackState.schedules).filter((group) => feedbackState.schedules[group].custom_group),
  ]);
  return [...groups].map((name) => {
    const schedule = feedbackState.schedules[name];
    const savedSchedule = schedule?.custom_group || feedbackState.serverVersions[name] ? schedule : null;
    const [day, time] = feedbackGroupOrder(name, savedSchedule);
    return { name, day, time };
  })
    .sort((a, b) => a.day - b.day || a.time - b.time || a.name.localeCompare(b.name, "ru"))
    .map(({ name }) => name);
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

const feedbackWorkspaceKeys = ["tab", "group", "rowId", "course", "lesson", "date", "offset", "mode", "repeat", "coins", "absent", "extraAbsent", "text", "generated", "edited", "stale", "stage", "managing", "manualBody", "includePlatform", "editor", "editorDirty", "editorUndo", "series", "customTopic"];

function feedbackContextStorageKey() {
  return `algo-max-feedback-preview-v2:${apiContext.tenantSlug || "demo"}:${apiContext.maxUserId || apiContext.demoRole || "teacher"}`;
}

function feedbackCaptureUi() {
  if (feedbackState.restoringUi || state.view !== "feedback" || !qs("#feedbackTabPanel")) return;
  feedbackState.ui = {
    ...feedbackState.ui, scrollY: window.scrollY,
    seriesOpen: Boolean(qs(".feedback-series-settings")?.open),
    messageSettingsOpen: Boolean(qs(".feedback-message-settings")?.open),
    groupsScroll: qs(".feedback-group-grid")?.scrollLeft || 0,
    tableScroll: qs(".feedback-schedule-table-wrap")?.scrollTop || 0,
    tableScrollX: qs(".feedback-schedule-table-wrap")?.scrollLeft || 0,
    textScroll: qs("#feedbackText")?.scrollTop || 0,
    selectionStart: qs("#feedbackText")?.selectionStart || 0,
    selectionEnd: qs("#feedbackText")?.selectionEnd || 0,
  };
  const series = qs("#feedbackSeriesForm");
  if (series && feedbackState.editor && series.dataset.group === feedbackState.group) {
    const values = new FormData(series);
    feedbackState.series = Object.fromEntries(["startDate", "firstLesson", "firstNumber", "count", "interval", "pattern"].map((key) => [key, values.get(key) ?? series.elements[key]?.value ?? ""]));
    feedbackState.series.weekdays = values.getAll("weekdays");
  }
}

function feedbackWorkspaceSnapshot() {
  return { version: 1, activeView: state.view,
    followsSchedule: feedbackState.tab === "groups" && feedbackState.followsSchedule,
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

function feedbackRestoreWorkspace(saved, groups, previousSchedules) {
  if (!saved || saved.version !== 1 || !["groups", "manual"].includes(saved.tab)) return;
  if (!Object.hasOwn(feedbackState.catalog, saved.course)) return;
  let movedDate = "";
  if (saved.tab === "groups") {
    if (!groups.includes(saved.group)) return;
    const schedule = feedbackSchedule(saved.group);
    const row = schedule.rows.find((item) => item.id === saved.rowId && !item.skipped);
    // Follow the next scheduled lesson on return, but resume explicit selections and unfinished work.
    const follow = saved.followsSchedule && !saved.managing && !saved.editorDirty && !saved.stale
      && (!saved.edited || feedbackState.messages[`${saved.group}::${saved.rowId}`]?.text === saved.text);
    if (!row || (follow && feedbackCurrentRow(schedule, feedbackToday())?.id !== row.id)) {
      feedbackSelectGroup(saved.group);
      return;
    }
    feedbackSelectGroup(saved.group, row.id);
    const oldRows = previousSchedules?.[saved.group]?.rows;
    const oldDate = Array.isArray(oldRows) && oldRows.find((r) => r?.id === row.id)?.date;
    if (saved.date !== row.date && (saved.date === oldDate || feedbackInWinterBreak(saved.date))) {
      movedDate = row.date;
    }
  }
  try {
    const custom = saved.tab === "groups" && feedbackSchedule(saved.group).rows.find((row) => row.id === saved.rowId)?.lesson == null;
    const lesson = custom || saved.lesson === null ? null : feedbackInteger(saved.lesson, 1, feedbackState.catalog[saved.course].length, "Материал");
    const offset = feedbackInteger(saved.offset, -99, 999, "Номер");
    if (typeof saved.date !== "string" || (saved.date && !feedbackValidDate(saved.date))) return;
    Object.assign(feedbackState, { tab: saved.tab, group: saved.tab === "groups" ? saved.group : "",
      rowId: saved.tab === "groups" ? saved.rowId : "", course: saved.course, lesson, offset,
      date: movedDate || saved.date, customTopic: custom ? feedbackSchedule(saved.group).rows.find((row) => row.id === saved.rowId).topic : "",
      coins: saved.tab === "groups" ? !feedbackCustomGroup(saved.group) : saved.coins !== false,
      mode: saved.tab === "groups" ? (feedbackCustomGroup(saved.group) ? feedbackSchedule(saved.group).mode : "group") : saved.mode,
      repeat: saved.tab === "groups" && Boolean(feedbackState.repeat), absent: Array.isArray(saved.absent) ? saved.absent.filter((name) => typeof name === "string").slice(0, 100) : [],
      extraAbsent: typeof saved.extraAbsent === "string" ? saved.extraAbsent.slice(0, 2000) : "",
      text: typeof saved.text === "string" ? saved.text.slice(0, 20000) : "",
      edited: Boolean(saved.edited), stale: Boolean(saved.stale), managing: saved.tab === "groups" && Boolean(saved.managing ?? saved.ui?.scheduleOpen),
      stage: saved.tab === "manual" && saved.stage === "content" ? "content"
        : saved.tab === "manual" && saved.generated && (saved.stage === "result" || !saved.stage) ? "result" : "lesson",
      manualBody: saved.tab === "manual" && typeof saved.manualBody === "string" ? saved.manualBody.slice(0, 14000) : null,
      includePlatform: saved.tab !== "manual" || saved.includePlatform !== false });
    if (saved.generated) {
      feedbackValidateMessage(saved.generated, feedbackState.catalog);
      feedbackState.generated = structuredClone(saved.generated);
      if (movedDate || saved.generated.mode !== feedbackState.mode || saved.generated.coins !== feedbackState.coins
        || saved.generated.repeat !== feedbackState.repeat) {
        if (feedbackState.edited) feedbackState.stale = true;
        else feedbackGenerate();
      }
    } else if (saved.tab === "groups" && !feedbackState.edited && !feedbackState.text.trim()
      && feedbackValidDate(feedbackState.date)) feedbackGenerate();
    if (saved.tab === "groups" && saved.editorDirty && Object.hasOwn(feedbackState.catalog, saved.editor?.course)
      && Array.isArray(saved.editor.rows) && saved.editor.rows.length > 0 && saved.editor.rows.length <= 100
      && saved.editor.rows.every((row) => row && typeof row.id === "string" && typeof row.date === "string" && (row.date === "" || feedbackValidDate(row.date)))) {
      feedbackState.editor = structuredClone(saved.editor);
      feedbackState.editorDirty = true;
      if (feedbackState.editor.rows.every((row) => row.date)) {
        feedbackState.editor = feedbackMoveWinterLessons(feedbackState.editor);
      }
      feedbackState.editorUndo = saved.editorUndo ? feedbackMoveWinterLessons(structuredClone(saved.editorUndo)) : null;
    }
    feedbackState.series = saved.series && typeof saved.series === "object" ? structuredClone(saved.series) : null;
    const ui = saved.ui || {};
    feedbackState.ui = Object.fromEntries(["scrollY", "groupsScroll", "tableScroll", "tableScrollX", "textScroll", "selectionStart", "selectionEnd"].map((key) => [key, Math.max(0, Math.min(Number(ui[key]) || 0, 1000000))]));
    Object.assign(feedbackState.ui, {
      seriesOpen: Boolean(ui.seriesOpen),
      messageSettingsOpen: Boolean(ui.messageSettingsOpen),
    });
    feedbackState.restoringUi = true;
  } catch { /* A stale course or malformed snapshot cannot prevent opening feedback. */ }
}

function feedbackRestoreUi() {
  feedbackShowScheduleStatus();
  const ui = feedbackState.ui;
  if (qs(".feedback-series-settings")) qs(".feedback-series-settings").open = Boolean(ui.seriesOpen);
  const settings = qs(".feedback-message-settings");
  if (settings) settings.open = Boolean(ui.messageSettingsOpen);
  const series = qs("#feedbackSeriesForm");
  if (series && feedbackState.series) {
    for (const key of ["startDate", "firstLesson", "firstNumber", "count", "interval", "pattern"]) {
      if (series.elements[key] && feedbackState.series[key] !== null) series.elements[key].value = String(feedbackState.series[key] ?? "");
    }
    qsa('#feedbackSeriesForm [name="weekdays"]').forEach((input) => { input.checked = (feedbackState.series.weekdays || []).includes(input.value); });
  }
  feedbackUpdateSeriesControls();
  const groups = qs(".feedback-group-grid");
  if (groups) {
    groups.scrollLeft = ui.groupsScroll || 0;
    const active = groups.querySelector(".is-active");
    if (active && !feedbackState.restoringUi) {
      const left = active.offsetLeft - groups.offsetLeft;
      if (left < groups.scrollLeft || left + active.offsetWidth > groups.scrollLeft + groups.clientWidth) groups.scrollLeft = left;
    }
  }
  const table = qs(".feedback-schedule-table-wrap");
  if (table) { table.scrollTop = ui.tableScroll || 0; table.scrollLeft = ui.tableScrollX || 0; }
  const text = qs("#feedbackText");
  if (text) { text.scrollTop = ui.textScroll || 0; text.setSelectionRange(ui.selectionStart || 0, ui.selectionEnd || 0); }
  if (feedbackState.restoringUi) {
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
    const schedule = feedbackMoveWinterLessons(entry.schedule);
    feedbackValidateSchedule(schedule, feedbackState.catalog);
    feedbackState.schedules[group] = schedule;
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
  const current = feedbackCurrentRow(schedule, feedbackToday());
  const row = schedule.rows.find((item) => item.id === rowId && !item.skipped) || current;
  const custom = feedbackCustomGroup(group);
  Object.assign(feedbackState, {
    followsSchedule: Boolean(row && row === current),
    group, rowId: row?.id || "", course: schedule.course, lesson: row?.lesson == null ? null : Number(row.lesson), date: row?.date || feedbackToday(),
    customTopic: row?.lesson == null ? row?.topic || "" : "",
    offset: Number(row?.number || 1) - Number(row?.lesson), mode: custom ? schedule.mode : "group", absent: [], extraAbsent: "",
    repeat: row?.repeat || false, coins: !custom, text: "", generated: null, edited: false, stale: false, stage: "lesson", managing: false, manualBody: null, includePlatform: true,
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
      group: "", rowId: "", text: "", generated: null, edited: false, stage: "lesson", managing: false, manualBody: null, includePlatform: true,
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
      feedbackRestoreWorkspace(saved.workspace, feedbackGroups(), saved.schedules);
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
  const priorGroup = qs(".feedback-group-card.is-active")?.dataset.feedbackGroup ?? qs("#feedbackGroupSelect option[selected]")?.value;
  if (priorGroup !== undefined && priorGroup !== feedbackState.group && !feedbackState.restoringUi) {
    Object.assign(feedbackState.ui, { seriesOpen: false, messageSettingsOpen: false, tableScroll: 0 });
    feedbackState.series = null;
  }
  if (feedbackState.tab === "groups" && !groups.includes(feedbackState.group)) {
    if (groups[0]) feedbackSelectGroup(groups[0]);
  }
  root.innerHTML = feedbackViews(groups);
  feedbackSyncMessageUi();
  refreshIcons();
  feedbackRestoreUi();
  feedbackPersist();
}

function feedbackExtraNames(placeholder = "Имена через запятую") {
  return `<input name="extraAbsent" maxlength="2000" value="${escapeHtml(feedbackState.extraAbsent)}" placeholder="${placeholder}" aria-label="${placeholder}">`;
}

function feedbackManualBody() {
  const { manualBody, course, lesson } = feedbackState;
  return manualBody ?? feedbackState.catalog[course]?.[lesson - 1]?.educational_results ?? "";
}

function feedbackSyncMessageUi() {
  const output = qs("#feedbackText");
  if (!output) return;
  const { generated, text, stale, edited } = feedbackState;
  if (output.value !== text) output.value = text;
  output.disabled = !generated;
  qs("[data-feedback-copy]").disabled = !text.trim() || stale;
  qs(".feedback-stale-note").hidden = !stale;
  const meta = qs("#feedbackOutputMeta");
  const names = feedbackAbsentNames(feedbackState);
  const description = generated ? `Урок ${generated.lesson + generated.offset} · ${feedbackDateLabel(generated.date)}` : "";
  if (meta.textContent !== description) meta.textContent = description;
  if (feedbackState.tab === "manual") {
    qs("[data-feedback-regenerate]").hidden = !edited || stale;
    qs(".feedback-generate").textContent = edited && !stale ? "К сообщению" : "Собрать сообщение";
    return;
  }
  const count = names.length;
  qs("[data-feedback-clear-absent]").disabled = !count;
  qs("[data-feedback-count]").textContent = String(count);
  qs(".feedback-generate").textContent = stale ? "Обновить сообщение" : feedbackState.lesson === null ? "Подготовить шаблон" : "Сформировать заново";
}

function feedbackAddGroupButton() {
  return `<button class="secondary-action" type="button" data-feedback-add-group><i data-lucide="plus"></i>Добавить группу</button>`;
}

function feedbackAssignCourseMarkup() {
  return `<form id="feedbackAssignCourseForm" class="feedback-assign-course">
    <h2>Выберите курс, чтобы составить расписание</h2>
    <label>Курс группы<select name="course" required>${feedbackCourseOptions("")}</select></label>
    <label>Дата первого занятия<input name="firstDate" type="date" value="${feedbackToday()}" required min="2000-01-01" max="2100-12-31"></label>
    <button class="primary-action" type="submit">Назначить курс</button></form>`;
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
    <h3>Добавить группу</h3>
    <p>Группа появится только в обратной связи. Имена нужны для отметки отсутствующих.</p>
    <label>Название<input name="name" maxlength="200" required placeholder="Онлайн Python, пн 18:00"></label>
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

const feedbackWeekday = new Intl.DateTimeFormat("ru-RU", { weekday: "short", timeZone: "UTC" });

function feedbackScheduleDay(date) {
  return feedbackValidDate(date) ? feedbackWeekday.format(new Date(`${date}T12:00:00Z`)) : "";
}

function feedbackScheduleAnchor(editor) {
  return editor.rows.find((row) => row.id === feedbackState.rowId && !row.skipped)
    || feedbackCurrentRow(editor, feedbackToday());
}

function feedbackScheduleRowMarkup(editor, row, selected) {
  const number = escapeHtml(row.number);
  const title = row.lesson === null ? "Своя тема" : feedbackRowTopic(editor.course, row);
  const source = feedbackState.catalog[editor.course]?.[row.lesson - 1]?.title;
  const prefix = source && row.lesson !== row.number && title !== source ? `${source} · ` : "";
  const badge = row.skipped ? '<span class="feedback-skip-badge">Пропущено</span>'
    : row.repeat ? '<span class="feedback-repeat-badge">Повторение</span>' : "";
  return `<li class="feedback-schedule-row ${row.skipped ? "feedback-disabled-row" : row === selected ? "is-selected" : ""}"
      data-feedback-schedule-row="${escapeHtml(row.id)}" ${row === selected ? 'aria-current="true"' : ""}>
      <input name="number" type="number" min="1" max="999" step="1" inputmode="numeric" value="${number}" ${row.skipped ? 'disabled title="Пропущенное занятие не входит в нумерацию"' : ""} required aria-label="Номер занятия">
      <label class="feedback-row-date">
        <span aria-hidden="true">${feedbackScheduleDay(row.date)}</span>
        <input name="date" type="date" min="2000-01-01" max="2100-12-31" value="${escapeHtml(row.date)}" required aria-label="Дата занятия ${number}">
      </label>
      <div class="feedback-row-topic">
        <label class="feedback-material-picker">
          <span aria-hidden="true">${badge}${escapeHtml(prefix + title)}</span>
          <i data-lucide="chevron-down" aria-hidden="true"></i>
          <select name="lesson" aria-label="Материал занятия ${number}">${feedbackLessonOptions(editor.course, row.lesson)}</select>
        </label>
        ${row.lesson == null ? `<input name="topic" maxlength="200" placeholder="Название темы (необязательно)" value="${escapeHtml(row.topic || "")}" aria-label="Тема занятия ${number}">` : ""}
      </div>
      <label class="feedback-row-skip" title="Пропустить занятие и сдвинуть следующие">
        <input name="skipped" type="checkbox" ${row.skipped ? "checked" : ""} aria-label="Пропустить занятие ${number}">
        <span>Пропуск</span>
      </label>
      <button class="feedback-row-delete" type="button" data-feedback-remove-row="${escapeHtml(row.id)}" title="Удалить занятие" aria-label="Удалить занятие ${number}"><i data-lucide="trash-2"></i></button>
    </li>`;
}

function feedbackScheduleEditorMarkup() {
  const editor = feedbackState.editor || structuredClone(feedbackSchedule(feedbackState.group));
  const cadence = feedbackCadence(editor);
  const active = editor.rows.filter((row) => !row.skipped);
  const selected = feedbackScheduleAnchor(editor);
  feedbackState.editor = editor;
  return `<div class="feedback-schedule-heading">
      <div class="feedback-schedule-title">
        <h2>Расписание</h2>
        <span class="feedback-schedule-count" aria-label="Занятий в расписании">${active.length}</span>
        <span data-feedback-dirty role="status" ${feedbackState.editorDirty ? "" : "hidden"}>Не сохранено</span>
      </div>
      <details class="feedback-series-settings"><summary><i data-lucide="calendar-days"></i>Заполнить даты<i data-lucide="chevron-down"></i></summary>
      <form id="feedbackSeriesForm" data-group="${escapeHtml(feedbackState.group)}"><label>Начать с<input name="startDate" type="date" min="2000-01-01" max="2100-12-31" value="${editor.rows[0]?.date || feedbackToday()}" required></label>
        <label>С темы №<input name="firstLesson" type="number" min="1" max="${feedbackState.catalog[editor.course].length}" value="1" required></label>
        <label>Номер первого занятия<input name="firstNumber" type="number" min="1" max="999" value="1" required></label>
        <label>Количество занятий<input name="count" type="number" min="1" max="${feedbackState.catalog[editor.course].length}" value="${feedbackState.catalog[editor.course].length}" required></label>
        <label>Расписание<select name="pattern"><option value="interval" ${cadence.kind === "interval" ? "selected" : ""}>По интервалу</option><option value="weekdays" ${cadence.kind === "weekdays" ? "selected" : ""}>По дням недели</option></select></label>
        <label data-feedback-interval>Интервал, дней<input name="interval" type="number" min="1" max="60" value="${cadence.interval || 7}" required></label>
        <fieldset class="feedback-weekdays" data-feedback-weekdays hidden><legend>Дни занятий</legend>${[[1,"Пн"],[2,"Вт"],[3,"Ср"],[4,"Чт"],[5,"Пт"],[6,"Сб"],[0,"Вс"]].map(([day,label]) => `<label><input type="checkbox" name="weekdays" value="${day}" ${cadence.weekdays?.includes(day) ? "checked" : ""}><span>${label}</span></label>`).join("")}</fieldset>
        <output class="feedback-series-preview" aria-live="polite"></output>
        <button class="secondary-action" type="submit">Применить даты</button></form>
    </details>
    </div>
    <form id="feedbackScheduleForm">
      <div class="feedback-schedule-header">
        <label>Курс группы<select name="course">${feedbackCourseOptions(editor.course)}</select></label>
        <label>Первое занятие<input name="firstDate" type="date" min="2000-01-01" max="2100-12-31" value="${active[0]?.date || feedbackToday()}" required aria-describedby="feedbackFirstHint"></label>
        <p id="feedbackFirstHint">Первая дата сдвигает всё расписание.</p>
      </div>
      ${feedbackCustomGroup() ? `<details class="feedback-group-members">
        <summary><i data-lucide="users"></i>Формат и ученики<i data-lucide="chevron-down"></i></summary>
        <label>Формат<select name="mode">${feedbackModeOptions(editor.mode)}</select></label>
        <label>Ученики<textarea name="members" maxlength="12000" rows="3" placeholder="Каждый ученик с новой строки">${escapeHtml((editor.members || []).join("\n"))}</textarea></label>
      </details>` : ""}
      <div class="feedback-schedule-tools">
        <label class="feedback-schedule-search">
          <i data-lucide="search"></i>
          <input type="search" id="feedbackScheduleSearch" aria-label="Поиск занятий по номеру, дате или теме" placeholder="№, дата, тема" autocomplete="off">
        </label>
        <button type="button" class="feedback-jump" data-feedback-jump title="Вернуться к занятию для сообщения"><i data-lucide="locate-fixed"></i><span>К уроку №${escapeHtml(selected?.number || "")}</span></button>
      </div>
      <div class="feedback-schedule-table-wrap">
        <div class="feedback-schedule-columns" aria-hidden="true"><span>№</span><span>Дата</span><span>Тема занятия</span><span>Пропуск</span></div>
        <ol class="feedback-schedule-table" aria-label="Занятия группы">${editor.rows.map((row) => feedbackScheduleRowMarkup(editor, row, selected)).join("")}</ol>
        <div class="feedback-no-matches" hidden><span>Таких занятий нет</span><button type="button" class="feedback-link" data-feedback-reset-search>Очистить поиск</button></div>
      </div>
      <div class="feedback-schedule-actions">
        <button class="secondary-action" type="button" data-feedback-add-custom><i data-lucide="plus"></i>Добавить занятие</button>
        <button class="secondary-action" type="button" data-feedback-add-row ${active.some((row) => row.lesson != null) ? "" : "disabled"}><i data-lucide="copy-plus"></i>Добавить повтор</button>
        <button class="secondary-action" type="button" data-feedback-undo ${feedbackState.editorUndo ? "" : "disabled"} title="Отменить последнее изменение"><i data-lucide="undo-2"></i>Отменить</button>
        <button class="primary-action" type="submit"><i data-lucide="check"></i>Сохранить</button>
      </div>
    </form>
    <dialog id="feedbackRepeatDialog" class="feedback-repeat-dialog">
      <form id="feedbackRepeatForm"><h3>Добавить повторение</h3>
        <p>Повтор появится после выбранного занятия. Остальные занятия сдвинутся.</p>
        <label>Какое занятие повторить?<select name="repeatRow" required>${editor.rows.filter((row) => !row.skipped && row.lesson != null).map((row) => `<option value="${escapeHtml(row.id)}" ${row.id === feedbackState.rowId ? "selected" : ""}>№${row.number} · ${feedbackDateLabel(row.date)} · ${escapeHtml(feedbackRowTopic(editor.course, row))}</option>`).join("")}</select></label>
        <div class="feedback-schedule-actions"><button type="button" class="secondary-action" data-feedback-close-repeat>Отмена</button><button type="submit" class="primary-action">Добавить повторение</button></div>
      </form>
    </dialog>`;
}

function feedbackFilterSchedule(query) {
  const input = qs("#feedbackScheduleSearch");
  const list = qs(".feedback-schedule-table-wrap");
  if (!input || !list) return;
  if (input.value !== query) input.value = query;
  const needle = query.trim().toLocaleLowerCase("ru").replaceAll("ё", "е");
  const number = needle.match(/^№?\s*(\d+)$/);
  let count = 0;
  const editor = feedbackState.editor;
  qsa("[data-feedback-schedule-row]").forEach((item, index) => {
    const row = editor.rows[index];
    const matchesText = () => [feedbackRowTopic(editor.course, row), row.date, row.date.split("-").reverse().join("."),
      feedbackDateLabel(row.date), feedbackScheduleDay(row.date), row.repeat && "повтор", row.skipped && "пропуск"]
      .filter(Boolean).join(" ").toLocaleLowerCase("ru").replaceAll("ё", "е").includes(needle);
    item.hidden = Boolean(needle) && !(number ? Number(number[1]) === row.number : matchesText());
    if (!item.hidden) count++;
  });
  list.querySelector(".feedback-no-matches").hidden = count > 0;
  list.scrollTop = 0;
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

function feedbackShowScheduleStatus() {
  const panel = qs("#feedbackScheduleSettings");
  if (!panel) return;
  panel.classList.toggle("is-dirty", feedbackState.editorDirty);
  const undo = panel.querySelector("[data-feedback-undo]");
  if (undo) undo.disabled = !feedbackState.editorUndo;
  const indicator = panel.querySelector("[data-feedback-dirty]");
  if (indicator) indicator.hidden = !feedbackState.editorDirty;
}

function feedbackCenterLesson(rowId = feedbackState.rowId) {
  const table = qs(".feedback-schedule-table-wrap");
  if (!table) return;
  const rows = [...table.querySelectorAll("[data-feedback-schedule-row]")];
  const row = rows.find((element) => element.dataset.feedbackScheduleRow === rowId) || rows.find((element) => !element.classList.contains("feedback-disabled-row"));
  if (!row) return;
  const top = row.getBoundingClientRect().top - table.getBoundingClientRect().top;
  table.scrollTop += top - Math.max(0, (table.clientHeight - row.offsetHeight) / 2);
  const bounds = row.getBoundingClientRect();
  const start = qs("#feedbackScheduleSettings > .feedback-inline-actions").getBoundingClientRect().bottom;
  const end = Math.min(window.innerHeight, qs("#feedbackScheduleForm .feedback-schedule-actions").getBoundingClientRect().top);
  const offset = bounds.bottom > end ? bounds.bottom - end + 4 : Math.min(0, bounds.top - start);
  if (offset) window.scrollBy({ top: offset, behavior: "instant" });
}

function feedbackRedrawEditor({ keepSearch = false } = {}) {
  const search = keepSearch && qs("#feedbackScheduleSearch")?.value;
  const top = qs(".feedback-schedule-table-wrap")?.scrollTop || 0;
  qs("#feedbackScheduleEditor").innerHTML = feedbackScheduleEditorMarkup();
  if (search) feedbackFilterSchedule(search);
  feedbackState.ui.tableScroll = top;
  feedbackRestoreUi();
  refreshIcons();
  feedbackPersist();
}

function feedbackAbsentNames(message) {
  return feedbackUniqueNames([...message.absent, ...message.extraAbsent.split(/[,;\n]/)]);
}

function feedbackApplyAttendance() {
  feedbackReadForm();
  feedbackUpdateAttendance();
  feedbackSyncMessageUi();
  feedbackPersist();
}

function feedbackReadForm(validate = false) {
  const form = qs("#feedbackComposeForm");
  if (!form) return false;
  if (validate && !form.checkValidity()) {
    const settings = form.querySelector(".feedback-message-settings");
    if (settings) settings.open = true;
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
    feedbackInsertParagraph(after);
  }
  const beforeAbsent = feedbackAbsentText(message);
  const afterAbsent = feedbackAbsentText({ ...message, mode: feedbackState.mode });
  if (beforeAbsent !== afterAbsent) {
    if (feedbackState.text.includes(beforeAbsent)) feedbackState.text = feedbackState.text.replace(beforeAbsent, () => afterAbsent);
    else feedbackState.stale = true;
  }
  message.coins = feedbackState.coins; message.mode = feedbackState.mode;
  qs("#feedbackText").value = feedbackState.text;
}

function feedbackAbsentText(message) {
  const names = feedbackAbsentNames(message);
  const absentNames = names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} и ${names.at(-1)}`;
  return names.length ? message.mode !== "group"
    ? `${absentNames}, свяжитесь с преподавателем, чтобы договориться об отработке пропущенного занятия.`
    : `${absentNames}, ждем на отработке за 30 минут до начала следующего занятия.` : "";
}

function feedbackInsertParagraph(paragraph, before = "") {
  const text = feedbackState.text;
  const anchor = [before, "На онлайн-платформе «Алгоритмика»", "Удачной недели!"]
    .find((part) => part && text.includes(part));
  const index = anchor ? text.lastIndexOf(anchor) : -1;
  feedbackState.text = index < 0 ? [text, paragraph].filter(Boolean).join("\n\n")
    : `${text.slice(0, index)}${paragraph}\n\n${text.slice(index)}`;
}

function feedbackUpdateAttendance() {
  const message = feedbackState.generated;
  if (!message) return;
  const before = feedbackAbsentText(message), after = feedbackAbsentText(feedbackState);
  if (before !== after) {
    if (before && feedbackState.text.includes(before)) {
      if (after) feedbackState.text = feedbackState.text.replace(before, () => after);
      else feedbackState.text = feedbackState.text.replace(`\n\n${before}`, "").replace(before, "");
    } else if (before) feedbackState.stale = true;
    else if (after) feedbackInsertParagraph(after, feedbackCoinText(message));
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
  const educational = feedbackState.tab === "manual" ? feedbackManualBody().trim()
    : !lesson ? "" : feedbackState.repeat ? "Сегодня мы с ребятами повторяли тему предыдущего занятия, чтобы укрепить знания по ней." : lesson.educational_results;
  const absentText = feedbackAbsentText(feedbackState);
  const heading = [`Обратная связь урок №${String(number).padStart(2, "0")} от ${formattedDate}`,
    `${greeting}, уважаемые родители!`].join("\n\n");
  return heading + (educational ? "\n\n" : "\n\n\n\n") + [educational, absentText,
    feedbackCoinText(feedbackState),
    feedbackState.includePlatform && "На онлайн-платформе «Алгоритмика» предоставлен весь материал, пройденный на уроках, и прогресс ребенка.", "Удачной недели!"].filter(Boolean).join("\n\n");
}

async function feedbackCanLeaveEditor() {
  if (!feedbackState.editorDirty) return true;
  return requestConfirmation({ title: "Выйти без сохранения расписания?", message: "Изменения дат и уроков ещё не сохранены.", confirmLabel: "Выйти без сохранения", cancelLabel: "Продолжить настройку", destructive: true });
}

async function feedbackChangeGroup(group, rowId = "") {
  if (!await feedbackCanLeaveEditor()) return false;
  feedbackReadForm();
  const managing = feedbackState.managing;
  feedbackSelectGroup(group, rowId);
  feedbackState.managing = managing;
  await renderFeedback();
  if (managing) feedbackCenterLesson();
  const text = qs("#feedbackText");
  if (text) { text.setSelectionRange(0, 0); text.scrollTop = 0; }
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
      if (!group) throw new Error("Укажите название группы");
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
      if (feedbackState.tab === "manual" && feedbackState.stage === "lesson") {
        feedbackState.stage = "content"; await renderFeedback(); return;
      }
      const row = feedbackState.group ? feedbackSchedule(feedbackState.group).rows.find((item) => item.id === feedbackState.rowId) : null;
      if (row?.skipped) throw new Error("Занятие отмечено отменённым. Сначала измените отметку в расписании.");
      const manual = feedbackState.tab === "manual";
      const preserve = manual && feedbackState.stage === "content" && feedbackState.edited && !feedbackState.stale;
      if (!preserve) {
        if (feedbackState.edited && !await requestConfirmation({ title: "Подготовить текст заново?", message: "Ручные правки в готовом сообщении будут заменены.", confirmLabel: "Подготовить заново", cancelLabel: "Оставить правки" })) return;
        feedbackGenerate();
      }
      if (manual) feedbackState.stage = "result";
      await renderFeedback();
      const settings = qs(".feedback-message-settings");
      if (settings) settings.open = false;
      qs(".feedback-output-card")?.scrollIntoView({ block: "nearest" });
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
      qs(".feedback-toolbar")?.scrollIntoView({ block: "nearest" });
      if (!apiContext.demoMode || persisted) showNotice(apiContext.demoMode ? "Уроки и даты сохранены на этом устройстве" : "Расписание сохранено на сервере и привязано к вашему аккаунту преподавателя");
    } else if (event.target.id === "feedbackSeriesForm") {
      if (!event.target.reportValidity()) return;
      const values = new FormData(event.target);
      const editor = feedbackCaptureSchedule();
      const rows = feedbackSeries(editor.course, values.get("startDate"), values.get("firstLesson"), values.get("firstNumber"), values.get("count"), values.get("interval"), feedbackState.catalog, values.get("pattern") === "weekdays" ? values.getAll("weekdays") : null);
      if (!await requestConfirmation({ title: "Составить новое расписание?", message: "Новые даты и темы заменят все занятия группы, в том числе повторы и свои темы. После проверки нажмите «Сохранить».", confirmLabel: "Применить даты", cancelLabel: "Оставить как есть" })) return;
      const cadence = values.get("pattern") === "weekdays" ? { kind: "weekdays", weekdays: values.getAll("weekdays").map(Number) }
        : { kind: "interval", interval: Number(values.get("interval")) };
      feedbackState.ui.seriesOpen = false;
      feedbackState.editorUndo = structuredClone(editor); feedbackState.editor = { ...editor, rows, cadence }; feedbackState.editorDirty = true; feedbackRedrawEditor();
    } else if (event.target.id === "feedbackRepeatForm") {
      const editor = feedbackCaptureSchedule();
      feedbackValidateSchedule(editor, feedbackState.catalog);
      const sourceId = new FormData(event.target).get("repeatRow");
      const next = feedbackInsertRepeat(editor, sourceId);
      feedbackValidateSchedule(next, feedbackState.catalog);
      qs("#feedbackRepeatDialog").close();
      feedbackState.editorUndo = structuredClone(editor);
      feedbackState.editor = next; feedbackState.editorDirty = true; feedbackRedrawEditor();
      feedbackCenterLesson(next.rows[next.rows.findIndex((row) => row.id === sourceId) + 1].id);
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
    if (!await feedbackChangeGroup(feedbackState.group, event.target.value)) event.target.value = feedbackState.rowId;
    return;
  }
  if (event.target.id === "feedbackScheduleSearch") return;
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
        feedbackState.editor = next; feedbackState.editorDirty = true; feedbackRedrawEditor({ keepSearch: true });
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
    if (event.target.name === "lesson") {
      const id = event.target.closest("[data-feedback-schedule-row]").dataset.feedbackScheduleRow;
      feedbackRedrawEditor();
      feedbackCenterLesson(id);
    }
    if (event.target.name === "number") {
      qs("[data-feedback-jump] span").textContent = `К уроку №${feedbackScheduleAnchor(feedbackState.editor)?.number || ""}`;
    }
    if (event.target.name === "date") {
      event.target.closest(".feedback-row-date").querySelector("span").textContent = feedbackScheduleDay(event.target.value);
      qs('#feedbackScheduleForm [name="firstDate"]').value = feedbackState.editor.rows.find((row) => !row.skipped).date;
    }
  }
  if (event.target.closest("#feedbackComposeForm") && event.target.name) {
    const field = event.target.name;
    if (["course", "lesson"].includes(field) && feedbackState.manualBody !== null) {
      if (!await requestConfirmation({ title: "Заменить описание занятия?", message: "После смены материала в описание подставится текст нового занятия.", confirmLabel: "Заменить", cancelLabel: "Оставить" })) {
        event.target.value = feedbackState[field] ?? "";
        return;
      }
      feedbackState.manualBody = null;
    }
    feedbackReadForm();
    if (field === "coins") feedbackUpdateCoins();
    else if (field === "absent" || field === "extraAbsent") feedbackUpdateAttendance();
    else if (field === "body" || field === "includePlatform") return;
    else {
      feedbackState.stale = Boolean(feedbackState.generated);
      if (field === "course") {
        feedbackState.lesson = 1;
        const row = feedbackState.group && feedbackSchedule(feedbackState.group).rows.find((item) => item.id === feedbackState.rowId);
        feedbackState.offset = row ? row.number - 1 : 0;
        feedbackState.customTopic = "";
      }
      if (field === "lesson" && !feedbackState.edited && feedbackValidDate(feedbackState.date)) feedbackGenerate();
      if (field === "lesson" || field === "course") {
        await renderFeedback();
        qs(`#feedbackComposeForm [name="${field}"]`)?.focus({ preventScroll: true });
        return;
      }
    }
    feedbackSyncMessageUi();
  }
});

// Group typing in one field into one undo step.
let feedbackEditedField = null;
document.addEventListener("focusout", (event) => {
  if (feedbackEditedField === event.target) feedbackEditedField = null;
});
document.addEventListener("input", (event) => {
  if (!canAccessFeedback() || feedbackState.scheduleSaving) return;
  if (event.target.id === "feedbackScheduleSearch") {
    feedbackFilterSchedule(event.target.value);
    return;
  }
  if (event.target.closest("#feedbackScheduleForm")) {
    if (["firstDate", "skipped", "course"].includes(event.target.name)) return;
    if (event.target.name === "date" && event.target.closest("[data-feedback-schedule-row]").dataset.feedbackScheduleRow === feedbackState.editor.rows.find((row) => !row.skipped)?.id) return;
    if (feedbackEditedField !== event.target) {
      feedbackState.editorUndo = structuredClone(feedbackState.editor);
      feedbackEditedField = event.target;
    }
    feedbackState.editorDirty = true; feedbackState.editor = feedbackCaptureSchedule();
  }
  if (event.target.id === "feedbackText") {
    feedbackState.text = event.target.value; feedbackState.edited = true;
    feedbackSyncMessageUi();
  }
});

document.addEventListener("click", async (event) => {
  if (!canAccessFeedback() || feedbackState.scheduleSaving) return;
  const button = event.target.closest("button"); if (!button) return;
  const data = button.dataset;
  try {
    if (data.feedbackGroup) {
      if (await feedbackChangeGroup(data.feedbackGroup) && "feedbackNext" in data) {
        const desk = qs(".feedback-automatic");
        const inset = parseFloat(getComputedStyle(qs(".feedback-toolbar")).top);
        const offset = desk.getBoundingClientRect().top - inset - 8;
        if (offset < -1) window.scrollBy({top: offset, behavior: "instant"});
        qs("[data-feedback-next]")?.focus({ preventScroll: true });
      }
    } else if ("feedbackManage" in data || "feedbackCollapse" in data) {
      if (feedbackState.managing && !await feedbackCanLeaveEditor()) return;
      if (feedbackState.editorDirty) {
        feedbackState.editor = structuredClone(feedbackSchedule(feedbackState.group));
        feedbackState.editorDirty = false;
        feedbackState.editorUndo = null;
      }
      feedbackState.managing = "feedbackManage" in data;
      await renderFeedback();
      if (feedbackState.managing) {
        qs("#feedbackScheduleSettings")?.scrollIntoView({ block: "start", behavior: "instant" });
        feedbackCenterLesson();
      }
      qs(feedbackState.managing ? "[data-feedback-collapse]" : "[data-feedback-manage]")?.focus({ preventScroll: true });
    } else if ("feedbackCalendar" in data) {
      qs("#feedbackCalendar").showModal();
      qs(".feedback-weeks .is-active")?.scrollIntoView({ block: "center" });
    } else if ("feedbackCloseCalendar" in data) {
      qs("#feedbackCalendar").close();
    } else if ("feedbackRebuild" in data) {
      qs("#feedbackComposeForm").requestSubmit();
    } else if ("feedbackJump" in data) {
      feedbackFilterSchedule("");
      const active = feedbackScheduleAnchor(feedbackState.editor);
      if (active) feedbackCenterLesson(active.id);
    } else if ("feedbackResetSearch" in data) {
      feedbackFilterSchedule("");
      qs("#feedbackScheduleSearch")?.focus({ preventScroll: true });
    } else if ("feedbackBack" in data || "feedbackContinue" in data) {
      if ("feedbackContinue" in data && !feedbackReadForm(true)) return;
      feedbackState.stage = "feedbackContinue" in data || feedbackState.stage === "result" ? "content" : "lesson";
      await renderFeedback();
      qs(".feedback-manual").scrollIntoView({ block: "nearest" });
    } else if ("feedbackClearAbsent" in data) {
      qsa('#feedbackComposeForm [name="absent"]').forEach((input) => { input.checked = false; });
      qs('#feedbackComposeForm [name="extraAbsent"]').value = "";
      feedbackApplyAttendance();
    } else if (data.feedbackRow || data.feedbackStep || "feedbackCurrent" in data) {
      const rows = feedbackSchedule(feedbackState.group).rows.filter((row) => !row.skipped);
      const index = rows.findIndex((row) => row.id === feedbackState.rowId);
      const id = data.feedbackStep ? rows[index + Number(data.feedbackStep)]?.id : data.feedbackRow;
      if (data.feedbackRow) qs("#feedbackCalendar").close();
      if (!await feedbackChangeGroup(feedbackState.group, id)) return;
      const navigation = data.feedbackStep ? `[data-feedback-step="${data.feedbackStep}"]`
        : "#feedbackActiveLesson";
      qs(navigation)?.focus({ preventScroll: true });
    } else if (data.feedbackTab) {
      if (data.feedbackTab === feedbackState.tab || !await feedbackCanLeaveEditor()) return;
      if (data.feedbackTab && data.feedbackTab !== "manual" && feedbackState.tab === "manual"
        && ((feedbackState.edited && feedbackState.text.trim()) || feedbackState.manualBody !== null)
        && !await requestConfirmation({ title: "Закрыть сообщение?", message: "Скопируйте текст, чтобы сохранить ручные правки.", confirmLabel: "Перейти", cancelLabel: "Остаться" })) return;
      if (feedbackState.editorDirty) {
        feedbackState.editor = feedbackState.group ? structuredClone(feedbackSchedule(feedbackState.group)) : null;
        feedbackState.editorDirty = false;
      }
      feedbackReadForm();
      feedbackRememberMessage();
      feedbackState.tab = data.feedbackTab;
      Object.assign(feedbackState, { managing: false, stage: "lesson", includePlatform: true, manualBody: null });
      if (data.feedbackTab === "manual") {
        Object.assign(feedbackState, {
          group: "", rowId: "", customTopic: "", lesson: feedbackState.lesson || 1, offset: 0,
          course: feedbackState.course || Object.keys(feedbackState.catalog)[0], repeat: false,
          absent: [], extraAbsent: "", text: "", generated: null, edited: false, stale: false,
          mode: feedbackState.coins ? "group" : "online",
        });
      }
      await renderFeedback();
    } else if ("feedbackAddGroup" in data) {
      if (!await feedbackCanLeaveEditor()) return;
      qs("#feedbackGroupDialog").showModal(); qs('#feedbackGroupForm [name="name"]').focus();
    } else if ("feedbackCloseGroup" in data) qs("#feedbackGroupDialog").close();
    else if ("feedbackRetry" in data) await renderFeedback();
    else if ("feedbackCopy" in data) {
      if (!feedbackState.text.trim() || feedbackState.stale) return;
      try {
        const message = feedbackState.text;
        await navigator.clipboard.writeText(message);
        if (!button.isConnected || message !== feedbackState.text) return;
        button.classList.add("is-copied");
        button.setAttribute("aria-label", "Сообщение скопировано");
        window.setTimeout(() => {
          button.classList.remove("is-copied");
          button.removeAttribute("aria-label");
        }, 1600);
      }
      catch { qs("#feedbackText")?.focus(); qs("#feedbackText")?.select(); showNotice("Выделили текст — скопируйте его вручную"); }
    } else if ("feedbackAddCustom" in data) {
      const editor = feedbackCaptureSchedule();
      feedbackValidateSchedule(editor, feedbackState.catalog);
      feedbackState.editorUndo = structuredClone(editor);
      feedbackState.editor = feedbackAppendLesson(editor);
      feedbackState.editorDirty = true; feedbackRedrawEditor();
      feedbackCenterLesson(feedbackState.editor.rows.at(-1).id);
      const input = qs('[data-feedback-schedule-row]:last-child [name="topic"]');
      input?.focus({ preventScroll: true }); input?.select();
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
  if (event.target.id === "feedbackScheduleSearch") return;
  if (event.target.closest("#feedbackScheduleForm")) feedbackShowScheduleStatus();
  if (event.type === "input" && event.target.closest("#feedbackComposeForm")) {
    const field = event.target.name;
    if (field === "body" || field === "includePlatform") {
      if (field === "body") feedbackState.manualBody = event.target.value;
      else feedbackState.includePlatform = event.target.checked;
      feedbackState.stale = Boolean(feedbackState.generated);
      feedbackSyncMessageUi();
    }
    if (field === "extraAbsent") {
      feedbackReadForm();
      feedbackUpdateAttendance();
      feedbackSyncMessageUi();
    }
  }
  if (event.target.closest("#feedbackSeriesForm")) feedbackUpdateSeriesControls();
  feedbackCaptureUi(); feedbackPersist();
});
document.addEventListener("toggle", (event) => {
  if (!event.target.isConnected || !event.target.matches(".feedback-series-settings, .feedback-message-settings")) return;
  feedbackCaptureUi(); feedbackPersist();
}, true);
document.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && event.target.id === "feedbackScheduleSearch") {
    event.preventDefault();
    qs("[data-feedback-schedule-row]:not([hidden]) [name=date]")?.focus();
    return;
  }
  if (event.key === "Enter" && event.target.matches('#feedbackAttendance [name="extraAbsent"]')) {
    event.preventDefault();
    event.target.blur();
  }
});
document.addEventListener("invalid", (event) => {
  if (event.target.closest("[data-feedback-schedule-row][hidden]")) feedbackFilterSchedule("");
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
  const strip = event.target.closest?.(".feedback-group-grid");
  if (!strip || event.ctrlKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
  const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? strip.clientWidth : 1);
  if (!delta || (delta < 0 && strip.scrollLeft <= 0) || (delta > 0 && strip.scrollLeft >= strip.scrollWidth - strip.clientWidth - 1)) return;
  event.preventDefault(); strip.scrollLeft += delta;
}, { passive: false });
