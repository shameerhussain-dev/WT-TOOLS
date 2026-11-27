"""
Persistent Crash Recovery & State Journaling for EPR Recovery AutoPilot.
Atomically writes batch execution checkpoints so interrupted runs (power drop,
browser crash, session timeout) can be resumed from the exact shop index.
Zero external dependencies.
"""

import os
import json
import time
import hashlib
from typing import Dict, Any, List, Optional


class BatchRecoveryJournal:
    def __init__(self, excel_path: str):
        self.excel_path = os.path.abspath(excel_path) if excel_path else ""
        self.journal_path = (self.excel_path + ".checkpoint.json") if self.excel_path else ""
        self.file_hash = self._compute_hash(self.excel_path)

    @staticmethod
    def _compute_hash(path: str) -> str:
        if not path or not os.path.exists(path):
            return ""
        hasher = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    hasher.update(chunk)
            return hasher.hexdigest()[:16]
        except Exception:
            return ""

    def has_resumable_checkpoint(self) -> bool:
        if not self.journal_path or not os.path.exists(self.journal_path):
            return False
        try:
            with open(self.journal_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return (
                data.get("file_hash") == self.file_hash and
                data.get("status") == "IN_PROGRESS" and
                data.get("completed_count", 0) > 0 and
                data.get("completed_count", 0) < data.get("total_shops", 0)
            )
        except Exception:
            return False

    def load_checkpoint(self) -> Optional[Dict[str, Any]]:
        if not self.has_resumable_checkpoint():
            return None
        try:
            with open(self.journal_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def init_batch(self, total_shops: int, section_id: str, env: str, selected_column: str = "Payments (PKR)"):
        if not self.journal_path:
            return
        data = {
            "version": "1.0",
            "excel_path": self.excel_path,
            "file_hash": self.file_hash,
            "section_id": str(section_id),
            "environment": env,
            "selected_column": selected_column,
            "total_shops": total_shops,
            "completed_count": 0,
            "status": "IN_PROGRESS",
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "completed_indices": [],
            "completed_records": []
        }
        self._atomic_save(data)

    def record_shop_progress(self, index: int, record: Dict[str, Any]):
        if not self.journal_path:
            return
        data = {}
        if os.path.exists(self.journal_path):
            try:
                with open(self.journal_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                pass

        records = data.get("completed_records", [])
        indices = data.get("completed_indices", [])
        records.append({
            "index": index,
            "shop_name": record.get("shop_name"),
            "amount": record.get("amount"),
            "status": record.get("status"),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        })
        if index not in indices:
            indices.append(index)

        data["completed_records"] = records
        data["completed_indices"] = indices
        data["completed_count"] = len(indices)
        data["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")

        if data["completed_count"] >= data.get("total_shops", 0) and data.get("total_shops", 0) > 0:
            data["status"] = "COMPLETED"

        self._atomic_save(data)

    def mark_completed(self):
        if not self.journal_path or not os.path.exists(self.journal_path):
            return
        try:
            with open(self.journal_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["status"] = "COMPLETED"
            data["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self._atomic_save(data)
        except Exception:
            pass

    def clear_checkpoint(self):
        if self.journal_path and os.path.exists(self.journal_path):
            try:
                os.remove(self.journal_path)
            except Exception:
                pass

    def _atomic_save(self, data: Dict[str, Any]):
        if not self.journal_path:
            return
        temp_path = self.journal_path + ".tmp"
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(temp_path, self.journal_path)
        except Exception:
            pass
