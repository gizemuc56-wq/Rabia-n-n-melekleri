import json
from pathlib import Path
from risk_rota import en_yakin_hastane_rotasi, hava_kaydi_getir, yol_riski_hesapla

KLASOR = Path(__file__).parent
HAVA_DOSYASI = KLASOR / "hava.json"


def _hava_yukle():
    with open(HAVA_DOSYASI, encoding="utf-8") as f:
        return json.load(f)


def test_risk_gercek_hava_kaydi_ve_skor():
    hava_veri = _hava_yukle()
    hk = hava_kaydi_getir(hava_veri, "Merkez", "07:00")
    yol = {"id": "Y01", "hava_bolgesi": "Merkez", "yol_tipi": "asfalt", "maks_rakim_m": 1500}
    sonuc = yol_riski_hesapla(yol, hk)
    assert sonuc["puan"] == 1
    assert sonuc["durum"] == "acik"


def test_risk_manuel_kapali_ezmesi():
    yol = {
        "id": "Y02",
        "hava_bolgesi": "Merkez",
        "yol_tipi": "asfalt",
        "maks_rakim_m": 1400,
        "manuel_durum": "kapali",
    }
    hava = {"kar_cm": 0, "ruzgar_kmh": 5, "sicaklik_c": 2}
    sonuc = yol_riski_hesapla(yol, hava)
    assert sonuc["durum"] == "kapali"


def test_risk_manuel_riskli_en_az_riskli():
    yol = {
        "id": "Y03",
        "hava_bolgesi": "Tatvan",
        "yol_tipi": "asfalt",
        "maks_rakim_m": 1200,
        "manuel_durum": "riskli",
    }
    hava = {"kar_cm": 0, "ruzgar_kmh": 10, "sicaklik_c": 0}
    sonuc = yol_riski_hesapla(yol, hava)
    assert sonuc["durum"] == "riskli"


def test_rota_4x4_ve_standart_farki():
    hava_veri = _hava_yukle()
    yerlesimler = [
        {"id": "K06", "hastane": False},
        {"id": "N1", "hastane": False},
        {"id": "MUT", "hastane": True},
    ]
    yollar = [
        {"id": "Y18", "nereden": "K06", "nereye": "N1", "uzunluk_km": 6, "hava_bolgesi": "Mutki", "yol_tipi": "asfalt", "maks_rakim_m": 1850},
        {"id": "Y17", "nereden": "N1", "nereye": "MUT", "uzunluk_km": 8, "hava_bolgesi": "Mutki", "yol_tipi": "asfalt", "maks_rakim_m": 1500},
    ]
    res_4x4 = en_yakin_hastane_rotasi("K06", "4x4", "07:00", yerlesimler, yollar, hava_veri)
    assert res_4x4["durum"] == "OK"
    assert res_4x4["en_yakin_hastane"] == "MUT"

    res_std = en_yakin_hastane_rotasi("K06", "standart", "07:00", yerlesimler, yollar, hava_veri)
    assert res_std["durum"] == "ULASİLAMAZ"


def test_rota_ulasilamaz():
    hava_veri = _hava_yukle()
    yerlesimler = [{"id": "K09", "hastane": False}, {"id": "TAT", "hastane": True}]
    yollar = [
        {"id": "Y21", "nereden": "K09", "nereye": "TAT", "uzunluk_km": 9, "hava_bolgesi": "Mutki", "yol_tipi": "toprak", "maks_rakim_m": 2100}
    ]
    res = en_yakin_hastane_rotasi("K09", "4x4", "02:00", yerlesimler, yollar, hava_veri)
    assert res["durum"] == "ULASİLAMAZ"