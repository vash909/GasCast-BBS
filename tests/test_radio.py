import asyncio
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

    def is_closing(self):
        return False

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

    async def test_station_cooldown_shared_persistent_and_exact(self):
        with (
            patch("radio.time_ns", return_value=10_000_000_000) as clock,
            patch("radio.monotonic", return_value=10) as elapsed,
        ):
            results = await asyncio.gather(
                self.radio.send("TEST", "operator", "Hello"),
                self.radio.send("TEST-2", "sysop", "Reply"),
                return_exceptions=True,
            )
            self.assertEqual(len(self.radio.writer.lines), 1)
            self.assertIsInstance(results[1], ValueError)
            self.assertIn("120 s", str(results[1]))
            clock.return_value = 130_000_000_000
            self.assertEqual(self.radio.message_wait(), 120)
            restarted = Radio(self.db)
            restarted.writer = Sink()
            restarted.verified = True
            clock.return_value -= 1
            with self.assertRaisesRegex(ValueError, "1 s"):
                await restarted.send("TEST", "sysop", "Too soon")
            clock.return_value += 1
            elapsed.return_value = 130
            await restarted.send("TEST", "sysop", "Ready")
            self.assertEqual(len(restarted.writer.lines), 1)
            self.assertEqual(self.radio.message_wait(), 120)

    async def test_rejected_input_and_automatic_packets_do_not_use_the_slot(self):
        for bad in ("  ", "bad\nline"):
            with self.assertRaises(ValueError):
                await self.radio.send("TEST", "operator", bad)
        self.radio.verified = False
        with self.assertRaises(ConnectionError):
            await self.radio.send("TEST", "operator", "Offline")
        self.radio.verified = True
        self.radio.packet("=4421.94N/00920.54E-GasCast")
        self.assertEqual(self.radio.message_wait(), 0)
        await self.radio.send("TEST", "operator", "Hello")
        self.radio.receive(f"TEST>APRS,TCPIP*::{STATION:<9}:Hello{{19")
        self.assertTrue(self.radio.writer.lines[-1].endswith(b":ack19\r\n"))
        with self.assertRaises(ValueError):
            await self.radio.send("TEST", "operator", "Again")

    async def test_failed_drain_keeps_reservation(self):
        with (
            patch.object(self.radio.writer, "drain", side_effect=ConnectionError),
            self.assertRaises(ConnectionError),
        ):
            await self.radio.send("TEST", "operator", "Hello")
        with self.assertRaises(ValueError):
            await self.radio.send("TEST", "operator", "Retry")
        self.assertEqual(len(self.radio.writer.lines), 1)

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
