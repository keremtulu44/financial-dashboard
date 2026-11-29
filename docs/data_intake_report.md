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

## 4. Hizalama sorunu — KAPATILDI

### Ne ölçüldü

Barların zaman damgası seansla üç ayrı şekilde çelişiyordu:

| TF | Damgalar | Bar/gün | Sıfır hacim |
|---|---|---|---|
| 1h | 09:30, 10:30, …, 17:30 | 9 | **09:30 barında, dosyaların %98'inde** |
| 2h | **09:00**, 11:00, 13:00, 15:00, 17:00 | 5 | %0 |
| 4h | **09:00**, 13:00, 17:00 | 3 | %0 |
| 1d | 00:00 | 1 | 0 |

Dikkat: 1h ile 2h/4h **farklı ızgarada** (09:30 vs 09:00). Tek bir kural ikisine de
uymuyor.

### Hacim kanıtı hangi soruyu bitirdi

Zaman damgası tek başına ayırt etmiyor: 09:00 damgası "09:00–11:00 bitti" de olabilir,
"09:00–10:00 başladı" da. **Hacim ayırt ediyor:**

| TF | 09:xx barının hacmi | Sonraki bar | Yorum |
|---|---|---|---|
| 1h | **0** (THYAO) | 10,2M (günün en yükseği) | İşlem görmemiş → açılış müzayedesi |
| 2h | **13,5M** (günün en yükseği) | 6,3M | İşlem görmüş → seansa ait |

Yani:
- **1h**: 09:30 barı 09:30–10:30 aralığını kapsıyor, açılış öncesi müzayede kısmı
  işlem görmüyor → hacim 0. Bu bar **atılmalı**.
- **2h/4h**: 09:00 barı seansın **en değerli** barı → **korunmalı**.

### Kural (koda yazılan)

Barlar saat başına göre değil, **kanıta** göre elenir:

1. Açılış öncesi damgalı ve **hacmi sıfır** olan barlar müzayedekaldır → atılır.
   (Tüm karede hacim sıfırsa — endeksler — kanıt yoktur, **dokunulmaz**.)
2. Aksi hâlde, açılış öncesi bar **açılışa ulaşmıyorsa** atılır; ulaşıyorsa kalır.
   (30m @ 09:00 → 09:00–09:30, ulaşmaz → atılır. 1h @ 09:30 → 09:30–10:30, ulaşır → kalır.)
3. İkisi de tutmuyorsa **veri korunur**. Tahminle veri silmek, bu filtrenin
   üretebileceği en kötü sonuçtur.

### Sonuç

| Sembol | TF | Önce | Sonra | İlk bar | Sıfır hacim |
|---|---|---|---|---|---|
| THYAO | 1h | 3254 | **2890** | 10:30 | %11 → **%0** |
| THYAO | 2h | 1500 | **1500** | 09:00 | %0 → %0 |
| THYAO | 4h | 1500 | **1500** | 09:00 | %0 → %0 |
| THYAO | 1d | 503 | **503** | — | %0 → %0 |
| XU100 | 1h | 3254 | **3254** | 09:30 | %100 → %100 (kanıt yok, korunur) |

**2h/4h tek bir bar kaybetmedi.** 1h müzayedeyi kaybetti, hacim kalitesi düzeldi.
1d tam. Negatif doğrulama: kanıt kuralı kapatılınca 3 test düşüyor.

### Neden "bar/gün 8 olmalı" demedim

1h'de 8'e zorlamak 10:30 barını da silmek demek — günün en yüksek hacimli barı.
**Bar sınırı olgudur, seans matematiği beklentidir.** Olgu kazanır.

### Açık kalan (bilinçli)

- Bar damgası **bar başlangıcı** (1h ve 2h/4h için ölçümle doğrulandı). Kaynakta
  hiç var olmayan damga uydurulmadı.
- 2h/4h son barı (17:00) ile seans kapanışı (18:00) arasındaki 1 saat, 4h için
  kapsanmıyor; 2h'de 17:00–19:00 aralığı kapanışa taşıyor. Bu, sağlayıcının
  ızgarasından kaynaklanıyor ve **değiştirilmedi**.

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
