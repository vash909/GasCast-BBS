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

    # Heights live on cell boundaries. Each summit has a slash on one side
    # and a backslash on the other, sharing the same upper corner.
    def ridge(summits, colour, shade, foreground=False):
        peaks = []
        for px, py in summits:
            x, top = round(px * cols / 100), round(py * (rows - 1) / 100)
            if x < 43:
                top = max(5, top)  # Below the five-line wordmark.
            peaks.append((x, top))
        heights = [
            min(top + abs(x - peak) for peak, top in peaks) for x in range(cols + 1)
        ]
        pattern = "        .     '      " if foreground else "       .:        "
        for x, (left, right) in enumerate(pairwise(heights)):
            y = min(left, right) if left != right else left - 1
            edge = "/" if right < left else "\\" if right > left else "_"
            put(x, y, edge, colour)
            for depth in range(1, rows - y):
                index = x + depth * (2 if left > right else -2)
                put(x, y + depth, pattern[index % len(pattern)], shade)
        return heights

    ridge(
        [
            (0, 60),
            (9, 47),
            (18, 38),
            (26, 49),
            (37, 46),
            (48, 41),
            (56, 32),
            (65, 46),
            (75, 58),
            (84, 46),
            (95, 50),
            (100, 58),
        ],
        BLUE,
        TEAL,
    )
    ground = ridge(
        [
            (0, 76),
            (8, 63),
            (21, 59),
            (36, 66),
            (54, 65),
            (68, 61),
            (81, 64),
            (91, 73),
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
        base = max(base, ground[cx] + 1)
        if base >= rows:
            continue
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
    if rows - len(shack) < 5 and shack_x < 43:
        shack_x = 43
        if shack_x + len(shack[-1]) >= mast_x - 2:
            shack = ()
    for i, line in enumerate(shack):
        y = rows - len(shack) + i
        face = line.lstrip()
        put(
            shack_x + len(line) - len(face),
            y,
            face,
            ICE if i < len(shack) - 3 else TEAL,
        )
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
