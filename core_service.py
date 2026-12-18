#!/usr/bin/env python3
"""Kış Kalkanı çekirdek API: veri, risk ve rota hesabı. Tüm sayısal sonuçlar bu servisten gelir."""
import json, os, re, unicodedata, logging
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from risk_rota import en_yakin_hastane_rotasi, yol_riski_hesapla, hava_kaydi_getir

logging.basicConfig(level=os.getenv("LOG_LEVEL","INFO"), format="%(asctime)s %(levelname)s core %(message)s")
log = logging.getLogger("core")
BASE = Path(__file__).resolve().parent
DATA = Path(os.getenv("DATA_DIR", BASE / "data"))
KEY = os.getenv("SERVICE_SHARED_KEY", "local-dev-change-me")

def read_json(name):
    with open(DATA / name, encoding="utf-8") as f: return json.load(f)

raw_y = read_json("yerlesimler.json")
PLACES = raw_y.get("merkezler", []) + raw_y.get("koyler", [])
RAW_ROADS = read_json("yollar.json")
WEATHER = read_json("hava_son_bilinen.json")

def norm(s):
    s = unicodedata.normalize("NFKD", str(s).casefold())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("ı","i")

def place_by_id(pid):
    return next((p for p in PLACES if p["id"] == pid), None)

def weather_for(district, hour):
    all_data = WEATHER.get("ilceler", {})
    records = all_data.get(district) or all_data.get("Merkez")
    if not records: raise ValueError("Son bilinen hava verisi bulunamadı: " + district)
    exact = records.get(hour)
    if exact: return exact, "son_bilinen"
    # En yakın saat kaydı, veri kaynağının saat damgası açıkça korunur.
    keys = sorted(records)
    chosen = min(keys, key=lambda x: abs(int(x[:2]) - int(hour[:2])))
    return records[chosen], "son_bilinen"

def weather_payload(hour):
    districts = {}
    for p in PLACES:
        d = p["ilce"]
        if d not in districts:
            rec, _ = weather_for(d, hour)
            districts[d] = {hour: rec}
    return {"ilceler": districts}

def road_model(r):
    return {
        "id": r["id"], "nereden": r["baslangic"], "nereye": r["bitis"],
        "uzunluk_km": r["uzunluk_km"], "yol_tipi": r["tip"],
        "maks_rakim_m": r["en_yuksek_rakim_m"], "hava_bolgesi": r["hava_bolgesi"],
        "manuel_durum": r.get("durum")
    }

def risk_detail(r, hour):
    hk, _ = weather_for(r["hava_bolgesi"], hour)
    model = road_model(r)
    result = yol_riski_hesapla(model, hk)
    factors = []
    if model["yol_tipi"] == "toprak": factors.append("toprak yol (+2)")
    elif model["yol_tipi"] == "stabilize": factors.append("stabilize yol (+1)")
    snow = float(hk.get("kar_cm", 0)); wind = float(hk.get("ruzgar_kmh", 0))
    temp = float(hk.get("sicaklik_c", 0)); elev = float(model["maks_rakim_m"])
    if snow >= 50: factors.append("kar 50 cm veya fazla (+3)")
    elif snow >= 30: factors.append("kar 30–49 cm (+2)")
    elif snow >= 10: factors.append("kar 10–29 cm (+1)")
    if wind >= 60: factors.append("rüzgâr 60 km/sa veya fazla (+2)")
    elif wind >= 40: factors.append("rüzgâr 40–59 km/sa (+1)")
    if elev >= 1800: factors.append("1800 m üzeri rakım (+1)")
    if temp <= -10: factors.append("sıcaklık -10°C veya düşük (+1)")
    if r.get("durum") == "kapali": factors.append("operatör tarafından manuel kapalı")
    elif r.get("durum") == "riskli": factors.append("operatör tarafından manuel riskli")
    return {"yol_id": r["id"], "puan": result["puan"], "durum": result["durum"], "nedenler": factors, "hava": hk}

app = FastAPI(title="Kış Kalkanı Çekirdek Servis", version="1.0.0")

class RouteRequest(BaseModel):
    kaynak_id: str
    saat: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    arac_tipi: str = "standart"

def authorize(key):
    if key != KEY: raise HTTPException(401, "Geçersiz servis anahtarı")

@app.get("/health")
def health():
    return {"status":"ok", "service":"core", "places":len(PLACES), "roads":len(RAW_ROADS)}

@app.get("/internal/places")
def places(x_service_key: str = Header(default="")):
    authorize(x_service_key)
    return [{"id":p["id"],"ad":p["ad"],"ilce":p["ilce"]} for p in PLACES]

@app.post("/internal/route")
def route(req: RouteRequest, x_service_key: str = Header(default="")):
    authorize(x_service_key)
    source = place_by_id(req.kaynak_id)
    if not source: raise HTTPException(404, "Kaynak yerleşim bulunamadı")
    roads = [road_model(r) for r in RAW_ROADS]
    weather = weather_payload(req.saat)
    try:
        result = en_yakin_hastane_rotasi(req.kaynak_id, req.arac_tipi, req.saat, PLACES, roads, weather)
        risks = [risk_detail(r, req.saat) for r in RAW_ROADS]
    except Exception as exc:
        log.exception("route_calculation_failed")
        raise HTTPException(503, "Risk/rota hesabı yapılamadı: " + str(exc))
    names = {p["id"]:p["ad"] for p in PLACES}
    hospital = place_by_id(result.get("en_yakin_hastane")) if result.get("en_yakin_hastane") else None
    route_ids = set(result.get("yollar", []))
    excluded = [x for x in risks if x["yol_id"] not in route_ids and (x["durum"] == "kapali" or (req.arac_tipi == "standart" and x["durum"] == "riskli"))]
    log.info("route_calculated source=%s hour=%s vehicle=%s status=%s cost=%s", req.kaynak_id, req.saat, req.arac_tipi, result["durum"], result["toplam_maliyet"])
    return {
        "motor": result, "kaynak": {"id":source["id"],"ad":source["ad"]},
        "hastane": ({"id":hospital["id"],"ad":hospital["ad"]} if hospital else None),
        "rota_yol_idleri": result.get("yollar", []),
        "rota_yerlesimleri": [{"id":i,"ad":names.get(i,i)} for i in result.get("rota",[])],
        "riskler": risks, "kullanilmayan_riskli_yollar": excluded,
        "hava_verisi": "son_bilinen", "hava_kaydi_zamani": WEATHER.get("kayit_zamani"),
        "hava_kaynagi": WEATHER.get("kaynak", "bilinmiyor")
    }
