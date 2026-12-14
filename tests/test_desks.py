import asyncio
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from bbs import Board
from bulletins import FeedCache, cve_page, kp_history, severity, weather_report
from storage import create_user, database
from terminal import SGR


class FeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_stale_and_concurrent_reads(self):
        cache = FeedCache()
        load = Mock(side_effect=[42, OSError()])
        answers = await asyncio.gather(cache.read("day", load), cache.read("day", load))
        self.assertEqual(answers, [(42, ""), (42, "")])
        self.assertEqual(load.call_count, 1)
        cache.items["day"] = 42, 0, ""
        value, warning = await cache.read("day", load)
        self.assertEqual(value, 42)
        self.assertIn("cached", warning)
        self.assertIsNone(
            (await cache.read("tomorrow", Mock(side_effect=OSError())))[0]
        )

    def test_weather_and_timestamped_history(self):
        bulletin = ":Issued: 2026 Dec 14 1505 UTC\n# source\nSolar flux 105.\n\nNo storms predicted."
        with patch("bulletins.fetch", return_value=bulletin):
            issue, body = weather_report()
            self.assertIn("1505 UTC", issue)
            self.assertEqual(body, ["Solar flux 105.", "No storms predicted."])
        for payload in [
            [
                {"time_tag": "2026-12-14T06:00:00", "Kp": 3.67},
                {"time_tag": "2026-12-14T00:00:00", "Kp": 1},
            ],
            [
                ["time_tag", "Kp"],
                ["2026-12-14 00:00:00", 1],
                ["2026-12-14 06:00:00", 3.67],
            ],
        ]:
            with patch("bulletins.fetch", return_value=json.dumps(payload)):
                history = kp_history()
                self.assertEqual(len(history), 8)
                self.assertEqual([v for _, v in history[-3:]], [1, None, 3.67])

    def test_day_query_and_severity_preference(self):
        cve = {
            "id": "CVE-2026-1234",
            "published": "2026-12-14T00:15:12",
            "descriptions": [{"lang": "en", "value": "Test advisory."}],
            "metrics": {
                "cvssMetricV31": [
                    {
                        "type": "Secondary",
                        "cvssData": {"baseScore": 7.8, "baseSeverity": "HIGH"},
                    },
                    {
                        "type": "Primary",
                        "cvssData": {"baseScore": 9.1, "baseSeverity": "CRITICAL"},
                    },
                ]
            },
        }
        with patch(
            "bulletins.fetch",
            return_value=json.dumps(
                {"totalResults": 17, "vulnerabilities": [{"cve": cve}]}
            ),
        ) as req:
            total, rows = cve_page("2026-12-14", 8, 8)
            self.assertEqual(total, 17)
            self.assertEqual(rows[0][1:3], ("CRITICAL", "CVSS 3.1 / 9.1"))
            url = req.call_args.args[0]
            self.assertIn("pubStartDate=2026-12-14T00", url)
            self.assertIn("pubEndDate=2026-12-14T23", url)
            self.assertIn("startIndex=8", url)
        self.assertEqual(severity({})[0], "UNRATED")
        self.assertEqual(
            severity(
                {
                    "cvssMetricV2": [
                        {"baseSeverity": "MEDIUM", "cvssData": {"baseScore": 5.0}}
                    ]
                }
            ),
            ("MEDIUM", "CVSS 2.0 / 5.0"),
        )


class SkedTests(unittest.IsolatedAsyncioTestCase):
    async def test_telnet_post_reopen_mail_withdraw_and_expire(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("storage.DATA", path))
        self.enterContext(patch("bbs.DATA", path))
        self.enterContext(patch("storage.ROUNDS", 1000))
        db = database()
        for nick in ("host", "guest"):
            create_user(db, nick, "test-pass")

        async def visit(db, nick, commands):
            server = await asyncio.start_server(Board(db).client, "127.0.0.1", 0)
            async with server:
                r, w = await asyncio.open_connection(
                    "127.0.0.1", server.sockets[0].getsockname()[1]
                )
                try:
                    w.write(bytes.fromhex("ff fb 1f ff fa 1f 00 50 00 18 ff f0"))
                    w.write(
                        (
                            "\r\n".join(
                                ["l", nick, "test-pass", "9", *commands, "b", "q"]
                            )
                            + "\r\n"
                        ).encode()
                    )
                    return SGR.sub(
                        "",
                        (
                            await asyncio.wait_for(r.readuntil(b"73 from GasCast."), 5)
                        ).decode("ascii", "ignore"),
                    )
                finally:
                    w.close()
                    await w.wait_closed()

        future = (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
        try:
            created = await visit(
                db,
                "host",
                [
                    "w",
                    "/cancel",
                    "w",
                    future,
                    "60",
                    "144.300 MHz",
                    "SSB",
                    "JN44",
                    "Antenna test",
                    "y",
                    "",
                ],
            )
            self.assertIn("Sked published.", created)
        finally:
            db.close()
        db = database()
        self.addCleanup(db.close)
        db.execute(
            "INSERT INTO skeds(owner,start,finish,band,mode,locator,note) VALUES('host','2000-01-01 10:00','2000-01-01 11:00','2m','FM','','expired')"
        )
        result = await visit(db, "guest", ["1", "m", "I can join.", ".", ""])
        self.assertIn("Appointment", result)
        self.assertNotIn("Cancel sked", result)
        self.assertIn("Delivered.", result)
        self.assertEqual(
            tuple(db.execute("SELECT dest,sender,body FROM mail").fetchone()),
            ("host", "guest", "I can join."),
        )
        self.assertEqual(db.execute("SELECT count(*) FROM skeds").fetchone()[0], 1)
        result = await visit(db, "host", ["1", "d", "y"])
        self.assertIn("No skeds scheduled.", result)
        self.assertEqual(db.execute("SELECT count(*) FROM skeds").fetchone()[0], 0)
