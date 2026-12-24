// Pure validation and schedule helpers for the local feedback workspace.
function feedbackResolveCourse(value, catalog) {
  const aliases = {
    "Python Start 1 год": "Питон Старт 1-й год",
    "Python Start 2 год": "Питон Старт 2-й год",
    "Питон Старт 2й год": "Питон Старт 2-й год",
    "Python Pro 1 год": "Питон Профессиональный 1-й год",
    "Python Pro 2 год": "Питон Профессиональный 2-й год",
    "Геймдизайн NEW": "Геймдизайн",
    "Геймдизайн OLD": "Геймдизайн",
    "Создание сайтов": "Создание веб-сайтов",
    "ОЛИП": "Основы логики и программирования",
    "Визуальное программирование 1 год": "Визуальное программирование",
  };
  const normalize = (name) => String(name || "").normalize("NFC").trim().replace(/\s+/g, " ").toLocaleLowerCase("ru-RU");
  const name = normalize(value);
  const alias = Object.keys(aliases).find((item) => normalize(item) === name);
  return Object.keys(catalog).find((item) => normalize(item) === normalize(alias ? aliases[alias] : value)) || "";
}

function feedbackValidDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  if (value < "2000-01-01" || value > "2100-12-31") return false;
  const date = new Date(`${value}T12:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function feedbackInteger(value, min, max, label) {
  const number = Number(value);
  if (!["number", "string"].includes(typeof value) || String(value).trim() === ""
    || !Number.isSafeInteger(number) || number < min || number > max) {
    throw new Error(`Проверьте поле «${label}»`);
  }
  return number;
}

function feedbackValidateMessage(input, catalog) {
  if (!input || typeof input !== "object" || !Object.hasOwn(catalog, input.course)) {
    throw new Error("Выберите курс из списка");
  }
  const lesson = input.lesson === null ? null : feedbackInteger(input.lesson, 1, catalog[input.course].length, "Материал урока");
  const offset = feedbackInteger(input.offset, -99, 999, "Смещение номера");
  const number = (lesson || 0) + offset;
  if (!Number.isSafeInteger(number) || number < 1 || number > 999) throw new Error("Номер занятия должен быть от 1 до 999");
  if (!feedbackValidDate(input.date)) throw new Error("Укажите существующую дату занятия с 2000 по 2100 год");
  if (!["group", "online", "individual"].includes(input.mode)) throw new Error("Выберите формат занятия");
  return { lesson, offset, number };
}

function feedbackUniqueNames(values) {
  const names = new Map();
  for (const value of values) {
    if (typeof value !== "string") continue;
    const name = value.normalize("NFC").trim().replace(/\s+/g, " ").slice(0, 120);
    if (name) names.set(name.toLocaleLowerCase("ru-RU"), names.get(name.toLocaleLowerCase("ru-RU")) || name);
  }
  return [...names.values()].slice(0, 100);
}

function feedbackNewRow(date, lesson, number = lesson) {
  return { id: crypto.randomUUID(), date, lesson, number, repeat: false, skipped: false };
}

const feedbackWeekdayNames = [
  "пн|понедельник(?:ам)?",
  "вт|вторник(?:ам)?",
  "ср|сред(?:а|у|е|ам)",
  "чт|четверг(?:ам)?",
  "пт|пятниц(?:а|у|е|ам)",
  "сб|суббот(?:а|у|е|ам)",
  "вс|воскресень(?:е|я|ю|ям)",
].map((names) => new RegExp(`(?:^|[^\\p{L}\\d])(?:${names})(?=$|[^\\p{L}])`, "iu"));

function feedbackScheduleWeekday(schedule) {
  const weekdays = schedule?.cadence?.weekdays;
  if (schedule?.cadence?.kind === "weekdays" && weekdays?.length) {
    return Math.min(...weekdays.map((day) => (day + 6) % 7));
  }
  const counts = Array(7).fill(0);
  for (const row of schedule?.rows || []) {
    if (row.skipped || !feedbackValidDate(row.date)) continue;
    const weekday = new Date(`${row.date}T12:00:00Z`).getUTCDay();
    counts[(weekday + 6) % 7]++;
  }
  const highestCount = Math.max(...counts);
  return highestCount ? counts.indexOf(highestCount) : 7;
}

function feedbackGroupOrder(group, schedule) {
  const day = feedbackWeekdayNames.findIndex((pattern) => pattern.test(group));
  const time = /(?:^|[^\d])([01]?\d|2[0-3])[:-]([0-5]\d)(?!\d)/.exec(group);
  return [
    day >= 0 ? day : feedbackScheduleWeekday(schedule),
    time ? Number(time[1]) * 60 + Number(time[2]) : 1440,
  ];
}

function feedbackRenumber(rows, firstNumber = 1) {
  let number = firstNumber;
  for (const row of rows) if (!row.skipped) row.number = number++;
  if (number > 1000) throw new Error("Максимальный номер занятия — 999");
}

function feedbackMarkRepeats(schedule) {
  const seen = new Set();
  for (const row of schedule.rows) {
    if (row.skipped) { row.repeat = false; continue; }
    row.repeat = row.lesson != null && seen.has(row.lesson);
    if (row.lesson != null) seen.add(row.lesson);
  }
  return schedule;
}

function feedbackCurrentRow(schedule, today) {
  const active = schedule.rows.filter((row) => !row.skipped);
  return active.filter((row) => row.date <= today).sort((a, b) => b.date.localeCompare(a.date))[0]
    || active[0] || null;
}

function feedbackCadence(schedule) {
  if (schedule.cadence) return schedule.cadence;
  const dates = schedule.rows.filter((row) => !row.skipped).map((row) => row.date);
  const gaps = dates.slice(1).map((value, i) => Math.round((new Date(`${value}T12:00:00Z`) - new Date(`${dates[i]}T12:00:00Z`)) / 86400000));
  if (gaps.length && gaps.filter((gap) => gap === 7).length > gaps.length / 2) return { kind: "interval", interval: 7 };
  if (gaps.length && gaps.every((gap) => gap === gaps[0]) && gaps[0] > 0 && gaps[0] <= 60) return { kind: "interval", interval: gaps[0] };
  const weekdays = [...new Set(dates.map((date) => new Date(`${date}T12:00:00Z`).getUTCDay()))];
  if (weekdays.length > 1 && weekdays.length < 7) return { kind: "weekdays", weekdays };
  return { kind: "interval", interval: 7 };
}

function feedbackInWinterBreak(date) {
  return date >= "2027-01-01" && date <= "2027-01-08";
}

// Keep the group's cadence in both directions, including repeats and undoing skips.
function feedbackStepDate(date, cadence, direction) {
  if (cadence.kind !== "weekdays") {
    do { date = feedbackShiftDate(date, direction * (cadence.interval || 7)); }
    while (feedbackInWinterBreak(date));
    return date;
  }
  if (!cadence.weekdays?.some((day) => Number.isInteger(day) && day >= 0 && day <= 6)) {
    throw new Error("Выберите дни занятий");
  }
  do { date = feedbackShiftDate(date, direction); }
  while (feedbackInWinterBreak(date) || !cadence.weekdays.includes(new Date(`${date}T12:00:00Z`).getUTCDay()));
  return date;
}

function feedbackNextDate(date, cadence) {
  return feedbackStepDate(date, cadence, 1);
}

function feedbackPreviousDate(date, cadence) {
  return feedbackStepDate(date, cadence, -1);
}

// Remove holiday slots once. Keep actual dates after the break (including manual
// transfers), extend only the tail, and keep lessons on the same day together.
function feedbackMoveWinterLessons(schedule) {
  const dates = [...new Set(schedule.rows.filter((row) => !row.skipped).map((row) => row.date))];
  if (!dates.some(feedbackInWinterBreak)) return schedule;
  const cadence = feedbackCadence(schedule);
  const slots = dates.filter((date) => !feedbackInWinterBreak(date));
  let last = dates.at(-1);
  while (slots.length < dates.length) {
    last = feedbackNextDate(last, cadence);
    slots.push(last);
  }
  const changes = new Map(dates.map((date, index) => [date, slots[index]]));
  return { ...schedule, rows: schedule.rows.map((row) =>
    row.skipped ? row : { ...row, date: changes.get(row.date) }) };
}

function feedbackRedistribute(schedule, before) {
  const active = before.rows.filter((row) => !row.skipped);
  if (!schedule.rows.some((row) => !row.skipped)) throw new Error("Оставьте включённым хотя бы одно занятие");
  const cadence = feedbackCadence(before);
  let index = 0;
  let last = active[0]?.date || feedbackToday();
  for (const row of schedule.rows) if (!row.skipped) {
    const previousIndex = active.findIndex((item) => item.id === row.id);
    if (previousIndex < 0) row.date = index ? feedbackNextDate(last, cadence) : last;
    else {
      row.date = active[previousIndex].date;
      const delta = index - previousIndex;
      for (let step = 0; step < Math.abs(delta); step++) row.date = delta > 0 ? feedbackNextDate(row.date, cadence) : feedbackPreviousDate(row.date, cadence);
      if (!index) row.date = active[0].date;
    }
    last = row.date; index++;
  }
  feedbackRenumber(schedule.rows, before.rows.find((row) => !row.skipped)?.number || 1);
  return feedbackMarkRepeats(schedule);
}

function feedbackChangeCourse(schedule, course, catalog) {
  if (!Object.hasOwn(catalog, course)) throw new Error("Выберите курс из списка");
  const result = structuredClone(schedule);
  result.course = course;
  const count = catalog[course].length;
  result.rows = result.rows.filter((row) => row.lesson == null || (Number.isInteger(row.lesson) && row.lesson >= 1 && row.lesson <= count));
  const custom = result.rows.filter((row) => row.lesson == null);
  result.rows = result.rows.filter((row) => row.lesson != null);
  const present = new Set(result.rows.map((row) => row.lesson));
  let date = result.rows.at(-1)?.date || schedule.rows.find((row) => !row.skipped)?.date || feedbackToday();
  for (let lesson = 1; lesson <= count; lesson++) {
    if (present.has(lesson)) continue;
    if (result.rows.length) date = feedbackShiftDate(date, 7);
    result.rows.push(feedbackNewRow(date, lesson));
  }
  for (const row of custom) { row.date = feedbackShiftDate(result.rows.at(-1).date, 7); result.rows.push(row); }
  if (result.rows.every((row) => row.skipped)) result.rows[0].skipped = false;
  feedbackRedistribute(result, schedule);
  feedbackValidateSchedule(result, catalog);
  return result;
}

function feedbackRebaseSchedule(schedule, date) {
  if (!feedbackValidDate(date)) throw new Error("Укажите дату первого занятия");
  const result = structuredClone(schedule);
  const first = result.rows.find((row) => !row.skipped);
  const difference = (a, b) => Math.round((Date.parse(a) - Date.parse(b)) / 86400000);
  const cadence = feedbackCadence(schedule);
  let days = difference(date, first.date);
  const shifted = cadence.kind === "weekdays"
    ? { ...cadence, weekdays: cadence.weekdays.map((day) => ((day + days) % 7 + 7) % 7) }
    : cadence;
  if (result.cadence) result.cadence = shifted;
  // Recalculate the holiday gap for the new anchor instead of moving it into another month.
  let previous, moved;
  for (const row of result.rows) {
    if (row.skipped) { row.date = feedbackShiftDate(row.date, days); continue; }
    if (previous && previous !== row.date) {
      days = difference(feedbackNextDate(moved, shifted), feedbackNextDate(previous, cadence));
    }
    previous = row.date;
    moved = feedbackShiftDate(previous, days);
    if (feedbackInWinterBreak(moved)) moved = feedbackNextDate(moved, shifted);
    row.date = moved;
  }
  return result;
}

function feedbackInsertRepeat(schedule, rowId) {
  const result = structuredClone(schedule);
  if (result.rows.length >= 100) throw new Error("Максимум 100 занятий в расписании");
  const index = result.rows.findIndex((row) => row.id === rowId && !row.skipped && row.lesson != null);
  if (index < 0) throw new Error("Выберите включённое занятие для повторения");
  const source = result.rows[index];
  const added = feedbackNewRow(source.date, source.lesson);
  added.repeat = true;
  result.rows.splice(index + 1, 0, added);
  return feedbackRedistribute(result, schedule);
}

function feedbackAppendLesson(schedule) {
  if (schedule.rows.length >= 100) throw new Error("Максимум 100 занятий в расписании");
  const result = structuredClone(schedule);
  const last = result.rows.filter((row) => !row.skipped).at(-1);
  const number = Math.max(...result.rows.filter((row) => !row.skipped).map((row) => row.number)) + 1;
  feedbackInteger(number, 1, 999, "Номер занятия");
  result.rows.push({ ...feedbackNewRow(feedbackNextDate(last.date, feedbackCadence(schedule)), null, number), topic: "" });
  return result;
}

function feedbackToggleLesson(schedule, rowId, skipped) {
  const result = structuredClone(schedule);
  const index = result.rows.findIndex((row) => row.id === rowId);
  if (index < 0) throw new Error("Занятие не найдено");
  if (result.rows[index].skipped === skipped) return result;
  result.rows[index].skipped = skipped;
  return feedbackRedistribute(result, schedule);
}

function feedbackRemoveLesson(schedule, rowId) {
  const result = structuredClone(schedule);
  if (!result.rows.some((row) => row.id === rowId)) throw new Error("Занятие не найдено");
  result.rows = result.rows.filter((row) => row.id !== rowId);
  return feedbackRedistribute(result, schedule);
}

function feedbackSeries(course, startDate, firstLesson, firstNumber, count, interval, catalog, weekdays = null) {
  if (!Object.hasOwn(catalog, course)) throw new Error("Выберите курс из списка");
  if (!feedbackValidDate(startDate)) throw new Error("Укажите существующую дату первого занятия");
  const first = feedbackInteger(firstLesson, 1, catalog[course].length, "Первый материал");
  const number = feedbackInteger(firstNumber, 1, 999, "Первый номер");
  const total = feedbackInteger(count, 1, 100, "Количество занятий");
  const days = weekdays === null ? null : [...new Set(weekdays.map((day) => feedbackInteger(day, 0, 6, "День недели")))];
  if (days && !days.length) throw new Error("Выберите хотя бы один день недели");
  const step = days ? 1 : feedbackInteger(interval, 1, 60, "Интервал в днях");
  if (first + total - 1 > catalog[course].length || number + total - 1 > 999) {
    throw new Error("Количество занятий выходит за пределы курса или нумерации");
  }
  const cadence = days ? { kind: "weekdays", weekdays: days } : { kind: "interval", interval: step };
  let cursor = startDate;
  if (feedbackInWinterBreak(cursor) || (days && !days.includes(new Date(`${cursor}T12:00:00Z`).getUTCDay()))) {
    cursor = feedbackNextDate(cursor, cadence);
  }
  return Array.from({ length: total }, (_, index) => {
    if (index) cursor = feedbackNextDate(cursor, cadence);
    return feedbackNewRow(cursor, first + index, number + index);
  });
}

function feedbackValidateSchedule(schedule, catalog) {
  if (!schedule || !Object.hasOwn(catalog, schedule.course)) throw new Error("Выберите курс расписания");
  if (!["group", "online", "individual"].includes(schedule.mode)) throw new Error("Выберите формат группы");
  if (!Array.isArray(schedule.rows) || !schedule.rows.length || schedule.rows.length > 100) {
    throw new Error("В расписании должно быть от 1 до 100 занятий");
  }
  const ids = new Set();
  const numbers = new Set();
  let lastDate = "", lastNumber = null;
  for (const row of schedule.rows) {
    if (!row || typeof row.id !== "string" || !row.id || ids.has(row.id)) throw new Error("Занятия должны иметь разные идентификаторы");
    ids.add(row.id);
    const number = feedbackInteger(row.number, 1, 999, "Номер занятия");
    if (row.lesson == null) {
      if (typeof row.topic !== "string" || row.topic.length > 200 || row.repeat) throw new Error("Проверьте тему своего занятия");
    } else feedbackInteger(row.lesson, 1, catalog[schedule.course].length, "Материал урока");
    if (!row.skipped && numbers.has(number)) throw new Error(`Номер занятия ${number} повторяется. Укажите разные номера.`);
    if (!row.skipped) numbers.add(number);
    if (!feedbackValidDate(row.date)) throw new Error(`Проверьте дату занятия №${number}`);
    if (!row.skipped) {
      if (feedbackInWinterBreak(row.date)) throw new Error("С 1 по 8 января 2027 года каникулы. Выберите другую дату занятия.");
      if (lastDate && row.date < lastDate) throw new Error("Дата следующего занятия не может быть раньше предыдущего");
      if (lastNumber !== null && number !== lastNumber + 1) throw new Error("Номера включённых занятий должны идти подряд");
      lastDate = row.date; lastNumber = number;
    }
    if (typeof row.repeat !== "boolean" || typeof row.skipped !== "boolean") throw new Error("Проверьте отметки повторения и отмены");
  }
  if (schedule.rows.every((row) => row.skipped)) throw new Error("Оставьте включённым хотя бы одно занятие");
  return true;
}

function feedbackRestore(raw, catalog, groups) {
  const restored = { schedules: Object.create(null), recovered: 0 };
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) { restored.recovered += 1; return restored; }
  const schedules = raw.schedules && typeof raw.schedules === "object" && !Array.isArray(raw.schedules) ? raw.schedules : {};
  if (raw.schedules && schedules !== raw.schedules) restored.recovered += 1;
  for (const group of groups) {
    if (!Object.hasOwn(schedules, group)) continue;
    const saved = { ...schedules[group], course: feedbackResolveCourse(schedules[group]?.course, catalog) };
    if (!saved.course && saved.rows?.length === 0) continue;
    try {
      let schedule;
      if (Array.isArray(saved?.rows)) {
        schedule = { ...saved, course: saved.course, mode: saved.mode, rows: saved.rows.map((row) => ({
          id: row.id, date: row.date, lesson: row.lesson == null ? null : Number(row.lesson), number: Number(row.number),
          ...(row.lesson == null ? { topic: row.topic ?? "" } : {}),
          repeat: row.repeat, skipped: row.skipped,
        })) };
      } else {
        // Preserve valid settings from the first preview when migrating.
        const anchor = feedbackInteger(saved.anchorLesson, 1, catalog[saved.course]?.length || 0, "Опорный урок");
        const offset = feedbackInteger(saved.offset, -99, 99, "Смещение");
        const first = Math.max(1, 1 - offset);
        const date = new Date(`${saved.anchorDate}T12:00:00Z`);
        if (!feedbackValidDate(saved.anchorDate)) throw new Error("Некорректная дата");
        date.setUTCDate(date.getUTCDate() - (anchor - first) * 7);
        schedule = { course: saved.course, mode: saved.mode, rows: feedbackSeries(saved.course,
          date.toISOString().slice(0, 10), first, first + offset, catalog[saved.course].length - first + 1, 7, catalog) };
      }
      feedbackRenumber(schedule.rows, schedule.rows.find((row) => !row.skipped)?.number || 1);
      feedbackMarkRepeats(schedule);
      schedule = feedbackMoveWinterLessons(schedule);
      feedbackValidateSchedule(schedule, catalog);
      restored.schedules[group] = schedule;
    } catch { restored.recovered += 1; }
  }
  return restored;
}
