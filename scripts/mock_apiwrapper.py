"""OpenAI-uyumlu SAHTE ApiWrapper sunucusu — çevrimdışı uçtan uca deneme için.

Gerçek ApiWrapper'ın şemasını birebir konuşur (`/v1/models`, `/v1/chat/completions`,
`stream: false`, Bearer auth). Model yanıtı, isteğin kanıt paketindeki "alan=değer"
çiftlerini okuyarak üretilir: böylece sayısal iddialar kanıt kaydıyla eşleşir ve
brifing doğrulayıcıdan temiz geçer.

GERÇEK MODEL DEĞİLDİR; yalnızca sürecin (HTTP → yanıt → doğrulama → kayıt → panel)
uçtan uca çalıştığını görmek içindir. ApiWrapper anahtarınızı .env'ye yazdığınızda
aynı komutlar gerçek sunucuya gider.

Kullanım:

    python scripts/mock_apiwrapper.py --port 9010
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["fleet", "fast", "deep", "code", "vision", "web", "max", "auto", "default"]

_ID_RE = re.compile(r'"id":\s*"([^"]+)"')


def _chunks(content: str) -> list[tuple[str, str]]:
    """Prompt metnini (id, chunk) parçalarına böler."""

    matches = list(_ID_RE.finditer(content))
    chunks: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        chunks.append((match.group(1), content[start:end]))
    return chunks


def _value(chunk: str, key: str) -> float | None:
    match = re.search(rf"{key}=([\d.]+)", chunk)
    return float(match.group(1)) if match else None


def _fmt(value: float) -> str:
    return format(value, ".6g")


def build_briefing(content: str) -> dict:
    symbol_match = re.search(r"SYMBOL:\s*([A-Za-z0-9_.\-]+)", content)
    symbol = symbol_match.group(1) if symbol_match else "SEMBOL"

    an_fiyat = _value(content, "an_fiyat")
    referans_atr = _value(content, "referans_atr")
    struct_id = struct_kirilan = None
    sup_id = sup_seviye = sup_taban = None
    zone_id = zone_alt = None
    liq_targets: list[tuple[str, float]] = []
    pressure_id = "PRESSURE" if '"PRESSURE"' in content else None
    for chunk_id, chunk in _chunks(content):
        if chunk_id.startswith("STRUCT/evt/") and struct_id is None:
            kirilan = _value(chunk, "kirilan_seviye")
            if kirilan is not None:
                struct_id, struct_kirilan = chunk_id, kirilan
        elif chunk_id.startswith("SUP/") and sup_id is None:
            seviye, taban = _value(chunk, "seviye"), _value(chunk, "taban")
            if seviye is not None or taban is not None:
                sup_id, sup_seviye, sup_taban = chunk_id, seviye, taban
        elif chunk_id.startswith("LOC/zone/") and zone_id is None and "ust=" in chunk:
            ust = _value(chunk, "ust")
            if ust is not None:
                zone_id, zone_alt = chunk_id, _value(chunk, "alt")
        elif chunk_id.startswith("LIQ/"):
            capa = _value(chunk, "capa")
            if capa is not None:
                liq_targets.append((chunk_id, capa))
    if an_fiyat is not None:
        # Fiyata en yakın iki hedefi seç (yön farkı cümlede belirtilir).
        liq_targets.sort(key=lambda item: abs(item[1] - an_fiyat))
    else:
        liq_targets.sort(key=lambda item: item[1])

    bullish = "state=BULLISH_PRESSURE" in content
    bearish = "state=BEARISH_PRESSURE" in content
    direction = "LONG" if bullish and not bearish else "SHORT" if bearish and not bullish else "NEUTRAL"
    digest = hashlib.sha256(symbol.encode("utf-8")).hexdigest()
    confidence = 58 + int(digest[:2], 16) % 18  # 58-75 arası, sembole göre sabit

    cited: list[str] = []
    sentences: list[str] = []

    def say(text: str, *ids: str | None) -> None:
        sentences.append(text)
        for evidence_id in ids:
            if evidence_id and evidence_id not in cited:
                cited.append(evidence_id)

    if an_fiyat is not None:
        say(f"{symbol} gün sonunda {_fmt(an_fiyat)} seviyesinde kapandı [K:TGT/price].", "TGT/price")
    if struct_id and struct_kirilan is not None:
        say(
            f"Son yapı olayı {_fmt(struct_kirilan)} seviyesinin kırılımıyla doğrulandı [K:{struct_id}].",
            struct_id,
        )
    if sup_id and sup_seviye is not None:
        say(
            f"Destek {_fmt(sup_seviye)} seviyesinde korunuyor [K:{sup_id}].",
            sup_id,
        )
    if liq_targets:
        target_id, target_price = liq_targets[0]
        yon = "yukarıda" if an_fiyat is not None and target_price >= an_fiyat else "aşağıda"
        say(
            f"{yon.capitalize()} {_fmt(target_price)} yakın hedef bölgesi öne çıkıyor [K:{target_id}].",
            target_id,
        )
    if pressure_id:
        say(
            f"Baskı {direction.lower()} yönünde değerlendiriliyor [K:{pressure_id}].",
            pressure_id,
        )
    summary = " ".join(sentences) + " Bu kayıt simülasyon amaçlı üretilmiştir."

    entry_low = struct_kirilan if struct_kirilan is not None else (zone_alt or sup_seviye)
    entry_high = an_fiyat
    stop = sup_taban if sup_taban is not None else sup_seviye
    targets = [
        {"price": price, "basis_evidence": f"[K:{target_id}]"}
        for target_id, price in liq_targets[:2]
    ]
    trade_plan = {
        "note": "Bu bir görüş taslağıdır; gerçek işlem emri değildir [K:TGT/price].",
        "entry_zone": {"low": entry_low, "high": entry_high},
        "stop": stop,
        "targets": targets,
        "invalidation": (
            f"{_fmt(stop)} altı kapanış planı geçersiz kılar [K:{sup_id}]."
            if stop is not None and sup_id
            else "Yapı tersine dönerse plan geçersizdir."
        ),
    }
    key_risks = []
    if liq_targets:
        target_id, target_price = liq_targets[0]
        yon = "yukarıda" if an_fiyat is not None and target_price >= an_fiyat else "aşağıda"
        key_risks.append(
            {
                "text": f"{_fmt(target_price)} bölgesinde ({yon}) likidite yoğunlaşması [K:{target_id}].",
                "evidence": f"[K:{target_id}]",
            }
        )

    return {
        "summary": summary,
        "direction": direction,
        "confidence": confidence,
        "confidence_note": (
            "Kanıt yoğunluğu orta seviyede; yapı ve baskı aynı yönde. "
            "Hacim doğrulaması sınırlı."
        ),
        "trade_plan": trade_plan,
        "key_risks": key_risks,
        "evidence_gaps": ["30m hacim verisi eksik"],
        "cited_evidence_ids": cited,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "MockApiWrapper/1.0"

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send(200, {"object": "list", "data": [{"id": name, "object": "model"} for name in MODELS]})
        else:
            self._send(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self._send(404, {"error": {"message": "not found"}})
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send(400, {"error": {"message": "geçersiz JSON"}})
            return
        messages = body.get("messages") or []
        user_content = " ".join(str(m.get("content", "")) for m in messages if m.get("role") != "system")
        briefing = build_briefing(user_content)
        content = json.dumps(briefing, ensure_ascii=False)
        self._send(
            200,
            {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "created": 0,
                "model": body.get("model", "fleet"),
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 5200, "completion_tokens": 780, "total_tokens": 5980},
            },
        )

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[mock-apiwrapper] {fmt % args}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sahte OpenAI-uyumlu ApiWrapper sunucusu.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9010)
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[mock-apiwrapper] http://{args.host}:{args.port}/v1 dinleniyor")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
