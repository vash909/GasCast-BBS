"""Public NOAA and NVD bulletins, shared across authenticated sessions."""

import asyncio
import json
import re
import textwrap
import time
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from artwork import AMBER, GOLD, INK, WHITE, PALETTE
from terminal import clean

WWV = "https://services.swpc.noaa.gov/text/wwv.txt"
KP = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0"


def fetch(url, limit):
    req = Request(url, headers={"User-Agent": "GasCast-BBS/1.0"})
    with urlopen(req, timeout=8) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Oversized response")
    return raw.decode("utf-8")


class FeedCache:
    """Bound memory and request frequency, coalesce concurrent reads, retain last good copy."""

    def __init__(self, min_interval=0, ttl=600):
        self.ttl = ttl
        self.items = OrderedDict()
        self.lock = asyncio.Lock()
        self.min_interval = min_interval
        self.next_request = 0

    async def read(self, key, load, *args):
        async with self.lock:
            now = time.monotonic()
            value, expires, notice = self.items.get(key, (None, 0, ""))
            if now >= expires:
                await asyncio.sleep(max(0, self.next_request - now))
                self.next_request = time.monotonic() + self.min_interval
                try:
                    value = await asyncio.to_thread(load, *args)
                    notice, ttl = "", self.ttl
                except (
                    OSError,
                    HTTPException,
                    ValueError,
                    TypeError,
                    KeyError,
                    IndexError,
                ):
                    notice = (
                        "Feed unavailable. Showing cached data."
                        if value is not None
                        else "Feed unavailable. Please try again later."
                    )
                    ttl = 60
                self.items[key] = value, time.monotonic() + ttl, notice
                if len(self.items) > 32:
                    self.items.popitem(last=False)
            self.items.move_to_end(key)
            return value, notice


def weather_report():
    text = fetch(WWV, 16000)
    issued = re.search(r"^:Issued:\s*(.+)$", text, re.MULTILINE)
    if not issued:
        raise ValueError("Missing issue time")
    body = "\n".join(
        line.strip() for line in text.splitlines() if not line.startswith(("#", ":"))
    )
    paragraphs = [
        " ".join(p.split()) for p in re.split(r"\n\s*\n", body.strip()) if p.strip()
    ]
    if not paragraphs:
        raise ValueError("Empty bulletin")
    return clean(issued[1]), [clean(p) for p in paragraphs]


def kp_history():
    rows = json.loads(fetch(KP, 128000))
    if rows and isinstance(rows[0], list):
        rows = [dict(zip(rows[0], row)) for row in rows[1:]]
    samples = {}
    for row in rows:
        try:
            stamp = datetime.fromisoformat(row["time_tag"])
            stamp = (
                stamp.replace(tzinfo=UTC)
                if stamp.tzinfo is None
                else stamp.astimezone(UTC)
            )
            kp = float(row["Kp"])
            if 0 <= kp <= 9:
                samples[stamp] = kp
        except (KeyError, ValueError, TypeError):
            continue
    if not samples:
        raise ValueError("No Kp samples")
    latest = max(samples)
    return [
        (stamp, samples.get(stamp))
        for stamp in (latest - timedelta(hours=3 * i) for i in reversed(range(8)))
    ]


async def space_weather(t, cache):
    chart = False
    while True:
        t.page("Space Weather")
        t.write("Reading NOAA SWPC ...\n")
        await t.w.drain()
        data, notice = await cache.read(
            "kp" if chart else "wwv", kp_history if chart else weather_report
        )
        if notice:
            t.paragraph(notice)
        if data and chart:
            t.rule("Planetary Kp", "8 x 3h | UTC")
            for stamp, value in data:
                number = "--" if value is None else f"{value:.2f}"
                t.write(f"{stamp:%m-%d %H}Z  {number:>4} |")
                if value is None:
                    t.write("-\n")
                else:
                    t.meter(
                        round(value * 2), 18, PALETTE["hot" if value >= 5 else "sky"]
                    )
        elif data:
            issued, paragraphs = data
            t.rule("WWV bulletin")
            t.paragraph("Issued " + issued)
            for paragraph in paragraphs:
                t.paragraph(paragraph)
        t.shortcuts([("W", "WWV bulletin"), ("K", "Kp chart"), ("B", "Back")])
        cmd = (await t.ask("Space weather > ")).strip().lower()
        if cmd == "b":
            return
        if cmd in ("w", "k"):
            chart = cmd == "k"


def severity(metrics):
    for version, label in (
        ("V40", "4.0"),
        ("V31", "3.1"),
        ("V30", "3.0"),
        ("V2", "2.0"),
    ):
        ratings = sorted(
            metrics.get("cvssMetric" + version, []),
            key=lambda r: r.get("type") != "Primary",
        )
        for rating in ratings:
            data = rating["cvssData"]
            level = data.get("baseSeverity") or rating.get("baseSeverity")
            if level and data.get("baseScore") is not None:
                return level.upper(), f"CVSS {label} / {data['baseScore']:.1f}"
    return "UNRATED", "No CVSS assessment published"


def cve_page(day, start, size):
    params = urlencode(
        {
            "pubStartDate": f"{day}T00:00:00.000",
            "pubEndDate": f"{day}T23:59:59.999",
            "startIndex": start,
            "resultsPerPage": size,
        }
    )
    payload = json.loads(fetch(f"{NVD}?{params}&noRejected", 2_000_000))
    rows = []
    for item in payload["vulnerabilities"]:
        cve = item["cve"]
        level, score = severity(cve.get("metrics", {}))
        desc = next(
            (d["value"] for d in cve["descriptions"] if d["lang"] == "en"),
            "No English description available.",
        )
        rows.append(
            (
                clean(cve["id"]),
                level,
                score,
                clean(" ".join(desc.split()))[:4096],
                clean(cve["published"][:16]),
            )
        )
    return int(payload["totalResults"]), rows


LEVEL_INK = {
    "CRITICAL": GOLD,
    "HIGH": AMBER,
    "MEDIUM": WHITE,
    "LOW": INK,
    "NONE": WHITE,
    "UNRATED": INK,
}


async def cve_board(t, cache):
    start, day = 0, None
    size = min(12, max(3, t.rows - 14))
    while True:
        today = datetime.now(UTC).date()
        if today != day:
            day, start = today, 0
        t.page("CVE Board")
        t.write(f"NIST NVD | Published {day} UTC\n")
        await t.w.drain()
        data, notice = await cache.read((day, start, size), cve_page, day, start, size)
        if notice:
            t.paragraph(notice)
        total, rows = data or (0, [])
        if data and total and not rows and start:
            start = ((total - 1) // size) * size
            continue
        if data and not total:
            t.paragraph("No CVEs published for this UTC date yet.")
        if rows:
            t.rule(
                "Published advisories", f"{start + 1}-{start + len(rows)} of {total}"
            )
        for i, (ident, level, score, _, _) in enumerate(rows, 1):
            t.write(
                f"[{i:2}] {ident:<20} {LEVEL_INK.get(level, INK)}{level:<8}{INK}  {score.split(' / ')[-1] if level != 'UNRATED' else '--'}\n"
            )
        t.shortcuts([("N", "Next"), ("P", "Previous"), ("L", "Last"), ("B", "Back")])
        cmd = (await t.ask("Advisory number / command > ")).lower().strip()
        if cmd == "b":
            return
        if cmd == "n" and start + size < total:
            start += size
        elif cmd == "p":
            start = max(0, start - size)
        elif cmd == "l" and total:
            start = ((total - 1) // size) * size
        elif cmd.isdigit() and 1 <= int(cmd) <= len(rows):
            ident, level, score, description, published = rows[int(cmd) - 1]
            lines = textwrap.wrap(description, max(1, min(t.span, 104)))
            first = 0
            while True:
                t.page("CVE Board")
                t.rule(ident, level)
                t.paragraph(
                    f"{level} | {score}\nPublished {published.replace('T', ' ')} UTC"
                )
                t.paragraph(f"https://nvd.nist.gov/vuln/detail/{ident}")
                count = max(1, t.rows - t.page_lines - 2)
                for line in lines[first : first + count]:
                    t.write(line + "\n")
                if first + count >= len(lines):
                    await t.ask("Enter for advisories > ")
                    break
                if (await t.ask("Enter for more / [B] Back > ")).strip().lower() == "b":
                    break
                first += count
