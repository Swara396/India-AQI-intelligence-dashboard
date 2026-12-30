#!/usr/bin/env python3
"""India AQI dashboard: local, key-safe adapter for the XKDR India Air Quality API."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json, os, re

ROOT = Path(__file__).resolve().parent
BASE = "https://airquality.xkdr.org"
IST = timezone(timedelta(hours=5, minutes=30))
PARAMETERS = ["PM2.5", "PM10", "NO2", "SO2", "Ozone", "CO", "NH3"]

# CPCB National AQI concentration breakpoints. This is used only to derive an
# explicitly labelled indicative index; XKDR's API supplies pollutant readings,
# not an official CPCB AQI series.
BREAKPOINTS = {
    "PM2.5": [(0,30,0,50),(31,60,51,100),(61,90,101,200),(91,120,201,300),(121,250,301,400),(251,500,401,500)],
    "PM10": [(0,50,0,50),(51,100,51,100),(101,250,101,200),(251,350,201,300),(351,430,301,400),(431,600,401,500)],
    "NO2": [(0,40,0,50),(41,80,51,100),(81,180,101,200),(181,280,201,300),(281,400,301,400),(401,1000,401,500)],
    "SO2": [(0,40,0,50),(41,80,51,100),(81,380,101,200),(381,800,201,300),(801,1600,301,400),(1601,2000,401,500)],
    "Ozone": [(0,50,0,50),(51,100,51,100),(101,168,101,200),(169,208,201,300),(209,748,301,400),(749,1000,401,500)],
    "CO": [(0,1,0,50),(1.1,2,51,100),(2.1,10,101,200),(10.1,17,201,300),(17.1,34,301,400),(34.1,50,401,500)],
    "NH3": [(0,200,0,50),(201,400,51,100),(401,800,101,200),(801,1200,201,300),(1201,1800,301,400),(1801,2400,401,500)],
}


def read_env():
    values = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def api_key():
    return os.environ.get("AQI_API_KEY") or read_env().get("AQI_API_KEY")


def xkdr_get(path, params=None, timeout=90):
    key = api_key()
    if not key:
        raise RuntimeError("XKDR API key missing. Add AQI_API_KEY=your_key to .env and restart the server.")
    query = urlencode(params or [], doseq=True) if isinstance(params, list) else urlencode(params or {}, doseq=True)
    req = Request(BASE + path + ("?" + query if query else ""), headers={
        "Authorization": "Bearer " + key, "Accept": "application/json",
        "User-Agent": "India-AQI-Intelligence-Dashboard/2.0"
    })
    try:
        with urlopen(req, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"XKDR API returned HTTP {exc.code}: {detail[:1200]}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not reach XKDR API: {exc}") from exc


def rows_of(payload):
    if isinstance(payload, list): return payload
    if isinstance(payload, dict):
        for key in ("data", "records", "results", "measurements", "items", "stations"):
            if isinstance(payload.get(key), list): return payload[key]
    return []


def parse_dt(value):
    if not value: return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)
    except (ValueError, TypeError): return None


def as_float(v):
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else None
    except (ValueError, TypeError): return None


def sub_index(parameter, value):
    if value is None: return None
    for lo, hi, ilo, ihi in BREAKPOINTS.get(parameter, []):
        if lo <= value <= hi:
            return round((ihi-ilo)/(hi-lo)*(value-lo)+ilo)
    return None


def station_catalog():
    payload = xkdr_get("/v1/stations", [("source", "cpcb_caaqm"), ("format", "json")])
    stations = rows_of(payload)
    result = {}
    for s in stations:
        sid = str(s.get("station_id") or s.get("id") or "")
        if sid: result[sid] = s
    return result


def station_summary(sid, rows, meta):
    # Keep the latest available period independently for each pollutant. AQI is
    # estimated only from a single shared date and adequate daily sample counts.
    latest = {}
    for r in rows:
        p = r.get("parameter_name") or r.get("parameter")
        if p not in PARAMETERS: continue
        stamp = parse_dt(r.get("period_start") or r.get("collected_at") or r.get("timestamp"))
        value = as_float(r.get("mean", r.get("value")))
        if not stamp or value is None: continue
        try: count = int(r.get("n") or 0)
        except (ValueError, TypeError): count = 0
        if p not in latest or stamp > latest[p][0]: latest[p] = (stamp, value, count)
    if not latest: return None
    newest_date = max(v[0].date() for v in latest.values())
    same_day = {p:v for p,v in latest.items() if v[0].date() == newest_date}
    indices = {}
    for p, (_, value, count) in same_day.items():
        minimum = 16 if p in ("PM2.5", "PM10", "NO2", "SO2", "NH3") else 6
        if count >= minimum:
            idx = sub_index(p, value)
            if idx is not None: indices[p] = idx
    enough = len(indices) >= 3 and ("PM2.5" in indices or "PM10" in indices)
    aq = max(indices.values()) if enough else None
    dominant = max(indices, key=indices.get) if enough else None
    station = meta or {}
    stamps = [v[0] for v in latest.values()]
    most_recent = max(stamps)
    return {
        "station_id": sid,
        "station_name": station.get("station_name") or station.get("name") or sid,
        "city": station.get("city_name") or station.get("city") or "Unknown",
        "state": station.get("state_name") or station.get("state") or "—",
        "latitude": station.get("latitude"), "longitude": station.get("longitude"),
        "aqi_estimated": True, "aqi": aq, "dominant_pollutant": dominant,
        "pollutants": {p: {"value":v[1], "timestamp":v[0].isoformat(timespec="minutes"), "n":v[2]} for p,v in latest.items()},
        "pm25": latest.get("PM2.5", (None,None,None))[1],
        "pm10": latest.get("PM10", (None,None,None))[1],
        "no2": latest.get("NO2", (None,None,None))[1],
        "so2": latest.get("SO2", (None,None,None))[1],
        "o3": latest.get("Ozone", (None,None,None))[1],
        "co": latest.get("CO", (None,None,None))[1],
        "nh3": latest.get("NH3", (None,None,None))[1],
        "last_updated": most_recent.isoformat(timespec="minutes"),
        "source": "XKDR / CPCB CAAQM", "sample_counts": {p:v[2] for p,v in latest.items()}
    }


def measurement_params(start, end, agg, city=None, state=None, station=None, parameter=None):
    params = [("start", start), ("end", end), ("agg", agg), ("format", "json")]
    if city: params.append(("city", city))
    if state: params.append(("state", state))
    if station: params.append(("station", station))
    if parameter:
        for p in (parameter if isinstance(parameter, list) else [parameter]): params.append(("parameter", p))
    else:
        for p in PARAMETERS: params.append(("parameter", p))
    return params


class Handler(SimpleHTTPRequestHandler):
    def send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path); path = u.path; a = parse_qs(u.query)
        if not path.startswith("/api/"): return super().do_GET()
        try:
            if path == "/api/status":
                meta = xkdr_get("/v1/meta")
                return self.send_json(200, {"ok":True,"provider":"XKDR India Air Quality Database","meta":meta})
            if path == "/api/locations":
                q = a.get("q", [""])[0].strip().casefold()
                catalog = station_catalog()
                cities = {}
                matches = []
                for sid, s in catalog.items():
                    city = s.get("city_name") or s.get("city") or ""
                    state = s.get("state_name") or s.get("state") or ""
                    name = s.get("station_name") or s.get("name") or sid
                    if city: cities[(city, state)] = True
                    if q and (q in city.casefold() or q in name.casefold() or q in state.casefold()):
                        matches.append({"station_id":sid,"station_name":name,"city":city,"state":state,"latitude":s.get("latitude"),"longitude":s.get("longitude")})
                city_items = [{"city":c,"state":s} for c,s in sorted(cities, key=lambda x:(x[0].casefold(),x[1].casefold()))]
                if q:
                    city_items = [x for x in city_items if q in x["city"].casefold() or q in x["state"].casefold()]
                return self.send_json(200, {"cities":city_items,"stations":matches[:50],"station_count":len(catalog)})
            if path == "/api/stations":
                catalog = station_catalog()
                return self.send_json(200, {"stations":list(catalog.values()),"count":len(catalog)})
            if path == "/api/live":
                city = a.get("city", [""])[0].strip() or None
                state = a.get("state", [""])[0].strip() or None
                station = a.get("station", [""])[0].strip() or None
                now = datetime.now(IST)
                start = (now - timedelta(days=60)).date().isoformat(); end = now.date().isoformat()
                params = measurement_params(start, end, "daily", city, state, station)
                payload = xkdr_get("/v1/measurements", params)
                rows = rows_of(payload)
                catalog = station_catalog()
                grouped = {}
                for r in rows:
                    sid = str(r.get("station_id") or "")
                    if sid: grouped.setdefault(sid, []).append(r)
                stations = [station_summary(sid, rs, catalog.get(sid, {})) for sid,rs in grouped.items()]
                stations = [s for s in stations if s]
                stations.sort(key=lambda s:(s["aqi"] is None, -(s["aqi"] or 0)))
                stamps = [s["last_updated"] for s in stations if s.get("last_updated")]
                latest = max(stamps) if stamps else None
                return self.send_json(200, {"stations":stations,"count":len(stations),"window_start":start,"window_end":end,"latest_observation":latest,"source":"XKDR India Air Quality Database / CPCB CAAQM","data_kind":"latest available daily aggregate","aqi_note":"Indicative CPCB-style AQI estimate derived from same-date pollutant daily means; XKDR does not supply an official CPCB AQI series."})
            if path == "/api/history":
                start = a.get("start", [""])[0]; end = a.get("end", [""])[0]
                agg = a.get("agg", ["daily"])[0]
                city = a.get("city", [""])[0].strip() or None
                state = a.get("state", [""])[0].strip() or None
                station = a.get("station", [""])[0].strip() or None
                parameter = a.get("parameter", ["PM2.5"])[0]
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end):
                    return self.send_json(400, {"detail":"Valid start and end dates (YYYY-MM-DD) are required."})
                if agg not in ("hourly", "daily", "monthly"): return self.send_json(400,{"detail":"agg must be hourly, daily or monthly"})
                if parameter not in PARAMETERS: return self.send_json(400,{"detail":"Unsupported pollutant"})
                payload = xkdr_get("/v1/measurements", measurement_params(start,end,agg,city,state,station,parameter))
                records = rows_of(payload)
                # Keep API min/mean/max/count values intact for truthful range charts.
                return self.send_json(200,{"records":records,"count":len(records),"parameter":parameter,"aggregation":agg,"city":city,"state":state,"station":station,"source":"XKDR / CPCB CAAQM","truncated":(payload.get("meta",{}).get("truncated") if isinstance(payload,dict) else False)})
            if path == "/api/history-aqi":
                start = a.get("start", [""])[0]; end = a.get("end", [""])[0]
                agg = a.get("agg", ["daily"])[0]
                city = a.get("city", [""])[0].strip() or None
                state = a.get("state", [""])[0].strip() or None
                station = a.get("station", [""])[0].strip() or None
                if agg not in ("daily", "monthly"):
                    return self.send_json(400,{"detail":"AQI estimate requires daily or monthly aggregation."})
                payload = xkdr_get("/v1/measurements", measurement_params(start,end,agg,city,state,station), timeout=90)
                rows = rows_of(payload); groups = {}
                for r in rows:
                    sid = str(r.get("station_id") or "")
                    p = r.get("parameter_name") or r.get("parameter")
                    dt = r.get("period_start") or r.get("collected_at") or r.get("date")
                    val = as_float(r.get("mean",r.get("value")))
                    if not sid or p not in PARAMETERS or not dt or val is None: continue
                    try: count = int(r.get("n") or 0)
                    except (ValueError,TypeError): count=0
                    groups.setdefault((sid,str(dt)[:10]),{})[p]=(val,count)
                output=[]
                for (sid,period), pollutants in groups.items():
                    sub={}
                    for p,(v,cnt) in pollutants.items():
                        minimum = 16 if p in ("PM2.5","PM10","NO2","SO2","NH3") else 6
                        if cnt >= minimum:
                            ix=sub_index(p,v)
                            if ix is not None: sub[p]=ix
                    if len(sub)>=3 and ("PM2.5" in sub or "PM10" in sub):
                        output.append({"station_id":sid,"date":period,"aqi_estimated":max(sub.values()),"dominant_pollutant":max(sub,key=sub.get)})
                return self.send_json(200,{"records":output,"count":len(output),"aggregation":agg,"note":"Indicative index derived from XKDR pollutant averages. It is not an official CPCB-issued AQI value. Monthly estimates are indicative only and are not equivalent to CPCB daily AQI."})
            return self.send_json(404,{"detail":"Unknown API route"})
        except RuntimeError as exc:
            msg=str(exc); code=401 if "HTTP 401" in msg else 503 if "key missing" in msg.lower() else 502
            return self.send_json(code,{"detail":msg})
        except Exception as exc:
            return self.send_json(500,{"detail":"Local adapter error: "+str(exc)})

if __name__ == "__main__":
    os.chdir(ROOT)
    print("India AQI Intelligence Dashboard v2: http://localhost:8000")
    print("XKDR API adapter active; API key is read from local .env")
    print("Press Ctrl+C to stop.")
    ThreadingHTTPServer(("127.0.0.1",8000),Handler).serve_forever()
