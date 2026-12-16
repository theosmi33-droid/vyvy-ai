"""Geschäftsreise-Recherche (Labor, außerhalb des Releaseumfangs A11): das Sprachmodell zerlegt den Auftrag, das Programm fragt wenige freie, zulässige Quellen ab und rechnet.

Quellen (nur diese Hosts, nur Ortsnamen aus der Anfrage verlassen den Rechner, jede Abfrage wird im Ergebnis genannt): Nominatim (OpenStreetMap, Ortssuche), OSRM (Fahrstrecke und Fahrzeit), Nominatim (Hotels
im Umkreis des Ziels, ohne Preise), transport.rest (Bahnfahrplan, ohne Preise; fällt der Dienst aus, steht das im Ergebnis). Was keine freie Quelle liefert, wird nicht erfunden: Bahn-, Flug- und Hotelpreise
stehen als „nicht abrufbar“ mit einem Suchlink zur Buchung. Geschätzt (und so bezeichnet) ist nur die Pkw-Pauschale. Antworten der Quellen sind untrusted: nur benannte Felder werden gelesen, Texte gekürzt.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from decimal import Decimal

ALLOWED_HOSTS = {"nominatim.openstreetmap.org", "router.project-osrm.org", "v6.db.transport.rest"}
PKW_PAUSCHALE = Decimal("0.30")  # steuerliche Pauschale je Kilometer für Dienstreisen mit dem eigenen Pkw; Parken und Maut nicht enthalten
USER_AGENT = "VyvyLab/0.1 (privates Forschungslabor)"
_last: dict[str, float] = {}


def fetch_json(url: str, timeout: float = 20.0) -> dict | list:
    """One GET to an allowed host; at most one request per second and host (usage policy of the services)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if host not in ALLOWED_HOSTS or not url.startswith("https://"):
        raise ValueError(f"Host nicht erlaubt: {host}")
    wait = 1.1 - (time.monotonic() - _last.get(host, 0.0))
    if wait > 0:
        time.sleep(wait)
    _last[host] = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - https and host list checked above
        return json.loads(r.read(2_000_000))


def _q(s: str) -> str:
    return urllib.parse.quote(s.strip()[:80])


def geocode(place: str, fetch: Callable = fetch_json) -> dict | None:
    hits = fetch(f"https://nominatim.openstreetmap.org/search?q={_q(place)}&format=json&limit=1&countrycodes=de,at,ch")
    if not hits:
        return None
    h = hits[0]
    return {"name": str(h.get("display_name", place))[:80], "lat": float(h["lat"]), "lon": float(h["lon"])}


def drive(a: dict, b: dict, fetch: Callable = fetch_json) -> tuple[Decimal, int] | None:
    d = fetch(f"https://router.project-osrm.org/route/v1/driving/{a['lon']},{a['lat']};{b['lon']},{b['lat']}?overview=false")
    if d.get("code") != "Ok":
        return None
    r = d["routes"][0]
    return Decimal(str(round(r["distance"] / 1000, 1))), int(round(r["duration"] / 60))


def haversine_km(a: dict, b: dict) -> float:
    p = math.pi / 180
    x = math.sin((b["lat"] - a["lat"]) * p / 2) ** 2 + math.cos(a["lat"] * p) * math.cos(b["lat"] * p) * math.sin((b["lon"] - a["lon"]) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def hotels_near(dest: dict, fetch: Callable = fetch_json, span: float = 0.02) -> list[tuple[str, float]]:
    """Hotels around the destination from the free place search (OpenStreetMap), nearest first, without prices (the Overpass service answered 502 in the live test, the place search is steadier)."""
    box = f"{dest['lon'] - span},{dest['lat'] + span},{dest['lon'] + span},{dest['lat'] - span}"
    d = fetch(f"https://nominatim.openstreetmap.org/search?q=hotel&format=json&limit=10&bounded=1&viewbox={box}")
    out = [(str(h.get("name") or str(h.get("display_name", "")).split(",")[0])[:60], haversine_km(dest, {"lat": float(h["lat"]), "lon": float(h["lon"])})) for h in d if h.get("lat") and h.get("lon") and h.get("type") == "hotel"]
    return sorted(out, key=lambda x: x[1])[:5]


def rail(origin: str, dest: str, when: dt.datetime, fetch: Callable = fetch_json) -> list[tuple[str, str, int]] | None:
    """Timetable connections (departure, arrival, changes), no prices; None when the service does not answer."""
    try:
        a = fetch(f"https://v6.db.transport.rest/locations?query={_q(origin)}&results=1")[0]["id"]
        b = fetch(f"https://v6.db.transport.rest/locations?query={_q(dest)}&results=1")[0]["id"]
        d = fetch(f"https://v6.db.transport.rest/journeys?from={a}&to={b}&arrival={urllib.parse.quote(when.strftime('%Y-%m-%dT%H:%M'))}&results=3")
        return [(j["legs"][0]["departure"][11:16], j["legs"][-1]["arrival"][11:16], max(0, len(j["legs"]) - 1)) for j in d.get("journeys", [])[:3]]
    except Exception:  # noqa: BLE001 - an unavailable service is reported, never hidden or invented
        return None


def links(origin: str, dest: str, day: dt.date | None, nights: int) -> dict[str, str]:
    d = day.isoformat() if day else ""
    out = (day + dt.timedelta(days=nights)).isoformat() if day else ""
    return {"Bahn": f"https://www.bahn.de/buchung/fahrplan/suche#so={_q(origin)}&zo={_q(dest)}&hd={d}T08:00:00&kl=2",
            "Flug": f"https://www.google.com/travel/flights?q={_q('Flüge von ' + origin + ' nach ' + dest + ' am ' + d)}",
            "Hotel": f"https://www.booking.com/searchresults.de.html?ss={_q(dest)}&checkin={d}&checkout={out}&group_adults=1"}


def plan(p: dict, day: dt.date | None, now: dt.datetime, fetch: Callable = fetch_json) -> tuple[str, str | None]:
    """The trip report from a plan {origin, destination, arrive_by (HH:MM|None), nights, budget_eur}. Returns (text, question): a missing origin or destination is asked, nothing else."""
    o, d = str(p.get("origin") or "").strip(), str(p.get("destination") or "").strip()
    if not d:
        return "", "Wohin soll die Reise gehen?"
    if not o:
        return "", f"Von wo aus reisen Sie nach {d}?"
    asked = ["Nominatim (OpenStreetMap): Ortssuche für " + o + " und " + d]
    lines = []
    try:
        a, b = geocode(o, fetch), geocode(d, fetch)
    except Exception:  # noqa: BLE001
        a = b = None
    if not a or not b:
        return f"Die Orte „{o}“ und „{d}“ konnte ich mit der freien Ortssuche nicht eindeutig finden. Bitte nennen Sie Stadt oder Adresse genauer.", None
    nights = int(p.get("nights") or 0)
    arrive = None
    if day and re.fullmatch(r"\d{1,2}:\d{2}", str(p.get("arrive_by") or "")):
        h, m = map(int, str(p["arrive_by"]).split(":"))
        arrive = dt.datetime.combine(day, dt.time(h, m))
    lines.append(f"Reise {o} → {d}" + (f", Ankunft {day.strftime('%d.%m.%Y')}" + (f" bis {arrive.strftime('%H:%M')} Uhr" if arrive else "") if day else "") + (f", {nights} Übernachtung(en)" if nights else "") + ".")
    cost_note = []
    try:
        asked.append("OSRM (OpenStreetMap): Fahrstrecke und Fahrzeit")
        dr = drive(a, b, fetch)
    except Exception:  # noqa: BLE001
        dr = None
    if dr:
        km, minutes = dr
        total = (km * 2 * PKW_PAUSCHALE).quantize(Decimal("0.01"))
        latest = f", spätestens Abfahrt {(arrive - dt.timedelta(minutes=minutes + 30)).strftime('%d.%m. %H:%M')} Uhr (30 Minuten Puffer)" if arrive else ""
        if arrive and (arrive - dt.timedelta(minutes=minutes + 30)).time() < dt.time(5, 0):
            lines.append(f"Empfehlung: Die Fahrt dauert so lange, dass die Abfahrt in der Nacht läge. Besser am Vortag anreisen ({(arrive.date() - dt.timedelta(days=1)).strftime('%d.%m.%Y')}) und übernachten; planen Sie dafür mindestens 1 Übernachtung ein.")
        lines.append(f"Auto: {km} km, Fahrzeit etwa {minutes // 60} h {minutes % 60:02d} min je Richtung{latest}. Kosten hin und zurück: {km * 2} km × 0,30 € = {str(total).replace('.', ',')} € (Schätzung: steuerliche Pkw-Pauschale; Parken, Maut und Kraftstoffpreis nicht enthalten).")
        budget = p.get("budget_eur")
        if budget:
            cost_note.append(f"Budget {budget} €: die Pkw-Pauschale " + ("liegt darunter." if total <= Decimal(str(budget)) else "liegt darüber.") + " Hotel, Bahn und Flug sind ohne abrufbare Preise nicht gegen das Budget prüfbar.")
    else:
        lines.append("Auto: Fahrstrecke konnte nicht abgerufen werden.")
    asked.append("transport.rest (Deutsche Bahn, nur Fahrplan)")
    rl = rail(o, d, arrive or dt.datetime.combine(day or now.date(), dt.time(10, 0)), fetch)
    lines.append("Bahn: " + ("; ".join(f"ab {x[0]} an {x[1]} Uhr ({x[2]} Umstiege)" for x in rl) + ". Preis nicht abrufbar (keine freie, zulässige Preisquelle eingebunden)." if rl else "Fahrplanquelle derzeit nicht erreichbar, Preis nicht abrufbar."))
    lines.append("Flug: Verbindungen und Preise nicht abrufbar (keine freie, zulässige Quelle).")
    try:
        asked.append("Nominatim (OpenStreetMap): Hotels im Umkreis von etwa 2 km des Ziels")
        hs = hotels_near(b, fetch)
    except Exception:  # noqa: BLE001
        hs = []
    lines.append("Hotels in der Nähe des Ziels (ohne Preise): " + ("; ".join(f"{n} ({km * 1000:.0f} m)" for n, km in hs) if hs else "keine Treffer oder Quelle nicht erreichbar") + ".")
    lines.extend(cost_note)
    ln = links(o, d, day, nights)
    lines.append("Buchung und Preise (Suche vorausgefüllt, gebucht wird nichts): " + "; ".join(f"{k}: {v}" for k, v in ln.items()))
    lines.append(f"Abfragezeitpunkt: {now.strftime('%d.%m.%Y %H:%M')} Uhr. Abgefragt: " + "; ".join(asked) + ". Bestätigte Preise gibt es hier nicht, nur die ausdrücklich als Schätzung bezeichnete Pkw-Pauschale.")
    return "\n".join(lines), None
