import asyncio
import time
import unittest
from types import SimpleNamespace

from bbs import Board
from dxspots import SpotFilters, band_label, mode_label
from radio import SPOT
from terminal import SGR, Terminal


class Capture(bytearray):
    def write(self, data):
        self.extend(data)

    async def drain(self):
        pass


class SpotTests(unittest.IsolatedAsyncioTestCase):
    def test_band_edges_and_report_labels(self):
        for khz, expected in (
            ("13999.9", "Unknown"),
            ("14000", "20m"),
            ("14350", "20m"),
            ("14350.1", "Unknown"),
            ("5357", "60m"),
            ("432200", "70cm"),
            ("..", "Unknown"),
        ):
            self.assertEqual(band_label(khz), expected)
        for report, expected in (
            ("cw 17 WPM", "CW"),
            ("CQ USB", "SSB"),
            ("lsb", "SSB"),
            ("RTTY test", "RTTY"),
            ("FT-8 -14 dB", "FT8"),
            ("TNX QSO", "Unknown"),
            ("FT8ABC", "Unknown"),
            ("CW or SSB?", "Unknown"),
        ):
            self.assertEqual(mode_label(report), expected)
        self.assertIsNone(SPOT.search("DX de RX: 14.0.74 TEST FT8 1200Z"))
        match = SPOT.search("DX de RX: 14074.0 TEST 1200Z")
        self.assertIsNotNone(match)
        self.assertEqual(match[5], "1200")

    async def test_filter_refresh_reset_and_rbn(self):
        now = time.time()

        def spot(call, freq, comment, age=0):
            line = f"DX de RX1: {freq} {call} {comment} 1234Z"
            rx, freq, dx, detail, hour = SPOT.search(line).groups()
            return (now - age, rx, freq, dx, detail or "", hour)

        spots = [
            spot("FT20", "14074", "CQ FT8"),
            spot("CW20", "14023", "CW 30 WPM"),
            spot("FT40", "7074", "FT8"),
            spot("UNK20", "14074", "CQ"),
            spot("STALE", "14074", "FT8", 86401),
        ]
        board = Board.__new__(Board)
        board.radio = SimpleNamespace(
            spots={"DX": spots, "RBN": spots},
            state={"DX": "Receiving", "RBN": "Receiving"},
        )
        filters = SpotFilters()

        async def run(name, keys, cols=80, rows=24):
            reader, writer = asyncio.StreamReader(), Capture()
            term = Terminal(reader, writer)
            term.columns, term.rows = cols, rows
            reader.feed_data(("\r\n".join(keys) + "\r\n").encode())
            await board.spots(term, name, filters)
            pages = SGR.sub("", writer.decode()).split("\x1b[2J\x1b[H")
            return [p for p in pages if "Latest spots" in p]

        pages = await run("DX", ["f", "bad", "20", "m", "ft8", "r", "b"])
        self.assertEqual(len(pages), 4)
        self.assertIn("UNK20", pages[1])
        self.assertNotIn("FT40", pages[1])
        for page in pages[2:]:
            self.assertIn("Band: 20m    Mode: FT8", page)
            self.assertIn("FT20", page)
            for hidden in ("FT40", "CW20", "UNK20", "STALE"):
                self.assertNotIn(hidden, page)
        pages = await run("DX", ["m", "RTTY", "x", "b"], 44, 18)
        self.assertIn("Band: 20m    Mode: FT8", pages[0])
        self.assertIn("No matching spots", pages[1])
        self.assertIn("FT40", pages[2])
        for page in pages:
            self.assertLessEqual(max(map(len, page.splitlines())), 43)
            self.assertLessEqual(len(page.splitlines()), 18)
        pages = await run("RBN", ["CW20", "r", "b"])
        for page in pages:
            self.assertIn("CW20", page)
            self.assertIn("CW 30 WPM", page)
            self.assertIn("RX1", page)
            self.assertNotIn("FT40", page)
