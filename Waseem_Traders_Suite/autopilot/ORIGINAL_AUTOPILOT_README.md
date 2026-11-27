# EPR Recovery AutoPilot v6.0.0

Automated Cash Recovery Data Entry Bot for Distribution Management Systems (awan-traders.com) and Local ERP Testing Simulator.

---

## Overview

EPR Recovery AutoPilot v6.0.0 is an enterprise-grade automation system developed for distributor operations. It reads customer payment and remaining balance recovery lists from Excel or CSV spreadsheets, normalizes bilingual English and Urdu shop names, connects to the ERP portal via hardened Playwright automation, and enters payments sequentially with transaction verification and crash recovery journaling.

---

## System Architecture and Capabilities

1. **Modern Native UI (modern_app.py):**
   - High-performance desktop interface built on Microsoft Edge Chromium WebView.
   - Isolated right-hand Control Center with non-overlapping action flow.
   - Docked real-time terminal console with color-coded diagnostic logs.

2. **Two-Step Active-Page Workflow:**
   - **Step 1: Open Browser and Sign In:** Launches Google Chrome with a persistent user profile (`browser_profile/`). Preserves login credentials and cookies across sessions. Silences test infobars (`--test-type`, `--disable-infobars`) and runs with standard Windows sandboxing.
   - **Step 2: Start Automation on Active Page:** Detects the section page currently displayed in your browser (e.g. KARIYANWALA, BARILA SHAREEF, BHAGOWAL, or live ERP sections) and automates directly on the active page without unwanted section switching or page reloads.

3. **Multi-Tab Dynamic Synchronization:**
   - Inspects all open browser tabs and prioritizes the active section page containing shop catalogs and payment buttons over stale `/login` tabs.
   - Binds automatic JavaScript confirmation dialog handlers across all tabs to prevent abort prompts.

4. **Crash Recovery and Checkpoint Journaling (recovery_journal.py):**
   - Atomically records every completed payment in an on-disk `.checkpoint.json` journal.
   - If an unexpected system disruption occurs, the UI displays a resume banner allowing the operator to resume exactly where the batch left off, skipping already recorded shops.

5. **Financial Safety and Urdu NLP Resilience:**
   - **FinancialSanitizer:** Strict Python `Decimal` currency rounding and normalization, preventing floating-point drift.
   - **UrduNormalizer:** Strips Arabic/Urdu diacritics (Aerab), unifies Yeh/Heh letterforms, and converts Urdu/Eastern Arabic numerals into standard decimals.
   - **BilingualShopMatcher:** Location-aware fuzzy matching preventing cross-village shop collisions.

6. **Built-in Mock ERP Testing Server (mock_server.py):**
   - Complete local simulator running at `http://127.0.0.1:5000`.
   - Preloaded with 144 shops from Section 2 (KARIYANWALA), 102 shops from Section 1 (BARILA SHAREEF), and 61 shops from Section 3 (BHAGOWAL).
   - Real-time balance deductions and audit logging (`/payments-log`).

---

## Directory Structure

```
bot automation/
├── run_modern_app.bat                      # Recommended: 1-Click Modern Desktop Application Launcher
├── run_gui.bat                             # Fallback: Tkinter Desktop GUI Launcher
├── run_mock_server.bat                     # 1-Click Local ERP Simulator Launcher
├── run_cli.bat                             # 1-Click Headless CLI Runner
├── install_dependencies.bat                # 1-Click Python Dependencies & Playwright Installer
├── requirements.txt                        # Pip package specifications
│
├── modern_app.py                           # Modern WebView application bridge and worker thread
├── epr_bot.py                              # Core Playwright automation bot engine
├── data_loader.py                          # Universal Excel/CSV parser and header detector
├── mock_server.py                          # Local ERP test simulator server
├── mock_data.py                            # Shop catalogs (Kariyanwala, Barila Shareef, Bhagowal)
├── urdu_normalizer.py                      # Urdu Unicode normalization engine
├── fuzzy_matcher.py                        # Bilingual fuzzy matching algorithm
├── financial_sanitizer.py                  # Strict Decimal currency arithmetic
├── recovery_journal.py                     # Checkpoint and crash recovery journaling
├── resilient_excel_io.py                   # Multi-sheet Excel reader with file-lock fallbacks
├── windows_guard.py                        # Sleep prevention, Per-Monitor DPI, UTF-8 console
├── ai_payment_filler.py                    # Multimodal prompt generator for handwritten payment slips
├── cli_run.py                              # Command line runner
├── bot_gui.py                              # Legacy Tkinter GUI interface
│
├── templates/                              # Web templates
│   ├── modern_dashboard.html               # Desktop modern dashboard UI
│   ├── base.html                           # Mock server base layout
│   ├── section.html                        # Mock server section shop listing
│   ├── payment.html                        # Mock server payment entry form
│   └── log.html                            # Mock server payment transaction log
│
├── prompts/                                # AI handwriting extraction prompts
│   └── handwriting_payment_extractor_prompt.txt
│
├── demonstration_videos/                   # Screen recordings of original ERP interface
│   ├── KARIYANWALA - Section Details — Mozilla Firefox 2026-11-16 19-29-06.mp4
│   └── BHAGOWAL - Section Details — Mozilla Firefox 2026-11-18 18-27-26.mp4
│
├── reports/                                # Generated timestamped recovery audit reports
├── browser_profile/                        # Persistent Chrome user profile (login cookies)
├── BARILA_SHAREEF_Recovery_Report.xlsx      # Original customer recovery report
└── sample_recovery_list.xlsx               # Standard sample recovery template
```

---

## Quick Start Guide

### 1. Installation

Run the dependency installer:
```cmd
install_dependencies.bat
```
This ensures Python packages (`playwright`, `pywebview`, `flask`, `openpyxl`) and Chromium browser binaries are installed.

### 2. Launching the Modern Application

Double-click:
```cmd
run_modern_app.bat
```

### 3. Step-by-Step Operation

1. **Select Report:** Click **Browse File...** and choose your Excel report (e.g. `BARILA_SHAREEF_Recovery_Report.xlsx`).
2. **Select Column:** Choose your payment column:
   - `Payments (PKR)`: For entering specific collected payments.
   - `Remaining (PKR)`: For full recovery or testing against outstanding balances.
3. **Step 1 (Open Browser & Sign In):** Click **Step 1: Open Browser & Sign In**. Google Chrome opens without any unsupported command-line warnings.
4. **Navigate to Section:** Sign in and open your target section page (e.g. KARIYANWALA, BARILA SHAREEF, or live ERP).
5. **Step 2 (Start Automation):** Click **Step 2: Start Automation on Active Page**. The bot immediately verifies the active section page and processes payments shop by shop.
6. **Audit Report:** Once the batch completes, the browser remains open for review and an Excel audit report is saved to `reports/`.

---

## Command Line Usage

For automated or scheduled headless runs:
```cmd
# Test against local simulator:
python cli_run.py BARILA_SHAREEF_Recovery_Report.xlsx --mock --section 1

# Run live against production ERP:
python cli_run.py BARILA_SHAREEF_Recovery_Report.xlsx --section 1 --delay 0.8
```

---

## Technical Specifications

- **Runtime:** Python 3.11 (64-bit) on Windows 10 / Windows 11.
- **Browser Automation:** Playwright Chromium with persistent user context.
- **Desktop Window:** Microsoft Edge Chromium WebView2 via pywebview.
- **Safety Standard:** Zero emojis, strict decimal precision, anti-double-charge balance delta verification.
