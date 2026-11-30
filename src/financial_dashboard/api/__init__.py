"""Quantitative System Observatory HTTP layer (FastAPI).

Kurumsal quant masaüstü terminali iskeleti: /api/inventory, /api/orchestration/{symbol},
/api/chart/{symbol}/{timeframe}, /api/symbols. Tüm hesaplama yerel veri üzerinde,
saat ve istek anı RNG'sizdir.
"""

from .app import app

__all__ = ["app"]
