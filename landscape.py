"""GasCast QTH, drawn in terminal cells: mountain ridgelines, shack and Yagi."""

from functools import lru_cache
from itertools import pairwise

from artwork import AMBER, BLUE, COPPER, ICE, INK, LOGO, PALETTE, TEAL, WHITE


@lru_cache(maxsize=12)
def landscape(cols, rows):
    # Compose back to front so cables, lattice gaps and illuminated windows
    # retain their silhouettes against the mountains.
    grid = [[(" ", BLUE)] * cols for _ in range(rows)]

    def put(x, y, text, colour):
        if 0 <= y < rows:
            for i, char in enumerate(text, x):
                if 0 <= i < cols:
                    grid[y][i] = (char, colour)

    large = rows >= 16
    mast_x = round(cols * 0.73)
    sun_x = round(cols * 0.91)
    sun_y = max(2, rows // 4 - 1)
    sun = (
        (
            ".------.",
            ".:========:.",
            ":============:",
            "(##############)",
            "'=============='",
            ":------------:",
            "'-........-'",
        )
        if large
        else (".---.", ":=====:", "(=======)", "'-----'")
    )
    for y, line in enumerate(sun):
        put(sun_x - len(line) // 2, sun_y + y, line, AMBER if y < 3 else COPPER)

    for x, y, star in (
        (0.04, 0.04, "."),
        (0.38, 0.09, "+"),
        (0.47, 0.02, "."),
        (0.52, 0.19, "."),
        (0.62, 0.09, "*"),
        (0.81, 0.02, "."),
        (0.97, 0.05, "+"),
        (0.45, 0.32, "."),
    ):
        put(int(cols * x), int(rows * y), star, BLUE)

    # Traced mountain profiles, with a different hatch on each face.
    def ridge(points, colour, shade, foreground=False):
        peaks = [
            (round(x * (cols - 1) / 100), round(y * (rows - 1) / 100))
            for x, y in points
        ]
        previous = peaks[0][1]
        for (x0, y0), (x1, y1) in pairwise(peaks):
            for x in range(x0, x1 + 1):
                y = round(y0 + (y1 - y0) * (x - x0) / max(1, x1 - x0))
                edge = "/" if y < previous else "\\" if y > previous else "_"
                put(x, y, edge, colour)
                for depth in range(1, rows - y):
                    pattern = "      .:    '   " if foreground else "     .:/    "
                    char = pattern[(x + depth * (2 if y0 > y1 else -2)) % len(pattern)]
                    put(x, y + depth, char, shade)
                previous = y

    ridge(
        [
            (0, 62),
            (6, 48),
            (10, 56),
            (16, 37),
            (21, 55),
            (24, 49),
            (30, 62),
            (36, 50),
            (42, 60),
            (50, 38),
            (53, 44),
            (57, 33),
            (63, 52),
            (67, 49),
            (75, 64),
            (84, 47),
            (89, 57),
            (93, 48),
            (100, 61),
        ],
        BLUE,
        TEAL,
    )
    ridge(
        [
            (0, 77),
            (8, 62),
            (13, 69),
            (21, 58),
            (29, 74),
            (37, 65),
            (44, 75),
            (54, 62),
            (60, 70),
            (69, 60),
            (74, 72),
            (81, 62),
            (90, 72),
            (100, 60),
        ],
        TEAL,
        BLUE,
        True,
    )

    # Pines on the near ridge; the larger trees have distinct branch tiers.
    for x, y in (
        (0.02, 0.75),
        (0.07, 0.84),
        (0.14, 0.79),
        (0.21, 0.89),
        (0.30, 0.81),
        (0.35, 0.91),
        (0.58, 0.84),
        (0.84, 0.80),
        (0.88, 0.90),
        (0.96, 0.75),
        (0.99, 0.88),
    ):
        cx, base = int(cols * x), int((rows - 1) * y)
        if large:
            put(cx, base - 2, "^", TEAL)
            put(cx - 1, base - 1, "/^\\", TEAL)
        put(cx - 1, base, "/|\\", TEAL)

    # Guy wires run to anchors outside the foundation.
    apex = 5 if large else 3
    for y in range(apex, rows - 1):
        reach = 2 + round((y - apex) * cols * 0.17 / max(1, rows - 2 - apex))
        put(mast_x - reach, y, ".", ICE)
        put(mast_x + reach, y, ".", TEAL)
    shack = (
        (
            "       ||=        __",
            "     __||________|==|__",
            "    /::/::/::/::/:::/  \\",
            "   /::/::/::/::/:::/ /\\ \\",
            "  /__/__/__/__/___/ /__\\ \\",
            "  | [++][++] ___  | .--. |",
            "  | [++][++] |o|  | |..| |",
            "  |__________|_|__|_|__|_|",
        )
        if large
        else (
            "   _||______",
            "  /:/:/:/:/\\",
            " /_______/  \\",
            " | [+] _ |[]|",
            " |____|_||__|",
        )
    )
    shack_x = mast_x - (len(shack[-1]) + cols // 9)
    for i, line in enumerate(shack):
        y = rows - len(shack) + i
        put(shack_x, y, line, ICE if i < len(shack) - 3 else TEAL)
        for window in ("[++]", "[+]", "[]"):
            start = line.find(window)
            while start >= 0:
                put(shack_x + start, y, window, AMBER)
                start = line.find(window, start + len(window))

    # Directional array, rotator, alternating steel braces and climbing ladder.
    boom = 11 if large else 7
    put(mast_x - boom, 1, "=" * (2 * boom + 1), ICE)
    for offset in range(1 - boom, boom, 4 if large else 3):
        for y, char in enumerate("|+|"):
            put(mast_x + offset, y, char, WHITE if y == 1 else TEAL)
    put(mast_x - 1, 2, "[o]", WHITE)
    for y in range(3, rows - 1):
        half = 1 + round((y - 3) * (4 if large else 2) / max(1, rows - 5))
        inner = 2 * half - 1
        course = (y - 3) % 4
        if course == 3:
            brace = "=" * inner
        else:
            brace = [" "] * inner
            pos = round((inner - 1) * course / 2)
            brace[pos], brace[inner - 1 - pos] = "\\", "/"
            if pos == inner - 1 - pos:
                brace[pos] = "X"
            brace = "".join(brace)
        put(mast_x - half, y, "|" + brace + "|", WHITE)
        if large:
            put(mast_x + half + 1, y, ":" if y % 2 else "=", TEAL)
    foot = 6 if large else 4
    put(mast_x - foot, rows - 1, "[" + "_" * (foot * 2 - 1) + "]", TEAL)

    # Reserve the upper left for the lettering, keeping its negative space black.
    for y, line in enumerate(LOGO.strip().splitlines()):
        colour, letters = PALETTE[line[1]], line[3:]
        put(1, y, letters.ljust(42), colour)

    if large:
        put(2, 6, "A M A T E U R   R A D I O   B B S", ICE)

    result = []
    for row in grid:
        line = []
        active = None
        for char, colour in row:
            if char != " " and active != colour:
                line.append(colour)
                active = colour
            line.append(char)
        result.append("".join(line).rstrip() + INK)
    return result
