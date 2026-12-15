import hashlib
import hmac
import os
import re
import sqlite3
from pathlib import Path

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{1,15}")
DATA = Path(os.environ.get("GASCAST_DATA", "/var/lib/gascast"))
ROUNDS = 600_000


def database():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "bbs.sqlite", isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS service_state(name TEXT PRIMARY KEY, value INTEGER);
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, digest BLOB);
        CREATE TABLE IF NOT EXISTS bulletin_sysops(
            name TEXT PRIMARY KEY REFERENCES users(name) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS mail(id INTEGER PRIMARY KEY, dest TEXT, sender TEXT,
            subject TEXT, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS mailbox ON mail(dest,id);
        CREATE TABLE IF NOT EXISTS news(id INTEGER PRIMARY KEY, category TEXT, title TEXT,
            body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS skeds(
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL REFERENCES users(name) ON DELETE CASCADE,
            start TEXT NOT NULL, finish TEXT NOT NULL, band TEXT NOT NULL, mode TEXT NOT NULL,
            locator TEXT NOT NULL, note TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS skeds_start ON skeds(start,id);
        CREATE INDEX IF NOT EXISTS skeds_finish ON skeds(finish);
        CREATE TABLE IF NOT EXISTS posts(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
            author TEXT NOT NULL REFERENCES users(name) ON DELETE CASCADE,
            created TEXT DEFAULT CURRENT_TIMESTAMP, body TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS posts_by_kind ON posts(kind,id);
        CREATE TABLE IF NOT EXISTS bbs_guide(
            id INTEGER PRIMARY KEY, edition TEXT NOT NULL, listing TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS stations(call TEXT PRIMARY KEY, seen INTEGER, details TEXT);
        CREATE TABLE IF NOT EXISTS receipts(sender TEXT, token TEXT, body TEXT, seen INTEGER,
            PRIMARY KEY(sender,token));
    """)
    db.execute(
        """INSERT INTO news(category,title,body) SELECT ?,?,?
                  WHERE NOT EXISTS (SELECT 1 FROM news)""",
        (
            "Station desk",
            "Welcome to GasCast",
            "Welcome aboard. Open Mail to write to another operator.\nUse the radio desk to follow spots and check the HF path forecast.",
        ),
    )
    return db


def digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("ascii"), salt, ROUNDS)


def create_user(db, name, password):
    if (
        not NAME.fullmatch(name)
        or not 8 <= len(password) <= 100
        or not password.isascii()
        or not password.isprintable()
    ):
        raise ValueError(
            "Use a 2-16 character username and an 8-100 character printable ASCII password."
        )
    salt = os.urandom(16)
    db.execute("INSERT INTO users VALUES (?,?,?)", (name, salt, digest(password, salt)))


def verify(row, password):
    computed = digest(password, row["salt"] if row else bytes(16))
    return bool(row and hmac.compare_digest(computed, row["digest"]))


def deliver(db, dest, sender, subject, body):
    db.execute(
        "INSERT INTO mail(dest,sender,subject,body) VALUES (?,?,?,?)",
        (dest, sender, subject, body),
    )


def can_publish(db, user):
    return (
        user == "sysop"
        or db.execute("SELECT 1 FROM bulletin_sysops WHERE name=?", (user,)).fetchone()
        is not None
    )


def post_news(db, category, title, body):
    db.execute(
        "INSERT INTO news(category,title,body) VALUES(?,?,?)",
        (category, title, body),
    )
