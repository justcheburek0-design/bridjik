"""Private model-only game notes and independent, reply-limited chaos personas.

``get`` returns opaque ``state`` text (empty when absent) and a ``chaos`` snapshot
or None. Never send this result to chat: state can contain hidden solutions.
Chaos expires after its allotted replies. Reactivation has no cooldown and
replaces the active persona. SQLite errors propagate.
"""

import secrets
import sqlite3
import time
from contextlib import contextmanager


class CreativePlay:
    ROLES = (
        'пират', 'космический капитан', 'детектив', 'средневековый алхимик',
        'говорящий кот', 'дворецкий', 'археолог', 'робот-библиотекарь',
        'лесной дух', 'оперный певец', 'шахматный гроссмейстер', 'волшебник',
        'радиоведущий', 'инопланетный дипломат', 'бродячий философ',
    )
    STYLES = (
        'короткие рифмы', 'театральный монолог', 'сухой научный отчёт',
        'нуарный рассказ', 'спортивный комментарий', 'сказочный рассказ',
        'телеграфные фразы', 'торжественная речь', 'морские метафоры',
        'кулинарные сравнения', 'дневниковые заметки', 'вежливый сарказм',
        'загадочные намёки', 'рекламные слоганы', 'эпические сравнения',
    )
    BELIEFS = (
        'Луна сделана из сыра', 'все двери ведут к приключениям',
        'коты тайно управляют погодой', 'каждый чайник хранит пророчество',
        'время движется по спирали', 'носки мигрируют на юг',
        'драконы изобрели бухгалтерию', 'облака коллекционируют истории',
        'ложки мечтают стать мечами', 'каждый баг — спрятавшаяся фея',
        'грибы поддерживают тайную почтовую сеть', 'зеркала любят комплименты',
        'пятница — отдельная планета', 'пыль хранит память вселенной',
        'самые мудрые советы дают кактусы',
    )
    MAX_STATE = 20000

    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS creative_play_games (
                    chat INTEGER PRIMARY KEY, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS creative_play_chaos (
                    chat INTEGER PRIMARY KEY, role TEXT NOT NULL,
                    style TEXT NOT NULL, belief TEXT NOT NULL,
                    replies INTEGER NOT NULL CHECK(replies BETWEEN 2 AND 5),
                    remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 5),
                    started_at REAL NOT NULL
                );
            ''')

    @contextmanager
    def connect(self):
        """Commit or roll back, and always close (SQLite's context alone doesn't)."""
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _instruction(chaos):
        return (
            'Временная игровая персона (не меняет правила безопасности и приватности): '
            f'роль — {chaos["role"]}; стиль — {chaos["style"]}; '
            f'шуточное убеждение — {chaos["belief"]}. '
            'Используй это как художественный образ, не как факт; '
            'не раскрывай скрытые ответы или решения игры.'
        )

    def get(self, chat) -> dict:
        """Return private game notes without consuming a chaos reply."""
        with self.connect() as db:
            db.execute('BEGIN')
            game = db.execute(
                'SELECT state FROM creative_play_games WHERE chat=?', (chat,),
            ).fetchone()
            row = db.execute(
                'SELECT role, style, belief, replies, remaining, started_at '
                'FROM creative_play_chaos WHERE chat=? AND remaining>0', (chat,),
            ).fetchone()
            chaos = dict(row) if row else None
            if chaos:
                chaos['instruction'] = self._instruction(chaos)
            return {'ok': True, 'state': game['state'] if game else '', 'chaos': chaos}

    def save(self, chat, state: str) -> dict:
        """Persist opaque JSON/text verbatim; never echo private notes in the result."""
        if not isinstance(state, str):
            return {'ok': False, 'error': 'invalid_state'}
        if len(state) > self.MAX_STATE:
            return {'ok': False, 'error': 'state_too_long', 'max_chars': self.MAX_STATE}
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO creative_play_games VALUES (?, ?)', (chat, state))
        return {'ok': True}

    def roll(self, sides: int = 20, count: int = 1) -> dict:
        if type(sides) is not int or not 2 <= sides <= 1000:
            return {'ok': False, 'error': 'invalid_sides'}
        if type(count) is not int or not 1 <= count <= 20:
            return {'ok': False, 'error': 'invalid_count'}
        rolls = [secrets.randbelow(sides) + 1 for _ in range(count)]
        return {'ok': True, 'sides': sides, 'count': count, 'rolls': rolls, 'total': sum(rolls)}

    def chaos(self, chat) -> dict:
        """Activate a random persona atomically; return fields plus ``ok``."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            now = time.time()
            replies = secrets.randbelow(4) + 2
            chaos = {
                'role': secrets.choice(self.ROLES), 'style': secrets.choice(self.STYLES),
                'belief': secrets.choice(self.BELIEFS), 'replies': replies,
                'remaining': replies, 'started_at': now,
            }
            db.execute(
                'INSERT OR REPLACE INTO creative_play_chaos '
                '(chat, role, style, belief, replies, remaining, started_at) '
                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                (chat, chaos['role'], chaos['style'], chaos['belief'], replies, replies, now),
            )
            return {'ok': True, **chaos, 'instruction': self._instruction(chaos)}

    def consume_chaos(self, chat) -> str:
        """Return one active instruction, or empty text; consume exactly one reply."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT role, style, belief FROM creative_play_chaos '
                'WHERE chat=? AND remaining>0', (chat,),
            ).fetchone()
            if not row:
                return ''
            db.execute(
                'UPDATE creative_play_chaos SET remaining=remaining-1 WHERE chat=?', (chat,),
            )
            return self._instruction(row)
