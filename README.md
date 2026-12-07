# WT Tools — Waseem Traders Business & Distribution POS Suite (v1.3.3)

**WT Tools** is a unified, offline-first Windows desktop business suite built for wholesale distribution operations (**Waseem Traders Tanda**). It combines fast invoicing, thermal & A4 PDF printing, bill delivery & audit lifecycle management, distribution CRM, product/pack-size pricing & tonnage analytics, automated Salesman Recovery Excel formatting, and **Recovery AutoPilot** (Playwright-powered ERP payment entry) inside a single native `pywebview` desktop application.

---

## Key Features

### 1. Invoicing, Live Bills Drawer & 4 PDF Templates
- **New Invoice & Repeat Billing:** Progressive outlet search with automatic address, company, section, and order booker autofill; quick in-invoice outlet editing modal (`Edit Outlet`); downward-anchored Brand/SKU dropdowns; optional **Section/Beat-as-Address fallback**; **Copy Bill**, **Only Save**, and **Save & Print**.
- **Today's Live Bills Drawer:** Slide-over drawer inside New Invoice showing live bills for the selected date with bulk selection, totals, and batch thermal/PDF printing.
- **4 Switchable PDF Templates:**
  - **Modern Enterprise (A4)**
  - **Legacy Classic (A4 Excel Replica)**
  - **Hybrid Executive (A4)**
  - **Thermal POS Roll (Continuous)** — zero-padding ReportLab layout with `58mm` / `72mm` / `80mm` / `110mm` presets plus custom `45–120mm` width & `0–15mm` top margin offset.
- **Company Header Toggle for Pre-Printed Stationery:** Independently toggle **Show Company Header on Invoice Templates** (under *Settings → Business & Printing*) across all 4 PDF templates, separate from **Show Company Header in App Top Bar** (under *Settings → Appearance*).
- **Urdu Recovery Note & Status Stamps:** Optional Urdu recovery footer rendered with `Jameel Noori Nastaleeq` + `arabic-reshaper` + `python-bidi`, plus automatic red **`CANCELLED`** watermarks on voided invoices.

### 2. Bill History, Delivery Lifecycle & Audit Log
- **Pending → Delivered Workflow:** New bills start as `pending` and remain editable (`PUT /api/bills/{id}`) until delivered (`Deliver`, `Deliver Selected (N)`, or `Deliver All Pending`). Delivered bills are locked (`HTTP 409`).
- **Tamper-Evident Audit Log (`audit_log`):** Tracks creations, edits, deliveries, and cancellations with reasons; cancelled invoices remain auditable while excluded from active sales metrics.
- **Cascading Filters:** Date presets, `Pending Delivery` chip with live badge, and **Company → Section → Order Booker** filtering.

### 3. Distribution Network, Products, Pack Sizes & Tonnage
- **Distribution Directory:** Manage **Outlets** (owner, channel, visit day, beat, notes), **Bulk Outlets Import** (`skip` / `update` / `replace`), **Order Bookers** with beat assignment, **Sections**, and **Principal Companies**.
- **Products, Prices & Pack Sizes (`sku_packs`):** Top-mounted Brand/SKU editors, automatic unit-price calculation from pack piece counts, Price Structure exports (Excel/PDF), and **Tonnage Reporting** (`GET /api/reports/tonnage`).

### 4. Salesman Recovery Auto-Formator
- **Smart Auto-Detector:** Scans Downloads, Desktop (including OneDrive Desktop), and Documents for today's `.xlsx`/`.xls` section reports and `.zip` ERP bundles, prioritizing `TODAY` files.
- **Print-Ready Urdu Formatting:** Drag-and-drop or picker upload, dynamic shop column sizing (`Jameel Noori Nastaleeq`), integer `#,##0` balances, solid borders, configurable paper/font settings, and automatic retention cleanup.

### 5. Recovery AutoPilot (Playwright ERP Automation)
- **Embedded Native Workspace (`#autopilot`):** Direct 1-click **`⚡ AutoPilot`** handoff from formatted Recovery reports, live shop queue, crash-recovery checkpoints (**Resume / Restart / Discard**), pause/stop controls, AI Handwriting Copilot helper, and built-in **Test Simulator** (`mock_server.py`).
- **Browser Automation Architecture:** Driven by Python Playwright (`playwright.sync_api.sync_playwright`) with persistent session storage (`autopilot/browser_profile`), CDP cache clearing, sign-in history assist, and an operator shield banner during automated runs.
- **Zero-Bloat Browser Resolution:** Launches installed **Google Chrome** (`channel="chrome"`) or Windows' built-in **Microsoft Edge** (`channel="msedge"`) automatically, falling back to Playwright Chromium if installed—so the compiled `.exe` stays ~75 MB instead of bundling a ~200 MB browser binary.

### 6. Dashboard, Reports, Appearance & Backups
- **Enriched Dashboard & Multi-Dimensional Reports:** 14-day sales bar chart, month-over-month delta, pending-bill alerts, booker share, tonnage KPI, and **Customer / Company / Booker / Section** CSV exports.
- **Themes, Accents & Navigation Layouts:** `System` / `Light` / `Dark` themes, `Blue` / `Green` / `Purple` / `Amber` accents with matching colored sidebars, 4 whole-app **Layout Presets** (`Standard`, `Big & Roomy`, `Compact Dense`, `Focus Mode`), collapsible sidebar, and toggleable **Classic** vs animated **2-Level Icon Tree** navigation.
- **Automated SQLite Backups & Storage Relocation:** Background 30-minute SQLite backup scheduler, manual backup/restore manager, retention purge safeguards, and custom master storage folder migration.

---

## Project Structure

```text
WT-TOOLS/
├── README.md                        # Application documentation & compile guide
├── .gitignore                       # Excludes local DBs, credentials, backups, builds & agent files
├── requirements.txt                 # Full build dependencies (runtime + PyInstaller)
├── Launch_WT_Tools.bat              # Launches compiled WT_Tools.exe (when built locally)
├── Install_WT_Tools.bat             # Launches compiled WT_Tools_Setup.exe (when built locally)
├── Waseem_Traders_Suite/            # Main application source code
│   ├── app.py                       # FastAPI backend, SQLite engine, ReportLab PDF builders & pywebview host
│   ├── paths.py                     # Unified data, output & AutoPilot path resolution
│   ├── recovery_engine.py           # Salesman Recovery Excel/ZIP auto-detection & formatting engine
│   ├── autopilot_service.py         # Background AutoPilot worker & Playwright lifecycle manager
│   ├── autopilot_routes.py          # FastAPI routes for the embedded AutoPilot UI
│   ├── requirements.txt             # Python runtime dependencies
│   ├── Launch.bat                   # Run desktop app directly from Python source
│   ├── autopilot/                   # Playwright EPRBot, bilingual fuzzy matcher, journal & test mock server
│   ├── templates/index.html         # Unified desktop web UI
│   ├── static/                      # app.js, style.css, app_icon.ico, logo.png
│   └── fonts/                       # jameel-noori-nastaleeq.ttf
├── installer/
│   └── installer_app.py             # Single-file Setup Wizard & safe upgrade/uninstaller (Tkinter)
└── build_specs/
    ├── WT_Tools.spec                # PyInstaller spec for standalone WT_Tools.exe
    ├── WT_Tools_Setup.spec          # PyInstaller spec for self-contained WT_Tools_Setup.exe
    └── setup_version_info.txt       # Windows PE version metadata for WT_Tools_Setup.exe
```

---

## Getting Started (Run from Source)

### Prerequisites
- **Windows 10 / 11** (64-bit) with **Microsoft Edge WebView2 Runtime** (preinstalled on Windows 10/11)
- **Python 3.10+** (tested on **Python 3.11**)
- **Google Chrome** or **Microsoft Edge** installed (required by Recovery AutoPilot at runtime)

### 1. Clone & Install Dependencies
```powershell
git clone https://github.com/shameerhussain-dev/WT-TOOLS.git
cd WT-TOOLS
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r Waseem_Traders_Suite/requirements.txt
```
*(Optional)* Only needed if the machine has neither Chrome nor Edge installed:
```powershell
playwright install chromium
```

### 2. Run the Desktop Application
```powershell
python Waseem_Traders_Suite/app.py
```
Or double-click `Waseem_Traders_Suite\Launch.bat`.

On first launch, WT Tools automatically creates a fresh local SQLite database (`manual_biller.db`), local auth config, and the `Documents\Waseem_Traders\` directory tree (`Invoices`, `Recovery_Reports`, `Exports`, `Backups`, `AutoPilot_Reports`, `Data`).

---

## Compile Standalone `.exe` & Windows Installer

Both Windows executables are built with **PyInstaller 6+** using the specs in `build_specs/`.

### 1. Install Full Build Dependencies
```powershell
pip install -r requirements.txt
```

### 2. Compile in Required Order
**Step A — Build `WT_Tools.exe` first:**
```powershell
python -m PyInstaller build_specs/WT_Tools.spec --clean --noconfirm
```
This outputs `dist/WT_Tools.exe` (bundling FastAPI, ReportLab, `pywebview`, `autopilot/`, `playwright` + Node driver, static assets, templates, and fonts).

**Step B — Build self-contained `WT_Tools_Setup.exe`:**
```powershell
python -m PyInstaller build_specs/WT_Tools_Setup.spec --clean --noconfirm
```
> **Important:** `WT_Tools_Setup.spec` looks for `dist/WT_Tools.exe` (or `wt tools/WT_Tools.exe`) and embeds it as a single-file installer payload, outputting `dist/WT_Tools_Setup.exe`. Always compile `WT_Tools.spec` **before** `WT_Tools_Setup.spec`.

### 3. Local Distribution Folder (Optional)
Copy `dist/WT_Tools.exe` and `dist/WT_Tools_Setup.exe` into `wt tools/` to use `Launch_WT_Tools.bat` and `Install_WT_Tools.bat`. Note that Playwright's ~200 MB Chromium binary is intentionally **not** compiled into `WT_Tools.exe`; at runtime AutoPilot uses system Chrome or Edge automatically.

---

## Data Privacy & Local-Only Files

By design, `.gitignore` strictly keeps all sensitive business data, local credentials (`admin_auth.json`), SQLite databases (`*.db`), backups, Excel/PDF exports, compiled binaries (`dist/`, `build/`, `wt tools/`, `*.exe`, `*.zip`, `*.rar`), and local AI workspace directories (`.agent/`, `graphify-out/`, `scratch/`) **strictly local** and excluded from Git commits.
