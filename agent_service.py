#!/usr/bin/env python3
"""Doğal dil ajanı. Motorun ürettiği sayıları asla değiştirmez."""
import os, re, json, logging, unicodedata
from pathlib import Path
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logging.basicConfig(level=os.getenv("LOG_LEVEL","INFO"), format="%(asctime)s %(levelname)s agent %(message)s")
log = logging.getLogger("agent")
CORE_URL = os.getenv("CORE_URL", "http://core:8100")
KEY = os.getenv("SERVICE_SHARED_KEY", "local-dev-change-me")
DATA = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent / "data"))
raw = json.load(open(DATA / "yerlesimler.json", encoding="utf-8"))
PLACES = raw.get("merkezler", []) + raw.get("koyler", [])

def norm(s):
    s = unicodedata.normalize("NFKD", str(s).casefold())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("ı","i")

def parse_question(q):
    log.info("step=parse_question")
    hour_match = re.search(r"\b([01]?\d|2[0-3])(?:[:.]([0-5]\d))?\b", q)
    hour = f"{int(hour_match.group(1)):02d}:{(hour_match.group(2) or '00')}" if hour_match else "10:00"
    qn = norm(q)
    matches = [p for p in PLACES if norm(p["ad"]) in qn or norm(p["id"]) in qn]
    if not matches:
        # Birden çok ad içeren soru veya yazım varyasyonu için kelime bazlı eşleşme.
        tokens = [t for t in re.findall(r"[a-z0-9]+", qn) if len(t) > 3]
        matches = [p for p in PLACES if any(t in norm(p["ad"]) for t in tokens)]
    if not matches:
        raise HTTPException(422, "Başlangıç yerleşimi veri kümesinde bulunamadı. Lütfen köy/yerleşim adını veya ID'sini belirtin.")
    source = matches[0]
    vehicle = "4x4" if any(x in qn for x in ("4x4","arazi ambulansi","arazi araci")) else "standart"
    return {"kaynak_id":source["id"],"saat":hour,"arac_tipi":vehicle,"kaynak_ad":source["ad"]}

class Ask(BaseModel):
    soru: str = Field(min_length=8, max_length=2000)

app = FastAPI(title="Kış Kalkanı Doğal Dil Ajanı", version="1.0.0")

@app.get("/health")
def health():
    return {"status":"ok","service":"agent","core_url":CORE_URL}

@app.post("/ask")
async def ask(req: Ask):
    log.info("step=request_received")
    try:
        parsed = parse_question(req.soru)
    except HTTPException:
        log.warning("step=parse_failed")
        raise
    log.info("step=parsed source=%s time=%s vehicle=%s", parsed["kaynak_id"], parsed["saat"], parsed["arac_tipi"])
    headers = {"X-Service-Key": KEY}
    log.info("step=calling_core_tool")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(CORE_URL + "/internal/route", json={k:parsed[k] for k in ("kaynak_id","saat","arac_tipi")}, headers=headers)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as e:
        log.exception("step=core_tool_http_error")
        raise HTTPException(e.response.status_code, e.response.text)
    except Exception:
        log.exception("step=core_tool_unavailable")
        raise HTTPException(503, "Çekirdek servise şu anda ulaşılamıyor.")
    log.info("step=core_result_received status=%s", data["motor"]["durum"])
    motor = data["motor"]
    if motor["durum"] != "OK":
        answer = f"{parsed['kaynak_ad']} çıkışlı ambulans için {parsed['saat']} saatinde erişilebilir bir hastane rotası hesaplanamadı."
        hospital_name = None
    else:
        h = data["hastane"]["ad"]
        answer = f"{parsed['kaynak_ad']} çıkışlı ambulans, {parsed['saat']} saatinde {h} noktasına {motor['toplam_maliyet']} birim maliyetle ulaşır."
        hospital_name = h
    reasons = []
    for r in data["kullanilmayan_riskli_yollar"]:
        cause = ", ".join(r["nedenler"]) if r["nedenler"] else "risk motoru tarafından riskli/kapalı sınıfında"
        reasons.append(f"{r['yol_id']} {r['durum']} (risk skoru {r['puan']}): {cause}.")
    if not reasons: reasons.append("Alternatif yollar arasında rota dışında kalan kapalı veya araç tipine uygun olmayan riskli yol bulunmadı.")
    log.info("step=response_composed")
    return {
        "soru": req.soru, "cevap": answer, "hastane": hospital_name,
        "rota": data["rota_yol_idleri"], "rota_yerlesimleri": data["rota_yerlesimleri"],
        "maliyet": motor["toplam_maliyet"], "gerekce": reasons,
        "yol_riskleri": data["riskler"], "hava_verisi": data["hava_verisi"],
        "hava_kaydi_zamani": data["hava_kaydi_zamani"],
        "hava_kaynagi": data["hava_kaynagi"],
        "not": "Maliyet, risk puanı ve yol durumları çekirdek motor tarafından hesaplanmıştır; ajan bu sayıları üretmez."
    }
