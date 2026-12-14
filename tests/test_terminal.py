import asyncio
import unittest

from artwork import SCENES
from landscape import landscape
from terminal import SGR, Terminal, painted, width


class Capture(bytearray):
    def write(self, data):
        self.extend(data)

    async def drain(self):
        pass


class TerminalTests(unittest.IsolatedAsyncioTestCase):
    async def test_size_frames_early_keys_and_secret_echo(self):
        reader, writer = asyncio.StreamReader(), Capture()
        term = Terminal(reader, writer)
        reader.feed_data(bytes.fromhex("ff fd 01 ff fb 1f ff fa 1f 00 78"))
        asyncio.get_running_loop().call_soon(
            reader.feed_data, bytes.fromhex("00 28 ff f0") + b"l\r\n"
        )
        await term.negotiate()
        self.assertIn(bytes.fromhex("ff fd 1f"), writer)
        self.assertEqual((term.columns, term.rows), (120, 40))
        self.assertEqual(await term.ask("> "), "l")
        reader.feed_data(bytes.fromhex("ff fa 1f 00 ff ff 00 18 ff f0") + b"hidden\r")
        self.assertEqual(await term.ask("Password > ", secret=True), "hidden")
        self.assertNotIn(b"hidden", writer)
        self.assertEqual((term.columns, term.rows), (255, 24))

    async def test_refusal_keeps_compact_layout(self):
        reader = asyncio.StreamReader()
        term = Terminal(reader, Capture())
        reader.feed_data(bytes.fromhex("ff fc 1f"))
        await term.negotiate()
        self.assertEqual((term.columns, term.rows), (80, 24))

    def test_art_and_home_fit(self):
        for cols, rows in (
            (80, 24),
            (100, 30),
            (120, 40),
            (132, 50),
            (133, 50),
            (192, 60),
            (255, 64),
            (44, 18),
        ):
            for title in ("GasCast BBS", *SCENES):
                with self.subTest(cols=cols, rows=rows, title=title):
                    writer = Capture()
                    term = Terminal(None, writer)
                    term.columns, term.rows = cols, rows
                    if title == "GasCast BBS":
                        term.home(
                            {
                                "CPU": "Mobile AMD Sempron(tm) Processor 2800+",
                                "RAM": "62/421 MiB used",
                                "Disk": "0.2/71.7 GiB used",
                                "uname -a": "Linux i686 7.3.8-0-lts #1-Alpine SMP PREEMPT_DYNAMIC 2026-12-07 20:36:12 i686 Linux",
                            }
                        )
                    else:
                        term.page(title)
                    lines = (
                        SGR.sub("", writer.decode())
                        .replace("\x1b[2J\x1b[H", "")
                        .splitlines()
                    )
                    self.assertLessEqual(max(map(width, lines)), cols - 1)
                    self.assertLess(len(lines), rows)
                    if title == "GasCast BBS":
                        self.assertTrue(any("XZ Group" in line for line in lines))
                        for command in "123456789CQ":
                            self.assertTrue(
                                any(f"[{command}]" in line for line in lines)
                            )

    def test_envelope_seal_and_folds_share_an_axis(self):
        rows = [SGR.sub("", row) for row in painted(SCENES["Mail"][0])]
        start = rows[0].index(".---")
        mirror = str.maketrans("()/\\", ")(\\/")
        for row in rows:
            envelope = row[start:]
            self.assertEqual(envelope, envelope[::-1].translate(mirror))
            self.assertEqual(len(envelope), len(rows[0]) - start)

    def test_home_summit_meets_at_a_single_corner(self):
        for cols, rows in ((79, 12), (99, 16), (119, 24), (132, 24)):
            drawing = [SGR.sub("", line) for line in landscape(cols, rows)]
            x, y = round(cols * 0.56), round((rows - 1) * 0.32)
            self.assertEqual(drawing[y][x - 1 : x + 1], "/\\")
            self.assertEqual(drawing[y + 1][x - 2], "/")
            self.assertEqual(drawing[y + 1][x + 1], "\\")

    def test_tower_axis_and_panel_divider_at_maximum_width(self):
        for columns in (132, 133, 192, 255):
            for home in (False, True):
                writer = Capture()
                term = Terminal(None, writer)
                term.columns, term.rows = columns, 50
                if home:
                    term.home(
                        {
                            "CPU": "Sempron",
                            "RAM": "62/421 MiB used",
                            "Disk": "1/72 GiB used",
                            "uname -a": "Linux i686 test",
                        }
                    )
                else:
                    term.page("GasCast BBS")
                lines = SGR.sub("", writer.decode()).splitlines()
                rotor = next(i for i, line in enumerate(lines) if "[o]" in line)
                axis = lines[rotor].index("[o]") + 1
                for line in lines[rotor + 1 :]:
                    if "[___________]" in line:
                        self.assertEqual(line.index("[___________]") + 6, axis)
                        break
                    lo, hi = line.rindex("|", 0, axis), line.index("|", axis + 1)
                    self.assertEqual(lo + hi, 2 * axis)
                else:
                    self.fail("Missing tower foundation")
                if home:
                    table = lines[
                        next(
                            i for i, l in enumerate(lines) if "[ MAIN MENU ]" in l
                        ) : -1
                    ]
                    boundary = table[0].index("|", 1)
                    self.assertTrue(all(line[boundary] == "|" for line in table))
