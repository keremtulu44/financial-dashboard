# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
semantic versioning.

The baseline workspace behaviour (deterministic OHLCV cache, causal evidence
discipline, Three-Domain observer, Ham/Volume/Stabil Support/Liquidity/Order
Block/FVG-Engulfing domains, TargetEvidence clustering, Streamlit inspection
UI) is documented in `docs/market_analysis_workspace_contract.md` and reached
its current shape at `0.1.0`.

## [Unreleased]

### Added

- Watchlist batch replay CLI: run the full `MarketAnalysisWorkspace` across
  many cached symbols and archive one descriptive summary row per symbol/run
  (JSONL archive + console table), without introducing any decision authority.
- Watchlist refresh CLI: incremental right-edge cache refresh per symbol and
  timeframe (Yahoo daily; TradingView intraday when the optional `live` extra
  is installed), with cache-only validation mode and a dry-run report.
- Target visitation measurement: retrospective per-cluster occurrence ledger
  and per-cluster aggregates (envelope touch, Liquidity-anchor hit, pass-through
  within a fixed future-bar horizon) computed on top of the causal targeting
  historical replay, with a JSONL archive and fixed no-prediction measures.
- Streamlit main page "Watchlist" tab: opt-in cross-symbol summary that replays
  every discovered cache symbol through the workspace and shows one descriptive
  row per symbol (observer state, reference price, nearest cluster distances,
  missing timeframes, errors) plus per-symbol domain health. Results are cached
  per cache fingerprint and epoch; the UI stays a cache-read-only inspection
  surface with no decision authority.

### Changed

- Visual overhaul of the Streamlit main page: fixed state-vocabulary color CSS
  with colored state chips and a per-symbol observer hero strip, a "Nasıl
  okunur?" reading guide, Watchlist tab rendered as symbol cards with close-series
  sparklines plus a grouped nearest-target distance bar figure, and the raw
  summary/domain tables moved into a collapsed detail expander.
- Main market chart gained a volume context panel (direction-colored bars under
  the candles); all overlay shapes (structure zones, confluence, conflicts,
  target clusters, liquidity anchors) are now bound to the price axis so they
  never smear onto the volume row on subplot figures.

- `daily_context.py` weekly resampling uses `Series.dt.day_of_week` instead of
  the deprecated `Series.dt.weekday` (removes the pandas 4 deprecation warning).
- `.env.example` now documents the real configuration surface
  (`FINANCIAL_DASHBOARD_CACHE`, live-refresh credential notes) instead of an
  unused `MARKET_DATA_API_KEY` placeholder.

### Fixed

- Targeting chart layers no longer collide the cluster envelope annotation with
  the Liquidity-anchor line annotation when the anchor sits on the envelope
  edge; the anchor price is now part of the cluster annotation text and the
  anchor line renders without its own label. `LIQUIDITY_TARGET` and
  `TECHNICAL_ZONE` clusters use distinct fill/line colors.
- Semantic targeting evidence tables (objectives, reaction zones) keep their
  column contract when empty instead of rendering column-less frames.

### Tests

- Added `1_Target_Replay` page AppTest coverage: default minimum-bar gate,
  replay execution, timeline rendering, and metric vocabulary.
- Added main-page AppTest coverage for the opt-in watchlist summary tab and
  multi-symbol watchlist view-model tests.
