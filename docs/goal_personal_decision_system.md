# Hedef Belgesi — Kişisel Karar Sistemi

> Tarih: 2026-11-28 · Durum: **hedef tanımı, kod yok** · Dayanak: ölçümler §6'da

Bu belge "bu proje ne için var, başarı nasıl anlaşılır" sorusunun cevabıdır.
Mevcut kodun tanımı değil; **hedefin** tanımıdır.

---

## 1. Tek cümlelik hedef

> **4h ve 1g üzerinden piyasanın durumunu teşhis eden, bu teşhisten sade bir yön kararı
> çıkaran ve o kararın geçmişte doğru olup olmadığını ölçebilen kişisel bir sistem.**

Üç fiil, üç ayrı iş: **teşhis et → karar ver → ölç.**

Bugünkü durum: birincisi bitmiş, ikincisi yarım, üçüncüsü hiç yok.

---

## 2. Kullanıcının kendi cümlesiyle amaç

> "Tanı dememin amacı başlangıçta karmaşayı azaltmak ama **basit de olsa bir karar
> sistemi olmalı** gibi; yani ilerideki hedefi şu anlık basitleştirmek gibi."

Yorumu: **tanı hedef değil, karar sisteminin ilk basamağı.** Karmaşıklığı azaltmak için
teşhisle başlıyoruz; ama son ürün "gösterge aleti" değil. Bu ayrım korunacak:
teşhis katmanı karar katmanından **ayrı** tutulur, birbirine karıştırılmaz.

---

## 3. Sistem ne DEĞİL (kalıcı sınırlar)

Bunlar müzakere dışıdır; her yeni özellik bunlara karşı sınanır.

| Değil | Sebep |
|---|---|
| Otomatik işlem botu | Emir göndermez, hesap yönetmez |
| Kâr garantisi | Kârlılık iddiası yok; dağılım ve belirsizlik raporlanır |
| Çok kullanıcılı ürün | Tek kullanıcı; UX ve ürünleşme ikinci planda |
| Yeni gösterge koleksiyonu | 32.792 satır yeterli; **ekleme değil seçme** aşaması |
| Sinyal satıcısı | "Al/sat" başlığı yok; karar gerekçesiyle birlikte verilir |

---

## 4. Üç katman ve kesin sınırları

```
     ┌──────────────────────────────────────────────┐
     │ 1. TEŞHİS  (var, korunur)                    │
     │    "durum ne?"  → 12 durum + 8 domain        │
     │    iddia: betimleyici. Doğruluk iddiası YOK. │
     └───────────────────┬──────────────────────────┘
                         │  yalnız olgu geçer, skor geçmez
     ┌───────────────────▼──────────────────────────┐
     │ 2. KARAR  (yarım, TAMAMLANACAK)              │
     │    "ne yapmalıyım?" → yön + geçersizlik +    │
     │    zamanlama onayı                            │
     │    iddia: bu karar ölçülebilir.               │
     └───────────────────┬──────────────────────────┘
                         │  her karar kaydedilir
     ┌───────────────────▼──────────────────────────┐
     │ 3. ÖLÇÜM  (yok, KURULACAK)                   │
     │    "haklı mıydım?" → sonuç + kalibrasyon     │
     └──────────────────────────────────────────────┘
```

**Katman kuralı:** teşhis katmanı karar üretmez; karar katmanı teşhisi **değiştirmez**,
yalnız okur. Ölçüm katmanı ikisini de değiştirmez, yalnız puanlar. Tek yönlü bağımlılık.

**Bugünkü kırılma noktası:** `SystemState` (16 tanımlı / 12 erişilebilir) üretiliyor ama
**hiçbir aksiyona bağlanmıyor.** Doktrin bunu bilinçli reddediyor
(*"not a take-profit instruction"*, *"descriptive"*). Karar katmanı yoksa ölçülecek şey
de yok — bu yüzden 2 ve 3 birlikte ele alınır.

---

## 5. Kararın minimal biçimi (basitleştirme burada)

Kullanıcı "basit de olsa karar sistemi" dedi. Basitlik şu üç alanla tanımlanır — fazlası
kapsam dışı:

| Alan | İçerik | Kaynak |
|---|---|---|
| **Yön** | `LONG` / `SHORT` / `BEKLE` | 4h + 1g teşhisi |
| **Geçersizlik** | Kararın yanlış olduğunun **fiyat seviyesi** | yapı/destek-direnç |
| **Zamanlama onayı** | 1h + 2h kesinleşti mi: `EVET` / `HAYIR` | alt TF teşhisi |

Bu üçü yoksa karar değil, gözlem olur. Üçü varsa ölçülebilir.

**Kritik tasarım kararı:** geçersizlik seviyesi, kararın *ölçülebilir* olmasının ön şartıdır.
"Yukarı gider" ölçülemez; "yukarı gider, 42,30 altında yanlış olur" ölçülebilir.
Bugün `invalidation` yalnız FVG/stabil motorlarında **iç** kullanımda; karar katmanına
taşınmamış.

**Basitlik frenleri:**
- Skor/oy/puan yok — aynı gerekçeyle `PR #79`'da reddedilmişti
- Aynı anda en fazla **3 alan**; daha fazlası "sade" değil
- Karar gerekçesi **zorunlu**: "hangi 3 olgu bu kararı üretti"

---

## 6. Zaman ufku (kullanıcının tanımıyla)

> "4s 1g ana aslında yani netliği görmek; 1s 2s kesinleştirme."

| Rol | Timeframe | Kullanım |
|---|---|---|
| **Ana** | 4h, 1d | Yön ve geçersizlik buradan |
| **Kesinleştirme** | 1h, 2h | Zamanlama onayı; yön üretmez |

Kural: alt TF **asla yönü tersine çevirmez**, yalnız zamanlamayı onaylar veya bekletir.
Bu, mevcut MTF yapısına uyar ve "her TF kendi hikayesini anlatır" karmaşasını önler.

---

## 7. Veri ve örneklem gerçeği (ölçüldü)

**Gelen veri:** ~100 sembol × 1 yıl, tvdatafeed üzerinden.

Isınma süresi ölçüldü (`volume_quality_length=50`, `dynamic_threshold_length=20` → ~60 bar):

| TF | Bar/sembol | Isınma sonrası | Toplam gözlem | Durum başına | Bağımsız (h=10) |
|---|---|---|---|---|---|
| 1d | 250 | 190 (%76) | 19.000 | ~1.580 | ~158 |
| 4h | 375 | 315 (%84) | 31.500 | ~2.625 | ~262 |
| 2h | 750 | 690 (%92) | 69.000 | ~5.750 | ~575 |
| 1h | 1500 | 1440 (%96) | 144.000 | ~12.000 | ~1.200 |

**Sonuç 1:** `n ≥ 30` eşiği fazlasıyla geçiliyor. **Örnek sayısı darboğaz değil.**

**Sonuç 2 — asıl darboğaz:** 1 yıl = **tek rejim** (2024–25). 100 sembol *yatay*
çeşitlilik verir, *zamansal* çeşitlilik vermez. BIST sembolleri birbiriyle yüksek
korelasyonda hareket eder; 19.000 gözlem, 158 bağımsız gözlemden çok daha az
**bilgi** taşıyabilir.

**Tasarım sonucu:** out-of-sample ayrımı **sembol bazında** yapılır
(ör. 70 sembol eğitim / 30 sembol test). Zamansal out-of-sample için **en az 2–3 yıl**
gerekir — bu bir veri talebidir, kod meselesi değil.

---

## 8. Başarı tanımı (dürüst)

Sistem başarılıdır eğer:

1. Her karar **geçersizlik seviyesiyle** birlikte kaydediliyorsa,
2. Her metrik **örneklem + güven aralığı** ile raporlanıyorsa,
3. **Sembol bazlı** out-of-sample'da tutuyorsa,
4. Sonuç **kötüyse de yayınlanıyorsa**.

Sistem başarısızdır eğer: güzel bir isabet tablosu üretip kaynağını gösteremiyorsa.

**İlk ölçümün beklenen sonucu:** "bu veri hiçbir şeyi kanıtlamıyor."
Bu bir başarısızlık değil — ölçüm sisteminin **doğru çalıştığının** kanıtıdır.

---

## 9. Yol haritası (bu hedefe göre)

| Aşama | İş | Çıktı |
|---|---|---|
| **A** | Karar katmanı: yön + geçersizlik + onay | `decision/` paketi, teşhis okur |
| **B** | Kayıt: her karar saklanır | `eval/records.py` |
| **C** | Sonuç: sonraki N bar | `eval/forward.py` |
| **D** | Rapor: GA + baseline + sembol split | `eval/report.py` |
| **E** | Kapanan döngü: ölç → değiştir → doğrula | `docs/evaluation_log.md` |
| **F** | Kanıtsız domainleri arşive al | `archive/` |

Sıra bağlayıcı: **A olmadan C anlamsız** (ölçülecek karar yok), **C olmadan F yasak**
(kanıtsız emeklilik, keyfîlik olur).

---

## 10. Açık sorular

1. Karar katmanı 12 durumu **doğrudan** mı kullanacak, yoksa 3 kaba sınıfa mı
   indirecek (`LONG` / `SHORT` / `BEKLE`)? İkincisi daha sade, ama bilgi kaybı var.
2. Geçersizlik seviyesi hangi kaynaktan: yapı kırılımı, en yakın destek/direnç,
   yoksa ATR tabanlı sabit mesafe?
3. 1 yıllık veri kabul edilecekse zamansal out-of-sample **ertelenir** — bu kabul
   edilebilir mi, yoksa 2–3 yıl veri çekmek için beklenir mi?

Bu üç soru cevaplanmadan Aşama A'ya başlanmaz.
