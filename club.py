"""Local community posts and the monthly Telnet BBS Guide."""

import asyncio
import json
import re
import time
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from io import BytesIO
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from artwork import AMBER, INK
from terminal import clean

GUIDE = "https://www.telnetbbsguide.com"


def latest_line(db):
    row = db.execute(
        "SELECT author,body FROM posts WHERE kind='One Liners' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return f"{row[0]}> {row[1]}" if row else ""


async def posts(t, db, user, kind):
    wall = kind == "The Wall"
    limit = 220 if wall else 56
    offset = 0
    while True:
        t.page(kind)
        t.rule("Public posts", "Latest first / UTC")
        lines = 1 + (limit + min(t.span, 104) - 1) // min(t.span, 104)
        size = max(1, min(12, (t.rows - t.page_lines - 3) // lines))
        rows = db.execute(
            "SELECT id,author,created,body FROM posts WHERE kind=? ORDER BY id DESC LIMIT ? OFFSET ?",
            (kind, size + 1, offset),
        ).fetchall()
        if not rows and offset:
            offset = max(0, offset - size)
            continue
        if not rows:
            t.paragraph("No posts yet. Leave the first message!")
        for ident, author, created, body in rows[:size]:
            t.write(AMBER + f"#{ident}  {author}" + INK + f"  {created[:16]}\n")
            t.paragraph(body)
        t.shortcuts(
            [
                ("W", "Write"),
                ("D", "Delete"),
                ("N", "Next"),
                ("P", "Previous"),
                ("B", "Back"),
            ]
        )
        cmd = (await t.ask(kind + " > ")).strip().lower()
        if cmd == "b":
            return
        if cmd == "n" and len(rows) > size:
            offset += size
        if cmd == "p":
            offset = max(0, offset - size)
        if cmd == "w":
            if not wall:
                t.paragraph("The latest one-liner appears on the home screen.")
            body = (
                await t.ask(f"Public text (max {limit}, Enter cancels) > ", limit)
            ).strip()
            if body:
                db.execute(
                    "INSERT INTO posts(kind,author,body) VALUES(?,?,?)",
                    (kind, user, body),
                )
                offset = 0
        if cmd == "d":
            target = (await t.ask("Post ID to remove > ", 10)).strip()
            if any(
                str(i) == target and (author == user or user == "sysop")
                for i, author, *_ in rows[:size]
            ):
                db.execute("DELETE FROM posts WHERE id=? AND kind=?", (target, kind))
            else:
                await t.ask("Choose your own post on this page. Enter > ")


def download_guide(month):
    url = f"{GUIDE}/bbslist/ibbs{month:%m%y}.zip"
    with urlopen(
        Request(url, headers={"User-Agent": "GasCast-BBS/1.0"}), timeout=15
    ) as response:
        data = response.read(4000001)
    if len(data) > 4000000:
        raise ValueError("Oversized directory")
    with ZipFile(BytesIO(data)) as archive:
        if archive.getinfo("syncterm.lst").file_size > 1000000:
            raise ValueError("Oversized directory")
        listing = archive.read("syncterm.lst").decode("cp437")
    records = []
    for name, section in re.findall(
        r"^\[([^\r\n]+)\]\s*$(.*?)(?=^\[|\Z)", listing, re.MULTILINE | re.DOTALL
    ):
        fields = dict(
            re.findall(r"^\s*(\w+)[ \t]*=[ \t]*([^\r\n]*)", section, re.MULTILINE)
        )
        host = fields.get("Address", "").strip()
        port = fields.get("Port", "23").strip()
        if (
            fields.get("ConnectionType", "Telnet").strip().lower() == "telnet"
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:-]{0,252}", host)
            and port.isdecimal()
            and len(port) <= 5
            and 0 < int(port) < 65536
        ):
            records.append((clean(name)[:120], host, port))
    if not records:
        raise ValueError("Empty BBS directory")
    return records


class Guide:
    def __init__(self, db):
        self.db = db
        self.lock = asyncio.Lock()
        self.retry_after = 0

    async def update(self):
        async with self.lock:
            now = datetime.now(UTC)
            if time.monotonic() < self.retry_after:
                return
            stored = self.db.execute(
                "SELECT edition FROM bbs_guide WHERE id=1"
            ).fetchone()
            for month in (now, now.replace(day=1) - timedelta(days=1)):
                edition = month.strftime("%Y-%m")
                if stored and stored[0] >= edition:
                    return
                try:
                    records = await asyncio.to_thread(download_guide, month)
                except (
                    OSError,
                    ValueError,
                    HTTPException,
                    BadZipFile,
                    KeyError,
                    ZlibError,
                    RuntimeError,
                    EOFError,
                ):
                    self.retry_after = time.monotonic() + 3600
                    if stored:
                        return
                    continue
                self.db.execute(
                    "INSERT OR REPLACE INTO bbs_guide VALUES(1,?,?)",
                    (edition, json.dumps(records)),
                )
                return

    async def refresh_loop(self):
        while True:
            await self.update()
            await asyncio.sleep(6 * 3600)

    async def browse(self, t):
        query, offset = "", 0
        t.masthead("BBS Directory")
        t.write("Reading the Telnet BBS Guide ...\n")
        await t.w.drain()
        await self.update()
        stored = self.db.execute(
            "SELECT edition,listing FROM bbs_guide WHERE id=1"
        ).fetchone()
        if not stored:
            await t.ask("Directory unavailable. Enter for home > ")
            return
        edition, data = stored
        records = json.loads(data)
        while True:
            t.page("BBS Directory")
            matches = [r for r in records if query in " ".join(r).lower()]
            t.rule("Telnet BBS Guide " + edition, GUIDE)
            t.paragraph(f"{len(matches)} matches   Search: {query or 'All'}")
            size = max(1, min(32, t.rows - t.page_lines - 3))
            page = matches[offset : offset + size]
            for i, (name, host, port) in enumerate(page, 1):
                prefix = f"[{i:2}] "
                width = min(30, t.span // 3)
                t.write(
                    (prefix + name[:width].ljust(width) + "  " + host + ":" + port)[
                        : t.span
                    ]
                    + "\n"
                )
            t.shortcuts(
                [("F", "Find"), ("N", "Next"), ("P", "Previous"), ("B", "Back")]
            )
            cmd = (await t.ask("Number for details / command > ")).strip().lower()
            if cmd == "b":
                return
            if cmd == "f":
                query = (
                    (await t.ask("Name or host (Enter clears) > ", 40)).strip().lower()
                )
                offset = 0
            elif cmd == "n" and offset + size < len(matches):
                offset += size
            elif cmd == "p":
                offset = max(0, offset - size)
            elif cmd.isdigit() and 1 <= int(cmd) <= len(page):
                name, host, port = page[int(cmd) - 1]
                t.panel("Telnet", [name, f"telnet {host} {port}"])
                await t.ask("Enter for directory > ")
