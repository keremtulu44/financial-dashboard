# Yön — Ölçüm Sonrası (2026-11-28)

> Bu belge bir görüş değil, **ölçümün zorladığı** sıradır. Ölçümler §1'de.

---

## 1. Ölçülen gerçekler

| Ne | Ölçüm | Anlamı |
|---|---|---|
| `RawIndicatorDashboardEngine.replay` | 503 bar → 0,34 s (**0,67 ms/bar**), lineer | Göstergeler hazır |
| `HamDashboardDecisionEngine.replay` | 100 bar 2,8 s · 200 bar 12,6 s · 400 bar 53,1 s | **O(n²)** — `t/n²` sabit |
| Aynı motor, 400 bar seviyesi | **133 ms/bar** | Arşiv (1.188.382 bar) → **44+ saat** |
| Veri | 177 sembol × 4 TF, 1,44 yıl kesişim | Temiz, commit'li, doğrulanmış |

**Kritik çıkarım:** "Durumu geçmişe dök, ileri getiriyle karşılaştır" işi — yani
`evaluation_system_plan.md`'deki Faz 1 — **bugünkü motorla yapılamaz.** 44 saat
değil, bir gecede 10 sembol bile 4 saat sürer. Bu bir optimizasyon tercihi değil,
yön kısıtı.

---

## 2. Neden O(n²)

`replay(frame)` her bar için `update(bar)` çağırıyor; `update` → `_decide(raw)`.
`_decide` ise `_thresholds()` ve `_families()` üretiyor. Ölçüm gösteriyor ki maliyet
bar sayısıyla karesel büyüyor — yani bir şey her adımda **tüm geçmişi** yeniden
işliyor.

Bunu **henüz profillemedim.** Sebep: profil çıkarmak, "hangi domain karar değeri
üretiyor" sorusundan önce gelmeli. Sıra §3'te.

---

## 3. Yön: üç faz, sıra bağlayıcı

### Faz 1 — Ölçüm altyapısını çalışır hâle getir (ÖNCE BU)

**Amaç:** tek sembolde, tek timeframe'de, ~500 barda bir rapor üretmek. Kabul edilebilir süre: **dakikalar**, saatler değil.

| # | İş | Gerekçe |
|---|---|---|
| 1.1 | `_decide` profil çıkarımı (`cProfile`, 200 bar) | Nerede karesel? Tahmin etme |
| 1.2 | Kareselliği kaldır **veya** pencere sınırla | 44 saat → dakikalar |
| 1.3 | `eval/` iskeleti: kayıt + ileri getiri + rapor | `evaluation_system_plan.md` Faz 0–2 |
| 1.4 | Tek sembolde ilk rapor | Ölçüm sisteminin çalıştığının kanıtı |

**Çıkış ölçütü:** `THYAO 1d` için bir Markdown rapor; tekrar üretilebilir; süre < 5 dk.

**Neden ilk bu:** ölçüm yapamıyorsak "hangi domain işe yarıyor" sonsuza kadar
tahmin olur. Ve bugün ölçemiyoruz.

### Faz 2 — Karar katmanını minimal tut (AŞAMA A, küçültülmüş)

`goal_personal_decision_system.md` §5'teki üç alan: **yön + geçersizlik + zamanlama onayı.**

Ama önce bir **tasarım sorusu** kapatılmalı (ölçümle):

> 12 durum (`STRONG_UP` … `PRESSURE_DOWN`) karar için gerekli mi, yoksa
> `LONG / SHORT / BEKLE` üçlüsüne indirmek bilgi kaybı mı?

Bunun cevabı Faz 1'in raporundan çıkacak: 12 durumun ileri getirisi birbirinden
**ayrışıyor** mu? Ayrışmıyorsa 12 durum süs; ayrışıyorsa üçe indirmek kayıp.

**Yani Faz 1, Faz 2'nin tasarımını belirliyor.** Bu yüzden sıra değişti.

### Faz 3 — Kapanan döngü ve emeklilik

`evaluation_log.md` + kanıtsız domainlerin `archive/`'e taşınması.
**C olmadan F yasak** kuralı geçerli: kanıtsız emeklilik keyfîliktir.

---

## 4. Neden karar katmanı öne alınmıyor

Cazip olan: `decision/` paketini yaz, `LONG/SHORT/BEKLİYOR` üret, sonra ölç.
Sorun: **ne ölçeceğimizi bilmeden** yazmak. 12 durum ayrışmıyorsa, o durumlara
bağlanan bir karar katmanı da ayrışmayan bir karar üretir — ve bunu ancak
yazdıktan **sonra** anlarız.

Ölçüm önce gelirse, karar katmanı ölçülmüş bir ayrışmaya dayanır.

---

## 5. Kabul edilmiş kısıtlar (değişmedi)

- **Yeni domain yok.** 32.792 satır yeterli.
- **Sinyal üretilmez**, kâr iddiası yok, grid-search yok.
- **2h/4h native kalır** (bar ızgarası değiştirilmez).
- **n < 30 → `INSUFFICIENT`**, çıplak isabet oranı raporlanmaz.
- **Sembol bazlı out-of-sample** (70/30), zamansal OOS 1,44 yıl ile zayıf.
- Alt TF yönü **tersine çevirmez**, sadece onaylar.

---

## 6. Bu turda yapılmayacaklar (açıkça)

| Yapılmayacak | Neden |
|---|---|
| `decision/` paketini yazmak | Ne ölçeceğimiz belli değil (§4) |
| Tüm arşivde ölçüm | 44 saat (§1) |
| 12 durumu üçe indirmek | Önce ayrışma ölçülecek (§3 Faz 2) |
| Yeni gösterge / domain | Yön kısıtı |
| 2h/4h'yi yeniden ızgaralamak | Veri bozulur |

---

## 7. Tek cümlelik yön

> **Önce ölçüm sistemini çalışır ve hızlı hâle getir; karar katmanını ölçümün
> gösterdiği ayrışmaya göre kur; hiçbir domaini kanıtsız emekliye ayırma.**
