// Presentation only. Schedule data, text generation and drafts live in app-feedback.js.
function feedbackViews(groups) {
  const tabs = [["groups", "По группам", "users"], ["manual", "Вручную", "square-pen"]];
  const tab = feedbackState.tab;
  const content = tab === "manual" ? feedbackManualMarkup()
    : feedbackState.managing ? (feedbackState.rowId ? feedbackGroupWorkspace(groups) : "") + feedbackManagementMarkup(groups)
    : groups.length ? feedbackGroupWorkspace(groups)
    : `<section class="feedback-no-group"><h2>Пока нет групп</h2>
      <p>Добавьте группу или подготовьте сообщение вручную.</p>${feedbackAddGroupButton()}</section>`;
  return `<div class="feedback-tabs" role="tablist" aria-label="Обратная связь">
    ${tabs.map(([id, title, icon]) => `<button id="feedbackTab-${id}" type="button" role="tab"
      aria-selected="${tab === id}" tabindex="${tab === id ? 0 : -1}" aria-controls="feedbackTabPanel"
      data-feedback-tab="${id}"><i data-lucide="${icon}"></i>${title}</button>`).join("")}
    </div><div id="feedbackTabPanel" role="tabpanel" aria-labelledby="feedbackTab-${tab}">
      ${content}
    </div>${feedbackGroupDialogMarkup()}`;
}

function feedbackCopyButton(disabled = false) {
  return `<button type="button" class="primary-action" data-feedback-copy ${disabled ? "disabled" : ""}>
    <i data-lucide="copy"></i>Скопировать</button>`;
}

function feedbackGroupWorkspace(groups) {
  const { group, course, rowId } = feedbackState;
  const schedule = feedbackSchedule(group);
  const number = groups.indexOf(group) + 1;
  const next = groups.length > 1 ? groups[number % groups.length] : "";
  const ready = Boolean(course && rowId);
  const roster = feedbackGroupStudents();
  return `<div class="feedback-automatic" ${feedbackState.managing ? "hidden" : ""}>
    <div class="feedback-toolbar">
      <label class="fb-picker fb-group" title="${escapeHtml(group)}">
        <span class="fb-progress" aria-hidden="true">${number}<small>из ${groups.length}</small></span>
        <span class="fb-selection" aria-live="polite">
          <strong>${escapeHtml(group)}</strong>
          <small>${escapeHtml(schedule.course || "Курс не выбран")}</small>
        </span>
        <i data-lucide="chevrons-up-down"></i>
        <select id="feedbackGroupSelect" aria-label="Группа">${groups.map((name) =>
          `<option value="${escapeHtml(name)}" ${name === group ? "selected" : ""}>${escapeHtml(name)} · ${escapeHtml(feedbackSchedule(name).course || "Курс не выбран")}</option>`).join("")}
        </select>
      </label>
      <button type="button" class="fb-schedule-link" data-feedback-manage title="Расписание" aria-label="Расписание">
        <i data-lucide="calendar-days"></i><span>Расписание</span>
      </button>
      <div class="fb-commands">
        ${next ? `<button type="button" class="secondary-action" data-feedback-next data-feedback-group="${escapeHtml(next)}" title="${escapeHtml(next)}">Следующая группа<i data-lucide="arrow-right"></i></button>` : ""}
        ${feedbackCopyButton(!ready)}
      </div>
    </div>
    ${!course ? feedbackAssignCourseMarkup() : !rowId ? `<div class="feedback-no-group"><h2>Нет активных занятий</h2>
      <p>Добавьте занятие в расписание или снимите отметку о пропуске.</p></div>`
      : `<form id="feedbackComposeForm" class="fb-desk" novalidate>
        <aside class="fb-context">
          ${feedbackLessonNavigation(schedule)}
          ${feedbackAttendanceMarkup(roster)}
        </aside>
        ${feedbackOutputMarkup()}
      </form>`}
  </div>`;
}

function feedbackLessonNavigation(schedule) {
  const rows = schedule.rows.filter(row => !row.skipped);
  const index = rows.findIndex(row => row.id === feedbackState.rowId);
  const lesson = rows[index];
  if (!lesson) return "";
  const current = feedbackCurrentRow(schedule, feedbackToday());
  const title = row => `Урок ${row.number} · ${feedbackDateLabel(row.date)}${row.repeat ? " · Повтор" : ""}`;
  const topic = row => escapeHtml(feedbackRowTopic(schedule.course, row));
  const step = direction => {
    const label = direction < 0 ? "Предыдущее занятие" : "Следующее занятие";
    return `<button type="button" class="fb-step" data-feedback-step="${direction}"
      aria-label="${label}" title="${label}" ${rows[index + direction] ? "" : "disabled"}>
      <i data-lucide="chevron-${direction < 0 ? "left" : "right"}"></i></button>`;
  };
  return `<section class="fb-lesson">
    <div class="feedback-lesson-nav">
      ${step(-1)}
      <label class="fb-picker">
        <span class="fb-selection"><small>${title(lesson)}</small><strong>${topic(lesson)}</strong></span>
        <i data-lucide="chevron-down"></i>
        <select id="feedbackActiveLesson" aria-label="Занятие">
          ${rows.map(row => `<option value="${escapeHtml(row.id)}" ${row === lesson ? "selected" : ""}>${title(row)} · ${topic(row)}</option>`).join("")}
        </select>
      </label>
      ${step(1)}
    </div>
    ${current && current !== lesson ? '<button type="button" class="feedback-link" data-feedback-current>К актуальному занятию</button>' : ""}
    <dialog id="feedbackCalendar" class="feedback-repeat-dialog" aria-label="Все занятия">
      <div class="feedback-inline-actions"><h2>Занятия группы</h2>
        <button type="button" class="feedback-link" data-feedback-close-calendar>Закрыть</button></div>
      <div class="feedback-weeks">${rows.map(row => `<button type="button" data-feedback-row="${escapeHtml(row.id)}"
        aria-pressed="${row === lesson}" class="${row === lesson ? "is-active" : ""}">
        <strong>Урок ${row.number} · ${feedbackDateLabel(row.date)}
          ${row.repeat ? '<span class="feedback-repeat-badge">Повторение</span>' : ""}</strong>
        <span class="feedback-lesson-topic">${topic(row)}</span></button>`).join("")}</div>
    </dialog>
  </section>`;
}

function feedbackAttendanceMarkup(roster) {
  return `<section id="feedbackAttendance" class="feedback-attendance" aria-labelledby="feedbackAttendanceTitle">
    <h2 id="feedbackAttendanceTitle">Отсутствующие <span data-feedback-count aria-live="polite"></span></h2>
    <details class="feedback-message-settings">
      <summary aria-label="Настройки сообщения"><i data-lucide="sliders-horizontal"></i>Настройки</summary>
      <div class="feedback-settings-body">
        ${feedbackLessonFields()}
        <div class="feedback-inline-actions">
          <button type="button" class="feedback-link" data-feedback-calendar>Все занятия</button>
          <button type="submit" class="secondary-action feedback-generate">Сформировать заново</button>
        </div>
      </div>
    </details>
    ${roster.length ? `<div class="feedback-student-chips">${roster.map(({name}) =>
      `<label><input type="checkbox" name="absent" value="${escapeHtml(name)}" ${feedbackState.absent.includes(name) ? "checked" : ""}>
        <span><i data-lucide="check"></i>${escapeHtml(name)}</span></label>`).join("")}</div>` : ""}
    <div class="feedback-extra-names">
      ${feedbackExtraNames(roster.length ? "Другие имена" : "Имена через запятую")}
      <button type="button" class="feedback-link" data-feedback-clear-absent>Сбросить</button>
    </div>
  </section>`;
}

function feedbackOutputMarkup() {
  const manual = feedbackState.tab === "manual";
  return `<section class="feedback-output-card" aria-label="Сообщение родителям">
    <header class="fb-paper-heading">
      <span class="fb-paper-icon"><i data-lucide="message-square-text"></i></span>
      <div><h2>Сообщение родителям</h2><span id="feedbackOutputMeta" aria-live="polite"></span></div>
    </header>
    <div class="feedback-stale-note" role="status" hidden>
      <span>Занятие изменилось. Обновите текст перед копированием.</span>
      <button type="button" class="feedback-link" data-feedback-rebuild>Обновить</button>
    </div>
    <textarea id="feedbackText" class="feedback-text" maxlength="20000" aria-label="Текст сообщения для родителей"
      placeholder="Напишите сообщение родителям">${escapeHtml(feedbackState.text)}</textarea>
    ${manual ? `<div class="feedback-inline-actions fb-finish">
      <button type="button" class="feedback-link" data-feedback-back><i data-lucide="arrow-left"></i>К содержанию</button>
      <button class="feedback-link" type="submit" data-feedback-regenerate>Заново</button>
      ${feedbackCopyButton()}
    </div>` : ""}
  </section>`;
}

function feedbackLessonFields() {
  const { course, lesson, date, repeat, tab } = feedbackState;
  const material = feedbackState.catalog[course]?.[lesson - 1];
  return `<div class="feedback-fields">
    <label>Курс<select name="course" id="feedbackCourse">${feedbackCourseOptions(course)}</select></label>
    <label>Дата занятия<input type="date" name="date" min="2000-01-01" max="2100-12-31" required value="${escapeHtml(date)}"></label>
    <label>Материал курса<select name="lesson" id="feedbackLesson">${feedbackLessonOptions(course, lesson)}</select></label>
    ${repeat ? '<span class="feedback-repeat-badge">Повторение</span>' : ""}
    ${!material ? (tab === "manual" ? "<p>Добавьте своё описание на следующем шаге.</p>" : "") : tab === "groups"
      ? `<details class="feedback-material"><summary><i data-lucide="book-open"></i>Материал занятия</summary>
        <p>${escapeHtml(material.educational_results)}</p></details>` : ""}
  </div>`;
}

function feedbackManualMarkup() {
  const { stage, coins, includePlatform } = feedbackState;
  const steps = [["lesson", "Занятие"], ["content", "Содержание"], ["result", "Сообщение"]];
  const current = steps.findIndex(([id]) => stage === id);
  const panel = id => `data-feedback-stage="${id}" ${id === stage ? "" : "hidden"}`;
  return `<form id="feedbackComposeForm" class="feedback-manual" novalidate>
    <ol class="feedback-progress" aria-label="Создание сообщения">
      ${steps.map(([id,title], index) => `<li ${stage === id ? 'aria-current="step"' : ""} class="${index < current ? "is-complete" : ""}">
        <span>${index < current ? '<i data-lucide="check"></i>' : index + 1}</span>${title}</li>`).join("")}
    </ol>
    <section class="feedback-manual-page" ${panel("lesson")}>
      <h2>Выберите занятие</h2>
      ${feedbackLessonFields()}
      <button type="button" class="primary-action" data-feedback-continue>К содержанию<i data-lucide="arrow-right"></i></button>
    </section>
    <section class="feedback-manual-page" ${panel("content")}>
      <label>Что делали на занятии?
        <textarea name="body" id="feedbackBody" rows="7" maxlength="14000" placeholder="Чему научились ребята?">${escapeHtml(feedbackManualBody())}</textarea>
      </label>
      <label>Кого не было?${feedbackExtraNames()}</label>
      <div class="feedback-options">
        <label class="feedback-checkbox"><input type="checkbox" name="coins" ${coins ? "checked" : ""}>Упомянуть начисление астрокоинов</label>
        <label class="feedback-checkbox"><input type="checkbox" name="includePlatform" ${includePlatform ? "checked" : ""}>Напомнить о материалах на платформе</label>
      </div>
      <div class="feedback-inline-actions">
        <button type="button" class="feedback-link" data-feedback-back><i data-lucide="arrow-left"></i>Назад</button>
        <button type="submit" class="primary-action feedback-generate">Собрать сообщение</button>
      </div>
    </section>
    <div ${panel("result")}>${feedbackOutputMarkup()}</div>
  </form>`;
}

function feedbackManagementMarkup(groups) {
  const { group, course } = feedbackState;
  return `<section id="feedbackScheduleSettings" class="feedback-schedule-settings">
    <div class="feedback-inline-actions">
      <button type="button" class="feedback-link" data-feedback-collapse><i data-lucide="arrow-left"></i>К сообщению</button>
      ${feedbackAddGroupButton()}
    </div>
    <div class="feedback-group-grid" aria-label="Группы">${groups.map(name =>
      `<button type="button" data-feedback-group="${escapeHtml(name)}" aria-pressed="${name === group}"
        class="feedback-group-card ${name === group ? "is-active" : ""}">
        <i data-lucide="${feedbackCustomGroup(name) ? "user-plus" : "users"}"></i>
        <span><strong>${escapeHtml(name)}</strong><small>${escapeHtml(feedbackSchedule(name).course || "Курс не выбран")}</small></span>
        <span class="feedback-group-size">${feedbackGroupStudents(name).length}</span>
      </button>`).join("")}</div>
    ${course ? `<div id="feedbackScheduleEditor">${feedbackScheduleEditorMarkup()}</div>` : feedbackAssignCourseMarkup()}
  </section>`;
}
