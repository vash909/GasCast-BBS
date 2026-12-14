"""Receive-side labels for DX cluster spots. Frequencies are in kHz."""

import re
from dataclasses import dataclass

# ADIF 3.1.5 band enumeration, used for international spot reporting.
BANDS_KHZ = {
    "2190m": (135.7, 137.8),
    "630m": (472, 479),
    "560m": (501, 504),
    "160m": (1800, 2000),
    "80m": (3500, 4000),
    "60m": (5060, 5450),
    "40m": (7000, 7300),
    "30m": (10100, 10150),
    "20m": (14000, 14350),
    "17m": (18068, 18168),
    "15m": (21000, 21450),
    "12m": (24890, 24990),
    "10m": (28000, 29700),
    "8m": (40000, 45000),
    "6m": (50000, 54000),
    "5m": (54000.001, 69900),
    "4m": (70000, 71000),
    "2m": (144000, 148000),
    "1.25m": (222000, 225000),
    "70cm": (420000, 450000),
    "33cm": (902000, 928000),
    "23cm": (1240000, 1300000),
    "13cm": (2300000, 2450000),
    "9cm": (3300000, 3500000),
    "6cm": (5650000, 5925000),
    "3cm": (10000000, 10500000),
}

MODE_NAMES = {
    "CW": ("CW", "MORSE"),
    "SSB": ("SSB", "USB", "LSB"),
    "RTTY": ("RTTY",),
    "FT8": ("FT8", "FT-8"),
    "FT4": ("FT4", "FT-4"),
    "FM": ("FM",),
}
MODE_ALIASES = {
    alias: name for name, aliases in MODE_NAMES.items() for alias in aliases
}
MODE_TOKEN = re.compile(r"\b(?:" + "|".join(map(re.escape, MODE_ALIASES)) + r")\b")


def band_label(khz):
    try:
        frequency = float(khz)
    except ValueError:
        return "Unknown"
    return next(
        (band for band, (lo, hi) in BANDS_KHZ.items() if lo <= frequency <= hi),
        "Unknown",
    )


def mode_label(report):
    modes = {MODE_ALIASES[token] for token in MODE_TOKEN.findall(report.upper())}
    return modes.pop() if len(modes) == 1 else "Unknown"


@dataclass
class SpotFilters:
    band: str = "All"
    mode: str = "All"

    def matches(self, band, mode):
        return (self.band == "All" or self.band == band) and (
            self.mode == "All" or self.mode == mode
        )
