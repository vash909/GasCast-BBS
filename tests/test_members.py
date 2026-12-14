import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bbs import Board
from storage import create_user, database
from terminal import SGR


class MemberDirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_directory_selection_and_delivery(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("storage.DATA", path))
        self.enterContext(patch("bbs.DATA", path))
        self.enterContext(patch("storage.ROUNDS", 1000))
        db = database()
        self.addCleanup(db.close)
        create_user(db, "caller", "test-pass")
        # Insert out of order; members who have never logged in also appear.
        for n in reversed(range(1, 13)):
            db.execute("INSERT INTO users(name) VALUES (?)", (f"member{n:02}",))
        server = await asyncio.start_server(Board(db).client, "127.0.0.1", 0)
        async with server:
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", server.sockets[0].getsockname()[1]
            )
            try:
                writer.write(bytes.fromhex("ff fb 1f ff fa 1f 00 50 00 18 ff f0"))
                lines = (
                    "l",
                    "caller",
                    "test-pass",
                    "7",
                    "n",
                    "p",
                    "n",
                    "13",
                    "From home",
                    "First",
                    ".",
                    "",
                    "1",
                    "w",
                    "",
                    "b",
                    "w",
                    "",
                    "2",
                    "From directory",
                    "Second",
                    ".",
                    "",
                    "w",
                    "member04",
                    "Direct",
                    "Third",
                    ".",
                    "",
                    "b",
                    "q",
                )
                writer.write(("\r\n".join(lines) + "\r\n").encode())
                data = await asyncio.wait_for(reader.readuntil(b"73 from GasCast."), 5)
            finally:
                writer.close()
                await writer.wait_closed()
        screens = SGR.sub("", data.decode("ascii", "ignore")).split("\x1b[2J\x1b[H")
        pages = [screen for screen in screens if "REGISTERED NICKNAMES" in screen]
        self.assertIn("[7] Members", "".join(screens))
        self.assertEqual(len(pages), 6)
        self.assertIn("[1] caller", pages[0])
        self.assertIn("[12] member11", pages[0])
        self.assertNotIn("member12", pages[0])
        self.assertIn("[13] member12", pages[1])
        self.assertNotIn("[N] Next", pages[1])
        self.assertIn("[1] caller", pages[2])
        messages = db.execute("SELECT dest, subject FROM mail ORDER BY id")
        self.assertEqual(
            [tuple(msg) for msg in messages],
            [
                ("member12", "From home"),
                ("member01", "From directory"),
                ("member04", "Direct"),
            ],
        )
