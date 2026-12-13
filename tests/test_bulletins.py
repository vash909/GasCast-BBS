import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bbs import Board
from storage import can_publish, create_user, database
from terminal import SGR


class BulletinTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("storage.DATA", directory))
        self.enterContext(patch("bbs.DATA", directory))
        self.enterContext(patch("storage.ROUNDS", 1000))
        # Start with the account schema from the release before bulletin roles.
        legacy = sqlite3.connect(directory / "bbs.sqlite")
        legacy.execute(
            "CREATE TABLE users(name TEXT PRIMARY KEY, salt BLOB, digest BLOB)"
        )
        for name in ("sysop", "editor", "reader"):
            create_user(legacy, name, "test-password")
        legacy.commit()
        legacy.close()
        self.db = database()
        self.addCleanup(self.db.close)
        self.server = await asyncio.start_server(Board(self.db).client, "127.0.0.1", 0)
        self.addAsyncCleanup(self.server.wait_closed)
        self.addCleanup(self.server.close)

    async def send(self, line, until):
        self.writer.write((line + "\r\n").encode())
        data = await asyncio.wait_for(self.reader.readuntil(until.encode()), 5)
        return SGR.sub("", data.decode("ascii", "ignore"))

    async def login(self, name):
        port = self.server.sockets[0].getsockname()[1]
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        self.addAsyncCleanup(self.writer.wait_closed)
        self.addCleanup(self.writer.close)
        self.writer.write(bytes.fromhex("ff fb 1f ff fa 1f 00 78 00 28 ff f0"))
        await asyncio.wait_for(self.reader.readuntil(b"Select > "), 5)
        await self.send("l", "Username > ")
        await self.send(name, "Password > ")
        home = await self.send("test-password", "@ GasCast > ")
        self.assertNotIn("/sysop", home)
        self.assertNotIn("SYSOP DESK", home)

    async def test_publish_permissions_and_public_readback(self):
        await self.login("reader")
        self.assertNotIn("SYSOP DESK", await self.send("/sysop", "@ GasCast > "))
        await self.send("q", "73 from GasCast.")

        await self.login("sysop")
        self.assertIn(
            "Grant bulletin access", await self.send("/sysop", "Sysop desk > ")
        )
        await self.send("g", "Enter to cancel > ")
        self.assertIn(
            "No such account", await self.send("missing", "Enter for sysop desk > ")
        )
        await self.send("", "Sysop desk > ")
        await self.send("g", "Enter to cancel > ")
        await self.send("EDITOR", "[y/N] > ")
        await self.send("n", "Enter for sysop desk > ")
        self.assertFalse(can_publish(self.db, "editor"))
        await self.send("", "Sysop desk > ")
        await self.send("g", "Enter to cancel > ")
        await self.send("Editor", "[y/N] > ")
        await self.send("y", "Enter for sysop desk > ")
        await self.send("", "Sysop desk > ")
        await self.send("g", "Enter to cancel > ")
        self.assertIn(
            "already publish", await self.send("editor", "Enter for sysop desk > ")
        )
        await self.send("", "Sysop desk > ")
        await self.send("b", "@ GasCast > ")
        await self.send("q", "73 from GasCast.")
        reopened = database()
        try:
            self.assertTrue(can_publish(reopened, "editor"))
        finally:
            reopened.close()

        await self.login("editor")
        self.assertNotIn(
            "Grant bulletin access", await self.send("/sysop", "Sysop desk > ")
        )
        self.assertNotIn("Registered nickname", await self.send("g", "Sysop desk > "))
        await self.send("w", "Enter to cancel > ")
        await self.send("1", "Enter to cancel > ")
        await self.send("Abandoned", "/cancel discards.")
        await self.send("/cancel", "Enter for sysop desk > ")
        await self.send("", "Sysop desk > ")
        await self.send("w", "Enter to cancel > ")
        await self.send("n", "Enter to cancel > ")
        await self.send("Field notes", "Enter to cancel > ")
        await self.send("Antenna day", "/cancel discards.")
        preview = await self.send("First line\r\nSecond line\r\n.", "[y/N] > ")
        self.assertIn("First line\r\nSecond line", preview)
        self.assertIn(
            "Bulletin published", await self.send("y", "Enter for sysop desk > ")
        )
        await self.send("", "Sysop desk > ")
        await self.send("b", "@ GasCast > ")
        await self.send("q", "73 from GasCast.")
        articles = self.db.execute("SELECT id,title FROM news ORDER BY id").fetchall()
        self.assertEqual(
            [row["title"] for row in articles], ["Welcome to GasCast", "Antenna day"]
        )
        self.assertFalse(can_publish(self.db, "reader"))

        await self.login("reader")
        self.assertIn("[1] Field notes", await self.send("2", "[B] Back > "))
        self.assertIn("Antenna day", await self.send("1", "[B] Categories > "))
        article = await self.send(str(articles[-1]["id"]), "Enter for articles > ")
        self.assertIn("First line\r\nSecond line", article)
