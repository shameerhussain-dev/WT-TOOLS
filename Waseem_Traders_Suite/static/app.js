const $ = id => document.getElementById(id);
let products = [], brands = [], customerSuggestionsList = [], distCompanies = [], distSections = [], distBookers = [];
let invoiceProductSearchState = null;
const money = n => Number(n || 0).toLocaleString('en-PK', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

async function api(url, opts) {
    let r = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...opts });
    if (r.status === 401) { location.href = '/login'; throw Error('Session expired, please login again') }
    if (r.headers.has('X-Total-Count')) window.lastTotal = r.headers.get('X-Total-Count');
    if (r.headers.has('X-Total-Amount')) window.lastTotalAmount = r.headers.get('X-Total-Amount');
    if (r.headers.has('X-Pending-Count')) window.lastPendingCount = r.headers.get('X-Pending-Count');
    let d = (r.headers.get('content-type') || '').includes('json') ? await r.json() : await r.text();
    if (!r.ok) throw Error(d.detail || d || 'Request failed');
    return d;
}

async function nativeSaveFile(btn, endpoint, payload = {}, okLabel = 'File saved') {
    if (btn) btn.disabled = true;
    try {
        let res = await api(endpoint, { method: 'POST', body: JSON.stringify(payload || {}) });
        if (res && res.cancelled) return res;
        let name = (res && res.path) ? String(res.path).split(/[/\\]/).pop() : '';
        toast(name ? `${okLabel}: ${name}` : okLabel);
        return res;
    } catch (e) {
        toast('Save error: ' + e.message);
        return null;
    } finally {
        if (btn) btn.disabled = false;
    }
}

function toast(s) {
    let t = $('toast');
    if (!t) return;
    t.textContent = s;
    t.style.display = 'block';
    clearTimeout(window._toastTimeout);
    window._toastTimeout = setTimeout(() => t.style.display = 'none', 3800);
}

function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const SETTINGS_SECTIONS = {
    business: { title: 'Business & Printing', description: 'Business identity, invoice appearance, and print options.' },
    appearance: { title: 'Appearance', description: 'Choose a theme, accent color, spacing, text size, and navigation style.' },
    backup: { title: 'Backups & Restore', description: 'Set the backup schedule, review snapshots, and carefully merge a backup.' },
    storage: { title: 'Storage & Folders', description: 'Manage the data location, check database health, and open working folders.' },
    cleanup: { title: 'Cleanup & Retention', description: 'Choose how long invoice history is kept and run a manual cleanup.' },
    advanced: { title: 'Advanced', description: 'Address fallback behavior and local desktop engine diagnostics.' }
};

const DEFAULT_APPEARANCE = { theme: 'light', accent: 'blue', navigation_layout: 'flat', layout_preset: 'standard' };

let currentAppAppearance = { ...DEFAULT_APPEARANCE };



function normalizeAppearanceSettings(settings = {}) {

    const raw = settings || {};

    let preset = raw.layout_preset;

    if (!preset) {

        if (raw.density === 'compact') preset = 'compact';

        else if (raw.text_size === 'large') preset = 'big';

        else preset = DEFAULT_APPEARANCE.layout_preset;

    }

    if (!['standard', 'big', 'compact', 'focus'].includes(preset)) preset = DEFAULT_APPEARANCE.layout_preset;

    return {

        theme: raw.theme || DEFAULT_APPEARANCE.theme,

        accent: raw.accent || DEFAULT_APPEARANCE.accent,

        navigation_layout: raw.navigation_layout || DEFAULT_APPEARANCE.navigation_layout,

        layout_preset: preset

    };

}
let useSectionAsAddressFallback = true;
let addressAutoFromSection = false;
let outletEditContext = null;
try {
    const cachedFallback = localStorage.getItem('wtSectionAsAddrFallback');
    if (cachedFallback !== null) useSectionAsAddressFallback = cachedFallback !== 'false';
} catch (_) { }

function readAppearanceControls() {

    const activePreset = document.querySelector('#layoutPresetGrid .layout-preset-card.active')?.dataset.layoutPreset;

    return {

        theme: $('appearanceTheme')?.value || DEFAULT_APPEARANCE.theme,

        accent: $('appearanceAccent')?.value || DEFAULT_APPEARANCE.accent,

        navigation_layout: $('appearanceNavigation')?.value || DEFAULT_APPEARANCE.navigation_layout,

        layout_preset: activePreset || currentAppAppearance.layout_preset || DEFAULT_APPEARANCE.layout_preset

    };

}



function syncLayoutPresetCards(preset) {

    const target = ['standard', 'big', 'compact', 'focus'].includes(preset) ? preset : DEFAULT_APPEARANCE.layout_preset;

    document.querySelectorAll('#layoutPresetGrid .layout-preset-card').forEach(card => {

        const active = card.dataset.layoutPreset === target;

        card.classList.toggle('active', active);

        card.setAttribute('aria-checked', String(active));

    });

}



function syncAppearanceControls(settings = {}) {

    const merged = normalizeAppearanceSettings(settings);

    currentAppAppearance = merged;

    if ($('appearanceTheme')) $('appearanceTheme').value = merged.theme;

    if ($('appearanceAccent')) $('appearanceAccent').value = merged.accent;

    if ($('appearanceNavigation')) $('appearanceNavigation').value = merged.navigation_layout;

    syncLayoutPresetCards(merged.layout_preset);

    return merged;

}

function syncTreeLeafActiveStates(tabId) {

    const activeTab = tabId || document.body?.dataset.activeTab || 'dashboard';

    const activeDistSub = document.querySelector('#distribution .sub-nav-btn.active')?.dataset.subtab || 'subOutlets';

    const activeProdSub = document.querySelector('#products .sub-nav-btn.active')?.dataset.prodSub || 'subProductCatalog';

    const activeReportSub = document.querySelector('#reports .sub-nav-btn.active')?.dataset.reportSub || 'subSalesAnalysis';

    const activeSettingsView = document.querySelector('#settings .settings-nav-btn.active')?.dataset.settingsView || 'business';



    document.querySelectorAll('#primaryNav .nav-tree-leaf').forEach(leaf => {

        const leafTab = leaf.dataset.tab;

        let match = false;

        if (leafTab === activeTab) {

            if (leaf.dataset.subTarget) match = leaf.dataset.subTarget === activeDistSub;

            else if (leaf.dataset.prodTarget) match = leaf.dataset.prodTarget === activeProdSub;

            else if (leaf.dataset.reportTarget) match = leaf.dataset.reportTarget === activeReportSub;

            else if (leaf.dataset.settingsTarget) match = leaf.dataset.settingsTarget === activeSettingsView;

        }

        leaf.classList.toggle('active', match);

    });

}



function setExpandedTreeGroup(targetGroup, expand) {

    document.querySelectorAll('#primaryNav .nav-tree-group').forEach(group => {

        const shouldOpen = Boolean(expand && group === targetGroup);

        group.classList.toggle('expanded', shouldOpen);

        const toggle = group.querySelector('.nav-tree-toggle');

        if (toggle) toggle.setAttribute('aria-expanded', String(shouldOpen));

    });

}



function updateActiveTreeGroup(tabId) {

    let matchedGroup = null;

    document.querySelectorAll('#primaryNav .nav-tree-group').forEach(group => {

        const active = !!group.querySelector(`.nav[data-tab="${tabId}"], .nav-tree-leaf[data-tab="${tabId}"]`);

        group.classList.toggle('has-active', active);

        if (active) matchedGroup = group;

    });

    setExpandedTreeGroup(matchedGroup, Boolean(matchedGroup));

    syncTreeLeafActiveStates(tabId);

}

function applyAppearance(settings, persist = false) {

    const next = normalizeAppearanceSettings(settings);

    currentAppAppearance = next;

    if (document.body) {

        document.body.dataset.theme = next.theme;

        document.body.dataset.accent = next.accent;

        document.body.dataset.layoutPreset = next.layout_preset;

        delete document.body.dataset.density;

        delete document.body.dataset.textSize;

    }
    const primaryNav = $('primaryNav');
    if (primaryNav) {
        primaryNav.classList.toggle('tree-layout', next.navigation_layout === 'tree');
        if (next.navigation_layout === 'tree') {
            const activeTab = document.querySelector('.nav.active[data-tab]')?.dataset.tab;
            if (activeTab) updateActiveTreeGroup(activeTab);
        }
    }
    if (persist) {
        try { localStorage.setItem('wtAppearanceV2', JSON.stringify(next)); } catch (_) { }
    }
    return next;
}

function applyAppHeaderVisibility(showHeader, persist = false) {

    const show = showHeader !== false;

    if (document.body) document.body.classList.toggle('hide-app-header', !show);

    if ($('setShowAppHeader')) $('setShowAppHeader').checked = show;

    if (persist) {

        try { localStorage.setItem('wtShowAppHeader', String(show)); } catch (_) { }

    }

}



try {

    const cachedAppearance = JSON.parse(localStorage.getItem('wtAppearanceV2') || 'null');

    if (cachedAppearance && typeof cachedAppearance === 'object') applyAppearance(cachedAppearance);

    const cachedHeader = localStorage.getItem('wtShowAppHeader');

    if (cachedHeader !== null) applyAppHeaderVisibility(cachedHeader !== 'false', false);

} catch (_) { }



(async () => {

    try {

        const settings = await api('/api/settings');

        if (settings && settings.appearance) applyAppearance(settings.appearance, true);

        if (settings) {

            const fb = settings.section_as_address_fallback !== false && !(settings.business && settings.business.section_as_address_fallback === 'false');

            useSectionAsAddressFallback = fb;

            try { localStorage.setItem('wtSectionAsAddrFallback', String(fb)); } catch (_) { }

            if ($('setSectionAsAddressFallback')) $('setSectionAsAddressFallback').checked = fb;

            const showHdr = settings.show_app_header !== false && !(settings.business && settings.business.show_app_header === 'false');

            applyAppHeaderVisibility(showHdr, true);

            if ($('advAppVersion') && settings.app_version) $('advAppVersion').textContent = 'v' + settings.app_version;

        }

    } catch (e) { console.warn('Could not load saved appearance preferences:', e); }

})();

document.querySelectorAll('.nav-tree-toggle').forEach(toggle => {

    toggle.onclick = () => {

        const group = toggle.closest('.nav-tree-group');

        if (!group) return;

        if (group.classList.contains('expanded')) {

            setExpandedTreeGroup(group, false);

            return;

        }

        setExpandedTreeGroup(group, true);

        const activeChild = group.querySelector('.nav.active[data-tab], .nav-tree-leaf.active[data-tab]');

        const targetTab = activeChild?.dataset.tab || group.dataset.defaultTab;

        if (targetTab) showTab(targetTab);

    };

});



document.querySelectorAll('#primaryNav .nav-tree-leaf').forEach(leaf => {

    leaf.onclick = () => {

        const tab = leaf.dataset.tab;

        if (!tab) return;

        const alreadyOnTab = Boolean($(tab)?.classList.contains('show'));

        if (leaf.dataset.settingsTarget) {

            if (!alreadyOnTab) showTab('settings');

            setSettingsSection(leaf.dataset.settingsTarget);

            syncTreeLeafActiveStates('settings');

            return;

        }

        let subBtn = null;

        if (leaf.dataset.subTarget) subBtn = document.querySelector(`#distribution .sub-nav-btn[data-subtab="${leaf.dataset.subTarget}"]`);

        else if (leaf.dataset.prodTarget) subBtn = document.querySelector(`#products .sub-nav-btn[data-prod-sub="${leaf.dataset.prodTarget}"]`);

        else if (leaf.dataset.reportTarget) subBtn = document.querySelector(`#reports .sub-nav-btn[data-report-sub="${leaf.dataset.reportTarget}"]`);

        if (subBtn) {

            const needsSubSwitch = !subBtn.classList.contains('active');

            if (!alreadyOnTab) showTab(tab);

            if (needsSubSwitch) subBtn.click();

            else syncTreeLeafActiveStates(tab);

        } else {

            showTab(tab);

        }

    };

});

['appearanceTheme', 'appearanceAccent', 'appearanceNavigation'].forEach(id => {

    if ($(id)) $(id).onchange = () => applyAppearance(readAppearanceControls());

});



document.querySelectorAll('#layoutPresetGrid .layout-preset-card').forEach(card => {

    card.onclick = () => {

        syncLayoutPresetCards(card.dataset.layoutPreset);

        applyAppearance(readAppearanceControls());

    };

});



async function saveAppearance(settings, message = 'Appearance settings saved.') {

    const normalized = normalizeAppearanceSettings(settings);
    try {
        await api('/api/settings', { method: 'POST', body: JSON.stringify({ appearance: normalized }) });
        applyAppearance(normalized, true);
        syncAppearanceControls(normalized);
        toast(message);
    } catch (e) { toast('Could not save appearance: ' + e.message); }
}

if ($('btnSaveAppearance')) $('btnSaveAppearance').onclick = () => saveAppearance(readAppearanceControls());
if ($('btnResetAppearance')) $('btnResetAppearance').onclick = () => saveAppearance(DEFAULT_APPEARANCE, 'Appearance reset to defaults.');

function setSettingsSection(section) {
    if (!SETTINGS_SECTIONS[section]) section = 'business';
    document.querySelectorAll('[data-settings-view]').forEach(button => {
        const active = button.dataset.settingsView === section;
        button.classList.toggle('active', active);
        button.setAttribute('aria-selected', String(active));
        button.tabIndex = active ? 0 : -1;
    });
    document.querySelectorAll('[data-settings-panel]').forEach(panel => {
        panel.classList.toggle('active', panel.dataset.settingsPanel === section);
    });
    const meta = SETTINGS_SECTIONS[section];

    if ($('settingsSectionTitle')) $('settingsSectionTitle').textContent = meta.title;

    if ($('settingsSectionDescription')) $('settingsSectionDescription').textContent = meta.description;

    if (typeof syncTreeLeafActiveStates === 'function') syncTreeLeafActiveStates();

}

document.querySelectorAll('[data-settings-view]').forEach(button => {
    button.onclick = () => setSettingsSection(button.dataset.settingsView);
    button.onkeydown = event => {
        if (!['ArrowRight', 'ArrowLeft'].includes(event.key)) return;
        event.preventDefault();
        const buttons = Array.from(document.querySelectorAll('[data-settings-view]'));
        const current = buttons.indexOf(button);
        const step = event.key === 'ArrowRight' ? 1 : -1;
        const next = buttons[(current + step + buttons.length) % buttons.length];
        setSettingsSection(next.dataset.settingsView);
        next.focus();
    };
});
setSettingsSection('business');

function showTab(t) {

    document.querySelectorAll('.tab').forEach(x => x.classList.remove('show'));

    let target = $(t);

    if (target) target.classList.add('show');

    if (document.body) document.body.dataset.activeTab = t;

    if (t !== 'invoice' && typeof setLiveDrawerOpen === 'function') setLiveDrawerOpen(false);

    document.querySelectorAll('.nav').forEach(x => x.classList.toggle('active', x.dataset.tab === t));

    if (currentAppAppearance.navigation_layout === 'tree') updateActiveTreeGroup(t);

    let titles = {
        dashboard: 'Business Dashboard',
        invoice: 'New Invoice',
        history: 'Bill History',
        customers: 'Customer Accounts & History',
        distribution: 'Distribution Network',
        products: 'Products & Prices',
        reports: 'Sales & Tonnage Reports',
        recovery: 'Salesman Recovery',
        autopilot: 'Recovery AutoPilot',
        settings: 'System Settings'
    };
    $('pageTitle').textContent = titles[t] || 'Business Suite';

    if (t === 'dashboard') loadDashboard();
    if (t === 'invoice' && typeof loadTodayPanel === 'function') loadTodayPanel();
    if (t === 'history') { loadBillFilterOptions(); loadHistory(); }
    if (t === 'customers') loadCustomers();
    if (t === 'distribution') {
        loadOutlets();
        loadDistributionMasters();
        if ($('subAuditLog') && $('subAuditLog').classList.contains('show') && typeof auLoad === 'function') auLoad();
    }
    if (t === 'products') {
        if ($('subPackSizes') && $('subPackSizes').classList.contains('show') && typeof pkLoad === 'function') pkLoad();
        else {
            loadProducts();
            if (typeof loadDelBrands === 'function') loadDelBrands();
            if (typeof psLoadBrands === 'function') psLoadBrands();
        }
    }
    if (t === 'reports') {
        loadBillFilterOptions();
        if ($('subTonnageReport') && $('subTonnageReport').classList.contains('show') && typeof tnLoad === 'function') tnLoad();
        else { loadSummary(); loadCustomerReport(); }
    }
    if (t === 'recovery') loadRecoveryTab();
    if (t === 'autopilot' && typeof apOnTabEnter === 'function') apOnTabEnter();
    if (t === 'settings') {
        loadSettings();
        if (typeof bkLoad === 'function') bkLoad();
    }
}

window.openReportsTonnageTab = function () {
    showTab('reports');
    let btn = document.querySelector('#reports .sub-nav-btn[data-report-sub="subTonnageReport"]');
    if (btn) btn.click();
};

document.querySelectorAll('.nav').forEach(b => b.onclick = () => showTab(b.dataset.tab));
if ($('billDate')) $('billDate').value = new Date().toISOString().slice(0, 10);

function closeModal(id) {
    let el = $(id);
    if (el) el.classList.remove('open');
    if (id === 'outletEditModal') outletEditContext = null;
}

// =============================================================================
// NATIVE IN-APP CONFIRMATION & ALERT MODAL CONTROLLER
// =============================================================================
let appConfirmResolver = null;
let appConfirmPromptMode = false;

function showAppConfirm({
    title = 'Confirm Action',
    message = 'Are you sure you want to proceed?',
    confirmText = 'Confirm',
    cancelText = 'Cancel',
    type = 'warning' // 'warning' | 'danger' | 'info' | 'success'
} = {}) {
    return new Promise((resolve) => {
        appConfirmPromptMode = false;
        appConfirmResolver = resolve;
        const modal = $('appConfirmModal');
        const inputWrap = $('confirmModalInputWrap');
        if (inputWrap) inputWrap.style.display = 'none';
        const titleEl = $('confirmModalTitle');
        const msgEl = $('confirmModalMessage');
        const okBtn = $('confirmModalOkBtn');
        const cancelBtn = $('confirmModalCancelBtn');
        const iconEl = $('confirmModalIcon');

        if (!modal) {
            return resolve(window.confirm(typeof message === 'string' ? message : title));
        }

        if (titleEl) titleEl.textContent = title;

        if (msgEl) {
            if (typeof message === 'string') {
                msgEl.innerHTML = message.split('\n\n').map(p => {
                    let text = esc(p).replace(/\n/g, '<br>');
                    if (text.startsWith('NOTE:')) {
                        return `<div style="margin:10px 0;background:#eff6ff;color:#1e40af;padding:10px 12px;border-radius:7px;font-size:12.5px;border-left:3px solid #3b82f6;line-height:1.5;">${text}</div>`;
                    }
                    return `<p style="margin:0 0 8px;">${text}</p>`;
                }).join('');
            } else {
                msgEl.innerHTML = '';
            }
        }

        if (okBtn) {
            okBtn.textContent = confirmText;
            if (type === 'danger') {
                okBtn.className = 'primary btn-danger';
            } else if (type === 'success') {
                okBtn.className = 'btn-green';
            } else {
                okBtn.className = 'primary';
            }
        }

        if (cancelBtn) {
            if (cancelText === null) {
                cancelBtn.style.display = 'none';
            } else {
                cancelBtn.style.display = 'inline-flex';
                cancelBtn.textContent = cancelText;
            }
        }

        if (iconEl) {
            iconEl.className = 'confirm-icon-wrapper icon-' + type;
            if (type === 'danger') {
                iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg>`;
            } else if (type === 'info') {
                iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>`;
            } else {
                iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`;
            }
        }

        modal.classList.add('open');
        if (okBtn) okBtn.focus();
    });
}

function showAppPrompt({
    title = 'Enter Value',
    message = '',
    defaultValue = '',
    placeholder = '',
    confirmText = 'Save',
    cancelText = 'Cancel',
    type = 'info'
} = {}) {
    return new Promise((resolve) => {
        appConfirmPromptMode = true;
        appConfirmResolver = resolve;
        const modal = $('appConfirmModal');
        const titleEl = $('confirmModalTitle');
        const msgEl = $('confirmModalMessage');
        const okBtn = $('confirmModalOkBtn');
        const cancelBtn = $('confirmModalCancelBtn');
        const iconEl = $('confirmModalIcon');
        const inputWrap = $('confirmModalInputWrap');
        const inputEl = $('confirmModalInput');

        if (!modal || !inputWrap || !inputEl) {
            return resolve(window.prompt(message || title, defaultValue));
        }

        if (titleEl) titleEl.textContent = title;
        if (msgEl) {
            msgEl.innerHTML = message ? message.split('\n\n').map(p => `<p style="margin:0 0 8px;">${esc(p).replace(/\n/g, '<br>')}</p>`).join('') : '';
        }
        inputWrap.style.display = 'block';
        inputEl.value = defaultValue || '';
        inputEl.placeholder = placeholder || '';

        if (okBtn) {
            okBtn.textContent = confirmText;
            okBtn.className = type === 'danger' ? 'primary btn-danger' : (type === 'success' ? 'btn-green' : 'primary');
        }
        if (cancelBtn) {
            cancelBtn.style.display = 'inline-flex';
            cancelBtn.textContent = cancelText;
        }
        if (iconEl) {
            iconEl.className = 'confirm-icon-wrapper icon-' + type;
            if (type === 'danger') {
                iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg>`;
            } else if (type === 'info') {
                iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>`;
            } else {
                iconEl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`;
            }
        }

        modal.classList.add('open');
        setTimeout(() => { inputEl.focus(); inputEl.select(); }, 20);
    });
}

function closeAppConfirm(result) {
    const modal = $('appConfirmModal');
    const inputWrap = $('confirmModalInputWrap');
    const inputEl = $('confirmModalInput');
    if (modal) modal.classList.remove('open');
    let out = result;
    if (appConfirmPromptMode) {
        out = result ? (inputEl ? inputEl.value : '') : null;
        appConfirmPromptMode = false;
    }
    if (inputWrap) inputWrap.style.display = 'none';
    if (appConfirmResolver) {
        const fn = appConfirmResolver;
        appConfirmResolver = null;
        fn(out);
    }
}

if ($('confirmModalOkBtn')) $('confirmModalOkBtn').onclick = () => closeAppConfirm(true);
if ($('confirmModalCancelBtn')) $('confirmModalCancelBtn').onclick = () => closeAppConfirm(false);
if ($('appConfirmModal')) {
    $('appConfirmModal').onclick = (e) => {
        if (e.target === $('appConfirmModal')) closeAppConfirm(false);
    };
}
document.addEventListener('keydown', (e) => {
    const modal = $('appConfirmModal');
    if (modal && modal.classList.contains('open')) {
        if (e.key === 'Escape') {
            e.preventDefault();
            closeAppConfirm(false);
        } else if (e.key === 'Enter') {
            e.preventDefault();
            closeAppConfirm(true);
        }
    }
});

// =============================================================================
// DASHBOARD CONTROLLER
// =============================================================================
let currentDashPeriod = 'month';

async function loadDashboard(period) {
    if (period) currentDashPeriod = period;
    try {
        let d = await api('/api/dashboard?period=' + encodeURIComponent(currentDashPeriod));
        if (!d) return;

        // Update period buttons
        document.querySelectorAll('#dashPeriodFilter .time-pill').forEach(b => {
            b.classList.toggle('active', b.dataset.period === currentDashPeriod);
        });
        if ($('dashPeriodTitle')) $('dashPeriodTitle').textContent = d.period_title;
        if ($('dashSalesLabel')) $('dashSalesLabel').textContent = (d.period_title + " Revenue").toUpperCase();
        if ($('dashSalesSub')) $('dashSalesSub').textContent = currentDashPeriod === 'all' ? 'All-time sales revenue' : (d.start_date + ' to ' + d.end_date);
        if ($('dashCustSub')) $('dashCustSub').textContent = currentDashPeriod === 'all' ? 'Total registered customers' : 'Active buyers in period';

        // Metrics
        $('dashSales').textContent = 'PKR ' + money(d.metrics.total_sales);
        $('dashBills').textContent = Number(d.metrics.total_bills).toLocaleString();
        $('dashCustomers').textContent = Number(d.metrics.total_customers).toLocaleString();
        $('dashProducts').textContent = Number(d.metrics.total_products).toLocaleString();

        // Enriched v1.3 Analytics: MoM Delta, Pending Alert, Tonnage KPI, Backup Health, 14-day Trend, Booker Breakdown
        if ($('dashMoMDelta') && d.month && d.prev_month) {
            let curM = d.month.sales || 0, prevM = d.prev_month.sales || 0;
            if (prevM > 0) {
                let pct = ((curM - prevM) * 100) / prevM;
                let cls = pct >= 0 ? 'up' : 'down';
                let arrow = pct >= 0 ? '▲ ' : '▼ ';
                $('dashMoMDelta').innerHTML = `<span class="delta ${cls}">${arrow}${Math.abs(pct).toFixed(1)}%</span> vs last month`;
            } else {
                $('dashMoMDelta').textContent = curM > 0 ? 'Active month sales' : '';
            }
        }
        if ($('dashPendingAlert') && d.pending_detail) {
            let pd = d.pending_detail;
            if (pd.bills > 0) {
                $('dashPendingAlert').style.display = 'flex';
                $('dashPendingTitle').textContent = `${pd.bills} Pending Undelivered Bill(s) — PKR ${money(pd.sales)}`;
                $('dashPendingText').textContent = pd.oldest ? `Oldest undelivered invoice date: ${pd.oldest}` : 'Awaiting delivery confirmation.';
            } else {
                $('dashPendingAlert').style.display = 'none';
            }
        }
        if ($('dashTonnage')) {
            if (d.tonnage) {
                let tv = d.tonnage.month_tons >= 1 ? (d.tonnage.month_tons.toFixed(2) + ' Tons') : (Number(d.tonnage.month_kg || 0).toFixed(0) + ' KG');
                $('dashTonnage').textContent = tv;
                let sub = `Today: ${Number(d.tonnage.today_kg || 0).toFixed(1)} KG`;
                if (d.tonnage.no_weight > 0) sub += ` (${d.tonnage.no_weight} SKUs missing pack)`;
                $('dashTonnageSub').textContent = sub;
            } else {
                $('dashTonnage').textContent = '—';
                $('dashTonnageSub').textContent = 'Check Pack Sizes';
            }
        }
        if ($('dashBackupHealth')) {
            if (d.last_backup && d.last_backup.at) {
                $('dashBackupHealth').innerHTML = `Last backup: <strong>${esc(String(d.last_backup.at).slice(0, 16).replace('T', ' '))}</strong> (${esc(d.last_backup.kind || 'auto')})`;
            } else {
                $('dashBackupHealth').textContent = 'Active brand SKUs';
            }
        }
        if ($('dash14DaysChart') && Array.isArray(d.days)) {
            let maxS = Math.max(...d.days.map(x => x.sales || 0), 1);
            $('dash14DaysChart').innerHTML = d.days.map((x, idx) => {
                let pct = x.sales > 0 ? Math.max(4, (x.sales * 100) / maxS) : 2;
                let isToday = idx === d.days.length - 1;
                return `<div class="dash-bar-col ${isToday ? 'today' : ''}" title="${esc(x.date)}: PKR ${money(x.sales)}">
                    <div class="dash-bar-wrap"><div class="dash-bar-fill" style="height:${pct}%"></div></div>
                    <em>${esc(x.date.slice(8))}</em>
                </div>`;
            }).join('');
        }
        if ($('dashBookerRows') && Array.isArray(d.bookers)) {
            let bTot = d.bookers.reduce((a, b) => a + (b.sales || 0), 0);
            if (d.bookers.length) {
                $('dashBookerRows').innerHTML = d.bookers.map(r => {
                    let sh = bTot > 0 ? ((r.sales * 100) / bTot).toFixed(1) : '0.0';
                    return `<tr>
                        <td><strong>${esc(r.name)}</strong></td>
                        <td class="right">${r.bills}</td>
                        <td class="right" style="color:var(--blue);font-weight:700;">${money(r.sales)}</td>
                        <td class="right">${sh}%</td>
                    </tr>`;
                }).join('');
            } else {
                $('dashBookerRows').innerHTML = '<tr><td colspan="4" class="muted">No booker activity recorded this month.</td></tr>';
            }
        }

        // Detected archive quick banner on dashboard
        if (d.detected_archives && d.detected_archives.length > 0) {
            let first = d.detected_archives[0];
            let todayTag = first.is_today ? '[TODAY] ' : '';
            $('dashArchiveBanner').style.display = 'flex';
            $('dashArchiveText').textContent = todayTag + 'Found ' + d.detected_archives.length + ' incoming ERP report(s): ' + first.name;
        } else {
            $('dashArchiveBanner').style.display = 'none';
        }

        // Recent Invoices Table (Strictly Latest ID First)
        if (d.recent_bills && d.recent_bills.length > 0) {
            $('dashRecentBillsRows').innerHTML = d.recent_bills.map(b => {
                let st = b.status || 'delivered';
                let stTag = st === 'pending' ? ' <span class="st st-pending" style="font-size:10px;padding:1px 6px;">Pending</span>'
                    : (st === 'cancelled' ? ' <span class="st st-cancelled" style="font-size:10px;padding:1px 6px;">Cancelled</span>' : '');
                return `
                <tr class="${st === 'cancelled' ? 'row-cancelled' : ''}">
                    <td><strong>${esc(b.bill_no)}</strong>${stTag}</td>
                    <td>${esc(b.bill_date)}</td>
                    <td>${esc(b.customer || 'Cash Customer')}</td>
                    <td class="right bill-amt"><strong>${money(b.grand_total)}</strong></td>
                    <td class="right">
                        <button class="view" onclick="printBill(${b.id})">Open PDF</button>
                    </td>
                </tr>
            `;
            }).join('');
        } else {
            $('dashRecentBillsRows').innerHTML = '<tr><td colspan="5" class="muted">No recent bills found.</td></tr>';
        }

        // Top Customers Leaderboard
        if (d.top_customers && d.top_customers.length > 0) {
            $('dashTopCustomersRows').innerHTML = d.top_customers.map((c, i) => `
                <tr>
                    <td>
                        <div style="font-weight:700;color:var(--navy);">${i + 1}. ${esc(c.name)}</div>
                        <small class="muted">${esc(c.address || 'Address unlisted')}</small>
                    </td>
                    <td class="right">${c.total_bills}</td>
                    <td class="right" style="color:var(--blue);font-weight:700;">${money(c.total_spent)}</td>
                </tr>
            `).join('');
        } else {
            $('dashTopCustomersRows').innerHTML = '<tr><td colspan="3" class="muted">No customers recorded.</td></tr>';
        }
    } catch (e) {
        console.error('Dashboard load error:', e);
    }
}

function initDashboardTimeFilter() {
    document.querySelectorAll('#dashPeriodFilter .time-pill').forEach(b => {
        b.onclick = () => loadDashboard(b.dataset.period);
    });
}

// =============================================================================
// INVOICING & PROGRESSIVE CUSTOMER SEARCH
// =============================================================================
let focusedCustIndex = -1;
let filteredCustList = [];
let selectedOutletId = 0;
let editingBillId = null;

async function refreshMasters() {
    products = await api('/api/products');
    brands = await api('/api/brands');
    if ($('brandOptions')) $('brandOptions').innerHTML = brands.map(b => `<option value="${esc(b)}"></option>`).join('');
    await loadCustomerSuggestions();
    await loadDistributionMasters();
}


async function loadDistributionMasters() {
    try {
        let [comps, secs, bks] = await Promise.all([
            api('/api/companies').catch(() => []),
            api('/api/sections').catch(() => []),
            api('/api/bookers').catch(() => [])
        ]);
        distCompanies = comps || [];
        distSections = secs || [];
        distBookers = bks || [];

        // 1. Populate Company Selectors & Datalist
        let validComps = distCompanies.filter(c => c && c.name);
        let compOptions = validComps.map(c => `<option value="${esc(c.name)}">${esc(c.name)}</option>`).join('');
        let compDatalist = validComps.map(c => `<option value="${esc(c.name)}"></option>`).join('');

        if ($('companyOptions')) $('companyOptions').innerHTML = compDatalist;
        if ($('invCompany')) {
            let cur = $('invCompany').value;
            $('invCompany').innerHTML = '<option value="">All companies</option>' + compOptions;
            if (cur) $('invCompany').value = cur;
        }
        if ($('newSectionCompany')) $('newSectionCompany').innerHTML = compOptions || '<option value="General">General</option>';
        if ($('editOutletCompany')) $('editOutletCompany').innerHTML = compOptions || '<option value="General">General</option>';
        if ($('oCompFilter')) {
            let current = $('oCompFilter').value || '*';
            $('oCompFilter').innerHTML = '<option value="*">All companies</option>' +
                distCompanies.map(c => `<option value="${c.name ? esc(c.name) : '__none__'}">${c.name ? esc(c.name) : '(Untagged)'}</option>`).join('');
            $('oCompFilter').value = [...$('oCompFilter').options].some(o => o.value === current) ? current : '*';
        }

        // 2. Populate Booker Selectors
        let bookerFilterOptions = distBookers.map(b => `<option value="${b.id}">${esc(b.name)}</option>`).join('');
        let bookerNameOptions = distBookers.map(b => `<option value="${esc(b.name)}">${esc(b.name)}</option>`).join('');
        if ($('invBooker')) $('invBooker').innerHTML = '<option value="">(Select Booker)</option>' + bookerNameOptions;
        if ($('editOutletBooker')) $('editOutletBooker').innerHTML = '<option value="">(Select Booker)</option>' + bookerNameOptions;
        if ($('newSectionBooker')) $('newSectionBooker').innerHTML = '<option value="">(Select Booker)</option>' + bookerFilterOptions;
        if ($('oBookerFilter')) {
            let current = $('oBookerFilter').value;
            $('oBookerFilter').innerHTML = '<option value="">All Order Bookers</option>' + bookerFilterOptions;
            $('oBookerFilter').value = current;
        }

        // 3. Populate Section Lists & Filters
        let secFilterOptions = distSections.map(s => `<option value="${s.id}">${esc(s.name + (s.company ? ' · ' + s.company : ''))}</option>`).join('');
        let secDatalist = [...new Set(distSections.map(s => s.name))].map(name => `<option value="${esc(name)}"></option>`).join('');
        if ($('invSectionList')) $('invSectionList').innerHTML = secDatalist;
        if ($('editOutletSecList')) $('editOutletSecList').innerHTML = secDatalist;
        if ($('sectionOptions')) $('sectionOptions').innerHTML = secDatalist;
        if ($('oSecFilter')) {
            let current = $('oSecFilter').value;
            $('oSecFilter').innerHTML = '<option value="">All Sections / Beats</option><option value="-1">(No Section / Unassigned)</option>' + secFilterOptions;
            $('oSecFilter').value = current;
        }

        if ($('outletsSecCount')) $('outletsSecCount').textContent = distSections.length || 0;
        if ($('outletsBookerCount')) $('outletsBookerCount').textContent = distBookers.length || 0;
        if ($('outletsCompCount')) $('outletsCompCount').textContent = distCompanies.length || 0;

        renderBookerChips();
    } catch (e) {
        console.warn('Distribution masters load error:', e);
    }
}

async function loadCustomerSuggestions() {
    try {
        customerSuggestionsList = await api('/api/customers/suggestions');
    } catch (e) {
        console.error('Customer suggestions error:', e);
    }
}

function initCustomerProgressiveSearch() {
    const input = $('customer');
    const dropdown = $('custDropdown');
    if (!input || !dropdown) return;

    function renderDropdown(items, query) {
        filteredCustList = items;
        focusedCustIndex = -1;
        if (!items.length && !query) {
            dropdown.style.display = 'none';
            return;
        }

        let html = '';
        if (items.length > 0) {
            html = items.slice(0, 15).map((c, idx) => {
                let nameHtml = esc(c.name);
                if (query) {
                    let reg = new RegExp('(' + query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi');
                    nameHtml = nameHtml.replace(reg, '<strong style="color:var(--blue);">$1</strong>');
                }
                return `
                    <div class="progressive-item" data-idx="${idx}">
                        <div class="item-title">${nameHtml}</div>
                        <div class="item-sub">
                            <span>${(c.cust_code || c.code) ? '[' + esc(c.cust_code || c.code) + '] ' : ''}${c.section ? esc(c.section) + ' • ' : ''}${esc(c.address || 'Address not listed')}</span>
                            <span>${c.company || (c.total_bills ? c.total_bills + ' bills' : '')}</span>
                        </div>
                    </div>
                `;
            }).join('');
        }

        // Option to register as new customer if typed name doesn't match an exact customer
        let exactMatch = customerSuggestionsList.some(c => c.name.toLowerCase() === query.toLowerCase());
        if (query && !exactMatch) {
            html += `
                <div class="progressive-item new-cust" data-new="${esc(query)}">
                    <div class="item-title">+ Register New Customer: "${esc(query)}"</div>
                    <div class="item-sub">Will be automatically registered upon invoice save</div>
                </div>
            `;
        }

        dropdown.innerHTML = html;
        dropdown.style.display = html ? 'block' : 'none';

        // Item click listeners
        dropdown.querySelectorAll('.progressive-item').forEach(el => {
            el.onmousedown = (e) => {
                e.preventDefault(); // prevent input blur before selection
                if (el.dataset.idx !== undefined) {
                    selectCustomer(filteredCustList[+el.dataset.idx]);
                } else if (el.dataset.new !== undefined) {
                    input.value = el.dataset.new;
                    dropdown.style.display = 'none';
                    $('address').focus();
                }
            };
        });
    }

    function ensureSelectVal(sel, val) {
        if (!sel) return;
        if (val && ![...sel.options].some(o => o.value === val)) {
            let opt = document.createElement('option');
            opt.value = val;
            opt.textContent = val;
            sel.appendChild(opt);
        }
        sel.value = val || '';
    }

    function applyInvoiceAddressWithFallback(rawAddr, rawSec) {
        const addr = String(rawAddr || '').trim();
        const sec = String(rawSec || '').trim();
        if (addr) {
            $('address').value = addr;
            addressAutoFromSection = false;
        } else if (useSectionAsAddressFallback && sec) {
            $('address').value = sec;
            addressAutoFromSection = true;
        } else {
            $('address').value = '';
            addressAutoFromSection = false;
        }
    }
    window.applyInvoiceAddressWithFallback = applyInvoiceAddressWithFallback;

    function selectCustomer(cust) {
        if (!cust) return;
        input.value = cust.name;
        selectedOutletId = (cust.id && cust.cust_code !== undefined) ? (+cust.id || 0) : 0;
        if ($('invCustCode')) $('invCustCode').value = cust.cust_code || cust.code || '';
        if ($('invSection')) $('invSection').value = cust.section || '';
        applyInvoiceAddressWithFallback(cust.address, cust.section);
        let bk = cust.booker || cust.order_booker || '';
        if ($('invBooker') && bk) ensureSelectVal($('invBooker'), bk);
        if ($('invCompany') && cust.company) ensureSelectVal($('invCompany'), cust.company);
        dropdown.style.display = 'none';
        let firstLine = document.querySelector('#lines .brand');
        if (firstLine) firstLine.focus();
    }

    let custSearchDebounce = null;
    input.addEventListener('input', () => {
        selectedOutletId = 0;
        let q = input.value.trim();
        if (!q) {
            dropdown.style.display = 'none';
            return;
        }
        clearTimeout(custSearchDebounce);
        custSearchDebounce = setTimeout(async () => {
            try {
                let comp = $('invCompany') ? $('invCompany').value.trim() : '';
                let url = '/api/outlet-search?q=' + encodeURIComponent(q) + (comp ? '&company=' + encodeURIComponent(comp) : '');
                let outlets = await api(url);
                if ((!outlets || !outlets.length) && comp) {
                    outlets = await api('/api/outlet-search?q=' + encodeURIComponent(q));
                }
                if (outlets && outlets.length) {
                    renderDropdown(outlets, q);
                    return;
                }
            } catch (err) { }
            let qLower = q.toLowerCase();
            let matches = customerSuggestionsList.filter(c =>
                c.name.toLowerCase().includes(qLower) || (c.address && c.address.toLowerCase().includes(qLower))
            );
            renderDropdown(matches, q);
        }, 120);
    });

    input.addEventListener('focus', () => {
        let q = input.value.trim();
        if (q) {
            let qLower = q.toLowerCase();
            let matches = customerSuggestionsList.filter(c =>
                c.name.toLowerCase().includes(qLower) || (c.address && c.address.toLowerCase().includes(qLower))
            );
            renderDropdown(matches, q);
        }
    });

    input.addEventListener('keydown', (e) => {
        let items = dropdown.querySelectorAll('.progressive-item');
        if (!items.length || dropdown.style.display === 'none') return;

        if (e.key === 'ArrowDown') {
            e.preventDefault();
            focusedCustIndex = (focusedCustIndex + 1) % items.length;
            updateItemFocus(items);
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            focusedCustIndex = (focusedCustIndex - 1 + items.length) % items.length;
            updateItemFocus(items);
        } else if (e.key === 'Enter' || e.key === 'Tab') {
            if (focusedCustIndex >= 0 && items[focusedCustIndex]) {
                e.preventDefault();
                let activeEl = items[focusedCustIndex];
                if (activeEl.dataset.idx !== undefined) {
                    selectCustomer(filteredCustList[+activeEl.dataset.idx]);
                } else if (activeEl.dataset.new !== undefined) {
                    input.value = activeEl.dataset.new;
                    dropdown.style.display = 'none';
                    $('address').focus();
                }
            }
        } else if (e.key === 'Escape') {
            dropdown.style.display = 'none';
        }
    });

    function updateItemFocus(items) {
        items.forEach((el, idx) => {
            el.classList.toggle('active', idx === focusedCustIndex);
            if (idx === focusedCustIndex) el.scrollIntoView({ block: 'nearest' });
        });
    }

    document.addEventListener('click', (e) => {
        if (!input.contains(e.target) && !dropdown.contains(e.target)) {
            dropdown.style.display = 'none';
        }
    });
}

async function nextBill() {
    if (editingBillId !== null) return;
    let x = await api('/api/next-bill?date=' + $('billDate').value);
    $('billNo').value = x.bill_no;
}
if ($('billDate')) $('billDate').onchange = () => { if (editingBillId === null) nextBill(); };

function setInvoiceSelectValue(sel, value) {
    if (!sel) return;
    if (value && ![...sel.options].some(o => o.value === value)) {
        let o = document.createElement('option');
        o.value = value;
        o.textContent = value;
        sel.appendChild(o);
    }
    sel.value = value || '';
}

function getInvoiceProductSearchState() {
    if (invoiceProductSearchState) return invoiceProductSearchState;
    const dropdown = document.createElement('div');
    dropdown.id = 'invoiceProductSearchDropdown';
    dropdown.className = 'invoice-product-dropdown';
    dropdown.setAttribute('role', 'listbox');
    dropdown.hidden = true;
    document.body.appendChild(dropdown);
    invoiceProductSearchState = { dropdown, input: null, row: null, mode: '', matches: [], activeIndex: -1 };

    const close = () => {
        const state = invoiceProductSearchState;
        if (!state) return;
        if (state.input) state.input.setAttribute('aria-expanded', 'false');
        state.dropdown.hidden = true;
        state.input = null;
        state.row = null;
        state.mode = '';
        state.matches = [];
        state.activeIndex = -1;
    };
    invoiceProductSearchState.close = close;
    document.addEventListener('pointerdown', event => {
        const state = invoiceProductSearchState;
        if (state && !state.dropdown.contains(event.target) && event.target !== state.input) close();
    });
    document.addEventListener('focusin', event => {
        const state = invoiceProductSearchState;
        if (state && event.target !== state.input && !state.dropdown.contains(event.target)) close();
    });
    window.addEventListener('resize', () => {
        const state = invoiceProductSearchState;
        if (state && state.input && !state.dropdown.hidden) positionInvoiceProductDropdown(state);
    });
    window.addEventListener('scroll', () => {
        const state = invoiceProductSearchState;
        if (state && state.input && !state.dropdown.hidden) positionInvoiceProductDropdown(state);
    }, true);
    dropdown.addEventListener('mousedown', event => {
        const option = event.target.closest('[data-product-index]');
        if (!option) return;
        event.preventDefault();
        const state = invoiceProductSearchState;
        const match = state && state.matches[Number(option.dataset.productIndex)];
        if (match) {
            if (state.mode === 'brand') selectInvoiceBrand(state.row, match);
            else selectInvoiceProduct(state.row, match);
        }
    });
    return invoiceProductSearchState;
}

function positionInvoiceProductDropdown(state) {
    if (!state.input || !state.input.isConnected) return state.close();
    let rect = state.input.getBoundingClientRect();
    const mainEl = document.querySelector('main');
    let spaceBelow = window.innerHeight - rect.bottom - 14;
    if (spaceBelow < 180 && mainEl && !state.adjustingScroll) {
        state.adjustingScroll = true;
        mainEl.scrollTop += Math.max(0, 210 - spaceBelow);
        rect = state.input.getBoundingClientRect();
        spaceBelow = window.innerHeight - rect.bottom - 14;
        state.adjustingScroll = false;
    }
    const preferredWidth = state.mode === 'sku' ? Math.max(rect.width, 480) : Math.max(rect.width, 360);
    const width = Math.min(preferredWidth, window.innerWidth - 24);
    const left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12));
    const maxHeight = Math.max(140, Math.min(340, spaceBelow));
    state.dropdown.style.maxHeight = `${maxHeight}px`;
    state.dropdown.style.left = `${left}px`;
    state.dropdown.style.top = `${rect.bottom + 4}px`;
    state.dropdown.style.width = `${width}px`;
}

function updateInvoiceProductActiveOption(state) {
    state.dropdown.querySelectorAll('.invoice-product-option').forEach((option, index) => {
        const active = index === state.activeIndex;
        option.classList.toggle('active', active);
        option.setAttribute('aria-selected', active ? 'true' : 'false');
        if (active) option.scrollIntoView({ block: 'nearest' });
    });
}

function selectInvoiceProduct(row, product) {
    if (!row || !row.isConnected || !product) return;
    row.querySelector('.brand').value = product.brand || '';
    row.querySelector('.brand').title = product.brand || '';
    row.querySelector('.sku').value = product.sku || '';
    row.querySelector('.sku').title = product.sku || '';
    row.dataset.pid = product.id;
    row.dataset.brand = product.brand || '';
    row.dataset.sku = product.sku || '';
    const state = invoiceProductSearchState;
    if (state) state.close();
    const ctnQty = row.querySelector('.cq'), unitQty = row.querySelector('.uq');
    row.querySelector('.cp').value = +ctnQty.value > 0 ? product.carton_price : '';
    row.querySelector('.up').value = +unitQty.value > 0 ? product.unit_price : '';
    recalc();
    row.querySelector('.cq').focus();
}

function selectInvoiceBrand(row, brandName) {
    if (!row || !row.isConnected || !brandName) return;
    const oldProduct = Boolean(row.dataset.pid);
    row.querySelector('.brand').value = brandName;
    row.querySelector('.brand').title = brandName;
    row.dataset.brand = brandName;
    delete row.dataset.pid;
    const sku = row.querySelector('.sku').value.trim().toLocaleLowerCase();
    const product = sku ? products.find(p => String(p.sku || '').toLocaleLowerCase() === sku && String(p.brand || '').toLocaleLowerCase() === brandName.toLocaleLowerCase()) : null;
    if (product) {
        row.dataset.pid = product.id;
        row.dataset.sku = product.sku;
        row.querySelector('.cp').value = +row.querySelector('.cq').value > 0 ? product.carton_price : '';
        row.querySelector('.up').value = +row.querySelector('.uq').value > 0 ? product.unit_price : '';
    } else if (oldProduct) {
        row.querySelector('.cp').value = '';
        row.querySelector('.up').value = '';
    }
    const state = invoiceProductSearchState;
    if (state) state.close();
    recalc();
    row.querySelector('.sku').focus();
}

function showInvoiceProductSuggestions(row, input) {
    const state = getInvoiceProductSearchState();
    const query = input.value.trim().toLocaleLowerCase();
    const mode = input.classList.contains('brand') ? 'brand' : 'sku';
    const optionMarkup = (product, index) => `<div class="invoice-product-option" role="option" aria-selected="false" data-product-index="${index}"><strong>${esc(product.sku || '')}</strong><span><small>Carton ${money(product.carton_price)} · Unit ${money(product.unit_price)}</small></span></div>`;
    state.input = input;
    state.row = row;
    state.mode = mode;
    state.activeIndex = -1;
    if (mode === 'brand') {
        const brandNames = [...new Map(products.map(product => [String(product.brand || '').trim().toLocaleLowerCase(), String(product.brand || '').trim()]).filter(([key, name]) => key && name)).values()];
        state.matches = brandNames.filter(name => !query || name.toLocaleLowerCase().includes(query))
            .sort((a, b) => {
                const aMatch = a.toLocaleLowerCase(), bMatch = b.toLocaleLowerCase();
                return Number(!aMatch.startsWith(query)) - Number(!bMatch.startsWith(query)) || a.localeCompare(b);
            }).slice(0, 12);
        state.dropdown.innerHTML = state.matches.length
            ? state.matches.map((name, index) => {
                const count = products.filter(p => String(p.brand || '').toLocaleLowerCase() === name.toLocaleLowerCase()).length;
                return `<div class="invoice-product-option" role="option" aria-selected="false" data-product-index="${index}"><strong>${esc(name)}</strong><span><small>${count} SKU${count === 1 ? '' : 's'}</small></span></div>`;
            }).join('')
            : '<div class="invoice-product-empty">No matching brands. Add the brand in Products &amp; Prices first.</div>';
    } else {
        const brandQuery = row.querySelector('.brand').value.trim().toLocaleLowerCase();
        const filtered = products.filter(product => {
            const productBrand = String(product.brand || '').toLocaleLowerCase();
            const productSku = String(product.sku || '').toLocaleLowerCase();
            return (!brandQuery || productBrand.includes(brandQuery)) && (!query || productSku.includes(query));
        }).sort((a, b) => {
            const aSku = String(a.sku || '').toLocaleLowerCase(), bSku = String(b.sku || '').toLocaleLowerCase();
            return Number(query && !aSku.startsWith(query)) - Number(query && !bSku.startsWith(query)) || String(a.brand).localeCompare(String(b.brand)) || String(a.sku).localeCompare(String(b.sku));
        });
        state.matches = filtered.slice(0, 12);
        const skuHint = query ? '' : `<div class="invoice-product-hint">Choose a SKU${brandQuery ? ' from this brand' : ' or select a brand first'}</div>`;
        state.dropdown.innerHTML = state.matches.length
            ? skuHint + state.matches.map(optionMarkup).join('')
            : '<div class="invoice-product-empty">No matching SKUs for this brand. Check the SKU or choose another brand.</div>';
    }
    state.dropdown.hidden = false;
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-controls', state.dropdown.id);
    input.setAttribute('aria-expanded', 'true');
    positionInvoiceProductDropdown(state);
}

function addLine(prefill = null) {
    let tr = document.createElement('tr'), n = 'p' + Date.now() + Math.random().toString(16).slice(2);
    tr.innerHTML = `
        <td class="sr"></td>
        <td><input class="brand" placeholder="Search brand" autocomplete="off" aria-label="Search product brand"></td>
        <td><input class="sku" placeholder="Search SKU description" autocomplete="off" aria-label="Search SKU description"></td>
        <td><input class="cp right" type="number" min="0" step="any" value="" title="Carton price"></td>
        <td><input class="up right" type="number" min="0" step="any" value="" title="Unit price"></td>
        <td><input class="cq" type="number" min="0" step="any" value="0"></td>
        <td><input class="uq" type="number" min="0" step="any" value="0"></td>
        <td class="amt right">0.00</td>
        <td><button class="delete">×</button></td>
    `;
    $('lines').append(tr);
    let brand = tr.querySelector('.brand'), sku = tr.querySelector('.sku'),
        cpEl = tr.querySelector('.cp'), upEl = tr.querySelector('.up'),
        cqEl = tr.querySelector('.cq'), uqEl = tr.querySelector('.uq');

    function syncPrices(force) {
        let p = products.find(x => x.id == tr.dataset.pid);
        if (!p) return;
        if ((+cqEl.value || 0) > 0) { if (force || cpEl.value === '') cpEl.value = p.carton_price; } else if (force) cpEl.value = '';
        if ((+uqEl.value || 0) > 0) { if (force || upEl.value === '') upEl.value = p.unit_price; } else if (force) upEl.value = '';
    }
    function find() {
        let sVal = sku.value.trim().toLowerCase();
        if (!sVal) return null;
        const matches = products.filter(p => String(p.sku || '').toLowerCase() === sVal);
        const brandVal = brand.value.trim().toLowerCase();
        if (brandVal) return matches.find(p => String(p.brand || '').toLowerCase() === brandVal) || null;
        return matches.length === 1 ? matches[0] : null;
    }
    function apply(preserveExistingPrices = false) {
        const hadMatchedProduct = Boolean(tr.dataset.pid);
        let p = find();
        if (p) {
            brand.value = p.brand;
            brand.title = p.brand;
            sku.value = p.sku;
            sku.title = p.sku;
            tr.dataset.pid = p.id;
            tr.dataset.brand = p.brand;
            tr.dataset.sku = p.sku;
            if (!preserveExistingPrices) syncPrices(true);
        } else {
            delete tr.dataset.pid;
            if (!preserveExistingPrices) {
                if (hadMatchedProduct) {
                    cpEl.value = '';
                    upEl.value = '';
                }
                if (sku.value.trim()) {
                    tr.dataset.brand = brand.value.trim();
                    tr.dataset.sku = sku.value.trim();
                } else {
                    delete tr.dataset.brand;
                    delete tr.dataset.sku;
                    cpEl.value = '';
                    upEl.value = '';
                }
            }
        }
        recalc();
    }
    brand.oninput = () => {
        brand.title = brand.value;
        tr.dataset.brand = brand.value.trim();
        if (sku.value) apply(false);
        else delete tr.dataset.pid;
        showInvoiceProductSuggestions(tr, brand);
    };
    sku.oninput = () => {
        sku.title = sku.value;
        let p = find();
        if (p) {
            apply(false);
        } else {
            const hadMatchedProduct = Boolean(tr.dataset.pid);
            delete tr.dataset.pid;
            tr.dataset.sku = sku.value.trim();
            tr.dataset.brand = brand.value.trim();
            if (hadMatchedProduct) { cpEl.value = ''; upEl.value = ''; }
            recalc();
        }
        showInvoiceProductSuggestions(tr, sku);
    };
    brand.onfocus = () => showInvoiceProductSuggestions(tr, brand);
    sku.onfocus = () => showInvoiceProductSuggestions(tr, sku);
    [brand, sku].forEach(input => input.onkeydown = event => {
        const state = getInvoiceProductSearchState();
        if (state.input !== input || state.dropdown.hidden) {
            if (event.key === 'ArrowDown') showInvoiceProductSuggestions(tr, input);
            return;
        }
        if (event.key === 'ArrowDown' && state.matches.length) {
            event.preventDefault();
            state.activeIndex = (state.activeIndex + 1) % state.matches.length;
            updateInvoiceProductActiveOption(state);
        } else if (event.key === 'ArrowUp' && state.matches.length) {
            event.preventDefault();
            state.activeIndex = state.activeIndex <= 0 ? state.matches.length - 1 : state.activeIndex - 1;
            updateInvoiceProductActiveOption(state);
        } else if (event.key === 'Enter') {
            event.preventDefault();
            if (state.matches.length) {
                const match = state.matches[state.activeIndex < 0 ? 0 : state.activeIndex];
                if (state.mode === 'brand') selectInvoiceBrand(tr, match);
                else selectInvoiceProduct(tr, match);
            }
        } else if (event.key === 'Escape') {
            event.preventDefault();
            state.close();
        }
    });
    sku.onchange = () => apply(false);
    sku.onblur = () => { if (sku.value) apply(true); };
    cpEl.oninput = recalc; upEl.oninput = recalc;
    cqEl.oninput = () => { syncPrices(false); recalc(); };
    uqEl.oninput = () => { syncPrices(false); recalc(); };
    [cpEl, upEl, cqEl, uqEl].forEach(input => input.addEventListener('focus', () => {
        if (input.value.trim() !== '' && Number(input.value) === 0) {
            input.value = '';
            recalc();
        }
    }));
    tr.querySelector('.delete').onclick = () => { tr.remove(); renumber(); recalc(); };

    if (prefill && typeof prefill === 'object') {
        brand.value = prefill.brand || '';
        brand.title = brand.value;
        sku.value = prefill.sku || '';
        sku.title = sku.value;
        tr.dataset.brand = prefill.brand || '';
        tr.dataset.sku = prefill.sku || '';
        let matched = find();
        if (matched) tr.dataset.pid = matched.id;
        cqEl.value = prefill.ctn_qty || 0;
        uqEl.value = prefill.unit_qty || 0;
        cpEl.value = (+prefill.ctn_qty || 0) > 0 ? (prefill.carton_price ?? '') : '';
        upEl.value = (+prefill.unit_qty || 0) > 0 ? (prefill.unit_price ?? '') : '';
    }
    renumber();
    recalc();
    return tr;
}

function renumber() {
    document.querySelectorAll('#lines tr').forEach((r, i) => r.querySelector('.sr').textContent = i + 1);
}

function recalc() {
    let total = 0;
    document.querySelectorAll('#lines tr').forEach(r => {
        let p = products.find(x => x.id == r.dataset.pid),
            hasSku = Boolean(p || (r.dataset.sku && r.dataset.sku.trim()) || (r.querySelector('.sku') && r.querySelector('.sku').value.trim())),
            cp = +r.querySelector('.cp').value || 0, up = +r.querySelector('.up').value || 0,
            cq = +r.querySelector('.cq').value || 0, uq = +r.querySelector('.uq').value || 0,
            a = hasSku ? (cp * cq + up * uq) : 0;
        r.querySelector('.amt').textContent = money(a);
        total += a;
    });
    $('grandTotal').textContent = money(total);
}

function setEditModeUI(billNo) {
    const banner = $('editBillBanner');
    const txt = $('editBillBannerText');
    const savePrintBtn = $('saveBill');
    const saveOnlyBtn = $('saveBillOnly');
    if (editingBillId !== null) {
        if (banner) banner.style.display = 'flex';
        if (txt) txt.innerHTML = `<strong>Editing Undelivered Invoice:</strong> ${esc(billNo || '')} — Modify items or details, then click Update Invoice.`;
        if (savePrintBtn) savePrintBtn.innerHTML = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="6 9 6 2 18 2 18 9"></polyline><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"></path><rect x="6" y="14" width="12" height="8"></rect></svg> Update & Print Invoice`;
        if (saveOnlyBtn) saveOnlyBtn.innerHTML = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path><polyline points="17 21 17 13 7 13 7 21"></polyline><polyline points="7 3 7 8 15 8"></polyline></svg> Update Invoice`;
    } else {
        if (banner) banner.style.display = 'none';
        if (savePrintBtn) savePrintBtn.innerHTML = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="6 9 6 2 18 2 18 9"></polyline><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"></path><rect x="6" y="14" width="12" height="8"></rect></svg> Save & Print Invoice`;
        if (saveOnlyBtn) saveOnlyBtn.innerHTML = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path><polyline points="17 21 17 13 7 13 7 21"></polyline><polyline points="7 3 7 8 15 8"></polyline></svg> Only Save`;
    }
}

async function resetInvoiceForm() {
    editingBillId = null;
    selectedOutletId = 0;
    addressAutoFromSection = false;
    setEditModeUI('');
    $('customer').value = '';
    $('address').value = '';
    $('lines').innerHTML = '';
    if ($('invCustCode')) $('invCustCode').value = '';
    if ($('invSection')) $('invSection').value = '';
    if ($('invBooker')) $('invBooker').value = '';
    if ($('billDate')) $('billDate').value = new Date().toISOString().slice(0, 10);
    addLine();
    recalc();
    await nextBill();
}

async function loadBillIntoInvoice(id, mode) {
    let d = await api('/api/bills/' + id);
    let b = d.bill;
    if (mode === 'edit' && (b.status || 'delivered') !== 'pending') {
        toast('This bill is locked and cannot be edited.');
        loadHistory();
        return;
    }
    showTab('invoice');
    selectedOutletId = 0;
    $('lines').innerHTML = '';
    $('customer').value = b.customer || '';
    $('address').value = b.address || '';
    if ($('invCustCode')) $('invCustCode').value = b.cust_code || '';
    if ($('invSection')) $('invSection').value = b.section || '';
    setInvoiceSelectValue($('invCompany'), b.company || '');
    setInvoiceSelectValue($('invBooker'), b.order_booker || '');

    let archivedSkus = [];
    for (let l of (d.lines || [])) {
        let tr = addLine(l);
        if (!tr.dataset.pid && l.sku) archivedSkus.push(l.sku);
    }
    if (!d.lines || !d.lines.length) addLine();
    recalc();

    if (mode === 'edit') {
        editingBillId = id;
        $('billDate').value = String(b.bill_date || '').slice(0, 10);
        $('billNo').value = b.bill_no;
        setEditModeUI(b.bill_no);
        if (archivedSkus.length) {
            toast('Note: Preserved custom/archived SKU pricing for: ' + archivedSkus.slice(0, 3).join(', '));
        }
    } else {
        editingBillId = null;
        setEditModeUI('');
        $('billDate').value = new Date().toISOString().slice(0, 10);
        await nextBill();
        toast('Copied ' + b.bill_no + ' into new invoice draft.');
    }
    let mainEl = document.querySelector('main');
    if (mainEl) mainEl.scrollTo({ top: 0, behavior: 'smooth' });
}

window.editBill = id => loadBillIntoInvoice(id, 'edit').catch(e => toast(e.message));
window.copyBill = id => loadBillIntoInvoice(id, 'copy').catch(e => toast(e.message));

if ($('btnCancelEditBill')) $('btnCancelEditBill').onclick = async () => {
    let ok = await showAppConfirm({
        title: 'Cancel Invoice Edit?',
        message: 'Discard unsaved edits and return to a blank new invoice form?',
        confirmText: 'Yes, Discard Edit',
        cancelText: 'Keep Editing',
        type: 'warning'
    });
    if (!ok) return;
    await resetInvoiceForm();
};

if ($('addLine')) $('addLine').onclick = () => addLine();
if ($('clearBill')) $('clearBill').onclick = async () => {
    let ok = await showAppConfirm({
        title: editingBillId !== null ? 'Cancel Edit & Clear Form?' : 'Clear Current Invoice?',
        message: editingBillId !== null
            ? 'This will discard your pending edits and reset the invoice form.'
            : 'This will reset customer information and clear all product lines on this invoice draft.',
        confirmText: 'Yes, Clear Draft',
        cancelText: 'Cancel',
        type: 'danger'
    });
    if (!ok) return;
    await resetInvoiceForm();
};

async function saveInvoice(openPdf = false) {
    let lines = [...document.querySelectorAll('#lines tr')].map(r => {
        let p = products.find(x => x.id == r.dataset.pid);
        let brandVal = p ? p.brand : (r.querySelector('.brand').value.trim() || r.dataset.brand || '');
        let skuVal = p ? p.sku : (r.querySelector('.sku').value.trim() || r.dataset.sku || '');
        if (!skuVal) return null;
        return {
            brand: brandVal,
            sku: skuVal,
            carton_price: +r.querySelector('.cp').value || 0,
            unit_price: +r.querySelector('.up').value || 0,
            ctn_qty: +r.querySelector('.cq').value || 0,
            unit_qty: +r.querySelector('.uq').value || 0
        };
    }).filter(x => x && (x.ctn_qty || x.unit_qty));

    if (!lines.length) return toast('Select a product and enter carton or unit quantity.');

    let bodyObj = {
        bill_date: $('billDate').value,
        customer: $('customer').value,
        address: $('address').value,
        cust_code: $('invCustCode') ? $('invCustCode').value.trim() : '',
        section: $('invSection') ? $('invSection').value.trim() : '',
        order_booker: $('invBooker') ? $('invBooker').value.trim() : '',
        company: $('invCompany') ? $('invCompany').value.trim() : '',
        outlet_id: selectedOutletId || 0,
        lines,
        open_pdf: Boolean(openPdf)
    };

    try {
        if (editingBillId !== null) {
            let v = await api('/api/bills/' + editingBillId, {
                method: 'PUT',
                body: JSON.stringify(bodyObj)
            });
            toast(openPdf ? ('Invoice Updated & Opened: ' + v.bill_no) : ('Invoice Updated: ' + v.bill_no));
            await resetInvoiceForm();
            syncAllDataAfterBill(v);
            showTab('history');
            return;
        }

        let v = await api('/api/bills', {
            method: 'POST',
            body: JSON.stringify(bodyObj)
        });

        if (v.is_new_customer && v.customer_name) {
            toast('New Customer Registered: ' + v.customer_name + ' | Invoice ' + (openPdf ? 'Saved & Opened: ' : 'Saved: ') + v.bill_no);
        } else {
            toast(openPdf ? ('Invoice Saved & Opened for Printing: ' + v.bill_no) : ('Invoice Saved Successfully (Pending Delivery): ' + v.bill_no));
        }

        await resetInvoiceForm();
        syncAllDataAfterBill(v);
    } catch (e) {
        toast(e.message);
    }
}

if ($('saveBillOnly')) $('saveBillOnly').onclick = () => saveInvoice(false);
if ($('saveBill')) $('saveBill').onclick = () => saveInvoice(true);

async function syncAllDataAfterBill(v) {
    try {
        loadCustomerSuggestions();
        loadBillFilterOptions();
        loadDashboard();
        loadHistory();
        loadCustomers();
        loadSummary();
        if (typeof loadTodayPanel === 'function') loadTodayPanel();
    } catch (err) {
        console.error('Sync error:', err);
    }
}

async function printBill(id) {
    try {
        let res = await api('/api/bills/' + id + '/open-pdf', { method: 'POST' });
        toast('Invoice PDF opened in default viewer');
    } catch (e) {
        toast(e.message);
    }
}

async function openDesktopFolder(type) {
    try {
        await api('/api/native/open-folder-type', {
            method: 'POST',
            body: JSON.stringify({ type: type })
        });
    } catch (e) {
        toast(e.message);
    }
}

// =============================================================================
// BILL HISTORY CONTROLLER, CASCADING FILTERS & DELIVERY WORKFLOW
// =============================================================================
let hPage = 1;
let billFilterData = { companies: [], bookers: [], sections: [] };

function _buildFilterOpts(allLabel, list) {
    return `<option value="">${allLabel}</option><option value="__none__">(Not recorded)</option>` +
        (list || []).map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
}

function _setSelectKeep(sel, html) {
    if (!sel) return;
    let cur = sel.value;
    sel.innerHTML = html;
    sel.value = [...sel.options].some(o => o.value === cur) ? cur : '';
}

function fillCascadingSections(prefix) {
    let compEl = $(prefix + 'Company');
    let secEl = $(prefix + 'Section');
    if (!compEl || !secEl) return;
    let comp = (compEl.value || '').toLowerCase();
    let names = [...new Set(
        (billFilterData.sections || [])
            .filter(s => !comp || comp === '__none__' || (s.company || '').toLowerCase() === comp)
            .map(s => s.name)
    )];
    _setSelectKeep(secEl, _buildFilterOpts('All sections', names));
}

async function loadBillFilterOptions() {
    try {
        let f = await api('/api/bill-filters');
        billFilterData = f || { companies: [], bookers: [], sections: [] };
        ['hist', 'rep'].forEach(pf => {
            _setSelectKeep($(pf + 'Company'), _buildFilterOpts('All companies', billFilterData.companies));
            _setSelectKeep($(pf + 'Booker'), _buildFilterOpts('All order bookers', billFilterData.bookers));
            fillCascadingSections(pf);
        });
    } catch (e) {
        console.warn('Bill filter options load error:', e);
    }
}

function renderStatusBadge(b) {
    let st = b.status || 'delivered';
    let lbl = st === 'pending' ? 'Pending' : (st === 'cancelled' ? 'Cancelled' : 'Delivered');
    let tip = st === 'cancelled' && b.cancel_reason ? ` title="${esc(b.cancel_reason)}"` : (st === 'delivered' && b.delivered_at ? ` title="Delivered: ${esc(b.delivered_at)}"` : '');
    return `<span class="st st-${st}"${tip}>${lbl}</span>`;
}

function renderBillRowActions(b) {
    let st = b.status || 'delivered';
    let btns = '';
    if (st === 'pending') {
        btns += `<button class="act-btn act-edit" onclick="editBill(${b.id})">Edit</button>`;
        btns += `<button class="act-btn act-deliver" onclick="deliverBill(${b.id})">Deliver</button>`;
        btns += `<button class="act-btn act-cancel" onclick="cancelBill(${b.id})">Cancel</button>`;
    }
    btns += `<button class="act-btn act-copy" onclick="copyBill(${b.id})">Copy</button>`;
    btns += `<button class="act-btn act-pdf" onclick="printBill(${b.id})">PDF</button>`;
    return `<div class="act-group">${btns}</div>`;
}

async function loadHistory() {
    let s = $('histStart').value, e = $('histEnd').value;
    if (s && e && s > e) return toast('Start date cannot be after end date.');
    let size = +$('pageSize').value || 50;
    let sort = $('histSort') ? $('histSort').value : 'date_desc';
    let p = new URLSearchParams({
        q: $('historySearch').value || '',
        sort: sort,
        limit: size,
        offset: (hPage - 1) * size
    });
    if (s) p.set('start', s);
    if (e) p.set('end', e);
    if ($('histStatus') && $('histStatus').value) p.set('status', $('histStatus').value);
    if ($('histCompany') && $('histCompany').value) p.set('company', $('histCompany').value);
    if ($('histBooker') && $('histBooker').value) p.set('booker', $('histBooker').value);
    if ($('histSection') && $('histSection').value) p.set('section', $('histSection').value);

    let rows = await api('/api/bills?' + p);
    let total = +window.lastTotal || rows.length;
    let totalAmt = Number(window.lastTotalAmount || 0);
    let pendingCount = Number(window.lastPendingCount || 0);

    if ($('pendingDeliveryBadge')) $('pendingDeliveryBadge').textContent = String(pendingCount);
    if ($('deliverAllPending')) {
        $('deliverAllPending').style.display = pendingCount > 0 ? 'inline-flex' : 'none';
        $('deliverAllPending').textContent = `Deliver All Pending (${pendingCount})`;
    }

    if (!rows.length && total > 0 && hPage > 1) { hPage = Math.max(1, Math.ceil(total / size)); return loadHistory(); }

    $('historyRows').innerHTML = rows.map(b => {
        let st = b.status || 'delivered';
        let addrSub = b.address ? `<div class="muted" style="font-size:11px;max-width:210px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${esc(b.address)}">${esc(b.address)}</div>` : '';
        return `
        <tr class="${st === 'cancelled' ? 'row-cancelled' : ''}">
            <td><input class="billcheck" type="checkbox" value="${b.id}" data-status="${esc(st)}"></td>
            <td style="white-space:nowrap;"><strong>${esc(b.bill_no)}</strong></td>
            <td style="white-space:nowrap;">${esc(String(b.bill_date || '').slice(0, 10))}</td>
            <td><strong>${esc(b.customer || '')}</strong>${addrSub}</td>
            <td>${esc(b.company || '—')}</td>
            <td>${esc(b.section || '—')}</td>
            <td>${esc(b.order_booker || '—')}</td>
            <td>${renderStatusBadge(b)}</td>
            <td class="right bill-amt" style="white-space:nowrap;"><strong>${money(b.grand_total)}</strong></td>
            <td>${renderBillRowActions(b)}</td>
        </tr>
    `;
    }).join('') || '<tr><td colspan="10" class="muted">No bills found matching filters.</td></tr>';
    updateSelected();
    updatePager(total, size, totalAmt);
}

function ids() { return [...document.querySelectorAll('.billcheck:checked')].map(x => +x.value); }
function pendingSelectedIds() {
    return [...document.querySelectorAll('.billcheck:checked')]
        .filter(x => x.dataset.status === 'pending')
        .map(x => +x.value);
}

function updateSelected() {
    let checked = [...document.querySelectorAll('.billcheck:checked')];
    let n = checked.length;
    let pCount = checked.filter(x => x.dataset.status === 'pending').length;
    if ($('selectedCount')) $('selectedCount').textContent = n + ' selected' + (pCount ? ` (${pCount} pending)` : '');
    let delBtn = $('deliverSelected');
    if (delBtn) {
        if (pCount > 0) {
            delBtn.style.display = 'inline-flex';
            delBtn.textContent = `Deliver Selected (${pCount})`;
        } else {
            delBtn.style.display = 'none';
        }
    }
    let allChecks = document.querySelectorAll('.billcheck');
    let all = allChecks.length > 0 && n === allChecks.length;
    if ($('selectAllBills')) $('selectAllBills').checked = all;
    if ($('selectAllHeader')) $('selectAllHeader').checked = all;
}

function toggle(v) {
    document.querySelectorAll('.billcheck').forEach(x => x.checked = v);
    updateSelected();
}
if ($('historyRows')) $('historyRows').addEventListener('change', e => { if (e.target.classList.contains('billcheck')) updateSelected(); });
if ($('selectAllBills')) $('selectAllBills').onchange = e => toggle(e.target.checked);
if ($('selectAllHeader')) $('selectAllHeader').onchange = e => toggle(e.target.checked);

window.deliverBill = async (id) => {
    let ok = await showAppConfirm({
        title: 'Mark Bill as Delivered?',
        message: 'Mark this invoice as Delivered?\n\nNOTE: Once delivered, the invoice is locked and can no longer be edited or cancelled.',
        confirmText: 'Yes, Mark Delivered',
        cancelText: 'Cancel',
        type: 'success'
    });
    if (!ok) return;
    try {
        await api('/api/bills/' + id + '/deliver', { method: 'POST', body: '{}' });
        toast('Invoice marked as Delivered (locked).');
        await loadHistory();
        loadDashboard();
    } catch (e) {
        toast(e.message);
    }
};

window.cancelBill = async (id) => {
    let reason = await showAppPrompt({
        title: 'Cancel Undelivered Invoice?',
        message: 'Cancelled invoices remain in history with a red CANCELLED stamp, but are excluded from all sales totals and reports.\n\nEnter cancellation reason (optional):',
        defaultValue: '',
        placeholder: 'e.g. Duplicate order, customer cancelled...',
        confirmText: 'Cancel Invoice',
        cancelText: 'Keep Bill',
        type: 'danger'
    });
    if (reason === null) return;
    try {
        await api('/api/bills/' + id + '/cancel', { method: 'POST', body: JSON.stringify({ reason }) });
        toast('Invoice cancelled & excluded from sales totals.');
        await loadHistory();
        loadDashboard();
        loadSummary();
        loadCustomers();
    } catch (e) {
        toast(e.message);
    }
};

if ($('deliverSelected')) $('deliverSelected').onclick = async () => {
    let pendIds = pendingSelectedIds();
    if (!pendIds.length) return toast('Select at least one Pending (undelivered) bill.');
    let ok = await showAppConfirm({
        title: `Deliver ${pendIds.length} Selected Invoice(s)?`,
        message: `${pendIds.length} undelivered bill(s) will be marked as Delivered.

NOTE: Delivered bills are locked and cannot be edited or cancelled afterwards.`,
        confirmText: `Deliver ${pendIds.length} Bill(s)`,
        cancelText: 'Cancel',
        type: 'success'
    });
    if (!ok) return;
    try {
        let d = await api('/api/bills/bulk-deliver', { method: 'POST', body: JSON.stringify({ ids: pendIds }) });
        toast(`Delivered ${d.delivered} invoice(s).`);
        await loadHistory();
        loadDashboard();
    } catch (e) { toast(e.message); }
};

if ($('deliverAllPending')) $('deliverAllPending').onclick = async () => {
    let f = {
        q: $('historySearch') ? $('historySearch').value.trim() : '',
        start: $('histStart') ? $('histStart').value : '',
        end: $('histEnd') ? $('histEnd').value : '',
        company: $('histCompany') ? $('histCompany').value : '',
        section: $('histSection') ? $('histSection').value : '',
        booker: $('histBooker') ? $('histBooker').value : ''
    };
    try {
        let qp = new URLSearchParams({ status: 'pending', limit: '1' });
        Object.entries(f).forEach(([k, v]) => { if (v) qp.set(k, v); });
        await api('/api/bills?' + qp);
        let matchCount = Number(window.lastTotal || 0);
        if (!matchCount) return toast('No Pending bills match the current filters.');
        let ok = await showAppConfirm({
            title: `Deliver All ${matchCount} Pending Invoice(s)?`,
            message: `This will mark all ${matchCount} Pending invoice(s) matching the current filters as Delivered.

NOTE: Delivered bills are locked from editing or cancellation.`,
            confirmText: `Yes, Deliver All (${matchCount})`,
            cancelText: 'Cancel',
            type: 'warning'
        });
        if (!ok) return;
        let res = await api('/api/bills/deliver-all', { method: 'POST', body: JSON.stringify(f) });
        toast(`Delivered ${res.delivered} pending invoice(s).`);
        await loadHistory();
        loadDashboard();
    } catch (e) { toast(e.message); }
};

if ($('downloadSelected')) $('downloadSelected').onclick = async () => {
    let selected = ids();
    if (!selected.length) return toast('Please select at least one bill.');
    if (selected.length > 500) return toast('Maximum 500 bills can be processed in one batch.');
    try {
        let res = await api('/api/bills/bulk-pdf', {
            method: 'POST',
            body: JSON.stringify({ ids: selected })
        });
        toast(selected.length + ' invoices compressed in ZIP & selected in File Explorer');
    } catch (e) { toast(e.message); }
};

if ($('printSelected')) $('printSelected').onclick = async () => {
    let selected = ids();
    if (!selected.length) return toast('Please select at least one bill.');
    if (selected.length > 500) return toast('Maximum 500 bills can be printed at once.');
    try {
        let res = await api('/api/bills/combined-pdf', {
            method: 'POST',
            body: JSON.stringify({ ids: selected })
        });
        toast(selected.length + ' invoices merged into PDF & opened in viewer');
    } catch (e) { toast(e.message); }
};

function initBillHistoryFilters() {
    document.querySelectorAll('#histFilterChips .filter-chip').forEach(btn => {
        btn.onclick = () => {
            document.querySelectorAll('#histFilterChips .filter-chip').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            let range = btn.dataset.range;
            let now = new Date();
            let pad = n => String(n).padStart(2, '0');
            let fmt = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

            if (range === 'pending') {
                $('histStart').value = '';
                $('histEnd').value = '';
                if ($('histStatus')) $('histStatus').value = 'pending';
            } else {
                if ($('histStatus') && $('histStatus').value === 'pending') $('histStatus').value = '';
                if (range === 'all') {
                    $('histStart').value = '';
                    $('histEnd').value = '';
                } else if (range === 'today') {
                    let t = fmt(now);
                    $('histStart').value = t;
                    $('histEnd').value = t;
                } else if (range === 'yesterday') {
                    let y = new Date(now);
                    y.setDate(y.getDate() - 1);
                    let yt = fmt(y);
                    $('histStart').value = yt;
                    $('histEnd').value = yt;
                } else if (range === 'week') {
                    let w = new Date(now);
                    w.setDate(w.getDate() - 6);
                    $('histStart').value = fmt(w);
                    $('histEnd').value = fmt(now);
                } else if (range === 'month') {
                    let m = new Date(now.getFullYear(), now.getMonth(), 1);
                    $('histStart').value = fmt(m);
                    $('histEnd').value = fmt(now);
                }
            }
            loadHistorySafe();
        };
    });

    let searchDebounce;
    if ($('historySearch')) {
        $('historySearch').addEventListener('input', () => {
            clearTimeout(searchDebounce);
            searchDebounce = setTimeout(() => {
                loadHistorySafe();
            }, 220);
        });
    }

    if ($('histStatus')) $('histStatus').onchange = () => {
        if ($('chipPendingDelivery')) {
            $('chipPendingDelivery').classList.toggle('active', $('histStatus').value === 'pending');
        }
        loadHistorySafe();
    };
    if ($('histCompany')) $('histCompany').onchange = () => { fillCascadingSections('hist'); loadHistorySafe(); };
    if ($('histBooker')) $('histBooker').onchange = loadHistorySafe;
    if ($('histSection')) $('histSection').onchange = loadHistorySafe;
    if ($('histSort')) $('histSort').onchange = loadHistorySafe;

    if ($('repCompany')) $('repCompany').onchange = () => { fillCascadingSections('rep'); loadCustomerReport(); };
    if ($('repBooker')) $('repBooker').onchange = loadCustomerReport;
    if ($('repSection')) $('repSection').onchange = loadCustomerReport;
    if ($('repGroup')) $('repGroup').onchange = loadCustomerReport;
}

async function loadHistorySafe() { hPage = 1; try { await loadHistory(); } catch (e) { toast(e.message); } }
if ($('searchBills')) $('searchBills').onclick = loadHistorySafe;
if ($('histStart')) $('histStart').onchange = loadHistorySafe;
if ($('histEnd')) $('histEnd').onchange = loadHistorySafe;
if ($('clearDates')) $('clearDates').onclick = () => {
    $('histStart').value = '';
    $('histEnd').value = '';
    $('historySearch').value = '';
    if ($('histStatus')) $('histStatus').value = '';
    if ($('histCompany')) $('histCompany').value = '';
    if ($('histBooker')) $('histBooker').value = '';
    fillCascadingSections('hist');
    if ($('histSection')) $('histSection').value = '';
    document.querySelectorAll('#histFilterChips .filter-chip').forEach(b => b.classList.toggle('active', b.dataset.range === 'all'));
    loadHistorySafe();
};
if ($('historySearch')) $('historySearch').onkeydown = e => { if (e.key === 'Enter') loadHistorySafe(); };

function updatePager(total, size, totalAmt) {
    let pages = Math.max(1, Math.ceil(total / size)), from = total ? (hPage - 1) * size + 1 : 0, to = Math.min(total, hPage * size),
        amtPart = totalAmt !== undefined ? ` | Total: PKR ${money(totalAmt)}` : '',
        t = `Showing ${from}-${to} of ${total} bills${amtPart} | Page ${hPage} of ${pages}`;
    ['', '2'].forEach(k => {
        if ($('pageInfo' + k)) $('pageInfo' + k).textContent = t;
        if ($('prevPage' + k)) $('prevPage' + k).disabled = hPage <= 1;
        if ($('nextPage' + k)) $('nextPage' + k).disabled = hPage >= pages;
    });
}
async function loadHistoryPage() { try { await loadHistory(); } catch (e) { toast(e.message); } }
if ($('pageSize')) $('pageSize').onchange = () => loadHistorySafe();
if ($('prevPage')) $('prevPage').onclick = $('prevPage2').onclick = () => { if (hPage > 1) { hPage--; loadHistoryPage(); } };
if ($('nextPage')) $('nextPage').onclick = $('nextPage2').onclick = () => { hPage++; loadHistoryPage(); };

// =============================================================================
// CUSTOMERS DIRECTORY CONTROLLER
// =============================================================================
let cPage = 1;
const CUST_PAGE_SIZE = 50;

async function loadCustomers() {
    let q = $('customerSearch') ? $('customerSearch').value.trim() : '';
    let sort = $('customerSort') ? $('customerSort').value : 'spent';
    let p = new URLSearchParams({ q, sort, limit: CUST_PAGE_SIZE, offset: (cPage - 1) * CUST_PAGE_SIZE });

    try {
        let rows = await api('/api/customers?' + p);
        let total = +window.lastTotal || rows.length;

        // Populate summary metric cards
        $('custTotalCount').textContent = Number(total).toLocaleString();
        if (rows.length > 0) {
            $('custTopSpender').textContent = rows[0].name;
            $('custTopSpenderAmount').textContent = 'PKR ' + money(rows[0].total_spent);
        }

        // Calculate total spend across customers
        let sumSpend = rows.reduce((acc, x) => acc + (x.total_spent || 0), 0);
        $('custTotalSpend').textContent = 'PKR ' + money(sumSpend);

        if (!rows.length) {
            $('customerRows').innerHTML = '<tr><td colspan="8" class="muted">No customers found matching search.</td></tr>';
            $('custPagerInfo').textContent = '0 customers found';
            return;
        }

        let from = (cPage - 1) * CUST_PAGE_SIZE + 1;
        let to = Math.min(total, cPage * CUST_PAGE_SIZE);
        $('custPagerInfo').textContent = `Showing ${from}-${to} of ${total} customers (Page ${cPage})`;
        if ($('custPrevPage')) $('custPrevPage').disabled = cPage <= 1;
        if ($('custNextPage')) $('custNextPage').disabled = to >= total;

        $('customerRows').innerHTML = rows.map((c, i) => `
            <tr>
                <td>${from + i}</td>
                <td><strong>${esc(c.name)}</strong></td>
                <td>${esc(c.address || '-')}</td>
                <td>${esc(c.phone || '-')}</td>
                <td class="right">${c.total_bills}</td>
                <td class="right" style="color:var(--navy);font-weight:700;">${money(c.total_spent)}</td>
                <td>${esc(c.last_bill_date || '-')}</td>
                <td class="right">
                    <button class="view" onclick="viewCustomerBills(${c.id})">History</button>
                    <button class="secondary" style="padding:6px 10px;font-size:12px;margin-left:4px;" onclick="editCustomer(${c.id})">Edit</button>
                </td>
            </tr>
        `).join('');
    } catch (e) {
        toast('Customers load failed: ' + e.message);
    }
}

if ($('btnSearchCustomers')) $('btnSearchCustomers').onclick = () => { cPage = 1; loadCustomers(); };
if ($('customerSort')) $('customerSort').onchange = () => { cPage = 1; loadCustomers(); };
if ($('customerSearch')) $('customerSearch').onkeydown = e => { if (e.key === 'Enter') { cPage = 1; loadCustomers(); } };
if ($('btnResetCustomers')) $('btnResetCustomers').onclick = () => {
    if ($('customerSearch')) $('customerSearch').value = '';
    cPage = 1; loadCustomers();
};
if ($('custPrevPage')) $('custPrevPage').onclick = () => { if (cPage > 1) { cPage--; loadCustomers(); } };
if ($('custNextPage')) $('custNextPage').onclick = () => { cPage++; loadCustomers(); };

// View Customer Bills History Modal
async function viewCustomerBills(cid) {
    try {
        let res = await api('/api/customers/' + cid);
        let cust = res.customer;
        $('modalCustTitle').textContent = cust.name + ' - Invoices';
        $('modalCustMeta').innerHTML = `
            <strong>Address:</strong> ${esc(cust.address || 'Not specified')} &nbsp;|&nbsp; 
            <strong>Phone:</strong> ${esc(cust.phone || 'Not specified')} &nbsp;|&nbsp; 
            <strong>Total Bills:</strong> ${cust.total_bills} &nbsp;|&nbsp; 
            <strong>Cumulative Spend:</strong> <strong style="color:var(--blue);">PKR ${money(cust.total_spent)}</strong>
        `;

        if (res.bills && res.bills.length > 0) {
            $('modalCustBillsRows').innerHTML = res.bills.map(b => {
                let st = (b.status || 'delivered').toLowerCase();
                let rowCls = st === 'cancelled' ? ' class="row-cancelled"' : '';
                return `
                <tr${rowCls}>
                    <td><strong>${esc(b.bill_no)}</strong> ${renderStatusBadge(b)}</td>
                    <td>${esc(b.bill_date)}</td>
                    <td class="right"><strong>${money(b.grand_total)}</strong></td>
                    <td class="right">
                        <button class="view" onclick="printBill(${b.id})">Open PDF</button>
                    </td>
                </tr>
            `;
            }).join('');
        } else {
            $('modalCustBillsRows').innerHTML = '<tr><td colspan="4" class="muted">No bills recorded for this customer.</td></tr>';
        }

        $('customerBillsModal').classList.add('open');
    } catch (e) {
        toast('Failed to load customer bills: ' + e.message);
    }
}

// Add / Edit Customer Modal
if ($('btnOpenNewCustomerModal')) $('btnOpenNewCustomerModal').onclick = () => {
    $('modalEditCustTitle').textContent = 'Add New Customer Profile';
    $('editCustId').value = '';
    $('editCustName').value = '';
    $('editCustAddress').value = '';
    $('editCustPhone').value = '';
    $('editCustNotes').value = '';
    $('customerEditModal').classList.add('open');
};

async function editCustomer(cid) {
    try {
        let res = await api('/api/customers/' + cid);
        let c = res.customer;
        $('modalEditCustTitle').textContent = 'Edit Customer Profile';
        $('editCustId').value = c.id;
        $('editCustName').value = c.name;
        $('editCustAddress').value = c.address || '';
        $('editCustPhone').value = c.phone || '';
        $('editCustNotes').value = c.notes || '';
        $('customerEditModal').classList.add('open');
    } catch (e) {
        toast(e.message);
    }
}

if ($('customerEditForm')) $('customerEditForm').onsubmit = async (e) => {
    e.preventDefault();
    let cid = $('editCustId').value;
    let payload = {
        name: $('editCustName').value.trim(),
        address: $('editCustAddress').value.trim(),
        phone: $('editCustPhone').value.trim(),
        notes: $('editCustNotes').value.trim()
    };
    try {
        if (cid) {
            await api('/api/customers/' + cid, { method: 'PUT', body: JSON.stringify(payload) });
            toast('Customer profile updated.');
        } else {
            await api('/api/customers', { method: 'POST', body: JSON.stringify(payload) });
            toast('New customer created.');
        }
        closeModal('customerEditModal');
        await loadCustomers();
        await loadCustomerSuggestions();
    } catch (x) {
        toast(x.message);
    }
};

// =============================================================================
// PRODUCTS & PRICES CONTROLLER
// =============================================================================
let productPage = 1;
let productLoadId = 0;
const PRODUCT_PAGE_SIZE = 40;

function renderProductsPage() {
    let total = products.length;
    let pages = Math.max(1, Math.ceil(total / PRODUCT_PAGE_SIZE));
    productPage = Math.min(Math.max(1, productPage), pages);
    let start = (productPage - 1) * PRODUCT_PAGE_SIZE;
    let pageRows = products.slice(start, start + PRODUCT_PAGE_SIZE);
    $('productRows').innerHTML = pageRows.length ? pageRows.map(p => {
        let packHtml = '';
        if (p.pieces && p.unit_g) {
            let wtLabel = p.unit_g >= 1000 ? ((p.unit_g / 1000) + 'kg') : (p.unit_g + 'g');
            let ctnKg = p.ctn_weight_kg != null ? p.ctn_weight_kg.toFixed(2) : ((p.pieces * p.unit_g) / 1000).toFixed(2);
            let cls = p.pack_source === 'override' ? 'pack-pill-saved' : 'pack-pill-parsed';
            let tag = p.pack_source === 'override' ? 'Saved' : 'Auto';
            packHtml = `<span class="pack-pill ${cls}" title="Click Edit to customize">${p.pieces}x${wtLabel} (${ctnKg} kg) <small style="opacity:.75;">${tag}</small></span>`;
        } else {
            let hint = p.unit_g ? ` (${p.unit_g}g unit)` : '';
            packHtml = `<button type="button" class="pack-pill pack-pill-missing" onclick="openEditProdModal(${p.id}, true)">Pack not set${hint}</button>`;
        }
        return `
        <tr data-pid="${p.id}">
            <td>${esc(p.brand)}</td>
            <td>${esc(p.sku)}</td>
            <td>${packHtml}</td>
            <td><input class="pc" type="number" step="any" value="${p.carton_price}"></td>
            <td><input class="pu" type="number" step="any" value="${p.unit_price}"></td>
            <td class="right" style="white-space:nowrap;">
                <button class="view" onclick="savePrice(${p.id},this)">Save</button>
                <button class="secondary" style="padding:4px 8px;font-size:11.5px;margin-left:4px;" onclick="openEditProdModal(${p.id})">Edit</button>
                <button class="delete" style="padding:4px 8px;font-size:11.5px;margin-left:4px;" onclick="deleteProduct(${p.id})">Delete</button>
            </td>
        </tr>`;
    }).join('') : '<tr><td colspan="6" class="muted">No matching products found.</td></tr>';

    let from = total ? start + 1 : 0;
    let to = Math.min(start + PRODUCT_PAGE_SIZE, total);
    let pager = `<span class="muted">Showing ${from}-${to} of ${total} products</span>` +
        `<button class="secondary" type="button" data-product-page="-1" ${productPage <= 1 ? 'disabled' : ''}>Previous</button>` +
        `<span class="muted">Page ${productPage} of ${pages}</span>` +
        `<button class="secondary" type="button" data-product-page="1" ${productPage >= pages ? 'disabled' : ''}>Next</button>`;
    ['productPgTop', 'productPgBot'].forEach(id => { if ($(id)) $(id).innerHTML = pager; });
}

async function loadProducts() {
    let loadId = ++productLoadId;
    let rows = await api('/api/products?q=' + encodeURIComponent($('productSearch').value || ''));
    if (loadId !== productLoadId) return;
    products = rows;
    productPage = 1;
    renderProductsPage();
}

['productPgTop', 'productPgBot'].forEach(id => {
    if ($(id)) $(id).onclick = e => {
        let btn = e.target.closest('[data-product-page]');
        if (!btn || btn.disabled) return;
        productPage += Number(btn.getAttribute('data-product-page'));
        renderProductsPage();
    };
});
async function savePrice(id, btn) {
    let r = btn.closest('tr');
    try {
        let cp = +r.querySelector('.pc').value, up = +r.querySelector('.pu').value;
        await api('/api/products/' + id, { method: 'PUT', body: JSON.stringify({ carton_price: cp, unit_price: up }) });
        let p = products.find(x => x.id === id);
        if (p) { p.carton_price = cp; p.unit_price = up; }
        toast('Master price updated for future invoices');
    } catch (e) { toast(e.message); }
}
if ($('searchProducts')) $('searchProducts').onclick = loadProducts;
if ($('productSearch')) $('productSearch').onkeydown = e => { if (e.key === 'Enter') loadProducts(); };

if ($('brandForm')) $('brandForm').onsubmit = async e => {
    e.preventDefault();
    try {
        await api('/api/brands', { method: 'POST', body: JSON.stringify({ name: $('newBrand').value }) });
        $('newBrand').value = ''; await refreshMasters(); if (typeof loadDelBrands === 'function') loadDelBrands(); toast('Brand added');
    } catch (x) { toast(x.message); }
};

if ($('skuForm')) $('skuForm').onsubmit = async e => {
    e.preventDefault();
    try {
        await api('/api/products', {
            method: 'POST', body: JSON.stringify({
                brand: $('skuBrand').value, sku: $('newSku').value,
                carton_price: +$('newCtnPrice').value || 0, unit_price: +$('newUnitPrice').value || 0
            })
        });
        $('newSku').value = ''; $('newCtnPrice').value = '0'; $('newUnitPrice').value = '0';
        await refreshMasters(); await loadProducts(); toast('New SKU/product added');
    } catch (x) { toast(x.message); }
};

// =============================================================================
// REPORTS CONTROLLER
// =============================================================================
async function loadSummary() {
    let s = await api('/api/summary');
    if ($('metricBills')) $('metricBills').textContent = Number(s.bills).toLocaleString();
    if ($('metricSales')) $('metricSales').textContent = money(s.sales);
    if ($('metricCustomers')) $('metricCustomers').textContent = Number(s.customers).toLocaleString();
}

let custReport = null;
const REP_GROUP_LABELS = {
    customer: 'Customer Name',
    company: 'Company',
    booker: 'Order Booker',
    section: 'Section / Beat'
};
const REP_GROUP_PLURALS = {
    customer: 'customers',
    company: 'companies',
    booker: 'order bookers',
    section: 'sections'
};

async function loadCustomerReport(notify = false) {
    let s = $('repStart') ? $('repStart').value : '', e = $('repEnd') ? $('repEnd').value : '';
    if (s && e && s > e) return toast('Start date cannot be after end date.');
    let group = $('repGroup') ? $('repGroup').value : 'customer';
    let p = new URLSearchParams({ group });
    if (s) p.set('start', s);
    if (e) p.set('end', e);
    let q = $('repCustomer') ? $('repCustomer').value.trim() : '';
    if (q) p.set('q', q);
    if ($('repCompany') && $('repCompany').value) p.set('company', $('repCompany').value);
    if ($('repBooker') && $('repBooker').value) p.set('booker', $('repBooker').value);
    if ($('repSection') && $('repSection').value) p.set('section', $('repSection').value);

    if ($('repGroupColHeader')) $('repGroupColHeader').textContent = REP_GROUP_LABELS[group] || 'Customer Name';

    const btn = $('showCustReport');
    const tbody = $('custReportRows');
    const summaryEl = $('repStatusSummary');
    if (btn) { btn.disabled = true; btn.textContent = 'Generating...'; }
    if (tbody) tbody.classList.add('is-loading-table');
    if (summaryEl && notify) {
        summaryEl.style.display = 'flex';
        summaryEl.innerHTML = '<span class="muted">Generating report...</span>';
    }

    try {
        let d = await api('/api/reports/customer-sales?' + p);
        custReport = d;
        if (tbody) {
            tbody.innerHTML = d.rows.map((x, i) => `
                <tr>
                    <td>${i + 1}</td>
                    <td>${esc(x.customer)}</td>
                    <td class="right">${x.bills}</td>
                    <td class="right">${money(x.total_sales)}</td>
                    <td class="right">${x.share_pct}%</td>
                    <td>${esc(x.last_bill_date)}</td>
                </tr>
            `).join('') || '<tr><td colspan="6" class="muted">No records found for this filter.</td></tr>';
        }
        let plural = REP_GROUP_PLURALS[group] || 'items';
        if ($('custReportFoot')) {
            $('custReportFoot').innerHTML = d.rows.length ? `<tr><th colspan="2">Total (${d.customers} ${plural})</th><th class="right">${d.bills}</th><th class="right">${money(d.grand_total)}</th><th colspan="2"></th></tr>` : '';
        }
        if (summaryEl) {
            summaryEl.style.display = 'flex';
            summaryEl.innerHTML = d.rows.length
                ? `<span>Showing <b>${Number(d.customers).toLocaleString()}</b> ${esc(plural)} · <b>${Number(d.bills).toLocaleString()}</b> bills</span><span>Total Sales: <b>${money(d.grand_total)}</b></span>`
                : '<span class="muted">No records match the current filters.</span>';
        }
        if (notify) {
            toast(d.rows.length
                ? `Report generated: ${Number(d.customers).toLocaleString()} ${plural} · ${money(d.grand_total)}`
                : 'No records matched the selected filters.');
        }
    } catch (x) {
        toast(x.message);
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Generate Report'; }
        if (tbody) tbody.classList.remove('is-loading-table');
    }
}

async function exportCustomerSalesCsv() {
    let payload = {
        start: $('repStart').value,
        end: $('repEnd').value,
        q: $('repCustomer').value.trim(),
        group: $('repGroup') ? $('repGroup').value : 'customer',
        company: $('repCompany') ? $('repCompany').value : '',
        booker: $('repBooker') ? $('repBooker').value : '',
        section: $('repSection') ? $('repSection').value : ''
    };
    try {
        toast('Exporting sales report to Excel...');
        let res = await api('/api/reports/export-csv', {
            method: 'POST',
            body: JSON.stringify(payload)
        });
        toast('Report exported & opened in Excel: ' + res.file_path.split('\\').pop());
    } catch (err) {
        toast('Export error: ' + err.message);
    }
}

if ($('showCustReport')) $('showCustReport').onclick = () => loadCustomerReport(true);
if ($('clearRep')) $('clearRep').onclick = () => {
    $('repStart').value = '';
    $('repEnd').value = '';
    $('repCustomer').value = '';
    if ($('repGroup')) $('repGroup').value = 'customer';
    if ($('repCompany')) $('repCompany').value = '';
    if ($('repBooker')) $('repBooker').value = '';
    fillCascadingSections('rep');
    if ($('repSection')) $('repSection').value = '';
    loadCustomerReport(true);
};
if ($('csvCustReport')) $('csvCustReport').onclick = exportCustomerSalesCsv;
['repCustomer', 'repStart', 'repEnd'].forEach(id => {
    if ($(id)) $(id).onkeydown = e => { if (e.key === 'Enter') loadCustomerReport(true); };
});

// =============================================================================
// SALESMAN RECOVERY FORMATOR MODULE
// =============================================================================
let detectedArchive = null;
let detectedArchivesList = [];

async function loadRecoveryTab() {
    await refreshRecoveryConfig();
    await checkDetectedArchives();
    await loadRecentRecoveryReports();
}

async function refreshRecoveryConfig() {
    try {
        let cfg = await api('/api/recovery/config');
        if (cfg) {
            if ($('recFontFamily')) $('recFontFamily').value = cfg.font_family || 'Jameel Noori Nastaleeq';
            if ($('recFontSize')) $('recFontSize').value = String(cfg.font_size || 12);
            if ($('recPaperSize')) $('recPaperSize').value = cfg.paper_size || 'A4';
            if ($('recFitToPage')) $('recFitToPage').checked = cfg.fit_to_page !== false;
            if ($('recOrganizeByDate')) $('recOrganizeByDate').checked = cfg.organize_by_date !== false;
            if ($('recSaveDirText')) $('recSaveDirText').textContent = cfg.base_save_dir || 'Documents/Recovery';
        }
    } catch (e) {
        console.error(e);
    }
}

async function saveRecoveryConfig() {
    try {
        let payload = {
            font_family: $('recFontFamily').value.trim(),
            font_size: parseInt($('recFontSize').value) || 12,
            paper_size: $('recPaperSize').value,
            fit_to_page: $('recFitToPage').checked,
            organize_by_date: $('recOrganizeByDate').checked
        };
        await api('/api/recovery/config', { method: 'POST', body: JSON.stringify(payload) });
        toast('Recovery settings saved.');
    } catch (e) {
        console.error(e);
        toast('Failed to save recovery settings: ' + e.message);
    }
}

function updateDetectedBannerDisplay(item) {
    detectedArchive = item || null;
    if (!item) {
        if ($('detectedArchiveCard')) $('detectedArchiveCard').style.display = 'none';
        return;
    }
    let kindLabel = item.kind === 'xlsx' ? 'Excel Report' : (item.kind === 'folder' ? 'Folder' : 'ZIP Archive');
    if ($('detectedTodayBadge')) $('detectedTodayBadge').style.display = item.is_today ? 'inline-block' : 'none';
    if ($('detectedArchiveHeading')) {
        $('detectedArchiveHeading').textContent = item.is_today
            ? `Today's Incoming ERP ${kindLabel} Detected`
            : `Incoming ERP ${kindLabel} Detected`;
    }
    if ($('detectedArchiveText')) {
        $('detectedArchiveText').textContent = `${item.name} · ${kindLabel} (${item.reports_count} Report(s), ${item.size_kb} KB · ${item.mtime})`;
    }
}

async function checkDetectedArchives() {
    try {
        let list = await api('/api/recovery/detected');
        detectedArchivesList = Array.isArray(list) ? list : [];
        if (detectedArchivesList.length > 0) {
            $('detectedArchiveCard').style.display = 'flex';
            updateDetectedBannerDisplay(detectedArchivesList[0]);

            let sel = $('detectedArchiveSelect');
            if (sel) {
                if (detectedArchivesList.length > 1) {
                    sel.innerHTML = detectedArchivesList.map((item, idx) => {
                        let tag = item.is_today ? '[TODAY] ' : '';
                        let k = item.kind === 'xlsx' ? 'Excel' : (item.kind === 'folder' ? 'Folder' : 'ZIP');
                        return `<option value="${idx}">${esc(tag + item.name)} (${k}, ${item.reports_count} rpt)</option>`;
                    }).join('');
                    sel.style.display = 'block';
                    sel.onchange = () => updateDetectedBannerDisplay(detectedArchivesList[+sel.value] || detectedArchivesList[0]);
                } else {
                    sel.style.display = 'none';
                }
            }

            let todayItems = detectedArchivesList.filter(x => x.is_today);
            if ($('btnFormatAllToday')) {
                if (todayItems.length > 1) {
                    $('btnFormatAllToday').style.display = 'inline-flex';
                    $('btnFormatAllToday').textContent = `Format All Today (${todayItems.length})`;
                } else {
                    $('btnFormatAllToday').style.display = 'none';
                }
            }
        } else {
            detectedArchive = null;
            $('detectedArchiveCard').style.display = 'none';
        }
    } catch (e) {
        detectedArchive = null;
        if ($('detectedArchiveCard')) $('detectedArchiveCard').style.display = 'none';
    }
}

async function loadRecentRecoveryReports() {
    try {
        let rows = await api('/api/recovery/history');
        if (rows && rows.length > 0) {
            $('recReportsRows').innerHTML = rows.map((r, i) => `
                <tr>
                    <td>${i + 1}</td>
                    <td><strong>${esc(r.name)}</strong></td>
                    <td>${r.size_kb} KB</td>
                    <td>${r.mtime}</td>
                    <td class="right" style="white-space:nowrap;">
                        <button class="view" onclick="openFile('${encodeURIComponent(r.path)}')">Open Excel</button>
                        <button class="btn-purple" style="padding:5px 10px;font-size:11.5px;margin-left:4px;display:inline-flex;align-items:center;gap:4px;" onclick="openReportInAutoPilot('${encodeURIComponent(r.path)}')"><svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>AutoPilot</button>
                        <button class="secondary" style="padding:5px 10px;font-size:11.5px;margin-left:4px;" onclick="openFolder()">Folder</button>
                    </td>
                </tr>
            `).join('');
        } else {
            $('recReportsRows').innerHTML = '<tr><td colspan="5" class="muted">No recovery reports generated yet today.</td></tr>';
        }
    } catch (e) {
        $('recReportsRows').innerHTML = '<tr><td colspan="5" class="muted">Failed to load reports.</td></tr>';
    }
}

async function formatDetected() {
    if (!detectedArchive) return toast('No detected file selected');
    try {
        toast('Formatting detected file: ' + detectedArchive.name + '...');
        let res = await api('/api/recovery/format-detected', {
            method: 'POST',
            body: JSON.stringify({ path: detectedArchive.path })
        });
        if (res && (res.ok || res.success)) {
            let cnt = res.formatted_count || res.success_count || 1;
            toast('Success! Formatted ' + cnt + ' recovery report(s).');
            await loadRecoveryTab();
        } else {
            toast('Error: ' + ((res && (res.detail || res.error)) || 'Formatting failed.'));
        }
    } catch (e) {
        toast('Error: ' + e.message);
    }
}

async function formatAllTodayDetected() {
    let todayPaths = detectedArchivesList.filter(x => x.is_today).map(x => x.path);
    if (!todayPaths.length) return toast('No files detected for today.');
    try {
        toast(`Formatting all ${todayPaths.length} file(s) from today...`);
        let res = await api('/api/recovery/format-all-today', {
            method: 'POST',
            body: JSON.stringify({ paths: todayPaths })
        });
        if (res && (res.ok || res.success)) {
            let cnt = res.formatted_count || res.success_count || 0;
            toast(`Success! Formatted ${cnt} recovery report(s) from today.`);
            await loadRecoveryTab();
        } else {
            toast('Error: ' + ((res && (res.detail || res.error)) || 'Batch formatting failed.'));
        }
    } catch (e) {
        toast('Error: ' + e.message);
    }
}

async function pickSingleReport() {
    try {
        toast('Opening file selector...');
        let res = await api('/api/recovery/pick-file', { method: 'POST' });
        if (res && res.success) {
            toast('✅ Successfully formatted: ' + res.filename);
            await loadRecoveryTab();
        } else if (res && res.cancelled) {
            // cancelled
        } else if (res && res.error) {
            toast('Error: ' + res.error);
        }
    } catch (e) {
        toast(e.message);
    }
}

async function pickZipArchive() {
    try {
        toast('Opening ZIP archive selector...');
        let res = await api('/api/recovery/pick-zip', { method: 'POST' });
        if (res && res.success) {
            toast('✅ Archive formatted: ' + res.success_count + ' section report(s) generated!');
            await loadRecoveryTab();
        } else if (res && res.cancelled) {
            // cancelled
        } else if (res && res.error) {
            toast('Error: ' + res.error);
        }
    } catch (e) {
        toast(e.message);
    }
}

async function pickBatchFolder() {
    try {
        toast('Opening folder selector...');
        let res = await api('/api/recovery/pick-folder', { method: 'POST' });
        if (res && res.success) {
            toast('✅ Batch completed: ' + res.success_count + ' report(s) formatted!');
            await loadRecoveryTab();
        } else if (res && res.cancelled) {
            // cancelled
        } else if (res && res.error) {
            toast('Error: ' + res.error);
        }
    } catch (e) {
        toast(e.message);
    }
}

async function openFolder() {
    try {
        await api('/api/recovery/open-folder', { method: 'POST' });
    } catch (e) {
        toast(e.message);
    }
}

async function openFile(encPath) {
    try {
        await api('/api/recovery/open-file?path=' + encPath, { method: 'POST' });
    } catch (e) {
        toast(e.message);
    }
}

async function changeSaveDir() {
    try {
        let res = await api('/api/recovery/change-dir', { method: 'POST' });
        if (res && res.new_dir) {
            if ($('recSaveDirText')) $('recSaveDirText').textContent = res.new_dir;
            toast('Updated recovery destination folder.');
            await loadRecoveryTab();
        }
    } catch (e) {
        toast(e.message);
    }
}

// Bind Recovery Event Listeners
if ($('btnFormatDetected')) $('btnFormatDetected').onclick = formatDetected;
if ($('btnFormatAllToday')) $('btnFormatAllToday').onclick = formatAllTodayDetected;
if ($('btnPickSingle')) {
    $('btnPickSingle').onclick = () => {
        if ($('recFileInput')) {
            $('recFileInput').accept = '.xlsx,.xls';
            $('recFileInput').click();
        } else {
            pickSingleReport();
        }
    };
}
if ($('btnPickZip')) {
    $('btnPickZip').onclick = () => {
        if ($('recFileInput')) {
            $('recFileInput').accept = '.zip';
            $('recFileInput').click();
        } else {
            pickZipArchive();
        }
    };
}
if ($('btnPickBatchFolder')) $('btnPickBatchFolder').onclick = pickBatchFolder;
if ($('btnOpenRecoveryFolder')) $('btnOpenRecoveryFolder').onclick = openFolder;
if ($('btnRefreshRecReports')) $('btnRefreshRecReports').onclick = loadRecentRecoveryReports;
if ($('btnChangeSaveDir')) $('btnChangeSaveDir').onclick = changeSaveDir;

if ($('recFontFamily')) $('recFontFamily').onchange = saveRecoveryConfig;
if ($('recFontSize')) $('recFontSize').onchange = saveRecoveryConfig;
if ($('recPaperSize')) $('recPaperSize').onchange = saveRecoveryConfig;
if ($('recFitToPage')) $('recFitToPage').onchange = saveRecoveryConfig;
if ($('recOrganizeByDate')) $('recOrganizeByDate').onchange = saveRecoveryConfig;
if ($('btnResetPrefs')) $('btnResetPrefs').onclick = async () => {
    let ok = await showAppConfirm({
        title: 'Reset Recovery Defaults?',
        message: 'Reset font family, size, paper margins, and date folders to original factory defaults?',
        confirmText: 'Yes, Reset',
        cancelText: 'Cancel',
        type: 'warning'
    });
    if (!ok) return;
    await api('/api/recovery/config-reset', { method: 'POST' });
    await refreshRecoveryConfig();
    toast('Preferences reset to defaults.');
};

// =============================================================================
// SETTINGS CONTROLLER
// =============================================================================
let currentActiveTemplate = 'modern';

function setActiveTemplateCard(tpl) {
    currentActiveTemplate = tpl || 'modern';
    document.querySelectorAll('.template-card').forEach(c => {
        if (c.dataset.template === currentActiveTemplate) {
            c.classList.add('active');
        } else {
            c.classList.remove('active');
        }
    });
}

async function loadSettings() {
    try {
        let s = await api('/api/settings');
        if (!s) return;

        if (s.appearance) {
            const appearance = syncAppearanceControls(s.appearance);
            applyAppearance(appearance, true);
        }

        // Business settings
        if (s.business) {
            if ($('setBizName')) $('setBizName').value = s.business.business_name || 'Waseem Traders Tanda';
            if ($('setBizSubtitle')) $('setBizSubtitle').value = s.business.business_subtitle || 'Wholesale & Distribution';
            if ($('setBizPhone')) $('setBizPhone').value = s.business.business_phone || '';
            if ($('setBizAddress')) $('setBizAddress').value = s.business.business_address || 'Tanda, Gujrat';
            if ($('setInvoiceFooter')) $('setInvoiceFooter').value = s.business.invoice_footer || 'Thank you for your business!';

            // Sync with sidebar title
            if ($('sideBrandTitle')) $('sideBrandTitle').textContent = s.business.business_name || 'WT Tools';
            if ($('sideBrandSubtitle')) $('sideBrandSubtitle').textContent = (s.business.business_subtitle || 'BUSINESS SUITE').toUpperCase();
            if ($('headerSubtitle')) $('headerSubtitle').textContent = (s.business.business_name || 'WASEEM TRADERS TANDA').toUpperCase();

            // Active Invoice Template
            let activeTpl = s.business.invoice_template ? s.business.invoice_template.toLowerCase() : 'modern';
            setActiveTemplateCard(activeTpl);

            // Thermal Roll Paper Settings
            let rollW = s.business.thermal_roll_width_mm || String(s.thermal_roll_width_mm || 80);
            let topM = s.business.thermal_top_margin_mm !== undefined ? s.business.thermal_top_margin_mm : String(s.thermal_top_margin_mm || 0);
            if ($('setThermalRollCustomMm')) $('setThermalRollCustomMm').value = rollW;
            if ($('setThermalTopMarginMm')) $('setThermalTopMarginMm').value = topM;
            if ($('setThermalRollPreset')) {
                let presets = ['58', '72', '80', '110'];
                $('setThermalRollPreset').value = presets.includes(String(Math.round(Number(rollW)))) ? String(Math.round(Number(rollW))) : 'custom';
            }

            // Retention settings
            if ($('setRetentionPolicy')) $('setRetentionPolicy').value = String(s.business.bill_retention_period ?? '0');
            if ($('setAutoCleanOnStartup')) $('setAutoCleanOnStartup').checked = (s.business.auto_clean_on_startup === 'true');
        }

        // Urdu toggle, App Top Header toggle, Advanced settings & Master storage dir

        if ($('setShowUrdu')) $('setShowUrdu').checked = Boolean(s.show_urdu);

        const showInvHdr = s.show_invoice_header !== false && !(s.business && s.business.show_invoice_header === 'false');

        if ($('setShowInvoiceHeader')) $('setShowInvoiceHeader').checked = showInvHdr;

        const showHdr = s.show_app_header !== false && !(s.business && s.business.show_app_header === 'false');

        applyAppHeaderVisibility(showHdr, true);
        const fb = s.section_as_address_fallback !== false && !(s.business && s.business.section_as_address_fallback === 'false');
        useSectionAsAddressFallback = fb;
        try { localStorage.setItem('wtSectionAsAddrFallback', String(fb)); } catch (_) { }
        if ($('setSectionAsAddressFallback')) $('setSectionAsAddressFallback').checked = fb;
        if ($('advAppVersion') && s.app_version) $('advAppVersion').textContent = 'v' + s.app_version;
        if ($('setMasterStorageDir')) $('setMasterStorageDir').textContent = s.storage_dir || s.db_path || 'Default Desktop Storage';

        // Database maintenance status
        if ($('setDbPath')) $('setDbPath').textContent = s.db_path;
        if ($('setDbSize')) $('setDbSize').textContent = s.db_size_mb + ' MB';
        if ($('setDbBills')) $('setDbBills').textContent = Number(s.bills_count).toLocaleString();
        if ($('setDbCustomers')) $('setDbCustomers').textContent = Number(s.customers_count).toLocaleString();

        // Sync recovery defaults
        await refreshRecoveryConfig();
    } catch (e) {
        console.error('Settings load error:', e);
    }
}

// Template card selection listener
document.querySelectorAll('.template-card').forEach(card => {
    card.onclick = async () => {
        let tpl = card.dataset.template;
        if (!tpl) return;
        if (tpl === currentActiveTemplate) {
            toast(`"${tpl.toUpperCase()}" template is already active.`);
            return;
        }
        setActiveTemplateCard(tpl);
        try {
            let payload = {
                business: {
                    invoice_template: tpl
                }
            };
            await api('/api/settings', { method: 'POST', body: JSON.stringify(payload) });
            let labelMap = {
                modern: 'Modern Enterprise',
                legacy: 'Legacy Classic (MENUAL BILLER)',
                hybrid: 'Hybrid Executive',
                thermal: 'Thermal POS Roll'
            };
            toast(`Invoice template switched to "${labelMap[tpl] || tpl}".`);
        } catch (e) {
            toast('Failed to update template: ' + e.message);
        }
    };
});

// Thermal Roll Paper Settings Auto-Save & Preview
async function saveThermalRollSettings() {
    let wEl = $('setThermalRollCustomMm');
    let tEl = $('setThermalTopMarginMm');
    let pEl = $('setThermalRollPreset');
    let w = Math.max(45, Math.min(120, Number(wEl ? wEl.value : 80) || 80));
    let t = Math.max(0, Math.min(15, Number(tEl ? tEl.value : 0) || 0));
    if (wEl) wEl.value = w;
    if (tEl) tEl.value = t;
    if (pEl) {
        let presets = ['58', '72', '80', '110'];
        pEl.value = presets.includes(String(Math.round(w))) && Math.abs(w - Math.round(w)) < 0.01 ? String(Math.round(w)) : 'custom';
    }
    try {
        await api('/api/settings', {
            method: 'POST',
            body: JSON.stringify({
                business: {
                    thermal_roll_width_mm: String(w),
                    thermal_top_margin_mm: String(t)
                }
            })
        });
        toast(`Thermal roll saved: ${w}mm width, ${t}mm top margin.`);
    } catch (e) {
        toast('Failed to save thermal settings: ' + e.message);
    }
}

if ($('setThermalRollPreset')) {
    $('setThermalRollPreset').onchange = () => {
        let val = $('setThermalRollPreset').value;
        if (val !== 'custom' && $('setThermalRollCustomMm')) {
            $('setThermalRollCustomMm').value = val;
            saveThermalRollSettings();
        } else if ($('setThermalRollCustomMm')) {
            $('setThermalRollCustomMm').focus();
        }
    };
}
if ($('setThermalRollCustomMm')) $('setThermalRollCustomMm').onchange = saveThermalRollSettings;
if ($('setThermalTopMarginMm')) $('setThermalTopMarginMm').onchange = saveThermalRollSettings;

if ($('btnPreviewThermalRoll')) $('btnPreviewThermalRoll').onclick = async () => {
    let w = Math.max(45, Math.min(120, Number($('setThermalRollCustomMm') ? $('setThermalRollCustomMm').value : 80) || 80));
    let t = Math.max(0, Math.min(15, Number($('setThermalTopMarginMm') ? $('setThermalTopMarginMm').value : 0) || 0));
    try {
        toast(`Generating ${w}mm Thermal Roll preview (top margin ${t}mm)...`);
        let showHdr = $('setShowInvoiceHeader') ? ($('setShowInvoiceHeader').checked ? 'true' : 'false') : 'true';

        let res = await api(`/api/settings/invoice-template-preview?template=thermal&roll_mm=${encodeURIComponent(w)}&top_margin_mm=${encodeURIComponent(t)}&show_header=${showHdr}`);
        if (res && res.ok) {
            toast(`Thermal roll preview opened (${w}mm): ${res.file_path.split('\\').pop()}`);
        } else {
            toast('Preview failed.');
        }
    } catch (e) {
        toast('Preview error: ' + e.message);
    }
};

// Preview Active Template PDF button
if ($('btnPreviewActiveTemplate')) $('btnPreviewActiveTemplate').onclick = async () => {
    try {
        toast(`Generating sample invoice preview for ${currentActiveTemplate.toUpperCase()} layout...`);
        let extra = '';
        if (currentActiveTemplate === 'thermal') {
            let w = Math.max(45, Math.min(120, Number($('setThermalRollCustomMm') ? $('setThermalRollCustomMm').value : 80) || 80));
            let t = Math.max(0, Math.min(15, Number($('setThermalTopMarginMm') ? $('setThermalTopMarginMm').value : 0) || 0));
            extra = `&roll_mm=${encodeURIComponent(w)}&top_margin_mm=${encodeURIComponent(t)}`;
        }
        let showHdr = $('setShowInvoiceHeader') ? ($('setShowInvoiceHeader').checked ? 'true' : 'false') : 'true';

        let res = await api(`/api/settings/invoice-template-preview?template=${encodeURIComponent(currentActiveTemplate)}${extra}&show_header=${showHdr}`);
        if (res && res.ok) {
            toast(`Sample preview opened! Saved to: ${res.file_path.split('\\').pop()}`);
        } else {
            toast('Failed to generate preview: ' + (res.error || 'Unknown error'));
        }
    } catch (e) {
        toast('Preview error: ' + e.message);
    }
};

if ($('btnSaveBusinessSettings')) $('btnSaveBusinessSettings').onclick = async () => {
    try {
        let payload = {
            business: {
                business_name: $('setBizName').value.trim(),
                business_subtitle: $('setBizSubtitle').value.trim(),
                business_phone: $('setBizPhone').value.trim(),
                business_address: $('setBizAddress').value.trim(),
                invoice_footer: $('setInvoiceFooter').value.trim(),
                invoice_template: currentActiveTemplate
            }
        };
        await api('/api/settings', { method: 'POST', body: JSON.stringify(payload) });
        toast('Business profile updated successfully.');
        await loadSettings();
    } catch (e) {
        toast('Failed to save settings: ' + e.message);
    }
};

if ($('btnSaveRetentionSettings')) $('btnSaveRetentionSettings').onclick = async () => {
    try {
        let payload = {
            retention: {
                bill_retention_period: $('setRetentionPolicy').value,
                auto_clean_on_startup: $('setAutoCleanOnStartup').checked ? 'true' : 'false'
            }
        };
        await api('/api/settings', { method: 'POST', body: JSON.stringify(payload) });
        toast('Data retention policy saved.');
        await loadSettings();
    } catch (e) {
        toast('Failed to save retention policy: ' + e.message);
    }
};

if ($('btnPurgeOldBillsNow')) $('btnPurgeOldBillsNow').onclick = async () => {
    let months = Number($('setRetentionPolicy').value || 0);
    if (months === 0) return toast('Retention policy is set to "Keep all bills". Change policy to clean up.');
    try {
        // Dry run preview
        let preview = await api('/api/settings/cleanup-bills', {
            method: 'POST',
            body: JSON.stringify({ months: months, dry_run: true })
        });
        if (!preview.count) {
            return toast(`No bills found older than ${months} month(s) (Cutoff: ${preview.cutoff_date}).`);
        }
        let conf = await showAppConfirm({
            title: 'Purge Old Invoices?',
            message: `Found ${preview.count} bills older than ${preview.cutoff_date} (Total Sales: PKR ${money(preview.total_amount)}).\n\nNOTE: Customer profiles, addresses, contact numbers, and account histories will remain 100% intact.\n\nAn automatic safety database backup will be created immediately before deleting.`,
            confirmText: 'Yes, Purge Invoices',
            cancelText: 'Cancel',
            type: 'danger'
        });
        if (!conf) return;

        toast('Creating safety backup and purging old bills...');
        let res = await api('/api/settings/cleanup-bills', {
            method: 'POST',
            body: JSON.stringify({ months: months, dry_run: false })
        });
        toast(`Successfully purged ${res.deleted_bills} old bills. Backup saved: ${res.backup_file}`);
        await loadSettings();
        await loadDashboard();
        await loadHistory();
    } catch (e) {
        toast('Cleanup failed: ' + e.message);
    }
};

if ($('btnBackupDb')) $('btnBackupDb').onclick = async () => {
    try {
        toast('Creating database safety backup...');
        let res = await api('/api/settings/backup', { method: 'POST' });
        if (res && res.ok) {
            toast('Database backup saved: ' + res.filename + ' (' + res.size_mb + ' MB)');
        }
    } catch (e) {
        toast('Backup error: ' + e.message);
    }
};

// Global Folder Openers
if ($('btnOpenDocsRoot')) $('btnOpenDocsRoot').onclick = () => openDesktopFolder('root');
if ($('btnOpenInvoicesDir')) $('btnOpenInvoicesDir').onclick = () => openDesktopFolder('invoices');
if ($('btnOpenBackupsDir')) $('btnOpenBackupsDir').onclick = () => openDesktopFolder('backups');
if ($('btnOpenExportsDir')) $('btnOpenExportsDir').onclick = () => openDesktopFolder('exports');

// Start application
async function init() {
    await refreshMasters();
    await nextBill();
    addLine();
    initCustomerProgressiveSearch();
    initBillHistoryFilters();
    initDashboardTimeFilter();
    loadBillFilterOptions();
    if (typeof loadTodayPanel === 'function') loadTodayPanel();
    await loadDashboard('month');

    // Startup auto cleanup check if configured
    try {
        let s = await api('/api/settings');
        if (s && s.business && s.business.auto_clean_on_startup === 'true') {
            let m = Number(s.business.bill_retention_period ?? 0);
            if (m > 0) {
                let res = await api('/api/settings/cleanup-bills', { method: 'POST', body: JSON.stringify({ months: m, dry_run: false }) });
                if (res && res.deleted_bills > 0) {
                    console.log(`Auto-cleaned ${res.deleted_bills} bills older than ${m} months on startup.`);
                }
            }
        }
    } catch (err) {
        console.warn('Startup cleanup check:', err);
    }
}

init().catch(e => toast(e.message));


// =============================================================================
// DISTRIBUTION & OUTLETS SUBSYSTEM (PHASE 1 & PHASE 3)
// =============================================================================

// Wire section change to auto-select booker, company, and optional address fallback
if ($('address')) {
    $('address').addEventListener('input', () => {
        addressAutoFromSection = false;
    });
}
if ($('invSection')) {
    $('invSection').addEventListener('input', () => {
        let val = $('invSection').value.trim();
        let match = distSections.find(s => s.name.toLowerCase() === val.toLowerCase());
        let bkName = match ? (match.booker_name || match.booker || '') : '';
        if (bkName && $('invBooker')) {
            setInvoiceSelectValue($('invBooker'), bkName);
        }
        if (match && match.company && $('invCompany')) {
            setInvoiceSelectValue($('invCompany'), match.company);
        }
        if (useSectionAsAddressFallback && $('address') && (!$('address').value.trim() || addressAutoFromSection)) {
            $('address').value = val;
            addressAutoFromSection = Boolean(val);
        }
    });
}

// Scoped Sub-Navigation Tabs Switching (#distribution, #products, and #reports)
document.querySelectorAll('.sub-nav-btn').forEach(btn => {
    btn.onclick = () => {
        let sec = btn.closest('section') || document;
        sec.querySelectorAll('.sub-nav-btn').forEach(b => b.classList.remove('active'));
        sec.querySelectorAll('.subtab').forEach(s => s.classList.remove('show'));
        btn.classList.add('active');
        let subId = btn.dataset.subtab || btn.dataset.reportSub || btn.dataset.prodSub;
        let target = $(subId);
        if (target) target.classList.add('show');
        if (subId === 'subOutlets') loadOutlets();
        if (subId === 'subBookers') loadBookers();
        if (subId === 'subSections') loadSections();
        if (subId === 'subCompanies') loadCompanies();
        if (subId === 'subAuditLog' && typeof auLoad === 'function') auLoad();
        if (subId === 'subProductCatalog') {
            loadProducts();
            if (typeof loadDelBrands === 'function') loadDelBrands();
        }
        if (subId === 'subSalesAnalysis') { loadSummary(); loadCustomerReport(); }

        if (subId === 'subTonnageReport' && typeof tnLoad === 'function') tnLoad();

        if (subId === 'subPackSizes' && typeof pkLoad === 'function') pkLoad();

        if (typeof syncTreeLeafActiveStates === 'function') syncTreeLeafActiveStates();

    };

});

// Outlets & Distribution Management
let oPage = 1;
const OUTLET_PAGE_SIZE = 50;
let oDebounceTimer = null;
let currentOutletMap = {};
let editBookerId = null;

function renderBookerChips(selected) {
    let container = $('bSections');
    if (!container) return;
    if (!selected) selected = new Set([...document.querySelectorAll('#bSections input:checked')].map(x => +x.value));
    container.innerHTML = distSections.map(s => {
        let other = s.booker_id && s.booker_id !== editBookerId ? ` <small class="muted">(${esc(s.booker_name || '')})</small>` : '';
        let labelText = esc(s.name + (s.company ? ' · ' + s.company : ''));
        return `<label class="chip"><input type="checkbox" value="${s.id}" ${selected.has(s.id) ? 'checked' : ''}> ${labelText}${other}</label>`;
    }).join('') || '<span class="muted" style="font-size:12px;">No sections created yet. Add sections in the Distribution Sections tab.</span>';
}

async function loadOutlets() {
    let q = $('oSearch') ? $('oSearch').value.trim() : '';
    let compVal = $('oCompFilter') ? $('oCompFilter').value : '*';
    let secVal = $('oSecFilter') ? $('oSecFilter').value : '';
    let bookerVal = $('oBookerFilter') ? $('oBookerFilter').value : '';

    let p = new URLSearchParams({
        q: q,
        limit: OUTLET_PAGE_SIZE,
        offset: (oPage - 1) * OUTLET_PAGE_SIZE
    });

    if (compVal && compVal !== '*') {
        p.set('company', compVal === '__none__' ? '' : compVal);
    }
    if (secVal) p.set('section_id', secVal);
    if (bookerVal) p.set('booker_id', bookerVal);

    try {
        let res = await api('/api/outlets?' + p);
        let items = Array.isArray(res) ? res : (res.items || []);
        let total = +window.lastTotal || items.length;

        currentOutletMap = {};
        items.forEach(o => currentOutletMap[o.id] = o);

        if ($('outletsTotalCount')) $('outletsTotalCount').textContent = Number(total).toLocaleString();
        if ($('outletsSecCount')) $('outletsSecCount').textContent = distSections.length || 0;
        if ($('outletsBookerCount')) $('outletsBookerCount').textContent = distBookers.length || 0;
        if ($('outletsCompCount')) $('outletsCompCount').textContent = distCompanies.length || 0;

        if (!items.length) {
            $('outletRows').innerHTML = '<tr><td colspan="8" class="muted">No outlets found matching search.</td></tr>';
            if ($('outletPagerInfo')) $('outletPagerInfo').textContent = '0 outlets found';
            return;
        }

        $('outletRows').innerHTML = items.map((o) => `
            <tr>
                <td><strong>${esc(o.cust_code || '')}</strong></td>
                <td><strong>${esc(o.name)}</strong></td>
                <td>${esc(o.address || '—')}</td>
                <td><span class="badge badge-blue">${esc(o.section || '—')}</span></td>
                <td><span class="badge badge-purple">${esc(o.booker || '—')}</span></td>
                <td><span class="badge badge-green">${esc(o.company || 'Untagged')}</span></td>
                <td>${esc(o.phone || '—')}</td>
                <td class="right" style="white-space:nowrap;">
                    <button class="view" onclick="openEditOutletModal(${o.id})">Edit</button>
                    <button class="delete" onclick="deleteOutlet(${o.id}, '${esc(o.name)}')">Delete</button>
                </td>
            </tr>
        `).join('');

        let totalPages = Math.ceil(total / OUTLET_PAGE_SIZE) || 1;
        let startIdx = (oPage - 1) * OUTLET_PAGE_SIZE + 1;
        let endIdx = Math.min(oPage * OUTLET_PAGE_SIZE, total);
        if ($('outletPagerInfo')) $('outletPagerInfo').textContent = `Showing ${startIdx}–${endIdx} of ${total} outlets`;
        if ($('oPageInfo')) $('oPageInfo').textContent = `Page ${oPage} of ${totalPages}`;
        if ($('oPrevPage')) $('oPrevPage').disabled = oPage <= 1;
        if ($('oNextPage')) $('oNextPage').disabled = oPage >= totalPages;
    } catch (e) {
        console.error('Outlets load error:', e);
    }
}

if ($('oPrevPage')) $('oPrevPage').onclick = () => { if (oPage > 1) { oPage--; loadOutlets(); } };
if ($('oNextPage')) $('oNextPage').onclick = () => { oPage++; loadOutlets(); };
if ($('btnResetOutletFilters')) $('btnResetOutletFilters').onclick = () => {
    if ($('oSearch')) $('oSearch').value = '';
    if ($('oSecFilter')) $('oSecFilter').value = '';
    if ($('oBookerFilter')) $('oBookerFilter').value = '';
    if ($('oCompFilter')) $('oCompFilter').value = '*';
    oPage = 1;
    loadOutlets();
};
if ($('oSearch')) {
    $('oSearch').oninput = () => {
        clearTimeout(oDebounceTimer);
        oDebounceTimer = setTimeout(() => { oPage = 1; loadOutlets(); }, 150);
    };
}
['oSecFilter', 'oBookerFilter', 'oCompFilter'].forEach(id => {
    if ($(id)) $(id).onchange = () => { oPage = 1; loadOutlets(); };
});

if ($('btnOpenNewOutletModal')) $('btnOpenNewOutletModal').onclick = () => {
    if ($('editOutletId')) $('editOutletId').value = '';
    $('editOutletOriginalCode').value = '';
    $('editOutletCode').value = '';
    $('editOutletCode').readOnly = false;
    $('editOutletName').value = '';
    $('editOutletAddress').value = '';
    $('editOutletSection').value = '';
    $('editOutletBooker').value = '';
    $('editOutletCompany').value = distCompanies.length ? (distCompanies[0].name || '') : 'General';
    $('editOutletPhone').value = '';
    if ($('editOutletOwner')) $('editOutletOwner').value = '';
    if ($('editOutletChannel')) $('editOutletChannel').value = 'Retail';
    if ($('editOutletVisitDay')) $('editOutletVisitDay').value = '';
    if ($('editOutletNotes')) $('editOutletNotes').value = '';
    $('modalOutletTitle').textContent = 'Add New Outlet';
    $('outletEditModal').classList.add('open');
    $('editOutletCode').focus();
};

window.openEditOutletModal = (id) => {
    let outlet = currentOutletMap[id];
    if (!outlet) return toast('Outlet not found');

    if ($('editOutletId')) $('editOutletId').value = outlet.id;
    $('editOutletOriginalCode').value = outlet.cust_code || '';
    $('editOutletCode').value = outlet.cust_code || '';
    $('editOutletCode').readOnly = false;
    $('editOutletName').value = outlet.name;
    $('editOutletAddress').value = outlet.address || '';
    $('editOutletSection').value = outlet.section || '';
    $('editOutletBooker').value = outlet.booker || '';
    $('editOutletCompany').value = outlet.company || '';
    $('editOutletPhone').value = outlet.phone || '';
    if ($('editOutletOwner')) $('editOutletOwner').value = outlet.owner || '';
    if ($('editOutletChannel')) $('editOutletChannel').value = outlet.channel || 'Retail';
    if ($('editOutletVisitDay')) $('editOutletVisitDay').value = outlet.visit_day || '';
    if ($('editOutletNotes')) $('editOutletNotes').value = outlet.notes || '';
    $('modalOutletTitle').textContent = `Edit Outlet [${outlet.cust_code || outlet.name}]`;
    $('outletEditModal').classList.add('open');
};

if ($('outletEditForm')) $('outletEditForm').onsubmit = async (e) => {
    e.preventDefault();
    let oid = $('editOutletId') ? $('editOutletId').value : null;
    let payload = {
        cust_code: $('editOutletCode').value.trim(),
        name: $('editOutletName').value.trim(),
        address: $('editOutletAddress').value.trim(),
        section: $('editOutletSection').value.trim(),
        order_booker: $('editOutletBooker').value.trim(),
        company: $('editOutletCompany').value.trim() || 'General',
        phone: $('editOutletPhone').value.trim(),
        owner: $('editOutletOwner') ? $('editOutletOwner').value.trim() : '',
        channel: $('editOutletChannel') ? $('editOutletChannel').value.trim() : 'Retail',
        visit_day: $('editOutletVisitDay') ? $('editOutletVisitDay').value.trim() : '',
        notes: $('editOutletNotes') ? $('editOutletNotes').value.trim() : ''
    };
    try {
        let savedId = oid ? Number(oid) : 0;
        if (oid) {
            await api('/api/outlets/' + oid, {
                method: 'PUT',
                body: JSON.stringify(payload)
            });
            toast(`Outlet [${payload.cust_code || payload.name}] updated successfully.`);
        } else {
            let created = await api('/api/outlets', {
                method: 'POST',
                body: JSON.stringify(payload)
            });
            savedId = Number(created && created.id ? created.id : 0);
            toast(`New Outlet [${payload.cust_code || payload.name}] registered.`);
        }
        const fromInvoice = outletEditContext === 'invoice';
        closeModal('outletEditModal');
        await loadDistributionMasters();
        await loadCustomerSuggestions();
        if (fromInvoice) {
            selectedOutletId = savedId;
            if ($('customer')) $('customer').value = payload.name;
            if ($('invCustCode')) $('invCustCode').value = payload.cust_code || '';
            if ($('invSection')) $('invSection').value = payload.section || '';
            if (typeof window.applyInvoiceAddressWithFallback === 'function') {
                window.applyInvoiceAddressWithFallback(payload.address, payload.section);
            } else if ($('address')) {
                $('address').value = payload.address || (useSectionAsAddressFallback ? (payload.section || '') : '');
            }
            if ($('invBooker') && payload.order_booker) setInvoiceSelectValue($('invBooker'), payload.order_booker);
            if ($('invCompany') && payload.company) setInvoiceSelectValue($('invCompany'), payload.company);
            if (typeof loadTodayPanel === 'function') loadTodayPanel();
        } else {
            await loadOutlets();
        }
    } catch (err) {
        toast('Save outlet failed: ' + (err.message || 'Error'));
    }
};

window.deleteOutlet = async (id, name) => {
    let ok = await showAppConfirm({
        title: 'Delete Outlet?',
        message: `Are you sure you want to delete outlet "${name}"?

Past bills for this customer will NOT be affected.`,
        confirmText: 'Delete Outlet',
        cancelText: 'Cancel',
        type: 'danger'
    });
    if (!ok) return;
    try {
        await api('/api/outlets/' + id, { method: 'DELETE' });
        toast(`Outlet "${name}" deleted.`);
        await loadOutlets();
    } catch (e) {
        toast('Delete failed: ' + e.message);
    }
};

if ($('btnExportOutletsCsv')) $('btnExportOutletsCsv').onclick = function () {
    nativeSaveFile(this, '/api/outlets-export/save', {}, 'Outlets CSV saved');
};

// Bulk Import Handlers
if ($('btnDownloadOutletTemplate')) {
    $('btnDownloadOutletTemplate').onclick = function () {
        nativeSaveFile(this, '/api/outlets-template/save', { format: 'xlsx' }, 'Sample template saved');
    };
}

if ($('btnProcessOutletsImport')) {
    $('btnProcessOutletsImport').onclick = async () => {
        let fileInput = $('outletsFileInput');
        if (!fileInput || !fileInput.files.length) {
            return toast('Please select an Excel (.xlsx) or CSV file to import.');
        }
        let file = fileInput.files[0];
        let mode = $('importConflictMode') ? $('importConflictMode').value : 'skip';
        let company = $('importCompany') ? $('importCompany').value.trim() : '';

        if (mode === 'replace' && !company) {
            return toast('Replace mode requires a Target Company name so existing outlets of other companies are not touched.');
        }

        if (mode === 'replace') {
            let ok = await showAppConfirm({
                title: `Replace Outlets for "${company}"?`,
                message: `Replace mode will sync outlets for "${company}".\nOutlets missing from this file under "${company}" will be removed.\n\nProceed?`,
                confirmText: 'Yes, Replace',
                cancelText: 'Cancel',
                type: 'danger'
            });
            if (!ok) return;
        }

        $('btnProcessOutletsImport').disabled = true;
        $('btnProcessOutletsImport').textContent = 'Processing Import...';
        toast(`Uploading and processing ${file.name}...`);

        try {
            let url = `/api/outlets-import?mode=${encodeURIComponent(mode)}` + (company ? `&company=${encodeURIComponent(company)}` : '');
            let res = await fetch(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/octet-stream' },
                body: await file.arrayBuffer()
            });
            let data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Import failed');

            $('importResultsBox').style.display = 'block';
            $('importResultTitle').textContent = `Import Finished for ${data.company || 'All Outlets'}`;
            $('importResultMetrics').innerHTML = `
                <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                    <span class="muted" style="font-size:11px;">TOTAL ROWS</span>
                    <strong style="display:block;font-size:16px;color:var(--navy);">${data.total_rows || 0}</strong>
                </div>
                <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                    <span class="muted" style="font-size:11px;">NEW OUTLETS</span>
                    <strong style="display:block;font-size:16px;color:#15803d;">+${data.added || 0}</strong>
                </div>
                <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                    <span class="muted" style="font-size:11px;">UPDATED</span>
                    <strong style="display:block;font-size:16px;color:#0369a1;">${data.updated || 0}</strong>
                </div>
                <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                    <span class="muted" style="font-size:11px;">SKIPPED</span>
                    <strong style="display:block;font-size:16px;color:#b45309;">${(data.skipped_existing || 0) + (data.skipped_blank || 0)}</strong>
                </div>
                <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                    <span class="muted" style="font-size:11px;">NEW SECTIONS</span>
                    <strong style="display:block;font-size:16px;color:#7e22ce;">+${data.sections_created || 0}</strong>
                </div>
                <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                    <span class="muted" style="font-size:11px;">NEW BOOKERS</span>
                    <strong style="display:block;font-size:16px;color:#7e22ce;">+${data.bookers_created || 0}</strong>
                </div>
            `;
            if (data.removed_outlets) {
                $('importResultMetrics').innerHTML += `
                    <div style="background:#fff;padding:10px;border-radius:6px;border:1px solid #cbd5e1;">
                        <span class="muted" style="font-size:11px;">REMOVED OUTLETS</span>
                        <strong style="display:block;font-size:16px;color:#dc2626;">-${data.removed_outlets}</strong>
                    </div>
                `;
            }

            toast(`Successfully imported ${data.added || 0} new and updated ${data.updated || 0} outlets!`);
            await loadDistributionMasters();
            await loadOutlets();
        } catch (e) {
            toast('Import failed: ' + e.message);
        } finally {
            $('btnProcessOutletsImport').disabled = false;
            $('btnProcessOutletsImport').innerHTML = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="16 16 12 12 8 16"></polyline><line x1="12" y1="12" x2="12" y2="21"></line><path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3"></path></svg> Upload & Process Outlets`;
        }
    };
}

// Bookers, Sections, and Companies management
async function loadBookers() {
    try {
        let bks = await api('/api/bookers');
        distBookers = bks || [];
        if (!bks.length) {
            $('bookerRows').innerHTML = '<tr><td colspan="5" class="muted">No bookers found.</td></tr>';
            return;
        }
        $('bookerRows').innerHTML = bks.map(b => {
            let secNames = (b.sections || []).map(s => esc(s.name)).join(', ') || 'None';
            return `
                <tr>
                    <td><strong>${b.id || '—'}</strong></td>
                    <td><strong>${esc(b.name)}</strong></td>
                    <td>${esc(b.phone || '—')}</td>
                    <td><span class="badge badge-purple">${(b.sections || []).length} Beats</span> <small class="muted">(${secNames})</small></td>
                    <td class="right" style="white-space:nowrap;">
                        <button class="view" onclick="editBooker(${b.id})">Edit</button>
                        <button class="delete" onclick="deleteBooker(${b.id}, '${esc(b.name)}')">Delete</button>
                    </td>
                </tr>
            `;
        }).join('');
    } catch (e) {
        console.error('Bookers load error:', e);
    }
}

window.editBooker = (id) => {
    let b = distBookers.find(x => x.id === id);
    if (!b) return;
    editBookerId = id;
    $('newBookerName').value = b.name;
    if ($('newBookerCode')) $('newBookerCode').value = b.code || '';
    if ($('newBookerPhone')) $('newBookerPhone').value = b.phone || '';
    if ($('bookerFormTitle')) $('bookerFormTitle').textContent = `Edit Booker: ${b.name}`;
    if ($('btnCancelBooker')) $('btnCancelBooker').style.display = 'inline-block';
    renderBookerChips(new Set((b.sections || []).map(s => s.id)));
};

function resetBookerForm() {
    editBookerId = null;
    $('newBookerName').value = '';
    if ($('newBookerCode')) $('newBookerCode').value = '';
    if ($('newBookerPhone')) $('newBookerPhone').value = '';
    if ($('bookerFormTitle')) $('bookerFormTitle').textContent = 'Add New Order Booker';
    if ($('btnCancelBooker')) $('btnCancelBooker').style.display = 'none';
    renderBookerChips(new Set());
}

if ($('btnCancelBooker')) $('btnCancelBooker').onclick = resetBookerForm;

if ($('newBookerForm')) $('newBookerForm').onsubmit = async (e) => {
    e.preventDefault();
    let name = $('newBookerName').value.trim();
    let code = $('newBookerCode') ? $('newBookerCode').value.trim() : '';
    let phone = $('newBookerPhone').value.trim();
    if (!name) return;

    let section_ids = [...document.querySelectorAll('#bSections input:checked')].map(x => +x.value);
    let payload = { name, code, phone, section_ids };

    try {
        if (editBookerId) {
            await api('/api/bookers/' + editBookerId, { method: 'PUT', body: JSON.stringify(payload) });
            toast(`Booker "${name}" updated.`);
        } else {
            await api('/api/bookers', { method: 'POST', body: JSON.stringify(payload) });
            toast(`Booker "${name}" added.`);
        }
        resetBookerForm();
        await loadBookers();
        await loadDistributionMasters();
        await loadSections();
    } catch (err) {
        toast('Save booker failed: ' + (err.message || 'Error'));
    }
};

window.deleteBooker = async (id, name) => {
    let ok = await showAppConfirm({
        title: 'Delete Booker?',
        message: `Delete order booker "${name}"?\nAssigned sections will become unassigned.`,
        confirmText: 'Delete',
        cancelText: 'Cancel',
        type: 'danger'
    });
    if (!ok) return;
    try {
        await api('/api/bookers/' + id, { method: 'DELETE' });
        toast(`Booker "${name}" deleted.`);
        if (editBookerId === id) resetBookerForm();
        await loadBookers();
        await loadDistributionMasters();
        await loadSections();
    } catch (e) {
        toast('Delete failed: ' + e.message);
    }
};

async function loadSections() {
    try {
        let secs = await api('/api/sections');
        distSections = secs || [];
        if (!secs.length) {
            $('sectionRows').innerHTML = '<tr><td colspan="5" class="muted">No sections found.</td></tr>';
            return;
        }
        $('sectionRows').innerHTML = secs.map(s => `
            <tr>
                <td><strong>${s.id || '—'}</strong></td>
                <td><strong>${esc(s.name)}</strong></td>
                <td><span class="badge badge-purple">${esc(s.booker_name || s.booker || 'Unassigned')}</span></td>
                <td><span class="badge badge-green">${esc(s.company || 'General')}</span></td>
                <td class="right" style="white-space:nowrap;">
                    <button class="view" onclick="renameSection(${s.id}, '${esc(s.name)}')">Rename</button>
                    <button class="delete" onclick="deleteSection(${s.id}, '${esc(s.name)}')">Delete</button>
                </td>
            </tr>
        `).join('');
    } catch (e) {
        console.error('Sections load error:', e);
    }
}

window.renameSection = async (id, oldName) => {
    let newName = await showAppPrompt({
        title: 'Rename Distribution Section',
        message: `Enter new name for section "${oldName}":`,
        defaultValue: oldName,
        placeholder: 'Section name',
        confirmText: 'Rename',
        cancelText: 'Cancel',
        type: 'info'
    });
    if (!newName || !newName.trim() || newName.trim() === oldName) return;
    try {
        await api('/api/sections/' + id, { method: 'PUT', body: JSON.stringify({ name: newName.trim() }) });
        toast('Section renamed.');
        await loadSections();
        await loadDistributionMasters();
    } catch (e) {
        toast('Rename failed: ' + e.message);
    }
};

if ($('newSectionForm')) $('newSectionForm').onsubmit = async (e) => {
    e.preventDefault();
    let name = $('newSectionName').value.trim();
    let booker = $('newSectionBooker') ? $('newSectionBooker').value : '';
    let company = $('newSectionCompany') ? $('newSectionCompany').value.trim() : '';
    if (!name) return;
    try {
        await api('/api/sections', {
            method: 'POST',
            body: JSON.stringify({ name, booker_id: booker ? +booker : null, company })
        });
        $('newSectionName').value = '';
        toast(`Section "${name}" added.`);
        await loadSections();
        await loadDistributionMasters();
        await loadBillFilterOptions();
    } catch (err) {
        toast('Add section failed: ' + err.message);
    }
};

window.deleteSection = async (id, name) => {
    let ok = await showAppConfirm({
        title: 'Delete Section?',
        message: `Delete section "${name || id}"?\nOutlets in this section will become unassigned, but NOT deleted.`,
        confirmText: 'Delete',
        cancelText: 'Cancel',
        type: 'danger'
    });
    if (!ok) return;
    try {
        await api('/api/sections/' + id, { method: 'DELETE' });
        toast(`Section #${id} deleted.`);
        await loadSections();
        await loadDistributionMasters();
    } catch (e) {
        toast('Delete failed: ' + e.message);
    }
};

async function loadCompanies() {
    try {
        let comps = await api('/api/companies');
        distCompanies = comps || [];
        if (!comps.length) {
            $('companyRows').innerHTML = '<tr><td colspan="4" class="muted">No companies found.</td></tr>';
            return;
        }
        $('companyRows').innerHTML = comps.map(c => {
            let name = c.name || '';
            let displayName = name ? esc(name) : '<i>(Untagged: no company assigned)</i>';
            let btnText = name ? 'Rename' : 'Set company name';
            let canDel = Boolean(name) && Number(c.outlets || 0) === 0 && Number(c.sections || 0) === 0;
            let delBtn = canDel ? ` <button class="delete" onclick="deleteCompany('${esc(name)}')">Delete</button>` : '';
            return `
                <tr>
                    <td><strong>${displayName}</strong></td>
                    <td class="right"><span class="badge badge-gray">${Number(c.outlets || 0).toLocaleString()} Outlets</span></td>
                    <td class="right"><span class="badge badge-blue">${c.sections || 0} Sections</span></td>
                    <td class="right" style="white-space:nowrap;">
                        <button class="view" onclick="renameCompany('${esc(name)}')">${btnText}</button>${delBtn}
                    </td>
                </tr>
            `;
        }).join('');
    } catch (e) {
        console.error('Companies load error:', e);
        $('companyRows').innerHTML = '<tr><td colspan="4" class="muted">Failed to load companies.</td></tr>';
    }
}

window.renameCompany = async (oldName) => {
    let promptMsg = oldName
        ? `Enter new name for company "${oldName}":`
        : 'Enter company name for all untagged outlets and sections (e.g. Lipton Tea):';
    let newName = await showAppPrompt({
        title: oldName ? 'Rename Company' : 'Assign Company Name',
        message: promptMsg,
        defaultValue: oldName || '',
        placeholder: 'e.g. Lipton Tea',
        confirmText: 'Save Name',
        cancelText: 'Cancel',
        type: 'info'
    });
    if (newName === null || !newName.trim() || newName.trim() === oldName) return;

    try {
        await api('/api/companies/rename', {
            method: 'POST',
            body: JSON.stringify({ old: oldName, new: newName.trim() })
        });
        toast('Company name updated successfully.');
        await loadDistributionMasters();
        await loadCompanies();
        await loadSections();
        await loadOutlets();
        await loadBillFilterOptions();
    } catch (e) {
        toast('Rename failed: ' + (e.message || 'Error'));
    }
};

if ($('newCompanyForm')) $('newCompanyForm').onsubmit = async (e) => {
    e.preventDefault();
    let name = $('newCompanyName') ? $('newCompanyName').value.trim() : '';
    if (!name) return;
    try {
        await api('/api/companies', { method: 'POST', body: JSON.stringify({ name }) });
        if ($('newCompanyName')) $('newCompanyName').value = '';
        toast(`Company "${name}" added.`);
        await loadCompanies();
        await loadDistributionMasters();
        await loadBillFilterOptions();
    } catch (err) {
        toast('Add company failed: ' + (err.message || 'Error'));
    }
};

window.deleteCompany = async (name) => {
    let ok = await showAppConfirm({
        title: 'Delete Company?',
        message: `Remove company "${name}" from the principals list?`,
        confirmText: 'Delete Company',
        cancelText: 'Cancel',
        type: 'danger'
    });
    if (!ok) return;
    try {
        await api('/api/companies?name=' + encodeURIComponent(name), { method: 'DELETE' });
        toast(`Company "${name}" deleted.`);
        await loadCompanies();
        await loadDistributionMasters();
        await loadBillFilterOptions();
    } catch (e) {
        toast('Delete failed: ' + (e.message || 'Error'));
    }
};
// =============================================================================
// RECOVERY FORMATOR HTML5 DRAG & DROP ZONE (PHASE 3)
// =============================================================================
const recDropZone = $('recDropZone');
const recFileInput = $('recFileInput');
const btnBrowseRec = $('btnBrowseRecFile');

if (btnBrowseRec && recFileInput) {
    btnBrowseRec.onclick = () => {
        recFileInput.accept = '.xlsx,.xls,.zip';
        recFileInput.click();
    };
}

if (recDropZone && recFileInput) {
    ['dragenter', 'dragover'].forEach(ev => {
        recDropZone.addEventListener(ev, e => {
            e.preventDefault();
            e.stopPropagation();
            recDropZone.classList.add('dragover');
        });
    });
    ['dragleave', 'drop'].forEach(ev => {
        recDropZone.addEventListener(ev, e => {
            e.preventDefault();
            e.stopPropagation();
            recDropZone.classList.remove('dragover');
        });
    });

    recDropZone.addEventListener('drop', e => {
        let dt = e.dataTransfer;
        let files = dt.files;
        if (files && files.length) {
            handleRecoveryFileUpload(files[0]);
        }
    });

    recFileInput.onchange = () => {
        if (recFileInput.files.length) {
            let f = recFileInput.files[0];
            recFileInput.value = '';
            handleRecoveryFileUpload(f);
        }
    };
}

async function handleRecoveryFileUpload(file) {
    let stat = $('recUploadStatus');
    if (stat) {
        stat.style.display = 'block';
        stat.style.color = 'var(--blue)';
        stat.textContent = `Uploading and formatting "${file.name}"...`;
    }
    toast(`Formatting "${file.name}"...`);

    let fd = new FormData();
    fd.append('file', file);
    if ($('recFontFamily')) fd.append('font_family', $('recFontFamily').value.trim());
    if ($('recFontSize')) fd.append('font_size', $('recFontSize').value);
    if ($('recPaperSize')) fd.append('paper_size', $('recPaperSize').value);
    if ($('recFitToPage')) fd.append('fit_to_page', $('recFitToPage').checked ? 'true' : 'false');
    if ($('recOrganizeByDate')) fd.append('organize_by_date', $('recOrganizeByDate').checked ? 'true' : 'false');

    try {
        let res = await fetch('/api/recovery/upload-format?filename=' + encodeURIComponent(file.name), {
            method: 'POST',
            body: fd
        });
        let d;
        let ctype = res.headers.get('content-type') || '';
        if (ctype.includes('json')) {
            d = await res.json();
        } else {
            let txt = await res.text();
            d = { detail: txt || `Server error (${res.status})` };
        }
        if (!res.ok || d.success === false) {
            throw new Error(d.detail || d.error || 'Formatting failed');
        }

        let count = d.formatted_count ?? d.success_count ?? 0;
        if (stat) {
            stat.style.color = '#15803d';
            stat.innerHTML = `✓ Formatted successfully: <strong>${esc(d.filename || file.name)}</strong> (${count} report(s))`;
        }
        toast(`Recovery formatting complete! ${count} report(s) generated.`);
        await loadRecentRecoveryReports();
    } catch (e) {
        if (stat) {
            stat.style.color = '#dc2626';
            stat.textContent = 'Formatting failed: ' + e.message;
        }
        toast('Recovery upload failed: ' + e.message);
    }
}

// =============================================================================
// SETTINGS: URDU TOGGLE & MASTER STORAGE RELOCATION (PHASE 2 & PHASE 3)
// =============================================================================
if ($('setShowUrdu')) {

    $('setShowUrdu').onchange = async () => {

        let val = $('setShowUrdu').checked ? 'true' : 'false';

        try {

            await api('/api/settings', {

                method: 'POST',

                body: JSON.stringify({

                    business: { show_urdu: val }

                })

            });

            toast(val === 'true' ? 'Urdu bilingual headings enabled on invoices.' : 'Urdu bilingual headings turned off.');

        } catch (e) {

            toast('Failed to update Urdu setting: ' + e.message);

        }

    };

}



if ($('setShowInvoiceHeader')) {

    $('setShowInvoiceHeader').onchange = async () => {

        let checked = $('setShowInvoiceHeader').checked;

        try {

            await api('/api/settings', {

                method: 'POST',

                body: JSON.stringify({

                    business: { show_invoice_header: checked ? 'true' : 'false' }

                })

            });

            toast(checked ? 'Company header enabled on invoice templates.' : 'Company header hidden on invoice templates.');

        } catch (e) {

            toast('Failed to update invoice header setting: ' + e.message);

        }

    };

}



if ($('setShowAppHeader')) {

    $('setShowAppHeader').onchange = async () => {

        let checked = $('setShowAppHeader').checked;

        applyAppHeaderVisibility(checked, true);

        try {

            await api('/api/settings', {

                method: 'POST',

                body: JSON.stringify({

                    business: { show_app_header: checked ? 'true' : 'false' }

                })

            });

            toast(checked ? 'Company top header bar enabled.' : 'Company top header bar hidden.');

        } catch (e) {

            toast('Failed to update top header setting: ' + e.message);

        }

    };

}

if ($('btnRelocateDataDir')) {
    $('btnRelocateDataDir').onclick = async () => {
        let conf = await showAppConfirm({
            title: 'Relocate Master Storage Directory?',
            message: 'This will allow you to select a new folder on another drive (e.g. D:\\, E:\\).\n\nNOTE: All existing invoices, your active database (4,440 bills), exports, and backups will be safely migrated to the new location.\n\nThe application will immediately reload with the new storage location.',
            confirmText: 'Choose New Directory...',
            cancelText: 'Cancel',
            type: 'info'
        });
        if (!conf) return;

        toast('Opening folder chooser...');
        try {
            let res = await api('/api/settings/relocate-data', { method: 'POST' });
            if (res && res.success) {
                toast('Data successfully relocated to: ' + res.new_storage_dir);
                if ($('setMasterStorageDir')) $('setMasterStorageDir').textContent = res.new_storage_dir;
                await loadSettings();
            } else if (res && res.cancelled) {
                toast('Relocation cancelled.');
            }
        } catch (e) {
            toast('Relocation failed: ' + e.message);
        }
    };
}

// =============================================================================
// PROGRESSIVE LIVE SEARCH AS YOU TYPE (PHASE 3)
// =============================================================================
// historySearch live debounce is wired once inside initBillHistoryFilters()

let prodDebounceTimer = null;
if ($('productSearch')) {
    $('productSearch').addEventListener('input', () => {
        clearTimeout(prodDebounceTimer);
        prodDebounceTimer = setTimeout(() => {
            loadProducts();
        }, 240);
    });
}

let custDebounceTimer = null;
if ($('customerSearch')) {
    $('customerSearch').addEventListener('input', () => {
        clearTimeout(custDebounceTimer);
        custDebounceTimer = setTimeout(() => {
            cPage = 1;
            loadCustomers();
        }, 150);
    });
}


// =============================================================================
// V1.3 PARITY CONTROLLERS & RECOVERY -> AUTOPILOT BRIDGE
// =============================================================================

// 1. 1-Click Direct Native Bridge: Recovery Formator -> Recovery AutoPilot
window.openReportInAutoPilot = async function (encPath) {
    let filePath = decodeURIComponent(encPath || '');
    showTab('autopilot');
    if (filePath && typeof apCall === 'function') {
        try {
            let res = await apCall('load_file', [filePath]);
            if (res && res.success) {
                apApplyState(res.data);
                apLog(`Loaded from Recovery Formator: ${res.data.filename}`, 'success');
                toast('Loaded report into Recovery AutoPilot!');
            } else if (res && res.error) {
                toast('Could not load report: ' + res.error);
            }
        } catch (e) {
            toast('AutoPilot load failed: ' + e.message);
        }
    }
};

// 2. Closeable Side Menu + Top-Right Live Bills Drawer + Advanced Settings + Edit Customer
(function initSidebarToggle() {
    const shell = document.querySelector('.shell');
    const toggleBtn = $('btnToggleSidebar');
    const closeBtn = $('btnCloseSidebar');
    if (!shell) return;
    function setCollapsed(collapsed, persist = true) {
        shell.classList.toggle('sidebar-collapsed', Boolean(collapsed));
        if (toggleBtn) toggleBtn.setAttribute('aria-expanded', String(!collapsed));
        if (persist) {
            try { localStorage.setItem('wtSidebarCollapsed', collapsed ? '1' : '0'); } catch (_) { }
        }
    }
    try {
        if (localStorage.getItem('wtSidebarCollapsed') === '1') setCollapsed(true, false);
    } catch (_) { }
    if (toggleBtn) toggleBtn.onclick = () => setCollapsed(!shell.classList.contains('sidebar-collapsed'));
    if (closeBtn) closeBtn.onclick = () => setCollapsed(true);
})();

if ($('setSectionAsAddressFallback')) {
    $('setSectionAsAddressFallback').onchange = async () => {
        const enabled = $('setSectionAsAddressFallback').checked;
        useSectionAsAddressFallback = enabled;
        try { localStorage.setItem('wtSectionAsAddrFallback', String(enabled)); } catch (_) { }
        try {
            await api('/api/settings', {
                method: 'POST',
                body: JSON.stringify({
                    business: { section_as_address_fallback: enabled ? 'true' : 'false' }
                })
            });
            toast(enabled
                ? 'Section / Beat will be used as Address when customer address is empty.'
                : 'Section / Beat address fallback turned off.');
        } catch (e) {
            toast('Failed to save setting: ' + e.message);
        }
    };
}

let tdPicked = {};
function setLiveDrawerOpen(open) {
    const drawer = $('liveBillsDrawer');
    const backdrop = $('liveBillsBackdrop');
    const trigger = $('btnLiveBillsDrawer');
    if (drawer) {
        drawer.classList.toggle('open', Boolean(open));
        drawer.setAttribute('aria-hidden', String(!open));
    }
    if (backdrop) {
        backdrop.classList.toggle('open', Boolean(open));
        backdrop.setAttribute('aria-hidden', String(!open));
    }
    if (trigger) trigger.setAttribute('aria-expanded', String(Boolean(open)));
    if (open) loadTodayPanel();
}
if ($('btnLiveBillsDrawer')) {
    $('btnLiveBillsDrawer').onclick = () => {
        const isOpen = $('liveBillsDrawer')?.classList.contains('open');
        setLiveDrawerOpen(!isOpen);
    };
}
if ($('btnCloseLiveDrawer')) $('btnCloseLiveDrawer').onclick = () => setLiveDrawerOpen(false);
if ($('liveBillsBackdrop')) $('liveBillsBackdrop').onclick = () => setLiveDrawerOpen(false);
document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && $('liveBillsDrawer')?.classList.contains('open')) {
        setLiveDrawerOpen(false);
    }
});

if ($('tdDateInput') && $('billDate')) {
    $('tdDateInput').value = $('billDate').value || new Date().toISOString().slice(0, 10);
    $('tdDateInput').addEventListener('change', () => {
        tdPicked = {};
        loadTodayPanel();
    });
}

async function loadTodayPanel() {
    let d = ($('tdDateInput') && $('tdDateInput').value) ? $('tdDateInput').value : ($('billDate') ? $('billDate').value : '');
    let tbody = $('todayRows');
    if (!tbody) return;
    let todayIso = new Date().toISOString().slice(0, 10);
    if ($('tdTitle')) {
        $('tdTitle').textContent = (!d || d === todayIso) ? "Today's Invoices (Live)" : `Live Invoices (${d})`;
    }
    if (!d) {
        tbody.innerHTML = '<tr><td colspan="8" class="muted tdempty">Select a bill date to view invoices.</td></tr>';
        if ($('liveBillsCountBadge')) $('liveBillsCountBadge').textContent = '0';
        return;
    }
    try {
        let rows = await api('/api/bills?' + new URLSearchParams({ start: d, end: d, limit: 2000, sort: 'added_desc' }));
        if ($('liveBillsCountBadge')) {
            $('liveBillsCountBadge').textContent = Array.isArray(rows) ? String(rows.length) : '0';
        }
        if (!Array.isArray(rows) || !rows.length) {
            tbody.innerHTML = '<tr><td colspan="8" class="muted tdempty">No invoices created for this date yet.</td></tr>';
            if ($('tdTotalSum')) $('tdTotalSum').textContent = 'Total: PKR 0.00 (0 bills)';
            if ($('tdSelectedCount')) $('tdSelectedCount').textContent = '0 selected';
            if ($('tdSelectAll')) $('tdSelectAll').checked = false;
            return;
        }
        let validIds = new Set(rows.map(r => String(r.id)));
        Object.keys(tdPicked).forEach(k => { if (!validIds.has(k)) delete tdPicked[k]; });
        let live = rows.filter(r => r.status !== 'cancelled');
        let sum = live.reduce((acc, r) => acc + (+r.grand_total || 0), 0);
        if ($('tdTotalSum')) $('tdTotalSum').textContent = `Total: PKR ${money(sum)} (${rows.length} bill${rows.length === 1 ? '' : 's'})`;

        tbody.innerHTML = rows.map(r => {
            let st = r.status || 'delivered';
            let timeStr = r.created_at ? String(r.created_at).slice(11, 16) : '—';
            let chk = tdPicked[r.id] ? 'checked' : '';
            return `<tr class="${st === 'cancelled' ? 'cx' : ''}">
                <td><input type="checkbox" class="tdchk" data-td-id="${r.id}" ${chk}></td>
                <td><strong>${esc(r.bill_no)}</strong></td>
                <td>${esc(timeStr)}</td>
                <td>${esc(r.customer || 'Cash Customer')}</td>
                <td>${esc(r.order_booker || '—')}</td>
                <td><span class="tdst tdst-${esc(st)}">${esc(st.charAt(0).toUpperCase() + st.slice(1))}</span></td>
                <td class="right"><strong>${money(r.grand_total)}</strong></td>
                <td class="right"><button class="view" type="button" onclick="printBill(${r.id})">Print</button></td>
            </tr>`;
        }).join('');
        updateTdSelectionCount(rows.length);
    } catch (e) {
        console.error('Today panel error:', e);
    }
}
function updateTdSelectionCount(totalCount) {
    let cnt = Object.keys(tdPicked).length;
    if ($('tdSelectedCount')) $('tdSelectedCount').textContent = `${cnt} selected`;
    if ($('tdSelectAll') && totalCount !== undefined) {
        $('tdSelectAll').checked = totalCount > 0 && cnt === totalCount;
    }
}
if ($('todayRows')) {
    $('todayRows').addEventListener('change', e => {
        let cb = e.target.closest('.tdchk');
        if (!cb) return;
        let id = cb.dataset.tdId;
        if (cb.checked) tdPicked[id] = 1; else delete tdPicked[id];
        updateTdSelectionCount($('todayRows').querySelectorAll('.tdchk').length);
    });
}
if ($('tdSelectAll')) {
    $('tdSelectAll').addEventListener('change', function () {
        tdPicked = {};
        let cbs = $('todayRows') ? $('todayRows').querySelectorAll('.tdchk') : [];
        cbs.forEach(cb => {
            cb.checked = this.checked;
            if (this.checked) tdPicked[cb.dataset.tdId] = 1;
        });
        updateTdSelectionCount(cbs.length);
    });
}
if ($('tdRefresh')) $('tdRefresh').onclick = loadTodayPanel;
if ($('tdBatchPrint')) {
    $('tdBatchPrint').onclick = async () => {
        let ids = Object.keys(tdPicked).map(Number).filter(n => n > 0);
        if (!ids.length) return toast('Please check at least one invoice to print.');
        if (ids.length > 500) return toast('Please select at most 500 invoices at a time.');
        try {
            let res = await api('/api/bills/combined-pdf', {
                method: 'POST',
                body: JSON.stringify({ ids })
            });
            toast(`Opened combined PDF for ${res.count || ids.length} invoice(s).`);
        } catch (e) {
            toast(e.message);
        }
    };
}
if ($('billDate')) {
    $('billDate').addEventListener('change', () => {
        if ($('tdDateInput')) $('tdDateInput').value = $('billDate').value || '';
        tdPicked = {};
        loadTodayPanel();
    });
}

// 3. In-Invoice Edit Customer / Outlet (#custEditBtn -> opens full #outletEditModal)
if ($('custEditBtn')) {
    $('custEditBtn').onclick = async () => {
        try {
            await loadDistributionMasters();
            let oid = selectedOutletId;
            if (!oid) {
                let typedName = $('customer') ? $('customer').value.trim() : '';
                if (!typedName) {
                    toast('Type or select a customer first to edit or add their profile.');
                    if ($('customer')) $('customer').focus();
                    return;
                }
                let comp = $('invCompany') ? $('invCompany').value.trim() : '';
                let p = new URLSearchParams({ q: typedName, limit: 10 });
                if (comp) p.set('company', comp);
                let hits = (await api('/api/outlet-search?' + p)).filter(o => (o.name || '').toLowerCase() === typedName.toLowerCase());
                if (hits.length === 1) oid = hits[0].id;
            }
            outletEditContext = 'invoice';
            if (oid) {
                let outlet = await api('/api/outlets/' + oid);
                selectedOutletId = outlet.id;
                if ($('editOutletId')) $('editOutletId').value = outlet.id;
                $('editOutletOriginalCode').value = outlet.cust_code || '';
                $('editOutletCode').value = outlet.cust_code || '';
                $('editOutletCode').readOnly = false;
                $('editOutletName').value = outlet.name || '';
                $('editOutletAddress').value = outlet.address || '';
                $('editOutletSection').value = outlet.section || '';
                if ($('editOutletBooker')) setInvoiceSelectValue($('editOutletBooker'), outlet.booker || '');
                if ($('editOutletCompany')) setInvoiceSelectValue($('editOutletCompany'), outlet.company || 'General');
                $('editOutletPhone').value = outlet.phone || '';
                if ($('editOutletOwner')) $('editOutletOwner').value = outlet.owner || '';
                if ($('editOutletChannel')) $('editOutletChannel').value = outlet.channel || 'Retail';
                if ($('editOutletVisitDay')) $('editOutletVisitDay').value = outlet.visit_day || '';
                if ($('editOutletNotes')) $('editOutletNotes').value = outlet.notes || '';
                $('modalOutletTitle').textContent = `Edit Customer [${outlet.cust_code || outlet.name}]`;
            } else {
                if ($('editOutletId')) $('editOutletId').value = '';
                $('editOutletOriginalCode').value = '';
                $('editOutletCode').value = $('invCustCode') ? $('invCustCode').value.trim() : '';
                $('editOutletCode').readOnly = false;
                $('editOutletName').value = $('customer') ? $('customer').value.trim() : '';
                $('editOutletAddress').value = $('address') ? $('address').value.trim() : '';
                $('editOutletSection').value = $('invSection') ? $('invSection').value.trim() : '';
                if ($('editOutletBooker')) setInvoiceSelectValue($('editOutletBooker'), $('invBooker') ? $('invBooker').value : '');
                if ($('editOutletCompany')) setInvoiceSelectValue($('editOutletCompany'), ($('invCompany') && $('invCompany').value) ? $('invCompany').value : (distCompanies.length ? (distCompanies[0].name || 'General') : 'General'));
                $('editOutletPhone').value = '';
                if ($('editOutletOwner')) $('editOutletOwner').value = '';
                if ($('editOutletChannel')) $('editOutletChannel').value = 'Retail';
                if ($('editOutletVisitDay')) $('editOutletVisitDay').value = '';
                if ($('editOutletNotes')) $('editOutletNotes').value = '';
                $('modalOutletTitle').textContent = 'Register / Edit Customer Profile';
            }
            $('outletEditModal').classList.add('open');
            $('editOutletName').focus();
        } catch (e) {
            outletEditContext = null;
            toast(e.message);
        }
    };
}

// 4. Auto Unit Price Calculation from Carton Price (GET /api/pack-pieces)
(function initAutoUnitPrice() {
    const pieceCache = {};
    async function getPackPieces(brand, sku) {
        let key = (brand + '||' + sku).trim().toLowerCase();
        if (!sku.trim()) return null;
        if (pieceCache[key] !== undefined) return pieceCache[key];
        try {
            let d = await api('/api/pack-pieces?brand=' + encodeURIComponent(brand) + '&sku=' + encodeURIComponent(sku));
            pieceCache[key] = d.pieces || null;
            return pieceCache[key];
        } catch (e) {
            return null;
        }
    }
    async function computeUnit(brand, sku, ctnEl, unitEl, forceCheck) {
        let ctn = parseFloat(ctnEl.value);
        if (!(ctn > 0)) return;
        let n = await getPackPieces(brand, sku);
        if (n && n > 0) {
            unitEl.value = String(Math.round((ctn / n) * 100) / 100);
            unitEl.title = `Auto-calculated: ${ctn} / ${n} pcs per ctn`;
        } else if (forceCheck) {
            // Optional notice silently skipped
        }
    }

    // Add New SKU Form
    if ($('newCtnPrice') && $('newUnitPrice')) {
        let manual = false;
        $('newUnitPrice').addEventListener('input', () => { manual = $('newUnitPrice').value.trim() !== '' && parseFloat($('newUnitPrice').value) !== 0; });
        $('newCtnPrice').addEventListener('change', () => {
            if (!manual) computeUnit($('skuBrand').value, $('newSku').value, $('newCtnPrice'), $('newUnitPrice'), false);
        });
        if ($('skuForm')) $('skuForm').addEventListener('submit', () => { manual = false; });
    }

    // Products Catalog Table Rows (Carton Price -> Auto Unit Price using linked pieces if known)
    if ($('productRows')) {
        $('productRows').addEventListener('change', e => {
            if (!e.target.classList.contains('pc')) return;
            let tr = e.target.closest('tr');
            if (!tr) return;
            let unitEl = tr.querySelector('.pu');
            let brand = tr.cells[0] ? tr.cells[0].textContent.trim() : '';
            let sku = tr.cells[1] ? tr.cells[1].textContent.trim() : '';
            if (unitEl) computeUnit(brand, sku, e.target, unitEl, false);
        });
    }
})();

// 5. Product Edit Modal (Linked Pricing + Pack Size & Tonnage), Product Delete & Brand Delete
let editProdSalesCache = null;

function updateEditProdLiveTonnage(autoCalcUnit = false) {
    let pieces = parseFloat($('editProdPieces') ? $('editProdPieces').value : '') || 0;
    let unitG = parseFloat($('editProdUnitG') ? $('editProdUnitG').value : '') || 0;
    let ctnPrice = parseFloat($('editProdCtn') ? $('editProdCtn').value : '') || 0;
    let box = $('editProdTonnageMeta');
    if (autoCalcUnit && pieces > 0 && ctnPrice > 0 && $('editProdUnit')) {
        $('editProdUnit').value = String(Math.round((ctnPrice / pieces) * 100) / 100);
    }
    if (!box) return;
    if (pieces > 0 && unitG > 0) {
        let ctnKg = (pieces * unitG) / 1000.0;
        let ctnsPerTon = 1000.0 / ctnKg;
        let perPiecePrice = pieces > 0 && ctnPrice > 0 ? (ctnPrice / pieces).toFixed(2) : '—';
        box.innerHTML = `<strong>Carton Net Weight:</strong> ${ctnKg.toFixed(3)} KG/ctn &nbsp;|&nbsp; <strong>1 Metric Ton:</strong> ${ctnsPerTon.toFixed(2)} cartons &nbsp;|&nbsp; <strong>Calc Unit Rate:</strong> PKR ${perPiecePrice}`;
    } else if (pieces > 0) {
        box.innerHTML = `<span style="color:#b45309;">Enter Unit Weight (g/ml) to calculate Carton Weight & Tonnage.</span>`;
    } else if (unitG > 0) {
        box.innerHTML = `<span style="color:#b45309;">Detected Unit Weight: ${unitG}g. Enter Pieces per Carton to complete tonnage setup.</span>`;
    } else {
        box.innerHTML = `<span class="muted">Enter Pieces per Carton & Unit Weight (g/ml) to enable Tonnage calculation.</span>`;
    }
}

['editProdPieces', 'editProdUnitG'].forEach(id => {
    if ($(id)) $(id).addEventListener('input', () => updateEditProdLiveTonnage(id === 'editProdPieces'));
});
if ($('editProdCtn')) {
    $('editProdCtn').addEventListener('input', () => updateEditProdLiveTonnage(true));
}

window.openEditProdModal = async (pid, focusPack = false) => {
    let p = products.find(x => x.id === pid);
    if (!p) return toast('Product record not found.');
    $('editProdId').value = p.id;
    $('editProdBrand').value = p.brand || '';
    $('editProdSku').value = p.sku || '';
    $('editProdCtn').value = p.carton_price || 0;
    $('editProdUnit').value = p.unit_price || 0;
    if ($('editProdPieces')) $('editProdPieces').value = p.pieces != null ? p.pieces : '';
    if ($('editProdUnitG')) $('editProdUnitG').value = p.unit_g != null ? p.unit_g : '';
    if ($('editProdModalTitle')) $('editProdModalTitle').textContent = `Edit Product & Tonnage — ${p.sku}`;
    if ($('editProdSalesMeta')) $('editProdSalesMeta').textContent = 'Loading lifetime tonnage & sales history...';
    if ($('btnClearProdPack')) $('btnClearProdPack').style.display = p.pack_source === 'override' ? 'inline-block' : 'none';
    const badge = $('editProdPackBadge');
    if (badge) {
        if (p.pack_source === 'override') { badge.className = 'badge badge-green'; badge.textContent = 'Saved Pack Override'; }
        else if (p.pack_source === 'parsed') { badge.className = 'badge badge-blue'; badge.textContent = 'Auto-Parsed from SKU'; }
        else { badge.className = 'badge badge-red'; badge.textContent = 'Pack Missing'; }
    }
    updateEditProdLiveTonnage(false);
    $('editProdModal').classList.add('open');
    if (focusPack && $('editProdPieces')) setTimeout(() => $('editProdPieces').focus(), 80);

    try {
        let d = await api(`/api/products/${pid}/details`);
        if (+$('editProdId').value !== pid) return;
        if (d.pieces != null && $('editProdPieces')) $('editProdPieces').value = d.pieces;
        if (d.unit_g != null && $('editProdUnitG')) $('editProdUnitG').value = d.unit_g;
        if ($('btnClearProdPack')) $('btnClearProdPack').style.display = d.pack_source === 'override' ? 'inline-block' : 'none';
        if (badge) {
            if (d.pack_source === 'override') { badge.className = 'badge badge-green'; badge.textContent = 'Saved Pack Override'; }
            else if (d.pack_source === 'parsed') { badge.className = 'badge badge-blue'; badge.textContent = 'Auto-Parsed from SKU'; }
            else { badge.className = 'badge badge-red'; badge.textContent = 'Pack Missing'; }
        }
        updateEditProdLiveTonnage(false);
        if ($('editProdSalesMeta') && d.sales) {
            let s = d.sales;
            let tonTxt = s.total_kg != null ? `${Number(s.total_kg).toLocaleString()} KG (${s.total_tons.toFixed(3)} Tons)` : 'Set pack weight above to compute KG/Tons';
            $('editProdSalesMeta').innerHTML = `<strong>Lifetime Sales:</strong> ${s.bills_count} bill(s) · ${s.total_ctn} ctn, ${s.total_units} units · PKR ${money(s.total_revenue)}<br><strong>Lifetime Volume:</strong> ${tonTxt}`;
        }
    } catch (e) {
        if ($('editProdSalesMeta')) $('editProdSalesMeta').textContent = '';
    }
};

if ($('btnClearProdPack')) {
    $('btnClearProdPack').onclick = async () => {
        let pid = +$('editProdId').value;
        if (!pid) return;
        let ok = await showAppConfirm({
            title: 'Reset Custom Pack Override?',
            message: 'Remove the saved custom pack size and revert to auto-detecting weight from the SKU name?',
            confirmText: 'Reset Pack',
            cancelText: 'Cancel',
            type: 'warning'
        });
        if (!ok) return;
        try {
            await api('/api/products/' + pid, {
                method: 'PUT',
                body: JSON.stringify({ clear_pack_override: true })
            });
            await refreshMasters();
            await loadProducts();
            if (typeof pkLoad === 'function') pkLoad();
            if (typeof tnLoad === 'function') tnLoad();
            await openEditProdModal(pid, false);
            toast('Pack override cleared — reverted to SKU name auto-detection.');
        } catch (err) {
            toast(err.message);
        }
    };
}

if ($('editProdForm')) {
    $('editProdForm').onsubmit = async (e) => {
        e.preventDefault();
        let pid = +$('editProdId').value;
        let payload = {
            brand: $('editProdBrand').value.trim(),
            sku: $('editProdSku').value.trim(),
            carton_price: +$('editProdCtn').value || 0,
            unit_price: +$('editProdUnit').value || 0
        };
        let rawPieces = $('editProdPieces') ? $('editProdPieces').value.trim() : '';
        let rawUnitG = $('editProdUnitG') ? $('editProdUnitG').value.trim() : '';
        if (rawPieces !== '') {
            payload.pieces = parseFloat(rawPieces);
            if (rawUnitG !== '') payload.unit_g = parseFloat(rawUnitG);
        }
        if (!payload.brand || !payload.sku) return toast('Brand and SKU description are required.');
        try {
            await api('/api/products/' + pid, { method: 'PUT', body: JSON.stringify(payload) });
            closeModal('editProdModal');
            await refreshMasters();
            await loadProducts();
            if (typeof loadDelBrands === 'function') loadDelBrands();
            if (typeof pkLoad === 'function') pkLoad();
            if (typeof tnLoad === 'function') tnLoad();
            toast('Product & tonnage pack details updated.');
        } catch (err) {
            toast(err.message);
        }
    };
}

window.deleteProduct = async (pid) => {
    let p = products.find(x => x.id === pid);
    let label = p ? `${p.brand} - ${p.sku}` : `#${pid}`;
    let ok = await showAppConfirm({
        title: 'Delete Product / SKU?',
        message: `Remove "${label}" from the product catalog?\nPast invoices containing this product will NOT be affected.`,
        confirmText: 'Delete Product',
        cancelText: 'Cancel',
        type: 'danger'
    });
    if (!ok) return;
    try {
        await api('/api/products/' + pid, { method: 'DELETE' });
        await refreshMasters();
        await loadProducts();
        if (typeof loadDelBrands === 'function') loadDelBrands();
        toast('Product deleted.');
    } catch (e) {
        toast(e.message);
    }
};

async function loadDelBrands() {
    let sel = $('delBrand');
    if (!sel) return;
    try {
        let list = await api('/api/brands');
        let cur = sel.value;
        sel.innerHTML = '<option value="">— Select Brand to Delete —</option>' +
            list.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
        sel.value = list.includes(cur) ? cur : '';
    } catch (e) { }
}

if ($('delBrandBtn')) {
    $('delBrandBtn').onclick = async () => {
        let bName = $('delBrand') ? $('delBrand').value : '';
        if (!bName) return toast('Select a brand first.');
        let ok = await showAppConfirm({
            title: 'Delete Entire Brand?',
            message: `Delete brand "${bName}" AND all of its associated SKUs/products?\nPast invoices will remain untouched.`,
            confirmText: 'Delete Brand',
            cancelText: 'Cancel',
            type: 'danger'
        });
        if (!ok) return;
        try {
            let res = await api('/api/brands?name=' + encodeURIComponent(bName), { method: 'DELETE' });
            toast(`Deleted brand "${bName}" (${res.products_removed || 0} products removed).`);
            if ($('delBrand')) $('delBrand').value = '';
            await loadDelBrands();
            await refreshMasters();
            await loadProducts();
        } catch (e) {
            toast(e.message);
        }
    };
}

// 6. Tonnage Report Controller (#subTonnageReport)
(function initTonnageReport() {
    if (!$('tnRows')) return;
    const NONE = '__none__', SIZES = [5, 10, 20, 30, 50, 100, 200, 0];
    let DATA = null, page = 1, size = 20, SORT = null;
    try { let v = parseInt(localStorage.getItem('tonPerPage'), 10); if (SIZES.indexOf(v) >= 0) size = v; } catch (e) { }
    const num = (n, d) => Number(n || 0).toLocaleString('en-PK', { minimumFractionDigits: d, maximumFractionDigits: d });
    const qty = n => Number(n || 0).toLocaleString('en-PK', { maximumFractionDigits: 2 });
    const opts = (all, list) => `<option value="">${all}</option><option value="${NONE}">(Not recorded)</option>` + list.map(x => `<option value="${esc(x)}">${esc(x)}</option>`).join('');
    const keep = (sel, html) => { let c = sel.value; sel.innerHTML = html; sel.value = [...sel.options].some(o => o.value === c) ? c : ''; };

    async function loadFilters() {
        try {
            let f = await api('/api/bill-filters');
            keep($('tnCompany'), opts('All companies', f.companies || []));
            keep($('tnBooker'), opts('All order bookers', f.bookers || []));
            let comp = $('tnCompany').value.toLowerCase(), seen = {}, names = [];
            (f.sections || []).forEach(s => {
                if (comp && comp !== NONE && (s.company || '').toLowerCase() !== comp) return;
                if (!seen[s.name]) { seen[s.name] = 1; names.push(s.name); }
            });
            keep($('tnSection'), opts('All sections', names));
        } catch (e) { }
    }

    function query(fmt) {
        let p = new URLSearchParams({ group: $('tnGroup').value, format: fmt || 'json' });
        [['tnStart', 'start'], ['tnEnd', 'end'], ['tnCustomer', 'q'], ['tnCompany', 'company'], ['tnBooker', 'booker'], ['tnSection', 'section']].forEach(x => {
            let el = $(x[0]), val = el ? el.value.trim() : '';
            if (val) p.set(x[1], val);
        });
        return p.toString();
    }

    function heads() {
        document.querySelectorAll('#tnHead th[data-sort]').forEach(th => {
            let on = SORT && SORT.key === th.getAttribute('data-sort');
            th.innerHTML = esc(th.getAttribute('data-label')) + ' <span class="ar">' + (on ? (SORT.dir === 'asc' ? '▲' : '▼') : '') + '</span>';
        });
    }

    function sorted(rows) {
        if (!SORT) return rows;
        let k = SORT.key, m = SORT.dir === 'asc' ? 1 : -1;
        return rows.slice().sort((a, b) => {
            let c = k === 'name' ? String(a.name).localeCompare(String(b.name), undefined, { numeric: true, sensitivity: 'base' }) : (a[k] - b[k]);
            return c ? c * m : String(a.name).localeCompare(String(b.name), undefined, { numeric: true, sensitivity: 'base' });
        });
    }

    if ($('tnHead')) {
        $('tnHead').onclick = e => {
            let th = e.target.closest('th[data-sort]');
            if (!th || !DATA) return;
            let k = th.getAttribute('data-sort');
            SORT = SORT && SORT.key === k ? { key: k, dir: SORT.dir === 'asc' ? 'desc' : 'asc' } : { key: k, dir: k === 'name' ? 'asc' : 'desc' };
            page = 1; draw();
        };
    }

    function draw() {
        let d = DATA, top = $('tnPgTop'), bot = $('tnPgBot'), tb = $('tnRows');
        $('tnFirstCol').setAttribute('data-label', d.label);
        heads();
        let warn = $('tnWarn');
        if (d.no_weight && d.no_weight.length) {
            warn.style.display = 'block';
            warn.innerHTML = `<b>${d.no_weight.length} SKU(s)</b> lack carton piece count/weight info and are excluded from tonnage. ` +
                `<button class="primary" type="button" id="tnGoPacks" style="padding:4px 10px;margin-left:6px;font-size:12px;">Fill Pack Sizes →</button>` +
                `<br><small>Examples: ${d.no_weight.slice(0, 4).map(m => esc(m.sku)).join(', ')}${d.no_weight.length > 4 ? ' ...' : ''}</small>`;
            $('tnGoPacks').onclick = () => {
                let b = document.querySelector('#products [data-prod-sub="subPackSizes"]');
                showTab('products');
                if (b) b.click();
            };
        } else {
            warn.style.display = 'none';
            warn.innerHTML = '';
        }
        let n = d.rows.length;
        if (!n) {
            tb.innerHTML = '<tr><td colspan="8" class="muted">No records found for this filter/date range.</td></tr>';
            $('tnFoot').innerHTML = ''; top.innerHTML = ''; bot.innerHTML = '';
            return;
        }
        let per = size || n, pages = Math.max(1, Math.ceil(n / per));
        page = Math.min(Math.max(1, page), pages);
        let from = (page - 1) * per;
        tb.innerHTML = sorted(d.rows).slice(from, from + per).map((r, i) => `
            <tr>
                <td>${from + i + 1}</td>
                <td><strong>${esc(r.name)}</strong></td>
                <td class="right">${r.bills}</td>
                <td class="right">${qty(r.ctn)}</td>
                <td class="right">${qty(r.units)}</td>
                <td class="right">${num(r.kg, 2)}</td>
                <td class="right"><strong>${num(r.tons, 3)}</strong></td>
                <td class="right">${r.share_pct}%</td>
            </tr>`).join('');
        $('tnFoot').innerHTML = `<tr><th colspan="2">Total (${n} ${d.label.toLowerCase()}${n === 1 ? '' : 's'})</th><th class="right">${d.bills}</th><th class="right">${qty(d.total_ctn)}</th><th class="right">${qty(d.total_units)}</th><th class="right">${num(d.total_kg, 2)}</th><th class="right">${num(d.total_tons, 3)}</th><th></th></tr>`;
        let nav = `<button class="secondary" type="button" data-pg="prev" ${page <= 1 ? 'disabled' : ''}>◀ Previous</button><span class="muted">Page ${page} of ${pages} (${n} rows)</span><button class="secondary" type="button" data-pg="next" ${page >= pages ? 'disabled' : ''}>Next ▶</button>`;
        top.innerHTML = `<span class="muted">Per page</span><select data-pgsize>${SIZES.map(s => `<option value="${s}" ${s === size ? 'selected' : ''}>${s || 'All'}</option>`).join('')}</select>` + nav;
        bot.innerHTML = nav;
    }

    async function load(notify = false) {
        let s = $('tnStart').value, e = $('tnEnd').value;
        if (s && e && s > e) return toast('Start date cannot be after end date.');
        const btn = $('tnShow');
        const tbody = $('tnRows');
        const sumEl = $('tnStatusSummary');
        if (btn) { btn.disabled = true; btn.textContent = 'Loading...'; }
        if (tbody) tbody.classList.add('is-loading-table');
        if (sumEl && notify) {
            sumEl.style.display = 'flex';
            sumEl.innerHTML = '<span class="muted">Calculating tonnage report...</span>';
        }
        try {
            DATA = await api('/api/reports/tonnage?' + query('json'));
            page = 1;
            draw();
            if (sumEl) {
                sumEl.style.display = 'flex';
                sumEl.innerHTML = DATA.rows.length
                    ? `<span>Showing <b>${DATA.rows.length.toLocaleString()}</b> ${esc(DATA.label.toLowerCase())}(s) · <b>${Number(DATA.bills).toLocaleString()}</b> bills</span><span>Total Weight: <b>${num(DATA.total_kg, 2)} KG</b> (${num(DATA.total_tons, 3)} Tons)</span>`
                    : '<span class="muted">No tonnage records found for this filter.</span>';
            }
            if (notify) {
                toast(DATA.rows.length
                    ? `Tonnage report loaded: ${DATA.rows.length.toLocaleString()} rows · ${num(DATA.total_tons, 3)} Tons`
                    : 'No tonnage records found for this filter.');
            }
        } catch (x) {
            $('tnRows').innerHTML = `<tr><td colspan="8" style="color:#dc2626;">${esc(x.message)}</td></tr>`;
            $('tnFoot').innerHTML = '';
            if (sumEl) { sumEl.style.display = 'none'; }
        } finally {
            if (btn) { btn.disabled = false; btn.textContent = 'Show Report'; }
            if (tbody) tbody.classList.remove('is-loading-table');
        }
    }

    [$('tnPgTop'), $('tnPgBot')].forEach(box => {
        if (!box) return;
        box.onclick = e => { let b = e.target.closest('[data-pg]'); if (!b || b.disabled || !DATA) return; page += b.getAttribute('data-pg') === 'next' ? 1 : -1; draw(); };
        box.onchange = e => { if (!e.target.hasAttribute('data-pgsize') || !DATA) return; size = parseInt(e.target.value, 10) || 0; page = 1; try { localStorage.setItem('tonPerPage', size); } catch (x) { } draw(); };
    });

    if ($('tnShow')) $('tnShow').onclick = () => load(true);
    if ($('tnGroup')) $('tnGroup').onchange = () => load(false);
    ['tnCompany', 'tnBooker', 'tnSection'].forEach(id => {
        if ($(id)) $(id).onchange = () => { if (id === 'tnCompany') loadFilters().then(() => load(false)); else load(false); };
    });
    ['tnCustomer', 'tnStart', 'tnEnd'].forEach(id => {
        if ($(id)) $(id).onkeydown = e => { if (e.key === 'Enter') load(true); };
    });
    if ($('tnClear')) $('tnClear').onclick = () => {
        ['tnStart', 'tnEnd', 'tnCustomer', 'tnCompany', 'tnBooker', 'tnSection'].forEach(id => { if ($(id)) $(id).value = ''; });
        loadFilters().then(() => load(true));
    };
    document.querySelectorAll('[data-tn]').forEach(b => {
        b.onclick = () => {
            let payload = Object.fromEntries(new URLSearchParams(query(b.getAttribute('data-tn'))));
            if (SORT) { payload.sort = SORT.key; payload.dir = SORT.dir; }
            nativeSaveFile(b, '/api/reports/tonnage/save', payload, 'Tonnage report saved');
        };
    });
    window.tnLoad = () => loadFilters().then(load);
})();

// 7. Pack Sizes Controller (#subPackSizes)
(function initPackSizes() {
    if (!$('pkRows')) return;
    let LIST = [], SAVED = [], EDIT = {}, page = 1, size = 50, Q = '', SIZES = [10, 20, 50, 100, 200, 0];
    try { let v = parseInt(localStorage.getItem('pkPerPage'), 10); if (SIZES.indexOf(v) >= 0) size = v; } catch (e) { }
    const qty = n => Number(n || 0).toLocaleString('en-PK', { maximumFractionDigits: 2 });
    const key = (b, s) => (b + '|' + s).toLowerCase();
    const say = (t, ok) => { if ($('pkMsg')) { $('pkMsg').style.color = ok === false ? '#dc2626' : '#15803d'; $('pkMsg').innerHTML = t; } };
    const filtered = () => { let q = Q.toLowerCase(); return LIST.filter(m => !q || (m.brand + ' ' + m.sku).toLowerCase().indexOf(q) >= 0); };
    const filledCount = () => Object.keys(EDIT).filter(k => String(EDIT[k].pieces || '').trim() !== '').length;

    function draw() {
        let rows = filtered(), n = rows.length, per = size || n || 1, pages = Math.max(1, Math.ceil(n / per));
        page = Math.min(Math.max(1, page), pages);
        let from = (page - 1) * per;
        if ($('pkTitle')) $('pkTitle').textContent = `Missing Pack Sizes (${LIST.length} SKU)`;
        if ($('pkSaveAll')) $('pkSaveAll').textContent = `Save All Edited Rows (${filledCount()})`;
        $('pkRows').innerHTML = n ? rows.slice(from, from + per).map((m, i) => {
            let e = EDIT[key(m.brand, m.sku)] || {}, p = e.pieces != null ? e.pieces : (m.pieces || ''), u = e.unit_g != null ? e.unit_g : (m.unit_g || ''), idx = LIST.indexOf(m);
            return `<tr>
                <td>${from + i + 1}</td>
                <td>${esc(m.brand)}</td>
                <td>${esc(m.sku)}</td>
                <td class="right">${qty(m.ctn)}</td>
                <td class="right">${qty(m.units)}</td>
                <td><input class="pk ${String(p) !== '' ? 'filled' : ''}" data-f="pieces" data-i="${idx}" type="number" min="0" step="any" value="${esc(p)}" placeholder="e.g. 12"></td>
                <td><input class="pk" data-f="unit_g" data-i="${idx}" type="number" min="0" step="any" value="${esc(u)}" placeholder="grams"></td>
                <td><button class="primary" type="button" data-save="${idx}">Save</button></td>
            </tr>`;
        }).join('') : `<tr><td colspan="8" class="muted">${LIST.length ? 'No matching SKUs found.' : 'All SKUs have valid pack sizes!'}</td></tr>`;

        let nav = `<button class="secondary" type="button" data-pg="prev" ${page <= 1 ? 'disabled' : ''}>◀ Previous</button><span class="muted">Page ${page} of ${pages} (${n} SKU)</span><button class="secondary" type="button" data-pg="next" ${page >= pages ? 'disabled' : ''}>Next ▶</button>`;
        if ($('pkPgTop')) $('pkPgTop').innerHTML = n ? `<span class="muted">Per page</span><select data-pgsize>${SIZES.map(s => `<option value="${s}" ${s === size ? 'selected' : ''}>${s || 'All'}</option>`).join('')}</select>` + nav : '';
        if ($('pkPgBot')) $('pkPgBot').innerHTML = n ? nav : '';
        if ($('pkSavedTitle')) $('pkSavedTitle').textContent = `Saved Custom Pack Sizes (${SAVED.length})`;
        if ($('pkSaved')) {
            $('pkSaved').innerHTML = SAVED.length ? SAVED.map((m, i) => `
                <tr>
                    <td>${esc(m.brand)}</td>
                    <td>${esc(m.sku)}</td>
                    <td><input class="pk" data-sf="pieces" data-s="${i}" type="number" min="0" step="any" value="${esc(m.pieces)}"></td>
                    <td><input class="pk" data-sf="unit_g" data-s="${i}" type="number" min="0" step="any" value="${esc(m.unit_g || '')}" placeholder="Auto"></td>
                    <td style="white-space:nowrap;">
                        <button class="secondary" type="button" data-upd="${i}">Update</button>
                        <button class="secondary" type="button" data-del="${i}" style="color:#dc2626;margin-left:4px;">Delete</button>
                    </td>
                </tr>`).join('') : '<tr><td colspan="5" class="muted">No custom pack sizes saved yet.</td></tr>';
        }
    }

    async function load() {
        try {
            let d = await api('/api/reports/tonnage?group=sku&format=json');
            LIST = d.no_weight || [];
            SAVED = await api('/api/tonnage/packs');
            draw();
        } catch (e) { say(esc(e.message), false); }
    }

    async function saveItems(items, okText) {
        try {
            let d = await api('/api/tonnage/packs', { method: 'POST', body: JSON.stringify({ items }) });
            items.forEach(it => delete EDIT[key(it.brand, it.sku)]);
            say(`${okText || 'Saved'}: <b>${d.saved}</b> SKU(s).` + (d.errors && d.errors.length ? '<br>' + d.errors.map(esc).join('<br>') : ''), !(d.errors && d.errors.length));
            await load();
            if (window.tnLoad) window.tnLoad();
        } catch (e) { say(esc(e.message), false); }
    }

    $('pkRows').addEventListener('input', e => {
        let t = e.target; if (t.dataset.i == null) return;
        let m = LIST[+t.dataset.i], k = key(m.brand, m.sku);
        let cur = EDIT[k] || (EDIT[k] = { brand: m.brand, sku: m.sku });
        cur[t.dataset.f] = t.value;
        if (t.dataset.f === 'pieces') t.classList.toggle('filled', t.value.trim() !== '');
        if ($('pkSaveAll')) $('pkSaveAll').textContent = `Save All Edited Rows (${filledCount()})`;
    });

    $('pkRows').addEventListener('click', e => {
        let b = e.target.closest('[data-save]'); if (!b) return;
        let m = LIST[+b.dataset.save], e2 = EDIT[key(m.brand, m.sku)] || {};
        let pieces = e2.pieces != null ? e2.pieces : (m.pieces || ''), unit = e2.unit_g != null ? e2.unit_g : (m.unit_g || '');
        if (String(pieces).trim() === '') return say('Enter "Pieces per Carton" first.', false);
        saveItems([{ brand: m.brand, sku: m.sku, pieces, unit_g: unit }], 'Saved');
    });

    if ($('pkSaveAll')) $('pkSaveAll').onclick = () => {
        let items = [];
        Object.keys(EDIT).forEach(k => {
            let e = EDIT[k];
            if (String(e.pieces || '').trim() !== '') {
                let m = LIST.find(x => key(x.brand, x.sku) === k) || {};
                items.push({ brand: e.brand, sku: e.sku, pieces: e.pieces, unit_g: e.unit_g != null ? e.unit_g : (m.unit_g || '') });
            }
        });
        if (!items.length) return say('Enter "Pieces per Carton" in at least one row.', false);
        saveItems(items, 'Batch saved');
    };

    if ($('pkSaved')) {
        $('pkSaved').addEventListener('input', e => { let t = e.target; if (t.dataset.s != null) SAVED[+t.dataset.s][t.dataset.sf] = t.value; });
        $('pkSaved').addEventListener('click', async e => {
            let u = e.target.closest('[data-upd]'), d = e.target.closest('[data-del]');
            if (u) {
                let m = SAVED[+u.dataset.upd];
                saveItems([{ brand: m.brand, sku: m.sku, pieces: m.pieces, unit_g: m.unit_g || '' }], 'Updated');
            }
            if (d) {
                let m2 = SAVED[+d.dataset.del];
                let ok = await showAppConfirm({
                    title: 'Delete Saved Pack Size?',
                    message: `Remove saved pack size for "${m2.sku}"?`,
                    confirmText: 'Delete',
                    cancelText: 'Cancel',
                    type: 'danger'
                });
                if (!ok) return;
                try {
                    await api('/api/tonnage/packs?brand=' + encodeURIComponent(m2.brand) + '&sku=' + encodeURIComponent(m2.sku), { method: 'DELETE' });
                    say('Pack size removed.');
                    await load();
                    if (window.tnLoad) window.tnLoad();
                } catch (x) { say(esc(x.message), false); }
            }
        });
    }

    [$('pkPgTop'), $('pkPgBot')].forEach(box => {
        if (!box) return;
        box.onclick = e => { let b = e.target.closest('[data-pg]'); if (!b || b.disabled) return; page += b.getAttribute('data-pg') === 'next' ? 1 : -1; draw(); };
        box.onchange = e => { if (!e.target.hasAttribute('data-pgsize')) return; size = parseInt(e.target.value, 10) || 0; page = 1; try { localStorage.setItem('pkPerPage', size); } catch (x) { } draw(); };
    });

    if ($('pkSearch')) $('pkSearch').oninput = function () { Q = this.value.trim(); page = 1; draw(); };
    if ($('pkXlsx')) $('pkXlsx').onclick = function () {
        nativeSaveFile(this, '/api/reports/tonnage/save', { group: 'sku', format: 'nopack_xlsx' }, 'Missing pack sizes Excel saved');
    };
    if ($('pkCsv')) $('pkCsv').onclick = function () {
        nativeSaveFile(this, '/api/reports/tonnage/save', { group: 'sku', format: 'nopack' }, 'Missing pack sizes CSV saved');
    };
    if ($('pkImport')) $('pkImport').onclick = async () => {
        let f = $('pkFile') ? $('pkFile').files[0] : null;
        if (!f) return say('Choose a filled Excel (.xlsx) or CSV file first.', false);
        let b = $('pkImport'); b.disabled = true; b.textContent = 'Importing...';
        try {
            let r = await fetch('/api/tonnage/packs/import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/octet-stream' },
                body: await f.arrayBuffer()
            });
            let d = await r.json();
            if (!r.ok) throw new Error(d.detail || 'Import failed');
            say(`Import completed: <b>${d.saved}</b> SKU(s) saved, ${d.skipped_blank} blank skipped.`, !d.error_count);
            $('pkFile').value = '';
            await load();
            if (window.tnLoad) window.tnLoad();
        } catch (e) { say(esc(e.message), false); }
        b.disabled = false; b.textContent = 'Import Filled File';
    };
    window.pkLoad = load;
})();

// 8. Price Structure Export Controller (Product Catalog dialog)
window.psLoadBrands = async function () {
    let sel = $('psBrand');
    if (!sel) return;
    try {
        let list = await api('/api/products'), seen = {}, cur = sel.value;
        sel.innerHTML = '<option value="">All brands</option>';
        list.forEach(p => {
            let k = (p.brand || '').toLowerCase();
            if (!k || seen[k]) return;
            seen[k] = 1;
            let o = document.createElement('option');
            o.value = p.brand; o.textContent = p.brand;
            sel.appendChild(o);
        });
        if (cur) sel.value = cur;
    } catch (e) { }
};
if ($('btnOpenPriceExport')) $('btnOpenPriceExport').onclick = async () => {
    await psLoadBrands();
    $('priceExportModal').classList.add('open');
};
function psExportPayload() {
    return {
        format: $('psFormat') ? $('psFormat').value : 'pdf',
        brand: $('psBrand') ? $('psBrand').value : ''
    };
}
if ($('psSaveAs')) $('psSaveAs').onclick = async function () {
    let btn = this;
    btn.disabled = true;
    try {
        let res = await api('/api/reports/price-structure/save', {
            method: 'POST', body: JSON.stringify(psExportPayload())
        });
        if (res.cancelled) return;
        closeModal('priceExportModal');
        toast('Price list saved: ' + res.path);
        api('/api/native/reveal-folder', { method: 'POST', body: JSON.stringify({ path: res.path }) }).catch(() => { });
    } catch (e) {
        toast('Could not save price list: ' + e.message);
    } finally {
        btn.disabled = false;
    }
};
if ($('psPrint')) $('psPrint').onclick = async function () {
    let btn = this;
    btn.disabled = true;
    try {
        let res = await api('/api/reports/price-structure/print', {
            method: 'POST', body: JSON.stringify(psExportPayload())
        });
        closeModal('priceExportModal');
        if (res.printed) {
            toast('Price list sent to the default printer.');
        } else if (res.opened) {
            toast('Direct printing is unavailable. Price list opened; print it from the document app.');
        }
    } catch (e) {
        toast('Could not print price list: ' + e.message);
    } finally {
        btn.disabled = false;
    }
};

// 9. Bill Audit Log Controller (#subAuditLog)
let auOff = 0;
const AU_LABELS = { create: 'Created', edit: 'Edited', deliver: 'Delivered', cancel: 'Cancelled' };
window.auLoad = async function (more) {
    if (more !== true) auOff = 0;
    let p = new URLSearchParams({ limit: 100, offset: auOff });
    [['q', 'auQ'], ['action', 'auAction'], ['start', 'auStart'], ['end', 'auEnd']].forEach(x => {
        let el = $(x[1]);
        if (el && el.value.trim()) p.set(x[0], el.value.trim());
    });
    try {
        let d = await api('/api/audit?' + p.toString());
        let html = (d.rows || []).map(r => `
            <tr>
                <td style="white-space:nowrap;">${esc(String(r.at || '').slice(0, 16).replace('T', ' '))}</td>
                <td><span class="au au-${esc(r.action)}">${esc(AU_LABELS[r.action] || r.action)}</span></td>
                <td style="white-space:nowrap;"><strong>${esc(r.bill_no)}</strong></td>
                <td>${esc(r.detail)}</td>
                <td>${esc(r.user || 'Desktop')}</td>
            </tr>`).join('');
        if (more === true) $('auRows').insertAdjacentHTML('beforeend', html);
        else $('auRows').innerHTML = html || '<tr><td colspan="5" class="muted">No audit entries found.</td></tr>';
        auOff += (d.rows || []).length;
        if ($('auCount')) $('auCount').textContent = d.total ? `${auOff} / ${d.total} entries` : '';
        if ($('auMore')) $('auMore').style.display = auOff < (d.total || 0) ? 'inline-block' : 'none';
    } catch (e) { toast(e.message); }
};
if ($('auGo')) $('auGo').onclick = () => auLoad(false);
if ($('auMore')) $('auMore').onclick = () => auLoad(true);
if ($('auQ')) $('auQ').addEventListener('keydown', e => { if (e.key === 'Enter') auLoad(false); });
['auAction', 'auStart', 'auEnd'].forEach(id => { if ($(id)) $(id).onchange = () => auLoad(false); });

// 10. Backup Manager Controller (#settings)
window.bkLoad = async function () {
    if (!$('bkRows')) return;
    const fmtSize = b => b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
    const fmtInterval = minutes => Number(minutes) >= 1440 ? 'Daily' : Number(minutes) >= 60 ? `Every ${Number(minutes) / 60}h` : `Every ${Number(minutes)}m`;
    try {
        let d = await api('/api/backup/list');
        if ($('bkInfo')) {
            $('bkInfo').innerHTML = `Active Backup Directory: <b>${esc(d.dir)}</b> · DB Size: ${fmtSize(d.db_size)}` +
                (d.extra_dir ? `<br>Mirror Directory: <b>${esc(d.extra_dir)}</b> ${d.extra_ok ? '<span class="ok">(Verified)</span>' : '<span class="bad">(Folder unavailable)</span>'}` : '');
        }
        if ($('bkExtra') && document.activeElement !== $('bkExtra')) $('bkExtra').value = d.extra_dir || '';
        if ($('bkInterval') && document.activeElement !== $('bkInterval')) $('bkInterval').value = String(d.interval_minutes || 30);
        $('bkRows').innerHTML = (d.files && d.files.length) ? d.files.map(f => `
            <tr>
                <td>${esc(String(f.at || '').replace('T', ' ').slice(0, 19))}</td>
                <td><span class="badge ${f.kind === 'auto' ? 'badge-blue' : 'badge-green'}">${f.kind === 'auto' ? `Auto · ${fmtInterval(d.interval_minutes || 30)}` : 'Manual'}</span></td>
                <td class="right">${fmtSize(f.size)}</td>
                <td class="right"><button type="button" class="view bk-save-btn" data-bk-name="${esc(f.name)}">Save Copy...</button></td>
            </tr>`).join('') : '<tr><td colspan="4" class="muted">No backups created yet.</td></tr>';
    } catch (e) {
        console.error('Backup list error:', e);
    }
};
if ($('bkRows') && !$('bkRows').dataset.boundSave) {
    $('bkRows').dataset.boundSave = '1';
    $('bkRows').addEventListener('click', e => {
        const b = e.target.closest('.bk-save-btn');
        if (!b || !b.dataset.bkName) return;
        nativeSaveFile(b, '/api/backup/save', { name: b.dataset.bkName }, 'Backup copy saved');
    });
}
if ($('bkNow')) $('bkNow').onclick = async function () {
    this.disabled = true;
    try {
        let r = await api('/api/backup/now', { method: 'POST', body: '{}' });
        toast(r.copy_error ? `Backup created locally, mirror failed: ${r.copy_error}` : `Database backup created successfully.`);
        await bkLoad();
    } catch (e) { toast(e.message); }
    this.disabled = false;
};
if ($('bkSave')) $('bkSave').onclick = async () => {
    try {
        await api('/api/backup/config', {
            method: 'POST',
            body: JSON.stringify({
                extra_dir: $('bkExtra') ? $('bkExtra').value.trim() : '',
                interval_minutes: Number($('bkInterval') ? $('bkInterval').value : 30)
            })
        });
        toast('Backup settings saved.');
        await bkLoad();
    } catch (e) { toast(e.message); }
};
if ($('bkImportPreview')) $('bkImportPreview').onclick = async () => {
    const file = $('bkImportFile') && $('bkImportFile').files[0];
    const box = $('bkImportPreviewBox');
    if (!file) { toast('Choose a database backup file first.'); return; }
    const btn = $('bkImportPreview');
    btn.disabled = true;
    box.style.display = 'block';
    box.innerHTML = '<span class="muted">Checking backup integrity and comparing records…</span>';
    try {
        const res = await fetch('/api/backup/import/preview', {
            method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) }, body: file
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Could not load this backup.');
        const labels = {
            bills: 'Bills', bill_lines: 'Bill lines', customers: 'Customers', products: 'Products',
            outlets: 'Outlets', sections: 'Sections', bookers: 'Bookers', brands: 'Brands',
            companies: 'Companies', sku_packs: 'SKU packs', audit_log: 'Audit entries'
        };
        const rows = Object.entries(data.counts || {}).map(([key, count]) => `<tr><td>${esc(labels[key] || key)}</td><td class="right">${Number(count).toLocaleString()}</td><td class="right">${Number((data.conflicts || {})[key] ?? '-').toLocaleString()}</td></tr>`).join('');
        const diffNote = Number(data.differing_bills || 0) > 0
            ? `<div style="margin-top:8px;padding:8px 10px;border-radius:7px;background:var(--theme-warning-soft);color:var(--theme-warning);font-size:12px;font-weight:600;">${Number(data.differing_bills).toLocaleString()} matching bill(s) have different status, customer, or amount values in this backup. Use Outer Merge to bring those updates in, or Keep Existing to skip them.</div>`
            : '';
        box.innerHTML = `<div style="padding:12px;background:var(--theme-surface-muted);border:1px solid var(--theme-border);border-radius:8px;">
            <strong>Backup checked:</strong> ${esc(data.filename)}<br><span class="muted">${esc(data.policy)}</span>
            ${diffNote}
            <div class="tablewrap" style="margin-top:10px;"><table><thead><tr><th>Data</th><th class="right">In backup</th><th class="right">Matching keys</th></tr></thead><tbody>${rows}</tbody></table></div>
            <div class="bk-merge-modes" role="radiogroup" aria-label="Database Merge Mode">
                <label class="bk-merge-option selected" data-merge-mode="current_wins">
                    <input type="radio" name="bkMergeMode" value="current_wins" checked>
                    <div>
                        <strong>Keep Existing + Add Missing</strong>
                        <small>Current bills, statuses, and master records stay untouched. Only missing items are added.</small>
                    </div>
                </label>
                <label class="bk-merge-option" data-merge-mode="backup_wins">
                    <input type="radio" name="bkMergeMode" value="backup_wins">
                    <div>
                        <strong>Outer Merge (Backup Wins Conflicts)</strong>
                        <small>Keeps current-only records, adds missing items, and updates conflicting bills/master records from this backup.</small>
                    </div>
                </label>
            </div>
            <label class="bk-merge-settings-opt" id="bkMergeSettingsWrap">
                <input type="checkbox" id="bkImportUpdateSettings">
                <span>Also overwrite Business Profile &amp; Appearance settings from backup (off by default to protect your current branding/theme)</span>
            </label>
            <div class="actions" style="justify-content:flex-end;margin-top:10px;"><button class="primary" type="button" id="bkImportMerge">Create Safety Backup &amp; Merge Missing Data</button></div>
        </div>`;

        const syncModeUI = () => {
            const chosen = (box.querySelector('input[name="bkMergeMode"]:checked') || {}).value || 'current_wins';
            box.querySelectorAll('.bk-merge-option').forEach(el => {
                el.classList.toggle('selected', el.getAttribute('data-merge-mode') === chosen);
            });
            const settingsWrap = $('bkMergeSettingsWrap');
            if (settingsWrap) settingsWrap.style.display = chosen === 'backup_wins' ? 'flex' : 'none';
            const btnEl = $('bkImportMerge');
            if (btnEl) {
                btnEl.textContent = chosen === 'backup_wins'
                    ? 'Create Safety Backup & Run Outer Merge'
                    : 'Create Safety Backup & Merge Missing Data';
            }
        };
        box.querySelectorAll('input[name="bkMergeMode"]').forEach(r => r.addEventListener('change', syncModeUI));
        syncModeUI();

        $('bkImportMerge').onclick = async () => {
            const chosen = (box.querySelector('input[name="bkMergeMode"]:checked') || {}).value || 'current_wins';
            const updateSettings = chosen === 'backup_wins' && !!($('bkImportUpdateSettings') && $('bkImportUpdateSettings').checked);
            const ok = await showAppConfirm({
                title: chosen === 'backup_wins' ? 'Run Outer Merge (Backup Wins)?' : 'Merge missing backup data?',
                message: chosen === 'backup_wins'
                    ? `Backup file: ${data.filename}\n\nLive-only records stay intact, missing records will be added, and matching conflicts (such as updated bill status, totals, outlets, or products) will be updated from the backup.${updateSettings ? '\n\nApp & Business settings will also be updated from the backup.' : '\n\nCurrent Business Profile & UI settings will remain protected.'}\n\nA verified safety backup will be created before merging.`
                    : `Backup file: ${data.filename}\n\nExisting bills and matching master records will stay as they are. Only missing records will be added. A verified safety backup will be created before the merge.`,
                confirmText: chosen === 'backup_wins' ? 'Create Backup & Outer Merge' : 'Create Backup & Merge',
                cancelText: 'Go Back',
                type: 'warning'
            });
            if (!ok) return;
            const mergeBtn = $('bkImportMerge'); mergeBtn.disabled = true;
            try {
                const merged = await api('/api/backup/import/merge', {
                    method: 'POST',
                    body: JSON.stringify({ token: data.token, mode: chosen, update_settings: updateSettings })
                });
                const addedTotal = Object.values(merged.added || {}).reduce((sum, n) => sum + Number(n || 0), 0);
                const updatedTotal = Object.values(merged.updated || {}).reduce((sum, n) => sum + Number(n || 0), 0);
                toast(`${chosen === 'backup_wins' ? 'Outer merge' : 'Merge'} complete: ${addedTotal.toLocaleString()} added, ${updatedTotal.toLocaleString()} updated. Safety backup: ${merged.safety_backup}`);
                box.style.display = 'none'; box.innerHTML = '';
                $('bkImportFile').value = '';
                await bkLoad(); await loadSettings();
            } catch (e) { mergeBtn.disabled = false; toast(e.message); }
        };
    } catch (e) {
        box.innerHTML = `<span class="bad">${esc(e.message)}</span>`;
    } finally { btn.disabled = false; }
};

// 11. Native Unified EPR Recovery AutoPilot Controller (#autopilot)
let apEntries = [];
let apIsRunning = false;
let apIsPaused = false;
let apMockServerUp = false;
let apLastEventId = null;
let apPollTimer = null;
let apPollBusy = false;

window.apCall = async function (method, args = []) {
    let r = await fetch('/api/autopilot/call/' + encodeURIComponent(method), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ args })
    });
    let d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((d && d.detail) || `AutoPilot RPC error (${r.status})`);
    return d;
};

window.apLog = function (msg, level = 'info') {
    let tb = $('apTerminalBody');
    if (!tb) return;
    while (tb.children.length >= 800) tb.removeChild(tb.firstChild);
    let div = document.createElement('div');
    div.className = 'ap-log-line';
    let t = new Date().toLocaleTimeString();
    div.innerHTML = `<span class="ap-log-time">[${esc(t)}]</span><span class="ap-log-${esc(level)}">${esc(msg)}</span>`;
    tb.appendChild(div);
    apUpdateLogCount();
    tb.scrollTop = tb.scrollHeight;
};

function apUpdateLogCount() {
    let tb = $('apTerminalBody'), count = $('apLogCount');
    if (!tb || !count) return;
    let total = tb.querySelectorAll('.ap-log-line').length;
    count.textContent = `${total} ${total === 1 ? 'log' : 'logs'}`;
}

function apSetLogsCollapsed(collapsed, persist = true) {
    let panel = $('apTerminalPanel'), body = $('apTerminalBody'), btn = $('apBtnToggleLogs');
    if (!panel || !body || !btn) return;
    panel.classList.toggle('logs-collapsed', collapsed);
    body.hidden = collapsed;
    btn.textContent = collapsed ? 'Show Logs' : 'Hide Logs';
    btn.setAttribute('aria-expanded', String(!collapsed));
    if (persist) {
        try { localStorage.setItem('wt-ap-logs-collapsed', collapsed ? '1' : '0'); } catch (e) { }
    }
}

async function apCopyLogs() {
    let tb = $('apTerminalBody');
    if (!tb) return;
    let content = Array.from(tb.querySelectorAll('.ap-log-line'))
        .map(line => line.innerText.trim())
        .filter(Boolean)
        .join('\n');
    if (!content) return toast('There are no logs to copy.');
    try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(content);
        } else {
            throw new Error('Clipboard API unavailable');
        }
        toast('Automation logs copied to clipboard.');
    } catch (e) {
        let helper = document.createElement('textarea');
        helper.value = content;
        helper.setAttribute('readonly', '');
        helper.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0;';
        document.body.appendChild(helper);
        helper.select();
        let copied = false;
        try { copied = document.execCommand('copy'); } catch (copyErr) { }
        helper.remove();
        toast(copied ? 'Automation logs copied to clipboard.' : 'Could not access the clipboard. Select and copy the log text manually.');
    }
}

function apSetLocked(locked) {
    ['apBtnStep1', 'apBtnStep2', 'apBtnClearCache', 'apBtnBrowse', 'apRecentSelect',
        'apBtnTemplate', 'apBtnAiHeader', 'apEnvSelect', 'apAmountColSelect',
        'apSectionInput', 'apSpeedSelect'].forEach(id => {
            if ($(id)) $(id).disabled = locked;
        });
}

function apResetButtons() {
    apIsRunning = false;
    apIsPaused = false;
    apSetLocked(false);
    if ($('apBtnPause')) { $('apBtnPause').disabled = true; $('apBtnPause').textContent = 'Pause'; }
    if ($('apBtnStop')) $('apBtnStop').disabled = true;
}

function apRenderQueue(entries) {
    let tbody = $('apQueueBody');
    if (!tbody) return;
    if (!entries || !entries.length) {
        tbody.innerHTML = '<tr><td colspan="4" class="muted" style="text-align:center;padding:28px;">No entries found in queue. Load a recovery Excel file or switch to Remaining (PKR).</td></tr>';
        if ($('apKpiTotal')) $('apKpiTotal').textContent = '0';
        if ($('apKpiProcessed')) $('apKpiProcessed').textContent = '0';
        if ($('apKpiSuccess')) $('apKpiSuccess').textContent = '0';
        if ($('apKpiFailed')) $('apKpiFailed').textContent = '0';
        if ($('apKpiAmount')) $('apKpiAmount').textContent = 'PKR 0';
        if ($('apProgressFill')) $('apProgressFill').style.width = '0%';
        if ($('apProgressText')) $('apProgressText').textContent = '0%';
        return;
    }
    let tot = 0;
    tbody.innerHTML = entries.map((e, idx) => {
        let amt = Number(e.amount || 0);
        tot += amt;
        return `<tr id="apRow-${idx + 1}">
            <td style="text-align:center;color:var(--muted);font-weight:600;">#${idx + 1}</td>
            <td><strong>${esc(e.shop_name || 'Unknown')}</strong></td>
            <td class="right">PKR ${amt.toLocaleString()}</td>
            <td style="text-align:center;"><span class="st st-pending">Ready</span></td>
        </tr>`;
    }).join('');
    if ($('apKpiTotal')) $('apKpiTotal').textContent = String(entries.length);
    if ($('apKpiProcessed')) $('apKpiProcessed').textContent = '0';
    if ($('apKpiSuccess')) $('apKpiSuccess').textContent = '0';
    if ($('apKpiFailed')) $('apKpiFailed').textContent = '0';
    if ($('apKpiAmount')) $('apKpiAmount').textContent = 'PKR ' + tot.toLocaleString();
    if ($('apProgressFill')) $('apProgressFill').style.width = '0%';
    if ($('apProgressText')) $('apProgressText').textContent = '0%';
}

function apFilterQueue() {
    let q = $('apShopSearch') ? $('apShopSearch').value.toLowerCase().trim() : '';
    document.querySelectorAll('#apQueueBody tr').forEach(tr => {
        tr.style.display = !q || tr.textContent.toLowerCase().includes(q) ? '' : 'none';
    });
}

function apUpdateStatusBanner(state, message, url) {
    let b = $('apStatusBanner'), dot = $('apStatusDot'), title = $('apStatusTitle'), det = $('apStatusDetail');
    if (!b || !dot || !title || !det) return;
    b.className = 'ap-status-banner';
    dot.className = 'ap-status-dot';
    if (state === 'waiting_login') {
        b.classList.add('waiting'); dot.classList.add('waiting');
        title.textContent = 'WAITING FOR SIGN-IN';
        det.textContent = message || 'Please log in via the browser window';
    } else if (state === 'ready_section') {
        b.classList.add('ready'); dot.classList.add('ready');
        title.textContent = 'READY ON TARGET SECTION';
        det.textContent = message || url || 'Active section page ready';
    } else if (state === 'running') {
        b.classList.add('running'); dot.classList.add('running');
        title.textContent = 'AUTOMATION ACTIVE';
        det.textContent = message || 'Processing payments...';
    } else if (state === 'logged_in') {
        b.classList.add('ready'); dot.classList.add('ready');
        title.textContent = 'SIGNED IN';
        det.textContent = message || 'Navigate to section or click Step 2';
    } else if (state === 'paused') {
        b.classList.add('waiting'); dot.classList.add('waiting');
        title.textContent = 'PAUSED';
        det.textContent = message || 'Automation is paused';
        apIsPaused = true;
        if ($('apBtnPause')) $('apBtnPause').textContent = 'Resume';
    } else {
        dot.classList.add('idle');
        title.textContent = 'BROWSER IDLE';
        det.textContent = message || 'Click Step 1 to open browser & sign in.';
    }
}

const AP_SVG_PLAY = '<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg>';
const AP_SVG_CHECK = '<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg>';

function apApplySavedTargetEnv(envValue) {
    let sel = $('apEnvSelect');
    if (!sel) return;
    let clean = (envValue === 'live' || envValue === 'test') ? envValue : null;
    if (!clean) {
        try {
            let stored = localStorage.getItem('wt-ap-target-env');
            if (stored === 'live' || stored === 'test') clean = stored;
        } catch (e) { }
    }
    if (clean && sel.value !== clean) {
        sel.value = clean;
    }
    try { localStorage.setItem('wt-ap-target-env', sel.value); } catch (e) { }
}

window.apApplyState = function (data) {
    if (!data) return;
    if (data.target_env) apApplySavedTargetEnv(data.target_env);
    if ($('apFileDisplay')) $('apFileDisplay').textContent = data.filename ? `Active File: ${data.filename}` : 'No recovery workbook loaded yet.';
    let meta = data.metadata || {};
    if ($('apBadgeSection')) $('apBadgeSection').textContent = `Section: ${meta.section_name || 'None'}`;
    if ($('apBadgeSales')) $('apBadgeSales').textContent = `Salesperson: ${meta.salesperson || 'None'}`;
    if ($('apBadgeShops')) $('apBadgeShops').textContent = `Total Shops: ${meta.total_shops_reported || (data.entries ? data.entries.length : 0)}`;
    if ($('apBadgeDate')) $('apBadgeDate').textContent = `Date: ${meta.report_date || 'None'}`;
    if (meta.suggested_section_id && $('apSectionInput')) $('apSectionInput').value = meta.suggested_section_id;

    let colSel = $('apAmountColSelect');
    let curVal = data.selected_column || 'Payments (PKR)';
    if (colSel && data.available_columns && data.available_columns.length) {
        colSel.innerHTML = data.available_columns.map(col =>
            `<option value="${esc(col)}" ${col === curVal ? 'selected' : ''}>Column: ${esc(col)}${col === 'Payments (PKR)' ? ' [Default]' : ''}</option>`
        ).join('');
    }
    apEntries = data.entries || [];
    apRenderQueue(apEntries);
    apFilterQueue();

    if ($('apColAlertBanner')) {
        $('apColAlertBanner').style.display = (curVal.includes('Payment') && apEntries.length === 0 && data.file_path) ? 'flex' : 'none';
    }
    if ($('apCheckpointBanner')) {
        if (data.checkpoint && data.checkpoint.completed_count > 0) {
            $('apCheckpointBanner').style.display = 'flex';
            $('apCheckpointText').textContent = `Saved Checkpoint: ${data.checkpoint.completed_count} of ${data.checkpoint.total_shops} shops recorded (${data.checkpoint.last_updated || 'recent'}).`;
        } else {
            $('apCheckpointBanner').style.display = 'none';
        }
    }
    if (data.dynamic_prompt && $('apPromptViewer')) $('apPromptViewer').textContent = data.dynamic_prompt;
    if (data.browser_state) apUpdateStatusBanner(data.browser_state, data.status_message, data.active_url);
};

async function apRefreshRecentFiles() {
    let sel = $('apRecentSelect');
    if (!sel) return;
    try {
        let rows = await api('/api/recovery/history');
        let cur = sel.value;
        sel.innerHTML = '<option value="">— Quick-Load Formatted Recovery Report —</option>' +
            (rows || []).map(r => `<option value="${esc(r.path)}">${esc(r.name)} (${esc(r.mtime)})</option>`).join('');
        if (cur) sel.value = cur;
    } catch (e) { }
}

function apHandleEvent(e) {
    if (e.type === 'log') apLog(e.message, e.level);
    else if (e.type === 'state') apUpdateStatusBanner(e.state, e.message, e.url);
    else if (e.type === 'progress') {
        let cur = +e.current || 0, tot = Math.max(1, +e.total || 1);
        if ($('apKpiProcessed')) $('apKpiProcessed').textContent = String(cur);
        let pct = Math.round((cur / tot) * 100);
        if ($('apProgressFill')) $('apProgressFill').style.width = pct + '%';
        if ($('apProgressText')) $('apProgressText').textContent = pct + '%';
        if (e.status === 'SUCCESS') {
            if ($('apKpiSuccess')) $('apKpiSuccess').textContent = String((parseInt($('apKpiSuccess').textContent) || 0) + 1);
        } else {
            if ($('apKpiFailed')) $('apKpiFailed').textContent = String((parseInt($('apKpiFailed').textContent) || 0) + 1);
        }
        let row = $('apRow-' + cur);
        if (row) {
            let stSpan = row.querySelector('.st');
            if (stSpan) {
                stSpan.className = e.status === 'SUCCESS' ? 'st st-delivered' : 'st st-cancelled';
                stSpan.textContent = e.status === 'SUCCESS' ? 'Done' : e.status;
            }
        }
    } else if (e.type === 'finished') {
        apResetButtons();
        apLog('Automation finished. Audit report: ' + e.path, 'success');
        toast('AutoPilot finished! Audit report saved.');
    }
}

async function apPollEvents() {
    if (apPollBusy) return;
    let tabActive = $('autopilot') && $('autopilot').classList.contains('show');
    if (!tabActive && !apIsRunning) return;
    apPollBusy = true;
    try {
        let d = await api('/api/autopilot/events?since=' + (apLastEventId === null ? 1000000000 : apLastEventId));
        apLastEventId = d.last_id;
        (d.events || []).forEach(apHandleEvent);
    } catch (e) { }
    apPollBusy = false;
}

window.apOnTabEnter = async function () {
    apRefreshRecentFiles();
    try {
        let st = await apCall('get_current_state', []);
        apApplyState(st);
    } catch (e) { }
    if (!apPollTimer) {
        apPollEvents();
        apPollTimer = setInterval(apPollEvents, 700);
    }
};

// AutoPilot Controls Bindings
if ($('apShopSearch')) $('apShopSearch').oninput = apFilterQueue;
if ($('apBtnClearLogs')) $('apBtnClearLogs').onclick = () => {
    if ($('apTerminalBody')) $('apTerminalBody').innerHTML = '';
    apUpdateLogCount();
};
if ($('apBtnCopyLogs')) $('apBtnCopyLogs').onclick = apCopyLogs;
if ($('apBtnToggleLogs')) $('apBtnToggleLogs').onclick = () => {
    let body = $('apTerminalBody');
    apSetLogsCollapsed(body ? !body.hidden : false);
};
try { apSetLogsCollapsed(localStorage.getItem('wt-ap-logs-collapsed') === '1', false); } catch (e) { }
apUpdateLogCount();
async function apLoadRecentReport(path) {
    if (!path) return;
    try {
        let res = await apCall('load_file', [path]);
        if (res && res.success) { apApplyState(res.data); apLog('Loaded: ' + res.data.filename, 'success'); toast('Report loaded: ' + res.data.filename); }
        else toast(res.error || 'Load failed');
    } catch (e) { toast(e.message); }
}

if ($('apRecentSelect')) $('apRecentSelect').onchange = () => {
    if (apIsRunning) return;
    let path = $('apRecentSelect').value;
    if (path) apLoadRecentReport(path);
};
if ($('apEnvSelect')) {
    apApplySavedTargetEnv();
    $('apEnvSelect').onchange = async () => {
        let env = $('apEnvSelect').value === 'live' ? 'live' : 'test';
        try { localStorage.setItem('wt-ap-target-env', env); } catch (e) { }
        try { await apCall('set_target_env', [env]); } catch (e) { }
        apLog(`Target environment remembered: ${env === 'test' ? 'Test Simulator (127.0.0.1:5000)' : 'Live Production (awan-traders.com)'}`, 'info');
    };
}
if ($('apBtnBrowse')) $('apBtnBrowse').onclick = async () => {
    if (apIsRunning) return;
    try {
        apLog('Opening Excel file picker...', 'info');
        let res = await apCall('browse_file', []);
        if (res && res.success) { apApplyState(res.data); apLog(`Loaded: ${res.data.filename} (${res.data.entries.length} entries)`, 'success'); toast('Loaded: ' + res.data.filename); }
        else if (res && res.error) toast(res.error);
    } catch (e) { toast(e.message); }
};
if ($('apBtnTemplate')) $('apBtnTemplate').onclick = async () => {
    if (apIsRunning) return;
    try {
        let res = await apCall('create_sample_template', []);
        if (res && res.success) { apApplyState(res.data); toast('Sample template created & loaded.'); }
    } catch (e) { toast(e.message); }
};
if ($('apAmountColSelect')) $('apAmountColSelect').onchange = async () => {
    if (apIsRunning) return;
    try {
        let res = await apCall('change_amount_column', [$('apAmountColSelect').value]);
        if (res && res.success) apApplyState(res.data);
    } catch (e) { toast(e.message); }
};
if ($('apBtnSwitchRemaining')) $('apBtnSwitchRemaining').onclick = async () => {
    if (apIsRunning || !$('apAmountColSelect')) return;
    let opt = [...$('apAmountColSelect').options].find(o => o.value.includes('Remaining'));
    if (opt) { $('apAmountColSelect').value = opt.value; $('apAmountColSelect').onchange(); }
};
if ($('apBtnServerToggle')) $('apBtnServerToggle').onclick = async function () {
    if (apMockServerUp) return toast('Test Simulator is already running on 127.0.0.1:5000');
    this.textContent = 'Starting...';
    try {
        let res = await apCall('start_mock_server', []);
        if (res && res.success) {
            apMockServerUp = true;
            this.innerHTML = `${AP_SVG_CHECK} Test Server Active (5000)`;
            this.classList.add('btn-green');
            apLog('Test Simulator running at http://127.0.0.1:5000', 'success');
            toast('Test Simulator started on port 5000.');
        }
    } catch (e) { this.innerHTML = `${AP_SVG_PLAY} Start Test Server`; toast(e.message); }
};
if ($('apBtnStep1')) $('apBtnStep1').onclick = async function () {
    if (apIsRunning) return;
    this.disabled = true;
    try {
        apLog('Launching browser for sign-in...', 'info');
        await apCall('open_browser', [$('apEnvSelect').value, $('apSectionInput').value]);
    } catch (e) { toast(e.message); }
    setTimeout(() => { if (!apIsRunning) this.disabled = false; }, 1200);
};
async function apRunBatch(modeMethod) {
    if (apIsRunning) return;
    if (!apEntries.length) return toast('Queue is empty. Load a recovery file or select a populated amount column.');
    let env = $('apEnvSelect').value, sec = $('apSectionInput').value, delay = parseFloat($('apSpeedSelect').value), col = $('apAmountColSelect').value;
    apIsRunning = true;
    apSetLocked(true);
    if ($('apBtnPause')) $('apBtnPause').disabled = false;
    if ($('apBtnStop')) $('apBtnStop').disabled = false;
    if ($('apCheckpointBanner')) $('apCheckpointBanner').style.display = 'none';
    if (modeMethod !== 'resume_automation') apRenderQueue(apEntries);
    try {
        let res = await apCall(modeMethod, [env, sec, delay, col]);
        if (res && res.success === false) { toast(res.error || 'Could not start automation'); apResetButtons(); }
    } catch (e) { apLog('Start error: ' + e.message, 'error'); apResetButtons(); }
}
if ($('apBtnStep2')) $('apBtnStep2').onclick = () => apRunBatch('start_automation');
if ($('apBtnResume')) $('apBtnResume').onclick = () => apRunBatch('resume_automation');
if ($('apBtnRestart')) $('apBtnRestart').onclick = async () => {
    let ok = await showAppConfirm({
        title: 'Restart Batch from Zero?',
        message: 'Clear saved checkpoint progress and re-enter payments for ALL shops from #1?',
        confirmText: 'Restart from Zero',
        cancelText: 'Cancel',
        type: 'warning'
    });
    if (ok) apRunBatch('restart_automation');
};
if ($('apBtnDiscardCp')) $('apBtnDiscardCp').onclick = async () => {
    try {
        await apCall('discard_checkpoint', []);
        if ($('apCheckpointBanner')) $('apCheckpointBanner').style.display = 'none';
        toast('Checkpoint dismissed.');
    } catch (e) { toast(e.message); }
};
if ($('apBtnPause')) $('apBtnPause').onclick = async () => {
    try {
        let res = await apCall('toggle_pause', []);
        apIsPaused = (res && typeof res.paused === 'boolean') ? res.paused : !apIsPaused;
        $('apBtnPause').textContent = apIsPaused ? 'Resume' : 'Pause';
        apLog(apIsPaused ? 'Automation paused.' : 'Automation resumed.', 'warning');
    } catch (e) { toast(e.message); }
};
if ($('apBtnStop')) $('apBtnStop').onclick = async () => {
    try {
        await apCall('stop_automation', []);
        apResetButtons();
        apLog('Automation stopped by operator.', 'warning');
        apOnTabEnter();
    } catch (e) { toast(e.message); }
};
if ($('apBtnClearCache')) $('apBtnClearCache').onclick = async () => {
    try {
        let r = await apCall('clear_browser_cache', []);
        apLog((r && r.success === false) ? (r.error || 'Could not clear cache.') : 'Browser cache cleared for fresh login.', 'info');
    } catch (e) { toast(e.message); }
};
if ($('apBtnSigninHist')) $('apBtnSigninHist').onclick = async () => {
    try {
        let r = await apCall('get_signin_history', []);
        let list = (r && r.logins) || [];
        if (!list.length) return toast('No remembered sign-in emails yet.');
        list.forEach(i => apLog(`Remembered Sign-In: ${i.email} (${i.count || 1}x)`, 'info'));
        let ok = await showAppConfirm({
            title: 'Remembered Sign-In History',
            message: `Saved login(s):\n${list.map(i => '- ' + i.email).join('\n')}\n\nClear saved sign-in history?`,
            confirmText: 'Clear History',
            cancelText: 'Keep',
            type: 'warning'
        });
        if (ok) {
            await apCall('forget_signin_history', []);
            toast('Sign-in history cleared.');
        }
    } catch (e) { toast(e.message); }
};
if ($('apBtnExportAudit')) $('apBtnExportAudit').onclick = async () => {
    try {
        let res = await apCall('export_audit_report', []);
        if (res && res.path) { apLog('Audit exported: ' + res.path, 'success'); toast('Audit Excel exported!'); api('/api/native/reveal-folder', { method: 'POST', body: JSON.stringify({ path: res.path }) }).catch(() => { }); }
        else toast('No audit records generated yet.');
    } catch (e) { toast(e.message); }
};

// AI Copilot Modal
function openApAiModal(tabNum = 1) {
    if (apIsRunning || !$('apAiModal')) return;
    $('apAiModal').classList.add('open');
    if ($('apAiTab1Btn')) $('apAiTab1Btn').classList.toggle('active', tabNum === 1);
    if ($('apAiTab2Btn')) $('apAiTab2Btn').classList.toggle('active', tabNum === 2);
    if ($('apAiTab1')) $('apAiTab1').style.display = tabNum === 1 ? 'grid' : 'none';
    if ($('apAiTab2')) $('apAiTab2').style.display = tabNum === 2 ? 'grid' : 'none';
}
if ($('apBtnAiHeader')) $('apBtnAiHeader').onclick = () => openApAiModal(1);
if ($('apBtnAlertAi')) $('apBtnAlertAi').onclick = () => openApAiModal(1);
if ($('apAiTab1Btn')) $('apAiTab1Btn').onclick = () => openApAiModal(1);
if ($('apAiTab2Btn')) $('apAiTab2Btn').onclick = () => openApAiModal(2);
if ($('apBtnCopyPrompt')) $('apBtnCopyPrompt').onclick = () => {
    let txt = $('apPromptViewer') ? $('apPromptViewer').textContent : '';
    if (!txt) return;
    navigator.clipboard.writeText(txt).then(() => {
        if ($('apCopyStatus')) { $('apCopyStatus').textContent = 'Copied to clipboard!'; setTimeout(() => $('apCopyStatus').textContent = '', 3000); }
        toast('AI prompt copied to clipboard.');
    });
};
if ($('apBtnApplyAi')) $('apBtnApplyAi').onclick = async () => {
    let raw = $('apAiResponseInput') ? $('apAiResponseInput').value.trim() : '';
    if (!raw) return toast('Paste the AI JSON response first.');
    try {
        let res = await apCall('apply_ai_payments', [raw]);
        if (res && res.success) {
            apApplyState(res.data);
            closeModal('apAiModal');
            toast(`Updated ${res.matched_count} shop payment(s)!`);
            apLog(`AI Copilot applied ${res.matched_count} entries (PKR ${Number(res.total_amount || 0).toLocaleString()}).`, 'success');
        } else {
            toast('AI Fill failed: ' + (res.error || 'Invalid data'));
        }
    } catch (e) { toast(e.message); }
};

