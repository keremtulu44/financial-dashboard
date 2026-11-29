# Kanonik OHLCV arşivi (commit edilir)

Bu dizin **bilinçli olarak** git'e girer. Sebep: geçmiş OHLCV verisi bu projedeki
tek yeniden üretilemez varlıktır. Kaybolursa her değerlendirme sonucu
tekrarlanamaz hale gelir.

## Ne var

`SEMBOL__TIMEFRAME.parquet` — `parquet_store` ile yazılmış kanonik parquet
(11 kolon: `timestamp, open, high, low, close, volume, symbol, timeframe,
is_closed, is_complete, source`).

`_instruments.json` — sembol → `equity` / `macro` sınıflandırması.
`import_ohlcv.py` tarafından **arşiv düzeninden türetilir**, elle yazılmaz.
Endekslerin (XU100, XU30) hacmi yoktur; bu bir bozukluk değildir, ve doğrulama
kapısı bunu bilmek zorundadır — yoksa "hacim ekle" baskısı veri uydurmaya yol açar.

`_import_report.json` — dönüşümün kanıtı: kaç dosya, kaç satır, ne başarısız.

## Kurallar

1. **Ham veri burada değil.** Kaynak csv.gz/json dosyaları `data/raw/` altında
   saklanır. İki ağaç, iki iş: `raw` = sağlayıcının verdiği hâliyle, `ohlcv` =
   motorların okuduğu tek biçim.
2. **Dönüşüm tek yönlü ve tekrarlanabilir.** `python scripts/import_ohlcv.py`
   aynı girdiden aynı çıktıyı verir (ölçüldü: aynı SHA-256).
3. **Yeniden ızgara yok.** 2h/4h barları tvdatafeed'den **native** geldi.
   BIST seansına (10:00) taşımak, kaynakta hiç var olmamış zaman damgaları
   uydurur. Hizalama kararı tüketiciye aittir; dönüşüm tek bir değeri değiştirmez.
4. **Commit öncesi kapı.** `python scripts/verify_ohlcv.py --strict`.
   CI'da zorunlu.
5. **Bütçe.** `data/ohlcv` + `data/raw` toplamı 110 MB'ı geçmemeli.
   Mevcut: ~58 MB (37,4 parquet + 20,8 raw).

## Bilinen ve kabul edilmiş

- **1h 09:30 barı**: açılış müzayedesi, hacim 0. Dosyaların %98'inde bar hacminin
  ~%11'i. Seans filtresi uygulandığında bu oran %0'a iner (ölçüldü).
- **TF kapsamları farklı**: 1d 2024-10'dan, 1h 2025-06'dan. Dört TF kesişimi
  **1,44 yıl** (2025-06-11 → 2026-11-19).
- **Bar damgası bar başlangıcı**: 1h 09:30, 2h 09:30/11:30/..., 4h 09:30/13:30/...
  Seans 10:00'da açıldığı için gün içi bar sayısı 9/5/3 (seans matematiği 8/4/2
  bekler). Bu **açık** ve bilinçli: hizalama kararı henüz verilmedi.

## Neden `.cache/` değil

`.cache/` yerel ve geçicidir; makine yenilenince silinir. Arşiv kalıcı olmalı.
