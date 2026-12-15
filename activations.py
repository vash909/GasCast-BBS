"""Public SOTA and POTA spots. Frequencies are normalized to kHz."""

import json
import math
from datetime import UTC, datetime
from urllib.parse import quote

from artwork import AMBER, INK, WHITE
from bulletins import fetch
from dxspots import BANDS_KHZ, MODE_NAMES, band_label, mode_label
from terminal import clean

FEEDS = {
    "SOTA": "https://www.spottedham.com/api/v1/spots?source=sota&limit=200",
    "POTA": "https://api.pota.app/spot/activator",
}


def load_spots(source):
    raw = json.loads(fetch(FEEDS[source], 1500000))
    sota = source == "SOTA"
    if sota:
        if not isinstance(raw, dict) or not raw.get("ok"):
            raise ValueError("Invalid SpottedHam feed")
        raw = raw["spots"]
    if not isinstance(raw, list):
        raise TypeError("Invalid activation feed")
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            if sota:
                khz = round(float(item["frequency_mhz"]) * 1000, 3)
                call, ref, stamp = item["callsign"], item["ref"], item["spotted_utc"]
                description = item.get("qth")
                comment = item.get("comment")
            else:
                khz = float(item["frequency"])
                call, ref, stamp = (
                    item["activator"],
                    item["reference"],
                    item["spotTime"],
                )
                description = item.get("name") or item.get("parkName")
                comment = item.get("comments")
            if not call or not ref or not math.isfinite(khz) or khz <= 0:
                continue
            when = datetime.fromisoformat(stamp)
            if when.tzinfo is None:
                when = when.replace(tzinfo=UTC)
            when = when.astimezone(UTC)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        mode = clean(item.get("mode") or "").upper().strip()[:12]
        canonical = mode_label(mode)
        if canonical != "Unknown":
            mode = canonical
        rows.append(
            {
                "UTC": when.strftime("%H:%M"),
                "Date": when.strftime("%Y-%m-%d"),
                "kHz": f"{khz:.3f}".rstrip("0").rstrip("."),
                "Band": band_label(khz),
                "Mode": mode or "Unknown",
                "Call": clean(call),
                "Ref": clean(ref),
                "Info": clean(description or comment or ""),
                "Comment": clean(comment or ""),
                "Spotter": clean(item.get("spotter") or ""),
            }
        )
    if raw and not rows:
        raise ValueError("No readable spots")
    return sorted(rows, key=lambda row: (row["Date"], row["UTC"]), reverse=True)


async def activations(t, source, filters, cache, select_filter):
    offset = 0
    origin = "https://www.spottedham.com/" if source == "SOTA" else "https://pota.app/"
    t.masthead(source)
    t.write("Reading spots ...\n")
    await t.w.drain()
    rows, notice = await cache.read(source, load_spots, source)
    while True:
        t.page(source)
        t.rule(f"Band: {filters.band}    Mode: {filters.mode}", origin)
        if notice:
            t.paragraph(notice)
        matches = [
            row for row in rows or () if filters.matches(row["Band"], row["Mode"])
        ]
        columns = [
            (2, "#", AMBER),
            (5, "UTC", INK),
            (12, "Call", WHITE),
            (11, "Ref", AMBER),
            (9, "kHz", WHITE),
            (6, "Band", INK),
            (7, "Mode", AMBER),
            (64, "Spotter" if source == "SOTA" else "Info", INK),
        ]
        t.table_row(columns)
        size = max(1, min(40, t.rows - t.page_lines - 4))
        if offset >= len(matches):
            offset = 0
        page = matches[offset : offset + size]
        for n, row in enumerate(page, 1):
            t.table_row(columns, {**row, "#": str(n)})
        if not page and not notice:
            t.paragraph("No matching spots.")
        t.shortcuts(
            [
                ("F", "Band"),
                ("M", "Mode"),
                ("X", "Clear"),
                ("R", "Refresh"),
                ("N", "Next"),
                ("P", "Prev"),
                ("B", "Back"),
            ]
        )
        span = f"{offset + 1 if page else 0}-{offset + len(page)}/{len(matches)}"
        cmd = (await t.ask(f"{source} {span} | # / command > ")).strip().lower()
        if cmd == "b":
            return
        if cmd == "n" and offset + size < len(matches):
            offset += size
        elif cmd == "p":
            offset = max(0, offset - size)
        elif cmd in ("r", "f", "m", "x", ""):
            offset = 0
            if cmd == "f":
                filters.band = await select_filter(
                    t, "Band", ("All", *BANDS_KHZ, "Unknown"), filters.band, source
                )
            elif cmd == "m":
                modes = sorted(
                    set(MODE_NAMES)
                    | {r["Mode"] for r in rows or ()}
                    | {"AM", "DATA", "DIGITAL", "Unknown"}
                )
                filters.mode = await select_filter(
                    t, "Mode", ("All", *modes), filters.mode, source
                )
            elif cmd == "x":
                filters.mode = filters.band = "All"
            else:
                rows, notice = await cache.read(source, load_spots, source)
        elif cmd.isdigit() and 1 <= int(cmd) <= len(page):
            row = page[int(cmd) - 1]
            t.masthead(source)
            t.rule(row["Call"], row["Ref"])
            t.paragraph(
                "{Date} {UTC} UTC   {kHz} kHz   {Band}   {Mode}".format_map(row)
            )
            for key in ("Info", "Comment", "Spotter"):
                if row[key] and not (key == "Comment" and row[key] == row["Info"]):
                    t.paragraph(f"{key}: {row[key]}")
            t.paragraph(
                origin + "?q=" + quote(row["Call"], safe="")
                if source == "SOTA"
                else origin + "#/park/" + quote(row["Ref"], safe="")
            )
            await t.ask("Enter for spots > ")
