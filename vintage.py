"""One private CP/M floppy per BBS login, shared by CP/M and BBC BASIC."""

import asyncio
import fcntl
import os
import tempfile
from pathlib import Path

import storage
from artwork import INK

SYSTEM = Path(os.getenv("GASCAST_RETRO", "/opt/gascast-retro"))
DISK_SIZE = 77 * 26 * 128


def personal_disk(user):
    if not storage.NAME.fullmatch(user):
        raise ValueError("Invalid user")
    directory = storage.DATA / "disks"
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / (user + ".dsk")
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=directory) as tmp:
            tmp.write(b"\xe5" * DISK_SIZE)
            tmp.flush()
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                pass
    return path.open("r+b")


async def console_input(t, process):
    while True:
        key = await t.read_key()
        if key == 126:  # Tilde is available even on clients that capture Ctrl-].
            return
        if key in (10, 13):
            key = 13
        if 0 < key <= 127:
            process.stdin.write(bytes([8 if key == 127 else key]))
            await process.stdin.drain()


async def console_output(t, process):
    while data := await process.stdout.read(1024):
        t.w.write(data)
        await t.w.drain()
        # Limit the impact of e.g. a BASIC loop printing indefinitely.
        await asyncio.sleep(len(data) / 16000)
    if await process.wait():
        t.paragraph("Console stopped. The CPU limit may have been reached.")


async def run_console(t, user, basic):
    with personal_disk(user) as disk:
        try:
            fcntl.flock(disk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            t.paragraph("Your disk is in use in another session.")
            await t.ask("Enter for Retro > ")
            return
        t.masthead("BBC BASIC" if basic else "CP/M 2.2")
        t.rule("~ Return to GasCast", "B: personal disk")
        t.paragraph(
            'Try 10 PRINT "73" then RUN. SAVE "DEMO" / LOAD "DEMO".'
            if basic
            else "DIR for tools. DIR B: for your files. Try STAT or BBCBASIC."
        )
        process = await asyncio.create_subprocess_exec(
            "./console",
            str(disk.fileno()),
            "basic" if basic else "cpm",
            cwd=SYSTEM,
            env={},
            pass_fds=(disk.fileno(),),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        tasks = [
            asyncio.create_task(fn(t, process))
            for fn in (console_input, console_output)
        ]
        try:
            done, _ = await asyncio.wait(
                tasks, timeout=1800, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if process.returncode is None:
                process.kill()
            await process.communicate()
            t.write(INK + "\n")


async def retro(t, user):
    while True:
        t.page("Retro")
        t.panel(
            "64K Z80  /  CP/M 2.2",
            [
                "A: system tools (read only)    B: your 240 KiB disk",
                "BBC BASIC starts on B:. Save before leaving with ~.",
                "Session limit: 30 minutes or 60 CPU seconds.",
            ],
            [("1", "CP/M"), ("2", "BBC BASIC"), ("B", "Back")],
        )
        choice = (await t.ask("Retro > ")).strip().lower()
        if choice == "b":
            return
        if choice in ("1", "2"):
            try:
                await run_console(t, user, choice == "2")
            except (BrokenPipeError, ConnectionResetError):
                return
            except OSError:
                t.paragraph("Console unavailable. Please contact the sysop.")
                await t.ask("Enter for Retro > ")
