const cityBankRequests = new Set();
const cityBankErrors = new Map();

function citySettingsLink(label, icon, attribute) {
  return `
    <button class="city-setting-link" type="button" ${attribute}>
      <i data-lucide="${icon}" aria-hidden="true"></i><span>${label}</span>
      <i data-lucide="chevron-right" aria-hidden="true"></i>
    </button>
  `;
}

function renderCitySettingsPanel() {
  const panel = qs("#adminPanel");
  if (!panel) return;
  if (!state.hasAccess || state.role !== "admin") {
    panel.replaceChildren();
    return;
  }
  const city = state.currentTenant?.city_name || state.currentTenant?.tenant_name || "";
  panel.innerHTML = `
    <div class="city-settings-grid">
      ${city ? `<div class="city-settings-scope"><i data-lucide="map-pin" aria-hidden="true"></i>${escapeHtml(city)}</div>` : ""}
      <section class="city-setting" data-city-setting="bank">
        <h3><i data-lucide="landmark" aria-hidden="true"></i>Ставка в банке</h3>
        <div data-city-bank-settings></div>
      </section>
      <section class="city-setting" data-city-setting="access">
        <h3><i data-lucide="calendar-clock" aria-hidden="true"></i>Доступ после выбытия</h3>
        ${studentAccessPolicyEditor({ embedded: true })}
      </section>
      <nav class="city-setting-links" aria-label="Управление городом">
        ${citySettingsLink("Правила начисления астрокоинов", "circle-plus", "data-city-accrual-rules")}
        ${citySettingsLink("Сотрудники и уведомления", "users", 'data-admin-tab="staff"')}
        ${citySettingsLink("Импорт учеников и групп", "file-up", 'data-admin-tab="crm"')}
        ${citySettingsLink("Связи с MAX", "link-2", 'data-admin-tab="contacts"')}
        ${citySettingsLink("Товары и остатки", "store", 'data-admin-tab="products"')}
        ${citySettingsLink("Склады", "warehouse", 'data-admin-tab="warehouses"')}
        ${citySettingsLink("Площадки для рассылок", "map-pin", "data-city-broadcast-venues")}
        ${state.collectionOffersEnabled ? citySettingsLink("Варианты сбора", "piggy-bank", "data-city-collection-offers") : ""}
      </nav>
    </div>
  `;
  renderCityBankSettings();
  if (state.view === "admin") void loadCityBankSettings();
  refreshIcons();
}

function cityBankContextKey() {
  return JSON.stringify([apiContext.maxUserId, apiContext.tenantSlug]);
}

function renderCityBankSettings() {
  const root = qs("[data-city-bank-settings]");
  if (!root) return;
  const error = cityBankErrors.get(cityBankContextKey());
  root.innerHTML = state.bankSettings
    ? bankRateForm(state.bankSettings, "cityBankRateForm")
    : error
      ? `<p class="city-setting-error" role="status">${escapeHtml(error)}</p>
        <button type="button" class="secondary-action" data-city-bank-retry>Повторить</button>`
      : '<p class="city-setting-status" role="status">Загружаем ставку…</p>';
}

async function loadCityBankSettings(retry = false) {
  const key = cityBankContextKey();
  if (state.bankSettings || cityBankRequests.has(key) || (cityBankErrors.has(key) && !retry)) return;
  cityBankErrors.delete(key);
  cityBankRequests.add(key);
  renderCityBankSettings();
  try {
    const settings = await fetchBankSettings();
    if (key === cityBankContextKey() && !state.bankSettings) state.bankSettings = settings;
  } catch (error) {
    cityBankErrors.set(key, error.message || "Не удалось загрузить ставку");
  } finally {
    cityBankRequests.delete(key);
    if (key === cityBankContextKey()) renderCityBankSettings();
  }
}

function openCityBroadcastVenues() {
  setView("broadcasts");
  qs('[data-broadcast-step="1"]')?.click();
  qs("#broadcastVenueTitle")?.scrollIntoView({ block: "center" });
}

async function openCityCollectionOffers(button) {
  const key = pizzaContextKey();
  const tenantSlug = apiContext.tenantSlug;
  button.disabled = true;
  try {
    if (pizzaState.context !== key || !pizzaState.board?.director) await pizzaLoad(true);
    if (key !== pizzaContextKey() || tenantSlug !== apiContext.tenantSlug || !button.isConnected) return;
    if (pizzaState.context === key && pizzaState.board?.director) pizzaOffersDialog();
    else showNotice(pizzaState.error || "Варианты сбора пока недоступны", "danger");
  } catch (error) {
    if (tenantSlug === apiContext.tenantSlug) showNotice(error.message, "danger");
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  const button = event.target.closest("button");
  if (!button?.closest(".city-settings-grid")) return;
  if ("cityBankRetry" in button.dataset) void loadCityBankSettings(true);
  if ("cityAccrualRules" in button.dataset) openAccrualRulesDialog();
  if ("cityBroadcastVenues" in button.dataset) openCityBroadcastVenues();
  if ("cityCollectionOffers" in button.dataset) void openCityCollectionOffers(button);
});
