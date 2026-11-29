# Sistem Envanteri — Ne Kurulu, Nasıl Çalışıyor

> Tarih: 2026-11-28 · Commit: `15cd507` · Ölçümle çıkarıldı, tahminle değil

Bu belge mevcut sistemin **tam fotoğrafı**: domainler, katmanlar, veri akışı, ne
çalışıyor / ne çalışmıyor. Felsefe tartışması §9'da ayrı duruyor.

---

## 1. Büyüklük

| Ölçü | Değer |
|---|---|
| Kaynak satır (src) | **32.906** |
| Dosya | 120 |
| Test dosyası | 102 (54'ü domain testi) |
| Doküman | 20 sözleşme/belge |
| Veri | 177 sembol × 4 TF, 1.188.382 bar, 1,44 yıl |
| Git commit (bu dal) | 20 |

---

## 2. Domain tablosu (satır ağırlığına göre)

| # | Domain | Dosya | Satır | % | Ne yapıyor |
|---|---|---|---|---|---|
| 1 | **Sıkışma / formasyon** | 7 | 3.688 | 11,2 | Bayrak, flama, üçgen, kutup tespiti; kırılım gücü, yaşam döngüsü, geometri |
| 2 | **Hacim** | 6 | 3.522 | 10,7 | OBV/CMF/CCI, hacim katılımı, emilim, MTF baskı, alt-TF akışı |
| 3 | **Piyasa yapısı** | 9 | 2.689 | 8,2 | Swing, BOS/CHoCH, onay matüritesi, kırılım geçerliliği |
| 4 | **Ham göstergeler / karar** | 6 | 2.678 | 8,1 | RSI/MACD/ATR/EMA, aile kanıtları, **12 durumlu karar** |
| 5 | **Stabil trend** | 8 | 2.576 | 7,8 | Haftalık→günlük trend, destek yaşam döngüsü, ilerleme |
| 6 | **MTF / üç domain** | 10 | 2.396 | 7,3 | Timeframe rolleri, baskı değişimi, toparlanma durumu |
| 7 | **Destek/direnç + konum** | 4 | 2.151 | 6,5 | Pivot, bölge, konum anlamı, nedensel eşleştirme |
| 8 | **Volatilite** | 6 | 2.118 | 6,4 | ATR bantları, Fibonacci, erken yön geçişi |
| 9 | **Arayüz** | 11 | 1.930 | 5,9 | 21 sekme, view-model'ler |
| 10 | **Veri katmanı** | 14 | 1.581 | 4,8 | Parquet store, seans, şema, sağlayıcılar |
| 11 | **FVG / engulfing** | 4 | 1.444 | 4,4 | Boşluk ve yutma formasyonları, yaşam döngüsü |
| 12 | **Hedefleme** | 7 | 1.395 | 4,2 | Kanıt kümeleme, varış, anlamsal hedef |
| 13 | **Likidite** | 3 | 509 | 1,5 | Likidite havuzları, süpürme |
| 14 | **Order block** | 2 | 368 | 1,1 | OB tespiti |
| 15 | Diğer | 23 | 3.861 | 11,7 | Orkestrasyon, replay runner'ları, yardımcılar |

**Dikkat:** en büyük 4 domain (sıkışma + hacim + yapı + ham) toplamın **%38'i**.

---

## 3. Katmanlar — kim kimi çağırıyor

```
┌──────────────────────────────────────────────────────────┐
│  ARAYÜZ (ui/)          21 sekme, 5 grup                  │
│    app.py · view_model_* · runtime.py                    │
└───────────────────────┬──────────────────────────────────┘
                        │  replay_cached_workspace()
┌───────────────────────▼──────────────────────────────────┐
│  ORKESTRASYON          market_workspace.py               │
│    11 domain'i sırayla çalıştırır, READY/ERROR döner     │
└───────────────────────┬──────────────────────────────────┘
                        │  10 replay runner
┌───────────────────────▼──────────────────────────────────┐
│  REPLAY RUNNER'LAR     *_replay.py (10 dosya)            │
│    her domain için ayrı, tek geçiş                       │
└───────────────────────┬──────────────────────────────────┘
                        │
┌───────────────────────▼──────────────────────────────────┐
│  MOTORLAR (engines/)   15 replay() · 13 snapshot-only    │
│    saf fonksiyon, saat yok, RNG yok                      │
└───────────────────────┬──────────────────────────────────┘
                        │
┌───────────────────────▼──────────────────────────────────┐
│  VERİ (data/)          ParquetOHLCVStore (tek yazma)     │
│    data/ohlcv/ 709 dosya · data/raw/ 752 dosya           │
└──────────────────────────────────────────────────────────┘
```

**Tek yönlü bağımlılık:** motorlar `data`'yı bilir, `data` motorları bilmez.
Orkestrasyon motorları bilir, motorlar orkestrasyonu bilmez.

---

## 4. Orkestrasyon: 11 domain, 5 timeframe

`MarketAnalysisWorkspace` şu alanları döndürür:

| Alan | Domain |
|---|---|
| `observer` | Üç domain gözlemcisi (MTF baskı, toparlanma) |
| `ham` | Ham göstergeler + **karar durumu** |
| `volume` | Hacim katılımı |
| `stabil_support` | Stabil trend + destek yaşam döngüsü |
| `volatility` | Volatilite bantları + fib |
| `liquidity` | Likidite havuzları |
| `order_block` | Order block |
| `fvg_engulfing` | FVG + yutma |
| `targeting` | Hedef kümeleme |
| `semantic_targeting` | Anlamsal hedef |

Timeframe'ler: **`1d, 4h, 2h, 1h, 30m`** — sıra "anlamlılık sırası" olarak
belgelenmiş ve **oy ağırlığı değil** (yorumda açıkça yazılı).

Her domain `WorkspaceDomainResult` döner: `READY` veya `ERROR` + hata tipi.
Yani **bir domain çökerse diğerleri çalışmaya devam eder** — iyi tasarım.

---

## 5. Karar katmanı (bugünkü)

`raw_indicator_dashboard_decision.py` — 499 satır.

**16 durum tanımlı:**

| Değer | Durum | Yön |
|---|---|---|
| 9 | `SYNTHETIC_BLOCK` | — |
| 0 | `DATA_WAIT` | — |
| 7 | `CONFLICT` | — |
| 1 / -1 | `STRONG_UP` / `_DOWN` | ± |
| 2 / -2 | `HEALTHY_UP` / `_DOWN` | ± |
| 3 / -3 | `DEVELOPING_UP` / `_DOWN` | ± |
| 4 / -4 | `REACTION_UP` / `_DOWN` | ± |
| 5 / -5 | `WEAKENING_UP` / `_DOWN` | ± |
| 8 / -8 | `PRESSURE_UP` / `_DOWN` | ± |
| 6 | `NEUTRAL` | — |

**12 erişilebilir** (2401 kombinasyonluk grid'de), `WEAKENING_UP/DOWN` pratikte
üretilmiyor.

**Karar tablosu:** 13 satır × 6 sütun (`STATE_RULES`), sıra yük taşıyor.
Eşikler: `STRONG_QUALITY_FLOOR=75`, `HEALTHY_QUALITY_FLOOR=60`,
`MIN_VALID_EVIDENCE=6`, `MIN_VALID_FAMILIES=3`.

**Ölçülen dağılım (7⁴ grid):**

| Durum | Sayı | % |
|---|---|---|
| CONFLICT | 888 | 37,0 |
| NEUTRAL | 481 | 20,0 |
| DEVELOPING ↑/↓ | 175 / 175 | 14,6 |
| PRESSURE ↑/↓ | 167 / 167 | 13,9 |
| HEALTHY ↑/↓ | 85 / 85 | 7,1 |
| STRONG ↑/↓ | 51 / 51 | 4,2 |
| REACTION ↑/↓ | 38 / 38 | 3,2 |

**→ Grid'in %57'sinde sistem yön söylemiyor.**

---

## 6. Veri katmanı

| Bileşen | Görev |
|---|---|
| `schema.py` | 11 kanonik kolon, doğrulama |
| `parquet_store.py` | **Tek yazma noktası**: `merge_and_save` |
| `bist_session.py` | Seans 10:00–18:00, açılış öncesi müzayede eleme |
| `resampler.py` | 5m/15m → 1h/2h/4h/1d (seans sınırını aşmadan) |
| `tvdatafeed_provider.py` | TV çekimi (195 satır, testli) |
| `yahoo_finance_provider.py` | Yahoo çekimi |
| `pipeline.py` | çek → doğrula → filtrele → sakla |

**Ölçülen gerçekler:**
- 177 sembol × {1d, 1h, 2h, 4h}, dört TF kesişimi **1,44 yıl**
- Bütünlük: NaN 0, `low>high` 0, sırasız 0, tekrarlı 0
- `2h`/`4h` **native** (tvdatafeed), resample değil
- 1h 09:30 barı = açılış müzayedesi, hacim 0 → filtre atıyor (11%→0%)

---

## 7. Arayüz: 21 sekme, 5 grup

| Grup | Sekmeler |
|---|---|
| Ana | Genel görünüm · Grafik · Market Structure · Zones & location · Ham evidence · Volume Participation · Targeting · Diagnostics |
| Confluence | Confluence · Opposing conflicts · Causal outcomes · Event-zone links |
| Ham detay | Latest indicator detail · Confirmed history |
| Yapı | Structure links & risks · Shock / fake / reclaim · Structure progression · Confirmed history · Diagnostics & dedup |
| Hedef | Target clusters · Causal evidence |

**Ölçülen:** operatörün okuması gereken yüzey **21 sekme**, ve sistem %57'sinde
yön söylemiyor.

**İsim tuzağı:** "Causal outcomes" piyasa sonucu değil — `LINKED` /
`COMPUTED_NO_CAUSAL_ZONE_MATCH` ile *hesaplamanın nedensel yapıldığını* kanıtlar.

---

## 8. Ne çalışıyor / ne çalışmıyor

### Çalışıyor

| Alan | Kanıt |
|---|---|
| Domain motorları | 15'inde `replay()`, tek geçiş |
| Determinizm | Aynı cache → aynı digest; 4 `PYTHONHASHSEED` → tek SHA-256 |
| Nedensel zaman | `origin_time` / `confirmed_at` / `available_at` ayrımı |
| Replay | 24 `replay()` tanımı, `as_of` kesitleri |
| Veri bütünlüğü | 1.188.382 bar, 0 bozuk |
| Hata izolasyonu | Domain `ERROR` döner, diğerleri devam eder |
| Testler | 738 geçiyor |

### Çalışmıyor / eksik

| Eksik | Ölçüm |
|---|---|
| **İleri bakış** | `shift(-1)` / `forward_return` / `MFE` / `MAE` → **0 eşleşme** |
| **Kendini ölçme** | `backtest` / `expectancy` / `hit_rate` / `calibration` → **0 gerçek eşleşme** |
| **Karar → aksiyon** | 12 durum üretiliyor, hiçbir seviye/aksiyon bağlı değil |
| **Geçersizlik seviyesi** | Yalnız FVG/stabil motorlarında iç kullanım |
| **Karar hızı** | `HamDashboardDecisionEngine.replay` **O(n²)**: 400 bar 53 s → arşiv 44+ saat |

---

## 9. Felsefe — karar bekleyen sorular

Bunlar bu belgede **cevaplanmadı**; senin kararını bekliyor.

### 9.1 Sistem ne? (kâhin / ayna / fren / öğretmen)

Dört aday:
- **Kâhin** — ne yapacağımı söyler
- **Ayna** — durumu gösterir, karar benim (bugünkü doktrin)
- **Fren** — kötü kararı engeller
- **Öğretmen** — geçmişten öğretir, ben gelişirim

### 9.2 %57 "karar yok" — özellik mi, hata mı?

CONFLICT (%37) + NEUTRAL (%20). Üç okuma mümkün:
- **Özellik** — bilmediğinde susmak koruma
- **Hata** — fazla muhafazakâr, eşikler gevşetilmeli
- **Doğru ama açıklanmıyor** — "CONFLICT" demek yerine *hangi iki kanıt çatışıyor*
  gösterilmeli

**Not:** bu sayı 2401 kombinasyonluk **sentetik grid**'den geldi. Gerçek piyasada
oran farklı olabilir — gerçek veride ölçülmeden yorum yapılmamalı.

### 9.3 21 sekme — arayüz ne olmalı?

Aday: tek ekran · iki katman (karar + kanıt) · öneme göre sırala · dokunma.
Not: arayüz şu an **öncelik değil**, ama 21 sekme ölçülen bir gerçek.

### 9.4 Sistem yanıldığında ne olmalı?

Aday: kural değişsin (sistem öğrensin) · ben değişeyim (sistem sabit) ·
ikisi de ama kanıt eşiğiyle (out-of-sample'da 2 kez) · ölçülemiyorsa dokunma.

### 9.5 ASLA bozulmaması gereken tek şey

Aday: **nedensellik** (geleceği görmemek) · **kanıtlanabilirlik** ·
**sadelik** · **dürüstlük** (bilmiyorum diyebilmek).

---

## 10. Özet

> Sistem **32.906 satır** ile piyasanın durumunu **11 domainde** tanımlıyor, bunu
> **12 duruma** indiriyor, ama **hiçbir zaman kendini ölçmüyor**. Karar üretiyor,
> sonucunu öğrenmiyor. Ve karar motoru **O(n²)** olduğu için geçmişte ölçmek
> bugün 44 saat sürer.

Güçlü olduğu yer: **tanımlama** (nedensel, determinist, test edilmiş).
Zayıf olduğu yer: **doğrulama** (sıfır) ve **karar bağlantısı** (durum var, aksiyon yok).
