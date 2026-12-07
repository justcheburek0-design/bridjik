"""Chat-scoped freezes and locally observed participant identities."""
import sqlite3
import time


class ChatFreezes:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS participants (
                    chat INTEGER, uid INTEGER, name TEXT, username TEXT,
                    PRIMARY KEY(chat, uid));
                CREATE TABLE IF NOT EXISTS peace (chat INTEGER, uid INTEGER, phrase TEXT, PRIMARY KEY(chat,uid));
                CREATE TABLE IF NOT EXISTS freezes (
                    chat INTEGER, uid INTEGER, expires REAL,
                    PRIMARY KEY(chat, uid));
            ''')

    def connect(self):
        return sqlite3.connect(self.path)

    def observe(self, chat, user):
        if user and not user.is_bot:
            with self.connect() as db:
                db.execute('INSERT OR REPLACE INTO participants VALUES(?,?,?,?)',
                           (chat, user.id, user.full_name, user.username or ''))

    def resolve(self, chat, target):
        key = target.strip().lstrip('@').casefold()
        with self.connect() as db:
            rows = db.execute('SELECT uid,name,username FROM participants WHERE chat=?', (chat,)).fetchall()
        exact = [r for r in rows if key in (str(r[0]), r[1].casefold(), r[2].casefold())]
        return exact or [r for r in rows if key and key in r[1].casefold()]

    def set(self, chat, uid, minutes):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO freezes VALUES(?,?,?)',
                       (chat, uid, time.time() + minutes * 60))

    def offer_peace(self, chat, uid, phrase):
        phrase = phrase.strip()
        if not 3 <= len(phrase) <= 120:
            raise ValueError("Peace phrase must be 3..120 characters")
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO peace VALUES(?,?,?)', (chat, uid, phrase))

    def reconcile(self, chat, uid, text):
        with self.connect() as db:
            row = db.execute('SELECT phrase FROM peace WHERE chat=? AND uid=?', (chat, uid)).fetchone()
        if row and text.strip().casefold() == row[0].casefold() and self.frozen(chat, uid):
            self.clear(chat, uid)
            return True
        return False

    def clear(self, chat, uid):
        with self.connect() as db:
            db.execute('DELETE FROM freezes WHERE chat=? AND uid=?', (chat, uid))
            db.execute('DELETE FROM peace WHERE chat=? AND uid=?', (chat, uid))

    def frozen(self, chat, uid):
        with self.connect() as db:
            row = db.execute('SELECT expires FROM freezes WHERE chat=? AND uid=?', (chat, uid)).fetchone()
        return bool(row and row[0] > time.time())
