from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from financial_dashboard.analysis_config import ANALYSIS_TIMEFRAMES
from financial_dashboard.data.parquet_store import ParquetOHLCVStore
from financial_dashboard.engines.market_structure_state import EVENT_BOS, EVENT_CHOCH
from financial_dashboard.engines.pattern_compression_core import PROFILE_VALUES
from financial_dashboard.ui.visuals import chip, inject_css, sparkline_color, sparkline_svg, symbol_card
from financial_dashboard.ui.charts import make_market_figure
from financial_dashboard.ui.runtime import (
    cache_fingerprint,
    discover_cached_symbols,
    inspect_symbol_cache,
    replay_cached_workspace,
    runnable_timeframes,
    watchlist_summaries_from_cache,
)
from financial_dashboard.ui.targeting_view_models import (
    target_clusters_frame,
    target_evidence_frame,
    targeting_summary_values,
)
from financial_dashboard.ui.view_models import (
    cache_status_frame,
    confluence_frame,
    event_zone_links_frame,
    ham_history_frame,
    ham_indicator_evidence_frame,
    ham_mtf_evidence_frame,
    location_outcomes_frame,
    mtf_matrix_frame,
    observer_facts_frame,
    opposing_conflicts_frame,
    overview_values,
    structure_events_frame,
    structure_history_frame,
    volume_deduplication_frame,
    volume_diagnostics_frame,
    volume_event_links_frame,
    volume_history_frame,
    volume_mtf_matrix_frame,
    volume_propagations_frame,
    volume_risk_transitions_frame,
    volume_shocks_frame,
    zones_frame,
)
from financial_dashboard.ui.watchlist_view_models import (
    target_distance_figure,
    watchlist_domain_status_frame,
    watchlist_summary_frame,
)
from financial_dashboard.ui.workspace_view_models import workspace_domain_status_frame


st.set_page_config(
    page_title="Financial Dashboard · Market Analysis Workspace",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.5rem; padding-bottom: 2rem;}
      [data-testid="stMetric"] {
        border: 1px solid rgba(128,128,128,.22);
        border-radius: .65rem;
        padding: .65rem .8rem;
      }
      [data-testid="stSidebar"] hr {margin: .85rem 0;}
      .fd-subtle {color: #6e7781; font-size: .9rem;}
    </style>
    """,
    unsafe_allow_html=True,
)
inject_css()


@st.cache_data(show_spinner=False)
def _cached_symbols(cache_root: str, epoch: int) -> tuple[str, ...]:
    del epoch
    return discover_cached_symbols(cache_root)


@st.cache_data(show_spinner=False)
def _cached_inspection(
    cache_root: str,
    symbol: str,
    fingerprint: tuple[tuple[str, int, int], ...],
    epoch: int,
):
    del fingerprint, epoch
    return inspect_symbol_cache(cache_root, symbol=symbol)


@st.cache_data(show_spinner="Analiz workspace yeniden oynatılıyor…")
def _cached_workspace(
    cache_root: str,
    symbol: str,
    timeframes: tuple[str, ...],
    profile: str,
    fingerprint: tuple[tuple[str, int, int], ...],
    epoch: int,
):
    del fingerprint, epoch
    return replay_cached_workspace(
        cache_root,
        symbol=symbol,
        timeframes=timeframes,
        pattern_profile=profile,
    )


@st.cache_data(show_spinner="Watchlist özeti hesaplanıyor…")
def _cached_watchlist_summaries(
    cache_root: str,
    symbols: tuple[str, ...],
    profile: str,
    fingerprints: tuple[tuple[tuple[str, int, int], ...], ...],
    epoch: int,
):
    del fingerprints, epoch
    return watchlist_summaries_from_cache(cache_root, symbols=symbols, pattern_profile=profile)


def _default_cache_root() -> str:
    configured = os.environ.get("FINANCIAL_DASHBOARD_CACHE")
    if configured:
        return configured
    return str(Path.cwd() / "data" / "cache")


def _show_empty_state(cache_root: str) -> None:
    st.info(
        "Bu dizinde temel zaman dilimlerine ait Parquet dosyası bulunamadı. "
        "Dosya biçimi `SEMBOL__zaman_dilimi.parquet` olmalıdır."
    )
    st.code(
        f"{cache_root}/BTC-USD__1d.parquet\n"
        f"{cache_root}/BTC-USD__4h.parquet\n"
        f"{cache_root}/BTC-USD__2h.parquet\n"
        f"{cache_root}/BTC-USD__1h.parquet\n"
        f"{cache_root}/BTC-USD__30m.parquet",
        language="text",
    )


def _domain_error(domain) -> str:
    if domain.error_type is None:
        return "unknown workspace error"
    return f"{domain.error_type}: {domain.error_message}"


def main() -> None:
    if "cache_epoch" not in st.session_state:
        st.session_state.cache_epoch = 0

    with st.sidebar:
        st.header("Yerel inceleme")
        cache_root_input = st.text_input(
            "Parquet cache dizini",
            value=_default_cache_root(),
            help="Provider çağrısı yapılmaz; yalnızca var olan yerel cache okunur.",
        )
        cache_root = str(Path(cache_root_input).expanduser().resolve(strict=False))
        if st.button("Cache'i yeniden tara", width="stretch"):
            st.session_state.cache_epoch += 1
            st.cache_data.clear()

        symbols = _cached_symbols(cache_root, st.session_state.cache_epoch)
        if symbols:
            symbol = st.selectbox("Sembol", symbols)
        else:
            symbol = ""
            st.caption("Keşfedilmiş sembol yok")

        profile = st.selectbox(
            "Pattern/Compression profili",
            PROFILE_VALUES,
            index=1,
            help="Bu ayar yalnız deterministik Pattern/Compression motoruna gider.",
        )
        st.divider()
        st.caption("Canonical analiz zaman dilimleri")
        st.code(" · ".join(ANALYSIS_TIMEFRAMES), language="text")
        st.caption(
            "Otomatik veri çekme yoktur. Açık veya eksik mumlar analitik durumu ilerletmez."
        )

    st.title("Financial Dashboard · Market Analysis Workspace")
    st.markdown(
        "<div class='fd-subtle'>Bağımsız motor replay'leri, causal ilişkiler ve "
        "inspection katmanı. Workspace yalnız execution coordinator'dır.</div>",
        unsafe_allow_html=True,
    )
    st.warning(
        "Inspection/debug · Bu arayüz al/sat sinyali, öneri, stop veya take-profit "
        "üretmez. Gösterilen liquidity target'ları yalnız betimleyici piyasa hedef "
        "kümeleridir; işlem talimatı değildir.",
        icon="🔎",
    )

    with st.expander("Nasıl okunur? (3 adım)", expanded=False):
        st.markdown(
            "1. **Observer state** — tüm bağımsız domain'lerin birleşik tanımlayıcı "
            "görünümü; karar değil, fotoğraftır.\n"
            "2. **MTF matrisi ve grafik** — beş zaman diliminde yön/konum; eksik "
            "zaman dilimi nötr sayılmaz.\n"
            "3. **Watchlist sekmesi** — cache'teki tüm semboller için tek satırlık "
            "özet; hedef kümesi mesafeleri tanımlayıcıdır."
        )

    if not symbol:
        _show_empty_state(cache_root)
        st.stop()

    fingerprint = cache_fingerprint(cache_root, symbol=symbol)
    statuses = _cached_inspection(
        cache_root,
        symbol,
        fingerprint,
        st.session_state.cache_epoch,
    )
    runnable = runnable_timeframes(statuses)

    if not runnable:
        st.error(
            "Bu sembol için yeniden oynatılabilir kapalı + tamamlanmış mum bulunamadı."
        )
        st.subheader("Veri kalitesi")
        st.dataframe(cache_status_frame(statuses), width="stretch", hide_index=True)
        st.stop()

    missing = tuple(tf for tf in ANALYSIS_TIMEFRAMES if tf not in runnable)
    if missing:
        st.warning(
            "Eksik veya geçersiz zaman dilimleri nötr sayılmaz; matriste açıkça "
            f"MISSING/INVALID gösterilir: {', '.join(missing)}"
        )

    try:
        workspace = _cached_workspace(
            cache_root,
            symbol,
            runnable,
            profile,
            fingerprint,
            st.session_state.cache_epoch,
        )
    except Exception as error:
        st.error(f"Workspace replay tamamlanamadı: {type(error).__name__}: {error}")
        st.subheader("Veri kalitesi")
        st.dataframe(cache_status_frame(statuses), width="stretch", hide_index=True)
        st.stop()

    result = workspace.observer
    ham_result = workspace.ham_result
    volume_result = workspace.volume_result
    targeting_result = workspace.targeting_result

    st.caption(
        f"{workspace.symbol} · replay: {', '.join(workspace.timeframes)} · as-of: "
        f"{result.observation.as_of}"
    )

    boundary_active = tuple(
        diagnostic.timeframe
        for diagnostic in result.structure_history
        if diagnostic.current_progression_uses_initial_structure
    )
    if boundary_active:
        st.warning(
            "Market Structure sol-sınır bağımlılığı: "
            f"{', '.join(boundary_active)}. Güncel ilerleme cache içindeki ilk yön "
            "kurulumuna dayanıyor; cache öncesi yapı bu pencereyle kanıtlanamaz.",
            icon="⚠️",
        )

    values = overview_values(result)
    metric_specs = (
        ("MTF pressure", values["MTF pressure"]),
        ("Recovery evidence", values["Recovery evidence"]),
        ("Up structure", values["Up structure"]),
        ("Down structure", values["Down structure"]),
        ("Location", values["Location"]),
        ("Observer state", values["Combined state"]),
    )
    for column, (label, value) in zip(st.columns(6), metric_specs, strict=True):
        column.metric(label, value)

    st.markdown(
        '<div class="fd-hero">'
        f"{chip(values['MTF pressure'])}"
        f"{chip(values['Recovery evidence'])}"
        f"{chip(values['Location'])}"
        f"{chip(values['Observer state'])}"
        f'<span class="fd-subtle" style="margin-left:.35rem">{workspace.symbol} · '
        f"as-of {result.observation.as_of}</span></div>",
        unsafe_allow_html=True,
    )

    (
        overview_tab,
        chart_tab,
        structure_tab,
        location_tab,
        ham_tab,
        volume_tab,
        targeting_tab,
        watchlist_tab,
        diagnostics_tab,
    ) = st.tabs(
        (
            "Genel görünüm",
            "Grafik",
            "Market Structure",
            "Zones & location",
            "Ham evidence",
            "Volume Participation",
            "Targeting",
            "Watchlist",
            "Diagnostics",
        )
    )

    with overview_tab:
        st.subheader("Bağımsız MTF matrisi")
        st.caption(
            "Beş temel zaman dilimi görünür kalır. Eksik veri nötr görüş değildir."
        )
        st.dataframe(
            mtf_matrix_frame(result, statuses),
            width="stretch",
            hide_index=True,
        )
        with st.expander("Domain durumu (ayrıntı)", expanded=False):
            st.dataframe(
                workspace_domain_status_frame(workspace),
                width="stretch",
                hide_index=True,
            )
        with st.expander("Observer gerçekleri", expanded=False):
            facts = observer_facts_frame(result)
            if facts.empty:
                st.info("Bu replay kesitinde ek gerilim veya açıklama gerçeği yok.")
            else:
                st.dataframe(facts, width="stretch", hide_index=True)

    with chart_tab:
        left, middle, right = st.columns((1.1, 2.2, 1.2))
        with left:
            chart_timeframe = st.selectbox(
                "Grafik zaman dilimi", result.timeframes, key="chart_timeframe"
            )
        with middle:
            chart_zone_timeframes = st.multiselect(
                "Gösterilecek zone zaman dilimleri",
                result.timeframes,
                default=(chart_timeframe,),
            )
        with right:
            bar_limit = st.slider("Mum sayısı", 50, 1000, 300, step=50)
        option_columns = st.columns(5)
        show_events = option_columns[0].checkbox("BOS/CHoCH", value=True)
        show_confluence = option_columns[1].checkbox("Confluence", value=False)
        show_conflicts = option_columns[2].checkbox("Opposing conflicts", value=False)
        show_nearest_targets = option_columns[3].checkbox("Nearest targets", value=True)
        show_all_target_clusters = option_columns[4].checkbox("All target clusters", value=False)
        figure = make_market_figure(
            result,
            timeframe=chart_timeframe,
            zone_timeframes=chart_zone_timeframes,
            bar_limit=bar_limit,
            show_events=show_events,
            show_confluence=show_confluence,
            show_conflicts=show_conflicts,
            targeting=targeting_result,
            show_nearest_targets=show_nearest_targets,
            show_all_target_clusters=show_all_target_clusters,
        )
        st.plotly_chart(figure, width="stretch")

    with structure_tab:
        st.subheader("History boundary & warm-up")
        st.dataframe(
            structure_history_frame(result),
            width="stretch",
            hide_index=True,
        )
        st.subheader("BOS / CHoCH event ledger")
        event_frame = structure_events_frame(result)
        filter_columns = st.columns(3)
        scopes = filter_columns[0].multiselect(
            "Scope", ("EXTERNAL", "INTERNAL"), default=("EXTERNAL", "INTERNAL")
        )
        event_types = filter_columns[1].multiselect(
            "Event", (EVENT_BOS, EVENT_CHOCH), default=(EVENT_BOS, EVENT_CHOCH)
        )
        event_timeframes = filter_columns[2].multiselect(
            "Timeframe", result.timeframes, default=result.timeframes
        )
        filtered_events = event_frame[
            event_frame["Scope"].isin(scopes)
            & event_frame["Event"].isin(event_types)
            & event_frame["Timeframe"].isin(event_timeframes)
        ]
        st.caption(
            "Causal available at, olayın diğer domainlerce ancak hangi anda "
            "bilinebildiğini gösterir."
        )
        st.dataframe(filtered_events, width="stretch", hide_index=True)

    with location_tab:
        zone_table = zones_frame(result)
        zone_filter_columns = st.columns(3)
        zone_sides = zone_filter_columns[0].multiselect(
            "Zone side", ("SUPPORT", "RESISTANCE"), default=("SUPPORT", "RESISTANCE")
        )
        zone_lifecycles = tuple(zone_table["Lifecycle"].dropna().unique())
        selected_lifecycles = zone_filter_columns[1].multiselect(
            "Lifecycle", zone_lifecycles, default=zone_lifecycles
        )
        selected_zone_tfs = zone_filter_columns[2].multiselect(
            "Zone timeframe", result.timeframes, default=result.timeframes
        )
        filtered_zones = zone_table[
            zone_table["Side"].isin(zone_sides)
            & zone_table["Lifecycle"].isin(selected_lifecycles)
            & zone_table["Timeframe"].isin(selected_zone_tfs)
        ]
        st.subheader("Typed zones")
        st.dataframe(filtered_zones, width="stretch", hide_index=True)

        confluence_view, conflict_view, outcomes_view, links_view = st.tabs(
            ("Confluence", "Opposing conflicts", "Causal outcomes", "Event-zone links")
        )
        with confluence_view:
            st.dataframe(confluence_frame(result), width="stretch", hide_index=True)
        with conflict_view:
            st.dataframe(
                opposing_conflicts_frame(result), width="stretch", hide_index=True
            )
        with outcomes_view:
            st.dataframe(
                location_outcomes_frame(result), width="stretch", hide_index=True
            )
        with links_view:
            st.dataframe(
                event_zone_links_frame(result), width="stretch", hide_index=True
            )

    with ham_tab:
        st.subheader("Ham Indicator Dashboard v2.3.7 · nötr evidence")
        st.caption(
            "Summary önce gelir; ayrıntılı indikatör ve geçmiş verisi inspection içindir. "
            "Ham system_state/system_bias karar otoritesi olarak kullanılmaz."
        )
        if not workspace.ham.is_ready:
            st.error(f"Ham evidence replay tamamlanamadı: {_domain_error(workspace.ham)}")
        elif ham_result is None:
            st.info("Ham evidence replay sonucu bulunmuyor.")
        else:
            st.dataframe(
                ham_mtf_evidence_frame(ham_result, statuses),
                width="stretch",
                hide_index=True,
            )
            detail_tab, history_tab = st.tabs(
                ("Latest indicator detail", "Confirmed history")
            )
            with detail_tab:
                detail_timeframe = st.selectbox(
                    "Ham detay zaman dilimi",
                    ham_result.timeframes,
                    key="ham_detail_timeframe",
                )
                detail_replay = ham_result.replay_for(detail_timeframe)
                st.caption(
                    f"{detail_timeframe} · profile={detail_replay.profile.value} · "
                    f"latest={detail_replay.latest_timestamp} · "
                    f"source={detail_replay.source_quality.status.value}"
                )
                st.dataframe(
                    ham_indicator_evidence_frame(
                        ham_result,
                        timeframe=detail_timeframe,
                    ),
                    width="stretch",
                    hide_index=True,
                )
            with history_tab:
                history_columns = st.columns((1.2, 1.0, 1.0))
                history_timeframe = history_columns[0].selectbox(
                    "Ham geçmiş zaman dilimi",
                    ham_result.timeframes,
                    key="ham_history_timeframe",
                )
                show_all_history = history_columns[1].checkbox(
                    "Tüm geçmiş",
                    value=False,
                    key="ham_history_all",
                )
                recent_limit = history_columns[2].number_input(
                    "Son mum",
                    min_value=10,
                    max_value=1000,
                    value=100,
                    step=10,
                    disabled=show_all_history,
                    key="ham_history_limit",
                )
                history = ham_history_frame(
                    ham_result,
                    timeframe=history_timeframe,
                    limit=None if show_all_history else int(recent_limit),
                )
                history_total = ham_result.replay_for(history_timeframe).bar_count
                st.caption(
                    f"Gösterilen {len(history)} / {history_total} teyitli mum."
                )
                st.dataframe(history, width="stretch", hide_index=True)

    with volume_tab:
        st.subheader("Volume Participation · causal MTF inspection")
        st.caption(
            "Same-TF Structure otoritesi korunur; lower-TF Volume yalnız destekler, "
            "karşı çıkar veya izler. Ham MTF hacimler toplanmaz."
        )
        if not workspace.volume.is_ready:
            st.error(
                "Volume Participation replay tamamlanamadı: "
                f"{_domain_error(workspace.volume)}"
            )
        elif volume_result is None:
            st.info("Volume Participation replay sonucu bulunmuyor.")
        else:
            pressure = volume_result.round2.pressure
            st.caption(
                f"MTF bağlam={pressure.state.value} · yönsel skor="
                f"{pressure.directional_score:.3f} · coverage="
                f"{pressure.evidence_coverage:.3f} · authority="
                f"{pressure.decision_authority}"
            )
            st.dataframe(
                volume_mtf_matrix_frame(volume_result, statuses),
                width="stretch",
                hide_index=True,
            )
            (
                volume_links_tab,
                volume_shock_tab,
                volume_progression_tab,
                volume_history_tab,
                volume_diagnostics_tab,
            ) = st.tabs(
                (
                    "Structure links & risks",
                    "Shock / fake / reclaim",
                    "Structure progression",
                    "Confirmed history",
                    "Diagnostics & dedup",
                )
            )
            with volume_links_tab:
                st.dataframe(
                    volume_event_links_frame(volume_result),
                    width="stretch",
                    hide_index=True,
                )
                st.dataframe(
                    volume_risk_transitions_frame(volume_result),
                    width="stretch",
                    hide_index=True,
                )
            with volume_shock_tab:
                st.dataframe(
                    volume_shocks_frame(volume_result),
                    width="stretch",
                    hide_index=True,
                )
            with volume_progression_tab:
                st.dataframe(
                    volume_propagations_frame(volume_result),
                    width="stretch",
                    hide_index=True,
                )
            with volume_history_tab:
                history_columns = st.columns((1.2, 1.0, 1.0))
                volume_history_timeframe = history_columns[0].selectbox(
                    "Volume geçmiş zaman dilimi",
                    volume_result.timeframes,
                    key="volume_history_timeframe",
                )
                show_all_volume_history = history_columns[1].checkbox(
                    "Tüm Volume geçmişi",
                    value=False,
                    key="volume_history_all",
                )
                volume_recent_limit = history_columns[2].number_input(
                    "Volume son mum",
                    min_value=10,
                    max_value=5000,
                    value=100,
                    step=10,
                    disabled=show_all_volume_history,
                    key="volume_history_limit",
                )
                volume_history = volume_history_frame(
                    volume_result,
                    timeframe=volume_history_timeframe,
                    limit=(
                        None
                        if show_all_volume_history
                        else int(volume_recent_limit)
                    ),
                )
                volume_history_total = volume_result.replay_for(
                    volume_history_timeframe
                ).bar_count
                st.caption(
                    f"Gösterilen {len(volume_history)} / {volume_history_total} teyitli "
                    "Volume mumu."
                )
                st.dataframe(volume_history, width="stretch", hide_index=True)
            with volume_diagnostics_tab:
                st.dataframe(
                    volume_diagnostics_frame(volume_result),
                    width="stretch",
                    hide_index=True,
                )
                st.dataframe(
                    volume_deduplication_frame(volume_result),
                    width="stretch",
                    hide_index=True,
                )

    with targeting_tab:
        st.subheader("Liquidity objectives · proximity-first inspection")
        st.caption(
            "Nearest ve highest-confluence ayrı çıktılardır. Liquidity hedef ankrajıdır; "
            "S/R, FVG, Order Block ve Engulfing yakınlık/dedup kurallarıyla cluster'ı "
            "zenginleştirir. Bu bölüm take-profit veya işlem kararı değildir."
        )
        if not workspace.targeting.is_ready:
            st.error(f"Targeting oluşturulamadı: {_domain_error(workspace.targeting)}")
        elif targeting_result is None:
            st.info("Targeting snapshot bulunmuyor.")
        else:
            st.json(targeting_summary_values(targeting_result))
            cluster_view, evidence_view = st.tabs(("Target clusters", "Causal evidence"))
            with cluster_view:
                clusters = target_clusters_frame(targeting_result)
                if clusters.empty:
                    st.info("Bu snapshot'ta aktif target cluster yok.")
                else:
                    st.dataframe(clusters, width="stretch", hide_index=True)
            with evidence_view:
                evidence_frame = target_evidence_frame(targeting_result)
                if evidence_frame.empty:
                    st.info("Aktif cluster evidence kaydı yok.")
                else:
                    st.dataframe(evidence_frame, width="stretch", hide_index=True)

    with watchlist_tab:
        st.subheader("Watchlist · cache geneli tanımlayıcı özet")
        st.caption(
            "Cache kökünde keşfedilen tüm semboller için tek satırlık workspace "
            "özeti: domain health, observer state ve en yakın hedef kümesi mesafeleri. "
            "Her sembol tam workspace replay gerektirir; sonuç cache parmak iziyle "
            "saklanır. Eksik zaman dilimi olan semboller ERROR satırı olarak açıkça "
            "gösterilir, sessizce nötr sayılmaz. Bu tablo al/sat sinyali değildir."
        )
        if len(symbols) <= 1:
            st.info("Watchlist özeti için cache'te birden fazla sembol bekleniyor.")
        else:
            compute_watchlist = st.toggle(
                "Watchlist özetini hesapla",
                value=False,
                key="watchlist_compute",
                help="Her sembol için tam workspace replay çalıştırır; ilk hesaplama "
                "sembol sayısına göre dakikalar sürebilir.",
            )
            if len(symbols) > 20:
                st.warning(
                    f"Cache'te {len(symbols)} sembol keşfedildi; ilk hesaplama uzun sürebilir.",
                    icon="⏳",
                )
            if not compute_watchlist:
                st.info(f"{len(symbols)} sembol keşfedildi; özet hesaplaması kapalı.")
            else:
                watchlist_fingerprints = tuple(
                    cache_fingerprint(cache_root, symbol=symbol) for symbol in symbols
                )
                try:
                    summaries = _cached_watchlist_summaries(
                        cache_root,
                        tuple(symbols),
                        profile,
                        watchlist_fingerprints,
                        st.session_state.cache_epoch,
                    )
                except Exception as error:
                    st.error(
                        f"Watchlist özeti hesaplanamadı: {type(error).__name__}: {error}"
                    )
                else:
                    daily_closes: dict[str, list[float]] = {}
                    store = ParquetOHLCVStore(cache_root)
                    for summary in summaries:
                        closes_frame = store.load(summary.symbol, "1d")
                        daily_closes[summary.symbol] = (
                            [] if closes_frame.empty else [float(value) for value in closes_frame["close"].tail(40)]
                        )

                    cards = "".join(
                        symbol_card(
                            summary,
                            sparkline_svg(
                                daily_closes.get(summary.symbol, []),
                                color=sparkline_color(daily_closes.get(summary.symbol, [])),
                            ),
                        )
                        for summary in summaries
                    )
                    st.markdown(f'<div class="fd-grid">{cards}</div>', unsafe_allow_html=True)

                    distance_figure = target_distance_figure(summaries)
                    if distance_figure is not None:
                        st.plotly_chart(
                            distance_figure,
                            width="stretch",
                            config={"displayModeBar": False},
                        )

                    with st.expander("Tablo ve domain durumu detayı", expanded=False):
                        st.dataframe(
                            watchlist_summary_frame(summaries),
                            width="stretch",
                            hide_index=True,
                        )
                        detail_symbol = st.selectbox(
                            "Domain durumu detayı",
                            [summary.symbol for summary in summaries],
                            key="watchlist_detail_symbol",
                        )
                        chosen = next(
                            summary for summary in summaries if summary.symbol == detail_symbol
                        )
                        if chosen.is_ready:
                            st.dataframe(
                                watchlist_domain_status_frame(chosen),
                                width="stretch",
                                hide_index=True,
                            )
                        else:
                            st.error(chosen.replay_error or "Replay hatası bilinmiyor.")

    with diagnostics_tab:
        st.subheader("Workspace domain health")
        st.dataframe(
            workspace_domain_status_frame(workspace),
            width="stretch",
            hide_index=True,
        )
        st.subheader("Cache freshness & source quality")
        st.dataframe(cache_status_frame(statuses), width="stretch", hide_index=True)
        st.caption(
            "Replay girdisi yalnız `is_closed=True` ve `is_complete=True` satırlardır."
        )
        st.subheader("Usable replay range & structural warm-up")
        st.dataframe(
            structure_history_frame(result),
            width="stretch",
            hide_index=True,
        )


main()
