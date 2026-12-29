#!/usr/bin/env python3
"""Henter vær (og senere tracker-data) og skriver live.json.

Kjøres av GitHub Actions hver time. Siden (index.html) slår sammen
data.json (nyheter, skrevet av Claude) og live.json (denne filen).
"""
import json, math, os, re, sys, html, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data.json")
LIVE = os.path.join(ROOT, "live.json")
LA_GOMERA = (28.09, -17.11)
TEAM_PAGE = "https://www.worldstoughestrow.com/teams/norwegian-team-india/"
GALLERY_DIR = os.path.join(ROOT, "gallery")
MAX_PHOTOS = 12
UA = {"User-Agent": "Mozilla/5.0 (nti-dashboard; github.com/m-mellem-commits/nti-dashboard)"}


def get_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "nti-dashboard (github.com/m-mellem-commits/nti-dashboard)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fmt_pos(lat, lon, lang):
    ns = "N" if lat >= 0 else "S"
    ew = ("Ø" if lang == "no" else "E") if lon >= 0 else ("V" if lang == "no" else "W")
    a, b = f"{abs(lat):.1f}", f"{abs(lon):.1f}"
    if lang == "no":
        a, b = a.replace(".", ","), b.replace(".", ",")
    return f"{a}°{ns} {b}°{ew}"


def weather(lat, lon, at_sea):
    q = ("https://api.open-meteo.com/v1/forecast?latitude={:.3f}&longitude={:.3f}"
         "&current=temperature_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m,weather_code,cloud_cover"
         "&daily=weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max,wind_direction_10m_dominant"
         "&wind_speed_unit=ms&timezone=UTC&forecast_days=4").format(lat, lon)
    w = get_json(q)
    c, d = w["current"], w["daily"]
    out = {
        "lat": round(lat, 3), "lon": round(lon, 3),
        "fetched": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "current": {"temp": c["temperature_2m"], "wind": c["wind_speed_10m"], "gust": c["wind_gusts_10m"],
                    "windDir": c["wind_direction_10m"], "code": c["weather_code"], "cloud": c["cloud_cover"]},
        "daily": [{"date": d["time"][i], "code": d["weather_code"][i], "tmax": d["temperature_2m_max"][i],
                   "tmin": d["temperature_2m_min"][i], "windMax": d["wind_speed_10m_max"][i],
                   "windDir": d["wind_direction_10m_dominant"][i]} for i in range(len(d["time"]))],
    }
    if at_sea:
        out["location"] = "Midt i Atlanterhavet, " + fmt_pos(lat, lon, "no")
        out["location_en"] = "Mid-Atlantic, " + fmt_pos(lat, lon, "en")
        out["location_hi"] = "अटलांटिक के बीच, " + fmt_pos(lat, lon, "en")
        try:
            m = get_json(("https://marine-api.open-meteo.com/v1/marine?latitude={:.3f}&longitude={:.3f}"
                          "&current=wave_height,swell_wave_height&daily=wave_height_max&timezone=UTC&forecast_days=4").format(lat, lon))
            out["current"]["wave"] = m["current"].get("wave_height")
            out["current"]["swell"] = m["current"].get("swell_wave_height")
            for i, day in enumerate(out["daily"]):
                if i < len(m["daily"]["wave_height_max"]):
                    day["waveMax"] = m["daily"]["wave_height_max"][i]
        except Exception as e:  # bølgedata er bonus
            print("marine failed:", e, file=sys.stderr)
    else:
        out["location"] = "San Sebastián de La Gomera (startstedet)"
        out["location_en"] = "San Sebastián de La Gomera (start location)"
        out["location_hi"] = "सान सेबेस्टियन डे ला गोमेरा (शुरुआती स्थान)"
    return out


YB_KEY = "wtrotlprhu26"            # https://pro.yb.tl/wtrotlprhu26/
YB_BASE = "https://cf.yb.tl"
TEAM_NAME = "Norwegian Team India"
CLS = {"Solo": "Solo", "Pair": "Pairs", "Trio": "Trios", "Four": "Fours", "Five": "Fives"}


def get_bytes(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "nti-dashboard (github.com/m-mellem-commits/nti-dashboard)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def decode_positions(buf):
    """Avkoder YB Trackings binære posisjonsformat (AllPositions3/LatestPositions3).
    Returnerer {team_id: [{"at": unix, "lat": .., "lon": ..}, ...]} sortert eldst først."""
    import struct
    if len(buf) < 5:
        return {}
    flags = buf[0]
    has_alt, has_dtf, has_lap, has_pc = flags & 1, flags & 2, flags & 4, flags & 8
    base = struct.unpack_from(">I", buf, 1)[0]
    pos, out = 5, {}
    while pos + 4 <= len(buf):
        tid, n = struct.unpack_from(">HH", buf, pos); pos += 4
        moments, prev = [], None
        for _ in range(n):
            m = {}
            if buf[pos] & 0x80:
                d, dlat, dlon = struct.unpack_from(">Hhh", buf, pos); pos += 6
                if has_alt: pos += 2
                if has_dtf:
                    pos += 2
                    if has_lap: pos += 1
                if has_pc: pos += 2
                m = {"at": prev["at"] - (d & 0x7FFF), "lat": prev["lat"] + dlat, "lon": prev["lon"] + dlon}
            else:
                t, lat, lon = struct.unpack_from(">Iii", buf, pos); pos += 12
                if has_alt: pos += 2
                if has_dtf:
                    pos += 4
                    if has_lap: pos += 1
                if has_pc: pos += 4
                m = {"at": base + t, "lat": lat, "lon": lon}
            moments.append(m); prev = m
        pts = [{"at": m["at"], "lat": m["lat"] / 1e5, "lon": m["lon"] / 1e5} for m in moments]
        out[tid] = sorted(pts, key=lambda x: x["at"])
    return out


def plausible(pts):
    """Sjekker at avkodede punkter ser ut som Atlanterhavet i desember-februar."""
    if not pts:
        return False
    lo, hi = 1_796_000_000, 1_830_000_000   # ca. des 2026 – des 2027
    return all(0 < p["lat"] < 40 and -70 < p["lon"] < -10 and lo < p["at"] < hi for p in pts)


def iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tracker(live, data):
    """Henter stilling (og posisjoner når de finnes) fra arrangørens YB-tracker."""
    try:
        setup = get_json(f"{YB_BASE}/JSON/{YB_KEY}/RaceSetup")
        lb = get_json(f"{YB_BASE}/JSON/{YB_KEY}/leaderboard")
    except Exception as e:
        print("tracker failed:", e, file=sys.stderr)
        return live
    tagname = {t["id"]: t["name"] for t in setup.get("tags", [])}
    teams = {t["id"]: t for t in setup.get("teams", [])}
    all_tag = next((t for t in lb.get("tags", []) if tagname.get(t["id"]) == "All Boats"), (lb.get("tags") or [None])[0])
    rows = {r["id"]: r for r in (all_tag or {}).get("teams", [])}
    me = next((t for t in teams.values() if t["name"].strip().lower() == TEAM_NAME.lower()), None)

    # Posisjoner (tomt før start)
    tracks, latest = {}, {}
    try:
        tracks = decode_positions(get_bytes(f"{YB_BASE}/BIN/{YB_KEY}/AllPositions3"))
        bad = [tid for tid, pts in tracks.items() if pts and not plausible(pts)]
        if bad:
            print("positions look wrong, ignoring:", bad[:5], file=sys.stderr); tracks = {}
        latest = {tid: pts[-1] for tid, pts in tracks.items() if pts}
    except Exception as e:
        print("positions failed:", e, file=sys.stderr)

    now_s = datetime.datetime.now(datetime.timezone.utc).timestamp()
    def begun(t):
        # Laget regnes som startet bare når den planlagte starttiden er passert (tracker-flagg alene er ikke nok)
        st = t.get("start")
        return bool(st) and st <= now_s + 600
    course_m = max((r.get("dtf") or 0) for r in rows.values()) if rows else 0
    # Flåten regnes som ute bare når minst én båt har kommet over 3 nm fra start
    # (ved utsettelse ligger alle i havna selv om planlagt starttid er passert)
    dtfs = [r.get("dtf") for r in rows.values() if r.get("dtf") is not None]
    fleet_moved = bool(dtfs) and (max(dtfs) - min(dtfs)) > 3 * 1852
    _begun_time = begun
    def begun(t):
        return _begun_time(t) and fleet_moved
    fleet = []
    for tid, t in teams.items():
        r = rows.get(tid, {})
        cls = next((CLS[tagname[g]] for g in t.get("tags", []) if tagname.get(g) in CLS), "")
        f = {"name": t["name"].strip(), "cls": cls, "ybId": tid}
        if t is me: f["isTeam"] = True
        if r.get("dtf") is not None and begun(t) and (r.get("started") or tid in latest):
            f["dtf_nm"] = round(r["dtf"] / 1852, 1)
            f["km24"] = round((r.get("d24") or 0) / 1000, 1)
            f["rankYB"] = r.get("rankR")
        if tid in latest:
            f["lat"], f["lon"] = round(latest[tid]["lat"], 4), round(latest[tid]["lon"], 4)
        if r.get("status") and r["status"] != "RACING": f["status"] = r["status"]
        fleet.append(f)
    if fleet:
        live["fleet"] = sorted(fleet, key=lambda f: (f["cls"], f["name"]))

    race = live.setdefault("race", {})
    race["trackerUrl"] = f"https://pro.yb.tl/{YB_KEY}/"
    # courseKm settes ikke lenger: max(dtf) krymper når flåten ror. Siden bruker storsirkel start–mål.
    if me:
        # Planlagt starttid i tracker-dataene kan være en plassholder; den settes bare når laget faktisk har startet.
        r = rows.get(me["id"], {})
        started = begun(me) and bool(r.get("started") or me.get("started") or me["id"] in latest)
        if started:
            race["actualStart"] = iso(me["start"])
            live["status"] = "finished" if (r.get("status") or "").upper() == "FINISHED" else "racing"
        else:
            live["status"] = "pre-race"
            race.pop("actualStart", None); live.pop("team", None); live.pop("positions", None)
        if r and started:
            live["team"] = {"dtf_nm": round(r["dtf"] / 1852, 1), "km24": round((r.get("d24") or 0) / 1000, 1),
                            "rank": r.get("rankR"),
                            "fetched": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        pts = [p for p in (tracks.get(me["id"]) or []) if p["at"] >= (me.get("start") or 0) - 3600] if started else []
        if pts:
            live["positions"] = [{"t": iso(p["at"]), "lat": round(p["lat"], 4), "lon": round(p["lon"], 4), "source": "YB Tracking"} for p in pts][-2000:]
    return live


def gallery(live):
    """Bilder og videoer av laget fra lagets side hos arrangøren (bildearkiv på SmugMug)."""
    try:
        req = urllib.request.Request(TEAM_PAGE, headers=UA)
        page = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    except Exception as e:
        print("gallery page failed:", e, file=sys.stderr); return live
    photos, seen = [], set()
    for m in re.finditer(r'<a[^>]*href="([^"]+)"[^>]*>\s*<img[^>]*src="(https://photos\.smugmug\.com/[^"]+)"[^>]*alt="([^"]*)"', page):
        href, src, alt = (html.unescape(x) for x in m.groups())
        mid = re.search(r"/i-([A-Za-z0-9]+)/", src)
        if not mid or mid.group(1) in seen: continue
        seen.add(mid.group(1))
        photos.append({"id": mid.group(1), "src": src, "href": href, "alt": alt})
    # Siden viser et tilfeldig utvalg hver gang: samle bildene over tid
    known = {p["id"]: p for p in (live.get("gallery") or {}).get("photos", [])}
    for ph in photos: known[ph["id"]] = {**known.get(ph["id"], {}), **ph}
    def num(p):
        m = re.search(r"photo (\d+)", p.get("alt", "")); return int(m.group(1)) if m else 999
    photos = sorted(known.values(), key=num)[:MAX_PHOTOS]
    os.makedirs(GALLERY_DIR, exist_ok=True)
    keep = []
    for ph in photos:
        fn = os.path.join(GALLERY_DIR, ph["id"] + ".jpg")
        if not os.path.exists(fn):
            try:
                b = urllib.request.urlopen(urllib.request.Request(ph["src"], headers=UA), timeout=30).read()
                if len(b) < 2000 or b[:2] != b"\xff\xd8": raise ValueError("not a jpeg")
                open(fn, "wb").write(b)
            except Exception as e:
                print("photo failed:", ph["id"], e, file=sys.stderr)
        if os.path.exists(fn): ph["file"] = "gallery/" + ph["id"] + ".jpg"
        keep.append(ph)
    # rydd bort gamle bilder som ikke lenger vises
    want = {p["id"] + ".jpg" for p in keep}
    for f in os.listdir(GALLERY_DIR):
        if f.endswith(".jpg") and not f.startswith(("crew-", "team-", "kit-")) and f not in want: os.remove(os.path.join(GALLERY_DIR, f))
    # videoer (f.eks. «Unfiltered»-klipp) som lenkes fra lagets side
    videos, vseen = [], set()
    for m in re.finditer(r"""(https://(?:www\.youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/|player\.vimeo\.com/video/|vimeo\.com/)[^"'\s<]+|https://[^"'\s<]+\.mp4)""", page):
        u = html.unescape(m.group(1))
        if u not in vseen: vseen.add(u); videos.append({"url": u})
    # portretter av mannskapet
    crew = []
    for m in re.finditer(r'wtr-t3-rower-photo[^"]*"[^>]*>\s*<img[^>]*src="([^"]+)"[^>]*alt="([^"]*)"', page):
        src, name = html.unescape(m.group(1)), html.unescape(m.group(2))
        ext = os.path.splitext(src.split("?")[0])[1] or ".jpg"
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("ø", "o").replace("å", "a").replace("æ", "ae")).strip("-")
        fn = os.path.join(GALLERY_DIR, "crew-" + slug + ext)
        if not os.path.exists(fn):
            try:
                b = urllib.request.urlopen(urllib.request.Request(src, headers=UA), timeout=30).read()
                if len(b) > 2000: open(fn, "wb").write(b)
            except Exception as e:
                print("crew photo failed:", name, e, file=sys.stderr)
        if os.path.exists(fn): crew.append({"name": name, "file": "gallery/crew-" + slug + ext, "src": src})
    # offisielt lagbilde (brukes til portretter i lagdrakt)
    team_photo = None
    m = re.search(r'<img[^>]*src="([^"]+official_team_photos[^"]+)"[^>]*alt="Norwegian Team India crew"', page)
    if m:
        src = html.unescape(m.group(1)); ext = os.path.splitext(src)[1] or ".jpg"
        fn = os.path.join(GALLERY_DIR, "team-official" + ext)
        if not os.path.exists(fn):
            try:
                b = urllib.request.urlopen(urllib.request.Request(src, headers=UA), timeout=30).read()
                if len(b) > 2000: open(fn, "wb").write(b)
            except Exception as e:
                print("team photo failed:", e, file=sys.stderr)
        if os.path.exists(fn): team_photo = {"file": "gallery/team-official" + ext, "src": src}
    g = {"source": TEAM_PAGE, "photos": keep, "videos": videos[:6], "crew": crew, "teamPhoto": team_photo}
    old = {k: v for k, v in (live.get("gallery") or {}).items() if k != "fetched"}
    if old != g or "fetched" not in (live.get("gallery") or {}):
        g["fetched"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        g["fetched"] = live["gallery"]["fetched"]
    live["gallery"] = g
    return live


GRID_LATS = [10 + 3 * i for i in range(9)]    # 10..34 °N
GRID_LONS = [-66 + 3 * i for i in range(19)]  # 66..12 °V


def grid(live):
    """Vind- og bølgerutenett for kartet (Open-Meteo). Hentes hver 3. time for å spare kall."""
    g = live.get("grid") or {}
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        age = (now - datetime.datetime.fromisoformat(g["fetched"].replace("Z", "+00:00"))).total_seconds()
        if age < 3 * 3600 - 600 and g.get("ws") and g.get("t2"):
            return live
    except Exception:
        pass
    pts = [(la, lo) for la in GRID_LATS for lo in GRID_LONS]
    la_s = ",".join(str(a) for a, _ in pts)
    lo_s = ",".join(str(b) for _, b in pts)

    def col(res, key, nd):
        if isinstance(res, dict):
            res = [res]
        out = []
        for x in res:
            v = (x.get("current") or {}).get(key)
            out.append(None if v is None else (round(v, nd) if nd else int(round(v))))
        return out, (res[0].get("current") or {}).get("time")

    w = get_json("https://api.open-meteo.com/v1/forecast?latitude=" + la_s + "&longitude=" + lo_s +
                 "&current=wind_speed_10m,wind_direction_10m,temperature_2m&wind_speed_unit=ms&timezone=UTC", timeout=90)
    ws, t = col(w, "wind_speed_10m", 1)
    wd, _ = col(w, "wind_direction_10m", 0)
    t2, _ = col(w, "temperature_2m", 1)
    out = {"fetched": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "time": (t + ":00Z") if t else None,
           "lats": GRID_LATS, "lons": GRID_LONS, "ws": ws, "wd": wd, "t2": t2, "wh": None, "whd": None}
    try:
        m = get_json("https://marine-api.open-meteo.com/v1/marine?latitude=" + la_s + "&longitude=" + lo_s +
                     "&current=wave_height,wave_direction&timezone=UTC", timeout=90)
        out["wh"], _ = col(m, "wave_height", 1)
        out["whd"], _ = col(m, "wave_direction", 0)
    except Exception as e:
        print("marine grid failed:", e, file=sys.stderr)
        if g.get("wh"):
            out["wh"], out["whd"] = g["wh"], g.get("whd")
    live["grid"] = out
    return live


def main():
    data = json.load(open(DATA, encoding="utf-8"))
    live = json.load(open(LIVE, encoding="utf-8")) if os.path.exists(LIVE) else {}
    old = json.dumps(live, sort_keys=True)

    live = tracker(live, data)
    live = gallery(live)
    try:
        live = grid(live)
    except Exception as e:
        print("grid failed:", e, file=sys.stderr)

    pos = (live.get("positions") or data.get("positions") or [])
    if pos:
        last = sorted(pos, key=lambda p: p["t"])[-1]
        lat, lon, at_sea = last["lat"], last["lon"], True
    else:
        (lat, lon), at_sea = LA_GOMERA, False
    try:
        live["weather"] = weather(lat, lon, at_sea)
    except Exception as e:
        print("weather failed:", e, file=sys.stderr)

    if json.dumps(live, sort_keys=True) == old:
        print("no change"); return
    live["updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(LIVE, "w", encoding="utf-8") as f:
        json.dump(live, f, ensure_ascii=False, indent=1)
    print("live.json updated")


if __name__ == "__main__":
    main()
