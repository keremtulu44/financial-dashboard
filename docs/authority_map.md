# Otorite Grafiği (Aşama 1)

> Tarih: 2026-11-28 · Yöntem: AST taraması + elle doğrulama + davranış testleri
> Kapsam: `src/financial_dashboard/**`
>
> Bu belge "hangi olgu, hangi modüle ait" sorusunu **ölçümle** cevaplar.
> Yorum değil, kanıt içerir: her satır bir AST taramasına veya tekrarlanabilir
> bir davranış testine dayanır.

---

## 1. Yöntem

1. Tüm `src` içindeki fonksiyon tanımları isim + gövde özetiyle çıkarıldı.
2. Aynı isimle birden fazla tanım → gövde normalize edilip hash'lendi.
   - **Aynı hash** = gerçek kopya (birleştirilebilir).
   - **Farklı hash** = ayrışmış tanım (birleştirmek davranışı bozabilir).
3. Ayrışanların **gerçekten farklı semantik mi**, yoksa **kazara sapma mı** olduğu
   elle okundu.
4. "Aynı matematik, farklı yazım" şüphesi olanlar **bit düzeyinde karşılaştırıldı**
   (aynı veri, aynı pencere; NaN deseni + `max |fark|`).
5. Her düzeltme için **negatif doğrulama** yapıldı: düzeltme geri alındığında
   yeni testin düştüğü gösterildi.

---

## 2. Bulgu: gerçek kopyalar (birleştirildi)

| Olgu | Kopya sayısı | Durum |
|---|---|---|
| `cache_fingerprint` | 2 (`data.analysis_inputs`, `ui.runtime`) | **Birleştirildi.** UI artık ince adaptör; tanım tek yerde. |
| `_normalize_bar` | 3 (`order_block`, `volatility_bands_fib`, `volatility_direction_transition`) | **Birleştirildi.** `engines.base.normalize_bar` tek sahip. |

`cache_fingerprint` yalnız kopya değil, **hatalıydı**: `(boyut, mtime)` çifti
içerik değişimini kaçırıyordu. Boyu koruyup zaman damgasını geri yükleyen bir
yeniden yazma, parmak izini birebir aynı bırakıyordu → "fail-closed" garantisi
kağıt üzerinde kalıyordu.

Artık: `(timeframe, size, mtime_ns, blake2b-128)`. Maliyet: 11,5 MiB / 27 ms.

---

## 3. Bulgu: yakın ama **bilinçli** farklı tanımlar (birleştirilmedi)

Bunlar kopya değil, **farklı olgular**. Birleştirmek sessiz davranış değişikliği olurdu.

### 3.1 Pivot tepe/dip

| Modül | Kural | Neden farklı |
|---|---|---|
| `market_structure` | `value == max(window)` | Yapısal pivot: eşitlik kabul |
| `liquidity_engine` | `value == max(window) and count == 1` | Likidite havuzu **tekil** ekstrem ister; eşit iki tepe likidite değildir |
| `pattern_compression_engine` | `value == max(window)` | Yapı ile aynı semantik, farklı pencere profili |

**Karar:** aynı bırakıldı. Gerekçe yorumda değil kodda: `count == 1` koşulu
likiditenin tanımıdır.

### 3.2 ATR tabanı (`min_tick` çarpanı)

| Modül | Taban | Not |
|---|---|---|
| `market_structure` | `min_tick` | Yapısal ölçek |
| `pattern_compression*` | `min_tick * 10` | Sıkışma geometrisi daha kaba ölçek ister |

**Karar:** aynı bırakıldı; ortak bir sabite çekmek test edilmiş davranışı bozar.

### 3.3 Sma / ema / true range — **ölçüldü, birleştirilmedi**

Ayrışmanın gerçek olup olmadığı **bit düzeyinde** ölçüldü (aynı veri, 500 bar):

| Çift | Sonuç | Karar |
|---|---|---|
| `_sma` #1 (numpy/NaN) ↔ #2 (list/None) | NaN deseni birebir aynı, **max fark 2.8e-14** | Uyumlu. Float birikim sırası farkı; birleştirmek **davranış değiştirir**. |
| `_sma` #3 (volume_participation) | **Skaler** döndürüyor (son pencere), seri değil | Farklı olgu: anlık ortalama. Birleştirilemez. |
| `_ema` #1 (manuel) ↔ #2 (`ewm`) | NaN'siz seride **bit-eşit** | Aynı matematik, farklı NaN politikası. |
| `_ema` NaN'lı seride | **max fark 0.0102** | `ewm` NaN'ı yutar; manuel sürüm son değeri taşır. Gerçek anlamsal ayrışma. |
| `_true_ranges` #1 ↔ #2 | RangeIndex'te aynı; **kaydırılmış indekste #1 `IndexError`** | Hata — aşağıda §3.4. |

**Karar:** üçü de yerinde bırakıldı. Sebep ölçüm: birleştirme ya 1e-14'lük
davranış değişimi ya da NaN semantiği değişimi demek; ikisi de test edilmiş
sayıları oynatır. `_true_ranges`'in gerçek hatası ayrıca düzeltildi.

### 3.4 Replay sırası — nedenselliğin ta kendisi (düzeltildi)

Altı motor `replay()` içinde **frame sırasına güveniyordu**, üçü timestamp'e göre
sıralıyordu. Yani "hangi bar güncel" sorusunun cevabı, frame'i kimin ürettiğine
bağlıydı.

**Kanıt:** aynı 80 bar, satırları karıştırılmış hâlde verildiğinde

| Motor | Önce | Sonra |
|---|---|---|
| `market_structure` | son bar 26 Oca (yanlış) | 21 Mar ✓ |
| `support_resistance` | son bar 26 Oca (yanlış) | 21 Mar ✓ |
| `pattern_compression`, `liquidity`, `auction`, `volume_evidence` | aynı risk | ✓ |

**Neden canlıda patlamıyordu:** `prepare_engine_input` frame'i sıralayıp
`reset_index` yapıyor. Yani garanti **tek bir yukarı akış yardımcısında**
duruyordu ve hiçbir yerde ilan edilmemişti.

**Karar:** `engines/base.py::ordered_bars` tek sahip; dokuz `replay()` ona delege
ediyor. Testi `tests/test_replay_ordering.py` (6 motor); sıralama kaldırılırsa
beşi birden düşüyor.

Aynı desen `stabil_trend_engine._atr` / `_true_ranges` içinde de vardı:
`iterrows` **etiket** verir, `iloc` **pozisyon** bekler. RangeIndex dışı bir
frame `IndexError` üretiyordu. Sayısal değerlere geçirildi.

## 4. Bulgu: normalleştirme tutarsızlığı (çözüldü)

`_normalize_bar` iki farklı sözleşme uyguluyordu:

| Modül | Zorunlu alanlar (önce) |
|---|---|
| `order_block_engine` | `open, high, low, close, volume` |
| `volatility_direction_transition` | `timestamp, open, high, low, close, volume` |

**Neden hata olduğu kanıtlandı:** timestampsiz bir bar `order_block_engine`
tarafından kabul ediliyor, hedef kanıta `source_time=None` olarak ulaşıyor ve
`_metadata(..., fallback=None)` üzerinden **`available_at=None`** üretiyordu —
yani "hiçbir zamanda bilinebilir" iddiası. Gerçek replay yolu
(`target_evidence_replay`) `confirmations`'ı bar timestamp'inden doldurduğu için
canlı akış etkilenmiyordu; açık motor API'sinde duruyordu.

**Karar:** `timestamp` zorunlu. `engines/base.py::normalize_bar` artık tek sahip,
üç motor ona delege ediyor. Testi `tests/test_engine_bar_contract.py`; sözleşme
gevşetilirse dört test birden düşüyor.

---

## 5. Bulgu: metinsel kopyalar (düşük risk, ölçüldü)

| Öğe | Kopya | İşlem |
|---|---|---|
| `_default_cache_root` | 4 → 1 | `ui.runtime.default_cache_root` tek sahip |
| `ui/app.py` modül düzeyinde `main()` | 1 → 0 | `__main__` guard'ı (import artık yan etkisiz) |

---

## 6. Kalan riskler (kayda geçti, düzeltilmedi)

1. **`_atr_at` 4 tanım** — tabanlar bilinçli farklı (`min_tick` vs
   `min_tick * 10`); ortak imza zorlanmamalı.
2. **`_ema` NaN politikası** — `ewm` NaN'ı yutar, manuel sürüm taşır. Üst akış
   NaN'ı reddettiği için bugün fark üretmiyor; kalite kapısı gevşetilirse
   sessizce ayrışır.
3. **`_sma` float birikimi** — 2.8e-14. Şimdilik zararsız; birleştirme
   gerekirse *davranış değişikliği* olarak ayrı ele alınmalı.

Bu üç madde **kasıtlı olarak** açık bırakıldı: her biri ya davranış değiştirir ya
da henüz test güvencesi olmayan bir alanı yeniden düzenler.

---

## 7. Aşama 5: kural tabloları (ilk adım tamam)

### 7.1 Ne yapıldı

`raw_indicator_dashboard_decision._decide` içindeki 13 dallı `if/elif` zinciri,
sıralı bir **veri tablosuna** çevrildi:

```
("strong up", SystemState.STRONG_UP, "strong_up_quorum", "strong_score", +1, 75.0)
```

| Sütun | Anlamı |
|---|---|
| kural adı | insan okunur kimlik |
| durum | eşleşince üretilen `SystemState` |
| quorum alanı | `_StateFacts` içindeki hangi bayrak |
| skor alanı | hangi eşik |
| işaret | `+1` / `-1` (yön) |
| kalite tabanı | altında bu kural tetiklenmez |

`_rule_matches` artık **kural kimliğine göre dallanmıyor**, sütunları okuyor.
Bu ayrım kritik: aksi hâlde aynı `if/elif` yalnızca bir yardımcıya taşınmış olurdu.

### 7.2 Davranış korundu (ölçüldü)

Refactor'dan **önce** 7⁴ = 2401 girdi kombinasyonu karakterize edildi; 12 durumun
tamamı ve her birinin dağılımı sabitlendi. Refactor sonrası **tek bir sonuç
değişmedi**.

Sıralamanın yük taşıdığı da test edildi: `structural conflict` satırı ile
`healthy up` satırı yer değiştirildiğinde dağılım bozuluyor. Yani tablo süs
değil, **devlet makinesinin kendisi**.

### 7.3 Ne çözülmedi (dürüst sınır)

- **`_decide` hâlâ 215 satır / C901 18.** Tablo yalnız *temel durumu* kapsıyor.
  Zayıflama (weakening), önceki durum geçmişi, gerekçe metinleri ve kalite
  hesabı hâlâ akış içinde. Bunlar da tablolaştırılabilir, ama **her biri kendi
  karakterizasyon testini gerektirir**; tek commit'te yapmak riskli.
- **`_compute_last` (325 dal) ve `_update_tur2` (≈43 dal) dokunulmadı.** İkisi de
  ağırlıklı olarak *aritmetik*, karar değil. Tabloya çevirmek kazanç değil,
  gürültü üretir. Onlar için doğru araç farklı: ara değerleri adlandırmak.
- **`fvg_engulfing_engine._calculate_series` (411 satır)** aynı gerekçeyle açık.

**Kural:** bir sonraki tablolaştırma adayı, *karar* fonksiyonu olmalı; içinde
`if/elif` ile **durum** seçen bir yer. Sadece uzun diye bir aritmetik bloğa
dokunulmaz.

---

## 7. Kural (bundan sonrası için)

> Bir olgu iki modülde hesaplanıyorsa, **biri yanlıştır** — ya da biri fazladır.
> Yeni bir olgu eklemeden önce: sahibi kim, diğer modül onu **tüketiyor** mu
> yoksa **yeniden üretiyor** mu?

Yeniden üretim tespit edilirse bu belgeye satır eklenir; birleştirme kararı
verilmeden kod değiştirilmez.
