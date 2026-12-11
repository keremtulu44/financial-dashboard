# AI Briefing Contract (v1)

Bu belge, `financial_dashboard.ai_briefing` paketinin sözleşmesidir. Paket, deterministik
analiz motorlarının üzerine eklenen **salt-okunur bir yorum katmanıdır**. Analiz motorlarının,
veri hattının veya kanıt kurallarının yerine geçmez.

## 1. Amaç

Gün sonunda (BIST seansı kapanışı sonrası, kullanıcı tetiklediğinde) bir sembol için
`MarketAnalysisWorkspace` çıktısını Türkçe, kaynak işaretli bir brifinge dönüştürmek:

- günün teknik özeti (`summary`),
- yön görüşü (`direction`: `LONG | SHORT | NEUTRAL`) + güven düzeyi (`confidence`: 0-100),
- **işlem planı taslağı** (`trade_plan`: giriş bölgesi, stop, hedef seviyeler, geçersizlik koşulu),
- anahtar riskler (`key_risks`) ve kanıt boşlukları (`evidence_gaps`).

Çıktı bir **görüş**tür, yatırım tavsiyesi değildir; otomatik işlem üretmez veya iletmez.

## 2. Yetki sınırları (değiştirilemez)

1. AI katmanı kanıt sistemine **yazamaz**: motorların snapshot'larını, parquet cache'i,
   konfigürasyonu değiştirmez.
2. AI katmanı **işlem emri üretmez**, aracı kuruma erişmez, portföy değiştirmez.
3. Tek gerçeklik deterministik motorlardır. AI yalnızca `EvidenceRegistry` içindeki
   değerleri kullanabilir; pakette olmayan bir sayıyı üretirse doğrulayıcı onu damgalar.
4. `Ham` ve `Volume` katmanları destekleyici kanıttır; Market Structure yerine geçemez
   (README'deki alan kuralı aynen korunur).

## 3. Bileşenler

| Bileşen | Dosya | Görev |
| --- | --- | --- |
| Digest | `digest.py` | `MarketAnalysisWorkspace` → `BriefingDigest` (JSON payload + `EvidenceRegistry`) |
| Prompt | `prompt.py` | Türkçe sistem+görev promptu (kural seti, kalibrasyon tablosu, yön karar ağacı, biçim örneği) |
| Şablonlar | `templates/*.md` | Brifing türü becerileri: `gunluk_bist`, `risk_kontrolu`, `hafta_sonu` |
| Sağlayıcı | `provider.py` | `LLMProvider` protokolü; OpenAI-uyumlu HTTP; scripted (test) |
| Doğrulayıcı | `validator.py` | Yanıtın kanıt kaydıyla karşılaştırılması, ⚠ bayraklar |
| Günlük | `journal.py` | Cihaz içi kayıt: `storage/ai_briefings/YYYY-MM-DD/SYMBOL.json` |
| Servis | `service.py` | Orkestra: digest → prompt → LLM → doğrulama → günlük |
| Panel | `server.py` | FastAPI/uvicorn; seviye haritası, güven göstergesi, yön geçmişi, dün/bugün farkı |
| CLI | `run.py` | `financial-dashboard-ai-generate` ile toplu gün sonu üretimi |

## 4. Kanıt kimlikleri (Evidence ID)

Her kanıt kaydı benzersiz bir kimlik taşır ve `[K:KIMLIK]` biçiminde atıf edilir:

- `PRESSURE` — MTF baskı/geri kazanım durumu
- `STRUCT/prog-up`, `STRUCT/prog-down` — yapı ilerlemesi
- `STRUCT/evt/{event_uid}` — en güncel dış yapı olayları (BOS/CHoCH)
- `LOC/state`, `LOC/zone/{zone_uid}`, `LOC/conflict/{conflict_uid}` — S/R konumu
- `SUP/lifecycle` — stabil destek yaşam döngüsü
- `VOLAT/{tf}` — volatilite/yön geçişi
- `HAM/{tf}` — Ham destek katmanları (fiyat/momentum/zamanlama/akış)
- `VOL/{tf}`, `VOL/{tf}/link/{i}` — hacim katılımı ve yapı bağlantıları
- `LIQ/{uid}`, `OB/{uid}`, `FVG/{uid}` — hedef kanıtları
- `TGT/price`, `TGT/atr`, `TGT/cluster/{identity}`, `TGT/nearest/{up|down}`, `TGT/confluence/{up|down}`
- `SEM/obj/{identity}`, `SEM/zone/{identity}`, `SEM/conf/{identity}` — anlamsal hedefleme

Kimlikler günlük kayda da gömülür; brifing metni ile kanıt arasında izlenebilirlik sağlanır.

## 4.1 Brifing şablonları (beceriler)

Her brifing türü `src/financial_dashboard/ai_briefing/templates/` altındaki bir Markdown
dosyasıyla tanımlanır ve sistem promptuna ek talimat olarak eklenir:

- `gunluk_bist` (varsayılan): günün yapı hikâyesi, yön görüşü, plan taslağı, yarına bakış
- `risk_kontrolu`: çatışma/likidite riskleri, pozisyon bozma koşulları, kanıt zayıflıkları
- `hafta_sonu`: haftanın hikâyesi, kapanış fotoğrafı, iki senaryolu haftaya bakış

Şablon adı günlük kaydına (`template` alanı) yazılır; CLI'da `--template`, API'de
`template` gövde alanı, panelde açılır liste ile seçilir. Bilinmeyen şablon adı
`ValueError` ile reddedilir.

Prompt kalitesi sözleşmesel beklentidir: sistem promptu en azından güven kalibrasyon
tablosunu (0-20 … 81-100), yön karar yardımını (LONG/SHORT/NEUTRAL koşulları), alan yazım
rehberini ve doğru/yanlış biçim örneğini içermelidir.

## 5. Doğrulama kuralları (validator)

1. Yanıt bir JSON nesnesi olmalı; `summary`, `direction`, `confidence`, `trade_plan`,
   `key_risks`, `evidence_gaps`, `cited_evidence_ids` alanlarını içermeli. Çözümlenemezse
   durum `INVALID_RESPONSE` olur.
2. `direction` yalnızca `LONG/SHORT/NEUTRAL` olabilir; `confidence` 0-100 aralığında.
3. **Atıf kuralı:** `[K:KIMLIK]` ile atıf yapılan her kimlik kayıtta bulunmalı. Bilinmeyen
   kimlik → `bilinmeyen_atıf` bayrağı. Kimlikler iki nokta içerebilir
   (`STRUCT/evt/SEMBOL:1d:EXTERNAL:5`); atıf kalıbı bu biçimleri tanır.
4. **Sayı kuralı:** Anlatı alanlarındaki (özet, notlar, riskler, geçersizlik) her sayısal
   değer kanıt kaydındaki değerlerle (göreli `1e-4` / mutlak `0.01` toleransla) eşleşmeli.
   Kanıt metinlerindeki ".6g" yuvarlamasıyla yazılmış değerler (ör. `170.653` ↔
   `170.6528633`) eşleşmiş sayılır; "1.250" gibi ondalık/binlik belirsiz kalıplarda her iki
   okumadan biri kanıtla eşleşirse kabul edilir. Eşleşmeyen → `kaynaksız_değer` bayrağı
   (kullanıcıya "⚠ kaynaksız" olarak gösterilir).
5. **Atıfsız iddia kuralı:** Sayısal değer taşıyan bir cümlede en az bir geçerli `[K:...]`
   atıfı bulunmalı; yoksa `atıfsız_sayısal_iddia` bayrağı.
6. **Plan seviyesi kuralı:** `trade_plan` içindeki giriş/stop/hedef fiyatları da aynı
   toleransla kanıt değerleriyle eşleşmeli; `plan_seviyesi_kaynaksız` bayrağı.
7. İstisnalar (damgalanmaz): tarih/saat parçaları, zaman dilimi etiketleri (`4h`, `30m`),
   süre ifadeleri ("3 gün"), güven skoru alanına bağlı 0-100 değerleri.
8. Bayraklar sessizce **düşürülmez**: metin korunur, alan/liste düzeyinde ⚠ olarak işaretlenir
   ve durum `FLAGGED` olur.

## 6. Günlük kayıt (journal)

Yol: `storage/ai_briefings/YYYY-MM-DD/SYMBOL.json` (git'e girmez; `storage/*` ignore edilir).

```json
{
  "schema_version": 1,
  "symbol": "THYAO",
  "date": "2026-12-10",
  "generated_at": "2026-12-10T18:05:00+03:00",
  "status": "OK | FLAGGED | INVALID_RESPONSE | PROVIDER_ERROR",
  "provider": {"provider_id": "...", "model": "..."},
  "briefing": { "...doğrulanmış doküman..." },
  "flags": [ {"code": "...", "field": "...", "detail": "...", "sentence": "..."} ],
  "digest": { "...kanıt payload'ı (yeniden üretilebilirlik için)..." },
  "raw_response": "..."
}
```

Panel her günü `YYYY-MM-DD` klasöründen okur; `previous_record` ile **dünle fark**
(yön değişimi, güven farkı) gösterilir. Kayıtlar cihazda kalır; dışarıya gönderilmez.

Panel görsel bileşenleri (hepsi sunucu bağımsız, saf SVG/JS):

- **Fiyat seviye haritası**: giriş bölgesi, stop, hedefler, destek/direnç bölgeleri ve
  hedef kümeleri tek eksende; değerler yalnızca digest/plan verisinden çizilir
- **Güven göstergesi**: 0-100 halka gösterge (kalibrasyon aralıklarına göre renkli)
- **Yön günlükleri şeridi**: son 10 günün yönü (renk) ve güveni (yükseklik)
- **Denetim uyarıları**: ⚠ bayrakları kod türüne göre renklendirilir (`bilinmeyen_atıf`
  ve `geçersiz_json` kırmızı, `kaynaksız_değer` amber)
- **Şablon seçici** ve `GET /api/history/{symbol}` ile çok günlük özet serisi

## 7. Canlı akış (gün sonu)

1. Kullanıcı ~18:00'de (BIST kapanışı sonrası) `financial-dashboard-ai-generate` ile üretimi
   tetikler veya panelden **Üret** düğmesine basar.
2. Servis her sembol için workspace'i **kapalı+eksiksiz mumlarla** çalıştırır (mevcut
   causal disiplin aynen korunur), digest çıkarır, LLM çağrısı yapar, doğrular ve kaydeder.
3. Kullanıcı panelden (`financial-dashboard-ai`, uvicorn) brifingleri tarar, dünle karşılaştırır.

Periyodik otomatik tetikleme bu sözleşmenin dışındadır; istenirse ayrı bir zamanlayıcı ile
aynı servis çağrılabilir.

## 8. LLM sağlayıcı soyutlaması

`LLMProvider.complete(system, user, temperature)` arayüzü sağlayıcıdan bağımsızdır.
Yapılandırma önceliği: **kabuk ortam değişkeni > `.env` dosyası > varsayılan**.
`.env` dosyası `.gitignore` ile repo dışında tutulur; gerçek anahtarlar asla
belgelere/commit'lere yazılmaz.

| Değişken | Anlam | Varsayılan |
| --- | --- | --- |
| `AI_BRIEFING_PROVIDER` | `apiwrapper` \| `openai_compatible` \| `scripted` | `openai_compatible` |
| `AI_BRIEFING_BASE_URL` | Uç nokta kökü (`https://<SUNUCU>/v1`) | — (zorunlu) |
| `AI_BRIEFING_API_KEY` | Bearer anahtar | — (zorunlu) |
| `AI_BRIEFING_MODEL` | Model adı | `apiwrapper` için `fleet` |
| `AI_BRIEFING_MAX_TOKENS` | İstek başına azami çıktı tokenı | `8192` |
| `AI_BRIEFING_SYMBOLS` | Türetim/tarama için varsayılan sembol listesi (virgülle) | BIST-50 çekirdeği |
| `FINANCIAL_DASHBOARD_CACHE` | Parquet cache dizini | `data/cache` |

### 8.1 ApiWrapper eşlemesi

ApiWrapper OpenAI-uyumlu `/chat/completions` şeması konuştuğu için doğrudan
`OpenAICompatibleProvider` ile çalışır. İstek gövdesi sözleşmeye uygundur:
`stream: false`, `model`, `messages` (system+user), isteğe bağlı `max_tokens`
(ortak tavan 8192; NVIDIA modelleri için `AI_BRIEFING_MAX_TOKENS=4096` önerilir).

Önerilen model seçimi:

- `deep` — gün sonu brifingleri (derin analiz, uzun yanıt) — **varsayılan önerimiz**
- `fleet` — genel amaçlı, sağlayıcılar arası yönlendirme
- `fast` — hızlı denemeler ve düşük gecikme
- `vision`, `web` — görsel analiz / arama; mevcut brifing akışının dışında

İstemci davranışı: 429/500/502/503/504 ve ağ hatalarında üstel geri çekilme ile
en fazla 4 deneme (`Retry-After` başlığına saygı gösterilir); 4xx istemci
hatalarında yeniden deneme YAPILMAZ. ApiWrapper'ın kendi sağlayıcı yuvalarına
(Groq/NVIDIA/Cloudflare/Gemini) dağıtım yapması bu katmanı ilgilendirmez.

### 8.2 Token planlama (ApiWrapper kotaları için)

Brifing başına tipik ayak izi: ~3.000-6.000 girdi tokenı (sistem promptu + kanıt
paket) + ~500-1.500 çıktı tokenı. BIST-50 için tek günlük üretim ≈ 50 istek ≈
250.000-350.000 toplam token. Sağlayıcı kotanıza göre:

- Küçük başlayın: `--symbols THYAO,GARAN` ile test edin, sonra listeyi büyütün
- Groq yuvalarının günde ~200.000 token/slot olduğu belirtiliyor; toplam kapasite
  sağlayıcı panellerinden doğrulanmalıdır (birimler token/neuron/kredi farklıdır)
- Yerel koruma sınırları: Groq/Cloudflare 10 istek/dk/yuva, NVIDIA/Gemini 5 istek/dk/yuva;
  seri üretimde istemci zaten yanıta göre doğal ritimde ilerler

## 9. Test zorunlulukları

- Digest: alan yalıtımı (bozuk alan brifingi düşürmez), ID/number kaydı, kırpma limitleri.
- Prompt: kural seti + şema + kanıt JSON eksiksizliği.
- Validator: geçerli yanıt temiz geçer; uydurma sayı/atıf/plan damgalanır; bozuk JSON reddedilir.
- Journal: kayıt/okuma/önceki gün mutlak yolu.
- Servis: scripted sağlayıcıyla uçtan uca kayıt; sağlayıcı hatasında `PROVIDER_ERROR`.
- Server: sağlık ucu, gün listesi, üretim ucu, Türkçe panel.

## 9. Tarama hunisi (scan funnel)

Önerilen gün sonu akışı budur: **AI yalnızca anlamlı sembollere sorulur.**

```bash
financial-dashboard-ai-scan --refresh --top 18 --min-score 45
```

1. **Veri**: `--refresh` ile mumlar tek seferde tazelenir — Yahoo `1d` + tvDatafeed
   `15m` (→ oturum duyarlı `30m/1h/2h/4h/1d` resample). Ağ/ek yoksa tarama mevcut
   parquet cache ile devam eder, durum rapora not edilir.
2. **Domainler**: her sembolde `MarketAnalysisWorkspace` replay'ı + digest çıkarımı.
3. **Süzgeç** (`significance.evaluate_digest`): kural tabanlı, LLM'siz, tekrarlanabilir
   puanlama (0-100). Sinyal tablosu:

   | Sinyal | Koşul | Puan |
   | --- | --- | --- |
   | `taze_yapi` | son 5 günde onaylanmış dış yapı olayı (CHoCH +30 / BOS +25) | 25-30 |
   | `olgun_kirilim` | bos_maturity CONTINUATION/TRANSITION_CONFIRMATION | +10 |
   | `yonlu_baski` | BULLISH/BEARISH_PRESSURE | +15 |
   | `baski_gecisi` | zayıflama/geçiş baskısı (risk odağı) | +8 |
   | `hedef_yakin` | en yakın küme ≤1.5 ATR (+20) / ≤3 ATR (+10) | 10-20 |
   | `aktif_destek` | stabil destek ACTIVE, altında kapanış yok | +10 |
   | `hacim_dogrulama` | STRUCTURE_SUPPORTED bağlantısı | +10 |
   | `hacim_catismasi` | hacim-yapı çatışması (risk odağı) | +8 |
   | `volatilite_gecis` | erken yön geçişi sinyali | +10 |
   | `bolge_catisması` | karşıt bölge çakışması (risk odağı) | +8 |
   | `hedefe_yaklasma` | anlamsal hedefe yaklaşma | +5 |

   An fiyatı yoksa puan 0'dır ve AI çağrısı yapılmaz. Toplam 100'de kapatılır.
4. **Seçim**: `score >= min_score` (varsayılan 45) içinden en yüksek `top_k`
   (varsayılan 15-20 arası; 18) sembol seçilir. Elendi/üst sınır dışı/hata durumları
   raporda açıkça yazılır.
5. **AI**: yalnızca seçilenlere brifing üretilir; prompt'a `scan` bağlamı (puan +
   gerekçeler) eklenir — AI seçim nedenini bilir ama bu bağlam kanıt ÜRETMEZ.
6. **Rapor**: `storage/ai_briefings/YYYY-MM-DD/scan.json` — tüm sembollerin puanları,
   gerekçeleri, seçim durumları ve veri tazeleme notları. Panelde "Tarama Hunisi"
   tablosu olarak gösterilir; `GET /api/scan/{tarih}` ile okunur.

Kotalar için: 50 sembolün tamamına AI çağırmak yerine ~18'e indirmek, günlük token
tüketimini yaklaşık üçte bire düşürür (bkz. §8.2).

## 10. Sürüm

`contract_version = 1`. Kurallardaki değişiklikler bu belgeyle sürümlenir; günlük
kayıtlarındaki `schema_version` ile eşleşmelidir.
