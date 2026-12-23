/* AutoService Manager — CRM (Orders, Items, Masters, Pricelist+Stock, Analytics, Admin Ops) */
'use strict';

let orders = [];
let allOrdersCache = [];
let ordersTotal = 0;
let ordersTotalPages = 1;
let selectedId = null;
let ordersSort = { field: 'id', dir: 'desc' };
let ordersPage = 1;
let ordersPerPage = 10;
let showDeletedOrders = false;

let editOrderItems = [];
let mastersList = [];
let pricelist = [];
let activePriceCategory = '';
let analyticsData = null;
let analyticsPeriod = 'all';

const STATUS_BADGE = {
    'Диагностика': 'badge-slate',
    'В работе': 'badge-blue',
    'Ожидает запчасти': 'badge-amber',
    'Готов к выдаче': 'badge-emerald',
    'Выдан и оплачен': 'badge-emerald',
    'Отменён': 'badge-red'
};

const ALT_COLORS = { A: '#0ea5e9', B: '#d97706', C: '#64748b' };

function budgetLetterFromOrder(budgetLevel) {
    const s = String(budgetLevel || '').trim();
    if (s.startsWith('A')) return 'A';
    if (s.startsWith('C')) return 'C';
    return 'B';
}

/* ---------------- Masters ---------------- */

async function loadMasters() {
    try {
        mastersList = await apiFetch('/api/masters');
        populateMasterSelects();
    } catch (_) {}
}

function populateMasterSelects() {
    const names = mastersList.map(function (m) { return m.name; });
    const mf = document.getElementById('master-filter');
    if (mf) {
        const prev = mf.value;
        mf.innerHTML = '<option value="">Все мастера</option>' + names.map(function (n) {
            return '<option value="' + escHtml(n) + '">' + escHtml(n) + '</option>';
        }).join('');
        mf.value = prev;
    }
    ['new-master', 'edit-master'].forEach(function (id) {
        const el = document.getElementById(id);
        if (!el) return;
        const prev = el.value;
        el.innerHTML = names.map(function (n) {
            return '<option value="' + escHtml(n) + '">' + escHtml(n) + '</option>';
        }).join('');
        if (prev && names.includes(prev)) el.value = prev;
    });
}

/* ---------------- Orders (Server-Side Pagination & Soft Delete) ---------------- */

async function loadOrders() {
    try {
        const q = (document.getElementById('search-input').value || '').trim();
        const sf = document.getElementById('status-filter').value;
        const mf = document.getElementById('master-filter').value;
        const params = new URLSearchParams({
            page: String(ordersPage),
            page_size: String(ordersPerPage),
            sort_by: ordersSort.field,
            sort_dir: ordersSort.dir
        });
        if (q) params.set('q', q);
        if (sf) params.set('status', sf);
        if (mf) params.set('master', mf);
        if (showDeletedOrders && hasPerm('orders:restore')) params.set('include_deleted', 'true');

        const pageRes = await apiFetch('/api/orders?' + params.toString());
        orders = pageRes.items || [];
        ordersTotal = pageRes.total || 0;
        ordersTotalPages = pageRes.total_pages || 1;
        ordersPage = pageRes.page || 1;

        // Compact cache for Shift / Ctrl+K / SППР dropdown
        allOrdersCache = await apiFetch('/api/orders');
        document.getElementById('nav-orders-count').textContent = String(allOrdersCache.length);

        if (selectedId === null && orders.length > 0) {
            selectedId = orders[0].id;
        } else if (selectedId !== null && !orders.some(function (o) { return o.id === selectedId; })) {
            selectedId = orders.length > 0 ? orders[0].id : null;
        }
        renderOrdersTable();
        populateExpertOrderSelect();
        renderShiftTab();
    } catch (err) {
        showToast('Не удалось загрузить заказы: ' + err.message, 'error');
    }
}

function toggleShowDeleted() {
    const chk = document.getElementById('orders-show-deleted');
    showDeletedOrders = Boolean(chk && chk.checked);
    ordersPage = 1;
    loadOrders();
}

function resetFilters() {
    document.getElementById('search-input').value = '';
    document.getElementById('status-filter').value = '';
    document.getElementById('master-filter').value = '';
    ordersPage = 1;
    loadOrders();
}

function toggleOrdersSort(field) {
    if (ordersSort.field === field) {
        ordersSort.dir = ordersSort.dir === 'asc' ? 'desc' : 'asc';
    } else {
        ordersSort.field = field;
        ordersSort.dir = field === 'status' ? 'asc' : 'desc';
    }
    ordersPage = 1;
    loadOrders();
}

function renderOrdersTable() {
    ['id', 'mileage', 'total', 'status'].forEach(function (f) {
        const ind = document.getElementById('sort-ind-' + f);
        if (ind) ind.textContent = ordersSort.field === f ? (ordersSort.dir === 'asc' ? '▲' : '▼') : '';
    });

    const active = allOrdersCache.filter(function (o) { return !['Готов к выдаче', 'Выдан и оплачен', 'Отменён'].includes(o.status); }).length;
    const ready = allOrdersCache.filter(function (o) { return o.status === 'Готов к выдаче'; }).length;
    document.getElementById('orders-subtitle').textContent =
        'Смена ' + todayShort() + ' · Всего: ' + allOrdersCache.length + ' · Активных: ' + active + ' · К выдаче: ' + ready;

    const tbody = document.getElementById('orders-tbody');
    if (orders.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted" style="padding:28px;">По заданным фильтрам заказы не найдены</td></tr>';
    } else {
        tbody.innerHTML = orders.map(function (o) {
            const sel = o.id === selectedId;
            const isDel = Boolean(o.deleted_at);
            const statusCls = STATUS_BADGE[o.status] || 'badge-slate';
            const evalChip = o.last_eval_id
                ? ' <span class="badge badge-emerald" style="font-size:10px;padding:1px 6px;">СППР #' + escHtml(o.last_eval_id) + '</span>'
                : '';
            const delChip = isDel ? ' <span class="badge badge-red" style="font-size:10px;">удалён</span>' : '';
            const bLetter = budgetLetterFromOrder(o.budget_level);
            return '<tr class="tr-row' + (sel ? ' selected' : '') + (isDel ? ' role-locked' : '') + '" onclick="selectOrder(' + o.id + ')">' +
                '<td class="text-center"><input type="checkbox" style="accent-color:#d97706;cursor:pointer;"' + (sel ? ' checked' : '') + ' onclick="event.stopPropagation();selectOrder(' + o.id + ')"></td>' +
                '<td><span class="mono fw-600" style="color:#475569;">#' + escHtml(o.id) + '</span></td>' +
                '<td><div class="cell-main">' + escHtml(o.client) + delChip + '</div><div class="cell-sub mono">' + escHtml(o.phone) + '</div></td>' +
                '<td><div class="cell-main">' + escHtml(o.car) + '</div><div class="cell-sub"><span class="mono">' + escHtml(o.plate) + '</span> · <span class="mono">' + escHtml(fmt(o.mileage)) + '</span> км</div></td>' +
                '<td><span class="badge badge-slate">' + escHtml(bLetter) + '</span>' + evalChip + '</td>' +
                '<td class="text-right"><span class="mono fw-600">' + escHtml(fmt(o.total)) + '</span> <span class="mono text-soft">₸</span></td>' +
                '<td><span class="badge ' + statusCls + '">' + escHtml(o.status) + '</span></td>' +
                '<td class="text-muted">' + escHtml(o.deadline) + '</td>' +
                '</tr>';
        }).join('');
    }

    document.getElementById('orders-count').textContent =
        'Страница ' + ordersPage + ' из ' + ordersTotalPages + ' · найдено: ' + ordersTotal;
    renderPagination(ordersTotalPages);
    updateSelection();
}

function renderPagination(totalPages) {
    const el = document.getElementById('orders-pagination');
    let html = '<button class="page-btn" ' + (ordersPage <= 1 ? 'disabled' : '') + ' onclick="goOrdersPage(' + (ordersPage - 1) + ')">‹</button>';
    for (let p = 1; p <= totalPages; p++) {
        html += '<button class="page-btn' + (p === ordersPage ? ' active' : '') + '" onclick="goOrdersPage(' + p + ')">' + p + '</button>';
    }
    html += '<button class="page-btn" ' + (ordersPage >= totalPages ? 'disabled' : '') + ' onclick="goOrdersPage(' + (ordersPage + 1) + ')">›</button>';
    el.innerHTML = html;
}

function goOrdersPage(p) {
    ordersPage = p;
    loadOrders();
}

function selectOrder(id) {
    selectedId = selectedId === id ? null : id;
    renderOrdersTable();
}

function updateSelection() {
    const bar = document.getElementById('action-bar');
    const details = document.getElementById('order-details');
    const o = orders.find(function (x) { return x.id === selectedId; });
    if (!o) {
        bar.classList.add('hidden');
        details.classList.add('hidden');
        return;
    }
    bar.classList.remove('hidden');
    details.classList.remove('hidden');
    document.getElementById('selected-id').textContent = '#' + o.id;

    const delBtn = document.getElementById('btn-delete-order');
    const resBtn = document.getElementById('btn-restore-order');
    if (delBtn) delBtn.classList.toggle('hidden', Boolean(o.deleted_at) || !hasPerm('orders:delete'));
    if (resBtn) resBtn.classList.toggle('hidden', !o.deleted_at || !hasPerm('orders:restore'));

    document.getElementById('detail-title').textContent = 'Заказ #' + o.id + ' · ' + (o.payment_method || 'Не оплачен');
    document.getElementById('detail-work').textContent = 'Работы: ' + (o.work_description || '—');
    document.getElementById('detail-work-cost').textContent = fmt(o.work_cost) + ' ₸' + (o.discount_pct ? ' (скидка ' + o.discount_pct + '%)' : '');
    document.getElementById('detail-master').textContent = o.master || '—';
    document.getElementById('detail-parts').textContent = 'Запчасти: ' + (o.parts_description || '—') + ' · ' + fmt(o.parts_cost) + ' ₸';
    document.getElementById('detail-vin').textContent = o.vin;
    document.getElementById('detail-mileage').textContent = fmt(o.mileage);
    document.getElementById('detail-budget').textContent = (o.budget_level || '—') + ' · срок: ' + (o.deadline || '—');

    const evBadge = document.getElementById('detail-eval-badge');
    if (o.last_eval_id) {
        evBadge.textContent = 'СППР #' + o.last_eval_id;
        evBadge.classList.remove('hidden');
    } else {
        evBadge.classList.add('hidden');
    }
}

/* ---------------- New Order + Vehicle Auto-Lookup ---------------- */

function openNewModal() {
    if (!requirePerm('orders:write', 'Создавать заказ-наряды может Приёмщик или Администратор')) return;
    ['new-client', 'new-phone', 'new-car', 'new-plate', 'new-vin', 'new-mileage', 'new-work', 'new-deadline'].forEach(function (id) {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    const sug = document.getElementById('vehicle-lookup-box');
    if (sug) sug.innerHTML = '';
    populateMasterSelects();
    openModal('modal-new');
}

async function onVehicleLookupInput(val) {
    const box = document.getElementById('vehicle-lookup-box');
    if (!box) return;
    const q = (val || '').trim();
    if (q.length < 3) { box.innerHTML = ''; return; }
    try {
        const hits = await apiFetch('/api/vehicles/lookup?q=' + encodeURIComponent(q));
        if (!hits.length) { box.innerHTML = ''; return; }
        box.innerHTML = hits.slice(0, 3).map(function (h) {
            return '<button type="button" class="pill-btn" style="margin:4px 4px 0 0;" onclick="fillVehicleFromHistory(' +
                escHtml(JSON.stringify(JSON.stringify(h))) + ')">Повторить авто: ' + escHtml(h.plate) + ' · ' + escHtml(h.client) + ' (#' + h.id + ')</button>';
        }).join('');
    } catch (_) {}
}

function fillVehicleFromHistory(rawJson) {
    const h = JSON.parse(rawJson);
    document.getElementById('new-client').value = h.client || '';
    document.getElementById('new-phone').value = h.phone || '';
    document.getElementById('new-car').value = h.car || '';
    document.getElementById('new-plate').value = h.plate || '';
    document.getElementById('new-vin').value = h.vin || '';
    document.getElementById('new-mileage').value = h.mileage || 0;
    document.getElementById('vehicle-lookup-box').innerHTML = '';
    showToast('Данные клиента и авто подставлены из заказа #' + h.id, 'info');
}

async function submitNew() {
    if (!requirePerm('orders:write', 'Недостаточно прав')) return;
    const body = {
        client: document.getElementById('new-client').value.trim(),
        phone: document.getElementById('new-phone').value.trim(),
        car: document.getElementById('new-car').value.trim(),
        plate: document.getElementById('new-plate').value.trim(),
        vin: document.getElementById('new-vin').value.trim(),
        mileage: Math.max(0, parseInt(document.getElementById('new-mileage').value, 10) || 0),
        master: document.getElementById('new-master').value,
        budget_level: document.getElementById('new-budget').value,
        deadline: (document.getElementById('new-deadline').value || '').trim() || '—',
        work_description: document.getElementById('new-work').value.trim() || 'Первичная диагностика',
        work_cost: 0,
        parts_cost: 0
    };
    if (!body.client || !body.phone || !body.car || !body.plate || !body.vin) {
        showToast('Заполните все обязательные поля (*)', 'error');
        return;
    }
    try {
        const created = await apiFetch('/api/orders', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        selectedId = created.id;
        ordersPage = 1;
        closeModal('modal-new');
        showToast('Создан заказ-наряд #' + created.id, 'success');
        await loadOrders();
    } catch (err) {
        showToast('Ошибка создания заказа: ' + err.message, 'error');
    }
}

/* ---------------- Edit Order + Multi-Line Items Editor ---------------- */

function openEditModal(orderIdOverride) {
    const targetId = orderIdOverride !== undefined ? orderIdOverride : selectedId;
    const o = orders.find(function (x) { return x.id === targetId; }) || allOrdersCache.find(function (x) { return x.id === targetId; });
    if (!o) return;
    selectedId = o.id;
    populateMasterSelects();
    document.getElementById('edit-title').textContent = 'Заказ-наряд #' + o.id + ' · редактирование';
    document.getElementById('edit-subtitle').textContent = o.created_at + ' · ' + o.status;
    document.getElementById('edit-client').value = o.client;
    document.getElementById('edit-phone').value = o.phone;
    document.getElementById('edit-car').value = o.car;
    document.getElementById('edit-plate').value = o.plate;
    document.getElementById('edit-vin').value = o.vin;
    document.getElementById('edit-mileage').value = o.mileage;
    document.getElementById('edit-master').value = o.master;
    document.getElementById('edit-status').value = o.status;
    document.getElementById('edit-budget').value = o.budget_level;
    document.getElementById('edit-deadline').value = o.deadline || '—';
    document.getElementById('edit-payment').value = o.payment_method || 'Не оплачен';
    document.getElementById('edit-paid').value = o.paid_amount || 0;
    document.getElementById('edit-discount').value = o.discount_pct || 0;

    if (Array.isArray(o.items) && o.items.length) {
        editOrderItems = o.items.map(function (it) {
            return {
                item_type: it.item_type || 'work',
                description: it.description || '',
                qty: Number(it.qty) || 1,
                unit_price: Number(it.unit_price) || 0,
                sku: it.sku || ''
            };
        });
    } else {
        editOrderItems = [
            { item_type: 'work', description: o.work_description || 'Работы', qty: 1, unit_price: o.work_cost || 0, sku: '' }
        ];
        if (o.parts_description || o.parts_cost) {
            editOrderItems.push({ item_type: 'part', description: o.parts_description || 'Запчасти', qty: 1, unit_price: o.parts_cost || 0, sku: '' });
        }
    }
    populateEditPricePicker();
    renderEditItems();
    openModal('modal-edit');
}

function renderEditItems() {
    const tbody = document.getElementById('edit-items-tbody');
    if (!tbody) return;
    tbody.innerHTML = editOrderItems.map(function (it, idx) {
        const lineSum = Math.round((Number(it.qty) || 0) * (Number(it.unit_price) || 0));
        return '<tr>' +
            '<td><select class="select" style="padding:3px 5px;font-size:11px;" onchange="editOrderItems[' + idx + '].item_type=this.value;updateEditTotal()">' +
            '<option value="work"' + (it.item_type === 'work' ? ' selected' : '') + '>Работа</option>' +
            '<option value="part"' + (it.item_type === 'part' ? ' selected' : '') + '>Запчасть</option></select></td>' +
            '<td><input type="text" class="input" style="padding:3px 6px;font-size:11px;" value="' + escHtml(it.description) + '" oninput="editOrderItems[' + idx + '].description=this.value"></td>' +
            '<td><input type="number" min="0.1" step="0.5" class="input mono text-center" style="width:58px;padding:3px;" value="' + escHtml(it.qty) + '" oninput="editOrderItems[' + idx + '].qty=parseFloat(this.value)||1;updateEditTotal()"></td>' +
            '<td><input type="number" min="0" step="500" class="input mono text-right" style="width:88px;padding:3px;" value="' + escHtml(it.unit_price) + '" oninput="editOrderItems[' + idx + '].unit_price=parseInt(this.value,10)||0;updateEditTotal()"></td>' +
            '<td class="text-right mono fw-600" id="item-sum-' + idx + '">' + fmt(lineSum) + '</td>' +
            '<td class="text-center"><button type="button" class="btn-icon" onclick="removeEditItem(' + idx + ')">✕</button></td>' +
            '</tr>';
    }).join('');
    updateEditTotal();
}

function addEditItem(type) {
    editOrderItems.push({ item_type: type || 'work', description: '', qty: 1, unit_price: 0, sku: '' });
    renderEditItems();
}

function removeEditItem(idx) {
    editOrderItems.splice(idx, 1);
    renderEditItems();
}

function populateEditPricePicker() {
    const sel = document.getElementById('edit-price-pick');
    if (!sel) return;
    sel.innerHTML = '<option value="">+ Добавить из прайс-листа...</option>' + pricelist.map(function (it) {
        return '<option value="' + escHtml(it.id) + '">' + escHtml(it.name) + ' (' + fmt(it.work_cost) + ' ₸)</option>';
    }).join('');
}

function applyPricelistToEdit() {
    const sel = document.getElementById('edit-price-pick');
    const pid = sel.value;
    if (!pid) return;
    const item = pricelist.find(function (x) { return String(x.id) === pid; });
    if (!item) return;
    const bLetter = budgetLetterFromOrder(document.getElementById('edit-budget').value);
    const partCost = bLetter === 'A' ? item.part_a_cost : (bLetter === 'C' ? item.part_c_cost : item.part_b_cost);
    editOrderItems.push({ item_type: 'work', description: item.name, qty: 1, unit_price: item.work_cost, sku: '' });
    if (partCost > 0) {
        editOrderItems.push({ item_type: 'part', description: (item.parts_hint || item.name) + ' (' + bLetter + ')', qty: 1, unit_price: partCost, sku: 'CAT-' + bLetter });
    }
    sel.value = '';
    renderEditItems();
    showToast('Позиции добавлены из прайс-листа (вариант ' + bLetter + ')', 'info');
}

function updateEditTotal() {
    let subtotal = 0;
    editOrderItems.forEach(function (it, idx) {
        const ls = Math.round((Number(it.qty) || 0) * (Number(it.unit_price) || 0));
        subtotal += ls;
        const cell = document.getElementById('item-sum-' + idx);
        if (cell) cell.textContent = fmt(ls);
    });
    const disc = Math.max(0, Math.min(100, parseFloat(document.getElementById('edit-discount').value) || 0));
    const total = Math.round(subtotal * (1 - disc / 100));
    document.getElementById('edit-total').textContent = fmt(total) + ' ₸';
}

async function submitEdit() {
    if (!requirePerm('orders:write', 'Редактировать заказы может Приёмщик или Администратор')) return;
    const cleanItems = editOrderItems.filter(function (it) { return String(it.description).trim() !== ''; });
    if (!cleanItems.length) {
        showToast('Добавьте хотя бы одну позицию в смету', 'error');
        return;
    }
    const body = {
        client: document.getElementById('edit-client').value.trim(),
        phone: document.getElementById('edit-phone').value.trim(),
        car: document.getElementById('edit-car').value.trim(),
        plate: document.getElementById('edit-plate').value.trim(),
        vin: document.getElementById('edit-vin').value.trim(),
        mileage: Math.max(0, parseInt(document.getElementById('edit-mileage').value, 10) || 0),
        master: document.getElementById('edit-master').value,
        status: document.getElementById('edit-status').value,
        budget_level: document.getElementById('edit-budget').value,
        deadline: document.getElementById('edit-deadline').value.trim() || '—',
        payment_method: document.getElementById('edit-payment').value,
        paid_amount: Math.max(0, parseInt(document.getElementById('edit-paid').value, 10) || 0),
        discount_pct: Math.max(0, Math.min(100, parseFloat(document.getElementById('edit-discount').value) || 0)),
        items: cleanItems
    };
    try {
        await apiFetch('/api/orders/' + selectedId, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        closeModal('modal-edit');
        showToast('Заказ-наряд #' + selectedId + ' сохранён', 'success');
        await loadOrders();
    } catch (err) {
        showToast('Ошибка сохранения: ' + err.message, 'error');
    }
}

function toggleStatusDD(e) {
    e.stopPropagation();
    document.getElementById('status-dd').classList.toggle('hidden');
}

async function applyStatus(status) {
    document.getElementById('status-dd').classList.add('hidden');
    if (selectedId === null) return;
    try {
        await apiFetch('/api/orders/' + selectedId + '/status', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: status })
        });
        showToast('Статус заказа #' + selectedId + ': «' + status + '»', 'success');
        await loadOrders();
    } catch (err) {
        showToast('Ошибка смены статуса: ' + err.message, 'error');
    }
}

async function deleteSelected() {
    if (!requirePerm('orders:delete', 'Удалять заказ-наряды может только Администратор')) return;
    if (selectedId === null) return;
    const ok = await askConfirm('Переместить в корзину', 'Заказ #' + selectedId + ' будет скрыт (мягкое удаление). Его можно восстановить позже.', 'В корзину');
    if (!ok) return;
    try {
        await apiFetch('/api/orders/' + selectedId, { method: 'DELETE' });
        showToast('Заказ #' + selectedId + ' перемещён в корзину', 'success');
        selectedId = null;
        await loadOrders();
    } catch (err) {
        showToast('Ошибка удаления: ' + err.message, 'error');
    }
}

async function restoreSelected() {
    if (!requirePerm('orders:restore', 'Восстанавливать заказы может только Администратор')) return;
    if (selectedId === null) return;
    try {
        await apiFetch('/api/orders/' + selectedId + '/restore', { method: 'POST' });
        showToast('Заказ #' + selectedId + ' восстановлен', 'success');
        await loadOrders();
    } catch (err) {
        showToast('Ошибка восстановления: ' + err.message, 'error');
    }
}

function evaluateSelectedOrder(oidOverride) {
    const tid = oidOverride !== undefined ? oidOverride : selectedId;
    if (tid === null) return;
    selectedId = tid;
    switchTab('expert');
    const sel = document.getElementById('exp-order-select');
    sel.value = String(tid);
    applyOrderToExpertContext();
}

/* ---------------- Shift Tab ---------------- */

function renderShiftTab() {
    const kpiEl = document.getElementById('shift-kpis');
    const mastersEl = document.getElementById('shift-masters');
    const queueEl = document.getElementById('shift-queue-tbody');
    if (!kpiEl || !mastersEl || !queueEl) return;

    const list = allOrdersCache;
    const inWork = list.filter(function (o) { return o.status === 'В работе'; }).length;
    const waiting = list.filter(function (o) { return o.status === 'Ожидает запчасти'; }).length;
    const ready = list.filter(function (o) { return o.status === 'Готов к выдаче'; }).length;
    const closed = list.filter(function (o) { return o.status === 'Выдан и оплачен' || o.status === 'Отменён'; }).length;
    const activeCount = list.length - ready - closed;
    const sumTotal = list.filter(function (o) { return o.status !== 'Отменён'; }).reduce(function (s, o) { return s + (Number(o.total) || 0); }, 0);
    const activeSum = list.filter(function (o) { return !['Готов к выдаче', 'Выдан и оплачен', 'Отменён'].includes(o.status); })
        .reduce(function (s, o) { return s + (Number(o.total) || 0); }, 0);

    const cfg = (typeof appSettings !== 'undefined' && appSettings) ? appSettings : {};
    const cityLabel = (cfg.company_city || 'г. Алматы').replace(/^г\.\s*/i, '');
    document.getElementById('shift-subtitle').textContent = 'Смена ' + todayShort() + ' · ' + (cfg.work_hours || '09:00–19:00') + (cityLabel ? ' · ' + cityLabel : '');
    kpiEl.innerHTML =
        '<div class="kpi-card kpi-blue"><div class="kpi-label">В цехе (активных)</div><div class="kpi-value">' + activeCount + '</div><div class="kpi-foot">В работе: ' + inWork + ' · Закрыто: ' + closed + '</div></div>' +
        '<div class="kpi-card kpi-accent"><div class="kpi-label">Ожидают запчасти</div><div class="kpi-value">' + waiting + '</div><div class="kpi-foot">Проверьте аналоги в СППР</div></div>' +
        '<div class="kpi-card kpi-emerald"><div class="kpi-label">Готовы к выдаче</div><div class="kpi-value">' + ready + '</div><div class="kpi-foot">Всего заказов: ' + list.length + '</div></div>' +
        '<div class="kpi-card kpi-slate"><div class="kpi-label">Сумма в работе</div><div class="kpi-value">' + fmt(activeSum) + ' ₸</div><div class="kpi-foot">Общий оборот: ' + fmt(sumTotal) + ' ₸</div></div>';

    const mMap = {};
    list.forEach(function (o) {
        const m = o.master || 'Не назначен';
        if (!mMap[m]) mMap[m] = { name: m, total: 0, active: 0, ready: 0, sum: 0 };
        mMap[m].total += 1;
        if (o.status === 'Готов к выдаче') mMap[m].ready += 1;
        else if (!['Выдан и оплачен', 'Отменён'].includes(o.status)) mMap[m].active += 1;
        if (o.status !== 'Отменён') mMap[m].sum += Number(o.total) || 0;
    });
    const mList = Object.values(mMap).sort(function (a, b) { return b.sum - a.sum; });
    mastersEl.innerHTML = mList.map(function (m) {
        const pct = sumTotal ? Math.round((m.sum / sumTotal) * 100) : 0;
        return '<div class="master-card">' +
            '<div class="card-header" style="margin-bottom:8px;">' +
            '<div><div class="card-title">' + escHtml(m.name) + '</div><div class="card-sub">Активных: ' + m.active + ' · Готово: ' + m.ready + '</div></div>' +
            '<div class="mono fw-700" style="font-size:14px;">' + fmt(m.sum) + ' ₸</div></div>' +
            '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:#d97706;"></div></div>' +
            '<div class="cell-sub" style="margin-top:5px;">Доля по сумме: ' + pct + '% (' + m.total + ' зак.)</div></div>';
    }).join('');

    queueEl.innerHTML = list.slice(0, 8).map(function (o) {
        const statusCls = STATUS_BADGE[o.status] || 'badge-slate';
        return '<tr>' +
            '<td class="mono fw-600">#' + escHtml(o.id) + '</td>' +
            '<td><div class="cell-main">' + escHtml(o.car) + '</div><div class="cell-sub">' + escHtml(o.client) + ' · ' + escHtml(o.plate) + '</div></td>' +
            '<td>' + escHtml(o.master) + '</td>' +
            '<td><span class="badge ' + statusCls + '">' + escHtml(o.status) + '</span></td>' +
            '<td class="text-right mono fw-600">' + fmt(o.total) + ' ₸</td>' +
            '<td class="text-right"><button class="btn btn-sm" onclick="switchTab(\'orders\');openEditModal(' + o.id + ')">Открыть</button> ' +
            '<button class="btn btn-sm btn-amber-soft" onclick="evaluateSelectedOrder(' + o.id + ')">В СППР</button></td></tr>';
    }).join('');
}

/* ---------------- Period-Aware Analytics ---------------- */

function setAnalyticsPeriod(period) {
    analyticsPeriod = period;
    document.querySelectorAll('[data-period-btn]').forEach(function (b) {
        b.classList.toggle('active', b.dataset.periodBtn === period);
    });
    loadAnalytics();
}

function buildDonutSvg(workSum, partsSum) {
    const total = workSum + partsSum;
    const r = 56, c = 2 * Math.PI * r;
    const workPct = total > 0 ? workSum / total : 0;
    const workLen = c * workPct, partsLen = c - workLen;
    const svg = '<svg width="150" height="150" viewBox="0 0 150 150">' +
        '<circle cx="75" cy="75" r="' + r + '" fill="none" stroke="#eef2f6" stroke-width="20"/>' +
        (total > 0 ? (
            '<circle cx="75" cy="75" r="' + r + '" fill="none" stroke="#0ea5e9" stroke-width="20" stroke-dasharray="' + workLen.toFixed(1) + ' ' + c.toFixed(1) + '" transform="rotate(-90 75 75)"/>' +
            '<circle cx="75" cy="75" r="' + r + '" fill="none" stroke="#d97706" stroke-width="20" stroke-dasharray="' + partsLen.toFixed(1) + ' ' + c.toFixed(1) + '" stroke-dashoffset="' + (-workLen).toFixed(1) + '" transform="rotate(-90 75 75)"/>'
        ) : '') +
        '<text x="75" y="72" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">' + (total > 0 ? Math.round(workPct * 100) + '%' : '0%') + '</text>' +
        '<text x="75" y="88" text-anchor="middle" font-size="10" fill="#64748b">работы</text></svg>';
    return '<div class="donut-wrap">' + svg +
        '<div class="donut-legend">' +
        '<div class="donut-leg-item"><span><span class="legend-dot" style="background:#0ea5e9;"></span> Работы</span><span class="mono fw-600">' + fmt(workSum) + ' ₸</span></div>' +
        '<div class="donut-leg-item"><span><span class="legend-dot" style="background:#d97706;"></span> Запчасти</span><span class="mono fw-600">' + fmt(partsSum) + ' ₸</span></div>' +
        '<div class="donut-leg-item" style="border-top:1px solid var(--border);padding-top:8px;"><span class="fw-600">Итого</span><span class="mono fw-700">' + fmt(total) + ' ₸</span></div></div></div>';
}

async function loadAnalytics(silent) {
    try {
        analyticsData = await apiFetch('/api/analytics?period=' + encodeURIComponent(analyticsPeriod));
        document.getElementById('nav-evals-count').textContent = String(analyticsData.expert_stats.total_evaluations);
        const odWarn = document.getElementById('onedrive-warning');
        if (odWarn) odWarn.classList.toggle('hidden', !(analyticsData.db_info && analyticsData.db_info.in_onedrive));
        if (!silent || !document.getElementById('tab-analytics').classList.contains('hidden')) {
            renderAnalytics();
        }
    } catch (err) {
        if (!silent) showToast('Ошибка загрузки аналитики: ' + err.message, 'error');
    }
}

function renderAnalytics() {
    if (!analyticsData) return;
    const s = analyticsData.shift;
    const es = analyticsData.expert_stats;
    document.getElementById('analytics-kpis').innerHTML =
        '<div class="kpi-card kpi-slate"><div class="kpi-label">Оборот за период</div><div class="kpi-value">' + fmt(s.total_revenue) + ' ₸</div><div class="kpi-foot">Заказов: ' + s.total_orders + ' · В корзине: ' + s.deleted_count + '</div></div>' +
        '<div class="kpi-card kpi-emerald"><div class="kpi-label">Оплачено / К оплате</div><div class="kpi-value">' + fmt(s.paid_revenue) + ' ₸</div><div class="kpi-foot">Остаток: ' + fmt(s.unpaid_revenue) + ' ₸</div></div>' +
        '<div class="kpi-card kpi-blue"><div class="kpi-label">Средний чек</div><div class="kpi-value">' + fmt(s.avg_check) + ' ₸</div><div class="kpi-foot">Закрыто: ' + s.closed_count + '</div></div>' +
        '<div class="kpi-card kpi-accent"><div class="kpi-label">Расчётов СППР</div><div class="kpi-value">' + es.total_evaluations + '</div><div class="kpi-foot">Бэкапов БД: ' + (analyticsData.db_info ? analyticsData.db_info.backups_count : 0) + '</div></div>';

    document.getElementById('analytics-donut').innerHTML = buildDonutSvg(s.work_revenue, s.parts_revenue);

    const statusColors = { 'Диагностика': '#64748b', 'В работе': '#3b82f6', 'Ожидает запчасти': '#d97706', 'Готов к выдаче': '#10b981', 'Выдан и оплачен': '#059669', 'Отменён': '#ef4444' };
    const stMax = Math.max(1, s.total_orders);
    document.getElementById('analytics-statuses').innerHTML = Object.keys(analyticsData.status_counts).map(function (st) {
        const cnt = analyticsData.status_counts[st];
        const pct = Math.round((cnt / stMax) * 100);
        return '<div class="bar-row"><div class="bar-meta"><span>' + escHtml(st) + '</span><span class="mono fw-600">' + cnt + ' (' + pct + '%)</span></div>' +
            '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:' + (statusColors[st] || '#64748b') + ';"></div></div></div>';
    }).join('');

    const bc = analyticsData.budget_counts, wc = es.winner_counts;
    const oMax = Math.max(1, bc.A + bc.B + bc.C), eMax = Math.max(1, wc.A + wc.B + wc.C);
    const labels = { A: 'A · Оригинал (OEM)', B: 'B · Аналоги (Aftermarket)', C: 'C · Базовый ремонт' };
    document.getElementById('analytics-abc').innerHTML = ['A', 'B', 'C'].map(function (k) {
        return '<div class="bar-row"><div class="bar-meta"><span class="fw-600">' + labels[k] + '</span><span class="text-muted">Заказы: <b>' + bc[k] + '</b> · СППР: <b>' + wc[k] + '</b></span></div>' +
            '<div class="bar-track" style="height:6px;margin-bottom:3px;"><div class="bar-fill" style="width:' + Math.round((bc[k] / oMax) * 100) + '%;background:#64748b;"></div></div>' +
            '<div class="bar-track" style="height:6px;"><div class="bar-fill" style="width:' + Math.round((wc[k] / eMax) * 100) + '%;background:' + ALT_COLORS[k] + ';"></div></div></div>';
    }).join('');

    const topRules = es.top_rules || [];
    if (!topRules.length) {
        document.getElementById('analytics-rules').innerHTML = '<div class="text-muted">Пока нет сохранённых расчётов СППР</div>';
    } else {
        const rMax = Math.max(1, topRules[0].count);
        document.getElementById('analytics-rules').innerHTML = topRules.slice(0, 6).map(function (r) {
            return '<div class="bar-row"><div class="bar-meta"><span>' + escHtml(r.rule_id) + '</span><span class="mono fw-600">' + r.count + ' раз</span></div>' +
                '<div class="bar-track"><div class="bar-fill" style="width:' + Math.round((r.count / rMax) * 100) + '%;background:#d97706;"></div></div></div>';
        }).join('');
    }
}

/* ---------------- Pricelist + Stock + Edit ---------------- */

async function loadPricelist() {
    try {
        pricelist = await apiFetch('/api/pricelist');
        renderPricelistCategories();
        renderPricelist();
    } catch (err) {
        showToast('Ошибка загрузки прайс-листа: ' + err.message, 'error');
    }
}

function renderPricelistCategories() {
    const cats = [];
    pricelist.forEach(function (it) { if (!cats.includes(it.category)) cats.push(it.category); });
    const el = document.getElementById('price-categories');
    let html = '<button class="pill-btn' + (activePriceCategory === '' ? ' active' : '') + '" onclick="setPriceCategory(\'\')">Все</button>';
    cats.forEach(function (c) {
        html += '<button class="pill-btn' + (activePriceCategory === c ? ' active' : '') + '" onclick="setPriceCategory(\'' + escHtml(c) + '\')">' + escHtml(c) + '</button>';
    });
    el.innerHTML = html;
}

function setPriceCategory(cat) {
    activePriceCategory = cat;
    renderPricelistCategories();
    renderPricelist();
}

function renderPricelist() {
    const q = (document.getElementById('price-search').value || '').toLowerCase().trim();
    const rows = pricelist.filter(function (it) {
        const matchCat = !activePriceCategory || it.category === activePriceCategory;
        const matchQ = !q || (it.name + ' ' + it.parts_hint + ' ' + it.category).toLowerCase().includes(q);
        return matchCat && matchQ;
    });
    const tbody = document.getElementById('pricelist-tbody');
    if (!rows.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted" style="padding:24px;">Позиции не найдены</td></tr>';
    } else {
        tbody.innerHTML = rows.map(function (it) {
            const sa = it.stock_a ?? 0, sb = it.stock_b ?? 0, sc = it.stock_c ?? 0;
            const stA = sa === 0 ? '<span class="badge badge-red" style="font-size:10px;padding:0 5px;">0</span>' : sa;
            return '<tr>' +
                '<td><span class="badge badge-slate">' + escHtml(it.category) + '</span></td>' +
                '<td><div class="cell-main">' + escHtml(it.name) + '</div><div class="cell-sub">' + escHtml(it.parts_hint || '—') + '</div></td>' +
                '<td class="text-right mono fw-600">' + fmt(it.work_cost) + '</td>' +
                '<td class="text-right mono">' + fmt(it.part_a_cost) + '<div class="cell-sub">ост: ' + stA + '</div></td>' +
                '<td class="text-right mono fw-600" style="color:#92400e;">' + fmt(it.part_b_cost) + '<div class="cell-sub">ост: ' + sb + '</div></td>' +
                '<td class="text-right mono">' + fmt(it.part_c_cost) + '<div class="cell-sub">ост: ' + sc + '</div></td>' +
                '<td class="text-center text-muted">' + escHtml(it.duration) + '</td>' +
                '<td class="text-right">' +
                '<button class="btn btn-sm" onclick="openPricelistEditModal(' + it.id + ')">Изм.</button> ' +
                '<button class="btn btn-sm" onclick="startOrderFromPrice(' + it.id + ')">В заказ</button> ' +
                '<button class="btn btn-sm btn-danger" onclick="removePricelistItem(' + it.id + ')">Уд.</button></td></tr>';
        }).join('');
    }
    document.getElementById('pricelist-count').textContent = 'Показано ' + rows.length + ' из ' + pricelist.length + ' позиций';
}

function openPricelistModal() {
    if (!requirePerm('pricelist:write', 'Добавлять позиции прайс-листа может только Администратор')) return;
    document.getElementById('pl-edit-id').value = '';
    document.getElementById('pl-modal-title').textContent = 'Новая позиция прайс-листа';
    document.getElementById('pl-name').value = '';
    document.getElementById('pl-parts-hint').value = '';
    document.getElementById('pl-duration').value = '1–2 ч';
    document.getElementById('pl-work-cost').value = '15000';
    document.getElementById('pl-a-cost').value = '50000';
    document.getElementById('pl-b-cost').value = '30000';
    document.getElementById('pl-c-cost').value = '18000';
    document.getElementById('pl-stock-a').value = '2';
    document.getElementById('pl-stock-b').value = '6';
    document.getElementById('pl-stock-c').value = '8';
    openModal('modal-pricelist-new');
}

function openPricelistEditModal(id) {
    if (!requirePerm('pricelist:write', 'Редактировать прайс-лист и остатки может только Администратор')) return;
    const it = pricelist.find(function (x) { return x.id === id; });
    if (!it) return;
    document.getElementById('pl-edit-id').value = String(it.id);
    document.getElementById('pl-modal-title').textContent = 'Редактировать позицию #' + it.id;
    document.getElementById('pl-category').value = it.category;
    document.getElementById('pl-name').value = it.name;
    document.getElementById('pl-parts-hint').value = it.parts_hint || '';
    document.getElementById('pl-duration').value = it.duration || '—';
    document.getElementById('pl-work-cost').value = it.work_cost;
    document.getElementById('pl-a-cost').value = it.part_a_cost;
    document.getElementById('pl-b-cost').value = it.part_b_cost;
    document.getElementById('pl-c-cost').value = it.part_c_cost;
    document.getElementById('pl-stock-a').value = it.stock_a ?? 2;
    document.getElementById('pl-stock-b').value = it.stock_b ?? 6;
    document.getElementById('pl-stock-c').value = it.stock_c ?? 8;
    openModal('modal-pricelist-new');
}

async function submitPricelistNew() {
    if (!requirePerm('pricelist:write', 'Недостаточно прав')) return;
    const editId = document.getElementById('pl-edit-id').value;
    const body = {
        category: document.getElementById('pl-category').value,
        name: document.getElementById('pl-name').value.trim(),
        parts_hint: document.getElementById('pl-parts-hint').value.trim(),
        duration: document.getElementById('pl-duration').value.trim() || '—',
        work_cost: Math.max(0, parseInt(document.getElementById('pl-work-cost').value, 10) || 0),
        part_a_cost: Math.max(0, parseInt(document.getElementById('pl-a-cost').value, 10) || 0),
        part_b_cost: Math.max(0, parseInt(document.getElementById('pl-b-cost').value, 10) || 0),
        part_c_cost: Math.max(0, parseInt(document.getElementById('pl-c-cost').value, 10) || 0),
        stock_a: Math.max(0, parseInt(document.getElementById('pl-stock-a').value, 10) || 0),
        stock_b: Math.max(0, parseInt(document.getElementById('pl-stock-b').value, 10) || 0),
        stock_c: Math.max(0, parseInt(document.getElementById('pl-stock-c').value, 10) || 0)
    };
    if (!body.name) { showToast('Укажите название работы', 'error'); return; }
    try {
        if (editId) {
            await apiFetch('/api/pricelist/' + editId, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
            showToast('Позиция обновлена', 'success');
        } else {
            await apiFetch('/api/pricelist', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
            showToast('Позиция добавлена', 'success');
        }
        closeModal('modal-pricelist-new');
        await loadPricelist();
    } catch (err) {
        showToast('Ошибка сохранения: ' + err.message, 'error');
    }
}

async function removePricelistItem(id) {
    if (!requirePerm('pricelist:write', 'Удалять позиции прайс-листа может только Администратор')) return;
    const ok = await askConfirm('Удалить позицию', 'Удалить выбранную услугу из прайс-листа?', 'Удалить');
    if (!ok) return;
    try {
        await apiFetch('/api/pricelist/' + id, { method: 'DELETE' });
        showToast('Позиция удалена', 'success');
        await loadPricelist();
    } catch (err) {
        showToast('Ошибка удаления: ' + err.message, 'error');
    }
}

function startOrderFromPrice(itemId) {
    const item = pricelist.find(function (x) { return x.id === itemId; });
    if (!item) return;
    openNewModal();
    document.getElementById('new-work').value = item.name + (item.parts_hint ? ' (' + item.parts_hint + ')' : '');
}

/* ---------------- Admin Ops: Audit Log, Backups, Masters ---------------- */

async function openAdminOpsModal() {
    if (!requirePerm('audit:read', 'Доступно только Администратору')) return;
    switchTab('settings');
    if (typeof switchSettingsPane === 'function') switchSettingsPane('system');
}

async function refreshAuditLog() {
    try {
        const rows = await apiFetch('/api/audit?limit=40');
        document.getElementById('audit-tbody').innerHTML = rows.length ? rows.map(function (r) {
            return '<tr><td class="mono text-muted" style="font-size:11px;">' + escHtml(r.created_at.replace('T', ' ')) + '</td>' +
                '<td><b>' + escHtml(r.actor_name) + '</b> <span class="text-soft">(' + escHtml(r.actor_role) + ')</span></td>' +
                '<td><span class="badge badge-slate mono">' + escHtml(r.action) + '</span></td>' +
                '<td class="mono">' + escHtml(r.entity_type + ' #' + r.entity_id) + '</td></tr>';
        }).join('') : '<tr><td colspan="4" class="text-center text-muted">Журнал пуст</td></tr>';
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function refreshBackupsList() {
    try {
        const data = await apiFetch('/api/backups');
        const list = data.backups || [];
        document.getElementById('backups-list').innerHTML = list.length ? list.map(function (b) {
            return '<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--border);font-size:11px;">' +
                '<span class="mono">' + escHtml(b.filename) + '</span>' +
                '<span class="text-muted">' + Math.round(b.size_bytes / 1024) + ' КБ · ' + escHtml(b.created_at.replace('T', ' ')) + '</span></div>';
        }).join('') : '<div class="text-muted" style="font-size:11px;">Резервных копий пока нет</div>';
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function createBackupNow() {
    try {
        const info = await apiFetch('/api/backups', { method: 'POST' });
        showToast('Бэкап создан: ' + info.filename, 'success');
        await Promise.all([refreshBackupsList(), loadAnalytics(true)]);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function refreshMastersAdmin() {
    await loadMasters();
    document.getElementById('masters-admin-list').innerHTML = mastersList.map(function (m) {
        return '<div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid var(--border);font-size:12px;">' +
            '<span><b>' + escHtml(m.name) + '</b> · <span class="text-muted">' + escHtml(m.specialty) + '</span></span>' +
            '<button class="btn btn-sm btn-danger" onclick="removeMaster(' + m.id + ')">Убрать</button></div>';
    }).join('');
}

async function addMasterFromAdmin() {
    const name = document.getElementById('new-master-name').value.trim();
    const spec = document.getElementById('new-master-spec').value.trim() || 'Механик';
    if (!name) return;
    try {
        await apiFetch('/api/masters', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name, specialty: spec }) });
        document.getElementById('new-master-name').value = '';
        showToast('Мастер добавлен: ' + name, 'success');
        await refreshMastersAdmin();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function removeMaster(mid) {
    try {
        await apiFetch('/api/masters/' + mid, { method: 'DELETE' });
        showToast('Мастер скрыт из активного списка', 'info');
        await refreshMastersAdmin();
    } catch (err) {
        showToast(err.message, 'error');
    }
}
