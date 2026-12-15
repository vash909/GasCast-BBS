"""GasCast QTH, drawn in terminal cells: mountain ridgelines, shack and Yagi."""

from functools import lru_cache
from itertools import pairwise

from artwork import (
    AMBER,
    GREY,
    GOLD,
    SNOW,
    WHITE,
    INK,
    SHADE,
    LABEL,
    PALETTE,
    lettering,
    render_cells,
)


@lru_cache(maxsize=12)
def landscape(cols, rows):
    # Compose back to front so cables, lattice gaps and illuminated windows
    # retain their silhouettes against the mountains.
    grid = [[(" ", INK)] * cols for _ in range(rows)]

    def put(x, y, text, colour):
        if 0 <= y < rows:
            for i, char in enumerate(text, x):
                if 0 <= i < cols:
                    grid[y][i] = (char, colour)

    large = rows >= 16
    sign_top = 1 if large else 0
    mast_x = round(cols * 0.73)
    # Keep a black sky so the bright outlines read on compact terminals.
    sun = (8, 14, 18, 20, 20, 18, 14, 8) if large else (5, 9, 11, 9, 5)
    if rows < 11:
        sun = (5, 9, 9, 5)
    sun_x = min(round(cols * 0.91), cols - max(sun) // 2 - 1)
    sun_y = max(1, rows // 4 - 1)
    for y, size in enumerate(sun):
        upper = y < len(sun) // 2
        colour = PALETTE["sun" if upper else "hot"]
        stroke = " " if y < 2 else ("-" if y % 2 else "=")
        put(sun_x - size // 2, sun_y + y, stroke * size, colour)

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
        put(int(cols * x), int(rows * y), star, GREY)

    # Heights live on cell boundaries. Each summit has a slash on one side
    # and a backslash on the other, sharing the same upper corner.
    def ridge(summits, foreground=False):
        peaks = []
        for px, py in summits:
            x, top = round(px * cols / 100), round(py * (rows - 1) / 100)
            if x < 43:
                # Leave room for the sign and a strip of snow on short screens.
                top = max((8 if large else 5) + (2 if foreground else 0), top)
            peaks.append((x, top))
        heights = [
            min(top + abs(x - peak) for peak, top in peaks) for x in range(cols + 1)
        ]
        # Snow catches the light on the right face. Dark hatching on the
        # lower slopes silhouettes the foothills against the last strip of sky.
        for x, (left, right) in enumerate(pairwise(heights)):
            y = min(left, right) if left != right else left - 1
            lit = right > left
            edge = "/" if right < left else "\\" if lit else "_"
            put(x, y, edge, INK if foreground else WHITE)
            for depth in range(1, rows - y):
                index = x + depth * (2 if lit else -2)
                if foreground:
                    shade = INK if lit else GREY
                    pattern = "/:..    " if lit else "  .     "
                elif lit:
                    shade = SNOW if depth <= 2 else LABEL
                    pattern = " .:  // "
                else:
                    shade = SHADE
                    pattern = "  .: .  "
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
        foreground=True,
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
            put(cx, base - 2, "^", INK)
            put(cx - 1, base - 1, "/^\\", INK)
        put(cx - 1, base, "/|\\", WHITE)

    # Guy wires run to anchors outside the foundation.
    apex = 5 if large else 3
    for y in range(apex, rows - 1):
        reach = 2 + round((y - apex) * cols * 0.17 / max(1, rows - 2 - apex))
        put(mast_x - reach, y, ".", WHITE)
        put(mast_x + reach, y, ".", INK)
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
    if rows == 8:
        shack = ("   _||______", "  /:/:/:/:/\\", "  |[+]_||[]|")
    elif rows == 9:
        # The compact home has four cells of height below the sign.
        shack = ("   _||______", "  /:/:/:/:/\\", " | [+] _ |[]|", " |____|_||__|")
    shack_x = mast_x - (len(shack[-1]) + cols // 9)
    if rows - len(shack) < 5 and shack_x < 43:
        shack_x = 43
        if shack_x + len(shack[-1]) >= mast_x - 2:
            shack = ()
    for i, line in enumerate(shack):
        y = rows - len(shack) + i
        face = line.lstrip()
        # Clear the mountain behind the entire roof, including its gable.
        start_x = shack_x + len(line) - len(face)
        put(start_x, y, face, WHITE)
        for offset, ch in enumerate(face):
            if ch == ":":
                put(start_x + offset, y, ch, GREY)
        for window in ("[++]", "[+]", "[]"):
            start = line.find(window)
            while start >= 0:
                put(shack_x + start, y, window, PALETTE["sun"])
                start = line.find(window, start + len(window))

    # Directional array, rotator, alternating steel braces and climbing ladder.
    boom = min(11 if large else 7, mast_x - 44)
    put(mast_x - boom, 1, "=" * (2 * boom + 1), WHITE)
    for offset in range(1 - boom, boom, 4 if large else 3):
        for y, char in enumerate("|+|"):
            put(mast_x + offset, y, char, WHITE if y == 1 else INK)
    put(mast_x - 1, 2, "[o]", GOLD)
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
        put(
            mast_x - half,
            y,
            "|" + brace + "|",
            PALETTE["steel"] if course == 3 else WHITE,
        )
        if large:
            put(mast_x + half + 1, y, ":" if y % 2 else "=", INK)
    foot = 6 if large else 4
    put(mast_x - foot, rows - 1, "[" + "_" * (foot * 2 - 1) + "]", INK)

    # The wordmark has its own negative space, even at the compact height.
    for y, line in enumerate(lettering("GASCAST"), sign_top):
        grid[y][1 : 1 + len(line)] = line

    if large:
        put(2, 7, " A M A T E U R   R A D I O   B B S ", LABEL)
        put(37, 7, "///", AMBER)

    return [render_cells(row) for row in grid]
