# Termux Kurulum ve Kullanım Rehberi (Android)

Bu rehber, AI brifing sistemini bir Android telefonda **kur → yapılandır → her akşam
tek komutla çalıştır** seviyesine getirir. Kurulumdan günlük kullanıma kadar her
adım burada yazılıdır; başka hiçbir şeye bakmanız gerekmez.

> Sistem felsefesi: BIST kapanışı (~18:00) sonrası tek komut çalışır; veri tazelenir,
> en anlamlı kurulumlar süzgeçten geçer, yalnızca onlara AI brifingi üretilir ve
> panelde dün/bugün karşılaştırmalı olarak gezip bakarsınız. Otomatik işlem yoktur;
> AI yalnızca görüş + plan taslağı üretir.

---

## 1. Ön hazırlık (bir kez)

1. Termux'u **F-Droid** sürümüyle kurun (Play Store sürümü güncel değildir):
   https://f-droid.org/packages/com.termux/
2. Depoyu telefona klonlayın:

```bash
pkg update -y && pkg install -y git
git clone https://github.com/keremtulu44/financial-dashboard ~/financial-dashboard
cd ~/financial-dashboard
```

## 2. Kurulum (bir kez, iki seçenek)

### Seçenek A — Tam kurulum (telefonda üretim + panel)

```bash
bash scripts/termux_setup.sh
```

Script şunları yapar: `python/git/openssl` kurar → `.venv` açar → pandas/pyarrow
(kaynaktan derlenebilir, 10-40 dk sürebilir) + yfinance + fastapi/uvicorn kurar →
paketin kendisini kurar (4 komut: `financial-dashboard-ai`, `-ai-generate`,
`-ai-scan`, `-ui`) → `.env` şablonunu yerleştirir → içe aktarmaları doğrular.

### Seçenek B — Panel modu (hafif; üretim PC'de yapılacaksa)

```bash
bash scripts/termux_setup.sh panel
```

pandas/pyarrow kurulmaz; yalnızca panel çalışır. Üretim PC'de yapılıp
`storage/ai_briefings` klasörü telefona kopyalanır (bkz. §6).

## 3. Yapılandırma (bir kez)

```bash
cd ~/financial-dashboard
nano .env
```

Doldurulacak alanlar (gerçek anahtarları asla belgeye/sohbete yazmayın):

| Değişken | Ne yazılır |
|---|---|
| `AI_BRIEFING_BASE_URL` | ApiWrapper sunucu adresiniz: `https://<SUNUCU>/v1` |
| `AI_BRIEFING_API_KEY` | ApiWrapper erişim anahtarınız (Groq/NVIDIA anahtarı **değil**) |
| `AI_BRIEFING_MODEL` | `deep` (gün sonu, önerilen) / `fast` / `fleet` / `code` |
| `AI_BRIEFING_SYMBOLS` | (opsiyonel) taranacak semboller: `THYAO,GARAN,AKBNK,TUPRS` |

`<...>` biçimindeki örnek değerleri değiştirmeden bırakırsanız sistem onları
"boş" sayar ve üretimi nazikçe reddeder.

## 4. İlk doğrulama (bir kez)

```bash
cd ~/financial-dashboard
source .venv/bin/activate
financial-dashboard-ai --host 0.0.0.0 --port 8000
```

Telefonun tarayıcısında `http://localhost:8000` adresi açılmalı: panel başlığı
**"Günlük AI Brifing"**, gün seçici ve (kayıtlar varsa) brifing kartları görünür.
Doğrulandıysa Ctrl+C ile kapatın.

## 5. Günlük kullanım — İSTEDİĞİNİZ ZAMAN BAŞLATIN

Her akşam BIST kapanışı sonrası (~18:00) **tek komut**:

```bash
cd ~/financial-dashboard
bash scripts/gun_sonu.sh
```

Bu komut sırayla şunları yapar:

1. **Veri tazeleme** — son mumları Yahoo + tvDatafeed'ten çeker (ağ yoksa not düşer,
   cache'ten devam eder).
2. **Tarama** — tüm sembolleri çalıştırır, her kuruluma 0-100 anlamlılık puanı verir.
3. **Süzgeç** — `MIN_SCORE` (varsayılan 45) üstündeki en anlamlı `TOP` (varsayılan 4)
   kurulum seçilir; kalanları elenir (gerekçesiyle raporlanır).
4. **AI brifingi** — yalnızca seçilenlere; her sayı kanıt kaydından kopyalanır,
   doğrulayıcıdan temiz geçmeyen "⚠ kaynaksız" damgalanır.
5. **Panel** — `http://localhost:8000` adresinde açılır; dün/bugün karşılaştırma,
   tarama hunisi, fiyat seviye haritası ve plan taslaklarıyla gezip bakarsınız.
   Durdurmak için Ctrl+C. Kayıtlar kalıcıdır (`storage/ai_briefings/`).

Varyantlar:

```bash
bash scripts/gun_sonu.sh 2026-12-10              # belirli gün
SYMBOLS=THYAO,GARAN bash scripts/gun_sonu.sh     # daraltılmış liste (hızlı)
TOP=6 MIN_SCORE=50 bash scripts/gun_sonu.sh      # sıkı süzgeç
REFRESH=0 bash scripts/gun_sonu.sh               # ağ yok; cache'ten çalış
PORT=8080 bash scripts/gun_sonu.sh               # farklı port
```

Notlar:

- Komutları **daima `~/financial-dashboard` içinden** çalıştırın; kayıtlar ve
  cache oraya yazılır.
- Script, Termux'ta varsa `termux-wake-lock` ile Android'in işlemi askıya
  almasını önler.
- Paneli ayrı başlatmak isterseniz: `financial-dashboard-ai --host 0.0.0.0 --port 8000`

## 6. İleri senaryolar

### Üretim PC'de, panel telefonda (panel modu)

```bash
# PC'de (bu depoda):
financial-dashboard-ai-scan --refresh --top 4 --min-score 45
# storage/ai_briefings klasörünü telefona kopyalayın:
#   telefonda: termux-setup-storage   (izin ver)
#   sonra klasörü ~/financial-dashboard/storage/ai_briefings altına alın
# telefonda:
financial-dashboard-ai --host 0.0.0.0 --port 8000
```

### Tek sembol / elle üretim (panel "Üret" düğmesi veya CLI)

```bash
financial-dashboard-ai-generate --symbols THYAO --template gunluk_bist
financial-dashboard-ai-generate --symbols THYAO --template risk_kontrolu
financial-dashboard-ai-generate --symbols THYAO --template hafta_sonu
```

Paneldeki **Üret** düğmesi o günün tüm yapılandırılmış sembollerini yeniden
ürütür; tek sembol için panel API'si:
`POST /api/generate {"symbol": "THYAO", "template": "gunluk_bist"}`

### tvDatafeed (borsa verisi kaynağı) — tam modda

```bash
pip install -e ".[live]"
```

## 7. Sorun giderme

| Belirti | Çözüm |
|---|---|
| `Kurulum bulunamadı` | `cd ~/financial-dashboard` içinde değilsiniz; ya da `bash scripts/termux_setup.sh` |
| `Üretim servisi yapılandırılmamış / 503` | `.env` eksik veya `<...>` örnek değerleri duruyor (§3) |
| `WORKSPACE_ERROR ... pandas` | Panel modunda üretim yapıyorsunuz; tam kurulum yapın (§2A) ya da §6'daki kopyalama yolunu kullanın |
| pandas/pyarrow derlemesi takıldı | `pkg install -y clang cmake rust binutils pkg-config` sonrası `pip install pandas pyarrow` tekrar deneyin |
| `ProviderError ... 401/404` | `AI_BRIEFING_BASE_URL` ve `AI_BRIEFING_API_KEY` ApiWrapper'a ait olmalı; model adı (`AI_BRIEFING_MODEL`) sunucuda tanımlı mı? |
| Panel açılmıyor | Portu kontrol edin (`PORT=8080`); `http://localhost:PORT` deneyin |
| Tarama uzun sürüyor | `SYMBOLS` ile listeyi daraltın; ya da `REFRESH=0` |
| Güncelleme | `cd ~/financial-dashboard && git pull && pip install --no-deps -e .` |

## 8. Güvenlik kuralları (değişmez)

- Gerçek API anahtarları **yalnızca `.env`** içindedir; commit edilmez, paylaşılmaz.
- AI ürettiği her sayı için kanıt göstermek zorundadır; doğrulanamayan iddia
  **düşürülmez**, "⚠ kaynaksız" damgasıyla görünür.
- Sistem **işlem emri üretmez**; plan taslakları görüş amaçlıdır.
