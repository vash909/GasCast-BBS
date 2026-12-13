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
