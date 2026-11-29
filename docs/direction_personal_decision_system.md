# Yön Belgesi: Kişisel Karar Sistemi
> **Yön güncellendi (2026-11-28, ölçüm sonrası):** sıra değişti — önce ölçüm
> altyapısının hızlandırılması. Bkz. [`direction_after_measurement.md`](direction_after_measurement.md).
>
> **Hedef netleşti (2026-11-28):** [Goal — Personal Decision System](goal_personal_decision_system.md)
> Tanı (teşhis) hedef değil, karar sisteminin **ilk basamağı**dır. Zaman ufku: 4h + 1g ana,
> 1h + 2h kesinleştirme. Kararın minimal biçimi: yön + geçersizlik + zamanlama onayı.


> Durum: **karar taslağı** · Tarih: 2026-11-28 · Kapsam: ürün kimliği, otorite felsefesi, yol haritası
>
> Bu belge kod sözleşmesi değildir. Kod sözleşmeleri `docs/*_contract.md` altında kalır.
> Buradaki amaç, "bu proje ne için var?" sorusuna verilecek cevabı sabitlemek; çünkü
> mevcut mimari kararlar (82 dosyalık `decision/` katmanı dahil) bu cevaba bağlı olarak
> meşru ya da gereksiz hâle geliyor.

---

## 1. Ürün kimliği

**Karar:** Bu proje bir *ticaret sistemi* veya *sinyal üreteci* değil, **kişisel bir karar
destek cihazıdır.**

Pratik anlamı:

| Yapar | Yapmaz |
|---|---|
| Piyasa yapısını, konumu ve kanıtı **tek bir tutarlı çerçevede** gösterir | "AL/SAT" demez |
| Bir fikrin **hangi kanıta dayandığını** ve o kanıtın **ne zaman bilinebilir** olduğunu söyler | Geleceği görüyormuş gibi davranmaz |
| Fikrin **çürüdüğü yeri** (invalidation) açık eder | Belirsizliği puanla gizlemez |
| Aynı veriyi tekrar oynattığında **aynı sonucu** verir | Kendi geçmişini yeniden yazarak kendini haklı çıkarmaz |
| Domain bazında **arıza** gösterir (bu bilgi eksik) | Sessizce nötr varsayar |

**Kullanıcı sayısı bir.** Bu bir eksiklik değil, tasarım kısıtı: çok kullanıcılı ürün
hedeflenirse UX, kimlik, dağıtım ve sürüm disiplini gerekir; bunlar şu an kapsam dışıdır.

### 1.1 Karar cümlesi (bu belgenin testi)

> "Bir pozisyon açmadan önce **neden** açtığımı, **neyin** bu fikri çürüteceğini ve
> **hangi bilginin** o anda gerçekten bilinebilir olduğunu tek ekranda görebiliyorsam,
> cihaz işini yapıyor demektir."

Bir özellik bu cümleye hizmet etmiyorsa, **kapsam dışıdır** — ne kadar iyi yazılmış olursa olsun.

---

## 2. Otorite felsefesi

Projenin en değerli varlığı bu. Yazılı hâle getirilmesi, kodun kendisinden daha önemli.

### 2.1 Tek olgu, tek sahip

| Katman | Sahip olduğu olgu | Üretemeyeceği şey |
|---|---|---|
| **Perception** (veri) | Bar, kapanış, kalite, nedensel zaman | Yorum |
| **Structure** | BOS/CHoCH, yön, geçerlilik, olgunluk | Hedef, aksiyon |
| **Location** (S/R) | Bölge, yaşam döngüsü, çakışma | Yön kararı |
| **Evidence** (Ham, Volume, Volatility, FVG/OB, Liquidity) | Kendi kanıtı, kendi ömrü | Başka domain'in olgusunu yeniden yazmak |
| **Context/Story** | Çoklu zaman dilimi uyumu | Tekil olgu icat etmek |
| **Targeting** | Kanıtların *bileşimi* | Yeni kanıt üretmek |
| **Decision** | Yorum ve izin | Gerçeği değiştirmek |

**Kural:** Bir olgunun iki sahibi varsa, o olgu tehlikelidir. İki sahip = iki doğruluk tablosu =
kaçınılmaz çelişki.

### 2.2 Destekleyici ≠ Yetkili

Ham, Volume, Volatility *destekleyicidir*. Yapıyı, engeli, aksiyonu veya pozisyon durumunu
**yeniden yazamazlar.** Bu ayrım her yeni özellikte korunmalıdır.

### 2.3 Bilinmeyen, nötr değildir

Eksik veri, ısınmamış pencere, hesaplanamayan durum → **"bilinmiyor"**, asla "dengeli/nötr"
değil. Aksi hâlde cihaz, bilmediği şeyi bildiği gibi gösterir. Bu kural mevcut kodda
`DATA_LIMITED`, `UNAVAILABLE`, domain health ve fail-closed cache parmak izi olarak zaten var.

### 2.4 Zaman, olgunun parçasıdır

`origin_time` ≠ `confirmed_at` ≠ `available_at`. Bir olgu, **kullanılabilir olduğu andan
itibaren** kanıttır. Geçmişe dönük olarak "aslında oradaydı" demek yasaktır.

### 2.5 Kapı yığmak, karar vermek değildir

**Bu projenin bilinen en büyük mantık hatası.** Bağımsız olarak savunulabilir beş kapıyı
`AND` ile bağlarsan, sonuç savunulamaz hâle gelir: hiçbir kapı tek başına yanlış değilken
sistem sürekli "bekle" der.

Bu yüzden otorite şu sıraya sahip olmalı — **her aşama tek sahipli**:

```
Timing       → ne zaman?          (yardımcı; ekonomik ön koşul DEĞİL)
Permission   → bağlam izin veriyor mu?   (geniş bağlam; ikinci bir kalite süzgeci DEĞİL)
Conflict     → gerçek bir çelişki var mı?  (tek sahip; yapısal çelişki Structure'a ait)
Opportunity  → ödül/alan var mı?  (hedef kanıtından türetilir)
Execution    → şimdi uygulanabilir mi?  (taze, nedensel, yapışkan değil)
```

- **Nötr bağlam veto değildir.** Yalnızca *gerçekten aykırı* kanıt erteletir.
- Bir çelişkinin **tek sahibi** olur; ikinci bir veto katmanı yasaktır.
- Kural sayısı arttıkça karar ağacı değil, **kural tablosu** büyümeli.

---

## 3. Acı veren gerçekler (kabul edilmesi gerekenler)

1. **Kalite yüksek, kompozisyon zayıf.** Tek tek kapılar savunulabilir; birleşimleri değil.
   Sorun eksik özellik değil, fazla yetki.
2. **Karmaşıklık kural sayısıyla doğrusal büyür.** Puan yasağı (çok doğru bir karar) her yeni
   kuralın elle yazılmasını zorunlu kılıyor. Bunun faturası: `_compute_last` gibi 69 dallı
   fonksiyonlar. Çözüm "puan eklemek" değil, **kuralları veriye dönüştürmek** (gate registry /
   decision table).
3. **En ön kod `main`'de değil.** Asıl beyin merge edilmemiş bir dalda; `main` üç aylık bir
   anlık görüntü. Bu, "hangi sürüm gerçek?" sorusunu cevapsız bırakıyor.
4. **Durum birikimi determinizmi tehdit ediyor.** Kalıcı geçmiş (`lifecycle_persistence`,
   `history_state_store`, `incremental_*`) ile replay determinizmi aynı anda tam korunamaz.
   Bir politika yazılmadan bu katman büyürse, testlerin koruduğu garanti sessizce kaybolur.
5. **Ölçek orantısız.** Sekiz domain, 49 bin satır, tek kullanıcı. Yeni domain eklemek karar
   kalitesini artırmıyor, sadece inceleme yüzeyini büyütüyor.

---

## 4. Yol haritası

Sıra önemlidir: üstteki madde tamamlanmadan alttakine geçmek borç üretir.
> **Not:** Aşama 4.5, Aşama 5'ten önce gelir — ölçüm olmadan kural sadeleştirmesi
yön körülüğüdür.

### Aşama 0 — Hattı netleştir (karar bekliyor)

- Gerçek ana hat seçilir (`codex/st-control-shadow-phase-b` → `main` önerilir; +834 commit,
  `decision/` katmanının tamamı orada).
- Boş/kopya dallar silinir (`arena/01a08083`, `arena/01a08089`), repo kökündeki düz metin
  dökümleri `exports/` altına alınır.
- **Çıkış kriteri:** `main` CI yeşil, `git branch -r` temiz, repo kökünde veri dosyası yok.

### Aşama 1 — Otorite grafiğini yaz ([ölçüm: `docs/authority_map.md`](authority_map.md))

- Bölüm 2.1 tablosu gerçek dosyalarla eşleştirilir: her olgu → tek modül.
- Çelişki sahipliği tekilleştirilir (issue #77 Phase 3).
- **Çıkış kriteri:** "şu olgu iki yerde hesaplanıyor" diyebileceğimiz bir satır kalmaz.

### Aşama 2 — Durum/determinizm politikası ([ölçüm: `docs/state_determinism_policy.md`](state_determinism_policy.md))

- Her bilgi parçası üç sınıftan birine atanır: **kalıcı**, **türetilen**, **replay'de yeniden
  hesaplanan**.
- Kalıcı olan her şey için: "bu kayıt bozulursa replay ne kadar sapar?" sorusuna cevap yazılır.
- **Çıkış kriteri:** incremental katman, replay eşitliği testiyle korunur.

### Aşama 3 — Kapı erozyonu (issue #77)

- Faz 1: Timing → yardımcı. Faz 2: Permission → geniş bağlam. Faz 3: Conflict → tek sahip.
- Her faz **ayrı** davranış commit'i; "daha çok BUY" başarı ölçütü değil.
- **Çıkış kriteri:** nötr bağlam tek başına `WAITING` üretmiyor; gerçek aykırı kanıt hâlâ erteliyor.

### Aşama 4 — Karar yüzeyi sadeleşmesi

- Sekiz domain verisi korunur, ama **tek ekranda tek karar**: tez / invalidation / kanıt yaşı.
- Yeni domain eklemek yasak (Aşama 0–3 bitene kadar).
- **Çıkış kriteri:** Bölüm 1.1'deki cümle tek ekranda karşılanıyor.

### Aşama 4.5 — Değerlendirme döngüsü ([plan: `docs/evaluation_system_plan.md`](evaluation_system_plan.md))

**Neden buraya eklendi:** Aşama 0–5 disiplini (otorite, durum politikası, tablolar)
sistemi *tutarlı* yaptı ama *doğrulanmış* yapmadı. Ölçüm: ileri bakış, gerçekleşme,
kalibrasyon — hiçbiri kodda yok. Sistem ne dediğini biliyor; **haklı olup olmadığını
bilmiyor.**

Bu, kişisel karar sistemi kimliği için eksik parça: karar veren ama sonucunu
öğrenmeyen bir cihaz, zamanla kendine olan güveni keyfîleşir.

**Kapsam:** yeni `eval/` paketi, tek geçişli nedensel akış (as_of başına replay
değil — ölçüldü: O(n²), 480 barda 187 s). Mevcut domainlere dokunulmaz.

### Aşama 5 — Kural tablolarına geçiş ([ilk adım: `authority_map.md` §7](authority_map.md))

- En yoğun üç fonksiyon (`_compute_last`, `_update_tur2`, `_decide`) açık kural tablosuna çevrilir.
- Puan/veto eklenmez; **kural görünür** olur.
- **Çıkış kriteri:** her kural tek satırda okunur ve testte adıyla anılır.

---

## 5. Bu belgenin kendini geçersiz kılma kuralı

Bu doküman, "kişisel karar sistemi" kimliğine aykırı bir talep geldiğinde **gerekçe olarak
kullanılabilir**: örneğin otomatik emir gönderimi, çok kullanıcılı hesaplar, "sinyal" pazarlaması
veya kâr garantisi iddiası. Bunlar reddedilir — kötü fikir oldukları için değil, **başka bir
ürün** oldukları için.

Kimlik değişirse (ürünleşme kararı), bu belge yeniden yazılır; sessizce genişletilmez.
