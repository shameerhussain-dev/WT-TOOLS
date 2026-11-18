const $ = id => document.getElementById(id);
let products = [], brands = [], customerSuggestionsList = [], distCompanies = [], distSections = [], distBookers = [];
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

function showTab(t) {
    document.querySelectorAll('.tab').forEach(x => x.classList.remove('show'));
    let target = $(t);
    if (target) target.classList.add('show');
    document.querySelectorAll('.nav').forEach(x => x.classList.toggle('active', x.dataset.tab === t));

    let titles = {
        dashboard: 'Business Dashboard',
        invoice: 'New Invoice',
        history: 'Bill History',
        customers: 'Customer Accounts & History',
        distribution: 'Distribution Network',
        products: 'Products & Prices',
        reports: 'Sales Reports',
        recovery: 'Salesman Recovery',
        settings: 'System Settings'
    };
    $('pageTitle').textContent = titles[t] || 'Business Suite';

    if (t === 'dashboard') loadDashboard();
    if (t === 'history') { loadBillFilterOptions(); loadHistory(); }
    if (t === 'customers') loadCustomers();
    if (t === 'distribution') { loadOutlets(); loadDistributionMasters(); }
    if (t === 'products') loadProducts();
    if (t === 'reports') { loadBillFilterOptions(); loadSummary(); loadCustomerReport(); }
    if (t === 'recovery') loadRecoveryTab();
    if (t === 'settings') loadSettings();
}

document.querySelectorAll('.nav').forEach(b => b.onclick = () => showTab(b.dataset.tab));
if ($('billDate')) $('billDate').value = new Date().toISOString().slice(0, 10);

function closeModal(id) {
    let el = $(id);
    if (el) el.classList.remove('open');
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

    function selectCustomer(cust) {
        if (!cust) return;
        input.value = cust.name;
        selectedOutletId = (cust.id && cust.cust_code !== undefined) ? (+cust.id || 0) : 0;
        if (cust.address) $('address').value = cust.address;
        if ($('invCustCode')) $('invCustCode').value = cust.cust_code || cust.code || '';
        if ($('invSection')) $('invSection').value = cust.section || '';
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
            } catch (err) {}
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

function addLine(prefill = null) {
    let tr = document.createElement('tr'), n = 'p' + Date.now() + Math.random().toString(16).slice(2);
    tr.innerHTML = `
        <td class="sr"></td>
        <td><input class="brand" list="${n}b" placeholder="Type brand"><datalist id="${n}b">${brands.map(b => `<option value="${esc(b)}"></option>`).join('')}</datalist></td>
        <td><input class="sku" list="${n}s" placeholder="Type SKU"><datalist id="${n}s"></datalist></td>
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
    function fill() {
        let q = brand.value.trim().toLowerCase();
        tr.querySelector('datalist[id$="s"]').innerHTML = products.filter(p => !q || p.brand.toLowerCase().includes(q)).map(p => `<option value="${esc(p.sku)}"></option>`).join('');
    }
    function find() {
        let sVal = sku.value.trim().toLowerCase();
        if (!sVal) return null;
        return products.find(p => p.sku.toLowerCase() === sVal && (!brand.value.trim() || p.brand.toLowerCase() === brand.value.trim().toLowerCase()))
            || products.find(p => p.sku.toLowerCase() === sVal);
    }
    function apply(preserveExistingPrices = false) {
        let p = find();
        if (p) {
            brand.value = p.brand;
            sku.value = p.sku;
            tr.dataset.pid = p.id;
            tr.dataset.brand = p.brand;
            tr.dataset.sku = p.sku;
            if (!preserveExistingPrices) syncPrices(true);
        } else {
            delete tr.dataset.pid;
            if (!preserveExistingPrices) {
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
    brand.oninput = () => { fill(); tr.dataset.brand = brand.value.trim(); if (sku.value) apply(false); };
    sku.oninput = () => {
        let p = find();
        if (p) {
            apply(false);
        } else {
            delete tr.dataset.pid;
            tr.dataset.sku = sku.value.trim();
            tr.dataset.brand = brand.value.trim();
            recalc();
        }
    };
    sku.onchange = () => apply(false);
    sku.onblur = () => { if (sku.value) apply(true); };
    cpEl.oninput = recalc; upEl.oninput = recalc;
    cqEl.oninput = () => { syncPrices(false); recalc(); };
    uqEl.oninput = () => { syncPrices(false); recalc(); };
    tr.querySelector('.delete').onclick = () => { tr.remove(); renumber(); recalc(); };

    if (prefill && typeof prefill === 'object') {
        brand.value = prefill.brand || '';
        sku.value = prefill.sku || '';
        tr.dataset.brand = prefill.brand || '';
        tr.dataset.sku = prefill.sku || '';
        fill();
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
async function loadProducts() {
    let rows = await api('/api/products?q=' + encodeURIComponent($('productSearch').value || ''));
    $('productRows').innerHTML = rows.map(p => `
        <tr>
            <td>${esc(p.brand)}</td>
            <td>${esc(p.sku)}</td>
            <td><input class="pc" type="number" step="any" value="${p.carton_price}"></td>
            <td><input class="pu" type="number" step="any" value="${p.unit_price}"></td>
            <td><button class="view" onclick="savePrice(${p.id},this)">Save</button></td>
        </tr>
    `).join('');
}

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
        $('newBrand').value = ''; await refreshMasters(); toast('Brand added');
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

async function loadCustomerReport() {
    let s = $('repStart').value, e = $('repEnd').value;
    if (s && e && s > e) return toast('Start date cannot be after end date.');
    let group = $('repGroup') ? $('repGroup').value : 'customer';
    let p = new URLSearchParams({ group });
    if (s) p.set('start', s);
    if (e) p.set('end', e);
    let q = $('repCustomer').value.trim();
    if (q) p.set('q', q);
    if ($('repCompany') && $('repCompany').value) p.set('company', $('repCompany').value);
    if ($('repBooker') && $('repBooker').value) p.set('booker', $('repBooker').value);
    if ($('repSection') && $('repSection').value) p.set('section', $('repSection').value);

    if ($('repGroupColHeader')) $('repGroupColHeader').textContent = REP_GROUP_LABELS[group] || 'Customer Name';

    try {
        let d = await api('/api/reports/customer-sales?' + p);
        custReport = d;
        $('custReportRows').innerHTML = d.rows.map((x, i) => `
            <tr>
                <td>${i + 1}</td>
                <td>${esc(x.customer)}</td>
                <td class="right">${x.bills}</td>
                <td class="right">${money(x.total_sales)}</td>
                <td class="right">${x.share_pct}%</td>
                <td>${esc(x.last_bill_date)}</td>
            </tr>
        `).join('') || '<tr><td colspan="6" class="muted">No records found for this filter.</td></tr>';
        let plural = REP_GROUP_PLURALS[group] || 'items';
        $('custReportFoot').innerHTML = d.rows.length ? `<tr><th colspan="2">Total (${d.customers} ${plural})</th><th class="right">${d.bills}</th><th class="right">${money(d.grand_total)}</th><th colspan="2"></th></tr>` : '';
    } catch (x) { toast(x.message); }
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

if ($('showCustReport')) $('showCustReport').onclick = loadCustomerReport;
if ($('clearRep')) $('clearRep').onclick = () => {
    $('repStart').value = '';
    $('repEnd').value = '';
    $('repCustomer').value = '';
    if ($('repGroup')) $('repGroup').value = 'customer';
    if ($('repCompany')) $('repCompany').value = '';
    if ($('repBooker')) $('repBooker').value = '';
    fillCascadingSections('rep');
    if ($('repSection')) $('repSection').value = '';
    loadCustomerReport();
};
if ($('csvCustReport')) $('csvCustReport').onclick = exportCustomerSalesCsv;
if ($('repCustomer')) $('repCustomer').onkeydown = e => { if (e.key === 'Enter') loadCustomerReport(); };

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
                    <td class="right">
                        <button class="view" onclick="openFile('${encodeURIComponent(r.path)}')">Open Excel</button>
                        <button class="secondary" style="padding:6px 10px;font-size:12px;margin-left:6px;" onclick="openFolder()">Folder</button>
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
            if ($('setRetentionPolicy')) $('setRetentionPolicy').value = s.business.bill_retention_period || '3';
            if ($('setAutoCleanOnStartup')) $('setAutoCleanOnStartup').checked = (s.business.auto_clean_on_startup === 'true');
        }

        // Urdu toggle & Master storage dir
        if ($('setShowUrdu')) $('setShowUrdu').checked = Boolean(s.show_urdu);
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
        let res = await api(`/api/settings/invoice-template-preview?template=thermal&roll_mm=${encodeURIComponent(w)}&top_margin_mm=${encodeURIComponent(t)}`);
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
        let res = await api(`/api/settings/invoice-template-preview?template=${encodeURIComponent(currentActiveTemplate)}${extra}`);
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
    let months = +($('setRetentionPolicy').value || 3);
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
    await loadDashboard('month');

    // Startup auto cleanup check if configured
    try {
        let s = await api('/api/settings');
        if (s && s.business && s.business.auto_clean_on_startup === 'true') {
            let m = +(s.business.bill_retention_period || 3);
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

// Wire section change to auto-select booker and company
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
    });
}

// Sub-Navigation Tabs Switching in Customers & Distribution
document.querySelectorAll('.sub-nav-btn').forEach(btn => {
    btn.onclick = () => {
        document.querySelectorAll('.sub-nav-btn').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.subtab').forEach(s => s.classList.remove('show'));
        btn.classList.add('active');
        let target = $(btn.dataset.subtab);
        if (target) target.classList.add('show');
        if (btn.dataset.subtab === 'subOutlets') loadOutlets();
        if (btn.dataset.subtab === 'subBookers') loadBookers();
        if (btn.dataset.subtab === 'subSections') loadSections();
        if (btn.dataset.subtab === 'subCompanies') loadCompanies();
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
        phone: $('editOutletPhone').value.trim()
    };
    try {
        if (oid) {
            await api('/api/outlets/' + oid, {
                method: 'PUT',
                body: JSON.stringify(payload)
            });
            toast(`Outlet [${payload.cust_code || payload.name}] updated successfully.`);
        } else {
            await api('/api/outlets', {
                method: 'POST',
                body: JSON.stringify(payload)
            });
            toast(`New Outlet [${payload.cust_code || payload.name}] registered.`);
        }
        closeModal('outletEditModal');
        await loadDistributionMasters();
        await loadOutlets();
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

if ($('btnExportOutletsCsv')) $('btnExportOutletsCsv').onclick = () => {
    window.open('/api/outlets-export', '_blank');
};

// Bulk Import Handlers
if ($('btnDownloadOutletTemplate')) {
    $('btnDownloadOutletTemplate').onclick = () => {
        window.open('/api/outlets-template', '_blank');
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
        }, 150);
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
