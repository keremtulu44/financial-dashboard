#!/data/data/com.termux/files/usr/bin/bash
# Financial Dashboard · AI Brifing — Termux kurulumu
#
# Kullanım:
#   bash scripts/termux_setup.sh          # tam kurulum (pipeline + üretim + panel)
#   bash scripts/termux_setup.sh panel    # yalnızca panel (pandas/pyarrow gerekmez)
#
# Tam kurulum pandas/pyarrow gibi kaynak paketleri derleyebilir (uzun sürebilir).
# Panel modu, üretim PC'de yapıldıktan sonra storage/ai_briefings klasörünün
# telefona kopyalanması senaryosu içindir.

set -euo pipefail

MODE="${1:-full}"
echo "== Financial Dashboard · AI Brifing — Termux kurulumu (mod: $MODE) =="

# 1) Temel paketler
pkg update -y
pkg install -y python git openssl

# 2) Depo ve sanal ortam
REPO_DIR="$HOME/financial-dashboard"
if [ ! -d "$REPO_DIR" ]; then
  echo "Depo bulunamadı: $REPO_DIR"
  echo "Önce klonlayın: git clone <DEPO-ADRESI> $REPO_DIR"
  exit 1
fi
cd "$REPO_DIR"

python -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip

# 3) Bağımlılıklar
if [ "$MODE" = "panel" ]; then
  echo "-- Panel modu: yalnızca hafif bağımlılıklar --"
  pip install --no-deps -e .
  pip install "fastapi>=0.115" "uvicorn>=0.30" "httpx>=0.27"
else
  echo "-- Tam mod: veri hattı + üretim + panel --"
  echo "   (pandas/pyarrow kaynaktan derlenebilir; telefon hızına göre 10-40 dk sürebilir)"
  pkg install -y clang cmake rust binutils pkg-config || true
  pip install "pandas>=2.2" || echo "!! pandas kurulamadı — üretim çalışamaz"
  pip install "pyarrow>=16" || echo "!! pyarrow kurulamadı — parquet cache okunamaz (üretim çalışamaz)"
  pip install "yfinance>=0.2.65,<1" || echo "!! yfinance kurulamadı — veri yenileme çalışamaz"
  pip install "fastapi>=0.115" "uvicorn>=0.30" "httpx>=0.27"
  pip install --no-deps -e .
fi

# 4) Kalıcı yerel yapılandırma (.env)
if [ ! -f .env ]; then
  cp .env.example .env
  echo ".env oluşturuldu → AI_BRIEFING_* değerlerini düzenleyin:"
  echo "  nano .env"
  echo "  (API anahtarını asla kimseyle paylaşmayın; .env commit edilmez)"
fi

# 5) Doğrulama
python - <<'PY'
import financial_dashboard.ai_briefing.server  # noqa: F401
from financial_dashboard.ai_briefing.prompt import available_templates
print("panel modülü OK; şablonlar:", ", ".join(available_templates()))
PY

cat <<'DONE'

Kurulum tamam. Komutlar:

  # Panel (Termux'ta arka planda):
  financial-dashboard-ai --host 0.0.0.0 --port 8000
  # → tarayıcıda: http://localhost:8000

  # Gün sonu üretimi (BIST kapanışı sonrası ~18:00):
  financial-dashboard-ai-generate --symbols THYAO,GARAN --template gunluk_bist

Notlar:
  - .env içinde AI_BRIEFING_BASE_URL / AI_BRIEFING_API_KEY / AI_BRIEFING_MODEL ayarlı olmalı.
  - Panel modunda üretim yapılamaz; üretim PC'de yapılıp storage/ai_briefings klasörü
    telefona kopyalanabilir (panel kayıtları okur).
  - Tam modda veri yenileme için: python -m pip install -e ".[live]" (tvDatafeed).
DONE
