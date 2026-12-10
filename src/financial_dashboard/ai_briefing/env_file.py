"""Basit .env yükleyici — harici bağımlılık yok, Termux dostu.

Davranış (python-dotenv ile uyumlu):
- `KEY=VALUE` satırlarını okur; boşluklar ve yorumlar (`#`) atlanır.
- Tırnaklı değerler (`"..."` veya `'...'`) tırnaksız hale getirilir.
- Ortamda ZATEN tanımlı olan değişkenlerin üzerine YAZILMAZ (mevcut kabuk
  değişkenleri kazanır). Böylece gerçek anahtarlar `.env` dışında da geçerli olur.

`.env` dosyası `.gitignore` ile repo dışında tutulur; gerçek API anahtarları
asla belgelere veya commit'lere yazılmaz.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, MutableMapping

MAX_SEARCH_DEPTH = 6


def parse_env_text(text: str) -> dict[str, str]:
    """`.env` metnini değişken sözlüğüne çevirir."""

    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def find_env_file(start: str | Path | None = None) -> Path | None:
    """`start` dizininden yukarı doğru `.env` arar."""

    current = Path(start) if start is not None else Path.cwd()
    current = current.resolve()
    for directory in [current, *current.parents][:MAX_SEARCH_DEPTH]:
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return None


def load_dotenv(
    path: str | Path | None = None,
    *,
    override: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """`.env` dosyasını yükler; yüklenen değerlerin sözlüğünü döndürür.

    `env` verilirse (testler) değişkenler oraya yazılır; verilmezse `os.environ`.
    """

    target: MutableMapping = os.environ if env is None else env  # type: ignore[assignment]
    candidate = Path(path) if path is not None else find_env_file()
    if candidate is None or not candidate.is_file():
        return {}
    values = parse_env_text(candidate.read_text(encoding="utf-8"))
    applied: dict[str, str] = {}
    for key, value in values.items():
        if override or key not in target:
            target[key] = value
            applied[key] = value
    return applied
