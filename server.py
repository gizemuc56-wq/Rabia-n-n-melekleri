#!/usr/bin/env python3
"""Kış Kalkanı - Modül 1. Sadece Python 3 standart kütüphanesi (http.server + sqlite3)."""
import json, os, re, sqlite3, sys, threading
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "kis_kalkani.db"))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE, "data"))
STATIC = os.path.join(BASE, "static")
DURUMLAR = ("acik", "riskli", "kapali")
lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS yerlesim(
  id TEXT PRIMARY KEY, ad TEXT, ilce TEXT, rakim_m REAL, lat REAL, lon REAL,
  tip TEXT CHECK(tip IN ('merkez','koy')), hastane INTEGER, nufus INTEGER);
CREATE TABLE IF NOT EXISTS yol(
  id TEXT PRIMARY KEY, baslangic TEXT REFERENCES yerlesim(id), bitis TEXT REFERENCES yerlesim(id),
  uzunluk_km REAL, tip TEXT, en_yuksek_rakim_m REAL, hava_bolgesi TEXT,
  durum TEXT CHECK(durum IN ('acik','riskli','kapali')));
CREATE TABLE IF NOT EXISTS durum_gecmisi(
  id INTEGER PRIMARY KEY AUTOINCREMENT, yol_id TEXT REFERENCES yol(id),
  kim TEXT NOT NULL, zaman TEXT NOT NULL, eski TEXT, yeni TEXT, gerekce TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_gecmis_yol ON durum_gecmisi(yol_id);
"""

def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def init():
    with db() as c:
        c.executescript(SCHEMA)

def load_json(name):
    with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
        return json.load(f)

def import_data():
    """JSON dosyalarını içe aktarır (idempotent: yerleşim ve yolları günceller, geçmişe dokunmaz;
    mevcut yolun durumu elle değiştirilmişse korunur)."""
    y = load_json("yerlesimler.json")
    r = load_json("yollar.json")
    if isinstance(y, dict):
        merkezler, koyler = y.get("merkezler", []), y.get("koyler", [])
    else:  # düz liste verilirse hastane alanı olanlar merkez
        merkezler = [x for x in y if "hastane" in x]
        koyler = [x for x in y if "hastane" not in x]
    if isinstance(r, dict):
        r = r.get("yollar", [])
    with lock, db() as c:
        for tip, lst in (("merkez", merkezler), ("koy", koyler)):
            for x in lst:
                c.execute("""INSERT INTO yerlesim(id,ad,ilce,rakim_m,lat,lon,tip,hastane,nufus)
                  VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET ad=excluded.ad,
                  ilce=excluded.ilce,rakim_m=excluded.rakim_m,lat=excluded.lat,lon=excluded.lon,
                  tip=excluded.tip,hastane=excluded.hastane,nufus=excluded.nufus""",
                  (x["id"], x["ad"], x["ilce"], x["rakim_m"], x["lat"], x["lon"], tip,
                   1 if (tip == "merkez" and x.get("hastane", True)) else 0, x.get("nufus")))
        for x in r:
            c.execute("""INSERT INTO yol(id,baslangic,bitis,uzunluk_km,tip,en_yuksek_rakim_m,hava_bolgesi,durum)
              VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET baslangic=excluded.baslangic,
              bitis=excluded.bitis,uzunluk_km=excluded.uzunluk_km,tip=excluded.tip,
              en_yuksek_rakim_m=excluded.en_yuksek_rakim_m,hava_bolgesi=excluded.hava_bolgesi""",
              (x["id"], x["baslangic"], x["bitis"], x["uzunluk_km"], x["tip"],
               x["en_yuksek_rakim_m"], x["hava_bolgesi"], x.get("durum", "acik")))
    return {"yerlesim": len(merkezler) + len(koyler), "yol": len(r)}

class HttpError(Exception):
    def __init__(self, code, msg):
        self.code, self.msg = code, msg

def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]

def q1(qs, k):
    v = qs.get(k)
    return v[0] if v and v[0] != "" else None

# ---- uç noktalar ----
def list_yerlesim(qs, **_):
    where, args = [], []
    for k, col in (("ilce", "ilce"), ("tip", "tip")):
        v = q1(qs, k)
        if v:
            if k == "tip" and v not in ("merkez", "koy"):
                raise HttpError(400, "tip 'merkez' veya 'koy' olmalı")
            where.append(f"{col}=? COLLATE NOCASE"); args.append(v)
    sql = "SELECT * FROM yerlesim" + (" WHERE " + " AND ".join(where) if where else "")
    s = q1(qs, "sirala")
    if s:
        if s not in ("rakim_m", "nufus", "ad"):
            raise HttpError(400, "sirala: rakim_m, nufus veya ad olmalı")
        yon = (q1(qs, "yon") or "asc").lower()
        if yon not in ("asc", "desc"):
            raise HttpError(400, "yon: asc veya desc olmalı")
        sql += f" ORDER BY {s} IS NULL, {s} {yon.upper()}"
    else:
        sql += " ORDER BY id"
    with db() as c:
        return rows(c, sql, args)

def get_yerlesim(qs, id, **_):
    with db() as c:
        y = c.execute("SELECT * FROM yerlesim WHERE id=?", (id,)).fetchone()
        if not y:
            raise HttpError(404, f"Yerleşim bulunamadı: {id}")
        yollar = rows(c, "SELECT * FROM yol WHERE baslangic=? OR bitis=? ORDER BY id", (id, id))
        komsular = []
        for yol in yollar:
            diger = yol["bitis"] if yol["baslangic"] == id else yol["baslangic"]
            k = dict(c.execute("SELECT id,ad,ilce,tip,hastane FROM yerlesim WHERE id=?", (diger,)).fetchone())
            k.update(yol_id=yol["id"], uzunluk_km=yol["uzunluk_km"], yol_durumu=yol["durum"])
            komsular.append(k)
        d = dict(y); d["yollar"] = yollar; d["komsular"] = komsular
        return d

def list_yol(qs, **_):
    where, args = [], []
    durum = q1(qs, "durum")
    if durum:
        if durum not in DURUMLAR:
            raise HttpError(400, f"Geçersiz durum: {durum}. Geçerli: {', '.join(DURUMLAR)}")
        where.append("durum=?"); args.append(durum)
    for k in ("tip", "hava_bolgesi"):
        v = q1(qs, k)
        if v:
            where.append(f"{k}=? COLLATE NOCASE"); args.append(v)
    sql = "SELECT * FROM yol" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id"
    with db() as c:
        return rows(c, sql, args)

def get_yol(qs, id, **_):
    with db() as c:
        y = c.execute("SELECT * FROM yol WHERE id=?", (id,)).fetchone()
        if not y:
            raise HttpError(404, f"Yol bulunamadı: {id}")
        return dict(y)

def set_durum(qs, id, body, **_):
    if not isinstance(body, dict):
        raise HttpError(400, "JSON gövde gerekli")
    yeni, kim, gerekce = body.get("durum"), (body.get("kim") or "").strip(), (body.get("gerekce") or "").strip()
    with lock, db() as c:
        y = c.execute("SELECT * FROM yol WHERE id=?", (id,)).fetchone()
        if not y:
            raise HttpError(404, f"Yol bulunamadı: {id}")
        if yeni not in DURUMLAR:
            raise HttpError(400, f"Geçersiz durum: {yeni!r}. Geçerli: {', '.join(DURUMLAR)}")
        if not kim:
            raise HttpError(400, "'kim' zorunlu")
        if not gerekce:
            raise HttpError(400, "'gerekce' zorunlu")
        eski = y["durum"]
        c.execute("UPDATE yol SET durum=? WHERE id=?", (yeni, id))
        c.execute("INSERT INTO durum_gecmisi(yol_id,kim,zaman,eski,yeni,gerekce) VALUES(?,?,?,?,?,?)",
                  (id, kim, now(), eski, yeni, gerekce))
        return dict(c.execute("SELECT * FROM yol WHERE id=?", (id,)).fetchone())

def yol_gecmis(qs, id, **_):
    with db() as c:
        if not c.execute("SELECT 1 FROM yol WHERE id=?", (id,)).fetchone():
            raise HttpError(404, f"Yol bulunamadı: {id}")
        return rows(c, "SELECT * FROM durum_gecmisi WHERE yol_id=? ORDER BY id DESC", (id,))

def tum_gecmis(qs, **_):
    with db() as c:
        return rows(c, "SELECT * FROM durum_gecmisi ORDER BY id DESC LIMIT 500")

def do_import(qs, body=None, **_):
    try:
        return import_data()
    except FileNotFoundError as e:
        raise HttpError(400, f"Veri dosyası bulunamadı: {e.filename}")

def graph(qs, **_):
    with db() as c:
        return {"yerlesimler": rows(c, "SELECT * FROM yerlesim"), "yollar": rows(c, "SELECT * FROM yol")}

ROUTES = [
    ("GET", r"/api/yerlesimler", list_yerlesim),
    ("GET", r"/api/yerlesimler/([^/]+)", get_yerlesim),
    ("GET", r"/api/yollar", list_yol),
    ("GET", r"/api/yollar/([^/]+)", get_yol),
    ("PUT", r"/api/yollar/([^/]+)/durum", set_durum),
    ("PATCH", r"/api/yollar/([^/]+)/durum", set_durum),
    ("POST", r"/api/yollar/([^/]+)/durum", set_durum),
    ("GET", r"/api/yollar/([^/]+)/gecmis", yol_gecmis),
    ("GET", r"/api/gecmis", tum_gecmis),
    ("GET", r"/api/graf", graph),
    ("POST", r"/api/import", do_import),
]

class H(BaseHTTPRequestHandler):
    def log_message(self, f, *a):
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def handle_any(self):
        u = urlparse(self.path); path = u.path.rstrip("/") or "/"
        qs = parse_qs(u.query)
        if path.startswith("/api"):
            path_known = False
            for m, pat, fn in ROUTES:
                mt = re.fullmatch(pat, path)
                if not mt:
                    continue
                path_known = True
                if m != self.command:
                    continue
                try:
                    body = None
                    if self.command in ("POST", "PUT", "PATCH"):
                        n = int(self.headers.get("Content-Length") or 0)
                        raw = self.rfile.read(n) if n else b""
                        try:
                            body = json.loads(raw.decode() or "null")
                        except ValueError:
                            raise HttpError(400, "Geçersiz JSON")
                    kw = {"id": mt.group(1)} if mt.groups() else {}
                    return self.send_json(200, fn(qs, body=body, **kw) if fn in (set_durum, do_import) else fn(qs, **kw))
                except HttpError as e:
                    return self.send_json(e.code, {"hata": e.msg, "kod": e.code})
                except Exception as e:  # noqa
                    return self.send_json(500, {"hata": str(e), "kod": 500})
            if path_known:
                return self.send_json(405, {"hata": "Yöntem desteklenmiyor", "kod": 405})
            return self.send_json(404, {"hata": "Uç nokta yok", "kod": 404})
        if self.command != "GET":
            return self.send_json(405, {"hata": "Yöntem desteklenmiyor", "kod": 405})
        f = os.path.normpath(os.path.join(STATIC, "index.html" if path == "/" else path.lstrip("/")))
        if not f.startswith(STATIC) or not os.path.isfile(f):
            return self.send_json(404, {"hata": "Bulunamadı", "kod": 404})
        ctype = {"html": "text/html", "js": "text/javascript", "css": "text/css"}.get(f.rsplit(".", 1)[-1], "application/octet-stream")
        b = open(f, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    do_GET = do_POST = do_PUT = do_PATCH = handle_any

if __name__ == "__main__":
    init()
    with db() as c:
        empty = c.execute("SELECT COUNT(*) FROM yerlesim").fetchone()[0] == 0
    if empty or "--import" in sys.argv:
        try:
            print("İçe aktarıldı:", import_data())
        except FileNotFoundError as e:
            print("UYARI: veri dosyası yok:", e.filename, "- data/ klasörüne koyup --import ile çalıştırın")
    port = int(os.environ.get("PORT", 8000))
    print(f"http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
