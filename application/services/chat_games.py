"""Persistent, chat-scoped games with atomic actions.

All results contain ``ok``. Successful calls include ``boss`` snapshots; failures include a stable ``error`` code. Timestamps are Unix seconds;
never-played state has null timestamps. No stats decay without an action.

Tamagotchi actions are unsupported. Legacy pet tables are not read or modified.
"""

import sqlite3
import time
from contextlib import contextmanager


class ChatGames:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS game_bosses (
                    chat INTEGER PRIMARY KEY,
                    hp INTEGER NOT NULL CHECK(hp BETWEEN 0 AND 100),
                    started_at REAL NOT NULL, updated_at REAL NOT NULL,
                    defeated_at REAL
                );
                CREATE TABLE IF NOT EXISTS game_boss_hits (
                    chat INTEGER NOT NULL, user INTEGER NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(chat, user)
                );
            """)

    @contextmanager
    def connect(self):
        """Commit/roll back transactions and close connections on every path."""
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _status(db, chat, user):
        boss = db.execute(
            'SELECT hp, started_at, updated_at, defeated_at FROM game_bosses WHERE chat=?',
            (chat,),
        ).fetchone()
        hit = db.execute(
            'SELECT updated_at FROM game_boss_hits WHERE chat=? AND user=?', (chat, user)
        ).fetchone()
        boss_state = dict(boss) if boss else {
            'hp': 0, 'started_at': None, 'updated_at': None, 'defeated_at': None,
        }
        boss_state['active'] = boss_state['hp'] > 0
        boss_state['last_hit_at'] = hit['updated_at'] if hit else None
        return {
            'ok': True,
            'boss': boss_state,
        }

    def status(self, chat, user):
        with self.connect() as db:
            db.execute('BEGIN')
            return self._status(db, chat, user)

    def act(self, chat, user, action, value=0):
        """Apply an action atomically; invalid or blocked actions never alter state.

        ``boss_hit`` requires
        integer damage 1..20. Other actions accept only the default value 0.
        Error codes: invalid_action, invalid_value, boss_active,
        no_active_boss. A hit returns actual ``damage`` and a ``victory`` bool.
        """
        if action not in ('boss_start',
                          'boss_hit', 'boss_status'):
            return {'ok': False, 'error': 'invalid_action'}
        low, high = (1, 20) if action == 'boss_hit' else (0, 0)
        if type(value) is not int or not low <= value <= high:
            return {'ok': False, 'error': 'invalid_value'}
        if action == 'boss_status':
            return self.status(chat, user)

        with self.connect() as db:
            # Serialize read/check/write, including concurrent service instances.
            db.execute('BEGIN IMMEDIATE')
            now = time.time()
            state = self._status(db, chat, user)
            extra = {}
            if action == 'boss_start':
                if state['boss']['active']:
                    return {'ok': False, 'error': 'boss_active'}
                db.execute('INSERT OR REPLACE INTO game_bosses VALUES (?, 100, ?, ?, NULL)',
                           (chat, now, now))
            else:
                if not state['boss']['active']:
                    return {'ok': False, 'error': 'no_active_boss'}
                damage = min(value, state['boss']['hp'])
                hp = state['boss']['hp'] - damage
                db.execute(
                    'UPDATE game_bosses SET hp=?, updated_at=?, defeated_at=? WHERE chat=?',
                    (hp, now, now if hp == 0 else None, chat),
                )
                db.execute('INSERT OR REPLACE INTO game_boss_hits VALUES (?, ?, ?)',
                           (chat, user, now))
                extra = {'damage': damage, 'victory': hp == 0}
            return {**self._status(db, chat, user), **extra}
