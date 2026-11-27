"""
Resilient Excel IO Engine for EPR Recovery Automation.
Supports multi-sheet selection, merged cell forward-filling,
and Windows exclusive file lock fallbacks.
Zero external dependencies beyond openpyxl.
"""

import os
import time
import shutil
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple
import openpyxl


class ResilientExcelIO:
    @staticmethod
    def load_workbook_safely(file_path: str, max_retries: int = 3, data_only: bool = True) -> openpyxl.Workbook:
        """Loads workbook handling Windows file locks with retry and temp copy fallback."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        last_err = None
        for attempt in range(1, max_retries + 1):
            try:
                return openpyxl.load_workbook(file_path, data_only=data_only)
            except (PermissionError, OSError, Exception) as e:
                last_err = e
                # If file is locked or partially held, attempt reading via temp copy
                temp_copy = f"{file_path}.temp_{os.getpid()}_{attempt}.xlsx"
                try:
                    shutil.copy2(file_path, temp_copy)
                    wb = openpyxl.load_workbook(temp_copy, data_only=data_only)
                    try:
                        os.remove(temp_copy)
                    except Exception:
                        pass
                    return wb
                except Exception:
                    if os.path.exists(temp_copy):
                        try:
                            os.remove(temp_copy)
                        except Exception:
                            pass
                    time.sleep(0.35)

        raise PermissionError(f"File '{file_path}' is exclusively locked by another program: {last_err}")

    @staticmethod
    def select_best_recovery_sheet(wb: openpyxl.Workbook) -> openpyxl.worksheet.worksheet.Worksheet:
        """Scan all sheets to find the one containing actual recovery tables."""
        best_sheet = wb.active
        best_score = -1

        keywords = ["shop", "name", "recovery", "payment", "remaining", "balance", "customer", "urdu", "pkr"]

        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            score = 0
            for row in list(sheet.iter_rows(values_only=True))[:15]:
                row_str = " ".join([str(c).lower() for c in row if c is not None])
                for kw in keywords:
                    if kw in row_str:
                        score += 1
            if score > best_score:
                best_score = score
                best_sheet = sheet

        return best_sheet

    @staticmethod
    def get_forward_filled_rows(sheet: openpyxl.worksheet.worksheet.Worksheet) -> List[List[Any]]:
        """Resolve merged cells by forward-filling top-left cell values across merged spans."""
        merged_map = {}
        for rng in sheet.merged_cells.ranges:
            top_left_val = sheet.cell(row=rng.min_row, column=rng.min_col).value
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_map[(r, c)] = top_left_val

        all_rows = []
        for r_idx, row in enumerate(sheet.iter_rows(values_only=False), start=1):
            row_vals = []
            for c_idx, cell in enumerate(row, start=1):
                if (r_idx, c_idx) in merged_map:
                    row_vals.append(merged_map[(r_idx, c_idx)])
                else:
                    row_vals.append(cell.value)
            all_rows.append(row_vals)

        return all_rows

    @staticmethod
    def save_workbook_safely(wb: openpyxl.Workbook, target_path: str, max_retries: int = 3) -> Tuple[str, bool]:
        """
        Saves workbook. If locked exclusively by Windows Excel,
        writes to a timestamped fallback and returns (SavedPath, WasFallbackUsed).
        """
        for attempt in range(1, max_retries + 1):
            try:
                wb.save(target_path)
                return os.path.abspath(target_path), False
            except PermissionError:
                time.sleep(0.5)

        # File is permanently locked by Excel; save to timestamped fallback
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        base, ext = os.path.splitext(target_path)
        fallback_path = f"{base}_AUTOPILOT_SAVED_{ts}{ext}"
        wb.save(fallback_path)
        return os.path.abspath(fallback_path), True
