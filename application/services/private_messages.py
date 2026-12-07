"""Default-on DMs with explicit opt-out and persistent anti-spam reservations."""
import sqlite3
import time
from contextlib import contextmanager


class PrivateMessages:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS dm_consent(uid INTEGER PRIMARY KEY, enabled INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS dm_contacts(uid INTEGER PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS dm_limits(key TEXT PRIMARY KEY, sent_at REAL NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def consent(self, uid, enabled):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO dm_consent VALUES(?,?)', (uid, int(enabled)))

    def observe_incoming(self, uid):
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO dm_contacts VALUES(?)', (uid,))

    def has_written(self, uid):
        with self.connect() as db:
            return db.execute('SELECT 1 FROM dm_contacts WHERE uid=?', (uid,)).fetchone() is not None

    def allowed(self, uid):
        with self.connect() as db:
            return db.execute('SELECT enabled FROM dm_consent WHERE uid=?', (uid,)).fetchone() != (0,)

    def reserve(self, chat, uid):
        """Reserve before sending; failed sends retain cooldown to prevent retry spam."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT enabled FROM dm_consent WHERE uid=?', (uid,)).fetchone() == (0,):
                return {'ok': False, 'error': 'recipient_opted_out'}
            now = time.time()
            keys = [(f'user:{uid}', 30), (f'chat:{chat}', 30)]
            for key, seconds in keys:
                row = db.execute('SELECT sent_at FROM dm_limits WHERE key=?', (key,)).fetchone()
                if row and now - row[0] < seconds:
                    return {'ok': False, 'error': 'cooldown'}
            for key, _ in keys:
                db.execute('INSERT OR REPLACE INTO dm_limits VALUES(?,?)', (key, now))
        return {'ok': True}
