# Veri Raporu — Gelen OHLCV Arşivi (2026-11-28)

> Kaynak: commit `a1a6d74` · `src/financial_dashboard/data/{backfill,macro,bot}/`
> Durum: **veri var, ancak körlemesine kullanılamaz — 2 gerçek bug var (§4)**

---

## 1. Ne geldi

| Dizin | Dosya | Boyut | İçerik |
|---|---|---|---|
| `backfill/` | 710 | 20 MB | 177 sembol × {1d, 1h, 2h, 4h} + manifest |
| `macro/` | 13 | 344 KB | XU100, XU30, XBANK, USDTRY, XAUUSD, BRENT, … |
| `bot/` | 28 | 1,9 MB | Formation-Bot JSON (360 bar, saatlik) |

Format: `bar_time,open,high,low,close,volume` (csv.gz). Kanonik kolonlara dönüşüm
gerekiyor: `bar_time → timestamp`, + `symbol`, `timeframe`, `is_closed`, `is_complete`,
`source`.

**Kaynak planı** (`kaynak_raporu.json`, doğrulanmış):
`1d` ve `1h` → Yahoo · `2h` ve `4h` → tvdatafeed, **native** (resample değil).

---

## 2. Bütünlük: temiz

| Kontrol | Sonuç |
|---|---|
| NaN OHLC | **0** |
| `low > high` | **0** |
| Tekrarlı timestamp | **0** |
| Sırasız dosya | **0/706** |
| Negatif hacim | **0** |
| Ayrıştırılamayan dosya | **0** |

İlk ölçümde "nonmono = -1412" gibi bir sayı çıkmıştı; sebep
`(~series).sum()` tuzağıydı (`~bool` → int). Doğru hesap: **0 sırasız dosya.**

---

## 3. Kapsam — asıl kısıt burada

| TF | Dosya | Bar (medyan) | Başlangıç | Bitiş |
|---|---|---|---|---|
| 1d | 177 | 503 | 2024-10-21 | 2026-11-19 |
| 4h | 176 | 1500 | 2024-11-01 | 2026-11-19 |
| 2h | 176 | 1500 | 2025-05-05 | 2026-11-19 |
| 1h | 177 | 3254 | 2025-06-11 | 2026-11-19 |

**Dört timeframe'in kesişimi: 2025-06-11 → 2026-11-19 = 1,44 yıl.**

Bu, hedef belgesindeki (`goal_personal_decision_system.md` §7) en iyi senaryodan
**daha iyi**: orada 100 sembol × 1 yıl varsayılmıştı, gerçekte 177 sembol × 1,44 yıl var.
Ama zamansal out-of-sample hâlâ zayıf (§6).

---

## 4. İki gerçek bug

### Bug A — `filter_bist_session` günlük barları **tamamen** siliyor

`bist_session.py:82`: `session.open_time <= bar_time < close_time` → `10:00 <= 00:00` = **False**.

Günlük barlar 00:00 damgalı. Sonuç: **503 günlük bar → 0 bar**, hata vermeden.

| TF | Ham | Filtre sonrası | Kayıp |
|---|---|---|---|
| 1h | 3253 | 2889 | %11 |
| 2h | 1500 | 1198 | %20 |
| 4h | 1500 | 997 | %34 |
| **1d** | **503** | **0** | **%100** |

Bu, boru hattına `filter_bist_session` eklenirse tüm günlük analizin sessizce
boşalacağı anlamına gelir. **Sessiz veri kaybı, en tehlikeli hata sınıfı.**

### Bug B — 1h/2h/4h barları seansa göre **kayık**

Barlar saat başı damgalı (`09:00`, `10:00`, …) ama seans 10:00'da açılıyor.

| TF | Gerçek bar sınırları | Seans | Bar/gün |
|---|---|---|---|
| 1h | 09:30–10:30, 10:30–11:30, … | 10:00–18:00 | **9** (beklenen 8) |
| 2h | 09:30–11:30, 11:30–13:30, 13:30–15:30, 15:30–17:30, **17:30–18:00** | 10:00–18:00 | **5** (beklenen 4) |
| 4h | 09:30–13:30, 13:30–17:30, **17:30–18:00** | 10:00–18:00 | **3** (beklenen 2) |

İki sonuç:
1. Seans filtresi 09:xx barını atar → her zaman **ilk bar** kaybolur.
2. Kalan barlar 30 dk kayık; 2h/4h son barı yalnız 30 dakikalık bir dilim.

**Seans dışı bar yok** — sorun kayma, kapsam değil. Bu iyi haber: veri kaybı yok,
yalnız hizalama yanlış.

### Bug A ile B'nin ortak kökü

`BistEquitySession` seans içi (intraday) barlar için yazılmış ve günlük barı
"seans içi" sayıyor; ayrıca damganın bar **başlangıcı** mı **bitişi** mi olduğunu
bilmiyor. İkisi de varsayım değil, ölçülmüş gerçek: 1d 00:00 damgalı, 1h 09:30
başlangıçlı.

---

## 5. Hacim: sorun sadece 1h, sebebi seans kayması

| TF | Sıfır hacim (>%10 dosya) | Açıklama |
|---|---|---|
| 1d | 1/177 (SASA) | Gerçek — SASA'da işlem yok |
| **1h** | **173/177** | 09:30 barı = açılış müzayedesi, hacim 0 |
| 2h | 0/176 | — |
| 4h | 0/176 | — |

AKBNK 1h detayı: sıfır hacim **345/364 kez tam olarak 09:xx** barında. Diğer tüm
saatlerde hacim var. Yani `volume_quality_length=50` kuralı, 1h verisinde **hiç
bitmez** — her durum kalite tabanının altında kalır.

**Seans filtresi bunu tamamen çözüyor:** 1h sıfır hacim oranı **%10,6 → %0,0**.

Yani 1h için doğru sıra: **önce hizala, sonra filtrele, sonra kalite ölç.**

---

## 6. Çapraz timeframe tutarlılığı

| Kontrol | Sonuç | Değerlendirme |
|---|---|---|
| 1h toplam hacim / 1d hacim | medyan **0,82** | 1h, 1d'nin %82'sini yakalıyor; 09:30 barı hariç → tutarlı |
| 4h vs 1h kapanış | eşleşme **0** | Saat kayması yüzünden hiçbir bar çakışmıyor |

İkincisi bağımsız bir doğrulama değil, kaymanın (Bug B) ikinci kanıtı.

---

## 7. Örneklem (düzeltilmiş)

Dört TF kesişimi 1,44 yıl ≈ günlük 360 bar, ısınma 60 bar → **~300 kullanılabilir**.
177 sembol ile:

| TF | Gözlem | Durum başına (12) | Bağımsız (h=10) |
|---|---|---|---|
| 1d | ~53.000 | ~4.400 | ~440 |
| 4h | ~176.000 | ~14.700 | ~1.470 |

`n ≥ 30` eşiği 100 katıyla geçiliyor. **Darboğaz hâlâ rejim çeşitliliği**, örnek sayısı
değil — 1,44 yıl iki rejim görebilir, üç göremez.

---

## 8. Yerleşim: taşınmalı

Veri `src/financial_dashboard/data/` altında, yani **Python paketinin içinde**. Sorunlar:

1. `pip install` ile birlikte kurulur (20 MB paket şişmesi);
2. `.gitignore`'daki `data/ohlcv/` istisnası **bu yolu kapsamıyor** — istisna sessizce
   işlevsiz;
3. Kod ile veri aynı ağaçta karışıyor.

**Öneri:** `data/ohlcv/` altında kanonik parquet'e dönüştürülür (bkz.
`scripts/verify_ohlcv.py`), kaynak csv.gz'ler `data/raw/` altında arşivlenir.
Dönüşüm tek yönlü ve doğrulanabilir olmalı.

---

## 9. Sıradaki adımlar (sıra bağlayıcı)

| # | İş | Neden önce |
|---|---|---|
| 1 | Bug A: günlük bar filtresi | Sessiz %100 kayıp |
| 2 | Bug B: seans/frame hizası | 1h kalitesi buna bağlı |
| 3 | csv.gz → kanonik parquet dönüşümü | Ölçümün girdisi |
| 4 | `verify_ohlcv.py` ile kapı | Bozuk veri commit'lenmesin |
| 5 | 177 sembolde gerçek ısınma + kapsam ölçümü | Örneklem hesabı doğrulansın |
| 6 | Karar katmanı (Aşama A) | Ancak 1–5 bitince |
