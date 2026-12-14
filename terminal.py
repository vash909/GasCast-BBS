import asyncio
import re
import textwrap
from collections import deque

from artwork import (
    AMBER,
    ICE,
    INK,
    LEAF,
    LOGO,
    PALETTE,
    SCENES,
    TEAL,
    WHITE,
)
from landscape import landscape

IAC, WILL, WONT, DO, DONT, SB, SE = 255, 251, 252, 253, 254, 250, 240
ECHO, SGA, NAWS = 1, 3, 31
SGR = re.compile(r"\x1b\[[0-9;]*m")


def clean(value):
    return "".join(ch if 32 <= ord(ch) < 127 else " " for ch in str(value))


def painted(drawing):
    return drawing.strip("\n").format_map(PALETTE).splitlines()


def width(text):
    return len(SGR.sub("", text))


def menu_key(letter, label):
    return f"{TEAL}[{AMBER}{letter}{TEAL}]{INK} {label}"


class Terminal:
    def __init__(self, reader, writer):
        self.r, self.w = reader, writer
        self.skip_lf = False
        self.echo = False
        self.columns, self.rows = 80, 24
        self._size_received = False
        self._command = None
        self._sub = bytearray()
        self._keys = deque()

    @property
    def span(self):
        # Keep the last column free on terminals with immediate autowrap.
        return min(132, max(1, self.columns - 1))

    def write(self, s):
        self.w.write(s.replace("\n", "\r\n").encode("ascii", "replace"))

    def _decode(self, data):
        """Decode incrementally; option frames and escaped IAC may cross TCP reads."""
        for b in data:
            state = self._command
            if state is None:
                if b == IAC:
                    self._command = IAC
                else:
                    self._keys.append(b)
            elif state == IAC:
                self._command = b if b in (WILL, WONT, DO, DONT, SB) else None
                if b == SB:
                    self._sub.clear()
            elif state == SB:
                if b == IAC:
                    self._command = SE
                elif len(self._sub) < 6:
                    self._sub.append(b)
            elif state == SE:
                if b == IAC:
                    if len(self._sub) < 6:
                        self._sub.append(IAC)
                    self._command = SB
                else:
                    if b == SE and len(self._sub) == 5 and self._sub[0] == NAWS:
                        self.columns = (
                            int.from_bytes(self._sub[1:3], "big") or self.columns
                        )
                        self.rows = int.from_bytes(self._sub[3:5], "big") or self.rows
                        self._size_received = True
                    self._command = None
            else:
                if state in (DO, DONT) and b == ECHO:
                    self.echo = state == DO
                elif state == WONT and b == NAWS:
                    self._size_received = True
                elif state == WILL and b != NAWS:
                    self.w.write(bytes((IAC, DONT, b)))
                elif state == DO and b != SGA:
                    self.w.write(bytes((IAC, WONT, b)))
                self._command = None

    async def _read(self):
        data = await self.r.read(512)
        if not data:
            raise EOFError
        self._decode(data)

    async def negotiate(self):
        self.w.write(bytes((IAC, WILL, ECHO, IAC, WILL, SGA, IAC, DO, NAWS)))
        await self.w.drain()
        # Raw clients can wait for the banner before sending a single byte.
        try:
            async with asyncio.timeout(0.35):
                while not self._size_received and not self._keys:
                    await self._read()
        except TimeoutError:
            pass

    def rule(self, label="", end=""):
        gap = self.span - len(label) - len(end) - 6
        if gap < 1:
            self.write(ICE + label[: self.span] + INK + "\n")
        else:
            self.write(
                TEAL
                + "+ "
                + ICE
                + label
                + TEAL
                + " "
                + "-" * gap
                + " "
                + WHITE
                + end
                + TEAL
                + " +"
                + INK
                + "\n"
            )

    def picture(self, panels):
        """Center a group of illustrations, aligning each panel on its midline."""
        sizes = [max(map(width, lines)) for lines in panels]
        height = max(map(len, panels))
        free = self.span - sum(sizes)
        if free < 0:
            return
        gap = max(1, free // (len(panels) + 1))
        pad = max(0, (free - gap * (len(panels) - 1)) // 2)
        for y in range(height):
            cells = []
            for lines, size in zip(panels, sizes):
                i = y - (height - len(lines)) // 2
                line = lines[i] if 0 <= i < len(lines) else ""
                cells.append(line + " " * (size - width(line)))
            self.write(" " * pad + (" " * gap).join(cells).rstrip() + INK + "\n")

    def page(self, title):
        self.write(INK + "\x1b[2J\x1b[H")
        home = title == "GasCast BBS"
        self.rule("GASCAST  /  AMATEUR RADIO" if home else title.upper(), "IU1BOT-4")
        if self.rows < 18 or self.span < 52:
            return
        if home:
            if self.span >= 64:
                self.write(
                    "\n".join(landscape(self.span, min(24, self.rows - 12))) + "\n"
                )
            else:
                self.picture([painted(LOGO)])
        else:
            main, detail = (painted(art) for art in SCENES[title])
            panels = [main]
            if self.span >= max(map(width, main)) + max(map(width, detail)) + 6:
                panels.append(detail)
            if self.rows >= 32:
                self.write("\n")
            self.picture(panels)
        if self.rows >= 32:
            self.write("\n")
        self.write(TEAL + "-" * self.span + INK + "\n")

    def home(self, info):
        span = self.span
        paired = span >= 72
        left = min(58, (span - 5) * 44 // 100) if paired else max(1, span - 4)
        right = span - left - 7 if paired else left

        def tab(label, size):
            return (
                TEAL
                + "[ "
                + ICE
                + label
                + TEAL
                + " ]"
                + "-" * max(0, size - len(label) - 4)
                + INK
            )

        def choices(a, b):
            first = menu_key(*a)
            return first + " " * max(1, left // 2 - width(first)) + menu_key(*b)

        board = choices(("1", "Mail"), ("2", "News"))
        dx = choices(("3", "DX Cluster"), ("4", "RBN spots" if left >= 31 else "RBN"))
        hf = choices(("5", "HF / VOACAP"), ("6", "APRS"))
        members = menu_key("7", "Members")
        logout = menu_key("Q", "Log off")

        def group(title, entries):
            heading = ".-[ " + title + " ]"
            lines = [TEAL + heading + "-" * (left - len(heading) - 1) + "." + INK]
            for entry in entries:
                lines.append(
                    TEAL
                    + "|"
                    + INK
                    + entry
                    + " " * (left - width(entry) - 2)
                    + TEAL
                    + "|"
                    + INK
                )
            return [*lines, TEAL + "'" + "-" * (left - 2) + "'" + INK]

        station = []
        for label, value in info.items():
            lines = textwrap.wrap(clean(value), max(1, right - len(label) - 2))
            prefix = ICE + label + INK + "  "
            for i, line in enumerate(lines):
                station.append((prefix if i == 0 else " " * (len(label) + 2)) + line)
        station.append(ICE + "XZ Group" + INK + "  https://xzgroup.net")
        motto = textwrap.wrap(
            "This BBS proudly runs on hardware rescued from the trash.", right
        )
        if paired and self.rows >= 29:
            station.append("")
        station.extend(AMBER + line + INK for line in motto)

        if paired:
            menu = [
                tab("MAIN MENU", left),
                *group("Local board", [board, members]),
                *group("Radio desk", [dx, hf]),
                logout,
            ]
            station.insert(0, tab("STATION", right))
            body = []
            for n in range(max(len(menu), len(station))):
                a = menu[n] if n < len(menu) else ""
                b = station[n] if n < len(station) else ""
                body.append(
                    TEAL
                    + "| "
                    + INK
                    + a
                    + " " * (left - width(a))
                    + TEAL
                    + " | "
                    + INK
                    + b
                    + " " * (right - width(b))
                    + TEAL
                    + " |"
                    + INK
                )
            border = TEAL + "+" + "-" * (left + 2) + "+" + "-" * (right + 2) + "+" + INK
            body.append(border)
        else:
            if (
                width(board) + width(members) + 2 <= span
                and width(hf) + width(logout) + 2 <= span
            ):
                menu = [board + "  " + members, dx, hf + "  " + logout]
            else:
                menu = [board, dx, hf, members + "  " + logout]
            body = [tab("MAIN MENU", left), *menu, tab("STATION", right), *station]

        self.write(INK + "\x1b[2J\x1b[H")
        self.rule("GASCAST  /  AMATEUR RADIO", "IU1BOT-4")
        height = min(24, self.rows - len(body) - 3)
        if height >= 7 and span >= 64:
            self.write("\n".join(landscape(span, height)) + "\n")
        for line in body:
            self.write(line + "\n")

    def paragraph(self, s):
        for line in s.splitlines():
            self.write(textwrap.fill(clean(line), min(self.span, 104)) + "\n")

    async def ask(self, prompt, limit=100, secret=False):
        self.write(LEAF + prompt + INK)
        await self.w.drain()
        buf = bytearray()
        overflow = False
        async with asyncio.timeout(600):
            while True:
                while not self._keys:
                    await self._read()
                b = self._keys.popleft()
                if self.skip_lf:
                    self.skip_lf = False
                    if b in (0, 10):
                        continue
                if b in (10, 13):
                    self.skip_lf = b == 13
                    if self.echo or secret:
                        self.write("\n")
                    if overflow:
                        self.write("Input too long. Try again.\n")
                        self.write(LEAF + prompt + INK)
                        buf.clear()
                        overflow = False
                        continue
                    return buf.decode("ascii")
                if b in (8, 127) and buf:
                    buf.pop()
                    if self.echo and not secret:
                        self.write("\b \b")
                elif 32 <= b < 127:
                    if len(buf) >= limit:
                        overflow = True
                    else:
                        buf.append(b)
                        if self.echo and not secret:
                            self.w.write(bytes([b]))
