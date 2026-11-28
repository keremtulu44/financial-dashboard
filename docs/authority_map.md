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

### 3.3 Sma / ema / true range

Üç ayrı `_sma`, iki `_ema`, iki `_true_ranges`. Hepsi **klasik, özdeş matematik**
ama farklı pencere/NaN politikalarıyla. Ortak bir yardımcıya taşınabilir; ancak
bu **davranışsal** değil **yapısal** bir iyileştirme ve regresyon riski taşır.

**Karar:** Aşama 5'e (kural tabloları) ertelendi. Önce test güvencesi genişletilmeli.

---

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

1. **`_sma`/`_ema`/`_true_ranges` birleştirmesi** — yapısal borç, Aşama 5.
2. **`_atr_at` 4 tanım** — tabanlar bilinçli farklı; ortak imza zorlanmamalı.

Bu iki madde **kasıtlı olarak** açık bırakıldı: her biri ya davranış değiştirir ya
da henüz test güvencesi olmayan bir alanı yeniden düzenler.

---

## 7. Kural (bundan sonrası için)

> Bir olgu iki modülde hesaplanıyorsa, **biri yanlıştır** — ya da biri fazladır.
> Yeni bir olgu eklemeden önce: sahibi kim, diğer modül onu **tüketiyor** mu
> yoksa **yeniden üretiyor** mu?

Yeniden üretim tespit edilirse bu belgeye satır eklenir; birleştirme kararı
verilmeden kod değiştirilmez.
