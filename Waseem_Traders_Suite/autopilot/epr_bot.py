"""
EPR Data Entry Automation Bot Engine
Automates shop payment records in the Distribution Management System (awan-traders.com).
Uses Playwright with persistent browser context, robust DOM selectors, and audit logging.
"""

import os
import re
import sys
import time
import random
import logging
import subprocess
import json
import threading
from urllib.parse import urlparse
from decimal import Decimal
from datetime import datetime
from typing import List, Dict, Any, Optional, Callable
from playwright.sync_api import sync_playwright, BrowserContext, Page, TimeoutError as PlaywrightTimeoutError

from urdu_normalizer import UrduNormalizer
from fuzzy_matcher import BilingualShopMatcher
from financial_sanitizer import FinancialSanitizer
from windows_guard import configure_utf8_console

# Ensure Windows consoles handle Urdu UTF-8 logs without cp1252 crashes
configure_utf8_console()

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("EPRBot")


# Runs on every page of the automation browser. On a login form it (a) offers previously used
# e-mails (datalist + pre-fills the last one) and (b) reports the e-mail used on submit so it is
# remembered. Passwords are never read or stored by this script.
LOGIN_ASSIST_JS = r"""
(() => {
  if (window.top !== window) return;
  const attach = async () => {
    try {
      const pw = document.querySelector("input[type='password']");
      if (!pw || window.__eprAssist) return;
      const scope = pw.form || document;
      const em = scope.querySelector("input[type='email'],input[name='email'],input[name='username'],input[name='login'],input[type='text']");
      if (!em) return;
      window.__eprAssist = true;

      // Allow Chrome/Edge built-in Password Manager & Autofill to save and fill credentials
      try {
        if (pw.form) pw.form.setAttribute('autocomplete', 'on');
        if (em.getAttribute('autocomplete') === 'off') em.setAttribute('autocomplete', 'username');
        if (pw.getAttribute('autocomplete') === 'off') pw.setAttribute('autocomplete', 'current-password');
      } catch (e) {}

      let list = [];
      try { if (typeof window.__eprGetEmails === 'function') list = await window.__eprGetEmails(); } catch (e) {}
      if (list && list.length) {
        let dl = document.getElementById('__epr_emails');
        if (!dl) {
          dl = document.createElement('datalist');
          dl.id = '__epr_emails';
          document.body.appendChild(dl);
        }
        dl.innerHTML = '';
        list.forEach(v => { const o = document.createElement('option'); o.value = v; dl.appendChild(o); });
        em.setAttribute('list', '__epr_emails');
        if (!em.value) {
          em.value = list[0];
          em.dispatchEvent(new Event('input', {bubbles: true}));
          em.dispatchEvent(new Event('change', {bubbles: true}));
          try { pw.focus(); } catch (e) {}
        }
      }

      let lastSaved = '';
      let saveTimer = null;
      const saveNow = () => {
        try {
          const v = (em.value || '').trim();
          if (v && v !== lastSaved && typeof window.__eprRememberLogin === 'function') {
            lastSaved = v;
            window.__eprRememberLogin(v);
          }
        } catch (e) {}
      };
      // Save before form submit navigates away (input debounce + blur/change + submit)
      em.addEventListener('input', () => { clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 350); }, true);
      em.addEventListener('change', saveNow, true);
      em.addEventListener('blur', saveNow, true);
      scope.addEventListener('submit', saveNow, true);
      pw.addEventListener('keydown', ev => { if (ev.key === 'Enter') saveNow(); }, true);
      scope.querySelectorAll("button[type='submit'],input[type='submit']").forEach(b => b.addEventListener('click', saveNow, true));
    } catch (e) {}
  };
  const boot = () => {
    attach();
    try {
      const obs = new MutationObserver(() => { if (!window.__eprAssist) attach(); });
      obs.observe(document.documentElement || document.body, {childList: true, subtree: true});
    } catch (e) {}
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
"""


class EPRBot:
    def __init__(
        self,
        base_url: str = "https://awan-traders.com",
        user_data_dir: str = "browser_profile",
        headless: bool = False,
        slow_mo: int = 0,
        step_delay: float = 0.8,
        on_log: Optional[Callable[[str, str], None]] = None,
        logger_cb: Optional[Callable[[str, str], None]] = None,
        on_progress: Optional[Callable[[int, int, Dict[str, Any], Dict[str, Any]], None]] = None,
        history_path: Optional[str] = None
    ):
        self.base_url = base_url.rstrip("/")
        self.user_data_dir = os.path.abspath(user_data_dir)
        self.headless = headless
        self.slow_mo = slow_mo
        self.step_delay = step_delay
        self.on_log = logger_cb if (logger_cb and not on_log) else on_log
        self.on_progress = on_progress
        self.history_path = history_path
        self._hist_lock = threading.Lock()
        self._login_loaded_at = 0.0
        self._last_heal_check = 0.0
        self._last_hygiene = time.time()

        self.playwright = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.current_section_url: Optional[str] = None
        self._pagination_done_url: Optional[str] = None
        
        self.is_paused = False
        self.is_stopped = False
        self.results: List[Dict[str, Any]] = []

    @property
    def audit_log(self) -> List[Dict[str, Any]]:
        return self.results

    def _sleep(self, seconds: float):
        """Sleep while PUMPING the Playwright event loop.

        Playwright's sync API only updates page.url / tab list / dialogs while it is
        talking to the browser. A plain time.sleep() freezes that, so a sign-in done by
        the operator was never noticed until the next Playwright call (e.g. pressing
        Start). Waiting through page.wait_for_timeout keeps everything live.
        """
        seconds = max(0.0, float(seconds))
        try:
            pg = self.page
            if pg is not None and not pg.is_closed():
                pg.wait_for_timeout(int(seconds * 1000))
                return
            if self.context:
                for other in self.context.pages:
                    if not other.is_closed():
                        other.wait_for_timeout(int(seconds * 1000))
                        return
        except Exception:
            pass
        time.sleep(seconds)

    @staticmethod
    def _live_url(page: Page) -> str:
        """Real current URL straight from the browser (not Playwright's cached value)."""
        try:
            return str(page.evaluate("() => location.href") or "")
        except Exception:
            try:
                return page.url or ""
            except Exception:
                return ""

    @staticmethod
    def _is_login_url(url: str) -> bool:
        path = re.sub(r"^https?://[^/]+", "", (url or "").lower()).split("?")[0].split("#")[0]
        return path.rstrip("/").endswith("/login") or path.rstrip("/") == "/login" or "/login/" in path

    def navigate(self, url_or_section: str):
        """Navigate browser to a URL or section."""
        if not self.page or self.page.is_closed():
            self.start_browser()
        if str(url_or_section).startswith("http://") or str(url_or_section).startswith("https://"):
            self.current_section_url = str(url_or_section)
            self.page.goto(str(url_or_section), wait_until="domcontentloaded", timeout=30000)
        else:
            self.set_current_section(url_or_section)

    def wait(self, seconds: float):
        """Pause execution for a given duration in seconds."""
        self._sleep(seconds)

    def enter_payment_for_shop(
        self,
        shop_name: str,
        amount: float,
        row_number: int = 0,
        payment_method: str = "Cash",
        notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """Convenience method to enter payment for a single shop and track in results."""
        res = self.record_single_payment(
            shop_name=shop_name,
            amount=amount,
            payment_method=payment_method,
            notes=notes
        )
        self.results.append(res)
        return res

    def log(self, message: str, level: str = "info"):
        """Emit log message to console and callback."""
        if level == "error":
            logger.error(message)
        elif level == "warning":
            logger.warning(message)
        else:
            logger.info(message)
            
        if self.on_log:
            try:
                self.on_log(message, level)
            except Exception:
                pass

    def _purge_orphaned_browser_processes(self, force_kill: bool = False):
        """Gracefully close orphaned Chrome/Edge processes holding our exact user_data_dir locked."""
        if sys.platform == "win32":
            try:
                norm_dir = os.path.normpath(self.user_data_dir).replace("'", "''")
                if force_kill:
                    cmd = (
                        f"Get-CimInstance Win32_Process -Filter \"name = 'chrome.exe' or name = 'msedge.exe'\" "
                        f"| Where-Object {{ $_.CommandLine -like '*{norm_dir}*' }} "
                        f"| ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"
                    )
                else:
                    # Ask main window to close gracefully first so SQLite flushes Login Data & Cookies
                    cmd = (
                        f"Get-CimInstance Win32_Process -Filter \"name = 'chrome.exe' or name = 'msedge.exe'\" "
                        f"| Where-Object {{ $_.CommandLine -like '*{norm_dir}*' }} "
                        f"| ForEach-Object {{ $p = Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue; "
                        f"if ($p -and $p.MainWindowHandle -ne 0) {{ $null = $p.CloseMainWindow() }} }}"
                    )
                subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, timeout=6)
                time.sleep(0.8 if not force_kill else 0.3)
            except Exception:
                pass

    def _ensure_profile_password_prefs(self):
        """Ensure Chrome/Edge persistent profile keeps Password Manager & credential saving enabled."""
        try:
            default_dir = os.path.join(self.user_data_dir, "Default")
            os.makedirs(default_dir, exist_ok=True)
            pref_path = os.path.join(default_dir, "Preferences")
            prefs = {}
            if os.path.isfile(pref_path):
                try:
                    with open(pref_path, "r", encoding="utf-8") as f:
                        prefs = json.load(f) or {}
                except Exception:
                    prefs = {}
            prefs["credentials_enable_service"] = True
            prefs["credentials_enable_autosignin"] = True
            prof = prefs.get("profile")
            if not isinstance(prof, dict):
                prof = {}
            prof["password_manager_enabled"] = True
            prof["password_manager_leak_detection"] = False
            prefs["profile"] = prof
            tmp = pref_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(prefs, f)
            os.replace(tmp, pref_path)
        except Exception as e:
            logger.debug(f"Could not write profile preferences: {e}")

    def start_browser(self) -> Page:
        """Launch browser with persistent profile so login state, cookies, and saved passwords persist."""
        if self.page and not self.page.is_closed():
            return self.page
            
        # Safely dispose any lingering context or playwright instance before starting
        if self.context:
            try:
                self.context.close()
            except Exception:
                pass
            self.context = None
        if self.playwright:
            try:
                self.playwright.stop()
            except Exception:
                pass
            self.playwright = None
        self.page = None

        self.log(f"Launching browser with profile: {self.user_data_dir}...")
        os.makedirs(self.user_data_dir, exist_ok=True)
        self._ensure_profile_password_prefs()
        
        # Clean stale Chromium lockfiles if unowned
        for lock_name in ["lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket"]:
            lock_path = os.path.join(self.user_data_dir, lock_name)
            if os.path.exists(lock_path) or os.path.islink(lock_path):
                try:
                    os.remove(lock_path)
                except (PermissionError, OSError):
                    pass

        launch_args = [
            "--start-maximized",
            "--disable-infobars",
            "--disable-blink-features=AutomationControlled",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            # Keep HTTP cache tiny so old CSRF login HTML is never served, while Cookies/Login Data persist
            "--disk-cache-size=1",
            "--media-cache-size=1",
        ]
        ignore_args = [
            "--no-sandbox",
            "--enable-automation",
            "--password-store=basic",
            "--use-mock-keychain",
        ]

        self.playwright = sync_playwright().start()
        
        # Try launch with channel='chrome', fallback to msedge, then bundled chromium
        try:
            self.context = self.playwright.chromium.launch_persistent_context(
                user_data_dir=self.user_data_dir,
                channel="chrome",
                headless=self.headless,
                slow_mo=self.slow_mo,
                viewport={"width": 1366, "height": 768},
                args=launch_args,
                ignore_default_args=ignore_args
            )
        except Exception as e:
            self.log(f"Chrome launch attempt: {e}", "warning")
            # Graceful close first, force only if still locked
            self._purge_orphaned_browser_processes(force_kill=False)
            for lock_name in ["lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket"]:
                lp = os.path.join(self.user_data_dir, lock_name)
                try:
                    if os.path.exists(lp):
                        os.remove(lp)
                except Exception:
                    pass
            self.context = None
            # Windows always ships Microsoft Edge: use it when Google Chrome is not installed
            if sys.platform == "win32":
                try:
                    self.context = self.playwright.chromium.launch_persistent_context(
                        user_data_dir=self.user_data_dir,
                        channel="msedge",
                        headless=self.headless,
                        slow_mo=self.slow_mo,
                        viewport={"width": 1366, "height": 768},
                        args=launch_args,
                        ignore_default_args=ignore_args
                    )
                    self.log("Google Chrome not found - using Microsoft Edge instead.", "warning")
                except Exception as e_edge:
                    self.log(f"Edge launch attempt: {e_edge}", "warning")
                    self.context = None
            if self.context is None:
                try:
                    self._purge_orphaned_browser_processes(force_kill=True)
                    self.context = self.playwright.chromium.launch_persistent_context(
                        user_data_dir=self.user_data_dir,
                        headless=self.headless,
                        slow_mo=self.slow_mo,
                        viewport={"width": 1366, "height": 768},
                        args=launch_args,
                        ignore_default_args=ignore_args
                    )
                except Exception as e2:
                    self.log(f"Profile locked by another process. Launching with fallback profile: {e2}", "warning")
                    alt_dir = f"{self.user_data_dir}_fallback"
                    os.makedirs(alt_dir, exist_ok=True)
                    self.context = self.playwright.chromium.launch_persistent_context(
                        user_data_dir=alt_dir,
                        headless=self.headless,
                        slow_mo=self.slow_mo,
                        viewport={"width": 1366, "height": 768},
                        args=launch_args,
                        ignore_default_args=ignore_args
                    )

        # Inject stealth context script
        try:
            self.context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
                window.chrome = window.chrome || {};
                window.chrome.runtime = window.chrome.runtime || {};
            """)
        except Exception:
            pass

        # Sign-in history helpers (remember e-mails used to sign in; never the password)
        try:
            self.context.expose_binding("__eprGetEmails", lambda src: self.get_signin_history_emails())
            self.context.expose_binding("__eprRememberLogin", lambda src, email: self._remember_email(email))
            self.context.add_init_script(LOGIN_ASSIST_JS)
        except Exception as e:
            self.log(f"Sign-in history helper not active: {e}", "warning")

        # Track active tabs and auto-accept dialogs across all pages
        self.context.on("page", self._on_new_page)

        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self._bind_page_events(self.page)

        # Auto-clear stale browser cache on every launch (cookies / saved logins are kept)
        self._cdp_clear_cache()

        self.log("Browser window opened successfully.")
        return self.page

    def _bind_page_events(self, p: Page):
        """Bind dialog handlers and default timeouts to a page."""
        try:
            p.set_default_timeout(15000)
            p.on("dialog", lambda dialog: dialog.accept())
        except Exception:
            pass

    def _on_new_page(self, new_p: Page):
        """Handler when a new tab or window is opened in the browser context."""
        try:
            self._bind_page_events(new_p)
            self.page = new_p
            self.log(f"New browser tab detected: {new_p.url or 'loading...'}", "info")
        except Exception:
            pass

    def get_active_page(self) -> Page:
        """Dynamically find and synchronize the active working page across all open tabs.
        
        Prioritizes tabs that are:
        1. On an active section page (/salesperson/sections/, /section/, /sections/)
        2. Logged into the dashboard or salesperson portal (not /login)
        3. The most recently created/interacted open tab
        Fallback to self.page or first available page.
        """
        if not self.context:
            return self.page

        try:
            pages = [p for p in self.context.pages if not p.is_closed()]
            if not pages:
                if not self.page or self.page.is_closed():
                    self.page = self.context.new_page()
                    self._bind_page_events(self.page)
                return self.page

            # Priority 1: Any page currently on a section page containing shops
            for p in reversed(pages):
                try:
                    u = self._live_url(p).lower()
                    if not self._is_login_url(u) and "/payments" not in u:
                        if "/salesperson/sections/" in u or "/section/" in u or "/sections/" in u:
                            self.page = p
                            return p
                        # Check DOM for section search or payment buttons
                        if p.locator("input[placeholder*='Search shops' i], input#searchShops, a:has-text('Make Payment'), button:has-text('Make Payment')").count() > 0:
                            self.page = p
                            return p
                except Exception:
                    pass

            # Priority 2: Any page that is logged in (not /login, contains dashboard/salesperson/sections)
            for p in reversed(pages):
                try:
                    u = self._live_url(p).lower()
                    if not self._is_login_url(u) and ("dashboard" in u or "salesperson" in u or "section" in u):
                        self.page = p
                        return p
                except Exception:
                    pass

            # Priority 3: Any non-login, non-blank page
            for p in reversed(pages):
                try:
                    u = self._live_url(p).lower()
                    if not self._is_login_url(u) and u not in ("about:blank", "chrome://newtab/"):
                        self.page = p
                        return p
                except Exception:
                    pass

            # Priority 4: If self.page is alive and open, keep it
            if self.page and not self.page.is_closed() and self.page in pages:
                return self.page

            # Fallback to the latest open page
            self.page = pages[-1]
            return self.page
        except Exception:
            return self.page


    # ------------------------------------------------------------------
    # Session hygiene: kills the "419 Page Expired" problem on sign-in
    # ------------------------------------------------------------------
    def _site_host(self) -> str:
        try:
            return (urlparse(self.base_url).hostname or "").lower()
        except Exception:
            return ""

    def _cdp_clear_cache(self):
        """Clear the HTTP cache / service workers / cache storage. Cookies and passwords are untouched."""
        try:
            if not self.context:
                return
            p = self.page if (self.page and not self.page.is_closed()) else (self.context.pages[0] if self.context.pages else None)
            if not p:
                return
            sess = self.context.new_cdp_session(p)
            try:
                sess.send("Network.enable")
                sess.send("Network.clearBrowserCache")
                try:
                    sess.send("Storage.clearDataForOrigin", {
                        "origin": self.base_url,
                        "storageTypes": "cache_storage,service_workers,appcache,shader_cache"
                    })
                except Exception:
                    pass
            finally:
                try:
                    sess.detach()
                except Exception:
                    pass
        except Exception as e:
            logger.debug(f"cache clear skipped: {e}")

    def clear_site_cookies(self, only_session: bool = True):
        """Remove stale session/CSRF cookies for this site while preserving Remember-Me & other site cookies."""
        host = self._site_host()
        if not self.context or not host:
            return
        try:
            keep = []
            for c in self.context.cookies():
                d = (c.get("domain") or "").lstrip(".").lower()
                cname = (c.get("name") or "").lower()
                same = bool(d) and (host == d or host.endswith("." + d) or d.endswith("." + host))
                if not same:
                    keep.append(c)
                elif only_session:
                    # Keep persistent remember-me cookies; drop volatile CSRF/session tokens
                    is_volatile = any(k in cname for k in ("session", "xsrf", "csrf", "phpsessid")) and "remember" not in cname
                    if not is_volatile:
                        keep.append(c)
            self.context.clear_cookies()
            if keep:
                self.context.add_cookies(keep)
        except Exception as e:
            logger.debug(f"cookie clear skipped: {e}")

    def _goto_nocache(self, url: str):
        """Open a URL with the cache disabled so the server always sends a fresh page + fresh CSRF token."""
        p = self.get_active_page()
        if not p or p.is_closed():
            p = self.start_browser()
        sess = None
        try:
            sess = self.context.new_cdp_session(p)
            sess.send("Network.enable")
            sess.send("Network.setCacheDisabled", {"cacheDisabled": True})
            sess.send("Network.clearBrowserCache")
        except Exception:
            sess = None
        try:
            p.goto(url, wait_until="domcontentloaded", timeout=30000)
            self.page = p
        finally:
            if sess is not None:
                try:
                    sess.detach()
                except Exception:
                    pass

    def _is_419_page(self, page: Page) -> bool:
        try:
            txt = (page.evaluate(
                "() => ((document.title || '') + ' ' + ((document.body && document.body.innerText) || '').slice(0, 600))"
            ) or "").lower()
            return ("page expired" in txt) or ("419" in txt and "expired" in txt) or ("csrf token mismatch" in txt)
        except Exception:
            return False

    def _login_form_visible(self, page: Page) -> bool:
        try:
            return page.locator("input[type='password']:visible").count() > 0
        except Exception:
            return False

    def open_login_fresh(self):
        """Wipe stale volatile session/CSRF cookies + cache and load a fresh login page (preserving Remember-Me)."""
        self.clear_site_cookies(only_session=True)
        self._goto_nocache(f"{self.base_url}/login")
        self._login_loaded_at = time.time()
        self._sleep(0.5)

    def prepare_session(self) -> str:
        """Called by Step 1. Returns 'logged_in', 'login' (fresh login page ready) or 'unknown'.

        1. Clears HTTP cache. 2. Opens the site: if the saved session / Remember-Me works, keeps it.
        3. Only wipes volatile session cookies if a 419 Page Expired error is detected.
        """
        self._cdp_clear_cache()
        self._goto_nocache(self.base_url)
        self._sleep(1.0)
        p = self.get_active_page()
        url = self._live_url(p) if p else ""
        expired = bool(p) and self._is_419_page(p)
        if expired:
            self.log("Old session / cache was stale (419) - cleared volatile cookies and loaded a fresh login page.", "info")
            self.open_login_fresh()
            return "login"
        if self._is_login_url(url) or (p and self._login_form_visible(p)):
            self._login_loaded_at = time.time()
            return "login"
        if self.is_logged_in():
            self.log("Saved session still valid - no sign-in needed.", "success")
            return "logged_in"
        return "unknown"

    def heal_if_expired(self, force: bool = False) -> bool:
        """If any tab shows Laravel 'Page Expired' (419), auto-clear cookies/cache and reload a fresh login page."""
        now = time.time()
        if not force and now - self._last_heal_check < 2.0:
            return False
        self._last_heal_check = now
        if not self.context:
            return False
        for pg in list(self.context.pages):
            try:
                if pg.is_closed():
                    continue
                u = self._live_url(pg)
                if not u or u.startswith(("about:", "chrome:")):
                    continue
                if self._is_419_page(pg):
                    self.log("'Page Expired' (419) detected - auto-clearing cache/cookies and reopening a fresh sign-in page...", "warning")
                    self.page = pg
                    self.open_login_fresh()
                    self.log("Fresh sign-in page ready. Please sign in again (your e-mail is pre-filled).", "success")
                    return True
            except Exception:
                continue
        return False

    def refresh_login_if_stale(self, max_age: float = 180.0) -> bool:
        """A login page left open for a long time carries an old CSRF token. Reload it (only if nothing was typed)."""
        try:
            p = self.page
            if not p or p.is_closed():
                return False
            if not self._is_login_url(self._live_url(p)):
                self._login_loaded_at = 0.0
                return False
            if not self._login_loaded_at:
                self._login_loaded_at = time.time()
                return False
            if time.time() - self._login_loaded_at < max_age:
                return False
            busy = p.evaluate(
                "() => { const a = document.activeElement; const pw = document.querySelector(\"input[type='password']\");"
                " return !!((pw && pw.value) || (a && a.tagName === 'INPUT' && a.value)); }"
            )
            if busy:
                self._login_loaded_at = time.time() - max_age + 60  # user is typing, check again in a minute
                return False
            self._goto_nocache(f"{self.base_url}/login")
            self._login_loaded_at = time.time()
            self.log("Login page auto-refreshed (keeps the security token fresh).", "info")
            return True
        except Exception:
            return False

    def periodic_hygiene(self, every: float = 900.0):
        """Silent cache clean-up every ~15 minutes while idle."""
        if time.time() - self._last_hygiene >= every:
            self._last_hygiene = time.time()
            self._cdp_clear_cache()

    # ---- sign-in history (e-mails only) ----
    def _hist_read(self) -> List[Dict[str, Any]]:
        if not self.history_path:
            return []
        try:
            with open(self.history_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = data.get("logins", []) if isinstance(data, dict) else []
            return [i for i in items if isinstance(i, dict) and i.get("email")]
        except Exception:
            return []

    def _hist_write(self, items: List[Dict[str, Any]]):
        if not self.history_path:
            return
        try:
            os.makedirs(os.path.dirname(self.history_path) or ".", exist_ok=True)
            tmp = self.history_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"logins": items}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.history_path)
        except Exception as e:
            logger.debug(f"history write failed: {e}")

    def _remember_email(self, email: str):
        email = (email or "").strip()
        if not email or len(email) > 200:
            return
        with self._hist_lock:
            items = self._hist_read()
            now = datetime.now().isoformat(timespec="seconds")
            for it in items:
                if it.get("email", "").lower() == email.lower():
                    it["last_used"] = now
                    it["count"] = int(it.get("count", 0)) + 1
                    break
            else:
                items.append({"email": email, "last_used": now, "count": 1})
            items.sort(key=lambda i: i.get("last_used", ""), reverse=True)
            self._hist_write(items[:10])

    def get_signin_history_emails(self) -> List[str]:
        with self._hist_lock:
            items = self._hist_read()
        items.sort(key=lambda i: i.get("last_used", ""), reverse=True)
        return [i["email"] for i in items]

    def close(self):
        """Close browser and clean up resources."""
        try:
            self._cdp_clear_cache()  # leave no stale cache behind
        except Exception:
            pass
        try:
            if self.page and not self.page.is_closed():
                try:
                    self.page.close()
                except Exception:
                    pass
        except Exception:
            pass

        try:
            if self.context:
                self.context.close()
        except Exception as e:
            logger.debug(f"Error during context close: {e}")
        finally:
            self.context = None
            self.page = None

        try:
            if self.playwright:
                self.playwright.stop()
        except Exception as e:
            logger.debug(f"Error during playwright stop: {e}")
        finally:
            self.playwright = None
            self.log("Browser closed.")

    def navigate_to_login_or_dashboard(self) -> str:
        """Navigate to website home/login and return current URL."""
        p = self.get_active_page()
        if not p or p.is_closed():
            p = self.start_browser()
        p.goto(self.base_url, wait_until="domcontentloaded")
        self._sleep(1)
        return p.url

    def is_logged_in(self) -> bool:
        """Check if currently logged into the system across any active browser tab."""
        # If any open tab is on a section page, the operator is definitively logged in
        if self.is_on_section_page():
            return True

        p = self.get_active_page()
        if not p or p.is_closed():
            return False

        pages_to_check = [p]
        if self.context:
            for other_p in self.context.pages:
                if other_p not in pages_to_check and not other_p.is_closed():
                    pages_to_check.append(other_p)

        for page in pages_to_check:
            try:
                url = self._live_url(page).lower()
                if not url or url in ("about:blank", "chrome://newtab/") or url.startswith("chrome://"):
                    continue
                if self._is_login_url(url):
                    continue
                # A visible password box means a login form is still on screen
                try:
                    if page.locator("input[type='password']:visible").count() > 0:
                        continue
                except Exception:
                    pass
                # If on salesperson, section, or dashboard
                if "/salesperson" in url or "/section" in url or "/dashboard" in url:
                    self.page = page
                    return True
                # Check for logged-in UI elements
                has_elements = page.locator("a:has-text('My Sections'), a:has-text('Dashboard'), a:has-text('Logout'), a:has-text('Sign Out')").count() > 0
                if has_elements:
                    self.page = page
                    return True
            except Exception:
                continue

        return False

    def is_on_section_page(self) -> bool:
        """Check if currently on a section page containing shops across any active browser tab."""
        p = self.get_active_page()
        if not p or p.is_closed():
            return False

        pages_to_check = [p]
        if self.context:
            for other_p in self.context.pages:
                if other_p not in pages_to_check and not other_p.is_closed():
                    pages_to_check.append(other_p)

        for page in pages_to_check:
            try:
                url = self._live_url(page).lower()
                if "/payments" in url or self._is_login_url(url) or "about:blank" in url:
                    continue
                if "/salesperson/sections/" in url or "/section/" in url or "/sections/" in url:
                    self.page = page
                    return True
                has_search = page.locator("input[placeholder*='Search shops' i], input#searchShops, input[type='search']").count() > 0
                has_payments = page.locator("a:has-text('Make Payment'), button:has-text('Make Payment')").count() > 0
                if has_search or has_payments:
                    self.page = page
                    return True
            except Exception:
                continue

        return False

    def get_page_status(self) -> Dict[str, Any]:
        """Return diagnostic status of active browser page."""
        p = self.get_active_page()
        if not p or p.is_closed():
            return {
                "is_open": False,
                "url": "",
                "is_logged_in": False,
                "is_section_page": False,
                "section_title": ""
            }
        try:
            curr_url = p.url
            logged_in = self.is_logged_in()
            on_section = self.is_on_section_page()
            title = ""
            if on_section and self.page and not self.page.is_closed():
                try:
                    title_el = self.page.locator("h1, h2, .section-title, .page-title").first
                    if title_el.is_visible():
                        title = title_el.inner_text().strip()
                except Exception:
                    pass
            return {
                "is_open": True,
                "url": curr_url,
                "is_logged_in": logged_in,
                "is_section_page": on_section,
                "section_title": title
            }
        except Exception:
            return {
                "is_open": False,
                "url": "",
                "is_logged_in": False,
                "is_section_page": False,
                "section_title": ""
            }

    def auto_login(self, email: str, password: str) -> bool:
        """Perform automatic login if credentials provided."""
        if not self.page:
            self.start_browser()
            
        if self.is_logged_in():
            self.log("Already logged in.")
            return True
            
        login_url = f"{self.base_url}/login"
        self.log(f"Navigating to login page: {login_url}")
        self.page.goto(login_url, wait_until="domcontentloaded")
        
        try:
            self.page.wait_for_selector("input[name='email'], input[type='email']", timeout=5000)
            self.page.locator("input[name='email'], input[type='email']").fill(email)
            self.page.locator("input[name='password'], input[type='password']").fill(password)
            
            # Click submit
            submit_btn = self.page.locator("button[type='submit'], input[type='submit']").first
            submit_btn.click()
            
            # Wait for redirect
            self.page.wait_for_url(lambda u: "login" not in u.lower(), timeout=10000)
            self.log("Login successful!")
            return True
        except Exception as e:
            self.log(f"Auto-login failed: {e}", "warning")
            return False

    def wait_for_user_login(self, timeout_sec: int = 180) -> bool:
        """Wait until user completes login manually in the browser window."""
        if not self.page:
            self.start_browser()
            
        if self.is_logged_in():
            self.log("Already logged in.")
            return True
            
        self.log("Waiting for user to log in via browser window...")
        start_time = time.time()
        while time.time() - start_time < timeout_sec:
            if self.is_stopped:
                return False
            if self.is_logged_in():
                self.log("User login detected!")
                return True
            self._sleep(1)
            
        self.log("Login wait timed out.", "error")
        return False

    def set_current_section(self, section_url_or_id: Optional[str] = None) -> bool:
        """
        Set or navigate to the active section.
        If section_url_or_id is None, detects currently open section page.
        """
        if not self.page:
            self.start_browser()
            
        current_url = self.page.url
        if section_url_or_id:
            if section_url_or_id.startswith("http"):
                target_url = section_url_or_id
            elif section_url_or_id.isdigit():
                target_url = f"{self.base_url}/salesperson/sections/{section_url_or_id}"
            else:
                target_url = f"{self.base_url}/salesperson/sections/{section_url_or_id}"
                
            self.log(f"Navigating to section: {target_url}")
            self.page.goto(target_url, wait_until="domcontentloaded")
            self.current_section_url = self.page.url
            return True
            
        # If currently already on a section page
        if self.is_on_section_page():
            self.current_section_url = current_url
            self.log(f"Active section detected on current page: {self.current_section_url}")
            return True
            
        # Fallback: check if "My Sections" is clickable
        try:
            my_sec = self.page.locator("a:has-text('My Sections')").first
            if my_sec.is_visible():
                my_sec.click()
                self.page.wait_for_timeout(1000)
                # If there's a section listed, click first or default to /salesperson/sections/2
                section_link = self.page.locator("a[href*='/salesperson/sections/']").first
                if section_link.is_visible():
                    section_link.click()
                    self.page.wait_for_timeout(1000)
                    self.current_section_url = self.page.url
                    return True
        except Exception:
            pass
            
        # Default to section 2 (as seen in user's video)
        default_section = f"{self.base_url}/salesperson/sections/2"
        self.log(f"Navigating to default section: {default_section}")
        self.page.goto(default_section, wait_until="domcontentloaded")
        self.current_section_url = self.page.url
        return True

    def human_delay(self, base: Optional[float] = None):
        """Apply randomized Gaussian human delay to mitigate rate limiting."""
        b = base if base is not None else self.step_delay
        jitter = max(0.05, random.gauss(b, min(0.1, b * 0.2)))
        self._sleep(jitter)

    def check_session_validity(self) -> Dict[str, Any]:
        """Detect if Laravel ERP session expired (redirect to /login or HTTP 419)."""
        if not self.page or self.page.is_closed():
            return {"valid": False, "reason": "BROWSER_CLOSED"}
        try:
            url = self._live_url(self.page).lower()
            if self._is_login_url(url):
                return {"valid": False, "reason": "REDIRECT_TO_LOGIN"}
            body_text = (self.page.evaluate(
                "() => (document.title || '') + ' ' + ((document.querySelector('h1,h2,.error-code,.error-message') || {}).innerText || '')"
            ) or "").lower()
            if "419" in body_text and "page expired" in body_text:
                return {"valid": False, "reason": "LARAVEL_419_CSRF_EXPIRED"}
            return {"valid": True, "reason": "OK"}
        except Exception:
            return {"valid": True, "reason": "OK"}

    def inject_operator_shield(self):
        """Inject non-intrusive HUD warning banner and trap destructive navigation keys."""
        if not self.page or self.page.is_closed():
            return
        try:
            self.page.evaluate("""() => {
                if (document.getElementById('__epr_autopilot_shield__')) return;
                const banner = document.createElement('div');
                banner.id = '__epr_autopilot_shield__';
                banner.style.cssText = `
                    position: fixed;
                    top: 0;
                    left: 0;
                    right: 0;
                    height: 32px;
                    background: #0f172a;
                    color: #f8fafc;
                    border-bottom: 2px solid #e11d48;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    gap: 10px;
                    font-family: system-ui, -apple-system, sans-serif;
                    font-size: 12px;
                    font-weight: 700;
                    letter-spacing: 0.4px;
                    z-index: 2147483647;
                    box-shadow: 0 2px 8px rgba(0,0,0,0.35);
                    user-select: none;
                    pointer-events: none;
                `;
                banner.innerText = 'AUTOPILOT IN PROGRESS - DO NOT CLICK OR TYPE IN THIS BROWSER WINDOW';
                document.body.prepend(banner);

                window.addEventListener('keydown', (e) => {
                    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
                    const isInput = tag === 'INPUT' || tag === 'TEXTAREA' || (e.target && e.target.isContentEditable);
                    if (e.key === 'Backspace' && !isInput) {
                        e.preventDefault();
                        e.stopPropagation();
                    }
                    if (e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
                        e.preventDefault();
                        e.stopPropagation();
                    }
                    if (e.key === 'F5' || (e.ctrlKey && e.key.toLowerCase() === 'r')) {
                        e.preventDefault();
                        e.stopPropagation();
                    }
                }, true);
            }""")
        except Exception:
            pass

    def remove_operator_shield(self):
        """Remove the HUD warning banner once automation pauses or completes."""
        if not self.page or self.page.is_closed():
            return
        try:
            self.page.evaluate("""() => {
                const el = document.getElementById('__epr_autopilot_shield__');
                if (el) el.remove();
            }""")
        except Exception:
            pass

    def safe_scroll_and_click(self, locator, timeout_ms: int = 5000):
        """Center element in viewport with navbar offset compensation and safe click."""
        locator.wait_for(state="attached", timeout=timeout_ms)
        try:
            locator.evaluate("""el => {
                el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
                const rect = el.getBoundingClientRect();
                if (rect.top < 80) {
                    window.scrollBy(0, rect.top - 90);
                }
            }""")
        except Exception:
            try:
                locator.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass
        self._sleep(0.15)
        try:
            locator.click(timeout=timeout_ms)
        except Exception as click_err:
            if "intercepts pointer events" in str(click_err).lower():
                locator.evaluate("el => el.click()")
            else:
                raise click_err

    def expand_datatable_pagination(self):
        """Expand Metronic DataTables pagination length to All/-1 if dropdown is present."""
        if not self.page or self.page.is_closed():
            return
        try:
            cur = self.page.url.split("?")[0]
            if self._pagination_done_url == cur:
                return
            self._pagination_done_url = cur
            length_sel = self.page.locator("select[name*='_length'], .dataTables_length select").first
            if length_sel.count() > 0 and length_sel.is_visible():
                for opt in [{"value": "-1"}, {"label": "All"}, {"value": "100"}, {"value": "500"}]:
                    try:
                        length_sel.select_option(**opt, timeout=800)
                        self._sleep(0.15)
                        break
                    except Exception:
                        continue
        except Exception:
            pass

    def _extract_balance_from_text(self, text: str) -> Optional[Decimal]:
        """Extract numeric PKR balance from row or card text, supporting Previous Balance labels."""
        if not text:
            return None
        # 1. Check for 'Previous Balance' or 'Balance' followed by numbers (matches ERP right-hand card)
        m_prev = re.findall(r"(?:previous\s*balance|balance)\s*[:\n\r]*\s*([\d,]+(?:\.\d+)?)", text, re.IGNORECASE)
        if m_prev:
            dec, _ = FinancialSanitizer.parse_amount(m_prev[-1])
            if dec is not None:
                return dec
        # 2. Check for explicit currency markers (Rs. 15,000 or PKR 15,000)
        matches = re.findall(r"(?:rs\.?|pkr)\s*([\d,]+(?:\.\d+)?)", text, re.IGNORECASE)
        if matches:
            dec, _ = FinancialSanitizer.parse_amount(matches[-1])
            if dec is not None:
                return dec
        return None

    def _find_make_payment_button(self, row):
        """Return the row's 'Make Payment' link, or None. Never returns 'Create Order'.

        Each shop row has both '+ Create Order' and 'Make Payment'. The old selector also
        matched any icon (ki-filled), and because Playwright's .first picks the first match
        in DOM order, 'Create Order' (which comes first) got clicked. Now candidates are
        tried strictest-first and anything that looks like an order action is rejected.
        """
        strategies = [
            "a[href*='payments/create']",
            "a[href*='/payments/create' i], a[href*='payment' i]:not([href*='order' i])",
            "a:has-text('Make Payment'), button:has-text('Make Payment')",
            "a:has-text('Payment'):not(:has-text('Order')), button:has-text('Payment'):not(:has-text('Order'))",
            "a:has(.ki-dollar), button:has(.ki-dollar)",
        ]
        for sel in strategies:
            try:
                loc = row.locator(sel)
                n = loc.count()
            except Exception:
                continue
            for i in range(n):
                cand = loc.nth(i)
                try:
                    text = (cand.inner_text() or "").strip().lower()
                    href = (cand.get_attribute("href") or "").lower()
                except Exception:
                    continue
                if "order" in text or "order" in href:
                    continue
                return cand
        return None

    def find_and_click_shop_payment(self, shop_name: str) -> Dict[str, Any]:
        """
        Search for a shop in the section table and click 'Make Payment'.
        Uses Urdu Unicode normalization, strict DOM verification via BilingualShopMatcher,
        and protects against unfiltered/debounced table false-positive misbilling.
        """
        if not self.page or self.page.is_closed():
            return {"success": False, "status": "NO_PAGE", "message": "Browser page not initialized or closed"}

        # 0. Session validity check
        sess = self.check_session_validity()
        if not sess["valid"]:
            return {"success": False, "status": "SESSION_EXPIRED", "message": f"Session invalid: {sess['reason']}"}

        # Ensure we are on the section page (recovers from error/504/payment pages)
        if not self.is_on_section_page():
            if self.current_section_url:
                self.log(f"Recovering section page: {self.current_section_url}", "warning")
                try:
                    self.page.goto(self.current_section_url, wait_until="domcontentloaded", timeout=20000)
                    self._sleep(0.8)
                except Exception as nav_err:
                    return {"success": False, "status": "NETWORK_ERROR", "message": f"Failed to recover section page: {nav_err}"}
                # Re-check session after reload
                sess = self.check_session_validity()
                if not sess["valid"]:
                    return {"success": False, "status": "SESSION_EXPIRED", "message": f"Session invalid after reload: {sess['reason']}"}

        self.expand_datatable_pagination()
        self.inject_operator_shield()

        # 1. Locate search box
        search_input = self.page.locator("input[placeholder*='Search shops' i], input#searchShops, input[type='search']").first
        if not search_input.is_visible():
            search_input = self.page.locator("input[type='text']").first

        if not search_input.is_visible():
            return {"success": False, "status": "SEARCH_NOT_FOUND", "message": "Shop search input not found on page"}

        # 2. Build normalized search candidates (English, stripped suffixes, Urdu normalized)
        candidates = []
        raw_name = UrduNormalizer.normalize_unicode(shop_name.strip())

        if " - " in raw_name:
            parts = raw_name.split(" - ")
            eng_part = parts[0].strip()
            urdu_part = parts[1].strip() if len(parts) > 1 else ""

            candidates.append(eng_part)
            cleaned_eng = re.sub(r"(?i)\b(ks|store|mart|gs|general|traders|d-mart)\b", "", eng_part).strip()
            if cleaned_eng and cleaned_eng != eng_part:
                candidates.append(cleaned_eng)
            words = eng_part.split()
            if len(words) > 2:
                candidates.append(" ".join(words[:2]))
            if urdu_part:
                candidates.append(urdu_part)
        else:
            candidates.append(raw_name)
            cleaned = re.sub(r"(?i)\b(ks|store|mart|gs|general|traders|d-mart)\b", "", raw_name).strip()
            if cleaned and cleaned != raw_name:
                candidates.append(cleaned)
            words = raw_name.split()
            if len(words) > 1:
                candidates.append(" ".join(words[:2]))

        search_candidates = []
        for c in candidates:
            c = UrduNormalizer.normalize_unicode(c).strip()
            if c and c not in search_candidates:
                search_candidates.append(c)

        # 3. Search and STRICTLY VERIFY visible rows (never blindly pick Row 1!)
        matched_target_row = None
        matched_shop_text = ""
        matched_row_balance = None
        last_reason = "NO_MATCHES"

        for term in search_candidates:
            self.log(f"Searching for: '{term}' (target: '{raw_name}')...")
            search_input.click()
            search_input.fill("")
            search_input.fill(term)
            try:
                # Dispatch both input and keyup to trigger Metronic KTDataTable 300ms debounced search
                search_input.dispatch_event("input")
                search_input.dispatch_event("keyup")
            except Exception:
                pass
            self._sleep(0.35)

            vis_rows = self.page.locator("table tbody tr:visible:not(#noResultsRow)")
            count = vis_rows.count()
            if count == 0:
                continue

            # Inspect visible rows up to 25 and score with BilingualShopMatcher
            scan_limit = min(count, 25)
            row_candidates = []
            for i in range(scan_limit):
                r_loc = vis_rows.nth(i)
                try:
                    r_full_text = r_loc.inner_text().strip()
                    r_name_text = r_loc.locator("td").first.inner_text().strip().split("\n")[0]
                    if r_name_text:
                        row_candidates.append({
                            "index": i,
                            "name": r_name_text,
                            "full_text": r_full_text,
                            "row_loc": r_loc
                        })
                except Exception:
                    continue

            if not row_candidates:
                continue

            best_cand, score, reason = BilingualShopMatcher.resolve_best_shop(
                target_name=raw_name,
                candidates=row_candidates,
                confidence_threshold=0.58,
                margin_threshold=0.08
            )
            last_reason = reason

            if best_cand is not None:
                matched_target_row = best_cand["row_loc"]
                matched_shop_text = best_cand["name"]
                matched_row_balance = self._extract_balance_from_text(best_cand.get("full_text", ""))
                self.log(f"Verified match: '{matched_shop_text}' (Score: {score:.2f})")
                break
            else:
                self.log(f"Search '{term}' returned {count} row(s) but failed strict verification ({reason}).", "warning")

        if matched_target_row is None:
            return {
                "success": False,
                "status": "NOT_FOUND",
                "message": f"Shop '{shop_name}' not confidently matched ({last_reason})"
            }

        # 5. Click 'Make Payment' (NEVER 'Create Order') in that verified row
        payment_btn = self._find_make_payment_button(matched_target_row)
        if payment_btn is None:
            return {
                "success": False,
                "status": "BUTTON_NOT_FOUND",
                "message": f"Make Payment button missing for '{matched_shop_text}'"
            }

        try:
            self.safe_scroll_and_click(payment_btn, timeout_ms=5000)
        except Exception as click_err:
            return {
                "success": False,
                "status": "BUTTON_CLICK_ERROR",
                "message": f"Failed to click Make Payment for '{matched_shop_text}': {click_err}"
            }

        return {
            "success": True,
            "matched_name": matched_shop_text,
            "row_balance": matched_row_balance
        }

    def _click_record_payment(self, amount_input):
        """Click the form's 'Record Payment' button; fall back to submitting the form directly."""
        pg = self.page
        form = amount_input.locator("xpath=ancestor::form[1]")
        scopes = []
        try:
            if form.count() > 0:
                scopes.append(form.first)
        except Exception:
            pass
        scopes.append(pg.locator("body"))

        selectors = [
            "button:has-text('Record Payment')",
            "input[type='submit'][value*='Record' i]",
            "a:has-text('Record Payment'), [role='button']:has-text('Record Payment')",
            "button[type='submit']:not(:has-text('Cancel'))",
            "input[type='submit']",
        ]
        last_err = None
        for scope in scopes:
            for sel in selectors:
                try:
                    loc = scope.locator(sel)
                    n = loc.count()
                except Exception:
                    continue
                for i in range(n):
                    cand = loc.nth(i)
                    try:
                        if "cancel" in (cand.inner_text() or "").lower():
                            continue
                        if not cand.is_visible():
                            continue
                        self.safe_scroll_and_click(cand, timeout_ms=4000)
                        return
                    except Exception as e:
                        last_err = e
                        continue

        # Last resort: submit the form itself (works even if the button is covered or custom)
        try:
            ok = amount_input.evaluate(
                "el => { const f = el.closest('form'); if (!f) return false;"
                " if (f.requestSubmit) f.requestSubmit(); else f.submit(); return true; }"
            )
            if ok:
                return
        except Exception as e:
            last_err = e
        raise RuntimeError(f"Record Payment button not found/clickable ({last_err})")

    def record_single_payment(
        self,
        shop_name: str,
        amount: float,
        payment_method: str = "Cash",
        notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Complete payment entry workflow for a single shop:
        Search -> Click Make Payment -> Enter Amount -> Select Method -> Record Payment -> Wait redirect.
        """
        start_t = time.time()
        
        # Step 1: Search and click Make Payment
        search_res = self.find_and_click_shop_payment(shop_name)
        if not search_res.get("success"):
            return {
                "shop_name": shop_name,
                "matched_name": "-",
                "amount": amount,
                "status": search_res.get("status", "FAILED"),
                "message": search_res.get("message", "Search failed"),
                "duration": round(time.time() - start_t, 2)
            }
            
        matched_name = search_res.get("matched_name", shop_name)
        
        # Step 2: Wait for Record Payment page
        try:
            self.page.wait_for_url("**/payments/create*", timeout=10000, wait_until="domcontentloaded")
            self.page.wait_for_selector("input[name='amount'], input#amount, input[placeholder*='0.00'], label:has-text('Amount')", timeout=8000)
        except Exception as e:
            # Wrong page opened (or slow load): go back to the section list so the next shop starts clean
            try:
                if self.current_section_url:
                    self.page.goto(self.current_section_url, wait_until="domcontentloaded", timeout=20000)
            except Exception:
                pass
            return {
                "shop_name": shop_name,
                "matched_name": matched_name,
                "amount": amount,
                "status": "TIMEOUT_PAYMENT_PAGE",
                "message": f"Record Payment page did not load: {e}",
                "duration": round(time.time() - start_t, 2)
            }
            
        # Step 3: Enter Sanitized Amount & Balance Pre-Flight Check
        parsed_dec, parse_status = FinancialSanitizer.parse_amount(amount)
        if parsed_dec is None or parsed_dec <= Decimal("0.00"):
            return {
                "shop_name": shop_name,
                "matched_name": matched_name,
                "amount": amount,
                "status": "INVALID_AMOUNT",
                "message": f"Invalid payment amount ({parse_status}): {amount}",
                "duration": round(time.time() - start_t, 2)
            }

        # Inspect pre-flight balance from page or search result
        initial_balance = search_res.get("row_balance")
        if initial_balance is None:
            try:
                # Look specifically for Previous Balance card text from Metronic layout
                bal_el = self.page.locator("div:has-text('Previous Balance') + div, div:has-text('Previous Balance') ~ div").first
                if bal_el.count() > 0 and bal_el.is_visible():
                    initial_balance, _ = FinancialSanitizer.parse_amount(bal_el.inner_text().strip())
                if initial_balance is None:
                    page_text = self.page.locator(".card, form, .badge").all_inner_texts()
                    initial_balance = self._extract_balance_from_text(" ".join(page_text))
            except Exception:
                pass

        advance_note = None
        if initial_balance is not None:
            is_valid, bal_status, adv_note = FinancialSanitizer.validate_payment_against_balance(
                parsed_dec, initial_balance, allow_advance=True
            )
            if adv_note:
                advance_note = adv_note
                self.log(f"Financial Notice: {adv_note}", "warning")

        amt_str = FinancialSanitizer.format_for_input(parsed_dec)

        try:
            amount_input = self.page.locator("input[name='amount'], input#amount, input[placeholder*='0.00']").first
            if not amount_input.is_visible():
                # Fallback: find input near Amount label
                amount_input = self.page.locator("label:has-text('Amount')").locator("..").locator("input").first

            amount_input.click()
            amount_input.fill("")
            amount_input.fill(amt_str)
            self.log(f"Entered Amount: {amt_str} for '{matched_name}'")
        except Exception as e:
            return {
                "shop_name": shop_name,
                "matched_name": matched_name,
                "amount": float(parsed_dec),
                "status": "AMOUNT_INPUT_ERROR",
                "message": f"Failed to enter amount: {e}",
                "duration": round(time.time() - start_t, 2)
            }
            
        # Step 4: Verify / Select Payment Method as Cash
        method_selected = False
        try:
            # 0. Fast path: a native <select> that already shows the wanted method needs no work
            cur_txt = self.page.evaluate(
                "() => { const s = document.querySelector(\"select[name*='method' i], select[id*='method' i], form select\");"
                " return s && s.selectedIndex >= 0 ? s.options[s.selectedIndex].text : ''; }"
            ) or ""
            if cur_txt.strip().lower() == str(payment_method).strip().lower():
                method_selected = True
        except Exception:
            pass

        try:
            if method_selected:
                raise StopIteration  # already correct, skip the dropdown handling below
            # 1. Native Select Element candidates
            select_candidates = [
                self.page.locator("label:has-text('Payment Method') ~ select"),
                self.page.locator("label:has-text('Payment Method') ~ div select"),
                self.page.locator("select[name*='payment_method'], select#payment_method, select[name*='method'], select[id*='method']"),
                self.page.locator("form select")
            ]

            for sel in select_candidates:
                if sel.count() > 0:
                    target_sel = sel.first
                    for opt_args in [
                        {"label": payment_method},
                        {"label": "Cash"},
                        {"value": payment_method},
                        {"value": "Cash"},
                        {"value": "cash"},
                        {"value": "1"}
                    ]:
                        try:
                            target_sel.select_option(**opt_args, timeout=1200)
                            method_selected = True
                            break
                        except Exception:
                            continue
                    if method_selected:
                        break

            # 2. Custom Dropdowns (Select2 / Metronic UI / Bootstrap dropdowns)
            if not method_selected:
                custom_triggers = [
                    self.page.locator("label:has-text('Payment Method') ~ .select2-container"),
                    self.page.locator("label:has-text('Payment Method') ~ div [role='combobox']"),
                    self.page.locator(".select2-selection:near(label:has-text('Payment Method'))"),
                    self.page.locator(".select2-container, div[data-control='select2']")
                ]
                for trigger in custom_triggers:
                    if trigger.count() > 0 and trigger.first.is_visible():
                        curr_txt = trigger.first.inner_text().strip()
                        if "cash" in curr_txt.lower():
                            method_selected = True
                            break
                        trigger.first.click()
                        self._sleep(0.25)
                        cash_opt = self.page.locator(".select2-results__option:has-text('Cash'), li[role='option']:has-text('Cash'), div:has-text('Cash')").first
                        if cash_opt.is_visible():
                            cash_opt.click()
                            method_selected = True
                            break

            if method_selected:
                self.log(f"Payment Method verified as '{payment_method}'.", "info")
            else:
                self.log("Payment Method already defaults to Cash or no dropdown found.", "info")

        except StopIteration:
            self.log(f"Payment Method already '{payment_method}'.", "info")
        except Exception as e:
            self.log(f"Notice on Payment Method selection: {e}", "warning")
            
        # Step 5: Notes with Idempotency Nonce and Advance Note
        final_notes_list = []
        if notes:
            final_notes_list.append(str(notes))
        if advance_note:
            final_notes_list.append(advance_note)
        idempotency_nonce = f"REF-{datetime.now().strftime('%m%d%H%M')}-{int(parsed_dec)}"
        final_notes_list.append(idempotency_nonce)
        combined_notes = " | ".join(final_notes_list)

        try:
            notes_box = self.page.locator("textarea[name='notes'], textarea").first
            if notes_box.is_visible():
                notes_box.fill(combined_notes)
        except Exception:
            pass

        self._sleep(0.1)

        # Step 6: Click 'Record Payment' (scoped to the payment form, never Cancel / header buttons)
        try:
            self._click_record_payment(amount_input)
            self.log("Clicked 'Record Payment' button, waiting for redirect...")
        except Exception as e:
            return {
                "shop_name": shop_name,
                "matched_name": matched_name,
                "amount": float(parsed_dec),
                "status": "SUBMIT_CLICK_ERROR",
                "message": f"Failed to click Record Payment button: {e}",
                "duration": round(time.time() - start_t, 2)
            }

        # Step 7: Wait for redirection back to Section details page
        try:
            self.page.wait_for_url(
                lambda u: "payments/create" not in u.lower(),
                timeout=12000,
                wait_until="domcontentloaded"
            )
            # Landed somewhere other than the section list (payments list, dashboard...) -> go back to the list
            if self.current_section_url and not any(k in self.page.url.lower() for k in ("/sections/", "/section/")):
                self.page.goto(self.current_section_url, wait_until="domcontentloaded", timeout=20000)

            self.log(f"Payment of Rs. {parsed_dec} successfully recorded for '{matched_name}'.")
            return {
                "shop_name": shop_name,
                "matched_name": matched_name,
                "amount": float(parsed_dec),
                "status": "SUCCESS",
                "message": "Payment recorded successfully",
                "duration": round(time.time() - start_t, 2)
            }
        except Exception as e:
            # Check if Laravel session expired mid-batch
            sess = self.check_session_validity()
            if not sess["valid"]:
                return {
                    "shop_name": shop_name,
                    "matched_name": matched_name,
                    "amount": float(parsed_dec),
                    "status": "SESSION_EXPIRED",
                    "message": f"Session expired during submission ({sess['reason']})",
                    "duration": round(time.time() - start_t, 2)
                }

            # Post-Timeout Idempotency Balance Recovery Check (Prevents Double-Charge!)
            if initial_balance is not None and self.current_section_url:
                try:
                    self.log("Timeout on redirect; executing post-flight balance check to verify idempotency...", "warning")
                    self.page.goto(self.current_section_url, wait_until="domcontentloaded", timeout=15000)
                    self._sleep(0.5)
                    search_box = self.page.locator("input[placeholder*='Search shops' i], input#searchShops, input[type='search']").first
                    if search_box.is_visible():
                        search_box.fill(matched_name)
                        search_box.dispatch_event("input")
                        self._sleep(0.5)
                        row = self.page.locator("table tbody tr:visible:not(#noResultsRow)").first
                        if row.is_visible():
                            new_bal = self._extract_balance_from_text(row.inner_text())
                            if new_bal is not None and new_bal == (initial_balance - parsed_dec):
                                self.log(f"Idempotency verified: balance successfully reduced from {initial_balance} to {new_bal}!", "success")
                                return {
                                    "shop_name": shop_name,
                                    "matched_name": matched_name,
                                    "amount": float(parsed_dec),
                                    "status": "SUCCESS",
                                    "message": "Payment committed on server (verified via post-timeout balance check)",
                                    "duration": round(time.time() - start_t, 2)
                                }
                except Exception:
                    pass

            # Check if still on the same page with an error alert
            error_box = self.page.locator(".alert-danger, .error-message, div[role='alert']").first
            err_msg = error_box.inner_text().strip() if error_box.is_visible() else str(e)
            return {
                "shop_name": shop_name,
                "matched_name": matched_name,
                "amount": float(parsed_dec),
                "status": "SUBMIT_FAILED",
                "message": f"Submission did not redirect back: {err_msg}",
                "duration": round(time.time() - start_t, 2)
            }

    def process_recovery_list(
        self,
        entries: List[Dict[str, Any]],
        section_url_or_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Process a list of recovery entries in sequence.
        Supports Pause, Stop, and real-time progress callbacks.
        """
        self.is_stopped = False
        self.is_paused = False
        self.results = []
        
        if not entries:
            self.log("No entries provided to process.", "warning")
            return []
            
        self.log(f"Starting batch automation for {len(entries)} recovery entries...")
        
        # 1. Ensure browser is open
        if not self.page or self.page.is_closed():
            self.start_browser()
            
        # 2. Check login
        if not self.is_logged_in():
            self.navigate_to_login_or_dashboard()
            logged_in = self.wait_for_user_login()
            if not logged_in:
                self.log("Cannot proceed without login.", "error")
                return []
                
        # 3. Set section
        self.set_current_section(section_url_or_id)
        
        # 4. Iterate over entries
        total = len(entries)
        for idx, entry in enumerate(entries, start=1):
            if self.is_stopped:
                self.log("Automation stopped by user.", "warning")
                break
                
            # Handle pause
            while self.is_paused and not self.is_stopped:
                self.log("Automation paused. Waiting to resume...")
                self._sleep(1)
                
            shop_name = entry.get("shop_name", "")
            amount = entry.get("amount", 0)
            notes = entry.get("notes", "")
            
            self.log(f"[{idx}/{total}] Processing: '{shop_name}' | Amount: Rs. {amount}")
            
            try:
                res = self.record_single_payment(shop_name, amount, notes=notes)
            except Exception as e:
                self.log(f"Unexpected error on '{shop_name}': {e}", "error")
                res = {
                    "shop_name": shop_name,
                    "matched_name": "-",
                    "amount": amount,
                    "status": "UNEXPECTED_ERROR",
                    "message": str(e),
                    "duration": 0
                }
                
            self.results.append(res)
            
            # Detailed console feedback
            status = res.get("status")
            if status == "SUCCESS":
                self.log(f"[{idx}/{total}] SUCCESS: Rs. {amount:,.0f} recorded for '{res.get('matched_name')}'", "success")
            else:
                self.log(f"[{idx}/{total}] SKIPPED: '{shop_name}' -> {res.get('message', status)}", "warning")
            
            if self.on_progress:
                try:
                    self.on_progress(idx, total, entry, res)
                except Exception:
                    pass
                    
            # Brief pause between shops
            self._sleep(self.step_delay)
            
        self.log(f"Batch completed! Processed: {len(self.results)}/{total}")
        return self.results

    def export_report(self, output_dir: str = "reports") -> str:
        """Export automation results to an Excel report."""
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        
        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"recovery_report_{timestamp}.xlsx"
        report_path = os.path.join(output_dir, filename)
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Recovery Report"
        
        headers = ["#", "Input Shop Name", "Matched Shop Name", "Amount (PKR)", "Status", "Message", "Duration (s)", "Timestamp"]
        ws.append(headers)
        
        # Styles
        header_fill = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
        header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        success_fill = PatternFill(start_color="D4EDDA", end_color="D4EDDA", fill_type="solid")
        fail_fill = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid")
        
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_amount_success = 0
        
        for idx, res in enumerate(self.results, start=1):
            status = res.get("status", "")
            amt = res.get("amount", 0)
            if status == "SUCCESS":
                total_amount_success += amt
                
            row_data = [
                idx,
                res.get("shop_name", ""),
                res.get("matched_name", ""),
                amt,
                status,
                res.get("message", ""),
                res.get("duration", 0),
                now_str
            ]
            ws.append(row_data)
            row_num = idx + 1
            
            # Status highlight
            status_cell = ws.cell(row=row_num, column=5)
            if status == "SUCCESS":
                status_cell.fill = success_fill
                status_cell.font = Font(name="Segoe UI", size=10, bold=True, color="155724")
            else:
                status_cell.fill = fail_fill
                status_cell.font = Font(name="Segoe UI", size=10, bold=True, color="721C24")
                
            # Number format for amount
            amt_cell = ws.cell(row=row_num, column=4)
            amt_cell.number_format = "#,##0"
            
        # Summary row
        summary_row = len(self.results) + 3
        ws.cell(row=summary_row, column=3, value="Total Collected:").font = Font(bold=True)
        tot_cell = ws.cell(row=summary_row, column=4, value=total_amount_success)
        tot_cell.font = Font(bold=True)
        tot_cell.number_format = "#,##0"
        
        # Column widths
        widths = [6, 30, 35, 16, 18, 35, 14, 20]
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
            
        wb.save(report_path)
        self.log(f"Audit report saved at: {os.path.abspath(report_path)}")
        return os.path.abspath(report_path)


if __name__ == "__main__":
    print("EPR Bot engine module loaded.")
