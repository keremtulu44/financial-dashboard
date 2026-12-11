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

============================================================
KURULUM TAMAM — SİSTEMATİK KULLANIM REHBERİ
============================================================

ADIM 1 · YAPILANDIRMA (bir kez)
  nano .env
  → AI_BRIEFING_BASE_URL, AI_BRIEFING_API_KEY, AI_BRIEFING_MODEL
  → değerleri <...> şeklinde bırakmayın; gerçek sunucu adresi ve anahtar gerekli.
  → İsterseniz taranacak sembolleri sabitleyin:  AI_BRIEFING_SYMBOLS=THYAO,GARAN,AKBNK,TUPRS

ADIM 2 · İLK DOĞRULAMA (bir kez)
  cd ~/financial-dashboard
  financial-dashboard-ai --host 0.0.0.0 --port 8000
  → telefondan tarayıcıda: http://localhost:8000  paneli görmelisiniz.

ADIM 3 · GÜNLÜK KULLANIM (her akşam, tek komut)
  cd ~/financial-dashboard
  bash scripts/gun_sonu.sh
  → veri tazelenir → semboller puanlanır → en anlamlı kurulumlara AI brifingi üretilir
    → panel otomatik başlar → tarayıcıda gezip bakarsınız.
  (Belirli gün: bash scripts/gun_sonu.sh 2026-12-10)

GÜNLÜK RUTİN (akşam ~18:00):
  1. termux-wake-lock                      # script kendisi de yapıyor (varsa)
  2. bash scripts/gun_sonu.sh
  3. tarayıcı: http://localhost:8000      # dün/bugün karşılaştırmalı görünüm
  4. bitince Ctrl+C                       # panel kapanır; kayıtlar kalıcıdır

ALTERNATİF — PANEL MODU (üretim PC'de):
  - Üretim PC'de: financial-dashboard-ai-scan ...
  - storage/ai_briefings klasörünü telefona kopyalayın (termux-setup-storage)
  - telefonda sadece: financial-dashboard-ai --host 0.0.0.0 --port 8000

Notlar:
  - Komutları daima ~/financial-dashboard içinden çalıştırın (kayıtlar buraya yazılır).
  - .env içindeki anahtarı asla kimseyle paylaşmayın; .env commit edilmez.
  - Ayrıntılı rehber + sorun giderme: docs/termux_kurulum.md
============================================================
DONE
