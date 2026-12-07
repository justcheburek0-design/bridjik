"""Bounded hybrid retrieval over the existing SQLite message archive."""
import heapq
import re
import sqlite3
from contextlib import closing

import numpy as np


def install_fts(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='message_fts'").fetchone():
        return
    db.executescript('''
        BEGIN IMMEDIATE;
        CREATE VIRTUAL TABLE IF NOT EXISTS message_fts USING fts5(text, content='messages');
        CREATE TRIGGER IF NOT EXISTS message_fts_insert AFTER INSERT ON messages BEGIN
            INSERT INTO message_fts(rowid,text) VALUES (new.rowid,new.text);
        END;
        CREATE TRIGGER IF NOT EXISTS message_fts_delete AFTER DELETE ON messages BEGIN
            INSERT INTO message_fts(message_fts,rowid,text) VALUES ('delete',old.rowid,old.text);
        END;
        CREATE TRIGGER IF NOT EXISTS message_fts_update AFTER UPDATE OF text ON messages
        WHEN old.text IS NOT new.text BEGIN
            INSERT INTO message_fts(message_fts,rowid,text) VALUES ('delete',old.rowid,old.text);
            INSERT INTO message_fts(rowid,text) VALUES (new.rowid,new.text);
        END;
        INSERT INTO message_fts(message_fts) VALUES ('rebuild');
        CREATE INDEX IF NOT EXISTS messages_pending ON messages(chat) WHERE vector IS NULL;
        COMMIT;
    ''')


def rank(path, chat, query, vector):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        return _rank(db, chat, query, vector)


def _rank(db, chat, query, vector):
    tokens = list(dict.fromkeys(re.findall(r'[^\W_]+', query.lower())))[:24]
    lexical = []
    if tokens:
        expression = ' OR '.join(f'"{token}"' for token in tokens)
        lexical = [r[0] for r in db.execute('''
            SELECT m.id FROM message_fts JOIN messages m ON m.rowid=message_fts.rowid
            WHERE message_fts MATCH ? AND m.chat=? ORDER BY bm25(message_fts),m.id DESC LIMIT 40
        ''', (expression, chat))]
    literal = query.strip().casefold()
    exact = []
    if re.fullmatch(r'\S{2,160}', literal):
        # Punctuation and partial identifiers need a literal path, not FTS token matching.
        exact = [r[0] for r in db.execute('''SELECT id FROM messages WHERE chat=?
            AND instr(lower(text),?)>0 ORDER BY id DESC LIMIT 20''', (chat, literal))]
    semantic = []
    if vector is not None:
        q = np.frombuffer(vector, dtype='<f4')
        qnorm = max(float(np.linalg.norm(q)), 1e-12)
        cursor = db.execute('SELECT id,vector,is_bot FROM messages WHERE chat=? AND vector IS NOT NULL', (chat,))
        while rows := cursor.fetchmany(256):
            rows = [r for r in rows if len(r[1]) == len(vector)]
            if not rows:
                continue
            matrix = np.frombuffer(b''.join(r[1] for r in rows), dtype='<f4').reshape(-1, len(q))
            scores = np.einsum('ij,j->i', matrix, q) / np.maximum(np.linalg.norm(matrix, axis=1)*qnorm, 1e-12)
            for (mid, _, is_bot), score in zip(rows, scores):
                if score >= 0.30:
                    candidate = (float(score) - (0.18 if is_bot else 0), mid)
                    if len(semantic) < 40:
                        heapq.heappush(semantic, candidate)
                    elif candidate > semantic[0]:
                        heapq.heapreplace(semantic, candidate)
    # Reciprocal rank fusion: lexical and cosine scores aren't comparable.
    fused = {}
    for weight, ids in ((2, exact), (1, lexical), (1, [mid for _, mid in sorted(semantic, reverse=True)])):
        for position, mid in enumerate(ids, 1):
            fused[mid] = fused.get(mid, 0) + weight / (60 + position)
    best = []
    for mid in sorted(fused, key=lambda i: (fused[i], i), reverse=True)[:20]:
        row = db.execute('SELECT author,text FROM messages WHERE chat=? AND id=?', (chat, mid)).fetchone()
        if row:
            best.append((fused[mid], mid, *row))
    return best
