import os
import subprocess
import tempfile
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

BANDS = {
    80: 3.55,
    40: 7.05,
    30: 10.12,
    20: 14.05,
    17: 18.09,
    15: 21.05,
    12: 24.91,
    10: 28.05,
}
PREFIX = Path(os.getenv("VOACAP_PREFIX", "/opt/gascast-voacap"))


def point(lat, lon):
    return (
        f"{abs(lat):.2f}{'S' if lat < 0 else 'N'}",
        f"{abs(lon):.2f}{'W' if lon < 0 else 'E'}",
    )


def prediction(rxlat, rxlon, ssn):
    month = datetime.now(UTC)
    return compute(
        month.year,
        month.month,
        float(os.environ["STATION_LAT"]),
        float(os.environ["STATION_LON"]),
        rxlat,
        rxlon,
        ssn,
    )


@lru_cache(maxsize=32)
def compute(year, month, txlat, txlon, rxlat, rxlon, ssn):
    txa, txo = point(txlat, txlon)
    rxa, rxo = point(rxlat, rxlon)
    cards = [
        "COEFFS    CCIR",
        "TIME          1   24    1    1",
        f"MONTH     {year:5d}{month:5.2f}",
        f"SUNSPOT   {ssn:5.1f}",
        "LABEL     GasCast             Destination",
        f"CIRCUIT   {txa:>6}{txo:>10}{rxa:>10}{rxo:>10}  S     0",
        "SYSTEM       1. 145. 0.10  90. 24.0 3.00 0.10",
        "FPROB      1.00 1.00 1.00 0.00",
        "ANTENNA       1    1    2   30     0.000[default/ccir.000     ]  0.0    0.1000",
        "ANTENNA       2    2    2   30     0.000[default/ccir.000     ]  0.0    0.0000",
        "FREQUENCY " + "".join(f"{freq:5.2f}" for freq in BANDS.values()),
        "METHOD       30    0",
        "EXECUTE",
        "QUIT",
    ]
    with tempfile.TemporaryDirectory() as run:
        dest = Path(run)
        (dest / "path.dat").write_text("\n".join(cards) + "\n")
        subprocess.run(
            [
                PREFIX / "bin/voacapl",
                "-s",
                "--run-dir=" + run,
                PREFIX / "share/voacapl/itshfbc",
                "path.dat",
                "path.out",
            ],
            cwd=run,
            check=True,
            timeout=30,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        lines = (dest / "path.out").read_text(errors="replace").splitlines()
    result = {}
    hour = None
    for line in lines:
        if line.rstrip().endswith(" FREQ"):
            hour = int(float(line[:6])) % 24
        if hour is not None and line.rstrip().endswith(" REL"):
            values = [
                line[i : i + 5].strip() for i in range(11, 11 + 5 * len(BANDS), 5)
            ]
            result[hour] = {
                band: round(100 * float(v)) if v != "-" else None
                for band, v in zip(BANDS, values)
            }
    if len(result) != 24:
        raise ValueError("Incomplete prediction")
    return result
