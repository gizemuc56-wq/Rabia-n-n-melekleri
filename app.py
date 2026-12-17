
import json
from pathlib import Path
from typing import Any
from flask import Flask, jsonify, render_template, request
from risk_rota import en_yakin_hastane_rotasi, hava_kaydi_getir, saat_normalize, yol_riski_hesapla

app = Flask(__name__)
KLASOR = Path(__file__).parent

ILCELER = ["Merkez", "Tatvan", "Ahlat", "Adilcevaz", "Hizan", "Mutki", "Güroymak"]

YERLESIMLER: list[dict[str, Any]] = [
    {"id": "K01", "ad": "K01 Köyü", "ilce": "Merkez", "hastane": False, "lat": 38.3936, "lon": 42.1232},
    {"id": "K06", "ad": "K06 Köyü", "ilce": "Mutki", "hastane": False, "lat": 38.1650, "lon": 41.9180},
    {"id": "K09", "ad": "K09 Köyü", "ilce": "Tatvan", "hastane": False, "lat": 38.4920, "lon": 42.2680},
    {"id": "N1", "ad": "Ara Kavşak N1", "ilce": "Mutki", "hastane": False, "lat": 38.2520, "lon": 41.9850},
    {"id": "MUT", "ad": "Mutki Devlet Hastanesi", "ilce": "Mutki", "hastane": True, "lat": 38.1815, "lon": 41.9380},
    {"id": "TAT", "ad": "Tatvan Devlet Hastanesi", "ilce": "Tatvan", "hastane": True, "lat": 38.5015, "lon": 42.2835},
    {"id": "MRK", "ad": "Bitlis Devlet Hastanesi", "ilce": "Merkez", "hastane": True, "lat": 38.3845, "lon": 42.1085},
]

YOLLAR: list[dict[str, Any]] = [
    {"id": "Y01", "nereden": "K01", "nereye": "MRK", "uzunluk_km": 12.0, "hava_bolgesi": "Merkez", "yol_tipi": "asfalt", "maks_rakim_m": 1500, "manuel_durum": None},
    {"id": "Y09", "nereden": "K09", "nereye": "MRK", "uzunluk_km": 18.0, "hava_bolgesi": "Tatvan", "yol_tipi": "stabilize", "maks_rakim_m": 1850, "manuel_durum": None},
    {"id": "Y14", "nereden": "N1", "nereye": "MRK", "uzunluk_km": 14.0, "hava_bolgesi": "Merkez", "yol_tipi": "asfalt", "maks_rakim_m": 1850, "manuel_durum": None},
    {"id": "Y17", "nereden": "N1", "nereye": "MUT", "uzunluk_km": 8.0, "hava_bolgesi": "Mutki", "yol_tipi": "asfalt", "maks_rakim_m": 1500, "manuel_durum": None},
    {"id": "Y18", "nereden": "K06", "nereye": "N1", "uzunluk_km": 9.0, "hava_bolgesi": "Mutki", "yol_tipi": "asfalt", "maks_rakim_m": 1850, "manuel_durum": None},
    {"id": "Y21", "nereden": "K09", "nereye": "TAT", "uzunluk_km": 9.0, "hava_bolgesi": "Tatvan", "yol_tipi": "asfalt", "maks_rakim_m": 1650, "manuel_durum": None},
    {"id": "Y26", "nereden": "K06", "nereye": "TAT", "uzunluk_km": 22.0, "hava_bolgesi": "Merkez", "yol_tipi": "stabilize", "maks_rakim_m": 1820, "manuel_durum": None},
    {"id": "Y29", "nereden": "K09", "nereye": "MUT", "uzunluk_km": 25.0, "hava_bolgesi": "Merkez", "yol_tipi": "toprak", "maks_rakim_m": 1950, "manuel_durum": None},
]


def hava_yukle() -> list[dict[str, Any]]:
    for aday in (KLASOR / "hava.json", KLASOR / "data" / "hava.json"):
        if aday.exists():
            with open(aday, encoding="utf-8") as f:
                return json.load(f)
    return []


def tum_riskleri_hesapla(saat: str, hava_veri: Any) -> list[dict[str, Any]]:
    yer_map = {y["id"]: y for y in YERLESIMLER}
    sonuclar: list[dict[str, Any]] = []
    for yol in YOLLAR:
        hk = hava_kaydi_getir(hava_veri, yol["hava_bolgesi"], saat)
        risk = yol_riski_hesapla(yol, hk)
        a = yer_map.get(yol["nereden"])
        b = yer_map.get(yol["nereye"])
        koordinatlar = [[a["lat"], a["lon"]], [b["lat"], b["lon"]]] if a and b else []
        sonuclar.append({
            **yol,
            "puan": risk["puan"],
            "durum": risk["durum"],
            "koordinatlar": koordinatlar,
            "hava": {
                "kar_cm": hk.get("kar_cm"),
                "ruzgar_kmh": hk.get("ruzgar_kmh"),
                "sicaklik_c": hk.get("sicaklik_c"),
            },
        })
    return sonuclar


@app.route("/")
def ana_sayfa():
    return render_template("index.html")


@app.route("/hava")
def hava_endpoint():
    ilce = request.args.get("ilce", "Merkez")
    saat = request.args.get("saat", "07")
    hava_veri = hava_yukle()
    try:
        kayit = hava_kaydi_getir(hava_veri, ilce, saat)
        return jsonify({"senaryo_gunu": "2027-01-15", "kayit": kayit})
    except KeyError as exc:
        return jsonify({"hata": str(exc)}), 404


@app.route("/api/ozet")
def ozet_endpoint():
    saat = saat_normalize(request.args.get("saat", "07"))
    hava_veri = hava_yukle()
    yol_riskleri = tum_riskleri_hesapla(saat, hava_veri)

    ilce_havalari: list[dict[str, Any]] = []
    for ilce in ILCELER:
        try:
            hk = hava_kaydi_getir(hava_veri, ilce, saat)
            ilce_havalari.append({
                "ilce": ilce,
                "kar_cm": hk.get("kar_cm"),
                "ruzgar_kmh": hk.get("ruzgar_kmh"),
                "sicaklik_c": hk.get("sicaklik_c"),
            })
        except KeyError:
            continue

    en_kritik_saat = "00:00"
    en_yuksek_kapali = -1
    for s in range(24):
        s_str = f"{s:02d}:00"
        kapali_sayisi = sum(1 for r in tum_riskleri_hesapla(s_str, hava_veri) if r["durum"] == "kapali")
        if kapali_sayisi > en_yuksek_kapali:
            en_yuksek_kapali = kapali_sayisi
            en_kritik_saat = s_str

    return jsonify({
        "saat": saat,
        "yerlesimler": YERLESIMLER,
        "ilceler": ilce_havalari,
        "yollar": yol_riskleri,
        "en_kritik_saat": en_kritik_saat,
        "kritik_kapali_yol_sayisi": en_yuksek_kapali,
    })


@app.route("/api/rota")
def rota_endpoint():
    kaynak = request.args.get("kaynak", "K06")
    arac = request.args.get("arac", "4x4")
    saat = saat_normalize(request.args.get("saat", "07"))
    hava_veri = hava_yukle()
    sonuc = en_yakin_hastane_rotasi(kaynak, arac, saat, YERLESIMLER, YOLLAR, hava_veri)
    yer_map = {y["id"]: y for y in YERLESIMLER}
    rota_noktalari = []
    if sonuc.get("durum") == "OK":
        for nokta_id in sonuc.get("rota", []):
            y = yer_map.get(nokta_id)
            if y:
                rota_noktalari.append([y["lat"], y["lon"]])
    return jsonify({**sonuc, "rota_noktalari": rota_noktalari})


@app.route("/api/manuel", methods=["POST"])
def manuel_endpoint():
    veri = request.get_json(force=True)
    yol_id = veri.get("yol_id")
    manuel_durum = veri.get("manuel_durum")
    if manuel_durum in ("", "otomatik", "none", None):
        manuel_durum = None

    for yol in YOLLAR:
        if yol["id"] == yol_id:
            yol["manuel_durum"] = manuel_durum
            return jsonify({"ok": True, "yol_id": yol_id, "manuel_durum": manuel_durum})

    return jsonify({"ok": False, "hata": "Yol bulunamadı"}), 404


@app.route("/api/grafik")
def grafik_endpoint():
    ilce = request.args.get("ilce", "Merkez")
    hava_veri = hava_yukle()
    saatler, karlar, ruzgarlar, sicakliklar = [], [], [], []
    for s in range(24):
        s_str = f"{s:02d}:00"
        hk = hava_kaydi_getir(hava_veri, ilce, s_str)
        saatler.append(s_str)
        karlar.append(hk.get("kar_cm", 0))
        ruzgarlar.append(hk.get("ruzgar_kmh", 0))
        sicakliklar.append(hk.get("sicaklik_c", 0))
    return jsonify({
        "ilce": ilce,
        "saatler": saatler,
        "kar_cm": karlar,
        "ruzgar_kmh": ruzgarlar,
        "sicaklik_c": sicakliklar,
    })


if __name__ == "__main__":
    app.run(debug=True, port=5000)