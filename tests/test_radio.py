import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import storage
from radio import STATION, Radio, coordinate


class Sink:
    def __init__(self):
        self.lines = []

    def write(self, data):
        self.lines.append(data)

    async def drain(self):
        pass


class RadioTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        with patch.object(storage, "DATA", Path(data.name)):
            self.db = storage.database()
        self.addCleanup(self.db.close)
        self.db.execute("INSERT INTO users(name) VALUES ('operator')")
        self.radio = Radio(self.db)
        self.radio.writer = Sink()
        self.radio.verified = True

    async def test_send_limit_and_shared_station(self):
        text = "X" * (67 - len("BBS/operator: "))
        await self.radio.send("TEST-7", "operator", text)
        self.assertEqual(
            self.radio.writer.lines,
            [f"{STATION}>APRS,TCPIP*::TEST-7   :BBS/operator: {text}\r\n".encode()],
        )
        for bad in (text + "X", "bad\nline", "bad{text"):
            with self.assertRaises(ValueError):
                await self.radio.send("TEST-7", "operator", bad)
        self.radio.verified = False
        with self.assertRaises(ConnectionError):
            await self.radio.send("TEST-7", "operator", "Hello")

    async def test_mail_routing_and_retransmission(self):
        head = f"TEST-7>APRS,TCPIP*::{STATION:<9}:"
        for msg in (
            "@operator Hello{32",
            "@operator Hello{32",
            "Unaddressed",
            "@unknown test",
            "ack17",
        ):
            self.radio.receive(head + msg)
        self.assertEqual(
            [
                tuple(r)
                for r in self.db.execute("SELECT dest,sender FROM mail ORDER BY id")
            ],
            [
                ("operator", "APRS/TEST-7"),
                ("sysop", "APRS/TEST-7"),
                ("sysop", "APRS/TEST-7"),
            ],
        )
        self.assertEqual(
            self.radio.writer.lines, [b"IU1BOT-4>APRS,TCPIP*::TEST-7   :ack32\r\n"] * 2
        )

    async def test_position_and_last_packet(self):
        import json

        self.radio.receive(
            "TEST-7>APRS,TCPIP*:!4421.94N/00920.54E>123/045/A=001000Radio"
        )
        self.radio.receive("TEST-7>APRS,WIDE1-1:>At the summit")
        data = json.loads(
            self.db.execute(
                "SELECT details FROM stations WHERE call='TEST-7'"
            ).fetchone()[0]
        )
        self.assertAlmostEqual(data["latitude"], 44.365667, 5)
        self.assertAlmostEqual(data["speed"], 45 * 1.852, 1)
        self.assertAlmostEqual(data["altitude"], 304.8, 1)
        self.assertEqual(
            (data["path"], data["status"], data["course"]),
            ("WIDE1-1", "At the summit", 123),
        )
        self.assertEqual(coordinate(44.3655888383307, True), "4421.94N")
        self.assertEqual(coordinate(9.342405589620556, False), "00920.54E")
