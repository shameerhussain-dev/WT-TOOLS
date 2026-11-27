"""
=============================================================================
WASEEM TRADERS TANDA - SALESMAN RECOVERY REPORT ENGINE
=============================================================================
Transforms raw section financial reports into streamlined, field-ready 
5-column Recovery Reports with:
  1. Sequential Order numbering (1, 2, 3... N).
  2. Crisp solid black border lines and blank write-in cells for salesmen.
  3. Center-aligned Row 9 Shopwise Breakdown & Center-aligned Row 10 Headings.
  4. Dynamic auto-sizing for Column B (Shop Name) to perfectly display long
     bilingual (Urdu/English) names without clipping or wrapping.
  5. Slim, optimized Column A (width 8) for table data, separating Rows 1-9
     widths from Rows 10+ to maximize printable horizontal space.
  6. Clean integer remaining balances (no decimal zeros like 100.16 -> 100).
  7. Merged Columns A & B in the Total row (no dividing vertical border).
  8. Saveable font family selection (dropdown + direct custom entry) & default font size 12.
  9. Custom paper size (A4, A3, Letter, Legal) & 1-page width print optimization.
 10. Default Windows Explorer Documents\\Recovery storage with date subfolders.
 11. Automatic deletion of date subfolders older than 7 days.
 12. Safe ZIP extraction & dynamic bulk detection for incoming ERP exports.
=============================================================================
"""

import os
import sys
import re
import json
import zipfile
import tempfile
import shutil
from datetime import datetime
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# Styling Constants
COLOR_BREAKDOWN_FILL = "FFD1D5DB"  # Gray-300
COLOR_HEADER_FILL = "FFE5E7EB"     # Gray-200

# Solid Black Borders
BORDER_BLACK_THIN = Border(
    left=Side(style='thin', color='FF000000'),
    right=Side(style='thin', color='FF000000'),
    top=Side(style='thin', color='FF000000'),
    bottom=Side(style='thin', color='FF000000')
)

BORDER_TOTAL = Border(
    left=Side(style='thin', color='FF000000'),
    right=Side(style='thin', color='FF000000'),
    top=Side(style='thin', color='FF000000'),
    bottom=Side(style='double', color='FF000000')
)

def get_windows_documents_folder() -> Path:
    """
    Returns the real Windows Explorer 'Documents' folder.
    Accurately handles OneDrive redirection via Windows Registry.
    """
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        )
        personal_path, _ = winreg.QueryValueEx(key, "Personal")
        winreg.CloseKey(key)
        expanded_path = os.path.expandvars(personal_path)
        if os.path.exists(expanded_path):
            return Path(expanded_path)
    except Exception:
        pass
    onedrive_docs = Path.home() / "OneDrive" / "Documents"
    if onedrive_docs.exists():
        return onedrive_docs
    return Path.home() / "Documents"


def get_windows_desktop_folder() -> Path:
    """
    Returns the real Windows Explorer 'Desktop' folder (handling OneDrive redirection).
    """
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        )
        desktop_path, _ = winreg.QueryValueEx(key, "Desktop")
        winreg.CloseKey(key)
        expanded_path = os.path.expandvars(desktop_path)
        if os.path.exists(expanded_path):
            return Path(expanded_path)
    except Exception:
        pass
    onedrive_desk = Path.home() / "OneDrive" / "Desktop"
    if onedrive_desk.exists():
        return onedrive_desk
    return Path.home() / "Desktop"


def get_windows_downloads_folder() -> Path:
    """
    Returns the real Windows Explorer 'Downloads' folder via User Shell Folders GUID.
    """
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        )
        dl_path, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
        winreg.CloseKey(key)
        expanded_path = os.path.expandvars(dl_path)
        if os.path.exists(expanded_path):
            return Path(expanded_path)
    except Exception:
        pass
    return Path.home() / "Downloads"


# Configuration File for User Preferences
def _get_writable_config_path() -> Path:
    if getattr(sys, 'frozen', False):
        p = Path(sys.executable).parent / "formator_config.json"
        try:
            p.touch(exist_ok=True)
            return p
        except Exception:
            docs = Path(get_windows_documents_folder()) / "Waseem_Traders" / "Data"
            docs.mkdir(parents=True, exist_ok=True)
            return docs / "formator_config.json"
    return Path(__file__).parent / "formator_config.json"

CONFIG_FILE = _get_writable_config_path()

FONTS_LIST = [
    "Jameel Noori Nastaleeq",
    "Jameel Noori Nastal",
    "Calibri",
    "Segoe UI",
    "Arial",
    "Aptos",
    "Tahoma",
    "Verdana",
    "Trebuchet MS",
    "Century Gothic",
    "Times New Roman",
    "Georgia",
    "Consolas",
    "Courier New",
    "Noto Nastaliq Urdu",
    "Urdu Typesetting",
    "Dubai"
]

SIZES_LIST = [8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20]

def sanitize_filename(name: str, max_len: int = 100) -> str:
    """
    Sanitizes raw section name or string into a valid, safe Windows filename.
    - Replaces slashes (/ and \\) with underscores to prevent treating them as nested subfolders
    - Removes illegal Windows characters: < > : \" | ? *
    - Replaces consecutive dots (...) with a single underscore
    - Normalizes multiple spaces / underscores to single underscores
    - Strips leading/trailing dots, spaces, and underscores
    - Restricts length to prevent exceeding Windows MAX_PATH (260 chars)
    """
    if not name:
        return "Section"
    
    clean = str(name).strip()
    clean = re.sub(r'[\\/]+', '_', clean)
    clean = re.sub(r'[<>:"|?*]+', '', clean)
    clean = re.sub(r'[\x00-\x1f\x7f]', '', clean)
    clean = re.sub(r'\.{2,}', '_', clean)
    clean = clean.replace(' ', '_')
    clean = re.sub(r'_+', '_', clean)
    clean = clean.strip('. _-')
    
    if len(clean) > max_len:
        clean = clean[:max_len].rstrip('. _-')
        
    return clean or "Section"

DEFAULT_BASE_DIR = get_windows_documents_folder() / "Recovery"

def load_config() -> dict:
    default_cfg = {
        "base_save_dir": str(DEFAULT_BASE_DIR),
        "organize_by_date": True,
        "font_family": "Segoe UI",
        "font_size": 12,
        "paper_size": "A4",
        "fit_to_page": True
    }
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                default_cfg.update(data)
        except Exception:
            pass
    if default_cfg.get("font_size") == 11:
        default_cfg["font_size"] = 12
    return default_cfg

def save_config(cfg: dict):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass

def cleanup_old_recovery_folders(base_dir: Path, max_age_days: int = 7) -> list:
    """
    Scans base_dir for date-named folders (YYYY-MM-DD) and automatically deletes
    any folders older than max_age_days (1 week).
    """
    deleted = []
    if not base_dir.exists():
        return deleted
        
    today = datetime.now().date()
    for item in base_dir.iterdir():
        if item.is_dir():
            try:
                folder_date = datetime.strptime(item.name, "%Y-%m-%d").date()
                if (today - folder_date).days > max_age_days:
                    shutil.rmtree(item, ignore_errors=True)
                    deleted.append(item.name)
            except ValueError:
                pass
    return deleted

def get_effective_output_dir(base_dir: str = None, organize_by_date: bool = None) -> Path:
    cfg = load_config()
    b_dir = Path(base_dir if base_dir else cfg.get("base_save_dir", str(DEFAULT_BASE_DIR)))
    by_date = organize_date_var = organize_by_date if organize_by_date is not None else cfg.get("organize_by_date", True)
    
    if by_date:
        cleanup_old_recovery_folders(b_dir, max_age_days=7)
        today_str = datetime.now().strftime("%Y-%m-%d")
        effective_dir = b_dir / today_str
    else:
        effective_dir = b_dir
        
    effective_dir.mkdir(parents=True, exist_ok=True)
    return effective_dir

def open_in_file_manager(folder_path: str):
    """Opens the specified folder in Windows Explorer."""
    path = os.path.abspath(folder_path)
    if os.path.exists(path):
        os.startfile(path)


def format_section_file(src_path: str, dest_dir: str = None, organize_by_date: bool = None,
                        font_family: str = None, font_size: int = None,
                        paper_size: str = None, fit_to_page: bool = None) -> str:
    """
    Transforms a single section report Excel file into the 5-column recovery format.
    """
    cfg = load_config()
    font_name = str(font_family or cfg.get("font_family", "Segoe UI")).strip()
    if not font_name:
        font_name = "Segoe UI"
        
    try:
        base_sz = int(font_size or cfg.get("font_size", 12))
    except Exception:
        base_sz = 12
        
    chosen_paper = paper_size or cfg.get("paper_size", "A4")
    do_fit = fit_to_page if fit_to_page is not None else cfg.get("fit_to_page", True)

    src_file = Path(src_path)
    src_wb = openpyxl.load_workbook(str(src_file), data_only=True)
    try:
        src_ws = src_wb.active

        def _is_total_marker(v) -> bool:
            s = str(v or "").strip().upper()
            return s == "TOTAL" or s.startswith("TOTAL ") or s.startswith("TOTAL:") or s.startswith("GRAND TOTAL")

        def _resolve_recovery_columns(ws):
            """Locate header row and (shop_col, remaining_col) dynamically; fallback to (10, 2, 6)."""
            for r in range(1, min(ws.max_row, 30) + 1):
                heads = {}
                for c in range(1, ws.max_column + 1):
                    v = ws.cell(r, c).value
                    if isinstance(v, str) and v.strip():
                        heads[c] = v.strip().lower()
                c_shop = next((c for c, t in heads.items() if any(k in t for k in ('shop name', 'shop', 'customer'))), None)
                c_rem = next((c for c, t in heads.items() if 'remaining' in t or 'balance' in t), None)
                if c_shop and c_rem:
                    return r, c_shop, c_rem
            return 10, 2, 6

        src_header_row, c_shop_src, c_rem_src = _resolve_recovery_columns(src_ws)
        src_data_start = src_header_row + 1

        # Determine total row (check BOTH Column 1 and Column 2 cleanly)
        total_row = None
        for r in range(src_data_start, src_ws.max_row + 1):
            if _is_total_marker(src_ws.cell(r, 1).value) or _is_total_marker(src_ws.cell(r, 2).value) or _is_total_marker(src_ws.cell(r, c_shop_src).value):
                total_row = r
                break

        if not total_row:
            total_row = src_ws.max_row + 1
        total_row = max(total_row, src_data_start)
        row_offset = 11 - src_data_start
        dest_total_row = total_row + row_offset

        dest_wb = openpyxl.Workbook()
        dest_ws = dest_wb.active
        dest_ws.title = "Recovery Report"
        dest_ws.views.sheetView[0].showGridLines = True

        # 1. Company Header (Rows 1-3)
        for r, size_offset, bold in [(1, 4, True), (2, 2, True), (3, 0, False)]:
            val = src_ws.cell(r, 1).value
            cell = dest_ws.cell(r, 1, val)
            cell.font = Font(name=font_name, size=base_sz + size_offset, bold=bold)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
            dest_ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
            dest_ws.row_dimensions[r].height = 24 if r == 1 else 20
            
        dest_ws.row_dimensions[4].height = 10  # Spacer
        
        # 2. Metadata Information (Rows 5-7) - Merged A:E
        for r in range(5, 8):
            lbl = str(src_ws.cell(r, 1).value or "").strip()
            val = str(src_ws.cell(r, 2).value or "").strip()
            
            dest_ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
            meta_cell = dest_ws.cell(r, 1, f"{lbl}  {val}")
            meta_cell.font = Font(name=font_name, size=base_sz, bold=True)
            meta_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
            dest_ws.row_dimensions[r].height = 20
            
        dest_ws.row_dimensions[8].height = 10  # Spacer
        
        # 3. Shop-Wise Breakdown Bar (Row 9) - CENTER ALIGNED
        bar_title = src_ws.cell(9, 1).value or "Shop-Wise Breakdown"
        bar_cell = dest_ws.cell(9, 1, bar_title)
        bar_cell.font = Font(name=font_name, size=base_sz + 1, bold=True)
        bar_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
        dest_ws.merge_cells(start_row=9, start_column=1, end_row=9, end_column=5)
        
        fill_breakdown = PatternFill(start_color=COLOR_BREAKDOWN_FILL, end_color=COLOR_BREAKDOWN_FILL, fill_type="solid")
        for c in range(1, 6):
            cell_bar = dest_ws.cell(9, c)
            cell_bar.fill = fill_breakdown
            cell_bar.border = BORDER_BLACK_THIN
        dest_ws.row_dimensions[9].height = 24
        
        # 4. Table Headings (Row 10) - All Headings CENTERED
        headers = [
            (1, "Order", "center"),
            (2, "Shop Name", "center"),
            (3, "Remaining (PKR)", "center"),
            (4, "Payments (PKR)", "center"),
            (5, "Diff (PKR)", "center")
        ]
        
        fill_header = PatternFill(start_color=COLOR_HEADER_FILL, end_color=COLOR_HEADER_FILL, fill_type="solid")
        for col_idx, text, align in headers:
            c = dest_ws.cell(10, col_idx, text)
            c.font = Font(name=font_name, size=base_sz, bold=True)
            c.alignment = Alignment(horizontal=align, vertical="center", wrap_text=False)
            c.fill = fill_header
            c.border = BORDER_BLACK_THIN
        dest_ws.row_dimensions[10].height = 24
        
        # 5. Data Rows
        num_fmt_curr = "#,##0"
        shop_lengths = []
        dest_r = 10
        seq_order = 0

        for src_r in range(src_data_start, total_row):
            shop_val = src_ws.cell(src_r, c_shop_src).value
            raw_remaining = src_ws.cell(src_r, c_rem_src).value
            if shop_val in (None, '') and raw_remaining in (None, ''):
                continue

            dest_r += 1
            seq_order += 1

            if shop_val:
                shop_lengths.append(len(str(shop_val).strip()))

            if raw_remaining is not None:
                try:
                    remaining_val = round(float(raw_remaining))
                except (ValueError, TypeError):
                    remaining_val = raw_remaining
            else:
                remaining_val = 0

            cA = dest_ws.cell(dest_r, 1, seq_order)
            cA.font = Font(name=font_name, size=base_sz)
            cA.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
            cA.border = BORDER_BLACK_THIN

            cB = dest_ws.cell(dest_r, 2, shop_val)
            cB.font = Font(name=font_name, size=base_sz)
            cB.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
            cB.border = BORDER_BLACK_THIN

            cC = dest_ws.cell(dest_r, 3, remaining_val)
            cC.font = Font(name=font_name, size=base_sz)
            cC.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
            cC.number_format = num_fmt_curr
            cC.border = BORDER_BLACK_THIN

            cD = dest_ws.cell(dest_r, 4, None)
            cD.font = Font(name=font_name, size=base_sz)
            cD.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
            cD.number_format = num_fmt_curr
            cD.border = BORDER_BLACK_THIN

            cE = dest_ws.cell(dest_r, 5, None)
            cE.font = Font(name=font_name, size=base_sz)
            cE.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
            cE.number_format = num_fmt_curr
            cE.border = BORDER_BLACK_THIN

            dest_ws.row_dimensions[dest_r].height = 22

        dest_total_row = dest_r + 1

        # 6. TOTAL Summary Row (Merged A:B, no divider border)
        dest_ws.merge_cells(start_row=dest_total_row, start_column=1, end_row=dest_total_row, end_column=2)

        cTotA = dest_ws.cell(dest_total_row, 1, "TOTAL")
        cTotA.font = Font(name=font_name, size=base_sz, bold=True)
        cTotA.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
        cTotA.border = Border(
            top=Side(style='thin', color='FF000000'),
            bottom=Side(style='double', color='FF000000'),
            left=Side(style='thin', color='FF000000')
        )

        cTotB = dest_ws.cell(dest_total_row, 2)
        cTotB.border = Border(
            top=Side(style='thin', color='FF000000'),
            bottom=Side(style='double', color='FF000000'),
            right=Side(style='thin', color='FF000000')
        )

        sum_formula = f"=SUM(C11:C{dest_total_row-1})" if dest_total_row > 11 else 0
        cTotC = dest_ws.cell(dest_total_row, 3, sum_formula)
        cTotC.font = Font(name=font_name, size=base_sz, bold=True)
        cTotC.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
        cTotC.number_format = num_fmt_curr
        cTotC.border = BORDER_TOTAL

        cTotD = dest_ws.cell(dest_total_row, 4, None)
        cTotD.border = BORDER_TOTAL

        cTotE = dest_ws.cell(dest_total_row, 5, None)
        cTotE.border = BORDER_TOTAL
        dest_ws.row_dimensions[dest_total_row].height = 24
        
        # 7. Print-Optimized Column Widths
        max_shop_len = max(shop_lengths) if shop_lengths else 30
        scale_factor = base_sz / 11.0
        dynamic_b_width = max(52, int(max_shop_len * 1.12 * scale_factor) + 4)
        
        dest_ws.column_dimensions["A"].width = 8
        dest_ws.column_dimensions["B"].width = dynamic_b_width
        dest_ws.column_dimensions["C"].width = 20
        dest_ws.column_dimensions["D"].width = 20
        dest_ws.column_dimensions["E"].width = 18
        
        # 8. Page Print Setup
        paper_map = {
            "A4": dest_ws.PAPERSIZE_A4,
            "A3": dest_ws.PAPERSIZE_A3,
            "Letter": dest_ws.PAPERSIZE_LETTER,
            "Legal": dest_ws.PAPERSIZE_LEGAL
        }
        dest_ws.page_setup.paperSize = paper_map.get(chosen_paper, dest_ws.PAPERSIZE_A4)
        dest_ws.page_setup.orientation = dest_ws.ORIENTATION_PORTRAIT
        
        if do_fit:
            dest_ws.sheet_properties.pageSetUpPr.fitToPage = True
            dest_ws.page_setup.fitToWidth = 1
            dest_ws.page_setup.fitToHeight = 0
            
        dest_ws.print_options.horizontalCentered = True
        dest_ws.page_margins.left = 0.25
        dest_ws.page_margins.right = 0.25
        dest_ws.page_margins.top = 0.4
        dest_ws.page_margins.bottom = 0.4
        dest_ws.print_title_rows = "1:10"
        
        # Output Directory & Filename
        out_dir = get_effective_output_dir(dest_dir, organize_by_date)
        out_dir.mkdir(parents=True, exist_ok=True)
        
        raw_sec = str(src_ws.cell(5, 2).value or src_file.stem)
        sec_name = sanitize_filename(raw_sec)
        output_filename = f"{sec_name}_Recovery_Report.xlsx"
        final_output_path = out_dir / output_filename
    finally:
        try:
            src_wb.close()
        except Exception:
            pass
    
    try:
        dest_wb.save(str(final_output_path))
        return str(final_output_path)
    except PermissionError:
        time_suffix = datetime.now().strftime("%H%M%S")
        alt_output_path = out_dir / f"{sec_name}_Recovery_Report_{time_suffix}.xlsx"
        dest_wb.save(str(alt_output_path))
        return str(alt_output_path)
    except Exception as save_err:
        fallback_stem = sanitize_filename(src_file.stem)
        time_suffix = datetime.now().strftime("%H%M%S")
        alt_output_path = out_dir / f"{fallback_stem}_Recovery_Report_{time_suffix}.xlsx"
        try:
            dest_wb.save(str(alt_output_path))
            return str(alt_output_path)
        except Exception:
            raise save_err


def format_zip_archive(zip_path: str, dest_dir: str = None, organize_by_date: bool = None,
                       font_family: str = None, font_size: int = None,
                       paper_size: str = None, fit_to_page: bool = None) -> list:
    """
    Directly extracts and formats all Excel section reports within a ZIP archive.
    """
    z_file = Path(zip_path)
    if not z_file.exists():
        raise FileNotFoundError(f"ZIP archive not found: {zip_path}")
        
    results = []
    with tempfile.TemporaryDirectory(prefix="wt_recovery_zip_") as temp_dir:
        temp_path = Path(temp_dir)
        with zipfile.ZipFile(str(z_file), 'r') as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                name_lower = member.filename.lower()
                base_name = os.path.basename(member.filename)
                
                if not (name_lower.endswith('.xlsx') or name_lower.endswith('.xls')):
                    continue
                if base_name.startswith('~$') or '__MACOSX' in member.filename:
                    continue
                if 'recovery' in base_name.lower() and 'report' in base_name.lower():
                    continue
                    
                target_file = (temp_path / member.filename).resolve()
                if not str(target_file).startswith(str(temp_path.resolve())):
                    continue
                    
                target_file.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as source, open(target_file, "wb") as target:
                    shutil.copyfileobj(source, target)
                    
        extracted_excels = [
            f for f in temp_path.rglob("*.xls*")
            if not f.name.startswith("~$") and f.suffix.lower() in [".xlsx", ".xls"]
        ]
        
        if not extracted_excels:
            raise ValueError(f"No valid section Excel reports found inside '{z_file.name}'.")
            
        for excel_f in extracted_excels:
            try:
                out_path = format_section_file(
                    str(excel_f),
                    dest_dir=dest_dir,
                    organize_by_date=organize_by_date,
                    font_family=font_family,
                    font_size=font_size,
                    paper_size=paper_size,
                    fit_to_page=fit_to_page
                )
                results.append((excel_f.name, True, out_path))
            except Exception as e:
                results.append((excel_f.name, False, str(e)))
                
    return results


def _is_recovery_output_name(name: str) -> bool:
    low = (name or "").lower()
    return "recovery" in low and "report" in low


def _looks_like_erp_section_xlsx(path: Path) -> bool:
    """
    Quickly peeks at the first 12 rows of an .xlsx file to confirm it looks like
    an ERP Section Financial / Recovery source report (read-only, closed safely).
    """
    if path.suffix.lower() == ".xls":
        low = path.name.lower()
        return any(k in low for k in ("section", "financial", "report", "salesman", "beat"))
    wb = None
    try:
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        ws = wb.active
        markers = (
            "section financial report",
            "shop-wise breakdown",
            "shopwise breakdown",
            "remaining (pkr)",
            "shop name",
        )
        found = 0
        for row_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=12, max_col=8, values_only=True), 1):
            for cell_v in row:
                if cell_v is None:
                    continue
                txt = str(cell_v).strip().lower()
                if not txt:
                    continue
                if any(m in txt for m in markers):
                    found += 1
                    if found >= 2 or "section financial report" in txt or "shop-wise breakdown" in txt or "remaining (pkr)" in txt:
                        return True
        return False
    except Exception:
        return False
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass


def detect_incoming_archives(search_locations: list = None) -> list:
    """
    Dynamically scans for incoming ERP recovery sources in real Windows folders
    (Downloads, Desktop, OneDrive Desktop, Documents, CWD, app dir):
      - .zip archives (<= 50 MB) containing >= 1 valid section Excel report
      - standalone .xlsx / .xls ERP section reports
      - extracted Sections_Reports_Excel_* folders containing valid Excel reports
    Prioritizes today's files first, sorted by (is_today, mtime_ts) descending.
    """
    MAX_ZIP_BYTES = 50 * 1024 * 1024
    MAX_XLSX_BYTES = 25 * 1024 * 1024

    if search_locations is None:
        raw_dirs = [
            get_windows_downloads_folder(),
            get_windows_desktop_folder(),
            Path.home() / "OneDrive" / "Desktop",
            get_windows_documents_folder(),
            Path.home() / "Downloads",
            Path.cwd(),
        ]
        try:
            raw_dirs.append(Path(__file__).parent)
            raw_dirs.append(Path(__file__).parent.parent)
        except Exception:
            pass
    else:
        raw_dirs = [Path(d) for d in search_locations]

    dirs_to_check = []
    seen_dirs = set()
    for d in raw_dirs:
        try:
            if not d or not d.exists() or not d.is_dir():
                continue
            rd = d.resolve()
            dk = os.path.normcase(str(rd))
            if dk not in seen_dirs:
                seen_dirs.add(dk)
                dirs_to_check.append(rd)
        except Exception:
            continue

    today = datetime.now().date()
    today_tokens = (
        today.strftime("%Y-%m-%d"),
        today.strftime("%d-%m-%Y"),
        today.strftime("%d%m%Y"),
        today.strftime("%Y%m%d"),
    )

    def _is_today_item(name: str, mtime_ts: float) -> bool:
        try:
            if datetime.fromtimestamp(mtime_ts).date() == today:
                return True
        except Exception:
            pass
        return any(tok in name for tok in today_tokens)

    seen_paths = set()
    detected = []

    for d in dirs_to_check:
        try:
            # 1. ZIP archives (skip > 50 MB BEFORE opening ZipFile)
            for f in d.glob("*.zip"):
                try:
                    resolved = f.resolve()
                    norm_key = os.path.normcase(str(resolved))
                    if norm_key in seen_paths or f.name.startswith("~$"):
                        continue
                    stat = f.stat()
                    if stat.st_size > MAX_ZIP_BYTES or stat.st_size <= 0:
                        continue
                    seen_paths.add(norm_key)

                    report_count = 0
                    with zipfile.ZipFile(str(f), 'r') as zf:
                        for item in zf.namelist():
                            b = os.path.basename(item).lower()
                            if not (b.endswith(".xlsx") or b.endswith(".xls")):
                                continue
                            if b.startswith("~$") or "__macosx" in item.lower():
                                continue
                            if _is_recovery_output_name(b):
                                continue
                            report_count += 1

                    if report_count > 0:
                        mtime_ts = stat.st_mtime
                        is_today = _is_today_item(f.name, mtime_ts)
                        dt_obj = datetime.fromtimestamp(mtime_ts)
                        detected.append({
                            "path": str(resolved),
                            "name": f.name,
                            "kind": "zip",
                            "size_kb": round(stat.st_size / 1024, 1),
                            "mtime": dt_obj.strftime("%Y-%m-%d %H:%M"),
                            "mtime_ts": mtime_ts,
                            "is_today": is_today,
                            "date_label": "Today" if is_today else dt_obj.strftime("%Y-%m-%d"),
                            "reports_count": report_count
                        })
                except Exception:
                    continue

            # 2. Standalone .xlsx / .xls section reports
            for pattern in ("*.xlsx", "*.xls"):
                for f in d.glob(pattern):
                    try:
                        if f.suffix.lower() not in (".xlsx", ".xls"):
                            continue
                        if f.name.startswith("~$") or _is_recovery_output_name(f.name):
                            continue
                        resolved = f.resolve()
                        norm_key = os.path.normcase(str(resolved))
                        if norm_key in seen_paths:
                            continue
                        stat = f.stat()
                        if stat.st_size > MAX_XLSX_BYTES or stat.st_size <= 0:
                            continue

                        mtime_ts = stat.st_mtime
                        is_today = _is_today_item(f.name, mtime_ts)
                        low = f.name.lower()
                        has_kw = any(k in low for k in ("section", "financial", "report", "salesman", "beat"))
                        if not (is_today or has_kw):
                            continue
                        if not _looks_like_erp_section_xlsx(resolved):
                            continue

                        seen_paths.add(norm_key)
                        dt_obj = datetime.fromtimestamp(mtime_ts)
                        detected.append({
                            "path": str(resolved),
                            "name": f.name,
                            "kind": "xlsx",
                            "size_kb": round(stat.st_size / 1024, 1),
                            "mtime": dt_obj.strftime("%Y-%m-%d %H:%M"),
                            "mtime_ts": mtime_ts,
                            "is_today": is_today,
                            "date_label": "Today" if is_today else dt_obj.strftime("%Y-%m-%d"),
                            "reports_count": 1
                        })
                    except Exception:
                        continue

            # 3. Extracted Sections_Reports_Excel_* folders
            for sub in d.iterdir():
                try:
                    if not sub.is_dir():
                        continue
                    low = sub.name.lower()
                    if not ("section" in low and "report" in low):
                        continue
                    resolved = sub.resolve()
                    norm_key = os.path.normcase(str(resolved))
                    if norm_key in seen_paths:
                        continue
                    valid_files = [
                        x for x in resolved.glob("*.xls*")
                        if x.is_file()
                        and x.suffix.lower() in (".xlsx", ".xls")
                        and not x.name.startswith("~$")
                        and not _is_recovery_output_name(x.name)
                    ]
                    if not valid_files:
                        continue
                    seen_paths.add(norm_key)
                    stat = resolved.stat()
                    latest_ts = max([stat.st_mtime] + [x.stat().st_mtime for x in valid_files])
                    total_bytes = sum(x.stat().st_size for x in valid_files)
                    is_today = _is_today_item(resolved.name, latest_ts)
                    dt_obj = datetime.fromtimestamp(latest_ts)
                    detected.append({
                        "path": str(resolved),
                        "name": resolved.name,
                        "kind": "folder",
                        "size_kb": round(total_bytes / 1024, 1),
                        "mtime": dt_obj.strftime("%Y-%m-%d %H:%M"),
                        "mtime_ts": latest_ts,
                        "is_today": is_today,
                        "date_label": "Today" if is_today else dt_obj.strftime("%Y-%m-%d"),
                        "reports_count": len(valid_files)
                    })
                except Exception:
                    continue
        except Exception:
            continue

    detected.sort(key=lambda x: (bool(x.get("is_today")), x.get("mtime_ts", 0.0)), reverse=True)
    return detected


def batch_format_directory(folder_path: str, dest_dir: str = None, organize_by_date: bool = None,
                           font_family: str = None, font_size: int = None,
                           paper_size: str = None, fit_to_page: bool = None) -> list:
    """
    Scans a directory for all .xlsx/.xls section report files AND .zip archives, formatting them all.
    """
    folder = Path(folder_path)
    files = [
        f for f in folder.glob("*.xls*")
        if f.is_file()
        and f.suffix.lower() in (".xlsx", ".xls")
        and not f.name.startswith("~$")
        and not _is_recovery_output_name(f.name)
    ]
    zip_files = [f for f in folder.glob("*.zip") if f.is_file() and not f.name.startswith("~$")]
    results = []
    
    for f in files:
        try:
            out_file = format_section_file(str(f), dest_dir, organize_by_date,
                                          font_family, font_size, paper_size, fit_to_page)
            results.append((f.name, True, out_file))
        except Exception as e:
            results.append((f.name, False, str(e)))
            
    for zf in zip_files:
        try:
            zip_results = format_zip_archive(str(zf), dest_dir, organize_by_date,
                                            font_family, font_size, paper_size, fit_to_page)
            results.extend(zip_results)
        except Exception as e:
            results.append((zf.name, False, str(e)))
            
    return results


def get_recent_recovery_reports(limit: int = 15, base_dir: str = None) -> list:
    """
    Returns list of recently generated recovery report files in current save directory.
    """
    out_dir = get_effective_output_dir(base_dir=base_dir)
    if not out_dir.exists():
        return []
    reports = []
    for f in out_dir.glob("*_Recovery_Report*.xlsx"):
        stat = f.stat()
        reports.append({
            "name": f.name,
            "path": str(f.resolve()),
            "size_kb": round(stat.st_size / 1024, 1),
            "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "_ts": stat.st_mtime
        })
    reports.sort(key=lambda x: x["_ts"], reverse=True)
    for r in reports:
        r.pop("_ts", None)
    return reports[:limit]

