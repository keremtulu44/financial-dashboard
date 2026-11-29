# OHLCV arşivi (commit edilir)

Bu dizin **bilinçli olarak** git'e girer. Sebep: bu projedeki tek yeniden
üretilemez varlık geçmiş OHLCV verisidir. Veri kaybolursa her değerlendirme
sonucu tekrarlanamaz hale gelir.

## Kurallar

1. **Saflaştırılmış veri.** Ham sağlayıcı çıktısı değil, `parquet_store` üzerinden
   yazılmış kanonik parquet: `timestamp, open, high, low, close, volume, symbol,
   timeframe, is_closed, is_complete, source`.
2. **Boyut sınırı.** Toplam arşiv ~120 MB'ı geçmemeli. Geçerse repo dışına taşınır
   (repo o an snapshot'lanamaz hale gelir).
3. **Commit öncesi doğrulama.** `python scripts/verify_ohlcv.py` çalıştırılır.
   Şema bozuksa, hacim sıfırsa veya barlar sırasızsa commit edilmez.
4. **Dosya adı.** `SEMBOL__TIMEFRAME.parquet` (bkz. `parquet_store.path_for`).

## Neden `.cache/` değil

`.cache/` yerel ve geçicidir; makine yenilenince silinir. Arşiv kalıcı olmalı.
