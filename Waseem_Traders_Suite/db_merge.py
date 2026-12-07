"""Shared SQLite database inspection, preview, and dual-mode merge helpers for WT Tools."""

import os
import sqlite3
import urllib.parse


VALID_MERGE_MODES = ('current_wins', 'backup_wins')
CORE_REQUIRED_TABLES = {'bills', 'bill_lines', 'products'}
PREVIEW_COUNT_TABLES = (
    'bills', 'bill_lines', 'customers', 'products',
    'outlets', 'sections', 'bookers', 'brands', 'companies', 'sku_packs', 'audit_log'
)
BILL_SYNC_COLS = (
    'bill_date', 'customer', 'address', 'grand_total', 'source',
    'company', 'section', 'order_booker', 'cust_code',
    'status', 'delivered_at', 'cancelled_at', 'cancel_reason',
)


def open_readonly_sqlite(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(f'file:{urllib.parse.quote(os.path.abspath(path))}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    return con


def _table_set(con: sqlite3.Connection) -> set:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _table_cols(con: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}


def inspect_import_db(path: str) -> dict:
    """Validate SQLite integrity & core WT Tools tables (customers/companies optional)."""
    src = open_readonly_sqlite(path)
    try:
        qc = src.execute('PRAGMA quick_check').fetchone()
        if not qc or qc[0] != 'ok':
            raise ValueError('The selected file failed SQLite integrity verification.')
        tables = _table_set(src)
        if not CORE_REQUIRED_TABLES.issubset(tables):
            raise ValueError('This file is not a compatible WT Tools database backup.')
        return {
            name: int(src.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            for name in PREVIEW_COUNT_TABLES if name in tables
        }
    finally:
        src.close()


def _bill_differs(src_row: sqlite3.Row, dst_row: sqlite3.Row, common_cols: list) -> bool:
    for col in common_cols:
        if src_row[col] != dst_row[col]:
            return True
    return False


def _lines_signature(rows: list) -> list:
    return [
        (
            r['sr_no'], r['brand'], r['sku'],
            r['carton_price'], r['unit_price'], r['ctn_qty'], r['unit_qty'], r['amount']
        )
        for r in rows
    ]


def import_preview(path: str, current: sqlite3.Connection, counts: dict = None) -> dict:
    """Summarize backup record counts, matching keys, and differing bill conflicts."""
    counts = counts or inspect_import_db(path)
    source = open_readonly_sqlite(path)
    try:
        src_tables = _table_set(source)
        cur_tables = _table_set(current)
        checks = {
            'bills': ('bill_no', 'bill_no'),
            'products': ('sku', 'sku'),
            'customers': ('name', 'name'),
            'brands': ('name', 'name'),
            'companies': ('name', 'name'),
        }
        conflicts = {}
        for table, (src_col, cur_col) in checks.items():
            if table not in src_tables:
                continue
            if table not in cur_tables:
                conflicts[table] = 0
                continue
            old_vals = [r[0] for r in source.execute(f'SELECT "{src_col}" FROM "{table}"')]
            live_vals = {str(r[0] or '').strip().casefold() for r in current.execute(f'SELECT "{cur_col}" FROM "{table}"')}
            conflicts[table] = sum(1 for v in old_vals if str(v or '').strip().casefold() in live_vals)

        for tbl, cols in (
            ('outlets', ('name', 'company', 'cust_code')),
            ('sections', ('name', 'company')),
            ('bookers', ('name', 'code')),
        ):
            if tbl in src_tables and tbl in cur_tables:
                s_cols = _table_cols(source, tbl)
                c_cols = _table_cols(current, tbl)
                use_cols = [c for c in cols if c in s_cols and c in c_cols]
                if use_cols:
                    sel = ','.join(f'COALESCE("{c}", "")' for c in use_cols)
                    live_set = {
                        tuple(str(v).strip().casefold() for v in r)
                        for r in current.execute(f'SELECT {sel} FROM "{tbl}"')
                    }
                    src_rows = source.execute(f'SELECT {sel} FROM "{tbl}"')
                    conflicts[tbl] = sum(
                        1 for r in src_rows
                        if tuple(str(v).strip().casefold() for v in r) in live_set
                    )

        differing_bills = 0
        if 'bills' in src_tables and 'bills' in cur_tables:
            s_bill_cols = _table_cols(source, 'bills')
            c_bill_cols = _table_cols(current, 'bills')
            cmp_cols = [c for c in BILL_SYNC_COLS if c in s_bill_cols and c in c_bill_cols]
            cur_bills = {r['bill_no']: r for r in current.execute('SELECT * FROM bills')}
            for sr in source.execute('SELECT * FROM bills'):
                cr = cur_bills.get(sr['bill_no'])
                if cr is not None and _bill_differs(sr, cr, cmp_cols):
                    differing_bills += 1

        return {
            'counts': counts,
            'conflicts': conflicts,
            'differing_bills': differing_bills,
            'policy': (
                'Choose Keep Existing (add missing only) or Outer Merge '
                '(keep current-only records, add missing, and update matching records from this backup).'
            ),
        }
    finally:
        source.close()


def merge_databases(
    source_path: str,
    target: sqlite3.Connection,
    mode: str = 'current_wins',
    update_settings: bool = False,
) -> dict:
    """
    Merge records from source_path into target SQLite connection inside a transaction.

    mode='current_wins': Keep existing matching records untouched; insert missing records.
    mode='backup_wins' : Full outer merge — keep target-only records, add missing backup records,
                         and update matching conflicts from backup (excluding app_settings unless update_settings=True).
    """
    mode = str(mode or 'current_wins').strip().lower()
    if mode not in VALID_MERGE_MODES:
        raise ValueError(f'Unsupported merge mode: {mode}')

    source = open_readonly_sqlite(source_path)
    added = {}
    updated = {}

    def source_rows(table: str) -> list:
        try:
            return source.execute(f'SELECT * FROM "{table}"').fetchall()
        except sqlite3.Error:
            return []

    target_tables = _table_set(target)
    target_cols_cache = {t: _table_cols(target, t) for t in target_tables}

    def insert_row(table: str, row, omit=('id',)) -> bool:
        t_cols = target_cols_cache.get(table, set())
        keys = row.keys() if hasattr(row, 'keys') else list(row.keys())
        values = {k: row[k] for k in keys if k not in omit and k in t_cols}
        if not values:
            return False
        cols = list(values)
        target.execute(
            f'INSERT OR IGNORE INTO "{table}" ({",".join(chr(34)+x+chr(34) for x in cols)}) '
            f'VALUES ({",".join("?" for _ in cols)})',
            [values[k] for k in cols],
        )
        return target.execute('SELECT changes()').fetchone()[0] == 1

    try:
        target.execute('BEGIN IMMEDIATE')
        src_tables = _table_set(source)
        src_cols = {t: _table_cols(source, t) for t in src_tables}

        # 1. Brands
        added['brands'] = 0
        updated['brands'] = 0
        if 'brands' in src_tables and 'brands' in target_tables:
            for row in source_rows('brands'):
                added['brands'] += int(insert_row('brands', row))

        # 2. Products (keyed on sku)
        added['products'] = 0
        updated['products'] = 0
        if 'products' in src_tables and 'products' in target_tables:
            p_cols = [c for c in ('brand', 'carton_price', 'unit_price', 'active') if c in src_cols['products'] and c in target_cols_cache['products']]
            for row in source_rows('products'):
                sku_val = str(row['sku'] or '').strip()
                if not sku_val:
                    continue
                existing = target.execute(
                    'SELECT * FROM products WHERE LOWER(TRIM(sku))=LOWER(TRIM(?)) LIMIT 1', (sku_val,)
                ).fetchone()
                if not existing:
                    added['products'] += int(insert_row('products', row))
                elif mode == 'backup_wins' and p_cols:
                    if any(row[c] != existing[c] for c in p_cols):
                        sets = ', '.join(f'"{c}"=?' for c in p_cols)
                        target.execute(
                            f'UPDATE products SET {sets} WHERE id=?',
                            [row[c] for c in p_cols] + [existing['id']],
                        )
                        updated['products'] += 1

        # 3. Companies (from companies table + derived from bills/sections/outlets)
        added['companies'] = 0
        updated['companies'] = 0
        if 'companies' in target_tables:
            company_names = []
            seen_comp = set()
            if 'companies' in src_tables:
                for row in source_rows('companies'):
                    nm = str(row['name'] or '').strip()
                    if nm and nm.casefold() not in seen_comp:
                        seen_comp.add(nm.casefold())
                        company_names.append((nm, row))
            for tbl in ('bills', 'sections', 'outlets'):
                if tbl in src_tables and 'company' in src_cols.get(tbl, set()):
                    for r in source.execute(f'SELECT DISTINCT company FROM "{tbl}" WHERE TRIM(COALESCE(company,""))<>""'):
                        nm = str(r[0] or '').strip()
                        if nm and nm.casefold() not in seen_comp:
                            seen_comp.add(nm.casefold())
                            company_names.append((nm, {'name': nm}))
            for nm, row_obj in company_names:
                existing = target.execute('SELECT id FROM companies WHERE name=? COLLATE NOCASE', (nm,)).fetchone()
                if not existing:
                    target.execute('INSERT OR IGNORE INTO companies(name) VALUES(?)', (nm,))
                    if target.execute('SELECT changes()').fetchone()[0] == 1:
                        added['companies'] += 1

        # 4. Customers
        added['customers'] = 0
        updated['customers'] = 0
        if 'customers' in src_tables and 'customers' in target_tables:
            cust_upd_cols = [c for c in ('address', 'phone', 'notes') if c in src_cols['customers'] and c in target_cols_cache['customers']]
            for row in source_rows('customers'):
                nm = str(row['name'] or '').strip()
                if not nm:
                    continue
                existing = target.execute('SELECT * FROM customers WHERE name=? COLLATE NOCASE', (nm,)).fetchone()
                if not existing:
                    added['customers'] += int(insert_row('customers', row))
                elif mode == 'backup_wins' and cust_upd_cols:
                    changes = {c: row[c] for c in cust_upd_cols if str(row[c] or '').strip() and row[c] != existing[c]}
                    if changes:
                        sets = ', '.join(f'"{c}"=?' for c in changes)
                        target.execute(
                            f'UPDATE customers SET {sets} WHERE id=?',
                            list(changes.values()) + [existing['id']],
                        )
                        updated['customers'] += 1

        # 5. Bookers (remapping old ID -> target ID)
        added['bookers'] = 0
        updated['bookers'] = 0
        booker_map = {}
        if 'bookers' in src_tables and 'bookers' in target_tables:
            b_upd_cols = [c for c in ('phone', 'notes') if c in src_cols['bookers'] and c in target_cols_cache['bookers']]
            for row in source_rows('bookers'):
                old_id = row['id']
                booker_code = row['code'] if 'code' in row.keys() else ''
                existing = target.execute(
                    'SELECT * FROM bookers WHERE LOWER(TRIM(name))=LOWER(TRIM(?)) AND COALESCE(code,\'\')=COALESCE(?,\'\') ORDER BY id LIMIT 1',
                    (row['name'], booker_code),
                ).fetchone()
                if existing:
                    booker_map[old_id] = existing['id']
                    if mode == 'backup_wins' and b_upd_cols:
                        changes = {c: row[c] for c in b_upd_cols if row[c] != existing[c]}
                        if changes:
                            sets = ', '.join(f'"{c}"=?' for c in changes)
                            target.execute(f'UPDATE bookers SET {sets} WHERE id=?', list(changes.values()) + [existing['id']])
                            updated['bookers'] += 1
                else:
                    added['bookers'] += int(insert_row('bookers', row))
                    found = target.execute(
                        'SELECT id FROM bookers WHERE LOWER(TRIM(name))=LOWER(TRIM(?)) AND COALESCE(code,\'\')=COALESCE(?,\'\') ORDER BY id DESC LIMIT 1',
                        (row['name'], booker_code),
                    ).fetchone()
                    if found:
                        booker_map[old_id] = found['id']

        # 6. Sections (remapping old ID -> target ID and booker_id)
        added['sections'] = 0
        updated['sections'] = 0
        section_map = {}
        if 'sections' in src_tables and 'sections' in target_tables:
            s_cols = src_cols.get('sections', set())
            for row in source_rows('sections'):
                old_booker_id = row['booker_id'] if 'booker_id' in s_cols else None
                booker_id = booker_map.get(old_booker_id) if old_booker_id else None
                company = row['company'] if 'company' in s_cols else ''
                existing = target.execute(
                    'SELECT id, booker_id FROM sections WHERE name=? COLLATE NOCASE AND company=? COLLATE NOCASE',
                    (row['name'], company),
                ).fetchone()
                if not existing:
                    target.execute('INSERT OR IGNORE INTO sections(name,company,booker_id) VALUES(?,?,?)', (row['name'], company, booker_id))
                    if target.execute('SELECT changes()').fetchone()[0]:
                        added['sections'] += 1
                    found = target.execute(
                        'SELECT id FROM sections WHERE name=? COLLATE NOCASE AND company=? COLLATE NOCASE',
                        (row['name'], company),
                    ).fetchone()
                    if found:
                        section_map[row['id']] = found['id']
                else:
                    section_map[row['id']] = existing['id']
                    if mode == 'backup_wins' and booker_id is not None and booker_id != existing['booker_id']:
                        target.execute('UPDATE sections SET booker_id=? WHERE id=?', (booker_id, existing['id']))
                        updated['sections'] += 1

        # 7. Outlets
        added['outlets'] = 0
        updated['outlets'] = 0
        if 'outlets' in src_tables and 'outlets' in target_tables:
            outlet_upd_cols = [
                c for c in ('channel', 'visit_day', 'owner', 'phone', 'address', 'section_id', 'notes')
                if c in target_cols_cache['outlets']
            ]
            for row in source_rows('outlets'):
                old_section_id = row['section_id'] if 'section_id' in row.keys() else None
                section_id = section_map.get(old_section_id) if old_section_id else None
                vals = {k: row[k] for k in row.keys() if k not in ('id', 'section_id')}
                vals['section_id'] = section_id
                company = row['company'] if 'company' in row.keys() else ''
                cust_code = row['cust_code'] if 'cust_code' in row.keys() else ''
                existing = target.execute(
                    'SELECT * FROM outlets WHERE LOWER(TRIM(name))=LOWER(TRIM(?)) '
                    'AND LOWER(TRIM(COALESCE(company,\'\')))=LOWER(TRIM(COALESCE(?,\'\'))) '
                    'AND COALESCE(cust_code,\'\')=COALESCE(?,\'\')',
                    (row['name'], company, cust_code),
                ).fetchone()
                if not existing:
                    added['outlets'] += int(insert_row('outlets', vals, omit=()))
                elif mode == 'backup_wins':
                    changes = {}
                    for c in outlet_upd_cols:
                        if c == 'section_id':
                            if section_id is not None and section_id != existing['section_id']:
                                changes[c] = section_id
                        elif c in row.keys() and row[c] != existing[c]:
                            changes[c] = row[c]
                    if changes:
                        sets = ', '.join(f'"{c}"=?' for c in changes)
                        target.execute(f'UPDATE outlets SET {sets} WHERE id=?', list(changes.values()) + [existing['id']])
                        updated['outlets'] += 1

        # 8. Bills & Bill Lines
        added['bills'] = 0
        updated['bills'] = 0
        added['bill_lines'] = 0
        updated['bill_lines'] = 0
        bill_id_map = {}
        changed_customers = set()

        src_lines_by_bid = {}
        if 'bill_lines' in src_tables:
            for lrow in source.execute('SELECT * FROM bill_lines ORDER BY bill_id, sr_no, id'):
                src_lines_by_bid.setdefault(lrow['bill_id'], []).append(lrow)

        bill_sync_cols = [c for c in BILL_SYNC_COLS if c in src_cols.get('bills', set()) and c in target_cols_cache.get('bills', set())]

        for row in source_rows('bills'):
            old_bid = row['id']
            exists = target.execute('SELECT * FROM bills WHERE bill_no=?', (row['bill_no'],)).fetchone()
            if not exists:
                if insert_row('bills', row):
                    added['bills'] += 1
                    new_row = target.execute('SELECT id FROM bills WHERE bill_no=?', (row['bill_no'],)).fetchone()
                    if new_row:
                        new_bid = new_row['id']
                        bill_id_map[old_bid] = new_bid
                        if row['customer']:
                            changed_customers.add(str(row['customer']).strip())
                        for lrow in src_lines_by_bid.get(old_bid, []):
                            lvals = {k: lrow[k] for k in lrow.keys() if k not in ('id', 'bill_id')}
                            lvals['bill_id'] = new_bid
                            added['bill_lines'] += int(insert_row('bill_lines', lvals, omit=()))
            else:
                tgt_bid = exists['id']
                bill_id_map[old_bid] = tgt_bid
                if mode == 'backup_wins':
                    hdr_changed = _bill_differs(row, exists, bill_sync_cols)
                    src_lines = src_lines_by_bid.get(old_bid, [])
                    tgt_lines = target.execute('SELECT * FROM bill_lines WHERE bill_id=? ORDER BY sr_no, id', (tgt_bid,)).fetchall()
                    lines_changed = bool(src_lines) and _lines_signature(src_lines) != _lines_signature(tgt_lines)

                    if hdr_changed and bill_sync_cols:
                        sets = ', '.join(f'"{c}"=?' for c in bill_sync_cols)
                        target.execute(
                            f'UPDATE bills SET {sets} WHERE id=?',
                            [row[c] for c in bill_sync_cols] + [tgt_bid],
                        )
                        updated['bills'] += 1
                        if exists['customer']:
                            changed_customers.add(str(exists['customer']).strip())
                        if row['customer']:
                            changed_customers.add(str(row['customer']).strip())

                    if lines_changed:
                        target.execute('DELETE FROM bill_lines WHERE bill_id=?', (tgt_bid,))
                        for lrow in src_lines:
                            lvals = {k: lrow[k] for k in lrow.keys() if k not in ('id', 'bill_id')}
                            lvals['bill_id'] = tgt_bid
                            if insert_row('bill_lines', lvals, omit=()):
                                updated['bill_lines'] += 1

        # 9. SKU Packs
        added['sku_packs'] = 0
        updated['sku_packs'] = 0
        if 'sku_packs' in src_tables and 'sku_packs' in target_tables:
            pack_cols = [c for c in ('brand', 'sku', 'pieces', 'unit_g', 'updated_at') if c in src_cols['sku_packs'] and c in target_cols_cache['sku_packs']]
            for row in source_rows('sku_packs'):
                existing = target.execute('SELECT * FROM sku_packs WHERE key=?', (row['key'],)).fetchone()
                if not existing:
                    added['sku_packs'] += int(insert_row('sku_packs', row, omit=()))
                elif mode == 'backup_wins' and pack_cols:
                    if any(row[c] != existing[c] for c in pack_cols):
                        sets = ', '.join(f'"{c}"=?' for c in pack_cols)
                        target.execute(f'UPDATE sku_packs SET {sets} WHERE key=?', [row[c] for c in pack_cols] + [row['key']])
                        updated['sku_packs'] += 1

        # 10. App Settings (keep current settings protected unless update_settings=True)
        added['app_settings'] = 0
        updated['app_settings'] = 0
        if 'app_settings' in src_tables and 'app_settings' in target_tables:
            for row in source_rows('app_settings'):
                existing = target.execute('SELECT value FROM app_settings WHERE key=?', (row['key'],)).fetchone()
                if not existing:
                    added['app_settings'] += int(insert_row('app_settings', row, omit=()))
                elif mode == 'backup_wins' and update_settings and row['value'] != existing['value']:
                    target.execute('UPDATE app_settings SET value=? WHERE key=?', (row['value'], row['key']))
                    updated['app_settings'] += 1

        # 11. Audit Log (deduplicated)
        added['audit_log'] = 0
        updated['audit_log'] = 0
        if 'audit_log' in src_tables and 'audit_log' in target_tables:
            existing_audit = {
                (r['at'] or '', r['action'] or '', r['bill_no'] or '', r['detail'] or '')
                for r in target.execute('SELECT at, action, bill_no, detail FROM audit_log')
            }
            for row in source_rows('audit_log'):
                sig = (row['at'] or '', row['action'] or '', row['bill_no'] or '', row['detail'] or '')
                if sig in existing_audit:
                    continue
                vals = {k: row[k] for k in row.keys() if k != 'id'}
                if vals.get('bill_id') in bill_id_map:
                    vals['bill_id'] = bill_id_map[vals['bill_id']]
                if insert_row('audit_log', vals, omit=()):
                    added['audit_log'] += 1
                    existing_audit.add(sig)

        # 12. Rebuild customer aggregate metrics for added/updated customers
        if 'customers' in target_tables:
            for customer_name in changed_customers:
                if not customer_name:
                    continue
                stats = target.execute(
                    '''SELECT COUNT(*) AS cnt, ROUND(COALESCE(SUM(grand_total),0),2) AS spent,
                       COALESCE(MAX(bill_date),'') AS last_dt FROM bills
                       WHERE LOWER(TRIM(customer))=LOWER(TRIM(?)) AND COALESCE(status,'delivered')<>'cancelled' ''',
                    (customer_name,),
                ).fetchone()
                cur_upd = target.execute(
                    'UPDATE customers SET total_bills=?,total_spent=?,last_bill_date=? WHERE name=? COLLATE NOCASE',
                    (stats['cnt'], stats['spent'], stats['last_dt'], customer_name),
                )
                if not cur_upd.rowcount and stats['cnt']:
                    target.execute(
                        'INSERT OR IGNORE INTO customers(name,total_bills,total_spent,last_bill_date) VALUES(?,?,?,?)',
                        (customer_name, stats['cnt'], stats['spent'], stats['last_dt']),
                    )

        target.commit()
    except Exception:
        target.rollback()
        raise
    finally:
        source.close()

    return {
        'ok': True,
        'mode': mode,
        'added': added,
        'updated': updated,
        'policy': (
            'Outer merge complete: live-only records stayed intact, missing backup records were added, and matching conflicts were updated from the backup.'
            if mode == 'backup_wins'
            else 'Existing bills and master records were kept when keys matched; missing data was added.'
        ),
    }
