import re
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from propagation import BANDS, PREFIX, compute


@unittest.skipUnless((PREFIX / "bin/voacapl").is_file(), "native VOACAP required")
class NativeForecastTests(unittest.TestCase):
    def test_sunspots_and_band_columns_match_engine_report(self):
        execute = subprocess.run
        reports = []

        def capture(*args, **kwargs):
            result = execute(*args, **kwargs)
            reports.append((Path(kwargs["cwd"]) / "path.out").read_text())
            return result

        for ssn in (5, 100):
            compute.cache_clear()
            with patch("propagation.subprocess.run", side_effect=capture):
                table = compute(2026, 12, 44.37, 9.34, 40.71, -74, ssn)
            report = reports[-1]
            self.assertEqual(float(re.search(r"SSN =\s*([\d.]+)", report)[1]), ssn)
            self.assertEqual(set(table), set(range(24)))
            for block in re.split(r"(?m)(?=^\s*\d+\.0 .* FREQ\s*$)", report):
                reliability = re.search(r"(?m)^( +[\d. -]+) REL\s*$", block)
                if reliability:
                    hour = int(float(block.split()[0])) % 24
                    values = reliability[1].split()[1 : 1 + len(BANDS)]
                    self.assertEqual(
                        list(table[hour].values()),
                        [round(100 * float(v)) for v in values],
                    )
