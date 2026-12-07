"""
Standalone CLI database merge utility for WT Tools.

Uses the shared db_merge engine so CLI merges and in-app Settings merges share
identical validation, schema compatibility, safety backups, and conflict rules.

Examples:
    py -3 Waseem_Traders_Suite/merge_db.py --source "backup db/manual_biller_2026-12-03_202429_manual.db" --dry-run
    py -3 Waseem_Traders_Suite/merge_db.py --source "backup db/manual_biller_2026-12-03_202429_manual.db" --mode outer-backup-wins
    py -3 Waseem_Traders_Suite/merge_db.py --source "backup.db" --target "path/to/manual_biller.db" --mode keep-current
"""

import argparse
import datetime
import json
import os
import sqlite3
import sys

SUITE_DIR = os.path.dirname(os.path.abspath(__file__))
if SUITE_DIR not in sys.path:
    sys.path.insert(0, SUITE_DIR)

import db_merge
import paths


MODE_ALIASES = {
    'keep-current': 'current_wins',
    'current_wins': 'current_wins',
    'keep_current': 'current_wins',
    'outer-backup-wins': 'backup_wins',
    'outer': 'backup_wins',
    'backup_wins': 'backup_wins',
    'backup-wins': 'backup_wins',
}


def default_target_db() -> str:
    return os.path.join(paths.DATA_DIR, 'manual_biller.db')


def create_safety_backup(target_db: str) -> str:
    backups_dir = os.path.join(paths.OUTPUT_ROOT, 'Backups')
    if not os.path.isdir(backups_dir):
        backups_dir = os.path.dirname(os.path.abspath(target_db))
    os.makedirs(backups_dir, exist_ok=True)
    ts = datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')
    backup_path = os.path.join(backups_dir, f'manual_biller_{ts}_pre_merge.db')
    src = sqlite3.connect(os.path.abspath(target_db), timeout=30.0)
    dst = sqlite3.connect(backup_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    verify = db_merge.open_readonly_sqlite(backup_path)
    try:
        qc = verify.execute('PRAGMA quick_check').fetchone()
        if not qc or qc[0] != 'ok':
            raise RuntimeError(f'Safety backup integrity check failed: {backup_path}')
    finally:
        verify.close()
    return backup_path


def run_merge(
    source_path: str,
    target_path: str = None,
    mode: str = 'keep-current',
    update_settings: bool = False,
    dry_run: bool = False,
) -> dict:
    norm_mode = MODE_ALIASES.get(str(mode or 'keep-current').strip().lower())
    if not norm_mode:
        raise ValueError(f'Unknown merge mode {mode!r}. Use keep-current or outer-backup-wins.')

    source_abs = os.path.abspath(source_path)
    target_abs = os.path.abspath(target_path or default_target_db())
    if not os.path.isfile(source_abs):
        raise FileNotFoundError(f'Source backup file not found: {source_abs}')
    if not os.path.isfile(target_abs):
        raise FileNotFoundError(f'Target database not found: {target_abs}')

    counts = db_merge.inspect_import_db(source_abs)
    target = sqlite3.connect(target_abs, timeout=30.0)
    target.row_factory = sqlite3.Row
    try:
        preview = db_merge.import_preview(source_abs, target, counts=counts)
        if dry_run:
            return {
                'ok': True,
                'dry_run': True,
                'source': source_abs,
                'target': target_abs,
                'requested_mode': norm_mode,
                **preview,
            }
        target.close()
        safety_path = create_safety_backup(target_abs)
        target = sqlite3.connect(target_abs, timeout=30.0)
        target.row_factory = sqlite3.Row
        result = db_merge.merge_databases(
            source_abs,
            target,
            mode=norm_mode,
            update_settings=update_settings,
        )
        result['source'] = source_abs
        result['target'] = target_abs
        result['safety_backup'] = safety_path
        result['preview'] = preview
        return result
    finally:
        target.close()


def main():
    parser = argparse.ArgumentParser(description='Merge a WT Tools SQLite backup into the target database.')
    parser.add_argument('--source', required=True, help='Path to the backup .db/.sqlite file to import')
    parser.add_argument('--target', default=None, help='Path to target manual_biller.db (defaults to active live DB)')
    parser.add_argument(
        '--mode',
        default='keep-current',
        choices=sorted(MODE_ALIASES.keys()),
        help='keep-current (add missing only) or outer-backup-wins (keep live-only + add missing + update matching conflicts from backup)',
    )
    parser.add_argument(
        '--update-settings',
        action='store_true',
        help='In outer-backup-wins mode, also overwrite existing app_settings keys from the backup',
    )
    parser.add_argument('--dry-run', action='store_true', help='Preview counts and conflicts without modifying target DB')
    args = parser.parse_args()

    out = run_merge(
        source_path=args.source,
        target_path=args.target,
        mode=args.mode,
        update_settings=args.update_settings,
        dry_run=args.dry_run,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
