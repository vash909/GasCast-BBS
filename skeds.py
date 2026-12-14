"""Local radio appointments. All times are stored and displayed in UTC."""

import re
from datetime import UTC, datetime, timedelta

from terminal import clean

FORMAT = "%Y-%m-%d %H:%M"


def utc_minute():
    return datetime.now(UTC).replace(second=0, microsecond=0)


async def post(t, db, user):
    t.rule("Post a sked", "UTC")
    t.paragraph(
        "Enter a future start time. A blank start or /cancel discards the draft."
    )
    fields = []
    for prompt, limit in (
        ("Start UTC (YYYY-MM-DD HH:MM)", 16),
        ("Duration in minutes [60]", 8),
        ("Band or frequency", 18),
        ("Mode", 12),
        ("Locator (optional)", 8),
        ("What would you like to try?", 100),
    ):
        text = (await t.ask(prompt + " > ", limit)).strip()
        if text.lower() == "/cancel" or (not fields and not text):
            return
        fields.append(text)
    start, length, band, mode, locator, note = fields
    try:
        when = datetime.strptime(start, FORMAT).replace(tzinfo=UTC)
        minutes = int(length or 60)
        if not (when > utc_minute() and 1 <= minutes <= 1440):
            raise ValueError
        end = when + timedelta(minutes=minutes)
    except (ValueError, OverflowError):
        t.paragraph("Use a future UTC date and a duration of 1 to 1440 minutes.")
        await t.ask("Enter for skeds > ")
        return
    if not (band and mode and note) or (
        locator
        and not re.fullmatch(r"[A-R]{2}\d{2}(?:[A-X]{2}(?:\d{2})?)?", locator.upper())
    ):
        t.paragraph(
            "Band, mode and note are required. Use a 4, 6 or 8 character Maidenhead locator."
        )
        await t.ask("Enter for skeds > ")
        return
    start, finish = when.strftime(FORMAT), end.strftime(FORMAT)
    t.panel(
        "Sked preview",
        [
            f"{start} UTC | {minutes} min | {band} {mode.upper()} {locator.upper()}",
            note,
        ],
    )
    if (await t.ask("Publish sked? [y/N] > ")).strip().lower() == "y":
        if when > utc_minute():
            db.execute(
                "INSERT INTO skeds(owner,start,finish,band,mode,locator,note) VALUES(?,?,?,?,?,?,?)",
                (user, start, finish, band, mode.upper(), locator.upper(), note),
            )
            t.write("Sked published.\n")
        else:
            t.write("Start time has passed. Draft discarded.\n")
        await t.ask("Enter for skeds > ")


async def sked_board(t, db, user, write_mail):
    offset = 0
    size = min(12, max(3, t.rows - 13))
    while True:
        t.page("Sked Board")
        now = utc_minute().strftime(FORMAT)
        db.execute("DELETE FROM skeds WHERE finish<=?", (now,))
        rows = db.execute(
            "SELECT * FROM skeds ORDER BY start,id LIMIT ? OFFSET ?", (size + 1, offset)
        ).fetchall()
        if not rows and offset:
            offset = max(0, offset - size)
            continue
        t.rule("On air / upcoming", "UTC")
        for i, row in enumerate(rows[:size], 1):
            t.paragraph(
                f"[{i}] {row['start']}  {row['band']} {row['mode']}  {row['owner']}"
                + ("  ON AIR" if row["start"] <= now else "")
            )
        if not rows:
            t.paragraph("No skeds scheduled. Post one to arrange a contact.")
        t.shortcuts([("W", "Post"), ("N", "Next"), ("P", "Previous"), ("B", "Back")])
        cmd = (await t.ask("Sked number / command > ")).strip().lower()
        if cmd == "b":
            return
        if cmd == "w":
            await post(t, db, user)
        elif cmd == "n" and len(rows) > size:
            offset += size
        elif cmd == "p":
            offset = max(0, offset - size)
        elif cmd.isdigit() and 1 <= int(cmd) <= min(size, len(rows)):
            row = rows[int(cmd) - 1]
            t.page("Sked Board")
            t.panel(
                "Appointment",
                [
                    f"{row['start']} to {row['finish']} UTC",
                    f"{row['band']} | {row['mode']} | {row['locator'] or 'Locator unspecified'}",
                    f"Operator: {row['owner']}",
                    clean(row["note"]),
                ],
            )
            if row["owner"] == user:
                if (
                    await t.ask("[D] Cancel sked / Enter for board > ")
                ).lower() == "d" and (
                    await t.ask("Withdraw this sked? [y/N] > ")
                ).lower() == "y":
                    db.execute(
                        "DELETE FROM skeds WHERE id=? AND owner=?", (row["id"], user)
                    )
            elif (await t.ask("[M] Mail operator / Enter for board > ")).lower() == "m":
                await write_mail(
                    t,
                    user,
                    row["owner"],
                    f"Sked: {row['band']} {row['mode']} {row['start']} UTC",
                )
                await t.ask("Enter for skeds > ")
