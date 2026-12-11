"""Brifing paneli: FastAPI/uvicorn ile sade ama görsel açıdan zengin mobil arayüz.

Özellikler: fiyat seviye haritası (SVG), güven göstergesi, yön geçmişi şeridi,
dün/bugün karşılaştırması, ⚠ denetim bayrakları ve şablon seçimi.

Termux dahil her ortamda:

    financial-dashboard-ai --host 0.0.0.0 --port 8000

Sözleşme: docs/ai_briefing_contract.md
"""

from __future__ import annotations

import argparse
from typing import Any

from financial_dashboard.ai_briefing.journal import BriefingJournal, normalize_date, normalize_symbol
from financial_dashboard.ai_briefing.prompt import available_templates
from financial_dashboard.ai_briefing.provider import load_provider_from_env
from financial_dashboard.ai_briefing.service import DEFAULT_BIST50_SYMBOLS, BriefingService

HTML_PAGE = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Günlük AI Brifing</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #f7f7f5; --card: #ffffff; --ink: #1c1c1c; --muted: #6b7280;
    --line: #8883; --accent: #2563eb; --ok: #1a7f37; --warn: #b45309; --bad: #b42318;
    --long: #1a7f37; --short: #b42318; --neutral: #6b7280;
    --support: rgba(26,127,55,.16); --resistance: rgba(180,35,24,.14);
    --cluster: rgba(109,40,217,.13); --entry: rgba(37,99,235,.18);
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#111214; --card:#1b1d21; --ink:#e8e8e6; --muted:#9aa0aa; --line:#ffffff22; }
  }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 12px; background: var(--bg); color: var(--ink); }
  .wrap { max-width: 880px; margin-inline: auto; }
  h1 { font-size: 1.35rem; margin: 6px 0 2px; }
  .sub { color: var(--muted); font-size: .85rem; margin-bottom: 12px; }
  .bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 10px; }
  button, select { font-size: 1rem; padding: 9px 13px; border-radius: 10px; border: 1px solid var(--line);
    background: var(--card); color: inherit; min-height: 42px; }
  button { cursor: pointer; font-weight: 600; }
  button.primary { background: var(--accent); color: #fff; border-color: transparent; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 14px; margin-bottom: 14px;
    box-shadow: 0 1px 3px rgba(0,0,0,.06); }
  .card-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .symbol { font-size: 1.35rem; font-weight: 800; letter-spacing: .3px; }
  .badge { display: inline-block; padding: 4px 14px; border-radius: 999px; font-weight: 700; font-size: .88rem; }
  .LONG { background: var(--long); color: #fff; } .SHORT { background: var(--short); color: #fff; }
  .NEUTRAL { background: var(--neutral); color: #fff; }
  .chip { display: inline-block; background: #8882; border-radius: 8px; padding: 2px 8px; margin: 2px; font-size: .78rem; }
  .status-OK { color: var(--ok); font-weight: 700; }
  .status-FLAGGED { color: var(--warn); font-weight: 700; }
  .status-INVALID_RESPONSE, .status-PROVIDER_ERROR, .status-WORKSPACE_ERROR { color: var(--bad); font-weight: 700; }
  .gauge-row { display: flex; align-items: center; gap: 12px; margin: 10px 0; flex-wrap: wrap; }
  .summary { line-height: 1.55; font-size: 1.02rem; margin: 10px 0; }
  .note { color: var(--muted); font-size: .92rem; line-height: 1.5; }
  .section-title { font-size: .8rem; text-transform: uppercase; letter-spacing: .08em; color: var(--muted);
    margin: 14px 0 6px; font-weight: 700; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }
  .kv { background: #8881; border-radius: 10px; padding: 8px 10px; }
  .kv b { display: block; font-size: .72rem; color: var(--muted); font-weight: 600; text-transform: uppercase; }
  .kv .val { font-size: 1.05rem; font-weight: 700; font-variant-numeric: tabular-nums; }
  .flag { border-left: 4px solid var(--warn); background: #b4530914; padding: 8px 10px; margin: 6px 0; border-radius: 8px; }
  .flag.bad { border-left-color: var(--bad); background: #b4231814; }
  .flag .code { font-weight: 700; }
  .flag .sentence { color: var(--muted); font-size: .85rem; display: block; margin-top: 3px; }
  ul { padding-left: 18px; margin: 6px 0; line-height: 1.5; }
  details { margin-top: 8px; }
  summary { cursor: pointer; font-weight: 700; padding: 6px 0; }
  .cmp { font-size: .9rem; margin: 8px 0; padding: 8px 10px; background: #8881; border-radius: 10px; }
  .up { color: var(--ok); font-weight: 700; } .down { color: var(--bad); font-weight: 700; }
  .same { color: var(--muted); }
  .map-box { background: #8881; border-radius: 12px; padding: 10px; margin: 8px 0; }
  .map-legend { display: flex; gap: 10px; flex-wrap: wrap; font-size: .74rem; color: var(--muted); margin-top: 6px; }
  .map-legend i { display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 4px; vertical-align: -1px; }
  .hist { display: flex; align-items: flex-end; gap: 5px; height: 58px; padding: 6px 4px 2px; overflow-x: auto; }
  .hist .day { display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 34px; }
  .hist .bar- { width: 16px; border-radius: 4px 4px 0 0; min-height: 3px; }
  .hist .lbl { font-size: .62rem; color: var(--muted); }
  .scan-box { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 12px; margin-bottom: 14px; }
  .scan-row { display: flex; align-items: center; gap: 8px; padding: 7px 8px; border-radius: 10px; border-left: 4px solid transparent; }
  .scan-row + .scan-row { border-top: 1px solid var(--line); }
  .scan-row.sel { border-left-color: var(--ok); background: #1a7f3710; }
  .scan-row.err { border-left-color: var(--bad); }
  .scan-rank { width: 26px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); font-size: .85rem; }
  .scan-sym { font-weight: 700; min-width: 72px; }
  .scan-score { min-width: 110px; display: flex; align-items: center; gap: 6px; }
  .score-track { flex: 1; height: 8px; border-radius: 999px; background: #8883; overflow: hidden; }
  .score-fill { height: 100%; border-radius: 999px; background: var(--accent); }
  .scan-reasons { flex: 1; display: flex; gap: 4px; flex-wrap: wrap; }
  .scan-flag { font-size: .72rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: #1a7f3722; color: var(--ok); white-space: nowrap; }
  .scan-flag.no { background: #8882; color: var(--muted); }
  .muted { color: var(--muted); }
  .gen-status { min-height: 1.2em; margin: 4px 0 12px; font-size: .9rem; }
  .empty { text-align: center; padding: 32px 12px; color: var(--muted); }
  .weekend-tag { background: #7c3aed22; color: #7c3aed; }
</style>
</head>
<body>
<div class="wrap">
  <h1>📊 Günlük AI Brifing</h1>
  <div class="sub">Kanıt temelli, kaynak işaretli gün sonu yorumları · kayıtlar cihazda saklanır</div>
  <div class="bar">
    <button id="prevDay" title="Önceki gün">◀</button>
    <select id="daySelect" aria-label="Tarih"></select>
    <button id="nextDay" title="Sonraki gün">▶</button>
    <select id="templateSelect" aria-label="Brifing şablonu">__TEMPLATES__</select>
    <button id="generateBtn" class="primary">Üret</button>
    <button id="reloadBtn">Yenile</button>
  </div>
  <div id="generateStatus" class="gen-status muted"></div>
  <div id="content" class="muted">Yükleniyor…</div>
</div>

<script>
const fmt = v => (v === null || v === undefined) ? "—" : v;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function fetchJSON(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const body = await res.json().catch(() => ({detail: res.statusText}));
    throw new Error(body.detail || res.statusText);
  }
  return res.json();
}

/* ---------- Güven göstergesi (SVG gauge) ---------- */
function gaugeSVG(value) {
  if (value === null || value === undefined) return `<span class="muted">güven: —</span>`;
  const pct = Math.max(0, Math.min(100, value)) / 100;
  const r = 26, cx = 34, cy = 34, circ = 2 * Math.PI * r;
  const color = value >= 61 ? "var(--ok)" : value >= 41 ? "var(--warn)" : "var(--muted)";
  return `<svg width="68" height="68" viewBox="0 0 68 68" role="img" aria-label="güven ${Math.round(value)}">
    <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#8883" stroke-width="7"/>
    <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${color}" stroke-width="7"
      stroke-linecap="round" stroke-dasharray="${circ}" stroke-dashoffset="${circ * (1 - pct)}"
      transform="rotate(-90 ${cx} ${cy})"/>
    <text x="34" y="39" text-anchor="middle" font-size="16" font-weight="700" fill="currentColor">${Math.round(value)}</text>
  </svg>`;
}

/* ---------- Fiyat seviye haritası (SVG) ---------- */
function levelMapSVG(rec) {
  const doms = (rec.digest && rec.digest.domains) || {};
  const tgt = doms.targeting || {};
  const plan = (rec.briefing && rec.briefing.trade_plan) || {};
  const bands = [];
  const lines = [];
  (doms.location && doms.location.established_zones || []).forEach(z => {
    if (typeof z.low === "number" && typeof z.high === "number")
      bands.push({ low: z.low, high: z.high, kind: z.side === "SUPPORT" ? "support" : "resistance", label: "" });
  });
  (tgt.clusters || []).forEach(c => {
    if (typeof c.envelope_low === "number" && typeof c.envelope_high === "number")
      bands.push({ low: c.envelope_low, high: c.envelope_high, kind: "cluster", label: "" });
  });
  const ez = plan.entry_zone || {};
  if (typeof ez.low === "number" && typeof ez.high === "number")
    bands.push({ low: ez.low, high: ez.high, kind: "entry", label: "giriş" });
  if (typeof tgt.current_price === "number") lines.push({ v: tgt.current_price, kind: "price", label: "fiyat" });
  if (typeof plan.stop === "number") lines.push({ v: plan.stop, kind: "stop", label: "stop" });
  (plan.targets || []).forEach((t, i) => {
    if (typeof t.price === "number") lines.push({ v: t.price, kind: "target", label: "h" + (i + 1) });
  });
  const vals = [...bands.flatMap(b => [b.low, b.high]), ...lines.map(l => l.v)];
  if (!vals.length) return "";
  let min = Math.min(...vals), max = Math.max(...vals);
  const pad = (max - min) * 0.10 || Math.max(1, Math.abs(max) * 0.01);
  min -= pad; max += pad;
  const W = 320, H = 190, top = 8, bottom = 18, x0 = 52, x1 = 268;
  const y = v => top + (max - v) / (max - min) * (H - top - bottom);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="fiyat seviye haritası">`;
  svg += `<rect x="0" y="0" width="${W}" height="${H}" rx="10" fill="transparent"/>`;
  const bandColor = { support: "var(--support)", resistance: "var(--resistance)", cluster: "var(--cluster)", entry: "var(--entry)" };
  bands.forEach(b => {
    const yh = y(b.high), yl = y(b.low);
    svg += `<rect x="${x0}" y="${Math.min(yh, yl)}" width="${x1 - x0}" height="${Math.max(3, Math.abs(yl - yh))}" rx="4" fill="${bandColor[b.kind] || '#8883'}"/>`;
    if (b.label) svg += `<text x="${x0 + 5}" y="${Math.min(yh, yl) + 11}" font-size="9" fill="currentColor" opacity=".75">${b.label}</text>`;
  });
  const lineColor = { price: "currentColor", stop: "var(--bad)", target: "var(--ok)" };
  lines.forEach(l => {
    const ly = y(l.v);
    const dash = l.kind === "price" ? "" : ` stroke-dasharray="5 4"`;
    svg += `<line x1="${x0}" y1="${ly}" x2="${x1}" y2="${ly}" stroke="${lineColor[l.kind]}" stroke-width="${l.kind === 'price' ? 2.2 : 1.6}"${dash}/>`;
    svg += `<text x="${x1 + 4}" y="${ly + 3.5}" font-size="9.5" fill="${lineColor[l.kind]}" font-weight="600">${l.label} ${(+l.v).toFixed(2)}</text>`;
    svg += `<text x="${x0 - 4}" y="${ly + 3.5}" font-size="9" text-anchor="end" fill="currentColor" opacity=".55">${(+l.v).toFixed(2)}</text>`;
  });
  svg += `</svg>`;
  const legend = `<div class="map-legend">
    <span><i style="background:var(--support)"></i>destek</span>
    <span><i style="background:var(--resistance)"></i>direnç</span>
    <span><i style="background:var(--cluster)"></i>hedef kümesi</span>
    <span><i style="background:var(--entry)"></i>giriş</span>
    <span><i style="background:var(--ok)"></i>hedef</span>
    <span><i style="background:var(--bad)"></i>stop</span>
  </div>`;
  return `<div class="map-box"><div class="section-title" style="margin-top:0">Fiyat Seviye Haritası</div>${svg}${legend}</div>`;
}

/* ---------- Yön geçmişi şeridi ---------- */
function historyStrip(history) {
  if (!history || !history.length) return "";
  const items = history.slice(-10);
  const colorOf = d => d === "LONG" ? "var(--long)" : d === "SHORT" ? "var(--short)" : "var(--neutral)";
  const bars = items.map(h => {
    const conf = (h.confidence === null || h.confidence === undefined) ? 8 : Math.max(6, h.confidence * 0.42);
    return `<div class="day" title="${esc(h.date)} · ${esc(h.direction || '?')} · güven ${fmt(h.confidence)}">
      <div class="bar-" style="height:${conf}px;background:${colorOf(h.direction)}"></div>
      <div class="lbl">${esc(h.date.slice(5))}</div>
    </div>`;
  }).join("");
  return `<div class="section-title">Yön Günlükleri</div><div class="hist">${bars}</div>`;
}

/* ---------- Kart ---------- */
function flagClass(code) {
  return (code === "bilinmeyen_atıf" || code === "geçersiz_json" || code === "sağlayıcı_hatası") ? "flag bad" : "flag";
}

function renderRecord(rec, prev, history) {
  const b = rec.briefing;
  const status = rec.status || "?";
  const templateChip = rec.template ? `<span class="chip ${rec.template === 'hafta_sonu' ? 'weekend-tag' : ''}">${esc(rec.template)}</span>` : "";
  if (!b) {
    return `<div class="card"><div class="card-head"><span class="symbol">${esc(rec.symbol)}</span>
      ${templateChip}<span class="status-${esc(status)}">${esc(status)}</span></div>
      ${rec.error ? `<p class="note">${esc(rec.error)}</p>` : ""}
      ${(rec.flags || []).map(f => `<div class="${flagClass(f.code)}"><span class="code">⚠ ${esc(f.code)}</span> — ${esc(f.detail)}</div>`).join("")}
    </div>`;
  }
  const flags = (b.flags || []).map(f => `<div class="${flagClass(f.code)}"><span class="code">⚠ ${esc(f.code)}</span> — ${esc(f.detail)}${f.sentence ? `<span class="sentence">"${esc(f.sentence)}"</span>` : ""}</div>`).join("");
  const risks = (b.key_risks || []).map(r => `<li>${esc(r.text)} <span class="chip">${esc(r.evidence || "")}</span></li>`).join("");
  const gaps = (b.evidence_gaps || []).map(g => `<li>${esc(g)}</li>`).join("");
  const cited = (b.cited_evidence_ids || []).map(id => `<span class="chip">${esc(id)}</span>`).join("");
  const plan = b.trade_plan || {};
  const ez = plan.entry_zone || {};
  const targets = (plan.targets || []).map((t, i) => `<div class="kv"><b>Hedef ${i + 1}</b><div class="val">${fmt(t.price)}</div><span class="chip">${esc(t.basis_evidence || "")}</span></div>`).join("");
  const planHtml = (plan.entry_zone || plan.stop || targets) ? `
    <div class="grid">
      <div class="kv"><b>Giriş bölgesi</b><div class="val">${fmt(ez.low)} – ${fmt(ez.high)}</div></div>
      <div class="kv"><b>Stop</b><div class="val">${fmt(plan.stop)}</div></div>
      ${targets}
    </div>
    ${plan.note ? `<p class="note">${esc(plan.note)}</p>` : ""}
    ${plan.invalidation ? `<p class="note"><b>Geçersizlik:</b> ${esc(plan.invalidation)}</p>` : ""}` : "";
  let cmp = "";
  if (prev && prev.briefing) {
    const pd = prev.briefing.direction, cd = b.direction;
    const pc = prev.briefing.confidence, cc = b.confidence;
    const dirCls = pd === cd ? "same" : (cd === "LONG" ? "up" : cd === "SHORT" ? "down" : "same");
    const delta = (pc !== null && pc !== undefined && cc !== null && cc !== undefined) ? Math.round(cc - pc) : null;
    cmp = `<div class="cmp">Dünle fark: yön <span class="${dirCls}">${esc(pd)} → ${esc(cd)}</span>`
      + (delta !== null ? ` · güven ${fmt(pc)} → ${fmt(cc)} (${delta >= 0 ? "+" : ""}${delta})` : "") + `</div>`;
  } else {
    cmp = `<div class="cmp muted">Karşılaştırılacak önceki gün kaydı yok.</div>`;
  }
  return `<div class="card">
    <div class="card-head">
      <span class="symbol">${esc(rec.symbol)}</span>
      <span class="badge ${esc(b.direction)}">${esc(b.direction)}</span>
      ${templateChip}
      <span class="status-${esc(status)}">${esc(status)}</span>
    </div>
    <div class="gauge-row">${gaugeSVG(b.confidence)}
      <div class="muted" style="flex:1;min-width:180px">${esc(b.confidence_note || "")}</div>
    </div>
    ${cmp}
    ${historyStrip(history)}
    <div class="summary">${esc(b.summary)}</div>
    ${levelMapSVG(rec)}
    ${planHtml ? `<div class="section-title">İşlem Planı Taslağı</div>${planHtml}` : ""}
    ${risks ? `<details open><summary>Riskler (${(b.key_risks || []).length})</summary><ul>${risks}</ul></details>` : ""}
    ${gaps ? `<details><summary>Kanıt boşlukları (${(b.evidence_gaps || []).length})</summary><ul>${gaps}</ul></details>` : ""}
    ${flags ? `<details open><summary>⚠ Denetim Uyarıları (${(b.flags || []).length})</summary>${flags}</details>` : ""}
    ${cited ? `<details><summary>Kanıt kaynakları (${(b.cited_evidence_ids || []).length})</summary><div>${cited}</div></details>` : ""}
  </div>`;
}

/* ---------- Tarama hunisi tablosu ---------- */
function renderScan(report) {
  if (!report || !(report.symbols || []).length) return "";
  const selected = new Set(report.selected || []);
  const rows = [...(report.symbols || [])]
    .sort((a, b) => (b.score - a.score) || String(a.symbol).localeCompare(String(b.symbol)))
    .map((item, i) => {
      const isSel = selected.has(item.symbol);
      const isErr = item.status === "WORKSPACE_ERROR";
      const reasons = (item.reasons || []).slice(0, 3).map(r =>
        `<span class="chip">${esc(String(r).split("[K:")[0].trim().slice(0, 26))}</span>`).join("");
      return `<div class="scan-row ${isSel ? "sel" : ""} ${isErr ? "err" : ""}">
        <div class="scan-rank">${i + 1}</div>
        <div class="scan-sym">${esc(item.symbol)}</div>
        <div class="scan-score">
          <div class="score-track"><div class="score-fill" style="width:${Math.max(2, Math.min(100, item.score || 0))}%"></div></div>
          <b>${fmt(item.score)}</b>
        </div>
        <div class="scan-reasons">${reasons}</div>
        <div class="scan-flag ${isSel ? "" : "no"}">${isSel ? "AI ✓" : (isErr ? "hata" : "elendi")}</div>
      </div>`;
    }).join("");
  const refreshNote = (report.refresh_notes && Object.keys(report.refresh_notes).length)
    ? `<div class="muted" style="font-size:.8rem;margin-top:6px">Veri tazeleme etkin: Yahoo 1d + tvDatafeed 15m</div>` : "";
  return `<div class="scan-box">
    <div class="section-title" style="margin-top:0">Tarama Hunisi — ${(report.selected || []).length} / ${(report.symbols || []).length} seçildi
      <span class="muted" style="text-transform:none;font-weight:400"> · min puan ${fmt(report.min_score)} · üst sınır ${fmt(report.top_k)}</span></div>
    ${rows}${refreshNote}
  </div>`;
}

/* ---------- Veri yükleme ---------- */
async function loadDays() {
  const days = await fetchJSON("/api/days");
  const select = document.getElementById("daySelect");
  select.innerHTML = days.map(d => `<option value="${d}">${d}</option>`).join("") || `<option value="">kayıt yok</option>`;
  if (days.length) await loadDay(days[0]);
  else document.getElementById("content").innerHTML = `<div class="empty">Henüz brifing kaydı yok.<br>Şablonu seçip <b>Üret</b> düğmesiyle başlayın.</div>`;
}

async function loadDay(day) {
  if (!day) return;
  document.getElementById("daySelect").value = day;
  const data = await fetchJSON(`/api/day/${day}`);
  const content = document.getElementById("content");
  const records = data.records || [];
  if (!records.length) {
    content.innerHTML = `<div class="empty">${day} için kayıt yok.</div>`;
    return;
  }
  const histories = {};
  await Promise.all(records.map(async rec => {
    try { histories[rec.symbol] = await fetchJSON(`/api/history/${encodeURIComponent(rec.symbol)}`); }
    catch (e) { histories[rec.symbol] = []; }
  }));
  content.innerHTML = renderScan(data.scan)
    + records.map(rec => renderRecord(rec, (data.comparisons || {})[rec.symbol], histories[rec.symbol])).join("");
}

document.getElementById("daySelect").addEventListener("change", e => loadDay(e.target.value));
document.getElementById("prevDay").addEventListener("click", async () => {
  const days = await fetchJSON("/api/days");
  const idx = days.indexOf(document.getElementById("daySelect").value);
  if (idx >= 0 && idx + 1 < days.length) loadDay(days[idx + 1]);
});
document.getElementById("nextDay").addEventListener("click", async () => {
  const days = await fetchJSON("/api/days");
  const idx = days.indexOf(document.getElementById("daySelect").value);
  if (idx > 0) loadDay(days[idx - 1]);
});
document.getElementById("reloadBtn").addEventListener("click", () => loadDay(document.getElementById("daySelect").value));
document.getElementById("generateBtn").addEventListener("click", async () => {
  const status = document.getElementById("generateStatus");
  const template = document.getElementById("templateSelect").value;
  status.textContent = `"${template}" şablonuyla üretiliyor…`;
  try {
    const result = await fetchJSON("/api/generate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ template }),
    });
    status.textContent = `${(result.records || []).length} sembol işlendi (${template}).`;
    await loadDays();
    if (result.date) await loadDay(result.date);
  } catch (err) {
    status.textContent = "Hata: " + err.message;
  }
});

loadDays().catch(err => document.getElementById("content").textContent = "Hata: " + err.message);
</script>
</body>
</html>
"""


def _template_options() -> str:
    return "\n".join(
        f'<option value="{name}">{name.replace("_", " ")}</option>' for name in available_templates()
    )


def create_app(
    *,
    journal: BriefingJournal | None = None,
    service: BriefingService | None = None,
    symbols: list[str] | tuple[str, ...] | None = None,
) -> Any:
    """FastAPI uygulaması üretir (bağımlılık hafif kalsın diye import içeride)."""

    from fastapi import FastAPI, HTTPException
    from fastapi.responses import HTMLResponse, JSONResponse

    journal_obj = journal if journal is not None else BriefingJournal()
    symbol_list = list(symbols) if symbols else list(DEFAULT_BIST50_SYMBOLS)
    page_html = HTML_PAGE.replace("__TEMPLATES__", _template_options())

    app = FastAPI(title="Günlük AI Brifing", version="1.1.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return page_html

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "journal_root": str(journal_obj.root),
            "generation_enabled": service is not None,
            "templates": list(available_templates()),
        }

    @app.get("/api/days")
    def days() -> list[str]:
        return journal_obj.list_days()

    @app.get("/api/day/{day}")
    def day(day: str) -> dict[str, Any]:
        try:
            date_text = normalize_date(day)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        records = journal_obj.load_day(date_text)
        previous = journal_obj.previous_day(date_text)
        comparisons: dict[str, Any] = {}
        for record in records:
            symbol = str(record.get("symbol", ""))
            prev = journal_obj.previous_record(date_text, symbol)
            if prev is not None:
                comparisons[symbol] = prev
        return {
            "date": date_text,
            "previous_date": previous,
            "records": records,
            "comparisons": comparisons,
            "scan": journal_obj.load_scan(date_text),
        }

    @app.get("/api/history/{symbol}")
    def history(symbol: str) -> list[dict[str, Any]]:
        normalized = normalize_symbol(symbol)
        items: list[dict[str, Any]] = []
        for date_text in sorted(journal_obj.list_days()):
            record = journal_obj.load(date_text, normalized)
            if record is None:
                continue
            briefing = record.get("briefing") if isinstance(record.get("briefing"), dict) else {}
            items.append(
                {
                    "date": date_text,
                    "direction": briefing.get("direction"),
                    "confidence": briefing.get("confidence"),
                    "status": record.get("status"),
                    "template": record.get("template"),
                }
            )
        return items

    @app.get("/api/scan/{day}")
    def scan_report(day: str) -> dict[str, Any]:
        try:
            date_text = normalize_date(day)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        report = journal_obj.load_scan(date_text)
        if report is None:
            raise HTTPException(status_code=404, detail=f"tarama raporu yok: {date_text}")
        return report

    @app.get("/api/briefing/{day}/{symbol}")
    def briefing(day: str, symbol: str) -> dict[str, Any]:
        try:
            date_text = normalize_date(day)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        record = journal_obj.load(date_text, symbol)
        if record is None:
            raise HTTPException(status_code=404, detail=f"kayıt yok: {date_text} / {symbol}")
        return record

    @app.post("/api/generate")
    def generate(body: dict[str, Any] | None = None) -> JSONResponse:
        if service is None:
            return JSONResponse(
                status_code=503,
                content={
                    "detail": (
                        "Üretim servisi yapılandırılmamış. LLM sağlayıcı ortam "
                        "değişkenlerini tanımlayın (docs/ai_briefing_contract.md §8) "
                        "veya financial-dashboard-ai-generate komutunu kullanın."
                    )
                },
            )
        payload = body or {}
        raw_symbols = payload.get("symbols")
        if not raw_symbols and payload.get("symbol"):
            raw_symbols = [payload["symbol"]]
        if not raw_symbols:
            raw_symbols = symbol_list
        symbols_to_run = [normalize_symbol(item) for item in raw_symbols]
        date_text = normalize_date(payload.get("date"))
        template = str(payload.get("template") or "gunluk_bist")
        try:
            records = service.generate_many(symbols_to_run, day=date_text, template=template)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except Exception as error:  # panel modu (pandas yok) vb. çalışma ortamı hataları
            raise HTTPException(
                status_code=503,
                detail=(
                    "Üretim çalıştırılamadı: "
                    f"{error}. Panel kurulumunda üretim yapılamaz; tam kurulum "
                    "(bash scripts/termux_setup.sh) veya PC'de üretim yapılıp "
                    "storage/ai_briefings klasörünü kopyalayın "
                    "(docs/termux_kurulum.md)."
                ),
            ) from error
        return JSONResponse({"date": date_text, "template": template, "records": records})

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="financial-dashboard-ai",
        description="Günlük AI brifing paneli (uvicorn).",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bağlama adresi (varsayılan: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Bağlama portu (varsayılan: 8000)")
    parser.add_argument("--journal", default=None, help="Günlük kök dizini (varsayılan: storage/ai_briefings)")
    parser.add_argument(
        "--symbols",
        default="",
        help="Üretim için virgülle ayrılmış sembol listesi (varsayılan: BIST-50 çekirdeği)",
    )
    args = parser.parse_args(argv)

    import uvicorn

    provider = load_provider_from_env()
    service = None
    if provider is not None:
        service = BriefingService(provider, BriefingJournal(args.journal))
    symbols = [part.strip() for part in args.symbols.split(",") if part.strip()] or None
    app = create_app(journal=BriefingJournal(args.journal), service=service, symbols=symbols)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
