"""
Data Loader & Parser for ERP Recovery Automation Bot
Supports Excel (.xlsx, .xls) and CSV (.csv) with smart column detection,
priority resolution (Payments vs Remaining balance), and fallback handling.
"""

import os
import re
import csv
from typing import List, Dict, Any, Tuple, Optional
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment


from decimal import Decimal
from financial_sanitizer import FinancialSanitizer
from urdu_normalizer import UrduNormalizer
from resilient_excel_io import ResilientExcelIO


def clean_amount(val: Any) -> Optional[float]:
    """Clean and parse a numeric amount from various string/numeric formats using FinancialSanitizer."""
    if val is None:
        return None
    dec, status = FinancialSanitizer.parse_amount(val)
    if dec is not None and dec > 0:
        return float(dec)
    return None


def clean_name(val: Any) -> Optional[str]:
    """Clean and sanitize a shop/customer name with Urdu Unicode normalization."""
    if val is None:
        return None
    val_str = str(val).strip()
    if not val_str:
        return None
    return UrduNormalizer.normalize_unicode(val_str)


ENTITY_KEYWORDS = [
    "shop", "name", "customer", "store", "dukaan", "dukan", "party", 
    "account", "khata", "client", "title"
]
AMOUNT_KEYWORDS = [
    "remaining", "balance", "due", "dues", "arrears", "recovery", "payment", 
    "payments", "received", "collection", "wasooli", "vasooli", "amount", 
    "cash", "pay", "pkr", "rs", "diff", "difference"
]
INDEX_KEYWORDS = ["order", "sr", "sr.", "sr#", "no", "no.", "#", "id", "s.no", "serial"]
OTHER_KEYWORDS = [
    "notes", "note", "status", "remarks", "description", "date", 
    "timestamp", "duration", "input", "matched"
]


def detect_header_row(rows: List[List[Any]], max_scan: int = 25) -> Tuple[int, List[str]]:
    """
    Intelligently detect the real table header row across complex Excel and CSV layouts.
    Rejects merged title banners, metadata key-value rows, and raw numeric data rows.
    """
    best_idx = 0
    best_score = -999
    best_headers: List[str] = []
    fallback_idx: Optional[int] = None
    fallback_headers: List[str] = []

    for idx, row in enumerate(rows[:max_scan]):
        if not row:
            continue
        non_empty = [str(c).strip() for c in row if c is not None and str(c).strip()]
        if len(non_empty) < 2:
            continue

        unique_vals = set(c.lower() for c in non_empty)
        # 1. Reject merged banner rows where all cells have the exact same value
        if len(unique_vals) <= 1:
            continue

        row_lower = [str(c).strip().lower() if c is not None else "" for c in row]

        # Record first valid non-banner, non-numeric row as emergency fallback
        if fallback_idx is None and not any(isinstance(c, (int, float)) for c in row if c is not None):
            fallback_idx = idx
            fallback_headers = [str(c).strip() if c is not None else f"Col_{i}" for i, c in enumerate(row)]

        has_entity = any(any(k in cell for k in ENTITY_KEYWORDS) for cell in row_lower)
        has_amount = any(any(k in cell for k in AMOUNT_KEYWORDS) for cell in row_lower)
        has_index = any(any(k == cell or f"{k}." in cell or f"{k}#" in cell for k in INDEX_KEYWORDS) for cell in row_lower)
        has_other = any(any(k in cell for k in OTHER_KEYWORDS) for cell in row_lower)

        score = 0
        if has_entity: score += 10
        if has_amount: score += 10
        if has_index: score += 5
        if has_other: score += 2
        score += min(len(unique_vals), 5)

        joined = " ".join(row_lower)
        if any(meta in joined for meta in [":", "generated", "report date", "salesperson", "total shops", "section name"]):
            score -= 15

        # Penalize data rows containing numbers
        has_numbers = any(isinstance(c, (int, float)) or (isinstance(c, str) and c.strip().replace(".", "", 1).isdigit() and len(c.strip()) > 0) for c in row if c is not None)
        if has_numbers:
            score -= 25

        if score > best_score:
            best_score = score
            best_idx = idx
            best_headers = [str(c).strip() if c is not None else f"Col_{i}" for i, c in enumerate(row)]

    if best_score <= 0 and fallback_idx is not None:
        return fallback_idx, fallback_headers

    if not best_headers and rows:
        return 0, [str(c).strip() if c is not None else f"Col_{i}" for i, c in enumerate(rows[0])]

    return best_idx, best_headers


def get_file_headers(file_path: str) -> List[str]:
    """Extract column headers from an Excel or CSV file."""
    if not os.path.exists(file_path):
        return []
    ext = os.path.splitext(file_path)[1].lower()
    if ext in [".xlsx", ".xlsm"]:
        wb = ResilientExcelIO.load_workbook_safely(file_path)
        sheet = ResilientExcelIO.select_best_recovery_sheet(wb)
        all_rows = ResilientExcelIO.get_forward_filled_rows(sheet)
        _, headers = detect_header_row(all_rows)
        return headers
    elif ext == ".csv":
        encodings = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]
        for enc in encodings:
            try:
                with open(file_path, mode="r", encoding=enc) as f:
                    rows = list(csv.reader(f))
                    if rows:
                        _, headers = detect_header_row(rows)
                        return headers
            except UnicodeDecodeError:
                continue
    elif ext == ".xls":
        import xlrd
        book = xlrd.open_workbook(file_path)
        sheet = book.sheet_by_index(0)
        all_rows = [[sheet.cell_value(r, c) for c in range(sheet.ncols)] for r in range(sheet.nrows)]
        _, headers = detect_header_row(all_rows)
        return headers
    return []


def detect_columns(headers: List[str], preferred_amount_col: Optional[str] = None) -> Tuple[Optional[int], Optional[int]]:
    """
    Intelligently identify column indices for Shop Name and Recovery Amount.
    Prioritizes actual payment/recovery columns over remaining/balance columns.
    """
    name_keywords = [
        "shop name", "shop_name", "shopname", "shop", "name", "customer", 
        "store", "dukaan", "dukan", "party", "account", "khata", "client", "title"
    ]
    
    # Priority tiers for amount columns
    tier1_amount = ["recovery amount", "recovery_amount", "recovery", "payments", "payment", "received", "collection", "wasooli", "vasooli"]
    tier2_amount = ["amount", "cash", "pay", "total"]
    tier3_amount = ["remaining", "balance", "due", "dues", "arrears"]
    tier4_amount = ["pkr", "rs"]
    
    headers_lower = [str(h).strip().lower() if h is not None else "" for h in headers]
    
    # Check preferred amount column first if user specified
    amount_col = None
    if preferred_amount_col:
        pref_lower = preferred_amount_col.strip().lower()
        for idx, h in enumerate(headers_lower):
            if pref_lower in h:
                amount_col = idx
                break

    # Detect Name Column
    name_col = None
    for kw in name_keywords:
        for idx, h in enumerate(headers_lower):
            if kw == h or (len(kw) > 3 and kw in h):
                name_col = idx
                break
        if name_col is not None:
            break
            
    if name_col is None:
        name_col = 0

    # Detect Amount Column if not already set by preference
    if amount_col is None:
        for kw_list in [tier1_amount, tier2_amount, tier3_amount, tier4_amount]:
            for kw in kw_list:
                for idx, h in enumerate(headers_lower):
                    if idx == name_col:
                        continue
                    if kw == h or (len(kw) > 3 and kw in h):
                        amount_col = idx
                        break
                if amount_col is not None:
                    break
            if amount_col is not None:
                break

    if amount_col is None:
        amount_col = 1 if len(headers) > 1 else 0

    return name_col, amount_col


def load_recovery_data(file_path: str, preferred_amount_col: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Load and parse recovery entries from an Excel or CSV file.
    Returns list of dicts: [{'row': int, 'shop_name': str, 'amount': float}]
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
        
    ext = os.path.splitext(file_path)[1].lower()
    if ext in [".xlsx", ".xlsm"]:
        return _load_from_xlsx(file_path, preferred_amount_col)
    elif ext == ".csv":
        return _load_from_csv(file_path, preferred_amount_col)
    elif ext == ".xls":
        return _load_from_xls(file_path, preferred_amount_col)
    else:
        return _load_from_csv(file_path, preferred_amount_col)


def _load_from_xlsx(file_path: str, preferred_amount_col: Optional[str] = None) -> List[Dict[str, Any]]:
    wb = ResilientExcelIO.load_workbook_safely(file_path)
    sheet = ResilientExcelIO.select_best_recovery_sheet(wb)
    
    all_rows = ResilientExcelIO.get_forward_filled_rows(sheet)
    if not all_rows:
        return []
        
    header_row_idx, headers = detect_header_row(all_rows)
    name_col, amount_col = detect_columns(headers, preferred_amount_col)
    
    # Check if amount_col is Payments but Payments is completely empty in the sheet
    # If so, and another column like Remaining exists, use Remaining
    entries = []
    
    def extract_with_col(amt_c):
        res = []
        for row_idx, row in enumerate(all_rows[header_row_idx + 1:], start=header_row_idx + 2):
            if not row:
                continue
            shop_raw = row[name_col] if name_col < len(row) else None
            amt_raw = row[amt_c] if amt_c < len(row) else None
            
            shop_name = clean_name(shop_raw)
            amount = clean_amount(amt_raw)
            
            if shop_name and amount is not None and amount > 0:
                res.append({
                    "row": row_idx,
                    "shop_name": shop_name,
                    "amount": int(amount) if amount.is_integer() else amount
                })
        return res

    entries = extract_with_col(amount_col)
    
    # If no entries found with detected column (e.g., 'Payments (PKR)' is blank in a fresh report),
    # check if 'Remaining' column exists and has values!
    if not entries and preferred_amount_col is None:
        headers_lower = [h.lower() for h in headers]
        rem_col = next((i for i, h in enumerate(headers_lower) if "remaining" in h or "balance" in h), None)
        if rem_col is not None and rem_col != amount_col:
            entries = extract_with_col(rem_col)
            
    return entries


def _load_from_csv(file_path: str, preferred_amount_col: Optional[str] = None) -> List[Dict[str, Any]]:
    encodings = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]
    rows = []
    for enc in encodings:
        try:
            with open(file_path, mode="r", encoding=enc) as f:
                reader = csv.reader(f)
                rows = list(reader)
                if rows:
                    break
        except UnicodeDecodeError:
            continue
            
    if not rows:
        return []
        
    header_row_idx, headers = detect_header_row(rows)
    name_col, amount_col = detect_columns(headers, preferred_amount_col)
    
    entries = []
    for row_idx, row in enumerate(rows[header_row_idx + 1:], start=header_row_idx + 2):
        if not row:
            continue
        shop_raw = row[name_col] if name_col < len(row) else None
        amt_raw = row[amount_col] if amount_col < len(row) else None
        
        shop_name = clean_name(shop_raw)
        amount = clean_amount(amt_raw)
        
        if shop_name and amount is not None and amount > 0:
            entries.append({
                "row": row_idx,
                "shop_name": shop_name,
                "amount": int(amount) if amount.is_integer() else amount
            })
            
    return entries


def _load_from_xls(file_path: str, preferred_amount_col: Optional[str] = None) -> List[Dict[str, Any]]:
    import xlrd
    book = xlrd.open_workbook(file_path)
    sheet = book.sheet_by_index(0)
    if sheet.nrows == 0:
        return []
        
    all_rows = [[sheet.cell_value(r, c) for c in range(sheet.ncols)] for r in range(sheet.nrows)]
    header_row_idx, headers = detect_header_row(all_rows)
    name_col, amount_col = detect_columns(headers, preferred_amount_col)
    
    entries = []
    for r in range(header_row_idx + 1, sheet.nrows):
        shop_raw = sheet.cell_value(r, name_col) if name_col < sheet.ncols else None
        amt_raw = sheet.cell_value(r, amount_col) if amount_col < sheet.ncols else None
        
        shop_name = clean_name(shop_raw)
        amount = clean_amount(amt_raw)
        
        if shop_name and amount is not None and amount > 0:
            entries.append({
                "row": r + 1,
                "shop_name": shop_name,
                "amount": int(amount) if amount.is_integer() else amount
            })
            
    return entries


def create_sample_excel(output_path: str = "sample_recovery_list.xlsx") -> str:
    """Create a professionally styled template Excel file with sample data."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Recovery Entries"
    
    headers = ["Shop Name", "Recovery Amount", "Notes (Optional)"]
    ws.append(headers)
    
    header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center")
    
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        
    sample_data = [
        ["SANAULLAH KS Hadka - ثناءاللہ کریانہ سٹور ہاڈکہ", 10000, "Partial recovery"],
        ["Bashir Sangoo - بشیرسانگو", 5000, "Weekly recovery"],
        ["CH RASHID SANGOO - چوہدری راشد سانگو", 13000, "Full recovery"],
        ["Akram Dalia - اکرم ڈالیہ", 7500, "Cash"],
        ["Nadeem Dab - ندیم ڈب", 2967, "Full balance clear"],
        ["Nomi GS - نومی جنرل سٹور", 4000, "Cash"],
        ["Qureshi Ks - قریشی کریانہ سٹور", 5000, "Recovery"],
        ["New Bashrat ks - نیوبشارت کریانہ سٹور", 6500, "Weekly payment"],
        ["Warriach Traders - وڑائچ ٹریڈرز", 12000, "Cheque clearance"],
        ["Bismillah Traders Kotli Kohala - بسم اللہ ٹریڈرز", 8000, "Cash collection"],
    ]
    
    row_font = Font(name="Segoe UI", size=10)
    for row in sample_data:
        ws.append(row)
        
    for r in range(2, len(sample_data) + 2):
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = row_font
            if c == 2:
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right")
                
    ws.column_dimensions["A"].width = 45
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 25
    
    wb.save(output_path)
    return os.path.abspath(output_path)


def extract_report_metadata(file_path: str) -> Dict[str, Any]:
    """
    Extract high-level business metadata from any recovery report:
    Section Name, Salesperson, Date, Total Shops, and sample shop names.
    Works with Excel (.xlsx) and CSV files.
    """
    if not os.path.exists(file_path):
        return {
            "filename": os.path.basename(file_path),
            "section_name": "Unknown",
            "suggested_section_id": "1",
            "salesperson": "Unknown",
            "report_date": "N/A",
            "total_shops_reported": 0,
            "sample_shops": []
        }

    basename = os.path.basename(file_path)
    meta = {
        "filename": basename,
        "section_name": "",
        "suggested_section_id": "1",
        "salesperson": "",
        "report_date": "",
        "total_shops_reported": 0,
        "sample_shops": []
    }

    # Derive fallback section name from filename (e.g. "KARIYANWALA_Recovery_Report.xlsx" -> "KARIYANWALA")
    clean_base = re.sub(r"[_ -]*(recovery|report|financial|list|sheet).*$", "", basename, flags=re.IGNORECASE)
    clean_base = re.sub(r"\.[^.]+$", "", clean_base).strip()
    fallback_section = clean_base.replace("_", " ").title() if clean_base else "General"

    ext = os.path.splitext(file_path)[1].lower()
    raw_rows = []

    if ext in [".xlsx", ".xlsm"]:
        try:
            wb = ResilientExcelIO.load_workbook_safely(file_path)
            sheet = ResilientExcelIO.select_best_recovery_sheet(wb)
            for r in list(sheet.iter_rows(values_only=True))[:20]:
                raw_rows.append([str(c).strip() for c in r if c is not None])
        except Exception:
            pass
    elif ext == ".csv":
        try:
            with open(file_path, mode="r", encoding="utf-8-sig", errors="ignore") as f:
                reader = csv.reader(f)
                for _ in range(20):
                    row = next(reader, None)
                    if row is None:
                        break
                    raw_rows.append([c.strip() for c in row if c.strip()])
        except Exception:
            pass

    # Scan header rows for key-value indicators
    for row in raw_rows:
        joined = " ".join(row)
        # Check Section Name
        sec_m = re.search(r"Section(?:\s*Name)?\s*[:=\-]\s*([A-Za-z0-9\s\u0600-\u06FF]+)", joined, re.IGNORECASE)
        if sec_m and not meta["section_name"]:
            meta["section_name"] = sec_m.group(1).strip()

        # Check Salesperson
        sales_m = re.search(r"(?:Salesperson|Salesman|Officer|Agent)\s*[:=\-]\s*([A-Za-z0-9\s\u0600-\u06FF]+)", joined, re.IGNORECASE)
        if sales_m and not meta["salesperson"]:
            meta["salesperson"] = sales_m.group(1).strip()

        # Check Generated/Date
        date_m = re.search(r"(?:Generated|Date|Time)\s*[:=\-]\s*([A-Za-z0-9,\s:]+)", joined, re.IGNORECASE)
        if date_m and not meta["report_date"]:
            meta["report_date"] = date_m.group(1).strip()

        # Check Total Shops
        shops_m = re.search(r"Total\s*Shops\s*[:=\-]\s*(\d+)", joined, re.IGNORECASE)
        if shops_m and not meta["total_shops_reported"]:
            try:
                meta["total_shops_reported"] = int(shops_m.group(1))
            except ValueError:
                pass

    if not meta["section_name"]:
        meta["section_name"] = fallback_section

    # Populate standardized alias keys
    meta["section"] = meta["section_name"]
    meta["total_shops"] = meta["total_shops_reported"]

    # Map section name to known ID
    sec_upper = meta["section_name"].upper()
    if "BARILA" in sec_upper:
        meta["suggested_section_id"] = "1"
    elif "KARIYAN" in sec_upper:
        meta["suggested_section_id"] = "2"
    else:
        meta["suggested_section_id"] = "1"

    # Extract up to 3 real sample shop names
    try:
        entries = load_recovery_data(file_path, preferred_amount_col="Remaining (PKR)")
        if not entries:
            entries = load_recovery_data(file_path, preferred_amount_col=None)
        if entries:
            meta["sample_shops"] = [e.get("shop_name", "") for e in entries[:3] if e.get("shop_name")]
            if not meta["total_shops_reported"]:
                meta["total_shops_reported"] = len(entries)
    except Exception:
        pass

    meta["section"] = meta["section_name"]
    meta["total_shops"] = meta["total_shops_reported"]

    return meta


get_report_metadata = extract_report_metadata


def generate_dynamic_ai_prompt(file_path: str) -> str:
    """
    Generate an optimized, tailored multimodal AI prompt for the specific recovery file loaded.
    Injects the active report's filename, section name, and real shop examples.
    """
    meta = extract_report_metadata(file_path)
    filename = meta.get("filename", os.path.basename(file_path))
    sec_name = meta.get("section_name", "General Route")
    total_shops = meta.get("total_shops_reported") or "all"
    sample_shops = meta.get("sample_shops", [])

    sample_str = ""
    if sample_shops:
        sample_str = "   Examples from this report:\n"
        for i, s in enumerate(sample_shops, start=1):
            sample_str += f"   - Order #{i}: \"{s}\"\n"
    else:
        sample_str = "   Match each handwritten shop to its corresponding row in the report.\n"

    return f"""# MULTIMODAL AI PROMPT: HANDWRITTEN RECOVERY PAYMENT EXTRACTION
# Target Route: {sec_name} | File: {filename}
# Use with: ChatGPT-4o / Claude 3.5 Sonnet / Google Gemini 1.5/2.0 Pro

You are an expert OCR & financial accounting data analyst for Waseem Traders ERP.

### INSTRUCTIONS:
I have attached:
1. Photo(s) / scan(s) of physical handwritten collection slips or route recovery sheets for {sec_name}.
2. My Excel recovery report file ("{filename}").

Your goal is to accurately read the handwritten payments collected by the recovery officer, match each payment to its correct shop in the Excel report ({total_shops} shops total), and populate the collected amount into the "Payments (PKR)" column.

### RECOGNITION RULES:
1. High Precision Matching:
   - Match shops by their English title, Urdu name, or order number.
{sample_str}   - Account for common Urdu/English variations and phonetic spellings.
2. Number Extraction:
   - Extract numerical amounts accurately (e.g., "15,000", "20k", "5000", or Urdu numerals "۱۵۰۰۰").
   - Strip currency symbols, commas, or notes (e.g., "Rs 15,000 paid" -> 15000).
   - If a shop is marked as "Nill", "No payment", "Next visit", or not listed on the slips, set its payment to 0 or leave blank.
3. Verification:
   - Double check that the extracted payment does not mistakenly exceed the shop's remaining balance unless a clear advance was recorded.

### REQUIRED OUTPUT:
Please provide:
1. A brief summary of how many shops were matched and total recovery amount collected.
2. The structured JSON data block below (I will paste this directly into our EPR Automation Bot):

```json
[
  {{"order": 1, "shop_name": "Sample Shop Name", "amount": 15000}}
]
```

3. If you have Python Code Interpreter enabled (ChatGPT Plus / Claude Artifacts), please also update the attached Excel file directly by writing these amounts into column D ("Payments (PKR)") and provide the ready-to-use .xlsx download link.
"""


def create_sample_csv(output_path: str = "sample_recovery_list.csv") -> str:
    rows = [
        ["Shop Name", "Recovery Amount", "Notes"],
        ["SANAULLAH KS Hadka", "10000", "Partial recovery"],
        ["Bashir Sangoo", "5000", "Cash"],
        ["CH RASHID SANGOO", "13000", "Full recovery"],
    ]
    with open(output_path, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerows(rows)
    return os.path.abspath(output_path)
