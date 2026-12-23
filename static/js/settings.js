/* AutoService Manager — Settings, Masters & Users Management, Per-User Auth */
'use strict';

let appSettings = {
    company_name: 'AutoService Manager',
    company_city: 'г. Алматы',
    company_address: 'ул. Толе би, 189',
    company_phone: '+7 (727) 355-44-22',
    company_bin: 'БИН 210540012345',
    work_hours: '09:00–19:00',
    currency_symbol: '₸',
    hourly_rate: 12000,
    default_warranty_days: 30,
    print_footer: 'Гарантия на выполненные работы 30 дней.',
    require_login: false,
    session_timeout_hours: 24,
    default_page_size: 10,
    auto_backup_keep: 10,
    smtp_host: '',
    smtp_port: 587,
    smtp_user: '',
    smtp_password: '',
    smtp_from: 'noreply@autoservice.kz',
    smtp_use_tls: true,
    has_smtp_password: false
};

let settingsUsers = [];
let activeSettingsPane = 'users';
let resetPassUserId = null;

const ROLE_LABELS = {
    admin: 'Администратор',
    reception: 'Приёмщик',
    mechanic: 'Механик'
};

const ROLE_BADGE_CLS = {
    admin: 'badge-amber',
    reception: 'badge-blue',
    mechanic: 'badge-slate'
};

const PERM_LABELS = {
    'orders:read': 'Чтение заказов',
    'orders:write': 'Создание/правка заказов',
    'orders:status': 'Смена статусов',
    'orders:delete': 'Удаление в корзину',
    'orders:restore': 'Восстановление заказов',
    'sppr:evaluate': 'Расчёт СППР',
    'sppr:config': 'Настройка СППР и ИИ',
    'sppr:delete': 'Удаление истории СППР',
    'pricelist:write': 'Правка прайс-листа',
    'masters:write': 'Справочник мастеров',
    'audit:read': 'Журнал аудита',
    'backup:write': 'Резервные копии БД',
    'auth:pin': 'Смена PIN админа',
    'settings:write': 'Настройки СТО',
    'users:write': 'Пользователи и пароли'
};

const CYR_MAP = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'ә': 'a', 'і': 'i', 'ң': 'n', 'ғ': 'g', 'ү': 'u', 'ұ': 'u',
    'қ': 'k', 'ө': 'o', 'һ': 'h'
};

function slugifyLogin(name) {
    const raw = String(name || '').trim().toLowerCase();
    let out = '';
    for (let i = 0; i < raw.length; i++) {
        const ch = raw[i];
        out += Object.prototype.hasOwnProperty.call(CYR_MAP, ch) ? CYR_MAP[ch] : ch;
    }
    return out.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 28);
}

function generateStrongPassword(len) {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789';
    const size = Math.max(6, len || 8);
    let pw = '';
    if (window.crypto && window.crypto.getRandomValues) {
        const arr = new Uint32Array(size);
        window.crypto.getRandomValues(arr);
        for (let i = 0; i < size; i++) pw += chars[arr[i] % chars.length];
    } else {
        for (let i = 0; i < size; i++) pw += chars[Math.floor(Math.random() * chars.length)];
    }
    return pw;
}

function togglePasswordVisibility(inputId, btn) {
    const el = document.getElementById(inputId);
    if (!el) return;
    const isHidden = el.type === 'password';
    el.type = isHidden ? 'text' : 'password';
    if (btn) btn.textContent = isHidden ? 'Скрыть' : 'Показ.';
}

/* ---------------- App Settings Loading & UI Sync ---------------- */

async function loadAppSettings() {
    try {
        const data = await apiFetch('/api/settings');
        appSettings = Object.assign({}, appSettings, data);
        applyAppSettingsUI();
    } catch (_) {}
}

function applyAppSettingsUI() {
    const brandTitle = document.getElementById('sidebar-brand-title');
    if (brandTitle) brandTitle.textContent = appSettings.company_name || 'AutoService Manager';

    const shiftSub = document.getElementById('sidebar-shift-sub');
    if (shiftSub) {
        const city = (appSettings.company_city || '').replace(/^г\.\s*/i, '');
        shiftSub.textContent = (appSettings.work_hours || '09:00–19:00') + (city ? ' · ' + city : '') + ' · SQLite WAL';
    }

    if (typeof ordersPerPage !== 'undefined' && appSettings.default_page_size) {
        ordersPerPage = Number(appSettings.default_page_size) || 10;
    }

    const reqChk = document.getElementById('sec-require-login');
    const timeoutInp = document.getElementById('sec-session-timeout');
    if (reqChk) reqChk.checked = Boolean(appSettings.require_login);
    if (timeoutInp) timeoutInp.value = String(appSettings.session_timeout_hours || 24);
}

/* ---------------- Settings Navigation ---------------- */

function switchSettingsPane(paneId) {
    activeSettingsPane = paneId || 'users';
    document.querySelectorAll('.settings-pane').forEach(function (el) {
        el.classList.add('hidden');
    });
    const target = document.getElementById('settings-pane-' + activeSettingsPane);
    if (target) target.classList.remove('hidden');

    document.querySelectorAll('.settings-nav-btn').forEach(function (btn) {
        btn.classList.toggle('active', btn.dataset.settingsPane === activeSettingsPane);
    });

    if (activeSettingsPane === 'users') loadSettingsUsers();
    if (activeSettingsPane === 'general') populateGeneralSettingsForm();
    if (activeSettingsPane === 'profile') renderProfilePane();
    if (activeSettingsPane === 'sppr') loadSettingsSpprAndAi();
    if (activeSettingsPane === 'system') loadSettingsSystemPane();
}

async function loadSettingsTab() {
    await loadAppSettings();
    const isAdminUsers = hasPerm('users:write');
    if (!isAdminUsers && activeSettingsPane === 'users') {
        activeSettingsPane = 'profile';
    }
    switchSettingsPane(activeSettingsPane);
}

/* ---------------- Pane 1: Users & Masters ---------------- */

async function loadSettingsUsers() {
    const adminWrap = document.getElementById('settings-users-admin');
    const lockedWrap = document.getElementById('settings-users-locked');
    const canManage = hasPerm('users:write');
    if (adminWrap) adminWrap.classList.toggle('hidden', !canManage);
    if (lockedWrap) lockedWrap.classList.toggle('hidden', canManage);
    if (!canManage) return;

    const reqChk = document.getElementById('sec-require-login');
    const timeoutInp = document.getElementById('sec-session-timeout');
    if (reqChk) reqChk.checked = Boolean(appSettings.require_login);
    if (timeoutInp) timeoutInp.value = String(appSettings.session_timeout_hours || 24);

    try {
        settingsUsers = await apiFetch('/api/users?include_inactive=true');
        renderSettingsUsersTable();
    } catch (err) {
        showToast('Не удалось загрузить пользователей: ' + err.message, 'error');
    }
}

function renderSettingsUsersTable() {
    const tbody = document.getElementById('settings-users-tbody');
    if (!tbody) return;
    if (!settingsUsers.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted" style="padding:20px;">Пользователи не найдены</td></tr>';
        return;
    }
    tbody.innerHTML = settingsUsers.map(function (u) {
        const rLabel = ROLE_LABELS[u.role] || u.role;
        const rBadge = ROLE_BADGE_CLS[u.role] || 'badge-slate';
        const pwBadge = u.has_password
            ? '<span class="badge badge-emerald">Задан</span>'
            : '<span class="badge badge-amber">Не задан</span>';
        const stBadge = u.active
            ? '<span class="badge badge-emerald">Активен</span>'
            : '<span class="badge badge-red">Отключён</span>';
        const masterTag = u.master_id
            ? '<div class="cell-sub">' + escHtml(u.specialty || 'Мастер цеха') + (u.email ? ' · ' + escHtml(u.email) : '') + (u.phone ? ' · ' + escHtml(u.phone) : '') + '</div>'
            : '<div class="cell-sub">' + (u.email ? escHtml(u.email) : 'Только учётная запись') + '</div>';
        const toggleBtn = u.active
            ? '<button type="button" class="btn btn-sm btn-danger" onclick="toggleUserActive(' + u.id + ', false)">Откл.</button>'
            : '<button type="button" class="btn btn-sm btn-amber-soft" onclick="toggleUserActive(' + u.id + ', true)">Вкл.</button>';

        return '<tr' + (u.active ? '' : ' class="role-locked"') + '>' +
            '<td><div style="display:flex;align-items:center;gap:8px;">' +
            '<div class="avatar" style="width:28px;height:28px;font-size:10px;flex-shrink:0;">' + escHtml(u.avatar) + '</div>' +
            '<div><div class="cell-main">' + escHtml(u.display_name) + '</div>' + masterTag + '</div></div></td>' +
            '<td class="mono fw-600">@' + escHtml(u.username) + '</td>' +
            '<td><span class="badge ' + rBadge + '">' + escHtml(rLabel) + '</span></td>' +
            '<td>' + pwBadge + '</td>' +
            '<td>' + stBadge + '</td>' +
            '<td class="text-right" style="white-space:nowrap;">' +
            '<button type="button" class="btn btn-sm btn-amber-soft" onclick="openResetPasswordModal(' + u.id + ')">Пароль</button> ' +
            '<button type="button" class="btn btn-sm" onclick="openEditUserModal(' + u.id + ')">Изм.</button> ' +
            toggleBtn + '</td></tr>';
    }).join('');
}

function openCreateUserModal() {
    if (!requirePerm('users:write', 'Создавать мастеров и пароли может только Администратор')) return;
    document.getElementById('uf-edit-id').value = '';
    document.getElementById('uf-modal-title').textContent = 'Новый мастер / сотрудник';
    document.getElementById('uf-modal-sub').textContent = 'Создание карточки мастера и учётной записи с личным паролем';
    document.getElementById('uf-name').value = '';
    document.getElementById('uf-username').value = '';
    document.getElementById('uf-username').disabled = false;
    document.getElementById('uf-username').dataset.touched = '';
    document.getElementById('uf-role').value = 'mechanic';
    document.getElementById('uf-specialty').value = 'Механик';
    document.getElementById('uf-email').value = '';
    document.getElementById('uf-phone').value = '';
    document.getElementById('uf-is-master').checked = true;
    document.getElementById('uf-password-wrap').classList.remove('hidden');
    document.getElementById('uf-password').value = '';
    document.getElementById('uf-password').type = 'text';
    openModal('modal-user-form');
    setTimeout(function () { document.getElementById('uf-name').focus(); }, 40);
}

function onUserNameAutoSlug() {
    const editId = document.getElementById('uf-edit-id').value;
    if (editId) return;
    const un = document.getElementById('uf-username');
    if (un.dataset.touched === '1') return;
    un.value = slugifyLogin(document.getElementById('uf-name').value);
}

function generateUserFormPassword() {
    const inp = document.getElementById('uf-password');
    inp.value = generateStrongPassword(8);
    inp.type = 'text';
}

function openEditUserModal(uid) {
    if (!requirePerm('users:write', 'Редактировать сотрудников может только Администратор')) return;
    const u = settingsUsers.find(function (x) { return x.id === uid; });
    if (!u) return;
    document.getElementById('uf-edit-id').value = String(u.id);
    document.getElementById('uf-modal-title').textContent = 'Редактировать: ' + u.display_name;
    document.getElementById('uf-modal-sub').textContent = 'Логин @' + u.username + ' · для смены пароля нажмите «Пароль» в таблице';
    document.getElementById('uf-name').value = u.display_name;
    document.getElementById('uf-username').value = u.username;
    document.getElementById('uf-username').disabled = true;
    document.getElementById('uf-role').value = u.role;
    document.getElementById('uf-specialty').value = u.specialty || '';
    document.getElementById('uf-email').value = u.email || '';
    document.getElementById('uf-phone').value = u.phone || '';
    document.getElementById('uf-is-master').checked = Boolean(u.master_id);
    document.getElementById('uf-password-wrap').classList.add('hidden');
    document.getElementById('uf-password').value = '';
    openModal('modal-user-form');
}

async function submitUserForm() {
    if (!requirePerm('users:write', 'Недостаточно прав')) return;
    const editId = document.getElementById('uf-edit-id').value;
    const displayName = document.getElementById('uf-name').value.trim();
    const role = document.getElementById('uf-role').value;
    const specialty = document.getElementById('uf-specialty').value.trim() || 'Механик';
    const email = document.getElementById('uf-email').value.trim();
    const phone = document.getElementById('uf-phone').value.trim();
    const isMaster = document.getElementById('uf-is-master').checked;

    if (displayName.length < 2) {
        showToast('Укажите ФИО сотрудника (минимум 2 символа)', 'error');
        return;
    }

    try {
        if (editId) {
            await apiFetch('/api/users/' + editId, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    display_name: displayName,
                    role: role,
                    email: email,
                    specialty: specialty,
                    phone: phone,
                    is_master: isMaster
                })
            });
            showToast('Данные сотрудника обновлены', 'success');
        } else {
            const username = document.getElementById('uf-username').value.trim().toLowerCase();
            const password = document.getElementById('uf-password').value;
            if (password && password.length < 4) {
                showToast('Пароль должен содержать минимум 4 символа', 'error');
                return;
            }
            const created = await apiFetch('/api/users', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    display_name: displayName,
                    username: username,
                    email: email,
                    role: role,
                    password: password,
                    specialty: specialty,
                    phone: phone,
                    is_master: isMaster
                })
            });
            showToast('Создан сотрудник ' + created.display_name + ' (@' + created.username + ')', 'success');
        }
        closeModal('modal-user-form');
        await Promise.all([loadSettingsUsers(), loadMasters()]);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function openResetPasswordModal(uid) {
    if (!requirePerm('users:write', 'Задавать пароли может только Администратор')) return;
    const u = settingsUsers.find(function (x) { return x.id === uid; });
    if (!u) return;
    resetPassUserId = uid;
    document.getElementById('rp-user-label').textContent = u.display_name + ' (@' + u.username + ')';
    const inp = document.getElementById('rp-new-password');
    inp.value = '';
    inp.type = 'text';
    openModal('modal-reset-pass');
    setTimeout(function () { inp.focus(); }, 40);
}

function generateResetPassword() {
    const inp = document.getElementById('rp-new-password');
    inp.value = generateStrongPassword(8);
    inp.type = 'text';
}

function copyResetPassword() {
    const val = document.getElementById('rp-new-password').value;
    if (!val) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).then(function () {
            showToast('Пароль скопирован в буфер обмена', 'info');
        }).catch(function () {});
    }
}

async function submitResetPassword() {
    if (!requirePerm('users:write', 'Недостаточно прав') || !resetPassUserId) return;
    const newPassword = document.getElementById('rp-new-password').value.trim();
    if (newPassword.length < 4) {
        showToast('Пароль должен содержать минимум 4 символа', 'error');
        return;
    }
    try {
        await apiFetch('/api/users/' + resetPassUserId + '/password', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ new_password: newPassword })
        });
        if (currentUser && currentUser.user_id === resetPassUserId) {
            currentUser.has_password = true;
        }
        closeModal('modal-reset-pass');
        showToast('Новый пароль сохранён. Старые сессии сотрудника сброшены.', 'success');
        await loadSettingsUsers();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function toggleUserActive(uid, nextActive) {
    if (!requirePerm('users:write', 'Недостаточно прав')) return;
    const u = settingsUsers.find(function (x) { return x.id === uid; });
    if (!u) return;
    if (!nextActive) {
        const ok = await askConfirm(
            'Отключить сотрудника',
            'Отключить учётную запись ' + u.display_name + ' (@' + u.username + ')? Вход в систему и выбор в новых заказах будут приостановлены.',
            'Отключить'
        );
        if (!ok) return;
    }
    try {
        await apiFetch('/api/users/' + uid, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ active: nextActive })
        });
        showToast(nextActive ? 'Сотрудник активирован' : 'Сотрудник отключён', 'info');
        await Promise.all([loadSettingsUsers(), loadMasters()]);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function saveSecurityPolicy() {
    if (!requirePerm('settings:write', 'Изменять политику безопасности может только Администратор')) return;
    const requireLogin = Boolean(document.getElementById('sec-require-login').checked);
    const timeoutHours = Math.max(1, Math.min(720, parseInt(document.getElementById('sec-session-timeout').value, 10) || 24));
    try {
        appSettings = await apiFetch('/api/settings', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                require_login: requireLogin,
                session_timeout_hours: timeoutHours
            })
        });
        applyAppSettingsUI();
        showToast('Политика входа и сессий сохранена', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function revokeAllOtherSessions() {
    if (!requirePerm('users:write', 'Недостаточно прав')) return;
    const ok = await askConfirm('Сбросить все сессии', 'Завершить все открытые сессии других пользователей? Ваша текущая сессия останется активной.', 'Завершить');
    if (!ok) return;
    try {
        const res = await apiFetch('/api/auth/revoke-all', { method: 'POST' });
        showToast('Завершено сессий: ' + (res.revoked || 0), 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

/* ---------------- Pane 2: General / Organization / Print ---------------- */

function populateGeneralSettingsForm() {
    const canEdit = hasPerm('settings:write');
    const setVal = function (id, val) {
        const el = document.getElementById(id);
        if (el) {
            el.value = val ?? '';
            el.disabled = !canEdit;
        }
    };
    setVal('gs-company-name', appSettings.company_name);
    setVal('gs-company-city', appSettings.company_city);
    setVal('gs-company-address', appSettings.company_address);
    setVal('gs-company-phone', appSettings.company_phone);
    setVal('gs-company-bin', appSettings.company_bin);
    setVal('gs-work-hours', appSettings.work_hours);
    setVal('gs-currency', appSettings.currency_symbol);
    setVal('gs-hourly-rate', appSettings.hourly_rate);
    setVal('gs-warranty-days', appSettings.default_warranty_days);
    setVal('gs-page-size', String(appSettings.default_page_size || 10));
    setVal('gs-backup-keep', appSettings.auto_backup_keep || 10);
    setVal('gs-print-footer', appSettings.print_footer);

    const saveBtn = document.getElementById('gs-save-btn');
    const roNote = document.getElementById('gs-readonly-note');
    if (saveBtn) saveBtn.classList.toggle('hidden', !canEdit);
    if (roNote) roNote.classList.toggle('hidden', canEdit);
}

async function saveGeneralSettings() {
    if (!requirePerm('settings:write', 'Редактировать настройки СТО может только Администратор')) return;
    const payload = {
        company_name: document.getElementById('gs-company-name').value.trim(),
        company_city: document.getElementById('gs-company-city').value.trim(),
        company_address: document.getElementById('gs-company-address').value.trim(),
        company_phone: document.getElementById('gs-company-phone').value.trim(),
        company_bin: document.getElementById('gs-company-bin').value.trim(),
        work_hours: document.getElementById('gs-work-hours').value.trim(),
        currency_symbol: document.getElementById('gs-currency').value.trim() || '₸',
        hourly_rate: Math.max(0, parseInt(document.getElementById('gs-hourly-rate').value, 10) || 0),
        default_warranty_days: Math.max(0, parseInt(document.getElementById('gs-warranty-days').value, 10) || 0),
        default_page_size: parseInt(document.getElementById('gs-page-size').value, 10) || 10,
        auto_backup_keep: Math.max(1, Math.min(50, parseInt(document.getElementById('gs-backup-keep').value, 10) || 10)),
        print_footer: document.getElementById('gs-print-footer').value.trim()
    };
    try {
        appSettings = await apiFetch('/api/settings', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        applyAppSettingsUI();
        showToast('Настройки СТО сохранены', 'success');
        if (typeof loadOrders === 'function') loadOrders();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

/* ---------------- Pane 3: My Profile ---------------- */

function renderProfilePane() {
    const rLabel = ROLE_LABELS[currentUser.role] || currentUser.role || '—';
    const av = document.getElementById('prof-avatar');
    const nm = document.getElementById('prof-name');
    const meta = document.getElementById('prof-meta');
    const permsBox = document.getElementById('prof-perms');
    const oldWrap = document.getElementById('prof-old-pw-wrap');

    if (av) av.textContent = currentUser.avatar || 'US';
    if (nm) nm.textContent = currentUser.display_name || 'Пользователь';
    if (meta) meta.textContent = '@' + (currentUser.username || currentUser.role || '') + (currentUser.email ? ' · ' + currentUser.email : '') + ' · ' + rLabel + ' · Пароль: ' + (currentUser.has_password ? 'установлен' : 'не задан');
    const en = document.getElementById('prof-edit-name');
    const ee = document.getElementById('prof-edit-email');
    const ep = document.getElementById('prof-edit-phone');
    const es = document.getElementById('prof-edit-spec');
    if (en) en.value = currentUser.display_name || '';
    if (ee) ee.value = currentUser.email || '';
    if (ep) ep.value = currentUser.phone || '';
    if (es) es.value = currentUser.specialty || '';
    if (permsBox) {
        const perms = Array.isArray(currentUser.perms) ? currentUser.perms : [];
        permsBox.innerHTML = perms.map(function (p) {
            return '<span class="perm-chip">' + escHtml(PERM_LABELS[p] || p) + '</span>';
        }).join('');
    }
    if (oldWrap) oldWrap.classList.toggle('hidden', !currentUser.has_password);
    const oldInp = document.getElementById('prof-old-pw');
    const newInp = document.getElementById('prof-new-pw');
    if (oldInp) oldInp.value = '';
    if (newInp) newInp.value = '';
}

async function submitProfileUpdate() {
    const body = {
        display_name: (document.getElementById('prof-edit-name').value || '').trim(),
        email: (document.getElementById('prof-edit-email').value || '').trim(),
        phone: (document.getElementById('prof-edit-phone').value || '').trim(),
        specialty: (document.getElementById('prof-edit-spec').value || '').trim()
    };
    try {
        const updated = await apiFetch('/api/auth/profile', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        currentUser.display_name = updated.display_name;
        currentUser.avatar = updated.avatar;
        currentUser.email = updated.email || '';
        currentUser.phone = updated.phone || '';
        currentUser.specialty = updated.specialty || '';
        applyRoleUI();
        renderProfilePane();
        showToast('Профиль успешно обновлён', 'success');
        await loadMasters();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function submitOwnPasswordChange() {
    const oldPw = document.getElementById('prof-old-pw').value;
    const newPw = document.getElementById('prof-new-pw').value.trim();
    if (newPw.length < 4) {
        showToast('Новый пароль должен содержать минимум 4 символа', 'error');
        return;
    }
    try {
        await apiFetch('/api/auth/password', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ old_password: oldPw, new_password: newPw })
        });
        currentUser.has_password = true;
        renderProfilePane();
        showToast('Ваш пароль успешно обновлён', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

/* ---------------- Pane 4: SППР & AI Config ---------------- */

async function loadSettingsSpprAndAi() {
    const canCfg = hasPerm('sppr:config');
    try {
        const [rc, ai] = await Promise.all([
            apiFetch('/api/expert/rules-config'),
            apiFetch('/api/support/config')
        ]);
        const setInput = function (id, val) {
            const el = document.getElementById(id);
            if (el) { el.value = val ?? ''; el.disabled = !canCfg; }
        };
        setInput('set-r1-mileage', rc.rule1_mileage);
        setInput('set-r3-cost', rc.rule3_work_cost);
        setInput('set-r4-diff', rc.rule4_score_diff);
        setInput('set-r6-score', rc.rule6_high_score);
        setInput('set-r8-cons', rc.rule8_min_consensus);

        setInput('set-ai-model', ai.model || 'gemini-3.5-flash-lite');
        setInput('set-ai-temp', ai.temperature !== undefined ? ai.temperature : 0.4);
        setInput('set-ai-note', ai.system_note || '');

        const statusBadge = document.getElementById('set-ai-key-badge');
        if (statusBadge) {
            if (ai.has_api_key) {
                statusBadge.className = 'badge badge-emerald';
                statusBadge.textContent = 'Ключ активен (' + (ai.api_key_source || '.env') + ')';
            } else {
                statusBadge.className = 'badge badge-red';
                statusBadge.textContent = 'Ключ не найден в .env';
            }
        }
    } catch (err) {
        showToast('Ошибка загрузки параметров СППР и ИИ: ' + err.message, 'error');
    }
    const rBtn = document.getElementById('set-save-rules-btn');
    const aBtn = document.getElementById('set-save-ai-btn');
    const tBtn = document.getElementById('set-test-ai-btn');
    if (rBtn) rBtn.classList.toggle('hidden', !canCfg);
    if (aBtn) aBtn.classList.toggle('hidden', !canCfg);
    if (tBtn) tBtn.classList.toggle('hidden', !canCfg);
}

async function saveSettingsRulesConfig() {
    if (!requirePerm('sppr:config', 'Недостаточно прав')) return;
    try {
        const updated = await apiFetch('/api/expert/rules-config', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                rule1_mileage: parseInt(document.getElementById('set-r1-mileage').value, 10) || 0,
                rule3_work_cost: parseInt(document.getElementById('set-r3-cost').value, 10) || 0,
                rule4_score_diff: parseFloat(document.getElementById('set-r4-diff').value) || 0,
                rule6_high_score: parseFloat(document.getElementById('set-r6-score').value) || 1,
                rule8_min_consensus: parseFloat(document.getElementById('set-r8-cons').value) || 0
            })
        });
        if (typeof rulesConfig !== 'undefined') rulesConfig = updated;
        showToast('Пороги правил СППР сохранены', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function saveSettingsAiConfig() {
    if (!requirePerm('sppr:config', 'Недостаточно прав')) return;
    try {
        const updated = await apiFetch('/api/support/config', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                model: document.getElementById('set-ai-model').value,
                temperature: parseFloat(document.getElementById('set-ai-temp').value) || 0.4,
                system_note: document.getElementById('set-ai-note').value.trim()
            })
        });
        if (typeof aiConfig !== 'undefined') {
            aiConfig = updated;
            if (typeof updateSupportStatusUI === 'function') updateSupportStatusUI();
        }
        showToast('Настройки ИИ-поддержки сохранены', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function testSettingsAiConnection() {
    if (!requirePerm('sppr:config', 'Недостаточно прав')) return;
    const box = document.getElementById('set-ai-test-result');
    if (box) {
        box.className = 'ai-test-box';
        box.textContent = 'Проверка соединения с Google Gemini...';
        box.classList.remove('hidden');
    }
    try {
        const res = await apiFetch('/api/support/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ model: document.getElementById('set-ai-model').value })
        });
        if (box) {
            box.className = 'ai-test-box ' + (res.ok ? 'ai-test-ok' : 'ai-test-err');
            box.textContent = res.ok
                ? ('Успешно · ' + (res.model || '') + ' · ' + (res.latency_ms || '') + ' мс')
                : ('Ошибка: ' + (res.error || res.message || 'не удалось подключиться'));
        }
    } catch (err) {
        if (box) {
            box.className = 'ai-test-box ai-test-err';
            box.textContent = 'Ошибка: ' + err.message;
        }
    }
}

/* ---------------- Pane 5: Database, Backups & Audit ---------------- */

async function loadSettingsSystemPane() {
    const canAudit = hasPerm('audit:read');
    const adminWrap = document.getElementById('settings-system-admin');
    const lockedWrap = document.getElementById('settings-system-locked');
    if (adminWrap) adminWrap.classList.toggle('hidden', !canAudit);
    if (lockedWrap) lockedWrap.classList.toggle('hidden', canAudit);
    if (!canAudit) return;

    populateSmtpSettingsForm();
    await Promise.all([refreshSettingsBackups(), refreshSettingsAudit(), refreshSettingsOutbox()]);
}

function populateSmtpSettingsForm() {
    const h = document.getElementById('smtp-host');
    const p = document.getElementById('smtp-port');
    const u = document.getElementById('smtp-user');
    const pw = document.getElementById('smtp-password');
    const fr = document.getElementById('smtp-from');
    const tls = document.getElementById('smtp-tls');
    const st = document.getElementById('smtp-pw-status');
    if (h) h.value = appSettings.smtp_host || '';
    if (p) p.value = appSettings.smtp_port || 587;
    if (u) u.value = appSettings.smtp_user || '';
    if (pw) pw.value = '';
    if (fr) fr.value = appSettings.smtp_from || 'noreply@autoservice.kz';
    if (tls) tls.checked = appSettings.smtp_use_tls !== false;
    if (st) st.textContent = appSettings.has_smtp_password ? '(задан)' : '(не задан)';
}

async function saveSmtpSettings() {
    if (!requirePerm('settings:write', 'Недостаточно прав')) return;
    const payload = {
        smtp_host: (document.getElementById('smtp-host').value || '').trim(),
        smtp_port: parseInt(document.getElementById('smtp-port').value, 10) || 587,
        smtp_user: (document.getElementById('smtp-user').value || '').trim(),
        smtp_from: (document.getElementById('smtp-from').value || '').trim() || 'noreply@autoservice.kz',
        smtp_use_tls: Boolean(document.getElementById('smtp-tls').checked)
    };
    const pw = document.getElementById('smtp-password').value || '';
    if (pw) payload.smtp_password = pw;
    try {
        appSettings = await apiFetch('/api/settings', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        populateSmtpSettingsForm();
        showToast('Настройки SMTP сохранены', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function refreshSettingsOutbox() {
    const tbody = document.getElementById('sys-outbox-tbody');
    if (!tbody) return;
    try {
        const rows = await apiFetch('/api/email/outbox?limit=30');
        tbody.innerHTML = rows.length ? rows.map(function (r) {
            const cls = r.status === 'error' ? 'badge-red' : (r.delivery_mode === 'smtp' ? 'badge-emerald' : 'badge-amber');
            return '<tr><td class="mono text-muted" style="font-size:11px;">' + escHtml((r.created_at || '').replace('T', ' ')) + '</td>' +
                '<td class="mono">' + escHtml(r.recipient) + '</td>' +
                '<td>' + escHtml(r.subject) + '</td>' +
                '<td><span class="badge ' + cls + '">' + escHtml(r.delivery_mode === 'smtp' ? 'SMTP' : 'Локально') + '</span></td></tr>';
        }).join('') : '<tr><td colspan="4" class="text-center text-muted" style="padding:14px;">Отправленных писем пока нет</td></tr>';
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function openEmailModal(reportType, entityId) {
    const typeEl = document.getElementById('em-report-type');
    const entEl = document.getElementById('em-entity-id');
    const recEl = document.getElementById('em-recipient');
    const noteEl = document.getElementById('em-note');
    const box = document.getElementById('em-status-box');
    if (typeEl) typeEl.value = reportType || 'order';
    if (entEl) entEl.value = (entityId !== null && entityId !== undefined) ? String(entityId) : '';
    if (recEl) recEl.value = (currentUser && currentUser.email) ? currentUser.email : '';
    if (noteEl) noteEl.value = '';
    if (box) { box.className = 'ai-test-box hidden mb-3'; box.textContent = ''; }
    openModal('modal-send-email');
}

async function submitSendEmailReport() {
    const reportType = document.getElementById('em-report-type').value;
    const rawEid = document.getElementById('em-entity-id').value;
    const recipient = (document.getElementById('em-recipient').value || '').trim();
    const note = (document.getElementById('em-note').value || '').trim();
    const box = document.getElementById('em-status-box');
    if (!recipient) { showToast('Укажите Email получателя', 'error'); return; }
    try {
        const res = await apiFetch('/api/email/send-report', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                recipient: recipient,
                report_type: reportType,
                entity_id: rawEid ? parseInt(rawEid, 10) : null,
                note: note
            })
        });
        const msg = res.delivery_mode === 'smtp'
            ? ('Отчёт успешно отправлен через SMTP на ' + res.recipient)
            : ('Отчёт сохранён локально (logs/outbox/) для ' + res.recipient);
        if (box) {
            box.className = 'ai-test-box ai-test-ok mb-3';
            box.textContent = msg;
        }
        showToast(msg, 'success');
        refreshSettingsOutbox();
    } catch (err) {
        if (box) {
            box.className = 'ai-test-box ai-test-err mb-3';
            box.textContent = err.message;
        }
        showToast(err.message, 'error');
    }
}

async function refreshSettingsBackups() {
    try {
        const data = await apiFetch('/api/backups');
        const list = data.backups || [];
        const odBadge = document.getElementById('sys-onedrive-badge');
        if (odBadge) {
            odBadge.className = data.in_onedrive ? 'badge badge-amber' : 'badge badge-emerald';
            odBadge.textContent = data.in_onedrive ? 'БД внутри OneDrive (осторожно)' : 'Локальный каталог (ОК)';
        }
        const box = document.getElementById('sys-backups-list');
        if (box) {
            box.innerHTML = list.length ? list.map(function (b) {
                return '<div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border);font-size:11px;">' +
                    '<span class="mono">' + escHtml(b.filename) + '</span>' +
                    '<span class="text-muted">' + Math.round(b.size_bytes / 1024) + ' КБ · ' + escHtml(b.created_at.replace('T', ' ')) + '</span></div>';
            }).join('') : '<div class="text-muted" style="font-size:12px;">Резервных копий пока нет</div>';
        }
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function createSettingsBackupNow() {
    try {
        const info = await apiFetch('/api/backups', { method: 'POST' });
        showToast('Резервная копия создана: ' + info.filename, 'success');
        await Promise.all([refreshSettingsBackups(), loadAnalytics(true)]);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function refreshSettingsAudit() {
    try {
        const q = (document.getElementById('sys-audit-search') ? document.getElementById('sys-audit-search').value : '').trim();
        const act = (document.getElementById('sys-audit-action') ? document.getElementById('sys-audit-action').value : '').trim();
        const params = new URLSearchParams({ limit: '100' });
        if (q) params.set('q', q);
        if (act) params.set('action', act);
        const rows = await apiFetch('/api/audit?' + params.toString());
        const tbody = document.getElementById('sys-audit-tbody');
        if (!tbody) return;
        tbody.innerHTML = rows.length ? rows.map(function (r) {
            return '<tr><td class="mono text-muted" style="font-size:11px;">' + escHtml(r.created_at.replace('T', ' ')) + '</td>' +
                '<td><b>' + escHtml(r.actor_name) + '</b> <span class="text-soft">(' + escHtml(r.actor_role) + ')</span></td>' +
                '<td><span class="badge badge-slate mono">' + escHtml(r.action) + '</span></td>' +
                '<td class="mono">' + escHtml(r.entity_type + ' #' + r.entity_id) + '</td></tr>';
        }).join('') : '<tr><td colspan="4" class="text-center text-muted" style="padding:16px;">Журнал событий пуст</td></tr>';
    } catch (err) {
        showToast(err.message, 'error');
    }
}
