import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import storage
from activations import load_spots
from club import Guide, latest_line, posts
from terminal import Terminal
from vintage import SYSTEM, personal_disk, run_console


class Capture(bytearray):
    def write(self, data):
        self.extend(data)

    async def drain(self):
        pass


class AdditionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("storage.DATA", root))
        self.db = storage.database()
        self.addCleanup(self.db.close)
        for user in ("alice", "bob", "sysop"):
            self.db.execute("INSERT INTO users(name) VALUES(?)", (user,))

    def test_spot_units_and_aliases(self):
        sota = {
            "callsign": "TEST/P",
            "frequency_mhz": 14.074,
            "mode": "FT-8",
            "spotted_utc": "2026-12-15T10:00:00Z",
            "ref": "W7A/GI-009",
        }
        pota = {
            "activator": "TEST/P",
            "frequency": "14074",
            "mode": "FT8",
            "spotTime": "2026-12-15T10:00:00",
            "reference": "US-6305",
        }
        with patch(
            "activations.fetch",
            side_effect=[
                json.dumps({"ok": True, "spots": [{}, sota]}),
                json.dumps([pota]),
            ],
        ):
            for feed in ("SOTA", "POTA"):
                (row,) = load_spots(feed)
                self.assertEqual(
                    (row["kHz"], row["Band"], row["Mode"]), ("14074", "20m", "FT8")
                )

    async def test_directory_keeps_last_good_edition(self):
        guide = Guide(self.db)
        self.db.execute("INSERT INTO bbs_guide VALUES(1,'2020-01','[]')")
        with patch("club.download_guide", side_effect=OSError()) as fetch:
            await asyncio.gather(guide.update(), guide.update())
            fetch.assert_called_once()
        self.assertEqual(
            self.db.execute("SELECT edition FROM bbs_guide").fetchone()[0], "2020-01"
        )

    async def test_liner_visibility_and_moderation(self):
        for user, keys, expected in [
            ("alice", "w\rhello\rb\r", "alice> hello"),
            ("bob", "d\r1\r\rb\r", "alice> hello"),
            ("sysop", "d\r1\rb\r", ""),
        ]:
            reader = asyncio.StreamReader()
            reader.feed_data(keys.encode())
            reader.feed_eof()
            await posts(Terminal(reader, Capture()), self.db, user, "One Liners")
            self.assertEqual(latest_line(self.db), expected)

    @unittest.skipUnless((SYSTEM / "console").is_file(), "native Z80 console required")
    async def test_basic_and_cpm_share_only_the_callers_disk(self):
        async def visit(user, basic, steps):
            reader, writer = asyncio.StreamReader(), Capture()
            t = Terminal(reader, writer)
            task = asyncio.create_task(run_console(t, user, basic))
            try:
                async with asyncio.timeout(10):
                    for marker, command in steps:
                        while marker not in writer:
                            if task.done():
                                await task
                                self.fail("console exited early")
                            await asyncio.sleep(0.02)
                        writer.clear()
                        reader.feed_data(command)
                    await task
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        await visit(
            "alice",
            True,
            [
                (b"\r\n>", b"10 PRINT 123*45\r"),
                (b"\r\n>", b"RUN\r"),
                (b"5535\r\n>", b'SAVE "HELLO"\r'),
                (b"\r\n>", b"~"),
            ],
        )
        await visit("alice", False, [(b"A>", b"DIR B:\r"), (b"HELLO", b"~")])
        with personal_disk("bob") as other:
            self.assertNotIn(b"HELLO", other.read())
