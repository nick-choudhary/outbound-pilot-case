"""Run state in one SQLite file, so a stopped run resumes where it left off."""
import json
import sqlite3
import threading
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def age_days(stamp):
    """Days since an ISO date or timestamp. A missing or unreadable stamp counts as very old."""
    try:
        then = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return 10 ** 6
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - then).total_seconds() / 86400


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()  # stages call providers from worker threads
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS company (domain TEXT PRIMARY KEY, data TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS log (at TEXT, domain TEXT, stage TEXT, outcome TEXT, detail TEXT);"
            "CREATE TABLE IF NOT EXISTS spend (at TEXT, provider TEXT, units REAL, domain TEXT);")

    def add(self, domain, name, source, **extra):
        """Add a company once. A domain already in the store keeps its state."""
        domain = domain.strip().lower().removeprefix("www.")
        if not domain or self.get(domain):
            return False
        self.save({"domain": domain, "name": name.strip() or domain, "source": source, "status": "active",
                   "reason": "", "stage": "", "done": {}, "added_at": now(), **extra})
        return True

    def get(self, domain):
        with self.lock:
            row = self.db.execute("SELECT data FROM company WHERE domain = ?", (domain,)).fetchone()
        return json.loads(row[0]) if row else None

    def all(self):
        with self.lock:
            return [json.loads(row[0]) for row in self.db.execute("SELECT data FROM company ORDER BY domain")]

    def save(self, company):
        with self.lock:
            self.db.execute("INSERT INTO company VALUES (?, ?) ON CONFLICT(domain) DO UPDATE SET data = excluded.data",
                            (company["domain"], json.dumps(company)))
            self.db.commit()

    def log(self, domain, stage, outcome, detail=""):
        with self.lock:
            self.db.execute("INSERT INTO log VALUES (?, ?, ?, ?, ?)", (now(), domain, stage, outcome, detail[:500]))
            self.db.commit()

    def charge(self, provider, units, domain=""):
        with self.lock:
            self.db.execute("INSERT INTO spend VALUES (?, ?, ?, ?)", (now(), provider, units, domain))
            self.db.commit()

    def spent(self, provider):
        with self.lock:
            return self.db.execute("SELECT COALESCE(SUM(units), 0) FROM spend WHERE provider = ?", (provider,)).fetchone()[0]
