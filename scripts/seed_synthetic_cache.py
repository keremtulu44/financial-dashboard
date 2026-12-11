"""Sentetik BIST mum üretici — ÇEVRİMDIŞI simülasyon/kurulum denemesi için.

GERÇEK PİYASA VERİSİ DEĞİLDİR. Yahoo/tvDataFeed'e ağ erişimi olmayan ortamlarda
tarama + brifing akışını uçtan uca (bash ile, gerçek CLI'larla) denemek üzere
sahte fiyat serilerini GERÇEK veri hattından geçirir:

    sentetik 5m üretici → MarketDataPipeline.refresh_bist_5m()
    → BIST seans filtresi → 15m/30m/1h/2h/4h/1d resample → parquet cache

Kullanım:

    python scripts/seed_synthetic_cache.py --days 65
    python scripts/seed_synthetic_cache.py --symbols THYAO,GARAN --days 65 --seed 7
"""

from __future__ import annotations

import argparse
import math
import random
from datetime import datetime, timedelta

import pandas as pd

from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.data.pipeline import MarketDataPipeline
from financial_dashboard.data.provider import MarketDataProvider
from financial_dashboard.data.schema import canonicalize_ohlcv

ISTANBUL = "Europe/Istanbul"

# Sembol başına davranış: (günlük drift, günlük sigma, son günlerde ek drift, hacim tabanı)
BEHAVIORS: dict[str, tuple[float, float, float, float]] = {
    "THYAO": (0.0022, 0.016, 0.0045, 9_500_000),   # güçlü yükseliş + son günlerde taze kırılım
    "GARAN": (0.0018, 0.014, 0.0035, 12_000_000),  # düzenli yükseliş
    "AKBNK": (0.0012, 0.015, 0.0010, 8_000_000),   # ılımlı yükseliş
    "BIMAS": (0.0008, 0.011, 0.0005, 4_500_000),   # yavaş yükselme
    "KCHOL": (0.0002, 0.012, 0.0060, 6_000_000),   # sıkışma + son günlerde kuvvetli çıkış
    "ASELS": (0.0001, 0.010, 0.0000, 3_800_000),   # yatay bant
    "TUPRS": (-0.0002, 0.013, 0.0000, 5_200_000),  # dalgınlık/yatay
    "EREGL": (-0.0016, 0.017, -0.0020, 7_000_000), # zayıf, satıcılı
}

BASE_PRICE = {"THYAO": 285.0, "GARAN": 128.0, "AKBNK": 62.0, "BIMAS": 420.0,
              "KCHOL": 178.0, "ASELS": 54.0, "TUPRS": 142.0, "EREGL": 48.0}

BREAKOUT_LAST_DAYS = 4   # ek driftin başlangıcı (taze yapı olayı için)
SESSION_START_HOUR = 10
SESSION_END_HOUR = 18
BAR_MINUTES = 5


class SyntheticBistProvider(MarketDataProvider):
    """5 mumluk sentetik seri üreten sahte sağlayıcı (yalnızca simülasyon)."""

    source_name = "SYNTH_BIST"

    def __init__(self, *, seed: int = 42) -> None:
        self.seed = seed

    def get_ohlcv(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> pd.DataFrame:
        symbol = symbol.strip().upper()
        drift, sigma, late_drift, volume_base = BEHAVIORS.get(symbol, (0.0005, 0.013, 0.0, 4_000_000))
        rng = random.Random(f"{self.seed}:{symbol}")

        end_ts = pd.Timestamp(end)
        if end_ts.tzinfo is None:
            end_ts = end_ts.tz_localize(ISTANBUL)
        else:
            end_ts = end_ts.tz_convert(ISTANBUL)
        start_ts = pd.Timestamp(start)
        if start_ts.tzinfo is None:
            start_ts = start_ts.tz_localize(ISTANBUL)
        else:
            start_ts = start_ts.tz_convert(ISTANBUL)

        days = pd.bdate_range(end_ts.date() - timedelta(days=180), end_ts.date())
        days = [day for day in days if pd.Timestamp(day.date(), tz=ISTANBUL) >= start_ts.normalize()
                and pd.Timestamp(day.date(), tz=ISTANBUL) <= end_ts]

        bars_per_day = (SESSION_END_HOUR - SESSION_START_HOUR) * 60 // BAR_MINUTES
        daily_drift = drift / bars_per_day
        daily_sigma = sigma / math.sqrt(bars_per_day)
        late_bars = BREAKOUT_LAST_DAYS * bars_per_day

        price = BASE_PRICE.get(symbol, 100.0)
        rows: list[dict[str, object]] = []
        total_bars = len(days) * bars_per_day
        index = 0
        for day in days:
            session_open = pd.Timestamp(day.date(), tz=ISTANBUL) + timedelta(hours=SESSION_START_HOUR)
            for bar_idx in range(bars_per_day):
                ts = session_open + timedelta(minutes=BAR_MINUTES * bar_idx)
                if ts > end_ts:
                    break
                # seans içi U-şekli: açılış/kapanış hacmi yüksek
                u_shape = 1.0 + 1.6 * ((abs(bar_idx - bars_per_day / 2) / (bars_per_day / 2)) ** 2)
                extra = late_drift / bars_per_day if index >= total_bars - late_bars else 0.0
                shock = rng.gauss(0.0, daily_sigma) + daily_drift + extra
                open_price = price
                close_price = max(1.0, open_price * math.exp(shock))
                high_price = max(open_price, close_price) * (1.0 + abs(rng.gauss(0.0, daily_sigma / 2.2)))
                low_price = min(open_price, close_price) * (1.0 - abs(rng.gauss(0.0, daily_sigma / 2.2)))
                volume = volume_base / bars_per_day * u_shape * (0.65 + 0.7 * rng.random())
                if index >= total_bars - late_bars:
                    volume *= 1.8  # kırılım hacmi
                rows.append(
                    {
                        "timestamp": ts,
                        "open": round(open_price, 2),
                        "high": round(high_price, 2),
                        "low": round(low_price, 2),
                        "close": round(close_price, 2),
                        "volume": int(volume),
                    }
                )
                price = close_price
                index += 1

        frame = pd.DataFrame(rows)
        if frame.empty:
            frame = pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
        return canonicalize_ohlcv(frame, symbol=symbol, timeframe="5m", source=self.source_name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sentetik BIST cache üretir (simülasyon amaçlı).")
    parser.add_argument("--symbols", default=",".join(BEHAVIORS))
    parser.add_argument("--days", type=int, default=65, help="iş günü (varsayılan: 65)")
    parser.add_argument("--cache", default=None, help="cache dizini (varsayılan: data/cache)")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    symbols = [part.strip().upper() for part in args.symbols.split(",") if part.strip()]
    store = ParquetOHLCVStore(args.cache or "data/cache")
    provider = SyntheticBistProvider(seed=args.seed)
    pipeline = MarketDataPipeline(provider, store)

    end = datetime.now().astimezone().astimezone(tz=None)  # yerel saat
    start = end - timedelta(days=int(args.days * 1.6))
    print(f"Sentetik cache: {len(symbols)} sembol × {args.days} iş günü (5m → 15m/30m/1h/2h/4h/1d)")
    for symbol in symbols:
        result = pipeline.refresh_bist_5m(symbol=symbol, start=start, end=end)
        derived = ", ".join(sorted(result.derived))
        base_rows = len(result.base)
        print(f"  {symbol:<7} 5m={base_rows:>5} bar  türetilen: {derived}")
    print("Cache:", store.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
