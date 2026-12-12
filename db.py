import sqlite3, json
from datetime import date, datetime

DB = "reports.db"

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS reports(
            id INTEGER PRIMARY KEY, topic TEXT, day TEXT,
            created_at TEXT, report TEXT, raw TEXT)""")

def save_report(topic, report, raw):
    with conn() as c:
        c.execute(
            "INSERT INTO reports(topic,day,created_at,report,raw) VALUES(?,?,?,?,?)",
            (topic, date.today().isoformat(),
             datetime.now().isoformat(timespec="seconds"),
             report, json.dumps(raw, default=str)))

def get_report(topic, day):
    with conn() as c:
        r = c.execute(
            "SELECT * FROM reports WHERE topic=? AND day=? ORDER BY id DESC LIMIT 1",
            (topic, day)).fetchone()
    return dict(r) if r else None

def history(topic, limit=30):
    with conn() as c:
        rows = c.execute(
            "SELECT day, created_at FROM reports WHERE topic=? ORDER BY id DESC LIMIT ?",
            (topic, limit)).fetchall()
    return [dict(r) for r in rows]
