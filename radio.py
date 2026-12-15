import asyncio
import json
import logging
import math
import os
import re
import sqlite3
import time
from collections import deque
from time import monotonic, time_ns

import aprslib

from storage import deliver
from terminal import clean

STATION = "IU1BOT-4"
MESSAGE_INTERVAL = 120
CALL = re.compile(r"[A-Z0-9]{1,6}(?:-(?:[1-9]|1[0-5]))?")
SPOT = re.compile(
    r"DX de\s+([A-Z0-9/#-]+):?\s+(\d+(?:\.\d+)?)\s+(\S+)\s+(?:(.*?)\s+)?(\d{4})Z\b",
    re.IGNORECASE,
)
LOG = logging.getLogger("radio")


def utc(ts):
    return time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(ts))


def coordinate(value, latitude):
    hemisphere = (
        ("S" if value < 0 else "N") if latitude else ("W" if value < 0 else "E")
    )
    hundredths = round(abs(value) * 6000)
    degrees, minutes = divmod(hundredths, 6000)
    return f"{degrees:0{2 if latitude else 3}d}{minutes // 100:02d}.{minutes % 100:02d}{hemisphere}"


class Radio:
    def __init__(self, db):
        self.db = db
        self.spots = {
            name: deque(maxlen=size) for name, size in (("DX", 400), ("RBN", 20000))
        }
        self.state = dict.fromkeys(("DX", "RBN", "APRS"), "Connecting")
        self.writer = None
        self.verified = False
        self.message_deadline = 0
        row = db.execute(
            "SELECT value FROM service_state WHERE name='last_beacon'"
        ).fetchone()
        self.last_beacon = row[0] if row else 0

    async def reconnect(self, name, connect):
        delay = 2
        while True:
            started = time.monotonic()
            try:
                await connect()
            except (
                OSError,
                EOFError,
                ValueError,
                TimeoutError,
                ConnectionError,
            ) as exc:
                LOG.warning("%s connection ended (%s)", name, type(exc).__name__)
            self.state[name] = "Offline - reconnecting"
            if time.monotonic() - started > 60:
                delay = 2
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)

    async def cluster(self, name):
        defaults = (
            ("dxc.hamserve.uk", 7300)
            if name == "DX"
            else ("telnet.reversebeacon.net", 7000)
        )
        host = os.getenv(name + "_HOST", defaults[0])
        port = int(os.getenv(name + "_PORT", defaults[1]))
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), 15)
        try:
            w.write((os.getenv("CLUSTER_CALL", "IU1BOT") + "\r\n").encode())
            await w.drain()
            self.state[name] = "Connected - waiting for spots"
            while True:
                line = await asyncio.wait_for(r.readline(), 300)
                if not line:
                    return
                match = SPOT.search(line.decode("ascii", "ignore"))
                if match:
                    rx, freq, dx, detail, hour = match.groups()
                    self.spots[name].appendleft(
                        (
                            time.time(),
                            rx,
                            freq,
                            clean(dx.upper()),
                            clean(detail or ""),
                            hour,
                        )
                    )
                    self.state[name] = "Receiving"
        finally:
            w.close()

    async def aprs(self):
        host = os.getenv("APRS_HOST", "euro.aprs2.net")
        port = int(os.getenv("APRS_PORT", "14580"))
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), 15)
        try:
            self.writer = w
            code = os.getenv("APRS_PASSCODE", "-1")
            w.write(
                f"user {STATION} pass {code} vers GasCast 1.0 filter {self.filters()}\r\n".encode()
            )
            await w.drain()
            self.state["APRS"] = "Awaiting login"
            maintenance = 0
            while True:
                raw = await asyncio.wait_for(r.readline(), 120)
                if not raw:
                    return
                line = raw.decode("latin1").rstrip("\r\n")
                if line.startswith("#"):
                    if re.match(
                        r"#\s*logresp\s+" + STATION + r"\s+", line, re.IGNORECASE
                    ):
                        self.verified = bool(
                            re.search(r"\bverified\b", line, re.IGNORECASE)
                        )
                        self.state["APRS"] = (
                            "Verified" if self.verified else "Receive only"
                        )
                else:
                    self.receive(line)
                now = time.time()
                if now >= maintenance:
                    maintenance = now + 60
                    self.db.execute(
                        "DELETE FROM stations WHERE seen < ?", (now - 7 * 86400,)
                    )
                    self.db.execute(
                        "DELETE FROM receipts WHERE seen < ?", (now - 86400,)
                    )
                    self.update_filter()
                if (
                    self.verified
                    and now - self.last_beacon >= 1800
                    and os.getenv("APRS_BEACON") == "yes"
                ):
                    lat = coordinate(float(os.environ["STATION_LAT"]), True)
                    lon = coordinate(float(os.environ["STATION_LON"]), False)
                    self.packet(f"={lat}/{lon}-GasCast")
                    if os.getenv("APRS_OBJECT") == "yes":
                        stamp = time.strftime("%d%H%Mz", time.gmtime(now))
                        object_lon = coordinate(
                            float(
                                os.getenv("APRS_OBJECT_LON", os.environ["STATION_LON"])
                            ),
                            False,
                        )
                        # APRS primary-table ? is the file server icon.
                        self.packet(
                            f";GasCast  *{stamp}{lat}/{object_lon}?telnet 44.30.181.181"
                        )
                    await w.drain()
                    self.last_beacon = now
                    self.db.execute(
                        "INSERT OR REPLACE INTO service_state VALUES('last_beacon', ?)",
                        (int(now),),
                    )
                await w.drain()
        finally:
            self.verified = False
            self.writer = None
            w.close()

    def filters(self):
        filters = [f"g/{STATION}"]
        if os.getenv("STATION_LAT") and os.getenv("STATION_LON"):
            filters.append(
                f"r/{os.environ['STATION_LAT']}/{os.environ['STATION_LON']}/100"
            )
        return " ".join(filters)

    def update_filter(self):
        if self.writer:
            self.writer.write(("#filter " + self.filters() + "\r\n").encode())

    def require_writer(self):
        if not self.verified or not self.writer or self.writer.is_closing():
            raise ConnectionError("APRS-IS is offline or receive only.")
        return self.writer

    def packet(self, info):
        writer = self.require_writer()
        writer.write(f"{STATION}>APRS,TCPIP*:{info}\r\n".encode("ascii"))

    def message_wait(self):
        # A monotonic deadline protects live sessions during clock adjustments.
        # The persisted UTC deadline also covers service restarts.
        row = self.db.execute(
            "SELECT value FROM service_state WHERE name='aprs_message_after_ns'"
        ).fetchone()
        remaining = (row[0] - time_ns()) / 1_000_000_000 if row else 0
        return math.ceil(max(0, remaining, self.message_deadline - monotonic()))

    def check_message_limit(self):
        wait = self.message_wait()
        if wait:
            raise ValueError(f"{STATION} is shared. Try again in {wait} s.")

    async def send(self, dest, user, text):
        body = f"BBS/{user}: {text}"
        if (
            not CALL.fullmatch(dest)
            or not text.strip()
            or len(body) > 67
            or not body.isascii()
            or not body.isprintable()
            or any(c in body for c in "{|~")
        ):
            raise ValueError("Invalid address or message. APRS excludes {, | and ~.")
        writer = self.require_writer()
        self.check_message_limit()
        now = time_ns()
        # Claim the station in one autocommitted statement before any network
        # output. Keep the claim if delivery becomes uncertain during drain.
        try:
            claimed = self.db.execute(
                """INSERT INTO service_state(name, value) VALUES('aprs_message_after_ns', ?)
                   ON CONFLICT(name) DO UPDATE SET value=excluded.value
                   WHERE service_state.value <= ?""",
                (now + MESSAGE_INTERVAL * 1_000_000_000, now),
            ).rowcount
        except sqlite3.Error as exc:
            raise ConnectionError("APRS messaging temporarily unavailable.") from exc
        if not claimed:
            raise ValueError(
                f"{STATION} is shared. Try again in {self.message_wait()} s."
            )
        self.message_deadline = monotonic() + MESSAGE_INTERVAL
        self.packet(f":{dest:<9}:{body}")
        await writer.drain()

    def receive(self, line):
        # Keep last-heard metadata even for unrecognized APRS payload formats.
        header, colon, payload = line.partition(":")
        src, arrow, route = header.partition(">")
        if not (colon and arrow and CALL.fullmatch(src) and payload):
            return
        try:
            p = aprslib.parse(line)
        except (
            aprslib.ParseError,
            aprslib.UnknownFormat,
            ValueError,
            IndexError,
            KeyError,
            TypeError,
            OverflowError,
        ):
            p = {"from": src, "path": route.split(",")[1:]}
        now = int(time.time())
        row = self.db.execute(
            "SELECT details FROM stations WHERE call=?", (src,)
        ).fetchone()
        info = json.loads(row[0]) if row else {}
        info["path"] = ",".join(p.get("path", []))
        if p.get("format") in ("object", "item", "thirdparty"):
            # Object coordinates belong to the named object, not its reporter.
            p = {"from": src}
        if "latitude" in p and "longitude" in p:
            info["latitude"], info["longitude"] = p["latitude"], p["longitude"]
            info["position heard"] = utc(now)
            info["position report"] = utc(p.get("timestamp") or now)
        for field in ("speed", "course", "altitude", "comment", "status"):
            if field in p:
                info[field] = p[field]
        self.db.execute(
            "INSERT OR REPLACE INTO stations VALUES(?,?,?)",
            (src, now, json.dumps(info)),
        )
        if p.get("addresse") != STATION or "message_text" not in p:
            return
        body = clean(p["message_text"])
        token = p.get("msgNo", "")
        previous = self.db.execute(
            "SELECT body FROM receipts WHERE sender=? AND token=?", (src, token)
        ).fetchone()
        if not token or not previous or previous[0] != body:
            target = re.match(r"^@([a-z0-9_-]{2,16})(?:\s|$)", body, re.IGNORECASE)
            dest = target[1].lower() if target else "sysop"
            if not self.db.execute(
                "SELECT 1 FROM users WHERE name=?", (dest,)
            ).fetchone():
                dest = "sysop"
            self.db.execute("BEGIN")
            try:
                deliver(self.db, dest, "APRS/" + src, "APRS message from " + src, body)
                if token:
                    self.db.execute(
                        "INSERT OR REPLACE INTO receipts VALUES(?,?,?,?)",
                        (src, token, body, now),
                    )
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        if self.verified and re.fullmatch(r"[a-zA-Z0-9]{1,5}", str(token)):
            self.packet(f":{src:<9}:ack{token}")
