"""
=============================================================================
WASEEM TRADERS TANDA - BUSINESS SUITE (SINGLE DESKTOP APPLICATION)
=============================================================================
Integrates:
  1. Manual Biller (Invoicing, Bill History, Products Master, Sales Reports, PDF)
  2. Salesman Recovery Formator (Single, ZIP, Batch, Dynamic Width, Print Opt)
Powered by a native desktop window (pywebview + Edge WebView2).
Zero web browser needed. Runs completely offline in a single desktop window.
=============================================================================
"""

import os
import sys
import datetime
import re
import json
import hmac
import hashlib
import secrets
import time
import base64
import zipfile
import sqlite3
import threading
import subprocess
import csv
from io import BytesIO, StringIO
from pathlib import Path
import urllib.parse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List

# ReportLab components for Invoices
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_RIGHT, TA_CENTER, TA_LEFT
from reportlab.platypus import SimpleDocTemplate, BaseDocTemplate, PageTemplate, Frame, Table, TableStyle, Paragraph, Spacer, KeepTogether, PageBreak
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from xml.sax.saxutils import escape


# Recovery Engine
import recovery_engine as rec

# AutoPilot & Central Paths Integration (v1.3.0)
import paths
import db_merge
import autopilot_service
from autopilot_routes import router as autopilot_router


# Base Directory Setup & PyInstaller Frozen App Support
IS_FROZEN = getattr(sys, 'frozen', False)
if IS_FROZEN:
    BUNDLE_DIR = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
    APP_DIR = os.path.dirname(sys.executable)
else:
    BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = BUNDLE_DIR

BASE = BUNDLE_DIR
SESSION_COOKIE = 'manual_biller_session'
SESSION_SECONDS = 30 * 24 * 60 * 60  # 30 days for local desktop app

def check_dir_writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        testfile = os.path.join(path, '.perm_test')
        with open(testfile, 'w') as f:
            f.write('1')
        os.remove(testfile)
        return True
    except Exception:
        return False

APP_VERSION = "1.3.3"

# Persistent Storage Location Configuration
CONFIG_STORAGE_DIR = os.path.join(os.environ.get('APPDATA', APP_DIR), 'WT_Tools')
os.makedirs(CONFIG_STORAGE_DIR, exist_ok=True)
CONFIG_STORAGE_FILE = os.path.join(CONFIG_STORAGE_DIR, 'storage_location.json')

def get_custom_storage_dir():
    try:
        if os.path.exists(CONFIG_STORAGE_FILE):
            with open(CONFIG_STORAGE_FILE, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
                custom = cfg.get('base_data_dir')
                if custom and os.path.isdir(custom) and check_dir_writable(custom):
                    return custom
    except Exception:
        pass
    return None

custom_root = get_custom_storage_dir()
if custom_root:
    DOCS_DIR = custom_root
else:
    DOCS_DIR = os.path.join(str(rec.get_windows_documents_folder()), 'Waseem_Traders')

INVOICES_DIR = os.path.join(DOCS_DIR, 'Invoices')
RECOVERY_DIR = os.path.join(DOCS_DIR, 'Recovery_Reports')
EXPORTS_DIR = os.path.join(DOCS_DIR, 'Exports')
BACKUPS_DIR = os.path.join(DOCS_DIR, 'Backups')

for _d in (DOCS_DIR, INVOICES_DIR, RECOVERY_DIR, EXPORTS_DIR, BACKUPS_DIR):
    os.makedirs(_d, exist_ok=True)

# Align recovery engine default save directory with unified RECOVERY_DIR
rec.DEFAULT_BASE_DIR = Path(RECOVERY_DIR)

def get_recovery_base_dir() -> str:
    """Single source of truth for the active Salesman Recovery output folder."""
    try:
        cfg = rec.load_config()
        bdir = str(cfg.get('base_save_dir') or '').strip()
        legacy_default = os.path.normcase(str(rec.get_windows_documents_folder() / "Recovery"))
        if bdir and os.path.normcase(bdir) != legacy_default and check_dir_writable(bdir):
            return bdir
    except Exception:
        pass
    os.makedirs(RECOVERY_DIR, exist_ok=True)
    return RECOVERY_DIR

# Determine writable DATA_DIR for database and credentials
if custom_root:
    DATA_DIR = os.path.join(custom_root, 'Data')
else:
    # Keep SQLite off the source/installation directory and OneDrive-synced Documents.
    LOCAL_APP_DATA = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    DATA_DIR = os.path.join(LOCAL_APP_DATA, 'WT_Tools', 'Data')
os.makedirs(DATA_DIR, exist_ok=True)

DB = os.path.join(DATA_DIR, 'manual_biller.db')
AUTH_FILE = os.path.join(DATA_DIR, 'admin_auth.json')

# Auto-seed database and auth file in writable DATA_DIR if missing
if not os.path.exists(DB):
    import shutil
    for seed in [os.path.join(APP_DIR, 'manual_biller.db'), os.path.join(BUNDLE_DIR, 'manual_biller.db')]:
        if os.path.exists(seed):
            try:
                shutil.copy2(seed, DB)
                break
            except Exception:
                pass

if not os.path.exists(AUTH_FILE):
    import shutil
    for seed in [os.path.join(APP_DIR, 'admin_auth.json'), os.path.join(BUNDLE_DIR, 'admin_auth.json')]:
        if os.path.exists(seed):
            try:
                shutil.copy2(seed, AUTH_FILE)
                break
            except Exception:
                pass

app = FastAPI(title='WT Tools', docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/static', StaticFiles(directory=os.path.join(BASE, 'static')), name='static')
app.include_router(autopilot_router)


# ---------------------------------------------------------------- AUTH
def auth_config():
    if not os.path.exists(AUTH_FILE):
        # Auto-create default admin credentials for desktop app if missing
        salt = secrets.token_hex(16)
        cfg = {
            'username': 'Admin',
            'salt': salt,
            'password_hash': password_hash('waseem12345', salt),
            'secret': secrets.token_hex(32)
        }
        with open(AUTH_FILE, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2)
        return cfg
    try:
        with open(AUTH_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None

def password_hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), 310000).hex()

def session_value(cfg):
    expiry = str(int(time.time()) + SESSION_SECONDS)
    nonce = secrets.token_urlsafe(16)
    payload = f'{cfg["username"]}|{expiry}|{nonce}'
    sig = hmac.new(bytes.fromhex(cfg['secret']), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f'{payload}|{sig}'.encode()).decode().rstrip('=')

def valid_session(token, cfg):
    try:
        raw = base64.urlsafe_b64decode(token + '=' * ((4 - len(token) % 4) % 4)).decode()
        username, expiry, nonce, sig = raw.split('|', 3)
        payload = f'{username}|{expiry}|{nonce}'
        expected = hmac.new(bytes.fromhex(cfg['secret']), payload.encode(), hashlib.sha256).hexdigest()
        return username == cfg['username'] and int(expiry) >= int(time.time()) and hmac.compare_digest(sig, expected)
    except Exception:
        return False

@app.middleware('http')
async def require_admin(request: Request, call_next):
    path = request.url.path
    cfg = auth_config()
    
    # In native desktop app, localhost requests to static assets and login pass through
    if path.startswith('/static/') or path in ('/login', '/setup', '/auth/login', '/auth/setup', '/auth/logout'):
        return await call_next(request)
        
    # Auto-authenticate local desktop session if cookie is missing
    token = request.cookies.get(SESSION_COOKIE, '')
    if cfg and not valid_session(token, cfg):
        # Issue valid local desktop session automatically
        response = await call_next(request)
        response.set_cookie(SESSION_COOKIE, session_value(cfg), httponly=True, samesite='lax',
                            secure=False, max_age=SESSION_SECONDS, path='/')
        return response
        
    return await call_next(request)

class LoginIn(BaseModel):
    username: str
    password: str


# ---------------------------------------------------------------- DATABASE
def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init_db():
    c = conn()
    c.executescript('''
    PRAGMA journal_mode=DELETE;
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, brand TEXT NOT NULL, sku TEXT NOT NULL UNIQUE, carton_price REAL DEFAULT 0, unit_price REAL DEFAULT 0, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS brands(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
    CREATE TABLE IF NOT EXISTS bills(id INTEGER PRIMARY KEY, bill_no TEXT UNIQUE NOT NULL, bill_date TEXT NOT NULL, customer TEXT, address TEXT, grand_total REAL NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP, source TEXT DEFAULT 'desktop_app');
    CREATE TABLE IF NOT EXISTS bill_lines(id INTEGER PRIMARY KEY, bill_id INTEGER NOT NULL REFERENCES bills(id) ON DELETE CASCADE, sr_no INTEGER, brand TEXT, sku TEXT, carton_price REAL DEFAULT 0, unit_price REAL DEFAULT 0, ctn_qty REAL DEFAULT 0, unit_qty REAL DEFAULT 0, amount REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS customers(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        address TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        total_bills INTEGER DEFAULT 0,
        total_spent REAL DEFAULT 0.0,
        last_bill_date TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS app_settings(
        key TEXT PRIMARY KEY,
        value TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_bill_date ON bills(bill_date);
    CREATE INDEX IF NOT EXISTS idx_bill_customer ON bills(customer);
    CREATE INDEX IF NOT EXISTS idx_lines_bill ON bill_lines(bill_id);
    CREATE INDEX IF NOT EXISTS idx_customer_name ON customers(name);

    CREATE TABLE IF NOT EXISTS audit_log(
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        action TEXT NOT NULL,
        bill_id INTEGER,
        bill_no TEXT DEFAULT '',
        detail TEXT DEFAULT '',
        user TEXT DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_audit_at ON audit_log(at);
    CREATE INDEX IF NOT EXISTS idx_audit_bill ON audit_log(bill_no);

    CREATE TABLE IF NOT EXISTS sku_packs(
        key TEXT PRIMARY KEY,
        brand TEXT,
        sku TEXT,
        pieces REAL NOT NULL,
        unit_g REAL,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS bookers(
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        code TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS sections(
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL COLLATE NOCASE,
        company TEXT NOT NULL DEFAULT '' COLLATE NOCASE,
        booker_id INTEGER REFERENCES bookers(id) ON DELETE SET NULL,
        UNIQUE(company, name)
    );
    CREATE TABLE IF NOT EXISTS outlets(
        id INTEGER PRIMARY KEY,
        company TEXT DEFAULT '',
        cust_code TEXT DEFAULT '',
        channel TEXT DEFAULT '',
        visit_day TEXT DEFAULT '',
        name TEXT NOT NULL,
        owner TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        address TEXT DEFAULT '',
        section_id INTEGER REFERENCES sections(id) ON DELETE SET NULL,
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_outlet_company ON outlets(company);
    CREATE INDEX IF NOT EXISTS idx_outlet_section ON outlets(section_id);
    CREATE INDEX IF NOT EXISTS idx_outlet_name ON outlets(name);
    ''')

    # Companies master table (principals)
    c.execute('''
        CREATE TABLE IF NOT EXISTS companies(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Ensure bills table has distribution & delivery lifecycle columns
    bill_cols = [r[1] for r in c.execute("PRAGMA table_info(bills)").fetchall()]
    for col in ('company', 'section', 'order_booker', 'cust_code'):
        if col not in bill_cols:
            try:
                c.execute(f'ALTER TABLE bills ADD COLUMN {col} TEXT DEFAULT ""')
            except Exception:
                pass
    if 'status' not in bill_cols:
        try:
            c.execute("ALTER TABLE bills ADD COLUMN status TEXT NOT NULL DEFAULT 'delivered'")
        except Exception:
            pass
    for col in ('delivered_at', 'cancelled_at', 'cancel_reason'):
        if col not in bill_cols:
            try:
                c.execute(f'ALTER TABLE bills ADD COLUMN {col} TEXT DEFAULT ""')
            except Exception:
                pass

    # Safe indexes
    try:
        c.execute('CREATE INDEX IF NOT EXISTS idx_bill_status ON bills(status)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_outlet_code ON outlets(cust_code)')
    except Exception:
        pass

    # Seed companies table from active outlets and sections (only if empty or active references)
    try:
        c.execute('''
            INSERT OR IGNORE INTO companies(name)
            SELECT DISTINCT TRIM(company) FROM outlets WHERE COALESCE(TRIM(company), '') != ''
            UNION
            SELECT DISTINCT TRIM(company) FROM sections WHERE COALESCE(TRIM(company), '') != ''
        ''')
    except Exception:
        pass

    # Auto-migrate distinct customers from bills if customers table is empty
    cust_count = c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    if cust_count == 0:
        c.execute('''
        INSERT OR IGNORE INTO customers (name, address, total_bills, total_spent, last_bill_date)
        SELECT 
            TRIM(customer) AS name,
            MAX(address) AS address,
            COUNT(*) AS total_bills,
            ROUND(SUM(grand_total), 2) AS total_spent,
            MAX(bill_date) AS last_bill_date
        FROM bills
        WHERE customer IS NOT NULL AND TRIM(customer) != '' AND COALESCE(status, 'delivered') <> 'cancelled'
        GROUP BY TRIM(customer);
        ''')

    # Default app settings if missing
    defaults = {
        'business_name': 'Waseem Traders Tanda',
        'business_subtitle': 'Wholesale & Distribution',
        'business_phone': '',
        'business_address': 'Tanda, Gujrat',
        'invoice_footer': 'Thank you for your business!',
        'show_urdu': 'true',
        'invoice_template': 'modern',
        'thermal_roll_width_mm': '80',
        'thermal_top_margin_mm': '0',
        'bill_retention_period': '0',
        'auto_clean_on_startup': 'false',
        'ui_theme': 'light',
        'ui_accent': 'blue',
        'ui_density': 'comfortable',
        'ui_text_size': 'normal',
        'ui_navigation_layout': 'flat',
        'ui_layout_preset': 'standard',
        'section_as_address_fallback': 'true',
        'show_app_header': 'true',

        'show_invoice_header': 'true'
    }
    for k, v in defaults.items():
        c.execute('INSERT OR IGNORE INTO app_settings(key, value) VALUES(?, ?)', (k, v))

    # Make the first release with explicit themes start in Light mode for existing databases too.
    migrated = c.execute("SELECT value FROM app_settings WHERE key='ui_theme_light_default_migration'").fetchone()
    if not migrated:
        c.execute("UPDATE app_settings SET value='light' WHERE key='ui_theme'")
        c.execute("INSERT OR REPLACE INTO app_settings(key, value) VALUES('ui_theme_light_default_migration', '1')")

    c.commit()
    c.close()

def clean(v, n=300):
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()[:n]

def now_text():
    return datetime.datetime.now().isoformat(timespec='seconds')

def ensure_company_record(c, company_name: str):
    nm = clean(company_name, 100)
    if nm:
        c.execute('INSERT OR IGNORE INTO companies(name) VALUES(?)', (nm,))

def recalc_customer_stats(c, customer_name: str, fallback_address: str = ''):
    nm = clean(customer_name, 200)
    if not nm:
        return
    agg = c.execute('''
        SELECT COUNT(*) AS cnt,
               ROUND(COALESCE(SUM(grand_total), 0), 2) AS spent,
               COALESCE(MAX(bill_date), '') AS last_dt,
               COALESCE(MAX(NULLIF(TRIM(address), '')), '') AS addr
        FROM bills
        WHERE LOWER(TRIM(customer)) = LOWER(TRIM(?))
          AND COALESCE(status, 'delivered') <> 'cancelled'
    ''', (nm,)).fetchone()
    existing = c.execute('SELECT id, address FROM customers WHERE name = ? COLLATE NOCASE', (nm,)).fetchone()
    addr_best = clean(fallback_address, 300) or (agg['addr'] if agg else '') or (existing['address'] if existing else '')
    if existing:
        c.execute('''
            UPDATE customers
            SET total_bills = ?,
                total_spent = ?,
                last_bill_date = ?,
                address = ?
            WHERE id = ?
        ''', (agg['cnt'], agg['spent'], agg['last_dt'], addr_best, existing['id']))
    elif agg['cnt'] > 0:
        c.execute('''
            INSERT INTO customers (name, address, total_bills, total_spent, last_bill_date)
            VALUES (?, ?, ?, ?, ?)
        ''', (nm, addr_best, agg['cnt'], agg['spent'], agg['last_dt']))

def resolve_outlet_id(c, b):
    if getattr(b, 'outlet_id', 0):
        return int(b.outlet_id)
    if getattr(b, 'cust_code', ''):
        r = c.execute(
            'SELECT id FROM outlets WHERE LOWER(cust_code)=LOWER(?) AND LOWER(company)=LOWER(?)',
            (clean(b.cust_code, 50), clean(b.company, 100))
        ).fetchone()
        return r['id'] if r else 0
    return 0

def remember_outlet_address(c, outlet_id, address):
    new_addr = clean(address, 300)
    if not outlet_id or not new_addr:
        return
    o = c.execute(
        'SELECT o.address, s.name AS section FROM outlets o LEFT JOIN sections s ON s.id=o.section_id WHERE o.id=?',
        (outlet_id,)
    ).fetchone()
    if o:
        old_addr = o['address'] or ''
        only_section_name = (not old_addr) and new_addr.lower() == (o['section'] or '').lower()
        if new_addr != old_addr and not only_section_name:
            c.execute('UPDATE outlets SET address=? WHERE id=?', (new_addr, outlet_id))

class Line(BaseModel):
    brand: str = ''
    sku: str
    carton_price: float = 0
    unit_price: float = 0
    ctn_qty: float = 0
    unit_qty: float = 0

class BillIn(BaseModel):
    bill_date: str
    customer: str = ''
    address: str = ''
    company: str = ''
    section: str = ''
    order_booker: str = ''
    cust_code: str = ''
    outlet_id: int = 0
    lines: List[Line]
    open_pdf: bool = False

# Initialize database schema immediately on load
init_db()


# ---------------------------------------------------------------- CORE PAGES
def set_session(response, cfg):
    response.set_cookie(SESSION_COOKIE, session_value(cfg), httponly=True, samesite='strict',
                        secure=False, max_age=SESSION_SECONDS, path='/')
    return response

@app.get('/setup', response_class=HTMLResponse)
def setup_page():
    return FileResponse(os.path.join(BASE, 'templates', 'index.html'))

@app.get('/login', response_class=HTMLResponse)
def login_page():
    return FileResponse(os.path.join(BASE, 'templates', 'index.html'))

@app.post('/auth/logout')
def logout():
    response = RedirectResponse('/', status_code=303)
    response.delete_cookie(SESSION_COOKIE, path='/')
    return response

@app.get('/', response_class=HTMLResponse)
def home():
    return FileResponse(os.path.join(BASE, 'templates', 'index.html'))


# ---------------------------------------------------------------- BILLING & PRODUCTS API
def _resolve_pack_meta(brand: str, sku: str, saved_map: dict, by_brand: dict, by_sku: dict) -> dict:
    """Resolve effective carton pieces, unit weight (g/ml), and source for a product SKU."""
    ov = saved_map.get(_pack_key(brand, sku))
    if ov:
        pieces = float(ov[0]) if ov[0] else None
        unit_g = float(ov[1]) if ov[1] else _split_weight(sku)[1]
        ctn_kg = round((pieces * unit_g) / 1000.0, 3) if pieces and unit_g else None
        return {
            'pieces': pieces,
            'unit_g': unit_g,
            'ctn_weight_kg': ctn_kg,
            'pack_source': 'override',
        }
    pk = parse_pack(sku) or _lookup_old(by_brand, by_sku, brand, sku)
    if pk:
        pieces, unit_g = float(pk[0]), float(pk[1])
        return {
            'pieces': pieces,
            'unit_g': unit_g,
            'ctn_weight_kg': round((pieces * unit_g) / 1000.0, 3),
            'pack_source': 'parsed',
        }
    partial_w = _split_weight(sku)[1]
    return {
        'pieces': None,
        'unit_g': float(partial_w) if partial_w else None,
        'ctn_weight_kg': None,
        'pack_source': 'missing',
    }


def _apply_product_pack_payload(c, old_brand: str, old_sku: str, new_brand: str, new_sku: str, payload: dict):
    """Persist, migrate, or clear sku_packs entry when creating or updating a product."""
    old_key = _pack_key(old_brand, old_sku) if old_sku else ''
    new_key = _pack_key(new_brand, new_sku)

    if payload.get('clear_pack_override'):
        keys = [k for k in {old_key, new_key} if k]
        if keys:
            c.execute(f"DELETE FROM sku_packs WHERE key IN ({','.join(['?']*len(keys))})", keys)
        return

    raw_pieces = payload.get('pieces')
    raw_unit_g = payload.get('unit_g')
    if 'pieces' in payload and str(raw_pieces or '').strip() != '':
        try:
            pieces = _pos_num(raw_pieces, 'Pieces per carton', 100000)
            unit_g = _pos_num(raw_unit_g, 'Unit weight (g)', 100000000) if str(raw_unit_g or '').strip() != '' else None
        except ValueError as e:
            raise HTTPException(400, str(e))
        if old_key and old_key != new_key:
            c.execute('DELETE FROM sku_packs WHERE key=?', (old_key,))
        c.execute(
            'INSERT INTO sku_packs(key,brand,sku,pieces,unit_g,updated_at) VALUES(?,?,?,?,?,CURRENT_TIMESTAMP) '
            'ON CONFLICT(key) DO UPDATE SET brand=excluded.brand, sku=excluded.sku, pieces=excluded.pieces, '
            'unit_g=excluded.unit_g, updated_at=CURRENT_TIMESTAMP',
            (new_key, new_brand, new_sku, pieces, unit_g),
        )
    elif old_key and old_key != new_key:
        prev = c.execute('SELECT pieces, unit_g FROM sku_packs WHERE key=?', (old_key,)).fetchone()
        if prev:
            c.execute('DELETE FROM sku_packs WHERE key=?', (old_key,))
            c.execute(
                'INSERT INTO sku_packs(key,brand,sku,pieces,unit_g,updated_at) VALUES(?,?,?,?,?,CURRENT_TIMESTAMP) '
                'ON CONFLICT(key) DO UPDATE SET brand=excluded.brand, sku=excluded.sku, pieces=excluded.pieces, '
                'unit_g=excluded.unit_g, updated_at=CURRENT_TIMESTAMP',
                (new_key, new_brand, new_sku, prev['pieces'], prev['unit_g']),
            )


@app.get('/api/products')
def products(q: str = ''):
    c = conn()
    rows = c.execute("SELECT * FROM products WHERE active=1 AND (sku LIKE ? OR brand LIKE ?) ORDER BY brand,sku",
                     (f'%{q}%', f'%{q}%')).fetchall()
    saved_map = {r['key']: (r['pieces'], r['unit_g']) for r in c.execute('SELECT key, pieces, unit_g FROM sku_packs').fetchall()}
    by_brand, by_sku = _old_name_packs(c)
    c.close()
    out = []
    for x in rows:
        d = dict(x)
        d.update(_resolve_pack_meta(d['brand'], d['sku'], saved_map, by_brand, by_sku))
        out.append(d)
    return out


@app.get('/api/products/{pid}/details')
def product_details(pid: int):
    """Return full linked pricing, pack size / tonnage telemetry, and lifetime sales volume for a product."""
    c = conn()
    row = c.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if not row:
        c.close()
        raise HTTPException(404, 'Product not found')
    d = dict(row)
    saved_map = {r['key']: (r['pieces'], r['unit_g']) for r in c.execute('SELECT key, pieces, unit_g FROM sku_packs').fetchall()}
    by_brand, by_sku = _old_name_packs(c)
    pack_meta = _resolve_pack_meta(d['brand'], d['sku'], saved_map, by_brand, by_sku)
    parsed = parse_pack(d['sku'])
    sales = c.execute(
        "SELECT COUNT(DISTINCT b.id) AS bills_count, COALESCE(SUM(l.ctn_qty),0) AS total_ctn, "
        "COALESCE(SUM(l.unit_qty),0) AS total_units, COALESCE(SUM(l.amount),0) AS total_revenue "
        "FROM bill_lines l JOIN bills b ON b.id=l.bill_id "
        "WHERE b.status<>'cancelled' AND LOWER(TRIM(l.sku))=LOWER(TRIM(?)) "
        "AND (TRIM(l.brand)='' OR LOWER(TRIM(l.brand))=LOWER(TRIM(?)))",
        (d['sku'], d['brand']),
    ).fetchone()
    c.close()

    total_ctn = float(sales['total_ctn'] or 0)
    total_units = float(sales['total_units'] or 0)
    pieces = pack_meta.get('pieces')
    unit_g = pack_meta.get('unit_g')
    total_kg = None
    total_tons = None
    if pieces and unit_g:
        grams = (total_ctn * pieces + total_units) * unit_g
        total_kg = round(grams / 1000.0, 2)
        total_tons = round(grams / 1000000.0, 3)

    d.update(pack_meta)
    d['parsed_pieces'] = float(parsed[0]) if parsed else None
    d['parsed_unit_g'] = float(parsed[1]) if parsed else None
    d['sales'] = {
        'bills_count': int(sales['bills_count'] or 0),
        'total_ctn': round(total_ctn, 2),
        'total_units': round(total_units, 2),
        'total_revenue': round(float(sales['total_revenue'] or 0), 2),
        'total_kg': total_kg,
        'total_tons': total_tons,
    }
    return d

@app.get('/api/brands')
def brands():
    c = conn()
    r = c.execute('SELECT name FROM brands ORDER BY name').fetchall()
    c.close()
    return [x['name'] for x in r]

@app.post('/api/brands')
def add_brand(payload: dict):
    name = str(payload.get('name', '')).strip()
    if not name:
        raise HTTPException(400, 'Brand name is required')
    c = conn()
    try:
        c.execute('INSERT INTO brands(name) VALUES(?)', (name,))
        c.commit()
    except sqlite3.IntegrityError:
        c.close()
        raise HTTPException(409, 'Brand already exists')
    c.close()
    return {'ok': True, 'name': name}

@app.post('/api/products')
def add_product(payload: dict):
    brand = str(payload.get('brand', '')).strip()
    sku = str(payload.get('sku', '')).strip()
    if not brand or not sku:
        raise HTTPException(400, 'Brand and SKU description are required')
    try:
        cp = float(payload.get('carton_price', 0))
        up = float(payload.get('unit_price', 0))
    except Exception:
        raise HTTPException(400, 'Prices must be numeric')
    if cp < 0 or up < 0:
        raise HTTPException(400, 'Prices cannot be negative')
    c = conn()
    try:
        c.execute('INSERT OR IGNORE INTO brands(name) VALUES(?)', (brand,))
        cur = c.execute('INSERT INTO products(brand,sku,carton_price,unit_price,active) VALUES(?,?,?,?,1)',
                        (brand, sku, cp, up))
        pid = cur.lastrowid
        _apply_product_pack_payload(c, '', '', brand, sku, payload)
        c.commit()
    except HTTPException:
        c.rollback()
        c.close()
        raise
    except sqlite3.IntegrityError:
        c.close()
        raise HTTPException(409, 'This SKU already exists. Use a unique SKU description.')
    c.close()
    return {'ok': True, 'id': pid, 'brand': brand, 'sku': sku, 'carton_price': cp, 'unit_price': up}

@app.get('/api/pack-pieces')
def pack_pieces(brand: str = '', sku: str = ''):
    """Carton mein kitne pieces hain (jaise 12X750G = 12). Auto-calculates unit price from carton price."""
    brand, sku = clean(brand, 100), clean(sku, 200)
    if not sku:
        return {'pieces': None}
    c = conn()
    try:
        ov = c.execute('SELECT pieces FROM sku_packs WHERE key=?', (_pack_key(brand, sku),)).fetchone()
        if ov and ov['pieces'] and float(ov['pieces']) > 0:
            return {'pieces': float(ov['pieces'])}
        pk = parse_pack(sku)
        if not pk:
            by_brand, by_sku = _old_name_packs(c)
            pk = _lookup_old(by_brand, by_sku, brand, sku)
    finally:
        c.close()
    return {'pieces': pk[0] if pk and pk[0] > 0 else None}

@app.put('/api/products/{pid}')
def update_product(pid: int, payload: dict):
    """Prices ke sath Brand aur SKU description bhi edit ho sakte hain."""
    c = conn()
    row = c.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if not row:
        c.close()
        raise HTTPException(404, 'Product not found')
    try:
        cp = float(payload.get('carton_price', row['carton_price']))
        up = float(payload.get('unit_price', row['unit_price']))
    except Exception:
        c.close()
        raise HTTPException(400, 'Prices must be numeric')
    brand = clean(payload.get('brand', row['brand']), 100)
    sku = clean(payload.get('sku', row['sku']), 200)
    if not brand or not sku:
        c.close()
        raise HTTPException(400, 'Brand and SKU description are required')
    try:
        c.execute('INSERT OR IGNORE INTO brands(name) VALUES(?)', (brand,))
        c.execute('UPDATE products SET brand=?, sku=?, carton_price=?, unit_price=? WHERE id=?',
                  (brand, sku, cp, up, pid))
        _apply_product_pack_payload(c, row['brand'], row['sku'], brand, sku, payload)
        old_brand = row['brand']
        if old_brand and old_brand.lower() != brand.lower():
            c.execute('DELETE FROM brands WHERE LOWER(name)=LOWER(?) AND NOT EXISTS '
                      '(SELECT 1 FROM products p WHERE LOWER(p.brand)=LOWER(?))', (old_brand, old_brand))
        c.commit()
    except HTTPException:
        c.rollback()
        c.close()
        raise
    except sqlite3.IntegrityError:
        c.rollback()
        c.close()
        raise HTTPException(409, 'Ye SKU pehle se maujood hai. Koi alag SKU description likhein.')
    c.close()
    return {'ok': True, 'brand': brand, 'sku': sku}

@app.delete('/api/products/{pid}')
def delete_product(pid: int):
    """SKU delete karta hai aur orphan brands ko saaf karta hai."""
    c = conn()
    row = c.execute('SELECT brand FROM products WHERE id=?', (pid,)).fetchone()
    if not row:
        c.close()
        raise HTTPException(404, 'Product not found')
    c.execute('DELETE FROM products WHERE id=?', (pid,))
    old_brand = row['brand']
    if old_brand:
        c.execute('DELETE FROM brands WHERE LOWER(name)=LOWER(?) AND NOT EXISTS '
                  '(SELECT 1 FROM products p WHERE LOWER(p.brand)=LOWER(?))', (old_brand, old_brand))
    c.commit()
    c.close()
    return {'ok': True}

@app.delete('/api/brands')
def delete_brand(name: str):
    """Brand aur uske products hata deta hai."""
    name = clean(name, 100)
    if not name:
        raise HTTPException(400, 'Brand name is required')
    c = conn()
    try:
        removed = c.execute('DELETE FROM products WHERE LOWER(brand)=LOWER(?)', (name,)).rowcount
        gone = c.execute('DELETE FROM brands WHERE LOWER(name)=LOWER(?)', (name,)).rowcount
        c.commit()
    finally:
        c.close()
    return {'ok': True, 'deleted_brand': name, 'products_removed': removed}


# ---------------------------------------------------------------- AUDIT LOG HELPERS (v1.3.0)
def audit(c, action, bill_id, bill_no, detail='', user='Admin'):
    try:
        at = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("INSERT INTO audit_log(at, action, bill_id, bill_no, detail, user) VALUES(?, ?, ?, ?, ?, ?)",
                  (at, action, bill_id, bill_no or '', detail or '', user or 'Admin'))
    except Exception as e:
        print("Audit log error:", e)

def _qty_text(v):
    return f'{v:g}'

def bill_change_text(old, old_lines, b, total):
    out = []
    pairs = (('Date', str(old['bill_date'] or '')[:10], b.bill_date), ('Customer', old['customer'], b.customer),
             ('Address', old['address'], b.address), ('Company', old.get('company', '') if hasattr(old, 'get') else (old['company'] if 'company' in old.keys() else ''), b.company),
             ('Section', old.get('section', '') if hasattr(old, 'get') else (old['section'] if 'section' in old.keys() else ''), b.section),
             ('Booker', old.get('order_booker', '') if hasattr(old, 'get') else (old['order_booker'] if 'order_booker' in old.keys() else ''), b.order_booker))
    for label, a, v in pairs:
        if clean(a, 300) != clean(v, 300):
            out.append(f'{label}: {clean(a, 60) or "-"} -> {clean(v, 60) or "-"}')
    def key(brand, sku):
        return f'{clean(brand, 40)} {clean(sku, 60)}'.strip()
    o, n = {}, {}
    for r in old_lines:
        o[key(r['brand'], r['sku'])] = (r['ctn_qty'] or 0, r['unit_qty'] or 0, r['carton_price'] or 0, r['unit_price'] or 0)
    for x in b.lines:
        n[key(x.brand, x.sku)] = (x.ctn_qty, x.unit_qty, x.carton_price, x.unit_price)
    items = []
    for k in n:
        if k not in o:
            items.append(f'+{k} ({_qty_text(n[k][0])} ctn, {_qty_text(n[k][1])} pcs)')
        elif n[k] != o[k]:
            items.append(f'{k}: {_qty_text(o[k][0])}c/{_qty_text(o[k][1])}p -> {_qty_text(n[k][0])}c/{_qty_text(n[k][1])}p'
                         + (' (rate bhi badla)' if o[k][2:] != n[k][2:] else ''))
    for k in o:
        if k not in n:
            items.append(f'-{k}')
    if items:
        out.append('Items: ' + '; '.join(items[:6]) + (f' (+{len(items) - 6} aur)' if len(items) > 6 else ''))
    if round(old['grand_total'] or 0, 2) != round(total, 2):
        out.append(f'Total: {old["grand_total"] or 0:,.0f} -> {total:,.0f}')
    return ' | '.join(out) or 'Koi tabdeeli nahi (dobara save)'

def next_bill_no(c, d):
    prefix = 'INV-' + d.strftime('%d%m%Y') + '-'
    rows = c.execute('SELECT bill_no FROM bills WHERE bill_no LIKE ?', (prefix + '%',)).fetchall()
    nums = []
    for r in rows:
        m = re.search(r'-(\d+)$', r['bill_no'])
        if m:
            nums.append(int(m.group(1)))
    return prefix + f'{max(nums, default=0) + 1:03d}'

@app.get('/api/next-bill')
def next_bill(date: str):
    try:
        d = datetime.date.fromisoformat(date)
    except Exception:
        raise HTTPException(400, 'Invalid date')
    c = conn()
    bill_no = next_bill_no(c, d)
    c.close()
    return {'bill_no': bill_no}

@app.post('/api/bills')
def save_bill(b: BillIn):
    if not b.lines:
        raise HTTPException(400, 'At least one product is required')
    try:
        d = datetime.date.fromisoformat(b.bill_date)
    except Exception:
        raise HTTPException(400, 'Invalid date')
    total = sum((x.carton_price * x.ctn_qty) + (x.unit_price * x.unit_qty) for x in b.lines)
    c = conn()
    is_new_cust = False
    cust_name = (b.customer or '').strip()
    cust_addr = (b.address or '').strip()
    comp_clean = clean(b.company, 100)
    sec_clean = clean(b.section, 100)
    booker_clean = clean(b.order_booker, 100)
    code_clean = clean(b.cust_code, 50)
    try:
        bill_no = next_bill_no(c, d)
        cur = c.cursor()
        cur.execute(
            '''INSERT INTO bills(bill_no,bill_date,customer,address,grand_total,company,section,order_booker,cust_code,status,delivered_at,cancelled_at,cancel_reason)
               VALUES(?,?,?,?,?,?,?,?,?,'pending','','','')''',
            (bill_no, b.bill_date, cust_name, cust_addr, total, comp_clean, sec_clean, booker_clean, code_clean)
        )
        bid = cur.lastrowid

        if comp_clean:
            ensure_company_record(c, comp_clean)

        # Resolve & update outlet address or auto-create outlet if new
        try:
            oid = resolve_outlet_id(c, b)
            if oid:
                remember_outlet_address(c, oid, cust_addr)
            else:
                ex_out = cur.execute('SELECT id FROM outlets WHERE name = ? COLLATE NOCASE', (cust_name,)).fetchone() if cust_name else None
                if ex_out:
                    remember_outlet_address(c, ex_out['id'], cust_addr)
                elif cust_name:
                    sid = None
                    if sec_clean:
                        s_row = cur.execute('SELECT id FROM sections WHERE name = ? COLLATE NOCASE', (sec_clean,)).fetchone()
                        sid = s_row['id'] if s_row else None
                    cur.execute(
                        'INSERT INTO outlets (company, cust_code, name, address, section_id) VALUES (?, ?, ?, ?, ?)',
                        (comp_clean, code_clean, cust_name, cust_addr, sid)
                    )
        except Exception:
            pass

        for i, x in enumerate(b.lines, 1):
            amt = x.carton_price * x.ctn_qty + x.unit_price * x.unit_qty
            cur.execute(
                'INSERT INTO bill_lines(bill_id,sr_no,brand,sku,carton_price,unit_price,ctn_qty,unit_qty,amount) VALUES(?,?,?,?,?,?,?,?,?)',
                (bid, i, x.brand, x.sku, x.carton_price, x.unit_price, x.ctn_qty, x.unit_qty, amt)
            )

        # Customer Auto-Detection & Balance Tracking
        if cust_name:
            existing = c.execute('SELECT id FROM customers WHERE name = ? COLLATE NOCASE', (cust_name,)).fetchone()
            if not existing:
                is_new_cust = True
            recalc_customer_stats(c, cust_name, fallback_address=cust_addr)
        audit(c, 'create', bid, bill_no, f'{cust_name} | Total {total:,.0f}')

        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

    # Generate & persist invoice PDF directly to disk
    pdf_path = ''
    try:
        pdf_path = get_or_generate_bill_pdf(bid)
        if b.open_pdf:
            os.startfile(os.path.normpath(pdf_path))
    except Exception:
        pass

    return {
        'id': bid,
        'bill_no': bill_no,
        'grand_total': round(total, 2),
        'status': 'pending',
        'pdf_url': f'/api/bills/{bid}/pdf',
        'file_path': pdf_path,
        'is_new_customer': is_new_cust,
        'customer_name': cust_name
    }

@app.put('/api/bills/{bid}')
def update_bill(bid: int, b: BillIn):
    """Edit an undelivered (pending) bill. Delivered or Cancelled bills are locked (409)."""
    if not b.lines:
        raise HTTPException(400, 'At least one product is required')
    try:
        datetime.date.fromisoformat(b.bill_date)
    except Exception:
        raise HTTPException(400, 'Invalid date')
    total = sum((x.carton_price * x.ctn_qty) + (x.unit_price * x.unit_qty) for x in b.lines)
    cust_name = (b.customer or '').strip()
    cust_addr = (b.address or '').strip()
    comp_clean = clean(b.company, 100)
    sec_clean = clean(b.section, 100)
    booker_clean = clean(b.order_booker, 100)
    code_clean = clean(b.cust_code, 50)

    c = conn()
    try:
        old_row = c.execute('SELECT bill_no, customer, status FROM bills WHERE id=?', (bid,)).fetchone()
        if not old_row:
            raise HTTPException(404, 'Bill not found')
        if (old_row['status'] or 'delivered') != 'pending':
            raise HTTPException(
                409,
                'This bill is already ' + ('delivered' if old_row['status'] == 'delivered' else 'cancelled') + ' and locked from editing.'
            )
        old_cust = (old_row['customer'] or '').strip()
        bill_no = old_row['bill_no']

        cur = c.execute(
            '''UPDATE bills
               SET bill_date=?, customer=?, address=?, grand_total=?, company=?, section=?, order_booker=?, cust_code=?
               WHERE id=? AND status='pending' ''',
            (b.bill_date, cust_name, cust_addr, total, comp_clean, sec_clean, booker_clean, code_clean, bid)
        )
        if not cur.rowcount:
            raise HTTPException(409, 'Bill is locked and cannot be edited.')

        if comp_clean:
            ensure_company_record(c, comp_clean)

        c.execute('DELETE FROM bill_lines WHERE bill_id=?', (bid,))
        for i, x in enumerate(b.lines, 1):
            amt = x.carton_price * x.ctn_qty + x.unit_price * x.unit_qty
            c.execute(
                'INSERT INTO bill_lines(bill_id,sr_no,brand,sku,carton_price,unit_price,ctn_qty,unit_qty,amount) VALUES(?,?,?,?,?,?,?,?,?)',
                (bid, i, x.brand, x.sku, x.carton_price, x.unit_price, x.ctn_qty, x.unit_qty, amt)
            )

        try:
            oid = resolve_outlet_id(c, b)
            if oid:
                remember_outlet_address(c, oid, cust_addr)
        except Exception:
            pass

        if old_cust and old_cust.lower() != cust_name.lower():
            recalc_customer_stats(c, old_cust)
        if cust_name:
            recalc_customer_stats(c, cust_name, fallback_address=cust_addr)
        audit(c, 'create', bid, bill_no, f'{cust_name} | Total {total:,.0f}')

        c.commit()
    except HTTPException:
        c.rollback()
        raise
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

    pdf_path = ''
    try:
        pdf_path = get_or_generate_bill_pdf(bid)
        if b.open_pdf:
            os.startfile(os.path.normpath(pdf_path))
    except Exception:
        pass

    return {
        'id': bid,
        'bill_no': bill_no,
        'grand_total': round(total, 2),
        'status': 'pending',
        'pdf_url': f'/api/bills/{bid}/pdf',
        'file_path': pdf_path
    }

@app.post('/api/bills/{bid}/deliver')
def deliver_bill(bid: int):
    """Mark a pending bill as delivered (locks editing/cancelling)."""
    c = conn()
    cur = c.execute("UPDATE bills SET status='delivered', delivered_at=? WHERE id=? AND status='pending'", (now_text(), bid))
    c.commit()
    if cur.rowcount:
        c.close()
        return {'ok': True, 'status': 'delivered'}
    row = c.execute('SELECT status FROM bills WHERE id=?', (bid,)).fetchone()
    c.close()
    if not row:
        raise HTTPException(404, 'Bill not found')
    if (row['status'] or 'delivered') == 'delivered':
        return {'ok': True, 'status': 'delivered', 'already': True}
    raise HTTPException(409, 'Cancelled bills cannot be marked as delivered.')

@app.post('/api/bills/{bid}/cancel')
def cancel_bill(bid: int, payload: dict = None):
    """Cancel a pending bill (keeps record, excludes from sales, adds CANCELLED stamp to PDF)."""
    reason = clean((payload or {}).get('reason', ''), 200)
    c = conn()
    cust_name = ''
    try:
        row = c.execute('SELECT status, customer FROM bills WHERE id=?', (bid,)).fetchone()
        if not row:
            raise HTTPException(404, 'Bill not found')
        st = row['status'] or 'delivered'
        if st == 'delivered':
            raise HTTPException(409, 'Delivered bills cannot be cancelled.')
        if st == 'cancelled':
            return {'ok': True, 'status': 'cancelled', 'already': True}
        cust_name = (row['customer'] or '').strip()
        c.execute(
            "UPDATE bills SET status='cancelled', cancelled_at=?, cancel_reason=? WHERE id=? AND status='pending'",
            (now_text(), reason, bid)
        )
        if cust_name:
            recalc_customer_stats(c, cust_name)
        c.commit()
    except HTTPException:
        c.rollback()
        raise
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

    try:
        get_or_generate_bill_pdf(bid)
    except Exception:
        pass
    return {'ok': True, 'status': 'cancelled'}

def bill_filter_sql(company, section, booker):
    where, args = '', []
    for col, val in (('company', company), ('section', section), ('order_booker', booker)):
        if val == '__none__':
            where += f" AND COALESCE({col},'')=''"
        elif val:
            where += f' AND LOWER({col})=LOWER(?)'
            args.append(val)
    return where, args

def bills_where(q='', start='', end='', company='', section='', booker=''):
    where = ' WHERE 1=1'
    args = []
    if q:
        where += ' AND (bill_no LIKE ? OR customer LIKE ? OR address LIKE ? OR company LIKE ? OR section LIKE ? OR order_booker LIKE ?)'
        args += [f'%{q}%'] * 6
    if start:
        where += ' AND substr(bill_date,1,10)>=?'
        args.append(start)
    if end:
        where += ' AND substr(bill_date,1,10)<=?'
        args.append(end)
    fw, fa = bill_filter_sql(company, section, booker)
    return where + fw, args + fa

BILL_DATE_KEY = ("CASE WHEN substr(bill_date,5,1) IN ('-','/','.') THEN substr(bill_date,1,4)||'-'||"
                 "printf('%02d',CAST(substr(bill_date,6,2) AS INT))||'-'||printf('%02d',CAST(substr(bill_date,9,2) AS INT)) "
                 "WHEN substr(bill_date,3,1) IN ('-','/','.') THEN substr(bill_date,7,4)||'-'||"
                 "printf('%02d',CAST(substr(bill_date,4,2) AS INT))||'-'||printf('%02d',CAST(substr(bill_date,1,2) AS INT)) "
                 "ELSE substr(bill_date,1,10) END")

BILL_SORTS = {
    'date_desc': BILL_DATE_KEY + ' DESC, id DESC',
    'newest': 'id DESC',
    'oldest': 'id ASC',
    'date_asc': BILL_DATE_KEY + ' ASC, id ASC',
    'amount_desc': 'grand_total DESC, id DESC',
    'amount_asc': 'grand_total ASC, id ASC',
    'customer_asc': 'customer COLLATE NOCASE ASC, id DESC',
}

@app.get('/api/bill-filters')
def bill_filters():
    c = conn()
    companies = [r[0] for r in c.execute("SELECT DISTINCT company FROM bills WHERE COALESCE(company,'')<>'' ORDER BY company COLLATE NOCASE")]
    bookers_ = [r[0] for r in c.execute("SELECT DISTINCT order_booker FROM bills WHERE COALESCE(order_booker,'')<>'' ORDER BY order_booker COLLATE NOCASE")]
    sections_ = [{'company': r[0] or '', 'name': r[1]} for r in c.execute(
        "SELECT DISTINCT company, section FROM bills WHERE COALESCE(section,'')<>'' ORDER BY section COLLATE NOCASE"
    )]
    c.close()
    return {'companies': companies, 'bookers': bookers_, 'sections': sections_}

@app.get('/api/bills')
def bills(q: str = '', start: str = '', end: str = '', company: str = '', section: str = '', booker: str = '',
          status: str = '', sort: str = 'date_desc', limit: int = 500, offset: int = 0):
    where, args = bills_where(q, start, end, company, section, booker)
    if status in ('pending', 'delivered', 'cancelled'):
        where += " AND COALESCE(status,'delivered')=?"
        args.append(status)
    order_by = ' ORDER BY ' + BILL_SORTS.get(sort, BILL_SORTS['date_desc'])

    limit = max(1, min(limit, 2000))
    offset = max(0, offset)
    c = conn()
    total, amount = c.execute(
        "SELECT COUNT(*), COALESCE(SUM(CASE WHEN COALESCE(status,'delivered')<>'cancelled' THEN grand_total ELSE 0 END), 0) FROM bills" + where,
        args
    ).fetchone()
    pending_count = c.execute("SELECT COUNT(*) FROM bills WHERE COALESCE(status,'delivered')='pending'").fetchone()[0]
    rows = c.execute('SELECT * FROM bills' + where + order_by + ' LIMIT ? OFFSET ?',
                     args + [limit, offset]).fetchall()
    c.close()
    return JSONResponse(
        [dict(x) for x in rows],
        headers={
            'X-Total-Count': str(total),
            'X-Total-Amount': str(round(amount or 0, 2)),
            'X-Pending-Count': str(pending_count)
        }
    )

@app.post('/api/bills/bulk-deliver')
def bulk_deliver(payload: dict):
    ids = payload.get('ids', [])
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, 'Select at least one bill')
    ids = list(dict.fromkeys(int(x) for x in ids if str(x).isdigit()))[:5000]
    if not ids:
        raise HTTPException(400, 'No valid bills selected')
    c = conn()
    counts = {'pending': 0, 'delivered': 0, 'cancelled': 0}
    delivered = 0
    try:
        stamp = now_text()
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            marks = ','.join('?' * len(part))
            for st, n in c.execute(f"SELECT COALESCE(status,'delivered'), COUNT(*) FROM bills WHERE id IN ({marks}) GROUP BY COALESCE(status,'delivered')", part):
                if st in counts:
                    counts[st] += n
            delivered += c.execute(
                f"UPDATE bills SET status='delivered', delivered_at=? WHERE status='pending' AND id IN ({marks})",
                [stamp] + part
            ).rowcount
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True, 'delivered': delivered, 'already_delivered': counts['delivered'], 'cancelled': counts['cancelled']}

@app.post('/api/bills/deliver-all')
def deliver_all(payload: dict):
    payload = payload or {}
    where, args = bills_where(
        str(payload.get('q', '')), str(payload.get('start', '')), str(payload.get('end', '')),
        str(payload.get('company', '')), str(payload.get('section', '')), str(payload.get('booker', ''))
    )
    c = conn()
    try:
        n = c.execute(
            "UPDATE bills SET status='delivered', delivered_at=? WHERE status='pending' AND id IN (SELECT id FROM bills" + where + ')',
            [now_text()] + args
        ).rowcount
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True, 'delivered': n}

def selected_bills(payload):
    ids = payload.get('ids', [])
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, 'Select at least one bill')
    ids = list(dict.fromkeys(int(x) for x in ids if str(x).isdigit()))[:500]
    if not ids:
        raise HTTPException(400, 'No valid bills selected')
    c = conn()
    rows = c.execute('SELECT id,bill_no FROM bills WHERE id IN (' + ','.join('?' for _ in ids) + ') ORDER BY bill_date,id', ids).fetchall()
    c.close()
    if not rows:
        raise HTTPException(404, 'Selected bills not found')
    return rows

@app.post('/api/bills/bulk-pdf')
def bulk_pdf(payload: dict):
    rows = selected_bills(payload)
    tpl = get_saved_invoice_template()
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    zip_path = os.path.join(EXPORTS_DIR, f"Selected_Bills_PDF_{ts}.zip")
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('_ALL_Selected_Bills_Print.pdf',
                   make_pdf([build_bill_story(r['id'], template_override=tpl)[1] for r in rows], 'Selected Bills', template=tpl))
        for row in rows:
            b, story = build_bill_story(row['id'], template_override=tpl)
            z.writestr(row['bill_no'] + '.pdf', make_pdf([story], b['bill_no'], template=tpl))
    try:
        subprocess.Popen(f'explorer /select,"{os.path.normpath(zip_path)}"')
    except Exception:
        pass
    return {'success': True, 'file_path': zip_path, 'count': len(rows)}

@app.post('/api/bills/combined-pdf')
def combined_pdf(payload: dict):
    rows = selected_bills(payload)
    tpl = get_saved_invoice_template()
    pdf = make_pdf([build_bill_story(r['id'], template_override=tpl)[1] for r in rows], 'Selected Bills', template=tpl)
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    pdf_path = os.path.join(EXPORTS_DIR, f"Selected_Bills_Print_{ts}.pdf")
    with open(pdf_path, 'wb') as f:
        f.write(pdf)
    try:
        os.startfile(os.path.normpath(pdf_path))
    except Exception:
        pass
    return {'success': True, 'file_path': pdf_path, 'count': len(rows)}

REPORT_GROUPS = {
    'customer': ("COALESCE(NULLIF(TRIM(customer),''),'(No Name)')", 'Customer Name'),
    'company': ("COALESCE(NULLIF(TRIM(company),''),'(Not recorded)')", 'Company'),
    'booker': ("COALESCE(NULLIF(TRIM(order_booker),''),'(Not recorded)')", 'Order Booker'),
    'section': ("COALESCE(NULLIF(TRIM(section),''),'(Not recorded)')", 'Section / Beat'),
}

@app.get('/api/reports/customer-sales')
def customer_sales(start: str = '', end: str = '', q: str = '', company: str = '', section: str = '',
                   booker: str = '', group: str = 'customer'):
    expr, _ = REPORT_GROUPS.get(group, REPORT_GROUPS['customer'])
    sql = f'''SELECT {expr} AS customer,
                    COUNT(*) AS bills,
                    COUNT(DISTINCT customer) AS customers,
                    COALESCE(SUM(grand_total), 0) AS total_sales,
                    MAX(bill_date) AS last_bill_date
             FROM bills WHERE COALESCE(status,'delivered')<>'cancelled' '''
    args = []
    if start:
        sql += ' AND substr(bill_date,1,10)>=?'
        args.append(start)
    if end:
        sql += ' AND substr(bill_date,1,10)<=?'
        args.append(end)
    if q:
        sql += ' AND customer LIKE ?'
        args.append(f'%{q}%')
    fw, fa = bill_filter_sql(company, section, booker)
    sql += fw
    args += fa
    sql += ' GROUP BY 1 ORDER BY total_sales DESC, customer'
    c = conn()
    rows = [dict(x) for x in c.execute(sql, args).fetchall()]
    c.close()
    grand = sum(r['total_sales'] for r in rows)
    for r in rows:
        r['total_sales'] = round(r['total_sales'], 2)
        r['share_pct'] = round(r['total_sales'] * 100 / grand, 1) if grand else 0
    return {
        'rows': rows,
        'grand_total': round(grand, 2),
        'group': group if group in REPORT_GROUPS else 'customer',
        'customers': len(rows),
        'bills': sum(r['bills'] for r in rows)
    }

@app.post('/api/reports/export-csv')
def export_customer_sales_csv(payload: dict):
    payload = payload or {}
    start = payload.get('start', '')
    end = payload.get('end', '')
    q = payload.get('q', '')
    company = payload.get('company', '')
    section = payload.get('section', '')
    booker = payload.get('booker', '')
    group = payload.get('group', 'customer')
    if group not in REPORT_GROUPS:
        group = 'customer'

    expr, col_label = REPORT_GROUPS[group]
    sql = f'''SELECT {expr} AS customer,
                    COUNT(*) AS bills,
                    COALESCE(SUM(grand_total), 0) AS total_sales,
                    MAX(bill_date) AS last_bill_date
             FROM bills WHERE COALESCE(status,'delivered')<>'cancelled' '''
    args = []
    if start:
        sql += ' AND substr(bill_date,1,10)>=?'
        args.append(start)
    if end:
        sql += ' AND substr(bill_date,1,10)<=?'
        args.append(end)
    if q:
        sql += ' AND customer LIKE ?'
        args.append(f'%{q}%')
    fw, fa = bill_filter_sql(company, section, booker)
    sql += fw
    args += fa
    sql += ' GROUP BY 1 ORDER BY total_sales DESC, customer'
    c = conn()
    rows = [dict(x) for x in c.execute(sql, args).fetchall()]
    c.close()

    total_sales_sum = sum(r['total_sales'] for r in rows) if rows else 0
    total_bills_sum = sum(r['bills'] for r in rows) if rows else 0

    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    prefix = group.title() + '_Wise_Sales'
    csv_path = os.path.join(EXPORTS_DIR, f"{prefix}_{ts}.csv")
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['Rank', col_label, 'Total Invoices', 'Total Sales (PKR)', 'Sales Share %', 'Last Purchase Date'])
        for i, r in enumerate(rows, 1):
            share = round((r['total_sales'] / total_sales_sum * 100), 2) if total_sales_sum > 0 else 0
            writer.writerow([i, r['customer'], r['bills'], f"{r['total_sales']:.2f}", f"{share}%", r['last_bill_date'] or ''])
        writer.writerow(['', 'TOTAL', total_bills_sum, f"{total_sales_sum:.2f}", '100%', ''])

    try:
        os.startfile(os.path.normpath(csv_path))
    except Exception:
        subprocess.Popen(f'explorer /select,"{os.path.normpath(csv_path)}"')
    return {'success': True, 'file_path': csv_path, 'count': len(rows)}

@app.get('/api/bills/{bid}')
def bill_detail(bid: int):
    c = conn()
    h = c.execute('SELECT * FROM bills WHERE id=?', (bid,)).fetchone()
    if not h:
        c.close()
        raise HTTPException(404, 'Bill not found')
    lines = c.execute('SELECT * FROM bill_lines WHERE bill_id=? ORDER BY sr_no', (bid,)).fetchall()
    c.close()
    return {'bill': dict(h), 'lines': [dict(x) for x in lines]}


# ---------------------------------------------------------------- AUDIT LOG API (v1.3.0)
@app.get('/api/audit')
def audit_list(q: str = '', action: str = '', start: str = '', end: str = '', limit: int = 100, offset: int = 0):
    where, args = ' WHERE 1=1', []
    if q.strip():
        where += ' AND (bill_no LIKE ? OR detail LIKE ?)'
        args += [f'%{q.strip()}%'] * 2
    if action in ('create', 'edit', 'deliver', 'cancel'):
        where += ' AND action=?'
        args.append(action)
    if start:
        where += ' AND substr(at,1,10)>=?'
        args.append(start)
    if end:
        where += ' AND substr(at,1,10)<=?'
        args.append(end)
    limit = max(1, min(int(limit), 500))
    c = conn()
    total = c.execute('SELECT COUNT(*) FROM audit_log' + where, args).fetchone()[0]
    rows = [dict(r) for r in c.execute('SELECT id,at,action,bill_id,bill_no,detail,user FROM audit_log' + where
                                       + ' ORDER BY id DESC LIMIT ? OFFSET ?', args + [limit, max(0, int(offset))]).fetchall()]
    c.close()
    return {'rows': rows, 'total': total}


# ---------------------------------------------------------------- TONNAGE & PACK SIZES ENGINE (v1.3.0)
_WT_UNITS = {'g': 1, 'gm': 1, 'gms': 1, 'gr': 1, 'grm': 1, 'gram': 1, 'grams': 1,
             'kg': 1000, 'kgs': 1000, 'kilo': 1000,
             'ml': 1, 'l': 1000, 'lt': 1000, 'ltr': 1000, 'ltrs': 1000, 'liter': 1000, 'litre': 1000,
             'liters': 1000, 'litres': 1000}
_PACK_FWD = re.compile(r'((?:\d+(?:\.\d+)?\s*[x\u00d7*]\s*)+)(\d+(?:\.\d+)?)\s*([a-z]+)', re.I)
_PACK_REV = re.compile(r'(\d+(?:\.\d+)?)\s*([a-z]+)\s*[x\u00d7*]\s*(\d+(?:\.\d+)?)(?![\d.]*\s*[a-z])', re.I)
_DBP = re.compile(r'\bDBP\b\s*[-_]?\s*(\d+(?:\.\d+)?)\s*(?:kgs|kg)?(?![a-z0-9.])', re.I)
_DBPX = re.compile(r'\b(?:DBP|DCO)\b\s*[-_]?\s*(\d+(?:\.\d+)?)\s*[x\u00d7*]\s*(\d+(?:\.\d+)?)(?![a-z0-9.])', re.I)
_DCO5 = re.compile(r'\bDCO\b\s*[-_]?\s*5(?![a-z0-9.x\u00d7*])', re.I)

def _pack_match(sku):
    key = sku or ''
    for m in _PACK_FWD.finditer(key):
        g = _WT_UNITS.get(m.group(3).lower())
        if not g:
            continue
        n = 1.0
        for x in re.findall(r'\d+(?:\.\d+)?', m.group(1)):
            n *= float(x)
        w = float(m.group(2)) * g
        if n > 0 and w > 0:
            return n, w, m.span()
    for m in _PACK_REV.finditer(key):
        g = _WT_UNITS.get(m.group(2).lower())
        n, w = float(m.group(3)), float(m.group(1)) * (g or 0)
        if g and n > 0 and w > 0:
            return n, w, m.span()
    m = _DBPX.search(key)
    if m and float(m.group(1)) > 0 and float(m.group(2)) > 0:
        return float(m.group(2)), float(m.group(1)) * 1000, m.span()
    m = _DCO5.search(key)
    if m:
        return 4.0, 5000.0, m.span()
    m = _DBP.search(key)
    if m and float(m.group(1)) > 0:
        return 1.0, float(m.group(1)) * 1000, m.span()
    return None

def parse_pack(sku):
    r = _pack_match(sku)
    return (r[0], r[1]) if r else None

def _norm_name(t):
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', (t or '').lower()).split())

def _pack_key(brand, sku):
    return _norm_name(brand) + '|' + _norm_name(sku)

_WT_TOKEN = re.compile(r'(\d+(?:\.\d+)?)\s*(kgs|kg|kilo|gms|gm|grams|gram|grm|gr|g|ml|ltrs|ltr|lt|liters|litres|liter|litre|l)(?![a-z])', re.I)

def _split_weight(sku):
    t = sku or ''
    pk = _pack_match(t)
    if pk:
        a, b = pk[2]
        t = t[:a] + ' ' + t[b:]
        w = pk[1]
    else:
        toks = _WT_TOKEN.findall(t)
        w = float(toks[0][0]) * _WT_UNITS[toks[0][1].lower()] if len(toks) == 1 else None
    return _norm_name(_WT_TOKEN.sub(' ', t)), w

def _old_name_packs(c):
    by_brand, by_sku = {}, {}
    for p in c.execute('SELECT brand, sku FROM products').fetchall():
        pk = _pack_match(p['sku'])
        if not pk:
            continue
        base, _ = _split_weight(p['sku'])
        if not base:
            continue
        pack = (pk[0], pk[1])
        for w in (pk[1], None):
            by_brand.setdefault((_norm_name(p['brand']), base, w), set()).add(pack)
            by_sku.setdefault((base, w), set()).add(pack)
    return by_brand, by_sku

def _lookup_old(by_brand, by_sku, brand, sku):
    base, w = _split_weight(sku)
    if not base:
        return None
    for cand in (by_brand.get((_norm_name(brand), base, w)),
                 by_brand.get((_norm_name(brand), base, None)),
                 by_sku.get((base, w)),
                 by_sku.get((base, None))):
        if cand and len(cand) == 1:
            return next(iter(cand))
    return None

TONNAGE_GROUPS = {
    'customer': "COALESCE(NULLIF(TRIM(b.customer), ''), 'Cash Customer')",
    'brand': "COALESCE(NULLIF(TRIM(l.brand), ''), '(No Brand)')",
    'sku': "COALESCE(NULLIF(TRIM(l.sku), ''), '(No SKU)')",
    'section': "COALESCE(NULLIF(TRIM(b.section), ''), '(No Section)')",
    'booker': "COALESCE(NULLIF(TRIM(b.order_booker), ''), '(No Booker)')",
    'company': "COALESCE(NULLIF(TRIM(b.company), ''), '(No Company)')",
}

def tonnage_data(start='', end='', q='', company='', section='', booker='', group='customer'):
    group = group if group in TONNAGE_GROUPS else 'customer'
    expr = TONNAGE_GROUPS[group]
    frm = " FROM bill_lines l JOIN bills b ON b.id=l.bill_id WHERE b.status<>'cancelled'"
    args = []
    if start:
        frm += ' AND substr(b.bill_date,1,10)>=?'
        args.append(start)
    if end:
        frm += ' AND substr(b.bill_date,1,10)<=?'
        args.append(end)
    if q:
        frm += ' AND b.customer LIKE ?'
        args.append(f'%{q}%')
    fw, fa = bill_filter_sql(company, section, booker)
    frm += fw
    args += fa
    c = conn()
    lines = c.execute(f"SELECT {expr} AS name, l.brand AS brand, l.sku AS sku, "
                      f"COALESCE(SUM(l.ctn_qty),0) AS ctn, COALESCE(SUM(l.unit_qty),0) AS units{frm} GROUP BY 1,2,3", args).fetchall()
    bills_by = {r['name']: r['bills'] for r in c.execute(
        f"SELECT {expr} AS name, COUNT(DISTINCT b.id) AS bills{frm} GROUP BY 1", args).fetchall()}
    total_bills = c.execute(f"SELECT COUNT(DISTINCT b.id){frm}", args).fetchone()[0]
    by_brand, by_sku = _old_name_packs(c)
    saved = {r['key']: (r['pieces'], r['unit_g']) for r in c.execute('SELECT key, pieces, unit_g FROM sku_packs').fetchall()}
    c.close()
    agg, missing, matched_old = {}, {}, set()
    for r in lines:
        ctn, units = float(r['ctn'] or 0), float(r['units'] or 0)
        if not ctn and not units:
            continue
        a = agg.setdefault(r['name'], {'name': r['name'], 'bills': bills_by.get(r['name'], 0), 'ctn': 0.0, 'units': 0.0, 'grams': 0.0})
        pk = None
        ov = saved.get(_pack_key(r['brand'], r['sku']))
        if ov:
            unit = ov[1] or _split_weight(r['sku'])[1]
            if unit:
                pk = (float(ov[0]), float(unit))
        if not pk:
            pk = parse_pack(r['sku'])
        if not pk:
            pk = _lookup_old(by_brand, by_sku, r['brand'], r['sku'])
            if pk:
                matched_old.add((r['brand'], r['sku'], pk[0], pk[1]))
        if pk:
            pieces_per_ctn, gram_per_piece = pk
            a['ctn'] += ctn
            a['units'] += units
            a['grams'] += (ctn * pieces_per_ctn + units) * gram_per_piece
        else:
            k = (r['brand'], r['sku'])
            m = missing.setdefault(k, {'brand': r['brand'], 'sku': r['sku'], 'ctn': 0.0, 'units': 0.0, 'pieces': '', 'unit_g': ''})
            m['ctn'] += ctn
            m['units'] += units
            if ov:
                m['pieces'] = ov[0]
                m['unit_g'] = ov[1] or ''
    total_grams = sum(v['grams'] for v in agg.values())
    rows = []
    for v in agg.values():
        kg = round(v['grams'] / 1000.0, 2)
        tons = round(kg / 1000.0, 3)
        rows.append({
            'name': v['name'],
            'bills': v['bills'],
            'ctn': round(v['ctn'], 2),
            'units': round(v['units'], 2),
            'kg': kg,
            'tons': tons,
            'share_pct': round((v['grams'] * 100.0 / total_grams), 1) if total_grams else 0.0,
        })
    rows.sort(key=lambda x: x['kg'], reverse=True)
    total_kg = round(total_grams / 1000.0, 2)
    total_tons = round(total_kg / 1000.0, 3)
    return {
        'rows': rows,
        'bills': total_bills,
        'total_ctn': round(sum(r['ctn'] for r in rows), 2),
        'total_units': round(sum(r['units'] for r in rows), 2),
        'total_kg': total_kg,
        'total_tons': total_tons,
        'group': group,
        'label': group.title(),
        'no_weight': sorted(missing.values(), key=lambda m: (m['brand'].lower(), m['sku'].lower()))
    }

def _tonnage_query_sorted(start='', end='', q='', company='', section='', booker='', group='customer', sort='', sort_dir='desc'):
    d = tonnage_data(start, end, q, company, section, booker, group)
    if sort in ('name', 'bills', 'ctn', 'units', 'kg', 'tons', 'share_pct'):
        rev = (sort_dir or 'desc').lower() != 'asc'
        if sort == 'name':
            d['rows'].sort(key=lambda x: str(x['name']).lower(), reverse=rev)
        else:
            d['rows'].sort(key=lambda x: (x[sort], str(x['name']).lower()), reverse=rev)
    return d

def build_tonnage_export(d: dict, fmt: str):
    """Build CSV, XLSX, or PDF bytes for Tonnage Report or Missing Pack Sizes template."""
    fmt = (fmt or '').lower()
    today = datetime.date.today().isoformat()
    if fmt == 'csv':
        buf = StringIO()
        w = csv.writer(buf)
        w.writerow(['#', d['label'], 'Bills', 'Cartons', 'Loose Units', 'Weight (KG)', 'Tonnage (Tons)', 'Share %'])
        for i, r in enumerate(d['rows'], 1):
            w.writerow([i, r['name'], r['bills'], r['ctn'], r['units'], f"{r['kg']:.2f}", f"{r['tons']:.3f}", r['share_pct']])
        w.writerow(['', 'TOTAL', d['bills'], d['total_ctn'], d['total_units'], f"{d['total_kg']:.2f}", f"{d['total_tons']:.3f}", ''])
        return ('\ufeff' + buf.getvalue()).encode('utf-8'), f"Tonnage_{d['group']}_{today}.csv", 'text/csv; charset=utf-8', 'csv'

    if fmt == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = f"Tonnage ({d['label']})"[:31]
        ws.append(['#', d['label'], 'Bills', 'Cartons', 'Loose Units', 'Weight (KG)', 'Tonnage (Tons)', 'Share %'])
        for i, r in enumerate(d['rows'], 1):
            ws.append([i, r['name'], int(r['bills']), float(r['ctn']), float(r['units']), float(r['kg']), float(r['tons']), float(r['share_pct'])])
        ws.append(['', 'TOTAL', int(d['bills']), float(d['total_ctn']), float(d['total_units']), float(d['total_kg']), float(d['total_tons']), 100.0 if d['rows'] else 0.0])
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='17365D')
            cell.alignment = Alignment(vertical='center')
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='EEF3F8')
        ws.freeze_panes = 'A2'
        for col, width in {'A': 6, 'B': 38, 'C': 10, 'D': 12, 'E': 14, 'F': 15, 'G': 16, 'H': 11}.items():
            ws.column_dimensions[col].width = width
        for row_cells in ws.iter_rows(min_row=2, max_row=ws.max_row):
            for idx in (3, 4):
                row_cells[idx].number_format = '#,##0.##'
            row_cells[5].number_format = '#,##0.00'
            row_cells[6].number_format = '#,##0.000'
            row_cells[7].number_format = '0.0'
        out = BytesIO()
        wb.save(out)
        return out.getvalue(), f"Tonnage_{d['group']}_{today}.xlsx", 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx'

    if fmt == 'pdf':
        out = BytesIO()
        doc = SimpleDocTemplate(out, pagesize=A4, rightMargin=12 * mm, leftMargin=12 * mm,
                                topMargin=12 * mm, bottomMargin=12 * mm, title=f"Tonnage Report - {d['label']}")
        styles = getSampleStyleSheet()
        title = Paragraph(f"Tonnage Analysis — By {escape(d['label'])}", styles['Title'])
        subtitle = Paragraph(
            f"Bills: {d['bills']:,} &nbsp; | &nbsp; Total Weight: {d['total_kg']:,.2f} KG &nbsp; | &nbsp; Tonnage: {d['total_tons']:,.3f} Tons &nbsp; | &nbsp; Date: {today}",
            styles['Normal']
        )
        data = [['#', d['label'], 'Bills', 'Cartons', 'Loose Units', 'Weight (KG)', 'Tons', 'Share %']]
        for i, r in enumerate(d['rows'], 1):
            data.append([i, str(r['name'])[:48], r['bills'], f"{r['ctn']:,.2f}", f"{r['units']:,.2f}", f"{r['kg']:,.2f}", f"{r['tons']:,.3f}", f"{r['share_pct']:.1f}%"])
        data.append(['', 'TOTAL', d['bills'], f"{d['total_ctn']:,.2f}", f"{d['total_units']:,.2f}", f"{d['total_kg']:,.2f}", f"{d['total_tons']:,.3f}", ''])
        tbl = Table(data, colWidths=[9 * mm, 64 * mm, 14 * mm, 19 * mm, 20 * mm, 24 * mm, 19 * mm, 16 * mm], repeatRows=1)
        tstyles = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17365D')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E8EEF5')),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('ALIGN', (2, 1), (-1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#CBD5E1')),
        ]
        if len(data) > 2:
            tstyles.append(('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#F8FAFC')]))
        tbl.setStyle(TableStyle(tstyles))
        doc.build([title, Spacer(1, 3 * mm), subtitle, Spacer(1, 5 * mm), tbl])
        return out.getvalue(), f"Tonnage_{d['group']}_{today}.pdf", 'application/pdf', 'pdf'

    if fmt in ('nopack', 'nopack_csv'):
        buf = StringIO()
        w = csv.writer(buf)
        w.writerow(['Brand', 'SKU', 'Sold Cartons', 'Sold Loose Units', 'Pieces per Carton', 'Unit Weight (g)'])
        for m in d.get('no_weight', []):
            w.writerow([m['brand'], m['sku'], m['ctn'], m['units'], m.get('pieces', ''), m.get('unit_g', '')])
        return ('\ufeff' + buf.getvalue()).encode('utf-8'), f"Missing_Pack_Sizes_{today}.csv", 'text/csv; charset=utf-8', 'csv'

    if fmt == 'nopack_xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = 'Missing Pack Sizes'
        ws.append(['Brand', 'SKU', 'Sold Cartons', 'Sold Loose Units', 'Pieces per Carton', 'Unit Weight (g)'])
        for m in d.get('no_weight', []):
            ws.append([m['brand'], m['sku'], float(m['ctn']), float(m['units']), m.get('pieces', '') or '', m.get('unit_g', '') or ''])
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='17365D')
            cell.alignment = Alignment(vertical='center')
        ws.freeze_panes = 'A2'
        for col, width in {'A': 22, 'B': 48, 'C': 15, 'D': 17, 'E': 20, 'F': 18}.items():
            ws.column_dimensions[col].width = width
        out = BytesIO()
        wb.save(out)
        return out.getvalue(), f"Missing_Pack_Sizes_{today}.xlsx", 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx'

    raise HTTPException(400, f'Unsupported export format: {fmt}')

@app.get('/api/reports/tonnage')
def tonnage_report(start: str = '', end: str = '', q: str = '', company: str = '', section: str = '',
                   booker: str = '', group: str = 'customer', format: str = 'json', sort: str = '', dir: str = 'desc'):
    d = _tonnage_query_sorted(start, end, q, company, section, booker, group, sort, dir)
    fmt = (format or 'json').lower()
    if fmt == 'json':
        return d
    data, filename, media_type, _ext = build_tonnage_export(d, fmt)
    return Response(data, media_type=media_type, headers={'Content-Disposition': f'attachment; filename="{filename}"'})

@app.post('/api/reports/tonnage/save')
def save_tonnage_report(payload: dict):
    payload = payload or {}
    fmt = str(payload.get('format', 'xlsx')).strip().lower()
    d = _tonnage_query_sorted(
        payload.get('start', ''), payload.get('end', ''), payload.get('q', ''),
        payload.get('company', ''), payload.get('section', ''), payload.get('booker', ''),
        payload.get('group', 'customer'), payload.get('sort', ''), payload.get('dir', 'desc'),
    )
    data, filename, _media, ext = build_tonnage_export(d, fmt)
    title = 'Save Missing Pack Sizes' if fmt in ('nopack', 'nopack_csv', 'nopack_xlsx') else 'Save Tonnage Report'
    return save_bytes_via_dialog(data, filename, ext, title=title, reveal=True)
    today = datetime.date.today().isoformat()
    if fmt == 'csv':
        buf = StringIO()
        w = csv.writer(buf)
        w.writerow(['#', d['label'], 'Bills', 'Cartons', 'Loose Units', 'Weight (KG)', 'Tonnage (Tons)', 'Share %'])
        for i, r in enumerate(d['rows'], 1):
            w.writerow([i, r['name'], r['bills'], r['ctn'], r['units'], f"{r['kg']:.2f}", f"{r['tons']:.3f}", r['share_pct']])
        w.writerow(['', 'TOTAL', d['bills'], d['total_ctn'], d['total_units'], f"{d['total_kg']:.2f}", f"{d['total_tons']:.3f}", ''])
        return Response(('﻿' + buf.getvalue()).encode('utf-8'), media_type='text/csv',
                        headers={'Content-Disposition': f'attachment; filename="Tonnage_{d["group"]}_{today}.csv"'})
    return d

def _pos_num(v, what, maxv):
    t = str(v if v is not None else '').strip().replace(',', '')
    if not t:
        return None
    try:
        x = float(t)
    except ValueError:
        raise ValueError(f'{what} number hona chahiye ("{t}")')
    if not (0 < x <= maxv):
        raise ValueError(f'{what} 0 se bara aur {maxv:g} se chhota hona chahiye ({t})')
    return x

def _save_packs(items):
    c = conn()
    saved, errors = 0, []
    try:
        for i, it in enumerate(items, 1):
            brand, sku = clean(it.get('brand'), 100), clean(it.get('sku'), 200)
            try:
                pieces = _pos_num(it.get('pieces'), 'Pieces per carton', 100000)
                unit_g = _pos_num(it.get('unit_g'), 'Unit weight (g)', 100000000)
            except ValueError as e:
                errors.append(f'{i}. {sku or "(SKU khali)"}: {e}')
                continue
            if not sku or pieces is None:
                continue
            c.execute('INSERT INTO sku_packs(key,brand,sku,pieces,unit_g,updated_at) VALUES(?,?,?,?,?,CURRENT_TIMESTAMP) '
                      'ON CONFLICT(key) DO UPDATE SET brand=excluded.brand, sku=excluded.sku, pieces=excluded.pieces, '
                      'unit_g=excluded.unit_g, updated_at=CURRENT_TIMESTAMP',
                      (_pack_key(brand, sku), brand, sku, pieces, unit_g))
            saved += 1
        c.commit()
    finally:
        c.close()
    return saved, errors

@app.get('/api/tonnage/packs')
def list_packs():
    c = conn()
    rows = [dict(r) for r in c.execute('SELECT brand, sku, pieces, unit_g FROM sku_packs ORDER BY brand COLLATE NOCASE, sku COLLATE NOCASE').fetchall()]
    c.close()
    return rows

@app.post('/api/tonnage/packs')
def save_packs(payload: dict):
    items = payload.get('items') if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items:
        raise HTTPException(400, 'Koi SKU nahi bheja gaya')
    saved, errors = _save_packs(items[:2000])
    if errors and not saved:
        raise HTTPException(400, '; '.join(errors[:3]))
    return {'ok': True, 'saved': saved, 'errors': errors}

@app.delete('/api/tonnage/packs')
def delete_pack(brand: str = '', sku: str = ''):
    c = conn()
    n = c.execute('DELETE FROM sku_packs WHERE key=?', (_pack_key(brand, sku),)).rowcount
    c.commit()
    c.close()
    if not n:
        raise HTTPException(404, 'Ye pack size nahi mila')
    return {'ok': True}

@app.post('/api/tonnage/packs/import')
async def import_packs(request: Request):
    raw = await request.body()
    if not raw:
        raise HTTPException(400, 'File khali hai')
    data = read_table(raw)
    if len(data) < 2:
        raise HTTPException(400, 'File mein header ke ilawa koi data nahi mila')
    col = {}
    for i, h in enumerate(data[0]):
        nh = norm_header(h)
        if nh == 'brand' and 'brand' not in col:
            col['brand'] = i
        elif nh.startswith('sku') and 'sku' not in col:
            col['sku'] = i
        elif 'pieces' in nh and 'pieces' not in col:
            col['pieces'] = i
        elif 'unitweight' in nh and 'unit_g' not in col:
            col['unit_g'] = i
    if 'sku' not in col or 'pieces' not in col:
        raise HTTPException(400, 'Header mein "SKU" aur "Pieces per Carton" ke column zaroori hain')
    cell = lambda r, k: r[col[k]] if k in col and col[k] < len(r) else ''
    items = [{'brand': cell(r, 'brand'), 'sku': cell(r, 'sku'), 'pieces': cell(r, 'pieces'), 'unit_g': cell(r, 'unit_g')} for r in data[1:]]
    blank = sum(1 for it in items if not str(it['pieces']).strip())
    saved, errors = _save_packs(items)
    return {'ok': True, 'saved': saved, 'skipped_blank': blank, 'errors': errors[:10], 'error_count': len(errors)}


# ---------------------------------------------------------------- PRICE STRUCTURE REPORT (v1.3.0)
def price_structure_rows(brand='', q=''):
    c = conn()
    sql = 'SELECT brand, sku, carton_price, unit_price FROM products WHERE active=1'
    args = []
    if brand:
        sql += ' AND LOWER(brand)=LOWER(?)'
        args.append(brand)
    if q:
        sql += ' AND (sku LIKE ? OR brand LIKE ?)'
        args += [f'%{q}%'] * 2
    sql += ' ORDER BY brand COLLATE NOCASE, sku COLLATE NOCASE'
    rows = [dict(r) for r in c.execute(sql, args).fetchall()]
    c.close()
    return rows

@app.get('/api/reports/price-structure')
def price_structure(format: str = 'csv', brand: str = '', q: str = ''):
    data, filename = build_price_structure_export(format, brand, q)
    media_type = {
        'csv': 'text/csv; charset=utf-8',
        'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'pdf': 'application/pdf',
    }.get((format or '').lower(), 'application/octet-stream')
    return Response(data, media_type=media_type,
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})
# ---------------------------------------------------------------- PRODUCT PRICE STRUCTURE SAVE / PRINT ACTIONS
def build_price_structure_export(fmt: str, brand: str = '', q: str = ''):
    fmt = (fmt or '').lower()
    if fmt not in ('pdf', 'xlsx', 'csv'):
        raise HTTPException(400, 'Choose PDF, Excel, or CSV format.')
    rows = price_structure_rows(brand, q)
    base = f"Price_Structure_{datetime.date.today().isoformat()}"
    headers = ['#', 'Brand', 'SKU Description', 'Carton Price (PKR)', 'Unit Price (PKR)']

    if fmt == 'csv':
        out = StringIO()
        writer = csv.writer(out)
        writer.writerow(headers)
        for i, row in enumerate(rows, 1):
            writer.writerow([i, row['brand'], row['sku'], f"{float(row['carton_price'] or 0):.2f}", f"{float(row['unit_price'] or 0):.2f}"])
        return ('\ufeff' + out.getvalue()).encode('utf-8'), base + '.csv'

    if fmt == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = 'Price Structure'
        ws.append(headers)
        for i, row in enumerate(rows, 1):
            ws.append([i, row['brand'], row['sku'], float(row['carton_price'] or 0), float(row['unit_price'] or 0)])
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='17365D')
            cell.alignment = Alignment(vertical='center')
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        for col, width in {'A': 7, 'B': 24, 'C': 48, 'D': 23, 'E': 23}.items():
            ws.column_dimensions[col].width = width
        for cells in ws.iter_rows(min_row=2, min_col=4, max_col=5):
            for cell in cells:
                cell.number_format = '#,##0.00'
        out = BytesIO()
        wb.save(out)
        return out.getvalue(), base + '.xlsx'

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, rightMargin=12 * mm, leftMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title='Product Price Structure')
    styles = getSampleStyleSheet()
    title = Paragraph('Product Price Structure', styles['Title'])
    brand_text = escape(brand) if brand else 'All brands'
    subtitle = Paragraph(f'Brand: {brand_text} &nbsp; | &nbsp; {len(rows)} products', styles['Normal'])
    data = [headers]
    data.extend([[i, row['brand'], row['sku'], f"{float(row['carton_price'] or 0):,.2f}", f"{float(row['unit_price'] or 0):,.2f}"]
                 for i, row in enumerate(rows, 1)])
    table = Table(data, colWidths=[9 * mm, 35 * mm, 73 * mm, 32 * mm, 32 * mm], repeatRows=1)
    table_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17365D')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('LEADING', (0, 0), (-1, -1), 10),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (3, 1), (4, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#CBD5E1')),
    ]
    if rows:
        table_styles.append(('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F3F6FA')]))
    table.setStyle(TableStyle(table_styles))
    doc.build([title, Spacer(1, 4 * mm), subtitle, Spacer(1, 5 * mm), table])
    return out.getvalue(), base + '.pdf'

_SAVE_DIALOG_FILTERS = {
    'pdf': ('PDF Document (*.pdf)|*.pdf', 'pdf'),
    'xlsx': ('Excel Workbook (*.xlsx)|*.xlsx', 'xlsx'),
    'csv': ('CSV File (*.csv)|*.csv', 'csv'),
    'db': ('SQLite Database Backup (*.db)|*.db', 'db'),
    'zip': ('ZIP Archive (*.zip)|*.zip', 'zip'),
}

def pick_native_save_path(filename: str, fmt: str, title: str = 'Save File', initial_dir: str = ''):
    """Open a native Windows Save File dialog via System.Windows.Forms and return the chosen path."""
    spec = _SAVE_DIALOG_FILTERS.get((fmt or '').lower())
    if not spec:
        ext = os.path.splitext(filename)[1].lstrip('.').lower() or 'dat'
        filter_text, default_ext = (f'{ext.upper()} File (*.{ext})|*.{ext}|All Files (*.*)|*.*', ext)
    else:
        filter_text, default_ext = spec
    safe_title = str(title or 'Save File').replace("'", "''")
    safe_name = os.path.basename(str(filename or f'export.{default_ext}')).replace("'", "''")
    safe_dir = (os.path.normpath(initial_dir) if initial_dir and os.path.isdir(initial_dir) else '').replace("'", "''")
    init_line = f"$f.InitialDirectory = '{safe_dir}'\n" if safe_dir else ""
    try:
        ps_code = f"""
[System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms') | Out-Null
$f = New-Object System.Windows.Forms.SaveFileDialog
$f.Title = '{safe_title}'
$f.Filter = '{filter_text}'
$f.DefaultExt = '{default_ext}'
$f.AddExtension = $true
{init_line}$f.FileName = '{safe_name}'
$f.OverwritePrompt = $true
if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {{
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $f.FileName
}}
"""
        encoded = base64.b64encode(ps_code.encode('utf-16le')).decode('ascii')
        result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                                capture_output=True, text=True, creationflags=0x08000000)
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip() and not line.strip().startswith('#<')]
        return lines[-1] if lines else None
    except Exception as e:
        print(f'[NATIVE SAVE DIALOG] Failed: {e}')
        return None

def save_bytes_via_dialog(data: bytes, filename: str, fmt: str, title: str = 'Save File', initial_dir: str = '', reveal: bool = True):
    """Prompt user for save path and write file cleanly to disk, optionally revealing it in Windows Explorer."""
    path = pick_native_save_path(filename, fmt, title=title, initial_dir=initial_dir or EXPORTS_DIR)
    if not path:
        return {'cancelled': True}
    norm = os.path.normpath(path)
    os.makedirs(os.path.dirname(norm) or '.', exist_ok=True)
    with open(norm, 'wb') as f:
        f.write(data)
    if reveal:
        try:
            subprocess.Popen(f'explorer /select,"{norm}"')
        except Exception:
            pass
    return {'success': True, 'path': norm}

def pick_price_structure_save_path(filename: str, fmt: str):
    return pick_native_save_path(filename, fmt, title='Save Product Price List', initial_dir=EXPORTS_DIR)

@app.post('/api/reports/price-structure/save')
def save_price_structure(payload: dict):
    fmt = str(payload.get('format', '')).lower()
    brand = str(payload.get('brand', '')).strip()
    data, filename = build_price_structure_export(fmt, brand)
    return save_bytes_via_dialog(data, filename, fmt, title='Save Product Price List', reveal=False)

@app.post('/api/reports/price-structure/print')
def print_price_structure(payload: dict):
    fmt = str(payload.get('format', '')).lower()
    brand = str(payload.get('brand', '')).strip()
    data, filename = build_price_structure_export(fmt, brand)
    stem, ext = os.path.splitext(filename)
    stamp = datetime.datetime.now().strftime('%H%M%S')
    path = os.path.join(EXPORTS_DIR, f'{stem}_{stamp}{ext}')
    with open(path, 'wb') as f:
        f.write(data)
    try:
        os.startfile(os.path.normpath(path), 'print')
        return {'success': True, 'printed': True, 'path': path}
    except OSError as print_error:
        # Some Windows file associations can open a document but do not register
        # a direct-print verb. Open it normally so the user can print from its app.
        try:
            os.startfile(os.path.normpath(path))
            return {
                'success': True,
                'printed': False,
                'opened': True,
                'path': path,
                'message': f'Direct printing is unavailable ({print_error}). The file was opened for printing instead.'
            }
        except OSError as open_error:
            raise HTTPException(500, f'Could not print or open the price list: {open_error}')


# ---------------------------------------------------------------- BACKUP MANAGER & DAEMON (v1.3.0)
BACKUP_KEEP = 30
_BK_RE = re.compile(r'^manual_biller_(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})(\d{2})_(auto|manual)\.db$')
_backup_lock = threading.Lock()
BACKUP_INTERVALS = (15, 30, 60, 120, 360, 720, 1440)

def backup_interval_minutes():
    try:
        c = conn()
        row = c.execute("SELECT value FROM app_settings WHERE key='backup_interval_minutes'").fetchone()
        c.close()
        value = int(row['value']) if row and row['value'] else 1440
        return value if value in BACKUP_INTERVALS else 1440
    except Exception:
        return 30

def backup_extra_dir():
    try:
        c = conn()
        r = c.execute("SELECT value FROM app_settings WHERE key='backup_extra_dir'").fetchone()
        c.close()
        if r is None:
            return ''
        return r['value'] or ''
    except Exception:
        return ''

def list_backups(folder=None):
    out = []
    bdir = folder or BACKUPS_DIR
    try:
        names = os.listdir(bdir)
    except OSError:
        return out
    for n in names:
        m = _BK_RE.match(n)
        if not m:
            continue
        try:
            size = os.path.getsize(os.path.join(bdir, n))
        except OSError:
            continue
        out.append({'name': n, 'size': size, 'at': f'{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4)}', 'kind': m.group(5)})
    out.sort(key=lambda x: x['name'], reverse=True)
    return out

def prune_backups(folder):
    files = list_backups(folder)
    now = datetime.datetime.now().timestamp()
    # Automatic snapshots expire after seven days; manual backups are never pruned.
    for f in files:
        if f['kind'] != 'auto':
            continue
        try:
            age_days = (now - os.path.getmtime(os.path.join(folder, f['name']))) / 86400
            if age_days > 7:
                os.remove(os.path.join(folder, f['name']))
        except OSError:
            pass

def make_backup(kind='manual'):
    with _backup_lock:
        os.makedirs(BACKUPS_DIR, exist_ok=True)
        name = f"manual_biller_{datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')}_{kind}.db"
        path = os.path.join(BACKUPS_DIR, name)
        if not os.path.exists(path):
            src = sqlite3.connect(DB)
            dst = sqlite3.connect(path)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            chk = sqlite3.connect(path)
            try:
                ok = chk.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
            finally:
                chk.close()
            if not ok:
                os.remove(path)
                raise RuntimeError('Backup file verification failed')
        copied, copy_error = '', ''
        extra = backup_extra_dir()
        if extra:
            try:
                os.makedirs(extra, exist_ok=True)
                shutil.copy2(path, os.path.join(extra, name))
                prune_backups(extra)
                copied = extra
            except Exception as e:
                copy_error = str(e)
        prune_backups(BACKUPS_DIR)
        m = _BK_RE.match(name)
        return {'name': name, 'size': os.path.getsize(path), 'kind': kind, 'at': f'{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4)}',
                'copied_to': copied, 'copy_error': copy_error}

def _backup_loop():
    while True:
        try:
            prune_backups(BACKUPS_DIR)
            mirror_dir = backup_extra_dir()
            if mirror_dir:
                prune_backups(mirror_dir)
            automatic = [f for f in list_backups() if f['kind'] == 'auto']
            latest = automatic[0] if automatic else None
            due = not latest
            if latest:
                try:
                    last_at = datetime.datetime.strptime(latest['at'], '%Y-%m-%d %H:%M:%S')
                    due = (datetime.datetime.now() - last_at).total_seconds() >= backup_interval_minutes() * 60
                except ValueError:
                    due = True
            if due:
                make_backup('auto')
        except Exception as e:
            print('Auto backup error:', e)
        time.sleep(30)

def start_backup_thread():
    threading.Thread(target=_backup_loop, daemon=True, name='auto-backup').start()

try:
    start_backup_thread()
except Exception as _bk_err:
    print('Backup thread error:', _bk_err)

@app.get('/api/backup/list')
def backup_list():
    extra = backup_extra_dir()
    return {'dir': BACKUPS_DIR, 'extra_dir': extra, 'keep': BACKUP_KEEP, 'files': list_backups()[:60],
            'interval_minutes': backup_interval_minutes(), 'interval_options': list(BACKUP_INTERVALS),
            'db_size': os.path.getsize(DB) if os.path.exists(DB) else 0,
            'extra_ok': bool(extra) and os.path.isdir(extra)}

@app.post('/api/backup/now')
def backup_now():
    try:
        return make_backup('manual')
    except Exception as e:
        raise HTTPException(500, f'Backup nahi ban saka: {e}')

@app.post('/api/backup/config')
def backup_config(payload: dict):
    d = clean((payload or {}).get('extra_dir', ''), 400)
    try:
        interval = int((payload or {}).get('interval_minutes', 1440))
    except (TypeError, ValueError):
        raise HTTPException(400, 'Choose a valid automatic backup interval.')
    if interval not in BACKUP_INTERVALS:
        raise HTTPException(400, 'Choose a valid automatic backup interval.')
    if d and not check_dir_writable(d):
        raise HTTPException(400, 'Ye folder nahi ban saka ya is mein permission nahi hai.')
    c = conn()
    c.execute("INSERT OR REPLACE INTO app_settings(key, value) VALUES('backup_extra_dir', ?)", (d,))
    c.execute("INSERT OR REPLACE INTO app_settings(key, value) VALUES('backup_interval_minutes', ?)", (str(interval),))
    c.commit()
    c.close()
    return {'ok': True, 'extra_dir': d, 'interval_minutes': interval}


_staged_imports = {}
_staged_import_lock = threading.Lock()

def _inspect_import_db(path):
    try:
        return db_merge.inspect_import_db(path)
    except (sqlite3.Error, ValueError) as e:
        raise HTTPException(400, str(e))

def _import_preview(path, counts=None):
    current = conn()
    try:
        counts = counts or _inspect_import_db(path)
        return db_merge.import_preview(path, current, counts=counts)
    except (sqlite3.Error, ValueError) as e:
        raise HTTPException(400, str(e))
    finally:
        current.close()

@app.post('/api/backup/import/preview')
async def backup_import_preview(request: Request):
    raw = await request.body()
    if not raw or len(raw) > 512 * 1024 * 1024:
        raise HTTPException(400, 'Choose a database backup smaller than 512 MB.')
    try:
        filename = os.path.basename(urllib.parse.unquote(request.headers.get('x-filename', 'backup.db')))
    except Exception:
        filename = 'backup.db'
    stage_dir = os.path.join(DATA_DIR, 'backup_imports')
    os.makedirs(stage_dir, exist_ok=True)
    token = secrets.token_urlsafe(24)
    path = os.path.join(stage_dir, token + '.db')
    with open(path, 'wb') as f:
        f.write(raw)
    try:
        counts = _inspect_import_db(path)
        summary = _import_preview(path, counts)
    except Exception:
        try: os.remove(path)
        except OSError: pass
        raise
    with _staged_import_lock:
        _staged_imports[token] = {'path': path, 'created': time.time(), 'filename': filename}
    return {'token': token, 'filename': filename, **summary}

@app.post('/api/backup/import/merge')
def backup_import_merge(payload: dict):
    payload = payload or {}
    token = str(payload.get('token', ''))
    mode = str(payload.get('mode', 'current_wins')).strip().lower()
    if mode not in db_merge.VALID_MERGE_MODES:
        raise HTTPException(400, 'Choose a valid merge mode (current_wins or backup_wins).')
    update_settings = bool(payload.get('update_settings', False))
    with _staged_import_lock:
        staged = _staged_imports.get(token)
    if not staged or time.time() - staged['created'] > 1800 or not os.path.isfile(staged['path']):
        raise HTTPException(400, 'Load the backup again; the preview has expired.')

    # Always make and verify a recoverable copy before touching live records.
    try:
        safety = make_backup('manual')
    except Exception as e:
        raise HTTPException(500, f'Could not create the pre-merge safety backup: {e}')

    target = conn()
    try:
        res = db_merge.merge_databases(
            staged['path'],
            target,
            mode=mode,
            update_settings=update_settings,
        )
        res['safety_backup'] = safety['name']
        return res
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f'Merge failed; current data was rolled back. Safety backup: {safety["name"]}. Error: {e}')
    finally:
        target.close()
        with _staged_import_lock:
            _staged_imports.pop(token, None)
        try: os.remove(staged['path'])
        except OSError: pass

@app.get('/api/backup/download')
def backup_download(name: str):
    if not _BK_RE.match(name):
        raise HTTPException(400, 'Ghalat file ka naam')
    p = os.path.join(BACKUPS_DIR, name)
    if not os.path.isfile(p):
        raise HTTPException(404, 'Backup nahi mila')
    return FileResponse(p, filename=name, media_type='application/octet-stream')

@app.post('/api/backup/save')
def backup_save_native(payload: dict):
    name = str((payload or {}).get('name', '')).strip()
    if not _BK_RE.match(name):
        raise HTTPException(400, 'Invalid backup file name.')
    p = os.path.join(BACKUPS_DIR, name)
    if not os.path.isfile(p):
        raise HTTPException(404, 'Backup file not found.')
    with open(p, 'rb') as f:
        data = f.read()
    return save_bytes_via_dialog(data, name, 'db', title='Save Database Backup Copy', initial_dir=BACKUPS_DIR, reveal=True)

@app.get('/api/summary')
def summary():
    c = conn()
    r = c.execute("SELECT COUNT(*) bills,COALESCE(SUM(grand_total),0) sales,COUNT(DISTINCT customer) customers FROM bills WHERE COALESCE(status,'delivered')<>'cancelled'").fetchone()
    c.close()
    return dict(r)


# ---------------------------------------------------------------- REPORTLAB INVOICE PDF
URDU_NOTE = ('ریکوری شیٹ میں تمام اندراجات اپنی موجودگی میں مکمل کروانا لازم و ملزوم ہے۔ '
             'بعد ازاں کسی بھی قسم کے فرق، کمی بیشی، اعتراض یا عدم مطابقت کی صورت میں ادارہ کسی ذمہ داری کا حامل نہیں ہوگا '
             'اور نہ ہی کوئی دعویٰ قابلِ قبول ہوگا۔ مزید وضاحت یا کھاتے سے متعلق معلومات کے لیے درج ذیل نمبر پر رابطہ کریں: 0533586756')

def urdu_font_name(sample=''):
    folders = [os.path.join(BASE, 'fonts'), BASE, 'C:\\Windows\\Fonts',
               os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'Windows', 'Fonts')]
    paths = ['C:\\Windows\\Fonts\\arialbd.ttf', 'C:\\Windows\\Fonts\\arial.ttf',
             'C:\\Windows\\Fonts\\tahomabd.ttf', 'C:\\Windows\\Fonts\\tahoma.ttf']
    for folder in folders:
        if folder and os.path.isdir(folder):
            for f in sorted(os.listdir(folder)):
                if f.lower().endswith('.ttf') and any(k in f.lower() for k in ('naskh', 'amiri', 'jameel')):
                    paths.append(os.path.join(folder, f))
    need = {c for c in sample if 0x0600 <= ord(c) <= 0x06FF or 0xFB50 <= ord(c) <= 0xFEFF}
    for path in paths:
        if not os.path.exists(path):
            continue
        try:
            font = TTFont('UrduFont', path)
            missing = [c for c in need if ord(c) not in font.face.charToGlyph]
            if missing:
                continue
            pdfmetrics.registerFont(font)
            return 'UrduFont'
        except Exception:
            continue
    return None

def urdu_note_table(text, width, text_color, bg_color, border_color, font_size=11, leading=26):
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError:
        return None
    font = urdu_font_name(get_display(arabic_reshaper.reshape(text)))
    if not font:
        return None
    size = font_size
    pad = 8 * mm if width > 100 * mm else 3 * mm
    maxw = width - (pad * 2)
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = ' '.join(cur + [w])
        if cur and pdfmetrics.stringWidth(arabic_reshaper.reshape(test), font, size) > maxw:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    style = ParagraphStyle('UrduNote', fontName=font, fontSize=size, leading=leading, textColor=text_color, alignment=TA_CENTER)
    rows = [[Paragraph(escape(get_display(arabic_reshaper.reshape(' '.join(l)))), style)] for l in lines]
    t = Table(rows, colWidths=[width])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), bg_color), ('BOX', (0, 0), (-1, -1), .65, border_color),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 if width > 100 * mm else 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 if width > 100 * mm else 2),
        ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, 0), (-1, 0), 5 if width > 100 * mm else 3),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 5 if width > 100 * mm else 3)
    ]))
    return t

def _clamp_float(val, lo: float, hi: float, default: float) -> float:
    try:
        v = float(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))

def get_thermal_roll_settings(c=None):
    """Returns (roll_width_mm: float [45..120], top_margin_mm: float [0..15])."""
    should_close = False
    if not c:
        c = conn()
        should_close = True
    try:
        rows = c.execute(
            "SELECT key, value FROM app_settings WHERE key IN ('thermal_roll_width_mm', 'thermal_top_margin_mm')"
        ).fetchall()
        d = {r['key']: r['value'] for r in rows}
        roll_mm = _clamp_float(d.get('thermal_roll_width_mm', '80'), 45.0, 120.0, 80.0)
        top_mm = _clamp_float(d.get('thermal_top_margin_mm', '0'), 0.0, 15.0, 0.0)
        return roll_mm, top_mm
    except Exception:
        return 80.0, 0.0
    finally:
        if should_close:
            c.close()

def _thermal_metrics(roll_mm: float):
    eff_roll = _clamp_float(roll_mm, 45.0, 120.0, 80.0)
    page_w = eff_roll * mm
    side_m = 4.0 if eff_roll <= 62.0 else (6.0 if eff_roll <= 90.0 else 8.0)
    avail_w = page_w - 2.0 * side_m
    scale = 0.80 if eff_roll <= 62.0 else (1.0 if eff_roll <= 90.0 else 1.15)
    return eff_roll, page_w, side_m, avail_w, scale

def make_pdf(stories, title, template: str = 'modern', roll_mm: float = None, top_margin_mm: float = None):
    buf = BytesIO()
    if template == 'thermal':
        saved_roll, saved_top = get_thermal_roll_settings()
        eff_roll = _clamp_float(roll_mm if roll_mm is not None else saved_roll, 45.0, 120.0, 80.0)
        eff_top = _clamp_float(top_margin_mm if top_margin_mm is not None else saved_top, 0.0, 15.0, 0.0)
        _, page_w, side_m, avail_w, _ = _thermal_metrics(eff_roll)
        top_m = max(0.0, eff_top * mm)
        bottom_m = 6.0

        flat = []
        for i, s in enumerate(stories):
            if i:
                cut_style = ParagraphStyle(
                    'ThermalCut',
                    fontName='Helvetica',
                    fontSize=7,
                    leading=9,
                    textColor=colors.HexColor('#64748B'),
                    alignment=TA_CENTER,
                    spaceBefore=0,
                    spaceAfter=0
                )
                flat.append(Spacer(1, 6))
                flat.append(Paragraph('- - - - - - - - - - - - - - - - - - - -', cut_style))
                flat.append(Spacer(1, 6))
            flat += s

        total_h = 0.0
        for fl in flat:
            if isinstance(fl, Spacer):
                total_h += float(fl.height)
            else:
                sb = float(fl.getSpaceBefore() if hasattr(fl, 'getSpaceBefore') else (getattr(fl, 'spaceBefore', 0) or 0))
                sa = float(fl.getSpaceAfter() if hasattr(fl, 'getSpaceAfter') else (getattr(fl, 'spaceAfter', 0) or 0))
                _, fh = fl.wrap(avail_w, 100000)
                total_h += float(fh) + sb + sa

        exact_h = max(100.0, total_h + top_m + bottom_m + 6.0 + (2.0 * len(stories)))
        frame_h = max(60.0, exact_h - top_m - bottom_m)
        doc = BaseDocTemplate(
            buf,
            pagesize=(page_w, exact_h),
            leftMargin=side_m,
            rightMargin=side_m,
            topMargin=top_m,
            bottomMargin=bottom_m,
            title=title,
            author=''
        )
        frame = Frame(
            side_m,
            bottom_m,
            avail_w,
            frame_h,
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
            id='thermal_frame'
        )
        doc.addPageTemplates([PageTemplate(id='thermal_page', frames=[frame])])
        doc.build(flat)
        return buf.getvalue()

    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=13 * mm, leftMargin=13 * mm, topMargin=12 * mm, bottomMargin=15 * mm, title=title, author='')
    flat = []
    for i, s in enumerate(stories):
        if i:
            flat.append(PageBreak())
        flat += s
    doc.build(flat)
    return buf.getvalue()

def get_saved_invoice_template() -> str:
    c = conn()
    row = c.execute("SELECT value FROM app_settings WHERE key = 'invoice_template'").fetchone()
    c.close()
    if row and row['value']:
        return row['value']
    return 'modern'

def get_business_profile() -> dict:
    c = conn()
    rows = c.execute("SELECT key, value FROM app_settings").fetchall()
    c.close()
    d = {r['key']: r['value'] for r in rows}
    return {
        'name': d.get('business_name') or 'WASEEM TRADERS TANDA',
        'subtitle': d.get('business_subtitle') or 'Wholesale & Distribution',
        'phone': d.get('business_phone') or '0533586756',
        'address': d.get('business_address') or 'Tanda, Gujrat',
        'footer': d.get('invoice_footer') or 'Thank you for your business!',
        'template': d.get('invoice_template') or 'modern'
    }

def build_bill_story_modern(bid: int = None, data: dict = None, show_header: bool = None):
    if data is None:
        data = bill_detail(bid)
    b = data['bill']
    lines = data['lines']
    biz = get_business_profile()

    navy = colors.HexColor('#17365D')
    blue = colors.HexColor('#244F78')
    pale = colors.HexColor('#F2F6FA')
    line = colors.HexColor('#D8E1EA')
    muted = colors.HexColor('#64748B')
    white = colors.white
    styles = getSampleStyleSheet()
    N = styles['Normal']
    company = ParagraphStyle('CorpCompany', parent=N, fontName='Helvetica-Bold', fontSize=20, leading=23, textColor=white, alignment=TA_LEFT)
    phone = ParagraphStyle('CorpPhone', parent=N, fontName='Helvetica', fontSize=9, leading=12, textColor=white, alignment=TA_RIGHT)
    invoice_tag = ParagraphStyle('CorpInvoice', parent=N, fontName='Helvetica-Bold', fontSize=12, leading=14, textColor=navy, alignment=TA_RIGHT)
    label = ParagraphStyle('CorpLabel', parent=N, fontName='Helvetica-Bold', fontSize=7, leading=9, textColor=muted)
    value = ParagraphStyle('CorpValue', parent=N, fontName='Helvetica', fontSize=9, leading=12, textColor=colors.HexColor('#172B4D'))
    cell = ParagraphStyle('CorpCell', parent=N, fontName='Helvetica-Bold', fontSize=9, leading=11, textColor=colors.HexColor('#243447'), alignment=TA_LEFT)
    cell_small = ParagraphStyle('CorpCellSmall', parent=cell, fontSize=9, leading=11, alignment=TA_LEFT)
    cell_center = ParagraphStyle('CorpCellCenter', parent=cell, fontSize=9, leading=11, alignment=TA_CENTER)
    header = ParagraphStyle('CorpTableHeader', parent=N, fontName='Helvetica-Bold', fontSize=10, leading=12, textColor=white, alignment=TA_CENTER)
    header_left = ParagraphStyle('CorpTableHeaderLeft', parent=header, alignment=TA_LEFT)
    total_label = ParagraphStyle('CorpTotalLabel', parent=N, fontName='Helvetica-Bold', fontSize=9, leading=11, textColor=white)
    total_value = ParagraphStyle('CorpTotalValue', parent=N, fontName='Helvetica-Bold', fontSize=15, leading=18, textColor=white, alignment=TA_RIGHT)
    foot = ParagraphStyle('CorpFoot', parent=N, fontName='Helvetica', fontSize=7, leading=9, textColor=muted)

    def para(v, style=cell):
        return Paragraph(escape(str(v if v is not None else '')).replace('\n', '<br/>'), style)

    def money(v):
        return f'{float(v or 0):,.2f}'

    def qty(v):
        return f'{float(v or 0):,.2f}'.rstrip('0').rstrip('.')

    if show_header is None:

        show_header = get_show_invoice_header_setting()

    story = []

    if show_header:

        brand_header = Table([[Paragraph(biz['name'].upper(), company), Paragraph('PHONE  ' + biz['phone'], phone)]],

                             colWidths=[125 * mm, 59 * mm], rowHeights=[19 * mm])

        brand_header.setStyle(TableStyle([

            ('BACKGROUND', (0, 0), (-1, -1), navy), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),

            ('LEFTPADDING', (0, 0), (-1, -1), 11), ('RIGHTPADDING', (0, 0), (-1, -1), 11),

            ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)

        ]))

        story += [brand_header, Spacer(1, 4 * mm)]

    title_style = ParagraphStyle('CorpTitle', parent=N, fontName='Helvetica-Bold', fontSize=13, leading=16, textColor=navy)
    cancelled_tag = ParagraphStyle('CorpCancelled', parent=invoice_tag, textColor=colors.HexColor('#B91C1C'))
    inv_status_tag = Paragraph('CANCELLED', cancelled_tag) if b.get('status') == 'cancelled' else Paragraph('ORIGINAL', invoice_tag)
    title_row = Table([[Paragraph('SALES INVOICE', title_style), inv_status_tag]],
                      colWidths=[150 * mm, 34 * mm])
    title_row.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LINEBELOW', (0, 0), (-1, -1), 1, blue),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5)
    ]))
    story += [title_row, Spacer(1, 3 * mm)]

    meta_data = [
        [Paragraph('INVOICE NUMBER', label), Paragraph('INVOICE DATE', label),
         Paragraph('CUSTOMER NAME', label), Paragraph('CUSTOMER ADDRESS', label)],
        [para(b['bill_no'], value), para(b['bill_date'], value),
         para(b.get('customer') or '—', value), para(b.get('address') or '—', value)]
    ]
    meta = Table(meta_data, colWidths=[36 * mm, 30 * mm, 52 * mm, 66 * mm])
    meta.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), pale), ('BOX', (0, 0), (-1, -1), .65, line),
        ('INNERGRID', (0, 0), (-1, -1), .35, line), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, 0), 6), ('BOTTOMPADDING', (0, 0), (-1, 0), 2),
        ('TOPPADDING', (0, 1), (-1, 1), 3), ('BOTTOMPADDING', (0, 1), (-1, 1), 7)
    ]))
    story += [meta, Spacer(1, 5 * mm)]

    show_urdu = get_show_urdu_setting()
    headers = [
        Paragraph('#', header_left),
        Paragraph('BRAND', header_left),
        Paragraph('SKU / DESCRIPTION', header_left),
        Paragraph('CARTON PRICE', header),
        Paragraph('UNIT PRICE', header),
        Paragraph('CTN QTY', header),
        Paragraph('UNIT QTY', header),
        Paragraph('AMOUNT (Rs.)', header),
    ]
    data_rows = [headers]
    for x in lines:
        data_rows.append([
            para(x['sr_no'], cell_small),
            para(x.get('brand') or '', cell_small),
            para(x.get('sku') or '', cell),
            para(money(x.get('carton_price')) if float(x.get('ctn_qty') or 0) > 0 else '', cell_center),
            para(money(x.get('unit_price')) if float(x.get('unit_qty') or 0) > 0 else '', cell_center),
            para(qty(x.get('ctn_qty')) if float(x.get('ctn_qty') or 0) > 0 else '', cell_center),
            para(qty(x.get('unit_qty')) if float(x.get('unit_qty') or 0) > 0 else '', cell_center),
            para(money(x.get('amount')), cell_center)
        ])
    widths = [8 * mm, 24 * mm, 50 * mm, 20 * mm, 20 * mm, 17 * mm, 17 * mm, 28 * mm]
    items = Table(data_rows, colWidths=widths, repeatRows=1)
    items.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), navy),
        ('BOX', (0, 0), (-1, -1), .65, line),
        ('INNERGRID', (0, 0), (-1, -1), .35, line),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [white, colors.HexColor('#F7F9FC')]),
        ('ALIGN', (0, 0), (2, -1), 'LEFT'),
        ('ALIGN', (3, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, 0), 9), ('BOTTOMPADDING', (0, 0), (-1, 0), 9),
        ('TOPPADDING', (0, 1), (-1, -1), 7), ('BOTTOMPADDING', (0, 1), (-1, -1), 7)
    ]))
    story += [items, Spacer(1, 5 * mm)]

    total = Table([[Paragraph('GRAND TOTAL', total_label), Paragraph('Rs. ' + money(b['grand_total']), total_value)]],
                  colWidths=[58 * mm, 55 * mm], hAlign='RIGHT')
    total.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), navy), ('BOX', (0, 0), (-1, -1), .8, navy),
        ('LINEBEFORE', (1, 0), (1, 0), .5, colors.HexColor('#66809B')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10), ('TOPPADDING', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10)
    ]))
    story.append(KeepTogether([total, Spacer(1, 6 * mm)]))

    if show_urdu:
        note = urdu_note_table(URDU_NOTE, 184 * mm, colors.HexColor('#243447'), pale, line)
        if note is not None:
            story += [note, Spacer(1, 4 * mm)]
    story.append(Paragraph('This is a computer-generated invoice.', foot))
    return b, story

def build_bill_story_legacy(bid: int = None, data: dict = None, show_header: bool = None):
    """
    Exact 1:1 replica of MENUAL BILLER.xlsm (Invoice sheet):
    - Classical centered letterhead with divider rule
    - Underlined metadata fields (Bill No, Date, Name, Address)
    - 2-Tier Header: Sr, Brand, Sku Description, Price (CTN/UNIT), Qty (CTN/UNIT), Amount
    - 0.5pt solid black cell grid borders (Excel border format)
    - Centered Grand Total box (Cols 3..6 merged)
    - Boxed 20pt Jameel Noori Nastaleeq Urdu recovery notice from Row 36
    """
    if data is None:
        data = bill_detail(bid)
    b = data['bill']
    lines = data['lines']
    biz = get_business_profile()

    styles = getSampleStyleSheet()
    N = styles['Normal']

    black = colors.black
    line_border = colors.black

    title_style = ParagraphStyle('LegTitle', parent=N, fontName='Helvetica-Bold', fontSize=18, leading=22, alignment=TA_CENTER)
    subtitle_style = ParagraphStyle('LegSub', parent=N, fontName='Helvetica', fontSize=10, leading=13, alignment=TA_CENTER)
    phone_style = ParagraphStyle('LegPhone', parent=N, fontName='Helvetica-Bold', fontSize=9.5, leading=12, alignment=TA_CENTER)

    label_bold = ParagraphStyle('LegLbl', parent=N, fontName='Helvetica-Bold', fontSize=9.5, leading=12)
    val_normal = ParagraphStyle('LegVal', parent=N, fontName='Helvetica', fontSize=9.5, leading=12)

    hdr_cell = ParagraphStyle('LegHdr', parent=N, fontName='Helvetica-Bold', fontSize=9, leading=11, alignment=TA_CENTER)
    hdr_left = ParagraphStyle('LegHdrL', parent=hdr_cell, alignment=TA_LEFT)

    cell_text = ParagraphStyle('LegText', parent=N, fontName='Helvetica', fontSize=8.5, leading=10.5, alignment=TA_LEFT)
    cell_bold = ParagraphStyle('LegTextB', parent=N, fontName='Helvetica-Bold', fontSize=8.5, leading=10.5, alignment=TA_LEFT)
    cell_center = ParagraphStyle('LegCenter', parent=cell_text, alignment=TA_CENTER)
    cell_right = ParagraphStyle('LegRight', parent=cell_text, alignment=TA_RIGHT)

    def para(v, st=cell_text):
        return Paragraph(escape(str(v if v is not None else '')).replace('\n', '<br/>'), st)

    def money(v):
        return f'{float(v or 0):,.2f}'

    def qty(v):
        return f'{float(v or 0):,.2f}'.rstrip('0').rstrip('.')

    if show_header is None:

        show_header = get_show_invoice_header_setting()

    story = []



    # 1. Excel Classic Letterhead (optional via Business & Printing setting)

    leg_rows = []

    if show_header:

        leg_rows = [

            [Paragraph(biz['name'].upper(), title_style)],

            [Paragraph(f"{biz['subtitle']} • {biz['address']}", subtitle_style)],

            [Paragraph(f"Phone: {biz['phone']}", phone_style)]

        ]

    if b.get('status') == 'cancelled':

        canc_st = ParagraphStyle('LegCancelled', parent=N, fontName='Helvetica-Bold', fontSize=12, leading=15, textColor=colors.HexColor('#B91C1C'), alignment=TA_CENTER)

        leg_rows.append([Paragraph('*** CANCELLED INVOICE ***', canc_st)])

    if leg_rows:

        header_table = Table(leg_rows, colWidths=[184 * mm])

        header_table.setStyle(TableStyle([

            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),

            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),

            ('TOPPADDING', (0, 0), (-1, -1), 1),

            ('LINEBELOW', (0, -1), (-1, -1), 1.2, black)

        ]))

        story += [header_table, Spacer(1, 3.5 * mm)]

    # 2. Excel Underlined Metadata Fields (Rows 6-10 in MENUAL BILLER.xlsm)
    meta_table = Table([
        [Paragraph('<b>Bill No.:</b> ' + str(b['bill_no']), label_bold), Paragraph('<b>Date:</b> ' + str(b['bill_date']), label_bold)],
        [Paragraph('<b>Name:</b> ' + (b.get('customer') or 'Cash Customer'), label_bold), ''],
        [Paragraph('<b>Address:</b> ' + (b.get('address') or '—'), val_normal), '']
    ], colWidths=[114 * mm, 70 * mm])
    meta_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('SPAN', (0, 1), (1, 1)),
        ('SPAN', (0, 2), (1, 2)),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LINEBELOW', (0, 0), (0, 0), 0.5, colors.HexColor('#64748B')),
        ('LINEBELOW', (1, 0), (1, 0), 0.5, colors.HexColor('#64748B')),
        ('LINEBELOW', (0, 1), (1, 1), 0.5, colors.HexColor('#64748B')),
        ('LINEBELOW', (0, 2), (1, 2), 0.5, colors.HexColor('#64748B'))
    ]))
    story += [meta_table, Spacer(1, 4 * mm)]

    # 3. 2-Tier Header Table (Exact replication of Rows 12-13 of MENUAL BILLER.xlsm)
    widths = [8 * mm, 24 * mm, 50 * mm, 20 * mm, 20 * mm, 17 * mm, 17 * mm, 28 * mm]
    show_urdu = get_show_urdu_setting()
    hdr1 = [
        Paragraph('Sr', hdr_cell),
        Paragraph('Brand', hdr_left),
        Paragraph('Sku Description', hdr_left),
        Paragraph('Price', hdr_cell),
        '',
        Paragraph('Qty', hdr_cell),
        '',
        Paragraph('Amount', hdr_cell)
    ]
    hdr2 = [
        '', '', '',
        Paragraph('CTN', hdr_cell),
        Paragraph('UNIT', hdr_cell),
        Paragraph('CTN', hdr_cell),
        Paragraph('UNIT', hdr_cell),
        ''
    ]
    data_rows = [hdr1, hdr2]

    for x in lines:
        data_rows.append([
            para(x['sr_no'], cell_center),
            para(x.get('brand') or '', cell_text),
            para(x.get('sku') or '', cell_bold),
            para(money(x.get('carton_price')) if float(x.get('ctn_qty') or 0) > 0 else '', cell_center),
            para(money(x.get('unit_price')) if float(x.get('unit_qty') or 0) > 0 else '', cell_center),
            para(qty(x.get('ctn_qty')) if float(x.get('ctn_qty') or 0) > 0 else '', cell_center),
            para(qty(x.get('unit_qty')) if float(x.get('unit_qty') or 0) > 0 else '', cell_center),
            para(money(x.get('amount')), cell_right)
        ])

    total_lbl = ParagraphStyle('LegTotLbl', parent=N, fontName='Helvetica-Bold', fontSize=11, leading=13, alignment=TA_CENTER)
    total_val = ParagraphStyle('LegTotVal', parent=N, fontName='Helvetica-Bold', fontSize=12.5, leading=15, alignment=TA_RIGHT)
    total_idx = len(data_rows)
    data_rows.append([
        '', '', '',
        Paragraph('Grand Total', total_lbl),
        '', '', '',
        Paragraph('Rs. ' + money(b['grand_total']), total_val)
    ])

    t_style = [
        ('SPAN', (0, 0), (0, 1)),
        ('SPAN', (1, 0), (1, 1)),
        ('SPAN', (2, 0), (2, 1)),
        ('SPAN', (3, 0), (4, 0)),
        ('SPAN', (5, 0), (6, 0)),
        ('SPAN', (7, 0), (7, 1)),

        # Grand Total span (Cols 3..6 merged like Excel D34:G35)
        ('SPAN', (3, total_idx), (6, total_idx)),

        # Solid black cell borders (Excel table grid style)
        ('BOX', (0, 0), (-1, -1), 1.0, black),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, black),

        ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#F1F5F9')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, 1), 4),
        ('TOPPADDING', (0, 2), (-1, total_idx - 1), 3.5),
        ('BOTTOMPADDING', (0, 2), (-1, total_idx - 1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),

        ('BACKGROUND', (3, total_idx), (-1, total_idx), colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, total_idx), (-1, total_idx), 6),
        ('BOTTOMPADDING', (0, total_idx), (-1, total_idx), 6),
    ]

    items_table = Table(data_rows, colWidths=widths, repeatRows=2)
    items_table.setStyle(TableStyle(t_style))
    story += [items_table, Spacer(1, 5 * mm)]

    # 4. Boxed Urdu Recovery Notice (exact replica from Row 36 in MENUAL BILLER.xlsm)
    if show_urdu:
        note = urdu_note_table(URDU_NOTE, 184 * mm, colors.HexColor('#000000'), colors.HexColor('#FFFFFF'), black)
        if note is not None:
            story += [note, Spacer(1, 3 * mm)]

    return b, story

def build_bill_story_hybrid(bid: int = None, data: dict = None, show_header: bool = None):
    """
    Hybrid Executive Template:
    - Best-of-both-worlds blend of Legacy 2-Tier split Qty/Price with Modern Corporate styling
    - Deep slate/navy brand banner with commercial invoice badge
    - Modern 3-column metadata card
    - 2-Tier Header with white-on-navy headers and subtle slate grid lines
    - Item & quantity summary banner (Cartons & Units totals)
    - Modern Grand Total block and styled Urdu recovery disclaimer card
    """
    if data is None:
        data = bill_detail(bid)
    b = data['bill']
    lines = data['lines']
    biz = get_business_profile()

    navy = colors.HexColor('#0F172A')
    navy_sub = colors.HexColor('#1E293B')
    blue_accent = colors.HexColor('#2563EB')
    slate_border = colors.HexColor('#CBD5E1')
    bg_light = colors.HexColor('#F8FAFC')
    text_dark = colors.HexColor('#1E293B')
    white = colors.white

    styles = getSampleStyleSheet()
    N = styles['Normal']

    co_title = ParagraphStyle('HybCo', parent=N, fontName='Helvetica-Bold', fontSize=18, leading=21, textColor=white)
    co_sub = ParagraphStyle('HybSub', parent=N, fontName='Helvetica', fontSize=8.5, leading=11, textColor=colors.HexColor('#94A3B8'))
    badge_style = ParagraphStyle('HybBadge', parent=N, fontName='Helvetica-Bold', fontSize=10, leading=12, textColor=white, alignment=TA_RIGHT)

    meta_lbl = ParagraphStyle('HybLbl', parent=N, fontName='Helvetica-Bold', fontSize=7.5, leading=9, textColor=colors.HexColor('#64748B'))
    meta_val = ParagraphStyle('HybVal', parent=N, fontName='Helvetica-Bold', fontSize=9.5, leading=12, textColor=text_dark)

    hdr_cell = ParagraphStyle('HybHdr', parent=N, fontName='Helvetica-Bold', fontSize=8.5, leading=10, textColor=white, alignment=TA_CENTER)
    hdr_left = ParagraphStyle('HybHdrL', parent=hdr_cell, alignment=TA_LEFT)

    cell_text = ParagraphStyle('HybText', parent=N, fontName='Helvetica', fontSize=8.5, leading=11, textColor=text_dark, alignment=TA_LEFT)
    cell_bold = ParagraphStyle('HybTextB', parent=cell_text, fontName='Helvetica-Bold')
    cell_center = ParagraphStyle('HybCenter', parent=cell_text, alignment=TA_CENTER)
    cell_right = ParagraphStyle('HybRight', parent=cell_text, alignment=TA_RIGHT)

    def para(v, st=cell_text):
        return Paragraph(escape(str(v if v is not None else '')).replace('\n', '<br/>'), st)

    def money(v):
        return f'{float(v or 0):,.2f}'

    def qty(v):
        return f'{float(v or 0):,.2f}'.rstrip('0').rstrip('.')

    if show_header is None:

        show_header = get_show_invoice_header_setting()

    story = []



    # 1. Header Card (with optional company letterhead)

    if show_header:

        hyb_badge_html = (

            f"<b><font color='#f87171'>CANCELLED</font></b><br/><font color='#fecaca' size='9'>{b['bill_no']}</font>"

            if b.get('status') == 'cancelled'

            else f"<b>COMMERCIAL INVOICE</b><br/><font color='#38bdf8' size='9'>{b['bill_no']}</font>"

        )

        brand_table = Table([

            [

                Paragraph(f"<b>{biz['name'].upper()}</b><br/><font color='#94a3b8' size='8'>{biz['subtitle']} • {biz['address']} • Phone: {biz['phone']}</font>", co_title),

                Paragraph(hyb_badge_html, badge_style)

            ]

        ], colWidths=[126 * mm, 58 * mm])

        brand_table.setStyle(TableStyle([

            ('BACKGROUND', (0, 0), (-1, -1), navy),

            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),

            ('LEFTPADDING', (0, 0), (-1, -1), 10),

            ('RIGHTPADDING', (0, 0), (-1, -1), 10),

            ('TOPPADDING', (0, 0), (-1, -1), 7),

            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),

            ('LINEBELOW', (0, 0), (-1, -1), 2, blue_accent)

        ]))

        story += [brand_table, Spacer(1, 3.5 * mm)]

    else:

        plain_title_st = ParagraphStyle('HybPlainTitle', parent=N, fontName='Helvetica-Bold', fontSize=12, leading=15, textColor=navy)

        plain_bill_st = ParagraphStyle('HybPlainBill', parent=N, fontName='Helvetica-Bold', fontSize=10.5, leading=14, textColor=colors.HexColor('#B91C1C') if b.get('status') == 'cancelled' else blue_accent, alignment=TA_RIGHT)

        left_txt = "<font color='#B91C1C'>CANCELLED INVOICE</font>" if b.get('status') == 'cancelled' else "COMMERCIAL INVOICE"

        plain_bar = Table([[Paragraph(left_txt, plain_title_st), Paragraph(escape(str(b['bill_no'])), plain_bill_st)]], colWidths=[126 * mm, 58 * mm])

        plain_bar.setStyle(TableStyle([

            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),

            ('LINEBELOW', (0, 0), (-1, -1), 1.2, blue_accent),

            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),

        ]))

        story += [plain_bar, Spacer(1, 3.5 * mm)]

    # 2. Modern Metadata Grid
    meta_table = Table([
        [Paragraph('CUSTOMER / BUYER', meta_lbl), Paragraph('DELIVERY / ADDRESS', meta_lbl), Paragraph('BILL DATE', meta_lbl)],
        [para(b.get('customer') or 'Cash Customer', meta_val), para(b.get('address') or '—', meta_val), para(b['bill_date'], meta_val)]
    ], colWidths=[80 * mm, 68 * mm, 36 * mm])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), bg_light),
        ('BOX', (0, 0), (-1, -1), 0.65, slate_border),
        ('INNERGRID', (0, 0), (-1, -1), 0.35, slate_border),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, 0), 5),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 2),
        ('TOPPADDING', (0, 1), (-1, 1), 2),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 5),
    ]))
    story += [meta_table, Spacer(1, 4 * mm)]

    # 3. 2-Tier Header + Clean Items Table
    widths = [8 * mm, 24 * mm, 50 * mm, 20 * mm, 20 * mm, 17 * mm, 17 * mm, 28 * mm]
    show_urdu = get_show_urdu_setting()
    hdr1 = [
        Paragraph('#', hdr_cell),
        Paragraph('BRAND', hdr_left),
        Paragraph('DESCRIPTION / SKU', hdr_left),
        Paragraph('PRICE (PKR)', hdr_cell),
        '',
        Paragraph('QUANTITY', hdr_cell),
        '',
        Paragraph('TOTAL (Rs.)', hdr_cell)
    ]
    hdr2 = [
        '', '', '',
        Paragraph('CTN', hdr_cell),
        Paragraph('UNIT', hdr_cell),
        Paragraph('CTN', hdr_cell),
        Paragraph('UNIT', hdr_cell),
        ''
    ]
    data_rows = [hdr1, hdr2]

    total_ctn = 0.0
    total_units = 0.0
    for x in lines:
        cq = float(x.get('ctn_qty') or 0)
        uq = float(x.get('unit_qty') or 0)
        total_ctn += cq
        total_units += uq
        data_rows.append([
            para(x['sr_no'], cell_center),
            para(x.get('brand') or '', cell_text),
            para(x.get('sku') or '', cell_bold),
            para(money(x.get('carton_price')) if cq > 0 else '', cell_center),
            para(money(x.get('unit_price')) if uq > 0 else '', cell_center),
            para(qty(cq) if cq > 0 else '', cell_center),
            para(qty(uq) if uq > 0 else '', cell_center),
            para(money(x.get('amount')), cell_right)
        ])

    summary_lbl = ParagraphStyle('HybSum', parent=N, fontName='Helvetica-Bold', fontSize=8, leading=10, textColor=colors.HexColor('#475569'), alignment=TA_LEFT)
    tot_lbl = ParagraphStyle('HybTotLbl', parent=N, fontName='Helvetica-Bold', fontSize=9.5, leading=12, textColor=white, alignment=TA_CENTER)
    tot_val = ParagraphStyle('HybTotVal', parent=N, fontName='Helvetica-Bold', fontSize=13, leading=16, textColor=white, alignment=TA_RIGHT)

    total_idx = len(data_rows)
    data_rows.append([
        Paragraph(f"<b>Summary:</b> {len(lines)} items • {qty(total_ctn)} Cartons • {qty(total_units)} Units", summary_lbl),
        '', '',
        Paragraph('GRAND TOTAL', tot_lbl),
        '', '', '',
        Paragraph('Rs. ' + money(b['grand_total']), tot_val)
    ])

    t_style = [
        ('SPAN', (0, 0), (0, 1)),
        ('SPAN', (1, 0), (1, 1)),
        ('SPAN', (2, 0), (2, 1)),
        ('SPAN', (3, 0), (4, 0)),
        ('SPAN', (5, 0), (6, 0)),
        ('SPAN', (7, 0), (7, 1)),

        # Total row spans
        ('SPAN', (0, total_idx), (2, total_idx)),
        ('SPAN', (3, total_idx), (6, total_idx)),

        ('BACKGROUND', (0, 0), (-1, 0), navy),
        ('BACKGROUND', (0, 1), (-1, 1), navy_sub),
        ('BOX', (0, 0), (-1, -1), 0.7, slate_border),
        ('INNERGRID', (0, 0), (-1, total_idx - 1), 0.35, slate_border),
        ('ROWBACKGROUNDS', (0, 2), (-1, total_idx - 1), [white, bg_light]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, 1), 4),
        ('TOPPADDING', (0, 2), (-1, total_idx - 1), 4),
        ('BOTTOMPADDING', (0, 2), (-1, total_idx - 1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),

        # Total bar styling
        ('BACKGROUND', (0, total_idx), (2, total_idx), colors.HexColor('#F1F5F9')),
        ('BACKGROUND', (3, total_idx), (-1, total_idx), navy),
        ('TOPPADDING', (0, total_idx), (-1, total_idx), 7),
        ('BOTTOMPADDING', (0, total_idx), (-1, total_idx), 7),
    ]

    items_table = Table(data_rows, colWidths=widths, repeatRows=2)
    items_table.setStyle(TableStyle(t_style))
    story += [items_table, Spacer(1, 5 * mm)]

    # 4. Urdu Recovery Disclaimer Box
    if show_urdu:
        note = urdu_note_table(URDU_NOTE, 184 * mm, text_dark, bg_light, slate_border)
        if note is not None:
            story += [note, Spacer(1, 3 * mm)]

    return b, story

def build_bill_story(bid: int = None, template_override: str = None, data: dict = None, roll_mm: float = None, show_urdu: bool = None, show_header: bool = None):

    if show_header is None:

        show_header = get_show_invoice_header_setting()

    template = template_override or get_saved_invoice_template()

    if template == 'legacy':

        return build_bill_story_legacy(bid, data=data, show_header=show_header)

    elif template == 'hybrid':

        return build_bill_story_hybrid(bid, data=data, show_header=show_header)

    elif template == 'thermal':

        return build_bill_story_thermal(bid, data=data, show_urdu=show_urdu, roll_mm=roll_mm, show_header=show_header)

    else:

        return build_bill_story_modern(bid, data=data, show_header=show_header)

def get_or_generate_bill_pdf(bid: int, template_override: str = None) -> str:
    c = conn()
    bill = c.execute('SELECT bill_no, bill_date FROM bills WHERE id = ?', (bid,)).fetchone()
    c.close()
    if not bill:
        raise HTTPException(404, 'Bill not found')
    bill_no = bill['bill_no']
    bill_date = (bill['bill_date'] or datetime.date.today().isoformat())[:10]
    folder = os.path.join(INVOICES_DIR, bill_date)
    os.makedirs(folder, exist_ok=True)
    template = template_override or get_saved_invoice_template()
    pdf_path = os.path.join(folder, f"{bill_no}_{template}.pdf") if template != 'modern' else os.path.join(folder, f"{bill_no}.pdf")
    
    # Always regenerate with chosen template (safe fallback if open in PDF viewer)
    b, story = build_bill_story(bid, template_override=template)
    pdf_bytes = make_pdf([story], bill_no, template=template)
    try:
        with open(pdf_path, 'wb') as f:
            f.write(pdf_bytes)
        return pdf_path
    except PermissionError:
        ts_sfx = datetime.datetime.now().strftime('%H%M%S')
        alt_name = f"{bill_no}_{template}_{ts_sfx}.pdf" if template != 'modern' else f"{bill_no}_{ts_sfx}.pdf"
        alt_path = os.path.join(folder, alt_name)
        with open(alt_path, 'wb') as f:
            f.write(pdf_bytes)
        return alt_path

@app.get('/api/settings/invoice-template-preview')

def preview_invoice_template(template: str = 'modern', show_urdu: bool = None, show_header: bool = None, roll_mm: float = None, top_margin_mm: float = None):

    if show_urdu is None:

        show_urdu = get_show_urdu_setting()

    if show_header is None:

        show_header = get_show_invoice_header_setting()
    sample_data = {
        'bill': {
            'id': 0,
            'bill_no': 'INV-PREVIEW-001',
            'bill_date': datetime.date.today().strftime('%Y-%m-%d'),
            'customer': 'Haji Muhammad Aslam & Sons (Sample)',
            'address': 'Main Bazar, Kotli Road, Gujrat',
            'company': 'Lipton Tea',
            'section': 'S-01 MAIN BAZAR',
            'order_booker': 'Ali Raza',
            'cust_code': 'C10042',
            'status': 'pending',
            'grand_total': 34500.0
        },
        'lines': [
            {'sr_no': 1, 'brand': 'DALDA', 'sku': 'VT.GHEE 16x500g POUCH', 'carton_price': 4500.0, 'unit_price': 281.25, 'ctn_qty': 3, 'unit_qty': 0, 'amount': 13500.0},
            {'sr_no': 2, 'brand': 'TULLO', 'sku': 'BANASPATI 5L CAN', 'carton_price': 3200.0, 'unit_price': 640.0, 'ctn_qty': 2, 'unit_qty': 1, 'amount': 7040.0},
            {'sr_no': 3, 'brand': 'LIPTON', 'sku': 'YELLOW LABEL 400g', 'carton_price': 6800.0, 'unit_price': 340.0, 'ctn_qty': 1, 'unit_qty': 0, 'amount': 6800.0},
            {'sr_no': 4, 'brand': 'TAPAL', 'sku': 'DANEDAR 190g POUCH', 'carton_price': 4200.0, 'unit_price': 210.0, 'ctn_qty': 1, 'unit_qty': 2, 'amount': 4620.0},
            {'sr_no': 5, 'brand': 'LUX', 'sku': 'BEAUTY SOAP 140g x 3', 'carton_price': 2540.0, 'unit_price': 127.0, 'ctn_qty': 1, 'unit_qty': 0, 'amount': 2540.0}
        ]
    }
    b, story = build_bill_story(template_override=template, data=sample_data, roll_mm=roll_mm, show_urdu=show_urdu, show_header=show_header)
    pdf_bytes = make_pdf([story], f"Sample_Invoice_{template.title()}", template=template, roll_mm=roll_mm, top_margin_mm=top_margin_mm)
    roll_tag = f"_{int(round(roll_mm))}mm" if (template == 'thermal' and roll_mm is not None) else ""
    preview_file = os.path.join(EXPORTS_DIR, f"Sample_Invoice_{template.title()}{roll_tag}.pdf")
    try:
        with open(preview_file, 'wb') as f:
            f.write(pdf_bytes)
    except PermissionError:
        ts_sfx = datetime.datetime.now().strftime('%H%M%S')
        preview_file = os.path.join(EXPORTS_DIR, f"Sample_Invoice_{template.title()}{roll_tag}_{ts_sfx}.pdf")
        with open(preview_file, 'wb') as f:
            f.write(pdf_bytes)
    try:
        os.startfile(os.path.normpath(preview_file))
    except Exception:
        pass
    return {'ok': True, 'template': template, 'roll_mm': roll_mm, 'top_margin_mm': top_margin_mm, 'file_path': preview_file}

@app.post('/api/bills/{bid}/open-pdf')
def open_bill_pdf_native(bid: int):
    pdf_path = get_or_generate_bill_pdf(bid)
    try:
        os.startfile(os.path.normpath(pdf_path))
        return {'success': True, 'path': pdf_path}
    except Exception as e:
        raise HTTPException(500, f'Could not open PDF: {str(e)}')

@app.get('/api/bills/{bid}/pdf')
def bill_pdf(bid: int):
    pdf_path = get_or_generate_bill_pdf(bid)
    with open(pdf_path, 'rb') as f:
        pdf_data = f.read()
    c = conn()
    row = c.execute('SELECT bill_no FROM bills WHERE id=?', (bid,)).fetchone()
    c.close()
    fname = row['bill_no'] if row else f'bill_{bid}'
    return Response(pdf_data, media_type='application/pdf',
                    headers={'Content-Disposition': f'attachment; filename="{fname}.pdf"'})


# ---------------------------------------------------------------- DASHBOARD API
_DASH_DETECT_CACHE = {'ts': 0.0, 'items': []}

def _get_cached_detected_archives(ttl_seconds: float = 45.0):
    now = time.time()
    if (now - _DASH_DETECT_CACHE['ts']) > ttl_seconds:
        try:
            _DASH_DETECT_CACHE['items'] = rec.detect_incoming_archives()
        except Exception:
            _DASH_DETECT_CACHE['items'] = []
        _DASH_DETECT_CACHE['ts'] = now
    return _DASH_DETECT_CACHE['items']

@app.get('/api/dashboard')
def get_dashboard(period: str = 'month'):
    today = datetime.date.today()
    period = (period or 'month').lower()
    
    start_date = ''
    end_date = today.isoformat()
    period_title = 'This Month'
    
    if period == 'today':
        start_date = today.isoformat()
        period_title = "Today"
    elif period == 'week':
        # Start of current week (Monday)
        start_date = (today - datetime.timedelta(days=today.weekday())).isoformat()
        period_title = "This Week"
    elif period == 'month':
        # 1st of current month
        start_date = today.replace(day=1).isoformat()
        period_title = "This Month"
    else:
        period = 'all'
        period_title = "All-Time"
        
    c = conn()
    
    if period != 'all':
        where = " WHERE COALESCE(status,'delivered')<>'cancelled' AND substr(bill_date,1,10) >= ? AND substr(bill_date,1,10) <= ?"
        args = [start_date, end_date]
        sales_row = c.execute("SELECT COUNT(*) AS total_bills, COALESCE(SUM(grand_total), 0) AS total_sales FROM bills" + where, args).fetchone()
        cust_active_count = c.execute("SELECT COUNT(DISTINCT customer) FROM bills" + where + " AND TRIM(customer) != ''", args).fetchone()[0]
        top_cust_rows = c.execute("""
            SELECT COALESCE(NULLIF(TRIM(customer), ''), 'Cash Customer') AS name,
                   MAX(address) AS address,
                   '' AS phone,
                   COUNT(*) AS total_bills,
                   ROUND(SUM(grand_total), 2) AS total_spent
            FROM bills
            """ + where + """
            GROUP BY TRIM(customer)
            ORDER BY total_spent DESC
            LIMIT 5
        """, args).fetchall()
        top_customers = [dict(r) for r in top_cust_rows]
    else:
        sales_row = c.execute("SELECT COUNT(*) AS total_bills, COALESCE(SUM(grand_total), 0) AS total_sales FROM bills WHERE COALESCE(status,'delivered')<>'cancelled'").fetchone()
        cust_active_count = c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        top_customers = [dict(r) for r in c.execute("SELECT id, name, address, phone, total_bills, total_spent, last_bill_date FROM customers ORDER BY total_spent DESC LIMIT 5").fetchall()]

    prod_count = c.execute("SELECT COUNT(*) FROM products WHERE active=1").fetchone()[0]
    total_registered_cust = c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]

    # Recent bills ALWAYS ordered strictly by ID DESC so newly created bills appear at the very top!
    recent_bills = [dict(r) for r in c.execute("SELECT id, bill_no, bill_date, customer, address, grand_total, COALESCE(status,'delivered') AS status FROM bills ORDER BY id DESC LIMIT 10").fetchall()]

    # Enriched Analytics (14-day trend, MoM delta, pending alert, bookers)
    m0 = today.replace(day=1)
    pm_end = m0 - datetime.timedelta(days=1)
    pm0 = pm_end.replace(day=1)
    pm_to = min(pm_end, pm0 + datetime.timedelta(days=today.day - 1))
    d14 = today - datetime.timedelta(days=13)

    def _tot(a, b):
        r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(grand_total),0) s FROM bills WHERE status<>'cancelled' "
                      "AND substr(bill_date,1,10) BETWEEN ? AND ?", (a, b)).fetchone()
        return {'bills': r['n'], 'sales': round(r['s'], 2)}

    pend_detail = c.execute("SELECT COUNT(*) n, COALESCE(SUM(grand_total),0) s, MIN(substr(bill_date,1,10)) oldest FROM bills WHERE status='pending'").fetchone()
    by_day = {r['d']: round(r['s'], 2) for r in c.execute(
        "SELECT substr(bill_date,1,10) d, SUM(grand_total) s FROM bills WHERE status<>'cancelled' AND substr(bill_date,1,10)>=? GROUP BY 1", (d14.isoformat(),))}
    days = [{'date': (d14 + datetime.timedelta(days=i)).isoformat(),
             'sales': by_day.get((d14 + datetime.timedelta(days=i)).isoformat(), 0)} for i in range(14)]
    bookers_breakdown = [{'name': r['name'], 'bills': r['n'], 'sales': round(r['s'], 2)} for r in c.execute(
        "SELECT COALESCE(NULLIF(TRIM(order_booker),''), '(No Booker)') name, COUNT(*) n, COALESCE(SUM(grand_total),0) s FROM bills "
        "WHERE status<>'cancelled' AND substr(bill_date,1,10)>=? GROUP BY 1 ORDER BY s DESC, name LIMIT 10", (m0.isoformat(),)).fetchall()]

    today_stat = _tot(today.isoformat(), today.isoformat())
    month_stat = _tot(m0.isoformat(), today.isoformat())
    prev_month_stat = _tot(pm0.isoformat(), pm_to.isoformat())

    c.close()

    try:
        tm = tonnage_data(start=m0.isoformat(), end=today.isoformat())
        tt = tonnage_data(start=today.isoformat(), end=today.isoformat())
        tonnage_summary = {
            'month_kg': tm['total_kg'],
            'month_tons': tm['total_tons'],
            'today_kg': tt['total_kg'],
            'today_tons': tt['total_tons'],
            'no_weight': len(tm['no_weight']),
        }
    except Exception:
        tonnage_summary = None
    bks = list_backups()
    last_backup = bks[0] if bks else None

    detected_archives = _get_cached_detected_archives()
    return {
        'period': period,
        'period_title': period_title,
        'start_date': start_date,
        'end_date': end_date,
        'today': today_stat,
        'month': month_stat,
        'prev_month': prev_month_stat,
        'tonnage': tonnage_summary,
        'last_backup': last_backup,
        'days': days,
        'bookers': bookers_breakdown,
        'pending_detail': {'bills': pend_detail['n'], 'sales': round(pend_detail['s'], 2), 'oldest': pend_detail['oldest'] or ''},
        'metrics': {
            'total_sales': round(sales_row['total_sales'], 2),
            'total_bills': sales_row['total_bills'],
            'total_customers': cust_active_count,
            'registered_customers': total_registered_cust,
            'total_products': prod_count
        },
        'stats': {
            'total_bills': sales_row['total_bills'],
            'total_sales': round(sales_row['total_sales'], 2),
            'active_customers': cust_active_count,
            'pending_bills': pend_detail['n'],
            'total_customers': cust_active_count,
            'registered_customers': total_registered_cust,
            'total_products': prod_count
        },
        'recent_bills': recent_bills,
        'top_customers': top_customers,
        'detected_archives': detected_archives
    }


# ---------------------------------------------------------------- CUSTOMERS API
@app.get('/api/customers')
def get_customers(q: str = '', sort: str = 'spent', limit: int = 50, offset: int = 0):
    where = " WHERE 1=1"
    args = []
    if q:
        where += " AND (name LIKE ? OR address LIKE ? OR phone LIKE ?)"
        args += [f"%{q}%"] * 3
    order = " ORDER BY total_spent DESC" if sort == 'spent' else " ORDER BY last_bill_date DESC, id DESC"
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    c = conn()
    total = c.execute("SELECT COUNT(*) FROM customers" + where, args).fetchone()[0]
    rows = [dict(r) for r in c.execute("SELECT * FROM customers" + where + order + " LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()]
    c.close()
    return JSONResponse(rows, headers={'X-Total-Count': str(total)})

@app.get('/api/customers/suggestions')
def customer_suggestions(q: str = ''):
    c = conn()
    if q:
        rows = c.execute("""
            SELECT id, name, address, phone, total_bills, total_spent 
            FROM customers 
            WHERE name LIKE ? OR address LIKE ? 
            ORDER BY total_bills DESC, total_spent DESC 
            LIMIT 50
        """, (f'%{q}%', f'%{q}%')).fetchall()
    else:
        rows = c.execute("""
            SELECT id, name, address, phone, total_bills, total_spent 
            FROM customers 
            ORDER BY total_bills DESC, total_spent DESC 
            LIMIT 1500
        """).fetchall()
    c.close()
    return [dict(r) for r in rows]

@app.get('/api/customers/{cid}')
def customer_detail(cid: int):
    c = conn()
    cust = c.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
    if not cust:
        c.close()
        raise HTTPException(404, 'Customer not found')
    bills = [dict(b) for b in c.execute("SELECT id, bill_no, bill_date, grand_total, address, COALESCE(status,'delivered') AS status FROM bills WHERE customer = ? COLLATE NOCASE ORDER BY bill_date DESC, id DESC LIMIT 50", (cust['name'],)).fetchall()]
    c.close()
    return {'customer': dict(cust), 'bills': bills}

@app.post('/api/customers')
def add_customer(payload: dict):
    name = str(payload.get('name', '')).strip()
    addr = str(payload.get('address', '')).strip()
    phone = str(payload.get('phone', '')).strip()
    notes = str(payload.get('notes', '')).strip()
    if not name:
        raise HTTPException(400, 'Customer name is required')
    c = conn()
    try:
        cur = c.execute("INSERT INTO customers (name, address, phone, notes) VALUES (?, ?, ?, ?)", (name, addr, phone, notes))
        c.commit()
        cid = cur.lastrowid
    except sqlite3.IntegrityError:
        c.close()
        raise HTTPException(409, 'Customer already exists')
    c.close()
    return {'ok': True, 'id': cid, 'name': name}

@app.put('/api/customers/{cid}')
def update_customer(cid: int, payload: dict):
    name = str(payload.get('name', '')).strip()
    addr = str(payload.get('address', '')).strip()
    phone = str(payload.get('phone', '')).strip()
    notes = str(payload.get('notes', '')).strip()
    if not name:
        raise HTTPException(400, 'Customer name is required')
    c = conn()
    try:
        c.execute("UPDATE customers SET name = ?, address = ?, phone = ?, notes = ? WHERE id = ?", (name, addr, phone, notes, cid))
        c.commit()
    except sqlite3.IntegrityError:
        c.close()
        raise HTTPException(409, 'Another customer with this name already exists')
    c.close()
    return {'ok': True}


# ---------------------------------------------------------------- SETTINGS & BACKUP API
@app.get('/api/settings')
def get_app_settings():
    c = conn()
    rows = c.execute("SELECT key, value FROM app_settings").fetchall()
    settings_dict = {r['key']: r['value'] for r in rows}
    roll_mm, top_mm = get_thermal_roll_settings(c)
    settings_dict['thermal_roll_width_mm'] = str(int(roll_mm) if roll_mm.is_integer() else round(roll_mm, 1))
    settings_dict['thermal_top_margin_mm'] = str(int(top_mm) if top_mm.is_integer() else round(top_mm, 1))
    bills_count = c.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
    cust_count = c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    try:
        outlets_count = c.execute("SELECT COUNT(*) FROM outlets").fetchone()[0]
    except Exception:
        outlets_count = 0
    show_urdu = get_show_urdu_setting(c)
    c.close()
    db_size_mb = round(os.path.getsize(DB) / (1024 * 1024), 2) if os.path.exists(DB) else 0
    rec_cfg = rec.load_config()
    rec_cfg['base_save_dir'] = get_recovery_base_dir()
    return {
        'app_version': APP_VERSION,
        'business': settings_dict,
        'appearance': {
            'theme': settings_dict.get('ui_theme', 'light'),
            'accent': settings_dict.get('ui_accent', 'blue'),
            'density': settings_dict.get('ui_density', 'comfortable'),
            'text_size': settings_dict.get('ui_text_size', 'normal'),
            'navigation_layout': settings_dict.get('ui_navigation_layout', 'flat'),
            'layout_preset': settings_dict.get('ui_layout_preset') or ('compact' if settings_dict.get('ui_density') == 'compact' else ('big' if settings_dict.get('ui_text_size') == 'large' else 'standard')),
        },
        'recovery': rec_cfg,
        'db_path': DB,
        'db_size_mb': db_size_mb,
        'bills_count': bills_count,
        'customers_count': cust_count,
        'outlets_count': outlets_count,
        'show_urdu': show_urdu,
        'show_app_header': str(settings_dict.get('show_app_header', 'true')).strip().lower() in ('true', '1', 'yes', 'on'),

        'show_invoice_header': str(settings_dict.get('show_invoice_header', 'true')).strip().lower() in ('true', '1', 'yes', 'on'),
        'section_as_address_fallback': str(settings_dict.get('section_as_address_fallback', 'true')).strip().lower() in ('true', '1', 'yes', 'on'),
        'thermal_roll_width_mm': roll_mm,
        'thermal_top_margin_mm': top_mm,
        'storage_dir': DOCS_DIR
    }

@app.post('/api/settings')
def save_app_settings(payload: dict):
    payload = payload or {}
    business = dict(payload.get('business', {}) or {})
    recovery = dict(payload.get('recovery', {}) or {})
    retention = dict(payload.get('retention', {}) or {})
    appearance = payload.get('appearance', {}) or {}
    if not isinstance(appearance, dict):
        raise HTTPException(400, 'Appearance settings must be an object.')
    appearance_options = {
        'theme': ('ui_theme', {'system', 'light', 'dark'}),
        'accent': ('ui_accent', {'blue', 'green', 'purple', 'amber'}),
        'density': ('ui_density', {'comfortable', 'compact'}),
        'text_size': ('ui_text_size', {'normal', 'large'}),
        'navigation_layout': ('ui_navigation_layout', {'flat', 'tree'}),
        'layout_preset': ('ui_layout_preset', {'standard', 'big', 'compact', 'focus'}),
    }
    appearance_to_save = {}
    for key, value in appearance.items():
        if key not in appearance_options:
            continue
        db_key, allowed = appearance_options[key]
        value = str(value).strip().lower()
        if value not in allowed:
            raise HTTPException(400, f'Invalid appearance option: {key}.')
        appearance_to_save[db_key] = value
    # Also accept top-level thermal keys cleanly
    for tk in ('thermal_roll_width_mm', 'thermal_top_margin_mm'):
        if tk in payload and tk not in business:
            business[tk] = payload[tk]
    if 'thermal_roll_width_mm' in business:
        clamped_w = _clamp_float(business['thermal_roll_width_mm'], 45.0, 120.0, 80.0)
        business['thermal_roll_width_mm'] = str(int(clamped_w) if clamped_w.is_integer() else round(clamped_w, 1))
    if 'thermal_top_margin_mm' in business:
        clamped_t = _clamp_float(business['thermal_top_margin_mm'], 0.0, 15.0, 0.0)
        business['thermal_top_margin_mm'] = str(int(clamped_t) if clamped_t.is_integer() else round(clamped_t, 1))
    c = conn()
    for k, v in {**business, **retention}.items():
        c.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (k, str(v)))
    for k, v in appearance_to_save.items():
        c.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (k, v))
    c.commit()
    c.close()
    if recovery:
        cur_cfg = rec.load_config()
        cur_cfg.update(recovery)
        rec.save_config(cur_cfg)
    return {'ok': True}

@app.post('/api/settings/backup')
def backup_database():
    import shutil
    timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_file = os.path.join(BACKUPS_DIR, f'manual_biller_backup_{timestamp}.db')
    shutil.copy2(DB, backup_file)
    # Also save to local application backups directory for redundancy
    local_backup_dir = os.path.join(DATA_DIR, 'backups')
    os.makedirs(local_backup_dir, exist_ok=True)
    shutil.copy2(DB, os.path.join(local_backup_dir, f'manual_biller_backup_{timestamp}.db'))
    size_mb = round(os.path.getsize(backup_file) / (1024 * 1024), 2)
    return {'ok': True, 'filename': os.path.basename(backup_file), 'size_mb': size_mb, 'path': backup_file}

@app.post('/api/settings/cleanup-bills')
def cleanup_old_bills(payload: dict):
    months = int(payload.get('months', 3))
    dry_run = bool(payload.get('dry_run', False))
    
    cutoff_date = (datetime.date.today() - datetime.timedelta(days=months * 30)).isoformat()
    c = conn()
    row = c.execute("SELECT COUNT(*) as cnt, COALESCE(SUM(grand_total), 0) as total FROM bills WHERE substr(bill_date,1,10) < ?", (cutoff_date,)).fetchone()
    count = row['cnt']
    total_val = round(row['total'], 2)
    
    if dry_run or count == 0:
        c.close()
        return {
            'success': True,
            'count': count,
            'total_amount': total_val,
            'cutoff_date': cutoff_date,
            'dry_run': dry_run
        }
    
    # 1. Automatic pre-cleanup safety backup
    backup_info = backup_database()
    
    # 2. Delete bill lines and bills (CUSTOMERS ARE NEVER TOUCHED)
    c.execute("DELETE FROM bill_lines WHERE bill_id IN (SELECT id FROM bills WHERE substr(bill_date,1,10) < ?)", (cutoff_date,))
    c.execute("DELETE FROM bills WHERE substr(bill_date,1,10) < ?", (cutoff_date,))
    c.commit()
    
    # 3. Reclaim SQLite space
    c.execute("VACUUM")
    c.close()
    
    return {
        'success': True,
        'deleted_bills': count,
        'total_amount': total_val,
        'cutoff_date': cutoff_date,
        'backup_file': backup_info['filename']
    }


# ---------------------------------------------------------------- SALESMAN RECOVERY API
def pick_file_native(title="Select Section Report Excel or ZIP File", filetypes=None):
    try:
        import subprocess, base64
        ps_code = f"""
[System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms') | Out-Null
$f = New-Object System.Windows.Forms.OpenFileDialog
$f.Title = '{title}'
$f.Filter = 'All Supported Reports (*.xlsx;*.xls;*.zip)|*.xlsx;*.xls;*.zip|Excel Files (*.xlsx;*.xls)|*.xlsx;*.xls|ZIP Archives (*.zip)|*.zip|All Files (*.*)|*.*'
$f.ShowHelp = $false
$res = $f.ShowDialog()
if ($res -eq [System.Windows.Forms.DialogResult]::OK) {{
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $f.FileName
}}
"""
        encoded = base64.b64encode(ps_code.encode('utf-16le')).decode('ascii')
        cmd = ['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded]
        p = subprocess.run(cmd, capture_output=True, text=True, creationflags=0x08000000)
        lines = [line.strip() for line in p.stdout.splitlines() if line.strip() and not line.strip().startswith('#<')]
        if lines and os.path.exists(lines[-1]):
            return lines[-1]
    except Exception as e:
        print(f"[PICK FILE] Native picker fallback: {e}")

    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        if not filetypes:
            filetypes = [
                ("All Supported Reports (*.xlsx, *.zip)", "*.xlsx *.xls *.zip"),
                ("Excel Files (*.xlsx, *.xls)", "*.xlsx *.xls"),
                ("ZIP Archives (*.zip)", "*.zip"),
                ("All Files (*.*)", "*.*")
            ]
        path = filedialog.askopenfilename(title=title, filetypes=filetypes)
        root.destroy()
        return path
    except Exception:
        return None

def pick_folder_native(title="Select Folder Containing Reports"):
    try:
        import subprocess, base64
        ps_code = f"""
[System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms') | Out-Null
$f = New-Object System.Windows.Forms.FolderBrowserDialog
$f.Description = '{title}'
$f.ShowNewFolderButton = $true
$res = $f.ShowDialog()
if ($res -eq [System.Windows.Forms.DialogResult]::OK) {{
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $f.SelectedPath
}}
"""
        encoded = base64.b64encode(ps_code.encode('utf-16le')).decode('ascii')
        cmd = ['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded]
        p = subprocess.run(cmd, capture_output=True, text=True, creationflags=0x08000000)
        lines = [line.strip() for line in p.stdout.splitlines() if line.strip() and not line.strip().startswith('#<')]
        if lines and os.path.exists(lines[-1]):
            return lines[-1]
    except Exception as e:
        print(f"[PICK FOLDER] Native picker fallback: {e}")

    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        path = filedialog.askdirectory(title=title)
        root.destroy()
        return path
    except Exception:
        return None

@app.get('/api/recovery/config')
def get_recovery_config():
    cfg = rec.load_config()
    cfg['base_save_dir'] = get_recovery_base_dir()
    return cfg

@app.post('/api/recovery/config')
def update_recovery_config(payload: dict):
    cfg = rec.load_config()
    for k in ('font_family', 'font_size', 'paper_size', 'fit_to_page', 'organize_by_date', 'base_save_dir'):
        if k in payload:
            cfg[k] = payload[k]
    rec.save_config(cfg)
    cfg['base_save_dir'] = get_recovery_base_dir()
    return {'ok': True, 'config': cfg}

@app.post('/api/recovery/config-reset')
def reset_recovery_config():
    cfg = {
        "base_save_dir": str(RECOVERY_DIR),
        "organize_by_date": True,
        "font_family": "Jameel Noori Nastaleeq",
        "font_size": 12,
        "paper_size": "A4",
        "fit_to_page": True
    }
    rec.save_config(cfg)
    return {'ok': True, 'config': cfg}

@app.get('/api/recovery/detected')
def get_detected_archives():
    return rec.detect_incoming_archives()

def _format_single_detected_path(path: str, base_dir: str):
    if not path or not os.path.exists(path):
        raise ValueError('Detected file or folder path not found on disk.')
    low = path.lower()
    if os.path.isdir(path):
        results = rec.batch_format_directory(path, dest_dir=base_dir)
        successes = [r for r in results if r[1]]
        if not successes:
            err = results[0][2] if results else 'No valid section Excel reports found in folder.'
            raise ValueError(f'Failed to format folder reports: {err}')
        return {
            'ok': True, 'success': True,
            'success_count': len(successes), 'formatted_count': len(successes),
            'total': len(results), 'filename': os.path.basename(path),
            'path': successes[0][2]
        }
    elif low.endswith('.zip'):
        results = rec.format_zip_archive(path, dest_dir=base_dir)
        successes = [r for r in results if r[1]]
        if not successes:
            err = results[0][2] if results else 'No valid section reports inside archive.'
            raise ValueError(f'Failed to format archive: {err}')
        return {
            'ok': True, 'success': True,
            'success_count': len(successes), 'formatted_count': len(successes),
            'total': len(results), 'filename': os.path.basename(path),
            'path': successes[0][2]
        }
    elif low.endswith('.xlsx') or low.endswith('.xls'):
        out = rec.format_section_file(path, dest_dir=base_dir)
        return {
            'ok': True, 'success': True,
            'success_count': 1, 'formatted_count': 1,
            'total': 1, 'filename': os.path.basename(out),
            'path': out
        }
    else:
        raise ValueError(f'Unsupported file type: {os.path.basename(path)}')

@app.post('/api/recovery/format-detected')
def format_detected_archive(payload: dict):
    try:
        path = str((payload or {}).get('path', '')).strip()
        base_dir = get_recovery_base_dir()
        return _format_single_detected_path(path, base_dir)
    except Exception as e:
        return JSONResponse(
            {'success': False, 'ok': False, 'detail': str(e), 'error': str(e)},
            status_code=400
        )

@app.post('/api/recovery/format-all-today')
def format_all_today_detected(payload: dict = None):
    try:
        base_dir = get_recovery_base_dir()
        paths = (payload or {}).get('paths')
        if not paths:
            detected = rec.detect_incoming_archives()
            paths = [d['path'] for d in detected if d.get('is_today')]
        if not paths:
            return JSONResponse(
                {'success': False, 'ok': False, 'detail': 'No files detected for today.', 'error': 'No files detected for today.'},
                status_code=400
            )
        total_formatted = 0
        total_attempted = 0
        errors = []
        last_path = ''
        for p in paths:
            try:
                res = _format_single_detected_path(p, base_dir)
                total_formatted += res.get('formatted_count', 0)
                total_attempted += res.get('total', 1)
                last_path = res.get('path', last_path)
            except Exception as exc:
                total_attempted += 1
                errors.append(f'{os.path.basename(p)}: {exc}')
        if total_formatted == 0:
            err_msg = '; '.join(errors) if errors else 'No reports could be formatted.'
            return JSONResponse({'success': False, 'ok': False, 'detail': err_msg, 'error': err_msg}, status_code=400)
        return {
            'ok': True, 'success': True,
            'success_count': total_formatted,
            'formatted_count': total_formatted,
            'total': total_attempted,
            'path': last_path,
            'errors': errors
        }
    except Exception as e:
        return JSONResponse({'success': False, 'ok': False, 'detail': str(e), 'error': str(e)}, status_code=400)

@app.post('/api/recovery/pick-file')
def pick_and_format_file():
    path = pick_file_native("Select Section Report or ZIP Archive")
    if not path:
        return {'cancelled': True}
    try:
        base_dir = get_recovery_base_dir()
        if path.lower().endswith('.zip'):
            res = rec.format_zip_archive(path, dest_dir=base_dir)
            succ = sum(1 for _, ok, _ in res if ok)
            if succ == 0:
                err_msg = next((msg for _, ok, msg in res if not ok), 'No valid reports formatted from ZIP.')
                return {'success': False, 'error': err_msg, 'success_count': 0}
            return {'success': True, 'filename': os.path.basename(path), 'success_count': succ}
        else:
            out = rec.format_section_file(path, dest_dir=base_dir)
            return {'success': True, 'filename': os.path.basename(out), 'path': out}
    except Exception as e:
        return {'success': False, 'error': str(e)}

@app.post('/api/recovery/pick-zip')
def pick_and_format_zip():
    path = pick_file_native(
        title="Select Section Reports ZIP Archive",
        filetypes=[("ZIP Archives (*.zip)", "*.zip"), ("All Files (*.*)", "*.*")]
    )
    if not path:
        return {'cancelled': True}
    try:
        base_dir = get_recovery_base_dir()
        res = rec.format_zip_archive(path, dest_dir=base_dir)
        succ = sum(1 for _, ok, _ in res if ok)
        if succ == 0:
            err_msg = next((msg for _, ok, msg in res if not ok), 'No valid reports formatted from ZIP.')
            return {'success': False, 'error': err_msg, 'success_count': 0, 'total': len(res)}
        return {'success': True, 'filename': os.path.basename(path), 'success_count': succ, 'total': len(res)}
    except Exception as e:
        return {'success': False, 'error': str(e)}

@app.post('/api/recovery/pick-folder')
def pick_and_batch_folder():
    path = pick_folder_native("Select Folder Containing Section Reports")
    if not path:
        return {'cancelled': True}
    try:
        base_dir = get_recovery_base_dir()
        res = rec.batch_format_directory(path, dest_dir=base_dir)
        succ = sum(1 for _, ok, _ in res if ok)
        return {'success': True, 'success_count': succ, 'total': len(res)}
    except Exception as e:
        return {'success': False, 'error': str(e)}

@app.post('/api/recovery/change-dir')
def change_save_dir():
    new_dir = pick_folder_native("Select Base Recovery Destination Folder")
    if not new_dir:
        return {'cancelled': True}
    cfg = rec.load_config()
    cfg['base_save_dir'] = new_dir
    rec.save_config(cfg)
    return {'success': True, 'new_dir': new_dir}

@app.post('/api/recovery/open-folder')
def open_recovery_folder():
    out_dir = rec.get_effective_output_dir(base_dir=get_recovery_base_dir())
    rec.open_in_file_manager(str(out_dir))
    return {'ok': True, 'path': str(out_dir)}

@app.post('/api/recovery/open-file')
def open_recovery_file(path: str):
    dec = urllib.parse.unquote(path)
    if os.path.exists(dec):
        os.startfile(dec)
        return {'ok': True}
    raise HTTPException(404, 'File not found on disk')

@app.get('/api/recovery/history')
def get_recovery_history():
    return rec.get_recent_recovery_reports(limit=20, base_dir=get_recovery_base_dir())


# ---------------------------------------------------------------- NATIVE DESKTOP FILE SYSTEM APIS
@app.post('/api/native/open-file')
def native_open_file(payload: dict):
    p = payload.get('path', '').strip()
    if not p or not os.path.exists(p):
        raise HTTPException(404, 'File not found on disk')
    try:
        os.startfile(os.path.normpath(p))
        return {'success': True, 'path': p}
    except Exception as e:
        raise HTTPException(500, f'Could not open file: {str(e)}')

@app.post('/api/native/reveal-folder')
def native_reveal_folder(payload: dict):
    p = payload.get('path', '').strip()
    if not p:
        p = DOCS_DIR
    p = os.path.normpath(p)
    if os.path.isfile(p):
        subprocess.Popen(f'explorer /select,"{p}"')
        return {'success': True}
    elif os.path.isdir(p):
        os.startfile(p)
        return {'success': True}
    elif os.path.exists(DOCS_DIR):
        os.startfile(DOCS_DIR)
        return {'success': True}
    raise HTTPException(404, 'Path not found')

@app.post('/api/native/open-folder-type')
def native_open_folder_type(payload: dict):
    ftype = payload.get('type', 'root').lower()
    targets = {
        'root': DOCS_DIR,
        'invoices': INVOICES_DIR,
        'recovery': get_recovery_base_dir(),
        'exports': EXPORTS_DIR,
        'backups': BACKUPS_DIR
    }
    target = targets.get(ftype, DOCS_DIR)
    os.makedirs(target, exist_ok=True)
    try:
        os.startfile(os.path.normpath(target))
        return {'success': True, 'path': target}
    except Exception as e:
        raise HTTPException(500, f'Could not open folder: {str(e)}')


# ---------------------------------------------------------------- DESKTOP RUNNER
DEFAULT_PORT = 8942

def find_free_port(start_port: int = DEFAULT_PORT) -> int:
    import socket
    for p in range(start_port, start_port + 20):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('127.0.0.1', p))
                return p
        except OSError:
            continue
    return start_port

ACTIVE_PORT = find_free_port(DEFAULT_PORT)

def start_server(port: int):
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="error")

def wait_for_server(port: int, timeout: float = 4.0) -> bool:
    import socket
    start = time.time()
    while time.time() - start < timeout:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                return True
        except (OSError, ConnectionRefusedError):
            time.sleep(0.04)
    return False

def run_desktop():
    import webview
    
    port = find_free_port(DEFAULT_PORT)
    
    # 1. Start internal backend thread on available port
    th = threading.Thread(target=start_server, args=(port,), daemon=True)
    th.start()
    
    # 2. Fast socket check (returns as soon as server listens, 0 unnecessary delay)
    wait_for_server(port)
    
    # 3. Window parameters
    url = f"http://127.0.0.1:{port}"
    icon_path = os.path.join(BASE, 'static', 'app_icon.ico')
    
    # 4. Launch native desktop window (clean, standalone window)
    window = webview.create_window(
        title="WT Tools",
        url=url,
        width=1280,
        height=820,
        min_size=(1000, 650),
        background_color="#15263E"
    )
    webview.settings['ALLOW_DOWNLOADS'] = True
    try:
        webview.start(icon=icon_path if os.path.exists(icon_path) else None)
    finally:
        try:
            autopilot_service.shutdown()
        except Exception:
            pass



# =============================================================================
# DISTRIBUTION & OUTLETS API (COMPANIES, SECTIONS, BOOKERS, OUTLETS, IMPORT)
# =============================================================================

# ---------------------------------------------------------------- admin: sections / bookers / outlets
def get_or_create_section(c, name, company=''):
    name = clean(name, 100)
    company = clean(company, 100)
    if company:
        ensure_company_record(c, company)
    if not name:
        return None
    row = c.execute('SELECT id FROM sections WHERE name=? AND company=?', (name, company)).fetchone()
    if row:
        return row['id']
    return c.execute('INSERT INTO sections(name,company) VALUES(?,?)', (name, company)).lastrowid


def get_or_create_booker(c, name, code=''):
    name = clean(name, 100)
    if not name:
        return None
    row = c.execute('SELECT id,code FROM bookers WHERE LOWER(name)=LOWER(?)', (name,)).fetchone()
    if row:
        if code and not row['code']:
            c.execute('UPDATE bookers SET code=? WHERE id=?', (code, row['id']))
        return row['id']
    return c.execute('INSERT INTO bookers(name,code) VALUES(?,?)', (name, code)).lastrowid


def outlet_exists(c, name, address, company='', skip_id=0):
    row = c.execute('SELECT id FROM outlets WHERE LOWER(name)=LOWER(?) AND LOWER(COALESCE(address,\'\'))=LOWER(?) '
                    'AND LOWER(company)=LOWER(?) AND id<>?', (name, address, company, skip_id)).fetchone()
    return row is not None


def code_exists(c, code, company='', skip_id=0):
    if not code:
        return False
    return c.execute('SELECT id FROM outlets WHERE LOWER(cust_code)=LOWER(?) AND LOWER(company)=LOWER(?) AND id<>?',
                     (code, company, skip_id)).fetchone() is not None


# ---- companies (principals: Lipton Tea, Unilever ...)
@app.get('/api/companies')
def list_companies():
    c = conn()
    comp_rows = [r['name'] for r in c.execute('SELECT name FROM companies ORDER BY name COLLATE NOCASE')]
    outs_raw = c.execute('SELECT company, COUNT(*) AS n FROM outlets GROUP BY company').fetchall()
    secs_raw = c.execute('SELECT company, COUNT(*) AS n FROM sections GROUP BY company').fetchall()
    c.close()

    canonical = {}
    outs = {}
    secs = {}
    for nm in comp_rows:
        key = (nm or '').strip().lower()
        if key and key not in canonical:
            canonical[key] = nm.strip()
    for r in outs_raw:
        nm = (r['company'] or '').strip()
        key = nm.lower()
        if key not in canonical:
            canonical[key] = nm
        outs[key] = outs.get(key, 0) + r['n']
    for r in secs_raw:
        nm = (r['company'] or '').strip()
        key = nm.lower()
        if key not in canonical:
            canonical[key] = nm
        secs[key] = secs.get(key, 0) + r['n']

    keys = sorted(canonical.keys(), key=lambda k: (k == '', k))
    return [{'name': canonical[k], 'outlets': outs.get(k, 0), 'sections': secs.get(k, 0)} for k in keys]


@app.post('/api/companies')
def add_company(payload: dict):
    name = clean((payload or {}).get('name', ''), 100)
    if not name:
        raise HTTPException(400, 'Company name is required')
    c = conn()
    try:
        exists_comp = c.execute('SELECT id FROM companies WHERE LOWER(name)=LOWER(?)', (name,)).fetchone()
        exists_out = c.execute('SELECT 1 FROM outlets WHERE LOWER(company)=LOWER(?) LIMIT 1', (name,)).fetchone()
        exists_sec = c.execute('SELECT 1 FROM sections WHERE LOWER(company)=LOWER(?) LIMIT 1', (name,)).fetchone()
        if exists_comp or exists_out or exists_sec:
            raise HTTPException(409, f'Company "{name}" already exists.')
        c.execute('INSERT INTO companies(name) VALUES(?)', (name,))
        c.commit()
    except HTTPException:
        c.rollback()
        raise
    except sqlite3.IntegrityError:
        c.rollback()
        raise HTTPException(409, f'Company "{name}" already exists.')
    finally:
        c.close()
    return {'ok': True, 'name': name}


@app.delete('/api/companies')
async def delete_company(request: Request, name: str = ''):
    nm = clean(name, 100)
    if not nm:
        try:
            body = await request.json()
            nm = clean((body or {}).get('name', ''), 100)
        except Exception:
            nm = ''
    if not nm:
        raise HTTPException(400, 'Company name is required')
    c = conn()
    try:
        o_cnt = c.execute('SELECT COUNT(*) FROM outlets WHERE LOWER(company)=LOWER(?)', (nm,)).fetchone()[0]
        s_cnt = c.execute('SELECT COUNT(*) FROM sections WHERE LOWER(company)=LOWER(?)', (nm,)).fetchone()[0]
        if o_cnt > 0 or s_cnt > 0:
            raise HTTPException(409, f'Cannot delete "{nm}": still linked to {o_cnt} outlet(s) and {s_cnt} section(s).')
        cur = c.execute('DELETE FROM companies WHERE LOWER(name)=LOWER(?)', (nm,))
        c.commit()
        if not cur.rowcount:
            raise HTTPException(404, f'Company "{nm}" not found.')
    except HTTPException:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True, 'name': nm}


@app.post('/api/companies/rename')
def rename_company(payload: dict):
    """old khali ('') ho to jin outlets/sections par company nahi likhi unhein new company mil jati hai."""
    old_val = payload.get('old') if payload.get('old') is not None else payload.get('old_name', '')
    new_val = payload.get('new') if payload.get('new') is not None else payload.get('new_name', '')
    old = clean(old_val, 100)
    new = clean(new_val, 100)
    if not new:
        raise HTTPException(400, 'Company name is required')
    c = conn()
    try:
        c.execute('UPDATE sections SET company=? WHERE LOWER(company)=LOWER(?)', (new, old))
        c.execute('UPDATE outlets SET company=? WHERE LOWER(company)=LOWER(?)', (new, old))
        if old:
            c.execute('UPDATE bills SET company=? WHERE LOWER(company)=LOWER(?)', (new, old))
            c.execute('DELETE FROM companies WHERE LOWER(name)=LOWER(?)', (old,))
        c.execute('INSERT OR IGNORE INTO companies(name) VALUES(?)', (new,))
        c.commit()
    except sqlite3.IntegrityError:
        c.rollback()
        c.close()
        raise HTTPException(409, 'Target company already has sections with matching names, so merge cannot proceed.')
    c.close()
    return {'ok': True}


# ---- sections
@app.get('/api/sections')
def list_sections():
    c = conn()
    rows = c.execute('''SELECT s.id, s.name, s.company, s.booker_id, b.name AS booker_name,
                               (SELECT COUNT(*) FROM outlets o WHERE o.section_id=s.id) AS outlets
                        FROM sections s LEFT JOIN bookers b ON b.id=s.booker_id
                        ORDER BY s.company COLLATE NOCASE, s.name COLLATE NOCASE''').fetchall()
    c.close()
    return [dict(x) for x in rows]


@app.post('/api/sections')
def add_section(payload: dict):
    name = clean(payload.get('name', ''), 100)
    company = clean(payload.get('company', ''), 100)
    if not name:
        raise HTTPException(400, 'Section name is required')

    c = conn()
    try:
        booker_id = None
        raw_bid = payload.get('booker_id')
        raw_booker = payload.get('booker')
        if raw_bid is not None and str(raw_bid).strip().isdigit():
            cand = int(str(raw_bid).strip())
            if c.execute('SELECT 1 FROM bookers WHERE id=?', (cand,)).fetchone():
                booker_id = cand
        elif raw_booker is not None and str(raw_booker).strip():
            b_txt = str(raw_booker).strip()
            if b_txt.isdigit():
                cand = int(b_txt)
                if c.execute('SELECT 1 FROM bookers WHERE id=?', (cand,)).fetchone():
                    booker_id = cand
            if booker_id is None:
                row = c.execute('SELECT id FROM bookers WHERE LOWER(name)=LOWER(?)', (clean(b_txt, 100),)).fetchone()
                if row:
                    booker_id = row['id']

        if company:
            ensure_company_record(c, company)
        sid = c.execute('INSERT INTO sections(name,company,booker_id) VALUES(?,?,?)', (name, company, booker_id)).lastrowid
        c.commit()
    except sqlite3.IntegrityError:
        c.rollback()
        c.close()
        raise HTTPException(409, 'This section already exists under this company.')
    except Exception:
        c.rollback()
        c.close()
        raise
    c.close()
    return {'ok': True, 'id': sid, 'name': name, 'booker_id': booker_id}


@app.put('/api/sections/{sid}')
def rename_section(sid: int, payload: dict):
    name = clean(payload.get('name', ''), 100)
    if not name:
        raise HTTPException(400, 'Section name is required')
    c = conn()
    try:
        cur = c.execute('UPDATE sections SET name=? WHERE id=?', (name, sid))
        c.commit()
    except sqlite3.IntegrityError:
        c.close()
        raise HTTPException(409, 'Is naam ka section is company mein pehle se maujood hai')
    found = cur.rowcount
    c.close()
    if not found:
        raise HTTPException(404, 'Section not found')
    return {'ok': True}


@app.delete('/api/sections/{sid}')
def delete_section(sid: int):
    c = conn()
    cur = c.execute('DELETE FROM sections WHERE id=?', (sid,))
    c.commit()
    found = cur.rowcount
    c.close()
    if not found:
        raise HTTPException(404, 'Section not found')
    return {'ok': True}


# ---- order bookers
def assign_sections(c, bid, ids):
    ids = [int(x) for x in ids if str(x).isdigit()]
    c.execute('UPDATE sections SET booker_id=NULL WHERE booker_id=?', (bid,))
    if ids:
        c.execute('UPDATE sections SET booker_id=? WHERE id IN (' + ','.join('?' * len(ids)) + ')', [bid] + ids)


@app.get('/api/bookers')
def list_bookers():
    c = conn()
    bookers_ = [dict(x) for x in c.execute('SELECT id,name,code,phone,notes FROM bookers ORDER BY name').fetchall()]
    secs = c.execute('''SELECT s.id, s.name, s.company, s.booker_id,
                               (SELECT COUNT(*) FROM outlets o WHERE o.section_id=s.id) AS outlets
                        FROM sections s WHERE s.booker_id IS NOT NULL
                        ORDER BY s.company COLLATE NOCASE, s.name COLLATE NOCASE''').fetchall()
    c.close()
    for b in bookers_:
        mine = [dict(s) for s in secs if s['booker_id'] == b['id']]
        b['sections'] = mine
        b['outlets'] = sum(s['outlets'] for s in mine)
    return bookers_


@app.post('/api/bookers')
def add_booker(payload: dict):
    name = clean(payload.get('name', ''), 100)
    if not name:
        raise HTTPException(400, 'Order booker name is required')
    c = conn()
    try:
        bid = c.execute('INSERT INTO bookers(name,code,phone,notes) VALUES(?,?,?,?)',
                        (name, clean(payload.get('code', ''), 50), clean(payload.get('phone', ''), 50),
                         clean(payload.get('notes', ''), 300))).lastrowid
        assign_sections(c, bid, payload.get('section_ids') or [])
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True, 'id': bid}


@app.put('/api/bookers/{bid}')
def update_booker(bid: int, payload: dict):
    name = clean(payload.get('name', ''), 100)
    if not name:
        raise HTTPException(400, 'Order booker name is required')
    c = conn()
    try:
        cur = c.execute('UPDATE bookers SET name=?,code=?,phone=?,notes=? WHERE id=?',
                        (name, clean(payload.get('code', ''), 50), clean(payload.get('phone', ''), 50),
                         clean(payload.get('notes', ''), 300), bid))
        if not cur.rowcount:
            c.rollback()
            raise HTTPException(404, 'Order booker not found')
        assign_sections(c, bid, payload.get('section_ids') or [])
        c.commit()
    except HTTPException:
        raise
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True}


@app.delete('/api/bookers/{bid}')
def delete_booker(bid: int):
    c = conn()
    cur = c.execute('DELETE FROM bookers WHERE id=?', (bid,))
    c.commit()
    found = cur.rowcount
    c.close()
    if not found:
        raise HTTPException(404, 'Order booker not found')
    return {'ok': True}


# ---- outlets
@app.get('/api/outlets')
def list_outlets(q: str = '', section_id: int = 0, booker_id: int = 0, company: str = '*', limit: int = 50, offset: int = 0):
    """company: '*' = sab, '' = jin par company nahi likhi, warna us company ke outlets."""
    frm = ' FROM outlets o LEFT JOIN sections s ON s.id=o.section_id LEFT JOIN bookers b ON b.id=s.booker_id'
    where = ' WHERE 1=1'
    args = []
    if q:
        where += ' AND (o.name LIKE ? OR o.owner LIKE ? OR o.phone LIKE ? OR o.address LIKE ? OR s.name LIKE ? OR o.cust_code LIKE ?)'
        args += [f'%{q}%'] * 6
    if company != '*':
        where += ' AND LOWER(o.company)=LOWER(?)'
        args.append(company)
    if section_id > 0:
        where += ' AND o.section_id=?'
        args.append(section_id)
    elif section_id == -1:
        where += ' AND o.section_id IS NULL'
    if booker_id > 0:
        where += ' AND s.booker_id=?'
        args.append(booker_id)
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    c = conn()
    total = c.execute('SELECT COUNT(*)' + frm + where, args).fetchone()[0]
    rows = c.execute('SELECT o.id,o.company,o.cust_code,o.name,o.owner,o.phone,o.address,o.channel,o.visit_day,o.notes,o.section_id,'
                     's.name AS section,b.name AS booker' + frm + where +
                     ' ORDER BY o.name COLLATE NOCASE,o.id LIMIT ? OFFSET ?', args + [limit, offset]).fetchall()
    c.close()
    return JSONResponse([dict(x) for x in rows], headers={'X-Total-Count': str(total)})


@app.get('/api/outlet-names')
def outlet_names():
    """Invoice ke Customer Name autocomplete ke liye (har naam ek dafa, address wala record tarjeeh par)."""
    c = conn()
    rows = c.execute('SELECT MIN(name) AS name, MAX(address) AS address FROM outlets '
                     'GROUP BY LOWER(name) ORDER BY LOWER(name) LIMIT 30000').fetchall()
    c.close()
    return [dict(x) for x in rows]


@app.get('/api/outlet-search')
def outlet_search(q: str = '', company: str = '', limit: int = 15):
    """Invoice ke Customer Name ki progressive search: naam, code, address ya section ke har lafz se milta hai."""
    toks = [t for t in re.split(r'\s+', q.strip()) if t][:5]
    limit = max(1, min(limit, 30))
    where = ' WHERE 1=1'
    args = []
    for t in toks:
        where += ' AND (o.name LIKE ? OR o.cust_code LIKE ? OR o.address LIKE ? OR s.name LIKE ?)'
        args += [f'%{t}%'] * 4
    if company:
        where += ' AND LOWER(o.company)=LOWER(?)'
        args.append(company)
    first = toks[0] if toks else ''
    c = conn()
    rows = c.execute('SELECT o.id,o.company,o.cust_code,o.name,o.address,o.channel,o.visit_day,s.name AS section,b.name AS booker '
                     'FROM outlets o LEFT JOIN sections s ON s.id=o.section_id LEFT JOIN bookers b ON b.id=s.booker_id'
                     + where + ' ORDER BY (LOWER(o.name) LIKE LOWER(?)) DESC, (LOWER(o.name) LIKE LOWER(?)) DESC, '
                     'o.name COLLATE NOCASE LIMIT ?', args + [first + '%', '%' + first + '%', limit]).fetchall()
    c.close()
    return [dict(x) for x in rows]


def outlet_fields(payload):
    name = clean(payload.get('name', ''), 200)
    if not name:
        raise HTTPException(400, 'Outlet / shop name is required')
    return dict(name=name, owner=clean(payload.get('owner', ''), 100), phone=clean(payload.get('phone', ''), 50),
                address=clean(payload.get('address', ''), 300), section=clean(payload.get('section', ''), 100),
                notes=clean(payload.get('notes', ''), 300), cust_code=clean(payload.get('cust_code', ''), 50),
                channel=clean(payload.get('channel', ''), 50), visit_day=clean(payload.get('visit_day', ''), 50),
                company=clean(payload.get('company', ''), 100))


@app.post('/api/outlets')
def add_outlet(payload: dict):
    f = outlet_fields(payload)
    c = conn()
    try:
        if f['cust_code'] and code_exists(c, f['cust_code'], f['company']):
            raise HTTPException(409, 'Is company mein is customer code ka outlet pehle se maujood hai')
        if not f['cust_code'] and outlet_exists(c, f['name'], f['address'], f['company']):
            raise HTTPException(409, 'Is naam aur address ka outlet pehle se maujood hai')
        if f['company']:
            ensure_company_record(c, f['company'])
        sid = get_or_create_section(c, f['section'], f['company'])
        oid = c.execute('INSERT INTO outlets(company,cust_code,name,owner,phone,address,channel,visit_day,section_id,notes) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (f['company'], f['cust_code'], f['name'], f['owner'], f['phone'], f['address'], f['channel'],
                         f['visit_day'], sid, f['notes'])).lastrowid
        c.commit()
    except HTTPException:
        raise
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True, 'id': oid}


@app.put('/api/outlets/{oid}')
def update_outlet(oid: int, payload: dict):
    f = outlet_fields(payload)
    c = conn()
    try:
        cur_row = c.execute('SELECT name,address,cust_code,company FROM outlets WHERE id=?', (oid,)).fetchone()
        if not cur_row:
            raise HTTPException(404, 'Outlet not found')
        if f['cust_code'] and code_exists(c, f['cust_code'], f['company'], oid):
            raise HTTPException(409, 'Is company mein is customer code ka outlet pehle se maujood hai')
        changed = (f['name'].lower() != (cur_row['name'] or '').lower()
                   or f['address'].lower() != (cur_row['address'] or '').lower()
                   or f['company'].lower() != (cur_row['company'] or '').lower())
        if not f['cust_code'] and changed and outlet_exists(c, f['name'], f['address'], f['company'], oid):
            raise HTTPException(409, 'Is naam aur address ka outlet pehle se maujood hai')
        if f['company']:
            ensure_company_record(c, f['company'])
        sid = get_or_create_section(c, f['section'], f['company'])
        c.execute('UPDATE outlets SET company=?,cust_code=?,name=?,owner=?,phone=?,address=?,channel=?,visit_day=?,section_id=?,notes=? WHERE id=?',
                  (f['company'], f['cust_code'], f['name'], f['owner'], f['phone'], f['address'], f['channel'],
                   f['visit_day'], sid, f['notes'], oid))
        c.commit()
    except HTTPException:
        c.rollback()
        raise
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return {'ok': True}



@app.post('/api/bills/{bid}/save-pdf')
def save_bill_pdf(bid: int):
    """Save invoice PDF directly to Documents\\Waseem_Traders\\Invoices folder."""
    return {'ok': True, 'path': get_or_generate_bill_pdf(bid)}

@app.get('/api/outlets/{oid}')
def get_outlet(oid: int):
    """Outlet detail for live customer edit in invoice modal."""
    c = conn()
    r = c.execute('SELECT o.id,o.company,o.cust_code,o.name,o.owner,o.phone,o.address,o.channel,o.visit_day,o.notes,'
                  's.name AS section,b.name AS booker FROM outlets o LEFT JOIN sections s ON s.id=o.section_id '
                  'LEFT JOIN bookers b ON b.id=s.booker_id WHERE o.id=?', (oid,)).fetchone()
    c.close()
    if not r:
        raise HTTPException(404, 'Customer nahi mila')
    return dict(r)

@app.post('/api/outlets/{oid}/rename')
def rename_outlet(oid: int, payload: dict):
    """Outlet rename helper with collision detection."""
    name = clean((payload or {}).get('name', ''), 200)
    if not name:
        raise HTTPException(400, 'Naya naam likhna zaroori hai')
    c = conn()
    try:
        r = c.execute('SELECT name,address,cust_code,company FROM outlets WHERE id=?', (oid,)).fetchone()
        if not r:
            raise HTTPException(404, 'Customer nahi mila')
        if not r['cust_code'] and name.lower() != (r['name'] or '').lower() and outlet_exists(c, name, r['address'], r['company'], oid):
            raise HTTPException(409, 'Is naam aur address ka customer pehle se maujood hai')
        c.execute('UPDATE outlets SET name=? WHERE id=?', (name, oid))
        c.commit()
    finally:
        c.close()
    return {'ok': True, 'name': name, 'old_name': r['name']}

@app.delete('/api/outlets/{oid}')
def delete_outlet(oid: int):
    c = conn()
    cur = c.execute('DELETE FROM outlets WHERE id=?', (oid,))
    c.commit()
    found = cur.rowcount
    c.close()
    if not found:
        raise HTTPException(404, 'Outlet not found')
    return {'ok': True}


# ---- outlets import (CSV / Excel)
HEADER_ALIASES = {
    'name': ['name', 'outlet', 'outletname', 'shop', 'shopname', 'customer', 'customername', 'custname', 'party',
             'partyname', 'store', 'storename', 'title', 'نام', 'دکان', 'دکانکانام'],
    'address': ['address', 'addr', 'location', 'shopaddress', 'outletaddress', 'customeraddress', 'پتہ', 'ایڈریس'],
    'phone': ['phone', 'phoneno', 'phonenumber', 'mobile', 'mobileno', 'mobilenumber', 'contact', 'contactno',
              'contactnumber', 'cell', 'cellno', 'whatsapp', 'tel', 'telephone', 'number', 'فون', 'موبائل'],
    'section': ['section', 'area', 'route', 'routeplan', 'routeplandesc', 'routeplanname', 'routeplandescription',
                'zone', 'region', 'beat', 'territory', 'market', 'علاقہ', 'سیکشن'],
    'owner': ['owner', 'ownername', 'proprietor', 'contactperson', 'person', 'مالک'],
    'notes': ['notes', 'note', 'remarks', 'remark', 'comment', 'comments'],
    'cust_code': ['custcode', 'customercode', 'outletcode', 'shopcode', 'partycode', 'code'],
    'channel': ['channel', 'channeltype', 'customertype', 'outlettype'],
    'visit_day': ['visitday', 'visitdays', 'weekday', 'callday', 'day'],
    'booker': ['routename', 'orderbooker', 'orderbookername', 'booker', 'bookername', 'salesman', 'salesmanname'],
    'booker_code': ['routecode', 'bookercode', 'salesmancode', 'orderbookercode'],
}
ALIAS_LOOKUP = {a: f for f, names in HEADER_ALIASES.items() for a in names}


def norm_header(h):
    return re.sub(r'[^0-9a-z\u0600-\u06FF]', '', str(h or '').lower())


def cell_text(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def read_table(raw):
    """CSV ya XLSX ke bytes se rows (list of lists) nikalta hai."""
    if raw[:2] == b'PK':
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise HTTPException(400, 'Excel file ke liye openpyxl install hona chahiye (pip install openpyxl)')
        try:
            wb = load_workbook(BytesIO(raw), read_only=True, data_only=True)
            ws = wb.active
            data = [[cell_text(v) for v in row] for row in ws.iter_rows(values_only=True)]
            wb.close()
        except Exception:
            raise HTTPException(400, 'Excel file parh nahi saka. File kharab ya password wali ho sakti hai.')
    else:
        if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
            text = raw.decode('utf-16', errors='replace')
        else:
            try:
                text = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                text = raw.decode('cp1252', errors='replace')
        first = text.split('\n', 1)[0]
        delim = max(',;\t|', key=lambda d: first.count(d))
        if first.count(delim) == 0:
            delim = ','
        data = [[cell_text(x) for x in row] for row in csv.reader(StringIO(text), delimiter=delim)]
    return [r for r in data if any(str(x).strip() for x in r)]


_OUTLET_TEMPLATE_HEADERS = ['Cust Code', 'Outlet Name', 'Owner', 'Phone', 'Address', 'Channel', 'Section', 'Visit Day', 'Order Booker', 'Notes']
_OUTLET_TEMPLATE_SAMPLES = [
    ['C0100064007', 'Ali General Store', 'Ali Khan', '03001234567', 'Shop 5, Main Bazar, Gujrat', 'Retail', 'Section A', 'MON', 'Abdullah Butt', ''],
    ['C0100064008', 'Madina Traders', 'Usman', '03111234567', 'Chowk Tanda, Gujrat', 'Wholesale', 'Section B', 'TUE', 'Ahtsham Jutt', 'Cash customer'],
]

def build_outlets_template_file(fmt: str = 'xlsx'):
    fmt = (fmt or 'xlsx').lower()
    if fmt == 'csv':
        buf = StringIO()
        w = csv.writer(buf)
        w.writerow(_OUTLET_TEMPLATE_HEADERS)
        for r in _OUTLET_TEMPLATE_SAMPLES:
            w.writerow(r)
        return ('\ufeff' + buf.getvalue()).encode('utf-8'), 'Outlets_Import_Template.csv', 'text/csv; charset=utf-8', 'csv'
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = 'Outlets Template'
    ws.append(_OUTLET_TEMPLATE_HEADERS)
    for r in _OUTLET_TEMPLATE_SAMPLES:
        ws.append(r)
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='17365D')
        cell.alignment = Alignment(vertical='center')
    ws.freeze_panes = 'A2'
    for col, width in {'A': 16, 'B': 24, 'C': 16, 'D': 15, 'E': 30, 'F': 12, 'G': 16, 'H': 11, 'I': 18, 'J': 20}.items():
        ws.column_dimensions[col].width = width
    out = BytesIO()
    wb.save(out)
    return out.getvalue(), 'Outlets_Import_Template.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx'

def build_outlets_export_csv():
    c = conn()
    rows = c.execute('''
        SELECT o.cust_code, o.name, o.address, o.phone, o.channel, o.visit_day, o.notes,
               s.name AS section, b.name AS booker, o.company
        FROM outlets o
        LEFT JOIN sections s ON s.id = o.section_id
        LEFT JOIN bookers b ON b.id = s.booker_id
        ORDER BY o.name ASC
    ''').fetchall()
    c.close()
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['Code', 'Name', 'Address', 'Section', 'Order Booker', 'Company', 'Phone', 'Channel', 'Visit Day', 'Notes'])
    for r in rows:
        writer.writerow([r['cust_code'], r['name'], r['address'], r['section'], r['booker'], r['company'], r['phone'], r['channel'], r['visit_day'], r['notes']])
    csv_bytes = ('\ufeff' + output.getvalue()).encode('utf-8')
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    return csv_bytes, f"outlets_export_{ts}.csv"

@app.get('/api/outlets-template')
def outlets_template(format: str = 'xlsx'):
    data, filename, media_type, _ext = build_outlets_template_file(format)
    return Response(data, media_type=media_type, headers={'Content-Disposition': f'attachment; filename="{filename}"'})

@app.post('/api/outlets-template/save')
def save_outlets_template(payload: dict = None):
    fmt = str((payload or {}).get('format', 'xlsx')).lower()
    data, filename, _media, ext = build_outlets_template_file(fmt)
    return save_bytes_via_dialog(data, filename, ext, title='Save Outlets Import Template', reveal=True)

@app.get('/api/outlets-export')
def outlets_export():
    csv_bytes, filename = build_outlets_export_csv()
    return Response(content=csv_bytes, media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})

@app.post('/api/outlets-export/save')
def save_outlets_export():
    csv_bytes, filename = build_outlets_export_csv()
    return save_bytes_via_dialog(csv_bytes, filename, 'csv', title='Save Outlets Directory CSV', reveal=True)

@app.post('/api/outlets-import')
async def import_outlets(request: Request, mode: str = 'skip', company: str = ''):
    company = clean(company, 100)
    raw = await request.body()
    if not raw:
        raise HTTPException(400, 'File khali hai')
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(400, 'File 15 MB se bari hai')
    data = read_table(raw)
    if len(data) < 2:
        raise HTTPException(400, 'File mein header ke ilawa koi data nahi mila')
    cols = {}
    for i, h in enumerate(data[0]):
        f = ALIAS_LOOKUP.get(norm_header(h))
        if f and f not in cols:
            cols[f] = i
    if 'name' not in cols:
        shown = ', '.join(str(h) for h in data[0] if str(h).strip()) or '(khali)'
        raise HTTPException(400, 'Outlet name ka column nahi mila. Pehli row (header) mein "Outlet Name", "Shop Name" ya '
                                 '"Customer Name" likha hona chahiye. Aap ki file ke headers: ' + shown)
    update_mode = mode in ('update', 'replace')
    if mode == 'replace' and not company:
        raise HTTPException(400, 'Replace ke liye company ka naam likhna zaroori hai')

    def get(row, f):
        i = cols.get(f)
        return clean(row[i]) if i is not None and i < len(row) else ''

    c = conn()
    stats = {'added': 0, 'updated': 0, 'skipped_existing': 0, 'skipped_blank': 0, 'sections_assigned': 0, 'company': company}
    try:
        if company:
            ensure_company_record(c, company)
        sections_before = c.execute('SELECT COUNT(*) FROM sections').fetchone()[0]
        bookers_before = c.execute('SELECT COUNT(*) FROM bookers').fetchone()[0]
        existing = {}

        def key_of(code, name, address):
            return ('code', code.lower()) if code else ('na', name.lower(), address.lower())

        # sirf isi company ke outlets se match hota hai (alag companies mein same code alag customer ho sakta hai)
        for r in c.execute('SELECT id,cust_code,name,address FROM outlets WHERE LOWER(company)=LOWER(?)', (company,)):
            existing[key_of(r['cust_code'] or '', r['name'], r['address'] or '')] = r['id']

        seen = set()
        for row in data[1:]:
            name = get(row, 'name')[:200]
            if not name:
                stats['skipped_blank'] += 1
                continue
            code = get(row, 'cust_code')[:50]
            address, phone, owner = get(row, 'address'), get(row, 'phone')[:50], get(row, 'owner')[:100]
            notes, section = get(row, 'notes'), get(row, 'section')[:100]
            channel, day = get(row, 'channel')[:50], get(row, 'visit_day')[:50]
            booker, bcode = get(row, 'booker')[:100], get(row, 'booker_code')[:50]
            key = key_of(code, name, address)
            if key in existing and not update_mode:
                stats['skipped_existing'] += 1
                continue
            sid = get_or_create_section(c, section, company)
            if sid and booker:
                bid = get_or_create_booker(c, booker, bcode)
                if c.execute('UPDATE sections SET booker_id=? WHERE id=? AND (booker_id IS NULL OR booker_id<>?)',
                             (bid, sid, bid)).rowcount:
                    stats['sections_assigned'] += 1
            if key in existing:
                c.execute('UPDATE outlets SET name=?, address=COALESCE(NULLIF(?,\'\'),address), owner=COALESCE(NULLIF(?,\'\'),owner), '
                          'phone=COALESCE(NULLIF(?,\'\'),phone), notes=COALESCE(NULLIF(?,\'\'),notes), '
                          'channel=COALESCE(NULLIF(?,\'\'),channel), visit_day=COALESCE(NULLIF(?,\'\'),visit_day), '
                          'section_id=COALESCE(?,section_id) WHERE id=?',
                          (name, address, owner, phone, notes, channel, day, sid, existing[key]))
                stats['updated'] += 1
                seen.add(existing[key])
                continue
            existing[key] = c.execute(
                'INSERT INTO outlets(company,cust_code,name,owner,phone,address,channel,visit_day,section_id,notes) '
                'VALUES(?,?,?,?,?,?,?,?,?,?)',
                (company, code, name, owner, phone, address, channel, day, sid, notes)).lastrowid
            stats['added'] += 1
            seen.add(existing[key])
        stats['sections_created'] = c.execute('SELECT COUNT(*) FROM sections').fetchone()[0] - sections_before
        stats['bookers_created'] = c.execute('SELECT COUNT(*) FROM bookers').fetchone()[0] - bookers_before
        if mode == 'replace':
            # file hi sahi list hai: is company ke jo outlets file mein nahi, wo hata do; khali sections aur
            # woh bookers jin ke sab sections khatam ho gaye, wo bhi hata do
            stale = [r['id'] for r in c.execute('SELECT id FROM outlets WHERE LOWER(company)=LOWER(?)', (company,))
                     if r['id'] not in seen]
            for i in range(0, len(stale), 500):
                part = stale[i:i + 500]
                c.execute('DELETE FROM outlets WHERE id IN (' + ','.join('?' * len(part)) + ')', part)
            empty = c.execute('SELECT s.id, s.booker_id FROM sections s WHERE LOWER(s.company)=LOWER(?) AND NOT EXISTS '
                              '(SELECT 1 FROM outlets o WHERE o.section_id=s.id)', (company,)).fetchall()
            owners = {r['booker_id'] for r in empty if r['booker_id']}
            for r in empty:
                c.execute('DELETE FROM sections WHERE id=?', (r['id'],))
            gone = []
            for bid in owners:
                if not c.execute('SELECT 1 FROM sections WHERE booker_id=?', (bid,)).fetchone():
                    gone.append(c.execute('SELECT name FROM bookers WHERE id=?', (bid,)).fetchone()['name'])
                    c.execute('DELETE FROM bookers WHERE id=?', (bid,))
            stats.update(removed_outlets=len(stale), removed_sections=len(empty), removed_bookers=sorted(gone))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    stats['total_rows'] = len(data) - 1
    stats['columns_found'] = sorted(cols.keys())
    return stats


# =============================================================================
# THERMAL RECEIPT (CUSTOM ROLL SIZES + ZERO TOP SPACE) & URDU NOTE SUPPORT
# =============================================================================

def get_show_urdu_setting(c=None) -> bool:
    should_close = False
    if not c:
        c = conn()
        should_close = True
    try:
        row = c.execute("SELECT value FROM app_settings WHERE key='show_urdu'").fetchone()
        val = row['value'].strip().lower() if (row and row['value'] is not None) else 'true'
        return val in ('true', '1', 'yes', 'on')
    except Exception:
        return True
    finally:
        if should_close:
            c.close()

def get_show_invoice_header_setting(c=None) -> bool:

    should_close = False

    if not c:

        c = conn()

        should_close = True

    try:

        row = c.execute("SELECT value FROM app_settings WHERE key='show_invoice_header'").fetchone()

        val = row['value'].strip().lower() if (row and row['value'] is not None) else 'true'

        return val in ('true', '1', 'yes', 'on')

    except Exception:

        return True

    finally:

        if should_close:

            c.close()



def build_bill_story_thermal(bid: int = None, data: dict = None, show_urdu: bool = None, roll_mm: float = None, show_header: bool = None):

    if show_urdu is None:

        show_urdu = get_show_urdu_setting()

    if show_header is None:

        show_header = get_show_invoice_header_setting()
    if data is None:
        data = bill_detail(bid)
    b = data['bill']
    lines = data['lines']
    biz = get_business_profile()

    if roll_mm is None:
        roll_mm, _ = get_thermal_roll_settings()
    eff_roll, _, _, avail_w, scale = _thermal_metrics(roll_mm)

    styles = getSampleStyleSheet()
    N = styles['Normal']
    title_style = ParagraphStyle(
        'TTitle', parent=N, fontName='Helvetica-Bold',
        fontSize=round(11.5 * scale, 1), leading=round(13.5 * scale, 1),
        alignment=TA_CENTER, spaceBefore=0, spaceAfter=1
    )
    sub_style = ParagraphStyle(
        'TSub', parent=N, fontName='Helvetica',
        fontSize=round(7.5 * scale, 1), leading=round(9.5 * scale, 1),
        alignment=TA_CENTER, spaceBefore=0, spaceAfter=0.5
    )
    bold_style = ParagraphStyle(
        'TBold', parent=N, fontName='Helvetica-Bold',
        fontSize=round(7.8 * scale, 1), leading=round(9.8 * scale, 1),
        spaceBefore=0, spaceAfter=0
    )
    bold_right = ParagraphStyle('TBoldR', parent=bold_style, alignment=TA_RIGHT)
    norm_style = ParagraphStyle(
        'TNorm', parent=N, fontName='Helvetica',
        fontSize=round(7.3 * scale, 1), leading=round(9.2 * scale, 1),
        spaceBefore=0, spaceAfter=0
    )
    norm_right = ParagraphStyle('TNormR', parent=norm_style, alignment=TA_RIGHT)
    tot_left_style = ParagraphStyle(
        'TTotL', parent=N, fontName='Helvetica-Bold',
        fontSize=round(10.5 * scale, 1), leading=round(12.5 * scale, 1),
        alignment=TA_LEFT, spaceBefore=0, spaceAfter=0
    )
    tot_right_style = ParagraphStyle('TTotR', parent=tot_left_style, alignment=TA_RIGHT)
    canc_style = ParagraphStyle(
        'TCanc', parent=N, fontName='Helvetica-Bold',
        fontSize=round(9.5 * scale, 1), leading=round(11.5 * scale, 1),
        textColor=colors.HexColor('#B91C1C'), alignment=TA_CENTER,
        spaceBefore=2, spaceAfter=2
    )

    def make_divider():
        dt = Table([[""]], colWidths=[avail_w], rowHeights=[1])
        dt.setStyle(TableStyle([
            ('LINEABOVE', (0, 0), (-1, -1), 0.75, colors.HexColor('#64748b')),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        return dt

    story = []

    # Top header starts flush at top (spaceBefore=0)

    if show_header:

        story.append(Paragraph(f"<b>{escape(biz['name'].upper())}</b>", title_style))

        if biz.get('subtitle') or biz.get('address'):

            addr_line = " · ".join(filter(None, [biz.get('subtitle'), biz.get('address')]))

            story.append(Paragraph(escape(addr_line), sub_style))

        if biz.get('phone'):

            story.append(Paragraph(f"Phone: {escape(biz['phone'])}", sub_style))

    if b.get('status') == 'cancelled':

        story.append(Paragraph("*** CANCELLED ***", canc_style))

    if show_header or b.get('status') == 'cancelled':

        story.append(Spacer(1, 3))

        story.append(make_divider())

        story.append(Spacer(1, 3))

    # Metadata (Clean English Labels, proportional 52% / 48%)
    meta_data = [
        [Paragraph(f"<b>Bill #:</b> {escape(str(b.get('bill_no', '')))}", norm_style),
         Paragraph(f"<b>Date:</b> {escape(str(b.get('bill_date', ''))[:10])}", norm_right)],
        [Paragraph(f"<b>Customer:</b> {escape(str(b.get('customer', '')))}", norm_style),
         Paragraph(f"<b>Code:</b> {escape(str(b.get('cust_code', '')))}", norm_right)],
    ]
    if b.get('section') or b.get('order_booker'):
        meta_data.append([
            Paragraph(f"<b>Section:</b> {escape(str(b.get('section', '')))}", norm_style),
            Paragraph(f"<b>Booker:</b> {escape(str(b.get('order_booker', '')))}", norm_right)
        ])
    meta_style_cmds = [
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]
    if b.get('address'):
        addr_idx = len(meta_data)
        meta_data.append([
            Paragraph(f"<b>Address:</b> {escape(str(b.get('address', '')))}", norm_style),
            Paragraph("", norm_style)
        ])
        meta_style_cmds.append(('SPAN', (0, addr_idx), (1, addr_idx)))

    meta_t = Table(meta_data, colWidths=[avail_w * 0.52, avail_w * 0.48])
    meta_t.setStyle(TableStyle(meta_style_cmds))
    story.append(meta_t)
    story.append(Spacer(1, 3))
    story.append(make_divider())
    story.append(Spacer(1, 3))

    # Items table (Clean English Headers, proportional 46% / 16% / 18% / 20%)
    sku_max = 18 if eff_roll <= 62.0 else (26 if eff_roll <= 90.0 else 36)
    item_rows = [
        [Paragraph("<b>Item</b>", bold_style), Paragraph("<b>Qty</b>", bold_style),
         Paragraph("<b>Rate</b>", bold_right), Paragraph("<b>Total</b>", bold_right)]
    ]
    for l in lines:
        c_qty = float(l.get('ctn_qty') or 0)
        u_qty = float(l.get('unit_qty') or 0)
        if c_qty and u_qty:
            qty_str = f"{int(c_qty)}C {int(u_qty)}U"
        elif c_qty:
            qty_str = f"{int(c_qty)}C" if eff_roll <= 62.0 else f"{int(c_qty)} Ctn"
        else:
            qty_str = f"{int(u_qty)}U" if eff_roll <= 62.0 else f"{int(u_qty)} Pcs"
        rate_val = (l.get('carton_price') if c_qty > 0 and not u_qty else (l.get('unit_price') or l.get('carton_price'))) or 0
        rate_str = f"{float(rate_val):,.0f}"
        amt_str = f"{float(l.get('amount') or 0):,.0f}"
        desc = f"<b>{escape(str(l.get('brand', '')))}</b><br/>{escape(str(l.get('sku', ''))[:sku_max])}"
        item_rows.append([
            Paragraph(desc, norm_style),
            Paragraph(qty_str, norm_style),
            Paragraph(rate_str, norm_right),
            Paragraph(amt_str, bold_right)
        ])

    items_t = Table(
        item_rows,
        colWidths=[avail_w * 0.46, avail_w * 0.16, avail_w * 0.18, avail_w * 0.20]
    )
    items_t.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 1.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 0.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBELOW', (0, 0), (-1, 0), 0.5, colors.HexColor('#94a3b8')),
    ]))
    story.append(items_t)
    story.append(Spacer(1, 3))
    story.append(make_divider())
    story.append(Spacer(1, 3))

    # Grand Total (proportional 55% / 45%)
    grand_tot = float(b.get('grand_total') or 0)
    tot_t = Table([
        [Paragraph("<b>GRAND TOTAL:</b>", tot_left_style), Paragraph(f"<b>Rs. {grand_tot:,.0f}</b>", tot_right_style)]
    ], colWidths=[avail_w * 0.55, avail_w * 0.45])
    tot_t.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(tot_t)
    story.append(Spacer(1, 4))

    # Bottom Urdu Recovery Notice (Properly Shaped with arabic_reshaper + bidi, scaled to avail_w)
    if show_urdu:
        t_note = urdu_note_table(
            URDU_NOTE,
            avail_w,
            colors.HexColor('#0F172A'),
            colors.HexColor('#F8FAFC'),
            colors.HexColor('#CBD5E1'),
            font_size=max(5.5, round(7.0 * scale, 1)),
            leading=max(8.5, round(10.5 * scale, 1))
        )
        if t_note is not None:
            story.append(t_note)
            story.append(Spacer(1, 3))

    if biz.get('footer'):
        story.append(Paragraph(escape(biz['footer']), sub_style))
    story.append(Paragraph("WT Tools · Distribution POS", sub_style))

    return b, story

# =============================================================================
# RECOVERY FORMATOR BROWSER UPLOAD & DATA RELOCATION ENDPOINTS
# =============================================================================

@app.post('/api/recovery/upload-format')
async def upload_recovery_format(request: Request):
    raw = b''
    filename = 'report.xlsx'
    font_family = ''
    font_size = 12
    paper_size = 'A4'
    fit_to_page = True
    organize_by_date = True

    try:
        content_type = request.headers.get('content-type', '').lower()
        if 'multipart/form-data' in content_type:
            try:
                form = await request.form()
                file = form.get('file')
                if file:
                    raw = await file.read()
                    filename = os.path.basename(file.filename or 'report.xlsx')
                font_family = str(form.get('font_family', '')).strip()
                font_size = int(form.get('font_size', 12) or 12)
                paper_size = str(form.get('paper_size', 'A4'))
                fit_to_page = str(form.get('fit_to_page', 'true')).lower() in ('true', '1')
                organize_by_date = str(form.get('organize_by_date', 'true')).lower() in ('true', '1')
            except Exception as form_err:
                print(f"[RECOVERY UPLOAD] Form parsing fallback: {form_err}")

        # Fallback to direct raw body if multipart parsing yielded no data
        if not raw:
            raw = await request.body()
            filename = request.query_params.get('filename') or request.headers.get('x-filename') or 'report.xlsx'
            filename = os.path.basename(filename)

        if not raw:
            return JSONResponse({'success': False, 'detail': 'No file content received'}, status_code=400)

        temp_dir = os.path.join(EXPORTS_DIR, 'temp_recovery')
        os.makedirs(temp_dir, exist_ok=True)
        temp_path = os.path.join(temp_dir, filename)
        with open(temp_path, 'wb') as f:
            f.write(raw)

        base_rec_dir = get_recovery_base_dir()
        try:
            if filename.lower().endswith('.zip'):
                res = rec.format_zip_archive(
                    temp_path,
                    dest_dir=base_rec_dir,
                    organize_by_date=organize_by_date,
                    font_family=font_family or None,
                    font_size=font_size or None,
                    paper_size=paper_size or None,
                    fit_to_page=fit_to_page
                )
                succ = sum(1 for _, ok, _ in res if ok)
                if succ == 0:
                    err_msg = next((msg for _, ok, msg in res if not ok), 'No valid section Excel reports found in ZIP archive.')
                    return JSONResponse({'success': False, 'detail': err_msg, 'error': err_msg, 'formatted_count': 0, 'total': len(res)}, status_code=400)
                return {
                    'success': True,
                    'filename': filename,
                    'formatted_count': succ,
                    'success_count': succ,
                    'total': len(res)
                }
            else:
                out = rec.format_section_file(
                    temp_path,
                    dest_dir=base_rec_dir,
                    organize_by_date=organize_by_date,
                    font_family=font_family or None,
                    font_size=font_size or None,
                    paper_size=paper_size or None,
                    fit_to_page=fit_to_page
                )
                try:
                    os.startfile(os.path.normpath(out))
                except Exception:
                    pass
                return {
                    'success': True,
                    'filename': os.path.basename(out),
                    'path': out,
                    'formatted_count': 1,
                    'success_count': 1
                }
        finally:
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({'success': False, 'detail': f"Recovery formatting error: {str(e)}", 'error': str(e)}, status_code=400)

def _sanitize_relocate_target(raw_target: str):
    """Validate and safely scope master storage relocation paths away from drive/system roots."""
    text = (raw_target or '').strip().strip('"').strip("'")
    if not text:
        return '', 'Target storage folder cannot be empty.'
    if len(text) == 2 and text[1] == ':' and text[0].isalpha():
        text += '\\'
    if not os.path.isabs(text):
        return '', 'Target storage folder must be an absolute path.'
    path = os.path.normpath(text)
    drive, tail = os.path.splitdrive(path)
    if drive and not path.startswith('\\\\') and not os.path.exists(drive + '\\'):
        return '', f'Drive "{drive}" does not exist or is not accessible.'

    norm_case = os.path.normcase(path)
    for env_key in ('SystemRoot', 'WINDIR', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramW6432', 'PROGRAMDATA'):
        val = os.environ.get(env_key, '').strip()
        if val:
            sys_norm = os.path.normcase(os.path.normpath(val))
            if norm_case == sys_norm or norm_case.startswith(sys_norm + os.sep):
                return '', 'Cannot store WT Tools data inside Windows system or Program Files folders.'

    app_norm = os.path.normcase(os.path.normpath(APP_DIR))
    if norm_case == app_norm:
        return '', 'Cannot store relocated master data inside the WT Tools application executable folder.'

    home = os.path.expanduser('~')
    protected = {
        os.path.normcase(os.path.normpath(p))
        for p in (
            home,
            os.path.dirname(home) if home else '',
            os.environ.get('APPDATA', ''),
            os.environ.get('LOCALAPPDATA', ''),
            os.environ.get('OneDrive', ''),
            os.path.join(home, 'Downloads') if home else '',
            os.path.join(os.environ.get('OneDrive', ''), 'Downloads') if os.environ.get('OneDrive', '') else '',
            str(rec.get_windows_documents_folder()),
            os.path.join(home, 'Desktop') if home else '',
            os.path.join(os.environ.get('OneDrive', ''), 'Desktop') if os.environ.get('OneDrive', '') else '',
        )
        if p and str(p).strip()
    }
    is_unc_root = path.startswith('\\\\') and len([p for p in path.lstrip('\\').split('\\') if p]) <= 2
    if tail in ('', '\\', '/') or is_unc_root or norm_case in protected:
        if os.path.basename(path).lower() not in ('waseem_traders', 'wt_tools', 'wt_tools_data'):
            path = os.path.normpath(os.path.join(path, 'Waseem_Traders'))
    return path, ''


@app.post('/api/settings/relocate-data')
async def relocate_data_folder(request: Request):
    global DOCS_DIR, INVOICES_DIR, RECOVERY_DIR, EXPORTS_DIR, BACKUPS_DIR, DATA_DIR, DB, AUTH_FILE
    payload = {}
    try:
        raw_body = await request.body()
        if raw_body:
            payload = json.loads(raw_body.decode('utf-8')) or {}
    except Exception:
        payload = {}
    target = str(payload.get('target_dir', '')).strip()
    if not target:
        picked = pick_folder_native("Select New Master Storage Folder for WT Tools")
        if not picked:
            return {'cancelled': True, 'ok': False, 'success': False}
        target = picked.strip()
    target, target_err = _sanitize_relocate_target(target)
    if target_err:
        raise HTTPException(400, target_err)
    if not check_dir_writable(target):
        raise HTTPException(400, f'Target directory "{target}" is not writable or inaccessible')

    new_data_dir = os.path.join(target, 'Data')
    new_invoices_dir = os.path.join(target, 'Invoices')
    new_recovery_dir = os.path.join(target, 'Recovery_Reports')
    new_exports_dir = os.path.join(target, 'Exports')
    new_backups_dir = os.path.join(target, 'Backups')
    for d in (target, new_data_dir, new_invoices_dir, new_recovery_dir, new_exports_dir, new_backups_dir):
        os.makedirs(d, exist_ok=True)

    new_db = os.path.join(new_data_dir, 'manual_biller.db')
    new_auth = os.path.join(new_data_dir, 'admin_auth.json')

    import shutil
    count_after = 0
    if os.path.exists(DB):
        c = conn()
        count_before = c.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        c.close()
        if not (os.path.exists(new_db) and os.path.samefile(DB, new_db)):
            shutil.copy2(DB, new_db)
        c2 = sqlite3.connect(new_db)
        count_after = c2.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        c2.close()
        if count_before != count_after:
            raise HTTPException(500, 'Database copy verification failed count check')

    if os.path.exists(AUTH_FILE) and not (os.path.exists(new_auth) and os.path.samefile(AUTH_FILE, new_auth)):
        shutil.copy2(AUTH_FILE, new_auth)

    with open(CONFIG_STORAGE_FILE, 'w', encoding='utf-8') as f:
        json.dump({'base_data_dir': target, 'relocated_at': datetime.datetime.now().isoformat()}, f, indent=2)

    DOCS_DIR = target
    DATA_DIR = new_data_dir
    INVOICES_DIR = new_invoices_dir
    RECOVERY_DIR = new_recovery_dir
    EXPORTS_DIR = new_exports_dir
    BACKUPS_DIR = new_backups_dir
    DB = new_db
    AUTH_FILE = new_auth
    try:
        rec.DEFAULT_BASE_DIR = Path(new_recovery_dir)
    except Exception:
        pass
    try:
        paths.sync_autopilot_paths(target)
    except Exception:
        pass

    return {
        'ok': True,
        'success': True,
        'new_path': target,
        'new_storage_dir': target,
        'db_path': new_db,
        'bills_count': count_after
    }


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--server-only":
        import uvicorn
        port = int(sys.argv[2]) if len(sys.argv) > 2 else ACTIVE_PORT
        uvicorn.run(app, host="127.0.0.1", port=port)
    else:
        run_desktop()

