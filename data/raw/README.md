# Ham OHLCV kaynakları (commit edilir)

Sağlayıcıdan **geldiği hâliyle** saklanan dosyalar. Buradaki hiçbir dosya
motorlar tarafından doğrudan okunmaz; `scripts/import_ohlcv.py` bunları
`data/ohlcv/` altındaki kanonik parquet'e çevirir.

Neden ham hâli de tutulur: yukarı akış veriyi revize ederse (split düzeltmesi,
eksik bar tamamlama) yeniden türetebilmek gerekir. Parquet tek başına yetmez,
çünkü dönüşüm kararlarını geri alamazsın.

## Dizinler

| Dizin | İçerik |
|---|---|
| `backfill/` | 177 sembol × {1d, 1h, 2h, 4h}, csv.gz + manifest.json |
| `macro/` | 13 endeks/emtia/FX serisi, csv.gz |
| `bot/` | Formation-Bot JSON (360 saatlik bar, 28 sembol) |

Kaynak planı (`backfill/kaynak_raporu.json`): `1d`+`1h` → Yahoo,
`2h`+`4h` → tvdatafeed (**native**, resample değil).

## Kural

Buraya yeni veri eklenirse **önce** `python scripts/verify_ohlcv.py` çalıştırılır.
Kapı geçmezse commit edilmez: bozuk veri, eksik veriden daha kötüdür.
