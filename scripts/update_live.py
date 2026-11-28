#!/usr/bin/env python3
"""Henter vær (og senere tracker-data) og skriver live.json.

Kjøres av GitHub Actions hver time. Siden (index.html) slår sammen
data.json (nyheter, skrevet av Claude) og live.json (denne filen).
"""
import json, math, os, sys, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data.json")
LIVE = os.path.join(ROOT, "live.json")
LA_GOMERA = (28.09, -17.11)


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


def tracker(live, data):
    """Plass for arrangørens tracker (YB Tracking). Legges inn når lenken for 2026 er publisert."""
    return live


def main():
    data = json.load(open(DATA, encoding="utf-8"))
    live = json.load(open(LIVE, encoding="utf-8")) if os.path.exists(LIVE) else {}
    old = json.dumps(live, sort_keys=True)

    live = tracker(live, data)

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
