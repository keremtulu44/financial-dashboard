# Değerlendirme Sistemi Planı

> Tarih: 2026-11-28 · Dayanak: ölçüm (aşağıdaki tablo) · Durum: **plan, kod yok**

Bu belge, "sistem kendi çıktısının doğruluğunu nasıl ölçer ve ondan nasıl ders alır?"
sorusunun cevabıdır. Mevcut kodun ne olduğu değil, **ne ekleneceği** anlatılır.

---

> **Güncelleme (2026-11-28, ölçüm sonrası):** karar motoru `HamDashboardDecisionEngine`
> replay'inde **O(n²)** davranış ölçüldü (100 bar 2,8 s · 200 bar 12,6 s · 400 bar
> 53,1 s; `t/n²` sabit). Bu planın Faz 1'i bugünkü motorla **44+ saat** sürer.
> Sıra değişti: önce profil çıkarımı ve kareselliğin kaldırılması.
> Bkz. [`direction_after_measurement.md`](direction_after_measurement.md).

## 1. Teşhis (ölçüldü)

| Var | Ölçüm |
|---|---|
| Motor replay'i | 24 `replay()` tanımı |
| Geçmiş ana kesit (`as_of` / `cutoff`) | Yaygın; `targeting_historical_replay` çalışıyor |
| Nedensel zaman ayrımı | `origin_time` / `confirmed_at` / `available_at` |

| Yok | Ölçüm |
|---|---|
| İleri bakış (`shift(-1)`, `forward_return`) | **0 eşleşme** |
| Gerçekleşme (`realized`, `MFE`, `MAE`) | **0 eşleşme** |
| Kalibrasyon / isabet / beklenti | **0 eşleşme** |

**Sonuç:** sistem *"o anda durum şuydu"* diyebiliyor, *"sonra ne oldu"* demiyor.
Replay iki uçlu döngünün yalnız ilk yarısı.

**İsim tuzağı:** `event_outcomes` / `Causal outcomes` sekmesi piyasa sonucu değil;
`LINKED` / `COMPUTED_NO_CAUSAL_ZONE_MATCH` ile *hesaplamanın nedensel yapıldığını*
kanıtlar. Yeni sistemde "outcome" kelimesi **yalnız piyasa sonucu** için kullanılacak.

---

## 2. Ölçülmüş kısıt: replay maliyeti

Tam workspace replay (10 domain, 5 timeframe):

| Bar | Süre | Bar başına |
|---|---|---|
| 120 | 7,1 s | 59 ms |
| 240 | 36,3 s | 151 ms |
| 480 | 186,7 s | 389 ms |

→ **O(n²)**. "Her gün için tam replay" yaklaşımı **ölü doğmuş**: 2 yıllık günlük veri
(≈500 bar) tek sembolde ~3 dakika; 10 sembolde yarım saat. Değerlendirme döngüsü bu
maliyetle çalışmaz.

Tek geçişli akış (3 motor, her barda snapshot):

| Bar | Süre | Bar başına |
|---|---|---|
| 240 | 0,72 s | 3,0 ms |
| 480 | 2,58 s | 5,4 ms |
| 960 | 9,21 s | 9,6 ms |

→ **~40× ucuz**, ve tek geçiş olduğu için nedensellik doğal olarak korunur
(her bar yalnız kendinden öncekini görür).

**Mimari sonucu:** değerlendirme, `as_of` başına replay ile değil,
**tek geçişli nedensel akış** ile yapılır. Mevcut `replay()` API'leri
değiştirilmez; değerlendirme katmanı onları bar-bar çağırır.

---

## 3. Mimari: dört parça, hepsi ayrı

Mevcut kod tabanına **domain eklenmez**. Yeni katman `src/financial_dashboard/eval/`
altında, tek yönlü bağımlılıkla durur (eval → engines; engines eval'i bilmez).

```
data (cache)
   │
   ├─► engines (mevcut, dokunulmaz)
   │        │  her bar: update() + snapshot()
   │        ▼
   │   ┌─────────────────┐
   │   │ 1. records      │  "o an ne dedim"  (bellek içi, append-only)
   │   └────────┬────────┘
   │            │
   ├────────────┼──────────► ┌──────────────────┐
   │  ham veri  │            │ 2. forward       │  "sonra ne oldu"
   │            └───────────►└────────┬─────────┘
   │                                  │
   │                        ┌─────────▼────────┐
   │                        │ 3. report        │  "haklı mıydım + güven aralığı"
   │                        └─────────┬────────┘
   │                                  │
   └──────────────────────────────────┴──► 4. scripts/evaluate_states.py (CLI)
```

### 3.1 `eval/records.py` — iddia kaydı

Bir `ClaimRecord`: **hangi bar, hangi durum, hangi gerekçe, hangi as_of**.

- İçerik: `symbol`, `timeframe`, `bar_index`, `as_of`, `state`, `bias`,
  `quality`, `nearest_target`, `invalidation_level`, üreten modül kimliği.
- Kural: **yalnız `available_at <= as_of` olan bilgi** kaydedilir. Kayıt anında
  gelecekten hiçbir şey okunmaz.
- Kalıcılık: **varsayılan olarak diske yazılmaz** (`state_determinism_policy` §2B:
  türetilmiş). Dışa aktarma açık bir `--export` bayrağıyla, JSON/Parquet.

### 3.2 `eval/forward.py` — sonuç hesabı

Her kayıt için, kayıttan **sonraki** N bar üzerinden:

| Metrik | Tanım |
|---|---|
| `fwd_return_atr[h]` | h bar sonraki getiri / ATR (yön: kaydın bias'ı) |
| `mfe_atr[h]` / `mae_atr[h]` | lehte / aleyhte maksimum hareket (ATR) |
| `target_hit[h]` | en yakın hedef h bar içinde vuruldu mu (bool) + kaç barda |
| `invalidated[h]` | invalidation seviyesi h bar içinde kırıldı mı |
| `time_to_target` | vurulduysa bar sayısı |

- Kural: sonuç hesabı **kayıttan sonraki** barları okur; bu tek yönlü okuma
  aikido gibi durur: kaydı üretmez, yalnız puanlar. Bu yüzden lookahead riski yok
  (kayıt zaten kapanmış).
- Kural: son 1..N bar için sonuç **yoktur** (uç durum). Bunlar `PENDING` sayılır,
  sıfır sayılmaz. (Bilinmeyen ≠ nötr — projenin temel kuralı.)

### 3.3 `eval/report.py` — ders çıkarma tablosu

Kaydı × sonucu birleştirip **durum bazında** özet:

| Kolon | Not |
|---|---|
| `n` | örnek sayısı |
| `hit_rate` + **Wilson %95 GA** | küçük n'de yanıltmamak için aralık zorunlu |
| `mean_fwd_return_atr` / `median` | ortalama tek başına yetmez |
| `expectancy_atr` | kazanç × isabet − kayıp × (1−isabet) |
| `target_hit_rate` | hedefe varış oranı |
| `avg_time_to_target` | sabır maliyeti |
| `status` | `INSUFFICIENT` / `WEAK` / `MEANINGFUL` |

- **Örnek eşiği:** `n < 30` → `INSUFFICIENT`, raporlanır ama **yorum yapılmaz**.
- **Karşılaştırma tabanı:** her durum, aynı dönemdeki **rassal giriş** tabanına
  karşı ölçülür (baseline). Baseline'sız isabet oranı bilgi değildir.
- **Dönem ayrımı:** `in-sample` / `out-of-sample` etiketi zorunlu. Aynı veride
  kural değiştirip aynı veride "düzeldi" demek yasak.

### 3.4 `scripts/evaluate_states.py` — CLI

```
python scripts/evaluate_states.py --symbol THYAO --timeframes 1d,4h,1h \
    --horizons 5,10,20 --baseline --split 2025-01-01 --out report.md
```

- Tek geçişli akış; `--horizons` ile ileri pencereler.
- Çıktı: Markdown tablo + opsiyonel JSON (makine okunur).
- Deterministik: aynı cache → aynı rapor (test edilecek).

---

## 4. Ne **değil** (kapsam dışı, açıkça)

- **Sinyal üretmez.** Bu katman mevcut durumları *puanlar*, yenisini *yaratmaz*.
- **Kâr iddiası yok.** Getiri ATR cinsinden ve dağılım olarak raporlanır; "şu kadar
  kazandırır" cümlesi kurulmaz.
- **Yeni domain yok.** Değerlendirme, domain eklemenin meşru gerekçesi değildir.
- **Otomatik parametre optimizasyonu yok.** Aşama 1: ölç. Aşama 2: tek kural değiştir.
  Aşama 3: out-of-sample'da doğrula. Grid-search ile "en iyi" aramak, bu projede
  yasak olan "puan uydurma"nın başka bir biçimidir.

---

## 5. Fazlar

### Faz 0 — İskelet (yarım gün)
- `eval/` paketi, `ClaimRecord` modeli, boş `forward`/`report` iskeletleri.
- `scripts/evaluate_states.py` tek sembolde kayıt üretip yazdırır (sonuç yok).
- **Çıkış:** "her bar için durum kaydı" çalışıyor; deterministik.

### Faz 1 — Sonuç (1 gün)
- `forward.py`: `fwd_return_atr`, `mfe/mae`, `PENDING` ucu.
- Testler: nedensellik (kayıt sonrası bar okunmuyor), uç barlar `PENDING`.
- **Çıkış:** sonuç kolonları dolu; son N bar hariç hiçbir `PENDING` yok.

### Faz 2 — Rapor + baseline (1 gün)
- `report.py`: Wilson GA, `INSUFFICIENT` eşiği, rassal giriş baseline'ı.
- **Çıkış:** ilk gerçek rapor. Muhtemel sonuç: **çıktı "hiçbir şey kanıtlamıyor"** —
  ve bu geçerli, değerli bir sonuçtur.

### Faz 3 — Kapanan döngü (sürekli)
- Tek kural değiştir → yeniden ölç → `docs/evaluation_log.md`'ye yaz:
  ne değişti, hangi metrik hareket etti, out-of-sample'da tuttu mu.
- **Çıkış:** ilk "ölçüldü, değiştirildi, doğrulandı" turu.

### Faz 4 — Hedef iddiaları (sonra)
- Asıl değer önerisi burada: *"hedef şu, invalidation şu"* iddialarının isabeti.
- Faz 1–3 bitmeden başlanmaz. Sebep: hedef isabeti, durum isabetinden daha gürültülü
  ve daha küçük örneklem üretir.

---

## 6. Başarı ölçütü (dürüst tanım)

Sistem başarılıdır eğer:

1. Aynı cache üzerinde **tekrar üretilebilir** bir rapor verebiliyorsa,
2. Her satırda **örneklem ve güven aralığı** varsa,
3. Bir kuralın değişip değişmediğini **out-of-sample** ile ayırt edebiliyorsa,
4. Kötü sonucu da **yayınlayabiliyorsa**.

Sistem başarısızdır eğer: güzel bir isabet tablosu üretip kaynağını gösteremiyorsa.

---

## 7. Bilinen riskler

| Risk | Karşılık |
|---|---|
| Örneklem küçük → yanlış güven | `n < 30` → `INSUFFICIENT`, GA zorunlu |
| Baseline yok → anlamsız isabet | her raporda rassal giriş tabanı |
| Aynı veride ayar → sızıntı | `--split` zorunlu, iki dönem ayrı raporlanır |
| Tek geçiş hâlâ süperlinear (9,6 ms/bar @960) | 2k bar üstünde ölçüm profili; gerekirse pencere sınırlama |
| Değerlendirme "yeni özellik" bahanesine dönüşür | §4: yeni domain yasak |

---

## 8. İlk sprint (somut)

1. `eval/models.py` + `eval/records.py` — `ClaimRecord`, tek geçiş akışı.
2. `eval/forward.py` — `fwd_return_atr`, `mfe`, `mae`, `PENDING` ucu.
3. `scripts/evaluate_states.py` — `--symbol`, `--horizons`, Markdown çıktı.
4. `tests/test_eval_forward.py` — nedensellik + uç bar testleri.
5. İlk rapor `docs/evaluation_log.md`'ye: **sonuç ne olursa olsun yazılır.**

Tahmini: 2–3 odaklı oturum. Kod tabanına dokunulmaz; yalnız yeni `eval/` paketi.
