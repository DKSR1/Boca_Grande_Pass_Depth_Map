"""NOAA CO-OPS predicted currents for Boca Grande Pass (station ACT8316).

Writes tides.json in OUT: the typical strong flood and ebb (30 days of predictions) and the next 4 days of
maximum and slack currents. Run it before flow_field.py. Uses only the Python standard library.
"""
import datetime as dt
import json
import urllib.parse
import urllib.request
from pathlib import Path

OUT = r"C:\QGIS\Projects\BocaGrandDepth"          # the project folder used by the other scripts
ST = "ACT8316"
BASE = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"


def get(begin, end):
    q = dict(product="currents_predictions", station=ST, begin_date=begin, end_date=end, interval="MAX_SLACK",
             units="english", time_zone="lst_ldt", format="json", bin="1")
    req = urllib.request.Request(BASE + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "boca-flow-script/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["current_predictions"]["cp"]


def top_half_mean(values):
    values = sorted(values)
    half = values[len(values) // 2:]
    return sum(half) / len(half)


today = dt.date.today()
fmt = lambda d: d.strftime("%Y%m%d")
month = get(fmt(today), fmt(today + dt.timedelta(days=30)))
flood = [abs(x["Velocity_Major"]) for x in month if x["Type"] == "flood"]
ebb = [abs(x["Velocity_Major"]) for x in month if x["Type"] == "ebb"]
events = get(fmt(today), fmt(today + dt.timedelta(days=4)))
out = {
    "station": ST, "name": "Boca Grande Pass, Charlotte Harbor", "lat": 26.7143, "lon": -82.2567,
    "flood_dir": month[0]["meanFloodDir"], "ebb_dir": month[0]["meanEbbDir"],
    "flood_kt_mean": round(sum(flood) / len(flood), 2), "ebb_kt_mean": round(sum(ebb) / len(ebb), 2),
    "flood_kt_strong": round(top_half_mean(flood), 2), "ebb_kt_strong": round(top_half_mean(ebb), 2),
    "events": [[x["Time"], x["Type"], round(x["Velocity_Major"], 2)] for x in events],
}
Path(OUT, "tides.json").write_text(json.dumps(out), encoding="utf-8")
print({k: v for k, v in out.items() if k != "events"}, len(events), "events")
