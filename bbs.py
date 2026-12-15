import argparse
import asyncio
import getpass
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import time
import textwrap
from functools import lru_cache
from pathlib import Path

from activations import FEEDS, activations
from club import Guide, latest_line, posts
from vintage import retro
from aprsfi import (
    SOURCE,
    LookupUnavailable,
    StationDirectory,
    last_report,
    station_fields,
)
from artwork import AMBER, WHITE, INK, LABEL, PALETTE
from bulletins import FeedCache, cve_board, space_weather
from dxspots import BANDS_KHZ, MODE_NAMES, SpotFilters, band_label, mode_label
from propagation import BANDS, prediction
from radio import CALL, MESSAGE_INTERVAL, STATION, Radio, utc
from skeds import sked_board
from storage import (
    DATA,
    NAME,
    can_publish,
    create_user,
    database,
    deliver,
    digest,
    post_news,
    verify,
)
from terminal import Terminal, clean, menu_key

LOG = logging.getLogger("gascast")


def system_info():
    cpu = Path("/proc/cpuinfo").read_text()
    name = re.search(r"^model name\s*:\s*(.+)", cpu, re.MULTILINE)
    mem = dict(
        re.findall(
            r"^(\w+):\s*(\d+) kB", Path("/proc/meminfo").read_text(), re.MULTILINE
        )
    )
    total, avail = int(mem["MemTotal"]), int(mem["MemAvailable"])
    disk = shutil.disk_usage(DATA)
    return {
        "CPU": name[1] if name else os.uname().machine,
        "RAM": f"{(total - avail) // 1024}/{total // 1024} MiB used",
        "Disk": f"{disk.used / 2**30:.1f}/{disk.total / 2**30:.1f} GiB used",
        "uname -a": uname_all(),
    }


@lru_cache(maxsize=1)
def uname_all():
    return subprocess.check_output(["uname", "-a"], text=True).rstrip("\n")


async def compose(t, finish="sends"):
    t.write(f"Enter up to 20 lines. A dot on its own {finish}. /cancel discards.\n")
    lines = []
    for _ in range(21):
        line = await t.ask("> ", 200)
        if line == "/cancel":
            return ""
        if line == ".":
            return "\n".join(lines).strip()
        if len(lines) == 20:
            t.write("Line limit reached. Draft discarded.\n")
            return ""
        lines.append(line)
    return ""


class Board:
    def __init__(self, db):
        self.db = db
        self.radio = Radio(db)
        self.directory = StationDirectory()
        self.password_slot = asyncio.Semaphore(1)
        self.forecast_slot = asyncio.Semaphore(1)
        self.weather_cache = FeedCache()
        self.cve_cache = FeedCache(min_interval=6.2)
        self.guide = Guide(db)
        self.activation_cache = {name: FeedCache(ttl=45) for name in FEEDS}
        self.sessions = 0

    async def login(self, t):
        t.page("GasCast BBS")
        t.panel(
            "Account",
            [
                "Telnet sends your login in plain text. Use a password you do not use anywhere else."
            ],
            [("L", "Log in"), ("N", "New account"), ("Q", "Quit")],
        )
        choice = (await t.ask("Select > ")).strip().lower()
        if choice not in ("l", "n", ""):
            return
        if choice == "n":
            name = (
                (await t.ask("New username (2-16 letters, numbers, - or _) > "))
                .strip()
                .lower()
            )
            if not NAME.fullmatch(name) or name == "sysop":
                t.write("Username unavailable or invalid.\n")
                return
            password = await t.ask(
                "Dedicated password (8-100 characters) > ", secret=True
            )
            if (
                password != await t.ask("Repeat password > ", secret=True)
                or len(password) < 8
            ):
                t.write("Password too short or confirmation differs.\n")
                return
            salt = os.urandom(16)
            async with self.password_slot:
                fingerprint = await asyncio.to_thread(digest, password, salt)
            try:
                self.db.execute(
                    "INSERT INTO users VALUES(?,?,?)", (name, salt, fingerprint)
                )
            except sqlite3.IntegrityError:
                t.write("Username unavailable.\n")
                return
            t.write("Account created.\n")
            return name
        for _ in range(3):
            name = (await t.ask("Username > ")).strip().lower()
            password = await t.ask("Password > ", secret=True)
            row = self.db.execute(
                "SELECT * FROM users WHERE name=?", (name,)
            ).fetchone()
            async with self.password_slot:
                if await asyncio.to_thread(verify, row, password):
                    return name
            t.write("Login failed.\n")

    async def client(self, r, w):
        if self.sessions >= 16:
            w.write(b"All lines busy. Please call again.\r\n")
            w.close()
            return
        self.sessions += 1
        t = Terminal(r, w)
        try:
            await t.negotiate()
            user = await self.login(t)
            dx_filters = SpotFilters()
            portable = {name: SpotFilters() for name in FEEDS}
            while user:
                t.home(system_info(), latest_line(self.db))
                choice = (await t.ask(f"{user} @ GasCast > ")).strip().lower()
                if choice == "q":
                    break
                if choice == "1":
                    await self.mail(t, user)
                elif choice == "/sysop" and can_publish(self.db, user):
                    await self.sysop_menu(t, user)
                elif choice == "2":
                    await self.news(t)
                elif choice in ("3", "4"):
                    await self.spots(t, "DX" if choice == "3" else "RBN", dx_filters)
                elif choice == "5":
                    await self.forecast(t)
                elif choice == "6":
                    await self.aprs(t, user)
                elif choice == "7":
                    dest = await self.members(t)
                    if dest:
                        await self.write_mail(t, user, dest)
                        await t.ask("Enter for home > ")
                elif choice == "8":
                    await space_weather(t, self.weather_cache)
                elif choice == "9":
                    await sked_board(t, self.db, user, self.write_mail)
                elif choice in ("s", "p"):
                    source = "SOTA" if choice == "s" else "POTA"
                    await activations(
                        t,
                        source,
                        portable[source],
                        self.activation_cache[source],
                        self.select_filter,
                    )
                elif choice in ("w", "o"):
                    await posts(
                        t, self.db, user, "The Wall" if choice == "w" else "One Liners"
                    )
                elif choice == "d":
                    await self.guide.browse(t)
                elif choice == "r":
                    await retro(t, user)
                elif choice == "c":
                    await cve_board(t, self.cve_cache)
            t.write("73 from GasCast.\x1b[0m\n")
            await w.drain()
        except (
            OSError,
            EOFError,
            TimeoutError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ):
            pass
        finally:
            self.sessions -= 1
            w.close()

    async def members(self, t):
        offset = 0
        size = min(12, max(1, t.rows - 11))
        while True:
            t.page("Members")
            names = [
                row[0]
                for row in self.db.execute(
                    "SELECT name FROM users ORDER BY name LIMIT ? OFFSET ?",
                    (size + 1, offset),
                )
            ]
            t.rule("REGISTERED NICKNAMES", f"PAGE {offset // size + 1}")
            visible = names[:size]
            for number, name in enumerate(visible, offset + 1):
                t.write(menu_key(number, name) + "\n")
            options = []
            if len(names) > size:
                options.append(("N", "Next"))
            if offset:
                options.append(("P", "Previous"))
            options.append(("B", "Back"))
            t.shortcuts(options)
            choice = (await t.ask("Number to write / command > ")).strip().lower()
            if choice == "b":
                return None
            if choice == "n" and len(names) > size:
                offset += size
            elif choice == "p" and offset:
                offset -= size
            elif choice.isdigit() and offset < int(choice) <= offset + len(visible):
                return visible[int(choice) - offset - 1]

    async def write_mail(self, t, user, dest, subject=None):
        t.write(f"To: {WHITE}{dest}{INK}\n")
        if subject is None:
            subject = (await t.ask("Subject > ", 60)).strip() or "(no subject)"
        body = await compose(t)
        if body:
            deliver(self.db, dest, user, subject, body)
            t.write("Delivered.\n")

    async def mail(self, t, user):
        offset = 0
        while True:
            t.page("Mail")
            rows = self.db.execute(
                "SELECT * FROM mail WHERE dest=? ORDER BY id DESC LIMIT 10 OFFSET ?",
                (user, offset),
            ).fetchall()
            if rows:
                header = "  ID  RECEIVED (UTC)     FROM              SUBJECT"
                t.write(LABEL + header[: t.span].ljust(t.span) + INK + "\n")
            for row in rows:
                t.write(
                    f"{AMBER}{row['id']:4}{INK}  {row['created'][:16]}Z  {WHITE}{row['sender']:<16}{INK}  {row['subject'][: max(8, t.span - 43)]}\n"
                )
            if not rows:
                t.write("No messages on this page.\n")
            t.panel(
                "Mailbox",
                commands=[
                    ("W", "Write"),
                    ("N", "Next"),
                    ("P", "Previous"),
                    ("B", "Back"),
                ],
            )
            cmd = (await t.ask("Message ID / command > ")).strip().lower()
            if cmd == "b":
                return
            if cmd in ("p", "n"):
                offset = (
                    max(0, offset - 10)
                    if cmd == "p"
                    else offset + (10 if len(rows) == 10 else 0)
                )
                continue
            if cmd == "w":
                t.write("Press Enter for the member directory.\n")
                dest = (await t.ask("To username > ")).strip().lower()
                if not dest:
                    dest = await self.members(t)
                    if dest is None:
                        continue
                if not self.db.execute(
                    "SELECT 1 FROM users WHERE name=?", (dest,)
                ).fetchone():
                    t.write("User not found.\n")
                    await t.ask("Enter to continue > ")
                    continue
                subject = None
            else:
                row = next((row for row in rows if str(row["id"]) == cmd), None)
                if not row:
                    continue
                t.paragraph(
                    f"From {row['sender']}   {row['created']} UTC\n{row['subject']}\n\n{row['body']}"
                )
                if (await t.ask("[R] Reply / Enter for inbox > ")).lower() != "r":
                    continue
                dest = row["sender"]
                if dest.startswith("APRS/"):
                    await self.aprs_send(t, user, dest[5:])
                    continue
                subject = ("Re: " + row["subject"].removeprefix("Re: "))[:60]
            await self.write_mail(t, user, dest, subject)
            await t.ask("Enter for inbox > ")

    def news_categories(self, t):
        categories = [
            row[0]
            for row in self.db.execute(
                "SELECT DISTINCT category FROM news ORDER BY category"
            )
        ]
        t.panel(
            "Bulletin categories",
            [menu_key(i, clean(cat)) for i, cat in enumerate(categories, 1)],
        )
        return categories

    async def sysop_menu(self, t, user):
        while can_publish(self.db, user):
            t.page("News")
            commands = [("W", "Write bulletin")]
            if user == "sysop":
                commands.append(("G", "Grant bulletin access"))
            t.panel("SYSOP DESK", commands=[*commands, ("B", "Back to home")])
            choice = (await t.ask("Sysop desk > ")).strip().lower()
            if choice == "b":
                return
            if choice == "w":
                await self.write_bulletin(t)
            elif choice == "g" and user == "sysop":
                await self.grant_bulletin_access(t)
            else:
                continue
            await t.ask("Enter for sysop desk > ")

    async def write_bulletin(self, t):
        t.page("News")
        categories = self.news_categories(t)
        choice = (await t.ask("Category number / [N] New / Enter to cancel > ")).strip()
        if choice.lower() == "n":
            category = (
                await t.ask("New category name / Enter to cancel > ", 40)
            ).strip()
            if not category:
                return
            category = next(
                (c for c in categories if c.lower() == category.lower()), category
            )
        elif choice.isdigit() and 1 <= int(choice) <= len(categories):
            category = categories[int(choice) - 1]
        else:
            return
        title = (await t.ask("Title / Enter to cancel > ", 60)).strip()
        if not title:
            return
        body = await compose(t, "ends the draft")
        if not body:
            return
        t.rule("BULLETIN PREVIEW")
        t.paragraph(f"{category} / {title}\n\n{body}")
        if (await t.ask("Publish this bulletin? [y/N] > ")).strip().lower() == "y":
            post_news(self.db, category, title, body)
            t.write("Bulletin published.\n")
        else:
            t.write("Draft discarded.\n")

    async def grant_bulletin_access(self, t):
        nick = (
            (await t.ask("Registered nickname / Enter to cancel > ", 16))
            .strip()
            .lower()
        )
        if not nick:
            return
        if not self.db.execute("SELECT 1 FROM users WHERE name=?", (nick,)).fetchone():
            t.write("No such account.\n")
        elif can_publish(self.db, nick):
            t.write("This account can already publish.\n")
        elif (
            await t.ask(f"Allow {nick} to publish bulletins? [y/N] > ")
        ).strip().lower() == "y":
            self.db.execute(
                "INSERT OR IGNORE INTO bulletin_sysops(name) SELECT name FROM users WHERE name=?",
                (nick,),
            )
            t.write(f"Bulletin access granted to {nick}.\n")

    async def news(self, t):
        while True:
            t.page("News")
            cats = self.news_categories(t)
            c = await t.ask("Category number / [B] Back > ")
            if not c.isdigit() or not 1 <= int(c) <= len(cats):
                return
            offset = 0
            while True:
                category = cats[int(c) - 1]
                t.page("News")
                t.paragraph(category)
                rows = self.db.execute(
                    "SELECT * FROM news WHERE category=? ORDER BY created DESC,id DESC LIMIT 10 OFFSET ?",
                    (category, offset),
                ).fetchall()
                for row in rows:
                    t.write(
                        f"{AMBER}{row['id']:4}{INK}  {row['created'][:10]}  {clean(row['title'])[: max(12, t.span - 18)]}\n"
                    )
                cmd = (
                    await t.ask(
                        "Article ID / [N] Next / [P] Previous / [B] Categories > "
                    )
                ).lower()
                if cmd == "b":
                    break
                if cmd in ("n", "p"):
                    offset = (
                        max(0, offset - 10)
                        if cmd == "p"
                        else offset + (10 if len(rows) == 10 else 0)
                    )
                for row in rows:
                    if cmd == str(row["id"]):
                        t.paragraph(
                            f"{row['title']}\n{row['created']} UTC\n\n{row['body']}"
                        )
                        await t.ask("Enter for articles > ")

    async def select_filter(self, t, label, values, current, title="DX Cluster"):
        t.page(title)
        notes = [
            "   ".join(values),
            "Enter keeps the current setting. All removes this filter.",
        ]
        if label == "Mode":
            notes.append(
                "Modes come from spot reports. A missing or ambiguous mode appears as Unknown."
            )
        t.panel(label + " filter", notes)
        while True:
            choice = (await t.ask(f"{label} [{current}] > ", 12)).strip().lower()
            if not choice:
                return current
            if label == "Band" and choice + "m" in values:
                choice += "m"
            for value in values:
                if value.lower() == choice:
                    return value
            t.paragraph("Choose one of the values shown above.")

    async def spots(self, t, name, filters):
        is_dx = name == "DX"
        title = "DX Cluster" if is_dx else "Reverse Beacon Network"
        call = ""
        if not is_dx:
            t.page(title)
            call = (
                (await t.ask("Spotted callsign (Enter for latest) > ", 20))
                .strip()
                .upper()
            )
        while True:
            t.page(title)
            commands = [("R", "Refresh")]
            if is_dx:
                summary = f"Band: {filters.band}    Mode: {filters.mode}"
                commands += [("F", "Band"), ("M", "Mode"), ("X", "Clear filters")]
            else:
                summary = f"Station: {call or 'All'}"
                commands.append(("S", "Find station"))
            commands.append(("B", "Back"))
            t.panel("Spot desk", [summary], commands)
            t.rule("Latest spots", self.radio.state[name])

            # Columns are shared by the header and data. Prioritise the RBN report
            # (including signal strength) and expand remarks into the remaining width.
            columns = [(5, "UTC", INK), (9, "kHz", AMBER), (12, "Station", WHITE)]
            if is_dx:
                columns.extend([(7, "Band", INK), (7, "Mode", INK)])
            if t.span >= (62 if is_dx else 44):
                columns.append((12, "Receiver", WHITE))
            used = sum(size + 1 for size, _, _ in columns)
            if t.span > used:
                columns.append((t.span - used, "Report", INK))

            t.table_row(columns)
            limit = max(1, min(40, t.rows - t.page_lines - 1))
            shown = 0
            cutoff = time.time() - 86400
            for ts, rx, freq, dx, detail, hour in self.radio.spots[name]:
                if ts < cutoff or (call and dx != call):
                    continue
                band, mode = (
                    (band_label(freq), mode_label(detail)) if is_dx else ("", "")
                )
                if is_dx and not filters.matches(band, mode):
                    continue
                t.table_row(
                    columns,
                    {
                        "UTC": hour + "Z",
                        "kHz": freq,
                        "Station": dx,
                        "Receiver": rx,
                        "Band": band,
                        "Mode": mode,
                        "Report": detail,
                    },
                )
                shown += 1
                if shown >= limit:
                    break
            if not shown:
                t.paragraph(
                    "No matching spots in the last 24 hours."
                    if self.radio.spots[name]
                    else "Waiting for spots from the feed."
                )
            valid = {key.lower() for key, _ in commands}
            while True:
                cmd = (await t.ask(f"{name} > ")).strip().lower()
                if not cmd or cmd in valid:
                    break
                t.paragraph("Choose a command from the spot desk.")
            if cmd == "b":
                return
            if is_dx and cmd == "f":
                filters.band = await self.select_filter(
                    t, "Band", ("All", *BANDS_KHZ, "Unknown"), filters.band
                )
            elif is_dx and cmd == "m":
                filters.mode = await self.select_filter(
                    t, "Mode", ("All", *MODE_NAMES, "Unknown"), filters.mode
                )
            elif is_dx and cmd == "x":
                filters.band = filters.mode = "All"
            elif not is_dx and cmd == "s":
                call = (
                    (await t.ask("Spotted callsign (Enter for latest) > ", 20))
                    .strip()
                    .upper()
                )

    async def forecast(self, t):
        t.page("HF Propagation")
        t.panel(
            "Circuit",
            [
                "GasCast to your destination | monthly median, short path, 100 W",
                "0 dBi antennas | required SNR 24 dB-Hz | reliability by UTC hour",
            ],
        )
        try:
            lat = float(await t.ask("Receiver latitude (-90..90) > ", 12))
            lon = float(await t.ask("Receiver longitude (-180..180) > ", 12))
            ssn = int(
                await t.ask("Smoothed sunspot number for this scenario [100] > ", 3)
                or "100"
            )
            if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= ssn <= 400):
                raise ValueError
            async with self.forecast_slot:
                forecast = await asyncio.to_thread(prediction, lat, lon, ssn)
            while True:
                t.write("Bands in metres: " + " ".join(map(str, BANDS)) + "\n")
                band = await t.ask("Band / [B] Back > ")
                if band.lower() == "b":
                    return
                if not band.isdigit() or int(band) not in BANDS:
                    continue
                start = int(await t.ask("First UTC hour (0..23) > ", 2))
                end = int(await t.ask("Last UTC hour (0..23) > ", 2))
                if not (0 <= start <= 23 and 0 <= end <= 23):
                    raise ValueError
                t.rule(f"{band} m / {BANDS[int(band)]} MHz", "Circuit reliability")
                for step in range((end - start) % 24 + 1):
                    hour = (start + step) % 24
                    value = forecast[hour][int(band)]
                    t.write(f"{hour:02d}:00Z   ")
                    if value is None:
                        t.write("unavailable\n")
                    else:
                        t.write(f"{value:3}% ")
                        t.meter(value // 5, 20, PALETTE["signal"])
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
            LOG.info("Forecast ended: %s", type(exc).__name__)
            t.write(
                "Check coordinates, sunspot number and hours. If valid, ask the sysop\n"
                "to check the VOACAP installation.\n"
            )
            await t.ask("Enter to return > ")

    async def aprs_send(self, t, user, dest=None):
        try:
            self.radio.check_message_limit()
            if not dest:
                address = await t.ask("APRS destination including optional SSID > ", 9)
                dest = address.strip().upper()
            prefix = f"BBS/{user}: "
            if not CALL.fullmatch(dest):
                raise ValueError("Invalid APRS station.")
            body = await t.ask(
                f"{67 - len(prefix)} ASCII characters available (Enter cancels) > ",
                67 - len(prefix),
            )
            if body:
                await self.radio.send(dest, user, body)
                t.write("Submitted to APRS-IS.\n")
        except (ValueError, OSError) as exc:
            t.paragraph(str(exc))
        await t.ask("Enter to continue > ")

    async def aprs(self, t, user):
        while True:
            t.page("APRS")
            wait = self.radio.message_wait()
            limit = f"One outgoing message per {MESSAGE_INTERVAL} s across all users."
            if wait:
                limit += f" Wait {wait} s."
            t.panel(
                "APRS-IS",
                [
                    f"{STATION}   {self.radio.state['APRS']}",
                    limit,
                    "Incoming mail: use @username to address an operator. Other messages go to the sysop.",
                ],
            )
            t.panel(
                "APRS desk",
                commands=[
                    ("S", "Send message"),
                    ("L", "Station lookup"),
                    ("B", "Back"),
                ],
            )
            cmd = (await t.ask("APRS > ")).strip().lower()
            if cmd == "b":
                return
            if cmd == "s":
                await self.aprs_send(t, user)
            if cmd == "l":
                await self.lookup(t)

    async def lookup(self, t):
        call = (await t.ask("Station callsign, optional SSID > ", 9)).strip().upper()
        if not CALL.fullmatch(call):
            t.write("Invalid callsign.\n")
            return
        while True:
            t.page("APRS")
            t.write(f"Querying aprs.fi for {call} ...  {SOURCE}\n")
            await t.w.drain()
            try:
                rows = await self.directory.lookup(call)
            except LookupUnavailable as exc:
                t.paragraph(str(exc))
                if (await t.ask("[R] Retry / [B] Back > ")).lower() == "r":
                    continue
                return
            if len(rows) == 1:
                if await self.station_card(t, rows[0], single=True) == "r":
                    continue
                return
            while True:
                # Leave space for the full list of up to 16 SSIDs.
                if len(rows) + 15 <= t.rows:
                    t.page("APRS")
                else:
                    t.masthead("APRS  /  STATION LOOKUP")
                t.rule(call, SOURCE)
                if not rows:
                    t.write("No station reports found on aprs.fi.\n")
                else:
                    t.paragraph("Station       Latest position or status report (UTC)")
                for i, row in enumerate(rows, 1):
                    ts = last_report(row)
                    label = f"{row['name']:<9} {utc(ts) if ts else 'Unknown'}"
                    t.write(menu_key(f"{i:2}", label) + "\n")
                cmd = (
                    await t.ask("Station number / [R] Refresh / [B] Back > ")
                ).lower()
                if cmd == "b":
                    return
                if cmd == "r":
                    break
                if cmd.isdigit() and 1 <= int(cmd) <= len(rows):
                    if await self.station_card(t, rows[int(cmd) - 1]) == "r":
                        break

    async def station_card(self, t, row, single=False):
        name = row["name"]
        fields = list(station_fields(row))
        fields.append(("Source", f"{SOURCE}/info/a/{name}"))
        heard = self.db.execute(
            "SELECT seen, details FROM stations WHERE call=?", (name,)
        ).fetchone()
        if heard:
            fields.append(("BBS heard", utc(heard[0])))
            local = json.loads(heard[1] or "{}")
            if local.get("path") and local["path"] != row.get("path"):
                fields.append(("BBS path", local["path"]))

        # Wrap before adding ANSI colour. Continued lines stay under the value.
        indent = 16 if t.span >= 36 else 0
        lines = []
        for label, raw in fields:
            value = clean(raw).strip() or "Not reported"
            if not indent:
                lines.extend(textwrap.wrap(label + ": " + value, t.span))
                continue
            parts = textwrap.wrap(value, t.span - indent, break_on_hyphens=False)
            lines.append(f"{AMBER}{label:<{indent}}{INK}{parts[0]}")
            lines.extend(" " * indent + part for part in parts[1:])

        offset = 0
        while offset < len(lines):
            if t.rows >= 32 and len(lines) + 14 <= t.rows:
                t.page("APRS")
            else:
                t.masthead("APRS  /  STATION LOOKUP")
            t.rule(name, "aprs.fi  /  UTC")
            count = max(1, t.rows - t.page_lines - 1)
            t.write("\n".join(lines[offset : offset + count]) + "\n")
            offset += count
            if offset < len(lines):
                if (await t.ask("Enter for more / [B] Back > ")).strip().lower() == "b":
                    return "b"
        back = "APRS" if single else "matches"
        return (await t.ask(f"[R] Refresh / Enter for {back} > ")).strip().lower()


async def serve(db):
    board = Board(db)
    tasks = [asyncio.create_task(board.guide.refresh_loop())]
    for name in ("DX", "RBN"):
        tasks.append(
            asyncio.create_task(
                board.radio.reconnect(name, lambda n=name: board.radio.cluster(n))
            )
        )
    tasks.append(asyncio.create_task(board.radio.reconnect("APRS", board.radio.aprs)))
    server = await asyncio.start_server(
        board.client,
        os.getenv("GASCAST_BIND", "127.0.0.1"),
        int(os.getenv("GASCAST_PORT", "2323")),
        limit=8192,
    )
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("serve")
    p = subs.add_parser("add-user")
    p.add_argument("username")
    p = subs.add_parser("post")
    p.add_argument("category")
    p.add_argument("title")
    p.add_argument("file", type=Path)
    args = parser.parse_args()
    db = database()
    if args.action == "serve":
        asyncio.run(serve(db))
    elif args.action == "add-user":
        create_user(db, args.username.lower(), getpass.getpass())
    elif args.action == "post":
        post_news(db, args.category, args.title, args.file.read_text())
