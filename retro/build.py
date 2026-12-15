"""Build the offline Z80 console and its system disk from pinned upstream files."""

import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

CORE = "https://raw.githubusercontent.com/superzazu/z80/d64fe10a2274e5e40019b1086bf7d8990cbc5f23/"
FILES = {
    "LICENSE-z80pack": (
        "https://raw.githubusercontent.com/udo-munk/z80pack/91fd28eb04e675c2127df88ed3f40675e15282e2/LICENSE",
        "e23596559cc34a4ddb7fe2ec14425f9e7bbb54a059cf5e848c4592ac1b023cb1",
    ),
    "z80.c": (
        CORE + "z80.c",
        "d82e99d025b4ec0d0d0dac29ef83e4bb41c7d2fc15592e13be4057bbf17f0698",
    ),
    "z80.h": (
        CORE + "z80.h",
        "d27e46daf7d3c661ace78918fe5315632bc82c79e351126709c541b80e01f5aa",
    ),
    "LICENSE": (
        CORE + "LICENSE",
        "e1fe7a1f2c90220ad9eff4bdcd3b4059f3897101bcd924c208bfcbe8c38ca6d5",
    ),
    "cpm.dsk": (
        "https://raw.githubusercontent.com/udo-munk/z80pack/91fd28eb04e675c2127df88ed3f40675e15282e2/cpmsim/disks/library/cpm22-1.dsk",
        "86ac7cb1bdd6bac05fe6299b50f94cb26a047022ce00135fbecf7bbc5d3303d2",
    ),
    "BBCZ80V5.zip": (
        "https://www.bbcbasic.co.uk/bbcbasic/BBCZ80V5.zip",
        "0be11009f0d44d14fd373c90a644a2056b3f87ac801cd34e7a406c4917a12254",
    ),
}

# IBM single-density 8-inch floppy, two reserved tracks, six-sector skew.
SKEW = (
    1,
    7,
    13,
    19,
    25,
    5,
    11,
    17,
    23,
    3,
    9,
    15,
    21,
    2,
    8,
    14,
    20,
    26,
    6,
    12,
    18,
    24,
    4,
    10,
    16,
    22,
)


def system_disk(root):
    disk = bytearray((root / "cpm.dsk").read_bytes())

    def sector(i):
        track, n = divmod(i, 26)
        offset = ((track + 2) * 26 + SKEW[n] - 1) * 128
        return memoryview(disk)[offset : offset + 128]

    # Repack the distribution's CP/M utilities, adding BBC BASIC to A:.
    files = {}
    keep = {
        b"DIR",
        b"ED",
        b"STAT",
        b"PIP",
        b"ASM",
        b"LOAD",
        b"BYE",
        b"DUMP",
        b"DDT",
        b"SUBMIT",
    }
    for i in range(64):
        pos = i % 4 * 32
        entry = bytes(sector(i // 4)[pos : pos + 32])
        if entry[0] == 0 and entry[1:9].strip() in keep:
            files[entry[1:12]] = b"".join(
                bytes(sector(entry[16 + j // 8] * 8 + j % 8)) for j in range(entry[15])
            )
    with ZipFile(root / "BBCZ80V5.zip") as archive:
        files[b"BBCBASICCOM"] = archive.read("B/0/BBCBASIC.COM")

    disk[6656:] = b"\xe5" * (len(disk) - 6656)
    block, index = 2, 0
    for name, data in files.items():
        for extent, offset in enumerate(range(0, len(data), 16384)):
            chunk = data[offset : offset + 16384]
            count = len(chunk) // 128
            blocks = (count + 7) // 8
            entry = (
                bytes(1)
                + name
                + bytes((extent, 0, 0, count))
                + bytes(range(block, block + blocks))
            )
            pos = index % 4 * 32
            sector(index // 4)[pos : pos + 32] = entry.ljust(32, b"\0")
            for j in range(count):
                sector(block * 8 + j)[:] = chunk[j * 128 : j * 128 + 128]
            block += blocks
            index += 1
    return disk


def build(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, (url, digest) in FILES.items():
        path = root / name
        if not path.exists():
            with urlopen(url, timeout=30) as response:
                data = response.read(2_000_000)
        else:
            data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected checksum for {name}")
        if not path.exists():
            path.write_bytes(data)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        temp = Path(tmp)
        subprocess.run(
            [
                "cc",
                "-O2",
                "-std=c11",
                "-I",
                root,
                Path(__file__).with_name("console.c"),
                root / "z80.c",
                "-o",
                temp / "console",
            ],
            check=True,
        )
        (temp / "system.dsk").write_bytes(system_disk(root))
        for name in ("system.dsk", "console"):
            (temp / name).replace(root / name)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
