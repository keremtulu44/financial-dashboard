"""Cihaz içi brifing günlüğü.

Kayıtlar `storage/ai_briefings/YYYY-MM-DD/SYMBOL.json` yolunda tutulur (git'e girmez).
Panel günleri bu klasörlerden okur; `previous_record` dün/bugün karşılaştırması sağlar.

Sözleşme: docs/ai_briefing_contract.md §6
"""

from __future__ import annotations

import json
import re
from datetime import date as _date
from pathlib import Path
from typing import Any

from financial_dashboard.ai_briefing.models import SCHEMA_VERSION

DEFAULT_JOURNAL_ROOT = Path("storage") / "ai_briefings"
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SYMBOL_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def normalize_date(value: str | _date | None) -> str:
    if value is None:
        return _date.today().isoformat()
    if isinstance(value, _date):
        return value.isoformat()
    text = str(value).strip()
    if not _DATE_RE.fullmatch(text):
        raise ValueError(f"geçersiz tarih (YYYY-MM-DD bekleniyor): {value!r}")
    return text


def normalize_symbol(value: str) -> str:
    cleaned = _SYMBOL_RE.sub("_", str(value).strip().upper())
    return cleaned or "UNKNOWN"


class BriefingJournal:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_JOURNAL_ROOT
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, day: str | _date | None, symbol: str) -> Path:
        return self.root / normalize_date(day) / f"{normalize_symbol(symbol)}.json"

    def save(self, record: dict[str, Any]) -> Path:
        record = dict(record)
        record.setdefault("schema_version", SCHEMA_VERSION)
        record["date"] = normalize_date(record.get("date"))
        record["symbol"] = normalize_symbol(record.get("symbol", "UNKNOWN"))
        path = self.path_for(record["date"], record["symbol"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return path

    def load(self, day: str | _date | None, symbol: str) -> dict[str, Any] | None:
        path = self.path_for(day, symbol)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return data if isinstance(data, dict) else None

    def load_day(self, day: str | _date | None) -> list[dict[str, Any]]:
        directory = self.root / normalize_date(day)
        if not directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(directory.glob("*.json")):
            if path.name == "scan.json":
                continue  # tarama raporu brifing kaydı değildir
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if isinstance(data, dict):
                records.append(data)
        return records

    def scan_path(self, day: str | _date | None) -> Path:
        return self.root / normalize_date(day) / "scan.json"

    def save_scan(self, report: dict[str, Any]) -> Path:
        report = dict(report)
        report.setdefault("schema_version", 1)
        report["date"] = normalize_date(report.get("date"))
        path = self.scan_path(report["date"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return path

    def load_scan(self, day: str | _date | None) -> dict[str, Any] | None:
        path = self.scan_path(day)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return data if isinstance(data, dict) else None

    def list_days(self) -> list[str]:
        days = [entry.name for entry in self.root.iterdir() if entry.is_dir() and _DATE_RE.fullmatch(entry.name)]
        return sorted(days, reverse=True)

    def previous_day(self, day: str | _date | None) -> str | None:
        current = normalize_date(day)
        earlier = [name for name in self.list_days() if name < current]
        return earlier[-1] if earlier else None

    def previous_record(self, day: str | _date | None, symbol: str) -> dict[str, Any] | None:
        previous = self.previous_day(day)
        if previous is None:
            return None
        return self.load(previous, symbol)
