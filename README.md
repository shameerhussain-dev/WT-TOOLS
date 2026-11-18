# WT Tools — Waseem Traders Business & Distribution POS Suite (v1.2.0)

**WT Tools** is a unified, offline-first Windows desktop business suite built for wholesale distribution operations (**Waseem Traders Tanda**). It combines fast invoicing, thermal & A4 PDF printing, bill delivery lifecycle management, distribution network CRM, multi-dimensional sales reporting, and automated Salesman Recovery Excel formatting into a single native desktop application.

---

## Key Features

### 1. Invoicing & 4 Switchable PDF Templates
- **New Invoice & Fast Repeat Billing:** Progressive outlet search with automatic address, company, section, and order booker autofill; automatic address remembering; one-click **Copy Bill** and **Only Save** vs **Save & Print**.
- **4 Built-In Invoice Templates:**
  - **Modern Enterprise (A4)**
  - **Legacy Classic (A4 Excel Replica)**
  - **Hybrid Executive (A4)**
  - **Thermal POS Roll (Continuous)** — zero top blank space via zero-padding ReportLab `BaseDocTemplate`, exact dynamic height calculation, and **Custom Roll Width selection** (`58mm`, `72mm`, `80mm`, `110mm` presets + custom `45–120mm` width & `0–15mm` top margin offset with live preview).
- **Authentic Urdu Recovery Disclaimer:** Optional bottom Urdu recovery note rendered cleanly via `Jameel Noori Nastaleeq` + `arabic-reshaper` + `python-bidi` while keeping table headings crisp in English.
- **Status Stamps:** Automatic red **`CANCELLED`** stamp across all 4 PDF templates when an invoice is cancelled.

### 2. Bill History & Delivery Lifecycle
- **Fresh Bills Start Pending:** Newly created invoices enter `pending` (undelivered) status and remain fully editable (`PUT /api/bills/{id}`) with custom line price preservation.
- **Mark Delivered & Bulk Deliver:** Single-row **Deliver** button, conditional **`Deliver Selected (N)`** button when undelivered bills are checked, and **`Deliver All Pending`** across filtered views. Delivered bills are locked (`HTTP 409`) against edits or cancellations.
- **Cancellation Audit Trail:** Undelivered bills can be cancelled with an optional reason (excluded from Dashboard, Summary, Customer Totals, and Reports while retained in history for audit).
- **Advanced Filtering:** One-click **`Pending Delivery`** filter chip with live count badge, date presets, cascading **Company → Section → Order Booker** filters, and running totals.

### 3. Distribution Network & Products Catalog
- **Dedicated Distribution Sidebar Section:** Manage **Outlets Directory**, **Bulk Outlets Import** (Excel/CSV/TXT with English/Urdu header aliases and `skip`/`update`/`replace` modes), **Order Bookers** (with interactive beat chips), **Distribution Sections** (top add form + booker assignment), and **Principal Companies** (`Add`, `Rename`, and safe `Delete`).
- **Products & Prices:** Top-mounted Brand and SKU creation forms with live debounced search and inline price editing.

### 4. Salesman Recovery Auto-Formator
- **Smart Auto-Detector:** Fast scan across Windows Registry Downloads, Desktop (including OneDrive Desktop), and Documents — skips unrelated large (`>50 MB`) archives, detects **today's** `.xlsx`/`.xls` section reports, `.zip` ERP bundles, and extracted folders with a **`TODAY`** badge sorted first.
- **Zero-Freeze Upload & Formatting:** HTML5 drag-and-drop zone + direct file pickers with dual multipart/octet-stream backend support, sequential shop numbering (`1..N`), integer `#,##0` balances, solid black print borders, dynamic Column B auto-width for Urdu/English shop names, configurable font/paper settings, and automatic 7-day date-folder cleanup.

### 5. Dashboard, Multi-Dimensional Reports & System Settings
- **Business Dashboard:** Time-period switchers (`Today`, `This Week`, `This Month`, `All-Time`), top customers leaderboard, and recent invoices.
- **Sales Reports:** Group sales by **Customer**, **Company**, **Order Booker**, or **Section** with cascading filters and CSV export.
- **Settings & Data Safety:** Business profile editor, 1-click SQLite database backups, retention cleanup with pre-purge safety backup, and master storage folder relocation.

---

## Project Structure

```text
WT-TOOLS/
├── README.md                        # Project documentation
├── .gitignore                       # Strictly excludes local AI memory/skills, DBs, credentials & builds
├── requirements.txt                 # Full Python + PyInstaller build dependencies
├── Launch_WT_Tools.bat              # Launches compiled WT_Tools.exe (when built locally)
├── Install_WT_Tools.bat             # Launches compiled WT_Tools_Setup.exe (when built locally)
├── Waseem_Traders_Suite/            # Main application source code
│   ├── app.py                       # FastAPI backend, SQLite engine, ReportLab PDF builders & pywebview host
│   ├── recovery_engine.py           # Salesman Recovery Excel/ZIP auto-detection & formatting engine
│   ├── requirements.txt             # Runtime Python dependencies
│   ├── Launch.bat                   # Run desktop app directly from Python source
│   ├── templates/
│   │   └── index.html               # Unified desktop web UI
│   ├── static/
│   │   ├── app.js                   # Frontend SPA logic & native in-app dialogs
│   │   ├── style.css                # Enterprise UI stylesheet
│   │   ├── app_icon.ico             # Application icon
│   │   └── logo.png                 # Application logo
│   └── fonts/
│       └── jameel-noori-nastaleeq.ttf
├── installer/
│   └── installer_app.py             # UAC-elevated Windows Setup Wizard (Tkinter)
└── build_specs/
    ├── WT_Tools.spec                # PyInstaller spec for standalone WT_Tools.exe
    └── WT_Tools_Setup.spec          # PyInstaller spec for WT_Tools_Setup.exe
```

---

## Getting Started (Run from Source)

### Prerequisites
- **Windows 10 / 11** (64-bit) with Edge WebView2 runtime
- **Python 3.10+** (tested on Python 3.11)

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/shameerhussain-dev/WT-TOOLS.git
cd WT-TOOLS
pip install -r Waseem_Traders_Suite/requirements.txt
```

### 2. Run the Desktop Application
```bash
python Waseem_Traders_Suite/app.py
```
Or double-click `Waseem_Traders_Suite\Launch.bat`.

On first launch, WT Tools automatically initializes a fresh local SQLite database (`manual_biller.db`), default local auth config, and the `Documents\Waseem_Traders\` folder structure (`Invoices`, `Recovery_Reports`, `Exports`, `Backups`, `Data`).

---

## Building Standalone Windows Executables

Install build dependencies (including PyInstaller):
```bash
pip install -r requirements.txt
```

Compile the standalone desktop app and Setup Wizard:
```bash
python -m PyInstaller build_specs/WT_Tools.spec --noconfirm
python -m PyInstaller build_specs/WT_Tools_Setup.spec --noconfirm
```

Compiled binaries are emitted to `dist/WT_Tools.exe` and `dist/WT_Tools_Setup.exe`.

---

## Data Privacy & Local-Only Files

By design, `.gitignore` strictly keeps all sensitive business data, local credentials (`admin_auth.json`), SQLite databases (`*.db`), Excel/PDF business exports, compiled binaries (`dist/`, `build/`, `*.exe`), and local AI workspace/memory directories (`.agent/`, `graphify-out/`, `scratch/`) **strictly local** and excluded from version control.
