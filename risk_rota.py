import heapq
from typing import Any


def saat_normalize(saat: int | str) -> str:
    s = str(saat).strip()
    if "T" in s:
        s = s.split("T", 1)[1]
    if ":" in s:
        parcalar = s.split(":")
        return f"{int(parcalar[0]):02d}:{int(parcalar[1]):02d}"
    return f"{int(s):02d}:00"


def hava_kaydi_getir(hava_veri: Any, ilce: str, saat: int | str) -> dict[str, Any]:
    hedef_saat = saat_normalize(saat)

    if isinstance(hava_veri, list):
        for kayit in hava_veri:
            if kayit.get("ilce") == ilce:
                kayit_saat = saat_normalize(kayit.get("zaman", "00:00"))
                if kayit_saat == hedef_saat:
                    return kayit

    elif isinstance(hava_veri, dict):
        saat_kisa = hedef_saat.split(":", 1)[0]
        kaynak = hava_veri.get("ilceler", hava_veri)
        ilce_veri = kaynak.get(ilce, {})
        if isinstance(ilce_veri, dict):
            for anahtar in (hedef_saat, saat_kisa):
                if anahtar in ilce_veri:
                    return ilce_veri[anahtar]
            if "saatler" in ilce_veri:
                for anahtar in (hedef_saat, saat_kisa):
                    if anahtar in ilce_veri["saatler"]:
                        return ilce_veri["saatler"][anahtar]

    raise KeyError(f"Hava kaydı bulunamadı: ilce={ilce}, saat={hedef_saat}")


def puan_durum_cevir(puan: int) -> str:
    if puan <= 2:
        return "acik"
    if puan <= 4:
        return "riskli"
    return "kapali"


def yol_riski_hesapla(yol: dict[str, Any], hava_kaydi: dict[str, Any]) -> dict[str, Any]:
    puan = 0

    yol_tipi = yol.get("yol_tipi", "asfalt")
    puan += {"asfalt": 0, "stabilize": 1, "toprak": 2}.get(yol_tipi, 0)

    kar = float(hava_kaydi.get("kar_cm", 0))
    if kar >= 50:
        puan += 3
    elif kar >= 30:
        puan += 2
    elif kar >= 10:
        puan += 1

    ruzgar = float(hava_kaydi.get("ruzgar_kmh", 0))
    if ruzgar >= 60:
        puan += 2
    elif ruzgar >= 40:
        puan += 1

    rakim = float(yol.get("maks_rakim_m", yol.get("rakim_m", 0)))
    if rakim >= 1800:
        puan += 1

    sicaklik = float(hava_kaydi.get("sicaklik_c", 0))
    if sicaklik <= -10:
        puan += 1

    durum = puan_durum_cevir(puan)

    manuel = yol.get("manuel_durum")
    if manuel == "kapali":
        durum = "kapali"
    elif manuel == "riskli" and durum == "acik":
        durum = "riskli"

    return {
        "yol_id": yol.get("id"),
        "puan": puan,
        "durum": durum,
    }


def en_yakin_hastane_rotasi(
    kaynak: str,
    arac_tipi: str,
    saat: int | str,
    yerlesimler: list[dict[str, Any]],
    yollar: list[dict[str, Any]],
    hava_veri: Any,
) -> dict[str, Any]:
    hastaneler = {
        y["id"]
        for y in yerlesimler
        if y.get("hastane") is True or y.get("tip") == "hastane"
    }

    if kaynak in hastaneler:
        return {
            "durum": "OK",
            "en_yakin_hastane": kaynak,
            "toplam_maliyet": 0.0,
            "rota": [kaynak],
            "yollar": [],
        }

    risk_haritasi: dict[Any, str] = {}
    for yol in yollar:
        hk = hava_kaydi_getir(hava_veri, yol["hava_bolgesi"], saat)
        res = yol_riski_hesapla(yol, hk)
        risk_haritasi[yol["id"]] = res["durum"]

    komsu: dict[str, list[tuple[str, float, Any]]] = {}
    for yol in yollar:
        durum = risk_haritasi[yol["id"]]
        if durum == "kapali":
            continue
        if arac_tipi == "standart" and durum != "acik":
            continue
        if arac_tipi == "4x4" and durum not in ("acik", "riskli"):
            continue

        uzunluk = float(yol.get("uzunluk_km", yol.get("uzunluk", 1.0)))
        maliyet = uzunluk * 1.5 if durum == "riskli" else uzunluk

        u, v = yol["nereden"], yol["nereye"]
        komsu.setdefault(u, []).append((v, maliyet, yol["id"]))
        if not yol.get("tek_yon", False):
            komsu.setdefault(v, []).append((u, maliyet, yol["id"]))

    mesafe: dict[str, float] = {kaynak: 0.0}
    onceki: dict[str, tuple[str | None, Any]] = {kaynak: (None, None)}
    pq: list[tuple[float, str]] = [(0.0, kaynak)]

    while pq:
        guncel_maliyet, dugum = heapq.heappop(pq)
        if guncel_maliyet > mesafe.get(dugum, float("inf")):
            continue
        if dugum in hastaneler:
            dugum_rotasi: list[str] = []
            yol_rotasi: list[Any] = []
            curr: str | None = dugum
            while curr is not None:
                dugum_rotasi.append(curr)
                prev_node, edge_id = onceki[curr]
                if edge_id is not None:
                    yol_rotasi.append(edge_id)
                curr = prev_node
            dugum_rotasi.reverse()
            yol_rotasi.reverse()
            return {
                "durum": "OK",
                "en_yakin_hastane": dugum,
                "toplam_maliyet": round(guncel_maliyet, 4),
                "rota": dugum_rotasi,
                "yollar": yol_rotasi,
            }

        for komsu_dugum, kenar_maliyet, yol_id in komsu.get(dugum, []):
            yeni_maliyet = guncel_maliyet + kenar_maliyet
            if yeni_maliyet < mesafe.get(komsu_dugum, float("inf")):
                mesafe[komsu_dugum] = yeni_maliyet
                onceki[komsu_dugum] = (dugum, yol_id)
                heapq.heappush(pq, (yeni_maliyet, komsu_dugum))

    return {
        "durum": "ULASİLAMAZ",
        "en_yakin_hastane": None,
        "toplam_maliyet": None,
        "rota": [],
        "yollar": [],
    }