#!/usr/bin/env bash
# Financial Dashboard · Gün Sonu Rutini — TEK KOMUT
#
# BIST kapanışı sonrası (~18:00) çalıştırın:
#
#   bash scripts/gun_sonu.sh                # bugün: veri tazele → tara → AI brifing → panel
#   bash scripts/gun_sonu.sh 2026-12-10     # belirli bir gün için
#
# İnce ayar (ortam değişkenleri):
#   SYMBOLS=THYAO,GARAN,AKBNK,TUPRS   # taranacak semboller (varsayılan: AI_BRIEFING_SYMBOLS veya BIST-50)
#   TOP=4                             # AI'ya gidecek anlamlı kurulum sayısı (varsayılan 4; kota için)
#   MIN_SCORE=45                      # anlamlılık eşiği 0-100
#   PORT=8000                         # panel portu
#   REFRESH=0                         # veri tazelemeyi kapat (yalnızca cache'ten çalış)
#
# Akış: (1) mumları tazele → (2) tüm sembolleri çalıştır ve puanla →
#       (3) yalnızca en anlamlı TOP kuruluma AI brifingi üret → (4) paneli aç.

set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .venv/bin/activate ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

if ! command -v financial-dashboard-ai-scan >/dev/null 2>&1; then
  echo "Kurulum bulunamadı. Önce: bash scripts/termux_setup.sh"
  exit 1
fi

DAY="${1:-$(date +%F)}"
TOP="${TOP:-4}"
MIN_SCORE="${MIN_SCORE:-45}"
PORT="${PORT:-8000}"
REFRESH="${REFRESH:-1}"

ARGS=(--date "$DAY" --top "$TOP" --min-score "$MIN_SCORE")
if [ "$REFRESH" = "1" ]; then
  ARGS+=(--refresh)
fi
if [ -n "${SYMBOLS:-}" ]; then
  ARGS+=(--symbols "$SYMBOLS")
fi

# Termux'ta Android'in süreci askıya almasını önle (varsa).
if command -v termux-wake-lock >/dev/null 2>&1; then
  termux-wake-lock || true
  trap 'termux-wake-unlock >/dev/null 2>&1 || true' EXIT
fi

echo "== Gün sonu rutini: $DAY (top=$TOP, min_score=$MIN_SCORE, refresh=$REFRESH) =="
financial-dashboard-ai-scan "${ARGS[@]}"

echo
echo "Panel başlatılıyor → tarayıcıda açın: http://localhost:${PORT}"
echo "(Başka cihazdan: http://<telefonun-ip-adresi>:${PORT}  — durdurmak için Ctrl+C)"
exec financial-dashboard-ai --host 0.0.0.0 --port "$PORT"
