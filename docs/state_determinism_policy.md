# Durum ve Determinizm Politikası (Aşama 2)

> Tarih: 2026-11-28 · Yöntem: AST taraması + süreç-arası ölçüm + negatif testler
> Kapsam: `src/financial_dashboard/**`
> Uygulanabilir kurallar: `tests/test_state_determinism.py`

Bu belge, "hangi bilgi kalıcı, hangisi türetilen, hangisi replay'de yeniden
hesaplanır" sorusunu cevaplar. Cevaplar **ölçüme** dayanır, niyete değil.

---

## 1. Mevcut durum (ölçüldü)

| Iddia | Ölçüm | Sonuç |
|---|---|---|
| Kalıcı tek eser cache mi? | `to_parquet` yalnız `data/parquet_store.py:47` | ✅ tek yazıcı |
| Başka kalıcılık var mı? | `sqlite3`, `pickle.dump`, `json.dump` yok | ✅ |
| Analitik katmanda saat/rastgelelik? | `time.time()`, `now()`, `random.*` yok (yalnız `data/bist_session.py`'de sınıf kurucusu `time(10,0)`) | ✅ |
| Replay cache içeriğinin saf fonksiyonu mu? | Aynı bayt + **tüm mtime'lar değiştirilmiş kopya** → birebir aynı sonuç | ✅ |
| Süreç-arası determinizm (set sırası)? | 4 farklı `PYTHONHASHSEED` → aynı SHA-256 | ✅ |
| Import yan etkisi? | Taze süreçte cwd'ye hiçbir dosya yazılmıyor | ✅ |
| Motorlar süreç dışına çıkabilir mi? | `pickle.dumps(MarketStructureEngine())` **başarılı** | ⚠️ açık (bkz. §4) |
| UI cache'lerinde TTL var mı? | 5 `@st.cache_*`, **hiçbirinde `ttl` yok** | ⚠️ sınırsız ömür |

---

## 2. Üç sınıf

Her bilgi parçası **tam olarak bir** sınıfa girer.

### A. Kalıcı (durable) — diske yazılan

Yalnız **cache** ve yalnız `ParquetOHLCVStore.merge_and_save`.

- Kanonik OHLCV satırları (`symbol`, `timeframe`, `source`, `is_closed`, `is_complete`).
- Kural: aynı bar iki kez yazılırsa **son yazan** kazanır (`keep="last"`), timestamp tekildir.
- Kural: normalize sembol + normalize timeframe + `path_for` dışında dosya adı üretilmez.

**Kalıcı olmayan hiçbir analitik olgu diskte tutulmaz.** Motor geçmişi, BOS/CHoCH
listesi, hedef kümesi, Ham kanıtı — hiçbiri saklanmaz. Her oturumda yeniden
hesaplanır. Bu bir eksiklik değil, **karar**: saklanan olgu, replay garantisini
ikinci bir doğruluk kaynağına böler.

### B. Türetilen (derived) — her zaman yeniden hesaplanan

Motor durumu, `AnalysisInputSnapshot`, observer çıktısı, kanıt, hedef kümesi.

- Girdi: cache baytları + konfigürasyon (profil, timeframe listesi).
- Çıktı: **saf fonksiyon**. Ölçüldü: mtime'a bağımlı değil.
- Kural: türetilmiş bir olgu asla "sonra kullanmak üzere" diske yazılmaz.

### C. Önbellek (cache) — yalnız UI sürecinde, yalnız hız için

`@st.cache_data` sarmalayıcıları.

- Anahtar: cache kökü + sembol + timeframe listesi + **içerik parmak izi** +
  profil + epoch. Parmak izi artık içerik özeti içerdiği için anahtar
  süreçler arası kararlı ve içerik değişimine duyarlı.
- Kural: bu katman **silmek sonucu değiştirmez**, yalnız yavaşlatır. Yani
  yanlış olması imkânsız değil, ama *doğruluğu etkilememesi* gerekir.

---

## 3. Değişmezler (test ile kilitli)

1. **Kalıcılığın tek sahibi var.** `to_parquet` yalnız `parquet_store`'da.
   Başka bir disk yazıcısı eklenirse test düşer.
2. **Analitik katman dış dünyayı okumaz.** Saat, rastgelelik, ortam değişkeni
   çözümlemesi analitik kodda yasak (UI ve veri toplama katmanı hariç).
3. **Import yan etkisizdir.** Taze süreçte analitik katmanı import etmek hiçbir
   dosya üretmez, cwd'ye bağlı davranmaz.
4. **Replay cache içeriğinin saf fonksiyonudur.** Aynı bayt → aynı olgu
   (mtime değişse bile).
5. **Determinizm hash seed'inden bağımsızdır.** `set` iterasyonu çıktı sırasını
   belirlemez.

---

## 4. Bilinen açıklar (kayda geçti)

### 4.1 Motorlar pickle edilebiliyor

`pickle.dumps(MarketStructureEngine())` başarılı. Yani bir gün birisi motoru
"hızlı açılış" için diske yazarsa **teknik engel yok** — ve o gün bu projenin
tüm determinizm garantisi sessizce çürür (saklanan durum, cache ile
çelişebilir).

**Karar:** şimdilik **yasak + belge**. Zorlama (ör. `__reduce__` fırlatması)
davranış değiştirir ve `copy.deepcopy` gibi masum kullanımları kırar. Politika
metni + kod incelemesi yeterli; tekrar eden bir ihlal görülürse test eklenir.

### 4.2 UI cache'lerinde TTL yok

5 `@st.cache_data` sarmalayıcısının hiçbirinde `ttl` yok. Cache anahtarı içerik
parmak izini içerdiği için bu **doğruluk riski değil**, ama **bellek riski**:
uzun oturumda her farklı fingerprint yeni bir girdi açar.

**Karar:** açık kabul edildi. Tek kullanıcılı cihazda bellek baskısı ölçülmedi;
ölçülürse `ttl` veya `max_entries` eklenir.

### 4.3 `incremental_*` katmanı bu repoda yok

Aşama 1'de tespit edilen `lifecycle_persistence`, `history_state_store`,
`incremental_cross_domain` dosyaları **merge edilmemiş dalda**. Bu repoda
durum birikimi riski henüz **yok**.

Bu belgenin asıl işlevi şu: o katman geldiğinde, "kalıcı mı, türetilen mi"
sorusunun cevabı **hazır** olsun. Cevap: kalıcı yalnız cache; lifecycle
geçmişi kalıcı yapılacaksa önce **replay eşitliği testi** yazılmalı.

---

## 5. Yeni özellik eklerken sorulacak sorular

1. Bu bilgi diske yazılacak mı? → Yazılacaksa **neden** türetilemiyor?
2. Türetiliyorsa, girdisi tam olarak ne? (cache baytları + konfigürasyon dışında
   bir şey varsa determinizm bitti.)
3. Bir kez daha çalıştırıldığında aynı sonucu verecek mi? Testi nerede?
4. Bu bilgi başka bir süreçte yeniden üretilebilir mi? Üretilemiyorsa, o süreç
   artık **doğruluk kaynağı** olmuştur — ve iki kaynak = iki gerçek.

---

## 6. Bu belgenin bakımı

Yeni bir kalıcılık türü eklenirse (SQLite, JSON snapshot, model dosyası) bu
belge **aynı PR'da** güncellenir ve `test_only_the_parquet_store_writes_to_disk`
bilinçli olarak genişletilir. Sessizce eklenmesi yasak.
