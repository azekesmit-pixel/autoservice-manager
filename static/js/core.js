/* AutoService Manager — Core Utilities, Real Backend Auth, Theme, Ctrl+K */
'use strict';

let activeRole = 'reception';
let loginModalLocked = false;
let loginUsersCache = [];
let selectedLoginUsername = '';
let currentUser = { user_id: null, username: '', role: 'reception', display_name: 'Алексей Ким', avatar: 'АК', has_password: false, perms: [] };
let confirmResolver = null;
let cmdkItems = [];
let cmdkActiveIndex = 0;

const IS_DESKTOP_APP = navigator.userAgent.includes('AutoServiceDesktop');

const TABS = {
    shift: 'Рабочая смена',
    orders: 'Заказ-наряды',
    analytics: 'Аналитика и цех',
    expert: 'Экспертная оценка',
    pricelist: 'Прайс-лист',
    settings: 'Настройки'
};

const ROLE_META = {
    reception: {
        name: 'Приёмщик',
        user: 'Алексей Ким',
        avatar: 'АК',
        desc: 'Приёмка и редактирование заказов, запуск расчёта СППР, просмотр прайс-листа.'
    },
    mechanic: {
        name: 'Механик',
        user: 'Дмитрий Волков',
        avatar: 'ДВ',
        desc: 'Смена статусов заказов в цехе, ввод экспертных оценок и запуск расчёта СППР.'
    },
    admin: {
        name: 'Администратор',
        user: 'Руководитель СТО',
        avatar: 'АД',
        desc: 'Полный доступ: удаление/восстановление, веса/МАИ, пороги правил, прайс-лист, мастера, аудит и бэкапы.'
    }
};

function escHtml(v) {
    return String(v ?? '').replace(/[&<>"']/g, function (ch) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
}

function fmt(n) {
    return String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
}

function todayShort() {
    const d = new Date();
    return String(d.getDate()).padStart(2, '0') + '.' +
        String(d.getMonth() + 1).padStart(2, '0') + '.' + d.getFullYear();
}

function headerDate() {
    const days = ['Воскресенье', 'Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота'];
    const months = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
    const d = new Date();
    return days[d.getDay()] + ', ' + d.getDate() + ' ' + months[d.getMonth()] + ' ' + d.getFullYear();
}

function showToast(message, type) {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const el = document.createElement('div');
    el.className = 'toast toast-' + (type || 'info');
    el.textContent = message;
    container.appendChild(el);
    setTimeout(function () {
        el.style.opacity = '0';
        el.style.transform = 'translateY(8px)';
        el.style.transition = 'all 180ms ease-out';
        setTimeout(function () { el.remove(); }, 200);
    }, 3400);
}

function askConfirm(title, message, okLabel) {
    document.getElementById('confirm-title').textContent = title || 'Подтверждение';
    document.getElementById('confirm-message').textContent = message || '';
    document.getElementById('confirm-ok-btn').textContent = okLabel || 'Подтвердить';
    openModal('modal-confirm');
    return new Promise(function (resolve) { confirmResolver = resolve; });
}

function resolveConfirm(result) {
    closeModal('modal-confirm');
    if (confirmResolver) {
        const fn = confirmResolver;
        confirmResolver = null;
        fn(Boolean(result));
    }
}

async function apiFetch(url, options) {
    const opts = Object.assign({ credentials: 'same-origin' }, options || {});
    const res = await fetch(url, opts);
    if (!res.ok) {
        let msg = 'Ошибка сервера (' + res.status + ')';
        try {
            const errData = await res.json();
            if (errData && errData.detail) {
                msg = Array.isArray(errData.detail)
                    ? errData.detail.map(function (d) { return d.msg || JSON.stringify(d); }).join('; ')
                    : String(errData.detail);
            }
        } catch (_) {}
        throw new Error(msg);
    }
    return await res.json();
}

function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('open');
}

function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('open');
}

/* ---------------- Navigation ---------------- */

function switchTab(tab) {
    document.querySelectorAll('.tab-panel').forEach(function (el) { el.classList.add('hidden'); });
    document.getElementById('tab-' + tab).classList.remove('hidden');
    document.querySelectorAll('.menu-link').forEach(function (el) {
        el.classList.toggle('active', el.dataset.tab === tab);
    });
    document.getElementById('breadcrumb-text').textContent = TABS[tab] || tab;

    if (tab === 'shift') renderShiftTab();
    if (tab === 'analytics') loadAnalytics();
    if (tab === 'expert') {
        loadExpertMeta();
        populateExpertOrderSelect();
        loadExpertHistory(true);
    }
    if (tab === 'pricelist') loadPricelist();
    if (tab === 'settings' && typeof loadSettingsTab === 'function') loadSettingsTab();
}

async function refreshAllData() {
    await Promise.all([loadMasters(), loadOrders(), loadPricelist(), loadAnalytics(true)]);
    renderShiftTab();
}

/* ---------------- Theme Manager ---------------- */

function initTheme() {
    const saved = localStorage.getItem('autoservice_theme') || 'light';
    setTheme(saved, true);
}

function setTheme(theme, silent) {
    const t = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.dataset.theme = t;
    localStorage.setItem('autoservice_theme', t);
    const btn = document.getElementById('theme-toggle-btn');
    if (btn) btn.textContent = t === 'dark' ? 'Светлая тема' : 'Тёмная тема';
    if (!silent) showToast('Тема переключена: ' + (t === 'dark' ? 'тёмная' : 'светлая'), 'info');
}

function toggleTheme() {
    const curr = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
    setTheme(curr === 'dark' ? 'light' : 'dark', false);
}

/* ---------------- Real Backend Auth / Per-Master Login ---------------- */

async function initAuth() {
    if (typeof loadAppSettings === 'function') {
        await loadAppSettings();
    }
    try {
        let me = await apiFetch('/api/auth/me');
        if (me && me.authenticated) {
            currentUser = me;
            activeRole = me.role || 'reception';
            applyRoleUI();
            return true;
        }
        const info = await apiFetch('/api/auth/users');
        loginUsersCache = info.users || [];
        const reqLogin = Boolean(info.require_login);
        const rec = loginUsersCache.find(function (u) { return u.username === 'reception' && !u.has_password; }) ||
            loginUsersCache.find(function (u) { return u.role === 'reception' && !u.has_password; });
        if (!reqLogin && rec) {
            me = await apiFetch('/api/auth/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username: rec.username, password: '' })
            });
            currentUser = me;
            activeRole = me.role || 'reception';
            applyRoleUI();
            return true;
        }
        applyRoleUI();
        await openRoleModal(true);
        return false;
    } catch (err) {
        showToast('Ошибка инициализации сессии: ' + err.message, 'error');
        return false;
    }
}

function hasPerm(permKey) {
    return Array.isArray(currentUser.perms) && currentUser.perms.includes(permKey);
}

function requirePerm(permKey, msg) {
    if (hasPerm(permKey)) return true;
    showToast(msg || 'Недостаточно прав для текущей роли. Переключитесь на Администратора.', 'error');
    return false;
}

function applyRoleUI() {
    const r = ROLE_META[activeRole] || ROLE_META.reception;
    const roleBtn = document.getElementById('role-btn');
    if (roleBtn) {
        roleBtn.textContent = currentUser.display_name ? (currentUser.display_name + ' · ' + r.name) : r.name;
    }
    const av = document.getElementById('sidebar-avatar');
    const un = document.getElementById('sidebar-user-name');
    const ur = document.getElementById('sidebar-user-role');
    if (av) av.textContent = currentUser.avatar || r.avatar;
    if (un) un.textContent = currentUser.display_name || r.user;
    if (ur) ur.textContent = currentUser.username ? ('@' + currentUser.username + ' · ' + r.name) : r.name;

    const rulesBtn = document.getElementById('btn-open-rules');
    const ahpBtn = document.getElementById('btn-open-ahp');
    const adminOpsBtn = document.getElementById('btn-admin-ops');
    const trashToggle = document.getElementById('orders-trash-wrap');
    const deskBtn = document.getElementById('btn-launch-desktop');

    if (rulesBtn) rulesBtn.classList.toggle('role-locked', !hasPerm('sppr:config'));
    if (ahpBtn) ahpBtn.classList.toggle('role-locked', !hasPerm('sppr:config'));
    if (adminOpsBtn) adminOpsBtn.classList.toggle('hidden', !hasPerm('audit:read'));
    if (trashToggle) trashToggle.classList.toggle('hidden', !hasPerm('orders:restore'));
    if (deskBtn && IS_DESKTOP_APP) deskBtn.classList.add('hidden');
}

async function openRoleModal(locked) {
    loginModalLocked = Boolean(locked);
    const closeBtn = document.getElementById('role-modal-close');
    const cancelBtn = document.getElementById('role-modal-cancel');
    const logoutBtn = document.getElementById('role-modal-logout');
    if (closeBtn) closeBtn.classList.toggle('hidden', loginModalLocked);
    if (cancelBtn) cancelBtn.classList.toggle('hidden', loginModalLocked);
    if (logoutBtn) logoutBtn.classList.toggle('hidden', loginModalLocked || !currentUser.username);

    try {
        const info = await apiFetch('/api/auth/users');
        loginUsersCache = info.users || [];
    } catch (_) {}

    const preferred = currentUser.username || (loginUsersCache[0] ? loginUsersCache[0].username : 'reception');
    selectedLoginUsername = preferred;
    const unInp = document.getElementById('login-username-input');
    const pwInp = document.getElementById('login-password-input');
    if (unInp) unInp.value = preferred;
    if (pwInp) { pwInp.value = ''; pwInp.type = 'password'; }

    renderLoginUserCards();
    openModal('modal-role');
    setTimeout(function () {
        const sel = loginUsersCache.find(function (u) { return u.username === selectedLoginUsername; });
        if (sel && sel.has_password && pwInp) pwInp.focus();
    }, 40);
}

function renderLoginUserCards() {
    const container = document.getElementById('role-cards');
    if (!container) return;
    if (!loginUsersCache.length) {
        container.innerHTML = '<div class="text-muted" style="font-size:12px;">Пользователи не найдены</div>';
        return;
    }
    container.innerHTML = loginUsersCache.map(function (u) {
        const rName = (ROLE_META[u.role] && ROLE_META[u.role].name) || u.role;
        const activeCls = selectedLoginUsername === u.username ? ' active' : '';
        const lockTag = u.has_password
            ? '<span class="badge badge-amber" style="font-size:10px;padding:1px 6px;">Пароль</span>'
            : '<span class="badge badge-slate" style="font-size:10px;padding:1px 6px;">Без пароля</span>';
        const sub = '@' + u.username + ' · ' + rName + (u.specialty ? ' · ' + u.specialty : '');
        return '<div class="user-list-card' + activeCls + '" onclick="selectLoginUser(\'' + escHtml(u.username) + '\')">' +
            '<div class="avatar" style="width:30px;height:30px;font-size:10px;flex-shrink:0;">' + escHtml(u.avatar) + '</div>' +
            '<div style="flex:1;min-width:0;">' +
            '<div class="role-card-title" style="display:flex;align-items:center;justify-content:space-between;gap:6px;">' +
            '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + escHtml(u.display_name) + '</span>' + lockTag + '</div>' +
            '<div class="role-card-desc">' + escHtml(sub) + '</div></div></div>';
    }).join('');
}

function selectLoginUser(username) {
    selectedLoginUsername = username;
    const unInp = document.getElementById('login-username-input');
    const pwInp = document.getElementById('login-password-input');
    if (unInp) unInp.value = username;
    if (pwInp) pwInp.value = '';
    renderLoginUserCards();
    const u = loginUsersCache.find(function (x) { return x.username === username; });
    if (u && u.has_password && pwInp) {
        setTimeout(function () { pwInp.focus(); }, 30);
    }
}

async function submitLoginForm() {
    const username = (document.getElementById('login-username-input').value || '').trim();
    const password = document.getElementById('login-password-input').value || '';
    if (!username) {
        showToast('Выберите сотрудника или введите логин', 'error');
        return;
    }
    try {
        const res = await apiFetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: username, password: password })
        });
        currentUser = res;
        activeRole = res.role;
        loginModalLocked = false;
        applyRoleUI();
        closeModal('modal-role');
        showToast('Вход выполнен: ' + res.display_name + ' (' + ((ROLE_META[activeRole] && ROLE_META[activeRole].name) || activeRole) + ')', 'success');
        if (typeof supportLoaded !== 'undefined') {
            supportLoaded = false;
            const drawer = document.getElementById('support-drawer');
            if (drawer && !drawer.classList.contains('hidden')) loadSupportMessages();
        }
        await Promise.all([loadMasters(), loadOrders()]);
        const settingsTab = document.getElementById('tab-settings');
        if (settingsTab && !settingsTab.classList.contains('hidden') && typeof loadSettingsTab === 'function') {
            loadSettingsTab();
        }
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function logoutCurrentUser() {
    try {
        await apiFetch('/api/auth/logout', { method: 'POST' });
    } catch (_) {}
    currentUser = { user_id: null, username: '', email: '', role: 'reception', display_name: 'Гость', avatar: '?', has_password: false, perms: [] };
    activeRole = 'reception';
    applyRoleUI();
    showToast('Вы вышли из учётной записи', 'info');
    await openRoleModal(true);
}

function openRegisterModal() {
    ['reg-name', 'reg-email', 'reg-username', 'reg-password', 'reg-confirm'].forEach(function (id) {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    const sp = document.getElementById('reg-specialty');
    if (sp) sp.value = 'Механик';
    openModal('modal-register');
}

async function submitRegisterForm() {
    const body = {
        display_name: (document.getElementById('reg-name').value || '').trim(),
        email: (document.getElementById('reg-email').value || '').trim(),
        username: (document.getElementById('reg-username').value || '').trim(),
        specialty: (document.getElementById('reg-specialty').value || '').trim() || 'Механик',
        password: document.getElementById('reg-password').value || '',
        confirm_password: document.getElementById('reg-confirm').value || ''
    };
    if (body.password !== body.confirm_password) {
        showToast('Пароль и подтверждение пароля не совпадают', 'error');
        return;
    }
    try {
        const res = await apiFetch('/api/auth/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        currentUser = res;
        activeRole = res.role;
        loginModalLocked = false;
        applyRoleUI();
        closeModal('modal-register');
        closeModal('modal-role');
        showToast('Регистрация выполнена! Добро пожаловать, ' + res.display_name, 'success');
        await Promise.all([loadMasters(), loadOrders()]);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function openForgotPasswordModal() {
    ['fp-email', 'fp-code', 'fp-new-pass', 'fp-confirm-pass'].forEach(function (id) {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    const box = document.getElementById('fp-status-box');
    if (box) { box.className = 'ai-test-box hidden mb-3'; box.textContent = ''; }
    if (currentUser && currentUser.email) {
        const em = document.getElementById('fp-email');
        if (em) em.value = currentUser.email;
    }
    openModal('modal-forgot-pass');
}

async function requestResetCode() {
    const email = (document.getElementById('fp-email').value || '').trim();
    const box = document.getElementById('fp-status-box');
    if (!email) { showToast('Укажите Email учётной записи', 'error'); return; }
    try {
        const res = await apiFetch('/api/auth/forgot-password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email })
        });
        if (box) {
            box.className = 'ai-test-box ai-test-ok mb-3';
            box.textContent = res.message + (res.demo_code ? (' Код (локальный режим): ' + res.demo_code) : '');
        }
        if (res.demo_code) {
            document.getElementById('fp-code').value = res.demo_code;
        }
        showToast('Код восстановления сформирован', 'success');
    } catch (err) {
        if (box) {
            box.className = 'ai-test-box ai-test-err mb-3';
            box.textContent = err.message;
        }
        showToast(err.message, 'error');
    }
}

async function submitForgotPasswordReset() {
    const body = {
        email: (document.getElementById('fp-email').value || '').trim(),
        code: (document.getElementById('fp-code').value || '').trim(),
        new_password: document.getElementById('fp-new-pass').value || '',
        confirm_password: document.getElementById('fp-confirm-pass').value || ''
    };
    try {
        await apiFetch('/api/auth/reset-password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        closeModal('modal-forgot-pass');
        showToast('Пароль успешно сброшен. Войдите с новым паролем.', 'success');
        await openRoleModal(false);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

/* ---------------- Command Palette (Ctrl+K) ---------------- */

function openCmdPalette() {
    document.getElementById('cmdk-input').value = '';
    cmdkActiveIndex = 0;
    renderCmdkList();
    openModal('modal-cmdk');
    setTimeout(function () { document.getElementById('cmdk-input').focus(); }, 30);
}

function buildCmdkCatalog() {
    const items = [
        { group: 'Разделы', title: 'Рабочая смена', sub: 'KPI и загрузка мастеров', run: function () { switchTab('shift'); } },
        { group: 'Разделы', title: 'Заказ-наряды', sub: 'Реестр, фильтры и смета', run: function () { switchTab('orders'); } },
        { group: 'Разделы', title: 'Аналитика и цех', sub: 'SVG-графики за период', run: function () { switchTab('analytics'); } },
        { group: 'Разделы', title: 'Экспертная оценка (СППР)', sub: 'Матрица оценок, веса, МАИ', run: function () { switchTab('expert'); } },
        { group: 'Разделы', title: 'Прайс-лист и склад', sub: 'Работы, цены A/B/C, остатки', run: function () { switchTab('pricelist'); } },
        { group: 'Разделы', title: 'Настройки', sub: 'Авторизация, мастера, СТО, СППР, ИИ и БД', run: function () { switchTab('settings'); } },
        { group: 'Действия', title: 'Новый заказ-наряд', sub: 'Приёмка автомобиля', run: function () { switchTab('orders'); openNewModal(); } },
        { group: 'Действия', title: 'Открыть МАИ (Саати)', sub: 'Попарное сравнение критериев', run: function () { switchTab('expert'); openAhpModal(); } },
        { group: 'Действия', title: 'Переключить тему', sub: 'Светлая / тёмная рабочая область', run: function () { toggleTheme(); } },
        { group: 'Действия', title: 'Сменить пользователя / войти', sub: 'Вход по логину и паролю мастера', run: function () { openRoleModal(false); } },
        { group: 'Действия', title: 'Открыть ИИ-помощника поддержки', sub: 'Чат со службой поддержки и базой СТО', run: function () { toggleSupportDrawer(true); } },
        { group: 'Действия', title: 'Экспорт истории СППР в CSV', sub: 'Скачать архив расчётов', run: function () { downloadHistoryCsv(); } }
    ];
    if (hasPerm('users:write')) {
        items.push({ group: 'Администрирование', title: 'Мастера и пароли', sub: 'Создание мастеров, логинов и паролей', run: function () { switchTab('settings'); switchSettingsPane('users'); } });
    }
    if (hasPerm('audit:read')) {
        items.push({ group: 'Администрирование', title: 'Аудит и резервные копии БД', sub: 'Журнал событий и бэкапы SQLite', run: function () { switchTab('settings'); switchSettingsPane('system'); } });
    }
    (typeof allOrdersCache !== 'undefined' ? allOrdersCache : []).slice(0, 15).forEach(function (o) {
        items.push({
            group: 'Заказ-наряды',
            title: '#' + o.id + ' · ' + o.client,
            sub: o.car + ' · ' + o.plate + ' · ' + o.status,
            run: function () { switchTab('orders'); selectedId = o.id; renderOrdersTable(); openEditModal(o.id); }
        });
    });
    (typeof pricelist !== 'undefined' ? pricelist : []).slice(0, 12).forEach(function (p) {
        items.push({
            group: 'Прайс-лист',
            title: p.name,
            sub: p.category + ' · работа ' + fmt(p.work_cost) + ' ₸',
            run: function () { switchTab('pricelist'); document.getElementById('price-search').value = p.name; renderPricelist(); }
        });
    });
    return items;
}

function renderCmdkList() {
    const q = (document.getElementById('cmdk-input').value || '').toLowerCase().trim();
    const all = buildCmdkCatalog();
    cmdkItems = !q ? all.slice(0, 14) : all.filter(function (it) {
        return (it.title + ' ' + it.sub + ' ' + it.group).toLowerCase().includes(q);
    }).slice(0, 18);
    if (cmdkActiveIndex >= cmdkItems.length) cmdkActiveIndex = 0;

    const listEl = document.getElementById('cmdk-list');
    if (!cmdkItems.length) {
        listEl.innerHTML = '<div class="text-center text-muted" style="padding:20px;">Ничего не найдено</div>';
        return;
    }
    let lastGroup = '';
    let html = '';
    cmdkItems.forEach(function (it, idx) {
        if (it.group !== lastGroup) {
            html += '<div class="cmdk-group">' + escHtml(it.group) + '</div>';
            lastGroup = it.group;
        }
        html += '<div class="cmdk-item' + (idx === cmdkActiveIndex ? ' active' : '') + '" onclick="runCmdkItem(' + idx + ')">' +
            '<div><div class="fw-600">' + escHtml(it.title) + '</div><div class="cmdk-item-sub">' + escHtml(it.sub) + '</div></div>' +
            '<span class="text-soft mono" style="font-size:10px;">↵</span></div>';
    });
    listEl.innerHTML = html;
}

function onCmdkKeydown(e) {
    if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (cmdkItems.length) { cmdkActiveIndex = (cmdkActiveIndex + 1) % cmdkItems.length; renderCmdkList(); }
    } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (cmdkItems.length) { cmdkActiveIndex = (cmdkActiveIndex - 1 + cmdkItems.length) % cmdkItems.length; renderCmdkList(); }
    } else if (e.key === 'Enter') {
        e.preventDefault();
        runCmdkItem(cmdkActiveIndex);
    }
}

function runCmdkItem(idx) {
    const it = cmdkItems[idx];
    if (!it) return;
    closeModal('modal-cmdk');
    it.run();
}

/* ---------------- Bootstrap ---------------- */

document.addEventListener('click', function () {
    const dd = document.getElementById('status-dd');
    if (dd) dd.classList.add('hidden');
});

document.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        openCmdPalette();
        return;
    }
    if (e.key === 'Escape') {
        const list = ['modal-new', 'modal-edit', 'modal-pricelist-new', 'modal-confirm', 'modal-ahp', 'modal-rules', 'modal-cmdk', 'modal-admin-ops', 'modal-user-form', 'modal-reset-pass', 'modal-register', 'modal-forgot-pass', 'modal-send-email'];
        if (!loginModalLocked) list.push('modal-role');
        list.forEach(closeModal);
        const drawer = document.getElementById('support-drawer');
        if (drawer && !drawer.classList.contains('hidden')) drawer.classList.add('hidden');
    }
});

document.addEventListener('DOMContentLoaded', async function () {
    initTheme();
    document.getElementById('header-date').textContent = headerDate();
    document.getElementById('search-input').addEventListener('input', function () {
        ordersPage = 1;
        loadOrders();
    });
    document.getElementById('price-search').addEventListener('input', renderPricelist);
    await initAuth();
    await loadMasters();
    await Promise.all([loadOrders(), loadPricelist(), loadAnalytics(true)]);
    loadSupportConfig();
});
