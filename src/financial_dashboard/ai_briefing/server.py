"""Brifing paneli: FastAPI/uvicorn ile sade, mobil uyumlu arayüz.

Termux dahil her ortamda:

    financial-dashboard-ai --host 0.0.0.0 --port 8000

Panel günlük kayıtları okur; üretim isteğe bağlıdır (Üret düğmesi / POST /api/generate).
Sözleşme: docs/ai_briefing_contract.md
"""

from __future__ import annotations

import argparse
from typing import Any

from financial_dashboard.ai_briefing.journal import BriefingJournal, normalize_date, normalize_symbol
from financial_dashboard.ai_briefing.provider import load_provider_from_env
from financial_dashboard.ai_briefing.service import DEFAULT_BIST50_SYMBOLS, BriefingService

HTML_PAGE = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Günlük AI Brifing</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; margin: 0; padding: 12px; max-width: 860px; margin-inline: auto; }
  h1 { font-size: 1.25rem; margin: 4px 0 12px; }
  .bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 12px; }
  button, select { font-size: 1rem; padding: 8px 12px; border-radius: 8px; border: 1px solid #8884; background: transparent; color: inherit; }
  button { cursor: pointer; }
  .card { border: 1px solid #8884; border-radius: 12px; padding: 12px; margin-bottom: 12px; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-weight: 600; font-size: .85rem; }
  .LONG { background: #1a7f37; color: #fff; }
  .SHORT { background: #b42318; color: #fff; }
  .NEUTRAL { background: #6b7280; color: #fff; }
  .status-OK { color: #1a7f37; } .status-FLAGGED { color: #b45309; }
  .status-INVALID_RESPONSE, .status-PROVIDER_ERROR, .status-WORKSPACE_ERROR { color: #b42318; }
  .flag { background: #b4530922; border-left: 4px solid #b45309; padding: 6px 8px; margin: 6px 0; border-radius: 6px; }
  .muted { color: #6b7280; font-size: .9rem; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 6px; }
  .kv { background: #8881; border-radius: 8px; padding: 6px 8px; }
  .kv b { display: block; font-size: .75rem; color: #6b7280; font-weight: 500; }
  details { margin-top: 8px; }
  summary { cursor: pointer; font-weight: 600; }
  .chip { display:inline-block; background:#8882; border-radius:6px; padding:1px 6px; margin:1px; font-size:.78rem; }
  ul { padding-left: 18px; margin: 6px 0; }
  .cmp { font-size: .88rem; margin-top: 6px; }
  .up { color:#1a7f37; } .down { color:#b42318; } .same { color:#6b7280; }
</style>
</head>
<body>
<h1>📊 Günlük AI Brifing</h1>
<div class="bar">
  <button id="prevDay">◀ Önceki</button>
  <select id="daySelect"></select>
  <button id="nextDay">Sonraki ▶</button>
  <button id="reloadBtn">Yenile</button>
  <button id="generateBtn">Üret</button>
</div>
<div id="generateStatus" class="muted"></div>
<div id="content" class="muted">Yükleniyor…</div>

<script>
const fmt = v => (v === null || v === undefined) ? "—" : v;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function fetchJSON(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) { throw new Error((await res.json().catch(()=>({detail:res.statusText}))).detail || res.statusText); }
  return res.json();
}

function renderPlan(plan) {
  if (!plan || (!plan.entry_zone && !plan.stop && !(plan.targets||[]).length)) return "";
  const ez = plan.entry_zone || {};
  const targets = (plan.targets||[]).map(t => `${fmt(t.price)} <span class="chip">${esc(t.basis_evidence||"")}</span>`).join(" · ");
  return `<div class="grid">
    <div class="kv"><b>Giriş bölgesi</b>${fmt(ez.low)} – ${fmt(ez.high)}</div>
    <div class="kv"><b>Stop</b>${fmt(plan.stop)}</div>
    <div class="kv"><b>Hedefler</b>${targets || "—"}</div>
  </div>
  ${plan.invalidation ? `<p class="muted">Geçersizlik: ${esc(plan.invalidation)}</p>` : ""}`;
}

function renderRecord(rec, prev) {
  const b = rec.briefing;
  const status = rec.status || "?";
  if (!b) {
    return `<div class="card"><b>${esc(rec.symbol)}</b>
      <span class="status-${esc(status)}"> ${esc(status)}</span>
      ${rec.error ? `<p class="muted">${esc(rec.error)}</p>` : ""}
      ${(rec.flags||[]).map(f => `<div class="flag">⚠ ${esc(f.code)}: ${esc(f.detail)}</div>`).join("")}
    </div>`;
  }
  const flags = (b.flags||[]).map(f => `<div class="flag">⚠ <b>${esc(f.code)}</b> — ${esc(f.detail)}${f.sentence ? `<br><span class="muted">"${esc(f.sentence)}"</span>` : ""}</div>`).join("");
  const risks = (b.key_risks||[]).map(r => `<li>${esc(r.text)} <span class="chip">${esc(r.evidence||"")}</span></li>`).join("");
  const gaps = (b.evidence_gaps||[]).map(g => `<li>${esc(g)}</li>`).join("");
  const cited = (b.cited_evidence_ids||[]).map(id => `<span class="chip">${esc(id)}</span>`).join("");
  let cmp = "";
  if (prev && prev.briefing) {
    const pd = prev.briefing.direction, cd = b.direction;
    const pc = prev.briefing.confidence, cc = b.confidence;
    const dirCls = pd === cd ? "same" : (cd === "LONG" ? "up" : cd === "SHORT" ? "down" : "same");
    const delta = (pc !== null && cc !== null) ? (cc - pc) : null;
    cmp = `<div class="cmp">Dünle fark: yön <span class="${dirCls}">${esc(pd)} → ${esc(cd)}</span>`
      + (delta !== null ? ` · güven ${fmt(pc)} → ${fmt(cc)} (${delta >= 0 ? "+" : ""}${Math.round(delta)})` : "") + `</div>`;
  } else {
    cmp = `<div class="cmp muted">Karşılaştırılacak önceki gün kaydı yok.</div>`;
  }
  return `<div class="card">
    <div>
      <b>${esc(rec.symbol)}</b>
      <span class="badge ${esc(b.direction)}">${esc(b.direction)}</span>
      <span class="muted">güven ${fmt(b.confidence)}</span>
      <span class="status-${esc(status)}">· ${esc(status)}</span>
    </div>
    ${cmp}
    <p>${esc(b.summary)}</p>
    ${b.confidence_note ? `<p class="muted">${esc(b.confidence_note)}</p>` : ""}
    ${renderPlan(b.trade_plan)}
    ${risks ? `<details><summary>Riskler (${(b.key_risks||[]).length})</summary><ul>${risks}</ul></details>` : ""}
    ${gaps ? `<details><summary>Kanıt boşlukları</summary><ul>${gaps}</ul></details>` : ""}
    ${flags ? `<details open><summary>⚠ Uyarılar (${(b.flags||[]).length})</summary>${flags}</details>` : ""}
    ${cited ? `<details><summary>Kanıtlar</summary><div>${cited}</div></details>` : ""}
  </div>`;
}

async function loadDays() {
  const days = await fetchJSON("/api/days");
  const select = document.getElementById("daySelect");
  select.innerHTML = days.map(d => `<option value="${d}">${d}</option>`).join("")
    || `<option value="">kayıt yok</option>`;
  if (days.length) await loadDay(days[0]);
  else document.getElementById("content").innerHTML = "Henüz brifing kaydı yok. Üret düğmesiyle başlayın.";
}

async function loadDay(day) {
  if (!day) return;
  document.getElementById("daySelect").value = day;
  const data = await fetchJSON(`/api/day/${day}`);
  const content = document.getElementById("content");
  if (!(data.records||[]).length) {
    content.innerHTML = `<div class="muted">${day} için kayıt yok.</div>`;
    return;
  }
  content.innerHTML = (data.records||[]).map(rec => renderRecord(rec, (data.comparisons||{})[rec.symbol])).join("");
}

document.getElementById("daySelect").addEventListener("change", e => loadDay(e.target.value));
document.getElementById("prevDay").addEventListener("click", async () => {
  const days = await fetchJSON("/api/days");
  const cur = document.getElementById("daySelect").value;
  const idx = days.indexOf(cur);
  if (idx >= 0 && idx + 1 < days.length) loadDay(days[idx + 1]);
});
document.getElementById("nextDay").addEventListener("click", async () => {
  const days = await fetchJSON("/api/days");
  const cur = document.getElementById("daySelect").value;
  const idx = days.indexOf(cur);
  if (idx > 0) loadDay(days[idx - 1]);
});
document.getElementById("reloadBtn").addEventListener("click", () => loadDay(document.getElementById("daySelect").value));
document.getElementById("generateBtn").addEventListener("click", async () => {
  const status = document.getElementById("generateStatus");
  status.textContent = "Üretiliyor…";
  try {
    const result = await fetchJSON("/api/generate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({}),
    });
    status.textContent = `${(result.records||[]).length} sembol işlendi.`;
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

    app = FastAPI(title="Günlük AI Brifing", version="1.0.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML_PAGE

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "journal_root": str(journal_obj.root),
            "generation_enabled": service is not None,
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
        }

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
        raw_symbols = payload.get("symbols") or symbol_list
        symbols_to_run = [normalize_symbol(item) for item in raw_symbols]
        date_text = normalize_date(payload.get("date"))
        records = service.generate_many(symbols_to_run, day=date_text)
        return JSONResponse({"date": date_text, "records": records})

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
