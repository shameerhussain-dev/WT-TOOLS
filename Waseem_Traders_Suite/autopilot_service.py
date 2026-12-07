"""
Recovery AutoPilot service - Waseem Traders Suite.
Web-app version of modern_app.py: same BotWorker / checkpoint / session-recovery logic,
but the pywebview bridge is replaced by an in-memory event queue that the browser UI polls
(see autopilot_routes.py + autopilot/dashboard.html).
"""
import os
import sys
import json
import time
import queue
import threading
from typing import Dict, Any, List, Optional

import paths

_AP_CODE = os.path.join(paths.RES_DIR, "autopilot")
if _AP_CODE not in sys.path:
    sys.path.insert(0, _AP_CODE)

from data_loader import (
    load_recovery_data,
    extract_report_metadata,
    generate_dynamic_ai_prompt,
    get_file_headers,
    create_sample_excel,
)
from epr_bot import EPRBot
from ai_payment_filler import parse_ai_response_text, apply_payments_to_excel
from windows_guard import WindowsExecutionGuard
from recovery_journal import BatchRecoveryJournal


def _reports_dir() -> str:
    d = os.path.join(paths.OUTPUT_ROOT, "AutoPilot_Reports")
    os.makedirs(d, exist_ok=True)
    return d


HEADLESS = os.environ.get("WT_AUTOPILOT_HEADLESS", "") == "1"   # testing only


class _EventHub:
    """Thread-safe ring buffer of UI events (log / state / progress / finished)."""

    def __init__(self, cap: int = 3000):
        self._lock = threading.Lock()
        self._items: List[Dict[str, Any]] = []
        self._seq = 0
        self._cap = cap

    def push(self, kind: str, **data):
        with self._lock:
            self._seq += 1
            self._items.append({"id": self._seq, "type": kind, **data})
            if len(self._items) > self._cap:
                del self._items[: len(self._items) - self._cap]

    def since(self, last_id: int):
        with self._lock:
            return [e for e in self._items if e["id"] > last_id], self._seq


class BotWorker:
    """
    Dedicated worker thread owning the persistent Playwright browser instance.
    Guarantees thread-affinity for Playwright while supporting:
    - Launching browser to sign-in page and waiting for user credentials
    - Live detection of login and final section page navigation
    - Atomic non-blocking Pause/Stop controls via threading.Event
    - Crash-resilient checkpoint journaling & mid-batch session recovery
    - Starting batch automation directly on the active, open page
    - Leaving the browser open for full operator verification at completion
    """

    def __init__(self, bridge: "ModernBridge"):
        self.bridge = bridge
        self.cmd_queue: queue.Queue = queue.Queue()
        self.bot: Optional[EPRBot] = None
        self._serializable: bool = False

        self.is_running: bool = False
        self.stop_event: threading.Event = threading.Event()
        self.pause_event: threading.Event = threading.Event()
        self.pause_event.set()  # Set = not paused; Clear = paused

        self._cmd_lock: threading.Lock = threading.Lock()
        self._open_pending: bool = False
        self._start_pending: bool = False

        self.browser_state: str = "closed"  # "closed", "waiting_login", "logged_in", "ready_section", "running", "paused", "completed"
        self.status_message: str = "Browser idle. Click Step 1 to open & sign in."
        self.active_url: str = ""

        self.thread = threading.Thread(target=self._worker_loop, daemon=True)
        self.thread.start()

    @property
    def is_stopped(self) -> bool:
        return self.stop_event.is_set()

    @is_stopped.setter
    def is_stopped(self, value: bool):
        if value:
            self.stop_event.set()
            self.pause_event.set()
        else:
            self.stop_event.clear()

    @property
    def is_paused(self) -> bool:
        return not self.pause_event.is_set()

    @is_paused.setter
    def is_paused(self, value: bool):
        if value:
            self.pause_event.clear()
        else:
            self.pause_event.set()

    def _cleanup_bot(self):
        """Safely dispose of previous bot instance and release Playwright/Chromium locks."""
        if self.bot:
            try:
                self.bot.close()
            except Exception:
                pass
            self.bot = None

    def _safe_url(self) -> str:
        """Safely retrieve current browser URL without cross-thread greenlet calls."""
        if threading.current_thread() == self.thread:
            try:
                if self.bot:
                    p = self.bot.get_active_page() if hasattr(self.bot, "get_active_page") else self.bot.page
                    if p and not p.is_closed():
                        self.active_url = p.url
                        return p.url
            except Exception:
                pass
        return self.active_url or ""

    def request_pause(self) -> bool:
        """Atomically toggle pause state without blocking on cmd_queue."""
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.emit_status("paused", "Automation paused by operator", self._safe_url())
            return True
        else:
            self.pause_event.set()
            self.emit_status("running", "Automation resumed", self._safe_url())
            return False

    def request_stop(self):
        """Atomically stop active batch without blocking on cmd_queue."""
        self.stop_event.set()
        self.pause_event.set()
        self.is_running = False
        with self._cmd_lock:
            self._start_pending = False
        self.emit_status("ready_section", "Automation stopped by user", self._safe_url())

    def enqueue_open_browser(self, env: str, section_id: str) -> bool:
        """Debounced browser open command preventing rapid double-click queue flooding."""
        with self._cmd_lock:
            if self._open_pending or self.is_running:
                return False
            self._open_pending = True
            self.cmd_queue.put(("OPEN_BROWSER", {"env": env, "section_id": section_id}))
            return True

    def enqueue_start_automation(self, args: Dict[str, Any]) -> bool:
        """Debounced batch start command preventing duplicate concurrent/sequential batches."""
        with self._cmd_lock:
            if self.is_running or self._start_pending:
                return False
            self._start_pending = True
            self.cmd_queue.put(("START_AUTOMATION", args))
            return True

    def emit_status(self, state: Optional[str] = None, message: Optional[str] = None, url: Optional[str] = None):
        """Emit browser state update to the frontend UI."""
        if state is not None:
            self.browser_state = state
        if message is not None:
            self.status_message = message
        if url is not None:
            self.active_url = url

        self.bridge.hub.push("state", state=self.browser_state, message=self.status_message, url=self.active_url)

    def _worker_loop(self):
        """Main loop executing Playwright operations on a single persistent thread."""
        while True:
            try:
                try:
                    cmd_data = self.cmd_queue.get(timeout=1.0)
                except queue.Empty:
                    cmd_data = None

                if cmd_data:
                    cmd, args = cmd_data
                    if cmd == "OPEN_BROWSER":
                        self._do_open_browser(args)
                    elif cmd == "START_AUTOMATION":
                        self._do_start_automation(args)
                    elif cmd == "PAUSE":
                        self.request_pause()
                    elif cmd == "STOP":
                        self.request_stop()
                    elif cmd == "EXEC_FN":
                        fn = args.get("fn")
                        if fn:
                            try:
                                fn(self)
                            except Exception as ex:
                                self.bridge.log_to_ui(f"Exec fn error: {ex}", "error")
                else:
                    # Heartbeat probe when idle/waiting
                    if not self.is_running and self.bot and self.bot.page:
                        self._check_browser_heartbeat()

            except Exception as e:
                self.bridge.log_to_ui(f"Worker notice: {e}", "warning")

    def _check_browser_heartbeat(self):
        """Monitors browser page changes, user login, and section page arrival."""
        try:
            if not self.bot or not self.bot.context:
                if self.browser_state != "closed":
                    self.browser_state = "closed"
                    self.active_url = ""
                    self.emit_status("closed", "Browser window closed. Click Step 1 to open.", "")
                self._cleanup_bot()
                return

            p = self.bot.get_active_page() if hasattr(self.bot, "get_active_page") else self.bot.page
            if not p or p.is_closed():
                if self.browser_state != "closed":
                    self.browser_state = "closed"
                    self.active_url = ""
                    self.emit_status("closed", "Browser window closed. Click Step 1 to open.", "")
                self._cleanup_bot()
                return

            # Auto-fix 'Page Expired' (419), keep the login token fresh, keep the cache clean
            if self.bot.heal_if_expired():
                self.emit_status("waiting_login", "Page expired was auto-fixed. Please sign in again.", self._safe_url())
            self.bot.refresh_login_if_stale()
            self.bot.periodic_hygiene()

            curr_url = self._safe_url()
            on_section = self.bot.is_on_section_page()
            logged_in = on_section or self.bot.is_logged_in()

            if on_section:
                new_state = "ready_section"
                msg = f"Ready on Final Page: {curr_url}"
                if self.browser_state != "ready_section":
                    self.bridge.log_to_ui(f"[Final Page Detected] Active section page verified ({curr_url}). Click 'Step 2: Start Automation' to begin.", "success")
            elif logged_in:
                new_state = "logged_in"
                msg = "Signed in. Navigate to section or click Start."
                if self.browser_state == "waiting_login":
                    self.bridge.log_to_ui("[Sign-In Verified] User logged in successfully!", "success")
            else:
                new_state = "waiting_login"
                msg = "Waiting for user sign-in in browser window..."

            if new_state != self.browser_state or curr_url != self.active_url:
                self.emit_status(new_state, msg, curr_url)

        except Exception:
            pass

    def _do_open_browser(self, args: Dict[str, Any]):
        """Launches browser to login or section page and begins monitoring."""
        env = args.get("env", "test")
        section_id = args.get("section_id", "1")
        base_url = "http://127.0.0.1:5000" if env == "test" else "https://awan-traders.com"

        if env == "test" and not self.bridge.mock_server_running:
            self.bridge.start_mock_server()
            time.sleep(1)

        try:
            if self.bot and self.bot.base_url.rstrip("/") != base_url.rstrip("/"):
                self.bot.base_url = base_url.rstrip("/")
            if not self.bot or not self.bot.page or self.bot.page.is_closed():
                self._cleanup_bot()
                self.bridge.log_to_ui(f"[Step 1] Opening browser window to {base_url}...", "info")
                self.bot = EPRBot(
                    base_url=base_url,
                    user_data_dir=paths.BROWSER_PROFILE,
                    history_path=paths.SIGNIN_HISTORY,
                    headless=HEADLESS,
                    step_delay=0.8,
                    on_log=lambda msg, lvl: self.bridge.log_to_ui(msg, lvl)
                )
                self.bot.start_browser()

            login_target = f"{base_url}/login"
            section_target = f"{base_url}/salesperson/sections/{section_id}" if not str(section_id).startswith("http") else str(section_id)

            # Clear stale cache/cookies first so the login page never shows 'Page Expired'
            self.bridge.log_to_ui("[Step 1] Clearing old cache and checking saved session...", "info")
            self.bot.prepare_session()

            if self.bot.is_logged_in():
                self.bridge.log_to_ui("[Step 1] Session restored: already signed in.", "success")
                curr = self._safe_url()
                sec_str = str(section_id).strip()
                matches_target = False
                if sec_str.startswith("http"):
                    matches_target = (curr.rstrip("/") == sec_str.rstrip("/"))
                else:
                    matches_target = any(pat in curr for pat in [f"/sections/{sec_str}", f"/section/{sec_str}", f"section_id={sec_str}"])

                if not matches_target:
                    self.bridge.log_to_ui(f"Navigating to section: {section_target}", "info")
                    self.bot.navigate(section_target)
                curr = self._safe_url()
                self.emit_status("ready_section", f"Ready on Final Page: {curr}", curr)
            else:
                if "/login" not in self._safe_url().lower():
                    self.bridge.log_to_ui(f"Navigating to login page: {login_target}", "info")
                    self.bot.open_login_fresh()
                self.bridge.log_to_ui("[Waiting for Sign-In] Please log in in the browser window (your last e-mail is pre-filled).", "warning")
                self.emit_status("waiting_login", "Waiting for user sign-in in browser window...", self._safe_url())

        except Exception as e:
            self.bridge.log_to_ui(f"Failed to open browser: {e}", "error")
            self.emit_status("closed", f"Error: {e}", "")
        finally:
            with self._cmd_lock:
                self._open_pending = False

    def _do_start_automation(self, args: Dict[str, Any]):
        """Executes payment batch directly on the open page with journaling and session recovery."""
        env = args.get("env", "test")
        section_id = args.get("section_id", "1")
        delay = float(args.get("delay", 0.8))
        amount_col = args.get("amount_col", "Payments (PKR)")
        entries = args.get("entries", [])
        file_path = args.get("file_path", self.bridge.current_file)
        is_resume = bool(args.get("is_resume", False))
        base_url = "http://127.0.0.1:5000" if env == "test" else "https://awan-traders.com"
        target_section_url = f"{base_url}/salesperson/sections/{section_id}" if not str(section_id).startswith("http") else str(section_id)

        if env == "test" and not self.bridge.mock_server_running:
            self.bridge.start_mock_server()
            time.sleep(1)

        self.is_running = True
        self.stop_event.clear()
        self.pause_event.set()

        WindowsExecutionGuard.enable_keep_awake(keep_display_on=True)
        journal = BatchRecoveryJournal(file_path) if file_path else None
        completed_indices = set()

        try:
            # 1. Ensure browser is open
            if not self.bot or not self.bot.page or self.bot.page.is_closed():
                self._cleanup_bot()
                self.bridge.log_to_ui(f"[Step 1] Launching browser to {base_url}...", "info")
                self.bot = EPRBot(
                    base_url=base_url,
                    user_data_dir=paths.BROWSER_PROFILE,
                    history_path=paths.SIGNIN_HISTORY,
                    headless=HEADLESS,
                    step_delay=delay,
                    on_log=lambda msg, lvl: self.bridge.log_to_ui(msg, lvl)
                )
                self.bot.start_browser()
            else:
                self.bot.step_delay = delay

            # 2. Section page and session verification
            curr_url = self._safe_url()
            self.bridge.log_to_ui(f"[Session Check] Inspecting active browser page ({curr_url or 'blank'})...", "info")

            # Condition A: Operator is ALREADY on the active section page
            if self.bot.is_on_section_page():
                self.bridge.log_to_ui(f"[Active Page Verified] Already on active section page ({curr_url}). Proceeding directly with automation.", "success")
                self.bot.current_section_url = curr_url

            # Condition B: Operator is signed in (e.g. on portal/dashboard), but not yet on a section page
            elif self.bot.is_logged_in():
                self.bridge.log_to_ui(f"[Signed In] Login verified ({curr_url}). Navigating to target section: {target_section_url}...", "info")
                self.bot.navigate(target_section_url)
                self.bot.wait(1.5)
                curr_url = self._safe_url()
                self.bot.current_section_url = curr_url
                self.bridge.log_to_ui(f"[Target Section Confirmed] Now on section page: {curr_url}", "success")

            # Condition C: Neither on section page nor logged in -> Wait for user sign-in
            else:
                login_target = f"{base_url}/login"
                if "/login" not in curr_url.lower():
                    self.bridge.log_to_ui(f"Navigating to login page: {login_target}", "info")
                    self.bot.open_login_fresh()
                self.bridge.log_to_ui("[Waiting for Sign-In] Please sign in in the browser window...", "warning")
                self.emit_status("waiting_login", "Waiting for user sign-in in browser window...", self._safe_url())

                # Wait up to 300 seconds for login or arrival on section page
                is_ready = False
                for sec in range(1, 301):
                    if self.stop_event.is_set():
                        self.bridge.log_to_ui("Automation cancelled by user.", "warning")
                        self.emit_status("closed", "Cancelled", self._safe_url())
                        return
                    if not self.bot.context or not [p for p in self.bot.context.pages if not p.is_closed()]:
                        self.bridge.log_to_ui("Browser window closed during sign-in wait.", "warning")
                        self.emit_status("closed", "Browser closed", "")
                        return
                    if self.bot.is_on_section_page() or self.bot.is_logged_in():
                        is_ready = True
                        break
                    if self.bot.heal_if_expired():
                        self.bridge.log_to_ui("[Auto-Fix] 'Page Expired' cleared - please sign in again.", "warning")
                    self.bot.refresh_login_if_stale()
                    if sec % 10 == 0:
                        self.bridge.log_to_ui(f"[Waiting for Sign-In] Waiting for sign-in ({sec}s / 300s elapsed, current URL: {self._safe_url()})...", "info")
                    self.bot._sleep(1)  # keeps Playwright events flowing so the sign-in is noticed

                if not is_ready:
                    self.bridge.log_to_ui("[Timeout] Sign-in wait timed out after 300s. Please sign in and try again.", "error")
                    self.emit_status("closed", "Sign-in timed out", self._safe_url())
                    return

                # Arrived on section or logged in: ensure on target section page
                if self.bot.is_on_section_page():
                    curr_url = self._safe_url()
                    self.bridge.log_to_ui(f"[Active Page Detected] Section page verified ({curr_url}).", "success")
                    self.bot.current_section_url = curr_url
                else:
                    self.bridge.log_to_ui(f"Navigating to target section: {target_section_url}...", "info")
                    self.bot.navigate(target_section_url)
                    self.bot.wait(1.5)
                    curr_url = self._safe_url()
                    self.bot.current_section_url = curr_url
                    self.bridge.log_to_ui(f"[Target Section Confirmed] Now on section page: {curr_url}", "success")

            # Fresh run (Start or Restart): wipe previous results so counts/report start from zero
            if not is_resume:
                self.bot.results = []

            # 4. Initialize or restore crash recovery journal
            total = len(entries)
            if journal:
                if is_resume and journal.has_resumable_checkpoint():
                    cp = journal.load_checkpoint()
                    if cp:
                        completed_indices = set(cp.get("completed_indices", []))
                        self.bridge.log_to_ui(
                            f"[Crash Recovery] Resuming batch: skipping {len(completed_indices)} already completed shops.",
                            "warning"
                        )
                else:
                    journal.init_batch(total_shops=total, section_id=str(section_id), env=env, selected_column=amount_col)

            self.emit_status("running", f"Automating {total} shops...", self._safe_url())
            self.bridge.log_to_ui(f"[Step 2] Automation triggered! Processing {total} shops on active page...", "info")
            self.bot.inject_operator_shield()

            consecutive_network_errors = 0

            for idx, entry in enumerate(entries, start=1):
                if self.stop_event.is_set():
                    self.bridge.log_to_ui("Automation stopped by operator.", "warning")
                    break

                # Atomic pause gate
                if not self.pause_event.is_set():
                    self.bot.remove_operator_shield()
                    while not self.pause_event.is_set() and not self.stop_event.is_set():
                        self.pause_event.wait(timeout=0.5)
                    if self.stop_event.is_set():
                        break
                    self.bot.inject_operator_shield()

                if not self.bot.page or self.bot.page.is_closed():
                    self.bridge.log_to_ui("Browser window was closed unexpectedly. Halting batch safely.", "error")
                    break

                shop = entry.get("shop_name", "")
                amt = entry.get("amount", 0)
                row_key = entry.get("row", idx)

                # Skip shops already recorded in resumed checkpoint
                if row_key in completed_indices or idx in completed_indices:
                    self.bridge.log_to_ui(f"[{idx}/{total}] Resumed checkpoint: skipping already completed '{shop}'.", "info")
                    self.bridge.hub.push("progress", current=idx, total=total, status="SUCCESS", shop=shop, amount=amt)
                    continue

                self.bridge.log_to_ui(f"[{idx}/{total}] Processing: '{shop}' -> Rs. {amt:,.2f} (Cash)...", "info")
                res = self.bot.enter_payment_for_shop(
                    shop_name=shop,
                    amount=amt,
                    row_number=row_key,
                    payment_method="Cash"
                )

                # Mid-batch Session Expiration Trap (HTTP 419 / /login redirect)
                if res.get("status") == "SESSION_EXPIRED":
                    self.bot.remove_operator_shield()
                    self.bridge.log_to_ui(
                        f"[Session Expired] ERP session timed out at shop #{idx} ('{shop}'). Please sign in in the browser window to resume...",
                        "warning"
                    )
                    self.emit_status("waiting_login", "Session expired. Please sign in to resume...", self._safe_url())

                    try:
                        self.bot.open_login_fresh()   # fresh login page, stale cookies/cache removed
                    except Exception:
                        pass
                    recovered = False
                    for _ in range(300):
                        if self.stop_event.is_set() or not self.bot.page or self.bot.page.is_closed():
                            break
                        if self.bot.is_logged_in():
                            recovered = True
                            break
                        self.bot.heal_if_expired()
                        self.bot.refresh_login_if_stale()
                        self.bot._sleep(1)

                    if recovered and not self.stop_event.is_set():
                        self.bridge.log_to_ui("[Session Restored] Re-navigating to active section and retrying shop...", "success")
                        if not self.bot.is_on_section_page():
                            self.bot.navigate(self.bot.current_section_url or target_section_url)
                            self.bot.wait(1.5)
                        self.emit_status("running", f"Automating {total} shops...", self._safe_url())
                        self.bot.inject_operator_shield()
                        res = self.bot.enter_payment_for_shop(
                            shop_name=shop,
                            amount=amt,
                            row_number=row_key,
                            payment_method="Cash"
                        )
                    else:
                        self.bridge.log_to_ui("[Halted] Session was not restored. Batch paused cleanly at checkpoint.", "error")
                        break

                status = res.get("status", "FAILED")

                # Persist checkpoint progress
                if journal and status not in ("SESSION_EXPIRED", "NO_PAGE"):
                    journal.record_shop_progress(row_key, {
                        "shop_name": shop,
                        "amount": amt,
                        "status": status
                    })

                self.bridge.hub.push("progress", current=idx, total=total, status=status, shop=shop, amount=amt)

                # Network Error Circuit Breaker (3 consecutive network/browser failures)
                if status in ("NETWORK_ERROR", "NO_PAGE", "ERROR", "UNCERTAIN_TIMEOUT"):
                    consecutive_network_errors += 1
                    if consecutive_network_errors >= 3:
                        self.bridge.log_to_ui(
                            "[Circuit Breaker] 3 consecutive network/server errors detected. Pausing batch for operator review.",
                            "error"
                        )
                        self.pause_event.clear()
                        self.emit_status("paused", "Circuit breaker paused (3 errors)", self._safe_url())
                        consecutive_network_errors = 0
                else:
                    consecutive_network_errors = 0

                if not self.stop_event.is_set():
                    self.bot.human_delay(delay)

            if journal and not self.stop_event.is_set():
                journal.mark_completed()

            if self.stop_event.is_set():
                self.bridge.log_to_ui("[Batch Stopped] Partial progress saved to checkpoint.", "warning")
            else:
                self.bridge.log_to_ui("[Batch Complete] All payments processed successfully!", "success")

            rep_path = self.bot.export_report(output_dir=_reports_dir())
            self.bridge.hub.push("finished", path=rep_path)

            self.bridge.log_to_ui("Browser window left open for inspection.", "info")
            self.emit_status("ready_section", "Batch complete. Browser open.", self._safe_url())

        except Exception as e:
            self.bridge.log_to_ui(f"Automation execution error: {e}", "error")
            self.emit_status("error", f"Error: {e}", self._safe_url())
        finally:
            self.is_running = False
            with self._cmd_lock:
                self._start_pending = False
            WindowsExecutionGuard.release_keep_awake()
            try:
                if self.bot and self.bot.page and not self.bot.page.is_closed():
                    self.bot.remove_operator_shield()
            except Exception:
                pass


class ModernBridge:
    """Backend API (same method names the dashboard used through pywebview)."""

    def __init__(self):
        self.hub = _EventHub()
        self.current_file: str = ""
        self.selected_column: str = "Payments (PKR)"
        self.target_env: str = self._load_saved_target_env()
        self.metadata: Dict[str, Any] = {}
        self.entries: List[Dict[str, Any]] = []
        self.available_columns: List[str] = ["Payments (PKR)", "Remaining (PKR)", "Auto Detect"]
        self.mock_server_running: bool = False
        self.worker = BotWorker(self)

    def _load_saved_target_env(self) -> str:
        try:
            if os.path.isfile(paths.AUTOPILOT_PREFS):
                with open(paths.AUTOPILOT_PREFS, "r", encoding="utf-8") as f:
                    data = json.load(f) or {}
                env = str(data.get("target_env", "")).strip().lower()
                if env in ("test", "live"):
                    return env
        except Exception:
            pass
        return "test"

    def _save_target_env(self, env: str) -> str:
        clean = str(env or "").strip().lower()
        if clean not in ("test", "live"):
            clean = "test"
        self.target_env = clean
        try:
            os.makedirs(os.path.dirname(paths.AUTOPILOT_PREFS), exist_ok=True)
            prefs = {}
            if os.path.isfile(paths.AUTOPILOT_PREFS):
                try:
                    with open(paths.AUTOPILOT_PREFS, "r", encoding="utf-8") as f:
                        prefs = json.load(f) or {}
                except Exception:
                    prefs = {}
            prefs["target_env"] = clean
            tmp = paths.AUTOPILOT_PREFS + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(prefs, f, indent=2)
            os.replace(tmp, paths.AUTOPILOT_PREFS)
        except Exception:
            pass
        return clean

    def set_target_env(self, env: str) -> Dict[str, Any]:
        saved = self._save_target_env(env)
        return {"success": True, "target_env": saved}

    def log_to_ui(self, message: str, level: str = "info"):
        self.hub.push("log", message=str(message), level=level)

    def get_events(self, since: int = 0) -> Dict[str, Any]:
        items, last = self.hub.since(int(since or 0))
        return {"events": items, "last_id": last}

    def _reload_file_data(self):
        """Reload file metadata, dynamic columns, and entries."""
        if not self.current_file or not os.path.exists(self.current_file):
            self.metadata = {}
            self.entries = []
            self.available_columns = ["Payments (PKR)", "Remaining (PKR)", "Auto Detect"]
            return

        self.metadata = extract_report_metadata(self.current_file)
        headers = get_file_headers(self.current_file)

        # Build available column options
        cols = ["Payments (PKR)", "Remaining (PKR)", "Auto Detect"]
        for h in headers:
            if any(k in h.lower() for k in ["payment", "recovery", "amount", "remaining", "balance", "due", "dues", "pkr"]):
                if h not in cols:
                    cols.append(h)
        self.available_columns = cols

        # Load entries strictly based on selected column (no automatic column mutation)
        pref = None if self.selected_column == "Auto Detect" else self.selected_column
        self.entries = load_recovery_data(self.current_file, preferred_amount_col=pref)

    def get_current_state(self) -> Dict[str, Any]:
        """Returns the initial state package to initialize the web UI."""
        dynamic_prompt = generate_dynamic_ai_prompt(self.current_file) if self.current_file else ""
        checkpoint = None
        if self.current_file and os.path.exists(self.current_file):
            journal = BatchRecoveryJournal(self.current_file)
            checkpoint = journal.load_checkpoint()

        return {
            "filename": os.path.basename(self.current_file) if self.current_file else "No file loaded",
            "file_path": self.current_file,
            "metadata": self.metadata,
            "selected_column": self.selected_column,
            "target_env": self.target_env,
            "available_columns": self.available_columns,
            "entries": self.entries,
            "dynamic_prompt": dynamic_prompt,
            "browser_state": self.worker.browser_state,
            "status_message": self.worker.status_message,
            "active_url": self.worker.active_url,
            "checkpoint": checkpoint
        }

    def browse_file(self) -> Dict[str, Any]:
        """Native Windows file dialog (the server runs on the same PC as the user)."""
        if self.worker.is_running:
            return {"success": False, "error": "Cannot switch report while automation is active"}
        chosen = _pick_report_file()
        if chosen and os.path.exists(chosen):
            return self.load_file(chosen)
        return {"success": False}

    def load_file(self, path: str) -> Dict[str, Any]:
        if self.worker.is_running:
            return {"success": False, "error": "Cannot switch report while automation is active"}
        path = str(path or "").strip().strip('"')
        if not path or not os.path.isfile(path):
            return {"success": False, "error": "File not found"}
        if not path.lower().endswith((".xlsx", ".xls", ".csv")):
            return {"success": False, "error": "Only Excel (.xlsx/.xls) or CSV files are supported"}
        self.current_file = os.path.abspath(path)
        self.selected_column = "Payments (PKR)"
        self._reload_file_data()
        return {"success": True, "data": self.get_current_state()}

    def change_amount_column(self, col_name: str) -> Dict[str, Any]:
        """Change active amount column (e.g. Payments vs Remaining) and refresh queue."""
        if self.worker.is_running:
            return {"success": False, "error": "Cannot change column while automation is active"}
        self.selected_column = col_name
        self._reload_file_data()
        return {"success": True, "data": self.get_current_state()}

    def clear_browser_cache(self) -> Dict[str, Any]:
        """Manual button: wipe cache + this site's stale cookies and load a fresh login page."""
        w = self.worker
        if w.is_running:
            return {"success": False, "error": "Automation is running - stop it first."}
        if not w.bot or not w.bot.page or w.bot.page.is_closed():
            return {"success": False, "error": "Browser is not open. Click Step 1 (cache is cleared automatically on open)."}

        def _fn(worker):
            try:
                worker.bot._cdp_clear_cache()
                worker.bot.open_login_fresh()
                self.log_to_ui("[Cache Cleared] Fresh sign-in page loaded. Sign-in history is kept.", "success")
                worker.emit_status("waiting_login", "Cache cleared. Please sign in.", worker._safe_url())
            except Exception as ex:
                self.log_to_ui(f"Cache clear failed: {ex}", "error")

        w.cmd_queue.put(("EXEC_FN", {"fn": _fn}))
        return {"success": True}

    def get_signin_history(self) -> Dict[str, Any]:
        """Remembered sign-in e-mails (never passwords)."""
        try:
            with open(paths.SIGNIN_HISTORY, "r", encoding="utf-8") as f:
                items = json.load(f).get("logins", [])
        except Exception:
            items = []
        items.sort(key=lambda i: i.get("last_used", ""), reverse=True)
        return {"success": True, "logins": items}

    def forget_signin_history(self) -> Dict[str, Any]:
        try:
            if os.path.exists(paths.SIGNIN_HISTORY):
                os.remove(paths.SIGNIN_HISTORY)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def start_mock_server(self) -> Dict[str, Any]:
        """Start local Flask ERP simulator on port 5000 in background (test mode only)."""
        if self.mock_server_running:
            return {"success": True, "message": "Already running"}

        def _run():
            try:
                from mock_server import app as mock_app
                self.mock_server_running = True
                mock_app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
            except Exception as e:
                self.mock_server_running = False
                self.log_to_ui(f"Test server error: {e}", "error")

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        time.sleep(1)
        return {"success": True}

    def open_browser(self, env: str, section_id: str) -> Dict[str, Any]:
        """Trigger Step 1: Open browser window and monitor sign-in / navigation."""
        clean_env = self._save_target_env(env)
        accepted = self.worker.enqueue_open_browser(clean_env, section_id)
        if not accepted:
            return {"success": False, "error": "Browser open already in progress or automation running"}
        return {"success": True}

    def start_automation(self, env: str, section_id: str, delay: float, amount_col: str) -> Dict[str, Any]:
        """Trigger Step 2: Start automation on active page or navigate if needed."""
        clean_env = self._save_target_env(env)
        if not self.current_file:
            return {"success": False, "error": "No report file loaded. Please click 'Browse File...' to select an Excel or CSV file."}

        if amount_col and amount_col != self.selected_column:
            self.selected_column = amount_col
            self._reload_file_data()

        if not self.entries:
            return {"success": False, "error": f"Queue has 0 entries for column '{self.selected_column}'. Please select a column with valid amounts or fill payments."}

        accepted = self.worker.enqueue_start_automation({
            "env": clean_env,
            "section_id": section_id,
            "delay": delay,
            "amount_col": self.selected_column,
            "file_path": self.current_file,
            "is_resume": False,
            "entries": list(self.entries)
        })
        if not accepted:
            return {"success": False, "error": "Automation already running or starting"}
        return {"success": True}

    def resume_automation(self, env: str, section_id: str, delay: float, amount_col: str) -> Dict[str, Any]:
        """Resume an interrupted batch using the saved checkpoint journal."""
        clean_env = self._save_target_env(env)
        if not self.current_file:
            return {"success": False, "error": "No report file loaded. Please click 'Browse File...' to select an Excel or CSV file."}

        if amount_col and amount_col != self.selected_column:
            self.selected_column = amount_col
            self._reload_file_data()

        if not self.entries:
            return {"success": False, "error": f"Queue has 0 entries for column '{self.selected_column}'. Please select a column with valid amounts."}

        accepted = self.worker.enqueue_start_automation({
            "env": clean_env,
            "section_id": section_id,
            "delay": delay,
            "amount_col": self.selected_column,
            "file_path": self.current_file,
            "is_resume": True,
            "entries": list(self.entries)
        })
        if not accepted:
            return {"success": False, "error": "Automation already running or starting"}
        return {"success": True}

    def restart_automation(self, env: str, section_id: str, delay: float, amount_col: str) -> Dict[str, Any]:
        """Restart from zero: drop the saved checkpoint, reset all progress, run the whole list again."""
        clean_env = self._save_target_env(env)
        if self.worker.is_running:
            return {"success": False, "error": "Automation is already running. Stop it first."}
        if not self.current_file:
            return {"success": False, "error": "No report file loaded. Please click 'Browse File...' to select an Excel or CSV file."}

        if amount_col and amount_col != self.selected_column:
            self.selected_column = amount_col
            self._reload_file_data()

        if not self.entries:
            return {"success": False, "error": f"Queue has 0 entries for column '{self.selected_column}'."}

        BatchRecoveryJournal(self.current_file).clear_checkpoint()

        accepted = self.worker.enqueue_start_automation({
            "env": clean_env,
            "section_id": section_id,
            "delay": delay,
            "amount_col": self.selected_column,
            "file_path": self.current_file,
            "is_resume": False,
            "entries": list(self.entries)
        })
        if not accepted:
            return {"success": False, "error": "Automation already running or starting"}
        return {"success": True}

    def discard_checkpoint(self) -> Dict[str, Any]:
        """Clear saved crash recovery checkpoint for the current file."""
        if self.current_file:
            journal = BatchRecoveryJournal(self.current_file)
            journal.clear_checkpoint()
        return {"success": True, "data": self.get_current_state()}

    def toggle_pause(self) -> Dict[str, Any]:
        paused = self.worker.request_pause()
        return {"success": True, "paused": paused}

    def stop_automation(self) -> Dict[str, Any]:
        self.worker.request_stop()
        return {"success": True}

    def export_audit_report(self) -> Dict[str, Any]:
        if self.worker.bot and self.worker.bot.audit_log:
            p = self.worker.bot.export_report(output_dir=_reports_dir())
            return {"success": True, "path": p}
        return {"success": False, "error": "No audit records recorded yet"}

    def apply_ai_payments(self, raw_text: str) -> Dict[str, Any]:
        """Parses AI response text and injects numbers into active Excel file."""
        if self.worker.is_running:
            return {"success": False, "error": "Cannot modify Excel while automation is running"}
        if not self.current_file or not os.path.exists(self.current_file):
            return {"success": False, "error": "No active Excel report file"}

        records = parse_ai_response_text(raw_text)
        if not records:
            return {"success": False, "error": "Could not extract payment amounts from text"}

        try:
            res = apply_payments_to_excel(self.current_file, records, create_backup=True)
            self.selected_column = "Payments (PKR)"
            if res.get("saved_path") and os.path.exists(res["saved_path"]):
                self.current_file = os.path.abspath(res["saved_path"])
            self._reload_file_data()
            return {
                "success": True,
                "matched_count": res["matched_count"],
                "total_amount": res["total_amount"],
                "backup_path": res["backup_path"],
                "saved_path": res.get("saved_path", self.current_file),
                "used_fallback": res.get("used_fallback", False),
                "data": self.get_current_state()
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def create_sample_template(self) -> Dict[str, Any]:
        if self.worker.is_running:
            return {"success": False, "error": "Cannot create template while automation is active"}
        out = os.path.join(paths.AUTOPILOT_DATA, "sample_recovery_list.xlsx")
        create_sample_excel(out)
        self.current_file = out
        self.selected_column = "Remaining (PKR)"
        self._reload_file_data()
        return {"success": True, "data": self.get_current_state()}


def _pick_report_file() -> Optional[str]:
    """Windows open-file dialog via PowerShell (falls back to tkinter)."""
    try:
        import base64
        import subprocess
        ps = (
            "[System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms') | Out-Null\n"
            "$f = New-Object System.Windows.Forms.OpenFileDialog\n"
            "$f.Title = 'Select Recovery Report'\n"
            "$f.Filter = 'Excel and CSV (*.xlsx;*.xls;*.csv)|*.xlsx;*.xls;*.csv|All Files (*.*)|*.*'\n"
            "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) "
            "{ [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Output $f.FileName }\n"
        )
        enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", enc],
                           capture_output=True, text=True, encoding="utf-8",
                           creationflags=0x08000000 if os.name == "nt" else 0)
        lines = [l.strip() for l in p.stdout.splitlines() if l.strip()]
        if lines and os.path.exists(lines[-1]):
            return lines[-1]
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            title="Select Recovery Report",
            filetypes=[("Excel and CSV Files", "*.xlsx *.xls *.csv"), ("All Files", "*.*")])
        root.destroy()
        return path or None
    except Exception:
        return None


_bridge: Optional[ModernBridge] = None
_bridge_lock = threading.Lock()

# Only these methods may be called from the browser.
ALLOWED_METHODS = {
    "get_current_state", "browse_file", "load_file", "change_amount_column", "set_target_env", "start_mock_server",
    "open_browser", "start_automation", "resume_automation", "restart_automation",
    "discard_checkpoint", "toggle_pause", "stop_automation", "export_audit_report",
    "apply_ai_payments", "create_sample_template", "get_events",
    "clear_browser_cache", "get_signin_history", "forget_signin_history",
}


def get_bridge() -> ModernBridge:
    global _bridge
    with _bridge_lock:
        if _bridge is None:
            _bridge = ModernBridge()
        return _bridge


def call(method: str, args: Optional[list] = None) -> Any:
    if method not in ALLOWED_METHODS:
        raise KeyError(method)
    return getattr(get_bridge(), method)(*(args or []))


def shutdown():
    """Close the automation browser when the application exits."""
    if _bridge is not None:
        try:
            _bridge.worker.request_stop()
            _bridge.worker._cleanup_bot()
        except Exception:
            pass
