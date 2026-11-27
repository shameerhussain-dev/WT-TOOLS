"""
AI Payment Filler & Ingestion Pipeline for EPR Recovery Bot
Parses AI-extracted handwritten recovery amounts (JSON, CSV, or formatted text)
and safely updates the 'Payments (PKR)' column in the recovery Excel file.
"""

import os
import re
import json
import shutil
from datetime import datetime
from typing import List, Dict, Any, Tuple, Optional
import openpyxl

from urdu_normalizer import UrduNormalizer
from financial_sanitizer import FinancialSanitizer
from fuzzy_matcher import BilingualShopMatcher
from resilient_excel_io import ResilientExcelIO


def parse_ai_response_text(raw_text: str) -> List[Dict[str, Any]]:
    """
    Parse text from AI (ChatGPT, Claude, Gemini) into structured records:
    [{'order': int or None, 'shop_name': str or None, 'amount': float}]
    Supports JSON codeblocks, raw JSON arrays, CSV, or line-by-line notes.
    """
    if not raw_text or not raw_text.strip():
        return []

    text = raw_text.strip()
    results = []

    # 1. Try finding JSON code block or JSON array
    json_match = re.search(r"```(?:json)?\s*(\[\s*\{.*?\}\s*\])\s*```", text, re.DOTALL)
    if json_match:
        try:
            parsed = json.loads(json_match.group(1))
            if isinstance(parsed, list):
                return _normalize_records(parsed)
        except Exception:
            pass

    # Direct JSON array without code fences
    array_match = re.search(r"(\[\s*\{.*?\}\s*\])", text, re.DOTALL)
    if array_match:
        try:
            parsed = json.loads(array_match.group(1))
            if isinstance(parsed, list):
                return _normalize_records(parsed)
        except Exception:
            pass

    # 2. Try parsing line-by-line (handles formats like: "1. SANAULLAH KS Hadka: 15000" or "Bashir Sangoo - 20,000")
    lines = text.splitlines()
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("```"):
            continue

        # Check for order prefix e.g. "1." or "1)" or "#1"
        order_val = None
        order_match = re.match(r"^(?:#|\b)?(\d+)[\.\)\:\-]\s*(.*)$", line)
        rest_of_line = line
        if order_match:
            try:
                order_val = int(order_match.group(1))
                rest_of_line = order_match.group(2)
            except ValueError:
                pass

        # Split by separator (colon, dash, tab, pipe, or comma only if followed by a space)
        parts = re.split(r"[:\-–—\t|]|\s*,\s+(?=[a-zA-Z\u0600-\u06FF#])", rest_of_line)
        if len(parts) >= 2:
            # Last part might be amount
            amt_candidate = parts[-1].strip()
            name_candidate = " - ".join(parts[:-1]).strip()
            amt = _extract_amount(amt_candidate)
            if amt is not None and amt > 0:
                results.append({
                    "order": order_val,
                    "shop_name": name_candidate if name_candidate else None,
                    "amount": amt
                })
                continue

        # Look for number anywhere at the end of the line
        amt_end_match = re.search(r"([\d,]+(?:\.\d+)?)\s*(?:pkr|rs|/-)?\s*$", rest_of_line, re.IGNORECASE)
        if amt_end_match:
            amt = _extract_amount(amt_end_match.group(1))
            name_part = rest_of_line[:amt_end_match.start()].strip()
            if amt is not None and amt > 0:
                results.append({
                    "order": order_val,
                    "shop_name": name_part if name_part else None,
                    "amount": amt
                })

    return results


def _extract_amount(val: Any) -> Optional[float]:
    """Clean and parse a numeric amount using FinancialSanitizer."""
    dec, status = FinancialSanitizer.parse_amount(val)
    if dec is not None and dec > 0:
        return float(dec)
    return None


def _normalize_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    normalized = []
    for item in records:
        if not isinstance(item, dict):
            continue
        order = item.get("order") or item.get("Order") or item.get("id") or item.get("no")
        name = item.get("shop_name") or item.get("Shop Name") or item.get("name") or item.get("shop")
        amt = item.get("amount") or item.get("payments") or item.get("payment") or item.get("Payments (PKR)")

        try:
            order_int = int(order) if order is not None else None
        except ValueError:
            order_int = None

        amt_float = _extract_amount(amt)
        if amt_float is not None and amt_float > 0:
            normalized.append({
                "order": order_int,
                "shop_name": str(name).strip() if name else None,
                "amount": int(amt_float) if amt_float.is_integer() else amt_float
            })
    return normalized


def apply_payments_to_excel(
    excel_path: str,
    payments_data: List[Dict[str, Any]],
    create_backup: bool = True
) -> Dict[str, Any]:
    """
    Applies the extracted payments list to the specified Excel file.
    Updates the 'Payments (PKR)' column matching each row by order or shop name.
    """
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel file not found: {excel_path}")

    backup_path = None
    if create_backup:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        base, ext = os.path.splitext(excel_path)
        candidate_backup = f"{base}_backup_{ts}{ext}"
        try:
            shutil.copy2(excel_path, candidate_backup)
            backup_path = candidate_backup
        except (PermissionError, OSError):
            backup_path = None

    wb = ResilientExcelIO.load_workbook_safely(excel_path, data_only=False)
    sheet = ResilientExcelIO.select_best_recovery_sheet(wb)

    # Detect header row
    all_rows = list(sheet.iter_rows(values_only=False))
    header_row_idx = None
    order_col_idx = None
    name_col_idx = None
    payment_col_idx = None

    for r_idx, row in enumerate(all_rows[:15]):
        cell_vals = [str(c.value).strip() if c.value is not None else "" for c in row]
        vals_lower = [v.lower() for v in cell_vals]
        
        # Check if this row is the header
        if any("shop" in v for v in vals_lower) and any("payment" in v or "remaining" in v for v in vals_lower):
            header_row_idx = r_idx
            for c_idx, v in enumerate(vals_lower):
                if "order" in v or v == "#" or v == "no":
                    order_col_idx = c_idx
                elif "shop" in v or "name" in v or "customer" in v:
                    name_col_idx = c_idx
                elif "payment" in v:
                    payment_col_idx = c_idx
            break

    if header_row_idx is None:
        raise ValueError("Could not find table header row in Excel file.")

    # If Payments column doesn't exist, create it after Remaining or Shop Name
    if payment_col_idx is None:
        # Append Payments column
        header_row = all_rows[header_row_idx]
        payment_col_idx = len(header_row)
        header_row[payment_col_idx - 1].offset(column=1).value = "Payments (PKR)"

    # Build row index lookup
    # 1. By order number
    # 2. By shop name tokens
    excel_rows_map = []
    for r_idx in range(header_row_idx + 1, len(all_rows)):
        row = all_rows[r_idx]
        if not row:
            continue
        order_val = None
        if order_col_idx is not None and order_col_idx < len(row):
            try:
                order_val = int(row[order_col_idx].value)
            except (ValueError, TypeError):
                order_val = None

        name_val = ""
        if name_col_idx is not None and name_col_idx < len(row):
            name_val = str(row[name_col_idx].value or "").strip()

        if name_val or order_val is not None:
            excel_rows_map.append({
                "row_idx": r_idx,
                "order": order_val,
                "name": name_val,
                "name_tokens": _tokenize_name(name_val),
                "payment_cell": row[payment_col_idx] if payment_col_idx < len(row) else None
            })

    # Apply payments
    matched_count = 0
    total_amount = 0.0
    unmatched_records = []

    for item in payments_data:
        target_order = item.get("order")
        target_name = item.get("shop_name") or ""
        amt = item.get("amount", 0)

        found_entry = None

        # Try match by order
        if target_order is not None:
            for row_entry in excel_rows_map:
                if row_entry["order"] == target_order:
                    found_entry = row_entry
                    break

        # Try match by disambiguated bilingual similarity if not found by order
        if not found_entry and target_name:
            best_cand, score, reason = BilingualShopMatcher.resolve_best_shop(
                target_name=target_name,
                candidates=excel_rows_map,
                confidence_threshold=0.60,
                margin_threshold=0.08
            )
            if best_cand is not None:
                found_entry = best_cand

        if found_entry:
            cell = found_entry["payment_cell"]
            if cell is not None:
                cell.value = amt
                matched_count += 1
                total_amount += amt
        else:
            unmatched_records.append(item)

    saved_path, used_fallback = ResilientExcelIO.save_workbook_safely(wb, excel_path)

    return {
        "success": True,
        "matched_count": matched_count,
        "total_amount": total_amount,
        "unmatched_count": len(unmatched_records),
        "unmatched_items": unmatched_records,
        "backup_path": backup_path,
        "excel_path": saved_path,
        "saved_path": saved_path,
        "used_fallback_save": used_fallback,
        "used_fallback": used_fallback
    }


def _tokenize_name(name: str) -> set:
    """Extract lowercase alphanumeric tokens from English or Urdu text."""
    if not name:
        return set()
    cleaned = re.sub(r"[^\w\s]", " ", name.lower())
    tokens = set(cleaned.split())
    # Exclude trivial filler words
    filler = {"ks", "store", "karyana", "general", "traders", "and", "&", "shop", "کریانہ", "سٹور"}
    return tokens - filler
