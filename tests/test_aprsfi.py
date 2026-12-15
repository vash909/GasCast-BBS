import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from aprsfi import LookupUnavailable, StationDirectory


class DirectoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"APRS_FI_API_KEY": "unit-test-key"})
        env.start()
        self.addCleanup(env.stop)
        connection = patch("aprsfi.http.client.HTTPSConnection")
        self.connect = connection.start()
        self.addCleanup(connection.stop)
        self.directory = StationDirectory()
        self.conn = self.connect.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200

    async def test_base_queries_all_ssids_in_one_request(self):
        self.response.read.return_value = json.dumps(
            {
                "result": "ok",
                "entries": [
                    {"name": "TEST", "lasttime": "60"},
                    {
                        "name": "TEST-2",
                        "lasttime": "40",
                        "status_lasttime": "70",
                        "speed": "0",
                    },
                    {"name": "OTHER", "lasttime": "80"},
                    {"name": "TEST-1", "type": "o"},
                ],
            }
        ).encode()
        matches = await self.directory.lookup("TEST")
        self.assertEqual([x["name"] for x in matches], ["TEST-2", "TEST"])
        path = self.conn.request.call_args.args[1]
        query = parse_qs(urlsplit(path).query)
        self.assertEqual(
            query["name"], [",".join(["TEST", *(f"TEST-{i}" for i in range(1, 16))])]
        )
        self.assertEqual(query["what"], ["loc"])
        self.assertEqual(await self.directory.lookup("TEST"), matches)
        self.connect.assert_called_once()

    async def test_exact_empty_and_auth_failure(self):
        self.response.read.return_value = b'{"result":"ok","entries":[]}'
        self.assertEqual(await self.directory.lookup("TEST-2"), [])
        self.assertEqual(
            parse_qs(urlsplit(self.conn.request.call_args.args[1]).query)["name"],
            ["TEST-2"],
        )
        self.response.read.return_value = (
            b'{"result":"fail","description":"wrong API key"}'
        )
        with self.assertRaisesRegex(LookupUnavailable, "credentials"):
            await self.directory.lookup("TEST-3")
        with self.assertRaisesRegex(LookupUnavailable, "temporarily"):
            await self.directory.lookup("TEST-4")
        self.assertEqual(self.connect.call_count, 2)

    async def test_missing_key_and_invalid_response(self):
        with (
            patch.dict("os.environ", {"APRS_FI_API_KEY": ""}),
            self.assertRaisesRegex(LookupUnavailable, "API key"),
        ):
            await self.directory.lookup("TEST")
        self.connect.assert_not_called()
        self.response.read.return_value = b"not JSON"
        with self.assertRaisesRegex(LookupUnavailable, "Could not read"):
            await self.directory.lookup("TEST")


class StationCardTests(unittest.IsolatedAsyncioTestCase):
    async def lookup(self, entries, commands, heard=None):
        import asyncio
        from unittest.mock import AsyncMock, Mock

        from bbs import Board
        from terminal import SGR, Terminal

        db = Mock()
        db.execute.return_value.fetchone.return_value = None
        board = Board(db)
        board.db.execute.return_value.fetchone.return_value = heard
        board.directory.lookup = AsyncMock(return_value=entries)
        reader, writer = asyncio.StreamReader(), Mock()
        reader.feed_data(("\r".join(commands) + "\r").encode())
        reader.feed_eof()
        writer.drain = AsyncMock()
        await board.lookup(Terminal(reader, writer))
        data = b"".join(call.args[0] for call in writer.write.call_args_list)
        return SGR.sub("", data.decode("ascii")).split("\x1b[2J\x1b[H")

    async def test_one_match_opens_immediately_and_keeps_paths_separate(self):
        row = dict(
            name="TEST-2",
            type="w",
            lat=0,
            lng="-4.25",
            speed=0,
            course=0,
            altitude=0,
            symbol="/_",
            comment="Weather",
            status="Sunny",
            srccall="TEST-2",
            dstcall="APRS",
            path="WIDE1-1,qAR,IGATE",
            phg="1234",
            time=60,
            lasttime=120,
            status_lasttime=180,
        )
        screens = await self.lookup(
            [row], ["TEST-2", ""], (240, '{"path":"TCPIP*,qAC,LOCAL"}')
        )
        self.assertNotIn("Station number", "".join(screens))
        for value in (
            "0  /  -4.25",
            "0 km/h",
            "0 deg",
            "0 m",
            "Weather",
            "Sunny",
            "/_",
            "TEST-2 > APRS",
            "1234",
            "WIDE1-1,qAR,IGATE",
            "TCPIP*,qAC,LOCAL",
            "00:01Z",
            "00:02Z",
            "00:03Z",
            "00:04Z",
        ):
            self.assertIn(value, screens[-1])

    async def test_multiple_matches_and_paginated_report(self):
        rows = [
            {"name": "TEST"},
            {"name": "TEST-1", "comment": "x" * 1400 + "\x1b[2JEND"},
        ]
        screens = await self.lookup(rows, ["TEST", "2", "", "", "b"])
        self.assertIn("Station number", screens[2])
        self.assertIn("Enter for more", screens[3])
        self.assertIn("END", screens[4])
        self.assertNotIn("\x1b", screens[4])
        self.assertIn("Station number", screens[5])
        for page in screens[3:5]:
            self.assertLessEqual(len(page.splitlines()), 24)
            self.assertLess(max(map(len, page.splitlines())), 80)
