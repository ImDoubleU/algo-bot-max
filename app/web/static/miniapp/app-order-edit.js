function canEditOrderItem(order, item) {
  return state.role === "admin" &&
    ["superadmin", "partner_director", "admin"].includes(primaryStaffRole()) &&
    !isTeacherOrderView() && !orderIsFromOtherTenant(order) &&
    order.rawStatus === "awaiting_delivery" && !orderIsFullyPicked(order) &&
    Boolean(item?.warehouseId && item.productId && item.quantity > 0) &&
    (item.fulfillmentType || "warehouse") === "warehouse";
}

async function openOrderItemEditorForRow(order, item) {
  if (state.fulfillmentSaving || !canEditOrderItem(order, item)) return;
  await openOrderDetails(fulfillmentOrderId(order));
  const trigger = qsa("#orderDialog [data-edit-order-item]").find(
    (button) => button.dataset.editOrderItem === (item.id || item.productId),
  );
  if (trigger) await openOrderItemEditor(trigger);
}

async function refreshAfterOrderEdit() {
  const signature = fulfillmentSnapshotSignature();
  const picks = new Map(state.fulfillmentPickDraft);
  try {
    if (!apiContext.demoMode) await refreshOrderAndInventoryState();
  } finally {
    // Both session reload and the stage snapshot invalidate the old row references.
    refreshFulfillmentStageSnapshot();
    if (picks.size && signature === fulfillmentSnapshotSignature()) {
      for (const row of fulfillmentPickingRows(fulfillmentSnapshotOrdersForStage("collect"))) {
        const key = fulfillmentPickRowKey(row);
        const draft = picks.get(key);
        if (draft && draft.item.productId === row.item.productId &&
            draft.item.warehouseId === row.item.warehouseId && draft.item.quantity === row.item.quantity &&
            draft.isPicked !== Boolean(row.item.isPicked)) {
          state.fulfillmentPickDraft.set(key, { ...row, isPicked: draft.isPicked });
        }
      }
    }
  }
}

function orderEditProductRow(product, name, details, price, perUnit = false) {
  const photo = product?.photoThumbnailUrl || product?.photoUrl;
  return `
    <span class="order-detail-thumb">
      ${photo ? `<img loading="lazy" src="${escapeHtml(photo)}" alt="">`
        : `<i data-lucide="${product ? productFallbackIcon(product) : "package"}"></i>`}
    </span>
    <span class="order-edit-name"><strong>${escapeHtml(name)}</strong>
      <small>${escapeHtml(details)}</small>
    </span>
    <strong class="order-edit-price">${price} AC${perUnit ? "/шт." : ""}</strong>
  `;
}

async function openOrderItemEditor(trigger) {
  const dialog = qs("#orderDialog");
  const orderId = dialog.dataset.orderId;
  const order = orders.find((row) => (row.backendId || row.id) === orderId);
  const item = order?.items.find((row) => (row.id || row.productId) === trigger.dataset.editOrderItem);
  if (!order || !canEditOrderItem(order, item)) return;
  const tenant = apiContext.tenantSlug;
  const content = qs("#orderDialogContent");
  const footer = qs("#orderDialogActions");
  const originalPrice = item.unitPrice ?? (item.totalPrice / item.quantity);
  const originalWarehouse = item.warehouseName || "Склад";
  const inOrder = new Set(order.items.map((row) => row.productId));
  const actions = { replace: "Заменить", move: "Сменить склад", remove: "Убрать" };
  let action = "replace";
  let productId = "";
  let pending = null;
  let stale = false;

  content.innerHTML = `
    <div class="order-edit">
      <section id="orderEditForm">
        <div class="order-edit-row order-edit-original">${orderEditProductRow(
          productById(item.productId), item.productName, `${originalWarehouse} · ${item.quantity} шт.`,
          item.totalPrice,
        )}</div>
        <div class="order-edit-tabs" role="group" aria-label="Действие с товаром">
          ${Object.entries(actions).map(([key, label]) =>
            `<button type="button" data-edit-action="${key}" aria-pressed="${action === key}">${label}</button>`,
          ).join("")}
        </div>
        <div class="order-edit-fields">
          <label>Причина
            <select id="orderEditReason">
              <option value="">Выберите причину</option>
              <option value="out_of_stock">Товара нет</option>
              <option value="other">Другая причина</option>
            </select>
          </label>
          <label ${item.quantity === 1 ? "hidden" : ""}>Количество
            <select id="orderEditQuantity">
              ${Array.from({ length: item.quantity }, (_, i) =>
                `<option value="${i + 1}" ${i + 1 === item.quantity ? "selected" : ""}>${i + 1} шт.</option>`,
              ).join("")}
            </select>
          </label>
        </div>
        <label id="orderEditCommentField" hidden>Что произошло?
          <textarea id="orderEditComment" maxlength="500" rows="2" placeholder="Например, ученик попросил другой цвет"></textarea>
        </label>
        <p id="orderEditEffect" hidden></p>
        <section id="orderEditCatalog">
          <label>Товар на замену
            <input id="orderEditSearch" type="search" placeholder="Название или артикул" autocomplete="off">
          </label>
          <div id="orderEditResults"></div>
        </section>
        <div id="orderEditSelection" hidden></div>
        <label id="orderEditWarehouseField" hidden>Склад
          <select id="orderEditWarehouse"></select>
        </label>
      </section>
      <section id="orderEditReview" hidden tabindex="-1"></section>
      <p class="order-edit-error" role="alert" hidden></p>
    </div>`;
  footer.innerHTML = `
    <div class="order-edit-actions">
      <button type="button" id="orderEditBack" class="secondary-action">К заказу</button>
      <button type="button" id="orderEditConfirm" class="primary-action" disabled>Проверить</button>
    </div>`;
  const form = qs("#orderEditForm");
  const review = qs("#orderEditReview");
  const error = qs(".order-edit-error");
  const reason = qs("#orderEditReason");
  const comment = qs("#orderEditComment");
  const quantity = qs("#orderEditQuantity");
  const effect = qs("#orderEditEffect");
  const catalog = qs("#orderEditCatalog");
  const search = qs("#orderEditSearch");
  const results = qs("#orderEditResults");
  const selection = qs("#orderEditSelection");
  const warehouse = qs("#orderEditWarehouse");
  const back = qs("#orderEditBack");
  const confirm = qs("#orderEditConfirm");
  let loading = true;
  let catalogError = "";
  let sourceWarehouse = null;
  const current = () => form.isConnected && !dialog.hidden && tenant === apiContext.tenantSlug;
  const amount = () => Number(quantity.value);
  function stockFor(product) {
    if (!product || (product.status || "active") !== "active") return [];
    return productWarehouses(product).filter((row) =>
      row.available >= amount() && (action !== "move" || row.id !== item.warehouseId),
    );
  }
  function stockEffect() {
    if (reason.value === "other") {
      return `Вернём ${amount()} шт. в свободный остаток на складе «${originalWarehouse}».`;
    }
    const stock = sourceWarehouse ? ` (${sourceWarehouse.stock} шт.)` : "";
    if (sourceWarehouse?.reserved > item.quantity) {
      return `Из остатка на складе «${originalWarehouse}»${stock} сохраним только уже собранные товары. Резервы других заказов останутся. Проверьте их.`;
    }
    return `Обнулим весь остаток этого товара${stock} на складе «${originalWarehouse}».`;
  }

  function updateConfirm() {
    confirm.disabled = loading || !reason.value || (reason.value === "other" && !comment.value.trim()) ||
      (reason.value === "out_of_stock" && Boolean(catalogError)) ||
      (action !== "remove" && !warehouse.value);
  }

  function showProducts() {
    const query = search.value.toLowerCase().trim().split(/\s+/);
    results.innerHTML = activeProducts().map((product) => {
      if (inOrder.has(product.id) || (product.fulfillmentType || "warehouse") !== "warehouse") return "";
      const text = `${product.name} ${product.sku || ""}`.toLowerCase();
      if (!query.every((word) => text.includes(word))) return "";
      const stock = stockFor(product);
      if (!stock.length) return "";
      const details = stock.length === 1 ? `${stock[0].name} · ${stock[0].available} шт.`
        : `Складов на выбор · ${stock.length}`;
      return `<button class="order-edit-row" type="button" data-replacement="${escapeHtml(product.id)}">
        ${orderEditProductRow(product, product.name, details, product.price, amount() > 1)}
      </button>`;
    }).join("") || "<p>Нет подходящих товаров в нужном количестве.</p>";
    results.scrollTop = 0;
  }

  function showOptions() {
    const fullOnly = action === "move" || reason.value === "out_of_stock";
    if (fullOnly) quantity.value = String(item.quantity);
    quantity.disabled = fullOnly;
    comment.parentElement.hidden = reason.value !== "other";
    effect.hidden = !reason.value;
    effect.textContent = stockEffect();
    effect.classList.toggle("is-warning", reason.value === "out_of_stock");

    if (productId && !stockFor(productById(productId)).length) {
      productId = "";
    }
    const selected = action === "move" ? productById(item.productId) : productById(productId);
    catalog.hidden = (action === "remove" && !catalogError) || Boolean(productId);
    search.parentElement.hidden = loading || Boolean(catalogError) || action === "move";
    selection.hidden = !productId;
    if (productId) {
      selection.innerHTML = `
        <button type="button" class="order-edit-row" data-replacement="">
        ${orderEditProductRow(selected, selected.name,
          amount() > 1 ? `${selected.price} AC за шт. · Выбрать другой` : "Выбрать другой товар", selected.price * amount())}
        </button>`;
    }
    const available = stockFor(selected);
    const previous = warehouse.value;
    warehouse.innerHTML = available.map((row) =>
      `<option value="${escapeHtml(row.id)}">${escapeHtml(row.name)} · ${row.available} шт.</option>`,
    ).join("");
    const preferred = available.find((row) => row.id === previous) ||
      available.find((row) => row.id === item.warehouseId);
    if (preferred) warehouse.value = preferred.id;
    warehouse.parentElement.hidden = !available.length || action === "remove" || loading || Boolean(catalogError);
    if (warehouse.parentElement.hidden) warehouse.value = "";
    if (!catalog.hidden) {
      if (loading) results.textContent = "Проверяем остатки…";
      else if (catalogError) results.textContent = catalogError;
      else if (action === "move") {
        results.textContent = available.length ? "" : "На других складах нет нужного количества.";
        catalog.hidden = Boolean(available.length);
      } else showProducts();
    }
    updateConfirm();
    refreshIcons();
  }

  function preview() {
    const product = productById(productId);
    const next = action === "move" ? productById(item.productId) : product;
    const target = next && stockFor(next).find((row) => row.id === warehouse.value);
    const newPrice = action === "remove" ? 0 : Math.min(originalPrice, product?.price ?? originalPrice);
    const refund = (originalPrice - newPrice) * amount();
    const remaining = item.quantity - amount();
    const cancel = action === "remove" && !remaining && order.items.length === 1;
    const label = cancel ? "Отменить заказ" : {
      replace: "Заменить товар", move: "Сменить склад", remove: "Убрать из заказа",
    }[action];

    pending = {
      max_user_id: Number(apiContext.maxUserId), tenant_slug: tenant || undefined,
      order_item_id: item.id, action, quantity: amount(),
      product_id: productId || null, warehouse_id: target?.id || null,
      reason: reason.value, comment: reason.value === "other" ? comment.value.trim() : null,
      request_key: createRequestKey(), expected_status: order.rawStatus,
      expected_order_total: orderTotalValue(order), expected_item_count: order.items.length,
      expected_source_stock: reason.value === "out_of_stock" ? sourceWarehouse?.stock ?? null : null,
      expected_quantity: item.quantity, expected_product_id: item.productId,
      expected_warehouse_id: item.warehouseId, expected_unit_price: originalPrice,
      expected_new_price: product?.price ?? null,
    };
    review.innerHTML = `
      <h3>${label}?</h3>
      <div class="order-edit-row order-edit-original">${orderEditProductRow(
        productById(item.productId), item.productName, `${originalWarehouse} · ${amount()} шт.`, originalPrice * amount(),
      )}</div>
      ${target ? `<div class="order-edit-row order-edit-after">${orderEditProductRow(
        next, product?.name || item.productName, `${target.name} · ${amount()} шт.`, newPrice * amount(),
      )}${product?.price > originalPrice ? `<small class="order-edit-discount">По каталогу ${(product.price * amount()).toLocaleString("ru-RU")} AC · без доплаты</small>` : ""}</div>` : ""}
      ${remaining ? `<p>В заказе останется ещё ${remaining} шт. исходного товара.</p>` : ""}
      <div class="order-edit-totals">
        <span>${refund ? "Вернём ученику" : "Доплата"}</span><strong>${refund} AC</strong>
        <span>Итого за заказ</span><strong>${orderTotalValue(order) - refund} AC</strong>
      </div>
      <p class="${reason.value === "out_of_stock" ? "is-warning" : ""}">
        <strong>${escapeHtml(pending.comment || "Товара нет")}</strong><br>
        ${escapeHtml(stockEffect())}
      </p>
      ${cancel ? "<p>Это последний товар. Заказ будет отменён.</p>"
        : target ? "<p>Товар нужно будет собрать заново.</p>" : ""}
    `;
    form.hidden = true;
    review.hidden = false;
    content.scrollTop = 0;
    review.focus({ preventScroll: true });
    back.textContent = "Назад";
    confirm.textContent = label;
    refreshIcons();
  }

  async function submit() {
    confirm.disabled = back.disabled = true;
    confirm.setAttribute("aria-busy", "true");
    error.hidden = true;
    try {
      if (apiContext.demoMode) {
        applyDemoOrderEdit(order, item, pending);
      } else if (!stale) {
        const response = await apiFetch(
          `/api/v1/miniapp/orders/${encodeURIComponent(order.backendId)}/edit-item`,
          { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(pending) },
        );
        if (!response.ok) {
          stale = response.status === 409 || response.status === 404;
          throw new Error(await parseApiError(response));
        }
      }
    } catch (failure) {
      error.textContent = failure.message || "Не удалось изменить заказ";
      error.hidden = false;
      content.scrollTop = content.scrollHeight;
      confirm.disabled = back.disabled = false;
      if (stale) {
        back.hidden = true;
        confirm.textContent = "Обновить заказ";
      }
      confirm.removeAttribute("aria-busy");
      return;
    }
    try {
      await refreshAfterOrderEdit();
      renderAll();
      confirm.removeAttribute("aria-busy");
      if (!current()) return;
      const updated = orders.find((row) => (row.backendId || row.id) === orderId);
      if (updated) {
        renderOrderDialog(updated);
        content.scrollTop = 0;
        qs("#closeOrderDialogButton").focus();
      } else closeOrderDialog();
      if (!stale) showNotice(`Заказ №${order.id} обновлён`);
    } catch {
      confirm.removeAttribute("aria-busy");
      if (current()) closeOrderDialog();
      showNotice(stale ? "Не удалось обновить заказ. Обновите страницу."
        : "Заказ изменён. Обновите страницу, чтобы увидеть новые остатки.", "danger");
    }
  }

  back.onclick = () => {
    if (!pending) {
      renderOrderDialog(order);
      content.scrollTop = 0;
      qs("#closeOrderDialogButton").focus();
      return;
    }
    pending = null;
    error.hidden = review.hidden = true;
    form.hidden = false;
    back.textContent = "К заказу";
    confirm.textContent = "Проверить";
    content.scrollTop = 0;
  };
  confirm.onclick = () => pending ? submit() : preview();
  form.onclick = (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.editAction && button.dataset.editAction !== action) {
      action = button.dataset.editAction;
      form.querySelectorAll("[data-edit-action]").forEach((tab) =>
        tab.setAttribute("aria-pressed", String(tab === button)));
      productId = "";
      showOptions();
    } else if ("replacement" in button.dataset) {
      productId = button.dataset.replacement;
      showOptions();
      (productId ? warehouse : search).focus();
    }
  };
  reason.onchange = quantity.onchange = showOptions;
  comment.oninput = updateConfirm;
  search.oninput = () => { showProducts(); refreshIcons(); };
  content.scrollTop = 0;
  form.querySelector("[data-edit-action]").focus({ preventScroll: true });
  showOptions();
  try {
    if (!apiContext.demoMode) await loadCatalog();
    const original = productById(item.productId);
    if (original) sourceWarehouse = warehouseById(original, item.warehouseId);
  } catch {
    catalogError = "Не удалось проверить остатки. Откройте редактирование заново.";
  }
  loading = false;
  if (current()) showOptions();
}

function applyDemoOrderEdit(order, item, edit) {
  function adjust(product, location, reserve) {
    if (!product) return;
    const raw = ensureProductWarehouse(product, location);
    raw.reserved_quantity = Math.max(0, Number(raw.reserved_quantity || 0) + reserve);
    raw.available_quantity = reserve < 0 && edit.reason === "out_of_stock"
      ? 0 : Math.max(0, Number(raw.available_quantity || 0) - reserve);
    raw.stock_quantity = reserve < 0 && edit.reason === "out_of_stock"
      ? 0 : raw.available_quantity + raw.reserved_quantity;
    product.stock = productWarehouses(product).reduce((sum, row) => sum + row.available, 0);
  }

  const original = productById(item.productId);
  const oldName = item.productName;
  const replacement = productById(edit.product_id);
  const newPrice = edit.action === "remove" ? 0 :
    Math.min(edit.expected_unit_price, replacement?.price ?? edit.expected_unit_price);
  const refund = (edit.expected_unit_price - newPrice) * edit.quantity;
  const cancel = edit.action === "remove" && edit.quantity === item.quantity && order.items.length === 1;
  adjust(original, { id: item.warehouseId, name: item.warehouseName }, -edit.quantity);
  if (!cancel) {
    const next = [];
    if (item.quantity > edit.quantity) {
      const remaining = item.quantity - edit.quantity;
      next.push({ ...item, quantity: remaining, totalPrice: remaining * edit.expected_unit_price });
    }
    if (edit.action !== "remove") {
      const location = warehouseById(replacement || original, edit.warehouse_id);
      adjust(replacement || original, location, edit.quantity);
      next.push({
        ...item, id: edit.request_key,
        productId: replacement?.id || item.productId, productName: replacement?.name || oldName,
        quantity: edit.quantity, totalPrice: newPrice * edit.quantity, unitPrice: newPrice,
        warehouseId: location.id, warehouseName: location.name, isPicked: false,
      });
    }
    order.items.splice(order.items.indexOf(item), 1, ...next);
    order.total -= refund;
    order.item = orderItemsSummary(order.items);
    order.warehouse = orderWarehouseSummary(order.items);
  } else order.rawStatus = "cancelled";
  const student = students.find((row) => row.id === order.studentId);
  if (student) student.balance += refund;
  order.status = orderStatusLabel(order.rawStatus);
  order.tone = orderStatusTone(order.rawStatus);
  const change = {
    replace: `${oldName} → ${replacement?.name}`,
    move: `${oldName} · склад изменён`, remove: `Убрано из заказа · ${oldName}`,
  }[edit.action];
  order.statusHistory.push({
    fromStatus: edit.expected_status, toStatus: order.rawStatus, createdAt: new Date().toISOString(),
    comment: `${change} · ${edit.quantity} шт.${refund ? ` · Возврат ${refund} AC` : ""}`,
  });
}
