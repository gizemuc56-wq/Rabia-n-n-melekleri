# Kış Kalkanı — Modül 1 (Temel Sistem)

Bitlis köy/yol verisini veritabanına alan, yol durumunu geçmişle yöneten REST API + web arayüzü.
**Bağımlılık yok:** yalnızca Python 3.8+ (standart kütüphane: `http.server`, `sqlite3`). `pip install` / `npm install` gerekmez.

## Kurulum ve çalıştırma
```bash
# 1) yerlesimler.json ve yollar.json dosyalarını data/ klasörüne koyun
python3 server.py            # ilk çalıştırmada JSON'ları SQLite'a (kis_kalkani.db) aktarır
# tarayıcı: http://localhost:8000
python3 server.py --import   # verileri yeniden içe aktar (yol durumları ve geçmiş korunur)
PORT=9000 python3 server.py  # farklı port
```
Veritabanı dosyası kalıcıdır; yeniden başlatmada veri kaybolmaz.

## Arayüz
Harita (Leaflet + Esri uydu görüntüsü, sokak haritası seçeneği; yollar yeşil/turuncu/kırmızı; tıklayınca detay ve durum değiştirme). Harita karoları internetten gelir, internet bağlantısı gerekir,
Yerleşimler (ilçe/tip filtresi, rakım/nüfus sıralama), Yollar (durum/tip/hava bölgesi filtresi), Geçmiş.

## API
| Yöntem | Uç nokta | Açıklama |
|---|---|---|
| GET | `/api/yerlesimler?ilce=&tip=merkez\|koy&sirala=rakim_m\|nufus\|ad&yon=asc\|desc` | liste |
| GET | `/api/yerlesimler/{id}` | detay + bağlı yollar + komşular |
| GET | `/api/yollar?durum=&tip=&hava_bolgesi=` | liste |
| GET | `/api/yollar/{id}` | detay |
| PUT/PATCH/POST | `/api/yollar/{id}/durum` | gövde: `{"durum":"kapali","kim":"ad","gerekce":"..."}` |
| GET | `/api/yollar/{id}/gecmis`, `/api/gecmis` | durum değişiklik geçmişi |
| GET | `/api/graf` | tüm yerleşim + yol |
| POST | `/api/import` | JSON'ları yeniden içe aktar |

Hatalar `{"hata": "...", "kod": N}`: olmayan yol/yerleşim → **404**, geçersiz durum (`acik|riskli|kapali` dışı), eksik `kim`/`gerekce`, geçersiz filtre/JSON → **400**.
