/* AutoService Manager — SППР, AHP (Saaty), Rules Config, Paginated History, Gemini AI Support, Print */
'use strict';

let expertMeta = { criteria: [], alternatives: [], experts: [], presets: {}, default_scores: {} };
let expertMetaLoaded = false;
let activeExpAlt = 'A';
let activePreset = 'standard';
let currentWeights = { cost: 30, reliability: 35, speed: 20, compatibility: 15 };
let lastEvalResult = null;
let rulesConfig = { rule1_mileage: 150000, rule3_work_cost: 35000, rule4_score_diff: 1.2, rule6_high_score: 8.0, rule8_min_consensus: 70.0 };
let lastAhpResult = null;
let ahpPairwise = {
    cost_reliability: 1, cost_speed: 2, cost_compatibility: 2,
    reliability_speed: 2, reliability_compatibility: 2, speed_compatibility: 1
};
let historyOffset = 0;
let historyTotal = 0;
const HISTORY_PAGE_SIZE = 20;

const CRIT_COLORS = { cost: '#0ea5e9', reliability: '#d97706', speed: '#10b981', compatibility: '#6366f1' };
const CRIT_ORDER = ['cost', 'reliability', 'speed', 'compatibility'];
const CRIT_SHORT = { cost: 'Стоимость', reliability: 'Надёжность', speed: 'Скорость', compatibility: 'Безопасность' };
const SAATY_OPTIONS = [
    { val: 1 / 9, label: '1/9' }, { val: 1 / 7, label: '1/7' }, { val: 1 / 5, label: '1/5' },
    { val: 1 / 3, label: '1/3' }, { val: 1 / 2, label: '1/2' }, { val: 1, label: '1' },
    { val: 2, label: '2' }, { val: 3, label: '3' }, { val: 5, label: '5' },
    { val: 7, label: '7' }, { val: 9, label: '9' }
];

let supportLoaded = false;
let aiConfig = { has_api_key: true, model: 'gemini-3.5-flash-lite', models: [] };

function populateExpertOrderSelect() {
    const sel = document.getElementById('exp-order-select');
    if (!sel) return;
    const prev = sel.value;
    const list = (typeof allOrdersCache !== 'undefined' && allOrdersCache.length) ? allOrdersCache : (typeof orders !== 'undefined' ? orders : []);
    sel.innerHTML = '<option value="">— Ввести вручную —</option>' + list.map(function (o) {
        return '<option value="' + escHtml(o.id) + '">#' + escHtml(o.id) + ' · ' + escHtml(o.car) + ' (' + fmt(o.mileage) + ' км)</option>';
    }).join('');
    if (prev && list.some(function (o) { return String(o.id) === prev; })) sel.value = prev;
}

function applyOrderToExpertContext() {
    const oid = document.getElementById('exp-order-select').value;
    if (!oid) return;
    const list = allOrdersCache.length ? allOrdersCache : orders;
    const o = list.find(function (x) { return String(x.id) === oid; });
    if (!o) return;
    document.getElementById('exp-mileage').value = o.mileage;
    document.getElementById('exp-workcost').value = o.work_cost;
    document.getElementById('exp-budget').value = budgetLetterFromOrder(o.budget_level);
    showToast('Параметры заказа #' + o.id + ' загружены в СППР', 'info');
}

async function loadExpertMeta() {
    if (!expertMetaLoaded) {
        try {
            expertMeta = await apiFetch('/api/expert/meta');
            expertMetaLoaded = true;
            expertMeta.criteria.forEach(function (c) { currentWeights[c.id] = Math.round(c.weight * 100); });
            if (expertMeta.rules_config) rulesConfig = expertMeta.rules_config;
        } catch (err) {
            showToast('Не удалось загрузить метаданные СППР: ' + err.message, 'error');
            return;
        }
    }
    document.getElementById('exp-experts-count').textContent = expertMeta.experts.length + ' эксперта';
    document.getElementById('exp-experts-inline').textContent = 'Комиссия: ' + expertMeta.experts.join(' · ');
    if (!document.getElementById('exp-presets').innerHTML.trim()) renderWeightControls();
    if (!document.getElementById('exp-alt-tabs').innerHTML.trim()) renderExpertScoreMatrix();
}

function renderWeightControls() {
    const presetsEl = document.getElementById('exp-presets');
    const presets = expertMeta.presets || {};
    presetsEl.innerHTML = Object.keys(presets).map(function (pid) {
        const p = presets[pid];
        return '<button type="button" data-preset="' + escHtml(pid) + '" title="' + escHtml(p.desc) + '" ' +
            'class="pill-btn' + (activePreset === pid ? ' active' : '') + '" onclick="applyWeightPreset(\'' + escHtml(pid) + '\')">' + escHtml(p.name) + '</button>';
    }).join('');
    document.getElementById('exp-weights-controls').innerHTML = expertMeta.criteria.map(function (c) {
        const val = currentWeights[c.id] !== undefined ? currentWeights[c.id] : Math.round(c.weight * 100);
        return '<div class="weight-row">' +
            '<div style="font-size:12px;"><span class="legend-dot" style="background:' + (CRIT_COLORS[c.id] || '#64748b') + ';margin-right:5px;"></span>' + escHtml(c.name) + '</div>' +
            '<input type="range" min="0" max="100" step="1" class="weight-slider" id="w-slider-' + escHtml(c.id) + '" value="' + val + '" oninput="onWeightChange(\'' + escHtml(c.id) + '\', this.value)">' +
            '<input type="number" min="0" max="100" step="1" class="input weight-num" id="w-num-' + escHtml(c.id) + '" value="' + val + '" oninput="onWeightChange(\'' + escHtml(c.id) + '\', this.value)"></div>';
    }).join('');
    updateWeightsSumBadge();
}

function onWeightChange(cid, rawVal) {
    if (!requirePerm('sppr:config', 'Изменять веса критериев может только Администратор')) {
        const prev = currentWeights[cid];
        document.getElementById('w-slider-' + cid).value = prev;
        document.getElementById('w-num-' + cid).value = prev;
        return;
    }
    const v = Math.max(0, Math.min(100, parseInt(rawVal, 10) || 0));
    currentWeights[cid] = v;
    activePreset = '';
    document.getElementById('w-slider-' + cid).value = v;
    document.getElementById('w-num-' + cid).value = v;
    document.querySelectorAll('[data-preset]').forEach(function (b) { b.classList.remove('active'); });
    updateWeightsSumBadge();
}

function applyWeightPreset(presetId) {
    if (!requirePerm('sppr:config', 'Применять пресеты весов может только Администратор')) return;
    const preset = (expertMeta.presets || {})[presetId];
    if (!preset) return;
    activePreset = presetId;
    Object.keys(preset.weights).forEach(function (cid) {
        const pct = Math.round(preset.weights[cid] * 100);
        currentWeights[cid] = pct;
        document.getElementById('w-slider-' + cid).value = pct;
        document.getElementById('w-num-' + cid).value = pct;
    });
    document.querySelectorAll('[data-preset]').forEach(function (b) { b.classList.toggle('active', b.dataset.preset === presetId); });
    updateWeightsSumBadge();
}

function updateWeightsSumBadge() {
    const sum = Object.values(currentWeights).reduce(function (a, b) { return a + (Number(b) || 0); }, 0);
    const badge = document.getElementById('exp-weights-sum');
    if (!badge) return;
    badge.textContent = 'Сумма: ' + sum + '%';
    badge.className = 'badge ' + (sum === 100 ? 'badge-emerald' : 'badge-red');
}

function shortExpertHeader(fullName) {
    const parts = String(fullName).split(' ');
    const last = parts[1] || parts[0];
    const roleMatch = String(fullName).match(/\(([^)]+)\)/);
    return roleMatch ? (last + ' (' + roleMatch[1] + ')') : last;
}

function renderExpertScoreMatrix() {
    const tabsEl = document.getElementById('exp-alt-tabs');
    const panelsEl = document.getElementById('exp-scores-panels');
    const defaults = expertMeta.default_scores || {};
    tabsEl.innerHTML = expertMeta.alternatives.map(function (alt) {
        return '<button type="button" data-alt-tab="' + escHtml(alt.id) + '" onclick="switchExpertAltTab(\'' + escHtml(alt.id) + '\')" ' +
            'class="exp-alt-tab' + (alt.id === activeExpAlt ? ' active' : '') + '">' + escHtml(alt.name.split(' (')[0]) + '</button>';
    }).join('');
    panelsEl.innerHTML = expertMeta.alternatives.map(function (alt) {
        const hidden = alt.id === activeExpAlt ? '' : ' hidden';
        const headerCols = expertMeta.experts.map(function (exp) { return '<th class="text-center">' + escHtml(shortExpertHeader(exp)) + '</th>'; }).join('');
        const rowsHtml = expertMeta.criteria.map(function (crit) {
            const inputs = expertMeta.experts.map(function (_, expIdx) {
                const defVal = (defaults[alt.id] && defaults[alt.id][crit.id]) ? defaults[alt.id][crit.id][expIdx] : 5;
                return '<td class="text-center"><input type="number" min="1" max="10" step="1" class="score-input" ' +
                    'id="score-' + escHtml(alt.id) + '-' + escHtml(crit.id) + '-' + expIdx + '" value="' + escHtml(defVal) + '" oninput="checkScoreConflicts()"></td>';
            }).join('');
            return '<tr id="srow-' + escHtml(alt.id) + '-' + escHtml(crit.id) + '"><td><b>' + escHtml(crit.name) + '</b> <span class="text-soft" style="font-size:11px;">' + escHtml(crit.desc) + '</span></td>' +
                inputs + '<td class="text-center mono text-muted" style="width:76px;" id="spread-' + escHtml(alt.id) + '-' + escHtml(crit.id) + '">—</td></tr>';
        }).join('');
        return '<div data-alt-panel="' + escHtml(alt.id) + '" class="' + hidden + '"><div class="text-muted mb-3" style="font-size:11px;">' + escHtml(alt.desc) + '</div>' +
            '<table class="data-table"><thead><tr><th>Критерий</th>' + headerCols + '<th class="text-center">Разброс</th></tr></thead><tbody>' + rowsHtml + '</tbody></table></div>';
    }).join('');
    checkScoreConflicts();
}

function checkScoreConflicts() {
    let totalConflicts = 0;
    (expertMeta.alternatives || []).forEach(function (alt) {
        (expertMeta.criteria || []).forEach(function (crit) {
            const vals = [], els = [];
            for (let k = 0; k < expertMeta.experts.length; k++) {
                const el = document.getElementById('score-' + alt.id + '-' + crit.id + '-' + k);
                if (el) { els.push(el); vals.push(parseInt(el.value, 10) || 0); }
            }
            if (!vals.length) return;
            const spread = Math.max.apply(null, vals) - Math.min.apply(null, vals);
            const isConf = spread >= 4;
            if (isConf) totalConflicts++;
            const row = document.getElementById('srow-' + alt.id + '-' + crit.id);
            const spEl = document.getElementById('spread-' + alt.id + '-' + crit.id);
            if (row) row.classList.toggle('row-conflict', isConf);
            els.forEach(function (el) { el.classList.toggle('score-conflict', isConf); });
            if (spEl) {
                spEl.textContent = isConf ? ('Δ ' + spread + ' ⚠') : ('Δ ' + spread);
                spEl.style.color = isConf ? '#b91c1c' : '#64748b';
            }
        });
    });
    const pill = document.getElementById('exp-conflict-pill');
    if (pill) {
        pill.textContent = totalConflicts > 0 ? ('Спорных строк: ' + totalConflicts) : 'Расхождений нет';
        pill.className = 'badge ' + (totalConflicts > 0 ? 'badge-red' : 'badge-emerald');
    }
}

function switchExpertAltTab(altId) {
    activeExpAlt = altId;
    document.querySelectorAll('[data-alt-tab]').forEach(function (btn) { btn.classList.toggle('active', btn.dataset.altTab === altId); });
    document.querySelectorAll('[data-alt-panel]').forEach(function (panel) { panel.classList.toggle('hidden', panel.dataset.altPanel !== altId); });
}

function resetExpertScores() {
    const defaults = expertMeta.default_scores || {};
    expertMeta.alternatives.forEach(function (alt) {
        expertMeta.criteria.forEach(function (crit) {
            expertMeta.experts.forEach(function (_, expIdx) {
                const el = document.getElementById('score-' + alt.id + '-' + crit.id + '-' + expIdx);
                if (el && defaults[alt.id] && defaults[alt.id][crit.id]) el.value = defaults[alt.id][crit.id][expIdx];
            });
        });
    });
    checkScoreConflicts();
    showToast('Оценки сброшены к типовым значениям', 'info');
}

function collectScoresFromForm() {
    const scores = {};
    for (let i = 0; i < expertMeta.alternatives.length; i++) {
        const alt = expertMeta.alternatives[i];
        scores[alt.id] = {};
        for (let j = 0; j < expertMeta.criteria.length; j++) {
            const crit = expertMeta.criteria[j];
            const vals = [];
            for (let k = 0; k < expertMeta.experts.length; k++) {
                const el = document.getElementById('score-' + alt.id + '-' + crit.id + '-' + k);
                const v = parseInt(el ? el.value : '', 10);
                if (isNaN(v) || v < 1 || v > 10) {
                    switchExpertAltTab(alt.id);
                    if (el) el.focus();
                    throw new Error('Оценка «' + alt.name + ' / ' + crit.name + '» должна быть от 1 до 10.');
                }
                vals.push(v);
            }
            scores[alt.id][crit.id] = vals;
        }
    }
    return scores;
}

function buildStackedBarsHtml(results, criteria) {
    const rows = results.map(function (r) {
        const segs = criteria.map(function (c) {
            const b = r.breakdown[c.id];
            if (!b) return '';
            const pct = Math.max(0, (b.weighted / 10) * 100);
            return '<div class="stacked-seg" title="' + escHtml(b.name + ': ' + b.weighted) + '" style="width:' + pct.toFixed(2) + '%;background:' + (CRIT_COLORS[c.id] || '#64748b') + ';">' + (pct >= 9 ? b.weighted.toFixed(1) : '') + '</div>';
        }).join('');
        return '<div class="stacked-bar-row"><div class="bar-meta" style="margin-bottom:4px;"><span class="fw-600">' + escHtml(r.name.split(' (')[0]) + '</span><span class="mono fw-700">' + escHtml(r.total_score) + ' / 10</span></div><div class="stacked-track">' + segs + '</div></div>';
    }).join('');
    const legend = criteria.map(function (c) {
        return '<span class="legend-item"><span class="legend-dot" style="background:' + (CRIT_COLORS[c.id] || '#64748b') + ';"></span> ' + escHtml(c.name.split(' (')[0]) + ' (' + Math.round(c.weight * 100) + '%)</span>';
    }).join('');
    return rows + '<div class="legend-row">' + legend + '</div>';
}

function buildRadarSvg(results, criteria) {
    const size = 260, cx = 130, cy = 128, maxR = 86, n = criteria.length;
    const angles = criteria.map(function (_, i) { return (-Math.PI / 2) + (i * 2 * Math.PI) / n; });
    let grid = '';
    [2, 4, 6, 8, 10].forEach(function (lvl) {
        grid += '<polygon points="' + angles.map(function (a) { const rr = (lvl / 10) * maxR; return (cx + Math.cos(a) * rr).toFixed(1) + ',' + (cy + Math.sin(a) * rr).toFixed(1); }).join(' ') + '" fill="none" stroke="#e2e8f0" stroke-width="1"/>';
    });
    let axes = '';
    criteria.forEach(function (c, i) {
        const a = angles[i];
        axes += '<line x1="' + cx + '" y1="' + cy + '" x2="' + (cx + Math.cos(a) * maxR).toFixed(1) + '" y2="' + (cy + Math.sin(a) * maxR).toFixed(1) + '" stroke="#cbd5e1" stroke-width="1"/>';
        axes += '<text x="' + (cx + Math.cos(a) * (maxR + 20)).toFixed(1) + '" y="' + (cy + Math.sin(a) * (maxR + 18) + 3).toFixed(1) + '" text-anchor="middle" font-size="11" font-weight="600" fill="#334155">' + escHtml(CRIT_SHORT[c.id] || c.id) + '</text>';
    });
    let polys = '';
    results.slice().sort(function (a, b) { return a.id.localeCompare(b.id); }).forEach(function (r) {
        const color = ALT_COLORS[r.id] || '#64748b';
        const pts = criteria.map(function (c, i) { const rr = ((r.breakdown[c.id] ? r.breakdown[c.id].avg : 0) / 10) * maxR; return (cx + Math.cos(angles[i]) * rr).toFixed(1) + ',' + (cy + Math.sin(angles[i]) * rr).toFixed(1); }).join(' ');
        polys += '<polygon points="' + pts + '" fill="' + color + '" fill-opacity="0.16" stroke="' + color + '" stroke-width="2"/>';
    });
    return '<div style="display:flex;flex-direction:column;align-items:center;"><svg width="' + size + '" height="' + size + '" viewBox="0 0 ' + size + ' ' + size + '">' + grid + axes + polys + '</svg>' +
        '<div class="legend-row" style="margin-top:0;">' + ['A', 'B', 'C'].map(function (k) { return '<span class="legend-item"><span class="legend-dot" style="background:' + ALT_COLORS[k] + ';"></span> ' + k + '</span>'; }).join('') + '</div></div>';
}

async function runWebExpertEval() {
    try {
        await loadExpertMeta();
        const wSum = Object.values(currentWeights).reduce(function (a, b) { return a + (Number(b) || 0); }, 0);
        if (wSum !== 100) { showToast('Сумма весов должна быть 100% (сейчас ' + wSum + '%)', 'error'); return; }
        const weights = {};
        Object.keys(currentWeights).forEach(function (k) { weights[k] = currentWeights[k] / 100; });
        const scores = collectScoresFromForm();
        const orderSel = document.getElementById('exp-order-select').value;
        const selectedOrder = orderSel ? allOrdersCache.find(function (o) { return String(o.id) === orderSel; }) : null;
        const context = {
            mileage: Math.max(0, parseInt(document.getElementById('exp-mileage').value, 10) || 0),
            work_cost: Math.max(0, parseInt(document.getElementById('exp-workcost').value, 10) || 0),
            urgency: document.getElementById('exp-urgency').value,
            budget_pref: document.getElementById('exp-budget').value
        };
        if (selectedOrder) { context.order_id = selectedOrder.id; context.order_label = '#' + selectedOrder.id + ' · ' + selectedOrder.car; }

        const data = await apiFetch('/api/expert/evaluate', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scores: scores, context: context, weights: weights })
        });
        lastEvalResult = data;
        renderExpertResult(data, selectedOrder);
        showToast('Расчёт сохранён в SQLite (#' + data.eval_id + ')', 'success');
        await Promise.all([loadExpertHistory(true), loadAnalytics(true)]);
    } catch (err) {
        showToast('Ошибка расчёта: ' + err.message, 'error');
    }
}

function renderExpertResult(data, selectedOrder) {
    const recAlt = data.recommended || data.best;
    const applyBtn = (selectedOrder && data.eval_id)
        ? '<button class="btn btn-sm btn-amber-soft" onclick="applyLastEvalToOrder(' + selectedOrder.id + ',' + data.eval_id + ')">Применить к заказу #' + escHtml(selectedOrder.id) + '</button>'
        : '';
    const confClass = data.confidence_level === 'Высокая' ? 'badge-emerald' : (data.confidence_level === 'Средняя' ? 'badge-amber' : 'badge-red');
    let html = '<div class="card-header"><div><div class="card-title">Результаты экспертной оценки</div><div class="card-sub">Расчёт от ' + escHtml(data.created_at) + '</div></div>' +
        '<div class="btn-group">' + applyBtn + '<button class="btn btn-sm" onclick="openEmailModal(\'evaluation\',' + (data.eval_id || 'null') + ')">Отправить на Email</button><button class="btn btn-sm" onclick="printExpertReport()">Печать заключения</button><span class="badge badge-emerald">SQLite · #' + escHtml(data.eval_id) + '</span></div></div>' +
        '<div class="rec-banner"><div class="rec-banner-title">Заключение экспертной системы</div><div class="rec-banner-text">' + escHtml(data.recommendation) + '</div></div>' +
        '<div class="metric-pills">' +
        '<div class="metric-pill"><div class="metric-pill-label">Согласованность комиссии</div><div class="metric-pill-val">' + escHtml(data.consensus_index) + '%</div></div>' +
        '<div class="metric-pill"><div class="metric-pill-label">Отрыв лидера</div><div class="metric-pill-val">+' + escHtml(data.margin) + '</div></div>' +
        '<div class="metric-pill"><div class="metric-pill-label">Уверенность решения</div><div class="metric-pill-val"><span class="badge ' + confClass + '">' + escHtml(data.confidence_level) + '</span></div></div></div>' +
        '<div class="grid-2-uneven mb-4"><div class="card" style="background:#fcfcfd;"><div class="card-title mb-3">Вклад критериев</div>' + buildStackedBarsHtml(data.results, data.criteria || expertMeta.criteria) + '</div>' +
        '<div class="card" style="background:#fcfcfd;"><div class="card-title" style="margin-bottom:4px;">Профиль альтернатив</div>' + buildRadarSvg(data.results, data.criteria || expertMeta.criteria) + '</div></div>' +
        '<div class="table-wrap mb-4"><table class="data-table"><thead><tr><th>Ранг</th><th>Альтернатива</th><th class="text-right">Балл</th><th>Статус</th></tr></thead><tbody>';
    data.results.forEach(function (r) {
        const isRec = r.id === recAlt.id;
        html += '<tr style="' + (isRec ? 'background:#f6efe4;' : '') + '"><td class="mono fw-700">#' + r.rank + '</td><td class="fw-600">' + escHtml(r.name) + '</td><td class="text-right mono fw-700">' + r.total_score + ' / 10.0</td><td><span class="badge ' + (isRec ? 'badge-amber' : 'badge-slate') + '">' + (isRec ? (data.rule1_override ? 'Рекомендовано (Правило 1)' : 'Рекомендовано') : 'Альтернатива') + '</span></td></tr>';
    });
    html += '</tbody></table></div><div class="card-title" style="margin-bottom:8px;">Сработавшие продукционные правила «ЕСЛИ–ТО»</div>' +
        data.triggered_rules.map(function (tr) { return '<div class="rule-card"><div class="rule-title">' + escHtml(tr.rule) + '</div><div class="rule-action">→ ' + escHtml(tr.action) + '</div></div>'; }).join('');
    document.getElementById('web-expert-result').innerHTML = html;
}

async function applyLastEvalToOrder(oid, evalId) {
    try {
        const updated = await apiFetch('/api/orders/' + oid + '/apply-evaluation/' + evalId, { method: 'POST' });
        showToast('Рекомендация «' + updated.budget_level + '» применена к заказу #' + oid, 'success');
        await loadOrders();
    } catch (err) {
        showToast('Ошибка: ' + err.message, 'error');
    }
}

async function loadExpertHistory(reset) {
    const tbody = document.getElementById('exp-history-tbody');
    if (!tbody) return;
    if (reset) historyOffset = 0;
    const hq = (document.getElementById('exp-history-search') ? document.getElementById('exp-history-search').value : '').trim();
    const hParams = new URLSearchParams({ limit: String(HISTORY_PAGE_SIZE), offset: String(historyOffset) });
    if (hq) hParams.set('q', hq);
    try {
        const [rows, countObj] = await Promise.all([
            apiFetch('/api/expert/history?' + hParams.toString()),
            apiFetch('/api/expert/history/count')
        ]);
        historyTotal = countObj.total || 0;
        document.getElementById('nav-evals-count').textContent = String(historyTotal);
        const renderRows = function (item) {
            const ctx = item.order_context || {};
            const parts = [];
            if (ctx.order_label) parts.push(ctx.order_label);
            if (ctx.mileage !== undefined) parts.push(fmt(ctx.mileage) + ' км');
            if (ctx.work_cost !== undefined) parts.push(fmt(ctx.work_cost) + ' ₸');
            const rules = (item.triggered_rules || []).map(function (r) { return String(r.rule || '').split(':')[0]; }).join(' · ');
            return '<tr><td class="mono text-muted">#' + item.id + '</td><td class="mono text-muted" style="font-size:11px;">' + escHtml(item.created_at) + '</td>' +
                '<td>' + escHtml(parts.join(' · ') || '—') + '</td><td class="fw-600">' + escHtml(item.best_alternative) + '</td>' +
                '<td class="text-muted">' + escHtml(rules || '—') + '</td><td class="text-right">' +
                '<button class="btn btn-sm" onclick="restoreEvaluation(' + item.id + ')">Загрузить</button> ' +
                '<button class="btn btn-sm btn-danger" onclick="removeEvaluation(' + item.id + ')">Удалить</button></td></tr>';
        };
        if (reset) {
            tbody.innerHTML = rows.length ? rows.map(renderRows).join('') : '<tr><td colspan="6" class="text-center text-muted" style="padding:18px;">Записей пока нет</td></tr>';
        } else {
            tbody.insertAdjacentHTML('beforeend', rows.map(renderRows).join(''));
        }
        historyOffset += rows.length;
        const moreBtn = document.getElementById('exp-history-more-btn');
        if (moreBtn) moreBtn.classList.toggle('hidden', historyOffset >= historyTotal);
    } catch (err) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center" style="color:#b91c1c;padding:18px;">Ошибка: ' + escHtml(err.message) + '</td></tr>';
    }
}

async function restoreEvaluation(evalId) {
    try {
        await loadExpertMeta();
        const item = await apiFetch('/api/expert/history/' + evalId);
        if (item.criteria && item.criteria.length) {
            activePreset = '';
            item.criteria.forEach(function (c) { currentWeights[c.id] = Math.round(c.weight * 100); });
            renderWeightControls();
        }
        if (item.scores) {
            Object.keys(item.scores).forEach(function (aid) {
                Object.keys(item.scores[aid]).forEach(function (cid) {
                    item.scores[aid][cid].forEach(function (val, idx) {
                        const el = document.getElementById('score-' + aid + '-' + cid + '-' + idx);
                        if (el) el.value = val;
                    });
                });
            });
            checkScoreConflicts();
        }
        const ctx = item.order_context || {};
        if (ctx.mileage !== undefined) document.getElementById('exp-mileage').value = ctx.mileage;
        if (ctx.work_cost !== undefined) document.getElementById('exp-workcost').value = ctx.work_cost;
        if (ctx.urgency) document.getElementById('exp-urgency').value = ctx.urgency;
        if (ctx.budget_pref) document.getElementById('exp-budget').value = ctx.budget_pref;
        showToast('Загружен расчёт #' + evalId, 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function removeEvaluation(evalId) {
    if (!requirePerm('sppr:delete', 'Удалять записи из архива может только Администратор')) return;
    const ok = await askConfirm('Удалить запись оценки', 'Удалить расчёт #' + evalId + ' из архива SQLite?', 'Удалить');
    if (!ok) return;
    try {
        await apiFetch('/api/expert/history/' + evalId, { method: 'DELETE' });
        showToast('Запись #' + evalId + ' удалена', 'success');
        await Promise.all([loadExpertHistory(true), loadOrders(), loadAnalytics(true)]);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function downloadHistoryCsv() { window.location.href = '/api/expert/history.csv'; showToast('Формирование CSV-выгрузки...', 'info'); }

async function launchPySide6() {
    try {
        const data = await apiFetch('/api/expert/launch-desktop', { method: 'POST' });
        showToast('Запущен десктопный модуль PySide6: ' + data.module, 'success');
    } catch (err) {
        showToast('Ошибка запуска PySide6: ' + err.message, 'error');
    }
}

/* ---------------- AHP / Saaty Modal ---------------- */

function openAhpModal() {
    if (!requirePerm('sppr:config', 'Расчёт весов МАИ доступен роли «Администратор»')) return;
    renderAhpMatrix();
    openModal('modal-ahp');
    recalcAhp();
}

function formatRatio(val) {
    if (Math.abs(val - 1) < 1e-3) return '1';
    if (val < 1) return '1/' + Math.round(1 / val);
    return Number.isInteger(val) ? String(val) : val.toFixed(2);
}

function renderAhpMatrix() {
    let html = '<table class="ahp-table"><thead><tr><th>Критерий</th>' + CRIT_ORDER.map(function (c) { return '<th>' + CRIT_SHORT[c] + '</th>'; }).join('') + '</tr></thead><tbody>';
    CRIT_ORDER.forEach(function (rCid, i) {
        html += '<tr><td class="ahp-row-head">' + CRIT_SHORT[rCid] + '</td>';
        CRIT_ORDER.forEach(function (cCid, j) {
            if (i === j) html += '<td class="ahp-cell-diag">1</td>';
            else if (i < j) {
                const key = rCid + '_' + cCid;
                const cur = ahpPairwise[key] !== undefined ? ahpPairwise[key] : 1;
                html += '<td><select class="select ahp-select" onchange="onAhpChange(\'' + key + '\', this.value)">' +
                    SAATY_OPTIONS.map(function (o) { return '<option value="' + o.val + '"' + (Math.abs(o.val - cur) < 0.02 ? ' selected' : '') + '>' + o.label + '</option>'; }).join('') + '</select></td>';
            } else {
                const v = ahpPairwise[cCid + '_' + rCid] !== undefined ? ahpPairwise[cCid + '_' + rCid] : 1;
                html += '<td class="ahp-cell-recip" id="ahp-recip-' + i + '-' + j + '">' + formatRatio(1 / v) + '</td>';
            }
        });
        html += '</tr>';
    });
    document.getElementById('ahp-matrix-container').innerHTML = html + '</tbody></table>';
}

function onAhpChange(key, rawVal) {
    ahpPairwise[key] = parseFloat(rawVal) || 1;
    const p = key.split('_');
    const recip = document.getElementById('ahp-recip-' + CRIT_ORDER.indexOf(p[1]) + '-' + CRIT_ORDER.indexOf(p[0]));
    if (recip) recip.textContent = formatRatio(1 / ahpPairwise[key]);
    recalcAhp();
}

function resetAhpMatrix() {
    Object.keys(ahpPairwise).forEach(function (k) { ahpPairwise[k] = 1; });
    renderAhpMatrix();
    recalcAhp();
}

async function recalcAhp() {
    try {
        const res = await apiFetch('/api/expert/ahp', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pairwise: ahpPairwise }) });
        lastAhpResult = res;
        const crBadge = res.is_consistent ? '<span class="badge badge-emerald">Согласовано (&lt; 10%)</span>' : '<span class="badge badge-red">Несогласовано (≥ 10%)</span>';
        document.getElementById('ahp-summary').innerHTML =
            '<div class="metric-pill"><div class="metric-pill-label">λ max</div><div class="metric-pill-val">' + res.lambda_max + '</div></div>' +
            '<div class="metric-pill"><div class="metric-pill-label">CI</div><div class="metric-pill-val">' + res.ci + '</div></div>' +
            '<div class="metric-pill"><div class="metric-pill-label">CR</div><div class="metric-pill-val">' + res.cr_pct + '%</div></div>' +
            '<div class="metric-pill"><div class="metric-pill-label">Статус</div><div style="margin-top:4px;">' + crBadge + '</div></div>';
        document.getElementById('ahp-result-weights').innerHTML = CRIT_ORDER.map(function (cid) {
            const pct = res.weights_pct[cid];
            return '<div class="bar-row"><div class="bar-meta"><span>' + CRIT_SHORT[cid] + '</span><span class="mono fw-700">' + pct + '%</span></div><div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:' + CRIT_COLORS[cid] + ';"></div></div></div>';
        }).join('');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function applyAhpWeights() {
    if (!lastAhpResult || !requirePerm('sppr:config', 'Недостаточно прав')) return;
    activePreset = '';
    CRIT_ORDER.forEach(function (cid) {
        currentWeights[cid] = lastAhpResult.weights_pct[cid];
        document.getElementById('w-slider-' + cid).value = currentWeights[cid];
        document.getElementById('w-num-' + cid).value = currentWeights[cid];
    });
    document.querySelectorAll('[data-preset]').forEach(function (b) { b.classList.remove('active'); });
    updateWeightsSumBadge();
    closeModal('modal-ahp');
    showToast('Веса МАИ применены (CR = ' + lastAhpResult.cr_pct + '%)', 'success');
}

/* ---------------- Rules Thresholds Modal ---------------- */

async function openRulesModal() {
    if (!requirePerm('sppr:config', 'Редактировать пороги правил может только Администратор')) return;
    try { rulesConfig = await apiFetch('/api/expert/rules-config'); } catch (_) {}
    document.getElementById('cfg-r1-mileage').value = rulesConfig.rule1_mileage;
    document.getElementById('cfg-r3-cost').value = rulesConfig.rule3_work_cost;
    document.getElementById('cfg-r4-diff').value = rulesConfig.rule4_score_diff;
    document.getElementById('cfg-r6-score').value = rulesConfig.rule6_high_score;
    document.getElementById('cfg-r8-cons').value = rulesConfig.rule8_min_consensus;
    openModal('modal-rules');
}

async function submitRulesConfig() {
    if (!requirePerm('sppr:config', 'Недостаточно прав')) return;
    try {
        rulesConfig = await apiFetch('/api/expert/rules-config', {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                rule1_mileage: parseInt(document.getElementById('cfg-r1-mileage').value, 10) || 0,
                rule3_work_cost: parseInt(document.getElementById('cfg-r3-cost').value, 10) || 0,
                rule4_score_diff: parseFloat(document.getElementById('cfg-r4-diff').value) || 0,
                rule6_high_score: parseFloat(document.getElementById('cfg-r6-score').value) || 1,
                rule8_min_consensus: parseFloat(document.getElementById('cfg-r8-cons').value) || 0
            })
        });
        closeModal('modal-rules');
        showToast('Пороги правил сохранены в SQLite', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

/* ---------------- Per-Role Gemini AI Support Chat ---------------- */

function formatSupportText(raw) {
    return escHtml(raw || '')
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
        .replace(/\*([^*]+)\*/g, '<i>$1</i>')
        .replace(/\n/g, '<br>');
}

function updateSupportStatusUI() {
    const fabDot = document.getElementById('support-fab-dot');
    const headDot = document.getElementById('support-head-dot');
    const sub = document.getElementById('support-status-sub');
    if (aiConfig.has_api_key) {
        if (fabDot) fabDot.classList.remove('warn');
        if (headDot) headDot.classList.remove('warn');
        if (sub) sub.textContent = 'Google Gemini · ' + aiConfig.model + ' · онлайн';
    } else {
        if (fabDot) fabDot.classList.add('warn');
        if (headDot) headDot.classList.add('warn');
        if (sub) sub.textContent = 'Google Gemini · ключ не найден в .env';
    }
}

async function loadSupportConfig() {
    try { aiConfig = await apiFetch('/api/support/config'); updateSupportStatusUI(); } catch (_) {}
}

function toggleSupportDrawer(forceOpen) {
    const drawer = document.getElementById('support-drawer');
    if (!drawer) return;
    const shouldOpen = forceOpen !== undefined ? Boolean(forceOpen) : drawer.classList.contains('hidden');
    drawer.classList.toggle('hidden', !shouldOpen);
    if (shouldOpen) {
        loadSupportConfig();
        if (!supportLoaded) loadSupportMessages();
        setTimeout(function () { const inp = document.getElementById('support-input'); if (inp) inp.focus(); }, 40);
    }
}

async function loadSupportMessages() {
    try {
        const msgs = await apiFetch('/api/support/messages');
        supportLoaded = true;
        renderSupportMessages(msgs);
    } catch (err) {
        showToast('Ошибка загрузки чата: ' + err.message, 'error');
    }
}

function renderSupportMessages(messages) {
    const box = document.getElementById('support-messages');
    if (!box) return;
    if (!messages || !messages.length) {
        box.innerHTML = '<div class="chat-msg chat-msg-ai">Здравствуйте! Я <b>ИИ-помощник службы поддержки AutoService Manager</b>.<br><br>Подключена модель <b>' + escHtml(aiConfig.model || 'gemini-3.5-flash-lite') + '</b>. Персональные данные клиентов (телефоны, VIN, госномера) скрываются автоматически.<div class="chat-meta"><span>Google Gemini</span><span>онлайн</span></div></div>';
        return;
    }
    box.innerHTML = messages.map(function (m) {
        const isUser = m.role === 'user';
        let actionsHtml = '';
        if (!isUser && Array.isArray(m.actions) && m.actions.length) {
            actionsHtml = '<div class="chat-actions">' + m.actions.map(function (a) {
                return '<button type="button" class="chat-action-btn" data-s-act="' + escHtml(a.action) + '" data-s-pay="' + escHtml(a.payload !== undefined ? JSON.stringify(a.payload) : 'null') + '" onclick="onSupportActionClick(this)">' + escHtml(a.label) + '</button>';
            }).join('') + '</div>';
        }
        const tag = isUser ? 'Вы' : (String(m.source || '').startsWith('gemini:') ? ('Gemini · ' + String(m.source).slice(7)) : 'Ассистент');
        return '<div class="chat-msg ' + (isUser ? 'chat-msg-user' : 'chat-msg-ai') + '"><div>' + formatSupportText(m.text) + '</div>' + actionsHtml +
            '<div class="chat-meta"><span>' + escHtml(tag) + '</span><span>' + escHtml(String(m.created_at || '').split(' ').slice(1).join(' ')) + '</span></div></div>';
    }).join('');
    box.scrollTop = box.scrollHeight;
}

function onSupportActionClick(btn) {
    const act = btn.getAttribute('data-s-act');
    let pay = null;
    try { pay = JSON.parse(btn.getAttribute('data-s-pay') || 'null'); } catch (_) {}
    if (act === 'open_order' && pay !== null) { switchTab('orders'); selectedId = Number(pay); renderOrdersTable(); openEditModal(Number(pay)); }
    else if (act === 'eval_order' && pay !== null) evaluateSelectedOrder(Number(pay));
    else if (act === 'switch_tab' && pay) switchTab(String(pay));
    else if (act === 'open_ahp') { switchTab('expert'); openAhpModal(); }
}

async function sendSupportMessage(presetText) {
    const input = document.getElementById('support-input');
    const sendBtn = document.getElementById('support-send-btn');
    const msg = (presetText !== undefined ? String(presetText) : (input ? input.value : '')).trim();
    if (!msg) return;
    if (input && presetText === undefined) input.value = '';
    if (sendBtn) sendBtn.disabled = true;
    const box = document.getElementById('support-messages');
    const typing = document.createElement('div');
    typing.className = 'chat-msg chat-msg-ai';
    typing.id = 'support-typing';
    typing.textContent = 'Gemini думает над ответом...';
    if (box) { box.appendChild(typing); box.scrollTop = box.scrollHeight; }
    try {
        await apiFetch('/api/support/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: msg, role: activeRole }) });
        await loadSupportMessages();
    } catch (err) {
        const t = document.getElementById('support-typing'); if (t) t.remove();
        showToast('Ошибка ответа ИИ: ' + err.message, 'error');
    } finally {
        if (sendBtn) sendBtn.disabled = false;
    }
}

async function clearSupportChat() {
    const ok = await askConfirm('Очистить чат поддержки', 'Удалить переписку вашей роли из SQLite?', 'Очистить');
    if (!ok) return;
    try {
        await apiFetch('/api/support/messages', { method: 'DELETE' });
        renderSupportMessages([]);
        showToast('История чата очищена', 'success');
    } catch (err) {
        showToast(err.message, 'error');
    }
}

/* ---------------- Print Sheets ---------------- */

function printSelectedOrder() {
    const o = orders.find(function (x) { return x.id === selectedId; }) || allOrdersCache.find(function (x) { return x.id === selectedId; });
    if (!o) { showToast('Выберите заказ-наряд для печати', 'info'); return; }
    const cfg = (typeof appSettings !== 'undefined' && appSettings) ? appSettings : {};
    const compName = cfg.company_name || 'AutoService Manager';
    const cur = cfg.currency_symbol || '₸';
    const metaLine = [cfg.company_city || 'г. Алматы', cfg.company_address, cfg.company_phone, cfg.company_bin, cfg.work_hours || '09:00–19:00'].filter(Boolean).join(' · ');
    const footerLine = cfg.print_footer || '';
    const itemRows = (o.items && o.items.length)
        ? o.items.map(function (it) { return '<tr><td>' + (it.item_type === 'part' ? 'Запчасть' : 'Работа') + '</td><td>' + escHtml(it.description) + '</td><td style="text-align:right;">' + escHtml(it.qty) + ' × ' + fmt(it.unit_price) + '</td><td style="text-align:right;">' + fmt(it.total_price) + ' ' + escHtml(cur) + '</td></tr>'; }).join('')
        : '<tr><td>Работы</td><td>' + escHtml(o.work_description || '—') + '</td><td style="text-align:right;">1</td><td style="text-align:right;">' + fmt(o.work_cost) + ' ' + escHtml(cur) + '</td></tr>' +
          '<tr><td>Запчасти</td><td>' + escHtml(o.parts_description || '—') + '</td><td style="text-align:right;">1</td><td style="text-align:right;">' + fmt(o.parts_cost) + ' ' + escHtml(cur) + '</td></tr>';
    document.getElementById('print-sheet').innerHTML =
        '<div class="print-header"><div><h2 style="margin:0;">' + escHtml(compName) + ' · Заказ-наряд #' + o.id + '</h2><div style="font-size:11px;color:#475569;">' + escHtml(metaLine) + '</div></div><div style="text-align:right;font-size:12px;">Дата: <b>' + todayShort() + '</b><br>Статус: <b>' + escHtml(o.status) + '</b></div></div>' +
        '<table class="print-table"><tr><th>Клиент</th><td>' + escHtml(o.client) + ' (' + escHtml(o.phone) + ')</td><th>Автомобиль</th><td>' + escHtml(o.car) + '</td></tr><tr><th>Госномер / VIN</th><td>' + escHtml(o.plate) + ' / ' + escHtml(o.vin) + '</td><th>Пробег / Срок</th><td>' + fmt(o.mileage) + ' км / ' + escHtml(o.deadline) + '</td></tr></table>' +
        '<table class="print-table"><thead><tr><th>Тип</th><th>Описание</th><th style="text-align:right;">Кол-во × Цена</th><th style="text-align:right;">Сумма</th></tr></thead><tbody>' + itemRows +
        (o.discount_pct ? '<tr><td colspan="3" style="text-align:right;">Скидка</td><td style="text-align:right;">' + o.discount_pct + '%</td></tr>' : '') +
        '<tr><th colspan="3" style="text-align:right;">Итого к оплате (' + escHtml(o.payment_method || 'Не оплачен') + ')</th><th style="text-align:right;">' + fmt(o.total) + ' ' + escHtml(cur) + '</th></tr></tbody></table>' +
        (footerLine ? '<div style="font-size:10px;color:#475569;margin:8px 0 12px;">' + escHtml(footerLine) + '</div>' : '') +
        '<div class="print-sign"><div>Мастер-приёмщик: __________________</div><div>Клиент: __________________ / ' + escHtml(o.client) + ' /</div></div>';
    window.print();
}

function printExpertReport() {
    if (!lastEvalResult) { showToast('Сначала выполните расчёт СППР', 'info'); return; }
    const d = lastEvalResult, rec = d.recommended || d.best;
    const cfg = (typeof appSettings !== 'undefined' && appSettings) ? appSettings : {};
    const compName = cfg.company_name || 'AutoService Manager';
    const rowsHtml = d.results.map(function (r) { return '<tr><td>#' + r.rank + '</td><td>' + escHtml(r.name) + '</td><td style="text-align:right;">' + r.total_score + ' / 10.0</td><td>' + (r.id === rec.id ? '<b>Рекомендовано</b>' : 'Альтернатива') + '</td></tr>'; }).join('');
    document.getElementById('print-sheet').innerHTML =
        '<div class="print-header"><div><h2 style="margin:0;">' + escHtml(compName) + ' · Заключение СППР</h2><div style="font-size:12px;">Запись SQLite #' + escHtml(d.eval_id || '—') + '</div></div><div style="text-align:right;font-size:12px;">' + escHtml(d.created_at) + '<br>Согласованность: <b>' + d.consensus_index + '%</b></div></div>' +
        '<div style="border:1px solid #d97706;background:#f6efe4;padding:10px;margin-bottom:12px;font-size:12px;">' + escHtml(d.recommendation) + '</div>' +
        '<table class="print-table"><thead><tr><th>Ранг</th><th>Альтернатива</th><th style="text-align:right;">Балл</th><th>Статус</th></tr></thead><tbody>' + rowsHtml + '</tbody></table>' +
        '<h4>Сработавшие правила «ЕСЛИ–ТО»</h4><ul style="font-size:12px;">' + d.triggered_rules.map(function (tr) { return '<li><b>' + escHtml(tr.rule) + '</b><br>' + escHtml(tr.action) + '</li>'; }).join('') + '</ul>';
    window.print();
}
