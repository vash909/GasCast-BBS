"""On-demand APRS station reports from the aprs.fi location API."""

import asyncio
import http.client
import json
import os
import time
from urllib.parse import urlencode

from radio import CALL, utc

SOURCE = "https://aprs.fi"
USER_AGENT = "GasCast-BBS/1.0 (+telnet://44.30.181.181:23)"


class LookupUnavailable(Exception):
    pass


def timestamp(entry, field):
    try:
        value = int(entry.get(field, 0))
    except (ValueError, TypeError):
        return 0
    return value if 0 < value <= 253402300799 else 0


def last_report(entry):
    return max(timestamp(entry, "lasttime"), timestamp(entry, "status_lasttime"))


def station_fields(entry):
    """Fields from aprs.fi's location record, with independent report times."""

    def value(key, unit=""):
        raw = entry.get(key)
        return f"{raw}{unit}" if raw not in (None, "") else "Not reported"

    def reported(key):
        ts = timestamp(entry, key)
        return utc(ts) if ts else "Not reported"

    kind = "weather station" if entry.get("type") == "w" else "station"
    yield "Station", f"{entry['name']}  /  APRS {kind}"
    if entry.get("showname") and entry["showname"] != entry["name"]:
        yield "Display name", entry["showname"]
    if any(entry.get(key) not in (None, "") for key in ("lat", "lng")):
        yield "Lat / Lon", f"{value('lat')}  /  {value('lng')}  (decimal degrees)"
    else:
        yield "Lat / Lon", "Not reported"
    yield "Comment", value("comment")
    yield "APRS path", value("path")
    yield "Status", value("status")
    yield "Last position", reported("lasttime")
    yield "First at QTH", reported("time")
    yield "Last status", reported("status_lasttime")
    yield "From > To", f"{value('srccall')} > {value('dstcall')}"
    yield "Symbol", value("symbol")
    if entry.get("phg") not in (None, ""):
        yield "PHG", entry["phg"]
    for key, label, unit in (
        ("altitude", "Altitude", " m"),
        ("speed", "Speed", " km/h"),
        ("course", "Course", " deg"),
    ):
        if entry.get(key) not in (None, ""):
            yield label, value(key, unit)


def fetch_locations(call, api_key):
    names = [call]
    if "-" not in call:
        names.extend(f"{call}-{ssid}" for ssid in range(1, 16))
    query = urlencode(
        {"what": "loc", "name": ",".join(names), "apikey": api_key, "format": "json"}
    )
    connection = http.client.HTTPSConnection("api.aprs.fi", timeout=5)
    try:
        connection.request(
            "GET",
            "/api/get?" + query,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        response = connection.getresponse()
        if response.status in (401, 403):
            raise LookupUnavailable(
                "aprs.fi rejected the API credentials. Contact the sysop."
            )
        if response.status == 429:
            raise LookupUnavailable("aprs.fi request limit reached. Try again later.")
        if response.status != 200:
            raise LookupUnavailable("aprs.fi is unavailable. Try again later.")
        data = json.loads(response.read(131073))
    finally:
        connection.close()
    if not isinstance(data, dict):
        raise LookupUnavailable("Invalid response from aprs.fi. Try again later.")
    if data.get("result") == "fail":
        reason = str(data.get("description", "")).lower()
        if "auth" in reason or "key" in reason:
            raise LookupUnavailable(
                "aprs.fi rejected the API credentials. Contact the sysop."
            )
        if "limit" in reason:
            raise LookupUnavailable("aprs.fi request limit reached. Try again later.")
        raise LookupUnavailable(
            "aprs.fi could not complete the lookup. Try again later."
        )
    if data.get("result") != "ok" or not isinstance(data.get("entries"), list):
        raise LookupUnavailable("Invalid response from aprs.fi. Try again later.")
    rows = [
        r
        for r in data["entries"]
        if isinstance(r, dict)
        and r.get("name") in names
        and r.get("class", "a") == "a"
        and r.get("type", "l") in ("l", "w")
    ]
    return sorted(rows, key=lambda r: (-last_report(r), r["name"]))


class StationDirectory:
    def __init__(self):
        self.cache = {}
        self.lock = asyncio.Lock()
        self.retry_after = 0
        self.delay = 2

    async def lookup(self, call):
        if not CALL.fullmatch(call):
            raise ValueError("Invalid callsign")
        api_key = os.getenv("APRS_FI_API_KEY", "").strip()
        if not api_key:
            raise LookupUnavailable(
                "Station lookup needs an aprs.fi API key. Contact the sysop."
            )
        async with self.lock:
            now = time.monotonic()
            cached = self.cache.get(call)
            if cached and cached[0] > now:
                return cached[1]
            if now < self.retry_after:
                raise LookupUnavailable(
                    "aprs.fi lookup is temporarily unavailable. Try again shortly."
                )
            try:
                rows = await asyncio.to_thread(fetch_locations, call, api_key)
            except (
                OSError,
                http.client.HTTPException,
                ValueError,
                LookupUnavailable,
            ) as exc:
                self.retry_after = time.monotonic() + self.delay
                self.delay = min(self.delay * 2, 120)
                if isinstance(exc, LookupUnavailable):
                    raise
                raise LookupUnavailable(
                    "Could not read the aprs.fi service. Try again later."
                ) from None
            self.delay = 2
            if len(self.cache) >= 128:
                del self.cache[min(self.cache, key=lambda name: self.cache[name][0])]
            self.cache[call] = (time.monotonic() + 10, rows)
            return rows
